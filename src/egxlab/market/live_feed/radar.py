"""Radar acquisition layer: quotes, news headlines, and EGX official disclosures.

Unifies external acquisition under ``egxlab.market.live_feed.radar`` with:
- Cairo timezone session dates (never naive host ``date.today()``)
- Shared F5 WAF ``Request Rejected`` detection across all scrapers
- Optional ``beautifulsoup4`` with stdlib ``html.parser`` fallback
- Host-allowlisted EGX PDF downloads with magic-header and content-type validation
- Single canonical TradingView screener transport via ``tv_scanner``
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from html.parser import HTMLParser
import logging
import re
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

try:
    from bs4 import BeautifulSoup  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    BeautifulSoup = None  # type: ignore[assignment]

from egxlab.market.live_feed.tv_scanner import CANONICAL_TV_COLUMNS, fetch_tv_scanner

log = logging.getLogger(__name__)
CAIRO_TZ = ZoneInfo("Africa/Cairo")

TV_QUOTE_COLUMNS: tuple[str, ...] = (
    "name",
    "description",
    "sector",
    "close",
    "change",
    "volume",
    "market_cap_basic",
    "price_earnings_ttm",
    "dividends_yield_current",
    "exchange",
    "dividend_ex_date_upcoming",
    "dividend_payment_date_upcoming",
    "dividend_amount_upcoming",
    "dividend_ex_date_recent",
    "dividend_payment_date_recent",
    "dividend_amount_recent",
)

MUBASHER_EGX_URL = "https://english.mubasher.info/markets/EGX"
EGX_BFF_NEWS_URL = "https://beta.egx.com.eg/api/bff/egx/news-search"
EGX_DOC_BASE_URL = "https://www.egx.com.eg/"
EGX_BULLETINS_URL = "https://www.egx.com.eg/en/Bulletins.aspx"

_PDF_HREF_RE = re.compile(r'href=\\?"([^"\\?]+\.pdf(?:\\?[^"\\]*)?)\\?"', re.I)
_REUTERS_RE = re.compile(r"(?:Reuters(?:\s*Code)?|كود رويترز)\s*:\s*([A-Z0-9.\-=]+)", re.I)
_ALLOWED_PDF_HOSTS = ("egx.com.eg",)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,ar;q=0.8",
}

EGX_BFF_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "x-egx-bff-request": "1",
    "User-Agent": "AER-Research/1.0",
}


class _HtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self.text_parts: list[str] = []
        self.paragraphs: list[str] = []
        self._in_p = False
        self._p_buf: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._cur_href: str | None = None
        self._a_buf: list[str] = []
        self.pub_datetime: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        amap = dict(attrs)
        if t in ("script", "style", "nav", "header", "footer", "noscript", "svg"):
            self._skip += 1
            return
        if t == "meta" and not self.pub_datetime:
            prop = (amap.get("property") or amap.get("name") or "").lower()
            if prop in ("article:published_time", "og:updated_time", "pubdate", "date"):
                content = (amap.get("content") or "").strip()
                if content:
                    self.pub_datetime = content
        elif t == "time" and not self.pub_datetime:
            dt = (amap.get("datetime") or "").strip()
            if dt:
                self.pub_datetime = dt
        elif t in ("p", "article"):
            self._in_p = True
            self._p_buf = []
        elif t == "a" and amap.get("href"):
            self._cur_href = str(amap.get("href") or "")
            self._a_buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "nav", "header", "footer", "noscript", "svg") and self._skip > 0:
            self._skip -= 1
            return
        if t in ("p", "article") and self._in_p:
            p = " ".join(self._p_buf).strip()
            if len(p) > 25:
                self.paragraphs.append(p)
            self._in_p = False
            self._p_buf = []
        elif t == "a" and self._cur_href is not None:
            self.links.append((self._cur_href, " ".join(self._a_buf).strip()))
            self._cur_href = None
            self._a_buf = []

    def handle_data(self, data: str) -> None:
        if self._skip > 0:
            return
        s = data.strip()
        if not s:
            return
        self.text_parts.append(s)
        if self._in_p:
            self._p_buf.append(s)
        if self._cur_href is not None:
            self._a_buf.append(s)


def _is_f5_blocked(text: str) -> bool:
    low = (text or "")[:1200].lower()
    return (
        "request rejected" in low
        or "the requested url was rejected" in low
        or "please consult with your administrator" in low
    )


def _extract_links_and_text(raw_html: str) -> tuple[list[tuple[str, str]], list[str], str, str | None]:
    if BeautifulSoup is not None:
        soup = BeautifulSoup(raw_html, "html.parser")
        pub: str | None = None
        for attr_key in ("property", "name"):
            for attr_val in ("article:published_time", "og:updated_time", "pubdate", "date"):
                meta = soup.find("meta", attrs={attr_key: attr_val})
                if meta and meta.get("content"):
                    pub = str(meta["content"]).strip()
                    break
            if pub:
                break
        if not pub:
            time_el = soup.find("time", attrs={"datetime": True})
            if time_el and time_el.get("datetime"):
                pub = str(time_el["datetime"]).strip()
        links = [(str(a["href"]), a.get_text(" ", strip=True)) for a in soup.find_all("a", href=True)]
        for tag in soup(["script", "style", "nav", "header", "footer"]):
            tag.decompose()
        paras = [p.get_text(" ", strip=True) for p in soup.find_all(["p", "article"])]
        paras = [p for p in paras if len(p) > 25]
        return links, paras, soup.get_text(" ", strip=True), pub

    parser = _HtmlParser()
    parser.feed(raw_html)
    parser.close()
    return parser.links, parser.paragraphs, " ".join(parser.text_parts), parser.pub_datetime


def _is_allowed_pdf_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    return any(host == base or host.endswith("." + base) for base in _ALLOWED_PDF_HOSTS)


@dataclass(frozen=True)
class RawNewsItem:
    source: str
    headline: str
    url: str
    published_at_raw: str | None = None
    body_text: str = ""
    ticker_hint: str | None = None


@dataclass(frozen=True)
class RawDisclosureLink:
    source: str
    title: str
    url: str
    ticker_hint: str | None = None
    published_at_raw: str | None = None


@dataclass(frozen=True)
class RawEgxDisclosure:
    code: int
    published_at_raw: str
    heading: str
    content_html: str
    ticker_hint: str | None
    url: str
    pdf_urls: tuple[str, ...] = ()


_UNREACHABLE: set[str] = set()


def unreachable_sources() -> list[str]:
    """Feeds whose latest request failed. An empty list from a feed that answered is not a failure."""
    return sorted(_UNREACHABLE)


def fetch_egx_quotes(limit: int = 350) -> pd.DataFrame:
    """Fetch bulk EGX equities snapshot + TradingView dividend calendar columns."""
    status, rows = fetch_tv_scanner(limit=limit, columns=CANONICAL_TV_COLUMNS)
    if status != "OK" or not rows:
        log.warning("TradingView scanner returned status=%s rows=%d", status, len(rows))
        return pd.DataFrame(columns=["ticker", *TV_QUOTE_COLUMNS])

    df = pd.DataFrame(rows)
    for col in ("ticker", *TV_QUOTE_COLUMNS):
        if col not in df.columns:
            df[col] = None
    return df[["ticker", *TV_QUOTE_COLUMNS]].copy()


def _fetch_article_details(
    client: httpx.Client,
    url: str,
    max_chars: int = 2000,
) -> tuple[str, str | None]:
    """Fetch best-effort article body text and source timestamp without raising."""
    try:
        r = client.get(url)
        if r.status_code >= 400 or _is_f5_blocked(r.text):
            return "", None
        _, paras, full_txt, pub = _extract_links_and_text(r.text)
        text = " ".join(paras) if paras else full_txt
        return text[:max_chars], pub
    except Exception as exc:  # noqa: BLE001
        log.debug("Article fetch skipped for %s: %s", url, exc)
        return "", None


def _clean_html_text(raw_html: str, max_chars: int = 2500) -> str:
    if not raw_html:
        return ""
    prepped = raw_html.replace("<br />", "\n").replace("<br/>", "\n").replace("<br>", "\n")
    _, _, txt, _ = _extract_links_and_text(prepped)
    return re.sub(r"\s+", " ", txt).strip()[:max_chars]


def _extract_equity_reuters(text: str) -> str | None:
    m = _REUTERS_RE.search(text or "")
    if not m:
        return None
    sym = m.group(1).strip().upper()
    if "=" in sym or sym.startswith("EGB"):
        return None
    return sym


def discover_egx_disclosures(
    limit: int = 40,
    *,
    days: int = 14,
    timeout: float = 15.0,
) -> list[RawEgxDisclosure]:
    """Discover official EGX disclosures via EGX's public unauthenticated BFF feed."""
    today = datetime.now(CAIRO_TZ).date()
    payload = {
        "marketSessionNews": False,
        "secIds": [3, 4, 5, 6, 7, 8, 16],
        "interval": 50,
        "pageNumber": 1,
        "pageSize": min(max(1, limit), 100),
        "dateFrom": (today - timedelta(days=max(1, days))).isoformat(),
        "dateTo": today.isoformat(),
        "count": 50,
    }
    disclosures: list[RawEgxDisclosure] = []
    _UNREACHABLE.discard("EGX disclosures")
    try:
        with httpx.Client(headers=EGX_BFF_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.post(EGX_BFF_NEWS_URL, json=payload)
            if resp.status_code >= 400 or _is_f5_blocked(resp.text):
                log.warning("EGX BFF disclosure feed unavailable (HTTP %s)", resp.status_code)
                _UNREACHABLE.add("EGX disclosures")
                return []
            body = resp.json()
            rows = body.get("data") if isinstance(body, dict) else None
            if not isinstance(rows, list):
                _UNREACHABLE.add("EGX disclosures")
                return []
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("code"), int):
                    continue
                code = row["code"]
                heading = str(row.get("heading") or "").strip()
                content_html = str(row.get("content") or "")
                content_ar = str(row.get("contentArabic") or "")
                combined = f"{content_html}\n{content_ar}"
                ticker_hint = _extract_equity_reuters(combined)
                pdf_urls = tuple(
                    u for u in (
                        urljoin(EGX_DOC_BASE_URL, match.group(1).replace('\\"', '"'))
                        for match in _PDF_HREF_RE.finditer(combined)
                    )
                    if _is_allowed_pdf_url(u)
                )
                disclosures.append(
                    RawEgxDisclosure(
                        code=code,
                        published_at_raw=str(row.get("dateStamp") or "").strip(),
                        heading=heading,
                        content_html=content_html,
                        ticker_hint=ticker_hint,
                        url=f"https://beta.egx.com.eg/en/news/{code}",
                        pdf_urls=pdf_urls,
                    )
                )
    except Exception as exc:  # noqa: BLE001
        log.warning("EGX BFF disclosure discovery unavailable: %s", exc)
        _UNREACHABLE.add("EGX disclosures")
    return disclosures


def discover_news(
    limit: int = 25,
    *,
    timeout: float = 15.0,
    fetch_bodies: bool = True,
    include_egx_disclosures: bool = True,
) -> list[RawNewsItem]:
    """Discover latest EGX financial news (Mubasher EGX + official EGX equity releases)."""
    items: list[RawNewsItem] = []
    seen_urls: set[str] = set()
    mubasher_cap = min(limit, 18) if include_egx_disclosures else limit
    _UNREACHABLE.discard("Mubasher news")

    try:
        with httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(MUBASHER_EGX_URL)
            if resp.status_code >= 400 or _is_f5_blocked(resp.text):
                log.warning("Mubasher EGX page unavailable (HTTP %s)", resp.status_code)
                _UNREACHABLE.add("Mubasher news")
            else:
                links, _, _, _ = _extract_links_and_text(resp.text)
                for raw_href, headline in links:
                    href = urljoin(MUBASHER_EGX_URL, raw_href.strip())
                    if "/news/" not in href or "/news/eg/" in href or href in seen_urls:
                        continue
                    if len(headline) < 15:
                        continue
                    seen_urls.add(href)
                    body = ""
                    pub_raw: str | None = None
                    if fetch_bodies:
                        body, pub_raw = _fetch_article_details(client, href)
                    items.append(
                        RawNewsItem(
                            source="Mubasher EGX",
                            headline=headline,
                            url=href,
                            published_at_raw=pub_raw,
                            body_text=body or headline,
                        )
                    )
                    if len(items) >= mubasher_cap:
                        break
    except Exception as exc:  # noqa: BLE001
        log.warning("Mubasher news discovery unavailable: %s", exc)
        _UNREACHABLE.add("Mubasher news")

    if include_egx_disclosures and len(items) < limit:
        remaining = limit - len(items)
        added_egx = 0
        for disc in discover_egx_disclosures(limit=40, days=14, timeout=timeout):
            head_low = disc.heading.lower()
            if disc.ticker_hint is None or "bond dividend" in head_low or "securitization" in head_low:
                continue
            if not disc.heading or disc.url in seen_urls:
                continue
            seen_urls.add(disc.url)
            items.append(
                RawNewsItem(
                    source="EGX Disclosure",
                    headline=disc.heading,
                    url=disc.url,
                    published_at_raw=disc.published_at_raw or None,
                    body_text=_clean_html_text(disc.content_html) or disc.heading,
                    ticker_hint=disc.ticker_hint,
                )
            )
            added_egx += 1
            if added_egx >= min(remaining, 10):
                break

    return items[:limit]


def discover_disclosure_pdfs(limit: int = 20, *, timeout: float = 20.0) -> list[RawDisclosureLink]:
    """Discover EGX corporate disclosure PDF links via official EGX BFF + fallback HTML scan."""
    links: list[RawDisclosureLink] = []
    seen_urls: set[str] = set()

    for disc in discover_egx_disclosures(limit=max(limit, 30), days=14, timeout=timeout):
        if disc.ticker_hint is None or "securitization" in disc.heading.lower():
            continue
        for pdf_url in disc.pdf_urls:
            if pdf_url in seen_urls or not _is_allowed_pdf_url(pdf_url):
                continue
            seen_urls.add(pdf_url)
            links.append(
                RawDisclosureLink(
                    source="EGX Disclosure",
                    title=disc.heading or pdf_url.rsplit("/", 1)[-1],
                    url=pdf_url,
                    ticker_hint=disc.ticker_hint,
                    published_at_raw=disc.published_at_raw,
                )
            )
            if len(links) >= limit:
                return links

    try:
        with httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(EGX_BULLETINS_URL)
            if resp.status_code < 400 and not _is_f5_blocked(resp.text):
                raw_links, _, _, _ = _extract_links_and_text(resp.text)
                for raw_href, anchor_title in raw_links:
                    href = urljoin(EGX_BULLETINS_URL, raw_href.strip())
                    if not href.lower().split("?")[0].endswith(".pdf") or href in seen_urls:
                        continue
                    if not _is_allowed_pdf_url(href):
                        continue
                    seen_urls.add(href)
                    title = anchor_title or href.rsplit("/", 1)[-1]
                    links.append(RawDisclosureLink(source="EGX Bulletins", title=title, url=href))
                    if len(links) >= limit:
                        break
    except Exception as exc:  # noqa: BLE001
        log.warning("EGX PDF discovery unavailable: %s", exc)
    return links


def discover_local_pdfs(pdf_dir: Path) -> list[tuple[RawDisclosureLink, bytes]]:
    """Load valid archived/local PDF files from pdf_dir for deterministic inspection."""
    if not pdf_dir.is_dir():
        return []
    out: list[tuple[RawDisclosureLink, bytes]] = []
    for path in sorted(pdf_dir.glob("*.pdf")):
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if raw and raw.lstrip()[:5].startswith(b"%PDF-"):
            out.append(
                (
                    RawDisclosureLink(
                        source="Local PDF Archive",
                        title=path.stem,
                        url=path.as_uri(),
                    ),
                    raw,
                )
            )
    return out


def download_pdf_bytes(url: str, *, max_bytes: int = 20_000_000, timeout: float = 20.0) -> bytes | None:
    """Download a disclosure PDF from allowed EGX hosts and verify magic header and size cap."""
    if not _is_allowed_pdf_url(url):
        log.warning("Blocked non-EGX PDF URL: %s", url)
        return None
    try:
        with httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url)
            if resp.status_code >= 400:
                return None
            raw = resp.content
            if not raw or len(raw) > max_bytes:
                return None
            ctype = (resp.headers.get("content-type") or "").lower()
            head = raw.lstrip()[:5]
            if not head.startswith(b"%PDF-"):
                if _is_f5_blocked(resp.text):
                    log.warning("PDF download rejected by WAF: %s", url)
                return None
            if ctype and "html" in ctype:
                return None
            return raw
    except Exception as exc:  # noqa: BLE001
        log.warning("PDF download failed for %s: %s", url, exc)
        return None


__all__ = [
    "TV_QUOTE_COLUMNS",
    "MUBASHER_EGX_URL",
    "EGX_BFF_NEWS_URL",
    "EGX_DOC_BASE_URL",
    "EGX_BULLETINS_URL",
    "DEFAULT_HEADERS",
    "EGX_BFF_HEADERS",
    "RawNewsItem",
    "RawDisclosureLink",
    "RawEgxDisclosure",
    "fetch_egx_quotes",
    "_fetch_article_details",
    "_clean_html_text",
    "_extract_equity_reuters",
    "discover_egx_disclosures",
    "discover_news",
    "discover_disclosure_pdfs",
    "discover_local_pdfs",
    "download_pdf_bytes",
]
