# T-082 — Financial Numeric Source-Verification & Second-Check Gate

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 23:20 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-082   Branch: task/T-082   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (100% offline synthetic extraction & benchmark fixtures)
Frontend checks: not needed (backend extraction verification gate only)

## Goal
Implement the material financial-figure verification gate (`src/egxlab/extract/numeric_gate.py`) requiring original-source anchor metadata (`issuer_id`, `metric_name`, period, `reporting_basis`, `currency`, `unit_multiplier`, `sign`, page/table/row/col/raw_cell_text, dual aware evidence clocks `release_ts`/`observed_ts`), requiring an independent second check (`SecondCheckRecord`) for `OCR_PROPOSAL`/`MODEL_PROPOSAL`/`MANUAL_ENTRY` before confirmation, rejecting dash-as-zero coercion, sign/scale/scope/clock errors, quarantining conflicting same-revision proposals, and serving versioned point-in-time `export_confirmed_engine_inputs`.

## Scope
Editable:
- `docs/tasks/T-082-numeric-source-verification-gate.md`
- `src/egxlab/extract/numeric_gate.py`
- `tests/unit/test_numeric_gate.py`
Read only: everything else (zero overlap with `T-037` `src/egxlab/newsdoc/*` owned by Qoder Desktop).
Out of scope: modifying `newsdoc/` or confirmed financial databases.

## Acceptance
- [x] Unchecked OCR/model/manual proposals stay `CANDIDATE` (`SECOND_CHECK_REQUIRED`) and are excluded from confirmed engine inputs — proved by `c284d2`.
- [x] Dash-to-zero coercion (`"—"`), parenthesized sign inversion, `UNKNOWN` scope, wrong multiplier scale, conflicting same-revision values, and `observed_ts < release_ts` are deterministically rejected/quarantined — proved by `c284d2`.
- [x] Versioned restatements increment `revision_number`, link `supersedes_fact_id`, preserve causal `observed_ts`, and keep historical `export_confirmed_engine_inputs(cutoff_ts=...)` invariant — proved by `c284d2`.
- [x] Extraction gate + docs suite (`17 passed in 7.22s`, `0 changed paths`, `external_protected_changed_warning: []`) passes on clean commit `7eaa0717`; independent read-only Pro review (`outputs/tasks/T-082/REVIEW_7eaa071.md`) approved.

## Owner decisions
- 2026-11-13 Mission Priority 3 & Checklist financial evidence gate ("Material financial values require original-source verification ... plus the required second check, before they reach confirmed UI fields, exports or engine inputs").
- Zero overlap maintained with `N-01` / `T-037` (`Qoder Desktop`).

## Bookkeeping-only paths
This file (`docs/tasks/T-082-numeric-source-verification-gate.md`) and `outputs/tasks/T-082/REVIEW_7eaa071.md`. Any future change to code or tests invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:11:06Z | PASS (58 passed — detached Batch 4 acceptance) | `f0598a4c` (`T-082-check`, `-ExpectBranch DETACHED`, merged `T-075` @ `65407a1a`, `T-080` @ `0259be92`, `T-081` @ `437a6ffc`, `T-082` @ `f0598a4c`) | `python -m pytest tests/unit/test_extract_structured.py tests/unit/test_numeric_gate.py tests/unit/test_extract_docs.py tests/unit/test_dtale_inspect.py tests/unit/test_pit_replay.py tests/invariants/test_chronological_validation.py tests/unit/test_default_suite_isolation.py -v` | `outputs/tasks/T-082/runs/20261114T011043861Z_91feb1_f0598a4c/stamp.json` |
| 2026-11-13T21:27:03Z | PASS (17 passed in 7.22s) | `7eaa071781e4b9714563f3500892b48016bde7f0` (clean, 0 changed paths) | `python -m pytest tests/unit/test_numeric_gate.py tests/unit/test_extract_docs.py -v` | `outputs/tasks/T-082/runs/20261113T212703736Z_c284d2_7eaa0717/stamp.json` |
| 2026-11-13T21:25:08Z | PASS (8 passed in 0.85s) | `ac91a2b8` + pre-commit dirty `14ef16` | `python -m pytest tests/unit/test_numeric_gate.py -v` | `outputs/tasks/T-082/runs/20261113T212508520Z_14ef16_ac91a2b8/stamp.json` |
| 2026-11-13T21:20:58Z | FAIL (exit 2 — reproduction before fix) | `ac91a2b8` + dirty `04bc39` | `python -m pytest tests/unit/test_numeric_gate.py -v` | `outputs/tasks/T-082/runs/20261113T212058480Z_04bc39_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `7eaa071781e4b9714563f3500892b48016bde7f0` | Read-only `research` subagent (`Model: pro`, conv `856aa1d0`) | 0 blocking; 3 non-blocking/informational notes | **APPROVED** (`outputs/tasks/T-082/REVIEW_7eaa071.md`) |

## Next action
Done and locally integrated into `claude/egx-quant-lab-build-xrej1s` (`f0598a4c`, detached Batch 4 PASS `91feb1` at `f0598a4c`). Not pushed; keep worktrees until owner removes them.
