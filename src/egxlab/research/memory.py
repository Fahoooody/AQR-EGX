"""Evidence-linked research memory.

A memory entry does not duplicate the trial ledger. It references the records an iteration produced:
* the proposal (with the exact evidence packet and memory versions that informed it);
* the experiment result and every trial;
* the critique.

It then keeps three things apart:

* **observation**: what software measured. It is derived only from the referenced ``ExperimentResult`` or
  ``ProposalRecord``. It cannot be written by hand, and ``verify`` re-derives it;
* **interpretation**: the critic's concerns and proposed explanations, always ``UNTESTED``;
* **next step**: the tests that could support or contradict an explanation, always ``PROPOSED``.

**Versions.** A correction appends a new version with ``supersedes`` and a reason. The measured observation cannot
change, because it is re-derived from the same records. Earlier versions, conflicting findings and unsuccessful
attempts are all kept.

**Integrity: what it is and is not.**
* **Write path.** Entries go through the single controlled writer (``Store.put``, under the writer lock). The id is
  deterministic, and the same id with a different payload raises ``IdempotencyConflict``.
* **Database triggers.** The ``docs`` table refuses UPDATE and DELETE.
* **Hash chain.** Each entry carries ``seq`` and the ``prev_hash`` of the entry before it, forming a SHA-256 chain.
  ``verify`` checks the chain and the payload hashes, and re-derives every observation.

None of this is administrator-proof. Someone with write access to the database file can drop the triggers, rewrite
entries and recompute every hash. That is only detectable against chain heads kept elsewhere, so record ``head()`` in
the checkpoint log (``ops.backup.checkpoint``) and keep that log off this machine.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import Field

from egxlab import contracts as C
from egxlab.contracts import Record, content_hash, utcnow
from egxlab.db.store import GENESIS, Store
from egxlab.research import campaign as CP

METHOD_VERSION = "research-memory/1"
CHECK_NAMES = {"deflated_sharpe_prob": "deflated Sharpe test", "net_mean_ci_low": "interval of the after-fee mean above zero",
               "net_mean_2x_cost": "still positive at doubled fees", "oos_sessions": "enough out-of-sample sessions",
               "max_drawdown": "largest fall within the limit"}


class Observation(CP.Frozen):
    author: Literal["software"] = "software"
    statements: list[str]
    metrics: dict[str, float | None] = Field(default_factory=dict)
    uncertainty: dict[str, Any] = Field(default_factory=dict)
    costs: dict[str, Any] = Field(default_factory=dict)
    regimes: dict[str, Any] = Field(default_factory=dict)
    benchmark: dict[str, Any] = Field(default_factory=dict)
    sensitivity: list[dict[str, Any]] = Field(default_factory=list)
    data_limitations: list[str] = Field(default_factory=list)
    technical_failures: list[str] = Field(default_factory=list)
    statistical_failures: list[str] = Field(default_factory=list)


class Interpretation(CP.Frozen):
    status: Literal["UNTESTED"] = "UNTESTED"
    author: str
    reviewer_concerns: list[str] = Field(default_factory=list)
    proposed_explanations: list[str] = Field(default_factory=list)


class NextStep(CP.Frozen):
    status: Literal["PROPOSED"] = "PROPOSED"
    tests: list[str] = Field(default_factory=list)
    would_support: str = ""
    would_contradict: str = ""


class ProposalSummary(CP.Frozen):
    title: str
    kind: str | None
    mechanism: str
    differs_from: str
    falsification: str
    why_worth_cost: str
    cited: list[str]


class ResearchMemoryEntry(Record):
    memory_id: str
    entry_key: str                               # "<campaign>:<iteration>", shared by every version
    version: int
    supersedes: str | None = None
    correction_reason: str | None = None
    corrected_by: str | None = None
    seq: int
    prev_hash: str
    campaign_id: str
    iteration: int
    market: str
    origin: C.Origin
    universe: str
    scope: Literal["DEVELOPMENT_VALIDATION"] = "DEVELOPMENT_VALIDATION"   # final-period content is never memory
    knowledge_end: date                          # the latest session any author of this entry could have seen
    outcome: str
    hypothesis_id: str | None
    trial_ids: list[str]
    family: str | None
    structure_key: str | None
    strategy_key: str | None
    parent_entry: str | None                     # entry_key of the experiment this one built on
    parent_hypothesis: str | None
    variant_of: list[str] = Field(default_factory=list)
    replication_of: list[str] = Field(default_factory=list)
    duplicate_of: list[str] = Field(default_factory=list)
    horizon_sessions: int | None
    params: dict[str, Any] = Field(default_factory=dict)
    variants: list[dict[str, Any]] = Field(default_factory=list)
    expr: dict[str, Any] | None
    period: list[date] | None
    identifiers: dict[str, Any]
    proposal: ProposalSummary | None
    observation: Observation
    interpretation: Interpretation
    next_step: NextStep
    proposal_id: str
    result_id: str | None
    critique_id: str | None
    packet_id: str
    evidence_refs: list[dict[str, str]]
    method_version: str = METHOD_VERSION
    created_at: datetime


class MeasuredFindingMismatch(Exception):
    """An observation that does not equal what software derives from the referenced records."""


def _f(v: Any) -> str:
    return "unavailable" if v is None else f"{float(v):.6g}"


def _pct(v: Any) -> str:
    return "unavailable" if v is None else f"{float(v) * 100:.4g}%"


# ------------------------------------------------------------------------------------ derivations
def observation_for(proposal: CP.ProposalRecord, result: CP.ExperimentResult | None) -> Observation:
    """Deterministic: the only way an observation is produced (and how ``verify`` re-derives it)."""
    if result is None:
        if proposal.status == "ACCEPTED":
            return Observation(statements=["The accepted experiment was not run: a campaign budget stopped it before "
                                           "its run. No statistical result exists for it."])
        limits = [r for r in proposal.reasons] if proposal.status == "BLOCKED_DATA_UNAVAILABLE" else []
        return Observation(statements=[f"No experiment was run ({proposal.status}). " + "; ".join(proposal.reasons)],
                           data_limitations=limits)
    m = result.metrics
    st: list[str] = []
    if result.outcome == "TECHNICAL_ERROR":
        st.append("The run ended in a technical error; no statistical result exists for it.")
    elif result.outcome == "PASSED_CHECKS":
        st.append("The run met every software check on development and validation data (adaptively reused, so this "
                  "is not independent confirmation).")
    else:
        st.append("The run did not meet these software checks: "
                  + ", ".join(f"{CHECK_NAMES.get(c, c)} ({c})" for c in result.failed_checks) + ".")
    if m.get("net_mean") is not None:
        st.append(f"Out-of-sample mean net return per session after modeled fees: {_pct(m.get('net_mean'))}, 90% "
                  f"interval {_pct(m.get('net_mean_ci_low'))} to {_pct(m.get('net_mean_ci_high'))}, over "
                  f"{_f(m.get('oos_sessions'))} sessions.")
        st.append(f"At {_f(m.get('cost_stress_multiplier'))}x modeled fees the mean was {_pct(m.get('net_mean_2x_cost'))}.")
        st.append(f"Deflated Sharpe probability {_f(m.get('dsr'))}, counting {_f(m.get('n_trials_search'))} trials; "
                  f"largest drawdown {_pct(m.get('max_drawdown'))}.")
    for row in result.regimes.get("rows", []):
        st.append(f"Regime {row['label']} ({result.regimes.get('definition', {}).get('id')}): {row['n_sessions']} sessions, "
                  f"mean {_pct(row.get('mean'))}" + (" (too few sessions to support any explanation)" if row.get("small_sample") else "")
                  + ".")
    if result.benchmark.get("mean") is not None:
        st.append(f"Reference: equal-weight listed universe, gross of fees, mean {_pct(result.benchmark['mean'])} per "
                  f"session over the same sessions.")
    return Observation(
        statements=st, metrics=dict(m),
        uncertainty={"net_mean_ci": [m.get("net_mean_ci_low"), m.get("net_mean_ci_high")], "level": 0.9,
                     "method": "stationary block bootstrap of out-of-sample session returns (seeded)",
                     "dsr": m.get("dsr"), "n_trials_search": m.get("n_trials_search"),
                     "note": "intervals do not account for adaptive reuse of validation data across iterations"},
        costs=dict(result.costs), regimes=dict(result.regimes), benchmark=dict(result.benchmark),
        sensitivity=list(result.sensitivity), data_limitations=list(result.limitations),
        technical_failures=list(result.technical_errors), statistical_failures=list(result.failed_checks))


def interpretation_for(critique: CP.CritiqueRecord | None) -> Interpretation:
    if critique is None:
        return Interpretation(author="none (no critique recorded)")
    return Interpretation(author=critique.critic, reviewer_concerns=list(critique.concerns),
                          proposed_explanations=list(critique.explanations))


def next_step_for(proposal: CP.ProposalRecord, critique: CP.CritiqueRecord | None) -> NextStep:
    raw = proposal.raw or {}
    return NextStep(tests=list(critique.further_tests) if critique else [],
                    would_support="the next test meets its stated checks on data that was not used to design it",
                    would_contradict=str(raw.get("falsification", "")))


def _summary(p: CP.ProposalRecord) -> ProposalSummary | None:
    r = p.raw
    if not r or p.status in ("NO_PROPOSAL", "PROPOSER_UNAVAILABLE"):     # raw is then the researcher's whole answer
        return None
    return ProposalSummary(title=str(r.get("title", "")), kind=p.kind, mechanism=str(r.get("mechanism", "")),
                           differs_from=str(r.get("differs_from", "")), falsification=str(r.get("falsification", "")),
                           why_worth_cost=str(r.get("why_worth_cost", "")), cited=list(p.cited))


# ---------------------------------------------------------------------------------------------- reads
def get(store: Store, memory_id: str) -> ResearchMemoryEntry | None:
    return store.get(ResearchMemoryEntry, memory_id)


def versions(store: Store, entry_key: str) -> list[ResearchMemoryEntry]:
    return sorted(store.query(ResearchMemoryEntry, where="json_extract(payload,'$.entry_key')=?", params=(entry_key,)),
                  key=lambda m: m.version)


def head(store: Store, entry_key: str) -> ResearchMemoryEntry | None:
    v = versions(store, entry_key)
    return v[-1] if v else None


def heads(store: Store, campaign_id: str | None = None) -> list[ResearchMemoryEntry]:
    rows = store.query(ResearchMemoryEntry) if campaign_id is None else store.query(
        ResearchMemoryEntry, where="json_extract(payload,'$.campaign_id')=?", params=(campaign_id,))
    latest: dict[str, ResearchMemoryEntry] = {}
    for m in rows:
        if m.entry_key not in latest or m.version > latest[m.entry_key].version:
            latest[m.entry_key] = m
    return sorted(latest.values(), key=lambda m: (m.campaign_id, m.iteration))


def chain(store: Store) -> list[ResearchMemoryEntry]:
    return sorted(store.query(ResearchMemoryEntry), key=lambda m: m.seq)


def head_digest(store: Store) -> dict[str, Any]:
    c = chain(store)
    return {"memory_seq": c[-1].seq if c else 0, "memory_hash": c[-1].digest() if c else GENESIS}


# --------------------------------------------------------------------------------------------- writes
def _append(store: Store, memory_id: str, build) -> ResearchMemoryEntry:
    with store.tx():
        existing = store.get(ResearchMemoryEntry, memory_id)
        if existing is not None:
            return existing                      # idempotent: a restart never writes the entry twice
        row = store.conn.execute("SELECT payload FROM docs WHERE kind='ResearchMemoryEntry' "
                                 "ORDER BY CAST(json_extract(payload,'$.seq') AS INTEGER) DESC LIMIT 1").fetchone()
        last = ResearchMemoryEntry.model_validate_json(row[0]) if row else None
        entry = build((last.seq + 1) if last else 1, last.digest() if last else GENESIS)
        store.put(entry, id_field="memory_id")
    return entry


_ID_FIELD = {"ProposalRecord": "proposal_id", "ExperimentResult": "result_id", "CritiqueRecord": "critique_id",
             "TrialRecord": "trial_id"}


def _refs(*recs: Record | None) -> list[dict[str, str]]:
    return [{"kind": type(r).__name__, "id": getattr(r, _ID_FIELD[type(r).__name__]), "digest": r.digest()}
            for r in recs if r is not None]


def _outcome(proposal: CP.ProposalRecord, result: CP.ExperimentResult | None) -> str:
    if result is not None:
        return result.outcome
    return "NOT_RUN" if proposal.status == "ACCEPTED" else proposal.status


def _parent_entry(store: Store, proposal: CP.ProposalRecord) -> str | None:
    if proposal.parent_item and proposal.parent_item.startswith("mem:"):
        parent = get(store, proposal.parent_item[4:])
        return parent.entry_key if parent else None
    return None


def _core(store: Store, camp: CP.ResearchCampaign, proposal: CP.ProposalRecord,
          result: CP.ExperimentResult | None) -> dict[str, Any]:
    """Every measured or structural field of an entry, derived only from its records. ``verify`` re-derives this for
    each version; only the interpretation and next steps may differ between versions."""
    from egxlab.research.evidence import strategy_variants

    raw = proposal.raw or {}
    rc = proposal.run_config or {}
    hz = raw.get("horizon_sessions")
    return dict(
        campaign_id=camp.campaign_id, iteration=proposal.iteration, market=camp.market, origin=camp.origin,
        universe=camp.universe, scope="DEVELOPMENT_VALIDATION", knowledge_end=camp.policy.research_end,
        outcome=_outcome(proposal, result), hypothesis_id=proposal.hypothesis_id,
        trial_ids=list(result.trial_ids) if result else [], family=proposal.family,
        structure_key=proposal.structure_key, strategy_key=proposal.strategy_key,
        parent_entry=_parent_entry(store, proposal), parent_hypothesis=proposal.parent_hypothesis,
        variant_of=list(proposal.variant_of), replication_of=list(proposal.replication_of),
        duplicate_of=list(proposal.duplicate_of),
        horizon_sessions=hz if isinstance(hz, int) and not isinstance(hz, bool) else None,
        params=dict(rc.get("params") or {}), variants=strategy_variants(rc.get("params"), rc.get("grid")) if rc else [],
        expr=raw.get("expr") if proposal.status in ("ACCEPTED", "DUPLICATE", "BLOCKED_DATA_UNAVAILABLE",
                                                    "NOT_RUN_BUDGET") else None,
        period=list(result.period) if result and result.period else None,
        identifiers={**(result.identifiers if result else {}), "packet_id": proposal.packet_id,
                     "memory_versions_in_packet": list(proposal.memory_versions)},
        proposal=_summary(proposal), observation=observation_for(proposal, result),
        proposal_id=proposal.proposal_id, result_id=result.result_id if result else None, packet_id=proposal.packet_id)


def append_for_iteration(store: Store, camp: CP.ResearchCampaign, proposal: CP.ProposalRecord,
                         result: CP.ExperimentResult | None, critique: CP.CritiqueRecord | None, *,
                         now: datetime | None = None) -> ResearchMemoryEntry:
    key = f"{camp.campaign_id}:{proposal.iteration}"
    mid = "mem_" + content_hash([key, 1])[:20]
    trials = [store.get(C.TrialRecord, t) for t in (result.trial_ids if result else [])]

    def build(seq: int, prev: str) -> ResearchMemoryEntry:
        return ResearchMemoryEntry(
            memory_id=mid, entry_key=key, version=1, seq=seq, prev_hash=prev, **_core(store, camp, proposal, result),
            interpretation=interpretation_for(critique), next_step=next_step_for(proposal, critique),
            critique_id=critique.critique_id if critique else None,
            evidence_refs=_refs(proposal, result, critique, *[t for t in trials if t is not None]),
            created_at=now or utcnow())
    return _append(store, mid, build)


def correct(store: Store, memory_id: str, *, reason: str, by: str, concerns: list[str] | None = None,
            explanations: list[str] | None = None, next_tests: list[str] | None = None,
            now: datetime | None = None) -> ResearchMemoryEntry:
    """Append a corrected version. Only interpretation and next steps can change; the measured observation is
    re-derived from the same records (a measured finding cannot be rewritten through this or any other API)."""
    old = get(store, memory_id)
    if old is None:
        raise KeyError(memory_id)
    campaign = store.get(CP.ResearchCampaign, old.campaign_id)
    if campaign is not None and campaign.mode == "competition":
        raise ValueError("competition research memory cannot be manually revised")
    if head(store, old.entry_key).memory_id != memory_id:
        raise ValueError("only the latest version can be corrected (corrections form a single chain)")
    if not reason.strip() or not by.strip():
        raise ValueError("a correction needs who and why")
    problems = check_entry(store, old)
    if problems:
        raise MeasuredFindingMismatch("; ".join(problems))
    obs = old.observation
    new_id = "mem_" + content_hash([old.entry_key, old.version + 1])[:20]
    interp = Interpretation(author=f"correction by {by}",
                            reviewer_concerns=list(old.interpretation.reviewer_concerns if concerns is None else concerns),
                            proposed_explanations=list(old.interpretation.proposed_explanations if explanations is None
                                                       else explanations))
    nxt = NextStep(tests=list(old.next_step.tests if next_tests is None else next_tests),
                   would_support=old.next_step.would_support, would_contradict=old.next_step.would_contradict)

    def build(seq: int, prev: str) -> ResearchMemoryEntry:
        body = old.model_dump()
        body.update(memory_id=new_id, version=old.version + 1, supersedes=old.memory_id, correction_reason=reason,
                    corrected_by=by, seq=seq, prev_hash=prev, observation=obs, interpretation=interp, next_step=nxt,
                    created_at=now or utcnow())
        return ResearchMemoryEntry.model_validate(body)
    return _append(store, new_id, build)


def check_entry(store: Store, m: ResearchMemoryEntry) -> list[str]:
    """Problems with one version: every measured or structural field must equal what its records give."""
    p = store.get(CP.ProposalRecord, m.proposal_id)
    if p is None:
        return [f"{m.memory_id}: referenced proposal {m.proposal_id} is missing"]
    r = store.get(CP.ExperimentResult, m.result_id) if m.result_id else None
    if m.result_id and r is None:
        return [f"{m.memory_id}: referenced result {m.result_id} is missing"]
    camp = store.get(CP.ResearchCampaign, p.campaign_id)
    if camp is None:
        return [f"{m.memory_id}: campaign {p.campaign_id} is missing"]
    if m.critique_id is not None:
        c = store.get(CP.CritiqueRecord, m.critique_id)
        if c is None or (c.campaign_id, c.iteration) != (m.campaign_id, m.iteration):
            return [f"{m.memory_id}: critique {m.critique_id} is missing or belongs to another iteration"]
    if m.entry_key != f"{p.campaign_id}:{p.iteration}":
        return [f"{m.memory_id}: entry key does not match its proposal"]
    have = m.model_dump()
    out = []
    for k, v in _core(store, camp, p, r).items():
        want = v.model_dump() if hasattr(v, "model_dump") else v
        if have.get(k) != want:
            out.append(f"{m.memory_id}: {k} differs from the referenced records")
    return out


def verify(store: Store) -> list[str]:
    """Chain order, payload hashes, references and re-derived observations. Empty list = consistent."""
    problems: list[str] = []
    prev, expect = GENESIS, 1
    stored = {r[0]: r[1] for r in store.conn.execute("SELECT id, payload_hash FROM docs WHERE kind='ResearchMemoryEntry'")}
    for m in chain(store):
        if m.seq != expect:
            problems.append(f"seq {m.seq}: expected {expect} (gap or reorder)")
        if m.prev_hash != prev:
            problems.append(f"seq {m.seq} ({m.memory_id}): prev_hash does not match the entry before it")
        if stored.get(m.memory_id) != content_hash(m.model_dump(mode="json")):
            problems.append(f"seq {m.seq} ({m.memory_id}): payload differs from its stored hash")
        problems += [f"seq {m.seq}: {p}" for p in check_entry(store, m)]
        if m.version > 1:
            prior = [x for x in versions(store, m.entry_key) if x.version == m.version - 1]
            if not prior or m.supersedes != prior[0].memory_id:
                problems.append(f"seq {m.seq} ({m.memory_id}): version {m.version} does not supersede version "
                                f"{m.version - 1}")
        for ref in m.evidence_refs:
            cls = {"ProposalRecord": CP.ProposalRecord, "ExperimentResult": CP.ExperimentResult,
                   "CritiqueRecord": CP.CritiqueRecord, "TrialRecord": C.TrialRecord}.get(ref["kind"])
            rec = store.get(cls, ref["id"]) if cls else None
            if rec is None or rec.digest() != ref["digest"]:
                problems.append(f"seq {m.seq}: reference {ref['kind']} {ref['id']} is missing or changed")
        prev, expect = m.digest(), m.seq + 1
    return problems


__all__ = ["ResearchMemoryEntry", "Observation", "Interpretation", "NextStep", "ProposalSummary", "append_for_iteration",
           "correct", "verify", "check_entry", "heads", "head", "get", "versions", "chain", "head_digest", "observation_for",
           "MeasuredFindingMismatch", "METHOD_VERSION"]
