# EGX Quant Lab daily report — 2026-10-05

> **REAL MODE — certified/imported data only**

Issued 2026-10-05T13:45:00+00:00 · run `run_451b84a77f16c5039b64` · profile balanced v1 · strategy: none approved (baseline forecasts only)

> Modeled fees (owner-flat-egp2, OWNER_MODEL): Modeled fees: EGP 2 per executed order; other fees excluded. Results are after modeled fees, not after all actual costs.

## Coverage

- Universe on this date: 5 securities; priced fresh: 0; stale: 0; no price: 5; forecasts supported: 0; abstentions: 5
- Quarantined records awaiting review: 0
- AI interpretation: disabled (numbers-only report)

- ⚠ NO_REAL_PRICE_DATA: import certified data (docs/schemas/csv_import.md); no synthetic fallback
- ⚠ STAGED_SOURCES: 5 of 5 securities have research-only staged data that is not admitted

## Portfolio (actual, manually entered)

- Settled cash: 0.00 EGP · available to buy: 0.00 · pending settlement: 0.00 · dividend receivables: 0.00
- Holdings value at last verified closes: — · equity: 0.00


## Recommendations

| Security | Last price (session) | Held | Action | Reason | Median 20s | 90% interval 20s | Net opp. (after modeled fees) | Risk | Confidence |
|---|---|---|---|---|---|---|---|---|---|
| COMI Commercial International Bank-Egypt (CIB) | — (—) | 0 | **ABSTAIN** | required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; FIELDS:close-only (no OHLC); ISSUE:BASIS_INCOMPATIBLE@2019-01-02; ISSUE:BASIS_INCOMPATIBLE@2021-01-03; ISSUE:DATE_CONFLICT@2026-10-04; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); IDENTITY:no dated identity evidence covering 2023-10-08 (series 2023-10-08..2026-10-04; versions start 2026-10-04); PERMISSION:not recorded for EGX_PUBLIC_BETA) | — | not supported | — | UNKNOWN | NONE |
| EGBE Egyptian Gulf Bank | — (—) | 0 | **ABSTAIN** | required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (CURRENCY:USD; BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE) | — | not supported | — | UNKNOWN | NONE |
| HRHO EFG Holding | — (—) | 0 | **ABSTAIN** | required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:BASIS_INCOMPATIBLE@2019-01-02; ISSUE:BASIS_INCOMPATIBLE@2021-01-03; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE) | — | not supported | — | UNKNOWN | NONE |
| TMGH T M G Holding | — (—) | 0 | **ABSTAIN** | required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE) | — | not supported | — | UNKNOWN | NONE |
| CCAP QALAA For Financial Investments | — (—) | 0 | **ABSTAIN** | required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE) | — | not supported | — | UNKNOWN | NONE |

q05–q95 is a central 90% *predictive* interval for the future quoted close, not a min/max or a confidence interval for the mean. Confidence comes from each model's matured forward record.

### COMI — Commercial International Bank-Egypt (CIB) البنك التجاري الدولي -مصر (سى اى بى )

- Action **ABSTAIN**: required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; FIELDS:close-only (no OHLC); ISSUE:BASIS_INCOMPATIBLE@2019-01-02; ISSUE:BASIS_INCOMPATIBLE@2021-01-03; ISSUE:DATE_CONFLICT@2026-10-04; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); IDENTITY:no dated identity evidence covering 2023-10-08 (series 2023-10-08..2026-10-04; versions start 2026-10-04); PERMISSION:not recorded for EGX_PUBLIC_BETA)
- Risk UNKNOWN: vol — ann., 20-session q05 return —, exit days —; vetoes: liquidity unknown: no volume data
- RESEARCH_ONLY: not admitted, not a current or executable price: last staged session 2026-10-04 (close 126.99), 1 session(s) behind expected 2026-10-05 (PROVISIONAL count: calendar CONFLICT)
  - blocked: BASIS:UNKNOWN
  - blocked: FIELDS:close-only (no OHLC)
  - blocked: ISSUE:BASIS_INCOMPATIBLE@2019-01-02
  - blocked: ISSUE:BASIS_INCOMPATIBLE@2021-01-03
  - blocked: ISSUE:DATE_CONFLICT@2026-10-04
  - blocked: ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04
  - blocked: CALENDAR_UNVERIFIED:CONFLICT
  - blocked: STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL)
  - blocked: IDENTITY:no dated identity evidence covering 2023-10-08 (series 2023-10-08..2026-10-04; versions start 2026-10-04)
  - blocked: PERMISSION:not recorded for EGX_PUBLIC_BETA
- ⚠ NO_PRICE
- ⚠ NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; FIELDS:close-only (no OHLC); ISSUE:BASIS_INCOMPATIBLE@2019-01-02; ISSUE:BASIS_INCOMPATIBLE@2021-01-03; ISSUE:DATE_CONFLICT@2026-10-04; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); IDENTITY:no dated identity evidence covering 2023-10-08 (series 2023-10-08..2026-10-04; versions start 2026-10-04); PERMISSION:not recorded for EGX_PUBLIC_BETA)

### EGBE — Egyptian Gulf Bank البنك المصري الخليجي

- Action **ABSTAIN**: required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (CURRENCY:USD; BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE)
- Risk UNKNOWN: vol — ann., 20-session q05 return —, exit days —; vetoes: liquidity unknown: no volume data
- RESEARCH_ONLY: not admitted, not a current or executable price: last staged session 2026-10-04 (close 0.535), 1 session(s) behind expected 2026-10-05 (PROVISIONAL count: calendar CONFLICT)
  - blocked: CURRENCY:USD
  - blocked: BASIS:UNKNOWN
  - blocked: ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04
  - blocked: CALENDAR_UNVERIFIED:CONFLICT
  - blocked: STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL)
  - blocked: PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE
- ⚠ NO_PRICE
- ⚠ NOT_ADMITTED: staged research-only data (CURRENCY:USD; BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE)
- ⚠ FEES_NOT_MODELED: unknown rule: COMMISSION on 2026-10-05 (fee profile owner-flat-egp2 is EGP-denominated; trade currency USD)

### HRHO — EFG Holding مجموعة اي اف جي القابضة

- Action **ABSTAIN**: required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:BASIS_INCOMPATIBLE@2019-01-02; ISSUE:BASIS_INCOMPATIBLE@2021-01-03; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE)
- Risk UNKNOWN: vol — ann., 20-session q05 return —, exit days —; vetoes: liquidity unknown: no volume data
- RESEARCH_ONLY: not admitted, not a current or executable price: last staged session 2026-10-04 (close 26.05), 1 session(s) behind expected 2026-10-05 (PROVISIONAL count: calendar CONFLICT)
  - blocked: BASIS:UNKNOWN
  - blocked: ISSUE:BASIS_INCOMPATIBLE@2019-01-02
  - blocked: ISSUE:BASIS_INCOMPATIBLE@2021-01-03
  - blocked: ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04
  - blocked: CALENDAR_UNVERIFIED:CONFLICT
  - blocked: STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL)
  - blocked: PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE
- ⚠ NO_PRICE
- ⚠ NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:BASIS_INCOMPATIBLE@2019-01-02; ISSUE:BASIS_INCOMPATIBLE@2021-01-03; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE)

### TMGH — T M G Holding مجموعة طلعت مصطفى القابضة

- Action **ABSTAIN**: required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE)
- Risk UNKNOWN: vol — ann., 20-session q05 return —, exit days —; vetoes: liquidity unknown: no volume data
- RESEARCH_ONLY: not admitted, not a current or executable price: last staged session 2026-10-04 (close 88.9), 1 session(s) behind expected 2026-10-05 (PROVISIONAL count: calendar CONFLICT)
  - blocked: BASIS:UNKNOWN
  - blocked: ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04
  - blocked: CALENDAR_UNVERIFIED:CONFLICT
  - blocked: STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL)
  - blocked: PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE
- ⚠ NO_PRICE
- ⚠ NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE)

### CCAP — QALAA For Financial Investments القلعة للاستثمارات المالية

- Action **ABSTAIN**: required coverage missing: NO_PRICE, NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE)
- Risk UNKNOWN: vol — ann., 20-session q05 return —, exit days —; vetoes: liquidity unknown: no volume data
- RESEARCH_ONLY: not admitted, not a current or executable price: last staged session 2026-10-04 (close 6.77), 1 session(s) behind expected 2026-10-05 (PROVISIONAL count: calendar CONFLICT)
  - blocked: BASIS:UNKNOWN
  - blocked: ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04
  - blocked: CALENDAR_UNVERIFIED:CONFLICT
  - blocked: STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL)
  - blocked: PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE
- ⚠ NO_PRICE
- ⚠ NOT_ADMITTED: staged research-only data (BASIS:UNKNOWN; ISSUE:SESSION_LABEL_UNVERIFIED@2026-10-04; CALENDAR_UNVERIFIED:CONFLICT; STALE:1 sessions behind expected 2026-10-05 (PROVISIONAL); PERMISSION:not recorded for EGX_PUBLIC_BETA_QUOTE)

## Summary

Session 2026-10-05 (real mode), strategy: no approved strategy (baseline forecasts only). ABSTAIN: COMI, EGBE, HRHO, TMGH, CCAP. 5 abstentions; 0 stale prices.

_Summary source: template_

## Record integrity

- Report numeric hash: `ee0238e9e59ea68f6ccf701b9e5d11c0103907eaff93f92e9c666c37d7d3182c`
- Inputs: {'approval_id': None, 'bars_rows': 0, 'feature_set': 'baseline_v1@1.0.0', 'rule_ids': []}
