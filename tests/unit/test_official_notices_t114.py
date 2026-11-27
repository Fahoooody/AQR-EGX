"""Retained official notices and their app-facing boundary (T-114)."""
from datetime import datetime, timezone
from unittest.mock import patch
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


def publish(tmp_path, value, *, retained=None):
    path = tmp_path / "input.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    receipt = retained or datetime.fromisoformat(value["checked_at"])
    with patch.object(feed, "utcnow", return_value=receipt):
        return feed.publish_check(tmp_path, path)


def test_notice_kinds_scope_and_explicit_correction(tmp_path):
    first = bundle(20, notice(), notice("reopen", "REOPENING"), notice("suspend", "SUSPENSION", isin=COMI),
                   notice("resume", "RESUMPTION", isin=COMI), notice("hrs", "HOURS_CHANGE"),
                   notice("halt", "MARKET_HALT", effective_at="2026-11-24T11:00:00+02:00",
                          ends_at="2026-11-24T11:30:00+02:00"),
                   notice("other", "SUSPENSION", isin=OTHER))
    original = publish(tmp_path, first)
    assert publish(tmp_path, first, retained=at(22)) == original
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
    assert result.sources[0].state == "PARTIAL"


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

def test_retroactive_import_does_not_change_earlier_view(tmp_path):
    publish(tmp_path, bundle(20, notice()))
    late = bundle(21, notice(title="Revised", effective_on="2026-11-25"))
    first = publish(tmp_path, late, retained=at(25))
    assert publish(tmp_path, late, retained=at(26)) == first
    before = feed.read_feed(tmp_path, now=at(24)).notices[0]
    after = feed.read_feed(tmp_path, now=at(26)).notices[0]
    assert before.revision == 1
    assert after.revision == 2
    assert after.checked_at == at(21) and after.recorded_at == at(25)

def test_existing_notice_can_later_correct_a_newer_id(tmp_path):
    publish(tmp_path, bundle(20, notice("a")))
    publish(tmp_path, bundle(21, notice("b")))
    publish(tmp_path, bundle(22, notice("a", title="Correction", replaces="b")))
    assert [n.notice_id for n in feed.read_feed(tmp_path, now=at(24)).notices] == ["a"]


def test_circular_replacements_are_visible_as_unresolved(tmp_path):
    publish(tmp_path, bundle(20, notice("a"), notice("b")))
    publish(tmp_path, bundle(21, notice("a", replaces="b"), notice("b", replaces="a")))
    result = feed.read_feed(tmp_path, now=at(22))
    assert {n.notice_id for n in result.notices} == {"a", "b"}
    assert result.conflicting_notices == 2


@pytest.mark.parametrize("clock", ["0001-01-01T00:00:00+01:00", "9999-12-31T23:59:00-01:00"])
def test_timezone_limits_are_validation_errors(clock):
    with pytest.raises(ValidationError):
        feed.NoticeCheck.model_validate(dict(bundle(20), checked_at=clock))

def test_retention_clock_tamper_is_reported_as_unreadable(tmp_path):
    receipt = publish(tmp_path, bundle(21, notice()), retained=at(25))
    disk = json.loads(receipt.read_bytes())
    disk["retained_at"] = at(22).isoformat()
    receipt.write_text(json.dumps(disk), encoding="utf-8")
    result = feed.read_feed(tmp_path, now=at(24))
    assert result.unreadable_batches == 1 and result.notices == []


def test_title_edit_cannot_promote_a_forward_replacement_reference(tmp_path):
    publish(tmp_path, bundle(20, notice("a", replaces="b")))
    publish(tmp_path, bundle(21, notice("b")))
    publish(tmp_path, bundle(22, notice("a", title="New title only", replaces="b")))
    result = feed.read_feed(tmp_path, now=at(24))
    assert {n.notice_id for n in result.notices} == {"a", "b"}
    assert result.conflicting_notices == 1
