"""Strict Real vs Demo isolation tests across Lakehouse, AER, Scanner Portfolio, EOD Refresh, and Hydrogen (Audit A04)."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
from starlette.testclient import TestClient

from egxlab.api import lakehouse_view as LAKE
from egxlab.api.app import create_app
from egxlab.config import load_settings
from egxlab.ops import demo


def test_demo_mode_never_reads_or_writes_real_lakehouse_aer_or_enrichment(tmp_path: Path, monkeypatch) -> None:
    # Ensure no explicit test override bypasses demo isolation
    monkeypatch.delenv("EGXLAB_LAKEHOUSE", raising=False)
    monkeypatch.delenv("EGXLAB_PORTFOLIO_PATH", raising=False)

    demo_home = tmp_path / "demo_home"
    st = load_settings(None, home=demo_home, mode="demo")
    with demo.build(st) as store:
        demo.replay(store, st, 2)

    # Even if real AER duckdb / real holdings / real enrichment exist on disk, Demo mode ignores them cleanly
    fake_real_aer = tmp_path / "real_aer.duckdb"
    with duckdb.connect(str(fake_real_aer)) as con:
        con.execute("CREATE TABLE quotes (ticker VARCHAR, name VARCHAR, sector VARCHAR, close DOUBLE, change_pct DOUBLE, volume BIGINT, market_cap DOUBLE, pe_ttm DOUBLE, div_yield DOUBLE, updated_at TIMESTAMPTZ)")
        con.execute("INSERT INTO quotes (ticker, name) VALUES ('COMI', 'Real Secret Co')")
    fake_real_enrich = tmp_path / "real_enrich"
    fake_real_enrich.mkdir()
    (fake_real_enrich / "tradingview_egypt_fundamentals.json").write_text(json.dumps({"rows": [{"symbol": "COMI"}]}), encoding="utf-8")

    # Point LAKE.DEFAULT_HOME to a non-existent folder and ensure demo refuses default lakehouse access cleanly
    app = create_app(st, port=8822, token="tok-demo", aer_db_path=fake_real_aer, enrichment_home=fake_real_enrich)
    client = TestClient(app, base_url="http://127.0.0.1:8822")

    # 1. Lakehouse status / alpha-scanner / backtest isolated (no fallback to owner's real DEFAULT_HOME)
    for ep in ("status", "alpha-scanner", "alpha-backtest"):
        r = client.get(f"/api/v1/lakehouse/{ep}")
        assert r.status_code == 503
        assert "demo mode" in r.json()["error"]["message"].lower()

    # 2. AER overview returns UNAVAILABLE + demo_isolated empty holdings (no leakage from aer/config/holdings.json)
    aer = client.get("/api/v1/research/aer").json()["data"]
    assert aer["status"] == "UNAVAILABLE"
    assert aer["quotes"] == []
    assert aer["holdings"]["portfolio"] == []
    assert aer["holdings"]["watchlist"] == []
    assert aer["holdings"]["portfolio_source"] == "demo_isolated"

    # 3. Scanner portfolio in demo writes to <demo_home>/demo_portfolio_tracker.json, never real holdings
    post = client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": "http://127.0.0.1:8822", "x-egx-session": "tok-demo"},
        json={"positions": {"DEMO1": 10}, "cash_egp": 5000.0, "excluded_tickers": []},
    )
    assert post.status_code == 200
    assert (demo_home / "demo_portfolio_tracker.json").is_file()
    assert not (demo_home / "portfolio_tracker.json").exists()

    # 4. EOD refresh refused in demo mode
    eod = client.post(
        "/api/v1/actions/eod-refresh",
        headers={"origin": "http://127.0.0.1:8822", "x-egx-session": "tok-demo"},
        json={},
    )
    assert eod.status_code == 200 and eod.json()["data"]["ok"] is False
    assert "demo mode" in eod.json()["data"]["message"].lower()

    # 5. Direct LAKE.home refuses DEFAULT_HOME even if set in EGXLAB_LAKEHOUSE while mode='demo'
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", LAKE.DEFAULT_HOME)
    r_bypass = client.get("/api/v1/lakehouse/status")
    assert r_bypass.status_code == 503

    # 6. EGXLAB_PORTFOLIO_PATH is ignored in Demo mode (neither read nor overwritten by Demo writes!)
    real_tracker = tmp_path / "real_secret_tracker.json"
    real_tracker.write_text(json.dumps({"positions": {"SECRET_REAL": 500}, "cash_egp": 999999.0}), encoding="utf-8")
    before_bytes = real_tracker.read_bytes()
    monkeypatch.setenv("EGXLAB_PORTFOLIO_PATH", str(real_tracker))
    sp_demo = client.get("/api/v1/research/scanner-portfolio").json()["data"]
    assert "SECRET_REAL" not in sp_demo["positions"]
    client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": "http://127.0.0.1:8822", "x-egx-session": "tok-demo"},
        json={"positions": {"DEMO2": 5}, "cash_egp": 100.0, "excluded_tickers": []},
    )
    assert real_tracker.read_bytes() == before_bytes
