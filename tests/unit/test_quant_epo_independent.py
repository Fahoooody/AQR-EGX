"""T-004: independent verification of the EPO engine (``egxlab.quant.epo``).

Sources and reference
---------------------
* Pedersen, Babu & Levine (2021), "Enhanced Portfolio Optimization", Financial Analysts Journal 77(2),
  DOI 10.1080/0015198X.2020.1854543. The paper PDF was not machine-readable to the tools; the formulas below are
  taken from the CRAN ``epo`` R implementation and agree with the CFA abstract (see
  ``outputs/tasks/T-004/research/EPO_SOURCES.md`` and ``PREREGISTRATION.md`` s.2-s.4, written BEFORE these tests).
  Reference (one shrinkage parameter w, ``V = diag(Sigma)``):
      Sigma_w = (1 - w) Sigma + w V                     (= D[(1-w) R + w I]D)
      simple:   x = Sigma_w^-1 s / lambda, lambda > 0, optionally normalised by sum(x)
      anchored: x = Sigma_w^-1 [(1-w) gamma s + w V a],  gamma = sqrt(a' Sigma_w a) / sqrt(s' Sigma_w^-1 s) > 0
  so w = 0 gives the mean-variance direction and w = 1 gives exactly the anchor a.
* Economic invariant (independent of any source): a budget-constrained mean-variance investor with risk aversion
  g > 0 solves  max mu'w - (g/2) w'Sigma w  s.t. 1'w = 1,  i.e.
      w = w_gmv + (1/g) (Sigma^-1 mu - (1' Sigma^-1 mu) w_gmv).
  The normalised tangency Sigma^-1 mu / (1' Sigma^-1 mu) is this solution with g = 1' Sigma^-1 mu and is a
  positive-risk-aversion solution ONLY when 1' Sigma^-1 mu > 0.

Conventions
-----------
* Every expected answer is hand algebra (derivations in the docstrings) or the numpy reference implementations in this
  file (``ref_*``). No expected value is read from egxlab output. Where a test pins what the engine currently does
  (``*_engine_pins_*``), the pin is the engine's observed value and says so; it exists so a defect is reproduced
  positively and so a repair shows up as a deliberate change.
* The engine's ``omega`` is the reference's ``w``; its ``phi`` has no reference counterpart (it cancels under budget
  normalisation, tested in H5).
* Weights are invariant to ``mu -> k mu``, ``Sigma -> c Sigma`` (k, c > 0): the annualisation factor cannot move them.
* Tolerances: closed forms on matrices with condition number < 1e3 lose at most ~1e-13, so 1e-12 absolute; the
  PyPortfolioOpt 1.6.0 comparison (R1) goes through cvxpy's interior-point solver, so 1e-5 on weights. Stochastic checks
  use ``numpy.random.default_rng(20261028 + i)``; they are counts, reported in the assertion message, not p-values.
* Defects the pre-registration predicted (S1, S2, S3, A1, A2) were written as the CORRECT behaviour with
  ``xfail(strict=True)`` plus a companion plain test pinning the engine's output. ``_cap_and_redistribute`` is a
  non-public helper imported on purpose for C1/C2.

T-005 changes (D-e; the original failures are preserved in the T-004 stamps)
----------------------------------------------------------------------------
The file has three sections: "Published-method conformance" (A1/A2: strict xfails with UNCHANGED assertions, reason text
relabelled under T-005 D-2), "AQR-construction verification" (the S/F tests of the engine's own construction) and
"Engine invariants" (hand algebra, references, projections, causality, records). The F-1/F-2/F-6/F-7 strict xfails became
plain tests with their assertions unchanged; their ``*_engine_pins_*`` companions, which pinned the old wrong outputs,
now assert the refusal on the same inputs (each docstring says what it pinned before); the S4 count pin says all
negative-sum cases are now DEGENERATE.
"""
from __future__ import annotations

import math
import sys

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import epo as EP
from egxlab.quant import study as S
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import MethodRefused, run_experiment, validate_params

SIG = np.array([[0.04, 0.006], [0.006, 0.09]])
MU2 = np.array([0.08, 0.10])


def _p(**kw):
    return validate_params(EP.SPEC, kw)


# ------------------------------------------------------------------------------ reference implementations (numpy)
def ref_sigma_w(sigma: np.ndarray, w: float) -> np.ndarray:
    """CRAN epo: Sigma_w = (1-w) Sigma + w diag(Sigma)."""
    return (1.0 - w) * sigma + w * np.diag(np.diag(sigma))


def ref_simple(mu: np.ndarray, sigma: np.ndarray, w: float) -> np.ndarray:
    x = np.linalg.solve(ref_sigma_w(sigma, w), mu)
    return x / x.sum()


def ref_anchored(s: np.ndarray, sigma: np.ndarray, a: np.ndarray, w: float) -> np.ndarray:
    """CRAN epo anchored direction x (NOT normalised): Sigma_w^-1 [(1-w) gamma s + w V a]."""
    sw = ref_sigma_w(sigma, w)
    gamma = math.sqrt(a @ sw @ a) / math.sqrt(s @ np.linalg.solve(sw, s))
    v = np.diag(np.diag(sigma))
    return np.linalg.solve(sw, (1.0 - w) * gamma * s + w * (v @ a))


def rand_spd(rng: np.random.Generator, n: int) -> np.ndarray:
    a = rng.normal(size=(n, n))
    return a @ a.T / n + 0.05 * np.eye(n)


def _obs(label: str, value: object) -> None:
    """Printed (visible with -s and in the verify.ps1 raw log) so the verifier log can quote observed engine values."""
    print(f"OBS {label}: {value}")


def _risky(res: object) -> pd.Series:
    return res.artifacts["weights"]["epo"].drop("CASH")


# ################################################################################################ Engine invariants
# =========================================================================================================== H1-H6
def test_H1_hand_algebra_omega0():
    """Sigma^-1 mu is proportional to [0.09*0.08 - 0.006*0.10, -0.006*0.08 + 0.04*0.10] = [0.0066, 0.00352], sum 0.01012,
    so w = [15/23, 8/23]."""
    w, d = EP.epo_weights(MU2, SIG, phi=0.0, omega=0.0)
    assert d["status"] == "OPTIMAL"
    assert np.abs(w - np.array([15 / 23, 8 / 23])).max() <= 1e-12
    assert np.abs(w - ref_simple(MU2, SIG, 0.0)).max() <= 1e-12


def test_H2_hand_algebra_omega1():
    """omega = 1: V^-1 mu = [0.08/0.04, 0.10/0.09] = [2, 10/9] -> proportional to [18, 10] -> [9/14, 5/14]."""
    w, d = EP.epo_weights(MU2, SIG, phi=0.0, omega=1.0)
    assert d["status"] == "OPTIMAL"
    assert np.abs(w - np.array([9 / 14, 5 / 14])).max() <= 1e-12


def test_H3_hand_algebra_omega_half():
    """omega = 0.5: off-diagonal 0.003, numerators [0.09*0.08 - 0.003*0.10, -0.003*0.08 + 0.04*0.10] = [0.0069, 0.00376]
    (the determinant cancels), sum 0.01066."""
    w, d = EP.epo_weights(MU2, SIG, phi=0.0, omega=0.5)
    assert d["status"] == "OPTIMAL"
    assert np.abs(w - np.array([0.0069, 0.00376]) / 0.01066).max() <= 1e-12


def test_H4_shrinkage_identity_matches_correlation_form():
    """(1-o) S + o diag(S) == D[(1-o) R + o I]D with D = diag(sqrt(diag S)), R the correlation matrix."""
    rng = np.random.default_rng(20261028)
    for _ in range(25):
        s = rand_spd(rng, 5) * rng.uniform(0.5, 4.0, 5)[:, None] * rng.uniform(0.5, 4.0, 5)[None, :]
        s = 0.5 * (s + s.T) + 5 * np.eye(5)
        d = np.sqrt(np.diag(s))
        r = s / np.outer(d, d)
        for o in (0.0, 0.2, 0.5, 0.9, 1.0):
            _, cov_s = EP.shrink(np.zeros(5), s, 0.0, o)
            other = np.diag(d) @ ((1 - o) * r + o * np.eye(5)) @ np.diag(d)
            assert np.abs(cov_s - other).max() <= 1e-14 * np.abs(s).max()


def test_H5_phi_cancels_and_phi1_is_degenerate():
    base, _ = EP.epo_weights(MU2, SIG, phi=0.0, omega=0.4)
    for phi in (0.3, 0.9):
        w, _ = EP.epo_weights(MU2, SIG, phi=phi, omega=0.4)
        assert np.abs(w - base).max() <= 1e-12
    w1, d1 = EP.epo_weights(MU2, SIG, phi=1.0, omega=0.4)
    assert w1 is None and d1["status"] == "DEGENERATE"


def test_H6_scale_invariance():
    ref = ref_simple(MU2, SIG, 0.5)
    for k, c in ((252.0, 252.0), (252.0, 7.3), (1e-3, 40.0)):
        w, d = EP.epo_weights(MU2 * k, SIG * c, phi=0.0, omega=0.5)
        assert d["status"] == "OPTIMAL" and np.abs(w - ref).max() <= 1e-12


# ############################################################################ AQR-construction verification
# =========================================================================================================== S1-S4
S1_MU = np.array([-0.10, -0.20])
S2_MU = np.array([0.05, -0.10])
EYE04 = 0.04 * np.eye(2)


def test_S1_negative_means_must_not_favour_the_lower_mean_asset():
    """Sigma = 0.04 I, mu = [-0.10, -0.20]. With g > 0, w = w_gmv + (1/g)(Sigma^-1 mu - s w_gmv) with w_gmv = [.5,.5]
    and Sigma^-1 mu = [-2.5, -5]: the higher-mean asset (index 0) gets >= 0.5 for every g > 0. The engine must either
    refuse or give w[0] >= 0.5."""
    for long_only in (False, True):
        w, d = EP.epo_weights(S1_MU, EYE04, phi=0.0, omega=0.0, long_only=long_only)
        assert d["status"] != "OPTIMAL" or w[0] >= 0.5 - 1e-12, (long_only, w, d["status"])


def test_S1_engine_now_refuses_where_it_pinned_one_third_two_thirds():
    """Same inputs as before. T-004 pinned: tilt = [-2.5, -5], sum -7.5, w = [1/3, 2/3], status OPTIMAL, both long_only.
    T-005: the tilt sum is still -7.5 and the engine returns no weights, DEGENERATE (non-positive normalisation)."""
    for long_only in (False, True):
        w, d = EP.epo_weights(S1_MU, EYE04, phi=0.0, omega=0.0, long_only=long_only)
        _obs(f"S1 long_only={long_only}", (w, d["status"]))
        assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "non_positive_normalisation"
        assert d["tilt_sum"] == pytest.approx(-7.5, abs=1e-12)


def test_S2_mixed_means_negative_budget_must_favour_the_higher_mean_asset():
    """Sigma = 0.04 I, mu = [0.05, -0.10]: Sigma^-1 mu = [1.25, -2.5], sum -1.25 < 0. For any g > 0 asset 0 (higher
    mean) must get > 0.5 (w_gmv = [.5,.5], tilt direction [1.25, -2.5] - (-1.25)[.5,.5] = [1.875, -1.875]/g)."""
    for long_only in (False, True):
        w, d = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, long_only=long_only)
        assert d["status"] != "OPTIMAL" or w[0] > 0.5, (long_only, w)


def test_S2_engine_now_refuses_where_it_pinned_minus1_plus2_and_zero_one():
    """Same inputs as before. T-004 pinned: w = Sigma^-1 mu / sum = [1.25, -2.5]/(-1.25) = [-1, 2]; long_only clip ->
    [0, 2] -> [0, 1]; status OPTIMAL. T-005: sum = -1.25 < 0, so no weights and DEGENERATE in both cases."""
    w, d = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, long_only=False)
    _obs("S2 long_only=False", (w, d["status"]))
    assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "non_positive_normalisation"
    w2, d2 = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, long_only=True)
    _obs("S2 long_only=True", (w2, d2["status"]))
    assert w2 is None and d2["status"] == "DEGENERATE" and d2["refusal_rule"] == "non_positive_normalisation"


def _negative_budget_panel(seed: int = 41) -> ResearchPanel:
    """Two assets whose training sample means are exactly +0.00020/day and -0.00090/day, vol ~1%/day, so the training
    window has 1' Sigma^-1 mu < 0 (checked in the test with plain numpy)."""
    base = synthetic_panel(seed=1, n_assets=2, n_sessions=500)
    rng = np.random.default_rng(seed)
    z = rng.normal(0.0, 0.01, (499, 2))
    r = np.array([0.0002, -0.0009]) + (z - z.mean(axis=0))
    # the first 299 rows are the training rows; make THEIR mean exact
    z_tr = z[:299] - z[:299].mean(axis=0)
    r[:299] = np.array([0.0002, -0.0009]) + z_tr
    prices = np.vstack([np.full(2, 100.0), 100.0 * np.cumprod(1.0 + r, axis=0)])
    close = pd.DataFrame(prices, index=base.close.index, columns=base.close.columns)
    return ResearchPanel("SYNTHETIC", close, base.withheld, base.volume)


def _train_stats(panel: ResearchPanel, frac: float = 0.6) -> tuple[np.ndarray, np.ndarray]:
    r = panel.returns().iloc[1:]
    train = r.iloc[:int(len(r) * frac)].dropna()
    return train.mean().to_numpy() * 252.0, np.cov(train.to_numpy(), rowvar=False, ddof=1) * 252.0


def test_S2_default_run_now_refuses_where_it_pinned_all_weight_on_the_negative_mean_asset():
    """Full ``run`` with the DEFAULT params (long_only=True, omega=0.5) on a panel whose training window has
    1'Sigma_s^-1 mu_s < 0. T-004 pinned: status OPTIMAL with >99% of the risky sleeve in the NEGATIVE-mean asset
    (my numpy evaluation of normalise, clip, renormalise). T-005: the premise is re-checked with plain numpy and the
    run reports DEGENERATE with no epo weights; the comparison set is still produced."""
    panel = _negative_budget_panel()
    mu, cov = _train_stats(panel)
    tilt = np.linalg.solve(ref_sigma_w(cov, 0.5), mu)
    assert tilt.sum() < 0 and mu[0] > 0 > mu[1]                    # the premise: negative budget, asset 0 better
    res = EP.run(panel, _p(), 0, CostAssumptions())
    _obs("S2 run default params: train mu_ann, status", (mu.tolist(), res.summary["status"]))
    assert res.summary["status"] == "DEGENERATE" and res.summary["refusal_rule"] == "non_positive_normalisation"
    assert "epo" not in res.artifacts["weights"].columns and "equal_weight" in res.artifacts["weights"].columns


def test_S2_default_run_must_not_concentrate_in_the_negative_mean_asset():
    panel = _negative_budget_panel()
    mu, cov = _train_stats(panel)
    assert np.linalg.solve(ref_sigma_w(cov, 0.5), mu).sum() < 0
    res = EP.run(panel, _p(), 0, CostAssumptions())
    w = _risky(res).to_numpy() if "epo" in res.artifacts["weights"].columns else None   # T-005: none when refused
    assert res.summary["status"] != "OPTIMAL" or w[0] >= 0.5, w


A_EW = np.array([0.5, 0.5])


def test_S3_anchored_negative_budget_needs_positive_gamma_and_signal_aligned_tilt():
    """S2 inputs, EW anchor, anchor_cash = 0.5. Reference gamma > 0 always. Engine: gamma = s/budget = -1.25/0.5 = -2.5."""
    w, d = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.5)
    assert d["status"] != "OPTIMAL" or (d["gamma"] is None or d["gamma"] > 0)
    assert d["status"] != "OPTIMAL" or w[0] > w[1], w


def test_S3_engine_now_refuses_where_it_pinned_negative_gamma_and_flipped_tilt():
    """Same inputs as before. T-004 pinned: anchor = [.25,.25], tilt [1.25,-2.5], s = -1.25, budget .5: gamma = -2.5;
    w = [.25 - .5, .25 + 1.0] = [-0.25, 1.25]; long_only -> [0, 1]; status OPTIMAL. T-005: gamma = s/budget = -2.5 is
    not positive, so no weights and DEGENERATE in both cases."""
    w, d = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.5)
    _obs("S3 long_only=False", (w, d["gamma"], d["status"]))
    assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "non_positive_normalisation"
    w2, d2 = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.5, long_only=True)
    assert w2 is None and d2["status"] == "DEGENERATE" and d2["refusal_rule"] == "non_positive_normalisation"


def _s4_scan() -> dict:
    """200 seeded cases (4 assets, Sigma = A A'/4 + .01 I, mu ~ N(0, .1^2), omega .5, phi 0) with 1'Sigma_s^-1 mu < 0."""
    n_neg = n_opt = n_below_ew = n_bound_viol = n_bound_opt = n_degenerate = 0
    for i in range(200):
        rng = np.random.default_rng(20261028 + i)
        a = rng.normal(size=(4, 4))
        sigma = a @ a.T / 4 + 0.01 * np.eye(4)
        mu = rng.normal(0.0, 0.1, 4)
        sig_s = ref_sigma_w(sigma, 0.5)
        if np.linalg.solve(sig_s, mu).sum() >= 0:
            continue
        n_neg += 1
        w, d = EP.epo_weights(mu, sigma, phi=0.0, omega=0.5, long_only=True)
        n_degenerate += int(d["status"] == "DEGENERATE" and w is None)
        if d["status"] == "OPTIMAL":
            n_opt += 1
            n_below_ew += int(float(w @ mu) < float(np.full(4, 0.25) @ mu))
        # provable bound (Cauchy-Schwarz): a positive-risk-aversion budget solution has w'mu >= the GMV portfolio's mean
        mu_gmv = np.linalg.solve(sig_s, mu).sum() / np.linalg.solve(sig_s, np.ones(4)).sum()
        w2, d2 = EP.epo_weights(mu, sigma, phi=0.0, omega=0.5, long_only=False)
        if d2["status"] == "OPTIMAL":
            n_bound_opt += 1
            n_bound_viol += int(float(w2 @ mu) < mu_gmv - 1e-12)
    return {"n_negative_budget": n_neg, "n_degenerate": n_degenerate, "n_optimal": n_opt,
            "n_below_equal_weight": n_below_ew, "n_bound_optimal": n_bound_opt, "n_bound_violations": n_bound_viol}


# S4 pinned counts: observed on the first run, deterministic for a given NumPy Generator (PCG64) stream. NumPy's policy
# keeps Generator streams stable across versions for default_rng with integer seeds, but the pin is still an observation
# of this environment, not an independent expectation; numpy's version is recorded in the failure message.
# T-004 pinned {91 negative-budget cases, 91 OPTIMAL, 91 below equal weight, 91 OPTIMAL unconstrained, 91 GMV-bound
# violations}. T-005: the same 91 cases (the scan itself is unchanged), every one now DEGENERATE with no weights.
S4_EXPECTED = {"n_negative_budget": 91, "n_degenerate": 91, "n_optimal": 0, "n_below_equal_weight": 0,
               "n_bound_optimal": 0, "n_bound_violations": 0}


def test_S4_counts_pinned_descriptive():
    got = _s4_scan()
    assert got == S4_EXPECTED, f"S4 counts {got} (numpy {np.__version__})"


def test_S4_negative_budget_optimal_results_must_respect_the_gmv_return_bound():
    """w = Sigma^-1 mu / s with s < 0 has w'mu = mu'Sigma^-1 mu / s <= s/c = mu_gmv (c = 1'Sigma^-1 1), whereas any
    g > 0 solution has w'mu >= mu_gmv."""
    got = _s4_scan()
    # non-vacuous: all 91 negative-budget cases exist and every one is refused, none reaches the bound check
    assert got["n_negative_budget"] == 91 and got["n_degenerate"] == 91 and got["n_optimal"] == 0, got
    assert got["n_bound_violations"] == 0, f"S4 bound: {got} (numpy {np.__version__})"


# ############################################################################ Published-method conformance
# A1/A2 are the evidence that the anchored form is NOT the published anchored EPO. Their assertions are unchanged from
# T-004; they stay strict xfails, so an engine that began to conform would fail loudly and the claim would have to be
# revisited. T-005 D-2 relabelled the construction as an AQR one: conformance is not claimed.
# =========================================================================================================== A1-A2
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="T-004 F-3, relabelled under T-005 D-2: published-method conformance not claimed. Anchored form "
                      "with a fully invested anchor returns the anchor for every omega; the reference (CRAN epo) gives the "
                      "MVO direction at omega = 0")
def test_A1_anchored_full_investment_matches_reference_direction():
    for omega, expected in ((0.0, [0.652, 0.348]), (0.5, [0.573, 0.427]), (1.0, [0.5, 0.5])):
        x = ref_anchored(MU2, SIG, A_EW, omega)
        assert np.abs(x / x.sum() - np.array(expected)).max() < 1e-3        # self-check of the reference vs the pre-registration
        w, d = EP.epo_weights(MU2, SIG, phi=0.0, omega=omega, anchored=True, anchor_cash=0.0)
        assert d["status"] == "OPTIMAL"
        assert np.abs(w - x / x.sum()).max() <= 1e-8, (omega, w, x / x.sum())


def test_A1_engine_pins_the_anchor_for_every_omega():
    for omega in (0.0, 0.5, 1.0):
        w, d = EP.epo_weights(MU2, SIG, phi=0.0, omega=omega, anchored=True, anchor_cash=0.0)
        _obs(f"A1 omega={omega}", (w.tolist(), d["gamma"], d["status"]))
        assert d["status"] == "OPTIMAL" and d["gamma"] is None
        assert np.abs(w - A_EW).max() <= 1e-12


def test_A1_reference_w1_is_exactly_the_anchor_and_w0_is_mvo():
    """Sanity of my reference implementation (not of the engine)."""
    assert np.abs(ref_anchored(MU2, SIG, A_EW, 1.0) - A_EW).max() <= 1e-12
    x0 = ref_anchored(MU2, SIG, A_EW, 0.0)
    assert np.abs(x0 / x0.sum() - np.array([15 / 23, 8 / 23])).max() <= 1e-12


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="T-004 F-3, relabelled under T-005 D-2: published-method conformance not claimed. At omega = 1 "
                      "the reference anchored portfolio is exactly the anchor; the engine adds a tilt on top of it")
def test_A2_anchored_omega1_must_be_exactly_the_anchor():
    """Reference at w = 1: x = V^-1 (V a) = a = [.25,.25]. The engine's sleeve sums to 1, so the comparable statement is
    that its weights are the anchor's direction [.5,.5]."""
    anchor = np.array([0.25, 0.25])
    assert np.abs(ref_anchored(MU2, SIG, anchor, 1.0) - anchor).max() <= 1e-12
    w, d = EP.epo_weights(MU2, SIG, phi=0.0, omega=1.0, anchored=True, anchor_cash=0.5)
    assert d["status"] == "OPTIMAL"
    assert np.abs(w - anchor / anchor.sum()).max() <= 1e-12, w


def test_A2_engine_pins_anchor_plus_tilt():
    """omega = 1: tilt = V^-1 mu = [2, 10/9], sum 28/9, budget .5 -> w = [.25 + 2*(.5*9/28), .25 + (10/9)*(.5*9/28)]
    = [.25 + 9/28, .25 + 5/28] = [4/7, 3/7]."""
    w, d = EP.epo_weights(MU2, SIG, phi=0.0, omega=1.0, anchored=True, anchor_cash=0.5)
    _obs("A2", (w.tolist(), d["gamma"]))
    assert np.abs(w - np.array([4 / 7, 3 / 7])).max() <= 1e-12
    assert d["gamma"] == pytest.approx((28 / 9) / 0.5, abs=1e-12)


# ################################################################################################ Engine invariants
# =========================================================================================================== R1-R2
def _r1_cases():
    out = []
    for i in range(40):
        rng = np.random.default_rng(20261028 + 1000 + i)
        sigma = rand_spd(rng, 4)
        mu = rng.normal(0.05, 0.15, 4)
        phi, omega = [(0.0, 0.0), (0.3, 0.5), (0.0, 0.7), (0.5, 0.2)][i % 4]
        mu_s, sig_s = (1 - phi) * mu, ref_sigma_w(sigma, omega)
        x = np.linalg.solve(sig_s, mu_s)
        if x.sum() <= 0 or np.abs(x / x.sum()).max() >= 9.0 or mu_s.max() <= 0:
            continue
        out.append((mu, sigma, phi, omega))
        if len(out) == 6:
            break
    return out


def test_R1_matches_pyportfolioopt_max_sharpe_unconstrained():
    from pypfopt import EfficientFrontier

    cases = _r1_cases()
    assert len(cases) >= 4
    for mu, sigma, phi, omega in cases:
        mu_s, sig_s = (1 - phi) * mu, ref_sigma_w(sigma, omega)
        names = list("ABCD")
        ef = EfficientFrontier(pd.Series(mu_s, index=names), pd.DataFrame(sig_s, index=names, columns=names),
                               weight_bounds=(-10, 10))
        ef.max_sharpe(risk_free_rate=0.0)
        ppo = np.array([ef.clean_weights(rounding=None)[k] for k in names])
        w, d = EP.epo_weights(mu, sigma, phi=phi, omega=omega, long_only=False)
        assert d["status"] == "OPTIMAL"
        assert np.abs(w - ppo).max() <= 1e-5, (phi, omega, w, ppo)


def test_R2_long_only_clipping_differs_from_pyportfolioopt_constrained_optimum():
    """Documented extension, not a defect: clip-and-renormalise is not the long-only max-Sharpe optimum."""
    from pypfopt import EfficientFrontier

    found = None
    for i in range(200):
        rng = np.random.default_rng(20261028 + 2000 + i)
        sigma = rand_spd(rng, 4)
        mu = rng.normal(0.05, 0.15, 4)
        x = np.linalg.solve(ref_sigma_w(sigma, 0.3), mu)
        if x.sum() > 0 and (x / x.sum()).min() < -0.15 and mu.max() > 0:
            found = (mu, sigma)
            break
    assert found is not None
    mu, sigma = found
    names = list("ABCD")
    ef = EfficientFrontier(pd.Series(mu, index=names), pd.DataFrame(ref_sigma_w(sigma, 0.3), index=names, columns=names),
                           weight_bounds=(0, 1))
    ef.max_sharpe(risk_free_rate=0.0)
    ppo = np.array([ef.clean_weights(rounding=None)[k] for k in names])
    w, d = EP.epo_weights(mu, sigma, phi=0.0, omega=0.3, long_only=True)
    assert d["status"] == "OPTIMAL" and d["constrained_extension"] is True
    gap = float(np.abs(w - ppo).max())
    _obs("R2", (w.tolist(), ppo.tolist(), gap))
    assert gap > 1e-3, f"R2 gap between engine clipped projection and PPO long-only max_sharpe = {gap:.6f}"


# =========================================================================================================== C1-C2
def test_C1_cap_hand_case():
    """[.7,.2,.1] cap .5: excess .2 spread over [.2,.1] pro rata (2/3, 1/3): [.5, .2+.2*2/3, .1+.2/3] = [.5, 1/3, 1/6]."""
    got = EP._cap_and_redistribute(np.array([0.7, 0.2, 0.1]), 0.5)
    assert np.abs(got - np.array([0.5, 1 / 3, 1 / 6])).max() <= 1e-12


def test_C2_cap_properties_on_random_feasible_cases():
    rng = np.random.default_rng(20261028 + 3000)
    for n, cap in ((4, 0.4), (6, 0.3), (10, 0.15), (5, 0.25)):
        for _ in range(100):
            w = rng.dirichlet(np.full(n, 0.4))
            out = EP._cap_and_redistribute(w, cap)
            assert abs(out.sum() - 1.0) <= 1e-10 and out.min() >= 0 and out.max() <= cap + 1e-10
            # names that were never capped keep their mutual ratios (one common pro-rata factor)
            free = (w < cap) & (out < cap - 1e-9) & (w > 0)
            if free.sum() >= 2:
                ratio = out[free] / w[free]
                assert ratio.max() - ratio.min() <= 1e-9 * ratio.max()


# =========================================================================================================== N1-N2
def test_N1_duplicate_asset_is_undefined_unless_omega_positive():
    cov = np.array([[0.04, 0.04, 0.01], [0.04, 0.04, 0.01], [0.01, 0.01, 0.09]])
    mu = np.array([0.10, 0.10, 0.20])
    w, d = EP.epo_weights(mu, cov, phi=0.0, omega=0.0)
    assert w is None and d["status"] == "UNDEFINED"
    w2, d2 = EP.epo_weights(mu, cov, phi=0.0, omega=0.5)
    assert d2["status"] == "OPTIMAL" and np.isfinite(w2).all() and abs(w2.sum() - 1.0) <= 1e-12
    ref = ref_simple(mu, cov, 0.5)
    assert np.abs(w2 - ref).max() <= 1e-10


def test_N2_non_finite_inputs_are_refused():
    for bad in (np.nan, np.inf, -np.inf):
        with pytest.raises(MethodRefused):
            EP.epo_weights(np.array([0.1, bad]), SIG, phi=0.0, omega=0.0)
    with pytest.raises(MethodRefused):
        EP.epo_weights(MU2, np.array([[0.04, np.nan], [np.nan, 0.09]]), phi=0.0, omega=0.0)


# =========================================================================================================== L1-L3
@pytest.mark.parametrize("mode", ["sample", "ledoit_wolf"])
def test_L1_test_window_returns_do_not_change_weights_or_in_sample_figures(mode):
    panel = synthetic_panel(seed=8, n_assets=4, n_sessions=500)     # T-005: seed 5 has a negative budget (refused)
    n_train = int(499 * 0.6)                       # returns rows 1..n_train are training; close rows <= n_train
    later = panel.close.copy()
    tail = later.iloc[n_train + 1:]                # EVERY test row, including the first (factor 1.5 != 1 there)
    later.iloc[n_train + 1:] = tail.to_numpy() * np.linspace(1.5, 3.0, len(tail))[:, None]
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, panel.volume)
    a = EP.run(panel, _p(mode=mode), 0, CostAssumptions())
    b = EP.run(other, _p(mode=mode), 0, CostAssumptions())
    pd.testing.assert_frame_equal(a.artifacts["weights"], b.artifacts["weights"], check_exact=True)   # all columns
    for k in ("in_sample_return_ann", "in_sample_vol_ann", "in_sample_sharpe", "cov_condition_number", "n_train_rows",
              "risky_max_weight", "risky_effective_n", "total_in_sample_return_ann", "total_in_sample_vol_ann"):
        assert a.summary[k] == b.summary[k], k
    assert a.summary["oos_total_return"] != b.summary["oos_total_return"]
    # control: moving the LAST training row (close row n_train) must move the weights
    ctrl = panel.close.copy()
    ctrl.iloc[n_train] = ctrl.iloc[n_train].to_numpy() * np.array([1.3, 0.8, 1.1, 0.9])
    c = EP.run(ResearchPanel("SYNTHETIC", ctrl, panel.withheld, panel.volume), _p(mode=mode), 0, CostAssumptions())
    assert np.abs(_risky(a).to_numpy() - _risky(c).to_numpy()).max() > 1e-6


def test_L2_upstream_covariance_row_column_permutation_keeps_per_asset_weights():
    panel = synthetic_panel(seed=8, n_assets=4, n_sessions=450)     # T-005: seed 6 with this covariance is refused
    cols = panel.securities
    cov = pd.DataFrame(rand_spd(np.random.default_rng(20261028 + 4000), 4) * 0.1, index=cols, columns=cols)
    perm = [cols[2], cols[0], cols[3], cols[1]]
    params = _p(long_only=False, omega=0.3)
    last = pd.Timestamp(panel.returns().iloc[1:].index[int(449 * 0.6) - 1]).date().isoformat()   # epo's last training row
    from egxlab.quant.workbench import _upstream_digest

    def prov(m):      # each matrix carries the digest of itself, so the permuted one is still bound and ordering is tested
        return {"covariance_cleaned": {"panel_digest": panel.digest(), "estimation_last_session": last,
                                       "artifact_digest": _upstream_digest(m)}}
    permuted = cov.loc[perm, perm]
    a = EP.run(panel, params, 0, CostAssumptions(), {"upstream": {"covariance_cleaned": cov},
                                                     "upstream_provenance": prov(cov)})
    b = EP.run(panel, params, 0, CostAssumptions(), {"upstream": {"covariance_cleaned": permuted},
                                                     "upstream_provenance": prov(permuted)})
    assert a.summary["covariance_source"] == b.summary["covariance_source"] == "upstream"
    wa, wb = _risky(a), _risky(b)
    assert np.abs(wa.to_numpy() - wb.reindex(wa.index).to_numpy()).max() <= 1e-12


def test_L3_study_records_what_happens(tmp_path):
    """The covariance member fits on 90% of the sessions, the EPO member trains on 60% but would consume the covariance
    through the upstream port. T-004 pinned this as SUCCEEDED with ``upstream_window_unknown: true`` (a documented leak:
    the 90% fit covers EPO's out-of-sample sessions). T-006 repaired it: EPO now REFUSES the covariance because its
    provenance shows an estimation window ending after EPO's own training window."""
    home = QuantHome(tmp_path / "q")
    panel = {"kind": "synthetic", "seed": 8, "n_assets": 6, "n_sessions": 500}   # T-005: seed 7 is refused (s < 0)
    preset, _ = S.save_preset(
        home, name="leak route", panel=panel,
        members=[{"engine": "covariance", "params": {"train_fraction": 0.9}},
                 {"engine": "epo", "params": {"train_fraction": 0.6, "long_only": False}}],
        feeds=[{"from": "covariance", "to": "epo", "port": "covariance_cleaned"}])
    study, _ = S.run_study(home, preset)
    cov_m = next(m for m in study.members if m["engine"] == "covariance")
    epo_m = next(m for m in study.members if m["engine"] == "epo")
    msg = f"L3: covariance status={cov_m['status']}; epo status={epo_m['status']} error={epo_m.get('error')}"
    _obs("L3", msg)
    assert cov_m["status"] == "SUCCEEDED", msg
    assert epo_m["status"] == "REFUSED", msg
    assert "training window" in epo_m["error"], msg
    assert "oos_total_return" not in (epo_m.get("summary") or {}), msg
    assert cov_m["summary"]["n_train_rows"] == int(499 * 0.9), msg   # the covariance really used 0.9 of the rows


# =========================================================================================================== P1
def test_P1_saved_record_round_trips_status_and_summary(tmp_path):
    q = QuantHome(tmp_path / "q")
    ps = {"kind": "synthetic", "seed": 8, "n_assets": 5, "n_sessions": 500}
    for params in ({"phi": 0.4, "omega": 0.6, "long_only": True},
                   {"anchored": True, "anchor_cash": 0.3, "long_only": False, "omega": 0.2}):
        rec, new = run_experiment(q, "epo", panel_spec=ps, params=params)
        assert new and rec.status == "SUCCEEDED", rec.error
        back = q.get(rec.experiment_id)
        assert back is not None and back.status == rec.status
        assert set(back.summary) == set(rec.summary)
        for key in ("gamma", "status", "covariance_source", "cov_condition_number"):
            assert key in back.summary, key
            a, b = rec.summary[key], back.summary[key]
            if isinstance(a, float):
                assert b == pytest.approx(a, rel=1e-12), key
            else:
                assert a == b, key
        for key, a in rec.summary.items():
            b = back.summary[key]
            if isinstance(a, float) and math.isfinite(a):
                assert b == pytest.approx(a, rel=1e-12, abs=1e-15), key
            elif not isinstance(a, float):
                assert a == b, key
        if params.get("anchored"):
            # independent value: gamma = s / (1 - sum anchor) with s = 1'Sigma_s^-1 mu_s on the run's training rows
            pan = synthetic_panel(seed=8, n_assets=5, n_sessions=500)
            mu_t, cov_t = _train_stats(pan)
            s_ref = np.linalg.solve(ref_sigma_w(cov_t, 0.2), (1 - 0.5) * mu_t).sum()     # phi default 0.5
            assert back.summary["gamma"] == pytest.approx(s_ref / 0.3, rel=1e-9)


# =========================================================================================== round 2 (REVIEW_1 gaps)
def test_C3_cap_through_epo_weights_hand_case():
    """Sigma = 0.04 I, mu proportional to [.7,.2,.1]: w = [.7,.2,.1]; cap .5 -> [.5, 1/3, 1/6] (hand, as C1), through the
    public function so that the projection's integration into ``_finish`` is exercised."""
    w, d = EP.epo_weights(np.array([0.07, 0.02, 0.01]), 0.04 * np.eye(3), phi=0.0, omega=0.0, long_only=True,
                          max_weight=0.5)
    assert d["status"] == "OPTIMAL" and d["constrained_extension"] is True
    assert np.abs(w - np.array([0.5, 1 / 3, 1 / 6])).max() <= 1e-12


def test_I1_in_sample_figures_and_cash_sleeve_against_numpy_annualisation():
    panel = synthetic_panel(seed=9, n_assets=6, n_sessions=600)
    mu, cov = _train_stats(panel)                                   # mean*252, cov(ddof=1)*252 from the training rows
    res = EP.run(panel, _p(mode="sample", cash_weight=0.2), 0, CostAssumptions(cash_rate_annual=0.08))
    w = _risky(res).to_numpy() / 0.8                                 # 'weights' holds sleeve x (1 - cash)
    s = res.summary
    ret, vol = float(w @ mu), math.sqrt(float(w @ cov @ w))
    assert s["in_sample_return_ann"] == pytest.approx(ret, abs=1e-10)
    assert s["in_sample_vol_ann"] == pytest.approx(vol, abs=1e-10)
    assert s["total_in_sample_return_ann"] == pytest.approx(0.8 * ret + 0.2 * 0.08, abs=1e-10)
    assert s["total_in_sample_vol_ann"] == pytest.approx(0.8 * vol, abs=1e-10)
    assert res.artifacts["weights"].loc["CASH", "epo"] == pytest.approx(0.2)


def test_I2_shrinkage_paths_against_reference():
    panel = synthetic_panel(seed=9, n_assets=6, n_sessions=600)
    mu, cov = _train_stats(panel)
    res = EP.run(panel, _p(mode="sample", phi=0.4, omega=0.5, long_only=False, n_grid=11), 0, CostAssumptions())
    cols = list(panel.securities)
    sp, cp = res.artifacts["signal_shrinkage_path"], res.artifacts["covariance_shrinkage_path"]
    assert sp.index.name == "phi" and cp.index.name == "omega"
    assert np.allclose(sp.index.to_numpy(), np.linspace(0, 1, 11)) and np.allclose(cp.index.to_numpy(), np.linspace(0, 1, 11))
    assert sp.loc[1.0, "status"] == "DEGENERATE"
    ref_half = ref_simple(mu, cov, 0.5)
    for phi in sp.index[:-1]:
        assert sp.loc[phi, "status"] == "OPTIMAL"
        assert np.abs(sp.loc[phi, cols].to_numpy(dtype=float) - ref_half).max() <= 1e-10
    for omega in (0.0, 1.0):
        assert np.abs(cp.loc[omega, cols].to_numpy(dtype=float) - ref_simple(mu, cov, omega)).max() <= 1e-9, omega


# ------------------------------------------------------------------------------------------------------------- F-6
F6_MU = np.array([0.10, -0.10 + 1e-6])


def test_F6_engine_now_refuses_where_it_pinned_huge_leverage_for_a_near_zero_positive_budget():
    """Same inputs as before. T-004 pinned: Sigma = 0.04 I, mu = [0.10, -0.10 + 1e-6]: tilt = [2.5, -2.5 + 2.5e-5],
    s = 2.5e-5 > 0, w = tilt / s = [1e5, 1 - 1e5] with status OPTIMAL; and the 1e9 case w = [1e9, ...]. T-005: s is
    still 2.5e-5 > 0 but the gross exposure ~2e5 exceeds the AQR limit 10, so no weights and DEGENERATE."""
    w, d = EP.epo_weights(F6_MU, EYE04, phi=0.0, omega=0.0, long_only=False)
    _obs("F6", (w, d["status"], d["tilt_sum"]))
    assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "gross_exposure_limit"
    assert d["tilt_sum"] == pytest.approx(2.5e-5, rel=1e-3)
    # the reviewer's 1e9 case: mu = [0.05, -0.05 (1 - 1e-9)] -> s = 1.25e-9, w = [1e9, -(1-1e-9) 1e9]
    eps = 1e-9
    w2, d2 = EP.epo_weights(np.array([0.05, -0.05 * (1 - eps)]), EYE04, phi=0.0, omega=0.0, long_only=False)
    _obs("F6 1e9", (w2, d2["status"], d2["tilt_sum"]))
    assert w2 is None and d2["status"] == "DEGENERATE" and d2["refusal_rule"] == "gross_exposure_limit"


def test_F6_optimal_weights_must_have_bounded_leverage():
    w, d = EP.epo_weights(F6_MU, EYE04, phi=0.0, omega=0.0, long_only=False)
    assert d["status"] != "OPTIMAL" or np.abs(w).max() <= 10.0, (w, d["status"])


# ------------------------------------------------------------------------------------------------------------- F-7
F7_COV = np.array([[0.04, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.09]])
F7_MU = np.array([0.10, 0.10, 0.10])


def test_F7_engine_now_classifies_inverse_volatility_like_equal_weight_and_still_refuses_the_anchored_form():
    """Zero-variance asset 1. Equal-weight anchor: the simple form never uses the anchor and the shrunk covariance is
    singular -> (None, UNDEFINED). T-004 pinned that the inverse-volatility anchor, evaluated eagerly, raised
    MethodRefused even for the simple form. T-005: the simple form gives (None, UNDEFINED) for both anchors; the
    anchored form, which does use the anchor, still raises MethodRefused."""
    w, d = EP.epo_weights(F7_MU, F7_COV, phi=0.0, omega=0.5, anchor="equal_weight", anchored=False)
    _obs("F7 equal_weight", (w, d["status"]))
    assert w is None and d["status"] == "UNDEFINED"
    w2, d2 = EP.epo_weights(F7_MU, F7_COV, phi=0.0, omega=0.5, anchor="inverse_volatility", anchored=False)
    assert w2 is None and d2["status"] == "UNDEFINED"
    with pytest.raises(MethodRefused):
        EP.epo_weights(F7_MU, F7_COV, phi=0.0, omega=0.5, anchor="inverse_volatility", anchored=True)


def test_F7_unused_anchor_must_not_change_the_classification():
    raised = False
    try:
        w, d = EP.epo_weights(F7_MU, F7_COV, phi=0.0, omega=0.5, anchor="inverse_volatility", anchored=False)
    except MethodRefused:
        raised = True
    assert not raised, "MethodRefused raised for an anchor the simple form does not use"
    assert w is None and d["status"] == "UNDEFINED"
