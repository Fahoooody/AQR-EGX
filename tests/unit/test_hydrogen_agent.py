from __future__ import annotations

import sqlite3
import warnings
from pathlib import Path

import pytest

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
