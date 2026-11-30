from __future__ import annotations

import ast
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace

import duckdb
from starlette.testclient import TestClient

from egxlab import contracts as C
from egxlab.api import aer_view
from egxlab.api.app import WRITE_ACTIONS, create_app
from egxlab.config import Settings
from egxlab.db.store import Store
from egxlab.ledger.writer import LedgerWriter


def test_aer_view_duckdb_connect_is_strictly_read_only() -> None:
    src = Path(aer_view.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "connect"
    ]
    assert calls
    for call in calls:
        ro = next((kw.value for kw in call.keywords if kw.arg == "read_only"), None)
        assert isinstance(ro, ast.Constant) and ro.value is True


def test_aer_api_unavailable_on_empty_home_and_demo_isolated(tmp_path: Path) -> None:
    db_file = tmp_path / "aer.duckdb"
    with duckdb.connect(str(db_file), read_only=False) as con:
        con.execute(
            "CREATE TABLE quotes (ticker VARCHAR PRIMARY KEY, name VARCHAR, sector VARCHAR, close DOUBLE, change_pct DOUBLE, volume BIGINT, market_cap DOUBLE, pe_ttm DOUBLE, div_yield DOUBLE, updated_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE events (event_id VARCHAR PRIMARY KEY, ticker VARCHAR, company_name VARCHAR, event_type VARCHAR, event_date DATE, amount_egp DECIMAL(10,4), notes VARCHAR)"
        )
        con.execute(
            "CREATE TABLE news (article_hash VARCHAR PRIMARY KEY, published_at TIMESTAMPTZ, source VARCHAR, ticker VARCHAR, headline VARCHAR, sentiment VARCHAR, is_material BOOLEAN, takeaway VARCHAR, url VARCHAR)"
        )
        con.execute("INSERT INTO quotes (ticker, name) VALUES ('COMI', 'CIB')")

    # Demo mode must never read real DuckDB or allow aer-sync
    demo_app = create_app(Settings(home=tmp_path / "demo_home", mode="demo"), port=8810, token="tok", aer_db_path=db_file)
    demo_client = TestClient(demo_app, base_url="http://127.0.0.1:8810")
    resp = demo_client.get("/api/v1/research/aer")
    assert resp.status_code == 200
    assert resp.json()["data"]["status"] == "UNAVAILABLE"
    assert resp.json()["data"]["admission"] == "RESEARCH_ONLY"
    assert resp.json()["data"]["quotes"] == []

    sync_resp = demo_client.post(
        "/api/v1/actions/aer-sync",
        json={},
        headers={"origin": "http://127.0.0.1:8810", "x-egx-session": "tok"},
    )
    assert sync_resp.status_code == 200
    assert sync_resp.json()["data"]["ok"] is False
    assert "demo mode" in sync_resp.json()["data"]["message"].lower()

    # Real mode with missing DB path degrades cleanly to UNAVAILABLE
    real_app = create_app(
        Settings(home=tmp_path / "real_home", mode="real"),
        port=8811,
        token="tok",
        aer_db_path=tmp_path / "missing.duckdb",
    )
    real_client = TestClient(real_app, base_url="http://127.0.0.1:8811")
    r_missing = real_client.get("/api/v1/research/aer")
    assert r_missing.status_code == 200
    assert r_missing.json()["data"]["status"] == "UNAVAILABLE"


def test_aer_api_serves_populated_duckdb_with_live_aqr_holdings_and_sync_csrf(tmp_path: Path, monkeypatch) -> None:
    home = tmp_path / "real_home"
    home.mkdir()
    settings = Settings(home=home, mode="real")
    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
    # Seed a real AQR-EGX ledger position (HRHO) to verify portfolio linking
    with Store.open(settings.db_path) as s:
        lw = LedgerWriter(s)
        lw.append(
            C.LedgerEvent(
                event_id="ev_open_hrho",
                lane=C.Lane.ACTUAL,
                account_id=settings.account_id,
                event_type=C.LedgerEventType.BUY_FILL,
                event_date=date(2026, 11, 1),
                recorded_at=now,
                security_id="HRHO",
                quantity=Decimal("100"),
                price=Decimal("25.00"),
                origin=C.Origin.REAL,
            )
        )

    holdings_file = tmp_path / "holdings.json"
    holdings_file.write_text(json.dumps({"portfolio": ["COMI"], "watchlist": ["EFIH"]}), encoding="utf-8")

    db_file = tmp_path / "aer.duckdb"
    with duckdb.connect(str(db_file), read_only=False) as con:
        con.execute(
            "CREATE TABLE quotes (ticker VARCHAR PRIMARY KEY, name VARCHAR, sector VARCHAR, close DOUBLE, change_pct DOUBLE, volume BIGINT, market_cap DOUBLE, pe_ttm DOUBLE, div_yield DOUBLE, updated_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE events (event_id VARCHAR PRIMARY KEY, ticker VARCHAR, company_name VARCHAR, event_type VARCHAR, event_date DATE, amount_egp DECIMAL(10,4), notes VARCHAR)"
        )
        con.execute(
            "CREATE TABLE news (article_hash VARCHAR PRIMARY KEY, published_at TIMESTAMPTZ, source VARCHAR, ticker VARCHAR, headline VARCHAR, sentiment VARCHAR, is_material BOOLEAN, takeaway VARCHAR, url VARCHAR)"
        )
        con.execute(
            "INSERT INTO quotes VALUES ('HRHO', 'EFG Holding', 'Finance', 26.3, -1.94, 500000, 38000000000.0, 8.2, 1.03, ?)",
            [now],
        )
        con.execute(
            "INSERT INTO events VALUES ('ev_1', 'CSAG', 'Canal Shipping', 'Distribution', '2026-12-06', 3.1644, 'Deterministic check')"
        )
        con.execute(
            "INSERT INTO news VALUES ('hash_1', ?, 'Mubasher EGX', 'HRHO', 'EFG Holding posts Q1 growth', 'Bullish', TRUE, 'Profitability improved cleanly.', 'https://example.com/hrho')",
            [now],
        )

    app = create_app(
        settings,
        port=8812,
        token="secret-tok",
        aer_db_path=db_file,
        aer_holdings_path=holdings_file,
    )
    assert "aer-sync" in WRITE_ACTIONS
    client = TestClient(app, base_url="http://127.0.0.1:8812")

    res = client.get("/api/v1/research/aer")
    assert res.status_code == 200
    body = res.json()["data"]
    assert body["status"] == "AVAILABLE"
    assert body["admission"] == "RESEARCH_ONLY"
    assert body["production_eligible"] is False
    assert body["holdings"]["portfolio"] == ["HRHO"]
    assert body["holdings"]["portfolio_source"] == "aqr_portfolio"
    assert body["holdings"]["watchlist"] == ["EFIH"]
    assert body["quotes"][0]["obsidian_uri"].startswith("obsidian://open?vault=")
    assert body["events"][0]["amount_egp"] == "3.1644"
    assert body["news"][0]["sentiment"] == "Bullish"

    # Missing session token must be refused (403 CSRF guard)
    denied = client.post("/api/v1/actions/aer-sync", json={}, headers={"origin": "http://127.0.0.1:8812"})
    assert denied.status_code == 403

    # Valid origin + session token runs single-writer subprocess
    seen_cmd: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        seen_cmd.append(list(cmd))
        return SimpleNamespace(returncode=0, stdout=f"AER sync complete -> db={db_file} quotes=298 news=25 events=37\n", stderr="")

    monkeypatch.setattr(aer_view.subprocess, "run", fake_run)
    ok_sync = client.post(
        "/api/v1/actions/aer-sync",
        json={"quotes_only": True},
        headers={"origin": "http://127.0.0.1:8812", "x-egx-session": "secret-tok"},
    )
    assert ok_sync.status_code == 200
    sdata = ok_sync.json()["data"]
    assert sdata["ok"] is True
    assert sdata["quotes"] == 298
    assert "--quotes-only" in seen_cmd[0]
