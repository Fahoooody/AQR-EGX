from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.newsdoc import records

# Before any fixture timeline in this suite, so a pinned write clock bounds nothing a row did not already
# declare. A test that wants a late write says so with ``clock.at(...)`` rather than by stamping the row itself.
WRITE_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


class WriteClock:
    """The instant ``newsdoc.records.write_clock()`` reports, which a test may move forward."""

    def __init__(self, state: dict) -> None:
        self._state = state

    @property
    def now(self) -> datetime | None:
        return self._state["now"]

    def at(self, when: datetime) -> datetime:
        self._state["now"] = when
        return when

    def advance(self, by: timedelta) -> datetime:
        self._state["now"] = self._state["now"] + by
        return self._state["now"]

    def unstamped(self) -> None:
        """Write rows as a writer with no clock would: the state of a store built before the field existed.

        Nothing in production can reach this for the four row types that carry the field (attempt, candidate,
        review, tag) — each of those writers stamps — so it exists only to let a test say what a view does when
        the trusted instant is genuinely absent, rather than assuming it never is. Rows with no such column
        (``SourceHealth``, ``PublicationClaim``, the library records) are not this fixture's to stamp.
        """
        self._state["now"] = None

    def epoch(self) -> datetime:
        """Restore the default pin: a write so early that only the declared clocks bound the row."""
        self._state["now"] = WRITE_EPOCH
        return WRITE_EPOCH


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Pin the trusted write clock that the four clocked newsdoc row types are stamped with.

    Attempt, candidate, review and tag rows take their ``persisted_at`` from this function; rows with no such
    column (``SourceHealth``, ``PublicationClaim``, the library records) are unaffected by it, and
    ``newsdoc.export.persistence`` counts those separately rather than letting this fixture imply a promise.

    Production reads the real instant — that is the whole point of the field — so leaving it real here would
    bound every synthetic row at today's date and make the point-in-time suite pass or fail on the calendar.
    The pin keeps the write path under test (the writer still stamps, the reader still bounds); it only makes
    the instant a thing the test decides.
    """
    state = {"now": WRITE_EPOCH}
    monkeypatch.setattr(records, "write_clock", lambda: state["now"])
    yield WriteClock(state)


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "test.sqlite")
    yield s
    s.close()


def fixture_obs(oid: str = "obs_fixture_1", **kw) -> C.SourceObservation:
    """A clearly-labelled FIXTURE observation for tests."""
    base = dict(
        observation_id=oid, origin=C.Origin.FIXTURE, source_id="fixture:test", source_identity="hand-built test fixture",
        fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc), content_hash=C.content_hash(oid), parser_version="test",
    )
    base.update(kw)
    return C.SourceObservation(**base)


def pytest_addoption(parser):
    parser.addoption("--live-data", action="store_true", default=False,
                     help="also run tests marked live_data: they read the owner's live market data and collector files (read only)")
    parser.addoption("--frozen-candidate", action="store_true", default=False,
                     help="also run tests marked frozen_candidate: they read the frozen v4 price candidate outside the "
                          "repository (read only)")


def pytest_collection_modifyitems(config, items):
    """T-021/T-022: a test marked live_data or frozen_candidate reads files outside the repository, so the default suite
    never runs it."""
    deselected = {}
    for marker, option in (("live_data", "--live-data"), ("frozen_candidate", "--frozen-candidate")):
        if not config.getoption(option):
            for i in items:
                if i.get_closest_marker(marker):
                    deselected[id(i)] = i          # one item carrying both markers is deselected and reported once
    if deselected:
        config.hook.pytest_deselected(items=list(deselected.values()))
        items[:] = [i for i in items if id(i) not in deselected]
