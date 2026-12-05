"""Deterministic parsing, Decimal currency guards, Cairo dates, and SHA-256 hashing."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import html
import io
import math
import re
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
try:
    import pdfplumber
except ImportError:
    pdfplumber = None  # type: ignore[assignment]

CAIRO_TZ = ZoneInfo("Africa/Cairo")
EGP_QUANT = Decimal("0.0001")

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")
_PIASTRE_RE = re.compile(r"(?:\bpiastres?\b|\bpiasters?\b|\bpts?\b|قرش|قروش)", re.IGNORECASE)
_NUM_RE = re.compile(r"([+-]?\d+(?:[.,]\d+)?)")
_TICKER_RE = re.compile(r"\b([A-Z]{3,6})(?:\.CA|\.EGX)?\b")
_DATE_TOKEN_RE = re.compile(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})")


@dataclass(frozen=True)
class DeterministicEvent:
    event_id: str
    ticker: str
    company_name: str
    event_type: str
    event_date: date
    amount_egp: Decimal | None
    notes: str = ""


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_article_hash(source: str, url: str, headline: str) -> str:
    canonical = f"{source.strip().lower()}|{url.strip()}|{headline.strip()}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def arabic_to_ascii_digits(text: str) -> str:
    return text.translate(_ARABIC_DIGITS)


def canonicalize_ticker(raw: str | None) -> str:
    if not raw:
        return ""
    s = str(raw).strip().upper()
    if ":" in s:
        s = s.split(":", 1)[1]
    for suffix in (".CA", ".EGX"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
    return s.strip()


def normalize_cairo_date(raw: Any) -> date | None:
    """Parse common date strings/datetimes deterministically into an ISO Cairo calendar date."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo is not None else raw.replace(tzinfo=CAIRO_TZ)
        return dt.astimezone(CAIRO_TZ).date()
    if isinstance(raw, date):
        return raw

    text = arabic_to_ascii_digits(str(raw)).strip()
    if not text:
        return None

    m = _DATE_TOKEN_RE.search(text)
    if m:
        token = m.group(1).replace("/", "-")
        parts = token.split("-")
        try:
            if len(parts[0]) == 4:
                return date(int(parts[0]), int(parts[1]), int(parts[2]))
            day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
            if year < 100:
                year += 2000
            return date(year, month, day)
        except ValueError:
            pass

    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone(CAIRO_TZ).date()
        return dt.date()
    except ValueError:
        return None


def normalize_cairo_timestamp(raw: Any) -> datetime | None:
    """Parse ISO timestamps or date strings deterministically into timezone-aware Africa/Cairo datetimes."""
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo is not None else raw.replace(tzinfo=CAIRO_TZ)
        return dt.astimezone(CAIRO_TZ)
    if isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day, tzinfo=CAIRO_TZ)

    text = arabic_to_ascii_digits(str(raw)).strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=CAIRO_TZ)
        return dt.astimezone(CAIRO_TZ)
    except ValueError:
        d = normalize_cairo_date(text)
        if d is None:
            return None
        return datetime(d.year, d.month, d.day, tzinfo=CAIRO_TZ)


def normalize_egp_amount(raw_value: str | int | float | Decimal, *, unit_hint: str = "") -> Decimal:
    """Convert raw numeric payouts to quantized EGP Decimal(10,4), enforcing piastres -> EGP guard."""
    if isinstance(raw_value, bool):
        raise ValueError(f"Invalid boolean monetary amount: {raw_value!r}")

    text = arabic_to_ascii_digits(str(raw_value)).strip()
    hint_combined = f"{text} {arabic_to_ascii_digits(unit_hint)}".strip()
    is_piastres = bool(_PIASTRE_RE.search(hint_combined))

    if isinstance(raw_value, Decimal):
        val = raw_value
    elif isinstance(raw_value, (int, float)):
        if pd.isna(raw_value):
            raise ValueError("Monetary amount is NaN")
        val = Decimal(str(raw_value))
    else:
        cleaned = text.replace(",", "")
        m = _NUM_RE.search(cleaned)
        if not m:
            raise ValueError(f"Could not parse monetary amount from {raw_value!r}")
        try:
            val = Decimal(m.group(1))
        except InvalidOperation as exc:
            raise ValueError(f"Invalid decimal amount {raw_value!r}") from exc

    if not val.is_finite() or val < 0:
        raise ValueError(f"Monetary amount must be finite and non-negative, got {val!r}")
    if is_piastres:
        val = val / Decimal("100")
    if val >= Decimal("1000000"):
        raise ValueError(f"Implausible per-share EGP amount >= 1,000,000: {val}")
    return val.quantize(EGP_QUANT, rounding=ROUND_HALF_UP)


def refine_quotes(
    raw_df: pd.DataFrame,
    *,
    updated_at: datetime | None = None,
    source_id: str = "TRADINGVIEW_SCANNER",
) -> pd.DataFrame:
    """Normalize TradingView EGX scanner dataframe cleanly with session & confidence metadata."""
    cols = [
        "ticker",
        "name",
        "sector",
        "close",
        "change_pct",
        "volume",
        "market_cap",
        "pe_ttm",
        "div_yield",
        "updated_at",
        "source_id",
        "session_date",
        "confidence",
        "observed_at",
    ]
    if raw_df is None or raw_df.empty:
        return pd.DataFrame(columns=cols)

    df = raw_df.copy()
    raw_ticker = df["ticker"] if "ticker" in df.columns else df.get("name", pd.Series(dtype=str))
    df["ticker"] = raw_ticker.map(canonicalize_ticker)
    df = df[df["ticker"].astype(bool)].copy()
    if df.empty:
        return pd.DataFrame(columns=cols)

    desc = df["description"] if "description" in df.columns else df.get("name", df["ticker"])
    df["name"] = desc.fillna(df["ticker"]).astype(str).str.strip()
    df["sector"] = df["sector"].where(df["sector"].notna(), None) if "sector" in df.columns else None

    num_map = {
        "close": "close",
        "change": "change_pct",
        "volume": "volume",
        "market_cap_basic": "market_cap",
        "price_earnings_ttm": "pe_ttm",
        "dividends_yield_current": "div_yield",
    }
    for src, dst in num_map.items():
        if src in df.columns:
            df[dst] = pd.to_numeric(df[src], errors="coerce")
        else:
            df[dst] = pd.NA

    # DuckDB BIGINT column: convert finite non-negative volumes cleanly, preserving NULLs
    def _safe_vol(v: Any) -> int | None:
        if pd.isna(v):
            return None
        try:
            fv = float(v)
        except (TypeError, ValueError):
            return None
        return int(round(fv)) if math.isfinite(fv) and fv >= 0 else None

    df["volume"] = df["volume"].map(_safe_vol)

    ts = updated_at or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=CAIRO_TZ)
    ts_utc = ts.astimezone(timezone.utc)
    df["updated_at"] = ts.astimezone(CAIRO_TZ)
    df["observed_at"] = ts_utc
    df["source_id"] = str(source_id or "TRADINGVIEW_SCANNER").strip()

    try:
        from egxlab.lakehouse.sources.bars_tv import classify_tv_observation
        from egxlab.staging.core import EgxCalendar

        _cal = EgxCalendar.load()
        obs_meta = [
            classify_tv_observation({"volume": v}, observed_at_utc=ts_utc, calendar=_cal)
            for v in df["volume"].tolist()
        ]
    except ImportError:
        import csv
        from datetime import time as _dt_time
        from pathlib import Path as _Path

        cfg_dir = _Path(__file__).resolve().parents[2] / "config"
        hols: set[date] = set()
        cal_csv = cfg_dir / "egx_calendar.csv"
        if cal_csv.is_file():
            for row_c in csv.DictReader(cal_csv.read_text(encoding="utf-8").splitlines()):
                if row_c.get("kind") in ("holiday", "exceptional_closure"):
                    try:
                        d0 = date.fromisoformat(str(row_c["date"]).strip())
                        u_raw = str(row_c.get("until") or "").strip()
                        d1 = date.fromisoformat(u_raw) if u_raw else d0
                        while d0 <= d1:
                            hols.add(d0)
                            d0 += timedelta(days=1)
                    except (KeyError, ValueError):
                        pass
        hrs_wins: list[tuple[date, date, _dt_time, _dt_time]] = []
        hrs_csv = cfg_dir / "egx_session_hours.csv"
        if hrs_csv.is_file():
            for row_h in csv.DictReader(hrs_csv.read_text(encoding="utf-8").splitlines()):
                try:
                    d0 = date.fromisoformat(str(row_h["date"]).strip())
                    d1 = date.fromisoformat(str(row_h.get("until") or row_h["date"]).strip())
                    oh, om = (int(x) for x in str(row_h.get("open_local", "10:00")).split(":", 1))
                    ch, cm = (int(x) for x in str(row_h.get("close_local", "14:30")).split(":", 1))
                    hrs_wins.append((d0, d1, _dt_time(oh, om), _dt_time(ch, cm)))
                except (KeyError, ValueError):
                    pass

        def _is_sess_sa(d_chk: date) -> bool:
            return d_chk.weekday() in (6, 0, 1, 2, 3) and d_chk not in hols

        def _hrs_sa(d_chk: date) -> tuple[_dt_time, _dt_time]:
            for s0, s1, o_t, c_t in hrs_wins:
                if s0 <= d_chk <= s1:
                    return o_t, c_t
            return _dt_time(10, 0), _dt_time(14, 30)

        obs_c = ts_utc.astimezone(CAIRO_TZ)
        obs_day = obs_c.date()
        is_sess = _is_sess_sa(obs_day)
        open_t, close_t = _hrs_sa(obs_day)
        intraday = is_sess and (open_t <= obs_c.time() < close_t)
        if intraday:
            eff_sess = obs_day
        else:
            d_cur = obs_day if (is_sess and obs_c.time() >= close_t) else obs_day - timedelta(days=1)
            while not _is_sess_sa(d_cur):
                d_cur -= timedelta(days=1)
            eff_sess = d_cur

        obs_meta = [
            {
                "session_date": eff_sess,
                "confidence": "LOW_INTRADAY" if intraday else ("MEDIUM_VENDOR_EOD" if (v is not None and float(v) > 0) else "STALE_SUSPENDED"),
            }
            for v in df["volume"].tolist()
        ]
    df["session_date"] = [m["session_date"] for m in obs_meta]
    df["confidence"] = [m["confidence"] for m in obs_meta]

    out = (
        df[cols]
        .drop_duplicates(subset=["ticker"], keep="first")
        .sort_values("ticker")
        .reset_index(drop=True)
    )
    return out


def _detect_event_type(line: str) -> str | None:
    low = line.lower()
    if any(k in low for k in ("distribution", "payment date", "توزيع", "صرف الكوبون", "تاريخ الصرف")):
        return "Distribution"
    if any(k in low for k in ("record date", "نهاية الحق", "حامل السهم")):
        return "Record"
    if any(k in low for k in ("ex-dividend", "ex dividend", "ex-date")):
        return "Ex-Dividend"
    return None


def extract_pdf_dividend_events(
    pdf_bytes: bytes,
    *,
    pdf_sha256: str,
    fallback_ticker: str | None = None,
    fallback_company: str | None = None,
) -> list[DeterministicEvent]:
    """Extract deterministic corporate dividend dates & EGP amounts from PDF text/tables."""
    text_chunks: list[str] = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages[:8]:
            txt = page.extract_text() or ""
            if txt.strip():
                text_chunks.append(txt)
            for table in page.extract_tables() or []:
                for row in table:
                    cells = [str(c).strip() for c in (row or []) if c]
                    if cells:
                        text_chunks.append(" | ".join(cells))

    full_text = arabic_to_ascii_digits("\n".join(text_chunks))
    if not full_text.strip():
        return []

    ticker = canonicalize_ticker(fallback_ticker)
    if not ticker:
        for m in _TICKER_RE.finditer(full_text):
            cand = m.group(1)
            if cand not in {"PDF", "EGP", "EGX", "USD", "DATE", "PAGE", "COUPON"}:
                ticker = cand
                break
    if not ticker:
        ticker = "MARKET"

    company = (fallback_company or ticker).strip()
    amount_match = re.search(
        r"(?:coupon|dividend|payout|amount|كوبون|قيمة التوزيع)[^\d]{0,24}(\d+(?:\.\d+)?)\s*(EGP|LE|جنيه|piastres?|pts?|قرش|قروش)?",
        full_text,
        re.IGNORECASE,
    )
    amount_egp: Decimal | None = None
    if amount_match:
        try:
            amount_egp = normalize_egp_amount(amount_match.group(1), unit_hint=amount_match.group(2) or "")
        except ValueError:
            amount_egp = None

    events: list[DeterministicEvent] = []
    seen_ids: set[str] = set()
    for line in full_text.splitlines():
        ev_type = _detect_event_type(line)
        if not ev_type:
            continue
        ev_date = normalize_cairo_date(line)
        if ev_date is None:
            continue
        raw_id = f"{pdf_sha256}|{ticker}|{ev_type}|{ev_date.isoformat()}"
        ev_id = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:24]
        if ev_id in seen_ids:
            continue
        seen_ids.add(ev_id)
        events.append(
            DeterministicEvent(
                event_id=ev_id,
                ticker=ticker,
                company_name=company,
                event_type=ev_type,
                event_date=ev_date,
                amount_egp=amount_egp,
                notes=f"Deterministic PDF extraction (sha256={pdf_sha256[:12]}).",
            )
        )
    return events


def _epoch_to_cairo_date(val: Any) -> date | None:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num <= 0:
        return None
    return datetime.fromtimestamp(num, tz=timezone.utc).astimezone(CAIRO_TZ).date()


def extract_tv_dividend_events(
    raw_df: pd.DataFrame,
    *,
    today_cairo: date | None = None,
) -> list[DeterministicEvent]:
    """Deterministically convert TradingView EGX upcoming & recent dividend schedules into Events."""
    if raw_df is None or raw_df.empty:
        return []

    ref_today = today_cairo or datetime.now(timezone.utc).astimezone(CAIRO_TZ).date()
    cutoff = ref_today - timedelta(days=14)
    events: list[DeterministicEvent] = []
    seen_keys: set[tuple[str, str, date]] = set()

    windows = (
        ("dividend_ex_date_upcoming", "dividend_payment_date_upcoming", "dividend_amount_upcoming"),
        ("dividend_ex_date_recent", "dividend_payment_date_recent", "dividend_amount_recent"),
    )
    for row in raw_df.to_dict(orient="records"):
        raw_t = row.get("ticker") if "ticker" in row else row.get("name")
        ticker = canonicalize_ticker(str(raw_t or ""))
        if not ticker:
            continue
        company = str(row.get("description") or row.get("name") or ticker).strip() or ticker

        for ex_col, pay_col, amt_col in windows:
            raw_amt = row.get(amt_col)
            amount_egp: Decimal | None = None
            if raw_amt is not None and not (isinstance(raw_amt, float) and pd.isna(raw_amt)):
                try:
                    num_amt = float(raw_amt)
                    if math.isfinite(num_amt) and num_amt > 0:
                        amount_egp = normalize_egp_amount(num_amt)
                except (TypeError, ValueError):
                    amount_egp = None

            for ev_type, col_name in (("Ex-Dividend", ex_col), ("Distribution", pay_col)):
                ev_date = _epoch_to_cairo_date(row.get(col_name))
                if ev_date is None or ev_date < cutoff:
                    continue
                key = (ticker, ev_type, ev_date)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                ev_id = hashlib.sha256(f"tv|{ticker}|{ev_type}|{ev_date.isoformat()}".encode("utf-8")).hexdigest()[:24]
                events.append(
                    DeterministicEvent(
                        event_id=ev_id,
                        ticker=ticker,
                        company_name=company,
                        event_type=ev_type,
                        event_date=ev_date,
                        amount_egp=amount_egp,
                        notes="Deterministic TradingView EGX dividend schedule.",
                    )
                )

    events.sort(key=lambda e: (e.event_date, e.ticker, e.event_type))
    return events


def extract_egx_disclosure_dividend_events(
    disclosures: list[Any],
    *,
    known_tickers: set[str] | None = None,
) -> list[DeterministicEvent]:
    """Deterministically parse official EGX BFF cash dividend disclosures into Events."""
    events: list[DeterministicEvent] = []
    seen_ids: set[str] = set()

    for disc in disclosures:
        heading = str(getattr(disc, "heading", "") or "")
        content_html = str(getattr(disc, "content_html", "") or "")
        plain = re.sub(
            r"<br\s*/?>",
            "\n",
            html.unescape(content_html),
            flags=re.IGNORECASE,
        )
        plain = re.sub(r"<[^>]+>", " ", plain)
        plain = arabic_to_ascii_digits(plain)
        combined_low = f"{heading}\n{plain}".lower()

        if "bond dividend" in combined_low or "securitization" in combined_low:
            continue
        if "cash dividend" not in combined_low and "type of dividend : cash" not in combined_low:
            continue

        ticker = canonicalize_ticker(getattr(disc, "ticker_hint", None))
        if not ticker:
            rm = re.search(r"Reuters(?:\s*Code)?\s*:\s*([A-Z0-9.\-]+)", plain, re.IGNORECASE)
            if rm:
                ticker = canonicalize_ticker(rm.group(1))
        if not ticker:
            continue
        if known_tickers is not None and ticker not in known_tickers:
            continue

        comp_m = re.search(r"Company\s*Name\s*:\s*([^\n\r]+)", plain, re.IGNORECASE)
        company = comp_m.group(1).strip() if comp_m else ticker

        coupon_m = re.search(r"Coupon\s*No\.?\s*:\s*([0-9]+)", plain, re.IGNORECASE)
        coupon_str = f"Coupon #{coupon_m.group(1)}, " if coupon_m else ""

        amt_m = re.search(
            r"Dividend\s+per\s+Share\s*:\s*(EGP|LE|جنيه|piastres?|pts?|قرش|قروش)?\s*([0-9]+(?:[.,][0-9]+)?)\s*(EGP|LE|جنيه|piastres?|pts?|قرش|قروش)?",
            plain,
            re.IGNORECASE,
        )
        amount_egp: Decimal | None = None
        if amt_m:
            unit_hint = f"{amt_m.group(1) or ''} {amt_m.group(3) or ''}".strip()
            try:
                amount_egp = normalize_egp_amount(amt_m.group(2), unit_hint=unit_hint)
            except ValueError:
                amount_egp = None

        code = getattr(disc, "code", "")
        date_specs = (
            ("Distribution", r"Payment\s*Date\s*:\s*([^\n\r]+)"),
            ("Record", r"(?:Dividend\s*Date|Record\s*Date)\s*:\s*([^\n\r]+)"),
        )
        for ev_type, pat in date_specs:
            dm = re.search(pat, plain, re.IGNORECASE)
            if not dm:
                continue
            ev_date = normalize_cairo_date(dm.group(1))
            if ev_date is None:
                continue
            ev_id = hashlib.sha256(f"egx|{code}|{ticker}|{ev_type}|{ev_date.isoformat()}".encode("utf-8")).hexdigest()[:24]
            if ev_id in seen_ids:
                continue
            seen_ids.add(ev_id)
            events.append(
                DeterministicEvent(
                    event_id=ev_id,
                    ticker=ticker,
                    company_name=company,
                    event_type=ev_type,
                    event_date=ev_date,
                    amount_egp=amount_egp,
                    notes=f"Official EGX cash dividend notice ({coupon_str}ref #{code}).",
                )
            )

    events.sort(key=lambda e: (e.event_date, e.ticker, e.event_type))
    return events
