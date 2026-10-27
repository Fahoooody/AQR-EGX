"""Efficient frontier optimizer (``quant.frontier``): analytic minimum variance, constraints honoured (bounds, cash,
turnover, long only), infeasible targets and undefined maximum Sharpe reported rather than relaxed, shrinkage, training-
only estimation, a monotone frontier and out-of-sample baselines after costs."""
from __future__ import annotations

import math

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
    # the limit is enforced on the risky sleeve (the weights that sum to 1 inside the frame), so that is what is reported
    assert t.summary["risky_sum_weights"] == pytest.approx(1.0)
    assert t.summary["status"] == "OPTIMAL" and t.summary["risky_turnover_from_equal_weight"] <= 0.2 + 1e-5
    assert t.artifacts["oos_comparison"].set_index("portfolio").loc["selected",
                                                                   "risky_turnover_from_equal_weight"] <= 0.2 + 1e-5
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


def test_panel_limits_and_contradictory_parameters_are_refusals_not_crashes(tmp_path):
    """The estimator guard and the test-session guard are statements about the panel; min_weight > max_weight is a
    statement about the parameters. All three reach the register as REFUSED (MethodRefused), like the covariance
    engine's boundary, rather than as FAILED crashes."""
    from egxlab.quant.workbench import MethodRefused

    q = QuantHome(tmp_path / "q")
    with pytest.raises(MethodRefused, match="min_weight must not exceed max_weight"):
        FR.run(synthetic_panel(seed=6, n_assets=4, n_sessions=400), _p(min_weight=0.5, max_weight=0.2), 0,
               CostAssumptions())
    with pytest.raises(MethodRefused, match="need at least 20 test sessions"):
        FR.run(synthetic_panel(seed=6, n_assets=4, n_sessions=25), _p(train_fraction=0.9), 0, CostAssumptions())
    rec, _ = run_experiment(q, "frontier",
                            panel_spec={"kind": "synthetic", "seed": 4, "n_assets": 3, "n_sessions": 51},
                            params={"train_fraction": 0.58})
    assert rec.status == "REFUSED", (rec.status, rec.error)
    assert "too few to estimate a covariance" in rec.error


def test_hrp_matches_inverse_variance_for_uncorrelated_assets():
    rng = np.random.default_rng(1)
    train = pd.DataFrame(rng.normal(0, [0.01, 0.02, 0.04], (5000, 3)), columns=["A", "B", "C"])
    w = FR.hrp_weights(train)
    iv = 1 / train.var().to_numpy()
    assert w.sum() == pytest.approx(1.0) and (w > 0).all()
    assert w.to_numpy() == pytest.approx(iv / iv.sum(), rel=0.08)


# ------------------------------------------------------------------- risky sleeve vs total portfolio (QRP-002)
def test_sleeve_report_matches_hand_arithmetic_at_zero_ten_and_large_cash():
    """Two assets, fixed weights: every total figure must equal the hand-written arithmetic, not a second estimate."""
    mu = pd.Series({"A": 0.10, "B": 0.20})
    cov = pd.DataFrame([[0.04, 0.0], [0.0, 0.09]], index=mu.index, columns=mu.index)
    w = pd.Series({"A": 0.75, "B": 0.25})
    ret = 0.75 * 0.10 + 0.25 * 0.20
    vol = math.sqrt(0.75 ** 2 * 0.04 + 0.25 ** 2 * 0.09)
    for cash, rate in ((0.0, 0.0), (0.1, 0.05), (0.9, 0.05)):
        s = FR.sleeve_report(w, mu, cov, cash, rate, risk_free_rate=0.05)
        assert set(s) == set(FR.SLEEVE_KEYS) | {"sleeve_note"}
        assert s["risky_expected_return_ann"] == pytest.approx(ret, rel=1e-12)
        assert s["risky_volatility_ann"] == pytest.approx(vol, rel=1e-12)
        assert s["risky_effective_n"] == pytest.approx(1 / (0.75 ** 2 + 0.25 ** 2), rel=1e-12)
        assert s["risky_max_weight"] == pytest.approx(0.75) and s["risky_sum_weights"] == pytest.approx(1.0)
        assert s["total_expected_return_ann"] == pytest.approx((1 - cash) * ret + cash * rate, rel=1e-12)
        assert s["total_volatility_ann"] == pytest.approx((1 - cash) * vol, rel=1e-12)
        # cash earning exactly the excess rate cannot change Sharpe: both sleeves scale by the same (1 - cash)
        assert s["total_sharpe_ann"] == pytest.approx(s["risky_sharpe_ann"], rel=1e-12)
    # a cash rate BELOW the excess rate is a different portfolio, and the two Sharpe ratios must then differ
    cheap = FR.sleeve_report(w, mu, cov, 0.5, 0.02, risk_free_rate=0.05)
    assert abs(cheap["total_sharpe_ann"] - cheap["risky_sharpe_ann"]) > 1e-3
    assert cheap["total_sharpe_ann"] < cheap["risky_sharpe_ann"]


def test_the_cash_sleeve_is_reported_separately_from_the_risky_sleeve():
    panel = synthetic_panel(seed=3, n_assets=5, n_sessions=500)
    res = FR.run(panel, _p(objective="min_variance", cash_weight=0.25), 0, CostAssumptions(cash_rate_annual=0.12))
    s = res.summary
    assert s["risky_sum_weights"] == pytest.approx(1.0, abs=1e-9)
    assert s["cash_weight"] == pytest.approx(0.25) and s["cash_return_assumed_ann"] == pytest.approx(0.12)
    assert s["total_expected_return_ann"] == pytest.approx(0.75 * s["risky_expected_return_ann"] + 0.25 * 0.12,
                                                           rel=1e-12)
    assert s["total_volatility_ann"] == pytest.approx(0.75 * s["risky_volatility_ann"], rel=1e-12)
    w = res.artifacts["weights"]["selected"]
    assert w.sum() == pytest.approx(1.0, abs=1e-9) and w["CASH"] == pytest.approx(0.25)
    assert w.drop("CASH").sum() == pytest.approx(0.75, abs=1e-9)
    # the frontier table is the risky sleeve: its minimum-variance point is the unscaled portfolio, not the 75/25 one
    f = res.artifacts["frontier"]
    first = f.iloc[0]
    assert first["expected_return"] == pytest.approx(s["risky_expected_return_ann"], rel=2e-2)
    assert first["volatility"] == pytest.approx(s["risky_volatility_ann"], rel=2e-2)
    for gone in ("expected_return_ann", "volatility_ann", "sharpe_ann", "max_weight_used", "effective_n"):
        assert gone not in s, gone
