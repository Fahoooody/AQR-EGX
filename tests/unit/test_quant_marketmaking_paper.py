"""Independent paper-based verification of ``quant.marketmaking`` against Avellaneda & Stoikov (2008).

Source: M. Avellaneda and S. Stoikov, "High-frequency trading in a limit order book", *Quantitative Finance*
8(3), 217-224 (April 2008), DOI 10.1080/14697680701381228. Local P023.pdf, SHA-256
``71fa9268339ae82365171caa7416833b3a5d584f05e4f4c087c4ae72d7121a8d`` (matches the paper-queue register).

Every oracle below is written from the paper, not from ``marketmaking.py`` or from
``tests/unit/test_quant_marketmaking.py``:

* eq. (3), p. 218:  v(x,s,q,t) = -exp(-g x) exp(-g q s) exp(g^2 q^2 sigma^2 (T-t) / 2)
* Definitions 1, eqs. (4)-(5), p. 219:  v(x - r_b, s, q+1, t) = v(x,s,q,t) and
  v(x + r_a, s, q-1, t) = v(x,s,q,t)
* eqs. (6)-(8), p. 219:  r_a = s + (1-2q) g sigma^2 (T-t)/2,  r_b = s + (-1-2q) g sigma^2 (T-t)/2,
  r = (r_a + r_b)/2 = s - q g sigma^2 (T-t)
* eq. (20), p. 221:  lambda_a(delta) = lambda_b(delta) = A exp(-kappa delta)
* eqs. (18)-(19), pp. 220-221:  s - r_b = delta_b - (1/g) ln(1 - g lambda_b / (d lambda_b / d delta)),
  r_a - s = delta_a - (1/g) ln(1 - g lambda_a / (d lambda_a / d delta))
* eq. (25), p. 221:  delta_a + delta_b = -2 psi_2 + (2/g) ln(1 + g/kappa), around r; the spread is
  inventory-independent under exponential arrivals
* eqs. (29)-(30), p. 221:  r = s - q g sigma^2 (T-t),  delta_a + delta_b = g sigma^2 (T-t)
  + (2/g) ln(1 + g/kappa)
* p. 223:  "in the limit as g -> 0 the two strategies are identical"
* Tables 1-3, pp. 222-223: published average spreads 1.49 (g=0.1), 1.35 (g=0.01), 3.02 (g=1)
  at s=100, sigma=2, T=1, kappa=1.5

Notation map to the engine: ``gamma`` = g, ``kappa`` = kappa, ``sigma`` = sigma (EGP/share/sqrt(minute)),
``remaining`` = T - t, ``mid`` = s, ``q`` = inventory in shares, ``quote_distances_from_mid`` = (delta_a, delta_b),
``reservation_price`` = r (eq. 8), ``total_spread`` = delta_a + delta_b (eq. 30), ``fill_probability`` = the
engine's declared exact Poisson ``1 - exp(-lambda dt)``.

The paper's simulation (section 3.3) uses ``lambda dt`` as the one-step fill probability, a first-order
approximation; the engine uses the exact Poisson probability instead. ``test_p9`` pins that declared variant and
measures its size at the paper's own parameters. The paper's Table 1/2/3 *profit* columns are therefore NOT
reproduced here, and are recorded as an untested claim rather than asserted.
"""
from __future__ import annotations

import hashlib
import math

import numpy as np
import pytest
from scipy import integrate, optimize

from egxlab.quant import marketmaking as MM
from egxlab.quant.workbench import validate_params

# Paper section 3.3 simulation parameters.
S0 = 100.0
SIGMA = 2.0                 # EGP/share/sqrt(minute)  (paper: sigma = 2)
KAPPA = 1.5
A_INTENSITY = 140.0
GAMMA = 0.1
HORIZON = 1.0               # minutes (paper T = 1)
N_STEPS = 200               # paper dt = 0.005
LOT = 1                     # the paper trades one share per fill

PAPER_PARAMS = dict(horizon_minutes=HORIZON, n_steps=N_STEPS, mid_price=S0, sigma_bps_per_sqrt_min=200.0,
                    gamma=GAMMA, kappa=KAPPA, A=A_INTENSITY, q_max=10_000_000, lot_shares=LOT,
                    n_paths=400, terminal_liquidation="mark_at_mid")


def _params(**kw):
    return validate_params(MM.SPEC, {**PAPER_PARAMS, **kw})


# --------------------------------------------------------------------------------------- paper-side oracles
def _expectation_standard_normal(f, n: int = 200) -> float:
    """E[f(Z)] for Z ~ N(0,1) by Gauss-Hermite (weight exp(-z^2/2)); exact for exponentials at this order."""
    nodes, weights = np.polynomial.hermite_e.hermegauss(n)
    return float(np.sum(weights * np.array([f(z) for z in nodes])) / math.sqrt(2.0 * math.pi))


def _value_function_numeric(x: float, s: float, q: float, gamma: float, sigma: float, tau: float) -> float:
    """v(x,s,q,t) = E[-exp(-gamma (x + q S_T))], S_T ~ N(s, sigma^2 tau), by quadrature (no closed form)."""
    sd = sigma * math.sqrt(tau)
    return _expectation_standard_normal(lambda z: -math.exp(-gamma * (x + q * (s + sd * z))))


def _log_minus_value(dx: float, q: float, s: float, gamma: float, sigma: float, tau: float,
                     x: float = 0.0) -> float:
    """log(-v) from P023 eq. (3); used only after test_p1 has validated eq. (3) by quadrature."""
    return -gamma * (x + dx) - gamma * q * s + 0.5 * gamma * gamma * q * q * sigma * sigma * tau


def _reservation_bid(s: float, q: float, gamma: float, sigma: float, tau: float) -> float:
    """Solve Definition 1 / eq. (4): v(x - r_b, s, q+1, t) = v(x,s,q,t)."""
    base = _log_minus_value(0.0, q, s, gamma, sigma, tau)
    f = lambda r: _log_minus_value(-r, q + 1.0, s, gamma, sigma, tau) - base
    span = 50.0 * gamma * sigma * sigma * tau * (abs(q) + 2.0) + 1.0
    return optimize.brentq(f, s - span, s + span, xtol=1e-14, rtol=1e-15, maxiter=500)


def _reservation_ask(s: float, q: float, gamma: float, sigma: float, tau: float) -> float:
    """Solve Definition 1 / eq. (5): v(x + r_a, s, q-1, t) = v(x,s,q,t)."""
    base = _log_minus_value(0.0, q, s, gamma, sigma, tau)
    f = lambda r: _log_minus_value(r, q - 1.0, s, gamma, sigma, tau) - base
    span = 50.0 * gamma * sigma * sigma * tau * (abs(q) + 2.0) + 1.0
    return optimize.brentq(f, s - span, s + span, xtol=1e-14, rtol=1e-15, maxiter=500)


def _intensity(delta, A: float = A_INTENSITY, kappa: float = KAPPA):
    """P023 eq. (20): lambda(delta) = A exp(-kappa delta)."""
    return A * np.exp(-kappa * np.asarray(delta, dtype=float))


def _intensity_derivative(delta, A: float = A_INTENSITY, kappa: float = KAPPA):
    """d lambda / d delta, differentiated from eq. (20) rather than quoted."""
    return -kappa * A * np.exp(-kappa * np.asarray(delta, dtype=float))


def _eq18_distance(target: float, gamma: float, A: float = A_INTENSITY, kappa: float = KAPPA) -> float:
    """Solve eq. (18) for delta: target = delta - (1/g) ln(1 - g lambda(delta) / lambda'(delta))."""
    f = lambda d: float(d - math.log1p(-gamma * float(_intensity(d, A, kappa))
                                       / float(_intensity_derivative(d, A, kappa))) / gamma - target)
    # a closed-form distance can be negative at extreme inventory (the engine floors it at the mid before
    # quoting); the implicit relation itself is still defined there, so bracket both signs.
    return optimize.brentq(f, -50.0, 50.0, xtol=1e-15, rtol=1e-15, maxiter=500)


# --------------------------------------------------------------------------------------- checks
def test_p0_the_engine_identity_under_test_is_pinned():
    """A stamp is valid only for one engine identity; a silent version bump must show up as a failure.

    T-027 deliberately moved the identity from ``/1`` to ``/2``: the saved ``quotes.reservation`` artifact changed
    (it is now the pre-fill reservation of its own row), while every trading output is unchanged. Experiment ids
    include the engine version, so stored ``/1`` records are neither rewritten nor reinterpreted."""
    assert MM.VERSION == "avellaneda-stoikov/2"
    assert "Avellaneda-Stoikov (2008)" in MM.CONVENTION


def test_p1_eq3_value_function_is_reproduced_by_quadrature():
    """P023 eq. (3) is the base of every later closed form; verify it independently before trusting the rest.

    A sign error in the exponent, a missing 1/2, or (T-t) instead of its square would all show here.  The
    quadrature uses the normal density only (no exponential-utility algebra)."""
    for gamma in (0.01, 0.05, 0.2):
        for sigma in (0.5, 2.0):
            for tau in (0.005, 0.5, 1.0):
                for q in (-5.0, -1.0, 0.0, 1.0, 4.0):
                    s, x = 20.0, 0.0
                    numeric = _value_function_numeric(x, s, q, gamma, sigma, tau)
                    closed = -math.exp(_log_minus_value(0.0, q, s, gamma, sigma, tau, x=x))
                    assert numeric == pytest.approx(closed, rel=1e-10), (gamma, sigma, tau, q)


def test_p2_reservation_prices_from_definition_1_match_the_engine():
    """Definition 1 (eqs. 4-5) solved numerically, then eq. (8): the engine's reservation price is their mean.

    The oracle never uses eq. (6), (7) or (8) to obtain the number; it only uses the value function validated in
    test_p1 and a root find.  This catches a wrong factor of 2 and a wrong inventory sign, which are the two
    common misreadings of the paper."""
    s = 100.0
    for gamma in (0.01, 0.1, 1.0):
        for sigma in (0.5, 2.0):
            for tau in (0.005, 0.5, 1.0):
                for q in (-5.0, -1.0, 0.0, 1.0, 4.0):
                    rb = _reservation_bid(s, q, gamma, sigma, tau)
                    ra = _reservation_ask(s, q, gamma, sigma, tau)
                    assert (ra + rb) / 2.0 == pytest.approx(
                        MM.reservation_price(s, q, gamma, sigma, tau), rel=1e-12, abs=1e-12), (gamma, sigma, tau, q)
                    # eqs. (6)-(7) as a cross-check of the two root solves, not as the oracle for the engine:
                    # r_a - r_b = [(1-2q) - (-1-2q)] g sigma^2 tau / 2 = g sigma^2 tau, independent of q
                    assert ra - rb == pytest.approx(gamma * sigma ** 2 * tau, rel=1e-10)
                    assert ra >= rb


def test_p3_eq18_and_eq19_first_order_conditions_solved_numerically_match_the_quotes():
    """The quoted distances must satisfy the paper's implicit optimality relations, not just 'a' formula.

    The intensity and its derivative come from eq. (20) and are differentiated numerically-analytically here; the
    distance is found by a root solve of eq. (18)/(19).  A wrong log term, a wrong kappa placement, or a sign flip
    between the bid and ask relations is caught."""
    s = 100.0
    for gamma in (0.02, 0.1, 0.5):
        for tau in (0.005, 0.3, 1.0):
            for q in (-3.0, 0.0, 2.0):
                # paper eqs. (6)-(7), independently verified by root finding in test_p2
                ra = s + (1.0 - 2.0 * q) * gamma * SIGMA ** 2 * tau / 2.0
                rb = s + (-1.0 - 2.0 * q) * gamma * SIGMA ** 2 * tau / 2.0
                da_num = _eq18_distance(ra - s, gamma)
                db_num = _eq18_distance(s - rb, gamma)
                da, db = MM.quote_distances_from_mid(q, tau, gamma, KAPPA, SIGMA)
                assert da == pytest.approx(da_num, rel=1e-10, abs=1e-12), (gamma, tau, q, "ask")
                assert db == pytest.approx(db_num, rel=1e-10, abs=1e-12), (gamma, tau, q, "bid")


def test_p4_eq30_reproduces_the_papers_published_average_spreads():
    """Published anchor: Tables 1-3 report average spreads 1.49, 1.35 and 3.02 at s=100, sigma=2, T=1, kappa=1.5.

    The average of eq. (30) over the horizon is what those columns measure.  Integrating the engine's
    ``total_spread`` over t and rounding to the published 2 decimals is an external numerical reference: dropping
    the g sigma^2 (T-t) term gives 1.29 instead of 1.49 at g=0.1, and a wrong log term changes all three rows."""
    for gamma, published in ((0.1, 1.49), (0.01, 1.35), (1.0, 3.02)):
        averaged, abserr = integrate.quad(lambda t: MM.total_spread(t, gamma, KAPPA, SIGMA),
                                          0.0, HORIZON, epsabs=1e-13, epsrel=1e-13, limit=200)
        assert abserr < 1e-12
        assert round(averaged, 2) == published, (gamma, averaged, published)
        assert averaged == pytest.approx(gamma * SIGMA ** 2 * HORIZON / 2.0
                                         + (2.0 / gamma) * math.log1p(gamma / KAPPA), rel=1e-12)
        # eq. (30) at t = T: the inventory-risk term vanishes, the arrival term does not
        assert MM.total_spread(0.0, gamma, KAPPA, SIGMA) == pytest.approx(
            (2.0 / gamma) * math.log1p(gamma / KAPPA), rel=1e-15)


def test_p5_eq25_spread_is_centred_on_the_reservation_price_and_inventory_independent():
    """eq. (25): delta_a + delta_b is a spread around r and does not depend on q (exponential arrivals).

    Checked geometrically: p_a + p_b = 2r and p_a - p_b is the same number for every inventory.  A quote split
    that is symmetric around the MID (the symmetric benchmark) fails p_a + p_b = 2r whenever q != 0."""
    s, gamma, tau = 100.0, 0.1, 1.0
    spreads = set()
    for q in (-100.0, -3.0, -1.0, 0.0, 1.0, 3.0, 100.0):
        r = MM.reservation_price(s, q, gamma, SIGMA, tau)
        da, db = MM.quote_distances_from_mid(q, tau, gamma, KAPPA, SIGMA)
        p_a, p_b = s + da, s - db
        assert p_a + p_b == pytest.approx(2.0 * r, rel=1e-14, abs=1e-12)
        assert p_a - p_b == pytest.approx(MM.total_spread(tau, gamma, KAPPA, SIGMA), rel=1e-14)
        assert p_b < r < p_a
        spreads.add(round(p_a - p_b, 12))
    assert len(spreads) == 1, spreads
    # the paper's ordering: a long inventory lowers BOTH quotes (psi_2 < 0, eqs. 23-24)
    ask_prev = bid_prev = None
    for q in (0.0, 1.0, 5.0):
        da, db = MM.quote_distances_from_mid(q, tau, gamma, KAPPA, SIGMA)
        ask, bid = s + da, s - db
        if ask_prev is not None:
            assert ask < ask_prev and bid < bid_prev
        ask_prev, bid_prev = ask, bid


def test_p6_gamma_to_zero_limit_collapses_to_symmetric_quotes():
    """p. 223: 'in the limit as g -> 0 the two strategies are identical'.  Then delta_a = delta_b = 1/kappa.

    The inventory term is O(g) while the arrival term tends to 1/kappa; the residual must shrink with gamma."""
    q, tau = 3.0, 1.0
    previous_gap = None
    for gamma in (1e-2, 1e-3, 1e-4, 1e-5, 1e-6):
        da, db = MM.quote_distances_from_mid(q, tau, gamma, KAPPA, SIGMA)
        gap = abs(da - db)
        assert gap == pytest.approx(2.0 * q * gamma * SIGMA ** 2 * tau, rel=1e-9)
        if previous_gap is not None:
            assert gap < previous_gap
        previous_gap = gap
        if gamma <= 1e-6:
            # analytic O(gamma) bound: |delta - 1/kappa| <= (q + 1/2) g sigma^2 tau + g/(2 kappa^2), because
            # (1/g) ln(1+g/kappa) = 1/kappa - g/(2 kappa^2) + O(g^2)
            bound = (q + 0.5) * gamma * SIGMA ** 2 * tau + gamma / (2.0 * KAPPA ** 2)
            assert abs(da - 1.0 / KAPPA) <= bound
            assert abs(db - 1.0 / KAPPA) <= bound
            assert abs(MM.total_spread(tau, gamma, KAPPA, SIGMA) - 2.0 / KAPPA) <= gamma * SIGMA ** 2 * tau \
                + gamma / KAPPA ** 2


def test_p7_local_equilibrium_engine_map_on_the_papers_parameters():
    """Run the engine at the paper's own parameters and check the *saved* quotes against eqs. (25)/(30).

    The recorded quotes are posted with the inventory held after the previous step, so the pre-fill inventory is
    reconstructed from ``inventory_after`` and the two fill flags.  Rows where the paper's closed form would quote
    a negative distance are floored at the mid by the engine (a declared limitation); those rows are counted and
    checked for the floor, not for the identity."""
    res = MM.run(None, _params(), 20261101, None)
    quotes = res.artifacts["quotes"]
    assert len(quotes) == N_STEPS
    gamma, sigma, kappa, lot = GAMMA, SIGMA, KAPPA, LOT
    floored = 0
    checked = 0
    for _, row in quotes.iterrows():
        remaining = HORIZON - float(row["minutes_elapsed"])
        q_before = float(row["inventory_after"]) + lot * int(bool(row["filled_ask"])) \
                   - lot * int(bool(row["filled_bid"]))
        da_expected, db_expected = MM.quote_distances_from_mid(q_before, remaining, gamma, kappa, sigma)
        if da_expected < 0.0 or db_expected < 0.0:
            floored += 1
            assert row["ask"] == pytest.approx(float(row["mid"]), abs=1e-12) \
                or row["bid"] == pytest.approx(float(row["mid"]), abs=1e-12)
            continue
        checked += 1
        r = MM.reservation_price(float(row["mid"]), q_before, gamma, sigma, remaining)
        assert row["ask"] == pytest.approx(float(row["mid"]) + da_expected, rel=1e-12, abs=1e-9)
        assert row["bid"] == pytest.approx(float(row["mid"]) - db_expected, rel=1e-12, abs=1e-9)
        assert float(row["ask"]) + float(row["bid"]) == pytest.approx(2.0 * r, rel=1e-10, abs=1e-9)
        assert float(row["ask"]) - float(row["bid"]) == pytest.approx(
            MM.total_spread(remaining, gamma, kappa, sigma), rel=1e-12)
    assert checked > 0.9 * N_STEPS, (checked, floored)
    # the summary's spread fields are eq. (30) at t = 0 and t = T
    s = res.summary
    assert s["spread_at_zero_inventory"] == pytest.approx(
        MM.total_spread(HORIZON, gamma, kappa, sigma), rel=1e-12)
    assert s["spread_at_horizon_end"] == pytest.approx(
        (2.0 / gamma) * math.log1p(gamma / kappa), rel=1e-15)
    assert s["reconciliation_max_abs_error"] == 0.0


def test_p8_seeded_fill_counts_match_the_declared_poisson_intensity():
    """Seeded Monte Carlo check of the fill implementation, not of calibration.

    The symmetric benchmark quotes delta_k = (1/g) ln(1+g/kappa) + (1/2) g sigma^2 (T-t_k) on both sides, which
    does not depend on inventory, and q_max is far above any attainable inventory.  Its fills are therefore a
    Poisson-binomial with known probabilities p_k = 1 - exp(-A exp(-kappa delta_k) dt), independent across steps
    and paths.  With n_paths and 2 n_steps Bernoulli draws the total has mean 2 n_paths sum p_k and variance
    2 n_paths sum p_k(1-p_k); |z| < 4 is a pre-declared 6e-5 two-sided false-alarm level.  Using the paper's
    first-order lambda*dt instead would move the mean by several tens of standard deviations."""
    n_paths = 4000
    res = MM.run(None, _params(n_paths=n_paths), 20261101, None)
    dt = HORIZON / N_STEPS
    ell = math.log1p(GAMMA / KAPPA) / GAMMA
    p = []
    for k in range(N_STEPS):
        remaining = (N_STEPS - k) * dt
        delta = ell + 0.5 * GAMMA * SIGMA ** 2 * remaining
        p.append(float(-math.expm1(-A_INTENSITY * math.exp(-KAPPA * delta) * dt)))
    p = np.asarray(p)
    expected_per_path = 2.0 * p.sum()
    var_of_mean = 2.0 * (p * (1.0 - p)).sum() / n_paths
    observed = float(res.summary["symmetric_mean_fills"])
    z = (observed - expected_per_path) / math.sqrt(var_of_mean)
    assert abs(z) < 4.0, {"observed": observed, "expected": expected_per_path, "z": z}
    # the inventory limit cannot bind at these parameters, so no fill was suppressed
    assert res.summary["symmetric_mean_abs_inventory"] < 0.05 * 10_000_000


def test_p9_declared_fill_variant_exact_poisson_not_the_papers_first_order_probability():
    """P023 section 3.3 uses 'probability lambda dt' for one step; the engine declares 1 - exp(-lambda dt).

    This is a stated variant, not a defect, but it is large at the paper's own parameters and it is why the
    paper's Table 1/2/3 profit columns are not asserted here.  If the engine silently switched to the paper's
    approximation this test would fail."""
    delta = MM.total_spread(HORIZON, GAMMA, KAPPA, SIGMA) / 2.0     # zero-inventory half-spread at t=0
    dt = HORIZON / N_STEPS
    lam = A_INTENSITY * math.exp(-KAPPA * delta)
    exact = -math.expm1(-lam * dt)
    first_order = lam * dt
    assert MM.fill_probability(delta, A_INTENSITY, KAPPA, dt) == pytest.approx(exact, rel=1e-15)
    assert (first_order - exact) / exact > 0.05, (first_order, exact)


def test_p10_saved_quotes_table_reservation_column_belongs_to_the_quotes_in_the_same_row():
    """The saved ``quotes`` table must be internally consistent: its ``reservation`` column should be the
    reservation price for the bid/ask saved in that same row (P023 eqs. 25, 29-30).

    Regression for T-026 finding F-1, repaired in T-027.  ``_simulate`` updates ``q`` from the fill draws, so the
    record used to be appended with the POST-fill inventory in ``reservation`` while ``bid``/``ask``/delta columns
    used the PRE-fill inventory the quote was actually posted with.  The engine now captures the recorded path's
    pre-fill inventory for the saved reservation only.  The reconstruction below is unchanged from the failing
    version of this test: it derives the pre-fill inventory from ``inventory_after`` and the two fill flags, so a
    regression would show the same ``lot * g sigma^2 (T-t)`` disagreement on every filled row.
    """
    quotes = MM.run(None, _params(), 20261101, None).artifacts["quotes"]
    mismatches = []
    for _, row in quotes.iterrows():
        remaining = HORIZON - float(row["minutes_elapsed"])
        q_before = float(row["inventory_after"]) + LOT * int(bool(row["filled_ask"])) \
                   - LOT * int(bool(row["filled_bid"]))
        expected = MM.reservation_price(float(row["mid"]), q_before, GAMMA, SIGMA, remaining)
        if abs(float(row["reservation"]) - expected) > 1e-9:
            mismatches.append((int(row["step"]), float(row["reservation"]), expected,
                               float(row["inventory_after"]), q_before))
    assert not mismatches, (
        "saved reservation column uses post-fill inventory while the quotes use pre-fill inventory; "
        f"{len(mismatches)} of {len(quotes)} rows disagree, first five: {mismatches[:5]}")


def _inventory_paths_digest(res) -> str:
    inv = res.artifacts["inventory_paths"]
    return hashlib.sha256(np.ascontiguousarray(inv.to_numpy(dtype=float)).tobytes()).hexdigest()


def test_p11_reservation_repair_changes_no_trading_output_and_recording_can_be_disabled():
    """T-027 before/after regression: the saved reservation fix must not move any trading number.

    Every pinned value below is the PRE-repair output of ``avellaneda-stoikov/1`` at commit ``df83943``, seed
    ``20261101``, captured through ``verify.ps1`` before the fix
    (``outputs\\tasks\\T-027\\before_after\\pre_repair.json``, run ``20261101T144212896Z_241766_df83943a``); the same
    capture after the fix proves the full objects are equal, and this test keeps the meaningful subset pinned so a
    later change to the fill simulation, the quotes or the accounting fails here.  Whole-precision floats are
    pinned on purpose: the seeded simulation is deterministic and any movement is a regression, not noise.

    The second half exercises the recording branch directly: ``run`` always records path 0, so ``record_path=None``
    is the only way to show that disabling recording leaves the trading outputs untouched and merely omits the
    saved rows.
    """
    res = MM.run(None, _params(), 20261101, None)
    s = res.summary
    # Avellaneda-Stoikov trading outputs, pre-repair
    assert s["mean_pnl"] == pytest.approx(57.04449731849978, rel=1e-12)
    assert s["std_pnl"] == pytest.approx(6.5699289685046525, rel=1e-12)
    assert s["mean_abs_inventory"] == pytest.approx(1.0646268656716418, rel=1e-12)
    assert s["mean_fills"] == pytest.approx(85.4275, rel=1e-12)
    # symmetric benchmark trading outputs, pre-repair
    assert s["symmetric_mean_pnl"] == pytest.approx(60.05384364740958, rel=1e-12)
    assert s["symmetric_std_pnl"] == pytest.approx(11.82087735178846, rel=1e-12)
    assert s["symmetric_mean_abs_inventory"] == pytest.approx(4.180310945273631, rel=1e-12)
    assert s["symmetric_mean_fills"] == pytest.approx(81.76, rel=1e-12)
    assert s["inventory_reduction_vs_symmetric_pct"] == pytest.approx(74.53235226735138, rel=1e-12)
    assert s["std_pnl_reduction_vs_symmetric_pct"] == pytest.approx(44.42097000938223, rel=1e-12)
    # distribution percentiles, reconciliation and the floor counts
    dist = res.artifacts["pnl_distribution"]
    assert dist["avellaneda_stoikov"]["p05"] == pytest.approx(46.55276974950034, rel=1e-12)
    assert dist["avellaneda_stoikov"]["p95"] == pytest.approx(68.10717107617667, rel=1e-12)
    assert dist["symmetric_quoting"]["p05"] == pytest.approx(41.54217082913729, rel=1e-12)
    assert dist["symmetric_quoting"]["p95"] == pytest.approx(78.7653315227741, rel=1e-12)
    assert s["reconciliation_max_abs_error"] == 0.0
    assert s["floored_quote_count_avellaneda_stoikov"] == 332
    assert s["floored_quote_count_symmetric"] == 0
    cmp = res.artifacts["comparison"]
    assert list(cmp["strategy"]) == ["avellaneda_stoikov", "symmetric_quoting"]
    assert float(cmp.loc[0, "max_abs_inventory"]) == 8.0
    assert float(cmp.loc[1, "max_abs_inventory"]) == 27.0
    assert float(cmp.loc[0, "sharpe_per_path"]) == pytest.approx(8.682665762744675, rel=1e-12)
    assert float(cmp.loc[1, "sharpe_per_path"]) == pytest.approx(5.080320340040042, rel=1e-12)
    # every column of the saved inventory-path table, pre-repair
    assert _inventory_paths_digest(res) == \
        "c3884f9960c0f06ca6d210cb32cfea61cfadc7754d17d32ad5e75b535e18a0d8"

    # recording enabled vs disabled on exactly the inputs ``run`` uses
    dt = HORIZON / N_STEPS
    n_paths = 400
    rng = np.random.default_rng(20261101)
    mid = np.empty((n_paths, N_STEPS + 1))
    mid[:, 0] = S0
    np.cumsum(SIGMA * math.sqrt(dt) * rng.standard_normal((n_paths, N_STEPS)), axis=1, out=mid[:, 1:])
    mid[:, 1:] += S0
    ua = rng.random((n_paths, N_STEPS))
    ub = rng.random((n_paths, N_STEPS))
    common = dict(gamma=GAMMA, sigma=SIGMA, kappa=KAPPA, A=A_INTENSITY, q_max=10_000_000, lot=LOT,
                  terminal="mark_at_mid")
    for skew in (True, False):
        recorded = MM._simulate(mid, ua, ub, dt, skew=skew, record_path=0, **common)
        silent = MM._simulate(mid, ua, ub, dt, skew=skew, record_path=None, **common)
        for key in ("pnl", "cash", "q_terminal", "mid_terminal", "liquidation_cost", "fills", "abs_inv",
                    "inv_path", "time_avg_abs_inv"):
            np.testing.assert_array_equal(recorded[key], silent[key], err_msg=f"{key} changed with recording")
        assert recorded["floored_quotes"] == silent["floored_quotes"]
        assert len(recorded["quotes"]) == N_STEPS and silent["quotes"] == []
        # the recorded rows are path 0 of the same arrays
        assert [row["mid"] for row in recorded["quotes"]] == mid[0, :-1].tolist()
        assert [row["inventory_after"] for row in recorded["quotes"]] == recorded["inv_path"][0, 1:].tolist()
