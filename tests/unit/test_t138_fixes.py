from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api import contracts as A
from egxlab.api.app import create_app
from egxlab.api.quant_view import QuantService
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ops import demo
from egxlab.quant import panel as P
from egxlab.quant import study as ST
from egxlab.quant import workbench as W
from egxlab.staging.core import StagedBar, StagedSeries, put_series


ROOT = Path(__file__).resolve().parents[2]
SECRET_KEY = "AIzaSy-T138-fake-gemini-key"


def _seed_staged_comi(tmp_path: Path) -> tuple[Path, Path, Path, Path, str, str, date]:
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    staging_home = tmp_path / "staging_home"
    st_staging = load_settings(None, mode="real", home=staging_home)
    isin = "EGS60121C018"
    other_isin = "EGS48031C016"
    sessions = P.sun_thu_sessions(date(2025, 1, 5), 140)
    split_day = sessions[70]
    bars = [
        StagedBar(session=d, close=str(round(20.0 + 0.02 * i if i < 70 else 10.0 + 0.01 * (i - 70), 2)), volume="5000")
        for i, d in enumerate(sessions)
    ]
    other_bars = [StagedBar(session=d, close=str(round(15.0 + 0.01 * i, 2)), volume="4000") for i, d in enumerate(sessions)]

    def _make_series(sym: str, s_isin: str, s_bars: list[StagedBar], cap: str) -> StagedSeries:
        return StagedSeries(
            source="EGX_PUBLIC_BETA",
            source_symbol=sym,
            isin=s_isin,
            currency="EGP",
            price_basis="UNADJUSTED",
            raw_sha256="b" * 64,
            fetched_at="2026-10-16T10:00:00+00:00",
            bars=s_bars,
            raw_verified=True,
            provenance={
                "basis_status": "EVENT_CONSISTENT",
                "parse_check": {"status": "MATCH"},
                "capture_id": cap,
                "event_selection": {
                    "policy": "event-source/1",
                    "status": "SELECTED",
                    "selected_capture_id": cap,
                    "selected_raw_sha256": "b" * 64,
                },
            },
        )

    store = Store.open(st_staging.db_path)
    put_series(store, _make_series("COMI.CA", isin, bars, "cap_t138_comi"))
    put_series(store, _make_series("ETEL.CA", other_isin, other_bars, "cap_t138_etel"))
    store.close()

    enrich_home = tmp_path / "enrich_home"
    enrich_home.mkdir()
    splits_doc = {
        "schema": "aqr.eodhd_splits/1",
        "updated_at_utc": "2026-11-29T12:00:00+00:00",
        "tickers": {
            "COMI.EGX": {
                "status": "OK",
                "splits": [{"date": split_day.isoformat(), "split": "2/1"}],
            }
        },
    }
    (enrich_home / "eodhd_splits.json").write_text(json.dumps(splits_doc), encoding="utf-8")
    return real_home, staging_home, enrich_home, st_staging.db_path, isin, other_isin, split_day


def test_quant_workbench_wires_eodhd_splits_and_preserves_replay_evidence(tmp_path: Path) -> None:
    real_home, staging_home, enrich_home, staging_db, isin, other_isin, split_day = _seed_staged_comi(tmp_path)
    splits_sha = hashlib.sha256((enrich_home / "eodhd_splits.json").read_bytes()).hexdigest()

    settings = load_settings(None, mode="real", home=real_home)
    app = create_app(settings, port=8791, token="t138-tok", staging_home=staging_home, enrichment_home=enrich_home)
    client = TestClient(app, base_url="http://127.0.0.1:8791")
    headers = {"Origin": "http://127.0.0.1:8791", "X-EGX-Session": "t138-tok"}

    res = client.post(
        "/api/v1/actions/quant-run",
        json={
            "engine": "momentum",
            "panel": {"kind": "staged", "isins": [isin, other_isin]},
            "params": {"mode": "signal_study", "lookback": 20, "horizon": 5},
            "confirm": "RESEARCH_ONLY",
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()["data"]
    assert body["ok"] is True, body
    eid = body["experiment_id"]

    detail_res = client.get(f"/api/v1/quant/experiments/{eid}")
    assert detail_res.status_code == 200, detail_res.text
    detail = detail_res.json()["data"]["experiment"]
    prov = detail["panel"]["provenance"]
    assert prov["series"][isin]["external_split_masks"] == [split_day.isoformat()]
    assert "external_split_masks" not in prov["series"][other_isin]
    ev = prov["external_split_evidence"]
    assert ev["source"] == "eodhd_splits.json"
    assert ev["sha256"] == splits_sha
    assert ev["fetched_at_utc"] == "2026-11-29T12:00:00+00:00"
    assert ev["split_dates"] == {"COMI": [split_day.isoformat()]}

    # Also verify QuantService.run_study propagates enrichment_home
    qs: QuantService = app.state.hydrogen.quant
    preset, _ = ST.save_preset(
        qs.home,
        name="T-138 Staged Split Study",
        panel={"kind": "staged", "isins": [isin, other_isin]},
        members=[{"engine": "momentum", "label": "mom", "params": {"mode": "signal_study", "lookback": 20, "horizon": 5}}],
    )
    study_res = qs.run_study(A.QuantStudyIn(preset_id=preset.preset_id, confirm="RESEARCH_ONLY"))
    assert study_res.ok is True
    assert study_res.members[0]["experiment_id"] == eid

    # Malformed external_split_evidence on HTTP POST is rejected cleanly (not 500)
    # including 10-char ISO week dates like "2025-W01-1"
    for bad_ev_payload in (
        {"split_dates": {"COMI": ["not-a-date"]}, "unexpected": 1},
        {"split_dates": {"COMI": ["2025-W01-1"]}},
    ):
        bad_ev = client.post(
            "/api/v1/actions/quant-run",
            json={
                "engine": "momentum",
                "panel": {
                    "kind": "staged",
                    "isins": [isin, other_isin],
                    "external_split_evidence": bad_ev_payload,
                },
                "params": {"mode": "signal_study", "lookback": 20, "horizon": 5},
                "confirm": "RESEARCH_ONLY",
            },
            headers=headers,
        )
        assert bad_ev.status_code == 200
        assert bad_ev.json()["data"]["ok"] is False

    # ST.save_preset rejects malformed external_split_evidence early too
    try:
        ST.save_preset(
            qs.home,
            name="Bad split preset",
            panel={"kind": "staged", "isins": [isin, other_isin], "external_split_evidence": {"split_dates": {"COMI": ["2025-W01-1"]}}},
            members=[{"engine": "momentum", "label": "mom", "params": {"mode": "signal_study", "lookback": 20, "horizon": 5}}],
        )
    except ValueError:
        pass
    else:
        raise AssertionError("save_preset should reject ISO week dates in external_split_evidence")

    # replay_panel_spec deep-copies nested split_dates
    rec = qs.home.get(eid)
    assert rec is not None
    replay_spec = W.replay_panel_spec(rec)
    assert replay_spec["external_split_evidence"] == ev
    replay_spec_copy = W.replay_panel_spec(rec)
    replay_spec_copy["external_split_evidence"]["split_dates"]["COMI"].append("2025-01-01")
    assert rec.panel["provenance"]["external_split_evidence"]["split_dates"] == {"COMI": [split_day.isoformat()]}

    # Mutate live eodhd_splits.json AND pass enrichment_home: replay must pin saved evidence over live disk,
    # and must still reproduce after deleting eodhd_splits.json altogether.
    (enrich_home / "eodhd_splits.json").write_text(
        json.dumps({"schema": "aqr.eodhd_splits/1", "updated_at_utc": "2026-11-30T00:00:00+00:00", "tickers": {}}),
        encoding="utf-8",
    )
    replay_http = client.post(
        "/api/v1/actions/quant-run",
        json={
            "engine": "momentum",
            "panel": replay_spec,
            "params": rec.params,
            "seed": rec.seed,
            "costs": rec.costs,
            "confirm": "RESEARCH_ONLY",
        },
        headers=headers,
    )
    assert replay_http.status_code == 200
    assert replay_http.json()["data"]["experiment_id"] == eid
    assert replay_http.json()["data"]["new"] is False

    (enrich_home / "eodhd_splits.json").unlink()
    st_store = Store.open_readonly(staging_db)
    try:
        replayed, is_new = W.run_experiment(
            qs.home,
            "momentum",
            panel_spec=replay_spec,
            params=rec.params,
            seed=rec.seed,
            costs=rec.costs,
            staging_store=st_store,
        )
    finally:
        st_store.close()

    assert is_new is False
    assert replayed.experiment_id == eid
    assert replayed.panel["digest"] == rec.panel["digest"]
    assert replayed.panel["provenance"]["external_split_evidence"] == ev


def test_hydrogen_keeps_private_portfolio_and_ledger_local_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", SECRET_KEY)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD", raising=False)

    demo_home = tmp_path / "demo_home"
    st = load_settings(None, mode="demo", home=demo_home)
    with demo.build(st) as store:
        demo.replay(store, st, 2)
    app = create_app(st, port=8792, token="tok-priv")
    client = TestClient(app, base_url="http://127.0.0.1:8792")
    headers = {"Origin": "http://127.0.0.1:8792", "X-EGX-Session": "tok-priv"}

    status_data = client.get("/api/v1/agent/status").json()["data"]
    assert status_data["private_cloud_tools_enabled"] is False
    by_name = {t["name"]: t for t in status_data["tools"]}
    assert by_name["get_portfolio_and_ledger"]["local_only"] is True
    assert by_name["get_reports_and_overview"]["local_only"] is True
    assert by_name["list_quant_engines"]["local_only"] is False

    seen_payloads: list[dict] = []

    def fake_post(payload: dict, api_key: str) -> dict:
        assert api_key == SECRET_KEY
        seen_payloads.append(payload)
        if len(seen_payloads) == 1 and "spoof private" in str(payload.get("input", "")).lower():
            return {
                "id": "int_spoof_1",
                "steps": [
                    {"type": "function_call", "id": "c1", "name": "get_portfolio_and_ledger", "arguments": {}},
                    {"type": "function_call", "id": "c2", "name": "get_reports_and_overview", "arguments": {}},
                ],
            }
        return {
            "id": f"int_ok_{len(seen_payloads)}",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Handled cleanly."}]}],
        }

    app.state.hydrogen._http_post = fake_post

    # 1. Private portfolio/ledger/balance/daily-reports/overview prompts route locally with 0 cloud calls
    for priv_prompt in (
        "Show my portfolio cash balance, positions, and ledger",
        "Show daily-reports and balances in overview",
    ):
        priv_res = client.post(
            "/api/v1/agent/chat",
            json={"message": priv_prompt},
            headers=headers,
        )
        assert priv_res.status_code == 200
        priv_out = priv_res.json()["data"]
        assert len(seen_payloads) == 0
        assert priv_out["mode"] == "local_command"
        assert all(t["ok"] for t in priv_out["tool_traces"])
        assert "Answered locally without contacting Gemini" in priv_out["reply"]

    # 2. Normal Gemini turn excludes local-only tools from payload["tools"] and refuses spoofed cloud calls
    spoof_res = client.post(
        "/api/v1/agent/chat",
        json={"message": "spoof private check on market data"},
        headers=headers,
    )
    assert spoof_res.status_code == 200
    assert len(seen_payloads) == 2
    declared_names = {t["name"] for t in seen_payloads[0]["tools"]}
    assert "get_portfolio_and_ledger" not in declared_names
    assert "get_reports_and_overview" not in declared_names
    assert "list_quant_engines" in declared_names
    results = [s for s in seen_payloads[1]["input"] if s["type"] == "function_result"]
    assert results and all(s["is_error"] is True and "local-only by default" in s["result"][0]["text"] for s in results)

    # 3. Explicit opt-in exposes tools to Gemini cleanly, using stateless full-history turn payloads (store=False)
    monkeypatch.setenv("EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD", "1")
    monkeypatch.delenv("EGXLAB_HYDROGEN_STORE_INTERACTIONS", raising=False)
    opt_status = client.get("/api/v1/agent/status").json()["data"]
    assert opt_status["private_cloud_tools_enabled"] is True
    seen_payloads.clear()

    def stateless_tool_post(payload: dict, api_key: str) -> dict:
        seen_payloads.append(payload)
        if len(seen_payloads) == 1:
            return {
                "id": "int_unstored_1",
                "steps": [{"type": "function_call", "id": "fc_priv_1", "name": "get_portfolio_and_ledger", "arguments": {}}],
            }
        return {
            "id": "int_unstored_2",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Cash summary complete."}]}],
        }

    app.state.hydrogen._http_post = stateless_tool_post
    opt_res = client.post(
        "/api/v1/agent/chat",
        json={"message": "Check my cash", "session_id": "sess_stateless"},
        headers=headers,
    )
    assert opt_res.status_code == 200
    opt_out = opt_res.json()["data"]
    assert opt_out["interaction_id"] is None
    assert len(seen_payloads) == 2
    assert seen_payloads[0]["store"] is False
    assert "previous_interaction_id" not in seen_payloads[0]
    assert seen_payloads[0]["input"][0]["type"] == "user_input"
    assert seen_payloads[1]["store"] is False
    assert "previous_interaction_id" not in seen_payloads[1]
    step_types = [s["type"] for s in seen_payloads[1]["input"]]
    assert step_types == ["user_input", "function_call", "function_result"]
    assert isinstance(seen_payloads[1]["input"][2]["result"], list)
    assert seen_payloads[1]["input"][2]["result"][0]["type"] == "text"
    opt_declared = {t["name"] for t in seen_payloads[0]["tools"]}
    assert "get_portfolio_and_ledger" in opt_declared
    assert "get_reports_and_overview" in opt_declared

    # 4. Explicit opt-in + EGXLAB_HYDROGEN_STORE_INTERACTIONS=1 uses stateful previous_interaction_id
    monkeypatch.setenv("EGXLAB_HYDROGEN_STORE_INTERACTIONS", "1")
    seen_payloads.clear()
    app.state.hydrogen._http_post = fake_post
    st_res1 = client.post(
        "/api/v1/agent/chat",
        json={"message": "Check my cash again", "session_id": "sess_stateful"},
        headers=headers,
    )
    assert st_res1.status_code == 200
    assert seen_payloads[0]["store"] is True
    assert st_res1.json()["data"]["interaction_id"] == "int_ok_1"
    st_res2 = client.post(
        "/api/v1/agent/chat",
        json={"message": "Check my ledger next", "session_id": "sess_stateful"},
        headers=headers,
    )
    assert st_res2.status_code == 200
    assert seen_payloads[1]["previous_interaction_id"] == "int_ok_1"


def test_scheduler_runs_market_before_enrichment_and_desktop_forwards_enrichment_paths() -> None:
    sched = ROOT / "scripts" / "Run-Disclosures-History-Eodhd-Then-Market.ps1"
    sched_text = sched.read_text(encoding="utf-8")
    mkt_pos = sched_text.index("& $pipeline -CollectorRoot")
    enr_pos = sched_text.index("-m egxlab.staging.daily_enrichment")
    assert mkt_pos < enr_pos
    assert "$pipelineExit = $LASTEXITCODE" in sched_text
    assert "exit $pipelineExit" in sched_text

    pwsh = shutil.which("powershell.exe") or shutil.which("pwsh")
    if pwsh is not None:
        proc = subprocess.run(
            [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(sched), "-AppRoot", str(ROOT), "-DryRun"],
            capture_output=True,
            text=True,
            check=True,
        )
        dry = json.loads(proc.stdout)
        assert dry["order"] == ["disclosures", "history", "eodhd", "market", "enrichment"]

    egx_app_text = (ROOT / "scripts" / "egx_app.ps1").read_text(encoding="utf-8")
    for flag in ("$MacroHome", "$DisclosureHome", "$EnrichmentHome", "--macro-home", "--disclosure-home", "--enrichment-home"):
        assert flag in egx_app_text

    cs_text = (ROOT / "desktop" / "AqrLab.cs").read_text(encoding="utf-8")
    for pair in ('"MACRO_HOME", "-MacroHome"', '"DISCLOSURE_HOME", "-DisclosureHome"', '"ENRICHMENT_HOME", "-EnrichmentHome"'):
        assert pair in cs_text
