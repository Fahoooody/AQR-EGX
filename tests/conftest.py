from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store

# Before any fixture timeline in this suite, so a pinned write clock bounds nothing a row did not already
# declare. A test that wants a late write says so with ``clock.at(...)`` rather than by stamping the row itself.
WRITE_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# The owner's condition on this file (2026-11-06): the pin belongs to the news tests and to nobody else. Naming
# is the whole mechanism — every module that reads ``newsdoc`` is called ``test_news_*.py`` — and the guard in
# ``pytest_collection_modifyitems`` plus ``test_the_clock_pin_is_installed_for_news_tests_and_for_nobody_else``
# keep that true rather than merely intended. The import of the patched module happens inside the fixture, so a
# run of the quant or registry suites never pulls ``newsdoc`` in through this file.
NEWS_TEST_PREFIX = "test_news_"


class WriteClock:
    """The instant ``newsdoc.records.write_clock()`` reports, which a test may move forward."""

    def __init__(self, state: dict, real: Callable[[], datetime]) -> None:
        self._state = state
        self._real = real

    @property
    def now(self) -> datetime | None:
        return self._state["now"]

    @property
    def real(self) -> bool:
        """Whether the production clock is answering, which is the only state in which a row can be dated today."""
        return self._state["real"]

    def at(self, when: datetime) -> datetime:
        self._state["now"] = when
        return when

    def advance(self, by: timedelta) -> datetime:
        self._state["now"] = self._state["now"] + by
        return self._state["now"]

    def production(self) -> datetime:
        """Hand the write clock back to ``records.write_clock`` itself, and return the instant it reports.

        The pin exists so synthetic history is not bounded by today's date; it must not be the only clock the
        suite ever meets. A test that wants to prove the *production* path stamps, and stamps in the right
        order, calls this and asserts against ``C.utcnow()`` read before and after the write — a window, never
        an exact instant, because that is what a real clock allows a test to know.
        """
        self._state["real"] = True
        now = self._real()
        self._state["now"] = now
        return now

    def unstamped(self) -> None:
        """Write rows as a writer with no clock would: the state of a store built before the field existed.

        Nothing in production can reach this for the four row types that carry the field (attempt, candidate,
        review, tag) — each of those writers stamps — so it exists only to let a test say what a view does when
        the trusted instant is genuinely absent, rather than assuming it never is. Rows with no such column
        (``SourceHealth``, ``PublicationClaim``, the library records) are not this fixture's to stamp.
        """
        self._state["real"] = False
        self._state["now"] = None

    def epoch(self) -> datetime:
        """Restore the default pin: a write so early that only the declared clocks bound the row."""
        self._state["real"] = False
        self._state["now"] = WRITE_EPOCH
        return WRITE_EPOCH


class Unpinned:
    """What a test outside the news suite gets: no patch at all, and an error if it asks for one.

    The autouse fixture has to answer for every test, so the honest alternatives are a pin that silently does
    nothing for suites that never touch ``newsdoc`` — which would leave a later news test believing it had a
    lever it did not have — or a loud refusal. This is the refusal: the production clock keeps running
    (``real`` is true, ``now`` is therefore unknowable from here), and any attempt to move it says what is wrong.
    """

    now = None
    real = True

    def _refuse(self, what: str):
        raise AssertionError(f"the {what} seam belongs to the news suites: this test module is not named "
                             f"{NEWS_TEST_PREFIX}*, so no write clock was patched for it and none can be moved")

    def at(self, when: datetime):
        self._refuse("clock.at")

    def advance(self, by: timedelta):
        self._refuse("clock.advance")

    def production(self) -> datetime:
        return C.utcnow()

    def unstamped(self):
        self._refuse("clock.unstamped")

    def epoch(self):
        self._refuse("clock.epoch")


def is_news_test(nodeid: str) -> bool:
    return Path(nodeid.split("::")[0]).name.startswith(NEWS_TEST_PREFIX)


@pytest.fixture(autouse=True)
def clock(request, monkeypatch):
    """Pin the trusted write clock that the four clocked newsdoc row types are stamped with — for news tests only.

    Attempt, candidate, review and tag rows take their ``persisted_at`` from this function; rows with no such
    column (``SourceHealth``, ``PublicationClaim``, the feed's ``EvidenceClaim``, the library records) are
    unaffected by it, and ``newsdoc.export.persistence`` counts each of those populations separately rather than
    letting this fixture imply a promise.

    Production reads the real instant — that is the whole point of the field — so leaving it real here would
    bound every synthetic row at today's date and make the point-in-time suite pass or fail on the calendar.
    The pin keeps the write path under test (the writer still stamps, the reader still bounds); it only makes
    the instant a thing the test decides. ``clock.production()`` hands the clock back to the real function for
    the tests that have to prove the production path stamps and orders under it, and ``clock.epoch()`` pins it
    again afterwards; a suite that never imports ``newsdoc`` gets :class:`Unpinned` and no import at all.
    """
    if not is_news_test(request.node.nodeid):
        yield Unpinned()
        return
    from egxlab.newsdoc import records

    real = records.write_clock          # whatever the module's own clock is at this moment, mutation included
    state = {"now": WRITE_EPOCH, "real": False}
    monkeypatch.setattr(records, "write_clock",
                        lambda: real() if state["real"] else state["now"])
    yield WriteClock(state, real)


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
    # ``getattr`` on the nodeid because this hook is shared with the live-data/frozen-candidate deselection, whose
    # existing test drives it with stub items that have no nodeid — reaching for it there broke
    # test_default_suite_isolation.py in the full suite before this line was written.
    shadowed = [i.nodeid for i in items
                if "clock" in (getattr(getattr(i, "callspec", None), "params", None) or {})
                and is_news_test(getattr(i, "nodeid", ""))]
    if shadowed:
        raise pytest.UsageError(
            "a news test parametrizes 'clock', which is the write-clock fixture: the param would be handed to the "
            "test in place of the fixture and the pin would silently stop applying to exactly the tests that need it "
            f"(tests/invariants/test_bars_asof_instants.py shows the same name means something else there). Rename "
            f"the parameter — the tests are: {', '.join(sorted(shadowed))}")
    deselected = {}
    for marker, option in (("live_data", "--live-data"), ("frozen_candidate", "--frozen-candidate")):
        if not config.getoption(option):
            for i in items:
                if i.get_closest_marker(marker):
                    deselected[id(i)] = i          # one item carrying both markers is deselected and reported once
    if deselected:
        config.hook.pytest_deselected(items=list(deselected.values()))
        items[:] = [i for i in items if id(i) not in deselected]
