"""asset_pricing: every estimator is checked against planted truth on simulated data with fixed seeds."""
import numpy as np
import pandas as pd
import pytest

from egxlab.quant import asset_pricing as ap
from egxlab.quant.factors import hac_mean


def _fm_panel(seed=0, n=40, t=120, premium=0.5):
    rng = np.random.default_rng(seed)
    idx = pd.MultiIndex.from_product([range(n), range(t)], names=["entity", "time"])
    df = pd.DataFrame({"x": rng.normal(size=n * t)}, index=idx)
    df["y"] = premium * df["x"] + rng.normal(size=n * t)
    return df


def test_fama_macbeth_recovers_planted_premium():
    pytest.importorskip("linearmodels")
    r = ap.fama_macbeth(_fm_panel(), "y", ["x"], nw_lags=3)
    assert abs(r["lambda"]["x"] - 0.5) < 3 * r["se"]["x"]
    assert r["t"]["x"] == pytest.approx(r["lambda"]["x"] / r["se"]["x"])
    assert r["t"]["x"] > 20  # planted t is about 0.5 / 0.0138
    assert (r["n_periods"], r["n_entities"], r["nw_lags"]) == (120, 40, 3)
    assert 0.1 < r["avg_rsquared"] < 0.3  # corr^2 = 0.25 / 1.25 = 0.2
    assert r["lambda_series"].shape == (120, 2)


def test_fama_macbeth_se_is_bartlett_newey_west_of_lambda_series():
    pytest.importorskip("linearmodels")
    r = ap.fama_macbeth(_fm_panel(), "y", ["x"], nw_lags=3)
    t = r["n_periods"]
    expected = hac_mean(r["lambda_series"]["x"], 3)["se_hac"] * np.sqrt(t / (t - 1))
    assert r["se"]["x"] == pytest.approx(expected, rel=1e-6)


def test_fama_macbeth_automatic_bandwidth_runs():
    pytest.importorskip("linearmodels")
    assert ap.fama_macbeth(_fm_panel(), "y", ["x"])["nw_lags"] == "auto"


def test_shanken_matches_closed_form_and_is_not_smaller():
    f = pd.DataFrame({"mkt": np.tile([-2.0, 2.0], 50)})  # T = 100, var = 4 * 100 / 99
    lam, se = pd.Series({"mkt": 0.5}), pd.Series({"mkt": 0.1})
    var_f = 4.0 * 100 / 99
    out = ap.shanken_correction(lam, se, f)
    c = 0.5 ** 2 / var_f
    assert out["c"] == pytest.approx(c)
    assert out["se"]["mkt"] == pytest.approx(np.sqrt((1 + c) * 0.01 + var_f / 100))
    assert out["se"]["mkt"] >= se["mkt"]
    assert out["t"]["mkt"] == pytest.approx(0.5 / out["se"]["mkt"])


def _grs_data(seed, alpha, t=240, n=5):
    rng = np.random.default_rng(seed)
    f = rng.normal(0.5, 1.0, size=(t, 1))
    r = alpha + f @ rng.uniform(0.5, 1.5, size=(1, n)) + rng.normal(size=(t, n))
    cols = [f"a{i}" for i in range(n)]
    return pd.DataFrame(r, columns=cols), pd.DataFrame(f, columns=["mkt"])


def test_grs_null_is_not_rejected_and_has_correct_size():
    r, f = _grs_data(0, 0.0)
    out = ap.grs_test(r, f)
    assert out["p"] > 0.05 and out["df"] == (5, 234)
    p = [ap.grs_test(*_grs_data(s, 0.0, t=60))["p"] for s in range(1, 401)]
    assert 0.02 <= np.mean(np.array(p) < 0.05) <= 0.09  # exact F under normality: nominal 5 %


def test_grs_rejects_planted_alphas():
    r, f = _grs_data(1, 0.3)
    out = ap.grs_test(r, f)
    assert out["p"] < 0.01
    assert (out["alphas"] > 0.1).all()


def test_grs_refuses_when_t_not_above_n_plus_k_plus_1():
    r, f = _grs_data(0, 0.0, t=7, n=5)  # T = 7 = N + K + 1
    with pytest.raises(ValueError):
        ap.grs_test(r, f)


def test_fe_regression_recovers_coefficients_with_two_way_effects():
    pytest.importorskip("pyfixest")
    rng = np.random.default_rng(2)
    n, t = 30, 20
    d = pd.DataFrame([(i, j) for i in range(n) for j in range(t)], columns=["entity", "time"])
    ae, at = rng.normal(size=n), rng.normal(size=t)
    d["x1"] = rng.normal(size=len(d)) + ae[d["entity"]]  # regressor correlated with the entity effect
    d["x2"] = rng.normal(size=len(d))
    d["y"] = 1.5 * d["x1"] - 0.5 * d["x2"] + 2 * ae[d["entity"]] + at[d["time"]] + rng.normal(size=len(d))
    out, nobs = ap.fe_regression(d, "y ~ x1 + x2 | entity + time")
    assert nobs == 600
    for name, truth in (("x1", 1.5), ("x2", -0.5)):
        assert abs(out.loc[name, "coef"] - truth) < 3 * out.loc[name, "se"]
        assert out.loc[name, "p"] < 0.01


def _losses(seed=1):
    rng = np.random.default_rng(seed)
    return pd.DataFrame(rng.normal(size=(300, 4)) + np.array([0.0, 0.0, 0.5, 1.5]), columns=list("abcd"))


def test_mcs_keeps_best_and_drops_clearly_worse():
    out = ap.model_confidence_set(_losses(), reps=500, seed=3)
    assert "a" in out["included"] and "d" not in out["included"]
    assert out["elimination_order"][0] == "d"
    assert out["pvalues"]["d"] < 0.10


def test_spa_rejects_when_a_model_dominates_benchmark():
    ls = _losses()
    p = ap.spa_test(ls["d"], ls[["a", "b"]], reps=500, seed=3)
    assert p["consistent"] < 0.01
    rng = np.random.default_rng(5)
    same = pd.DataFrame(rng.normal(size=(300, 3)))  # no model better than the benchmark
    assert ap.spa_test(same[0], same[[1, 2]], reps=500, seed=3)["consistent"] > 0.10


def test_bootstrap_functions_are_deterministic_for_a_seed():
    ls = _losses()
    a, b = ap.model_confidence_set(ls, reps=200, seed=9), ap.model_confidence_set(ls, reps=200, seed=9)
    assert a["included"] == b["included"] and a["pvalues"].equals(b["pvalues"])
    assert ap.spa_test(ls["d"], ls[["a"]], reps=200, seed=9).equals(ap.spa_test(ls["d"], ls[["a"]], reps=200, seed=9))


def _sort_data(seed=4, dates=250, assets=50):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=dates)
    char = pd.DataFrame(rng.normal(size=(dates, assets)), index=idx)
    fwd = 0.2 * char + rng.normal(size=(dates, assets))  # planted: return increases with characteristic
    return char, fwd


def test_quantile_sort_spread_is_positive_and_monotone():
    char, fwd = _sort_data()
    out = ap.quantile_sort(char, fwd, q=5)
    means = out["summary"]["mean"]
    assert list(out["returns"].columns) == ["Q1", "Q2", "Q3", "Q4", "Q5", "Q5-Q1"]
    assert all(means[f"Q{j}"] < means[f"Q{j + 1}"] for j in range(1, 5))
    assert means["Q5-Q1"] == pytest.approx(means["Q5"] - means["Q1"])
    assert out["summary"].loc["Q5-Q1", "t_nw"] > 5 and out["summary"].loc["Q5-Q1", "t_ewc"] > 5


def test_quantile_sort_handles_nan_ties_thin_dates_and_value_weights():
    char, fwd = _sort_data(dates=60, assets=20)
    char.iloc[0, :] = np.nan                       # date with no data is dropped
    char.iloc[1, :17] = np.nan                     # only 3 < q assets: dropped
    char.iloc[2, :] = 1.0                          # all ties: still q populated buckets via rank "first"
    w = pd.DataFrame(1.0, index=char.index, columns=char.columns)
    out = ap.quantile_sort(char, fwd, q=5, weights=w)
    assert len(out["returns"]) == 58 and out["returns"].notna().all().all()
    eq = ap.quantile_sort(char, fwd, q=5)
    pd.testing.assert_frame_equal(out["returns"], eq["returns"])  # unit weights equal the equal-weighted result
