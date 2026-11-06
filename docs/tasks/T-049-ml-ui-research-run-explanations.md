# T-049 — ML workbench UI: explain research runs, holdout looks, overlapping exposure and model capabilities

Status: REVIEW_REQUIRED (implementation, tests, typecheck, build and browser verification complete; no genuinely separate authorised reviewer was available, so this task is NOT DONE and is not integrated)
Writer: WorkBuddy AI / claude-opus-6, since 2026-11-06 14:08 Cairo   (sole active writer; no handover pending)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-049   Branch: task/T-049   Base: 2ecfcf10f8366e6c503df0762f87285ac9081a07 (clean integration head, T-046 merged)
Resources: test-home
Frontend checks: needed — `npm ci` in this worktree's `web\` (D6), then focused Vitest / typecheck / build through `scripts\verify.ps1`; no other install; never link or copy another checkout's `node_modules`.

## Goal

Make the existing ML workbench UI accurately explain what a run was (research / tuning / holdout evaluation), how many holdout looks concern this dataset versus overlapping datasets, whether research on another dataset exposed this holdout (exact or documented upper bound), which warnings affect interpretation, and which models and splits the application actually supports. Frontend schemas, types, ML views, directly related copy and their tests only; T-042's backend fields are consumed, not redefined.

## Scope

Editable: `web/src/schemas.ts`; `web/src/terminal/panels/ml.tsx`; `web/src/terminal/panels/ml.test.tsx`; one scoped CSS block in `web/src/terminal/terminal.css` using existing tokens; the one stale ML capability sentence in `web/src/pages/Research.tsx` (directly related copy, F-04); `docs/tasks/T-049-*.md` (this file).
Read only: `src/egxlab/research/ml/*`, `src/egxlab/api/contracts.py`, `src/egxlab/api/app.py`, `docs/API.md`, `docs/decisions/DR-010-ml-workbench-pilot.md` §12, `docs/tasks/T-042-*.md`, `docs/WORKER_RULES.md`, `AGENTS.md`, `docs/tasks/README.md`, the read-only audit `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_lab_audit_continuation_20261105_1435\FINDINGS.md` (F-03/F-04), all other worktrees and their task records.
Out of scope: backend numerical code, factor selection, inference, model training, costs, data admission, news permissions, purge/embargo mathematics, defaults and policy; T-037 / N-01 (Qoder), T-048 (Claude review), any prototype redesign, whole-app restructuring, new branding, integration, push, unrelated cleanup, worktree deletion, live collection, production-data changes, spending or paid fallback.

## Acceptance

- [x] The UI shows this dataset's own holdout looks, overlap-aware (shared) looks with their meaning, and compatibility `holdout_looks`, without adding shared and own together — proved by: focused stamp `20261106T123051678Z_4d55d3_4d8bdc96`, tests "shows own and overlap-aware looks as two different counts and never adds them together" and `mlHoldoutSchemas.test.ts`.
- [x] Research exposure is shown separately from looks, with exact vs upper-bound/unknown wording and run/tuning ids available for investigation — proved by: the same stamp; tests "keeps research exposure separate from looks…", "labels an upper bound and an unknown exposure…", "shows an unmeasured exposure as unmeasured…".
- [x] Absent/legacy fields never render as a measured zero; measured zeros render as zero — proved by: the same stamp; tests "does not turn absent/legacy fields into a measured zero", "shows a measured zero without claiming independence…"; two real crashes on legacy shapes (`Object.entries(undefined)` in `DatasetBlock`/`Counts`) were reproduced by the failing regression and repaired.
- [x] Dataset overview, run detail and tuning results each show the fields the API supplies, in research, tuning and holdout contexts, with warnings, notes, loading, empty and error states — proved by: the same stamp; tests named for each context plus "shows loading, empty and error states…" and "shows loading and error states for a selected run and a selected tuning".
- [x] Existing compatibility behaviour (documented request bodies, unavailable metrics, notes verbatim, refusal/loading/error) stays green — proved by: full-suite stamp `20261106T123446146Z_aae79d_4d8bdc96` (384 passed) and the 25-test `ml.test.tsx` in the focused stamp.
- [x] Keyboard access and narrow-screen behaviour of the new disclosure are covered by DOM-level tests — proved by: "keeps the explanation in a native, keyboard-focusable disclosure and long ids in wrapping code"; DOM tests do not prove visual quality, so see the browser Observations below.
- [x] Capability copy names only the three catalogue models and expanding-window purged folds without embargo; purging/embargo maths, defaults and policy unchanged — proved by: `mlCapabilityCopy.test.tsx` in the focused stamp and `git diff --name-only 2ecfcf1..4d8bdc9` (7 `web/` paths, zero `src/egxlab/` paths).
- [x] `verify.ps1 -Task T-049 -CommandLine "npm --prefix web run typecheck"` PASS — stamp `20261106T123247463Z_28a474_4d8bdc96`.
- [x] `verify.ps1 -Task T-049 -CommandLine "npm --prefix web run build"` PASS — stamp `20261106T123331088Z_f693a7_4d8bdc96`.
- [x] Browser verification: RUN, not NOT_RUN — nine screenshots of an isolated DEMO home at 1440×1000 and 390×900, listed in Observations with exact states and widths.
- [ ] Independent review of the final code commit by a genuinely separate authorised reviewer — **NOT DONE.** No separate client/model was available (Qoder owns N-01/T-037; Claude owns the T-048 review). Status stays REVIEW_REQUIRED; see `outputs\tasks\T-049\review\REVIEW_REQUEST.md`.

## Owner decisions

Verbatim from the 2026-11-06 owner assignment (chat):
- 2026-11-06 "This is an implementation assignment with testing and a review handoff—not another broad audit." — owner assignment (chat).
- 2026-11-06 "Do not assume T-047 or any other gap is free." — owner assignment (chat). ID census below; T-047 was deliberately left open by T-048's writer for in-flight engine/news work, so T-049 was chosen.
- 2026-11-06 "No installs except the repository-authorised npm ci inside this task worktree. Never copy or link another checkout's node_modules." — owner assignment (chat).
- 2026-11-06 "Stop at REVIEW_REQUIRED if independent review is unavailable. Do not mark the task DONE merely because your tests pass." — owner assignment (chat).
- 2026-11-06 "Do not interrupt, edit or absorb those assignments." (Qoder N-01/T-037; Claude T-048 review) — owner assignment (chat).
- Prior, still binding: 2026-11-03 "Pushing is not authorised." — T-028 Owner decisions, quoted in T-042.

## Bookkeeping-only paths
This file.

## ID allocation census (before the branch was created)

| Source | Observed |
| --- | --- |
| Local refs `git for-each-ref` + `git branch -a` | T-001…T-046, T-048 occupied; **T-047, T-049, T-050 have no ref** |
| Remote refs `git ls-remote --heads origin` | 4 branches, no T-04x task branch |
| Registered worktrees `git worktree list` | T-001…T-046 (+ `-check`), T-048; no T-047/T-049 |
| Task files `docs/tasks/T-*.md` in every worktree and the main checkout | T-001…T-046, T-048; no T-047/T-049 |
| Stamp folders `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-*` | T-001…T-046, T-048; no T-047/T-049 |
| `git log --all --grep` and `docs/` for T-047/T-049/T-050 | no commit; the only T-047 mentions are in the T-048 record and the read-only audit's NEXT_STEPS (proposals only) |
| `T-048` task record §ID census | "T-048 is used, deliberately skipping the immediately-next T-047 so an in-flight engine/news assignment can still claim it" |

**Choice: T-049.** T-047 is a deliberate hole held for another active workstream; T-048 is active. T-049 is unused in every source above. No task ID, branch, worktree or stamp existed before this task. No other writer owns this UI slice: the only dirty worktrees at census time were T-037 (`src/egxlab/newsdoc/*`) and T-048 (its task file), neither touching `web/`; T-042 is DONE and explicitly defers the frontend.

## Checks (stamps only, newest first)

All stamps are under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-049\runs\`. The runtime probe in each stamp
records `egxlab_file` = `...\T-049\src\egxlab\__init__.py` and `config_root` = `...\T-049`, i.e. imports resolved to
this task worktree; `npm --prefix web ls --parseable` printed `...\T-049\web\node_modules\{typescript,vitest,zod}`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-06 12:34 | PASS, 31 files / 384 tests | `4d8bdc9`, clean | `npm --prefix web run test` | `20261106T123446146Z_aae79d_4d8bdc96` |
| 2026-11-06 12:33 | PASS | `4d8bdc9`, clean | `npm --prefix web run build` | `20261106T123331088Z_f693a7_4d8bdc96` |
| 2026-11-06 12:32 | PASS | `4d8bdc9`, clean | `npm --prefix web run typecheck` | `20261106T123247463Z_28a474_4d8bdc96` |
| 2026-11-06 12:31 | **FAIL** — 1 unrelated 5000 ms timeout in `src/entryForms.reload.test.tsx` under 31-worker contention; 383 passed. Kept, not hidden. Re-run below is PASS. | `4d8bdc9`, clean | `npm --prefix web run test` | `20261106T123130865Z_ecd45b_4d8bdc96` |
| 2026-11-06 12:30 | PASS, 3 files / 33 tests | `4d8bdc9`, clean | `npm --prefix web run test -- src/terminal/panels/ml.test.tsx src/mlHoldoutSchemas.test.ts src/pages/mlCapabilityCopy.test.tsx` | `20261106T123051678Z_4d55d3_4d8bdc96` |
| 2026-11-06 12:30 | PASS (module paths all inside `T-049\web\node_modules`) | `4d8bdc9`, clean | `npm --prefix web ls --parseable vitest zod typescript` | `20261106T123042028Z_3726f7_4d8bdc96` |
| 2026-11-06 12:16 | **FAIL (retained failing regression)** — 14 failed / 16 passed: the new tests for the missing shared/own split, `research_exposure`, warnings, absent-field handling and the capability copy all fail on the unmodified UI. | `e91bafc` + dirty tree containing only the new tests | `npm --prefix web run test -- src/terminal/panels/ml.test.tsx src/mlHoldoutSchemas.test.ts src/pages/mlCapabilityCopy.test.tsx` | `20261106T121630163Z_965981_e91bafc0` |

## Delivered code and test identities

- **Code commit to review:** `4d8bdc96d1074ba5f24810cb1069b681bf550007` — `T-049: explain ML holdout looks, overlap, research exposure, warnings and capabilities` (branch `task/T-049`).
- **Bookkeeping commits:** every commit on this branch other than `4d8bdc9` — `e91bafc`, `ff02190`, `cb1aa95`, `50ece1d` and any later record-only commit — changes only this task file (task record, stamps, browser evidence, limitations, review handoff and precision corrections), per AGENTS.md's bookkeeping rule.
- **Changed code:** `web/src/schemas.ts` (`MlResearchExposure` added; `MlDataset`, `MlRunResult`, `MlRunDetail`, `MlTuningResult`, `MlTuningDetail` completed with nullish T-042 fields); `web/src/terminal/panels/ml.tsx` (`Count`, `IdList`, `ExposureEntry`, `ExposureList`, `LookCounts`, `InterpretationNotes`, `RUN_TYPE`; dataset overview, run detail, tuning detail, runs table, run/tune form notes, "What this workbench actually supports"); `web/src/terminal/terminal.css` (one scoped `.ml-interpret` block + a 899 px rule); `web/src/pages/Research.tsx` (`ML_CAPABILITY_COPY`, one corrected sentence).
- **Tests:** `web/src/terminal/panels/ml.test.tsx` (25 tests, 13 new T-049 cases with SYNTHETIC fixtures), `web/src/mlHoldoutSchemas.test.ts` (6 parse-boundary tests), `web/src/pages/mlCapabilityCopy.test.tsx` (2 copy tests), plus the pre-existing 31-file suite (384 tests) unchanged.
- **No backend change:** `git diff --name-only 2ecfcf1..4d8bdc9` lists exactly the 7 `web/` paths above plus this task record, and no `src/egxlab/` path. No API presentation adapter needed changing; every field the UI needs already exists in the T-042 payloads (`MLRunDetail`/`MLTuningDetail` optional shared/own keys, `MLWorkbench.datasets[].research_exposure`, `MLRunResult.warnings`, `MLTuningResult.notes` / `holdout_looks_own_before|after`, `overlapping_examined_holdouts`). `holdout_looks` is preserved as the compatibility (shared) value.

## Change summary

The ML workbench now answers all five user questions in plain words: a run is labelled research / tuning / holdout
evaluation; own and overlap-aware (shared) holdout looks are shown as two different counts with a definition that says
they must not be added; research exposure is a separate measure labelled exact, upper bound, undetermined or not
supplied by that endpoint, with run/tuning ids behind a disclosure; stored `warnings` and `notes` appear verbatim under
"Warnings and notes that affect interpretation"; and the capability copy names only the three catalogue models and
expanding-window purged folds without embargo. Absent/legacy fields read "Not recorded", never 0; measured zeros read
0 with an explicit caveat that zero does not prove independence, that an exposure warning does not invalidate a
strategy and that passing tests does not establish investment performance. Two legacy-shape render crashes were found by
the failing regression and fixed. No backend, purge/embargo, data, policy or integration change was made.

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-06 | At clean integration head `2ecfcf1` `web/src/schemas.ts:480-494` `MlRunDetail` declares only `holdout_looks` (top-level `holdout_looks_shared`/`_own` are stripped because the outer object is not passthrough); `MlTuningDetail:513-519` likewise; `ml.tsx:234` renders one unlabelled "Holdout looks"; `ml.tsx:615`/`:514` show only the compatibility number; no `warnings`, `research_exposure`, `upper_bound` or `unknown` reader exists. Nested `MlDataset`/`MlTuningResult` are passthrough, so nested extra keys survive parsing but are untyped and unread. | WorkBuddy AI / claude-opus-6 | `docs/tasks/T-042-ml-holdout-exposure-and-presentation.md` (Next action, Log), `outputs\aqr_lab_audit_continuation_20261105_1435\FINDINGS.md` F-03/F-04 |
| 2026-11-06 | Verified backend definitions (DR-010 §12, T-042): `holdout_looks` = `holdout_looks_shared` = own + other examined overlapping holdouts' own counts; `holdout_looks_own` = own only; `research_exposure` entries carry `dataset_id`, `sessions` (nullable), `run_ids`, `tuning_ids`, `upper_bound`, `unknown`; saved `holdout_looks_before/after` on a tuning result are OWN counts, also returned as `holdout_looks_own_before/after`; `MLRunResult.warnings` and `MLTuningResult.notes` carry the plain-words warnings. `models.CATALOGUE` = `base_rate`, `random_forest`, `lightgbm`; folds are expanding-window purged folds with **no embargo**. `web/src/pages/Research.tsx:738` still says "approved linear/tree/ranking models with purged walk-forward splits". | WorkBuddy AI / claude-opus-6 | `src/egxlab/research/ml/workbench.py`, `tuning.py`, `models.py`, `src/egxlab/api/contracts.py`, `docs/decisions/DR-010-ml-workbench-pilot.md` §12 |
| 2026-11-06 | **Browser verification RUN** (not a stamp): installed headless Chrome driven over CDP with Node's built-in WebSocket; no extra install. Isolated fresh DEMO home at `outputs\aqr_ml_ui_browser_T049_20261106\home`, app on `127.0.0.1:8801` (stopped afterwards), `PYTHONPATH` = this worktree's `src`. Nine screenshots at **1440×1000** (dataset overview, exposure explained, holdout run detail, tuning detail, capability support) and **390×900** (panel top, explained/scrolled, run detail, tuning detail). Rendered DOM confirmed own 1 / shared 2, "1 dataset" exposure, the exact `94 holdout sessions were scored (exact, from completed results)` wording, three stored warnings, "Not supplied here" for the tuning endpoint, the no-embargo capability sentence, and all three caveats. At 390×900 `document.documentElement.scrollWidth > innerWidth` = false and the ML panel's own `scrollWidth > clientWidth` = false. | WorkBuddy AI / claude-opus-6 | `outputs\aqr_ml_ui_browser_T049_20261106\BROWSER_VERIFICATION.md`, `screenshots\01…09_*.png`, `cdp_capture.mjs`, `seed_ml_demo.py`, `seed_ml_tuning.py` |
| 2026-11-06 | Labelled synthetic DEMO records used only for browser inspection (not a production result): 2 datasets (own 1 / shared 2 each), one dataset with exact 94-session research exposure, 5 runs, 1 tuning with 3 notes; catalogue confirmed as `base_rate`, `random_forest`, `lightgbm`. Upper-bound and `unknown` exposure states were NOT present in this home; they are covered by labelled synthetic DOM tests only. | WorkBuddy AI / claude-opus-6 | `outputs\aqr_ml_ui_browser_T049_20261106\seed_ml_demo.py`, `seed_ml_tuning.py`, `BROWSER_VERIFICATION.md` §What browser verification does NOT prove |
| 2026-11-06 | `git diff --name-only 2ecfcf1..4d8bdc9` = 7 `web/` paths only; no `src/egxlab/`, `docs/decisions/`, `config/`, `fixtures/` or other task record was modified. Integration checkout stays clean at `2ecfcf1`; no push, merge or worktree removal. | WorkBuddy AI / claude-opus-6 | `git status`, `git diff --name-only`, `outputs\tasks\T-049\review\REVIEW_REQUEST.md` |

## Remaining limitations

- **Independent review is missing.** Status is REVIEW_REQUIRED; the task is not DONE and not integrated. The owner must
  name a genuinely separate, authorised client/model. Qoder (N-01/T-037) and Claude (T-048 review) are occupied with
  their own assignments and were not interrupted; a same-model subagent or the writer's own second pass was not used.
- **Investment validation is NOT established.** Everything here is presentation of DEMO research records. Passing
  software tests, and the browser screenshots, are software evidence only (AGENTS.md:4). No live collection,
  production data, spending, account change or paid model fallback occurred.
- **Purge/embargo are unchanged and still open.** B-3 (embargo default) remains an owner decision; this task only
  corrected copy. Overlapping labels inside the training set remain correlated (DR-010 §12 / LIMITATIONS). The UI
  states that research exposure is a warning, not a block; it does not add exposure to look counters.
- **The tuning endpoint has no `research_exposure` field.** That view says "Not supplied here" and relies on the
  tuning result's notes for any exposure warning. No API presentation adapter was changed; making the field available
  there would be a backend/API change and is out of scope.
- **Browser gaps:** upper-bound and `unknown` exposure states were not visually observed (DOM tests only); native
  `<summary>` Enter/Space traversal was not exercised in headless Chrome (focusability and click toggling were); dense
  `DTable` fold/trial tables scroll horizontally inside their own `.dt-wrap` at 390 px, an existing design-system
  behaviour that was not changed. DOM tests are not visual-quality proof.
- **One unrelated flaky test:** `src/entryForms.reload.test.tsx` timed out once at 5000 ms under 31-worker harness
  contention (stamp `20261106T123130865Z_ecd45b_4d8bdc96`) and passed on the immediate re-run. Both stamps are kept;
  the flake is pre-existing and outside this task's scope.

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

**No independent review has occurred.** A genuinely separate, authorised reviewer was unavailable in this session, so
the writer stops at REVIEW_REQUIRED and does not mark this task DONE. The focused request, the independence constraint
and the eight review questions are saved at
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-049\review\REVIEW_REQUEST.md`; the reviewer's dated verdict
belongs in `REVIEW_1.md` in that folder and then in the table above. The writer did not substitute its own second pass
or a same-model subagent.

## Log (newest first)
- 2026-11-06 14:52 writer: record completed — REVIEW_REQUIRED, checks/stamps, delivered identities, change summary, browser evidence, remaining limitations and review request. Bookkeeping-only commit.
- 2026-11-06 14:50 writer: browser verification RUN. Nine screenshots at 1440×1000 and 390×900 over an isolated DEMO home on port 8801; server stopped. `BROWSER_VERIFICATION.md` records exact states, widths and gaps.
- 2026-11-06 12:34 writer: full-suite PASS at clean `4d8bdc9` after one unrelated 5000 ms flake; typecheck and build PASS; focused 33 tests PASS; module-resolution PASS. All stamps linked above.
- 2026-11-06 12:30 writer: code commit `4d8bdc9` (7 `web/` files). Two real legacy-shape crashes (`Object.entries(undefined)` in `DatasetBlock` and `Counts`) were reproduced by the failing regression and repaired; the regression remains.
- 2026-11-06 12:16 writer: retained failing regression (14 failed / 16 passed) before any repair, at `e91bafc` with only the new tests dirty. `npm ci` run once in this worktree's `web\`; `node_modules` is a real directory, not a link.
- 2026-11-06 14:08 writer: bounded discovery, ID census, branch/worktree from clean `2ecfcf1`, task file written. Base recorded above. Integration checkout untouched.
- 2026-11-06 14:08 writer: no API presentation-adapter change was needed; every field the UI needs already exists in the T-042 payloads. No adapter was changed.

## Next action
The owner names a genuinely separate, authorised reviewer (a different client/model from WorkBuddy AI / claude-opus-6) to perform the read-only review of `4d8bdc96d1074ba5f24810cb1069b681bf550007` against `outputs\tasks\T-049\review\REVIEW_REQUEST.md`, records the dated verdict and disposition in §Review, and only then decides on integration; the writer performs no integration, push or worktree removal.
