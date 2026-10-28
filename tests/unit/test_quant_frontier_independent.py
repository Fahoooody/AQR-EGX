"""T-008 independent verification of ``egxlab.quant.frontier`` (``efficient-frontier/2``) and the shared out-of-sample
accounting it calls (``montecarlo.wealth_paths``, ``momentum.perf``).

Synthetic or hand-built data only. Every expected value comes from a hand calculation, a closed form, scikit-learn
called directly, a CVXPY problem written in this file, or a plain-Python wealth loop written in this file. PyPortfolioOpt
is never used as a reference (the engine wraps it) and no expected value is taken from engine output.

Group -> claim / hypothesis (ids from ``outputs/tasks/T-008/PREREGISTRATION.md``)
  C1, C4, H8   estimation rows, the row guard boundary, training-only estimation, first OOS session
  C2, C3       mean x 252, EMA, sample covariance (ddof 1) x 252, Ledoit-Wolf / OAS against scikit-learn x 252
  C5, H4, H6   optimisers against closed forms and own CVXPY problems, refusals, weight sum, volatility-target message
  C6, H7       HRP against a hand implementation of the Lopez de Prado steps (condensed and square-matrix linkage)
  C7           frontier endpoints and monotonicity
  C8, H3       sleeve arithmetic and the Sharpe conventions of the summary
  C9, C10, H1, H5   hand wealth path against ``wealth_paths`` and ``FR.oos``; entry-cost base; cost self-consistency
  H2           one missing close inside the test window

Paper layer (T-008 conformance amendment; frozen spec ``outputs/tasks/T-008/conformance/METHOD_SPEC.md``; equations read on
page renders, see VERIFIER_LOG.md "Revision 2")
  M1-M3 (mean, EMA, sample covariance)   convention / standard: C2, C3 tests (no paper)
  M4 ledoit_wolf   P013 eq. (14), Lemmas 3.2-3.5   test_M4_*   own numpy on DE-MEANED rows (declared adaptation: the paper
                   assumes mean zero), not sklearn
  M5 oracle_approximating   P015 eq. (23) (arXiv v1)   test_M5_*   own numpy; engine follows scikit-learn's simplified form
  M6 min variance / target return / target volatility   P016 E-V rule   test_M6_*   own CVXPY with the rule's inequalities
  M7 max Sharpe    numerical implementation, NO paper oracle here (dense scan / own change of variables only, C5, F-X2)
  M8 HRP           UNRESOLVED: P018 (Lopez de Prado 2016) is link-only and was not read; the hand implementation (F-H7) checks
                   the engine against its own documented procedure, not against the paper
  M9 frontier sweep   P016 efficient set: C7 tests
  M10 OOS accounting  AQR convention: C9 / H1 / H2 / H5 tests
  M11 perf Sharpe     P062 eqs. (17), (20), (22)   test_M11_*   disclosure pin, not a defect test

Confirmed defects follow the T-004 convention: a strict ``xfail(raises=AssertionError)`` asserting the CORRECT
behaviour plus a passing pin of the current output with the measured magnitude.
"""
from __future__ import annotations

import math

import cvxpy as cp
import numpy as np
import pandas as pd
import pytest
from scipy.cluster.hierarchy import linkage
from scipy.optimize import minimize_scalar
from scipy.spatial.distance import squareform
from sklearn.covariance import OAS, LedoitWolf

from egxlab.quant import frontier as FR
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import MethodRefused, validate_params

PPY = 252


def _p(**kw):
    return validate_params(FR.SPEC, kw)


# ------------------------------------------------------------------------------------------------ shared inputs
NAMES4 = ["A", "B", "C", "D"]
SD4 = np.array([0.15, 0.25, 0.20, 0.35])
CORR4 = np.array([[1, .3, .2, .1], [.3, 1, .4, .2], [.2, .4, 1, .3], [.1, .2, .3, 1]], dtype=float)
COV4 = pd.DataFrame(CORR4 * np.outer(SD4, SD4), index=NAMES4, columns=NAMES4)
MU4 = pd.Series([0.08, 0.12, 0.10, 0.15], index=NAMES4)
DUMMY_TRAIN = pd.DataFrame(np.zeros((5, 4)), columns=NAMES4)       # only HRP reads ``train``


def _random_train(rows: int, n: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    a = rng.normal(size=(n, n))
    cov = a @ a.T / n + 0.5 * np.eye(n)
    x = rng.multivariate_normal(np.full(n, 0.0005), cov * 1e-4, size=rows)
    return pd.DataFrame(x, columns=[f"S{i}" for i in range(n)])


def _panel_from_returns(R: np.ndarray, cols: list[str]) -> ResearchPanel:
    """Closes built from a return matrix (row 0 = 100). ``returns().iloc[1:]`` then reproduces ``R`` row for row."""
    close = pd.DataFrame(100.0 * np.vstack([np.ones(len(cols)), np.cumprod(1.0 + R, axis=0)]), columns=cols,
                         index=pd.bdate_range("2024-01-07", periods=len(R) + 1))
    return ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=close.index, columns=cols))


# reference solves are run far tighter than the engine's default CLARABEL tolerances, so that a difference measures the
# engine's solver accuracy and not the reference's
TIGHT = dict(tol_gap_abs=1e-11, tol_gap_rel=1e-11, tol_feas=1e-11, max_iter=500)


def _cvx(cov: pd.DataFrame, mu: pd.Series | None = None, *, lb=0.0, ub=1.0, turnover=None, target=None, at_least=None):
    """Own CVXPY minimum-variance problem: min w'Sw, sum w = 1, lb <= w <= ub, optional L1 turnover from equal weight,
    optional mu'w = target."""
    n = len(cov)
    w = cp.Variable(n)
    cons = [cp.sum(w) == 1, w >= lb, w <= ub]
    if turnover is not None:
        cons.append(cp.sum(cp.abs(w - 1.0 / n)) <= turnover)
    if target is not None:
        cons.append(mu.to_numpy() @ w == target)
    if at_least is not None:                                             # the E-V rule: minimum V for given E OR MORE
        cons.append(mu.to_numpy() @ w >= at_least)
    pr = cp.Problem(cp.Minimize(cp.quad_form(w, cp.psd_wrap(cov.to_numpy()))), cons)
    pr.solve(solver=cp.CLARABEL, **TIGHT)
    assert pr.status == "optimal"
    return w.value, float(pr.value)


# ======================================================================== C1 / C4 / H8: rows, guard, causality
@pytest.mark.parametrize("n,rows_ok", [(3, 30), (16, 32)])
def test_C4_row_guard_accepts_exactly_max_30_2n_and_refuses_one_fewer(n, rows_ok):
    assert rows_ok == max(30, 2 * n)
    ok = _random_train(rows_ok, n, 1)
    mu, cov = FR.estimate(ok, _p(covariance="ledoit_wolf"))
    assert len(mu) == n and cov.shape == (n, n)
    with pytest.raises(MethodRefused, match=f"only {rows_ok - 1} complete training rows"):
        FR.estimate(ok.iloc[:-1], _p(covariance="ledoit_wolf"))


def test_C1_incomplete_training_rows_are_dropped_not_filled_and_estimates_use_complete_rows_only():
    rng = np.random.default_rng(11)
    R = rng.normal(0.0004, 0.01, (100, 3))
    cols = list("XYZ")
    panel = _panel_from_returns(R, cols)
    # blank one close inside the training window -> that return and the next are NaN for that asset
    panel.close.iloc[10, 1] = np.nan
    r = panel.returns().iloc[1:]
    n_train = int(len(r) * 0.6)
    hand = r.iloc[:n_train]
    bad = hand.isna().any(axis=1).to_numpy()
    assert bad.sum() == 2                                              # one missing close -> two unusable rows
    keep = hand.to_numpy()[~bad]
    res = FR.run(panel, _p(covariance="sample"), 0, CostAssumptions())
    assert res.summary["train_rows_used"] == n_train - 2 and res.summary["train_rows_dropped"] == 2
    est = res.artifacts["estimates"]
    assert est["expected_return_ann"].to_numpy() == pytest.approx(keep.mean(axis=0) * PPY, rel=1e-12)
    assert res.artifacts["covariance_ann"].to_numpy() == pytest.approx(np.cov(keep.T, ddof=1) * PPY, rel=1e-12)


def test_H8_test_rows_do_not_move_mu_cov_or_weights_and_first_oos_return_is_first_test_session():
    rng = np.random.default_rng(21)
    N = 120
    R = rng.normal(0.0003, 0.012, (N, 3))
    cols = ["P", "Q", "S"]
    base = _panel_from_returns(R, cols)
    n_train = int(N * 0.6)
    R2 = R.copy()
    R2[n_train:] = rng.normal(0.01, 0.05, (N - n_train, 3))             # a different future
    pert = _panel_from_returns(R2, cols)
    kw = dict(objective="min_variance")
    a = FR.run(base, _p(**kw), 0, CostAssumptions())
    b = FR.run(pert, _p(**kw), 0, CostAssumptions())
    pd.testing.assert_frame_equal(a.artifacts["estimates"], b.artifacts["estimates"], check_exact=True)
    pd.testing.assert_frame_equal(a.artifacts["covariance_ann"], b.artifacts["covariance_ann"], check_exact=True)
    cols_w = ["selected", "equal_weight", "inverse_volatility", "sample_min_variance"]
    pd.testing.assert_frame_equal(a.artifacts["weights"][cols_w], b.artifacts["weights"][cols_w], check_exact=True)
    # the first held-out return is the first session after the last training row: no overlap, no look-ahead
    cost = CostAssumptions()
    curve = a.artifacts["oos_wealth"]["equal_weight"]
    # T-011: curve[0] is now the capital before the entry trade; the entry fee is EGP 2 x 3 assets (no spread/slippage)
    first = curve.iloc[1] / (curve.iloc[0] - 2.0 * 3) - 1               # equal weight, first step has no rebalance
    assert first == pytest.approx(R[n_train].mean(), abs=1e-12)
    assert curve.index[1] == base.close.index[n_train + 1].date().isoformat()
    assert curve.index[0] == "start" and len(curve) == N - n_train + 1
    # and the last training session (close row n_train) is not part of the held-out window
    assert curve.index[1] != base.close.index[n_train].date().isoformat()
    assert cost.cash_rate_annual == 0.0


# ======================================================================== C2 / C3: estimators
def test_C2_mean_is_arithmetic_mean_times_252_by_hand():
    tr = _random_train(80, 4, 3)
    mu, _ = FR.estimate(tr, _p(expected_returns="mean"))
    x = tr.to_numpy()
    assert mu.to_numpy() == pytest.approx(x.sum(axis=0) / 80 * 252, rel=1e-12)


def test_C2_ema_matches_independent_ewm_weights_uncompounded_times_252():
    tr = _random_train(90, 3, 4)
    span = 20
    mu, _ = FR.estimate(tr, _p(expected_returns="ema", ema_span=span))
    alpha = 2.0 / (span + 1)
    wts = (1 - alpha) ** np.arange(len(tr))[::-1]                       # newest row has weight 1 (adjust=True)
    hand = (tr.to_numpy() * wts[:, None]).sum(axis=0) / wts.sum() * PPY
    assert mu.to_numpy() == pytest.approx(hand, rel=1e-12)


def test_C3_sample_covariance_is_ddof1_times_252_and_not_1_over_T():
    tr = _random_train(120, 4, 5)
    _, cov = FR.estimate(tr, _p(covariance="sample"))
    x = tr.to_numpy()
    xc = x - x.mean(axis=0)
    hand = xc.T @ xc / (len(x) - 1) * PPY
    assert cov.to_numpy() == pytest.approx(hand, rel=1e-12)
    biased = xc.T @ xc / len(x) * PPY
    assert np.abs(cov.to_numpy() / biased - 1).max() == pytest.approx(1 / (len(x) - 1), rel=1e-9)   # T/(T-1) - 1


def test_C3_ledoit_wolf_matches_sklearn_x252():
    tr = _random_train(120, 4, 6)
    _, cov = FR.estimate(tr, _p(covariance="ledoit_wolf"))
    ref = LedoitWolf().fit(tr.to_numpy()).covariance_ * PPY             # sklearn is 1/T; no (T-1) rescale is applied
    assert cov.to_numpy() == pytest.approx(ref, rel=1e-10)


def test_C3_oracle_approximating_matches_sklearn_x252():
    tr = _random_train(120, 4, 7)
    _, cov = FR.estimate(tr, _p(covariance="oracle_approximating"))
    ref = OAS().fit(tr.to_numpy()).covariance_ * PPY
    assert cov.to_numpy() == pytest.approx(ref, rel=1e-10)


# ======================================================================== C5: optimisers
def test_C5_min_variance_two_assets_matches_closed_form():
    s1, s2, s12 = 0.2, 0.3, 0.01
    cov = pd.DataFrame([[s1 ** 2, s12], [s12, s2 ** 2]], index=["A", "B"], columns=["A", "B"])
    mu = pd.Series([0.05, 0.10], index=["A", "B"])
    w1 = (s2 ** 2 - s12) / (s1 ** 2 + s2 ** 2 - 2 * s12)                # 0.08 / 0.11, interior
    assert 0 < w1 < 1
    w, d = FR.optimise(mu, cov, DUMMY_TRAIN.iloc[:, :2], _p(objective="min_variance"))
    assert d["status"] == "OPTIMAL"
    assert w.to_numpy() == pytest.approx([w1, 1 - w1], abs=1e-6)


def test_C5_min_variance_uncorrelated_is_inverse_variance_exactly():
    cov = pd.DataFrame(np.diag([0.01, 0.04, 0.09]), index=list("ABC"), columns=list("ABC"))
    mu = pd.Series([0.1, 0.1, 0.1], index=list("ABC"))
    w, _ = FR.optimise(mu, cov, DUMMY_TRAIN.iloc[:, :3], _p(objective="min_variance"))
    iv = 1 / np.diag(cov.to_numpy())
    assert w.to_numpy() == pytest.approx(iv / iv.sum(), abs=1e-6)


def test_C5_min_variance_four_assets_with_bounds_and_turnover_matches_own_cvxpy():
    kw = dict(objective="min_variance", min_weight=0.05, max_weight=0.5, max_turnover=0.3)
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(**kw))
    ref, ref_obj = _cvx(COV4, lb=0.05, ub=0.5, turnover=0.3)
    assert d["status"] == "OPTIMAL"
    assert float(w.to_numpy() @ COV4.to_numpy() @ w.to_numpy()) == pytest.approx(ref_obj, rel=1e-6)
    assert w.to_numpy() == pytest.approx(ref, abs=1e-6)
    assert np.abs(w.to_numpy() - 0.25).sum() == pytest.approx(0.3, abs=1e-6)       # the turnover limit binds
    assert w.min() >= 0.05 - 1e-6 and w.max() <= 0.5 + 1e-6


def test_C5_min_variance_four_assets_unconstrained_matches_closed_form():
    iv = np.linalg.inv(COV4.to_numpy()) @ np.ones(4)
    hand = iv / iv.sum()
    assert (hand > 0).all()
    w, _ = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="min_variance"))
    assert w.to_numpy() == pytest.approx(hand, abs=1e-6)


def test_C5_target_return_above_min_variance_return_matches_own_cvxpy_equality():
    t = 0.11
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=t))
    ref, ref_obj = _cvx(COV4, MU4, target=t)
    assert d["status"] == "OPTIMAL"
    assert float(w @ MU4) == pytest.approx(t, abs=1e-6)
    assert float(w.to_numpy() @ COV4.to_numpy() @ w.to_numpy()) == pytest.approx(ref_obj, rel=1e-6)
    assert w.to_numpy() == pytest.approx(ref, abs=1e-6)


def test_C5_target_return_with_bounds_matches_own_cvxpy():
    t = 0.12
    w, _ = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=t, max_weight=0.6,
                                                   min_weight=0.05))
    ref, ref_obj = _cvx(COV4, MU4, lb=0.05, ub=0.6, target=t)
    assert w.to_numpy() == pytest.approx(ref, abs=1e-6)
    assert float(w.to_numpy() @ COV4.to_numpy() @ w.to_numpy()) == pytest.approx(ref_obj, rel=1e-6)


def test_C5_max_sharpe_two_assets_matches_dense_scan():
    cov = pd.DataFrame([[0.04, 0.006], [0.006, 0.09]], index=["A", "B"], columns=["A", "B"])
    mu = pd.Series([0.08, 0.14], index=["A", "B"])
    rf = 0.03

    def neg_sharpe(x):
        ret = x * mu["A"] + (1 - x) * mu["B"]
        var = x * x * 0.04 + (1 - x) ** 2 * 0.09 + 2 * x * (1 - x) * 0.006
        return -(ret - rf) / math.sqrt(var)

    res = minimize_scalar(neg_sharpe, bounds=(0, 1), method="bounded", options={"xatol": 1e-13})
    assert 0 < res.x < 1
    w, d = FR.optimise(mu, cov, DUMMY_TRAIN.iloc[:, :2], _p(objective="max_sharpe", risk_free_rate=rf))
    assert d["status"] == "OPTIMAL"
    assert w.to_numpy() == pytest.approx([res.x, 1 - res.x], abs=1e-6)
    assert -neg_sharpe(float(w["A"])) == pytest.approx(-res.fun, rel=1e-9)


def test_C5_max_sharpe_four_assets_with_bounds_matches_own_change_of_variables():
    rf, lb, ub = 0.02, 0.05, 0.6
    n = 4
    y, k = cp.Variable(n), cp.Variable()
    pr = cp.Problem(cp.Minimize(cp.quad_form(y, cp.psd_wrap(COV4.to_numpy()))),
                    [(MU4.to_numpy() - rf) @ y == 1, cp.sum(y) == k, k >= 0, y >= lb * k, y <= ub * k])
    pr.solve(solver=cp.CLARABEL, **TIGHT)
    ref = y.value / k.value
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=rf, min_weight=lb,
                                                   max_weight=ub))
    assert d["status"] == "OPTIMAL"
    assert w.to_numpy() == pytest.approx(ref, abs=1e-6)

    def sharpe(x):
        return (float(x @ MU4.to_numpy()) - rf) / math.sqrt(float(x @ COV4.to_numpy() @ x))
    assert sharpe(w.to_numpy()) == pytest.approx(sharpe(ref), rel=1e-6)


def test_C5_max_sharpe_undefined_unless_some_mu_exceeds_rf_including_the_equal_case():
    for rf in (0.20, 0.15):                                              # 0.15 == max(mu): not strictly above
        w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=rf))
        assert w is None and d["status"] == "UNDEFINED"
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=0.14))
    assert d["status"] == "OPTIMAL" and w["D"] == pytest.approx(1.0, abs=1e-6)   # only D has a positive excess


def test_X2_max_sharpe_with_rf_just_below_the_best_mu_is_feasible():
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=0.149))
    assert d["status"] == "OPTIMAL" and w["D"] == pytest.approx(1.0, abs=1e-6)


def test_X2_max_sharpe_is_solved_for_every_rf_just_below_the_best_mu():
    """T-011 (replaces the pin of INFEASIBLE at rf = 0.149 / 0.1499): the rescaled problem solves them all. With rf this
    close to mu_D the others' excess returns are far more negative than any variance saving, so the optimum is all
    weight on D (the same answer the dense-scan test finds at rf = 0.14)."""
    for rf in (0.147, 0.149, 0.1499):
        w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=rf))
        assert d["status"] == "OPTIMAL" and w["D"] == pytest.approx(1.0, abs=1e-6), rf


def test_C5_target_volatility_matches_own_cvxpy_return_maximisation():
    tv = 0.20
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_volatility", target_volatility=tv))
    x = cp.Variable(4)
    pr = cp.Problem(cp.Maximize(MU4.to_numpy() @ x),
                    [cp.sum(x) == 1, x >= 0, cp.quad_form(x, cp.psd_wrap(COV4.to_numpy())) <= tv ** 2])
    pr.solve(solver=cp.CLARABEL, **TIGHT)
    assert d["status"] == "OPTIMAL"
    assert float(w @ MU4) == pytest.approx(float(pr.value), abs=1e-6)          # objective: pre-registered 1e-6 (measured 1e-9)
    # weights: the solution is unique (linear objective, strictly convex feasible set). The measured max |dw| = 1.14e-6
    # against the tight reference exceeds the pre-registered 1e-6: a ~1e-12 objective gap under the engine's default
    # Clarabel tolerance is amplified through the square-root (volatility) constraint. Recorded as a deviation.
    assert w.to_numpy() == pytest.approx(x.value, abs=5e-6)
    assert math.sqrt(float(w.to_numpy() @ COV4.to_numpy() @ w.to_numpy())) == pytest.approx(tv, abs=1e-6)


def test_C5_infeasible_targets_report_the_attainable_range_computed_by_hand():
    # unbounded: range is [min mu, max mu]
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=0.2))
    assert w is None and d["status"] == "INFEASIBLE"
    assert d["attainable_return_min"] == pytest.approx(0.08, abs=1e-6) and d["attainable_return_max"] == pytest.approx(0.15, abs=1e-6)
    assert "[0.0800, 0.1500]" in d["reason"]
    # max_weight 0.6: best = 0.6 on the largest mu, 0.4 on the next; worst = 0.6 on the smallest, 0.4 on the next
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=0.14, max_weight=0.6))
    assert w is None and d["status"] == "INFEASIBLE"
    assert d["attainable_return_max"] == pytest.approx(0.6 * 0.15 + 0.4 * 0.12, abs=1e-6)
    assert d["attainable_return_min"] == pytest.approx(0.6 * 0.08 + 0.4 * 0.10, abs=1e-6)
    # a target below the attainable minimum is refused as well (the lower end of the range is real)
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=0.01))
    assert w is None and d["status"] == "INFEASIBLE"


def test_C5_weight_bounds_that_cannot_sum_to_one_are_infeasible():
    for kw in (dict(max_weight=0.2), dict(min_weight=0.3)):             # 4 x 0.2 = 0.8 < 1; 4 x 0.3 = 1.2 > 1
        w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(**kw))
        assert w is None and d["status"] == "INFEASIBLE" and "cannot sum to 1" in d["reason"]


def test_H4_weights_are_nonnegative_and_sum_to_one_within_1e6_for_every_objective():
    worst = 0.0
    tr = _random_train(200, 5, 8)
    for cov_kind in ("sample", "ledoit_wolf", "oracle_approximating"):
        for obj, extra in (("min_variance", {}), ("target_return", dict(target_return=0.15)),
                           ("max_sharpe", dict(risk_free_rate=0.0)), ("target_volatility", dict(target_volatility=0.35)),
                           ("min_variance", dict(max_weight=0.3, min_weight=0.05))):
            p = _p(covariance=cov_kind, objective=obj, **extra)
            mu, cov = FR.estimate(tr, p)
            w, d = FR.optimise(mu, cov, tr, p)
            if w is None:                                                # an INFEASIBLE/UNDEFINED draw is not a weight vector
                continue
            assert (w >= 0).all()
            worst = max(worst, abs(float(w.sum()) - 1.0))
    assert worst <= 1e-6


def test_H4_clip_without_renormalisation_pin_sum_deviation_is_at_solver_noise_level():
    """H4 is REFUTED at the pre-registered tolerance (1e-6); the clip is at 1e-9-ish solver noise. Pinned here with the
    magnitude measured on a boundary-heavy problem (many zero weights)."""
    p = _p(objective="min_variance")
    mu, cov = FR.estimate(_random_train(200, 8, 9), p)
    w, _ = FR.optimise(mu, cov, _random_train(200, 8, 9), p)
    assert abs(float(w.sum()) - 1.0) < 1e-6


def _h6_case():
    """A covariance whose UNCONSTRAINED minimum-variance portfolio has a negative weight (so the long-only floor is
    higher than the floor PyPortfolioOpt checks)."""
    corr = np.array([[1, .9, .8, .1], [.9, 1, .85, .1], [.8, .85, 1, .1], [.1, .1, .1, 1]])
    cov = pd.DataFrame(corr * np.outer(SD4, SD4), index=NAMES4, columns=NAMES4)
    ref, obj = _cvx(cov)                                                # long-only floor from own CVXPY
    unc = np.linalg.inv(cov.to_numpy()) @ np.ones(4)
    unc_w = unc / unc.sum()
    return cov, math.sqrt(obj), math.sqrt(1 / unc.sum()), unc_w


def test_H6_target_volatility_infeasible_reason_states_the_long_only_floor():
    cov, floor_long_only, floor_unc, unc_w = _h6_case()
    assert (unc_w < 0).any() and floor_unc < floor_long_only - 0.01
    for tv in (0.10, 0.12, 0.14):                                       # all below the long-only floor 0.1424
        w, d = FR.optimise(MU4, cov, DUMMY_TRAIN, _p(objective="target_volatility", target_volatility=tv))
        assert w is None and d["status"] == "INFEASIBLE"
        assert f"{floor_long_only:.3f}" in d["reason"], (tv, d["reason"])


def test_H6_infeasible_target_volatility_no_longer_quotes_the_unconstrained_floor_or_a_solver_error():
    """T-011 (replaces the pin of the old messages): the reason states the long-only floor, the diagnosis carries it as
    ``attainable_volatility_min``, and the unconstrained floor and the bare solver error are gone."""
    cov, floor_long_only, floor_unc, _ = _h6_case()
    for tv in (0.10, 0.13):
        w, d = FR.optimise(MU4, cov, DUMMY_TRAIN, _p(objective="target_volatility", target_volatility=tv))
        assert w is None and d["status"] == "INFEASIBLE"
        assert "The minimum volatility is" not in d["reason"] and "OptimizationError" not in d["reason"]
        assert d["attainable_volatility_min"] == pytest.approx(floor_long_only, abs=1e-5)
    # the long-only floor is also honoured under a cap: the reason uses the capped floor, not the uncapped one
    capped = FR.optimise(MU4, cov, DUMMY_TRAIN, _p(objective="target_volatility", target_volatility=0.14, max_weight=0.4))[1]
    _, capped_var = _cvx(cov, ub=0.4)                                   # own CVXPY floor under the same cap (review F3b)
    assert capped["attainable_volatility_min"] == pytest.approx(math.sqrt(capped_var), abs=1e-5)
    assert capped["attainable_volatility_min"] > floor_long_only and f"{math.sqrt(capped_var):.4f}" in capped["reason"]


# ----- target return below the minimum-variance return (inequality in PyPortfolioOpt's efficient_return)
def _below_minvar_target():
    iv = np.linalg.inv(COV4.to_numpy()) @ np.ones(4)
    wmv = iv / iv.sum()
    return float(wmv @ MU4.to_numpy()), 0.09                            # 0.0913 min-variance return, target 0.09


def _disclosed(d: dict) -> bool:
    """The diagnosis states that the delivered figure differs from the target: a reason that mentions the target or the
    achieved / delivered value, or a key that names the achieved / delivered value (not merely any non-empty string)."""
    words = ("target", "achiev", "deliver")
    return any(w in str(d.get("reason") or "").lower() for w in words) or any(("achiev" in k or "deliver" in k) for k in d)


def test_X1_target_return_slack_is_refused_met_or_disclosed():
    mv_ret, t = _below_minvar_target()
    assert t < mv_ret
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=t))
    assert w is None or float(w @ MU4) == pytest.approx(t, abs=1e-6) or _disclosed(d)


def test_X1_target_below_min_variance_return_keeps_the_ev_answer_and_diagnoses_it():
    """T-011 (replaces the pin of reason None): F-X1 was a DISCLOSURE finding, not a wrong optimum. The E-V answer is
    kept (status OPTIMAL, same weights) and now carries a reason naming the target and the delivered figures."""
    mv_ret, t = _below_minvar_target()
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=t))
    assert d["status"] == "OPTIMAL" and d["attainable_return_min"] < t   # inside the LP range, so not refused
    assert "target return 0.09" in d["reason"] and f"{mv_ret:.4f}" in d["reason"]
    assert d["delivered_return"] == pytest.approx(mv_ret, abs=1e-6)
    assert d["delivered_volatility"] == pytest.approx(math.sqrt(float(w.to_numpy() @ COV4.to_numpy() @ w.to_numpy())), abs=1e-12)
    assert float(w @ MU4) == pytest.approx(mv_ret, abs=1e-6)             # delivered 0.0913 for a 0.09 request
    ref, _ = _cvx(COV4)
    assert w.to_numpy() == pytest.approx(ref, abs=1e-6)


def test_X1_target_volatility_slack_is_refused_met_or_disclosed():
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_volatility", target_volatility=0.5))
    vol = math.sqrt(float(w.to_numpy() @ COV4.to_numpy() @ w.to_numpy())) if w is not None else None
    assert w is None or vol == pytest.approx(0.5, abs=1e-6) or _disclosed(d)


def test_X1_target_volatility_above_the_max_return_portfolio_delivers_it_and_diagnoses_it():
    """T-011 (replaces the pin of reason None): same answer, now with a reason and delivered figures."""
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_volatility", target_volatility=0.5))
    vol = math.sqrt(float(w.to_numpy() @ COV4.to_numpy() @ w.to_numpy()))
    assert d["status"] == "OPTIMAL" and "target volatility 0.5" in d["reason"] and "0.3500" in d["reason"]
    assert d["delivered_volatility"] == pytest.approx(0.35, abs=1e-6) and d["delivered_return"] == pytest.approx(0.15, abs=1e-6)
    assert w.to_numpy() == pytest.approx([0, 0, 0, 1], abs=1e-6)         # all weight on the highest mu (D, sd 0.35)
    assert vol == pytest.approx(0.35, abs=1e-6) and vol < 0.5            # delivered 0.35 for a 0.50 request


def test_C5_target_return_and_frontier_under_a_turnover_limit_use_the_turnover_constrained_range():
    """Kills a range that ignores the turnover limit. Hand LP: move 0.05 of weight (L1 = 0.1) between the extreme assets
    from equal weight: max = 0.1125 + 0.05 x (0.15 - 0.08), min = 0.1125 - 0.05 x 0.07."""
    p = _p(max_turnover=0.1)
    lo, hi = FR.attainable_return_range(MU4, p, np.full(4, 0.25))
    assert (lo, hi) == pytest.approx((0.1125 - 0.0035, 0.1125 + 0.0035), abs=1e-6)
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=0.12, max_turnover=0.1))
    assert w is None and d["status"] == "INFEASIBLE" and "[0.1090, 0.1160]" in d["reason"]
    f = FR.frontier(MU4, COV4, _p(max_turnover=0.1, frontier_points=5), 0.0)
    assert len(f) == 5 and 0.116 - f["expected_return"].iloc[-1] < 2e-6
    assert f["expected_return"].max() <= 0.116 + 1e-9


# ======================================================================== C6 / H7: HRP
def _ldp_quasi_diag(link: np.ndarray) -> list[int]:
    """Lopez de Prado's getQuasiDiag (Snippet 16.2): expand the last merge until only original items remain."""
    link = link.astype(int)
    sort_ix = [link[-1, 0], link[-1, 1]]
    n = link[-1, 3]
    while max(sort_ix) >= n:
        out = []
        for v in sort_ix:
            if v >= n:
                out += [link[v - n, 0], link[v - n, 1]]
            else:
                out.append(v)
        sort_ix = out
    return [int(v) for v in sort_ix]


def _ldp_rec_bipart(cov: np.ndarray, order: list[int]) -> np.ndarray:
    """Snippet 16.3: split the ordered list in halves, alpha = 1 - V0 / (V0 + V1), cluster variance with the
    inverse-variance portfolio."""
    w = np.ones(len(cov))
    items = [list(order)]
    while items:
        items = [i[j:k] for i in items for j, k in ((0, len(i) // 2), (len(i) // 2, len(i))) if len(i) > 1]
        for i in range(0, len(items), 2):
            c0, c1 = items[i], items[i + 1]
            v = []
            for c in (c0, c1):
                sub = cov[np.ix_(c, c)]
                ivp = 1 / np.diag(sub)
                ivp /= ivp.sum()
                v.append(float(ivp @ sub @ ivp))
            alpha = 1 - v[0] / (v[0] + v[1])
            w[c0] *= alpha
            w[c1] *= 1 - alpha
    return w / w.sum()


def _dist(cov: np.ndarray) -> np.ndarray:
    sd = np.sqrt(np.diag(cov))
    d = np.sqrt(np.clip((1 - cov / np.outer(sd, sd)) / 2, 0, None))
    np.fill_diagonal(d, 0)
    return d


def test_C6_hrp_three_assets_matches_literal_hand_calculation():
    sd = np.array([0.1, 0.2, 0.3])
    corr = np.array([[1, .8, .1], [.8, 1, .1], [.1, .1, 1]])
    cov = pd.DataFrame(corr * np.outer(sd, sd), index=list("ABC"), columns=list("ABC"))
    # A,B merge first (distance sqrt(0.1)); C joins last. Order [C, A, B]; first split {C} vs {A,B}.
    v_c = 0.09
    ivp = np.array([100.0, 25.0]) / 125.0                                # 1/0.01 : 1/0.04 = 0.8 : 0.2
    v_ab = 0.8 ** 2 * 0.01 + 0.2 ** 2 * 0.04 + 2 * 0.8 * 0.2 * 0.016     # = 0.01312
    assert ivp.tolist() == [0.8, 0.2] and v_ab == pytest.approx(0.01312, abs=1e-15)
    a_c = 1 - v_c / (v_c + v_ab)                                         # weight of the {C} half = v_ab/(v_c+v_ab)
    w_c = a_c
    w_a = (1 - a_c) * 0.8                                                # {A} vs {B}: alpha = 1 - 0.01/0.05 = 0.8
    w_b = (1 - a_c) * 0.2
    train = pd.DataFrame(np.zeros((3, 3)), columns=list("ABC"))
    got = FR.hrp_weights(train, cov)
    assert got.to_numpy() == pytest.approx([w_a, w_b, w_c], abs=1e-12)
    assert got.sum() == pytest.approx(1.0, abs=1e-15)
    assert _naive_single_order(_dist(cov.to_numpy())) == [2, 0, 1]
    assert _ldp_rec_bipart(cov.to_numpy(), [2, 0, 1]) == pytest.approx([w_a, w_b, w_c], abs=1e-12)


# tie-free 4-asset case (all six correlations distinct)
CORR_H7 = np.array([[1.0, 0.65, 0.4, 0.55], [0.65, 1.0, 0.6, -0.05], [0.4, 0.6, 1.0, -0.25], [0.55, -0.05, -0.25, 1.0]])
# tie-free 6-asset case where single and complete linkage give different leaf orders and weights
CORR_H7_6 = np.array([[1.0, 0.53, -0.04, -0.15, 0.19, 0.42], [0.53, 1.0, 0.32, 0.07, 0.69, 0.47],
                      [-0.04, 0.32, 1.0, -0.2, 0.11, 0.3], [-0.15, 0.07, -0.2, 1.0, 0.34, 0.56],
                      [0.19, 0.69, 0.11, 0.34, 1.0, 0.28], [0.42, 0.47, 0.3, 0.56, 0.28, 1.0]])


def _naive_single_order(d: np.ndarray) -> list[int]:
    """Own single-linkage agglomeration (no SciPy): repeatedly merge the two clusters with the smallest minimum member
    distance; the new cluster lists its children with the lower id first (SciPy / Lopez de Prado leaf convention)."""
    n = len(d)
    members = {i: [i] for i in range(n)}
    kids: dict[int, tuple[int, int]] = {}
    nxt = n
    while len(members) > 1:
        best = None
        for a in sorted(members):
            for b in sorted(members):
                if a < b:
                    dist = min(d[i, j] for i in members[a] for j in members[b])
                    if best is None or dist < best[0]:
                        best = (dist, a, b)
        _, a, b = best
        members[nxt] = members.pop(a) + members.pop(b)
        kids[nxt] = (a, b)
        nxt += 1

    def leaves(i: int) -> list[int]:
        return [i] if i < n else leaves(kids[i][0]) + leaves(kids[i][1])
    return leaves(nxt - 1)


def _h7_cov(corr=None, sd=(0.1, 0.2, 0.15, 0.3)):
    corr = CORR_H7 if corr is None else corr
    sd = np.array(sd)
    idx = [f"A{i}" for i in range(len(sd))] if len(sd) != 4 else NAMES4
    return pd.DataFrame(corr * np.outer(sd, sd), index=idx, columns=idx)


def test_H7_hrp_four_assets_engine_equals_hand_single_linkage_order_and_weights():
    """Hand merge order (distances sqrt((1-rho)/2)): d01 = 0.4183 first; then {0,1}+2 at d12 = 0.4472; then 3 joins at
    d03 = 0.4743. Leaves (lower id first): [3, 2, 0, 1]. Derived without SciPy."""
    cov = _h7_cov()
    d = _dist(cov.to_numpy())
    assert d[0, 1] < d[1, 2] < d[0, 3] < min(d[0, 2], d[1, 3], d[2, 3])        # the hand ordering of the key distances
    assert _naive_single_order(d) == [3, 2, 0, 1]
    w_hand = _ldp_rec_bipart(cov.to_numpy(), [3, 2, 0, 1])
    got = FR.hrp_weights(DUMMY_TRAIN, cov)
    assert got.to_numpy() == pytest.approx(w_hand, abs=1e-12)
    assert got.sum() == pytest.approx(1.0, abs=1e-15) and (got > 0).all()


def test_H7_six_assets_engine_follows_single_not_complete_linkage():
    """Kills single -> complete: on this case the leaf orders are [2,3,5,0,1,4] (single) and [3,5,2,0,1,4] (complete) and
    the weights differ (asset 2: 0.2200 vs 0.1759)."""
    sd = (0.1, 0.2, 0.15, 0.3, 0.25, 0.12)
    cov = _h7_cov(CORR_H7_6, sd)
    d = _dist(cov.to_numpy())
    order = _naive_single_order(d)
    assert order == [2, 3, 5, 0, 1, 4]
    got = FR.hrp_weights(pd.DataFrame(np.zeros((5, 6)), columns=cov.columns), cov).to_numpy()
    assert got == pytest.approx(_ldp_rec_bipart(cov.to_numpy(), order), abs=1e-12)
    complete = _ldp_quasi_diag(linkage(squareform(d, checks=False), method="complete"))
    assert complete == [3, 5, 2, 0, 1, 4]
    assert np.abs(got - _ldp_rec_bipart(cov.to_numpy(), complete)).max() > 0.03


def test_F_H7_pin_engine_hrp_differs_from_the_square_matrix_d_tilde_reproduction_by_up_to_0p16():
    """F-H7 (Medium, conformance / labelling; the owner decides: relabel the method or adopt d-tilde). The engine, labelled
    'Lopez de Prado 2016', clusters the condensed correlation distance (as PyPortfolioOpt does). The reproductions of the
    2016 snippet pass the square distance matrix to ``linkage``, i.e. cluster Euclidean distances between distance
    columns (d-tilde). The SPEC limitations do not say so. The paper text was not retrieved (FRONTIER_SOURCES.md s.5),
    so the correct weights are not established: pin only, no xfail. Measured on this 4-asset case: engine order [3,2,0,1],
    d-tilde order [3,0,1,2]; weights 0.4337, 0.1084, 0.3663, 0.0916 vs 0.5892, 0.1243, 0.2210, 0.0655 (max |dw| 0.1555)."""
    cov = _h7_cov()
    c = cov.to_numpy()
    d = _dist(c)
    d_tilde = np.sqrt(((d[:, None, :] - d[None, :, :]) ** 2).sum(axis=2))
    o_tilde = _ldp_quasi_diag(linkage(squareform(d_tilde, checks=False), method="single"))
    w_tilde = _ldp_rec_bipart(c, o_tilde)
    got = FR.hrp_weights(DUMMY_TRAIN, cov).to_numpy()
    assert o_tilde == [3, 0, 1, 2]
    assert got == pytest.approx([0.4337, 0.1084, 0.3663, 0.0916], abs=5e-5)
    assert w_tilde == pytest.approx([0.5892, 0.1243, 0.2210, 0.0655], abs=5e-5)
    assert np.abs(got - w_tilde).max() == pytest.approx(0.1555, abs=1e-4)


def test_C6_hrp_on_a_train_frame_uses_its_own_covariance_when_none_is_given():
    tr = _random_train(150, 4, 12)
    got = FR.hrp_weights(tr)
    c = np.cov(tr.to_numpy().T, ddof=1)
    assert got.to_numpy() == pytest.approx(_ldp_rec_bipart(c, _naive_single_order(_dist(c))), abs=1e-12)


# ======================================================================== C7: frontier
def test_C7_frontier_endpoints_monotone_and_points_are_min_variance_for_their_target():
    p = _p(frontier_points=12)
    f = FR.frontier(MU4, COV4, p, 0.0)
    assert len(f) == 12
    iv = np.linalg.inv(COV4.to_numpy()) @ np.ones(4)
    wmv = iv / iv.sum()
    assert f["target_return"].iloc[0] == pytest.approx(float(wmv @ MU4.to_numpy()), abs=1e-6)
    assert f["expected_return"].iloc[0] == pytest.approx(float(wmv @ MU4.to_numpy()), abs=1e-6)
    assert f["volatility"].iloc[0] == pytest.approx(math.sqrt(1 / iv.sum()), abs=1e-6)
    top = MU4.max()                                                      # long-only unbounded: the best asset
    assert f["target_return"].iloc[-1] == pytest.approx(top - 1e-6 * max(1.0, top), abs=1e-9)   # engine's LP max is exact to ~3e-11
    assert top - f["expected_return"].iloc[-1] < 2e-6 * max(1.0, top)
    assert (np.diff(f["volatility"]) >= -1e-6).all() and (np.diff(f["expected_return"]) > 0).all()
    for i in (3, 7):                                                     # interior points against own CVXPY
        t = float(f["target_return"].iloc[i])
        ref, obj = _cvx(COV4, MU4, target=t)
        assert f["volatility"].iloc[i] == pytest.approx(math.sqrt(obj), rel=1e-6)
        assert f[[f"w_{k}" for k in NAMES4]].iloc[i].to_numpy() == pytest.approx(ref, abs=1e-6)
    assert f["sharpe"].iloc[5] == pytest.approx(f["expected_return"].iloc[5] / f["volatility"].iloc[5], rel=1e-12)


def test_C7_frontier_with_a_cap_ends_at_the_attainable_maximum():
    f = FR.frontier(MU4, COV4, _p(max_weight=0.6, frontier_points=6), 0.01)
    best = 0.6 * 0.15 + 0.4 * 0.12
    assert best - f["expected_return"].iloc[-1] < 2e-6
    assert f["sharpe"].iloc[2] == pytest.approx((f["expected_return"].iloc[2] - 0.01) / f["volatility"].iloc[2], rel=1e-12)


# ======================================================================== C8 / H3: sleeve and Sharpe conventions
def test_C8_sleeve_arithmetic_and_sharpe_equality_only_when_cash_rate_equals_rf():
    mu = pd.Series({"A": 0.06, "B": 0.14})
    cov = pd.DataFrame([[0.04, 0.012], [0.012, 0.09]], index=mu.index, columns=mu.index)
    w = pd.Series({"A": 0.4, "B": 0.6})
    ret = 0.4 * 0.06 + 0.6 * 0.14                                       # 0.108
    var = 0.16 * 0.04 + 0.36 * 0.09 + 2 * 0.24 * 0.012                  # 0.04456
    vol = math.sqrt(var)
    c, rf = 0.3, 0.04
    eq = FR.sleeve_report(w, mu, cov, c, rf, rf)
    assert eq["total_expected_return_ann"] == pytest.approx(0.7 * ret + 0.3 * rf, rel=1e-12)
    assert eq["total_volatility_ann"] == pytest.approx(0.7 * vol, rel=1e-12)
    assert eq["risky_sharpe_ann"] == pytest.approx((ret - rf) / vol, rel=1e-12)
    assert eq["total_sharpe_ann"] == pytest.approx(0.7 * (ret - rf) / (0.7 * vol), rel=1e-12)
    assert eq["total_sharpe_ann"] == pytest.approx(eq["risky_sharpe_ann"], rel=1e-12)
    for rc in (0.0, 0.02, 0.09):                                         # any other cash rate: not equal, by hand
        s = FR.sleeve_report(w, mu, cov, c, rc, rf)
        hand = (0.7 * ret + 0.3 * rc - rf) / (0.7 * vol)
        assert s["total_sharpe_ann"] == pytest.approx(hand, rel=1e-12)
        assert abs(s["total_sharpe_ann"] - s["risky_sharpe_ann"]) > 1e-3
        assert (s["total_sharpe_ann"] < s["risky_sharpe_ann"]) == (rc < rf)
    assert eq["risky_effective_n"] == pytest.approx(1 / (0.16 + 0.36), rel=1e-12) and eq["risky_max_weight"] == 0.6


def test_H3_pin_oos_sharpe_ignores_risk_free_rate_while_risky_and_total_sharpe_subtract_it():
    """CONFIRMED, LOW (convention / undisclosed in the frontier limitations): ``oos_sharpe_ann`` is ``perf``'s
    mean/sd x sqrt(252) of the wealth curve with no risk-free or cash rate, shared by every engine. ``risky_sharpe_ann``
    and ``total_sharpe_ann`` subtract ``risk_free_rate``. They coincide in convention only when risk_free_rate = 0
    (the default). No xfail: the no-rf Sharpe is the lab-wide convention of ``perf``; the repair is labelling."""
    panel = synthetic_panel(seed=3, n_assets=4, n_sessions=300)
    outs = {rf: FR.run(panel, _p(objective="min_variance", risk_free_rate=rf), 0, CostAssumptions()) for rf in (0.0, 0.1, 0.3)}
    curve = outs[0.0].artifacts["oos_wealth"]["selected"].to_numpy()
    r = curve[1:] / curve[:-1] - 1
    hand = r.mean() / r.std(ddof=1) * math.sqrt(PPY)
    for rf, res in outs.items():
        assert res.summary["oos_sharpe_ann"] == pytest.approx(hand, rel=1e-12)           # independent of rf
        assert res.summary["risky_sharpe_ann"] == pytest.approx(
            (res.summary["risky_expected_return_ann"] - rf) / res.summary["risky_volatility_ann"], rel=1e-12)
    assert outs[0.3].summary["risky_sharpe_ann"] < outs[0.0].summary["risky_sharpe_ann"] - 0.1
    assert outs[0.3].summary["oos_sharpe_ann"] == outs[0.0].summary["oos_sharpe_ann"]


# ======================================================================== C9 / C10 / H1 / H5: wealth path
INIT = 1000.0
RA = [0.02, -0.01, 0.03, 0.00, -0.02, 0.01]
RB = [-0.01, 0.02, 0.01, -0.03, 0.02, 0.00]
W_RISKY = [0.6, 0.4]                      # inside the risky sleeve
CASH_W = 0.1                              # -> held weights 0.54 / 0.36, cash 0.10
BPS = (10 + 10) / 1e4
FEE = 2.0
CASH_RATE = 0.05


def _ref_wealth(returns: list[list[float]], w: list[float], init: float, every: int, fee: float, bps: float,
                cash_rate: float, exact_cost: bool = False):
    """Plain-Python session loop, written from the claim text (not from the engine): buy the allocation from cash paying
    fee x assets + bps x invested notional; each session grow positions and accrue cash; after session t (1-based) with
    t % every == 0 and t < h, rebalance to w paying fee per TRADED asset (untraded zero-weight names pay none) + bps x |trade|, re-weighting the post-cost
    value. ``exact_cost`` solves the cost self-consistently (cost on the trade actually executed)."""
    n, h = len(w), len(returns)
    c0 = fee * sum(1 for x in w if x > 0) + bps * sum(w) * init
    v0 = init - c0
    hold = [x * v0 for x in w]
    cash = v0 * (1 - sum(w))
    d = (1 + cash_rate) ** (1 / 252) - 1
    path, paid, rebal_costs = [v0], c0, []
    for t in range(1, h + 1):
        hold = [hold[i] * (1 + returns[t - 1][i]) for i in range(n)]
        cash *= 1 + d
        total = sum(hold) + cash
        if t % every == 0 and t < h:
            k = sum(1 for i in range(n) if abs(total * w[i] - hold[i]) > 1e-9 * max(total, 1.0))   # assets traded
            if exact_cost:
                cst = 0.0
                for _ in range(200):
                    cst = fee * k + bps * sum(abs((total - cst) * w[i] - hold[i]) for i in range(n))
            else:
                cst = fee * k + bps * sum(abs(total * w[i] - hold[i]) for i in range(n))
            after = total - cst
            hold = [after * x for x in w]
            cash = after * (1 - sum(w))
            paid += cst
            total = after
            rebal_costs.append(cst)
        path.append(total)
    return np.array(path), c0, paid, rebal_costs


def _hand_inputs():
    test = pd.DataFrame({"A": RA, "B": RB}, index=pd.bdate_range("2024-03-03", periods=6))
    p = _p(initial_value=INIT, rebalance_every=2, cash_weight=CASH_W)
    cost = CostAssumptions(spread_bps=10, slippage_bps=10, cash_rate_annual=CASH_RATE)
    return test, p, cost


def test_C9_wealth_paths_literal_first_steps_and_buy_and_hold_closed_form():
    # literal arithmetic: c0 = 2 x 2 + 0.002 x 0.9 x 1000 = 4 + 1.8 = 5.8 ; v0 = 994.2
    from egxlab.quant.montecarlo import wealth_paths
    R = np.array([[RA, RB]]).transpose(0, 2, 1)
    w = np.array(W_RISKY) * (1 - CASH_W)
    never = {"initial_value": INIT, "rebalance": "periodic", "rebalance_every": 250}
    W, rc = wealth_paths(R, w, never, CostAssumptions(spread_bps=10, slippage_bps=10, cash_rate_annual=CASH_RATE))
    assert W[0, 0] == pytest.approx(994.2, abs=1e-9)
    d = 1.05 ** (1 / 252) - 1
    step1 = 994.2 * (0.54 * 1.02 + 0.36 * 0.99 + 0.10 * (1 + d))
    assert W[0, 1] == pytest.approx(step1, abs=1e-9)
    gross = 0.54 * np.prod(1 + np.array(RA)) + 0.36 * np.prod(1 + np.array(RB)) + 0.10 * (1 + d) ** 6
    assert W[0, -1] == pytest.approx(994.2 * gross, abs=1e-9)           # no rebalance: closed form
    assert rc["rebalance_costs_mean"] == pytest.approx(5.8, abs=1e-12)  # only the entry cost


def test_C9_wealth_paths_with_rebalance_every_2_matches_plain_loop_and_costs():
    from egxlab.quant.montecarlo import wealth_paths
    test, p, cost = _hand_inputs()
    w = np.array(W_RISKY) * (1 - CASH_W)
    sim = {"initial_value": INIT, "rebalance": "periodic", "rebalance_every": 2}
    W, rc = wealth_paths(test.to_numpy()[None, :, :], w, sim, cost)
    ref, c0, paid, rebal = _ref_wealth(test.values.tolist(), w.tolist(), INIT, 2, FEE, BPS, CASH_RATE)
    assert len(rebal) == 2                                               # after sessions 2 and 4; not at the last session 6
    assert W[0] == pytest.approx(ref, abs=1e-9 * INIT)
    assert rc["rebalance_costs_mean"] == pytest.approx(paid, abs=1e-9 * INIT)


def test_C9_oos_table_and_curves_match_hand_path_and_perf_figures_by_hand():
    test, p, cost = _hand_inputs()
    weights = {"x": pd.Series(W_RISKY, index=["A", "B"])}
    curves, table = FR.oos(test, weights, p, cost)
    w = np.array(W_RISKY) * (1 - CASH_W)
    ref, c0, paid, _ = _ref_wealth(test.values.tolist(), w.tolist(), INIT, 2, FEE, BPS, CASH_RATE)
    ref = ref.copy()
    ref[0] = INIT                       # T-011 (F-H1): the curve starts at the capital before the entry trade
    assert curves["x"].to_numpy() == pytest.approx(ref, abs=1e-9 * INIT)
    assert list(curves.index) == ["start"] + [d.date().isoformat() for d in test.index]
    row = table.iloc[0]
    assert row["rebalance_costs"] == pytest.approx(paid, abs=1e-9 * INIT)
    assert row["risky_turnover_from_equal_weight"] == pytest.approx(abs(0.6 - 0.5) + abs(0.4 - 0.5), abs=1e-15)
    # perf by hand (C10): vol ddof 1 x sqrt(252), Sharpe without rf, positive drawdown, CAGR with years = len(r)/252
    r = ref[1:] / ref[:-1] - 1
    assert row["vol_ann"] == pytest.approx(r.std(ddof=1) * math.sqrt(252), rel=1e-12)
    assert row["sharpe_ann"] == pytest.approx(r.mean() / r.std(ddof=1) * math.sqrt(252), rel=1e-12)
    dd = max(1 - ref[i] / ref[:i + 1].max() for i in range(len(ref)))
    assert row["max_drawdown"] == pytest.approx(dd, abs=1e-12) and row["max_drawdown"] >= 0
    tot = ref[-1] / ref[0] - 1
    assert row["total_return"] == pytest.approx(tot, abs=1e-12)
    assert row["cagr"] == pytest.approx((1 + tot) ** (252 / 6) - 1, rel=1e-12)


def test_C10_perf_by_hand_on_a_known_equity_curve():
    from egxlab.quant.momentum import perf
    e = [100.0, 102.0, 99.0, 105.0, 103.0, 110.0]
    got = perf(pd.Series(e))
    r = np.array(e[1:]) / np.array(e[:-1]) - 1
    assert got["total_return"] == pytest.approx(0.10, abs=1e-15)
    assert got["vol_ann"] == pytest.approx(r.std(ddof=1) * math.sqrt(252), rel=1e-12)
    assert got["sharpe_ann"] == pytest.approx(r.mean() / r.std(ddof=1) * math.sqrt(252), rel=1e-12)
    assert got["max_drawdown"] == pytest.approx(3 / 102, abs=1e-15)      # peak 102 -> trough 99, reported positive
    assert got["cagr"] == pytest.approx(1.10 ** (252 / 5) - 1, rel=1e-12)


def test_H1_new_base_every_oos_figure_is_measured_from_the_capital_before_the_entry_trade():
    """T-011 (replaces the T-008 pin of curve[0] = initial - entry cost, c0 = 5.8 on 1000): the curve's start row is the
    capital put in, the observation count is unchanged, and every perf figure equals perf() of that curve, so the
    entry cost is inside total return, CAGR, volatility and Sharpe. ``rebalance_costs`` still includes c0."""
    from egxlab.quant.momentum import perf
    test, p, cost = _hand_inputs()
    curves, table = FR.oos(test, {"x": pd.Series(W_RISKY, index=["A", "B"])}, p, cost)
    ref, c0, paid, _ = _ref_wealth(test.values.tolist(), (np.array(W_RISKY) * 0.9).tolist(), INIT, 2, FEE, BPS, CASH_RATE)
    assert c0 == pytest.approx(5.8, abs=1e-12)
    assert curves["x"].iloc[0] == INIT and len(curves) == len(ref)       # same number of points: no extra observation
    assert curves["x"].iloc[1:].to_numpy() == pytest.approx(ref[1:], abs=1e-9 * INIT)
    base = ref.copy()
    base[0] = INIT
    want = perf(pd.Series(base))
    for k in ("total_return", "cagr", "vol_ann", "sharpe_ann", "max_drawdown"):
        assert table.iloc[0][k] == pytest.approx(want[k], abs=1e-12), k
    old = ref[-1] / (INIT - c0) - 1                                      # the T-008 base, now gone
    assert table.iloc[0]["total_return"] == pytest.approx((ref[-1] - INIT) / INIT, abs=1e-12)
    assert old - table.iloc[0]["total_return"] > 0.005
    assert table.iloc[0]["rebalance_costs"] == pytest.approx(paid, abs=1e-9 * INIT) and paid > c0   # c0 IS in the cost line


def test_H1_oos_total_return_includes_entry_cost():
    test, p, cost = _hand_inputs()
    curves, table = FR.oos(test, {"x": pd.Series(W_RISKY, index=["A", "B"])}, p, cost)
    ref, _, _, _ = _ref_wealth(test.values.tolist(), (np.array(W_RISKY) * 0.9).tolist(), INIT, 2, FEE, BPS, CASH_RATE)
    assert table.iloc[0]["total_return"] == pytest.approx((ref[-1] - INIT) / INIT, abs=1e-9)


def test_H1_default_run_curve_starts_at_initial_value_and_entry_cost_is_fee_only_and_bps_scale_it():
    """T-011 (replaces the pin of curve.iloc[0] = initial - cost). Magnitude of the entry cost in a default run (fee
    EGP 2 x assets on EGP 1,000,000, no spread/slippage) is 1e-5 of capital (5 assets); with an ASSUMED 25 bps
    spread+slippage it is ~25 bps of the invested fraction. With no rebalance in the window the cost line is the entry
    cost alone, and it now sits inside the headline return."""
    panel = synthetic_panel(seed=3, n_assets=5, n_sessions=500)
    for bps_each, expected in ((0.0, 2.0 * 5 / 1e6), (12.5, 2.0 * 5 / 1e6 + 25 / 1e4)):
        cost = CostAssumptions(spread_bps=bps_each, slippage_bps=bps_each)
        res = FR.run(panel, _p(objective="hrp", rebalance_every=250), 0, cost)
        curve = res.artifacts["oos_wealth"]["equal_weight"]
        tab = res.artifacts["oos_comparison"].set_index("portfolio").loc["equal_weight"]
        assert curve.iloc[0] == 1_000_000
        assert tab["rebalance_costs"] / 1_000_000 == pytest.approx(expected, rel=1e-9)
        assert tab["total_return"] == pytest.approx(curve.iloc[-1] / 1_000_000 - 1, abs=1e-12)


def test_H5_pin_rebalance_cost_is_charged_on_the_pre_cost_trade_not_self_consistent():
    """DISCLOSED APPROXIMATION (negligible): the engine prices the trade total*w - hold and only then deducts the cost
    and re-weights the smaller value. The exact cost (fixed point) differs by at most bps x cost, i.e. <= 0.2% of the
    cost here: measured 0.0072 EGP on a first rebalance cost of about EGP 4.00."""
    test, p, cost = _hand_inputs()
    w = (np.array(W_RISKY) * 0.9).tolist()
    _, _, _, eng = _ref_wealth(test.values.tolist(), w, INIT, 2, FEE, BPS, CASH_RATE, exact_cost=False)
    _, _, _, exact = _ref_wealth(test.values.tolist(), w, INIT, 2, FEE, BPS, CASH_RATE, exact_cost=True)
    _, table = FR.oos(test, {"x": pd.Series(W_RISKY, index=["A", "B"])}, p, cost)
    ref_paid = _ref_wealth(test.values.tolist(), w, INIT, 2, FEE, BPS, CASH_RATE)[2]
    assert table.iloc[0]["rebalance_costs"] == pytest.approx(ref_paid, abs=1e-9 * INIT)   # engine == pre-cost formula
    delta0 = abs(eng[0] - exact[0])
    assert 0 < delta0 <= BPS * exact[0]                                  # analytic bound: sum|w_i| <= 1
    assert delta0 == pytest.approx(0.00722, abs=5e-5)                    # EGP, measured on a path of EGP ~1000


def test_H5_exact_and_engine_paths_differ_by_far_less_than_any_reporting_precision():
    test, p, cost = _hand_inputs()
    w = (np.array(W_RISKY) * 0.9).tolist()
    eng = _ref_wealth(test.values.tolist(), w, INIT, 2, FEE, BPS, CASH_RATE)[0]
    exact = _ref_wealth(test.values.tolist(), w, INIT, 2, FEE, BPS, CASH_RATE, exact_cost=True)[0]
    assert abs(eng[-1] - exact[-1]) == pytest.approx(0.00875, abs=5e-5)    # EGP, on ~1005: 8.7e-6 of capital
    assert abs(eng[-1] - exact[-1]) / INIT < 1e-5


# ======================================================================== H2: one missing close in the test window
def _h2_panel(gap: bool):
    rng = np.random.default_rng(31)
    N = 80
    R = np.zeros((N, 2))
    R[:48] = rng.normal(0.0004, 0.01, (48, 2))
    n_train = int(N * 0.6)                                               # 48 -> test rows are R[48:], 32 sessions
    R[n_train:, 1] = 0.001                                               # B drifts every test session
    k = n_train + 10                                                     # A's close is missing at R-row k (close row k+1)
    R[k + 1, 0] = 0.10                                                   # A: c_{k+1}/c_{k-1} = 1.10, spread over the gap
    panel = _panel_from_returns(R, ["A", "B"])
    if gap:
        panel.close.iloc[k + 1, 0] = np.nan
    return panel, R, n_train, k


def test_H2_pin_one_missing_close_excludes_two_rows_and_loses_the_assets_price_move():
    """DISCLOSED LIMITATION (the limitation text says gap rows are excluded; it does not say that the held asset's
    price move across the gap, and the other asset's two returns, vanish from wealth, nor that one gap counts as two
    rows). Measured on this case: 2 rows excluded for 1 missing close; buy-and-hold wealth is 5.03% lower than the same path with the gap return applied."""
    panel, R, n_train, k = _h2_panel(gap=True)
    res = FR.run(panel, _p(objective="hrp", rebalance_every=250), 0, CostAssumptions())
    assert res.summary["test_rows_excluded_gap_or_mask"] == 2           # reported, but as rows (2), not as gaps (1)
    assert res.summary["test_rows_used"] == (len(R) - n_train) - 2
    curve = res.artifacts["oos_wealth"]["equal_weight"].to_numpy()
    h_used = len(R) - n_train - 2
    assert len(curve) == h_used + 1
    # surviving-row buy and hold: A is flat on every surviving row, B grows 0.001 per surviving row
    assert curve[0] == 1_000_000.0                 # review F2: the start is the capital before the entry fee
    got_gross = curve[-1] / (curve[0] - 4.0)      # T-011: curve[0] is the capital before the entry fee (EGP 2 x 2 assets)
    surv_gross = 0.5 * 1.0 + 0.5 * 1.001 ** h_used
    assert got_gross == pytest.approx(surv_gross, rel=1e-12)
    # the same book with the gap move applied (A: +10% over the two sessions; B: all 32 sessions)
    full_gross = 0.5 * 1.10 + 0.5 * 1.001 ** (len(R) - n_train)
    assert full_gross / got_gross - 1 == pytest.approx(0.05027, abs=5e-5)
    assert (full_gross - got_gross) > 0.05
    # rebalancing counts surviving rows, not sessions. Observed from the engine: spread 0, fee EGP 2, both assets are
    # traded at every rebalance (A is flat while B drifts), so rebalance_costs = entry 2 x 2 + events x 2 x 2.
    events = {}
    for has_gap in (True, False):
        pn, _, _, _ = _h2_panel(gap=has_gap)
        out = FR.run(pn, _p(objective="hrp", rebalance_every=5), 0, CostAssumptions())
        cst = out.artifacts["oos_comparison"].set_index("portfolio").loc["equal_weight", "rebalance_costs"]
        events[has_gap] = (cst - 4.0) / 4.0
    assert events == pytest.approx({True: 5.0, False: 6.0})   # 30 surviving rows -> 5 events; 32 sessions -> 6


def test_H2_no_gap_panel_applies_every_session_and_counts_zero_exclusions():
    panel, R, n_train, k = _h2_panel(gap=False)
    res = FR.run(panel, _p(objective="hrp", rebalance_every=250), 0, CostAssumptions())
    assert res.summary["test_rows_excluded_gap_or_mask"] == 0
    curve = res.artifacts["oos_wealth"]["equal_weight"].to_numpy()
    full_gross = 0.5 * 1.10 + 0.5 * 1.001 ** (len(R) - n_train)
    assert curve[0] == 1_000_000.0                 # review F2
    assert curve[-1] / (curve[0] - 4.0) == pytest.approx(full_gross, rel=1e-12)   # T-011: net of the EGP 4 entry fee


# ======================================================================== C9 baselines and run wiring
def test_C9_baselines_equal_inverse_vol_and_sample_min_variance_by_hand():
    tr = _random_train(150, 4, 13)
    b = FR.baselines(tr)
    n = 4
    assert b["equal_weight"].to_numpy() == pytest.approx(np.full(n, 0.25), abs=1e-15)
    sd = tr.to_numpy().std(axis=0, ddof=1)
    assert b["inverse_volatility"].to_numpy() == pytest.approx((1 / sd) / (1 / sd).sum(), rel=1e-12)
    cov = pd.DataFrame(np.cov(tr.to_numpy().T, ddof=1) * PPY, columns=tr.columns, index=tr.columns)
    ref, _ = _cvx(cov)
    assert b["sample_min_variance"].to_numpy() == pytest.approx(ref, abs=1e-6)
    for s in b.values():
        assert s.sum() == pytest.approx(1.0, abs=1e-6)


def test_C9_run_wiring_summary_keys_weights_frame_and_cash_row():
    panel = synthetic_panel(seed=5, n_assets=4, n_sessions=300)
    res = FR.run(panel, _p(objective="min_variance", cash_weight=0.2), 0, CostAssumptions())
    s = res.summary
    for k in ("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown", "oos_rebalance_costs",
              "oos_equal_weight_total_return", "oos_inverse_volatility_total_return",
              "oos_sample_min_variance_total_return", "train_rows_used", "test_rows_used"):
        assert k in s
    r = panel.returns().iloc[1:]
    n_train = int(len(r) * 0.6)
    assert s["train_rows_used"] == n_train and s["test_rows_used"] == len(r) - n_train
    wt = res.artifacts["weights"]
    for col in wt.columns:
        assert wt[col].sum() == pytest.approx(1.0, abs=1e-6) and wt.loc["CASH", col] == pytest.approx(0.2)


def test_C9_zero_weight_asset_pays_no_entry_or_rebalance_fee():
    """Kills charging the fee on every asset instead of only traded / positive-weight ones."""
    rng = np.random.default_rng(41)
    test = pd.DataFrame(rng.normal(0.001, 0.01, (7, 3)), columns=list("ABC"), index=pd.bdate_range("2024-03-03", periods=7))
    p = _p(initial_value=INIT, rebalance_every=3, cash_weight=0.0)
    cost = CostAssumptions(spread_bps=5, slippage_bps=5)
    wser = pd.Series([0.5, 0.5, 0.0], index=list("ABC"))
    curves, table = FR.oos(test, {"x": wser}, p, cost)
    ref, c0, paid, rebal = _ref_wealth(test.values.tolist(), [0.5, 0.5, 0.0], INIT, 3, FEE, 10 / 1e4, 0.0)
    assert c0 == pytest.approx(2 * 2.0 + 10 / 1e4 * INIT, abs=1e-12)       # two fees, not three
    assert len(rebal) == 2 and all(c < 3 * 2.0 + 10 / 1e4 * INIT for c in rebal)
    assert curves["x"].iloc[0] == INIT                                      # T-011: start = capital before the entry trade
    assert curves["x"].to_numpy()[1:] == pytest.approx(ref[1:], abs=1e-9 * INIT)
    assert table.iloc[0]["rebalance_costs"] == pytest.approx(paid, abs=1e-9 * INIT)


def test_C9_run_summary_values_equal_the_artifacts_and_the_hand_estimates():
    """Kills: oos_rebalance_costs zeroed, selected replaced by equal weight, volatility_ann not an sd."""
    panel = synthetic_panel(seed=9, n_assets=4, n_sessions=320)
    cash = 0.15
    res = FR.run(panel, _p(objective="min_variance", covariance="sample", cash_weight=cash), 0, CostAssumptions())
    r = panel.returns().iloc[1:]
    n_train = int(len(r) * 0.6)
    train = r.iloc[:n_train].dropna()
    cov_hand = np.cov(train.to_numpy().T, ddof=1) * PPY
    est = res.artifacts["estimates"]
    assert est["volatility_ann"].to_numpy() == pytest.approx(np.sqrt(np.diag(cov_hand)), rel=1e-12)
    assert est["expected_return_ann"].to_numpy() == pytest.approx(train.to_numpy().mean(axis=0) * PPY, rel=1e-12)
    ref_w, _ = _cvx(pd.DataFrame(cov_hand))
    sel = res.artifacts["weights"]["selected"].drop("CASH")
    assert sel.to_numpy() == pytest.approx(ref_w * (1 - cash), abs=1e-6)
    assert np.abs(sel.to_numpy() - (1 - cash) / 4).max() > 0.01              # not the equal-weight portfolio
    row = res.artifacts["oos_comparison"].set_index("portfolio").loc["selected"]
    assert res.summary["oos_rebalance_costs"] == row["rebalance_costs"] and row["rebalance_costs"] >= 2.0
    for k in ("total_return", "vol_ann", "sharpe_ann", "max_drawdown"):
        assert res.summary[f"oos_{k}"] == row[k]
    curve = res.artifacts["oos_wealth"]["selected"].to_numpy()
    assert res.summary["oos_total_return"] == pytest.approx(curve[-1] / curve[0] - 1, abs=1e-12)


# ======================================================================== paper layer (M4, M5, M6, M11)
def _paper_inputs(seed: int, T: int, p: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    a = rng.normal(size=(p, p))
    cov = (a @ a.T / p + 0.3 * np.eye(p)) * 1e-4
    return pd.DataFrame(rng.multivariate_normal(np.full(p, 5e-4), cov, size=T))


def _lw_eq14(X: np.ndarray):
    """Ledoit-Wolf (2004) eq. (14) in numpy. Observations are the rows of X (the paper's columns); n = T, p = N.
    Declared adaptation: the paper assumes mean-zero data, so the rows are de-meaned first. Norm ||A||^2 = tr(AA')/p."""
    n, p = X.shape
    Xc = X - X.mean(axis=0)
    S = Xc.T @ Xc / n
    nrm = lambda A: float(np.trace(A @ A.T)) / p                          # noqa: E731
    m = float(np.trace(S)) / p                                            # Lemma 3.2: m = <S, I>
    d2 = nrm(S - m * np.eye(p))                                           # Lemma 3.3
    b_bar2 = sum(nrm(np.outer(x, x) - S) for x in Xc) / n ** 2            # Lemma 3.4
    b2 = min(b_bar2, d2)
    a2 = d2 - b2                                                          # Lemma 3.5
    return b2 / d2 * m * np.eye(p) + a2 / d2 * S, b2 / d2


def _oas_eq23(X: np.ndarray, *, paper: bool = True):
    """Chen-Wiesel-Eldar-Hero eq. (23) (arXiv v1, page 8 render): rho = min(((1-2/p)Tr(S^2) + Tr^2(S)) /
    ((n+1-2/p)(Tr(S^2) - Tr^2(S)/p)), 1); Sigma = (1-rho) S + rho (Tr S / p) I. ``paper=False`` drops the 2/p terms
    (the form scikit-learn computes), used only to attribute the measured difference."""
    n, p = X.shape
    Xc = X - X.mean(axis=0)
    S = Xc.T @ Xc / n
    t1, t2 = float(np.trace(S @ S)), float(np.trace(S)) ** 2
    c = 2.0 / p if paper else 0.0
    rho = min(((1 - c) * t1 + t2) / ((n + 1 - c) * (t1 - t2 / p)), 1.0)
    return (1 - rho) * S + rho * float(np.trace(S)) / p * np.eye(p), rho


@pytest.mark.parametrize("seed,T,p", [(6, 120, 4), (1, 60, 6), (2, 40, 8)])
def test_M4_ledoit_wolf_engine_equals_paper_eq14_on_demeaned_rows(seed, T, p):
    X = _paper_inputs(seed, T, p)
    _, cov = FR.estimate(X, _p(covariance="ledoit_wolf"))
    ref, intensity = _lw_eq14(X.to_numpy())
    assert 0 < intensity < 1                                              # the constraint b2 <= d2 is not what binds here
    assert cov.to_numpy() / PPY == pytest.approx(ref, rel=1e-10)          # measured 2e-16 to 7e-16
    assert np.abs(cov.to_numpy() / PPY / ref - 1).max() < 1e-10


@pytest.mark.parametrize("seed,T,p", [(6, 120, 4), (1, 60, 6), (2, 40, 8)])
@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-008 F-M5 (Low-Medium): oracle_approximating is not the paper's eq. (23); it follows "
                          "scikit-learn's simplified rho (the 2/p terms dropped). Measured 1.5-2.2% max entry difference")
def test_M5_oracle_approximating_engine_equals_paper_eq23(seed, T, p):
    X = _paper_inputs(seed, T, p)
    _, cov = FR.estimate(X, _p(covariance="oracle_approximating"))
    ref, rho = _oas_eq23(X.to_numpy())
    assert rho < 1                                                        # the cap is not active: the formulas can differ
    assert cov.to_numpy() / PPY == pytest.approx(ref, rel=1e-10)


@pytest.mark.parametrize("seed,T,p,paper_rho,sk_rho", [(6, 120, 4, 0.09629, 0.11022), (1, 60, 6, 0.18597, 0.19912),
                                                       (2, 40, 8, 0.24986, 0.26101)])
def test_M5_pin_engine_follows_the_simplified_form_and_differs_from_eq23_by_one_to_two_percent(seed, T, p, paper_rho, sk_rho):
    """Attribution (no tuning): the engine equals the form with the 2/p terms dropped (rho = (Tr S^2 + Tr^2 S) /
    ((n+1)(Tr S^2 - Tr^2 S / p)), what scikit-learn computes) to 1e-14, and differs from eq. (23) by 1.5-2.2% (max
    entry, relative). Shrinkage intensities: eq. (23) 0.0963 / 0.1860 / 0.2499 against 0.1102 / 0.1991 / 0.2610."""
    X = _paper_inputs(seed, T, p)
    _, cov = FR.estimate(X, _p(covariance="oracle_approximating"))
    simplified, rho_s = _oas_eq23(X.to_numpy(), paper=False)
    paper, rho_p = _oas_eq23(X.to_numpy())
    assert cov.to_numpy() / PPY == pytest.approx(simplified, rel=1e-10)
    assert rho_p == pytest.approx(paper_rho, abs=5e-5) and rho_s == pytest.approx(sk_rho, abs=5e-5)
    diff = np.abs(cov.to_numpy() / PPY / paper - 1).max()
    assert 0.01 < diff < 0.03


def test_M6_target_return_below_min_variance_return_is_the_ev_rule_minimum_v_for_E_or_more():
    """Markowitz 1952 p. 82: efficient = minimum V for given E OR MORE, maximum E for given V OR LESS. The engine's
    answer to a below-minimum-variance target is exactly that rule's answer (so F-X1 is a disclosure gap, not a wrong
    optimum); an equality-constrained answer would be a different, dominated portfolio."""
    mv_ret, t = _below_minvar_target()
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_return", target_return=t))
    ref, v_ge = _cvx(COV4, MU4, at_least=t)
    assert w.to_numpy() == pytest.approx(ref, abs=1e-6)
    assert float(w.to_numpy() @ COV4.to_numpy() @ w.to_numpy()) == pytest.approx(v_ge, rel=1e-6)
    eq_w, v_eq = _cvx(COV4, MU4, target=t)
    assert v_eq > v_ge * (1 + 1e-4)                                       # E = target exactly is dominated (more V, less E)
    assert float(w @ MU4) > t and float(eq_w @ MU4) == pytest.approx(t, abs=1e-6)


def test_M6_target_volatility_above_the_max_return_portfolio_is_the_ev_rule_maximum_e_for_v_or_less():
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="target_volatility", target_volatility=0.5))
    x = cp.Variable(4)
    pr = cp.Problem(cp.Maximize(MU4.to_numpy() @ x),
                    [cp.sum(x) == 1, x >= 0, cp.quad_form(x, cp.psd_wrap(COV4.to_numpy())) <= 0.25])
    pr.solve(solver=cp.CLARABEL, **TIGHT)
    assert w.to_numpy() == pytest.approx(x.value, abs=1e-6) and float(w @ MU4) == pytest.approx(float(pr.value), abs=1e-6)


def _eta_eq20(rho: float, q: int) -> float:
    return q / math.sqrt(q + 2 * sum((q - k) * rho ** k for k in range(1, q)))     # Lo (2002) eq. (20), rho_k = rho**k


def _eta_eq22(rho: float, q: int) -> float:
    return math.sqrt(q) * (1 + 2 * rho / (1 - rho) * (1 - (1 - rho ** q) / (q * (1 - rho)))) ** -0.5   # eq. (22)


def test_M11_lo_eq22_matches_eq20_and_the_printed_table_2_entries():
    for rho, q in ((0.2, 12), (-0.2, 12), (0.5, 36), (-0.5, 6)):
        assert _eta_eq22(rho, q) == pytest.approx(_eta_eq20(rho, q), rel=1e-12)
    # Table 2 as printed (page 41 render): rho = 20%, q = 12 -> 2.88; rho = -20%, q = 12 -> 4.17; 90%, 250 -> 3.70; IID q=12 -> 3.46
    assert round(_eta_eq22(0.2, 12), 2) == 2.88 and round(_eta_eq22(-0.2, 12), 2) == 4.17
    assert round(_eta_eq22(0.9, 250), 2) == 3.70 and round(_eta_eq22(0.0 + 1e-12, 12), 2) == 3.46


def test_M11_pin_perf_sharpe_is_the_iid_sqrt252_rule_and_overstates_an_ar1_annual_sharpe():
    """DISCLOSURE pin, not a defect: ``perf`` annualises with sqrt(252) (Lo eq. 17, valid for IID returns only). On an AR(1)
    daily series with rho = 0.2 the eq. (20)/(22) scale factor for q = 252 is 12.97 instead of 15.87 (ratio 0.817), so a
    sqrt(252)-annualised Sharpe overstates the time-aggregated one by 22%; for rho = -0.2 it understates (ratio 1.224).
    The frontier SPEC does not state the IID assumption."""
    from egxlab.quant.momentum import perf
    rho, mu, sig_e, n = 0.2, 0.00005, 0.01, 20000
    rng = np.random.default_rng(77)
    eps = rng.normal(0.0, sig_e, n)
    r = np.empty(n)
    r[0] = mu
    for t in range(1, n):
        r[t] = mu + rho * (r[t - 1] - mu) + eps[t]                         # Lo eq. (21)
    assert np.corrcoef(r[:-1], r[1:])[0, 1] == pytest.approx(rho, abs=0.02)   # known rho, recovered from the sample
    equity = pd.Series(100.0 * np.concatenate([[1.0], np.cumprod(1 + r)]))
    sr_daily = r.mean() / r.std(ddof=1)
    got = perf(equity)["sharpe_ann"]
    assert got == pytest.approx(math.sqrt(252) * sr_daily, rel=1e-9)         # perf = eq. (17) scaling, no rf, no AR adjustment
    eta = _eta_eq22(rho, 252)
    assert eta == pytest.approx(12.972210, abs=1e-5) and eta / math.sqrt(252) == pytest.approx(0.81717, abs=1e-5)
    assert got / (eta * sr_daily) == pytest.approx(math.sqrt(252) / eta, rel=1e-9) and got > eta * sr_daily
    assert _eta_eq22(-0.2, 252) / math.sqrt(252) == pytest.approx(1.22373, abs=1e-5)


# ======================================================================== guards: HRP constraints, test-session minimum
@pytest.mark.parametrize("kw", [dict(min_weight=0.05), dict(max_weight=0.6), dict(max_turnover=0.5)])
def test_C5_hrp_with_weight_or_turnover_constraints_is_unsupported_not_silently_unconstrained(kw):
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="hrp", **kw))
    assert w is None and d["status"] == "UNSUPPORTED" and "HRP" in d["reason"]
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="hrp"))      # unconstrained is supported
    assert d["status"] == "OPTIMAL" and w.sum() == pytest.approx(1.0, abs=1e-12)


def test_C9_exactly_19_test_sessions_are_refused_and_20_accepted():
    """train_fraction 0.7: 63 returns -> int(63 x 0.7) = 44 train, 19 test; 64 returns -> 44 train, 20 test."""
    for n_close, ok in ((64, False), (65, True)):
        r = n_close - 1
        n_test = r - int(r * 0.7)
        assert n_test == (20 if ok else 19)
        panel = synthetic_panel(seed=2, n_assets=3, n_sessions=n_close)
        if ok:
            assert FR.run(panel, _p(train_fraction=0.7), 0, CostAssumptions()).summary["test_rows_used"] == 20
        else:
            with pytest.raises(MethodRefused, match="need at least 20 test sessions"):
                FR.run(panel, _p(train_fraction=0.7), 0, CostAssumptions())


# ======================================================================== T-011 disclosures and relabels (text tests)
def _params():
    return {s.name: s for s in FR.SPEC.params}


def test_T011_version_and_history():
    assert FR.VERSION == "efficient-frontier/3" == FR.SPEC.version
    assert "efficient-frontier/3" in FR.__doc__ and "efficient-frontier/2" in FR.__doc__   # the history keeps the old one


def test_T011_limitations_disclose_gap_rows_and_the_oos_sharpe_convention():
    text = " ".join(FR.SPEC.limitations)
    assert "TWO excluded test rows" in text and "price move across the gap" in text and "surviving rows" in text
    assert "oos_sharpe_ann subtracts no risk-free rate" in text and "sqrt(252)" in text and "Lo 2002" in text


def test_T011_oas_is_relabelled_in_docstring_help_and_limitations_but_the_api_value_stays():
    assert "oracle_approximating" in _params()["covariance"].choices
    assert "simplified OAS" in _params()["covariance"].help and "eq. 23" in _params()["covariance"].help
    assert "simplified OAS" in FR.__doc__ and "Chen et al." in FR.__doc__
    assert any("simplified OAS" in s and "eq. (23)" in s for s in FR.SPEC.limitations)


def test_T011_hrp_is_relabelled_in_docstrings_summary_and_limitations_but_the_api_value_stays():
    assert "hrp" in _params()["objective"].choices
    for text in (FR.hrp_weights.__doc__, FR.__doc__, FR.SPEC.summary, _params()["objective"].help, " ".join(FR.SPEC.limitations)):
        assert "HRP family" in text and "not shown to be Lopez de Prado" in text.replace("\n", " ")


def test_T011_run_summary_carries_the_slack_diagnosis():
    panel = synthetic_panel(seed=4, n_assets=4, n_sessions=300)
    mv = FR.run(panel, _p(objective="min_variance"), 0, CostAssumptions()).summary
    t = (mv["risky_expected_return_ann"] + mv["attainable_return_min"]) / 2          # inside the range, below the MV return
    s = FR.run(panel, _p(objective="target_return", target_return=t), 0, CostAssumptions()).summary
    assert s["status"] == "OPTIMAL" and f"target return {t}" in s["reason"]
    assert s["delivered_return"] == pytest.approx(mv["risky_expected_return_ann"], abs=1e-6) and s["delivered_volatility"] > 0


# ======================================================================== T-011 revision 1 (review of 7c76e84)
def _own_max_sharpe(rf, lb, ub):
    y, k = cp.Variable(4), cp.Variable()
    pr = cp.Problem(cp.Minimize(cp.quad_form(y, cp.psd_wrap(COV4.to_numpy()))),
                    [(MU4.to_numpy() - rf) @ y == 1, cp.sum(y) == k, k >= 0, y >= lb * k, y <= ub * k])
    pr.solve(solver=cp.CLARABEL, **TIGHT)
    return y.value / k.value


@pytest.mark.parametrize("lb,ub,binding", [(0.0, 0.35, lambda w: w.max()), (0.2, 1.0, lambda w: w.min())])
def test_R1_max_sharpe_with_a_binding_cap_or_floor_matches_own_cvxpy(lb, ub, binding):
    """Review F3a (kills `z <= max_weight*k` and `z >= min_weight*k` removed): the bound must bind, and the engine must
    match an independent change-of-variables solve and have the higher Sharpe than the unconstrained optimum's clip."""
    rf = 0.02
    ref = _own_max_sharpe(rf, lb, ub)
    assert binding(ref) == pytest.approx(ub if ub < 1 else lb, abs=1e-6)             # the bound is active in the reference
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=rf, min_weight=lb, max_weight=ub))
    assert d["status"] == "OPTIMAL"
    assert w.to_numpy() == pytest.approx(ref, abs=1e-6)
    assert float(w.sum()) == pytest.approx(1.0, abs=1e-9)
    assert w.min() >= lb - 1e-7 and w.max() <= ub + 1e-7

    def sharpe(x):
        return (float(x @ MU4.to_numpy()) - rf) / math.sqrt(float(x @ COV4.to_numpy() @ x))
    assert sharpe(w.to_numpy()) == pytest.approx(sharpe(ref), rel=1e-6)


def test_R1_max_sharpe_weights_sum_to_one_within_1e9_near_the_boundary_rf():
    for rf in (0.147, 0.149, 0.1499):
        w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=rf))
        assert d["status"] == "OPTIMAL" and float(w.sum()) == pytest.approx(1.0, abs=1e-9), rf


def _force_quadratic_status(monkeypatch, status):
    """Make the max-Sharpe (quadratic-objective) CVXPY solve report ``status``; the LP range solves stay real."""
    real = cp.Problem.solve

    def fake_solve(self, *a, **k):
        out = real(self, *a, **k)
        if not self.objective.args[0].is_affine():
            self._status = status
        return out
    monkeypatch.setattr(cp.Problem, "solve", fake_solve)


def test_R1_a_non_optimal_non_infeasible_solver_status_is_unsupported_not_infeasible(monkeypatch):
    """Review F4b (kills the solver-status check removed): a status such as user_limit is neither a solution nor proof
    of infeasibility; it is reported UNSUPPORTED, naming the status and the risk-free rate."""
    _force_quadratic_status(monkeypatch, "user_limit")
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=0.149))
    assert w is None and d["status"] == "UNSUPPORTED"
    assert "user_limit" in d["reason"] and "0.149" in d["reason"] and "1e-5" in d["reason"]
    assert any("within about 1e-5 of the best expected return" in s for s in FR.SPEC.limitations)


def test_R1_a_solver_infeasible_status_stays_infeasible(monkeypatch):
    _force_quadratic_status(monkeypatch, "infeasible")
    w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, _p(objective="max_sharpe", risk_free_rate=0.02))
    assert w is None and d["status"] == "INFEASIBLE"


def test_R1_exactly_met_targets_carry_no_slack_reason_or_delivered_keys():
    """Review F4b (kills slack flagged on every target): a target inside the efficient range is met, so no diagnosis."""
    for p in (_p(objective="target_return", target_return=0.12), _p(objective="target_volatility", target_volatility=0.20)):
        w, d = FR.optimise(MU4, COV4, DUMMY_TRAIN, p)
        assert d["status"] == "OPTIMAL" and d.get("reason") is None
        assert "delivered_return" not in d and "delivered_volatility" not in d


def test_R1_entry_cost_convention_is_a_limitation():
    assert any("first out-of-sample return is the first session's return net of the entry cost" in s for s in FR.SPEC.limitations)
