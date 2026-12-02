"""Macro series for the lakehouse: IMF SDMX CSV exports (monthly) and Yahoo EGP=X daily FX. Read-only on the raw files.
Every adapter returns rows with exactly the macro_series data columns; available_at is when the figure could be known."""
import hashlib
import json
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from egxlab.staging.core import CAIRO

CPI_LAG_RULE = "pub_lag/cpi-eg-10d"  # assumed CAPMAS publication lag: month end + 10 days, 00:00 Cairo
CPI_LAG_DAYS = 10
IMF_LAG_RULE = "pub_lag/imf-monthly-30d"  # assumed IMF monthly-series lag: month end + 30 days, 00:00 Cairo
IMF_LAG_DAYS = 30
COLUMNS = ["source_id", "series_id", "period_date", "value", "unit", "available_at", "observed_at"]
_Q = Decimal("1e-8")
_YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/EGP=X?period1=946684800&period2={now}&interval=1d"


def file_meta(path: Path) -> tuple[str, datetime]:
    """(sha256, mtime as UTC) of a raw file."""
    return (hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            datetime.fromtimestamp(Path(path).stat().st_mtime, tz=timezone.utc))


def _cairo_utc(d: date, t: time) -> datetime:
    return datetime.combine(d, t, CAIRO).astimezone(timezone.utc)


def _month(period: str) -> tuple[date, date]:
    """'2024-M03' -> (first day, last day) of the month."""
    y, m = int(period[:4]), int(period[6:8])
    first = date(y, m, 1)
    return first, (date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1))


def _monthly(df: pd.DataFrame, series_id: str, unit: str, scale: Decimal, available, observed_at: datetime) -> pd.DataFrame:
    """df has TIME_PERIOD ('YYYY-Mmm') and OBS_VALUE text; rows with no value are dropped, never zero-filled."""
    df = df[df["OBS_VALUE"].notna() & df["TIME_PERIOD"].str.fullmatch(r"\d{4}-M\d{2}")]
    rows = []
    for period, text in zip(df["TIME_PERIOD"], df["OBS_VALUE"]):
        first, last = _month(period)
        rows.append({"source_id": "IMF_SDMX", "series_id": series_id, "period_date": first,
                     "value": (Decimal(text) * scale).quantize(_Q), "unit": unit, "available_at": available(last),
                     "observed_at": observed_at})
    return pd.DataFrame(rows, columns=COLUMNS)


def _imf_available(last: date) -> datetime:
    return _cairo_utc(last + timedelta(days=IMF_LAG_DAYS), time(0, 0))


def _read(path: Path, usecols: list[str]) -> pd.DataFrame:
    return pd.read_csv(path, usecols=usecols, dtype=str, keep_default_na=False, na_values=[""])


def cpi_rows(path: Path) -> pd.DataFrame:
    """EG.CPI.INDEX: all-items (COICOP _T) monthly index, TYPE_OF_TRANSFORMATION IX."""
    d = _read(path, ["INDEX_TYPE", "COICOP_1999", "TYPE_OF_TRANSFORMATION", "FREQUENCY", "TIME_PERIOD", "OBS_VALUE"])
    d = d[(d["INDEX_TYPE"] == "CPI") & (d["COICOP_1999"] == "_T") & (d["TYPE_OF_TRANSFORMATION"] == "IX") & (d["FREQUENCY"] == "M")]
    return _monthly(d, "EG.CPI.INDEX", "index", Decimal(1),
                    lambda last: _cairo_utc(last + timedelta(days=CPI_LAG_DAYS), time(0, 0)), file_meta(path)[1])


def tbill_rows(path: Path) -> pd.DataFrame:
    """EG.TBILL.YIELD.MONTHLY: IMF MFS_IR GSTBILY_RT_PT_A_PT (percent p.a.) stored as an annual decimal fraction."""
    d = _read(path, ["INDICATOR", "FREQUENCY", "TIME_PERIOD", "OBS_VALUE"])
    d = d[(d["INDICATOR"] == "GSTBILY_RT_PT_A_PT") & (d["FREQUENCY"] == "M")]
    return _monthly(d, "EG.TBILL.YIELD.MONTHLY", "annual_decimal", Decimal("0.01"),
                    _imf_available, file_meta(path)[1])


def cbe_rate_rows(path: Path) -> pd.DataFrame:
    """EG.CBE.DISCOUNT_RATE: IMF MFS_IR DISR_RT_PT_A_PT (percent p.a.) as an annual decimal; available per IMF_LAG_RULE.
    The file's other rate indicators (MFS135/162/166) carry no label, so they are not mapped to corridor rates."""
    d = _read(path, ["INDICATOR", "FREQUENCY", "TIME_PERIOD", "OBS_VALUE"])
    d = d[(d["INDICATOR"] == "DISR_RT_PT_A_PT") & (d["FREQUENCY"] == "M")]
    return _monthly(d, "EG.CBE.DISCOUNT_RATE", "annual_decimal", Decimal("0.01"),
                    _imf_available, file_meta(path)[1])


def usdegp_monthly_rows(path: Path) -> pd.DataFrame:
    """EG.USDEGP.MONTHLY_EOP: EGP per USD, end of period. Kept for reference; the daily USD view does not use it."""
    d = _read(path, ["INDICATOR", "TYPE_OF_TRANSFORMATION", "FREQUENCY", "TIME_PERIOD", "OBS_VALUE"])
    d = d[(d["INDICATOR"] == "XDC_USD") & (d["TYPE_OF_TRANSFORMATION"] == "EOP_RT") & (d["FREQUENCY"] == "M")]
    return _monthly(d, "EG.USDEGP.MONTHLY_EOP", "egp_per_usd", Decimal(1),
                    _imf_available, file_meta(path)[1])


def fetch_yahoo_fx(path: Path, *, now: datetime | None = None) -> str:
    """Fetch the EGP=X daily history once and save the raw response to `path`; returns its sha256. Raises on failure."""
    url = _YAHOO_URL.format(now=int((now or datetime.now(timezone.utc)).timestamp()))
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as r:
        body = r.read()
    json.loads(body)  # refuse to save something that is not JSON
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(body)
    return hashlib.sha256(body).hexdigest()


def yahoo_fx_rows(path: Path) -> pd.DataFrame:
    """EG.USDEGP.DAILY from a saved Yahoo chart response: close per bar date in the vendor's exchange timezone (Europe/London:
    summer bars are stamped 23:00 UTC of the day before); null or non-positive closes are dropped, a repeated date keeps its
    last bar. available_at is that date 23:59 UTC."""
    res = json.loads(Path(path).read_text(encoding="utf-8"))["chart"]["result"][0]
    observed, tz = file_meta(path)[1], ZoneInfo(res["meta"]["exchangeTimezoneName"])
    by_day = {}
    for ts, close in zip(res.get("timestamp") or [], res["indicators"]["quote"][0]["close"]):
        if close is not None and close > 0:
            by_day[datetime.fromtimestamp(ts, tz=tz).date()] = Decimal(repr(float(close))).quantize(_Q)
    rows = [{"source_id": "YAHOO_FX", "series_id": "EG.USDEGP.DAILY", "period_date": d, "value": v, "unit": "egp_per_usd",
             "available_at": datetime.combine(d, time(23, 59), timezone.utc), "observed_at": observed}
            for d, v in sorted(by_day.items())]
    return pd.DataFrame(rows, columns=COLUMNS)
