"""Regression tests for T-155 deep backend audit fixes across research, quant, and portfolio."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pandas as pd
import pytest
from starlette.testclient import TestClient

from egxlab import contracts as C
from egxlab.api import lakehouse_view as LAKE
from egxlab.api.app import create_app
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.execution import scenarios as ES
from egxlab.lakehouse.pit import NoFundamentals, fundamentals_asof
from egxlab.lakehouse.research_snapshot import build_research_snapshot
from egxlab.lakehouse.store import Lakehouse
from egxlab.ledger.book import read_audited_book
from egxlab.ledger.writer import LedgerWriter

UTC = timezone.utc


def test_execution_profile_to_cost_assumptions_preserves_all_terms() -> None:
    ep = ES.ExecutionProfile(
        profile_id="exec-test-t155",
        label="SCENARIO: full terms",
        basis="SCENARIO",
        effective_from=date(2025, 1, 1),
        fee_profile="owner-flat-egp2",
        half_spread_bps=Decimal("10"),
        slippage_bps=Decimal("5"),
        impact_bps_at_full_volume=Decimal("20"),
        linear_impact_bps=Decimal("12.5"),
        cash_reserve_pct=Decimal("4"),
        min_trade_egp=Decimal("750"),
        settlement_days=2,
        version="1",
        excluded=("COMI",),
        provenance="SCENARIO_TEST",
    )
    ca = ep.to_cost_assumptions()
    assert ca.linear_impact_bps == 12.5
    assert ca.cash_reserve_pct == 4.0
    assert ca.min_trade_egp == 750.0
    assert ca.settlement_days == 2
    assert ca.effective_from == "2025-01-01"
    assert ca.excluded == ("COMI",)
    cost_map = ca.order_cost(10_000.0, participation=0.25)
    # linear_impact = 10000 * 12.5/1e4 * 0.25 = 3.125; sqrt_impact = 10000 * 20/1e4 * 0.5 = 10.0 -> impact=13.125
    assert cost_map["impact"] == pytest.approx(13.125, abs=1e-6)


def test_pit_excludes_period_identity_failed() -> None:
    con = duckdb.connect(":memory:")
    try:
        con.execute(
            """
            CREATE TABLE fundamentals (
                isin VARCHAR, ticker VARCHAR, fiscal_period_end DATE, period_type VARCHAR,
                statement VARCHAR, line_item VARCHAR, value DOUBLE, currency VARCHAR,
                unit_multiplier DOUBLE, consolidated BOOLEAN, document_sha256 VARCHAR,
                page INT, source_label VARCHAR, extraction_method VARCHAR,
                check_status VARCHAR, source_flags VARCHAR, available_at TIMESTAMPTZ,
                observed_at TIMESTAMPTZ, row_sha256 VARCHAR
            )
            """
        )
        t0 = datetime(2025, 3, 1, tzinfo=UTC)
        con.execute(
            """
            INSERT INTO fundamentals VALUES
            ('EG01', 'AAA', DATE '2024-12-31', 'FY', 'IS', 'revenue', 100.0, 'EGP', 1.0, TRUE, 'd1', 1, 'rev', 'pdf', 'PERIOD_IDENTITY_FAILED', NULL, ?, ?, 'h1')
            """,
            [t0, t0],
        )
        with pytest.raises(NoFundamentals):
            fundamentals_asof(con, datetime(2025, 4, 1, tzinfo=UTC))
    finally:
        con.close()


def test_read_audited_book_handles_split_multiplier_and_correction_chains(tmp_path: Path) -> None:
    st = load_settings(None, home=tmp_path / "home", mode="demo")
    with Store.open(st.db_path) as s:
        s.put(C.SecurityVersion(
            security_id="EG0001",
            valid_from=date(2025, 1, 1),
            ticker="AAA",
            name_en="AAA Co",
            origin=C.Origin.DEMO,
        ), id_field="security_id")
        lw = LedgerWriter(s)
        lw.append(C.LedgerEvent(
            event_id="dep1",
            lane=C.Lane.ACTUAL,
            account_id=st.account_id,
            event_type=C.LedgerEventType.CASH_DEPOSIT,
            event_date=date(2025, 1, 2),
            recorded_at=datetime(2025, 1, 2, tzinfo=UTC),
            amount=Decimal("10000"),
            origin=C.Origin.DEMO,
        ))
        lw.append(C.LedgerEvent(
            event_id="buy1",
            lane=C.Lane.ACTUAL,
            account_id=st.account_id,
            event_type=C.LedgerEventType.BUY_FILL,
            event_date=date(2025, 1, 3),
            recorded_at=datetime(2025, 1, 3, tzinfo=UTC),
            settlement_date=date(2025, 1, 3),
            security_id="EG0001",
            quantity=Decimal("100"),
            price=Decimal("40"),
            origin=C.Origin.DEMO,
        ))
        # Multi-hop correction: c1 cancels buy1, then c2 restores buy1!
        lw.append(C.LedgerEvent(
            event_id="c1",
            lane=C.Lane.ACTUAL,
            account_id=st.account_id,
            event_type=C.LedgerEventType.CORRECTION,
            event_date=date(2025, 1, 4),
            recorded_at=datetime(2025, 1, 4, tzinfo=UTC),
            reference_id="buy1",
            origin=C.Origin.DEMO,
        ))
        lw.append(C.LedgerEvent(
            event_id="c2",
            lane=C.Lane.ACTUAL,
            account_id=st.account_id,
            event_type=C.LedgerEventType.CORRECTION,
            event_date=date(2025, 1, 5),
            recorded_at=datetime(2025, 1, 5, tzinfo=UTC),
            reference_id="c1",
            origin=C.Origin.DEMO,
        ))
        # Split multiplier 1.5x stored in price (must multiply 100 -> 150, NOT add 100 -> 200!)
        lw.append(C.LedgerEvent(
            event_id="sp1",
            lane=C.Lane.ACTUAL,
            account_id=st.account_id,
            event_type=C.LedgerEventType.SHARE_ADJUSTMENT,
            event_date=date(2025, 1, 6),
            recorded_at=datetime(2025, 1, 6, tzinfo=UTC),
            security_id="EG0001",
            quantity=Decimal("100"),
            price=Decimal("1.5"),
            origin=C.Origin.DEMO,
        ))

    with Store.open_readonly(st.db_path) as ro:
        res = read_audited_book(ro, account_id=st.account_id, mode="demo", as_of=date(2025, 1, 10))
    assert res["positions"] == {"AAA": 150}
    assert res["cash_settled"] == pytest.approx(6000.0)


def test_scanner_split_adjusted_high_active_last_trade_date_and_non_finite_params(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(LAKE, "_ALPHA_CACHE", {})
    monkeypatch.setattr(LAKE, "_BACKTEST_CACHE", {})
    home_dir = tmp_path / "home"
    lake = Lakehouse.create(home_dir / "lakehouse")

    days = [d.date() for d in pd.bdate_range("2025-01-01", periods=80, freq="B")]
    bars = []
    for idx, d in enumerate(days):
        # 4x split halfway through for EG0001 (close drops 100 -> 25 with split_factor=4.0)
        for isin, tkr in (("EG0001", "SPLT"), ("EG0002", "BBB"), ("EG0003", "CCC")):
            if isin == "EG0001":
                px = 100.0 if idx < 40 else 25.0
            else:
                px = round(20.0 + idx * 0.1 + (0.3 if (idx % 3 == 0) else -0.15), 2)
            bars.append({
                "source_id": "S1", "isin": isin, "ticker": tkr, "trade_date": d,
                "open": Decimal(str(px)), "high": Decimal(str(px)), "low": Decimal(str(px)),
                "close": Decimal(str(px)), "volume": 500_000, "value": None, "currency": "EGP",
                "price_basis": "RAW", "source_flags": None,
                "available_at": datetime(d.year, d.month, d.day, 16, 0, tzinfo=UTC), "observed_at": None,
            })
    rec_ts = datetime(2025, 6, 1, tzinfo=UTC)
    lake.append("bars_raw", pd.DataFrame(bars), source_id="S1", source_path="b", source_sha256="b1", recorded_at=rec_ts)
    lake.append("corporate_actions", pd.DataFrame([
        {
            "source_id": "CA", "isin": "EG0001", "ex_date": days[40],
            "kind": "SPLIT", "split_factor": Decimal("4.0"), "cash_amount": None, "currency": "EGP",
            "source_flags": None,
            "available_at": datetime(days[40].year, days[40].month, days[40].day, 8, 0, tzinfo=UTC),
            "observed_at": None,
        }
    ]), source_id="CA", source_path="ca", source_sha256="ca1", recorded_at=rec_ts)
    # All securities are ACTIVE, even though last_trade_date < final session (simulating TV EOD lag!)
    lake.append("securities", pd.DataFrame([
        {
            "source_id": "EX", "isin": isin, "ticker": tkr, "name": tkr,
            "first_trade_date": date(2024, 1, 1), "last_trade_date": days[-3], "status": "ACTIVE",
            "available_at": datetime(2025, 1, 1, tzinfo=UTC), "observed_at": None,
        }
        for isin, tkr in (("EG0001", "SPLT"), ("EG0002", "BBB"), ("EG0003", "CCC"))
    ]), source_id="EX", source_path="sec", source_sha256="s1", recorded_at=rec_ts)

    build_research_snapshot(lake.home, knowledge_ts=rec_ts)

    aer_db = tmp_path / "aer.duckdb"
    with duckdb.connect(str(aer_db), read_only=False) as con:
        con.execute("CREATE TABLE events (ticker VARCHAR, event_type VARCHAR, event_date DATE, amount_egp DOUBLE, published_at TIMESTAMPTZ)")
        con.execute("CREATE TABLE news (ticker VARCHAR, published_at TIMESTAMPTZ, headline VARCHAR, sentiment VARCHAR, is_material BOOLEAN)")
        con.execute("INSERT INTO news VALUES ('SPLT', ?, 'Bearing down', 'Bearish', FALSE)", [datetime(days[-1].year, days[-1].month, days[-1].day, 12, 0, tzinfo=UTC)])

    sc = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0,
        aer_db_path=aer_db, mode_env="demo", home_dir=home_dir,
    )
    assert sc.universe_count == 3
    splt_row = next(r for r in sc.rows if r.ticker == "SPLT")
    # Split-adjusted 52W ratio must be ~100% (not 25%!) and Bearish sentiment must flag NEG_NEWS
    assert splt_row.pct_of_52w_high >= 99.0
    assert "NEG_NEWS" in splt_row.flags

    # API rejects non-finite params with HTTP 400 instead of HTTP 500
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(lake.home))
    app = create_app(load_settings(None, home=home_dir, mode="demo"), port=8822, token="tok")
    c = TestClient(app, base_url="http://127.0.0.1:8822")
    r_inf = c.get("/api/v1/lakehouse/alpha-backtest?rt_cost_bps=inf&start_date=2025-01-01")
    assert r_inf.status_code == 400
    r_nan = c.get("/api/v1/lakehouse/alpha-scanner?min_adv_egp=nan")
    assert r_nan.status_code == 400


def test_unified_refresh_latest_snapshot_advances_watermark_and_uses_cairo_quota_day(tmp_path: Path) -> None:
    from egxlab.staging.core import EgxCalendar
    from egxlab.staging.unified_refresh import DomainTaskResult, UnifiedRefreshCoordinator

    cal = EgxCalendar.load()
    coord = UnifiedRefreshCoordinator(tmp_path / "refresh")
    st = coord.load_checkpoint()
    st["domains"]["prices"]["last_ok_date"] = "2026-12-01"
    st["domains"]["prices"]["pending_missed_days"] = ["2026-12-02"]
    coord.save_checkpoint(st)

    summary = coord.run_cycle(
        {
            "prices": lambda _d, _c: DomainTaskResult(
                status="OK",
                processed_dates=("2026-12-03",),
                source="tradingview",
                quota_used=1,
            )
        },
        target_date=date(2026, 12, 3),
        calendar=cal,
        domain_sources={"prices": "tradingview"},
        latest_snapshot_domains=("prices",),
    )
    assert summary["domains"]["prices"]["status"] == "OK"
    cp = coord.load_checkpoint()
    assert cp["domains"]["prices"]["last_ok_date"] == "2026-12-03"
    assert cp["domains"]["prices"]["pending_missed_days"] == []
    assert cp["domains"]["prices"]["unbackfillable_gaps"] == ["2026-12-02"]
    assert cp["quotas_used"]  # Cairo date bucket populated


def test_tv_scanner_writes_superset_without_clobbering_and_archives_pit_snapshot(tmp_path: Path) -> None:
    from egxlab.market.live_feed.tv_scanner import collect_and_write_tv_fundamentals

    enrich = tmp_path / "enrichment"
    enrich.mkdir()
    seed = {
        "rows": [{"symbol": "COMI", "tv_symbol": "EGX:COMI", "custom_flag": "keep_me", "total_debt": 1234.0}]
    }
    (enrich / "tradingview_egypt_fundamentals.json").write_text(json.dumps(seed), encoding="utf-8")

    def fake_post(url: str, *, method: str, body: bytes, headers: dict[str, str]):
        req = json.loads(body.decode("utf-8"))
        cols = req["columns"]
        vals = [None] * len(cols)
        vals[cols.index("close")] = 91.5
        if "name" in cols:
            vals[cols.index("name")] = "COMI"
        return 200, json.dumps({"totalCount": 1, "data": [{"s": "EGX:COMI", "d": vals}]}).encode("utf-8")

    tv_path, out_doc = collect_and_write_tv_fundamentals(
        enrich,
        columns=("name", "close"),
        post_fn=fake_post,
    )
    assert tv_path.is_file()
    assert out_doc["rows"][0]["close"] == 91.5
    assert out_doc["rows"][0]["total_debt"] == 1234.0
    assert out_doc["rows"][0]["custom_flag"] == "keep_me"
    pit_snaps = list((enrich / "tv_snapshots").glob("tv_egx_*.json"))
    assert len(pit_snaps) == 1


def test_demo_collector_isolation_and_api_health_and_aer(tmp_path: Path) -> None:
    from egxlab.api.app import WRITE_ACTIONS

    home_dir = tmp_path / "demo_home"
    collector_root = tmp_path / "real_collector"
    (collector_root / "captures").mkdir(parents=True)
    app = create_app(load_settings(None, home=home_dir, mode="demo"), port=8825, token="tok-demo", collector_root=collector_root)
    client = TestClient(app, base_url="http://127.0.0.1:8825")

    assert "short-compare" not in WRITE_ACTIONS
    r_sc = client.post(
        "/api/v1/research/short-compare",
        json={"profile_id": "x", "strategy": "s", "initial_equity_egp": "1000", "sessions": []},
    )
    assert r_sc.status_code == 403
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    assert r_health.json()["mode"] == "demo"

    r_cu = client.get("/api/v1/collection/catch-up")
    assert r_cu.status_code == 200
    assert r_cu.json()["data"]["state"] == "UNAVAILABLE"

    r_aer = client.get("/api/v1/research/aer")
    assert r_aer.status_code == 200
    assert r_aer.json()["data"]["status"] == "UNAVAILABLE"

    r_sync = client.post(
        "/api/v1/actions/aer-sync",
        json={"quotes_only": True},
        headers={"origin": "http://127.0.0.1:8825", "x-egx-session": "tok-demo"},
    )
    assert r_sync.status_code == 200
    assert r_sync.json()["data"]["ok"] is False


def test_hydrogen_new_tools_model_404_fallback_and_arabic_privacy(tmp_path: Path) -> None:
    from egxlab.agents.hydrogen import HydrogenUpstreamError
    from egxlab.api import contracts as A

    st = load_settings(None, home=tmp_path / "demo_h", mode="demo")
    collector_root = tmp_path / "col"
    collector_root.mkdir()
    calls: list[str] = []

    def fake_post(payload: dict, _api_key: str) -> dict:
        calls.append(str(payload.get("model")))
        if len(calls) == 1:
            raise HydrogenUpstreamError("HTTP 404 model unavailable", status_code=404)
        return {"id": "int_fb", "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Fallback ok."}]}]}

    app = create_app(st, port=8826, token="tok-h", collector_root=collector_root)
    hs = app.state.hydrogen
    hs._http_post = fake_post
    assert hs.collector_root is None
    tool_names = {t.name for t in hs._tool_defs}
    assert {"get_market_pulse", "get_aer_overview", "get_tracker_performance", "get_lakehouse_status"} <= tool_names

    # Arabic private prompt stays strictly local without hitting fake_post
    ar_out = hs.chat(A.HydrogenChatIn(message="رصيد محفظتي واسهمي"))
    assert calls == []
    assert ar_out.mode == "local_command"

    # Non-private prompt falls back automatically on HTTP 404 model error
    pub_out = hs.chat(A.HydrogenChatIn(message="What is the market status?"))
    assert len(calls) == 2
    assert pub_out.reply == "Fallback ok."
    assert pub_out.model != calls[0]

    # _tool_get_tracker_performance uses mode_env and summarizes total_equity_egp / twrr_pct cleanly
    from egxlab.agents.hydrogen import _ExecutionContext, _summarize_tool_result
    tp_out = hs._tool_get_tracker_performance({}, _ExecutionContext(allow_live_quota=False, ui_actions=[], is_cloud=False))
    assert tp_out["ok"] is True
    assert "total_equity_egp" in tp_out
    summary = _summarize_tool_result("get_tracker_performance", {"total_equity_egp": 125000.0, "twrr_pct": 14.2})
    assert "equity=125000.0" in summary and "twr=14.2%" in summary


def test_aer_db_non_destructive_migration_and_root_import(tmp_path: Path) -> None:
    import importlib
    import duckdb
    from egxlab.market.live_feed import maybe_migrate_legacy_aer_db

    src_db = tmp_path / "legacy_aer.duckdb"
    with duckdb.connect(str(src_db), read_only=False) as con:
        con.execute("CREATE TABLE quotes (ticker VARCHAR PRIMARY KEY)")
        con.execute("INSERT INTO quotes VALUES ('COMI')")

    demo_dst = tmp_path / "demo_home" / "aer.duckdb"
    assert maybe_migrate_legacy_aer_db(demo_dst, mode="demo", legacy_path=src_db) is False
    assert not demo_dst.exists()

    real_dst = tmp_path / "real_home" / "aer.duckdb"
    assert maybe_migrate_legacy_aer_db(real_dst, mode="real", legacy_path=src_db) is True
    assert real_dst.is_file() and src_db.is_file()
    with duckdb.connect(str(real_dst), read_only=True) as con:
        assert con.execute("SELECT ticker FROM quotes").fetchall() == [("COMI",)]

    # Root-level package import of legacy aer.pipeline alias works cleanly
    mod = importlib.import_module("aer.pipeline.sync")
    assert hasattr(mod, "sync_all")
