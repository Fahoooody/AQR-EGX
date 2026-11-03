"""One point-in-time view of the evidence foundation, and the claims the engine is allowed to act on.

The vocabulary, stated once and checkable. ``docs/WORKER_RULES.md`` rule 2 gives two clocks —
``available_at`` (public availability) and ``recorded_at`` (when this system first held it) — and the research
package speaks of several more. Every one of them is already a field on an existing record; nothing here
invents a third clock:

* the time the *source* says it published — ``PublicationClaim.raw_value`` / ``.parsed_at``, kept separate from
  any clock this system can vouch for, because a printed date is a claim about the world, not evidence that
  we held the document then;
* the time we asked and the time the answer arrived — ``FetchAttempt.requested_at`` / ``.responded_at``;
* the time a document became usable here — ``LibraryVersion.available_at`` (and ``.recorded_at`` for when the
  row was written);
* the time an extraction became usable — ``FactCandidate.available_at``, with ``.recorded_at`` for when we
  ran the extractor;
* the time a review put that extraction in force — ``FactReview.at`` / ``.method`` / ``.by``;
* the time a tag became usable — ``DocumentEvent.available_at``;
* and the time a snapshot is allowed to see — the ``as_of`` argument, and nothing else.

So a source publication date never makes a document available, and a failed listing request never implies we
saw a document. ``snapshot`` answers "what did this system know at that instant", which for a decision this
system issued is bounded by ``recorded_at`` as well as ``available_at`` — the same two-clock rule
``news.news_spans`` already applies, reused here rather than re-derived.

The engine-facing half is deliberately the existing shape: a confirmed fact becomes a
``contracts.EvidenceClaim`` with ``claim_type="financial_fact"`` and ``verification=VERIFIED``, because that is
the kind the fundamental role already reads. No new feed, no new table, no change to any engine mathematics.
Replay writes the same rows again and changes nothing; a correction writes a *new* claim that supersedes the
old one instead of editing it.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.library import LibraryVersion
from egxlab.newsdoc import events as E
from egxlab.newsdoc import facts as F
from egxlab.newsdoc import health as H
from egxlab.newsdoc.records import FactStatus, FetchAttempt, SourceHealth

EXPORT_VERSION = "newsdoc.export/1"
CLAIM_TYPE = "financial_fact"      # the literal contracts.EvidenceClaim already reserves for this feed
SPAN_MAX = 600

VOCABULARY: tuple[tuple[str, str], ...] = (
    ("when the source says it published", "PublicationClaim.raw_value -> .parsed_at (a claim, never availability)"),
    ("when we asked, and when the answer came", "FetchAttempt.requested_at / .responded_at"),
    ("when a document became usable here", "LibraryVersion.available_at (published_at if stated, else fetch time)"),
    ("when an extraction became usable", "FactCandidate.available_at + extraction_method / method_detail"),
    ("when a review put a fact in force", "FactReview.at + .method + .by"),
    ("when a tag became usable", "DocumentEvent.available_at / .recorded_at"),
    ("what a snapshot may see", "the as_of argument, filtered on available_at and recorded_at"),
    ("what a decision this system issued may use", "recorded_at as well as available_at (WORKER_RULES rule 2)"),
)


@dataclass(frozen=True)
class PublishResult:
    """What one publish pass wrote. Replays are counted, not hidden, so a restart says what it did."""

    created: tuple[str, ...] = ()
    replayed: tuple[str, ...] = ()
    refused: tuple[tuple[str, str], ...] = ()      # (fact_id, why no claim was written)
    reason: str = ""


# ------------------------------------------------------------------ rows, each one already time-filtered
def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


def document_rows(store: Store, as_of: datetime) -> list[dict]:
    """Documents this system held at ``as_of``. A source date on the page is not availability."""
    rows = []
    for v in store.query(LibraryVersion):
        if v.available_at > as_of:
            continue
        rows.append({"doc_key": v.doc_key, "version_id": v.version_id, "version": v.version,
                     "title": v.title, "source": v.source, "origin": v.origin.value,
                     "published_at": _iso(v.published_at), "available_at": _iso(v.available_at),
                     "recorded_at": _iso(v.recorded_at), "source_url": v.source_url,
                     "original_sha256": v.original_sha256, "security_ids": list(v.security_ids),
                     "supersedes": v.supersedes, "revision_reason": v.revision_reason})
    return sorted(rows, key=lambda r: (r["available_at"], r["doc_key"], r["version"]))


def event_rows(store: Store, as_of: datetime, *, security_id: str | None = None) -> list[dict]:
    """Tags in force at ``as_of``: one row per event key, using only rows already available then."""
    rows = []
    for e in E.visible(store, as_of, security_id=security_id):
        rows.append({"event_id": e.event_id, "event_key": e.event_key, "event_type": e.event_type.value,
                     "event_status": e.event_status.value, "link_status": e.link_status.value,
                     "security_id": e.security_id, "issuer_id": e.issuer_id, "period": e.period,
                     "effective_at": _iso(e.effective_at), "available_at": _iso(e.available_at),
                     "recorded_at": _iso(e.recorded_at), "rule_id": e.rule_id, "rule_version": e.rule_version,
                     "doc_key": e.doc_key, "observation_id": e.observation_id, "origin": e.origin.value,
                     "supersedes": e.supersedes, "excerpt": e.excerpt})
    return sorted(rows, key=lambda r: (r["available_at"], r["event_key"], r["event_id"]))


def source_rows(store: Store, as_of: datetime, *, source_ids: list[str] | None = None) -> list[dict]:
    """Per-source state as it stood at ``as_of``, plus an explicit UNKNOWN for a source nothing was tried from."""
    ids = source_ids
    if ids is None:
        ids = sorted({a.source_id for a in store.query(FetchAttempt) if a.requested_at <= as_of})
    rows: list[dict] = []
    for sid in ids:
        latest: SourceHealth | None = H.latest(store, sid, as_of=as_of)
        if latest is None:
            rows.append({"source_id": sid, "state": "UNKNOWN", "as_of": _iso(as_of), "attempts": 0,
                         "reason": "no attempt row for this source was available at this instant; "
                                   "absence of evidence is recorded as UNKNOWN, not as healthy"})
            continue
        rows.append({"source_id": sid, "state": latest.state.value, "health_id": latest.health_id,
                     "as_of": _iso(latest.as_of), "window_from": _iso(latest.window_from),
                     "attempts": latest.attempts, "by_outcome": dict(latest.by_outcome),
                     "basis_attempts": list(latest.basis_attempts),
                     "last_content_at": _iso(latest.last_content_at), "last_error": latest.last_error,
                     "coverage_note": latest.coverage_note, "reason": latest.reason})
    return sorted(rows, key=lambda r: r["source_id"])


# ------------------------------------------------------------------ the snapshot
def snapshot(store: Store, as_of: datetime, *, security_id: str | None = None,
             source_ids: list[str] | None = None) -> dict[str, Any]:
    """What this system knew at ``as_of`` — and, in ``excluded``, what it chose not to hand on.

    Every list is ordered by its own timestamps and then by id, and the digest covers the whole payload, so two
    runs over the same state are byte-identical and any later arrival that changes this view is visible as a
    different digest rather than a silent edit.
    """
    facts = F.export_rows(store, as_of, security_id=security_id)
    events = event_rows(store, as_of, security_id=security_id)
    documents = document_rows(store, as_of)
    sources = source_rows(store, as_of, source_ids=source_ids)
    excluded: dict[str, int] = {}
    for view in F.review_view(store, as_of, security_id=security_id):
        if view.status is not FactStatus.CONFIRMED:
            excluded[view.status.value.lower()] = excluded.get(view.status.value.lower(), 0) + 1
    unattributed = sum(1 for r in facts if not r["security_id"])
    body: dict[str, Any] = {
        "export_version": EXPORT_VERSION, "as_of": as_of.isoformat(),
        "vocabulary": [{"question": q, "field": f} for q, f in VOCABULARY],
        "policy": F.POLICY_VERSION, "rule_version": E.RULE_VERSION,
        "facts": facts, "events": events, "documents": documents, "sources": sources,
        "excluded": excluded,
        "notes": [f"{unattributed} confirmed fact row(s) carry no security id; they are exported unattributed "
                  f"rather than linked by a guess",
                  "tokens whose printed row label matches no known metric are never stored as rows; each "
                  "extraction reports them with its own line (see newsdoc.facts.propose)",
                  f"a source-stated publication date is a claim on the record, not availability: see "
                  f"PublicationClaim and the published_at/available_at pair on every document row"],
    }
    body["counts"] = {"facts": len(facts), "events": len(events), "documents": len(documents),
                      "sources": len(sources), "excluded": sum(excluded.values())}
    body["digest"] = C.content_hash(body)
    return body


def canonical(snapshot_body: dict[str, Any]) -> str:
    """The exact bytes the digest describes."""
    return C.canonical_json(snapshot_body)


def facts_csv(snapshot_body: dict[str, Any]) -> str:
    """The fact feed as CSV, header included — a second rendering of the same rows, not a second source."""
    cols = ["fact_id", "security_id", "metric", "period", "value", "unit", "currency", "available_at",
            "confirmed_at", "confirmed_by", "confirmation_method", "observation_id", "doc_key", "page", "anchor"]
    lines = [",".join(cols)]
    for r in snapshot_body["facts"]:
        lines.append(",".join(_csv_cell(r.get(c)) for c in cols))
    return "\n".join(lines) + "\n"


def _csv_cell(v: Any) -> str:
    if v is None:
        return ""
    s = str(v)
    if any(c in s for c in ',"\n'):
        return '"' + s.replace('"', '""') + '"'
    return s


# ------------------------------------------------------------------ the engine-facing feed
def _span_for(cand, review) -> str:
    raw = (cand.raw_text or "")[:120]
    return _slim(f"fact:{cand.fact_id} review:{review.review_id} at:{review.at.isoformat()} by:{review.by} "
                 f"method:{review.method} policy:{F.POLICY_VERSION} anchor:{cand.anchor or '-'} "
                 f"doc:{cand.doc_key or '-'} page:{cand.page if cand.page is not None else '-'} "
                 f"as_printed:{raw!r}")[:SPAN_MAX]


def _slim(text: str) -> str:
    return " ".join(text.split())


def _claim_id(cand, review, value) -> str:
    return "nfc_" + C.content_hash({"fact": cand.fact_id, "review": review.review_id, "value": str(value)})[:24]


def _prior_claims(store: Store, fact_id: str) -> list[C.EvidenceClaim]:
    """Claims this module wrote for one candidate. The citation carries the fact id, so no side table is needed."""
    needle = f"fact:{fact_id} "
    return [c for c in store.query(C.EvidenceClaim, where="json_extract(payload,'$.claim_type') = ?",
                                   params=(CLAIM_TYPE,))
            if c.evidence_span and needle in c.evidence_span]


def publish(store: Store, *, at: datetime, security_id: str | None = None) -> PublishResult:
    """Write one claim per fact confirmed at ``at``, and nothing for anything else.

    ``recorded_at`` on the claim is the review's own instant, not the moment this function happens to run: the
    claim states a decision this system made then, and the publish clock is inside the citation. That is what
    keeps a rebuild reproducible while ``claims_at`` still refuses to show a T3 confirmation to a T2 reader.
    A candidate whose observation row is absent is refused, not published with a dangling provenance pointer.
    """
    created: list[str] = []
    replayed: list[str] = []
    refused: list[tuple[str, str]] = []
    for view in F.confirmed(store, at, security_id=security_id):
        cand, review = view.candidate, view.review
        if review is None:
            refused.append((cand.fact_id, "confirmed with no review row on the record; nothing was published"))
            continue
        if store.get_observation(cand.observation_id) is None:
            refused.append((cand.fact_id, f"observation {cand.observation_id} is not on the record; a claim "
                                          f"cannot cite a source this system never held"))
            continue
        priors = _prior_claims(store, cand.fact_id)
        newest = max((p for p in priors if p.recorded_at <= review.at), key=lambda p: p.recorded_at, default=None)
        if newest is not None and str(newest.value) == str(view.value):
            replayed.append(newest.claim_id)
            continue
        claim = C.EvidenceClaim(
            claim_id=_claim_id(cand, review, view.value), observation_id=cand.observation_id, origin=cand.origin,
            claim_type=CLAIM_TYPE, security_id=cand.security_id, period=cand.period, metric=cand.metric,
            value=view.value, unit=cand.unit, currency=cand.currency, available_at=cand.available_at,
            recorded_at=review.at, evidence_span=_span_for(cand, review), verification=C.Verification.VERIFIED,
            supersedes=newest.claim_id if newest else None)
        if store.put(claim, id_field="claim_id", as_of=review.at.date()):
            created.append(claim.claim_id)
        else:
            replayed.append(claim.claim_id)
    reason = (f"{len(created)} claim(s) written, {len(replayed)} already on the record unchanged, "
              f"{len(refused)} refused; every row keeps available_at from the extraction and recorded_at from "
              f"the review, so a reader bounded by an earlier cutoff cannot see this pass")
    return PublishResult(tuple(created), tuple(replayed), tuple(refused), reason)


def claims_at(store: Store, cutoff: datetime, *, security_ids: set[str] | None = None,
              ignore_recorded: bool = False) -> list[C.EvidenceClaim]:
    """The financial-fact feed a reader at ``cutoff`` may use.

    Same two-clock rule as ``news.news_spans``: a claim must be both available and recorded by then unless the
    caller is deliberately rebuilding history, which is stated in the parameter name rather than assumed.
    """
    rows = [c for c in store.query(C.EvidenceClaim, where="json_extract(payload,'$.claim_type') = ?",
                                   params=(CLAIM_TYPE,))
            if c.available_at <= cutoff and (ignore_recorded or c.recorded_at <= cutoff)]
    if security_ids is not None:
        rows = [c for c in rows if c.security_id in security_ids]
    return sorted(rows, key=lambda c: (c.available_at, c.recorded_at, c.claim_id))


def engine_payload(store: Store, cutoff: datetime, *, security_ids: set[str] | None = None) -> dict[str, Any]:
    """The hand-off a quantitative run can consume: rows of plain values, each traceable to one review.

    Nothing here computes a feature, a forecast or a position — the engine's mathematics stays in the engine.
    """
    rows = []
    for c in claims_at(store, cutoff, security_ids=security_ids):
        rows.append({"claim_id": c.claim_id, "security_id": c.security_id, "metric": c.metric,
                     "period": c.period, "value": str(c.value) if c.value is not None else None,
                     "unit": c.unit, "currency": c.currency, "available_at": c.available_at.isoformat(),
                     "recorded_at": c.recorded_at.isoformat(), "observation_id": c.observation_id,
                     "origin": c.origin.value, "verification": c.verification.value, "supersedes": c.supersedes,
                     "citation": c.evidence_span})
    return {"feed_version": EXPORT_VERSION, "cutoff": cutoff.isoformat(), "claim_type": CLAIM_TYPE,
            "rows": rows, "digest": C.content_hash({"v": EXPORT_VERSION, "rows": rows})}


__all__ = ["EXPORT_VERSION", "CLAIM_TYPE", "VOCABULARY", "PublishResult", "document_rows",
           "event_rows", "source_rows", "snapshot", "canonical", "facts_csv", "publish", "claims_at",
           "engine_payload"]
