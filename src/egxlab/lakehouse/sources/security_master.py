"""Securities rows: one per ISIN seen in any bar source. Ticker and name come from the read-only security master
(expansion securities.csv, then the collector manifest, then the bars' own ticker); dates come from the bars.
Status is ACTIVE when the last bar is within 10 sessions of the newest bar in the data, INACTIVE (problem code
INACTIVE_NO_RECENT_BARS) when the last usable bar (positive close, any source) is more than 60 sessions older, else UNKNOWN:
DELISTED is never inferred (it needs a source that says so)."""
import csv
from pathlib import Path

import pandas as pd

from egxlab.staging.collector_bridge import snapshot
from egxlab.staging.core import EgxCalendar

ACTIVE_SESSIONS = 10
INACTIVE_SESSIONS = 60
COLUMNS = ["source_id", "isin", "ticker", "name", "first_trade_date", "last_trade_date", "status", "available_at", "observed_at"]


def _strip(t):
    return str(t).strip().removesuffix(".CA") or None if t else None


def security_rows(collector_root, expansion_root, bars_df: pd.DataFrame, *, calendar: EgxCalendar | None = None,
                  problems: list | None = None) -> pd.DataFrame:
    cal = calendar or EgxCalendar.load()
    master: dict[str, tuple] = {}  # isin -> (ticker, name); earlier source wins per field
    def put(isin, ticker, name):
        t0, n0 = master.get(isin, (None, None))
        master[isin] = (t0 or _strip(ticker), n0 or (name or None))
    if expansion_root:
        base = Path(expansion_root)
        f = next((p for p in (base / "data" / "security_master" / "securities.csv", base / "security_master" / "securities.csv")
                  if p.is_file()), None)
        if f is None:
            (problems if problems is not None else []).append({"code": "EXPANSION_SECURITY_MASTER_MISSING", "root": str(base)})
        else:
            with f.open(encoding="utf-8-sig", newline="") as fh:
                for r in csv.DictReader(fh):
                    put(r.get("isin"), r.get("primary_ticker"), r.get("name_en"))
    try:
        with snapshot(collector_root) as s:
            for r in s.conn.execute("SELECT isin, symbol, name FROM securities"):
                put(r["isin"], r["symbol"], r["name"])
    except FileNotFoundError:
        (problems if problems is not None else []).append({"code": "COLLECTOR_MANIFEST_MISSING", "root": str(collector_root)})
    newest = bars_df["trade_date"].max()
    avail = bars_df["available_at"].max()
    out = []
    for isin, g in bars_df.groupby("isin", sort=True):
        t, n = master.get(isin, (None, None))
        t = t or next((x for x in g["ticker"] if x), None)
        last = g["trade_date"].max()
        active = len(cal.sessions_between(last, newest)) - 1 <= ACTIVE_SESSIONS if last < newest else True
        ok = g.loc[pd.to_numeric(g["close"], errors="coerce") > 0, "trade_date"]
        inactive = ok.empty or len(cal.sessions_between(ok.max(), newest)) - 1 > INACTIVE_SESSIONS
        if inactive:
            (problems if problems is not None else []).append({"code": "INACTIVE_NO_RECENT_BARS", "isin": isin})
        out.append({"source_id": "SECURITY_MASTER", "isin": isin, "ticker": t, "name": n, "first_trade_date": g["trade_date"].min(),
                    "last_trade_date": last, "status": "INACTIVE" if inactive else "ACTIVE" if active else "UNKNOWN",
                    "available_at": avail, "observed_at": None})
    return pd.DataFrame(out, columns=COLUMNS)
