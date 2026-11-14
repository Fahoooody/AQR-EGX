# T-074 — Engine Settings slice 7: pin code_revision and rules_in_force on DailyReport

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 21:17 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-074   Branch: task/T-074   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (isolated tmp_path fixtures only)
Frontend checks: not needed (backend pipeline / api service & run-pins contract already renders ReportPinRow fields)

## Goal
Complete the Engine Settings follow-up noted in `T-070`: record `code_revision` and `rules_in_force` inside every new `DailyReport.body` (`src/egxlab/pipeline.py`), and surface `unknown_note` on `ReportPinRow.rule_versions` in `src/egxlab/api/service.py` while keeping legacy stored reports without those fields reported as `not_pinned`.

## Scope
Editable:
- `docs/tasks/T-074-daily-report-pins.md`
- `src/egxlab/pipeline.py`
- `src/egxlab/api/service.py`
- `tests/unit/test_api_run_pins.py`
Read only: everything else.
Out of scope: modifying `numeric_view` hashes for existing reports, adding new frontend routes, or changing trial pin payloads.

## Acceptance
- [x] New `DailyReport` records created by `pipeline.run_daily` record `code_revision` and `rules_in_force` in `body` (evaluated via `DEF.rules_in_force` for `(rb, as_of, context, cost_profile=settings.cost_profile, store=store)`), and `GET /api/v1/engine-settings/run-pins` surfaces both with `state == "pinned"` (and `unknown_note` when any rule is `UNKNOWN`) — proved by `scripts\verify.ps1 -Task T-074`.
- [x] Legacy stored `DailyReport` records lacking `code_revision` / `rules_in_force` continue to display `state == "not_pinned"` cleanly without crashing or backfilling — proved by `scripts\verify.ps1 -Task T-074`.
- [x] `test_api_run_pins.py`, `test_api_app.py`, `test_pipeline_daily.py`, and `-m invariant` pass under `scripts\verify.ps1 -Task T-074`.
- [x] Independent read-only review obtained and recorded under `outputs/tasks/T-074/`.

## Owner decisions
- 2026-11-13 Directed by Orchestrator Argon (Wave 1C): finish `T-070` follow-up so daily reports pin `rules_in_force` and `code_revision` directly.

## Bookkeeping-only paths
This file (`docs/tasks/T-074-daily-report-pins.md`) and `outputs/tasks/T-074/REVIEW_*.md` once added.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:06:57Z | PASS (combined `T-073` + `T-074` PARTIAL->COMPLETE reissue + `run-pins` probe) | `f40adf73` (`T-074-check`, `-ExpectBranch DETACHED`, merged `T-073` + `T-074`) | `python .../scratch/probe_t073_t074.py` | `outputs/tasks/T-074/runs/20261114T010650705Z_a88bfc_f40adf73/stamp.json` |
| 2026-11-14T01:06:30Z | PASS (73 passed — detached combined acceptance) | `f40adf73` (`T-074-check`, `-ExpectBranch DETACHED`, merged `T-073` + `T-074`) | `python -m pytest tests/invariants/test_partial_report_reissue.py tests/unit/test_api_run_pins.py tests/invariants/test_d1_missing_held_price.py tests/invariants/test_d1_failure_state_residuals.py tests/invariants/test_pipeline_daily.py tests/unit/test_api_app.py -v` | `outputs/tasks/T-074/runs/20261114T010520233Z_3be6e4_f40adf73/stamp.json` |
| 2026-11-13T19:44:12Z | PASS (567 passed, 3 skipped, 0 failed) | `6e2cc76f` (clean) | `python -m pytest -m invariant -q -p no:cacheprovider` | `outputs/tasks/T-074/runs/20261113T193014920Z_74212c_6e2cc76f/stamp.json` |
| 2026-11-13T19:29:28Z | PASS (43 passed) | `6e2cc76f` (clean) | `python -m pytest tests/unit/test_api_run_pins.py tests/unit/test_api_app.py tests/invariants/test_pipeline_daily.py -v` | `outputs/tasks/T-074/runs/20261113T192855345Z_020bf7_6e2cc76f/stamp.json` |
| 2026-11-13T19:27:38Z | PASS (43 passed) | `ac91a2b8` + dirty | `python -m pytest tests/unit/test_api_run_pins.py tests/unit/test_api_app.py tests/invariants/test_pipeline_daily.py -v` | `outputs/tasks/T-074/runs/20261113T192702951Z_268352_ac91a2b8/stamp.json` |
| 2026-11-13T19:22:55Z | FAIL (2 failed, 7 passed — reproduction) | `ac91a2b8` + dirty | `python -m pytest tests/unit/test_api_run_pins.py -v` | `outputs/tasks/T-074/runs/20261113T192239325Z_d32f6f_ac91a2b8/stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-13 | Adding `DEF.rules_in_force` to demo `DailyReport` revealed `PRICE_LIMIT=UNKNOWN` in the demo rulebook (`1 rule(s) recorded as UNKNOWN when the run started`), accurately surfaced via `unknown_note`; legacy `DailyReport` records lacking `rules_in_force`/`code_revision` still show `not_pinned`. | Antigravity / Gemini 4 Hydrogen Medium | `outputs/tasks/T-074/runs/20261113T192702951Z_268352_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `6e2cc76fd8b071c83414639b9c550eecfa863aff` | Antigravity research subagent / Gemini Pro (read-only, conv `65a19cf3`) | None (0 blocking, 2 non-blocking observations confirming safe subprocess handling and exhaustive fixture coverage) | APPROVED — `outputs/tasks/T-074/REVIEW_6e2cc76.md` |

## Log (newest first)
- 2026-11-14 03:07 Cairo Antigravity / Gemini 4 Hydrogen Medium: locally integrated `task/T-074` (`f40adf73`) after `task/T-073` (`48d6f4bd`); combined detached acceptance PASS (`3be6e4`, `a88bfc`); status DONE. Not pushed.
- 2026-11-13 22:01 Antigravity / Gemini 4 Hydrogen Medium: recorded clean-SHA focused PASS (`020bf7`), clean-SHA `-m invariant` PASS (`74212c`, 567 passed / 3 skipped / 0 failed), and independent read-only Pro review (`APPROVED`); moved task status to `REVIEW` awaiting owner integration approval.
- 2026-11-13 21:28 Antigravity / Gemini 4 Hydrogen Medium: implemented `_git_rev()` + `DEF.rules_in_force` pinning in `pipeline.py` and `unknown_note` surfacing in `service.py`; focused suite passed (43 passed, `268352`); committing clean code+tests for clean-SHA verification and `-m invariant`.
- 2026-11-13 21:23 Antigravity / Gemini 4 Hydrogen Medium: updated `tests/unit/test_api_run_pins.py` and recorded reproduction FAIL stamp `d32f6f` (2 failed, 7 passed).
- 2026-11-13 21:17 Antigravity / Gemini 4 Hydrogen Medium: created worktree task/T-074 at ac91a2b and initialized task record T-074.

## Next action
Owner: decide later whether to push or remove the `T-074` / `T-074-check` worktrees (kept intact under worktree policy).
