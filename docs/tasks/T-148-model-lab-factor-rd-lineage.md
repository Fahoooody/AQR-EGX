# T-148 — Phase 6: sealed walk-forward model lab, sandboxed factor R&D, Hamilton/DVC/MLflow lineage

Status: DONE (on task/T-148; not integrated, not pushed). All results are RESEARCH_ONLY.
Writer: Claude Code / claude-opus-5-5 (lead), since 2026-12-02 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-148 (task/T-148b merged, d4b0bf9)
Branch: task/T-148
Base: task/T-145 6643115
Resources: research venv (lightgbm, catboost, chronos-forecasting 2.3.2, timesfm 3.0.2, torch CPU, mlflow 3.18,
sf-hamilton 1.90, dvc 3.67); canonical snapshot `lakehouse_v2/derived/research_snapshot_20261202T060342691631Z`
(sha256 e51e63d1…c250).

## What was built

- B15 (Sonnet, 120a801, 375af66) `research/model_lab.py` + CLI `egxlab research model-lab`: sealed predict-then-score
  (predictions hashed before labels are read), append-only trials registry, baselines (zero, historical mean, momentum,
  reversal), LightGBM/CatBoost grids (every grid point a trial) on rolling 60 origins with purge + embargo, zero-shot
  Chronos-Bolt small and TimesFM 2.5-200M (pinned by hub revision + file sha256 under `outputs/models/*/MODEL_MANIFEST.json`,
  loaded offline), IC/rank IC with NW t, Q5−Q1, DSR (n_trials = registry count), PBO, MCS, SPA; MLflow file store.
  Gemini re-ranker: documented hook only (paid key → not called). Kronos: GitHub-only code → skipped. Qlib: not installed.
- B16 (Sonnet, 0d1d369) `research/factor_rd.py` + `factor_rd_worker.py`: whitelisted expression grammar with a
  hand-written AST interpreter (no eval, no imports), deterministic seeded proposer, isolated timed subprocess (`-I`,
  stripped env, process-tree kill), every trial logged, one OOS look per accepted candidate, DSR and PBO.
  `research/sandbox.py` left disabled (its safety conditions are not met on Windows; `test_candidate_isolation.py`).
  `research/lineage.py`: Hamilton DAG over the B8 characteristics (identical output, tested), DVC `--no-scm` inside the
  lakehouse home (snapshot md5 `735d5b3db1df29e5d8d6d78439a7b7da.dir`, sidecar `<snapshot>/lineage/dvc.json`; the snapshot
  manifest is immutable and was not edited), MLflow `log_run`.

## Results (canonical snapshot)

Model lab (50 most liquid names per origin, 217 monthly origins from 2008; 42 trials): best rank IC TimesFM at 5 days
(IC 0.054, NW t 4.2, rank IC 0.045, Q5−Q1 Sharpe 1.01, DSR 0.51); CatBoost at 1 day (rank IC 0.029, DSR 0.16). No model
beats the zero forecast on MSE (SPA consistent p 0.74 / 0.97 / 0.58 at 1/5/20 days); GBMs negative at 5 and 20 days;
PBO 0.36 / 0.001 / 0.03. The 2023-10.. sub-period has 28 origins only. The TimesFM short-horizon IC may reflect stale
prices / autocorrelation in thin names (untested hypothesis), not an edge.

Factor R&D (seed 148, 200 proposals per tier): tier B 8 accepted of 200 (PBO 0.057, best DSR 0.002), tier C 4 of 200
(PBO 0.643). Accepted expressions collapse to 3–4 distinct signals, mostly short-term reversal. No factor survives
deflation.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-12-02 10:51 | PASS | `d4b0bf91` | model_lab, factor_rd, lineage, egx_factors, invariants candidate_isolation | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-148/runs/20261202T105150677Z_27d4c0_d4b0bf91/stamp.json>) |
| 2026-12-02 10:49 | PASS | `375af661` | test_model_lab.py | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-148/runs/20261202T104907459Z_4e3794_375af661/stamp.json>) |
| 2026-12-02 10:04 | PASS | `0d1d3699` (task/T-148b) | factor_rd + lineage + candidate_isolation (42) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-148/runs/20261202T100418938Z_b533c5_0d1d3699/stamp.json>) |
| 2026-12-02 09:41 | PASS | `0d1d3699` | factor R&D real run (both tiers) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-148/runs/20261202T094104386Z_b2f7fb_0d1d3699/stamp.json>) |

The model-lab real run (`<snapshot>/model_lab/20261202T094445770912Z/`, ~55 min) is reported by the worker but has no
verify stamp listed; its manifest records the code commit and snapshot hash. Treat it as reported, not stamped.

## Limitations

- Universe capped to 50 liquid names (TimesFM CPU time); no delisting returns (survivorship bias); MCS/SPA need ≥ 20
  origins; the factor grammar admits scale-equivalent expressions (conservative for DSR).

## Next action

Merge into task/T-150 and compile the paper (B17).
