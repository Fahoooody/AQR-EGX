"""T-045 acceptance of the size-first cap on the EWC cosine terms at long overlap (``factor-evaluation/5``, B-1a).

Rule (the project's own, derived from curvature, not the paper's): ``nu = min(floor(0.4 n^(2/3)), n // (2 K))`` with
``K = ceil(h / rebalance)`` the number of overlapping forward windows per IC point; no floor at nu = 1, so a window with
``n < 2 K`` shows no test. Criteria E1-E8 were pre-registered in docs/tasks/T-045 before any capped result existed.

E1 uses a literal table written by hand and the T-044 double-loop oracle; nothing here calls ``ewc_mean`` as its own
oracle. E2 recomputes the exact variance bias from the triangular covariance in this file. E3-E5 are simulations.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps
from statsmodels.stats.multitest import multipletests

from egxlab.quant import factors as F
from egxlab.quant.momentum import forward_returns
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import validate_params


# ------------------------------------------------------------------------------------------------ independent oracles
def oracle_nu0(n: int) -> int:
    """T-044 rule by the exact integer test: largest k with 125 k^3 <= 8 n^2 (k <= 0.4 n^(2/3))."""
    k = 0
    while 125 * (k + 1) ** 3 <= 8 * n * n:
        k += 1
    return k


def oracle_nu(n: int, windows: int) -> int:
    return min(oracle_nu0(n), n // (2 * windows))


def oracle_loop(x, nu):
    """LLSW (2018) eq. (10) literally; Lam_j = sqrt(2/T) sum_t z_t cos(pi j (t - 1/2)/T), Omega = mean_j Lam_j^2."""
    T = len(x)
    mean = sum(x) / T
    z = [v - mean for v in x]
    lam = []
    for j in range(1, nu + 1):
        s = 0.0
        for t in range(1, T + 1):
            s += z[t - 1] * math.cos(math.pi * j * (t - 0.5) / T)
        lam.append(math.sqrt(2.0 / T) * s)
    omega = sum(v * v for v in lam) / nu
    se = math.sqrt(omega / T)
    t_stat = mean / se
    return lam, omega, se, t_stat, float(2 * sps.t.sf(abs(t_stat), df=nu))


def _p(**kw):
    return validate_params(F.SPEC, kw)


def _panel_of(c) -> ResearchPanel:
    idx = pd.Index(pd.bdate_range("2024-01-07", periods=len(c)).date, name="session")
    cols = [f"S{j}" for j in range(c.shape[1])]
    return ResearchPanel("SYNTHETIC", pd.DataFrame(c, index=idx, columns=cols), pd.DataFrame(False, index=idx, columns=cols))


def _noise(rng, T, N=20, sigma=0.02):
    return _panel_of(100.0 * np.exp(np.cumsum(rng.normal(0, sigma, (T, N)), axis=0)))


# ------------------------------------------------------------------------------------------------ E1 conformance
# (n, K) -> nu, written by hand from nu = min(floor(0.4 n^(2/3)), n // (2 K)); not computed from ewc_mean
E1_TABLE = {(64, 4): 6, (40, 4): 4, (60, 8): 3, (56, 12): 2, (44, 24): 0, (320, 20): 8, (28, 6): 2, (54, 6): 4,
            (124, 24): 2, (280, 60): 2, (24, 12): 1, (23, 12): 0, (125, 1): 10, (1000, 1): 40, (3375, 1): 90}


@pytest.mark.parametrize("n,K", sorted(E1_TABLE))
def test_E1_nu_equals_the_literal_table_and_the_double_loop_oracle(n, K):
    nu = E1_TABLE[(n, K)]
    for seed in range(3):
        x = np.random.default_rng(1000 * n + K + seed).normal(0.03, 0.2, n)
        r = F.ewc_mean(pd.Series(x), windows=K)
        assert r["df"] == nu and r["method"] == "EWC" and r["n"] == n
        if nu < 1:
            assert r["t_hac"] is None and r["p_hac"] is None and r["se_hac"] is None and r["note"]
            continue
        if n > 400:                       # the O(n nu) double loop is only run where it is cheap; one seed is enough
            if seed:
                continue
        lam, omega, se, t, p = oracle_loop(list(x), nu)
        np.testing.assert_allclose(r["lam"], lam, rtol=1e-10, atol=1e-13)
        assert r["omega"] == pytest.approx(omega, rel=1e-10)
        assert r["se_hac"] == pytest.approx(se, rel=1e-10)
        assert r["t_hac"] == pytest.approx(t, rel=1e-10)
        assert r["p_hac"] == pytest.approx(p, rel=1e-10)


def test_E1_with_windows_one_the_rule_is_the_t044_rule_for_every_n_from_2_to_5000():
    for n in range(2, 5001):
        x = np.random.default_rng(n).normal(size=n)
        r = F.ewc_mean(pd.Series(x), windows=1)
        assert r["df"] == oracle_nu0(n), n
        assert r["df"] == F.ewc_mean(pd.Series(x))["df"], n                     # the default is windows=1


def test_E1_where_the_cap_does_not_bind_windows_k_equals_windows_one_exactly():
    checked = 0
    for n in (16, 20, 40, 64, 125, 200, 400, 1000):
        x = pd.Series(np.random.default_rng(n).normal(0.02, 0.1, n))
        base = F.ewc_mean(x, windows=1)
        for K in range(1, 30):
            if n // (2 * K) >= oracle_nu0(n):
                assert F.ewc_mean(x, windows=K) == base, (n, K)
                checked += 1
    assert checked > 40


def test_E1_the_cap_binds_where_it_should_and_nowhere_else():
    x = pd.Series(np.random.default_rng(5).normal(size=60))
    assert F.ewc_mean(x, windows=1)["df"] == 6 and F.ewc_mean(x, windows=7)["df"] == 4      # 60 // 14
    assert F.ewc_mean(x, windows=8)["df"] == 3 and F.ewc_mean(x, windows=30)["df"] == 1
    assert F.ewc_mean(x, windows=31)["df"] == 0 and F.ewc_mean(x, windows=31)["t_hac"] is None


def test_E1_windows_below_one_raises_and_other_arguments_are_unchanged():
    x = pd.Series(np.random.default_rng(2).normal(size=30))
    for bad in (0, -1):
        with pytest.raises(ValueError):
            F.ewc_mean(x, windows=bad)
    assert F.ewc_mean(x)["df"] == oracle_nu0(30) and F.ewc_mean(pd.Series([0.2]), windows=3)["note"].startswith("fewer than two")


def test_E1_two_distinct_notes_when_there_are_no_cosine_terms():
    short = F.ewc_mean(pd.Series(np.random.default_rng(1).normal(size=3)), windows=2)
    assert short["df"] == 0 and "floor(0.4 n^(2/3)) = 0" in short["note"]                  # the T-044 note: n <= 3
    capped = F.ewc_mean(pd.Series(np.random.default_rng(1).normal(size=44)), windows=24)
    assert capped["df"] == 0 and capped["t_hac"] is None and capped["p_hac"] is None
    assert "44" in capped["note"] and "24" in capped["note"] and "floor(0.4 n^(2/3)) = 0" not in capped["note"]
    assert capped["note"] != short["note"] and capped["mean"] is not None and capped["t_iid"] is not None


# ------------------------------------------------------------------------------------------------ E6 engine
def _own_k(h, reb):
    """Number of overlapping forward windows per IC point: ceil(h / rebalance), counted (j reb < h)."""
    k = 1
    while k * reb < h:
        k += 1
    return k


def _own_windows(panel, p, name, h):
    """The three IC series of one factor x horizon, built as ``run`` builds them (training windows cut at the split)."""
    f = F.factor_panels(panel, p)[name]
    fwd = forward_returns(panel, h)
    n_train = int(len(panel.sessions) * p["train_fraction"])
    fwd_train = fwd.iloc[:n_train].copy()
    fwd_train.iloc[max(0, n_train - h):] = np.nan
    return (F.evaluate(f, fwd, p["rebalance"], p["quantiles"])["ic"],
            F.evaluate(f.iloc[:n_train], fwd_train, p["rebalance"], p["quantiles"])["ic"],
            F.evaluate(f.iloc[n_train:], fwd.iloc[n_train:], p["rebalance"], p["quantiles"])["ic"])


E6_P = dict(lookback=10, skip=0, reversal_window=5, vol_window=20, rebalance=5)


def _e6_panel():
    return _noise(np.random.default_rng(971_000), 260, N=12)


def test_E6_a_row_with_n_below_2K_has_no_test_leaves_the_family_and_each_window_uses_its_own_n():
    panel, p = _e6_panel(), _p(**E6_P, horizons=[5, 60])
    res = F.run(panel, p, None, None)
    ic = res.artifacts["ic_summary"]
    shown = {"full": ("points", "hac_df", "ic_t_hac", "ic_p_hac"),
             "train": ("train_points", "train_hac_df", "train_ic_t_hac", "train_ic_p_hac"),
             "hold": ("holdout_points", "holdout_hac_df", "holdout_ic_t_hac", None)}
    split_case = 0
    for _, row in ic.iterrows():
        h, K = int(row["horizon"]), _own_k(int(row["horizon"]), 5)
        series = _own_windows(panel, p, row["factor"], h)
        for ser, (pts, df, t, pv) in zip(series, shown.values()):
            n = int(ser.notna().sum())
            nu = oracle_nu(n, K) if n >= 2 else 0
            assert row[pts] == n and row[df] == nu, (row["factor"], h, pts, n, nu, row[df])
            assert pd.isna(row[t]) == (nu < 1), (row["factor"], h, pts)
            if pv is not None and nu < 1:
                assert pd.isna(row[pv])
        n_full, n_tr = int(series[0].notna().sum()), int(series[1].notna().sum())
        if n_tr < 2 * K <= n_full:                                 # tested on the full sample, not on the training window
            split_case += 1
            assert row["hac_df"] >= 1 and pd.notna(row["ic_p_hac"])
            assert row["train_hac_df"] == 0 and pd.isna(row["train_ic_p_hac"]) and pd.isna(row["train_ic_p_holm"])
            assert str(n_tr) in row["inference_note"] and str(K) in row["inference_note"]
    assert split_case >= 1, "the design must contain a window with n < 2K whose full sample has n >= 2K"
    tested = ic["train_ic_p_hac"].notna()
    assert 0 < int(tested.sum()) < len(ic) and res.summary["family_size"] == int(tested.sum())
    assert f"{int(tested.sum())} with a training EWC p" in res.summary["search_family"]
    assert ic.loc[~tested, "train_ic_p_holm"].isna().all()
    holm = multipletests(ic.loc[tested, "train_ic_p_hac"].to_numpy(float), method="holm")[1]
    np.testing.assert_allclose(ic.loc[tested, "train_ic_p_holm"].to_numpy(float), holm, rtol=1e-12)


def test_E6_with_no_tested_row_nothing_is_selected_and_every_strongest_figure_is_null():
    panel = _e6_panel()
    res = F.run(panel, _p(**E6_P, horizons=[120]), None, None)       # K = 24: every window of this panel has n < 2K
    ic = res.artifacts["ic_summary"]
    assert ic["train_hac_df"].eq(0).all() and ic["train_ic_p_hac"].isna().all() and res.summary["family_size"] == 0
    assert ic["train_ic_mean"].notna().all() and not ic["selected_on_training"].any()      # T-046 R2: a mean alone cannot select
    s = res.summary
    assert s["strongest_factor"] is None and s["strongest_train_ic_mean"] is None and s["strongest_ic_mean"] is None
    assert s["strongest_train_ic_p_hac"] is None and s["strongest_train_ic_p_holm"] is None and s["strongest_train_ic_t_hac"] is None
    assert "no row has a training test" in s["strongest_inference_note"]


def test_E6_t044_designs_with_the_cap_not_binding_equal_the_t044_rule_and_the_double_loop():
    panel = synthetic_panel(seed=5, n_assets=10, n_sessions=700, corr=0.1)
    p = _p(lookback=40, skip=2, horizons=[1, 5, 20], rebalance=5)
    ic = F.run(panel, p, None, None).artifacts["ic_summary"]
    seen = 0
    for _, row in ic.iterrows():
        h = int(row["horizon"])
        K = _own_k(h, 5)
        for ser, (df, t, pv) in zip(_own_windows(panel, p, row["factor"], h),
                                    (("hac_df", "ic_t_hac", "ic_p_hac"), ("train_hac_df", "train_ic_t_hac", "train_ic_p_hac"),
                                     ("holdout_hac_df", "holdout_ic_t_hac", None))):
            x = [float(v) for v in ser.dropna()]
            nu0 = oracle_nu0(len(x))
            assert len(x) // (2 * K) >= nu0 >= 1            # K <= 4 and the cap does not bind
            assert row[df] == nu0
            _, _, _, t_o, p_o = oracle_loop(x, nu0)
            assert row[t] == pytest.approx(t_o, rel=1e-10)
            if pv:
                assert row[pv] == pytest.approx(p_o, rel=1e-10)
            seen += 1
    assert seen == len(ic) * 3 > 0


def test_E6_version_is_6():
    assert F.VERSION == F.SPEC.version == "factor-evaluation/6"


# ------------------------------------------------------------------------------------------------ E2 exact bias
def exact_ratio(n: int, K: int, nu: int) -> float:
    """E[omega_hat] / (n Var(mean)) for z_t = mean of K iid normals, from the triangular covariance C[s, t] =
    max(0, 1 - |s - t| / K) (scale cancels). Independent of ``ewc_mean``: the cosine vectors c_j are built here, and
    E[lam_j^2] = (2 / n) c_j' C c_j because every c_j (j >= 1) is orthogonal to the constant, so demeaning drops out."""
    idx = np.arange(n)
    C = np.maximum(0.0, 1.0 - np.abs(idx[:, None] - idx[None, :]) / K)
    c = np.cos(math.pi * np.outer(np.arange(1, nu + 1), idx + 0.5) / n)
    num = float(np.mean((2.0 / n) * np.sum((c @ C) * c, axis=1)))
    return num / (float(np.ones(n) @ C @ np.ones(n)) / n)


def predicted_rate(nu: int, ratio: float) -> float:
    """P(|t_nu| > crit_nu * sqrt(ratio)): treats the variance bias as a pure scale (an approximation)."""
    return float(2.0 * sps.t.sf(sps.t.isf(0.025, nu) * math.sqrt(ratio), nu))


def _engine_nu(n: int, K: int) -> int:
    return F.ewc_mean(pd.Series(np.random.default_rng(n * 100 + K).normal(size=n)), windows=K)["df"]


E2_DESIGNS = {(60, 8): 0.894, (56, 12): 0.844, (124, 24): 0.864, (320, 20): 0.904, (24, 12): 0.665}


@pytest.mark.parametrize("n,K", sorted(E2_DESIGNS))
def test_E2_capped_variance_ratio_at_the_declared_designs(n, K):
    nu = _engine_nu(n, K)
    assert nu == oracle_nu(n, K) >= 1
    r = exact_ratio(n, K, nu)
    print(f"\nE2 n={n} K={K} nu={nu}: E[omega_hat]/omega = {r:.3f} (pre-registered table {E2_DESIGNS[(n, K)]}); "
          f"predicted 5 % rate {predicted_rate(nu, r):.4f}")
    assert r >= 0.66 and r == pytest.approx(E2_DESIGNS[(n, K)], abs=2e-3)


def test_E2_control_the_uncapped_rule_has_the_defect_the_measure_detects():
    r1, r2 = exact_ratio(56, 12, oracle_nu0(56)), exact_ratio(44, 24, oracle_nu0(44))
    print(f"\nE2 control uncapped: (56,12) nu={oracle_nu0(56)} ratio {r1:.3f}; (44,24) nu={oracle_nu0(44)} ratio {r2:.3f}")
    assert r1 < 0.65 and r2 < 0.30


@pytest.mark.timeout(1800)
def test_E2_capped_ratio_is_at_least_066_on_the_whole_grid():
    worst, worst_rate, cells = (9.0, None), (0.0, None), 0
    for K in (2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 30, 40, 50, 60):
        for n in sorted(set(range(max(4, 2 * K), 201)) | set(range(200, 1001, 25))):
            nu = oracle_nu(n, K)
            if nu < 1:
                continue
            assert F.ewc_mean(pd.Series(np.random.default_rng(n).normal(size=n)), windows=K)["df"] == nu
            r = exact_ratio(n, K, nu)
            cells += 1
            worst = min(worst, (r, (n, K, nu)))
            worst_rate = max(worst_rate, (predicted_rate(nu, r), (n, K, nu)), key=lambda a: a[0])
    print(f"\nE2 grid ({cells} cells, K in 15 values, n = 2K..1000): min ratio {worst[0]:.3f} at (n,K,nu)={worst[1]}; "
          f"worst predicted rate {worst_rate[0]:.4f} at {worst_rate[1]}")
    assert worst[0] >= 0.66


# ------------------------------------------------------------------------------------------------ E3 Gaussian triangular
E3_DESIGNS = [(60, 8), (56, 12), (124, 24), (320, 20), (24, 12), (32, 12)]
E3_REPS = 20_000
E3_BOUND = 0.0707
_E3: dict = {}


def _e3_rate(n: int, K: int) -> float:
    if (n, K) not in _E3:
        rej = valid = 0
        for rep in range(E3_REPS):
            e = np.random.default_rng(970_000 + rep).normal(size=n + K - 1)
            z = np.convolve(e, np.ones(K) / K, mode="valid")                  # each z_t is the mean of K iid normals
            r = F.ewc_mean(pd.Series(z), windows=K)
            if r["p_hac"] is None:
                continue
            valid += 1
            rej += r["p_hac"] < 0.05
        assert valid == E3_REPS
        _E3[(n, K)] = rej / valid
    return _E3[(n, K)]


@pytest.mark.timeout(1800)
@pytest.mark.parametrize("n,K", E3_DESIGNS)
def test_E3_gaussian_triangular_series_rejection_within_the_bound(n, K):
    rate = _e3_rate(n, K)
    nu = oracle_nu(n, K)
    pred = predicted_rate(nu, exact_ratio(n, K, nu))
    se = math.sqrt(0.05 * 0.95 / E3_REPS)
    miss = f"  PREDICTION MISS (above 0.0613 + 3 MC se = {0.0613 + 3 * se:.4f})" if rate > 0.0613 + 3 * se else ""
    print(f"\nE3 n={n} K={K} nu={nu} reps={E3_REPS} seeds 970000+: 5 % rejection {rate:.4f}, bound {E3_BOUND}, "
          f"predicted {pred:.4f}{miss}")
    assert rate <= E3_BOUND, f"rejection {rate:.4f} above the pre-registered bound {E3_BOUND}"


# ------------------------------------------------------------------------------------------------ E4 noise panels
E4_REPS = 500
E4_DESIGNS = {  # name: (factor, params, T, h, rebalance, training window only)
    "D1": ("momentum", dict(lookback=60, skip=5), 400, 40, 5, False),
    "D2": ("momentum", dict(lookback=60, skip=5), 400, 60, 5, False),
    "D3": ("low_volatility", dict(lookback=60, skip=5), 400, 60, 5, False),
    "D4": ("momentum", dict(lookback=60, skip=5), 600, 60, 10, False),
    "D5": ("momentum", dict(lookback=60, skip=5), 800, 120, 5, False),
    "D6": ("momentum", dict(lookback=60, skip=5), 400, 20, 1, False),
    "D7": ("momentum", dict(), 500, 60, 5, False),                      # the engine's default lookback and skip
    "D8": ("momentum", dict(lookback=60, skip=5), 600, 60, 5, True),    # training window as `run` builds it
}
_E4: dict = {}


def _e4(i: int, name: str):
    """(capped rejections, uncapped rejections, valid, no-test reps, mean n, mean nu) for one design."""
    if name in _E4:
        return _E4[name]
    factor, kw, T, h, reb, train_only = E4_DESIGNS[name]
    p = _p(vol_window=20, reversal_window=5, **kw)
    K = F.overlap_lag(h, reb) + 1
    cap = unc = valid = notest = 0
    ns, nus = [], []
    for rep in range(E4_REPS):
        panel = _noise(np.random.default_rng(980_000 + 10_000 * i + rep), T)
        f = F.factor_panels(panel, p)[factor]
        fwd = forward_returns(panel, h)
        if train_only:
            n_train = int(T * p["train_fraction"])
            fwd_train = fwd.iloc[:n_train].copy()
            fwd_train.iloc[max(0, n_train - h):] = np.nan
            ic = F.evaluate(f.iloc[:n_train], fwd_train, reb, p["quantiles"])["ic"]
        else:
            ic = F.evaluate(f, fwd, reb, p["quantiles"])["ic"]
        a, b = F.ewc_mean(ic, windows=K), F.ewc_mean(ic)
        if a["p_hac"] is None or b["p_hac"] is None:
            notest += 1
            continue
        valid += 1
        cap += a["p_hac"] < 0.05
        unc += b["p_hac"] < 0.05
        ns.append(a["n"])
        nus.append(a["df"])
    _E4[name] = (cap, unc, valid, notest, float(np.mean(ns)), float(np.mean(nus)))
    return _E4[name]


E4_BOUND = 0.05 + 3 * math.sqrt(0.05 * 0.95 / E4_REPS)                     # 0.0792
E4_POOLED_BOUND = 0.05 + 3 * math.sqrt(0.05 * 0.95 / (8 * E4_REPS))        # 0.0603


@pytest.mark.timeout(3600)
@pytest.mark.parametrize("i,name", list(enumerate(E4_DESIGNS)))
def test_E4_noise_panel_rejection_within_the_bound(i, name):
    cap, unc, valid, notest, n, nu = _e4(i, name)
    factor, kw, T, h, reb, train_only = E4_DESIGNS[name]
    print(f"\nE4 {name} {factor} {kw} T={T} h={h} reb={reb}{' training window' if train_only else ''}: reps={valid} "
          f"seeds {980_000 + 10_000 * i}+ n~{n:.1f} nu~{nu:.2f}: capped 5 % rejection {cap / valid:.4f} (bound {E4_BOUND:.4f}), "
          f"uncapped control {unc / valid:.4f}, no-test reps {notest}")
    assert valid == E4_REPS
    assert cap / valid <= E4_BOUND, f"{name}: capped rejection {cap / valid:.4f} above the bound {E4_BOUND:.4f}"


@pytest.mark.timeout(3600)
def test_E4_pooled_rejection_over_the_eight_designs_within_the_bound():
    res = [_e4(i, name) for i, name in enumerate(E4_DESIGNS)]
    cap, unc, valid = (sum(r[k] for r in res) for k in (0, 1, 2))
    print(f"\nE4 pooled over 8 designs: reps={valid}: capped {cap / valid:.4f} (bound {E4_POOLED_BOUND:.4f}), "
          f"uncapped control {unc / valid:.4f}")
    assert valid == 8 * E4_REPS
    assert cap / valid <= E4_POOLED_BOUND, f"pooled capped rejection {cap / valid:.4f} above {E4_POOLED_BOUND:.4f}"


# ------------------------------------------------------------------------------------------------ E5 power (informational)
def _drift_ic(seed, sd, h, reb, T=400, N=20):
    p = _p(lookback=10, skip=0, reversal_window=5, vol_window=20)
    rng = np.random.default_rng(seed)
    r, drift = np.zeros((T, N)), np.zeros(N)
    for t in range(T):
        if t % 60 == 0:
            drift = rng.normal(0, sd, N)
        r[t] = drift + rng.normal(0, 0.02, N)
    panel = _panel_of(100.0 * np.exp(np.cumsum(r, axis=0)))
    return F.evaluate(F.factor_panels(panel, p)["momentum"], forward_returns(panel, h), reb, 3)["ic"]


@pytest.mark.timeout(3600)
def test_E5_informational_power_capped_against_uncapped_no_pass_fail_beyond_sanity():
    """Informational and data-dependent: planted persistent cross-sectional drift (sd 0.002 per 60 sessions), T = 400,
    N = 20, momentum 10/0, 200 replications. Size-adjusted power uses each test's own empirical 5 % |t| critical value
    from 200 null replications (drift sd 0), because raw power of a test that over-rejects is not a fair comparison."""
    reps = 200
    for h, reb in ((60, 5), (20, 1)):
        K = F.overlap_lag(h, reb) + 1
        null_t = {"cap": [], "unc": []}
        for rep in range(reps):
            ic = _drift_ic(990_000 + rep, 0.0, h, reb)
            null_t["cap"].append(abs(F.ewc_mean(ic, windows=K)["t_hac"] or 0.0))
            null_t["unc"].append(abs(F.ewc_mean(ic)["t_hac"] or 0.0))
        crit = {k: float(np.quantile(v, 0.95)) for k, v in null_t.items()}
        raw = {"cap": 0, "unc": 0}
        adj = {"cap": 0, "unc": 0}
        valid = 0
        for rep in range(reps):
            ic = _drift_ic(991_000 + rep, 0.002, h, reb)
            a, b = F.ewc_mean(ic, windows=K), F.ewc_mean(ic)
            if a["p_hac"] is None or b["p_hac"] is None:
                continue
            valid += 1
            raw["cap"] += a["p_hac"] < 0.05
            raw["unc"] += b["p_hac"] < 0.05
            adj["cap"] += abs(a["t_hac"]) > crit["cap"]
            adj["unc"] += abs(b["t_hac"]) > crit["unc"]
        print(f"\nE5 power h={h} reb={reb} K={K} reps={valid} (data-dependent): raw capped {raw['cap'] / valid:.4f}, "
              f"raw uncapped {raw['unc'] / valid:.4f}; size-adjusted capped {adj['cap'] / valid:.4f} (crit {crit['cap']:.2f}), "
              f"uncapped {adj['unc'] / valid:.4f} (crit {crit['unc']:.2f}); seeds 990000+ null, 991000+ drift")
        assert valid > 0 and 0.0 < raw["cap"] / valid < 1.0 and 0.0 < raw["unc"] / valid < 1.0


# ------------------------------------------------------------------------------------------------ RR5 / RR6 / RR1 review fixes
def _planted(seed: int, sd: float = 0.002, T: int = 260, N: int = 12) -> ResearchPanel:
    """Persistent cross-sectional drift redrawn every 60 sessions: longer horizons carry the larger IC mean."""
    rng = np.random.default_rng(seed)
    r, drift = np.zeros((T, N)), np.zeros(N)
    for t in range(T):
        if t % 60 == 0:
            drift = rng.normal(0, sd, N)
        r[t] = drift + rng.normal(0, 0.02, N)
    return _panel_of(100.0 * np.exp(np.cumsum(r, axis=0)))


RR_P = dict(lookback=10, skip=0, reversal_window=5, vol_window=20, rebalance=5)


def test_RR5a_the_cap_uses_the_finite_n_when_nan_points_exist():
    x = np.random.default_rng(4).normal(0.02, 0.1, 60)
    x[[3, 9, 15, 21, 27, 33, 39, 45, 51, 57, 58, 59]] = np.nan                      # 48 finite points of 60
    r = F.ewc_mean(pd.Series(x), windows=6)
    assert r["n"] == 48 and r["df"] == oracle_nu(48, 6) == 4                        # 48 // 12; len(x) // 12 would give 5
    assert F.ewc_mean(pd.Series(x[~np.isnan(x)]), windows=6) == r


def test_RR5b_a_row_with_no_test_is_not_selected_even_when_it_has_the_largest_abs_train_ic_mean():
    """T-046 (was: the selection was the largest |mean|, tested or not). Same panel and design as before."""
    panel, p = _planted(973_003), _p(**RR_P, horizons=[5, 60])
    res = F.run(panel, p, None, None)
    ic = res.artifacts["ic_summary"]
    own = [abs(float(_own_windows(panel, p, r["factor"], int(r["horizon"]))[1].dropna().mean())) for _, r in ic.iterrows()]
    big = int(np.argmax(own))                                                          # the former rule's row
    assert ic.loc[big, "horizon"] == 60 and ic.loc[big, "train_hac_df"] == 0 and 0 < int(ic["train_ic_p_hac"].notna().sum()) < len(ic)
    sel = ic[ic["selected_on_training"]]
    assert len(sel) == 1 and sel.index[0] != big and sel.iloc[0]["train_hac_df"] >= 1
    tested = ic["train_ic_p_hac"].notna()
    assert sel.index[0] == ic.loc[tested, "train_ic_p_hac"].idxmin()                    # table p-values are checked against the oracle in E6
    assert res.summary["strongest_train_ic_p_holm"] == sel.iloc[0]["train_ic_p_holm"]


def test_RR5c_a_holdout_note_is_not_lost_when_only_the_holdout_has_no_test():
    p = _p(**RR_P, horizons=[40])                                                    # K = 8: holdout n = 8 < 16, training n >= 16
    ic = F.run(_e6_panel(), p, None, None).artifacts["ic_summary"]
    rows = ic[(ic["train_hac_df"] >= 1) & (ic["holdout_hac_df"] == 0)]
    assert len(rows) >= 1
    for note in rows["inference_note"]:
        assert isinstance(note, str) and note.startswith("holdout: ") and "training" not in note


def test_RR6_inference_note_names_the_window_and_keeps_both_notes():
    panel, p = _e6_panel(), _p(**RR_P, horizons=[5, 40, 60])
    ic = F.run(panel, p, None, None).artifacts["ic_summary"]
    kinds = set()
    for _, row in ic.iterrows():
        tr_ok, ho_ok = row["train_hac_df"] >= 1, row["holdout_hac_df"] >= 1
        note = row["inference_note"]
        if tr_ok and ho_ok:
            assert note is None or pd.isna(note)
            continue
        K = _own_k(int(row["horizon"]), 5)
        _, tr, ho = _own_windows(panel, p, row["factor"], int(row["horizon"]))
        if not tr_ok and not ho_ok:
            kinds.add("both")
            head, tail = note.split("; holdout: ")
            assert head.startswith("training: ") and str(int(tr.notna().sum())) in head
            assert str(int(ho.notna().sum())) in tail or "fewer than two" in tail
        elif not tr_ok:
            kinds.add("train")
            assert note.startswith("training: ") and "holdout" not in note and str(K) in note
        else:
            kinds.add("hold")
            assert note.startswith("holdout: ") and "training" not in note
    assert kinds >= {"both", "hold"}, kinds


def test_RR6_a_training_only_note_names_training_and_not_the_holdout():
    p = _p(**RR_P, horizons=[40], train_fraction=0.3)                                # K = 8: training n < 16, holdout n >= 16
    ic = F.run(_e6_panel(), p, None, None).artifacts["ic_summary"]
    rows = ic[(ic["train_hac_df"] == 0) & (ic["holdout_hac_df"] >= 1)]
    assert len(rows) >= 1
    for note in rows["inference_note"]:
        assert note.startswith("training: ") and "holdout" not in note and "8" in note


def test_RR1_strongest_inference_note_is_null_with_two_tests_and_the_rows_note_otherwise():
    both = F.run(_planted(973_001), _p(**RR_P, horizons=[5, 60]), None, None)
    s = both.artifacts["ic_summary"].query("selected_on_training").iloc[0]
    assert s["train_hac_df"] >= 1 and s["holdout_hac_df"] >= 1
    assert "strongest_inference_note" in both.summary and both.summary["strongest_inference_note"] is None
    # T-046: a selected row always has a training test, so only a holdout note can appear; the cases of a training note
    # on a selected row no longer exist (a holdout-only note reaching the summary: test_quant_factors_selection.py, S6)
    for seed in (973_001, 973_003):
        r = F.run(_planted(seed), _p(**RR_P, horizons=[5, 60]), None, None)
        s = r.artifacts["ic_summary"].query("selected_on_training").iloc[0]
        assert s["train_hac_df"] >= 1
        assert r.summary["strongest_inference_note"] == (s["inference_note"] if pd.notna(s["inference_note"]) else None)
        assert r.summary["strongest_inference_note"] is None or r.summary["strongest_inference_note"].startswith("holdout: ")
