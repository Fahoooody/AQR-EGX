"""T-062 (2026-11-10): the shipped 2026 calendar after the evidence review
(docs/research/egx_calendar_evidence_review_2026-11-10.md).

Pins session selection (normal sessions, weekends, moved holidays, coverage boundaries, Africa/Cairo cut-offs), that
every row stays UNVERIFIED with no primary evidence while only secondary sources exist, and that an unresolved date
makes the calendar CONFLICT and every touching count PROVISIONAL."""
import csv
from datetime import date, datetime, timedelta, timezone

from egxlab.staging.admission_evidence import calendar_status
from egxlab.staging.core import CAIRO, ROOT, EgxCalendar

SHIPPED = ROOT / "config" / "egx_calendar.csv"

# (observed closure, nominal date that therefore trades); each is named by a dated notice cited in its row
MOVED = [(date(2026, 1, 29), date(2026, 1, 25)), (date(2026, 5, 7), None), (date(2026, 6, 18), date(2026, 6, 17)),
         (date(2026, 7, 2), date(2026, 6, 30)), (date(2026, 8, 27), date(2026, 8, 25)), (date(2026, 10, 8), date(2026, 10, 6))]
# sessions the notices name as resumption days
RESUMPTIONS = [date(2026, 1, 4), date(2026, 1, 8), date(2026, 2, 1), date(2026, 3, 24), date(2026, 4, 14),
               date(2026, 5, 10), date(2026, 6, 1), date(2026, 6, 21), date(2026, 7, 26), date(2026, 10, 11)]


def _rows():
    return list(csv.DictReader(SHIPPED.read_text(encoding="utf-8").splitlines()))


def _write(tmp_path, rows):
    p = tmp_path / "cal.csv"
    with p.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(_rows()[0]))
        w.writeheader()
        w.writerows(rows)
    return p


def test_every_row_stays_unverified_without_primary_evidence_and_records_the_t062_recheck():
    rows = [r for r in _rows() if r["date"].startswith("2026-")]
    assert [r["kind"] for r in rows].count("coverage") == 1
    for r in rows:
        assert r["verification"] == "UNVERIFIED" and r["primary_source"] == "", r["date"]
        assert "T-062" in r["note"], r["date"]
    status, why = calendar_status(rows)
    assert status == "UNVERIFIED"
    assert len(why) == len(rows) and all("not VERIFIED with archived primary evidence" in w for w in why)
    assert EgxCalendar.load().verification == "UNVERIFIED"


def test_moved_holidays_close_the_observed_thursday_and_the_nominal_day_trades():
    cal = EgxCalendar.load()
    for closed, nominal in MOVED:
        assert closed.weekday() == 3 and not cal.is_session(closed), closed
        if nominal is not None:
            assert cal.is_session(nominal), nominal
    # the Eid closures are notified spans, not moves: every weekday inside is closed and the next day reopens
    for a, b, reopen in [(date(2026, 3, 19), date(2026, 3, 23), date(2026, 3, 24)),
                         (date(2026, 5, 26), date(2026, 5, 31), date(2026, 6, 1))]:
        assert cal.sessions_between(a, b) == [], (a, b)
        assert cal.next_session(b) == reopen
    assert not cal.is_session(date(2026, 1, 7)) and cal.is_session(date(2026, 1, 8))      # Coptic Christmas not moved
    assert not cal.is_session(date(2026, 4, 12)) and not cal.is_session(date(2026, 4, 13))  # Easter Sunday included
    assert cal.is_session(date(2026, 4, 23))                                               # Sinai Day was Sat 25 Apr


def test_notified_resumption_days_are_sessions_and_follow_each_closure():
    cal = EgxCalendar.load()
    for d in RESUMPTIONS:
        assert cal.is_session(d), d
    assert cal.next_session(date(2025, 12, 31)) == date(2026, 1, 4)
    assert cal.next_session(date(2026, 4, 9)) == date(2026, 4, 14)
    assert cal.next_session(date(2026, 5, 6)) == date(2026, 5, 10)
    assert cal.next_session(date(2026, 7, 22)) == date(2026, 7, 26)


def test_weekends_are_never_sessions_and_no_closure_is_listed_after_8_october():
    cal = EgxCalendar.load()
    d = date(2026, 1, 1)
    while d <= date(2026, 12, 31):
        if d.weekday() in (4, 5):                       # Fri, Sat
            assert not cal.is_session(d), d
        d += timedelta(days=1)
    late = cal.sessions_between(date(2026, 10, 9), date(2026, 12, 31))
    assert len(late) == 60                             # 12 full Sun-Thu weeks from Sun 11 Oct
    assert len(cal.sessions_between(date(2026, 1, 1), date(2026, 12, 31))) == 261 - 18   # 18 weekday holidays


def test_2026_boundary_rolls_into_the_unverified_planning_year():
    cal = EgxCalendar.load()
    assert cal.covers(date(2026, 1, 1)) and cal.covers(date(2026, 12, 31))
    assert not cal.covers(date(2025, 12, 31))
    nxt = cal.next_session(date(2026, 12, 31))          # weekday rule in unverified next-year coverage
    assert nxt == date(2027, 1, 3) and cal.covers(nxt)
    assert cal.provisional_reasons(date(2026, 12, 31), nxt) == ["calendar UNVERIFIED"]
    assert cal.provisional_reasons(date(2026, 12, 20), date(2026, 12, 31)) == ["calendar UNVERIFIED"]


def test_last_expected_completed_session_uses_africa_cairo_and_skips_closures():
    cal = EgxCalendar.load()

    def at(y, m, d, hh, mm):
        return datetime(y, m, d, hh, mm, tzinfo=CAIRO)

    assert cal.last_expected_completed_session(at(2026, 10, 7, 15, 29)) == date(2026, 10, 6)   # before 14:30 + 60 min
    assert cal.last_expected_completed_session(at(2026, 10, 7, 15, 30)) == date(2026, 10, 7)
    assert cal.last_expected_completed_session(at(2026, 10, 8, 18, 0)) == date(2026, 10, 7)    # holiday Thursday
    assert cal.last_expected_completed_session(at(2026, 10, 10, 12, 0)) == date(2026, 10, 7)   # weekend after it
    assert cal.last_expected_completed_session(at(2026, 3, 24, 9, 0)) == date(2026, 3, 18)     # across the Eid span
    # UTC instants are converted to Cairo: UTC+3 in Egypt's 2026 summer time, UTC+2 after the last Thursday of October
    assert cal.last_expected_completed_session(datetime(2026, 10, 7, 12, 30, tzinfo=timezone.utc)) == date(2026, 10, 7)
    assert cal.last_expected_completed_session(datetime(2026, 10, 7, 12, 29, tzinfo=timezone.utc)) == date(2026, 10, 6)
    assert cal.last_expected_completed_session(datetime(2026, 12, 2, 13, 30, tzinfo=timezone.utc)) == date(2026, 12, 2)
    assert cal.last_expected_completed_session(datetime(2026, 12, 2, 13, 29, tzinfo=timezone.utc)) == date(2026, 12, 1)


def test_an_unresolved_date_makes_the_calendar_conflict_and_touching_counts_provisional(tmp_path):
    rows = _rows() + [{"kind": "uncertain", "date": "2026-11-26", "until": "", "verification": "CONFLICT",
                       "source": "test", "note": "conflicting evidence", "primary_source": ""}]
    status, why = calendar_status(rows)
    assert status == "CONFLICT" and "2026-11-26 session status uncertain" in why
    cal = EgxCalendar.load(_write(tmp_path, rows))
    assert cal.is_session(date(2026, 11, 26))                       # still counted as a weekday, but labelled
    assert "uncertain session status on 2026-11-26" in cal.provisional_reasons(date(2026, 11, 22), date(2026, 11, 29))
    assert not any("uncertain" in r for r in cal.provisional_reasons(date(2026, 11, 1), date(2026, 11, 25)))
