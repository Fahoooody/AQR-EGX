"""T-010 independent verification of ``egxlab.quant.factors`` (written against ``factor-evaluation/2``; repaired under
T-017; engine inference moved to EWC in T-044, the T-045 cap on the cosine terms, and now ``factor-evaluation/6``, T-046 selection by smallest training p), with the forward-return and return helpers it calls
(``momentum.forward_returns``, ``panel.returns`` / ``log_returns``).

Synthetic or hand-built data only. Every expected value comes from a hand calculation, a plain-Python/numpy
implementation written in this file (average-rank Spearman, integer-ceiling buckets, Holm step-down, Newey-West by a
quadratic form and by the paper's literal equation, OLS normal equations, per-cell factor loops) or a seeded simulation
whose criteria were declared before it ran (``outputs/tasks/T-010/verification/VERIFIER_LOG.md``, section J9). No
expected value is taken from engine output; scipy.stats.t is used only for the Student-t tail and statsmodels is never
used as a reference.

Group -> frozen spec item (A1-A12) and hypothesis (J1-J9) of ``outputs/tasks/T-010/PREREGISTRATION_AND_SPEC.md``
  test_A1_*        A1, J1   momentum window = hand sum of lookback-skip log returns; docstring wording pinned
  test_A2_*        A2       reversal
  test_A3_*        A3, J2   low volatility: window over sessions, min_periods, NaNs shorten the sample (disclosure repaired)
  test_A4_*        A4       liquidity (NULL volume, zero volume)
  test_A5_*        A5       forward return, gaps, masks
  test_A6_*        A6       rank IC: hand value, ties, threshold, sampling rows
  test_A7_*, J6    A7       spread: hand value; average-rank buckets make tied values order-free (F-1a repaired in T-017)
  test_A8_*        A8       iid t
  test_A9_*, J3    A9       Newey-West: hand example, own quadratic form, P010 eq. (5), lag rule, Student-t df
  test_A10_*, J4   A10      train/holdout: own pipeline equality, perturbation, boundary for h = 1, 5, 20
  test_A11_*, J7   A11      Holm against an own step-down implementation
  test_A12_*, J7   A12      exposures against own normal equations; complete-row rule quantified
  test_J5_*        causality of all four factors
  test_J8_*        selection rule and the full-sample versus training-only labels of the summary
  test_J9_*        statistical calibration (NOT software conformance; reported separately)

Paper layer (conformance amendment; equations read on page renders, see VERIFIER_LOG.md "P010 render check")
  P010 Newey and West, NBER Technical Working Paper No. 55, April 1986 (cover; inner title page "Revised, February 1986";
       journal version Econometrica 1987 is not in the library). The Bartlett-weighted estimator is eq. (5) on printed
       page 3 (PDF page 5): S_hat = Omega_0 + sum_{j=1..m} w(j,m)[Omega_j + Omega_j'], w(j,m) = 1 - j/(m+1),
       Omega_j = sum_{t=j+1..T} h_t h_{t-j}'/T (eq. (4)). For the sample mean h_t = x_t - mean, and the variance of the
       mean is S_hat / T.  test_P010_* implements it literally and compares with ``hac_mean`` (conformance of the variance).
       Student-t with n-1 df and the lag rule ceil(h/rebalance)-1 are AQR conventions, not P010 (NW is asymptotic).
  P033 Fama-French 1993: NOT used and NOT claimed (the engine builds close-only signals, not FF portfolios).
  P034 Fama-MacBeth 1973: NOT claimed (a mean rank IC with a t over time resembles FM averaging, but is not FM regression).
  Custom definitions (no paper): momentum (lookback minus skip, JT-style), reversal, low_volatility, liquidity, the
  tercile long-short portfolios, the quantile spread, the train-selected combination, the pooled-rank factor correlation.
  Standard definitions with no paper in the library (own implementation, no conformance claim to a paper): Spearman,
  Holm 1979, OLS.

Confirmed defects follow the T-004 convention: a strict ``xfail(raises=AssertionError)`` asserting the CORRECT behaviour
plus a passing pin of the current output with the measured magnitude. T-017 repaired F-1a (the J6 test now runs
unmarked) and the disclosure text; F-2 remains an OPEN statistical-calibration defect and its strict xfail stays,
assertion and bound unchanged.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from egxlab.quant import factors as F
from egxlab.quant.momentum import forward_returns
from egxlab.quant.panel import ResearchPanel, synthetic_panel

LIVE_P010 = Path(r"C:\Users\mofah\Documents\ChatGPT\AQR\outputs\quant_paper_library_20261028\pdfs\P010.pdf")
P010_SHA = "c93e71c778d5a84065aedd40c94ead23e4a2e68ee0b05938bb361fc7e97a8017"


def _p(**kw):
    from egxlab.quant.workbench import validate_params
    return validate_params(F.SPEC, kw)


# ------------------------------------------------------------------------------------------------ own references
def own_avg_rank(x):
    """Average ranks (1-based) by sorting; ties share the mean of their positions."""
    x = np.asarray(x, dtype=float)
    u, inv, cnt = np.unique(x, return_inverse=True, return_counts=True)
    return (np.cumsum(cnt) - (cnt - 1) / 2.0)[inv]


def own_spearman(x, y):
    rx, ry = own_avg_rank(x), own_avg_rank(y)
    dx, dy = rx - rx.mean(), ry - ry.mean()
    den = math.sqrt(float(dx @ dx) * float(dy @ dy))
    return None if den == 0 else float(dx @ dy) / den


def own_spread(s, y, q):
    """Top minus bottom bucket mean; buckets by integer ceil(rank*q/n); ties broken by column order (stable)."""
    n = len(s)
    order = np.argsort(s, kind="stable")
    bucket = np.empty(n, dtype=int)
    for pos, idx in enumerate(order):
        bucket[idx] = -((-(pos + 1) * q) // n)
    return float(y[bucket == q].mean() - y[bucket == 1].mean())


def own_nw_se(x, lag):
    """Standard error of the mean from the Bartlett quadratic form d'Kd/n^2, K_ts = 1 - |t-s|/(L+1) for |t-s| <= L."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    d = x - x.mean()
    K = np.zeros((n, n))
    for t in range(n):
        for s in range(n):
            k = abs(t - s)
            if k <= lag:
                K[t, s] = 1.0 - k / (lag + 1.0)
    return math.sqrt(float(d @ K @ d) / n ** 2)


def own_holm(p):
    p = np.asarray(p, dtype=float)
    m = len(p)
    order = np.argsort(p, kind="stable")
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * p[i]))
        adj[i] = run
    return adj


def own_returns(c, wh):
    T, N = c.shape
    r = np.full((T, N), np.nan)
    for t in range(1, T):
        r[t] = c[t] / c[t - 1] - 1.0
    r[wh] = np.nan
    return r


def own_factors(c, wh, v, lookback, skip, rw, vw):
    T, N = c.shape
    r = own_returns(c, wh)
    lr = np.log1p(r)                                   # log(c_t/c_{t-1}); r = c_t/c_{t-1}-1
    mp = max(5, vw // 2)
    mom = np.full((T, N), np.nan)
    rev = np.full((T, N), np.nan)
    vol = np.full((T, N), np.nan)
    liq = np.full((T, N), np.nan)
    for t in range(T):
        for j in range(N):
            lo, hi = t - lookback + 1, t - skip
            if lo >= 0:
                w = lr[lo:hi + 1, j]
                if not np.isnan(w).any():
                    mom[t, j] = w.sum()
            if t - rw + 1 >= 0:
                w = lr[t - rw + 1:t + 1, j]
                if not np.isnan(w).any():
                    rev[t, j] = -w.sum()
            w = r[max(0, t - vw + 1):t + 1, j]
            w = w[~np.isnan(w)]
            if len(w) >= mp:
                vol[t, j] = -w.std(ddof=1)
            if v is not None:
                w = (c[max(0, t - vw + 1):t + 1, j] * v[max(0, t - vw + 1):t + 1, j])
                w = w[~np.isnan(w)]
                if len(w) >= mp and np.median(w) > 0:
                    liq[t, j] = math.log(np.median(w))
    out = {"momentum": mom, "reversal": rev, "low_volatility": vol}
    if v is not None:
        out["liquidity"] = liq
    return out


def own_forward(c, wh, h):
    T, N = c.shape
    r = own_returns(c, wh)
    fwd = np.full((T, N), np.nan)
    for t in range(T - h):
        w = r[t + 1:t + h + 1]
        fwd[t] = np.where(np.isnan(w).any(axis=0), np.nan, np.prod(1.0 + w, axis=0) - 1.0)
    return fwd


def own_ic_series(f, fwd, reb, q):
    ic, spr, rows = [], [], []
    for i in range(0, len(f), reb):
        ok = ~np.isnan(f[i]) & ~np.isnan(fwd[i])
        if ok.sum() < max(3, q):
            continue
        rows.append(i)
        ic.append(own_spearman(f[i][ok], fwd[i][ok]))
        spr.append(own_spread(f[i][ok], fwd[i][ok], q))
    return rows, ic, spr


def own_nu(n):
    """floor(0.4 n^(2/3)) by the exact integer rule: largest k with 125 k^3 <= 8 n^2."""
    k = 0
    while 125 * (k + 1) ** 3 <= 8 * n * n:
        k += 1
    return k


def own_windows(h, reb):
    """K = number of overlapping forward windows per IC point: the count of j >= 0 with j * reb < h (T-045). Own code."""
    k = 0
    while k * reb < h:
        k += 1
    return k


def own_capped_nu(n, windows):
    """T-045 rule written here: min(floor(0.4 n^(2/3)), n // (2 K)); never calls ``ewc_mean``."""
    return min(own_nu(n), n // (2 * windows))


def own_ewc_se(x, windows=1):
    """Equal-weighted cosine standard error of the mean, LLSW (2018) eq. (10) transcribed literally (double loop);
    returns (se, nu). Independent of ``ewc_mean``."""
    n = len(x)
    nu = own_capped_nu(n, windows)
    m = sum(x) / n
    lam2 = 0.0
    for j in range(1, nu + 1):
        s = 0.0
        for t in range(1, n + 1):
            s += (x[t - 1] - m) * math.cos(math.pi * j * (t - 0.5) / n)
        lam2 += (math.sqrt(2.0 / n) * s) ** 2
    return math.sqrt(lam2 / nu / n), nu


def own_summary(ic, windows=1):
    """Own end-to-end inference of the engine's reported columns: the EWC t and its t(nu) p, with nu capped by
    n // (2 K) for K overlapping windows (T-045), each window using its own n."""
    x = np.array([v for v in ic if v is not None], dtype=float)
    n = len(x)
    if n < 2:
        return {"n": n, "mean": float(x.mean()) if n else None, "t_hac": None, "p_hac": None, "df": 0}
    nu = own_capped_nu(n, windows)
    if nu < 1:
        return {"n": n, "mean": float(x.mean()), "t_hac": None, "p_hac": None, "df": 0}
    se, nu = own_ewc_se(list(x), windows)
    t = x.mean() / se if se > 0 else None
    return {"n": n, "mean": float(x.mean()), "t_hac": t, "df": nu,
            "p_hac": None if t is None else float(2 * sps.t.sf(abs(t), df=nu))}


def make_panel(c, wh=None, v=None):
    c = np.asarray(c, dtype=float)
    idx = pd.Index(pd.bdate_range("2024-01-07", periods=len(c)).date, name="session")
    cols = [f"S{j}" for j in range(c.shape[1])]
    close = pd.DataFrame(c, index=idx, columns=cols)
    withheld = pd.DataFrame(False if wh is None else wh, index=idx, columns=cols)
    vol = None if v is None else pd.DataFrame(v, index=idx, columns=cols)
    return ResearchPanel("SYNTHETIC", close, withheld, vol)


def main_panel():
    """7 assets, 260 sessions, a few masks and gaps (synthetic_panel) and a volume frame with NULLs and zeros added."""
    base = synthetic_panel(seed=11, n_assets=7, n_sessions=260, mask_prob=0.01, missing_prob=0.01)
    rng = np.random.default_rng(5)
    v = base.volume.copy()
    a = v.to_numpy().copy()
    a[rng.random(a.shape) < 0.02] = np.nan
    a[rng.random(a.shape) < 0.01] = 0.0
    v = pd.DataFrame(a, index=v.index, columns=v.columns)
    return ResearchPanel("SYNTHETIC", base.close, base.withheld, v)


def small_panel():
    """5 assets, 110 sessions, masks and gaps; cheap enough for rebalance = 1 runs at h = 1, 5, 20."""
    base = synthetic_panel(seed=13, n_assets=5, n_sessions=110, mask_prob=0.01, missing_prob=0.01)
    return ResearchPanel("SYNTHETIC", base.close, base.withheld, base.volume)


MAIN = main_panel()
SMALL = small_panel()
MP = _p(lookback=30, skip=5, reversal_window=4, vol_window=20, horizons=[1, 5, 10], rebalance=3, quantiles=3,
        train_fraction=0.7)
_RES = {}


def run_main(p=MP, panel=MAIN, key="main"):
    if key not in _RES:
        _RES[key] = F.run(panel, p, None, None)
    return _RES[key]


def arrays(panel):
    c = panel.close.to_numpy(dtype=float)
    wh = panel.withheld.to_numpy(dtype=bool)
    v = None if panel.volume is None else panel.volume.to_numpy(dtype=float)
    return c, wh, v


def close_enough(a, b, tol=1e-12):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    assert (np.isnan(a) == np.isnan(b)).all(), "NaN positions differ"
    m = ~np.isnan(a)
    assert np.allclose(a[m], b[m], rtol=tol, atol=tol)


# ------------------------------------------------------------------------------------------------ A1 / J1 momentum
def _lr_panel(T=40, N=3, seed=1, sd=0.02):
    lr = np.random.default_rng(seed).normal(0, sd, (T, N))
    lr[0] = 0.0
    return lr, make_panel(100.0 * np.exp(np.cumsum(lr, axis=0)))


def test_A1_J1_momentum_is_the_hand_sum_of_lookback_minus_skip_log_returns():
    lr, panel = _lr_panel()
    lookback, skip = 10, 3
    m = F.factor_panels(panel, _p(lookback=lookback, skip=skip))["momentum"].to_numpy()
    for t in range(len(lr)):
        if t >= lookback:
            expect = lr[t - lookback + 1:t - skip + 1].sum(axis=0)         # sessions t-lookback+1 ... t-skip
            assert len(range(t - lookback + 1, t - skip + 1)) == lookback - skip
            np.testing.assert_allclose(m[t], expect, rtol=0, atol=1e-12)
        else:
            assert np.isnan(m[t]).all()                                     # first value at row == lookback


def test_J1_momentum_docstring_wording_pin_window_is_lookback_minus_skip_returns():
    """Convention (disclosure repaired in T-017): the docstring now states the sum of the last ``lookback - skip`` log
    returns (the JT '12-1' form: the price ratio from t-lookback to t-skip) and that a gap or mask is never bridged.
    The engine value is unchanged; it is checked against that hand window and against the old literal 'lookback
    returns ending t-skip' reading the text used to suggest."""
    doc = F.__doc__
    assert "lookback - skip" in doc and "never bridged" in doc
    assert "log return over ``lookback`` sessions ending ``skip``" not in doc
    lr, panel = _lr_panel()
    lookback, skip = 10, 3
    m = F.factor_panels(panel, _p(lookback=lookback, skip=skip))["momentum"].to_numpy()
    t = 25
    literal = lr[t - skip - lookback + 1:t - skip + 1].sum(axis=0)          # lookback returns ending t-skip
    jt = lr[t - lookback + 1:t - skip + 1].sum(axis=0)
    np.testing.assert_allclose(m[t], jt, atol=1e-12)
    gap = np.abs(m[t] - literal)
    assert (gap > 1e-4).all()                                                # not the literal reading
    np.testing.assert_allclose(m[t] - literal, -lr[t - skip - lookback + 1:t - lookback + 1].sum(axis=0), atol=1e-12)
    # the literal window would start `skip` returns earlier: here the three oldest log returns are the difference
    assert gap.max() < 0.2


def test_A1_momentum_never_bridges_a_mask_or_a_gap():
    T, N = 45, 3
    lr = np.random.default_rng(2).normal(0, 0.02, (T, N))
    lr[0] = 0
    c = 100.0 * np.exp(np.cumsum(lr, axis=0))
    wh = np.zeros((T, N), dtype=bool)
    wh[20, 1] = True                                                        # return ending row 20 withheld (asset 1)
    c[25, 2] = np.nan                                                       # missing close: returns 25 and 26 unusable
    panel = make_panel(c, wh)
    lookback, skip = 10, 3
    m = F.factor_panels(panel, _p(lookback=lookback, skip=skip))["momentum"].to_numpy()
    for t in range(lookback, T):
        for j, bad in ((1, {20}), (2, {25, 26}), (0, set())):
            win = set(range(t - lookback + 1, t - skip + 1))
            assert np.isnan(m[t, j]) == bool(win & bad), (t, j)
    assert np.isnan(m[23:30, 1]).all() and not np.isnan(m[22, 1]) and not np.isnan(m[30, 1])


# ------------------------------------------------------------------------------------------------ A2 reversal
def test_A2_reversal_is_minus_the_hand_sum_over_the_last_window():
    lr, panel = _lr_panel(T=50, N=4, seed=3)
    k = 6
    rev = F.factor_panels(panel, _p(reversal_window=k))["reversal"].to_numpy()
    for t in range(len(lr)):
        if t >= k:
            np.testing.assert_allclose(rev[t], -lr[t - k + 1:t + 1].sum(axis=0), atol=1e-12)
        else:
            assert np.isnan(rev[t]).all()
    # a gap inside the window removes the value; one older than the window does not
    c = panel.close.to_numpy().copy()
    c[30, 0] = np.nan
    rev2 = F.factor_panels(make_panel(c), _p(reversal_window=k))["reversal"].to_numpy()
    bad = [t for t in range(len(lr)) if t >= k and {30, 31} & set(range(t - k + 1, t + 1))]
    for t in range(k, len(lr)):
        assert np.isnan(rev2[t, 0]) == (t in bad)


# ------------------------------------------------------------------------------------------------ A3 / J2 low vol
def _simple_panel(T=40, N=3, seed=4, sd=0.015):
    r = np.random.default_rng(seed).normal(0.0005, sd, (T, N))
    r[0] = 0.0
    return r, 100.0 * np.cumprod(1.0 + r, axis=0)


def test_A3_low_volatility_is_minus_the_ddof1_std_with_min_periods():
    r, c = _simple_panel()
    vw = 10                                                                  # min_periods = max(5, 5) = 5
    lv = F.factor_panels(make_panel(c), _p(vol_window=vw))["low_volatility"].to_numpy()
    for t in range(len(r)):
        w = r[max(1, t - vw + 1):t + 1]                                      # row 0 has no return
        if len(w) >= 5:
            np.testing.assert_allclose(lv[t], -w.std(axis=0, ddof=1), atol=1e-12)
        else:
            assert np.isnan(lv[t]).all()
    assert np.isnan(lv[4]).all() and not np.isnan(lv[5]).any()               # partial windows from 5 returns on


def test_J2_nans_inside_the_window_shorten_the_sample_and_the_docstring_states_the_fixed_window():
    """Convention (disclosure repaired in T-017): withheld returns shrink the sample inside the fixed session window
    (still >= min_periods); the docstring now says so instead of claiming the last ``vol_window`` usable returns.
    The engine value is unchanged; it is quantified against both readings."""
    doc = F.__doc__
    assert "usable daily returns inside the last ``vol_window`` sessions" in doc
    assert "rather than reaching back for ``vol_window`` usable returns" in doc
    r, c = _simple_panel(T=40, N=2, seed=7)
    vw = 10
    wh = np.zeros(c.shape, dtype=bool)
    wh[12:15, 0] = True                                                      # three withheld returns in window of t = 15
    lv = F.factor_panels(make_panel(c, wh), _p(vol_window=vw))["low_volatility"].to_numpy()
    t = 15
    inside = np.array([r[s, 0] for s in range(t - vw + 1, t + 1) if not wh[s, 0]])      # rows 6..15 minus 12..14
    assert len(inside) == 7
    np.testing.assert_allclose(lv[t, 0], -inside.std(ddof=1), atol=1e-12)
    usable = [s for s in range(t, 0, -1) if not wh[s, 0]][:vw]               # old docstring reading (pre-T-017): last 10 usable
    docstring = -np.array([r[s, 0] for s in usable]).std(ddof=1)
    assert len(usable) == vw and usable[-1] == 3
    diff = abs(lv[t, 0] - docstring)
    assert diff > 1e-6                                                       # the two readings differ ...
    assert diff < abs(lv[t, 0])                                              # ... by less than the value itself
    np.testing.assert_allclose(lv[t, 1], -r[t - vw + 1:t + 1, 1].std(ddof=1), atol=1e-12)   # untouched asset
    # too few survivors: 7 withheld of 10 leaves 3 < min_periods 5 -> NaN
    wh2 = np.zeros(c.shape, dtype=bool)
    wh2[8:15, 0] = True
    lv2 = F.factor_panels(make_panel(c, wh2), _p(vol_window=vw))["low_volatility"].to_numpy()
    assert np.isnan(lv2[15, 0]) and not np.isnan(lv2[15, 1])


# ------------------------------------------------------------------------------------------------ A4 liquidity
def test_A4_liquidity_is_log_median_dollar_volume_null_stays_missing_zero_volume_is_nan():
    r, c = _simple_panel(T=40, N=3, seed=9)
    v = np.random.default_rng(10).uniform(1e5, 5e5, c.shape)
    v[5:7, 1] = np.nan                                                       # NULL volume inside the window of t = 12
    v[20:31, 2] = 0.0                                                        # whole window of t = 29 is zero shares
    vw = 10
    liq = F.factor_panels(make_panel(c, None, v), _p(vol_window=vw))["liquidity"].to_numpy()
    dv = c * v
    t = 12
    w = dv[t - vw + 1:t + 1, 1]
    w = w[~np.isnan(w)]
    assert len(w) == 8
    np.testing.assert_allclose(liq[t, 1], math.log(np.median(w)), atol=1e-12)
    np.testing.assert_allclose(liq[t, 0], math.log(np.median(dv[t - vw + 1:t + 1, 0])), atol=1e-12)
    assert np.isnan(liq[29, 2]) and np.isfinite(liq[35, 2])                  # log(0) -> -inf -> NaN, window full again
    assert np.isnan(liq[3, 0]) and not np.isnan(liq[4, 0])                    # warm-up: 5 dollar volumes (rows 0-4; row 0 has a price and volume)
    # without a volume frame the factor is absent (three factors only)
    assert set(F.factor_panels(make_panel(c), _p(vol_window=vw))) == {"momentum", "reversal", "low_volatility"}


# ------------------------------------------------------------------------------------------------ A5 forward return
def test_A5_forward_return_is_the_hand_price_ratio_and_nan_across_gaps_or_masks():
    T, N, h = 30, 3, 3
    _, c = _simple_panel(T=T, N=N, seed=12)
    c = c.copy()
    c[12, 0] = np.nan                                                        # returns 12 and 13 of asset 0 unusable
    wh = np.zeros((T, N), dtype=bool)
    wh[20, 1] = True                                                         # return 20 of asset 1 withheld
    fwd = forward_returns(make_panel(c, wh), h).to_numpy()
    for j, bad in ((0, {12, 13}), (1, {20}), (2, set())):
        for t in range(T):
            win = set(range(t + 1, t + h + 1))
            if t + h >= T or (win & bad):
                assert np.isnan(fwd[t, j]), (t, j)
            else:
                np.testing.assert_allclose(fwd[t, j], c[t + h, j] / c[t, j] - 1.0, atol=1e-12)
    # an asset 0 window that straddles the gap on its far side is NaN: t = 9..12 for h = 3
    assert np.isnan(fwd[[9, 10, 11, 12], 0]).all() and not np.isnan(fwd[8, 0]) and not np.isnan(fwd[14, 0])


# ------------------------------------------------------------------------------------------------ A6 IC
def _frames(f_rows, y_rows):
    idx = pd.RangeIndex(len(f_rows))
    cols = [f"S{j}" for j in range(len(f_rows[0]))]
    return pd.DataFrame(f_rows, index=idx, columns=cols), pd.DataFrame(y_rows, index=idx, columns=cols)


def test_A6_ic_hand_value_ties_and_threshold():
    f, y = _frames([[1, 2, 3, 4, 5]], [[.01, .03, .02, .05, .04]])
    ev = F.evaluate(f, y, 1, 3)
    assert ev.loc[0, "ic"] == pytest.approx(0.8, abs=1e-12)                   # 1 - 6 * 4 / (5 * 24)
    assert ev.loc[0, "spread"] == pytest.approx(0.045 - 0.01, abs=1e-12)      # buckets by ceil(rank/5*3): top = ranks 4,5
    f, y = _frames([[1, 2, 3, 4]], [[1, 1, 2, 2]])                           # tied forward returns: average ranks
    assert F.evaluate(f, y, 1, 2).loc[0, "ic"] == pytest.approx(4 / math.sqrt(20), abs=1e-12)
    # threshold max(3, q): two names never evaluated; three names evaluated for q = 3; q = 5 needs five
    f, y = _frames([[1, 2, np.nan, np.nan, np.nan]], [[.1, .2, .3, .4, .5]])
    assert len(F.evaluate(f, y, 1, 2)) == 0
    f, y = _frames([[1, 2, 3, np.nan, np.nan]], [[.1, .3, .2, .4, .5]])
    assert len(F.evaluate(f, y, 1, 3)) == 1 and len(F.evaluate(f, y, 1, 5)) == 0
    # a name with a missing forward return is dropped from both sides
    f, y = _frames([[1, 2, 3, 4]], [[.1, np.nan, .3, .2]])
    got = F.evaluate(f, y, 1, 2).loc[0]
    assert got["n"] == 3 and got["ic"] == pytest.approx(own_spearman([1, 3, 4], [.1, .3, .2]), abs=1e-12)
    # a constant factor has no rank correlation: ic is missing (None), the row is still counted
    f, y = _frames([[2, 2, 2, 2]], [[.1, .2, .3, .4]])
    ev = F.evaluate(f, y, 1, 2)
    assert len(ev) == 1 and pd.isna(ev.loc[0, "ic"])


def test_A6_evaluation_rows_are_every_rebalance_th_row_and_ic_equals_own_rank_correlation():
    rng = np.random.default_rng(21)
    f = pd.DataFrame(rng.normal(size=(23, 6)))
    y = pd.DataFrame(rng.normal(size=(23, 6)))
    y.iloc[4, 2] = np.nan
    f.iloc[9, :4] = np.nan                                                    # only 2 names left at row 9: skipped
    f.index = y.index = pd.Index(pd.date_range("2024-01-01", periods=23).date)
    ev = F.evaluate(f, y, 3, 3)
    assert list(ev["session"]) == [d.isoformat() for k, d in enumerate(f.index) if k % 3 == 0 and k != 9]
    for _, row in ev.iterrows():
        i = [d.isoformat() for d in f.index].index(row["session"])
        ok = ~(np.isnan(f.iloc[i].to_numpy()) | np.isnan(y.iloc[i].to_numpy()))
        assert row["ic"] == pytest.approx(own_spearman(f.iloc[i].to_numpy()[ok], y.iloc[i].to_numpy()[ok]), abs=1e-12)
        assert row["spread"] == pytest.approx(own_spread(f.iloc[i].to_numpy()[ok], y.iloc[i].to_numpy()[ok], 3), abs=1e-12)


# ------------------------------------------------------------------------------------------------ A7 / J6 spread
def test_A7_spread_hand_value_q_equals_two_and_three_with_uneven_buckets():
    f, y = _frames([[3, 1, 2, 6, 5, 4]], [[.03, .01, .02, .06, .05, .04]])    # forward return increasing in factor
    assert F.evaluate(f, y, 1, 3).loc[0, "spread"] == pytest.approx((.06 + .05) / 2 - (.01 + .02) / 2, abs=1e-12)
    assert F.evaluate(f, y, 1, 2).loc[0, "spread"] == pytest.approx((.06 + .05 + .04) / 3 - (.01 + .02 + .03) / 3, abs=1e-12)
    # n = 7, q = 3: ceil(rank*3/7) gives buckets 1,1,1,2,2,3,3 (3 low, 2 middle, 2 high), by hand
    f, y = _frames([[1, 2, 3, 4, 5, 6, 7]], [[.0, .1, .2, .3, .4, .5, .6]])
    assert F.evaluate(f, y, 1, 3).loc[0, "spread"] == pytest.approx((.5 + .6) / 2 - (.0 + .1 + .2) / 3, abs=1e-12)


def _tie_case(order):
    f_all_tied = np.array([1.0] * 6)
    y = np.array([.01, .02, .03, .04, .05, .06])
    f, yy = _frames([list(f_all_tied[order])], [list(y[order])])
    return F.evaluate(f, yy, 1, 3).loc[0]


def _same_or_both_nan(a, b):
    """Correct behaviour for tied factor values: the spread does not depend on column order. A repair may return NaN
    (undefined) instead of a number, but only if BOTH orders give NaN; a number in one order and NaN in the other fails."""
    if pd.isna(a) or pd.isna(b):
        return bool(pd.isna(a) and pd.isna(b))
    return a == pytest.approx(b, abs=1e-12)


def test_J6_spread_is_invariant_to_column_order_when_factor_values_tie():
    a = _tie_case(np.arange(6))
    b = _tie_case(np.arange(6)[::-1])
    assert _same_or_both_nan(a["spread"], b["spread"]), (a["spread"], b["spread"])
    # partial tie across the bucket boundary (q = 2): the same data with the two tied names exchanged
    f, y = _frames([[1, 2, 2, 3]], [[.1, .4, .2, .3]])
    f3, y3 = _frames([[1, 2, 2, 3]], [[.1, .2, .4, .3]])
    s1, s2 = F.evaluate(f, y, 1, 2).loc[0, "spread"], F.evaluate(f3, y3, 1, 2).loc[0, "spread"]
    assert _same_or_both_nan(s1, s2), (s1, s2)


def test_J6_equality_helper_is_nan_aware():
    nan = float("nan")
    assert _same_or_both_nan(nan, nan) and _same_or_both_nan(0.1, 0.1 + 1e-14)
    assert not _same_or_both_nan(nan, 0.1) and not _same_or_both_nan(0.1, nan) and not _same_or_both_nan(0.04, -0.04)


def test_J6_pin_average_rank_buckets_make_tied_spreads_order_free():
    """Pin of the repaired rule (F-1a, T-017): midranks make the spread a function of the values, not the column
    order. All six factor values tied: every midrank is 3.5 and every bucket is 2, so buckets 1 and 3 are empty and
    the spread is NaN in both orders (it was +0.04 / -0.04 before the repair). A partial tie across the q = 2 boundary
    puts the tied pair in bucket 2, giving 0.2 in both orders (it was 0.0 vs 0.2). The rank IC is unchanged."""
    a, b = _tie_case(np.arange(6)), _tie_case(np.arange(6)[::-1])
    assert pd.isna(a["ic"]) and pd.isna(b["ic"])
    assert pd.isna(a["spread"]) and pd.isna(b["spread"])
    # partial tie straddling the bucket boundary (q = 2, midranks 1 | 2.5, 2.5, 4): both orders give the same spread
    f, y = _frames([[1, 2, 2, 3]], [[.1, .4, .2, .3]])
    f3, y3 = _frames([[1, 2, 2, 3]], [[.1, .2, .4, .3]])
    assert F.evaluate(f, y, 1, 2).loc[0, "spread"] == pytest.approx(0.2, abs=1e-12)
    assert F.evaluate(f3, y3, 1, 2).loc[0, "spread"] == pytest.approx(0.2, abs=1e-12)
    assert F.evaluate(f, y, 1, 2).loc[0, "ic"] == pytest.approx(own_spearman([1, 2, 2, 3], [.1, .4, .2, .3]), abs=1e-12)


# ------------------------------------------------------------------------------------------------ A8 iid t
def test_A8_iid_t_hand_value_and_degenerate_inputs():
    x = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    assert F._t(x) == pytest.approx(3.0 / (math.sqrt(2.5) / math.sqrt(5)), abs=1e-12)        # 4.242640687
    assert F._t(pd.Series([0.5, 0.5, 0.5])) is None and F._t(pd.Series([0.5])) is None and F._t(pd.Series([], dtype=float)) is None
    assert F._t(pd.Series([1.0, np.nan, 2.0, 4.0])) == pytest.approx(F._t(pd.Series([1.0, 2.0, 4.0])), abs=1e-14)


# ------------------------------------------------------------------------------------------------ A9 / J3 / P010
def test_A9_hand_example_lag_zero_and_one():
    x = [1.0, 2.0, 3.0, 4.0, 5.0]                                              # d = -2..2, g0 = 2, g1 = 0.8
    r0 = F.hac_mean(pd.Series(x), 0)
    assert r0["se_hac"] == pytest.approx(math.sqrt(2.0 / 5), abs=1e-12) and r0["t_hac"] == pytest.approx(3 / math.sqrt(0.4), abs=1e-12)
    assert r0["t_hac"] / r0["t_iid"] == pytest.approx(math.sqrt(5 / 4), abs=1e-12)          # lag 0: ddof difference only
    r1 = F.hac_mean(pd.Series(x), 1)
    assert 2.0 + 2 * (1 - 1 / 2) * 0.8 == pytest.approx(2.8)                                # S = g0 + 2 w1 g1, w1 = 1/2
    assert r1["se_hac"] == pytest.approx(math.sqrt(2.8 / 5), abs=1e-12)
    assert r1["t_hac"] == pytest.approx(3.0 / math.sqrt(0.56), abs=1e-12)                    # 4.00892...
    assert r1["p_hac"] == pytest.approx(2 * sps.t.sf(abs(r1["t_hac"]), df=4), abs=1e-14)


@pytest.mark.parametrize("n,lag,seed", [(30, 0, 1), (30, 1, 2), (50, 3, 3), (80, 3, 4), (40, 7, 5), (12, 5, 6)])
def test_J3_hac_matches_own_bartlett_quadratic_form(n, lag, seed):
    rng = np.random.default_rng(seed)
    e = rng.normal(size=n + 5)
    x = 0.1 + e[5:] + 0.6 * e[4:-1] + 0.3 * e[3:-2]                            # autocorrelated
    res = F.hac_mean(pd.Series(x), lag)
    se = own_nw_se(x, lag)
    assert res["se_hac"] == pytest.approx(se, rel=1e-12, abs=1e-14)
    assert res["t_hac"] == pytest.approx(x.mean() / se, rel=1e-12)
    assert res["p_hac"] == pytest.approx(2 * sps.t.sf(abs(x.mean() / se), df=n - 1), rel=1e-12)
    assert res["se_iid"] == pytest.approx(x.std(ddof=1) / math.sqrt(n), rel=1e-13)
    assert res["n"] == n and res["lag"] == lag


def test_P010_eq5_literal_transcription_equals_hac_mean():
    """P010 eq. (4)-(5), page 3: S = Om0 + sum_{j=1..m} w(j,m)[Om_j + Om_j'], w = 1 - j/(m+1), Om_j = sum_{t=j+1..T}
    h_t h_{t-j}'/T (1-based). For the sample mean h_t = x_t - theta (H = -1, W = 1) the paper's V reduces to S, and the
    variance of the mean is S/T (S is the covariance of sqrt(T)(theta_hat - theta))."""
    rng = np.random.default_rng(31)
    for T, m in ((25, 2), (60, 3), (100, 6)):
        e = rng.normal(size=T + 2)
        x = 0.05 + e[2:] + 0.5 * e[1:-1] + 0.25 * e[:-2]
        h = x - x.mean()
        omega = lambda j: sum(h[t - 1] * h[t - 1 - j] for t in range(j + 1, T + 1)) / T    # 1-based t as in the paper
        S = omega(0) + sum((1.0 - j / (m + 1)) * (omega(j) + omega(j)) for j in range(1, m + 1))
        var_mean = S / T
        res = F.hac_mean(pd.Series(x), m)
        assert res["se_hac"] ** 2 == pytest.approx(var_mean, rel=1e-12)
        assert res["se_hac"] == pytest.approx(own_nw_se(x, m), rel=1e-12)
        assert S >= 0                                                              # the paper's point: Bartlett keeps it PSD


def test_P010_positive_semidefinite_even_when_the_naive_truncated_estimator_is_negative():
    """The paper motivates Bartlett weights by positive semidefiniteness. A strongly alternating series makes the
    unweighted truncated sum (eq. (4)) negative while the engine's variance stays non-negative."""
    x = np.array([1.0, -1.0] * 6 + [0.3])
    d = x - x.mean()
    n, L = len(x), 3
    naive = float(d @ d) / n + 2 * sum(float(d[l:] @ d[:-l]) / n for l in range(1, L + 1))
    assert naive < 0
    res = F.hac_mean(pd.Series(x), L)
    assert res["se_hac"] >= 0 and res["se_hac"] == pytest.approx(own_nw_se(x, L), rel=1e-12, abs=1e-14)


@pytest.mark.live_data   # T-029: reads the paper library outside the repository, so only `--live-data` runs it
def test_P010_source_hash_is_the_registered_one():
    if not LIVE_P010.exists():
        pytest.skip("paper library not available on this machine")
    import hashlib
    assert hashlib.sha256(LIVE_P010.read_bytes()).hexdigest() == P010_SHA


def test_A9_edge_cases_few_points_nan_input_note_and_zero_variance():
    assert F.hac_mean(pd.Series([], dtype=float), 2)["mean"] is None
    one = F.hac_mean(pd.Series([0.2]), 2)
    assert one["t_hac"] is None and "fewer than two" in one["note"]
    nan_in = F.hac_mean(pd.Series([0.1, np.nan, 0.3, 0.2, np.nan, 0.5]), 1)
    assert nan_in["n"] == 4 and nan_in["mean"] == pytest.approx(0.275, abs=1e-14)
    short = F.hac_mean(pd.Series([0.1, 0.4, 0.2]), 5)                         # more lags than points
    assert "fewer points than lags" in short["note"]
    x = np.array([0.1, 0.4, 0.2])
    assert short["se_hac"] == pytest.approx(own_nw_se(x, 5), rel=1e-12)       # weights still 1 - l/(L+1) with L = 5
    const = F.hac_mean(pd.Series([0.3] * 5), 2)
    assert const["t_hac"] is None and const["p_hac"] is None and const["se_hac"] == 0


def test_J3_lag_rule_matches_the_dependence_structure_of_overlapping_windows():
    """ICs at rows i and i + k*rebalance have forward windows (i, i+h] and (i+k*reb, i+k*reb+h] that overlap iff
    k*reb < h, so the dependence reaches max{k : k*reb < h} = ceil(h/reb) - 1 lags (0 when h <= reb)."""
    for h in range(1, 31):
        for reb in range(1, 13):
            k = 0
            while (k + 1) * reb < h:
                k += 1
            assert F.overlap_lag(h, reb) == k, (h, reb)
    assert F.overlap_lag(5, 5) == 0 and F.overlap_lag(20, 5) == 3 and F.overlap_lag(20, 7) == 2 and F.overlap_lag(1, 5) == 0


def test_A9_student_t_df_n_minus_1_is_a_convention_p_value_differs_from_normal_pin():
    """Convention / disclosure: p uses Student-t with n-1 df although NW is asymptotically normal and, with lag L, the
    effective information is nearer n/(L+1) blocks. Quantified at n = 20 and n = 60 for t_hac = 2.0 (hand: normal 0.0455)."""
    for n, t_p_expected in ((20, 2 * sps.t.sf(2.0, 19)), (60, 2 * sps.t.sf(2.0, 59))):
        normal = 2 * sps.norm.sf(2.0)
        assert normal == pytest.approx(0.04550026, abs=1e-8)
        assert t_p_expected > normal
    assert 2 * sps.t.sf(2.0, 19) == pytest.approx(0.0603, abs=1e-3)           # 32 % above the normal p at n = 20
    # the engine's p equals the t(n-1) p exactly (verified generally in test_J3_hac_matches_own_bartlett_quadratic_form)
    rng = np.random.default_rng(8)
    x = rng.normal(0.4, 1.0, 20)
    res = F.hac_mean(pd.Series(x), 1)
    assert res["p_hac"] == pytest.approx(2 * sps.t.sf(abs(res["t_hac"]), 19), rel=1e-12)
    assert res["p_hac"] > 2 * sps.norm.sf(abs(res["t_hac"]))


# ------------------------------------------------------------------------------------------------ own pipeline
def own_engine_table(panel, p):
    """Own end-to-end computation of the ic_summary columns the spec fixes (A5, A6, A8-A11) from raw closes."""
    c, wh, v = arrays(panel)
    fac = own_factors(c, wh, v, p["lookback"], p["skip"], p["reversal_window"], p["vol_window"])
    T = len(c)
    n_train = int(T * p["train_fraction"])
    reb, q = p["rebalance"], p["quantiles"]
    out = []
    for h in sorted({int(x) for x in p["horizons"]}):
        K = own_windows(h, reb)
        fwd = own_forward(c, wh, h)
        fwd_tr = fwd[:n_train].copy()
        fwd_tr[max(0, n_train - h):] = np.nan                                  # no training window reads a holdout price
        for name, f in fac.items():
            rows, ic, spr = own_ic_series(f, fwd, reb, q)
            _, ic_tr, _ = own_ic_series(f[:n_train], fwd_tr, reb, q)
            _, ic_ho, _ = own_ic_series(f[n_train:], fwd[n_train:], reb, q)
            full = own_summary(ic, K)
            tr, ho = own_summary(ic_tr, K), own_summary(ic_ho, K)
            x = np.array([a for a in ic if a is not None])
            out.append({"factor": name, "horizon": h, "points": len(rows), "ic_mean": full["mean"], "ic_t_hac": full["t_hac"],
                        "ic_p_hac": full["p_hac"], "ic_t": (x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))) if len(x) > 1 and x.std(ddof=1) > 0 else None,
                        "ic_hit_rate": float((x > 0).mean()), "spread_mean": float(np.mean(spr)),
                        "train_points": tr["n"], "train_ic_mean": tr["mean"], "train_ic_t_hac": tr["t_hac"],
                        "train_ic_p_hac": tr["p_hac"], "holdout_points": ho["n"], "holdout_ic_mean": ho["mean"],
                        "holdout_ic_t_hac": ho["t_hac"], "hac_df": full["df"], "train_hac_df": tr["df"],
                        "holdout_hac_df": ho["df"]})
    return pd.DataFrame(out), fac


def _same(a, b, tol):
    a, b = pd.to_numeric(pd.Series(a), errors="coerce").to_numpy(float), pd.to_numeric(pd.Series(b), errors="coerce").to_numpy(float)
    assert (np.isnan(a) == np.isnan(b)).all(), (a, b)
    m = ~np.isnan(a)
    assert np.allclose(a[m], b[m], rtol=tol, atol=tol), (a[m], b[m])


P_REB1 = _p(lookback=30, skip=5, reversal_window=4, vol_window=20, horizons=[1, 5, 20], rebalance=1, quantiles=3,
            train_fraction=0.7)


@pytest.mark.parametrize("key,p,panel", [("main", MP, MAIN), ("reb1", P_REB1, SMALL)])
def test_A5_A6_A8_A9_A10_engine_table_equals_own_end_to_end_pipeline(key, p, panel):
    """Factors (A1-A4 per-cell loops), forward returns (A5), IC and spread (A6, A7), iid t (A8), the EWC t and p (own double-loop transcription; T-044, was NW in
    T-010), the
    train truncation and phase of the holdout sampling (A10) all recomputed in this file from raw closes. For
    rebalance = 1 and h in {1, 5, 20} every possible train boundary row is evaluated, so an off-by-one in the
    truncation changes train_points / train_ic_mean."""
    res = run_main(p, panel, key)
    ic = res.artifacts["ic_summary"]
    mine, _ = own_engine_table(panel, p)
    assert list(ic["factor"]) == list(mine["factor"]) and list(ic["horizon"]) == list(mine["horizon"])
    for col in ("points", "train_points", "holdout_points", "hac_df", "train_hac_df", "holdout_hac_df"):
        assert list(ic[col]) == list(mine[col]), col
    for col in ("ic_mean", "ic_t", "ic_t_hac", "ic_p_hac", "ic_hit_rate", "spread_mean", "train_ic_mean", "train_ic_t_hac",
                "train_ic_p_hac", "holdout_ic_mean", "holdout_ic_t_hac"):
        _same(ic[col], mine[col], 1e-12)


def test_A1_to_A4_factor_panels_equal_own_per_cell_loops_on_the_main_panel():
    c, wh, v = arrays(MAIN)
    fp = F.factor_panels(MAIN, MP)
    mine = own_factors(c, wh, v, 30, 5, 4, 20)
    assert set(fp) == set(mine)
    for k in fp:
        close_enough(fp[k].to_numpy(), mine[k], 1e-12)


# ------------------------------------------------------------------------------------------------ A10 / J4
def _train_cols(ic):
    cols = [c for c in ic.columns if c.startswith("train_") or c in ("selected_on_training", "hac_df")]
    return ic[cols]


def _perturb(panel, rows, seed=0, close=True, volume=True):
    rng = np.random.default_rng(seed)
    c, v = panel.close.copy(), None if panel.volume is None else panel.volume.copy()
    if close:
        c.iloc[rows] = c.iloc[rows].to_numpy() * rng.uniform(0.5, 2.0, c.iloc[rows].shape)
    if volume and v is not None:
        v.iloc[rows] = v.iloc[rows].to_numpy() * rng.uniform(0.2, 5.0, v.iloc[rows].shape)
    return ResearchPanel("SYNTHETIC", c, panel.withheld, v)


def test_J4_perturbing_every_close_and_volume_from_the_split_leaves_every_train_figure_bit_identical():
    n_train = int(len(SMALL.sessions) * 0.7)
    base = run_main(P_REB1, SMALL, "reb1")
    full = None
    for rows, label in ((slice(n_train, None), "everything from the first holdout session"),
                        (slice(n_train, n_train + 1), "only the first holdout session")):
        pert = F.run(_perturb(SMALL, rows, seed=3), P_REB1, None, None)
        full = pert if full is None else full
        pd.testing.assert_frame_equal(_train_cols(base.artifacts["ic_summary"]), _train_cols(pert.artifacts["ic_summary"]),
                                      check_exact=True, obj=label)
        for k in ("strongest_factor", "strongest_train_ic_mean", "strongest_train_ic_t_hac", "strongest_train_ic_p_hac",
                  "strongest_train_ic_p_holm", "train_last_session", "holdout_first_session"):
            assert base.summary[k] == pert.summary[k], k
    # the holdout figures themselves do change (the perturbation is not vacuous)
    assert not np.allclose(base.artifacts["ic_summary"]["holdout_ic_mean"].to_numpy(float),
                           full.artifacts["ic_summary"]["holdout_ic_mean"].to_numpy(float), equal_nan=True)


@pytest.mark.parametrize("h", [1, 5, 20])
def test_J4_boundary_the_last_training_close_is_used_and_the_first_holdout_close_is_not(h):
    p = {**P_REB1, "horizons": [h]}
    n_train = int(len(SMALL.sessions) * 0.7)
    base = F.run(SMALL, p, None, None).artifacts["ic_summary"]
    after = F.run(_perturb(SMALL, slice(n_train, n_train + 1), seed=4), p, None, None).artifacts["ic_summary"]
    pd.testing.assert_frame_equal(_train_cols(base), _train_cols(after), check_exact=True)
    c = SMALL.close.copy()
    c.iloc[n_train - 1] = c.iloc[n_train - 1].to_numpy() * np.array([0.5, 2.0, 0.6, 1.8, 0.7])   # scramble the ranking
    hit = F.run(ResearchPanel("SYNTHETIC", c, SMALL.withheld, SMALL.volume), p, None, None).artifacts["ic_summary"]
    assert (base["train_ic_mean"].to_numpy(float) != hit["train_ic_mean"].to_numpy(float)).any(), \
        "the last training close is never read: the training window is cut too early"


def test_J4_split_arithmetic_and_labels():
    res = run_main()
    n = len(MAIN.sessions)
    n_train = int(n * 0.7)
    assert res.summary["train_sessions"] == n_train and res.summary["holdout_sessions"] == n - n_train
    assert res.summary["train_last_session"] == MAIN.sessions[n_train - 1].isoformat()
    assert res.summary["holdout_first_session"] == MAIN.sessions[n_train].isoformat()


# ------------------------------------------------------------------------------------------------ A11 / J7 Holm
def test_A11_J7_holm_hand_example_and_engine_family_equals_own_holm():
    hand = own_holm([0.01, 0.04, 0.03, 0.005])                                 # sorted .005,.01,.03,.04 -> .02,.03,.06,.04->.06
    np.testing.assert_allclose(hand, [0.03, 0.06, 0.06, 0.02], atol=1e-15)
    ic = run_main().artifacts["ic_summary"]
    tested = ic["train_ic_p_hac"].notna().to_numpy()
    assert tested.sum() == 12 and run_main().summary["family_size"] == 12      # 4 factors x 3 horizons
    mine, _ = own_engine_table(MAIN, MP)                                       # p-values from the own pipeline
    own = own_holm(mine["train_ic_p_hac"].to_numpy(float))
    np.testing.assert_allclose(ic["train_ic_p_holm"].to_numpy(float), own, rtol=1e-10, atol=1e-12)
    assert (own >= mine["train_ic_p_hac"].to_numpy(float) - 1e-15).all()


def test_A11_family_excludes_untestable_combinations_and_without_volume_has_three_factors():
    p = _p(lookback=30, skip=5, reversal_window=4, vol_window=20, horizons=[1, 5], rebalance=3)
    novol = ResearchPanel("SYNTHETIC", MAIN.close, MAIN.withheld, None)
    res = F.run(novol, p, None, None)
    ic = res.artifacts["ic_summary"]
    assert set(ic["factor"]) == {"momentum", "reversal", "low_volatility"} and res.summary["family_size"] == 6
    np.testing.assert_allclose(ic["train_ic_p_holm"].to_numpy(float), own_holm(ic["train_ic_p_hac"].to_numpy(float)),
                               rtol=1e-10, atol=1e-12)


# ------------------------------------------------------------------------------------------------ A12 / J7 exposures
def own_exposures(panel, p):
    c, wh, v = arrays(panel)
    fac = own_factors(c, wh, v, p["lookback"], p["skip"], p["reversal_window"], p["vol_window"])
    r = own_returns(c, wh)
    T, N = r.shape
    cols = {}
    for name, f in fac.items():
        s = np.full(T, np.nan)
        for d in range(1, T):
            prev, y = f[d - 1], r[d]
            ok = ~np.isnan(prev) & ~np.isnan(y)
            if ok.sum() < 3:
                continue
            k = max(1, int(ok.sum()) // 3)
            order = np.argsort(prev[ok], kind="stable")
            yy = y[ok]
            s[d] = yy[order[-k:]].mean() - yy[order[:k]].mean()
        cols[name] = s
    cols["market_equal_weight"] = np.where(np.isnan(r).any(axis=1), np.nan, r.mean(axis=1))
    X = np.column_stack(list(cols.values()))
    keep = ~np.isnan(X).any(axis=1)
    X = X[keep]
    out = []
    for j in range(N):
        y = r[keep, j]
        ok = ~np.isnan(y)
        if ok.sum() < max(30, X.shape[1] + 5):
            out.append({"note": f"only {int(ok.sum())} complete rows"})
            continue
        A = np.column_stack([np.ones(ok.sum()), X[ok]])
        beta = np.linalg.solve(A.T @ A, A.T @ y[ok])
        res = y[ok] - A @ beta
        out.append({"alpha_daily": beta[0], **{f"beta_{n}": b for n, b in zip(cols, beta[1:])},
                    "r2": 1 - float(res @ res) / float(((y[ok] - y[ok].mean()) ** 2).sum()), "rows": int(ok.sum())})
    return pd.DataFrame(out), int(keep.sum())


def test_A12_J7_exposures_equal_own_normal_equations_and_own_long_short_construction():
    res = run_main()
    eng = res.artifacts["exposures"]
    mine, nrows = own_exposures(MAIN, MP)
    assert nrows >= 30 and (eng["rows"] == nrows).all()
    for col in mine.columns:
        _same(eng[col], mine[col], 1e-12)                                       # measured max |diff| 2.2e-15


def test_A12_complete_row_rule_drops_a_date_for_every_security_when_any_return_is_missing_pin():
    """Disclosure: market = mean(skipna=False), so a date on which ANY security lacks a return leaves every security's
    regression. Every security therefore reports the same row count, whatever its own coverage. Quantified."""
    res = run_main()
    eng = res.artifacts["exposures"]
    r = own_returns(*arrays(MAIN)[:2])
    own_cov = np.sum(~np.isnan(r), axis=0)                                     # each security's own usable returns
    complete_dates = int((~np.isnan(r).any(axis=1)).sum())
    assert len(set(eng["rows"])) == 1 and int(eng["rows"].iloc[0]) <= complete_dates
    assert own_cov.min() > int(eng["rows"].iloc[0])                            # the regressions use fewer rows than any single asset has
    loss = 1 - int(eng["rows"].iloc[0]) / own_cov.max()
    assert 0.05 < loss < 0.6                                                   # measured loss for this panel recorded in the log


def test_T017_A12_exposures_disclose_the_common_row_rule():
    """Disclosure (A12): the docstring must state that the equal-weight market is ``mean(skipna=False)`` and that every
    security therefore reports the same row count (a date with any missing return leaves every regression)."""
    assert "skipna=False" in F.__doc__ and "same row count" in F.__doc__


def test_A12_guard_boundary_29_rows_refused_30_rows_fitted():
    """4 factors + market -> max(30, 5+5) = 30 rows. With lookback L the first complete long-short date is L+1, so the
    number of rows is T - 1 - L for a gap-free panel (hand): T = 51, L = 20 gives 30; T = 50 gives 29."""
    for T, expect in ((51, 30), (50, 29)):
        base = synthetic_panel(seed=5, n_assets=5, n_sessions=T)
        p = _p(lookback=20, skip=2, reversal_window=5, vol_window=10, horizons=[1], rebalance=2, quantiles=3)
        mine, nrows = own_exposures(base, p)
        assert nrows == expect == T - 1 - 20
        eng = F.run(base, p, None, None).artifacts["exposures"]
        if expect >= 30:
            assert (eng["rows"] == 30).all() and "note" not in eng.columns
            _same(eng["beta_market_equal_weight"], mine["beta_market_equal_weight"], 1e-6)
        else:
            assert eng["note"].tolist() == ["only 29 complete rows"] * 5


# ------------------------------------------------------------------------------------------------ J5 causality
@pytest.mark.parametrize("t", [40, 80, 199])
def test_J5_all_four_factors_are_causal_and_sensitive_where_they_should_be(t):
    p = _p(lookback=30, skip=5, reversal_window=4, vol_window=20)
    base = F.factor_panels(MAIN, p)
    later_c = MAIN.close.copy()
    later_c.iloc[t + 1:] = later_c.iloc[t + 1:].to_numpy() * 2.5
    later_v = MAIN.volume.copy()
    later_v.iloc[t + 1:] = later_v.iloc[t + 1:].to_numpy() * 9.0
    pert = F.factor_panels(ResearchPanel("SYNTHETIC", later_c, MAIN.withheld, later_v), p)
    for k in base:
        pd.testing.assert_frame_equal(base[k].iloc[:t + 1], pert[k].iloc[:t + 1], check_exact=True)
    assert not base["reversal"].iloc[t + 1:t + 6].equals(pert["reversal"].iloc[t + 1:t + 6])      # not vacuous
    # momentum skips `skip` sessions: a close at t-skip+1.. t never enters its value at t, the close at t - skip does
    c2 = MAIN.close.copy()
    c2.iloc[t - 4:t + 1] = c2.iloc[t - 4:t + 1].to_numpy() * 1.7                 # rows t-4 .. t = last skip sessions
    m2 = F.factor_panels(ResearchPanel("SYNTHETIC", c2, MAIN.withheld, MAIN.volume), p)["momentum"]
    # returns ending at rows t-4..t+1 change; the window ends at row t-5 -> value at t unchanged
    pd.testing.assert_series_equal(base["momentum"].iloc[t], m2.iloc[t], check_exact=True)
    c3 = MAIN.close.copy()
    c3.iloc[t - 5] = c3.iloc[t - 5].to_numpy() * 1.7
    assert not np.allclose(base["momentum"].iloc[t].to_numpy(float), F.factor_panels(
        ResearchPanel("SYNTHETIC", c3, MAIN.withheld, MAIN.volume), p)["momentum"].iloc[t].to_numpy(float), equal_nan=True)
    # price-only factors ignore volume entirely
    v_only = ResearchPanel("SYNTHETIC", MAIN.close, MAIN.withheld, MAIN.volume * 3.0)
    pv = F.factor_panels(v_only, p)
    for k in ("momentum", "reversal", "low_volatility"):
        pd.testing.assert_frame_equal(base[k], pv[k], check_exact=True)
    assert np.allclose((pv["liquidity"] - base["liquidity"]).stack(), math.log(3.0), atol=1e-12)


# ------------------------------------------------------------------------------------------------ J8 selection / labels
def test_T017_all_tied_cross_sections_report_no_spread():
    """F-1a follow-through: average-rank buckets put an all-tied cross-section entirely in the middle bucket, so no
    bucket 1 or q exists and every session's spread is NaN (it used to be an arbitrary +-0.04 that depended on column
    order). ``evaluate`` is read directly; the ic_summary column then carries no finite spread. The row value passes
    through ``_num`` before the frame; pandas stores a float column, so NaN (not a number) is what a caller sees."""
    T, N = 40, 4
    idx = pd.Index(pd.date_range("2024-01-01", periods=T, freq="D"), name="session")
    cols = [f"A{i}" for i in range(N)]
    close = pd.DataFrame(np.full((T, N), 100.0), index=idx, columns=cols)
    withheld = pd.DataFrame(False, index=idx, columns=cols)
    panel = ResearchPanel("SYNTHETIC", close, withheld)
    p = _p(lookback=5, skip=0, reversal_window=5, vol_window=10, horizons=[1], rebalance=1,
           quantiles=3, train_fraction=0.5)
    ev = F.evaluate(F.factor_panels(panel, p)["momentum"], forward_returns(panel, 1), 1, 3)
    assert len(ev) == T - 6                                              # rows 0-4 lack a factor, row 39 lacks a forward return
    assert ev["spread"].isna().all()
    res = F.run(panel, p, None, None)
    ic = res.artifacts["ic_summary"]
    assert set(ic["factor"]) == {"momentum", "reversal", "low_volatility"}   # no volume -> no liquidity row
    assert pd.isna(pd.to_numeric(ic["spread_mean"], errors="coerce")).all()
    assert res.summary["strongest_factor"] is None and res.summary["strongest_ic_mean"] is None


def test_T017_J8_strongest_labels_name_full_sample_versus_training():
    """Disclosure (J8): the docstring must say that ``strongest_ic_*`` are FULL-SAMPLE (training + holdout) figures and
    that ``strongest_train_*`` are the training window only, so the two are not read as the same quantity."""
    text = F.__doc__ + " " + " ".join(F.SPEC.limitations)
    assert "FULL-SAMPLE" in text
    assert "``strongest_train_*`` are the training window only" in text


def own_argmin_train_p(mine):
    """T-046 oracle: the first row, in table order, with the smallest training p among rows that have one."""
    p = mine["train_ic_p_hac"].to_numpy(float)
    best = None
    for i, v in enumerate(p):
        if not np.isnan(v) and (best is None or v < p[best]):
            best = i
    return best


@pytest.mark.parametrize("key,p,panel", [("main", MP, MAIN), ("reb1", P_REB1, SMALL),
                                         ("t046", _p(lookback=20, skip=2, reversal_window=4, vol_window=20, horizons=[1, 5, 20],
                                                     rebalance=2), synthetic_panel(seed=17, n_assets=6, n_sessions=240))])
def test_J8_selection_is_the_smallest_training_p_among_tested_rows_and_exactly_one_row(key, p, panel):
    """T-046 (was: argmax of |train_ic_mean|). The argmin is computed here from the own-pipeline table, on three panels."""
    res = run_main(p, panel, key)
    ic = res.artifacts["ic_summary"]
    mine, _ = own_engine_table(panel, p)
    i = own_argmin_train_p(mine)
    assert i is not None and ic["selected_on_training"].sum() == 1 and bool(ic.loc[i, "selected_on_training"])
    assert res.summary["strongest_factor"] == f"{mine.loc[i, 'factor']} h{int(mine.loc[i, 'horizon'])}"
    assert res.summary["strongest_train_ic_mean"] == pytest.approx(mine.loc[i, "train_ic_mean"], rel=1e-10)
    assert res.summary["strongest_holdout_ic_mean"] == pytest.approx(mine.loc[i, "holdout_ic_mean"], rel=1e-10)
    pv = mine["train_ic_p_hac"].to_numpy(float)
    ok = ~np.isnan(pv)
    holm = own_holm(pv[ok])
    assert res.summary["strongest_train_ic_p_holm"] == pytest.approx(holm[ok[:i].sum()], rel=1e-9)
    assert res.summary["strongest_train_ic_p_holm"] == pytest.approx(holm.min(), rel=1e-9)         # the family's smallest Holm p


def test_J8_pin_strongest_ic_figures_are_full_sample_including_the_holdout_not_training_only():
    """Disclosure (no defect in the choice, which uses training only): ``strongest_ic_mean`` / ``strongest_ic_t`` /
    ``strongest_ic_t_hac`` are computed over ALL sessions (training + holdout) for the train-selected combination;
    only the ``strongest_train_*`` / ``strongest_holdout_*`` keys are windowed, and the summary's 'selected on' text
    names the factor, not these figures. Verified: they equal the own full-sample IC mean and differ from the
    training-only mean, and a holdout-only perturbation changes them while the selection and the train_* figures do not."""
    p = _p(lookback=30, skip=5, reversal_window=4, vol_window=20, horizons=[5], rebalance=3)
    n_train = int(len(MAIN.sessions) * 0.7)
    res = F.run(MAIN, p, None, None)
    mine, _ = own_engine_table(MAIN, p)
    i = own_argmin_train_p(mine)
    assert res.summary["strongest_ic_mean"] == pytest.approx(mine.loc[i, "ic_mean"], rel=1e-10)
    assert res.summary["strongest_ic_t_hac"] == pytest.approx(mine.loc[i, "ic_t_hac"], rel=1e-10)
    assert mine.loc[i, "holdout_ic_t_hac"] is not None and np.isfinite(mine.loc[i, "holdout_ic_t_hac"])
    assert res.summary["strongest_holdout_ic_t_hac"] == pytest.approx(mine.loc[i, "holdout_ic_t_hac"], rel=1e-10)
    assert res.summary["strongest_ic_mean"] != pytest.approx(res.summary["strongest_train_ic_mean"], abs=1e-6)
    pert = F.run(_perturb(MAIN, slice(n_train, None), seed=9), p, None, None)
    assert pert.summary["strongest_factor"] == res.summary["strongest_factor"]
    assert pert.summary["strongest_train_ic_mean"] == res.summary["strongest_train_ic_mean"]
    assert pert.summary["strongest_ic_mean"] != res.summary["strongest_ic_mean"]
    assert "training window only" in res.summary["strongest_factor_selected_on"]


def test_A_factor_rank_correlation_is_a_pooled_rank_correlation_over_all_dates_and_assets_pin():
    """Custom (no paper): ``factor_rank_correlation`` ranks every date x asset cell in one pool (time-series level
    differences included) and takes the Pearson correlation of those ranks. Verified against an own pooled computation;
    it is not an average of cross-sectional rank correlations (difference recorded in the log)."""
    res = run_main()
    corr = res.artifacts["factor_rank_correlation"]
    fp = F.factor_panels(MAIN, MP)
    c, wh, v = arrays(MAIN)
    mine = own_factors(c, wh, v, 30, 5, 4, 20)
    names = list(fp)
    cells = np.column_stack([mine[k].reshape(-1) for k in names])
    cells = cells[~np.isnan(cells).any(axis=1)]
    ranks = np.column_stack([own_avg_rank(cells[:, j]) for j in range(cells.shape[1])])
    for a, na in enumerate(names):
        for b, nb in enumerate(names):
            assert corr.loc[na, nb] == pytest.approx(float(np.corrcoef(ranks[:, a], ranks[:, b])[0, 1]), abs=1e-10)
    # the cross-sectional average differs (quantified): low_volatility vs liquidity as the example
    xs = []
    for t in range(len(c)):
        ok = ~np.isnan(mine["low_volatility"][t]) & ~np.isnan(mine["liquidity"][t])
        if ok.sum() >= 4:
            xs.append(own_spearman(mine["low_volatility"][t][ok], mine["liquidity"][t][ok]))
    xs = [a for a in xs if a is not None]
    assert len(xs) > 50 and abs(np.mean(xs) - corr.loc["low_volatility", "liquidity"]) > 0.0


# ------------------------------------------------------------------------------------------------ J9 calibration
J9_REPS, J9_NOMINAL = 240, 0.05
J9_SE = math.sqrt(J9_NOMINAL * (1 - J9_NOMINAL) / J9_REPS)
J9_HAC_MAX = 2 * J9_NOMINAL + 2 * J9_SE            # declared before running (VERIFIER_LOG.md)
J9_IID_MIN = J9_NOMINAL + 3 * J9_SE
_J9 = {}


def test_T017_F2_hac_calibration_is_disclosed_as_liberal_and_the_repair_is_stated():
    """The retained Newey-West estimator is still liberal for persistent factors at the default settings (measured
    14.58 % at nominal 5 %, declared bound 12.8 %); since T-044 the text attributes that to ``hac_mean`` and states the
    EWC repair of the engine's reported inference with its measured rates (4.86 / 5.40 / 5.00 / 5.90 / 5.20 %)."""
    text = F.__doc__ + " " + (F.hac_mean.__doc__ or "") + " " + " ".join(F.SPEC.limitations)
    assert "liberal" in text
    assert "14.58" in text and "12.8" in text
    assert "anti-conservative" in text
    assert "no longer used for the engine's reported p-values" in F.hac_mean.__doc__
    mod = " ".join(F.__doc__.split())
    ewc = " ".join(F.ewc_mean.__doc__.split())
    lim = " ".join(" ".join(F.SPEC.limitations).split())
    for where in (mod, ewc, lim):
        where = where.replace("Reduced to nominal", "reduced to nominal").replace("h/rebalance", "h / rebalance")
        for needle in ("reduced to nominal at the measured designs with L = ceil(h / rebalance) - 1 <= 3",
                       "reduced but not removed at longer overlap", "6.5 %", "8.0 %", "7.0 %", "20.0 / 28.6 / 12.0 %",
                       "53 %", "anti-conservative", "4.86 %", "5.40 %", "5.00 %", "5.90 %", "5.20 %"):
            assert needle in where, needle
    assert "equal-weighted cosine" in mod and "Lazarus" in mod and "floor(0.4 n^(2/3))" in mod
    assert "Lazarus" in ewc and "16 IC points" in ewc and "nearly uninformative" in ewc and "about 20" not in ewc
    for where in (mod, ewc, lim, " ".join(F.hac_mean.__doc__.split())):
        assert "repaired" not in where
    assert J9_HAC_MAX == pytest.approx(0.128, abs=1e-3)                      # 0.1281366: bound not moved by the disclosure


def _j9_rates(factor, T, reps, h=20, reb=5, N=20):
    key = (factor, T, reps)
    if key in _J9:
        return _J9[key]
    p = _p(lookback=60, skip=5, reversal_window=5, vol_window=20)
    lag = F.overlap_lag(h, reb)
    iid = hac = valid = 0
    for rep in range(reps):
        rng = np.random.default_rng(910_000 + rep)
        c = 100.0 * np.exp(np.cumsum(rng.normal(0, 0.02, (T, N)), axis=0))
        panel = make_panel(c)
        f = F.factor_panels(panel, p)[factor]
        ev = F.evaluate(f, forward_returns(panel, h), reb, 3)
        res = F.hac_mean(ev["ic"], lag)
        if res["t_hac"] is None:
            continue
        valid += 1
        iid += 2 * sps.t.sf(abs(res["t_iid"]), df=res["n"] - 1) < J9_NOMINAL
        hac += res["p_hac"] < J9_NOMINAL
    _J9[key] = (iid / valid, hac / valid, valid)
    return _J9[key]


def test_J9_preconditions_all_replications_valid_and_iid_clearly_over_rejects():
    iid, hac, valid = _j9_rates("momentum", 400, J9_REPS)
    assert valid == J9_REPS
    assert iid >= J9_IID_MIN


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-010 F-2 (MEDIUM, statistical calibration, not a software defect): pure-noise panel, persistent "
                          "factor (momentum 60/5; low_volatility also), h=20, rebalance=5, 240 reps: HAC t rejects 14.6 % "
                          "at nominal 5 % (declared bound 12.8 %), iid 31.3 %. Review explanation (replaces the verifier's "
                          "'persistence beyond the lag'): IC autocorrelation dies beyond lag 3 (.58 .30 .10, then ~ -.05) so "
                          "the lag rule is right; the excess comes from Bartlett weights .75/.5/.25 shrinking the true "
                          "lag 1-3 autocovariances plus small-sample bias (rectangular L=3: .096; Bartlett L=6: .121)")
def test_J9_declared_criterion_hac_rejection_within_twice_nominal_plus_two_mc_se():
    """STATISTICAL CALIBRATION CLAIM (not software conformance). Criteria declared before the run in VERIFIER_LOG.md:
    HAC rejection <= 2 x 0.05 + 2 se = 0.128 (se = 0.0141, 240 replications). The precondition (all replications valid,
    iid >= 0.092) is a separate passing test, so only this criterion can produce the expected failure. Note: the
    'persistent factor' choice was added after the first J9 run failed the criterion; for a non-persistent factor
    (reversal) the same criterion passes (see the informational test)."""
    iid, hac, valid = _j9_rates("momentum", 400, J9_REPS)
    assert hac <= J9_HAC_MAX, f"HAC rejection {hac:.4f} above the declared bound {J9_HAC_MAX:.4f}"


def test_J9_pin_measured_rejection_rates_noise_panels_persistent_factor():
    """Pin of the measured rates (fixed seeds 910000..): HAC improves on the iid t (it removes about 0.17 of the 0.26
    excess rejection) but remains liberal at n = 64 IC points and 3 lags (Bartlett weights shrink the true lag 1-3 autocovariances; see REVIEW_1 and the log, Revision 1)."""
    iid, hac, valid = _j9_rates("momentum", 400, J9_REPS)
    print(f"\nJ9 momentum T=400 reps={valid}: iid rejection {iid:.4f}, HAC rejection {hac:.4f} (se {J9_SE:.4f})")
    assert valid == J9_REPS
    assert iid == pytest.approx(0.3125, abs=0.01) and hac == pytest.approx(0.1458, abs=0.01)
    assert iid >= J9_IID_MIN and hac < iid and hac > J9_HAC_MAX


def test_J9_informational_contrast_factor_and_short_sample_no_pass_fail_criterion():
    """Informational (declared as such before the run): a non-persistent factor (reversal, window 5 = rebalance) gives
    ICs that stay uncorrelated even with overlapping forward windows, so the iid t is already near nominal; and a short
    sample (T = 160, about 20 IC points) where the t(n-1) HAC test is more liberal. Rates are printed and bounded only
    by sanity (0 < rate < 0.5)."""
    a = _j9_rates("reversal", 400, 30)
    b = _j9_rates("momentum", 160, 40)
    print(f"\nJ9 reversal T=400 reps={a[2]}: iid {a[0]:.4f}, HAC {a[1]:.4f}")
    print(f"J9 momentum T=160 reps={b[2]}: iid {b[0]:.4f}, HAC {b[1]:.4f}")
    for rate in (a[0], a[1], b[0], b[1]):
        assert 0.0 < rate < 0.5
