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
        persisted = con.execute("SELECT ticker, source_id, session_date, confidence FROM quotes ORDER BY ticker").fetchall()
        assert len(persisted) == 2 and persisted[0][1] == "TRADINGVIEW_SCANNER"

    # Standalone AER fallback respects Ramadan 13:30 close and 2026-10-08 holiday without src/ on sys.path
    ramadan_after = datetime(2026, 2, 25, 14, 0, tzinfo=CAIRO)
    r_ram = refinery.refine_quotes(raw, updated_at=ramadan_after)
    assert dict(zip(r_ram["ticker"], r_ram["confidence"]))["COMI"] == "MEDIUM_VENDOR_EOD"
    assert set(r_ram["session_date"]) == {date(2026, 2, 25)}

    holiday_ts = datetime(2026, 10, 8, 15, 0, tzinfo=CAIRO)
    r_hol = refinery.refine_quotes(raw, updated_at=holiday_ts)
    assert set(r_hol["session_date"]) == {date(2026, 10, 7)}
