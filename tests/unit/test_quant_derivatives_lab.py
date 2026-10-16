"""Derivatives lab (``quant.derivatives_lab``, QuantLib): raw SVI smile and its static-arbitrage checks, barrier options,
discrete Asian options, cash-or-nothing digitals, a vanilla interest-rate swap, a flat-hazard credit curve with a CDS, and a
Monte Carlo FX forward exposure profile. References are closed forms or identities; the workbench record is HYPOTHETICAL
and the global QuantLib evaluation date is restored."""
from __future__ import annotations

from datetime import date, timedelta
from math import exp, log, sqrt

import numpy as np
import pytest
import QuantLib as ql
from scipy.stats import norm

from egxlab.quant import derivatives_lab as D
from egxlab.quant import fixed_income as FI
from egxlab.quant import options as O
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import ENGINE_MODULES, run_experiment, validate_params

VAL = date(2026, 10, 15)
GOOD = D.Svi(a=0.04, b=0.4, rho=-0.4, m=0.0, sigma=0.1)
GATHERAL = D.Svi(a=-0.0410, b=0.1331, rho=0.3060, m=0.3586, sigma=0.4153)     # a published butterfly-arbitrage example


def _m(**kw) -> O.Market:
    base = dict(spot=100.0, vol=0.2, rate=0.05, dividend_yield=0.02, valuation=VAL, expiry=VAL + timedelta(days=180),
                day_count="act365")
    base.update(kw)
    return O.Market(**base)


def _p(**kw):
    return validate_params(D.SPEC, kw)


def _run(seed=1, **kw):
    return D.run(None, _p(**kw), seed, None)


T180 = 180 / 365


def test_the_engine_is_registered_and_declares_its_policy():
    assert "derivatives_lab" in ENGINE_MODULES
    assert D.SPEC.name == "derivatives_lab" and D.SPEC.version == "derivatives-lab/1"
    assert D.SPEC.panel_kinds == ("none",) and D.SPEC.uses_costs is False
    cap = D.SPEC.capability
    assert cap["backend_complete"] == "YES" and cap["gui_complete"] == "YES (quant workbench)"
    assert cap["restricted_historical_tested"].startswith("NOT APPLICABLE") and cap["investment_validated"] == "NO"
    assert cap["production_data_eligible"] == "NO" and cap["synthetic_verified"] == "YES"
    text = " ".join(D.SPEC.limitations).lower()
    for phrase in ("theoretical", "no calibration", "listed instruments", "executable prices", "xva", "nullcalendar"):
        assert phrase in text
    assert [p.name for p in D.SPEC.params if p.name == "instrument"][0] == "instrument"


# --------------------------------------------------------------------------------------------------------- SVI smile
def test_svi_total_variance_by_hand_and_the_atm_and_symmetry_properties():
    s = D.Svi(a=0.03, b=0.2, rho=0.0, m=0.1, sigma=0.15)
    for k in (-0.4, 0.1, 0.7):
        assert s.total_variance(k) == pytest.approx(0.03 + 0.2 * (0.0 + sqrt((k - 0.1) ** 2 + 0.15 ** 2)), abs=1e-14)
    assert s.total_variance(0.1) == pytest.approx(0.03 + 0.2 * 0.15)                     # minimum at k = m when rho = 0
    assert s.total_variance(0.1 + 0.3) == pytest.approx(s.total_variance(0.1 - 0.3))     # symmetric about m when rho = 0
    t = D.svi_smile(GOOD, forward=100.0, expiry_years=0.5, k_range=0.5, n=21)
    mid = t.iloc[10]
    assert t.index[10] == pytest.approx(0.0, abs=1e-15)
    assert mid["strike"] == pytest.approx(100.0) and mid["total_variance"] == pytest.approx(0.04 + 0.4 * 0.1)
    assert mid["implied_vol"] == pytest.approx(sqrt(0.08 / 0.5))
    assert (t["implied_vol"] == np.sqrt(t["total_variance"] / 0.5)).all()
    assert t.index.name == "log_moneyness" and len(t) == 21
    assert t["strike"].iloc[0] == pytest.approx(100 * exp(-0.5)) and t["strike"].iloc[-1] == pytest.approx(100 * exp(0.5))


def test_the_butterfly_density_matches_the_second_derivative_of_the_call_price():
    """Gatheral's g(k) is the risk-neutral density up to a positive factor: d2C/dK2 = g / (K sqrt(2 pi w)) exp(-d2^2/2) for the unit-forward-discount call."""
    F, T = 100.0, 1.0

    def call(K, s):
        w = s.total_variance(log(K / F))
        d1 = (log(F / K) + 0.5 * w) / sqrt(w)
        return F * norm.cdf(d1) - K * norm.cdf(d1 - sqrt(w))

    for s, k in ((GOOD, -0.2), (GOOD, 0.3), (GATHERAL, 0.0), (GATHERAL, 0.8), (GATHERAL, 0.95)):
        K, h = F * exp(k), 1e-2
        num = (call(K + h, s) - 2 * call(K, s) + call(K - h, s)) / h ** 2
        w = s.total_variance(k)
        d2 = -k / sqrt(w) - 0.5 * sqrt(w)
        assert s.g(k) / (K * sqrt(2 * np.pi * w)) * exp(-0.5 * d2 * d2) == pytest.approx(num, rel=2e-3, abs=1e-7)
    assert GATHERAL.g(0.8) < 0 < GATHERAL.g(0.0)


def test_check_passes_a_well_behaved_smile_and_reports_where_the_butterfly_fails():
    ok = D.svi_check(GOOD, expiry_years=1.0, k_range=1.0, n=401)
    assert ok["butterfly_ok"] and ok["min_g"] > 0 and ok["n_negative_g"] == 0 and ok["negative_g_k_min"] is None
    assert ok["lee_4_over_T_ok"] and ok["lee_slope_ok"] and ok["variance_positive"] and ok["arbitrage_free_checks_pass"]
    bad = D.svi_check(GATHERAL, expiry_years=1.0, k_range=1.0, n=401)
    assert not bad["butterfly_ok"] and bad["min_g"] < 0 and bad["n_negative_g"] > 0
    assert bad["negative_g_k_min"] == pytest.approx(0.645, abs=0.01) and bad["negative_g_k_max"] == pytest.approx(1.0)
    assert not bad["arbitrage_free_checks_pass"]


def test_the_wing_slope_bounds_are_reported_separately():
    steep = D.Svi(a=0.01, b=3.0, rho=0.5, m=0.0, sigma=0.2)                       # b(1+|rho|) = 4.5
    r = D.svi_check(steep, expiry_years=1.0, k_range=0.5, n=51)
    assert r["lee_b_1_plus_abs_rho"] == pytest.approx(4.5) and not r["lee_4_over_T_ok"] and not r["lee_slope_ok"]
    assert not r["arbitrage_free_checks_pass"]
    mild = D.Svi(a=0.01, b=0.5, rho=0.5, m=0.0, sigma=0.2)                        # 0.75 < 2 and < 4/T for T = 4? 4/T = 1
    assert D.svi_check(mild, 4.0, 0.5, 51)["lee_4_over_T_ok"]
    assert not D.svi_check(D.Svi(a=0.01, b=0.5, rho=0.5, m=0.0, sigma=0.2), 8.0, 0.5, 51)["lee_4_over_T_ok"]   # 0.75 > 0.5
    neg = D.Svi(a=-0.5, b=0.1, rho=0.0, m=0.0, sigma=0.1)
    assert not D.svi_check(neg, 1.0, 0.5, 51)["variance_positive"]


def test_svi_run_summary_table_and_refusals():
    res = _run(instrument="svi_smile", svi_a=-0.0410, svi_b=0.1331, svi_rho=0.3060, svi_m=0.3586, svi_sigma=0.4153,
               forward=100.0, expiry_years=1.0, k_range=1.0, grid_points=201)
    s = res.summary
    assert s["butterfly_ok"] is False and s["min_g"] < 0 and s["n_negative_g"] > 0 and "no fitting" in s["fit_note"]
    tab = res.artifacts["smile"]
    assert {"strike", "total_variance", "implied_vol", "butterfly_g", "g_negative"} <= set(tab.columns)
    assert int(tab["g_negative"].sum()) == s["n_negative_g"]
    assert s["negative_g_strike_min"] == pytest.approx(tab.loc[tab["g_negative"], "strike"].min())
    with pytest.raises(ValueError):
        validate_params(D.SPEC, {"instrument": "svi_smile", "svi_rho": 1.0})
    assert "units" in res.artifacts


# ------------------------------------------------------------------------------------------------------------ barrier
@pytest.mark.parametrize("kind", ["call", "put"])
@pytest.mark.parametrize("direction,barrier", [("up", 120.0), ("down", 85.0)])
def test_knock_in_plus_knock_out_is_the_vanilla_without_rebate(kind, direction, barrier):
    m = _m()
    vanilla = O.price(m, kind, 100.0)
    kin = D.barrier_price(m, kind, f"{direction}_in", 100.0, barrier)
    kout = D.barrier_price(m, kind, f"{direction}_out", 100.0, barrier)
    assert kin + kout == pytest.approx(vanilla, abs=1e-8)
    assert 0 <= kin <= vanilla + 1e-12 and 0 <= kout <= vanilla + 1e-12


def test_knock_out_price_vanishes_as_the_barrier_approaches_the_spot_and_far_barriers_give_the_vanilla():
    m = _m()
    for bt, b in (("up_out", 100.0 * (1 + 1e-6)), ("down_out", 100.0 * (1 - 1e-6))):
        assert D.barrier_price(m, "call", bt, 100.0, b) < 1e-3
    prices = [D.barrier_price(m, "call", "up_out", 100.0, b) for b in (101.0, 105.0, 120.0, 200.0, 1000.0)]
    assert all(x <= y + 1e-12 for x, y in zip(prices, prices[1:]))                   # a higher barrier is less restrictive
    assert prices[-1] == pytest.approx(O.price(m, "call", 100.0), abs=1e-8)
    assert D.barrier_price(m, "put", "down_out", 100.0, 1e-3) == pytest.approx(O.price(m, "put", 100.0), abs=1e-8)
    assert D.barrier_price(m, "call", "up_in", 100.0, 1e6) == pytest.approx(0.0, abs=1e-8)


def test_a_rebate_adds_value_to_a_knock_out_and_a_breached_barrier_is_refused():
    m = _m()
    assert D.barrier_price(m, "call", "up_out", 100.0, 120.0, rebate=5.0) > D.barrier_price(m, "call", "up_out", 100.0, 120.0)
    for bt, b in (("up_out", 100.0), ("up_in", 90.0), ("down_out", 100.0), ("down_in", 110.0)):
        with pytest.raises(ValueError, match="barrier"):
            D.barrier_price(m, "call", bt, 100.0, b)
    with pytest.raises(ValueError, match="barrier_type"):
        D.barrier_price(m, "call", "sideways", 100.0, 120.0)


def test_barrier_run_reports_parity_diagnostics_and_a_barrier_sweep():
    res = _run(instrument="barrier", barrier_type="up_out", barrier=120.0, strike=100.0, dividend_yield=0.02)
    s = res.summary
    assert s["price"] == pytest.approx(D.barrier_price(_m(), "call", "up_out", 100.0, 120.0), rel=1e-12)
    assert s["vanilla_price"] == pytest.approx(O.price(_m(), "call", 100.0), rel=1e-12)
    assert s["knock_in_plus_knock_out_minus_vanilla"] == pytest.approx(0.0, abs=1e-8)
    assert "continuous" in s["monitoring"] and s["pricing_engine"] == "AnalyticBarrierEngine"
    sweep = res.artifacts["barrier_sweep"]
    assert {"barrier", "knock_in", "knock_out", "vanilla"} <= set(sweep.columns)
    assert (sweep["knock_in"] + sweep["knock_out"] - sweep["vanilla"]).abs().max() < 1e-8
    with pytest.raises(ValueError, match="barrier"):
        _run(instrument="barrier", barrier_type="down_out", barrier=120.0)


# ------------------------------------------------------------------------------------------------------------- Asian
def _geo_by_hand(kind, S, K, v, r, q, days_to_fix):
    t = np.array(days_to_fix) / 365.0
    M = len(t)
    mu = log(S) + (r - q - 0.5 * v * v) * t.mean()
    var = v * v / M ** 2 * sum(min(a, b) for a in t for b in t)
    sg = sqrt(var)
    d1 = (mu + var - log(K)) / sg
    d2 = d1 - sg
    df = exp(-r * t[-1])
    call = df * (exp(mu + var / 2) * norm.cdf(d1) - K * norm.cdf(d2))
    return call if kind == "call" else call - df * (exp(mu + var / 2) - K)


def test_the_geometric_asian_matches_its_closed_form_and_a_single_fixing_is_the_vanilla():
    m = _m()
    r = D.asian_prices(m, "call", 100.0, n_fixings=6, samples=2000, seed=3)
    days = [round(i * 180 / 6) for i in range(1, 7)]
    assert r["geometric"] == pytest.approx(_geo_by_hand("call", 100.0, 100.0, 0.2, 0.05, 0.02, days), abs=1e-8)
    one = D.asian_prices(m, "call", 100.0, n_fixings=1, samples=2000, seed=3)
    assert one["geometric"] == pytest.approx(O.price(m, "call", 100.0), abs=1e-8)


@pytest.mark.parametrize("K", [90.0, 100.0, 110.0])
def test_geometric_call_is_below_arithmetic_and_both_below_the_vanilla(K):
    m = _m()
    r = D.asian_prices(m, "call", K, n_fixings=6, samples=20000, seed=11)
    assert r["geometric"] <= r["arithmetic_control_variate"] + 1e-9
    assert r["arithmetic_control_variate"] <= O.price(m, "call", K) + 3 * r["arithmetic_control_variate_se"]


def test_the_plain_monte_carlo_is_within_three_standard_errors_of_the_control_variate_estimate():
    r = D.asian_prices(_m(), "call", 100.0, n_fixings=6, samples=20000, seed=42)
    assert r["arithmetic_plain_se"] > r["arithmetic_control_variate_se"] > 0
    assert abs(r["arithmetic_plain"] - r["arithmetic_control_variate"]) < 3 * r["arithmetic_plain_se"]
    assert abs(r["z_plain_vs_control_variate"]) < 3
    assert r["z_plain_vs_control_variate"] == pytest.approx((r["arithmetic_plain"] - r["arithmetic_control_variate"])
                                                            / r["arithmetic_plain_se"])


def test_asian_is_seeded_and_the_sample_count_and_fixings_are_bounded():
    a = D.asian_prices(_m(), "call", 100.0, 6, 5000, 7)
    assert D.asian_prices(_m(), "call", 100.0, 6, 5000, 7) == a
    assert D.asian_prices(_m(), "call", 100.0, 6, 5000, 8)["arithmetic_plain"] != a["arithmetic_plain"]
    with pytest.raises(ValueError, match="n_fixings"):
        D.asian_prices(_m(), "call", 100.0, 500, 5000, 7)
    with pytest.raises(ValueError, match="samples"):
        D.asian_prices(_m(), "call", 100.0, 6, 5, 7)
    with pytest.raises(ValueError, match="seed"):
        _run(seed=None, instrument="asian")
    res = _run(seed=5, instrument="asian", n_fixings=6, samples=5000, dividend_yield=0.02)
    s = res.summary
    assert s["seed"] == 5 and s["arithmetic_plain_se"] > 0 and s["geometric_price"] > 0
    assert "standard error" in s["mc_note"] and "fixing_schedule" in res.artifacts
    assert len(res.artifacts["fixing_schedule"]) == 6


# ----------------------------------------------------------------------------------------------------------- digital
@pytest.mark.parametrize("K", [90.0, 100.0, 115.0])
def test_cash_or_nothing_matches_the_closed_form_and_call_plus_put_is_the_discounted_cash(K):
    m = _m()
    c, p = D.digital_metrics(m, "call", K, 10.0), D.digital_metrics(m, "put", K, 10.0)
    d2 = (log(100.0 / K) + (0.05 - 0.02 - 0.5 * 0.04) * T180) / (0.2 * sqrt(T180))
    assert c["price"] == pytest.approx(10.0 * exp(-0.05 * T180) * norm.cdf(d2), abs=1e-8)
    assert p["price"] == pytest.approx(10.0 * exp(-0.05 * T180) * norm.cdf(-d2), abs=1e-8)
    assert c["price"] + p["price"] == pytest.approx(10.0 * exp(-0.05 * T180), abs=1e-8)
    assert c["closed_form"] == pytest.approx(c["price"], abs=1e-8) and c["discount_factor"] == pytest.approx(exp(-0.05 * T180))


def test_digital_call_is_minus_cash_times_the_strike_derivative_of_the_vanilla_call():
    m, h = _m(), 1e-3
    num = -10.0 * (O.price(m, "call", 100.0 + h) - O.price(m, "call", 100.0 - h)) / (2 * h)
    assert D.digital_metrics(m, "call", 100.0, 10.0)["price"] == pytest.approx(num, abs=1e-5)


def test_digital_greeks_are_finite_differences_and_run_reports_the_profile():
    m = _m()
    g = D.digital_metrics(m, "call", 100.0, 10.0)
    up = D.digital_metrics(_m(spot=100.01), "call", 100.0, 10.0)["price"]
    dn = D.digital_metrics(_m(spot=99.99), "call", 100.0, 10.0)["price"]
    assert g["delta"] == pytest.approx((up - dn) / 0.02, rel=1e-4) and g["delta"] > 0
    assert D.digital_metrics(m, "put", 100.0, 10.0)["delta"] < 0
    res = _run(instrument="digital", cash=10.0, dividend_yield=0.02)
    assert res.summary["price"] == pytest.approx(g["price"], rel=1e-12)
    assert res.summary["call_plus_put_minus_discounted_cash"] == pytest.approx(0.0, abs=1e-8)
    prof = res.artifacts["digital_profile"]
    assert (prof["price"].diff().dropna() > 0).all() or (prof["price"].diff().dropna() < 0).all()
    assert "cash" in res.artifacts["units"]["price"]


# ----------------------------------------------------------------------------------------------------------- swap
SW = dict(notional=1_000_000.0, tenor_years=5, fixed_frequency=1, float_frequency=2, fixed_day_count="act365",
          float_day_count="act365")


def test_a_swap_at_its_fair_rate_has_zero_npv_and_payer_plus_receiver_is_zero():
    res, fixed, flt = D.swap_metrics(VAL, fixed_rate=0.05, payer=True, flat_rate=0.05, **SW)
    fair = res["fair_rate"]
    assert 0.05 < fair < 0.056                                                    # annual act/365 fixed vs continuous flat curve
    at_fair = D.swap_metrics(VAL, fixed_rate=fair, payer=True, flat_rate=0.05, **SW)[0]
    assert abs(at_fair["npv"]) < 1e-3
    pay = D.swap_metrics(VAL, fixed_rate=0.04, payer=True, flat_rate=0.05, **SW)[0]
    rec = D.swap_metrics(VAL, fixed_rate=0.04, payer=False, flat_rate=0.05, **SW)[0]
    assert pay["npv"] == pytest.approx(-rec["npv"], abs=1e-6) and pay["npv"] > 0       # paying 4% < fair on a 5% curve
    assert pay["dv01"] == pytest.approx(-rec["dv01"], abs=1e-6)


def test_swap_legs_are_consistent_with_the_curve_and_the_fair_rate_is_the_annuity_ratio_by_hand():
    res, fixed, flt = D.swap_metrics(VAL, fixed_rate=0.045, payer=True, flat_rate=0.05, **SW)
    assert list(fixed.columns) == ["payment_date", "accrual_start", "accrual_end", "amount", "discount_factor", "pv"]
    assert {"fixing_date", "forward_rate"} <= set(flt.columns) and len(fixed) == 5 and len(flt) == 10
    assert fixed["pv"].sum() == pytest.approx(res["fixed_leg_pv"], abs=1e-6)
    assert flt["pv"].sum() == pytest.approx(res["floating_leg_pv"], abs=1e-6)
    assert res["npv"] == pytest.approx(res["floating_leg_pv"] - res["fixed_leg_pv"], abs=1e-6)      # payer receives floating
    z = lambda days: exp(-0.05 * days / 365)                                                         # noqa: E731
    d0, dn = 1.0, z((date.fromisoformat(fixed["payment_date"].iloc[-1]) - VAL).days)
    assert flt["pv"].sum() == pytest.approx(1_000_000.0 * (d0 - dn), abs=1e-4)                       # single-curve float leg
    yf = fixed["amount"] / (1_000_000.0 * 0.045)
    annuity = float((yf * fixed["discount_factor"]).sum())
    assert res["fair_rate"] == pytest.approx((d0 - dn) / annuity, abs=1e-10)
    f0 = (1.0 / z((date.fromisoformat(flt["payment_date"].iloc[0]) - VAL).days) - 1.0) / (
        (date.fromisoformat(flt["payment_date"].iloc[0]) - VAL).days / 365)
    assert flt["forward_rate"].iloc[0] == pytest.approx(f0, abs=1e-10)
    assert res["annuity_pv01"] == pytest.approx(abs(res["fixed_leg_bps"]), rel=1e-12) and res["annuity_pv01"] > 0


def test_swap_dv01_sign_and_size_for_payer_and_receiver():
    pay = D.swap_metrics(VAL, fixed_rate=0.05, payer=True, flat_rate=0.05, **SW)[0]
    rec = D.swap_metrics(VAL, fixed_rate=0.05, payer=False, flat_rate=0.05, **SW)[0]
    assert pay["dv01"] > 0 > rec["dv01"]                                          # a payer gains when rates rise
    up = D.swap_metrics(VAL, fixed_rate=0.05, payer=True, flat_rate=0.0501, **SW)[0]["npv"]
    dn = D.swap_metrics(VAL, fixed_rate=0.05, payer=True, flat_rate=0.0499, **SW)[0]["npv"]
    assert pay["dv01"] == pytest.approx((up - dn) / 2, rel=1e-9)
    assert 100 < pay["dv01"] < 600                                                # about 1e6 x 4.4 years x 1bp


def test_the_stated_curve_uses_the_fixed_income_curve_conventions():
    tenors, rates = [1.0, 2.0, 5.0, 10.0], [0.05, 0.06, 0.07, 0.075]
    curve = D.make_curve(VAL, tenors=tenors, zero_rates=rates)
    tab = FI.curve_table(tenors, rates, VAL)
    for years in (1.0, 2.0, 3.0, 5.0):
        assert curve.discount(ql.Date(15, 10, 2026) + int(round(years * 365))) == pytest.approx(
            tab.loc[years, "discount_factor"], abs=1e-12)
    res, fixed, _ = D.swap_metrics(VAL, fixed_rate=0.06, payer=True, curve_tenors=tenors, curve_zero_rates=rates, **SW)
    assert res["curve"].startswith("stated zero curve") and res["fair_rate"] > 0.05
    with pytest.raises(ValueError, match="curve"):
        D.swap_metrics(VAL, fixed_rate=0.06, payer=True, **SW)                       # neither a flat rate nor a stated curve
    with pytest.raises(ValueError, match="curve"):
        D.swap_metrics(VAL, fixed_rate=0.06, payer=True, flat_rate=0.05, curve_tenors=tenors, curve_zero_rates=rates, **SW)


def test_swap_run_outputs_and_frequency_effects():
    res = _run(instrument="interest_rate_swap", curve_shape="flat", flat_rate=0.05, fixed_rate=0.05, notional=1e6,
               swap_tenor_years=5)
    s = res.summary
    assert {"npv", "fair_rate", "dv01", "annuity_pv01", "fixed_leg_pv", "floating_leg_pv"} <= set(s)
    assert "single curve" in s["curve_note"] and s["swap_type"] == "payer"
    assert "fixed_leg" in res.artifacts and "floating_leg" in res.artifacts and "units" in res.artifacts
    assert "per 1bp" in res.artifacts["units"]["dv01"]
    quarterly = _run(instrument="interest_rate_swap", curve_shape="flat", flat_rate=0.05, fixed_frequency=4).summary
    assert quarterly["fair_rate"] != s["fair_rate"] and len(_run(instrument="interest_rate_swap", fixed_frequency=4, curve_shape="flat",
                                                                 flat_rate=0.05).artifacts["fixed_leg"]) == 20
    with pytest.raises(ValueError, match="curve"):
        _run(instrument="interest_rate_swap", curve_shape="stated", curve_tenors=[1.0], curve_zero_rates=[])


# ----------------------------------------------------------------------------------------------------------- credit
@pytest.mark.parametrize("h", [0.005, 0.03, 0.10])
@pytest.mark.parametrize("R", [0.2, 0.4])
def test_cds_par_spread_follows_the_credit_triangle(h, R):
    res, _ = D.credit_metrics(VAL, hazard_rate=h, recovery=R, rate=0.05, horizon_years=5, cds_frequency=4, notional=1e6,
                              contract_spread=0.01)
    assert res["credit_triangle_spread"] == pytest.approx(h * (1 - R))
    assert res["cds_par_spread"] == pytest.approx(h * (1 - R), rel=0.02)
    assert res["cds_par_spread_over_triangle"] == pytest.approx(res["cds_par_spread"] / (h * (1 - R)))


def test_survival_is_exp_minus_hazard_times_t_and_the_risky_zero_coupon_bond_price_by_hand():
    h, R, r = 0.03, 0.4, 0.05
    res, tab = D.credit_metrics(VAL, hazard_rate=h, recovery=R, rate=r, horizon_years=5, cds_frequency=4, notional=1e6,
                                contract_spread=0.01)
    for t in (1, 2, 5):
        row = tab.loc[float(t)]
        s = exp(-h * t)
        assert row["survival_probability"] == pytest.approx(s, abs=1e-12)
        assert row["default_probability"] == pytest.approx(1 - s, abs=1e-12)
        assert row["risky_zero_coupon_price"] == pytest.approx(exp(-r * t) * (R + (1 - R) * s), abs=1e-12)
        assert row["risk_free_zero_coupon_price"] == pytest.approx(exp(-r * t), abs=1e-12)
        assert row["credit_spread_continuous"] == pytest.approx(-log(R + (1 - R) * s) / t, abs=1e-12)
    assert res["survival_probability_horizon"] == pytest.approx(exp(-h * 5)) and tab.index.name == "years"
    full = D.credit_metrics(VAL, hazard_rate=h, recovery=1.0 - 1e-12, rate=r, horizon_years=3, cds_frequency=4, notional=1e6,
                            contract_spread=0.01)[1]
    assert full["credit_spread_continuous"].abs().max() < 1e-9                       # full recovery: no credit spread
    zero = D.credit_metrics(VAL, hazard_rate=h, recovery=0.0, rate=r, horizon_years=3, cds_frequency=4, notional=1e6,
                            contract_spread=0.01)[1]
    assert zero.loc[3.0, "risky_zero_coupon_price"] == pytest.approx(exp(-r * 3) * exp(-h * 3), abs=1e-12)


def test_cds_npv_sign_follows_the_contract_spread_against_the_par_spread():
    base = dict(hazard_rate=0.03, recovery=0.4, rate=0.05, horizon_years=5, cds_frequency=4, notional=1e6)
    par = D.credit_metrics(VAL, contract_spread=0.01, **base)[0]["cds_par_spread"]
    above = D.credit_metrics(VAL, contract_spread=par + 0.01, **base)[0]
    below = D.credit_metrics(VAL, contract_spread=par / 2, **base)[0]
    at = D.credit_metrics(VAL, contract_spread=par, **base)[0]
    assert above["cds_npv_protection_buyer"] < 0 < below["cds_npv_protection_buyer"]
    assert abs(at["cds_npv_protection_buyer"]) < 1e-3 * 1e6 * 1e-2
    assert D.credit_metrics(VAL, contract_spread=0.01, **{**base, "hazard_rate": 0.06})[0]["cds_par_spread"] > par


def test_credit_run_and_refusals():
    res = _run(instrument="credit_default", hazard_rate=0.03, recovery_rate=0.4, rate=0.05, horizon_years=5)
    s = res.summary
    assert s["cds_par_spread"] == pytest.approx(0.03 * 0.6, rel=0.02) and "MidPointCdsEngine" in s["cds_engine"]
    assert "recovery of face at maturity" in s["zcb_recovery_convention"]
    assert "credit_curve" in res.artifacts and len(res.artifacts["credit_curve"]) == 5
    with pytest.raises(ValueError):
        validate_params(D.SPEC, {"instrument": "credit_default", "recovery_rate": 1.0})
    with pytest.raises(ValueError, match="hazard_rate"):
        D.credit_metrics(VAL, hazard_rate=0.0, recovery=0.4, rate=0.05, horizon_years=5, cds_frequency=4, notional=1e6,
                         contract_spread=0.01)


# ------------------------------------------------------------------------------------------------- FX forward exposure
FX = dict(spot=50.0, strike=51.0, base_rate=0.04, quote_rate=0.25, vol=0.15, maturity_days=365, long=True, notional=1e6,
          n_paths=20000, steps=12, quantile=0.95, seed=9)


def _mtm0(spot=50.0, strike=51.0, rb=0.04, rq=0.25, T=1.0, long=True):
    v = 1e6 * (spot * exp(-rb * T) - strike * exp(-rq * T))
    return v if long else -v


def test_exposure_at_time_zero_is_the_positive_part_of_todays_value():
    summary, tab = D.fx_exposure(**FX)
    m0 = _mtm0()
    assert summary["mtm_today"] == pytest.approx(m0, rel=1e-12)
    assert tab["ee"].iloc[0] == pytest.approx(max(m0, 0.0), rel=1e-12) and tab["pfe"].iloc[0] == pytest.approx(max(m0, 0.0), rel=1e-12)
    assert tab["t_years"].iloc[0] == 0.0 and tab["t_years"].iloc[-1] == pytest.approx(1.0) and len(tab) == 13
    _, shortT = D.fx_exposure(**{**FX, "long": False})
    assert shortT["ee"].iloc[0] == pytest.approx(max(-m0, 0.0), abs=1e-6)
    out = D.fx_exposure(**{**FX, "strike": 40.0})[1]                                # deep in the money long: EE(0) = MtM0 > 0
    assert out["ee"].iloc[0] == pytest.approx(_mtm0(strike=40.0), rel=1e-12) and out["ee"].iloc[0] > 0


def test_exposure_is_deterministic_for_a_seed_and_differs_between_seeds():
    a, ta = D.fx_exposure(**FX)
    b, tb = D.fx_exposure(**FX)
    assert a == b and ta.equals(tb)
    c, tc = D.fx_exposure(**{**FX, "seed": 10})
    assert not ta["ee"].equals(tc["ee"]) and ta["ee"].iloc[0] == tc["ee"].iloc[0]


def test_pfe_is_at_least_ee_and_the_profile_is_within_the_monte_carlo_error_of_the_closed_form():
    summary, tab = D.fx_exposure(**FX)
    assert (tab["pfe"] >= tab["ee"] - 1e-9).all() and (tab["ee"] >= 0).all()
    z = (tab["ee"] - tab["ee_analytic"]) / tab["ee_stderr"].where(tab["ee_stderr"] > 0)
    assert z.dropna().abs().max() < 4.5
    assert summary["expected_positive_exposure"] == pytest.approx(
        np.trapezoid(tab["ee"], tab["t_years"]) / 1.0, rel=1e-12)
    assert summary["max_ee"] == pytest.approx(tab["ee"].max()) and summary["max_pfe"] == pytest.approx(tab["pfe"].max())
    assert summary["pfe_quantile"] == 0.95
    # the long exposure equals the short position's negative exposure on the same paths: EE_long - ENE_long = mean MtM
    assert (tab["ee"] - tab["ene"]).iloc[-1] == pytest.approx(tab["mean_mtm"].iloc[-1], rel=1e-9)
    # drift under the risk-neutral measure: the mean MtM of a forward is its (deterministic) forward value
    assert tab["mean_mtm"].iloc[5] == pytest.approx(
        1e6 * (50.0 * exp((0.25 - 0.04) * 5 / 12) * exp(-0.04 * 7 / 12) - 51.0 * exp(-0.25 * 7 / 12)), rel=2e-2, abs=1.5e5)


def test_exposure_bounds_and_run_summary():
    with pytest.raises(ValueError, match="bound"):
        D.fx_exposure(**{**FX, "n_paths": 100_000, "steps": 260})
    with pytest.raises(ValueError, match="bound"):
        _run(instrument="fx_forward_exposure", n_paths=100_000, time_steps=260)
    with pytest.raises(ValueError, match="seed"):
        _run(seed=None, instrument="fx_forward_exposure")
    res = _run(seed=3, instrument="fx_forward_exposure", fx_spot=50.0, fx_strike=0.0, base_rate=0.04, quote_rate=0.25,
               vol=0.15, maturity_days=365, n_paths=2000, time_steps=12)
    s = res.summary
    assert s["fx_strike"] == pytest.approx(50.0 * exp((0.25 - 0.04) * 1.0), rel=1e-12)       # 0 = at-the-money forward
    assert s["mtm_today"] == pytest.approx(0.0, abs=1e-6) and s["quote_direction"] == "EGP per 1 USD"
    assert "risk-neutral" in s["measure_note"] and "no collateral" in s["measure_note"]
    assert {"t_years", "ee", "pfe", "ene", "ee_stderr", "ee_analytic", "mean_mtm"} <= set(res.artifacts["exposure_profile"].columns)
    assert s["max_pfe"] >= s["max_ee"] > 0


# ------------------------------------------------------------------------------------------------------- workbench
ALL = [{"instrument": "svi_smile"}, {"instrument": "barrier", "dividend_yield": 0.02}, {"instrument": "asian", "samples": 3000},
       {"instrument": "digital"}, {"instrument": "interest_rate_swap", "curve_shape": "flat", "flat_rate": 0.05},
       {"instrument": "credit_default"}, {"instrument": "fx_forward_exposure", "n_paths": 1000, "time_steps": 6}]


@pytest.mark.parametrize("params", ALL, ids=[a["instrument"] for a in ALL])
def test_workbench_run_is_hypothetical_inputs_and_a_repeat_is_the_stored_record(tmp_path, params):
    q = QuantHome(tmp_path / "q")
    a, new_a = run_experiment(q, "derivatives_lab", panel_spec={"kind": "none"}, params=params, seed=4)
    b, new_b = run_experiment(q, "derivatives_lab", panel_spec={"kind": "none"}, params=params, seed=4)
    assert a.status == "SUCCEEDED", a.error
    assert new_a and not new_b and a.experiment_id == b.experiment_id
    assert a.origin == "HYPOTHETICAL_INPUTS" and "HYPOTHETICAL" in a.label and a.panel is None
    assert a.engine_version.startswith("derivatives-lab/1+") and "units" in a.artifacts
    assert a.summary["instrument"] == params["instrument"]
    assert any("xva" in x.lower() for x in a.limitations)


def test_a_missing_seed_is_a_recorded_failure_for_the_simulated_instruments(tmp_path):
    q = QuantHome(tmp_path / "q")
    for inst in ("asian", "fx_forward_exposure"):
        rec, _ = run_experiment(q, "derivatives_lab", panel_spec={"kind": "none"}, params={"instrument": inst}, seed=None)
        assert rec.status == "FAILED" and "seed" in rec.error


def test_the_global_quantlib_evaluation_date_is_unchanged_by_every_instrument_and_by_failures(tmp_path):
    keep = ql.Settings.instance().evaluationDate
    sentinel = ql.Date(2, 3, 2031)
    ql.Settings.instance().evaluationDate = sentinel
    try:
        for kw in ALL:
            _run(**kw)
            assert ql.Settings.instance().evaluationDate == sentinel
        for bad in ({"instrument": "barrier", "barrier_type": "up_out", "barrier": 90.0},
                    {"instrument": "asian", "n_fixings": 250, "maturity_days": 100},
                    {"instrument": "interest_rate_swap", "curve_shape": "stated", "curve_tenors": [2.0, 1.0],
                     "curve_zero_rates": [0.05, 0.06]}):
            with pytest.raises(ValueError):
                _run(**bad)
            assert ql.Settings.instance().evaluationDate == sentinel
        D.barrier_price(_m(valuation=date(2028, 5, 5), expiry=date(2028, 9, 5)), "call", "up_out", 100.0, 130.0)
        assert ql.Settings.instance().evaluationDate == sentinel
        run_experiment(QuantHome(tmp_path / "q"), "derivatives_lab", panel_spec={"kind": "none"},
                       params={"instrument": "digital", "valuation_date": "2027-01-04"}, seed=1)
        assert ql.Settings.instance().evaluationDate == sentinel
    finally:
        ql.Settings.instance().evaluationDate = keep


def test_results_do_not_depend_on_the_global_evaluation_date():
    keep = ql.Settings.instance().evaluationDate
    try:
        out = []
        for d in (ql.Date(1, 1, 2020), ql.Date(1, 6, 2035)):
            ql.Settings.instance().evaluationDate = d
            out.append([_run(**kw).summary for kw in ALL])
    finally:
        ql.Settings.instance().evaluationDate = keep
    assert out[0] == out[1]


def test_parameter_validation_and_unknown_instrument():
    with pytest.raises(ValueError):
        validate_params(D.SPEC, {"instrument": "swaption"})
    with pytest.raises(ValueError, match="valuation_date"):
        _run(instrument="digital", valuation_date="15/10/2026")
    with pytest.raises(ValueError, match="unknown parameter"):
        validate_params(D.SPEC, {"instrument": "digital", "kappa": 1.0})
