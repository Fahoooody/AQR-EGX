# T-080 — D-Tale Copied-Export Inspection Wrapper & Anomaly Gate

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 23:18 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-080   Branch: task/T-080   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (100% offline scratch export copies; optional `dtale` import)
Frontend checks: not needed (backend ops/inspection wrapper only)

## Goal
Implement an isolated local analyst inspection wrapper (`src/egxlab/ops/dtale_inspect.py`) for copies of collector exports that snapshots authoritative SHA-256 manifests before and after copying, enforces isolated scratch boundaries and loopback-only binding (`127.0.0.1`/`localhost`), detects missing/non-positive closes, duplicate `(symbol, session)` keys, stale dates, inverted OHLC bounds, negative volume, unparseable dates, and oversized daily moves (`>|50%|`), and gracefully degrades when optional `dtale` is absent.

## Scope
Editable:
- `docs/tasks/T-080-dtale-copied-export-helper.md`
- `src/egxlab/ops/dtale_inspect.py`
- `tests/unit/test_dtale_inspect.py`
Read only: everything else (`C:\Users\mofah\Desktop\AQR-EGX\data` and `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1` untouched).
Out of scope: installing `dtale` into the shared Python environment or modifying production collector exports.

## Acceptance
- [x] `stage_collector_export_copy` blocks copying into `source_root` (`DtaleSecurityError`) and copies allowed export suffixes into `scratch / "copied_export"` while keeping `snapshot_export_tree` SHA-256 manifest digests identical before and after — proved by `868ea3`.
- [x] `inspect_copied_collector_export` detects missing closes/keys, duplicate `(symbol, session)` rows, stale series against `as_of_date`, OHLC inversion, negative volume, unparseable session dates, and `>|50%|` jumps — proved by `868ea3`.
- [x] `launch_dtale_on_copy` rejects non-loopback hosts and path traversal escaping `copy_root`, and returns `DtaleSessionInfo(available=False, ...)` cleanly when optional `dtale` is not installed — proved by `868ea3`.
- [x] Focused + isolation suite (`24 passed in 11.80s`, `0 changed paths`, `external_protected_changed_warning: []`) passes on clean commit `dea8c5a2`; independent read-only Pro review (`outputs/tasks/T-080/REVIEW_dea8c5a.md`) approved.

## Owner decisions
- 2026-11-13 "Add D-Tale as a local analyst tool for copies of collector exports." — Completion Checklist Section 8 / Mission priorities.
- Shared environment install of `dtale` remains gated behind owner approval; wrapper works cleanly offline without it.

## Bookkeeping-only paths
This file (`docs/tasks/T-080-dtale-copied-export-helper.md`) and `outputs/tasks/T-080/REVIEW_dea8c5a.md`. Any future change to code or tests invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:11:06Z | PASS (58 passed — detached Batch 4 acceptance) | `f0598a4c` (`T-082-check`, `-ExpectBranch DETACHED`, merged `T-075` @ `65407a1a`, `T-080` @ `0259be92`, `T-081` @ `437a6ffc`, `T-082` @ `f0598a4c`) | `python -m pytest tests/unit/test_extract_structured.py tests/unit/test_numeric_gate.py tests/unit/test_extract_docs.py tests/unit/test_dtale_inspect.py tests/unit/test_pit_replay.py tests/invariants/test_chronological_validation.py tests/unit/test_default_suite_isolation.py -v` | `outputs/tasks/T-082/runs/20261114T011043861Z_91feb1_f0598a4c/stamp.json` |
| 2026-11-13T21:25:48Z | PASS (24 passed in 11.80s) | `dea8c5a218a803d767dd318a8f09785de047b4b1` (clean, 0 changed paths) | `python -m pytest tests/unit/test_dtale_inspect.py tests/unit/test_default_suite_isolation.py -v` | `outputs/tasks/T-080/runs/20261113T212548379Z_868ea3_dea8c5a2/stamp.json` |
| 2026-11-13T21:23:48Z | PASS (2 passed in 1.94s) | `ac91a2b8` + pre-commit dirty `f0d680` | `python -m pytest tests/unit/test_dtale_inspect.py -v` | `outputs/tasks/T-080/runs/20261113T212348402Z_f0d680_ac91a2b8/stamp.json` |
| 2026-11-13T21:19:23Z | FAIL (exit 2 — reproduction before fix) | `ac91a2b8` + dirty `f56f03` | `python -m pytest tests/unit/test_dtale_inspect.py -v` | `outputs/tasks/T-080/runs/20261113T211923497Z_f56f03_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `dea8c5a218a803d767dd318a8f09785de047b4b1` | Read-only `research` subagent (`Model: pro`, conv `4f5f7437`) | 0 blocking; 3 non-blocking/informational notes | **APPROVED** (`outputs/tasks/T-080/REVIEW_dea8c5a.md`) |

## Next action
Done and locally integrated into `claude/egx-quant-lab-build-xrej1s` (`0259be92`, detached Batch 4 PASS `91feb1` at `f0598a4c`). Not pushed; keep worktrees until owner removes them.
