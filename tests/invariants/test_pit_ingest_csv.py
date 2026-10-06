"""Point-in-time guarantees of the CSV route."""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta, timezone

import pytest

from egxlab import contracts as C
from egxlab.identity import master as M
from egxlab.ingest import csv_import as CI
from egxlab.marketdata import bars_asof

pytestmark = pytest.mark.invariant


def _prov(retrieved: str, policy="unknown"):
    return {"origin": "FIXTURE", "source_identity": "inv", "retrieved_at": retrieved, "published_at_policy": policy,
            "retention_basis": "test", "default_currency": "EGP"}


def _file(tmp_path, name, body, prov):
    p = tmp_path / name
    p.write_text("security_ref,date,open,high,low,close,volume" + (",pub" if prov["published_at_policy"] != "unknown" else "") + "\n" + body, encoding="utf-8")
    (tmp_path / f"{name}.provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    return p


@pytest.fixture
def s(store):
    M.add_version(store, C.SecurityVersion(security_id="S1", valid_from=date(2025, 1, 1), ticker="AAA", origin=C.Origin.FIXTURE))
    return store


def test_unknown_publication_time_is_conservative(s, tmp_path):
    prov = _prov("2026-01-05T09:30:00+02:00")
    CI.import_csv(s, _file(tmp_path, "a.csv", "AAA,2025-12-28,1,2,1,2,10\n", prov), "prices")
    avail = datetime.fromisoformat(s.conn.execute("SELECT available_at FROM price_bars").fetchone()[0])
    assert avail == datetime(2026, 1, 5, 7, 30, tzinfo=timezone.utc)          # = retrieved_at, not the session date
    # a retrospective cut at the session date must not see data whose publication time is unknown
    assert bars_asof(s, datetime(2025, 12, 29, tzinfo=timezone.utc), knowledge="available").empty
    assert len(bars_asof(s, datetime(2026, 1, 6, tzinfo=timezone.utc), knowledge="available")) == 1


def test_late_import_never_enters_earlier_decision(s, tmp_path):
    decision = datetime.now(timezone.utc)
    while datetime.now(timezone.utc) <= decision:   # coarse clocks (Windows ~15 ms): the import must be recorded strictly later
        time.sleep(0.001)
    prov = _prov("2025-12-30T09:30:00+02:00")                                 # claims an old retrieval time
    CI.import_csv(s, _file(tmp_path, "a.csv", "AAA,2025-12-28,1,2,1,2,10\n", prov), "prices")
    # recorded_at is the system's own clock: a decision issued before the import cannot see the row
    assert bars_asof(s, decision, knowledge="recorded").empty
    assert len(bars_asof(s, datetime.now(timezone.utc) + timedelta(seconds=1), knowledge="recorded")) == 1


def test_revision_is_new_version_old_knowledge_intact(s, tmp_path):
    CI.import_csv(s, _file(tmp_path, "a.csv", "AAA,2025-12-28,1,2,1,2,10\n", _prov("2026-01-05T09:30:00+02:00")), "prices")
    mid = datetime.now(timezone.utc)
    while datetime.now(timezone.utc) <= mid:        # coarse clocks (Windows ~15 ms): the revision must be recorded strictly later
        time.sleep(0.001)
    CI.import_csv(s, _file(tmp_path, "b.csv", "AAA,2025-12-28,1,3,1,2.5,10\n", _prov("2026-01-06T09:30:00+02:00")), "prices")
    assert s.conn.execute("SELECT COUNT(*) FROM price_bars").fetchone()[0] == 2
    assert float(bars_asof(s, mid).iloc[0]["close"]) == 2.0 and float(bars_asof(s, None).iloc[0]["close"]) == 2.5
    # the earlier version row is byte-for-byte unchanged
    assert s.conn.execute("SELECT close, high FROM price_bars WHERE version=1").fetchone()[:] == ("2", "2")
