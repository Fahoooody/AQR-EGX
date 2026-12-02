"""Statutory + broker fee simulator (T-146 B11): hand-computed fees, caps/minimums, T0/T1 stamp duty, refusals."""
from decimal import Decimal as D

import pytest

from egxlab.execution import fee_simulator as F
from egxlab.execution.fees import DEFAULT_PROFILE
from egxlab.quant import workbench as W
from egxlab.quant.workbench import MethodRefused, validate_params

RATE = ("rate", D("0.001"))


def test_per_order_fee_t1_hand_computed():
    f = F.order_fee(D("100000"), "T1", RATE)
    assert (f["EGX"], f["MCDR"], f["FRA"], f["RISK_INSURANCE"], f["STAMP_DUTY"], f["COMMISSION"]) == \
        (D("10"), D("10"), D("5"), D("5"), D("50"), D("100"))
    assert f["TOTAL"] == D("180")


def test_t0_stamp_duty_is_half_the_overnight_rate():
    assert F.order_fee(D("100000"), "T0")["STAMP_DUTY"] == D("25")


def test_caps_and_minimums_apply_per_order():
    big = F.order_fee(D("100000000"), "T1")
    assert (big["EGX"], big["MCDR"], big["FRA"], big["RISK_INSURANCE"]) == (D("5000"), D("5000"), D("250"), D("5000"))
    assert big["STAMP_DUTY"] == D("50000")          # stamp duty has no cap
    assert F.order_fee(D("100"), "T1")["FRA"] == D("1")   # FRA minimum EGP 1


def test_unknown_commission_is_refused_never_invented():
    for b in ("Telda", "Beltone", "EFG Hermes ONE", "CI Capital", "Bank Broker"):
        with pytest.raises(F.FeeSimulationRefused, match="UNKNOWN"):
            F.simulate("lump_sum", prices=[D(10)] * 5, amount=D(1000), broker=b)
    with pytest.raises(F.FeeSimulationRefused, match="unknown broker"):
        F.resolve_commission("Nobody", D("0.001"))
    assert F.resolve_commission("Telda", D("0.001")) == RATE


def test_thndr_trader_plan_is_flat_per_30_days_and_pins_the_status():
    r = F.simulate("lump_sum", prices=[D(10)] * 60, amount=D(100000), broker="Thndr")
    assert r["plan_fees"] == D(245) * 3                       # 60 sessions = 84 calendar days = 3 periods
    assert r["statutory_fees"] == D(160) and r["total_fees"] == D(895)
    assert F.config()["status"] == "OWNER_SUPPLIED" and F.config()["source"] == "owner prompt 2026-12-02"
    assert r["ledger_fee_model"] == DEFAULT_PROFILE == "owner-flat-egp2" and r["ledger_fee_model_changed"] is False


def test_dca_totals_with_integer_shares():
    r = F.simulate("dca", prices=[D(10)] * 10, amount=D(1000), broker="Telda", commission_rate=D(0), dca_every=5)
    assert [(o["side"], o["shares"]) for o in r["orders"]] == [("BUY", 100), ("BUY", 100), ("SELL", 200)]
    assert r["statutory_fees"] == D("6.0") and r["total_fees"] == D("6.0")
    with pytest.raises(F.FeeSimulationRefused, match="no whole share"):
        F.simulate("dca", prices=[D(10)] * 10, amount=D(5), broker="Telda", commission_rate=D(0))


def test_active_cycling_totals_t0():
    r = F.simulate("cycling", prices=[D(10)] * 42, amount=D(1000), broker="Telda", commission_rate=D(0),
                   trips_per_month=2, hold="T0")
    assert r["n_orders"] == 8 and r["total_fees"] == D("12.0")      # 8 orders x 1.5
    t1 = F.simulate("cycling", prices=[D(10)] * 42, amount=D(1000), broker="Telda", commission_rate=D(0),
                    trips_per_month=2, hold="T1")
    assert all(o["session"] < 42 for o in t1["orders"]) and t1["total_fees"] > r["total_fees"]
    with pytest.raises(F.FeeSimulationRefused):
        F.simulate("cycling", prices=[D(10)] * 5, amount=D(1000), broker="Telda", commission_rate=D(0))


def test_portfolio_drag_in_bps():
    r = F.simulate("drag", prices=[D(10)], amount=D(100000), broker="Telda", commission_rate=D("0.001"),
                   turnover=D(2), portfolio_value=D(1000000))
    assert r["per_side_fee"] == D(180) and r["per_side_bps"] == D(18) and r["drag_bps"] == D(36)


def test_path_from_returns_is_decimal_compounding():
    assert F.path_from_returns(D(10), [0.1, -0.1]) == [D(10), D("11.0"), D("9.90")]


def test_engine_is_registered_and_refuses_unknown_commission():
    W.load_engines()
    spec, fn = W.ENGINES["fee_simulator"]
    ok = fn(None, validate_params(spec, {"mode": "lump_sum", "broker": "Thndr", "sessions": 60}), None, None)
    assert D(ok.summary["total_fees"]) == 895 and ok.summary["ledger_fee_model_changed"] is False
    with pytest.raises(MethodRefused, match="UNKNOWN"):
        fn(None, validate_params(spec, {"broker": "Beltone"}), None, None)
