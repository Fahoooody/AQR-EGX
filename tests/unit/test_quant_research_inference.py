"""Research inference (QRP-001) for ``quant.factors`` and ``quant.pairs``: overlapping ICs are handled by a Newey–West
standard error that agrees with statsmodels, a null panel produces no significant training IC, a planted cross-sectional
effect is selected on the training window and confirmed on the holdout, holdout-only structure cannot enter the
training choice, later data cannot change a training statistic, the searched family is declared and Holm-adjusted, and
pair screening reports Holm-adjusted p-values beside the raw ones."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from statsmodels.stats.multitest import multipletests
from statsmodels.tsa.stattools import coint

from egxlab.quant import factors as F
from egxlab.quant import pairs as PR
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.momentum import forward_returns
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions, synthetic_panel
from egxlab.quant.workbench import validate_params

GEN = dict(seed=21, n_assets=6, n_sessions=1000, pairs=2, pair_half_life=5.0, corr=0.2, vol_ann=0.3)
COST = CostAssumptions(spread_bps=5, slippage_bps=5, borrow_bps_annual=800, cash_rate_annual=0.10)


def _fp(**kw):
    return validate_params(F.SPEC, kw)


def _pp(**kw):
    return validate_params(PR.SPEC, {"max_pairs": 2, **kw})


def _nu(n: int) -> int:
    """floor(0.4 n^(2/3)) by the exact integer rule (largest k with 125 k^3 <= 8 n^2)."""
    k = 0
    while 125 * (k + 1) ** 3 <= 8 * int(n) ** 2:
        k += 1
    return k


def _panel_from_returns(r: np.ndarray, start="2023-01-01") -> ResearchPanel:
    s = sun_thu_sessions(pd.Timestamp(start).date(), len(r))
    c = pd.DataFrame(50 * np.exp(np.cumsum(r, axis=0)), index=pd.Index(s, name="session"),
                     columns=[f"S{i}" for i in range(r.shape[1])])
    return ResearchPanel("SYNTHETIC", c, pd.DataFrame(False, index=c.index, columns=c.columns))


def _drift_panel(*, holdout_only: bool, n: int = 12, T: int = 900, seed: int = 0) -> ResearchPanel:
    """Seeded returns whose cross-sectional drift persists for 60 sessions; optionally only after the 70% split."""
    rng = np.random.default_rng(seed)
    drift = np.zeros(n)
    r = np.zeros((T, n))
    for t in range(T):
        if t % 60 == 0:
            live = (not holdout_only) or t >= int(T * 0.7)
            drift = rng.normal(0, 0.002, n) if live else np.zeros(n)
        r[t] = drift + rng.normal(0, 0.01, n)
    return _panel_from_returns(r)


# ----------------------------------------------------------------------------------------------- HAC building block
def test_the_hac_standard_error_agrees_with_statsmodels():
    import statsmodels.api as sm

    rng = np.random.default_rng(3)
    x = np.empty(400)
    x[0] = 0.0
    for t in range(1, 400):
        x[t] = 0.85 * x[t - 1] + rng.normal(0, 0.05)
    for lag in (0, 1, 3, 8):
        ours = F.hac_mean(pd.Series(x), lag)
        res = sm.OLS(x, np.ones(len(x))).fit(cov_type="HAC", cov_kwds={"maxlags": lag, "use_correction": False})
        assert ours["se_hac"] == pytest.approx(float(res.bse[0]), rel=1e-12)
        assert ours["t_hac"] == pytest.approx(float(res.tvalues[0]), rel=1e-12)
    assert F.hac_mean(pd.Series(x), 3)["t_hac"] != pytest.approx(F.hac_mean(pd.Series(x), 0)["t_hac"], rel=0.01)


def test_the_overlap_lag_follows_the_horizon_and_rebalance():
    assert F.overlap_lag(1, 5) == 0 and F.overlap_lag(5, 5) == 0
    assert F.overlap_lag(6, 5) == 1 and F.overlap_lag(20, 5) == 3 and F.overlap_lag(25, 5) == 4
    assert F.overlap_lag(20, 1) == 19


def test_with_lag_zero_the_hac_t_is_the_iid_t_up_to_the_ddof():
    x = pd.Series(np.random.default_rng(9).normal(0.02, 0.1, 60))
    h = F.hac_mean(x, 0)
    assert h["t_hac"] == pytest.approx(h["t_iid"], rel=0.02)          # the ratio is sqrt(n / (n - 1))
    assert F.hac_mean(pd.Series([0.1]), 3)["note"].startswith("fewer than two")


def test_hac_inference_is_calibrated_on_independent_ic_series():
    ts = [F.hac_mean(pd.Series(np.random.default_rng(500 + r).normal(0, 0.05, 100)), 3)["t_hac"] for r in range(300)]
    ts = np.asarray(ts)
    assert abs(float(ts.mean())) < 0.25 and 0.85 < float(ts.std(ddof=1)) < 1.25
    assert 0.02 <= float(np.mean(np.abs(ts) > 1.96)) <= 0.10


# ---------------------------------------------------------------------------------------- engine: null and overlap
def test_a_null_panel_produces_no_significant_training_ic_and_overlap_inflates_the_iid_t():
    panel = synthetic_panel(seed=5, n_assets=10, n_sessions=700, corr=0.1)
    res = F.run(panel, _fp(lookback=40, skip=2, horizons=[1, 5, 20], rebalance=5), None, None)
    ic = res.artifacts["ic_summary"]
    assert (ic["train_ic_p_holm"].dropna() > 0.05).all()                  # nothing survives Holm on a null panel
    assert res.summary["strongest_train_ic_p_holm"] > 0.05
    mom = ic[ic["factor"] == "momentum"].set_index("horizon")
    # h = 20 with a 5-session sampling: four overlapping windows per observation -> lag 3
    assert mom.loc[20, "overlap"].startswith("overlapping") and "hac_lag" not in ic.columns
    for col, pts in (("hac_df", "points"), ("train_hac_df", "train_points"), ("holdout_hac_df", "holdout_points")):
        # nu = min(floor(0.4 n^(2/3)), n // (2 K)) with K = 4 overlapping windows (h = 20, rebalance = 5; T-045)
        assert mom.loc[20, col] == min(_nu(mom.loc[20, pts]), int(mom.loc[20, pts]) // 8) > 0
    assert abs(mom.loc[20, "ic_t"]) > 1.96 > abs(mom.loc[20, "ic_t_hac"])  # the iid t would have claimed significance
    assert abs(mom.loc[20, "ic_t_hac"]) < 0.75 * abs(mom.loc[20, "ic_t"])
    # h = 5 with the same sampling does not overlap (labelled so); EWC is applied the same way (K = 1, so the cap
    # n // 2 does not bind), and at these n the cap n // 8 does not bind at h = 20 either, so the nu are equal
    assert mom.loc[5, "overlap"] == "non-overlapping" and mom.loc[5, "hac_df"] == mom.loc[20, "hac_df"]


# ------------------------------------------------------------------------------------ engine: planted and holdout
def test_a_planted_effect_is_chosen_on_training_and_confirmed_on_the_holdout():
    res = F.run(_drift_panel(holdout_only=False), _fp(lookback=10, skip=0, horizons=[5, 20], rebalance=5), None, None)
    s = res.summary
    assert s["strongest_factor"] == "momentum h20"
    assert s["strongest_train_ic_p_holm"] < 0.05 and s["strongest_train_ic_mean"] > 0.1   # EWC: measured Holm p 0.0205
    assert s["strongest_holdout_ic_mean"] > 0.1 and s["strongest_holdout_ic_t_hac"] > 2
    assert s["strongest_factor_selected_on"].startswith("training window only")
    assert "reuses it" in s["holdout_note"]                              # the holdout is marked as already used


_DRIFT_P = dict(lookback=10, skip=0, horizons=[5, 20], rebalance=5)


@pytest.mark.timeout(900)        # 30 engine runs: 210 s in the full suite, above the repo's 300 s under load
def test_planted_effect_is_significant_after_holm_on_every_one_of_thirty_seeds():
    """T-044 RR3: the former `Holm < 1e-3` was a magnitude reachable under the t(n-1) reference. EWC with nu = 9 needs
    |t| >= 6.16 for it, so missing it is an expected power cost, not a defect; the stable claim is Holm < 0.05."""
    for seed in range(30):
        res = F.run(_drift_panel(holdout_only=False, seed=seed), _fp(**_DRIFT_P), None, None)
        assert res.summary["strongest_train_ic_p_holm"] < 0.05, seed


def test_planted_effect_seed_zero_pin_ewc_nu_t_and_holm_and_newey_west_stays_below_1e_minus_3():
    panel = _drift_panel(holdout_only=False, seed=0)
    res = F.run(panel, _fp(**_DRIFT_P), None, None)
    ic = res.artifacts["ic_summary"]
    sel = ic[ic["selected_on_training"]].iloc[0]
    assert (sel["factor"], int(sel["horizon"])) == ("momentum", 20)
    assert sel["train_points"] == 120 and sel["train_hac_df"] == 9
    assert sel["train_ic_t_hac"] == pytest.approx(3.937, abs=2e-3)
    assert res.summary["strongest_train_ic_p_holm"] == pytest.approx(0.0205, abs=5e-4)
    # Newey-West (hac_mean, lag 3) on the same selected training series, substituted into the same Holm family of 6
    p = _fp(**_DRIFT_P)
    n_train = int(len(panel.sessions) * p["train_fraction"])
    fwd = forward_returns(panel, 20)
    fwd_train = fwd.iloc[:n_train].copy()
    fwd_train.iloc[max(0, n_train - 20):] = np.nan
    f = F.factor_panels(panel, p)["momentum"]
    series = F.evaluate(f.iloc[:n_train], fwd_train, 5, 3)["ic"]
    nw = F.hac_mean(series, F.overlap_lag(20, 5))
    raw = ic["train_ic_p_hac"].to_numpy(float).copy()
    assert len(raw) == 6
    raw[int(sel.name)] = nw["p_hac"]
    holm_nw = multipletests(raw, method="holm")[1][int(sel.name)]
    assert nw["t_hac"] > sel["train_ic_t_hac"] and holm_nw < 1e-3        # measured about 2.02e-5


def test_structure_that_exists_only_after_the_split_cannot_enter_the_training_choice():
    res = F.run(_drift_panel(holdout_only=True), _fp(lookback=10, skip=0, horizons=[5, 20], rebalance=5), None, None)
    ic = res.artifacts["ic_summary"]
    mom20 = ic[(ic["factor"] == "momentum") & (ic["horizon"] == 20)].iloc[0]
    assert mom20["train_ic_p_holm"] > 0.05 and abs(mom20["train_ic_mean"]) < 0.1
    assert mom20["holdout_ic_mean"] > 0.2 and mom20["holdout_ic_t_hac"] > 2   # present, but only out of sample
    chosen = ic[ic["selected_on_training"]].iloc[0]
    assert abs(chosen["train_ic_mean"]) < 0.1                             # the choice was not driven by it


def test_later_data_cannot_change_a_training_statistic_or_the_choice():
    panel = synthetic_panel(seed=5, n_assets=10, n_sessions=700, corr=0.1)
    n_train = int(700 * 0.7)
    # T-046 RR4: a name-specific rewrite of every close and volume from n_train on (a uniform x3 keeps every cross-sectional
    # rank, so it could not show a forward window that reads across the split); the rows before n_train are untouched
    rng = np.random.default_rng(4_950_001)
    later = panel.close.copy()
    later.iloc[n_train:] = later.iloc[n_train:].to_numpy() * np.exp(rng.normal(0, 0.3, later.iloc[n_train:].shape))
    vol = panel.volume.copy()
    vol.iloc[n_train:] = rng.lognormal(10, 3, vol.iloc[n_train:].shape)
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, vol)
    a = F.run(panel, _fp(lookback=40, skip=2, horizons=[1, 5, 20], rebalance=5), None, None)
    b = F.run(other, _fp(lookback=40, skip=2, horizons=[1, 5, 20], rebalance=5), None, None)
    cols = ["train_points", "train_ic_mean", "train_ic_t_hac", "train_ic_p_hac", "train_ic_p_holm", "train_hac_df"]
    pd.testing.assert_frame_equal(a.artifacts["ic_summary"][cols], b.artifacts["ic_summary"][cols])
    for k in ("strongest_factor", "strongest_train_ic_mean", "strongest_train_ic_p_holm"):
        assert a.summary[k] == b.summary[k]
    # the full-sample descriptive columns do move, which is what makes the training-only guarantee meaningful
    assert not np.allclose(a.artifacts["ic_summary"]["ic_mean"], b.artifacts["ic_summary"]["ic_mean"], equal_nan=True)


def test_the_searched_family_is_declared_and_holm_adjusted():
    panel = synthetic_panel(seed=5, n_assets=10, n_sessions=700, corr=0.1)
    res = F.run(panel, _fp(lookback=40, skip=2, horizons=[1, 5, 20], rebalance=5, train_fraction=0.6), None, None)
    ic, s = res.artifacts["ic_summary"], res.summary
    assert len(ic) == 12 and s["family_size"] == 12 and "12 combinations" in s["search_family"]
    raw = ic["train_ic_p_hac"].to_numpy()
    assert np.all(ic["train_ic_p_holm"].to_numpy() >= raw - 1e-15)       # Holm never lowers a p-value
    assert ic["train_ic_p_holm"].to_numpy() == pytest.approx(multipletests(raw, method="holm")[1], rel=1e-12)
    assert s["train_sessions"] + s["holdout_sessions"] == 700 and s["train_sessions"] == 420
    assert ic["selected_on_training"].sum() == 1 and "EWC" in s["ic_inference_policy"]
    assert "ic_lag_policy" not in s and "0.4 n^(2/3)" in s["ic_inference_policy"]
    assert "not to profitability" in s["note"]


def test_a_combination_with_too_few_points_is_logged_not_dropped():
    panel = synthetic_panel(seed=6, n_assets=6, n_sessions=240, corr=0.1)   # shorter than the momentum lookback
    res = F.run(panel, _fp(lookback=250, skip=0, horizons=[1, 5], rebalance=5), None, None)
    ic = res.artifacts["ic_summary"]
    assert len(ic) == 4 * 2                                              # every combination stays in the table
    mom = ic[ic["factor"] == "momentum"]
    assert (mom["points"] == 0).all() and mom["ic_t_hac"].isna().all() and mom["ic_mean"].isna().all()
    assert mom["inference_note"].str.contains("fewer than two").all()
    assert not str(res.summary["strongest_factor"]).startswith("momentum")   # an empty combination cannot be chosen


# -------------------------------------------------------------------------------------------- pairs family accounting
def test_the_pair_screen_reports_holm_adjusted_pvalues_beside_the_raw_ones():
    panel = synthetic_panel(**GEN)
    n_train = int(len(panel.sessions) * 0.5)
    scr = PR.screen(panel, _pp(), n_train)
    tested = scr["pvalue"].notna()
    assert "pvalue_holm" in scr.columns and int(tested.sum()) == 15
    assert scr.loc[tested, "pvalue_holm"].to_numpy() == pytest.approx(
        multipletests(scr.loc[tested, "pvalue"].to_numpy(float), method="holm")[1], rel=1e-12)
    assert (scr.loc[tested, "pvalue_holm"] >= scr.loc[tested, "pvalue"] - 1e-15).all()
    res = PR.run(panel, _pp(), 0, COST)
    s = res.summary
    assert s["pair_search_family"] == "15 pairs tested" and "Holm" in s["multiple_testing"]
    assert s["best_pair_pvalue"] == pytest.approx(float(scr.loc[tested, "pvalue"].min()))
    assert s["best_pair_pvalue_holm"] == pytest.approx(float(scr.loc[tested, "pvalue_holm"].min()))
    assert s["best_pair_pvalue_holm"] >= s["best_pair_pvalue"]
    assert s["pairs_holm_below_0_05"] == int((scr.loc[tested, "pvalue_holm"] < 0.05).sum())
    selected = scr[scr["selected"]]
    assert set(selected["pair"]) == {"SYN01/SYN02", "SYN03/SYN04"}       # selection rule unchanged (raw p)
    # the Engle-Granger p-value in the screen is the statsmodels one, not a reimplementation
    a, b = "SYN01", "SYN02"
    direct = coint(np.log(panel.close[a].iloc[:n_train].to_numpy(float)),
                   np.log(panel.close[b].iloc[:n_train].to_numpy(float)))[1]
    assert selected.loc[selected["pair"] == f"{a}/{b}", "pvalue"].iloc[0] == pytest.approx(float(direct), rel=1e-12)
