"""Pins the 2026 calendar correction (docs/research/egx_calendar_owner_capture_and_refresh_2026-10-17.md, sections 5 and 5a):
content corrected to the best evidence, every corrected row still UNVERIFIED, admission still blocked."""
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from egxlab.staging import collection as CL
from egxlab.staging.admission_evidence import calendar_status
from egxlab.staging.core import ROOT, EgxCalendar, StagedBar, StagedSeries, admission_report, put_series

SHIPPED = ROOT / "config" / "egx_calendar.csv"
ADDED = [date(2026, 5, 7), date(2026, 5, 31), date(2026, 6, 18), date(2026, 7, 2), date(2026, 8, 27), date(2026, 10, 8)]
RESTORED = [date(2026, 6, 17), date(2026, 6, 30), date(2026, 8, 25), date(2026, 8, 26), date(2026, 10, 6)]
# the complete 2026 holiday set after the correction (review F2: unchanged rows are pinned too)
ALL_HOLIDAYS = {date.fromisoformat(d) for d in (
    "2026-01-01", "2026-01-07", "2026-01-29", "2026-03-19", "2026-03-22", "2026-03-23", "2026-04-12", "2026-04-13",
    "2026-05-07", "2026-05-26", "2026-05-27", "2026-05-28", "2026-05-31", "2026-06-18", "2026-07-02", "2026-07-23",
    "2026-08-27", "2026-10-08", "2027-01-07")}


def _rows():
    return list(csv.DictReader(SHIPPED.read_text(encoding="utf-8").splitlines()))


def _bar(d, close, volume="1"):
    return StagedBar(d, close, volume)


def test_corrected_rows_are_present_unverified_and_the_calendar_is_unverified_not_conflict():
    rows = _rows()
    hol = {date.fromisoformat(r["date"]): r for r in rows if r["kind"] == "holiday"}
    for d in ADDED:
        assert hol[d]["verification"] == "UNVERIFIED" and not hol[d]["primary_source"], d
    assert not [r for r in rows if r["kind"] in ("uncertain", "session_confirmed")]
    status, why = calendar_status(rows)
    assert status == "UNVERIFIED" and why
    cal = EgxCalendar.load()
    assert cal.verification == "UNVERIFIED" and not cal.uncertain
    assert set(cal.holidays) == ALL_HOLIDAYS
    for d in RESTORED:
        assert cal.is_session(d), d
    for d in ADDED:
        assert not cal.is_session(d), d
    assert cal.next_session(date(2026, 10, 7)) == date(2026, 10, 11)


def _label(cal):
    history = {date(2026, 10, 7): _bar(date(2026, 10, 7), "10"), date(2026, 10, 11): _bar(date(2026, 10, 11), "10.5")}
    return CL.label_finding(date(2026, 10, 7), date(2026, 10, 11), Decimal("10.5"), Decimal("10"), Decimal("100"), history, cal)


def test_7_oct_quote_written_11_oct_is_the_session_after_label_only_if_8_oct_is_closed(tmp_path):
    f = _label(EgxCalendar.load())
    assert f["finding"] == "QUOTE_IS_SESSION_AFTER_LABEL" and f["candidate_session"] == "2026-10-11"
    assert f["history_at_candidate"] == "MATCHES"
    assert f["status"] == "PROVISIONAL" and f["provisional_because"] == ["calendar UNVERIFIED"]
    p = tmp_path / "cal.csv"
    with p.open("w", encoding="utf-8", newline="") as fh:                        # same calendar, 8 Oct an ordinary session
        w = csv.DictWriter(fh, fieldnames=list(_rows()[0]))
        w.writeheader()
        w.writerows(r for r in _rows() if not (r["kind"] == "holiday" and r["date"] == "2026-10-08"))
    assert _label(EgxCalendar.load(p))["finding"] == "UNEXPLAINED"


def test_gap_sessions_ignore_the_corrected_holidays_and_see_the_restored_sessions():
    cal = EgxCalendar.load()

    def gap(a, b):          # the same count as staging.price_candidate.research_returns
        return len(cal.sessions_between(a + timedelta(days=1), b - timedelta(days=1)))

    assert gap(date(2026, 6, 17), date(2026, 6, 21)) == 0       # 18 Jun closed, 19-20 weekend
    assert gap(date(2026, 7, 1), date(2026, 7, 5)) == 0         # 2 Jul closed
    assert gap(date(2026, 8, 26), date(2026, 8, 30)) == 0       # 27 Aug closed
    assert gap(date(2026, 6, 16), date(2026, 6, 21)) == 1       # a bar on 17 Jun is ordinary: its absence is a gap
    assert gap(date(2026, 6, 29), date(2026, 7, 1)) == 1        # 30 Jun is a session again


def test_event_split_check_counts_sessions_under_the_corrected_calendar():
    cal = EgxCalendar.load()
    days = cal.sessions_between(date(2026, 6, 1), date(2026, 7, 9))
    assert date(2026, 7, 2) not in days and date(2026, 7, 1) in days and date(2026, 7, 5) in days
    bars = [_bar(d, ("100" if d < date(2026, 7, 5) else "50") if i % 2 else ("100.2" if d < date(2026, 7, 5) else "50.1"))
            for i, d in enumerate(days)]
    (t,) = CL.event_drop_tests(bars, [{"event_kind": "SPLIT", "date": "2026-07-05", "numerator": 2, "denominator": 1}], cal)
    assert t["bar_before"] == "2026-07-01" and t["first_bar_on_or_after"] == "2026-07-05"
    assert t["sessions_spanned"] == 1 and t["result"] == "DROP_SEEN"      # 2 Jul is closed: one session, not two


def test_admission_with_the_shipped_calendar_stays_blocked(store):
    put_series(store, StagedSeries("EGX_PUBLIC_BETA", "COMI.CA", "EGS60121C018", "EGP", "RAW", "abc", None,
                                   [StagedBar(date(2026, 10, 5), "10", "1", "9", "11", "8")], raw_verified=True))
    d = admission_report(store, ["EGS60121C018"], now=datetime(2026, 10, 5, 14, tzinfo=timezone.utc), calendar=EgxCalendar.load(),
                         permitted_sources=frozenset({"EGX_PUBLIC_BETA"}))[0]
    assert not d.admitted and "CALENDAR_UNVERIFIED:UNVERIFIED" in d.reasons
