"""Exploratory research campaigns: a frozen evaluation policy, persisted budgets and the loop's own records.

A campaign is created before its first experiment and is never edited (an append-only record). It freezes:

* **The research period.** Every result a researcher or critic may see ends on or before ``policy.research_end``.
  Inside that period the purged walk-forward test segments act as research validation. They are reused across
  iterations, so they are *adaptively used* evidence and never independent confirmation.
* **The final period:** the sessions after ``research_end``. If any earlier record already observed them (any campaign,
  family name, strategy name or data revision of the same market and data origin), they cannot be called untouched.
  The campaign is then frozen FORWARD_ONLY: confirmation must be prospective under ``research.prospective``
  (``forward-evidence/1``). Campaign creation is not that freeze, and an old session stored late is not new evidence.
  The loop never evaluates the final period.
* **Budgets** for proposals, trial attempts, model requests and runtime. Usage is always counted from append-only
  records (proposals, trials, iteration events, and the attempt journal of ``agents.attempts``), so a restart cannot
  reset it. ``max_model_calls`` counts *physical* provider requests: each one is reserved durably before it is sent,
  and failed, refused, invalid and unresolved requests all count. Logical role calls (one per role per iteration) are
  reported separately.

Records written here go through the single controlled writer (``Store.put``: append-only, idempotent, a changed
payload under an existing id raises). See ``research.evidence`` for the boundary and ``research.loop`` for the cycle.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from egxlab import contracts as C
from egxlab.contracts import Record, content_hash, utcnow
from egxlab.db.store import Store
from egxlab.marketdata import sessions as market_sessions
from egxlab.research import registry as REG

POLICY_VERSION = "exploratory-boundary/1"
MARKET = "EGX"

# runner settings a campaign may freeze; the loop adds the strategy itself and the pinned research end
BASE_CONFIG_KEYS = ("knowledge", "allow_rule_origins", "required_cost_rules", "n_folds", "min_train", "label_horizon",
                    "embargo", "block_len", "n_boot", "ci_level", "cost_stress", "periods_per_year", "initial_cash",
                    "cost_profile", "broker", "broker_plan")


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EvaluationPolicy(Frozen):
    """The campaign's frozen evaluation boundary. ``forward_from`` is the campaign's creation time, kept under its original
    field name so stored policies load unchanged. It does not start prospective evaluation: under ``forward-evidence/1``
    that needs the final strategy freeze, a prediction stored before its outcome and a score after the outcome matured."""

    research_end: date
    final_start: date | None                 # first stored session after research_end when frozen (None: none yet)
    final_end: date | None                   # last stored session when frozen
    final_kind: Literal["WITHHELD_HISTORY", "FORWARD_ONLY"]
    forward_from: datetime                   # campaign creation time (see the class docstring); never a freeze
    exposure_at_freeze: list[str] = Field(default_factory=list)
    validation: str = ("purged walk-forward test segments inside the research period, reused across iterations: "
                       "adaptively used evidence, not independent confirmation")
    final_access: str = "never by the exploratory loop; researchers and critics never receive final-period results"
    version: str = POLICY_VERSION
    source_before: date | None = None          # competition sources must predate this session
    input_digest: str | None = None            # frozen replay inputs through the final stored date


class Budgets(Frozen):
    max_proposals: int = 9
    max_trials: int = 40
    max_model_calls: int = 18
    max_runtime_s: int = 3600
    max_variants: int = 3
    iterations_per_run: int = 3


class ResearchCampaign(Record):
    campaign_id: str
    title: str
    objective: str
    market: str = MARKET
    origin: C.Origin
    mode: Literal["exploratory", "competition"] = "exploratory"
    universe: str = "identity.master.universe(LISTED) at each rebalance session"
    base_config: dict[str, Any]
    gate_spec: REG.GateSpec
    policy: EvaluationPolicy
    budgets: Budgets
    seed_sources: list[dict[str, str]] = Field(default_factory=list)      # {source_id, citation, text}
    created_at: datetime
    created_by: str


EventKind = Literal["RUN_STARTED", "RUN_STOPPED", "ITERATION_STARTED", "ITERATION_INTERRUPTED", "ITERATION_FINISHED",
                    "ITERATION_PAUSED", "BASE_SELECTED"]


class CampaignEvent(Record):
    event_id: str
    campaign_id: str
    kind: EventKind
    iteration: int | None = None
    at: datetime
    detail: dict[str, Any] = Field(default_factory=dict)
    origin: C.Origin


class ModelCallRecord(Record):
    """One *logical* role call (researcher or critic, one per iteration), written once it is complete. Its physical
    requests are the ``agents.attempts`` records listed in ``attempt_ids``; those, not this record, are what the
    model-call budget counts. ``accounting`` 0 marks a record written before the attempt journal existed (usage is then
    reconstructed from this record alone, see ``legacy_attempted``)."""

    call_id: str
    campaign_id: str
    iteration: int
    role: str
    attempt: int
    provider: str                             # the provider asked (journal records: never relabelled)
    model: str | None
    status: str                               # OK | MOCK | UNAVAILABLE | REJECTED
    input_digest: str                         # sha256 of the exact prompt text
    packet_id: str | None = None
    output: dict[str, Any] | None = None
    input_tokens: int | None = None           # actual provider usage; None = unknown (never estimated here)
    output_tokens: int | None = None
    cost_usd: str | None = None
    usage_known: bool = False
    flags: list[str] = Field(default_factory=list)
    at: datetime
    origin: C.Origin
    attempt_ids: list[str] = Field(default_factory=list)
    accounting: int = 0                       # 1 = attempt journal (agents.attempts); 0 = before it


class ExposureRecord(Record):
    """Which result periods a packet showed to a researcher. Exposure is per market and data origin, not per family."""

    exposure_id: str
    campaign_id: str
    packet_id: str
    market: str
    origin: C.Origin
    recipient: str
    periods: list[list[date]]
    at: datetime


ProposalStatus = Literal["ACCEPTED", "BLOCKED_UNSUPPORTED", "BLOCKED_DATA_UNAVAILABLE", "DUPLICATE", "REJECTED_INVALID",
                         "NO_PROPOSAL", "PROPOSER_UNAVAILABLE", "NOT_RUN_BUDGET"]


class ProposalRecord(Record):
    proposal_id: str
    campaign_id: str
    iteration: int
    packet_id: str
    memory_versions: list[str]                # memory entry ids (exact versions) the packet carried
    proposer: str
    model_call_ids: list[str]
    raw: dict[str, Any] | None
    status: ProposalStatus
    reasons: list[str] = Field(default_factory=list)
    cited: list[str] = Field(default_factory=list)
    kind: Literal["new", "variant", "replication", "retry"] | None = None
    hypothesis_id: str | None = None
    family: str | None = None                 # assigned by software from the expression structure, never by the agent
    structure_key: str | None = None
    strategy_key: str | None = None
    parent_hypothesis: str | None = None
    parent_item: str | None = None
    variant_of: list[str] = Field(default_factory=list)
    replication_of: list[str] = Field(default_factory=list)
    duplicate_of: list[str] = Field(default_factory=list)
    required_data: list[str] = Field(default_factory=list)
    data_hash: str | None = None              # the research-period data the proposal was checked against
    run_config: dict[str, Any] | None = None
    created_at: datetime
    origin: C.Origin


class ExperimentResult(Record):
    """What software measured for one experiment, restricted to development and validation results."""

    result_id: str
    campaign_id: str
    iteration: int
    hypothesis_id: str
    selection_trial_id: str | None
    trial_ids: list[str]                      # every trial written by this run (variants, errors, the selection)
    run_attempt: int                          # 1 + earlier interrupted attempts for this hypothesis
    outcome: Literal["PASSED_CHECKS", "FAILED_CHECKS", "TECHNICAL_ERROR"]
    gates: list[dict[str, Any]]
    failed_checks: list[str]
    metrics: dict[str, float | None]
    period: list[date] | None
    oos_period: list[date] | None
    regimes: dict[str, Any]
    benchmark: dict[str, Any]
    sensitivity: list[dict[str, Any]]
    costs: dict[str, Any]
    limitations: list[str]
    technical_errors: list[str]
    identifiers: dict[str, Any]
    created_at: datetime
    origin: C.Origin


class CritiqueRecord(Record):
    critique_id: str
    campaign_id: str
    iteration: int
    result_id: str | None
    critic: str
    status: Literal["OK", "MOCK", "CHECKLIST", "UNAVAILABLE", "REJECTED"]
    input_digest: str
    concerns: list[str]
    explanations: list[str]
    further_tests: list[str]
    assessment: str
    flags: list[str] = Field(default_factory=list)
    rejected: list[dict[str, Any]] = Field(default_factory=list)
    model_call_ids: list[str] = Field(default_factory=list)
    created_at: datetime
    origin: C.Origin


# ------------------------------------------------------------------------------------------------- creation
def default_base_config(origin: C.Origin) -> dict[str, Any]:
    real = origin == C.Origin.REAL
    return {"knowledge": "recorded" if real else "available",
            "allow_rule_origins": ["REAL"] if real else ["FIXTURE", "DEMO"],
            "n_folds": 4, "min_train": 60, "n_boot": 500, "cost_profile": "owner-flat-egp2"}


def create_campaign(store: Store, *, title: str, objective: str, origin: C.Origin, research_end: date | None = None,
                    final_sessions: int | None = None, base_config: dict[str, Any] | None = None,
                    gate_spec: REG.GateSpec | None = None, budgets: Budgets | None = None,
                    seed_sources: list[dict[str, str]] | None = None, created_by: str = "owner",
                    now: datetime | None = None, competition: bool = False) -> ResearchCampaign:
    """Freeze a campaign before its first experiment. Exactly one of ``research_end`` / ``final_sessions``."""
    from egxlab.research import evidence as EV

    if (research_end is None) == (final_sessions is None):
        raise ValueError("give exactly one of research_end or final_sessions")
    cfg = {**default_base_config(origin), **(base_config or {})}
    unknown = set(cfg) - set(BASE_CONFIG_KEYS)
    if unknown:
        raise ValueError(f"base_config keys not allowed: {sorted(unknown)}")
    cal = market_sessions(store, origins=[origin])
    if len(cal) < 2:
        raise ValueError(f"no {origin.value} price bars: a campaign needs stored sessions to freeze its periods")
    if final_sessions is not None:
        if not 0 <= final_sessions < len(cal) - 1:
            raise ValueError("final_sessions must leave at least two research sessions")
        end = cal[len(cal) - 1 - final_sessions]
    else:
        prior = [d for d in cal if d <= research_end]
        if len(prior) < 2:
            raise ValueError(f"research_end {research_end} leaves fewer than 2 {origin.value} sessions")
        end = prior[-1]
    sources = list(seed_sources or [])
    if competition:
        if not sources:
            raise ValueError("competition needs at least one dated strategy source")
        source_ids: set[str] = set()
        for source in sources:
            missing = [key for key in ("source_id", "citation", "text", "available_on")
                       if not isinstance(source.get(key), str) or not source[key].strip()]
            if missing:
                raise ValueError(f"competition source is missing {', '.join(missing)}")
            source_id = source["source_id"]
            if source_id in source_ids:
                raise ValueError(f"duplicate competition source ID: {source_id}")
            source_ids.add(source_id)
            available_on = date.fromisoformat(source["available_on"])
            if available_on >= cal[0]:
                raise ValueError(f"competition source {source_id} must predate the first replay session {cal[0]}")
    after = [d for d in cal if d > end]
    now = now or utcnow()
    reasons = EV.exposure_reasons(store, MARKET, origin, after[0], after[-1], cal) if after else []
    kind = "WITHHELD_HISTORY" if after and not reasons else "FORWARD_ONLY"
    input_digest = None
    if competition:
        from egxlab.research.runner import competition_input_digest

        input_digest = competition_input_digest(store, origin, cfg, after[-1] if after else end)
    policy = EvaluationPolicy(research_end=end, final_start=after[0] if after else None, final_end=after[-1] if after else None,
                              final_kind=kind, forward_from=now, exposure_at_freeze=reasons,
                              source_before=cal[0] if competition else None, input_digest=input_digest)
    identity = [title, origin.value, end.isoformat(), now.isoformat()]
    if competition:
        identity.extend(["competition", cfg, sources, policy.model_dump(mode="json")])
    cid = "cmp_" + content_hash(identity)[:16]
    camp = ResearchCampaign(campaign_id=cid, title=title, objective=objective, origin=origin, base_config=cfg,
                            mode="competition" if competition else "exploratory",
                            gate_spec=gate_spec or REG.GateSpec(gate_spec_id="campaign-default", origin=origin),
                            policy=policy, budgets=budgets or Budgets(), seed_sources=sources,
                            created_at=now, created_by=created_by)
    with store.tx():
        store.put(camp, id_field="campaign_id")
    return camp


def campaigns(store: Store) -> list[ResearchCampaign]:
    return store.query(ResearchCampaign)


def _by_campaign(store: Store, cls: type, cid: str) -> list:
    return store.query(cls, where="json_extract(payload,'$.campaign_id')=?", params=(cid,))


def events(store: Store, cid: str) -> list[CampaignEvent]:
    """Campaign events by time, ties broken by insertion order (never by hashed ids, which would reorder events written
    in one clock tick)."""
    rows = store.conn.execute("SELECT payload FROM docs WHERE kind='CampaignEvent' AND json_extract(payload,'$.campaign_id')=? "
                              "ORDER BY rowid", (cid,)).fetchall()
    return sorted((CampaignEvent.model_validate_json(r[0]) for r in rows), key=lambda e: e.at)


def proposals(store: Store, cid: str) -> list[ProposalRecord]:
    return sorted(_by_campaign(store, ProposalRecord, cid), key=lambda p: p.iteration)


def results(store: Store, cid: str) -> list[ExperimentResult]:
    return sorted(_by_campaign(store, ExperimentResult, cid), key=lambda r: r.iteration)


def critiques(store: Store, cid: str) -> list[CritiqueRecord]:
    return sorted(_by_campaign(store, CritiqueRecord, cid), key=lambda r: r.iteration)


def model_calls(store: Store, cid: str) -> list[ModelCallRecord]:
    return sorted(_by_campaign(store, ModelCallRecord, cid), key=lambda m: (m.iteration, m.role, m.attempt))


def append_event(store: Store, camp: ResearchCampaign, kind: EventKind, *, iteration: int | None = None,
                 detail: dict[str, Any] | None = None, at: datetime | None = None) -> CampaignEvent:
    at = at or utcnow()
    ev = CampaignEvent(event_id="cev_" + content_hash([camp.campaign_id, kind, iteration, at.isoformat(), detail or {}])[:20],
                       campaign_id=camp.campaign_id, kind=kind, iteration=iteration, at=at, detail=detail or {},
                       origin=camp.origin)
    with store.tx():
        store.put(ev, id_field="event_id")
    return ev


# ---------------------------------------------------------------------------------------------- accounting
def campaign_hypothesis_ids(store: Store, cid: str) -> list[str]:
    return [p.hypothesis_id for p in proposals(store, cid) if p.hypothesis_id]


def campaign_trials(store: Store, cid: str) -> list[C.TrialRecord]:
    hids = set(campaign_hypothesis_ids(store, cid))
    if not hids:
        return []
    marks = ",".join("?" * len(hids))
    return store.query(C.TrialRecord, where=f"json_extract(payload,'$.hypothesis_id') IN ({marks})", params=tuple(sorted(hids)))


def iteration_state(store: Store, cid: str) -> dict[str, Any]:
    started: dict[int, datetime] = {}
    finished: dict[int, CampaignEvent] = {}
    for e in events(store, cid):
        if e.kind == "ITERATION_STARTED":
            started[e.iteration] = e.at
        elif e.kind == "ITERATION_FINISHED":
            finished[e.iteration] = e
    open_its = sorted(set(started) - set(finished))
    return {"started": sorted(started), "finished": finished, "open": open_its[-1] if open_its else None,
            "next": (max(started) + 1) if started else 1}


def attempt_scope(cid: str, iteration: int) -> str:
    return f"campaign:{cid}/iteration:{iteration}"


def attempts(store: Store, cid: str) -> list:
    from egxlab.agents import attempts as AT

    return AT.attempts_where(store, "json_extract(payload,'$.campaign_id')=?", (cid,))


OFFLINE_PROVIDERS = ("fixture", "mock")       # labelled offline providers: counted as requests, never billed


def legacy_attempted(m: ModelCallRecord) -> bool:
    """A record written before the attempt journal counts as one request when a provider was asked. Records then
    relabelled a request whose cost check failed after the response as provider "none" (review F2); a stored cost or
    known usage shows that a request was made, so those are counted too."""
    return m.accounting == 0 and (m.provider != "none" or m.cost_usd is not None or m.usage_known)


def usage(store: Store, camp: ResearchCampaign) -> dict[str, Any]:
    """Budget usage counted from append-only records (never from a counter a restart could reset).

    ``model_calls`` is the number of physical provider requests: journal reservations (written before sending, so
    failed, refused, invalid and unresolved requests all count) plus requests recorded before the journal existed."""
    from egxlab.agents import attempts as AT

    cid = camp.campaign_id
    evs = events(store, cid)
    runtime = 0.0
    for e in evs:
        if e.kind in ("ITERATION_FINISHED", "ITERATION_INTERRUPTED", "ITERATION_PAUSED"):
            runtime += float(e.detail.get("elapsed_s", 0.0))
    logical = model_calls(store, cid)
    legacy = [m for m in logical if legacy_attempted(m)]
    atts = attempts(store, cid)
    outs = [AT.outcome_of(store, a.attempt_id) for a in atts]
    billable = [(a, o) for a, o in zip(atts, outs) if not a.is_mock]
    known = [o for _, o in billable if o is not None and o.usage_known]
    costs = [o.cost_usd for _, o in billable if o is not None and o.cost_usd is not None]
    legacy_mock = [m for m in legacy if m.provider in OFFLINE_PROVIDERS]      # old fixture/mock records: not billed
    legacy_billable = [m for m in legacy if m.provider not in OFFLINE_PROVIDERS]
    legacy_known = [m for m in legacy_billable if m.usage_known]
    trials = campaign_trials(store, cid)
    st = iteration_state(store, cid)
    return {"proposals": len(proposals(store, cid)), "trials": len(trials), "model_calls": len(atts) + len(legacy),
            "role_calls": len(logical), "model_requests_unresolved": sum(1 for o in outs if o is None),
            "model_requests_outcome_unknown": sum(1 for o in outs if o is not None and o.outcome == "OUTCOME_UNKNOWN"),
            "model_request_outcomes": _count(("UNRESOLVED" if o is None else o.outcome) for o in outs),
            "model_usage": {"requests_with_known_usage": len(known) + len(legacy_known),
                            "requests_with_unknown_usage": len(billable) - len(known) + len(legacy_billable)
                            - len(legacy_known),
                            "fixture_or_mock_requests": len(atts) - len(billable) + len(legacy_mock),
                            "input_tokens_known": sum(o.input_tokens for o in known)
                            + sum(m.input_tokens or 0 for m in legacy_known),
                            "output_tokens_known": sum(o.output_tokens for o in known)
                            + sum(m.output_tokens or 0 for m in legacy_known),
                            "cost_usd_known": str(sum((Decimal(c) for c in costs + [m.cost_usd for m in legacy
                                                                                   if m.cost_usd]), Decimal(0)))},
            "runtime_s": round(runtime, 3), "iterations_started": len(st["started"]),
            "iterations_finished": len(st["finished"]), "experiments_run": len(results(store, cid)),
            "trial_statuses": _count(t.status.value for t in trials)}


def pending_call(store: Store, camp: ResearchCampaign):
    """The open iteration's latest request whose outcome is unknown and that has no owner decision, or None. While it
    exists the loop sends nothing more for the campaign: the request may already have been processed and billed."""
    from egxlab.agents import attempts as AT

    st = iteration_state(store, camp.campaign_id)
    if st["open"] is None:
        return None
    scope = attempt_scope(camp.campaign_id, st["open"])
    by_role: dict[str, list] = {}
    for a in attempts(store, camp.campaign_id):
        if a.scope == scope:
            by_role.setdefault(a.role, []).append(a)
    for atts in by_role.values():
        a = AT.head(atts)                     # by sequence and retry links, never by clock
        if a is not None and AT.is_open(store, a) and AT.decision_of(store, a.attempt_id) is None:
            return a
    return None


def attempted_models(store: Store, camp: ResearchCampaign) -> list[str]:
    """``provider:model`` of every request actually attempted for the campaign, whatever its outcome."""
    seen = {f"{a.provider}:{a.model}" for a in attempts(store, camp.campaign_id)}
    for m in model_calls(store, camp.campaign_id):
        if legacy_attempted(m):
            seen.add(f"{m.provider}:{m.model}" if m.provider != "none" else f"unrecorded-provider:{m.model}")
    return sorted(seen)


def _count(xs) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def budget_stop(u: dict[str, Any], b: Budgets) -> str | None:
    if u["proposals"] >= b.max_proposals:
        return f"BUDGET_PROPOSALS: {u['proposals']} of {b.max_proposals} proposals used"
    if u["trials"] >= b.max_trials:
        return f"BUDGET_TRIALS: {u['trials']} of {b.max_trials} trial attempts used"
    if u["model_calls"] >= b.max_model_calls:
        return f"BUDGET_MODEL_CALLS: {u['model_calls']} of {b.max_model_calls} model calls used"
    if u["runtime_s"] >= b.max_runtime_s:
        return f"BUDGET_RUNTIME: {u['runtime_s']:.0f} s of {b.max_runtime_s} s used"
    return None


# ------------------------------------------------------------------------------------------ research base
def select_base(store: Store, camp: ResearchCampaign, memory_id: str, *, by: str, reason: str) -> CampaignEvent:
    """Choose which earlier experiment the next proposal builds on (a research rollback). This touches only the
    research lane: approvals, the daily strategy and the ledger are not read or written."""
    from egxlab.research import memory as MEM

    if camp.mode == "competition":
        raise ValueError("competition research bases are selected by the research loop")
    entry = MEM.get(store, memory_id)
    if entry is None or entry.campaign_id != camp.campaign_id:
        raise ValueError(f"memory entry {memory_id} is not part of campaign {camp.campaign_id}")
    if not reason.strip() or not by.strip():
        raise ValueError("a base selection needs who and why")
    return append_event(store, camp, "BASE_SELECTED", detail={"memory_id": memory_id, "entry_key": entry.entry_key,
                                                             "by": by, "reason": reason})


def selected_base(store: Store, cid: str) -> str | None:
    sel = [e for e in events(store, cid) if e.kind == "BASE_SELECTED"]
    return sel[-1].detail["entry_key"] if sel else None


# ------------------------------------------------------------------------------------------ final period
NO_PRIOR_KNOWLEDGE_PROVIDERS = frozenset({"none", "fixture", "mock"})


def model_knowledge_reasons(store: Store, camp: ResearchCampaign) -> list[str]:
    """A pretrained model consulted on REAL data may already know the withheld period from its training data. Its
    training cutoff is not recorded here, so the period cannot be established as unseen (DEMO data is fictional)."""
    if camp.origin != C.Origin.REAL:
        return []
    # every attempted request counts, including failed and unresolved ones: the prompt reached (or may have reached) it
    models = [x for x in attempted_models(store, camp) if x.split(":", 1)[0] not in NO_PRIOR_KNOWLEDGE_PROVIDERS]
    return [f"MODEL_KNOWLEDGE: {x} was consulted and its training data may include the withheld sessions (training "
            f"cutoff not recorded)" for x in models]


def confirmation_text(campaign_created: datetime) -> str:
    """How a result could still be confirmed (the prospective contract of ``research.prospective``)."""
    from egxlab.research.prospective import CONTRACT_VERSION

    return (f"prospectively only ({CONTRACT_VERSION}): freeze the final strategy, store each prediction before its outcome "
            f"from inputs already held, and score it after the outcome matures. Sessions that happened before the freeze "
            f"are not new evidence even if they are stored later, and the campaign's creation "
            f"({campaign_created.isoformat()}) is not the freeze")


def final_test_status(store: Store, camp: ResearchCampaign) -> dict[str, Any]:
    """Whether the frozen final period can still be described as untouched. Exposure is checked across every
    campaign, family name, strategy name and data revision of the same market and origin."""
    from egxlab.research import evidence as EV
    from egxlab.research import provenance as PV

    p = camp.policy
    fresh = confirmation_text(p.forward_from)
    # selection independence (how the idea was chosen, outside this application) is reported apart from data access
    selection = PV.assess(store, "campaign", camp.campaign_id, (p.final_start, p.final_end), camp.origin)
    if p.final_kind == "FORWARD_ONLY":
        why = p.exposure_at_freeze or (["no stored sessions followed the research period when the campaign was frozen"])
        return {"status": "FORWARD_ONLY", "untouched": False, "reasons": why, "confirmation": fresh,
                "data_access": list(p.exposure_at_freeze), "model_knowledge": [], "selection": selection}
    cal = market_sessions(store, origins=[camp.origin])
    data_access = EV.exposure_reasons(store, camp.market, camp.origin, p.final_start, p.final_end, cal)
    knowledge = model_knowledge_reasons(store, camp)
    reasons = data_access + knowledge + selection["reasons"]
    parts = {"data_access": data_access, "model_knowledge": knowledge, "selection": selection}
    if not reasons:
        return {"status": "UNTOUCHED", "untouched": True, "reasons": [],
                "confirmation": f"the withheld sessions {p.final_start} to {p.final_end}, evaluated once, outside the loop",
                **parts}
    unknown_only = all(r.startswith(("UNKNOWN_PROVENANCE", "MODEL_KNOWLEDGE", "SELECTION_UNKNOWN")) for r in reasons)
    return {"status": "CANNOT_ESTABLISH" if unknown_only else "PREVIOUSLY_EXPOSED", "untouched": False,
            "reasons": reasons, "confirmation": fresh, **parts}


__all__ = ["ResearchCampaign", "EvaluationPolicy", "Budgets", "CampaignEvent", "ModelCallRecord", "ExposureRecord",
           "ProposalRecord", "ExperimentResult", "CritiqueRecord", "create_campaign", "campaigns", "events", "proposals",
           "results", "critiques", "model_calls", "append_event", "usage", "budget_stop", "iteration_state",
           "attempt_scope", "attempts", "legacy_attempted", "pending_call", "attempted_models",
           "select_base", "selected_base", "final_test_status", "campaign_trials", "POLICY_VERSION"]
