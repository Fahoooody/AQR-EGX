"""Identity is dated: renames/delistings never rewrite earlier dates or the historical universe."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from egxlab import contracts as C
from egxlab.identity import master as M
from egxlab.identity.master import ResolutionStatus as RS
from egxlab.ingest.demo import build_demo, sec_id

pytestmark = pytest.mark.invariant


@pytest.fixture
def demo(store):
    return build_demo(store, seed=7, sessions=420)


def _d(s: str) -> date:
    return date.fromisoformat(s)


def test_renamed_security_resolves_by_date(store, demo):
    eff = _d(demo.events["rename"])
    before, after = eff - timedelta(days=1), eff
    assert M.resolve(store, "FXC", before).security_id == sec_id("FXC")
    assert M.resolve(store, "FXCN", before).status == RS.NOT_FOUND
    assert M.resolve(store, "FXCN", after).security_id == sec_id("FXC")
    assert M.resolve(store, "FXC", after).status == RS.NOT_FOUND
    assert M.resolve(store, "Fixture Gamma Telecom", before).security_id == sec_id("FXC")
    assert M.resolve(store, "جاما الرقمية التجريبية", after).security_id == sec_id("FXC")
    assert M.resolve(store, "جاما للاتصالات التجريبية", after).status == RS.NOT_FOUND
    # one stable id through the rename, two dated versions
    assert [v.ticker for v in M.versions_for(store, sec_id("FXC"))] == ["FXC", "FXCN"]


def test_delisted_security_keeps_history_but_leaves_universe(store, demo):
    eff = _d(demo.events["delist"])
    assert sec_id("FXD") in M.universe(store, eff - timedelta(days=1))
    assert sec_id("FXD") not in M.universe(store, eff)
    assert sec_id("FXD") not in M.universe(store, eff + timedelta(days=200))
    assert M.resolve(store, "FXD", eff - timedelta(days=30)).security_id == sec_id("FXD")
    assert M.resolve(store, "FXD", eff + timedelta(days=30)).security_id == sec_id("FXD")   # still resolvable for history/news
    assert M.version_on(store, sec_id("FXD"), eff + timedelta(days=30)).status == C.ListingStatus.DELISTED


def test_today_does_not_overwrite_historical_universe(store, demo):
    probe = [demo.first_session + timedelta(days=k) for k in (0, 40, 100, 200, 300)]
    snapshot = {d: M.universe(store, d) for d in probe}
    assert all(sec_id("FXD") in snapshot[d] for d in probe if d < _d(demo.events["delist"]))
    # later corporate events and a brand-new listing change today's membership ...
    M.add_version(store, C.SecurityVersion(security_id="DEMO-FXZ", valid_from=date(2025, 9, 1), ticker="FXZ", name_en="Fixture Zeta New",
                                           origin=C.Origin.DEMO))
    M.rename(store, sec_id("FXA"), date(2025, 9, 1), ticker="FXAA", name_en="Fixture Alpha Bank Group")
    M.delist(store, sec_id("FXB"), date(2025, 9, 2))
    today = date(2025, 10, 1)
    assert "DEMO-FXZ" in M.universe(store, today) and sec_id("FXB") not in M.universe(store, today)
    # ... but never the past
    assert {d: M.universe(store, d) for d in probe} == snapshot
    assert M.resolve(store, "FXA", probe[-1]).security_id == sec_id("FXA")
    assert M.resolve(store, "FXZ", probe[-1]).status == RS.NOT_FOUND


def test_universe_excludes_suspended_sessions(store, demo):
    first = _d(demo.events["suspension_first"])
    resume = _d(demo.events["suspension_resume"])
    assert sec_id("FXG") in M.universe(store, first - timedelta(days=1))
    assert sec_id("FXG") not in M.universe(store, first)
    assert sec_id("FXG") in M.universe(store, resume)
