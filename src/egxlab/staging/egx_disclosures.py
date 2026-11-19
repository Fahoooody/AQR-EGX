"""Bounded adapter for EGX's public disclosure news feed.

The endpoint was discovered during T-095 from a fresh-profile browser HAR and
replayed without cookies, tokens or browser state. This module keeps the exact
source strings and capture provenance. It is deliberately deterministic: no
model, no retry, no browser, no credential handling and no canonical write.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

FEED_URL = "https://beta.egx.com.eg/api/bff/egx/news-search"
ALLOWED_HOST = "beta.egx.com.eg"
PUBLIC_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "x-egx-bff-request": "1",
    "User-Agent": "AQR-T095-Research/1.0",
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
    flags: tuple[str, ...] = field(default_factory=tuple)
    source: dict[str, Any] = field(default_factory=dict)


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
    sec_ids: tuple[int, ...] = (3, 4, 5, 6, 7, 8, 16),
) -> dict[str, Any]:
    if page < 1 or page_size < 1 or page_size > 100:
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


def build_request(payload: dict[str, Any]) -> Request:
    if urlsplit(FEED_URL).hostname != ALLOWED_HOST:
        raise DisclosureFetchError("feed host is outside the reviewed allowlist")
    return Request(
        FEED_URL,
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        method="POST",
        headers=dict(PUBLIC_HEADERS),
    )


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
        reuters = REUTERS_RE.search(content_en) or REUTERS_RE.search(content_ar)
        flags: list[str] = []
        if raw_pdfs != pdfs:
            flags.append("pdf_extension_case_normalised")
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


def _redirect_evidence(req: Request, newurl: str) -> RequestEvidence:
    now = _now()
    return RequestEvidence(
        url=newurl,
        method=req.get_method() or "GET",
        parameters={"redirect_target_host": urlsplit(newurl).hostname},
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
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).hostname != ALLOWED_HOST:
            raise SourceRefused(
                f"redirect outside the reviewed EGX host: {urlsplit(newurl).hostname}",
                request=_redirect_evidence(req, newurl),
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
        self.opener = opener or build_opener(_AllowedRedirect())
        self.sleep = sleep or time.sleep
        self.clock = clock or _now
        self.monotonic = monotonic or time.monotonic
        self._last_call: float | None = None

    def fetch(self, *, page: int = 1, page_size: int = 20, date_from: str, date_to: str) -> FeedCapture:
        payload = build_payload(page=page, page_size=page_size, date_from=date_from, date_to=date_to)
        request = build_request(payload)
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
        evidence: RequestEvidence | None = None
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                status = getattr(response, "status", None)
                response_headers = {str(k).lower(): str(v) for k, v in response.headers.items()}
                content_type = response_headers.get("content-type")
                http_date = response_headers.get("date")
                payload_bytes = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            refusal_headers = {str(k).lower(): str(v) for k, v in (exc.headers or {}).items()}
            refusal_body = exc.fp.read(MAX_RESPONSE_BYTES + 1) if exc.fp is not None else b""
            status = exc.code
            evidence = self._evidence(
                request,
                payload,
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
        except URLError as exc:
            evidence = self._evidence(request, payload, started, monotonic, status, content_type, http_date, None, None)
            raise DisclosureFetchError(f"EGX request failed: {exc}", request=evidence) from exc
        finally:
            self._last_call = self.monotonic()

        truncated = len(payload_bytes) > MAX_RESPONSE_BYTES
        if truncated:
            payload_bytes = payload_bytes[:MAX_RESPONSE_BYTES]
        evidence = self._evidence(
            request,
            payload,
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
        if status in {401, 403, 429}:
            raise SourceRefused(f"EGX refused access with HTTP {status}", request=evidence, status=status)
        return parse_feed(payload_bytes, request=evidence)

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
