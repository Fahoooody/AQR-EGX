"""T-149 B18: the read-only lakehouse routes behind the terminal grids (allow-list, filters, Arrow, exports, 503, docs)."""
from __future__ import annotations

import io
import ssl
import warnings
from datetime import date, datetime, timezone
from decimal import Decimal

import pandas as pd
import pyarrow.ipc as paipc
import pyarrow.parquet as pq
import pytest

from egxlab.config import load_settings

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402
from egxlab.lakehouse.research_snapshot import build_research_snapshot  # noqa: E402
from tests.unit.investor_lake import START, make_home  # noqa: E402

PORT = 8799
ORIGIN = f"http://127.0.0.1:{PORT}"
UTC = timezone.utc
A, B = "EG0001", "EG0002"


def _put(lake, table, rows):
    lake.append(table, pd.DataFrame(rows), source_id="X", source_path="synthetic", source_sha256="x",
                recorded_at=datetime(2030, 1, 1, tzinfo=UTC))


@pytest.fixture
def lake(tmp_path, monkeypatch):
    lake = make_home(tmp_path / "lake", {A: [(10 + i, 100) for i in range(6)], B: [(20 + i, 50) for i in range(6)]})
    _put(lake, "securities", [{"source_id": "X", "isin": i, "ticker": t, "name": t, "first_trade_date": START,
                               "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2025, 6, 1, tzinfo=UTC),
                               "observed_at": None} for i, t in ((A, "AAA"), (B, "BBB"))])
    mac = [("EG.TBILL.YIELD.MONTHLY", date(2024, 12, 1), "0.365"), ("EG.CPI.INDEX", date(2024, 12, 1), "100"),
           ("EG.CPI.INDEX", date(2025, 2, 1), "102"), ("EG.USDEGP.DAILY", date(2025, 1, 1), "50"),
           ("EG.USDEGP.DAILY", date(2025, 1, 2), "55")]
    _put(lake, "macro_series", [{"source_id": "X", "series_id": s, "period_date": d, "value": Decimal(v), "unit": "u",
                                 "available_at": datetime(2024, 12, 31, tzinfo=UTC), "observed_at": None} for s, d, v in mac])
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(lake.home))
    return lake


@pytest.fixture
def client(lake, tmp_path):
    """A lakehouse with no research snapshot yet."""
    return TestClient(create_app(load_settings(None, home=tmp_path / "home", mode="demo"), port=PORT, token="t"), base_url=ORIGIN)


@pytest.fixture
def snap(lake, client):
    """The same client once a research snapshot exists; the manifest it reads."""
    return build_research_snapshot(lake.home, knowledge_ts=datetime(2031, 1, 1, tzinfo=UTC))


def _arrow(r):
    assert r.headers["content-type"].startswith("application/vnd.apache.arrow.stream")
    return paipc.open_stream(io.BytesIO(r.content)).read_all().to_pandas()


def test_status_without_a_snapshot_says_so(client):
    d = client.get("/api/v1/lakehouse/status").json()["data"]
    assert d["batches"] == 3 and d["exclusions"] == []
    assert d["label"] == "RESEARCH_ONLY" and d["snapshot_id"] is None and d["snapshot_sha256"] is None and d["ex_post_columns"] == []
    assert {t["name"]: t["rows"] for t in d["tables"]}["bars_raw"] == 12 and "research_returns" in d["views"]
    assert client.get("/api/v1/lakehouse/status").headers["cache-control"] == "no-store"


def test_status_reports_the_real_snapshot_manifest(client, snap):
    d = client.get("/api/v1/lakehouse/status").json()["data"]
    assert client.get("/api/v1/lakehouse/table/securities").headers["x-lakehouse-snapshot"] != snap["snapshot_id"]
    assert d["snapshot_id"] == snap["snapshot_id"] and d["snapshot_sha256"] == snap["snapshot_sha256"]
    assert d["knowledge_ts"] == snap["knowledge_ts"] and d["excluded_batches"] == [] and d["ex_post_columns"] == ["ret_real", "ret_usd"]


def test_research_views_need_a_snapshot(client):
    for u in ("table/research_returns", "table/research_consensus", "export/research_returns"):
        r = client.get(f"/api/v1/lakehouse/{u}")
        assert r.status_code == 503 and r.json()["error"]["message"] == "no research snapshot yet"
    assert client.get("/api/v1/lakehouse/table/securities").headers["x-lakehouse-snapshot"].startswith("lake-")


def test_table_is_arrow_with_server_side_filters(client):
    r = client.get("/api/v1/lakehouse/table/securities")
    assert r.headers["x-research-label"] == "RESEARCH_ONLY" and r.headers["x-lakehouse-snapshot"].startswith("lake-")
    assert sorted(_arrow(r)["ticker"]) == ["AAA", "BBB"]
    df = _arrow(client.get("/api/v1/lakehouse/table/securities?isin=eg0002&columns=isin,ticker"))
    assert list(df.columns) == ["isin", "ticker"] and df["ticker"].tolist() == ["BBB"]
    assert len(_arrow(client.get("/api/v1/lakehouse/table/securities?limit=1"))) == 1
    assert _arrow(client.get("/api/v1/lakehouse/table/securities?from=2025-07-01")).empty


def test_research_views_read_the_snapshot_without_an_isin(client, snap):
    r = client.get("/api/v1/lakehouse/table/research_returns")
    assert r.headers["x-lakehouse-snapshot"] == snap["snapshot_id"]
    df = _arrow(r)
    assert set(df["isin"]) == {A, B} and {"ret_nominal", "ret_excess", "ret_real", "ret_usd", "flags"} <= set(df.columns)
    assert set(df["snapshot_id"]) == {snap["snapshot_id"]} and set(df["snapshot_sha256"]) == {snap["snapshot_sha256"]}
    one = _arrow(client.get("/api/v1/lakehouse/table/research_returns?isin=EG0001&columns=isin,trade_date,ret_nominal"))
    assert set(one["isin"]) == {A} and one["ret_nominal"].iloc[0] == pytest.approx(0.1)
    cons = _arrow(client.get("/api/v1/lakehouse/table/research_consensus?isin=EG0001&to=2025-01-03"))
    assert len(cons) == 3 and set(cons["tier"]) == {"C"}
    assert len(_arrow(client.get("/api/v1/lakehouse/table/research_returns?limit=2"))) == 2


@pytest.mark.parametrize("url,code", [
    ("/api/v1/lakehouse/table/bars_raw", 404), ("/api/v1/lakehouse/table/sqlite_master", 404),
    ("/api/v1/lakehouse/table/securities?isin=x;drop", 400), ("/api/v1/lakehouse/table/securities?limit=500001", 400),
    ("/api/v1/lakehouse/table/securities?limit=0", 400), ("/api/v1/lakehouse/table/securities?from=yesterday", 400),
    ("/api/v1/lakehouse/table/securities?columns=nope", 400), ("/api/v1/lakehouse/table/index_levels?isin=EG0001", 400),
    ("/api/v1/lakehouse/export/bars_raw", 404), ("/api/v1/lakehouse/export/securities?format=xlsx", 400)])
def test_refusals(client, url, code):
    r = client.get(url)
    assert r.status_code == code and r.json()["error"]["code"] in ("not_found", "bad_request")


def test_exports_csv_and_parquet_keep_the_filters(client):
    r = client.get("/api/v1/lakehouse/export/securities?format=csv&isin=EG0001")
    assert r.headers["content-disposition"] == 'attachment; filename="securities.csv"' and r.text.count("\n") == 2
    assert client.get("/api/v1/lakehouse/export/securities").headers["content-type"].startswith("text/csv")
    p = client.get("/api/v1/lakehouse/export/securities?format=parquet")
    assert p.headers["content-type"] == "application/vnd.apache.parquet"
    assert p.headers["content-disposition"].endswith('securities.parquet"') and pq.read_table(io.BytesIO(p.content)).num_rows == 2


def test_503_without_a_lakehouse_home(tmp_path, monkeypatch):
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(tmp_path / "nothing"))
    c = TestClient(create_app(load_settings(None, home=tmp_path / "h", mode="demo"), port=PORT, token="t"), base_url=ORIGIN)
    for u in ("status", "table/securities", "export/securities", "alpha-scanner"):
        r = c.get(f"/api/v1/lakehouse/{u}")
        assert r.status_code == 503 and r.json()["error"]["code"] == "lakehouse_unavailable" and "EGXLAB_LAKEHOUSE" in r.json()["error"]["message"]


def test_alpha_scanner_json_and_csv(client, snap):
    r = client.get("/api/v1/lakehouse/alpha-scanner?sort=mf_hrp&top_n=10&min_adv_egp=0&capital_egp=100000&max_sector_pct=30&exclude_thin_adv=false")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["label"] == "RESEARCH_ONLY" and d["snapshot_id"] == snap["snapshot_id"]
    assert d["sort"] == "mf_hrp" and d["capital_egp"] == 100000.0 and isinstance(d["rows"], list)
    assert "allocated_egp" in d and "est_total_fees_egp" in d and "sector_weights" in d
    assert "regime_bm_sma_dist_pct" in d and "shariah_pass_count" in d
    for row in d["rows"]:
        assert {"target_shares", "actual_egp", "est_fee_egp", "held_in_aer", "action", "delta_shares", "shariah_proxy"} <= set(row)
    assert client.get("/api/v1/lakehouse/alpha-scanner?sort=bad").status_code == 400
    assert client.get("/api/v1/lakehouse/alpha-scanner?max_sector_pct=2").status_code == 400
    assert client.get("/api/v1/lakehouse/alpha-scanner?mode=invalid").status_code == 400
    csv_r = client.get("/api/v1/lakehouse/alpha-scanner?format=csv&min_adv_egp=0&exclude_thin_adv=false")
    assert csv_r.status_code == 200 and "text/csv" in csv_r.headers["content-type"]
    assert csv_r.headers["x-lakehouse-snapshot"] == snap["snapshot_id"] and "target_shares" in csv_r.text
    assert "action" in csv_r.text and "delta_shares" in csv_r.text


def test_alpha_scanner_rebalance_shariah_and_aer_overlays(lake, snap, tmp_path, monkeypatch):
    import json
    import duckdb
    from egxlab.api import lakehouse_view as LAKE

    monkeypatch.setattr(LAKE, "sessions_behind", lambda d: (0, d))          # the synthetic bars count as current

    # Stage synthetic TradingView fundamentals with sector + BS fields
    enrich = tmp_path / "enrichment"
    enrich.mkdir()
    tv_rows = [
        {
            "symbol": "AAA", "sector": "Consumer Non-Durables", "industry": "Food: Major Diversified",
            "market_cap_basic": 1_000_000_000.0, "total_debt": 100_000_000.0, "cash_n_short_term_invest_fq": 50_000_000.0,
            "total_assets": 500_000_000.0, "net_income_fy": 40_000_000.0, "cash_f_operating_activities_ttm": 60_000_000.0,
            "current_ratio": 1.6, "price_earnings_ttm": 8.0, "return_on_equity": 18.0,
        },
        {
            "symbol": "BBB", "sector": "Finance", "industry": "Regional Banks",
            "market_cap_basic": 1_000_000_000.0, "total_debt": 50_000_000.0, "cash_n_short_term_invest_fq": 20_000_000.0,
            "total_assets": 2_000_000_000.0, "net_income_fy": 100_000_000.0, "cash_f_operating_activities_ttm": 120_000_000.0,
            "current_ratio": 0.9, "price_earnings_ttm": 5.0, "return_on_equity": 25.0,
        },
    ]
    (enrich / "tradingview_egypt_fundamentals.json").write_text(json.dumps({"rows": tv_rows}), encoding="utf-8")

    # Stage synthetic AER DuckDB with upcoming Ex-Dividend event and negative/material news
    aer_db = tmp_path / "aer.duckdb"
    con = duckdb.connect(str(aer_db))
    con.execute("CREATE TABLE events (event_id VARCHAR PRIMARY KEY, ticker VARCHAR, company_name VARCHAR, event_type VARCHAR, event_date DATE, amount_egp DECIMAL(10,4), notes VARCHAR)")
    con.execute("CREATE TABLE news (article_hash VARCHAR PRIMARY KEY, published_at TIMESTAMPTZ, source VARCHAR, ticker VARCHAR, headline VARCHAR, sentiment VARCHAR, is_material BOOLEAN, takeaway VARCHAR, url VARCHAR)")
    con.execute("INSERT INTO events VALUES ('e1', 'AAA', 'AAA Co', 'Ex-Dividend', '2025-01-20', 1.25, 'Div')")
    con.execute("INSERT INTO news VALUES ('n1', '2025-01-10T10:00:00Z', 'Mubasher', 'BBB', 'BBB hit by FX charge', 'Negative', TRUE, 't', 'https://x')")
    con.close()

    # Append a second securities batch (like a live rebuild) to prove ISIN deduplication works cleanly
    lake.append("securities", pd.DataFrame([{"source_id": "X2", "isin": A, "ticker": "AAA", "name": "AAA Co Updated",
                                            "first_trade_date": START, "last_trade_date": None, "status": "ACTIVE",
                                            "available_at": datetime(2025, 7, 1, tzinfo=UTC), "observed_at": None}]),
                source_id="X2", source_path="synthetic2", source_sha256="x2", recorded_at=datetime(2030, 1, 2, tzinfo=UTC))

    # Check shariah_only=true keeps AAA (PASS, Q4=4) and filters out BBB (FAIL_SECTOR)
    sh = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, shariah_only=True,
        aer_db_path=aer_db, enrichment_home=enrich,
    )
    assert [r.ticker for r in sh.rows] == ["AAA"] and sh.rows[0].name == "AAA Co Updated"
    assert sh.rows[0].shariah_proxy == "PASS" and sh.rows[0].quality_score_4 == 4
    assert any("vendor proxy only" in a for a in sh.risk_alerts)            # no filings: the pass must say where it came from
    assert sh.rows[0].upcoming_event and "Ex-Dividend 2025-01-20" in sh.rows[0].upcoming_event
    assert "EX_DIV" in sh.rows[0].flags and sh.upcoming_events_count == 1

    # Check rebalance diff: AAA held slightly below target (BUY), BBB held heavily above target (SELL), ZZZ held outside Top-N (EXIT)
    rebal = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, mode="rebalance", min_trade_egp=500.0,
        ledger_positions={"AAA": 10, "BBB": 5000, "ZZZ": 40}, ledger_cash_egp=12_000.0,
        aer_db_path=aer_db, enrichment_home=enrich,
    )
    by_tkr = {r.ticker: r for r in rebal.rows}
    assert by_tkr["AAA"].action == "BUY" and by_tkr["AAA"].delta_shares > 0
    assert by_tkr["BBB"].action == "SELL" and by_tkr["BBB"].delta_shares < 0
    assert by_tkr["BBB"].material_news_count == 1 and "NEG_NEWS" in by_tkr["BBB"].flags
    assert by_tkr["ZZZ"].action == "EXIT" and by_tkr["ZZZ"].delta_shares == -40
    assert rebal.rebalance_buy_egp > 0 and rebal.rebalance_sell_egp > 0 and rebal.rebalance_fees_egp > 0
    assert rebal.ledger_positions_count == 3 and rebal.ledger_cash_egp == 12_000.0

    # Check HTTP route forwards mode, shariah_only, and aer_db_path + scanner portfolio tracker endpoints
    holdings_file = tmp_path / "holdings.json"
    c = TestClient(create_app(
        load_settings(None, home=tmp_path / "h2", mode="demo"),
        port=PORT, token="t", enrichment_home=enrich, aer_db_path=aer_db, aer_holdings_path=holdings_file,
    ), base_url=ORIGIN)
    resp = c.get("/api/v1/lakehouse/alpha-scanner?mode=rebalance&min_adv_egp=0&exclude_thin_adv=false&max_sector_pct=100")
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["mode"] == "rebalance" and body["upcoming_events_count"] >= 1
    assert any("NEG_NEWS" in row["flags"] for row in body["rows"])

    # Save tracker positions, cash & exclude_tickers via POST /api/v1/actions/scanner-portfolio
    post_r = c.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": ORIGIN, "x-egx-session": "t"},
        json={"positions": {"AAA": 50}, "cash_egp": 25000.0, "excluded_tickers": ["BBB"]},
    )
    assert post_r.status_code == 200 and post_r.json()["data"]["positions"] == {"AAA": 50}
    get_r = c.get("/api/v1/research/scanner-portfolio")
    assert get_r.status_code == 200 and get_r.json()["data"]["excluded_tickers"] == ["BBB"]

    # Scanner uses saved Portfolio Tracker when ledger is empty and excludes BBB before HRP weighting
    tracked = c.get("/api/v1/lakehouse/alpha-scanner?mode=rebalance&min_adv_egp=0&exclude_thin_adv=false&max_sector_pct=100").json()["data"]
    assert tracked["ledger_source"] == "scanner_portfolio" and tracked["excluded_tickers"] == ["BBB"]
    assert [r["ticker"] for r in tracked["rows"]] == ["AAA"] and tracked["rows"][0]["current_shares"] == 50

    # Verify Finance real estate development stays eligible while Investment Managers fails sector check
    assert LAKE._shariah_proxy({
        "sector": "Finance", "industry": "Real Estate Development",
        "market_cap_basic": 1e9, "total_debt": 1e8, "cash_n_short_term_invest_fq": 1e8,
    })[0] == "PASS"
    assert LAKE._shariah_proxy({
        "sector": "Finance", "industry": "Investment Managers",
        "market_cap_basic": 1e9, "total_debt": 1e8, "cash_n_short_term_invest_fq": 1e8,
    })[0] == "FAIL_SECTOR"


def test_tv_eod_bars_cost_basis_backtest_and_daily_brief(lake, client, snap, tmp_path, monkeypatch):
    import json
    from egxlab.api import lakehouse_view as LAKE
    from egxlab.lakehouse.sources.bars_tv import append_tv_eod_bars, last_egx_session

    # 1. EGX calendar session resolution (Fri 2026-12-04 -> Thu 2026-12-03)
    assert last_egx_session(datetime(2026, 12, 4, 15, 0, tzinfo=UTC)) == date(2026, 12, 3)

    # 2. append_tv_eod_bars inserts matched RESEARCH_ONLY_VENDOR_EOD bar and stays idempotent on repeat
    tv_json = tmp_path / "tv.json"
    tv_json.write_text(json.dumps({
        "fetched_at_utc": "2026-12-03T13:30:00+00:00",
        "rows": [
            {"symbol": "AAA", "open": 15.0, "high": 15.8, "low": 14.9, "close": 15.5, "volume": 1200},
            {"symbol": "UNKNOWN", "close": 9.0, "volume": 100},
        ],
    }), encoding="utf-8")
    res1 = append_tv_eod_bars(lake.home, tv_json, session_date=date(2026, 12, 3))
    assert res1["matched_rows"] == 1 and res1["created"] is True
    con = lake.connect(read_only=True)
    try:
        tv_rows_db = con.execute(
            "SELECT ticker, source_id, source_flags FROM bars_raw WHERE trade_date = DATE '2026-12-03'"
        ).fetchall()
    finally:
        con.close()
    assert tv_rows_db == [("AAA", "TRADINGVIEW_EOD", "RESEARCH_ONLY_VENDOR_EOD")]
    res2 = append_tv_eod_bars(lake.home, tv_json, session_date=date(2026, 12, 3))
    assert res2["created"] is False

    # 3. Tracker cost basis, weighted-average BUY, SELL realized P&L, and holdings risk alerts
    monkeypatch.setattr(LAKE, "ROOT", tmp_path)
    (tmp_path / "aer" / "config").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(LAKE, "_ALPHA_CACHE", {})
    monkeypatch.setattr(LAKE, "_BACKTEST_CACHE", {})

    r_buy1 = client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": ORIGIN, "x-egx-session": "t"},
        json={"positions": {}, "cash_egp": 50000.0, "excluded_tickers": [], "log_fill": {"ticker": "AAA", "side": "BUY", "shares": 100, "price": 20.0, "fees": 10.0}},
    )
    assert r_buy1.status_code == 200
    d1 = r_buy1.json()["data"]
    assert d1["positions"] == {"AAA": 100} and d1["avg_costs"]["AAA"] == pytest.approx(20.1, abs=1e-4)

    r_buy2 = client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": ORIGIN, "x-egx-session": "t"},
        json={"positions": {}, "cash_egp": 50000.0, "excluded_tickers": [], "log_fill": {"ticker": "AAA", "side": "BUY", "shares": 100, "price": 24.0, "fees": 10.0}},
    )
    d2 = r_buy2.json()["data"]
    assert d2["positions"] == {"AAA": 200} and d2["avg_costs"]["AAA"] == pytest.approx(22.1, abs=1e-4)

    r_sell = client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": ORIGIN, "x-egx-session": "t"},
        json={"positions": {}, "cash_egp": 50000.0, "excluded_tickers": [], "log_fill": {"ticker": "AAA", "side": "SELL", "shares": 50, "price": 25.0, "fees": 5.0}},
    )
    d3 = r_sell.json()["data"]
    assert d3["positions"] == {"AAA": 150}
    assert d3["realized_pnl_egp"] == pytest.approx((25.0 - 22.1) * 50 - 5.0, abs=0.05)
    assert d3["total_fees_egp"] == pytest.approx(25.0, abs=0.05) and len(d3["trades"]) == 3

    # AAA last bar close (15) is >10% below avg cost (22.1) -> scanner surfaces risk_alerts & unrealized P&L
    rebal = client.get("/api/v1/lakehouse/alpha-scanner?mode=rebalance&min_adv_egp=0&exclude_thin_adv=false&max_sector_pct=100").json()["data"]
    assert rebal["rows"][0]["avg_cost_egp"] == pytest.approx(22.1, abs=1e-4)
    assert rebal["rows"][0]["unrealized_pnl_pct"] < -10.0
    assert any("AAA" in alert for alert in rebal["risk_alerts"])

    # 4. Walk-forward backtest, CSV export & structured daily action brief (.md export)
    bt = client.get("/api/v1/lakehouse/alpha-backtest?sort=mf_hrp&hedge_mode=sma10_50_50&min_adv_egp=0")
    bt_d = bt.json()["data"]
    assert bt.status_code == 200 and "usd" in bt_d and "nominal" in bt_d and "annual_returns" in bt_d
    bt_csv = client.get("/api/v1/lakehouse/alpha-backtest?sort=mf_hrp&hedge_mode=sma10_50_50&min_adv_egp=0&format=csv")
    assert bt_csv.status_code == 200 and "text/csv" in bt_csv.headers["content-type"]
    assert bt_csv.text.splitlines()[0] == "date,strat_nom,bm_nom,strat_real,strat_usd,bm_usd,dd_usd_pct,eq_weight"

    brief = client.get("/api/v1/research/daily-brief")
    brief_d = brief.json()["data"]
    assert brief.status_code == 200 and "# EGX Quant Lab" in brief_d["markdown"]
    assert isinstance(brief_d["rebalance_orders"], list) and isinstance(brief_d["shariah_picks"], list)
    assert isinstance(brief_d["risk_alerts"], list) and "tracker_note" in brief_d
    brief_md = client.get("/api/v1/research/daily-brief?format=md")
    assert brief_md.status_code == 200 and "text/markdown" in brief_md.headers["content-type"]
    assert "# EGX Quant Lab" in brief_md.text
    # Read-only GET must not persist daily_action_brief.md to disk; explicit persist=True writes it.
    brief_file = tmp_path / "home" / "reports" / "daily_action_brief.md"
    assert not brief_file.exists()
    LAKE.generate_daily_brief(home_dir=tmp_path / "home", mode_env="real", persist=True)
    assert brief_file.is_file()

    # 5. Customizable risk-alert thresholds persist in holdings.json and control stop-loss alerts
    upd = client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": ORIGIN, "x-egx-session": "t"},
        json={
            "positions": {"AAA": 150},
            "cash_egp": 40000.0,
            "excluded_tickers": [],
            "avg_costs": {"AAA": 22.1},
            "alert_drawdown_52w_pct": 15.0,
            "alert_stop_loss_pct": 40.0,
        },
    )
    assert upd.status_code == 200
    sp_get = client.get("/api/v1/research/scanner-portfolio").json()["data"]
    assert sp_get["alert_drawdown_52w_pct"] == 15.0 and sp_get["alert_stop_loss_pct"] == 40.0
    rebal_wide = client.get("/api/v1/lakehouse/alpha-scanner?mode=rebalance&min_adv_egp=0&exclude_thin_adv=false&max_sector_pct=100").json()["data"]
    assert not any("P&L" in a for a in rebal_wide["risk_alerts"])

    client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": ORIGIN, "x-egx-session": "t"},
        json={"positions": {"AAA": 150}, "cash_egp": 40000.0, "excluded_tickers": [], "avg_costs": {"AAA": 22.1}, "alert_drawdown_52w_pct": 12.0, "alert_stop_loss_pct": 20.0},
    )
    rebal_tight = client.get("/api/v1/lakehouse/alpha-scanner?mode=rebalance&min_adv_egp=0&exclude_thin_adv=false&max_sector_pct=100").json()["data"]
    assert any("AAA: P&L" in a for a in rebal_tight["risk_alerts"])

    # 6. Portfolio attribution, win-rate journal & equity curve endpoint + CSV
    perf_r = client.get("/api/v1/research/tracker-performance")
    assert perf_r.status_code == 200
    perf = perf_r.json()["data"]
    assert perf["trades_count"] == 3 and perf["closed_trades_count"] == 1 and perf["win_rate_pct"] == 100.0
    assert perf["realized_pnl_egp"] == pytest.approx((25.0 - 22.1) * 50 - 5.0, abs=0.05)
    assert perf["rows"][0]["ticker"] == "AAA" and perf["rows"][0]["shares"] == 150
    assert len(perf["equity_curve"]) >= 1
    perf_csv = client.get("/api/v1/research/tracker-performance?format=csv")
    assert perf_csv.status_code == 200 and "text/csv" in perf_csv.headers["content-type"]
    assert perf_csv.text.splitlines()[0] == "ts,side,ticker,shares,price,fees,realized_pnl,note"


def test_ops_notify_digest_and_redaction(tmp_path):
    import urllib.error
    from io import BytesIO
    from egxlab.api import contracts as A
    from egxlab.ops.notify import dispatch_daily_brief_notifications, format_brief_digest

    brief = A.DailyActionBrief(
        generated_at="2026-12-05T12:00:00Z",
        as_of_date="2026-12-03",
        snapshot_id="snap_1",
        regime_note="RISK-ON",
        regime_bm_sma_dist_pct=10.96,
        regime_breadth_126_pct=25.3,
        risk_alerts=["COMI: P&L -11.2%"],
        rebalance_orders=[
            A.BriefOrderItem(
                ticker="FWRY", action="BUY", delta_shares=500, close=17.9,
                trade_notional_egp=8950.0, hrp_weight_pct=15.0, shariah_proxy="PASS",
            )
        ],
        markdown="# brief",
    )
    txt = format_brief_digest(brief)
    assert "RISK-ON" in txt and "COMI: P&L -11.2%" in txt and "BUY +500 FWRY" in txt

    # Unconfigured env skips safely without external calls
    skipped = dispatch_daily_brief_notifications(brief, env={})
    assert skipped["telegram"]["status"] == "skipped" and skipped["email"]["status"] == "skipped"

    # Error never leaks bot_token; SMTP sends message cleanly
    secret_tok = "123456:SECRET_DO_NOT_LEAK"

    def fail_opener(_req, timeout=15.0):
        raise urllib.error.HTTPError(f"https://api.telegram.org/bot{secret_tok}/sendMessage", 401, "Unauthorized", {}, BytesIO())

    sent_mails = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15.0):
            self.host, self.port = host, port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self, *, context):
            assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED     # T-156

        def login(self, user, pwd):
            pass

        def send_message(self, msg):
            sent_mails.append(msg)

    res = dispatch_daily_brief_notifications(
        brief,
        env={
            "EGXLAB_TELEGRAM_BOT_TOKEN": secret_tok,
            "EGXLAB_TELEGRAM_CHAT_ID": "999",
            "EGXLAB_SMTP_HOST": "smtp.example.local",
            "EGXLAB_SMTP_PORT": "587",
            "EGXLAB_SMTP_USER": "u@example.local",
            "EGXLAB_SMTP_PASS": "pw",
            "EGXLAB_SMTP_TO": "dest@example.local",
        },
        telegram_opener=fail_opener,
        smtp_cls=FakeSMTP,
    )
    assert res["telegram"]["status"] == "failed" and secret_tok not in str(res)
    assert res["email"]["status"] == "sent" and len(sent_mails) == 1


def test_a_failed_shariah_check_never_fills_a_shariah_only_list(lake, snap, tmp_path, monkeypatch):    # T-156
    from egxlab.api import lakehouse_view as LAKE

    def boom(*_a, **_k):
        raise RuntimeError("fundamentals reader broke")
    monkeypatch.setattr(LAKE, "screen_lake", boom)
    LAKE._ALPHA_CACHE.clear()
    kw = dict(sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0, exclude_thin_adv=False, max_sector_pct=100.0,
              mode_env="demo", home_dir=tmp_path / "h")
    with pytest.raises(LAKE.Unavailable, match="Shariah"):
        LAKE.alpha_scanner(shariah_only=True, **kw)
    assert any("Shariah" in a for a in LAKE.alpha_scanner(shariah_only=False, **kw).risk_alerts)
    LAKE._ALPHA_CACHE.clear()


def test_the_nightly_brief_reads_the_app_home(tmp_path, monkeypatch):                                  # T-156
    from egxlab.api import lakehouse_view as LAKE
    from egxlab.ledger.tracker import default_portfolio_path

    home = tmp_path / "app_home"
    tracker = default_portfolio_path(settings=load_settings(home=str(home), mode="real"), mode="real")
    tracker.parent.mkdir(parents=True, exist_ok=True)
    tracker.write_text('{"positions": {"AAA": 100}, "cash_egp": 5000}', encoding="utf-8")
    monkeypatch.delenv("EGXLAB_AER_DB", raising=False)
    monkeypatch.setattr(LAKE, "generate_daily_brief", lambda **kw: kw)
    kw = LAKE.home_daily_brief(home, enrichment_home=tmp_path / "none")
    assert kw["ledger_positions"] == {"AAA": 100} and kw["ledger_cash_egp"] == 5000
    assert kw["home_dir"] == home and kw["aer_db_path"] == home / "aer.duckdb"
