# DR-009 Continuous portfolio replay for fixed candidates and adaptive selection policies

Status: **specification, NOT IMPLEMENTED** (2026-10-08). It is the next milestone. Nothing here changes the current runner.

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
  - A copy inside `simulate` never sees a split, bonus or dividend dated inside its interval. Intervals are therefore
    also cut at every ex-date of a held security, so no `simulate` call spans a corporate action. The owned book is the
    only authoritative state.

## 5. Order lifetime and partial fills (reconciled with `replay`)

The replay already defines the order lifetime:
- an order's first eligible session must come within `max_wait_sessions` sessions, or the order is rejected;
- a remainder after a fill carries for `carry_sessions` further sessions, then expires as a rejection with its reason;
- `carry_is_new_order` decides whether later fills are the same order ID for fees.

The continuous book uses those semantics, bounded by the decision schedule. There is no indefinite carrying:
- `simulate` is called once per interval, with the bars from the interval's decision session `d_j` through the next
  decision session `d_{j+1}` inclusive (exactly as `simulate_variant` passes a segment). Fills can occur on `d_j + 1` to
  `d_{j+1}`, and the decision at `d_{j+1}`'s close sees them;
- `max_wait_sessions = min(5, sessions in the interval)`;
- `carry_sessions = sessions in the interval`. It is one constant per call, counted by the replay from the order's first
  eligible session. The interval's last bar is the real bound;
- whatever is unfilled when the interval's bars end is rejected by the replay itself ("no eligible session in data after
  … (data ends …); unfilled …"). A remainder whose carry ran out gets "expired remainder …". Both are recorded with their
  reason. `run_continuous` adds no reason text of its own;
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

Synthetic FIXTURE inputs for all three examples:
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

**Stress (applies to Examples A to C).**
- With `cost_stress = 2`, the fee is EGP 4.00 per order. The schedule (A, then B at D2) is unchanged even if B would
  score worse under stress.
- In Example A the switch then costs EGP 8.00.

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
