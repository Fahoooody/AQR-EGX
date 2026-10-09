"""Research lane workflow: frozen hypothesis → trials → promotion packet → (owner) approval.

The Quant Evaluator (``runner``) produces trials and metrics. This module freezes the result into
a packet, updates the hypothesis status and returns what the owner needs to decide. Only
``registry.approve``, called by the owner, can move a strategy into the daily lane.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.features.spec import expr_from_formula
from egxlab.research import registry, runner
from egxlab.research import strategy_binding as SB


def strategy_spec_from(h: C.Hypothesis, params: dict[str, Any]) -> dict[str, Any]:
    """The pre-``evidence-binding/1`` daily specification (kept to reproduce and refuse legacy packets): it drops
    ``liq_window``, ``cash_buffer``, ``min_trade_frac`` and ``price_basis``. New packets use ``SB.strategy_spec``."""
    return {"name": h.title, "hypothesis_id": h.hypothesis_id, "expr": expr_from_formula(h.formula),
            "top_k": int(params.get("top_k", 3)), "min_adv_value": float(params.get("min_adv_egp", 0.0)),
            "rebalance_sessions": int(params.get("rebalance", 5))}


def package_selection(writer: Store, h: C.Hypothesis, selection: C.TrialRecord, *, holdout_accesses: list[dict[str, Any]],
                      packets_dir: Path | None = None) -> tuple[registry.PromotionPacket, SB.EvidenceBinding]:
    """Bind the stored selection trial to the strategy it evaluated and freeze the packet from that stored evidence (its
    metrics, hashes and lossless specification). A stitched selection is still packaged for research, marked
    not approvable."""
    binding = SB.bind_selection(writer, h, selection)
    packet = registry.build_packet(writer, hypothesis=h, strategy_version=f"{h.family}/{h.hypothesis_id}/t{selection.trial_number}",
                                   strategy_spec={**SB.strategy_spec(h, binding),
                                                  "confirmation": SB.confirmation_decision(writer, h.hypothesis_id, selection,
                                                                                           h.origin)},
                                   gate_spec=registry.GateSpec(gate_spec_id="default", origin=h.origin),
                                   metrics=dict(selection.metrics), holdout_accesses=holdout_accesses,
                                   input_hashes={"data": selection.data_hash, "config": selection.config_hash,
                                                 "code": selection.code_revision}, origin=h.origin, out_dir=packets_dir)
    return packet, binding


# A result is recorded only while the hypothesis waits for, or runs, its evaluation; a decided hypothesis starts a new
# evaluation only after an explicit requeue (its own QUEUED event) and with new evidence.
EVALUATION_OPEN = (C.HypothesisStatus.QUEUED, C.HypothesisStatus.FROZEN, C.HypothesisStatus.EVALUATING)
DECIDED = (C.HypothesisStatus.REJECTED, C.HypothesisStatus.RETIRED, C.HypothesisStatus.APPROVED)


def _stored_order(store: Store, kind: str, doc_id: str) -> int | None:
    """The append-only store's insertion position of a record (``docs.rowid``), never a clock."""
    row = store.conn.execute("SELECT rowid FROM docs WHERE kind=? AND id=?", (kind, doc_id)).fetchone()
    return row[0] if row else None


def decided_state(store: Store, hypothesis_id: str) -> str | None:
    """Why ``hypothesis_id`` counts as decided, or None. Besides a REJECTED, RETIRED or APPROVED status, an approval of
    one of its packets (in force, or retired) decides it: ``approve`` and ``retire`` write approval records, not
    hypothesis statuses."""
    current = registry.hypothesis_status(store, hypothesis_id)
    if current in DECIDED:
        return current.value
    packets = {p.packet_id for p in store.query(registry.PromotionPacket, where="json_extract(payload,'$.hypothesis_id')=?",
                                                params=(hypothesis_id,))}
    approvals = [a for a in store.query(registry.ApprovalRecord) if a.packet_id in packets]
    if not approvals:
        return None
    retired = {r.approval_id for r in store.query(registry.RetirementRecord)}
    live = [a.approval_id for a in approvals if a.approval_id not in retired]
    return (f"APPROVED (approval {live[0]} is in force)" if live
            else f"RETIRED (approval {approvals[-1].approval_id} was retired)")


def record_selection_status(writer: Store, h: C.Hypothesis, packet: registry.PromotionPacket,
                            binding: SB.EvidenceBinding) -> C.HypothesisStatus:
    """PROMOTION_CANDIDATE (the only status ``approve`` accepts) needs passing gates on an approvable unit; a stitched
    selection that passes is a RESEARCH_CANDIDATE, not approvable. Only the hypothesis's own current evaluation is
    recorded: its status must be QUEUED, FROZEN or EVALUATING, the packet and binding must be its own, and the selection
    must still be the family's latest trial (``search-freshness/1``). An old result never revives a REJECTED, RETIRED or
    APPROVED hypothesis, nor overwrites a recorded candidate status (provenance re-checks go through ``repromote``)."""
    current = registry.hypothesis_status(writer, h.hypothesis_id)
    if current not in EVALUATION_OPEN:
        raise ValueError(f"cannot record a result: the hypothesis is {current.value if current else 'unregistered'}; a result "
                         "is recorded only for its own current evaluation (a decided hypothesis needs an explicit requeue "
                         "and a new evaluation; provenance re-checks use repromote)")
    if packet.hypothesis_id != h.hypothesis_id or binding.hypothesis_id != h.hypothesis_id:
        raise ValueError(f"cannot record a result: packet {packet.packet_id} (binding {binding.binding_id}) is not this "
                         f"hypothesis's ({h.hypothesis_id})")
    if (packet.strategy_spec or {}).get("evidence_binding_id") != binding.binding_id:
        raise ValueError(f"cannot record a result: packet {packet.packet_id} is bound to "
                         f"{(packet.strategy_spec or {}).get('evidence_binding_id')}, not to binding {binding.binding_id}")
    selection = writer.get(C.TrialRecord, binding.selection_trial_id)
    stale = SB.freshness_problems(writer, selection) if selection is not None else [
        f"SELECTION_TRIAL_MISSING: {binding.selection_trial_id}"]
    if stale:
        raise ValueError("cannot record a result: " + "; ".join(stale))
    # the result must come from the evaluation open now: its selection was stored after the event that opened it, so an
    # earlier evaluation's packet never closes a later one (e.g. after a requeued run that failed before any trial)
    opened = registry.status_events(writer, h.hypothesis_id)[-1]
    if (_stored_order(writer, "TrialRecord", selection.trial_id) or 0) <= (
            _stored_order(writer, "HypothesisStatusEvent", opened.event_id) or 0):
        raise ValueError(f"cannot record a result: selection trial {selection.trial_id} was stored before the evaluation now "
                         f"open ({opened.status.value} since {opened.at.isoformat()}); an earlier evaluation's result never "
                         "closes a later one")
    conf = (packet.strategy_spec or {}).get("confirmation") or {}
    if packet.all_passed and binding.approvable and conf.get("status") in SB.CONFIRMED:
        status, note = C.HypothesisStatus.PROMOTION_CANDIDATE, "all gates passed; awaiting owner review"
    elif packet.all_passed and binding.approvable:
        status, note = (C.HypothesisStatus.RESEARCH_CANDIDATE,
                        f"research-only: selection provenance {conf.get('status')} for {conf.get('window')}; "
                        "deployment needs established provenance (then workflow.repromote) or prospective confirmation")
    elif packet.all_passed:
        status, note = (C.HypothesisStatus.RESEARCH_CANDIDATE,
                        f"gates passed on a {binding.evaluation_unit}; not approvable: " + "; ".join(binding.blocking))
    else:
        status, note = C.HypothesisStatus.REJECTED, "failed gates: " + ", ".join(g.name for g in packet.gates if not g.passed)
    registry.set_status(writer, h.hypothesis_id, status, "Quant Evaluator", note, h.origin)
    return status


def repromote(writer: Store, packet_id: str, *, by: str) -> C.HypothesisStatus:
    """After the owner records selection provenance for a research-only packet, re-run every approval check (except the
    status itself) and, if all pass, append PROMOTION_CANDIDATE. Only a RESEARCH_CANDIDATE is eligible (never a REJECTED,
    RETIRED or APPROVED hypothesis). A later trial of the family makes the packet stale through the shared
    ``search-freshness/1`` check in ``verify_for_approval``, the same check every other route uses. Nothing is
    rewritten; a failing check raises."""
    packet = writer.get(registry.PromotionPacket, packet_id)
    if packet is None:
        raise ValueError(f"unknown packet {packet_id}")
    status = registry.hypothesis_status(writer, packet.hypothesis_id)
    if status != C.HypothesisStatus.RESEARCH_CANDIDATE:
        raise ValueError(f"cannot promote: the hypothesis is {status.value if status else 'unregistered'}; only a "
                         "RESEARCH_CANDIDATE awaiting its selection-provenance decision can be re-promoted")
    problems = [p for p in SB.verify_for_approval(writer, packet) if not p.startswith("HYPOTHESIS_NOT_PROMOTION_CANDIDATE")]
    if problems:
        raise ValueError("cannot promote: " + "; ".join(problems))
    registry.set_status(writer, packet.hypothesis_id, C.HypothesisStatus.PROMOTION_CANDIDATE, by,
                        "re-promoted after the confirmation decision was rechecked", packet.origin)
    return C.HypothesisStatus.PROMOTION_CANDIDATE


def evaluate_and_package(store_ro: Store, writer: Store, h: C.Hypothesis, *, config: dict[str, Any], seed: int,
                         code_revision: str, packets_dir: Path | None = None,
                         requeue_reason: str | None = None,
                         requeue_by: str = "Owner") -> tuple[runner.RunOutcome, registry.PromotionPacket | None]:
    """Evaluate ``h`` and record its result. A decided hypothesis (``decided_state``: REJECTED, RETIRED or APPROVED, or
    with an approval of one of its packets) is evaluated again only with an explicit ``requeue_reason``, recorded as its
    own QUEUED event by ``requeue_by`` before the new run; its old results are never reused."""
    decided = decided_state(writer, h.hypothesis_id)
    if decided:
        if not (requeue_reason or "").strip():
            raise ValueError(f"hypothesis {h.hypothesis_id} is {decided}: a fresh evaluation needs an explicit requeue "
                             "reason (requeue_reason=..., CLI --requeue-reason); its old results are never reused")
        registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.QUEUED, requeue_by or "Owner",
                            f"requeued for a fresh evaluation: {requeue_reason.strip()}", h.origin)
    if registry.hypothesis_status(writer, h.hypothesis_id) in (None, C.HypothesisStatus.QUEUED):
        registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.FROZEN, "Strategy Researcher", "spec frozen for evaluation", h.origin)
    registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.EVALUATING, "Quant Evaluator", f"seed={seed}", h.origin)
    out = runner.run_hypothesis(store_ro, writer, h, config=config, seed=seed, code_revision=code_revision)
    packet = None
    evidence = out.continuous or out.selection      # with continuous replay (DR-009) the stitched trial is a diagnostic
    if evidence is not None:
        packet, binding = package_selection(writer, h, evidence, holdout_accesses=out.holdout_accesses,
                                            packets_dir=packets_dir)
        record_selection_status(writer, h, packet, binding)
    else:
        registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.REJECTED, "Quant Evaluator", "no evaluable selection trial", h.origin)
    return out, packet
