"""Dependence-aware resampling and multiple-testing diagnostics.

Units: every Sharpe ratio here is **per period** (per session for daily data), not
annualised, computed as ``mean / std(ddof=1)``. Annualise only for display.

None of these functions turns a simulated frequency into a real-world probability:
they quantify sampling uncertainty *under their stated assumptions*.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations
from typing import Callable, Literal

import numpy as np
import pandas as pd
from scipy import stats as sps

EULER_GAMMA = 0.5772156649015329


# ------------------------------------------------------------------ bootstrap
def block_bootstrap_indices(n: int, block_len: float, n_boot: int, method: Literal["stationary", "circular"] = "stationary",
                            seed: int | None = 0) -> np.ndarray:
    """Session indices (``n_boot x n``) for a circular or stationary block bootstrap.

    Question: which resampled session orderings preserve short-range serial dependence?
    Assumptions: the series is (weakly) stationary and dependence decays within roughly
    ``block_len`` sessions. ``circular``: fixed-length blocks with wrap-around (Politis &
    Romano 1992). ``stationary``: geometric block lengths with mean ``block_len``
    (Politis & Romano 1994), which makes the resampled series stationary.
    """
    if n < 1 or n_boot < 1 or block_len < 1:
        raise ValueError("n, n_boot >= 1 and block_len >= 1 required")
    rng = np.random.default_rng(seed)
    out = np.empty((n_boot, n), dtype=np.int64)
    if method == "circular":
        L = int(round(block_len))
        n_blocks = -(-n // L)
        starts = rng.integers(0, n, size=(n_boot, n_blocks))
        idx = (starts[:, :, None] + np.arange(L)[None, None, :]) % n
        out[:] = idx.reshape(n_boot, -1)[:, :n]
    elif method == "stationary":
        p = 1.0 / float(block_len)
        new_block = rng.random((n_boot, n)) < p
        new_block[:, 0] = True
        fresh = rng.integers(0, n, size=(n_boot, n))
        t = np.arange(n)
        last_start = np.maximum.accumulate(np.where(new_block, t[None, :], 0), axis=1)
        start_val = np.take_along_axis(fresh, last_start, axis=1)
        out[:] = (start_val + (t[None, :] - last_start)) % n
    else:
        raise ValueError("method must be 'stationary' or 'circular'")
    return out


def synchronized_block_bootstrap(panel: pd.DataFrame | np.ndarray, block_len: float, n_boot: int,
                                 method: Literal["stationary", "circular"] = "stationary", seed: int | None = 0
                                 ) -> tuple[np.ndarray, np.ndarray]:
    """Resample whole session rows of a ``sessions x stocks`` return panel jointly.

    Question: what is the sampling distribution of a panel statistic when returns are
    serially dependent *and* cross-sectionally correlated?
    Assumptions: rows (sessions) are drawn in blocks (see :func:`block_bootstrap_indices`);
    every resampled row is an intact original cross-section, so contemporaneous
    correlation, missing-bar patterns (NaN stays NaN) and market-wide shocks are kept.
    Block wrap-around joins the end of the sample to its start (circular), which is an
    approximation. Not valid under structural breaks / regime shifts in the sample.

    Returns ``(samples, idx)`` with ``samples.shape == (n_boot, T, N)`` and ``idx`` the
    resampled session indices (``n_boot x T``).
    """
    arr = panel.to_numpy(dtype=float) if isinstance(panel, pd.DataFrame) else np.asarray(panel, dtype=float)
    if arr.ndim != 2:
        raise ValueError("panel must be 2-D (sessions x stocks)")
    idx = block_bootstrap_indices(arr.shape[0], block_len, n_boot, method, seed)
    return arr[idx], idx


def sharpe_ratio(r, axis: int = 0) -> np.ndarray | float:
    """Per-period Sharpe ``mean / std(ddof=1)`` (no risk-free adjustment; pass excess returns)."""
    r = np.asarray(r, dtype=float)
    return np.nanmean(r, axis=axis) / np.nanstd(r, axis=axis, ddof=1)


@dataclass(frozen=True)
class BootstrapCI:
    estimate: float | np.ndarray
    lower: float | np.ndarray
    upper: float | np.ndarray
    level: float
    n_boot: int
    block_len: float
    method: str


def bootstrap_ci(returns, stat: Literal["mean", "sharpe"] | Callable = "mean", *, block_len: float = 10, n_boot: int = 2000,
                 level: float = 0.90, method: Literal["stationary", "circular"] = "stationary",
                 seed: int | None = 0) -> BootstrapCI:
    """Percentile block-bootstrap confidence interval for the mean or Sharpe.

    Question: how uncertain is the sample mean / Sharpe given serial dependence?
    Assumptions: as :func:`synchronized_block_bootstrap`; ``returns`` is 1-D (one series)
    or 2-D (sessions x series, resampled synchronously and the statistic computed per
    column). A callable ``stat`` receives an array ``(..., T, N)`` and must reduce
    axis -2. Percentile intervals can under-cover in small samples and for Sharpe with
    heavy tails; treat as indicative, not as a certification.
    """
    r = np.asarray(returns, dtype=float)
    one_d = r.ndim == 1
    panel = r[:, None] if one_d else r
    f = {"mean": lambda x: np.nanmean(x, axis=-2), "sharpe": lambda x: sharpe_ratio(x, axis=-2)}.get(stat, stat) \
        if isinstance(stat, str) else stat
    idx = block_bootstrap_indices(panel.shape[0], block_len, n_boot, method, seed)
    # chunked so a large panel is never materialised n_boot times at once
    boot = np.concatenate([np.asarray(f(panel[idx[i:i + 64]])) for i in range(0, n_boot, 64)])   # (n_boot, N)
    est = np.asarray(f(panel[None]))[0]
    a = (1 - level) / 2
    lo, hi = np.nanquantile(boot, a, axis=0), np.nanquantile(boot, 1 - a, axis=0)
    if one_d:
        est, lo, hi = float(est[0]), float(lo[0]), float(hi[0])
    return BootstrapCI(est, lo, hi, level, n_boot, block_len, method)


# ------------------------------------------------------------------ PSR / DSR
def probabilistic_sharpe_ratio(sr: float, n_obs: int, skew: float = 0.0, kurtosis: float = 3.0,
                               sr_benchmark: float = 0.0) -> float:
    """PSR (Bailey & Lopez de Prado 2012): P[true SR > ``sr_benchmark``].

    ``PSR = Phi( (SR - SR*) * sqrt(n-1) / sqrt(1 - g3*SR + (g4-1)/4 * SR^2) )`` with
    ``g3`` skewness and ``g4`` *non-excess* kurtosis (normal = 3), SR per period.
    Assumptions: returns are stationary and serially independent (the sqrt(n-1) scaling
    ignores autocorrelation - with dependent returns use an effective n); the asymptotic
    normal approximation of the SR estimator holds. It is a statement about estimation
    error, not about future performance.
    """
    if n_obs < 2:
        raise ValueError("n_obs >= 2 required")
    var_term = 1.0 - skew * sr + (kurtosis - 1.0) / 4.0 * sr * sr
    if var_term <= 0:
        raise ValueError("non-positive SR variance term; moments inconsistent with SR")
    z = (sr - sr_benchmark) * math.sqrt(n_obs - 1) / math.sqrt(var_term)
    return float(sps.norm.cdf(z))


def expected_max_sharpe(n_trials: int, var_trial_sharpes: float) -> float:
    """Expected maximum SR among ``n_trials`` *independent* zero-skill trials.

    ``E[max] ~= sqrt(V) * ((1-gamma) * Phi^-1(1 - 1/N) + gamma * Phi^-1(1 - 1/(N e)))``
    (False Strategy Theorem; gamma = Euler-Mascheroni). ``V`` is the cross-trial variance
    of the per-period SR estimates. Assumption: trials are independent; with correlated
    trials use an effective number of trials (clusters), never fewer than credible.
    Returns 0 for ``n_trials == 1``.
    """
    if n_trials < 1 or var_trial_sharpes < 0:
        raise ValueError("n_trials >= 1 and var >= 0 required")
    if n_trials == 1:
        return 0.0
    g = EULER_GAMMA
    return math.sqrt(var_trial_sharpes) * ((1 - g) * sps.norm.ppf(1 - 1 / n_trials)
                                           + g * sps.norm.ppf(1 - 1 / (n_trials * math.e)))


@dataclass(frozen=True)
class DSRResult:
    dsr: float
    sr: float
    sr0: float                 # deflation benchmark = expected max SR under the null
    n_obs: int
    n_trials: int
    var_trial_sharpes: float
    skew: float
    kurtosis: float


def deflated_sharpe_ratio(sr: float, n_obs: int, n_trials: int, var_trial_sharpes: float, skew: float = 0.0,
                          kurtosis: float = 3.0) -> DSRResult:
    """DSR (Bailey & Lopez de Prado 2014) = PSR with benchmark ``SR0 = E[max SR]``.

    Question: is the *selected* strategy's SR distinguishable from the best of
    ``n_trials`` skill-less attempts? Requires a credible ``n_trials`` counting every
    variant tried (including failures) - an understated count inflates DSR.
    Assumptions: those of :func:`probabilistic_sharpe_ratio` and :func:`expected_max_sharpe`.
    """
    sr0 = expected_max_sharpe(n_trials, var_trial_sharpes)
    return DSRResult(probabilistic_sharpe_ratio(sr, n_obs, skew, kurtosis, sr0), sr, sr0, n_obs, n_trials,
                     var_trial_sharpes, skew, kurtosis)


def dsr_from_returns(returns, trial_sharpes, n_trials: int | None = None) -> DSRResult:
    """Convenience: moments from a return series, V from the per-period SRs of all trials."""
    r = np.asarray(returns, dtype=float)
    r = r[~np.isnan(r)]
    ts = np.asarray(trial_sharpes, dtype=float)
    return deflated_sharpe_ratio(float(sharpe_ratio(r)), len(r), int(n_trials or len(ts)), float(np.var(ts, ddof=1)),
                                 float(sps.skew(r)), float(sps.kurtosis(r, fisher=False)))


# ------------------------------------------------------------------ PBO / CSCV
@dataclass(frozen=True)
class PBOResult:
    pbo: float
    logits: np.ndarray        # lambda per IS/OOS combination
    n_combinations: int
    n_splits: int
    metric: str


def probability_of_backtest_overfitting(M, n_splits: int = 16, metric: Literal["sharpe", "mean"] = "sharpe") -> PBOResult:
    """PBO via combinatorially symmetric cross-validation (Bailey, Borwein, Lopez de Prado, Zhu).

    Question: how often does the configuration that is best in-sample rank at or below
    the median out-of-sample? ``M`` is ``T x N`` (sessions x strategy variants, all trials).
    Rows are cut into ``n_splits`` contiguous blocks (sizes differ by <= 1); for each of
    the C(S, S/2) choices of S/2 IS blocks, the IS-best variant's OOS relative rank
    ``w = rank/(N+1)`` (average ranks for ties) gives ``lambda = log(w/(1-w))``.
    ``PBO = P[lambda < 0] + 0.5 * P[lambda == 0]`` (ties split, so indistinguishable
    variants give 0.5 = no information). Assumptions: blocks are exchangeable-ish
    (stationarity), all variants evaluated on the same sessions; PBO does not measure
    whether the best variant is profitable, only whether selection generalises.
    """
    X = np.asarray(M, dtype=float)
    if X.ndim != 2 or X.shape[1] < 2:
        raise ValueError("M must be T x N with N >= 2")
    if n_splits < 2 or n_splits % 2 or X.shape[0] < n_splits:
        raise ValueError("n_splits must be even, >= 2 and <= T")
    blocks = np.array_split(np.arange(X.shape[0]), n_splits)

    def perf(rows):
        sub = X[rows]
        return np.nanmean(sub, axis=0) if metric == "mean" else sharpe_ratio(sub)

    logits = []
    N = X.shape[1]
    for is_set in combinations(range(n_splits), n_splits // 2):
        is_rows = np.concatenate([blocks[i] for i in is_set])
        oos_rows = np.concatenate([blocks[i] for i in range(n_splits) if i not in is_set])
        best = int(np.nanargmax(perf(is_rows)))
        rank = sps.rankdata(perf(oos_rows), method="average")[best]
        w = rank / (N + 1)
        logits.append(math.log(w / (1 - w)))
    lam = np.asarray(logits)
    pbo = float(np.mean(lam < 0) + 0.5 * np.mean(np.isclose(lam, 0.0)))
    return PBOResult(pbo, lam, len(lam), n_splits, metric)


# ------------------------------------------------------------------ Hansen SPA
def hansen_spa(benchmark_losses, model_losses, *, block_size: int = 10, reps: int = 1000, seed: int = 0,
               bootstrap: str = "stationary") -> dict[str, float]:
    """Hansen (2005) Superior Predictive Ability test via ``arch.bootstrap.SPA``.

    Question: does *any* candidate beat the benchmark (H0: none has lower expected loss)?
    Inputs are losses (lower = better), ``T`` and ``T x K``. Assumptions: stationary,
    weakly dependent loss differentials; stationary bootstrap with ``block_size``.
    Returns p-values ``{"lower", "consistent", "upper"}``. Raises ImportError if ``arch``
    (optional "research" extra) is not installed.
    """
    try:
        from arch.bootstrap import SPA
    except ImportError as e:  # pragma: no cover - environment dependent
        raise ImportError("hansen_spa requires the optional 'arch' package (egxlab[research])") from e
    spa = SPA(np.asarray(benchmark_losses, dtype=float), np.asarray(model_losses, dtype=float),
              block_size=block_size, reps=reps, bootstrap=bootstrap, seed=seed)
    spa.compute()
    pv = spa.pvalues
    return {k: float(pv[k]) for k in ("lower", "consistent", "upper")}


__all__ = ["block_bootstrap_indices", "synchronized_block_bootstrap", "sharpe_ratio", "BootstrapCI", "bootstrap_ci",
           "probabilistic_sharpe_ratio", "expected_max_sharpe", "DSRResult", "deflated_sharpe_ratio",
           "dsr_from_returns", "PBOResult", "probability_of_backtest_overfitting", "hansen_spa", "EULER_GAMMA"]
