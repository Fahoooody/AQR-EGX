from datetime import date, datetime, timezone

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


def test_raw_complete_fresh_permitted_series_can_be_admitted(store):
    bars = [StagedBar(date(2026, 10, 5), "10", "100", "9.9", "10.1", "9.8")]
    put_series(store, _series(price_basis="RAW", bars=bars, raw_sha256="def"))
    d = admission_report(store, ["EGS60121C018"], now=datetime(2026, 10, 5, 14, tzinfo=timezone.utc), calendar=CAL,
                         permitted_sources=frozenset({"EGX_PUBLIC_BETA"}))[0]
    assert d.admitted and d.reasons == []
