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


def record_selection_status(writer: Store, h: C.Hypothesis, packet: registry.PromotionPacket,
                            binding: SB.EvidenceBinding) -> C.HypothesisStatus:
    """PROMOTION_CANDIDATE (the only status ``approve`` accepts) needs passing gates on an approvable unit; a stitched
    selection that passes is a RESEARCH_CANDIDATE, not approvable."""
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
    RETIRED or APPROVED hypothesis), and only while the packet's selection is the family's latest trial: a later trial
    changes the search accounting the packet was judged on, so the strategy must be re-evaluated. Nothing is rewritten; a
    failing check raises."""
    packet = writer.get(registry.PromotionPacket, packet_id)
    if packet is None:
        raise ValueError(f"unknown packet {packet_id}")
    status = registry.hypothesis_status(writer, packet.hypothesis_id)
    if status != C.HypothesisStatus.RESEARCH_CANDIDATE:
        raise ValueError(f"cannot promote: the hypothesis is {status.value if status else 'unregistered'}; only a "
                         "RESEARCH_CANDIDATE awaiting its selection-provenance decision can be re-promoted")
    binding = writer.get(SB.EvidenceBinding, (packet.strategy_spec or {}).get("evidence_binding_id") or "")
    selection = writer.get(C.TrialRecord, binding.selection_trial_id) if binding is not None else None
    if selection is not None:
        later = [t.trial_id for t in registry.family_trials(writer, selection.family) if t.trial_number > selection.trial_number]
        if later:
            raise ValueError(f"cannot promote: {len(later)} later trial(s) of family {selection.family} exist after the "
                             "packet's selection; its search accounting is out of date, so re-evaluate the strategy")
    problems = [p for p in SB.verify_for_approval(writer, packet) if not p.startswith("HYPOTHESIS_NOT_PROMOTION_CANDIDATE")]
    if problems:
        raise ValueError("cannot promote: " + "; ".join(problems))
    registry.set_status(writer, packet.hypothesis_id, C.HypothesisStatus.PROMOTION_CANDIDATE, by,
                        "re-promoted after the confirmation decision was rechecked", packet.origin)
    return C.HypothesisStatus.PROMOTION_CANDIDATE


def evaluate_and_package(store_ro: Store, writer: Store, h: C.Hypothesis, *, config: dict[str, Any], seed: int,
                         code_revision: str, packets_dir: Path | None = None) -> tuple[runner.RunOutcome, registry.PromotionPacket | None]:
    if registry.hypothesis_status(writer, h.hypothesis_id) in (None, C.HypothesisStatus.QUEUED):
        registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.FROZEN, "Strategy Researcher", "spec frozen for evaluation", h.origin)
    registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.EVALUATING, "Quant Evaluator", f"seed={seed}", h.origin)
    out = runner.run_hypothesis(store_ro, writer, h, config=config, seed=seed, code_revision=code_revision)
    packet = None
    if out.selection is not None:
        packet, binding = package_selection(writer, h, out.selection, holdout_accesses=out.holdout_accesses,
                                            packets_dir=packets_dir)
        record_selection_status(writer, h, packet, binding)
    else:
        registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.REJECTED, "Quant Evaluator", "no evaluable selection trial", h.origin)
    return out, packet
