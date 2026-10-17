"""Regressions for the independent review of 55b7a5f (derivatives lab, D1-D6), and tests for the conventions the review
found untested (C4: surviving mutants M02, M03, M06, M07, M12, M13, M15-M17, M19-M21, M23, M25, M27, M28). Each D test
failed before its fix; the C4 tests pin behaviour the review confirmed correct by probe."""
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
from egxlab.quant.workbench import run_experiment, validate_params

VAL = date(2026, 10, 15)
QV = ql.Date(15, 10, 2026)
SW = dict(notional=1_000_000.0, tenor_years=5, fixed_frequency=1, float_frequency=2, fixed_day_count="act365",
          float_day_count="act365")
FX = dict(spot=50.0, strike=51.0, base_rate=0.04, quote_rate=0.25, vol=0.15, maturity_days=365, long=True, notional=1e6,
          n_paths=20000, steps=12, quantile=0.95, seed=9)
MILD = D.Svi(a=0.01, b=0.5, rho=0.5, m=0.0, sigma=0.2)                          # b(1+|rho|) = 0.75, g > 0 on wide grids


def _m(**kw) -> O.Market:
    base = dict(spot=100.0, vol=0.2, rate=0.05, dividend_yield=0.02, valuation=VAL, expiry=VAL + timedelta(days=180),
                day_count="act365")
    base.update(kw)
    return O.Market(**base)


def _run(seed=1, **kw):
    return D.run(None, validate_params(D.SPEC, kw), seed, None)


# ----------------------------------------------------------------------------------------------------- D1 - D6
def test_d1_the_stated_curve_is_flat_in_the_zero_rate_beyond_its_last_node():
    curve = D.make_curve(VAL, tenors=[1.0, 2.0], zero_rates=[0.05, 0.06])
    for years in (2.0, 5.0, 30.0, 150.0):
        z = curve.zeroRate(QV + int(round(years * 365)), ql.Actual365Fixed(), ql.Continuous).rate()
        assert z == pytest.approx(0.06, abs=1e-12)
    tenors = list(D.SPEC.params[[p.name for p in D.SPEC.params].index("curve_tenors")].default)
    rates = list(D.SPEC.params[[p.name for p in D.SPEC.params].index("curve_zero_rates")].default)
    kw = {**SW, "tenor_years": 30}
    a = D.swap_metrics(VAL, fixed_rate=0.06, payer=True, curve_tenors=tenors, curve_zero_rates=rates, **kw)[0]
    b = D.swap_metrics(VAL, fixed_rate=0.06, payer=True, curve_tenors=tenors + [60.0], curve_zero_rates=rates + [rates[-1]],
                       **kw)[0]
    assert a["fair_rate"] == pytest.approx(b["fair_rate"], abs=1e-12) and a["npv"] == pytest.approx(b["npv"], abs=1e-6)
    assert "flat zero rate beyond the last node" in a["curve"]


def test_d2_the_svi_checks_do_not_depend_on_the_expiry_and_lees_bound_is_the_wing_bound():
    short, long_ = D.svi_check(MILD, 1.0, 0.5, 51), D.svi_check(MILD, 20.0, 0.5, 51)
    assert short == long_ and long_["arbitrage_free_checks_pass"] and "lee_4_over_T_ok" not in long_
    for T in (8.0, 20.0):
        assert _run(instrument="svi_smile", svi_a=0.01, svi_b=0.5, svi_rho=0.5, svi_m=0.0, svi_sigma=0.2,
                    expiry_years=T, k_range=0.5).summary["arbitrage_free_checks_pass"]
    steep = D.svi_check(D.Svi(a=0.01, b=2.0, rho=0.5, m=0.0, sigma=0.2), 1.0, 0.5, 51)           # b(1+|rho|) = 3 > 2
    assert not steep["lee_slope_ok"] and not steep["arbitrage_free_checks_pass"]


@pytest.mark.parametrize("inst", ["barrier", "digital", "asian"])
def test_d3_an_option_of_zero_year_fraction_is_refused(tmp_path, inst):
    bad = dict(instrument=inst, valuation_date="2026-10-30", maturity_days=1, day_count="30_360", n_fixings=1,
               samples=1000)
    with pytest.raises(ValueError, match="zero length"):
        _run(**bad)
    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "derivatives_lab", panel_spec={"kind": "none"}, params=bad, seed=1)
    assert rec.status != "SUCCEEDED" and "zero length" in rec.error


def test_d4_numeric_choices_become_the_listed_choice_and_booleans_are_refused(tmp_path):
    p = validate_params(D.SPEC, {"instrument": "interest_rate_swap", "float_frequency": 2.0, "fixed_frequency": 4.0})
    assert type(p["float_frequency"]) is int and p["float_frequency"] == 2 and type(p["fixed_frequency"]) is int
    with pytest.raises(ValueError, match="fixed_frequency"):
        validate_params(D.SPEC, {"instrument": "interest_rate_swap", "fixed_frequency": True})
    assert type(validate_params(FI.SPEC, {"frequency": 4.0})["frequency"]) is int
    q = QuantHome(tmp_path / "q")
    swap = {"instrument": "interest_rate_swap", "curve_shape": "flat", "flat_rate": 0.05}
    a, _ = run_experiment(q, "derivatives_lab", panel_spec={"kind": "none"}, params={**swap, "float_frequency": 4}, seed=1)
    b, new_b = run_experiment(q, "derivatives_lab", panel_spec={"kind": "none"}, params={**swap, "float_frequency": 4.0},
                              seed=1)
    assert a.status == "SUCCEEDED", a.error
    assert b.experiment_id == a.experiment_id and not new_b


def test_d5_d6_exercise_compounding_and_exposure_conventions_are_stated_in_the_results():
    for inst in ("barrier", "asian", "digital"):
        s = _run(instrument=inst, samples=1000).summary
        assert s["exercise"] == "european" and "continuous" in s["rate_convention"]
        assert "dividend_yield" in s["rate_convention"]
    sw = _run(instrument="interest_rate_swap", curve_shape="flat", flat_rate=0.05).summary
    assert "simple" in sw["fair_rate_convention"] and "fixed-leg day count" in sw["fair_rate_convention"]
    fx = _run(instrument="fx_forward_exposure", n_paths=500, time_steps=4).summary
    assert "undiscounted" in fx["exposure_convention"]
    cds = _run(instrument="credit_default").summary
    assert "accrued premium" in cds["cds_conventions"] and "365/360" in cds["cds_conventions"]


# --------------------------------------------------------------------------------- C4: conventions the tests missed
def test_c4_the_minimum_total_variance_is_the_grid_minimum():
    s = D.Svi(a=0.02, b=0.3, rho=-0.6, m=0.1, sigma=0.25)
    k = np.linspace(-6, 6, 400_001)
    assert s.min_total_variance == pytest.approx(float(s.total_variance(k).min()), abs=1e-9)


def test_c4_digital_vega_per_vol_point_and_gamma_are_finite_differences():
    g = D.digital_metrics(_m(), "call", 105.0, 10.0)
    p = lambda **kw: D.digital_metrics(_m(**kw), "call", 105.0, 10.0)["price"]                     # noqa: E731
    assert g["vega"] == pytest.approx((p(vol=0.2001) - p(vol=0.1999)) / 0.0002 * 0.01, rel=1e-4)
    h = 0.01
    assert g["gamma"] == pytest.approx((p(spot=100 + h) - 2 * p() + p(spot=100 - h)) / h ** 2, rel=1e-3)
    assert g["gamma"] > 0                                                         # an out-of-the-money digital call is convex


@pytest.mark.parametrize("dc, days_per_year", [("act360", 360.0), ("act365", 365.0)])
def test_c4_the_option_year_fraction_follows_the_chosen_day_count(dc, days_per_year):
    m, t = _m(day_count=dc), 180 / days_per_year
    d2 = (log(100.0 / 95.0) + (0.05 - 0.02 - 0.02) * t) / (0.2 * sqrt(t))
    assert D.digital_metrics(m, "call", 95.0, 10.0)["price"] == pytest.approx(10.0 * exp(-0.05 * t) * norm.cdf(d2), rel=1e-12)


def test_c4_each_swap_leg_accrues_on_its_own_day_count():
    res, fixed, flt = D.swap_metrics(VAL, fixed_rate=0.05, payer=True, flat_rate=0.05,
                                     **{**SW, "fixed_day_count": "act360", "float_day_count": "act365"})
    days = lambda r: (date.fromisoformat(r["accrual_end"]) - date.fromisoformat(r["accrual_start"])).days   # noqa: E731
    for _, r in fixed.iterrows():
        assert r["amount"] == pytest.approx(1e6 * 0.05 * days(r) / 360, rel=1e-12)
    for _, r in flt.iterrows():
        assert r["amount"] == pytest.approx(1e6 * r["forward_rate"] * days(r) / 365, rel=1e-12)


def test_c4_dv01_on_a_stated_curve_is_the_central_difference_of_shifted_zero_rates():
    tenors, rates = [1.0, 2.0, 5.0, 10.0], [0.05, 0.06, 0.07, 0.075]
    npv = lambda rs: D.swap_metrics(VAL, fixed_rate=0.06, payer=True, curve_tenors=tenors, curve_zero_rates=rs,  # noqa: E731
                                    **SW)[0]["npv"]
    res = D.swap_metrics(VAL, fixed_rate=0.06, payer=True, curve_tenors=tenors, curve_zero_rates=rates, **SW)[0]
    by_hand = (npv([r + 1e-4 for r in rates]) - npv([r - 1e-4 for r in rates])) / 2
    assert res["dv01"] == pytest.approx(by_hand, rel=1e-9) and res["dv01"] > 100


@pytest.mark.parametrize("freq, years", [(4, 5), (1, 5), (2, 3)])
def test_c4_cds_legs_by_hand_on_act360_with_the_stated_frequency_and_tenor(freq, years):
    h, R, r, N = 0.03, 0.4, 0.05, 1e6
    res, _ = D.credit_metrics(VAL, hazard_rate=h, recovery=R, rate=r, horizon_years=years, cds_frequency=freq,
                              notional=N, contract_spread=0.01)
    dates = list(ql.Schedule(QV, QV + ql.Period(years, ql.Years), ql.Period(D._freq(freq)), ql.NullCalendar(),
                             ql.Following, ql.Unadjusted, ql.DateGeneration.Forward, False))
    S = lambda q: exp(-h * (q - QV) / 365.0)                                                         # noqa: E731
    DF = lambda q: exp(-r * (q - QV) / 365.0)                                                        # noqa: E731
    annuity = protection = 0.0
    for a, b in zip(dates, dates[1:]):                        # MidPoint: premium at the end, accrual and protection mid-period
        mid = a + (b - a) // 2
        annuity += (b - a) / 360.0 * S(b) * DF(b) + (S(a) - S(b)) * DF(mid) * (mid - a) / 360.0
        protection += (1 - R) * (S(a) - S(b)) * DF(mid)
    assert res["cds_spread_pv01"] == pytest.approx(N * 1e-4 * annuity, rel=1e-10)
    assert res["cds_par_spread"] == pytest.approx(protection / annuity, rel=1e-10)


def test_c4_credit_metrics_refuses_full_recovery():
    with pytest.raises(ValueError, match="recovery"):
        D.credit_metrics(VAL, hazard_rate=0.03, recovery=1.0, rate=0.05, horizon_years=5, cds_frequency=4, notional=1e6,
                         contract_spread=0.01)


def test_c4_pfe_at_maturity_is_the_stated_quantile_of_the_lognormal_exposure():
    for q in (0.9, 0.99):
        _, tab = D.fx_exposure(**{**FX, "quantile": q})
        s_q = 50.0 * exp((0.25 - 0.04 - 0.5 * 0.15 ** 2) * 1.0 + 0.15 * norm.ppf(q))
        assert tab["pfe"].iloc[-1] == pytest.approx(1e6 * max(s_q - 51.0, 0.0), rel=0.03)


def test_c4_epe_is_the_time_average_over_a_life_other_than_one_year():
    summary, tab = D.fx_exposure(**{**FX, "maturity_days": 182, "n_paths": 2000})
    T = 182 / 365
    assert summary["expected_positive_exposure"] == pytest.approx(np.trapezoid(tab["ee"], tab["t_years"]) / T, rel=1e-12)
    assert tab["t_years"].iloc[-1] == pytest.approx(T)


def test_c4_the_short_position_ee_matches_its_closed_form_over_the_profile():
    _, tab = D.fx_exposure(**{**FX, "long": False})
    z = (tab["ee"] - tab["ee_analytic"]) / tab["ee_stderr"].where(tab["ee_stderr"] > 0)
    assert z.dropna().abs().max() < 4.5 and (tab["ee_analytic"].iloc[1:] > 0).all()


# ------------------------------------------------------------------------------------------------- D7 (2026-10-17)
@pytest.mark.parametrize("seed", [-1, True, 2 ** 63, 1.5])
def test_d7_an_invalid_seed_is_refused_before_anything_is_recorded(tmp_path, seed):
    q = QuantHome(tmp_path / "q")
    fx = {"instrument": "fx_forward_exposure", "n_paths": 200, "time_steps": 2}
    with pytest.raises(ValueError, match="seed must be a whole number"):
        run_experiment(q, "derivatives_lab", panel_spec={"kind": "none"}, params=fx, seed=seed)
    with pytest.raises(ValueError, match="seed must be a whole number"):
        run_experiment(q, "montecarlo", panel_spec={"kind": "synthetic", "seed": seed, "n_assets": 3, "n_sessions": 120},
                       params={}, seed=1)
    assert q.list() == []
    ok, _ = run_experiment(q, "derivatives_lab", panel_spec={"kind": "none"}, params=fx, seed=0)
    assert ok.status == "SUCCEEDED", ok.error                                      # 0 is a valid seed
