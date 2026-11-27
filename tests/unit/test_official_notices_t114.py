"""Retained official notices and their app-facing boundary (T-114)."""
from datetime import datetime, timezone
from pathlib import Path
import json

import pytest
from pydantic import ValidationError

from egxlab.api.market_view import MarketService
from egxlab.api.service import ReadService
from egxlab.config import load_settings
from egxlab.market import official_notices as feed

COMI = "EGS60121C018"
OTHER = "EGS65511C015"


def at(day):
    return datetime(2026, 11, day, 17, tzinfo=timezone.utc)


def notice(key="closure", kind="CLOSURE", **changes):
    return dict({
        "notice_id": key, "kind": kind, "title": "Reference closure",
        "published_on": "2026-11-19", "effective_on": "2026-11-24",
        "source_url": "https://www.egx.com.eg/en/notice.aspx?id=100",
    }, **changes)


def bundle(day, *notices, state="READ", publisher="EGX"):
    return dict(publisher=publisher, checked_at=at(day).isoformat(), state=state,
                detail=f"Saved evidence ({state})", notices=list(notices))


def publish(tmp_path, value):
    path = tmp_path / "input.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return feed.publish_check(tmp_path, path)


def test_notice_kinds_scope_and_explicit_correction(tmp_path):
    first = bundle(20, notice(), notice("reopen", "REOPENING"), notice("suspend", "SUSPENSION", isin=COMI),
                   notice("resume", "RESUMPTION", isin=COMI), notice("hrs", "HOURS_CHANGE"),
                   notice("halt", "MARKET_HALT", effective_at="2026-11-24T11:00:00+02:00",
                          ends_at="2026-11-24T11:30:00+02:00"),
                   notice("other", "SUSPENSION", isin=OTHER))
    original = publish(tmp_path, first)
    assert publish(tmp_path, first) == original
    publish(tmp_path, bundle(21, notice(title="Corrected closure", effective_on="2026-11-25")))
    publish(tmp_path, bundle(22, notice("rules", "RULE_CHANGE", source_url="https://fra.gov.eg/en/fra_news/test/"),
                             publisher="FRA", state="PARTIAL"))
    result = feed.read_feed(tmp_path, now=at(22))
    kinds = {row.kind for row in result.notices}
    assert kinds == {"CLOSURE", "REOPENING", "SUSPENSION", "RESUMPTION", "HOURS_CHANGE", "MARKET_HALT", "RULE_CHANGE"}
    corrected = next(n for n in result.notices if n.notice_id == "closure")
    assert corrected.title == "Corrected closure" and corrected.revision == 2 and corrected.recorded_at == at(21)
    assert {n.notice_id for n in feed.read_feed(tmp_path, isin=COMI, now=at(22)).notices} == {"suspend", "resume"}
    assert next(n for n in feed.read_feed(tmp_path, now=at(20)).notices if n.notice_id == "closure").revision == 1


def test_failed_and_stale_results_keep_last_read_visible(tmp_path):
    publish(tmp_path, bundle(20, notice(), state="PARTIAL"))
    fresh = feed.read_feed(tmp_path, now=at(20))
    assert [s.state for s in fresh.sources] == ["PARTIAL", "MISSING"]
    assert feed.read_feed(tmp_path, now=at(24)).sources[0].state == "STALE"
    publish(tmp_path, bundle(21, state="REFUSED"))
    latest = feed.read_feed(tmp_path, now=at(22))
    assert latest.sources[0].state == "REFUSED"
    assert latest.sources[0].last_notice_check == at(20)
    assert latest.notices[0].notice_id == "closure"


def test_conflict_and_damaged_batches_are_explicit(tmp_path):
    publish(tmp_path, bundle(20, notice()))
    publish(tmp_path, bundle(20, notice(title="Different evidence")))
    (tmp_path / feed.STORE / ("a" * 64 + ".json")).write_text("damaged", encoding="utf-8")
    result = feed.read_feed(tmp_path, now=at(22))
    assert result.notices == []
    assert result.conflicting_notices == result.unreadable_batches == 1


@pytest.mark.parametrize("changes", [
    {"source_url": "https://fra.gov.eg/en/fra_news/test/"},
    {"source_url": "https://www.egx.com.eg@invalid.example/en/notice"},
    {"source_url": "https://www.egx.com.eg:500/en/notice"},
    {"kind": "SUSPENSION"},
    {"isin": COMI},
    {"effective_at": "2026-11-24T11:00:00"},
])
def test_invalid_notice_refused_before_publication(tmp_path, changes):
    with pytest.raises(ValidationError):
        publish(tmp_path, bundle(20, notice(**changes)))
    assert not (tmp_path / feed.STORE).exists()


def test_cross_id_correction_suppresses_previous_identity(tmp_path):
    publish(tmp_path, bundle(20, notice()))
    publish(tmp_path, bundle(21, notice("corrected", replaces="closure")))
    assert [n.notice_id for n in feed.read_feed(tmp_path, now=at(25)).notices] == ["corrected"]


def test_market_status_serves_notices_without_a_price_snapshot(tmp_path):
    publish(tmp_path, bundle(20, notice()))
    svc = MarketService(ReadService(load_settings(home=tmp_path / "home", mode="real")), tmp_path)
    result = svc.status().data
    assert result.available is False
    assert result.official_notices.notices[0].notice_id == "closure"
    assert not result.data_status.calendar_verified
