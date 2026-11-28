# T-130 — EGX BFF expansion, Egypt macro collector, and open-source data adapters

Status: READY_FOR_REVIEW
Branch: task/T-130
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-130
Writer: Antigravity / Gemini
Code commit: 74013ef3

## Goal
Implement the approved open-source and public-route improvements in AQR Lab to expand EGX notice/filing coverage, add free Egypt macroeconomic/FX/T-bill collection, add GLEIF LEI corroboration, add multi-source price reconciliation (`egx-desk` pattern), add bilingual Arabic/English disclosure tagging, add the PDF OCR/text extraction benchmark harness, and add civil-holiday candidate + `invoicer` broker-confirmation bridges.

## Scope
- `src/egxlab/staging/egx_disclosures.py`: Add `ISSUER_DISCLOSURE_SEC_IDS`, `LISTING_MEMBER_SEC_IDS`, `ALL_NEWS_SEC_IDS`, `FINANCIAL_STATEMENTS_URL`, `FINANCIAL_STATEMENTS_PAGED_URL`, `build_financial_statements_payload`, `build_route_request`, and `EgxDisclosureClient.fetch_listing_and_members` / `fetch_financial_statements`.
- `src/egxlab/staging/scheduled_disclosures.py`: Raise default `PAGE_SIZE` to `100` (with `--page-size` CLI arg, `1..100`) to double daily disclosure catch-up capacity within `RECOVERY_CAP = 4`.
- `src/egxlab/staging/egypt_macro.py`: Stdlib-only collector and append-only `MacroLedger` for World Bank API v2, IMF DataMapper API v1, and public CBE FX mirror rates (`Decimal` values, `RESEARCH_ONLY`).
- `src/egxlab/identity/gleif.py`: GLEIF `/api/v1/lei-records` corroboration adapter matching `openfigi.py` (`historical_identity_certified=False`).
- `src/egxlab/staging/bar_reconciliation.py`: `Decimal` per-bar provenance, rounding, split/basis disagreement, and conflict reconciliation (`infers_exchange_closure=False`).
- `src/egxlab/extract/disclosure_tagger.py`: Deterministic bilingual Arabic/English event tagger (`PROVISIONAL`, `admits_financial_figures=False`) + read-only SQLite `recovery_sighting` summary.
- `src/egxlab/extract/pdf_benchmark.py`: Multi-engine PDF extraction benchmark (`pymupdf` + graceful `NOT_INSTALLED` probes for `docling`, `paddleocr`, `ocrmypdf`, `bidi`) and Eastern Arabic numeral normalization.
- `src/egxlab/staging/holiday_candidates.py`: `holidays.EG` candidate civil-holiday adapter (`calendar_verified=False`, graceful `NOT_INSTALLED` fallback).
- `src/egxlab/staging/invoicer_bridge.py`: `Decimal` parser & fee-reconciliation verifier for `invoicer` JSON/CSV broker confirmations (`RECONCILIATION_MISMATCH` fail-closed).
- Unit tests under `tests/unit/` covering all new modules and updated `scheduled_disclosures` / `egx_disclosures`.

## Resources & Boundaries
- No `pip install`, `uv run`, or `uv sync`; no edits to main checkout `C:/Users/mofah/Desktop/AQR-EGX`; no EGX or EODHD daily quota calls spent; no broker credentials; `admission="RESEARCH_ONLY"`.

## Acceptance
- All new and touched unit tests pass via `scripts\verify.ps1 -Task T-130` on a clean committed SHA.
- Safe live macro capture (`outputs/egypt_macro_v1`) and read-only tagging of retained `disclosure_recovery.sqlite` (`outputs/tasks/T-130/DISCLOSURE_TAGS_SUMMARY.json`) succeed without touching protected collector data.

## Checks
- Clean-SHA `scripts\verify.ps1 -Task T-130` PASS (`43 passed in 2.63s`): `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-130/runs/20261128T133128641Z_426081_74013ef3/stamp.json` (commit `74013ef3`).
- Live non-EGX macro capture (`outputs/egypt_macro_v1/egypt_macro.sqlite`): World Bank API v2 returned 329 Egypt observations across 5 indicators (`FP.CPI.TOTL.ZG`, `NY.GDP.MKTP.CD`, `NY.GDP.MKTP.KD.ZG`, `FI.RES.TOTL.CD`, `PA.NUS.FCRF`); IMF DataMapper v1 returned HTTP 403; CBE mirror returned `data_moved_to_free_account` error (handled cleanly without silent 0-row pass).
- Read-only disclosure tagging (`outputs/tasks/T-130/DISCLOSURE_TAGS_SUMMARY.json`): 127 retained sightings classified (`BOND_COUPON_OR_REDEMPTION`: 43, `LISTING_OR_DELISTING`: 28, `OTHER`: 19, `BOARD_DECISION`: 11, `GENERAL_ASSEMBLY`: 9, `TREASURY_SHARES`: 9, `FINANCIAL_RESULTS`: 4, `TRADING_HALT_OR_RESUME`: 2, `DIVIDEND`: 1, `INSIDER_TRADING`: 1).
- Engine probe (`outputs/tasks/T-130/PDF_ENGINES_STATUS.json`): `pymupdf 1.28.2` installed; `docling`, `paddleocr`, `ocrmypdf`, `bidi`, and `holidays` gracefully report `NOT_INSTALLED`.

## Next action
Independent read-only code review of `74013ef3` before local integration and any scheduled-deployment update (e.g., deploying `PAGE_SIZE=100` to `outputs/egx_history_backfill/t127/`).
