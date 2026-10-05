"""Discovery data model: in-memory Lead/FetchResult and the append-only queue records."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator

from egxlab import contracts as C
from egxlab.contracts import Record, content_hash

LeadKind = Literal["paper", "repo", "news", "disclosure", "book", "event", "dataset"]
EVIDENCE_KINDS = ("news", "disclosure")      # only these may reach issuer linking / EvidenceClaims


class DiscoveryError(Exception):
    """Base class of discovery failures."""


class FetchError(DiscoveryError):
    def __init__(self, url: str, reason: str, *, retriable: bool = False, status: int | None = None):
        super().__init__(f"{reason} [{url}]")
        self.url, self.reason, self.retriable, self.status = url, reason, retriable, status


class RobotsDisallowed(FetchError):
    def __init__(self, url: str, reason: str = "robots_disallowed"):
        super().__init__(url, reason, retriable=False)


class BodyTooLarge(FetchError):
    def __init__(self, url: str, limit: int):
        super().__init__(url, f"body_too_large (> {limit} bytes)", retriable=False)


class FixtureMissing(FetchError, KeyError):
    def __init__(self, url: str):
        super().__init__(url, "no recorded fixture for this URL", retriable=False)

    def __str__(self) -> str:        # KeyError would repr() the message
        return Exception.__str__(self)


class ParseError(DiscoveryError):
    """The response did not have the documented format (e.g. GDELT returns plain text on a bad query)."""


@dataclass(frozen=True)
class FetchResult:
    requested_url: str
    final_url: str
    status: int
    headers: dict[str, str]
    body: bytes
    fetched_at: datetime
    elapsed: float                    # seconds, including retries and waits
    attempts: int = 1

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()


class Lead(BaseModel):
    """A candidate source found by an adapter. Text fields are untrusted data."""
    model_config = ConfigDict(frozen=True, extra="forbid")
    url: str
    canonical_url: str
    title: str
    kind: LeadKind
    source_id: str
    query: str
    discovered_at: datetime
    published_at: datetime | None = None          # only if the source states it
    external_ids: dict[str, str] = {}             # doi / arxiv / github / openalex / s2 ...
    summary: str | None = None                    # headline-level text only (<= 600 chars)
    inline: bool = False                          # True: the discovery response IS the evidence, no follow-up fetch
    meta: dict[str, str] = {}
    via: str = ""                                 # URL of the discovery response that carried this lead

    @field_validator("discovered_at", "published_at")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("datetimes must be timezone-aware")
        return v


class LeadStatus(str, Enum):
    NEW = "NEW"
    FETCHED = "FETCHED"
    EXTRACTED = "EXTRACTED"
    ADMITTED = "ADMITTED"
    REJECTED = "REJECTED"
    DUPLICATE = "DUPLICATE"
    FAILED = "FAILED"


TERMINAL = {LeadStatus.ADMITTED, LeadStatus.REJECTED, LeadStatus.DUPLICATE}


class DiscoveryLead(Record):
    """Immutable identity of a queued lead. State lives in LeadStatusEvent records."""
    lead_id: str
    origin: C.Origin                  # FIXTURE leads never mix with REAL ones (separate id space)
    keys: list[str]                   # dedupe keys (external ids + canonical url)
    url: str
    canonical_url: str
    title: str
    title_norm: str
    kind: str
    source_id: str
    query: str
    discovered_at: datetime
    published_at: datetime | None = None
    external_ids: dict[str, str] = {}
    summary: str | None = None
    inline: bool = False
    meta: dict[str, str] = {}
    discovery_observation_id: str | None = None     # observation of the response that found it
    run_id: str
    entry_hash: str                                  # hash of the lead's own fields (inline content hash)


class LeadStatusEvent(Record):
    """Append-only transition. ``event_id = <lead_id>:<seq>`` so a resumed run can never fork history."""
    event_id: str
    lead_id: str
    seq: int
    status: LeadStatus
    at: datetime
    run_id: str
    attempts: int = 0
    next_attempt_at: datetime | None = None
    last_error: str | None = None
    observation_id: str | None = None
    content_hash: str | None = None
    duplicate_of: str | None = None
    lane: str | None = None                          # "evidence" | "research_lead" on ADMITTED
    note: str | None = None
    add_keys: list[str] = []                         # extra dedupe keys learned from a re-discovery


@dataclass
class LeadState:
    lead_id: str
    status: LeadStatus
    seq: int
    attempts: int = 0
    next_attempt_at: datetime | None = None
    last_error: str | None = None
    observation_id: str | None = None
    content_hash: str | None = None
    duplicate_of: str | None = None
    lane: str | None = None

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL or (self.status == LeadStatus.FAILED and self.next_attempt_at is None)


def entry_dict(title: str, canonical_url: str, published_at: datetime | None, summary: str | None, external_ids: dict[str, str]) -> dict[str, Any]:
    return {"t": title, "u": canonical_url, "p": published_at, "s": summary, "i": external_ids}


def entry_hash(lead: Lead) -> str:
    """Content hash of an inline lead's own fields (== sha256 of ``canonical_json(entry_dict(...))``)."""
    return content_hash(entry_dict(lead.title, lead.canonical_url, lead.published_at, lead.summary, lead.external_ids))


@dataclass
class Limits:
    max_leads: int = 50              # new leads created per run
    max_fetches: int = 25            # HTTP requests per run (discovery + follow-up)
    max_bytes: int = 20_000_000      # total response bytes per run
    max_body_bytes: int = 2_000_000  # per response (transport enforces)
    max_attempts: int = 5            # per lead before FAILED becomes terminal
    backoff_base_s: int = 900        # queue-level retry: base * 2**(attempts-1), capped
    backoff_cap_s: int = 86_400


@dataclass
class DiscoveryReport:
    run_id: str
    requests: int = 0
    bytes: int = 0
    leads_created: int = 0
    leads_known: int = 0
    leads_deferred: int = 0           # found but over max_leads; rediscovered next run
    skipped_complete: bool = False
    budget_exhausted: bool = False
    by_adapter: dict[str, dict[str, int]] = field(default_factory=dict)
    states: dict[str, int] = field(default_factory=dict)       # transitions made in this run, by resulting state
    queue_states: dict[str, int] = field(default_factory=dict)  # queue-wide state counts for the run's adapters
    errors: list[dict[str, Any]] = field(default_factory=list)

    def bump(self, source_id: str, key: str, n: int = 1) -> None:
        d = self.by_adapter.setdefault(source_id, {})
        d[key] = d.get(key, 0) + n

    def to_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}
