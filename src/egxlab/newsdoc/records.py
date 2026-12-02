"""Records for the news and document evidence boundary.

Everything here is append-only and idempotent through ``Store.put``: a repeated observation is a new
row, never an edit of an old one. ``docs/WORKER_RULES.md`` rule 2 gives two *declared* clocks, publication
and availability, and publication time stays a *source claim* until a certified source establishes it. A third
clock is not declared at all: ``persisted_at`` is the instant this system wrote the row, read from
:func:`write_clock` inside the writer, and it is what bounds a point-in-time view against evidence the view
could not have held.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Literal, TypeVar

from pydantic import field_validator

from egxlab import contracts as C
from egxlab.contracts import Record, content_hash
from egxlab.db.store import Store

_R = TypeVar("_R", bound=Record)


def _aware(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is None:
        raise ValueError("datetimes must be timezone-aware")
    return v


def usable_from(declared: datetime | None, persisted_at: datetime | None) -> datetime | None:
    """The later of the instant a row declares and the instant this system actually wrote it.

    ``available_at`` and ``recorded_at`` are clocks the *caller* states: they come from the delivery, the
    extraction run or the review, and a late retry legitimately carries an old one. ``persisted_at`` is the
    trusted write instant, and a caller cannot state it — :func:`write_clock` reads it when the row lands. A
    view at an earlier instant is bounded by the later of the two, because a row this system had not yet
    written is not evidence it held — the same conclusion ``library.eligible`` reaches for a historical scope
    (``library.py:575``).

    Rows written before the write clock existed carry ``None`` and keep the declared clock alone. Among the four
    row types that carry the field — attempt, candidate, review and tag — that is the only way a row can be
    unbounded, and ``newsdoc.export.persistence`` counts them rather than assuming the guarantee for them.

    The field is not on every row this package writes, and saying otherwise would be the overclaim this module
    exists to avoid. ``PublicationClaim`` (a date a source states) and ``SourceHealth`` (a judgement about a
    window) have no write-clock column, and no library record has one; ``newsdoc.capture`` sets those rows'
    ``recorded_at`` from this same clock, but a filing made outside capture declares its own instant, so
    ``persistence`` counts them as ``declared_only`` rather than folding them into the bounded promise.

    Every writer of a row that does carry the field stamps it itself (:func:`write_clock`, taken inside the write
    path), so no caller states it. ``Store.put`` stamps its own envelope column (``docs.recorded_at``) from the
    same clock,
    so a reviewer can compare the payload's ``persisted_at`` with the envelope and see a lie. Making the
    envelope the source of truth for reads would be a change to governed ``db/store.py``, not to this module.
    """
    if declared is None or (persisted_at is not None and persisted_at > declared):
        return persisted_at
    return declared


def write_clock() -> datetime:
    """The instant this system is writing, read when the row lands.

    This is the only place a newsdoc writer gets a persistence timestamp, and it is the same clock
    ``Store.put`` stamps its envelope with (``egxlab.contracts.utcnow``). No writer takes it from a caller: a
    delivery may declare when the source answered, but the moment we recorded it is not a thing the delivery
    can know. Tests pin or advance this function instead of declaring the instant row by row.
    """
    return C.utcnow()


def put_clocked(store: Store, rec: _R, *, id_field: str, as_of: Any = None) -> _R:
    """Append a writer-stamped row, resolving a same-content retry against the row already on the record.

    ``persisted_at`` is a fact about this system, not about the evidence: re-running an extraction over the
    same page gives the same claim at a later instant, and the later instant is not a different claim. Letting
    ``Store.put`` see that difference would raise ``IdempotencyConflict`` on a retry whose only change is the
    clock — the failure the reviewer named. The row this system wrote *first* is the one kept, because that is
    the instant from which the evidence has genuinely been on the record, and a view before the retry needs
    that answer rather than the new one.

    Anything else that differs — the value, the label, the anchor, the decision — is a second claim about one
    id and is not forgiven: it goes to ``Store.put``, which raises with the record's own wording.
    """
    payload = rec.model_dump(mode="json")
    before = store.get(type(rec), payload[id_field])
    if before is not None:
        held = before.model_dump(mode="json")
        if _substance(payload) == _substance(held):
            return before
    store.put(rec, id_field=id_field, as_of=as_of)
    return rec


def _substance(payload: dict) -> dict:
    return {k: v for k, v in payload.items() if k != "persisted_at"}


class AttemptOutcome(str, Enum):
    """What a fetch attempt actually produced. Only ``CONTENT`` may be promoted to evidence."""

    CONTENT = "CONTENT"                       # 2xx, non-empty, not a challenge or empty template
    EMPTY_TEMPLATE = "EMPTY_TEMPLATE"         # 2xx but a placeholder / zero-item shell
    CHALLENGE = "CHALLENGE"                   # WAF, bot or JS challenge page
    REDIRECT = "REDIRECT"                     # terminal redirect / not followed
    THROTTLED = "THROTTLED"                   # 429 or Retry-After
    TIMEOUT = "TIMEOUT"
    TRANSPORT_ERROR = "TRANSPORT_ERROR"       # TLS reset, DNS, connection refused
    HTTP_ERROR = "HTTP_ERROR"                 # other 4xx/5xx
    ROBOTS_DISALLOWED = "ROBOTS_DISALLOWED"   # refused before the request was made
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"     # source budget or cooldown stopped it
    ERROR = "ERROR"                           # anything else we had to record rather than swallow
    MANUAL_INTAKE = "MANUAL_INTAKE"           # a human handed us the file; it says nothing about any route

    @property
    def is_content(self) -> bool:
        """Usable material that arrived *from the route*. This is the only outcome that claims the route works."""
        return self is AttemptOutcome.CONTENT

    @property
    def is_promotable(self) -> bool:
        """May become an observation and, with a document key, a library version.

        ``MANUAL_INTAKE`` qualifies as material while staying out of ``is_content``, so a file a human
        supplied can be used as evidence without ever being read as a working feed.
        """
        return self in (AttemptOutcome.CONTENT, AttemptOutcome.MANUAL_INTAKE)


class SourceState(str, Enum):
    """Per-source operational health. ``UNKNOWN`` is a real state, never reported as healthy."""

    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    BLOCKED = "BLOCKED"
    STALE = "STALE"
    UNKNOWN = "UNKNOWN"


class LinkStatus(str, Enum):
    MATCHED = "MATCHED"
    AMBIGUOUS = "AMBIGUOUS"
    UNMATCHED = "UNMATCHED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class EventType(str, Enum):
    DIVIDEND = "DIVIDEND"
    RESULTS = "RESULTS"
    CAPITAL_ACTION = "CAPITAL_ACTION"
    TRADING_STATUS = "TRADING_STATUS"
    GOVERNANCE = "GOVERNANCE"
    OTHER = "OTHER"


class EventStatus(str, Enum):
    ANNOUNCED = "ANNOUNCED"
    APPROVED = "APPROVED"
    EFFECTIVE = "EFFECTIVE"
    WITHDRAWN = "WITHDRAWN"
    UNKNOWN = "UNKNOWN"


class FactStatus(str, Enum):
    CANDIDATE = "CANDIDATE"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    QUARANTINED = "QUARANTINED"


class ReportScope(str, Enum):
    """Reporting scope of a stated figure. A wrong scope can pass every arithmetic check, so it is stored."""

    CONSOLIDATED = "CONSOLIDATED"
    STANDALONE = "STANDALONE"
    UNKNOWN = "UNKNOWN"


class DigitScript(str, Enum):
    WESTERN = "WESTERN"
    ARABIC_INDIC = "ARABIC_INDIC"
    MIXED = "MIXED"
    UNKNOWN = "UNKNOWN"


class FetchAttempt(Record):
    """One append-only record per fetch attempt, including failures and repeat observations."""

    attempt_id: str
    run_id: str
    source_id: str
    origin: C.Origin
    url: str
    final_url: str | None = None
    requested_at: datetime
    responded_at: datetime | None = None
    elapsed_s: float | None = None
    http_status: int | None = None
    outcome: AttemptOutcome
    content_sha: str | None = None
    raw_relpath: str | None = None        # content-addressed original, relative to the home; None when not retained
    bytes: int | None = None
    headers: dict[str, str] = {}
    challenge_marker: str | None = None
    error: str | None = None
    observation_id: str | None = None
    doc_key: str | None = None
    version_id: str | None = None         # the library version this delivery made, when it made one
    expected_predecessor: str | None = None   # the version this delivery claimed to revise, as its caller named it
    order_refused: str | None = None      # the sentence saying why a promotable delivery registered no version
    notes: str | None = None
    persisted_at: datetime | None = None    # stamped by the writer from records.write_clock(), never declared

    _v = field_validator("requested_at", "responded_at", "persisted_at")(_aware)

    @property
    def usable_at(self) -> datetime:
        """The earliest instant a point-in-time view may place this delivery at."""
        return usable_from(self.requested_at, self.persisted_at)

    @staticmethod
    def make_id(*, source_id: str, url: str, requested_at: datetime, content_sha: str | None,
                expected_predecessor: str | None = None) -> str:
        """The identity of one delivery claim.

        ``expected_predecessor`` belongs here because which head a delivery answers is part of what it asserts,
        not bookkeeping about the call: the same bytes at the same instant, offered against two different states
        of the chain, are two claims — and the second is how a delivery the record refused gets registered once
        someone has actually read the chain. Leaving it out would resolve that re-offer against the refusal row
        and make a refusal permanent, which is a different thing from refusing to guess.
        """
        claim = {"s": source_id, "u": url, "at": requested_at.isoformat(), "h": content_sha}
        if expected_predecessor:
            claim["p"] = expected_predecessor
        return "fa_" + content_hash(claim)[:24]


class PublicationClaim(Record):
    """A source-stated publication time, kept separate from any clock this system can vouch for."""

    claim_id: str
    source_id: str
    origin: C.Origin
    observed_at: datetime                 # when this system read the claim
    raw_value: str                        # exactly as printed/emitted, unnormalised
    parsed_at: datetime | None = None     # our best parse, None when it cannot be parsed
    timezone_basis: Literal["EXPLICIT_OFFSET", "EXPLICIT_Z", "NAIVE_ASSERTED", "NAIVE_UNKNOWN", "UNPARSEABLE"] = "NAIVE_UNKNOWN"
    ambiguity: str | None = None          # e.g. "no offset in the field; EGX beta server assumed Africa/Cairo"
    evidence_span: str | None = None

    _v = field_validator("observed_at", "parsed_at")(_aware)

    @staticmethod
    def make_id(*, source_id: str, raw_value: str, observed_at: datetime) -> str:
        return "pc_" + content_hash({"s": source_id, "r": raw_value, "at": observed_at.isoformat()})[:24]


class SourceHealth(Record):
    """Per-source health derived from attempt evidence only, with the window it covers."""

    health_id: str
    source_id: str
    origin: C.Origin
    as_of: datetime
    window_from: datetime | None = None
    state: SourceState
    attempts: int = 0
    by_outcome: dict[str, int] = {}
    last_content_at: datetime | None = None
    last_error: str | None = None
    coverage_note: str | None = None      # what this source does NOT cover, stated plainly
    basis_attempts: tuple[str, ...] = ()  # attempt ids the judgement rests on
    reason: str = ""

    _v = field_validator("as_of", "window_from", "last_content_at")(_aware)

    @staticmethod
    def make_id(*, source_id: str, as_of: datetime, state: SourceState, attempts: int) -> str:
        return "sh_" + content_hash({"s": source_id, "at": as_of.isoformat(), "st": state.value, "n": attempts})[:24]


class DocumentEvent(Record):
    """A rule-tagged event on a captured document. Attribution (``link_status``) and event status stay separate."""

    event_id: str
    origin: C.Origin
    doc_key: str | None = None
    observation_id: str
    event_type: EventType
    event_key: str                        # dedupe key built only from what was known at tag time
    link_status: LinkStatus = LinkStatus.NOT_APPLICABLE
    security_id: str | None = None
    issuer_id: str | None = None
    event_status: EventStatus = EventStatus.UNKNOWN
    period: str | None = None
    effective_at: datetime | None = None
    available_at: datetime
    recorded_at: datetime
    rule_id: str
    rule_version: str
    excerpt: str | None = None
    supersedes: str | None = None
    notes: str | None = None
    persisted_at: datetime | None = None     # this system's own write clock, not the tag's declared one

    _v = field_validator("effective_at", "available_at", "recorded_at", "persisted_at")(_aware)

    @property
    def usable_at(self) -> datetime:
        """The earliest instant a point-in-time view may place this tag at."""
        return usable_from(self.recorded_at, self.persisted_at)


class FactCandidate(Record):
    """An extracted number with its anchor. Immutable: a review decision is a separate appended record."""

    fact_id: str
    origin: C.Origin
    observation_id: str
    doc_key: str | None = None
    page: int | None = None
    anchor: str | None = None             # "char:1234-1290", "bbox:312,188,540,204" or "cell:row=..|col=.."
    row_label: str | None = None
    column_label: str | None = None
    security_id: str | None = None
    metric: str
    value: Decimal
    unit: str | None = None               # "EGP", "EGP thousands", "shares", "%"
    currency: str | None = None
    period: str | None = None
    scope: ReportScope = ReportScope.UNKNOWN
    sign: Literal["POSITIVE", "NEGATIVE", "UNKNOWN"] = "UNKNOWN"
    digit_script: DigitScript = DigitScript.UNKNOWN
    raw_text: str                         # exactly as extracted, before normalisation
    extraction_method: str
    method_detail: str | None = None      # engine, version, language, settings when OCR was used
    available_at: datetime
    recorded_at: datetime
    persisted_at: datetime | None = None     # this system's own write clock, not the run's declared one

    _v = field_validator("available_at", "recorded_at", "persisted_at")(_aware)

    @property
    def usable_at(self) -> datetime:
        """The earliest instant a point-in-time view may place this reading at."""
        return usable_from(self.recorded_at, self.persisted_at)

    @staticmethod
    def make_id(*, observation_id: str, metric: str, period: str | None, scope: ReportScope, page: int | None,
                anchor: str | None, value: Decimal) -> str:
        return "fc_" + content_hash({"o": observation_id, "m": metric, "p": period, "sc": scope.value,
                                     "pg": page, "a": anchor, "v": str(value)})[:24]


class FactReview(Record):
    """An append-only review decision about a candidate. Never mutates the candidate row."""

    review_id: str
    fact_id: str
    decision: FactStatus                  # CONFIRMED / REJECTED / QUARANTINED
    method: Literal["OWNER_TYPED", "HUMAN_REVIEW", "AUTO_RULE", "SECOND_ENGINE_AGREEMENT", "ARITHMETIC_IDENTITY"]
    by: str
    at: datetime
    corrected_value: Decimal | None = None
    note: str | None = None
    persisted_at: datetime | None = None     # this system's own write clock, not the decision's declared instant

    _v = field_validator("at", "persisted_at")(_aware)

    @property
    def usable_at(self) -> datetime:
        """The earliest instant a point-in-time view may place this decision at."""
        return usable_from(self.at, self.persisted_at)

    @staticmethod
    def make_id(*, fact_id: str, at: datetime, decision: FactStatus, by: str) -> str:
        return "fr_" + content_hash({"f": fact_id, "at": at.isoformat(), "d": decision.value, "b": by})[:24]
