"""Options and Greeks engine (``quant.options``, QuantLib): prices against the Black-Scholes closed form, put-call parity,
Greeks against finite differences, implied-volatility round trips, American bounds and convergence, limits, portfolio
sums, the workbench record (HYPOTHETICAL_INPUTS, repeat = no-op, refusals recorded) and the global evaluation date."""
from __future__ import annotations

from datetime import date, timedelta
from math import exp, log, sqrt

import pytest
import QuantLib as ql
from scipy.stats import norm

from egxlab.quant import options as O
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import run_experiment, validate_params

VAL = date(2026, 10, 15)


def _m(**kw) -> O.Market:
    base = dict(spot=100.0, vol=0.2, rate=0.05, dividend_yield=0.02, valuation=VAL,
                expiry=VAL + timedelta(days=180), day_count="act365")
    base.update(kw)
    return O.Market(**base)


def _bs(kind, S, K, v, r, q, T):
    d1 = (log(S / K) + (r - q + 0.5 * v * v) * T) / (v * sqrt(T))
    d2 = d1 - v * sqrt(T)
    if kind == "call":
        return S * exp(-q * T) * norm.cdf(d1) - K * exp(-r * T) * norm.cdf(d2)
    return K * exp(-r * T) * norm.cdf(-d2) - S * exp(-q * T) * norm.cdf(-d1)


def _p(**kw):
    return validate_params(O.SPEC, kw)


T180 = 180 / 365


# ------------------------------------------------------------------------------------------------- European pricing
@pytest.mark.parametrize("kind", ["call", "put"])
@pytest.mark.parametrize("K", [80.0, 100.0, 125.0])
def test_european_price_matches_the_black_scholes_closed_form(kind, K):
    got = O.price(_m(), kind, K)
    assert got == pytest.approx(_bs(kind, 100.0, K, 0.2, 0.05, 0.02, T180), abs=1e-8)


def test_put_call_parity():
    m = _m()
    c, p = O.price(m, "call", 95.0), O.price(m, "put", 95.0)
    assert c - p == pytest.approx(100 * exp(-0.02 * T180) - 95 * exp(-0.05 * T180), abs=1e-9)


def test_day_count_changes_the_year_fraction_as_stated():
    m360 = _m(day_count="act360")
    assert O.price(m360, "call", 100.0) == pytest.approx(_bs("call", 100.0, 100.0, 0.2, 0.05, 0.02, 180 / 360), abs=1e-8)
    m30 = _m(day_count="30_360")
    t30 = ql.Thirty360(ql.Thirty360.USA).yearFraction(ql.Date(15, 10, 2026), ql.Date(13, 4, 2027))
    assert O.price(m30, "put", 100.0) == pytest.approx(_bs("put", 100.0, 100.0, 0.2, 0.05, 0.02, t30), abs=1e-8)


# ------------------------------------------------------------------------------------------------------- Greeks
def test_analytic_greeks_match_central_finite_differences_of_the_analytic_price():
    for kind in ("call", "put"):
        m = _m()
        g = O.greeks(m, kind, 100.0)
        h = 0.01
        up, dn = O.price(_m(spot=100 + h), kind, 100.0), O.price(_m(spot=100 - h), kind, 100.0)
        assert g["delta"] == pytest.approx((up - dn) / (2 * h), rel=1e-6)
        assert g["gamma"] == pytest.approx((up - 2 * g["price"] + dn) / h ** 2, rel=1e-3)
        hv = 1e-4                                                      # vega per 1 vol point (0.01)
        vega = (O.price(_m(vol=0.2 + hv), kind, 100.0) - O.price(_m(vol=0.2 - hv), kind, 100.0)) / (2 * hv) * 0.01
        assert g["vega"] == pytest.approx(vega, rel=1e-6)
        hr = 1e-5                                                      # rho per 1% rate (0.01)
        rho = (O.price(_m(rate=0.05 + hr), kind, 100.0) - O.price(_m(rate=0.05 - hr), kind, 100.0)) / (2 * hr) * 0.01
        assert g["rho"] == pytest.approx(rho, rel=1e-6)
        # theta per calendar day: value one day later minus value one day earlier, same expiry, divided by two
        later = O.price(_m(valuation=VAL + timedelta(days=1)), kind, 100.0)
        earlier = O.price(_m(valuation=VAL - timedelta(days=1)), kind, 100.0)
        assert g["theta"] == pytest.approx((later - earlier) / 2, rel=2e-3)
        if kind == "call":
            assert g["theta"] < 0                                      # a long ATM call decays


def test_greek_signs_and_ranges():
    gc, gp = O.greeks(_m(), "call", 100.0), O.greeks(_m(), "put", 100.0)
    assert 0 < gc["delta"] < 1 and -1 < gp["delta"] < 0
    assert gc["gamma"] == pytest.approx(gp["gamma"], rel=1e-9) and gc["gamma"] > 0
    assert gc["vega"] == pytest.approx(gp["vega"], rel=1e-9) and gc["vega"] > 0
    assert gc["rho"] > 0 > gp["rho"]


def test_american_finite_difference_greeks_match_analytic_where_early_exercise_has_no_value():
    """With q = 0 an American call equals the European call, so the bump-based Greeks must match the analytic ones."""
    m = _m(dividend_yield=0.0)
    a = O.greeks(m, "call", 100.0)
    f = O.greeks(m, "call", 100.0, exercise="american", method="binomial_crr", steps=1000)
    assert f["price"] == pytest.approx(a["price"], abs=5e-3)
    assert f["delta"] == pytest.approx(a["delta"], abs=2e-3)
    assert f["gamma"] == pytest.approx(a["gamma"], abs=2e-3)
    assert f["vega"] == pytest.approx(a["vega"], rel=2e-2)
    assert f["theta"] == pytest.approx(a["theta"], rel=3e-2)
    assert f["rho"] == pytest.approx(a["rho"], rel=2e-2)


def test_deep_in_the_money_call_delta_tends_to_the_dividend_discount():
    m = _m(spot=1000.0)
    assert O.greeks(m, "call", 10.0)["delta"] == pytest.approx(exp(-0.02 * T180), abs=1e-9)


def test_tiny_volatility_gives_the_intrinsic_of_the_forward_discounted_payoff():
    m = _m(vol=1e-4)
    for K in (90.0, 110.0):
        fwd_call = max(100 * exp(-0.02 * T180) - K * exp(-0.05 * T180), 0.0)
        fwd_put = max(K * exp(-0.05 * T180) - 100 * exp(-0.02 * T180), 0.0)
        assert O.price(m, "call", K) == pytest.approx(fwd_call, abs=1e-3)
        assert O.price(m, "put", K) == pytest.approx(fwd_put, abs=1e-3)


# ------------------------------------------------------------------------------------------------- implied volatility
@pytest.mark.parametrize("kind,K,vol", [("call", 100.0, 0.2), ("put", 90.0, 0.35), ("call", 120.0, 0.1), ("put", 110.0, 0.6)])
def test_implied_volatility_round_trips_for_european_options(kind, K, vol):
    price = O.price(_m(vol=vol), kind, K)
    assert O.implied_vol(_m(vol=0.5), kind, K, price) == pytest.approx(vol, abs=1e-6)


def test_implied_volatility_round_trips_for_american_options_with_the_chosen_method():
    price = O.price(_m(vol=0.3), "put", 105.0, exercise="american", method="fd", steps=300)
    iv = O.implied_vol(_m(vol=0.1), "put", 105.0, price, exercise="american", method="fd", steps=300)
    assert iv == pytest.approx(0.3, abs=1e-5)


def test_prices_outside_the_no_arbitrage_bounds_are_refused_with_the_reason():
    m = _m()
    lo, hi = O.no_arbitrage_bounds(m, "call", 100.0)
    assert lo == pytest.approx(100 * exp(-0.02 * T180) - 100 * exp(-0.05 * T180)) and hi == pytest.approx(100 * exp(-0.02 * T180))
    with pytest.raises(ValueError, match="no-arbitrage"):
        O.implied_vol(m, "call", 100.0, hi + 0.5)
    with pytest.raises(ValueError, match="no-arbitrage"):
        O.implied_vol(m, "call", 100.0, lo - 0.1)
    plo, phi = O.no_arbitrage_bounds(m, "put", 100.0)
    assert phi == pytest.approx(100 * exp(-0.05 * T180)) and plo == pytest.approx(0.0, abs=1e-12)
    with pytest.raises(ValueError, match="no-arbitrage"):
        O.implied_vol(m, "put", 100.0, phi + 1.0)
    alo, ahi = O.no_arbitrage_bounds(m, "put", 120.0, exercise="american")
    assert alo == pytest.approx(20.0) and ahi == pytest.approx(120.0)        # American put floor is the intrinsic value
    with pytest.raises(ValueError, match="no-arbitrage"):
        O.implied_vol(m, "put", 120.0, 19.0, exercise="american")


# ------------------------------------------------------------------------------------------------------- American
def test_american_put_is_at_least_the_european_put_and_at_least_intrinsic():
    m = _m()
    for K in (90.0, 100.0, 115.0):
        eu = O.price(m, "put", K)
        for method in ("binomial_crr", "fd"):
            am = O.price(m, "put", K, exercise="american", method=method, steps=500)
            assert am >= eu - 1e-3 and am >= max(K - 100.0, 0.0) - 1e-9
    assert O.price(_m(spot=60.0, rate=0.08), "put", 100.0, exercise="american", steps=500) == pytest.approx(40.0, abs=1e-6)


def test_american_call_without_dividends_equals_the_european_call_and_the_binomial_error_shrinks():
    m = _m(dividend_yield=0.0)
    exact = O.price(m, "call", 100.0)
    err = {n: abs(O.price(m, "call", 100.0, exercise="american", method="binomial_crr", steps=n) - exact)
           for n in (100, 1000)}
    assert err[1000] < err[100] and err[1000] < 5e-3
    fd = {n: abs(O.price(m, "call", 100.0, exercise="american", method="fd", steps=n) - exact) for n in (100, 1000)}
    assert fd[1000] < fd[100] and fd[1000] < 5e-3


def test_american_call_with_a_dividend_yield_can_exceed_the_european_call():
    m = _m(dividend_yield=0.10, spot=130.0, rate=0.02)
    assert O.price(m, "call", 100.0, exercise="american", steps=1000) > O.price(m, "call", 100.0) + 1e-3


# ------------------------------------------------------------------------------------------------- engine run (direct)
def _run(**kw):
    kw.setdefault("dividend_yield", 0.02)                              # the _m() market (the engine default is 0)
    return O.run(None, _p(**kw), None, None)


def test_run_reports_prices_greeks_with_explicit_units_and_limitations():
    res = _run(option_type="call", strike=100.0, vol=0.2, rate=0.05, dividend_yield=0.02, maturity_days=180)
    s = res.summary
    g = O.greeks(_m(), "call", 100.0)
    for k in ("price", "delta", "gamma", "vega", "theta", "rho"):
        assert s[k] == pytest.approx(g[k], rel=1e-9)
    assert s["intrinsic"] == 0.0 and s["time_value"] == pytest.approx(s["price"])
    assert s["implied_vol"] is None and s["greeks_method"].startswith("analytic")
    units = res.artifacts["units"]
    assert "0.01" in units["vega"] and "calendar day" in units["theta"] and "1%" in units["rho"]
    for name in ("payoff_grid", "sensitivity_grid", "greeks_by_leg", "units"):
        assert name in res.artifacts
    text = " ".join(res.limitations + list(O.SPEC.limitations)).lower()
    for phrase in ("hypothetical", "not quotes", "no listed egx options", "no calibration", "nullcalendar"):
        assert phrase in text
    assert O.SPEC.panel_kinds == ("none",) and O.SPEC.uses_costs is False
    assert O.SPEC.capability["restricted_historical_tested"].startswith("NOT APPLICABLE")
    assert O.SPEC.capability["investment_validated"] == "NO" and O.SPEC.capability["production_data_eligible"] == "NO"


def test_intrinsic_and_time_value_for_an_in_the_money_put():
    s = _run(option_type="put", strike=120.0, maturity_days=90).summary
    assert s["intrinsic"] == pytest.approx(20.0)
    assert s["time_value"] == pytest.approx(s["price"] - 20.0)


def test_expiry_date_overrides_maturity_days_and_must_follow_the_valuation_date():
    a = _run(expiry_date=(VAL + timedelta(days=180)).isoformat(), maturity_days=5).summary
    assert a["price"] == pytest.approx(_run(maturity_days=180).summary["price"], rel=1e-12)
    assert a["maturity_days"] == 180
    with pytest.raises(ValueError, match="expiry_date"):
        _run(expiry_date="2026-10-15")
    with pytest.raises(ValueError, match="expiry_date"):
        _run(expiry_date="not-a-date")
    with pytest.raises(ValueError, match="valuation_date"):
        _run(valuation_date="15/10/2026")


def test_implied_vol_in_the_summary_round_trips_the_market_price():
    price = O.price(_m(vol=0.27), "call", 105.0)
    s = _run(option_type="call", strike=105.0, vol=0.2, market_price=price).summary
    assert s["implied_vol"] == pytest.approx(0.27, abs=1e-6)


def test_portfolio_greeks_are_the_quantity_weighted_sums_of_the_leg_greeks():
    res = _run(option_type="call", strike=100.0, quantity=2, multiplier=10.0,
               extra_legs=["put:95:-3", "call:110:1", "put:100:4"])
    tab = res.artifacts["greeks_by_leg"]
    legs = tab[tab["leg"] != "portfolio"]
    port = tab[tab["leg"] == "portfolio"].iloc[0]
    assert len(legs) == 4
    for k in ("value", "delta", "gamma", "vega", "theta", "rho"):
        assert port[f"position_{k}"] == pytest.approx(legs[f"position_{k}"].sum(), rel=1e-12)
    expected = {"call:100": 2, "put:95": -3, "call:110": 1, "put:100": 4}
    total_delta = 0.0
    for kind, K, q in (("call", 100.0, 2), ("put", 95.0, -3), ("call", 110.0, 1), ("put", 100.0, 4)):
        g = O.greeks(_m(), kind, K)
        total_delta += q * 10.0 * g["delta"]
        row = legs[(legs["type"] == kind) & (legs["strike"] == K)].iloc[0]
        assert row["quantity"] == q and expected[f"{kind}:{int(K)}"] == q
        assert row["position_delta"] == pytest.approx(q * 10.0 * g["delta"], rel=1e-9)
    assert res.summary["portfolio_delta"] == pytest.approx(total_delta, rel=1e-9)
    assert res.summary["portfolio_value"] == pytest.approx(port["position_value"], rel=1e-12)


def test_bad_extra_legs_and_quantities_are_refused():
    for bad in (["swap:100:1"], ["call:100"], ["call:-5:1"], ["call:100:0"], ["call:abc:1"], ["call:100:1.5"]):
        with pytest.raises(ValueError, match="extra_legs"):
            _run(extra_legs=bad)
    with pytest.raises(ValueError, match="quantity"):
        _run(quantity=0)
    with pytest.raises(ValueError, match="extra_legs"):
        _run(extra_legs=[f"call:{100 + i}:1" for i in range(10)])


def test_payoff_and_sensitivity_grids():
    res = _run(option_type="call", strike=100.0, quantity=2, extra_legs=["put:100:-1"], grid_points=21)
    g = res.artifacts["payoff_grid"]
    assert len(g) == 21 and g.index.name == "spot" and g.index[0] == pytest.approx(50.0) and g.index[-1] == pytest.approx(150.0)
    row = g.iloc[16]
    assert g.index[16] == pytest.approx(130.0)
    assert row["leg1_payoff_at_expiry"] == pytest.approx(2 * 30.0)
    assert row["leg2_payoff_at_expiry"] == pytest.approx(0.0)
    assert row["portfolio_payoff_at_expiry"] == pytest.approx(60.0)
    assert row["leg1_value_today"] == pytest.approx(2 * _bs("call", 130.0, 100.0, 0.2, 0.05, 0.02, T180), abs=1e-8)
    assert row["portfolio_value_today"] == pytest.approx(row["leg1_value_today"] + row["leg2_value_today"])
    s = res.artifacts["sensitivity_grid"]
    assert len(s) == 21 and {"spot", "portfolio_delta", "portfolio_gamma", "vol", "portfolio_value_vs_vol"} <= set(s.columns)
    mid = s.iloc[10]
    assert mid["spot"] == pytest.approx(100.0)
    port = res.summary["portfolio_delta"]
    assert mid["portfolio_delta"] == pytest.approx(port, rel=1e-9)
    assert (s["portfolio_value_vs_vol"].diff().dropna() > 0).all()            # 2 long calls - 1 put at one strike: net vega > 0


def test_american_run_labels_finite_difference_greeks_and_states_the_bumps():
    res = _run(option_type="put", exercise="american", strike=105.0, steps=200, grid_points=11)
    s = res.summary
    assert s["greeks_method"].startswith("finite difference")
    bumps = res.artifacts["units"]["finite_difference_bumps"]
    assert {"spot", "vol", "rate", "time"} <= set(bumps)
    assert s["price"] >= 5.0 and -1.0 < s["delta"] < 0 and s["gamma"] > 0 and s["vega"] > 0


def test_work_bound_is_enforced_for_expensive_american_runs():
    with pytest.raises(ValueError, match="bound"):
        _run(exercise="american", american_method="fd", steps=5000, grid_points=201)


# ----------------------------------------------------------------------------------------------------- workbench
def test_workbench_run_is_hypothetical_inputs_and_a_repeat_returns_the_stored_record(tmp_path):
    q = QuantHome(tmp_path / "q")
    params = {"option_type": "put", "strike": 100.0, "maturity_days": 120, "extra_legs": ["call:105:1"], "grid_points": 11}
    a, new_a = run_experiment(q, "options", panel_spec={"kind": "none"}, params=params)
    b, new_b = run_experiment(q, "options", panel_spec={"kind": "none"}, params=params)
    assert a.status == "SUCCEEDED" and new_a and not new_b and a.experiment_id == b.experiment_id
    assert a.origin == "HYPOTHETICAL_INPUTS" and "HYPOTHETICAL" in a.label and a.panel is None
    assert {"payoff_grid", "sensitivity_grid", "greeks_by_leg", "units"} <= set(a.artifacts)
    assert a.engine == "options" and a.engine_version.startswith("options-workbench/1+")
    assert q.table(a.experiment_id, "payoff_grid").shape[0] == 11
    c, new_c = run_experiment(q, "options", panel_spec={"kind": "none"}, params={**params, "vol": 0.25})
    assert new_c and c.experiment_id != a.experiment_id
    with pytest.raises(ValueError, match="accepts panels"):
        run_experiment(q, "options", panel_spec={"kind": "synthetic", "seed": 1}, params=params)


def test_an_out_of_bounds_market_price_is_a_recorded_failure_with_the_reason(tmp_path):
    q = QuantHome(tmp_path / "q")
    rec, new = run_experiment(q, "options", panel_spec={"kind": "none"},
                              params={"option_type": "call", "strike": 100.0, "market_price": 500.0})
    assert new and rec.status == "FAILED" and "no-arbitrage" in rec.error and "market_price" in rec.error
    assert rec.origin == "HYPOTHETICAL_INPUTS"
    again, new2 = run_experiment(q, "options", panel_spec={"kind": "none"},
                                 params={"option_type": "call", "strike": 100.0, "market_price": 500.0})
    # a failure is never returned as a stored result: the repeat retries and records its own attempt (review F8)
    assert new2 and again.status == "FAILED" and again.experiment_id.endswith(".failed2")


def test_the_global_quantlib_evaluation_date_is_unchanged_by_runs_and_failures(tmp_path):
    keep = ql.Settings.instance().evaluationDate
    sentinel = ql.Date(2, 3, 2031)
    ql.Settings.instance().evaluationDate = sentinel
    try:
        _run(exercise="american", steps=100, grid_points=11, extra_legs=["call:90:1"])
        assert ql.Settings.instance().evaluationDate == sentinel
        with pytest.raises(ValueError):
            _run(market_price=900.0)
        assert ql.Settings.instance().evaluationDate == sentinel
        q = QuantHome(tmp_path / "q")
        run_experiment(q, "options", panel_spec={"kind": "none"}, params={"valuation_date": "2027-01-04", "grid_points": 11})
        assert ql.Settings.instance().evaluationDate == sentinel
        O.price(_m(valuation=date(2028, 5, 5), expiry=date(2028, 9, 5)), "call", 100.0)
        assert ql.Settings.instance().evaluationDate == sentinel
    finally:
        ql.Settings.instance().evaluationDate = keep


def test_runs_do_not_depend_on_the_global_evaluation_date():
    keep = ql.Settings.instance().evaluationDate
    try:
        ql.Settings.instance().evaluationDate = ql.Date(1, 1, 2020)
        a = _run(strike=100.0).summary
        ql.Settings.instance().evaluationDate = ql.Date(1, 6, 2035)
        b = _run(strike=100.0).summary
    finally:
        ql.Settings.instance().evaluationDate = keep
    assert a == b
