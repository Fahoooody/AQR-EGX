"""Hypothesis queue, complete trial log, promotion packets and the approved registry.

Governance boundary between the research and daily-operation lanes:

* Research code may *read* a store. It registers hypotheses and trials only through the
  lead-controlled writer process (the CLI or the research runner), never through
  candidate code.
* Every trial counts, including failures, errors and abandoned variants. Trial numbers
  are per family and monotonic, so later candidates cannot erase earlier failures.
* A promotion packet is a frozen JSON document. It holds the hypothesis, every trial in
  the family, deterministic gate results computed by software, holdout accesses and input
  hashes. Gate thresholds are fixed before the evaluation result is inserted. A judge
  (human or AI) reviews the packet in a separate context and can add notes, but cannot
  change gate outcomes.
* Only ``approve`` writes an ``ApprovalRecord``, and it requires an owner name, an explicit
  statement and all gates passing. The daily lane reads only approved records.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from egxlab import contracts as C
from egxlab.contracts import Record, canonical_json, content_hash, utcnow
from egxlab.db.store import Store


class HypothesisStatusEvent(Record):
    event_id: str
    hypothesis_id: str
    status: C.HypothesisStatus
    at: datetime
    by: str
    note: str = ""
    origin: C.Origin


COST_STRESS_REQUIRED = 2.0               # net_mean_2x_cost means exactly 2x the applicable modeled costs


class GateSpec(Record):
    """Thresholds frozen before results are inserted into a packet."""

    gate_spec_id: str
    min_oos_sessions: int = 120
    min_dsr: float = 0.90                 # deflated Sharpe probability
    max_drawdown: float = 0.35
    require_positive_net_ci: bool = True  # lower bound of bootstrap CI of mean net return > 0
    require_cost_stress_pass: bool = True # still positive mean net return at 2x costs
    max_holdout_accesses: int = 1
    origin: C.Origin = C.Origin.FIXTURE


class GateResult(Record):
    name: str
    passed: bool
    value: float | int | str | None
    threshold: float | int | str | None
    note: str = ""


class PromotionPacket(Record):
    packet_id: str
    hypothesis_id: str
    family: str
    strategy_version: str
    created_at: datetime
    gate_spec: GateSpec
    gates: list[GateResult]
    all_passed: bool
    trials: list[dict[str, Any]]          # every trial in the family (incl. failures)
    n_trials_family: int
    holdout_accesses: list[dict[str, Any]]
    metrics: dict[str, Any]
    strategy_spec: dict[str, Any]         # what the daily lane would run if approved
    input_hashes: dict[str, str]
    origin: C.Origin
    judge_notes: list[dict[str, Any]] = Field(default_factory=list)


class JudgeNote(Record):
    note_id: str
    packet_id: str
    packet_hash: str
    reviewer: str
    recommendation: str
    note: str
    at: datetime
    origin: C.Origin


class ApprovalRecord(Record):
    approval_id: str
    packet_id: str
    packet_hash: str
    strategy_version: str
    strategy_spec: dict[str, Any]
    approved_by: str
    statement: str
    approved_at: datetime
    lane: Literal["DAILY"] = "DAILY"
    origin: C.Origin
    retired_at: datetime | None = None


class RetirementRecord(Record):
    retirement_id: str
    approval_id: str
    retired_by: str
    at: datetime
    reason: str
    origin: C.Origin


# ------------------------------------------------------------------ hypotheses
def register_hypothesis(store: Store, h: C.Hypothesis) -> bool:
    with store.tx():
        new = store.put(h, id_field="hypothesis_id")
        if new:
            _status(store, h.hypothesis_id, C.HypothesisStatus.QUEUED, h.created_by, "registered", h.origin)
    return new


def set_status(store: Store, hypothesis_id: str, status: C.HypothesisStatus, by: str, note: str = "", origin: C.Origin = C.Origin.REAL) -> None:
    with store.tx():
        _status(store, hypothesis_id, status, by, note, origin)


def _status(store: Store, hid: str, status: C.HypothesisStatus, by: str, note: str, origin: C.Origin) -> None:
    at = utcnow()
    prev = status_events(store, hid)
    if prev and at <= prev[-1].at:
        # Strictly after the previous status of this hypothesis: two events in one clock tick, or a clock step back, must
        # never reorder the lifecycle (Windows clock resolution made FROZEN read as QUEUED).
        at = prev[-1].at + timedelta(microseconds=1)
    ev = HypothesisStatusEvent(event_id=f"hs_{content_hash([hid, status.value, at.isoformat()])[:16]}", hypothesis_id=hid,
                               status=status, at=at, by=by, note=note, origin=origin)
    store.put(ev, id_field="event_id")


def status_events(store: Store, hid: str) -> list[HypothesisStatusEvent]:
    """Status events in lifecycle order: by their ``at`` (strictly increasing for events written by ``_status``), ties in
    older records broken by insertion order, never by hashed ids."""
    rows = store.conn.execute("SELECT payload FROM docs WHERE kind='HypothesisStatusEvent' AND "
                              "json_extract(payload,'$.hypothesis_id')=? ORDER BY rowid", (hid,)).fetchall()
    evs = [HypothesisStatusEvent.model_validate_json(r[0]) for r in rows]
    return sorted(evs, key=lambda e: e.at)            # stable: equal times keep insertion order


def hypothesis_status(store: Store, hid: str) -> C.HypothesisStatus | None:
    evs = status_events(store, hid)
    return evs[-1].status if evs else None


def queue(store: Store) -> list[tuple[C.Hypothesis, C.HypothesisStatus | None]]:
    return [(h, hypothesis_status(store, h.hypothesis_id)) for h in store.query(C.Hypothesis)]


# ---------------------------------------------------------------------- trials
def next_trial_number(store: Store, family: str) -> int:
    row = store.conn.execute(
        "SELECT MAX(CAST(json_extract(payload,'$.trial_number') AS INTEGER)) FROM docs WHERE kind='TrialRecord' AND json_extract(payload,'$.family')=?",
        (family,)).fetchone()
    return (row[0] or 0) + 1


def record_trial(store: Store, trial: C.TrialRecord) -> bool:
    with store.tx():
        return store.put(trial, id_field="trial_id")


def family_trials(store: Store, family: str) -> list[C.TrialRecord]:
    return store.query(C.TrialRecord, where="json_extract(payload,'$.family')=?", params=(family,))


# The legacy variant replay's clocks (D3): decisions read what was known at their cutoff, and each interval's fills, volume
# and marks read the bars known at its end's cutoff. Variant trials recorded before that carry no such version (their
# Sharpes read later revisions): they stay in the raw trial counts but never in a spread of trial Sharpes.
VARIANT_REPLAY_VERSION = "variant-replay/2"


def current_variant_trial(t: C.TrialRecord) -> bool:
    """A variant trial replayed under the current point-in-time clocks (``config.variant_replay``)."""
    c = t.config or {}
    return c.get("stage") == "variant" and c.get("variant_replay") == VARIANT_REPLAY_VERSION


def variant_sharpes(trials: list[C.TrialRecord]) -> list[float]:
    """The one selector of comparable variant Sharpes (runner spread, campaign search pool): current-version variant trials
    that have a Sharpe. Counts of trials are never taken from here."""
    return [float(t.metrics["sharpe"]) for t in trials if current_variant_trial(t) and t.metrics.get("sharpe") is not None]


# ---------------------------------------------------------------- promotion
def evaluate_gates(spec: GateSpec, metrics: dict[str, Any], holdout_accesses: int) -> list[GateResult]:
    """Deterministic gates. Missing metrics fail; nothing defaults to pass."""

    def g(name: str, value: Any, threshold: Any, ok: bool, note: str = "") -> GateResult:
        return GateResult(name=name, passed=bool(ok), value=value, threshold=threshold, note=note)

    m = metrics
    out = [
        g("oos_sessions", m.get("oos_sessions"), spec.min_oos_sessions, (m.get("oos_sessions") or 0) >= spec.min_oos_sessions),
        g("deflated_sharpe_prob", m.get("dsr"), spec.min_dsr, m.get("dsr") is not None and m["dsr"] >= spec.min_dsr,
          "uses the family's full trial count"),
        g("max_drawdown", m.get("max_drawdown"), spec.max_drawdown, m.get("max_drawdown") is not None and m["max_drawdown"] <= spec.max_drawdown),
        g("holdout_accesses", holdout_accesses, spec.max_holdout_accesses, holdout_accesses <= spec.max_holdout_accesses),
    ]
    if spec.require_positive_net_ci:
        lo = m.get("net_mean_ci_low")
        out.append(g("net_mean_ci_low", lo, 0.0, lo is not None and lo > 0, "synchronized block bootstrap"))
    if spec.require_cost_stress_pass:
        s, mult = m.get("net_mean_2x_cost"), m.get("cost_stress_multiplier")
        # a recorded multiplier other than 2x never passes the 2x gate; approval also requires it to be recorded
        out.append(g("net_mean_2x_cost", s, 0.0, s is not None and s > 0 and mult in (None, COST_STRESS_REQUIRED),
                     "" if mult in (None, COST_STRESS_REQUIRED) else f"stress multiplier {mult}, not {COST_STRESS_REQUIRED}"))
    return out


def build_packet(store: Store, *, hypothesis: C.Hypothesis, strategy_version: str, strategy_spec: dict[str, Any],
                 gate_spec: GateSpec, metrics: dict[str, Any], holdout_accesses: list[dict[str, Any]],
                 input_hashes: dict[str, str], origin: C.Origin, out_dir: Path | None = None) -> PromotionPacket:
    trials = family_trials(store, hypothesis.family)
    gates = evaluate_gates(gate_spec, metrics, len(holdout_accesses))
    body = dict(hypothesis_id=hypothesis.hypothesis_id, family=hypothesis.family, strategy_version=strategy_version,
                gate_spec=gate_spec, gates=gates, all_passed=all(x.passed for x in gates),
                trials=[t.model_dump(mode="json") for t in trials], n_trials_family=len(trials),
                holdout_accesses=holdout_accesses, metrics=metrics, strategy_spec=strategy_spec,
                input_hashes=input_hashes, origin=origin)
    pid = "pkt_" + content_hash(body)[:20]
    existing = store.get(PromotionPacket, pid)
    # the id hashes the content, not the creation time: packaging identical content again returns the stored packet
    packet = existing if existing is not None else PromotionPacket(packet_id=pid, created_at=utcnow(), **body)
    with store.tx():
        store.put(packet, id_field="packet_id")
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{pid}.json").write_text(canonical_json(packet.model_dump(mode="json")), encoding="utf-8")
    return packet


def add_judge_note(store: Store, packet: PromotionPacket, reviewer: str, note: str, recommendation: str) -> None:
    """Judge notes are separate records linked to the packet hash; they cannot alter gates."""

    at = utcnow()
    jn = JudgeNote(note_id="jn_" + content_hash([packet.packet_id, reviewer, at.isoformat()])[:16], packet_id=packet.packet_id,
                   packet_hash=packet.digest(), reviewer=reviewer, recommendation=recommendation, note=note, at=at, origin=packet.origin)
    with store.tx():
        store.put(jn, id_field="note_id")


class ApprovalRefused(Exception):
    pass


def matching_approval(store: Store, packet_id: str, *, approved_by: str, statement: str) -> ApprovalRecord | None:
    """An active approval of ``packet_id`` by the same owner with the same statement (a repeated request), else None."""
    retired = {r.approval_id for r in store.query(RetirementRecord)}
    return next((a for a in store.query(ApprovalRecord) if a.packet_id == packet_id and a.approval_id not in retired
                 and a.approved_by.strip() == approved_by.strip() and a.statement.strip() == statement.strip()), None)


def approve(store: Store, packet_id: str, *, approved_by: str, statement: str) -> ApprovalRecord:
    """Owner approval. Refuses when gates failed, the packet is unknown or the statement is empty, and when the stored
    evaluation evidence does not support this exact strategy (``research.strategy_binding``, ``evidence-binding/1``):
    a packet without a binding, a stitched selection, a specification or metrics that differ from the stored trial."""
    from egxlab.research import strategy_binding as SB

    packet = store.get(PromotionPacket, packet_id)
    if packet is None:
        raise ApprovalRefused(f"unknown packet {packet_id}")
    if not packet.all_passed:
        failed = [g.name for g in packet.gates if not g.passed]
        raise ApprovalRefused(f"gates failed: {failed}")
    if not approved_by.strip() or len(statement.strip()) < 10:
        raise ApprovalRefused("approval needs the owner's name and an explicit statement")
    problems = SB.verify_for_approval(store, packet)
    if problems:
        raise ApprovalRefused("; ".join(problems))
    at = utcnow()
    rec = ApprovalRecord(approval_id="apr_" + content_hash([packet_id, approved_by, at.isoformat()])[:16], packet_id=packet_id,
                         packet_hash=packet.digest(), strategy_version=packet.strategy_version, strategy_spec=packet.strategy_spec,
                         approved_by=approved_by, statement=statement, approved_at=at, origin=packet.origin)
    with store.tx():                       # checked again inside the writer transaction: two requests cannot both pass
        retired = {r.approval_id for r in store.query(RetirementRecord)}
        if any(a.packet_id == packet_id and a.approval_id not in retired for a in store.query(ApprovalRecord)):
            raise ApprovalRefused(f"packet {packet_id} is already approved")
        store.put(rec, id_field="approval_id")
    return rec


def retire(store: Store, approval_id: str, *, by: str, reason: str, origin: C.Origin) -> None:
    at = utcnow()
    r = RetirementRecord(retirement_id="ret_" + content_hash([approval_id, at.isoformat()])[:16], approval_id=approval_id,
                         retired_by=by, at=at, reason=reason, origin=origin)
    with store.tx():
        store.put(r, id_field="retirement_id")


def active_approval(store: Store, as_of: datetime | None = None, origins: set[C.Origin] | None = None) -> ApprovalRecord | None:
    """Latest approval at ``as_of`` that has not been retired (frozen daily lane input)."""
    retired = {r.approval_id: r.at for r in store.query(RetirementRecord)}
    cands = [a for a in store.query(ApprovalRecord)
             if (as_of is None or a.approved_at <= as_of)
             and (origins is None or a.origin in origins)
             and not (a.approval_id in retired and (as_of is None or retired[a.approval_id] <= as_of))]
    return max(cands, key=lambda a: a.approved_at) if cands else None


def packet_json(packet: PromotionPacket) -> str:
    return json.dumps(packet.model_dump(mode="json"), indent=2, ensure_ascii=False)
