from __future__ import annotations

import json
import sqlite3
import warnings
from pathlib import Path

import pytest

from egxlab.agents.hydrogen import HydrogenUpstreamError
from egxlab.api import enrichment_view as EV
from egxlab.api.quant_view import QuantService
from egxlab.config import load_settings
from egxlab.ops import demo

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8798
ORIGIN = f"http://127.0.0.1:{PORT}"
SECRET_SAMPLE = "AIzaSyFAKE_TEST_KEY_SHOULD_NEVER_LEAK"


def _make_demo_client(tmp_path: Path, token: str = "tok-hg"):
    home = tmp_path / "demo_home"
    st = load_settings(None, home=home, mode="demo")
    with demo.build(st) as store:
        demo.replay(store, st, 2)
    app = create_app(st, port=PORT, token=token)
    return TestClient(app, base_url=ORIGIN), app, st


def _headers(token: str = "tok-hg") -> dict[str, str]:
    return {"origin": ORIGIN, "x-egx-session": token}


def test_hydrogen_status_csrf_and_local_command_fallback(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    client, _app, _st = _make_demo_client(tmp_path)

    st_res = client.get("/api/v1/agent/status")
    assert st_res.status_code == 200
    st_data = st_res.json()["data"]
    assert st_data["agent_name"] == "Hydrogen"
    assert st_data["model"] == "gemini-4-hydrogen"
    assert st_data["mode"] == "local_command"
    assert st_data["gemini_configured"] is False
    assert len(st_data["tools"]) >= 14

    # CSRF enforced on chat/reset
    assert client.post("/api/v1/agent/chat", json={"message": "system status"}).status_code == 403
    assert client.post("/api/v1/agent/reset", json={}).status_code == 403

    # Local fallback executes system status, navigate, theme switch, and quant engine list
    res = client.post(
        "/api/v1/agent/chat",
        json={"message": "open research and switch to light theme and show system status"},
        headers=_headers(),
    )
    assert res.status_code == 200
    out = res.json()["data"]
    assert out["mode"] == "local_command"
    assert out["model"] == "gemini-4-hydrogen"
    assert any(a["kind"] == "set_theme" and a["params"]["theme"] == "light" for a in out["ui_actions"])
    assert any(a["kind"] == "navigate" and a["params"]["view"] == "research" for a in out["ui_actions"])
    assert any(t["tool"] == "get_system_status" and t["ok"] for t in out["tool_traces"])

    rst = client.post("/api/v1/agent/reset", json={"session_id": out["session_id"]}, headers=_headers())
    assert rst.status_code == 200
    assert rst.json()["data"]["ok"] is True
    assert rst.json()["data"]["session_id"] != out["session_id"]


def test_hydrogen_gemini_interactions_multiturn_tool_loop_and_no_key_leak(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", SECRET_SAMPLE)
    monkeypatch.setenv("EGXLAB_HYDROGEN_STORE_INTERACTIONS", "1")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    client, app, _st = _make_demo_client(tmp_path)

    st_data = client.get("/api/v1/agent/status").json()["data"]
    assert st_data["mode"] == "gemini"
    assert st_data["gemini_configured"] is True
    assert st_data["key_source"] == "GEMINI_API_KEY"
    assert SECRET_SAMPLE not in client.get("/api/v1/agent/status").text

    seen_payloads: list[dict] = []

    def fake_post(payload: dict, api_key: str) -> dict:
        assert api_key == SECRET_SAMPLE
        seen_payloads.append(payload)
        if len(seen_payloads) == 1:
            return {
                "id": "int_turn_1",
                "steps": [
                    {"type": "function_call", "id": "call_1", "name": "list_quant_engines", "arguments": {}},
                    {
                        "type": "function_call",
                        "id": "call_2",
                        "name": "navigate_app",
                        "arguments": {"view": "research", "anchor": "rs-quant"},
                    },
                ],
            }
        return {
            "id": "int_turn_2",
            "steps": [
                {
                    "type": "model_output",
                    "content": [{"type": "text", "text": "Listed quant engines and opened Research (#rs-quant)."}],
                }
            ],
        }

    app.state.hydrogen._http_post = fake_post
    res = client.post(
        "/api/v1/agent/chat",
        json={"message": "List quant engines and open research", "ui_context": {"view": "home"}},
        headers=_headers(),
    )
    assert res.status_code == 200
    assert SECRET_SAMPLE not in res.text
    out = res.json()["data"]
    assert out["mode"] == "gemini"
    assert out["interaction_id"] == "int_turn_2"
    assert out["reply"] == "Listed quant engines and opened Research (#rs-quant)."
    assert [t["tool"] for t in out["tool_traces"]] == ["list_quant_engines", "navigate_app"]
    assert all(t["ok"] for t in out["tool_traces"])
    assert out["ui_actions"][0]["kind"] == "navigate"
    assert out["ui_actions"][0]["params"]["anchor"] == "rs-quant"

    assert len(seen_payloads) == 2
    assert seen_payloads[0]["model"] == "gemini-4-hydrogen"
    assert seen_payloads[1]["previous_interaction_id"] == "int_turn_1"
    assert seen_payloads[1]["tools"] == seen_payloads[0]["tools"]
    assert [s["call_id"] for s in seen_payloads[1]["input"]] == ["call_1", "call_2"]
    assert all(s["type"] == "function_result" and s["is_error"] is False for s in seen_payloads[1]["input"])


def test_hydrogen_collection_guardrails_refuse_demo_and_unconfirmed_live_quota(tmp_path):
    # Demo mode refuses all live collection calls
    client_demo, app_demo, _ = _make_demo_client(tmp_path)
    out_demo, ok_demo, _ = app_demo.state.hydrogen._invoke_tool(
        "run_data_collection",
        {"target": "macro_refresh", "dry_run": False},
        type("Ctx", (), {"allow_live_quota": True, "ui_actions": []})(),
    )
    assert ok_demo is False
    assert "disabled in demo mode" in out_demo["message"]
    assert client_demo.get("/api/v1/agent/status").json()["data"]["app_mode"] == "demo"

    # Real mode refuses live quota collection unless confirm_live_quota=True AND dry_run=False
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    st_real = load_settings(None, home=real_home, mode="real")
    app_real = create_app(st_real, port=PORT + 1, token="tok-real")
    hg_real = app_real.state.hydrogen

    ctx_unconfirmed = type("Ctx", (), {"allow_live_quota": False, "ui_actions": []})()
    out_dry, ok_dry, _ = hg_real._invoke_tool(
        "run_data_collection", {"target": "disclosures_catchup", "dry_run": True}, ctx_unconfirmed
    )
    assert ok_dry is True and out_dry["dry_run"] is True

    out_refused, ok_refused, _ = hg_real._invoke_tool(
        "run_data_collection", {"target": "eodhd_capture", "dry_run": False}, ctx_unconfirmed
    )
    assert ok_refused is False
    assert "Allow live quota collection" in out_refused["message"]


def test_disclosure_tag_cache_copies_and_quant_code_revision_forwarded(tmp_path, monkeypatch):
    # 1. _cached_disclosure_tags returns isolated copies and detects file updates cleanly
    db = tmp_path / "disc.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE recovery_sighting (code TEXT, source_published_raw TEXT, heading_en TEXT, "
            "heading_ar TEXT, captured_at TEXT)"
        )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES ('101', '2026-11-29 10:00', 'Board Dividend', "
            "'توزيع أرباح', '2026-11-29T10:00:00Z')"
        )
        conn.commit()

    EV._DISCLOSURE_TAG_CACHE.clear()
    first = EV._cached_disclosure_tags(db)
    assert first["total_sightings"] == 1
    first["counts_by_primary_tag"]["MUTATED"] = 999
    first["recent_samples"].clear()

    second = EV._cached_disclosure_tags(db)
    assert "MUTATED" not in second["counts_by_primary_tag"]
    assert len(second["recent_samples"]) == 1

    # 2. QuantService.save_preset and run_study forward BUILD_COMMIT
    q_home = tmp_path / "q_demo"
    st = load_settings(None, home=q_home, mode="demo")
    with demo.build(st) as store:
        demo.replay(store, st, 2)
    qs = QuantService(st, None)

    fake_root = tmp_path / "fake_root"
    fake_root.mkdir()
    (fake_root / "BUILD_COMMIT").write_text("deadbeef42\n", encoding="utf-8")
    monkeypatch.setattr("egxlab.api.quant_view.ROOT", fake_root)

    from egxlab.api import contracts as A
    from egxlab.quant.study import QuantPreset, QuantStudy

    saved = qs.save_preset(
        A.QuantPresetIn(
            name="Test rev preset",
            panel={"kind": "synthetic", "seed": 5, "n_assets": 4, "n_sessions": 150},
            members=[{
                "engine": "momentum",
                "label": "mom",
                "params": {"mode": "signal_study", "lookback": 20, "horizon": 5},
            }],
            confirm="RESEARCH_ONLY",
        )
    )
    assert saved.ok is True and saved.preset_id, saved.message
    preset_obj = qs.home.get_kind(QuantPreset, saved.preset_id)
    assert preset_obj is not None and preset_obj.code_revision == "deadbeef42"

    studied = qs.run_study(A.QuantStudyIn(preset_id=saved.preset_id, confirm="RESEARCH_ONLY"))
    assert studied.ok is True and studied.study_id, studied.message
    study_obj = qs.home.get_kind(QuantStudy, studied.study_id)
    assert study_obj is not None and study_obj.code_revision == "deadbeef42"


def test_hydrogen_all_fixed_tools_and_quant_run_against_real_schemas(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    # Real-mode home + realistic market, macro, disclosure, and reconciliation fixtures
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    mkt_home = tmp_path / "market_home"
    (mkt_home / "history").mkdir(parents=True)
    hist_doc = {
        "isin": "EGS60121C018",
        "source": "egx",
        "price_basis": "UNKNOWN",
        "points": [
            {"session": "2026-11-26", "close": 50.0, "volume": 10000},
            {"session": "2026-11-29", "close": 51.25, "volume": 12500},
        ],
    }
    hist_bytes = json.dumps(hist_doc).encode("utf-8")
    import hashlib

    series_id = hashlib.sha256(hist_bytes).hexdigest()
    (mkt_home / "history" / f"{series_id}.json").write_bytes(hist_bytes)
    snap = {
        "schema": "aqr.market.snapshot/1",
        "built_at_utc": "2026-11-29T10:00:00+00:00",
        "published_at_utc": "2026-11-29T10:01:00+00:00",
        "outcome": {"state": "PARTIAL", "publishable": True, "exit_code": 2, "reasons": []},
        "collection": [],
        "securities": [
            {
                "isin": "EGS60121C018",
                "name_en": "CIB",
                "name_ar": "التجاري الدولي",
                "instrument_type": "EQUITY",
                "instrument_type_basis": "EGX",
                "provider_tickers": {"egx": "COMI.CA"},
                "history": {"available": True, "n_rows": 2, "series_id": series_id},
            }
        ],
    }
    (mkt_home / "market_snapshot_20261129T100100Z.json").write_text(json.dumps(snap), encoding="utf-8")

    macro_home = tmp_path / "macro_home"
    macro_home.mkdir()
    with sqlite3.connect(macro_home / "egypt_macro.sqlite") as conn:
        conn.execute(
            "CREATE TABLE macro_observations (id INTEGER PRIMARY KEY, source TEXT, source_tier TEXT, indicator TEXT, "
            "indicator_name TEXT, country_or_pair TEXT, source_period TEXT, value_decimal TEXT, "
            "unit TEXT, recorded_at_utc TEXT, available_at_utc TEXT, raw_sha256 TEXT)"
        )
        conn.execute(
            "INSERT INTO macro_observations VALUES (1, 'OPEN_ER_API_V6', 'SECONDARY', 'FX_USD_EGP', "
            "'USD/EGP', 'USD/EGP', '2026-11-29', '49.50', 'EGP', '2026-11-29T10:00:00Z', "
            "'2026-11-29T10:00:00Z', 'abc')"
        )
        conn.commit()

    disc_home = tmp_path / "disc_home"
    disc_home.mkdir()
    with sqlite3.connect(disc_home / "disclosure_recovery.sqlite") as conn:
        conn.execute(
            "CREATE TABLE recovery_sighting (code TEXT, source_published_raw TEXT, heading_en TEXT, "
            "heading_ar TEXT, captured_at TEXT)"
        )
        conn.execute(
            "INSERT INTO recovery_sighting VALUES ('201', '2026-11-29 10:00', 'Earnings Release', "
            "'نتائج الأعمال', '2026-11-29T10:00:00Z')"
        )
        conn.commit()

    enrich_home = tmp_path / "enrich_home"
    enrich_home.mkdir()
    (enrich_home / "reconciliation_summary.json").write_text(
        json.dumps(
            {
                "status": "OK",
                "stocks_compared": 1,
                "totals_by_status": {"MATCH": 10, "PRICE_CONFLICT": 2},
                "stocks": [
                    {
                        "isin": "EGS60121C018",
                        "symbol": "COMI.CA",
                        "eodhd_symbol": "COMI.EGX",
                        "official_bars": 2,
                        "eodhd_bars": 2,
                        "total_dates": 2,
                        "counts": {"MATCH": 10, "PRICE_CONFLICT": 2},
                        "conflict_count": 2,
                        "sample_conflicts": [],
                        "load_errors": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    st_real = load_settings(None, home=real_home, mode="real")
    app_real = create_app(
        st_real,
        port=PORT + 2,
        token="tok-tools",
        market_home=mkt_home,
        macro_home=macro_home,
        disclosure_home=disc_home,
        enrichment_home=enrich_home,
    )
    hg = app_real.state.hydrogen
    ctx = type("Ctx", (), {"allow_live_quota": False, "ui_actions": []})()

    # 1. search_market_securities
    sec_out, ok1, _ = hg._invoke_tool("search_market_securities", {"query": "COMI"}, ctx)
    assert ok1 and sec_out["total"] == 1 and sec_out["items"][0]["ticker"] == "COMI.CA"

    # 2. get_security_card
    card_out, ok2, _ = hg._invoke_tool("get_security_card", {"isin": "EGS60121C018"}, ctx)
    assert ok2 and card_out["ticker"] == "COMI.CA" and card_out["history_rows"] == 2
    assert len(card_out["recent_closes"]) == 2 and card_out["recent_closes"][-1]["session"] == "2026-11-29"

    # 3. get_research_enrichment (all three sub-sections including reconciliation top_conflicts)
    EV._DISCLOSURE_TAG_CACHE.clear()
    enr_out, ok3, _ = hg._invoke_tool("get_research_enrichment", {"section": "all"}, ctx)
    assert ok3
    assert enr_out["macro"]["observation_count"] == 1
    assert enr_out["disclosures"]["total_sightings"] == 1
    assert enr_out["reconciliation"]["stocks_compared"] == 1
    assert enr_out["reconciliation"]["top_conflicts"][0]["symbol"] == "COMI.CA"

    # 4. get_collection_status
    col_out, ok4, _ = hg._invoke_tool("get_collection_status", {}, ctx)
    assert ok4 and col_out["state"] == "UNAVAILABLE"

    # 5. run_quant_experiment on synthetic panel (previously blocked by missing seed inside panel)
    q_out, ok5, _ = hg._invoke_tool(
        "run_quant_experiment",
        {
            "engine": "momentum",
            "panel_kind": "synthetic",
            "params": {"mode": "signal_study", "lookback": 20, "horizon": 5},
            "seed": 7,
        },
        ctx,
    )
    assert ok5 and q_out["status"] == "SUCCEEDED", q_out

    # 6. get_reports_and_overview + get_portfolio_and_ledger against populated demo home
    client_demo, app_demo, _ = _make_demo_client(tmp_path / "demo_tools")
    hg_demo = app_demo.state.hydrogen
    ov_out, ok6, _ = hg_demo._invoke_tool("get_reports_and_overview", {}, ctx)
    assert ok6 and ov_out["report_count"] >= 1 and "counts" in ov_out and "book" in ov_out

    port_out, ok7, _ = hg_demo._invoke_tool("get_portfolio_and_ledger", {}, ctx)
    assert ok7 and port_out["row_count"] >= 0 and port_out["latest_portfolio"] is not None

    # 7. Quick-command prompts in local fallback work cleanly without crashing
    for quick in ("Show enrichment & macro", "Collection catch-up status", "open EGS60121C018"):
        chat_res = TestClient(app_real, base_url=f"http://127.0.0.1:{PORT + 2}").post(
            "/api/v1/agent/chat",
            json={"message": quick},
            headers={"origin": f"http://127.0.0.1:{PORT + 2}", "x-egx-session": "tok-tools"},
        )
        assert chat_res.status_code == 200
        assert all(tr["ok"] for tr in chat_res.json()["data"]["tool_traces"]), quick

    assert client_demo is not None


def test_hydrogen_mid_loop_error_preserves_session_previous_interaction_id(tmp_path, monkeypatch):
    monkeypatch.setenv("EGXLAB_HYDROGEN_STORE_INTERACTIONS", "1")
    monkeypatch.setenv("GEMINI_API_KEY", SECRET_SAMPLE)
    client, app, _ = _make_demo_client(tmp_path / "miderr")
    turn_calls: list[dict] = []

    def flaky_post(payload: dict, _key: str) -> dict:
        turn_calls.append(payload)
        if len(turn_calls) == 1:
            return {
                "id": "int_good_1",
                "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Hello."}]}],
            }
        if len(turn_calls) == 2:
            # First leg returns a function_call with a new id, second leg raises upstream error
            return {
                "id": "int_broken_half_turn",
                "steps": [{"type": "function_call", "id": "c_err", "name": "get_system_status", "arguments": {}}],
            }
        if len(turn_calls) == 3:
            raise HydrogenUpstreamError("simulated 503 mid-loop")
        return {
            "id": "int_good_2",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Recovered cleanly."}]}],
        }

    app.state.hydrogen._http_post = flaky_post

    r1 = client.post("/api/v1/agent/chat", json={"message": "hi"}, headers=_headers()).json()["data"]
    sid = r1["session_id"]
    assert r1["interaction_id"] == "int_good_1"

    r2 = client.post("/api/v1/agent/chat", json={"message": "status", "session_id": sid}, headers=_headers()).json()["data"]
    assert r2["ok"] is False
    # Session must still point to int_good_1, NOT int_broken_half_turn
    assert r2["interaction_id"] == "int_good_1"

    r3 = client.post("/api/v1/agent/chat", json={"message": "try again", "session_id": sid}, headers=_headers()).json()["data"]
    assert r3["ok"] is True and turn_calls[3]["previous_interaction_id"] == "int_good_1"


def test_hydrogen_alpha_scanner_tool_and_privacy_gate(tmp_path, monkeypatch):
    from datetime import date, datetime, timezone
    from decimal import Decimal
    import pandas as pd
    from egxlab.agents.hydrogen import _ExecutionContext
    from egxlab.lakehouse.research_snapshot import build_research_snapshot
    from tests.unit.investor_lake import START, make_home

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD", raising=False)

    utc = timezone.utc
    lake = make_home(tmp_path / "lake", {"EG0001": [(10 + i, 5_000_000) for i in range(6)], "EG0002": [(20 + i, 4_000_000) for i in range(6)]})
    lake.append("securities", pd.DataFrame([
        {"source_id": "X", "isin": i, "ticker": t, "name": t, "first_trade_date": START, "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2025, 6, 1, tzinfo=utc), "observed_at": None}
        for i, t in (("EG0001", "AAA"), ("EG0002", "BBB"))
    ]), source_id="X", source_path="syn", source_sha256="s", recorded_at=datetime(2030, 1, 1, tzinfo=utc))
    lake.append("macro_series", pd.DataFrame([
        {"source_id": "X", "series_id": "EG.TBILL.YIELD.MONTHLY", "period_date": date(2024, 12, 1), "value": Decimal("0.365"), "unit": "u", "available_at": datetime(2024, 12, 31, tzinfo=utc), "observed_at": None},
        {"source_id": "X", "series_id": "EG.CPI.INDEX", "period_date": date(2024, 12, 1), "value": Decimal("100"), "unit": "u", "available_at": datetime(2024, 12, 31, tzinfo=utc), "observed_at": None},
        {"source_id": "X", "series_id": "EG.USDEGP.DAILY", "period_date": date(2025, 1, 1), "value": Decimal("50"), "unit": "u", "available_at": datetime(2024, 12, 31, tzinfo=utc), "observed_at": None},
    ]), source_id="X", source_path="syn", source_sha256="m", recorded_at=datetime(2030, 1, 1, tzinfo=utc))
    build_research_snapshot(lake.home, knowledge_ts=datetime(2031, 1, 1, tzinfo=utc))
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(lake.home))

    client, app, _ = _make_demo_client(tmp_path / "hg_alpha")
    hg = app.state.hydrogen
    assert any(t["name"] == "get_alpha_scanner" for t in client.get("/api/v1/agent/status").json()["data"]["tools"])

    # Cloud context blocks mode='rebalance' by default (privacy guard), allows mode='target'
    cloud_ctx = _ExecutionContext(allow_live_quota=False, ui_actions=[], is_cloud=True)
    reb_blocked, ok_reb, _ = hg._invoke_tool("get_alpha_scanner", {"mode": "rebalance"}, cloud_ctx)
    assert not ok_reb and "stays local by default" in reb_blocked["error"]

    tgt_ok, ok_tgt, _ = hg._invoke_tool("get_alpha_scanner", {"mode": "target"}, cloud_ctx)
    assert ok_tgt and len(tgt_ok["rows"]) == 2

    # Local fallback chat recognizes 'alpha rebalance' command cleanly
    chat = client.post("/api/v1/agent/chat", json={"message": "alpha rebalance"}, headers=_headers()).json()["data"]
    assert any(t["tool"] == "get_alpha_scanner" and t["ok"] for t in chat["tool_traces"])
    assert "Alpha & HRP Scanner" in chat["reply"]

    # New Hydrogen tools: get_alpha_backtest (cloud+local), get_daily_brief (cloud privacy gate), get_scanner_portfolio (local_only)
    tool_names = {t["name"] for t in client.get("/api/v1/agent/status").json()["data"]["tools"]}
    assert {"get_alpha_backtest", "get_daily_brief", "get_scanner_portfolio"} <= tool_names

    bt_res, ok_bt, _ = hg._invoke_tool("get_alpha_backtest", {"compare_hedges": True, "min_adv_egp": 0}, cloud_ctx)
    assert ok_bt and set(bt_res["hedge_comparison"]) == {"sma10_50_50", "breadth50_tbill", "none"}

    brief_blocked, ok_br_c, _ = hg._invoke_tool("get_daily_brief", {}, cloud_ctx)
    assert not ok_br_c and "stays local by default" in brief_blocked["error"]

    local_ctx = _ExecutionContext(allow_live_quota=False, ui_actions=[], is_cloud=False)
    brief_local, ok_br_l, _ = hg._invoke_tool("get_daily_brief", {}, local_ctx)
    assert ok_br_l and "regime_note" in brief_local and isinstance(brief_local["rebalance_orders"], list)

    sp_blocked, ok_sp_c, _ = hg._invoke_tool("get_scanner_portfolio", {}, cloud_ctx)
    assert not ok_sp_c and "local-only" in sp_blocked["error"].lower()
    sp_local, ok_sp_l, _ = hg._invoke_tool("get_scanner_portfolio", {}, local_ctx)
    assert ok_sp_l and "positions" in sp_local

    # Local fallback routes 'backtest compare hedges' and 'daily brief'
    chat_bt = client.post("/api/v1/agent/chat", json={"message": "backtest compare hedges"}, headers=_headers()).json()["data"]
    assert any(t["tool"] == "get_alpha_backtest" and t["ok"] for t in chat_bt["tool_traces"])
    assert "Walk-Forward Backtest" in chat_bt["reply"]

    chat_br = client.post("/api/v1/agent/chat", json={"message": "daily brief"}, headers=_headers()).json()["data"]
    assert any(t["tool"] == "get_daily_brief" and t["ok"] for t in chat_br["tool_traces"])
    assert "Daily Action Brief" in chat_br["reply"]


def test_hydrogen_automatic_503_secondary_model_fallback(tmp_path, monkeypatch):
    from egxlab.agents.hydrogen import DEFAULT_FALLBACK_MODEL, DEFAULT_MODEL, HydrogenUpstreamError

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("EGXLAB_HYDROGEN_FALLBACK_MODEL", raising=False)
    client, app, _ = _make_demo_client(tmp_path / "hg_503")
    seen_models: list[str] = []

    def fallback_post(payload: dict, _key: str) -> dict:
        m = str(payload.get("model") or "")
        seen_models.append(m)
        if m == DEFAULT_MODEL:
            raise HydrogenUpstreamError("HTTP 503 Service Unavailable", status_code=503)
        return {
            "id": "int_fb_1",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Answered on fallback model."}]}],
        }

    app.state.hydrogen._http_post = fallback_post
    res1 = client.post("/api/v1/agent/chat", json={"message": "hello"}, headers=_headers()).json()["data"]
    assert seen_models == [DEFAULT_MODEL, DEFAULT_FALLBACK_MODEL]
    assert res1["mode"] == "gemini" and res1["model"] == DEFAULT_FALLBACK_MODEL
    assert res1["reply"] == "Answered on fallback model."

    # Both primary and fallback 503 -> degrades cleanly to Local Command Mode
    def always_503(_payload: dict, _key: str) -> dict:
        raise HydrogenUpstreamError("HTTP 503 Service Unavailable", status_code=503)

    app.state.hydrogen._http_post = always_503
    res2 = client.post("/api/v1/agent/chat", json={"message": "status"}, headers=_headers()).json()["data"]
    assert res2["ok"] is True and res2["mode"] == "local_command"
    assert "Local Command Mode" in res2["reply"]
