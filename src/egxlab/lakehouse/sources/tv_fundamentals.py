"""Ownership/size snapshot from the saved TradingView scanner file (read only). Only fields the file carries are stored (market cap,
shares outstanding; the file has no float or free-float field) and none is derived from another. available_at = the file's own
fetch time, so a snapshot is never visible before it was captured. ISIN comes from a unique ticker match in the security master."""
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

COLUMNS = ["source_id", "isin", "ticker", "field", "value", "unit", "as_of_date", "available_at", "observed_at"]
FIELDS = {"market_cap_basic": ("market_cap", "EGP"), "shares_outstanding": ("shares_outstanding", "shares")}


def ticker_to_isin(securities: pd.DataFrame) -> dict[str, str]:
    """ticker -> isin for tickers that identify exactly one ISIN."""
    d = securities.dropna(subset=["ticker", "isin"]).drop_duplicates(["ticker", "isin"])
    return {t: g["isin"].iloc[0] for t, g in d.groupby("ticker") if len(g) == 1}


def fundamentals_rows(path: Path, tmap: dict[str, str]) -> tuple[pd.DataFrame, dict]:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    fetched = datetime.fromisoformat(d["fetched_at_utc"])  # a file without it is refused (KeyError), not dated by guesswork
    if fetched.tzinfo is None:
        raise ValueError("fetched_at_utc must be timezone-aware")
    rows, stats = [], {"fields_absent": sorted(set(FIELDS) - {k for r in d["rows"] for k in FIELDS if r.get(k) is not None}),
                       "unmatched_tickers": 0}
    for r in d["rows"]:
        isin = tmap.get(r["symbol"])
        vals = {k: r[k] for k in FIELDS if r.get(k) is not None}
        if vals and isin is None:
            stats["unmatched_tickers"] += 1
            continue
        for k, v in vals.items():
            rows.append({"source_id": "TRADINGVIEW_SCANNER", "isin": isin, "ticker": r["symbol"], "field": FIELDS[k][0],
                         "value": Decimal(repr(float(v))).quantize(Decimal("1e-6")), "unit": FIELDS[k][1], "as_of_date": fetched.date(),
                         "available_at": fetched, "observed_at": fetched})
    return pd.DataFrame(rows, columns=COLUMNS), stats
