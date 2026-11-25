"""Annual calendar coverage and the operator's renewal warning."""
from datetime import date

import pytest

from egxlab.api import status
from egxlab.staging.admission_evidence import calendar_status
from egxlab.staging.core import EgxCalendar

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
])
def test_invalid_coverage_fails_closed(tmp_path, start, end):
    import csv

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
