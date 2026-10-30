from __future__ import annotations

from datetime import datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store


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
