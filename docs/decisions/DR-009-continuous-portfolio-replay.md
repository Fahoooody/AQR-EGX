# DR-009 Continuous portfolio replay for fixed candidates and adaptive selection policies

Status: **IMPLEMENTED and TESTED on synthetic data** (2026-10-09; specified 2026-10-08). Section 13 records how the
code resolves the contradictions found while implementing it, the independent review and what is not done. Software
evidence only: no strategy is validated, approved or eligible on real data because of it.

**Code it builds on:**
- `execution/replay.py` (`simulate`, `Order`, `ReplayParams`; DR-003);
- `ledger/book.py` (`BookState`, `SettlementPolicy`, `derive_corporate_action_events`);
- `research/runner.py` (`simulate_variant`, `_Context`, `purged_walk_forward` selection; DR-006);
- `research/strategy_binding.py` (`evidence-binding/1`);
- `execution/fees.py` (`owner-flat-egp2`).

**Why.** The runner's walk-forward selection concatenates the test segments of whichever variant each fold selected. Each
variant was simulated in its own book, so a switch has no transition cost, no cash constraint and no carried positions
(DR-006). Since `evidence-binding/1`, such a result is a `STITCHED_SELECTION_DIAGNOSTIC`. It cannot approve the last
selected static variant, and it is not the performance of the adaptive policy. This record specifies the one continuous book
that would make an adaptive policy evaluable. It reuses the single Decimal ledger and the existing replay: no second ledger
and no replacement engine (Qlib, LEAN and Nautilus stay out, as DR-005 decided).

## 1. Evaluation units

| | Fixed candidate | Adaptive selection policy |
|---|---|---|
| Frozen before evaluation | The strategy identity (`sid_…`: expression, every `PARAM_KEYS` value, execution assumptions), the research end and the fold schedule | The ordered candidate set (each a strategy identity), the selection rule and its tie-break, the fold schedule (decision sessions), the training-window rule, cost profile, initial cash and the stress multiplier |
| Selected during evaluation | Nothing | One active candidate per fold, at that fold's decision time, from data available then |
| Evaluated | `run_continuous` with a one-candidate schedule: one book, same conventions as the policy (flat at `T1`, the order lifetime of section 5). `simulate_variant` differs (starts at `s0`, trades through training, `carry_sessions = 0`) and stays only for training scores and legacy trials | One continuous book that switches the active candidate at fold boundaries (this record) |
| Unit in `strategy_binding` | `FIXED_CANDIDATE` | `ADAPTIVE_POLICY` |
| Daily lane | Usable only after the `daily-lane/1` differences are removed by one shared execution definition (section 9) | Not supported: the daily lane runs one static candidate. Approval stays blocked until a daily mode runs the same policy (a future `daily-lane/2`) |

## 2. Initial state, warm-up and training maturity

- **Warm-up.** `s0` = the first observation session where every candidate is computable: the maximum over candidates of
  `max(lookback(expr), liq_window - 1)`. Candidates whose observation calendars differ are refused, as the runner refuses
  them today ("use one liq_window").
- **Deployment start.** The evaluation book starts at the first test session `T1` of fold 1, with `initial_cash`
  (Decimal) and no holdings, receivables or obligations. It holds no positions during training periods.
- **Training rows.** A training row `t` is used only if its label is mature at the fold's cutoff: `t + h <= cutoff`. This is
  the existing `purged_walk_forward` rule, with the embargo applied as today.
- **Training scores.** For each candidate and fold, the score is the training Sharpe of that candidate's own replay through
  the cutoff only. These scoring replays are separate books used for selection. They are never part of the evaluation book.

## 3. Selection and rebalance times

- **Decision time of fold k.** 23:59:59 Africa/Cairo of the last session before `Tk` (`decision_k`). The cutoff is that
  session's close, and bars are read with `knowledge=recorded` at `decision_k`. Orders carry `signal_session = decision_k's
  session`, so fills are on `Tk` or later (`replay` never fills on the signal session).
- **Rule.** The candidate with the highest training Sharpe is chosen. Ties go to the lowest candidate index, and a `None`
  score ranks below every number (the runner's existing rule).
- **Rebalance.** Inside a fold, the active candidate rebalances every `rebalance` sessions, counted from the fold's first
  decision. At a switch, the schedule restarts at the switch decision.
- **No test-period influence.** A decision reads nothing after its cutoff. The candidate set is frozen: a candidate that
  errors in its replay up to a cutoff is not selectable at that fold (recorded), and an error found later never removes it
  from an earlier fold's selection.
- **Recorded schedule.** Every decision is recorded as `(fold, decision session, active candidate index, scores, reasons)`
  in a frozen `SelectionSchedule`, hashed into the trial.

## 4. One continuous book across fold boundaries

- One `BookState` runs from `T1` to the research end. Holdings, settled cash, receivables (unsettled sale proceeds,
  dividends), purchase obligations and corporate-action entitlements carry across every switch. Nothing is re-initialised
  at a fold boundary.
- **Corporate actions.** `derive_corporate_action_events` runs on the cumulative events of the one book. Holders at the
  ex-date open are entitled (DR-003).
- **Marks.** Equity is marked at closes each session, with the last known close where a bar is missing. The marking is
  flagged, as in `simulate_variant` today.
- **Book ownership** (review M12). `run_continuous` owns the one `BookState`.
  - `simulate` receives that book and works on its own copy.
  - After each call, the owned book applies, session by session in the replay's order, the interval's fills and the
    corporate-action events derived from the cumulative events. This is `simulate_variant`'s marking-book pattern.
  - A copy inside `simulate` never sees a split, bonus or dividend dated inside its interval. Corporate-action
    boundaries (section 4a) split a replay so that no `simulate` call spans an action. The owned book is the only
    authoritative state.

## 4a. Corporate-action boundaries inside an interval (specification repair after the audit of df22f11, F8)

- **Which securities.** The at-risk set of an interval is every security held at the interval's start, plus every
  security with a live or newly generated order in it (the decision's targets and sells). An initially flat book that
  buys X is therefore covered.
- **Which actions.** Every stored corporate action (split, bonus, rights, cash dividend) of an at-risk security whose
  ex-date falls inside the interval is a boundary. Its boundary session E is the first session on or after the ex-date
  (an ex-date on a non-session day takes effect at the next session's open). Announcement times are not recorded
  (`pit_announcement_times_available` is false), so the boundary applies the action to the book because it happened.
  It is never an input to the decision made at the interval's start. A confirmed cash dividend adds a second kind of
  boundary, its payment session P, when P falls inside the interval (a payment after the interval end stays a
  receivable of the owned book until a later interval reaches P). A cash dividend and a share-changing action of the
  same security at the same E count as two actions at one E (refused below unless a sourced combined rule exists).
- **Factor.** The action's **sourced** share multiplier m: new shares per old share (a 2:1 split has m = 2; a one-for-five
  bonus has m = 1.2). Holdings become floor_lot(shares × m) and prices are divided by m. A cash dividend is not a share
  adjustment (m = 1): holdings and quantities are unchanged and no price is adjusted (the data's own ex-dividend prices
  are used as observed). It is not an order event either (see "Confirmed cash dividends" below). Its entitlement is
  booked under DR-003 only when the amount and dates are confirmed (unconfirmed dividend cash is refused, section 9).
- **Event order on an ex-date of a share-changing action** (m ≠ 1, or rights). Before the open of E, (1) every order
  live for that security is cancelled with
  reason `CANCELLED_FOR_ACTION`, recording its executed and remaining quantities; (2) the action is applied to the owned
  book (holders at E's open are entitled, DR-003); (3) a replacement is issued under the rule below; (4) E's fills run.
  The replay is called twice, `[decision .. E-1]` and `[E .. interval end]`. The first call's "data ends" rejection at
  the boundary is recorded as `CANCELLED_FOR_ACTION`, with the replay's own text kept as its detail; it is never an
  expiry. With `UNSUPPORTED_ACTION_ADJUSTMENT` below, these are the only reasons `run_continuous` records itself
  (section 5).
- **Replacement (adjust and reissue).**
  - The runner generates only quantity sells and value-target buys. A value-target buy keeps its remaining EGP target
    (original target minus executed notional and fees) and is sized by the replay's own rule at E's open (the price
    after the action), fees included. A quantity sell becomes floor_lot(remaining × m). Any other order form at a
    boundary is refused as below.
  - The replacement is a **new order ID**. Under `owner-flat-egp2` an executed replacement is charged its own EGP 2, so a
    cancelled-and-replaced order that executes on both sides of E costs EGP 4. This is a declared consequence of
    order-ID fee identity, not a sourced broker rule.
  - It keeps the original's **remaining contractual lifetime**, on whichever clock of section 5 the original was on at
    E. If the original had not yet had an eligible session, the replacement's `max_wait_sessions` is the original's
    remaining wait: min(5, sessions in the interval) minus the interval sessions before E (at least 1, or the replay
    would already have rejected the original). If the original had already had an eligible session, its remainder was
    carrying, and the replacement's `max_wait_sessions` is the sessions from E to the interval end. In both cases
    `carry_sessions` is the sessions from E to the interval end. A technical split of the replay call never shortens
    or lengthens the lifetime.
- **Unsupported, so refused.** If the action has no sourced factor (unknown ratio, rights without subscription terms,
  cash-in-lieu without a sourced rule), if two or more actions of one security take effect at the same E without a
  sourced combined factor, or if a live order has a form other than the two above, the order is cancelled and **not**
  reissued, with reason `UNSUPPORTED_ACTION_ADJUSTMENT`. The security leaves the evaluation book's tradable set, and the
  run's result is withheld with that reason, never approximated.
- **Confirmed cash dividends (no order event).** A confirmed cash dividend cancels and reissues nothing. Every live order
  for the security keeps its **order ID**, its remaining quantity (sized once, at the decision) and its lifetime clock
  (section 5) across E. It is not re-sized from a remaining value target at E's price (only a share-changing
  replacement is: in Example F the 899 remaining shares at 9.50 are 8,540.50, not the 8,998.00 of unspent cash). The
  replay is still called in two parts, `[decision .. E-1]` and `[E .. interval end]`, so
  that the owned book books the entitlement at E's open (holders at E's open are entitled, DR-003). The payment session
  P, when inside the interval, is a boundary of the same kind: the cash is credited before P's fills. At each such
  technical split `run_continuous` carries every live order into the next call as the same order ID, with its executed
  and remaining quantities and its elapsed wait and carry sessions; it records no rejection or reason for the split, and
  the owner fee is charged once per executed order ID across all calls. Price and quantity invariance (m = 1) and order
  identity (the same ID) are separate statements; both hold here. This is a declared modeling choice, not a sourced
  broker cancellation rule.
- **Same rules for the stress book.** It uses the same boundaries and the same replacement rule.

## 5. Order lifetime and partial fills (reconciled with `replay`)

The replay already defines the order lifetime:
- an order's first eligible session must come within `max_wait_sessions` sessions, or the order is rejected;
- a remainder after a fill carries for `carry_sessions` further sessions, then expires as a rejection with its reason;
- `carry_is_new_order` decides whether later fills are the same order ID for fees.

The continuous book uses those semantics, bounded by the decision schedule. There is no indefinite carrying:
- `simulate` is called once per interval, with the bars from the interval's decision session `d_j` through the next
  decision session `d_{j+1}` inclusive (exactly as `simulate_variant` passes a segment), except that a
  corporate-action boundary of section 4a splits the interval into consecutive calls. At a share-changing boundary the
  first call's orders end there (cancelled, then replaced); at a cash-dividend boundary they are carried into the next
  call unchanged (section 9: the replay must accept carried orders). Fills can occur on `d_j + 1` to `d_{j+1}`, and the
  decision at `d_{j+1}`'s close sees them;
- `max_wait_sessions = min(5, sessions in the interval)`;
- `carry_sessions = sessions in the interval`. It is one constant per call, counted by the replay from the order's first
  eligible session. The interval's last bar is the real bound;
- whatever is unfilled when the interval's bars end is rejected by the replay itself ("no eligible session in data after
  … (data ends …); unfilled …"). A remainder whose carry ran out gets "expired remainder …". Both are recorded with their
  reason. `run_continuous` adds no reason text of its own, except `CANCELLED_FOR_ACTION` (and `UNSUPPORTED_ACTION_ADJUSTMENT`)
  at a corporate-action boundary of section 4a, which keeps the replay's text as detail;
- every open order of the previous candidate is therefore closed before a switch decision is acted on. A pending order
  never survives into the next interval;
- `carry_is_new_order = False`: one order ID per (decision, security), so the owner fee is charged once per executed
  order ID however many sessions it fills across.

## 6. Orders at a switch, shared constraints and fees

- At a switch decision, the new candidate's targets are computed against the **current** book. Its targets use
  `equity × (1 − cash_buffer) / top_k` at the decision close; a holding outside the new targets is sold.
- Orders follow the runner's existing rules: sells, then buys; `min_trade_frac × equity` threshold; lots, participation
  cap and lot rounding from the `RuleBook`.
- **Cash.** Buys are funded only by `available_cash` (settled cash minus purchase obligations). Sale proceeds fund buys
  only after settlement, so a switch may leave the book under-invested. This cash drag is part of the result, not
  removed.
- **Liquidity.** The participation cap applies per order and session. One active candidate trades the evaluation book,
  so orders never share a bar's volume across candidates.
- **Fees.** `owner-flat-egp2`: EGP 2 once per executed order ID, buys and sells, OWNER_MODEL. Results are reported
  "after modeled fees".

## 7. Base and cost-stress evaluations

- The schedule is selected once, from base-cost training scores, and frozen.
- The base and stress evaluations replay the same schedule (same active candidate per fold, same decision sessions) in
  separate continuous books. Stress uses `cost_model.scaled(multiplier)`.
- No selection, threshold or candidate set is ever chosen from a stress outcome.

## 8. Metrics and selection statistics

- **Source.** Every metric comes from the actual continuous stream of one book: per-session net returns of marked
  equity from `T1`, drawdown, executed-notional turnover, participation, total fees, number of switches and switch fees
  (fees of orders generated at switch decisions). Under-investment after a switch is reported as the cash weight.
- **Comparable basis for selection statistics.**
  - For the DSR spread and any later SPA or CSCV work, each candidate's Sharpe is computed from its own
    `run_continuous` one-candidate replay, with the policy book's conventions (flat start at `T1`, same order lifetime,
    same intervals), over exactly the same test sessions (aligned windows). Full-period, `simulate_variant` and
    out-of-sample Sharpes are never mixed (review M11).
  - The raw attempt count (every trial, errors included, as the runner counts today) is kept apart from any assumption
    about the number of independent trials. No dependence-adjusted count is invented.
  - The D1 guard stays: with fewer than two valid trial Sharpes the deflation is withheld.

## 9. Interfaces, records and versions

| Piece | Change |
|---|---|
| `research/continuous.py` (new) | `SelectionSchedule` (frozen record, version `continuous-replay/1`: candidate identities, fold boundaries, decision sessions, scores, choices, tie rule); `select_schedule(ctx, candidates, folds) -> SelectionSchedule`; `run_continuous(ctx, schedule, cost_multiplier) -> ContinuousRun` (equity, fills, rejections with reasons, switches, cash weight) |
| `research/runner.py` | A new trial stage `continuous_policy`: base and stress metrics plus the schedule hash. The existing `walk_forward_selection` trial is unchanged and stays a stitched diagnostic |
| `execution/replay.py` | Accept carried orders (order ID, executed and remaining quantities, elapsed wait and carry sessions, whether its fee was charged) so a cash-dividend boundary (section 4a) continues an order across consecutive calls; today `simulate` starts every order fresh. Until this exists, an interval containing a confirmed cash dividend with a live order is refused, never approximated |
| Shared target construction | Move the target and order construction of `simulate_variant` (ranking, eligibility, weights, thresholds) into one function used by the runner, `run_continuous` and, later, the daily lane. Removing the `daily-lane/1` differences (liquidity filter, sizing, rebalance, price basis, order wait) is the condition for any daily use |
| `research/strategy_binding.py` | `derive` recognises a `continuous_policy` trial as `ADAPTIVE_POLICY` with evidence. Approval stays blocked until a daily lane runs the policy (`daily-lane/2`); `evidence-binding/1` already has the unit |
| Records | Old trials, packets and approvals are never rewritten. Stitched packets keep their hashes and stay refused |

**Unsupported (refused with a reason, not approximated):**
- intraday fills or auction prices;
- shorting, leverage, derivatives;
- orders carried across decisions;
- unsettled proceeds funding buys;
- unconfirmed dividend cash;
- candidates with different warm-up calendars;
- fitted ML artifacts or refits;
- an adaptive policy in today's daily lane.

## 10. Causality tests (acceptance)

1. **Append future data.** Append bars after session `n` (including extreme values). Every decision, fill, mark and metric
   through `n` is identical.
2. **Revise a bar after a decision.** Record a revised bar after a decision time (`recorded_at` later). With
   `knowledge=recorded`, that decision and its orders are unchanged.
3. **Frozen candidate set.** A candidate that errors after fold 2's cutoff still appears in fold 1's and fold 2's
   recorded scores and choices.
4. **Stress follows the frozen schedule.** The stress book uses the base book's decision sessions and active candidates
   exactly.
5. **One book.** Holdings, cash, receivables and obligations at the first session of fold `k+1` equal those at the last
   session of fold `k`, apart from that session's own fills and settlements.

## 11. Hand-calculated acceptance examples

Synthetic FIXTURE inputs for all six examples (Examples D, E and F state their own action prices and volumes):
- two securities X and Y with constant prices: X open = close = 10.00, Y open = close = 20.00;
- volume 1,000,000; lot 1; participation cap 10%;
- `top_k = 1`, `cash_buffer = 0`, `min_trade_frac = 0`, `price_basis = open`;
- initial cash EGP 10,000.00; owner fee EGP 2.00 per executed order ID;
- candidate A ranks X first, candidate B ranks Y first;
- decision sessions D1 (close of session 2) and D2 (close of session 4); D1 chooses A, D2 chooses B.

**Example A: settlement T+0 (FIXTURE rule `SETTLEMENT_LAG_SESSIONS = 0`).** A sale settled at its own fill funds a later
order in the same session. The independent review confirmed this in code: `simulate` calls `advance(s)` first, and the
book credits settlement dates up to the current session at once. Its replay of Examples A and C reproduced the numbers
exactly.

| Session | Event | Shares | Cash | Equity at close |
|---|---|---|---|---|
| 3 (open) | buy X: largest q with 10q + 2 ≤ 10,000 → q = 999, cost 9,990 + 2 | X 999 | 8.00 | 9,998.00 |
| 5 (open) | switch: sell X 999 → 9,990 − 2 = 9,988; cash 9,996 | 0 | 9,996.00 | — |
| 5 (open) | buy Y: largest q with 20q + 2 ≤ 9,996 → q = 499, cost 9,980 + 2 | Y 499 | 14.00 | 9,994.00 |

- The switch costs EGP 4.00: two order IDs.
- Return from session 4 to session 5 is (9,994 − 9,998) / 9,998 = −0.0400%.
- A stitched series would show 0% there, because B's own book had bought Y earlier.

**Example B: settlement T+2, with an interval of sessions 5, 6 and 7** (corrected after review M10).
- At session 5 the X sale leaves EGP 9,988.00 receivable; available cash is the settled 8.00.
- The buy of Y needs 20q + 2 ≤ 8, so q = 0. Nothing fills on sessions 5 and 6.
- The order carries (section 5), and at session 7 the sale proceeds settle. The buy then fills 499 Y (cost
  9,980 + 2), leaving cash 14.00: the same end state as Example A, two sessions later.
- The cash drag is reported (cash weight 100% at the closes of sessions 5 and 6). It is not removed.
- If the interval ended at session 6, the replay would reject the remainder ("no eligible session in data after … (data
  ends …); unfilled 499 …" or "expired remainder 499: available cash 8.00 … limits buy to 0"). Equity would be 9,996.00,
  all in cash, until the next decision.

**Example C: partial fills, one order ID (T+0 as in Example A).**
- Y's volume is 500, so the 10% cap allows 50 shares a session.
- The buy target is 499 shares (as in Example A); the interval has sessions 5, 6 and 7.
- Fills: 50 + 50 + 50 = 150 shares. The remaining 349 are rejected when the interval's bars end, with the replay's own
  reason. With `simulate_variant`'s `carry_sessions = 0`, only 50 would fill: one reason the fixed-candidate evaluation
  must use the same conventions as the policy (section 8).
- One order ID, so one EGP 2.00 fee: cash 9,996 − 3,000 − 2 = 6,994.00 after session 7.

**Example D: an initially flat book buys X, which splits 2:1 inside the interval** (section 4a).
- Interval sessions 5 to 9. The decision at the close of session 4 targets X (`top_k = 1`). X opens and closes at
  10.00 before the split, and the book holds cash 10,000.00 and no X.
- Session 5: buy X 999 (10q + 2 ≤ 10,000), cost 9,990 + 2, leaving cash 8.00. The order is complete, so nothing is live
  at the boundary.
- Ex-date session 7: X is at risk because it was ordered in the interval (it was not held at the start). The 2:1 split
  applies to the owned book before session 7's fills: X 999 becomes 1,998, with prices 5.00.
- Equity at the close of session 7: 1,998 × 5.00 + 8.00 = 9,998.00, unchanged by the split. A boundary that considered
  only names held at the interval's start would have missed this action inside the replay copy.

**Example E: a 2:1 split while a buy has a partial remainder.**
- Interval sessions 5 to 9; cash 10,000.00, no holdings. The decision at the close of session 4 targets Y (`top_k = 1`,
  `cash_buffer = 0`): O1 is a value-target buy for equity × (1 − 0) / 1 = EGP 10,000.00, sized at 20.00 as the largest q
  with 20q + 2 ≤ 10,000, so q = 499. Y's volume is 500 before the split and 1,000 after it, so the 10% cap allows 50
  shares a session before and 100 after.
- Sessions 5 and 6: O1 fills 50 + 50 = 100 shares, cost 2,000 + 2 (one order ID), leaving cash 7,998.00. O1 has had an
  eligible session, so its remainder is carrying (section 5).
- Before the open of ex-date session 7:
  - O1 is cancelled (`CANCELLED_FOR_ACTION`; 100 executed, 399 remaining);
  - the split (m = 2) gives Y 200 at 10.00;
  - replacement O2 targets the remaining value 10,000 − 2,000 − 2 = 7,998.00, sized at session 7's open of 10.00 as the
    largest q with 10q + 2 ≤ 7,998, so q = 799. Its `max_wait_sessions` and `carry_sessions` are 3 (sessions 7 to 9),
    O1's remaining carry.
- Sessions 7, 8 and 9: O2 fills 100 + 100 + 100 = 300 shares, cost 3,000 + 2, leaving cash 4,996.00. O2's remainder of 499
  expires at the interval end, which is also O1's contractual end.
- End: Y 500 × 10.00 + 4,996.00 = 9,996.00 equity. Fees are EGP 4.00: O1 and O2 are two executed order IDs.
- Without a sourced 2:1 factor, O1 is cancelled with `UNSUPPORTED_ACTION_ADJUSTMENT`, no O2 is issued, and the result
  is withheld.

**Example F: a confirmed cash dividend while a buy has a partial remainder (no order event).**
- Interval sessions 5 to 9; cash 10,000.00, no holdings. X opens and closes at 10.00 through session 6 and at 9.50 from
  session 7 (the observed ex-dividend price; nothing is adjusted). X's volume is 500, so the 10% cap allows 50 shares a
  session. A confirmed cash dividend of EGP 0.50 per share has its ex-date at session 7 and its payment at session 9.
- The decision at the close of session 4 targets X: O1 is a value-target buy for EGP 10,000.00, sized at 10.00 as the
  largest q with 10q + 2 ≤ 10,000, so q = 999.
- Sessions 5 and 6: O1 fills 50 + 50 = 100 shares at 10.00, cost 1,000 + 2 (O1's one fee), leaving cash 8,998.00.
- Before the open of ex-date session 7: holders at the open are entitled to 100 × 0.50 = EGP 50.00 (a receivable). O1 is
  **not** cancelled: it stays O1, with 899 shares remaining and its carry running (it had an eligible session at 5).
- Sessions 7 and 8: O1 fills 50 + 50 = 100 shares at 9.50 = 950.00, no further fee (the same order ID): cash 8,048.00.
  At the open of payment session 9, the 50.00 is credited (cash 8,098.00); then O1 fills 50 at 9.50 = 475.00: cash
  7,623.00.
- O1's remainder of 749 (999 − 250) expires at the interval end, its own contractual end; no replacement exists.
- End: X 250 × 9.50 + 7,623.00 = 9,998.00 equity (equity counts the receivable while it is unpaid, so it is also 9,998.00
  at the close of session 7). Fees are EGP 2.00: one executed order ID. The entitlement offsets the ex-dividend drop on
  the 100 shares held at E's open; the fee is the only cost.
- Stress (`cost_stress = 2`): O1 is still 999 (10q + 4 ≤ 10,000); cash after session 6 is 10,000 − 1,000 − 4 =
  8,996.00; at the end 8,996 − 1,425 + 50 = 7,621.00; equity 2,375.00 + 7,621.00 = 9,996.00; fees EGP 4.00.
- With an unconfirmed amount or dates, the run's result is withheld (section 9); the order itself is unaffected.

**Stress (applies to Examples A to F).**
- With `cost_stress = 2`, the fee is EGP 4.00 per order. The schedule (A, then B at D2) is unchanged even if B would
  score worse under stress. Sizing includes the stressed fee.
- In Example A the switch then costs EGP 8.00.
- Example D under stress: 10q + 4 ≤ 10,000 gives 999 X, cash 6.00; after the split 1,998 × 5.00 + 6.00 = 9,996.00.
- Example E under stress: O1 is still 499 (20q + 4 ≤ 10,000); 100 fill for 2,000 + 4, cash 7,996.00; O2 targets
  10,000 − 2,004 = 7,996.00, so 10q + 4 ≤ 7,996 gives 799; 300 fill for 3,000 + 4, cash 4,992.00; end equity
  5,000.00 + 4,992.00 = 9,992.00, fees EGP 8.00.

## 12. Pre-existing issues found while specifying (not changed in this milestone)

- **Re-proposals.** The daily report re-proposes the actual portfolio at every run, whatever the strategy's rebalance
  interval. Only the paper lane waits `rebalance_sessions`.
- **Different execution definitions.** The daily lane and the runner implement different liquidity filters (20-session
  mean of `value_traded` against a `liq_window` median with a close × volume fallback) and different sizing (risk-profile
  capped equal weight against `(1 − cash_buffer)/top_k`). This is why `daily-lane/1` refuses every runner-evaluated
  strategy today.
- **Training-period trading.** `simulate_variant` starts its book at `s0` and trades through the training periods.
  Fixed-candidate test segments therefore come from a book whose positions were built in training. This differs from a
  deployment that starts flat at `T1`; the report should state which applies.
- **DSR spread.** The DSR trial-Sharpe spread uses full-period variant Sharpes against an out-of-sample Sharpe. This is
  already documented in DR-006 and DR-007, and section 8 replaces it for the policy.
- **Search-accounting Sharpes.** `search_accounting.trial_sharpes` can satisfy the D1 two-Sharpe rule with Sharpes
  supplied by the caller (review, from reading the code). It should be tied to stored trials when continuous replay
  lands.

*Review 2026-10-08 (read-only, requested as Opus):* the spec was corrected for Example B (M10), the comparable basis
(M11), book ownership and intervals cut at ex-dates (M12), and the replay's own rejection reasons and interval bounds
(L6).

*Audit of df22f11 (F8) and its review, 2026-10-09 (read-only, requested as Opus):* section 4a added (at-risk set, event
order, replacement, refusals; Examples D and E). The review checked every number of D and E. It found that the
replacement's lifetime contradicted section 5 (M2); the replacement now keeps the original's remaining lifetime on the
original's own clock. Also clarified: the factor m and cash dividends, non-session ex-dates, simultaneous actions, the
sizing price, other order forms, the only reasons `run_continuous` records itself, Example E's target (EGP 10,000 from
the sizing rule) and stress figures for D and E.

*Audit of d31b812, 2026-10-09:* section 4a said a cash dividend leaves orders unchanged while its event order cancelled
and reissued every live order. Now a confirmed cash dividend is neither a share adjustment nor an order event: live
orders keep their ID, remaining quantity and lifetime across the technical split, with one owner fee per executed order
ID; the cancel/adjust/reissue order applies to share-changing actions only. Example F (hand-calculated, base and stress)
shows the entitlement, the remaining order, its expiry and the fees. Its read-only review (requested as Opus) checked
Example F's numbers and found sections 5 and 9 not yet reconciled: section 5 now allows consecutive calls at action
boundaries, section 9 lists the replay's carried-order input (until it exists such an interval is refused), the payment
session and a dividend sharing E with a share-changing action are defined, a carried order keeps its quantity (it is
not re-sized from a value target), and the reasons `run_continuous` records are listed consistently. Still a
specification: nothing is implemented.

## 13. Implementation (2026-10-09)

**Code.**
- `execution/replay.py`: resumable orders (`OpenOrder`, `simulate(..., carried=)`, `release_open_at_end`,
  `process_from`) and opt-in fee-inclusive sizing (`fee_inclusive_targets`). Defaults are unchanged: identical results
  on 400 random cases against the committed replay, and every existing replay test passes.
- `execution/definition.py` (`execution-definition/1`):
  - decision inputs at the cutoff, ranking, targets, the replay conventions;
  - `replay_interval`, one decision interval with the section 4a boundaries;
  - `rules_in_force`, `deployment_problems` and the daily lane's `DefinitionDecision` record.
- `research/continuous.py` (`continuous-replay/1`): `SelectionSchedule`, `select_schedule`, `fixed_schedule`,
  `run_continuous`.
- `research/runner.py`:
  - `simulate_variant` uses the shared ranking and target construction with its own legacy replay conventions; its
    results and a whole run are identical to the committed runner in 13 of 13 cases
    (`docs/evidence/dr009_continuous_replay/legacy_equivalence.py`);
  - the opt-in configuration `continuous: true` adds one `continuous_candidate` trial per distinct candidate and one
    `continuous_policy` trial;
  - the `walk_forward_selection` trial is unchanged and stays a stitched diagnostic.
- `research/strategy_binding.py`: the continuous evidence unit, `daily-lane/2` and the deployment check.
- `pipeline.py`: `definition_paper_step` and `definition_proposal`. `workflow.evaluate_and_package` packages the
  continuous trial when one exists.

**Contradictions resolved while implementing.**
1. **Sizing.** Examples A to F size a buy as the largest q with price × q + fee ≤ target. The replay converted a value
   target fee-exclusively (`round_lot(target / price)`) and let available cash clip it, which leaves a one-lot
   remainder that is then rejected.
   - The shared definition sizes fee-inclusively, as the examples do (`fee_inclusive_targets`).
   - The legacy `simulate_variant` keeps fee-exclusive conversion and `carry_sessions = 0` for its existing evidence.
2. **Rebalance cadence.** Section 3 counted the cadence from each fold's first decision and also restarted it at a
   switch. The daily lane has no folds.
   - The cadence now restarts only at a switch. A fold decision that keeps the active candidate continues the cadence;
     its selection is still recorded in the schedule.
   - A one-candidate schedule is therefore an uninterrupted cadence from the first decision, which is exactly what the
     daily lane runs.
3. **Point in time.** Section 6 sized "at the decision close"; section 3 reads bars recorded by the cutoff. Decisions
   now use the closes known at the cutoff (equity and sizing), on the evaluation's knowledge clock.
   - An interval's fills and marks use the bar versions known at its end's cutoff, the next decision's.
   - A revision recorded after that cutoff therefore never changes the book a decision saw, which section 10.2 needs.
     Before the review, fills used the latest versions (review L4).
4. **Training scores (section 2).** Each candidate's `simulate_variant` replay runs on a context restricted to bars known
   at the fold's cutoff and is scored on the fold's training rows, whose labels are mature at the cutoff. The legacy
   diagnostic still scores full-period runs.
5. **Technical splits.** Section 4a recorded the first call's "data ends" rejection as `CANCELLED_FOR_ACTION`.
   - The replay now releases live orders at a split (`release_open_at_end`) instead of rejecting them.
   - The cancellation records the executed and remaining quantities and the replay's last reason as its detail.
   - The next call reads the whole interval so far as context (`process_from`), so the limit-lock test sees the same
     previous close as one unsplit call.
6. **Sourced factors and unsupported actions.** A share-changing action is applied only when it is VERIFIED. These give
   `UNSUPPORTED_ACTION_ADJUSTMENT`, so the security leaves the tradable set and the result is withheld:
   - an unverified share-changing action, or one whose result has a fractional share (cash in lieu has no sourced rule);
   - a rights issue or delisting, dated or not;
   - two actions of one security at one session;
   - any order form other than a value-target buy or a quantity sell.
   - A rename changes no position. REJECTED and SUPERSEDED records are not facts and are ignored.
7. **Unconfirmed dividends.** A cash dividend that is not VERIFIED or has no payment date is not booked.
   - On a security held at the ex-date open, it withholds the result (`DIVIDEND_UNCONFIRMED`); orders are unaffected.
   - On a security not held at that open, it changes nothing.
8. **Comparable basis (section 8).** Each `continuous_candidate` trial replays one candidate alone from the same first
   decision to the same end (aligned windows), on its own uninterrupted cadence.
   - The DSR spread takes one Sharpe per distinct definition from the family's stored SUCCEEDED candidate trials with
     the same basis hash (first decision, end, data hash, initial cash, cadence rule).
   - Approval recomputes that set and its variance from the store.
   - Trial Sharpes supplied by the caller (`search_accounting.trial_sharpes`) are not used.
   - The raw attempt count stays every family trial, errors included, plus `extra_trials`.
   - D1 is unchanged: fewer than two comparable Sharpes withhold the deflation. A single candidate therefore fails the
     DSR gate until another candidate exists on the same basis.
9. **Returns and marks.** Per-session net returns are close-to-close of marked equity, earned on each session after the
   first decision. The book holds the initial cash from that decision; its first fills are on the first test session.
   - A held security without a bar is marked at its last known close, adjusted for share adjustments booked since, and
     flagged.
   - Unknown rules, untested limit locks, unknown settlement and such marks are stored with each trial
     (`split_spec.diagnostics`; `n_unknowns`, `n_warnings`). An owned book that differs from the replay's copy withholds
     the result (`BOOK_MISMATCH`).

**Evaluation unit and deployment.**
- **One candidate** is a FIXED_CANDIDATE. Its identity body holds two things:
  - the full execution definition;
  - what was in force at the research end (`rules_in_force`): the replay rules (lot, participation cap, settlement,
    price limit, tick) by rule id and content hash, the cost profile's identity (name and content hash), and, for a
    profile that prices from rule schedules, its cost rules.
- **Several candidates** are an ADAPTIVE_POLICY: evidence, never approvable.
- **`daily-lane/2`.** An approval bound to continuous evidence whose specification carries `execution_definition` and
  `evaluated_rules` runs two functions:
  - `definition_paper_step`, a paper account that:
    - starts with the evaluated initial cash and decides every `rebalance` sessions from its first session;
    - re-derives the whole account from its first decision on every run: completed intervals on the bars known at
      their ends' cutoffs, the open one on the bars known now;
    - stores fills without a settlement date, so the book derives it from the calendar known when it is rebuilt.
      Forward use with T+2 no longer conflicts (review H1);
    - stops with `PAPER_HISTORY_CHANGED` if the re-derivation does not reproduce every stored event, or adds one on or
      before the last stored decision. A corporate action or bar revision recorded late is caught this way and never
      diverges silently or raises (review M1, P7);
    - makes a decision that fell due between runs at that session's own cutoff, after the deployment check for that
      session (review I3);
    - stops with the reason when an interval is withheld.
  - `definition_proposal`: on a decision session only, the same decision applied to the owner's actual book. A buy is
    an EGP value target with an estimated quantity.
  - No risk overlay is applied, and the report says so (`RISK_OVERLAY_NOT_APPLIED`): the owner's risk profile is not
    part of the evaluated strategy. A stopped paper account blocks the proposal (`PAPER_LANE_STOPPED`).
- **Legacy evidence** stays `daily-lane/1`, which is refused for every runner-evaluated strategy.
  - A specification that adds an execution definition to legacy evidence is a `STRATEGY_SPEC_MISMATCH`, never an
    upgrade.
  - An unbound specification never selects `daily-lane/2`.
  - Old trials, packets and approvals are not rewritten.

**Boundary questions of this milestone.**
- **Approval verification before the write transaction.**
  - The store's exclusive writer lock serialises every supported writer for the whole verify-then-write sequence:
    - `Store.open` creates `<db>.writer.lock` with O_EXCL (superseded 2026-10-16, D4: an OS lock held on that file;
      the serialisation guarantee is unchanged; see `docs/IMPLEMENTATION_LOG.md`);
    - the CLI holds it per process, and UI and API actions per call (`ui.actions._with_writer`);
    - `tx()` is `BEGIN IMMEDIATE`, and `approve` re-checks inside its transaction.
  - No `src` route writes an approval without the lock, so no interleaving is reachable. No code change.
- **Deployment compatibility.** `deployment_problems` compares only the scoped inputs the deployment would use:
  - the data origin, cost profile (name and content), broker and plan, and knowledge clock;
  - the replay rules (and, for a rule-schedule profile, cost rules) in force on the decision date, against those
    recorded at evaluation.
  - It never compares a hash of the whole database, and unrelated later records do not refuse.
  - Reasons: `EXECUTION_DEFINITION_UNSUPPORTED`, `DEPLOYMENT_ORIGIN_MISMATCH`, `DEPLOYMENT_COST_PROFILE_MISMATCH`,
    `DEPLOYMENT_BROKER_MISMATCH`, `DEPLOYMENT_KNOWLEDGE_MISMATCH`, `EXECUTION_RULES_CHANGED`.
  - Without the context the approval is refused (`DEPLOYMENT_UNCHECKED`).
- **`search-freshness/1` is kept.** Any later trial of the family, including a later continuous stage, refuses daily use
  of an approval in force until the strategy is re-evaluated. A refusal stops new proposals and new paper decisions
  only; it never sells holdings, changes the actual ledger or authorizes a different strategy.

**Independent review (read-only; requested as Opus).**
- **Confirmed:** Examples A to F, with D, E and F recomputed by hand, base and stress; replay defaults; the evidence
  binding; that nothing places an order or changes a fee label.
- **Findings, all repaired, each with a regression test and a reversal check:**
  - H1: daily-lane/2 stopped for good under T+n settlement in forward use;
  - M1: a late corporate action split or double-booked the paper account;
  - M2: fractional shares were kept;
  - M3: diagnostics were not stored;
  - M4: a split without a bar was marked at the pre-split close;
  - L1: undated rights and delistings were ignored;
  - L2: a chained replacement's wait was subtracted twice;
  - L3: a boundary split lost its limit-lock context;
  - L4: fills read later revisions;
  - L6: the cost profile was compared by name only;
  - L7: approval did not recompute the spread;
  - L8: rejected actions acted as boundaries;
  - I2: an unbound demonstration specification could select daily-lane/2;
  - I3: catch-up decisions were not checked.
- **Documented, not changed:** L5 and I1, below.

**Not done and known limits.**
- No REAL evaluation was run and nothing was approved. Corporate actions in the lab's real store are not VERIFIED today,
  so a real continuous book holding a security across one would be withheld.
- **Decision windows (L5, inherited from the runner).** The first session of a decision's window comes from the
  evaluation calendar. Universe membership, rules and corporate actions are selected by effective date, not by when
  they were recorded.
- **Earlier daily runs (I1).** A daily run issued before 23:59:59 Cairo decides on what was recorded by then; research
  uses the full cutoff. Each `DefinitionDecision` records its actual cutoff.
- **Restarting a stopped paper account.** A paper account stopped by `PAPER_HISTORY_CHANGED` is not repaired in place.
  The owner retires the approval, and a new approval starts a new account.

## 14. Repairs after the independent audit of `2423501` (2026-10-10)

The audit (read-only folder `independent_audit_claude_2423501_20261009`, not modified) found three residual boundaries.
Each has a regression in `tests/invariants/test_dr009_audit_repairs.py` that failed before its repair.

- **F1. A paper interval's uncertainty stops the whole account.** `definition_paper_step` re-derives every stored
  interval and now accumulates what each one withholds (for example an UNVERIFIED dividend recorded late inside an
  earlier interval). Any withholding is checked before a new fill or decision is written: the run returns it as
  `withheld`, writes nothing new, and a retry does the same. Stored events are not changed. A newly derived interval
  that withholds stops before its own events are written.
  - **Recovery.** Rejecting the action lets the account resume. Verifying it changes the earlier history, which gives
    the permanent `PAPER_HISTORY_CHANGED` stop (nothing is backfilled). The owner then retires the approval, and a new
    approval starts a new account.
- **F2. One spread, one evaluation context (`comparison-context/1`).**
  - **The context.** The runner records it in every continuous candidate and policy trial (`comparison_context` and
    its hash). It covers:
    - the origin and the knowledge clock;
    - every execution assumption: cost profile, broker and plan, rule origins, required cost rules, initial cash,
      research end and holdout;
    - the bar hash, the code revision, the rule versions, the universe and the context manifest;
    - the research window and the replay basis;
    - evidence hashes for when each bar version was recorded or became available, the evaluation calendar, the
      corporate actions and the effective cost identity.
  - **Who uses it.** The runner and approval verification use one selector (`comparable_candidates`): only earlier
    SUCCEEDED candidates whose valid context equals the evaluation's own supply the comparable Sharpe spread. Raw
    search counts still count every trial.
  - **Failure codes.**
    - A trial without a context (recorded before this contract) is `COMPARISON_CONTEXT_MISSING`, never comparable and
      never upgraded.
    - A context that disagrees with its own record, lacks evidence, or does not match its recorded hash is
      `COMPARISON_CONTEXT_INVALID`.
    - Since the review below, a configuration that no longer matches its `config_hash` is also
      `COMPARISON_CONTEXT_INVALID`.
  - **Consequence.** A continuous evaluation recorded at `2423501` carries no context. Its approval or paper use now
    stops at `COMPARISON_CONTEXT_MISSING` and needs a re-run.
- **F3. Value targets are kept apart from what settled cash pays for.**
  - **What the owner sees.** The `daily-lane/2` proposal keeps each evaluated BUY value target (`target_value`). It
    makes executable only the quantity one shared settled-cash budget pays for, in order, modeled fees included; the
    budget is the limit the evaluated replay applies. Each buy is FUNDED, PARTLY_FUNDED or UNFUNDED, with the
    `unfunded_value`.
  - **Proceeds.** Unsettled sale proceeds and the sales proposed in the same decision are never spent.
  - **Where it is shown.** A `FUNDING` condition names the shortfall and the pending settlements. The API (`funding`,
    `target_value`, `unfunded_value`, `Portfolio.conditions`), the browser pages and Streamlit show conditional rows,
    never drop them.
  - **The reserve.** It (`cash_buffer` × equity) is left by the targets themselves, which are sized at
    equity × (1 − cash_buffer) / top_k. It is shown as `cash_reserve` and is not subtracted a second time.
- **Wording corrected:** the present-tense "nothing produces an ADAPTIVE_POLICY" in `strategy_binding.py` and in
  READINESS now carries its date (DR-009 produces it since 2026-10-09).

**Independent review of the repairs (Opus, read-only).** F1 and F2 were confirmed; F3 was partly confirmed. These
findings were repaired, each with a regression and a reversal check:
- **F3-1 (MEDIUM):** the first repair subtracted the reserve from settled cash although the targets already leave it.
  A drift below `min_trade_frac` then showed a cash shortfall that never settles, and the owner proposal departed from
  the evaluated path.
- **F2-1 (LOW):** every corporate action of the origin entered the context hash, so a dividend dated after the research
  window made two honest evaluations of that window incomparable (fail-closed). Only actions with a date (announced,
  ex, record or payment) on or before the research end now count.
- **F2-2 (LOW):** a stored trial's configuration is re-checked against its `config_hash`.
- **F2-3 (INFO):** the context is returned in its stored (JSON) form, so in-memory and stored values compare equal.
- **Documented, not changed:**
  - F1-1: recovery of a stopped account (above);
  - F1-2: a catch-up run writes the clean interval and its legitimately due decision, then stops;
  - F2-4: older continuous evaluations stop at daily use (above);
  - minor display points: unfunded amounts include lot-rounding remainders, and REBALANCE_NOT_DUE appears in the
    conditions area on non-decision days.

Evidence: `docs/evidence/dr009_audit_repairs_2423501/`. Investment validation remains NOT VALIDATED.

### Decision time is the final 23:59:59 Cairo (2026-10-10, `execution-definition/2`)

`decision_cutoff(s)` is the last instant of session `s`'s local calendar day in Africa/Cairo: local 23:59:59 and, where
that wall time occurs twice (the October fall-back day), its **final** occurrence, as UTC; if 23:59:59 does not exist that
day it raises. `/1` used the first occurrence, up to an hour earlier on such a day, so the definition version is now
`execution-definition/2`. Stored `/1` records are preserved and are refused for deployment
(`EXECUTION_DEFINITION_UNSUPPORTED`); a `/1` evaluation that must be used is re-run. Other time helpers are unchanged.
Evidence: `docs/evidence/bars_asof_residuals_2026-10-10/`.
