# T-039 — Repair of the ML workbench defects found by T-032 (DEFECT-1, DEFECT-2, DEFECT-3)

Status: IN_PROGRESS
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-039   Branch: task/T-039   Base: eb2f681eecef76fa7f103166dee0abb968e857b9
Resources: test-home
Frontend checks: not needed (no `web\` change; API payload gains only additive fields)

## Goal
Repair the three defects reproduced as strict xfails by T-032 in `src/egxlab/research/ml`, with the smallest complete
change, without touching purge/embargo semantics (B-3 stays an owner decision) and without touching market-data code.

## Scope
Editable: `src/egxlab/research/ml/*.py`; the strict xfail decorator lines (markers only, no assertion) in
`tests/unit/test_ml_workbench_independent.py`; the existing ML tests `tests/unit/test_ml_workbench.py`,
`test_ml_tuning.py`, `test_ml_lightgbm.py` (new regressions, version pins); this file.
Read only: `src/egxlab/marketdata/*` and every other `src` path (including `src/egxlab/api/app.py`).
Out of scope: `validate_bar` / `put_bars` (the shared non-finite fix is recorded in T-028); embargo/purge; push.

## Repairs (specification, before the change)
1. DEFECT-1: the dataset builder's invalid-value mask treats non-finite close and volume (+-inf, NaN) as `INVALID_VALUE`
   (`np.isfinite`), so no row is LABELLED, or gets a feature, from a non-finite input.
2. DEFECT-2: the calibration disclosure names every model whose probability the limitations list is shown for (random
   forest and LightGBM) and documents ECE.
3. DEFECT-3 (MEDIUM, rule 9): `holdout_looks` is overlap-aware (own looks plus the examined holdouts of other datasets whose
   holdout sessions overlap); a holdout run records warnings in its result (that it counted as a look; earlier own or
   overlapping looks); `run_detail` lists the overlapping examined holdouts. Tuning keeps its per-dataset own-look counters
   and its existing overlap scan, now shared through one helper.
4. Version tags: moved where saved records change (see Log).

## Acceptance
- [ ] Reproduced first: independent file at base = 5 xfailed — proved by: verify.ps1 -Task T-039 on the independent file.
- [ ] The five strict xfail markers removed and the five tests pass.
- [ ] Stamps PASS on a committed clean tree: `test_ml_workbench_independent.py`, `test_ml_workbench.py`,
      `test_ml_tuning.py`, `test_ml_lightgbm.py`, `tests/unit/test_api_ml.py`, `test_default_suite_isolation.py`
      (known offender `test_quant_factors_independent.py`, T-029, on the isolation test only).

## Owner decisions
Verbatim from `git show task/T-028:docs/tasks/T-028-engine-completion-scope.md` (Owner decisions):
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).
- Open, not decided here: B-3 embargo default (this task changes no purge/embargo behaviour).

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-03 writer: task file written before the change.

## Next action
Reproduce the 5 xfails at base, then apply the repairs.
