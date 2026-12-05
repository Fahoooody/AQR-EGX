"""Research-only same-day EGX EOD bars from TradingView Egypt scanner (`TRADINGVIEW_EOD`)."""
from __future__ import annotations

import hashlib
import json
import math
import os
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from egxlab.lakehouse.store import Lakehouse
from egxlab.staging.core import EgxCalendar

from ._common import BAR_COLUMNS, Q6, dec

CAIRO = ZoneInfo("Africa/Cairo")
TV_URL = "https://scanner.tradingview.com/egypt/scan"

TV_COLUMNS = [
    "description", "open", "high", "low", "close", "change", "volume", "market_cap_basic",
    "dividend_yield_recent", "dividends_per_share_fq", "dps_annual_fy",
    "earnings_release_date", "earnings_release_next_date",
    "price_earnings_ttm", "price_book_fq", "return_on_equity",
    "total_shares_outstanding_fundamental", "sector", "industry",
    "total_debt", "cash_n_short_term_invest_fq", "total_assets",
    "total_current_assets", "total_revenue", "net_income_fy",
    "cash_f_operating_activities_ttm", "gross_profit_fy",
    "debt_to_equity", "current_ratio",
]


def _iso_epoch(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=timezone.utc).strftime("%Y-%m-%d")
    return str(v)


def last_egx_session(now_utc: datetime | None = None, *, calendar: EgxCalendar | None = None) -> date:
    """Return the most recent completed EGX session date as of ``now_utc`` in Africa/Cairo."""
    obs = now_utc or datetime.now(timezone.utc)
    if obs.tzinfo is None:
        obs = obs.replace(tzinfo=timezone.utc)
    now_c = obs.astimezone(CAIRO)
    cal = calendar or EgxCalendar.load()

    def _is_sess(d: date) -> bool:
        try:
            return bool(cal.is_session(d))
        except Exception:
            return d.weekday() in (6, 0, 1, 2, 3)

    d = now_c.date()
    if _is_sess(d):
        try:
            close_t = cal.session_hours(d).close_local
        except Exception:
            close_t = time(14, 30)
        if now_c.time() >= close_t:
            return d
    for _ in range(21):
        d = d - timedelta(days=1)
        if _is_sess(d):
            return d
    return now_c.date()


def classify_tv_observation(
    row: dict[str, Any],
    *,
    observed_at_utc: datetime,
    calendar: EgxCalendar | None = None,
    session_date: date | None = None,
) -> dict[str, Any]:
    """Classify TradingView observation timing and volume state without inferring verified EOD."""
    cal = calendar or EgxCalendar.load()
    obs_utc = observed_at_utc if observed_at_utc.tzinfo is not None else observed_at_utc.replace(tzinfo=timezone.utc)
    obs_c = obs_utc.astimezone(CAIRO)
    obs_day = obs_c.date()
    try:
        today_is_session = bool(cal.is_session(obs_day))
    except Exception:
        today_is_session = obs_day.weekday() in (6, 0, 1, 2, 3)
    try:
        hrs = cal.session_hours(obs_day)
        open_t, close_t = hrs.open_local, hrs.close_local
    except Exception:
        open_t, close_t = time(10, 0), time(14, 30)

    is_intraday_capture = (
        (today_is_session and (open_t <= obs_c.time() < close_t) and (session_date is None or session_date == obs_day))
        or (session_date is not None and session_date > obs_day)
    )
    if session_date is not None:
        eff_sess = session_date
    elif is_intraday_capture:
        eff_sess = obs_day
    else:
        eff_sess = last_egx_session(obs_utc, calendar=cal)

    vol_raw = row.get("volume")
    vol_val: float | None = None
    if vol_raw is not None:
        try:
            vf = float(vol_raw)
            if math.isfinite(vf) and vf >= 0:
                vol_val = vf
        except (TypeError, ValueError):
            vol_val = None
    explicit_susp = bool(row.get("suspended") or row.get("is_suspended"))

    if is_intraday_capture:
        return {
            "session_date": eff_sess,
            "confidence": "LOW_INTRADAY",
            "source_flags": "RESEARCH_ONLY_INTRADAY_UNVERIFIED",
            "is_completed_session": False,
            "is_stale_or_suspended": False,
            "reason": f"Captured intraday at {obs_c.strftime('%H:%M')} Cairo before {close_t.strftime('%H:%M')} close",
        }
    if explicit_susp or vol_val is None or vol_val <= 0:
        return {
            "session_date": eff_sess,
            "confidence": "STALE_SUSPENDED",
            "source_flags": "RESEARCH_ONLY_STALE_SUSPENDED",
            "is_completed_session": False,
            "is_stale_or_suspended": True,
            "reason": "Suspended flag or zero/missing session volume",
        }
    return {
        "session_date": eff_sess,
        "confidence": "MEDIUM_VENDOR_EOD",
        "source_flags": "RESEARCH_ONLY_VENDOR_EOD",
        "is_completed_session": True,
        "is_stale_or_suspended": False,
        "reason": "Completed session vendor EOD observation with positive volume",
    }


def refresh_tradingview_json(enrichment_home: Path, *, timeout: float = 25.0) -> tuple[Path, int, str]:
    """Fetch full TradingView Egypt equity scanner + BS/CF fields and write atomically."""
    enrichment_home = Path(enrichment_home)
    tv_path = enrichment_home / "tradingview_egypt_fundamentals.json"
    payload = json.dumps({
        "columns": TV_COLUMNS,
        "range": [0, 500],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
    }).encode("utf-8")
    req = urllib.request.Request(
        TV_URL,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw_bytes = resp.read()
    tv_raw = json.loads(raw_bytes.decode("utf-8"))
    now_iso = datetime.now(timezone.utc).isoformat()
    rows: list[dict[str, Any]] = []
    for item in tv_raw.get("data", []):
        tv_sym = str(item.get("s") or "")
        vals = dict(zip(TV_COLUMNS, item.get("d") or []))
        sym = tv_sym.split(":", 1)[-1].upper()
        if not sym:
            continue
        rows.append({
            "source": "TRADINGVIEW_SCANNER",
            "tv_symbol": tv_sym,
            "symbol": sym,
            "description": vals.get("description"),
            "open": vals.get("open"),
            "high": vals.get("high"),
            "low": vals.get("low"),
            "close": vals.get("close"),
            "change_pct": vals.get("change"),
            "volume": vals.get("volume"),
            "market_cap_basic": vals.get("market_cap_basic"),
            "dividend_yield_recent": vals.get("dividend_yield_recent"),
            "dividends_per_share_fq": vals.get("dividends_per_share_fq"),
            "dps_annual_fy": vals.get("dps_annual_fy"),
            "earnings_release_date": _iso_epoch(vals.get("earnings_release_date")),
            "earnings_release_next_date": _iso_epoch(vals.get("earnings_release_next_date")),
            "price_earnings_ttm": vals.get("price_earnings_ttm"),
            "price_book_fq": vals.get("price_book_fq"),
            "return_on_equity": vals.get("return_on_equity"),
            "shares_outstanding": vals.get("total_shares_outstanding_fundamental"),
            "sector": vals.get("sector"),
            "industry": vals.get("industry"),
            "admission": "RESEARCH_ONLY",
            "total_debt": vals.get("total_debt"),
            "cash_n_short_term_invest_fq": vals.get("cash_n_short_term_invest_fq"),
            "total_assets": vals.get("total_assets"),
            "total_current_assets": vals.get("total_current_assets"),
            "total_revenue": vals.get("total_revenue"),
            "net_income_fy": vals.get("net_income_fy"),
            "cash_f_operating_activities_ttm": vals.get("cash_f_operating_activities_ttm"),
            "gross_profit_fy": vals.get("gross_profit_fy"),
            "debt_to_equity": vals.get("debt_to_equity"),
            "current_ratio": vals.get("current_ratio"),
        })
    doc = {
        "source": "TRADINGVIEW_SCANNER",
        "url": TV_URL,
        "status": "OK",
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "fetched_at_utc": now_iso,
        "raw_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "total_reported": tv_raw.get("totalCount", len(rows)),
        "row_count": len(rows),
        "rows": rows,
    }
    enrichment_home.mkdir(parents=True, exist_ok=True)
    tmp = tv_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, tv_path)
    return tv_path, len(rows), now_iso


def append_tv_eod_bars(
    lake_home: Path,
    tv_json_path: Path,
    *,
    recorded_at: datetime | None = None,
    session_date: date | None = None,
    calendar: EgxCalendar | None = None,
    allow_intraday: bool = False,
) -> dict[str, Any]:
    """Append RESEARCH_ONLY TradingView EOD bars matched to ``securities`` into ``bars_raw``."""
    tv_path = Path(tv_json_path)
    if not tv_path.is_file():
        raise FileNotFoundError(f"TradingView JSON not found: {tv_path}")
    doc = json.loads(tv_path.read_text(encoding="utf-8"))
    now = recorded_at or datetime.now(timezone.utc)
    obs_raw = doc.get("fetched_at_utc")
    try:
        observed = datetime.fromisoformat(str(obs_raw).replace("Z", "+00:00")) if obs_raw else now
    except ValueError:
        observed = now
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=timezone.utc)
    cal = calendar or EgxCalendar.load()
    obs_c = observed.astimezone(CAIRO)
    obs_day = obs_c.date()
    try:
        today_is_session = bool(cal.is_session(obs_day))
    except Exception:
        today_is_session = obs_day.weekday() in (6, 0, 1, 2, 3)
    try:
        hrs_obs = cal.session_hours(obs_day)
        is_intraday_capture = (
            (today_is_session and (hrs_obs.open_local <= obs_c.time() < hrs_obs.close_local) and (session_date is None or session_date == obs_day))
            or (session_date is not None and session_date > obs_day)
        )
    except Exception:
        is_intraday_capture = False

    if is_intraday_capture and not allow_intraday:
        return {
            "session_date": str(session_date or obs_day),
            "matched_rows": 0,
            "skipped_intraday": len(doc.get("rows", [])),
            "stale_or_suspended_rows": 0,
            "confidence": "LOW_INTRADAY",
            "batch_id": None,
            "created": False,
        }

    sess = session_date or (obs_day if is_intraday_capture else last_egx_session(observed, calendar=cal))
    try:
        sess_close = cal.session_hours(sess).close_local
    except Exception:
        sess_close = time(14, 30)
    avail = (
        observed.astimezone(timezone.utc)
        if is_intraday_capture
        else datetime.combine(sess, sess_close, CAIRO).astimezone(timezone.utc)
    )

    lake = Lakehouse.create(Path(lake_home))
    con = lake.connect(read_only=True)
    try:
        sec_df = con.execute(
            "SELECT UPPER(ticker) AS ticker, isin FROM securities "
            "WHERE ticker IS NOT NULL AND isin IS NOT NULL "
            "QUALIFY row_number() OVER (PARTITION BY isin ORDER BY available_at DESC, recorded_at DESC NULLS LAST) = 1"
        ).df()
    finally:
        con.close()
    tkr_to_isin: dict[str, str] = {}
    for row in sec_df.itertuples(index=False):
        tkr_to_isin.setdefault(str(row.ticker).strip().upper(), str(row.isin).strip())

    bars: list[dict[str, Any]] = []
    seen_isins: set[str] = set()
    stale_count = 0
    for r in doc.get("rows", []):
        sym = str(r.get("symbol") or "").strip().upper()
        isin = tkr_to_isin.get(sym)
        if not isin or isin in seen_isins:
            continue
        c_dec = dec(r.get("close"))
        if c_dec is None or c_dec <= 0:
            continue
        cls_obs = classify_tv_observation(r, observed_at_utc=observed, calendar=cal, session_date=sess)
        if cls_obs["is_stale_or_suspended"]:
            stale_count += 1
        o_dec, h_dec, l_dec = dec(r.get("open")), dec(r.get("high")), dec(r.get("low"))
        # Preserve vendor OHLC when consistent, otherwise fallback to close-only so valid closes are never dropped
        if h_dec is None or l_dec is None or l_dec <= 0 or l_dec > h_dec or not (l_dec <= c_dec <= h_dec):
            o_dec = h_dec = l_dec = None
        elif o_dec is not None and o_dec <= 0:
            o_dec = None
        vol_raw = r.get("volume")
        vol_int: int | None = None
        if vol_raw is not None:
            try:
                vf = float(vol_raw)
                if math.isfinite(vf) and vf >= 0:
                    vol_int = int(round(vf))
            except (TypeError, ValueError):
                pass
        seen_isins.add(isin)
        bars.append({
            "source_id": "TRADINGVIEW_EOD",
            "isin": isin,
            "ticker": sym,
            "trade_date": sess,
            "open": None if o_dec is None else o_dec.quantize(Q6),
            "high": None if h_dec is None else h_dec.quantize(Q6),
            "low": None if l_dec is None else l_dec.quantize(Q6),
            "close": c_dec.quantize(Q6),
            "volume": vol_int,
            "value": None,
            "currency": "EGP",
            "price_basis": "RAW",
            "source_flags": cls_obs["source_flags"],
            "available_at": avail,
            "observed_at": observed,
        })

    if not bars:
        return {
            "session_date": str(sess),
            "matched_rows": 0,
            "skipped_intraday": 0,
            "stale_or_suspended_rows": stale_count,
            "confidence": "LOW_INTRADAY" if is_intraday_capture else "STALE_SUSPENDED",
            "batch_id": None,
            "created": False,
        }

    df = pd.DataFrame(bars, columns=BAR_COLUMNS).assign(volume=lambda x: x["volume"].astype("Int64"))
    res = lake.append(
        "bars_raw",
        df,
        source_id="TRADINGVIEW_EOD",
        source_path=str(tv_path),
        source_sha256=hashlib.sha256(tv_path.read_bytes()).hexdigest(),
        recorded_at=now,
    )
    batch_conf = (
        "LOW_INTRADAY"
        if is_intraday_capture
        else "STALE_SUSPENDED"
        if stale_count == len(bars)
        else "MIXED_VENDOR_EOD_AND_STALE"
        if stale_count > 0
        else "MEDIUM_VENDOR_EOD"
    )
    return {
        "session_date": str(sess),
        "matched_rows": res.row_count,
        "skipped_intraday": 0,
        "stale_or_suspended_rows": stale_count,
        "confidence": batch_conf,
        "batch_id": res.batch_id,
        "created": res.created,
    }


__all__ = ["append_tv_eod_bars", "classify_tv_observation", "last_egx_session", "refresh_tradingview_json"]
