"""Monte Carlo risk engine (``quant.montecarlo``): bootstrap blocks never join across a gap or a mask, runs are seeded,
wealth arithmetic (buy-and-hold, rebalancing with fees and assumed spread, cash) matches hand calculation, VaR/ES match a
known distribution, parametric scenarios reproduce the estimated moments, and the resource bound is enforced."""
from __future__ import annotations

import numpy as np
import pytest
from scipy import stats as sps

from egxlab.quant import montecarlo as MC
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import synthetic_panel
from egxlab.quant.workbench import run_experiment, validate_params


def _p(**kw):
    return validate_params(MC.SPEC, kw)


def test_blocks_stay_inside_usable_runs_so_no_gap_or_mask_is_bridged():
    panel = synthetic_panel(seed=3, n_assets=3, n_sessions=300, missing_prob=0.01, mask_prob=0.01)
    runs = panel.valid_blocks()
    assert len(runs) > 3
    idx, new = MC.run_respecting_indices(runs, 120, 15.0, 200, np.random.default_rng(0))
    run_of = {i: k for k, (a, b) in enumerate(runs) for i in range(a, b + 1)}
    assert set(idx.ravel().tolist()) <= set(run_of)                            # only usable rows are ever sampled
    cont = ~new[:, 1:]                                                          # positions that continue a block
    a, b = idx[:, :-1][cont], idx[:, 1:][cont]
    assert np.all(b == a + 1) and all(run_of[int(x)] == run_of[int(y)] for x, y in zip(a, b))
    assert not np.isnan(panel.returns().to_numpy(float)[idx]).any()


def test_runs_are_seeded_and_reproducible(tmp_path):
    q = QuantHome(tmp_path / "q")
    ps = {"kind": "synthetic", "seed": 1, "n_assets": 3, "n_sessions": 250}
    a, _ = run_experiment(q, "montecarlo", panel_spec=ps, params={"n_paths": 300, "horizon": 20}, seed=7)
    b, new = run_experiment(q, "montecarlo", panel_spec=ps, params={"n_paths": 300, "horizon": 20}, seed=8)
    assert a.status == b.status == "SUCCEEDED" and new and a.summary != b.summary
    x = MC.run(synthetic_panel(seed=1, n_assets=3, n_sessions=250), _p(n_paths=300, horizon=20), 7, CostAssumptions())
    assert x.summary == a.summary
    nos, _ = run_experiment(q, "montecarlo", panel_spec=ps, params={"n_paths": 300, "horizon": 20}, seed=None)
    assert nos.status == "FAILED" and "seed" in nos.error


def test_buy_and_hold_and_rebalancing_match_hand_calculation():
    R = np.array([[[0.10, -0.05], [0.10, -0.05], [-0.20, 0.10]]])         # one path, 3 sessions, 2 assets
    w = np.array([0.4, 0.4])                                                 # 20% cash
    bh, _ = MC.wealth_paths(R, w, _p(initial_value=1000.0), CostAssumptions())
    v0 = 1000 - 2 * 2                                                        # EGP 2 per asset bought at the start
    assert bh[0, 0] == pytest.approx(v0)
    assert bh[0, -1] == pytest.approx(0.4 * v0 * 1.1 * 1.1 * 0.8 + 0.4 * v0 * 0.95 * 0.95 * 1.1 + 0.2 * v0)
    cost = CostAssumptions(spread_bps=100)                                  # 1% of turnover + EGP 2 per traded asset
    rb, info = MC.wealth_paths(R, w, _p(initial_value=1000.0, rebalance="periodic", rebalance_every=2), cost)
    v0 = 1000 - (4 + 0.01 * 800)
    h1, h2 = 0.4 * v0 * 1.21, 0.4 * v0 * 0.9025
    total = h1 + h2 + 0.2 * v0
    turnover = abs(total * 0.4 - h1) + abs(total * 0.4 - h2)
    after = total - (2 * 2 + 0.01 * turnover)
    assert rb[0, 2] == pytest.approx(after)
    assert rb[0, 3] == pytest.approx(after * 0.4 * 0.8 + after * 0.4 * 1.1 + after * 0.2)
    assert info["rebalance_costs_mean"] == pytest.approx(12 + 4 + 0.01 * turnover)
    allcash, _ = MC.wealth_paths(R, np.zeros(2), _p(initial_value=1000.0), CostAssumptions(cash_rate_annual=0.252))
    assert allcash[0, -1] == pytest.approx(1000 * 1.252 ** (3 / 252))


def test_var_and_es_match_a_known_normal_distribution():
    x = np.random.default_rng(0).normal(0.001, 0.02, 400_000)
    v, e = MC.var_es(x, 0.99)
    z = sps.norm.ppf(0.99)
    assert v == pytest.approx(-(0.001 - z * 0.02), rel=0.01)
    assert e == pytest.approx(-(0.001 - 0.02 * sps.norm.pdf(z) / 0.01), rel=0.01)
    assert e >= v


def test_parametric_scenarios_reproduce_the_estimated_moments_and_t_keeps_the_covariance():
    panel = synthetic_panel(seed=9, n_assets=3, n_sessions=600, corr=0.5)
    lr = np.log1p(MC.complete_rows(panel))
    for method in ("parametric_normal", "parametric_t"):
        R, gen = MC.scenarios(panel, _p(method=method, n_paths=2000, horizon=50), np.random.default_rng(1))
        sim = np.log1p(R.reshape(-1, 3))
        assert np.allclose(sim.mean(axis=0), lr.mean(axis=0), atol=2e-4)
        assert np.allclose(np.cov(sim, rowvar=False), np.cov(lr, rowvar=False), rtol=0.08)
        assert "PARAMETRIC ASSUMPTION" in gen["label"]
    R, _ = MC.scenarios(panel, _p(method="parametric_t", t_df=3.0, n_paths=2000, horizon=50), np.random.default_rng(1))
    assert sps.kurtosis(np.log1p(R.reshape(-1, 3))[:, 0]) > 1.0               # fatter tails than the normal


def test_breaches_stresses_and_labels():
    panel = synthetic_panel(seed=4, n_assets=4, n_sessions=400, vol_ann=0.5)
    res = MC.run(panel, _p(n_paths=500, horizon=60, drawdown_threshold=0.1), 3, CostAssumptions())
    s = res.summary
    assert 0 < s["breach_drawdown_freq"] <= 1 and s["sim_horizon_es"] >= s["sim_horizon_var"]
    assert "not real-world probabilities" in s["frequencies_note"] and "not risk-neutral" in s["pricing_note"]
    st = res.artifacts["stresses"]
    assert "historical worst window" in set(st["kind"]) and any(k.startswith("parametric") for k in st["kind"])
    bands = res.artifacts["wealth_bands"]
    assert (bands["p5"] <= bands["p50"]).all() and (bands["p50"] <= bands["p95"]).all()


def test_the_resource_bound_and_custom_weights_are_enforced():
    panel = synthetic_panel(seed=4, n_assets=4, n_sessions=100)
    with pytest.raises(ValueError, match="bound"):
        MC.run(panel, _p(n_paths=50_000, horizon=1260), 1, CostAssumptions())
    with pytest.raises(ValueError, match="custom_weights"):
        MC.run(panel, _p(weights="custom", custom_weights=[0.5, 0.5]), 1, CostAssumptions())


# ------------------------------------------------------------------------------------------ T-038 regression tests
def test_version_is_montecarlo_risk_2():
    assert MC.VERSION == "montecarlo-risk/2" and MC.SPEC.version == "montecarlo-risk/2"


def test_var_es_includes_observations_tied_with_the_quantile_despite_float_rounding():
    x = np.array([-.10, -.08, -.06, -.04, -.02, 0, .02, .04, .06, .08, .10])
    v, e = MC.var_es(x, 0.8)                                       # 1 - 0.8 = 0.19999999999999996: tie must still count
    assert v == pytest.approx(0.06) and e == pytest.approx(0.08)
    v, e = MC.var_es(x, 0.75)                                      # position 2.5, no tie: q = -0.05, tail {-.10, -.08, -.06}
    assert v == pytest.approx(0.05) and e == pytest.approx(0.08)
    assert MC.var_es(np.array([0.05, 0.05, 0.05]), 0.9) == (pytest.approx(-0.05), pytest.approx(-0.05))   # constant data


def test_var_es_does_not_pull_in_an_observation_clearly_above_the_quantile():
    x = np.array([-.10, -.08, -.06, -.04, -.02, 0, .02, .04, .06, .08, .10])
    v, e = MC.var_es(x, 0.8)
    assert -v < -.05                                                # -0.04 lies above the quantile -0.06: not in the tail
    assert e < 0.0801


def test_var_es_tail_is_scale_free_and_refuses_non_finite_input():
    x = np.array([-.10, -.08, -.06, -.06 + 2e-9, -.02, 0, .02, .04, .06, .08, 1e4])   # level 0.8: pos 2 -> tail 3 smallest
    v, e = MC.var_es(x, 0.8)
    assert v == pytest.approx(0.06) and e == pytest.approx(0.08)                        # the 1e4 outlier must not widen it
    y = np.arange(1001.0) / 1000.0 - 0.5
    assert MC.var_es(y, 0.9)[1] == pytest.approx(-y[:101].mean(), rel=1e-12)
    for bad in (np.inf, -np.inf, np.nan):
        with pytest.raises(ValueError, match="non-finite"):
            MC.var_es(np.array([-.1, 0.0, bad]), 0.9)


def test_var_es_tail_includes_every_tie_with_the_order_statistic():
    v, e = MC.var_es(np.array([-5.0, 0.0, 0.0, 0.0]), 0.5)       # pos 1.5, q = 0: tail is all four, ES = 5/4
    assert v == pytest.approx(0.0, abs=1e-12) and e == pytest.approx(1.25)
    x = np.array([-4.0, -2.0, -2.0, -2.0, 1.0, 3.0, 5.0, 7.0, 9.0, 11.0])   # level 0.6: pos 3.6, x_(3) = -2
    v, e = MC.var_es(x, 0.6)                                      # q = -2 + 0.6 * 3 = -0.2; tail {-4,-2,-2,-2}: ES 10/4
    assert v == pytest.approx(0.2) and e == pytest.approx(2.5)


def test_parametric_t_does_not_report_a_mean_but_keeps_median_and_quantiles():
    panel = synthetic_panel(seed=5, n_assets=2, n_sessions=300)
    r = MC.run(panel, _p(method="parametric_t", t_df=3.0, horizon=20, n_paths=300), 1, CostAssumptions())
    assert r.summary["terminal_return_mean"] is None and "infinite" in r.summary["terminal_return_mean_note"]
    assert "mean" not in r.artifacts["wealth_bands"].columns
    assert np.isfinite(r.summary["terminal_return_p50"]) and np.isfinite(r.summary["terminal_return_p95"])
    n = MC.run(panel, _p(method="parametric_normal", horizon=20, n_paths=300), 1, CostAssumptions())
    assert np.isfinite(n.summary["terminal_return_mean"]) and "mean" in n.artifacts["wealth_bands"].columns
    assert "terminal_return_mean_note" not in n.summary


def test_limitations_disclose_gap_nonuniformity_stress_conventions_and_the_t_mean():
    lim = " ".join(MC.SPEC.limitations).lower()
    for phrase in ("non-uniform", "run end", "daily-rebalanced", "ignoring drift and cash", "no finite mean", "ties"):
        assert phrase in lim or phrase == "ties" and "tied" in lim, phrase

