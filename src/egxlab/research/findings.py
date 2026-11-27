"""Plain summaries of exploratory research for the owner ("Research findings" on the dashboard).

Read-only. The summary keeps three kinds of statement apart:
* **measured** (software observations);
* **still a hypothesis** (critic explanations and proposed tests, all untested);
* **records** (exact ids and hashes for inspection).

Nothing here is presented as established trading knowledge, and DEMO or FIXTURE campaigns are labelled as such.
"""
from __future__ import annotations

from typing import Any

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.research import campaign as CP
from egxlab.research import memory as MEM

OUTCOME_TEXT = {
    "PASSED_CHECKS": "Met every check (on reused validation data: needs fresh confirmation)",
    "FAILED_CHECKS": "Did not meet the checks",
    "TECHNICAL_ERROR": "Stopped by a technical error",
    "BLOCKED_UNSUPPORTED": "Not run: the idea cannot be expressed with the supported rules",
    "BLOCKED_DATA_UNAVAILABLE": "Not run: the data it needs is not available",
    "DUPLICATE": "Not run: the same test was already done",
    "REJECTED_INVALID": "Not run: the proposal was incomplete or invalid",
    "NO_PROPOSAL": "No experiment proposed",
    "PROPOSER_UNAVAILABLE": "No proposal: the researcher was unavailable",
    "NOT_RUN_BUDGET": "Not run: the trial budget could not cover it",
    "NOT_RUN": "Not run: a campaign budget stopped it before its run",
}
STOP_TEXT = {
    "ITERATIONS_DONE": "Finished the iterations requested for this run",
    "DUPLICATE_PROPOSAL": "Stopped: the next proposal repeated an earlier test",
    "NO_DEFENSIBLE_EXPERIMENT": "Stopped: no defensible next experiment",
    "PROPOSER_UNAVAILABLE": "Stopped: no researcher was available",
    "BUDGET_TRIALS": "Stopped: trial budget",
    "BUDGET_PROPOSALS": "Stopped: proposal budget",
    "BUDGET_MODEL_CALLS": "Stopped: model-call budget",
    "BUDGET_RUNTIME": "Stopped: runtime budget",
    "PREREQUISITE": "Stopped: a prerequisite failed",
    "INTERRUPTED": "Interrupted (the next run resumes it)",
    "LOOP_ERROR": "Stopped: an unexpected software error (recorded; the next run starts a new iteration)",
    "CALL_OUTCOME_UNKNOWN": "Paused: an AI request was sent but its result is unknown, so nothing more is sent until "
                            "the owner chooses to retry it once or abandon it",
}
KEY_METRICS = ("development_net_return_pct", "net_mean", "net_mean_ci_low", "net_mean_ci_high", "oos_sessions", "net_mean_2x_cost", "dsr",
               "n_trials_search", "max_drawdown", "turnover_ann")


def stop_text(reason: str | None) -> str:
    if not reason:
        return "Not run yet"
    head = reason.split(":", 1)[0].strip()
    return STOP_TEXT.get(head, reason) + (f" ({reason.split(':', 1)[1].strip()})" if ":" in reason else "")


def campaign_summary(store: Store, camp: CP.ResearchCampaign) -> dict[str, Any]:
    cid = camp.campaign_id
    u = CP.usage(store, camp)
    b = camp.budgets
    evs = CP.events(store, cid)
    runs = []
    for e in evs:
        if e.kind == "RUN_STARTED":
            runs.append({"run_id": e.detail.get("run_id"), "started": e.at, "iterations": e.detail.get("iterations"),
                         "researcher": e.detail.get("researcher"), "critic": e.detail.get("critic"), "stopped": None,
                         "reason": None, "reason_text": "Not recorded as finished (still running, or interrupted)"})
        elif e.kind == "RUN_STOPPED":
            r = next((r for r in runs if r["run_id"] == e.detail.get("run_id")), None)
            if r is not None and r["stopped"] is None:
                r.update(stopped=e.at, reason=e.detail.get("reason"), reason_text=stop_text(e.detail.get("reason")))
    entries = MEM.heads(store, cid)
    by_key = {m.entry_key: m for m in entries}
    experiments = []
    for m in entries:
        prop = store.get(CP.ProposalRecord, m.proposal_id)
        res = store.get(CP.ExperimentResult, m.result_id) if m.result_id else None
        cited = []
        for c in (prop.cited if prop else []):
            ref = c.split(":", 1)
            title = ""
            if ref[0] == "mem":
                other = MEM.get(store, ref[1])
                title = (other.proposal.title if other and other.proposal else "") or c
                cited.append({"id": c, "title": title, "iteration": other.iteration if other else None,
                              "campaign_id": other.campaign_id if other else None})
            else:
                src = next((s for s in camp.seed_sources if f"src:{s['source_id']}" == c), None)
                cited.append({"id": c, "title": src["citation"] if src else c, "iteration": None, "campaign_id": None})
        parent = by_key.get(m.parent_entry) if m.parent_entry else None
        experiments.append({
            "iteration": m.iteration, "title": m.proposal.title if m.proposal else OUTCOME_TEXT.get(m.outcome, m.outcome),
            "kind": prop.kind if prop else None, "outcome": m.outcome, "outcome_text": OUTCOME_TEXT.get(m.outcome, m.outcome),
            "why": m.proposal.mechanism if m.proposal else "", "differs_from": m.proposal.differs_from if m.proposal else "",
            "worth_cost": m.proposal.why_worth_cost if m.proposal else "",
            "falsification": m.proposal.falsification if m.proposal else "",
            "informed_by": cited, "builds_on": parent.iteration if parent else None,
            "variant_of": list(m.variant_of), "replication_of": list(m.replication_of), "duplicate_of": list(m.duplicate_of),
            "measured": list(m.observation.statements),
            "metrics": {k: m.observation.metrics.get(k) for k in KEY_METRICS if k in m.observation.metrics},
            "failed_checks": list(m.observation.statistical_failures),
            "technical_failures": list(m.observation.technical_failures),
            "limitations": list(m.observation.data_limitations),
            "regimes": dict(m.observation.regimes), "benchmark": dict(m.observation.benchmark),
            "sensitivity": list(m.observation.sensitivity),
            "hypotheses": {"concerns": list(m.interpretation.reviewer_concerns),
                           "untested_explanations": list(m.interpretation.proposed_explanations),
                           "next_tests": list(m.next_step.tests), "would_contradict": m.next_step.would_contradict,
                           "author": m.interpretation.author},
            "proposal_notes": list(prop.reasons) if prop else [],
            "records": {"memory_id": m.memory_id, "version": m.version, "versions": len(MEM.versions(store, m.entry_key)),
                        "supersedes": m.supersedes, "correction_reason": m.correction_reason,
                        "hypothesis_id": m.hypothesis_id, "family": m.family, "trial_ids": list(m.trial_ids),
                        "proposal_id": m.proposal_id, "result_id": m.result_id, "critique_id": m.critique_id,
                        "packet_id": m.packet_id, "strategy_key": m.strategy_key, "structure_key": m.structure_key,
                        "identifiers": dict(m.identifiers), "seq": m.seq, "prev_hash": m.prev_hash,
                        "digest": m.digest(), "run_attempt": res.run_attempt if res else None},
        })
    last = next((r for r in reversed(runs) if r.get("reason")), None)
    base_key = CP.selected_base(store, cid)
    return {
        "campaign_id": cid, "title": camp.title, "objective": camp.objective, "origin": camp.origin.value,
        "demo": camp.origin != C.Origin.REAL, "created_at": camp.created_at, "created_by": camp.created_by,
        "research_end": camp.policy.research_end, "policy": camp.policy.model_dump(mode="json"),
        "final": CP.final_test_status(store, camp),
        "budgets": {"proposals": (u["proposals"], b.max_proposals), "trial attempts": (u["trials"], b.max_trials),
                    "model calls": (u["model_calls"], b.max_model_calls),
                    "runtime (s)": (round(u["runtime_s"]), b.max_runtime_s)},
        "iterations_per_run": b.iterations_per_run, "usage": u, "runs": runs,
        "last_stop": last["reason_text"] if last else "Not run yet", "last_stop_code": last["reason"] if last else None,
        "selected_base": by_key[base_key].iteration if base_key in by_key else None,
        "pending_call": _pending(store, camp),
        "experiments": experiments, "memory_problems": MEM.verify(store) if entries else [],
    }


def _pending(store: Store, camp: CP.ResearchCampaign) -> dict[str, Any] | None:
    a = CP.pending_call(store, camp)
    if a is None:
        return None
    return {"attempt_id": a.attempt_id, "iteration": a.iteration, "role": a.role, "provider": a.provider,
            "model": a.model, "sent_at": a.reserved_at,
            "command": f"egxlab explore resolve-call --campaign {camp.campaign_id} --decision retry|abandon "
                       f"--by NAME --reason TEXT"}


def all_summaries(store: Store) -> list[dict[str, Any]]:
    return [campaign_summary(store, c) for c in sorted(CP.campaigns(store), key=lambda c: c.created_at, reverse=True)]


__all__ = ["campaign_summary", "all_summaries", "OUTCOME_TEXT", "STOP_TEXT", "stop_text"]
