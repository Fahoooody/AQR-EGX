from datetime import datetime, timezone
from pathlib import Path

import pytest

from egxlab.discovery.adapters import GitRefsAdapter
from egxlab.discovery.models import ParseError
from egxlab.discovery.transport import FixtureTransport

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "http"


def test_git_refs_fixture_parses_tags_newest_first_and_drops_peeled():
    leads = GitRefsAdapter().discover(FixtureTransport(FIX), "fixture-org/fixture-repo", None, 10)
    assert leads[0].meta["ref"] == "HEAD" and leads[0].meta["commit"] == "a" * 40
    tags = [x.meta["tag"] for x in leads[1:]]
    assert tags == ["v0.10.0", "v0.9.10", "v0.9.9"]          # numeric version order, '^{}' peeled entry dropped
    assert leads[1].external_ids["github"] == "fixture-org/fixture-repo@v0.10.0"


def test_git_refs_rejects_search_and_malformed_bodies():
    with pytest.raises(ValueError):
        GitRefsAdapter().discover(FixtureTransport(FIX), "momentum strategies", None, 5)
    with pytest.raises(ParseError):
        GitRefsAdapter.parse_refs(b"zzzzgarbage")
    with pytest.raises(ParseError):
        GitRefsAdapter.parse_refs(b"0000")
    _ = datetime.now(timezone.utc)
