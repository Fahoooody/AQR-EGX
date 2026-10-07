r"""CONTROLLED COPY of the owner's own parsing/validation functions (no import from the original package).

This is a copy of code from the owner's own package ``egx_data_expansion``; it is not imported from there (importing it
would execute its module-level code and write ``__pycache__`` inside a read-only evidence folder). The bodies below are
verbatim copies; nothing was rewritten, and no fingerprint, derivation id or ledger row of that package is reused. The
bridge records its OWN transformation identity (``egxlab.staging.collector_bridge.transformation_identity``): its module
version string, the sha256 of THIS file's bytes and the Python version.

Original files (each sha256 is of the original file's bytes at the moment of copying):

* ``C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_data_expansion\src\egxcollect.py``
    sha256 = 601860d849ee247d9655fa984727427ff71a3ed2f4251a387ff9ae3bfc11c766
    copied: UTC, MissingTimeZoneDatabase, _cairo_zone, YAHOO_ROW_FIELDS, _finite_number, parse_yahoo_chart, _parse_events, EVENT_FIELDS, write_rows_csv
* ``C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_data_expansion\validate.py``
    sha256 = 846364f93a6ffc013b6c2874508321cffa7222ff3beab11cf03bb9af490af58c
    copied: PRICE_ABS_TOL / PRICE_REL_TOL, prices_equal, is_degenerate_bar, ohlc_defects, _f

Original package parser identity (informational only, never reused): ``PARSER_VERSION = "yahoo_chart_parser/3.0.0"``,
``__version__ = "3.0.0"``. The package's own runtime was CPython 3.13.x; this copy runs under the interpreter that imports it,
so its outputs carry a different implementation identity by construction.

Deliberate non-copies: the package's ``Ledger``, ``Fetcher`` and every network, scheduling or writing path. This file
contains parsing and arithmetic only, performs no I/O at import time and opens no network connection.
"""
from __future__ import annotations

import csv
import datetime as _dt
import json
import math
from pathlib import Path
from typing import Any

COPY_ORIGINS = {
    "egxcollect.py": {"path": 'C:\\Users\\mofah\\Documents\\ChatGPT\\AQR\\outputs\\egx_data_expansion\\src\\egxcollect.py', "sha256_at_copy": "601860d849ee247d9655fa984727427ff71a3ed2f4251a387ff9ae3bfc11c766", "functions": ['UTC', 'MissingTimeZoneDatabase', '_cairo_zone', 'YAHOO_ROW_FIELDS', '_finite_number', 'parse_yahoo_chart', '_parse_events', 'EVENT_FIELDS', 'write_rows_csv']},
    "validate.py": {"path": 'C:\\Users\\mofah\\Documents\\ChatGPT\\AQR\\outputs\\egx_data_expansion\\validate.py', "sha256_at_copy": "846364f93a6ffc013b6c2874508321cffa7222ff3beab11cf03bb9af490af58c", "functions": ['PRICE_ABS_TOL / PRICE_REL_TOL', 'prices_equal', 'is_degenerate_bar', 'ohlc_defects', '_f']},
}
ORIGINAL_PARSER_VERSION = "yahoo_chart_parser/3.0.0"   # informational: the package's own label, never reused as our identity

# --- copied verbatim from egxcollect.py: UTC
UTC = _dt.timezone.utc


# --- copied verbatim from egxcollect.py: MissingTimeZoneDatabase
class MissingTimeZoneDatabase(RuntimeError):
    """Raised when the IANA Cairo zone cannot be loaded.

    A fixed UTC+3 fallback is NOT acceptable: Egypt observes DST, so a fixed offset assigns
    the wrong local day in winter. Mis-dating the request-quota day is exactly the defect
    being repaired, so this fails loudly instead of guessing.
    """


# --- copied verbatim from egxcollect.py: _cairo_zone
def _cairo_zone():
    """Real IANA Cairo zone, so the winter offset (UTC+2) is handled correctly.

    Egypt reinstated DST in 2023 (UTC+3 late April to late October, UTC+2 otherwise).
    On Windows the tz database is not part of the OS, so the `tzdata` package is required.
    """
    from zoneinfo import ZoneInfo

    try:
        return ZoneInfo("Africa/Cairo")
    except Exception as exc:  # noqa: BLE001
        raise MissingTimeZoneDatabase(
            "Cannot load the IANA zone 'Africa/Cairo'. On Windows install the tzdata "
            "package into this environment (pip install tzdata). Refusing to fall back to a "
            "fixed offset because Egypt observes DST and the wrong local day would corrupt "
            "request-quota accounting and date labels."
        ) from exc


# --- copied verbatim from egxcollect.py: YAHOO_ROW_FIELDS
YAHOO_ROW_FIELDS = ["date", "date_utc", "epoch", "open", "high", "low", "close",
                    "adj_close", "volume", "row_notes"]


# --- copied verbatim from egxcollect.py: _finite_number
def _finite_number(v: Any, allow_zero: bool = True, integer: bool = False) -> tuple[float | None, str | None]:
    """Validate a raw provider number BEFORE any conversion.

    Returns (value, rejection_reason). Rejected values become None and the reason is kept, so
    an ambiguous or malformed value is quarantined rather than silently coerced.
    """
    if v is None:
        return None, None
    if isinstance(v, bool):                     # bools are ints in Python; reject explicitly
        return None, "rejected_non_numeric_bool"
    if isinstance(v, str):
        return None, "rejected_string_value"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None, "rejected_unconvertible"
    if not math.isfinite(f):
        return None, "rejected_non_finite"
    if not allow_zero and f == 0:
        return None, "rejected_zero"
    if integer and f != int(f):
        # e.g. 1.9 shares: do not silently truncate to 1
        return None, "rejected_fractional_integer"
    if integer and f < 0:
        return None, "rejected_negative_integer"
    return f, None


# --- copied verbatim from egxcollect.py: parse_yahoo_chart
def parse_yahoo_chart(payload: bytes) -> dict[str, Any]:
    """Parse a Yahoo chart JSON payload into raw OHLCV rows.

    Deliberately ignores the `meta` block for data values: on EGX symbols that block was
    observed stale (2024-07-23) and mislabelled (instrumentType MUTUALFUND) while the
    timestamp/quote arrays were current. meta is retained as context only.

    Date-label semantics are explicit and preserved:
      * `epoch` is the provider's raw integer timestamp, retained verbatim.
      * `date` is the EXCHANGE-LOCAL session date, computed with the real IANA zone
        (`Africa/Cairo`, so winter UTC+2 is handled). `date_label_source` records this.
      * `date_utc` is the UTC calendar date, retained so the two can be compared.
    For the real EGX daily bars all three agree, because the provider stamps them at 07:00 UTC
    (10:00 Cairo). They diverge only for off-session timestamps, which are flagged rather than
    silently shifted.
    """
    doc = json.loads(payload.decode("utf-8", "replace"))
    chart = doc.get("chart") or {}
    if chart.get("error"):
        raise ValueError(f"yahoo error payload: {chart['error']}")
    results = chart.get("result") or []
    if not results:
        raise ValueError("yahoo payload contained no result array")
    r = results[0]
    meta = r.get("meta") or {}
    ts = r.get("timestamp") or []
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    adj = ((r.get("indicators") or {}).get("adjclose") or [{}])
    adj_close = (adj[0] if adj else {}).get("adjclose") or []

    zone = _cairo_zone()
    rows: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    date_label_divergences = 0

    for i, t in enumerate(ts):
        if isinstance(t, bool) or not isinstance(t, (int, float)):
            rejected.append({"row": i, "reason": "rejected_non_numeric_epoch"})
            continue
        epoch = int(t)
        local_dt = _dt.datetime.fromtimestamp(epoch, zone)
        utc_dt = _dt.datetime.fromtimestamp(epoch, UTC)
        notes: list[str] = []

        if local_dt.date() != utc_dt.date():
            date_label_divergences += 1
            notes.append("off_session_timestamp:local_and_utc_dates_differ")

        def g(key: str, integer: bool = False) -> float | None:
            arr = q.get(key) or []
            raw = arr[i] if i < len(arr) else None
            val, why = _finite_number(raw, integer=integer)
            if why:
                rejected.append({"row": i, "field": key, "reason": why, "raw": repr(raw)})
                notes.append(f"{key}:{why}")
            return val

        o, h, low, c = g("open"), g("high"), g("low"), g("close")
        vol = g("volume", integer=True)
        raw_adj = adj_close[i] if i < len(adj_close) else None
        adj_val, adj_why = _finite_number(raw_adj)
        if adj_why:
            rejected.append({"row": i, "field": "adj_close", "reason": adj_why, "raw": repr(raw_adj)})
            notes.append(f"adj_close:{adj_why}")

        rows.append({
            "date": local_dt.strftime("%Y-%m-%d"),
            "date_utc": utc_dt.strftime("%Y-%m-%d"),
            "epoch": epoch,
            "open": o,
            "high": h,
            "low": low,
            "close": c,
            "adj_close": adj_val,
            "volume": int(vol) if vol is not None else None,
            "row_notes": ";".join(notes),
        })

    return {
        "rows": rows,
        "events": _parse_events(r.get("events") or {}),
        "rejected_values": rejected,
        "date_label_divergences": date_label_divergences,
        "meta": {
            "currency": meta.get("currency"),
            "exchange": meta.get("fullExchangeName") or meta.get("exchangeName"),
            "exchange_timezone": meta.get("exchangeTimezoneName"),
            "instrument_type_reported": meta.get("instrumentType"),
            "first_trade_date": (
                _dt.datetime.fromtimestamp(meta["firstTradeDate"], UTC).strftime("%Y-%m-%d")
                if meta.get("firstTradeDate") else None
            ),
            "regular_market_time": (
                _dt.datetime.fromtimestamp(meta["regularMarketTime"], UTC).isoformat()
                if meta.get("regularMarketTime") else None
            ),
            "meta_block_note": "meta retained for context only; not used as data (observed stale/mislabelled on EGX).",
            "date_label_source": f"epoch -> {getattr(zone, 'key', 'fixed-offset-fallback')}",
            "n_rejected_values": len(rejected),
            "n_date_label_divergences": date_label_divergences,
        },
    }


# --- copied verbatim from egxcollect.py: _parse_events
def _parse_events(events: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten Yahoo's dividends/splits blocks into provider-stated corporate actions.

    These are PROVIDER RECORDS, not exchange-certified action events. The adjustment
    convention actually used by the provider's own `adjclose` is not stated, so a
    jump that lines up with a split here is corroboration, not proof.

    Split numerators/denominators are validated: a missing, zero or non-finite denominator
    yields a quarantined record rather than an infinite ratio.
    """
    out: list[dict[str, Any]] = []
    for _, item in sorted((events.get("dividends") or {}).items(), key=lambda kv: int(kv[0])):
        if not isinstance(item, dict):
            continue
        amount, why = _finite_number(item.get("amount"))
        out.append({
            "date": _dt.datetime.fromtimestamp(int(item["date"]), UTC).strftime("%Y-%m-%d"),
            "kind": "dividend",
            "amount": amount,
            "numerator": None,
            "denominator": None,
            "split_ratio": None,
            "provenance": "provider_stated_unverified",
            "record_status": "quarantined" if why else "provider_stated",
            "note": why or "",
        })
    for _, item in sorted((events.get("splits") or {}).items(), key=lambda kv: int(kv[0])):
        if not isinstance(item, dict):
            continue
        num, nwhy = _finite_number(item.get("numerator"))
        den, dwhy = _finite_number(item.get("denominator"), allow_zero=False)
        status = "provider_stated"
        note = ""
        if nwhy or dwhy or num is None or den is None:
            status = "quarantined"
            note = nwhy or dwhy or "missing_split_denominator"
        out.append({
            "date": _dt.datetime.fromtimestamp(int(item["date"]), UTC).strftime("%Y-%m-%d"),
            "kind": "split",
            "amount": None,
            "numerator": num,
            "denominator": den,
            "split_ratio": item.get("splitRatio") if status == "provider_stated" else None,
            "provenance": "provider_stated_unverified",
            "record_status": status,
            "note": note,
        })
    out.sort(key=lambda e: (e["date"], e["kind"]))
    return out


# --- copied verbatim from egxcollect.py: EVENT_FIELDS
EVENT_FIELDS = ["date", "kind", "amount", "numerator", "denominator", "split_ratio",
                "provenance", "record_status", "note"]


# --- copied verbatim from egxcollect.py: write_rows_csv
def write_rows_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# --- copied verbatim from validate.py: PRICE_ABS_TOL / PRICE_REL_TOL
PRICE_ABS_TOL = 1e-9
PRICE_REL_TOL = 1e-9


# --- copied verbatim from validate.py: prices_equal
def prices_equal(*vals: float | None, abs_tol: float = PRICE_ABS_TOL,
                 rel_tol: float = PRICE_REL_TOL) -> bool:
    """True only if every value is the same number within tolerance."""
    xs = [v for v in vals if v is not None]
    if len(xs) != len(vals) or not xs:
        return False
    lo, hi = min(xs), max(xs)
    return (hi - lo) <= max(abs_tol, rel_tol * max(abs(hi), abs(lo), 1.0))


# --- copied verbatim from validate.py: is_degenerate_bar
def is_degenerate_bar(o, h, l, c) -> bool:
    """A single-price bar: open, high, low AND close are all the same number.

    The previous predicate only tested `high == low` and `open == close` separately, so a bar
    with high == low == 50 and open == close == 40 was labelled degenerate even though it spans
    a real range. That mislabelled 24,103 bars.
    """
    return all(v is not None for v in (o, h, l, c)) and prices_equal(o, h, l, c)


# --- copied verbatim from validate.py: ohlc_defects
def ohlc_defects(o, h, l, c) -> list[str]:
    """Report each internal inconsistency separately, without blaming one field."""
    out = []
    if None in (o, h, l, c):
        return out
    if h < l - max(PRICE_ABS_TOL, PRICE_REL_TOL * max(abs(h), abs(l), 1.0)):
        out.append("high_below_low")
    if h < max(o, c) - max(PRICE_ABS_TOL, PRICE_REL_TOL * max(abs(h), abs(o), abs(c), 1.0)):
        out.append("high_below_open_or_close")
    if l > min(o, c) + max(PRICE_ABS_TOL, PRICE_REL_TOL * max(abs(l), abs(o), abs(c), 1.0)):
        out.append("low_above_open_or_close")
    return out


# --- copied verbatim from validate.py: _f
def _f(v) -> float | None:
    if v is None:
        return None
    s = str(v).strip()
    if s == "" or s.lower() in {"none", "nan", "null", "-"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None

