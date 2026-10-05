# Real-data sample through the CSV route — 2026-10-05 (cloud container)

**Source.** Bigdata.com MCP connector on the owner's account. Its company tearsheet comes from the provider "Corporate
Fundamentals" (FMP). Retrieved 2026-10-05T12:58:17Z. Values were transcribed into
`data/real_sample/bigdata_transcription.json`, which is **git-ignored**: vendor data is used privately and not redistributed.
Reproduce with `uv run python scripts/real_sample/run_real_sample.py <transcription.json> --out <dir>`.
The script writes the CSVs and provenance sidecars, imports them into a fresh REAL store and runs the daily report.

**What the vendor returned**

| Security | Identity (ISIN, listing) | Price | Corporate actions |
|---|---|---|---|
| COMI, Commercial International Bank | EGS60121C018, XCAI:COMI | 1 quote: close 81.20 EGP, **vendor timestamp 2024-07-23**; all period changes 0; volume 0 (treated as unknown) | 6 cash dividends, 2020–2026 |
| ETEL, Telecom Egypt | EGS48031C016, XCAI:ETEL | **none** ("No data found for entity ID") | none |

**Import results (real mode)**

| File | Inserted | Quarantined / refused | Reason |
|---|---|---|---|
| securities.csv | 2 | 0 | |
| prices.csv | 1 | 4 | unknown security `SWDY`; ambiguous date `23/07/2024`; thousands separator `1,234.5`; currency USD (no FX) |
| corporate_actions.csv | 5 | 1 | vendor row with record date 2020-04-06 **before** ex-date 2020-04-07. This is a real anomaly. A new contract check catches it. |
| market_rules.csv | 0 | 1 | `VERIFIED` without `primary_source` |
| prices_no_provenance.csv | — | whole file refused | no provenance sidecar or header |

**Coverage.** There is 1 bar for COMI and 0 for ETEL. Sun–Thu weekdays from 2024-07-23 to 2026-10-05 come to **575**. That is an
upper bound on EGX sessions, because no versioned holiday calendar is held. So price coverage is ≤ 0.17% for COMI and 0% for ETEL.
An empirical forecast needs 120 sessions of history, so neither security is forecastable.

**Daily report (real mode)**: COMPLETE, report reproduces stored records (`verify_report == []`).
- Flags: `MARKET_DATA_STALE` (latest session 804 calendar days before the decision date), `COST_RULES_UNKNOWN`, and
  `CORPORATE_ACTION_UNVERIFIED` (vendor dividends are stored but not applied to holdings until confirmed).
- COMI: **ABSTAIN**, `STALE_PRICE:804_calendar_days`. ETEL: **ABSTAIN**, `NO_PRICE`.

**Defects found by this run and fixed** (with tests)
1. Real mode measured staleness only within the data's own calendar, so a two-year-old quote looked fresh. Staleness is
   now checked against the decision date (`stale_after_calendar_days`, default 5) in the real lane
   (`test_old_quote_is_stale_against_decision_date_in_real_mode`).
2. Missing volume was reported as "no traded volume". It is now "liquidity unknown: no volume data".
3. Corporate actions with record or payment dates before the ex-date are now rejected.

**Conclusion.** The vendor channel available here gives real identity data and dividend history. It does not give a usable
daily price history for EGX: the quote is stale and ETEL is missing. Not certified as a price source. A permitted daily
history remains a missing input.
