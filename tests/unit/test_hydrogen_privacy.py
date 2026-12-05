"""Privacy boundary & outside-Git portfolio persistence tests (Audit A05)."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd
from starlette.testclient import TestClient

from egxlab.api.app import create_app
from egxlab.config import ROOT, Settings, load_settings
from egxlab.ledger.tracker import default_portfolio_path, load_portfolio
from egxlab.lakehouse.research_snapshot import build_research_snapshot
from tests.unit.investor_lake import START, make_home

SECRET_HOLDINGS_MARKER = "SECRET_PRIVATE_TICKER_XYZ"
SECRET_PATH_MARKER = r"C:\Users\mofah\Documents\PrivateSecret"


def test_mutable_portfolio_migrates_outside_git_without_touching_git_holdings(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("EGXLAB_PORTFOLIO_PATH", raising=False)
    real_home = tmp_path / "real_home"
    real_home.mkdir()
    runtime_path = default_portfolio_path(mode="real", home_dir=real_home)
    assert runtime_path == real_home / "portfolio_tracker.json"

    legacy_file = tmp_path / "legacy_holdings.json"
    legacy_payload = {"portfolio": ["COMI", "TMGH"], "watchlist": ["EFIH"], "cash_egp": 12345.0}
    legacy_file.write_text(json.dumps(legacy_payload), encoding="utf-8")
    before_bytes = legacy_file.read_bytes()

    migrated = load_portfolio(runtime_path, mode="real", legacy_path=legacy_file)
    assert migrated.cash_egp == 12345.0
    assert runtime_path.is_file()
    # Original legacy file is completely preserved (read-only, untouched)
    assert legacy_file.read_bytes() == before_bytes

    # Runtime save never alters Git-tracked aer/config/holdings.json
    git_holdings = ROOT / "aer" / "config" / "holdings.json"
    git_before = git_holdings.read_bytes() if git_holdings.is_file() else b""
    st = load_settings(None, home=real_home, mode="real")
    app = create_app(st, port=8823, token="tok-priv")
    client = TestClient(app, base_url="http://127.0.0.1:8823")
    r = client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": "http://127.0.0.1:8823", "x-egx-session": "tok-priv"},
        json={"positions": {"COMI": 100}, "cash_egp": 50000.0, "excluded_tickers": ["EAST"]},
    )
    assert r.status_code == 200
    assert (real_home / "portfolio_tracker.json").is_file()
    if git_holdings.is_file():
        assert git_holdings.read_bytes() == git_before


def test_hydrogen_never_sends_private_financials_or_paths_to_cloud(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.delenv("EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD", raising=False)

    utc = timezone.utc
    lake = make_home(tmp_path / "lake", {"EG0001": [(10 + i, 5_000_000) for i in range(6)], "EG0002": [(20 + i, 5_000_000) for i in range(6)]})
    lake.append("securities", pd.DataFrame([
        {"source_id": "X", "isin": "EG0001", "ticker": "AAA", "name": "AAA", "first_trade_date": START, "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2025, 6, 1, tzinfo=utc), "observed_at": None},
        {"source_id": "X", "isin": "EG0002", "ticker": "BBB", "name": "BBB", "first_trade_date": START, "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2025, 6, 1, tzinfo=utc), "observed_at": None},
    ]), source_id="X", source_path="syn", source_sha256="s", recorded_at=datetime(2030, 1, 1, tzinfo=utc))
    build_research_snapshot(lake.home, knowledge_ts=datetime(2031, 1, 1, tzinfo=utc))
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(lake.home))

    real_home = tmp_path / "real_home"
    real_home.mkdir()
    holdings = real_home / "portfolio_tracker.json"
    holdings.write_text(json.dumps({
        "positions": {"AAA": 999, SECRET_HOLDINGS_MARKER: 42},
        "cash_egp": 777777.0,
        "excluded_tickers": ["BBB"],
        "avg_costs": {"AAA": 12.34},
    }), encoding="utf-8")

    st = Settings(home=real_home, mode="real")
    app = create_app(st, port=8824, token="tok-hg-priv", aer_holdings_path=holdings)

    outbound_payloads: list[dict] = []

    def capture_post(payload: dict, _api_key: str) -> dict:
        outbound_payloads.append(payload)
        if len(outbound_payloads) == 1:
            return {
                "id": "int_1",
                "steps": [
                    {"type": "function_call", "id": "c1", "name": "get_alpha_scanner", "arguments": {"mode": "target", "top_n": 10}},
                ],
            }
        return {
            "id": "int_2",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Public scanner summary."}]}],
        }

    app.state.hydrogen._http_post = capture_post
    client = TestClient(app, base_url="http://127.0.0.1:8824")

    # 1. Verify get_daily_brief, get_scanner_portfolio, get_portfolio_and_ledger, get_reports_and_overview are NOT advertised in cloud tool schema
    cloud_tool_names = {t.name for t in app.state.hydrogen._cloud_tool_defs()}
    assert "get_daily_brief" not in cloud_tool_names
    assert "get_scanner_portfolio" not in cloud_tool_names
    assert "get_portfolio_and_ledger" not in cloud_tool_names
    assert "get_reports_and_overview" not in cloud_tool_names

    # 2. Private prompt queries ('my cost basis', 'rebalance', 'daily brief') stay local without calling http_post at all
    for private_msg in ("show my cost basis and pnl", "run rebalance diff", "show daily brief alerts"):
        r = client.post(
            "/api/v1/agent/chat",
            headers={"origin": "http://127.0.0.1:8824", "x-egx-session": "tok-hg-priv"},
            json={"message": private_msg, "ui_context": {"view": "research", "secret_cash": 777777}},
        )
        assert r.status_code == 200
        assert r.json()["data"]["mode"] == "local_command"
        assert outbound_payloads == [], f"Prompt {private_msg!r} leaked to cloud!"

    # 3. Safe cloud query with noisy ui_context containing private balance & local Windows path (incl spaces/fwd slashes) MUST scrub all
    r_pub = client.post(
        "/api/v1/agent/chat",
        headers={"origin": "http://127.0.0.1:8824", "x-egx-session": "tok-hg-priv"},
        json={
            "message": f"Rank liquid EGX momentum stocks ignoring {SECRET_PATH_MARKER}\\My Secret\\foo.json and D:/AQR/private/lake",
            "ui_context": {"view": "research", "market": "C:/Users/mofah/My Docs/secret.json", "cash_egp": 777777},
        },
    )
    assert r_pub.status_code == 200
    assert len(outbound_payloads) == 2
    serialized = json.dumps(outbound_payloads)
    assert "777777" not in serialized
    assert SECRET_HOLDINGS_MARKER not in serialized
    assert SECRET_PATH_MARKER.replace("\\", "\\\\") not in serialized and "PrivateSecret" not in serialized
    assert "D:/AQR/private/lake" not in serialized and "My Docs" not in serialized and "My Secret" not in serialized
    assert "HELD" not in serialized and "rebalance_buy_egp" not in serialized and "delta_shares" not in serialized
    # Exclusions are private too, so BBB must NOT be excluded automatically during cloud target scan
    assert "BBB" in serialized
