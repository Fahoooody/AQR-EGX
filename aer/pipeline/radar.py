"""Lightweight discovery layer for EGX quotes, news, and corporate disclosure PDFs."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import logging
from pathlib import Path
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import httpx
import pandas as pd
from tradingview_screener import Column, Query

log = logging.getLogger(__name__)

TV_QUOTE_COLUMNS = (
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


def fetch_egx_quotes(limit: int = 350) -> pd.DataFrame:
    """Fetch bulk EGX equities snapshot + TradingView dividend calendar columns."""
    query = (
        Query()
        .set_markets("egypt")
        .select(*TV_QUOTE_COLUMNS)
        .where(Column("exchange") == "EGX")
        .limit(limit)
    )
    _total_count, df = query.get_scanner_data()
    return df


def _fetch_article_details(client: httpx.Client, url: str, max_chars: int = 2500) -> tuple[str, str | None]:
    """Fetch clean article body text and ISO published timestamp from a news page."""
    try:
        resp = client.get(url)
        if resp.status_code >= 400 or "html" not in (resp.headers.get("content-type") or "").lower():
            return "", None
        soup = BeautifulSoup(resp.text, "html.parser")
        published_at_raw: str | None = None
        meta_pub = soup.find("meta", attrs={"property": "article:published_time"})
        if meta_pub and meta_pub.get("content"):
            published_at_raw = str(meta_pub["content"]).strip()
        if not published_at_raw:
            time_el = soup.find("time", attrs={"datetime": True})
            if time_el and time_el.get("datetime"):
                published_at_raw = str(time_el["datetime"]).strip()

        for tag in soup(["script", "style", "nav", "header", "footer"]):
            tag.decompose()
        paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all(["p", "article"])]
        text = " ".join(p for p in paragraphs if len(p) > 25)
        return text[:max_chars], published_at_raw
    except Exception as exc:  # noqa: BLE001 - network discovery must degrade gracefully
        log.debug("Article fetch skipped for %s: %s", url, exc)
        return "", None


def _clean_html_text(raw_html: str, max_chars: int = 2500) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html.replace("<br />", "\n").replace("<br/>", "\n").replace("<br>", "\n"), "html.parser")
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()[:max_chars]


def _extract_equity_reuters(text: str) -> str | None:
    m = _REUTERS_RE.search(text or "")
    if not m:
        return None
    sym = m.group(1).strip().upper()
    # Skip fixed-income / securitization bond identifiers such as AURS01C=CA or EGB...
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
    today = date.today()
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
    try:
        with httpx.Client(headers=EGX_BFF_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.post(EGX_BFF_NEWS_URL, json=payload)
            if resp.status_code >= 400:
                log.warning("EGX BFF disclosure feed returned HTTP %s", resp.status_code)
                return []
            body = resp.json()
            rows = body.get("data") if isinstance(body, dict) else None
            if not isinstance(rows, list):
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
                    urljoin(EGX_DOC_BASE_URL, match.group(1).replace('\\"', '"'))
                    for match in _PDF_HREF_RE.finditer(combined)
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
    except Exception as exc:  # noqa: BLE001 - network outages must not abort sync
        log.warning("EGX BFF disclosure discovery unavailable: %s", exc)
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

    try:
        with httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(MUBASHER_EGX_URL)
            if resp.status_code >= 400:
                log.warning("Mubasher EGX page returned HTTP %s", resp.status_code)
            else:
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.find_all("a", href=True):
                    href = urljoin(MUBASHER_EGX_URL, a["href"].strip())
                    if "/news/" not in href or "/news/eg/" in href or href in seen_urls:
                        continue
                    headline = a.get_text(" ", strip=True)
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
    except Exception as exc:  # noqa: BLE001 - network outages must not abort quote sync
        log.warning("Mubasher news discovery unavailable: %s", exc)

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
            if pdf_url in seen_urls:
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
            if resp.status_code < 400 and "Request Rejected" not in resp.text:
                soup = BeautifulSoup(resp.text, "html.parser")
                for a in soup.find_all("a", href=True):
                    href = urljoin(EGX_BULLETINS_URL, a["href"].strip())
                    if not href.lower().split("?")[0].endswith(".pdf") or href in seen_urls:
                        continue
                    seen_urls.add(href)
                    title = a.get_text(" ", strip=True) or href.rsplit("/", 1)[-1]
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
    """Download a disclosure PDF and verify magic header and size cap."""
    try:
        with httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url)
            if resp.status_code >= 400:
                return None
            raw = resp.content
            if not raw or len(raw) > max_bytes or not raw.lstrip()[:5].startswith(b"%PDF-"):
                return None
            return raw
    except Exception as exc:  # noqa: BLE001
        log.warning("PDF download failed for %s: %s", url, exc)
        return None
