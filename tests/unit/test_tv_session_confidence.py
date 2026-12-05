"""Batch 3 A06 tests: TradingView session identification, intraday refusal, stale/suspended confidence, and AER quotes metadata."""
from datetime import date, datetime, timezone
import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab.identity.master import add_version
from egxlab.lakehouse.store import Lakehouse
from egxlab.lakehouse.sources.bars_tv import (
    append_tv_eod_bars,
    classify_tv_observation,
    last_egx_session,
)
from egxlab.staging.core import CAIRO, EgxCalendar


def test_last_egx_session_respects_ramadan_1330_close():
    cal = EgxCalendar.load()
    # Ramadan session day 2026-02-25 closes at 13:30 Cairo (UTC+2 => 11:30 UTC)
    before_close = datetime(2026, 2, 25, 13, 29, tzinfo=CAIRO).astimezone(timezone.utc)
    at_close = datetime(2026, 2, 25, 13, 30, tzinfo=CAIRO).astimezone(timezone.utc)
    assert last_egx_session(before_close, calendar=cal) == date(2026, 2, 24)
    assert last_egx_session(at_close, calendar=cal) == date(2026, 2, 25)


def test_classify_tv_observation_never_labels_intraday_or_zero_volume_as_verified_eod():
    cal = EgxCalendar.load()
    intraday_utc = datetime(2026, 12, 3, 12, 0, tzinfo=CAIRO).astimezone(timezone.utc)
    after_close_utc = datetime(2026, 12, 3, 15, 0, tzinfo=CAIRO).astimezone(timezone.utc)

    c_intra = classify_tv_observation({"symbol": "COMI", "volume": 50000}, observed_at_utc=intraday_utc, calendar=cal)
    assert c_intra["confidence"] == "LOW_INTRADAY"
    assert c_intra["source_flags"] == "RESEARCH_ONLY_INTRADAY_UNVERIFIED"
    assert c_intra["is_completed_session"] is False

    c_susp = classify_tv_observation({"symbol": "COMI", "volume": 0}, observed_at_utc=after_close_utc, calendar=cal, session_date=date(2026, 12, 3))
    assert c_susp["confidence"] == "STALE_SUSPENDED"
    assert c_susp["source_flags"] == "RESEARCH_ONLY_STALE_SUSPENDED"
    assert c_susp["is_stale_or_suspended"] is True

    c_eod = classify_tv_observation({"symbol": "COMI", "volume": 1000}, observed_at_utc=after_close_utc, calendar=cal, session_date=date(2026, 12, 3))
    assert c_eod["confidence"] == "MEDIUM_VENDOR_EOD"
    assert c_eod["source_flags"] == "RESEARCH_ONLY_VENDOR_EOD"
    assert c_eod["is_completed_session"] is True


def test_append_tv_eod_bars_blocks_intraday_by_default_and_tags_stale_rows(tmp_path):
    lake = Lakehouse.create(tmp_path / "lake")
    sec_df = pd.DataFrame([
        {
            "source_id": "SRC",
            "isin": "EGS0001",
            "ticker": "COMI",
            "name": "CIB",
            "first_trade_date": date(2020, 1, 1),
            "last_trade_date": None,
            "status": "ACTIVE",
            "available_at": datetime(2025, 1, 1, tzinfo=timezone.utc),
            "observed_at": None,
        },
        {
            "source_id": "SRC",
            "isin": "EGS0002",
            "ticker": "SUSP",
            "name": "Susp",
            "first_trade_date": date(2020, 1, 1),
            "last_trade_date": None,
            "status": "ACTIVE",
            "available_at": datetime(2025, 1, 1, tzinfo=timezone.utc),
            "observed_at": None,
        },
    ])
    lake.append("securities", sec_df, source_id="SRC", source_path="synthetic", source_sha256="x", recorded_at=datetime(2025, 1, 1, tzinfo=timezone.utc))

    # Intraday capture at 12:00 Cairo (10:00 UTC) must be blocked by default from masquerading as EOD
    tv_intra = tmp_path / "tv_intra.json"
    tv_intra.write_text(
        json.dumps({
            "fetched_at_utc": datetime(2026, 12, 3, 12, 0, tzinfo=CAIRO).astimezone(timezone.utc).isoformat(),
            "rows": [{"symbol": "COMI", "close": 80.0, "volume": 5000}],
        }),
        encoding="utf-8",
    )
    blocked = append_tv_eod_bars(lake.home, tv_intra)
    assert blocked["matched_rows"] == 0
    assert blocked["confidence"] == "LOW_INTRADAY"
    assert blocked["skipped_intraday"] == 1

    # Completed session with mixed liquid + 0-volume row tags STALE_SUSPENDED on 0-volume row
    tv_eod = tmp_path / "tv_eod.json"
    tv_eod.write_text(
        json.dumps({
            "fetched_at_utc": datetime(2026, 12, 3, 15, 0, tzinfo=CAIRO).astimezone(timezone.utc).isoformat(),
            "rows": [
                {"symbol": "COMI", "close": 81.0, "volume": 5000},
                {"symbol": "SUSP", "close": 12.0, "volume": 0},
            ],
        }),
        encoding="utf-8",
    )
    ok_res = append_tv_eod_bars(lake.home, tv_eod)
    assert ok_res["matched_rows"] == 2
    assert ok_res["stale_or_suspended_rows"] == 1
    con = lake.connect(read_only=True)
    try:
        rows = con.execute("SELECT ticker, source_flags FROM bars_raw ORDER BY ticker").fetchall()
    finally:
        con.close()
    assert rows == [("COMI", "RESEARCH_ONLY_VENDOR_EOD"), ("SUSP", "RESEARCH_ONLY_STALE_SUSPENDED")]


def test_aer_refinery_and_sync_preserve_source_session_and_confidence(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from egxlab.staging.core import ROOT

    monkeypatch.syspath_prepend(str(ROOT / "aer"))
    # Avoid optional aer-only genai/bs4 imports in main egx-py312 env when importing sync
    monkeypatch.setitem(sys.modules, "pipeline.hydrogen_brain", SimpleNamespace(NewsPromptInput=object, summarize_disclosure_pdf=lambda *a, **k: None))
    monkeypatch.setitem(sys.modules, "pipeline.radar", SimpleNamespace(RawNewsItem=object, RawDisclosureLink=object, fetch_egx_quotes=lambda: pd.DataFrame(), discover_news=lambda: [], discover_disclosures=lambda: [], discover_local_pdfs=lambda *a: []))
    from pipeline import refinery, sync

    db = tmp_path / "aer.duckdb"
    raw = pd.DataFrame([
        {"ticker": "EGX:COMI", "description": "CIB", "sector": "Finance", "close": 82.0, "change": 1.1, "volume": 10000, "market_cap_basic": 1e11, "price_earnings_ttm": 5.2, "dividends_yield_current": 3.0},
        {"ticker": "EGX:SUSP", "description": "Suspended", "sector": "Tech", "close": 5.0, "change": 0.0, "volume": 0, "market_cap_basic": 1e8, "price_earnings_ttm": 10.0, "dividends_yield_current": 0.0},
    ])
    ts_intra = datetime(2026, 12, 3, 12, 0, tzinfo=CAIRO)
    refined_intra = refinery.refine_quotes(raw, updated_at=ts_intra)
    assert set(refined_intra["confidence"]) == {"LOW_INTRADAY"}
    assert set(refined_intra["source_id"]) == {"TRADINGVIEW_SCANNER"}
    assert set(refined_intra["session_date"]) == {date(2026, 12, 3)}

    ts_eod = datetime(2026, 12, 3, 15, 0, tzinfo=CAIRO)
    refined_eod = refinery.refine_quotes(raw, updated_at=ts_eod)
    conf_by_tkr = dict(zip(refined_eod["ticker"], refined_eod["confidence"]))
    assert conf_by_tkr == {"COMI": "MEDIUM_VENDOR_EOD", "SUSP": "STALE_SUSPENDED"}

    # Pre-create legacy quotes table missing the 4 metadata columns, then verify migration + persisted values
    with duckdb.connect(str(db), read_only=False) as con:
        con.execute(
            """
            CREATE TABLE quotes (
                ticker VARCHAR PRIMARY KEY,
                name VARCHAR,
                sector VARCHAR,
                close DOUBLE,
                change_pct DOUBLE,
                volume BIGINT,
                market_cap DOUBLE,
                pe_ttm DOUBLE,
                div_yield DOUBLE,
                updated_at TIMESTAMPTZ
            )
            """
        )
        sync.init_schema(con)
        sync.init_schema(con)
        written = sync.sync_quotes(con, raw_df=raw)
        assert written == 2
        cols = {r[1] for r in con.execute("PRAGMA table_info('quotes')").fetchall()}
        assert {"source_id", "session_date", "confidence", "observed_at"}.issubset(cols)
        persisted = con.execute("SELECT ticker, source_id, session_date, confidence FROM quotes ORDER BY ticker").fetchall()
        assert len(persisted) == 2
        assert persisted[0][1] == "TRADINGVIEW_SCANNER"
        assert persisted[0][3] in ("MEDIUM_VENDOR_EOD", "LOW_INTRADAY")
        assert persisted[1][1] == "TRADINGVIEW_SCANNER"
        assert persisted[1][3] in ("STALE_SUSPENDED", "LOW_INTRADAY")
