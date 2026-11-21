"""Unit and financial invariant tests for T-100 execution scenario profiles, API routes, and Quant binding."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from starlette.testclient import TestClient

from egxlab.api.app import WRITE_ACTIONS, create_app
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.execution import scenarios as ES
from egxlab.quant import workbench as W
from egxlab.quant.experiments import QuantHome

PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"
HEADERS = {"origin": ORIGIN, "x-egx-session": "tok"}


def _client(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    return TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN), st


@pytest.mark.invariant
def test_execution_profile_decimal_cost_and_effective_date_rules():
    # Hand-calculated: half_spread=10 + slippage=5 + linear(20 * 0.25 = 5) + sqrt(100 * sqrt(0.25)=50) = 70 bps
    prof = ES.ExecutionProfile.from_dict(
        {
            "profile_id": "exec-test-math",
            "label": "SCENARIO: math invariant",
            "basis": "SCENARIO",
            "effective_from": "2026-06-01",
            "fee_profile": "owner-flat-egp2",
            "half_spread_bps": "10",
            "slippage_bps": "5",
            "linear_impact_bps": "20",
            "impact_bps_at_full_volume": "100",
            "cash_reserve_pct": "7.5",
            "min_trade_egp": "500",
            "settlement_days": 2,
        }
    )
    assert prof.estimate_trade_cost_bps("0.25") == Decimal("70")
    assert prof.estimate_trade_cost_bps("0") == Decimal("15")
    assert prof.estimate_trade_cost_bps("1") == Decimal("135")

    ok_before, why_before = prof.check_tradable(notional_egp="1000", as_of=date(2026, 5, 31))
    assert not ok_before and "EXECUTION_SCENARIO_NOT_EFFECTIVE" in (why_before or "")

    ok_small, why_small = prof.check_tradable(notional_egp="499.99", as_of=date(2026, 6, 1))
    assert not ok_small and "BELOW_MIN_TRADE_EGP" in (why_small or "")

    ok_pass, why_pass = prof.check_tradable(notional_egp="500.00", as_of=date(2026, 6, 1))
    assert ok_pass and why_pass is None


def test_execution_profile_refuses_verified_basis_and_missing_store(tmp_path):
    with pytest.raises(ES.ExecutionScenarioError):
        ES.ExecutionProfile.from_dict(
            {
                "profile_id": "home-exec-bad",
                "label": "Claimed verified",
                "basis": "VERIFIED",
                "effective_from": "2026-01-01",
            }
        )
    with pytest.raises(ES.ExecutionScenarioError):
        ES.get_execution_profile("home-exec-blue", store=None)


def test_home_execution_profile_api_roundtrip_and_versioning(tmp_path):
    c, st = _client(tmp_path)
    c.get("/api/v1/session")
    before = hashlib.sha256(st.db_path.read_bytes()).hexdigest() if st.db_path.exists() else None
    r_list = c.get("/api/v1/engine-settings/execution-profiles")
    assert r_list.status_code == 200
    after = hashlib.sha256(st.db_path.read_bytes()).hexdigest() if st.db_path.exists() else None
    assert before == after
    assert "execution-profile-save" in WRITE_ACTIONS

    shipped = {row["profile_id"]: row for row in r_list.json()["data"]["profiles"]}
    assert {"exec-baseline-zero", "exec-liquid-bluechip", "exec-stressed-illiquid"} <= set(shipped)
    assert all(row["source"] == "shipped" for row in shipped.values())

    body = {
        "profile_id": "home-exec-bluechip",
        "label": "Blue-chip scenario",
        "basis": "SCENARIO",
        "effective_from": "2026-11-01",
        "fee_profile": "owner-flat-egp2",
        "half_spread_bps": "12.5",
        "slippage_bps": "7.5",
        "impact_bps_at_full_volume": "30",
        "linear_impact_bps": "10",
        "cash_reserve_pct": "5",
        "min_trade_egp": "1000",
        "settlement_days": 2,
    }
    assert c.post("/api/v1/actions/execution-profile-save", json=body).status_code == 403
    assert c.post(
        "/api/v1/actions/execution-profile-save",
        json=body,
        headers={"origin": ORIGIN, "x-egx-session": "bad"},
    ).status_code == 403

    r1 = c.post("/api/v1/actions/execution-profile-save", json=body, headers=HEADERS)
    assert r1.status_code == 200 and r1.json()["data"]["ok"] is True
    assert "version 1" in r1.json()["data"]["message"]

    # Idempotent retry adds no version
    r1_dup = c.post("/api/v1/actions/execution-profile-save", json=body, headers=HEADERS)
    assert r1_dup.status_code == 200 and r1_dup.json()["data"]["ok"] is True
    assert "Already saved" in r1_dup.json()["data"]["message"]

    rows_v1 = {r["profile_id"]: r for r in c.get("/api/v1/engine-settings/execution-profiles").json()["data"]["profiles"]}
    assert rows_v1["home-exec-bluechip"]["versions"] == 1
    ident_v1 = rows_v1["home-exec-bluechip"]["identity"]

    r2 = c.post(
        "/api/v1/actions/execution-profile-save",
        json={**body, "slippage_bps": "9"},
        headers=HEADERS,
    )
    assert r2.status_code == 200 and "version 2" in r2.json()["data"]["message"]
    rows_v2 = {r["profile_id"]: r for r in c.get("/api/v1/engine-settings/execution-profiles").json()["data"]["profiles"]}
    assert rows_v2["home-exec-bluechip"]["versions"] == 2
    assert rows_v2["home-exec-bluechip"]["identity"] != ident_v1
    assert rows_v2["home-exec-bluechip"]["slippage_bps"] == "9"

    # Invalid id / reserve >= 100 refused cleanly without saving
    bad = c.post(
        "/api/v1/actions/execution-profile-save",
        json={**body, "profile_id": "exec-cannot-overwrite"},
        headers=HEADERS,
    )
    assert bad.status_code == 200 and bad.json()["data"]["ok"] is False


def test_quant_workbench_pins_execution_scenario_versions(tmp_path):
    st = load_settings(None, home=tmp_path / "home", mode="demo")
    with Store.open(st.db_path) as s:
        rec1, new1 = ES.save_user_execution_profile(
            s,
            {
                "profile_id": "home-exec-qbind",
                "label": "Quant bound scenario",
                "basis": "SCENARIO",
                "effective_from": "2026-01-01",
                "fee_profile": "owner-flat-egp2",
                "half_spread_bps": "15",
                "slippage_bps": "10",
                "impact_bps_at_full_volume": "20",
                "linear_impact_bps": "5",
                "cash_reserve_pct": "5",
                "min_trade_egp": "500",
                "settlement_days": 2,
            },
            saved_at=datetime(2026, 11, 19, 10, 0, tzinfo=timezone.utc),
        )
        assert new1 is True and rec1.version == 1

    qh = QuantHome(tmp_path / "quant")
    panel_spec = {"kind": "synthetic", "seed": 11, "n_assets": 4, "n_sessions": 300, "drift_ann": 0.0005, "vol_ann": 0.015}
    with Store.open_readonly(st.db_path) as ro:
        exp1, is_new1 = W.run_experiment(
            qh,
            "momentum",
            panel_spec=panel_spec,
            params={"lookback": 10},
            seed=7,
            costs={"execution_profile": "home-exec-qbind"},
            store=ro,
        )
    assert exp1.status == "SUCCEEDED" and is_new1 is True
    assert exp1.costs is not None
    assert exp1.costs["spread_bps"] == 15.0
    assert exp1.costs["slippage_bps"] == 10.0
    assert exp1.costs["execution_scenario"]["version"] == "1"
    ident1 = exp1.costs["execution_scenario"]["identity"]

    # Update profile -> v2 produces a new experiment identity and never mutates v1
    with Store.open(st.db_path) as s:
        rec2, new2 = ES.save_user_execution_profile(
            s,
            {
                "profile_id": "home-exec-qbind",
                "label": "Quant bound scenario",
                "basis": "SCENARIO",
                "effective_from": "2026-01-01",
                "fee_profile": "owner-flat-egp2",
                "half_spread_bps": "25",
                "slippage_bps": "10",
                "impact_bps_at_full_volume": "20",
                "linear_impact_bps": "5",
                "cash_reserve_pct": "5",
                "min_trade_egp": "500",
                "settlement_days": 2,
            },
            saved_at=datetime(2026, 11, 19, 10, 5, tzinfo=timezone.utc),
        )
        assert new2 is True and rec2.version == 2

    with Store.open_readonly(st.db_path) as ro:
        exp2, is_new2 = W.run_experiment(
            qh,
            "momentum",
            panel_spec=panel_spec,
            params={"lookback": 10},
            seed=7,
            costs={"execution_profile": "home-exec-qbind"},
            store=ro,
        )
    assert exp2.status == "SUCCEEDED" and is_new2 is True
    assert exp2.experiment_id != exp1.experiment_id
    assert exp2.costs["execution_scenario"]["identity"] != ident1
    assert qh.get(exp1.experiment_id).costs["execution_scenario"]["version"] == "1"

    # Explicit scalar override preserves both the pinned scenario identity and the exact overrides map
    with Store.open_readonly(st.db_path) as ro:
        exp3, _ = W.run_experiment(
            qh,
            "momentum",
            panel_spec=panel_spec,
            params={"lookback": 10},
            seed=7,
            costs={"execution_profile": "home-exec-qbind", "spread_bps": 40},
            store=ro,
        )
    assert exp3.status == "SUCCEEDED"
    assert exp3.costs["spread_bps"] == 40
    assert exp3.costs["execution_scenario"]["overrides"] == {"spread_bps": 40}

    # Passing scalars that match the scenario itself must not record spurious overrides
    with Store.open_readonly(st.db_path) as ro:
        exp4, is_new4 = W.run_experiment(
            qh,
            "momentum",
            panel_spec=panel_spec,
            params={"lookback": 10},
            seed=7,
            costs={"execution_profile": "home-exec-qbind", "spread_bps": 25, "slippage_bps": 10},
            store=ro,
        )
    assert exp4.status == "SUCCEEDED" and is_new4 is False
    assert exp4.experiment_id == exp2.experiment_id
    assert "overrides" not in exp4.costs["execution_scenario"]

