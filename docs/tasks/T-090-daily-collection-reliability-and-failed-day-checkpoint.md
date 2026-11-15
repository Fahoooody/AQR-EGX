# T-090 — Daily Collection Reliability & Failed-Day Checkpoint

Status: DONE (merged locally onto `claude/egx-quant-lab-build-xrej1s`, not pushed)
Writer: Antigravity / Gemini 4 Argon + Gemini 4 Hydrogen, 2026-11-15 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-090`   Branch: `task/T-090`   Base: `b234743` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home fixtures + read-only inspection of `outputs/egx_collection_v1` (never mutated; zero writes to scheduler, `\EGX-Research-Collector-v1`, or live `data/`)
Frontend checks: not required (backend collector-trace, status API, and isolated backup checkpoint helpers only; `CollectorRun` API contract stays backwards-compatible)

## Goal
Close the Daily Collection Reliability checklist items cleanly within autonomous workspace bounds:
1. **Audit & trace recent scheduled collector runs** (`20261106T173003181Z` through `20261114T173003957Z` under `outputs/egx_collection_v1/data/runs`, inspected read-only):
   - `20261106T173003181Z`, `20261107T173005351Z`, `20261109T173003582Z`, `20261110T173004455Z`, `20261113T173003718Z` all finished `DEGRADED_MARKET_OUTPUT` (exit `3`, `public-document-sample` exited `1` optional, `market-pipeline` exited `0` with inner `PARTIAL` `published=true`).
   - `20261114T173003957Z` finished `CRITICAL` (exit `1`): `egx-market-observation` exited `1` with `{"error": "ValueError: Circular reference detected", "admission": "RESEARCH_ONLY"}` in stderr, `public-document-sample` exited `1`, while `market-pipeline` exited `0` and published `market_snapshot_20261114T173454Z.json` (with `mubasher-collect` exit `2` and `mubasher_capture_note: "newest capture on disk, 96 h old; this run did not export a new one"`).
2. **Preserve full run -> snapshot -> status trace visibility in `src/egxlab/api/status.py`**:
   - When `outcome.state == "CRITICAL"` with partial step failure (`status == "PARTIAL"`) and a non-`OK` `market_pipeline` verdict (e.g. `PARTIAL published=true`), append the `market_pipeline` publication sentence to `CollectorRun.status_text` while preserving existing `OK` pipeline wording tested in `tests/unit/test_collector_runs_outcome.py`.
   - Expose `trace_collector_runs(collector_root, *, market_home=None, limit=6)` and populate `latest_collector_run_trace` / `recent_collector_run_traces` inside `source_outage_and_staleness_summary(...)` (failed step stderr tails, `market-pipeline` stdout snapshot path, `snapshot_exists`, Mubasher capture note, and substeps), staying strictly read-only.
3. **Add isolated failed-day checkpoint / backup support (`src/egxlab/ops/backup.py`, `src/egxlab/pipeline.py`)**:
   - Add `backup.create_failed_day_checkpoint(...)` to capture and verify an isolated SQLite + home snapshot under an explicit `dest_root` plus sibling `.failure.json` context (never touching `dest_root` manifest invariants or live directories).
   - Add optional `failed_day_backup_dir: Path | None = None` to `pipeline.run_daily(...)` so unexpected pipeline exceptions trigger a best-effort failed-day checkpoint without ever masking the original exception, recording its result on `exc.egx_run_state["failed_day_backup"]`.

## Scope
Editable:
- `docs/tasks/T-090-daily-collection-reliability-and-failed-day-checkpoint.md` (this file)
- `src/egxlab/api/status.py`
- `src/egxlab/ops/backup.py`
- `src/egxlab/pipeline.py`
- `tests/unit/test_daily_collection_reliability_and_checkpoint.py`

Read-only / Untouched:
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1` (external collector checkout, read-only)
- `C:\EGX-Research-Collector-v1` (live scheduler host, untouched)
- `C:\Users\mofah\Desktop\AQR-EGX\data`, `newsdoc/*`, `T-037` (`N-01`)

## Acceptance
- [x] `collector_runs` preserves all existing `test_collector_runs_outcome.py` and `test_collector_outcome_contract.py` expectations AND includes `market_pipeline` publication status when `CRITICAL` coincides with non-`OK` `market_pipeline`.
- [x] `trace_collector_runs` & `source_outage_and_staleness_summary` surface `latest_collector_run_trace` and `recent_collector_run_traces` linking `run.json` -> step `stderr` tail -> `market-pipeline` `snapshot_file` & `snapshot_exists` -> substeps.
- [x] `backup.create_failed_day_checkpoint` and `pipeline.run_daily(..., failed_day_backup_dir=...)` capture verified isolated backups on failure without masking exceptions or failing when `failed_day_backup_dir` is unusable.
- [x] Clean-SHA `scripts\verify.ps1 -Task T-090` PASS + independent read-only `research` (`Model: pro`) review saved under `outputs/tasks/T-090/` (`REVIEW_19abfae.md`, verdict `APPROVE`).

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-090\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-15T08:23:04Z | PASS (88 passed) | `19abfae3` (0 changed paths) | `python -m pytest tests/unit/test_daily_collection_reliability_and_checkpoint.py tests/unit/test_collector_runs_outcome.py tests/unit/test_collector_outcome_contract.py tests/unit/test_integrated_outage_quota_stale_flows.py tests/unit/test_backup_restore_isolated.py tests/unit/test_replay_resume.py tests/unit/test_market_data_status.py tests/unit/test_market_outcome.py -q` | `20261115T082304140Z_163a73_19abfae3` |
| 2026-11-15T08:22:29Z | PASS (88 passed) | `19abfae3` (0 changed paths) | `python -m pytest tests/unit/test_daily_collection_reliability_and_checkpoint.py tests/unit/test_collector_runs_outcome.py tests/unit/test_collector_outcome_contract.py tests/unit/test_integrated_outage_quota_stale_flows.py tests/unit/test_backup_restore_isolated.py tests/unit/test_replay_resume.py tests/unit/test_market_data_status.py tests/unit/test_market_outcome.py -q` | `20261115T082229116Z_d44ccd_19abfae3` |
| 2026-11-15T08:16:52Z | FAIL (RED baseline) | `b2347437` | `python -m pytest tests/unit/test_daily_collection_reliability_and_checkpoint.py -q` | `20261115T081652301Z_7e5b31_b2347437` |
