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
* the time *this system* actually wrote each of those rows — ``persisted_at``, the trusted write clock. It is a
  third kind of clock, not a third value of the declared ones: a retry of yesterday's page legitimately carries
  yesterday's ``available_at`` and today's write instant, and a view at an earlier instant is bounded by the
  later of the two. ``usable_at`` on each record is that later-of-two, and every filter below uses it;
* and the time a snapshot is allowed to see — the ``as_of`` argument, and nothing else.

So a source publication date never makes a document available, and a failed listing request never implies we
saw a document. ``snapshot`` answers "what did this system know at that instant", which for a decision this
system issued is bounded by ``recorded_at`` as well as ``available_at`` — the same two-clock rule
``news.news_spans`` already applies, reused here rather than re-derived. The write clock joins that bound for the
newsdoc rows that carry it, and ``persistence`` counts the rows that do not instead of assuming them safe. Two
groups in this view have no write-clock column of their own: ``SourceHealth``, whose window is a claim about the
source, so its attempts are bounded by the attempts' own clocks and the health row is reported with the instant it
names (counted in ``no_column``); and the library version and permission rows the document list and the access
gate are built from, which ``capture`` stamps from the trusted clock but a manual filing declares (counted in
``declared_only``).

Access is part of knowing, and it is read on two different axes that must not be collapsed into one. A view is
built for one stated ``use``; the *evidence* axis decides which rows existed at the instant (available and
recorded by then, the version in force then, the grant recorded by then) and the *standing* axis decides what the
record as it exists today permits. Serving a view — a report requested now, a feed handed to a run now, a claim
published now — applies both, so a document the owner withdrew or marked after the instant contributes nothing to
the list, the fact rows, the event excerpts or the engine feed even though the reader asked for an older instant:
the withheld text would otherwise ride out of an old report. Reconstructing what the instant itself permitted
applies the evidence axis alone, and only to a caller who names who is asking and why (:class:`AuditRequest`).

Reconstruction and reproduction are not the same operation, and the difference is the reason both axes are named in
the body. A reconstruction is a new read: it carries its own axis label, its own note, its requester and its own
digest, so it is never the bytes an earlier request produced — and it can show rows that were never issued to
anyone, because the instant's grants say what *could* have been served, not what was. The bytes that were issued
are the files in the reports directory, and reproducing them means reading those files back by their digest
(:func:`egxlab.newsdoc.report.replay`), which refuses a digest it has never issued rather than recomputing a
look-alike. Two properties still follow from keeping the axes apart: a grant given after the instant never opens
an earlier view (the evidence axis has to allow it first, so the standing axis can only narrow), and a withdrawal
after the instant never rewrites an issued artifact (the file stays on disk exactly as it was written, while every
new serving of the same instant is gated). What was withheld, on which axis, and why is counted in the ``access``
section the digest covers — an absence nobody can see is the same thing as a row quietly dropped.

The engine-facing half is deliberately the existing shape: a confirmed fact becomes a
``contracts.EvidenceClaim`` with ``claim_type="financial_fact"`` and ``verification=VERIFIED``, because that is
the kind the fundamental role already reads. No new feed, no new table, no change to any engine mathematics.
Replay writes the same rows again and changes nothing; a correction writes a *new* claim that supersedes the
old one instead of editing it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.library import LibraryPermission, LibraryVersion, USES
from egxlab.newsdoc import events as E
from egxlab.newsdoc import facts as F
from egxlab.newsdoc import health as H
from egxlab.newsdoc.records import (DocumentEvent, FactCandidate, FactReview, FactStatus, FetchAttempt,
                                    PublicationClaim, SourceHealth, usable_from)

EXPORT_VERSION = "newsdoc.export/1"
CLAIM_TYPE = "financial_fact"      # the literal contracts.EvidenceClaim already reserves for this feed
SPAN_MAX = 600
USE_DEFAULT = "search"             # the least-privileged of the library's uses; every view states which it used
_DOC_TOKEN = re.compile(r"\bdoc:(\S+)")

VOCABULARY: tuple[tuple[str, str], ...] = (
    ("when the source says it published", "PublicationClaim.raw_value -> .parsed_at (a claim, never availability)"),
    ("when we asked, and when the answer came", "FetchAttempt.requested_at / .responded_at"),
    ("when a document became usable here", "LibraryVersion.available_at (published_at if stated, else fetch time)"),
    ("when an extraction became usable", "FactCandidate.available_at + extraction_method / method_detail"),
    ("when a review put a fact in force", "FactReview.at + .method + .by"),
    ("when a tag became usable", "DocumentEvent.available_at / .recorded_at"),
    ("when this system actually wrote a row", "persisted_at on the attempt, candidate, review and tag rows; a view "
                                             "bounds them at usable_at, the later of that and the declared clock"),
    ("what a snapshot may see", "the as_of argument, filtered on available_at and usable_at"),
    ("what a decision this system issued may use", "usable_at as well as available_at (WORKER_RULES rule 2)"),
    ("what a view was allowed to show", "access: two axes. evidence — LibraryVersion.sensitivity of the version in "
                                        "force plus the newest LibraryPermission recorded by the cutoff; standing — "
                                        "the newest version's mark and the newest permission on the record today. "
                                        "A served view applies both (it can only narrow); an issued artifact is "
                                        "reproduced with the evidence axis alone"),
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
    """Documents this system held at ``as_of`` — on both clocks. A source date on the page is not availability,
    and an availability date earlier than the row is not evidence that the row existed then: a version written
    after the cutoff is absent whatever its ``available_at`` says, which is the same rule
    ``library.eligible`` applies to a historical scope (``library.py:575``)."""
    rows = []
    for v in store.query(LibraryVersion):
        if v.available_at > as_of or v.recorded_at > as_of:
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
    """Per-source state as it stood at ``as_of``, plus an explicit UNKNOWN for a source nothing was tried from.

    A source enters the list only through an attempt this system had *written* by the cutoff — ``usable_at``, the
    later of ``requested_at``/``responded_at`` and the write clock, not ``requested_at`` alone — so a re-recorded
    old attempt cannot populate a source that was not yet on the record. The health row itself carries no write
    clock: ``newsdoc.health`` rebuilds it from the bounded attempts at the instant it is asked, and a row already
    on the record is read at the instant of its own window.
    """
    ids = source_ids
    if ids is None:
        ids = sorted({a.source_id for a in store.query(FetchAttempt) if a.usable_at <= as_of})
    rows: list[dict] = []
    for sid in ids:
        latest: SourceHealth | None = H.latest(store, sid, as_of=as_of)
        if latest is None:
            rows.append({"source_id": sid, "state": "UNKNOWN", "as_of": _iso(as_of), "attempts": 0,
                         "reason": "no attempt row for this source was usable at this instant — usable means the "
                                   "later of the clocks the delivery declared and the instant this system wrote it "
                                   "— so absence of evidence is recorded as UNKNOWN, not as healthy"})
            continue
        rows.append({"source_id": sid, "state": latest.state.value, "health_id": latest.health_id,
                     "as_of": _iso(latest.as_of), "window_from": _iso(latest.window_from),
                     "attempts": latest.attempts, "by_outcome": dict(latest.by_outcome),
                     "basis_attempts": list(latest.basis_attempts),
                     "last_content_at": _iso(latest.last_content_at), "last_error": latest.last_error,
                     "coverage_note": latest.coverage_note, "reason": latest.reason})
    return sorted(rows, key=lambda r: r["source_id"])


# ------------------------------------------------------------------ what one stated use may show
@dataclass(frozen=True)
class AuditRequest:
    """Who asked for a records-only reading of an instant, and what they are checking — both required, both checked.

    This is the only way to reach the reading that the standing record does not narrow, and it exists as a named
    object rather than a boolean so that the request cannot be made by leaving a flag at its default or by typing
    ``False`` at a call site. A blank answer is not an authorisation: a reader who cannot say who is asking and what
    they are checking is asking for a serving, and a serving is gated on the record as it stands today.

    It does not authorise anything either. It records the ask, carries it into the body (so the digest of a
    records-only reading names it), and it is what the refusal sentences can point back to. Producing bytes that a
    reader may hand on is a different operation — :func:`egxlab.newsdoc.report.replay`, which reads the artifact that
    was actually issued.
    """

    requested_by: str
    purpose: str

    def __post_init__(self) -> None:
        asked = {"requested_by": "who is asking", "purpose": "what is being checked"}
        for name, what in asked.items():
            if not (getattr(self, name) or "").strip():
                raise ValueError(f"a records-only reading needs {name} to say {what}; a blank {name} is a "
                                 f"serving, and a serving is gated on the record as it stands today")


@dataclass(frozen=True)
class AccessView:
    """The library documents one use may show, on both axes, and the reason each other one may not.

    ``standing`` says which axes the view consulted: ``True`` is a view being *served* now (evidence at the instant
    plus the record as it stands today), ``False`` is a *records-only reconstruction* — the grants and marks the
    instant itself carried, consulted because someone named who asked and why. The second is not a way to reproduce
    an issued report: an issued body also carries the axis and the reasons of the pass that wrote it, so a
    reconstruction is a different artifact with a different digest. The bytes that were issued are reproduced from
    the file in the reports directory, by :func:`egxlab.newsdoc.report.replay`.
    """

    use: str
    as_of: datetime
    records_only: AuditRequest | None = None
    allowed: dict[str, str] = field(default_factory=dict)           # doc_key -> version id in force then
    withheld: dict[str, tuple[str, str]] = field(default_factory=dict)   # doc_key -> (reason code, sentence)
    marked_versions: dict[str, str] = field(default_factory=dict)   # version id -> the mark that version itself carries

    @property
    def standing(self) -> bool:
        return self.records_only is None

    @property
    def axis(self) -> str:
        """The short name a consumer labels this answer with — what the test and the payload both call it."""
        return "served" if self.standing else "records-only reconstruction"

    @property
    def governed_by(self) -> str:
        """The clocks the view actually consulted, spelled out — the ``axis`` name is too short to govern with."""
        return "evidence at the instant + standing record" if self.standing else "evidence at the instant only"

    def verdict(self, doc_key: str | None) -> tuple[str, str]:
        """``(allowed|withheld|ungoverned, reason)`` for one row that cites ``doc_key``.

        A row citing no library document is *ungoverned*, never permitted: there is no grant to check, so the
        export says so instead of implying that someone approved it.
        """
        if doc_key is None:
            return "ungoverned", "NO_DOCUMENT"
        if doc_key in self.allowed:
            return "allowed", ""
        if doc_key in self.withheld:
            return "withheld", self.withheld[doc_key][0]
        return "ungoverned", "NO_LIBRARY_DOCUMENT"

    def reason_for(self, doc_key: str) -> str:
        return self.withheld[doc_key][1]


def _standing_refusal(versions: list[LibraryVersion], permissions: list[LibraryPermission], key: str,
                      *, use: str) -> tuple[str, str] | None:
    """What the record as it stands *today* refuses for ``key``, or ``None`` when it permits the use.

    This is ``library.eligible``'s reading (``library.py:563``): the newest version's mark alongside the mark of
    the version the view is built on, and the newest permission row of all time. It can only ever narrow a view
    the evidence axis already allowed — a wider standing grant reaching an earlier instant is refused by that
    axis before this function is consulted, so the standing axis never widens history.
    """
    vs = sorted((v for v in versions if v.doc_key == key), key=lambda v: v.version)
    latest = vs[-1]
    if latest.sensitivity != "normal":
        return (f"NOW_{latest.sensitivity.upper()}",
                f"version {latest.version} of {key!r} is marked {latest.sensitivity!r} on the record as it stands "
                f"now, although the version in force at this instant was not: this view is being served today, so "
                f"{latest.sensitivity} text is not handed on")
    ps = sorted((p for p in permissions if p.doc_key == key), key=lambda p: p.seq)
    if not ps:
        return ("NOW_NO_PERMISSION",
                f"the record as it stands now holds no permission row for {key!r} at all, so this view is served "
                f"without a grant behind it")
    now = ps[-1]
    if not now.uses:
        return ("NOW_WITHDRAWN",
                f"permission seq {now.seq} (by {now.granted_by!r}, recorded {now.recorded_at.isoformat()}) grants "
                f"no use at all: the owner took this document back after the instant this view describes, and a "
                f"withdrawal applies to every view served from then on. What was handed out before it stays on "
                f"disk as it was issued; reading those bytes back is newsdoc.report.replay, not another serving.")
    if use not in now.uses:
        return ("NOW_USE_NOT_GRANTED",
                f"permission seq {now.seq} (by {now.granted_by!r}) grants {list(now.uses)}, which does not include "
                f"{use!r}, although the grant in force at this instant did: the narrowing is part of the record "
                f"this view is served from, so this use cannot be served at this instant today.")
    return None


def access_view(store: Store, as_of: datetime, *, use: str = USE_DEFAULT,
                records_only: AuditRequest | None = None) -> AccessView:
    """The gate for a view of ``as_of``: the evidence axis always, and the standing record unless the ask is bounded.

    The evidence half copies ``library.eligible`` (``library.py:563``), with three differences, each forced by the
    fact that a snapshot is a record someone may hold rather than a live question:

    * the governing permission is the newest row **recorded at or before the cutoff**, not ``ps[-1]`` of all time.
      That reading alone would let a grant written later open an earlier view — precisely the retroactive
      widening the owner policy forbids — and would let a page stay readable after the owner took it back;
    * the mark is the one on the **version in force then**. A restatement written after the instant must not reset
      an earlier mark, in either direction;
    * the origin scope is not applied. The export answers about one home's own store, whose mode is uniform, while
      ``ask`` can be pointed at a scope; the report states the home's mode in its banner instead.

    ``records_only=None`` (the default, and the only reading a caller may hand to a reader) then puts the standing
    record over that view, so a withdrawal or a restrictive mark arriving later hides the document from a
    historical output being served now. It can only ever take rows away: an instant the evidence axis refused
    stays refused for the reason it was refused, and the reason codes named ``NOW_*`` are the ones the standing
    record alone produced.

    A :class:`AuditRequest` asks for the evidence axis alone — the *records-only reconstruction*, for a caller who
    has to establish what the grants in force at that instant permitted. It is not a reproduction of an issued
    artifact and does not claim to be one: the reconstruction names who asked and why inside the payload, so its
    digest is its own. It never widens what the instant itself refused, and it does not make a saved report, a
    published claim or a served feed possible — see :func:`egxlab.newsdoc.report.save` and ``publish``.

    ``marked_versions`` is a third thing, neither axis: a version whose own record says ``restricted`` or
    ``holdout`` is named here whatever the key-level gate concluded, because the document list would otherwise
    print that version's title on the strength of a *later* version being normal. ``newsdoc.export.snapshot`` keeps
    those rows out of the list and accounts for them; who may read the text itself is the library's question.
    """
    if use not in USES:
        raise ValueError(f"unknown use {use!r}: the library knows {list(USES)}")
    versions = store.query(LibraryVersion)
    permissions = store.query(LibraryPermission)
    marked = {v.version_id: v.sensitivity for v in versions
              if v.sensitivity != "normal" and v.available_at <= as_of and v.recorded_at <= as_of}
    allowed: dict[str, str] = {}
    withheld: dict[str, tuple[str, str]] = {}
    for key in sorted({v.doc_key for v in versions}):
        known = sorted((v for v in versions if v.doc_key == key
                        and v.available_at <= as_of and v.recorded_at <= as_of), key=lambda v: v.version)
        grants = sorted((p for p in permissions if p.doc_key == key and p.recorded_at <= as_of), key=lambda p: p.seq)
        if not known:
            withheld[key] = ("NO_VERSION_AT_INSTANT",
                             f"no version of {key!r} was both available and recorded by this instant, so no grant "
                             f"of it existed to consult")
            continue
        chosen = known[-1]
        if chosen.sensitivity != "normal":
            withheld[key] = (chosen.sensitivity.upper(),
                             f"version {chosen.version} of {key!r} is marked {chosen.sensitivity!r} at this "
                             f"instant; {chosen.sensitivity} text is never handed on")
            continue
        if not grants:
            withheld[key] = ("NO_PERMISSION",
                             f"no permission record for {key!r} had been written at this instant, so nothing was "
                             f"granted to it")
            continue
        gov = grants[-1]
        if not gov.uses:
            withheld[key] = ("WITHDRAWN",
                             f"permission seq {gov.seq} (by {gov.granted_by!r}, recorded "
                             f"{gov.recorded_at.isoformat()}) grants no use at all: an owner withdrawal stays in "
                             f"force until the owner lifts it")
            continue
        if use not in gov.uses:
            withheld[key] = ("USE_NOT_GRANTED",
                             f"permission seq {gov.seq} (by {gov.granted_by!r}) grants {list(gov.uses)}, which "
                             f"does not include {use!r}")
            continue
        allowed[key] = chosen.version_id
    if records_only is None:
        for key in sorted(allowed):
            refusal = _standing_refusal(versions, permissions, key, use=use)
            if refusal is not None:
                withheld[key] = refusal
                del allowed[key]
    return AccessView(use=use, as_of=as_of, records_only=records_only, allowed=allowed, withheld=withheld,
                      marked_versions=marked)


def _gate(rows: list[dict], view: AccessView) -> tuple[list[dict], int, int, dict[str, str]]:
    """One time-filtered section split into what this use may show, and the account of what it may not.

    Returns ``(kept, withheld_rows, ungoverned_rows, reason per withheld document key)``. Counting is the point:
    a row the gate refused has to leave the view as a number the reader can see, not as nothing at all.
    """
    kept: list[dict] = []
    reasons: dict[str, str] = {}
    ungoverned = withheld = 0
    for row in rows:
        verdict, reason = view.verdict(row.get("doc_key"))
        if verdict == "withheld":
            withheld += 1
            reasons[row["doc_key"]] = reason
            continue
        if verdict == "ungoverned":
            ungoverned += 1
        kept.append(row)
    return kept, withheld, ungoverned, reasons


def _marked_back(rows: list[dict], view: AccessView) -> tuple[list[dict], list[dict]]:
    """Document rows split by the mark each row's *own version* carries: ``(shown, held)``.

    The key-level gate asks about the version in force at the instant and the one standing now. Neither question
    reaches an older row of the same key, so a document whose v1 was written ``restricted`` and whose v2 is normal
    would otherwise print v1's title in the list with nothing counted as withheld — the leak G4-6 named. Only rows
    for a key the view allows pass through here: a key already refused is accounted for once, by its own reason,
    and its versions must not be counted twice.

    What this closes is the title in the list. Rows *citing* a marked version — a fact number or an event excerpt —
    cite the document key and an observation, never a version id, so no field on them says which version they were
    read from; that binding is not invented here, and whether a marked revision also holds the key back is the
    governed question the held Gate 5 candidate speaks to. The limit is stated in the snapshot's notes rather than
    assumed away.
    """
    shown: list[dict] = []
    held: list[dict] = []
    for row in rows:
        if row["version_id"] in view.marked_versions and row["doc_key"] not in view.withheld:
            held.append(row)
        else:
            shown.append(row)
    return shown, held


# ------------------------------------------------------------------ how much of this view the write clock bounds
def persistence(store: Store, as_of: datetime) -> dict[str, int]:
    """How much of the state behind this view the trusted write clock actually bounds.

    Four populations, each named for what it is:

    * ``bounded`` — newsdoc rows inside the view (``usable_at <= as_of``) carrying a ``persisted_at`` this system
      stamped itself. For these the promise "nothing later than this instant appears here" holds outright;
    * ``unbounded`` — rows of those same four types inside the view with no write clock, so bounded only by what
      their writer declared. Every writer of these types stamps the clock, so a row counted here is one the store
      already held from before the field existed, and the view says so instead of assuming it safe;
    * ``no_column`` — the rows this view reaches whose record type has no write-clock field at all, summed over
      the three kinds named in ``no_column_of``:
      ``source_health`` — ``SourceHealth`` has no write-clock field: ``newsdoc.health`` derives state from the
      bounded attempts as of the instant it is asked, and a row already on the record states the window it
      covers, so counting these separately keeps the attempt bound from being read as a bound on the health
      record itself;
      ``publication_claims`` — a date the source printed, kept in ``PublicationClaim`` with the instant this
      system read it; the row carries no persistence column, so what bounds it in a view is the document row it
      was read for, not the claim itself;
      ``feed_claims`` — the ``financial_fact`` ``EvidenceClaim`` rows this package publishes. They are a shared
      record type from ``egxlab.contracts``, stamped only with the store's own envelope, which no newsdoc filter
      reads, so a feed row is bounded by the confirmation behind it rather than by a clock of its own;
    * ``declared_only`` — the library rows the document list and the access gate are built from. The library's
      records have no write-clock field at all: ``newsdoc.capture`` sets their ``recorded_at`` from the trusted
      clock, but a ``library add`` through the command line declares its own instant, and permission rows sit
      outside this package entirely. The count makes the boundary of the guarantee visible rather than implying
      that it covers the whole view.
    """
    rows = [r for r in (list(store.query(DocumentEvent)) + list(store.query(FactCandidate))
                        + list(store.query(FactReview)) + list(store.query(FetchAttempt)))
            if r.usable_at <= as_of]
    bounded = sum(1 for r in rows if r.persisted_at is not None)
    health = sum(1 for sid in sorted({h.source_id for h in store.query(SourceHealth) if h.as_of <= as_of})
                 if H.latest(store, sid, as_of=as_of) is not None)
    claims = sum(1 for c in store.query(PublicationClaim) if c.observed_at <= as_of)
    feed = sum(1 for c in store.query(C.EvidenceClaim, where="json_extract(payload,'$.claim_type') = ?",
                                      params=(CLAIM_TYPE,))
               if c.recorded_at <= as_of)
    declared = sum(1 for r in list(store.query(LibraryVersion)) + list(store.query(LibraryPermission))
                   if r.recorded_at <= as_of)
    no_column = {"source_health": health, "publication_claims": claims, "feed_claims": feed}
    return {"bounded": bounded, "unbounded": len(rows) - bounded, "no_column": sum(no_column.values()),
            "no_column_of": no_column, "declared_only": declared}


# ------------------------------------------------------------------ the snapshot
def snapshot(store: Store, as_of: datetime, *, security_id: str | None = None,
             source_ids: list[str] | None = None, use: str = USE_DEFAULT,
             records_only: AuditRequest | None = None) -> dict[str, Any]:
    """What this system knew at ``as_of`` and this ``use`` is allowed to show — and what it chose not to hand on.

    Every list is ordered by its own timestamps and then by id, and the digest covers the whole payload, so two
    runs over the same state are byte-identical and any later arrival that changes this view is visible as a
    different digest rather than a silent edit. The ``access`` section is inside that payload on purpose: a gate
    the digest could not see would let a withheld row come back as an unchanged snapshot.

    The default, and the only reading a caller may hand to a reader, gates on the record as it stands today as well
    as the record as it stood then, so material withdrawn or marked since is absent from a historical view served
    now. :class:`AuditRequest` asks for the records-only reconstruction instead — what the grants and marks in
    force at that instant permitted, with the standing record not consulted — and it is a separate operation from
    reproducing an artifact that was issued. A reconstruction is never those bytes: it names the axis and the ask
    inside the payload, so its digest is its own, and it can show rows that were never issued to anyone. The
    artifact actually handed out is read back by :func:`egxlab.newsdoc.report.replay`, by its digest, and refuses a
    digest that was never issued rather than recomputing a look-alike.
    """
    view = access_view(store, as_of, use=use, records_only=records_only)
    documents, docs_cut, _, doc_reasons = _gate(document_rows(store, as_of), view)
    documents, marked_docs = _marked_back(documents, view)
    docs_cut += len(marked_docs)
    facts, facts_cut, facts_free, fact_reasons = _gate(F.export_rows(store, as_of, security_id=security_id), view)
    events, events_cut, events_free, event_reasons = _gate(
        event_rows(store, as_of, security_id=security_id), view)
    sources = source_rows(store, as_of, source_ids=source_ids)
    excluded: dict[str, int] = {}
    for row in F.review_view(store, as_of, security_id=security_id):
        if row.status is not FactStatus.CONFIRMED:
            excluded[row.status.value.lower()] = excluded.get(row.status.value.lower(), 0) + 1
    unattributed = sum(1 for r in facts if not r["security_id"])
    seen: dict[str, str] = {}
    for reason_map in (doc_reasons, fact_reasons, event_reasons):
        seen.update(reason_map)
    withheld = [{"doc_key": key, "reason": view.withheld[key][0], "detail": view.reason_for(key)}
                for key in sorted(seen)]
    by_standing = sorted(key for key in seen if view.withheld[key][0].startswith("NOW_"))
    notes = [f"{unattributed} confirmed fact row(s) carry no security id; they are exported unattributed "
             f"rather than linked by a guess",
             "tokens whose printed row label matches no known metric are never stored as rows; each "
             "extraction reports them with its own line (see newsdoc.facts.propose)",
             "a source-stated publication date is a claim on the record, not availability: see "
             "PublicationClaim and the published_at/available_at pair on every document row"]
    if by_standing:
        notes.append(f"{len(by_standing)} document(s) were readable at this instant but are held back because of a "
                     f"restriction the record carries *now*: this view is served today, not reproduced. The bytes "
                     f"an earlier serving issued are on disk and are read back by newsdoc.report.replay with their "
                     f"digest; what the instant's own grants permitted is a records-only reconstruction, a separate "
                     f"ask that names who requested it and what it checks, and neither of those is a new serving")
    if view.records_only is not None:
        notes.append(f"this body is a records-only reconstruction, asked for by {view.records_only.requested_by!r} "
                     f"to check {view.records_only.purpose!r}: it was gated on the records that existed at the "
                     f"instant alone, so it says what the grants in force then permitted — not what was ever issued "
                     f"to anyone. It is not a view to hand on while the standing record says otherwise, it is not a "
                     f"reproduction of an issued artifact (this sentence is inside its own digest), and it cannot "
                     f"be saved as a report or published as a claim")
    if marked_docs:
        notes.append(f"{len(marked_docs)} version(s) shown by the key-level gate carry a restrictive mark on their "
                     f"own row, so their titles are held out of the document list and counted in "
                     f"access.marked_versions: a later normal version of the same key does not make a marked "
                     f"version's title readable. Fact and event rows cite the document key, never a version id, so "
                     f"this counts the titles held back and cannot claim that every number behind this key came "
                     f"from an unmarked version")
    if withheld:
        notes.append(f"use {use!r} was not allowed to show {len(withheld)} document(s) at this instant: the rows "
                     f"they carry are absent above and only the counts and reasons in access remain")
    if facts_free or events_free:
        notes.append(f"{facts_free + events_free} row(s) cite no library document, so no grant governs them: they "
                     f"are counted as ungoverned rather than reported as permitted")
    bounded_rows = persistence(store, as_of)
    if bounded_rows["unbounded"]:
        notes.append(f"{bounded_rows['unbounded']} row(s) in the state behind this view carry no write clock "
                     f"(persisted_at), so they are bounded only by the clocks their writer declared; the promise "
                     f"that nothing later than this instant appears is supported outright for the "
                     f"{bounded_rows['bounded']} row(s) that do carry one")
    if bounded_rows["declared_only"]:
        notes.append(f"{bounded_rows['declared_only']} library row(s) behind the document list and the access gate "
                     f"have no write-clock field at all, so they are bounded by the recorded_at their writer gave "
                     f"it — the instant capture stamps from the trusted clock, but a manual filing declares its own")
    clockless = bounded_rows["no_column_of"]
    if sources:
        notes.append(f"{clockless['source_health']} source state(s) of the {len(sources)} shown here come from "
                     f"newsdoc.health, whose record carries no write-clock column at all: the attempts inside each "
                     f"window are bounded by their own clocks here, and the health row states the instant its "
                     f"window covers, not the instant it was derived")
    if clockless["publication_claims"] or clockless["feed_claims"]:
        notes.append(f"{clockless['publication_claims']} publication claim(s) and {clockless['feed_claims']} feed "
                     f"claim(s) behind this view sit in record types with no write-clock column either — "
                     f"PublicationClaim records the instant the date was read, and the shared EvidenceClaim row "
                     f"only the available_at and recorded_at its publisher passed — so neither is bounded by a "
                     f"clock this system read for itself, and both are counted here rather than in the promise "
                     f"above")
    body: dict[str, Any] = {
        "export_version": EXPORT_VERSION, "as_of": as_of.isoformat(),
        "vocabulary": [{"question": q, "field": f} for q, f in VOCABULARY],
        "policy": F.POLICY_VERSION, "rule_version": E.RULE_VERSION,
        "facts": facts, "events": events, "documents": documents, "sources": sources,
        "excluded": excluded,
        "persistence": bounded_rows,
        "access": {"use": use, "axis": view.axis,
                   "requested_by": view.records_only.requested_by if view.records_only else None,
                   "purpose": view.records_only.purpose if view.records_only else None,
                   "governed_by": view.governed_by,
                   "withheld": {"documents": docs_cut, "facts": facts_cut, "events": events_cut},
                   "documents": withheld, "by_standing_record": len(by_standing),
                   "marked_versions": [{"doc_key": r["doc_key"], "version": r["version"],
                                        "version_id": r["version_id"], "mark": view.marked_versions[r["version_id"]]}
                                       for r in marked_docs],
                   "ungoverned": {"facts": facts_free, "events": events_free}},
        "notes": notes,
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
    """The citation a claim carries, with the access-bearing token first.

    ``doc:`` leads because the span is capped and a reader-side gate that lost the document key would read as
    *no document behind this number* and let the row through. The printed figure is the part worth cutting.
    """
    raw = (cand.raw_text or "")[:120]
    return _slim(f"doc:{cand.doc_key or '-'} fact:{cand.fact_id} review:{review.review_id} "
                 f"at:{review.at.isoformat()} by:{review.by} "
                 f"method:{review.method} policy:{F.POLICY_VERSION} anchor:{cand.anchor or '-'} "
                 f"page:{cand.page if cand.page is not None else '-'} "
                 f"as_printed:{raw!r}")[:SPAN_MAX]


def _doc_of(span: str | None) -> str | None:
    """The document a claim's citation names, or ``None`` when it names none (or the key was never there)."""
    match = _DOC_TOKEN.search(span or "")
    if match is None or match.group(1) == "-":
        return None
    return match.group(1)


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


def publish(store: Store, *, at: datetime, security_id: str | None = None,
            use: str = USE_DEFAULT) -> PublishResult:
    """Write one claim per fact confirmed at ``at`` and allowed for ``use``, and nothing for anything else.

    ``recorded_at`` on the claim is the review's own usable instant — the later of the date the review declares
    and the write clock it carries — not the moment this function happens to run: the claim states a decision
    this system made then, and the publish clock is inside the citation. That is what keeps a rebuild reproducible
    while ``claims_at`` still refuses to show a T3 confirmation to a T2 reader, even when the confirmation is
    dated T1 and re-run today.
    A candidate whose observation row is absent is refused, not published with a dangling provenance pointer.
    A candidate whose document this ``use`` may not show is refused for the same reason and says which document
    and which rule: a ``VERIFIED`` financial fact is the one door the quantitative role reads, so a restricted
    page must not walk through it as a number after being stopped as a sentence.

    There is no access-axis parameter here, and that is deliberate. Publishing writes a new ``VERIFIED`` claim into
    the present, so the standing record is always consulted: a page the owner took back or marked is not published
    now, even for a confirmation dated before the withdrawal. A reconstruction of what an earlier instant permitted
    is a reading, not an issuance — :class:`AuditRequest` reaches it, and nothing that takes one writes a claim. An
    older feed that was already issued stays where it was issued (``report.replay`` reads those bytes back); no
    call here can create a second one.
    """
    created: list[str] = []
    replayed: list[str] = []
    refused: list[tuple[str, str]] = []
    view = access_view(store, at, use=use)
    for entry in F.confirmed(store, at, security_id=security_id):
        cand, review = entry.candidate, entry.review
        verdict, reason = view.verdict(cand.doc_key)
        if verdict == "withheld":
            kept = len(_prior_claims(store, cand.fact_id))
            refused.append((cand.fact_id, f"{cand.doc_key!r} is not usable for {use!r} as this pass is gated "
                                          f"({reason} — {view.reason_for(cand.doc_key)}); no claim was written" +
                                          (f", and the {kept} claim(s) already on the record stay there untouched "
                                           f"but are hidden by claims_at from every reader now, including one "
                                           f"asking for the earlier instant, because a served feed is gated on "
                                           f"the standing record as well as the instant"
                                           if kept else "")))
            continue
        if review is None:
            refused.append((cand.fact_id, "confirmed with no review row on the record; nothing was published"))
            continue
        if store.get_observation(cand.observation_id) is None:
            refused.append((cand.fact_id, f"observation {cand.observation_id} is not on the record; a claim "
                                          f"cannot cite a source this system never held"))
            continue
        priors = _prior_claims(store, cand.fact_id)
        reviewed_at = usable_from(review.at, review.persisted_at)
        newest = max((p for p in priors if p.recorded_at <= reviewed_at), key=lambda p: p.recorded_at, default=None)
        if newest is not None and str(newest.value) == str(entry.value):
            replayed.append(newest.claim_id)
            continue
        claim = C.EvidenceClaim(
            claim_id=_claim_id(cand, review, entry.value), observation_id=cand.observation_id, origin=cand.origin,
            claim_type=CLAIM_TYPE, security_id=cand.security_id, period=cand.period, metric=cand.metric,
            value=entry.value, unit=cand.unit, currency=cand.currency, available_at=cand.available_at,
            recorded_at=reviewed_at, evidence_span=_span_for(cand, review), verification=C.Verification.VERIFIED,
            supersedes=newest.claim_id if newest else None)
        if store.put(claim, id_field="claim_id", as_of=review.at.date()):
            created.append(claim.claim_id)
        else:
            replayed.append(claim.claim_id)
    reason = (f"{len(created)} claim(s) written, {len(replayed)} already on the record unchanged, "
              f"{len(refused)} refused for use {use!r}; every row keeps available_at from the extraction and "
              f"recorded_at from the review, so a reader bounded by an earlier cutoff cannot see this pass")
    return PublishResult(tuple(created), tuple(replayed), tuple(refused), reason)


def _claims_on_record(store: Store, cutoff: datetime, *, security_ids: set[str] | None = None,
                      ignore_recorded: bool = False) -> list[C.EvidenceClaim]:
    """The financial-fact rows this system had written by ``cutoff``, before any access question."""
    rows = [c for c in store.query(C.EvidenceClaim, where="json_extract(payload,'$.claim_type') = ?",
                                   params=(CLAIM_TYPE,))
            if c.available_at <= cutoff and (ignore_recorded or c.recorded_at <= cutoff)]
    if security_ids is not None:
        rows = [c for c in rows if c.security_id in security_ids]
    return sorted(rows, key=lambda c: (c.available_at, c.recorded_at, c.claim_id))


def _feed_identity(*, use: str, cutoff: datetime, view: AccessView, rows: list[dict]) -> str:
    """The one hash that says which feed these rows are — rows, and everything that decided which rows they are.

    The axis and the ask belong in it, not beside it. Two feeds carrying identical rows on different axes are
    different answers to different questions, and a digest that described only the rows would let one be passed off
    as the other — which is what made an earlier feed digest unreadable as an identity.
    """
    return C.content_hash({"v": EXPORT_VERSION, "use": use, "cutoff": cutoff.isoformat(),
                           "axis": view.axis,
                           "requested_by": view.records_only.requested_by if view.records_only else None,
                           "purpose": view.records_only.purpose if view.records_only else None,
                           "rows": rows})


def _feed_row(c: C.EvidenceClaim) -> dict[str, Any]:
    """One published claim as the feed states it — the row shape the identity digest is computed over.

    ``claims_at`` and ``engine_payload`` share it deliberately: two surfaces describing the same feed have to
    produce the same digest, or "same rows" would be a claim each of them makes on its own terms.
    """
    return {"claim_id": c.claim_id, "security_id": c.security_id, "metric": c.metric,
            "period": c.period, "value": str(c.value) if c.value is not None else None,
            "unit": c.unit, "currency": c.currency, "available_at": c.available_at.isoformat(),
            "recorded_at": c.recorded_at.isoformat(), "observation_id": c.observation_id,
            "origin": c.origin.value, "verification": c.verification.value, "supersedes": c.supersedes,
            "citation": c.evidence_span}


@dataclass(frozen=True)
class FeedAt:
    """The financial-fact rows a reader was handed, with the identity of the reading that produced them.

    A bare list of claims cannot say which axis gated it, for which use, or whether someone asked for a
    reconstruction; the rows are only half an answer. ``digest`` is
    :func:`_feed_identity`, so a caller can tell whether two feeds are the same feed rather than merely the same
    numbers, and ``withheld`` tells a gated feed from a small one.

    Deliberately *not* a tuple or a list. A caller that writes ``claims_at(store, t) == []`` or
    ``len(claims_at(store, t))`` against a tuple-shaped result gets a quiet, wrong answer — the length of the
    label, not of the feed — and a gated feed would read as a small one. This type has no length and does not
    compare equal to a list, so both mistakes raise or fail at the call site; the rows are at ``.claims``.
    """

    claims: tuple[C.EvidenceClaim, ...]
    cutoff: datetime
    use: str
    axis: str
    requested_by: str | None
    purpose: str | None
    withheld: int
    digest: str


def claims_at(store: Store, cutoff: datetime, *, security_ids: set[str] | None = None,
              ignore_recorded: bool = False, use: str = USE_DEFAULT,
              records_only: AuditRequest | None = None) -> FeedAt:
    """The financial-fact feed a reader at ``cutoff`` may be handed for ``use``, labelled with the reading that made it.

    Same two-clock rule as ``news.news_spans``: a claim must be both available and recorded by then unless the
    caller is deliberately rebuilding history, which is stated in the parameter name rather than assumed. On top
    of that, the document the citation names is gated on both access axes — as it stood at ``cutoff`` *and* as it
    stands now — so an owner withdrawal hides the claim from every reader served after it, whoever asks for which
    instant, while a grant given later does not hand the claim back to an earlier reader.

    ``records_only`` is the records-only reconstruction of the instant's own grants and has to answer for itself:
    the ask is named on the result and inside its digest. The claim rows themselves are never edited or deleted by
    any of this, and no reading — on either axis — writes one; an issued feed is reproduced from the artifact, not
    re-derived (``egxlab.newsdoc.report.replay``). ``ignore_recorded`` relaxes the clock, never the gate.
    """
    view = access_view(store, cutoff, use=use, records_only=records_only)
    on_record = _claims_on_record(store, cutoff, security_ids=security_ids, ignore_recorded=ignore_recorded)
    visible = [c for c in on_record if view.verdict(_doc_of(c.evidence_span))[0] != "withheld"]
    return FeedAt(claims=tuple(visible), cutoff=cutoff, use=use, axis=view.axis,
                  requested_by=view.records_only.requested_by if view.records_only else None,
                  purpose=view.records_only.purpose if view.records_only else None,
                  withheld=len(on_record) - len(visible),
                  digest=_feed_identity(use=use, cutoff=cutoff, view=view,
                                        rows=[_feed_row(c) for c in visible]))


def engine_payload(store: Store, cutoff: datetime, *, security_ids: set[str] | None = None,
                   use: str = USE_DEFAULT, records_only: AuditRequest | None = None) -> dict[str, Any]:
    """The hand-off a quantitative run can consume: rows of plain values, each traceable to one review.

    Nothing here computes a feature, a forecast or a position — the engine's mathematics stays in the engine.
    The count of claims the gate held back travels with the rows, so a consumer can tell a gated feed from a
    small one.

    The rows and the digest come from :func:`claims_at` rather than from a second reading of the store: this
    payload and that feed are the same answer in two encodings, and two implementations of one gate could drift
    into agreeing on the rows while disagreeing on what identifies them. The axis is named beside the rows and put
    inside the digest, because a run handed a records-only reconstruction is not a run handed today's feed.
    """
    feed = claims_at(store, cutoff, security_ids=security_ids, use=use, records_only=records_only)
    view = access_view(store, cutoff, use=use, records_only=records_only)
    return {"feed_version": EXPORT_VERSION, "cutoff": cutoff.isoformat(), "claim_type": CLAIM_TYPE,
            "use": feed.use, "axis": feed.axis, "governed_by": view.governed_by,
            "requested_by": feed.requested_by, "purpose": feed.purpose,
            "rows": [_feed_row(c) for c in feed.claims], "withheld_claims": feed.withheld,
            "digest": feed.digest}


__all__ = ["EXPORT_VERSION", "CLAIM_TYPE", "USE_DEFAULT", "VOCABULARY", "PublishResult", "AccessView",
           "AuditRequest", "FeedAt",
           "document_rows", "event_rows", "source_rows", "access_view", "snapshot", "canonical", "facts_csv",
           "publish", "claims_at", "engine_payload", "persistence"]
