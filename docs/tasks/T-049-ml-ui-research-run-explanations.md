# T-049 — ML workbench UI: explain research runs, holdout looks, overlapping exposure and model capabilities

Status: IN_PROGRESS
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

- [ ] The UI shows this dataset's own holdout looks, overlap-aware (shared) looks with their meaning, and compatibility `holdout_looks`, without adding shared and own together — proved by: `verify.ps1 -Task T-049 -CommandLine "npm --prefix web run test -- src/terminal/panels/ml.test.tsx"` and a named component test.
- [ ] Research exposure is shown separately from looks, with exact vs upper-bound/unknown wording and run/tuning ids available for investigation — proved by: the same focused Vitest run and named tests.
- [ ] Absent/legacy fields never render as a measured zero; measured zeros render as zero — proved by: named tests in the same run.
- [ ] Dataset overview, run detail and tuning results each show the fields the API supplies, in research, tuning and holdout contexts, with warnings, notes, loading, empty and error states — proved by: named tests in the same run.
- [ ] Existing compatibility behaviour (documented request bodies, unavailable metrics, notes verbatim, refusal/loading/error) stays green — proved by: the full `ml.test.tsx` file in the same run.
- [ ] Keyboard access and narrow-screen behaviour of the new disclosure are covered by DOM-level tests — proved by: named tests in the same run; DOM tests do not prove visual quality.
- [ ] Capability copy names only the three catalogue models and expanding-window purged folds without embargo; purging/embargo maths, defaults and policy unchanged — proved by: a named copy test plus `git diff` of backend paths (none).
- [ ] `verify.ps1 -Task T-049 -CommandLine "npm --prefix web run typecheck"` PASS, stamp linked below.
- [ ] `verify.ps1 -Task T-049 -CommandLine "npm --prefix web run build"` PASS, stamp linked below.
- [ ] Browser verification: screenshots of an isolated DEMO home at named states/widths, or explicit NOT_RUN — recorded in Observations, not as a stamp.
- [ ] Independent review of the final code commit by a genuinely separate authorised reviewer, otherwise REVIEW_REQUIRED and not DONE — recorded in Review.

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
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-06 | At clean integration head `2ecfcf1` `web/src/schemas.ts:480-494` `MlRunDetail` declares only `holdout_looks` (top-level `holdout_looks_shared`/`_own` are stripped because the outer object is not passthrough); `MlTuningDetail:513-519` likewise; `ml.tsx:234` renders one unlabelled "Holdout looks"; `ml.tsx:615`/`:514` show only the compatibility number; no `warnings`, `research_exposure`, `upper_bound` or `unknown` reader exists. Nested `MlDataset`/`MlTuningResult` are passthrough, so nested extra keys survive parsing but are untyped and unread. | WorkBuddy AI / claude-opus-6 | `docs/tasks/T-042-ml-holdout-exposure-and-presentation.md` (Next action, Log), `outputs\aqr_lab_audit_continuation_20261105_1435\FINDINGS.md` F-03/F-04 |
| 2026-11-06 | Verified backend definitions (DR-010 §12, T-042): `holdout_looks` = `holdout_looks_shared` = own + other examined overlapping holdouts' own counts; `holdout_looks_own` = own only; `research_exposure` entries carry `dataset_id`, `sessions` (nullable), `run_ids`, `tuning_ids`, `upper_bound`, `unknown`; saved `holdout_looks_before/after` on a tuning result are OWN counts, also returned as `holdout_looks_own_before/after`; `MLRunResult.warnings` and `MLTuningResult.notes` carry the plain-words warnings. `models.CATALOGUE` = `base_rate`, `random_forest`, `lightgbm`; folds are expanding-window purged folds with **no embargo**. `web/src/pages/Research.tsx:738` still says "approved linear/tree/ranking models with purged walk-forward splits". | WorkBuddy AI / claude-opus-6 | `src/egxlab/research/ml/workbench.py`, `tuning.py`, `models.py`, `src/egxlab/api/contracts.py`, `docs/decisions/DR-010-ml-workbench-pilot.md` §12 |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-06 14:08 writer: bounded discovery, ID census, branch/worktree from clean `2ecfcf1`, task file written. Base recorded above. Integration checkout untouched.
- 2026-11-06 14:08 writer: no API presentation-adapter change is planned; every field the UI needs already exists in the T-042 payloads. Any adapter need discovered later will be documented here and kept additive.

## Next action
Write the failing regression tests in `web/src/terminal/panels/ml.test.tsx` for shared vs own looks, research exposure, absent/legacy fields and warnings, then run `npm ci` in this worktree's `web\` and confirm they fail before repairing the schemas and views.
