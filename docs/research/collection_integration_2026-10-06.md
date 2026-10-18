# Collector integration and data-blocker evidence (2026-10-06)

This covers integrating the owner's local research collector (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1`)
into source staging, and the evidence gathered on each data blocker.

**Readiness is three separate things:**
- **Software readiness** is covered by the tests and self-check.
- **Data readiness** is covered by this document and the usage matrix.
- **Investment validation** is NOT established for anything.

Nothing below is a forecast, a backtest result or advice.

## 1. Integration design (smallest maintainable path)

- **Adapter.** `src/egxlab/staging/collection.py` (CLI `egxlab staging import-collection --collector-root <...>/data`) reads the
  collector's state directory and stages each capture through the existing `put_series` / `put_issue`. There is no second
  ledger, execution engine or scheduler.
- **Read-only.** The adapter never writes to the collector (a test compares every file's bytes before and after an import).
  The collector keeps its own Windows task and state.
- **Preserved per series.**
  - Raw sha256, re-hashed from the collector's content-addressed `raw/` store.
  - Capture and attempt ids, URL, fetch time (UTC) and HTTP date.
  - Mapping hash and mapping observation time.
  - Parser/quality status, flags and errors.
  - Currency, price basis and the source's own date label for every bar.
  - Provider events, which are kept and never applied.
- **Separate observations.** Each capture is its own series. Nothing is merged, missing OHLC is never filled, and quotes are
  never used as history.
- **Rows rejected, with counts:**
  - labelled after the capture's fetch day (look-ahead);
  - with no or a nonpositive close;
  - carrying another ISIN.

  An isolated stray row is a WARNING. Stray rows above 1% of a capture are BLOCKING for that series.
- **Idempotent and resumable.** A re-import inserts 0 series and 0 issues. An import interrupted mid-way completes on re-run
  without duplicates. Both are tested, the first also on the real collector state.
- **Not re-staged.** The collector's three archives are byte-identical (sha256) to the three Kaggle zips that
  `staging import-pilot` already stages, so their derived views are not staged again.

**First real import (research home `data/research_home_v3`, git-ignored):**
- 34 captures: 15 EGX histories, 18 Yahoo histories, 1 EGX market snapshot.
- 245 series staged: 23 histories plus 222 quotes; 244 issues.
- 124 Yahoo rows rejected (missing or nonpositive close).
- 10 empty or failed captures:
  - Yahoo 404 "symbol may be delisted" for KRDI, BONY, AIDC, KASABF, ACAP, CPME and ACTF. EGX itself lists these, and EGX
    serves histories for most of them, so these are gaps in Yahoo's coverage, not delistings.
  - EGX returned no history for BONY (quarantined), ACTF, and the one corporate bond (ISIN EGB69881L018).

## 2. Adjustment basis (event-specific evidence only)

**What the EGX `price-volume-points` close shows (determination `2026-10-06.3`, status `EMPIRICAL_EVENT_EVIDENCE`).** At each
provider-reported split/bonus inside a series' window, the log move from the last bar before the ex-date to the first bar on or
after it is tested against two hypotheses, scaled by the series' robust daily sigma × sqrt(sessions spanned):
- **as-traded:** the price falls by the event ratio;
- **continuous:** adjusted, or no event at all.

| Result | Condition |
|---|---|
| DROP_SEEN | Only the as-traded hypothesis fits (residual ≤ 4) |
| NO_DROP | Only the continuous hypothesis fits |
| INCONCLUSIVE | Both fit or neither fits (for example a 10:1 move for a reported 2:1), a gap over 5 sessions, overlapping actions within 10 days, or no sigma |

The bound is a **heuristic**: its error rates are not validated.

| Security | Event | z (as-traded) | z (continuous) | Result |
|---|---|---:|---:|---|
| COMI | 11:10, 2025-12-17 | 1.90 | 8.2 | DROP_SEEN |
| INFI | 1.1, 2024-02-08 | 0.79 | 6.6 | DROP_SEEN |
| INFI | 1.15, 2025-02-20 | 0.17 | 8.4 | DROP_SEEN |
| INFI | 1.4, 2026-02-18 | 0.42 | 21.1 | DROP_SEEN |
| ARAB | 6:1, 2024-05-14 | 1.77 | 98.7 | DROP_SEEN |

**What this does and does not establish.**
- **Established:** it supports one claim per event, that the close was not split/bonus-adjusted at those dates.
- **Not established:**
  - dividend treatment;
  - the convention before, between or after the events;
  - anything about series without a conclusive event.
- **Consequences:**
  - Every staged series keeps `price_basis` UNKNOWN.
  - `basis_status` records the series' own result: EVENT_CONSISTENT (COMI, INFI, ARAB), ROUTE_INFERRED (all the others) or
    CONTRADICTED (would raise a BLOCKING `BASIS_CONTRADICTED`).
  - *Update 2026-10-08 (research home v9, section 19):* with the 7 Oct backfills, IFAP, LUTS and MPCO are also EVENT_CONSISTENT
    (10 of 10 tested events at 6 names: the five above plus MPCO 2, IFAP 2 and LUTS 1). The determination is unchanged;
    the per-series results are in staging (`provenance.event_drop_tests`).
  - Yahoo event lists come from the app's own parse of Yahoo's raw payload. They are unverified, and an empty list does not
    establish that no action occurred.

**Yahoo chart close (INCONSISTENT).**
- It equals the EGX close except in windows of about 3–60 sessions just before each event, where it is divided by the event
  ratio:
  - COMI ×1.100, 2025-12-08..16;
  - INFI ×1.400, 2026-02-09..17;
  - ARAB ×6.000, 2024-05-07..13.
    - *Correction 2026-10-18:* "×6.000" is a rounded description, not an exact factor. External research gives the
      EGX/Yahoo ratio over 7-13 May 2024 as 6 to 6.0000111606… (50-digit Decimal, independent lead check), and finds
      two further ARAB windows: 9-16 Mar 2025 (about 1.4547) and 24-31 Mar 2026 (about 1.2954, residual unresolved).
      See `docs/research/corporate_action_evidence_intake_2026-10-18.md`. The event test results above are unchanged.
- Outside those windows it is not adjusted for the same events. `adjclose` is additionally dividend-adjusted.
- Agreement with EGX: 87–98% of overlapping days within 0.5%.
- Yahoo series are NOT_SUITABLE for returns.

**Independence.** Kaggle `mahmoudalrefaey/...` states Yahoo Finance as its source, so it is not independent of Yahoo. Nothing here
corroborates EGX independently.

**History of this determination.**

| Version | Rule | Superseded because |
|---|---|---|
| `.1` | 10% tolerance | Could not separate adjusted from as-traded prices for small ratios |
| `.2` | Nearest hypothesis | No absolute fit bound: accepted a 10:1 move for a 2:1 event |
| `.3` | Current | — |

Both earlier versions were superseded after independent reviews.

## 3. Snapshot date labels (4 vs 5 October)

The market-watch snapshot fetched 2026-10-06 06:53 Cairo labels all 222 rows with `lastTradeDate` 2026-10-04 and `writeTime`
2026-10-05 15:35. For the 12 securities with an EGX history:

- **Nine are `QUOTE_IS_SESSION_AFTER_LABEL`.** All of the following hold:
  - the quote's `prevClose` equals the history close at the label (for example COMI: 126.99 = 126.99; close 126.05);
  - the quote traded (trades > 0);
  - its write date (5 October) is exactly the next calendar session after the label;
  - the history has not yet published that session, so there is no contradiction (`NOT_YET_PUBLISHED`).
- **One is `QUOTE_EQUALS_HISTORY_AT_LABEL`.** It is an illiquid name with an unchanged price, so no inference is made.
- **Two are UNEXPLAINED.** These are CPME and INFI, whose histories have gaps.

**How it is applied.**
- Every quote keeps its source label, and nothing is shifted.
- Explained conflicts are scoped to the quote series. Unexplained ones stay ISIN-wide.
- `writeTime` has no stated timezone, so only its date is used.
- The candidate session is PROVISIONAL while the calendar is unverified.

**Not generalised.** This is evidence about this route on these dates. It is not a rule for every historical date.

**Corroboration from a second provider (evening of 6 October, section 15).** The eight Yahoo histories captured at 20:30 Cairo
carry a filled 5 October bar. For 8/8 of them, Yahoo's 5 October close and volume equal the probe's quote labelled 4 October,
and Yahoo's 4 October close equals that quote's `prevClose`. The evening snapshot repeats the pattern one day later: every row is
labelled 5 October and written 6 October. Both observations agree that `lastTradeDate` trails the session the row describes by
one session on this route. The finding stays PROVISIONAL: Yahoo is quarantined (instrument-type metadata) and assigns its own
dates, and the calendar is unverified. Labels are still kept as the source gave them.

## 4. Calendar: 6 vs 8 October

No official EGX text was obtainable. www.egx.com.eg resets every TCP connection from this PC, and beta.egx.com.eg returned a WAF
"Request Rejected" page to a robots.txt request (see `official_evidence_2026-10-06.md`).

- **Government sources.** The 8 October holiday rests on a Prime Minister's decision (public sector) and a central-bank notice;
  these are not exchange notices.
- **What will show whether 6 October was a session:**
  - the collector's scheduled 20:30 Cairo evening snapshot of 6 October, compared with that day's 06:53 pre-open probe (both
    preserved);
  - the EGX history's next refresh.

  Both are observations to investigate, not proof.
- **Result of the first comparison (section 15).** The evening snapshot of 6 October moved to a new session: 220 of the 221
  instruments present in both snapshots were written on 6 October, with a `prevClose` equal to the probe's close and fresh trades
  and volumes. That is consistent with 6 October being a trading session on this route, as the government's move of the holiday
  to 8 October suggests. The verdict is MIXED under the comparison's strict rule (one chain break, one instrument missing) and
  PROVISIONAL. The EGX history route has not yet published 5 or 6 October, so the second check is still open, and 8 October is
  untested.
- **Related pattern in the EGX history (found by the dated-return profile, section 10).** Three 2026 holidays the aggregator
  calendar lists mid-week (17 Jun, 30 Jun, 26 Aug) carry EGX history bars, while the following Thursday is missing each time.
  That is consistent with mid-week holidays moved to Thursday, as the government did for 6 → 8 October. It is circumstantial
  and does not settle October.
- **Status.** Both rows stay CONFLICT, and calendar-based counts stay PROVISIONAL.

## 5. Yahoo `MUTUALFUND` metadata

Every Yahoo `.CA` capture reports `instrumentType: MUTUALFUND`, including COMI, ETEL and TMGH. Yahoo's long names are companies
(S.A.E.), and EGX's own snapshot gives these instruments symbol type `C`. The identity mapping is consistent: daily volumes equal
the EGX volumes on 85–97% of overlapping days.

This looks like a provider-wide classification error. It is kept as a series-scoped BLOCKING issue, because no metadata exception
has been approved. In any case it does not matter for research use, since Yahoo's basis is inconsistent. Yahoo also reports CFGH
in USD. EGX's mapping lists CFGH as USD as well, so the currencies agree, and CFGH is excluded as a USD line.

## 6. Identity, listings and currencies

- **Current listing only.** Identity evidence is today's 222-row snapshot: 213 EGP, 9 USD, and 1 corporate bond with no Yahoo
  ticker. No historical security master, listing or delisting dates, or identifier-change history was obtainable.
- **Consequences.**
  - Every research result carries a survivorship-bias condition.
  - Admission keeps blocking on "no dated identity evidence covering" each series' start.
- **USD lines** are excluded from research and recommendations (no FX or fee support).

## 7. Corporate actions

- **Only provider records.** The only event records are provider events (Yahoo, Kaggle). They have no announcement or
  entitlement dates and are unverified. They are kept per series and never applied.
- **Masking.** Research masks the return on the first bar on or after each split/bonus ex-date, and unexplained moves above 25%.
  Dividend ex-dates are listed separately, and returns are price returns.
- **No event source** exists for KRDI, AIDC, KASABF, ACAP and CPME. Their series are NOT_SUITABLE for research, because their
  basis is untested and small bonus drops would go unmasked.
- **No official sources were reachable.** The EGX disclosure archive and the CIB report page (bot check) were unavailable. The
  homepage headline sample is not used as history.

## 8. Tick, lot and settlement rules

These are unchanged: all UNVERIFIED, because the official pages are unreachable from this PC (see `official_evidence_2026-10-06.md`
for leads). Execution backtests therefore stay DISABLED.

## 9. Coverage and admission matrix

Run `egxlab staging matrix`. Outputs are in `data/research_out/matrix.{json,csv}`; this was the state on 2026-10-06, under
determination 2026-10-06.3.

| Intended use | Securities | Basis |
|---|---|---|
| Captured (any source) | 222 | Current snapshot, plus histories and archives |
| Close-only research (`SUITABLE_LIMITED`) | **3** | COMI, INFI, ARAB. Their EGX histories are event-consistent on their own data, raw re-hashed, parse reconciled, current derivative, no applicable BLOCKING issue |
| OHLC research | 0 | EGX history has no open/high/low; Yahoo basis is inconsistent; Kaggle basis is unknown |
| Execution backtest | 0 | Tick, lot and settlement are not VERIFIED |
| Recommendation | 0 | Admission gates unchanged |

**Eligibility counts over the day:**

| Stage | Close-only research | Change |
|---|---:|---|
| First integration (`eba5cb6`) | 13 | |
| After review 1 (`1458296`) | 8 | Series needed an own event or a provider event source |
| After review 2 (`af99da3`) | 3 | Event consistency on the series' own data is now required; empty provider event lists no longer count as coverage |
| After review 3 (this revision) | 3 (unchanged) | Two-way raw reconciliation, capture-level quarantine and full derivation identity added; all 23 real history captures still reconcile, and none of the three is quarantined or quality-inconsistent |

**Research is blocked fail-closed** by:
- every applicable BLOCKING issue except the explicit recommendation-only kind (`SESSION_LABEL_UNVERIFIED`, which applies to quotes
  only), including `COLLECTOR_QUARANTINE`, `BASIS_CONTRADICTED` and `RAW_PARSE_MISMATCH`;
- a parse that does not reconcile with the raw payload;
- a superseded derivative.

**Conditions attached to the 3:**
- current listing only;
- basis evidence is event-specific;
- corporate-action coverage is unverified;
- masked sessions are kept for investigation;
- source-use rights are the owner's decision.

## 10. Research output: close-only profile (descriptive, censoring explicit)

Produced by `scripts/research/close_only_profile.py` (revised after review 3, section 14, and the review of 41f5784, section 16).
- **Each return is dated.** It carries its anchor date (the starting close), its end date and the sessions it spans under the
  lab's calendar. That calendar is UNVERIFIED and lists holidays for 2026 only; earlier sessions are counted on weekdays, so a
  gap there may be a holiday or missing data. Gaps are UNRESOLVED and never assumed continuous.
- **Calendar classes (both endpoints checked first).**
  - OFF_CALENDAR: either endpoint is a day the calendar does not count as a session, even when the interval contains one
    counted session. This is a conflict between the source's observation and the calendar.
  - CALENDAR_UNCERTAIN: an endpoint or a spanned day has uncertain status (6 or 8 Oct 2026).
  - DAILY: exactly one session spanned, otherwise.
  - GAP: more than one session spanned, otherwise.

  The four classes partition all returns. OFF_CALENDAR and CALENDAR_UNCERTAIN returns are listed in `calendar_flags`. They stay
  out of daily segments and every annualisation, and the observations are kept.
- **Masks are a separate flag.** A mask is the first bar on or after a provider event ex-date, or an unexplained move above 25%,
  listed with its raw move. A masked return keeps its calendar class and is counted in `masked_returns` as well.
- **Calendar status** is derived for each series' observed period: VERIFIED only with a VERIFIED calendar whose holiday list
  covers the period and has no uncertain date in it. Otherwise it is PROVISIONAL with every reason, including the part of the
  period outside the coverage.
- **Segments.** The longest run of consecutive unmasked DAILY returns: anchor date, end date, observation count (closes) and
  return count are given separately. Its annualised volatility is sqrt(250) × the daily standard deviation; the 250-session year
  is an assumption and continuity rests on the provisional calendar.
- **Withheld.** Full-period return and drawdown are withheld whenever a session is masked; otherwise the status names the
  unresolved gaps and calendar-flagged returns they span.
- **Censored volatility, time-scaled.** Unmasked DAILY and GAP returns, a k-session return counting as k sessions:
  sqrt(250 × Σr² / Σk), zero mean assumed. Calendar-flagged returns have no reliable count and are left out.
- **Volume.** Missing volume stays missing; only an observed 0 is a zero-volume day. Close × volume is a traded-value PROXY, not
  verified executed turnover.

Research home v8, after the review of 41f5784 (`data/research_out/close_only_profile_v8_calendar.csv`; the earlier
`close_only_profile_v8.csv` is kept):

| Ticker | Obs. / returns | Daily / gap / off-calendar / calendar-uncertain (masked, separately) | Masked moves (kept) | Full period | Longest daily segment (anchor..end) | Seg. obs. / returns | Seg. vol % (250d) | Seg. return % | Seg. max DD % | Censored vol % (time-scaled) | Median close × volume proxy (EGP m) |
|---|---|---|---|---|---|---|---:|---:|---:|---:|---:|
| COMI | 706 / 705 | 667 / 32 / 6 / 0 (1) | 2025-12-17 event −11.7% | WITHHELD | 2024-10-07..2024-12-31 | 62 / 61 | 19.9 | −7.6 | −10.0 | 29.2 | 252.38 |
| ARAB | 706 / 705 | 667 / 32 / 6 / 0 (1) | 2024-05-14 event −83.9% | WITHHELD | 2025-10-12..2026-03-16 | 109 / 108 | 48.8 | 23.5 | −33.2 | 52.6 | 15.63 |
| INFI | 707 / 706 | 669 / 31 / 6 / 0 (3) | 2024-02-08 −10.3%; 2025-02-20 −12.8%; 2026-02-18 −29.1% (events) | WITHHELD | 2025-10-12..2026-02-17 | 90 / 89 | 44.9 | 24.6 | −13.7 | 52.2 | 4.10 |

What the endpoint check changed relative to v7/v8 before the fix:
- **Six returns per series are now OFF_CALENDAR, up from three.** They are the returns into and out of the bars on 17 Jun, 30 Jun
  and 26 Aug 2026, which the calendar lists as holidays.
- **30 Jun → 1 Jul was DAILY and is the real instance of the reviewer's edge case.** The other two returns out of those bars
  were GAP.
- **Segments and their statistics are unchanged.**
- **Censored volatility moves by 0.1–0.2 points.**
- **The daily counts include masked DAILY returns now.** Masks no longer replace the calendar class. INFI's +2 is its 3 masked
  DAILY returns counted, less the 30 Jun → 1 Jul return; COMI and ARAB net to 0.
- **The calendar status names the period outside the holiday coverage** (2023-10-08..2025-12-31).

The previous version reported segments of 250–575 "sessions" (e.g. COMI 2023-10-09..2025-12-16). Those segments ran across 30+
unresolved gaps, and their start dates omitted the anchor close. They are replaced by the table above.

**What the dated returns show about the data (evidence, not a calendar decision):**
- **Route-wide gaps.** All three series share the same gaps, e.g. 2023-12-28 → 2024-01-14 (11 weekday sessions) and 2024-06-13
  → 2024-06-23 (6). Gaps shared across securities point to the history route (or to holidays not in the 2026-only calendar), not
  to the securities.
- **Bars on listed 2026 holidays.** Every series has a bar on 2026-06-17, 2026-06-30 and 2026-08-26, which the aggregator calendar
  lists as holidays. Each time, the following Thursday (2026-06-18, 2026-07-02, 2026-08-27) is missing instead. This is consistent
  with those holidays having been moved to Thursday, the same pattern as the open 6 vs 8 October question (section 4). It is
  evidence that the aggregator dates may be wrong for moved holidays. The calendar file is NOT changed: confirmation needs an
  official EGX notice.

**Reading notes:**
- These are nominal EGP price returns (no dividends) over a period of high inflation and currency depreciation in Egypt.
- Segment figures describe that sub-period only.
- This is not a strategy test.

## 11. Collector schedule

The collector's own task, `EGX-Research-Collector-v1`, reads back from Task Scheduler as follows:
- action: Windows PowerShell running `Run-Collection.ps1 -BatchSize 10 -SnapshotPhase Evening`;
- trigger: 20:30 Cairo daily, 2026-10-06 to 2026-11-04;
- ownership marker in its Description;
- before its first trigger: LastRunTime unset and LastTaskResult 267011 ("has not yet run").

It is separate from the app's temporary `EGXQuantLabSelfTest-*` task, which was removed after the 2026-10-06 pilot and is
confirmed absent. Nothing was registered, moved or changed for the collector.

**First scheduled run (observed, section 15).** It ran at 20:30 Cairo on 6 October (run folder `20261006T173002036Z`, 29 s).
Afterwards Task Scheduler read State Ready, LastRunTime 2026-10-06 20:30, LastTaskResult 1, next run 2026-10-07 20:30, 0 missed.
The result 1 comes from the public-document step only (a CIB source cooldown set by an earlier denial); the data steps exited 0.

EGX budget note: by 06:53 Cairo the collector had used 20 of its own 25 EGX calls for the Cairo day, and the evening snapshot needs
5 (222 rows at 50 per page). No extra EGX requests were made from the app, so the evening snapshot is not starved.

## 12. Independent review (Opus, read-only) and what changed (record; several fixes were revised again in section 13)

The review of commit `eba5cb6` found:

| Finding | Severity | Status |
|---|---|---|
| The 10% event tolerance could not tell adjusted from raw prices for small ratios | HIGH | Fixed: discriminating log test with a 3-sigma testability floor |
| RAW was applied to series with no testable event, and a contradiction was only a warning | HIGH | Fixed: TESTED_RAW vs ROUTE_INFERRED_RAW; BLOCKING `BASIS_CONTRADICTED` |
| Revised determinations did not revoke older series | MEDIUM | Fixed: superseded check in admission and the matrix |
| The label inference could clear a lagging history | MEDIUM | Fixed: requires the exact next calendar session and a consistent history close |
| Masks missed events when the name did not trade on the ex-date; masks were per-series only; research allowed series with no event source | MEDIUM | Fixed: first bar on or after the ex-date, pooled per ISIN, no-source series excluded |
| Collector quarantine on EGX rows was only a note | MEDIUM | Fixed: BLOCKING `COLLECTOR_QUARANTINE` |
| An interrupted run can leave a snapshot's conflict issues unwritten until re-run, and "fewest reasons" can prefer an older clean capture | LOW | Accepted and documented: a re-run completes, and stale captures carry a STALE reason |

The reviewer also confirmed:
- the adapter is read-only;
- reading while the collector writes is safe;
- issue scoping is correct for the other issue kinds;
- there is no current path from staging to the daily lane.

Effect: close-only research went from 13 securities to 8. The tested basis covers 3 securities; the route-inferred basis covers 5
more that have an event source.

## 13. Second external review (Codex, `collector_review_20261006`) and what changed

The reviewer reproduced five failures at `1458296` with synthetic fixtures. Each is now a regression test in
`tests/unit/test_collection_adapter.py`.

| # | Failure | Fix | Regression |
|---|---|---|---|
| 1 | A series with BLOCKING `COLLECTOR_QUARANTINE` stayed SUITABLE_LIMITED | Research is blocked by every applicable BLOCKING issue except the explicit recommendation-only kind (fail-closed). `COLLECTOR_QUARANTINE` and `BASIS_CONTRADICTED` are named in `INTEGRITY_KINDS` | `test_quarantined_egx_history_is_not_research_suitable` (130 sessions; minimum unchanged at 120); `test_any_unlisted_blocking_kind_also_blocks_research` |
| 2 | A revised determination with an unchanged result kept the old series id and stayed superseded after re-import | Raw-source identity (`raw_key`) is separated from derived-series identity. The derivation (adapter, re-parse, determination version, event-test parameters, mapping hash, rows.csv hash, events hash, quality status) is part of the immutable series id. Previous derivatives are kept; the current one is selected explicitly in the append-only `staged_series_selection` table (migration 003). Admission and the matrix ignore superseded derivatives | `test_revised_determination_creates_a_new_current_derivative_and_keeps_the_old[EVENT_CONSISTENT / ROUTE_INFERRED]` |
| 3 | An edited CSV with intact raw bytes passed as verified | The app re-parses every raw payload itself (`egxlab-reparse/1`: EGX `data[]`, Yahoo `chart`). Staged rows (dates, closes, volumes) and collector split events must match it, or the series gets BLOCKING `RAW_PARSE_MISMATCH`. Admission adds `PARSE_UNVERIFIED`; research needs a reconciled parse. All 23 real history captures reconcile (`MATCH`) | `test_csv_edited_while_raw_bytes_intact_is_a_parse_mismatch` |
| 4 | A reported 2:1 event with a 10:1 move gave DROP_SEEN / TESTED_RAW | Two-hypothesis residual bounds, with INCONCLUSIVE when neither or both fit, plus gap, overlap and no-sigma handling, labelled heuristic. The determination is narrowed to event-specific evidence; no series is staged RAW | `test_oversized_move_gap_and_overlap_are_inconclusive_not_drop_seen`; `test_contradicted_basis_blocks_research` |
| 5 | A masked −40% day vanished into a 0% drawdown | Masked moves are kept and listed. Full-period metrics are withheld when any session is masked. Contiguous-segment statistics are labelled. Censored volatility is labelled. The "last 250 retained returns" figure is removed | `test_profile_withholds_full_period_metrics_when_a_move_is_masked` |

**Rerunning the reviewer's own `isolated_audit.py`** against the fixed code (a copy writing to a scratch folder):
- Items 1, 3, 4 and 5 now come out NOT_SUITABLE, MISMATCH detected, INCONCLUSIVE and WITHHELD.
- Item 2 still prints the old version, because the script reads the first matching series without asking which derivative is
  current. After re-import both derivatives exist and the new one is current, which the parametrised regression asserts.

**Also from the review:**
- Calendar and date-label findings are marked PROVISIONAL while the calendar is unverified.
- An unchanged evening snapshot would not distinguish a holiday, a stale feed, a collection failure or no trading.
- Provider event lists are not treated as complete coverage.


## 14. Third external review (Codex, `collector_review_af99da3`) and what changed

The reviewer confirmed the revised determination selection, edited-close rejection, oversized-event handling and masked-crash
reporting, and found four further problems with offline synthetic counterexamples, plus a handoff contradiction. Each
counterexample is now a regression test in `tests/unit/test_collection_adapter.py`.

| # | Failure at `af99da3` | Fix | Regression |
|---|---|---|---|
| 1 | Reconciliation checked staged rows against raw in one direction and only close (and volume when both had one): a deleted row, invented open/high/low on the close/volume route, or an erased volume still gave `MATCH` (the invented OHLC even made OHLC research SUITABLE_LIMITED) | `egxlab-reparse/2` reads every raw record (index, date, ISIN, every field the format provides). `expected_from_raw` derives what staging must contain using only the raw records and the adapter's row rules. Every rejection must be a reason the raw record itself shows: foreign ISIN, bad date, date after fetch, missing or nonpositive close, or an identical duplicate. `reconcile` then requires both directions: every usable raw record staged exactly once (omissions are named, with the derived row's fate) and every staged bar backed by a usable record. Every field must match with strict null semantics (missing ≠ 0). No field the format does not provide is allowed: EGX `price-volume-points` is close/volume only. Conflicting raw duplicates fail. A raw-valid row that the collector's CSV excludes by row state also fails (fail-closed) | `test_derived_csv_omissions_inventions_and_field_edits_fail_reconciliation[deleted_row / invented_ohlc / erased_volume / altered_volume / excluded_by_row_state]`; `test_raw_records_the_source_itself_rejects_are_accounted_for`; `test_baseline_suitable_capture_reconciles_in_both_directions` |
| 2 | quality.json `QUARANTINED` with rows still `PARSED_RESEARCH_ONLY` stayed research-suitable | `quality_state` reads quality.json (status, counts, errors), the provenance's parser status and the rows' states together. BLOCKING `COLLECTOR_QUARANTINE` applies when the capture OR any row is quarantined (both sources). BLOCKING `QUALITY_INCONSISTENT` applies when the inputs contradict each other (status vs rows, status vs provenance, counts vs rows, row_count vs raw records, errors under a parsed status). BLOCKING `QUALITY_STATE_UNRECOGNISED` applies when quality.json is missing or its state is unknown | `test_capture_level_quarantine_and_contradictory_quality_block_research[4 cases]` |
| 3 | Changing quality errors (same status) or the calendar kept the same series id and the old evidence | The derivation now hashes every effective input: adapter and parser versions, staged row states, the full basis determination, the effective calendar (`EgxCalendar.fingerprint`), the complete provenance, quality and collector-event records, rows.csv bytes and tested events. An existing id must carry identical content, else `StagedSeriesConflict` (nothing written). Where the collector folder was read from is an occurrence record (append-only `staged_series_occurrence`, migration 004), not content. Earlier derivatives and selection history stay append-only | `test_quality_revision_creates_a_new_current_derivative`; `test_calendar_revision_changes_the_derivative_identity`; `test_existing_id_with_different_content_is_refused_and_occurrences_are_recorded` |
| 4 | The profile called observations across a long missing interval one contiguous segment, annualised it as daily, and its segment start omitted the anchor close | Section 10: dated returns (anchor, end, sessions spanned), segments only over consecutive DAILY returns, anchor date and separate observation/return counts, no daily annualisation across gaps, time-scaled censored volatility, provisional calendar status, missing volume kept distinct from 0, close × volume labelled a proxy | `test_profile_breaks_segments_at_gaps_and_keeps_the_anchor_date`; `test_profile_keeps_missing_volume_distinct_from_observed_zero`; `test_profile_withholds_full_period_metrics_when_a_move_is_masked` |
| 5 | The handoff's "resolved" list still said the history basis is as-traded and the label lag explained | Replaced with event-specific consistency (price basis UNKNOWN) and provisional label inference; stale test counts and the identity description corrected | (documentation) |

**Rerunning the reviewer's `review.py`** against the fixed code (a copy writing to a scratch folder):

| Case | Parse | Close-only research | OHLC research | Issues on the series |
|---|---|---|---|---|
| baseline | MATCH | SUITABLE_LIMITED | NOT_SUITABLE | none |
| edited close / deleted row / invented OHLC / erased volume | MISMATCH | NOT_SUITABLE | NOT_SUITABLE | `RAW_PARSE_MISMATCH` |
| capture-only quarantine | MATCH | NOT_SUITABLE | NOT_SUITABLE | `COLLECTOR_QUARANTINE`, `QUALITY_INCONSISTENT` |

Other results of the rerun:
- **Quality revision:** a new series id carrying the new errors.
- **Calendar revision:** a different series id.
- **Gapped profile:** the segment is 2026-03-01..03-03 (3 observations, 2 returns), with no annualised volatility and 1
  unresolved gap flagged.
- **Masked crash:** still WITHHELD.
- **Oversized event:** still INCONCLUSIVE.

**Real data (research home `data/research_home_v7`).** All 23 history captures reconcile two-way, with 0 omitted, 0 unexpected
and no unsupported fields; 124 Yahoo records are rejected for no close, a reason the raw records show. Eligibility is unchanged:
- close-only research: 3 (COMI, INFI, ARAB);
- OHLC research: 0;
- execution backtest: 0;
- recommendation: 0.

The REAL-mode daily report is 222/222 ABSTAIN (`docs/evidence/collection_e2e_2026-10-06.json`, schema `/3`).

## 15. The collector's first scheduled run and 6 October session evidence (PROVISIONAL)

**The run.** `EGX-Research-Collector-v1` fired at 20:30 Cairo on 6 October (run folder `20261006T173002036Z`, finished after
29 s). The app read its folders and did not change the task, its schedule, budgets or data.

| Step | Result |
|---|---|
| Market-watch snapshot, evening phase | Succeeded, HTTP 200, capture `20261006T173002382026Z_35`: 5 pages, 221 rows; EGX calls 25/25 for the Cairo day |
| Yahoo backfill (10) | 8 captured and quarantined (`instrument_type_mismatch`, as before), 2 HTTP 404 (KORA, GGRN); Yahoo calls 25/25 |
| EGX history | 0 attempted: the EGX daily cap was already reached, so the history route was not refreshed |
| Public documents | Exit 1: the CIB source is in a cooldown until 2026-10-07 03:48 UTC, set by an earlier denial. No HTTP 401/403/429 occurred in this run |

**Method.** `scripts/research/snapshot_session_evidence.py` compares the 06:53 probe (`..._10`) with the evening snapshot
(`..._35`). It reads every value from the raw pages after re-hashing each one (5/5 MATCH in both snapshots) and cross-checks the
collector's rows.csv in both directions (0 differences in either snapshot; the adapter itself only re-hashes snapshot pages,
which the matrix reports as `RAW_VERIFIED_PARSE_UNCHECKED`). The evening snapshot was fetched after the assumed publication time
(14:30 close + 60 min). Classes and the verdict rule are in the script's docstring; they were fixed by tests before the real data
was read. Public result, counts and identifiers only: `docs/evidence/session_evidence_2026-10-06.json`.

| Class | Instruments |
|---|---|
| ADVANCED_TO_DAY: written on 6 Oct, `prevClose` = the probe's close, traded | 220 |
| ADVANCED_CHAIN_BREAK: written on 6 Oct, `prevClose` differs from the probe's close | 1 (EGX30ETF, an ETF) |
| MISSING_AFTER: in the probe, absent from the evening listing | 1 (EGSA, US$-quoted) |
| UNCHANGED, ADVANCED_TO_DAY_NO_TRADES, other | 0 |

**Verdict: MIXED, PROVISIONAL.** The strict rule needs every instrument to advance and none to be missing. What the counts show:
- The route moved to a new session written on 6 October 15:34 for 220 of the 221 instruments present in both snapshots.
- The values are fresh, not carried over: 0 of 220 repeat the probe's volume, 2 repeat its trade count, and every row has at
  least 2 trades. COMI, INFI and ARAB all advanced with an intact chain.
- This is consistent with 6 October being a trading session. It contradicts the aggregator holiday on 6 October, and it agrees
  with the government's move of the holiday to 8 October.

**Re-run under the stricter classifier (schema `/2`, section 16).** The classifier now requires valid timestamps, a positive
price chain, a trade count and a changed activity field, and it reports session activity apart from instrument anomalies. Re-run
on the same two captures, it gives FRESH_ACTIVITY_OBSERVED (PROVISIONAL): 220 of 221 compared instruments have fresh activity,
and EGX30ETF's chain break and EGSA's absence are listed separately. Every one of the 220 changed at least 3 activity fields
(volume and value in all 220, trades in 218). Public summary: `docs/evidence/session_evidence_2026-10-06_v2.json`; the `/1`
summary above is kept. Schema `/3` (section 17) adds numerical-domain and full-chronology checks and gives the same counts.

**Why it stays PROVISIONAL:**
- the lab calendar is not VERIFIED (2026 is CONFLICT);
- `writeTime` carries no timezone;
- this is one public website route, not an exchange notice;
- the EGX history route has not yet published 5 or 6 October;
- 8 October is untested.

The calendar file, admission and every recommendation are unchanged. The owner can still confirm the calendar from an exchange
notice with `staging calendar-confirm`.

**Open points from the comparison:**
- **EGX30ETF.** Its evening `prevClose` is not the probe's close. Whether this route sets an ETF's reference price differently
  is unexplained; nothing is inferred.
- **EGSA.** It is absent from the evening response. That response is an observed source set of unverified completeness. Neither
  snapshot has a row with zero trades, so the route may list only instruments that traded. EGSA's absence may therefore mean it
  did not trade, or was not served, on 6 October. Absence is not evidence of delisting: EGSA stays in the security master and
  goes to the identity review. The collector's universe (222) is taken from this route, so its completeness is unverified too.
- **Labels.** Every evening row is labelled 5 October and written 6 October. This is the same one-session lag as the probe,
  corroborated by Yahoo in section 3.

**Yahoo, secondary.** The eight new Yahoo histories carry a 6 October record with no close or volume. The morning captures had
the same kind of empty record for 5 October, which was filled by the evening. So Yahoo created a 6 October record, but this is
weak evidence and is not counted.

**Re-import (research home `data/research_home_v8`; v1-v7 kept).**
- **Import:** 45 captures (28 Yahoo backfill, 15 EGX backfill, 2 snapshots), 474 series, 500 issues. A rerun inserted 0 series
  and 0 issues.
- **Reconciliation:** all 31 history series reconcile two-way. 206 Yahoo records are rejected for no close, as the raw records
  show; these include the empty current-day records.
- **Label evidence:** the evening quotes are all `NO_HISTORY_AT_LABEL`, because the history has no 5 October bar yet.
- **Eligibility is unchanged:**
  - close-only research: 3 (COMI, INFI, ARAB);
  - OHLC research: 0;
  - execution backtest: 0;
  - recommendation: 0;
  - 222/222 ABSTAIN.
- **The close-only profile** is identical to v7.
- **Blocking reasons that moved** (`docs/evidence/collection_e2e_2026-10-06_evening.json`):
  - 28 securities whose best series is now the evening quote carry `SESSION_LABEL_UNVERIFIED@2026-10-05`.
  - 29 securities are "1 session behind" the expected 6 October, down from 2. Under the label-lag reading, the evening quote
    already describes 6 October; the count follows the source label, which is not shifted.
  - LUTS's best series is now a newly captured Yahoo history, which is quarantined, has an inconsistent basis and is not
    permitted. It still abstains.

**Next checks:**
- **7 October run.** The collector resets its budgets each Cairo day. Its 20:30 run gives an evening snapshot of 7 October and
  up to 10 new EGX history backfills. Those show whether the history route has published 5 and 6 October, but only for newly
  backfilled ISINs. While backfills are pending, the collector does not re-fetch the 12 histories it already holds (its
  `--daily` refresh starts only when none are pending). It is therefore not guaranteed to update COMI, INFI or ARAB; see the
  refresh gap in section 16.
- **8 October.** The 8 October evening snapshot is the comparison that tests the moved holiday.

## 16. Reviews of 41f5784 and 00b2dd3: profile calendar endpoints, snapshot-evidence guards, refresh gap

**What the reviews covered.** Two read-only reviews ran offline synthetic checks:
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_41f5784`, with the reproducer `calendar_edge.py`;
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_00b2dd3`, with the reproducer `snapshot_edges.py`.

They confirmed the earlier fixes and found one outstanding profile defect and three snapshot-classifier gaps. Each counterexample
is now a regression test.

| # | Failure | Fix | Regression |
|---|---|---|---|
| 1 | A return was DAILY whenever its interval held one counted session, even when an endpoint was an off-calendar day; the hypothetical 4 → 6 → 7 → 8 Jan case (6 Jan a holiday) put all three returns in one annualised daily segment | Both endpoints are checked first. OFF_CALENDAR on any off-calendar endpoint; CALENDAR_UNCERTAIN on any uncertain endpoint or spanned day. Masks are a separate flag. Calendar-flagged returns stay out of segments and every annualisation, and the observations are kept | `test_profile_return_with_an_off_calendar_endpoint_is_not_daily_even_when_it_spans_one_session`; `test_profile_flags_uncertain_dates_separately_from_event_masks` |
| 2 | `calendar_status` always printed PROVISIONAL, even for a VERIFIED calendar covering the period | Derived from the verification, the coverage of the actual period and uncertain dates inside it | `test_profile_calendar_status_follows_verification_and_coverage_of_the_actual_period` |
| 3 | Missing earlier close and later previous close counted as a valid price chain (`_same(None, None)`) | A price chain needs a finite positive earlier close and later previous close, otherwise INSUFFICIENT_EVIDENCE | `test_review_counterexamples_without_prerequisites_are_not_session_evidence` |
| 4 | A missing earlier writeTime still allowed a chronology claim | Both writeTimes must parse, otherwise INSUFFICIENT_EVIDENCE | as above |
| 5 | A writeTime change alone upgraded an unchanged row to session evidence | METADATA_ONLY when only writeTime or the label changes. Fresh activity also needs a trade count and at least one changed activity field; a rolled reference with every activity number repeated is ADVANCED_ACTIVITY_UNCHANGED. `changed_fields` is recorded per instrument. Coincidentally equal numbers on a genuine session are allowed | as above; `test_genuine_session_with_coincidentally_equal_numbers_still_counts_and_changed_fields_are_recorded` |
| 6 | One absent security or one chain break turned the whole comparison MIXED | The verdict answers session activity only: FRESH_ACTIVITY_OBSERVED, ROLLOVER_WITHOUT_FRESH_ACTIVITY, NO_NEW_SESSION_OBSERVED, INSUFFICIENT_EVIDENCE or NOT_APPLICABLE. Every other instrument is listed by class in `not_counted_as_fresh_activity`. Absence is ABSENT_BEFORE / ABSENT_AFTER of an observed source set (`source_set.completeness` UNVERIFIED), never a delisting. Schema `egxlab-session-evidence/2` | `test_chain_break_and_absence_are_reported_apart_from_session_activity` |

**Reproducers.** Each was rerun on a copy in a scratch folder (the review folders were not written to):
- `calendar_edge.py` gives OFF_CALENDAR, OFF_CALENDAR, DAILY. Nothing is annualised, and the status reads VERIFIED for the
  hypothetical verified calendar.
- `snapshot_edges.py` gives INSUFFICIENT_EVIDENCE, INSUFFICIENT_EVIDENCE and METADATA_ONLY / NO_NEW_SESSION_OBSERVED, all
  PROVISIONAL.

**Regenerated against research home v8.** No new home was built: no new evidence was imported.
- **Profile:** section 10. Six off-calendar returns per series, segments unchanged.
- **6 October snapshot evidence:** section 15. FRESH_ACTIVITY_OBSERVED, 220 of 221, with two anomalies listed separately.

The thresholds were not loosened. The per-instrument criteria are stricter than before, and the same 220 instruments meet them.

**Collection refresh gap (documented; the collector is not changed in this milestone).**
- **What the collector does now:**
  - each run fills up to 10 pending EGX backfills;
  - it re-fetches no completed history while any backfill is pending;
  - its 30-day `--daily` rotation starts only when none is pending.
- **What that means:**
  - 207 EGX backfills are pending (plus 2 failed, which are retried), so the rotation starts after about 21 more scheduled runs:
    around 27 October if every evening runs. The task ends on 4 November.
  - Until then, no run is guaranteed to update the 12 held EGX histories, including COMI, INFI and ARAB.
  - Even the rotation's 30-day capture would be a separate short series without the corporate-action events the matrix needs
    for research suitability, so as the matrix works today it would not refresh the research series.
- **Bounded refresh phase needed for ongoing validation (proposal for the owner, not applied).** Once per run, after the
  evening snapshot, re-capture the full EGX history of the research-suitable names:

  ```
  python collect.py --root data collect --source egx --symbols COMI.CA INFI.CA ARAB.CA --force --limit 3
  ```

  - It uses 3 EGX calls; optionally 2 more rotate through the other 9 held histories.
  - The budget stays within the existing caps: snapshot 5 + refresh 3 + backfill 10 = 18 of the 25 EGX calls a day, or 23 with
    a morning probe.
  - Yahoo budgets, cooldowns and the stop on 401/403/429 are unchanged.
  - The app would stage each re-capture as a new capture. The reconciliation and the event test run on the refreshed series,
    the profile picks the latest suitable series, and overlapping bars can be compared with the previous capture for revisions.
  - Changing the collector's launcher, task, data, limits or cooldowns is the owner's decision. None was changed here.
  - *Superseded by section 18.* At the owner's request the refresh was implemented, as a dedicated `--refresh` mode rather than
    this `--force` command, which would re-download on a repeated same-day run.
- **Inspecting future runs.** Read a run only after its folder holds `run.json`. Do not keep a session waiting or polling for a
  scheduled run.

## 17. Review of 99f5183: numerical domains and full writer chronology (snapshot evidence `/3`)

**What the review found.** The read-only review in `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_99f5183`
(`README.md`, `review_edges.py`, `findings.json`) confirmed:
- the earlier fixes: 44 focused tests passed;
- the real replay: 220 of 221.

It found two remaining defects, reproduced with complete, hash-verified synthetic captures and no CSV mismatch.

| # | Failure at `99f5183` | Fix | Regression |
|---|---|---|---|
| 1 | Any changed activity field counted as fresh activity. A volume that disappeared or became −1, a high that became `"not-a-price"`, and a fractional trade count of 0.5 all gave ADVANCED_TO_DAY / FRESH_ACTIVITY_OBSERVED | The domains are enforced: prices finite and positive; volume and trades integral and at least 0 (the collector's own validation also requires integral volume); value finite and at least 0. The raw `changed_fields` are kept. `activity_changes` lists only fields that changed between two valid values, and `invalid_values` names every invalid or missing activity value. Fresh activity needs a valid later trade count and at least one qualifying change; with no valid change the class is INSUFFICIENT_EVIDENCE. A valid change still counts when another field turns invalid, and repeated valid values never block a claim | `test_activity_needs_a_change_between_valid_numbers_not_a_missing_or_invalid_value` (incl. the genuine-change control) |
| 2 | Only the writer's date was used, so a writeTime of 23:59 on a page observed at 20:30 Cairo was accepted | See the chronology rules below | `test_writer_time_after_the_page_observation_withholds_activity_and_the_timezone_is_an_assumption` |

**Chronology rules (fix 2):**
- **Timestamps kept:** the full writer timestamp is kept (`writeTime` as given, plus `writer_time_assumed_cairo`), and
  `writer_times` is counted per snapshot.
- **What it is compared with:** the observation time of the raw page each record came from, which is the collector's recorded
  request time. A record without a page time falls back to the capture's first request, which is earlier and therefore stricter.
- **Timezone assumption:** the source states no timezone. writeTime is read as Africa/Cairo local time, and the output's
  `chronology` block records this as an ASSUMPTION, not a verified fact. The collector PC's clock is not independently verified
  either.
- **No clock tolerance:**
  - a writer time after its page's observation is CHRONOLOGY_CONTRADICTED;
  - an observation inside the writer's minute (writeTime has minute resolution) cannot be ordered, so it is
    INSUFFICIENT_EVIDENCE;
  - a page with no observation time is INSUFFICIENT_EVIDENCE;
  - all three withhold the fresh-activity claim with a reason.

**The reviewer's script.** `review_edges.py` was rerun on a scratch copy; the review folder was not written to.

| Case | Result |
|---|---|
| Volume disappears, volume −1, high malformed, trades 0.5 | INSUFFICIENT_EVIDENCE |
| Writer 23:59 on a page observed at 20:30 | CHRONOLOGY_CONTRADICTED; verdict INSUFFICIENT_EVIDENCE |
| Genuine numeric-change control | Still ADVANCED_TO_DAY / FRESH_ACTIVITY_OBSERVED |

Its `counts_match_saved` reads False only because the `/3` counts carry the new class key (0). The shared class counts are equal.

**Real replay (no new evidence, no new home; the `/1` and `/2` outputs are kept).** Schema `/3` on the same two captures:
- **Counts do not change:** FRESH_ACTIVITY_OBSERVED (PROVISIONAL), 220 of 221 compared, with identical ISINs in every class. The
  chain break (EGX30ETF) and the absence (EGSA) are listed apart; CHRONOLOGY_CONTRADICTED 0.
- **Numbers:** there are 0 invalid activity values in either snapshot. Every one of the 220 has at least 3 qualifying activity
  changes.
- **Chronology:**
  - probe: all 222 written `202610051535` (5 Oct 15:35, assumed Cairo), observed 6 Oct 06:53;
  - evening: all 221 written `202610061534` (6 Oct 15:34), observed 20:30;
  - every record carries its own page time.
- **Public summary:** `docs/evidence/session_evidence_2026-10-06_v3.json`.

**Unchanged.** The calendar file and its confirmation requirement, admission restrictions, the EGP 2 owner fee model,
222/222 ABSTAIN, and the collector with its scheduled task. The bounded history refresh in section 16 remains the next,
separate collection task.

## 18. Bounded history refresh implemented in the collector (offline-tested; awaiting its first scheduled operational check)

**Scope.** The owner asked for the section-16 proposal in the collector package
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1`. Its `data/`, the scheduled task, and WorkBuddy/DeepSeek's
separate work were left untouched. No live request was made. Corrections from the review of da60e98 are at the end of this
section.

**Review of the documented command first.** The proposal was
`collect --source egx --symbols COMI.CA INFI.CA ARAB.CA --force --limit 3`. Reading `collect()` showed that `--force` re-runs
each name's *backfill* task itself, so it was not used:
- the only same-day guard is the existing limit of two network attempts per task and day, so a repeated run on the same Cairo
  day downloads each history a second time;
- it overwrites the backfill task's record;
- it records nothing when budget or a cooldown stops it.

**Implemented instead (additive; existing commands unchanged).**

| Change | File |
|---|---|
| `collect --source egx --refresh --symbols … --limit N`, with validation: EGX only, explicit symbols, not combined with `--snapshot`, `--daily` or `--force` | `collect.py` |
| `Collector.refresh`: one task per name and Cairo day (`kind='refresh'`, `day_key` = the Cairo day). A name already captured today makes no request (`ALREADY_CAPTURED_TODAY`). A succeeded full-window capture of the same name on the same Cairo day, from a backfill or an earlier refresh, is reused (`REUSED_SAME_DAY_FULL_CAPTURE`). Before each request it checks the cooldown and the shared daily count; a stop is recorded on the task and in the result (`SKIPPED: DAILY_CAP …`, `SOURCE_COOLDOWN …`, `STOPPED_AFTER_HTTP_401/403/429 …`, `RETRY_LIMIT …`) and resumed by a later run. Requests go through the existing `fetch()`: shared per-source accounting, the 25-per-day cap (never raised), 2 s spacing, and the 24 h cooldown on 401/403/429 | `collect.py` |
| The full window: `HISTORY_WINDOW_DAYS` = backfill 1095, refresh 1095, daily 30, the same values as before for backfill and daily. Each refresh capture's provenance carries a `refresh` block (window, Cairo day, previous full capture attempt). Earlier captures and raw bytes are untouched | `collect.py` |
| A new launcher step `egx-history-refresh` right after the market observation and before both backfill steps. `-RefreshSymbols` defaults to COMI.CA, INFI.CA and ARAB.CA, takes at most 5 validated `XXXX.CA` names, and `@()` disables the step. The scheduled task's arguments are unchanged | `Run-Collection.ps1` |
| A pending backfill is never touched; the EGX backfill step runs after the refresh with the remaining budget. A run uses at most 5 (snapshot pages) + 3 (new refresh requests) + 10 (backfills) = 18 of the 25 EGX calls, and that only when every step is needed and makes all its requests. Same-day reuse, skips, cooldowns and failures make it fewer | (behaviour) |

**Recoverable copy.**
- **Location:** `egx_collection_v1/backups/20261006T184656Z_pre_history_refresh/`, holding the six changed files as they were plus
  `SHA256SUMS.txt`, verified; the post-change hashes are in `POST_CHANGE_SHA256SUMS.txt`.
- **Before and after:**

| File | Before (sha256, first 16) | After |
|---|---|---|
| `collect.py` | `49f7e7982a6c5ca8` | `ae796eec89a50024` |
| `Run-Collection.ps1` | `0e82bec6397b29f8` | `63f25e744bde2c84` |
| `test_collection.py` | `f40bc9d5d7651371` | `a0bf50a04c1e62c6` |
| `test_launcher.py` | `bcfd40954311498f` | `7483872f52966223` |
| `README.md` | `a09487a80961c137` | `e70859eb588721be` |
| `CLAUDE_HANDOFF.md` | `c86c8446bc4ab695` | `1980b221c2d332de` |

**Offline tests.** These ran under the bundled runtime the task uses, with synthetic payloads and temp state only.
- **Baseline:** the collector suite was 40 of 40 before the change.
- **After the change:** 47 of 47 (`verification/offline_tests_20261006_history_refresh.txt`; the original 40-test record is kept).
- **New checks:**
  - a normal full-window refresh while backfills are pending. Requests use `date=1095` and never `date=30`; refresh captures
    span 2025-11-02..2026-10-04 (more than 200 rows); the other backfills stay pending with 0 attempts; an earlier backfill
    capture keeps byte-identical files;
  - a repeated same-day run makes no request, and a same-day backfill is reused;
  - an exhausted budget: 1 refreshed, 2 recorded as `DAILY_CAP`, the cap not exceeded, all 3 refreshed the next Cairo day;
  - an active cooldown makes no request; 401, 403 and 429 each stop after one request, with the cooldown set;
  - a failed refresh (503) is retried once on the same day, then `RETRY_LIMIT`; backfills are untouched;
  - unmapped names, other sources and more names than `--limit` are rejected;
  - the launcher's dry run gives observation → refresh → Yahoo → EGX backfill → documents → status → report. The launcher
    timeout test now counts 7 children.
- **Mutation checks:** removing same-day idempotence, same-day reuse, the full window, the cap pre-check, the cooldown pre-check
  or the stop after a denial each fails at least one test.
- **Launcher parameter:** checked by dry runs under PowerShell 7 and Windows PowerShell 5.1. An empty `-RefreshSymbols` drops the
  step, one name gives `--limit 1`, and a lowercase name is rejected.

**App side.** No code change was needed: the adapter stages every non-snapshot capture as a history. The regression
`test_collector_history_refresh_capture_is_staged_as_a_full_history_beside_the_original_backfill` pins that contract:
- both captures are kept and reconcile (`MATCH`);
- the refresh counts as `egx:refresh`;
- its full history stays EVENT_CONSISTENT and SUITABLE_LIMITED.

A mutation that makes the adapter ignore non-backfill kinds fails it.

**Read-only state checks:**
- **Request allowance:** the collector's own `manifest.json` (20:30 Cairo, 6 Oct) shows EGX 25/25 and Yahoo 25/25 calls used for
  that Cairo day, with no cooldown. The allowance resets at Cairo midnight.
- **Dry run against the real data root**, with the task's arguments: the same 7-step plan, with the refresh for the three names.
  No run folder was created.
- **Scheduled task:** unchanged. It is Ready, has the 20:30 daily trigger from 6 Oct to 4 Nov and the same arguments, and its
  next run is 7 Oct 20:30.

**Live validation: not done.** The live check was not run because this Cairo day's EGX and Yahoo budgets were already used, and
no live request is needed to finish the offline work.

**Correction (review of da60e98, `collector_review_da60e98`): DeepSeek's `reparse` is offline.**
- **What I wrote earlier:** a first version of this section inferred, from a process name (`collect.py reparse` in
  WorkBuddy's `egx` Python environment), that WorkBuddy/DeepSeek very likely sends EGX requests.
- **What is actually the case:** the review inspected that package. Its `reparse` reads saved raw artifacts, and its EGX source
  is disabled in its `config/sources.json`. The process is no evidence of concurrent EGX traffic and no reason to suspend the
  refresh.
- **Still open:** future live Yahoo collection by that package would need shared-provider accounting. That is already a finding
  of its own audit.
- **Not integrated:** the DeepSeek expansion package is being repaired against a separate audit. It is not integrated here, and
  its folder was not read or changed by this work.

**Correction: the scheduled refresh is conditional.** The 7 Oct 20:30 run makes *up to three* named refresh requests. Each depends
on:
- same-day reuse;
- the available quota;
- cooldowns;
- request or parse failures;
- the scheduler actually executing the run.

Three successful captures, and the 18-call total above, are not guaranteed. Read the run's actual output (attempted, reused,
skipped and failed records) before importing anything.

**Collector documentation corrected to match.** The collector's README and handoff were changed; the code and tests were not.

| File | Reviewed hash (sha256, first 16) | Corrected hash |
|---|---|---|
| `README.md` | `e70859eb588721be` | `7f4c5b64166b3afb` |
| `CLAUDE_HANDOFF.md` | `1980b221c2d332de` | `46af9bcd68a90935` |

- **Recoverable copies:** the reviewed versions are in `backups/20261006T192215Z_pre_doc_correction/` (`SHA256SUMS.txt`;
  the new hashes are in `POST_CORRECTION_SHA256SUMS.txt`).
- **Code unchanged:** `collect.py`, `Run-Collection.ps1` and both test files still match `POST_CHANGE_SHA256SUMS.txt`.

**Correction: disabling only the refresh does not pause EGX collection.** With `-RefreshSymbols @()` the market snapshot and the
EGX backfill steps still call EGX. An empty refresh list is not a shared-provider budget. If concurrent EGX traffic from another
tool is ever demonstrated, the provider as a whole needs coordinated accounting.

**Next checkpoint.** Do this only after a scheduled run has a completed `run.json`; do not wait or poll for it.
1. **Refresh outcomes.** Read the `egx-history-refresh` stdout: which names were attempted, reused (`ALREADY_CAPTURED_TODAY`,
   `REUSED_SAME_DAY_FULL_CAPTURE`), skipped (`DAILY_CAP`, `SOURCE_COOLDOWN`, `STOPPED_AFTER_HTTP_…`, `RETRY_LIMIT`) or failed.
   Then read the manifest's EGX request count and cooldown for that Cairo day.
2. **Provenance.** For each new `kind: refresh` capture, check the `refresh` block (window 1095, Cairo day, previous full
   capture), the request URL (`date=1095`), the raw sha256 and the parser quality. Earlier captures must be unchanged.
3. **5 and 6 Oct.** In the successful refreshed histories only, check whether COMI, INFI and ARAB have bars for 5 and 6 Oct. Do
   not force them to exist and do not change any date. Their absence is a finding, not an error to repair.
4. **Import.** Import accepted captures into a new research home (v9; earlier homes kept) under the existing gates: two-way raw
   reconciliation, quality, event tests and the usage matrix. Then compare with v8.
5. **No promotion.** Calendar status, price basis, OHLC, execution and recommendation eligibility stay where the existing evidence
   gates put them. Research-only restrictions, the EGP 2 owner fee model and 222/222 abstention are unchanged unless those gates
   change them.

## 19. The first scheduled history refresh (run of 7 October) and research home v9

**Scope.** Inspected offline on 8 October, after run `20261007T173002490Z` (7 Oct, 20:30 Cairo) had written `run.json`. Nothing
waited for or polled a run, no live request was made, and the collector, its task, data, budgets and cooldowns were not changed.
The manifest was read only through the app's no-write snapshot (`collector_bridge.snapshot`). Computed evidence (counts,
identifiers and hashes, no prices): `docs/evidence/history_refresh_2026-10-07.json`.

**The run.** Every step exited 0 except `public-document-sample` (exit 1: CIB_INDEX returned a bot-check page). That step is the
source of the task's LastTaskResult 1; it is unrelated to the refresh. Admission stays RESEARCH_ONLY.

**1. Refresh outcomes and request accounting (Cairo day 7 Oct).**

| Item | Result |
|---|---|
| Refresh step | 3 attempted, 3 succeeded, 0 reused, 0 skipped, 0 failed |
| EGX requests | 18 of 25: 5 snapshot pages (calls 51-55), 3 refreshes (56-58), 10 backfills (69-78); all HTTP 200. Call 78 (KORA) returned a server-error body inside the 200 and was quarantined, so 9 backfills parsed and 1 is quarantined; it counts as a physical request, not a denial |
| Yahoo requests | 10 of 25: 7 HTTP 200, 3 HTTP 404 |
| HTTP 401/403/429 and cooldowns | 0; no cooldown set after the run |

The EGX total equals the planned maximum (5 + 3 + 10) only because every step needed all of its requests on this day.

**2. Provenance and parser quality.** Each refresh capture has kind `refresh`, Cairo day 2026-10-07, one request to `date=1095`,
and a `refresh` block (window 1095; previous full captures from attempts 8, 34 and 26, "kept unchanged").

| Name | Capture (attempt, call) | Rows, first..last | Raw sha256 (first 16), bytes, re-hash | Quality | Against the previous backfill |
|---|---|---|---|---|---|
| COMI | `20261007T173011704988Z_47` (47, 56) | 707, 2023-10-08..2026-10-05 | `19b94766691396c2`, 162,418, MATCH | PARSED_RESEARCH_ONLY, 0 quarantined | 706 common dates, 0 differ, 0 dropped; adds 5 Oct |
| INFI | `20261007T173013589829Z_48` (48, 57) | 709, 2023-10-08..2026-10-05 | `f1fce4a36ff73cea`, 171,923, MATCH | PARSED_RESEARCH_ONLY, 0 quarantined | 707 common, 0 differ, 0 dropped; adds 4 and 5 Oct |
| ARAB | `20261007T173015671612Z_49` (49, 58) | 707, 2023-10-08..2026-10-05 | `4bad70c0f1c60551`, 135,233, MATCH | PARSED_RESEARCH_ONLY, 0 quarantined | 706 common, 0 differ, 0 dropped; adds 5 Oct |

- **Events.** `events.json` is empty in the refresh captures, exactly as in the original backfills. The event tests use the
  events from the app's own parse of Yahoo's raw payload for the same ISIN, as before.
- **Earlier captures unchanged.** Every v8 series was compared directly with v9: all 935 records (every column except
  `recorded_at`, payload included) are identical, and so are the ordered bars of every series (401,966 v8 bars). An id match
  alone would not show this: only the 34 collector history series carry their derivation inputs (rows.csv bytes, provenance,
  quality, events) in the id. The 901 quote, Kaggle and pilot-Yahoo ids hash only source, symbol, basis, raw sha256 and price
  field.
- **The collector was only read.** Its files hash identically before and after the v9 import: 270 entries, including
  `manifest.sqlite` (`49167c29d3299368`) and the raw file count.

**3. 5 and 6 October bars.**
- All three refreshed histories have a 5 Oct bar. None has a 6 or 7 Oct bar at 20:30 on 7 Oct. Nothing was forced, filled or
  relabelled. The history route therefore had not yet published 6 Oct, although the market-watch route had already shown
  activity written on 6 and 7 Oct.
- **Cross-route check (PROVISIONAL).** For COMI, INFI and ARAB, the 06:53 probe's quote labelled 4 Oct (written 5 Oct 15:35) has
  the same close and volume as the history's new 5 Oct bar, and its prevClose equals the history's 4 Oct close. The adapter now
  classifies these quotes as QUOTE_IS_SESSION_AFTER_LABEL with the candidate session's history bar MATCHES. Across the probe this
  holds for 12 instruments; 7 are NOT_YET_PUBLISHED and 0 are UNEXPLAINED.
- **What this shows.** The market-watch route's one-session label lag (section 3) is now corroborated by the same website's
  history route, not only by Yahoo. It does not verify the calendar: 6 Oct still has no history bar, and the calendar file and its
  CONFLICT status are unchanged.

**4. 7 October session evidence (schema `/3`, PROVISIONAL).** The 6 Oct evening snapshot against the 7 Oct evening snapshot:
- **Verdict:** FRESH_ACTIVITY_OBSERVED, 217 of 220 compared instruments.
- **Listed apart:** chain breaks EXPA, EGX30ETF and ORHD; absent before EGSA (back, labelled 5 Oct), DEIN and NDRL (new rows
  labelled 10 Sep and 6 May); absent after GTEX.
- **Checks:** 5/5 raw pages MATCH in each snapshot; 0 CSV mismatches; 0 invalid values; 0 chronology contradictions.
- **Evidence:** `docs/evidence/session_evidence_2026-10-07.json`.
- **Listing membership.** DEIN and NDRL appear with old last-trade labels, so the route does list some instruments that did not
  trade that day. This weakens the earlier reading (section 15) that it may list only traded instruments. Membership remains an
  observed set of unverified completeness, and absence is not a delisting.

**5. Research home v9** (`data/research_home_v9`, git-ignored; v1-v8 kept, v8 verified unchanged by sha256). It was built with the
existing commands: pilot import, collection import, matrix, profile and daily report.
- **Pilot import:** identical summary to v8 (222 securities registered, raw verified).
- **Collection import:** 69 capture folders (38 Yahoo backfill, 25 EGX backfill, 3 EGX refresh, 3 snapshots), 716 series and 744
  issues. This is the adapter's folder count, as with v8's 45. Sixteen folders hold no usable rows (HTTP 404s and quarantined
  error bodies), and the collector's own status counts 55 captures. A rerun inserted 0 series and 0 issues. All 50 history series
  reconcile two-way (MATCH). 271 rows are rejected for having no positive close, as the raw records show.
- **Matrix, v8 against v9 at the same `now` (2026-10-08T14:58:27Z).** v8 was evaluated on an isolated copy.

| Use | v8 | v9 |
|---|---|---|
| ISINs in the matrix | 222 | 224 (DEIN and NDRL: new snapshot rows without a registered identity, blocked as IDENTITY) |
| Close-only research, ISINs | 3 (ARAB, COMI, INFI) | 6 (adds IFAP, LUTS, MPCO) |
| Close-only research, series | 3 | 9 (COMI, INFI and ARAB each keep the original and the refreshed capture) |
| OHLC research | 0 | 0 |
| Execution backtest | 0 (all DISABLED) | 0 (all DISABLED) |
| Recommendation | 0 | 0 |

- **Why three names were added.** No gate changed. New 7 Oct EGX backfills of IFAP, LUTS and MPCO pass the existing test on
  their own data:
  - every testable Yahoo-reported split/bonus event shows the as-traded drop: MPCO 2/2, IFAP 2/2, LUTS 1/1; none shows NO_DROP;
  - the parse reconciles both ways, and each is the current derivative.
- **Event evidence now.** 10 of 10 tested events at 6 names, up from 5 of 5 at 3 names. This is still event-specific consistency,
  not a price basis: every series keeps price_basis UNKNOWN.
- **Conditions are unchanged:** survivorship (current listing only), source rights pending, basis per event only, corporate-action
  coverage unverified, and masked sessions. IFAP and LUTS each have one unexplained extreme move masked.
- **The other six new EGX histories** have no testable event, so they are ROUTE_INFERRED and not suitable.
- **Profile:** 6 series, the latest suitable series per name. For COMI, INFI and ARAB only the tail changed: the last observation
  is now 5 Oct, with 1 or 2 more returns. Their segments are unchanged, and full-period figures stay withheld (masked sessions).
- **Daily report (REAL mode, as of 8 Oct):** 222 cards, 222/222 ABSTAIN, "Modeled fees: EGP 2 per executed order; other fees
  excluded." The top blocking reasons are unchanged in kind: BASIS:UNKNOWN 222, CALENDAR_UNVERIFIED:CONFLICT 222, permission,
  identity and staleness.
- **Evidence:** `docs/evidence/collection_e2e_2026-10-07_evening_v9.json`. Its generator was first checked to reproduce v8's
  committed file byte for byte from home v8.

**Caveats on the new names and on the matrix** (from the independent review below; none changes a gate result):
- **LUTS.** Its EGX history starts on 2024-07-22, inside the 1,095-day window and on a Yahoo-reported event date, while Yahoo
  has 224 dated closes before it. Yahoo's own close shows no drop there. The start is an unexplained listing or identity boundary.
  The event on the first bar cannot be tested (no return spans it), so LUTS rests on a single tested event (2026-07-27). A
  move of more than 25% on 2026-08-30 is masked as unexplained. LUTS goes to the identity review.
- **IFAP.** Its 2023-12-21 test (as-traded z 3.12, under the 4.0 bound) is not decisive. Above the bound it would become
  INCONCLUSIVE, not NO_DROP, and the 2025-02-27 test alone keeps the series EVENT_CONSISTENT.
- **Late history bars.** INFI's backfill of 6 Oct 07:04 had no 4 Oct bar, while COMI's, captured 11 minutes earlier, did. The
  refresh of 7 Oct has it. The history route therefore publishes some bars late: point-in-time availability of history bars is
  not established, and a capture's fetch time is the only safe availability bound.
- **Duplicates in the matrix.** "Current derivative" is defined per raw payload, so COMI, INFI and ARAB each have two current,
  SUITABLE_LIMITED vintages; INFI's older one lacks 4 and 5 Oct. Counts are per ISIN, and the profile and admission use the
  newest series, so nothing is affected today. A consumer that filters `matrix_v9.csv` rows on SUITABLE_LIMITED gets duplicates,
  and each successful refresh adds one more vintage per name. Count names by ISIN, or take the series the profile selects.

**Independent review (read-only; requested as Opus; `scratchpad/review/REVIEW.md` of this session, not committed).** It recomputed
the matrix and profile on copies at the same `now` (identical) and re-derived all five new event tests by hand from the raw EGX
payloads (identical z-values). It confirmed that each name's events come from its own Yahoo payload, and that all blocking
issues on these ISINs are scoped to their Yahoo or quote series. It found no wrong eligibility or accounting claim. It found
two MEDIUM documentation defects, both corrected here: the series-id argument, now replaced by the direct comparison, and stale
5-event summaries in section 2 and the handoff. It also found three LOW items: call 78's error body, the capture-folder count
and the duplicate vintages, all recorded above. The reviewer could not independently check the before/after collector
fingerprint or v8's unchanged hash, because it had no baseline.

**Unchanged.** The calendar file and its CONFLICT status, price_basis UNKNOWN, permissions UNDECIDED, the identity and market-rule
blockers, the basis determination (v2026-10-06.3), the EGP 2 owner fee model, and the collector with its scheduled task. A
close-only research label is not admission: it allows descriptive research only, never OHLC, fills or recommendations.

**Next checks.**
- **6 Oct in the history route.** The next refresh may show whether the history route publishes 6 Oct, and under which label. Read
  it only after a completed `run.json`.
- **8 Oct.** Compare the 8 Oct evening snapshot with the 7 Oct one (the moved-holiday test).
- **Identity review:** EGSA, EGX30ETF, EXPA, ORHD, DEIN and NDRL, and LUTS's history start.

## 20. The run of 8 October, the quote-import repair and research home v10

**Scope.** Inspected offline on 9 October (Cairo), after run `20261008T173003687Z` (8 Oct, 20:30 Cairo) had written `run.json`
and its process had exited. Nothing waited for, polled, retried or re-ran a step; no live request was made. The manifest was read
only through the app's no-write snapshot; the document sampler's own sqlite manifest was not opened. The collector's 367
fingerprinted files hash identically before and after the inspection and the v10 build, and no side file was created.
Evidence: `docs/evidence/collector_run_2026-10-08.json`.

**1. The run.** Every step exited 0 except `public-document-sample` (exit 1). It made no CIB_INDEX request: it stopped on its own
cooldown ("until 2026-10-08T17:31:00.737Z"), about 0.9 s before that cooldown expired. The cooldown ends 24 hours after the 7 Oct
step, whose CIB_INDEX request was rejected with a bot-check page (inferred from the timestamps). The EGX headline sample
(7 headlines) was written. Admission stays RESEARCH_ONLY. "All collection steps succeeded" would therefore be inaccurate.

| Item (Cairo day 8 Oct) | Result |
|---|---|
| Refresh step | 3 attempted, 3 succeeded (COMI `_71`, INFI `_72`, ARAB `_73`; previous full captures 47, 48, 49 kept), 0 reused, 0 skipped |
| EGX requests | 18: 5 snapshot pages (calls 79-83), 3 refreshes (84-86), 10 backfills (97-106); all HTTP 200 |
| Yahoo requests | 10 backfills (87-96): 9 HTTP 200, 1 HTTP 404 (CRST) |
| HTTP 401/403/429 and cooldowns | 0; no source cooldown after the run |
| Raw re-hash of the refresh captures | 3/3 MATCH; PARSED_RESEARCH_ONLY, 0 quarantined |

**2. Bars and labels (nothing forced).**
- The refreshed histories hold bars dated 5, 6 and 7 Oct and none dated 8 Oct at 20:30 on 8 Oct. The history route therefore now
  carries a bar labelled 6 Oct, which it had not published by 7 Oct 20:30.
- For COMI, INFI and ARAB the 7 Oct evening quotes (labelled 6 Oct, written 7 Oct 15:34) are classified by the adapter as the
  session after their label, and the history's new 7 Oct bar MATCHES them (11 instruments in each of `_46` and `_70`): the
  market-watch label lag of section 3 is corroborated again, PROVISIONAL.
- **8 Oct session evidence** (`_46` against `_70`, schema `/3`): NO_NEW_SESSION_OBSERVED (PROVISIONAL), 0 of 223 instruments
  with fresh activity, all UNCHANGED; 5/5 raw pages MATCH in each snapshot. The 8 Oct snapshot still shows quotes written on 7 Oct.
  This is what a non-session day or a feed not refreshed would both look like; it does not establish which, and the calendar
  file, its CONFLICT status and the uncertain marks on 6 and 8 Oct are unchanged. Evidence:
  `docs/evidence/session_evidence_2026-10-08.json`.

**3. The import repair (audit F1).** One of `_70`'s five market-watch pages (23 rows, sha `9d52ca06...`) is byte-identical to a
page of `_46`. Quote-series ids hashed only source, symbol, basis, raw sha256 and price field, so the import raised
`StagedSeriesConflict` and the current collector state could not be staged. Under `quote-derivation/1` each capture's quote is its
own observation (capture, page fetch time, raw sha256, provenance, row, calendar and quality hashes), and the repeated page is
staged with a `REPEATED_RAW_PAGE` note naming `_46` (not new market data). Selection is keyed per capture, so a re-import adds
nothing and no capture supersedes another. History-series ids are unchanged; legacy quote series are never rewritten.

**4. Research home v10** (`data/research_home_v10`, git-ignored; v1-v9 kept, v9 verified unchanged by sha256), built with the
existing commands: pilot import (identical summary to v9), collection import, matrix and profile at
`now` = 2026-10-08T22:14:38Z, and the daily report. v9 was evaluated on an isolated copy at the same `now`.
- **Collection import:** 93 capture folders (48 Yahoo backfill, 35 EGX backfill, 6 EGX refresh, 4 snapshots), 961 series,
  995 issues. **Re-import once:** 0 series and 0 issues inserted; series, bars, issues and selection rows (964) unchanged.
  71 of 72 history series reconcile two-way; NCCW's Yahoo backfill (`_76`) is RAW_PARSE_MISMATCH (0 row differences; its
  provider event list differs) and stays blocked.

| Use | v9 copy | v10 | Explained by |
|---|---|---|---|
| ISINs / series | 224 / 1,177 | 224 / 1,422 | +223 quote series from snapshot `_70`; +22 histories from the 8 Oct captures (3 refreshes, 10 EGX and 9 Yahoo backfills) |
| Close-only research, ISINs | 6 (ARAB, COMI, IFAP, INFI, LUTS, MPCO) | 8 (adds GGCC, ZMID) | GGCC from EGX backfill `20261008T173054876612Z_92`, ZMID from `20261008T173044786689Z_87`: each passes the unchanged gates on its own data, with one testable Yahoo-reported split/bonus event and the as-traded drop seen there (ZMID 2024-12-19, GGCC 2026-04-01); no unexplained move masked |
| Close-only research, series | 9 | 14 | the 2 new names, plus the refreshed COMI, INFI and ARAB vintages (`_71`-`_73`) |
| OHLC research | 0 | 0 | |
| Execution backtest | 0 (all DISABLED) | 0 (all DISABLED) | |
| Recommendation | 0 (224 NOT_ADMITTED candidates) | 0 (224 NOT_ADMITTED) | |

- **Identity and content.** All 511 shared series ids are identical in record and bars (439,756 bars). The 666 v9 collector quote
  series (snapshots `_10`, `_35`, `_46`) are all re-derived in v10 under `quote-derivation/1` with new ids and identical
  content (raw sha256, fetch time, rows, sessions, price field, bars). Their 666 SESSION_LABEL_UNVERIFIED issues reappear under
  the new ids (889 with `_70`'s 223).
- **Other new issues:** each of the 9 new Yahoo backfills carries COLLECTOR_QUARANTINE, PROVIDER_INSTRUMENT_TYPE and
  BASIS_INCONSISTENT; NCCW adds the RAW_PARSE_MISMATCH above.
- **Recommendation candidates.** 6 ISINs now have their candidate in a newer capture: GGRN `_84`, AIHC `_88`, GPIM `_89` and
  TANM `_93` (new EGX histories; a quote is never the candidate while a dated history exists), MBEG (Yahoo `_75`) and COMI (refresh
  `_71`, later than `_47`). 25 keep the same capture under a re-derived quote id. Every decision stays NOT_ADMITTED.
- **The other 8 new EGX histories** have no testable event (ROUTE_INFERRED); the 9 Yahoo histories are INCONSISTENT. None is
  suitable.
- **Profile:** 8 series, the latest suitable series per name. **Daily report** (REAL mode, as of 9 Oct): 222 cards, 222/222
  ABSTAIN, "Modeled fees: EGP 2 per executed order; other fees excluded."
- **Evidence:** `docs/evidence/research_home_v10_vs_v9.json`, `docs/evidence/collection_e2e_2026-10-08_evening_v10.json`.

**Unchanged.** The calendar file and its CONFLICT status, price_basis UNKNOWN, permissions UNDECIDED, the identity and market-rule
blockers, the basis determination (v2026-10-06.3), the EGP 2 owner fee model, and the collector with its scheduled task. GGCC
and ZMID each rest on a single tested event; this is event-specific consistency, not a price basis.
