# T-039 — Repair of the ML workbench defects found by T-032 (DEFECT-1, DEFECT-2, DEFECT-3)

Status: DONE (reviewed ACCEPT_WITH_CHANGES by Claude Code / Opus 5.5 at `a2ccd0a`; the requested changes are follow-up work in T-042, not defects in this repair)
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
- [x] Reproduced first: independent file at base = 5 xfailed — proved by: verify.ps1 -Task T-039 on the independent file.
- [x] The five strict xfail markers removed and the five tests pass.
- [x] Stamps PASS on a committed clean tree: `test_ml_workbench_independent.py`, `test_ml_workbench.py`,
      `test_ml_tuning.py`, `test_ml_lightgbm.py`, `tests/unit/test_api_ml.py`, `test_default_suite_isolation.py`
      (the isolation test passes at this base: 22 passed).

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
| 2026-11-03 04:33 | PASS, 42 passed (5 former xfails now pass; no xfail left) | `a2ccd0a`, clean | `python -m pytest tests/unit/test_ml_workbench_independent.py -p no:randomly -rfEsxX` | `runs61103T043227991Z_84011e_a2ccd0a4` |
| 2026-11-03 04:33 | PASS, 26 passed | `a2ccd0a`, clean | `... tests/unit/test_ml_workbench.py ...` | `runs61103T043228078Z_bb3db6_a2ccd0a4` |
| 2026-11-03 04:33 | PASS, 30 passed | `a2ccd0a`, clean | `... tests/unit/test_ml_tuning.py ...` | `runs61103T043228071Z_ce8620_a2ccd0a4` |
| 2026-11-03 04:33 | PASS, 3 passed | `a2ccd0a`, clean | `... tests/unit/test_ml_lightgbm.py ...` | `runs61103T043228071Z_66efd0_a2ccd0a4` |
| 2026-11-03 04:33 | PASS, 15 passed (only API file touching ML routes) | `a2ccd0a`, clean | `... tests/unit/test_api_ml.py ...` | `runs61103T043228072Z_6efae7_a2ccd0a4` |
| 2026-11-03 04:33 | PASS, 22 passed | `a2ccd0a`, clean | `... tests/unit/test_default_suite_isolation.py ...` | `runs61103T043228096Z_573cb7_a2ccd0a4` |
| 2026-11-03 04:26 | PASS as reproduction: 37 passed, 5 xfailed (strict) at base | `0887ef1`, clean | independent file | `runs61103T042650852Z_4e5ad6_0887ef12` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `a2ccd0a` (head `d913356`) | Claude Code / Opus 5.5 (`egx-reviewer`, read only; implementer Sonnet 5.5) — `outputs\tasks\T-039\review\REVIEW_1.md`, `probe_t039.py` | **ACCEPT_WITH_CHANGES.** DEFECT-1/2/3 repaired as stated; purge/embargo untouched; 101 passed across the four ML files, every former strict xfail passes. Overlap-aware looks symmetric, no double counting; tuning.py unchanged in behaviour; warning-only design matches rule 9 and DR-010 (looks recorded and shown, not blocked). Version tags right (ml-dataset/2, ml-run/2; ml-models, ml-tuning stay /1). Test edits outside the markers acceptable (the old `== 0` pinned the defect; replacement is stronger). **New MEDIUM:** research/tuning on a later dataset can consume an older dataset's holdout sessions with no record or warning (probe: 35 sessions). LOW: warnings reach the API `result` but `ml.tsx` never shows them and the `ml_run` message is unchanged; LOW/INFO: DR-010 line 296 still says "counted per dataset id"; the tuning page shows shared and own counts unlabelled. | Repair accepted and integrated by the T-028 director. The new MEDIUM, the UI/message display, the DR-010 amendment and the labels go to follow-up task **T-042** (ML holdout research-exposure warning and presentation). |

## Log (newest first)
- 2026-11-03 07:00 Cairo Claude Code / Opus 5.5 (T-028 director): Opus review recorded; DONE; follow-ups → T-042.
- 2026-11-03 writer: repair `a2ccd0a`. dataset.py: `bad` mask adds `~np.isfinite` for close and volume. workbench.py: calibration
  line names random forest and LightGBM and documents ECE; `own_holdout_looks` (old per-dataset count), `examined_overlaps`
  (one scan, also used by tuning), overlap-aware `holdout_looks`, `holdout_warnings`; `MLRunResult.warnings` filled for holdout runs
  (look counted; earlier own look; overlapping examined holdouts). tuning.py uses own counts and the shared scan (records unchanged).
- Tags: `ml-dataset/1` to `/2` (rows of non-finite inputs change, definitions text); `ml-run/1` to `/2` (saved result gains `warnings`);
  `ml-models/1` and `ml-tuning/1` unchanged (no saved shape or content change). Pins updated: test_8 in the independent file (literals
  only; the mutation targets moved to `/3`/`/3` so they still differ from the live tag) -- DIRECTOR: this edits version literals in that file
  beyond the marker lines, as the version-pin instruction required.
- Existing-test edits: `test_ml_tuning.py` monkeypatch target `holdout_looks` -> `own_holdout_looks`; the overlap test now also asserts
  B's overlap-aware count is 1 (its old `== 0` pinned the defect). New regressions in `test_ml_workbench.py`.
- Not done (outside scope): the holdout-run API message in `src/egxlab/api/app.py` (`ml_run`) still says only "Run ... completed"; the
  look/overlap warning is in `result.warnings` (visible in the run detail), not in that message. `MLRunDetail` in `api/contracts.py` has no
  field for the live overlap list, so none was added. `validate_bar` unchanged (T-028).
- 2026-11-03 writer: task file written before the change.

## Next action
None in this task. Follow-ups (research-exposure warning, UI/message display, DR-010 amendment, look-count labels) are in T-042.
