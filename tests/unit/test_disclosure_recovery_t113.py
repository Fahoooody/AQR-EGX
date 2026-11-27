"""Offline missed-window and evidence replay regressions for T-113."""
from datetime import date, datetime, timezone
from hashlib import sha256
import json

import pytest

from egxlab.staging import disclosure_recovery as recovery
from egxlab.staging.egx_disclosures import RequestEvidence, build_payload, FEED_URL

FRIDAY = date(2026, 11, 20)
SATURDAY = date(2026, 11, 21)
SUNDAY = date(2026, 11, 22)


def clock(day):
    return datetime(2026, 11, day, 18, tzinfo=timezone.utc)


def page(day, rows, *, number=1, size=2, count=None, seen=24, body=None):
    count = len(rows) if count is None else count
    raw = body if body is not None else json.dumps({
        "data": [
            {"code": code, "dateStamp": f"{day}T15:00:00", "heading": heading}
            for code, heading in rows
        ],
        "totalCount": count, "pageNumber": number, "pageSize": size,
        "totalPages": (count + size - 1) // size,
    }).encode()
    stamp = clock(seen).isoformat()
    evidence = RequestEvidence(
        url=FEED_URL, method="POST",
        parameters=build_payload(page=number, page_size=size, date_from=str(day), date_to=str(day)),
        headers={}, started_at_utc=stamp, finished_at_utc=stamp, elapsed_ms=0,
        status=200, content_type="application/json", http_date=None,
        raw_sha256=sha256(raw).hexdigest(), response_bytes=len(raw),
    )
    return recovery.CapturedPage(raw, evidence)


@pytest.fixture
def ledger(tmp_path):
    return recovery.RecoveryLedger(tmp_path / "disclosures.sqlite")


def test_plan_covers_shutdown_including_weekend_and_keeps_gaps(ledger):
    assert ledger.due_days(FRIDAY, SUNDAY, overlap_days=0) == (FRIDAY, SATURDAY, SUNDAY)
    ledger.replay(FRIDAY, [page(FRIDAY, [(10, "Release")])], attempted_at=clock(24))
    ledger.replay(SUNDAY, [page(SUNDAY, [(11, "Sunday release")])], attempted_at=clock(24))
    assert ledger.due_days(FRIDAY, SUNDAY, overlap_days=0) == (SATURDAY,)
    result = ledger.replay(SATURDAY, [page(SATURDAY, [])], attempted_at=clock(24))
    assert result.state == "COMPLETE"
    assert ledger.due_days(FRIDAY, SUNDAY, overlap_days=0) == ()
    assert ledger.due_days(FRIDAY, SUNDAY, overlap_days=2) == (SATURDAY, SUNDAY)


def test_partial_pagination_is_retryable_and_never_confirms_coverage(ledger):
    first = page(FRIDAY, [(1, "A"), (2, "B")], count=3)
    last = page(FRIDAY, [(3, "C")], number=2, count=3)
    partial = ledger.replay(FRIDAY, [first], attempted_at=clock(24))
    assert partial.state == "INCOMPLETE"
    assert ledger.revisions(1) == ()
    assert ledger.due_days(FRIDAY, FRIDAY, overlap_days=0) == (FRIDAY,)
    full = ledger.replay(FRIDAY, [first, last], attempted_at=clock(25))
    assert (full.state, full.item_count) == ("COMPLETE", 3)
    assert ledger.due_days(FRIDAY, FRIDAY, overlap_days=0) == ()
    assert ledger.revisions(1)[0].first_seen_at_utc == clock(24).isoformat(timespec="microseconds")


def test_refused_overlap_keeps_prior_evidence_and_marks_gap(ledger):
    ledger.replay(FRIDAY, [page(FRIDAY, [(1, "A")])], attempted_at=clock(24))
    refused = page(FRIDAY, [], seen=25, body=b"Access denied")
    outcome = ledger.replay(FRIDAY, [refused], attempted_at=clock(25))
    assert outcome.state == "REFUSED"
    assert ledger.due_days(FRIDAY, SUNDAY, overlap_days=0) == (SATURDAY, SUNDAY, FRIDAY)
    assert ledger.due_days(FRIDAY, SUNDAY, overlap_days=0, limit=1) == (SATURDAY,)
    assert len(ledger.revisions(1)) == 1
    status = ledger.day_status(FRIDAY)
    assert status.last_complete_at_utc == clock(24).isoformat(timespec="microseconds")
    assert status.result.state == "REFUSED"


@pytest.mark.parametrize("problem", ["duplicate", "changed totals", "wrong date", "wrong bytes"])
def test_invalid_or_unstable_page_set_cannot_close_gap(ledger, problem):
    pages = [page(FRIDAY, [(1, "A"), (2, "B")], count=3),
             page(FRIDAY, [(3, "C")], number=2, count=3)]
    if problem == "duplicate":
        pages[1] = page(FRIDAY, [(2, "B")], number=2, count=3)
    elif problem == "changed totals":
        pages[1] = page(FRIDAY, [(3, "C"), (4, "D")], number=2, count=4)
    elif problem == "wrong date":
        pages[0] = page(SATURDAY, [(1, "A"), (2, "B")], count=3)
    else:
        pages[0] = recovery.CapturedPage(pages[0].body + b" ", pages[0].request)
    assert ledger.replay(FRIDAY, pages, attempted_at=clock(24)).state == "INCOMPLETE"
    assert ledger.revisions(1) == ()


def test_revisions_survive_replays_and_reversion_with_two_clocks(ledger):
    for captured, title in ((26, "Corrected"), (25, "Original"), (28, "Original"), (27, "Corrected")):
        batch = [page(FRIDAY, [(1, title)], seen=captured)]
        assert ledger.replay(FRIDAY, batch, attempted_at=clock(captured)).state == "COMPLETE"
        assert ledger.replay(FRIDAY, batch, attempted_at=clock(captured)).state == "COMPLETE"
    versions = ledger.revisions(1)
    assert [v.heading_en for v in versions] == ["Original", "Corrected", "Original"]
    assert [v.first_seen_at_utc for v in versions] == [clock(n).isoformat(timespec="microseconds") for n in (25, 26, 28)]
    assert {v.source_published_raw for v in versions} == {"2026-11-20T15:00:00"}


def test_durable_limit_and_status_survive_reopen(ledger):
    ledger.replay(FRIDAY, [page(FRIDAY, [])], attempted_at=clock(24))
    reopened = recovery.RecoveryLedger(ledger.path)
    assert reopened.due_days(FRIDAY, SUNDAY, overlap_days=0, limit=1) == (SATURDAY,)
    assert reopened.replay(SUNDAY, [], attempted_at=clock(24)).state == "INCOMPLETE"
    assert reopened.due_days(FRIDAY, SUNDAY, overlap_days=0) == (SATURDAY, SUNDAY)


def test_cli_replays_manifest_on_explicit_ledger(tmp_path, capsys):
    saved = page(FRIDAY, [(1, "Release")])
    (tmp_path / "page.json").write_bytes(saved.body)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "day": str(FRIDAY), "attempted_at_utc": clock(24).isoformat(),
        "pages": [{"file": "page.json", "request": saved.request.shareable()}],
    }), encoding="utf-8")
    db = tmp_path / "recovery.sqlite"
    assert recovery.main(["--ledger", str(db), "replay", str(manifest)]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "COMPLETE"
    assert recovery.main(["--ledger", str(db), "plan", str(FRIDAY), str(SUNDAY),
                          "--overlap-days", "0"]) == 0
    assert json.loads(capsys.readouterr().out)["due_days"] == [str(SATURDAY), str(SUNDAY)]
    assert recovery.main(["--ledger", str(db), "status", str(SATURDAY)]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["state"] == "MISSING"

def test_conflicting_content_with_same_capture_time_leaves_no_partial_write(ledger):
    ledger.replay(FRIDAY, [page(FRIDAY, [(1, "Original")])], attempted_at=clock(24))
    with pytest.raises(ValueError, match="different content"):
        ledger.replay(FRIDAY, [page(FRIDAY, [(2, "New"), (1, "Collision")])], attempted_at=clock(25))
    assert ledger.revisions(2) == ()
    assert ledger.day_status(FRIDAY).last_attempt_at_utc == clock(24).isoformat(timespec="microseconds")

def test_future_day_is_refused_before_creating_progress(ledger):
    with pytest.raises(ValueError, match="after the Cairo day"):
        ledger.replay(SUNDAY, [], attempted_at=clock(21))
    assert ledger.day_status(SUNDAY).result.state == "MISSING"

def test_capture_has_to_follow_end_of_day_and_pages_must_share_a_batch(ledger):
    early = ledger.replay(FRIDAY, [page(FRIDAY, [], seen=20)], attempted_at=clock(24))
    assert early.state == "INCOMPLETE"
    assert "day ended" in early.reason
    first = page(FRIDAY, [(1, "A"), (2, "B")], count=3, seen=24)
    last = page(FRIDAY, [(3, "C")], number=2, count=3, seen=25)
    mixed = ledger.replay(FRIDAY, [first, last], attempted_at=clock(25))
    assert mixed.state == "INCOMPLETE"
    assert "ordered capture batch" in mixed.reason


@pytest.mark.parametrize("field", ["pageNumber", "pageSize"])
def test_boolean_page_metadata_is_rejected(ledger, field):
    captured = page(FRIDAY, [(1, "A")], size=1)
    raw = json.loads(captured.body)
    raw[field] = True
    outcome = ledger.replay(FRIDAY, [page(FRIDAY, [], size=1, body=json.dumps(raw).encode())],
                            attempted_at=clock(24))
    assert outcome.state == "INCOMPLETE"


def test_code_outside_sqlite_range_does_not_close_window(ledger):
    outcome = ledger.replay(FRIDAY, [page(FRIDAY, [(2**63, "Invalid")])], attempted_at=clock(24))
    assert outcome.state == "INCOMPLETE"
    assert ledger.day_status(FRIDAY).last_complete_at_utc is None


def test_cli_missing_page_creates_retryable_attempt(tmp_path, capsys):
    db = tmp_path / "recovery.sqlite"
    ledger = recovery.RecoveryLedger(db)
    saved = page(FRIDAY, [(1, "A")])
    ledger.replay(FRIDAY, [saved], attempted_at=clock(24))
    manifest = tmp_path / "retry.json"
    manifest.write_text(json.dumps({
        "day": str(FRIDAY), "attempted_at_utc": clock(25).isoformat(),
        "pages": [{"file": "not-present.json", "request": saved.request.shareable()}],
    }), encoding="utf-8")
    assert recovery.main(["--ledger", str(db), "replay", str(manifest)]) == 1
    assert json.loads(capsys.readouterr().out)["state"] == "INCOMPLETE"
    assert ledger.due_days(FRIDAY, FRIDAY, overlap_days=0) == (FRIDAY,)
