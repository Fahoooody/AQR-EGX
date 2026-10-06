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

## 2. Adjustment basis

**EGX `price-volume-points` close (EMPIRICAL RAW, determination `2026-10-06.2`).** Each provider-reported split/bonus inside a
series' window is tested on that series' own closes. The ex-date log move is compared with ln(event ratio):

| Result | Condition |
|---|---|
| INCONCLUSIVE | abs(ln ratio) <= 3 x the series' robust daily sigma, so an ordinary day could look the same |
| DROP_SEEN | The observed move is closer to ln(ratio) than to 0 |
| NO_DROP | Otherwise |

Results, ln(event) vs ln(observed):

| Security | Event | ln(event) | ln(observed) | Daily sigma | Result |
|---|---|---:|---:|---:|---|
| COMI | 11:10, 2025-12-17 | 0.095 | 0.124 | 0.015 | DROP_SEEN |
| INFI | 1.1, 2024-02-08 | 0.095 | 0.108 | 0.016 | DROP_SEEN |
| INFI | 1.15, 2025-02-20 | 0.140 | 0.137 | 0.016 | DROP_SEEN |
| INFI | 1.4, 2026-02-18 | 0.337 | 0.343 | 0.016 | DROP_SEEN |
| ARAB | 6:1, 2024-05-14 | 1.792 | 1.825 | 0.019 | DROP_SEEN |

That is 5 of 5 DROP_SEEN, with 0 INCONCLUSIVE and 0 NO_DROP. The route serves as-traded closes, not split- or dividend-adjusted.

**Policy after independent review:**
- **TESTED_RAW.** Only series whose own data passes a discriminating test are staged RAW: COMI, INFI and ARAB.
- **ROUTE_INFERRED_RAW.** Other series of the route stay UNKNOWN with this status. They are used for close-only research only
  where a corporate-action source exists for the ISIN.
- **Contradiction.** A NO_DROP result would stage the series UNKNOWN with a BLOCKING `BASIS_CONTRADICTED` issue.
- **Revisions.** Series staged under an older determination version are flagged superseded until re-imported.

There is no official statement of the route's basis.

**Yahoo chart close (INCONSISTENT).**
- It equals the EGX close except in windows of about 3–60 sessions just before each event, where it is divided by the event
  ratio:
  - COMI x1.100, 2025-12-08..16;
  - INFI x1.400, 2026-02-09..17;
  - ARAB x6.000, 2024-05-07..13.
- Outside those windows it is not adjusted for the same events, so its history mixes bases. `adjclose` is additionally
  dividend-adjusted.
- Agreement with EGX: 87–98% of 666–708 overlapping days per security, within 0.5% (INFI 612/707 is the low end).
- Yahoo series are therefore NOT_SUITABLE for returns.

**Independence.** Kaggle `mahmoudalrefaey/...` states Yahoo Finance as its source, so it is not independent of Yahoo. Neither
Kaggle nor Yahoo corroborates EGX independently. The basis finding rests on the EGX data's own discontinuities.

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
determination 2026-10-06.2.

| Intended use | Securities | Basis |
|---|---|---|
| Captured (any source) | 222 | Current snapshot, plus histories and archives |
| Close-only research (`SUITABLE_LIMITED`) | **8** | EGX history: COMI, INFI and ARAB (TESTED_RAW); TMGH, HRHO, CCAP, ETEL and ASPI (ROUTE_INFERRED_RAW, with a provider event source) |
| OHLC research | 0 | EGX history has no open/high/low; Yahoo basis is inconsistent; Kaggle basis is unknown |
| Execution backtest | 0 | Tick, lot and settlement are not VERIFIED |
| Recommendation | 0 | See below |

- **Close-only research conditions:**
  - current listing only;
  - source-use rights are the owner's decision;
  - masks as in section 7.
- **Not suitable:**
  - KRDI, AIDC, KASABF, ACAP and CPME (untested basis, no event source);
  - CFGH (USD).
- **Recommendation blockers.** Typical for these securities (COMI):
  - close-only data;
  - calendar CONFLICT;
  - 1 session stale (provisional);
  - no historical identity evidence;
  - permission undecided.

  The others also have unknown basis, or are 123–161 sessions stale (Kaggle only).

## 10. Research output: close-only profile (descriptive)

Produced by `scripts/research/close_only_profile.py`, with one series per security (a series tested on its own data is preferred):
- **Returns:** close-to-close on the EGX history, excluding masked sessions.
- **Volatility:** annualised with sqrt(250).
- **Traded value:** close x volume.

| Ticker | Basis | Sessions | Returns used / excluded | Ann. vol % | Median traded value (EGP m) | Last-250 return % | Max drawdown % |
|---|---|---:|---:|---:|---:|---:|---:|
| COMI | TESTED_RAW | 706 | 704 / 1 | 30.3 | 252.38 | 45.2 | -26.8 |
| TMGH | ROUTE_INFERRED_RAW | 708 | 707 / 0 | 49.2 | 191.60 | 63.7 | -44.2 |
| HRHO | ROUTE_INFERRED_RAW | 707 | 706 / 0 | 35.0 | 125.14 | -7.1 | -38.6 |
| CCAP | ROUTE_INFERRED_RAW | 707 | 706 / 0 | 52.7 | 88.81 | 169.8 | -51.8 |
| ETEL | ROUTE_INFERRED_RAW | 708 | 707 / 0 | 37.5 | 38.30 | 221.4 | -30.4 |
| ARAB | TESTED_RAW | 706 | 704 / 1 | 54.7 | 15.63 | 34.4 | -69.4 |
| ASPI | ROUTE_INFERRED_RAW | 708 | 707 / 0 | 47.1 | 5.45 | 26.7 | -55.2 |
| INFI | TESTED_RAW | 707 | 703 / 3 | 54.2 | 4.10 | 69.5 | -40.5 |

**Reading notes:**
- These are nominal EGP price returns over a period of high inflation and currency depreciation in Egypt, so they are not real
  returns.
- "Last-250" uses the latest 250 unmasked returns.
- What the table does support: liquidity screening (1.3 to 252 EGP m per session) and volatility regimes.
- What it does not support: strategy claims or recommendations.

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

## 12. Independent review (Opus, read-only) and what changed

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

