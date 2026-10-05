"""Research-runner invariants: complete trial log, read-only research reads, holdout accounting,
no look-ahead in the replayed strategy. DEMO data / FIXTURE rules only (not evidence)."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import numpy as np
import pytest

from egxlab import contracts as C
from egxlab.db.store import ReadOnlyStore, Store
from egxlab.features.spec import expr_from_formula, field, op
from egxlab.ingest.demo import build_demo
from egxlab.research import registry as REG
from egxlab.research import runner as RN

pytestmark = pytest.mark.invariant

CFG = dict(origin="DEMO", knowledge="available", allow_rule_origins=["FIXTURE"], grid=[{"top_k": 2}, {"top_k": 3}],
           n_folds=3, min_train=40, n_boot=200)


def hyp(hid="hyp_mom20", family="momentum_20", formula=None, status=C.HypothesisStatus.FROZEN) -> C.Hypothesis:
    return C.Hypothesis(
        hypothesis_id=hid, family=family, title="20-session momentum", sources=["textbook momentum"], rationale="demo",
        universe="identity.master.universe LISTED", inputs=["close"],
        formula=formula or {"expr": op("ts_return", field("close"), window=20)}, horizon_sessions=5,
        rebalance="every 5 sessions", entry_exit="top-k equal weight", costs="RuleBook", constraints="long only",
        benchmark="cash", failure_conditions="gates", trial_budget=20, status=status,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc), created_by="test")


@pytest.fixture(scope="module")
def data_path(tmp_path_factory):
    p = tmp_path_factory.mktemp("research") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=260)
    return p


@pytest.fixture
def ro(data_path):
    s = Store.open_readonly(data_path)
    yield s
    s.close()


@pytest.fixture
def writer(tmp_path):
    s = Store.open(tmp_path / "trials.sqlite")
    yield s
    s.close()


def test_every_attempt_is_a_trial_with_monotonic_numbers(ro, writer):
    cfg = {**CFG, "grid": [{"top_k": 2}, {"top_k": 0}, {"top_k": 3}]}          # top_k=0 is forced to error
    out = RN.run_hypothesis(ro, writer, hyp(), config=cfg, seed=1, code_revision="test")
    st = [t.status for t in out.trials]
    assert st[:3] == [C.TrialStatus.SUCCEEDED, C.TrialStatus.ERROR, C.TrialStatus.SUCCEEDED]
    assert st[3] in (C.TrialStatus.SUCCEEDED, C.TrialStatus.FAILED) and out.selection is out.trials[3]
    assert "top_k must be a positive integer" in out.trials[1].error and out.trials[1].metrics == {}
    assert [t.trial_number for t in out.trials] == [1, 2, 3, 4]
    out2 = RN.run_hypothesis(ro, writer, hyp(), config=cfg, seed=1, code_revision="test")
    assert [t.trial_number for t in out2.trials] == [5, 6, 7, 8]
    stored = REG.family_trials(writer, "momentum_20")
    assert sorted(t.trial_number for t in stored) == list(range(1, 9))
    assert {t.trial_id for t in stored} == {t.trial_id for t in out.trials + out2.trials}
    # DSR uses the full family count (incl. the errors and this trial)
    assert out.metrics["n_trials_family"] == 4 and out2.metrics["n_trials_family"] == 8
    sel = out.selection
    assert sel.split_spec["kind"] == "purged_walk_forward" and sel.split_spec["knowledge"] == "available"
    assert sel.split_spec["labelled_retrospective"] is True and sel.config["knowledge"] == "available"
    assert sel.origin == C.Origin.DEMO and sel.rule_versions and sel.data_hash != "unavailable"


def test_unfrozen_or_invalid_spec_is_recorded_as_error(ro, writer):
    out = RN.run_hypothesis(ro, writer, hyp(status=C.HypothesisStatus.QUEUED), config=CFG, seed=0, code_revision="t")
    assert [t.status for t in out.trials] == [C.TrialStatus.ERROR] and "not FROZEN" in out.trials[0].error
    bad = hyp(formula={"expr": {"op": "exec", "args": [field("close")]}})
    out = RN.run_hypothesis(ro, writer, bad, config=CFG, seed=0, code_revision="t")
    assert out.trials[0].status == C.TrialStatus.ERROR and "unknown operator" in out.trials[0].error
    assert [t.trial_number for t in REG.family_trials(writer, "momentum_20")] == [1, 2]


def test_research_reads_cannot_write(ro, writer, data_path):
    rec = hyp()
    with pytest.raises(ReadOnlyStore):
        ro.put(rec, id_field="hypothesis_id")
    with pytest.raises(sqlite3.OperationalError):
        ro.conn.execute("INSERT INTO docs(kind,id) VALUES ('x','y')")
    with pytest.raises(ReadOnlyStore):
        RN.run_hypothesis(ro, ro, rec, config=CFG, seed=0, code_revision="t")
    out = RN.run_hypothesis(ro, writer, rec, config=CFG, seed=0, code_revision="t")
    assert all(t.status != C.TrialStatus.ERROR for t in out.trials)        # no write was attempted via ro
    n_ro = ro.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='TrialRecord'").fetchone()[0]
    n_w = writer.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='TrialRecord'").fetchone()[0]
    assert (n_ro, n_w) == (0, len(out.trials))


def test_holdout_second_access_is_recorded_and_fails_gate(ro, writer):
    cfg = {**CFG, "holdout_sessions": 30, "evaluate_holdout": True}
    first = RN.run_hypothesis(ro, writer, hyp(), config=cfg, seed=0, code_revision="t")
    assert first.selection.used_holdout and first.metrics["holdout_accesses"] == 1
    assert first.metrics["gate_holdout_accesses"] == 1.0 and first.metrics["holdout_sessions"] > 0
    assert not any(t.used_holdout for t in first.trials[:-1])               # variants never saw the holdout
    second = RN.run_hypothesis(ro, writer, hyp(), config=cfg, seed=0, code_revision="t")
    assert second.selection.used_holdout and second.metrics["holdout_accesses"] == 2
    assert second.metrics["gate_holdout_accesses"] == 0.0
    assert [a["prior"] for a in second.holdout_accesses] == [True, False]
    assert second.selection.split_spec["holdout"]["family_accesses"] == 2
    # without evaluate_holdout the holdout is not touched and not flagged
    third = RN.run_hypothesis(ro, writer, hyp(), config={**cfg, "evaluate_holdout": False}, seed=0, code_revision="t")
    assert not third.selection.used_holdout and "holdout_sessions" not in third.metrics


def test_replay_has_no_lookahead_and_handles_split(ro, monkeypatch):
    cfg = {**RN.DEFAULT_CONFIG, **CFG}
    ctx = RN._Context(ro, expr_from_formula(hyp().formula), cfg)
    p = {**RN.DEFAULT_PARAMS, "top_k": 5}                  # holds FXE across its split on this fixture
    derived = []
    orig = RN.derive_corporate_action_events

    def spy(*args, **kw):
        out = orig(*args, **kw)
        derived.extend(out)
        return out
    monkeypatch.setattr(RN, "derive_corporate_action_events", spy)
    short_end = ctx.calendar[200]
    a = RN.simulate_variant(ctx, p, short_end)
    b = RN.simulate_variant(ctx, p, ctx.calendar[-1])
    common = a.obs[:-1]                                    # last short obs has no next session
    np.testing.assert_array_equal(a.ret.loc[common].to_numpy(), b.ret.loc[common].to_numpy())
    # FXE 2-for-1 split: share adjustment keeps marked equity continuous (no -50% day)
    assert C.LedgerEventType.SHARE_ADJUSTMENT in {e.event_type for e in derived}
    assert np.nanmax(np.abs(b.ret.to_numpy())) < 0.2
    assert b.n_fills > 0
