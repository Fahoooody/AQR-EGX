"""Yahoo chart daily history for indices, the CIB GDR and gold: one owner-authorised fetch per symbol, the raw response saved before
parsing. Bar dates are taken in the response's exchange timezone; available_at is that date 23:59 in that timezone. A bar whose
available_at is after the fetch time is a partial current-day bar and is dropped. The currency must be the expected one."""
import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from .macro import COLUMNS as MACRO_COLUMNS, file_meta

INDEX_COLUMNS = ["source_id", "index_id", "trade_date", "close", "open", "high", "low", "available_at", "observed_at"]
_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?period1=946684800&period2={now}&interval=1d"
_Q = Decimal("1e-6")


def fetch_chart(symbol: str, path: Path, *, now: datetime | None = None) -> str:
    """One fetch; the body is saved (valid JSON only) even when Yahoo reports no data, so an empty probe is evidence. Returns sha256."""
    url = _URL.format(symbol=urllib.parse.quote(symbol), now=int((now or datetime.now(timezone.utc)).timestamp()))
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        body = e.read()
    json.loads(body)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(body)
    return hashlib.sha256(body).hexdigest()


def _bars(path: Path, currency: str | None):
    """(bars by local date -> dict(o,h,l,c), exchange tz) from a saved chart response; None when it holds no usable bar."""
    chart = json.loads(Path(path).read_text(encoding="utf-8"))["chart"]
    if not chart.get("result"):
        return None
    res = chart["result"][0]
    if currency and res["meta"].get("currency") != currency:
        raise ValueError(f"{res['meta'].get('symbol')}: currency {res['meta'].get('currency')!r}, expected {currency!r}")
    tz, q, out = ZoneInfo(res["meta"]["exchangeTimezoneName"]), res["indicators"]["quote"][0], {}
    observed = file_meta(path)[1]
    for i, ts in enumerate(res.get("timestamp") or []):
        c = q["close"][i]
        day = datetime.fromtimestamp(ts, tz=tz).date()
        avail = datetime.combine(day, time(23, 59), tz).astimezone(timezone.utc)
        if c is None or c <= 0 or avail > observed:
            continue
        out[day] = {"avail": avail, **{k: (None if q[k][i] is None else Decimal(repr(float(q[k][i]))).quantize(_Q))
                                       for k in ("open", "high", "low", "close")}}
    return out or None


def index_rows(path: Path, index_id: str) -> pd.DataFrame:
    """index_levels rows (source YAHOO_INDEX); empty when the response has no data."""
    bars, observed = _bars(path, None), file_meta(path)[1]
    rows = [{"source_id": "YAHOO_INDEX", "index_id": index_id, "trade_date": d, "close": b["close"], "open": b["open"],
             "high": b["high"], "low": b["low"], "available_at": b["avail"], "observed_at": observed}
            for d, b in sorted((bars or {}).items())]
    return pd.DataFrame(rows, columns=INDEX_COLUMNS)


def macro_rows(path: Path, series_id: str, unit: str, source_id: str, currency: str) -> pd.DataFrame:
    bars, observed = _bars(path, currency), file_meta(path)[1]
    rows = [{"source_id": source_id, "series_id": series_id, "period_date": d, "value": b["close"], "unit": unit,
             "available_at": b["avail"], "observed_at": observed} for d, b in sorted((bars or {}).items())]
    return pd.DataFrame(rows, columns=MACRO_COLUMNS)
