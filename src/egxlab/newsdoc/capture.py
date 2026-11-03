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
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable
from zoneinfo import ZoneInfo

from egxlab import contracts as C
from egxlab import library
from egxlab.config import Settings
from egxlab.db.store import Store
from egxlab.extract.common import end_of_day_cairo, make_observation
from egxlab.newsdoc.records import AttemptOutcome, FetchAttempt, PublicationClaim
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


@dataclass(frozen=True)
class CaptureResult:
    attempt: FetchAttempt
    outcome: AttemptOutcome
    observation: C.SourceObservation | None = None
    version: library.LibraryVersion | None = None

    @property
    def valid_content(self) -> bool:
        """Did the route itself deliver usable content? A manual file answers no, and that is the point."""
        return self.outcome.is_content

    @property
    def evidence_held(self) -> bool:
        """Do we hold promotable material from this attempt, whatever brought it?"""
        return self.observation is not None


def record_attempt(store: Store, attempt: FetchAttempt) -> bool:
    """Append one attempt row. Idempotent: an identical retry changes nothing, a different one is a new row."""
    return store.put(attempt, id_field="attempt_id", as_of=attempt.requested_at.date())


def capture(store: Store, settings: Settings, *, source_id: str, url: str, body: bytes,
            requested_at: datetime, run_id: str, granted_by: str, origin: C.Origin | None = None,
            status: int | None = None, responded_at: datetime | None = None, elapsed_s: float | None = None,
            headers: dict[str, str] | None = None, final_url: str | None = None, doc_key: str | None = None,
            error: str | None = None, notes: str | None = None, published_at: datetime | None = None,
            empty_test: Callable[[bytes, dict[str, str]], bool] | None = None, retain_bytes: bool = True,
            retention_basis: str = "unspecified", revision_reason: str | None = None,
            source_identity: str | None = None, promote_uses: tuple[str, ...] = ("search",),
            declared_outcome: AttemptOutcome | None = None, discriminator: str = "") -> CaptureResult:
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
    """
    # Provenance comes from the home unless the caller names a fixture/manual origin deliberately, so an
    # attempt row and the library version it may create can never disagree about what kind of material this is.
    origin = origin or (C.Origin.DEMO if settings.mode == "demo" else C.Origin.REAL)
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
        attempt_id=FetchAttempt.make_id(source_id=source_id, url=url, requested_at=requested_at, content_sha=sha),
        run_id=run_id, source_id=source_id, origin=origin, url=url, final_url=final_url,
        requested_at=requested_at, responded_at=responded_at, elapsed_s=elapsed_s, http_status=status,
        outcome=outcome, content_sha=sha, raw_relpath=relpath, bytes=len(body) if body else 0, headers=hdrs,
        challenge_marker=vendor, error=error, notes=notes)

    if not outcome.is_promotable:
        attempt = FetchAttempt(**fields)
        record_attempt(store, attempt)
        return CaptureResult(attempt=attempt, outcome=outcome)

    obs = make_observation(body, kind="intake" if outcome is AttemptOutcome.MANUAL_INTAKE else "fetch",
                           origin=origin, source_id=source_id,
                           source_identity=source_identity or final_url or url, fetched_at=responded_at or requested_at,
                           parser_version=PARSER_VERSION, published_at=published_at, source_url=final_url or url,
                           retention_basis=retention_basis, evidence_span=None, discriminator=discriminator)
    store.put_observation(obs)
    fields["observation_id"] = obs.observation_id

    version = None
    blocked: str | None = None
    if doc_key is not None and path is not None and path.suffix.lower() in library.TYPES:
        try:
            res = library.add_document(store, settings, path, doc_key=doc_key,
                                       source=source_identity or final_url or url, granted_by=granted_by,
                                       basis=retention_basis, source_url=final_url or url,
                                       uses=list(promote_uses), reason=revision_reason, now=responded_at)
            version = res.version
            fields["doc_key"] = doc_key
            if version is not None and version.version > 1:
                gnote = record_revision_grant(store, doc_key=doc_key, granted_by=granted_by,
                                              retention_basis=retention_basis, promote_uses=promote_uses,
                                              now=responded_at)
                if gnote:
                    fields["notes"] = "; ".join(x for x in (fields["notes"], gnote) if x)
        except library.LibraryError as err:
            # The bytes and the observation are already held; the document simply is not registered.
            # Dropping the attempt here would be the silent loss this module exists to prevent.
            blocked = f"{type(err).__name__}: {err}"
    # A body we cannot register as a library document (json, xml, pdf-with-no-promotion) still keeps its
    # bytes and its observation; the attempt row records that fact instead of silently dropping it.
    if doc_key is not None and version is None:
        why = blocked or ("no retained bytes" if path is None else "extension is not a library document type")
        fields["notes"] = "; ".join(x for x in (notes, f"bytes and observation retained, not promoted to a library version ({why})") if x)
    attempt = FetchAttempt(**fields)
    record_attempt(store, attempt)
    return CaptureResult(attempt=attempt, outcome=outcome, observation=obs, version=version)


def record_revision_grant(store: Store, *, doc_key: str, granted_by: str, retention_basis: str,
                          promote_uses: tuple[str, ...], now: datetime | None) -> str | None:
    """Record the grant a *revision* was delivered under, and return what the attempt row should say.

    ``library.add_document`` writes a permission only while a document has none (library.py:529), so the
    name a v2 restatement is granted under is otherwise dropped without a trace. That is not cosmetic:
    retrieval takes the uses from the *newest* permission row (library.py:586), so an unrecorded v2 grant
    leaves the v1 holder governing every later use of the revised document. ``library.py`` is governed code
    this task may not change, so the correction happens on this side of the call.

    Returns ``None`` when the stated grant already matches the newest row, so a document restated several
    times under one grant accumulates no duplicate rows.
    """
    hist = library.permissions(store, doc_key)
    last = hist[-1] if hist else None
    wanted = sorted(u for u in promote_uses if u in library.USES)
    if last is not None and (last.granted_by, last.basis, sorted(last.uses)) == (
            granted_by.strip(), retention_basis.strip(), wanted):
        return None
    try:
        perm = library.set_permission(store, doc_key, uses=list(promote_uses), granted_by=granted_by,
                                      basis=retention_basis, now=now)
    except library.LibraryError as err:
        # The version is already stored; saying so on the attempt beats losing the attempt to the raise.
        return (f"revision grant NOT recorded ({type(err).__name__}: {err}); "
                f"the grant on row seq {last.seq if last else '-'} still governs retrieval")
    return (f"revision grant recorded (permission seq {perm.seq}); it now governs retrieval uses, "
            f"replacing {last.granted_by!r}" if last is not None
            else f"revision grant recorded (permission seq {perm.seq})")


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
