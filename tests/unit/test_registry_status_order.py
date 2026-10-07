"""A hypothesis's current status never depends on clock resolution or clock steps (found by the 2026-10-07 regression
run: on Windows two status events in one clock tick were ordered by their hashed ids, so FROZEN could read as QUEUED)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from egxlab import contracts as C
from egxlab.research import registry as REG
from tests.invariants.test_research_trials_complete import hyp


def test_the_latest_status_wins_even_when_the_clock_does_not_move(store, monkeypatch):
    t = datetime(2026, 10, 7, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(REG, "utcnow", lambda: t)                     # every event in the same clock tick
    for i in range(20):
        hid = f"hyp_tie_{i}"
        REG.register_hypothesis(store, hyp(hid=hid, family=f"fam_{i}"))
        REG.set_status(store, hid, C.HypothesisStatus.FROZEN, "test", "", C.Origin.DEMO)
        assert REG.hypothesis_status(store, hid) == C.HypothesisStatus.FROZEN


def test_the_latest_status_wins_when_the_clock_steps_back(store, monkeypatch):
    clock = iter([datetime(2026, 10, 7, 10, tzinfo=timezone.utc), datetime(2026, 10, 7, 9, tzinfo=timezone.utc),
                  datetime(2026, 10, 7, 8, tzinfo=timezone.utc)])
    monkeypatch.setattr(REG, "utcnow", lambda: next(clock))
    REG.register_hypothesis(store, hyp(hid="hyp_back", family="fam_back"))
    REG.set_status(store, "hyp_back", C.HypothesisStatus.FROZEN, "test", "", C.Origin.DEMO)
    REG.set_status(store, "hyp_back", C.HypothesisStatus.EVALUATING, "test", "", C.Origin.DEMO)
    assert REG.hypothesis_status(store, "hyp_back") == C.HypothesisStatus.EVALUATING
    ats = [e.at for e in REG.status_events(store, "hyp_back")]
    assert ats == sorted(ats) and len(set(ats)) == 3 and ats[1] - ats[0] == timedelta(microseconds=1)
