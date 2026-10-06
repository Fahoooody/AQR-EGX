# Sample REAL-mode report over the owner's EGX data pilot (2026-10-05)

_Regenerated 2026-10-06 at commit `6e49d29` on the owner's Windows PC, from the owner's local copy of the package (46/46 files match `docs/evidence/pilot_mirror_manifest.json`). Changes since the first run: the owner fee profile (EGP 2 per executed order) replaces the RuleBook fee rules, and the calendar status is derived from every row (CONFLICT)._

**What this shows.** The owner's data package was staged as `RESEARCH_ONLY`. A REAL-mode daily report was run on it with
an empty actual portfolio, no approved strategy (so the separate paper lane proposes and fills nothing) and AI disabled.
Nothing was admitted, so every card abstains and lists its blocking reasons. This is **software evidence**. It says nothing
about investment value.

Reproduce (needs the package mirrored to `data/pilot_raw/egx_data_pilot`, which is git-ignored):

```
uv sync --frozen --extra research
uv run python scripts/real_sample/run_pilot_report.py data/pilot_raw/egx_data_pilot --out docs/evidence/pilot_real_report
# (uses a NEW temporary home; an existing --home is reset only if it carries the throwaway marker)
# or step by step in your own REAL home:
uv run egxlab --mode real staging import-pilot --pilot-dir data/pilot_raw/egx_data_pilot --register-securities
uv run egxlab --mode real staging coverage --now 2026-10-05T13:45:00Z --out-json cov.json --out-csv cov.csv
```

The report is issued at 2026-10-05T13:45Z (16:45 Cairo). The expected last completed EGX session is **2026-10-05**: a Monday,
after the 14:30 close plus a 60-minute publish lag. The holiday calendar is `config/egx_calendar.csv` and is UNVERIFIED.

## Files
| File | Content |
|---|---|
| `report.md` / `report.json` | The stored daily report: 5 sample securities, 5/5 **ABSTAIN**, a `RESEARCH_ONLY` block per card. A rerun is reused with the same report id |
| `evidence.json` | Import summary (first and idempotent second import), admission reason counts, report checks |
| `coverage_manifest.{json,csv}` | All 222 snapshot ISINs: each staged series (source, basis, fields, first/last session, sessions behind expected), freshness of dated history, admission decision and reasons. Holds sessions and reasons only, no prices |

Sample securities:
- **COMI**: EGX history to 4 Oct, plus a date conflict with the quote.
- **CCAP, HRHO**: EGX history to 1 Oct.
- **TMGH**: snapshot plus Kaggle only.
- **EGBE**: a US$ instrument.

The committed report therefore carries only five research-only closes.

## What was staged (`import_pilot`, 22–28 s; a second import stages 0 series, 0 bars, 0 issues)
| Source | Series | Bars | Basis | Notes |
|---|---|---|---|---|
| EGX public beta history (`price-volume-points`, 1095 days) | 3 | 2,120 | UNKNOWN | close and volume only. Open/high/low stay **missing** (never filled). Raw JSON sha256 re-verified |
| EGX public beta quote snapshot (`market-watch`, 5 pages) | 222 | 222 | UNKNOWN | One bar at the labelled date. `lastPrice` is never used as a close. All 5 raw pages mirrored and hash-verified; every CSV row re-parsed against its raw record (0 `RAW_PARSE_MISMATCH`) |
| Yahoo chart (`COMI.CA`, `CCAP.CA`, `HRHO.CA`) | 3 | 16,781 | PROVIDER_ADJUSTED | `close` is split-adjusted. `adjclose` is kept separately and never mixed. 49 dividend/split events stored, not applied. Null and latest rows quarantined |
| Kaggle `mahmoudalrefaey/egx-egyptian-stocks-2021-2026` (CC0) | 170 of 198 | 208,917 | UNKNOWN | 28 files unmapped to the current snapshot, so not staged |
| Kaggle `noureldinomran/egyptian-stock-exchange-egx30` (CC0) | 35 of 39 | 37,350 | UNKNOWN | `Price` is treated as a provisional close. Abbreviated volume ("1.02M") left missing |
| Kaggle `theahmedrmdan/latest-egx-ipos-ohlcv-data` (Apache-2.0) | 28 of 28 | 40,559 | UNKNOWN | 80 duplicate-session rows rejected (first kept) |

The Kaggle zips were read in memory with `zipfile`. Nothing was extracted or executed, and none contained `.py`/`.ipynb`
members. Each zip's sha256 matches the owner's probe. Licence, publisher update time and per-file hash are recorded.

## Issues recorded (480)
| Kind | Severity | Count | Meaning |
|---|---|---|---|
| `SESSION_LABEL_UNVERIFIED` | BLOCKING | 222 | Every snapshot row is labelled `lastTradeDate=2026-10-04`, but `writeTime=202610051535`, which is after the 5 Oct session (timezone unstated). Which session the quote describes is unresolved |
| `DATE_CONFLICT` | BLOCKING | 1 | COMI 2026-10-04: history close **126.99** vs snapshot closePrice **126.05**. Neither is assumed correct |
| `BASIS_INCOMPATIBLE` | BLOCKING | 4 | COMI and HRHO: on the earliest common session, Kaggle close, Yahoo close and Yahoo adjclose differ by more than 0.5%. COMI 2021-01-03: 27.4563 / 29.4783 / 26.1669. These series are never combined |
| `OHLC_INCONSISTENT` | WARNING | 244 | Series with bars whose open or close lies outside [low, high]. Each bar is flagged `OHLC_RANGE` |
| `STALE_QUOTE_METADATA` | WARNING | 3 | Yahoo `meta.regularMarketPrice` is dated 2024-07 (COMI 81.2). It is never staged as a price |
| `LATEST_ROW_QUARANTINED`, `NULL_ROWS_QUARANTINED` | WARNING | 3 + 3 | Yahoo partial or latest and null rows are not staged |

## Freshness against the expected session 2026-10-05
- **Snapshot**: all 222 rows labelled 2026-10-04, so 1 session behind, and the label itself is unverified.
- **EGX history**:
  - COMI ends 2026-10-04 (1 behind).
  - CCAP and HRHO end 2026-10-01 (2 behind).
- **Dated history per ISIN** (any history source, see `history_sessions_behind`):
  - 3 ISINs end 2026-10-04.
  - 155 end with Kaggle on 2026-02-04 (161 sessions behind).
  - 28 IPO files end 2026-04-02 (123 behind).
  - 1 ends 2023-08-09.
  - **35 have no history at all**.

## Admission: 0 of 222 admitted
Admission blockers across the 222 ISINs (each ISIN can have several):
- `BASIS:UNKNOWN`, `ISSUE:SESSION_LABEL_UNVERIFIED`, `CALENDAR_UNVERIFIED`, `STALE` (1 session behind, **PROVISIONAL**),
  `PERMISSION` (no permitted-use review recorded): 222 each
- `IDENTITY`: 218. Only the 5 sample securities were registered from the current snapshot. Their identity starts on
  the snapshot date, so it cannot cover COMI's history from 2023; the 4 quote-only samples are covered for 4 Oct only
- `CURRENCY:USD`: 9
- `ISSUE:BASIS_INCOMPATIBLE`: 4 (COMI and HRHO)
- `ISSUE:DATE_CONFLICT`: 1 (COMI)
- `FIELDS:close-only`: 1

Session counts are PROVISIONAL because the holiday calendar is UNVERIFIED, and 6 Oct (aggregator holiday) vs 8 Oct
(government substitute holiday) is unresolved without an exchange notice. Raw evidence: 11 of 11 payloads verified.

The report's coverage flags are:
- `NO_REAL_PRICE_DATA`: no certified prices were imported.
- The report-wide `COST_RULES_UNKNOWN` flag is gone: the default owner profile `owner-flat-egp2` ("Modeled fees: EGP 2 per executed order; other fees excluded.") needs no fee rules. EGBE, a USD-quoted line, carries its own `FEES_NOT_MODELED` flag, since the profile is EGP-denominated. Tick, lot and settlement rules are still unverified and still block sizing.
- `STAGED_SOURCES: 5 of 5 ... not admitted`.

## What would let a security be admitted (none can be resolved from this package)
1. **Adjustment basis.** A source that states it is RAW (unadjusted), with corporate actions sourced separately; or written
   confirmation of the EGX beta API's convention.
2. **Session semantics.** Confirm whether the market-watch `lastTradeDate` / `writeTime` pair refers to 4 or 5 October,
   for example by capturing the snapshot again before and after a session close.
3. **COMI conflict.** Resolve 126.99 vs 126.05 against an official end-of-day bulletin.
4. **Permitted use.** A recorded review of the EGX beta API and the Kaggle licences for this use. Admission requires the
   source in `permitted_sources`.
5. **Freshness.** A capture after the expected session.
6. **Security master.** The 222-row snapshot is a current list, not a historical master. Delisted names and past
   identities are missing, so no history before the snapshot date has dated identity evidence.
7. **Calendar.** A verified EGX holiday calendar, including the exchange's own decision on 6 vs 8 October.
