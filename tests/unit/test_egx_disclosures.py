from __future__ import annotations

import io
import json
from urllib.error import HTTPError

import pytest

from egxlab.staging import egx_disclosures as ed


class _Response(io.BytesIO):
    status = 200

    def __init__(self, payload: bytes, headers: dict[str, str] | None = None):
        super().__init__(payload)
        self.headers = headers or {
            "Content-Type": "application/json",
            "Date": "Thu, 19 Nov 2026 13:00:00 GMT",
        }


class _Opener:
    def __init__(self, payload: bytes | None = None, error: Exception | None = None, response: _Response | None = None):
        self.payload = payload or b"{}"
        self.error = error
        self.response = response
        self.calls = 0

    def open(self, request, timeout):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.response or _Response(self.payload)


def _request(status: int = 200) -> ed.RequestEvidence:
    return ed.RequestEvidence(
        url=ed.FEED_URL,
        method="POST",
        parameters=ed.build_payload(),
        headers=dict(ed.PUBLIC_HEADERS),
        started_at_utc="2026-11-19T13:00:00+00:00",
        finished_at_utc="2026-11-19T13:00:01+00:00",
        elapsed_ms=1000.0,
        status=status,
        content_type="application/json",
        http_date="Thu, 19 Nov 2026 13:00:00 GMT",
        raw_sha256="0" * 64,
        response_bytes=1,
    )


def _payload(rows: list[dict], **top: object) -> bytes:
    body = {
        "data": rows,
        "success": True,
        "message": "News retrieved successfully",
        "totalCount": len(rows),
        "pageNumber": 1,
        "pageSize": 20,
        "totalPages": 1,
    }
    body.update(top)
    return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def test_build_request_uses_captured_public_parameters_without_credentials():
    payload = ed.build_payload(page=2, date_from="2026-01-01", date_to="2026-01-31")
    request = ed.build_request(payload)
    body = json.loads(request.data)
    assert body["pageNumber"] == 2
    assert body["secIds"] == [3, 4, 5, 6, 7, 8, 16]
    assert body["dateFrom"] == "2026-01-01"
    assert body["dateTo"] == "2026-01-31"
    assert request.get_header("Cookie") is None
    assert request.get_header("Authorization") is None
    assert request.get_header("X-egx-bff-request") == "1"


def test_parse_preserves_exact_bilingual_source_text_and_flags_missing_isin():
    row = {
        "code": 298294,
        "dateStamp": "2026-11-19T14:58:37",
        "heading": "FIRE.CA - Release ",
        "headingArabic": "الاولى للاستثمار والتنمية العقارية (FIRE.CA) - بيان",
        "content": 'Company Name : FIRE<br />Reuters Code : FIRE.CA<br /><a href="/downloads/Bulletins/347732_1.pdf">The Release</a>',
        "contentArabic": "كود رويترز : FIRE.CA",
        "isin": None,
        "secId": 3,
        "section": "General   ",
    }
    capture = ed.parse_feed(_payload([row]), request=_request())
    assert capture.total_pages == 1
    assert len(capture.records) == 1
    record = capture.records[0]
    assert record.heading_en == "FIRE.CA - Release "
    assert record.heading_ar.startswith("الاولى")
    assert record.published_at_raw == "2026-11-19T14:58:37"
    assert record.publication_time_status == "NAIVE_SOURCE_TIME_LOCATION_NOT_PROVEN"
    assert record.reuters_code == "FIRE.CA"
    assert record.pdf_urls == ("/downloads/Bulletins/347732_1.pdf",)
    assert "missing_issuer_isin" in record.flags


def test_duplicate_code_is_dropped_and_uppercase_pdf_extension_is_normalised():
    common = {
        "dateStamp": "2026-11-19T10:00:00",
        "heading": "WCDF release",
        "headingArabic": "بيان",
        "content": '<a href="/downloads/Bulletins/347569_1.PDF">Release</a>',
        "contentArabic": "",
        "isin": "EGS01071C017",
    }
    capture = ed.parse_feed(_payload([{**common, "code": 7}, {**common, "code": 7}]), request=_request())
    assert capture.duplicate_codes == (7,)
    assert len(capture.records) == 1
    assert capture.records[0].pdf_urls_raw == ("/downloads/Bulletins/347569_1.PDF",)
    assert capture.records[0].pdf_urls == ("/downloads/Bulletins/347569_1.pdf",)
    assert "pdf_extension_case_normalised" in capture.records[0].flags


def test_challenge_response_is_refused_before_json_parse():
    with pytest.raises(ed.SourceRefused):
        ed.parse_feed(b"<html>Just a moment...</html>", request=_request())


def test_429_is_reported_explicitly_without_retry():
    opener = _Opener(error=HTTPError(ed.FEED_URL, 429, "Too Many Requests", {}, None))
    client = ed.EgxDisclosureClient(min_interval_seconds=0, opener=opener)
    with pytest.raises(ed.SourceRefused) as raised:
        client.fetch(date_from="2026-11-01", date_to="2026-11-19")
    assert raised.value.status == 429
    assert raised.value.request is not None
    assert opener.calls == 1


def test_successful_fetch_returns_sha256_and_shareable_request_evidence():
    payload = _payload([])
    client = ed.EgxDisclosureClient(min_interval_seconds=0, opener=_Opener(payload))
    capture = client.fetch(date_from="2026-11-01", date_to="2026-11-19")
    evidence = capture.request.shareable()
    assert capture.raw_sha256 == evidence["raw_sha256"]
    assert evidence["cookies_sent"] is False
    assert evidence["authorization_sent"] is False
    assert evidence["headers"]["x-egx-bff-request"] == "1"


def test_invalid_rows_are_retained_as_explicit_evidence():
    valid = {
        "code": 1,
        "dateStamp": "2026-11-19T10:00:00",
        "heading": "Valid",
        "headingArabic": "صحيح",
        "content": "",
        "contentArabic": "كود رويترز : TEST.CA",
        "isin": "EGS00001C001",
    }
    capture = ed.parse_feed(_payload([valid, {"code": "2", "heading": "Drifted"}]), request=_request())
    assert len(capture.records) == 1
    assert capture.records[0].reuters_code == "TEST.CA"
    assert capture.invalid_rows == ({"code": "2", "heading": "Drifted"},)
    assert capture.total_count == 2


def test_refusal_evidence_keeps_status_headers_and_body_hash():
    error = HTTPError(
        ed.FEED_URL,
        403,
        "Forbidden",
        {"Content-Type": "text/html", "Date": "Thu, 19 Nov 2026 13:00:00 GMT"},
        io.BytesIO(b"Access Denied"),
    )
    client = ed.EgxDisclosureClient(min_interval_seconds=0, opener=_Opener(error=error))
    with pytest.raises(ed.SourceRefused) as raised:
        client.fetch(date_from="2026-11-01", date_to="2026-11-19")
    evidence = raised.value.request.shareable()
    assert raised.value.status == 403
    assert evidence["response_headers"]["content-type"] == "text/html"
    assert evidence["refusal_body_bytes"] == len(b"Access Denied")
    assert evidence["refusal_body_sha256"] is not None


def test_two_second_provider_floor_is_enforced():
    moments = iter([0.0, 0.1, 0.1, 1.0, 3.0, 3.1, 3.1])
    slept: list[float] = []
    client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(_payload([])),
        sleep=slept.append,
        clock=lambda: "2026-11-19T13:00:00+00:00",
        monotonic=lambda: next(moments),
    )
    client.fetch(date_from="2026-11-01", date_to="2026-11-19")
    client.fetch(date_from="2026-11-01", date_to="2026-11-19")
    assert client.min_interval_seconds == 2.0
    assert len(slept) == 1
    assert slept[0] == pytest.approx(1.1)


def test_truncation_is_flagged_in_failure_evidence():
    oversized = b"x" * (ed.MAX_RESPONSE_BYTES + 1)
    client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(response=_Response(oversized)),
    )
    with pytest.raises(ed.DisclosureFetchError) as raised:
        client.fetch(date_from="2026-11-01", date_to="2026-11-19")
    assert raised.value.request is not None
    assert raised.value.request.truncated is True
    assert raised.value.request.response_bytes == ed.MAX_RESPONSE_BYTES
