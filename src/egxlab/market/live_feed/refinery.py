"""Deterministic Refinery layer: Python + DuckDB + PyMuPDF/Regex ONLY (NO LLMs).

Handles SHA-256 deduplication, Arabic-Indic digits, piastres -> EGP guards, Cairo dates,
PDF corporate action extraction (PyMuPDF primary, optional pdfplumber fallback), and
direct core calendar + TV observation classification.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import html
import io
import math
import re
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

try:
    import fitz  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    fitz = None  # type: ignore[assignment]

try:
    import pdfplumber  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    pdfplumber = None  # type: ignore[assignment]

from egxlab.lakehouse.sources.bars_tv import classify_tv_observation
from egxlab.staging.core import EgxCalendar

CAIRO_TZ = ZoneInfo("Africa/Cairo")
EGP_QUANT = Decimal("0.0001")

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")
_PIASTRE_RE = re.compile(r"\b(piast(?:re|er)s?|pts?|قرش|قروش)\b", re.IGNORECASE)
_FOREIGN_RE = re.compile(r"\b(?:USD|EUR|GBP|SAR|AED|KWD|dollars?|euros?)\b|[$€£]|دولار|يورو|ريال|درهم|دينار", re.IGNORECASE)
_NUM_RE = re.compile(r"([+-]?)(\d(?:[\d.,]*\d)?)")
_EGP_PAIR_RE = re.compile(
    r"(?:(?<![\d.,])(\d(?:[\d.,]*\d)?)[ \t]*)?"
    r"(?<![^\W\d_])(EGP|L\.?E|جنيه|piast(?:re|er)s?|pts?|قرش|قروش)(?![^\W\d_])"
    r"(?:\.?[ \t]*(\d(?:[\d.,]*\d)?))?",
    re.IGNORECASE,
)
_NOMINAL_BEFORE_RE = re.compile(r"(?:\b(?:nominal|par|face)\b|اسمية)[^\d]{0,80}$", re.IGNORECASE)
_NOMINAL_AFTER_RE = re.compile(r"^[^\w(]*(?:of\s+)?(?:nominal|par|face)\b", re.IGNORECASE)
_PAYOUT_LABEL_RE = re.compile(r"coupon|dividend|payout|(?<!nominal )(?<!par )(?<!face )amount(?!ing)|كوبون|قيمة التوزيع", re.IGNORECASE)
_TICKER_RE = re.compile(r"\b([A-Z]{3,6})\b")
_DATE_TOKEN_RE = re.compile(
    r"\b(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})\b"
)


@dataclass(frozen=True)
class DeterministicEvent:
    event_id: str
    ticker: str
    company_name: str
    event_type: str
    event_date: date
    amount_egp: Decimal | None
    notes: str = ""


def canonical_event_dedup_key(ev: DeterministicEvent) -> tuple[str, str, str]:
    """Canonical key for prioritizing official EGX notices over vendor estimates."""
    return (ev.ticker.upper().strip(), ev.event_type.upper().strip(), ev.event_date.isoformat())


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_article_hash(source: str, url: str, headline: str) -> str:
    payload = f"{source.strip().lower()}|{url.strip()}|{headline.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def arabic_to_ascii_digits(text: str) -> str:
    return text.translate(_ARABIC_DIGITS)


def canonicalize_ticker(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = raw.strip().upper()
    if ":" in cleaned:
        cleaned = cleaned.split(":", 1)[-1]
    for suffix in (".CA", ".EGX", ".EY"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
    return re.sub(r"[^A-Z0-9]", "", cleaned)


def normalize_cairo_date(raw: str | date | datetime | None) -> date | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        if raw.tzinfo is not None:
            return raw.astimezone(CAIRO_TZ).date()
        return raw.date()
    if isinstance(raw, date):
        return raw

    text = arabic_to_ascii_digits(str(raw)).strip()
    m = _DATE_TOKEN_RE.search(text)
    if not m:
        return None
    tok = m.group(1)
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(tok, fmt).date()
        except ValueError:
            continue
    return None


def normalize_cairo_timestamp(raw: str | datetime | date | None) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw.astimezone(CAIRO_TZ) if raw.tzinfo else raw.replace(tzinfo=CAIRO_TZ)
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


def _plain_number(token: str) -> Decimal:
    """Read one printed number; a form that could mean two different numbers ("1,250") is refused, never guessed."""
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d+|[1-9]\d{0,2}(?:,\d{3}){2,}", token):
        token = token.replace(",", "")
    elif re.fullmatch(r"0,\d+|\d+,(?:\d{1,2}|\d{4,})", token):
        token = token.replace(",", ".")
    if not re.fullmatch(r"\d+(?:\.\d+)?", token):
        raise ValueError(f"Ambiguous number {token!r}")
    return Decimal(token)


def _single_egp_amount(segments: list[str]) -> Decimal | None:
    """The one EGP or piastre amount printed in these text segments; None when there is none or they disagree."""
    found: set[Decimal] = set()
    for seg in segments:
        for m in _EGP_PAIR_RE.finditer(seg):
            before, unit, after = m.groups()
            if _NOMINAL_BEFORE_RE.search(seg[:m.start()]) or _NOMINAL_AFTER_RE.search(seg[m.end():]):
                continue                            # the share's nominal value is not a payout
            if before and after:                    # "15 EGP 0.50": the unit could belong to either number
                return None
            if before or after:
                try:
                    found.add(normalize_egp_amount(before or after, unit_hint=unit))
                except ValueError:
                    continue
    return found.pop() if len(found) == 1 else None


def normalize_egp_amount(raw_value: str | int | float | Decimal, *, unit_hint: str = "") -> Decimal:
    """Convert raw numeric payouts to quantized EGP Decimal(10,4), enforcing piastres -> EGP guard."""
    if isinstance(raw_value, bool):
        raise ValueError(f"Invalid boolean monetary amount: {raw_value!r}")

    text = arabic_to_ascii_digits(str(raw_value)).strip()
    hint_combined = f"{text} {arabic_to_ascii_digits(unit_hint)}".strip()
    is_piastres = bool(_PIASTRE_RE.search(hint_combined))
    if _FOREIGN_RE.search(hint_combined):
        raise ValueError(f"Not an EGP amount: {hint_combined!r}")

    if isinstance(raw_value, Decimal):
        val = raw_value
    elif isinstance(raw_value, (int, float)):
        if pd.isna(raw_value):
            raise ValueError("Monetary amount is NaN")
        val = Decimal(str(raw_value))
    else:
        m = _NUM_RE.search(text)
        if not m:
            raise ValueError(f"Could not parse monetary amount from {raw_value!r}")
        val = _plain_number(m.group(2)) * (-1 if m.group(1) == "-" else 1)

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

    cal = EgxCalendar.load()
    obs_meta = [
        classify_tv_observation({"volume": v}, observed_at_utc=ts_utc, calendar=cal)
        for v in df["volume"].tolist()
    ]
    df["session_date"] = [m["session_date"] for m in obs_meta]
    df["confidence"] = [m["confidence"] for m in obs_meta]

    return (
        df[cols]
        .drop_duplicates(subset=["ticker"], keep="first")
        .sort_values("ticker")
        .reset_index(drop=True)
    )


def _detect_event_type(line: str) -> str | None:
    low = line.lower()
    if any(k in low for k in ("distribution", "payment", "صرف الكوبون", "تاريخ التوزيع", "توزيع نقدي")):
        return "Distribution"
    if any(k in low for k in ("record date", "نهاية الحق", "حامل السهم")):
        return "Record"
    if any(k in low for k in ("ex-dividend", "ex dividend", "ex-date")):
        return "Ex-Dividend"
    return None


def _extract_pdf_text_chunks(pdf_bytes: bytes) -> str:
    """Extract PDF text with PyMuPDF first and optional pdfplumber fallback (no AttributeError)."""
    chunks: list[str] = []
    if fitz is not None:
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            for i in range(min(len(doc), 8)):
                txt = doc[i].get_text("text") or ""
                if txt.strip():
                    chunks.append(txt)
        return "\n".join(chunks)
    if pdfplumber is not None:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages[:8]:
                txt = page.extract_text() or ""
                if txt.strip():
                    chunks.append(txt)
                for table in page.extract_tables() or []:
                    for row in table:
                        cells = [str(c).strip() for c in (row or []) if c]
                        if cells:
                            chunks.append(" | ".join(cells))
        return "\n".join(chunks)
    return ""


def extract_pdf_dividend_events(
    pdf_bytes: bytes,
    *,
    pdf_sha256: str,
    fallback_ticker: str | None = None,
    fallback_company: str | None = None,
) -> list[DeterministicEvent]:
    """Extract deterministic corporate dividend dates & EGP amounts from PDF text."""
    try:
        raw_text = _extract_pdf_text_chunks(pdf_bytes)
    except Exception:
        return []
    full_text = arabic_to_ascii_digits(raw_text)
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
    # 80 characters after each payout label, cut at a space so no number is read half
    amount_egp = _single_egp_amount([
        (full_text[m.end():m.end() + 80] + " ").rsplit(None, 1)[0] if m.end() + 80 < len(full_text) else full_text[m.end():]
        for m in _PAYOUT_LABEL_RE.finditer(full_text)
    ])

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

        amt_m = re.search(r"Dividend\s+per\s+Share\s*:\s*([^\n\r]*)", plain, re.IGNORECASE)
        amount_egp = _single_egp_amount([amt_m.group(1)]) if amt_m else None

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


__all__ = [
    "CAIRO_TZ",
    "EGP_QUANT",
    "DeterministicEvent",
    "canonical_event_dedup_key",
    "compute_bytes_sha256",
    "compute_article_hash",
    "arabic_to_ascii_digits",
    "canonicalize_ticker",
    "normalize_cairo_date",
    "normalize_cairo_timestamp",
    "normalize_egp_amount",
    "refine_quotes",
    "extract_pdf_dividend_events",
    "extract_tv_dividend_events",
    "extract_egx_disclosure_dividend_events",
]
