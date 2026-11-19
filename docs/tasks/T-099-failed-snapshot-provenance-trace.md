# T-099 — Surface failed snapshot provenance in collector run traces

Status: **DONE (review-ready, not integrated, not pushed)**
Writer: Antigravity / Orchestrator (Neon), 2026-11-19 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-099`   Branch: `task/T-099`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)
Resources: read-only inspection of live collector run logs under `outputs/egx_collection_v1` (never modified) + synthetic `test-home` fixtures in unit tests (`test_default_suite_isolation.py` clean).
Frontend checks: not needed (backend status diagnostics only; zero `web/` changes).

## Why

Inspecting post-install live runs of `outputs/egx_collection_v1` for `T-093` showed that when the installed patched `collect.py` (`5A2D8611...`) hits a snapshot fetch error (observed in run `20261118T173002994Z`, capture `20261118T173004766351Z_807`), it no longer crashes with `ValueError: Circular reference detected` and writes `provenance.json` cleanly with `"kind": "snapshot"` and `"error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>"`. However, `src/egxlab/api/status.py::trace_collector_runs` currently scans only `interruption.json` and therefore leaves `failed_snapshot_captures` unattached on runs whose `egx-market-observation` step exited `0` (empty/aborted snapshot tolerance) or whose capture failed via `provenance.json["error"]`.

## Scope and authority

- Editable: `src/egxlab/api/status.py`, `tests/unit/test_daily_collection_reliability_and_checkpoint.py`, `docs/tasks/T-099-failed-snapshot-provenance-trace.md`.
- Prohibited: modifying `outputs/egx_collection_v1`, Windows Task Scheduler, `AQR-EGX` main checkout, other workers' worktrees (`T-037`, `T-094`, `T-095`, `T-096`, `T-097`, `T-098`), or pushing.

## Acceptance

1. `trace_collector_runs` preserves existing `interrupted_captures` semantics for `interruption.json` captures AND exposes `failed_snapshot_captures` plus an explicit reason/note when a capture directory contains a `provenance.json` with `kind == "snapshot"` and a non-empty `"error"`.
2. Production-eligibility / component failure reasons clearly flag snapshot capture errors even if `egx-market-observation` exited `0` after tolerating a failed snapshot capture.
3. FAIL-first -> clean-SHA PASS `scripts\verify.ps1 -Task T-099` stamp covering `test_daily_collection_reliability_and_checkpoint.py`, `test_collector_runs_outcome.py`, `test_integrated_outage_quota_stale_flows.py`, and `test_default_suite_isolation.py`.
4. Independent read-only review (`APPROVE`) recorded under `## Review`.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-19T17:36:55Z | PASS | `HEAD 0f94eed9` (clean, `0` changed paths, `external_protected_changed_warning: []`) | `python -m pytest tests/unit/test_daily_collection_reliability_and_checkpoint.py tests/unit/test_collector_runs_outcome.py tests/unit/test_integrated_outage_quota_stale_flows.py tests/unit/test_default_suite_isolation.py` | `outputs/tasks/T-099/runs/20261119T173655396Z_52cb8a_0f94eed9/stamp.json` (59 passed) |
| 2026-11-19T17:29:41Z | PASS | `HEAD 6ea1b607` + dirty (`src/egxlab/api/status.py`, `tests/unit/test_daily_collection_reliability_and_checkpoint.py`) | `python -m pytest tests/unit/test_daily_collection_reliability_and_checkpoint.py tests/unit/test_collector_runs_outcome.py tests/unit/test_integrated_outage_quota_stale_flows.py tests/unit/test_default_suite_isolation.py` | `outputs/tasks/T-099/runs/20261119T172941202Z_724c78_6ea1b607/stamp.json` (59 passed; concurrent 19:30 Cairo scheduled run touched `outputs/egx_collection_v1`) |
| 2026-11-19T17:24:21Z | FAIL | `HEAD 6ea1b607` + dirty (FAIL-first TDD) | `python -m pytest tests/unit/test_daily_collection_reliability_and_checkpoint.py` | `outputs/tasks/T-099/runs/20261119T172421676Z_9654c8_6ea1b607/stamp.json` |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
| `0f94eed9` | `rev-t099` (`claude-sonnet-5-5-medium`, `outputs/tasks/T-099/REVIEW_0f94eed.md`) | Verified backward-compatible `interrupted_captures`, `failed_snapshot_captures` / `snapshot_capture_error_note` filtering, unreadable fallback schema, FAIL/clean-SHA PASS stamps (`0 changed paths`). Non-blocking notes only. | **APPROVE** |

## Log (newest first)

- 2026-11-19 19:45 Cairo Antigravity / Orchestrator (Neon): Independent review `rev-t099` @ `0f94eed9` returned **APPROVE** (`REVIEW_0f94eed.md`); marked `T-099` **DONE (review-ready, not integrated, not pushed)** (note live 2026-11-18 `_807` and 2026-11-19 `_831` snapshot failures both match this exact `provenance.json` + exit-0 trace pattern).
- 2026-11-19 19:37 Cairo Antigravity / Orchestrator (Neon): Clean-SHA verification PASS at `0f94eed9` (`59 passed`, 0 changed paths, `external_protected_changed_warning: []`).
- 2026-11-19 19:30 Cairo Antigravity / Orchestrator (Neon): Implemented `_load_capture_failures`, `_load_failed_snapshot_captures`, `failed_snapshot_captures`, and `snapshot_capture_error_note` in `src/egxlab/api/status.py`; pre-commit pytest PASS (`59 passed`; clean-SHA check follows after 19:30 Cairo scheduled collector finishes).
- 2026-11-19 19:21 Cairo Antigravity / Orchestrator (Neon): Claimed unused `T-099` (`T-096` ours, `T-097`/`T-098` claimed concurrently by Argon), created worktree `AQR-EGX-wt\T-099` at `6ea1b60`.
