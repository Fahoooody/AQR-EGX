# T-086 — Integrated data-source outages, quotas & stale updates flows

Status: IN PROGRESS (worktree `C:\Users\mofah\Desktop\AQR-EGX-wt\T-086`, branch `task/T-086`)
Writer: Antigravity / Gemini 4 Hydrogen Medium, 2026-11-14 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-086`   Branch: `task/T-086`   Base: `a6c33eb` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home
Frontend checks: not needed (status aggregation helper, non-mocked integration tests, no `web/` changes)

## Goal
Complete the remaining Section 9 checklist item (`Handle data-source outages, quotas and stale updates visibly` — "Test the integrated status/report flows, not only mocked adapters; do not start new collection in this checklist task"):
1. Add read-only `STATUS.source_outage_and_staleness_summary(svc, *, collector_root=None, market_home=None, staging_home=None, now=None)` in `src/egxlab/api/status.py` (exported in `__all__`) combining collector run status (`collector_runs`), market snapshot build & `data_status` (`MarketService.status` / `snapshot_data_status`), staging summary/warnings when `staging_home` is configured in real mode, DB freshness (`STATUS.freshness`), and latest daily report coverage flags / `stage_errors` / `valuation_unavailable`.
2. Add end-to-end non-mocked integration tests (`tests/unit/test_integrated_outage_quota_stale_flows.py`) driving real collector files (`run.json`, capture `provenance.json` / `rows.csv` / `quality.json`), `market.build` & `write_snapshot`, `staging.collection.import_collection`, `pipeline.run_daily`, and local API endpoints (`/api/v1/market/status`, `/api/v1/system`, `/api/v1/system/freshness`, `/api/v1/staging/summary`) through:
   - primary EGX whole-market capture failure / collector outage (`exit 5`, `SNAPSHOT_ABORTED`, `failed_components`);
   - optional-source quota / bot-check / quarantine failures (HTTP `429` / `403`, `SOURCE_BOT_CHECK`, `INSTRUMENT_TYPE_MISMATCH`) preserving a legitimate `PARTIAL` snapshot (`exit 2`);
   - wall-clock stale updates (`MARKET_DATA_STALE`, `data_status.state == "STALE"`, `FreshnessRow.status == "STALE"`);
   - daily report stage failures and unpriced held security (`STAGE_FAILED:*`, `PROPOSAL_WITHHELD`, `holdings_value=None`, `status="PARTIAL"`).

## Scope
Editable:
- `docs/tasks/T-086-integrated-outage-quota-stale-flows.md` (this file)
- `src/egxlab/api/status.py`
- `tests/unit/test_integrated_outage_quota_stale_flows.py` (new)

Read-only / Untouched:
- Integration branch `claude/egx-quant-lab-build-xrej1s` (candidate will stay at `Status: REVIEW` awaiting separate merge approval)
- `newsdoc/*` / `N-01` (`T-037`), Windows Scheduled Task, shared Python install, `data/`, live collector outputs (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\`)

## Acceptance
- [ ] `STATUS.source_outage_and_staleness_summary` is read-only (no DB writes, no writer lock held, no network calls), handles missing DB/snapshot gracefully, classifies `OUTAGE` / `STALE` / `PARTIAL` / `MISSING` / `OK` without hiding failures, lists `outage_sources`, `quota_or_bot_blocked`, `stale_sources`, `report_impact`, and reports `calendar_verified` honestly (`False` while `UNVERIFIED`).
- [ ] Non-mocked end-to-end tests prove real artifact parsing (`market.build`, `write_snapshot`, `staging.collection`, `pipeline.run_daily`, and FastAPI/Starlette `/api/v1/market/status`, `/api/v1/system`, `/api/v1/system/freshness`) accurately propagate outages, quotas/bot checks, stale sessions, and report impacts.
- [ ] Clean-SHA verification passes through `scripts\verify.ps1` (`test_integrated_outage_quota_stale_flows.py`, `test_market_data_status.py`, `tests/invariants/test_pipeline_daily.py`, `test_api_app.py`, `test_default_suite_isolation.py`), followed by independent read-only `research` (`Model: pro`) review.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-086\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| — | — | Pending RED reproduction | — | — |

## Review
Pending RED reproduction, implementation, and clean-SHA PASS verification.

## Next action
Reproduce RED failure, implement `T-086`, verify on clean commit, obtain independent read-only `Model: pro` review, and leave at `Status: REVIEW` awaiting separate merge approval.
