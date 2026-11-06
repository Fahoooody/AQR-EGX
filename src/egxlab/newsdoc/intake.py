"""Manual and watched intake: the route for a source we cannot reach.

A blocked source stays a recorded gap, and a gap needs a permitted alternative rather than a workaround:
a person who is allowed to hold the file puts it in a folder and this module takes it from there. What
intake deliberately does *not* do is borrow the authority of a fetch. The instant the file reached us is
the only clock that becomes ``available_at``; a date printed on the page or typed by the owner is
recorded as a ``PublicationClaim`` and stays a claim, because we did not see the publication happen.

Every file that is looked at gets exactly one row: held, replayed, retained-but-not-registered, partial, or
refused with its reason. The one exception is a delivery the store itself refused, which rolls back whole
and writes nothing so that re-running it can succeed; the scan reports it as a refusal naming the file. A
follow-up write outside that transaction — the ``PublicationClaim`` for a date the page prints — can fail on
its own while the delivery stands, which is reported as ``PARTIAL`` rather than as a whole intake. A scan
therefore reports counts and never an unqualified "all complete", and the folder is walked once per
call — no watcher, no schedule, nothing recurring installed here.

The promotion rule is inherited, not reimplemented: intake calls ``capture.capture`` with a declared
``MANUAL_INTAKE`` outcome, so the byte store, the observation, the governed library and the attempt log
stay the single set of stores they already are. The access rules come with it: a hand-in can narrow a
grant and tighten a mark, cannot widen either, and cannot lift a withdrawal the owner wrote — so a folder
re-drop of a corrected file carries the standing grant forward instead of quietly defaulting it away.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
from pathlib import Path
import sqlite3
from typing import Callable

from egxlab import contracts as C
from egxlab import library
from egxlab.config import Settings
from egxlab.db.store import IdempotencyConflict, Store
from egxlab.newsdoc import capture
from egxlab.newsdoc.records import AttemptOutcome, FetchAttempt, PublicationClaim

INTAKE_VERSION = "newsdoc.intake/1"
_SCHEME = "manual"


class IntakeStatus(str, Enum):
    """What became of one file. ``REFUSED`` is always paired with a reason that says what to change."""

    HELD = "HELD"                                   # an observation, and a new library version
    REPLAYED = "REPLAYED"                           # already held at this key; the repeat is an attempt row only
    RETAINED_NOT_REGISTERED = "RETAINED_NOT_REGISTERED"  # bytes and observation kept, the library refused the document
    PARTIAL = "PARTIAL"                             # part of the delivery is on the record and part is not
    REFUSED = "REFUSED"                             # nothing was written


@dataclass(frozen=True)
class IntakeResult:
    path: str
    source_id: str
    intake_at: datetime
    status: IntakeStatus
    reason: str
    doc_key: str | None = None
    attempt: FetchAttempt | None = None
    version: library.LibraryVersion | None = None
    claim: PublicationClaim | None = None


@dataclass(frozen=True)
class IntakeScan:
    """One walk of one drop folder. The results are in file-name order, so two scans of one folder agree."""

    source_id: str
    intake_at: datetime
    results: tuple[IntakeResult, ...]
    # Document keys named in ``expected_predecessors`` that no file in this folder resolved to. A claim nobody
    # carried is a claim somebody believes they made, so it is reported rather than quietly dropped.
    unused_predecessors: tuple[str, ...] = ()

    @property
    def counts(self) -> dict[str, int]:
        out = {"seen": len(self.results)}
        for r in self.results:
            out[r.status.value] = out.get(r.status.value, 0) + 1
        return out

    @property
    def refusals(self) -> tuple[IntakeResult, ...]:
        return tuple(r for r in self.results if r.status is IntakeStatus.REFUSED)

    @property
    def partials(self) -> tuple[IntakeResult, ...]:
        """Files whose delivery is only partly on the record — the half that is missing says what to re-run."""
        return tuple(r for r in self.results if r.status is IntakeStatus.PARTIAL)

    def summary(self) -> str:
        """Counts first, then every refusal and every partial with its reason. Nothing is left out of the sentence."""
        if not self.results:
            return ("the drop folder held nothing: 0 file(s) seen, nothing held, nothing refused"
                    + (f"; the ordering claims named for {', '.join(self.unused_predecessors)} were carried by no "
                       "file in it" if self.unused_predecessors else ""))
        by = sorted((k, v) for k, v in self.counts.items() if k != "seen")
        text = ", ".join(f"{v} {k.lower()}" for k, v in by)
        tail = ""
        refused = self.refusals
        if refused:
            tail += "; refused — " + " | ".join(f"`{r.path}` {r.reason}" for r in refused)
        if self.partials:
            tail += "; partial — " + " | ".join(f"`{r.path}` {r.reason}" for r in self.partials)
        if self.unused_predecessors:
            tail += ("; named as a predecessor by no file — "
                     + ", ".join(f"`{k}`" for k in self.unused_predecessors))
        return f"{len(self.results)} file(s) seen in one scan: {text}{tail}"


def _refusal(path: str, source_id: str, intake_at: datetime, reason: str, *, doc_key: str | None = None,
             attempt: FetchAttempt | None = None) -> IntakeResult:
    return IntakeResult(path=path, source_id=source_id, intake_at=intake_at, status=IntakeStatus.REFUSED,
                        reason=reason, doc_key=doc_key, attempt=attempt)


def _finished(res: IntakeResult, claim_gap: str | None) -> IntakeResult:
    """Say so when only part of a delivery is on the record.

    ``HELD`` would be a lie over a missing claim and ``REFUSED`` would deny a document that is genuinely held, so
    the state names both halves and the reason says which one a re-run completes.
    """
    if claim_gap is None:
        return res
    return replace(res, status=IntakeStatus.PARTIAL, reason=f"{res.reason} Partial: {claim_gap}")


def _url_for(source_id: str, name: str, zone: str) -> str:
    """Where the bytes came from, in a scheme that cannot be mistaken for a request we made.

    The file name is kept because it is what the person who dropped it saw. The drop zone is part of the
    string when one is named: two zones that receive the same file at the same reading of the clock are
    two deliveries, and a provenance that left the zone out would give them one id and one row.
    """
    return f"{_SCHEME}://{source_id}/{zone}/{name}" if zone else f"{_SCHEME}://{source_id}/{name}"


def _provenance_gap(*, granted_by: str | None, retention_basis: str | None, source_identity: str | None,
                   run_id: str | None) -> str | None:
    """Intake has no defaults for the three answers that make a file usable, so name the missing one."""
    for name, value in (("granted_by", granted_by), ("retention_basis", retention_basis),
                        ("source_identity", source_identity), ("run_id", run_id)):
        if not (value or "").strip():
            return (f"{name} is blank: intake writes nothing on trust — say who allows the use, on what basis, "
                    "where the file came from and under which run")
    return None


def _read(path: Path) -> tuple[bytes | None, str | None]:
    if not path.exists():
        return None, f"no such file at {path}"
    if not path.is_file():
        return None, f"{path} is not a regular file; intake does not walk into it"
    ext = path.suffix.lower()
    if ext not in library.TYPES:
        return None, (f"unsupported type '{ext or '(none)'}': intake would hold bytes that can never become a library "
                      f"document (accepted: {', '.join(sorted(library.TYPES))})")
    try:
        raw = path.read_bytes()
    except OSError as err:
        return None, f"unreadable: {type(err).__name__}: {err}"
    if not raw.strip():
        return None, "the file has no bytes"
    if len(raw) > library.MAX_BYTES:
        return None, f"the file is larger than {library.MAX_BYTES // 1_000_000} MB"
    return raw, None


def intake_file(store: Store, settings: Settings, *, path: str | Path, source_id: str, run_id: str,
                intake_at: datetime, granted_by: str, retention_basis: str, source_identity: str,
                doc_key: str | None = None, published_claim: str | None = None, revision_reason: str | None = None,
                promote_uses: tuple[str, ...] | None = None, sensitivity: str | None = None,
                discriminator: str = "", expected_predecessor: str | None = None,
                empty_test: Callable[[bytes, dict[str, str]], bool] | None = None) -> IntakeResult:
    """Take one file a person supplied, through the same capture path a fetch uses.

    ``intake_at`` is when *we* got it. It is the only clock that can make the document available; a date
    the page prints or the owner types goes to ``published_claim`` and becomes a ``PublicationClaim``,
    never ``available_at``. ``discriminator`` separates two drop zones that hold the same bytes at the
    same instant: the observation id does not carry a path, so without it the two would collide.

    ``expected_predecessor`` is the library version this hand-in revises, for a document the record already
    holds. It is inherited by capture, where it is the only ordering signal a revision is accepted on: intake
    is precisely the route by which old material arrives late — a folder of 2024 filings dropped in 2026 — so
    a hand-in that says nothing about the chain is retained and reported rather than written into it. Whoever
    dropped the file can answer the question, and the refusal states the version id that answers it, so the
    same delivery re-dropped with that id registers; the refusal row stays on the record either way.

    ``promote_uses`` and ``sensitivity`` are the grant this hand-in is delivered under, and they are the
    caller's answer rather than intake's: left unset they carry whatever the document already has, which is
    what makes a corrected re-drop safe. Setting them can only tighten (see ``newsdoc.capture``), and a
    statement the record does not allow is reported on the result instead of being applied.
    """
    p = Path(path)
    shown = p.as_posix()
    gap = _provenance_gap(granted_by=granted_by, retention_basis=retention_basis,
                          source_identity=source_identity, run_id=run_id)
    if gap:
        return _refusal(shown, source_id, intake_at, gap)
    if intake_at.tzinfo is None or intake_at.tzinfo.utcoffset(intake_at) is None:
        return _refusal(shown, source_id, intake_at,
                        "the intake instant must be timezone-aware; a naive clock reading cannot become anyone's "
                        "available_at")
    raw, why = _read(p)
    if raw is None:
        return _refusal(shown, source_id, intake_at, why)
    key = (doc_key or p.stem).strip()
    if not library.KEY.match(key):
        return _refusal(shown, source_id, intake_at,
                        f"'{key}' is not a document key: 2-80 characters of lowercase letters, digits, dots, dashes "
                        "or underscores, starting with a letter or digit")

    # A repeat of bytes the library already holds at this key is reported as a replay rather than as new
    # evidence. The check only reads the catalogue: capture and add_document still decide what is written.
    prior = library.versions(store, key)
    sha = C.content_hash(raw)
    replayed = bool(prior) and prior[-1].original_sha256 == sha

    try:
        res = capture.capture(store, settings, source_id=source_id, url=_url_for(source_id, p.name, discriminator),
                              body=raw, requested_at=intake_at, run_id=run_id, responded_at=intake_at,
                              origin=C.Origin.MANUAL, status=None,
                              headers={"content-type": library.TYPES[p.suffix.lower()]}, doc_key=key,
                              granted_by=granted_by, retention_basis=retention_basis, revision_reason=revision_reason,
                              source_identity=source_identity, promote_uses=promote_uses,
                              sensitivity=sensitivity,
                              notes=f"intake {INTAKE_VERSION}: handed to us by a person; no request was made to any source",
                              declared_outcome=AttemptOutcome.MANUAL_INTAKE, discriminator=discriminator,
                              expected_predecessor=expected_predecessor,
                              retain_bytes=True, empty_test=empty_test)
    except capture.CaptureWriteError as err:
        return _refusal(shown, source_id, intake_at,
                        f"the store refused this delivery, so nothing from it is on the record: {err}. Re-run "
                        "the same intake once the store is writable — a rolled-back delivery leaves nothing for a "
                        "retry to collide with",
                        doc_key=key)
    except IdempotencyConflict as err:
        return _refusal(shown, source_id, intake_at,
                        f"{err} — a row with this id already exists and says something else, so intake refuses rather "
                        "than merging two deliveries into one id; name the drop zone with `discriminator`",
                        doc_key=key)
    except library.LibraryError as err:
        return _refusal(shown, source_id, intake_at, f"the byte store refused: {err}", doc_key=key)
    except OSError as err:
        return _refusal(shown, source_id, intake_at, f"the byte store is unwritable: {type(err).__name__}: {err}",
                        doc_key=key)

    claim: PublicationClaim | None = None
    claim_gap: str | None = None
    if (published_claim or "").strip():
        # A deliberately separate follow-up write: a date the page prints is a claim about the source, not part of
        # the delivery, so capture does not carry it in its transaction. That also means it can fail on its own,
        # and a half-recorded delivery reported as whole is the silent loss this module exists to prevent.
        try:
            claim = capture.parse_publication_claim(store, source_id=source_id, raw_value=published_claim,
                                                    observed_at=intake_at, origin=C.Origin.MANUAL)
        except sqlite3.Error as err:
            claim_gap = (f"the publication claim {published_claim!r} is not recorded — the store refused that "
                         f"follow-up write ({type(err).__name__}: {err}) while the delivery itself stands on the "
                         f"record; re-run the same intake to complete it")

    attempt = res.attempt
    if not res.evidence_held:
        marker = f" (vendor marker {attempt.challenge_marker})" if attempt.challenge_marker else ""
        return _refusal(shown, source_id, intake_at,
                        f"the file is not usable material: {attempt.outcome.value}{marker}. The attempt row is on "
                        "record, so the refusal is evidence rather than a gap in it"
                        + (f"; {claim_gap}" if claim_gap else ""),
                        doc_key=key, attempt=attempt)

    if res.order_refused is not None:
        # The bytes and the observation are held and the attempt row says what happened; the document is left
        # where the record put it. A delivery whose order cannot be established is retained for review, not
        # written into the chain on a guess — and the refusal names the version id that answers the question, so
        # the same file re-dropped with `expected_predecessor` registers and this row stays on the record.
        return _finished(IntakeResult(path=shown, source_id=source_id, intake_at=intake_at,
                                      status=IntakeStatus.RETAINED_NOT_REGISTERED,
                                      reason=f"held for review, not registered: {res.order_refused}",
                                      doc_key=key, attempt=attempt, claim=claim), claim_gap)
    if res.version is None and res.version_evidence in ("NO_VERSION_NAMED", "VERSION_ROW_MISSING"):
        # The delivery is on the record and cites this key, but the record names no version for it: the row was
        # written before capture bound a delivery to what it produced, or the version row it points at is gone.
        # The document may well be registered — what is missing is any evidence of what *this* delivery made, and
        # picking a version by its clock would invent an answer the record does not hold.
        missing = ("the attempt row names no version (it predates the binding between a delivery and what it made)"
                   if res.version_evidence == "NO_VERSION_NAMED" else
                   f"the version row it names ({attempt.version_id!r}) is not in the store")
        return _finished(IntakeResult(path=shown, source_id=source_id, intake_at=intake_at,
                                      status=IntakeStatus.PARTIAL,
                                      reason=(f"already on the record as attempt {attempt.attempt_id} for {key}, but "
                                              f"{missing}, so this call cannot say which version the delivery "
                                              "produced: nothing new was written and no version was inferred from a "
                                              "clock. Re-drop the file as a revision if a new version is intended."),
                                      doc_key=key, attempt=attempt, claim=claim), claim_gap)
    if res.version is None:
        return _finished(IntakeResult(path=shown, source_id=source_id, intake_at=intake_at,
                                      status=IntakeStatus.RETAINED_NOT_REGISTERED,
                                      reason=attempt.notes or "bytes and observation retained; the library "
                                             "registered nothing",
                                      doc_key=key, attempt=attempt, claim=claim), claim_gap)
    access = f" Access: {res.grant_note}." if res.grant_declined and res.grant_note else ""
    base = (f"registered as {key} version {res.version.version}"
            f"{' (a revision; the earlier version is still held)' if res.version.version > 1 else ''}")
    if replayed:
        said = (f" The delivery was offered as a revision ({revision_reason.strip()!r}), but identical bytes make "
                "no version, so that reason is stated here and nowhere in the library."
                if (revision_reason or "").strip() else "")
        where = (f"this exact delivery is already on the record as attempt {attempt.attempt_id}, so the retry added "
                 f"no attempt row, no version and no permission row" if res.resolved_from_record else
                 f"this delivery is its own attempt row at {attempt.requested_at.isoformat()}")
        return _finished(IntakeResult(path=shown, source_id=source_id, intake_at=intake_at,
                                      status=IntakeStatus.REPLAYED,
                                      reason=(f"already in the library as {key} version {res.version.version}; "
                                              f"nothing was overwritten and no new version was made, but {where}."
                                              f"{said}{access}"),
                                      doc_key=key, attempt=attempt, version=res.version, claim=claim), claim_gap)
    return _finished(IntakeResult(path=shown, source_id=source_id, intake_at=intake_at, status=IntakeStatus.HELD,
                                  reason=(f"available_at is the intake instant {attempt.requested_at.isoformat()}; "
                                          f"{base}; the attempt and the observation say MANUAL, and the library "
                                          f"version is filed under the home's own origin "
                                          f"({res.version.origin.value}).{access}"),
                                  doc_key=key, attempt=attempt, version=res.version, claim=claim), claim_gap)


def intake_dir(store: Store, settings: Settings, *, drop_dir: str | Path, source_id: str, run_id: str,
               intake_at: datetime, granted_by: str, retention_basis: str, source_identity: str,
               key_from: Callable[[Path], str] | None = None, discriminator: str | None = None,
               revision_reason: str | None = None,
               expected_predecessors: dict[str, str] | None = None) -> IntakeScan:
    """Walk one folder once and take every file in it, reporting each outcome.

    This is the whole of the "watched folder" story under this assignment: the caller decides when to
    look, and nothing here registers a timer, a service or a schedule. ``key_from`` defaults to the file
    name without its extension, which is the library's own key rule and so adds no identifier scheme.
    The default ``discriminator`` is the folder's name, which is what separates two zones that receive
    the same bytes at the same reading of the clock.

    ``revision_reason`` is forwarded to every file in the folder, which is honest only when the whole
    drop is one restatement (an issuer re-issuing a corrected set). A folder mixing revisions with first
    deliveries needs :func:`intake_file` per file, because a reason belonging to one document must not be
    recorded against another.

    ``expected_predecessors`` carries :func:`intake_file`'s ordering claim per document key — the chain read
    in advance, keyed by the same key ``key_from`` produces. A file whose key is not in it is delivered with
    no claim: for a document the record already holds that is a retention plus a refusal naming the version
    id to answer with, never a silent move of the document backwards. A map keyed by a document the folder
    does not hold is reported as such rather than dropped, because a claim nobody used is a claim somebody
    believes they made.
    """
    root = Path(drop_dir)
    zone = discriminator if discriminator is not None else root.name
    build = _provenance_gap(granted_by=granted_by, retention_basis=retention_basis,
                            source_identity=source_identity, run_id=run_id)
    if build:
        return IntakeScan(source_id=source_id, intake_at=intake_at,
                          results=(_refusal(root.as_posix(), source_id, intake_at, build),))
    if not root.exists():
        return IntakeScan(source_id=source_id, intake_at=intake_at,
                          results=(_refusal(root.as_posix(), source_id, intake_at, f"no drop folder at {root}"),))
    if not root.is_dir():
        return IntakeScan(source_id=source_id, intake_at=intake_at,
                          results=(_refusal(root.as_posix(), source_id, intake_at, f"{root} is not a folder"),))

    entries = sorted((p for p in root.iterdir()), key=lambda p: p.name)
    claims = dict(expected_predecessors or {})
    results: list[IntakeResult] = []
    for p in entries:
        key = None if key_from is None else (key_from(p) or "")
        resolved = (key or p.stem).strip()          # the same key rule intake_file applies to this file
        results.append(intake_file(store, settings, path=p, source_id=source_id, run_id=run_id,
                                   intake_at=intake_at, granted_by=granted_by, retention_basis=retention_basis,
                                   source_identity=source_identity, doc_key=key or None, discriminator=zone,
                                   revision_reason=revision_reason, expected_predecessor=claims.get(resolved)))
        claims.pop(resolved, None)
    return IntakeScan(source_id=source_id, intake_at=intake_at, results=tuple(results),
                      unused_predecessors=tuple(sorted(claims)))
