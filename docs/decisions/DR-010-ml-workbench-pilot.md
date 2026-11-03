# DR-010 Offline research workbench pilot (DEMO data, approved models, chronological evaluation)

Status: **IMPLEMENTED and TESTED on DEMO (generated) data only** (2026-10-10). 17 tests in `tests/unit/test_ml_workbench.py`
and 11 in `tests/unit/test_api_ml.py`. The browser panel (`web/src/terminal/panels/ml.tsx`) was built separately and is not
described here. Software evidence only: nothing here is investment validation (NOT VALIDATED), and no model is approved
or eligible on real data because of it.

**Code:** `src/egxlab/research/ml/{dataset,models,workbench}.py`; API in `src/egxlab/api/app.py` and
`src/egxlab/api/contracts.py`. It reuses the store (`db/store.py`), `marketdata.bars_asof`, `contracts.content_hash` and the
controlled-action plumbing (`ui/actions._with_writer`). **Reuse review:** `docs/research/reuse_matrix_2026-10-10.md`.

## 1. Context

The owner's handoff (9 October 2026) proposed using London Strategic Edge (LSE) as a source of research tooling: local
dataset preparation, model training jobs and result views. Its first-ranked item was a small offline workbench in the
Research workspace: an approved Random Forest, a simple training-only baseline, immutable datasets and results, and an
honest chronological evaluation.

The reuse review found defects in the published Random Forest script (`random_forest_classifier.py@62c48a5`, lead-verified):
the last `horizon` rows become down labels (`:88-89`), there is one split with no purge (`:109`) and the OOB score is
reported (`:166`). The job runner starts a child process per job and stops it with `proc.kill()` (`runner.py:191,234,314-326`).
Selective integration was chosen over adopting the whole terminal.

## 2. Decision

Build a pilot that is small, offline and DEMO-only, with these properties:

1. **Reimplement, do not copy.** No LSE code is in this repository. Only the catalogue idea is borrowed.
2. **Approved models only.** A run names a model id and bounded parameters. No code, path, script, file or serialized
   model is accepted. No fitted model is persisted.
3. **Causal by construction.** Features use past sessions only. A label is used for training only once it was known at the
   fold's cutoff. Unknown outcomes are never a class.
4. **Everything dated, hashed and immutable.** Datasets, runs, attempts and results are records. Artifacts are write-once and
   hash-checked when read.
5. **Evaluation against a baseline.** Every model is scored with the training base rate on the same rows.
6. **No path to decisions.** Output feeds no report, strategy, gate, recommendation or order.

## 3. Contracts

### 3.1 `ml-dataset/1` (`dataset.py`, `workbench.build_dataset`)

- **Rows** are (security, session t). Sessions are the exchange calendar of the source: dates on which any security of the
  source has a bar. Windows are counted in those sessions, never by counting a security's own rows.
- **Features** (window t-20 to t of that security; unadjusted prices):

  | id | definition |
  |---|---|
  | `ret_1` | close(t) / close(t-1) - 1 |
  | `ret_5` | close(t) / close(t-5) - 1 |
  | `ret_20` | close(t) / close(t-20) - 1 |
  | `vol_20` | sample standard deviation (ddof 1) of the 20 daily log returns ending at t |
  | `volume_ratio_20` | volume(t) / mean volume of the 20 sessions before t |

- **Label** `up_after_h` (horizon h from 1 to 20 sessions): 1 if close(t+h) > close(t), else 0, with t+h the h-th later
  exchange session. Status per row:
  - `LABELLED`;
  - `UNLABELLED_TAIL`: t+h lies beyond the data. The outcome is unknown, so the row is never a class;
  - `EXCLUDED_<reason>`: the label window t to t+h is incomplete in one of the ways below.
- **Exclusions, with a count per reason.** `INSUFFICIENT_HISTORY`, `MISSING_SESSION_IN_WINDOW` (e.g. a suspension; gaps are
  never bridged), `NO_TRADE_IN_WINDOW` (volume 0), `CORPORATE_ACTION_IN_WINDOW`, `INVALID_VALUE`, `DUPLICATE_ROW` (two
  conflicting observations are both dropped). Label-level losses are counted as `LABEL_<status>`.
- **Corporate actions.** Prices are as traded, so a window containing an ex-date of a split, bonus issue, reverse split, cash
  dividend, rights issue or delisting is excluded. Their treatment is not modelled. A rename does not change the stable
  security id.
- **Knowledge clock.** Each row records `feature_available_at` (latest time any bar in its feature window became known) and
  each label records `label_end` and `label_available_at` (latest time any bar of t to t+h became known). The dataset is built
  from bar versions known at its `cutoff`.
- **Holdout.** The last `holdout_fraction` of labelled feature sessions, declared when the dataset is built (API range 0.1
  to 0.4; the module accepts 0.05 to 0.5) and stored as `holdout_start`.
- **Artifact and identity.** A deterministic CSV (repr floats, ISO dates, UTC times) at
  `<home>/research/ml/demo/datasets/<id>.csv`. The record holds its SHA-256, the source (observation ids, hashes of the bars
  and actions, cutoff, data end), the definitions, counts, exclusions and the code hash. The id `mld_<20 hex>` hashes rows,
  definitions, holdout start and source. A different build is a new id; the same build is found, not duplicated.
- **Bounds.** DEMO origin and DEMO home only. At most 200,000 rows.

### 3.2 `ml-models/1` (`models.py`)

| Model | Kind | What it does | Parameters (default; bounds) |
|---|---|---|---|
| `base_rate` | baseline | predicts the up-share of its training rows for every test row | none |
| `random_forest` | candidate | scikit-learn `RandomForestClassifier` on the five features | `n_estimators` (200; 10 to 300), `max_depth` (4; 1 to 12), `min_samples_leaf` (50; 5 to 500), `max_features` (`sqrt` or `log2`), `seed` (7; 0 to 2147483647) |

Fixed, not settable: `n_jobs=1`, bootstrap on, `oob_score=True`, gini criterion. Unknown parameter keys are refused. No
preprocessing is fitted (trees need none), so nothing can be fitted on test rows. The decision threshold is fixed at 0.5 for
all runs. If scikit-learn is missing the run is recorded `FAILED` with an instruction to install the `ml` extra.

### 3.3 `ml-run/1` (`workbench.py`)

Described in sections 4 and 6.

### 3.4 API (`api/app.py`, `api/contracts.py`)

| Route | Purpose |
|---|---|
| `GET /api/v1/ml` | catalogue, feature definitions, datasets (with holdout looks and run count), runs, limitations |
| `GET /api/v1/ml/runs/{run_id}` | one run: spec, attempts, latest completed result, dataset, holdout looks |
| `POST /api/v1/actions/ml-build-dataset` | settings only (`MLDatasetIn`: horizon, holdout fraction, optional data end) |
| `POST /api/v1/actions/ml-run` | `MLRunIn`: dataset id, model id, parameters, folds, minimum training rows, holdout choice |

Writes sit behind the existing checks: the application's own origin, the per-launch session token and JSON bodies. In a real
home they are refused before the writer lock is taken. A run executes in the request, in this process, under the writer lock.

## 4. Causal timing

- **At time t** a row's features use bars up to t. They are known at `feature_available_at`.
- **Fold cutoff.** The moment the first session of the test window became known (the earliest `feature_available_at` among its
  rows). The model is fitted once at the cutoff and is not refitted inside the fold. This is conservative for later test
  rows.
- **Training rows** are labelled rows before the test window whose `label_available_at` **and** `feature_available_at`
  are both at or before the cutoff. A row whose outcome was not yet known, or whose features include a bar revised after
  the cutoff, is **purged** and counted. Two runtime assertions guard this: no training row (label or features) is newer
  than the cutoff, and no training row is on or after the test window.
- **Research test rows** whose label ends on or after the holdout start are not scored (`test_label_in_holdout_rows`),
  so research scores never spend a holdout outcome.
- **No embargo is added.** An embargo protects against training labels whose windows overlap test labels. Here a training
  label is used only if it was fully known at the cutoff, and a test row's own outcome (after its session) is never known at
  the cutoff. A training label window may end on or just before the first test session, and so may share a past bar with a
  test feature window. That shares information already known at the cutoff, not a future one. Two limits remain, and the
  results page states both. Overlapping labels inside the training set are correlated. The rule is only as good as
  `label_available_at`, which is on the dataset's own clock (`available_at`).

## 5. Evaluation

- **Folds** are fixed before any fit and recorded with their cutoffs. The labelled research sessions (before the holdout) are
  cut into `n_folds + 1` consecutive blocks (2 to 8 folds, default 4). The first block is only ever training. Fold k tests
  block k. The expanding training window is everything earlier that was known at the cutoff. There must be at least five
  labelled research sessions per block.
- **Skipped folds** are reported with a reason: `INSUFFICIENT_TRAINING_ROWS` (minimum 50 to 5000, default 200),
  `SINGLE_CLASS_TRAINING`, `EMPTY_TEST_WINDOW`. Test rows that are unlabelled are counted as `test_unscored_rows`.
- **Holdout.** Evaluated only when a run asks (`examine_holdout`). It trains on everything before it that was known at its
  cutoff. Every attempt of a run that examines the holdout counts as a look on the dataset, including failed and interrupted
  ones. The count is shown with the dataset, together with the number of runs on it (a multiple-testing warning, not a
  correction). A holdout that has been examined is no longer untouched.
- **Metrics**, per fold and pooled over the research folds (and separately for the holdout). The model and the baseline are
  scored on the same rows:

  | Metric | Definition |
  |---|---|
  | accuracy | share of rows where (p >= 0.5) equals the outcome |
  | Brier | mean of (p - y)^2 |
  | log loss | mean negative log-likelihood; unavailable if a probability of exactly 0 or 1 was wrong |
  | AUC | rank-based (average ranks for ties); unavailable if only one class is present |
  | Brier skill | 1 - Brier(model) / Brier(baseline); unavailable if the baseline Brier is zero |

  An unavailable metric is `null` with its reason. It is never filled with a number.
- **OOB accuracy** is a diagnostic only. OOB rows are not later in time than the trees that score them, so it is not
  chronological out-of-sample evidence.
- **Probabilities** from the forest are raw ensemble outputs, not calibrated. No calibration is fitted.
- **Predictions** are saved per attempt as a CSV artifact (SHA-256 recorded): set, fold, security, session, label end, outcome,
  model and baseline probability.
- **Pilot smoke run** (DEMO data, a lead observation): the Random Forest's Brier skill was about -0.02 against the base rate,
  that is, slightly worse than the baseline. That is expected on generated random-walk prices. It is a software check, not a
  performance result.

## 6. Identity, immutability and failure states

- **`run_id`** (`mlr_<20 hex>`) hashes: the dataset id and rows hash, the model id and full parameters, the threshold and
  minimum training rows, the fold plan with its cutoffs, the holdout choice, and the implementation (source hash of the
  four workbench files with line endings normalised, the Python version, and the numpy, pandas and scikit-learn versions).
  A change to code or library therefore gives a new run id. A completed run is never recomputed; asking again returns it.
- **Attempts and results.** Each execution is an `MLRunAttempt`, written before the fit starts. It ends with an `MLRunResult`
  with status `COMPLETED` or `FAILED` (error text kept, bounded to 500 characters). A failure is recorded, never hidden, and a
  later request makes a new attempt.
- **INTERRUPTED is derived**, not stored: an attempt with no result that is older than 900 seconds or has been superseded
  by a later attempt. Otherwise it is `IN_PROGRESS`.
- **Artifacts** are written once (temp file, then rename). An existing artifact must hold exactly the same bytes, else
  `ARTIFACT_CONFLICT`. Reading re-checks the SHA-256 (`ARTIFACT_MODIFIED`, `ARTIFACT_MISSING`). Paths cannot leave the
  workbench folder.
- **No cancellation is offered, and no child process exists.** A run executes in the request thread. A crash leaves an
  attempt with no result, which is later reported as INTERRUPTED. This is deliberate: the LSE approach (a process per job,
  killed with `proc.kill()`) would need process-tree cancellation on Windows and is not a sandbox.

## 7. Boundaries

- **DEMO only.** Datasets are built only from DEMO bars of a DEMO home. In a real home the actions are refused and the page
  shows the refusal. No real data was fitted.
- **Nothing feeds decisions.** Not the daily report, a strategy, an admission gate, a recommendation or an order. No cost,
  liquidity or position-size model is applied.
- **Predictive evaluation is not strategy validation.** A direction probability is not an expected price, a return
  forecast, a risk level or an instruction. Accuracy, Brier or AUC cannot be turned into a Sharpe ratio or a deflated Sharpe
  ratio, and none is computed. A strategy needs the existing registry, gates, prospective record and the continuous replay
  (DR-009).
- **Comparisons overstate.** Folds reuse one dataset; the best of many settings looks better than it is. The page shows the
  number of variations beside the dataset.

## 8. Dependency

- Optional extra `ml = ["scikit-learn>=1.9,<2"]` in `pyproject.toml`. The core install is unchanged.
- `uv.lock` already pinned scikit-learn 1.9.1 (through mlflow and skops in other extras), joblib 1.6.0, threadpoolctl 3.7.0
  and cloudpickle 3.1.2. The lock gained metadata only.
- Installed into the project environment hash-checked, with `--no-deps`. numpy 2.5.3 and scipy 1.18.1 were not changed.
  `uv pip check` is clean.
- Licences: `docs/REUSE_AND_LICENCES.md`.

## 9. What is not done

- No real-data run, and no contract that makes any real dataset eligible.
- No artifact or policy binding. A fitted model cannot reach a report; that needs a later contract binding its training data,
  cutoff, code and artifact to an approved decision policy, plus prospective validation.
- No other model family, no calibration, no feature selection, no tuning loop, no neural network.
- No cancellation, queue or background execution.
- No corporate-action adjustment, no costs, no multiple-testing correction.
- No macro, news, calendar, screener, shipping or agent features.
- No Backtrader run and no TradingAgents adaptation (plans only).

## 9a. Browser panel and independent review (added 2026-10-10)

- **Panel:** "ML workbench" (`web/src/terminal/panels/ml.tsx`) in the Research workspace, added through "Add panel".
  - The default layouts are unchanged.
  - The forms send only the documented keys, and model ids and parameters come only from the server catalogue.
  - A null metric reads "unavailable" with its reason. OOB accuracy is labelled diagnostic only.
  - The run detail shows `artifact_check`.
- **Independent review** (Sonnet, read-only, per the owner's model routing; leakage and statistics decided by the Opus
  lead):
  1. MEDIUM, repaired: the dataset dropped its last session, because a UTC cutoff was compared as text with stored
     local-offset (Africa/Cairo) times in `bars_asof`. The builder now uses the latest versions directly. The shared
     comparison in `marketdata.bars_asof` was repaired separately on 2026-10-10: knowledge times are compared as
     instants (`docs/evidence/bars_asof_instants_2026-10-10/`). The builder keeps its direct use of the latest
     versions.
  2. MEDIUM (leakage), repaired: training checked only the label time. A later revision of a feature-window bar let
     rows whose features were unknown at the cutoff into training. Both times are now required.
  3. LOW (leakage), repaired in part:
     - research test rows whose label ended inside the holdout spent holdout outcomes; they are now excluded and counted;
     - a training label ending exactly at the first test session is kept, because that close is known at the cutoff;
     - the limitation text was reworded.
  4. LOW, repaired: the request models accepted loose JSON types (`true` as 1, `"yes"` as true). They are now strict.
  5. LOW, repaired: holdout fractions that differ only slightly shared one dataset id. The fraction is now bound.
  6. LOW, repaired: the predictions artifact was never re-hashed. The run detail now reports `artifact_check`.
  7. Documented, not changed:
     - unscored rows around halts, gaps and actions;
     - a run longer than 15 minutes shows as INTERRUPTED while it still runs;
     - `dataset_id` binds the rows and definitions, not the code hash (`run_id` binds the code);
     - in the run list, the reason for an unavailable metric is in a tooltip only.
- **Reversal checks:** `docs/evidence/ml_workbench_pilot/`.

## 10. Next steps, ranked

1. **Next highest-value task: run the workbench on admitted real close-only data.** Precondition, not done: an eligible real
   dataset contract (which securities, which fields, which knowledge clock), an artifact and policy binding, and
   prospective validation, all defined first. Real mode stays refused until then. The Egyptian macro catalogue is a separate
   input (item 2), not a precondition of this item.
2. **Global and Egyptian macro context,** after the Egyptian catalogue works. Antigravity owns collection; its export must be
   reviewed and admitted first. Import rules: `docs/research/macro_import_contract.md`. Series enter models only with
   defensible release and vintage evidence.
3. **Correlation, PCA, GARCH and regime panels** on session calendars and fitting cutoffs. Sources:
   `lse_terminal/engine/quant_fit.py@62c48a5` (`fit_garch`, `fit_hmm2`, `fit_var`) and
   `lse_terminal/ml/scripts/risk_analysis/garch_volatility.py@62c48a5`; ours: `research/regimes.py`. Label in-sample fits as
   such.
4. **EGX screening, news and calendar** with eligible fields and known availability times. LSE sources:
   `server.py:723,1084@62c48a5` (route lines only). The keyword sentiment script is not a basis (it falls back to synthetic
   headlines).
5. **More model families** after the pilot contract has held up (the other `catalog.py` entries). Each addition: bounded
   parameters, one causal review, and every tried specification counted.
6. **Bounded TradingAgents-based evidence and report adaptation,** with measured usage against the existing roles
   (`agents/roles.py`, `agents/providers.py`, `research/evidence.py`). Pandas conflict, no Egyptian benchmark and
   contamination of historical agent runs are the known issues (handoff notes, not re-read).
7. **Backtrader indicator reuse and isolated reference comparisons,** then a broker-adapter decision.
   Plan: `docs/research/backtrader_comparison_plan.md` (not run). Licence consequence (GPLv3-or-later) to be decided first.
8. **Shipping, reinforcement learning and derivatives** only when data and a stated hypothesis exist.

## 11. Bounded tuning (2026-10-17)

This section supersedes the "no tuning loop" item of section 9 (the other items there stand). Code: `research/ml/tuning.py`;
the single-run code (`run_spec`, `_window`, `_evaluate`, `metrics`) is unchanged.

- **Declared before any fit:** one model (`random_forest` or `lightgbm`; `base_rate` is the baseline and is refused), a grid of
  catalogue parameters, an objective (`brier` or `log_loss`, lower is better; `auc`, higher is better), the folds and the
  minimum training rows. `seed` is refused in a grid (tuning over seeds mines noise). Caps: 4 parameters, 6 values each, 12
  candidates (the cartesian product). Each candidate is the model's defaults updated by the combination and checked with
  `models.validate_params` before anything runs; candidates that validate identically are kept once, in declared order
  (parameters sorted by name, values as given).
- **Training only:** every candidate is an ordinary `workbench.run(..., examine_holdout=False)`, so each trial keeps the run's
  folds, attempts, results and predictions artifact. Tuning never examines the holdout; the dataset's holdout look count is
  recorded before and after and asserted equal. The score is the run's pooled research (pre-holdout) value of the objective.
- **Selection:** the earliest candidate with the best objective among the COMPLETED trials that have a value. A FAILED trial
  counts in `n_trials`, is never selected, and makes the result PARTIAL. If no trial has a value, nothing is selected and the
  result says why.
- **Records (append-only):** `MLTuning` (`mlt_<hash>`; the grid, the validated candidates, the settings, the objective and
  direction, the selection rule and the implementation hashes including `tuning.py`) and numbered `MLTuningResult`
  (`<tuning_id>.r<n>`: the trials with run and result ids, status, objective value, folds evaluated and reason when
  unavailable; the selected candidate with its research comparison against the baseline; the objective range; the holdout
  looks before and after; the notes). A repeat returns a COMPLETED latest result unchanged (no new run, attempt or result);
  after a PARTIAL one it re-runs (completed runs are reused, failed ones retried) and appends the next result.
- **Selection bias, stated with every result:** the selected candidate's research score is optimistically biased by selection
  among the trials; no multiple-testing correction is applied; an unbiased estimate needs the holdout, which tuning never
  examines. Evaluating the selected parameters with an explicit holdout run is a holdout look and is counted. When the holdout
  had been examined before the tuning, the result carries a warning that it is no longer an untouched test for this selection.
- **API:** `POST /api/v1/actions/ml-tune` (`MLTuneIn`; same origin, token, writer lock and DEMO-only refusal as `ml-run`),
  `GET /api/v1/ml` gains `tunings`, `GET /api/v1/ml/tunings/{tuning_id}` returns the spec and all results. The browser panel
  has a "Bounded tuning" section built from the server catalogue (no seed input) with a trials table and the notes verbatim.
- **Boundary unchanged:** DEMO data in a DEMO home only; no result feeds a report, strategy, gate, recommendation or order.
  Investment validation: NOT VALIDATED.

### 11.1 Repairs after the independent review (2026-10-17)

- **Overlapping datasets:** holdout looks are counted per dataset id, but several datasets can be built from the same DEMO
  bars. Before the trials, `tune` lists every other dataset whose holdout was examined (looks > 0) and whose holdout window
  (`holdout_start` to `data_end`) meets this dataset's sessions. They are recorded in `overlapping_examined_holdouts`
  (dataset id, holdout start, data end, looks) and the result carries a warning that neither holdout is an untouched test for
  this selection. The bias note names the only valid holdout evaluation: an explicit holdout run on this dataset while no
  overlapping dataset's holdout has been examined.
- **Search size:** the bias note states the trials of this tuning, and also the number of research runs (no holdout) of the
  model and of all models, and the number of tunings, on the dataset, counted after the trials (recorded as
  `research_runs_on_dataset` and `tunings_on_dataset`). Every one of them is a look at the same research folds; no
  correction is applied. The tuning id hashes the validated candidates, not the raw grid (the grid is kept on the record), so
  equivalent grids (`[10]`, `[10.0]`, `["10"]`, `[10, 10]`) are one tuning.
- **Non-finite scores:** a NaN or infinite objective is unavailable ("not finite") and is never selected.
- **Holdout invariant:** an explicit check (not an `assert`, which `python -O` removes) raises if the holdout look count
  changed or any trial run has a holdout plan; no result is stored in that case.
- **API/GUI:** the overview adds each catalogue parameter's JSON-schema type (`integer`, `number`, `string`), computed in
  `api/app.py` (`models.py` stays unchanged); the browser accepts decimals for `number` parameters in both the run and the
  tuning forms.

## 12. Amendment 2026-11-03: shared holdout looks and research exposure (T-039, T-042)

This section is appended; no earlier text is changed. Where section 5 says a look "counts as a look on the dataset" and
section 11 says holdout looks are "counted per dataset id", the current behaviour is the following.

- **Holdout looks are overlap-aware (T-039).** `own_holdout_looks` is the number of attempts that evaluated this dataset's
  holdout. `holdout_looks` ("shared") is the own count plus the own counts of every other dataset of the same origin whose
  holdout sessions (`holdout_start .. data_end`) overlap this one. Looks are shared by overlapping sessions, not by dataset id.
  Tuning keeps comparing own counts (its invariant) and still lists examined overlapping holdouts. A holdout run stores
  `warnings` in its result: that it counted as a look, earlier own looks, and overlapping examined holdouts. `ml-run/2`.
- **Research exposure is recorded (T-042).** A research run or tuning on dataset B scores sessions (its folds' test
  sessions). Where those lie inside dataset A's holdout window, A's holdout has been exposed to research even though nobody ran
  it. This is recorded separately from looks: it is computed on read from the stored runs (no new saved record) and shown in
  A's overview row and run detail as `research_exposure` (exposing dataset, distinct session count, run ids, tuning ids), in a
  tuning result's notes, in the `ml-run` / `ml-tune` action messages, and as a warning on a later holdout run on A. It is not
  added to `holdout_looks`. Warning only: a holdout is never blocked. A research run that has no completed result is counted
  by its planned fold windows, an upper bound.
- **Labels.** The API calls the two look counts `holdout_looks_shared` (overlap-aware; `holdout_looks` keeps this value) and
  `holdout_looks_own` (this dataset only); a tuning result's saved `holdout_looks_before/after` are own counts and are also
  returned as `holdout_looks_own_before/after`.
- Purge and embargo are unchanged (the embargo default, B-3, remains an owner decision). The browser panel does not yet render
  `warnings` or `research_exposure`; that needs a frontend task.
