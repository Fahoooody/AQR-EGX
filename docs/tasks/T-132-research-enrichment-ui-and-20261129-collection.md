# T-132 — Research Enrichment UI (`/research`) & `2026-11-29` Live Collection

Status: IN_PROGRESS
Branch: task/T-132
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-132
Writer: Antigravity / Gemini

## Goal
1. Run `2026-11-29` freshly reset EODHD 20-call rotation + `PAGE_SIZE=100` EGX disclosure catch-up + zero-quota enrichment/admission refresh + read-only `mubasher` / `HALN.CA` failure diagnostics (`21 / 25` EGX calls preserved for `19:30 Cairo`).
2. Add read-only Research UI panels (`web/src/pages/EnrichmentOverview.tsx`, `web/src/pages/Research.tsx`, `web/src/schemas.ts`, `web/src/api.ts`, `web/src/enrichmentOverview.test.tsx`) for `/api/v1/research/macro`, `/api/v1/research/disclosures`, and `/api/v1/research/reconciliation`.

## Live Collection & Diagnostics (`2026-11-29`)
- **EGX Disclosures (`PAGE_SIZE=100`):** 4 EGX calls used (`21 / 25` Cairo calls remaining for `19:30 Cairo`) — closed 4 full ended days (`2026-10-28`: 47 items, `2026-10-29`: 46 items, `2026-10-30`: 0 items, `2026-10-31`: 0 items); total tagged sightings raised from 127 to **220**.
- **EODHD (`2026-11-29` UTC):** 20 / 20 free UTC calls (`usage_before: 0 -> usage_after: 20`, `catalogue: CACHED`, `extra_balance_unchanged: true`) across 20 newly captured EGX equities (`KORA`, `GGRN`, `ASCM`, `ISMQ`, `ZMID`, `AIND`, `GPIM`, `IDRE`, `UEGC`, `GGCC`, `TANM`, `PRDC`, `IEEC`, `MBEG`, `NCCW`, `DOMT`, `ELNA`, `SUGR`, `AJWA`, `ADPC`).
- **Enrichment & Admission Readiness (`0` quota calls):** `reconciliation_stocks` expanded from 19 to **39** (`MATCH: 5,759`, `ROUNDING_DIFF: 673`, `SPLIT_OR_BASIS_DIFF: 12`, `PRICE_CONFLICT: 21`, `PRIMARY_MISSING_SECONDARY_PRESENT: 2,041`); `ADMISSION_READINESS.json` evaluated 222 securities (`ELIGIBLE_RESEARCH_ONLY: 203`, `QUARANTINED_CONFLICT: 8`, `INSUFFICIENT_HISTORY: 11`).
- **Read-Only Root Causes Confirmed:**
  - `HALN.CA` (`EGS59231C018`, attempt `#963`, raw `ffa8a509...bin`, 176 bytes): EGX BFF returned HTTP 200 JSON `{"data":null,"success":false,"message":"no price volume values found for this paper within the given period","totalCount":0,...}` (not F5 WAF).
  - `mubasher` (`mubasher_capture_20261128T173146Z.json`): `english.mubasher.info` served an identical 23,542-byte Angular CSR shell HTML (`sha256: dbb5cc6c...html`, `<title>MubasherInfo</title>`, `data-beasties-container`) on all 6 quote/statements URLs, leaving SSR quote/statement extraction `FAILED` / `NO_DATA`.
