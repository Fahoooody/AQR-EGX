from __future__ import annotations

import io
import json
from urllib.error import HTTPError

import pytest

from egxlab.staging import egx_disclosures as ed
from egxlab.staging import scheduled_disclosures as scheduled


class _Response(io.BytesIO):
    status = 200

    def __init__(self, payload: bytes):
        super().__init__(payload)
        self.headers = {
            "Content-Type": "application/json",
            "Date": "Sat, 28 Nov 2026 12:40:00 GMT",
        }


class _CapturingOpener:
    def __init__(self, payload: bytes | None = None, error: Exception | None = None):
        self.payload = payload or b"{}"
        self.error = error
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return _Response(self.payload)


def _feed_bytes(rows: list[dict], *, page_size: int = 50) -> bytes:
    return json.dumps(
        {
            "data": rows,
            "success": True,
            "totalCount": len(rows),
            "pageNumber": 1,
            "pageSize": page_size,
            "totalPages": 1,
        },
        ensure_ascii=False,
    ).encode("utf-8")


def test_fetch_listing_and_members_uses_sec_ids_10_to_13():
    payload = _feed_bytes(
        [
            {
                "code": 298678,
                "dateStamp": "2026-11-26T15:23:45",
                "heading": "Coupon price no. (7)",
                "headingArabic": "سعر الكوبون رقم (7)",
                "secId": 11,
                "section": "Listing Announcements",
                "isin": "EGBGR06291V8",
            }
        ]
    )
    opener = _CapturingOpener(payload)
    client = ed.EgxDisclosureClient(min_interval_seconds=0, opener=opener)
    cap = client.fetch_listing_and_members(page=1, page_size=100, date_from="2026-11-26", date_to="2026-11-26")
    sent = json.loads(opener.requests[0].data)
    assert sent["secIds"] == [10, 11, 12, 13]
    assert sent["pageSize"] == 100
    assert opener.requests[0].full_url == ed.FEED_URL
    assert cap.records[0].sec_id == 11


def test_fetch_financial_statements_hits_allowlisted_route_and_parses_secid_15():
    payload = _feed_bytes(
        [
            {
                "code": 298645,
                "dateStamp": "2026-11-26T11:52:19",
                "heading": "Faisal Islamic Bank (FAIT.CA) Reports its Financial Results",
                "headingArabic": "بنك فيصل الاسلامي المصري (FAIT.CA) تعلن نتائج أعمالها",
                "secId": 15,
                "section": "Finanical Statements",
                "isin": None,
            }
        ]
    )
    opener = _CapturingOpener(payload)
    client = ed.EgxDisclosureClient(min_interval_seconds=0, opener=opener)
    cap = client.fetch_financial_statements(page=1, page_size=100, date_from="2026-11-22", date_to="2026-11-26")
    assert opener.requests[0].full_url == ed.FINANCIAL_STATEMENTS_URL
    sent = json.loads(opener.requests[0].data)
    assert sent == {"interval": 50, "pageNumber": 1, "pageSize": 100, "dateFrom": "2026-11-22", "dateTo": "2026-11-26"}
    assert cap.records[0].sec_id == 15


def test_route_allowlist_and_refusal_are_enforced():
    with pytest.raises(ed.DisclosureFetchError):
        ed.build_route_request("https://evil.example/api/bff/egx/news-search", {})
    with pytest.raises(ed.DisclosureFetchError):
        ed.EgxDisclosureClient(min_interval_seconds=0, opener=_CapturingOpener()).fetch_financial_statements(
            url="https://beta.egx.com.eg/api/bff/egx/news-search"
        )
    opener = _CapturingOpener(error=HTTPError(ed.FINANCIAL_STATEMENTS_URL, 429, "Too Many Requests", {}, None))
    client = ed.EgxDisclosureClient(min_interval_seconds=0, opener=opener)
    with pytest.raises(ed.SourceRefused):
        client.fetch_financial_statements()


def test_scheduled_disclosures_defaults_to_page_size_100():
    assert scheduled.PAGE_SIZE == 100
    assert scheduled._validated_page_size("100") == 100
    assert scheduled._validated_page_size("50") == 50
    with pytest.raises(Exception):
        scheduled._validated_page_size("101")
