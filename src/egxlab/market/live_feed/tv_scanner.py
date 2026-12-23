"""Canonical TradingView Egypt scanner client and atomic snapshot publisher.

Replaces duplicate TradingView fetchers across ``bars_tv``, ``corporate_actions``,
and ``live_feed.radar`` with one shared ``httpx`` client writing a superset schema
plus immutable per-session archives for point-in-time valuation lookups.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any, Callable, Sequence
from zoneinfo import ZoneInfo

import httpx

CAIRO_TZ = ZoneInfo("Africa/Cairo")
TV_SCAN_URL = "https://scanner.tradingview.com/egypt/scan"

# Superset union of columns required by bars_tv, corporate_actions, fundamentals_overview, and live_feed/aer.
CANONICAL_TV_COLUMNS: tuple[str, ...] = (
    "name",
    "description",
    "exchange",
    "sector",
    "industry",
    "open",
    "high",
    "low",
    "close",
    "change",
    "volume",
    "market_cap_basic",
    "dividend_yield_recent",
    "dividends_yield_current",
    "dividends_per_share_fq",
    "dps_annual_fy",
    "dps_common_stock_prim_issue_fy",
    "dividend_ex_date_upcoming",
    "dividend_payment_date_upcoming",
    "dividend_amount_upcoming",
    "dividend_ex_date_recent",
    "dividend_payment_date_recent",
    "dividend_amount_recent",
    "earnings_release_date",
    "earnings_release_next_date",
    "price_earnings_ttm",
    "price_book_fq",
    "return_on_equity",
    "total_shares_outstanding_fundamental",
    "total_debt",
    "cash_n_short_term_invest_fq",
    "total_assets",
    "total_current_assets",
    "total_revenue",
    "net_income_fy",
    "cash_f_operating_activities_ttm",
    "gross_profit_fy",
    "debt_to_equity",
    "current_ratio",
)

TV_DEFAULT_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
}

FetcherFn = Callable[[str, bytes, dict[str, str]], tuple[int, bytes]]


def _finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _iso_epoch(val: Any) -> str | None:
    num = _finite_float(val)
    if num is None or num <= 0:
        return None
    if num > 10_000_000_000:
        num /= 1000.0
    try:
        return datetime.fromtimestamp(num, tz=timezone.utc).date().isoformat()
    except (OSError, OverflowError, ValueError):
        return None


def _atomic_write_json(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(doc, indent=2, ensure_ascii=False, default=str)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(raw)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _default_http_post(url: str, body: bytes, headers: dict[str, str], *, timeout: float) -> tuple[int, bytes]:
    with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
        resp = client.post(url, content=body)
        return resp.status_code, resp.content


def _normalize_row(tv_sym: str, vals: dict[str, Any], *, raw_scanner_fields: bool = False) -> dict[str, Any]:
    sym = str(vals.get("name") or tv_sym.split(":", 1)[-1] or "").strip().upper()
    row: dict[str, Any] = {
        "source": "TRADINGVIEW_SCANNER",
        "tv_symbol": tv_sym,
        "symbol": sym,
        "ticker": sym,
        "name": str(vals.get("name") or sym),
        "exchange": str(vals.get("exchange") or (tv_sym.split(":", 1)[0] if ":" in tv_sym else "EGX")).upper(),
        "description": str(vals.get("description") or "").strip(),
        "open": _finite_float(vals.get("open")),
        "high": _finite_float(vals.get("high")),
        "low": _finite_float(vals.get("low")),
        "close": _finite_float(vals.get("close")),
        "change_pct": _finite_float(vals.get("change")),
        "volume": _finite_float(vals.get("volume")),
        "market_cap_basic": _finite_float(vals.get("market_cap_basic")),
        "dividend_yield_recent": _finite_float(vals.get("dividend_yield_recent")),
        "dividends_yield_current": _finite_float(vals.get("dividends_yield_current")),
        "dividends_per_share_fq": _finite_float(vals.get("dividends_per_share_fq")),
        "dps_annual_fy": _finite_float(vals.get("dps_annual_fy") if vals.get("dps_annual_fy") is not None else vals.get("dps_common_stock_prim_issue_fy")),
        "dps_common_stock_prim_issue_fy": _finite_float(vals.get("dps_common_stock_prim_issue_fy") if vals.get("dps_common_stock_prim_issue_fy") is not None else vals.get("dps_annual_fy")),
        "earnings_release_date": _iso_epoch(vals.get("earnings_release_date")),
        "earnings_release_next_date": _iso_epoch(vals.get("earnings_release_next_date")),
        "price_earnings_ttm": _finite_float(vals.get("price_earnings_ttm")),
        "price_book_fq": _finite_float(vals.get("price_book_fq")),
        "return_on_equity": _finite_float(vals.get("return_on_equity")),
        "shares_outstanding": _finite_float(vals.get("total_shares_outstanding_fundamental")),
        "sector": str(vals.get("sector") or "").strip() or None,
        "industry": str(vals.get("industry") or "").strip() or None,
        "admission": "RESEARCH_ONLY",
        "total_debt": _finite_float(vals.get("total_debt")),
        "cash_n_short_term_invest_fq": _finite_float(vals.get("cash_n_short_term_invest_fq")),
        "total_assets": _finite_float(vals.get("total_assets")),
        "total_current_assets": _finite_float(vals.get("total_current_assets")),
        "total_revenue": _finite_float(vals.get("total_revenue")),
        "net_income_fy": _finite_float(vals.get("net_income_fy")),
        "cash_f_operating_activities_ttm": _finite_float(vals.get("cash_f_operating_activities_ttm")),
        "gross_profit_fy": _finite_float(vals.get("gross_profit_fy")),
        "debt_to_equity": _finite_float(vals.get("debt_to_equity")),
        "current_ratio": _finite_float(vals.get("current_ratio")),
    }
    if raw_scanner_fields:
        row["change"] = _finite_float(vals.get("change"))
        row["total_shares_outstanding_fundamental"] = row["shares_outstanding"]
        for ex_key in (
            "dividend_ex_date_upcoming",
            "dividend_payment_date_upcoming",
            "dividend_amount_upcoming",
            "dividend_ex_date_recent",
            "dividend_payment_date_recent",
            "dividend_amount_recent",
        ):
            row[ex_key] = _finite_float(vals.get(ex_key))
    return row


def fetch_tv_scanner(
    limit: int = 500,
    *,
    columns: Sequence[str] = CANONICAL_TV_COLUMNS,
    timeout: float = 25.0,
    raw_scanner_fields: bool = True,
) -> tuple[str, list[dict[str, Any]]]:
    """Query TradingView's Egypt screener endpoint using ``httpx`` and normalize rows."""
    cols = list(dict.fromkeys(columns))
    body_bytes = json.dumps({
        "markets": ["egypt"],
        "symbols": {"query": {"types": []}, "tickers": []},
        "options": {"lang": "en"},
        "columns": cols,
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
        "range": [0, max(1, int(limit))],
    }).encode("utf-8")
    try:
        code, raw_bytes = _default_http_post(TV_SCAN_URL, body_bytes, TV_DEFAULT_HEADERS, timeout=timeout)
    except httpx.TimeoutException:
        return "TIMEOUT", []
    except httpx.HTTPError:
        return "NETWORK_ERROR", []
    if code != 200:
        return f"HTTP_{code}", []
    try:
        doc = json.loads(raw_bytes.decode("utf-8-sig"))
    except ValueError:
        return "INVALID_JSON", []
    raw_items = doc.get("data") if isinstance(doc, dict) else None
    if not isinstance(raw_items, list):
        return "INVALID_PAYLOAD", []

    rows: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        tv_sym = str(item.get("s") or "").strip()
        d_vals = item.get("d")
        if not tv_sym or not isinstance(d_vals, list):
            continue
        mapped = dict(zip(cols, d_vals))
        row = _normalize_row(tv_sym, mapped, raw_scanner_fields=raw_scanner_fields)
        if row["symbol"]:
            rows.append(row)
    return "OK", rows


_PRICE_FIELDS = frozenset(("open", "high", "low", "close", "change", "change_pct", "volume"))


def _merge_with_existing_columns(existing_path: Path, new_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not existing_path.is_file():
        return new_rows
    try:
        prev = json.loads(existing_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return new_rows
    prev_rows = prev.get("rows")
    if not isinstance(prev_rows, list):
        return new_rows
    by_sym: dict[str, dict[str, Any]] = {}
    for pr in prev_rows:
        if isinstance(pr, dict):
            key = str(pr.get("symbol") or pr.get("ticker") or "").upper()
            if key:
                by_sym[key] = pr
    merged: list[dict[str, Any]] = []
    for nr in new_rows:
        key = str(nr.get("symbol") or nr.get("ticker") or "").upper()
        old = by_sym.get(key)
        if old:
            combined = {k: v for k, v in old.items() if k not in _PRICE_FIELDS} | nr
            for k, v in old.items():
                # slow-moving fundamentals may be kept; a price is today's or it is missing
                if k not in _PRICE_FIELDS and nr.get(k) is None and v is not None:
                    combined[k] = v
            merged.append(combined)
        else:
            merged.append(nr)
    return merged


def collect_and_write_tv_fundamentals(
    out_dir: Path,
    *,
    columns: Sequence[str] = CANONICAL_TV_COLUMNS,
    limit: int = 500,
    timeout: float = 25.0,
    post_fn: Callable[..., tuple[int, bytes]] | None = None,
    sort_by_mcap: bool = True,
) -> tuple[Path, dict[str, Any]]:
    """Canonical TradingView collection + atomic write + immutable dated PIT archive."""
    out_dir = Path(out_dir)
    cols = list(dict.fromkeys(columns))
    req_body = json.dumps({
        "columns": cols,
        "range": [0, max(1, int(limit))],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
    }).encode("utf-8")

    if post_fn is not None:
        status_code, raw_bytes = post_fn(
            TV_SCAN_URL,
            method="POST",
            body=req_body,
            headers={"Content-Type": "application/json"},
        )
    else:
        status_code, raw_bytes = _default_http_post(TV_SCAN_URL, req_body, TV_DEFAULT_HEADERS, timeout=timeout)

    if status_code != 200:
        raise RuntimeError(f"TradingView scanner HTTP {status_code}")

    sha = hashlib.sha256(raw_bytes).hexdigest()
    doc = json.loads(raw_bytes.decode("utf-8-sig"))
    raw_rows = doc.get("data") if isinstance(doc, dict) else None
    if not isinstance(raw_rows, list):
        raise ValueError("TradingView scanner response missing 'data' list")

    items: list[dict[str, Any]] = []
    for entry in raw_rows:
        if not isinstance(entry, dict):
            continue
        tv_sym = str(entry.get("s") or "")
        d_vals = entry.get("d")
        if not isinstance(d_vals, list):
            continue
        mapped = dict(zip(cols, d_vals))
        row = _normalize_row(tv_sym, mapped, raw_scanner_fields=False)
        if row["symbol"]:
            items.append(row)

    if not items:
        raise ValueError("TradingView scanner returned no usable rows; the previous file was kept")

    if sort_by_mcap:
        items.sort(key=lambda r: (-(r["market_cap_basic"] if r["market_cap_basic"] is not None else -1.0), r["symbol"]))

    tv_path = out_dir / "tradingview_egypt_fundamentals.json"
    merged_items = _merge_with_existing_columns(tv_path, items)
    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    sess_date = now_utc.astimezone(CAIRO_TZ).date()

    out_doc: dict[str, Any] = {
        "schema_version": 2,
        "source": "TRADINGVIEW_SCANNER",
        "url": TV_SCAN_URL,
        "status": "OK",
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "fetched_at_utc": now_iso,
        "session_date": sess_date.isoformat(),
        "raw_sha256": sha,
        "total_reported": int(doc.get("totalCount") or len(merged_items)),
        "row_count": len(merged_items),
        "rows": merged_items,
    }
    _atomic_write_json(tv_path, out_doc)

    pit_path = out_dir / "tv_snapshots" / f"tv_egx_{sess_date.isoformat()}.json"
    if pit_path.exists():                           # keep the day's first capture and its last, which has the official closes
        pit_path = pit_path.with_name(f"{pit_path.stem}_late.json")
    _atomic_write_json(pit_path, out_doc)

    return tv_path, out_doc


__all__ = [
    "CANONICAL_TV_COLUMNS",
    "TV_SCAN_URL",
    "fetch_tv_scanner",
    "collect_and_write_tv_fundamentals",
]
