# egx-reviewer: uncommitted bounded ML tuning (DR-010 section 11), reviewed on HEAD e58ee79 + working tree

Reviewer: egx-reviewer (Opus), read-only. Scope: `src/egxlab/research/ml/tuning.py` (new), `src/egxlab/api/app.py`,
`src/egxlab/api/contracts.py`, `tests/unit/test_ml_tuning.py` (new), `web/src/terminal/panels/ml.tsx`, `ml.test.tsx`,
`web/src/api.ts`, `web/src/schemas.ts`, DR-010 section 11. The other uncommitted owner WIP was not reviewed.

Method: the working tree (src, tests, third_party, config, fixtures, pyproject.toml) was copied with `cp -r` into
`review_ml_tuning/tree` (probes) and `review_ml_tuning/tree_mut` (mutation). Every probe used `PYTHONPATH=<copy>/src`
and printed `egxlab.__file__` (the copy). Homes were built under `review_ml_tuning/probes/homes`. There were no repo,
git, data, collector or network writes. Vitest was not run (to avoid writing into `web/`); one `node -e` probe ran on a
JSON file in the scratch folder.
- Baseline: `tests/unit/test_ml_tuning.py` gave 25 passed on `tree` (`probes/out_baseline.txt`) and on `tree_mut`
  (`probes/out_mut_baseline.txt`). The full suite was not run.
- Probes: `probes/probe_main.py` (`out_main.txt`: cross-dataset overlap, multiple testing, equivalent grids, holdout
  invariance), `probes/probe_edges.py` (`out_edges.txt`: `python -O`, NaN objective, refusal edges, API payloads),
  `probes/mutate.py` (`out_mut_1..4.txt`, `mutation_*.json`) and `out_gui_whole.txt`.
- `git diff` of `research/ml/workbench.py`, `models.py` and `dataset.py` is empty. `workbench.code_sha256` hashes an
  explicit file list (`__init__.py`, `dataset.py`, `models.py`, `workbench.py`; workbench.py:172-176) that excludes
  `tuning.py`, so existing run_ids do not change.

## Findings

### M1 MEDIUM, CONFIRMED: holdout looks are counted per dataset id, but datasets on the same DEMO bars share holdout periods
`src/egxlab/research/ml/tuning.py:195`, `:219-220` (`looks_before = W.holdout_looks(store, dataset_id)`), `:34-38`
(BIAS_NOTE, HOLDOUT_WARNING). The count comes from `workbench.py:489-493`.
- `build_dataset` accepts any `holdout_fraction`, `horizon` and `data_end`, so one home can hold several datasets built
  from the same bars. `holdout_looks` counts only attempts on the same `dataset_id`.
- Probe (`out_main.txt`), one DEMO home: dataset A (fraction 0.3, holdout from 2025-02-26) and dataset B (fraction 0.1,
  holdout from 2025-06-17), both ending 2025-08-18.
  - Direction 1, warning missed. One explicit holdout run on A (looks A = 1), then a tuning on B. The result has
    `holdout_looks_before 0` and no "already examined" warning, although every holdout session of B lies inside A's
    holdout, which has already been examined.
  - Direction 2, contaminated holdout. B's research folds 3 and 4 test on 2024-12-01..2025-03-09 and
    2025-03-10..2025-06-16, so the selection used outcomes from A's holdout period. Afterwards `holdout_looks(A)` is
    unchanged. BIAS_NOTE then advises "evaluate the selected params with an explicit holdout run". On A, that
    evaluation looks untouched (looks 0 in a fresh home), but it is not.
- So the claim in T1 ("nothing about the holdout can influence which candidate is selected") holds only within one
  dataset. Within one dataset it does hold (see T1).
- Smallest fix, in tuning.py only (workbench.py stays byte-identical, so run_ids are unchanged):
  - Compute `overlapping = [d for d in store.query(W.MLDataset) if d.dataset_id != ds.dataset_id and d.holdout_start
    <= ds.data_end and d.data_end >= ds.first_session]` (any other dataset whose holdout window meets this dataset's
    sessions).
  - Record their ids and `W.holdout_looks` counts in the result.
  - Warn when any of those datasets has looks > 0 and its holdout overlaps `[ds.holdout_start, ds.data_end]`.
  - Make the bias note name the only valid evaluation holdout: "an explicit holdout run on this dataset (<id>)".
  - Add a regression with the A/B construction above.

### M2 MEDIUM, CONFIRMED: repeated tunings hide the number of candidates tried on a dataset (multiple testing)
`tuning.py:218` (`BIAS_NOTE.format(n=len(trials))`), `:224` (`n_trials=len(trials)`), `:180-187` (the raw `grid` is in
the id body).
- Probe (`out_main.txt`): three tunings on dataset B within the caps (6, 6 and 12 candidates), plus the earlier one
  with 2. Each note says "among 6 trials" or "among 12 trials". Dataset B now has **24 distinct random_forest research
  runs** under 4 tunings. Single `ml-run` calls add more and are counted nowhere. The 12-candidate cap therefore limits
  only one tuning, not the search.
- The id also splits trivially. The grids `{"n_estimators": [10]}`, `[10.0]`, `["10"]` and `[10, 10]` (with
  `max_depth [2]`) give **4 different tuning ids** for one identical candidate set. Each gets its own "new" result,
  and no new MLRun is created.
- Smallest honest fix (tuning.py only):
  - At result time, record `research_runs_on_dataset`: the count of distinct `W.MLRun` with this `dataset_id` and
    `holdout is None`, per model and in total. Also record `tunings_on_dataset`.
  - State both in the bias note: "... among n trials in this tuning; N distinct research runs of <model> (M of all
    models) exist on this dataset, so the effective search is at least N".
  - Optionally, put the validated `candidates` in the id body in place of the raw `grid` (keep `grid` in the record
    outside the hash), so that equivalent grids are one tuning. This changes the lead's id body, so it is the lead's
    call.

### M3 LOW, CONFIRMED: a non-finite objective value is selectable and beats every finite candidate
`tuning.py:156` (`value = model.get(objective)`), `:205-208` (strict `<` / `>`).
- Probe (`out_edges.txt`, `nan` part): `models.fit_predict` was monkeypatched to return NaN probabilities for
  `max_depth=2`. Trials: `[('COMPLETED', nan), ('COMPLETED', 0.2560)]`, and the **selected candidate is 0 (NaN)**.
  The first NaN becomes `best`, and every later comparison with NaN is False. The NaN is also stored in the result
  record.
- The real models are unlikely to produce NaN, but the selection rule should not depend on that.
- Smallest fix: in `_trial`, set `value = None` unless `isinstance(v, (int, float)) and math.isfinite(v)`, with
  `unavailable_reason = f"{objective} is not finite"`.

### M4 LOW, CONFIRMED: the holdout invariant is an `assert`, so `python -O` stores a false "never examined" result permanently
`tuning.py:202`.
- Probe (`out_edges.txt`, run with `-O`): `W.run` was monkeypatched to examine the holdout. The result was **stored**
  as COMPLETED with `holdout_looks_before 0, after 1`. There was no warning note, `selection_rule` still says "the
  holdout is never examined", the trial run has a holdout plan, and a repeat returns this result unchanged (append-only,
  so the record stays).
- Reachability today: `tune()` hard-codes `examine_holdout=False`, so this needs a code change or a monkeypatch.
  `egxlab.exe` does not run with `-O`. Hence LOW. It is still a safeguard that silently disappears.
- Smallest fix: `if looks_after != looks_before or any(s.get(W.MLRun, t["run_id"]).holdout for t in trials): raise
  AssertionError("tuning must never examine the holdout")`. An explicit raise survives `-O`, and the existing test
  (`pytest.raises(AssertionError, match="holdout")`) stays valid.

### M5 LOW, CONFIRMED (heuristic, node probe) / PLAUSIBLE (in the browser): the GUI refuses decimals for two LightGBM float parameters
`web/src/terminal/panels/ml.tsx:372-377` (`whole = Number.isInteger(Number(p.default))`). The new form copies this
from the existing RunForm, `ml.tsx:292-295`.
- The server sends `colsample_bytree` and `reg_lambda` defaults as `1.0`, which JavaScript parses as `1`, an integer
  (`out_gui_whole.txt`).
  - "0.6, 0.8" for `colsample_bytree` is refused with "enter a whole number from 0.5 to 1". The only value the form
    accepts for it is 1, so the GUI cannot tune it.
  - The same applies to `reg_lambda` (0 to 100, whole numbers only).
  - The API and `tuning.candidates` accept these decimals (`out_edges.txt`: `colsample_bytree [0.6, 0.8]`,
    `reg_lambda [0.5, 2.5]` -> 4 candidates).
- This is a remainder of finding N3 of the 6efed4a review.
- Smallest fix: send the JSON-schema type with each catalogue parameter and use `p.type === "integer"` in both forms.
  Add the type in `app.ml_overview` (for example from `M.CATALOGUE[mid]["params"].model_json_schema()`), **not** in
  `models.py` or `workbench.py`. Those two files are in `code_sha256`, so editing them would change every run_id.

### M6 LOW, CONFIRMED (mutation): four behaviours are untested
Mutation table below. Survivors:
- `tie_gt_ge`: the tie rule for the "higher" direction (auc) can become `>=` (last tied candidate wins). Every test
  stays green, because the tie test uses brier only.
- `note_scored`: the bias note can count only the scored trials (hiding failed ones). Green, because the PARTIAL test
  does not check the note's count.
- `bool_ok`: the Python-level bool refusal can be removed. Green. `True` then validates as `1`. The HTTP path is still
  protected by `StrictInt`, and the API test kills its own variant.
- `last_res`: a repeat after r1 PARTIAL and r2 COMPLETED can return r1. Green, because no test repeats after a
  completed retry.
- Smallest fix:
  - Add `objective="auc"` to the sqrt/log2 tie test.
  - Assert `"among 2 trials"` in the PARTIAL test's notes.
  - Add `refused("numbers or strings", grid={"max_depth": [True]})`.
  - In the PARTIAL test, add a third `tune` call that asserts `(res3 == res2, new3 is False)` and unchanged counts.

### INFO
- I1: `failed_ok` is an equivalent mutant. A FAILED trial always has `objective_value None` (`tuning.py:156`), so the
  status filter at `:203` is redundant but harmless.
- I2: a PARTIAL tuning answers `ok: false` with an empty `effect`, although run and tuning records were written
  (`app.py`, `ml_tune`). This is consistent with `ml-run` FAILED, but the message reads as a refusal. Consider
  `ok=True`, with the status shown.
- I3: `candidates()` accepts numeric strings (`"20"` -> 20) and tuples. The dedup on validated params handles them
  correctly, and the id split is covered in M2.
- I4: the GUI marks the selected row with a "good"-tone dot. With the bias note visible this is acceptable, but a
  neutral marker would avoid suggesting quality.

## Claims

| Claim | Verdict | Evidence |
|---|---|---|
| T1 Leakage: no trial has a holdout plan, looks unchanged, scored rows `label_end < holdout_start`, selection only on pooled research | **PARTLY** | Within one dataset: CONFIRMED by the tests, and by a probe that flips every label with `label_end >= holdout_start` (504 rows) and randomises every feature on or after `holdout_start`. All trial brier/auc values and both selections are bit-identical to the clean home (`out_main.txt`). Across datasets on the same bars: NOT holding (M1). The `assert` is stripped under `-O` (M4, LOW). |
| T2 Selection statistics | **PARTLY** | Objective and direction are in the id body (`tuning.py:180-187`; a different `n_folds` gives a new id, tested). Tie to the earliest: CONFIRMED for "lower" (mutant killed); "higher" is correct by reading but untested (M6). Failed trials are counted and never selected: CONFIRMED. The bias note is accurate per tuning, but repeated tunings hide the search size (M2; 24 runs vs "6"/"12"). A NaN objective is selectable (M3). |
| T3 Bounds and refusals before anything is recorded or fitted | **CONFIRMED** | Tests, plus probes: NaN, Infinity, `null`, `"seed "`, an unknown key and `n_folds 3.0` via HTTP are refused with zero records (`out_edges.txt`). Exact caps (4 keys, 6 values, 12 candidates) are accepted and one more is refused (mutants killed). Real mode is refused before the lock (test). Same `_ml`/`_with_writer` path as `ml-run` (read). |
| T4 Idempotence and append-only | **CONFIRMED** (one test gap) | COMPLETED repeat: no new records (test). PARTIAL repeat: retries only the failed run, appends r2, r1 unchanged (test; mutants `partial_done`, `number_1`, `status_all` killed). Diff of workbench/models/dataset is empty, and `code_sha256` excludes tuning.py. `created_at` is read before `put`, so a repeat never conflicts under the writer lock (`tune` has no other caller; grep). Gap: repeat after PARTIAL then COMPLETED is untested (M6). |
| T5 Tests test what they claim | **PARTLY** | Baseline 25 passed on both copies. 26 mutants: 21 killed, 1 equivalent, 4 non-equivalent survivors (M6). |
| T6 GUI/API | **PARTLY** (PLAUSIBLE, vitest not run) | Read: the body has only `dataset_id, model_id, grid, n_folds, min_train_rows, objective` (MlTuneBody; the test asserts `toStrictEqual`). Seed is filtered from the form. Notes are rendered verbatim as `<Note>`. `DEMO_NOTE` ("DEMO research only ... NOT VALIDATED") heads the panel. No claim of validated performance. Decimal entry is broken for two LightGBM params (M5). |

## Mutation table (`tests/unit/test_ml_tuning.py`, `-x`, copy `tree_mut`, restored after each; `diff -rq src` vs repo empty afterwards)

| Mutant | Change | Result | Killing test |
|---|---|---|---|
| tie_lt_le | `<` -> `<=` (lower) | killed | test_a_tie_goes_to_the_first_candidate_in_declared_order |
| tie_gt_ge | `>` -> `>=` (higher) | **survived** | none (M6) |
| auc_lower | auc direction "lower" | killed | test_the_selection_is_...[auc-max] |
| holdout_on | `examine_holdout=True` in tune | killed | test_every_trial_is_a_stored_run_that_never_examines_the_holdout |
| failed_ok | drop COMPLETED filter in `scored` | survived (equivalent, I1) | none |
| failed_val | FAILED trial value 0.0 | killed | test_a_failing_candidate_... |
| seed_ok | seed check disabled | killed | test_refusals_happen_before_anything_is_recorded |
| cap_cand | MAX_CANDIDATES 24 | killed | test_refusals_... |
| cap_keys | MAX_KEYS 5 | killed | test_refusals_... |
| cap_vals | MAX_VALUES 7 | killed | test_refusals_... |
| partial_done | any prior result returned | killed | test_a_failing_candidate_... |
| status_all | always COMPLETED | killed | test_a_failing_candidate_... |
| no_dedup | dedup removed | killed | test_candidates_that_validate_identically_... |
| unsorted | keys in given order | killed | test_candidates_that_validate_identically_... |
| warn_gt1 | warning only if looks > 1 | killed | test_the_selection_bias_note_... |
| ntrials_sc | n_trials = scored only | killed | test_a_failing_candidate_... |
| note_scored | note counts scored only | **survived** | none (M6) |
| no_assert | assert removed | killed | test_a_holdout_look_during_tuning_would_be_caught |
| bool_ok | Python bool refusal removed | **survived** | none (M6) |
| number_1 | result always `.r1` | killed | test_a_failing_candidate_... |
| range_swap | objective_range min/max swapped | killed | test_the_selection_is_...[brier-min] |
| last_res | repeat returns `prior[0]` | **survived** | none (M6) |
| api_seed | contract seed validator removed | killed | test_the_api_refuses_bad_payloads_...[over0] |
| api_keys5 | contract grid max_length 5 | killed | test_the_api_refuses_bad_payloads_...[over5] |
| api_vals7 | contract 1..7 values | killed | test_the_api_refuses_bad_payloads_...[over4] |
| api_action | "ml-tune" removed from WRITE_ACTIONS | killed | test_the_api_runs_lists_and_details_a_tuning |

## Tool calls
29 tool calls (including writing this file and the hand-back).

## Lead disposition (2026-10-17, the session that ran the review; not part of the independent report)

Implementation: `egx-implementer` (requested model sonnet) from the lead's spec; repairs from the lead's decisions
(notes folder `ml_tuning_spec.md`, `ml_tuning_repairs.md`). Review: `egx-reviewer` (requested model opus).

| ID | Disposition |
|---|---|
| M1 MEDIUM | FIXED: other datasets whose examined holdout meets this dataset's sessions are recorded (`overlapping_examined_holdouts`) and warned; the bias note names this dataset's own holdout as the only valid evaluation while no overlapping holdout has been examined. |
| M2 MEDIUM | FIXED: `research_runs_on_dataset` (total and per model) and `tunings_on_dataset`, counted after the trials, are recorded and stated in the bias note; the tuning id hashes the validated candidates, so equivalent grids are one tuning. No multiple-testing correction is applied (stated). |
| M3 LOW | FIXED: a non-finite objective is unavailable and never selected. |
| M4 LOW | FIXED: explicit check (not `assert`) that the look count is unchanged and no trial run has a holdout plan; nothing is stored if it fails. |
| M5 LOW | FIXED: the overview carries each parameter's JSON-schema type (computed in `api/app.py`; `models.py` unchanged so run ids are unchanged); decimals accepted for `number` parameters in both the run and the tuning forms. |
| M6 LOW | FIXED: AUC tie, the note's trial count in the PARTIAL case, a boolean grid value at the Python level, and the third call after PARTIAL -> COMPLETED are tested. |
| INFO | Reported, unchanged: a PARTIAL tuning answers `ok: false` although records were written; the selected row uses a "good" tone marker. |

Lead verification: the new M1-M4 regressions fail on the reviewed (pre-repair) `tuning.py` from the reviewer's copy
(5 failed, 25 passed) and pass on the repaired file; `workbench.py`, `models.py` and `dataset.py` are unchanged (empty
diff), so existing run ids are unchanged. Focused checks on the final state: `test_ml_tuning.py`, `test_ml_workbench.py`,
`test_ml_lightgbm.py`, `test_api_ml.py`, `test_quant_review_6efed4a.py`: 75 passed; web `ml.test.tsx` 12 passed;
`tsc --noEmit` clean. Not repeated: the independent review (the repairs implement its smallest fixes and close every
finding). Residual (by design): the research folds of different datasets built on the same bars can overlap each other;
only examined holdouts are tracked.
