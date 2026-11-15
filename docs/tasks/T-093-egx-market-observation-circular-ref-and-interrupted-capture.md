# T-093 — `egx-market-observation` Circular Reference Crash & Interrupted Whole-Market Capture Visibility

Status: DONE (reviewed & verified on `64c9762c`, ready for local integration onto `claude/egx-quant-lab-build-xrej1s`)
Writer: Antigravity / Gemini 4 Argon + Gemini 4 Hydrogen, 2026-11-15 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-093`   Branch: `task/T-093`   Base: `fdd6938` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home fixtures + read-only verification against `outputs/egx_collection_v1/data` (`--live-data`) (never mutated; zero writes to scheduler, `\EGX-Research-Collector-v1`, `outputs/egx_collection_v1`, or live `data/`)
External candidate artifact: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-093\candidate\collect.py` (non-destructive candidate copy; not installed into protected `outputs/egx_collection_v1`)
Frontend checks: not required (backend staging reader, collector run trace, and regression tests only; no frontend files touched)

## Root Cause Analysis (Verified Against Saved Artifacts from Scheduled Run `20261114T173003957Z`)

1. **Exact failure sequence in `20261114T173003957Z` (`2026-11-14T17:30:03.957Z`)**:
   - Step 1 (`egx-market-observation` in `outputs/egx_collection_v1/Run-Collection.ps1` line 97) invoked `collect.py --root ...\data collect --source egx --snapshot --snapshot-phase evening --limit 1`.
   - `Collector.collect()` (`collect.py` line 682) claimed task `id=4323` (`source='egx'`, `kind='snapshot'`, `key='current-market:evening'`, `day_key='2026-11-14'`) and attempt `id=735` (`captures/20261114T173006392499Z_735`) at `2026-11-14T17:30:06.392499+00:00`.
   - `Collector.snapshot()` (`collect.py` line 554) called `self.fetch(...)` for Page 1 (`https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50&SortBy=name&SortDescending=false`). That call (`provider_calls.id=847`) failed with `URLError: <urlopen error [Errno 11001] getaddrinfo failed>` and raised `FetchFailure(exc.metadata)`.
   - In `Collector.snapshot()` (`collect.py` lines 555–558):
     ```python
     except FetchFailure as exc:
         requests.append(exc.metadata)
         exc.metadata["requests"] = requests
         raise
     ```
     Appending `exc.metadata` to `requests` and storing `requests` back inside `exc.metadata["requests"]` created a self-referential cycle (`exc.metadata["requests"][-1] is exc.metadata`).
   - `Collector.run_task()` (`collect.py` lines 645–653) updated `provenance` with `exc.metadata` and called `self.finish(...)`, where `self.json_file(capture / "provenance.json", provenance)` -> `dumps(provenance)` raised `ValueError: Circular reference detected` before `provenance.json` was written and before SQLite `attempts`/`tasks` were updated.
   - `egx-market-observation` exited `1` with `{"error": "ValueError: Circular reference detected", "admission": "RESEARCH_ONLY"}` in stderr and empty stdout.
   - At `2026-11-14T17:30:19.429357+00:00`, `egx-history-refresh` opened `Collector.writer()`, running `recover_interrupted()` (`collect.py` lines 334–350), which wrote `captures/20261114T173006392499Z_735/interruption.json` (preserving `provider_calls` `id=847` and its `URLError: <urlopen error [Errno 11001] getaddrinfo failed>`) and marked task `4323` `failed` (`Previous collector interrupted`).
2. **Did a later commit fix the cause?**
   - No. Neither `AQR-EGX` (`fdd6938`) nor external `outputs/egx_collection_v1/collect.py` fixed it. `T-090` (`19abfae3` / `1f985ccc`) only surfaced the `CRITICAL` run status and stderr tail in `src/egxlab/api/status.py`.
3. **Owned application defect (`AQR-EGX`)**:
   - Because `20261114T173006392499Z_735` wrote `interruption.json` instead of `provenance.json`, `src/egxlab/staging/market_watch.py::_capture_dirs` ignored it completely. As a result, `market_snapshot_20261114T173454Z.json` falsely reported `egx_whole_market.state == "OK"` against `2026-11-13` (`20261113T173006355472Z_711`), hiding the failed `2026-11-14` whole-market attempt.
   - `src/egxlab/api/status.py::trace_collector_runs` also did not cross-reference `captures/*/interruption.json` on failed runs to link `ValueError: Circular reference detected` back to `20261114T173006392499Z_735` and `URLError: <urlopen error [Errno 11001] getaddrinfo failed>`.

## Goal
1. Stage and verify an offline non-destructive external collector candidate fix at `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-093\candidate\collect.py` (never touching `outputs/egx_collection_v1`).
2. Teach `src/egxlab/staging/market_watch.py` (`_capture_dirs`, `_normalize_interruption_provenance`, `read_snapshot_pages`, `whole_market_observations`) to recognise interrupted whole-market `snapshot` captures via `interruption.json` when `provenance.json` is absent, reporting `collector_status="FAILED"`, `source="interrupted_capture"`, combined interruption + request error, and recovering any retained raw pages without misclassifying non-snapshot interruptions.
3. Teach `src/egxlab/api/status.py::trace_collector_runs` to attach matching `interrupted_captures` (including `capture`, `attempt_id`, `task_id`, `error`, and `request_errors`) from `captures/*/interruption.json`.
4. Update `tests/unit/test_market_build.py` `--live-data` expectation so a newer live `FAILED` whole-market capture asserts its own `latest_attempt["error"]` in `errors[0]["text"]` rather than hardcoding an earlier October error message.

## Scope
Editable:
- `docs/tasks/T-093-egx-market-observation-circular-ref-and-interrupted-capture.md` (this file)
- `src/egxlab/staging/market_watch.py`
- `src/egxlab/api/status.py`
- `tests/unit/test_market_watch.py`
- `tests/unit/test_market_build.py`
- `tests/unit/test_daily_collection_reliability_and_checkpoint.py`

Read-only / Untouched:
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1` (external collector checkout, read-only; installation requires owner approval)
- `\EGX-Research-Collector-v1` (live scheduler, untouched)
- `C:\Users\mofah\Desktop\AQR-EGX\data`, `newsdoc/*`, `T-037` (`N-01`)

## Acceptance
- [x] `MW.whole_market_observations` reads whole-market `interruption.json` captures when `provenance.json` is absent, reports `collector_status="FAILED"`, `source="interrupted_capture"`, preserves combined interruption + provider-call errors, recovers any retained raw pages, and ignores non-snapshot interruptions.
- [x] `market.build.build` marks `egx_whole_market.state == "FAILED"` with `SNAPSHOT_ABORTED` when the newest whole-market attempt is an `interrupted_capture` while continuing to serve the latest prior universe with rows.
- [x] `status.trace_collector_runs` attaches matching `interrupted_captures` (including `capture`, `attempt_id`, `task_id`, `error`, `request_errors`) to run traces.
- [x] Offline regression proves the exact `requests.append(exc.metadata); exc.metadata["requests"] = requests` cycle raises `ValueError: Circular reference detected`, and the candidate fix (`outputs/tasks/T-093/candidate/collect.py`, SHA256 `5A2D8611A7031D3F3F698099DF2ED42123D91D598772592083ED9D549283C821`) writes `provenance.json` cleanly.
- [x] Clean-SHA `scripts\verify.ps1 -Task T-093` PASS (unit tests + `--live-data` verification against real `outputs/egx_collection_v1/data`) + independent read-only `research` (`Model: pro`) review saved under `outputs/tasks/T-093/REVIEW_64c9762.md` (`APPROVE`).

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-093\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-15T16:23:28Z | PASS (101 passed, 3 skipped) | `64c9762c` (0 changed paths) | `python -m pytest tests/unit/test_market_watch.py tests/unit/test_market_build.py --live-data -q` | `20261115T162328910Z_3b5975_64c9762c` |
| 2026-11-15T16:22:48Z | PASS (158 passed) | `64c9762c` (0 changed paths) | `python -m pytest tests/unit/test_market_watch.py tests/unit/test_market_build.py tests/unit/test_daily_collection_reliability_and_checkpoint.py tests/unit/test_collector_runs_outcome.py tests/unit/test_collector_outcome_contract.py tests/unit/test_integrated_outage_quota_stale_flows.py tests/unit/test_market_data_status.py tests/unit/test_market_outcome.py tests/unit/test_release_runbook_and_licence_inventory.py -q` | `20261115T162248959Z_2515c4_64c9762c` |
| 2026-11-15T16:21:00Z | PASS (101 passed, 3 skipped) | `fdd69381` (pre-commit working copy) | `python -m pytest tests/unit/test_market_watch.py tests/unit/test_market_build.py --live-data -q` | `20261115T162100664Z_e1617f_fdd69381` |
| 2026-11-15T16:15:52Z | FAIL (`assert 224 <= 223` on `--live-data`) | `fdd69381` (pre-commit working copy) | `python -m pytest tests/unit/test_market_watch.py tests/unit/test_market_build.py --live-data -q` | `20261115T161552980Z_fffe6b_fdd69381` |
| 2026-11-15T16:15:07Z | PASS (158 passed) | `fdd69381` (pre-commit working copy) | `python -m pytest tests/unit/test_market_watch.py tests/unit/test_market_build.py tests/unit/test_daily_collection_reliability_and_checkpoint.py tests/unit/test_collector_runs_outcome.py tests/unit/test_collector_outcome_contract.py tests/unit/test_integrated_outage_quota_stale_flows.py tests/unit/test_market_data_status.py tests/unit/test_market_outcome.py tests/unit/test_release_runbook_and_licence_inventory.py -q` | `20261115T161507208Z_17780f_fdd69381` |
| 2026-11-15T16:12:22Z | FAIL (RED baseline, 4 failed) | `fdd69381` | `python -m pytest tests/unit/test_market_watch.py tests/unit/test_market_build.py tests/unit/test_daily_collection_reliability_and_checkpoint.py -q` | `20261115T161222781Z_14f3a7_fdd69381` |
