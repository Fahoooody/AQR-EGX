"""Annual calendar coverage and the operator's renewal warning."""
import csv
from datetime import date, datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.api import status
from egxlab.identity.master import add_version
from egxlab.staging.admission_evidence import calendar_status
from egxlab.staging.core import EgxCalendar, StagedBar, StagedSeries, admission_report, put_series
from egxlab.staging.notice_events import evaluate

HEADER = "kind,date,until,verification,source,note,primary_source\n"
VERIFIED = "sha256:" + "a" * 64


def write_calendar(tmp_path, second_start="2027-01-01", second_until="2027-12-31"):
    path = tmp_path / "annual.csv"
    path.write_text(
        HEADER
        + f"coverage,2026-01-01,2026-12-31,VERIFIED,fixture,,{VERIFIED}\n"
        + f"coverage,{second_start},{second_until},UNVERIFIED,fixture,,\n"
        + f"holiday,2026-10-08,,VERIFIED,fixture,,{VERIFIED}\n",
        encoding="utf-8",
    )
    return path


def test_shipped_calendar_has_a_provisional_next_year():
    annual = EgxCalendar.load()
    assert annual.covers(date(2027, 12, 31))
    assert not annual.covers(date(2028, 1, 1))
    assert not annual.is_session(date(2026, 10, 8))
    assert annual.verification == "UNVERIFIED"
    assert "calendar UNVERIFIED" in annual.provisional_reasons(date(2026, 12, 30), date(2027, 1, 3))


def test_contiguous_coverage_reuses_older_holidays_and_requires_evidence_for_every_year(tmp_path):
    annual = EgxCalendar.load(write_calendar(tmp_path))
    assert annual.covered_from == date(2026, 1, 1)
    assert annual.covered_to == date(2027, 12, 31)
    assert annual.covers(date(2027, 1, 3))
    assert not annual.is_session(date(2026, 10, 8))
    assert annual.verification == "UNVERIFIED"


@pytest.mark.parametrize(("start", "end"), [
    ("2026-12-31", "2027-12-31"),
    ("2027-01-02", "2027-12-31"),
    ("2027-01-01", "2026-12-31"),
    ("2027-01-01", "2028-12-31"),
])
def test_invalid_coverage_fails_closed(tmp_path, start, end):
    path = write_calendar(tmp_path, start, end)
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    assert calendar_status(rows)[0] == "UNVERIFIED"
    with pytest.raises(ValueError, match="calendar coverage"):
        EgxCalendar.load(path)


def test_limit_and_rollover_are_visible_in_system_status():
    assert status.calendar_health(date(2027, 11, 1)).coverage_state == "COVERED"
    renew = status.calendar_health(date(2027, 12, 1))
    assert renew.coverage_state == "RENEW_SOON"
    assert renew.covered_to == date(2027, 12, 31)
    assert renew.verification == "UNVERIFIED"
    assert status.calendar_health(date(2028, 1, 1)).coverage_state == "OUTSIDE_COVERAGE"


def test_verified_calendar_still_marks_counts_outside_its_coverage_as_provisional():
    cal = EgxCalendar(frozenset(), date(2026, 1, 1), date(2026, 12, 31), "VERIFIED")
    reasons = cal.provisional_reasons(date(2026, 12, 30), date(2027, 1, 3))
    assert reasons and "outside calendar coverage" in reasons[0]


def test_coverage_from_one_year_cannot_verify_a_later_year():
    rows = [{"kind": "coverage", "date": "2027-01-01", "until": "2037-12-31",
             "verification": "VERIFIED", "primary_source": VERIFIED}]
    assert calendar_status(rows)[0] == "UNVERIFIED"


def test_latest_price_outside_verified_coverage_blocks_admission(store):
    isin = "EGS60121C018"
    last = date(2026, 12, 31)
    put_series(store, StagedSeries(
        "EGX_PUBLIC_BETA", "COMI.CA", isin, "EGP", "RAW", "fixture", None,
        [StagedBar(last, "10", "100", "9.9", "10.1", "9.8")], raw_verified=True
    ))
    add_version(store, C.SecurityVersion(
        security_id=f"egx:{isin}", valid_from=last, ticker="COMI", isin=isin,
        origin=C.Origin.REAL, observation_id="obs_fixture"
    ))
    cal = EgxCalendar(frozenset(), date(2027, 1, 1), date(2027, 12, 31), "VERIFIED")
    decision, = admission_report(
        store, [isin], now=datetime(2027, 1, 3, 16, tzinfo=timezone.utc), calendar=cal,
        max_sessions_behind=1, permitted_sources=frozenset({"EGX_PUBLIC_BETA"})
    )
    assert decision.sessions_behind == 1
    assert not decision.admitted
    assert decision.reasons == ["CALENDAR:latest price session 2026-12-31 is outside coverage"]


def test_notice_context_reports_every_annual_coverage_range(tmp_path):
    path = write_calendar(tmp_path)
    cal = EgxCalendar.load(path)
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    result = evaluate([], [], rows, VERIFIED, cal)["calendar"]
    assert result["coverage"] == {"date": "2026-01-01", "until": "2027-12-31", "verification": "UNVERIFIED"}
    assert [row["date"] for row in result["coverage_ranges"]] == ["2026-01-01", "2027-01-01"]


def test_malformed_calendar_does_not_take_down_system_health(tmp_path, monkeypatch):
    path = write_calendar(tmp_path)
    with path.open("a", encoding="utf-8") as f:
        f.write("holiday\n")
    load = EgxCalendar.load
    monkeypatch.setattr(EgxCalendar, "load", staticmethod(lambda: load(path)))
    assert status.calendar_health(date(2027, 2, 1)).coverage_state == "UNAVAILABLE"
