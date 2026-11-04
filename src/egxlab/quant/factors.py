"""Factor evaluation and exposures (DR-011, roadmap phase 7) on close-only panels.

Factors are computed for each session from closes (and volume) known at that session's close only:

* ``momentum``: the sum of the last ``lookback - skip`` daily log returns, i.e. the price ratio from
  ``t - lookback`` to ``t - skip`` (the Jegadeesh–Titman 12-1 form); a gap or a withheld return inside that span makes
  the value missing and it is never bridged;
* ``reversal``: minus the log return over the last ``reversal_window`` sessions;
* ``low_volatility``: minus the standard deviation (ddof=1) of the usable daily returns inside the last ``vol_window`` sessions
  — withheld or missing returns inside that fixed window are skipped, so the sample can be shorter than ``vol_window``
  (down to ``max(5, vol_window // 2)``), rather than reaching back for ``vol_window`` usable returns;
* ``liquidity``: log of the median close x volume over the same fixed ``vol_window`` sessions (NULL volume stays
  missing).

Evaluation at every ``rebalance``-th session: Spearman rank IC against the forward return over each horizon in
``horizons`` (compounded from usable one-session returns only; a forward window with a gap or mask is excluded), the
top-minus-bottom quantile spread, IC mean, t-statistic, hit rate and factor rank correlations. Quantile buckets use
average (mid) ranks, so tied factor values are assigned as a function of the values, not of the column order; the
spread is the mean forward return of bucket ``q`` minus that of bucket 1, and it is missing when either bucket is empty
(for example when every name ties).

**Inference.** IC series sampled every ``rebalance`` sessions overlap whenever ``h > rebalance``, which inflates an iid
t-statistic. Both are reported: the iid t (``ic_t``) and a heteroskedasticity- and autocorrelation-robust t
(``ic_t_hac``) from the equal-weighted cosine (EWC) test of Lazarus, Lewis, Stock & Watson (2018), eq. (10), with
``nu = min(floor(0.4 n^(2/3)), n // (2 K))`` cosine terms (``hac_df``), ``K = ceil(h / rebalance)`` the number of
overlapping forward windows per IC point, and a Student-t(nu) p-value (``ic_p_hac``). The cap ``n // (2 K)`` is this
project's own rule, derived from the curvature of the triangular autocorrelation that overlap creates; it is **not the
paper's**, whose rules are limited to persistence no greater than an AR(1) with rho = 0.7 (overlap of K >= 10 windows is
beyond that). It keeps the variance bias stable across designs. There is no floor at nu = 1: a window with ``n < 2 K`` IC
points shows no test (null t and p, a note naming n and K), and a row with no test leaves the Holm family. nu = 1 has almost
no power. The training window's own n sets the Holm p, so the cap binds harder there than on the full sample. The EWC test
is applied whether or not horizons overlap. p-values refer to a zero mean IC and are **not** probabilities of profit. The
factor x horizon family is declared: every combination evaluated appears in ``ic_summary`` (a combination with too few
points is kept with that fact, not dropped), and Holm-adjusted p-values over the tested rows of the family are reported on
the training window.

**Calibration.** T-044 (``factor-evaluation/4``, before the cap) measured the EWC test **reduced to nominal at the
measured designs with L = ceil(h / rebalance) - 1 <= 3 and reduced but not removed at longer overlap**: a true zero mean
IC was rejected at the 5 % level 4.86 % / 5.40 % for iid Gaussian ICs with n = 20 / 64 (20,000 replications each; not a
panel design) and, on pure-noise momentum panels with T = 400, 5.00 % on the J9 design (h = 20, rebalance = 5; 240
replications; the former Newey–West t: 14.58 %) and 5.90 % / 5.20 % (momentum / low_volatility, 1,000 fresh replications);
6.5 % for the training window alone (n = 40, nu = 4; 600 replications). Before the cap, at long overlap it rejected 8.0 %
(h = 60, rebalance = 5), 7.0 % (h = 120, rebalance = 5) and 8.0 % (h = 20, rebalance = 1), against 20.0 / 28.6 / 12.0 % for
the former Newey–West t (300 to 500 replications). The cap (T-045, ``factor-evaluation/5``) was then measured on fresh
seeds, with criteria fixed beforehand (tests/unit/test_quant_factors_overlap.py): on Gaussian series whose points are the
mean of K iid normals (20,000 replications each) the 5 % test rejected 5.88 % (n = 60, K = 8), 6.06 % (56, 12), 5.79 %
(124, 24), 6.00 % (320, 20), 6.11 % (24, 12) and 5.51 % (32, 12), against exact predictions of 5.73 / 5.85 / 5.72 / 5.97 /
6.13 / 5.69 %; the exact expected variance over the true variance is at least 0.663 on the grid K = 2..60, n = 2K..1000, so
the test is still slightly liberal by design (worst predicted rate 6.13 %). On pure-noise panels (N = 20, 500 replications
each) the rejection was 5.8 % (momentum, h = 40, rebalance = 5), 5.8 % (h = 60, 5), 3.4 % (low_volatility, h = 60, 5),
4.0 % (h = 60, rebalance = 10), 5.4 % (h = 120, 5), 5.2 % (h = 20, rebalance = 1), 5.8 % (default lookback, h = 60, 5) and
4.0 % for the training window alone (h = 60, 5), 4.93 % pooled over 4,000 replications against 7.25 % for the uncapped rule
on the same seeds. These pre-registered criteria were met on the designs measured; calibration is established for those
designs only. Power is lower than the uncapped rule's at long overlap (planted drift, 200 replications, data-dependent:
16 % against 34 % raw at h = 60, rebalance = 5, 19 % against 35 % size-adjusted; 56 % against 64 % raw and 62 % against
60 % size-adjusted at h = 20, rebalance = 1) and was lower than the former Newey–West test's (planted-drift panel, seeds
0-29: training Holm p < 1e-3 on 53 % of seeds under EWC, 100 % under Newey–West). The former Newey–West t(n-1) test
(``hac_mean``, retained but no longer used for the reported p-values) was **liberal** (14.58 % on the J9 design against the
declared 12.8 % bound; iid 31.25 %) and **anti-conservative**; that defect (T-010 F-2) is reduced for the reported
inference.

**Training and holdout.** The factor/horizon is chosen on the first ``train_fraction`` of sessions only; forward
windows are truncated at the split so a training IC never reads a price from the holdout. The holdout IC for that one
chosen combination is reported beside it and marked as already used: re-running this engine on the same panel reuses
the holdout, so it is one-shot evidence. The summary's ``strongest_ic_*`` figures (mean, iid t, HAC t) are FULL-SAMPLE
(training + holdout) for the train-selected combination; ``strongest_train_*`` are the training window only (they are
what selects the combination) and ``strongest_holdout_*`` are the holdout only.

Exposures: each security's time-series beta to each factor's long-short (top minus bottom tercile by the PREVIOUS
session's factor) return and to the equal-weight market return, by OLS on complete rows. The market is
``mean(skipna=False)``, so a date on which any security lacks a return leaves every regression and all securities
report the same row count. Descriptive research; no trades, no costs.
"""
from __future__ import annotations

import math
import sys
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps

from egxlab.quant.momentum import forward_returns
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "factor-evaluation/5"
FACTORS = ("momentum", "reversal", "low_volatility", "liquidity")

SPEC = EngineSpec(
    name="factors", version=VERSION, title="Factor evaluation and exposures",
    summary=("Causal close-only factors (momentum, reversal, low volatility, liquidity): rank IC by horizon with iid and "
             "equal-weighted cosine (EWC) HAR t-statistics, quantile spreads, factor correlations and per-security exposures."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("lookback", "int", 120, "momentum lookback (sessions)", 5, 500),
        ParamSpec("skip", "int", 5, "momentum skip (sessions)", 0, 60),
        ParamSpec("reversal_window", "int", 5, "reversal window (sessions)", 1, 60),
        ParamSpec("vol_window", "int", 60, "volatility / liquidity window (sessions)", 10, 500),
        ParamSpec("horizons", "list_float", [1, 5, 20], "forward horizons (sessions)", 1, 250),
        ParamSpec("rebalance", "int", 5, "evaluate every n sessions", 1, 250),
        ParamSpec("quantiles", "int", 3, "quantile buckets for the spread", 2, 10),
        ParamSpec("train_fraction", "float", 0.7, "share of sessions used to choose the factor/horizon", 0.3, 0.95),
    ),
    uses_costs=False, min_assets=3,
    limitations=(
        "Descriptive association with later returns: no trades, costs, capacity or execution; not a strategy result.",
        "Overlapping forward windows inflate the iid t (still shown): read the HAC t, the equal-weighted cosine (EWC) "
        "test of Lazarus-Lewis-Stock-Watson (2018) with nu = min(floor(0.4 n^(2/3)), n // (2 K)) cosine terms, K = "
        "ceil(h/rebalance) the overlapping windows per IC point, and a Student-t(nu) p-value. The cap n // (2 K) is the "
        "project's own rule, derived from curvature, not the paper's; there is no floor at nu = 1, so a window with n < 2 K "
        "IC points shows no test (null t and p, a note) and leaves the Holm family; nu = 1 has almost no power; the "
        "training window's n sets the Holm p, so the cap binds harder there than on the full sample. T-044 (before the cap) "
        "measured the test reduced to nominal at the measured designs with L = ceil(h/rebalance) - 1 <= 3 and reduced but "
        "not removed at longer overlap. Rejection of a true zero mean IC: 4.86 % / 5.40 % for iid Gaussian ICs (n = 20 / "
        "64); on pure-noise momentum panels (T = 400) 5.00 % on the J9 design (h = 20, rebalance = 5; the former "
        "Newey-West t: 14.58 % against a declared 12.8 % bound, liberal and anti-conservative), 5.90 % / 5.20 % "
        "(momentum / low_volatility, 1,000 replications) and 6.5 % for the training window alone (n = 40, nu = 4; 600 "
        "replications); before the cap 8.0 % (h = 60, rebalance = 5), 7.0 % (h = 120, rebalance = 5) and 8.0 % (h = 20, "
        "rebalance = 1) at long overlap against 20.0 / 28.6 / 12.0 % for Newey-West (300-500 replications). With the cap "
        "(T-045, fresh seeds): 5.51-6.11 % on Gaussian K-window means (20,000 replications; exact predictions 5.69-6.13 %), "
        "3.4-5.8 % per design and 4.93 % pooled (4,000 replications) on eight pure-noise panel designs against 7.25 % "
        "uncapped on the same seeds; the pre-registered criteria were met on those designs only, and the exact variance "
        "bias (expected over true variance at least 0.663 on K = 2..60) leaves the test slightly liberal. Power is lower "
        "than the uncapped rule's at long overlap (16 % against 34 % raw at h = 60, rebalance = 5; data-dependent) and "
        "than the former test's (planted-drift panel, seeds 0-29: training Holm p < 1e-3 on 53 % under EWC, 100 % under "
        "Newey-West). Calibration is established only for the designs measured. A window with a numerically zero EWC "
        "variance, too few points (floor(0.4 n^(2/3)) = 0) or n < 2 K reports no t and says so; no other minimum-sample "
        "cut-off is imposed.",
                "The factor/horizon is chosen on the training window only; the holdout is reported for that choice and is "
        "already used, so re-running on the same panel is not fresh evidence.",
        "The summary's ``strongest_ic_*`` figures are FULL-SAMPLE (training + holdout) for the selected combination; "
        "``strongest_train_*`` are the training window only and ``strongest_holdout_*`` the holdout only.",
        "Close-only factors; no fundamentals are used (no dated fundamental inputs are admitted).",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "AVAILABLE only on SUITABLE_LIMITED staged panels",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="factor",
    purpose=('Which recorded factors carry a cross-sectional relation to forward returns, and is that relation larger than sampling noise under overlapping horizons?'),
    comparable=())


def factor_panels(panel: ResearchPanel, p: dict[str, Any]) -> dict[str, pd.DataFrame]:
    c = panel.close.astype(float)
    r = panel.returns()
    mp = max(5, p["vol_window"] // 2)
    lr = panel.log_returns()
    n, k = p["lookback"] - p["skip"], p["reversal_window"]
    out = {"momentum": lr.shift(p["skip"]).rolling(n, min_periods=n).sum(),      # never bridges a gap or a mask
           "reversal": -lr.rolling(k, min_periods=k).sum(),
           "low_volatility": -r.rolling(p["vol_window"], min_periods=mp).std(ddof=1)}
    if panel.volume is not None:
        out["liquidity"] = np.log((c * panel.volume).rolling(p["vol_window"], min_periods=mp).median())
    return {k: v.replace([np.inf, -np.inf], np.nan) for k, v in out.items()}


def evaluate(f: pd.DataFrame, fwd: pd.DataFrame, rebalance: int, q: int) -> pd.DataFrame:
    rows = []
    for i in range(0, len(f.index), rebalance):
        d = f.index[i]
        s, y = f.loc[d], fwd.loc[d]
        ok = s.notna() & y.notna()
        if ok.sum() < max(3, q):
            continue
        rho = sps.spearmanr(s[ok], y[ok]).statistic
        ranks = s[ok].rank(method="average")
        bucket = np.ceil(ranks / len(ranks) * q).astype(int)
        top, bottom = y[ok][bucket == q], y[ok][bucket == 1]
        spread = float(top.mean() - bottom.mean()) if len(top) and len(bottom) else float("nan")
        rows.append({"session": pd.Timestamp(d).date().isoformat(), "n": int(ok.sum()),
                     "ic": float(rho) if np.isfinite(rho) else None, "spread": spread})
    return pd.DataFrame(rows, columns=["session", "n", "ic", "spread"])


def _t(x: pd.Series) -> float | None:
    x = x.dropna().astype(float)
    sd = float(x.std(ddof=1)) if len(x) > 1 else 0.0
    return float(x.mean() / (sd / math.sqrt(len(x)))) if len(x) > 1 and sd > 0 else None


def hac_mean(ic: pd.Series, lag: int) -> dict[str, Any]:
    """Mean IC with an iid t and a Newey–West (Bartlett) HAC t for ``lag`` lags.

    Retained and exported (P010-conformant) but **no longer used for the engine's reported p-values**: since
    ``factor-evaluation/4`` the engine reports :func:`ewc_mean` (T-044), with the T-045 cap on its cosine terms from ``/5``.

    The IC series is sampled every ``rebalance`` sessions; with a forward horizon ``h > rebalance`` consecutive ICs
    share ``h - rebalance`` sessions of forward return and are positively autocorrelated, so the iid standard error is
    too small. The HAC variance of the mean is
    ``(1/T) [g0 + 2 sum_{l=1..L} (1 - l/(L+1)) gl]`` with ``gl = (1/T) sum_t d_t d_{t-l}`` and ``d_t = ic_t - mean``;
    ``lag = 0`` reduces to the heteroskedasticity-robust variance with no autocorrelation correction (and the t then
    equals the iid t up to the ddof used for its standard deviation).

    The p-value is two-sided from a Student-t with ``n - 1`` degrees of freedom and tests a **zero mean IC**; it is not
    a probability that the factor is profitable. No minimum sample size is imposed: with fewer than two points no t is
    reported, and with ``n <= lag + 1`` a note says the HAC estimate is based on fewer points than lags.

    **Calibration (defect of this estimator, motivating the move to EWC).** This estimator is *liberal* for persistent factors at the default settings:
    on pure noise (240 replicates, h=20, rebalance=5, n=64 IC points, L=3, Bartlett weights 0.75 / 0.50 / 0.25) the
    5 % test rejects a true zero-mean IC 14.58 % of the time against the declared 0.128 bound (iid t 31.25 %). The
    excess comes from Bartlett down-weighting of the true lag-1..3 autocovariances plus small-sample bias (rectangular
    L=3: 9.6 %, still above nominal; Bartlett L=6: 12.1 %). Holm-adjusted p-values inherit it, so read HAC p-values as
    anti-conservative (the true false-positive rate exceeds nominal), not as calibrated evidence. The estimator, lag
    rule, reference distribution and bound are unchanged here; the engine's reported inference no longer uses it.
    """
    x = pd.Series(ic, dtype=float).dropna().to_numpy()
    n = len(x)
    out: dict[str, Any] = {"n": n, "lag": int(lag), "mean": float(x.mean()) if n else None, "se_iid": None,
                           "t_iid": None, "se_hac": None, "t_hac": None, "p_hac": None, "note": None}
    if n < 2:
        out["note"] = "fewer than two IC points: no t-statistic"
        return out
    d = x - x.mean()
    se_iid = float(x.std(ddof=1)) / math.sqrt(n)
    var = float(d @ d) / n
    for l in range(1, int(lag) + 1):
        if l >= n:
            break
        var += 2.0 * (1.0 - l / (lag + 1.0)) * float(d[l:] @ d[:-l]) / n
    se_hac = math.sqrt(max(var, 0.0) / n)
    out.update(se_iid=se_iid, t_iid=(out["mean"] / se_iid) if se_iid > 0 else None,
               se_hac=se_hac, t_hac=(out["mean"] / se_hac) if se_hac > 0 else None)
    if out["t_hac"] is not None:
        out["p_hac"] = float(2.0 * sps.t.sf(abs(out["t_hac"]), df=n - 1))
    if n <= int(lag) + 1:
        out["note"] = f"{n} IC points for {int(lag)} lags: the HAC estimate rests on fewer points than lags"
    return out


def ewc_mean(ic: pd.Series, windows: int = 1) -> dict[str, Any]:
    """Mean IC with the equal-weighted cosine (EWC) HAR t-test of Lazarus, Lewis, Stock & Watson (2018), eq. (10).

    On the finite points ``x_1..x_n``: ``nu = min(floor(0.4 n^(2/3)), n // (2 K))`` with ``K = windows`` (the floor is
    rounded down; a 1e-9 guard keeps exact cases such as n = 1000 -> 40 and n = 3375 -> 90 from falling to 39 and 89 through
    floating point), ``lam_j = sqrt(2/n) sum_t (x_t - mean) cos(pi j (t - 1/2) / n)`` for ``j = 1..nu``, ``omega =
    mean_j lam_j^2``, ``se = sqrt(omega / n)``, ``t = mean / se`` and a two-sided p from Student-t with ``nu`` degrees of
    freedom (the fixed-b reference, exact for iid normal data). ``windows`` is the number of overlapping forward windows per
    point (the engine passes ``overlap_lag(h, rebalance) + 1``); the default 1 is the T-044 rule. The cap is the project's own
    rule, derived from curvature, **not the paper's** (see the module docstring); there is no floor at nu = 1, so ``n < 2 K``
    gives no test, and nu = 1 has almost no power. ``windows < 1`` raises ValueError. Returns the keys of ``hac_mean``
    (without ``lag``) plus ``lam``, ``omega``, ``df`` (= nu) and ``method`` = ``"EWC"``; ``se_hac`` / ``t_hac`` / ``p_hac``
    are the EWC figures. With fewer than two points, or ``floor(0.4 n^(2/3)) = 0`` (n <= 3), or a cap that leaves ``nu = 0``,
    no t is reported and a note says why (the cap note names n and K); likewise when ``omega <= (1e-12)^2 max(d'd / n,
    tiny)`` (a constant or palindromic series whose variance is zero in exact arithmetic), so floating-point noise never
    becomes a huge t. The p-value tests a **zero mean IC**; it is not a probability that the factor is profitable.

    **Calibration.** At ``windows = 1`` (T-044, ``factor-evaluation/4``) the test is reduced to nominal at the measured
    designs with L = ceil(h / rebalance) - 1 <= 3 and reduced but not removed at longer overlap, which the cap addresses.
    Before the cap, at the 5 % level (tests/unit/test_quant_factors_ewc.py; review probes, stamps 002c43, 99f360, bcc990):
    iid Gaussian ICs 4.86 % (n = 20) and 5.40 % (n = 64), 20,000 replications each; pure-noise momentum panels, T = 400,
    N = 20, h = 20, rebalance = 5: 5.00 % (240 replications, the J9 design, where the Newey–West t rejects 14.58 %), 5.90 %
    (momentum) and 5.20 % (low_volatility) in 1,000 fresh replications, 6.5 % for the training window alone (n = 40, nu = 4;
    600 replications); long overlap 8.0 % (h = 60, rebalance = 5), 7.0 % (h = 120, rebalance = 5), 8.0 % (h = 20,
    rebalance = 1) against 20.0 / 28.6 / 12.0 % for Newey–West, so those p-values were somewhat anti-conservative. A short
    sample (momentum, T = 160, 16 IC points, nu = 2) rejected 5.0 % (2 of 40 replications; nearly uninformative) against
    20.0 % for Newey–West. With the cap (T-045, tests/unit/test_quant_factors_overlap.py, fresh seeds, criteria fixed
    beforehand): Gaussian series of K-window means (20,000 replications) 5.51-6.11 % across (n, K) = (60, 8), (56, 12),
    (124, 24), (320, 20), (24, 12), (32, 12), against exact predictions of 5.69-6.13 %; pure-noise panels (500 replications
    per design, eight designs) 3.4-5.8 % per design and 4.93 % pooled over 4,000 replications, against 7.25 % uncapped on
    the same seeds. The exact expected variance over the true variance is at least 0.663 on the grid K = 2..60, n = 2K..1000,
    so the test remains slightly liberal by design. Power is lower than the uncapped rule's at long overlap and than
    Newey–West's: on the planted-drift panel (seeds 0-29) the training Holm p is below 1e-3 on 53 % of seeds under EWC (T-044
    figure) and on 100 % under Newey–West.
    """
    if windows < 1:
        raise ValueError("windows must be at least 1")
    x = pd.Series(ic, dtype=float).dropna().to_numpy()
    n = len(x)
    out: dict[str, Any] = {"n": n, "mean": float(x.mean()) if n else None, "se_iid": None, "t_iid": None, "se_hac": None,
                           "t_hac": None, "p_hac": None, "df": 0, "lam": [], "omega": None, "method": "EWC", "note": None}
    if n < 2:
        out["note"] = "fewer than two IC points: no t-statistic"
        return out
    se_iid = float(x.std(ddof=1)) / math.sqrt(n)
    out.update(se_iid=se_iid, t_iid=(out["mean"] / se_iid) if se_iid > 0 else None)
    nu = int(math.floor(0.4 * n ** (2.0 / 3.0) + 1e-9))
    if nu < 1:
        out["note"] = f"{n} IC points: no cosine terms (nu = floor(0.4 n^(2/3)) = 0), so no HAC t-statistic"
        return out
    nu = min(nu, n // (2 * windows))                  # size-first cap; no floor at 1 (T-045)
    out["df"] = nu
    if nu < 1:
        out["note"] = (f"{n} IC points for {windows} overlapping windows: the cap n // (2K) leaves no cosine terms, "
                       "so no HAC t-statistic")
        return out
    d = x - x.mean()
    cos = np.cos(math.pi * np.outer(np.arange(1, nu + 1), np.arange(1, n + 1) - 0.5) / n)
    lam = math.sqrt(2.0 / n) * (cos @ d)
    omega = float(np.mean(lam ** 2))
    out.update(lam=[float(v) for v in lam], omega=omega)
    if omega <= (1e-12) ** 2 * max(float(d @ d) / n, sys.float_info.min):
        out["note"] = "the EWC variance is numerically zero (constant or symmetric series): no HAC t-statistic"
        return out
    se = math.sqrt(omega / n)
    out.update(se_hac=se, t_hac=out["mean"] / se)
    if out["t_hac"] is not None:
        out["p_hac"] = float(2.0 * sps.t.sf(abs(out["t_hac"]), df=nu))
    return out


def overlap_lag(horizon: int, rebalance: int) -> int:
    """Newey–West lag implied by an overlapping forward horizon sampled every ``rebalance`` sessions."""
    return max(0, math.ceil(horizon / max(1, rebalance)) - 1)


def _num(x: Any) -> float | None:
    """A finite float or None: missing and non-finite values never reach the summary as NaN."""
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def long_short(f: pd.DataFrame, r: pd.DataFrame) -> pd.Series:
    """Daily return of top-minus-bottom tercile by the previous session's factor value (causal)."""
    prev = f.shift(1)
    out = {}
    for d in r.index:
        s, y = prev.loc[d], r.loc[d]
        ok = s.notna() & y.notna()
        if ok.sum() < 3:
            continue
        k = max(1, int(ok.sum()) // 3)
        order = s[ok].sort_values()
        out[d] = float(y[ok][order.index[-k:]].mean() - y[ok][order.index[:k]].mean())
    return pd.Series(out, dtype=float)


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: Any) -> EngineResult:
    from statsmodels.stats.multitest import multipletests

    if p["skip"] >= p["lookback"]:
        raise ValueError("skip must be smaller than lookback")
    if not p["horizons"]:
        raise ValueError("give at least one horizon")
    fp = factor_panels(panel, p)
    r = panel.returns()
    sessions = panel.sessions
    n_train = int(len(sessions) * p["train_fraction"])
    if n_train < 2 or len(sessions) - n_train < 2:
        raise ValueError("need at least two sessions in each of the training and holdout windows")
    horizons = sorted({int(x) for x in p["horizons"]})
    ic_rows, series = [], {}
    for h in horizons:
        fwd = forward_returns(panel, h)
        # a training IC must not read a price from the holdout: drop forward windows that would cross the split
        fwd_train = fwd.iloc[:n_train].copy()
        fwd_train.iloc[max(0, n_train - h):] = np.nan
        fwd_hold = fwd.iloc[n_train:]
        lag = overlap_lag(h, p["rebalance"])               # K = lag + 1 overlapping windows per IC point caps nu
        for name, f in fp.items():
            ev = evaluate(f, fwd, p["rebalance"], p["quantiles"])
            series[f"{name}_h{h}"] = ev
            full = ewc_mean(ev["ic"], windows=lag + 1)
            tr = ewc_mean(evaluate(f.iloc[:n_train], fwd_train, p["rebalance"], p["quantiles"])["ic"], windows=lag + 1)
            ho = ewc_mean(evaluate(f.iloc[n_train:], fwd_hold, p["rebalance"], p["quantiles"])["ic"], windows=lag + 1)
            ic_rows.append({"factor": name, "horizon": h, "points": len(ev),
                            "ic_mean": float(ev["ic"].dropna().mean()) if ev["ic"].notna().any() else None,
                            "ic_t": _t(ev["ic"]) if len(ev) else None,
                            "ic_t_hac": full["t_hac"], "ic_p_hac": full["p_hac"],
                            "ic_hit_rate": float((ev["ic"].dropna() > 0).mean()) if ev["ic"].notna().any() else None,
                            "spread_mean": _num(ev["spread"].mean()) if len(ev) else None,
                            "hac_df": full["df"], "overlap": "overlapping (iid t overstated)" if lag else "non-overlapping",
                            "train_points": tr["n"], "train_ic_mean": tr["mean"], "train_hac_df": tr["df"],
                            "train_ic_t_hac": tr["t_hac"], "train_ic_p_hac": tr["p_hac"],
                            "holdout_points": ho["n"], "holdout_ic_mean": ho["mean"],
                            "holdout_ic_t_hac": ho["t_hac"], "holdout_hac_df": ho["df"],
                            "inference_note": tr["note"] or ho["note"]})
    ic = pd.DataFrame(ic_rows)
    # family accounting: the searched family is every factor x horizon combination in this run
    ic["train_ic_p_holm"] = np.nan
    tested = ic["train_ic_p_hac"].notna()
    if tested.any():
        ic.loc[tested, "train_ic_p_holm"] = multipletests(ic.loc[tested, "train_ic_p_hac"].to_numpy(), method="holm")[1]
    train_ok = ic["train_ic_mean"].notna()
    best = ic.loc[ic["train_ic_mean"].abs().idxmax()] if train_ok.any() else None
    ic["selected_on_training"] = False
    if best is not None:
        ic.loc[best.name, "selected_on_training"] = True
    stacked = pd.DataFrame({k: v.stack(future_stack=True) for k, v in fp.items()}).dropna()
    corr = stacked.rank().corr() if len(stacked) > 3 else pd.DataFrame()
    ls = pd.DataFrame({k: long_short(v, r) for k, v in fp.items()})
    ls["market_equal_weight"] = r.mean(axis=1, skipna=False).reindex(ls.index)
    X = ls.dropna()
    exp_rows = []
    for sec in panel.securities:
        y = r[sec].reindex(X.index)
        ok = y.notna()
        if ok.sum() < max(30, X.shape[1] + 5):
            exp_rows.append({"security": sec, "note": f"only {int(ok.sum())} complete rows"})
            continue
        A = np.column_stack([np.ones(int(ok.sum())), X[ok].to_numpy()])
        yy = y[ok].to_numpy()
        beta, *_ = np.linalg.lstsq(A, yy, rcond=None)
        resid = yy - A @ beta
        exp_rows.append({"security": sec, "alpha_daily": float(beta[0]),
                         **{f"beta_{c}": float(b) for c, b in zip(X.columns, beta[1:])},
                         "r2": float(1 - resid.var() / yy.var()) if yy.var() > 0 else None, "rows": int(ok.sum())})
    summary = {"factors": ", ".join(fp), "horizons": ", ".join(str(h) for h in horizons),
               "evaluation_points": int(ic["points"].max()) if len(ic) else 0,
               "strongest_factor": None if best is None else f"{best['factor']} h{int(best['horizon'])}",
               "strongest_ic_mean": None if best is None else _num(best["ic_mean"]),
               "strongest_ic_t": None if best is None else _num(best["ic_t"]),
               "strongest_ic_t_hac": None if best is None else _num(best["ic_t_hac"]),
               "strongest_factor_selected_on": "training window only (holdout reported once, not used to choose)",
               "strongest_train_ic_mean": None if best is None else _num(best["train_ic_mean"]),
               "strongest_train_ic_t_hac": None if best is None else _num(best["train_ic_t_hac"]),
               "strongest_train_ic_p_hac": None if best is None else _num(best["train_ic_p_hac"]),
               "strongest_train_ic_p_holm": None if best is None else _num(best["train_ic_p_holm"]),
               "strongest_holdout_ic_mean": None if best is None else _num(best["holdout_ic_mean"]),
               "strongest_holdout_ic_t_hac": None if best is None else _num(best["holdout_ic_t_hac"]),
               "train_sessions": n_train, "holdout_sessions": len(sessions) - n_train,
               "train_last_session": sessions[n_train - 1].isoformat(),
               "holdout_first_session": sessions[n_train].isoformat(),
               "search_family": (f"{len(fp)} factors x {len(horizons)} horizons = {len(ic)} combinations; "
                                 f"{int(tested.sum())} with a training EWC p; Holm-adjusted over that family"),
               "family_size": int(tested.sum()),
               "ic_inference_policy": ("equal-weighted cosine (EWC) HAR t-test, Lazarus-Lewis-Stock-Watson (2018) eq. (10): "
                                       "nu = min(floor(0.4 n^(2/3)), n // (2 K)) cosine terms per window, K = ceil(h/rebalance) "
                                       "overlapping windows per IC point; the cap is the project's own rule, derived from "
                                       "curvature, not the paper's; no floor at nu = 1, so n < 2 K shows no test and the row "
                                       "leaves the Holm family; Student-t with nu degrees of freedom; applied whether or not "
                                       "horizons overlap; T-045 pre-registered criteria met on the measured designs only "
                                       "(5.51-6.11 % Gaussian K-window means; 4.93 % pooled on eight noise-panel designs; "
                                       "T-044 long-overlap figures of 7-8 % were measured before the cap); nu = 1 has almost "
                                       "no power; the training window's n sets the Holm p"),
                              "holdout_note": ("the holdout is reported once, for the train-selected combination; re-running this engine "
                                "on the same panel reuses it, so it is marked as used evidence"),
               "withheld_returns_in_panel": int(panel.withheld.to_numpy(dtype=bool).sum()),
               "note": "descriptive association; p-values refer to a zero mean IC, not to profitability"}
    cum = (1 + ls.fillna(0)).cumprod()
    cum.index = pd.Index([pd.Timestamp(d).date().isoformat() for d in cum.index], name="session")
    return EngineResult(summary, {"ic_summary": ic, "factor_rank_correlation": corr, "exposures": pd.DataFrame(exp_rows),
                                  "long_short_cumulative": cum,
                                  **{f"ic_series_{k}": v.set_index("session") for k, v in series.items() if len(v)}})


__all__ = ["SPEC", "run", "factor_panels", "evaluate", "long_short", "hac_mean", "ewc_mean", "overlap_lag", "FACTORS"]
