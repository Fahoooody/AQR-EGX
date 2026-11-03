# T-042 — ML workbench: research exposure of a holdout, and plain-words presentation of looks

Status: DONE (Opus `egx-reviewer` ACCEPT_WITH_CHANGES at `7fb7a30`, fixes accepted by the Opus director at `3dc7a90`; the `ml.tsx` display remains a frontend follow-up needing `npm ci`)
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
- [x] Each item reproduced first by a failing test, kept as regression.
- [x] Stamps PASS on a committed clean tree: `test_ml_workbench_independent.py`, `test_ml_workbench.py`, `test_ml_tuning.py`,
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
| 2026-11-03 20:52 | PASS, 15 passed | `3dc7a90`, clean | `python -m pytest tests/unit/test_api_ml.py -p no:randomly -rfEsxX` | `20261103T205232349Z_4eceeb_3dc7a90c` |
| 2026-11-03 20:50 | PASS, 34 passed (+1 selection-bias message test) | `3dc7a90`, clean | `... tests/unit/test_ml_tuning.py ...` | `20261103T205054876Z_67c447_3dc7a90c` |
| 2026-11-03 20:49 | PASS, 31 passed (+2 new: upper bound, unknown) | `3dc7a90`, clean | `... tests/unit/test_ml_workbench.py ...` | `20261103T204956320Z_7bf4a5_3dc7a90c` |
| 2026-11-03 16:3x | PASS, 22 passed | `7fb7a30`, clean | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `20261103T163204411Z_13247e_7fb7a302` |
| 2026-11-03 16:3x | PASS, 15 passed | `7fb7a30`, clean | `python -m pytest tests/unit/test_api_ml.py -p no:randomly -rfEsxX` | `20261103T163147103Z_bfaba5_7fb7a302` |
| 2026-11-03 16:3x | PASS, 3 passed | `7fb7a30`, clean | `python -m pytest tests/unit/test_ml_lightgbm.py -p no:randomly -rfEsxX` | `20261103T163135300Z_dd507f_7fb7a302` |
| 2026-11-03 16:3x | PASS, 33 passed (30 + 3 new, incl. API messages and labels) | `7fb7a30`, clean | `python -m pytest tests/unit/test_ml_tuning.py -p no:randomly -rfEsxX` | `20261103T163025532Z_aad13e_7fb7a302` |
| 2026-11-03 16:3x | PASS, 29 passed (26 + 3 new) | `7fb7a30`, clean | `python -m pytest tests/unit/test_ml_workbench.py -p no:randomly -rfEsxX` | `20261103T162947942Z_6dd328_7fb7a302` |
| 2026-11-03 16:3x | PASS, 42 passed | `7fb7a30`, clean | `python -m pytest tests/unit/test_ml_workbench_independent.py -p no:randomly -rfEsxX` | `20261103T162855957Z_022039_7fb7a302` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `7fb7a30` (head `4f70fc5`) | Claude Code / Opus 5.5 (`egx-reviewer`) -- `outputs\tasks\T-042\review\REVIEW_1.md`, `probe_t042.py` | ACCEPT_WITH_CHANGES. F1 LOW upper bound stated as fact; F2 LOW unreadable dataset gave "scored by 0 research run(s) ()"; F3 INFO cost and as-of display; INFO selection-bias note missing from the ml-tune message. | F1 fixed in `3dc7a90`: entries carry `upper_bound`; texts say "up to N session(s)" (and "upper bound"/"planned") only when a contributing run has no completed result, exact wording otherwise. F2 fixed: entries carry `unknown`; own sentence "could not be determined (artifact missing or modified)". Optional fixed: ml-tune message includes the SELECTION BIAS note. F3 accepted as is (pilot scale). Regression tests added for each. The director checks directly. |
| `3dc7a90` (changed lines `7fb7a30..3dc7a90`) | Claude Code / Opus 5.5 (T-028 director; implementer Sonnet 5.5) | **ACCEPT.** Exposure entries carry `upper_bound` and `unknown`; up to N session(s) appears only when a contributing run has no completed result, the exact scored N wording otherwise; an unreadable exposing dataset gets its own sentence; ml-tune message includes the SELECTION BIAS note; the one existing expected dict gained only the additive `upper_bound: False` key. Stamps 31 / 34 / 15 PASS. | DONE; integrated by the director. |

## Log (newest first)
- 2026-11-03 writer: review fixes `3dc7a90`. Existing test_research_on_a_later_dataset expected dict gained the additive key
  `upper_bound: False` (the entry shape grew; no assertion weakened).
- 2026-11-03 writer: code commit `7fb7a30`. The six new tests were red first (AttributeError: no `research_exposure`; no
  `holdout_looks_shared`; messages without warnings) and pass after the change. workbench.py: `research_exposure` (A's view),
  `exposed_holdouts` (B's view), `exposure_note`, `holdout_warnings(..., home, mode)`, `overview(..., home)`, `run_detail` gets
  `dataset.research_exposure`, `_looks` labels. Scored sessions = labelled rows of B with session in an evaluated fold's
  `test_first..test_last` and `label_end < B.holdout_start`, inside A's `holdout_start..data_end`; independent oracle in the test
  = the `set=="fold"` sessions of B's predictions artifact. A run without a completed result counts its planned fold windows
  (upper bound). tuning.py: a tuning result's notes gain "RESEARCH EXPOSURE: ..." (this tuning's trials only); `tuning_detail`
  gains `holdout_looks_shared/own` and per-result `holdout_looks_own_before/after`. app.py: only message text and passing
  `home` to `overview`. contracts.py: `holdout_looks_shared/own` (optional) on `MLRunDetail` and `MLTuningDetail` (extra=forbid
  made these fields necessary); `research_exposure` rides inside the existing `dataset` dict, so no field for it.
- Version decision: `ml-run/2` and `ml-tuning/1` unchanged. No saved record's shape changed: exposure is computed on read; the
  existing `MLRunResult.warnings` and `MLTuningResult.notes` lists carry the new text. Run and tuning ids change anyway through
  the implementation hash. A research run's `warnings` stays `[]` (existing test: research runs are not looks); its exposure is
  in the action message and in A's views.
- Existing tests were not edited (only appended to). The `plain.warnings == []` assertion still holds.
- Follow-up (not done, out of scope): the browser panel (`web/src/terminal/panels/ml.tsx`) still renders neither `warnings`,
  `research_exposure` nor the shared/own labels; needs a frontend task with `npm ci`. Failed-run exposure is an upper bound.
  Exposure is recomputed on each overview/detail read (loads the exposing dataset's CSV); fine for the pilot's dataset counts.
- 2026-11-03 writer: task file written before the change.

## Next action
None in this task (integrated by the T-028 director). Frontend follow-up, not engine scope: show `warnings`, `research_exposure` and the shared/own labels in `web/src/terminal/panels/ml.tsx` (needs `npm ci`).
