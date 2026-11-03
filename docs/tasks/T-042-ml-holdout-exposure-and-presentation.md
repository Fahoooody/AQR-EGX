# T-042 — ML workbench: research exposure of a holdout, and plain-words presentation of looks

Status: IN PROGRESS
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-042   Branch: task/T-042   Base: 8fdc8dbf1155ac339536db28708c621313b73252 (integration head incl. T-039)
Resources: test-home
Frontend checks: not needed (no `web\` change; API payload gains only additive fields). The UI rendering of the new fields is a follow-up that needs `npm ci`.

## Goal
Close the follow-ups of the T-039 Opus review (`outputs\tasks\T-039\review\REVIEW_1.md`, F1 to F4) in `src/egxlab/research/ml`
and the API messages, without touching purge/embargo (B-3 stays open) or market-data code.

## Scope
Editable: `src/egxlab/research/ml/*.py`; the `ml_run` / `ml_tune` handlers in `src/egxlab/api/app.py` (message text only);
`src/egxlab/api/contracts.py` only for a field that is genuinely needed; new tests in `tests/unit/test_ml_*.py` and
`tests/unit/test_api_ml.py`; an APPENDED dated amendment section in `docs/decisions/DR-010-ml-workbench-pilot.md` (existing text is
never rewritten); this file.
Out of scope: `web/` (record: UI display of the new fields needs a frontend task with `npm ci`), purge/embargo, market-data code, T-037.

## Work (specification, before the change)
1. F1 MEDIUM, research exposure. A research run or tuning on dataset B scores sessions (its folds' test sessions) that may lie
   inside another dataset A's holdout window. Record this as a SEPARATE "research exposure", not as holdout looks:
   - computed on read from existing records (no new saved record): for each other dataset B of the same origin with research runs
     (holdout not examined) that have an attempt, the distinct sessions B's runs scored (evaluated folds of the latest completed
     result; a run with no completed result is counted by its planned fold windows, an upper bound) inside A's holdout window
     `holdout_start .. data_end`, with the run ids and the tuning ids whose trials those runs are;
   - shown in A's overview row and in A's `run_detail` (`dataset.research_exposure`), and as a warning on a later holdout run on A
     ("already exposed to research on an overlapping dataset");
   - a tuning on B records a note naming the datasets whose holdout it scored sessions of.
   Rule-9 reasoning (docs/WORKER_RULES.md 9: "holdout access is recorded and consumes independence"): a selection made on sessions
   that lie inside A's holdout has used A's holdout outcomes, so A's holdout is no longer independent of that selection even though
   nobody ran A's holdout. The access is therefore recorded. It is NOT folded into `holdout_looks`: a look is an evaluation of
   the holdout by a holdout run (DR-010 section 5); adding research runs to it would change the look counters that the tuning
   invariant ("tuning never examines the holdout") compares, and would double count with the existing overlap scan. Warning only,
   no blocking (as for looks): blocking would be a new owner policy.
2. F2 LOW: the `ml_run` message (holdout) and `ml_tune` message include the run's warnings in plain words (look counted,
   overlapping looks, own earlier looks, research exposure); a research run or tuning also says which holdouts it scored sessions of.
3. F4 INFO: wherever both look counts appear in API output they are labelled `holdout_looks_shared` (overlap-aware) and
   `holdout_looks_own` (this dataset only); `holdout_looks` stays as the shared value for compatibility; each tuning result gets
   `holdout_looks_own_before` / `holdout_looks_own_after` beside the saved `holdout_looks_before/after`.
4. F3 INFO: DR-010 gets a dated appended amendment (looks are overlap-aware, T-039; research exposure recorded, T-042).
5. Version: `ml-run/2` and `ml-tuning/1` stay unless a saved record's shape changes. Exposure is computed on read and the
   existing `warnings` / `notes` lists carry the text, so no saved shape changes. (Decision recorded in the Log.)

## Acceptance
- [ ] Each item reproduced first by a failing test, kept as regression.
- [ ] Stamps PASS on a committed clean tree: `test_ml_workbench_independent.py`, `test_ml_workbench.py`, `test_ml_tuning.py`,
      `test_ml_lightgbm.py`, `tests/unit/test_api_ml.py`, `test_default_suite_isolation.py`.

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
Write the failing tests, then the change.
