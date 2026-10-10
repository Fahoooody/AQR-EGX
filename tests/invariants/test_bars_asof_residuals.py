"""Residual ``bars_asof`` and decision-cutoff boundaries found by the independent audit of 4c66e54.

F1: a malformed stored offset (``+00:60``, ``+01:99``) is refused, not normalized into a guessed instant.
F2: the cutoff is converted to UTC as a whole before it is split, and its fraction is built exactly, so a
    fractional-second zone offset and a non-default ``decimal`` context cannot change which versions are known.
F3: ``execution-definition/2`` decides at the FINAL occurrence of local 23:59:59 in Africa/Cairo; a day end that does
    not exist fails closed. Synthetic rows only: this says nothing about real records.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_DOWN, ROUND_UP, Decimal as D, localcontext
from zoneinfo import ZoneInfo

import pytest

from egxlab import contracts as C
from egxlab.execution import definition as DEF
from egxlab.marketdata import _cutoff_instant, _instant, bars_asof
from tests.conftest import fixture_obs

pytestmark = pytest.mark.invariant

UTC = timezone.utc
CAIRO = ZoneInfo("Africa/Cairo")
S = date(2025, 8, 18)
CLOCKS = ("available", "recorded")
COL = {"available": "available_at", "recorded": "recorded_at"}
OLD = "2000-01-01T00:00:00+00:00"


def z(h, m=0, s=0, us=0, d=S):
    return datetime(d.year, d.month, d.day, h, m, s, us, tzinfo=UTC)


def _row(store, at, clock, *, close="10", session=S):
    """One synthetic bar version whose ``clock`` knowledge time is the literal string ``at``."""
    available, recorded = (at, OLD) if clock == "available" else (OLD, at)
    obs = fixture_obs(origin=C.Origin.FIXTURE, observation_id="obs_FIXTURE")
    with store.tx():
        store.put_observation(obs)
        store.conn.execute(
            "INSERT INTO price_bars(security_id,session,open,high,low,close,volume,value_traded,trades,currency,adjusted,"
            "origin,observation_id,available_at,recorded_at,verification,version) VALUES (?,?,?,?,?,?,?,?,?,?,0,?,?,?,?,?,?)",
            ("FXA", session.isoformat(), close, close, close, close, "1000", None, None, "EGP", C.Origin.FIXTURE.value,
             obs.observation_id, available, recorded, C.Verification.UNVERIFIED.value, 1))


def is_known(store, cutoff, clock):
    return len(bars_asof(store, cutoff, knowledge=clock)) == 1


# ---------------------------------------------------------------- F1: malformed offsets
MALFORMED = ["+00:60", "+01:99", "-00:60"]


@pytest.mark.parametrize("clock", CLOCKS)
@pytest.mark.parametrize("offset", MALFORMED)
def test_malformed_offset_is_refused_by_bars_asof(store, clock, offset):
    _row(store, "2025-08-18T13:00:00" + offset, clock)
    with pytest.raises(ValueError, match=COL[clock]):
        bars_asof(store, z(15), knowledge=clock)


@pytest.mark.parametrize("offset", MALFORMED + ["+24:00", "-24:00", "+99:00"])
def test_malformed_offset_is_refused_by_the_parser(offset):
    with pytest.raises(ValueError, match="price_bars.available_at"):
        _instant("2025-08-18T13:00:00" + offset, "available_at")


@pytest.mark.parametrize("stored, utc", [
    ("2025-08-18T13:00:00+05:45", z(7, 15)),
    ("2025-08-18T13:00:00-03:30", z(16, 30)),
    ("2025-08-18T13:00:00+00:00", z(13)),
    ("2025-08-18T13:00:00-00:00", z(13)),
    ("2025-08-18T13:00:00Z", z(13)),
    ("2025-08-18T13:00:00+23:59", z(13) - timedelta(hours=23, minutes=59)),
])
def test_valid_offsets_parse_to_the_right_instant(stored, utc):
    assert _instant(stored, "available_at") == (utc, D(0))


@pytest.mark.parametrize("clock", CLOCKS)
def test_valid_non_hour_offset_is_placed_correctly_in_a_query(store, clock):
    _row(store, "2025-08-18T13:00:00+05:45", clock)          # 07:15Z
    assert not is_known(store, z(7, 14, 59, 999999), clock)
    assert is_known(store, z(7, 15), clock)


def test_fraction_is_kept_exactly_at_its_declared_precision():
    assert _instant("2025-08-18T13:00:00.123456789Z", "available_at") == (z(13), D("0.123456789"))
    assert _instant("2025-08-18T13:00:00.5+02:00", "available_at") == (z(11), D("0.5"))
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = ROUND_UP
        assert _instant("2025-08-18T13:00:00.123456789Z", "available_at")[1] == D("0.123456789")


@pytest.mark.parametrize("stored", ["2025-08-18T13:00:00.٥Z", "٢٠٢٥-08-18T13:00:00Z",
                                    "2025-08-18T13:00:00+٠١:00", "2025-02-30T13:00:00Z",
                                    "2025-08-18T25:00:00Z"])
def test_non_ascii_digits_and_invalid_calendar_values_still_raise(stored):
    with pytest.raises(ValueError, match="price_bars.recorded_at"):
        _instant(stored, "recorded_at")


# ---------------------------------------------------------------- F2: exact cutoff
FRACTIONAL_ZONE = timezone(timedelta(microseconds=500000))


@pytest.mark.parametrize("clock", CLOCKS)
def test_fractional_second_offset_cutoff_is_converted_before_it_is_split(store, clock):
    cutoff = datetime(2025, 8, 18, 13, 0, 0, 250000, tzinfo=FRACTIONAL_ZONE)       # 12:59:59.750000Z
    assert cutoff.astimezone(UTC) == z(12, 59, 59, 750000)
    assert _cutoff_instant(cutoff) == (z(12, 59, 59), D("0.75"))
    _row(store, "2025-08-18T12:59:59.900000Z", clock)
    assert not is_known(store, cutoff, clock)


@pytest.mark.parametrize("clock", CLOCKS)
def test_fractional_second_offset_cutoff_includes_the_equal_instant(store, clock):
    cutoff = datetime(2025, 8, 18, 13, 0, 0, 250000, tzinfo=FRACTIONAL_ZONE)
    _row(store, "2025-08-18T12:59:59.750000Z", clock)
    assert is_known(store, cutoff, clock)


@pytest.mark.parametrize("rounding", [ROUND_UP, ROUND_DOWN])
@pytest.mark.parametrize("clock", CLOCKS)
@pytest.mark.parametrize("stored, included", [
    ("2025-08-18T13:00:00.123900Z", False),
    ("2025-08-18T13:00:00.123456Z", True),
    ("2025-08-18T13:00:00.1234559Z", True),
    ("2025-08-18T13:00:00.1234561Z", False),
])
def test_cutoff_fraction_does_not_depend_on_the_decimal_context(store, clock, rounding, stored, included):
    _row(store, stored, clock)
    cutoff = z(13, 0, 0, 123456)
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.rounding = rounding
        assert _cutoff_instant(cutoff) == (z(13), D("0.123456"))
        assert is_known(store, cutoff, clock) is included
    assert is_known(store, cutoff, clock) is included                 # and under the default context


@pytest.mark.parametrize("clock", CLOCKS)
@pytest.mark.parametrize("zone_cutoff", [
    z(13, 0, 0, 123456),
    z(13, 0, 0, 123456).astimezone(CAIRO),
    z(13, 0, 0, 123456).astimezone(timezone(timedelta(hours=5, minutes=45))),
])
def test_equivalent_instants_in_other_zones_give_the_same_result(store, clock, zone_cutoff):
    _row(store, "2025-08-18T13:00:00.1234559Z", clock)
    assert _cutoff_instant(zone_cutoff) == (z(13), D("0.123456"))
    assert is_known(store, zone_cutoff, clock)
    assert not is_known(store, zone_cutoff - timedelta(microseconds=1), clock)


@pytest.mark.parametrize("clock", CLOCKS)
@pytest.mark.parametrize("make", [lambda t: t, lambda t: t.astimezone(CAIRO)], ids=["utc", "cairo"])
@pytest.mark.parametrize("delta, included", [(timedelta(microseconds=-1), False), (timedelta(0), True),
                                              (timedelta(microseconds=1), True)])
def test_ordinary_cutoffs_around_a_stored_time(store, clock, make, delta, included):
    _row(store, "2025-08-18T13:00:00.5+00:00", clock)
    assert is_known(store, make(z(13, 0, 0, 500000) + delta), clock) is included


# ---------------------------------------------------------------- F3: decision cutoff
FALL_BACK = date(2026, 10, 29)        # Cairo DST ends: local 23:00-23:59:59 occurs twice


def test_decision_cutoff_is_the_final_occurrence_on_a_repeated_hour_day(store):
    local = datetime(2026, 10, 29, 23, 59, 59, tzinfo=CAIRO)
    first, last = local.replace(fold=0).astimezone(UTC), local.replace(fold=1).astimezone(UTC)
    assert (first, last) == (z(20, 59, 59, d=FALL_BACK), z(21, 59, 59, d=FALL_BACK))     # fixture is a real repeat
    assert DEF.decision_cutoff(FALL_BACK) == last
    _row(store, "2026-10-29T21:29:59+00:00", "available")                                 # inside the second 23:00 hour
    assert is_known(store, DEF.decision_cutoff(FALL_BACK), "available")
    assert not is_known(store, first, "available")                                        # the /1 cutoff missed it


@pytest.mark.parametrize("day, utc", [
    (date(2026, 7, 15), datetime(2026, 7, 15, 20, 59, 59, tzinfo=UTC)),     # summer time, UTC+3: plain conversion
    (date(2026, 1, 15), datetime(2026, 1, 15, 21, 59, 59, tzinfo=UTC)),     # winter time, UTC+2
    (date(2026, 4, 24), datetime(2026, 4, 24, 20, 59, 59, tzinfo=UTC)),     # DST starts at 00:00 that day: 23:59:59 exists
    (date(2026, 4, 23), datetime(2026, 4, 23, 21, 59, 59, tzinfo=UTC)),
])
def test_ordinary_and_dst_start_days_keep_local_235959(day, utc):
    plain = datetime.combine(day, time(23, 59, 59), tzinfo=CAIRO)
    assert DEF.decision_cutoff(day) == utc == plain.astimezone(UTC)


@pytest.mark.parametrize("day", [date(2026, 1, 15), date(2026, 4, 24), date(2026, 10, 29), date(2026, 10, 28)])
def test_decision_cutoff_round_trips_to_the_session_day_end(day):
    back = DEF.decision_cutoff(day).astimezone(CAIRO)
    assert (back.date(), back.hour, back.minute, back.second, back.microsecond) == (day, 23, 59, 59, 0)
    assert DEF.decision_cutoff(day).utcoffset() == timedelta(0)


def test_a_day_end_that_does_not_exist_fails_closed():
    apia = ZoneInfo("Pacific/Apia")                      # skipped 2011-12-30 entirely
    with pytest.raises(ValueError, match="does not exist"):
        DEF._end_of_local_day(date(2011, 12, 30), apia)
    assert DEF._end_of_local_day(date(2011, 12, 31), apia).astimezone(apia).date() == date(2011, 12, 31)
    assert DEF._end_of_local_day(date(2011, 12, 29), apia).astimezone(apia).time().isoformat() == "23:59:59"


def test_definition_version_2_refuses_a_stored_version_1_body():
    assert DEF.DEFINITION_VERSION == "execution-definition/2"
    body = {"version": "execution-definition/1", "execution": {}, "origin": C.Origin.FIXTURE.value}
    problems = DEF.deployment_problems(body, {}, origin=C.Origin.FIXTURE, cost_profile="x", broker=None, plan=None,
                                       rulebook=None, on_date=S)
    assert problems == ["EXECUTION_DEFINITION_UNSUPPORTED: 'execution-definition/1'"]
    assert DEF.definition({}, {}, {}, "FIXTURE")["version"] == "execution-definition/2"
