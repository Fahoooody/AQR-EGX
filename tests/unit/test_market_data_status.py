"""T-071: the market status must say whether the served data is fresh, partial or missing.

These tests reproduce the defect first. They use copies of the saved 10 November snapshot and fixtures derived from
it, in ``tmp_path`` homes; they never read the live market home for a check, never write to the owner's collector, and
never start a collection. The saved 10 November build was a legitimate PARTIAL result (224 securities; primary EGX
feeds OK; Yahoo histories and EGX documents BLOCKED). A missed/stale capture is a different case: an old snapshot is
still servable, so the response must say that no newer capture was published.

No test here asserts that a date was an EGX trading session; the calendar is UNVERIFIED.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from egxlab.api import contracts as A
from egxlab.api.app import create_app
from egxlab.config import load_settings
from egxlab.market.build import FRESH_DAYS

PORT = 8797
ORIGIN = f"http://127.0.0.1:{PORT}"

# The saved artifact, used only for an optional parity check. A missing file skips that check; the fixtures below are
# self-contained so the suite still runs on a machine without the owner's outputs folder.
# T-021's default-suite isolation guard requires external paths to live in a module-level LIVE_* constant, and that
# constant to be used only inside a live_data test. This one is read only by the parity test at the end of this file.
LIVE_SAVED_SNAPSHOT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/aqr_market_data_foundation_20261025/"
                           "market_home/market_snapshot_20261110T173244Z.json")

# Verbatim from the saved 10 November snapshot's outcome and counts. These are the reasons a legitimate partial must
# keep: they are not process exit codes, they name the sources that did not deliver.
REASONS = [
    "yahoo_price_history is BLOCKED — INSTRUMENT_TYPE_MISMATCH: Yahoo identifies these EGX instruments with a "
    "different instrument type, so their histories stay quarantined.",
    "egx_documents is BLOCKED — SOURCE_BOT_CHECK: A document source answered with a bot check, so no documents "
    "were collected from it.",
]


def _outcome(state: str = "PARTIAL") -> dict:
    return {
        "state": state, "publishable": True, "exit_code": 2 if state == "PARTIAL" else 0, "securities": 224,
        "required": ["egx_whole_market", "egx_price_history", "mubasher"],
        "failed_components": [], "unavailable_components": ["egx_documents", "yahoo_price_history"],
        "degraded_components": ["egx_documents", "yahoo_price_history"],
        "component_states": {"egx_whole_market": "OK", "egx_price_history": "OK",
                             "yahoo_price_history": "BLOCKED", "egx_documents": "BLOCKED", "mubasher": "OK"},
        "reasons": list(REASONS) if state == "PARTIAL" else [],
        "built_at_utc": "2026-11-10T17:32:44.567094+00:00", "published_at_utc": "2026-11-10T17:34:08.503706+00:00",
    }


COUNTS = {"securities": 224, "equities": 220, "non_equity_instruments": 4, "with_quote": 224,
          "with_history": 210, "with_financials": 3, "needing_review": 224}

COLLECTION = [
    {"component": "egx_whole_market", "label": "Whole-market snapshot (EGX official)", "state": "OK", "freshness_days": 0},
    {"component": "egx_price_history", "label": "Price history (EGX official, close and volume)", "state": "OK",
     "freshness_days": 0},
    {"component": "yahoo_price_history", "label": "Price history (Yahoo, quarantined)", "state": "BLOCKED"},
    {"component": "egx_documents", "label": "Announcement and document collection (EGX)", "state": "BLOCKED"},
    {"component": "mubasher", "label": "Mubasher structured data", "state": "OK", "freshness_days": 0},
]


def _doc(age_days: int, *, outcome: dict | None = None) -> dict:
    """A fixture derived from the saved snapshot, with its recorded clocks moved back N elapsed days.

    Moving the clock is what turns the same saved artifact into the missed/stale-capture case. Nothing about the
    securities or the reasons changes, so the two cases stay comparable.
    """
    now = datetime.now(timezone.utc)
    built = now - timedelta(days=age_days, seconds=120)
    published = now - timedelta(days=age_days, seconds=90)
    return {"schema": "aqr.market.snapshot/1", "built_at_utc": built.isoformat(),
            "published_at_utc": published.isoformat(), "outcome": outcome if outcome is not None else _outcome(),
            "counts": dict(COUNTS), "collection": COLLECTION, "securities": []}


def _home(tmp_path: Path, doc: dict | None) -> Path:
    home = tmp_path / "market_home"
    home.mkdir()
    if doc is not None:
        (home / "market_snapshot_20261110T173244Z.json").write_text(json.dumps(doc), encoding="utf-8")
        (home / "index.json").write_text(json.dumps({
            "schema": "aqr.market.snapshot/1",
            "snapshots": [{"file": "market_snapshot_20261110T173244Z.json",
                           "built_at_utc": doc["built_at_utc"], "published_at_utc": doc["published_at_utc"],
                           "publishable": True}]}), encoding="utf-8")
    return home


def _status(tmp_path: Path, home: Path) -> dict:
    st = load_settings(None, home=tmp_path / "apihome", mode="demo")
    c = TestClient(create_app(st, port=PORT, token="tok-1", market_home=home), base_url=ORIGIN)
    r = c.get("/api/v1/market/status")
    assert r.status_code == 200, r.text[:400]
    body = r.json()
    A.MarketStatus.model_validate(body["data"])
    return body["data"]


# --------------------------------------------------------------------------- the reproduced defect
def test_a_saved_partial_snapshot_reports_partial_and_keeps_both_reasons(tmp_path):
    """10 November: an optional source failure, not a missed capture. Its PARTIAL verdict and both reasons survive."""
    doc = _doc(1)
    data = _status(tmp_path, _home(tmp_path, doc))
    status = data["data_status"]
    assert status["state"] == "PARTIAL"
    assert status["age_days"] == 1
    assert status["calendar_verified"] is False
    assert "UNVERIFIED" in status["calendar_note"]
    for reason in REASONS:
        assert reason in status["reasons"]
    assert data["outcome"] == doc["outcome"]          # the build's own verdict is not rewritten


def test_a_missed_capture_is_not_reported_as_current(tmp_path):
    """The same saved data, but no newer capture for N days: the app must say stale, not 'served and current'."""
    age = FRESH_DAYS + 7
    doc = _doc(age)
    data = _status(tmp_path, _home(tmp_path, doc))
    status = data["data_status"]
    assert data["available"] is True                 # the old snapshot is still legitimately served
    assert status["state"] == "STALE"
    assert status["age_days"] >= age
    assert any("no newer" in r.lower() for r in status["reasons"])
    # Staleness must not erase a legitimate partial result or its reasons.
    for reason in REASONS:
        assert reason in status["reasons"]
    assert status["calendar_verified"] is False


def test_no_servable_snapshot_reports_missing(tmp_path):
    data = _status(tmp_path, _home(tmp_path, None))
    assert data["available"] is False
    assert data["data_status"]["state"] == "MISSING"
    assert data["data_status"]["as_of_utc"] is None
    assert data["data_status"]["calendar_verified"] is False


def test_a_recent_complete_build_is_recent_and_makes_no_calendar_claim(tmp_path):
    ok = _outcome("OK")
    data = _status(tmp_path, _home(tmp_path, _doc(0, outcome=ok)))
    status = data["data_status"]
    assert status["state"] == "RECENT"
    assert status["age_days"] == 0
    assert status["calendar_verified"] is False
    assert "UNVERIFIED" in status["calendar_note"]


def test_an_unservable_newer_build_is_named_in_the_data_status(tmp_path):
    """A build that exists but was withheld is a missing capture for its own attempt; the older snapshot is still served."""
    home = _home(tmp_path, _doc(1))
    withheld = _doc(0)
    withheld["outcome"]["state"] = "EMPTY"
    withheld["outcome"]["publishable"] = False
    withheld["outcome"]["exit_code"] = 3
    (home / "market_snapshot_20261111T173244Z.json").write_text(json.dumps(withheld), encoding="utf-8")
    data = _status(tmp_path, home)
    assert data["available"] is True
    assert data["snapshot_file"] == "market_snapshot_20261110T173244Z.json"
    assert any("could not be served" in r for r in data["data_status"]["reasons"])
    assert any("20261111T173244Z" in r for r in data["data_status"]["reasons"])


# ------------------------------------------------------- direct clock tests (independent review F1/F2/F3)
FROZEN = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)


def _helper(age_days: int, *, outcome: dict | None = None, published: bool = True, now=FROZEN):
    from egxlab.api.market_view import snapshot_data_status
    built = now - timedelta(days=age_days, seconds=60)
    return snapshot_data_status(
        available=True, built_at_utc=built.isoformat(),
        published_at_utc=(now - timedelta(days=age_days, seconds=30)).isoformat() if published else None,
        outcome=outcome if outcome is not None else _outcome("OK"), reason=None, now=now)


@pytest.mark.parametrize("days,state", [(0, "RECENT"), (1, "RECENT"), (3, "RECENT"), (4, "STALE"), (10, "STALE")])
def test_frozen_clock_decides_the_freshness_window(days, state):
    """The boundary is the repo's existing FRESH_DAYS, not an invented threshold or a calendar."""
    s = _helper(days)
    assert s["state"] == state and s["age_days"] == days


def test_a_future_recorded_clock_is_unknown_not_fresh():
    """Review F1: clamping a negative age to zero would claim 'recently published' from a skewed clock."""
    from egxlab.api.market_view import snapshot_data_status
    future = (FROZEN + timedelta(days=2)).isoformat()
    s = snapshot_data_status(available=True, built_at_utc=future, published_at_utc=future,
                             outcome=_outcome("OK"), reason=None, now=FROZEN)
    assert s["state"] == "UNKNOWN" and s["age_days"] is None
    assert any("later than the service clock" in r for r in s["reasons"])
    # The UNKNOWN branch must not discard a legitimate partial result's reasons either.
    partial = snapshot_data_status(available=True, built_at_utc=future, published_at_utc=future,
                                   outcome=_outcome("PARTIAL"), reason=None, now=FROZEN)
    assert partial["state"] == "UNKNOWN"
    for reason in REASONS:
        assert reason in partial["reasons"]


def test_unreadable_clocks_are_unknown_and_still_keep_the_build_reasons():
    s = _helper(1, outcome=_outcome("PARTIAL"), published=False)
    assert s["basis"].startswith("built_at_utc") and s["state"] == "PARTIAL"
    assert any("INSTRUMENT_TYPE_MISMATCH" in r for r in s["reasons"])
    from egxlab.api.market_view import snapshot_data_status
    broken = snapshot_data_status(available=True, built_at_utc="not a time", published_at_utc=None,
                                  outcome=_outcome(), reason=None, now=FROZEN)
    assert broken["state"] == "UNKNOWN" and broken["age_days"] is None
    assert any("INSTRUMENT_TYPE_MISMATCH" in r for r in broken["reasons"])
    assert broken["calendar_verified"] is False


def test_as_utc_reads_z_offset_and_naive_clocks_and_refuses_the_unreadable():
    from egxlab.api.market_view import _as_utc
    assert _as_utc("2026-11-10T17:34:08Z") == datetime(2026, 11, 10, 17, 34, 8, tzinfo=timezone.utc)
    assert _as_utc("2026-11-10T19:34:08+02:00") == datetime(2026, 11, 10, 17, 34, 8, tzinfo=timezone.utc)
    assert _as_utc("2026-11-10T17:34:08").tzinfo == timezone.utc
    assert _as_utc("not a time") is None and _as_utc(None) is None and _as_utc("") is None


@pytest.mark.live_data
@pytest.mark.skipif(not LIVE_SAVED_SNAPSHOT.is_file(), reason="the saved 10 November artifact is not on this machine")
def test_a_copy_of_the_saved_artifact_keeps_its_recorded_verdict(tmp_path):
    """A byte-faithful copy of the real published snapshot: the served verdict and reasons must match the file."""
    home = tmp_path / "market_home"
    home.mkdir()
    shutil.copy2(LIVE_SAVED_SNAPSHOT, home / LIVE_SAVED_SNAPSHOT.name)
    data = _status(tmp_path, home)
    saved = json.loads(LIVE_SAVED_SNAPSHOT.read_text(encoding="utf-8"))
    assert data["outcome"] == saved["outcome"]
    status = data["data_status"]
    assert status["state"] in ("PARTIAL", "STALE")     # age depends on when the suite is run
    for reason in saved["outcome"]["reasons"]:
        assert reason in status["reasons"]
    assert status["calendar_verified"] is False
