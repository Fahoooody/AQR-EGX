"""Only tested versions with recorded owner approval reach the frozen daily lane; research cannot promote itself."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.db.store import ReadOnlyStore, Store
from egxlab.ingest.demo import build_demo
from egxlab.research import registry
from tests.evidence_helpers import bound_packet

pytestmark = pytest.mark.invariant

H = dict(family="fam_x", title="t", sources=["s"], rationale="r", universe="u", inputs=["close"],
         formula={"expr": {"op": "ts_log_return", "args": [{"field": "close"}], "window": 20}}, horizon_sessions=20,
         rebalance="20", entry_exit="e", costs="c", constraints="c", benchmark="b", failure_conditions="f", trial_budget=3,
         created_at=datetime(2026, 1, 1, tzinfo=timezone.utc), created_by="owner")
GOOD = {"oos_sessions": 300, "dsr": 0.97, "max_drawdown": 0.1, "net_mean_ci_low": 0.0002, "net_mean_2x_cost": 0.0003}


def _packet(s, metrics, origin=C.Origin.FIXTURE, accesses=()):
    h = C.Hypothesis(hypothesis_id="h1", origin=origin, **H)
    registry.register_hypothesis(s, h)
    spec = pipeline.demo_strategy_spec()
    return registry.build_packet(s, hypothesis=h, strategy_version="fam_x/h1/t1", strategy_spec=spec,
                                 gate_spec=registry.GateSpec(gate_spec_id="g", origin=origin), metrics=metrics,
                                 holdout_accesses=list(accesses), input_hashes={}, origin=origin)


def test_failed_or_missing_metrics_cannot_be_approved(store):
    p = _packet(store, {**GOOD, "dsr": 0.5})
    with pytest.raises(registry.ApprovalRefused, match="deflated_sharpe_prob"):
        registry.approve(store, p.packet_id, approved_by="Owner", statement="I approve this version")
    p2 = _packet(store, {k: v for k, v in GOOD.items() if k != "net_mean_2x_cost"})
    assert not p2.all_passed                         # a missing metric never defaults to pass
    p3 = _packet(store, GOOD, accesses=[{"a": 1}, {"a": 2}])
    assert not p3.all_passed                         # repeated holdout inspection fails the gate


def test_approval_needs_owner_statement_and_writer(store, tmp_path):
    p = bound_packet(store)                          # evidence-binding/1: otherwise refused before the write
    with pytest.raises(registry.ApprovalRefused):
        registry.approve(store, p.packet_id, approved_by="", statement="")
    ro = Store.open_readonly(store.path)
    try:
        with pytest.raises(ReadOnlyStore):
            registry.approve(ro, p.packet_id, approved_by="Owner", statement="I approve this version")
    finally:
        ro.close()


def test_approved_fixture_strategy_reaches_demo_lane_but_never_real(tmp_path):
    for mode in ("demo", "real"):
        st = load_settings(home=tmp_path / mode, mode=mode)
        s = Store.open(st.db_path)
        build_demo(s, sessions=200)
        p = bound_packet(s)
        rec = registry.approve(s, p.packet_id, approved_by="Owner", statement="I approve this version for paper use")
        assert rec.packet_hash == p.digest()
        r = pipeline.run_daily(s, st)
        if mode == "demo":
            # it reaches the demo lane, which refuses to run it: the daily lane does not implement the evaluated strategy
            # exactly (evidence-binding/1, daily-lane/1)
            assert r.report.body["strategy"] is None
            assert r.report.body["strategy_refused"]["strategy_version"] == p.strategy_version
            assert any(f.startswith("STRATEGY_REFUSED") for f in r.report.body["coverage"]["flags"])
        else:
            assert r.report.body["strategy"] is None     # FIXTURE approval invisible in the real lane
        registry.retire(s, rec.approval_id, by="Owner", reason="test", origin=C.Origin.FIXTURE)
        assert registry.active_approval(s, origins={C.Origin.FIXTURE}) is None
        s.close()
