"""T-030 independent verification of ``egxlab.quant.tails`` (``tail-risk/1``, ``evt-gof/1``): Hill estimator, generalised
Pareto (GPD) fit, GPD VaR and Expected Shortfall, KS distance, Ljung-Box screen, Monte-Carlo p-value mechanics, threshold
rules, refusals and the workbench path.

Synthetic or hand-built data only. Every expected value comes from a hand calculation, an exact analytic identity, a
plain-python / numpy implementation written in this file (Hill, GPD profile-likelihood MLE, KS, Ljung-Box, type-7
quantile, numerical integration of the quantile function) or a seeded simulation whose acceptance band was declared in
``docs/tasks/T-030-tail-risk-independent-verification.md`` before it ran. The engine is never used as its own oracle;
``scipy.stats.genpareto`` is NOT used as a reference (the engine calls it) and scipy appears only for chi-square /
gamma distribution functions, ``optimize`` and ``integrate``.

Source pins (the PDFs are read for the specification, never by this suite)
  P020 McNeil and Frey, "Estimation of Tail-Related Risk Measures for Heteroscedastic Financial Time Series: an Extreme
       Value Approach", manuscript of 19 June 1999 (J. Empirical Finance 2000), library file pdfs/P020.pdf, SHA-256
       9ab9f1149fe5acb8e9e6502e245676a855c4c629e3207179d4c0090acc465e03. Read on page renders:
         p.7   GPD df G_{xi,beta} (unnumbered); p.8 eq. (8) 1-F(x) = (1-F(u))(1-F_u(x-u)), tail estimator, eq. (9), and
         eq. (10)  z_q = z_(k+1) + (beta/xi)(((1-q)/(k/n))^(-xi) - 1)   valid for q > 1 - k/n  (engine: k = n_u, z_(k+1) = u);
         p.10  Hill: xi_H = k^-1 sum_{j=1..k} log z_(j) - log z_(k+1)  and eq. (13) Hill quantile;
         p.14  eq. (14) E[W | W > w] = (w+beta)/(1-xi), xi < 1.
       The paper's own numbered ES formula, which follows (14) on printed p.14, is blank in this library copy (corrupt
       LZW stream); the engine's ES is therefore checked against my derivation from (14) and against quadrature.
  P019 Hill (1975): LINK-ONLY, not on disk. Paper conformance UNRESOLVED; the estimator is checked against P020's printed
       form of it (p.10) and my own Renyi derivation. Ljung-Box (1978), the KS distance and the Renyi representation have
       no paper in the library (own implementations, no paper-conformance claim).
  VARIANT: P020's method is the two-stage GARCH filter plus EVT on residuals ("conditional EVT"). This engine applies EVT to
       raw losses, which P020 (p.9) calls "unconditional EVT" and finds much less satisfactory for non-iid data. The
       conditional method is NOT implemented and NOT verified here.

Claim -> test map (spec items S1-S10 and criteria H1-H3 of the task file)
  test_s1_*   S1   losses = -returns, units, scale invariance, shift non-invariance, mirror series
  test_s2_*   S2   Hill hand value, own implementation, (k+1) anchor vs k-th variant, standard error, H1 Renyi moments
  test_s3_*   S3   GPD ML fit against my profile-likelihood maximiser, H2 recovery, strict exceedance predicate
  test_s4_*   S4   VaR hand values, exact Pareto identity, xi = 0 limit, tail-probability identity, DEFECT-1
  test_s5_*   S5   ES hand values, quadrature, Pareto closed form, refusal at xi >= 1
  test_s6_*   S6   end-to-end engine against my whole pipeline on a controlled panel (units, labels, unconditional variant)
  test_s7_*   S7   KS distance
  test_s8_*   S8   Ljung-Box and the disclosed 10% screen rate
  test_s9_*   S9   Monte-Carlo p-value mechanics (calibration itself: study H3, see the conformance record)
  test_s10_*  S10  refusals, registry reachability, labels
  test_mut_*       planted mutations are caught by the same checks
  DEFECT-1  below-threshold VaR levels are not refused (P020 (10) needs q > 1 - n_u/n)           strict xfail
  DEFECT-2  hill_estimate / gpd_fit accept non-finite losses silently (engine path is guarded)    strict xfail
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy import integrate, optimize
from scipy import stats as sps

from egxlab.quant import tails as T
from egxlab.quant import workbench as W
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import MethodRefused


# ------------------------------------------------------------------------------------------------ own references
def own_hill(losses, k):
    """P020 p.10 literally: k^-1 sum_{j=1..k} log z_(j) - log z_(k+1), z_(1) >= z_(2) >= ... (descending)."""
    z = sorted((float(v) for v in np.asarray(losses).ravel()), reverse=True)
    return sum(math.log(z[j]) for j in range(k)) / k - math.log(z[k])


def own_hill_kth_variant(losses, k):
    """A WRONG-anchor variant: mean over the k largest of log(z_(i)/z_(k)) (anchor at the k-th, not the (k+1)-th)."""
    z = sorted((float(v) for v in np.asarray(losses).ravel()), reverse=True)
    return sum(math.log(z[j] / z[k - 1]) for j in range(k)) / k


def own_pareto(alpha, size, rng, xm=1.0):
    """Exact Pareto by inversion: X = xm (1-U)^(-1/alpha)."""
    return xm * (1.0 - rng.random(size)) ** (-1.0 / alpha)


def own_gpd(xi, beta, size, rng):
    """Exact GPD by inversion (xi = 0: exponential)."""
    u = rng.random(size)
    return -beta * np.log1p(-u) if xi == 0 else beta * ((1.0 - u) ** (-xi) - 1.0) / xi


def own_gpd_ll(y, xi, beta):
    y = np.asarray(y, dtype=float)
    m = len(y)
    if beta <= 0 or np.any(1.0 + xi * y / beta <= 0):
        return -np.inf
    if xi == 0:
        return float(-m * math.log(beta) - y.sum() / beta)
    return float(-m * math.log(beta) - (1.0 + 1.0 / xi) * np.log1p(xi * y / beta).sum())


def own_gpd_mle(y):
    """Maximum likelihood by profiling beta out (Grimshaw): with theta = xi/beta, xi(theta) = mean log(1 + theta y) and
    profile log-likelihood -m [log(xi/theta) + xi + 1]. A dense grid in theta (both signs) then a bounded refinement of
    the best cell. Written without scipy.stats.genpareto."""
    y = np.sort(np.asarray(y, dtype=float))
    m, ymax, ymean = len(y), float(y[-1]), float(y.mean())

    def prof(theta):
        if abs(theta) < 1e-9:
            return -m * (math.log(ymean) + 1.0)
        xi = float(np.mean(np.log1p(theta * y)))
        if xi == 0:
            return -np.inf
        return -m * (math.log(xi / theta) + xi + 1.0)

    lo_neg = -(1.0 - 1e-9) / ymax
    grid = np.concatenate([np.linspace(lo_neg, -1e-7 / ymean, 400), [0.0],
                           np.geomspace(1e-7 / ymean, 50.0 / ymean, 800)])
    vals = np.array([prof(t) for t in grid])
    i = int(np.nanargmax(vals))
    a, b = grid[max(i - 1, 0)], grid[min(i + 1, len(grid) - 1)]
    res = optimize.minimize_scalar(lambda t: -prof(t), bounds=(a, b), method="bounded",
                                   options={"xatol": 1e-13})
    theta = float(res.x) if -res.fun >= vals[i] else float(grid[i])
    if abs(theta) < 1e-9:
        return 0.0, ymean
    xi = float(np.mean(np.log1p(theta * y)))
    return xi, xi / theta


def own_ks(y, xi, beta):
    """sup |F_m - G_{xi,beta}| from the order statistics."""
    y = np.sort(np.asarray(y, dtype=float))
    m = len(y)
    g = (1.0 - np.exp(-y / beta)) if xi == 0 else 1.0 - (1.0 + xi * y / beta) ** (-1.0 / xi)
    i = np.arange(1, m + 1)
    return float(max(np.max(i / m - g), np.max(g - (i - 1) / m)))


def own_ljung_box_p(x, lags):
    x = np.asarray(x, dtype=float)
    n = len(x)
    z = x - x.mean()
    c0 = float(np.sum(z * z))
    q = 0.0
    for h in range(1, lags + 1):
        rho = float(np.sum(z[: n - h] * z[h:])) / c0
        q += rho * rho / (n - h)
    return float(sps.chi2.sf(n * (n + 2) * q, lags))


def own_q7(v, q):
    """Type-7 (linear interpolation) sample quantile, written out."""
    s = sorted(float(a) for a in v)
    h = (len(s) - 1) * q
    lo = int(math.floor(h))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def own_var(xi, beta, u, n, nu, p):
    """P020 eq. (10) with k = n_u: z_q = u + (beta/xi)(((1-q)/(nu/n))^-xi - 1)."""
    ratio = (1.0 - p) / (nu / n)
    return u - beta * math.log(ratio) if xi == 0 else u + (beta / xi) * (ratio ** (-xi) - 1.0)


def own_es(xi, beta, u, n, nu, p):
    """ES_p = z_p + E[Z - z_p | Z > z_p], the excess over z_p being GPD(xi, beta + xi (z_p - u)) with mean
    (beta + xi (z_p - u))/(1 - xi) (P020 eq. (14) with w = z_p - u)."""
    z = own_var(xi, beta, u, n, nu, p)
    return z + (beta + xi * (z - u)) / (1.0 - xi)


def es_by_quadrature(xi, beta, u, n, nu, p):
    """(1/(1-p)) int_p^1 z_s ds of my own quantile function, by adaptive quadrature."""
    val, _err = integrate.quad(lambda s: own_var(xi, beta, u, n, nu, s), p, 1.0, limit=200)
    return val / (1.0 - p)


def tail_panel(returns, name="A"):
    """A one-security SYNTHETIC panel whose simple returns are exactly ``returns`` (up to rounding)."""
    r = np.asarray(returns, dtype=float)
    close = 100.0 * np.concatenate([[1.0], np.cumprod(1.0 + r)])
    idx = pd.date_range("2018-01-01", periods=len(close), freq="B")
    df = pd.DataFrame({name: close}, index=idx)
    return ResearchPanel(origin="SYNTHETIC", close=df, withheld=pd.DataFrame(False, index=idx, columns=df.columns))


def _p(**kw):
    return W.validate_params(T.SPEC, kw)


# ================================================================================ S1 sign, units, invariances
def check_sign_convention(to_losses_fn):
    """The one assertion that separates losses from returns: hand values and the left-versus-right tail."""
    assert list(to_losses_fn(np.array([0.05, -0.02, 0.0, -0.10]))) == [-0.05, 0.02, -0.0, 0.10]
    rng = np.random.default_rng(11)
    heavy = 0.01 * own_pareto(2.0, 400, rng)                     # exact Pareto(2) magnitudes >= 0.01: xi = 0.5
    light = 0.009 * rng.random(3600)                             # bounded and smaller than every heavy loss
    left_heavy = np.concatenate([-heavy, light])                 # returns: big NEGATIVE returns = heavy left tail
    xi_left = own_hill(to_losses_fn(left_heavy), 100)
    xi_mirror = own_hill(to_losses_fn(-left_heavy), 100)         # same data with the sign flipped: heavy RIGHT tail
    assert abs(xi_left - 0.5) < 4 * 0.5 / math.sqrt(100)         # Renyi: sd(xi_hat) = xi/sqrt(k) = 0.05, so 4 sd = 0.2
    assert xi_mirror < 0.1
    assert xi_left > 4 * xi_mirror


def test_s1_losses_are_negated_returns_and_the_left_tail_is_what_xi_measures():
    check_sign_convention(T.to_losses)
    # the engine's own estimator on the engine's own conversion agrees with my Hill on my own negation
    rng = np.random.default_rng(3)
    r = -0.01 * own_pareto(3.0, 1000, rng)
    assert T.hill_estimate(T.to_losses(r), 50)[0] == pytest.approx(own_hill(-r, 50), abs=1e-12)
    # returns are NOT demeaned: a constant shift of the returns changes the losses one-for-one
    assert np.allclose(T.to_losses(r + 0.001), T.to_losses(r) - 0.001, atol=0, rtol=0)


def test_s1_a_mirrored_right_tail_of_returns_is_refused_not_reported_as_a_loss_tail():
    """All-positive returns give non-positive losses: the (k+1)-th largest loss is <= 0 and Hill is refused."""
    rng = np.random.default_rng(3)
    with pytest.raises(MethodRefused, match="POSITIVE losses"):
        T.hill_estimate(T.to_losses(0.01 * own_pareto(3.0, 500, rng)), 40)


def test_s1_hill_is_scale_invariant_and_permutation_invariant_but_not_shift_invariant():
    rng = np.random.default_rng(5)
    x = own_pareto(2.5, 600, rng)
    base, se = T.hill_estimate(x, 60)
    for c in (1e-6, 1e-3, 7.0, 1e4):                            # positive rescaling (EGP vs piasters vs a fraction)
        assert T.hill_estimate(c * x, 60)[0] == pytest.approx(base, rel=1e-11)
    assert T.hill_estimate(rng.permutation(x), 60)[0] == pytest.approx(base, rel=1e-12)
    # defined on positive losses, so a shift is a different estimate: it must NOT be invariant
    assert abs(T.hill_estimate(x + 3.0, 60)[0] - base) > 0.05
    assert se == pytest.approx(base / math.sqrt(60), rel=1e-14)


# ================================================================================ S2 Hill
def check_hill_hand_values(hill_fn):
    """Hand calculation on a five-point sample, k = 2: descending 5, 4, 3, 2, 1 and the anchor is z_(3) = 3."""
    xi, se = hill_fn(np.array([2.0, 5.0, 1.0, 4.0, 3.0]), 2)
    hand = (math.log(5.0) + math.log(4.0)) / 2.0 - math.log(3.0)       # = (ln(5/3) + ln(4/3)) / 2
    assert xi == pytest.approx(hand, abs=1e-14)
    assert hand == pytest.approx(0.39925, abs=1e-5)
    assert se == pytest.approx(hand / math.sqrt(2), abs=1e-14)
    # ties at the anchor: 3, 2, 1, 1, 1 with k = 2 -> anchor 1 (z_(3)), (ln 3 + ln 2)/2
    xi2, _ = hill_fn(np.array([1.0, 3.0, 1.0, 2.0, 1.0]), 2)
    assert xi2 == pytest.approx((math.log(3.0) + math.log(2.0)) / 2.0, abs=1e-14)


def test_s2_hill_matches_the_hand_values_and_the_k_plus_one_anchor_of_p020():
    check_hill_hand_values(T.hill_estimate)
    x = np.array([2.0, 5.0, 1.0, 4.0, 3.0])
    # the engine's anchor is the (k+1)-th order statistic, as in P020 p.10; the k-th-anchor variant is a different number
    assert T.hill_anchor(x, 2) == 3.0
    assert T.hill_estimate(x, 2)[0] != pytest.approx(own_hill_kth_variant(x, 2), abs=1e-3)


def test_s2_hill_equals_my_implementation_on_random_samples_and_the_vectorised_statistic_agrees():
    rng = np.random.default_rng(21)
    for _ in range(25):
        n = int(rng.integers(30, 400))
        x = np.exp(rng.standard_normal(n))                       # lognormal: positive, with the odd tie-free sample
        k = int(rng.integers(2, n - 1))
        assert T.hill_estimate(x, k)[0] == pytest.approx(own_hill(x, k), rel=1e-12)
    batch = np.exp(rng.standard_normal((6, 200, 1)))
    got = T.hill_statistic(15)(batch)
    assert got.shape == (6, 1)
    for b in range(6):
        assert got[b, 0] == pytest.approx(own_hill(batch[b, :, 0], 15), rel=1e-12)


def test_s2_hill_on_exact_pareto_has_the_renyi_gamma_distribution_H1():
    """Renyi: for exact Pareto(alpha) data, xi_hat * k / xi ~ Gamma(k, 1) for every n > k. Declared criteria H1: mean within
    4 xi/sqrt(k reps) of xi; variance ratio var/(xi^2/k) within 1 +/- 4 sqrt((2 + 6/k)/reps); KS of the gamma law p > 1e-3."""
    alpha, n, k, reps = 3.0, 400, 40, 2000
    xi = 1.0 / alpha
    rng = np.random.default_rng(2026)
    est = np.array([own_hill(own_pareto(alpha, n, rng), k) for _ in range(reps)])
    assert abs(est.mean() - xi) < 4 * xi / math.sqrt(k * reps)
    ratio = est.var(ddof=1) / (xi ** 2 / k)
    assert abs(ratio - 1.0) < 4 * math.sqrt((2.0 + 6.0 / k) / reps)
    assert sps.kstest(est * k / xi, "gamma", args=(k,)).pvalue > 1e-3
    # and the ENGINE's estimator reproduces that same sample point for point (so the law above is the engine's law)
    rng = np.random.default_rng(2026)
    first = [T.hill_estimate(own_pareto(alpha, n, rng), k)[0] for _ in range(50)]
    assert first == pytest.approx(list(est[:50]), rel=1e-12)


def test_s2_hill_has_a_documented_domain_and_separates_refusals_from_caller_bugs():
    x = np.arange(1.0, 101.0)
    for bad_k in (0, 1, 100, 500):                               # k < 2 or k >= n
        with pytest.raises(MethodRefused):
            T.hill_estimate(x, bad_k)
    for bad_k in (True, 10.0, "10"):                             # not an integer: a caller bug, NOT a refusal
        with pytest.raises(ValueError) as ei:
            T.hill_estimate(x, bad_k)
        assert not isinstance(ei.value, MethodRefused)
    with pytest.raises(MethodRefused, match="POSITIVE"):
        T.hill_estimate(np.array([5.0, 4.0, 3.0, 0.0, -1.0]), 3)   # anchor z_(4) = 0
    assert T.hill_estimate(x, np.int64(10))[0] == pytest.approx(own_hill(x, 10), rel=1e-13)


# ================================================================================ S3 GPD fit
@pytest.mark.parametrize("xi,beta,m,seed", [(0.3, 1.0, 2000, 1), (0.0, 2.0, 1500, 2), (-0.2, 1.0, 1500, 3),
                                              (0.6, 0.5, 2500, 4)])
def test_s3_gpd_fit_equals_my_profile_likelihood_mle_and_recovers_the_truth_H2(xi, beta, m, seed):
    rng = np.random.default_rng(seed)
    y = own_gpd(xi, beta, m, rng)
    u = 3.0
    x = np.concatenate([u * rng.random(300), u + y])                       # body below u, exact GPD excesses above
    fit = T.gpd_fit(x, u)
    assert fit["n_exceedances"] == m
    xi_o, beta_o = own_gpd_mle(y)
    # pre-registered H2 limits: 1e-3 relative (an absolute 1e-4 floor on xi, which is ~0 in one case), log-likelihood 1e-6
    assert fit["xi_gpd"] == pytest.approx(xi_o, rel=1e-3, abs=1e-4)
    assert fit["beta_gpd"] == pytest.approx(beta_o, rel=1e-3)
    assert own_gpd_ll(y, fit["xi_gpd"], fit["beta_gpd"]) >= own_gpd_ll(y, xi_o, beta_o) - 1e-6
    # H2 recovery: asymptotic sd(xi_hat) = (1+xi)/sqrt(m), sd(beta_hat) = beta sqrt(2(1+xi)/m) (Smith 1987 regular case xi > -1/2)
    assert abs(fit["xi_gpd"] - xi) < 4 * (1 + xi) / math.sqrt(m)
    assert abs(fit["beta_gpd"] - beta) < 4 * beta * math.sqrt(2 * (1 + xi) / m)
    assert fit["threshold"] == u


def test_s3_exceedances_use_a_strict_inequality_and_count_n_u_exactly():
    x = np.array([1.0] * 40 + [2.0] * 30 + [2.5, 2.6, 2.7, 3.0, 3.4, 3.9, 4.2, 5.0, 6.1, 7.7, 9.0, 11.0])
    fit = T.gpd_fit(x, 2.0)
    assert fit["n_exceedances"] == 12 and fit["n_observations"] == len(x)      # the 30 values equal to u are NOT exceedances
    with pytest.raises(MethodRefused, match="only 9 losses exceed"):
        T.gpd_fit(x, 2.7)                                                    # 3.0 ... 11.0 is 9 values: below the minimum of 10


# ================================================================================ S4 VaR
def check_var_closed_form(var_fn):
    """P020 (10) by hand and the exact Pareto identity VaR_p = xm (1-p)^(-1/alpha)."""
    assert var_fn(0.5, 1.0, 2.0, 1000, 50, 0.99) == pytest.approx(2.0 * math.sqrt(5.0), abs=1e-12)    # tail 0.2: 2+2(sqrt5-1)
    assert var_fn(0.25, 1.0, 2.0, 100, 10, 0.95) == pytest.approx(2.0 + 4.0 * (0.5 ** -0.25 - 1.0), abs=1e-12)   # tail 0.5
    assert var_fn(0.0, 1.0, 2.0, 100, 10, 0.95) == pytest.approx(2.0 - math.log(0.5), abs=1e-12)    # exponential limit
    for alpha, xm in ((2.0, 1.0), (3.0, 0.5), (5.0, 2.0)):
        n, nu = 5000, 250
        u = xm * (nu / n) ** (-1.0 / alpha)                      # the Pareto quantile with exceedance probability nu/n
        xi = 1.0 / alpha
        for p in (0.96, 0.99, 0.999):
            assert var_fn(xi, xi * u, u, n, nu, p) == pytest.approx(xm * (1.0 - p) ** (-1.0 / alpha), rel=1e-12)


def test_s4_var_matches_p020_eq_10_by_hand_and_the_exact_pareto_identity():
    check_var_closed_form(T.var_gpd)
    for xi, beta in ((0.4, 1.3), (0.0, 0.7), (-0.25, 2.0), (1.4, 0.9)):
        u, n, nu = 1.5, 800, 40
        for p in (0.96, 0.99, 0.9995):
            v = T.var_gpd(xi, beta, u, n, nu, p)
            assert v == pytest.approx(own_var(xi, beta, u, n, nu, p), rel=1e-12)
            # P(L > v) under the fitted tail model is exactly 1 - p (my own GPD survival function)
            y = v - u
            surv = math.exp(-y / beta) if xi == 0 else (1.0 + xi * y / beta) ** (-1.0 / xi)
            assert (nu / n) * surv == pytest.approx(1.0 - p, rel=1e-10)
    assert T.var_gpd(1e-9, 1.0, 2.0, 1000, 50, 0.99) == pytest.approx(T.var_gpd(0.0, 1.0, 2.0, 1000, 50, 0.99), rel=1e-7)


def test_s4_var_is_monotone_in_the_level_and_refuses_bad_arguments():
    levels = [0.951, 0.96, 0.98, 0.99, 0.999, 0.99999]
    for xi in (-0.3, 0.0, 0.3):
        v = [T.var_gpd(xi, 1.0, 2.0, 1000, 50, p) for p in levels]
        assert v == sorted(v) and v[0] > 2.0
    for p in (0.0, 1.0, -0.1, 1.5):
        with pytest.raises(ValueError) as ei:
            T.var_gpd(0.3, 1.0, 2.0, 1000, 50, p)
        assert not isinstance(ei.value, MethodRefused)           # a caller contract error, not a refusal
    with pytest.raises(ValueError):
        T.var_gpd(0.3, 1.0, 2.0, 100, 150, 0.99)                 # more exceedances than observations
    with pytest.raises(MethodRefused):
        T.var_gpd(0.3, 0.0, 2.0, 1000, 50, 0.99)                 # beta must be positive


def test_s4_the_level_exactly_at_the_bound_reports_the_threshold_as_a_declared_convention():
    """Director convention: at p = 1 - n_u/n eq. (10) reduces to u (the empirical quantile at that level); P020 p.8 states the
    domain strictly (q > 1 - k/n), so the equality case is an AQR convention, not the paper. Only p strictly below is outside."""
    for xi in (-0.2, 0.0, 0.4):
        assert T.var_gpd(xi, 1.3, 2.0, 1000, 50, 0.95) == pytest.approx(2.0, abs=1e-9)


def _bound_panel_run(seed=71):
    """n = 1000 sessions, threshold_quantile 0.99 -> k = 10 exceedances, so the valid-level bound 1 - n_u/n is 0.99 and the
    default headline level 0.95 lies strictly below it (a supported workbench setting)."""
    r = 0.01 * np.random.default_rng(seed).standard_t(4, 1000) / math.sqrt(2.0)
    return T.run(tail_panel(r), _p(threshold_quantile=0.99, gof_n_mc=0, n_boot=50), 5, CostAssumptions())


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-030 DEFECT-1: P020 eq. (10) is valid only for p >= 1 - n_u/n (strict beyond the threshold; the "
                          "equality case is the declared convention VaR = u). For p strictly below it the engine must print no "
                          "VaR/ES number and give an explicit reason naming the bound, while still returning the valid levels. "
                          "It extrapolates the fitted GPD below its own threshold with an empty note")
def test_defect_1_a_level_strictly_below_the_threshold_exceedance_probability_is_not_estimable():
    res = _bound_panel_run()
    s = res.summary
    assert s["k_used"] == 10 and s["n_obs"] == 1000               # precondition: the bound is 0.99
    table = res.artifacts["var_es"].set_index("level")
    row = table.loc[0.95]
    assert pd.isna(row["var"]) and pd.isna(row["es"]), f"level 0.95 printed VaR {row['var']!r} / ES {row['es']!r}"
    assert row["note"] and "0.99" in row["note"], f"no explicit reason naming the bound ({row['note']!r})"
    assert s["var_95"] is None or pd.isna(s["var_95"])            # the headline field must not carry a number either
    assert s["var_99"] is not None and s["var_99"] > s["threshold"] - 1e-12   # the valid level (== bound) is still returned
    # the same at table level, with a deliberately extreme invalid level
    t = T.var_es_table(-0.3, 1.0, 2.0, 1000, 50, [0.5, 0.99]).set_index("level")
    assert pd.isna(t.loc[0.5, "var"]) and t.loc[0.5, "note"] and t.loc[0.99, "var"] > 2.0


# ================================================================================ S5 Expected Shortfall
def check_es_closed_form(es_fn, var_fn):
    v = var_fn(0.5, 1.0, 2.0, 1000, 50, 0.99)
    assert es_fn(v, 0.5, 1.0, 2.0) == pytest.approx(4.0 * math.sqrt(5.0), abs=1e-12)    # beta = xi u: ES = VaR/(1-xi)
    v2 = var_fn(0.25, 1.0, 2.0, 100, 10, 0.95)
    assert es_fn(v2, 0.25, 1.0, 2.0) == pytest.approx(v2 / 0.75 + 0.5 / 0.75, abs=1e-12)
    assert es_fn(v2, 0.25, 1.0, 2.0) == pytest.approx((2.0 + 4.0 * (0.5 ** -0.25 - 1.0) + 0.5) / 0.75, abs=1e-12)
    for alpha in (1.5, 2.0, 4.0):                                # Pareto: ES_p = alpha/(alpha-1) VaR_p
        n, nu, xm = 4000, 200, 1.0
        u, xi = xm * (nu / n) ** (-1.0 / alpha), 1.0 / alpha
        v = var_fn(xi, xi * u, u, n, nu, 0.99)
        assert es_fn(v, xi, xi * u, u) == pytest.approx(alpha / (alpha - 1.0) * v, rel=1e-12)


def test_s5_es_matches_the_derivation_from_p020_eq_14_and_quadrature_of_the_quantile_function():
    check_es_closed_form(T.expected_shortfall_gpd, T.var_gpd)
    for xi, beta in ((-0.3, 1.0), (0.0, 0.8), (0.2, 1.1), (0.5, 0.6)):
        u, n, nu = 1.0, 2000, 100
        for p in (0.96, 0.99):
            v = T.var_gpd(xi, beta, u, n, nu, p)
            es = T.expected_shortfall_gpd(v, xi, beta, u)
            assert es == pytest.approx(own_es(xi, beta, u, n, nu, p), rel=1e-12)
            assert es == pytest.approx(es_by_quadrature(xi, beta, u, n, nu, p), rel=1e-6)
            assert es > v                                        # a loss tail: the shortfall exceeds the quantile


def test_s5_es_is_refused_at_xi_one_or_more_not_replaced_by_a_number_and_the_table_says_why():
    for xi in (1.0, 1.0001, 1.7):
        with pytest.raises(MethodRefused, match="undefined"):
            T.expected_shortfall_gpd(5.0, xi, 1.0, 2.0)
    assert math.isfinite(T.expected_shortfall_gpd(5.0, 0.999, 1.0, 2.0))
    t = T.var_es_table(1.2, 1.0, 2.0, 1000, 50, [0.99])
    assert t.loc[0, "es"] is None and "undefined" in t.loc[0, "note"] and t.loc[0, "var"] > 0
    for bad in (float("nan"), float("inf")):
        with pytest.raises(MethodRefused):
            T.expected_shortfall_gpd(bad, 0.2, 1.0, 2.0)
    with pytest.raises(MethodRefused):
        T.expected_shortfall_gpd(-0.1, 0.2, 1.0, 2.0)            # a non-positive VaR is not a loss


# ================================================================================ S6 end to end on a controlled panel
def test_s6_the_engine_reproduces_my_whole_pipeline_and_labels_units_on_a_controlled_panel():
    rng = np.random.default_rng(404)
    r = 0.01 * rng.standard_t(4, 1500) / math.sqrt(2.0)          # t(4) returns, sd about 1% (fractions, not percent)
    panel = tail_panel(r)
    close = panel.close["A"].to_numpy()
    ret = close[1:] / close[:-1] - 1.0                           # what the engine must be using: simple returns
    assert ret == pytest.approx(r, abs=1e-12)
    res = T.run(panel, _p(gof_n_mc=0, n_boot=50), 7, CostAssumptions())
    s = res.summary
    losses = -ret
    n = len(losses)
    u = own_q7(losses, 0.95)
    k = int(np.sum(losses > u))
    assert s["n_obs"] == n and s["threshold"] == pytest.approx(u, rel=1e-13) and s["k_used"] == k
    assert s["n_exceedances"] == k
    assert s["xi_hill"] == pytest.approx(own_hill(losses, k), rel=1e-11)
    assert s["xi_hill_se_iid"] == pytest.approx(own_hill(losses, k) / math.sqrt(k), rel=1e-11)
    z = sorted(losses, reverse=True)
    assert s["hill_anchor"] == z[k] and s["hill_anchor_is_threshold"] is False and z[k] <= u
    xi_o, beta_o = own_gpd_mle(losses[losses > u] - u)
    assert s["xi_gpd"] == pytest.approx(xi_o, abs=3e-3) and s["beta_gpd"] == pytest.approx(beta_o, rel=3e-3)
    for lvl, key_v, key_e in ((0.95, "var_95", "es_95"), (0.99, "var_99", "es_99")):
        # the engine's table is the closed form at ITS fitted parameters ...
        assert s[key_v] == pytest.approx(own_var(s["xi_gpd"], s["beta_gpd"], u, n, k, lvl), rel=1e-12)
        assert s[key_e] == pytest.approx(own_es(s["xi_gpd"], s["beta_gpd"], u, n, k, lvl), rel=1e-12)
        # ... and with MY maximum-likelihood parameters it lands within the fit tolerance (a wrong n or n_u would not)
        assert s[key_v] == pytest.approx(own_var(xi_o, beta_o, u, n, k, lvl), rel=1.5e-2)
        assert s[key_v] > 0 and 0 < s[key_v] < 0.5               # positive loss FRACTION of position value, not percent
    assert s["var_99"] > s["var_95"] and s["es_95"] > s["var_95"]
    # the 99% VaR of t(4)/sqrt(2) returns is about 0.0345 by the exact t quantile: the fitted tail is of that order
    exact99 = sps.t.ppf(0.99, 4) * 0.01 / math.sqrt(2.0)
    assert 0.5 * exact99 < s["var_99"] < 2.0 * exact99
    assert "LEFT tail of returns" in s["convention"] and "POSITIVE loss magnitudes" in s["convention"]
    assert "0.05 = a 5% loss" in s["convention"] and s["series_label"].startswith("equal-weighted portfolio")
    assert s["gof_status"] == "DESCRIPTIVE_ONLY" and s["ks_pvalue"] is None            # gof_n_mc = 0: nothing inferential
    # the Hill path rows (own Hill at each row's own k and its own (k+1)-th loss as the threshold)
    path = res.artifacts["hill_path"]
    for row in path.itertuples():
        assert row.threshold == z[row.k] and row.xi == pytest.approx(own_hill(losses, row.k), rel=1e-11)
    assert res.artifacts["var_es"]["method"].tolist() == ["gpd", "gpd"]


def test_s6_the_engine_is_unconditional_evt_not_the_mcneil_frey_garch_method():
    """Variant record (DECLARED_VARIANT): permuting the sessions leaves every estimate unchanged, so no volatility
    dynamics, filtering or conditional scaling mu + sigma z_q (P020 eqs. (2)-(3)) is present."""
    rng = np.random.default_rng(88)
    vol = np.where(np.arange(1200) % 200 < 40, 0.04, 0.008)      # clustered volatility: a GARCH filter would matter
    r = vol * rng.standard_normal(1200)
    a = T.run(tail_panel(r), _p(gof_n_mc=0, n_boot=50), 1, CostAssumptions()).summary
    b = T.run(tail_panel(r[rng.permutation(1200)]), _p(gof_n_mc=0, n_boot=50), 1, CostAssumptions()).summary
    for key in ("threshold", "k_used", "xi_hill", "xi_gpd", "beta_gpd", "var_95", "var_99", "es_95", "es_99"):
        assert a[key] == pytest.approx(b[key], rel=1e-9), key


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-030 DEFECT-3 (MEDIUM, presentation): SPEC.limitations never says the engine is unconditional EVT (no "
                          "GARCH filter, P020 p.9) or that its VaR/ES do not respond to current volatility")
def test_defect_3_the_limitations_disclose_unconditional_evt_and_volatility_blindness():
    text = " ".join(T.SPEC.limitations).lower()
    assert "unconditional" in text and "current volatility" in text


# ================================================================================ S7 KS statistic
@pytest.mark.parametrize("xi,beta,seed", [(0.3, 1.0, 10), (-0.15, 2.0, 11), (0.0, 0.5, 12)])
def test_s7_the_ks_statistic_is_the_supremum_distance_to_the_fitted_gpd(xi, beta, seed):
    rng = np.random.default_rng(seed)
    y = own_gpd(xi, beta, 300, rng)
    x = np.concatenate([1.5 * rng.random(100), 2.0 + y])
    fit = T.gpd_fit(x, 2.0)
    assert fit["ks_statistic"] == pytest.approx(own_ks(y, fit["xi_gpd"], fit["beta_gpd"]), abs=1e-12)
    assert 0.0 < fit["ks_statistic"] < 0.2                       # an exact GPD sample is close to its own fit
    assert fit["gof_status"] == "DESCRIPTIVE_ONLY" and fit["ks_pvalue"] is None
    assert "never a naive kstest p-value" in fit["ks_statistic_note"]


def test_s7_the_ks_statistic_hand_value_for_a_known_distribution():
    """For y = (0.5, 1.5) against an exponential(1) CDF G(0.5)=0.3935, G(1.5)=0.7769: D = max(.5-.3935, .3935-0, 1-.7769, .7769-.5)."""
    g1, g2 = 1 - math.exp(-0.5), 1 - math.exp(-1.5)
    hand = max(1 / 2 - g1, g1 - 0.0, 2 / 2 - g2, g2 - 1 / 2)
    assert own_ks(np.array([0.5, 1.5]), 0.0, 1.0) == pytest.approx(hand, abs=1e-15) and hand == pytest.approx(0.3935, abs=1e-4)
    assert T._ks_statistic(np.array([0.5, 1.5]), 0.0, 1.0) == pytest.approx(hand, abs=1e-12)


# ================================================================================ S8 Ljung-Box dependence screen
def test_s8_ljung_box_p_values_equal_my_implementation_and_the_screen_flags_clustering():
    rng = np.random.default_rng(31)
    iid = np.abs(rng.standard_t(3, 600))
    u = float(np.quantile(iid, 0.95))
    rec = T.exceedance_dependence(iid, u)
    ind = (iid > u).astype(float)
    assert rec["ljung_box_p_exceedance"] == pytest.approx(own_ljung_box_p(ind, 10), rel=1e-10)
    assert rec["ljung_box_p_squared_loss"] == pytest.approx(own_ljung_box_p((iid - iid.mean()) ** 2, 10), rel=1e-10)
    assert rec["lag1_autocorr_exceedance"] == pytest.approx(
        float(np.sum((ind - ind.mean())[:-1] * (ind - ind.mean())[1:]) / np.sum((ind - ind.mean()) ** 2)), rel=1e-12)
    # a hand-built cluster: 25 exceedances in one run of 25 inside 600 -> the indicator is strongly autocorrelated
    clustered = np.concatenate([np.full(300, 0.1), np.full(25, 5.0), np.full(275, 0.1)]) + 1e-3 * rng.standard_normal(600)
    rc = T.exceedance_dependence(clustered, 1.0)
    assert rc["dependent"] is True and rc["ljung_box_p_exceedance"] < 1e-6
    assert rc["ljung_box_p_exceedance"] == pytest.approx(own_ljung_box_p((clustered > 1.0).astype(float), 10), rel=1e-9)
    # too few exceedances: UNDETERMINED, no p-value invented
    few = T.exceedance_dependence(iid, float(np.max(iid)) * 0.999)
    assert few["status"] == "UNDETERMINED" and few["ljung_box_p_exceedance"] is None and few["dependent"] is False


def test_s8_the_disclosed_ten_percent_false_alarm_rate_of_the_screen_holds_on_iid_pareto():
    """Declared band: the OR of two nominal-5% tests withholds about 10% of iid samples; accept 0.10 +/- 4 sqrt(.1 .9/R) with
    R = 400 (0.04 to 0.16). This checks the engine's disclosed number, not a calibration of the screen's power."""
    R = 400
    hits = 0
    for rep in range(R):
        x = own_pareto(3.0, 500, np.random.default_rng(5000 + rep))
        hits += T.exceedance_dependence(x, own_q7(x, 0.95))["dependent"]
    rate = hits / R
    assert abs(rate - 0.10) < 4 * math.sqrt(0.1 * 0.9 / R), rate


# ================================================================================ S9 Monte-Carlo p-value mechanics
def test_s9_calibrated_p_values_have_the_permutation_form_are_reproducible_and_withheld_without_a_seed():
    rng = np.random.default_rng(606)
    x = own_pareto(3.0, 500, rng)
    u = own_q7(x, 0.95)
    sel = {"mode": "quantile", "quantile": 0.95}
    f = T.gpd_fit(x, u, selection=sel, n_mc=49, seed=3)
    if f["gof_status"] != "SELECTION_ADJUSTED":                  # fixed seed: asserted so a later change is visible
        pytest.fail(f"unexpected status {f['gof_status']}: {f['gof_note']}")
    b = f["gof_selection_valid_draws"]
    assert b >= 25
    assert (f["ks_pvalue_selection_adjusted"] * (1 + b)) == pytest.approx(round(f["ks_pvalue_selection_adjusted"] * (1 + b)), abs=1e-9)
    assert 1.0 / (1 + b) - 1e-12 <= f["ks_pvalue_selection_adjusted"] <= 1.0
    assert f["ks_pvalue"] == f["ks_pvalue_selection_adjusted"] and f["ks_pvalue_kind"] == "selection_adjusted"
    f2 = T.gpd_fit(x, u, selection=sel, n_mc=49, seed=3)
    assert f2["ks_pvalue_selection_adjusted"] == f["ks_pvalue_selection_adjusted"] and \
        f2["ks_pvalue_fixed_threshold"] == f["ks_pvalue_fixed_threshold"]
    with pytest.raises(MethodRefused, match="seed"):
        T.gpd_fit(x, u, selection=sel, n_mc=49, seed=None)
    # without a rule the generic p-value is the fixed-threshold one and says so
    g = T.gpd_fit(x, u, n_mc=49, seed=3)
    assert g["ks_pvalue_selection_adjusted"] is None and g["ks_pvalue_kind"] == "fixed_threshold"
    assert g["gof_status"] == "FIXED_THRESHOLD_ONLY" and g["ks_pvalue"] == g["ks_pvalue_fixed_threshold"]


# ================================================================================ S10 refusals, registry, labels
@pytest.mark.parametrize("make,exc", [
    (lambda: T.to_losses(np.array([])), MethodRefused),
    (lambda: T.to_losses(np.array([0.01, np.nan])), MethodRefused),
    (lambda: T.to_losses(np.array([0.01, np.inf])), MethodRefused),
    (lambda: T.gpd_fit(np.arange(1.0, 30.0), 25.0), MethodRefused),                       # 4 exceedances
    (lambda: T.gpd_fit(np.concatenate([np.zeros(50), np.full(20, 3.0)]), 1.0), MethodRefused),   # identical exceedances
    (lambda: T.gpd_fit(np.arange(1.0, 100.0), 50.0, n_mc=-1), ValueError),
    (lambda: T.threshold_from_mode(np.arange(1.0, 200.0), "median", 0.9, 20), ValueError),
    (lambda: T.threshold_from_mode(np.arange(1.0, 60.0), "quantile", 0.99, 20), MethodRefused),   # too few above u
    (lambda: T.k_grid(30, 5), MethodRefused),
])
def test_s10_refusals_and_caller_errors(make, exc):
    with pytest.raises(exc):
        make()


def test_s10_the_engine_refuses_through_the_registry_and_the_panel_needs_a_seed():
    panel = tail_panel(0.01 * np.random.default_rng(1).standard_normal(300))
    with pytest.raises(MethodRefused, match="seed"):
        T.run(panel, _p(), None, CostAssumptions())
    with pytest.raises(MethodRefused, match="min_obs"):
        T.run(panel, _p(min_obs=5000), 0, CostAssumptions())
    with pytest.raises(MethodRefused, match="var_levels"):
        T.run(panel, {**_p(), "var_levels": []}, 0, CostAssumptions())
    gap = tail_panel(0.01 * np.random.default_rng(2).standard_normal(700))
    close = gap.close.copy()
    close.iloc[[50, 120], 0] = np.nan                         # two missing closes: returns at t and t+1 are NaN, so 4 rows
    gapped = ResearchPanel(origin="SYNTHETIC", close=close, withheld=gap.withheld)
    port, dropped = T.portfolio_returns(gapped)
    assert dropped == 4 and len(port) == 700 - 4 and port.notna().all()
    res = T.run(gapped, _p(gof_n_mc=0, n_boot=50), 1, CostAssumptions())
    assert res.summary["rows_dropped_gap_or_mask"] == 4 and res.summary["n_obs"] == 696


def test_s10_the_engine_is_reachable_through_the_workbench_and_its_labels_are_honest(tmp_path):
    reg = W.load_engines()
    assert "tails" in reg and reg["tails"][0] is T.SPEC
    spec = T.SPEC
    assert spec.version == "tail-risk/1" and T.GOF_VERSION == "evt-gof/1" and spec.evidence == "IMPLEMENTED"
    assert spec.family == "risk" and spec.uses_costs is False
    assert spec.capability["investment_validated"] == "NO" and spec.capability["production_data_eligible"] == "NO"
    assert any("IID Hill standard error is NOT valid" in s for s in spec.limitations)
    assert any("No investment validation" in s for s in spec.limitations)
    p = {pp.name: pp for pp in spec.params}
    assert p["var_levels"].default == [0.95, 0.99] and p["threshold_quantile"].default == 0.95
    rec, _ = W.run_experiment(QuantHome(tmp_path / "q"), "tails",
                              panel_spec={"kind": "synthetic", "seed": 9, "n_assets": 3, "n_sessions": 600},
                              params={"gof_n_mc": 0, "n_boot": 50}, seed=4)
    assert rec.status == "SUCCEEDED", rec.error
    direct = T.run(_synthetic(9, 3, 600), _p(gof_n_mc=0, n_boot=50), 4, CostAssumptions()).summary
    assert rec.summary["xi_hill"] == pytest.approx(direct["xi_hill"], rel=1e-12)
    assert rec.summary["var_99"] == pytest.approx(direct["var_99"], rel=1e-12)


def _synthetic(seed, n_assets, n_sessions):
    from egxlab.quant.panel import synthetic_panel
    return synthetic_panel(seed=seed, n_assets=n_assets, n_sessions=n_sessions)


# ================================================================================ planted mutations
def test_mut_a_wrong_hill_anchor_is_caught_by_the_hand_check():
    def kth_anchor(x, k):                                         # mutation: anchor at z_(k) instead of z_(k+1)
        return own_hill_kth_variant(x, k), 0.0
    with pytest.raises(AssertionError):
        check_hill_hand_values(kth_anchor)
    check_hill_hand_values(T.hill_estimate)                       # the genuine engine passes the same check


def test_mut_a_sign_error_in_the_loss_conversion_is_caught():
    with pytest.raises(AssertionError):
        check_sign_convention(lambda r: np.asarray(r, dtype=float))   # mutation: losses = +returns
    check_sign_convention(T.to_losses)


def test_mut_a_sign_error_in_the_var_exponent_is_caught_and_so_is_a_wrong_es_denominator():
    def var_pos_exponent(xi, beta, u, n, nu, p):                  # mutation: tail_prob ** (+xi)
        return u + (beta / xi) * (((n / nu) * (1.0 - p)) ** xi - 1.0) if xi else T.var_gpd(xi, beta, u, n, nu, p)
    with pytest.raises(AssertionError):
        check_var_closed_form(var_pos_exponent)

    def es_plus(v, xi, beta, u):                                  # mutation: 1/(1+xi)
        return v / (1.0 + xi) + (beta - xi * u) / (1.0 + xi)
    with pytest.raises(AssertionError):
        check_es_closed_form(es_plus, T.var_gpd)
    check_var_closed_form(T.var_gpd)
    check_es_closed_form(T.expected_shortfall_gpd, T.var_gpd)


def test_mut_the_engine_summary_check_kills_a_patched_hill_anchor(monkeypatch):
    """Patch the engine's own hill_estimate to the k-th anchor and the end-to-end pipeline test must fail."""
    def patched(losses, k):
        return own_hill_kth_variant(losses, k), own_hill_kth_variant(losses, k) / math.sqrt(k)
    monkeypatch.setattr(T, "hill_estimate", patched)
    with pytest.raises(AssertionError):
        test_s6_the_engine_reproduces_my_whole_pipeline_and_labels_units_on_a_controlled_panel()


# ================================================================================ DEFECT-2 non-finite input to the public helpers
def _refuses(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def _with(a, idx, val):
    b = np.arange(1.0, 101.0)
    b[idx] = val
    return b


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-030 DEFECT-2: hill_estimate accepts a non-finite loss and returns NaN/inf as an estimate; "
                          "to_losses refuses non-finite returns, so the engine path is guarded but the public helper is not")
@pytest.mark.parametrize("bad", [np.nan, np.inf])
def test_defect_2_hill_estimate_must_refuse_a_non_finite_loss(bad):
    assert _refuses(lambda: T.hill_estimate(_with(None, 0, bad), 10)), "a non-finite loss produced an estimate"


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-030 DEFECT-2: gpd_fit silently drops a NaN loss (NaN > threshold is False) and fits the rest, "
                          "reporting n_observations that include the NaN")
def test_defect_2_gpd_fit_must_refuse_a_nan_loss():
    assert _refuses(lambda: T.gpd_fit(_with(None, 0, np.nan), 80.0)), "a NaN loss was silently dropped"


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-030 DEFECT-2: hill_path keeps a NaN Hill index, a finite bootstrap interval and an empty note for a "
                          "series containing NaN")
def test_defect_2_hill_path_must_refuse_or_explain_a_nan_loss():
    x = _with(None, 0, np.nan)
    try:
        df = T.hill_path(x, [10], block_len=5.0, n_boot=50, level=0.9, seed=1)
    except ValueError:
        return
    row = df.iloc[0]
    assert (row["xi"] is None or pd.isna(row["xi"])) and row["note"], \
        f"xi={row['xi']!r} ci=({row['ci_low']!r},{row['ci_high']!r}) note={row['note']!r}"


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-030 DEFECT-2: exceedance_dependence reports status SCREENED for a series containing NaN")
def test_defect_2_exceedance_dependence_must_refuse_or_not_screen_a_nan_loss():
    x = np.abs(np.random.default_rng(3).standard_normal(400))
    x[5] = np.nan
    try:
        rec = T.exceedance_dependence(x, 1.5)
    except ValueError:
        return
    assert rec["status"] != "SCREENED" and rec["note"], f"status {rec['status']!r}"
