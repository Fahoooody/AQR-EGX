"""Tests for hardened offline structured news intake (`egxlab.extract.structured`).

Covers the six synthetic parser admission cases from `NEWS_ADMISSION.md`,
preservation of both evidence clocks (`published_at` and `fetched_at`), and
item-level quarantine isolation for EGX Next.js RSC and WordPress REST feeds.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.extract.structured import (
    PARSER_VERSION,
    decode_rsc_objects,
    extract_egx_rsc_news,
    extract_wp_rest_news,
)

FETCHED = datetime(2026, 10, 28, 12, 0, 0, tzinfo=timezone.utc)
COMMON = dict(
    origin=C.Origin.FIXTURE,
    source_identity="synthetic structured fixture",
    fetched_at=FETCHED,
    retention_basis="synthetic unit fixture",
)


def _egx_html(*items: object, key_order_normal: bool = True) -> bytes:
    lines: list[str] = []
    for item in items:
        if isinstance(item, str):
            lines.append(item)
        else:
            lines.append(json.dumps(item, ensure_ascii=True, separators=(",", ":"), sort_keys=False))
    payload = "\n".join(lines)
    html = f"<html><body><script>self.__next_f.push([1,{json.dumps(payload)}])</script></body></html>"
    return html.encode("utf-8")


def _base_egx(**overrides: object) -> dict[str, object]:
    rec: dict[str, object] = {
        "code": 1,
        "dateStamp": "2026-10-28T10:00:00",
        "heading": "Synthetic disclosure",
        "content": "<p>Sample disclosure body with EGP 100 profit.</p>",
        "section": "Company Disclosures",
        "companyName": "Alpha Demo S.A.E.",
        "isin": "EGS99991C011",
    }
    rec.update(overrides)
    return rec


def _wp_post(**overrides: object) -> dict[str, object]:
    post: dict[str, object] = {
        "id": 11,
        "date_gmt": "2026-10-28T07:00:00",
        "title": {"rendered": "Synthetic WP Headline"},
        "content": {"rendered": "<p>WordPress sample body</p>"},
        "link": "https://example.invalid/post/11",
    }
    post.update(overrides)
    return post


def test_baseline_naive_cairo_summer_timestamp_and_dual_clocks():
    raw = _egx_html(_base_egx())
    res = extract_egx_rsc_news(raw, source_id="egx:rsc", **COMMON)
    assert len(res.accepted) == 1
    assert res.quarantined == ()
    doc = res.accepted[0]
    obs = doc.observation
    assert obs.parser_version == PARSER_VERSION
    assert obs.fetched_at == FETCHED
    assert obs.published_at is not None
    assert obs.published_at.astimezone(timezone.utc) == datetime(2026, 10, 28, 7, 0, tzinfo=timezone.utc)
    assert doc.meta["record_key"] == "code=1"
    assert doc.meta["published_source"] == "egx_rsc:dateStamp (naive, assumed Africa/Cairo)"
    assert doc.meta["isin"] == "EGS99991C011"


def test_case1_closing_brace_inside_json_string_is_not_truncated():
    raw = _egx_html(_base_egx(heading="Text with } in it", content="Body has {nested} and } braces"))
    objs = decode_rsc_objects(raw.decode("utf-8"))
    assert len(objs) == 1 and objs[0]["heading"] == "Text with } in it"

    res = extract_egx_rsc_news(raw, source_id="egx:rsc", **COMMON)
    assert len(res.accepted) == 1 and not res.quarantined
    assert res.accepted[0].title == "Text with } in it"
    assert "Body has {nested} and } braces" in res.accepted[0].text


def test_case2_reordered_json_properties_are_accepted():
    reordered = {
        "heading": "Reordered keys work",
        "content": "<p>Body</p>",
        "dateStamp": "2026-10-28T10:00:00",
        "section": "Disclosure",
        "code": 42,
    }
    raw = _egx_html(reordered)
    res = extract_egx_rsc_news(raw, source_id="egx:rsc", **COMMON)
    assert [d.meta["record_key"] for d in res.accepted] == ["code=42"]
    assert res.accepted[0].title == "Reordered keys work"


def test_case3_egx_offset_bearing_timestamp_preserves_exact_instant():
    raw_z = _egx_html(_base_egx(code=1, dateStamp="2026-10-28T07:00:00Z"))
    raw_plus2 = _egx_html(_base_egx(code=2, dateStamp="2026-10-28T09:00:00+02:00"))

    res_z = extract_egx_rsc_news(raw_z, source_id="egx:rsc", **COMMON)
    res_p2 = extract_egx_rsc_news(raw_plus2, source_id="egx:rsc", **COMMON)

    pub_z = res_z.accepted[0].observation.published_at
    pub_p2 = res_p2.accepted[0].observation.published_at
    assert pub_z is not None and pub_p2 is not None
    assert pub_z.astimezone(timezone.utc) == datetime(2026, 10, 28, 7, 0, tzinfo=timezone.utc)
    assert pub_p2.astimezone(timezone.utc) == datetime(2026, 10, 28, 7, 0, tzinfo=timezone.utc)
    assert res_z.accepted[0].meta["published_source"] == "egx_rsc:dateStamp (explicit offset)"


def test_case4_invalid_item_is_quarantined_without_dropping_valid_siblings():
    valid = _base_egx(code=1)
    bad_date = _base_egx(code=2, dateStamp="not-a-date")
    bad_code = _base_egx(code="abc", dateStamp="2026-10-28T10:00:00")
    raw = _egx_html(valid, bad_date, bad_code)

    res = extract_egx_rsc_news(raw, source_id="egx:rsc", **COMMON)
    assert [d.meta["record_key"] for d in res.accepted] == ["code=1"]
    assert len(res.quarantined) == 2
    assert any(q.record_key == "code=2" and "INVALID_TIMESTAMP" in q.reason for q in res.quarantined)
    assert any("INVALID_RECORD_ID" in q.reason for q in res.quarantined)


def test_case5_wordpress_z_suffix_and_invalid_item_isolation():
    posts = [
        _wp_post(id=11, date_gmt="2026-10-28T07:00:00Z"),
        _wp_post(id=12, date_gmt="2026-10-28T08:00:00+00:00"),
        _wp_post(id=13, date_gmt="not-a-timestamp"),
        _wp_post(id=14, date_gmt="2026-10-28T09:00:00"),  # naive GMT stays UTC
    ]
    res = extract_wp_rest_news(json.dumps(posts).encode("utf-8"), source_id="wp:posts", **COMMON)
    assert [d.meta["record_key"] for d in res.accepted] == ["id=11", "id=12", "id=14"]
    assert res.accepted[0].observation.published_at == datetime(2026, 10, 28, 7, 0, tzinfo=timezone.utc)
    assert res.accepted[1].observation.published_at == datetime(2026, 10, 28, 8, 0, tzinfo=timezone.utc)
    assert res.accepted[2].observation.published_at == datetime(2026, 10, 28, 9, 0, tzinfo=timezone.utc)
    assert res.accepted[0].observation.fetched_at == FETCHED
    assert len(res.quarantined) == 1 and res.quarantined[0].record_key == "id=13"


def test_case6_conflicting_duplicate_id_quarantines_both_while_identical_dedupes():
    # Two different payloads for code=1 -> both must be excluded and conflict quarantined;
    # exact identical duplicate for code=2 -> accepted once, 1 exact repeat dropped.
    c1_a = _base_egx(code=1, heading="Original headline")
    c1_b = _base_egx(code=1, heading="Different content for same ID")
    c1_c = _base_egx(code=1, heading="Third payload after conflict")
    c2_a = _base_egx(code=2, heading="Uncontested item")
    c2_b = _base_egx(code=2, heading="Uncontested item")
    raw = _egx_html(c1_a, c1_b, c1_c, c2_a, c2_b)

    res = extract_egx_rsc_news(raw, source_id="egx:rsc", **COMMON)
    assert [d.meta["record_key"] for d in res.accepted] == ["code=2"]
    assert res.exact_duplicates_dropped == 1
    conflicts = [q for q in res.quarantined if q.reason == "CONFLICTING_DUPLICATE_ID"]
    assert len(conflicts) == 2 and all(q.record_key == "code=1" for q in conflicts)

    # Same rule for WordPress conflicting duplicate post id
    wp_batch = [
        _wp_post(id=99, title={"rendered": "Version A"}),
        _wp_post(id=99, title={"rendered": "Version B"}),
        _wp_post(id=100, title={"rendered": "Clean"}),
        _wp_post(id=100, title={"rendered": "Clean"}),
    ]
    wp_res = extract_wp_rest_news(json.dumps(wp_batch).encode("utf-8"), source_id="wp:posts", **COMMON)
    assert [d.meta["record_key"] for d in wp_res.accepted] == ["id=100"]
    assert wp_res.exact_duplicates_dropped == 1
    assert len(wp_res.quarantined) == 1 and wp_res.quarantined[0].reason == "CONFLICTING_DUPLICATE_ID"


def test_requires_timezone_aware_fetched_at():
    raw = _egx_html(_base_egx())
    with pytest.raises(ValueError, match="timezone-aware"):
        extract_egx_rsc_news(
            raw,
            origin=C.Origin.FIXTURE,
            source_id="egx:rsc",
            source_identity="fixture",
            fetched_at=datetime(2026, 10, 28, 12, 0),
        )


def test_split_rsc_chunks_and_wordpress_local_date_fallback():
    full_json = json.dumps(_base_egx(code=7, heading="Split chunk headline"))
    mid = len(full_json) // 2
    html = (
        f"<script>self.__next_f.push([1,{json.dumps(full_json[:mid])}])</script>"
        f"<script>self.__next_f.push([1,{json.dumps(full_json[mid:])}])</script>"
    ).encode("utf-8")
    res = extract_egx_rsc_news(html, source_id="egx:rsc", **COMMON)
    assert [d.title for d in res.accepted] == ["Split chunk headline"]

    wp_local = [{"id": 21, "date": "2026-10-28T10:00:00", "title": {"rendered": "Local date"}, "content": {"rendered": "Body"}}]
    wp_res = extract_wp_rest_news(json.dumps(wp_local).encode("utf-8"), source_id="wp:posts", **COMMON)
    assert len(wp_res.accepted) == 1
    assert wp_res.accepted[0].observation.published_at.astimezone(timezone.utc) == datetime(2026, 10, 28, 7, 0, tzinfo=timezone.utc)
