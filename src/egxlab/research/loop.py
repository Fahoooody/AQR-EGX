"""Bounded exploratory research loop. Every decision in it is made by software.

One iteration runs seven steps:
1. **Retrieve** permitted evidence (``research.evidence.build_packet``). The packet is recorded together with the
   result periods it exposes.
2. **Propose.** The Strategy Researcher works in exploratory mode through a provider. Each physical request is reserved
   in the attempt journal (``agents.attempts``) before it is sent, and its outcome and reported usage are stored before
   the content is used. A restart replays a stored outcome instead of requesting again. A request whose outcome never
   reached storage, or failed in transport, is *not* repeated: the iteration pauses until the owner records a decision
   (``resolve_call``: retry once, separately budgeted, or abandon). Exactly-once remote execution is not promised.
3. **Validate and freeze**, all in software:
   * citations and the restricted interface;
   * data availability;
   * exact duplicates (canonical strategy and data identifiers), near variants and replications;
   * the trial budget.

   The result is a frozen ``Hypothesis``, in a software-assigned family, with a run configuration that pins the
   research end and never reads a holdout.
4. **Run the software tests** (``research.runner``): walk-forward selection, a bootstrap interval, the deflated Sharpe
   test with the whole search counted, cost stress and the frozen gates. Every trial is recorded.
5. **Independent critique** of an allowlisted result view only. A deterministic checklist stands in when no model is
   available.
6. **Append memory**: observation, interpretation and next step, hash-chained.
7. **Decide** whether another experiment is justified. The loop stops on exhausted budgets, failed prerequisites, a
   duplicate proposal, or no defensible proposal.

The loop never approves anything, builds promotion packets, relaxes gates, reads the final period, changes the daily
strategy or places orders. A passing experiment becomes a RESEARCH_CANDIDATE that needs fresh confirmation. Restarts
are idempotent for every local step: each step looks for its own record first, and budgets are counted from records.
External model requests are the exception described in step 2: they are counted conservatively and never repeated
silently, but the provider cannot be asked whether an unrecorded request was processed.
"""
from __future__ import annotations

import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

import pandas as pd

from egxlab import contracts as C
from egxlab.agents import roles as R
from egxlab.agents.providers import NoneProvider, Provider, RunBudget
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store
from egxlab.execution.fees import get_profile, pin_home_profiles
from egxlab.features.spec import SpecError, validate_expr
from egxlab.marketdata import bars_asof
from egxlab.marketdata import sessions as market_sessions
from egxlab.research import campaign as CP
from egxlab.research import evidence as EV
from egxlab.research import memory as MEM
from egxlab.research import regimes as RG
from egxlab.research import registry as REG
from egxlab.research import runner as RN


def _pct(v: Any) -> str:
    return f"{float(v) * 100:.4g}%"


def _f(v: Any) -> str:
    return f"{float(v):.4g}"

RESEARCHER = R.EXPLORATORY_ROLE
CRITIC = R.CRITIC_ROLE
CHECKLIST = "deterministic checklist (software)"
REQUIRED_KEYS = ("title", "kind", "cites", "parent_item", "differs_from", "mechanism", "expr", "params", "grid",
                 "horizon_sessions", "required_data", "falsification", "why_worth_cost")
RAN_OUTCOMES = ("PASSED_CHECKS", "FAILED_CHECKS", "TECHNICAL_ERROR", "INCOMPLETE_RUN")
STOP_FOR = {"DUPLICATE": "DUPLICATE_PROPOSAL", "NO_PROPOSAL": "NO_DEFENSIBLE_EXPERIMENT",
            "PROPOSER_UNAVAILABLE": "PROPOSER_UNAVAILABLE", "NOT_RUN_BUDGET": "BUDGET_TRIALS"}


@dataclass
class IterationOutcome:
    iteration: int
    resumed: bool
    proposal_status: str
    outcome: str | None
    stop: str | None
    trials_written: int
    memory_id: str | None
    paused: bool = False                       # stopped on an unknown-outcome request: the iteration stays open


@dataclass
class LoopReport:
    campaign_id: str
    run_id: str
    iterations: list[IterationOutcome] = field(default_factory=list)
    stop_reason: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    final_status: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"campaign_id": self.campaign_id, "run_id": self.run_id, "stop_reason": self.stop_reason,
                "iterations": [vars(i) for i in self.iterations], "usage": self.usage, "final_status": self.final_status}


# ---------------------------------------------------------------------------------------- prerequisites
def prerequisites(store: Store, camp: CP.ResearchCampaign, allowed_origins: set[C.Origin] | None) -> str | None:
    if allowed_origins is not None and camp.origin not in allowed_origins:
        return (f"PREREQUISITE: a {camp.origin.value} campaign cannot run in this mode "
                f"(allowed origins: {', '.join(sorted(o.value for o in allowed_origins))})")
    cal = [d for d in market_sessions(store, origins=[camp.origin]) if d <= camp.policy.research_end]
    need = int(camp.base_config.get("min_train", 60)) + int(camp.base_config.get("n_folds", 4)) + 2
    if len(cal) < need:
        return (f"PREREQUISITE: {len(cal)} {camp.origin.value} research sessions with execution-eligible price bars; "
                f"at least {need} are needed")
    if camp.mode == "competition" and cal[0] != camp.policy.source_before:
        return "PREREQUISITE: the first replay session changed after sources were frozen"
    cov = EV.field_coverage(store, camp.origin, camp.base_config.get("knowledge", "recorded"), camp.policy.research_end,
                            as_of_end=camp.mode == "competition")
    thin = [f"{f} {cov[f]:.0%}" for f in ("close", "volume") if cov[f] < EV.COVERAGE_MIN]
    if thin:
        return "PREREQUISITE: research bars lack " + ", ".join(thin) + " (at least 90% needed)"
    return None


# ---------------------------------------------------------------------------------------- iterations
def _last_activity(store: Store, camp: CP.ResearchCampaign, it: int) -> datetime | None:
    cid = camp.campaign_id
    ts: list[datetime] = [p.built_at for p in EV.packets_for(store, cid) if p.iteration == it]
    ts += [m.at for m in CP.model_calls(store, cid) if m.iteration == it]
    ts += [a.reserved_at for a in CP.attempts(store, cid) if a.iteration == it]
    for p in CP.proposals(store, cid):
        if p.iteration == it:
            ts.append(p.created_at)
            if p.hypothesis_id:
                ts += [t.finished_at for t in store.query(C.TrialRecord, where="json_extract(payload,'$.hypothesis_id')=?",
                                                          params=(p.hypothesis_id,)) if t.finished_at]
    ts += [r.created_at for r in CP.results(store, cid) if r.iteration == it]
    ts += [c.created_at for c in CP.critiques(store, cid) if c.iteration == it]
    return max(ts) if ts else None


def _begin(store: Store, camp: CP.ResearchCampaign, clock: Callable[[], datetime]) -> tuple[int, bool]:
    st = CP.iteration_state(store, camp.campaign_id)
    if st["open"] is not None:
        it = st["open"]
        evs = [e for e in CP.events(store, camp.campaign_id) if e.iteration == it]
        started = max(e.at for e in evs if e.kind == "ITERATION_STARTED")
        paused = any(e.kind == "ITERATION_PAUSED" and e.at >= started for e in evs)
        if not paused:                         # a pause already recorded its runtime
            last = _last_activity(store, camp, it)
            elapsed = max(0.0, ((last or started) - started).total_seconds())
            CP.append_event(store, camp, "ITERATION_INTERRUPTED", iteration=it, at=clock(),
                            detail={"elapsed_s": elapsed, "basis": "lower bound: from the start to the last recorded activity"})
        CP.append_event(store, camp, "ITERATION_STARTED", iteration=it, at=clock(), detail={"resumed": True})
        return it, True
    it = st["next"]
    CP.append_event(store, camp, "ITERATION_STARTED", iteration=it, at=clock(), detail={"resumed": False})
    return it, False


PENDING_FLAGS = ("AI_OUTCOME_PENDING", "AI_OUTCOME_UNKNOWN:")


def _model_call(store: Store, camp: CP.ResearchCampaign, it: int, role: str, provider: Provider | None,
                budget: RunBudget, run_id: str, prompt: str, packet_id: str | None, clock: Callable[[], datetime],
                invoke: Callable[[Provider], R.RoleOutcome]
                ) -> tuple[dict[str, Any] | None, list[str], str, list[str], bool]:
    """One logical role call for (iteration, role). Returns (output, logical call ids, provider label, flags, pending);
    output is {"data", "rejected", "status"} or None.

    A completed logical call is reused as recorded. Otherwise the provider is invoked with a campaign-scoped attempt
    journal bound to the budget: the journal reserves each request before it is sent, replays an outcome that is
    already stored, and refuses to resend a request whose outcome is unknown. ``pending`` is True when the call ends on
    such an unknown outcome; no logical record is written then, and the caller pauses the iteration."""
    from egxlab.agents import attempts as AT

    prior = [m for m in CP.model_calls(store, camp.campaign_id) if m.iteration == it and m.role == role]
    ids = [m.call_id for m in prior]
    if prior:                                  # completed earlier: never call again for this (iteration, role)
        m = prior[-1]
        return m.output, ids, f"{m.provider}:{m.model}", list(m.flags), False
    journal = AT.StoreJournal(store, scope=CP.attempt_scope(camp.campaign_id, it), origin=camp.origin,
                              campaign_id=camp.campaign_id, iteration=it, max_attempts=camp.budgets.max_model_calls,
                              used=lambda: CP.usage(store, camp)["model_calls"], clock=clock)
    kind = journal.state(role).kind
    no_provider = provider is None or getattr(provider, "name", "none") == "none"
    if kind == "NONE":
        if no_provider:
            return None, ids, "none", ["AI_UNAVAILABLE: no provider configured for this role"], False
        if CP.usage(store, camp)["model_calls"] >= camp.budgets.max_model_calls:
            return (None, ids, provider.name, [f"BUDGET_MODEL_CALLS: {camp.budgets.max_model_calls} model requests used"],
                    False)
    elif kind == "RETRY" and no_provider:
        return (None, ids, "none", ["AI_OUTCOME_PENDING: a retry was authorised, but no provider is configured for this "
                                    "run; nothing was sent"], True)
    # Stored outcomes (and pending or abandoned ones) are handled by the journal whatever provider is configured now.
    use = NoneProvider() if no_provider else provider
    label = f"{getattr(use, 'name', 'none')}:{getattr(use, 'model', None)}"
    bound, budget.journal = budget.journal, journal
    try:
        out = invoke(use)
    except Exception as e:  # noqa: BLE001 - a provider bug after reserving must not lose or repeat the request
        if not journal.settle_unresolved(f"provider raised {type(e).__name__}: {str(e)[:200]}"):
            raise
        return None, ids, label, [f"AI_OUTCOME_UNKNOWN: provider raised {type(e).__name__} after reserving"], True
    finally:
        budget.journal = bound
    if any(f.startswith(PENDING_FLAGS) for f in out.flags):
        return None, ids, label, list(out.flags), True
    atts = journal.attempts(role)
    outs = [AT.outcome_of(store, a.attempt_id) for a in atts]
    real = [o for a, o in zip(atts, outs) if not a.is_mock]
    known = bool(real) and all(o is not None and o.usage_known for o in real)
    costs = [None if o is None else o.cost_usd for o in real]
    last = next((o for o in reversed(outs) if o is not None and o.model), None)
    asked = AT.head(atts)                      # the provider that was actually asked, not the one configured now
    rec = CP.ModelCallRecord(
        call_id="mcl_" + content_hash([camp.campaign_id, it, role, len(prior) + 1])[:20], campaign_id=camp.campaign_id,
        iteration=it, role=role, attempt=len(prior) + 1,
        provider=asked.provider if asked else getattr(use, "name", "none"),
        model=(last.model if last else None) or (asked.model if asked else getattr(use, "model", None)), status=out.status,
        input_digest=content_hash(prompt), packet_id=packet_id,
        output=None if out.data is None else {"data": out.data, "rejected": out.rejected, "status": out.status},
        input_tokens=sum(o.input_tokens for o in real) if known else None,
        output_tokens=sum(o.output_tokens for o in real) if known else None,
        cost_usd=str(sum(Decimal(c) for c in costs)) if real and all(c is not None for c in costs) else None,
        usage_known=known, flags=list(out.flags), at=clock(), origin=camp.origin,
        attempt_ids=[a.attempt_id for a in atts], accounting=1)
    with store.tx():                           # the usage row (a derived summary) commits with the call record
        store.put(rec, id_field="call_id")
        if atts:
            store.record_usage(run_id=run_id, role=role, provider=rec.provider, model=rec.model,
                               input_tokens=rec.input_tokens, output_tokens=rec.output_tokens, cost_usd=rec.cost_usd,
                               status=out.status)
    return rec.output, ids + [rec.call_id], f"{rec.provider}:{rec.model}", list(out.flags), False


def resolve_call(store: Store, campaign_id: str, *, decision: str, by: str, reason: str,
                 now: datetime | None = None) -> dict[str, Any]:
    """Owner decision about the open iteration's request whose outcome is unknown. ``retry`` authorises exactly one new
    request (it counts against the model-request budget like any other; the unknown one stays counted). ``abandon``
    lets the iteration finish without that answer. Nothing is sent by this function."""
    from egxlab.agents import attempts as AT

    camp = store.get(CP.ResearchCampaign, campaign_id)
    if camp is None:
        raise KeyError(f"unknown campaign {campaign_id}")
    if decision not in ("retry", "abandon"):
        raise ValueError("decision must be 'retry' or 'abandon'")
    a = CP.pending_call(store, camp)
    if a is None:
        raise ValueError("this campaign has no model request with an unknown outcome awaiting a decision")
    if decision == "retry":
        u = CP.usage(store, camp)
        if u["model_calls"] >= camp.budgets.max_model_calls:
            raise ValueError(f"no model-request budget remains for a retry ({u['model_calls']} of "
                             f"{camp.budgets.max_model_calls} used, the unknown request included); abandon it instead")
    d = AT.decide(store, a, decision=decision, by=by, reason=reason, now=now)
    return {"decision_id": d.decision_id, "attempt_id": a.attempt_id, "iteration": a.iteration, "role": a.role,
            "decision": decision}


# ----------------------------------------------------------------------------------------- validation
def _extra_trials(store: Store, camp: CP.ResearchCampaign, fam: str, sk: str) -> tuple[int, str, list[float]]:
    """Trials outside this family that belong to the same search: the rest of the campaign, and earlier trials of the
    same expression structure under any other family name (renaming never restores credit). Also returns the variant
    Sharpes of those trials that this campaign may see (window on or before its research end, no holdout), which the
    deflated Sharpe test uses for the spread of trial Sharpes across the whole search."""
    cal = market_sessions(store, origins=[camp.origin])
    camp_trials = [t for t in CP.campaign_trials(store, camp.campaign_id) if t.family != fam]
    camp_other = {t.trial_id for t in camp_trials}
    pool = {t.trial_id: t for t in camp_trials}
    if camp.mode == "competition":
        sharpes = REG.variant_sharpes([t for t in camp_trials if EV.trial_exclusion(t, camp, cal) is None])
        return len(camp_trials), "other trials in this competition campaign", sharpes
    hyps: dict[str, str | None] = {}
    same_struct = set()
    for t in store.query(C.TrialRecord, where="json_extract(payload,'$.origin')=?", params=(camp.origin.value,)):
        if t.family == fam:
            continue
        if t.hypothesis_id not in hyps:
            h = store.get(C.Hypothesis, t.hypothesis_id)
            expr = (h.formula or {}).get("expr") if h else None
            try:
                hyps[t.hypothesis_id] = EV.structure_key(expr) if expr else None
            except (KeyError, TypeError):
                hyps[t.hypothesis_id] = None
        if hyps[t.hypothesis_id] == sk:
            same_struct.add(t.trial_id)
            pool[t.trial_id] = t
    extra = camp_other | same_struct
    sharpes = REG.variant_sharpes([t for t in pool.values() if EV.trial_exclusion(t, camp, cal) is None])
    return len(extra), (f"{len(camp_other)} other trials in this campaign + {len(same_struct - camp_other)} earlier trials "
                        f"of the same expression structure under other family names"), sharpes


def validate_proposal(store: Store, camp: CP.ResearchCampaign, it: int, packet: EV.EvidencePacket,
                      output: dict[str, Any] | None, call_ids: list[str], proposer: str, flags: list[str],
                      now: datetime, code_revision: str = "unknown") -> CP.ProposalRecord:
    common = dict(proposal_id="prp_" + content_hash([camp.campaign_id, it])[:20], campaign_id=camp.campaign_id,
                  iteration=it, packet_id=packet.packet_id, memory_versions=list(packet.memory_versions),
                  proposer=f"{RESEARCHER} via {proposer}", model_call_ids=call_ids, created_at=now, origin=camp.origin,
                  data_hash=packet.data_hash)
    if camp.mode == "competition" and camp.origin == C.Origin.REAL and (output or {}).get("status") == "MOCK":
        return CP.ProposalRecord(**common, raw=None, status="PROPOSER_UNAVAILABLE",
                                 reasons=["real competition research requires a non-fixture AI response"])
    data = (output or {}).get("data")
    if data is None:
        return CP.ProposalRecord(**common, raw=None, status="PROPOSER_UNAVAILABLE", reasons=flags or ["no researcher output"])
    props = data.get("proposals") or []
    if not props:
        return CP.ProposalRecord(**common, raw=data, status="NO_PROPOSAL",
                                 reasons=[data.get("no_proposal_reason") or "the researcher proposed nothing"])
    p = props[0] if isinstance(props[0], dict) else {}
    cites = [c for c in p.get("cites", []) if isinstance(c, str)] if isinstance(p.get("cites"), list) else []

    lineage: dict[str, Any] = {}                     # filled once the parent is validated; kept on every outcome

    def rec(status: str, reasons: list[str], **kw: Any) -> CP.ProposalRecord:
        return CP.ProposalRecord(**common, raw=p, status=status, reasons=reasons, cited=cites, **{**lineage, **kw})

    missing = [k for k in REQUIRED_KEYS if k not in p]
    if missing:
        return rec("REJECTED_INVALID", [f"missing fields: {', '.join(missing)}"])
    if not (isinstance(p["expr"], dict) and isinstance(p["params"], dict) and isinstance(p["grid"], list)
            and all(isinstance(g, dict) for g in p["grid"]) and isinstance(p["horizon_sessions"], int)
            and not isinstance(p["horizon_sessions"], bool)):
        return rec("REJECTED_INVALID", ["expr, params, grid or horizon_sessions has the wrong type"])
    by_id = {i.item_id: i for i in packet.items}
    exp_ids = {i.item_id for i in packet.items if i.kind != "source"}
    ran_ids = {i.item_id for i in packet.items if i.outcome in RAN_OUTCOMES}        # experiments with a result
    unknown = [c for c in cites if c not in by_id]
    if not cites:
        return rec("REJECTED_INVALID", ["the proposal cites no packet item"])
    if unknown:
        return rec("REJECTED_INVALID", [f"cites ids that are not in the packet: {', '.join(unknown)}"])
    if camp.mode == "competition" and not any(by_id[c].kind == "source" for c in cites):
        return rec("REJECTED_INVALID", ["competition proposals must cite a dated strategy source"])
    if ran_ids and not set(cites) & ran_ids:
        return rec("REJECTED_INVALID", ["the packet holds earlier experiments with results but the proposal cites none"])
    parent = p.get("parent_item") or None
    if parent is not None and parent not in exp_ids:
        return rec("REJECTED_INVALID", [f"parent_item {parent!r} is not an earlier attempt in the packet"])
    lineage.update(parent_item=parent, parent_hypothesis=by_id[parent].hypothesis_id if parent else None)
    empty = [k for k in ("title", "mechanism", "falsification", "why_worth_cost") if not str(p.get(k, "")).strip()]
    if ran_ids and not str(p.get("differs_from", "")).strip():
        empty.append("differs_from")
    if empty:
        return rec("REJECTED_INVALID", [f"empty fields: {', '.join(empty)}"])
    # representability: the restricted runner and factor interface, nothing substituted
    bad = sorted((set(p["params"]) | {k for g in p["grid"] for k in g}) - set(EV.STRATEGY_PARAMS))
    if bad:
        return rec("BLOCKED_UNSUPPORTED", [f"the restricted runner (long-only top-k equal weight) has no parameter(s) "
                                           f"{', '.join(bad)}; supported: {', '.join(EV.STRATEGY_PARAMS)}"])
    try:
        validate_expr(p["expr"])
    except SpecError as e:
        return rec("BLOCKED_UNSUPPORTED", [f"the restricted factor interface cannot express this signal: {e}"])
    typed = []
    for d in [p["params"], *p["grid"]]:
        for k, v in d.items():
            if k in EV.INT_PARAMS and (isinstance(v, bool) or not isinstance(v, int)):
                typed.append(f"{k} must be a whole number, got {v!r}")
            elif k in EV.FLOAT_PARAMS and (isinstance(v, bool) or not isinstance(v, (int, float))):
                typed.append(f"{k} must be a number, got {v!r}")
            elif k == "price_basis" and v not in ("open", "close"):
                typed.append(f"price_basis must be 'open' or 'close', got {v!r}")
    if typed:
        return rec("REJECTED_INVALID", typed)
    variants = EV.strategy_variants(p["params"], p["grid"])           # typed, deduplicated: what will actually run
    if len(variants) > camp.budgets.max_variants:
        return rec("REJECTED_INVALID", [f"{len(variants)} distinct variants exceed the campaign limit of "
                                        f"{camp.budgets.max_variants}"])
    try:
        for v in variants:
            RN._check_params(v)
    except (ValueError, TypeError, KeyError) as e:
        return rec("REJECTED_INVALID", [f"invalid parameter value: {e}"])
    if not 1 <= p["horizon_sessions"] <= 260:
        return rec("REJECTED_INVALID", ["horizon_sessions must be between 1 and 260"])
    need = EV.required_fields(p["expr"], variants)
    thin = [f"field '{f}' is present on {packet.available_fields.get(f, 0.0):.0%} of research bars (at least 90% needed)"
            for f in need if packet.available_fields.get(f, 0.0) < EV.COVERAGE_MIN]
    sk, fam = EV.structure_key(p["expr"]), EV.family_for(p["expr"])
    cfg = camp.base_config
    objective = "net_return" if camp.mode == "competition" else "sharpe"
    skey = EV.strategy_key(p["expr"], variants, p["horizon_sessions"], cfg.get("cost_profile"),
                           int(cfg.get("label_horizon", 1)), selection_objective=objective)
    ids = dict(structure_key=sk, strategy_key=skey, family=fam, required_data=need)
    if thin:
        return rec("BLOCKED_DATA_UNAVAILABLE", thin, **ids)
    notes = []
    if set(p.get("required_data") or []) != set(need):
        notes.append(f"declared data {sorted(set(p.get('required_data') or []))} differs from what the rules need; "
                     f"software uses {need}")
    cal = market_sessions(store, origins=[camp.origin])
    prior = EV.prior_runs(store, camp.origin, cal)
    if camp.mode == "competition":
        own_hypotheses = set(CP.campaign_hypothesis_ids(store, camp.campaign_id))
        prior = [r for r in prior if r["hypothesis_id"] in own_hypotheses]
    for r in prior:      # a run this campaign may not see is referred to without its id
        trials = [store.get(C.TrialRecord, x) for x in r["trial_ids"]]
        if any(x is None or EV.trial_exclusion(x, camp, cal) for x in trials):
            r["ref"] = "withheld (a run outside this campaign's permitted evidence)"
    same = [r for r in prior if r["strategy_key"] == skey]
    same_basis = [r for r in same if r["data_hash"] == packet.data_hash and r["research_end"] == camp.policy.research_end]
    dup = sorted({r["ref"] for r in same_basis if r["outcome"] in ("PASSED_CHECKS", "FAILED_CHECKS")})
    if dup:
        return rec("DUPLICATE", ["the same strategy configuration was already tested on the same data and research "
                                 "period"] + notes, duplicate_of=dup, **ids)
    failed_same_code = sorted({r["ref"] for r in same_basis if r["outcome"] == "TECHNICAL_ERROR"
                               and r.get("code_revision") == code_revision})
    if failed_same_code:
        return rec("DUPLICATE", ["the same configuration already ended in a technical error on the same data, period and "
                                 "code revision; running it again would only repeat that error"] + notes,
                   duplicate_of=failed_same_code, **ids)
    retry = sorted({r["ref"] for r in same_basis})
    replication = sorted({r["ref"] for r in same} - set(retry))
    variant_of = sorted({r["ref"] for r in prior if r["structure_key"] == sk and r["strategy_key"] != skey})
    kind = "retry" if retry else "replication" if replication else ("variant" if variant_of else "new")
    if p.get("kind") != kind:
        notes.append(f"software classifies this as '{kind}', not '{p.get('kind')}'")
    if retry:
        notes.append("retry of an earlier attempt of this configuration on the same data and period that did not finish "
                     "or failed under another code revision: " + ", ".join(retry))
    if replication:
        notes.append("replication of an earlier configuration on changed data or a different period: "
                     + ", ".join(replication))
    needed = len(variants) + 1
    remaining = camp.budgets.max_trials - CP.usage(store, camp)["trials"]
    if needed > remaining:
        return rec("NOT_RUN_BUDGET", notes + [f"the experiment needs {needed} trial attempts; {remaining} remain in the "
                                              f"campaign budget"], kind=kind, variant_of=variant_of,
                   replication_of=replication + retry, **ids)
    extra, basis, sharpes = _extra_trials(store, camp, fam, sk)
    # the run gets the typed, deduplicated variants as its grid, so it simulates exactly what was counted and keyed
    run_config = {**cfg, "origin": camp.origin.value, "research_end": camp.policy.research_end.isoformat(),
                  "holdout_sessions": 0, "evaluate_holdout": False, "params": {},
                  "grid": [dict(v) for v in variants],
                  "search_accounting": {"extra_trials": extra, "basis": basis, "trial_sharpes": sharpes}}
    if camp.mode == "competition":
        run_config.update(selection_objective=objective, competition_campaign_id=camp.campaign_id)
    hid = "hyp_x" + content_hash([camp.campaign_id, it, skey, packet.data_hash])[:16]      # one hypothesis per iteration
    return rec("ACCEPTED", notes, kind=kind, hypothesis_id=hid, variant_of=variant_of, replication_of=replication + retry,
               run_config=run_config, **ids)


def _hypothesis(prop: CP.ProposalRecord, camp: CP.ResearchCampaign, store: Store | None = None) -> C.Hypothesis:
    raw = prop.raw or {}
    rc = prop.run_config or {}
    variants = EV.strategy_variants(rc.get("params"), rc.get("grid"))
    label = get_profile(camp.base_config.get("cost_profile"), store=store).label
    return C.Hypothesis(
        hypothesis_id=prop.hypothesis_id, family=prop.family, parent_id=prop.parent_hypothesis, title=str(raw["title"])[:200],
        sources=list(prop.cited),
        rationale=(f"{raw['mechanism']} | differs: {raw['differs_from']} | worth the cost: {raw['why_worth_cost']}")[:2000],
        universe=camp.universe, inputs=list(prop.required_data), formula={"expr": raw["expr"]},
        horizon_sessions=int(raw["horizon_sessions"]),
        rebalance="every " + "/".join(str(r) for r in sorted({v["rebalance"] for v in variants})) + " sessions",
        entry_exit="top-k equal weight, long only; fills at the next eligible session (execution.replay)",
        costs=f"{label}; 2x fee stress", constraints="long-only, settled cash, participation cap, lots",
        benchmark="equal-weight listed universe (gross reference)", failure_conditions=str(raw["falsification"])[:1000],
        trial_budget=len(variants) + 1, created_at=prop.created_at, created_by=prop.proposer, origin=camp.origin)


# ------------------------------------------------------------------------------------------- results
def _benchmark(store: Store, camp: CP.ResearchCampaign, oos: pd.Series | None) -> dict[str, Any]:
    desc = ("equal-weight mean of every security's close-to-next-close return, gross of fees, no fills, over the same "
            "out-of-sample sessions")
    if oos is None or oos.dropna().empty:
        return {"description": desc, "mean": None, "note": "unavailable (no out-of-sample returns in this process)"}
    end = camp.policy.research_end
    cutoff = RN._cutoff(end) if camp.mode == "competition" else None
    df = bars_asof(store, cutoff, knowledge=camp.base_config.get("knowledge", "recorded"), origins=[camp.origin], end=end)
    if df.empty:
        return {"description": desc, "mean": None, "note": "no comparable prices at the cutoff"}
    px = df.pivot(index="session", columns="security_id", values="close").sort_index()
    ew = (px.shift(-1) / px - 1.0).mean(axis=1, skipna=True)
    r = oos.dropna()
    vals = ew.reindex(r.index).dropna()
    if vals.empty:
        return {"description": desc, "mean": None, "note": "no comparable sessions"}
    return {"description": desc, "mean": float(vals.mean()), "n_sessions": int(len(vals)),
            "strategy_minus_benchmark": float(r.mean() - vals.mean())}


def _result(store: Store, camp: CP.ResearchCampaign, prop: CP.ProposalRecord, run: list[C.TrialRecord],
            oos: pd.Series | None, attempt: int, code_revision: str, now: datetime,
            interrupted: list[str] | None = None) -> CP.ExperimentResult:
    sel = next((t for t in run if (t.config or {}).get("stage") == "walk_forward_selection"), None)
    if sel is None or sel.status == C.TrialStatus.ERROR:
        outcome = "TECHNICAL_ERROR"
    else:
        outcome = "PASSED_CHECKS" if sel.status == C.TrialStatus.SUCCEEDED else "FAILED_CHECKS"
    gates = [g for g in REG.evaluate_gates(camp.gate_spec, sel.metrics, 0) if g.name in EV.GATE_ALLOWLIST] \
        if sel is not None and sel.metrics else []
    failed = [g.name for g in gates if not g.passed]
    if outcome == "FAILED_CHECKS" and not failed:
        failed = ["another frozen check (withheld from this view)"]
    m = EV.allow_metrics(sel.metrics if sel else {})
    w = EV._window((sel or run[-1]).split_spec)
    folds = ((sel.split_spec if sel else {}) or {}).get("folds") or []
    tests = [f["test"] for f in folds if f.get("test")]
    knowledge = camp.base_config.get("knowledge", "recorded")
    if oos is not None and not oos.dropna().empty:
        regimes = RG.breakdown(store, oos, origin=camp.origin, knowledge=knowledge)
    else:
        regimes = {"definition": RG.DEFINITION, "rows": [],
                   "note": "per-session returns unavailable (technical error, or the run finished before an interruption)"}
    prof = get_profile(camp.base_config.get("cost_profile"), store=store)
    limits = []
    if camp.origin != C.Origin.REAL:
        limits.append(f"origin {camp.origin.value}: fictional data and assumed rules; not evidence about any market")
    if knowledge == "available":
        limits.append("retrospective run on the source-availability clock, not decisions the system actually issued")
    if camp.mode == "competition":
        limits.append("development return compounds selected fold returns; final contest ranking needs one continuous paper book")
    limits += ["walk-forward validation segments were reused across iterations (adaptively used, not independent)",
               "fills are modelled from daily bars and cannot prove intraday execution",
               "factors use raw quoted prices; corporate actions distort price-based signals"]
    if (m.get("n_unknown_rules") or 0) > 0 or any((t.metrics or {}).get("n_unknown_rules") for t in run):
        limits.append("some market rules were unknown during the replay (see trial records)")
    if any(r.get("small_sample") for r in regimes.get("rows", [])):
        limits.append("at least one regime group has too few sessions to support any explanation")
    if interrupted:
        limits.append(f"attempt {attempt}: {len(interrupted)} trial(s) from an interrupted earlier attempt remain on "
                      "record and are counted in the search")
    v_trials = [t for t in run if (t.config or {}).get("stage") == "variant"]
    sens = [{"variant": t.config.get("variant"), "top_k": (t.config.get("params") or {}).get("top_k"),
             "rebalance": (t.config.get("params") or {}).get("rebalance"), "status": t.status.value,
             "sharpe_ann_full_period": (t.metrics or {}).get("sharpe_ann"),
             "note": "whole research period, in-sample for the selection"} for t in v_trials]
    ref = sel or run[-1]
    return CP.ExperimentResult(
        result_id="res_" + content_hash([camp.campaign_id, prop.iteration, ref.trial_id])[:20], campaign_id=camp.campaign_id,
        iteration=prop.iteration, hypothesis_id=prop.hypothesis_id, selection_trial_id=sel.trial_id if sel else None,
        trial_ids=[t.trial_id for t in run], run_attempt=attempt, outcome=outcome,
        gates=[{"name": g.name, "passed": g.passed, "value": g.value, "threshold": g.threshold} for g in gates],
        failed_checks=failed, metrics=m, period=[w[0], w[1]] if w else None,
        oos_period=[pd.Timestamp(tests[0][0]).date(), pd.Timestamp(tests[-1][1]).date()] if tests else None,
        regimes=regimes, benchmark=_benchmark(store, camp, oos), sensitivity=sens,
        costs={"profile_id": prof.profile_id, "label": prof.label, "status": prof.status, "basis": "after modeled fees",
               "stress_multiplier": m.get("cost_stress_multiplier"), "net_mean_2x_cost": m.get("net_mean_2x_cost")},
        limitations=limits, technical_errors=[e for e in (EV._first_line(t.error) for t in run
                                                          if t.status == C.TrialStatus.ERROR) if e],
        identifiers={"data_hash": ref.data_hash, "code_revision": code_revision, "trial_code_revision": ref.code_revision,
                     "config_hash": ref.config_hash, "rule_versions": list(ref.rule_versions),
                     "split_id": "spl_" + content_hash(ref.split_spec)[:16], "policy_version": camp.policy.version,
                     "regime_definition": RG.DEFINITION["id"], "retrieval_version": EV.RETRIEVAL_VERSION,
                     "memory_method": MEM.METHOD_VERSION, "cost_profile": prof.profile_id,
                     "execution_rules": "execution.replay: next eligible session, participation cap, lots, settled cash, strict",
                     "seed": ref.seed, "interrupted_trial_ids": list(interrupted or [])},
        created_at=now, origin=camp.origin)


def result_view(result: CP.ExperimentResult, prop: CP.ProposalRecord, packet: EV.EvidencePacket) -> dict[str, Any]:
    """The only thing the critic sees: the allowlisted result plus the earlier items the proposal cited."""
    raw = prop.raw or {}
    cited = [i for i in packet.items if i.item_id in prop.cited]
    return {
        "result_id": result.result_id, "outcome": result.outcome, "failed_checks": result.failed_checks,
        "gates": result.gates, "metrics": result.metrics, "ci_level": 0.9, "regimes": result.regimes,
        "benchmark": result.benchmark,
        "costs": result.costs, "limitations": result.limitations, "sensitivity": result.sensitivity,
        "period": [str(d) for d in result.period] if result.period else None,
        "proposal": {k: raw.get(k, "") for k in ("title", "mechanism", "differs_from", "falsification")},
        "cited_items": [{"item_id": i.item_id, "title": i.title, "outcome": i.outcome, "failed_checks": i.failed_checks,
                         "metrics": i.metrics} for i in cited],
        "cite_ids": [result.result_id] + [i.item_id for i in cited],
        "evidence_use": "development/validation results; validation reused during discovery (adaptively used)",
    }


def checklist_critique(view: dict[str, Any]) -> dict[str, Any]:
    """Deterministic critique computed by software from the view (no model); same output shape as the critic role.
    Every number it writes is copied from the view, and every explanation is labelled untested."""
    m = view.get("metrics") or {}
    fc = set(view.get("failed_checks") or [])
    rid = [view.get("result_id")]
    concerns: list[dict[str, Any]] = []
    expl: list[str] = []
    tests: list[str] = []
    if "net_mean_ci_low" in fc and m.get("net_mean_ci_low") is not None:
        concerns.append({"text": f"The 90% interval of the mean net return per session starts at {_pct(m['net_mean_ci_low'])}, "
                                 "below zero, so the result is consistent with no effect.", "cites": rid})
        expl.append("The signal may be indistinguishable from noise at this sample size (untested).")
        tests.append("Test a risk-adjusted or longer-horizon version of the signal over the same frozen research period "
                     "and compare the interval.")
    if "deflated_sharpe_prob" in fc and m.get("dsr") is not None and m.get("n_trials_search") is not None:
        concerns.append({"text": f"Counting {_f(m['n_trials_search'])} trials, the deflated Sharpe probability is "
                                 f"{_f(m['dsr'])}; the search so far does not support the signal.", "cites": rid})
    if "net_mean_2x_cost" in fc and m.get("net_mean_2x_cost") is not None:
        concerns.append({"text": f"At doubled modeled fees the mean net return per session is {_pct(m['net_mean_2x_cost'])}; "
                                 "the edge does not survive higher fees.", "cites": rid})
        if (m.get("net_mean") or 0) > 0:
            expl.append("Fee drag from frequent rebalancing may explain the shortfall (untested).")
            tests.append("Rebalance half as often and check whether the mean at doubled fees turns positive.")
        else:
            concerns.append({"text": "The mean is already at or below zero before the fee stress, so fees alone do not "
                                     "explain the shortfall.", "cites": rid})
    if view.get("outcome") == "PASSED_CHECKS":
        concerns.append({"text": "Every check passed, but on validation data reused during discovery; this needs "
                                 "prospective confirmation (forward-evidence/1).", "cites": rid})
        tests.append("Confirm prospectively without changing the rules: freeze the final strategy, store each prediction "
                     "before its outcome and score it after the outcome matures (sessions stored late are not new).")
    if view.get("outcome") == "TECHNICAL_ERROR":
        concerns.append({"text": "The run ended in a technical error, so it says nothing about the idea.", "cites": rid})
    if any(r.get("small_sample") for r in (view.get("regimes") or {}).get("rows", [])):
        concerns.append({"text": "At least one regime group is too small to support any explanation.", "cites": rid})
    concerns.append({"text": "Walk-forward validation segments were reused across iterations, so they are not "
                             "independent confirmation.", "cites": rid})
    hi = m.get("net_mean_ci_high")
    assessment = "evidence_contradicts_mechanism" if hi is not None and hi < 0 else "inconclusive"
    return {"concerns": concerns, "alternative_explanations": expl, "further_tests": tests, "assessment": assessment}


def _critique(store: Store, camp: CP.ResearchCampaign, it: int, result: CP.ExperimentResult, prop: CP.ProposalRecord,
              packet: EV.EvidencePacket, critic: Provider | None, budget: RunBudget, run_id: str,
              clock: Callable[[], datetime]) -> CP.CritiqueRecord | None:
    """The critique for this iteration, or None when the critic's request has an unknown outcome (the iteration
    pauses)."""
    cid = "crt_" + content_hash([camp.campaign_id, it])[:20]
    existing = store.get(CP.CritiqueRecord, cid)
    if existing is not None:
        return existing
    view = result_view(result, prop, packet)
    prompt = R.critic_prompt(view)
    passed = result.outcome == "PASSED_CHECKS"
    output, ids, label, flags, pending = _model_call(store, camp, it, CRITIC, critic, budget, run_id, prompt,
                                                     packet.packet_id, clock,
                                                     lambda p: R.critique_experiment(p, budget, view, passed))
    if pending:
        return None
    EV.record_view_exposure(store, camp, result.result_id, list(result.period) if result.period else None, CRITIC, clock())
    if output is not None and output.get("data") is not None:
        d = output["data"]
        status, who, rejected = output.get("status", "OK"), f"{CRITIC} via {label}", list(output.get("rejected") or [])
    else:
        d = checklist_critique(view)
        status, who, rejected = "CHECKLIST", CHECKLIST, []
        d = {**d, "concerns": [c["text"] for c in d["concerns"]]}
    crit = CP.CritiqueRecord(critique_id=cid, campaign_id=camp.campaign_id, iteration=it, result_id=result.result_id,
                             critic=who, status=status, input_digest=content_hash(prompt), concerns=list(d["concerns"]),
                             explanations=list(d.get("alternative_explanations", [])),
                             further_tests=list(d.get("further_tests", [])), assessment=d.get("assessment", "inconclusive"),
                             flags=flags, rejected=rejected, model_call_ids=ids, created_at=clock(), origin=camp.origin)
    with store.tx():
        store.put(crit, id_field="critique_id")
    return crit


# --------------------------------------------------------------------------------------------- the loop
CALL_PENDING = "CALL_OUTCOME_UNKNOWN"


def _paused(it: int, resumed: bool, role: str, flags: list[str]) -> IterationOutcome:
    why = next((f for f in flags if f.startswith(PENDING_FLAGS)), "a model request has an unknown outcome")
    return IterationOutcome(it, resumed, "CALL_PENDING", None,
                            f"{CALL_PENDING}: {role}: {why}. Nothing more is sent for this campaign until the owner "
                            f"records a decision (explore resolve-call --decision retry|abandon)", 0, None, paused=True)


def _iteration(store: Store, ro: Store, camp: CP.ResearchCampaign, it: int, resumed: bool, *, researcher: Provider | None,
               critic: Provider | None, budget: RunBudget, run_id: str, seed: int, code_revision: str,
               clock: Callable[[], datetime]) -> IterationOutcome:
    cid = camp.campaign_id
    # 1. retrieve (a recorded packet is reused, so a restart sees exactly what the first attempt saw)
    packet = next((p for p in EV.packets_for(store, cid) if p.iteration == it), None)
    if packet is None:
        packet = EV.build_packet(ro, camp, it, now=clock())
        EV.record_packet(store, packet, RESEARCHER)
    # 2-3. propose, validate, freeze
    prop = store.get(CP.ProposalRecord, "prp_" + content_hash([cid, it])[:20])
    if prop is None:
        output, ids, label, flags, pending = _model_call(store, camp, it, RESEARCHER, researcher, budget, run_id,
                                                         R.exploratory_prompt(packet), packet.packet_id, clock,
                                                         lambda p: R.propose_from_packet(p, budget, packet))
        if pending:
            return _paused(it, resumed, RESEARCHER, flags)
        prop = validate_proposal(store, camp, it, packet, output, ids, label, flags, clock(), code_revision)
        with store.tx():
            store.put(prop, id_field="proposal_id")
    if prop.status != "ACCEPTED":
        mem = MEM.append_for_iteration(store, camp, prop, None, None, now=clock())
        stop = STOP_FOR.get(prop.status)
        if camp.mode == "competition" and prop.status == "DUPLICATE":
            stop = None   # record the failed attempt and let a later round explore a different proposal
        return IterationOutcome(it, resumed, prop.status, None, stop, 0, mem.memory_id)
    h = _hypothesis(prop, camp, store)
    REG.register_hypothesis(store, h)
    if REG.hypothesis_status(store, h.hypothesis_id) == C.HypothesisStatus.QUEUED:
        REG.set_status(store, h.hypothesis_id, C.HypothesisStatus.FROZEN, "Exploratory loop",
                       f"specification frozen; packet {packet.packet_id}", camp.origin)
    # 4. run (a completed run is reused; an interrupted one stays on record and is attempted again)
    result = next((r for r in CP.results(store, cid) if r.iteration == it), None)
    written = 0
    if result is None:
        runs = EV._runs([t for t in REG.family_trials(store, prop.family) if t.hypothesis_id == h.hypothesis_id])
        done = next((r for r in reversed(runs) if (r[-1].config or {}).get("stage") in ("walk_forward_selection", "setup")), None)
        oos = None
        if done is None:
            u = CP.usage(store, camp)
            needed = len(EV.strategy_variants((prop.run_config or {}).get("params"), (prop.run_config or {}).get("grid"))) + 1
            stop = CP.budget_stop(u, camp.budgets)
            if stop and not stop.startswith("BUDGET_RUNTIME"):
                stop = None                        # only runtime and trials can stop an accepted experiment here
            if stop is None and needed > camp.budgets.max_trials - u["trials"]:
                stop = (f"BUDGET_TRIALS: the run needs {needed} trial attempts; "
                        f"{camp.budgets.max_trials - u['trials']} remain")
            if stop:
                mem = MEM.append_for_iteration(store, camp, prop, None, None, now=clock())
                return IterationOutcome(it, resumed, prop.status, "NOT_RUN", stop, 0, mem.memory_id)
            REG.set_status(store, h.hypothesis_id, C.HypothesisStatus.EVALUATING, "Quant Evaluator",
                           f"exploratory loop, attempt {len(runs) + 1}", camp.origin)
            out = RN.run_hypothesis(ro, store, h, config=dict(prop.run_config), seed=seed, code_revision=code_revision,
                                    gate_spec=camp.gate_spec)
            done, oos, written = out.trials, out.oos_returns, len(out.trials)
            attempt = len(runs) + 1
        else:
            attempt = runs.index(done) + 1
        earlier = [t.trial_id for r in runs for t in r
                   if (r[-1].config or {}).get("stage") not in ("walk_forward_selection", "setup")]
        result = _result(ro, camp, prop, done, oos, attempt, code_revision, clock(), interrupted=earlier)
        with store.tx():
            store.put(result, id_field="result_id")
    new_status = C.HypothesisStatus.RESEARCH_CANDIDATE if result.outcome == "PASSED_CHECKS" else C.HypothesisStatus.REJECTED
    if REG.hypothesis_status(store, h.hypothesis_id) != new_status:
        REG.set_status(store, h.hypothesis_id, new_status, "Exploratory loop",
                       "passed checks on adaptively reused validation data; needs fresh confirmation; not approvable as is"
                       if result.outcome == "PASSED_CHECKS" else result.outcome.lower().replace("_", " "), camp.origin)
    # 5. critique, 6. memory
    crit = _critique(store, camp, it, result, prop, packet, critic, budget, run_id, clock)
    if crit is None:
        return _paused(it, resumed, CRITIC, [])
    mem = MEM.append_for_iteration(store, camp, prop, result, crit, now=clock())
    # 7. decide: budgets are checked before the next iteration
    return IterationOutcome(it, resumed, prop.status, result.outcome, None, written, mem.memory_id)


def run_campaign(store: Store, campaign_id: str, *, iterations: int | None = None, researcher: Provider | None = None,
                 critic: Provider | None = None, ai_budget: RunBudget | None = None, code_revision: str = "unknown",
                 allowed_origins: set[C.Origin] | None = None, seed: int = 0,
                 clock: Callable[[], datetime] = utcnow) -> LoopReport:
    """Run up to ``iterations`` (default: the campaign's ``iterations_per_run``) bounded iterations."""
    if not store.writable:
        raise PermissionError("the loop needs the controlled writer")
    camp = store.get(CP.ResearchCampaign, campaign_id)
    if camp is None:
        raise KeyError(f"unknown campaign {campaign_id}")
    n = int(iterations if iterations is not None else camp.budgets.iterations_per_run)
    if n < 1:
        raise ValueError("iterations must be at least 1")
    budget = ai_budget or RunBudget(camp.budgets.max_model_calls, 400_000, 60_000, Decimal("1"))
    report = LoopReport(campaign_id, "lrun_" + uuid.uuid4().hex[:16])
    CP.append_event(store, camp, "RUN_STARTED", at=clock(),
                    detail={"run_id": report.run_id, "iterations": n, "researcher": getattr(researcher, "name", "none"),
                            "critic": getattr(critic, "name", "none")})
    stop = prerequisites(store, camp, allowed_origins)
    pend = CP.pending_call(store, camp) if stop is None else None
    if pend is not None:
        stop = (f"{CALL_PENDING}: {pend.role} request {pend.attempt_id} (iteration {pend.iteration}) was sent and its "
                f"outcome was never recorded or is unknown; it may have been processed and billed. Nothing more is sent "
                f"until the owner records a decision (explore resolve-call --decision retry|abandon)")
    ro = Store.open_readonly(store.path) if stop is None else None
    try:
        while stop is None and len(report.iterations) < n:
            # Budgets gate new iterations. An open (interrupted) iteration is still stopped by the runtime budget, but
            # not by the proposal, trial or model-request counts it may already have used: its stored outputs are
            # replayed, and any new request, trial or run inside it is checked against those budgets again there.
            stop = CP.budget_stop(CP.usage(store, camp), camp.budgets)
            if stop and CP.iteration_state(store, camp.campaign_id)["open"] is not None \
                    and not stop.startswith("BUDGET_RUNTIME"):
                stop = None
            if stop:
                break
            read_view = ro
            if camp.mode == "competition":
                ro.conn.execute("BEGIN")
                read_view = pin_home_profiles(ro)
                end = camp.policy.final_end or camp.policy.research_end
                if RN.competition_input_digest(read_view, camp.origin, camp.base_config, end) != camp.policy.input_digest:
                    stop = "PREREQUISITE: frozen competition replay inputs changed"
                    break
            it, resumed = _begin(store, camp, clock)
            t0 = clock()
            try:
                out = _iteration(store, read_view, camp, it, resumed, researcher=researcher, critic=critic, budget=budget,
                                 run_id=report.run_id, seed=seed, code_revision=code_revision, clock=clock)
            except Exception as e:  # noqa: BLE001 - recorded; KeyboardInterrupt/SystemExit leave the iteration resumable
                out = IterationOutcome(it, resumed, "LOOP_ERROR", None, f"LOOP_ERROR: {type(e).__name__}: {e}", 0, None)
                CP.append_event(store, camp, "ITERATION_FINISHED", iteration=it, at=clock(),
                                detail={"elapsed_s": (clock() - t0).total_seconds(), "decision": "stop",
                                        "stop_reason": out.stop, "trace": traceback.format_exc()[-1500:],
                                        "resumed": resumed})
                report.iterations.append(out)
                stop = out.stop
                break
            finally:
                if ro.conn.in_transaction:
                    ro.conn.rollback()
            if out.paused:
                CP.append_event(store, camp, "ITERATION_PAUSED", iteration=it, at=clock(),
                                detail={"elapsed_s": (clock() - t0).total_seconds(), "stop_reason": out.stop,
                                        "resumed": resumed})
                report.iterations.append(out)
                stop = out.stop
                break
            CP.append_event(store, camp, "ITERATION_FINISHED", iteration=it, at=clock(),
                            detail={"elapsed_s": (clock() - t0).total_seconds(), "proposal_status": out.proposal_status,
                                    "outcome": out.outcome, "decision": "stop" if out.stop else "continue",
                                    "stop_reason": out.stop, "trials_written": out.trials_written,
                                    "memory_id": out.memory_id, "resumed": resumed})
            report.iterations.append(out)
            stop = out.stop
    except BaseException as e:
        CP.append_event(store, camp, "RUN_STOPPED", at=clock(),
                        detail={"run_id": report.run_id, "reason": f"INTERRUPTED: {type(e).__name__}: {e}",
                                "trace": traceback.format_exc()[-800:]})
        raise
    finally:
        if ro is not None:
            ro.close()
    report.stop_reason = stop or "ITERATIONS_DONE"
    CP.append_event(store, camp, "RUN_STOPPED", at=clock(), detail={"run_id": report.run_id, "reason": report.stop_reason})
    report.usage = CP.usage(store, camp)
    report.final_status = CP.final_test_status(store, camp)
    return report


# ------------------------------------------------------------------------------------------------- demo
DEMO_SOURCES = [{
    "source_id": "jegadeesh-titman-1993",
    "citation": "Jegadeesh and Titman (1993), Returns to Buying Winners and Selling Losers, Journal of Finance",
    "text": "Literature pointer, not verified by this lab: in US data, stocks with high returns over the previous months "
            "tended to keep outperforming over the following months (cross-sectional momentum). Whether anything like "
            "this holds on EGX is untested.",
}]


def demo_campaign(store: Store, *, title: str = "DEMO momentum exploration", now: datetime | None = None,
                  budgets: CP.Budgets | None = None, final_sessions: int = 60) -> CP.ResearchCampaign:
    """A labelled DEMO campaign over the fictional demo data (software demonstration, not evidence)."""
    return CP.create_campaign(
        store, title=title, origin=C.Origin.DEMO, final_sessions=final_sessions,
        objective="Demonstrate the exploratory loop on fictional data: test cross-sectional momentum and let the "
                  "recorded evidence choose each next experiment.",
        base_config={"knowledge": "available", "allow_rule_origins": ["FIXTURE", "DEMO"], "n_folds": 3, "min_train": 60,
                     "n_boot": 300}, budgets=budgets, seed_sources=DEMO_SOURCES, created_by="demo", now=now)


__all__ = ["run_campaign", "resolve_call", "validate_proposal", "result_view", "checklist_critique", "prerequisites", "demo_campaign",
           "LoopReport", "IterationOutcome", "DEMO_SOURCES"]
