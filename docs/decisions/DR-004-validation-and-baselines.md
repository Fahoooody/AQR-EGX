# DR-004 Validation toolkit and baseline forecasters

Status: proposed (worker) · Code: `research/validation.py`, `research/stats.py`, `research/scoring.py`, `forecast/baselines.py`

## Methods
- **Splits** run on the sorted list of trading sessions for the whole panel (no weekday arithmetic). Label of session `t`
  spans `[t, t+h]` inclusive. `purged_walk_forward`: expanding train, test blocks after `min_train + h` sessions; a
  training label is used only if `t+h <= cutoff` (session before test start), which equals the purge. Test labels whose
  end lies beyond the data are reported as immature, not scored. `purged_kfold` (diagnostics only; trains on both sides)
  purges overlaps and embargoes `embargo` sessions after `e+h`.
- **Holdout**: `final_holdout` returns research sessions + `HoldoutGuard`; sessions only via `access(who, purpose)`, which
  logs count/who/when. Any access consumes independence.
- **Preprocessing** (`Standardizer`, `Winsorizer`) is fitted by `fit_within_train` on train rows only (deep copy per fold).
- **Resampling**: synchronized circular / stationary block bootstrap over session rows; cross-sections stay intact.
  Percentile CIs for mean and per-period Sharpe.
- **Selection diagnostics**: PSR, DSR (benchmark = expected max SR of `n_trials` null trials, using skew and non-excess
  kurtosis), PBO via CSCV (ties split: indistinguishable variants give 0.5), Hansen SPA via `arch` if installed.
- **Scoring**: pinball per quantile, q05–q95 coverage and width, approximate CRPS (midpoint rule over the reported levels;
  only comparable for identical quantile sets). `evaluate_mature` scores only forecasts whose target session
  (anchor + h calendar sessions) is `<= as_of`, and counts immature / abstained / missing / unscoreable.
- **Baselines** (PRICE target, `BASELINE`): `no_change` (q50 = anchor close only), `empirical` (own overlapping h-session
  log-return quantiles, `n_eff = floor(n/h)`), `drift_vol` (i.i.d. normal 1-session log returns → lognormal).
  Abstain on stale anchor (no close at the anchor session) or `< min_history` closes (default 120).
  Support rule: level τ is reported only if `n_eff·min(τ,1−τ) ≥ 1` (q05/q95 need `n_eff ≥ 20`, quartiles `≥ 4`, else abstain).

## Assumptions
Stationarity / weak dependence within the block length; PSR/DSR use i.i.d. scaling `sqrt(n-1)` and need an honest trial
count (every variant, including failures); CSCV assumes blocks are comparable. Baselines assume the trailing window is
representative and ignore price limits, suspensions and corporate actions unless the input series is already adjusted.

## What these diagnostics do NOT certify
- Not that a strategy is profitable after costs, fills, liquidity or settlement (trading evaluation is separate).
- Not real-world probabilities: bootstrap / PSR / DSR / PBO frequencies are conditional on their assumptions.
- Not robustness to regime change, structural breaks or data errors; a low PBO does not mean the best variant is good.
- Not point-in-time correctness of the inputs: callers must pass `bars_asof` data at the right knowledge cutoff.
- A small DSR trial count or a holdout already accessed invalidates the stated significance.
