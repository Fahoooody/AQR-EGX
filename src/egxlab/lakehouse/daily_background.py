"""Nightly refresh of the background tables that have a machine-readable source: TradingView market cap and share counts (the file
already on disk), USD/EGP and gold (one Yahoo request each), and the gold gram parity derived from both. Insider bulletins and
filings come from PDFs the owner saves, and the IMF series are published months late: they are not refreshed here, and
`background_note` says how old they are."""
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from .asof import macro_asof
from .sources import derived as D
from .sources import macro as M
from .sources import tv_fundamentals as TV
from .sources import yahoo_series as Y
from .store import Lakehouse

# (label, query for the newest content date, days until it counts as old). Content dates, not import dates.
_AGES = [
    ("insider trades", "SELECT max(session_date) FROM insider_trades", 30),
    ("company filings", "SELECT max(CAST(available_at AS DATE)) FROM fundamentals", 120),
    ("news tone", "SELECT max(CAST(available_at AS DATE)) FROM text_sentiment", 14),
    ("market caps", "SELECT max(as_of_date) FROM fundamentals_snapshot", 7),
    ("USD/EGP", "SELECT max(period_date) FROM macro_series WHERE series_id = 'EG.USDEGP.DAILY'", 7),
    ("gold", "SELECT max(period_date) FROM macro_series WHERE series_id = 'EG.GOLD21K.EGP_GRAM_PARITY'", 7),
    ("inflation", "SELECT max(period_date) FROM macro_series WHERE series_id = 'EG.CPI.INDEX'", 100),
    ("T-bill yield", "SELECT max(period_date) FROM macro_series WHERE series_id = 'EG.TBILL.YIELD.MONTHLY'", 100),
]


def background_note(con, today: date) -> str | None:
    """One line naming the background data that is older than it should be, or None."""
    old = []
    for label, sql, limit in _AGES:
        try:
            newest = con.execute(sql).fetchone()[0]
        except Exception:  # noqa: BLE001 - a small lake without this table has nothing to be old
            continue
        if newest is not None and (today - pd.Timestamp(newest).date()).days > limit:
            old.append(f"{label} to {pd.Timestamp(newest).date()}")
    return f"Older background data: {', '.join(old)}." if old else None


def _new_dates(lake: Lakehouse, df: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Rows for finished days the lake does not hold yet. Every download repeats the whole history, and a value that was only
    seen later must not replace what was known on its day."""
    con = lake.connect()
    try:
        have = macro_asof(con, now)
    finally:
        con.close()
    known = set(zip(have["series_id"], pd.to_datetime(have["period_date"]).dt.date))
    keep = [(s, pd.Timestamp(d).date()) not in known and a <= o
            for s, d, a, o in zip(df["series_id"], df["period_date"], df["available_at"], df["observed_at"])]
    return df[keep].reset_index(drop=True)


def _some(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        raise ValueError("the answer has no prices")
    return df


def refresh_background(home, *, tv_json: Path, raw_dir: Path, recorded_at: datetime, fetch: bool = True) -> tuple[dict, list[str]]:
    """(rows added per source, errors). One source failing does not stop the others."""
    lake, raw_dir, added, errors = Lakehouse.create(Path(home)), Path(raw_dir), {}, []
    stamp = recorded_at.strftime("%Y%m%dT%H%M%SZ")

    def put(name, table, source_id, build):
        try:
            df, path, sha = build()
            added[name] = lake.append(table, df, source_id=source_id, source_path=str(path), source_sha256=sha,
                                      recorded_at=recorded_at, only_new=True).row_count if len(df) else 0
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {type(exc).__name__}: {exc}"[:200])

    def market_caps():
        con = lake.connect()
        try:
            sec = con.execute("SELECT isin, ticker, name FROM securities").df()
        finally:
            con.close()
        return TV.fundamentals_rows(tv_json, TV.ticker_to_isin(sec))[0], tv_json, M.file_meta(tv_json)[0]

    def usd():
        path = raw_dir / f"EGP=X_{stamp}.json"
        sha = M.fetch_yahoo_fx(path, now=recorded_at)
        return _new_dates(lake, _some(M.yahoo_fx_rows(path)), recorded_at), path, sha

    def gold():
        path = raw_dir / f"GC=F_{stamp}.json"
        sha = Y.fetch_chart("GC=F", path, now=recorded_at)
        df = Y.macro_rows(path, "GLOBAL.GOLD.USD_OZ", "usd_per_oz", "YAHOO_MARKET", "USD")
        return _new_dates(lake, _some(df), recorded_at), path, sha

    def parity():
        con = lake.connect()
        try:
            df = D.gold_parity(con, recorded_at)
        finally:
            con.close()
        return _new_dates(lake, df, recorded_at), "lakehouse:macro_series", "derived"

    put("market_caps", "fundamentals_snapshot", "TRADINGVIEW_SCANNER", market_caps)
    if fetch:
        put("usd_egp", "macro_series", "YAHOO_FX", usd)
        put("gold", "macro_series", "YAHOO_MARKET", gold)
    put("gold_parity", "macro_series", "DERIVED", parity)
    return added, errors
