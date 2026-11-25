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


def test_resolve_document_url_targets_www_egx_and_preserves_case():
    assert ed.resolve_document_url("/downloads/Bulletins/347732_1.pdf") == (
        "https://www.egx.com.eg/downloads/Bulletins/347732_1.pdf"
    )
    assert ed.resolve_document_url("/downloads/Bulletins/347569_1.PDF") == (
        "https://www.egx.com.eg/downloads/Bulletins/347569_1.PDF"
    )
    assert ed.resolve_document_url("downloads/News/123.pdf&amp;v=1") == (
        "https://www.egx.com.eg/downloads/News/123.pdf&v=1"
    )
    assert ed.resolve_document_url("//www.egx.com.eg/downloads/Bulletins/1_1.pdf") == (
        "https://www.egx.com.eg/downloads/Bulletins/1_1.pdf"
    )
    with pytest.raises(ed.SourceRefused):
        ed.resolve_document_url("https://evil.example/downloads/Bulletins/1.pdf")
    with pytest.raises(ed.SourceRefused):
        ed.resolve_document_url("http://www.egx.com.eg/downloads/Bulletins/1.pdf")
    with pytest.raises(ed.DisclosureFetchError):
        ed.resolve_document_url("javascript:alert(1)")


def test_parse_feed_populates_resolved_pdf_urls_on_www_egx():
    row = {
        "code": 298258,
        "dateStamp": "2026-11-19T10:24:16",
        "heading": "Release from Contact Financial Holding (CNFN.CA)",
        "headingArabic": "بيان من كونتكت المالية القابضة (CNFN.CA)",
        "content": (
            '<a href="/downloads/Bulletins/347706_1.pdf">EN</a>'
            '<a href="/downloads/Bulletins/347706_2.PDF">AR</a>'
        ),
        "contentArabic": "",
        "isin": "EGS738I1C018",
    }
    capture = ed.parse_feed(_payload([row]), request=_request())
    rec = capture.records[0]
    assert rec.resolved_pdf_urls == (
        "https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf",
        "https://www.egx.com.eg/downloads/Bulletins/347706_2.PDF",
    )

    offhost_row = {
        "code": 298299,
        "dateStamp": "2026-11-19T10:25:00",
        "heading": "Offhost link",
        "headingArabic": "رابط خارجي",
        "content": '<a href="https://evil.example/x.pdf">bad</a><a href="/downloads/Bulletins/1_1.pdf">ok</a>',
        "contentArabic": "",
        "isin": "EGS738I1C018",
    }
    cap2 = ed.parse_feed(_payload([offhost_row]), request=_request())
    assert cap2.records[0].resolved_pdf_urls == ("https://www.egx.com.eg/downloads/Bulletins/1_1.pdf",)
    assert "off_allowlist_pdf_link_excluded" in cap2.records[0].flags


def test_fetch_document_verifies_pdf_magic_sha256_and_shares_rate_floor():
    from http.client import RemoteDisconnected

    pdf_bytes = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"

    class _PdfResponse(_Response):
        def __init__(self, payload: bytes, url: str = "https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf"):
            super().__init__(payload, {"Content-Type": "application/pdf", "Date": "Thu, 19 Nov 2026 17:00:00 GMT"})
            self._url = url

        def geturl(self):
            return self._url

    class _RecordingOpener:
        def __init__(self, responses):
            self.responses = list(responses)
            self.urls = []

        def open(self, request, timeout):
            self.urls.append(request.full_url)
            item = self.responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

    moments = iter([0.0, 0.1, 0.1, 1.0, 3.0, 3.1, 3.1])
    slept: list[float] = []
    opener = _RecordingOpener([_PdfResponse(pdf_bytes), RemoteDisconnected("Remote end closed connection")])
    client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=opener,
        sleep=slept.append,
        clock=lambda: "2026-11-19T17:00:00+00:00",
        monotonic=lambda: next(moments),
    )
    doc = client.fetch_document("/downloads/Bulletins/347706_1.pdf")
    assert opener.urls[0] == "https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf"
    assert doc.is_pdf_magic is True
    assert doc.byte_length == len(pdf_bytes)
    assert doc.raw_sha256 == doc.request.raw_sha256
    assert doc.request.cookies_sent is False
    assert doc.request.authorization_sent is False

    # Second call triggers both the 2s floor and wraps RemoteDisconnected with RequestEvidence
    with pytest.raises(ed.DisclosureFetchError) as raised:
        client.fetch_document("/downloads/Bulletins/347706_2.pdf")
    assert len(slept) == 1 and slept[0] == pytest.approx(1.1)
    assert raised.value.request is not None
    assert raised.value.request.status is None
    assert "RemoteDisconnected" in str(raised.value)


def test_fetch_document_classifies_http_200_f5_access_challenge():
    class F5Response(_Response):
        def geturl(self):
            return "https://www.egx.com.eg/downloads/Bulletins/338177_3.pdf"

    body = b'<!doctype html><script>window["bobcmn"] = {};</script><script src="/TSPD/challenge.js"></script>'
    opener = _Opener(response=F5Response(body, {"Content-Type": "text/html; charset=UTF-8"}))
    client = ed.EgxDisclosureClient(min_interval_seconds=0, opener=opener)
    with pytest.raises(ed.SourceRefused) as stopped:
        client.fetch_document("/downloads/Bulletins/338177_3.pdf")
    assert opener.calls == 1
    assert stopped.value.status == 200
    assert stopped.value.request.content_type == "text/html; charset=UTF-8"
    assert stopped.value.request.raw_sha256 is not None


def test_fetch_document_rejects_html_200_challenge_and_404():
    class _HtmlResponse(_Response):
        def geturl(self):
            return "https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf"

    html_client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(response=_HtmlResponse(b"<html><body>Not a PDF</body></html>", {"Content-Type": "text/html"})),
    )
    with pytest.raises(ed.DisclosureFetchError) as non_pdf:
        html_client.fetch_document("/downloads/Bulletins/347706_1.pdf")
    assert type(non_pdf.value) is ed.DisclosureFetchError

    challenge_client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(response=_HtmlResponse(b"<html>Verify you are human</html>", {"Content-Type": "text/html"})),
    )
    with pytest.raises(ed.SourceRefused):
        challenge_client.fetch_document("/downloads/Bulletins/347706_1.pdf")

    not_found_client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(error=HTTPError("https://beta.egx.com.eg/downloads/Bulletins/1.pdf", 404, "Not Found", {}, None)),
    )
    with pytest.raises(ed.DisclosureFetchError) as err_404:
        not_found_client.fetch_document("https://beta.egx.com.eg/downloads/Bulletins/1.pdf")
    assert err_404.value.status == 404


def test_redirect_allowlist_for_feed_vs_documents():
    feed_redir = ed._AllowedRedirect(frozenset({ed.ALLOWED_HOST}))
    req = ed.build_request(ed.build_payload())
    with pytest.raises(ed.SourceRefused):
        feed_redir.redirect_request(req, None, 302, "Found", {}, "https://www.egx.com.eg/other")

    doc_redir = ed._AllowedRedirect(ed.ALLOWED_DOCUMENT_HOSTS)
    with pytest.raises(ed.SourceRefused):
        doc_redir.redirect_request(req, None, 302, "Found", {}, "https://evil.example/x.pdf")


def test_fetch_feed_wraps_remote_disconnected_and_document_checks_limits():
    from http.client import RemoteDisconnected

    feed_client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(error=RemoteDisconnected("Remote end closed connection")),
    )
    with pytest.raises(ed.DisclosureFetchError) as raised:
        feed_client.fetch(date_from="2026-11-01", date_to="2026-11-19")
    assert raised.value.request is not None
    assert raised.value.request.status is None

    class _OffHostResponse(_Response):
        def geturl(self):
            return "https://evil.example/payload.pdf"

    offhost_client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(response=_OffHostResponse(b"%PDF-1.7\n%%EOF")),
    )
    with pytest.raises(ed.SourceRefused):
        offhost_client.fetch_document("/downloads/Bulletins/347706_1.pdf")

    class _LargePdfResponse(_Response):
        def geturl(self):
            return "https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf"

    oversized_doc = b"%PDF-1.7\n" + (b"0" * ed.MAX_DOCUMENT_BYTES)
    trunc_client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(response=_LargePdfResponse(oversized_doc, {"Content-Type": "application/pdf"})),
    )
    with pytest.raises(ed.DisclosureFetchError) as doc_err:
        trunc_client.fetch_document("/downloads/Bulletins/347706_1.pdf")
    assert doc_err.value.request is not None
    assert doc_err.value.request.truncated is True

    forbidden_client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(error=HTTPError("https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf", 403, "Forbidden", {}, None)),
    )
    with pytest.raises(ed.SourceRefused):
        forbidden_client.fetch_document("/downloads/Bulletins/347706_1.pdf")


def test_cnfn_offline_fixture_preserves_scope_period_and_resolved_pdfs():
    cnfn_rows = [
        {
            "code": 298258,
            "dateStamp": "2026-11-19T10:24:16",
            "heading": "Release from Contact Financial Holding (CNFN.CA) Concerning the Financial Results Report ",
            "headingArabic": "بيان من كونتكت المالية القابضة (CNFN.CA) بخصوص تقرير نتائج الأعمال",
            "content": (
                '<a href="/downloads/Bulletins/347706_1.pdf">EN</a>'
                '<a href="/downloads/Bulletins/347706_2.pdf">AR</a>'
            ),
            "contentArabic": "",
            "isin": "EGS738I1C018",
            "secId": 3,
        },
        {
            "code": 298256,
            "dateStamp": "2026-11-19T10:21:06",
            "heading": "Contact Financial Holding (CNFN.CA) Reports its Financial Results (Consolidated) for the Period from 01/01/2026 to 30/09/2026 ",
            "headingArabic": "كونتكت المالية القابضة (CNFN.CA) تعلن نتائج أعمالها المجمعة عن الفترة: من 01/01/2026 إلى 30/09/2026 ",
            "content": "Currency: Egyptian Pound<br />F/S (Consolidated) Period: From 01/01/2026 to 30/09/2026<br />Net profit: 178,025,753 <br />Taking minority rights into consideration",
            "contentArabic": "العملة: جنيه مصرى<br />صافي الربح: 178,025,753 <br />مع الأخذ في الإعتبار حقوق الأقلية",
            "isin": "EGS738I1C018",
            "secId": 6,
        },
        {
            "code": 298253,
            "dateStamp": "2026-11-19T10:19:00",
            "heading": "Contact Financial Holding (CNFN.CA) Reports its Financial Results (Standalone) for the Period from 01/01/2026 to 30/09/2026 ",
            "headingArabic": "كونتكت المالية القابضة (CNFN.CA) تعلن نتائج أعمالها المستقلة عن الفترة: من 01/01/2026 إلى 30/09/2026 ",
            "content": "Currency: Egyptian Pound<br />F/S (Standalone) Period: From 01/01/2026 to 30/09/2026<br />Net profit: 42,351,244 ",
            "contentArabic": "العملة: جنيه مصرى<br />صافي الربح: 42,351,244 ",
            "isin": "EGS738I1C018",
            "secId": 6,
        },
    ]
    capture = ed.parse_feed(_payload(cnfn_rows), request=_request())
    by_code = capture.records_by_code()
    assert by_code[298258].resolved_pdf_urls == (
        "https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf",
        "https://www.egx.com.eg/downloads/Bulletins/347706_2.pdf",
    )
    assert by_code[298256].publication_time_status == "NAIVE_SOURCE_TIME_LOCATION_NOT_PROVEN"
    assert "Consolidated" in by_code[298256].heading_en
    assert "Standalone" in by_code[298253].heading_en
    assert "missing_pdf_link" in by_code[298256].flags
    assert "missing_pdf_link" in by_code[298253].flags


def test_malformed_document_urls_do_not_crash_resolve_or_parse_feed():
    for bad_href in ("https://www.egx.com.eg:abc/a.pdf", "//[bad/a.pdf"):
        with pytest.raises(ed.SourceRefused):
            ed.resolve_document_url(bad_href)

    rows = [
        {
            "code": 9001,
            "dateStamp": "2026-11-19T11:00:00",
            "heading": "Malformed href test",
            "headingArabic": "",
            "content": (
                '<a href="https://www.egx.com.eg:abc/a.pdf">BadPort</a>'
                '<a href="//[bad/a.pdf">BadIPv6</a>'
                '<a href="/downloads/Bulletins/347706_1.pdf">Valid</a>'
            ),
            "contentArabic": "",
            "isin": "EGS738I1C018",
            "secId": 3,
        }
    ]
    capture = ed.parse_feed(_payload(rows), request=_request())
    record = capture.records_by_code()[9001]
    assert record.resolved_pdf_urls == ("https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf",)
    assert "off_allowlist_pdf_link_excluded" in record.flags


def test_http_error_body_read_failure_still_returns_wrapped_evidence():
    from http.client import IncompleteRead

    class _BrokenBodyFp:
        def read(self, _limit: int = -1) -> bytes:
            raise IncompleteRead(b"partial")

        def close(self) -> None:
            return None

    client = ed.EgxDisclosureClient(
        min_interval_seconds=0,
        opener=_Opener(
            error=HTTPError(
                "https://www.egx.com.eg/downloads/Bulletins/347706_1.pdf",
                502,
                "Bad Gateway",
                {},
                _BrokenBodyFp(),
            )
        ),
    )
    with pytest.raises(ed.DisclosureFetchError) as raised:
        client.fetch_document("/downloads/Bulletins/347706_1.pdf")
    assert raised.value.status == 502
    assert raised.value.request is not None
    assert raised.value.request.status == 502

