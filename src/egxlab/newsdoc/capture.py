"""Capture: fetch attempts, raw retention and publication claims.

The rule this module exists to enforce is that an attempt is never the same thing as evidence. A
blocked, challenged, throttled, empty or redirected response is recorded with its bytes and stays
``valid_content = False``; only ``AttemptOutcome.CONTENT`` says the route delivered usable material,
and only an outcome in ``AttemptOutcome.is_promotable`` (CONTENT, or MANUAL_INTAKE for a file a human
supplied) may be promoted to a ``SourceObservation`` and, when a document key is supplied, to a
versioned library document. The two sets are deliberately different: manual material is evidence
about the company, never evidence about the feed.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable
from zoneinfo import ZoneInfo

from egxlab import contracts as C
from egxlab import library
from egxlab.config import Settings
from egxlab.db.store import IdempotencyConflict, Store
from egxlab.extract.common import end_of_day_cairo, make_observation
from egxlab.newsdoc import records
from egxlab.newsdoc.records import AttemptOutcome, FetchAttempt, PublicationClaim, usable_from
from egxlab.contracts import utcnow

CAIRO = ZoneInfo("Africa/Cairo")
PARSER_VERSION = "newsdoc.capture/1"

EXT_BY_TYPE = {
    "text/html": ".html", "application/xhtml+xml": ".html", "text/plain": ".txt",
    "application/json": ".json", "text/json": ".json", "application/pdf": ".pdf",
    "application/xml": ".xml", "text/xml": ".xml", "application/rss+xml": ".xml",
    "application/atom+xml": ".xml",
}

# Markers observed in bytes actually captured from this machine on 2026-11-03 (F5 BIG-IP ASM on
# beta.egx.com.eg robots/sitemap, Imperva Incapsula on cibeg.com) plus the common Cloudflare shapes.
CHALLENGE_MARKERS: tuple[tuple[str, bytes], ...] = (
    ("F5_BIGIP_ASM", b"Request Rejected"),
    ("F5_BIGIP_ASM", b"supportID"),
    ("Imperva_Incapsula", b"_Incapsula_Resource"),
    ("Imperva_Incapsula", b"Incapsula incident ID"),
    ("Cloudflare", b"cf-chl"),
    ("Cloudflare", b"Just a moment"),
    ("Cloudflare", b"Attention Required! | Cloudflare"),
)

_WS = re.compile(rb"[\s\x00-\x20]+")
_TAG = re.compile(rb"<[^>]+>")
_SCRIPT_STYLE = re.compile(rb"<\s*(script|style)\b[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL)

# A caller that never got a response says why by prefixing ``error`` with one of these keys
# ("timeout: read timed out after 30s"); the bare prefix decides the outcome label.
_ERROR_OUTCOMES = {"timeout": AttemptOutcome.TIMEOUT, "transport_error": AttemptOutcome.TRANSPORT_ERROR,
                   "robots_disallowed": AttemptOutcome.ROBOTS_DISALLOWED,
                   "budget_exhausted": AttemptOutcome.BUDGET_EXHAUSTED, "error": AttemptOutcome.ERROR}


def content_type_of(headers: dict[str, str]) -> str:
    for k, v in headers.items():
        if k.lower() == "content-type":
            return v.split(";")[0].strip().lower()
    return ""


def extension_for(headers: dict[str, str], url: str) -> str:
    ext = EXT_BY_TYPE.get(content_type_of(headers))
    if ext:
        return ext
    tail = url.split("?", 1)[0].rstrip("/").rsplit(".", 1)
    if len(tail) == 2 and 1 <= len(tail[1]) <= 5 and tail[1].isalnum():
        return "." + tail[1].lower()
    return ".bin"


def looks_empty(body: bytes) -> bool:
    """A shell with nothing in it: no visible text once tags and script/style payloads are stripped."""
    if not body:
        return True
    without_payload = _SCRIPT_STYLE.sub(b"", body)
    visible = _TAG.sub(b"", _WS.sub(b"", without_payload))
    return not visible.strip()


def find_challenge(body: bytes) -> str | None:
    for vendor, marker in CHALLENGE_MARKERS:
        if marker in body:
            return vendor
    return None


def classify(status: int | None, body: bytes, headers: dict[str, str], *,
             empty_test: Callable[[bytes, dict[str, str]], bool] | None = None) -> tuple[AttemptOutcome, str | None]:
    """Decide what an attempt produced. Challenge markers win over a 200 status: a WAF page arrives as 200."""
    vendor = find_challenge(body)
    if vendor:
        return AttemptOutcome.CHALLENGE, vendor
    if status is None:
        return AttemptOutcome.TRANSPORT_ERROR, None
    if status == 429 or headers.get("Retry-After") or headers.get("retry-after"):
        return AttemptOutcome.THROTTLED, None
    if 300 <= status < 400:
        return AttemptOutcome.REDIRECT, None
    if status >= 400:
        return AttemptOutcome.HTTP_ERROR, None
    if looks_empty(body) or (empty_test is not None and empty_test(body, headers)):
        return AttemptOutcome.EMPTY_TEMPLATE, None
    return AttemptOutcome.CONTENT, None


def classify_declared(body: bytes, headers: dict[str, str], *,
                      empty_test: Callable[[bytes, dict[str, str]], bool] | None = None) -> tuple[AttemptOutcome, str | None]:
    """Decide what a human-supplied file actually contains.

    A declaration of provenance is allowed; a declaration of quality is not. The two tests that a
    block page or a hollow shell cannot be talked around still run, so a caller who claims
    ``MANUAL_INTAKE`` for a WAF page saved from a browser gets CHALLENGE, and one who claims it for
    an empty template gets EMPTY_TEMPLATE. Nothing here can upgrade an outcome.
    """
    vendor = find_challenge(body)
    if vendor:
        return AttemptOutcome.CHALLENGE, vendor
    if looks_empty(body) or (empty_test is not None and empty_test(body, headers)):
        return AttemptOutcome.EMPTY_TEMPLATE, None
    return AttemptOutcome.MANUAL_INTAKE, None


_MARKS = ("normal", "restricted", "holdout")     # the library's own scale, loosest first
_GRANT_BASIS_MAX = 300                            # what library._put_permission keeps of a basis
_GRANT_BY_MAX = 120                               # what library._put_permission keeps of a name


def _normalise_mark(sensitivity: str | None) -> str | None:
    """Read a stated mark the way the library spells it, or refuse it. Never guess one.

    ``"Restricted"`` and ``"holdout "`` used to match no mark and were dropped on the floor, so a page handed in
    as restricted stayed ``normal`` and readable — the caller believed it had marked the document and the record
    said nothing. Case and surrounding whitespace carry no meaning a reader could disagree about, so they are
    folded; anything else that is not one of the library's three marks raises before a byte is written, because
    the only other reading is the silent downgrade that caused this.
    """
    if sensitivity is None:
        return None
    folded = sensitivity.strip().lower()
    if folded not in _MARKS:
        raise ValueError(f"unknown sensitivity {sensitivity!r}: the library marks a document "
                         f"{', '.join(_MARKS)} and nothing else. Spell one of those, or say none at all and the "
                         f"mark already on the record is carried forward")
    return folded



class CaptureWriteError(RuntimeError):
    """The store refused a write this delivery was making, so nothing from it is on the record.

    Version and grant used to be two commits, and a locked grant write left the revised document retrievable
    under the *previous* grant: reproduced before this repair (``_scratch/n01_f1_reproduce.py``) with v2 served
    for ``assistant_context`` after the caller had narrowed the grant to ``search``, with no attempt row and
    nothing on the record saying who exposed it. One transaction is the fix, so a failed delivery keeps only
    its retained bytes on disk — which the library already treats as harmless — and the same delivery can be
    captured again without colliding with a half-written predecessor.
    """


@dataclass(frozen=True)
class CaptureResult:
    attempt: FetchAttempt
    outcome: AttemptOutcome
    observation: C.SourceObservation | None = None
    version: library.LibraryVersion | None = None
    grant_note: str | None = None
    grant_declined: bool = False
    resolved_from_record: bool = False
    # Where ``version`` came from on a resolved retry: the attempt row naming it (ATTEMPT_ROW), no version ever
    # being recorded for that key (NOT_REGISTERED), a row written before the attempt carried one
    # (NO_VERSION_NAMED), or a row naming one the store no longer holds (VERSION_ROW_MISSING). Empty otherwise.
    version_evidence: str = ""
    # The sentence saying why an otherwise promotable delivery registered nothing because the record could not
    # place it after the version it would revise. ``None`` when the delivery was registered or refused for
    # another reason.
    order_refused: str | None = None

    @property
    def valid_content(self) -> bool:
        """Did the route itself deliver usable content? A manual file answers no, and that is the point."""
        return self.outcome.is_content

    @property
    def evidence_held(self) -> bool:
        """Do we hold promotable material from this attempt, whatever brought it?"""
        return self.observation is not None


def record_attempt(store: Store, attempt: FetchAttempt) -> bool:
    """Append one attempt row. Idempotent: an identical retry changes nothing, a different one is a new row.

    ``capture`` is the entry point a delivery should use, and this is the row writer underneath it. The
    distinction matters for one field. No parameter of ``capture``, ``intake_file`` or ``intake_dir`` can carry a
    persistence instant — each reads ``records.write_clock()`` itself — so a caller that comes past them with a
    hand-built row is not adjusting a delivery, it is *being* the writer, and the clock is its to read. That is
    why a row arriving with no instant is stamped here rather than written unbounded: an omission should not turn
    into a row no cutoff can bound. A row that does carry one is written as it came, because the store keeps both
    this payload and its own envelope (``db/store.py``), so a claimed write time stays checkable — and refutable —
    against the envelope instead of being silently repaired on the way in.
    """
    if attempt.persisted_at is None:
        attempt = attempt.model_copy(update={"persisted_at": records.write_clock()})
    return store.put(attempt, id_field="attempt_id", as_of=attempt.requested_at.date())


# The fields that describe *the delivery*. Anything outside this set is bookkeeping about the call rather than
# a claim about the bytes: ``attempt_id`` is the delivery's name, ``run_id`` names whoever carried it, and
# ``notes`` is a reading of the record the delivery left behind — which a restart re-reads, not re-states.
_VOLATILE_FIELDS = frozenset({"attempt_id", "run_id", "notes"})


def _signature(fields: dict) -> dict:
    return {k: v for k, v in fields.items() if k not in _VOLATILE_FIELDS}


def _resolved(store: Store, fields: dict, obs: C.SourceObservation | None) -> FetchAttempt | None:
    """The attempt row this exact delivery already wrote, if the record holds one.

    Read *before* anything is mutated. A retry of the v2 delivery used to arrive after a v3 had been taken,
    re-register the v2 bytes as a fourth version — the document moving backwards on an old clock — and only
    then collide with its own attempt row. Resolving first means the library does not move and the retry is
    reported as what that delivery did.

    A row with this id that says anything else about the delivery, or whose observation payload differs from the
    one being written now, is not a retry: it is two claims about one moment, and it raises rather than being
    quietly merged or silently forgiven.
    """
    recorded = store.get(FetchAttempt, fields["attempt_id"])
    if recorded is None:
        return None
    intended = _signature(fields)
    dump = recorded.model_dump()
    held = {k: dump.get(k) for k in intended}
    if intended != held:
        diff = ", ".join(sorted(f"{k} ({held[k]!r} on the record, {intended[k]!r} now)"
                                for k in intended if held.get(k) != intended[k]))
        raise IdempotencyConflict(
            f"attempt {fields['attempt_id']} is already on the record and says something else about this delivery: "
            f"{diff}. Nothing was written — a repeat that disagrees is not a retry, and merging the two would "
            f"rewrite one of them")
    if recorded.observation_id is not None:
        stored = store.get_observation(recorded.observation_id)
        if stored is None or stored.model_dump(mode="json") != (obs.model_dump(mode="json") if obs else None):
            raise IdempotencyConflict(
                f"attempt {fields['attempt_id']} is already on the record and cites an observation that differs "
                f"from the one this call builds. Nothing was written — two deliveries share one id only when they "
                f"are the same delivery, so name the drop zone with `discriminator`")
    return recorded


def capture(store: Store, settings: Settings, *, source_id: str, url: str, body: bytes,
            requested_at: datetime, run_id: str, granted_by: str, origin: C.Origin | None = None,
            status: int | None = None, responded_at: datetime | None = None, elapsed_s: float | None = None,
            headers: dict[str, str] | None = None, final_url: str | None = None, doc_key: str | None = None,
            error: str | None = None, notes: str | None = None, published_at: datetime | None = None,
            empty_test: Callable[[bytes, dict[str, str]], bool] | None = None, retain_bytes: bool = True,
            retention_basis: str = "unspecified", revision_reason: str | None = None,
            source_identity: str | None = None, promote_uses: tuple[str, ...] | None = None,
            sensitivity: str | None = None,
            declared_outcome: AttemptOutcome | None = None, discriminator: str = "",
            expected_predecessor: str | None = None) -> CaptureResult:
    """Store one attempt with its bytes, then promote it only if it is real content.

    ``doc_key`` is what makes a repeat observation a *new version* rather than an overwrite: the same
    key with different bytes becomes v2, and a later revert back to the v1 bytes becomes v3.

    The version's clocks come from the attempt, never from the page: ``published_at`` is deliberately
    not passed to the library (the library would derive ``available_at`` from it), because a
    source-stated publication time is a claim until a certified source establishes it. Record that
    claim with ``parse_publication_claim``; the document stays available from the moment we held it.

    ``declared_outcome`` exists for manual intake and accepts only ``MANUAL_INTAKE``: it lets a caller
    say how the bytes reached us without pretending a fetch happened, and the challenge and emptiness
    tests still get the last word. ``discriminator`` joins the observation id, so two drop zones that
    hold the same bytes at the same clock reading stay two observations rather than colliding.

    ``granted_by`` has no default. A fetch path that answers nobody's grant question would otherwise
    write an owner into the library's permission row, and an invented owner is the one label a later
    reader cannot tell apart from a real decision.

    ``promote_uses`` and ``sensitivity`` say what a *restatement* was delivered under. Unstated, they carry
    the grant and the mark already on the record forward: a weekly re-fetch that defaulted to
    ``("search", "normal")`` used to narrow a standing two-use grant and clear a restricted mark by saying
    nothing. Stated, they can tighten but never widen — see :func:`_decide_grant` for the owner rules, and
    :func:`_apply_grant` for what reaches the attempt row. A version, its grant, its observation and its
    attempt row are written in one transaction, so a delivery either appears whole or not at all.

    The write clock is taken here, not passed in: ``records.write_clock()`` is read when the row lands, so no
    caller can declare that it recorded an old delivery earlier than it did. The delivery's own clocks
    (``requested_at`` / ``responded_at``) still say when the source answer arrived, and a retry of an old
    delivery legitimately carries an old one; the library rows are written at the later of the two, so a
    document this system only recorded on Thursday is not visible in a view of Tuesday.

    ``expected_predecessor`` is how a caller that has read the chain says which library version this delivery
    revises, and for a document the record already holds it is the only ordering signal this module accepts: a
    claim naming the current head registers, any other claim — or no claim — retains the bytes and the
    observation, writes the attempt row, states the conflict on the record and registers no version (see
    :func:`_order_blocker`). The clock the delivery declares is not that signal. It can still refuse a delivery,
    because a delivery that says it answered before the head was written has told us something worth honouring;
    it can never authorise moving the document backwards, because the delivery writes it.

    A delivery whose attempt row is already on the record resolves to that row and changes nothing: no second
    version, no restated grant, no reopened access (see :func:`_resolved`), and the version it made is read
    back from that row rather than guessed from the delivery's clock. A row with the same id that says something
    different is refused outright.
    """
    # Provenance comes from the home unless the caller names a fixture/manual origin deliberately, so an
    # attempt row and the library version it may create can never disagree about what kind of material this is.
    origin = origin or (C.Origin.DEMO if settings.mode == "demo" else C.Origin.REAL)
    stated_mark = _normalise_mark(sensitivity)
    hdrs = dict(headers or {})
    if declared_outcome is not None:
        if declared_outcome is not AttemptOutcome.MANUAL_INTAKE:
            raise ValueError("only MANUAL_INTAKE may be declared: every other outcome is decided by what the bytes contain")
        if status is not None:
            raise ValueError("a manually supplied file has no HTTP status; recording one would claim a request we did not make")
        outcome, vendor = classify_declared(body, hdrs, empty_test=empty_test)
    else:
        outcome, vendor = classify(status, body, hdrs, empty_test=empty_test)
        if outcome is AttemptOutcome.TRANSPORT_ERROR and error:
            outcome = _ERROR_OUTCOMES.get(error.split(":", 1)[0].strip().lower(), outcome)
    sha: str | None = None
    relpath: str | None = None
    path = None
    if retain_bytes and body:
        sha, path = library.keep_bytes(settings, body, extension=extension_for(hdrs, url))
        relpath = path.relative_to(settings.home).as_posix()
    fields = dict(
        attempt_id=FetchAttempt.make_id(source_id=source_id, url=url, requested_at=requested_at, content_sha=sha,
                                        expected_predecessor=expected_predecessor),
        run_id=run_id, source_id=source_id, origin=origin, url=url, final_url=final_url,
        requested_at=requested_at, responded_at=responded_at, elapsed_s=elapsed_s, http_status=status,
        outcome=outcome, content_sha=sha, raw_relpath=relpath, bytes=len(body) if body else 0, headers=hdrs,
        challenge_marker=vendor, error=error, notes=notes, expected_predecessor=expected_predecessor)

    if not outcome.is_promotable:
        try:
            recorded = _resolved(store, fields, None)
            if recorded is not None:
                return CaptureResult(attempt=recorded, outcome=recorded.outcome, resolved_from_record=True)
            attempt = FetchAttempt(**fields, persisted_at=records.write_clock())
            record_attempt(store, attempt)
        except sqlite3.Error as err:
            raise CaptureWriteError(f"the store refused this delivery's attempt row, so nothing from it is on the "
                                    f"record ({type(err).__name__}: {err}); the retained bytes stay on disk and the "
                                    f"same delivery can be captured again") from err
        return CaptureResult(attempt=attempt, outcome=outcome)

    if doc_key is not None and promote_uses is not None:
        bad = [u for u in promote_uses if u not in library.USES]
        if bad:
            # The library filters unknown uses away, so a typo here would arrive as a withdrawal rather than
            # an error: refusing the call is the only reading that keeps the grant on the record intact.
            raise ValueError(f"unknown use(s) {', '.join(bad)}: capture will not narrow a document's access "
                             f"to the library's list on the strength of a value that is not on it")
    obs = make_observation(body, kind="intake" if outcome is AttemptOutcome.MANUAL_INTAKE else "fetch",
                           origin=origin, source_id=source_id,
                           source_identity=source_identity or final_url or url, fetched_at=responded_at or requested_at,
                           parser_version=PARSER_VERSION, published_at=published_at, source_url=final_url or url,
                           retention_basis=retention_basis, evidence_span=None, discriminator=discriminator)
    fields["observation_id"] = obs.observation_id
    recorded = _resolved(store, fields, obs)
    if recorded is not None:
        version, evidence = _recorded_version(store, recorded)
        return CaptureResult(attempt=recorded, outcome=recorded.outcome,
                             observation=store.get_observation(recorded.observation_id) if recorded.observation_id
                             else None,
                             version=version, version_evidence=evidence, resolved_from_record=True,
                             # A refusal is not a completed delivery: the sentence the record carries is the answer
                             # this call has to give, or the retry reads its own history as silence.
                             order_refused=recorded.order_refused)
    # The write clock is read once, here, and it is not the caller's to state: the attempt row and every library
    # row this delivery makes carry the same instant, and a delivery may declare when the source answered but not
    # when this system recorded it. Retrieval reads the governed library rows as they stand now, so this is where
    # the write clock binds — a newsdoc row can carry both clocks and be filtered at read time, a library row
    # cannot, so its two clocks are set to the later of the delivery's instant and this one.
    persisted = records.write_clock()
    written_at = usable_from(responded_at or requested_at, persisted)
    version = None
    blocked: str | None = None
    grant_note: str | None = None
    grant_declined = False
    stale: str | None = None
    promotable = doc_key is not None and path is not None and path.suffix.lower() in library.TYPES
    try:
        with store.tx():
            store.put_observation(obs)
            if promotable:
                stale = _order_blocker(store, doc_key=doc_key, delivered_at=responded_at or requested_at,
                                       expected_predecessor=expected_predecessor, arriving_sha=sha)
            if promotable and stale is not None:
                # The bytes and the observation are kept, the attempt row is written, and the document does not
                # move: an ordering this system cannot establish is a thing to review, not a thing to overwrite.
                # The row names the document it refused, so a reader asking what happened to this key sees the
                # refusal rather than a gap where the delivery was.
                fields["doc_key"] = doc_key
                fields["notes"] = "; ".join(x for x in (notes, stale) if x)
            elif promotable:
                decision = _decide_grant(store, doc_key=doc_key, granted_by=granted_by,
                                         retention_basis=retention_basis, promote_uses=promote_uses,
                                         sensitivity=stated_mark)
                if decision["disjoint"]:
                    # Nothing this delivery may register: the version would arrive readable for a use no owner
                    # ever joined to these bytes, and registering it under an empty grant would be a withdrawal
                    # this caller has no standing to write. The bytes and the observation stay; the document moves
                    # nowhere, and the attempt row says whose uses shared nothing with whose grant.
                    grant_note, grant_declined = _declined_grant(store, doc_key=doc_key, decision=decision)
                    fields["notes"] = "; ".join(x for x in (notes, grant_note) if x)
                else:
                    try:
                        res = library.add_document(store, settings, path, doc_key=doc_key,
                                                   source=source_identity or final_url or url, granted_by=granted_by,
                                                   basis=decision["basis"], source_url=final_url or url,
                                                   uses=list(decision["uses"]), sensitivity=decision["sensitivity"],
                                                   reason=revision_reason, now=written_at)
                        version = res.version
                        fields["doc_key"] = doc_key
                        # Durable evidence of what this delivery produced: the retry of a delivery that took its
                        # time answers with the version it made, not with whatever the document had reached.
                        fields["version_id"] = version.version_id
                    except library.LibraryError as err:
                        # The bytes and the observation are already held; the document simply is not registered.
                        # Dropping the attempt here would be the silent loss this module exists to prevent.
                        blocked = f"{type(err).__name__}: {err}"
                    if version is not None:
                        grant_note, grant_declined = _apply_grant(store, doc_key=doc_key, decision=decision,
                                                                  created=res.created, now=written_at)
                        fields["notes"] = "; ".join(x for x in (fields["notes"], grant_note) if x)
            elif doc_key is not None:
                # A body we cannot register (json, xml) still keeps its bytes and its observation; the attempt
                # row records that fact instead of silently dropping it.
                blocked = "no retained bytes" if path is None else "extension is not a library document type"
            if doc_key is not None and version is None and not grant_declined and stale is None:
                fields["notes"] = "; ".join(x for x in (notes, f"bytes and observation retained, not promoted "
                                                              f"to a library version ({blocked})") if x)
            attempt = FetchAttempt(**fields, persisted_at=persisted, order_refused=stale)
            record_attempt(store, attempt)
    except sqlite3.Error as err:
        raise CaptureWriteError(f"the store refused this delivery's write, so nothing from it was committed "
                                f"({type(err).__name__}: {err}); the retained bytes stay on disk and the same "
                                f"delivery can be captured again") from err
    return CaptureResult(attempt=attempt, outcome=outcome, observation=obs, version=version,
                         grant_note=grant_note, grant_declined=grant_declined, order_refused=stale)


def _recorded_version(store: Store, recorded: FetchAttempt) -> tuple[library.LibraryVersion | None, str]:
    """The version a completed delivery made, read off its own attempt row.

    The delivery's clock cannot answer this. A delayed delivery's version is *recorded* at the write instant,
    which is later than the instant printed on the delivery, so versions filtered by that instant return whatever
    else the document had reached — often the very version this delivery superseded. The attempt row names the
    version it produced, so the answer comes from the record instead of from a guess.

    Returns ``(version, evidence)`` with one of five answers, each a different thing the record can say.
    ``ATTEMPT_ROW`` — the row names the version this delivery made. ``NO_VERSION_NAMED`` — the row cites this
    document but predates the binding between a delivery and what it produced, so nothing is invented for it.
    ``VERSION_ROW_MISSING`` — the row names a version id and that version is not in the store. ``ORDER_REFUSED``
    — the delivery was promotable for a library document and the record set no version because the order could
    not be established; the refusal sentence itself rides on the row, so a retry reports it rather than going
    quiet. ``NOT_REGISTERED`` — the row names no version and no ordering refusal, so this delivery produced no
    library document: it carried no document key, or its bytes could never be one — the attempt's own ``notes``
    say which.
    """
    if recorded.order_refused:
        return None, "ORDER_REFUSED"
    if recorded.version_id is None:
        return (None, "NO_VERSION_NAMED") if recorded.doc_key else (None, "NOT_REGISTERED")
    version = store.get(library.LibraryVersion, recorded.version_id)
    if version is None:
        # The version row and the attempt row are written in one transaction, so this can only mean a store that
        # was edited behind our back. Saying so beats answering with a version found by the clock.
        return None, "VERSION_ROW_MISSING"
    return version, "ATTEMPT_ROW"


def _order_blocker(store: Store, *, doc_key: str, delivered_at: datetime | None, expected_predecessor: str | None,
                   arriving_sha: str | None) -> str | None:
    """Why this delivery may not restate the document, or ``None`` when the record says it may.

    One ordering fact is trustworthy and one is not, and the repair of G2-1 is this module acting on that
    difference instead of hedging it. The untrustworthy one is the instant the delivery declares:
    ``responded_at`` is not in ``attempt_id``, nothing checks it against a request this system made, and a caller
    who wants an old page adopted can write any value it likes. Used as a *refusal* that clock is harmless — it
    can only ever make the record stricter, which is why a late arrival has always been retained rather than
    registered. Used as an *authorisation* it is the whole gate: whoever re-offers superseded bytes decides
    whether the document moves backwards. So no clock a delivery declares can authorise a revision.

    The trustworthy one is the chain. ``expected_predecessor`` is a compare-and-swap against the record's own
    head, in the same shape ``Store.put`` already uses for a row: the caller says which version it read and is
    revising, and the record checks that claim against what it holds. A claim that matches the head registers;
    a claim that names some other version is refused, because that chain is not the chain this system holds;
    and a delivery that names nothing is refused whatever its clock says, with its bytes and observation kept for
    review and the head's version id written into the refusal so the caller can read the chain and re-offer.

    That is the honest limit, stated rather than papered over: this system cannot tell a genuine late arrival of
    old bytes from a replay, because both are the same bytes with a claim attached. What it refuses is to
    *invent* the order. A document moving back to earlier text is then always a move somebody named — the
    deliberate revert of v1 bytes onto a v2 document is the same operation and passes for the same reason.

    A date printed on the page is still not an ordering fact either: ``published_at`` stays a source claim,
    exactly as it does everywhere else in this module, because a page that says March does not prove anyone
    received it in March.

    One case needs no claim at all: bytes that *are* the head. A weekly re-fetch of a page nobody restated
    moves nothing backwards — the library records it as a replay of the version already there — so refusing it
    would punish the ordinary delivery to guard against the dishonest one, and the guard would buy nothing.
    """
    newest = library.versions(store, doc_key)
    newest = newest[-1] if newest else None
    if newest is None:
        return None                       # nothing on the record to be behind
    if arriving_sha is not None and newest.original_sha256 == arriving_sha:
        return None                       # the head itself: a replay, and nothing moves backwards
    head = f"version {newest.version} of {doc_key!r} ({newest.version_id!r}, written {newest.recorded_at.isoformat()})"
    if expected_predecessor is not None:
        if expected_predecessor == newest.version_id:
            return None
        return (f"this delivery names {expected_predecessor!r} as the version it revises, but the newest version of "
                f"{doc_key!r} on the record is {head}, so the chain it expects is not the chain this system holds "
                "and nothing was registered")
    detail = ""
    if delivered_at is not None:
        detail = (f"It answered at {delivered_at.isoformat()}, before that version was written; a clock this system "
                  "did not observe can neither place this delivery after the head nor be held against it. "
                  if newest.recorded_at > delivered_at else
                  f"It answered at {delivered_at.isoformat()}, later than that version was written, and a declared "
                  "instant that looks later proves nothing: the same bytes can be re-offered with any clock. ")
    return (f"this delivery names no predecessor, so nothing on the record places it after {head}. A revision that "
            "cannot say which version it revises would move the document on the strength of a clock the delivery "
            f"declares, and this module does not accept that. {detail}The bytes and the observation are retained "
            f"for review, and no version was registered. To register it, re-offer the delivery with "
            f"expected_predecessor={newest.version_id!r}.")


def _decide_grant(store: Store, *, doc_key: str, granted_by: str, retention_basis: str,
                  promote_uses: tuple[str, ...] | None, sensitivity: str | None) -> dict:
    """What this delivery may record as the document's grant, after the owner's standing rules are applied.

    ``library.add_document`` writes a permission only while a document has none (library.py:529), while
    retrieval takes its uses from the *newest* row (library.py:586) and its mark from the newest version
    (library.py:579). So the grant a restatement is delivered under has to be recorded, and three rules
    decide how far it reaches — each of them the owner's answer, not this module's preference:

    * **no widening**: a routine capture or restatement cannot add a use the record does not already allow;
    * **no lifting**: a row that grants no use at all is an owner withdrawal and stays in force until the
      owner appends a grant that does;
    * **no resetting**: a mark on the record (``restricted``, ``holdout``) is inherited by the next version,
      because a re-capture that says nothing about sensitivity would otherwise reopen the document.

    An unstated answer is read as "the same as the row on the record", which is what stops a weekly
    re-fetch from narrowing a standing grant by silence.

    A fourth rule follows from the first two and is the one a restatement used to slip past: when the uses this
    delivery is offered for and the grant on the record share *nothing*, there is no grant to record. The version
    used to be created anyway under an empty list, which the library then reads as a withdrawal — so the new
    revision came back for the use its own delivery never named. ``disjoint`` says that happened, and capture
    registers nothing. The exception is a document already marked with no uses at all: that row is the owner's
    withdrawal, and a restatement may not answer it (see :func:`_apply_grant`).
    """
    hist = library.permissions(store, doc_key)
    gov = hist[-1] if hist else None
    versions = library.versions(store, doc_key)
    mark_on_record = versions[-1].sensitivity if versions else "normal"
    stated_uses = list(promote_uses) if promote_uses is not None else (list(gov.uses) if gov else ["search"])
    uses = [u for u in library.USES if u in stated_uses]
    basis = retention_basis.strip()[:_GRANT_BASIS_MAX]
    if gov is not None and retention_basis.strip() == "unspecified":
        basis = gov.basis           # capture's default is not an answer, and must not replace one
    mark = mark_on_record
    tightened = sensitivity if (sensitivity in _MARKS and _MARKS.index(sensitivity)
                                >= _MARKS.index(mark_on_record)) else None
    if tightened:
        mark = sensitivity
    loosened = sensitivity if (sensitivity in _MARKS and _MARKS.index(sensitivity)
                               < _MARKS.index(mark_on_record)) else None
    allowed = [u for u in uses if gov is None or u in gov.uses]
    return dict(uses=allowed, basis=basis, granted_by=granted_by.strip()[:_GRANT_BY_MAX], sensitivity=mark,
                widened=[u for u in uses if gov is not None and u not in gov.uses],
                # An owner withdrawal (gov.uses empty) is answered only by the owner, so a delivery against it is
                # not "disjoint" — it is the withdrawal arm of _apply_grant. A stated list that shares nothing
                # with a live grant, including the empty list, authorises no revision.
                disjoint=bool(gov is not None and gov.uses and not allowed),
                loosened=loosened, gov=gov, stated_uses=uses)


def _state_note(store: Store, doc_key: str) -> str:
    """What governs this document now, read from the record rather than asserted by the delivery.

    Stated as a reading, not an act, so an identical retry — after a restart, or after a write that rolled back —
    reproduces the same bytes in the attempt row instead of raising ``IdempotencyConflict`` forever.
    """
    perms = library.permissions(store, doc_key)
    versions = library.versions(store, doc_key)
    last = perms[-1]
    return (f"governing grant: permission seq {last.seq} by {last.granted_by!r} for {list(last.uses)} "
            f"(basis {last.basis!r}); newest version marked {versions[-1].sensitivity!r}")


def _declined_grant(store: Store, *, doc_key: str, decision: dict) -> tuple[str, bool]:
    """The note for a delivery whose stated uses and the standing grant share nothing: nothing was registered.

    The version is not written, because a version arriving under an empty grant reads back through the library as
    a withdrawal this caller has no standing to make — and a version written under the *old* grant would be
    readable for a use this delivery never asked for and no owner ever joined to these bytes. The bytes and the
    observation stay on the record; the document does not move.
    """
    gov = decision["gov"]
    stated = ", ".join(decision["stated_uses"]) if decision["stated_uses"] else "none stated"
    clause = (f"the uses this delivery is offered for ({stated}) and the grant on the record "
              f"({', '.join(gov.uses)}) share nothing, so no revision was registered")
    return f"{_state_note(store, doc_key)} — {clause}", True


def _apply_grant(store: Store, *, doc_key: str, decision: dict, created: bool,
                 now: datetime | None) -> tuple[str, bool]:
    """Write what the decision allows, then say what now governs retrieval for this document.

    Returns ``(note, declined)``. The comparison is against what the library actually stored (it truncates
    ``granted_by`` to 120 characters and ``basis`` to 300), so a long name matches its own row and adds no
    duplicate.
    """
    gov = decision["gov"]
    clauses: list[str] = []
    differs = (decision["uses"] != list(gov.uses) or decision["granted_by"] != gov.granted_by
               or decision["basis"] != gov.basis) if gov is not None else False
    if gov is not None:
        if not gov.uses:
            clauses.append(f"seq {gov.seq} by {gov.granted_by!r} grants no use at all: an owner withdrawal stays "
                           "in force until the owner lifts it, so this delivery records no grant")
        elif decision["widened"]:
            clauses.append(f"the stated uses {decision['widened']} are not in the grant on the record; retrieval "
                           "was not widened and nothing was recorded")
        elif differs and created:
            library.set_permission(store, doc_key, uses=list(decision["uses"]),
                                   granted_by=decision["granted_by"], basis=decision["basis"], now=now)
        elif differs:
            clauses.append(f"this delivery stated {decision['granted_by']!r} for {decision['uses']} but made no "
                           "version, so its grant was not recorded")
    if decision["loosened"]:
        clauses.append(f"stated sensitivity {decision['loosened']!r} is looser than the mark already on this "
                       f"document ({decision['sensitivity']!r}); it was not reset")
    state = _state_note(store, doc_key)
    return ((state + " — " + "; ".join(clauses)) if clauses else state), bool(clauses)


def parse_publication_claim(store: Store, *, source_id: str, raw_value: str, observed_at: datetime,
                            origin: C.Origin = C.Origin.REAL, assume_tz: ZoneInfo | None = CAIRO,
                            evidence_span: str | None = None) -> PublicationClaim:
    """Record a source-stated publication time without pretending we verified its clock.

    A naive stamp is kept as a *claim*: it is parsed against ``assume_tz`` when one is given, the
    ambiguity is written down, and ``timezone_basis`` says how much we actually know. Date-only stamps
    become the end of that day, the same conservative convention as ``extract.common.end_of_day_cairo``.
    """
    text = (raw_value or "").strip()
    parsed: datetime | None = None
    basis = "UNPARSEABLE"
    ambiguity: str | None = None
    if text and re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):   # a bare date carries no time of day
        try:
            parsed, basis = end_of_day_cairo(date.fromisoformat(text)), "NAIVE_ASSERTED"
            ambiguity = "date only; the time of publication is not stated by the source"
        except ValueError:
            ambiguity = f"impossible date in {text!r}"
    elif text:
        iso = text.replace("Z", "+00:00") if text.endswith("Z") else text
        try:
            dt = datetime.fromisoformat(iso)
            if dt.tzinfo is not None:
                parsed, basis = dt, ("EXPLICIT_Z" if text.endswith("Z") else "EXPLICIT_OFFSET")
            else:
                if assume_tz is not None:
                    parsed = dt.replace(tzinfo=assume_tz)
                basis = "NAIVE_ASSERTED" if assume_tz is not None else "NAIVE_UNKNOWN"
                ambiguity = (f"no offset in the source field; parsed as {assume_tz} and kept as a claim, "
                             "not as a verified publication instant" if parsed else "no offset and no assumed zone supplied")
        except ValueError:
            m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text)
            m2 = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
            d: date | None = None
            if m2:
                try:
                    d = date(int(m2.group(1)), int(m2.group(2)), int(m2.group(3)))
                except ValueError:
                    parsed, basis, ambiguity = None, "UNPARSEABLE", f"impossible date in {text!r}"
            elif m:
                a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if a > 12:                                   # dd/mm/yyyy (Egyptian convention)
                    try:
                        d = date(y, b, a)
                    except ValueError:
                        parsed, basis, ambiguity = None, "UNPARSEABLE", f"impossible date in {text!r}"
                else:                                        # ambiguous day/month order
                    parsed, basis, ambiguity = None, "UNPARSEABLE", f"day/month order unclear in {text!r}"
            if d is not None and basis != "UNPARSEABLE":
                parsed, basis = end_of_day_cairo(d), "NAIVE_ASSERTED"
                ambiguity = "date only; the time of publication is not stated by the source"
    if parsed is not None and parsed > observed_at:
        hours = (parsed - observed_at).total_seconds() / 3600
        ambiguity = ((ambiguity + "; ") if ambiguity else "") + f"the claimed time is {hours:.1f}h after we observed it"
    claim = PublicationClaim(claim_id=PublicationClaim.make_id(source_id=source_id, raw_value=text, observed_at=observed_at),
                             source_id=source_id, origin=origin, observed_at=observed_at, raw_value=text,
                             parsed_at=parsed, timezone_basis=basis, ambiguity=ambiguity, evidence_span=evidence_span)
    store.put(claim, id_field="claim_id", as_of=observed_at.date())
    return claim
