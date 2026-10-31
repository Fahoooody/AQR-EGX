"""T-013 independent verification of ``egxlab.quant.kalman`` (written against ``kalman-hedge/1``; the T-018 section
at the end covers the ``kalman-hedge/2`` labelling and degenerate-pair repair).

Synthetic data only. Every expected value comes from a numpy Kalman filter, a prediction-error-decomposition
log-likelihood, a Rauch-Tung-Striebel smoother, a dense likelihood grid or a Monte-Carlo simulation written in this
file. statsmodels' state-space output is never used as an expected value and no number is taken from engine output
except where a test says it is checking the engine's reported number against its own inputs.

Group -> specification item / hypothesis (ids from ``outputs/tasks/T-013/PREREGISTRATION_AND_SPEC.md``)
  K2, R1   test_R1_*       filtered alpha, beta, covariance, innovations, F_t against an own numpy recursion (same model,
                           prior, parameters), on several seeds and beta_rw_var values, end-to-end through ``run`` and on
                           a near-deterministic pair
  K3, R2   test_R2_*       log-likelihood against an own prediction-error decomposition; engine MLE against a dense own
                           grid and an own local refinement; boundary flag; best-of-three-starts bookkeeping
  K4, R3   test_R3_*       smoothed states and covariances against an own RTS smoother
  K5, R4   test_R4_*       perturbing later closes leaves earlier filtered output bit-identical (through ``run``);
                           perturbing the test window leaves centre, prior and hyper-parameters bit-identical
  K6       test_K6_*       gap: output equals an own filter on the longest run; the shorter side has no influence
  K7, R5   test_R5_*       ``score()`` and the complex-step gradient against an own Richardson finite difference of the OWN
                           likelihood at off-optimum points
  R6       test_R6_*       statistical calibration (reported separately): constant beta, known variances, the prior the
                           model assumes, +/-1.96 sd coverage over replicates
  K8, R7   test_R7_*       the docstring's stated measurements: reproduced or NOT REPRODUCIBLE AS STATED
  R8       test_R8_*       units / labels: beta is an elasticity (scale-free), loglik in nats and training-window only,
                           filtered and smoothed columns never mixed
  extra    test_rolling_ols_*  the rolling reference slope against an own least-squares fit

Paper layer (P006: R. E. Kalman, "A New Approach to Linear Filtering and Prediction Problems", J. Basic Engineering 82(D),
35-45, 1960; PDF SHA-256 a36953169e269d3100e21005eb0c3e071c78b77342eff9b5a87b794da49db220; pages rendered at 200 dpi and
read, see VERIFIER_LOG.md)
  P006 supplies ONLY the recursion: model (16) x(t+1) = Phi(t+1;t) x(t) + u(t), (17) y(t) = M(t) x(t) (NO observation
  noise in the observation equation; noisy observation is represented by adding the noise to the state, Example 1,
  p. 9 of the PDF), Theorem 3 (p. 7): Delta*(t) = Phi P* M' [M P* M']^-1 (28), Phi* = Phi - Delta* M (29),
  P*(t+1) = Phi* P* Phi' + Q (30), nonlinear form (32), predictor x*(t+1|t) = Phi* x*(t|t-1) + Delta* y(t) (21),
  P*(t0) = E x(t0) x'(t0) must be specified.
  Mapping: x = (alpha, beta, eps) with eps the observation noise as a third state (Phi = diag(1, 1, 0), u = (u_alpha,
  u_beta, eps), Q = diag(sigma_alpha^2, beta_rw_var, sigma_obs^2)), M(t) = [1, x_t, 1]. The engine's filtered state at
  t equals P006's predictor x*(t+1|t)[:2] (Phi = I on those coordinates), and its filtered covariance equals
  P*(t+1)[:2, :2] - diag(sigma_alpha^2, beta_rw_var). test_P006_* checks this, from the paper's equations.
  NOT P006 claims (AQR modelling choices, classed separately): the hedge observation model log A = alpha + beta x +
  eps, the two random walks, the stated beta_rw_var, the centring of log B on the training mean, the OLS prior and the
  (1, 1) prior sd, the MLE of (sigma_obs^2, sigma_alpha^2). The prediction-error-decomposition likelihood and the RTS
  smoother are standard results that are not in P006 and are checked against own implementations only.

Findings are in VERIFIER_LOG.md. A confirmed defect would follow the T-004 convention (strict ``xfail(raises=
AssertionError)`` asserting the correct behaviour plus a passing pin of the measured magnitude).
"""
from __future__ import annotations

import math
import warnings
from datetime import date

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import minimize
from statsmodels.tools.numdiff import approx_fprime_cs

from egxlab.quant import kalman as K
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions, synthetic_panel
from egxlab.quant.workbench import validate_params

BVAR = 1e-4


def _p(**kw):
    return validate_params(K.SPEC, kw)


# ------------------------------------------------------------------------------------------------------ own oracles
def own_filter(y, x, a0, P0, Q, H):
    """Conventional two-step Kalman filter for y_t = Z_t a_t + e_t, a_{t+1} = a_t + u_t (T = I), in plain numpy."""
    n = len(y)
    a, P, Q = np.array(a0, float), np.array(P0, float), np.array(Q, float)
    out = {k: np.zeros(s) for k, s in (("ap", (n, 2)), ("Pp", (n, 2, 2)), ("af", (n, 2)), ("Pf", (n, 2, 2)),
                                       ("v", n), ("F", n))}
    ll = 0.0
    for t in range(n):
        z = np.array([1.0, x[t]])
        out["ap"][t], out["Pp"][t] = a, P
        v = y[t] - z @ a
        F = z @ P @ z + H
        gain = P @ z / F
        a = a + gain * v
        P = P - np.outer(gain, gain) * F
        out["af"][t], out["Pf"][t], out["v"][t], out["F"][t] = a, P, v, F
        ll += -0.5 * (math.log(2.0 * math.pi) + math.log(F) + v * v / F)
        P = P + Q
    out["ll"] = ll
    return out


def own_rts(r, Q):
    """Rauch-Tung-Striebel fixed-interval smoother on the output of ``own_filter`` (T = I)."""
    n = len(r["af"])
    xs, Ps = r["af"].copy(), r["Pf"].copy()
    for t in range(n - 2, -1, -1):
        Pn = r["Pf"][t] + Q
        J = r["Pf"][t] @ np.linalg.inv(Pn)
        xs[t] = r["af"][t] + J @ (xs[t + 1] - r["af"][t])
        Ps[t] = r["Pf"][t] + J @ (Ps[t + 1] - Pn) @ J.T
    return xs, Ps


def own_model(params, bvar=BVAR):
    so2 = math.exp(2.0 * params[0])
    return np.diag([math.exp(params[1]) * so2, bvar]), so2


def own_loglik_batch(y, x, a0, P0, so, lq, bvar=BVAR):
    """Prediction-error-decomposition log-likelihood for MANY (log sigma_obs, log q) pairs at once (own recursion)."""
    so, lq = np.atleast_1d(np.asarray(so, float)), np.atleast_1d(np.asarray(lq, float))
    G = len(so)
    H = np.exp(2.0 * so)
    Q = np.zeros((G, 2, 2))
    Q[:, 0, 0] = np.exp(lq) * H
    Q[:, 1, 1] = bvar
    a = np.tile(np.array(a0, float), (G, 1))
    P = np.tile(np.array(P0, float), (G, 1, 1))
    ll = np.zeros(G)
    for t in range(len(y)):
        z = np.array([1.0, x[t]])
        Pz = P @ z
        F = Pz @ z + H
        v = y[t] - a @ z
        a = a + Pz * (v / F)[:, None]
        P = P - Pz[:, :, None] * Pz[:, None, :] / F[:, None, None]
        P = P + Q
        ll += -0.5 * (math.log(2.0 * math.pi) + np.log(F) + v * v / F)
    return ll


def own_ols_prior(y, x):
    """Training-only OLS prior (alpha, beta) from a least-squares solve of y on [1, x] (own, not the engine's polyfit)."""
    coef, *_ = np.linalg.lstsq(np.column_stack([np.ones(len(x)), x]), y, rcond=None)
    return (float(coef[0]), float(coef[1]))


def planted_pair(n=500, betas=(0.5, 1.5), seed=0, sig_b=0.019, sig_a=0.001, sig_eps=0.002, level=0.0):
    rng = np.random.default_rng(seed)
    log_b = np.cumsum(rng.normal(0.0, sig_b, n)) + level
    beta = np.where(np.arange(n) < n // 2, betas[0], betas[1])
    alpha = np.cumsum(rng.normal(0.0, sig_a, n))
    return alpha + beta * log_b + rng.normal(0.0, sig_eps, n), log_b, beta


def engine_setup(log_a, log_b, h, bvar=BVAR):
    """Training-only centre, OLS prior (own lstsq), then the engine's MLE: returns x, prior, fit."""
    x = log_b - float(np.mean(log_b[:h]))
    prior = own_ols_prior(log_a[:h], x[:h])
    fit = K.fit_hyperparameters(log_a[:h], x[:h], bvar, prior)
    return x, prior, fit


def panel_from_logs(log_a, log_b, start=date(2024, 1, 7)):
    sessions = sun_thu_sessions(start, len(log_a))
    idx = pd.Index(sessions, name="session")
    close = pd.DataFrame({"A": np.exp(log_a), "B": np.exp(log_b)}, index=idx)
    return ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=idx, columns=["A", "B"]))


def _close(a, b, rtol=1e-10, atol=1e-12):
    return np.allclose(a, b, rtol=rtol, atol=atol, equal_nan=True)


# ------------------------------------------------------------------------------------- P006 paper layer (K2, R1)
def p006_recursion(y, x, m, sd, sigma_alpha2, bvar, sigma_obs2):
    """P006 Theorem 3, equations (28)-(30), written from the rendered page. Observation noise is carried as a third
    state (P006 Example 1): Phi = diag(1,1,0), M = [1, x_t, 1], Q = diag(sa2, bvar, so2), P*(t0) = diag(sd^2, so2)."""
    Phi = np.diag([1.0, 1.0, 0.0])
    Q = np.diag([sigma_alpha2, bvar, sigma_obs2])
    xh = np.array([m[0], m[1], 0.0])
    P = np.diag([sd[0] ** 2, sd[1] ** 2, sigma_obs2])
    pred, covs, riccati = [], [], []
    for t in range(len(y)):
        M = np.array([[1.0, x[t], 1.0]])
        Delta = Phi @ P @ M.T @ np.linalg.inv(M @ P @ M.T)              # (28)
        Phi_star = Phi - Delta @ M                                       # (29)
        P_next = Phi_star @ P @ Phi.T + Q                                # (30)
        P_eq32 = Phi @ (P - P @ M.T @ np.linalg.inv(M @ P @ M.T) @ M @ P) @ Phi.T + Q          # (32)
        xh = Phi_star @ xh + (Delta * y[t]).ravel()                      # (21)
        pred.append(xh[:2].copy())
        covs.append(P_next[:2, :2] - Q[:2, :2])
        riccati.append(np.max(np.abs(P_next - P_eq32)))
        P = P_next
    return np.array(pred), np.array(covs), max(riccati)


@pytest.mark.parametrize("seed,bvar", [(0, 1e-4), (1, 1e-6), (2, 1e-2)])
def test_P006_theorem3_recursion_matches_engine_filter(seed, bvar):
    """P006 (21), (28)-(30), (32) with the noise-as-state mapping reproduce the engine's filtered alpha, beta and filtered
    covariance (K2). The engine's use of a measurement variance in the observation equation is the standard equivalent
    of P006's noise state, not a P006 claim; this test is what shows the two coincide."""
    log_a, log_b, _ = planted_pair(seed=seed)
    h = 250
    x, prior, fit = engine_setup(log_a, log_b, h, bvar)
    Q, so2 = own_model(fit["params"], bvar)
    st = K.filter_states(log_a, x, bvar, fit["params"], prior)
    pred, covs, ric = p006_recursion(log_a, x, prior, (1.0, 1.0), Q[0, 0], bvar, so2)
    assert _close(st["alpha_filtered"], pred[:, 0]) and _close(st["beta_filtered"], pred[:, 1])
    for i, j in ((0, 0), (0, 1), (1, 1)):
        assert _close(st["state_cov"][i, j], covs[:, i, j], rtol=1e-9, atol=1e-14), (i, j)
    assert ric <= 1e-10 * max(1.0, float(np.max(np.abs(covs)))), "(30) and the nonlinear form (32) disagree"


# --------------------------------------------------------------------------------------------------------- R1 / K2
@pytest.mark.parametrize("seed,bvar,level", [(0, 1e-4, 0.0), (1, 1e-8, 0.0), (2, 1e-2, 0.0), (3, 1e-4, 3.403)])
def test_R1_filter_matches_own_numpy_recursion(seed, bvar, level):
    log_a, log_b, _ = planted_pair(seed=seed, level=level)
    h = 250
    x, prior, fit = engine_setup(log_a, log_b, h, bvar)
    Q, so2 = own_model(fit["params"], bvar)
    st = K.filter_states(log_a, x, bvar, fit["params"], prior)
    r = own_filter(log_a, x, prior, np.eye(2), Q, so2)
    assert _close(st["alpha_filtered"], r["af"][:, 0]) and _close(st["beta_filtered"], r["af"][:, 1])
    for i, j in ((0, 0), (0, 1), (1, 0), (1, 1)):
        assert _close(st["state_cov"][i, j], r["Pf"][:, i, j], rtol=1e-9, atol=1e-14), (i, j)
    assert _close(st["forecast_error"], r["v"], atol=1e-12)
    assert _close(st["forecast_error_var"], r["F"], rtol=1e-10, atol=0.0)
    assert _close(st["std_forecast_error"], r["v"] / np.sqrt(r["F"]), atol=1e-10)


def test_R1_run_end_to_end_matches_own_pipeline():
    """``run`` reproduced from raw closes: own centre, own lstsq prior, own filter at the engine's REPORTED variances;
    covers the columns, the sd columns, the innovations and the reported loglik (own likelihood on the training window)."""
    panel = synthetic_panel(seed=11, n_assets=2, n_sessions=420, pairs=1)
    res = K.run(panel, _p(train_fraction=0.6), 0, CostAssumptions())
    fit, hp, inv = res.artifacts["fit"], res.artifacts["hedge_paths"], res.artifacts["innovations"]
    la = np.log(panel.close["SYN01"].to_numpy(float))
    lb = np.log(panel.close["SYN02"].to_numpy(float))
    n, h = len(la), int(len(la) * 0.6)
    assert (fit["train_sessions"], fit["total_sessions"]) == (h, n)
    centre = float(np.mean(lb[:h]))
    assert fit["regressor_centre_log_b"] == pytest.approx(centre, rel=1e-13)
    x = lb - centre
    prior = own_ols_prior(la[:h], x[:h])
    assert (fit["prior_mean_alpha"], fit["prior_mean_beta"]) == pytest.approx(prior, rel=1e-8, abs=1e-12)
    Q = np.diag([fit["sigma_alpha2"], BVAR])
    r = own_filter(la, x, prior, np.eye(2), Q, fit["sigma_obs2"])
    assert _close(hp["beta_filtered"].to_numpy(), r["af"][:, 1], rtol=1e-8, atol=1e-11)
    assert _close(hp["alpha_filtered"].to_numpy(), r["af"][:, 0], rtol=1e-8, atol=1e-11)
    assert _close(hp["beta_filtered_sd"].to_numpy(), np.sqrt(r["Pf"][:, 1, 1]), rtol=1e-8, atol=1e-12)
    xs, Ps = own_rts(r, Q)
    assert _close(hp["beta_smoothed"].to_numpy(), xs[:, 1], rtol=1e-8, atol=1e-10)
    assert _close(hp["beta_smoothed_sd"].to_numpy(), np.sqrt(Ps[:, 1, 1]), rtol=1e-7, atol=1e-10)
    assert _close(inv["std_forecast_error"].to_numpy(), r["v"] / np.sqrt(r["F"]), atol=1e-9)
    # summary headline fields are the own FILTERED path (not the smoothed one) and the own extrema
    bf = r["af"][:, 1]
    assert res.summary["beta_first"] == pytest.approx(bf[0], abs=1e-10) and abs(bf[0] - xs[0, 1]) > 1e-6
    assert res.summary["beta_last"] == pytest.approx(bf[-1], abs=1e-10)
    assert (res.summary["beta_min"], res.summary["beta_max"]) == pytest.approx((bf.min(), bf.max()), abs=1e-10)
    assert res.summary["beta_range"] == pytest.approx(bf.max() - bf.min(), abs=1e-10)
    assert res.summary["beta_last_sd"] == pytest.approx(math.sqrt(r["Pf"][-1, 1, 1]), rel=1e-8)
    # the reported loglik is the TRAINING-window likelihood at the reported parameters (own decomposition)
    ll_train = own_filter(la[:h], x[:h], prior, np.eye(2), Q, fit["sigma_obs2"])["ll"]
    assert res.summary["loglik"] == pytest.approx(ll_train, rel=1e-9)
    # innovation diagnostics from the own standardised errors (test window, ddof 1)
    z = (r["v"] / np.sqrt(r["F"]))[h:]
    assert res.summary["innovation_sd_test"] == pytest.approx(float(np.std(z, ddof=1)), rel=1e-8)
    assert res.summary["innovation_acf1_test"] == pytest.approx(float(np.corrcoef(z[:-1], z[1:])[0, 1]), abs=1e-8)


def test_R1_near_deterministic_pair_matches_own_recursion_and_guard_disclosure():
    """The engine's guard comment claims a hand recursion agrees with statsmodels to 6.4e-13 at sigma_obs = 1e-8 while the
    covariance eigenvalue is ~-2.6e-17. Check the agreement against the own recursion, and that ``run`` refuses."""
    rng = np.random.default_rng(3)
    n, h = 300, 150
    log_b = np.cumsum(rng.normal(0, 0.02, n))
    log_a = 0.7 * log_b + 0.1
    x = log_b - log_b[:h].mean()
    prior = own_ols_prior(log_a[:h], x[:h])
    params = np.array([math.log(1e-8), math.log(1e-6)])
    Q, so2 = own_model(params)
    st = K.filter_states(log_a, x, BVAR, params, prior)
    r = own_filter(log_a, x, prior, np.eye(2), Q, so2)
    diff = float(np.max(np.abs(st["beta_filtered"] - r["af"][:, 1])))
    assert diff < 1e-9, f"beta_filtered vs own recursion at sigma_obs=1e-8: {diff:.3e}"
    # Disclosure pin (measured): the guard's refusal needs sigma_obs at its 1e-8 bound, but on an exactly deterministic
    # pair the MLE lands at sigma_obs^2 ~ 9.6e-15 (above the 1e-16 bound), the minimum eigenvalue is ~8e-15 > 0, and
    # ``run`` does NOT refuse: it returns a path whose sd comes from a degenerate covariance.
    res = K.run(panel_from_logs(log_a, log_b), _p(min_obs=40), 0, CostAssumptions())
    assert 1e-15 < res.summary["sigma_obs2"] < 1e-13 and res.summary["filter_cov_min_eigenvalue"] > 0


# --------------------------------------------------------------------------------------------------------- R2 / K3
def test_R2_loglik_equals_own_prediction_error_decomposition():
    log_a, log_b, _ = planted_pair(seed=4)
    h = 250
    x, prior, fit = engine_setup(log_a, log_b, h)
    mod = K.TVPHedge(log_a[:h], x[:h], BVAR, prior)
    pts = [fit["params"], fit["params"] + [1.0, 0.0], fit["params"] + [-0.7, 3.0], fit["params"] + [0.4, -8.0],
           np.array([math.log(3e-3), math.log(1e-2)]), np.array([math.log(1e-1), math.log(1e3)])]
    for p in pts:
        Q, so2 = own_model(p)
        ref = own_filter(log_a[:h], x[:h], prior, np.eye(2), Q, so2)["ll"]
        assert mod.loglike(np.asarray(p, float)) == pytest.approx(ref, rel=1e-9), p
        assert own_loglik_batch(log_a[:h], x[:h], prior, np.eye(2), [p[0]], [p[1]])[0] == pytest.approx(ref, rel=1e-12)
    assert fit["loglik"] == pytest.approx(own_filter(log_a[:h], x[:h], prior, np.eye(2), *own_model(fit["params"]))["ll"],
                                          rel=1e-9)
    # a non-finite parameter returns -inf, never NaN
    assert mod.loglike(np.array([np.nan, 0.0])) == -np.inf and mod.loglike(np.array([0.0, np.inf])) == -np.inf


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_R2_mle_is_at_least_as_good_as_dense_grid_and_local_refinement(seed):
    """Dense own grid over (log sigma_obs, log q) (61 x 91 points, log-spacing 0.06 and 0.15), then an own Nelder-Mead
    refinement of the OWN likelihood from the grid optimum. The engine's likelihood (evaluated with the own recursion)
    must be at least the grid maximum, and within 1e-3 nats of the refined optimum."""
    log_a, log_b, _ = planted_pair(seed=seed)
    h = 250
    x, prior, fit = engine_setup(log_a, log_b, h)
    so_g = np.linspace(math.log(1e-4), math.log(1e-1), 61)
    lq_g = np.linspace(math.log(1e-12), math.log(1e4), 91)
    S, L = np.meshgrid(so_g, lq_g, indexing="ij")
    ll = own_loglik_batch(log_a[:h], x[:h], prior, np.eye(2), S.ravel(), L.ravel()).reshape(S.shape)
    i, j = np.unravel_index(int(np.argmax(ll)), ll.shape)
    ref = minimize(lambda p: -own_loglik_batch(log_a[:h], x[:h], prior, np.eye(2), [p[0]], [p[1]])[0],
                   [so_g[i], lq_g[j]], method="Nelder-Mead", options={"xatol": 1e-8, "fatol": 1e-12, "maxiter": 2000})
    eng = own_loglik_batch(log_a[:h], x[:h], prior, np.eye(2), [fit["params"][0]], [fit["params"][1]])[0]
    assert eng >= float(ll.max()), f"engine {eng:.6f} below the grid maximum {ll.max():.6f}"
    assert eng >= -ref.fun - 1e-3, f"engine {eng:.6f} is {-ref.fun - eng:.3e} nats below the refined optimum {-ref.fun:.6f}"
    # Not ``fit["converged"] is True``: that flag is a statsmodels/scipy L-BFGS report and may change with a library
    # upgrade. What matters is that the reported optimum is stationary for the OWN likelihood (small own gradient).
    own_ll = lambda p: own_loglik_batch(log_a[:h], x[:h], prior, np.eye(2), [p[0]], [p[1]])[0]
    assert float(np.max(np.abs(_own_central_diff(own_ll, fit["params"])))) < 1.0
    # whichever start won is the best of the attempts
    lls = [a["loglik"] for a in fit["attempts"] if a.get("loglik") is not None]
    assert fit["loglik"] == pytest.approx(max(lls), abs=0.0)


def test_R2_boundary_hit_is_flagged_and_interior_is_not():
    """Alpha constant -> the likelihood has no use for sigma_alpha^2: the MLE sits at the q lower bound and must be
    flagged. A visibly time-varying alpha gives an interior optimum and no flag. Own grid confirms both situations."""
    rng = np.random.default_rng(8)
    n, h = 400, 200
    log_b = np.cumsum(rng.normal(0, 0.02, n))
    x = log_b - log_b[:h].mean()
    flat = 0.1 + 0.8 * x + np.random.default_rng(0).normal(0, 0.003, n)   # alpha exactly constant (seed 0: q at bound)
    wander = np.cumsum(rng.normal(0, 0.01, n)) + 0.8 * x + rng.normal(0, 0.003, n)
    for y, expect_bound in ((flat, True), (wander, False)):
        prior = own_ols_prior(y[:h], x[:h])
        fit = K.fit_hyperparameters(y[:h], x[:h], BVAR, prior)
        assert fit["sigma_alpha2_at_bound"] is expect_bound, (fit["q"], fit["bound_note"])
        assert ("NOT identified" in fit["bound_note"]) is expect_bound
        lq_g = np.linspace(math.log(1e-12), math.log(1e4), 141)
        ll = own_loglik_batch(y[:h], x[:h], prior, np.eye(2), np.full(141, 0.5 * math.log(fit["sigma_obs2"])), lq_g)
        best_lq = lq_g[int(np.argmax(ll))]
        assert bool(best_lq <= math.log(1e-12) + math.log(10.0)) is expect_bound, best_lq
        # the same flag reaches the summary and the fit artifact through ``run`` (log A = y, log B recovered from x)
        res = K.run(panel_from_logs(y, log_b), _p(min_obs=40), 0, CostAssumptions())
        assert res.summary["sigma_alpha2_at_bound"] is expect_bound
        assert res.artifacts["fit"]["sigma_alpha2_at_bound"] is expect_bound


# --------------------------------------------------------------------------------------------------------- R3 / K4
@pytest.mark.parametrize("seed,bvar", [(0, 1e-4), (5, 1e-3)])
def test_R3_smoother_matches_own_rts(seed, bvar):
    log_a, log_b, _ = planted_pair(seed=seed)
    x, prior, fit = engine_setup(log_a, log_b, 250, bvar)
    Q, so2 = own_model(fit["params"], bvar)
    st = K.filter_states(log_a, x, bvar, fit["params"], prior)
    xs, Ps = own_rts(own_filter(log_a, x, prior, np.eye(2), Q, so2), Q)
    assert _close(st["alpha_smoothed"], xs[:, 0], rtol=1e-9, atol=1e-11)
    assert _close(st["beta_smoothed"], xs[:, 1], rtol=1e-9, atol=1e-11)
    for i, j in ((0, 0), (0, 1), (1, 1)):
        assert _close(st["smoothed_state_cov"][i, j], Ps[:, i, j], rtol=1e-8, atol=1e-13), (i, j)
    # a defining property, checked on the own output too: the smoothed state at the last session is the filtered one
    assert st["beta_smoothed"][-1] == pytest.approx(st["beta_filtered"][-1], abs=1e-12)


# --------------------------------------------------------------------------------------------------------- R4 / K5
def test_R4_run_is_causal_and_training_statistics_ignore_the_test_window():
    panel = synthetic_panel(seed=5, n_assets=2, n_sessions=400, pairs=1)
    n, h, k = len(panel.sessions), 200, 300
    base = K.run(panel, _p(), 0, CostAssumptions())

    def variant(rows_from, scale):
        c = panel.close.copy()
        c.iloc[rows_from:] = c.iloc[rows_from:].to_numpy() * scale[:, None]
        return K.run(ResearchPanel("SYNTHETIC", c, panel.withheld, panel.volume), _p(), 0, CostAssumptions())

    # (a) closes strictly after session k move: everything through k is bit-identical, later rows are not
    later = variant(k + 1, 1.0 + 0.3 * np.sin(np.arange(n - k - 1) / 5.0))
    for col in ("beta_filtered", "alpha_filtered", "beta_filtered_sd", "ols_beta_rolling"):
        a, b = base.artifacts["hedge_paths"][col].to_numpy(), later.artifacts["hedge_paths"][col].to_numpy()
        assert np.array_equal(a[:k + 1], b[:k + 1], equal_nan=True), col
        assert not np.array_equal(a[k + 1:], b[k + 1:], equal_nan=True), col
    for col in ("std_forecast_error", "forecast_error", "forecast_error_var"):
        a, b = base.artifacts["innovations"][col].to_numpy(), later.artifacts["innovations"][col].to_numpy()
        assert np.array_equal(a[:k + 1], b[:k + 1], equal_nan=True), col
    assert not np.array_equal(base.artifacts["hedge_paths"]["beta_smoothed"].to_numpy()[:k],
                              later.artifacts["hedge_paths"]["beta_smoothed"].to_numpy()[:k])
    # (b) closes from the FIRST test session (row h) onward move: the training statistics are bit-identical
    test_pert = variant(h, np.linspace(1.0, 1.6, n - h))
    fa, fb = base.artifacts["fit"], test_pert.artifacts["fit"]
    for key in ("regressor_centre_log_b", "prior_mean_alpha", "prior_mean_beta", "sigma_obs2", "sigma_alpha2", "loglik",
                "q_signal_to_noise"):
        assert fa[key] == fb[key], key
    assert base.summary["ols_beta_train"] == test_pert.summary["ols_beta_train"]
    # (c) non-vacuous boundary: moving the LAST training row does change them
    train_pert = variant(h - 1, np.linspace(1.3, 1.6, n - h + 1))
    assert train_pert.artifacts["fit"]["regressor_centre_log_b"] != fa["regressor_centre_log_b"]


# ------------------------------------------------------------------------------------------------------------- K6
def test_K6_gap_run_equals_own_filter_on_the_longest_run_and_ignores_the_short_side():
    rng = np.random.default_rng(4)
    n = 400
    log_b = np.cumsum(rng.normal(0, 0.02, n))
    log_a = 0.7 * log_b + np.cumsum(rng.normal(0, 0.001, n)) + rng.normal(0, 0.002, n)
    panel = panel_from_logs(log_a, log_b)
    gapped = panel.close.copy()
    gapped.iloc[150:200, :] = np.nan
    pg = ResearchPanel("SYNTHETIC", gapped, pd.DataFrame(False, index=gapped.index, columns=gapped.columns))
    res = K.run(pg, _p(), 0, CostAssumptions())
    hp = res.artifacts["hedge_paths"]
    first, last = 200, 399                                          # the longer side, including its entry close
    assert list(hp.index) == list(panel.sessions[first:last + 1]) and res.summary["sessions_used"] == 200
    la, lb = log_a[first:last + 1], log_b[first:last + 1]
    h = 100
    x = lb - lb[:h].mean()
    prior = own_ols_prior(la[:h], x[:h])
    fit = res.artifacts["fit"]
    r = own_filter(la, x, prior, np.eye(2), np.diag([fit["sigma_alpha2"], BVAR]), fit["sigma_obs2"])
    assert _close(hp["beta_filtered"].to_numpy(), r["af"][:, 1], rtol=1e-8, atol=1e-11)
    # the shorter side (rows 0..149) has no influence at all
    g2 = gapped.copy()
    g2.iloc[:150, :] = g2.iloc[:150, :].to_numpy() * 2.5
    res2 = K.run(ResearchPanel("SYNTHETIC", g2, pg.withheld), _p(), 0, CostAssumptions())
    assert np.array_equal(res2.artifacts["hedge_paths"]["beta_filtered"].to_numpy(), hp["beta_filtered"].to_numpy())
    assert res2.artifacts["fit"]["loglik"] == fit["loglik"]
    # the reported windows are those of the longer run (rows 200..399), not the first block (rows 0..149)
    assert fit["train_first_session"] == panel.sessions[200].isoformat()
    assert fit["test_last_session"] == panel.sessions[399].isoformat() == res.summary["test_last_session"]
    assert fit["train_last_session"] == panel.sessions[299].isoformat()


# --------------------------------------------------------------------------------------------------------- R5 / K7
def _own_central_diff(fun, p, eps=1e-5):
    """Richardson-extrapolated central difference of the OWN log-likelihood (error O(eps^4))."""
    g = np.zeros(2)
    for i in range(2):
        d = np.zeros(2)
        d[i] = eps
        g[i] = (8 * (fun(p + d) - fun(p - d)) - (fun(p + 2 * d) - fun(p - 2 * d))) / (12 * eps)
    return g


def test_R5_score_and_complex_step_gradient_match_own_finite_difference():
    log_a, log_b, _ = planted_pair(seed=0)
    h = 250
    x, prior, fit = engine_setup(log_a, log_b, h)
    mod = K.TVPHedge(log_a[:h], x[:h], BVAR, prior)

    def own_ll(p):
        return own_loglik_batch(log_a[:h], x[:h], prior, np.eye(2), [p[0]], [p[1]])[0]

    worst = 0.0
    for off in ([-1, 0], [0, 2], [1, -3], [-0.5, 1.5], [0.3, -6]):
        p = fit["params"] + np.array(off, float)
        ref = _own_central_diff(own_ll, p)
        cs = np.asarray(approx_fprime_cs(p, mod.loglike))
        sc = np.asarray(mod.score(p))
        assert np.all(np.abs(ref) > 1.0), "the point must be steep in both coordinates"
        rel = float(np.max(np.abs(cs - ref) / np.abs(ref)))
        worst = max(worst, rel)
        assert rel < 1e-5, (off, cs, ref)
        assert np.max(np.abs(sc - cs) / np.abs(cs)) < 1e-9
    # at the engine's own optimum the own gradient is small relative to the off-optimum values above
    g_opt = _own_central_diff(own_ll, fit["params"])
    assert float(np.max(np.abs(g_opt))) < 1.0, g_opt


def test_R7_docstring_gradient_numbers_on_the_existing_fixture():
    """The docstring quotes a complex-step gradient of 403.465086 against a central difference of 403.465083 at an
    off-optimum point on a training window. Reproduced on the shipped fixture (planted_pair seed 0, h = 250, start
    q = 1e-6, trial = optimum - [1, 0]); the reference is the OWN Richardson difference."""
    log_a, log_b, _ = planted_pair(seed=0)
    h = 250
    x = log_b - float(np.mean(log_b[:h]))
    prior = (float(np.mean(log_a[:h] - np.polyfit(x[:h], log_a[:h], 1)[0] * x[:h])), float(np.polyfit(x[:h], log_a[:h], 1)[0]))
    mod = K.TVPHedge(log_a[:h], x[:h], BVAR, prior)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = mod.fit(start_params=np.array([mod.start_params[0], math.log(1e-6)]), disp=False, maxiter=500, method="lbfgs")
    trial = np.asarray(res.params) - np.array([1.0, 0.0])
    cs = float(np.asarray(approx_fprime_cs(trial, mod.loglike))[0])
    ref = float(_own_central_diff(lambda p: own_loglik_batch(log_a[:h], x[:h], prior, np.eye(2), [p[0]], [p[1]])[0], trial)[0])
    assert cs == pytest.approx(ref, rel=1e-6)
    # NOT REPRODUCIBLE AS STATED: the docstring's 403.465086 does not occur on this fixture; measured 872.5236 (the own
    # difference agrees with it to 1e-6 relative, so the claim "complex-step == central difference" holds, the quoted
    # number belongs to a fixture that is not recorded).
    # (the measured value, ~872.52 at the time of writing, is recorded in VERIFIER_LOG.md and deliberately not asserted)


# ------------------------------------------------------------------------------------------------------------- R6
def test_R6_constant_beta_known_variances_filter_is_calibrated():
    """Statistical calibration, reported separately from the arithmetic tests. Criteria declared BEFORE running (seed
    20261028, 1000 replicates, n = 300 sessions): data are drawn from exactly the model the engine assumes with
    beta constant (beta_rw_var = 1e-12), alpha a random walk of known variance, known sigma_obs, and a true
    (alpha_0, beta) drawn from the N(m, I) prior the engine is given. Then (1) the +/-1.96 sd coverage of beta at
    t = 59, 149, 299 lies within 3 Monte-Carlo s.e. of 95% (s.e. = sqrt(.95 * .05 / 1000) = 0.0069); (2) the mean
    reported sd over the RMSE lies in [0.95, 1.05]; (3) the RMSE shrinks with t (convergence). The measured values
    are in VERIFIER_LOG.md."""
    N, n = 1000, 300
    rng = np.random.default_rng(20261028)
    sa, so, bvar = 2e-3, 3e-3, 1e-12
    m = (0.2, 0.8)
    x = np.cumsum(rng.normal(0, 0.019, n))
    x -= x.mean()
    params = np.array([math.log(so), math.log(sa ** 2 / so ** 2)])
    ts = (59, 149, 299)
    hit = dict.fromkeys(ts, 0)
    sds = {t: [] for t in ts}
    err = {t: [] for t in ts}
    for _ in range(N):
        a0, b = m[0] + rng.normal(), m[1] + rng.normal()
        u = rng.normal(0, sa, n)
        u[0] = 0.0                                                   # a_{0|-1} is the prior draw itself
        y = a0 + np.cumsum(u) + b * x + rng.normal(0, so, n)
        st = K.filter_states(y, x, bvar, params, m)
        sd = np.sqrt(st["state_cov"][1, 1])
        for t in ts:
            hit[t] += abs(st["beta_filtered"][t] - b) <= 1.96 * sd[t]
            sds[t].append(sd[t])
            err[t].append(st["beta_filtered"][t] - b)
    se = math.sqrt(0.95 * 0.05 / N)
    rmse = {t: math.sqrt(float(np.mean(np.square(err[t])))) for t in ts}
    for t in ts:
        assert abs(hit[t] / N - 0.95) <= 3 * se, f"t={t}: coverage {hit[t] / N:.4f}"
        assert 0.95 <= float(np.mean(sds[t])) / rmse[t] <= 1.05, (t, float(np.mean(sds[t])), rmse[t])
    assert rmse[299] < rmse[149] < rmse[59]


# ------------------------------------------------------------------------------------------------------------- R7
def test_R7_filter_coverage_scope_numbers_measured_not_reproducible_as_stated():
    """FILTER_COVERAGE_SCOPE quotes 94.59% / 78.74% coverage, sd 0.0271 and sd/RMSE 1.088 -> 0.132 over 200 replicates
    with no seed, generator or sample length recorded anywhere (git log -S, tests, docs and the handoff were searched).
    So the exact numbers are NOT REPRODUCIBLE AS STATED. This test runs the closest declared procedure (mean-zero planted
    pair of the shipped test, n = 500, train 250, engine centre / prior / MLE, 60 replicates, sessions 60..499 counted)
    and checks the QUALITATIVE claim with criteria declared before the final run: constant-beta coverage in [93, 97]%,
    step coverage in [70, 85]%, mean sd equal across scenarios (within 1%), sd/RMSE in [1.0, 1.2] when constant and
    < 0.2 under the step, and the step-scenario innovation sd (test window) well above 1."""
    out = {}
    for name, betas in (("const", (0.8, 0.8)), ("step", (0.5, 1.5))):
        cov, sds, se, isd = [], [], [], []
        for i in range(60):
            la, lb, beta = planted_pair(betas=betas, seed=5000 + i)
            x, prior, fit = engine_setup(la, lb, 250)
            st = K.filter_states(la, x, BVAR, fit["params"], prior)
            sd = np.sqrt(st["state_cov"][1, 1])
            cov.append(np.abs(st["beta_filtered"] - beta)[60:] <= 1.96 * sd[60:])
            sds.append(sd[60:])
            se.append((st["beta_filtered"] - beta)[60:] ** 2)
            isd.append(float(np.std(st["std_forecast_error"][250:], ddof=1)))
        out[name] = (float(np.mean(cov)), float(np.mean(sds)), math.sqrt(float(np.mean(se))), float(np.median(isd)))
    (c0, s0, r0, i0), (c1, s1, r1, i1) = out["const"], out["step"]
    assert 0.93 <= c0 <= 0.97 and 0.70 <= c1 <= 0.85, out
    assert abs(s0 / s1 - 1.0) < 0.01, out
    assert 1.0 <= s0 / r0 <= 1.2 and s1 / r1 < 0.2, out
    assert i1 > 2.0 > i0 or i1 > 3 * i0, out
    # T-018 Item 1 (moved pin): the unreproduced decimals are removed and the text says so; the same scope text the
    # summary and the limitation reference is still the one shipped.
    assert "94.59" not in K.FILTER_COVERAGE_SCOPE and "not reproducible as stated" in K.FILTER_COVERAGE_SCOPE
    s = K.run(synthetic_panel(seed=6, n_assets=2, n_sessions=300, pairs=1), _p(), 0, CostAssumptions()).summary
    assert "94.6" not in s["stability"] and "filter_coverage_scope" in s["stability"]


def test_R7_centring_cost_is_real_but_the_stated_numbers_are_not_reproducible():
    """CENTRING_SCOPE: planted 0.5 -> 1.5 step at log B ~ 3.403, 5 seeds; centred median RMSE 1.81 / range 10.4, uncentred
    0.265 / 1.22, sigma_alpha^2 3.7e-15 (uncentred) vs 4.9e-7 (centred). The generator is not recorded, so the numbers
    are NOT REPRODUCIBLE AS STATED; this checks the stated qualitative result with criteria declared before running:
    on seeds 0..4 of the shipped planted_pair shifted to level 3.403, the centred path's median RMSE is at least 5 times
    the uncentred one's, the centred median range exceeds 5 and the uncentred one is below 2, and the uncentred
    sigma_alpha^2 is pinned at its lower bound (< 1e-13) while the centred one is not (> 1e-9)."""
    rows = {True: [], False: []}
    for s in range(5):
        la, lb, beta = planted_pair(seed=s, level=3.403)
        for centred in (True, False):
            x = lb - (float(np.mean(lb[:250])) if centred else 0.0)
            prior = own_ols_prior(la[:250], x[:250])
            fit = K.fit_hyperparameters(la[:250], x[:250], BVAR, prior)
            b = K.filter_states(la, x, BVAR, fit["params"], prior)["beta_filtered"]
            rows[centred].append((math.sqrt(float(np.mean((b - beta) ** 2))), float(np.ptp(b)), fit["sigma_alpha2"]))
    med = {c: np.median(np.array(v), axis=0) for c, v in rows.items()}
    assert med[True][0] >= 5 * med[False][0], med
    assert med[True][1] > 5 and med[False][1] < 2, med
    assert med[False][2] < 1e-13 and med[True][2] > 1e-9, med


# ------------------------------------------------------------------------------------------------------------- R8
def test_R8_beta_is_a_scale_free_elasticity_and_loglik_is_in_nats():
    """Rescaling a price (a change of currency unit) moves alpha and the centre only: beta, its sd and the likelihood are
    unchanged. loglik is a log-density of log A (nats): it equals the own sum of -0.5[log 2pi + log F + v^2/F]."""
    panel = synthetic_panel(seed=6, n_assets=2, n_sessions=400, pairs=1)
    base = K.run(panel, _p(), 0, CostAssumptions())
    c = panel.close.copy()
    c["SYN01"] *= 3.0
    c["SYN02"] *= 7.0
    scaled = K.run(ResearchPanel("SYNTHETIC", c, panel.withheld, panel.volume), _p(), 0, CostAssumptions())
    for col in ("beta_filtered", "beta_smoothed", "beta_filtered_sd", "ols_beta_rolling"):
        assert _close(base.artifacts["hedge_paths"][col].to_numpy(), scaled.artifacts["hedge_paths"][col].to_numpy(),
                      rtol=1e-5, atol=1e-6), col
    assert scaled.summary["loglik"] == pytest.approx(base.summary["loglik"], rel=1e-7)
    assert scaled.artifacts["fit"]["regressor_centre_log_b"] == pytest.approx(
        base.artifacts["fit"]["regressor_centre_log_b"] + math.log(7.0), abs=1e-12)
    assert scaled.artifacts["hedge_paths"]["alpha_filtered"].iloc[-1] != pytest.approx(
        base.artifacts["hedge_paths"]["alpha_filtered"].iloc[-1], abs=0.1)      # alpha is the level-carrying one


def test_R8_scale_invariance_is_exact_at_fixed_parameters():
    """The end-to-end scale test above needs rtol 1e-5 because the L-BFGS optimum moves by ~3e-7 when every input is
    shifted by a constant (optimiser tolerance, not model dependence). At FIXED parameters the invariance is exact:
    beta, its sd and the likelihood are unchanged to 1e-9 when log A and log B are shifted by log 3 and log 7."""
    log_a, log_b, _ = planted_pair(seed=2)
    h = 250
    x, prior, fit = engine_setup(log_a, log_b, h)
    base = K.filter_states(log_a, x, BVAR, fit["params"], prior)
    la2, lb2 = log_a + math.log(3.0), log_b + math.log(7.0)
    x2 = lb2 - float(np.mean(lb2[:h]))
    prior2 = own_ols_prior(la2[:h], x2[:h])
    moved = K.filter_states(la2, x2, BVAR, fit["params"], prior2)
    assert _close(base["beta_filtered"], moved["beta_filtered"], rtol=1e-9, atol=1e-11)
    assert _close(base["state_cov"][1, 1], moved["state_cov"][1, 1], rtol=1e-9, atol=1e-14)
    ll = lambda y, xx, pr: own_filter(y[:h], xx[:h], pr, np.eye(2), *own_model(fit["params"]))["ll"]
    assert ll(la2, x2, prior2) == pytest.approx(ll(log_a, x, prior), rel=1e-9)


def test_R8_summary_keys_do_not_mix_filtered_and_smoothed_and_loglik_is_training_only():
    panel = synthetic_panel(seed=6, n_assets=2, n_sessions=400, pairs=1)
    res = K.run(panel, _p(), 0, CostAssumptions())
    s, hp = res.summary, res.artifacts["hedge_paths"]
    bf, bs = hp["beta_filtered"].to_numpy(), hp["beta_smoothed"].to_numpy()
    assert (s["beta_first"], s["beta_last"], s["beta_min"], s["beta_max"]) == (bf[0], bf[-1], bf.min(), bf.max())
    assert s["beta_range"] == pytest.approx(bf.max() - bf.min(), abs=1e-15)
    assert s["beta_last_smoothed"] == bs[-1] and s["beta_smoothed_is_retrospective"] is True
    assert not np.allclose(bf[:-1], bs[:-1])                         # the two columns really are different objects
    assert s["beta_last_sd"] == hp["beta_filtered_sd"].iloc[-1] and s["beta_sd_mean"] == pytest.approx(
        hp["beta_filtered_sd"].mean())
    # ``loglik`` is the TRAINING-window likelihood, not a full-window one. T-018 Item 2 adds the label; the value is
    # unchanged and is checked against the own decomposition below.
    fit = res.artifacts["fit"]
    assert "training window" in s["loglik_scope"].lower() and s["loglik_scope"] == fit["loglik_scope"]
    la = np.log(panel.close["SYN01"].to_numpy(float))
    lb = np.log(panel.close["SYN02"].to_numpy(float))
    h = fit["train_sessions"]
    x = lb - fit["regressor_centre_log_b"]
    Q = np.diag([fit["sigma_alpha2"], BVAR])
    prior = (fit["prior_mean_alpha"], fit["prior_mean_beta"])
    full = own_filter(la, x, prior, np.eye(2), Q, fit["sigma_obs2"])["ll"]
    train = own_filter(la[:h], x[:h], prior, np.eye(2), Q, fit["sigma_obs2"])["ll"]
    assert s["loglik"] == pytest.approx(train, rel=1e-9) and abs(full - s["loglik"]) > 100.0


# ------------------------------------------------------------------------------------------------------------ extra
def test_rolling_ols_reference_matches_own_least_squares():
    log_a, log_b, _ = planted_pair(seed=7)
    x = log_b - log_b[:250].mean()
    w = 60
    got = K.rolling_ols_beta(log_a, x, w)
    assert np.isnan(got[:w - 1]).all() and np.isfinite(got[w - 1:]).all()
    for t in (w - 1, 100, 250, 499):
        own = own_ols_prior(log_a[t - w + 1:t + 1], x[t - w + 1:t + 1])[1]
        assert got[t] == pytest.approx(own, rel=1e-9)


# ------------------------------------------------------------------------------- T-018 labelling / degeneracy repair
# The figures T-013 could not reproduce from any recorded procedure (CONFORMANCE_RECORDS K8, VERIFIER_LOG R7). They
# must not survive in the text a user reads.
_UNREPRODUCED = ("403.465086", "403.465083", "94.59", "78.74", "65.02", "81.47", "0.0271", "0.0249", "0.2051",
                 "1.088", "0.132", "5.52", "1.54-12.46", "0.63-1.08", "0.0248", "95.37", "77.99", "1.81", "10.4",
                 "6.18", "30.4", "0.265", "1.22", "3.7e-15", "4.9e-7", "3.403", "4.03e2", "5e-15", "3.1e-6",
                 "872.5236", "6.4e-13", "2.6e-17")


def test_T018_item1_unreproduced_figures_are_removed_and_qualified():
    s = K.run(synthetic_panel(seed=6, n_assets=2, n_sessions=300, pairs=1), _p(), 0, CostAssumptions()).summary
    texts = {"module docstring": K.__doc__, "filter_coverage_scope": K.FILTER_COVERAGE_SCOPE,
             "centring_scope": K.CENTRING_SCOPE, "limitations": "\n".join(K.SPEC.limitations),
             "stability": s["stability"]}
    for name, text in texts.items():
        for fig in _UNREPRODUCED:
            assert fig not in text, (name, fig)
    # the qualification is present, not just the deletion: an unrecorded generator and an explicit non-reproduction
    assert "not reproducible as stated" in K.FILTER_COVERAGE_SCOPE
    assert "not reproducible as stated" in K.CENTRING_SCOPE
    assert "unrecorded" in K.__doc__


def test_T018_item2_loglik_keeps_its_value_and_gains_a_training_window_label():
    panel = synthetic_panel(seed=6, n_assets=2, n_sessions=400, pairs=1)
    res = K.run(panel, _p(), 0, CostAssumptions())
    s, fit = res.summary, res.artifacts["fit"]
    assert "loglik" in s and "loglik" in fit                      # the key is NOT renamed
    assert "training window" in s["loglik_scope"].lower() and s["loglik_scope"] == fit["loglik_scope"]
    la = np.log(panel.close["SYN01"].to_numpy(float))
    lb = np.log(panel.close["SYN02"].to_numpy(float))
    h = fit["train_sessions"]
    x = lb - fit["regressor_centre_log_b"]
    Q = np.diag([fit["sigma_alpha2"], BVAR])
    prior = (fit["prior_mean_alpha"], fit["prior_mean_beta"])
    train = own_filter(la[:h], x[:h], prior, np.eye(2), Q, fit["sigma_obs2"])["ll"]
    full = own_filter(la, x, prior, np.eye(2), Q, fit["sigma_obs2"])["ll"]
    assert s["loglik"] == pytest.approx(train, rel=1e-9) and abs(full - s["loglik"]) > 100.0


def test_T018_item3_prior_reuse_is_disclosed():
    doc = K.__doc__
    assert "in-sample twice" in doc and "prior" in doc.lower() and "no test-window" in doc.lower()
    lims = " ".join(K.SPEC.limitations).lower()
    assert "prior" in lims and "training window" in lims and "test-window" in lims


def test_T018_item4_deterministic_pair_is_flagged_and_still_reports_the_exact_ratio():
    rng = np.random.default_rng(3)
    n = 300
    log_b = np.cumsum(rng.normal(0, 0.02, n))
    log_a = 0.7 * log_b + 0.1                                     # exactly affine: no observation noise at all
    res = K.run(panel_from_logs(log_a, log_b), _p(min_obs=40), 0, CostAssumptions())
    s, fit = res.summary, res.artifacts["fit"]
    assert s["observation_noise_degenerate"] is True and fit["observation_noise_degenerate"] is True
    assert isinstance(s["degenerate_note"], str) and "bound-limited" in s["degenerate_note"]
    assert s["degenerate_note"] == fit["degenerate_note"]
    # the ratio is exactly identified and the interval is finite: flagging is not a refusal
    assert s["beta_last"] == pytest.approx(0.7, abs=1e-9)
    assert s["beta_last_sd"] > 0 and np.isfinite(s["beta_last_sd"])
    # the criterion is the float64 floor of the training residual, not an absolute variance floor
    h = fit["train_sessions"]
    x = log_b - fit["regressor_centre_log_b"]
    resid = log_a[:h] - (fit["prior_mean_alpha"] + fit["prior_mean_beta"] * x[:h])
    scale = max(1.0, float(np.max(np.abs(log_a[:h]))), float(np.max(np.abs(x[:h]))))
    assert float(np.sqrt(np.mean(resid ** 2))) <= 1e3 * np.finfo(float).eps * scale


def test_T018_item4_duplicate_and_flat_a_pairs_are_flagged_and_keep_their_ratios():
    rng = np.random.default_rng(3)
    n = 300
    log_b = np.cumsum(rng.normal(0, 0.02, n))
    # a duplicate series is the float-level determinism the sigma_obs2 bound can miss (A flat measured 1.04e-7 above
    # the 1e-7 bound threshold), so the data-level criterion has to carry it as well
    for log_a, expected_beta in ((log_b.copy(), 1.0), (np.zeros(n), 0.0)):
        res = K.run(panel_from_logs(log_a, log_b), _p(min_obs=40), 0, CostAssumptions())
        assert res.summary["observation_noise_degenerate"] is True, expected_beta
        assert res.summary["beta_last"] == pytest.approx(expected_beta, abs=1e-9)


def test_T018_item4_near_deterministic_pair_is_flagged():
    rng = np.random.default_rng(3)
    n = 300
    log_b = np.cumsum(rng.normal(0, 0.02, n))
    log_a = 0.7 * log_b + 0.1 + np.random.default_rng(1).normal(0, 1e-9, n)
    res = K.run(panel_from_logs(log_a, log_b), _p(min_obs=40), 0, CostAssumptions())
    assert res.summary["observation_noise_degenerate"] is True
    assert res.summary["beta_last"] == pytest.approx(0.7, abs=1e-5)


def test_T018_item4_a_legitimate_low_noise_pair_is_not_flagged():
    """The reason the proposal's example absolute sigma_obs^2 < 1e-10 floor was rejected: this genuine planted pair
    estimates sigma_obs^2 ~ 6e-11 with an interior, meaningful interval (beta sd ~ 1.5e-2). An absolute variance
    floor would call it degenerate."""
    log_a, log_b, _ = planted_pair(sig_eps=2e-5)
    s = K.run(panel_from_logs(log_a, log_b), _p(min_obs=40), 0, CostAssumptions()).summary
    assert s["sigma_obs2"] < 1e-10
    assert s["sigma_obs2_at_bound"] is False
    assert s["observation_noise_degenerate"] is False
    assert s["beta_last_sd"] > 1e-3
