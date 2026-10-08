"""Strategy-selection provenance (``selection-provenance/1``), recorded outside application model calls.

``campaign.model_knowledge_reasons`` sees only the models the application itself asked. It cannot show whether a person,
Claude in an external chat or another model chose the hypothesis, its features or its parameters after seeing outcomes
in the evaluation window. This append-only record states that, for one subject (a hypothesis, a campaign or a strategy):

* where the idea came from, and AI involvement in choosing the hypothesis, the features and the parameters;
* every model involved, with its training boundary, the status of that boundary and the evidence for it;
* generic software assistance (writing replay or test code) kept apart: it is not decision-relevant selection;
* known outcome exposures, and whether that list is asserted complete;
* supporting evidence references.

``assess`` turns the current version into ESTABLISHED, EXPOSED or UNKNOWN for an evaluation window. Rules:

* no record, a forked history, an unknown source or involvement, an incomplete exposure list or no evidence: UNKNOWN;
* a model involved in selection needs a DOCUMENTED boundary covering pretraining, fine-tuning and retrieval, before the
  window. A self-declared cutoff, a ``fixture``/``none`` provider or a disabled network is not such evidence (UNKNOWN);
  a documented boundary on or after the window start is EXPOSED;
* a known outcome exposure overlapping the window is EXPOSED;
* an idea from EXTERNAL_AI, INTERNAL_LOOP or MIXED with no recorded AI involvement is inconsistent (UNKNOWN), and a
  ``fixture``/``mock``/``none`` provider is never boundary evidence: someone wrote its rules and must be recorded;
* only statements of the subject's own data origin count. Corrections may add facts but never remove a declared
  exposure, a declared model or a declared level of AI involvement (like data-access exposure, these only grow).

The record is the owner's testimony. It is not a signature: someone with write access to the store can still write a
false statement, which software cannot detect.

Data-access exposure (packets, trials, holdout reads) is a separate question answered by ``research.evidence``. Legacy
subjects have no record and stay UNKNOWN: nothing is backfilled, rewritten or upgraded. DEMO/FIXTURE data is fictional,
so the question does not apply to it (NOT_APPLICABLE).
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from egxlab import contracts as C
from egxlab.contracts import Record, content_hash, utcnow
from egxlab.db.store import Store

PROVENANCE_VERSION = "selection-provenance/1"
Involvement = Literal["NONE", "ASSISTED", "SELECTED", "UNKNOWN"]
BoundaryStatus = Literal["DOCUMENTED", "SELF_DECLARED", "UNKNOWN"]
DECISION_ROLES = ("hypothesis", "features", "parameters")
BOUNDARY_SCOPES = ("pretraining", "fine_tuning", "retrieval")
ASPECTS = {"hypothesis_ai": "hypothesis", "features_ai": "features", "parameters_ai": "parameters"}
INVOLVEMENT_RANK = {"NONE": 0, "ASSISTED": 1, "SELECTED": 2, "UNKNOWN": 3}
AI_SOURCES = ("EXTERNAL_AI", "INTERNAL_LOOP", "MIXED")
OFFLINE_PROVIDERS = frozenset({"fixture", "mock", "none"})


class ModelUse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    provider: str
    model: str | None = None
    roles: list[Literal["hypothesis", "features", "parameters", "software"]]
    training_boundary: date | None = None
    boundary_status: BoundaryStatus = "UNKNOWN"
    boundary_scopes: list[str] = Field(default_factory=list)     # which of BOUNDARY_SCOPES the evidence covers
    boundary_evidence: list[str] = Field(default_factory=list)


class OutcomeExposure(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    who: str
    start: date
    end: date
    description: str


class SelectionProvenance(Record):
    provenance_id: str
    subject_kind: Literal["hypothesis", "campaign", "strategy"]
    subject_id: str
    idea_source: Literal["OWNER", "PUBLISHED_SOURCE", "EXTERNAL_AI", "INTERNAL_LOOP", "MIXED", "UNKNOWN"]
    hypothesis_ai: Involvement
    features_ai: Involvement
    parameters_ai: Involvement
    models: list[ModelUse] = Field(default_factory=list)
    software_assistance: list[str] = Field(default_factory=list)
    known_exposures: list[OutcomeExposure] = Field(default_factory=list)
    exposures_complete: bool = False
    evidence_refs: list[str] = Field(default_factory=list)
    statement: str
    recorded_by: str
    recorded_at: datetime
    supersedes: str | None = None
    correction_reason: str | None = None
    origin: C.Origin
    version: str = PROVENANCE_VERSION


def draft(**fields: Any) -> SelectionProvenance:
    """An unstored record (its id derives from everything except ``recorded_at``, so a retried statement keeps its id)."""
    fields.setdefault("recorded_at", utcnow())
    probe = SelectionProvenance(provenance_id="prv_", **fields)
    body = {k: v for k, v in probe.model_dump(mode="json").items() if k not in ("provenance_id", "recorded_at")}
    return probe.model_copy(update={"provenance_id": "prv_" + content_hash(body)[:20]})


def record(store: Store, **fields: Any) -> SelectionProvenance:
    """Append one statement. A retry of the same statement returns the stored record; a correction names the version it
    supersedes and why, for the same subject only."""
    p = draft(**fields)
    if not p.statement.strip() or not p.recorded_by.strip():
        raise ValueError("a provenance record needs a statement and who recorded it")
    if p.supersedes is not None:
        if not (p.correction_reason or "").strip():
            raise ValueError("a correction needs a reason")
        prev = store.get(SelectionProvenance, p.supersedes)
        if prev is None or (prev.subject_kind, prev.subject_id) != (p.subject_kind, p.subject_id):
            raise ValueError(f"{p.supersedes} is not a provenance record of the same subject")
    existing = store.get(SelectionProvenance, p.provenance_id)
    if existing is not None:
        return existing
    with store.tx():
        store.put(p, id_field="provenance_id")
    return p


def records(store: Store, subject_kind: str, subject_id: str) -> list[SelectionProvenance]:
    rows = store.conn.execute("SELECT payload FROM docs WHERE kind='SelectionProvenance' AND json_extract(payload,'$.subject_kind')=? "
                              "AND json_extract(payload,'$.subject_id')=? ORDER BY rowid", (subject_kind, subject_id)).fetchall()
    return [SelectionProvenance.model_validate_json(r[0]) for r in rows]


def heads(store: Store, subject_kind: str, subject_id: str) -> list[SelectionProvenance]:
    """Current versions: records no other record supersedes (more than one means a forked, ambiguous history)."""
    recs = records(store, subject_kind, subject_id)
    superseded = {r.supersedes for r in recs if r.supersedes}
    return [r for r in recs if r.provenance_id not in superseded]


def assess(store: Store, subject_kind: str, subject_id: str, window: tuple[date | None, date | None] | None,
           origin: C.Origin, *, draft: SelectionProvenance | None = None) -> dict[str, Any]:
    """Selection independence of ``subject`` for the evaluation ``window`` (``draft`` assesses an unstored statement)."""
    out: dict[str, Any] = {"version": PROVENANCE_VERSION, "subject": f"{subject_kind}:{subject_id}", "provenance_ids": []}
    if origin != C.Origin.REAL:
        return {**out, "status": "NOT_APPLICABLE", "reasons": [],
                "note": f"{origin.value} data is fictional: no one can have seen its outcomes in advance"}
    unknown: list[str] = []
    exposed: list[str] = []
    # only statements of the subject's own data origin count; corrections may add facts but never remove a declared
    # exposure, a declared model or a declared level of AI involvement (as data-access exposure, these only grow)
    history = [draft] if draft is not None else [r for r in records(store, subject_kind, subject_id) if r.origin == origin]
    superseded = {r.supersedes for r in history if r.supersedes}
    cur = [r for r in history if r.provenance_id not in superseded]
    out["provenance_ids"] = [p.provenance_id for p in cur]
    start, end = window if window else (None, None)
    if start is None or end is None:
        unknown.append("NO_EVALUATION_WINDOW: there is no window to assess the selection against")
    if not cur:
        unknown.append(f"SELECTION_PROVENANCE_MISSING: no selection-provenance record for {subject_kind} {subject_id}; "
                       "how the idea, features and parameters were chosen outside this application is unknown")
    elif len(cur) > 1:
        unknown.append(f"SELECTION_PROVENANCE_AMBIGUOUS: {len(cur)} current versions (a forked correction history)")
    else:
        p = cur[0]
        inv_of = {a: max((getattr(r, a) for r in history), key=INVOLVEMENT_RANK.__getitem__) for a in ASPECTS}
        keys = {(m.provider, m.model) for m in p.models}
        models = list(p.models) + [m for r in history for m in r.models if (m.provider, m.model) not in keys]
        exposures = list({(e.who, e.start, e.end, e.description): e for r in history for e in r.known_exposures}.values())
        if p.idea_source == "UNKNOWN":
            unknown.append("IDEA_SOURCE_UNKNOWN: the record does not say where the idea came from")
        sources = {r.idea_source for r in history}
        if sources & set(AI_SOURCES) and all(v == "NONE" for v in inv_of.values()):
            unknown.append(f"IDEA_SOURCE_INCONSISTENT: the idea came from {', '.join(sorted(sources & set(AI_SOURCES)))} but "
                           "no AI involvement in choosing the hypothesis, features or parameters is recorded")
        decision = [m for m in models if set(m.roles) & set(DECISION_ROLES)]
        for aspect, role in ASPECTS.items():
            inv = inv_of[aspect]
            covered = any(role in m.roles for m in decision)
            if inv == "UNKNOWN":
                unknown.append(f"AI_INVOLVEMENT_UNKNOWN: AI involvement in choosing the {role} is unknown")
            elif inv != "NONE" and not covered:
                unknown.append(f"AI_MODEL_UNRECORDED: AI {inv.lower()} the {role} but no model is recorded for it")
            elif inv == "NONE" and covered:
                unknown.append(f"INVOLVEMENT_INCONSISTENT: a model is recorded for the {role} while involvement is NONE")
        for m in decision:
            name = f"{m.provider}:{m.model}"
            missing = [x for x in BOUNDARY_SCOPES if x not in m.boundary_scopes]
            if m.provider.strip().lower() in OFFLINE_PROVIDERS:
                unknown.append(f"OFFLINE_PROVIDER_NOT_EVIDENCE: {name}: a fixture, mock or none provider's rules were written "
                               "by a person or model, which must be recorded instead")
            elif m.boundary_status != "DOCUMENTED" or m.training_boundary is None:
                unknown.append(f"MODEL_TRAINING_BOUNDARY_UNKNOWN: {name} boundary is {m.boundary_status} "
                               "(a self-declared or unrecorded cutoff is not evidence)")
            elif missing or not m.boundary_evidence:
                unknown.append(f"MODEL_TRAINING_BOUNDARY_UNKNOWN: {name} boundary evidence does not cover "
                               f"{', '.join(missing) or 'any cited source'}")
            elif start is not None and m.training_boundary >= start:
                exposed.append(f"MODEL_TRAINING_COVERS_WINDOW: {name} was trained on data through {m.training_boundary}, "
                               f"on or after the window start {start}")
        if not p.exposures_complete:
            unknown.append("OUTCOME_EXPOSURE_UNRECORDED: the record does not assert that every outcome exposure is listed")
        for e in exposures:
            if start is not None and end is not None and e.start <= end and e.end >= start:
                exposed.append(f"OUTCOME_EXPOSURE: {e.who} saw {e.start}..{e.end}: {e.description}")
        if not p.evidence_refs:
            unknown.append("NO_SUPPORTING_EVIDENCE: the record cites no evidence")
    status = "EXPOSED" if exposed else ("UNKNOWN" if unknown else "ESTABLISHED")
    reasons = [f"SELECTION_EXPOSED: {r}" for r in exposed] + [f"SELECTION_UNKNOWN: {r}" for r in unknown]
    return {**out, "status": status, "reasons": reasons}


__all__ = ["PROVENANCE_VERSION", "ModelUse", "OutcomeExposure", "SelectionProvenance", "draft", "record", "records",
           "heads", "assess", "BOUNDARY_SCOPES", "DECISION_ROLES"]
