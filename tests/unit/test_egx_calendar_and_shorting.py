"""Batch 3 A12 tests: rolling calendar hours/coverage/notices and competition shorting reconciliation."""
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
import shutil

import pytest

from egxlab.execution import shorting as SH
from egxlab.staging.admission_evidence import calendar_status
from egxlab.staging.core import (
    CAIRO,
    ROOT,
    EgxCalendar,
    append_rolling_coverage_year,
    calendar_rollover_health,
)


def test_ramadan_session_hours_shift_close_local_and_completed_cutoff():
    cal = EgxCalendar.load()
    ramadan_day = date(2026, 2, 25)
    regular_day = date(2026, 10, 7)

    r_hrs = cal.session_hours(ramadan_day)
    assert r_hrs.open_local == time(10, 0)
    assert r_hrs.close_local == time(13, 30)
    assert "RAMADAN" in r_hrs.schedule_kind

    g_hrs = cal.session_hours(regular_day)
    assert g_hrs.close_local == time(14, 30)
    assert g_hrs.schedule_kind == "REGULAR_HOURS"

    # During Ramadan (13:30 close + 60m publish lag = 14:30 Cairo), 14:30 Cairo marks today completed!
    assert cal.last_expected_completed_session(datetime(2026, 2, 25, 14, 29, tzinfo=CAIRO)) == date(2026, 2, 24)
    assert cal.last_expected_completed_session(datetime(2026, 2, 25, 14, 30, tzinfo=CAIRO)) == date(2026, 2, 25)


def test_exceptional_closure_and_inline_session_hours_in_calendar_csv(tmp_path):
    ver = "sha256:" + "b" * 64
    cal_csv = tmp_path / "cal.csv"
    cal_csv.write_text(
        "kind,date,until,verification,source,note,primary_source\n"
        f"coverage,2026-01-01,2026-12-31,VERIFIED,egx,Annual,{ver}\n"
        "exceptional_closure,2026-06-25,2026-06-26,UNVERIFIED,egx,Emergency 2-day bank holiday,\n"
        "session_hours,2026-06-21,2026-06-24,UNVERIFIED,egx,Shortened 10:00-13:00 session,\n",
        encoding="utf-8",
    )
    rows = __import__("csv").DictReader(cal_csv.read_text(encoding="utf-8").splitlines())
    status_val, why = calendar_status(list(rows))
    assert status_val == "UNVERIFIED"
    assert len(why) == 2

    cal = EgxCalendar.load(cal_csv)
    assert not cal.is_session(date(2026, 6, 25))
    assert not cal.is_session(date(2026, 6, 26))
    assert cal.session_hours(date(2026, 6, 22)).close_local == time(13, 0)

    # Verify downstream consumers (timing.bar_available_at & catch_up) honor session_hours(d) on Ramadan 13:30 close
    from egxlab.lakehouse.sources.timing import bar_available_at
    cal_shipped = EgxCalendar.load()
    # Ramadan 2026-02-25 closes 13:30 + 60m = 14:30 Cairo (UTC+2 => 12:30 UTC)
    assert bar_available_at(date(2026, 2, 25), cal_shipped) == datetime(2026, 2, 25, 12, 30, tzinfo=timezone.utc)
    # Regular 2026-10-07 closes 14:30 + 60m = 15:30 Cairo (summer UTC+3 => 12:30 UTC), winter 2026-12-02 => 13:30 UTC
    assert bar_available_at(date(2026, 12, 2), cal_shipped) == datetime(2026, 12, 2, 13, 30, tzinfo=timezone.utc)


def test_rolling_coverage_health_and_append_year_idempotent(tmp_path):
    copy_csv = tmp_path / "egx_calendar.csv"
    shutil.copy2(ROOT / "config" / "egx_calendar.csv", copy_csv)

    health_warn = calendar_rollover_health(as_of=date(2027, 11, 15), calendar=EgxCalendar.load(copy_csv), warn_days=60)
    assert health_warn["coverage_state"] == "RENEW_SOON"
    assert health_warn["needs_rollover_warning"] is True
    assert health_warn["days_remaining"] == 46

    added = append_rolling_coverage_year(copy_csv, 2028)
    assert added is True
    assert append_rolling_coverage_year(copy_csv, 2028) is False

    cal_ext = EgxCalendar.load(copy_csv)
    assert cal_ext.covers(date(2028, 6, 15))
    health_ok = calendar_rollover_health(as_of=date(2027, 11, 15), calendar=cal_ext, warn_days=60)
    assert health_ok["coverage_state"] == "COVERED"
    assert health_ok["needs_rollover_warning"] is False


def test_shorting_eligibility_reconciliation_and_real_fail_closed():
    shipped = SH.shipped_shorting_profiles()
    long_only = shipped[SH.DEFAULT_SHORTING_PROFILE]
    fra = shipped["short-competition-fra155"]

    dec_real = SH.assess_short_eligibility("COMI", fra, strategy="factors", mode="real")
    assert not dec_real.eligible
    assert "UNVERIFIED_EGX_SHORT_RULES" in dec_real.reasons
    assert dec_real.real_market_execution_allowed is False

    dec_comp = SH.assess_short_eligibility(
        "COMI",
        fra,
        strategy="factors",
        mode="competition_hypothetical",
        eligible_universe={"COMI", "SWDY"},
        borrow_available=True,
    )
    assert dec_comp.eligible is True
    assert dec_comp.annual_borrow_bps == "350"
    assert dec_comp.locate_fee_egp == "25"
    assert dec_comp.real_market_execution_allowed is False

    dec_no_borrow = SH.assess_short_eligibility(
        "COMI", fra, strategy="factors", mode="competition_hypothetical", borrow_available=False
    )
    assert not dec_no_borrow.eligible
    assert "BORROW_UNAVAILABLE" in dec_no_borrow.reasons

    dec_disabled = SH.assess_short_eligibility("COMI", long_only, strategy="factors", mode="competition_hypothetical")
    assert not dec_disabled.eligible
    assert "SHORTING_DISABLED_LONG_ONLY" in dec_disabled.reasons

    rec_fra = SH.reconcile_shorting_profile(fra)
    assert rec_fra["competition_compliant"] is True
    assert rec_fra["real_market_execution_allowed"] is False

    bad_prof = SH.ShortingProfile.from_dict({
        **fra.describe(),
        "profile_id": "short-bad-cap",
        "initial_cash_margin_pct": "20",
        "maintenance_coverage_pct": "110",
        "uptick_rule_required": False,
    })
    rec_bad = SH.reconcile_shorting_profile(bad_prof)
    assert rec_bad["competition_compliant"] is False
    assert "INITIAL_MARGIN_BELOW_RULE_MINIMUM" in rec_bad["findings"]
    assert "MAINTENANCE_MARGIN_BELOW_RULE_MINIMUM" in rec_bad["findings"]
    assert "UPTICK_RULE_DISABLED" in rec_bad["findings"]

    zero_borrow = SH.ShortingProfile.from_dict({**fra.describe(), "profile_id": "short-zero-borrow", "annual_borrow_bps": "0"})
    rec_zb = SH.reconcile_shorting_profile(zero_borrow)
    assert rec_zb["competition_compliant"] is False
    assert "BORROW_COST_MUST_BE_POSITIVE" in rec_zb["findings"]
