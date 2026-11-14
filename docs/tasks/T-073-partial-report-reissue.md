# T-073 — Same-session PARTIAL report reissue and idempotency conflict resolution

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 21:02 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-073   Branch: task/T-073   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (isolated tmp_path fixtures only)
Frontend checks: not needed (backend pipeline / forecast / risk invariants only)

## Goal
Resolve the same-session `PARTIAL` report reissue `IdempotencyConflict` defects discovered in `Completion Checklist.md` Section 9 / D-1 audit follow-up:
1. When a same-session `PARTIAL` daily run exists (e.g., because a held security lacked a usable price) and inputs later change (e.g., missing close recorded before rerun, or a ledger fill/price updates portfolio value/concentration on `force_new_run=True`), re-running completes cleanly without raising `IdempotencyConflict` on `RiskAssessment`, `ForecastDistribution`, `DailyReport`, or `Recommendation`, while preserving the earlier `PARTIAL` report immutably.
2. When nothing changed on an unforced rerun of a `PARTIAL` report, return `reused=True` with no duplicate runs or reports.
3. Failed retries still keep the finalized `PARTIAL` status (`egx_run_state["outcome"] == "finalized_kept"`).

## Scope
Editable:
- `docs/tasks/T-073-partial-report-reissue.md`
- `src/egxlab/portfolio/risk.py`
- `src/egxlab/forecast/baselines.py`
- `src/egxlab/pipeline.py`
- `tests/invariants/test_partial_report_reissue.py`
Read only: everything else.
Out of scope: changing `COMPLETE` run reuse behavior, altering `numeric_view` hashes for unchanged runs, or editing other tasks' files.

## Acceptance
- [x] Same-session rerun without `force_new_run` after supplying a previously missing held price completes as `COMPLETE`, preserves the earlier `PARTIAL` `DailyReport` immutably, writes a distinct `run_id` / `report_id`, and `verify_report` passes on both reports — proved by `scripts\verify.ps1 -Task T-073`.
- [x] Same-session rerun with `force_new_run=True` after portfolio value / concentration changes (e.g., via ledger fill) succeeds without `IdempotencyConflict` on `RiskAssessment` (`portfolio_value` / `concentration_weight`), `ForecastDistribution`, or `Recommendation` — proved by `scripts\verify.ps1 -Task T-073`.
- [x] Unchanged rerun without `force_new_run` on a `PARTIAL` report is idempotent (`reused=True`, 1 run, 1 report), and a failing retry keeps `PARTIAL` and `egx_run_state["outcome"] == "finalized_kept"` — proved by `scripts\verify.ps1 -Task T-073`.
- [x] Existing `test_d1_missing_held_price.py`, `test_d1_failure_state_residuals.py`, `test_pipeline_daily.py`, and `-m invariant` suites pass under `scripts\verify.ps1 -Task T-073`.
- [x] Independent read-only review obtained and recorded under `outputs/tasks/T-073/`.

## Owner decisions
- 2026-11-13 Directed by Orchestrator Argon (Wave 1B): fix same-session `PARTIAL` report reissue conflict alongside `risk.py` and `baselines.py` content IDs.

## Bookkeeping-only paths
This file (`docs/tasks/T-073-partial-report-reissue.md`) and `outputs/tasks/T-073/REVIEW_*.md` once added.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:06:57Z | PASS (combined `T-073` + `T-074` PARTIAL->COMPLETE reissue + `run-pins` probe) | `f40adf73` (`T-074-check`, `-ExpectBranch DETACHED`, after merging `T-073` @ `48d6f4bd` + `T-074` @ `f40adf73`) | `python .../scratch/probe_t073_t074.py` | `outputs/tasks/T-074/runs/20261114T010650705Z_a88bfc_f40adf73/stamp.json` |
| 2026-11-14T01:06:30Z | PASS (73 passed — detached combined acceptance) | `f40adf73` (`T-074-check`, `-ExpectBranch DETACHED`, merged `T-073` + `T-074`) | `python -m pytest tests/invariants/test_partial_report_reissue.py tests/unit/test_api_run_pins.py tests/invariants/test_d1_missing_held_price.py tests/invariants/test_d1_failure_state_residuals.py tests/invariants/test_pipeline_daily.py tests/unit/test_api_app.py -v` | `outputs/tasks/T-074/runs/20261114T010520233Z_3be6e4_f40adf73/stamp.json` |
| 2026-11-13T19:35:45Z | PASS (38 passed) | `c2ae4376` (clean) | `python -m pytest tests/invariants/test_partial_report_reissue.py tests/invariants/test_d1_missing_held_price.py tests/invariants/test_d1_failure_state_residuals.py tests/invariants/test_pipeline_daily.py -v` | `outputs/tasks/T-073/runs/20261113T193446043Z_5614c9_c2ae4376/stamp.json` |
| 2026-11-13T19:32:26Z | PASS (570 passed, 3 skipped, 0 failed) | `ac91a2b8` + dirty | `python -m pytest -m invariant -q -p no:cacheprovider` | `outputs/tasks/T-073/runs/20261113T191828430Z_2d55a8_ac91a2b8/stamp.json` |
| 2026-11-13T19:17:43Z | PASS (38 passed) | `ac91a2b8` + dirty | `python -m pytest tests/invariants/test_partial_report_reissue.py tests/invariants/test_d1_missing_held_price.py tests/invariants/test_d1_failure_state_residuals.py tests/invariants/test_pipeline_daily.py -v` | `outputs/tasks/T-073/runs/20261113T191647261Z_4fb2d3_ac91a2b8/stamp.json` |
| 2026-11-13T19:11:05Z | FAIL (3 failed — reproduction) | `ac91a2b8` + dirty | `python -m pytest tests/invariants/test_partial_report_reissue.py -v` | `outputs/tasks/T-073/runs/20261113T191046102Z_699fd2_ac91a2b8/stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-13 21:11 Cairo | Reproduced 3/3 `PARTIAL` reissue failures: same-session rerun after pricing missing held security or forcing a new run after portfolio/valuation changes raised `IdempotencyConflict` on `RiskAssessment` (`aid` omitted `vol_ann`/`downside`/`days_to_exit`/`conc`/`events`/`data_flags`/`vetoes`/`level`/`origin`) and `ForecastDistribution` (`fid` omitted `info_cutoff`/`ap`/`qs`/`mv`/`lbl`/`sample_size`/`abstain`), while `_run_daily` and `paper_step` collided on unchanged/derived artifact keys. | Antigravity / Gemini 4 Hydrogen Medium | `tests/invariants/test_partial_report_reissue.py` |
| 2026-11-13 21:32 Cairo | Fixed `risk.py`, `baselines.py`, and `pipeline.py` (chain `reissue_of`, defer writes until materialization, return `reused=True` when unchanged, guard `paper_step` collision). Focused suite (38 passed) and full invariant partition (570 passed, 3 skipped, 0 failed) PASS with zero `external_protected_changed_warning` and zero `state_differences`. | Antigravity / Gemini 4 Hydrogen Medium | `outputs/tasks/T-073/runs/20261113T191828430Z_2d55a8_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `c2ae437698256e1e97e8533ddf0186f8de7733c7` | Antigravity research subagent / Gemini Pro (read-only, conv `2a33b9cf`) | None (0 blocking, 3 architectural notes confirming multi-hop `reissue_of` chain, exhaustive `cand_body` diffing, and `paper_step` `pp` disambiguation) | APPROVED — `outputs/tasks/T-073/REVIEW_c2ae437.md` |

## Log (newest first)
- 2026-11-14 03:07 Cairo Antigravity / Gemini 4 Hydrogen Medium: locally integrated `task/T-073` (`48d6f4bd`) alongside `task/T-074` (`f40adf73`); combined detached acceptance PASS (`3be6e4`, `a88bfc`); status DONE. Not pushed.
- 2026-11-13 21:55 Antigravity / Gemini 4 Hydrogen Medium: recorded clean-SHA focused PASS (`5614c9` on `c2ae4376`) and independent read-only Pro review (`APPROVED`); moved task status to `REVIEW` awaiting owner integration approval.
- 2026-11-13 21:33 Antigravity / Gemini 4 Hydrogen Medium: recorded focused PASS (`4fb2d3`) and full `-m invariant` PASS (`2d55a8`, 570 passed / 3 skipped); staging clean implementation commit before clean-SHA verification and read-only review.
- 2026-11-13 21:02 Antigravity / Gemini 4 Hydrogen Medium: created worktree task/T-073 at ac91a2b and initialized task record T-073.

## Next action
Owner: decide later whether to push or remove the `T-073` / `T-074-check` worktrees (kept intact under worktree policy).
