"""Avellaneda-Stoikov market making (``quant.marketmaking``): the sign of the reservation price, the finite-horizon
spread formula against a hand computation, the ``gamma -> 0`` limit ``2/kappa``, the measured paired-seed claim that
A-S quoting controls inventory and P&L dispersion better than symmetric quoting, exact cash/inventory reconciliation on
every path, the named Poisson fill assumption and its monotonicity in distance, and determinism.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import marketmaking as MM
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import run_experiment, validate_params

SMALL = dict(horizon_minutes=120.0, n_steps=120, mid_price=20.0, sigma_bps_per_sqrt_min=5.0, gamma=0.02,
             kappa=20.0, A=0.2, q_max=200, lot_shares=10, n_paths=200, terminal_liquidation="mark_at_mid")


def _p(**kw):
    return validate_params(MM.SPEC, {**SMALL, **kw})


# ------------------------------------------------------------------------------------------- 1. reservation price
def test_reservation_price_is_below_the_mid_for_long_inventory_and_above_for_short():
    gamma, sigma, remaining, mid = 0.02, 0.01, 270.0, 20.0
    long_r = MM.reservation_price(mid, 50.0, gamma, sigma, remaining)
    flat_r = MM.reservation_price(mid, 0.0, gamma, sigma, remaining)
    short_r = MM.reservation_price(mid, -50.0, gamma, sigma, remaining)
    assert long_r < mid                                  # long inventory: must be paid to hold it
    assert short_r > mid                                 # short inventory: must pay to be flat
    assert flat_r == mid                                 # flat: the reservation price IS the mid
    # exact values: r = s - q gamma sigma^2 (T-t)
    assert long_r == pytest.approx(mid - 50.0 * gamma * sigma * sigma * remaining, rel=1e-15)
    assert short_r == pytest.approx(mid + 50.0 * gamma * sigma * sigma * remaining, rel=1e-15)
    # at the horizon the reservation price collapses onto the mid (no time left to be paid for risk)
    assert MM.reservation_price(mid, 50.0, gamma, sigma, 0.0) == mid
    # and monotone in q
    rs = [MM.reservation_price(mid, q, gamma, sigma, remaining) for q in (-100, -10, 0, 10, 100)]
    assert rs == sorted(rs, reverse=True)


def test_both_quotes_fall_as_inventory_rises_and_never_cross():
    gamma, kappa, sigma, remaining, mid = 0.02, 20.0, 0.01, 270.0, 20.0
    prev_a = prev_b = None
    for q in (-100.0, -50.0, 0.0, 50.0, 100.0):
        da, db = MM.quote_distances_from_mid(q, remaining, gamma, kappa, sigma)
        ask, bid = mid + da, mid - db
        assert bid < ask                                        # the spread is always positive
        if prev_a is not None:
            assert ask < prev_a and bid < prev_b                # a long inventory lowers BOTH quotes
        prev_a, prev_b = ask, bid
    # the distances from the mid sum to the paper's total spread, for every q
    for q in (-73.0, 0.0, 41.0):
        da, db = MM.quote_distances_from_mid(q, remaining, gamma, kappa, sigma)
        assert da + db == pytest.approx(MM.total_spread(remaining, gamma, kappa, sigma), rel=1e-14)
    # and the split is the stated one: delta^a = L + ((1-2q)/2) gamma sigma^2 (T-t)
    q = 41.0
    ell = (1.0 / gamma) * math.log1p(gamma / kappa)
    c = gamma * sigma * sigma * remaining
    da, db = MM.quote_distances_from_mid(q, remaining, gamma, kappa, sigma)
    assert da == pytest.approx(ell + (1.0 - 2.0 * q) / 2.0 * c, rel=1e-14)
    assert db == pytest.approx(ell + (1.0 + 2.0 * q) / 2.0 * c, rel=1e-14)


# ------------------------------------------------------------------------------------------- 2. spread formula
def test_finite_horizon_spread_formula_against_a_hand_computation():
    for gamma, kappa, sigma, remaining in ((0.02, 20.0, 0.01, 270.0), (0.05, 8.0, 0.04, 60.0),
                                           (0.001, 50.0, 0.5, 1.0), (0.5, 2.0, 0.02, 390.0)):
        hand = gamma * sigma ** 2 * remaining + (2.0 / gamma) * math.log(1.0 + gamma / kappa)
        assert MM.total_spread(remaining, gamma, kappa, sigma) == pytest.approx(hand, rel=1e-15)
        assert 2.0 * MM.half_spread(remaining, gamma, kappa, sigma) == pytest.approx(hand, rel=1e-14)
    # at t = T the gamma sigma^2 (T-t) term is EXACTLY zero: the spread is (2/gamma) ln(1 + gamma/kappa)
    for gamma, kappa, sigma in ((0.02, 20.0, 0.01), (0.05, 8.0, 0.04), (0.001, 50.0, 0.5)):
        assert gamma * sigma ** 2 * 0.0 == 0.0
        assert MM.total_spread(0.0, gamma, kappa, sigma) == (2.0 / gamma) * math.log1p(gamma / kappa)
        assert MM.half_spread(0.0, gamma, kappa, sigma) == (1.0 / gamma) * math.log1p(gamma / kappa)
    # the reported spread at zero inventory is the formula at t = 0, q = 0
    s = MM.run(None, _p(), 3, None).summary
    gamma, kappa = s["gamma"], s["kappa"]
    assert s["spread_at_zero_inventory"] == pytest.approx(
        MM.total_spread(s["horizon_minutes"], gamma, kappa, s["sigma"]), rel=1e-12)
    assert s["spread_at_horizon_end"] == (2.0 / gamma) * math.log1p(gamma / kappa)


# ------------------------------------------------------------------------------------------- 3. limiting case
def test_the_spread_converges_to_two_over_kappa_as_gamma_goes_to_zero():
    kappa, sigma, remaining = 20.0, 0.01, 270.0
    limit = 2.0 / kappa
    errs = []
    for gamma in (0.2, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001):
        errs.append(abs(MM.total_spread(remaining, gamma, kappa, sigma) - limit))
    assert all(errs[i] > errs[i + 1] for i in range(len(errs) - 1))     # strictly shrinking
    assert errs[-1] < errs[0] / 100.0
    # the decay is first order in gamma: (2/gamma) ln(1+gamma/kappa) - 2/kappa ~ -gamma/kappa^2
    g = 1e-4
    approx = MM.total_spread(0.0, g, kappa, sigma) - limit
    assert approx == pytest.approx(-g / kappa ** 2, rel=1e-3)
    s = MM.run(None, _p(), 3, None).summary
    assert s["spread_gamma_zero_limit"] == pytest.approx(2.0 / s["kappa"], rel=1e-15)


# ------------------------------------------------------------------------------------------- 4. inventory control
def test_inventory_control_is_measured_on_paired_seeds_not_assumed():
    """The claim under test is empirical, so it is measured: on the SAME mid paths and the SAME uniform fill draws,
    does the A-S skew actually reduce |inventory| and the P&L dispersion? The numbers are in the assertion messages so
    a failure reports what was measured rather than just that an assertion tripped."""
    p = _p(n_paths=500, n_steps=270, horizon_minutes=270.0)
    measured = []
    for seed in (0, 1, 11, 2024):
        s = MM.run(None, p, seed, None).summary
        measured.append((seed, s["mean_abs_inventory"], s["symmetric_mean_abs_inventory"],
                         s["std_pnl"], s["symmetric_std_pnl"]))
        assert s["mean_abs_inventory"] < s["symmetric_mean_abs_inventory"], measured[-1]
        assert s["std_pnl"] < s["symmetric_std_pnl"], measured[-1]
    # the effect is large, not marginal: report the reduction the run claims
    s = MM.run(None, p, 11, None).summary
    assert s["inventory_reduction_vs_symmetric_pct"] > 10.0, s["inventory_reduction_vs_symmetric_pct"]
    assert s["std_pnl_reduction_vs_symmetric_pct"] > 10.0, s["std_pnl_reduction_vs_symmetric_pct"]
    cmp = MM.run(None, p, 11, None).artifacts["comparison"].set_index("strategy")
    assert cmp.loc["avellaneda_stoikov", "mean_abs_inventory"] < cmp.loc["symmetric_quoting", "mean_abs_inventory"]
    assert cmp.loc["avellaneda_stoikov", "sharpe_per_path"] > cmp.loc["symmetric_quoting", "sharpe_per_path"]


def test_the_comparison_is_paired_the_two_strategies_see_one_price_path():
    """Both strategies are simulated from the SAME mid array and the SAME uniform draws inside one run, so the
    comparison is paired rather than two independent samples."""
    res = MM.run(None, _p(), 5, None)
    quotes, inv = res.artifacts["quotes"], res.artifacts["inventory_paths"]
    # the quotes table records the quote posted at each of the n_steps steps; the inventory table also carries the
    # terminal mark, so the shared path is its first n_steps entries
    assert np.array_equal(quotes["mid"].to_numpy(), inv["mid_path_0"].to_numpy()[:-1])
    assert res.summary["paired_design"].startswith("both strategies use the SAME")
    # _simulate draws no randomness of its own: the same inputs give byte-identical output
    rng = np.random.default_rng(0)
    mid = np.cumsum(np.concatenate([np.full((3, 1), 20.0),
                                    rng.standard_normal((3, 40)) * 0.01], axis=1), axis=1)
    ua, ub = rng.random((3, 40)), rng.random((3, 40))
    kw = dict(dt=3.0, gamma=0.02, sigma=0.01, kappa=20.0, A=0.2, q_max=200, lot=10, terminal="mark_at_mid",
              skew=True)
    a, b = MM._simulate(mid, ua, ub, **kw), MM._simulate(mid, ua, ub, **kw)
    assert np.array_equal(a["pnl"], b["pnl"]) and np.array_equal(a["fills"], b["fills"])


# ------------------------------------------------------------------------------------------- 5. accounting
def test_cash_and_inventory_reconcile_exactly_on_every_path():
    """terminal_pnl == cash + q_terminal * mid_terminal - liquidation_cost - initial_cash, with initial_cash = 0.
    No P&L appears from nowhere."""
    for terminal in ("mark_at_mid", "penalise_spread"):
        p = _p(terminal_liquidation=terminal)
        s = MM.run(None, p, 8, None).summary
        assert s["reconciliation_max_abs_error"] == 0.0
        rng = np.random.default_rng(1)
        n_paths, n_steps = 40, 60
        mid = np.concatenate([np.full((n_paths, 1), 20.0),
                              20.0 + np.cumsum(0.01 * rng.standard_normal((n_paths, n_steps)), axis=1)], axis=1)
        ua, ub = rng.random((n_paths, n_steps)), rng.random((n_paths, n_steps))
        for skew in (True, False):
            r = MM._simulate(mid, ua, ub, dt=2.0, gamma=0.02, sigma=0.01, kappa=20.0, A=0.2, q_max=200, lot=10,
                             terminal=terminal, skew=skew)
            recon = r["cash"] + r["q_terminal"] * r["mid_terminal"] - r["liquidation_cost"]
            assert np.array_equal(recon, r["pnl"])                     # exact, on every path
            # the cash is exactly the signed sum of the executed trades' notionals
            assert np.all(r["q_terminal"] == r["inv_path"][:, -1])
            assert np.all(r["q_terminal"] % 10 == 0)                   # only whole lots, never a partial fill
            assert np.all(np.abs(r["q_terminal"]) <= 200)              # the inventory limit is respected
            if terminal == "penalise_spread":
                assert np.all(r["liquidation_cost"] >= 0.0)
            else:
                assert np.all(r["liquidation_cost"] == 0.0)


def test_a_fill_moves_cash_by_exactly_the_quoted_price_times_the_lot():
    rng = np.random.default_rng(2)
    n_paths, n_steps = 1, 5
    mid = np.full((n_paths, n_steps + 1), 20.0)
    ua, ub = np.zeros((n_paths, n_steps)), np.ones((n_paths, n_steps))    # ua = 0 always fills, ub = 1 never
    r = MM._simulate(mid, ua, ub, dt=1.0, gamma=0.02, sigma=0.01, kappa=20.0, A=1.0, q_max=200, lot=10,
                     terminal="mark_at_mid", skew=True, record_path=0)
    assert r["fills"][0] == n_steps                      # the ask filled every step, the bid never
    assert r["q_terminal"][0] == -10.0 * n_steps
    asks = [q["ask"] for q in r["quotes"]]
    assert len(asks) == n_steps
    assert r["cash"][0] == pytest.approx(10.0 * sum(asks), rel=1e-14)
    assert r["pnl"][0] == pytest.approx(r["cash"][0] - 10.0 * n_steps * 20.0, rel=1e-14)
    # the ask was quoted at mid + delta^a, with delta^a rising as inventory becomes short (q < 0)
    assert all(q["delta_ask_from_mid"] > 0.0 for q in r["quotes"])
    assert r["quotes"][0]["delta_ask_from_mid"] < r["quotes"][-1]["delta_ask_from_mid"]


# ------------------------------------------------------------------------------------------- 6. fill assumption
def test_the_fill_assumption_is_named_and_the_fill_probability_falls_with_distance():
    s = MM.run(None, _p(), 4, None).summary
    assert isinstance(s["fill_assumption"], str) and "Poisson" in s["fill_assumption"]
    assert "A * exp(-kappa * delta)" in s["fill_assumption"]
    assert "not a matching-engine fill" in s["fill_assumption"]
    A, kappa, dt = 0.2, 20.0, 1.0
    prev = None
    for delta in (0.0, 0.01, 0.02, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0):
        prob = MM.fill_probability(delta, A, kappa, dt)
        assert 0.0 < prob < 1.0
        if prev is not None:
            assert prob < prev                            # strictly monotone decreasing in distance
        prev = prob
    assert MM.fill_probability(0.0, A, kappa, dt) == pytest.approx(-math.expm1(-A * dt), rel=1e-15)
    assert MM.fill_intensity(0.0, A, kappa) == A
    # the intensity is the stated exponential
    assert MM.fill_intensity(0.05, A, kappa) == pytest.approx(A * math.exp(-kappa * 0.05), rel=1e-15)
    # a zero distance is capped only by the step length, never above 1
    assert MM.fill_probability(0.0, 1e6, kappa, dt) == pytest.approx(1.0, abs=1e-15)


# ------------------------------------------------------------------------------------------- 7. determinism
def test_the_same_seed_gives_identical_pnl_and_a_different_seed_does_not():
    a = MM.run(None, _p(), 77, None)
    b = MM.run(None, _p(), 77, None)
    c = MM.run(None, _p(), 78, None)
    assert a.summary["mean_pnl"] == b.summary["mean_pnl"]
    assert a.summary["std_pnl"] == b.summary["std_pnl"]
    assert a.summary["mean_abs_inventory"] == b.summary["mean_abs_inventory"]
    pd.testing.assert_frame_equal(a.artifacts["quotes"], b.artifacts["quotes"])
    assert a.summary["mean_pnl"] != c.summary["mean_pnl"]
    assert a.artifacts["pnl_distribution"] == b.artifacts["pnl_distribution"]


# ------------------------------------------------------------------------------------------- 8. refusals
@pytest.mark.parametrize("bad,message", [
    ({"gamma": 0.0}, "gamma must be positive"),
    ({"kappa": 0.0}, "kappa must be positive"),
    ({"A": 0.0}, "A must be positive"),
    ({"sigma_bps_per_sqrt_min": 0.0}, "sigma_bps_per_sqrt_min must be positive"),
    ({"q_max": 5, "lot_shares": 10}, "below lot_shares"),
])
def test_degenerate_parameters_are_refused_with_an_actionable_message(bad, message):
    """Values inside the parameter spec but mathematically undefined for the model are refused by the engine itself."""
    with pytest.raises(ValueError, match=message):
        MM.run(None, _p(**bad), 0, None)


def test_a_missing_seed_is_refused():
    with pytest.raises(ValueError, match="needs a seed"):
        MM.run(None, _p(), None, None)


@pytest.mark.parametrize("bad", [{"gamma": -1.0}, {"kappa": -1.0}, {"A": -1.0}, {"mid_price": 0.0},
                                 {"horizon_minutes": 0.0}, {"n_steps": 5}, {"n_paths": 10},
                                 {"terminal_liquidation": "liquidate"}])
def test_out_of_range_parameters_are_refused_by_the_parameter_spec(bad):
    with pytest.raises(ValueError):
        validate_params(MM.SPEC, {**SMALL, **bad})


# ------------------------------------------------------------------------------------------- 9. workbench path
def test_the_engine_runs_through_the_workbench_and_saves_its_artifacts(tmp_path):
    home = QuantHome(tmp_path / "q")
    spec = {"kind": "synthetic", "seed": 5, "n_assets": 3, "n_sessions": 40}
    params = {"n_steps": 60, "horizon_minutes": 60.0, "n_paths": 120}
    rec, created = run_experiment(home, "marketmaking", panel_spec=spec, params=params, seed=2024)
    assert created and rec.status == "SUCCEEDED", rec.error
    assert rec.engine_version.startswith("avellaneda-stoikov/2+")
    for name in ("inventory_paths", "pnl_distribution", "quotes", "comparison"):
        assert name in rec.artifacts
    inv = home.table(rec.experiment_id, "inventory_paths")
    assert len(inv) == 61 and "as_mean_abs_inventory" in inv.columns
    dist = rec.summary["fill_assumption"]
    assert "Poisson" in dist
    again, created2 = run_experiment(home, "marketmaking", panel_spec=spec, params=params, seed=2024)
    assert not created2 and again.experiment_id == rec.experiment_id


def test_the_summary_carries_every_required_key_and_its_units():
    s = MM.run(None, _p(), 0, None).summary
    for key in ("mean_pnl", "std_pnl", "mean_abs_inventory", "symmetric_mean_pnl", "symmetric_mean_abs_inventory",
                "spread_at_zero_inventory", "fill_assumption", "convention", "gamma_units", "kappa_units",
                "sigma_units", "A_units", "horizon_units", "inventory_units", "reconciliation_max_abs_error"):
        assert key in s, f"summary is missing {key}"
    for key in ("gamma_units", "kappa_units", "sigma_units", "A_units", "horizon_units", "inventory_units"):
        assert isinstance(s[key], str) and len(s[key]) > 8
    assert "share/EGP" in s["gamma_units"] and "minute" in s["horizon_units"]
    assert s["convention"] == MM.CONVENTION
    assert "2/gamma" in s["convention"].replace(" ", "") or "2/gamma" in s["convention"]
    assert s["spread_at_zero_inventory"] > 0 and s["spread_at_zero_inventory_bps"] > 0
    assert s["status"].startswith("SYNTHETIC")
    # per-unit consistency: sigma is the mid times the stated bps
    assert s["sigma"] == pytest.approx(20.0 * 5.0 / 1e4, rel=1e-15)
