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
beyond that). It keeps the expected variance ratio at or above 0.66, against 0.26 uncapped at (n, K) = (44, 24). There is no floor at nu = 1: a window with ``n < 2 K`` IC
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
the former Newey–West t (300 to 500 replications). The cap (T-045, ``factor-evaluation/5``; tests/unit/test_quant_factors_overlap.py, criteria fixed beforehand, all met)
rejects a true zero mean IC at the 5 % level 5.51-6.11 % on Gaussian series of K-window means (20,000 replications each, (n, K) =
(60, 8), (56, 12), (124, 24), (320, 20), (24, 12), (32, 12); stamp ded151), against approximate predictions of 5.69-6.13 % (the
variance ratio is exact, the rate a pure-scale approximation), and 5.39 % [5.04, 5.76] pooled over three N = 20 Gaussian noise-panel
designs (momentum 60/5, T = 400, h = 60; T = 800, h = 120; default lookback, T = 500, h = 60; 5,000 replications each, fresh seeds,
stamp 857d88), against 7.72 % uncapped. The eight pre-registered designs (500 replications each) gave 3.4-5.8 %, 4.93 % pooled (stamp
57eabf); the low D3 and D8 figures were noise (fresh 5.03 % and 6.10 %), so the test is not shown to be conservative anywhere. The
expected variance over the true variance is at least 0.66 (2,915-cell grid, K = 2..60, stamp 15df20; a wider 25,016-cell grid gives
minimum 0.663 and worst predicted rate 6.13 %, stamp 7ca2e5), so the size is about 5.4 %, not exactly 5 %. **Outside the
pre-registration** (stamp 5d6597, 3,000 replications each): Student-t3 noise rejects 6.47 % [5.64, 7.40] (interval excludes 5 %) at T = 400,
h = 60, and N = 6 rejects 6.37 %. Not measured: a common factor, a slowly varying true IC, name-level gaps. T-044's h = 120, T = 400
design now has no test (n = 44 < 48). Power is lower than the uncapped rule's at long overlap (size-adjusted, 4,000 null and 2,000
drift replications, stamp 441564): 21.6 % against 37.5 % (h = 60, rebalance = 5, drift sd 0.002) and 47.3 % against 81.9 % (sd 0.003);
57.0 % against 62.5 % (h = 20, rebalance = 1). **A long-horizon non-rejection is not evidence of no effect**; on that generator the
uncapped test was already near size (null 5.25 %), so the cost bought little there. Power is also lower than the former Newey–West
test's (planted-drift panel, seeds 0-29: training Holm p < 1e-3 on 53 % of seeds under EWC, 100 % under Newey–West). The former Newey–West t(n-1) test
(``hac_mean``, retained but no longer used for the reported p-values) was **liberal** (14.58 % on the J9 design against the
declared 12.8 % bound; iid 31.25 %) and **anti-conservative**; that defect (T-010 F-2) is reduced for the reported
inference.

**Selection and the Holm family.** T-046 (``factor-evaluation/6``): the "strongest" factor/horizon is the tested row with the
smallest training EWC p (a tie takes the first row in table order), which is also the row with the smallest Holm p. "Strongest"
therefore means most significant on the training window, **not largest effect**: a small steady effect can beat a larger noisy one,
and the mean is reported beside it. A row with no training test is never selected; with none, nothing is selected, every
``strongest_*`` figure is null and ``strongest_inference_note`` says so. The former rule (T-045 and earlier: largest
``|train_ic_mean|``, tested or not) favoured noisy long horizons: horizons 5, 20, 120, T = 400, pure noise, the selected row was
untested 76.9 % [74.2, 79.4] (stamp 078812); the T-045 selection figures describe the former rule only. Measured for the new rule
(bounds fixed beforehand, N = 20, 500 replications each on a fast emulation equal to ``run``, stamp 464dac; former rule on the same
seeds): pure noise, T = 600, horizons 5, 20, 120: h = 120 selected 34.4 % [30.4, 38.7] (bound <= 45 %; former rule 81.0 %), h = 5 and
h = 20 33.4 % and 32.2 %; the selected row's holdout test rejected a true zero mean IC 5.2 % [3.6, 7.5] (T = 750, horizons 5, 20;
bound <= 7.92 %). The planted-effect criterion (T = 400) is met by construction and uninformative: h = 120 has no training test
there, so it cannot be selected. **Outside the pre-registration** (post-hoc review, stamp c09508, 1,000 replications): where h = 120
is testable, a row at h != 120 is selected 87.3 % against 50.4 % for the former rule (T = 600, drift sd 0.002) and 97.7 % against
83.0 % (sd 0.003). **The cost:** the rule names the single largest-effect row less often (momentum h20 40.5 % against 81.3 %, T = 600,
sd 0.003), and a real long-horizon effect is often not selected (18.0 % against 96.2 % at T = 750, nu = 1, a large effect, the
reviewer's design); the former rule's figure means little, since it picks h = 120 81.7 % on pure noise. The selected row can have half
the effect of another (its mean was smaller in 66.2 % of one design). A short "strongest" is not evidence that long horizons have
nothing: read ``ic_summary``. Shares are not equal across rows: rows of one factor at nearby horizons are correlated. The summary key
``strongest_inference_note`` is null when the selected row has both a training and a holdout test, otherwise that row's note (only a
holdout note can occur); ``inference_note`` names the window ("training: ...", "holdout: ..."). Rows with nu = 1 stay in the Holm
family and cost the other rows power (P(any nu >= 2 row has Holm p < 0.05) 46.2 % against 53.2 % without them; the best row's Holm p
is 1.33 times larger); family-wise error stays near nominal (4.6-5.4 % over five designs, 2,000 replications each, stamp 826669) and
the selection does not change it, because the selected row's Holm p is the family minimum.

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

VERSION = "factor-evaluation/6"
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
        "(T-045; criteria fixed beforehand and met): 5.51-6.11 % on Gaussian K-window means (20,000 replications; approximate "
        "predictions 5.69-6.13 %) and 5.39 % [5.04, 5.76] pooled over three N = 20 noise-panel designs (5,000 replications "
        "each; 7.72 % uncapped), i.e. about 5.4 %, not exactly 5 %; the expected variance ratio is at least 0.66. Outside the "
        "pre-registration: Student-t3 noise 6.47 % [5.64, 7.40] and N = 6 6.37 %; a common factor, a slowly varying true IC and "
        "name-level gaps were not measured. Power is lower than the uncapped rule's at long overlap (21.6 % against 37.5 % "
        "size-adjusted at h = 60, rebalance = 5) and than the former test's (planted-drift panel, seeds 0-29: training Holm p "
        "< 1e-3 on 53 % under EWC, 100 % under Newey-West); a long-horizon non-rejection is not evidence of no effect. The "
        "selected row is the tested row with the smallest training p (T-046), not the largest effect, and is never an untested "
        "row; with no tested row nothing is selected and ``strongest_inference_note`` says so. The former rule (largest "
        "|train_ic_mean|) selected an untested row in 76.9 % of pure-noise runs on horizons 5, 20, 120 at T = 400; the T-045 "
        "selection figures describe that rule. New rule, pure noise, T = 600: h = 120 selected 34.4 % (former rule 81.0 %); selected "
        "row's holdout test 5.2 % at the 5 % level (T = 750); N = 20, 500 replications (stamp 464dac). The planted-effect "
        "criterion at T = 400 is uninformative (h = 120 has no training test there). Outside the pre-registration (stamp c09508): "
        "the rule names the single largest-effect row less often (momentum h20 40.5 % against 81.3 %, T = 600, sd 0.003) and a "
        "real long-horizon effect is often not selected (18.0 % against 96.2 %, T = 750, nu = 1); the selected row can have "
        "half the effect of another; read ``ic_summary``. nu = 1 rows stay in the Holm family and "
        "cost other rows power (46.2 % against 53.2 %). Calibration is established only for the designs measured. A window with a numerically zero EWC "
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
    20.0 % for Newey–West. With the cap (T-045, tests/unit/test_quant_factors_overlap.py, criteria fixed beforehand, all met; module
    docstring for the full account): 5.51-6.11 % on Gaussian series of K-window means (20,000 replications; approximate
    predictions 5.69-6.13 %, stamp ded151) and 5.39 % [5.04, 5.76] pooled over three N = 20 noise-panel designs (5,000
    replications each, stamp 857d88) against 7.72 % uncapped: about 5.4 %, not exactly 5 %. Outside the pre-registration (stamp
    5d6597): Student-t3 noise 6.47 % [5.64, 7.40] and N = 6 6.37 %. Not measured: a common factor, a slowly varying true IC,
    name-level gaps. Power is lower than the uncapped rule's at long overlap (stamp 441564: 21.6 % against 37.5 % size-adjusted at
    h = 60, rebalance = 5), and than Newey–West's (planted-drift panel, seeds 0-29: training Holm p below 1e-3 on 53 % of
    seeds under EWC, 100 % under Newey–West). A long-horizon non-rejection is not evidence of no effect.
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
                            "inference_note": "; ".join(f"{w}: {r['note']}" for w, r in (("training", tr), ("holdout", ho))
                                                        if r["note"]) or None})
    ic = pd.DataFrame(ic_rows)
    # family accounting: the searched family is every factor x horizon combination in this run
    ic["train_ic_p_holm"] = np.nan
    tested = ic["train_ic_p_hac"].notna()
    if tested.any():
        ic.loc[tested, "train_ic_p_holm"] = multipletests(ic.loc[tested, "train_ic_p_hac"].to_numpy(), method="holm")[1]
    # selection (T-046): the smallest training p among tested rows (first in table order on a tie); no tested row, no selection
    best = ic.loc[ic.loc[tested, "train_ic_p_hac"].idxmin()] if tested.any() else None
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
               "strongest_factor_selected_on": ("nothing selected: no row has a training test" if best is None else
                                                "training window only: the tested row with the smallest training p, not the largest "
                                                "effect (holdout reported once, not used to choose)"),
               "strongest_train_ic_mean": None if best is None else _num(best["train_ic_mean"]),
               "strongest_train_ic_t_hac": None if best is None else _num(best["train_ic_t_hac"]),
               "strongest_train_ic_p_hac": None if best is None else _num(best["train_ic_p_hac"]),
               "strongest_train_ic_p_holm": None if best is None else _num(best["train_ic_p_holm"]),
               "strongest_holdout_ic_mean": None if best is None else _num(best["holdout_ic_mean"]),
               "strongest_holdout_ic_t_hac": None if best is None else _num(best["holdout_ic_t_hac"]),
               # null when the selected row has both a training and a holdout test, else that row's note(s) (RR1)
               "strongest_inference_note": ("no row has a training test: nothing is selected" if best is None
                                            else best["inference_note"]),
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
                                       "horizons overlap; T-045 criteria met on the measured N = 20 Gaussian designs only "
                                       "(about 5.4 %, not exactly 5 %; Student-t3 6.47 % and N = 6 6.37 % measured outside "
                                       "the pre-registration; T-044 long-overlap figures of 7-8 % predate the cap); nu = 1 "
                                       "has almost no power and a long-horizon non-rejection is not evidence of no effect; "
                                       "the selected row is the tested row with the smallest training p (not the largest effect; "
                                       "none selected without a tested row, see strongest_inference_note; it can have half "
                                       "the effect of another row and often misses a real long-horizon effect, stamp c09508, "
                                       "outside the pre-registration: read ic_summary); "
                                       "the training window's n sets the Holm p"),
               "holdout_note": ("nothing was selected, so no holdout is reported for a chosen combination" if best is None else
                                "the holdout is reported once, for the train-selected combination; re-running this engine "
                                "on the same panel reuses it, so it is marked as used evidence"),
               "withheld_returns_in_panel": int(panel.withheld.to_numpy(dtype=bool).sum()),
               "note": "descriptive association; p-values refer to a zero mean IC, not to profitability"}
    cum = (1 + ls.fillna(0)).cumprod()
    cum.index = pd.Index([pd.Timestamp(d).date().isoformat() for d in cum.index], name="session")
    return EngineResult(summary, {"ic_summary": ic, "factor_rank_correlation": corr, "exposures": pd.DataFrame(exp_rows),
                                  "long_short_cumulative": cum,
                                  **{f"ic_series_{k}": v.set_index("session") for k, v in series.items() if len(v)}})


__all__ = ["SPEC", "run", "factor_panels", "evaluate", "long_short", "hac_mean", "ewc_mean", "overlap_lag", "FACTORS"]
