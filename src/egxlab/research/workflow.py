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


def strategy_spec_from(h: C.Hypothesis, params: dict[str, Any]) -> dict[str, Any]:
    return {"name": h.title, "hypothesis_id": h.hypothesis_id, "expr": expr_from_formula(h.formula),
            "top_k": int(params.get("top_k", 3)), "min_adv_value": float(params.get("min_adv_egp", 0.0)),
            "rebalance_sessions": int(params.get("rebalance", 5))}


def evaluate_and_package(store_ro: Store, writer: Store, h: C.Hypothesis, *, config: dict[str, Any], seed: int,
                         code_revision: str, packets_dir: Path | None = None) -> tuple[runner.RunOutcome, registry.PromotionPacket | None]:
    if registry.hypothesis_status(writer, h.hypothesis_id) in (None, C.HypothesisStatus.QUEUED):
        registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.FROZEN, "Strategy Researcher", "spec frozen for evaluation", h.origin)
    registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.EVALUATING, "Quant Evaluator", f"seed={seed}", h.origin)
    out = runner.run_hypothesis(store_ro, writer, h, config=config, seed=seed, code_revision=code_revision)
    packet = None
    if out.selection is not None:
        params = dict(out.selection.config.get("deployable_params") or {})
        gate_spec = registry.GateSpec(gate_spec_id="default", origin=h.origin)
        packet = registry.build_packet(writer, hypothesis=h, strategy_version=f"{h.family}/{h.hypothesis_id}/t{out.selection.trial_number}",
                                       strategy_spec=strategy_spec_from(h, params), gate_spec=gate_spec,
                                       metrics={k: v for k, v in out.metrics.items()}, holdout_accesses=out.holdout_accesses,
                                       input_hashes={"data": out.selection.data_hash, "config": out.selection.config_hash,
                                                     "code": out.selection.code_revision}, origin=h.origin, out_dir=packets_dir)
        status = C.HypothesisStatus.PROMOTION_CANDIDATE if packet.all_passed else C.HypothesisStatus.REJECTED
        registry.set_status(writer, h.hypothesis_id, status, "Quant Evaluator",
                            "all gates passed; awaiting owner review" if packet.all_passed else
                            "failed gates: " + ", ".join(g.name for g in packet.gates if not g.passed), h.origin)
    else:
        registry.set_status(writer, h.hypothesis_id, C.HypothesisStatus.REJECTED, "Quant Evaluator", "no evaluable selection trial", h.origin)
    return out, packet
