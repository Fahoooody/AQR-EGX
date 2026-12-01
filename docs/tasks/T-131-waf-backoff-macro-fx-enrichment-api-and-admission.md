# T-131 — WAF daily backoff, live FX & interest rates, pipeline enrichment, read-only API & admission readiness

Status: INTEGRATED
Branch: task/T-131
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-131
Writer: Antigravity / Gemini
Code commit: 9536fbe9

## Goal
Implement the 6 verified collector, macro, enrichment, API, admission, and Round 2 polish improvements:
1. Per-ISIN 7-day WAF failure backoff for `--daily` EGX collection (`daily_backoff.py` + `collect.py` deployment with rollback).
2. World Bank Egypt interest rates (`FR.INR.LEND`, `FR.INR.DPST`, `FR.INR.RINR`) + free live daily FX (`open.er-api.com` v6) in `egypt_macro.py`.
3. Daily enrichment runner (`daily_enrichment.py`) wiring macro, read-only disclosure tagging, and EGX-vs-EODHD bar reconciliation into `Run-Disclosures-History-Eodhd-Then-Market.ps1`.
4. Read-only staging-to-research admission readiness evaluator (`research_admission_check.py`).
5. Read-only API endpoints `/api/v1/research/macro`, `/api/v1/research/disclosures`, and `/api/v1/research/reconciliation` (`enrichment_view.py` + `app.py` + `cli.py` + `service.py` + `docs/API.md`).
6. Round 2 minor polish (`bool` `page_size` guard, `LOAD_FAILED` status preservation, `http_status` on `MacroFetchError`, `.`/`..` + URL authority guards) and review remediation (`OPEN_ER_API_V6` chronological sorting, `totals_by_status` validation, duplicate EODHD bar handling, `macro_home`/`disclosure_home`/`enrichment_home` CLI wiring & `config_identity`, demo isolation).

## Resources & Boundaries
- No `pip install`, `uv run`, or `uv sync`; no EGX/EODHD quota calls spent (`9 / 25` EGX calls preserved for `19:30 Cairo`); `admission="RESEARCH_ONLY"`, `production_eligible=False`, `calendar_verified=False`.

## Checks
- Clean-SHA `scripts\verify.ps1 -Task T-131` PASS (`1063 passed, 0 failed, 0 skipped` in `63.73s`, exit `0`, 13 unit test files including `test_quant_composition_independent.py` and `test_api_app.py`) at code commit `9536fbe9`: `C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-131/runs/20261128T142727813Z_39d244_9536fbe9/stamp.json`.
- Independent Pro code review (`e9db77c5`): Round 1 `REVIEW_663c854.md` (`CHANGES_REQUIRED` — `B1`, `M1`, `M2`, `m1`–`m5`) -> Round 2 `REVIEW_97d42796.md` (`CHANGES_REQUIRED` — `OPEN_ER_API_V6` chronological sorting + minor guards) -> Final `REVIEW_9536fbe9.md` (`APPROVE`).
- Live `collect.py` patch (`outputs/egx_collection_v1/collect.py`, SHA-256 `0979DCB8...`, rollback `outputs/tasks/T-131/rollback/collect.py.pre_T131.bak` `5A2D8611...`): `--help`, `Run-Collection.ps1 -DryRun`, `Run-Disclosures-History-Eodhd-Then-Market.ps1 -DryRun`, `test_collection.py` (`54 passed`), and isolated temp-DB `--daily` smoke check all passed (`exit 0`, `0` EGX calls spent).
- Live non-EGX macro capture (`outputs/egypt_macro_v1/egypt_macro.sqlite`): parsed 482 observations / inserted 153 new rows (`FR.INR.LEND` 49, `FR.INR.DPST` 49, `FR.INR.RINR` 49, `OPEN_ER_API_V6` 6 daily `EGP/{CCY}` cross-rates; total 482 stored rows).
- Live EGX-vs-EODHD reconciliation (`outputs/tasks/T-131/enrichment/reconciliation_summary.json`): 19 EODHD stocks compared (`MATCH`: 1,930, `ROUNDING_DIFF`: 264, `SPLIT_OR_BASIS_DIFF`: 12 on `WKOL.CA`, `PRICE_CONFLICT`: 17 on `LUTS.CA`, `PRIMARY_MISSING_SECONDARY_PRESENT`: 1,474, `SECONDARY_MISSING`: 4,897, `0` load errors).
- Live admission readiness (`outputs/tasks/T-131/ADMISSION_READINESS.json`): 222 securities evaluated (`ELIGIBLE_RESEARCH_ONLY`: 203, `QUARANTINED_CONFLICT`: 7 [`WKOL.CA`, `LUTS.CA`, `OLFI.CA`, `ATQA.CA`, `SWDY.CA`, `GDWA.CA`, `SPMD.CA`], `INSUFFICIENT_HISTORY`: 12; `non_equity_instrument:BOND`/`FUND` tags applied; `admission="RESEARCH_ONLY"`, `calendar_verified=False`, `canonical_admitted=False`).

## Next action
Fast-forward `claude/egx-quant-lab-build-xrej1s` in `C:/Users/mofah/Desktop/AQR-EGX`, run detached verification `T-131-check`, deploy `Run-Disclosures-History-Eodhd-Then-Market.ps1` to `outputs/egx_history_backfill/t127/`, and save `LOCAL_INTEGRATION.json`.

## Integration status (2026-12-02)

Bookkeeping only (Claude Code / Opus 5.5). `task/T-131` tip `484e4fc` is an ancestor of `claude/egx-quant-lab-build-xrej1s` HEAD `5b20fcc` (direct commits on the integration branch); `git rev-list --count HEAD..task/T-131` = 0. Verified by git ancestry only: no detached post-integration check was run for this note.

This supersedes the integration step in Next action. Remaining: owner-approved deployment of Run-Disclosures-History-Eodhd-Then-Market.ps1 to outputs/egx_history_backfill/t127/.
