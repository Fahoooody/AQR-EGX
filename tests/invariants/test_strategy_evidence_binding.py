"""Approval evidence must be evidence for the strategy actually proposed (``evidence-binding/1``).

At 9fc87f3 the runner concatenated the test segments of the variant each fold selected, kept only the last fold's
``deployable_params``, and the workflow packaged that last static variant with the stitched metrics. Approval trusted
the packet's caller-supplied ``all_passed``. The daily conversion also dropped ``liq_window``, ``cash_buffer``,
``min_trade_frac`` and ``price_basis``. These tests reproduce that path on synthetic records and check the binding that
replaces it. FIXTURE/DEMO data only; no REAL record, approval or portfolio is touched."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo
from egxlab.research import registry as REG
from egxlab.research import runner as RN
from egxlab.research import strategy_binding as SB
from egxlab.research import workflow
from tests.evidence_helpers import GOOD, bound_packet, hypothesis, selection_trial

pytestmark = pytest.mark.invariant
STATEMENT = "I approve this version for paper use"


def _legacy_packet(s: Store, h: C.Hypothesis, sel: C.TrialRecord) -> REG.PromotionPacket:
    """Exactly what ``evaluate_and_package`` did at 9fc87f3: the last fold's params, the stitched metrics."""
    return REG.build_packet(s, hypothesis=h, strategy_version=f"{h.family}/{h.hypothesis_id}/t{sel.trial_number}",
                            strategy_spec=workflow.strategy_spec_from(h, dict(sel.config["deployable_params"])),
                            gate_spec=REG.GateSpec(gate_spec_id="default", origin=h.origin), metrics=dict(sel.metrics),
                            holdout_accesses=[], input_hashes={"data": sel.data_hash, "config": sel.config_hash,
                                                              "code": sel.code_revision}, origin=h.origin)


def _packet(s: Store, h: C.Hypothesis, sel: C.TrialRecord, spec: dict, version: str) -> REG.PromotionPacket:
    return REG.build_packet(s, hypothesis=h, strategy_version=version, strategy_spec=spec,
                            gate_spec=REG.GateSpec(gate_spec_id="default", origin=h.origin), metrics=dict(sel.metrics),
                            holdout_accesses=[], input_hashes={"data": sel.data_hash, "config": sel.config_hash,
                                                              "code": sel.code_revision}, origin=h.origin)


def test_a_stitched_selection_cannot_approve_the_last_selected_static_variant(store):
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{"top_k": 3}, {"top_k": 5}], selected=[0, 1, 1])
    legacy = _legacy_packet(store, h, sel)
    assert legacy.all_passed and legacy.strategy_spec["top_k"] == 5        # numerical gates pass on stitched metrics
    with pytest.raises(REG.ApprovalRefused, match="LEGACY_EVIDENCE_UNBOUND"):
        REG.approve(store, legacy.packet_id, approved_by="Owner", statement=STATEMENT)
    packet, binding = workflow.package_selection(store, h, sel, holdout_accesses=[])
    assert binding.evaluation_unit == "STITCHED_SELECTION_DIAGNOSTIC" and not binding.approvable
    assert binding.fold_selections == [0, 1, 1] and packet.all_passed
    with pytest.raises(REG.ApprovalRefused, match="EVALUATION_UNIT_NOT_APPROVABLE"):
        REG.approve(store, packet.packet_id, approved_by="Owner", statement=STATEMENT)
    assert not store.query(REG.ApprovalRecord)


def test_several_candidates_selected_identically_are_still_a_selection_not_a_fixed_candidate(store):
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{"top_k": 3}, {"top_k": 5}], selected=[1, 1, 1])
    _, binding = workflow.package_selection(store, h, sel, holdout_accesses=[])
    assert binding.evaluation_unit == "STITCHED_SELECTION_DIAGNOSTIC" and not binding.approvable


def test_an_adaptive_policy_has_no_supported_evidence_or_daily_lane(store):
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{"top_k": 3}], selected=[0, 0])
    _, binding = workflow.package_selection(store, h, sel, holdout_accesses=[])
    problems = SB.unit_problems("ADAPTIVE_POLICY")
    assert problems and problems[0].startswith("EVALUATION_UNIT_NOT_APPROVABLE: ADAPTIVE_POLICY")
    assert binding.evaluation_unit == "FIXED_CANDIDATE" and SB.unit_problems(binding.evaluation_unit) == []


def test_caller_supplied_metrics_cannot_pass_approval(store):
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0], metrics={"dsr": 0.5})   # fails on its evidence
    binding = SB.bind_selection(store, h, sel)
    forged = REG.build_packet(store, hypothesis=h, strategy_version="fam_x/h1/forged", strategy_spec=SB.strategy_spec(h, binding),
                              gate_spec=REG.GateSpec(gate_spec_id="default", origin=h.origin), metrics=dict(GOOD),
                              holdout_accesses=[], input_hashes={"data": sel.data_hash, "config": sel.config_hash,
                                                                 "code": sel.code_revision}, origin=h.origin)
    assert forged.all_passed                                       # the caller's numbers pass every threshold
    with pytest.raises(REG.ApprovalRefused, match="METRICS_DO_NOT_MATCH_EVIDENCE"):
        REG.approve(store, forged.packet_id, approved_by="Owner", statement=STATEMENT)


def test_a_spec_that_differs_from_the_evaluated_candidate_is_refused(store):
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{"top_k": 3}], selected=[0, 0, 0])
    binding = SB.bind_selection(store, h, sel)
    spec = SB.strategy_spec(h, binding)
    changes = ({"top_k": 5}, {"params": {**spec["params"], "cash_buffer": 0.5}},
               {"execution": {**spec["execution"], "cost_profile": "broker-schedule"}})
    for i, change in enumerate(changes):
        p = _packet(store, h, sel, {**spec, **change}, f"fam_x/h1/changed{i}")
        with pytest.raises(REG.ApprovalRefused, match="STRATEGY_SPEC_MISMATCH"):
            REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_a_binding_whose_trial_no_longer_matches_is_refused(store):
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0])
    good = SB.bind_selection(store, h, sel)
    bad = good.model_copy(update={"binding_id": "evb_tampered", "selection_trial_hash": "0" * 64})
    with store.tx():
        store.put(bad, id_field="binding_id")
    p = _packet(store, h, sel, {**SB.strategy_spec(h, good), "evidence_binding_id": "evb_tampered"}, "fam_x/h1/tampered")
    with pytest.raises(REG.ApprovalRefused, match="SELECTION_TRIAL_CHANGED"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_a_legacy_unbound_packet_is_refused_and_keeps_its_hash(store):
    h = hypothesis()
    REG.register_hypothesis(store, h)
    p = REG.build_packet(store, hypothesis=h, strategy_version="fam_x/h1/t1", strategy_spec=pipeline.demo_strategy_spec(),
                         gate_spec=REG.GateSpec(gate_spec_id="g", origin=h.origin), metrics=dict(GOOD),
                         holdout_accesses=[], input_hashes={}, origin=h.origin)
    stored = store.conn.execute("SELECT payload_hash FROM docs WHERE kind='PromotionPacket' AND id=?", (p.packet_id,)).fetchone()[0]
    with pytest.raises(REG.ApprovalRefused, match="LEGACY_EVIDENCE_UNBOUND"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)
    assert store.get(REG.PromotionPacket, p.packet_id).digest() == stored == p.digest()
    assert not store.query(REG.ApprovalRecord)


def test_matching_fixed_candidate_evidence_passes_without_bypassing_gates(store):
    p = bound_packet(store)
    assert SB.verify_for_approval(store, p) == []
    rec = REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)
    assert rec.origin == C.Origin.FIXTURE and rec.strategy_spec["evidence_binding_id"]
    failing = bound_packet(store, hypothesis("h2", family="fam_y"), metrics={"dsr": 0.5})
    with pytest.raises(REG.ApprovalRefused, match="deflated_sharpe_prob"):
        REG.approve(store, failing.packet_id, approved_by="Owner", statement=STATEMENT)


def test_the_daily_conversion_is_lossless_and_differing_daily_behaviour_is_listed(store):
    p = bound_packet(store, params={"price_basis": "close", "rebalance": 5})
    spec = p.strategy_spec
    assert set(RN.DEFAULT_PARAMS) <= set(spec["params"])       # nothing silently discarded
    assert spec["params"]["price_basis"] == "close" and spec["params"]["cash_buffer"] == RN.DEFAULT_PARAMS["cash_buffer"]
    sup = SB.daily_lane_support(spec)
    codes = {d.split(":", 1)[0] for d in sup["differences"]}
    assert not sup["supported"] and {"LIQUIDITY_FILTER", "SIZING", "REBALANCE", "PRICE_BASIS"} <= codes


def test_the_daily_lane_refuses_an_approved_strategy_it_cannot_run_as_evaluated_and_real_never_sees_fixture(tmp_path):
    for mode in ("demo", "real"):
        st = load_settings(home=tmp_path / mode, mode=mode)
        with Store.open(st.db_path) as s:
            build_demo(s, sessions=200)
            p = bound_packet(s)
            REG.approve(s, p.packet_id, approved_by="Owner", statement=STATEMENT)
            r = pipeline.run_daily(s, st)
            flags = r.report.body["coverage"]["flags"]
            if mode == "demo":
                # named only as refused, with its reasons; not reported as the strategy in use (review M9)
                assert r.report.body["strategy"] is None
                assert r.report.body["strategy_refused"]["strategy_version"] == p.strategy_version
                assert any(f.startswith("STRATEGY_REFUSED: DAILY_LANE_UNSUPPORTED") for f in flags)
                assert r.report.body["proposal"] is None and r.report.body["paper"] is None
            else:
                assert r.report.body["strategy"] is None              # FIXTURE approval invisible in the real lane


def test_an_unbound_fixture_approval_is_refused_at_daily_use_but_the_labelled_demo_demonstration_still_runs(tmp_path):
    st = load_settings(home=tmp_path / "demo", mode="demo")
    with Store.open(st.db_path) as s:
        build_demo(s, sessions=200)
        legacy = REG.ApprovalRecord(approval_id="apr_legacy_fixture", packet_id="pkt_legacy", packet_hash="n/a",
                                    strategy_version="legacy/v1", strategy_spec=pipeline.demo_strategy_spec(),
                                    approved_by="Owner", statement="approved before evidence binding",
                                    approved_at=datetime(2024, 1, 2, tzinfo=timezone.utc), origin=C.Origin.FIXTURE)
        with s.tx():
            s.put(legacy, id_field="approval_id")
        r = pipeline.run_daily(s, st)
        assert any(f.startswith("STRATEGY_REFUSED: LEGACY_EVIDENCE_UNBOUND") for f in r.report.body["coverage"]["flags"])
    st2 = load_settings(home=tmp_path / "demo2", mode="demo")
    with Store.open(st2.db_path) as s:
        build_demo(s, sessions=200)
        pipeline.register_demo_strategy(s)
        r = pipeline.run_daily(s, st2)
        assert not any(f.startswith("STRATEGY_REFUSED") for f in r.report.body["coverage"]["flags"])
        assert r.report.body["strategy"] == "DEMO-unvalidated momentum v1"


def test_bindings_are_idempotent_and_survive_reopen(store):
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0])
    a = SB.bind_selection(store, h, sel)
    b = SB.bind_selection(store, h, sel)
    assert a == b and len(store.query(SB.EvidenceBinding)) == 1 and a.version == SB.BINDING_VERSION
    packet, binding = workflow.package_selection(store, h, sel, holdout_accesses=[])
    again, _ = workflow.package_selection(store, h, sel, holdout_accesses=[])
    assert again.packet_id == packet.packet_id
    workflow.record_selection_status(store, h, packet, binding)
    h0 = store.conn.execute("SELECT payload_hash FROM docs WHERE kind='EvidenceBinding' AND id=?", (a.binding_id,)).fetchone()
    path = store.path
    store.close()
    with Store.open(path) as s2:
        assert SB.verify_for_approval(s2, s2.get(REG.PromotionPacket, packet.packet_id)) == []
        assert s2.conn.execute("SELECT payload_hash FROM docs WHERE kind='EvidenceBinding' AND id=?", (a.binding_id,)).fetchone() == h0


def test_the_real_runner_output_is_classified_by_its_candidate_set(tmp_path):
    """The binding reads the runner's own selection trial: a multi-variant grid is a stitched selection diagnostic, its
    deployable params are the last fold's choice, and the workflow keeps it out of approval."""
    with Store.open(tmp_path / "d.sqlite") as s:
        build_demo(s, sessions=200)
        h = hypothesis(origin=C.Origin.DEMO)
        REG.register_hypothesis(s, h)
        cfg = {"origin": "DEMO", "knowledge": "available", "allow_rule_origins": ["FIXTURE", "DEMO"], "n_folds": 3,
               "min_train": 60, "n_boot": 50, "grid": [{"top_k": 2}, {"top_k": 4}]}
        out, packet = workflow.evaluate_and_package(s, s, h, config=cfg, seed=1, code_revision="test")
        folds = out.selection.split_spec["folds"]
        assert out.selection.config["deployable_params"] == out.selection.config["variants"][folds[-1]["selected_variant"]]
        b = s.get(SB.EvidenceBinding, packet.strategy_spec["evidence_binding_id"])
        assert b.evaluation_unit == "STITCHED_SELECTION_DIAGNOSTIC" and not b.approvable
        assert REG.hypothesis_status(s, h.hypothesis_id) in (C.HypothesisStatus.RESEARCH_CANDIDATE, C.HypothesisStatus.REJECTED)


# ------------------------------------------------------------------ independent review of the controls (2026-10-08)
def _bound_spec_packet(s, h, sel, *, gate_spec=None, hyp=None):
    binding = SB.bind_selection(s, h, sel)
    p = REG.build_packet(s, hypothesis=hyp or h, strategy_version=f"{h.family}/{h.hypothesis_id}/x{sel.trial_number}",
                         strategy_spec=SB.strategy_spec(h, binding),
                         gate_spec=gate_spec or REG.GateSpec(gate_spec_id="default", origin=h.origin),
                         metrics=dict(sel.metrics), holdout_accesses=[],
                         input_hashes={"data": sel.data_hash, "config": sel.config_hash, "code": sel.code_revision},
                         origin=h.origin)
    workflow.record_selection_status(s, hyp or h, p, binding)
    REG.set_status(s, h.hypothesis_id, C.HypothesisStatus.PROMOTION_CANDIDATE, "test", "isolate the gate check", h.origin)
    return p


def test_a_relaxed_gate_spec_cannot_approve_failing_stored_metrics(store):
    """H1: gates were recomputed with the packet's own (caller-chosen) spec, so a lax spec named 'default' approved a
    selection whose stored metrics fail the governance thresholds (the trial itself SUCCEEDED under the lax spec)."""
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0], metrics={"dsr": 0.5, "oos_sessions": 50.0},
                          status=C.TrialStatus.SUCCEEDED)
    lax = REG.GateSpec(gate_spec_id="default", origin=h.origin, min_oos_sessions=10, min_dsr=0.1)
    p = _bound_spec_packet(store, h, sel, gate_spec=lax)
    assert p.all_passed
    with pytest.raises(REG.ApprovalRefused, match="GATE_SPEC_RELAXED"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_a_dsr_without_a_trial_spread_or_without_the_runners_search_accounting_is_refused(store):
    """M6: the D1 guard was not re-checked at approval, and a hand-written trial without the runner's search accounting
    passed. (A writer can still forge records; the binding is not a signature, see the module docstring.)"""
    no_spread = bound_packet(store, hypothesis("h6", family="fam_6"),
                             metrics={"n_trial_sharpes": 1.0, "var_trial_sharpes_unavailable": 1.0})
    with pytest.raises(REG.ApprovalRefused, match="DSR_WITHOUT_TRIAL_SPREAD"):
        REG.approve(store, no_spread.packet_id, approved_by="Owner", statement=STATEMENT)
    h7 = hypothesis("h7", family="fam_7")
    sel = selection_trial(store, h7, variants=[{}], selected=[0, 0, 0], drop_metrics=("n_trials_family",))
    p = _bound_spec_packet(store, h7, sel)
    with pytest.raises(REG.ApprovalRefused, match="SELECTION_METRICS_INCOMPLETE"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)
    h8 = hypothesis("h8", family="fam_8")
    sel = selection_trial(store, h8, variants=[{}], selected=[0, 0, 0], metrics={"n_trials_family": 1.0})
    p = _bound_spec_packet(store, h8, sel)
    with pytest.raises(REG.ApprovalRefused, match="SEARCH_COUNT_MISMATCH"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_approval_needs_the_hypothesis_to_be_a_promotion_candidate(store):
    """M7: a hypothesis marked RESEARCH_CANDIDATE ('not approvable as is') was approved through a packet."""
    p = bound_packet(store)
    REG.set_status(store, p.hypothesis_id, C.HypothesisStatus.RESEARCH_CANDIDATE, "Exploratory loop",
                   "passed checks on adaptively reused validation data; not approvable as is", C.Origin.FIXTURE)
    with pytest.raises(REG.ApprovalRefused, match="HYPOTHESIS_NOT_PROMOTION_CANDIDATE"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_a_relabelled_family_cannot_hide_failed_trials(store):
    """M8: a packet built from a relabelled Hypothesis carried another family and none of the failed trials."""
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0])
    p = _bound_spec_packet(store, h, sel, hyp=h.model_copy(update={"family": "fam_empty"}))
    assert p.family == "fam_empty" and p.n_trials_family == 0
    with pytest.raises(REG.ApprovalRefused, match="FAMILY_MISMATCH"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_only_the_labelled_demo_demonstration_runs_without_bound_evidence(tmp_path):
    """L5: any unbound DEMO approval ran in demo mode, not only the labelled interface demonstration."""
    st = load_settings(home=tmp_path / "demo", mode="demo")
    with Store.open(st.db_path) as s:
        build_demo(s, sessions=200)
        other = REG.ApprovalRecord(approval_id="apr_other_demo", packet_id="pkt_other", packet_hash="n/a",
                                   strategy_version="other/v1", strategy_spec=pipeline.demo_strategy_spec(),
                                   approved_by="Owner", statement="a DEMO approval that is not the demonstration",
                                   approved_at=datetime(2024, 1, 2, tzinfo=timezone.utc), origin=C.Origin.DEMO)
        with s.tx():
            s.put(other, id_field="approval_id")
        r = pipeline.run_daily(s, st)
        assert any(f.startswith("STRATEGY_REFUSED: LEGACY_EVIDENCE_UNBOUND") for f in r.report.body["coverage"]["flags"])


def test_owner_facing_status_does_not_offer_or_name_a_refused_strategy(tmp_path):
    """M9: the API offered a stitched packet as approvable, the approve response promised daily use, and a refused
    strategy was still named in the report, its summary and the current strategy."""
    from egxlab.api import status as STATUS
    from egxlab.api.service import ReadService as Service

    st = load_settings(home=tmp_path / "demo", mode="demo")
    with Store.open(st.db_path) as s:
        build_demo(s, sessions=200)
        h = hypothesis(origin=C.Origin.DEMO)
        sel = selection_trial(s, h, variants=[{"top_k": 3}, {"top_k": 5}], selected=[0, 1, 1])
        stitched, binding = workflow.package_selection(s, h, sel, holdout_accesses=[])
        assert workflow.record_selection_status(s, h, stitched, binding) == C.HypothesisStatus.RESEARCH_CANDIDATE
        good = bound_packet(s, hypothesis("h_ok", origin=C.Origin.DEMO, family="fam_ok"))
        REG.approve(s, good.packet_id, approved_by="Owner", statement=STATEMENT)
        r = pipeline.run_daily(s, st)
    body = r.report.body
    assert body["strategy"] is None and body["strategy_refused"]["strategy_version"] == good.strategy_version
    assert "refused" in r.report.body.get("summary", "") or "refused" in pipeline._template_summary(body)
    rows = {p.packet_id: p for p in STATUS.research(Service(st)).data.packets}
    assert not rows[stitched.packet_id].approvable and "EVALUATION_UNIT_NOT_APPROVABLE" in rows[stitched.packet_id].approvable_reason
    assert STATUS.research(Service(st)).data.current_strategy is None


# ------------------------------------------------------------------ independent audit of df22f11 (F5)
from datetime import date  # noqa: E402

from egxlab.research import provenance as PV  # noqa: E402

CLEAN_PRV = dict(idea_source="OWNER", hypothesis_ai="NONE", features_ai="NONE", parameters_ai="NONE",
                 models=[PV.ModelUse(provider="anthropic", model="claude (coding assistant)", roles=["software"])],
                 software_assistance=["generic replay and test code only"], known_exposures=[], exposures_complete=True,
                 evidence_refs=["owner research note"], statement="owner idea and parameters", recorded_by="Owner")


def _real_packet(s, hid="h_real", **prv):
    h = hypothesis(hid, origin=C.Origin.REAL, family=f"fam_{hid}")
    if prv is not None and prv.get("record", True):
        PV.record(s, subject_kind="hypothesis", subject_id=hid, origin=C.Origin.REAL,
                  recorded_at=datetime(2026, 10, 8, tzinfo=timezone.utc), **{**CLEAN_PRV, **prv.get("fields", {})})
    sel = selection_trial(s, h, variants=[{}], selected=[0, 0, 0])
    packet, binding = workflow.package_selection(s, h, sel, holdout_accesses=[])
    status = workflow.record_selection_status(s, h, packet, binding)
    return h, packet, status


def test_a_real_candidate_with_clean_selection_provenance_qualifies(store):
    """F5 positive case (synthetic REAL-origin records in an isolated store; no real approval): owner idea, coding help
    only, documented evidence for the evaluation window -> promotion candidate and approvable."""
    h, p, status = _real_packet(store)
    assert p.strategy_spec["confirmation"]["status"] == "ESTABLISHED" and status == C.HypothesisStatus.PROMOTION_CANDIDATE
    assert REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT).origin == C.Origin.REAL


def test_a_real_candidate_without_selection_provenance_stays_research_only(store):
    """F5: a numerically passing, bound REAL fixed candidate with no provenance was PROMOTION_CANDIDATE and APPROVED."""
    h, p, status = _real_packet(store, record=False)
    assert status == C.HypothesisStatus.RESEARCH_CANDIDATE
    REG.set_status(store, h.hypothesis_id, C.HypothesisStatus.PROMOTION_CANDIDATE, "test", "bypass the status check", h.origin)
    with pytest.raises(REG.ApprovalRefused, match="CONFIRMATION_NOT_ESTABLISHED"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_an_exposed_selection_cannot_be_approved(store):
    h, p, status = _real_packet(store, fields={"known_exposures": [
        PV.OutcomeExposure(who="owner", start=date(2020, 6, 1), end=date(2020, 6, 30), description="saw these returns")]})
    assert status == C.HypothesisStatus.RESEARCH_CANDIDATE and p.strategy_spec["confirmation"]["status"] == "EXPOSED"
    REG.set_status(store, h.hypothesis_id, C.HypothesisStatus.PROMOTION_CANDIDATE, "test", "bypass the status check", h.origin)
    with pytest.raises(REG.ApprovalRefused, match="CONFIRMATION_NOT_ESTABLISHED"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_a_mismatched_confirmation_subject_or_window_is_refused(store):
    h, p, _ = _real_packet(store)
    sel = store.get(C.TrialRecord, store.get(SB.EvidenceBinding, p.strategy_spec["evidence_binding_id"]).selection_trial_id)
    forged_spec = {**p.strategy_spec, "confirmation": {**p.strategy_spec["confirmation"], "window": ["2021-01-01", "2021-12-31"]}}
    q = _packet(store, h, sel, forged_spec, "fam_h_real/h_real/forged")
    with pytest.raises(REG.ApprovalRefused, match="CONFIRMATION_MISMATCH"):
        REG.approve(store, q.packet_id, approved_by="Owner", statement=STATEMENT)


def test_provenance_recorded_after_packaging_is_rechecked_and_can_repromote(store):
    h, p, status = _real_packet(store, record=False)
    assert status == C.HypothesisStatus.RESEARCH_CANDIDATE
    with pytest.raises(ValueError, match="CONFIRMATION_NOT_ESTABLISHED"):     # nothing recorded yet: re-promotion refuses
        workflow.repromote(store, p.packet_id, by="Owner")
    assert REG.hypothesis_status(store, h.hypothesis_id) == C.HypothesisStatus.RESEARCH_CANDIDATE
    PV.record(store, subject_kind="hypothesis", subject_id=h.hypothesis_id, origin=C.Origin.REAL,
              recorded_at=datetime(2026, 10, 9, tzinfo=timezone.utc), **CLEAN_PRV)
    assert workflow.repromote(store, p.packet_id, by="Owner") == C.HypothesisStatus.PROMOTION_CANDIDATE
    assert REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_repromotion_needs_a_research_candidate_and_the_latest_family_evidence(store):
    """Review H1: repromote ignored the current status and later trials, so a REJECTED or RETIRED hypothesis, or a packet
    whose search accounting a later family trial has outdated, could be promoted and approved again."""
    h, p, _ = _real_packet(store, record=False)
    PV.record(store, subject_kind="hypothesis", subject_id=h.hypothesis_id, origin=C.Origin.REAL,
              recorded_at=datetime(2026, 10, 9, tzinfo=timezone.utc), **CLEAN_PRV)
    for st in (C.HypothesisStatus.REJECTED, C.HypothesisStatus.RETIRED):
        REG.set_status(store, h.hypothesis_id, st, "Quant Evaluator", "later evidence", h.origin)
        with pytest.raises(ValueError, match=st.value):
            workflow.repromote(store, p.packet_id, by="Owner")
        assert REG.hypothesis_status(store, h.hypothesis_id) == st
        with pytest.raises(REG.ApprovalRefused):
            REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)
    REG.set_status(store, h.hypothesis_id, C.HypothesisStatus.RESEARCH_CANDIDATE, "Quant Evaluator", "re-evaluated", h.origin)
    selection_trial(store, h, variants=[{}], selected=[0, 0, 0], prior_variants=0)     # a later trial of the family
    with pytest.raises(ValueError, match="later trial"):
        workflow.repromote(store, p.packet_id, by="Owner")
    assert REG.hypothesis_status(store, h.hypothesis_id) == C.HypothesisStatus.RESEARCH_CANDIDATE


# ------------------------------------------------------------------ independent audit of df22f11 (F6)
def test_the_runner_labels_only_a_true_2x_stress_as_the_2x_cost_metric(tmp_path):
    """F6 (actual runner, DEMO prices, FIXTURE rules): cost_stress=0.5 was replayed at half the fees, recorded as
    net_mean_2x_cost and passed the gate. Now any other multiplier is recorded under its own name and the 2x gate fails."""
    with Store.open(tmp_path / "d.sqlite") as s:
        build_demo(s, sessions=200)
        h = hypothesis(origin=C.Origin.DEMO)
        REG.register_hypothesis(s, h)
        REG.set_status(s, h.hypothesis_id, C.HypothesisStatus.FROZEN, "test", "", h.origin)
        base = {"origin": "DEMO", "knowledge": "available", "allow_rule_origins": ["FIXTURE", "DEMO"], "n_folds": 3,
                "min_train": 60, "n_boot": 50, "grid": [{"top_k": 3}]}
        half = RN.run_hypothesis(s, s, h, config={**base, "cost_stress": 0.5}, seed=1, code_revision="t").selection.metrics
        assert half["cost_stress_multiplier"] == 0.5 and half.get("net_mean_2x_cost") is None
        assert half["net_mean_cost_stress"] is not None and half["gate_net_mean_2x_cost"] == 0.0
        full = RN.run_hypothesis(s, s, h, config={**base, "cost_stress": 2.0}, seed=1, code_revision="t").selection.metrics
        assert full["cost_stress_multiplier"] == 2.0 and full["net_mean_2x_cost"] == full["net_mean_cost_stress"]


@pytest.mark.parametrize("cfg_mult,metric_mult", [(0.5, 0.5), (2.0, 0.5), (0.5, 2.0), (2.0, None)])
def test_approval_checks_the_stored_stress_configuration_and_measured_multiplier(store, cfg_mult, metric_mult):
    """F6 (packet API): a selection whose stored configuration or measured multiplier is not the required 2x is refused,
    even when a positive net_mean_2x_cost is present; legacy evidence without the multiplier is withheld."""
    h = hypothesis(f"h_cs_{cfg_mult}_{metric_mult}", family=f"fam_cs_{cfg_mult}_{metric_mult}")
    m = {"cost_stress_multiplier": metric_mult} if metric_mult is not None else {}
    drop = ("cost_stress_multiplier",) if metric_mult is None else ()
    sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0], metrics=m, run={"cost_stress": cfg_mult},
                          drop_metrics=drop, status=C.TrialStatus.SUCCEEDED)
    p = _bound_spec_packet(store, h, sel)
    # refused at the packet's own 2x gate (a recorded multiplier other than 2x fails it) or at the binding check
    with pytest.raises(REG.ApprovalRefused, match="COST_STRESS_POLICY_MISMATCH|net_mean_2x_cost"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)
    assert any(x.startswith("COST_STRESS_POLICY_MISMATCH") for x in SB.verify_for_approval(store, p))


def test_the_2x_cost_gate_fails_for_a_metric_measured_at_another_multiplier():
    """F6 (gate): the gate itself, not only the runner, refuses a net_mean_2x_cost measured at another multiplier."""
    spec = REG.GateSpec(gate_spec_id="default", origin=C.Origin.FIXTURE)

    def gate(m):
        return next(g for g in REG.evaluate_gates(spec, m, 0) if g.name == "net_mean_2x_cost")

    assert gate(dict(GOOD)).passed
    half = gate({**GOOD, "cost_stress_multiplier": 0.5})
    assert not half.passed and "0.5" in half.note


# ------------------------------------------------------------------ independent audit of df22f11 (F7)
def _forge_selection(s, sel, **cfg):
    """A selection trial record whose declared candidate differs from the variant trials it cites."""
    n = REG.next_trial_number(s, sel.family)
    c = {**sel.config, **cfg}
    t = sel.model_copy(update={"trial_id": f"tr_forged_{n}", "trial_number": n, "config": c,
                               "config_hash": C.content_hash(c), "metrics": {**sel.metrics, "n_trials_family": float(n),
                                                                              "n_trials_search": float(n)}})
    REG.record_trial(s, t)
    return t


def test_a_selection_naming_a_candidate_absent_from_its_variant_trials_is_refused(store):
    """F7: stored variant trials used top_k 9 and 3; a selection declaring only top_k=87 was bound and approved."""
    h = hypothesis()
    sel = selection_trial(store, h, variants=[{"top_k": 3}], selected=[0, 0, 0])
    p87 = {**sel.config["variants"][0], "top_k": 87}
    forged = _forge_selection(store, sel, variants=[p87], deployable_params=p87)
    b = SB.bind_selection(store, h, forged)                   # the binding itself blocks, independently of approval
    assert not b.approvable and any(x.startswith("SUPPORTING_TRIAL_MISMATCH") for x in b.blocking)
    p = _bound_spec_packet(store, h, forged)
    with pytest.raises(REG.ApprovalRefused, match="SUPPORTING_TRIAL_MISMATCH"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_an_errored_or_unrecorded_supporting_trial_cannot_authorize_a_fixed_candidate(store):
    h = hypothesis("h_err", family="fam_err")
    sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0], variant_status=C.TrialStatus.ERROR,
                          status=C.TrialStatus.SUCCEEDED)
    with pytest.raises(REG.ApprovalRefused, match="SUPPORTING_TRIAL_NOT_SUCCEEDED"):
        REG.approve(store, _bound_spec_packet(store, h, sel).packet_id, approved_by="Owner", statement=STATEMENT)
    h2 = hypothesis("h_legacy_sel", family="fam_legacy_sel")
    sel2 = selection_trial(store, h2, variants=[{}], selected=[0, 0, 0], record_members=False)
    with pytest.raises(REG.ApprovalRefused, match="SUPPORTING_TRIALS_UNRECORDED"):
        REG.approve(store, _bound_spec_packet(store, h2, sel2).packet_id, approved_by="Owner", statement=STATEMENT)


def test_the_runner_records_this_runs_exact_variant_trials(tmp_path):
    with Store.open(tmp_path / "d.sqlite") as s:
        build_demo(s, sessions=200)
        h = hypothesis(origin=C.Origin.DEMO)
        REG.register_hypothesis(s, h)
        REG.set_status(s, h.hypothesis_id, C.HypothesisStatus.FROZEN, "test", "", h.origin)
        cfg = {"origin": "DEMO", "knowledge": "available", "allow_rule_origins": ["FIXTURE", "DEMO"], "n_folds": 3,
               "min_train": 60, "n_boot": 50, "grid": [{"top_k": 3}]}
        RN.run_hypothesis(s, s, h, config=cfg, seed=1, code_revision="t")                     # an earlier run
        out = RN.run_hypothesis(s, s, h, config=cfg, seed=2, code_revision="t")
        ids = out.selection.config["variant_trial_ids"]
        variants = [t for t in out.trials if t.config.get("stage") == "variant"]
        assert ids == [t.trial_id for t in variants] and len(ids) == 1             # this run only, not the earlier one
        assert SB.supporting_trial_problems(s, out.selection) == []
        # R3: the evaluation context the bar hash does not cover is bound by content, identically for every trial of a run
        manifests = [t.config.get("context_manifest") for t in out.trials]
        assert manifests[0]["version"] == "context-manifest/1" and {"rules_sha256", "universe_source_sha256"} <= set(manifests[0])
        assert all(m == manifests[0] for m in manifests)


# ------------------------------------------------------------------ independent audit of d31b812 (R1-R4)
def _later_family_trial(s, packet, tag):
    """Record one more trial in the packet's family (a copy of its supporting variant), leaving the packet untouched."""
    sel = s.get(C.TrialRecord, s.get(SB.EvidenceBinding, packet.strategy_spec["evidence_binding_id"]).selection_trial_id)
    old = s.get(C.TrialRecord, sel.config["variant_trial_ids"][0])
    later = old.model_copy(update={"trial_id": f"tr_later_{tag}", "trial_number": REG.next_trial_number(s, sel.family)})
    REG.record_trial(s, later)
    return later


def test_a_later_family_trial_stales_an_old_packet_on_every_route_and_a_fresh_one_qualifies(store):
    """R1: the later-trial rule lived only in repromote; direct approval granted a trial-3 packet after trial 4 while the
    shared verification reported nothing. It is now one shared check (search-freshness/1) for every route."""
    h, p, status = _real_packet(store, "h_fresh")
    b = store.get(SB.EvidenceBinding, p.strategy_spec["evidence_binding_id"])
    assert status == C.HypothesisStatus.PROMOTION_CANDIDATE and SB.verify_for_approval(store, p) == []
    _later_family_trial(store, p, "one")
    assert any(x.startswith("SEARCH_STALE") for x in SB.verify_for_approval(store, p))
    with pytest.raises(REG.ApprovalRefused, match="SEARCH_STALE"):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)
    REG.set_status(store, h.hypothesis_id, C.HypothesisStatus.EVALUATING, "Quant Evaluator", "re-evaluation", h.origin)
    with pytest.raises(ValueError, match="SEARCH_STALE"):                        # even while an evaluation is open
        workflow.record_selection_status(store, h, p, b)
    assert store.get(REG.PromotionPacket, p.packet_id) is not None                # the old packet stays as a record
    # a fresh evaluation of the same hypothesis qualifies
    REG.set_status(store, h.hypothesis_id, C.HypothesisStatus.EVALUATING, "Quant Evaluator", "re-evaluation", h.origin)
    sel2 = selection_trial(store, h, variants=[{}], selected=[0, 0, 0], prior_variants=0)
    p2, b2 = workflow.package_selection(store, h, sel2, holdout_accesses=[])
    assert workflow.record_selection_status(store, h, p2, b2) == C.HypothesisStatus.PROMOTION_CANDIDATE
    assert SB.verify_for_approval(store, p2) == []
    approval = REG.approve(store, p2.packet_id, approved_by="Owner", statement=STATEMENT)
    # an approval in force is re-verified at each daily use: later research in its family makes it stale as well
    _later_family_trial(store, p2, "two")
    assert any(x.startswith("SEARCH_STALE") for x in SB.daily_use_problems(store, approval, mode="real",
                                                                            cost_profile="owner-flat-egp2"))


def test_an_old_packet_cannot_revive_a_decided_hypothesis(store):
    """R2: record_selection_status appended PROMOTION_CANDIDATE to a RETIRED hypothesis from its old packet, after which
    approval succeeded. A result is recorded only for its own current evaluation."""
    for st in (C.HypothesisStatus.RETIRED, C.HypothesisStatus.REJECTED, C.HypothesisStatus.APPROVED,
               C.HypothesisStatus.RESEARCH_CANDIDATE, C.HypothesisStatus.PROMOTION_CANDIDATE):
        h, p, _ = _real_packet(store, f"h_rev_{st.value.lower()}")
        b = store.get(SB.EvidenceBinding, p.strategy_spec["evidence_binding_id"])
        REG.set_status(store, h.hypothesis_id, st, "Owner", "decided", h.origin)
        with pytest.raises(ValueError, match=st.value):
            workflow.record_selection_status(store, h, p, b)
        assert REG.hypothesis_status(store, h.hypothesis_id) == st
        if st != C.HypothesisStatus.PROMOTION_CANDIDATE:
            with pytest.raises(REG.ApprovalRefused):
                REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)
    # even a result stored after the decision cannot close a decided hypothesis without a requeue (the status rule itself)
    h3, _, _ = _real_packet(store, "h_rev_new")
    REG.set_status(store, h3.hypothesis_id, C.HypothesisStatus.RETIRED, "Owner", "withdrawn", h3.origin)
    sel3 = selection_trial(store, h3, variants=[{}], selected=[0, 0, 0], prior_variants=0)
    p3, b3 = workflow.package_selection(store, h3, sel3, holdout_accesses=[])
    with pytest.raises(ValueError, match="RETIRED"):
        workflow.record_selection_status(store, h3, p3, b3)
    # a packet recorded against another hypothesis, or with another binding, is not this evaluation's result
    h1, p1, _ = _real_packet(store, "h_own_a")
    h2 = hypothesis("h_own_b", origin=C.Origin.REAL, family="fam_h_own_b")
    REG.register_hypothesis(store, h2)
    b1 = store.get(SB.EvidenceBinding, p1.strategy_spec["evidence_binding_id"])
    REG.set_status(store, h1.hypothesis_id, C.HypothesisStatus.EVALUATING, "Quant Evaluator", "re-run", h1.origin)
    with pytest.raises(ValueError, match="not this hypothesis"):
        workflow.record_selection_status(store, h2, p1, b1)
    other = SB.bind_selection(store, h1, selection_trial(store, h1, variants=[{}], selected=[0, 0, 0], prior_variants=0))
    with pytest.raises(ValueError, match="not to binding"):
        workflow.record_selection_status(store, h1, p1, other)
    # an evaluation in progress cannot record an older result: the newer trials make it stale
    with pytest.raises(ValueError, match="SEARCH_STALE"):
        workflow.record_selection_status(store, h1, p1, b1)
    assert REG.hypothesis_status(store, h1.hypothesis_id) == C.HypothesisStatus.EVALUATING


def test_a_failed_requeued_evaluation_cannot_be_closed_by_the_old_packet(store):
    """Review F1: a requeued run that failed before any trial left the hypothesis EVALUATING while its old packet was still
    fresh, so record_selection_status promoted it and approval succeeded. A result must come from the open evaluation."""
    h, p, _ = _real_packet(store, "h_failed_requeue")
    b = store.get(SB.EvidenceBinding, p.strategy_spec["evidence_binding_id"])
    REG.set_status(store, h.hypothesis_id, C.HypothesisStatus.RETIRED, "Owner", "withdrawn", h.origin)
    with pytest.raises(Exception):                                           # an unknown cost profile, before any trial
        workflow.evaluate_and_package(store, store, h, config={"origin": "REAL", "cost_profile": "typo-profile"}, seed=1,
                                      code_revision="t", requeue_reason="try again")
    assert REG.hypothesis_status(store, h.hypothesis_id) == C.HypothesisStatus.EVALUATING and SB.freshness_problems(
        store, store.get(C.TrialRecord, b.selection_trial_id)) == []
    with pytest.raises(ValueError, match="before the evaluation now open"):
        workflow.record_selection_status(store, h, p, b)
    with pytest.raises(REG.ApprovalRefused):
        REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)


def test_an_approval_decides_a_hypothesis_for_requeue(store):
    """Review F2: approve and retire write approval records, not hypothesis statuses, so an approved strategy's hypothesis
    could be re-run without a requeue. An approval in force (or retired) now counts as decided."""
    h, p, _ = _real_packet(store, "h_approved")
    approval = REG.approve(store, p.packet_id, approved_by="Owner", statement=STATEMENT)
    assert REG.hypothesis_status(store, h.hypothesis_id) == C.HypothesisStatus.PROMOTION_CANDIDATE
    assert workflow.decided_state(store, h.hypothesis_id).startswith("APPROVED")
    n0 = len(REG.status_events(store, h.hypothesis_id))
    with pytest.raises(ValueError, match="requeue"):
        workflow.evaluate_and_package(store, store, h, config={"origin": "REAL"}, seed=1, code_revision="t")
    assert len(REG.status_events(store, h.hypothesis_id)) == n0                  # nothing was written
    REG.retire(store, approval.approval_id, by="Owner", reason="withdrawn by the owner", origin=C.Origin.MANUAL)
    assert workflow.decided_state(store, h.hypothesis_id).startswith("RETIRED")


def test_a_fresh_evaluation_of_a_decided_hypothesis_needs_an_explicit_requeue(tmp_path):
    """R2: evaluate_and_package moved a RETIRED hypothesis straight to EVALUATING. A new evaluation of a decided hypothesis
    now needs an explicit requeue reason, recorded as its own QUEUED event, and produces new evidence."""
    with Store.open(tmp_path / "d.sqlite") as s:
        build_demo(s, sessions=200)
        h = hypothesis("h_requeue", origin=C.Origin.DEMO, family="fam_requeue")
        REG.register_hypothesis(s, h)
        REG.set_status(s, h.hypothesis_id, C.HypothesisStatus.RETIRED, "Owner", "withdrawn", h.origin)
        cfg = {"origin": "DEMO", "knowledge": "available", "allow_rule_origins": ["FIXTURE", "DEMO"], "n_folds": 3,
               "min_train": 60, "n_boot": 50, "grid": [{"top_k": 3}]}
        with pytest.raises(ValueError, match="requeue"):
            workflow.evaluate_and_package(s, s, h, config=cfg, seed=1, code_revision="t")
        assert REG.family_trials(s, h.family) == [] and REG.hypothesis_status(s, h.hypothesis_id) == C.HypothesisStatus.RETIRED
        out, packet = workflow.evaluate_and_package(s, s, h, config=cfg, seed=1, code_revision="t",
                                                    requeue_reason="owner re-opened it after new data")
        events = REG.status_events(s, h.hypothesis_id)
        i = max(k for k, e in enumerate(events) if e.status == C.HypothesisStatus.QUEUED)
        assert "requeue" in events[i].note and [e.status for e in events[i:i + 3]] == [
            C.HypothesisStatus.QUEUED, C.HypothesisStatus.FROZEN, C.HypothesisStatus.EVALUATING]
        assert out.selection is not None and packet is not None


@pytest.mark.parametrize("field", ["rule_versions", "universe_version", "context_manifest"])
def test_supporting_trials_must_share_the_selections_rules_and_universe(store, field):
    """R3: a supporting variant whose rule versions or universe differed (the bar hash covers neither) was approved."""
    h = hypothesis(f"h_ctx_{field}", family=f"fam_ctx_{field}")
    sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0])
    old = store.get(C.TrialRecord, sel.config["variant_trial_ids"][0])
    if field == "context_manifest":
        cfg = {**old.config, "context_manifest": {"version": "context-manifest/1", "rules_sha256": "x", "universe_source_sha256": "y"}}
        update = {"config": cfg, "config_hash": C.content_hash(cfg)}
    else:
        update = {field: ["a-different-settlement-rule"] if field == "rule_versions" else "a-different-universe"}
    changed = old.model_copy(update={"trial_id": f"tr_support_{field}", "trial_number": REG.next_trial_number(store, h.family),
                                     **update})
    REG.record_trial(store, changed)
    forged = _forge_selection(store, sel, variant_trial_ids=[changed.trial_id])
    word = {"rule_versions": "execution rules", "universe_version": "universe", "context_manifest": "context manifest"}[field]
    assert any(x.startswith("SUPPORTING_TRIAL_MISMATCH") and word in x for x in SB.supporting_trial_problems(store, forged))
    with pytest.raises(REG.ApprovalRefused, match="SUPPORTING_TRIAL_MISMATCH"):
        REG.approve(store, _bound_spec_packet(store, h, forged).packet_id, approved_by="Owner", statement=STATEMENT)
    # rule ids are compared as a set: the same rules recorded in another order still match
    same = old.model_copy(update={"trial_id": f"tr_support_order_{field}", "rule_versions": ["rule_b", "rule_a"],
                                  "trial_number": REG.next_trial_number(store, h.family)})
    REG.record_trial(store, same)
    n = REG.next_trial_number(store, h.family)
    c = {**sel.config, "variant_trial_ids": [same.trial_id]}
    ordered = sel.model_copy(update={"trial_id": f"tr_sel_order_{field}", "trial_number": n, "config": c,
                                     "config_hash": C.content_hash(c), "rule_versions": ["rule_a", "rule_b"],
                                     "metrics": {**sel.metrics, "n_trials_family": float(n), "n_trials_search": float(n)}})
    REG.record_trial(store, ordered)
    assert SB.supporting_trial_problems(store, ordered) == []


def test_a_fractional_or_non_integral_candidate_index_is_refused_not_truncated(store):
    """R4: selected_variant 0.75 was turned into variant 0 by int() and the packet was approved."""
    for i, bad in enumerate([0.75, True, "0", 1.0, -1, 3, "fold-without-index", "junk-entries"]):
        h = hypothesis(f"h_idx_{i}", family=f"fam_idx_{i}")
        sel = selection_trial(store, h, variants=[{}], selected=[0, 0, 0])
        folds = sel.split_spec["folds"]
        if bad == "fold-without-index":                  # review F4: folds lacking an index were skipped, not refused
            new = [folds[0]] + [{k: v for k, v in f.items() if k != "selected_variant"} for f in folds[1:]]
        elif bad == "junk-entries":
            new = [folds[0], "junk", 7]
        else:
            new = [{**f, "selected_variant": bad} for f in folds]
        split = {**sel.split_spec, "folds": new}
        n = REG.next_trial_number(store, h.family)
        forged = sel.model_copy(update={"trial_id": f"tr_idx_{i}", "trial_number": n, "split_spec": split,
                                        "metrics": {**sel.metrics, "n_trials_family": float(n), "n_trials_search": float(n)}})
        REG.record_trial(store, forged)
        code = "SELECTION_RECORD_INCOMPLETE" if bad in (-1, 3) and not isinstance(bad, (bool, float)) else "SELECTION_INDEX_INVALID"
        assert any(x.startswith(code) for x in SB.derive(forged)["problems"]), bad
        if code == "SELECTION_INDEX_INVALID":                   # the supporting-trial check validates the same way
            assert any(x.startswith(code) for x in SB.supporting_trial_problems(store, forged)), bad
        packet, binding = workflow.package_selection(store, h, forged, holdout_accesses=[])      # refused, not raised
        assert not binding.approvable and binding.fold_selections == [], bad
        assert workflow.record_selection_status(store, h, packet, binding) != C.HypothesisStatus.PROMOTION_CANDIDATE
        with pytest.raises(REG.ApprovalRefused, match=code):
            REG.approve(store, packet.packet_id, approved_by="Owner", statement=STATEMENT)
