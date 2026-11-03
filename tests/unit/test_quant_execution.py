"""Almgren-Chriss execution (``quant.execution``): the schedule's boundaries and share conservation, the exact
risk-neutral (TWAP) limit, a hand-computed two-slice case, an independent Monte Carlo of the realised cost judged
against the sample's own standard error, the monotonicity of the risk-aversion trade-off, the stated convention and
units, and the convergence of the continuous closed form to the exact discrete optimum as ``tau -> 0``.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import execution as EX
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import MethodRefused, run_experiment, validate_params

# a small, hand-checkable parameter set (units: EGP, shares, sessions); kappa*tau = 0.30 so the schedule is a
# moderate front-load rather than a degenerate "trade everything in the first slice"
SMALL = dict(n_slices=4, total_shares=100.0, initial_price=10.0, sigma_ann=0.40, horizon_days=4.0,
             eta=7e-3, gamma=2e-4, lam=0.01, n_frontier=8, n_mc_paths=20000)


def _p(**kw):
    return validate_params(EX.SPEC, {**SMALL, **kw})


def _sigma(p):
    return p["initial_price"] * p["sigma_ann"] / math.sqrt(EX.SESSIONS_PER_YEAR)


# ------------------------------------------------------------------------------------------- 1. boundaries
def test_schedule_hits_its_boundaries_stays_monotone_and_conserves_shares():
    for n_slices, shares in ((2, 100.0), (4, 100.0), (10, 100_000.0), (500, 100_000.0), (7, 3.0)):
        tau = 4.0 / n_slices
        x = EX.closed_form_holdings(n_slices, shares, 0.0845, tau)
        assert x.shape == (n_slices + 1,)
        assert x[0] == shares                       # x_0 == X exactly
        assert x[-1] == 0.0                         # x_N == 0 exactly
        assert np.all(x >= 0.0)                     # no negative holdings, ever
        assert np.all(np.diff(x) <= 0.0)            # monotone non-increasing
        n = EX.trades_of(x)
        assert np.all(n >= 0.0)                     # a sell programme never buys
        # sum(n_k) == X: absolute 1e-12 is below one ULP of 1e5, so the invariant is stated relative to X and the
        # absolute form is asserted where X is small enough for it to be meaningful
        assert abs(n.sum() - shares) <= 1e-12 * shares
        if shares <= 1e3:
            assert abs(n.sum() - shares) <= 1e-12
    # the default parameter set conserves exactly
    p = _p()
    res = EX.run(None, p, 0, None)
    n = EX.trades_of(EX.closed_form_holdings(p["n_slices"], p["total_shares"],
                                             res.summary["kappa"], res.summary["tau_sessions"]))
    assert abs(n.sum() - p["total_shares"]) <= 1e-12


def test_the_reported_schedule_artifact_obeys_the_same_invariants():
    res = EX.run(None, _p(), 0, None)
    df = res.artifacts["schedule"]
    assert list(df.columns) == ["schedule", "slice", "holdings_before", "trade", "holdings_after", "expected_price",
                               "temp_cost", "perm_cost", "variance_contribution"]
    assert df["holdings_before"].iloc[0] == pytest.approx(100.0)
    assert df["holdings_after"].iloc[-1] == 0.0
    assert (df["trade"] >= 0).all()
    assert (df["holdings_after"] <= df["holdings_before"]).all()
    assert df["trade"].sum() == pytest.approx(100.0, rel=1e-12)
    assert (df["holdings_before"].iloc[1:].to_numpy() == df["holdings_after"].iloc[:-1].to_numpy()).all()
    assert df["temp_cost"].sum() == pytest.approx(res.summary["expected_cost_temporary"], rel=1e-12)
    assert df["perm_cost"].sum() == pytest.approx(res.summary["expected_cost_permanent"], rel=1e-12)
    assert df["variance_contribution"].sum() == pytest.approx(res.summary["cost_variance"], rel=1e-12)


# ------------------------------------------------------------------------------------------- 2. risk-neutral limit
def test_risk_neutral_limit_is_exactly_equal_slices():
    """lam = 0 gives kappa = 0, and the closed form must then be EXACTLY TWAP (to 1e-12), not merely close."""
    for n_slices, shares in ((2, 100.0), (4, 100.0), (10, 100_000.0), (63, 12345.0)):
        tau = 4.0 / n_slices
        assert EX.kappa_of(0.0, 0.5, 0.01) == 0.0
        x = EX.closed_form_holdings(n_slices, shares, EX.kappa_of(0.0, 0.5, 0.01), tau)
        twap = EX.twap_holdings(n_slices, shares)
        assert np.max(np.abs(x - twap)) <= 1e-12 * shares
        n = EX.trades_of(x)
        assert np.max(np.abs(n - shares / n_slices)) <= 1e-12 * shares
    p = _p(lam=0.0)
    s = EX.run(None, p, 0, None).summary
    assert s["kappa"] == 0.0
    assert s["expected_cost"] == pytest.approx(s["twap_expected_cost"], rel=1e-12)
    assert s["cost_std"] == pytest.approx(s["twap_cost_std"], rel=1e-12)
    assert s["objective_improvement_vs_twap"] == pytest.approx(0.0, abs=1e-9)


# ------------------------------------------------------------------------------------------- 3. hand computation
def test_hand_computed_two_slice_case():
    """N = 2, X = 100: every number below is computed by hand in this test and compared exactly.

    kappa = sqrt(lam sigma^2 / eta); x_1 = X sinh(kappa tau)/sinh(2 kappa tau) = X / (2 cosh(kappa tau));
    n_1 = X - x_1, n_2 = x_1; E[C] = (eta/tau)(n_1^2 + n_2^2) + gamma n_2 (X - x_1); Var[C] = sigma^2 tau x_1^2.
    """
    X, tau, sigma, eta, gamma, lam = 100.0, 1.0, 0.5, 0.01, 0.002, 0.5
    kappa = math.sqrt(lam * sigma * sigma / eta)
    assert kappa == pytest.approx(math.sqrt(12.5), rel=1e-15)
    x1_hand = X / (2.0 * math.cosh(kappa * tau))
    n1_hand, n2_hand = X - x1_hand, x1_hand
    temp_hand = (eta / tau) * (n1_hand ** 2 + n2_hand ** 2)
    perm_hand = gamma * n2_hand * (X - x1_hand)
    var_hand = sigma * sigma * tau * x1_hand ** 2

    x = EX.closed_form_holdings(2, X, kappa, tau)
    assert x[0] == X and x[-1] == 0.0
    assert x[1] == pytest.approx(x1_hand, rel=1e-15)
    n = EX.trades_of(x)
    assert n[0] == pytest.approx(n1_hand, rel=1e-15) and n[1] == pytest.approx(n2_hand, rel=1e-15)
    assert abs(n.sum() - X) <= 1e-12
    temp, perm, total = EX.expected_cost_parts(x, X, eta, gamma, tau)
    assert temp == pytest.approx(temp_hand, rel=1e-15)
    assert perm == pytest.approx(perm_hand, rel=1e-15)
    assert total == pytest.approx(temp_hand + perm_hand, rel=1e-15)
    assert EX.cost_variance(x, sigma, tau) == pytest.approx(var_hand, rel=1e-15)
    # the permanent component is the gross charge minus the payback the trade sizes earn back
    assert perm == pytest.approx(0.5 * gamma * X * X - 0.5 * gamma * (n1_hand ** 2 + n2_hand ** 2), rel=1e-12)
    # and TWAP on the same inputs, by hand
    twap_temp = (eta / tau) * 2 * (X / 2) ** 2
    twap_perm = gamma * (X / 2) * (X - X / 2)
    assert EX.expected_cost_parts(EX.twap_holdings(2, X), X, eta, gamma, tau) == pytest.approx(
        (twap_temp, twap_perm, twap_temp + twap_perm), rel=1e-15)


# ------------------------------------------------------------------------------------------- 3b. tau != 1 (T-036)
def _tau_cases():
    """Temporary cost is (eta/tau) * sum n_k^2, so tau must matter. Hand values (gamma = 0, eta = 0.01):

    * schedule x = (10, 6, 0), n = (4, 6), sum n^2 = 52: tau = 0.5 -> (0.01/0.5) * 52 = 1.04; tau = 2 -> (0.01/2) * 52 =
      0.26.  (eta*tau in place of eta/tau would give 0.26 and 1.04 -- swapped -- and tau = 1 would give 0.52 either way.)
    * TWAP, X = 100, N = 4, n_k = 25, sum n^2 = 2500, lam = 0: horizon 2 (tau = 0.5) -> 0.02 * 2500 = 50; horizon 8
      (tau = 2) -> 0.005 * 2500 = 12.5, through run()'s own summary.
    """
    x = np.array([10.0, 6.0, 0.0])
    for tau, hand in ((0.5, 1.04), (2.0, 0.26), (1.0, 0.52)):
        assert EX.expected_cost_parts(x, 10.0, 0.01, 0.0, tau)[0] == pytest.approx(hand, rel=1e-12)
    for horizon, hand in ((2.0, 50.0), (8.0, 12.5)):
        s = EX.run(None, _p(gamma=0.0, lam=0.0, horizon_days=horizon, eta=0.01, n_slices=4), 0, None).summary
        assert s["expected_cost_temporary"] == pytest.approx(hand, rel=1e-12)


def test_temporary_cost_uses_eta_over_tau_at_tau_not_one_by_hand():
    _tau_cases()


def test_the_eta_times_tau_mutant_fails_the_tau_not_one_hand_cases(monkeypatch):
    real = EX.expected_cost_parts

    def mutant(x, total_shares, eta, gamma, tau):
        temp, perm, _ = real(x, total_shares, eta, gamma, 1.0)           # (eta/1) sum n^2 ...
        temp = temp * tau                                                 # ... times tau = eta*tau instead of eta/tau
        return temp, perm, temp + perm

    monkeypatch.setattr(EX, "expected_cost_parts", mutant)
    x = np.array([10.0, 6.0, 0.0])
    # the mutant values are exactly eta*tau*sum n^2 (the swapped hand values of the docstring)
    assert EX.expected_cost_parts(x, 10.0, 0.01, 0.0, 0.5)[0] == pytest.approx(0.26, rel=1e-12)
    assert EX.expected_cost_parts(x, 10.0, 0.01, 0.0, 2.0)[0] == pytest.approx(1.04, rel=1e-12)
    with pytest.raises(AssertionError):
        _tau_cases()
    # the same mutant is invisible at tau = 1, which is why every earlier case in this file missed it
    assert EX.expected_cost_parts(x, 10.0, 0.01, 0.0, 1.0)[0] == pytest.approx(0.52, rel=1e-12)


# ------------------------------------------------------------------------------------------- 4. analytic vs MC
def test_monte_carlo_of_the_realised_cost_matches_the_analytic_moments():
    """The tolerance is the sample's OWN standard error (4 of them for the mean, 4 asymptotic ones for the sd), not an
    arbitrary percentage: the Monte Carlo simulates the full price path and the realised shortfall independently."""
    p = _p(n_mc_paths=20000)
    s = EX.run(None, p, 12345, None).summary
    mc = s["monte_carlo"]
    m = mc["paths"]
    assert m == 20000
    se_mean = mc["realised_cost_sd"] / math.sqrt(m)
    assert se_mean == pytest.approx(mc["standard_error_of_mean"], rel=1e-12)
    assert abs(mc["realised_cost_mean"] - s["expected_cost"]) <= 4.0 * se_mean
    sd_se = math.sqrt(2.0 / (m - 1)) * s["cost_std"]
    assert abs(mc["realised_cost_sd"] - s["cost_std"]) <= 4.0 * sd_se
    assert mc["paths_with_nonpositive_price"] == 0
    # the same check on the default (larger, longer) programme
    s2 = EX.run(None, validate_params(EX.SPEC, {}), 7, None).summary
    se2 = s2["monte_carlo"]["realised_cost_sd"] / math.sqrt(s2["monte_carlo"]["paths"])
    assert abs(s2["monte_carlo"]["realised_cost_mean"] - s2["expected_cost"]) <= 4.0 * se2


def test_the_monte_carlo_is_seeded_and_reproducible():
    a = EX.run(None, _p(), 99, None).summary["monte_carlo"]
    b = EX.run(None, _p(), 99, None).summary["monte_carlo"]
    c = EX.run(None, _p(), 100, None).summary["monte_carlo"]
    assert a == b
    assert a["realised_cost_mean"] != c["realised_cost_mean"]


# ------------------------------------------------------------------------------------------- 5. monotonicity
def test_larger_risk_aversion_lowers_cost_std_and_raises_expected_cost():
    sigma, eta, gamma, tau, X = 0.3779644730092272, 2e-6, 4e-7, 1.0, 100_000.0
    prev_cost = prev_std = None
    for lam in (0.0, 1e-8, 3e-8, 1e-7, 3e-7, 1e-6, 3e-6, 1e-5):
        kappa = EX.kappa_of(lam, sigma, eta)
        x = EX.closed_form_holdings(10, X, kappa, tau)
        _, _, total = EX.expected_cost_parts(x, X, eta, gamma, tau)
        std = math.sqrt(EX.cost_variance(x, sigma, tau))
        if prev_cost is not None:
            assert total > prev_cost                     # strictly larger expected cost
            assert std < prev_std                        # strictly smaller cost std
        prev_cost, prev_std = total, std
    # and the frontier artifact reports the same ordering
    fr = EX.run(None, validate_params(EX.SPEC, {}), 0, None).artifacts["frontier"]
    assert (fr["expected_cost"].diff().dropna() > 0).all()
    assert (fr["cost_std"].diff().dropna() < 0).all()
    assert (fr["lam"].diff().dropna() > 0).all()


def test_larger_sigma_increases_kappa():
    prev = None
    for sigma in (0.05, 0.1, 0.2, 0.4, 0.8):
        kappa = EX.kappa_of(1e-7, sigma, 2e-6)
        if prev is not None:
            assert kappa > prev
        prev = kappa
    assert EX.kappa_of(1e-7, 0.4, 2e-6) == pytest.approx(math.sqrt(1e-7 * 0.16 / 2e-6), rel=1e-15)


# ------------------------------------------------------------------------------------------- 6. convention/units
def test_the_convention_and_the_units_are_stated_in_the_summary():
    s = EX.run(None, _p(), 0, None).summary
    for key in ("convention", "n_slices", "total_shares", "expected_cost", "cost_std", "objective",
                "twap_expected_cost", "twap_cost_std", "objective_improvement_vs_twap", "kappa", "eta_units",
                "gamma_units", "lam"):
        assert key in s, f"summary is missing {key}"
    assert isinstance(s["convention"], str) and len(s["convention"]) > 200
    for token in ("TEMPORARY", "PERMANENT", "kappa", "TWAP"):
        assert token in s["convention"]
    for key in ("eta_units", "gamma_units", "sigma_units", "lam_units", "tau_units"):
        assert isinstance(s[key], str) and len(s[key]) > 10, f"{key} must carry its unit"
    assert "share" in s["eta_units"] and "session" in s["eta_units"]
    assert "share" in s["gamma_units"]
    # the module-level convention constant is the one the engine reports
    assert s["convention"] == EX.CONVENTION
    # eta's stated unit is the one the code uses: cost of a slice is (eta/tau) * n^2
    p = _p()
    tau = p["horizon_days"] / p["n_slices"]
    x = EX.closed_form_holdings(p["n_slices"], p["total_shares"], s["kappa"], tau)
    n = EX.trades_of(x)
    assert EX.expected_cost_parts(x, p["total_shares"], p["eta"], 0.0, tau)[0] == pytest.approx(
        (p["eta"] / tau) * float((n ** 2).sum()), rel=1e-15)


# ------------------------------------------------------------------------------------------- 7. discrete vs continuous
def test_continuous_closed_form_converges_to_the_exact_discrete_optimum_as_tau_shrinks():
    """Why the two formulations differ: the exact minimiser of the DISCRETE objective carries the permanent-impact
    payback through eta_tilde = eta/tau - gamma/2 and through cosh(theta) = 1 + lam sigma^2 tau / (2 eta_tilde), so
    its decay rate is theta/tau, not sqrt(lam sigma^2/eta). As tau -> 0, eta_tilde -> eta/tau and
    theta/tau -> sqrt(lam sigma^2/eta). The measured order is first order in tau when gamma > 0 (the O(tau) term is
    the -gamma/2 inside eta_tilde) and second order when gamma = 0; both are asserted numerically here."""
    X, eta, lam, s0, T = 100_000.0, 2e-6, 1e-7, 20.0, 8.0
    sigma = s0 * 0.30 / math.sqrt(EX.SESSIONS_PER_YEAR)
    for gamma, min_ratio in ((4e-7, 1.9), (0.0, 3.5)):
        gaps = []
        for n in (8, 16, 32, 64):
            tau = T / n
            closed = EX.closed_form_holdings(n, X, EX.kappa_of(lam, sigma, eta), tau)
            exact = EX.exact_discrete_holdings(n, X, sigma, eta, gamma, lam, tau)
            gaps.append(float(np.max(np.abs(closed - exact))) / X)
        ratios = [gaps[i] / gaps[i + 1] for i in range(len(gaps) - 1)]
        assert all(r > min_ratio for r in ratios), (gamma, gaps, ratios)
        assert gaps[-1] < gaps[0]
    # kappa_discrete -> kappa as tau -> 0
    prev = None
    for n in (8, 16, 32, 64, 128):
        tau = T / n
        exact = EX.exact_discrete_holdings(n, X, sigma, eta, 4e-7, lam, tau)
        kd = 2.0 * math.asinh(math.sqrt(lam * sigma * sigma * tau / EX.eta_tilde(eta, 4e-7, tau)) / 2.0) / tau
        err = abs(kd - EX.kappa_of(lam, sigma, eta))
        if prev is not None:
            assert err < prev
        prev = err


def test_the_exact_discrete_schedule_is_the_stationary_point_of_the_discrete_objective():
    """The exact schedule zeroes the gradient of J(x) = eta_tilde sum n^2 + lam sigma^2 tau sum x^2, and its objective
    is never worse than the reported closed form's. A tiny objective gap is therefore an output, not a hidden error."""
    X, sigma, eta, gamma, lam, tau = 100_000.0, 0.3779644730092272, 2e-6, 4e-7, 1e-7, 1.0
    n_slices = 10
    x = EX.exact_discrete_holdings(n_slices, X, sigma, eta, gamma, lam, tau)
    et = EX.eta_tilde(eta, gamma, tau)
    grad = np.array([et * (2.0 * x[j] - x[j - 1] - x[j + 1]) + lam * sigma * sigma * tau * x[j]
                     for j in range(1, n_slices)])
    scale = et * X
    assert np.max(np.abs(grad)) <= 1e-9 * scale
    _, _, exact_total = EX.expected_cost_parts(x, X, eta, gamma, tau)
    exact_obj = exact_total + lam * EX.cost_variance(x, sigma, tau)
    closed = EX.closed_form_holdings(n_slices, X, EX.kappa_of(lam, sigma, eta), tau)
    _, _, closed_total = EX.expected_cost_parts(closed, X, eta, gamma, tau)
    closed_obj = closed_total + lam * EX.cost_variance(closed, sigma, tau)
    assert exact_obj <= closed_obj + 1e-9 * abs(closed_obj)
    # and the engine reports both
    s = EX.run(None, validate_params(EX.SPEC, {}), 0, None).summary
    assert s["exact_discrete_status"] == "computed"
    assert s["exact_discrete_objective"] <= s["objective"]
    assert s["closed_form_objective_gap"] >= 0.0


# ------------------------------------------------------------------------------------------- 8. frontier
def test_frontier_spans_the_risk_neutral_limit_to_the_requested_lambda():
    p = _p(n_frontier=8)
    fr = EX.run(None, p, 0, None).artifacts["frontier"]
    assert len(fr) >= 8
    assert fr["lam"].iloc[0] == 0.0                       # the risk-neutral TWAP point is on the frontier
    assert fr["kappa"].iloc[0] == 0.0
    assert p["lam"] in set(fr["lam"])                     # the requested lambda is always a frontier point
    row = fr[fr["lam"] == p["lam"]].iloc[0]
    s = EX.run(None, p, 0, None).summary
    assert row["expected_cost"] == pytest.approx(s["expected_cost"], rel=1e-12)
    assert row["objective"] == pytest.approx(s["objective"], rel=1e-12)
    assert (fr["objective"] >= fr["expected_cost"] - 1e-9).all()
    # mean_trade is X/N for every schedule (share conservation, up to float noise), concentration is 1 for TWAP
    assert np.allclose(fr["mean_trade"].to_numpy(), 25.0, rtol=1e-12)
    assert fr["trade_concentration"].iloc[0] == pytest.approx(1.0, rel=1e-12)
    assert (fr["trade_concentration"].iloc[1:] > 1.0).all()


def test_comparison_puts_almgren_chriss_twap_and_the_exact_optimum_side_by_side():
    s = EX.run(None, _p(), 0, None)
    cmp = s.artifacts["comparison"]
    assert list(cmp["strategy"]) == ["almgren_chriss", "twap", "exact_discrete"]
    row = cmp.set_index("strategy")
    assert row.loc["almgren_chriss", "expected_cost"] == pytest.approx(s.summary["expected_cost"], rel=1e-12)
    assert row.loc["twap", "expected_cost"] == pytest.approx(s.summary["twap_expected_cost"], rel=1e-12)
    # lam > 0: the AC schedule must beat TWAP on the stated objective, and pay more expected cost to do so
    assert row.loc["almgren_chriss", "objective"] < row.loc["twap", "objective"]
    assert row.loc["almgren_chriss", "expected_cost"] > row.loc["twap", "expected_cost"]
    assert row.loc["almgren_chriss", "cost_std"] < row.loc["twap", "cost_std"]


# ------------------------------------------------------------------------------------------- 9. refusals
@pytest.mark.parametrize("bad,message", [
    ({"eta": 0.0}, "eta must be within"),
    ({"gamma": -1e-7}, "gamma must be within"),
    ({"lam": -1.0}, "lam must be within"),
    ({"sigma_ann": 0.0}, "sigma_ann must be within"),
    ({"n_slices": 1}, "n_slices must be within"),
    ({"total_shares": 0.0}, "total_shares must be within"),
    ({"initial_price": 0.0}, "initial_price must be within"),
    ({"horizon_days": 0.0}, "horizon_days must be within"),
    ({"n_mc_paths": 10}, "n_mc_paths must be within"),
])
def test_out_of_range_parameters_are_refused_with_an_actionable_message(bad, message):
    with pytest.raises(ValueError, match=message):
        validate_params(EX.SPEC, {**SMALL, **bad})


@pytest.mark.parametrize("bad,message", [
    ({"eta": 0.0}, "eta must be positive"),
    ({"gamma": -1.0}, "gamma must be non-negative"),
    ({"lam": -1.0}, "lam must be non-negative"),
    ({"sigma_ann": 0.0}, "sigma_ann must be positive"),
    ({"total_shares": -5.0}, "total_shares must be positive"),
    ({"initial_price": -1.0}, "initial_price must be positive"),
    ({"horizon_days": -1.0}, "horizon_days must be positive"),
    ({"n_slices": 1}, "n_slices must be at least 2"),
])
def test_the_engine_itself_refuses_degenerate_parameters(bad, message):
    p = _p()
    p.update(bad)
    with pytest.raises(ValueError, match=message):
        EX.run(None, p, 0, None)


def test_a_missing_seed_is_refused_because_the_monte_carlo_check_needs_one():
    with pytest.raises(ValueError, match="needs a seed"):
        EX.run(None, _p(), None, None)


def test_the_exact_discrete_schedule_is_undefined_and_run_refuses_when_the_payback_exceeds_the_temporary_charge():
    """eta/tau <= gamma/2 leaves no valid interior optimum in the discrete problem. Since T-036 run() refuses (it used
    to report the closed form with a status string); the exact-schedule function itself still raises."""
    p = _p(eta=0.01, gamma=0.03, horizon_days=4.0, n_slices=4)      # eta/tau = 0.01 < gamma/2 = 0.015
    with pytest.raises(MethodRefused, match=r"eta/tau = 0\.01 does not exceed gamma/2 = 0\.015"):   # T-036: run() refuses
        EX.run(None, p, 0, None)
    with pytest.raises(ValueError, match="no interior optimum"):
        EX.exact_discrete_holdings(4, 100.0, 0.5, 0.01, 0.03, 0.5, 1.0)


# ------------------------------------------------------------------------------------------- 10. workbench path
def test_the_engine_declares_no_panel_so_a_data_panel_is_refused_by_the_workbench(tmp_path):
    assert EX.SPEC.panel_kinds == ("none",) and EX.VERSION == "almgren-chriss/2"
    with pytest.raises(ValueError, match="accepts panels"):
        run_experiment(QuantHome(tmp_path / "q3"), "execution", panel_spec={"kind": "synthetic", "seed": 5,
                                                                          "n_assets": 3, "n_sessions": 40},
                       params={"n_slices": 6}, seed=1)


def test_the_engine_runs_through_the_workbench_and_saves_its_artifacts(tmp_path):
    home = QuantHome(tmp_path / "q")
    rec, created = run_experiment(home, "execution", panel_spec={"kind": "none"},
                                  params={"n_slices": 6, "total_shares": 50_000.0}, seed=2024)
    assert created and rec.status == "SUCCEEDED", rec.error
    assert rec.engine == "execution" and rec.engine_version.startswith("almgren-chriss/2+")
    for name in ("schedule", "frontier", "comparison", "schedule_exact_discrete"):
        assert name in rec.artifacts
    sched = home.table(rec.experiment_id, "schedule")
    assert isinstance(sched, pd.DataFrame) and len(sched) == 6
    assert sched["trade"].sum() == pytest.approx(50_000.0, rel=1e-12)
    assert rec.summary["convention"].startswith("discrete Almgren-Chriss")
    # the same inputs return the stored record (never a silent re-run)
    again, created2 = run_experiment(home, "execution", panel_spec={"kind": "none"},
                                     params={"n_slices": 6, "total_shares": 50_000.0}, seed=2024)
    assert not created2 and again.experiment_id == rec.experiment_id


def test_a_refusal_is_recorded_by_the_workbench_with_its_reason(tmp_path):
    """A parameter the engine refuses is stored with its actionable reason; the register never hides a failed attempt.
    (Parameter ranges are checked before the record is opened, so the refusal must come from the engine itself.)"""
    home = QuantHome(tmp_path / "q2")
    rec, _ = run_experiment(home, "execution", panel_spec={"kind": "none"}, params={"n_slices": 4}, seed=None)
    # the engine declined for a stated reason: REFUSED (a refusal), not FAILED (a crash)
    assert rec.status == "REFUSED"
    assert "needs a seed" in rec.error
    with pytest.raises(ValueError, match="n_slices must be within"):
        run_experiment(home, "execution", panel_spec={"kind": "none"}, params={"n_slices": 1}, seed=1)
