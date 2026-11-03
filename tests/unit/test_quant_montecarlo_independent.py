"""T-031 independent verification of ``egxlab.quant.montecarlo`` (``montecarlo-risk/1``).

Synthetic or hand-built data only. Every expected value is an exact distribution (lognormal, binomial, Student-t), a hand
calculation, or an independent numpy implementation written in this file. No expected value is taken from engine output
and the engine is never its own oracle. Specification and acceptance bands were frozen first in
``docs/tasks/T-031-montecarlo-independent-verification.md``.

Source pins (read for the specification; this module opens none of them)
  P001 Metropolis & Ulam, JASA 44(247) 1949, 335-341, SHA-256 c5ea659721e67d4d5b84fbc375f08a349cf18ac09872ef39d1c0ef0f5db931a1.
       Supports only: a finite-sample estimate is within limits "only with great probability" (printed p. 336), draws come
       from stated probabilities (p. 337), a prescribed density by ``y = g(x)`` of a uniform draw (p. 340), and an error
       estimate is not available in general (p. 341). It gives no standard-error formula: the SE, the 4-SE acceptance
       band and its false-alarm rate below are this verifier's own declared design.
  P003 Uhlenbeck & Ornstein, Phys. Rev. 36 (1930) 823, SHA-256 3b9d4f5cd6cceb1cbb4bdff132844a889d6622ddf87decd0e0207c028b81ee35.
       Supports only: Einstein's free-particle displacement is Gaussian with variance linear in time (eq. (1), eq. (7)),
       used for "a sum of independent Gaussian increments is Gaussian with variance linear in the step count".
  P027 Black & Scholes, J. Political Economy 81(3) 1973, 637-654, SHA-256 6dae2f2f588aa9f296d01f8f3817a848c67171fcf82662cd86140052a6304794.
       Supports only: assumption (b), printed p. 640: continuous-time random walk with constant variance rate of the
       return, so prices at the end of any finite interval are lognormal. The identities ``ln S_T ~ N(ln S_0 + (mu -
       sigma^2/2) T, sigma^2 T)`` and ``E[S_T] = S_0 exp(mu T)`` are NOT in the paper: they are derived in the task file.
  AQR conventions with no paper equation (verified by derivation): the sample mean of LOG returns is used as the log-drift
  (no second ``-sigma^2/2``), 252 sessions per year, stationary-bootstrap block scheme restricted to gap-free runs,
  daily-rebalanced portfolio for the historical worst window, loss-positive empirical VaR/ES.

Acceptance bands (declared before running): ``|estimate - truth| <= 4 SE`` with SE from the EXACT distribution; two-sided
4-sigma false-alarm probability 6.3e-5 per comparison for a fresh seed (seeds are fixed here, so every test is deterministic).
Family-wise (Bonferroni) over about 50 distinct 4-SE comparisons plus 4 tests at p < 1e-4 (3 KS, 1 chi-square): about 3.6e-3;
it matters only if a seed or the numpy stream changes. Tolerances that are NOT 4 SE of an exact law and were NOT
pre-registered (post-registration design choices, each explained where used): bootstrap join allowance 0.02, lag-1 0.015,
bootstrap mean SE x sqrt(2 block_len), t correlation SE x 1.5, dependence 0.01, drawdown SE from the sample frequency,
DEFECT-2 uniform band 0.01.

Claim -> test map
  test_gbm_*           lognormal moments, quantiles, log-variance, breach probability, portfolio moments (normal)
  test_student_t_*     same variance as the normal, exact scaled-t marginal tail frequencies, shared chi-square correlation
  test_aggregation_*   sum of Gaussian increments: variance linear in k, mean path exp(k (m + s^2/2)) (P003 eq. (1) idea)
  test_constant_mix_*  periodic rebalancing against an exact product-moment oracle
  test_seed_*, test_no_antithetic_*  reproducibility, seed independence, global state, independent pairs
  test_invariance_*    price scale and initial value
  test_causality_*     the result depends only on the rows supplied
  test_bootstrap_*     start law, join rate 1+(H-1)p, lag-1 property (1-p) rho, gap respect
  test_var_es_*, test_drawdown_*, test_stress_*  risk statistics by hand, exact tails, brute force, independent simulation
  test_refusals_*, test_registry_and_labels_*    refusals, registry reachability, rule 9 labelling
  test_mutation_*      planted wrong implementations are caught by the same oracle
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from egxlab.quant import montecarlo as MC
from egxlab.quant import workbench as WB
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions, synthetic_panel

V0 = 1_000_000.0                       # initial_value used throughout
FEE = 2.0                              # owner-flat-egp2: EGP 2 per order (asserted in test_cost_contract)
W0 = V0 - FEE                          # one asset bought at the start, zero spread
Z4 = 4.0                               # acceptance band: 4 standard errors (false alarm 6.3e-5 per comparison)


def _p(**kw):
    return WB.validate_params(MC.SPEC, kw)


def panel_from_returns(r, p0=20.0, withheld=None):
    """Hand-built panel whose simple close-to-close returns are exactly ``r`` (T x n) from the second session on."""
    r = np.asarray(r, dtype=float)
    r = r.reshape(len(r), -1)
    close = np.vstack([np.full(r.shape[1], p0), p0 * np.cumprod(1.0 + r, axis=0)])
    cols = [f"H{i + 1:02d}" for i in range(r.shape[1])]
    idx = pd.Index(sun_thu_sessions(date(2024, 1, 7), len(close)), name="session")
    wh = np.zeros(close.shape, dtype=bool) if withheld is None else withheld
    return ResearchPanel("SYNTHETIC", pd.DataFrame(close, index=idx, columns=cols),
                         pd.DataFrame(wh, index=idx, columns=cols))


def own_moments(panel):
    """m (per-asset mean of log returns) and S (covariance, ddof 1) by plain numpy on the closes, complete rows only."""
    c = panel.close.to_numpy(dtype=float)
    lr = np.diff(np.log(c), axis=0)
    lr = lr[~np.isnan(lr).any(axis=1)]
    return lr.mean(axis=0), np.atleast_2d(np.cov(lr, rowvar=False)), lr


# ------------------------------------------------------------------------------------------- exact lognormal helpers
def ln_mean(a, b2):
    return math.exp(a + b2 / 2)


def ln_var(a, b2):
    return math.exp(2 * a + b2) * math.expm1(b2)


def oracle_failures(panel, method, *, h=60, n=50_000, seed=11, t_df=12.0):
    """Names of the exact-distribution checks (single asset, buy and hold) that the scenario generator FAILS, using
    ``MC.scenarios`` as the module currently defines it (so a planted mutation is seen)."""
    m, S, _ = own_moments(panel)
    m, s2 = float(m[0]), float(S[0, 0])
    p = _p(method=method, horizon=h, n_paths=n, t_df=t_df, initial_value=V0)
    R, _ = MC.scenarios(panel, p, np.random.default_rng(seed))
    R = R[:, :, :1]                                                               # first asset only, fully invested
    W, _ = MC.wealth_paths(R, np.array([1.0]), p, CostAssumptions())
    ratio = W[:, -1] / W[:, 0]
    y = np.log(ratio)
    bad = []
    a, b2 = h * m, h * s2
    se_mean = math.sqrt(ln_var(a, b2) / n)
    # E[exp(t-distributed)] is infinite (a t law has no moment generating function): the ratio-mean oracle is normal-only
    if method == "parametric_normal" and abs(ratio.mean() - ln_mean(a, b2)) > Z4 * se_mean:
        bad.append("mean of W_T/W_0")
    if abs(y.mean() - a) > Z4 * math.sqrt(b2 / n):
        bad.append("mean of ln(W_T/W_0)")
    if abs(y.var(ddof=1) - b2) > Z4 * b2 * math.sqrt(2.0 / (n - 1)):
        bad.append("variance of ln(W_T/W_0)")
    return bad


# ================================================================================================= A. exact GBM oracles
def test_gbm_terminal_moments_quantiles_and_breach_probability_match_the_exact_lognormal():
    panel = synthetic_panel(seed=21, n_assets=1, n_sessions=700, drift_ann=0.10, vol_ann=0.30)
    m, S, _ = own_moments(panel)
    m, s2, h, n = float(m[0]), float(S[0, 0]), 60, 50_000
    a, b = h * m, math.sqrt(h * s2)
    assert oracle_failures(panel, "parametric_normal", h=h, n=n) == []
    res = MC.run(panel, _p(method="parametric_normal", horizon=h, n_paths=n, initial_value=V0, loss_threshold=0.1),
                 5, CostAssumptions())
    k = W0 / V0
    s = res.summary
    # mean of the terminal return: E = k exp(a + b^2/2) - 1,  SE = k sd(ratio)/sqrt(n)
    se = k * math.sqrt(ln_var(a, b * b) / n)
    assert abs(s["terminal_return_mean"] - (k * ln_mean(a, b * b) - 1)) <= Z4 * se
    # quantiles of W_T: v0 exp(a + b z_q); SE of a sample quantile = sqrt(q(1-q)/n) / f(q_true), f_W(w) = phi(z)/(b w)
    bands = res.artifacts["wealth_bands"]
    for q, col in ((0.05, "p5"), (0.25, "p25"), (0.5, "p50"), (0.75, "p75"), (0.95, "p95")):
        z = sps.norm.ppf(q)
        truth = W0 * math.exp(a + b * z)
        se_q = math.sqrt(q * (1 - q) / n) * b * truth / sps.norm.pdf(z)
        assert abs(bands[col].iloc[-1] - truth) <= Z4 * se_q, col
    # breach probability P(W_T/V <= 1 - L) = Phi((ln((1-L) V / W0) - a) / b) : a simulated frequency compared with an exact value
    L = 0.1
    pr = sps.norm.cdf((math.log((1 - L) * V0 / W0) - a) / b)
    assert 0.05 < pr < 0.6                                                        # the comparison has power
    assert abs(s["breach_terminal_loss_freq"] - pr) <= Z4 * math.sqrt(pr * (1 - pr) / n)


def test_gbm_log_variance_scales_with_horizon_and_the_drift_is_the_estimated_log_mean():
    panel = synthetic_panel(seed=22, n_assets=1, n_sessions=500, drift_ann=0.3, vol_ann=0.45)
    m, S, _ = own_moments(panel)
    m, s2 = float(m[0]), float(S[0, 0])
    assert abs(m) > 1e-4                                                          # a non-trivial drift, so the check has power
    for h in (1, 7, 60):
        p = _p(method="parametric_normal", horizon=h, n_paths=40_000, initial_value=V0)
        R, _ = MC.scenarios(panel, p, np.random.default_rng(30 + h))
        W, _ = MC.wealth_paths(R, np.array([1.0]), p, CostAssumptions())
        y = np.log(W[:, -1] / W[:, 0])
        n = len(y)
        assert abs(y.mean() - h * m) <= Z4 * math.sqrt(h * s2 / n), h
        assert abs(y.var(ddof=1) - h * s2) <= Z4 * h * s2 * math.sqrt(2.0 / (n - 1)), h
        # P003-style aggregation: a sum of h independent Gaussian increments is Gaussian (Kolmogorov-Smirnov, declared
        # p < 1e-4 as failure; with ~ one run per h the false-alarm rate is <= 3e-4)
        assert sps.kstest((y - h * m) / math.sqrt(h * s2), "norm").pvalue > 1e-4, h


def test_gbm_two_asset_portfolio_with_cash_matches_the_exact_covariance_formulas():
    panel = synthetic_panel(seed=23, n_assets=2, n_sessions=600, corr=0.6, vol_ann=0.35, drift_ann=0.12)
    m, S, _ = own_moments(panel)
    h, n, cw = 40, 50_000, 0.2
    p = _p(method="parametric_normal", horizon=h, n_paths=n, initial_value=V0, cash_weight=cw)
    w = np.full(2, (1 - cw) / 2)
    assert np.allclose(MC.target_weights(panel, p), w)
    R, _ = MC.scenarios(panel, p, np.random.default_rng(3))
    W, _ = MC.wealth_paths(R, w, p, CostAssumptions())
    v0 = W[0, 0]
    assert v0 == pytest.approx(V0 - 2 * FEE)                                      # EGP 2 per asset bought, cash is not bought
    e_i = np.exp(h * (m + np.diag(S) / 2))
    truth_mean = v0 * (w @ e_i + cw)
    cov = np.array([[math.exp(h * (m[i] + m[j]) + h * (S[i, i] + S[j, j]) / 2) * math.expm1(h * S[i, j])
                     for j in range(2)] for i in range(2)])
    se = v0 * math.sqrt(float(w @ cov @ w) / n)
    assert abs(W[:, -1].mean() - truth_mean) <= Z4 * se
    # exact variance of the terminal wealth (SE of a sample variance from the exact 4th central moment is awkward, so the
    # cheap exact check is on the log of one asset: its variance is h * S_ii)
    y0 = np.log1p(R[:, :, 0]).sum(axis=1)
    assert abs(y0.var(ddof=1) - h * S[0, 0]) <= Z4 * h * S[0, 0] * math.sqrt(2.0 / (n - 1))
    # the cross-asset covariance of the log increments is h * S_01
    y1 = np.log1p(R[:, :, 1]).sum(axis=1)
    c01 = float(np.cov(y0, y1)[0, 1])
    se_c = math.sqrt((h * S[0, 0]) * (h * S[1, 1]) * (1 + (S[0, 1] ** 2) / (S[0, 0] * S[1, 1])) / (n - 1))
    assert abs(c01 - h * S[0, 1]) <= Z4 * se_c


def test_student_t_keeps_the_variance_and_has_the_exact_scaled_t_marginal():
    panel = synthetic_panel(seed=24, n_assets=2, n_sessions=700, corr=0.5, vol_ann=0.3)
    m, S, _ = own_moments(panel)
    df, h, n = 12.0, 60, 20_000
    assert oracle_failures(panel, "parametric_t", h=h, n=50_000, t_df=df) == []
    p = _p(method="parametric_t", horizon=h, n_paths=n, t_df=df)
    R, gen = MC.scenarios(panel, p, np.random.default_rng(8))
    step = np.log1p(R[:, :, 0]).ravel() - m[0]
    N = len(step)
    exk = 6.0 / (df - 4.0)                                                        # exact excess kurtosis of a t_df
    assert abs(step.var(ddof=1) - S[0, 0]) <= Z4 * S[0, 0] * math.sqrt((exk + 2.0) / N)
    sd = math.sqrt(S[0, 0])
    scale = math.sqrt((df - 2.0) / df)                                            # z = sd * scale * T_df
    for c in (-2.5, -1.0, 1.0, 2.5):                                              # P(step <= c sd), exact
        pr = sps.t.cdf(c / scale, df)
        assert abs(np.mean(step <= c * sd) - pr) <= Z4 * math.sqrt(pr * (1 - pr) / N), c
    # tails are genuinely heavier than the normal (the claimed purpose of parametric_t)
    assert np.mean(step <= -3.0 * sd) > sps.norm.cdf(-3.0) * 1.5
    # one chi-square per (path, step) shared by the assets: the cross-asset correlation of the steps equals the input
    s1 = np.log1p(R[:, :, 1]).ravel() - m[1]
    r_true = S[0, 1] / math.sqrt(S[0, 0] * S[1, 1])
    assert abs(np.corrcoef(step, s1)[0, 1] - r_true) <= Z4 * (1 - r_true ** 2) / math.sqrt(N) * 1.5
    assert "PARAMETRIC ASSUMPTION" in gen["label"] and gen["estimation_rows"] == len(own_moments(panel)[2])


def test_gen_description_matches_own_estimates_and_annualisation_is_252_sessions():
    panel = synthetic_panel(seed=25, n_assets=3, n_sessions=400, vol_ann=0.25)
    m, S, lr = own_moments(panel)
    _, gen = MC.scenarios(panel, _p(method="parametric_normal", n_paths=100, horizon=5), np.random.default_rng(0))
    assert np.allclose(gen["mean_log_return"], m, rtol=1e-9, atol=1e-15)
    assert np.allclose(gen["vol_ann"], np.sqrt(np.diag(S) * 252.0), rtol=1e-9)
    assert gen["estimation_rows"] == len(lr)
    assert MC.PPY == 252


# =============================================================================================== B. aggregation in time
def test_aggregation_mean_path_follows_exp_k_m_plus_half_s2_at_every_step():
    panel = synthetic_panel(seed=26, n_assets=1, n_sessions=600, drift_ann=0.2, vol_ann=0.4)
    m, S, _ = own_moments(panel)
    m, s2, h, n = float(m[0]), float(S[0, 0]), 60, 50_000
    res = MC.run(panel, _p(method="parametric_normal", horizon=h, n_paths=n, initial_value=V0), 4, CostAssumptions())
    bands = res.artifacts["wealth_bands"]
    assert bands["mean"].iloc[0] == pytest.approx(W0)
    for k in (1, 5, 20, 60):                                                      # 8 comparisons (mean and median): family false alarm <= 5.1e-4
        a, b2 = k * m, k * s2
        assert abs(bands["mean"].iloc[k] - W0 * ln_mean(a, b2)) <= Z4 * W0 * math.sqrt(ln_var(a, b2) / n), k
        assert abs(bands["p50"].iloc[k] - W0 * math.exp(a)) <= Z4 * math.sqrt(0.25 / n) * math.sqrt(b2) * W0 * math.exp(a) \
            / sps.norm.pdf(0.0), k


def test_aggregation_run_is_the_composition_of_scenarios_and_wealth_paths():
    panel = synthetic_panel(seed=27, n_assets=2, n_sessions=400)
    p = _p(method="parametric_normal", horizon=30, n_paths=400, initial_value=V0)
    R, _ = MC.scenarios(panel, p, np.random.default_rng(6))
    W, _ = MC.wealth_paths(R, MC.target_weights(panel, p), p, CostAssumptions())
    res = MC.run(panel, p, 6, CostAssumptions())
    assert res.summary["terminal_return_mean"] == pytest.approx(float((W[:, -1] / V0 - 1).mean()), rel=1e-12)
    assert np.allclose(res.artifacts["wealth_bands"]["p50"].to_numpy(), np.percentile(W, 50, axis=0), rtol=1e-12)


def test_constant_mix_rebalancing_matches_the_exact_product_moment_oracle():
    panel = synthetic_panel(seed=28, n_assets=1, n_sessions=500, drift_ann=0.15, vol_ann=0.5)
    m, S, _ = own_moments(panel)
    m, s2, h, n, w = float(m[0]), float(S[0, 0]), 40, 50_000, 0.5
    V = 1e10                                                                      # the EGP 2 fees are ~1e-10 of the portfolio
    p = _p(method="parametric_normal", horizon=h, n_paths=n, initial_value=V, cash_weight=0.5,
           rebalance="periodic", rebalance_every=1)
    R, _ = MC.scenarios(panel, p, np.random.default_rng(9))
    W, info = MC.wealth_paths(R, np.array([w]), p, CostAssumptions())
    ratio = W[:, -1] / W[:, 0]
    e1 = 1 - w + w * math.exp(m + s2 / 2)                                         # E[G], G = 1 - w + w e^X
    e2 = (1 - w) ** 2 + 2 * w * (1 - w) * math.exp(m + s2 / 2) + w * w * math.exp(2 * m + 2 * s2)
    mean, var = e1 ** h, e2 ** h - e1 ** (2 * h)
    assert abs(ratio.mean() - mean) <= Z4 * math.sqrt(var / n)
    # costs paid = initial purchase (EGP 2) + one EGP 2 fee for each of the 39 rebalances; the initial purchase alone is FEE
    assert info["rebalance_costs_mean"] > FEE + 0.9 * FEE * (h - 1)
    bh = _p(method="parametric_normal", horizon=h, n_paths=n, initial_value=V, cash_weight=0.5)
    Wb, _ = MC.wealth_paths(R, np.array([w]), bh, CostAssumptions())
    mean_bh = 1 - w + w * math.exp(h * (m + s2 / 2))                              # buy and hold has a different exact mean
    var_bh = w * w * ln_var(h * m, h * s2)
    assert abs((Wb[:, -1] / Wb[:, 0]).mean() - mean_bh) <= Z4 * math.sqrt(var_bh / n)
    # variance of the constant-mix ratio: exact raw moments r_j = (E G^j)^h, G = 1 - w + w e^X, X ~ N(m, s2)
    def eg(j):
        return sum(math.comb(j, i) * (1 - w) ** (j - i) * w ** i * math.exp(i * m + i * i * s2 / 2) for i in range(j + 1))
    r1, r2, r3, r4 = (eg(j) ** h for j in (1, 2, 3, 4))
    var_exact = r2 - r1 * r1
    mu4 = r4 - 4 * r3 * r1 + 6 * r2 * r1 * r1 - 3 * r1 ** 4
    assert var_exact == pytest.approx(var, rel=1e-9)
    assert abs(ratio.var(ddof=1) - var_exact) <= Z4 * math.sqrt((mu4 - var_exact ** 2) / n)


# ======================================================================================= C. seeds and variance reduction
def test_seed_reproducible_independent_and_not_driven_by_global_state():
    panel = synthetic_panel(seed=29, n_assets=2, n_sessions=300)
    for method in ("parametric_normal", "parametric_t", "historical_block"):
        p = _p(method=method, horizon=25, n_paths=2_000)
        np.random.seed(1)
        a, _ = MC.scenarios(panel, p, np.random.default_rng(100))
        np.random.seed(999)
        b, _ = MC.scenarios(panel, p, np.random.default_rng(100))
        c, _ = MC.scenarios(panel, p, np.random.default_rng(101))
        assert np.array_equal(a, b), method                                       # same seed: bit-identical, whatever np.random did
        assert not np.array_equal(a, c), method
        if method != "historical_block":                                          # parametric draws from two seeds are uncorrelated
            x, y = np.log1p(a).ravel(), np.log1p(c).ravel()
            assert abs(np.corrcoef(x, y)[0, 1]) <= Z4 / math.sqrt(len(x))
    r1 = MC.run(panel, _p(horizon=25, n_paths=500), 5, CostAssumptions())
    r2 = MC.run(panel, _p(horizon=25, n_paths=500), 5, CostAssumptions())
    assert r1.summary == r2.summary and r1.artifacts["wealth_bands"].equals(r2.artifacts["wealth_bands"])


def test_no_antithetic_variance_reduction_is_declared_and_draws_are_independent_pairs():
    assert not [x.name for x in MC.SPEC.params if "antithetic" in x.name or "variate" in x.name]
    panel = synthetic_panel(seed=30, n_assets=1, n_sessions=500)
    m, S, _ = own_moments(panel)
    R, _ = MC.scenarios(panel, _p(method="parametric_normal", horizon=10, n_paths=40_000), np.random.default_rng(2))
    L = np.log1p(R[:, :, 0]) - m[0]
    n = len(L)
    for x, y in ((L[0::2, 0], L[1::2, 0]), (L[: n // 2, 0], L[n // 2:, 0])):       # path 2k vs 2k+1, and path k vs k+n/2
        assert abs(np.corrcoef(x, y)[0, 1]) <= Z4 / math.sqrt(len(x))
    assert not np.allclose(L[0::2], -L[1::2])                                     # no mirrored pairs
    ac = np.corrcoef(L[:, :-1].ravel(), L[:, 1:].ravel())[0, 1]                   # steps are uncorrelated (i.i.d.)
    assert abs(ac) <= Z4 / math.sqrt(L[:, :-1].size)


# ============================================================================================= D. invariance properties
def _numeric_equal(a, b, rel=1e-9):
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_numeric_equal(a[k], b[k], rel) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(_numeric_equal(x, y, rel) for x, y in zip(a, b))
    if isinstance(a, float) and isinstance(b, float):
        return (math.isnan(a) and math.isnan(b)) or a == pytest.approx(b, rel=rel, abs=1e-14)
    return a == b


def test_invariance_to_price_scale_for_every_generator():
    base = synthetic_panel(seed=31, n_assets=3, n_sessions=350, missing_prob=0.01, mask_prob=0.01)
    scaled = ResearchPanel(base.origin, base.close * 37.5, base.withheld, base.volume, base.knowledge, base.provenance)
    for method in ("historical_block", "parametric_normal", "parametric_t"):
        p = _p(method=method, horizon=40, n_paths=600)
        a = MC.run(base, p, 12, CostAssumptions(spread_bps=5.0))
        b = MC.run(scaled, p, 12, CostAssumptions(spread_bps=5.0))
        sa = {k: v for k, v in a.summary.items()}
        assert _numeric_equal(sa, b.summary), method
        assert _numeric_equal(a.artifacts["stresses"].to_dict("list"), b.artifacts["stresses"].to_dict("list")), method


def test_invariance_to_initial_value_for_the_buy_and_hold_ratio_and_to_volume():
    panel = synthetic_panel(seed=32, n_assets=2, n_sessions=300)
    p1 = _p(method="parametric_normal", horizon=30, n_paths=500, initial_value=1e6, cash_weight=0.3)
    p2 = _p(method="parametric_normal", horizon=30, n_paths=500, initial_value=7.3e8, cash_weight=0.3)
    cost = CostAssumptions(cash_rate_annual=0.1)
    R, _ = MC.scenarios(panel, p1, np.random.default_rng(1))
    w = MC.target_weights(panel, p1)
    W1, _ = MC.wealth_paths(R, w, p1, cost)
    W2, _ = MC.wealth_paths(R, w, p2, cost)
    assert np.allclose(W1 / W1[:, :1], W2 / W2[:, :1], rtol=1e-12)
    no_vol = ResearchPanel(panel.origin, panel.close, panel.withheld, None, panel.knowledge, panel.provenance)
    assert MC.run(panel, p1, 3, cost).summary == MC.run(no_vol, p1, 3, cost).summary   # volume is not an input


# ================================================================================================= E. causal use of history
def test_causality_result_depends_only_on_the_rows_supplied():
    base = synthetic_panel(seed=33, n_assets=2, n_sessions=500)
    cut_at = base.sessions[399]
    close_b = base.close.copy()
    rng = np.random.default_rng(0)
    close_b.iloc[400:] = close_b.iloc[400:].to_numpy() * np.exp(np.cumsum(rng.normal(0, 0.1, (100, 2)), axis=0))   # other future
    other = ResearchPanel(base.origin, close_b, base.withheld, base.volume, base.knowledge, base.provenance)
    for method in ("historical_block", "parametric_normal", "parametric_t"):
        p = _p(method=method, horizon=30, n_paths=500)
        a = MC.run(base.subset(end=cut_at), p, 4, CostAssumptions())
        b = MC.run(other.subset(end=cut_at), p, 4, CostAssumptions())
        assert a.summary == b.summary and a.artifacts["stresses"].equals(b.artifacts["stresses"]), method
        full = MC.run(base, p, 4, CostAssumptions())                              # the engine does use whatever rows it is given
        assert full.summary != a.summary, method
        # a panel built only from the same 399 returns (other closes, volume, provenance) gives the same numbers
        rebuilt = panel_from_returns(base.returns().to_numpy()[1:400], p0=1.0)
        c = MC.run(rebuilt, p, 4, CostAssumptions())
        assert _numeric_equal(a.summary, c.summary, 1e-9), method
        assert _numeric_equal(a.artifacts["stresses"].to_dict("list"), c.artifacts["stresses"].to_dict("list"), 1e-9), method


def test_causality_masked_and_gap_rows_are_excluded_from_calibration():
    r = np.random.default_rng(5).normal(0.001, 0.02, (300, 2))
    wh = np.zeros((301, 2), dtype=bool)
    wh[50:60, 0] = True                                                           # withheld returns in asset 0
    pn = panel_from_returns(r, withheld=wh)
    close = pn.close.copy()
    close.iloc[100, 1] = np.nan                                                   # a gap in asset 1: NaN return at 100 and 101
    pn = ResearchPanel(pn.origin, close, pn.withheld)
    c = close.to_numpy()
    lr = np.diff(np.log(c), axis=0)
    drop = np.isnan(lr).any(axis=1)
    drop[49:59] = True                                                            # row i of lr is the return into session i+1
    keep = lr[~drop]
    _, gen = MC.scenarios(pn, _p(method="parametric_normal", n_paths=100, horizon=5), np.random.default_rng(0))
    assert gen["estimation_rows"] == len(keep)
    assert np.allclose(gen["mean_log_return"], keep.mean(axis=0), rtol=1e-9, atol=1e-15)
    assert np.allclose(gen["vol_ann"], np.std(keep, axis=0, ddof=1) * math.sqrt(252), rtol=1e-9)


# ================================================================================================= F. stationary bootstrap
def test_bootstrap_start_row_is_uniform_over_usable_rows_only():
    runs = [(0, 2), (5, 5)]
    idx, new = MC.run_respecting_indices(runs, 4, 3.0, 40_000, np.random.default_rng(0))
    counts = np.bincount(idx[:, 0], minlength=7)
    assert counts[3] == counts[4] == counts[6] == 0 and new[:, 0].all()
    assert sps.chisquare(counts[[0, 1, 2, 5]], [10_000] * 4).pvalue > 1e-4        # uniform on the 4 usable rows
    with pytest.raises(ValueError, match="no usable run"):
        MC.run_respecting_indices([], 4, 3.0, 10, np.random.default_rng(0))


def test_bootstrap_join_rate_follows_one_plus_h_minus_one_times_p_for_one_run_much_longer_than_the_block():
    """The 1 + (H-1)p formula is for ONE run much longer than block_len. With many short runs joins are more frequent
    (reviewer probe: 23.2 against 6.9 for runs of 5): see DEFECT-2."""
    h, n, bl = 200, 4_000, 10.0
    p = 1 / bl
    idx, new = MC.run_respecting_indices([(0, 19_999)], h, bl, n, np.random.default_rng(1))
    joins = new.sum(axis=1)
    se = math.sqrt((h - 1) * p * (1 - p) / n)
    # 0.02 allowance: blocks cut by the run end add a few joins (probability ~ mean block / run length per block)
    assert abs(joins.mean() - (1 + (h - 1) * p)) <= Z4 * se + 0.02
    cont = ~new[:, 1:]
    assert np.all(idx[:, 1:][cont] == idx[:, :-1][cont] + 1)                      # inside a block rows are adjacent


def test_bootstrap_lag1_autocorrelation_is_one_minus_p_times_the_sample_value():
    e = np.random.default_rng(34).normal(0, 0.01, 3_000)
    ar = np.zeros(3_000)
    for t in range(1, 3_000):
        ar[t] = 0.5 * ar[t - 1] + e[t]                                             # AR(1), phi = 0.5, built here
    panel = panel_from_returns(ar)
    r = panel.returns().to_numpy(dtype=float)[:, 0]
    r = r[~np.isnan(r)]
    mu, v = r.mean(), r.var()
    rho_hat = (np.mean(r[:-1] * r[1:]) - mu * mu) / v
    assert rho_hat > 0.2                                                          # strongly persistent sample: the test has power
    h, n, bl = 250, 2_000, 10.0
    idx, _ = MC.run_respecting_indices(panel.valid_blocks(), h, bl, n, np.random.default_rng(2))
    x = panel.returns().to_numpy(dtype=float)[:, 0][idx]
    got = np.corrcoef(x[:, :-1].ravel(), x[:, 1:].ravel())[0, 1]
    # declared tolerance 0.015: ~10 x the i.i.d. SE 1/sqrt(5e5) because pairs inside a block are dependent; the wrong
    # alternatives (i.i.d. bootstrap: 0, no joins: rho_hat) are 0.2+ away
    assert abs(got - (1 - 1 / bl) * rho_hat) <= 0.015
    assert abs(got - 0.0) > 0.1 and abs(got - rho_hat) > 0.01


def test_bootstrap_marginal_mean_equals_the_usable_sample_mean_on_iid_data_with_long_runs():
    """Holds only because the synthetic returns are i.i.d. and do not depend on their position inside a run; it is NOT a
    property of the generator (see DEFECT-2 below for rows near a gap)."""
    panel = synthetic_panel(seed=35, n_assets=2, n_sessions=800, mask_prob=0.02, missing_prob=0.01)
    p = _p(method="historical_block", horizon=100, n_paths=3_000, block_len=8.0)
    R, gen = MC.scenarios(panel, p, np.random.default_rng(3))
    runs = panel.valid_blocks()
    rr = panel.returns().to_numpy(dtype=float)
    pool = np.vstack([rr[a:b + 1] for a, b in runs])
    assert gen["usable_rows"] == len(pool) and gen["usable_runs"] == len(runs)
    sd = pool.std(axis=0, ddof=1)
    # block bootstrap steps are dependent in blocks: inflate the i.i.d. SE by sqrt(2 * block_len) (declared, conservative)
    se = sd / math.sqrt(R.shape[0] * R.shape[1]) * math.sqrt(2 * 8.0)
    assert np.all(np.abs(R.reshape(-1, 2).mean(axis=0) - pool.mean(axis=0)) <= Z4 * se)


# ================================================================================================ G. risk statistics
def test_var_es_by_hand_on_a_discrete_sample():
    x = np.array([-.10, -.08, -.06, -.04, -.02, 0, .02, .04, .06, .08, .10])
    v, e = MC.var_es(x, 0.75)                                                      # position 10*0.25 = 2.5 -> q = -0.05, tail {-.10,-.08,-.06}
    assert v == pytest.approx(0.05) and e == pytest.approx(0.08)
    v, e = MC.var_es(x, 0.85)                                                      # position 1.5 -> q = -0.07, tail {-.10,-.08}
    assert v == pytest.approx(0.07) and e == pytest.approx(0.09)
    v, e = MC.var_es(np.full(50, 0.01), 0.95)                                      # a constant gain: loss-positive VaR is negative
    assert v == pytest.approx(-0.01) and e == pytest.approx(-0.01)


def test_var_es_horizon_matches_exact_lognormal_tail_formulas():
    panel = synthetic_panel(seed=36, n_assets=1, n_sessions=600, drift_ann=0.05, vol_ann=0.35)
    m, S, _ = own_moments(panel)
    m, s2, h, n, lvl = float(m[0]), float(S[0, 0]), 60, 50_000, 0.95
    a, b, k = h * m, math.sqrt(h * s2), W0 / V0
    res = MC.run(panel, _p(method="parametric_normal", horizon=h, n_paths=n, initial_value=V0, var_level=lvl), 17,
                 CostAssumptions())
    P = 1 - lvl
    z = sps.norm.ppf(P)
    q = k * math.exp(a + b * z) - 1                                                # P-quantile of X = k e^Y - 1
    f_q = sps.norm.pdf(z) / (b * (q + 1))
    se_var = math.sqrt(P * (1 - P) / n) / f_q
    assert abs(res.summary["sim_horizon_var"] - (-q)) <= Z4 * se_var
    ex1 = k * math.exp(a + b * b / 2) * sps.norm.cdf(z - b)                        # E[k e^Y 1{Y<=y*}]
    ex2 = k * k * math.exp(2 * a + 2 * b * b) * sps.norm.cdf(z - 2 * b)
    EX1 = ex1 - P                                                                  # E[X 1]
    EX2 = ex2 - 2 * ex1 + P                                                        # E[X^2 1]
    es = -(EX1 / P)
    e1 = q * P - EX1                                                               # E[(q - X)+]
    e2 = q * q * P - 2 * q * EX1 + EX2                                             # E[((q - X)+)^2]
    se_es = math.sqrt(e2 - e1 * e1) / (P * math.sqrt(n))                           # envelope-theorem influence function
    assert abs(res.summary["sim_horizon_es"] - es) <= Z4 * se_es
    assert res.summary["sim_horizon_es"] >= res.summary["sim_horizon_var"] and res.summary["var_level"] == lvl


def test_historical_one_session_var_es_equal_an_independent_computation_on_complete_rows():
    panel = synthetic_panel(seed=37, n_assets=3, n_sessions=400, mask_prob=0.02, vol_ann=0.4)
    p = _p(method="parametric_normal", horizon=5, n_paths=200, var_level=0.9, weights="custom", custom_weights=[0.25, 0.5, 0.25])
    res = MC.run(panel, p, 1, CostAssumptions())
    c = panel.close.to_numpy(dtype=float)
    r = c[1:] / c[:-1] - 1
    r[panel.withheld.to_numpy(dtype=bool)[1:]] = np.nan
    r = r[~np.isnan(r).any(axis=1)]
    port = np.sort(r @ np.array([.25, .5, .25]))
    pos = (len(port) - 1) * (1 - 0.9)                                              # linear interpolation, written out
    lo = int(math.floor(pos))
    q = port[lo] + (pos - lo) * (port[lo + 1] - port[lo])
    assert res.summary["hist_1session_var"] == pytest.approx(-q, rel=1e-12)
    assert res.summary["hist_1session_es"] == pytest.approx(-port[port <= q].mean(), rel=1e-12)
    assert res.summary["sim_1session_var"] is not None


def test_drawdown_by_hand_brute_force_and_scale_invariance():
    W = np.array([[100, 120, 90, 110.0], [100, 101, 102, 103.0], [100, 90, 95, 80.0], [100, 130, 65, 130.0]])
    assert np.allclose(MC.max_drawdowns(W), [0.25, 0.0, 0.20, 0.5])                # 1-90/120, monotone, 1-80/100, 1-65/130
    rng = np.random.default_rng(0)
    Wr = 100 * np.exp(np.cumsum(rng.normal(0, 0.05, (300, 80)), axis=1))
    brute = []
    for path in Wr:                                                                # O(h^2) pure Python
        best = 0.0
        for i in range(len(path)):
            for j in range(i + 1, len(path)):
                best = max(best, 1 - path[j] / path[i])
        brute.append(best)
    assert np.allclose(MC.max_drawdowns(Wr), brute, rtol=1e-12)
    assert np.allclose(MC.max_drawdowns(Wr * 3.7), MC.max_drawdowns(Wr), rtol=1e-12)


def test_drawdown_breach_frequencies_match_an_independent_simulation():
    panel = synthetic_panel(seed=38, n_assets=1, n_sessions=600, drift_ann=0.1, vol_ann=0.35)
    m, S, _ = own_moments(panel)
    m, s = float(m[0]), math.sqrt(float(S[0, 0]))
    h, n = 60, 30_000
    own = np.random.default_rng(987_654)
    logw = np.log(W0) + np.cumsum(m + s * own.standard_normal((n, h)), axis=1)
    paths = np.hstack([np.full((n, 1), W0), np.exp(logw)])
    peak = np.maximum.accumulate(paths, axis=1)
    mdd = (1 - paths / peak).max(axis=1)
    for thr in (0.08, 0.15):
        res = MC.run(panel, _p(method="parametric_normal", horizon=h, n_paths=n, initial_value=V0, drawdown_threshold=thr),
                     22, CostAssumptions())
        f_eng, f_own = res.summary["breach_drawdown_freq"], float((mdd >= thr).mean())
        assert 0.05 < f_own < 0.95
        assert abs(f_eng - f_own) <= Z4 * math.sqrt(2 * f_own * (1 - f_own) / n), thr   # two independent binomials


def test_stress_historical_worst_window_by_hand_and_parametric_stress_by_formula():
    r = np.array([[0.01, 0.0], [-0.10, -0.02], [-0.10, -0.04], [0.02, 0.0], [0.05, 0.01], [-0.01, -0.01]])
    pn = panel_from_returns(r)
    p = _p(method="historical_block", horizon=2, n_paths=100, weights="custom", custom_weights=[0.5, 0.5])
    st = MC.run(pn, p, 1, CostAssumptions()).artifacts["stresses"]
    port = r @ np.array([0.5, 0.5])                                                # daily-rebalanced 50/50 (AQR convention)
    wins = [(1 + port[i]) * (1 + port[i + 1]) - 1 for i in range(len(port) - 1)]
    hist = st[st["kind"] == "historical worst window"].iloc[0]
    assert hist["portfolio_return"] == pytest.approx(min(wins), rel=1e-12)
    k = int(np.argmin(wins))
    assert hist["start"] == pn.sessions[1 + k].isoformat() and hist["end"] == pn.sessions[1 + k + 1].isoformat()
    assert not any(str(x).startswith("parametric") for x in st["kind"])           # 6 rows: too few to estimate (< 30)
    # parametric stress, single asset: expm1(-2.326 * (mult * sd) * sqrt(h)); sd = ddof-1 std of log returns
    panel = synthetic_panel(seed=39, n_assets=2, n_sessions=300, vol_ann=0.3)
    m, S, lr = own_moments(panel)
    h, mult, c = 20, 2.5, 0.7
    sd = np.sqrt(np.diag(S)) * mult
    w = np.array([0.6, 0.4])
    var_p = float(w @ (np.outer(sd, sd) * (np.full((2, 2), c) + np.eye(2) * (1 - c))) @ w) * h
    p2 = _p(method="parametric_normal", horizon=h, n_paths=100, weights="custom", custom_weights=[0.6, 0.4],
            stress_vol_multiplier=mult, stress_correlation=c)
    st2 = MC.run(panel, p2, 1, CostAssumptions()).artifacts["stresses"]
    row = st2[st2["kind"].str.startswith("parametric")].iloc[0]
    assert row["portfolio_return"] == pytest.approx(math.expm1(-2.326 * math.sqrt(var_p)), rel=1e-9)
    assert f"vol x{mult}" in row["kind"] and f"correlation {c}" in row["kind"] and "assumption" in row["kind"]


def test_dependence_checks_are_the_estimated_pairwise_correlation_of_simulated_and_historical_rows():
    panel = synthetic_panel(seed=40, n_assets=3, n_sessions=600, corr=0.5)
    _, _, lr = own_moments(panel)
    res = MC.run(panel, _p(method="parametric_normal", horizon=40, n_paths=5_000), 2, CostAssumptions())
    cl = panel.close.to_numpy(dtype=float)
    rows = cl[1:] / cl[:-1] - 1                                                    # own construction; no masks in this panel
    rows = rows[~np.isnan(rows).any(axis=1)]
    c = np.corrcoef(rows, rowvar=False)
    hist_corr = float(c[np.triu_indices(3, 1)].mean())
    assert res.summary["dep_hist_mean_pairwise_corr"] == pytest.approx(hist_corr, rel=1e-12)
    assert abs(res.summary["dep_sim_mean_pairwise_corr"] - hist_corr) <= 0.01      # 200k sim rows: SE ~ 0.0017
    assert len(lr) > 100


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-031 DEFECT-1 (Low): var_es computes the cut as quantile(x, 1 - level); 1 - 0.8 is 0.19999999999999996 "
                          "in floating point, so the interpolated VaR lands 1e-17 BELOW the observation that sits exactly on "
                          "it and that observation is dropped from 'mean loss at or beyond VaR' (ES 0.09 instead of 0.08)")
def test_defect_1_es_includes_the_observation_that_sits_exactly_on_the_var_quantile():
    x = np.array([-.10, -.08, -.06, -.04, -.02, 0, .02, .04, .06, .08, .10])     # 11 points, level 0.8: position 10 * 0.2 = 2 exactly
    v, e = MC.var_es(x, 0.8)
    assert v == pytest.approx(0.06) and e == pytest.approx(0.08)                  # tail = {-.10, -.08, -.06}, as the docstring says


def test_var_es_away_from_a_quantile_tie_is_the_hand_value():
    x = np.array([-.10, -.08, -.06, -.04, -.02, 0, .02, .04, .06, .08, .10])
    assert MC.var_es(x, 0.8)[0] == pytest.approx(0.06, abs=1e-12)                 # VaR itself is right to 1e-12
    assert MC.var_es(x, 0.75)[1] == pytest.approx(0.08)                           # position 2.5: no tie, ES right


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-031 DEFECT-1 (Low): same float boundary at large n: n=1001, level 0.9: 1-0.9 rounds down, VaR "
                          "lands below x[100] and ES averages 100 points instead of the 101 at or beyond VaR")
def test_defect_1_also_occurs_at_large_n():
    x = np.arange(1001.0) / 1000.0 - 0.5                                          # sorted, position 1000 * 0.1 = 100 exactly
    v, e = MC.var_es(x, 0.9)
    assert v == pytest.approx(-x[100], abs=1e-12)
    assert e == pytest.approx(-x[:101].mean(), rel=1e-12)                         # tail = the 101 points at or below x[100]


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-031 DEFECT-2 (MEDIUM): the run-restricted bootstrap starts blocks uniformly over rows and cuts them "
                          "at the run end, so rows are not sampled uniformly (reviewer probe: runs of 5 give position shares "
                          "0.078, 0.146, 0.208, 0.260, 0.308) and nothing in SPEC.limitations says so")
def test_defect_2_row_inclusion_is_uniform_or_the_non_uniformity_is_disclosed():
    runs = [(6 * i, 6 * i + 4) for i in range(200)]                                # 200 runs of 5 sessions separated by a gap row
    idx, _ = MC.run_respecting_indices(runs, 200, 10.0, 400, np.random.default_rng(0))
    share = np.bincount(idx.ravel() % 6, minlength=6)[:5] / idx.size
    uniform = bool(np.all(np.abs(share - 0.2) <= 0.01))                            # 4-SE of a share is ~0.002 at 80k draws
    words = ("non-uniform", "not uniform", "run end", "run's end", "truncat", "near a gap", "short run")
    disclosed = any(any(wd in lim.lower() for wd in words) for lim in MC.SPEC.limitations)
    assert uniform or disclosed


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-031 DEFECT-3 (LOW, presentation): E[exp(t-distributed log return)] is infinite for every df, yet "
                          "parametric_t reports terminal_return_mean and bands['mean'] as plain numbers (df 2.5 seed 3: 917.6) "
                          "with no limitation or label")
def test_defect_3_parametric_t_discloses_that_the_mean_wealth_is_not_an_expectation():
    panel = synthetic_panel(seed=24, n_assets=1, n_sessions=700, vol_ann=0.3)
    r = MC.run(panel, _p(method="parametric_t", t_df=5.0, horizon=20, n_paths=200), 1, CostAssumptions())
    text = " ".join(list(MC.SPEC.limitations) + [str(v) for v in r.summary.values() if isinstance(v, str)]).lower()
    disclosed = "infinite" in text or "no finite mean" in text or "not an expectation" in text
    assert disclosed or r.summary.get("terminal_return_mean") is None


# ---------------------------------------------------------------- whole wealth path by hand (F1 of review 1) and its mutants
def own_wealth_path(R, w, V, every, cash_rate, bps, fee=2.0):
    """One path, plain Python, written from the specification (not from the engine's code)."""
    n, h = len(w), len(R)
    c0 = fee * sum(1 for x in w if x > 0) + bps * sum(w) * V
    v0 = V - c0
    hold = [x * v0 for x in w]
    cash = v0 * (1 - sum(w))
    day = (1 + cash_rate) ** (1.0 / 252) - 1
    path, paid = [v0], c0
    for t in range(h):
        hold = [hold[i] * (1 + R[t][i]) for i in range(n)]
        cash *= 1 + day
        total = sum(hold) + cash
        if (t + 1) % every == 0 and t + 1 < h:
            diffs = [total * w[i] - hold[i] for i in range(n)]
            cost = fee * sum(1 for d in diffs if abs(d) > 1e-9 * max(total, 1.0)) + bps * sum(abs(d) for d in diffs)
            total -= cost
            paid += cost
            hold = [total * x for x in w]
            cash = total * (1 - sum(w))
        path.append(total)
    return np.array(path), paid


HAND_R = np.array([[[0.10, -0.05], [0.04, 0.02], [-0.08, 0.06], [0.03, -0.01], [0.05, 0.07]],
                   [[-0.02, 0.01], [0.06, -0.04], [0.00, 0.03], [-0.07, 0.02], [0.01, -0.03]]])
HAND_W = np.array([0.4, 0.4])
HAND_COST = CostAssumptions(spread_bps=50.0, slippage_bps=10.0, cash_rate_annual=0.252)


def _hand_check():
    p = _p(initial_value=1_000_000.0, rebalance="periodic", rebalance_every=2, cash_weight=0.2)
    W, info = MC.wealth_paths(HAND_R, HAND_W, p, HAND_COST)
    ref = [own_wealth_path(HAND_R[k], HAND_W, 1_000_000.0, 2, 0.252, 60e-4) for k in range(2)]
    assert np.allclose(W, np.array([r[0] for r in ref]), rtol=1e-12, atol=0)
    paid = np.array([r[1] for r in ref])
    assert info["rebalance_costs_mean"] == pytest.approx(paid.mean(), rel=1e-12)
    assert info["rebalance_costs_p95"] == pytest.approx(np.percentile(paid, 95), rel=1e-12)
    assert paid.min() > 2 * FEE + 60e-4 * 0.8 * 1_000_000.0 + 1.0                 # some rebalance cost beyond the initial purchase


def test_wealth_path_by_hand_constant_mix_with_cash_interest_costs_and_rebalance_every_two():
    _hand_check()                                                                 # rebalances after sessions 2 and 4; session 5 is the end


def _engine_source_variant(old, new):
    import inspect
    src = inspect.getsource(MC.wealth_paths)
    assert old in src, old                                                        # the planted edit really changes the code
    ns: dict = {}
    exec(compile(src.replace(old, new), "mutant", "exec"), MC.__dict__, ns)
    return ns["wealth_paths"]


@pytest.mark.parametrize("old,new", [
    ('p["rebalance"] == "periodic" and', 'False and'),                             # rebalancing silently off
    ("cash = cash * (1 + daily_cash)", "cash = cash"),                             # no interest on cash
    ("bps * np.abs(diff).sum(axis=1)", "2 * bps * np.abs(diff).sum(axis=1)"),      # doubled turnover cost
    ('(t + 1) % p["rebalance_every"] == 0', '(t + 2) % p["rebalance_every"] == 0'),  # rebalanced one session early
], ids=["no_rebalance", "no_cash_interest", "double_turnover_cost", "rebalance_early"])
def test_mutation_wealth_path_mutants_are_all_killed_by_the_hand_test(monkeypatch, old, new):
    monkeypatch.setattr(MC, "wealth_paths", _engine_source_variant(old, new))
    with pytest.raises(AssertionError):
        _hand_check()


# ====================================================================================== H. cost contract and refusals
def test_cost_contract_initial_purchase_and_fee():
    assert CostAssumptions().fee_per_order == 2                                    # owner-flat-egp2, EGP 2 per order
    R = np.zeros((1, 3, 2))
    W, _ = MC.wealth_paths(R, np.array([0.5, 0.5]), _p(initial_value=1000.0), CostAssumptions(spread_bps=10, slippage_bps=10))
    assert W[0, 0] == pytest.approx(1000 - (2 * 2 + 20e-4 * 1000))                 # 2 fees + 20 bps on the 1000 bought
    assert np.allclose(W[0], W[0, 0])


@pytest.mark.parametrize("bad", [
    {"horizon": 0}, {"horizon": 1261}, {"n_paths": 99}, {"n_paths": 50_001}, {"block_len": 0.5}, {"t_df": 2.0},
    {"t_df": float("nan")}, {"var_level": 0.5}, {"var_level": 1.0}, {"cash_weight": 1.1}, {"cash_weight": -0.1},
    {"initial_value": float("inf")}, {"drawdown_threshold": 0.0}, {"method": "garch"}, {"custom_weights": [0.5, -0.5]},
    {"custom_weights": "0.5,0.5"}, {"stress_correlation": 1.0}, {"stress_vol_multiplier": 0.5}, {"bogus": 1}, {"horizon": 2.5},
    {"horizon": True}])
def test_refusals_invalid_parameters_are_rejected(bad):
    with pytest.raises(ValueError):
        _p(**bad)


def test_refusals_engine_level():
    panel = synthetic_panel(seed=41, n_assets=3, n_sessions=300)
    with pytest.raises(ValueError, match="seed"):
        MC.run(panel, _p(), None, CostAssumptions())
    with pytest.raises(ValueError, match="bound"):
        MC.run(panel, _p(n_paths=50_000, horizon=1_000), 1, CostAssumptions())
    with pytest.raises(ValueError, match="custom_weights needs 3"):
        MC.run(panel, _p(weights="custom", custom_weights=[1.0]), 1, CostAssumptions())
    with pytest.raises(ValueError, match="positive"):
        MC.run(panel, _p(weights="custom", custom_weights=[0, 0, 0]), 1, CostAssumptions())
    few = panel_from_returns(np.random.default_rng(0).normal(0, 0.01, (20, 3)))
    with pytest.raises(ValueError, match="too few"):
        MC.run(few, _p(method="parametric_normal"), 1, CostAssumptions())
    nothing = panel_from_returns(np.random.default_rng(0).normal(0, 0.01, (40, 2)), withheld=np.ones((41, 2), dtype=bool))
    with pytest.raises(ValueError, match="no usable run"):
        MC.run(nothing, _p(method="historical_block"), 1, CostAssumptions())
    with pytest.raises(ValueError, match="too few"):                              # masks leave < 30 complete rows
        MC.run(nothing, _p(method="parametric_t"), 1, CostAssumptions())
    with pytest.raises(ValueError, match="fee profile|RuleBook|unknown"):
        MC.run(panel, _p(), 1, CostAssumptions(fee_profile="no-such-profile"))


# ====================================================================================== I. registry, labels and rule 9
def test_registry_and_labels_never_present_a_simulated_frequency_as_a_probability(tmp_path):
    engines = WB.load_engines()
    spec, fn = engines["montecarlo"]
    assert spec is MC.SPEC and fn is MC.run and spec.version == "montecarlo-risk/1"
    lim = " ".join(spec.limitations).lower()
    assert "not probabilities of real outcomes" in lim and "neither is risk-neutral" in lim
    assert spec.capability["investment_validated"] == "NO" and spec.capability["production_data_eligible"] == "NO"
    q = QuantHome(tmp_path / "q")
    ps = {"kind": "synthetic", "seed": 2, "n_assets": 2, "n_sessions": 300}
    for method, head in (("historical_block", "HISTORICAL SCENARIOS"), ("parametric_normal", "PARAMETRIC ASSUMPTION"),
                         ("parametric_t", "PARAMETRIC ASSUMPTION")):
        rec, _ = WB.run_experiment(q, "montecarlo", panel_spec=ps, params={"n_paths": 200, "horizon": 20, "method": method}, seed=3)
        assert rec.status == "SUCCEEDED"
        s = rec.summary
        assert s["generator"].startswith(head)
        assert "not real-world probabilities" in s["frequencies_note"] and "not risk-neutral" in s["pricing_note"]
        assert not [k for k in s if "prob" in k.lower()]                           # no key calls a simulated frequency a probability
        assert all(k.endswith("_freq") for k in s if k.startswith("breach_"))
        assert 0.0 <= s["breach_drawdown_freq"] <= 1.0 and 0.0 <= s["breach_terminal_loss_freq"] <= 1.0
        assert s["terminal_return_p5"] <= s["terminal_return_p50"] <= s["terminal_return_p95"]
        assert s["max_drawdown_p50"] <= s["max_drawdown_p95"] < 1.0
    res = MC.run(synthetic_panel(seed=2, n_assets=2, n_sessions=300), _p(n_paths=200, horizon=20), 3, CostAssumptions())
    tq = res.artifacts["terminal_quantiles"]
    assert not [c for c in tq.columns if "prob" in c.lower()] and tq.index.name == "quantile"
    assert np.all(np.diff(tq["terminal_return"].to_numpy()) >= 0)                  # a quantile function is non-decreasing
    assert tq["terminal_return"].iloc[0] >= -1.0                                  # a fraction, not a percentage


# ======================================================================================== J. planted-mutation checks
def _mutate(monkeypatch, fn):
    orig = MC.scenarios

    def wrapped(panel, p, rng):
        R, gen = orig(panel, p, rng)
        return fn(R, panel), gen
    monkeypatch.setattr(MC, "scenarios", wrapped)


def test_mutation_drift_double_correction_is_caught_by_the_gbm_oracle(monkeypatch):
    panel = synthetic_panel(seed=21, n_assets=1, n_sessions=700, drift_ann=0.10, vol_ann=0.30)
    assert oracle_failures(panel, "parametric_normal") == []                      # the unmutated engine passes the same oracle
    _, S, _ = own_moments(panel)
    _mutate(monkeypatch, lambda R, _p_: np.expm1(np.log1p(R) - 0.5 * S[0, 0]))    # subtract sigma^2/2 a second time
    bad = oracle_failures(panel, "parametric_normal")
    assert "mean of W_T/W_0" in bad and "mean of ln(W_T/W_0)" in bad


def test_mutation_unscaled_student_t_is_caught_by_the_variance_oracle(monkeypatch):
    panel = synthetic_panel(seed=24, n_assets=2, n_sessions=700, corr=0.5, vol_ann=0.3)
    m, _, _ = own_moments(panel)
    df = 12.0
    _mutate(monkeypatch, lambda R, _p_: np.expm1(m + (np.log1p(R) - m) / math.sqrt((df - 2) / df)))   # t without the variance scale
    assert "variance of ln(W_T/W_0)" in oracle_failures(panel, "parametric_t", t_df=df)


def test_mutation_antithetic_pairing_keeps_the_mean_but_is_caught_by_the_independence_check(monkeypatch):
    panel = synthetic_panel(seed=30, n_assets=1, n_sessions=500)
    m, _, _ = own_moments(panel)

    def anti(R, _p_):
        L = np.log1p(R)
        L[1::2] = 2 * m - L[0::2]                                                  # mirror every second path
        return np.expm1(L)
    _mutate(monkeypatch, anti)
    assert oracle_failures(panel, "parametric_normal") == []                       # the marginal moments are still exactly right ...
    R, _ = MC.scenarios(panel, _p(method="parametric_normal", horizon=10, n_paths=40_000), np.random.default_rng(2))
    L = np.log1p(R[:, :, 0]) - m[0]
    assert abs(np.corrcoef(L[0::2, 0], L[1::2, 0])[0, 1]) > Z4 / math.sqrt(20_000)  # ... but the pair correlation (-1) is caught

