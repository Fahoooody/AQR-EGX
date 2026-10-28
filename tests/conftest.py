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


def pytest_collection_modifyitems(config, items):
    """T-021: a live_data test reads mutable files outside the repository, so the default suite never runs it."""
    if config.getoption("--live-data"):
        return
    live = [i for i in items if i.get_closest_marker("live_data")]
    if live:
        config.hook.pytest_deselected(items=live)
        items[:] = [i for i in items if i not in live]
