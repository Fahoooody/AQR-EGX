"""Bounded adapter for EGX's public disclosure news feed.

The endpoint was discovered during T-095 from a fresh-profile browser HAR and
replayed without cookies, tokens or browser state. This module keeps the exact
source strings and capture provenance. It is deliberately deterministic: no
model, no retry, no browser, no credential handling and no canonical write.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.client import HTTPException
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

FEED_URL = "https://beta.egx.com.eg/api/bff/egx/news-search"
FINANCIAL_STATEMENTS_URL = "https://beta.egx.com.eg/api/bff/egx/financial-statements-filter"
FINANCIAL_STATEMENTS_PAGED_URL = "https://beta.egx.com.eg/api/bff/egx/financial-statements-paged"
ALLOWED_BFF_URLS = frozenset({FEED_URL, FINANCIAL_STATEMENTS_URL, FINANCIAL_STATEMENTS_PAGED_URL})
ISSUER_DISCLOSURE_SEC_IDS: tuple[int, ...] = (3, 4, 5, 6, 7, 8, 16)
LISTING_MEMBER_SEC_IDS: tuple[int, ...] = (10, 11, 12, 13)
ALL_NEWS_SEC_IDS: tuple[int, ...] = (*ISSUER_DISCLOSURE_SEC_IDS, *LISTING_MEMBER_SEC_IDS)
ALLOWED_HOST = "beta.egx.com.eg"
DOCUMENT_BASE_URL = "https://www.egx.com.eg"
ALLOWED_DOCUMENT_HOSTS = frozenset({"www.egx.com.eg", "beta.egx.com.eg"})
PUBLIC_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "x-egx-bff-request": "1",
    "User-Agent": "AQR-T095-Research/1.0",
}
DOCUMENT_HEADERS = {
    "Accept": "application/pdf,*/*",
    "User-Agent": "AQR-T096-Research/1.0",
}
CHALLENGE_MARKERS = (
    b"request rejected",
    b"access denied",
    b"verify you are human",
    b"cf-chl-",
    b"captcha",
    b"just a moment",
)
PDF_RE = re.compile(r'href=\\?"([^"\\?]+\.pdf(?:\\?[^"\\]*)?)\\?"', re.I)
REUTERS_RE = re.compile(r"(?:Reuters Code|كود رويترز)\s*:\s*([A-Z0-9.\-=]+)", re.I)
MAX_RESPONSE_BYTES = 5_000_000
MAX_DOCUMENT_BYTES = 25_000_000
CORRECTION_RE = re.compile(r"correct|amend|تعد|تصحيح|إلغاء", re.I)


class DisclosureFetchError(RuntimeError):
    """Explicit failure with the request evidence attached when available."""

    def __init__(self, message: str, *, request: "RequestEvidence | None" = None, status: int | None = None):
        super().__init__(message)
        self.request = request
        self.status = status


class SourceRefused(DisclosureFetchError):
    """Authentication, CAPTCHA, access refusal or an explicit HTTP refusal."""


@dataclass(frozen=True)
class RequestEvidence:
    url: str
    method: str
    parameters: dict[str, Any]
    headers: dict[str, str]
    started_at_utc: str
    finished_at_utc: str
    elapsed_ms: float
    status: int | None
    content_type: str | None
    http_date: str | None
    raw_sha256: str | None
    response_bytes: int | None
    response_headers: dict[str, str] = field(default_factory=dict)
    refusal_body_sha256: str | None = None
    refusal_body_bytes: int | None = None
    truncated: bool = False
    cookies_sent: bool = False
    authorization_sent: bool = False

    def shareable(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "method": self.method,
            "parameters": dict(self.parameters),
            "headers": dict(self.headers),
            "started_at_utc": self.started_at_utc,
            "finished_at_utc": self.finished_at_utc,
            "elapsed_ms": self.elapsed_ms,
            "status": self.status,
            "content_type": self.content_type,
            "http_date": self.http_date,
            "raw_sha256": self.raw_sha256,
            "response_bytes": self.response_bytes,
            "response_headers": dict(self.response_headers),
            "refusal_body_sha256": self.refusal_body_sha256,
            "refusal_body_bytes": self.refusal_body_bytes,
            "truncated": self.truncated,
            "cookies_sent": self.cookies_sent,
            "authorization_sent": self.authorization_sent,
        }


@dataclass(frozen=True)
class DisclosureRecord:
    code: int
    published_at_raw: str
    heading_en: str
    heading_ar: str
    content_en: str
    content_ar: str
    isin: str | None
    reuters_code: str | None
    sec_id: int | None
    section: str | None
    pdf_urls: tuple[str, ...]
    pdf_urls_raw: tuple[str, ...]
    publication_time_status: str
    resolved_pdf_urls: tuple[str, ...] = field(default_factory=tuple)
    flags: tuple[str, ...] = field(default_factory=tuple)
    source: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DocumentCapture:
    url: str
    final_url: str
    request: RequestEvidence
    raw_sha256: str
    byte_length: int
    content_type: str | None
    is_pdf_magic: bool
    payload: bytes


@dataclass(frozen=True)
class FeedCapture:
    request: RequestEvidence
    records: tuple[DisclosureRecord, ...]
    duplicate_codes: tuple[int, ...]
    total_count: int | None
    page_number: int | None
    page_size: int | None
    total_pages: int | None
    raw_sha256: str
    invalid_rows: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    def records_by_code(self) -> dict[int, DisclosureRecord]:
        return {record.code: record for record in self.records}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_payload(
    *,
    page: int = 1,
    page_size: int = 20,
    date_from: str = "2026-10-19",
    date_to: str = "2026-11-19",
    interval: int = 50,
    sec_ids: tuple[int, ...] = ISSUER_DISCLOSURE_SEC_IDS,
) -> dict[str, Any]:
    if type(page) is not int or type(page_size) is not int or page < 1 or page_size < 1 or page_size > 100:
        raise ValueError("page must be >= 1 and page_size must be 1..100")
    return {
        "marketSessionNews": False,
        "secIds": list(sec_ids),
        "interval": interval,
        "pageNumber": page,
        "pageSize": page_size,
        "dateFrom": date_from,
        "dateTo": date_to,
        "count": interval,
    }


def build_financial_statements_payload(
    *,
    page: int = 1,
    page_size: int = 50,
    date_from: str | None = None,
    date_to: str | None = None,
    interval: int = 50,
) -> dict[str, Any]:
    """Build payload for EGX's public financial-statements-filter / -paged BFF routes."""
    if type(page) is not int or type(page_size) is not int or page < 1 or page_size < 1 or page_size > 100:
        raise ValueError("page must be >= 1 and page_size must be 1..100")
    payload: dict[str, Any] = {
        "interval": interval,
        "pageNumber": page,
        "pageSize": page_size,
    }
    if date_from:
        payload["dateFrom"] = date_from
    if date_to:
        payload["dateTo"] = date_to
    return payload


def build_route_request(url: str, payload: dict[str, Any]) -> Request:
    """Build a POST request restricted to the reviewed EGX public BFF allowlist."""
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or parsed.hostname != ALLOWED_HOST or url not in ALLOWED_BFF_URLS:
        raise DisclosureFetchError("route URL is outside the reviewed EGX BFF allowlist")
    return Request(
        url,
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        method="POST",
        headers=dict(PUBLIC_HEADERS),
    )


def build_request(payload: dict[str, Any]) -> Request:
    return build_route_request(FEED_URL, payload)


def extract_pdf_links(*values: str | None) -> tuple[str, ...]:
    found: list[str] = []
    for value in values:
        for match in PDF_RE.finditer(value or ""):
            raw = match.group(1).replace('\\"', '"')
            if raw not in found:
                found.append(raw)
    return tuple(found)


def _normalise_pdf(url: str) -> str:
    base, _, query = url.partition("?")
    if base.lower().endswith(".pdf") and not base.endswith(".pdf"):
        base = base[:-4] + ".pdf"
    return base + ("?" + query if query else "")


def resolve_document_url(raw_url: str) -> str:
    """Resolve an EGX disclosure attachment URL against ``DOCUMENT_BASE_URL`` (``https://www.egx.com.eg``).

    Preserves exact original filename case (e.g. ``.PDF``) so case-sensitive origins do not return spurious 404s.
    Refuses non-HTTPS, credentialed, or off-allowlist hosts.
    """
    cleaned = html.unescape(raw_url or "").strip()
    if not cleaned or cleaned.startswith("#") or cleaned.lower().startswith(("javascript:", "data:", "vbscript:")):
        raise DisclosureFetchError("empty or non-navigable document URL")
    try:
        candidate = urljoin(DOCUMENT_BASE_URL + "/", cleaned)
        parsed = urlsplit(candidate)
        port = parsed.port
    except ValueError as exc:
        raise SourceRefused(f"refused malformed document URL: {cleaned}") from exc
    if (
        parsed.scheme.lower() != "https"
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or "\\" in parsed.path
    ):
        raise SourceRefused(f"refused non-HTTPS, credentialed, or malformed document URL: {candidate}")
    if parsed.hostname not in ALLOWED_DOCUMENT_HOSTS:
        raise SourceRefused(f"document host is outside the reviewed EGX allowlist: {parsed.hostname}")
    return candidate


def _content_text(item: dict[str, Any], key: str) -> str:
    value = item.get(key)
    return value if isinstance(value, str) else ""


def parse_feed(payload: bytes, *, request: RequestEvidence) -> FeedCapture:
    """Parse a captured or replayed response without making a request."""
    lowered = payload[:20000].lower()
    if any(marker in lowered for marker in CHALLENGE_MARKERS):
        raise SourceRefused("response contains an access-refusal or bot-check marker", request=request)
    try:
        body = json.loads(payload.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise DisclosureFetchError(f"invalid disclosure JSON: {exc}", request=request) from exc
    rows = body.get("data")
    if not isinstance(rows, list):
        raise DisclosureFetchError("disclosure response has no data array", request=request)

    records: list[DisclosureRecord] = []
    seen: set[int] = set()
    duplicates: list[int] = []
    invalid_rows: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("code"), int):
            invalid_rows.append(dict(row) if isinstance(row, dict) else {"invalid_row": row})
            continue
        code = row["code"]
        if code in seen:
            duplicates.append(code)
            continue
        seen.add(code)
        content_en = _content_text(row, "content")
        content_ar = _content_text(row, "contentArabic")
        raw_pdfs = extract_pdf_links(content_en, content_ar)
        pdfs = tuple(_normalise_pdf(url) for url in raw_pdfs)
        resolved_pdfs: list[str] = []
        off_allowlist_pdf = False
        for raw_pdf in raw_pdfs:
            try:
                resolved_url = resolve_document_url(raw_pdf)
            except DisclosureFetchError:
                off_allowlist_pdf = True
            else:
                if resolved_url not in resolved_pdfs:
                    resolved_pdfs.append(resolved_url)
        reuters = REUTERS_RE.search(content_en) or REUTERS_RE.search(content_ar)
        flags: list[str] = []
        if raw_pdfs != pdfs:
            flags.append("pdf_extension_case_normalised")
        if off_allowlist_pdf:
            flags.append("off_allowlist_pdf_link_excluded")
        if CORRECTION_RE.search(content_en) or CORRECTION_RE.search(content_ar):
            flags.append("possible_correction_unresolved")
        if not row.get("isin"):
            flags.append("missing_issuer_isin")
        if not pdfs:
            flags.append("missing_pdf_link")
        records.append(
            DisclosureRecord(
                code=code,
                published_at_raw=str(row.get("dateStamp") or ""),
                heading_en=_content_text(row, "heading"),
                heading_ar=_content_text(row, "headingArabic"),
                content_en=content_en,
                content_ar=content_ar,
                isin=row.get("isin") if isinstance(row.get("isin"), str) else None,
                reuters_code=reuters.group(1) if reuters else None,
                sec_id=row.get("secId") if isinstance(row.get("secId"), int) else None,
                section=row.get("section") if isinstance(row.get("section"), str) else None,
                pdf_urls=pdfs,
                pdf_urls_raw=raw_pdfs,
                resolved_pdf_urls=tuple(resolved_pdfs),
                publication_time_status=(
                    "NAIVE_SOURCE_TIME_LOCATION_NOT_PROVEN" if row.get("dateStamp") else "MISSING_SOURCE_TIME"
                ),
                flags=tuple(flags),
                source=dict(row),
            )
        )
    return FeedCapture(
        request=request,
        records=tuple(records),
        duplicate_codes=tuple(duplicates),
        total_count=body.get("totalCount") if isinstance(body.get("totalCount"), int) else None,
        page_number=body.get("pageNumber") if isinstance(body.get("pageNumber"), int) else None,
        page_size=body.get("pageSize") if isinstance(body.get("pageSize"), int) else None,
        total_pages=body.get("totalPages") if isinstance(body.get("totalPages"), int) else None,
        raw_sha256=hashlib.sha256(payload).hexdigest(),
        invalid_rows=tuple(invalid_rows),
    )


def _redirect_evidence(req: Request, newurl: str, *, hostname: str | None = None) -> RequestEvidence:
    now = _now()
    if hostname is None:
        try:
            hostname = urlsplit(newurl).hostname
        except ValueError:
            hostname = None
    return RequestEvidence(
        url=newurl,
        method=req.get_method() or "GET",
        parameters={"redirect_target_host": hostname},
        headers={},
        started_at_utc=now,
        finished_at_utc=now,
        elapsed_ms=0.0,
        status=None,
        content_type=None,
        http_date=None,
        raw_sha256=None,
        response_bytes=None,
    )


class _AllowedRedirect(HTTPRedirectHandler):
    def __init__(self, allowed_hosts: frozenset[str] = frozenset({ALLOWED_HOST})) -> None:
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            parsed = urlsplit(newurl)
        except ValueError as exc:
            raise SourceRefused(
                "redirect URL is malformed",
                request=_redirect_evidence(req, newurl, hostname=None),
            ) from exc
        if parsed.scheme.lower() != "https" or parsed.hostname not in self.allowed_hosts:
            raise SourceRefused(
                f"redirect outside the reviewed EGX host allowlist: {parsed.hostname}",
                request=_redirect_evidence(req, newurl, hostname=parsed.hostname),
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class EgxDisclosureClient:
    """One request per call; no retry and no browser state."""

    def __init__(
        self,
        *,
        min_interval_seconds: float = 2.0,
        timeout: float = 25.0,
        opener: Any | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], str] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self.min_interval_seconds = max(2.0, min_interval_seconds)
        self.timeout = timeout
        self.opener = opener or build_opener(_AllowedRedirect(frozenset({ALLOWED_HOST})))
        self.document_opener = opener or build_opener(_AllowedRedirect(ALLOWED_DOCUMENT_HOSTS))
        self.sleep = sleep or time.sleep
        self.clock = clock or _now
        self.monotonic = monotonic or time.monotonic
        self._last_call: float | None = None

    def fetch(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        date_from: str,
        date_to: str,
        sec_ids: tuple[int, ...] = ISSUER_DISCLOSURE_SEC_IDS,
    ) -> FeedCapture:
        payload = build_payload(
            page=page,
            page_size=page_size,
            date_from=date_from,
            date_to=date_to,
            sec_ids=sec_ids,
        )
        request = build_request(payload)
        evidence, payload_bytes, _ = self._send(
            self.opener,
            request,
            payload,
            max_bytes=MAX_RESPONSE_BYTES,
            allowed_hosts=frozenset({ALLOWED_HOST}),
        )
        return parse_feed(payload_bytes, request=evidence)

    def fetch_listing_and_members(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        date_from: str,
        date_to: str,
    ) -> FeedCapture:
        """Fetch EGX listing and member-firm notices (secIds 10, 11, 12, 13)."""
        return self.fetch(
            page=page,
            page_size=page_size,
            date_from=date_from,
            date_to=date_to,
            sec_ids=LISTING_MEMBER_SEC_IDS,
        )

    def fetch_financial_statements(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        date_from: str | None = None,
        date_to: str | None = None,
        interval: int = 50,
        url: str = FINANCIAL_STATEMENTS_URL,
    ) -> FeedCapture:
        """Fetch EGX financial-statements announcement metadata (secId 15)."""
        if url not in {FINANCIAL_STATEMENTS_URL, FINANCIAL_STATEMENTS_PAGED_URL}:
            raise DisclosureFetchError("financial statements URL is outside the reviewed allowlist")
        payload = build_financial_statements_payload(
            page=page,
            page_size=page_size,
            date_from=date_from,
            date_to=date_to,
            interval=interval,
        )
        request = build_route_request(url, payload)
        evidence, payload_bytes, _ = self._send(
            self.opener,
            request,
            payload,
            max_bytes=MAX_RESPONSE_BYTES,
            allowed_hosts=frozenset({ALLOWED_HOST}),
        )
        return parse_feed(payload_bytes, request=evidence)

    def fetch_document(self, url: str) -> DocumentCapture:
        """Fetch one public EGX disclosure attachment without cookies, credentials, or retries."""
        resolved_url = resolve_document_url(url)
        request = Request(resolved_url, method="GET", headers=dict(DOCUMENT_HEADERS))
        evidence, payload_bytes, final_url = self._send(
            self.document_opener,
            request,
            {"raw_url": url, "resolved_url": resolved_url},
            max_bytes=MAX_DOCUMENT_BYTES,
            allowed_hosts=ALLOWED_DOCUMENT_HOSTS,
        )
        prefix = payload_bytes[:20000].lower()
        media_type = (evidence.content_type or "").partition(";")[0].strip().lower()
        f5_challenge = media_type == "text/html" and (b"/tspd/" in prefix or b'window["bobcmn"]' in prefix)
        if f5_challenge or any(marker in prefix for marker in CHALLENGE_MARKERS):
            raise SourceRefused(
                "document response contains an access-refusal or bot-check marker",
                request=evidence,
                status=evidence.status,
            )
        is_pdf_magic = payload_bytes.startswith(b"%PDF-")
        if not is_pdf_magic:
            raise DisclosureFetchError(
                "expected a PDF document (%PDF-), received non-PDF response",
                request=evidence,
                status=evidence.status,
            )
        return DocumentCapture(
            url=resolved_url,
            final_url=final_url,
            request=evidence,
            raw_sha256=evidence.raw_sha256 or hashlib.sha256(payload_bytes).hexdigest(),
            byte_length=len(payload_bytes),
            content_type=evidence.content_type,
            is_pdf_magic=True,
            payload=payload_bytes,
        )

    def _send(
        self,
        opener: Any,
        request: Request,
        params: dict[str, Any],
        *,
        max_bytes: int,
        allowed_hosts: frozenset[str],
    ) -> tuple[RequestEvidence, bytes, str]:
        if self._last_call is not None:
            wait = self.min_interval_seconds - (self.monotonic() - self._last_call)
            if wait > 0:
                self.sleep(wait)
        started = self.clock()
        monotonic = self.monotonic()
        status: int | None = None
        content_type: str | None = None
        http_date: str | None = None
        response_headers: dict[str, str] = {}
        final_url = request.full_url
        try:
            with opener.open(request, timeout=self.timeout) as response:
                status = getattr(response, "status", None)
                if hasattr(response, "geturl"):
                    final_url = str(response.geturl() or request.full_url)
                response_headers = {
                    str(k).lower(): str(v)
                    for k, v in response.headers.items()
                    if str(k).lower() != "set-cookie"
                }
                content_type = response_headers.get("content-type")
                http_date = response_headers.get("date")
                payload_bytes = response.read(max_bytes + 1)
        except HTTPError as exc:
            refusal_headers = {
                str(k).lower(): str(v)
                for k, v in (exc.headers or {}).items()
                if str(k).lower() != "set-cookie"
            }
            refusal_body = b""
            if exc.fp is not None:
                try:
                    refusal_body = exc.fp.read(max_bytes + 1)
                except (HTTPException, OSError):
                    refusal_body = b""
            status = exc.code
            evidence = self._evidence(
                request,
                params,
                started,
                monotonic,
                status,
                refusal_headers.get("content-type"),
                refusal_headers.get("date"),
                None,
                None,
                response_headers=refusal_headers,
                refusal_body=refusal_body,
            )
            if any(marker in refusal_body[:20000].lower() for marker in CHALLENGE_MARKERS):
                raise SourceRefused(
                    f"EGX returned an access challenge with HTTP {exc.code}",
                    request=evidence,
                    status=exc.code,
                ) from exc
            if exc.code in {401, 403, 429}:
                raise SourceRefused(f"EGX refused access with HTTP {exc.code}", request=evidence, status=exc.code) from exc
            raise DisclosureFetchError(f"EGX returned HTTP {exc.code}", request=evidence, status=exc.code) from exc
        except (URLError, HTTPException, OSError) as exc:
            evidence = self._evidence(request, params, started, monotonic, status, content_type, http_date, None, None)
            raise DisclosureFetchError(
                f"EGX request failed ({type(exc).__name__}): {exc}",
                request=evidence,
            ) from exc
        finally:
            self._last_call = self.monotonic()

        truncated = len(payload_bytes) > max_bytes
        if truncated:
            payload_bytes = payload_bytes[:max_bytes]
        evidence = self._evidence(
            request,
            params,
            started,
            monotonic,
            status,
            content_type,
            http_date,
            payload_bytes,
            len(payload_bytes),
            response_headers=response_headers,
            truncated=truncated,
        )
        final_parsed = urlsplit(final_url)
        if final_parsed.scheme.lower() != "https" or final_parsed.hostname not in allowed_hosts:
            raise SourceRefused(
                f"response final URL is outside the reviewed EGX host allowlist: {final_parsed.hostname}",
                request=evidence,
                status=status,
            )
        if status in {401, 403, 429}:
            raise SourceRefused(f"EGX refused access with HTTP {status}", request=evidence, status=status)
        if truncated:
            raise DisclosureFetchError(
                f"EGX response exceeded maximum byte limit ({max_bytes})",
                request=evidence,
                status=status,
            )
        return evidence, payload_bytes, final_url

    def _evidence(
        self,
        request: Request,
        params: dict[str, Any],
        started: str,
        monotonic: float,
        status: int | None,
        content_type: str | None,
        http_date: str | None,
        payload: bytes | None,
        size: int | None,
        *,
        response_headers: dict[str, str] | None = None,
        refusal_body: bytes | None = None,
        truncated: bool = False,
    ) -> RequestEvidence:
        header_map = {str(key).lower(): str(value) for key, value in request.header_items()}
        return RequestEvidence(
            url=request.full_url,
            method=request.get_method() or "POST",
            parameters=dict(params),
            headers=header_map,
            started_at_utc=started,
            finished_at_utc=self.clock(),
            elapsed_ms=round((self.monotonic() - monotonic) * 1000, 1),
            status=status,
            content_type=content_type,
            http_date=http_date,
            raw_sha256=hashlib.sha256(payload).hexdigest() if payload is not None else None,
            response_bytes=size,
            response_headers=response_headers or {},
            refusal_body_sha256=hashlib.sha256(refusal_body).hexdigest() if refusal_body is not None else None,
            refusal_body_bytes=len(refusal_body) if refusal_body is not None else None,
            truncated=truncated,
            cookies_sent=any("cookie" in name for name in header_map),
            authorization_sent=any(
                name in {"authorization", "proxy-authorization"} or "token" in name for name in header_map
            ),
        )
