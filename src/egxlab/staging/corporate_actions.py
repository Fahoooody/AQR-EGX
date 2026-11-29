"""Multi-source RESEARCH_ONLY EGX corporate actions, fundamentals, and dividend backfill collectors.

Combines five zero-EGX-quota feeds without ever admitting financial figures, adjusting production
prices automatically, or verifying exchange calendar sessions:

1. Official EGX Disclosure Recovery Ledger extractor (``disclosure_recovery.sqlite``, read-only).
2. FoudaLens SSR Corporate Actions calendar (``https://foudalens.com/en/corporate-actions``, 1 GET/day).
3. TradingView Egypt Scanner fundamentals (``https://scanner.tradingview.com/egypt/scan``, 1 POST/day).
4. StockAnalysis EGX multi-year dividend ledger (SvelteKit ``__data.json``, polite incremental batches).
5. EODHD targeted ``/api/splits/`` lookup strictly for ``SPLIT_OR_BASIS_DIFF`` reconciliation symbols.
"""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import html as html_lib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from typing import Any, Callable, Sequence
import urllib.error
import urllib.request

from egxlab.extract.disclosure_tagger import EventTag, tag_disclosure
from egxlab.market.build import latest_snapshot

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

FOUDALENS_URL = "https://foudalens.com/en/corporate-actions"
TRADINGVIEW_SCAN_URL = "https://scanner.tradingview.com/egypt/scan"
STOCKANALYSIS_DIV_URL = "https://stockanalysis.com/quote/egx/{ticker}/dividend/__data.json"
EODHD_SPLITS_URL = "https://eodhd.com/api/splits/{ticker}.EGX?api_token={token}&fmt=json"

TRADINGVIEW_COLUMNS: tuple[str, ...] = (
    "name",
    "description",
    "close",
    "change",
    "volume",
    "market_cap_basic",
    "dividend_yield_recent",
    "dividends_per_share_fq",
    "dps_common_stock_prim_issue_fy",
    "earnings_release_date",
    "earnings_release_next_date",
    "price_earnings_ttm",
    "price_book_fq",
    "return_on_equity",
    "total_shares_outstanding_fundamental",
    "sector",
    "industry",
)

_CORP_ACTION_TAGS = frozenset(
    {
        EventTag.DIVIDEND.value,
        EventTag.CAPITAL_ACTION.value,
        EventTag.GENERAL_ASSEMBLY.value,
        EventTag.BOND_COUPON_OR_REDEMPTION.value,
        EventTag.LISTING_OR_DELISTING.value,
        EventTag.TRADING_HALT_OR_RESUME.value,
    }
)

_TICKER_CA_PAREN_RE = re.compile(r"\(([A-Z0-9]{2,20}\.CA)\)")
_TICKER_PAREN_RE = re.compile(r"\(([A-Z0-9]{3,20})\)")
_PAREN_NOISE = frozenset({"AGM", "EGM", "EGP", "USD", "EUR", "GBP", "SAE", "EGX", "FRA", "ETF", "REIT"})
_COUPON_NO_RE = re.compile(r"(?:Coupon\s*(?:No\.?|#)?\s*\(?(\d+)\)?|كوبون(?:\s*السند)?\s*(?:رقم\s*)?\(?(\d+)\)?)", re.I)
_AMOUNT_CURR_RE = re.compile(r"(?<![\d,])((?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)\s*(EGP|USD|EUR|GBP)\b", re.I)
_TOKEN_RE = re.compile(r"[A-Za-z0-9._-]{8,200}")
_EODHD_SAFE_TICKER_RE = re.compile(r"^[A-Z0-9]{1,20}$")
MAX_RESPONSE_BYTES = 4 * 1024 * 1024

_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

# Signature: fetcher(url: str, *, method: str = "GET", body: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, bytes]
FetcherFn = Callable[..., tuple[int, bytes]]


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write ``payload`` as UTF-8 JSON atomically via temp file + ``os.replace``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse automatic HTTP redirects so query credentials never forward cross-origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def default_fetcher(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 20,
) -> tuple[int, bytes]:
    """HTTP client using Python stdlib without redirects, unbounded reads, or credential logging."""
    hdrs = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json,*/*"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as resp:
            return int(resp.status), resp.read(MAX_RESPONSE_BYTES + 1)[:MAX_RESPONSE_BYTES]
    except urllib.error.HTTPError as exc:
        with exc:
            return int(exc.code), exc.read(65536)


def _load_json_if_valid(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def _strip_tags(fragment: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", fragment)
    txt = html_lib.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def _parse_amount_currency(text: str) -> tuple[str | None, str | None]:
    m = _AMOUNT_CURR_RE.search(text or "")
    if not m:
        return None, None
    try:
        dec = str(Decimal(m.group(1).replace(",", "")))
    except InvalidOperation:
        return None, None
    return dec, m.group(2).upper()


def _finite_float(val: Any) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
        return float(val)
    return None


def _epoch_to_iso_date(val: Any) -> str | None:
    fval = _finite_float(val)
    if fval is None or fval <= 0:
        return None
    try:
        return datetime.fromtimestamp(fval, tz=timezone.utc).date().isoformat()
    except (OSError, OverflowError, ValueError):
        return None


# --------------------------------------------------------------------------- 1. Official EGX Disclosure Extractor

_ACTION_TYPE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("BOND_COUPON", re.compile(r"\bbond\s+dividends?\b|\bsecuritization\b|\bpartial\s+redemption\b|توريق|كوبون\s+(?:السند|سندات)|استهلاك\s+جزئ", re.I)),
    ("STOCK_DIVIDEND_BONUS", re.compile(r"\bstock\s+dividends?\b|\bbonus\s+shares?\b|أسهم\s+مجانية|اسهم\s+مجانية", re.I)),
    ("CASH_DIVIDEND", re.compile(r"\bdividends?\b|\bcash\s+distribution\b|توزيع(?:ات)?\s+نقدي|توزيع\s+أرباح|كوبون\s+نقدي", re.I)),
    ("STOCK_SPLIT", re.compile(r"\bstock\s+split\b|\bpar\s+value\s+split\b|تجزئة\s+القيمة\s+الاسمية|تجزئة\s+السهم", re.I)),
    ("CAPITAL_INCREASE_RIGHTS", re.compile(r"\bcapital\s+increase\b|\brights?\s+issue\b|زيادة\s+رأس\s+المال|حق\s+اكتتاب", re.I)),
    ("EGM", re.compile(r"\begm\b|\bextraordinary\s+(?:general\s+)?assembly\b|جمعية\s+عامة\s+غير\s+عادية", re.I)),
    ("AGM", re.compile(r"\bagm\b|\bordinary\s+(?:general\s+)?assembly\b|\bgeneral\s+assembly\b|الجمعية\s+العامة", re.I)),
    ("TRADING_HALT_OR_RESUME", re.compile(r"\bsuspend|\bhalt|\bresume\s+of\s+trading\b|إيقاف\s+التعامل|ايقاف\s+التعامل|إعادة\s+التعامل", re.I)),
    ("LISTING_DECISION", re.compile(r"\blisting\s+(?:committee|announcement)|\bdelisting\b|\bcommencement\b|لجنة\s+القيد|قيد\s+أسهم|شطب\s+قيد", re.I)),
)


def _classify_official_action_type(title_en: str, title_ar: str, primary_tag: str) -> str:
    combined = f"{title_en}\n{title_ar}"
    for label, pattern in _ACTION_TYPE_RULES:
        if pattern.search(combined):
            return label
    return primary_tag or "CORPORATE_ACTION"


def _extract_ticker_and_coupon(title_en: str, title_ar: str) -> tuple[str | None, int | None]:
    ticker: str | None = None
    for text in (title_en, title_ar):
        ca_m = _TICKER_CA_PAREN_RE.search(text or "")
        if ca_m:
            ticker = ca_m.group(1)[:-3].upper()
            break
    if not ticker:
        for text in (title_en, title_ar):
            for pm in _TICKER_PAREN_RE.finditer(text or ""):
                cand = pm.group(1).upper()
                if cand in _PAREN_NOISE or cand.isdigit():
                    continue
                ticker = cand
                break
            if ticker:
                break
    coupon: int | None = None
    for text in (title_en, title_ar):
        cm = _COUPON_NO_RE.search(text or "")
        if cm:
            num_str = cm.group(1) or cm.group(2)
            if num_str:
                coupon = int(num_str)
                break
    return ticker, coupon


def extract_official_egx_corporate_actions(disclosure_db_path: Path) -> dict[str, Any]:
    """Extract structured corporate-action notices read-only from ``disclosure_recovery.sqlite``."""
    base: dict[str, Any] = {
        "source": "EGX_OFFICIAL_DISCLOSURES",
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "status": "UNAVAILABLE",
        "total_sightings_scanned": 0,
        "action_count": 0,
        "counts_by_action_type": {},
        "items": [],
    }
    if not disclosure_db_path.is_file():
        return base

    uri = f"{disclosure_db_path.resolve().as_uri()}?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='recovery_sighting'"
            ).fetchone()
            if not has_tbl:
                return base
            rows = conn.execute(
                """
                SELECT code, heading_en, heading_ar, source_published_raw, captured_at, content_sha256
                FROM recovery_sighting
                ORDER BY COALESCE(source_published_raw, captured_at) DESC, code DESC
                """
            ).fetchall()
    except sqlite3.Error as exc:
        return {**base, "status": "ERROR", "error": f"{type(exc).__name__}: {exc}"}

    counts: dict[str, int] = {}
    items: list[dict[str, Any]] = []
    for code_raw, heading_en, heading_ar, pub_raw, cap_at, sha in rows:
        en = str(heading_en or "").strip()
        ar = str(heading_ar or "").strip()
        tagged = tag_disclosure(
            code=int(code_raw),
            title_en=en,
            title_ar=ar,
            source_time_label=str(pub_raw or ""),
            recorded_at_utc=str(cap_at) if cap_at else None,
        )
        tag_vals = [t.value for t in tagged.tags]
        if tagged.primary_tag.value not in _CORP_ACTION_TAGS and not any(t in _CORP_ACTION_TAGS for t in tag_vals):
            continue
        action_type = _classify_official_action_type(en, ar, tagged.primary_tag.value)
        ticker, coupon = _extract_ticker_and_coupon(en, ar)
        counts[action_type] = counts.get(action_type, 0) + 1
        items.append(
            {
                "source": "EGX_OFFICIAL",
                "code": int(code_raw),
                "ticker": ticker,
                "action_type": action_type,
                "primary_tag": tagged.primary_tag.value,
                "tags": tag_vals,
                "coupon_number": coupon,
                "published_raw": str(pub_raw or ""),
                "event_date": str(pub_raw or "")[:10] if pub_raw else None,
                "recorded_at_utc": str(cap_at) if cap_at else None,
                "title_en": en,
                "title_ar": ar,
                "content_sha256": str(sha or ""),
                "admission": "RESEARCH_ONLY",
            }
        )

    return {
        **base,
        "status": "OK",
        "total_sightings_scanned": len(rows),
        "action_count": len(items),
        "counts_by_action_type": counts,
        "items": items,
    }


# --------------------------------------------------------------------------- 2. FoudaLens SSR Calendar Scraper

def _resolve_foudalens_date(day_num: int, month_abbr: str, section: str, ref_date: date) -> str | None:
    month = _MONTH_MAP.get(month_abbr.strip().lower())
    if month is None or not 1 <= day_num <= 31:
        return None
    candidates: list[date] = []
    for y in (ref_date.year - 1, ref_date.year, ref_date.year + 1):
        try:
            candidates.append(date(y, month, day_num))
        except ValueError:
            continue
    if not candidates:
        return None
    if section == "UPCOMING":
        future_or_recent = [d for d in candidates if d >= ref_date - timedelta(days=7)]
        pool = future_or_recent or candidates
        return min(pool, key=lambda d: abs((d - ref_date).days)).isoformat()
    if section == "PAST":
        past_or_recent = [d for d in candidates if d <= ref_date + timedelta(days=7)]
        pool = past_or_recent or candidates
        return min(pool, key=lambda d: abs((d - ref_date).days)).isoformat()
    return min(candidates, key=lambda d: abs((d - ref_date).days)).isoformat()


def parse_foudalens_corporate_actions_html(
    raw_bytes: bytes,
    *,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Parse FoudaLens ``/en/corporate-actions`` SSR HTML into structured event records."""
    ref_date = reference_date or datetime.now(timezone.utc).date()
    sha = hashlib.sha256(raw_bytes).hexdigest()
    html_text = raw_bytes.decode("utf-8", "replace")
    main_m = re.search(r"<main[^>]*>(.*?)</main>", html_text, re.S | re.I)
    region = main_m.group(1) if main_m else html_text

    # Scan headings and event <li> cards in document order to track UPCOMING vs PAST sections.
    token_re = re.compile(
        r"<h[1234][^>]*>(?P<heading>.*?)</h[1234]>|"
        r"<li[^>]*class=\"[^\"]*relative\s+px-1[^\"]*\"[^>]*>(?P<li>.*?)</li>",
        re.S | re.I,
    )

    section = "UNKNOWN"
    items: list[dict[str, Any]] = []
    counts_by_section: dict[str, int] = {}
    counts_by_type: dict[str, int] = {}

    for match in token_re.finditer(region):
        heading = match.group("heading")
        if heading is not None:
            htext = _strip_tags(heading).lower()
            if "coming up" in htext or "upcoming" in htext:
                section = "UPCOMING"
            elif "already happened" in htext or "past" in htext:
                section = "PAST"
            continue

        li = match.group("li")
        if li is None:
            continue

        bdis = [_strip_tags(b) for b in re.findall(r"<bdi[^>]*>(.*?)</bdi>", li, re.S | re.I)]
        day_num: int | None = None
        month_abbr: str | None = None
        if len(bdis) >= 2 and bdis[0].isdigit() and bdis[1].strip().lower() in _MONTH_MAP:
            day_num = int(bdis[0])
            month_abbr = bdis[1]
        event_date = (
            _resolve_foudalens_date(day_num, month_abbr, section, ref_date)
            if (day_num is not None and month_abbr is not None)
            else None
        )

        # Link & aria-label e.g. aria-label="MPCI, Cash dividend" href="/en/stock/MPCI.CA"
        link_m = re.search(r"<a[^>]*>", li, re.S | re.I)
        aria_label = ""
        href = ""
        if link_m:
            tag = link_m.group(0)
            am = re.search(r'aria-label="([^"]*)"', tag)
            hm = re.search(r'href="([^"]*)"', tag)
            aria_label = html_lib.unescape(am.group(1)).strip() if am else ""
            href = html_lib.unescape(hm.group(1)).strip() if hm else ""

        egx_news_code: int | None = None
        nm = re.search(r"/en/news/(\d+)", href)
        if nm:
            egx_news_code = int(nm.group(1))

        # Status label ("Pays out", "Meeting", etc.) sits in the third div of the date column.
        status_m = re.search(r"text-\[10px\][^\"]*text-muted\"[^>]*>(.*?)</div>", li, re.S | re.I)
        status_label = _strip_tags(status_m.group(1)) if status_m else ""

        # Headline/title block inside flex-1
        headline_m = re.search(r"text-\[15px\]\s+font-medium[^\"]*\"[^>]*>(.*?)</span>", li, re.S | re.I)
        badge_m = re.search(r"rounded-md\s+border[^\"]*\"[^>]*>(.*?)</span>", li, re.S | re.I)
        event_type = _strip_tags(badge_m.group(1)) if badge_m else (_strip_tags(headline_m.group(1)) if headline_m else "")

        # Fallback event_type and safe ticker from aria_label ("TICKER, Type")
        ticker: str | None = None
        if aria_label and "," in aria_label:
            parts = [p.strip() for p in aria_label.split(",", 1)]
            if parts[0]:
                cand = parts[0].upper()
                if cand.endswith(".CA"):
                    cand = cand[:-3]
                if _EODHD_SAFE_TICKER_RE.fullmatch(cand):
                    ticker = cand
            if not event_type and len(parts) > 1:
                event_type = parts[1]

        # Extract ticker from stock href or third <bdi>
        sh = re.search(r"/en/stocks?/([A-Za-z0-9._-]+)", href)
        if sh:
            raw_t = sh.group(1).upper()
            ticker = raw_t[:-3] if raw_t.endswith(".CA") else raw_t
        if not ticker:
            for b in bdis[2:]:
                bt = b.strip().upper()
                if re.fullmatch(r"[A-Z0-9]{2,12}(?:\.CA)?", bt):
                    ticker = bt[:-3] if bt.endswith(".CA") else bt
                    break

        details_m = re.search(r"<p[^>]*>(.*?)</p>", li, re.S | re.I)
        details = _strip_tags(details_m.group(1)) if details_m else ""

        full_text = _strip_tags(li)
        amount_decimal, currency = _parse_amount_currency(full_text)
        amt_m = _AMOUNT_CURR_RE.search(full_text)
        amount_text = amt_m.group(0) if amt_m else None

        et_key = event_type or "Unknown"
        counts_by_section[section] = counts_by_section.get(section, 0) + 1
        counts_by_type[et_key] = counts_by_type.get(et_key, 0) + 1

        items.append(
            {
                "source": "FOUDALENS",
                "section": section,
                "event_date": event_date,
                "day": day_num,
                "month": month_abbr,
                "status_label": status_label,
                "event_type": et_key,
                "ticker": ticker,
                "amount_text": amount_text,
                "amount_decimal": amount_decimal,
                "currency": currency,
                "details": details,
                "href": href,
                "egx_news_code": egx_news_code,
                "admission": "RESEARCH_ONLY",
            }
        )

    return {
        "source": "FOUDALENS",
        "url": FOUDALENS_URL,
        "status": "OK" if items else "EMPTY",
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "raw_sha256": sha,
        "event_count": len(items),
        "counts_by_section": counts_by_section,
        "counts_by_type": counts_by_type,
        "items": items,
    }


def collect_foudalens_corporate_actions(
    out_dir: Path,
    *,
    fetcher: FetcherFn | None = None,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Fetch and parse ``https://foudalens.com/en/corporate-actions`` atomically."""
    fetch = fetcher or default_fetcher
    status_code, body = fetch(FOUDALENS_URL, method="GET", body=None, headers=None)
    if status_code != 200:
        raise RuntimeError(f"FoudaLens HTTP {status_code}")
    parsed = parse_foudalens_corporate_actions_html(body, reference_date=reference_date)
    atomic_write_json(out_dir / "foudalens_corporate_actions.json", parsed)
    return parsed


# --------------------------------------------------------------------------- 3. TradingView Egypt Fundamentals Scanner

def collect_tradingview_egypt_fundamentals(
    out_dir: Path,
    *,
    fetcher: FetcherFn | None = None,
) -> dict[str, Any]:
    """Fetch cross-sectional fundamentals for EGX symbols via TradingView Egypt scanner."""
    fetch = fetcher or default_fetcher
    req_body = json.dumps(
        {
            "columns": list(TRADINGVIEW_COLUMNS),
            "range": [0, 500],
            "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
        }
    ).encode("utf-8")
    status_code, body = fetch(
        TRADINGVIEW_SCAN_URL,
        method="POST",
        body=req_body,
        headers={"Content-Type": "application/json"},
    )
    if status_code != 200:
        raise RuntimeError(f"TradingView scanner HTTP {status_code}")
    sha = hashlib.sha256(body).hexdigest()
    doc = json.loads(body.decode("utf-8-sig"))
    raw_rows = doc.get("data") if isinstance(doc, dict) else None
    if not isinstance(raw_rows, list):
        raise ValueError("TradingView scanner response missing 'data' list")

    items: list[dict[str, Any]] = []
    for entry in raw_rows:
        if not isinstance(entry, dict):
            continue
        tv_sym = str(entry.get("s") or "")
        cols = entry.get("d")
        if not isinstance(cols, list) or len(cols) < len(TRADINGVIEW_COLUMNS):
            continue
        mapped = dict(zip(TRADINGVIEW_COLUMNS, cols))
        ticker = str(mapped.get("name") or tv_sym.split(":")[-1] or "").strip().upper()
        if not ticker:
            continue
        items.append(
            {
                "source": "TRADINGVIEW_SCANNER",
                "tv_symbol": tv_sym,
                "symbol": ticker,
                "description": str(mapped.get("description") or "").strip(),
                "close": _finite_float(mapped.get("close")),
                "change_pct": _finite_float(mapped.get("change")),
                "volume": _finite_float(mapped.get("volume")),
                "market_cap_basic": _finite_float(mapped.get("market_cap_basic")),
                "dividend_yield_recent": _finite_float(mapped.get("dividend_yield_recent")),
                "dividends_per_share_fq": _finite_float(mapped.get("dividends_per_share_fq")),
                "dps_annual_fy": _finite_float(mapped.get("dps_common_stock_prim_issue_fy")),
                "earnings_release_date": _epoch_to_iso_date(mapped.get("earnings_release_date")),
                "earnings_release_next_date": _epoch_to_iso_date(mapped.get("earnings_release_next_date")),
                "price_earnings_ttm": _finite_float(mapped.get("price_earnings_ttm")),
                "price_book_fq": _finite_float(mapped.get("price_book_fq")),
                "return_on_equity": _finite_float(mapped.get("return_on_equity")),
                "shares_outstanding": _finite_float(mapped.get("total_shares_outstanding_fundamental")),
                "sector": str(mapped.get("sector") or "").strip() or None,
                "industry": str(mapped.get("industry") or "").strip() or None,
                "admission": "RESEARCH_ONLY",
            }
        )

    items.sort(key=lambda r: (-(r["market_cap_basic"] or -1.0), r["symbol"]))
    out_doc: dict[str, Any] = {
        "source": "TRADINGVIEW_SCANNER",
        "url": TRADINGVIEW_SCAN_URL,
        "status": "OK" if items else "EMPTY",
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "raw_sha256": sha,
        "total_reported": int(doc.get("totalCount") or len(items)),
        "row_count": len(items),
        "rows": items,
    }
    atomic_write_json(out_dir / "tradingview_egypt_fundamentals.json", out_doc)
    return out_doc


# --------------------------------------------------------------------------- 4. StockAnalysis Multi-Year Dividend Backfill

def _decode_sveltekit_devalue(arr: list[Any], idx: Any = 0, depth: int = 0, active: set[int] | None = None) -> Any:
    """Safely decode SvelteKit ``__data.json`` devalue pool with cycle and depth limits."""
    if depth > 24 or type(idx) is not int or idx < 0 or idx >= len(arr):
        return idx if type(idx) is not int else None
    seen = active if active is not None else set()
    if idx in seen:
        return None
    val = arr[idx]
    if isinstance(val, dict):
        next_seen = seen | {idx}
        return {str(k): _decode_sveltekit_devalue(arr, v, depth + 1, next_seen) if type(v) is int else v for k, v in val.items()}
    if isinstance(val, list):
        next_seen = seen | {idx}
        return [_decode_sveltekit_devalue(arr, v, depth + 1, next_seen) if type(v) is int else v for v in val]
    return val


def parse_stockanalysis_dividend_json(ticker: str, raw_bytes: bytes) -> dict[str, Any]:
    """Decode StockAnalysis ``__data.json`` dividend endpoint for one EGX ticker."""
    sha = hashlib.sha256(raw_bytes).hexdigest()
    doc = json.loads(raw_bytes.decode("utf-8-sig"))
    nodes = doc.get("nodes") if isinstance(doc, dict) else None
    if not isinstance(nodes, list) or len(nodes) < 3:
        raise ValueError("StockAnalysis payload missing node[2]")
    node2 = nodes[2]
    if isinstance(node2, dict) and (
        node2.get("type") in ("error", "skip") or not isinstance(node2.get("data"), list) or not node2.get("data")
    ):
        return {
            "ticker": ticker,
            "status": "NO_DIVIDENDS",
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "raw_sha256": sha,
            "info_box": None,
            "info_table": {},
            "history_count": 0,
            "history": [],
        }
    pool = node2.get("data") if isinstance(node2, dict) else None
    if not isinstance(pool, list) or not pool:
        raise ValueError("StockAnalysis node[2].data missing")
    decoded = _decode_sveltekit_devalue(pool, 0)
    if not isinstance(decoded, dict):
        raise ValueError("StockAnalysis decoded root is not a dict")

    raw_info = decoded.get("infoTable") if isinstance(decoded.get("infoTable"), dict) else {}
    info_table = {
        "yield": raw_info.get("yield"),
        "annual": raw_info.get("annual"),
        "exdiv": raw_info.get("exdiv"),
        "frequency": raw_info.get("frequency"),
        "payout_ratio": raw_info.get("payoutRatio"),
        "growth": raw_info.get("growth"),
    }
    raw_hist = decoded.get("history") if isinstance(decoded.get("history"), list) else []
    history: list[dict[str, Any]] = []
    for row in raw_hist:
        if not isinstance(row, dict):
            continue
        amt_raw = str(row.get("amt") or "").strip()
        amt_dec, curr = _parse_amount_currency(amt_raw)
        history.append(
            {
                "ex_date": str(row.get("dt") or "").strip() or None,
                "amount_raw": amt_raw,
                "amount_decimal": amt_dec,
                "currency": curr,
                "declared_date": None if str(row.get("dec") or "").strip().lower() in ("", "n/a") else str(row.get("dec")).strip(),
                "record_date": None if str(row.get("record") or "").strip().lower() in ("", "n/a") else str(row.get("record")).strip(),
                "pay_date": None if str(row.get("pay") or "").strip().lower() in ("", "n/a") else str(row.get("pay")).strip(),
            }
        )

    return {
        "ticker": ticker,
        "status": "OK",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "raw_sha256": sha,
        "info_box": str(decoded.get("infoBox") or "").strip() or None,
        "info_table": info_table,
        "history_count": len(history),
        "history": history,
    }


def collect_stockanalysis_dividends(
    out_dir: Path,
    tickers: Sequence[str],
    *,
    limit: int = 15,
    min_age_days: int = 7,
    fetcher: FetcherFn | None = None,
    delay_seconds: float = 0.25,
) -> dict[str, Any]:
    """Incrementally backfill multi-year EGX cash dividend histories from StockAnalysis."""
    fetch = fetcher or default_fetcher
    store_path = out_dir / "stockanalysis_dividends.json"
    existing = _load_json_if_valid(store_path) or {}
    cached_tickers: dict[str, Any] = dict(existing.get("tickers") or {}) if isinstance(existing.get("tickers"), dict) else {}

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max(0, min_age_days))

    ordered_unique: list[str] = []
    seen: set[str] = set()
    for raw_t in tickers:
        t = str(raw_t or "").strip().upper()
        if t.endswith(".CA") or t.endswith(".EGX"):
            t = t.rsplit(".", 1)[0]
        if not t or not _EODHD_SAFE_TICKER_RE.fullmatch(t) or t in seen:
            continue
        seen.add(t)
        ordered_unique.append(t)

    selected: list[str] = []
    for t in ordered_unique:
        if len(selected) >= max(0, limit):
            break
        rec = cached_tickers.get(t)
        if isinstance(rec, dict) and isinstance(rec.get("checked_at_utc"), str):
            try:
                prev_dt = datetime.fromisoformat(rec["checked_at_utc"].replace("Z", "+00:00"))
                if prev_dt.tzinfo is None:
                    prev_dt = prev_dt.replace(tzinfo=timezone.utc)
                if prev_dt >= cutoff and rec.get("status") in ("OK", "NOT_FOUND", "NO_DIVIDENDS"):
                    continue
            except ValueError:
                pass
        selected.append(t)

    batch_errors: list[str] = []
    fetched_count = 0
    for idx, t in enumerate(selected):
        if idx > 0 and delay_seconds > 0:
            time.sleep(delay_seconds)
        url = STOCKANALYSIS_DIV_URL.format(ticker=t)
        try:
            st, body = fetch(url, method="GET", body=None, headers={"Accept": "application/json,*/*"})
            fetched_count += 1
            if st == 404:
                cached_tickers[t] = {
                    "ticker": t,
                    "status": "NOT_FOUND",
                    "checked_at_utc": now.isoformat(),
                    "history_count": 0,
                    "history": [],
                }
            elif st != 200:
                batch_errors.append(f"{t}: HTTP {st}")
            else:
                cached_tickers[t] = parse_stockanalysis_dividend_json(t, body)
        except Exception as exc:
            batch_errors.append(f"{t}: {type(exc).__name__}: {exc}")

    with_history = sum(1 for v in cached_tickers.values() if isinstance(v, dict) and int(v.get("history_count") or 0) > 0)
    total_rows = sum(int(v.get("history_count") or 0) for v in cached_tickers.values() if isinstance(v, dict))

    out_doc: dict[str, Any] = {
        "source": "STOCKANALYSIS",
        "status": "OK" if cached_tickers else ("ERROR" if batch_errors else "EMPTY"),
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "updated_at_utc": now.isoformat(),
        "batch_attempted": selected,
        "batch_fetched": fetched_count,
        "batch_errors": batch_errors,
        "tickers_tracked": len(cached_tickers),
        "tickers_with_history": with_history,
        "total_dividend_rows": total_rows,
        "tickers": dict(sorted(cached_tickers.items())),
    }
    atomic_write_json(store_path, out_doc)
    return out_doc


# --------------------------------------------------------------------------- 5. EODHD Targeted Splits (Quota-Gated)

def collect_eodhd_targeted_splits(
    out_dir: Path,
    recon_summary: dict[str, Any] | None,
    *,
    eodhd_home: Path | None = None,
    max_calls: int = 2,
    min_age_days: int = 30,
    token: str | None = None,
    fetcher: FetcherFn | None = None,
) -> dict[str, Any]:
    """Fetch EODHD ``/api/splits/`` strictly for stocks with ``SPLIT_OR_BASIS_DIFF`` flags."""
    store_path = out_dir / "eodhd_splits.json"
    existing = _load_json_if_valid(store_path) or {}
    cached_tickers: dict[str, Any] = dict(existing.get("tickers") or {}) if isinstance(existing.get("tickers"), dict) else {}

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max(0, min_age_days))

    candidates: list[str] = []
    for row in (recon_summary or {}).get("stocks") or []:
        if not isinstance(row, dict):
            continue
        counts = row.get("counts") if isinstance(row.get("counts"), dict) else {}
        if int(counts.get("SPLIT_OR_BASIS_DIFF") or 0) <= 0:
            continue
        sym = str(row.get("eodhd_symbol") or row.get("symbol") or "").strip().upper()
        base_t = sym.split(".")[0] if sym else ""
        if base_t and _EODHD_SAFE_TICKER_RE.fullmatch(base_t) and base_t not in candidates:
            candidates.append(base_t)

    pending: list[str] = []
    for t in candidates:
        rec = cached_tickers.get(t)
        if isinstance(rec, dict) and isinstance(rec.get("checked_at_utc"), str) and rec.get("status") == "OK":
            try:
                prev_dt = datetime.fromisoformat(rec["checked_at_utc"].replace("Z", "+00:00"))
                if prev_dt.tzinfo is None:
                    prev_dt = prev_dt.replace(tzinfo=timezone.utc)
                if prev_dt >= cutoff:
                    continue
            except ValueError:
                pass
        pending.append(t)

    if not pending:
        out_doc = {
            "source": "EODHD_SPLITS",
            "status": "NO_TARGETS_PENDING" if not cached_tickers else "OK",
            "admission": "RESEARCH_ONLY",
            "production_eligible": False,
            "admits_financial_figures": False,
            "updated_at_utc": existing.get("updated_at_utc") or now.isoformat(),
            "requests": 0,
            "candidate_tickers": candidates,
            "tickers": cached_tickers,
        }
        if not store_path.is_file():
            atomic_write_json(store_path, out_doc)
        return out_doc

    raw_tok = token if token is not None else os.environ.get("EODHD_API_TOKEN")
    if not raw_tok or not _TOKEN_RE.fullmatch(raw_tok):
        return {
            "source": "EODHD_SPLITS",
            "status": "KEY_REQUIRED" if raw_tok is None or not raw_tok else "INVALID_LOCAL_KEY",
            "admission": "RESEARCH_ONLY",
            "production_eligible": False,
            "admits_financial_figures": False,
            "updated_at_utc": existing.get("updated_at_utc") or now.isoformat(),
            "requests": 0,
            "candidate_tickers": candidates,
            "pending_tickers": pending,
            "tickers": cached_tickers,
        }

    lock_conn: sqlite3.Connection | None = None
    if eodhd_home is not None and eodhd_home.is_dir():
        try:
            lock_conn = sqlite3.connect(eodhd_home / "collector-lock.sqlite", timeout=0)
            lock_conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as err:
            if lock_conn is not None:
                lock_conn.close()
            if getattr(err, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY or "locked" in str(err).lower():
                return {
                    "source": "EODHD_SPLITS",
                    "status": "COLLECTOR_BUSY",
                    "admission": "RESEARCH_ONLY",
                    "production_eligible": False,
                    "admits_financial_figures": False,
                    "updated_at_utc": existing.get("updated_at_utc") or now.isoformat(),
                    "requests": 0,
                    "candidate_tickers": candidates,
                    "tickers": cached_tickers,
                }
            raise

    fetch = fetcher or default_fetcher
    requests_made = 0
    quota_exhausted = False
    errors: list[str] = []
    try:
        for t in pending[: max(0, max_calls)]:
            # Never embed token in saved metadata or error messages.
            url = EODHD_SPLITS_URL.format(ticker=t, token=raw_tok)
            try:
                st, body = fetch(url, method="GET", body=None, headers={"Accept": "application/json"})
                requests_made += 1
                if st in (402, 429):
                    quota_exhausted = True
                    errors.append(f"{t}: HTTP {st} quota/rate limited")
                    break
                if st != 200:
                    errors.append(f"{t}: HTTP {st}")
                    continue
                sha = hashlib.sha256(body).hexdigest()
                rows = json.loads(body.decode("utf-8-sig"))
                if not isinstance(rows, list):
                    errors.append(f"{t}: unexpected splits payload type")
                    continue
                cached_tickers[t] = {
                    "ticker": t,
                    "eodhd_symbol": f"{t}.EGX",
                    "status": "OK",
                    "checked_at_utc": now.isoformat(),
                    "raw_sha256": sha,
                    "split_count": len(rows),
                    "splits": rows,
                }
            except Exception as exc:
                errors.append(f"{t}: {type(exc).__name__}")
    finally:
        if lock_conn is not None:
            try:
                lock_conn.rollback()
            except sqlite3.Error:
                pass
            lock_conn.close()

    final_status = "QUOTA_EXHAUSTED" if quota_exhausted else ("ERROR" if errors and not cached_tickers else "OK")
    out_doc = {
        "source": "EODHD_SPLITS",
        "status": final_status,
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "updated_at_utc": now.isoformat(),
        "requests": requests_made,
        "candidate_tickers": candidates,
        "errors": errors,
        "tickers": dict(sorted(cached_tickers.items())),
    }
    atomic_write_json(store_path, out_doc)
    return out_doc


# --------------------------------------------------------------------------- 6. Orchestrator & Snapshot Tickers Helper

def _candidate_tickers_from_snapshot(market_home: Path) -> list[str]:
    snap_path = latest_snapshot(market_home)
    if snap_path is None:
        return []
    snap = _load_json_if_valid(snap_path)
    if not snap:
        return []
    cards = snap.get("securities")
    if not isinstance(cards, list):
        return []
    ranked: list[tuple[float, str]] = []
    for card in cards:
        if not isinstance(card, dict):
            continue
        inst = card.get("instrument_type") or card.get("instrument_kind")
        if isinstance(inst, str) and inst.strip() and inst.strip().upper() != "EQUITY":
            continue
        sym = str((card.get("provider_tickers") or {}).get("egx") or card.get("symbol") or "").strip().upper()
        base_t = sym.split(".")[0]
        if not base_t or not _EODHD_SAFE_TICKER_RE.fullmatch(base_t):
            continue
        tv_val = (card.get("traded_value") or {}).get("amount") if isinstance(card.get("traded_value"), dict) else None
        vol_val = (card.get("volume") or {}).get("value") if isinstance(card.get("volume"), dict) else None
        q = card.get("quote") if isinstance(card.get("quote"), dict) else {}
        liq = _finite_float(tv_val) or _finite_float(vol_val) or _finite_float(q.get("value")) or _finite_float(q.get("volume")) or 0.0
        ranked.append((liq, base_t))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]))
    seen: set[str] = set()
    ordered: list[str] = []
    for _, t in ranked:
        if t not in seen:
            seen.add(t)
            ordered.append(t)
    return ordered


def load_eodhd_split_dates(enrichment_home: Path | None) -> dict[str, set[str]]:
    """Return ``{TICKER: {YYYY-MM-DD, ...}}`` for cached EODHD split events in ``eodhd_splits.json``."""
    dates, _ = load_eodhd_split_evidence(enrichment_home)
    return dates


def load_eodhd_split_evidence(enrichment_home: Path | None) -> tuple[dict[str, set[str]], dict[str, Any] | None]:
    """Return ``(split_dates, evidence_metadata)`` for cached EODHD split events in ``eodhd_splits.json``."""
    if enrichment_home is None:
        return {}, None
    path = Path(enrichment_home) / "eodhd_splits.json"
    doc = _load_json_if_valid(path)
    if not doc or not isinstance(doc.get("tickers"), dict):
        return {}, None
    out: dict[str, set[str]] = {}
    for sym, rec in doc["tickers"].items():
        if not isinstance(rec, dict) or rec.get("status") != "OK":
            continue
        dates: set[str] = set()
        for sp in rec.get("splits") or []:
            if isinstance(sp, dict) and isinstance(sp.get("date"), str):
                ds = sp["date"].strip()
                if len(ds) != 10:
                    continue
                try:
                    if date.fromisoformat(ds).isoformat() == ds:
                        dates.add(ds)
                except ValueError:
                    continue
        if dates:
            key = str(sym).strip().upper().split(".")[0]
            if key:
                out.setdefault(key, set()).update(dates)
    if not out:
        return {}, None
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    raw_ts = doc.get("fetched_at_utc") or doc.get("updated_at_utc")
    fetched_at = raw_ts.strip()[:128] if isinstance(raw_ts, str) and raw_ts.strip() else None
    evidence = {
        "source": "eodhd_splits.json",
        "sha256": sha256,
        "fetched_at_utc": fetched_at,
        "split_dates": {k: sorted(v) for k, v in sorted(out.items())},
    }
    return out, evidence


def build_corporate_actions_summary(
    out_dir: Path,
    *,
    disclosure_home: Path,
    market_home: Path,
    eodhd_home: Path | None = None,
    recon_summary: dict[str, Any] | None = None,
    run_network: bool = True,
    stockanalysis_limit: int = 15,
    run_eodhd_splits: bool = False,
    eodhd_token: str | None = None,
    fetcher: FetcherFn | None = None,
    reference_date: date | None = None,
    delay_seconds: float = 0.25,
) -> dict[str, Any]:
    """Run corporate-actions & fundamentals extractors and write unified ``corporate_actions_summary.json``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    errors: dict[str, str] = {}

    official = extract_official_egx_corporate_actions(disclosure_home / "disclosure_recovery.sqlite")

    foudalens_doc: dict[str, Any] | None = None
    if run_network:
        try:
            foudalens_doc = collect_foudalens_corporate_actions(out_dir, fetcher=fetcher, reference_date=reference_date)
        except Exception as exc:
            errors["foudalens"] = f"{type(exc).__name__}: {exc}"
    if foudalens_doc is None:
        foudalens_doc = _load_json_if_valid(out_dir / "foudalens_corporate_actions.json") or {
            "source": "FOUDALENS",
            "status": "UNAVAILABLE" if not errors.get("foudalens") else "ERROR",
            "event_count": 0,
            "counts_by_section": {},
            "counts_by_type": {},
            "items": [],
        }

    tv_doc: dict[str, Any] | None = None
    if run_network:
        try:
            tv_doc = collect_tradingview_egypt_fundamentals(out_dir, fetcher=fetcher)
        except Exception as exc:
            errors["tradingview"] = f"{type(exc).__name__}: {exc}"
    if tv_doc is None:
        tv_doc = _load_json_if_valid(out_dir / "tradingview_egypt_fundamentals.json") or {
            "source": "TRADINGVIEW_SCANNER",
            "status": "UNAVAILABLE" if not errors.get("tradingview") else "ERROR",
            "row_count": 0,
            "rows": [],
        }

    sa_doc: dict[str, Any] | None = None
    if run_network and stockanalysis_limit > 0:
        tickers = _candidate_tickers_from_snapshot(market_home)
        if not tickers and isinstance(tv_doc.get("rows"), list):
            tickers = [str(r.get("symbol") or "") for r in tv_doc["rows"] if isinstance(r, dict)]
        try:
            sa_doc = collect_stockanalysis_dividends(
                out_dir,
                tickers,
                limit=stockanalysis_limit,
                fetcher=fetcher,
                delay_seconds=delay_seconds,
            )
        except Exception as exc:
            errors["stockanalysis"] = f"{type(exc).__name__}: {exc}"
    if sa_doc is None:
        sa_doc = _load_json_if_valid(out_dir / "stockanalysis_dividends.json") or {
            "source": "STOCKANALYSIS",
            "status": "UNAVAILABLE" if not errors.get("stockanalysis") else "ERROR",
            "tickers_tracked": 0,
            "tickers_with_history": 0,
            "total_dividend_rows": 0,
            "tickers": {},
        }

    splits_doc: dict[str, Any] | None = None
    if run_network and run_eodhd_splits:
        try:
            splits_doc = collect_eodhd_targeted_splits(
                out_dir,
                recon_summary,
                eodhd_home=eodhd_home,
                token=eodhd_token,
                fetcher=fetcher,
            )
        except Exception as exc:
            errors["eodhd_splits"] = f"{type(exc).__name__}: {exc}"
    if splits_doc is None:
        splits_doc = _load_json_if_valid(out_dir / "eodhd_splits.json") or {
            "source": "EODHD_SPLITS",
            "status": "UNAVAILABLE" if not errors.get("eodhd_splits") else "ERROR",
            "requests": 0,
            "candidate_tickers": [],
            "tickers": {},
        }

    upcoming_events = [i for i in (foudalens_doc.get("items") or []) if isinstance(i, dict) and i.get("section") == "UPCOMING"]
    past_events = [i for i in (foudalens_doc.get("items") or []) if isinstance(i, dict) and i.get("section") != "UPCOMING"]

    summary: dict[str, Any] = {
        "status": "OK",
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "admits_financial_figures": False,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "errors": errors,
        "sources": {
            "egx_official_disclosures": {
                "status": official.get("status"),
                "action_count": official.get("action_count", 0),
                "counts_by_action_type": official.get("counts_by_action_type", {}),
            },
            "foudalens": {
                "status": foudalens_doc.get("status"),
                "fetched_at_utc": foudalens_doc.get("fetched_at_utc"),
                "event_count": foudalens_doc.get("event_count", 0),
                "upcoming_count": len(upcoming_events),
                "counts_by_type": foudalens_doc.get("counts_by_type", {}),
            },
            "tradingview_fundamentals": {
                "status": tv_doc.get("status"),
                "fetched_at_utc": tv_doc.get("fetched_at_utc"),
                "row_count": tv_doc.get("row_count", 0),
            },
            "stockanalysis_dividends": {
                "status": sa_doc.get("status"),
                "updated_at_utc": sa_doc.get("updated_at_utc"),
                "tickers_tracked": sa_doc.get("tickers_tracked", 0),
                "tickers_with_history": sa_doc.get("tickers_with_history", 0),
                "total_dividend_rows": sa_doc.get("total_dividend_rows", 0),
            },
            "eodhd_splits": {
                "status": splits_doc.get("status"),
                "updated_at_utc": splits_doc.get("updated_at_utc"),
                "requests": splits_doc.get("requests", 0),
                "tickers_cached": len(splits_doc.get("tickers") or {}),
            },
        },
        "upcoming_events": upcoming_events,
        "past_events": past_events[:250],
        "official_actions": (official.get("items") or [])[:250],
    }
    atomic_write_json(out_dir / "corporate_actions_summary.json", summary)
    return summary


__all__ = [
    "build_corporate_actions_summary",
    "collect_eodhd_targeted_splits",
    "collect_foudalens_corporate_actions",
    "collect_stockanalysis_dividends",
    "collect_tradingview_egypt_fundamentals",
    "extract_official_egx_corporate_actions",
    "load_eodhd_split_dates",
    "parse_foudalens_corporate_actions_html",
    "parse_stockanalysis_dividend_json",
]
