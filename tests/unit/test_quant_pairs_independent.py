"""T-012 independent verification of ``egxlab.quant.pairs`` (``pairs-backtester/2``). HYPOTHETICAL research: short legs
are never executable. Synthetic data, hand ledgers and independent implementations only; no investment claim.

Expected values come from hand arithmetic, closed-form OLS / Holm / AR(1)-OU mappings written in this file, and seeded
simulations judged against criteria declared in ``outputs/tasks/T-012/PREREGISTRATION_AND_SPEC.md`` and in the test
docstrings (before the run). Never from engine output. statsmodels ``coint`` is not used as an oracle for coint itself:
Q3/Q4 only MEASURE the screen's behaviour (rejection rates, direction asymmetry).

Group -> frozen submethod / hypothesis
  B1, B3, Q1   test_Q1_*      hedge ratio and AR(1)/half-life against own closed forms (1e-12), CI mapping, delta-method SE
  B3, Q2       test_Q2_*      P044 mapping b = exp(-kappa dt), conventions (see Paper layer), calendar conversion bias
  B2, Q3       test_Q3_*      Engle-Granger direction asymmetry (behaviour; disclosure)
  B2, Q4       test_Q4_*      calibration of the screen: size under independent random walks, power (statistical)
  B4, Q8       test_Q8_*      own Holm, raw-p selection, qualification rule, ordering
  B8, Q5       test_Q5_*      screen unchanged by any test-window change; train/test split boundary
  B5, B6, Q6   test_Q6_*      causality of z (fixed and rolling), next-close fills, signal thresholds and exits
  B7, Q7       test_Q7_*      hand ledger of one round trip (equity, costs, borrow, carry), entry-cost base of the return
  B6, Q9       test_Q9_*      borrow refusal, failed-fill retry count, stale pending orders

Paper layer (conformance amendment; spec in outputs/tasks/T-012/PREREGISTRATION_AND_SPEC.md; pages rendered at 200 dpi,
see VERIFIER_LOG.md)
  P044 Avellaneda & Lee, "Statistical Arbitrage in the U.S. Equities Market", manuscript dated July 10, 2008, 47 pages
       (SHA-256 e4378054...3e71). Eq. (12) dX = kappa (m - X) dt + sigma dW (p. 16); eq. (13) exact discretisation with
       b = exp(-kappa dt) (p. 16); p. 17: tau = 1/kappa is the CHARACTERISTIC time, eq. (14) Var = sigma^2/(2 kappa);
       p. 19 eq. (15) s = (X - m)/sigma_eq; Appendix p. 45-46: X(n+1) = a + b X(n) + zeta, b = exp(-kappa dt),
       kappa = -log(b) * 252 (the 252 is 1/dt), m = a/(1-b), sigma_eq = sqrt(Var(zeta)/(1-b^2)) (eq. 21), s-score (eq. 22).
       test_Q2_* checks the engine's theta = -ln(phi) per observation against kappa*dt with dt = 1 observation, and records
       the convention differences: the engine reports the HALF-life ln2/theta, the paper the characteristic time 1/kappa;
       the paper's X is a cumulative sum of regression residuals of RETURNS on a 60-day window, the engine's X is the
       log-price cointegration residual on the whole training window; the engine's z uses the sample mean and sd, the paper's
       s-score uses m = a/(1-b) and sigma_eq (their agreement is measured); the paper's mean-reversion screen is
       kappa > 252/30 (b < 0.9672), the engine's is a half-life band; the calendar conversion through the mean gap is an AQR
       approximation absent from the paper (bias measured).
  P004 Engle & Granger 1987: link-only in the paper library, NOT read. Conformance of the screen to P004 is UNRESOLVED as a
       paper claim; the screen (statsmodels coint, residual ADF, MacKinnon p) is checked as behaviour only (Q3, Q4).
  P043 Gatev, Goetzmann & Rouwenhorst (distance method): NOT what this engine implements (the engine screens by
       cointegration, fits a hedge ratio and trades z thresholds); it is cited only so the two are not conflated.
  P003 Uhlenbeck & Ornstein 1930: OU foundation only.

Confirmed defects (strict xfail asserting the CORRECT behaviour plus a passing pin of the current output): see the
T-012 F-n labels. Convention or disclosure findings are pins only.
"""
from __future__ import annotations

import functools
import math
from datetime import date

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from egxlab.quant import pairs as PR
from egxlab.quant.costs import CostAssumptions, CostRefused
from egxlab.quant.momentum import perf
from egxlab.quant.panel import PanelRefused, ResearchPanel, sun_thu_sessions, synthetic_panel
from egxlab.quant.workbench import validate_params

GEN = dict(seed=21, n_assets=6, n_sessions=1000, pairs=2, pair_half_life=5.0, corr=0.2, vol_ann=0.3)
COST = CostAssumptions(spread_bps=5, slippage_bps=5, borrow_bps_annual=800, cash_rate_annual=0.10)
LN2 = math.log(2.0)
Z975 = float(norm.ppf(0.975))


def _p(**kw):
    return validate_params(PR.SPEC, {"max_pairs": 2, **kw})


@functools.lru_cache(maxsize=None)
def _gen():
    return synthetic_panel(**GEN)


@functools.lru_cache(maxsize=None)
def _run(zscore: str):
    kw = {"entry_z": 1.5} if zscore == "rolling" else {}
    return PR.run(_gen(), _p(zscore=zscore, **kw), 0, COST)


# ---------------------------------------------------------------------------------------------- own implementations
def _ols(y: np.ndarray, x: np.ndarray):
    """Closed-form simple OLS (centred sums), independent of lstsq."""
    xm, ym = x.mean(), y.mean()
    sxx = float(((x - xm) ** 2).sum())
    beta = float(((x - xm) * (y - ym)).sum() / sxx)
    return float(ym - beta * xm), beta, sxx


def _ar1_hand(s: np.ndarray):
    """AR(1) by the closed-form level regression s_t = c + phi s_{t-1} + e; standard OLS se with n-1-2 dof."""
    x, y = s[:-1], s[1:]
    c, phi, sxx = _ols(y, x)
    rss = float(((y - c - phi * x) ** 2).sum())
    se = math.sqrt(rss / (len(y) - 2) / sxx)
    return phi, se


def _holm(p: np.ndarray) -> np.ndarray:
    m = len(p)
    order = np.argsort(p, kind="stable")
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * p[i]))
        adj[i] = run
    return adj


def _ar1_sim(rng, n, phi, burn=300, sd=1.0):
    s = np.zeros(n + burn)
    e = rng.normal(0.0, sd, n + burn)
    for t in range(1, n + burn):
        s[t] = phi * s[t - 1] + e[t]
    return s[burn:]


def _coint_pair(rng, n, phi, beta=0.8):
    """log A = 1 + beta log B + AR(1) spread (phi), log B a random walk. Returns (la, lb)."""
    lb = np.cumsum(rng.normal(0.0, 0.02, n)) + 4.6
    return 1.0 + beta * lb + _ar1_sim(rng, n, phi, sd=0.01), lb


# ===================================================================================================== Q1 (B1, B3)
def test_Q1_hedge_ratio_intercept_spread_moments_equal_own_ols():
    la, lb = _coint_pair(np.random.default_rng(11), 300, 0.9)
    f = PR.fit_pair(la, lb)
    alpha, beta, _ = _ols(la, lb)
    s = la - alpha - beta * lb
    assert f["beta"] == pytest.approx(beta, abs=1e-12) and f["alpha"] == pytest.approx(alpha, abs=1e-12)
    assert f["mean"] == pytest.approx(float(s.mean()), abs=1e-12)
    assert f["sd"] == pytest.approx(float(np.sqrt(((s - s.mean()) ** 2).sum() / (len(s) - 1))), abs=1e-12)   # ddof = 1


def test_Q1_ar1_theta_half_life_and_delta_method_se_equal_hand_formulas():
    s = _ar1_sim(np.random.default_rng(5), 400, 0.8)
    d = PR.ar1_diag(s)
    phi, se = _ar1_hand(s)
    theta = -math.log(phi)
    hl = LN2 / theta
    assert d["status"] == "mean_reverting"
    assert d["phi"] == pytest.approx(phi, abs=1e-12) and d["phi_se"] == pytest.approx(se, abs=1e-12)
    assert d["theta_per_obs"] == pytest.approx(theta, abs=1e-12) and d["half_life"] == pytest.approx(hl, abs=1e-12)
    # delta method: dHL/dphi = ln2 / (phi theta^2); checked in closed form and by a central finite difference
    se_hl = LN2 * se / (theta ** 2 * phi)
    assert d["half_life_se"] == pytest.approx(se_hl, abs=1e-12)
    h = 1e-6
    fd = (LN2 / -math.log(phi + h) - LN2 / -math.log(phi - h)) / (2 * h) * se
    assert d["half_life_se"] == pytest.approx(fd, rel=1e-6)
    # the normal 95% interval of phi mapped monotonically into half-lives
    lo, hi = phi - Z975 * se, phi + Z975 * se
    assert lo > 0 and hi < 1
    assert d["half_life_ci95"][0] == pytest.approx(LN2 / -math.log(lo), abs=1e-9)
    assert d["half_life_ci95"][1] == pytest.approx(LN2 / -math.log(hi), abs=1e-9)


def test_Q1_ci_limits_phi_interval_reaching_zero_or_one():
    for seed in range(200):                                        # first seed whose fitted phi is < 1 with an interval reaching 1
        near_unit = _ar1_sim(np.random.default_rng(seed), 60, 0.995)
        phi, se = _ar1_hand(near_unit)
        if 0 < phi < 1 and phi + Z975 * se >= 1:
            break
    else:                                                          # pragma: no cover
        pytest.fail("no seed with a fitted phi below 1 whose interval reaches 1")
    d = PR.ar1_diag(near_unit)
    assert d["status"] == "mean_reverting" and d["half_life_ci95"][1] is None     # no finite upper half-life
    assert d["half_life_ci95"][0] == pytest.approx(LN2 / -math.log(phi - Z975 * se), abs=1e-9)
    for seed in range(200):                                        # first seed with 0 < phi and a lower limit at or below zero
        weak = _ar1_sim(np.random.default_rng(seed), 30, 0.2)
        phi, se = _ar1_hand(weak)
        if 0 < phi and phi - Z975 * se <= 0:
            break
    else:                                                          # pragma: no cover
        pytest.fail("no seed with positive phi and a non-positive lower limit")
    d = PR.ar1_diag(weak)
    assert d["half_life_ci95"][0] == 0.0 and d["half_life"] == pytest.approx(LN2 / -math.log(phi), abs=1e-12)


def test_Q1_observation_boundary_alternation_and_ramp():
    x = _ar1_sim(np.random.default_rng(8), 10, 0.5)
    assert PR.ar1_diag(x[:9])["status"] == "insufficient_data"
    assert PR.ar1_diag(x[:10])["status"] != "insufficient_data"            # AR1_MIN_OBS = 10 is inclusive
    alt = np.tile([1.0, -1.0], 20)                                          # phi = -1 exactly
    d = PR.ar1_diag(alt)
    assert d["status"] == "oscillatory_or_inadmissible" and d["phi"] == pytest.approx(-1.0, abs=1e-12)
    assert d["half_life"] is None and d["half_life_se"] is None
    ramp = np.arange(50.0)                                                 # s_t = s_{t-1} + 1: OLS slope exactly 1
    d = PR.ar1_diag(ramp)
    assert d["phi"] == pytest.approx(1.0, abs=1e-12)
    # a boundary probe: either the unit root is named, or (rounding below 1) an astronomically long half-life is reported
    assert d["status"] == "no_mean_reversion" or (d["status"] == "mean_reverting" and d["half_life"] > 1e9)


# ============================================================================================ Q2 (B3 vs P044 paper layer)
def test_Q2_theta_per_obs_equals_paper_kappa_dt_and_the_9672_threshold():
    """P044 appendix p. 46: kappa = -log(b) * 252, b = exp(-kappa dt), dt = 1/252 (one business day).

    The engine's per-observation theta = -ln(phi) is kappa*dt with dt = 1 observation, so theta * 252 is the paper's kappa
    for a daily series. Noise-free decay s_t = b s_{t-1} makes the OLS slope exact."""
    kappa = 30.0
    b = math.exp(-kappa / 252.0)
    s = b ** np.arange(300.0)
    d = PR.ar1_diag(s)
    assert d["phi"] == pytest.approx(b, abs=1e-12)
    assert d["theta_per_obs"] * 252.0 == pytest.approx(kappa, abs=1e-9)
    # p. 46: "kappa > 252/30 ... 0 < b < 0.9672"
    b_paper = math.exp(-(252.0 / 30.0) / 252.0)
    assert b_paper == pytest.approx(0.9672, abs=5e-5)
    # CONVENTION (pin): the paper's tau = 1/kappa is the characteristic time; the engine's half-life is ln 2 times it.
    # At the paper's threshold tau = 30 sessions (half of the 60-day window) the engine's half-life is 20.79 sessions, so the
    # engine's default band max_half_life = 60 sessions admits tau up to 60/ln2 = 86.6 sessions: ~2.9x looser than the paper.
    thr = PR.ar1_diag(b_paper ** np.arange(400.0))
    assert thr["half_life"] == pytest.approx(30.0 * LN2, abs=1e-9)
    assert PR.SPEC.params[3].default / LN2 == pytest.approx(86.56, abs=0.01)


def test_Q2_calendar_conversion_through_the_mean_gap_bias_is_small_but_not_zero():
    """AQR approximation, absent from the paper. Exact OU sampled on Sun-Thu sessions with true kappa = 0.1 per calendar day
    (so phi differs between 1-day and 3-day gaps). Criterion fixed before the run: reported theta_per_day within 10% of the
    truth; the bias is then pinned (measured +2.8% with seed 1)."""
    dates = sun_thu_sessions(date(2024, 1, 7), 3000)
    gaps = np.diff([d.toordinal() for d in dates])
    k = 0.1
    rng = np.random.default_rng(1)
    x = np.zeros(3000)
    for t in range(1, 3000):
        a = math.exp(-k * gaps[t - 1])
        x[t] = a * x[t - 1] + rng.normal(0.0, math.sqrt((1 - a * a) / (2 * k)))
    d = PR.ar1_diag(x, dates)
    assert d["spacing_regular"] is True
    assert abs(d["theta_per_day"] / k - 1.0) < 0.10
    assert d["theta_per_day"] == pytest.approx(0.1028, abs=0.002)       # pin: Jensen-type bias of the linearised conversion
    assert d["theta_per_day"] > k


def test_Q2_spread_mean_and_sd_vs_the_paper_equilibrium_forms():
    """Paper: m = a/(1-b), sigma_eq = sqrt(Var(zeta)/(1-b^2)) (eq. 21). The engine's z uses the sample mean and sample sd of
    the training spread instead. Criteria fixed before the run: sd within 3% of sigma_eq and the mean within 2% of sd of m,
    for a 2000-session pair with phi = 0.9 (measured ~0.02%)."""
    la, lb = _coint_pair(np.random.default_rng(31), 2000, 0.9)
    f = PR.fit_pair(la, lb)
    alpha, beta, _ = _ols(la, lb)
    s = la - alpha - beta * lb
    c, b, _ = _ols(s[1:], s[:-1])
    var_zeta = float(((s[1:] - c - b * s[:-1]) ** 2).sum() / (len(s) - 1 - 2))
    sigma_eq = math.sqrt(var_zeta / (1 - b * b))
    m = c / (1 - b)
    assert abs(f["sd"] / sigma_eq - 1.0) < 0.03
    assert abs(f["mean"] - m) < 0.02 * sigma_eq


# ======================================================================================================= Q3 / Q4 (B2)
@functools.lru_cache(maxsize=None)
def _direction_sim(phi: float, n_sims: int = 300):
    ab = ba = either = disagree = 0
    for r in range(n_sims):
        la, lb = _coint_pair(np.random.default_rng(100 + r), 250, phi)
        x = PR.fit_pair(la, lb)["pvalue"] <= 0.05
        y = PR.fit_pair(lb, la)["pvalue"] <= 0.05
        ab += x
        ba += y
        either += x or y
        disagree += x != y
    return ab, ba, either, disagree


def test_Q3_direction_asymmetry_rate_on_simulated_cointegrated_pairs():
    """Engle-Granger tests one direction (A on B, A the earlier ticker). Criterion fixed before the run: if, among pairs where
    either direction passes at 5%, more than 10% pass in one direction only, the screen's outcome depends materially on the
    ticker order: a DISCLOSURE finding (the order is not stated in the engine's limitations). 300 pairs, n = 250, phi = 0.95,
    beta = 0.8, seeds 100..399. Measured with this generator: power(A on B) 0.330 (99), power(B on A) 0.290 (87), either 106,
    one-direction-only 26 (24.5%); at phi = 0.9: either 252, one-only 22 (8.7%, below the criterion)."""
    ab, ba, either, disagree = _direction_sim(0.95)
    assert either > 50
    assert disagree / either > 0.10                                       # the criterion: material asymmetry
    assert 20 <= disagree <= 32 and 95 <= either <= 118                   # pin (measured 26 of 106)
    assert ab != ba


def test_Q3_ticker_order_decides_whether_the_same_pair_is_selected():
    p = validate_params(PR.SPEC, {"max_pairs": 1, "min_half_life": 2.0, "max_half_life": 60.0})
    for r in range(300):
        la, lb = _coint_pair(np.random.default_rng(100 + r), 250, 0.95)
        if PR.fit_pair(la, lb)["pvalue"] <= 0.05 < PR.fit_pair(lb, la)["pvalue"]:
            break
    else:                                                                   # pragma: no cover
        pytest.fail("no one-direction-only pair among 300 seeds (contradicts the Q3 simulation)")
    from statsmodels.tsa.stattools import coint
    # WIRING check (not a coint oracle): the engine's p-value is the forward call coint(la, lb) on [A earlier, B later], and on
    # this pair it differs from the reverse call coint(lb, la), so a swapped argument order would be detected
    assert PR.fit_pair(la, lb)["pvalue"] == coint(la, lb)[1]
    assert PR.fit_pair(la, lb)["pvalue"] != coint(lb, la)[1] and coint(la, lb)[1] <= 0.05 < coint(lb, la)[1]
    close = pd.DataFrame({"AAA": np.exp(la), "BBB": np.exp(lb)}, index=pd.bdate_range("2024-01-01", periods=250))
    wh = pd.DataFrame(False, index=close.index, columns=close.columns)
    fwd = PR.screen(ResearchPanel("SYNTHETIC", close, wh), p, 250)
    rev = PR.screen(ResearchPanel("SYNTHETIC", close[["BBB", "AAA"]], wh[["BBB", "AAA"]]), p, 250)
    assert fwd["selected"].tolist() == [True] and rev["selected"].tolist() == [False]
    assert rev["reason"].iloc[0].startswith("p-value") and fwd["pvalue"].iloc[0] != rev["pvalue"].iloc[0]
    # the hedge ratios are not reciprocal either: beta_AB * beta_BA = R^2 < 1 for OLS in the two directions
    _, b_ab, _ = _ols(la, lb)
    _, b_ba, _ = _ols(lb, la)
    r2 = float(np.corrcoef(la, lb)[0, 1] ** 2)
    assert b_ab * b_ba == pytest.approx(r2, abs=1e-12) and r2 < 1.0


def test_Q4_screen_size_under_independent_random_walks_and_power():
    """Calibration (statistical, reported separately). Criterion fixed before the run: with 400 independent random-walk pairs
    (n = 250, seeds 5000..5399) the 5% screen rejects within 2 MC s.e. of 0.05 (s.e. = sqrt(.05*.95/400) = 0.0109), or below.
    Measured 0.0525. Power at phi = 0.95 (300 pairs, seeds 100..399) is 0.33; at phi = 0.9 (200 pairs) it is reported in VERIFIER_LOG.md."""
    n, rej = 400, 0
    for r in range(n):
        rng = np.random.default_rng(5000 + r)
        la = np.cumsum(rng.normal(0, 0.02, 250)) + 4.6
        lb = np.cumsum(rng.normal(0, 0.02, 250)) + 4.6
        rej += PR.fit_pair(la, lb)["pvalue"] <= 0.05
    se = math.sqrt(0.05 * 0.95 / n)
    assert rej / n <= 0.05 + 2 * se                                        # size not inflated (measured 0.0525)
    assert abs(rej / n - 0.05) <= 2 * se
    ab95 = _direction_sim(0.95)[0] / 300
    pw90 = sum(PR.fit_pair(*_coint_pair(np.random.default_rng(100 + r), 250, 0.9))["pvalue"] <= 0.05
               for r in range(200)) / 200
    assert pw90 > ab95 > 0.2 and pw90 > 0.7                                # power rises as the half-life shortens


# ======================================================================================================= Q8 (B4)
def test_Q8_holm_equals_own_holm_over_the_tested_family_and_selection_uses_raw_p():
    p = _p(pvalue_max=0.5, max_pairs=20)
    scr = PR.screen(_gen(), p, 500)
    tested = scr["pvalue"].notna()
    assert scr.loc[tested, "pvalue_holm"].to_numpy() == pytest.approx(_holm(scr.loc[tested, "pvalue"].to_numpy(float)), abs=1e-12)
    sel = scr[scr["selected"]]
    # raw p is the rule: pairs with Holm-adjusted p of 1.0 are still selected (they would not pass 0.5 after adjustment)
    assert len(sel) >= 3 and (sel["pvalue_holm"] > p["pvalue_max"]).any() and (sel["pvalue"] <= p["pvalue_max"]).all()
    # a masked column leaves the family: excluded pairs have no p and the family size is the tested count only
    w = _gen().withheld.copy()
    w.iloc[30, 2] = True
    scr2 = PR.screen(ResearchPanel("SYNTHETIC", _gen().close, w, _gen().volume), _p(), 500)
    t2 = scr2["pvalue"].notna()
    assert int(t2.sum()) == 10 and scr2.loc[~t2, "pvalue_holm"].isna().all()
    assert scr2.loc[t2, "pvalue_holm"].to_numpy() == pytest.approx(_holm(scr2.loc[t2, "pvalue"].to_numpy(float)), abs=1e-12)


def test_Q8_qualification_rule_ordering_and_negative_hedge_ratio_rejection():
    panel = _gen()
    n_train = 500
    scr = PR.screen(panel, _p(pvalue_max=0.5, max_pairs=20), n_train)
    own = set()
    for _, r in scr.iterrows():
        la = np.log(panel.close[r["a"]].iloc[:n_train].to_numpy(float))
        lb = np.log(panel.close[r["b"]].iloc[:n_train].to_numpy(float))
        alpha, beta, _ = _ols(la, lb)
        phi, _ = _ar1_hand(la - alpha - beta * lb)
        hl = LN2 / -math.log(phi) if 0 < phi < 1 else None
        if r["pvalue"] <= 0.5 and hl is not None and 2.0 <= hl <= 60.0 and beta > 0:
            own.add(r["pair"])
    assert own == set(scr.loc[scr["selected"], "pair"])
    # beta <= 0 is rejected by rule even for a (negatively) cointegrated pair (documented rule; pinned)
    assert (scr.loc[scr["pair"] == "SYN04/SYN05", "reason"].iloc[0]).startswith("degenerate spread or non-positive")
    # max_pairs keeps the lowest raw p (ties by pair name)
    one = PR.screen(panel, _p(pvalue_max=0.5, max_pairs=1), n_train)
    q = scr[scr["selected"]].sort_values(["pvalue", "pair"])
    assert one.loc[one["selected"], "pair"].tolist() == [q["pair"].iloc[0]]
    # a cointegrated pair with beta < 0
    la, lb = _coint_pair(np.random.default_rng(2), 300, 0.9)
    la = 9.0 - 0.8 * lb + (la - 1.0 - 0.8 * lb)
    close = pd.DataFrame({"AAA": np.exp(la), "BBB": np.exp(lb)}, index=pd.bdate_range("2024-01-01", periods=300))
    neg = PR.screen(ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=close.index, columns=close.columns)), _p(), 300)
    assert neg["beta"].iloc[0] < 0 and neg["pvalue"].iloc[0] <= 0.05 and not neg["selected"].iloc[0]
    assert neg["reason"].iloc[0].startswith("degenerate spread or non-positive")


# ======================================================================================================= Q5 (B8)
def test_Q5_any_change_in_the_test_window_leaves_the_screen_bit_identical():
    panel, n_train = _gen(), 500
    base = PR.screen(panel, _p(), n_train)
    rng = np.random.default_rng(77)
    close = panel.close.copy()
    close.iloc[n_train:] = close.iloc[n_train:].to_numpy() * (1 + 0.2 * rng.standard_normal(close.iloc[n_train:].shape))
    close.iloc[n_train + 5, 1] = np.nan                                      # a gap in the test window
    other = ResearchPanel("SYNTHETIC", close, panel.withheld, panel.volume)
    pd.testing.assert_frame_equal(base, PR.screen(other, _p(), n_train), check_exact=True)
    w = panel.withheld.copy()
    w.iloc[n_train + 10, 0] = True                                           # a mask in the test window
    masked = ResearchPanel("SYNTHETIC", panel.close, w, panel.volume)
    pd.testing.assert_frame_equal(base, PR.screen(masked, _p(), n_train), check_exact=True)
    with pytest.raises(PanelRefused):                                        # run refuses (pin): the selected pair has a mask
        PR.run(masked, _p(), 0, COST)


def test_Q5_the_split_boundary_is_exact_last_training_row_counts_first_test_row_does_not():
    panel, n_train = _gen(), 500
    base = PR.screen(panel, _p(), n_train)

    def bumped(row):
        c = panel.close.copy()
        c.iloc[row, 0] *= 1.05
        return PR.screen(ResearchPanel("SYNTHETIC", c, panel.withheld, panel.volume), _p(), n_train)

    assert not np.array_equal(base["pvalue"].to_numpy(float), bumped(n_train - 1)["pvalue"].to_numpy(float))
    pd.testing.assert_frame_equal(base, bumped(n_train), check_exact=True)
    # n_train = int(N * train_fraction): 1001 sessions at 0.55 -> int(550.55) = 550; summary dates agree
    big = synthetic_panel(**{**GEN, "n_sessions": 1001})
    s = PR.run(big, _p(train_fraction=0.55), 0, COST).summary
    ss = big.sessions
    assert s["train_last_session"] == ss[549].isoformat() and s["test_first_session"] == ss[550].isoformat()


# ======================================================================================================= Q6 (B5, B6)
def _own_train(panel, a, b, n):
    la = np.log(panel.close[a].iloc[:n].to_numpy(float))
    lb = np.log(panel.close[b].iloc[:n].to_numpy(float))
    alpha, beta, _ = _ols(la, lb)
    s = la - alpha - beta * lb
    return alpha, beta, float(s.mean()), float(np.sqrt(((s - s.mean()) ** 2).sum() / (len(s) - 1)))


def _z_reasons(panel, trades, mode, window, include_current=False):
    """(parsed z, own z) per trade row whose reason carries a z. Signal session = fill session - 1."""
    idx = {d.isoformat(): i for i, d in enumerate(panel.sessions)}
    st, out = {}, []
    for _, t in trades.iterrows():
        if "z=" not in t["reason"]:
            continue
        a, b = t["pair"].split("/")
        if t["pair"] not in st:
            st[t["pair"]] = _own_train(panel, a, b, 500)
        alpha, beta, mean, sd = st[t["pair"]]
        i = idx[t["session"]] - 1
        la, lb = np.log(panel.close[a].to_numpy(float)), np.log(panel.close[b].to_numpy(float))
        spr = la - alpha - beta * lb
        if mode == "fixed":
            z = (spr[i] - mean) / sd
        else:
            w = spr[i - window + 1:i + 1] if include_current else spr[i - window:i]
            z = (spr[i] - w.mean()) / np.sqrt(((w - w.mean()) ** 2).sum() / (len(w) - 1))
        out.append((float(t["reason"].split("z=")[1]), float(z), t))
    return out


def test_Q6_fixed_z_at_the_signal_session_and_fills_at_the_next_close():
    res, panel = _run("fixed"), _gen()
    tr = res.artifacts["trades"]
    assert len(tr) >= 4
    pairs = _z_reasons(panel, tr, "fixed", 0)
    assert pairs and all(abs(p - o) <= 0.0051 for p, o, _ in pairs)          # z printed with 2 decimals
    row = {d.isoformat(): i for i, d in enumerate(panel.sessions)}
    for _, t in tr.iterrows():                                              # fill price is that session's close
        assert t["price"] == pytest.approx(float(panel.close[t["security"]].iloc[row[t["session"]]]), abs=1e-12)
    # an entry needs |z| >= entry_z (2.0), strictly below stop_z; an exit |z| <= exit_z or a stop
    for p, o, t in pairs:
        if t["reason"].startswith("entry"):
            assert 2.0 - 0.0051 <= abs(o) < 4.0 + 0.0051


def test_Q6_rolling_window_is_the_z_window_sessions_before_the_signal_session_not_including_it():
    res, panel = _run("rolling"), _gen()
    tr = res.artifacts["trades"]
    assert len(tr) >= 4
    excl = _z_reasons(panel, tr, "rolling", 40)
    assert all(abs(p - o) <= 0.0051 for p, o, _ in excl)                     # lo = i - z_window, window [lo, i): past only
    incl = _z_reasons(panel, tr, "rolling", 40, include_current=True)
    assert any(abs(p - o) > 0.0051 for p, o, _ in incl)                      # the alternative window would be detectable


@pytest.mark.parametrize("zscore", ["fixed", "rolling"])
def test_Q6_a_change_from_session_k_never_alters_trades_or_equity_before_k(zscore):
    panel = _gen()
    base = _run(zscore)
    sessions = panel.sessions
    k = 500 + 200
    kd = sessions[k].isoformat()
    rng = np.random.default_rng(9)
    close = panel.close.copy()
    close.iloc[k:] = close.iloc[k:].to_numpy() * (1 + 0.05 * rng.standard_normal(close.iloc[k:].shape))
    other = PR.run(ResearchPanel("SYNTHETIC", close, panel.withheld, panel.volume), _p(
        zscore=zscore, **({"entry_z": 1.5} if zscore == "rolling" else {})), 0, COST)
    t0, t1 = base.artifacts["trades"], other.artifacts["trades"]
    pre0, pre1 = t0[t0["session"] < kd].reset_index(drop=True), t1[t1["session"] < kd].reset_index(drop=True)
    assert len(pre0) >= 2
    pd.testing.assert_frame_equal(pre0, pre1, check_exact=True)
    c0, c1 = base.artifacts["equity_curve"], other.artifacts["equity_curve"]
    pd.testing.assert_frame_equal(c0[c0.index < kd], c1[c1.index < kd], check_exact=True)
    assert not t0[t0["session"] >= kd].reset_index(drop=True).equals(t1[t1["session"] >= kd].reset_index(drop=True))


# ======================================================================================================= hand panels
HAND_DATES = pd.bdate_range("2024-01-01", periods=10)   # Mon Jan 1 .. Fri Jan 12: gaps 1,1,3 (weekend),1...
HAND_SEL = pd.DataFrame([{"pair": "A/B", "a": "A", "b": "B", "alpha": 0.0, "beta": 0.5, "mean": 0.0, "sd": 0.1}])
HAND_COST = CostAssumptions(spread_bps=5, slippage_bps=5, borrow_bps_annual=800, cash_rate_annual=0.10)


def _hand(A, B, **kw):
    close = pd.DataFrame({"A": A, "B": B}, index=HAND_DATES, dtype=float)
    panel = ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=close.index, columns=close.columns))
    p = validate_params(PR.SPEC, {"initial_cash": 100000.0, "max_pairs": 1, "gross_per_pair": 0.1, **kw})
    return PR.simulate(panel, HAND_SEL, p, HAND_COST, 3)


A1 = [10, 10, 10, 10, 12.8, 13.0, 10.3, 10.2, 10.2, 10.2]
B1 = [100, 100, 100, 100, 100, 99, 99, 98, 98, 98]


# ======================================================================================================= Q7 (B7)
def test_Q7_hand_ledger_of_one_round_trip_matches_to_1e_9():
    """z = ln(A / 10) / 0.1 (beta 0.5, B = 100 gives 0.5 ln B = ln 10). Session 4 (Jan 5): z = 2.47 -> short A / long B signal.
    Session 5 (Jan 8, weekend gap 3 days): fill A 13.0, B 99. Budget = 100000 * 0.1 = 10000: short A value 10000/0.5 ->
    floor(10000/0.5/13) = 1538 sh; long B value 10000 -> floor(10000/99) = 101 sh. Session 6: z = 0.35 <= 0.5 -> exit signal;
    session 7: exit fills A 10.2, B 98. Costs: fee 2 + 10 bp per leg order. Borrow 800 bp on short value at the PREVIOUS close.
    Cash rate 10% on cash less short value, per calendar day / 365."""
    r, bor = 0.10, 0.08
    tr, cv, st = _hand(A1, B1)
    interest = 0.0

    def carry(cash, days, short_val=0.0):
        nonlocal interest
        own = cash - short_val
        add = own * r * days / 365.0
        interest += add
        return cash + add

    cash = 100000.0
    cash = carry(cash, 1); eq3 = cash                       # Jan 4
    cash = carry(cash, 1); eq4 = cash                       # Jan 5 (signal)
    cash = carry(cash, 3)                                    # Jan 8 (weekend gap)
    cash += 1538 * 13.0 - (2 + 1538 * 13.0 * 0.001)          # SELL A 1538 @ 13
    cash -= 101 * 99.0 + (2 + 101 * 99.0 * 0.001)            # BUY B 101 @ 99
    eq5 = cash + 101 * 99.0 - 1538 * 13.0
    b6 = 1538 * 13.0 * bor * 1 / 365.0                       # Jan 9: short value marked at the Jan 8 close
    cash -= b6
    cash = carry(cash, 1, 1538 * 13.0)
    eq6 = cash + 101 * 99.0 - 1538 * 10.3
    b7 = 1538 * 10.3 * bor * 1 / 365.0                       # Jan 10: short value at the Jan 9 close
    cash -= b7
    cash = carry(cash, 1, 1538 * 10.3)
    cash -= 1538 * 10.2 + (2 + 1538 * 10.2 * 0.001)          # BUY A 1538 @ 10.2 (cover)
    cash += 101 * 98.0 - (2 + 101 * 98.0 * 0.001)            # SELL B 101 @ 98
    eq7 = cash
    cash = carry(cash, 1); eq8 = cash                        # Jan 11
    cash = carry(cash, 1); eq9 = cash                        # Jan 12
    want = [eq3, eq4, eq5, eq6, eq7, eq8, eq9]
    assert list(cv.index) == [d.date().isoformat() for d in HAND_DATES[3:]]
    assert cv["equity"].to_numpy() == pytest.approx(want, abs=1e-9)
    assert cv["long_value"].tolist() == pytest.approx([0, 0, 101 * 99.0, 101 * 99.0, 0, 0, 0], abs=1e-9)
    assert cv["short_liability"].tolist() == pytest.approx([0, 0, 1538 * 13.0, 1538 * 10.3, 0, 0, 0], abs=1e-9)
    assert cv["open_pairs"].tolist() == [0, 0, 1, 1, 0, 0, 0]
    assert cv["cash"].iloc[-1] == pytest.approx(eq9, abs=1e-9)
    assert st["fees"] == pytest.approx(8.0, abs=1e-12)
    assert st["spread_slippage"] == pytest.approx((19994.0 + 9999.0 + 1538 * 10.2 + 9898.0) * 0.001, abs=1e-9)
    assert st["borrow"] == pytest.approx(b6 + b7, abs=1e-9) and st["cash_interest"] == pytest.approx(interest, abs=1e-9)
    assert tr["session"].tolist() == ["2024-01-08", "2024-01-08", "2024-01-10", "2024-01-10"]
    assert tr["side"].tolist() == ["SELL", "BUY", "BUY", "SELL"] and tr["quantity"].tolist() == [1538, 101, 1538, 101]
    assert tr["reason"].iloc[0].startswith("entry z=2.4") and tr["reason"].iloc[2].startswith("exit z=0.3")
    # the equity step at the entry session is exactly carry minus the two entry costs (no P&L can arise at the fill price)
    assert eq5 - eq4 == pytest.approx(eq4 * r * 3 / 365.0 - (2 + 19.994) - (2 + 9.999), abs=1e-9)
    # entry-cost base of the reported total return: the curve's base is the first TEST close, before any trade, so entry and
    # exit costs ARE inside the return (no analogue of T-008 F-H1); the base is not initial_cash, only by the day-1 carry
    ret = perf(cv["equity"])["total_return"]
    assert ret == pytest.approx(eq9 / eq3 - 1, abs=1e-12)
    gross = 1538 * (13.0 - 10.2) + 101 * (98.0 - 99.0)
    costs = 8.0 + st["spread_slippage"]
    interest_after_base = interest - 100000.0 * r / 365.0
    assert eq9 - eq3 == pytest.approx(gross - costs - st["borrow"] + interest_after_base, abs=1e-9)
    assert (eq9 / 100000.0 - 1) == pytest.approx((1 + ret) * eq3 / 100000.0 - 1, abs=1e-12) and eq3 - 100000.0 == pytest.approx(
        100000.0 * r / 365.0, abs=1e-9)


def test_Q7_run_level_return_base_is_the_first_test_close_before_any_trade():
    res = _run("fixed")
    cv, tr, s = res.artifacts["equity_curve"], res.artifacts["trades"], res.summary
    assert tr["session"].min() > cv.index[0]
    assert s["oos_total_return"] == pytest.approx(s["final_equity"] / cv["equity"].iloc[0] - 1, abs=1e-12)
    # cash reconciles with trades, costs, borrow and carry at the end whether or not a pair is open; equity = cash + long - short
    signed = np.where(tr["side"] == "BUY", -1.0, 1.0) * tr["quantity"] * tr["price"]
    flat_cash = 1_000_000 + signed.sum() - tr["costs"].sum() - s["borrow_total"] + s["cash_interest_total"]
    assert float(cv["cash"].iloc[-1]) == pytest.approx(flat_cash, rel=1e-12)
    assert cv["equity"].to_numpy() == pytest.approx((cv["cash"] + cv["long_value"] - cv["short_liability"]).to_numpy(), rel=1e-12)


def test_Q7_borrow_counts_calendar_days_across_a_weekend_hand_arithmetic():
    """Short A held from the Friday Jan 5 fill to Friday Jan 12: 7 calendar days (3 across the weekend + 4 weekdays), on
    1538 sh x 13.0 = 19994 at 800 bp: 19994 * 0.08 * 7 / 365 = 30.6757. A per-session count (5 sessions) would give 21.9. A and B
    are flat after the entry, z stays 2.67 (no exit, max_hold 60)."""
    A = [10, 10, 10, 12.8, 13, 13, 13, 13, 13, 13]
    B = [100, 100, 100, 100, 99, 99, 99, 99, 99, 99]
    tr, cv, st = _hand(A, B)
    assert tr["session"].tolist() == ["2024-01-05"] * 2 and tr["quantity"].tolist() == [1538, 101]
    assert cv["open_pairs"].tolist() == [0, 1, 1, 1, 1, 1, 1]
    want = 1538 * 13.0 * 0.08 * 7 / 365.0
    assert want == pytest.approx(30.6757260274, abs=1e-9)
    assert st["borrow"] == pytest.approx(want, abs=1e-9)
    # the weekend step alone: cash falls by the borrow of 3 days less the carry gain on (cash - short value)
    c4, c5 = cv["cash"].iloc[1], cv["cash"].iloc[2]
    b = 1538 * 13.0 * 0.08 * 3 / 365.0
    assert c5 == pytest.approx(c4 - b + (c4 - b - 19994.0) * 0.10 * 3 / 365.0, abs=1e-9)


# ======================================================================================================= Q6 rules (B5, B6)
def test_Q6_hand_signal_rules_direction_stop_max_hold_and_no_entry_at_or_above_stop():
    # z < 0 (A cheap): long A value N, short B value beta N. z = ln(0.81)/0.1 = -2.1 -> floor(10000/8.1) = 1234 A; floor(5000/100) = 50 B
    tr, _, _ = _hand([10, 10, 10, 10, 8.1, 8.1, 8.1, 8.1, 8.1, 8.1], [100] * 10)
    first = tr.iloc[:2]
    assert first["session"].tolist() == ["2024-01-08"] * 2
    assert first["side"].tolist() == ["BUY", "SELL"] and first["quantity"].tolist() == [1234, 50]
    # a stop: after the entry A jumps to z = 4.4 >= stop_z -> exit reason "stop"; the same z at the signal session = no entry
    tr, _, _ = _hand([10, 10, 10, 10, 12.8, 13.0, 15.5, 15.5, 15.5, 15.5], B1[:5] + [99] * 5)
    assert tr["reason"].iloc[2].startswith("stop z=4.")
    tr, _, _ = _hand([10, 10, 10, 10, 15.5, 15.5, 15.5, 15.5, 15.5, 15.5], [100] * 10)
    assert len(tr) == 0
    # max_hold = 1: entry filled at session 5 (since = 5); session 6 has i - since = 1 >= 1 -> "max hold" exit filled at 7
    tr, _, _ = _hand([10, 10, 10, 10, 12.8, 13.0, 13.0, 13.0, 13.0, 13.0], B1[:5] + [99] * 5, max_hold=1)
    assert tr["reason"].tolist()[2:4] == ["max hold", "max hold"] and tr["session"].iloc[2] == "2024-01-10"


# ======================================================================================================= Q9 (B6)
def test_Q9_borrow_refusal_precedes_screening_and_an_explicit_zero_is_an_assumption_not_a_refusal():
    tiny = synthetic_panel(seed=1, n_assets=2, n_sessions=30)               # would fail the 60-session check if reached
    with pytest.raises(CostRefused):
        PR.run(tiny, _p(), 0, CostAssumptions())
    with pytest.raises(CostRefused):
        CostAssumptions().borrow_cost(1000.0, 3)
    assert CostAssumptions(borrow_bps_annual=0.0).borrow_cost(1000.0, 3) == 0.0
    zero = PR.run(_gen(), _p(), 0, CostAssumptions(borrow_bps_annual=0.0, cash_rate_annual=0.0, spread_bps=5, slippage_bps=5))
    assert zero.summary["n_orders"] > 0 and zero.summary["borrow_total"] == 0.0 and zero.summary["cash_interest_total"] == 0.0


def test_Q9_failed_fill_retry_counts_expiry_and_stale_orders():
    nan = float("nan")
    # max_wait = 2: initial attempt + 2 retries. B dark at sessions 5, 6 -> fills at session 7 (the second retry)
    tr, _, st = _hand([10, 10, 10, 10, 12.8, 13, 13, 13, 13, 13], [100, 100, 100, 100, 100, nan, nan, 99, 99, 99], max_wait=2)
    assert st["failed_fills"] == 2 and st["expired_orders"] == 0
    assert tr["session"].tolist()[:2] == ["2024-01-10"] * 2 and len(tr) == 2 and set(tr["quantity"]) == {1538, 101}
    # dark at 5, 6, 7 -> three failures expire the order; the signal is re-raised at session 8 and fills at session 9
    tr, _, st = _hand([10, 10, 10, 10, 12.8, 13, 13, 13, 13, 13], [100, 100, 100, 100, 100, nan, nan, nan, 99, 99], max_wait=2)
    assert st["failed_fills"] == 3 and st["expired_orders"] == 1
    assert tr["session"].tolist() == ["2024-01-12"] * 2
    # max_wait = 0: one failure expires immediately (no retry); new signal at session 6 fills at session 7
    tr, _, st = _hand([10, 10, 10, 10, 12.8, 13, 13, 13, 13, 13], [100, 100, 100, 100, 100, nan, 99, 99, 99, 99], max_wait=0)
    assert st["failed_fills"] == 1 and st["expired_orders"] == 1 and tr["session"].tolist() == ["2024-01-10"] * 2
    # DISCLOSURE (pin): a pending order is executed at the retry session whatever z is by then. A reverts to 10 (z = 0.05 at
    # session 7) while B is dark at 5 and 6: the stale entry still fills at 7 and the next session exits it, paying both costs
    tr, _, st = _hand([10, 10, 10, 10, 12.8, 13, 10, 10, 10, 10], [100, 100, 100, 100, 100, nan, nan, 99, 99, 99], max_wait=2)
    assert tr["reason"].iloc[0].startswith("entry z=2.4") and tr["session"].iloc[0] == "2024-01-10"
    assert tr["reason"].iloc[2].startswith("exit") and tr["session"].iloc[2] == "2024-01-11"
    assert tr["quantity"].iloc[0] == 2000 and tr["costs"].sum() > 8.0
