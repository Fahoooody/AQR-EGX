from datetime import date, datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.identity.master import add_version

from egxlab.staging.core import (EgxCalendar, StagedBar, StagedIssue, StagedSeries, admission_report, issues, put_issue,
                                 put_series, series_rows)

CAL = EgxCalendar(frozenset({date(2026, 10, 6)}), date(2026, 1, 1), date(2026, 12, 31), "UNVERIFIED")


def test_expected_completed_session_respects_close_weekend_and_holiday():
    at = lambda s: datetime.fromisoformat(s)  # noqa: E731
    assert CAL.last_expected_completed_session(at("2026-10-05T09:00:00+03:00")) == date(2026, 10, 4)   # before close -> previous
    assert CAL.last_expected_completed_session(at("2026-10-05T16:00:00+03:00")) == date(2026, 10, 5)   # after close + lag
    assert CAL.last_expected_completed_session(at("2026-10-06T16:00:00+03:00")) == date(2026, 10, 5)   # holiday
    assert CAL.last_expected_completed_session(at("2026-10-03T16:00:00+03:00")) == date(2026, 10, 1)   # Saturday -> Thursday
    assert CAL.sessions_behind(date(2026, 10, 1), date(2026, 10, 5)) == 2                               # Oct 4, Oct 5


def _series(**kw) -> StagedSeries:
    base = dict(source="EGX_PUBLIC_BETA", source_symbol="COMI", isin="EGS60121C018", currency="EGP", price_basis="UNKNOWN",
                raw_sha256="abc", fetched_at="2026-10-05T13:27:50+00:00",
                bars=[StagedBar(date(2026, 10, 1), "127.69", "3413347"), StagedBar(date(2026, 10, 4), "126.99", "1606773")])
    base.update(kw)
    return StagedSeries(**base)


def test_staging_is_idempotent_and_close_only_fields_stay_missing(store):
    s = _series()
    assert put_series(store, s) and not put_series(store, s)
    row = series_rows(store, "EGS60121C018")[0]
    assert row["fields"] == '["close", "volume"]' and row["admission"] == "RESEARCH_ONLY"
    assert [tuple(r) for r in store.conn.execute("SELECT open, high, low FROM staged_bars")] == [(None, None, None)] * 2


def test_admission_blocks_unknown_basis_conflicts_staleness_and_missing_permission(store):
    put_series(store, _series())
    put_issue(store, StagedIssue("DATE_CONFLICT", "BLOCKING", "history 126.99 vs quote 126.05 for 2026-10-04",
                                 {"history": "126.99", "quote": "126.05"}, "EGS60121C018", date(2026, 10, 4)))
    d = admission_report(store, ["EGS60121C018", "EGS00000000X"], now=datetime(2026, 10, 5, 14, tzinfo=timezone.utc), calendar=CAL)
    comi, missing = d
    assert not comi.admitted and comi.sessions_behind == 1
    for needle in ("BASIS:UNKNOWN", "FIELDS:close-only", "ISSUE:DATE_CONFLICT@2026-10-04", "STALE:1", "PERMISSION:"):
        assert any(r.startswith(needle) for r in comi.reasons), needle
    assert missing.reasons == ["NO_STAGED_DATA"]
    assert issues(store, "EGS60121C018")[0]["severity"] == "BLOCKING"


VCAL = EgxCalendar(frozenset({date(2026, 10, 6)}), date(2026, 1, 1), date(2026, 12, 31), "VERIFIED")
NOW = datetime(2026, 10, 5, 14, tzinfo=timezone.utc)


def _admissible(store, *, calendar=VCAL, raw_verified=True, identity_from=date(2026, 1, 1), evidence="obs_x", session=date(2026, 10, 5)):
    bars = [StagedBar(session, "10", "100", "9.9", "10.1", "9.8")]
    put_series(store, _series(price_basis="RAW", bars=bars, raw_sha256="def", raw_verified=raw_verified))
    if identity_from is not None:
        add_version(store, C.SecurityVersion(security_id="egx:EGS60121C018", valid_from=identity_from, ticker="COMI", isin="EGS60121C018",
                                             origin=C.Origin.REAL, observation_id=evidence))
    return admission_report(store, ["EGS60121C018"], now=NOW, calendar=calendar, permitted_sources=frozenset({"EGX_PUBLIC_BETA"}))[0]


def test_raw_complete_fresh_permitted_series_with_full_evidence_can_be_admitted(store):
    d = _admissible(store)
    assert d.admitted and d.reasons == [] and d.provisional == []


@pytest.mark.parametrize("kw, needle", [
    (dict(calendar=CAL), "CALENDAR_UNVERIFIED:UNVERIFIED"),
    (dict(raw_verified=None), "RAW_UNVERIFIED"),
    (dict(raw_verified=False), "RAW_UNVERIFIED"),
    (dict(identity_from=None), "IDENTITY:no dated REAL security version"),
    (dict(identity_from=date(2026, 10, 5), session=date(2026, 10, 4)), "IDENTITY:no dated identity evidence covering 2026-10-04"),
    (dict(evidence=None), "IDENTITY:security version from 2026-01-01 has no source evidence"),
])
def test_each_admission_check_blocks_on_its_own(store, kw, needle):
    d = _admissible(store, **kw)
    assert not d.admitted and any(r.startswith(needle) for r in d.reasons), d.reasons


def test_future_session_label_is_rejected_not_zero_behind(store):
    d = _admissible(store, session=date(2026, 10, 7))
    assert not d.admitted and d.sessions_behind is None
    assert any(r.startswith("FUTURE_SESSION:2026-10-07") for r in d.reasons)
    assert CAL.sessions_behind(date(2026, 10, 7), date(2026, 10, 5)) is None


def test_uncertain_holiday_makes_counts_provisional(tmp_path):
    """An `uncertain` row (conflicting evidence, no exchange notice) makes counts touching it PROVISIONAL even on an otherwise
    verified calendar. The shipped calendar has no uncertain rows since the 2026 correction, so this builds its own."""
    p = tmp_path / "cal.csv"
    p.write_text("kind,date,until,verification,source,note,primary_source\n"
                 "coverage,2026-01-01,2026-12-31,UNVERIFIED,x,x,\n"
                 "uncertain,2026-10-06,,CONFLICT,x,x,\n"
                 "uncertain,2026-10-08,,CONFLICT,x,x,\n", encoding="utf-8")
    cal = EgxCalendar.load(p)
    assert date(2026, 10, 6) in cal.uncertain and date(2026, 10, 8) in cal.uncertain
    assert date(2026, 10, 6) not in cal.holidays                    # not silently treated as a confirmed closure
    v = EgxCalendar(frozenset(), date(2026, 1, 1), date(2026, 12, 31), "VERIFIED", frozenset({date(2026, 10, 6), date(2026, 10, 8)}))
    assert v.provisional_reasons(date(2026, 10, 1), date(2026, 10, 5)) == []
    assert v.provisional_reasons(date(2026, 10, 5), date(2026, 10, 8)) == ["uncertain session status on 2026-10-06, 2026-10-08"]
    assert cal.provisional_reasons(date(2026, 10, 1), date(2026, 10, 5))[0] == "calendar CONFLICT"
    shipped = EgxCalendar.load()                                    # corrected calendar: UNVERIFIED, still provisional
    assert not shipped.uncertain and shipped.provisional_reasons(date(2026, 10, 1), date(2026, 10, 5)) == ["calendar UNVERIFIED"]
