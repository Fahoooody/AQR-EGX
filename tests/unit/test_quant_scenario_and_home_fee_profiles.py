"""Editable engine settings in quant panel simulators: shipped SCENARIO and home-* profiles (T-091)."""
from __future__ import annotations

from dataclasses import fields
from datetime import datetime, timezone

import pytest
from starlette.testclient import TestClient

from egxlab.api.app import create_app
from egxlab.api.quant_view import COST_HELP
from egxlab.api.service import ReadService
from egxlab.config import load_settings
from egxlab.execution import fees as F
from egxlab.execution.definition import cost_identity
from egxlab.ops import demo
from egxlab.quant import montecarlo as MC
from egxlab.quant import pairs as PA
from egxlab.quant import workbench as W
from egxlab.quant.costs import CostAssumptions, CostRefused
from egxlab.quant.panel import synthetic_panel


def test_cost_assumptions_fields_and_scenario_order_fee_preserve_scalar_refusal():
    # Crucial UI invariant: quant_view builds schema from dataclasses.fields(CostAssumptions)
    assert {f.name for f in fields(CostAssumptions)} <= set(COST_HELP)

    # Scalar .fee_per_order still refuses proportional scenarios (test_fee_scenario_profiles invariant)
    pct = CostAssumptions(fee_profile="scenario-pct-1.1")
    with pytest.raises(CostRefused):
        _ = pct.fee_per_order

    assert pct.supports_quant_panel() is True
    assert pct.order_fee(10_000.0) == pytest.approx(110.0)
    assert pct.order_cost(10_000.0)["fee"] == pytest.approx(110.0)
    assert pct.cost_identity()["identity"] == cost_identity("scenario-pct-1.1")

    rb = CostAssumptions(fee_profile="rulebook")
    assert rb.supports_quant_panel() is False
    with pytest.raises(CostRefused):
        rb.order_fee(10_000.0)


def test_montecarlo_and_pairs_price_shipped_scenario_profiles():
    panel = synthetic_panel(seed=21, n_assets=6, n_sessions=1000, pairs=2, pair_half_life=5.0, corr=0.2, vol_ann=0.3)
    p = W.validate_params(MC.SPEC, {"n_paths": 100, "horizon": 20, "rebalance": "periodic",
                                    "rebalance_every": 5, "initial_value": 100_000.0})
    res_flat = MC.run(panel, p, 42, CostAssumptions(fee_profile="owner-flat-egp2", spread_bps=0.0, slippage_bps=0.0))
    res_pct = MC.run(panel, p, 42, CostAssumptions(fee_profile="scenario-pct-1.1", spread_bps=0.0, slippage_bps=0.0))
    # 1.1% fee per rebalance trade drains much more wealth than EGP 2 flat per rebalance order
    assert res_pct.summary["rebalance_costs_mean"] > res_flat.summary["rebalance_costs_mean"]
    assert res_pct.summary["terminal_return_p50"] < res_flat.summary["terminal_return_p50"]

    pair_res = PA.run(
        panel,
        W.validate_params(PA.SPEC, {"max_pairs": 2}),
        0,
        CostAssumptions(fee_profile="scenario-pct-1.1", spread_bps=5, slippage_bps=5,
                        borrow_bps_annual=800, cash_rate_annual=0.10),
    )
    trades = pair_res.artifacts["trades"]
    assert pair_res.summary["n_orders"] > 0
    assert pair_res.summary["fees_total"] == pytest.approx(0.011 * float(trades["notional"].sum()), rel=1e-9)


def test_home_fee_profile_works_in_workbench_and_quant_api_and_fee_profiles(tmp_path):
    st = load_settings(home=tmp_path / "home", mode="demo")
    s = demo.build(st, fresh=True)
    try:
        F.save_user_fee_profile(
            s,
            {
                "profile_id": "home-t091-broker",
                "label": "SCENARIO: T-091 Custom Tier",
                "currency": "EGP",
                "fixed_per_order": "5",
                "buy_rate": "0.005",
                "sell_rate": "0.005",
                "min_per_order": "15",
                "max_per_order": "200",
                "effective_from": "2026-01-01",
            },
            saved_at=datetime(2026, 11, 15, 8, 0, tzinfo=timezone.utc),
        )
        expected_ident = cost_identity("home-t091-broker", store=s)

        # Direct CostAssumptions with store resolves tiered formula: max(5 + 0.005*N, 15) capped at 200
        ca = CostAssumptions.from_params({"fee_profile": "home-t091-broker"}, store=s)
        assert ca.supports_quant_panel() is True
        assert ca.order_fee(500.0) == pytest.approx(15.0)
        assert ca.order_fee(10_000.0) == pytest.approx(55.0)
        assert ca.order_fee(100_000.0) == pytest.approx(200.0)
        assert ca.cost_identity()["identity"] == expected_ident
        desc = ca.describe()
        assert desc["cost_identity"] == expected_ident

        # Workbench run binds store cleanly into stored experiment costs
        rec, new = W.run_experiment(
            W.QuantHome(tmp_path / "qhome"),
            "montecarlo",
            panel_spec={"kind": "synthetic", "seed": 5, "n_assets": 3, "n_sessions": 120},
            params={"n_paths": 100, "horizon": 15, "rebalance_every": 5, "initial_value": 100_000.0},
            costs={"fee_profile": "home-t091-broker", "spread_bps": 0.0, "slippage_bps": 0.0},
            seed=11,
            store=s,
        )
        assert new is True and rec.status == "SUCCEEDED"
        assert rec.costs["fee_profile"] == "home-t091-broker"
        assert rec.costs["cost_identity"] == expected_ident
    finally:
        s.close()

    # Quant API executes quant-run with home-* fee profile and persists cost_identity
    port = 8799
    origin = f"http://127.0.0.1:{port}"
    client = TestClient(create_app(st, port=port, token="tok-t091"), base_url=origin)
    resp = client.post(
        "/api/v1/actions/quant-run",
        headers={"origin": origin, "x-egx-session": "tok-t091"},
        json={
            "engine": "montecarlo",
            "panel": {"kind": "synthetic", "seed": 5, "n_assets": 3, "n_sessions": 120},
            "params": {"n_paths": 100, "horizon": 15, "rebalance_every": 5, "initial_value": 100_000.0},
            "costs": {"fee_profile": "home-t091-broker", "spread_bps": 5.0, "slippage_bps": 2.0, "cash_rate_annual": 0.2},
            "seed": 19,
            "confirm": "RESEARCH_ONLY",
        },
    )
    assert resp.status_code == 200, resp.text
    run_data = resp.json()["data"]
    assert run_data["ok"] is True and run_data["status"] == "SUCCEEDED", run_data
    det = client.get(f"/api/v1/quant/experiments/{run_data['experiment_id']}").json()["data"]
    assert det["experiment"]["costs"]["fee_profile"] == "home-t091-broker"
    assert det["experiment"]["costs"]["cost_identity"] == expected_ident

    # ReadService.fee_profiles advertises quant_panel support for both scenario-* and home-*
    fp_env = ReadService(st).fee_profiles()
    by_id = {r.profile_id: r for r in fp_env.data.profiles}
    assert by_id["scenario-pct-1.1"].usable_in["quant_panel"].supported is True
    assert by_id["home-t091-broker"].usable_in["quant_panel"].supported is True
    assert by_id["rulebook"].usable_in["quant_panel"].supported is False
