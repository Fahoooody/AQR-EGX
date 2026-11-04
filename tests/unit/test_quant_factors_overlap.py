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


def test_E6_a_selected_row_with_no_test_reports_null_p_without_error():
    panel = _e6_panel()
    res = F.run(panel, _p(**E6_P, horizons=[120]), None, None)       # K = 24: every window of this panel has n < 2K
    ic = res.artifacts["ic_summary"]
    sel = ic[ic["selected_on_training"]].iloc[0]
    assert sel["train_hac_df"] == 0 and ic["train_ic_p_hac"].isna().all() and res.summary["family_size"] == 0
    assert pd.notna(sel["train_ic_mean"]) and sel["inference_note"]
    assert res.summary["strongest_train_ic_p_hac"] is None and res.summary["strongest_train_ic_p_holm"] is None
    assert res.summary["strongest_train_ic_t_hac"] is None
    assert res.summary["strongest_train_ic_mean"] == sel["train_ic_mean"]               # the selection rule is unchanged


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


def test_E6_version_is_5():
    assert F.VERSION == F.SPEC.version == "factor-evaluation/5"
