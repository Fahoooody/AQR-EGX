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
