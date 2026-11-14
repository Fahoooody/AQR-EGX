# T-079 — Browse Current Collector Histories in Staging API Without Quotes or Superseded Series

Status: REVIEW
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 23:18 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-079   Branch: task/T-079   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (100% offline SQLite staging fixtures)
Frontend checks: deferred to separate frontend follow-up `T-083`

## Goal
Update `StagingService` (`src/egxlab/api/staging_view.py`) so `/api/v1/staging/summary`, `/api/v1/staging/series`, and `/api/v1/staging/series/{series_id}` expose current collector histories (`EGX_PUBLIC_BETA`, `YAHOO_CHART`, `collector_egx`, `collector_yahoo`) alongside `YAHOO_CHART_VIA_EXPANSION`, while excluding superseded derivations (`is_current`), excluding single-bar quote series (`EGX_PUBLIC_BETA_QUOTE`), scoping issues via `issue_applies`, and preserving research-only close-only warnings and `contracts.py` untouched.

## Scope
Editable:
- `docs/tasks/T-079-staging-collector-histories.md`
- `src/egxlab/api/staging_view.py`
- `tests/unit/test_staging_names_and_uses.py`
Read only: everything else (zero overlap with `src/egxlab/api/contracts.py` or `T-071` files).
Out of scope: modifying Pydantic schemas or frontend UI components (tracked in `T-083`).

## Acceptance
- [x] `StagingService.summary()`, `series_list()`, and `series()` expose current collector histories while excluding superseded derivations (`is_current`) and single-bar quotes (`SRC_QUOTE` returns 404) — proved by `f5e27c`.
- [x] `issue_applies(i, series_id)` isolates series-scoped vs ISIN-wide issues, and `derivation["source"]` identifies non-expansion collector sources without altering `contracts.py` — proved by `f5e27c`.
- [x] Staging + collection adapter suite (`80 passed, 1 deselected in 25.13s`, `0 changed paths`, `external_protected_changed_warning: []`) passes on clean commit `022e0b5d`; independent read-only Pro review (`outputs/tasks/T-079/REVIEW_022e0b5.md`) approved.

## Owner decisions
- 2026-11-13 "Browse current collector histories through API and UI: Expansion-only filters currently omit collector_egx/collector_yahoo series from the general staging list." — Completion Checklist Section 2.
- ID verification 2026-11-13: `T-079` verified free before claiming.

## Bookkeeping-only paths
This file (`docs/tasks/T-079-staging-collector-histories.md`) and `outputs/tasks/T-079/REVIEW_022e0b5.md`. Any future change to code or tests invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-13T21:28:24Z | PASS (80 passed, 1 deselected in 25.13s) | `022e0b5dfc205be52fe80ff1370b7c1460268698` (clean, 0 changed paths) | `python -m pytest tests/unit/test_staging_names_and_uses.py tests/unit/test_staging_core.py tests/unit/test_collection_adapter.py -v` | `outputs/tasks/T-079/runs/20261113T212824052Z_f5e27c_022e0b5d/stamp.json` |
| 2026-11-13T21:21:52Z | PASS (27 passed in 10.51s) | `ac91a2b8` + pre-commit dirty `efe3be` | `python -m pytest tests/unit/test_staging_names_and_uses.py -v` | `outputs/tasks/T-079/runs/20261113T212152860Z_efe3be_ac91a2b8/stamp.json` |
| 2026-11-13T21:18:27Z | FAIL (exit 1 — reproduction before fix) | `ac91a2b8` + dirty `77f437` | `python -m pytest tests/unit/test_staging_names_and_uses.py -v` | `outputs/tasks/T-079/runs/20261113T211827850Z_77f437_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `022e0b5dfc205be52fe80ff1370b7c1460268698` | Read-only `research` subagent (`Model: pro`, conv `a2c25ac4`) | 0 blocking; 3 non-blocking/informational notes | **APPROVED** (`outputs/tasks/T-079/REVIEW_022e0b5.md`) |

## Next action
Await owner approval to integrate `task/T-079` (`022e0b5d` code, bookkeeping on top) into `claude/egx-quant-lab-build-xrej1s`.
