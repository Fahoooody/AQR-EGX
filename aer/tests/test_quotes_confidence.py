"""Native AER package verification for quote session/confidence metadata (A06)."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import duckdb
import pandas as pd

from pipeline import refinery, sync

CAIRO = ZoneInfo("Africa/Cairo")


def test_aer_native_quotes_confidence_and_schema_migration(tmp_path):
    raw = pd.DataFrame([
        {"ticker": "EGX:COMI", "description": "CIB", "sector": "Finance", "close": 82.0, "change": 1.1, "volume": 10000, "market_cap_basic": 1e11, "price_earnings_ttm": 5.2, "dividends_yield_current": 3.0},
        {"ticker": "EGX:SUSP", "description": "Suspended", "sector": "Tech", "close": 5.0, "change": 0.0, "volume": 0, "market_cap_basic": 1e8, "price_earnings_ttm": 10.0, "dividends_yield_current": 0.0},
    ])
    ts_eod = datetime(2026, 12, 3, 15, 0, tzinfo=CAIRO)
    refined = refinery.refine_quotes(raw, updated_at=ts_eod)
    assert dict(zip(refined["ticker"], refined["confidence"])) == {"COMI": "MEDIUM_VENDOR_EOD", "SUSP": "STALE_SUSPENDED"}

    db = tmp_path / "aer.duckdb"
    with duckdb.connect(str(db), read_only=False) as con:
        sync.init_schema(con)
        sync.init_schema(con)
        assert sync.sync_quotes(con, raw_df=raw) == 2
        cols = {r[1] for r in con.execute("PRAGMA table_info('quotes')").fetchall()}
        assert {"source_id", "session_date", "confidence", "observed_at"}.issubset(cols)
