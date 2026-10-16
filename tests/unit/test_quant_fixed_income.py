"""Fixed income and FX engine (``quant.fixed_income``, QuantLib): bond prices against hand formulas, par and zero-coupon
bonds, clean + accrued = dirty, price/yield round trips, duration, DV01 and convexity against finite differences, cash-flow
PVs, T-bill yield relationships, FX forwards from covered interest parity with both quote directions, zero-curve
interpolation, refusals, and the workbench record (HYPOTHETICAL_INPUTS, repeat = no-op, evaluation date restored)."""
from __future__ import annotations

from datetime import date
from math import exp, log, sqrt

import pytest
import QuantLib as ql

from egxlab.quant import fixed_income as F
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import run_experiment, validate_params

VAL = date(2026, 10, 15)


def _b(**kw) -> F.Bond:
    base = dict(face=100.0, coupon_rate=0.08, frequency=2, issue=date(2026, 4, 15), maturity=date(2031, 4, 15),
                valuation=VAL, settlement_days=2, day_count="act365", compounding="compounded")
    base.update(kw)
    return F.Bond(**base)


def _p(**kw):
    return validate_params(F.SPEC, kw)


def _run(**kw):
    return F.run(None, _p(**kw), None, None)


# ----------------------------------------------------------------------------------------------------- bond prices
@pytest.mark.parametrize("f", [1, 2, 4, 12])
@pytest.mark.parametrize("y", [0.03, 0.09, 0.18])
def test_zero_coupon_bond_price_equals_the_hand_formula(f, y):
    b = _b(coupon_rate=0.0, frequency=f, issue=VAL, maturity=date(2029, 10, 15), settlement_days=0, day_count="30_360")
    m = F.bond_metrics(b, yield_=y)
    expect = 100 * (1 + y / f) ** (-3 * f)
    assert m["dirty_price"] == pytest.approx(expect, abs=1e-9) and m["clean_price"] == pytest.approx(expect, abs=1e-9)
    assert m["accrued_interest"] == pytest.approx(0.0, abs=1e-12)
    assert m["macaulay_duration"] == pytest.approx(3.0, abs=1e-9)             # a zero-coupon bond's duration is its term


@pytest.mark.parametrize("day_count", ["30_360", "actact_isma"])
def test_a_par_bond_on_a_coupon_date_has_clean_price_100(day_count):
    b = _b(settlement_days=0, day_count=day_count)                              # valuation = a coupon date
    m = F.bond_metrics(b, yield_=0.08)
    assert m["clean_price"] == pytest.approx(100.0, abs=1e-9) and m["accrued_interest"] == pytest.approx(0.0, abs=1e-12)


@pytest.mark.parametrize("day_count", ["act365", "act360", "30_360", "actact_isma"])
@pytest.mark.parametrize("settlement_days", [0, 2, 5])
def test_clean_plus_accrued_is_dirty_and_accrued_is_per_100_face(day_count, settlement_days):
    m = F.bond_metrics(_b(day_count=day_count, settlement_days=settlement_days), yield_=0.0925)
    assert m["clean_price"] + m["accrued_interest"] == pytest.approx(m["dirty_price"], abs=1e-10)
    big = F.bond_metrics(_b(day_count=day_count, settlement_days=settlement_days, face=2500.0), yield_=0.0925)
    for k in ("clean_price", "accrued_interest", "dirty_price", "modified_duration", "convexity", "dv01"):
        assert big[k] == pytest.approx(m[k], rel=1e-9)                          # prices and DV01 are per 100 face
    assert m["accrued_interest"] > 0 or settlement_days == 0


def test_accrued_interest_follows_the_day_count_by_hand():
    # 2 days after the 15 Oct coupon date: 8% coupon, semiannual, period of 182 days (Act/365: 4.0110 per period)
    m30 = F.bond_metrics(_b(day_count="30_360"), yield_=0.09)
    assert m30["accrued_interest"] == pytest.approx(100 * 0.08 * 2 / 360, abs=1e-12)
    m365 = F.bond_metrics(_b(day_count="act365"), yield_=0.09)
    assert m365["accrued_interest"] == pytest.approx(100 * 0.08 * 2 / 365, abs=1e-12)
    assert m365["settlement_date"] == "2026-10-17"


@pytest.mark.parametrize("compounding", ["compounded", "continuous"])
@pytest.mark.parametrize("day_count", ["act365", "actact_isma"])
def test_price_yield_price_round_trip(compounding, day_count):
    b = _b(compounding=compounding, day_count=day_count)
    a = F.bond_metrics(b, yield_=0.1137)
    back = F.bond_metrics(b, clean_price=a["clean_price"])
    assert back["yield"] == pytest.approx(0.1137, abs=1e-9)
    assert back["dirty_price"] == pytest.approx(a["dirty_price"], abs=1e-9)
    assert F.bond_metrics(b, clean_price=87.25)["clean_price"] == pytest.approx(87.25, abs=1e-9)
    assert F.bond_metrics(b, yield_=F.bond_metrics(b, clean_price=87.25)["yield"])["clean_price"] == pytest.approx(87.25, abs=1e-9)


def test_a_discount_bond_prices_below_par_and_a_premium_bond_above():
    assert F.bond_metrics(_b(), yield_=0.12)["clean_price"] < 100 < F.bond_metrics(_b(), yield_=0.05)["clean_price"]


# ----------------------------------------------------------------------------------- duration, DV01 and convexity
@pytest.mark.parametrize("f", [1, 2, 4])
def test_modified_duration_is_macaulay_over_one_plus_y_over_f(f):
    m = F.bond_metrics(_b(frequency=f), yield_=0.09)
    assert m["modified_duration"] == pytest.approx(m["macaulay_duration"] / (1 + 0.09 / f), rel=1e-9)
    assert 0 < m["modified_duration"] < m["macaulay_duration"] < 4.5            # a 4.5-year bond


def test_continuous_compounding_makes_modified_equal_to_macaulay():
    m = F.bond_metrics(_b(compounding="continuous"), yield_=0.09)
    assert m["modified_duration"] == pytest.approx(m["macaulay_duration"], rel=1e-9)


@pytest.mark.parametrize("day_count", ["act365", "30_360", "actact_isma"])
def test_dv01_matches_the_central_difference_and_convexity_the_second_difference(day_count):
    b, y, h = _b(day_count=day_count), 0.09, 1e-4
    m = F.bond_metrics(b, yield_=y)
    up, dn = F.bond_metrics(b, yield_=y + h)["dirty_price"], F.bond_metrics(b, yield_=y - h)["dirty_price"]
    assert m["dv01"] > 0
    assert m["dv01"] == pytest.approx(-(up - dn) / 2, rel=1e-3)                  # price lost per +1bp, per 100 face
    assert m["dv01_central_difference"] == pytest.approx(-(up - dn) / 2, rel=1e-9)
    assert m["convexity"] == pytest.approx((up - 2 * m["dirty_price"] + dn) / h ** 2 / m["dirty_price"], rel=1e-5)
    assert m["dv01"] == pytest.approx(m["dirty_price"] * m["modified_duration"] * 1e-4, rel=1e-3)


def test_cash_flow_present_values_sum_to_the_dirty_price():
    for kw in (dict(), dict(day_count="actact_isma"), dict(day_count="30_360", frequency=4),
               dict(issue=date(2026, 2, 3), maturity=date(2031, 8, 20), day_count="actact_isma"),   # odd stub periods
               dict(face=1000.0, compounding="continuous")):
        b = _b(**kw)
        m = F.bond_metrics(b, yield_=0.095)
        cf = F.bond_cashflows(b, 0.095)
        assert list(cf.columns) == ["date", "type", "amount", "discount_factor", "pv"]
        assert cf["pv"].sum() == pytest.approx(m["dirty_price"] * b.face / 100, abs=1e-8)
        assert (cf["date"] > m["settlement_date"]).all()
        assert (cf["discount_factor"].diff().dropna() <= 0).all()
        assert cf["type"].iloc[-1] == "redemption" and cf["amount"].iloc[-1] == pytest.approx(b.face)
        assert (cf["amount"].iloc[:-1] > 0).all()
        assert (cf["pv"] == cf["amount"] * cf["discount_factor"]).all()


def test_cash_flow_amounts_follow_the_coupon_convention():
    cf = F.bond_cashflows(_b(day_count="actact_isma", face=1000.0), 0.09)
    assert cf["amount"].iloc[0] == pytest.approx(1000 * 0.08 / 2, abs=1e-9)    # ISMA: equal coupons
    assert cf["date"].iloc[0] == "2027-04-15" and len(cf) == 10 and cf["date"].iloc[-1] == "2031-04-15"


# ------------------------------------------------------------------------------------------------------- T-bills
def test_tbill_price_and_yield_relationships_up_to_half_a_year():
    d, days = 0.20, 91
    m = F.tbill_metrics(100.0, days, discount_yield=d)
    price = 100 * (1 - d * days / 360)
    assert m["price"] == pytest.approx(price, abs=1e-12)
    assert m["money_market_yield"] == pytest.approx((100 - price) / price * 360 / days, abs=1e-12)
    assert m["money_market_yield"] == pytest.approx(d / (1 - d * days / 360), abs=1e-12)
    assert m["bond_equivalent_yield"] == pytest.approx(m["money_market_yield"] * 365 / 360, abs=1e-12)
    assert m["discount_yield"] == pytest.approx(d)
    assert m["money_market_yield"] > d                                        # discount yield understates the return
    back = F.tbill_metrics(100.0, days, price=price)
    assert back["discount_yield"] == pytest.approx(d, abs=1e-12) and back["price"] == pytest.approx(price)


def test_tbill_bond_equivalent_yield_beyond_half_a_year_solves_the_treasury_quadratic():
    days, d = 273, 0.18
    m = F.tbill_metrics(100.0, days, discount_yield=d)
    p, y = m["price"], m["bond_equivalent_yield"]
    a, b, c = days / 730 - 0.25, days / 365, (p - 100) / p
    assert a * y * y + b * y + c == pytest.approx(0.0, abs=1e-12)
    assert y < m["money_market_yield"] * 365 / 360                           # semiannual compounding lowers it
    half = F.tbill_metrics(100.0, 182, discount_yield=d)                       # continuity at the half-year boundary
    just_over = F.tbill_metrics(100.0, 183, discount_yield=d)
    assert abs(just_over["bond_equivalent_yield"] - half["bond_equivalent_yield"]) < 5e-3


def test_tbill_face_scales_the_amount_but_not_the_price_per_100():
    a, b = F.tbill_metrics(100.0, 182, discount_yield=0.15), F.tbill_metrics(250_000.0, 182, discount_yield=0.15)
    assert b["price"] == pytest.approx(a["price"]) and b["price_amount"] == pytest.approx(a["price"] * 2500)


def test_tbill_refusals():
    with pytest.raises(ValueError, match="exactly one"):
        F.tbill_metrics(100.0, 91, discount_yield=0.2, price=95.0)
    with pytest.raises(ValueError, match="exactly one"):
        F.tbill_metrics(100.0, 91)
    with pytest.raises(ValueError, match="price"):
        F.tbill_metrics(100.0, 91, discount_yield=4.0)                          # 4.0 * 91/360 > 1: price <= 0
    with pytest.raises(ValueError, match="price"):
        F.tbill_metrics(100.0, 91, price=0.0)
    assert F.tbill_metrics(100.0, 91, price=100.5)["discount_yield"] < 0     # above face = negative yield, allowed


# ----------------------------------------------------------------------------------------------------- FX forward
def test_fx_forward_continuous_is_spot_times_exp_of_the_rate_differential():
    m = F.fx_forward(50.0, base_rate=0.04, quote_rate=0.25, tenor_days=90, convention="continuous", day_count="act365",
                     valuation=VAL)
    T = 90 / 365
    assert m["forward_rate"] == pytest.approx(50.0 * exp((0.25 - 0.04) * T), abs=1e-10)
    assert m["forward_points"] == pytest.approx(m["forward_rate"] - 50.0, abs=1e-12)
    assert m["forward_points_x10000"] == pytest.approx(10000 * m["forward_points"])
    assert m["forward_rate"] > 50.0                                          # the higher-rate quote currency trades at a forward premium
    assert m["implied_rate_differential"] == pytest.approx(0.25 - 0.04, abs=1e-12)
    assert m["implied_rate_differential"] == pytest.approx(log(m["forward_rate"] / 50.0) / T, abs=1e-12)
    assert m["year_fraction"] == pytest.approx(T)


def test_fx_reverse_quote_is_the_reciprocal_and_matches_parity_with_the_roles_swapped():
    for conv in ("continuous", "simple"):
        m = F.fx_forward(50.0, 0.04, 0.25, 180, conv, "act365", VAL)
        assert m["reverse_spot"] == pytest.approx(1 / 50.0)
        assert m["reverse_forward"] == pytest.approx(1 / m["forward_rate"], rel=1e-12)
        assert m["reverse_forward_from_parity"] == pytest.approx(m["reverse_forward"], rel=1e-12)
        assert abs(m["reverse_check_difference"]) < 1e-14
        assert m["reverse_forward"] < m["reverse_spot"]                        # USD per EGP falls at the forward


def test_fx_forward_simple_convention_and_day_count():
    m = F.fx_forward(50.0, 0.04, 0.25, 90, "simple", "act360", VAL)
    T = 90 / 360
    assert m["forward_rate"] == pytest.approx(50.0 * (1 + 0.25 * T) / (1 + 0.04 * T), abs=1e-10)
    assert m["implied_quote_rate"] == pytest.approx(0.25, abs=1e-12) and m["implied_rate_differential"] == pytest.approx(0.21, abs=1e-12)


def test_fx_equal_rates_give_a_forward_equal_to_spot_and_a_negative_differential_a_discount():
    assert F.fx_forward(48.5, 0.05, 0.05, 365, "continuous", "act365", VAL)["forward_rate"] == pytest.approx(48.5, abs=1e-12)
    assert F.fx_forward(48.5, 0.06, 0.02, 365, "continuous", "act365", VAL)["forward_rate"] < 48.5


def test_fx_run_states_the_quote_direction_and_builds_a_forward_curve():
    res = _run(instrument="fx_forward", spot=50.0, base_currency="USD", quote_currency="EGP", base_rate=0.04,
               quote_rate=0.25, tenor_days=90)
    s = res.summary
    assert s["quote_direction"] == "EGP per 1 USD" and s["pair"] == "USD/EGP"
    assert s["forward_rate"] == pytest.approx(50.0 * exp(0.21 * 90 / 365), abs=1e-10)
    curve = res.artifacts["forward_curve"]
    assert curve["tenor_days"].iloc[-1] == 90 and (curve["forward_rate"].diff().dropna() > 0).all()
    with pytest.raises(ValueError, match="day_count"):
        _run(instrument="fx_forward", day_count="actact_isma")
    with pytest.raises(ValueError, match="currency"):
        _run(instrument="fx_forward", base_currency="EGP", quote_currency="EGP")


# ------------------------------------------------------------------------------------------------------ zero curve
def test_curve_discount_factors_interpolation_forwards_and_par_yields_by_hand():
    tab = F.curve_table([1.0, 2.0, 5.0], [0.05, 0.06, 0.07], VAL)
    assert list(tab.index) == [1.0, 2.0, 3.0, 4.0, 5.0] and tab.index.name == "tenor_years"
    assert tab.loc[1.0, "discount_factor"] == pytest.approx(exp(-0.05), abs=1e-12)
    z3 = 0.06 + 0.01 * (3 - 2) / (5 - 2)                                      # linear on zero rates between nodes
    assert tab.loc[3.0, "zero_rate"] == pytest.approx(z3, abs=1e-12)
    assert tab.loc[3.0, "discount_factor"] == pytest.approx(exp(-z3 * 3), abs=1e-12)
    assert tab.loc[1.0, "forward_to_next"] == pytest.approx((0.06 * 2 - 0.05 * 1) / 1, abs=1e-12)
    assert tab.loc[2.0, "forward_to_next"] == pytest.approx(log(tab.loc[2.0, "discount_factor"] / tab.loc[3.0, "discount_factor"]), abs=1e-12)
    assert tab["forward_to_next"].iloc[-1] != tab["forward_to_next"].iloc[-1]   # NaN: no next point
    dfs = tab["discount_factor"]
    assert tab.loc[2.0, "par_yield"] == pytest.approx((1 - dfs[2.0]) / (dfs[1.0] + dfs[2.0]), abs=1e-12)
    assert tab.loc[5.0, "par_yield"] == pytest.approx((1 - dfs[5.0]) / dfs.sum(), abs=1e-12)


def test_curve_is_flat_before_the_first_node_and_includes_non_integer_nodes():
    tab = F.curve_table([0.5, 3.0], [0.04, 0.06], VAL)
    first = tab.index[0]
    assert first == pytest.approx(round(0.5 * 365) / 365) and tab.iloc[0]["zero_rate"] == pytest.approx(0.04, abs=1e-12)
    assert 1.0 in tab.index and 2.0 in tab.index and 3.0 in tab.index
    assert tab.loc[1.0, "zero_rate"] == pytest.approx(0.04 + 0.02 * (365 - round(0.5 * 365)) / (3 * 365 - round(0.5 * 365)), abs=1e-12)
    assert tab["par_yield"].notna().sum() == 3                                 # integer years only


def test_curve_refusals_and_run_summary():
    for ten, rates in (([1.0, 2.0], [0.05]), ([2.0, 1.0], [0.05, 0.06]), ([1.0, 1.0], [0.05, 0.06]), ([], [])):
        with pytest.raises(ValueError, match="curve"):
            _run(instrument="curve", curve_tenors=ten, curve_zero_rates=rates)
    res = _run(instrument="curve", curve_tenors=[1.0, 2.0, 5.0], curve_zero_rates=[0.05, 0.06, 0.07])
    assert res.summary["discount_factor_max_tenor"] == pytest.approx(exp(-0.07 * 5), abs=1e-12)
    assert res.summary["interpolation"].startswith("linear on continuously-compounded zero rates")
    assert "curve_table" in res.artifacts and "units" in res.artifacts


# ----------------------------------------------------------------------------------------------- engine run and refusals
def test_bond_run_reports_the_quote_basis_units_and_limitations():
    s = _run(instrument="bond", coupon_rate=0.08, issue_date="2026-04-15", maturity_date="2031-04-15",
             **{"yield": 0.09}).summary
    m = F.bond_metrics(_b(), yield_=0.09)
    for k in ("clean_price", "accrued_interest", "dirty_price", "yield", "macaulay_duration", "modified_duration",
              "convexity", "dv01"):
        assert s[k] == pytest.approx(m[k], rel=1e-12)
    assert s["quote_basis"] == "yield" and s["settlement_days"] == 2 and s["settlement_date"] == "2026-10-17"
    assert s["calendar"].startswith("NullCalendar") and abs(s["cashflow_pv_minus_dirty"]) < 1e-8
    par = _run(instrument="bond", coupon_rate=0.08).summary                    # neither given: yield = coupon rate
    assert par["quote_basis"].startswith("neither given") and par["yield"] == pytest.approx(0.08)
    priced = _run(instrument="bond", clean_price=96.0).summary
    assert priced["quote_basis"] == "clean_price" and priced["clean_price"] == pytest.approx(96.0, abs=1e-9)
    res = _run(instrument="bond", **{"yield": 0.09})
    for name in ("cashflows", "price_yield_grid", "units"):
        assert name in res.artifacts
    u = res.artifacts["units"]
    assert "per 100 face" in u["dv01"] and "1bp" in u["dv01"] and "years" in u["macaulay_duration"]
    text = " ".join(list(F.SPEC.limitations)).lower()
    for phrase in ("hypothetical", "not quotes", "no calibration", "nullcalendar", "settlement_days", "not a verified egx"):
        assert phrase in text
    assert F.SPEC.panel_kinds == ("none",) and F.SPEC.uses_costs is False
    assert F.SPEC.capability["restricted_historical_tested"].startswith("NOT APPLICABLE")
    assert F.SPEC.capability["investment_validated"] == "NO" and F.SPEC.capability["production_data_eligible"] == "NO"
    grid = res.artifacts["price_yield_grid"]
    assert (grid["clean_price"].diff().dropna() < 0).all()                      # price falls as yield rises


def test_specifying_both_yield_and_clean_price_is_refused():
    with pytest.raises(ValueError, match="exactly one"):
        _run(instrument="bond", clean_price=96.0, **{"yield": 0.09})
    with pytest.raises(ValueError, match="exactly one"):
        F.bond_metrics(_b(), yield_=0.09, clean_price=96.0)
    with pytest.raises(ValueError, match="exactly one"):
        _run(instrument="tbill", days_to_maturity=91, discount_yield=0.2, price=95.0)


def test_bond_date_and_term_validation():
    with pytest.raises(ValueError, match="maturity_date"):
        _run(instrument="bond", maturity_date="2026-10-16", settlement_days=2)    # matures before settlement
    with pytest.raises(ValueError, match="issue_date"):
        _run(instrument="bond", issue_date="2031-04-15")
    with pytest.raises(ValueError, match="valuation_date"):
        _run(instrument="bond", issue_date="2026-12-01", valuation_date="2026-10-15")
    with pytest.raises(ValueError, match="valuation_date"):
        _run(instrument="bond", valuation_date="15-10-2026")
    with pytest.raises(ValueError, match="clean_price"):
        _run(instrument="bond", clean_price=1e-9)                                  # no yield reproduces it
    with pytest.raises(ValueError):
        validate_params(F.SPEC, {"instrument": "bond", "frequency": 3})
    with pytest.raises(ValueError):
        validate_params(F.SPEC, {"instrument": "swap"})


# ----------------------------------------------------------------------------------------------------- workbench
@pytest.mark.parametrize("params", [
    {"instrument": "bond", "yield": 0.1, "frequency": 4},
    {"instrument": "tbill", "days_to_maturity": 91, "discount_yield": 0.2},
    {"instrument": "fx_forward", "tenor_days": 120},
    {"instrument": "curve"},
])
def test_workbench_run_is_hypothetical_inputs_and_a_repeat_returns_the_stored_record(tmp_path, params):
    q = QuantHome(tmp_path / "q")
    a, new_a = run_experiment(q, "fixed_income", panel_spec={"kind": "none"}, params=params)
    b, new_b = run_experiment(q, "fixed_income", panel_spec={"kind": "none"}, params=params)
    assert a.status == "SUCCEEDED", a.error
    assert new_a and not new_b and a.experiment_id == b.experiment_id
    assert a.origin == "HYPOTHETICAL_INPUTS" and "HYPOTHETICAL" in a.label and a.panel is None
    assert a.engine_version.startswith("fixed-income/1+") and "units" in a.artifacts
    assert a.summary["instrument"] == params["instrument"]
    other, new_c = run_experiment(q, "fixed_income", panel_spec={"kind": "none"}, params={**params, "valuation_date": "2026-11-02"})
    assert new_c and other.experiment_id != a.experiment_id


def test_a_refused_bond_quote_is_recorded_with_its_reason(tmp_path):
    q = QuantHome(tmp_path / "q")
    rec, new = run_experiment(q, "fixed_income", panel_spec={"kind": "none"},
                              params={"instrument": "bond", "yield": 0.09, "clean_price": 96.0})
    assert new and rec.status == "FAILED" and "exactly one" in rec.error and rec.origin == "HYPOTHETICAL_INPUTS"


def test_the_global_quantlib_evaluation_date_is_unchanged_by_every_instrument_and_by_failures(tmp_path):
    keep = ql.Settings.instance().evaluationDate
    sentinel = ql.Date(2, 3, 2031)
    ql.Settings.instance().evaluationDate = sentinel
    try:
        for kw in ({"instrument": "bond"}, {"instrument": "tbill", "days_to_maturity": 60, "discount_yield": 0.1},
                   {"instrument": "fx_forward"}, {"instrument": "curve"}):
            _run(**kw)
            assert ql.Settings.instance().evaluationDate == sentinel
        with pytest.raises(ValueError):
            _run(instrument="bond", clean_price=96.0, **{"yield": 0.09})
        assert ql.Settings.instance().evaluationDate == sentinel
        F.bond_metrics(_b(valuation=date(2028, 3, 3), maturity=date(2033, 4, 15)), yield_=0.1)
        assert ql.Settings.instance().evaluationDate == sentinel
        run_experiment(QuantHome(tmp_path / "q"), "fixed_income", panel_spec={"kind": "none"},
                       params={"instrument": "bond", "valuation_date": "2027-01-04"})
        assert ql.Settings.instance().evaluationDate == sentinel
    finally:
        ql.Settings.instance().evaluationDate = keep


def test_results_do_not_depend_on_the_global_evaluation_date():
    keep = ql.Settings.instance().evaluationDate
    try:
        ql.Settings.instance().evaluationDate = ql.Date(1, 1, 2020)
        a = _run(instrument="bond", **{"yield": 0.09}).summary
        ql.Settings.instance().evaluationDate = ql.Date(1, 6, 2035)
        b = _run(instrument="bond", **{"yield": 0.09}).summary
    finally:
        ql.Settings.instance().evaluationDate = keep
    assert a == b
