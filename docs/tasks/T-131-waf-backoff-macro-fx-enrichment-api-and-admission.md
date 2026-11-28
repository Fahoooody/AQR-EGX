# T-131 — WAF daily backoff, live FX & interest rates, pipeline enrichment, read-only API & admission readiness

Status: IN_PROGRESS
Branch: task/T-131
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-131
Writer: Antigravity / Gemini

## Goal
Implement the 6 verified collector, macro, enrichment, API, admission, and Round 2 polish improvements:
1. Per-ISIN 7-day WAF failure backoff for `--daily` EGX collection (`daily_backoff.py` + `collect.py` deployment with rollback).
2. World Bank Egypt interest rates (`FR.INR.LEND`, `FR.INR.DPST`, `FR.INR.RINR`) + free live daily FX (`open.er-api.com` v6) in `egypt_macro.py`.
3. Daily enrichment runner (`daily_enrichment.py`) wiring macro, read-only disclosure tagging, and EGX-vs-EODHD bar reconciliation into `Run-Disclosures-History-Eodhd-Then-Market.ps1`.
4. Read-only staging-to-research admission readiness evaluator (`research_admission_check.py`).
5. Read-only API endpoints `/api/v1/research/macro`, `/api/v1/research/disclosures`, and `/api/v1/research/reconciliation` (`enrichment_view.py` + `app.py`).
6. Round 2 minor polish (`bool` `page_size` guard, `LOAD_FAILED` status preservation, `http_status` on `MacroFetchError`, `.`/`..` + URL authority guards).

## Resources & Boundaries
- No `pip install`, `uv run`, or `uv sync`; no EGX/EODHD quota calls spent (`9 / 25` EGX calls preserved for `19:30 Cairo`); `admission="RESEARCH_ONLY"`, `production_eligible=False`, `calendar_verified=False`.

## Checks
- Pending implementation and clean-SHA `verify.ps1 -Task T-131`.

## Next action
Complete implementation, patch `collect.py` with rollback & isolated test, verify clean SHA via `scripts\verify.ps1 -Task T-131`, run zero-EGX-call enrichment, and record handoff.
