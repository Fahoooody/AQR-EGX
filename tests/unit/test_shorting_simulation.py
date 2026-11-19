"""Unit and hand-calculated financial invariant tests for T-101 opt-in competition shorting."""
from __future__ import annotations

import hashlib
from decimal import Decimal

import pytest
from starlette.testclient import TestClient

from egxlab.api.app import WRITE_ACTIONS, create_app
from egxlab.config import load_settings
from egxlab.execution import shorting as SH

PORT = 8766
ORIGIN = f"http://127.0.0.1:{PORT}"
HEADERS = {"origin": ORIGIN, "x-egx-session": "tok"}


def _client(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    return TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN), st


@pytest.mark.invariant
def test_shorting_decimal_cash_flow_borrow_dividend_and_long_only_parity():
    long_only = SH.shipped_shorting_profiles()[SH.DEFAULT_SHORTING_PROFILE]
    assert long_only.enabled is False

    # Construct an explicit hypothetical profile with zero locate fee and 365 bps/yr borrow (= 0.0001/day -> exact Decimal)
    prof = SH.ShortingProfile.from_dict(
        {
            "profile_id": "short-math-test",
            "label": "HYPOTHETICAL COMPETITION: exact daily borrow check",
            "enabled": True,
            "basis": SH.HYPOTHETICAL_BASIS,
            "effective_from": "2026-11-01",
            "annual_borrow_bps": "365",
            "short_rebate_bps_annual": "0",
            "locate_fee_egp": "25",
            "initial_cash_margin_pct": "50",
            "maintenance_coverage_pct": "140",
            "cure_days": 2,
            "max_short_exposure_pct": "50",
            "max_single_position_pct": "50",
            "uptick_rule_required": True,
            "dividend_in_lieu_multiplier": "1",
            "eligible_strategies": ["pairs"],
        }
    )

    # Day 1 (Nov 2): Equity=100,000 -> open 20% short @ px=100 -> 200 shares, proceeds=20,000, margin=10,000, locate=25.
    # Day 2 (Nov 12, +10 days): px drops 100 -> 90, DPS = 2.00 on Nov 12.
    # Liability = 200 * 90 = 18,000.
    # Borrow fee for 10 days = 18,000 * 0.0365 * 10 / 365 = 18.00 EGP.
    # Dividend in lieu = 200 * 2 = 400.00 EGP.
    # Target 0 (full cover @ 90): Profit = 20,000 - 18,000 = +2,000 minus frictions (25 + 18 + 400 = 443) => final equity = 101,557.
    sessions = [
        {"session_date": "2026-11-02", "close_price": "100", "target_short_weight": "0.20"},
        {"session_date": "2026-11-12", "close_price": "90", "target_short_weight": "0", "dividend_per_share": "2"},
    ]
    res = SH.simulate_short_backtest(prof, strategy="pairs", sessions=sessions, initial_equity_egp="100000")
    assert res["evidence_status"] == SH.HYPOTHETICAL_BASIS
    assert res["real_market_execution_allowed"] is False
    assert Decimal(res["borrow_cost_egp"]) == Decimal("18")
    assert Decimal(res["locate_cost_egp"]) == Decimal("25")
    assert Decimal(res["dividend_in_lieu_egp"]) == Decimal("400")
    assert Decimal(res["final_equity_egp"]) == Decimal("101557")
    assert res["forced_covers"] == 0

    # Long-only disabled baseline over identical sessions remains completely flat at 100,000 EGP
    lo_res = SH.simulate_short_backtest(long_only, strategy="pairs", sessions=sessions, initial_equity_egp="100000")
    assert Decimal(lo_res["final_equity_egp"]) == Decimal("100000")
    assert lo_res["evidence_status"] == "LONG_ONLY_DISABLED"


@pytest.mark.invariant
def test_shorting_margin_call_forced_cover_for_cure_days_0_and_2():
    # Verify cure_days == 0 does NOT force cover when no margin call occurred, and DOES force cover immediately on unfunded call.
    p0 = SH.ShortingProfile.from_dict(
        {
            "profile_id": "short-cure0",
            "label": "HYPOTHETICAL: cure 0",
            "enabled": True,
            "basis": SH.HYPOTHETICAL_BASIS,
            "effective_from": "2026-11-01",
            "annual_borrow_bps": "0",
            "locate_fee_egp": "0",
            "initial_cash_margin_pct": "50",
            "maintenance_coverage_pct": "140",
            "cure_days": 0,
            "max_short_exposure_pct": "100",
            "max_single_position_pct": "100",
            "eligible_strategies": ["pairs"],
        }
    )
    calm_sessions = [
        {"session_date": "2026-11-02", "close_price": "100", "target_short_weight": "0.50"},
        {"session_date": "2026-11-03", "close_price": "100", "target_short_weight": "0.50"},
    ]
    calm_res = SH.simulate_short_backtest(p0, strategy="pairs", sessions=calm_sessions, initial_equity_egp="100000")
    assert calm_res["forced_covers"] == 0 and calm_res["margin_calls"] == 0

    # Now open 90% short @ 100: cash remaining after 50% margin = 100,000 - 45,000 = 55,000. Proceeds=90,000, margin=45,000, coll=135,000.
    # Day 2 jumps to 200 -> liability=180,000 -> coverage = 135/180 = 75% < 140%. Required = 270,000 -> deficit = 135,000 > cash(55,000).
    # Unfunded call with cure_days == 0 forces cover immediately!
    spike_sessions = [
        {"session_date": "2026-11-02", "close_price": "100", "target_short_weight": "0.90"},
        {"session_date": "2026-11-03", "close_price": "200", "target_short_weight": "0.90"},
    ]
    spike_res = SH.simulate_short_backtest(p0, strategy="pairs", sessions=spike_sessions, initial_equity_egp="100000")
    assert spike_res["margin_calls"] == 1
    assert spike_res["forced_covers"] == 1
    assert Decimal(spike_res["final_equity_egp"]) == Decimal("10000")  # lost 90k short move on 100k equity

    # Check cure_days == 2: Day 2 unwinds down to 45 shares leaving 12,250 cash; Day 3 jump to 600 makes
    # required collateral (40,500 - 6,750 = 33,750) exceed cash -> 2nd consecutive unfunded call -> forced cover.
    p2 = SH.ShortingProfile.from_dict({**p0.describe(), "profile_id": "short-cure2", "cure_days": 2})
    three_days = [
        {"session_date": "2026-11-02", "close_price": "100", "target_short_weight": "0.90"},
        {"session_date": "2026-11-03", "close_price": "200", "target_short_weight": "0.90"},
        {"session_date": "2026-11-04", "close_price": "600", "target_short_weight": "0.90"},
    ]
    res2 = SH.simulate_short_backtest(p2, strategy="pairs", sessions=three_days, initial_equity_egp="100000")
    assert res2["margin_calls"] == 2
    assert res2["forced_covers"] == 1


def test_shorting_fail_closed_gates_real_market_borrow_strategy_and_uptick():
    comp = SH.shipped_shorting_profiles()["short-competition-fra155"]
    with pytest.raises(SH.ShortingRefused, match="UNVERIFIED_EGX_SHORT_RULES"):
        SH.simulate_short_backtest(
            comp,
            strategy="pairs",
            sessions=[{"session_date": "2026-11-02", "close_price": "10", "target_short_weight": "0.1"}],
            mode="real",
        )
    with pytest.raises(SH.ShortingRefused, match="MISSING_BORROW_ASSUMPTION"):
        SH.ShortingProfile.from_dict(
            {
                "profile_id": "home-short-free",
                "label": "Missing borrow",
                "enabled": True,
                "effective_from": "2026-11-01",
                "annual_borrow_bps": None,
                "eligible_strategies": ["pairs"],
            }
        )
    with pytest.raises(SH.ShortingRefused, match="INELIGIBLE_STRATEGY"):
        SH.simulate_short_backtest(
            comp,
            strategy="long_only_momentum",
            sessions=[{"session_date": "2026-11-02", "close_price": "10", "target_short_weight": "0.1"}],
        )
    # Uptick block prevents opening short on downtick
    uptick_res = SH.simulate_short_backtest(
        comp,
        strategy="pairs",
        sessions=[{"session_date": "2026-11-02", "close_price": "10", "target_short_weight": "0.1", "prior_tick_up": False}],
    )
    assert uptick_res["uptick_blocks"] == 1
    assert Decimal(uptick_res["ledger"][0]["short_shares"]) == Decimal("0")


def test_shorting_api_roundtrip_and_compare_is_read_only_to_db(tmp_path):
    c, st = _client(tmp_path)
    c.get("/api/v1/session")
    r_list = c.get("/api/v1/engine-settings/shorting-profiles")
    assert r_list.status_code == 200
    d_list = r_list.json()["data"]
    assert d_list["default_profile"] == SH.DEFAULT_SHORTING_PROFILE
    assert d_list["real_market_blocked"] is True
    assert "shorting-profile-save" in WRITE_ACTIONS

    body = {
        "profile_id": "home-short-comp1",
        "label": "Comp short test",
        "enabled": True,
        "effective_from": "2026-11-01",
        "annual_borrow_bps": "350",
        "locate_fee_egp": "15",
        "initial_cash_margin_pct": "50",
        "maintenance_coverage_pct": "140",
        "cure_days": 2,
        "max_short_exposure_pct": "25",
        "max_single_position_pct": "10",
        "uptick_rule_required": True,
        "dividend_in_lieu_multiplier": "1",
        "eligible_strategies": ["pairs", "factors"],
    }
    assert c.post("/api/v1/actions/shorting-profile-save", json=body).status_code == 403
    r_save = c.post("/api/v1/actions/shorting-profile-save", json=body, headers=HEADERS)
    assert r_save.status_code == 200 and r_save.json()["data"]["ok"] is True

    # Compare endpoint requires valid origin/session and writes nothing new to SQLite
    db_before = hashlib.sha256(st.db_path.read_bytes()).hexdigest()
    r_cmp = c.post(
        "/api/v1/research/short-compare",
        json={
            "profile_id": "home-short-comp1",
            "strategy": "pairs",
            "initial_equity_egp": "100000",
            "sessions": [
                {"session_date": "2026-11-02", "close_price": "100", "target_short_weight": "0.25"},
                {"session_date": "2026-11-12", "close_price": "90", "target_short_weight": "0"},
            ],
        },
        headers=HEADERS,
    )
    assert r_cmp.status_code == 200
    cmp_data = r_cmp.json()["data"]
    assert cmp_data["evidence_status"] == SH.HYPOTHETICAL_BASIS
    assert cmp_data["real_market_execution_allowed"] is False
    assert cmp_data["short_enabled"]["net_return"] > cmp_data["long_only"]["net_return"]
    assert hashlib.sha256(st.db_path.read_bytes()).hexdigest() == db_before

    # Invalid strategy on compare returns HTTP 400 cleanly
    bad_cmp = c.post(
        "/api/v1/research/short-compare",
        json={
            "profile_id": "home-short-comp1",
            "strategy": "long_only",
            "sessions": [
                {"session_date": "2026-11-02", "close_price": "100"},
                {"session_date": "2026-11-03", "close_price": "100"},
            ],
        },
        headers=HEADERS,
    )
    assert bad_cmp.status_code == 400
