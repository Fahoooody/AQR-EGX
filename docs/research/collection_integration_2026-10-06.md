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
  - Yahoo event lists come from the app's own parse of Yahoo's raw payload. They are unverified, and an empty list does not
    establish that no action occurred.

**Yahoo chart close (INCONSISTENT).**
- It equals the EGX close except in windows of about 3–60 sessions just before each event, where it is divided by the event
  ratio:
  - COMI ×1.100, 2025-12-08..16;
  - INFI ×1.400, 2026-02-09..17;
  - ARAB ×6.000, 2024-05-07..13.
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
| After review 2 (this revision) | 3 | Event consistency on the series' own data is now required; empty provider event lists no longer count as coverage |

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

Produced by `scripts/research/close_only_profile.py`.
- **Kept and listed.** Every masked session (event ex-dates, and unexplained moves above 25%) is listed with its raw move.
- **Withheld.** Full-period return and drawdown are withheld whenever a session is masked.
- **Segments.** Statistics are given for the longest contiguous segment with no masked session; a segment is a sub-period, not
  the series.
- **Censored volatility.** `censored_ann_vol_pct` uses all unmasked returns and is labelled as censored.
- **Not reported.** There is no "last N retained returns" figure.

| Ticker | Sessions | Masked moves (kept) | Full period | Longest clean segment | Seg. sessions | Seg. vol % | Seg. return % | Seg. max DD % | Censored vol % | Median traded value (EGP m) |
|---|---:|---|---|---|---:|---:|---:|---:|---:|---:|
| COMI | 706 | 2025-12-17 event −11.7% | WITHHELD | 2023-10-09..2025-12-16 | 516 | 30.5 | 95.8 | −26.8 | 30.3 | 252.38 |
| ARAB | 706 | 2024-05-14 event −83.9% | WITHHELD | 2024-05-15..2026-10-04 | 575 | 48.8 | −29.7 | −69.4 | 54.7 | 15.63 |
| INFI | 707 | 2024-02-08 −10.3%; 2025-02-20 −12.8%; 2026-02-18 −29.1% (events) | WITHHELD | 2024-02-11..2025-02-19 | 250 | 57.5 | 36.8 | −33.4 | 54.2 | 4.10 |

**Reading notes:**
- These are nominal EGP price returns (no dividends) over a period of high inflation and currency depreciation in Egypt.
- Segment figures describe that sub-period only.
- This is not a strategy test.

## 11. Collector schedule

The collector's own task, `EGX-Research-Collector-v1`, reads back from Task Scheduler as follows:
- action: Windows PowerShell running `Run-Collection.ps1 -BatchSize 10 -SnapshotPhase Evening`;
- trigger: 20:30 Cairo daily, 2026-10-06 to 2026-11-04;
- ownership marker in its Description;
- LastRunTime unset and LastTaskResult 267011 ("has not yet run").

It is separate from the app's temporary `EGXQuantLabSelfTest-*` task, which was removed after the 2026-10-06 pilot and is
confirmed absent. Nothing was registered, moved or changed for the collector. Its first scheduled run is recorded in
`docs/READINESS.md` once observed.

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

