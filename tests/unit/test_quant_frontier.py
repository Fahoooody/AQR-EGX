"""Efficient frontier optimizer (``quant.frontier``): analytic minimum variance, constraints honoured (bounds, cash,
turnover, long only), infeasible targets and undefined maximum Sharpe reported rather than relaxed, shrinkage, training-
only estimation, a monotone frontier and out-of-sample baselines after costs."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import frontier as FR
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import run_experiment, validate_params


def _p(**kw):
    return validate_params(FR.SPEC, kw)


def test_two_uncorrelated_assets_min_variance_is_inverse_variance():
    rng = np.random.default_rng(0)
    train = pd.DataFrame(np.column_stack([rng.normal(0, 0.01, 3000), rng.normal(0, 0.02, 3000)]), columns=["A0", "A1"])
    mu, cov = FR.estimate(train, _p(covariance="sample"))
    w, d = FR.optimise(mu, cov, train, _p(covariance="sample"))
    s2 = np.diag(cov.to_numpy())
    assert d["status"] == "OPTIMAL"
    assert w.to_numpy() == pytest.approx((1 / s2) / (1 / s2).sum(), abs=2e-3)


def test_constraints_are_honoured_and_long_only():
    panel = synthetic_panel(seed=3, n_assets=5, n_sessions=500)
    res = FR.run(panel, _p(max_weight=0.3, cash_weight=0.1, objective="min_variance"), 0, CostAssumptions())
    w = res.artifacts["weights"]["selected"]
    assert res.summary["status"] == "OPTIMAL"
    assert w.drop("CASH").max() <= 0.3 * 0.9 + 1e-6 and (w.drop("CASH") >= -1e-9).all()
    assert w["CASH"] == pytest.approx(0.1) and w.sum() == pytest.approx(1.0)
    t = FR.run(panel, _p(max_turnover=0.2, objective="target_volatility", target_volatility=0.5), 0, CostAssumptions())
    assert t.summary["status"] == "OPTIMAL" and t.summary["turnover_from_equal_weight"] <= 0.2 + 1e-5
    ms = FR.run(panel, _p(max_turnover=0.2, objective="max_sharpe", risk_free_rate=-0.5), 0, CostAssumptions())
    assert ms.summary["status"] == "UNSUPPORTED"                     # reported, never a silently different problem


def test_infeasible_and_undefined_objectives_are_reported_not_relaxed():
    panel = synthetic_panel(seed=3, n_assets=4, n_sessions=400)
    hi = FR.run(panel, _p(objective="target_return", target_return=4.0), 0, CostAssumptions())
    assert hi.summary["status"] == "INFEASIBLE" and "attainable range" in hi.summary["reason"]
    assert "selected" not in hi.artifacts["weights"].columns
    bounds = FR.run(panel, _p(max_weight=0.2), 0, CostAssumptions())
    assert bounds.summary["status"] == "INFEASIBLE" and "cannot sum" in bounds.summary["reason"]
    down = synthetic_panel(seed=3, n_assets=4, n_sessions=400, drift_ann=-0.8)
    u = FR.run(down, _p(objective="max_sharpe", risk_free_rate=0.5), 0, CostAssumptions())
    assert u.summary["status"] == "UNDEFINED"


def test_shrinkage_pulls_the_covariance_towards_its_target():
    panel = synthetic_panel(seed=8, n_assets=6, n_sessions=80, corr=0.0)
    train = panel.returns().iloc[1:].dropna()
    _, s = FR.estimate(train, _p(covariance="sample"))
    _, lw = FR.estimate(train, _p(covariance="ledoit_wolf"))
    off = ~np.eye(6, dtype=bool)
    assert np.abs(lw.to_numpy()[off]).mean() < np.abs(s.to_numpy()[off]).mean()


def test_weights_use_training_rows_only():
    panel = synthetic_panel(seed=5, n_assets=4, n_sessions=400)
    later = panel.close.copy()
    cut = int(399 * 0.6) + 1
    later.iloc[cut + 1:] = later.iloc[cut + 1:].to_numpy() * np.linspace(1, 2, len(later) - cut - 1)[:, None]
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, panel.volume)
    a = FR.run(panel, _p(objective="min_variance"), 0, CostAssumptions()).artifacts["weights"]["selected"]
    b = FR.run(other, _p(objective="min_variance"), 0, CostAssumptions()).artifacts["weights"]["selected"]
    pd.testing.assert_series_equal(a, b)


def test_frontier_is_monotone_and_oos_baselines_pay_costs(tmp_path):
    panel = synthetic_panel(seed=6, n_assets=5, n_sessions=600)
    res = FR.run(panel, _p(objective="min_variance", frontier_points=8), 0, CostAssumptions(spread_bps=20))
    f = res.artifacts["frontier"]
    assert len(f) >= 5 and (np.diff(f["volatility"]) >= -1e-6).all() and (np.diff(f["expected_return"]) >= -1e-9).all()
    t = res.artifacts["oos_comparison"]
    assert set(t["portfolio"]) == {"selected", "equal_weight", "inverse_volatility", "sample_min_variance"}
    assert (t["rebalance_costs"] > 0).all()
    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "frontier",
                            panel_spec={"kind": "synthetic", "seed": 6, "n_assets": 5, "n_sessions": 600},
                            params={"objective": "hrp"})
    assert rec.status == "SUCCEEDED" and rec.summary["status"] == "OPTIMAL"


def test_masked_rows_are_dropped_and_counted():
    panel = synthetic_panel(seed=7, n_assets=3, n_sessions=300, mask_prob=0.02, missing_prob=0.01)
    res = FR.run(panel, _p(), 0, CostAssumptions())
    assert res.summary["train_rows_dropped"] > 0 and res.summary["test_rows_excluded_gap_or_mask"] > 0


def test_hrp_matches_inverse_variance_for_uncorrelated_assets():
    rng = np.random.default_rng(1)
    train = pd.DataFrame(rng.normal(0, [0.01, 0.02, 0.04], (5000, 3)), columns=["A", "B", "C"])
    w = FR.hrp_weights(train)
    iv = 1 / train.var().to_numpy()
    assert w.sum() == pytest.approx(1.0) and (w > 0).all()
    assert w.to_numpy() == pytest.approx(iv / iv.sum(), rel=0.08)
