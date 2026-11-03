"""Independent verification of ``almgren-chriss/2`` (``egxlab.quant.execution``), task T-033 (domain tests updated in T-036).

SOURCE PINS
  * P024 Almgren & Chriss (2000), "Optimal Execution of Portfolio Transactions": LINK-ONLY in the paper library
    (no PDF on disk, no hash). Paper conformance (equation and page numbers) is UNRESOLVED. Everything below is checked
    against oracles DERIVED HERE from the impact laws the module states in its docstring. The sinh closed form and
    ``cosh(k~ tau) = 1 + k~^2 tau^2/2`` with ``k~^2 = lam sigma^2 / eta~``, ``eta~ = eta (1 - gamma tau/(2 eta))`` are
    derived below and recorded as the standard AC form, NOT pinned to a paper page.
  * P037 (on disk) is a trading-cost paper, not an AC source, and the engine does not use it: not pinned.

DERIVATION (the oracle; no engine function is used to produce an expected value)
  C = X S0 - sum_k n_k S~_k is AFFINE in the shocks: C = c0 + sum_j w_j xi_j, w_j = -sigma sqrt(tau) x_j (j = 1..N-1).
  So E[C] = C(xi = 0) and Var[C] = sum_j (C(e_j) - C(0))^2 EXACTLY; ``shortfall`` below evaluates the price recursion
  literally, so the moments are obtained without the module's closed formulas. Minimising J = E + lam V over x_1..x_{N-1}
  gives etaT (2 x_j - x_{j-1} - x_{j+1}) + lam sigma^2 tau x_j = 0, etaT = eta/tau - gamma/2 = eta~/tau: a tridiagonal
  linear system (``qp_schedule``). Domain: convex iff etaT > 0; its solution is the sinh form with
  cosh(theta) = 1 + lam sigma^2 tau / (2 etaT).

CLAIM -> TEST
  C1 expected cost and variance of arbitrary schedules ...... test_moments_equal_the_affine_evaluation_of_the_price_model
  C2 hand cases N = 1, 2, 3 ................................. test_hand_cases_n1_n2_n3
  C3 Monte Carlo of the price process (declared band) ....... test_independent_monte_carlo_agrees_within_the_declared_band
  C4 exact discrete optimum = own tridiagonal solve ......... test_exact_discrete_schedule_equals_the_independent_qp_solution
  C5 optimality (FOC, Hessian, perturbations), AC kappa~ .... test_qp_solution_is_a_strict_minimum_and_matches_the_ac_kappa_tilde
  C6 reported schedule = continuous sinh (declared variant),
     gap and convergence orders ............................. test_reported_schedule_is_the_declared_continuous_variant_with_stated_orders
  C7 limits: lam -> 0, large lam, sigma = 0, gamma = 0, N = 1 . test_limits_*
  C8 frontier monotone and convex ........................... test_frontier_*
  C9 units and conversions .................................. test_units_*
  C10 refusals .............................................. test_refusals_*
  C11 domain eta/tau <= gamma/2 ............................. test_domain_*  (DEFECT-1: reproduced as strict xfail in T-033, repaired in T-036: run() refuses)
  C12 registry reachability, labels, no EGX claim ........... test_registry_*
  C13 planted mutations make the key checks fail ............ test_planted_mutation_*

DECLARED TOLERANCES. Algebraic identities: relative 1e-9 (the variance is a difference of ~1e3-size shortfalls, so its
floating error is ~1e-13 relative; 1e-9 leaves four orders of margin). Monte Carlo: mean within 4 standard errors and
standard deviation within 4 asymptotic standard errors sqrt(1/(2(M-1))) sd (the cost is Gaussian, so this is exact for
the sd of a normal sample); per check the false-alarm rate is 2*Phi(-4) = 6.3e-5, 18 such checks ~ 1.1e-3; the seeds are
fixed, so the run is deterministic and the rate describes a different seed.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from egxlab.quant import execution as EX
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import MethodRefused, load_engines, run_experiment, validate_params

SESSIONS = 252

SMALL = dict(n_slices=4, total_shares=100.0, initial_price=10.0, sigma_ann=0.40, horizon_days=4.0,
             eta=7e-3, gamma=2e-4, lam=0.01, n_frontier=8, n_mc_paths=2000)


def _p(**kw):
    return validate_params(EX.SPEC, {**SMALL, **kw})


def _derived(p):
    tau = p["horizon_days"] / p["n_slices"]
    sigma = p["initial_price"] * p["sigma_ann"] / math.sqrt(SESSIONS)
    return tau, sigma


# ---------------------------------------------------------------------------------------------- the oracle
def shortfall(x, X, S0, eta, gamma, tau, sigma, xi):
    """Implementation shortfall C = X S0 - sum n_k S~_k, evaluating the stated price laws literally; ``xi`` is (M, N)."""
    x = np.asarray(x, dtype=float)
    n = x[:-1] - x[1:]
    xi = np.atleast_2d(xi)
    S_prev = np.full(xi.shape[0], float(S0))
    revenue = np.zeros(xi.shape[0])
    for k in range(len(n)):
        revenue += n[k] * (S_prev - (eta / tau) * n[k])
        S_prev = S_prev - gamma * n[k] + sigma * math.sqrt(tau) * xi[:, k]
    return X * S0 - revenue


def exact_moments(x, X, S0, eta, gamma, tau, sigma):
    """(E[C], Var[C]) by evaluating the affine map at xi = 0 and at each unit shock."""
    N = len(x) - 1
    base = shortfall(x, X, S0, eta, gamma, tau, sigma, np.zeros((1, N)))[0]
    unit = shortfall(x, X, S0, eta, gamma, tau, sigma, np.eye(N)) - base
    return float(base), float(np.sum(unit ** 2))


def objective(x, X, S0, eta, gamma, tau, sigma, lam):
    e, v = exact_moments(x, X, S0, eta, gamma, tau, sigma)
    return e + lam * v


def qp_schedule(N, X, sigma, eta, gamma, lam, tau):
    """Solve the discrete first-order conditions (tridiagonal) for x_1..x_{N-1}."""
    if N == 1:
        return np.array([X, 0.0])
    et = eta / tau - 0.5 * gamma
    a = lam * sigma * sigma * tau
    m = N - 1
    A = np.zeros((m, m))
    np.fill_diagonal(A, 2.0 * et + a)
    idx = np.arange(m - 1)
    A[idx, idx + 1] = -et
    A[idx + 1, idx] = -et
    b = np.zeros(m)
    b[0] = et * X
    return np.concatenate([[X], np.linalg.solve(A, b), [0.0]])


def _random_schedule(rng, N, X):
    inc = rng.random(N) + 0.05
    inc = inc / inc.sum() * X
    x = X - np.concatenate([[0.0], np.cumsum(inc)])
    x[-1] = 0.0
    return x


PARAM_SETS = [
    dict(X=100.0, S0=10.0, sigma_ann=0.40, T=4.0, N=4, eta=7e-3, gamma=2e-4),
    dict(X=5000.0, S0=25.0, sigma_ann=0.25, T=3.0, N=6, eta=3e-4, gamma=1e-5),
    dict(X=1000.0, S0=8.0, sigma_ann=0.60, T=6.0, N=3, eta=2e-3, gamma=5e-4),
    dict(X=250.0, S0=50.0, sigma_ann=0.30, T=5.0, N=10, eta=5e-2, gamma=0.0),
]


def _args(ps):
    tau = ps["T"] / ps["N"]
    sigma = ps["S0"] * ps["sigma_ann"] / math.sqrt(SESSIONS)
    return tau, sigma


# ------------------------------------------------------------------------------------------ C1 moments
def _check_moments():
    rng = np.random.default_rng(7)
    for ps in PARAM_SETS:
        tau, sigma = _args(ps)
        for _ in range(5):
            x = _random_schedule(rng, ps["N"], ps["X"])
            e, v = exact_moments(x, ps["X"], ps["S0"], ps["eta"], ps["gamma"], tau, sigma)
            temp, perm, total = EX.expected_cost_parts(x, ps["X"], ps["eta"], ps["gamma"], tau)
            var = EX.cost_variance(x, sigma, tau)
            assert total == pytest.approx(e, rel=1e-9)
            assert var == pytest.approx(v, rel=1e-9)
            assert temp + perm == pytest.approx(total, rel=1e-12)


def test_moments_equal_the_affine_evaluation_of_the_price_model():
    """C1: E and Var of arbitrary (random, monotone) schedules equal the literal price-recursion evaluation."""
    _check_moments()


# --------------------------------------------------------------------------------------------- C2 hand cases
def test_hand_cases_n1_n2_n3():
    """C2: numbers worked by hand (see the comments), compared with the module AND with the price recursion."""
    # N = 1: x = [100, 0], eta = 0.02, tau = 2: n = 100; temp = (0.02/2)*100^2 = 100; perm = gamma*100*(100-100) = 0.
    x1 = np.array([100.0, 0.0])
    assert EX.expected_cost_parts(x1, 100.0, 0.02, 0.5, 2.0) == pytest.approx((100.0, 0.0, 100.0), rel=1e-14)
    assert EX.cost_variance(x1, 3.0, 2.0) == 0.0
    assert exact_moments(x1, 100.0, 7.0, 0.02, 0.5, 2.0, 3.0) == pytest.approx((100.0, 0.0), abs=1e-9)
    # N = 2: x = [100, 60, 0], eta 0.01, gamma 0.002, tau 1, sigma 0.5: n = (40, 60);
    # temp = 0.01*(1600 + 3600) = 52; perm = 0.002*(40*0 + 60*(100-60)) = 4.8; E = 56.8; Var = 0.25*1*60^2 = 900.
    x2 = np.array([100.0, 60.0, 0.0])
    assert EX.expected_cost_parts(x2, 100.0, 0.01, 0.002, 1.0) == pytest.approx((52.0, 4.8, 56.8), rel=1e-14)
    assert EX.cost_variance(x2, 0.5, 1.0) == pytest.approx(900.0, rel=1e-14)
    e2, v2 = exact_moments(x2, 100.0, 10.0, 0.01, 0.002, 1.0, 0.5)
    assert (e2, v2) == pytest.approx((56.8, 900.0), rel=1e-10)
    # N = 3: x = [90, 50, 20, 0], eta 0.01, gamma 0.004, tau 0.5, sigma 2: n = (40, 30, 20);
    # temp = (0.01/0.5)*(1600+900+400) = 58; perm = 0.004*(30*(90-50) + 20*(90-20)) = 0.004*2600 = 10.4;
    # E = 68.4; Var = 4*0.5*(50^2 + 20^2) = 5800.
    x3 = np.array([90.0, 50.0, 20.0, 0.0])
    assert EX.expected_cost_parts(x3, 90.0, 0.01, 0.004, 0.5) == pytest.approx((58.0, 10.4, 68.4), rel=1e-13)
    assert EX.cost_variance(x3, 2.0, 0.5) == pytest.approx(5800.0, rel=1e-14)
    e3, v3 = exact_moments(x3, 90.0, 10.0, 0.01, 0.004, 0.5, 2.0)
    assert (e3, v3) == pytest.approx((68.4, 5800.0), rel=1e-10)
    # the permanent charge telescopes to gamma X^2/2 - gamma sum n^2 / 2 (hand: 0.004*(8100 - 2900)/2 = 10.4)
    assert 0.004 * (90.0 ** 2 - 2900.0) / 2.0 == pytest.approx(10.4, rel=1e-14)


# ------------------------------------------------------------------------------------------------ C3 MC
def _check_mc():
    M = 200_000
    rng = np.random.default_rng(20261103)
    checks = 0
    for ps in PARAM_SETS[:3]:
        tau, sigma = _args(ps)
        N, X = ps["N"], ps["X"]
        scheds = {
            "twap": X * (1.0 - np.arange(N + 1) / N),
            "front": qp_schedule(N, X, sigma, ps["eta"], ps["gamma"], 5.0 / (sigma * sigma * 4 * N), tau),
            "arbitrary": _random_schedule(np.random.default_rng(11), N, X),
        }
        for name, x in scheds.items():
            c = shortfall(x, X, ps["S0"], ps["eta"], ps["gamma"], tau, sigma, rng.standard_normal((M, N)))
            temp, perm, total = EX.expected_cost_parts(x, X, ps["eta"], ps["gamma"], tau)
            var = EX.cost_variance(x, sigma, tau)
            sd_mc = c.std(ddof=1)
            se_mean = sd_mc / math.sqrt(M)
            assert abs(c.mean() - total) <= 4.0 * se_mean, (name, c.mean(), total, se_mean)
            se_sd = math.sqrt(var) / math.sqrt(2.0 * (M - 1))
            assert abs(sd_mc - math.sqrt(var)) <= 4.0 * se_sd, (name, sd_mc, math.sqrt(var), se_sd)
            checks += 2
    assert checks == 18


def test_independent_monte_carlo_agrees_within_the_declared_band():
    """C3: own seeded simulation (200k paths) of the price process for TWAP, a front-loaded and an arbitrary schedule on
    three parameter sets; mean within 4 SE and sd within 4 asymptotic SE (18 checks, family false-alarm ~1.1e-3)."""
    _check_mc()


def test_engine_reported_monte_carlo_block_is_consistent_with_its_own_band():
    s = EX.run(None, _p(n_mc_paths=100_000), 4242, None).summary["monte_carlo"]
    assert abs(s["z_of_mean_vs_analytic"]) <= 4.0
    assert abs(s["realised_sd_over_analytic_sd"] - 1.0) <= 4.0 * math.sqrt(1.0 / (2.0 * (s["paths"] - 1)))
    assert s["paths"] == 100_000


# -------------------------------------------------------------------------------------------- C4 / C5 QP
def _check_exact_matches_qp():
    for ps in PARAM_SETS:
        tau, sigma = _args(ps)
        for lam in (1e-6, 1e-3, 0.05):
            x_qp = qp_schedule(ps["N"], ps["X"], sigma, ps["eta"], ps["gamma"], lam, tau)
            x_en = EX.exact_discrete_holdings(ps["N"], ps["X"], sigma, ps["eta"], ps["gamma"], lam, tau)
            assert np.max(np.abs(x_en - x_qp)) <= 1e-9 * ps["X"], (ps, lam)


def test_exact_discrete_schedule_equals_the_independent_qp_solution():
    """C4: the module's exact discrete schedule equals my tridiagonal solve; also through run()'s artifact."""
    _check_exact_matches_qp()
    p = _p(lam=0.008, n_slices=8, horizon_days=8.0)
    res = EX.run(None, p, 3, None)
    tau, sigma = _derived(p)
    x_art = np.concatenate([res.artifacts["schedule_exact_discrete"]["holdings_before"].to_numpy(), [0.0]])
    x_qp = qp_schedule(8, p["total_shares"], sigma, p["eta"], p["gamma"], p["lam"], tau)
    assert np.max(np.abs(x_art - x_qp)) <= 1e-9 * p["total_shares"]
    # the summary's exact objective is the true minimum of the model objective
    j_qp = objective(x_qp, p["total_shares"], p["initial_price"], p["eta"], p["gamma"], tau, sigma, p["lam"])
    assert res.summary["exact_discrete_objective"] == pytest.approx(j_qp, rel=1e-9)


def test_qp_solution_is_a_strict_minimum_and_matches_the_ac_kappa_tilde():
    """C5: zero gradient, positive-definite Hessian (domain etaT > 0), random perturbations raise J, and the engine's
    discrete decay rate equals arccosh(1 + k~^2 tau^2/2)/tau with k~^2 = lam sigma^2 / (eta (1 - gamma tau/(2 eta)))."""
    rng = np.random.default_rng(5)
    for ps in PARAM_SETS:
        tau, sigma = _args(ps)
        N, X, eta, gamma, S0 = ps["N"], ps["X"], ps["eta"], ps["gamma"], ps["S0"]
        lam = 2e-3
        x = qp_schedule(N, X, sigma, eta, gamma, lam, tau)
        J = lambda y: objective(y, X, S0, eta, gamma, tau, sigma, lam)  # noqa: E731
        j0 = J(x)
        h = 1e-3 * X
        m = N - 1
        grad = np.zeros(m)
        hess = np.zeros((m, m))
        for i in range(m):
            e_i = np.zeros(N + 1)
            e_i[i + 1] = h
            grad[i] = (J(x + e_i) - J(x - e_i)) / (2 * h)
            for k in range(m):
                e_k = np.zeros(N + 1)
                e_k[k + 1] = h
                hess[i, k] = (J(x + e_i + e_k) - J(x + e_i - e_k) - J(x - e_i + e_k) + J(x - e_i - e_k)) / (4 * h * h)
        assert np.max(np.abs(grad)) <= 1e-6 * max(1.0, abs(j0)) / h * 1e-3
        assert np.linalg.eigvalsh((hess + hess.T) / 2).min() > 0.0
        for _ in range(30):
            d = np.zeros(N + 1)
            d[1:N] = rng.standard_normal(N - 1) * 0.05 * X
            assert J(x + d) > j0
        if N > 1 and lam > 0:
            eta_ac = eta * (1.0 - gamma * tau / (2.0 * eta))
            kt2 = lam * sigma * sigma / eta_ac
            theta = math.acosh(1.0 + 0.5 * kt2 * tau * tau)
            sinh_form = X * np.sinh(theta * (N - np.arange(N + 1))) / math.sinh(theta * N)
            assert np.max(np.abs(sinh_form - x)) <= 1e-9 * X
            p = validate_params(EX.SPEC, dict(n_slices=N, total_shares=X, initial_price=S0, sigma_ann=ps["sigma_ann"],
                                              horizon_days=ps["T"], eta=eta, gamma=gamma, lam=lam))
            s = EX.run(None, p, 1, None).summary
            assert s["kappa_discrete"] * tau == pytest.approx(theta, rel=1e-9)


# ---------------------------------------------------------------------------------------------- C6 variant
def test_reported_schedule_is_the_declared_continuous_variant_with_stated_orders():
    """C6: the reported schedule is x_k = X sinh(kappa (T - t_k))/sinh(kappa T), kappa = sqrt(lam sigma^2/eta) (computed
    here), a DECLARED_VARIANT of the exact discrete optimum. The objective gap equals my own J difference and is >= 0;
    the schedule difference is O(tau) for gamma > 0 and O(tau^2) for gamma = 0 (halving tau: ratio ~2 and ~4)."""
    p = _p(lam=0.008, n_slices=8, horizon_days=8.0)
    tau, sigma = _derived(p)
    X, N = p["total_shares"], p["n_slices"]
    res = EX.run(None, p, 3, None)
    kappa = math.sqrt(p["lam"] * sigma ** 2 / p["eta"])
    t = tau * np.arange(N + 1)
    x_cont = X * np.sinh(kappa * (p["horizon_days"] - t)) / math.sinh(kappa * p["horizon_days"])
    x_rep = np.concatenate([res.artifacts["schedule"]["holdings_before"].to_numpy(), [0.0]])
    assert np.max(np.abs(x_rep - x_cont)) <= 1e-9 * X
    x_qp = qp_schedule(N, X, sigma, p["eta"], p["gamma"], p["lam"], tau)
    assert np.max(np.abs(x_rep - x_qp)) > 1e-8 * X                     # a genuine variant, not the exact optimum
    j_rep = objective(x_rep, X, p["initial_price"], p["eta"], p["gamma"], tau, sigma, p["lam"])
    j_qp = objective(x_qp, X, p["initial_price"], p["eta"], p["gamma"], tau, sigma, p["lam"])
    assert j_rep >= j_qp
    assert res.summary["closed_form_objective_gap"] == pytest.approx(j_rep - j_qp, rel=1e-6, abs=1e-9)
    assert res.summary["objective"] == pytest.approx(j_rep, rel=1e-9)

    def diff(N_, gamma):
        tau_ = 4.0 / N_
        sig, eta, lam = 0.3, 0.02, 1.0
        xc = EX.closed_form_holdings(N_, 1000.0, EX.kappa_of(lam, sig, eta), tau_)
        xq = qp_schedule(N_, 1000.0, sig, eta, gamma, lam, tau_)
        return float(np.max(np.abs(xc - xq)))

    for gamma, lo, hi in ((0.02, 1.7, 2.3), (0.0, 3.4, 4.6)):
        r1, r2 = diff(10, gamma) / diff(20, gamma), diff(20, gamma) / diff(40, gamma)
        assert lo <= r1 <= hi and lo <= r2 <= hi, (gamma, r1, r2)


# ------------------------------------------------------------------------------------------------ C7 limits
def test_limits_lambda_zero_is_twap_and_large_lambda_front_loads():
    for ps in PARAM_SETS:
        tau, sigma = _args(ps)
        N, X = ps["N"], ps["X"]
        twap = X * (1.0 - np.arange(N + 1) / N)
        x0 = qp_schedule(N, X, sigma, ps["eta"], ps["gamma"], 0.0, tau)
        assert np.max(np.abs(x0 - twap)) <= 1e-9 * X                    # my QP at lam = 0 is linear
        assert np.max(np.abs(EX.closed_form_holdings(N, X, EX.kappa_of(0.0, sigma, ps["eta"]), tau) - twap)) <= 1e-12 * X
        prev_first = X / N
        for lam in (1e-6, 1e-4, 1e-2, 1.0, 1e3):
            first = X - EX.exact_discrete_holdings(N, X, sigma, ps["eta"], ps["gamma"], lam, tau)[1]
            assert first >= prev_first - 1e-9 * X                       # first trade grows with lam
            prev_first = first
        assert prev_first >= 0.99 * X                                   # lam huge: essentially one slice
        xr = EX.closed_form_holdings(N, X, EX.kappa_of(1e3, sigma, ps["eta"]), tau)
        assert X - xr[1] >= 0.99 * X


def test_limits_sigma_zero_gamma_zero_and_single_slice():
    # sigma = 0: the risk term vanishes, so any lam gives the linear schedule, with zero variance
    assert EX.kappa_of(5.0, 0.0, 0.01) == 0.0
    tau = 0.5
    x = EX.closed_form_holdings(6, 60.0, EX.kappa_of(5.0, 0.0, 0.01), tau)
    assert np.allclose(x, 60.0 * (1 - np.arange(7) / 6), rtol=0, atol=1e-12)
    assert EX.cost_variance(x, 0.0, tau) == 0.0
    assert np.allclose(qp_schedule(6, 60.0, 0.0, 0.01, 0.002, 5.0, tau), x, atol=1e-9)
    # gamma = 0: no permanent component, E = (eta/tau) sum n^2 exactly
    xg = np.array([10.0, 7.0, 3.0, 0.0])
    t_, p_, e_ = EX.expected_cost_parts(xg, 10.0, 0.04, 0.0, 0.5)
    assert p_ == 0.0 and e_ == t_ == pytest.approx((0.04 / 0.5) * (9 + 16 + 9), rel=1e-14)
    # N = 1: the only schedule is the dump; variance 0, E = eta X^2/tau, no sinh evaluation
    assert np.array_equal(EX.closed_form_holdings(1, 7.0, 0.3, 2.0), np.array([7.0, 0.0]))
    assert np.array_equal(EX.twap_holdings(1, 7.0), np.array([7.0, 0.0]))
    assert np.array_equal(qp_schedule(1, 7.0, 1.0, 0.1, 0.01, 1.0, 2.0), np.array([7.0, 0.0]))
    # overflow safety: very large kappa*T stays finite, conserves shares and is exactly bounded by the endpoints
    xb = EX.closed_form_holdings(500, 1e5, 5.0, 0.01)
    assert np.all(np.isfinite(xb)) and xb[0] == 1e5 and xb[-1] == 0.0 and np.all(np.diff(xb) <= 0)


# ---------------------------------------------------------------------------------------------- C8 frontier
def test_frontier_is_monotone_and_convex_inside_the_domain():
    p = _p(n_frontier=14)
    res = EX.run(None, p, 9, None)
    f = res.artifacts["frontier"]
    tau, sigma = _derived(p)
    assert p["eta"] / tau > p["gamma"] / 2                                # inside the domain etaT > 0
    assert f["lam"].is_monotonic_increasing and f["lam"].iloc[0] == 0.0
    assert (f["expected_cost"].diff().dropna() > 0).all()                 # cost strictly increases with lam
    assert (f["cost_std"].diff().dropna() < 0).all()                      # std strictly decreases with lam
    assert f["expected_cost"].iloc[0] == pytest.approx(res.summary["twap_expected_cost"], rel=1e-12)
    # every row matches my independent moments for the schedule at that lam
    for _, r in f.iterrows():
        x = EX.closed_form_holdings(p["n_slices"], p["total_shares"], math.sqrt(r["lam"] * sigma ** 2 / p["eta"]), tau)
        e, v = exact_moments(x, p["total_shares"], p["initial_price"], p["eta"], p["gamma"], tau, sigma)
        assert r["expected_cost"] == pytest.approx(e, rel=1e-9)
        assert r["cost_std"] ** 2 == pytest.approx(v, rel=1e-8)
    # convexity: E as a function of std is convex, i.e. the slope dE/dstd is non-decreasing as std grows
    order = f.sort_values("cost_std")
    slope = order["expected_cost"].diff().to_numpy()[1:] / order["cost_std"].diff().to_numpy()[1:]
    assert (np.diff(slope) >= -1e-9 * np.abs(slope[:-1])).all()


def test_frontier_of_the_exact_discrete_family_is_convex_in_my_own_solve():
    """Independent of the engine: efficient set of the exact QP family is monotone and convex in (std, E)."""
    ps = PARAM_SETS[1]
    tau, sigma = _args(ps)
    pts = []
    for lam in np.geomspace(1e-9, 1e-1, 25):
        x = qp_schedule(ps["N"], ps["X"], sigma, ps["eta"], ps["gamma"], lam, tau)
        e, v = exact_moments(x, ps["X"], ps["S0"], ps["eta"], ps["gamma"], tau, sigma)
        pts.append((math.sqrt(v), e))
    s, e = np.array(pts).T
    assert (np.diff(e) > 0).all() and (np.diff(s) < 0).all()
    slope = np.diff(e) / np.diff(s)                                      # in order of decreasing std
    assert (np.diff(slope) <= 1e-9 * np.abs(slope[:-1])).all()          # slope falls as std falls => convex


# ------------------------------------------------------------------------------------------------- C9 units
def test_units_conversions_and_labels():
    p = _p()
    tau, sigma = _derived(p)
    s = EX.run(None, p, 1, None).summary
    assert EX.SESSIONS_PER_YEAR == 252
    assert s["sigma_price_per_sqrt_session"] == pytest.approx(10.0 * 0.40 / math.sqrt(252), rel=1e-15)
    assert s["tau_sessions"] == pytest.approx(1.0, rel=1e-15)
    notional = 100.0 * 10.0
    assert s["initial_notional"] == notional
    assert s["expected_cost_bps"] == pytest.approx(s["expected_cost"] / notional * 1e4, rel=1e-14)
    assert s["cost_std_bps"] == pytest.approx(s["cost_std"] / notional * 1e4, rel=1e-14)
    assert s["perm_gross_cost"] == pytest.approx(0.5 * p["gamma"] * 100.0 ** 2, rel=1e-15)
    for key, needle in (("eta_units", "EGP*session/share^2"), ("gamma_units", "EGP/share^2"),
                        ("sigma_units", "sqrt(252)"), ("lam_units", "1/EGP"), ("tau_units", "sessions")):
        assert needle in s[key], key
    assert "sqrt(252)" in s["sigma_units"] and "initial_price * sigma_ann" in s["sigma_units"]
    # scaling: doubling the price level at the same annualised return vol doubles sigma, quadruples the variance of the
    # SAME schedule and leaves the expected cost (EGP) alone; sigma does not enter the TWAP schedule or its E
    s2 = EX.run(None, _p(initial_price=20.0, lam=0.0), 1, None).summary
    s1 = EX.run(None, _p(initial_price=10.0, lam=0.0), 1, None).summary
    assert s2["sigma_price_per_sqrt_session"] == pytest.approx(2.0 * s1["sigma_price_per_sqrt_session"], rel=1e-14)
    assert s2["cost_variance"] == pytest.approx(4.0 * s1["cost_variance"], rel=1e-12)
    assert s2["expected_cost"] == pytest.approx(s1["expected_cost"], rel=1e-14)
    # tau is in sessions: T = 8 sessions over N = 4 gives tau = 2
    assert EX.run(None, _p(horizon_days=8.0), 1, None).summary["tau_sessions"] == 2.0
    # eta/tau scaling: same trade list, tau doubled => temporary cost halves
    x = np.array([100.0, 60.0, 30.0, 10.0, 0.0])
    t1 = EX.expected_cost_parts(x, 100.0, 0.01, 0.0, 1.0)[0]
    t2 = EX.expected_cost_parts(x, 100.0, 0.01, 0.0, 2.0)[0]
    assert t2 == pytest.approx(t1 / 2.0, rel=1e-14)


# ----------------------------------------------------------------------------------------------- C10 refusals
def test_refusals_for_invalid_parameters_reach_the_engine_as_methodrefused():
    base = _p()
    bad = [dict(n_slices=1), dict(n_slices=0), dict(total_shares=0.0), dict(total_shares=-5.0), dict(eta=0.0),
           dict(eta=-1e-3), dict(gamma=-1e-6), dict(lam=-1e-3), dict(horizon_days=0.0), dict(initial_price=0.0),
           dict(sigma_ann=0.0)]
    for kw in bad:
        with pytest.raises(MethodRefused):
            EX.run(None, {**base, **kw}, 1, None)
    with pytest.raises(MethodRefused, match="seed"):
        EX.run(None, base, None, None)
    with pytest.raises(MethodRefused):
        EX.kappa_of(1.0, 0.3, 0.0)
    with pytest.raises(MethodRefused):
        EX.kappa_of(-1.0, 0.3, 0.01)
    # eta~ <= 0 (eta/tau <= gamma/2): the exact discrete schedule refuses; at the boundary too
    tau = 1.0
    with pytest.raises(MethodRefused, match="no interior optimum"):
        EX.exact_discrete_holdings(4, 100.0, 0.5, 1e-4, 1e-3, 0.1, tau)
    with pytest.raises(MethodRefused):
        EX.exact_discrete_holdings(4, 100.0, 0.5, 1e-3, 2e-3, 0.1, tau)  # eta/tau == gamma/2 exactly
    # the declared parameter ranges refuse before the engine runs
    for kw in (dict(n_slices=1), dict(total_shares=0.5), dict(eta=0.0), dict(gamma=-1.0), dict(lam=-1e-9),
               dict(lam=1.0), dict(sigma_ann=0.0), dict(horizon_days=0.0), dict(initial_price=0.0)):
        with pytest.raises(ValueError):
            validate_params(EX.SPEC, {**SMALL, **kw})
    for bad_value in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            validate_params(EX.SPEC, {**SMALL, "eta": bad_value})


# ---------------------------------------------------------------------------------------------- C11 domain
def _domain_params():
    # eta/tau = 1e-4 < gamma/2 = 5e-4 : eta~ < 0
    return _p(eta=1e-4, gamma=1e-3, lam=0.01)


def test_domain_hessian_is_indefinite_outside_eta_tilde_positive_and_run_refuses():
    """C11: outside etaT > 0 my Hessian has a negative eigenvalue (the interior stationary point is not a minimum), and
    since T-036 run() refuses instead of reporting a schedule and a status string."""
    p = _domain_params()
    tau, sigma = _derived(p)
    et = p["eta"] / tau - 0.5 * p["gamma"]
    assert et < 0
    # Hessian of J in x_1..x_{N-1} = 2 (etaT T + lam sigma^2 tau I); T = tridiag(2, -1): smallest eig of T = 2-2cos(pi/N)
    m = p["n_slices"] - 1
    T = 2 * np.eye(m) - np.eye(m, k=1) - np.eye(m, k=-1)
    H = 2 * (et * T + p["lam"] * sigma ** 2 * tau * np.eye(m))
    assert np.linalg.eigvalsh(H).min() < 0
    with pytest.raises(MethodRefused):
        EX.run(None, p, 1, None)


def test_domain_run_refuses_outside_eta_tilde_positive_with_an_actionable_message():
    """DEFECT-1 (T-033, strict xfail there) repaired in T-036. With eta/tau <= gamma/2 the reported interior sinh schedule
    and frontier are NOT a valid cost/risk trade-off (reproduction: eta/tau = 1e-4, gamma/2 = 5e-4 gave expected cost
    falling 4.0 -> 1.0 as lam rose, and an 'improvement vs TWAP'). Correction recorded by the review: over sell-only
    schedules a minimum DOES exist (sell everything in slice 1), so the defect is the invalid reported trade-off, not
    'no minimum'. The refusal names eta/tau, gamma/2, the bound and the parameters to change."""
    p = _domain_params()
    tau = p["horizon_days"] / p["n_slices"]
    with pytest.raises(MethodRefused) as ei:
        EX.run(None, p, 1, None)
    msg = str(ei.value)
    assert f"eta/tau = {p['eta'] / tau:.6g}" in msg and f"gamma/2 = {p['gamma'] / 2:.6g}" in msg
    assert "eta/tau > gamma/2" in msg
    for hint in ("n_slices", "horizon_days", "gamma", "eta"):
        assert hint in msg


def test_domain_boundary_equality_is_refused_and_just_inside_runs_with_a_proper_tradeoff():
    """eta/tau == gamma/2 exactly (eta_tilde = 0) is refused; eta/tau just above runs and its frontier is a genuine
    trade-off (cost non-decreasing, std non-increasing in lam)."""
    base = _p()
    tau = base["horizon_days"] / base["n_slices"]
    gamma = 1e-3
    eta_eq = 0.5 * gamma * tau                                          # eta/tau == gamma/2 (exact in binary: 0.5*g*tau)
    assert eta_eq / tau == pytest.approx(gamma / 2, rel=1e-15)
    with pytest.raises(MethodRefused):
        EX.run(None, _p(eta=eta_eq, gamma=gamma, lam=0.01), 1, None)
    inside = EX.run(None, _p(eta=eta_eq * (1 + 1e-6), gamma=gamma, lam=0.01), 1, None)
    fr = inside.artifacts["frontier"]
    assert (fr["expected_cost"].diff().dropna() >= -1e-12).all()
    assert (fr["cost_std"].diff().dropna() <= 1e-12).all()
    assert inside.summary["exact_discrete_objective"] is not None


# --------------------------------------------------------------------------------------------- C12 registry
def test_registry_reachability_labels_and_no_egx_claim(tmp_path):
    assert "execution" in load_engines()
    spec = load_engines()["execution"][0]
    assert spec.version == "almgren-chriss/2" and spec.uses_costs is False
    desc = " ".join(p["help"] if "help" in p else str(p) for p in spec.describe()["params"])
    assert "EGP*session/share^2" in desc and "EGP/share^2" in desc and "1/EGP" in desc
    home = QuantHome(tmp_path / "q")
    rec, created = run_experiment(home, "execution", panel_spec={"kind": "none"},
                                  params={"n_slices": 5, "total_shares": 2000.0, "n_mc_paths": 500}, seed=11,
                                  costs={"flat_fee": 2.0})
    assert created and rec.status == "SUCCEEDED", rec.error
    assert rec.origin == "HYPOTHETICAL_INPUTS" and "not market quotes" in rec.label
    assert rec.costs is None                                              # CostAssumptions deliberately not applied
    assert rec.capability["investment_validated"] == "NO" and rec.capability["production_data_eligible"] == "NO"
    assert rec.summary["status"].startswith("SYNTHETIC")
    assert any("EGX-tradeable" in lim and "SYNTHETIC" in lim for lim in rec.limitations)
    text = " ".join(str(v) for v in rec.summary.values())
    assert "EGX" not in text                                              # no EGX cost / venue claim in the numbers' text
    sched = home.table(rec.experiment_id, "schedule")
    tau, sigma = 10.0 / 5, 20.0 * 0.30 / math.sqrt(252)
    kappa = math.sqrt(1e-7 * sigma ** 2 / 2e-6)
    x_exp = 2000.0 * np.sinh(kappa * tau * (5 - np.arange(6))) / math.sinh(kappa * tau * 5)
    assert np.allclose(sched["holdings_before"].to_numpy(), x_exp[:-1], rtol=0, atol=1e-9 * 2000.0)
    fr = home.table(rec.experiment_id, "frontier")
    assert fr["expected_cost"].is_monotonic_increasing
    again, created2 = run_experiment(home, "execution", panel_spec={"kind": "none"},
                                     params={"n_slices": 5, "total_shares": 2000.0, "n_mc_paths": 500}, seed=11)
    assert not created2 and again.experiment_id != "" and again.summary == rec.summary
    # seed changes only the Monte Carlo block
    r2, _ = run_experiment(home, "execution", panel_spec={"kind": "none"},
                           params={"n_slices": 5, "total_shares": 2000.0, "n_mc_paths": 500}, seed=12)
    assert r2.summary["expected_cost"] == rec.summary["expected_cost"]
    assert r2.summary["monte_carlo"]["realised_cost_mean"] != rec.summary["monte_carlo"]["realised_cost_mean"]


# -------------------------------------------------------------------------------------------- C13 mutations
def _mutant_moments_tau_instead_of_inverse(x, total_shares, eta, gamma, tau):
    n = EX.trades_of(x)
    temp = eta * tau * float(np.sum(n * n))                              # tau where 1/tau belongs
    perm = gamma * float(np.sum(n * (total_shares - np.asarray(x)[:-1])))
    return temp, perm, temp + perm


def _mutant_variance_includes_x0(x, sigma, tau):
    xx = np.asarray(x, dtype=float)[:-1]                                 # x_0..x_{N-1}: index slip
    return sigma * sigma * tau * float(np.sum(xx * xx))


def test_planted_mutation_dropping_the_gamma_correction_fails_the_qp_check(monkeypatch):
    _check_exact_matches_qp()                                            # the real engine passes
    monkeypatch.setattr(EX, "eta_tilde", lambda eta, gamma, tau: eta / tau)      # drop -gamma/2
    with pytest.raises(AssertionError):
        _check_exact_matches_qp()


def test_planted_mutation_tau_for_inverse_tau_fails_the_moment_check(monkeypatch):
    _check_moments()
    monkeypatch.setattr(EX, "expected_cost_parts", _mutant_moments_tau_instead_of_inverse)
    with pytest.raises(AssertionError):
        _check_moments()


def test_planted_mutation_variance_index_slip_fails_moment_and_monte_carlo_checks(monkeypatch):
    monkeypatch.setattr(EX, "cost_variance", _mutant_variance_includes_x0)
    with pytest.raises(AssertionError):
        _check_moments()
    with pytest.raises(AssertionError):
        _check_mc()


def test_planted_mutation_wrong_annualisation_fails_the_unit_check(monkeypatch):
    monkeypatch.setattr(EX, "SESSIONS_PER_YEAR", 365)
    with pytest.raises(AssertionError):
        test_units_conversions_and_labels()
