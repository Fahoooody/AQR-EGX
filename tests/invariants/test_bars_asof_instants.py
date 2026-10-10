"""``bars_asof`` compares knowledge times as instants, never as text (DR-010 section 9a, finding 1).

Stored ``available_at`` / ``recorded_at`` values keep whatever offset their writer declared (DEMO writes Africa/Cairo
local time; CSV keeps the source's offset). A cutoff in another offset, a ``Z`` spelling or a different fractional
precision must not change which versions are known at the cutoff. The stored strings below are written directly into
synthetic rows so each representation is exercised on both clocks.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from egxlab import contracts as C
from egxlab.marketdata import Bar, bars_asof, put_bars, sessions
from tests.conftest import fixture_obs

UTC = timezone.utc
S = date(2025, 8, 18)
CLOCKS = ("available", "recorded")
COL = {"available": "available_at", "recorded": "recorded_at"}


def z(h, m=0, s=0, us=0, d=S):
    return datetime(d.year, d.month, d.day, h, m, s, us, tzinfo=UTC)


OLD = "2000-01-01T00:00:00+00:00"


def _row(store, at=None, *, clock=None, available=OLD, recorded=OLD, close="10", sec="FXA", session=S, version=1,
         origin=C.Origin.FIXTURE):
    """Insert one synthetic bar version with literal knowledge-time strings (``at`` goes to ``clock``'s column)."""
    if clock == "available":
        available = at
    elif clock == "recorded":
        recorded = at
    obs = fixture_obs(origin=origin, observation_id=f"obs_{origin.value}")
    with store.tx():
        store.put_observation(obs)
        store.conn.execute(
            "INSERT INTO price_bars(security_id,session,open,high,low,close,volume,value_traded,trades,currency,adjusted,"
            "origin,observation_id,available_at,recorded_at,verification,version) VALUES (?,?,?,?,?,?,?,?,?,?,0,?,?,?,?,?,?)",
            (sec, session.isoformat(), close, close, close, close, "1000", None, None, "EGP", origin.value,
             obs.observation_id, available, recorded, C.Verification.UNVERIFIED.value, version))


def known(store, cutoff, clock, **kw):
    df = bars_asof(store, cutoff, knowledge=clock, **kw)
    return df["close"].tolist()


@pytest.mark.parametrize("clock", CLOCKS)
@pytest.mark.parametrize("stored, cutoff, included", [
    # 15:00+02:00 is 13:00Z: excluded just before, included at the equal instant and after
    ("2025-08-18T15:00:00+02:00", z(12), False),
    ("2025-08-18T15:00:00+02:00", z(12, 59, 59, 999999), False),
    ("2025-08-18T15:00:00+02:00", z(13), True),
    ("2025-08-18T15:00:00+02:00", z(14), True),
    # DEMO's August Cairo offset (+03:00, DST): 15:00+03:00 is 12:00Z
    ("2025-08-18T15:00:00+03:00", z(12), True),
    ("2025-08-18T15:00:00+03:00", z(11, 59, 59), False),
    # a negative offset sorts early as text but is a later instant: 10:00-03:00 is 13:00Z
    ("2025-08-18T10:00:00-03:00", z(12), False),
    ("2025-08-18T10:00:00-03:00", z(13), True),
    # Z and +00:00 are the same instant
    ("2025-08-18T13:00:00Z", z(13), True),
    ("2025-08-18T13:00:00Z", z(12, 59, 59, 999999), False),
    # same-offset controls (the old behaviour, unchanged)
    ("2025-08-18T15:00:00+02:00", datetime(2025, 8, 18, 16, tzinfo=timezone(timedelta(hours=2))), True),
    ("2025-08-18T15:00:00+02:00", datetime(2025, 8, 18, 14, 59, 59, tzinfo=timezone(timedelta(hours=2))), False),
    ("2025-08-18T13:00:00+00:00", z(13), True),
    # fractional seconds, at microsecond precision and across offsets
    ("2025-08-18T13:00:00.000001+00:00", z(13), False),
    ("2025-08-18T13:00:00.000001+00:00", z(13, us=1), True),
    ("2025-08-18T16:00:00.5+03:00", z(13, us=499999), False),
    ("2025-08-18T16:00:00.5+03:00", z(13, us=500000), True),
    ("2025-08-18T13:00:00+00:00", z(12, 59, 59, 999999), False),
    # a declared precision finer than a microsecond is kept, not rounded or truncated away
    ("2025-08-18T13:00:00.0000005+00:00", z(13), False),
    ("2025-08-18T13:00:00.0000005+00:00", z(13, us=1), True),
    # the next day in a far-east offset is still this day in UTC
    ("2025-08-19T01:00:00+14:00", z(11), True),
    ("2025-08-19T01:00:00+14:00", z(10, 59), False),
])
def test_knowledge_time_is_compared_as_an_instant(store, clock, stored, cutoff, included):
    _row(store, stored, clock=clock)
    assert known(store, cutoff, clock) == ([10.0] if included else [])


@pytest.mark.parametrize("clock", CLOCKS)
def test_later_correction_unknown_at_cutoff_leaves_the_earlier_version_visible(store, clock):
    """Eligibility is decided on the selected clock BEFORE the latest version is chosen. The correction is stored at
    19:00-05:00 (00:00Z the next day), which sorts before a 21:00Z cutoff as text."""
    _row(store, "2025-08-18T15:00:00+03:00", clock=clock, close="10", version=1)
    _row(store, "2025-08-18T19:00:00-05:00", clock=clock, close="11", version=2)
    assert known(store, z(21), clock) == [10.0]
    assert bars_asof(store, z(21), knowledge=clock)["version"].tolist() == [1]
    assert known(store, z(23, 59, 59, 999999), clock) == [10.0]
    assert known(store, z(0, d=S + timedelta(days=1)), clock) == [11.0]
    assert known(store, z(11, 59), clock) == []


def test_clocks_stay_distinct(store):
    """Public availability and system possession are separate clocks: a bar available at 12:00Z but first held at
    18:00Z is known on the available clock at 13:00Z and not on the recorded clock."""
    _row(store, available="2025-08-18T15:00:00+03:00", recorded="2025-08-18T18:00:00Z")
    assert known(store, z(13), "available") == [10.0]
    assert known(store, z(13), "recorded") == []
    assert known(store, z(18), "recorded") == [10.0]


@pytest.mark.parametrize("clock", CLOCKS)
def test_filters_order_and_shape_are_kept(store, clock):
    _row(store, "2025-08-18T15:00:00+03:00", clock=clock, close="10", sec="FXA")
    _row(store, "2025-08-18T12:00:00Z", clock=clock, close="20", sec="FXB")
    _row(store, "2025-08-19T15:00:00+03:00", clock=clock, close="30", sec="FXA", session=S + timedelta(days=1))
    _row(store, "2025-08-18T09:00:00+03:00", clock=clock, close="40", sec="FXC", origin=C.Origin.DEMO)
    everything = bars_asof(store, None, knowledge=clock)
    at = bars_asof(store, z(12), knowledge=clock)
    assert list(at.columns) == list(everything.columns)
    assert at[["security_id", "session"]].values.tolist() == [["FXA", S], ["FXB", S], ["FXC", S]]
    later = bars_asof(store, z(12, d=S + timedelta(days=1)), knowledge=clock)
    assert later[["security_id", "session"]].values.tolist() == [["FXA", S], ["FXB", S], ["FXC", S],
                                                                 ["FXA", S + timedelta(days=1)]]
    assert later.equals(everything)
    assert known(store, z(12), clock, security_ids=["FXB"]) == [20.0]
    assert known(store, z(12, d=S + timedelta(days=1)), clock, start=S + timedelta(days=1)) == [30.0]
    assert known(store, z(12, d=S + timedelta(days=1)), clock, end=S) == [10.0, 20.0, 40.0]
    assert known(store, z(12), clock, origins=[C.Origin.DEMO]) == [40.0]
    assert known(store, z(12), clock, origins=[C.Origin.FIXTURE]) == [10.0, 20.0]


@pytest.mark.parametrize("cutoff", [datetime(2025, 8, 18, 13), "2025-08-18T13:00:00+00:00"])
@pytest.mark.parametrize("clock", CLOCKS)
def test_ambiguous_cutoff_fails_closed(store, clock, cutoff):
    _row(store)
    with pytest.raises(ValueError, match="cutoff"):
        bars_asof(store, cutoff, knowledge=clock)


@pytest.mark.parametrize("wall", [datetime(2025, 10, 30, 23, 30), datetime(2025, 4, 25, 0, 30)])
def test_ambiguous_or_missing_local_cutoff_fails_closed(store, wall):
    """Cairo's DST fall-back hour (23:30 on 2025-10-30 happens twice) and spring-forward gap (00:30 on 2025-04-25
    never happens): a zone-attached wall time there names no single instant."""
    from zoneinfo import ZoneInfo
    _row(store)
    for fold in (0, 1):
        with pytest.raises(ValueError, match="cutoff"):
            bars_asof(store, wall.replace(tzinfo=ZoneInfo("Africa/Cairo"), fold=fold), knowledge="available")
    assert known(store, wall.replace(tzinfo=UTC), "available") == [10.0]


@pytest.mark.parametrize("stored", ["2025-08-18T13:00:00", "2025-08-18 13:00", "yesterday", "2025-08-18T13:00:00+0200",
                                    "2025-08-18T13:00:00+02:00:00", "",
                                    "\u0662\u0660\u0662\u0665-08-18T13:00:00+00:00",
                                    "2025-08-18T13:00:00.\u0665+00:00"])
@pytest.mark.parametrize("clock", CLOCKS)
def test_ambiguous_stored_time_fails_closed(store, clock, stored):
    """A version whose knowledge time has no explicit offset (or does not parse) cannot be placed before or after any
    cutoff: the read stops with an explicit error rather than assuming a timezone or silently picking a version."""
    _row(store, stored, clock=clock)
    with pytest.raises(ValueError, match=COL[clock]):
        bars_asof(store, z(13), knowledge=clock)
    # cutoff=None reads every version without consulting knowledge times, as before
    assert known(store, None, clock) == [10.0]


def test_put_bars_refuses_a_naive_availability_time(store):
    with pytest.raises(ValueError, match="available_at"):
        put_bars(store, [Bar("FXA", S, D(1), D(1), D(1), D(1), D(1))], fixture_obs(), available_at=datetime(2025, 8, 18, 15))


def test_sessions_uses_the_recorded_clock_as_instants(store):
    _row(store, available="2025-08-18T15:00:00+03:00", recorded="2025-08-18T15:00:00+02:00")
    _row(store, available="2025-08-19T15:00:00+03:00", recorded="2025-08-19T10:00:00-03:00", session=S + timedelta(days=1))
    assert sessions(store, cutoff=z(12, 59)) == []
    assert sessions(store, cutoff=z(13)) == [S]
    assert sessions(store, cutoff=z(12, 30, d=S + timedelta(days=1))) == [S]     # available 12:00Z, recorded 13:00Z
    assert sessions(store, cutoff=z(13, d=S + timedelta(days=1))) == [S, S + timedelta(days=1)]
    assert sessions(store) == [S, S + timedelta(days=1)]


def test_demo_cairo_bars_are_known_at_a_utc_cutoff_the_same_afternoon(store):
    """The DEMO shape end to end: ``put_bars`` with an Africa/Cairo ``available_at`` (15:00, +03:00 in August) read on
    the available clock at a UTC cutoff that is later as an instant but earlier as text (the snapshot cutoff of a
    17:00 Cairo replay issue is 14:00Z)."""
    from zoneinfo import ZoneInfo
    cairo = ZoneInfo("Africa/Cairo")
    c = D("10")
    put_bars(store, [Bar("FXA", S, c, c, c, c, D(1000))], fixture_obs(), available_at=datetime(2025, 8, 18, 15, tzinfo=cairo))
    issued = datetime(2025, 8, 18, 17, tzinfo=cairo)
    assert known(store, issued, "available") == [10.0]
    assert known(store, issued.astimezone(UTC), "available") == [10.0]
    assert known(store, datetime(2025, 8, 18, 14, 59, 59, tzinfo=cairo).astimezone(UTC), "available") == []
