"""Typed integration contracts for EGX Quant Lab.

Every module exchanges these records. Two time axes are kept apart throughout:

* ``available_at`` - when the information was (or is claimed to have been) public.
  Retrospective research may use it only when the source certifies it.
* ``recorded_at`` - when *this system* first held the information. Decisions the
  system actually issued (daily reports, forward forecasts) may only use records
  with ``recorded_at <= decision time``; a late-discovered item can never be
  backdated into a decision that was already made.

Money and quantities use ``Decimal``. Records carry an ``origin`` so fixtures and demo
records can never be mistaken for real evidence.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer, model_validator

SCHEMA_VERSION = "1.0.0"


# --------------------------------------------------------------------------- enums
class Origin(str, Enum):
    REAL = "REAL"          # from a real, identified source (not necessarily verified)
    MANUAL = "MANUAL"      # entered by the owner (fills, cash, corrections)
    FIXTURE = "FIXTURE"    # hand-built test record; never real evidence
    DEMO = "DEMO"          # generated demo data; never real evidence


class Verification(str, Enum):
    VERIFIED = "VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    QUARANTINED = "QUARANTINED"
    SUPERSEDED = "SUPERSEDED"
    REJECTED = "REJECTED"


class Lane(str, Enum):
    ACTUAL = "ACTUAL"      # owner's real, manually entered fills
    PAPER = "PAPER"        # simulated forward paper portfolio
    PROPOSAL = "PROPOSAL"  # unexecuted proposals (never affects holdings)


class Action(str, Enum):
    BUY = "BUY"
    HOLD = "HOLD"
    REDUCE = "REDUCE"
    SELL = "SELL"
    WATCH = "WATCH"
    AVOID = "AVOID"
    ABSTAIN = "ABSTAIN"    # required coverage missing; never forced to a label


class ListingStatus(str, Enum):
    LISTED = "LISTED"
    SUSPENDED = "SUSPENDED"
    DELISTED = "DELISTED"


class CorporateActionType(str, Enum):
    CASH_DIVIDEND = "CASH_DIVIDEND"
    STOCK_SPLIT = "STOCK_SPLIT"          # ratio_new / ratio_old shares
    BONUS_SHARES = "BONUS_SHARES"        # ratio_new / ratio_old shares (e.g. 1 free per 4 -> 5/4)
    RIGHTS_ISSUE = "RIGHTS_ISSUE"
    REVERSE_SPLIT = "REVERSE_SPLIT"
    DELISTING = "DELISTING"
    RENAME = "RENAME"


class RuleType(str, Enum):
    SETTLEMENT_LAG_SESSIONS = "SETTLEMENT_LAG_SESSIONS"
    COMMISSION = "COMMISSION"            # value: {"rate": "0.001", "min": "0"}
    EXCHANGE_FEE = "EXCHANGE_FEE"
    TAX = "TAX"                          # value: {"buy_rate":..,"sell_rate":..}
    TICK_SIZE = "TICK_SIZE"              # value: {"bands": [[upper_price, tick], ...]}
    LOT_SIZE = "LOT_SIZE"                # value: {"lot": 1}
    PRICE_LIMIT = "PRICE_LIMIT"          # value: {"up": "0.2", "down": "0.2"}
    TRADING_CALENDAR = "TRADING_CALENDAR"
    MAX_PARTICIPATION = "MAX_PARTICIPATION"  # simulation assumption, not a market rule


class ForecastTarget(str, Enum):
    PRICE = "PRICE"                      # future quoted close price
    TOTAL_RETURN = "TOTAL_RETURN"        # simple total return incl. distributions
    LOG_RETURN = "LOG_RETURN"            # price-only log return from anchor


class EvidenceStatus(str, Enum):
    BASELINE = "BASELINE"                # labelled transparent control
    CANDIDATE = "CANDIDATE"              # research model, not approved
    APPROVED = "APPROVED"                # owner-approved frozen version
    UNSUPPORTED = "UNSUPPORTED"          # abstained


class LedgerEventType(str, Enum):
    CASH_DEPOSIT = "CASH_DEPOSIT"
    CASH_WITHDRAWAL = "CASH_WITHDRAWAL"
    BUY_FILL = "BUY_FILL"
    SELL_FILL = "SELL_FILL"
    FEE = "FEE"
    DIVIDEND_ENTITLEMENT = "DIVIDEND_ENTITLEMENT"   # creates receivable at ex/record date
    DIVIDEND_PAYMENT = "DIVIDEND_PAYMENT"           # receivable -> cash
    SHARE_ADJUSTMENT = "SHARE_ADJUSTMENT"           # split/bonus/reverse split
    RIGHTS_SUBSCRIPTION = "RIGHTS_SUBSCRIPTION"
    SETTLEMENT_CONFIRMATION = "SETTLEMENT_CONFIRMATION"
    CORRECTION = "CORRECTION"                       # reverses/supersedes a prior event
    OPENING_POSITION = "OPENING_POSITION"


class TrialStatus(str, Enum):
    REGISTERED = "REGISTERED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"            # ran, did not pass gates
    ERROR = "ERROR"              # failed to build/run
    ABANDONED = "ABANDONED"


class HypothesisStatus(str, Enum):
    QUEUED = "QUEUED"
    FROZEN = "FROZEN"            # spec frozen, ready to evaluate
    EVALUATING = "EVALUATING"
    REJECTED = "REJECTED"
    PROMOTION_CANDIDATE = "PROMOTION_CANDIDATE"
    RESEARCH_CANDIDATE = "RESEARCH_CANDIDATE"   # exploratory loop: passed checks on adaptively reused validation data;
                                                 # needs fresh confirmation; never a promotion packet or approval
    APPROVED = "APPROVED"
    RETIRED = "RETIRED"


# ------------------------------------------------------------------------- helpers
def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def canonical_json(obj: Any) -> str:
    """Deterministic JSON (sorted keys, Decimal/datetime as strings)."""

    def default(o: Any) -> Any:
        if isinstance(o, Decimal):
            return str(o)
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        if isinstance(o, Enum):
            return o.value
        if isinstance(o, BaseModel):
            return o.model_dump(mode="json")
        raise TypeError(f"not serialisable: {type(o)}")

    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=default, ensure_ascii=False)


def content_hash(obj: Any) -> str:
    data = obj if isinstance(obj, (bytes, bytearray)) else canonical_json(obj).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _aware(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is None:
        raise ValueError("datetimes must be timezone-aware")
    return v


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", use_enum_values=False)
    schema_version: str = SCHEMA_VERSION

    def digest(self) -> str:
        return content_hash(self.model_dump(mode="json"))


# ------------------------------------------------------------------- data / evidence
class SourceObservation(Record):
    observation_id: str
    origin: Origin
    source_id: str                         # registered source key, e.g. "egx.bulletin" / "csv:owner"
    source_url: str | None = None
    source_identity: str                   # publisher / file identity
    published_at: datetime | None = None   # source publication time if known
    fetched_at: datetime                   # when we observed it
    effective_at: datetime | None = None   # when the fact takes effect, if different
    source_timezone: str = "Africa/Cairo"
    content_hash: str
    parser_version: str
    evidence_span: str | None = None       # short retained excerpt / row reference
    retention_basis: str = "unspecified"   # terms/permission under which it is stored
    response_status: int | None = None
    supersedes: str | None = None
    verification: Verification = Verification.UNVERIFIED
    notes: str | None = None

    _v1 = field_validator("published_at", "fetched_at", "effective_at")(lambda cls, v: _aware(v))


class EvidenceClaim(Record):
    claim_id: str
    observation_id: str
    origin: Origin
    claim_type: Literal["price_bar", "corporate_action", "financial_fact", "news", "rule", "macro", "identity"]
    security_id: str | None = None
    issuer_id: str | None = None
    period: str | None = None              # e.g. "2025-Q4", "2026-03-02"
    metric: str | None = None
    value: Decimal | str | None = None
    unit: str | None = None                # "EGP", "shares", "EGP thousands", "%"
    currency: str | None = None
    available_at: datetime                 # public availability (source-certified or conservative)
    recorded_at: datetime                  # first held by this system
    evidence_span: str | None = None
    verification: Verification = Verification.UNVERIFIED
    supersedes: str | None = None

    _v = field_validator("available_at", "recorded_at")(lambda cls, v: _aware(v))


class SecurityVersion(Record):
    """One dated version of a security's identity. Names resolve through these, not today's list."""

    security_id: str                       # stable internal id, never reused
    valid_from: date
    valid_to: date | None = None           # exclusive; None = open
    ticker: str
    isin: str | None = None
    name_en: str | None = None
    name_ar: str | None = None
    issuer_id: str | None = None
    sector: str | None = None
    currency: str = "EGP"
    status: ListingStatus = ListingStatus.LISTED
    origin: Origin
    observation_id: str | None = None

    @model_validator(mode="after")
    def _range(self) -> "SecurityVersion":
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must be after valid_from")
        return self


class CorporateAction(Record):
    action_id: str
    security_id: str
    action_type: CorporateActionType
    origin: Origin
    announced_at: datetime | None = None
    ex_date: date | None = None
    record_date: date | None = None
    payment_date: date | None = None
    ratio_new: Decimal | None = None       # shares after per ratio_old shares before
    ratio_old: Decimal | None = None
    cash_per_share: Decimal | None = None
    currency: str = "EGP"
    subscription_price: Decimal | None = None
    observation_id: str | None = None
    verification: Verification = Verification.UNVERIFIED

    @model_validator(mode="after")
    def _shape(self) -> "CorporateAction":
        t = self.action_type
        if t == CorporateActionType.CASH_DIVIDEND and (self.cash_per_share is None or self.ex_date is None):
            raise ValueError("cash dividend needs cash_per_share and ex_date")
        # With T+n settlement the ex-date is on or before the record date; payment cannot precede ex-date.
        if self.ex_date and self.record_date and self.record_date < self.ex_date:
            raise ValueError(f"record_date {self.record_date} before ex_date {self.ex_date}: inconsistent dates")
        if self.ex_date and self.payment_date and self.payment_date < self.ex_date:
            raise ValueError(f"payment_date {self.payment_date} before ex_date {self.ex_date}")
        if t in (CorporateActionType.STOCK_SPLIT, CorporateActionType.BONUS_SHARES, CorporateActionType.REVERSE_SPLIT):
            if not self.ratio_new or not self.ratio_old or self.ex_date is None:
                raise ValueError("share adjustment needs ratio_new, ratio_old and ex_date")
        return self

    @property
    def share_factor(self) -> Decimal:
        if self.ratio_new and self.ratio_old:
            return self.ratio_new / self.ratio_old
        return Decimal(1)


class MarketRuleVersion(Record):
    """A versioned market or broker rule. Unknown rules block dependent claims."""

    rule_id: str
    rule_type: RuleType
    scope: str                             # ";"-separated key=value (see execution.rules.parse_scope); legacy "EGX", "broker:<name>", "sim"
    value: dict[str, Any]
    effective_from: date
    effective_to: date | None = None
    adopted_at: date | None = None
    published_at: date | None = None
    origin: Origin
    observation_id: str | None = None      # primary-source evidence
    verification: Verification = Verification.UNVERIFIED
    notes: str | None = None
    # "<url> sha256:<64 hex> retrieved <iso> evidence:<id>" as written by the rules evidence tooling.
    # Omitted from the serialised payload when None so records stored before this field existed keep
    # their content hash (idempotent re-import).
    primary_source: str | None = None

    @model_serializer(mode="wrap")
    def _drop_absent_primary_source(self, handler: Any) -> Any:
        data = handler(self)
        if isinstance(data, dict) and data.get("primary_source") is None:
            data.pop("primary_source", None)
        return data

    @property
    def has_primary_evidence(self) -> bool:
        """True when ``primary_source`` carries a sha256 digest of an archived primary page."""
        return bool(self.primary_source) and PRIMARY_EVIDENCE_RE.search(self.primary_source or "") is not None


PRIMARY_EVIDENCE_RE = re.compile(r"(?:^|\s)sha256:[0-9a-f]{64}(?=\s|$)")


# --------------------------------------------------------------- features / research
class FeatureSnapshot(Record):
    snapshot_id: str
    feature_set: str                       # e.g. "baseline_v1"
    feature_set_version: str
    security_id: str
    as_of_session: date                    # decision session (features use info up to its close)
    knowledge_cutoff: datetime             # max time of information admitted
    values: dict[str, float | None]
    input_hash: str                        # hash of exact input rows used
    origin: Origin
    coverage_flags: list[str] = Field(default_factory=list)


class Hypothesis(Record):
    hypothesis_id: str
    family: str                            # equivalent ideas share a family
    parent_id: str | None = None
    title: str
    sources: list[str]                     # citations / urls / paper ids
    rationale: str
    universe: str                          # rule, e.g. "all_listed_asof; min_adv_egp=1e6"
    inputs: list[str]                      # data fields available at decision time
    formula: dict[str, Any]                # declarative factor spec (restricted interface)
    horizon_sessions: int
    rebalance: str
    entry_exit: str
    costs: str
    constraints: str
    benchmark: str
    failure_conditions: str
    trial_budget: int
    status: HypothesisStatus = HypothesisStatus.QUEUED
    created_at: datetime
    created_by: str                        # role name or "owner"
    origin: Origin = Origin.REAL           # DEMO/FIXTURE hypotheses never reach the real daily lane


class TrialRecord(Record):
    trial_id: str
    hypothesis_id: str
    family: str
    trial_number: int                      # within family, counts all attempts incl. failures
    config: dict[str, Any]
    config_hash: str
    code_revision: str
    data_hash: str
    universe_version: str
    rule_versions: list[str]
    seed: int
    split_spec: dict[str, Any]
    used_holdout: bool = False
    status: TrialStatus
    metrics: dict[str, float | None] = Field(default_factory=dict)
    error: str | None = None
    started_at: datetime
    finished_at: datetime | None = None
    origin: Origin


# ------------------------------------------------------------- forecasts / decisions
class ForecastDistribution(Record):
    forecast_id: str
    security_id: str
    issued_at: datetime
    info_cutoff: datetime
    anchor_session: date                   # session whose close is the anchor
    anchor_price: Decimal | None
    target: ForecastTarget
    horizon_sessions: int
    model_id: str
    model_config_hash: str
    quantiles: dict[str, float]            # only quantiles the model actually supports, keys "q05".."q95"
    mean: float | None = None              # explicitly defined conditional mean, optional
    interval_label: str | None = None      # e.g. "central 90% predictive interval (empirical, n=480)"
    evidence_status: EvidenceStatus
    origin: Origin
    abstain_reason: str | None = None
    sample_size: int | None = None              # number of (possibly overlapping) windows
    effective_sample_size: float | None = None  # ~independent observations (e.g. n/h for overlapping windows)
    target_session: date | None = None          # set only when a versioned trading calendar defines it

    @model_validator(mode="after")
    def _q(self) -> "ForecastDistribution":
        import re as _re

        if any(not _re.fullmatch(r"q\d\d", k) for k in self.quantiles):
            raise ValueError("quantile keys must look like q05, q50, q95")
        if self.abstain_reason and self.evidence_status != EvidenceStatus.UNSUPPORTED:
            raise ValueError("abstain_reason only allowed when evidence_status is UNSUPPORTED")
        if self.evidence_status == EvidenceStatus.UNSUPPORTED:
            if self.quantiles:
                raise ValueError("abstained forecast may not carry quantiles")
            if not self.abstain_reason:
                raise ValueError("abstained forecast needs a reason")
            return self
        qs = sorted((float(k[1:]) / 100, v) for k, v in self.quantiles.items())
        for (_, a), (_, b) in zip(qs, qs[1:]):
            if b < a:
                raise ValueError("quantiles must be non-decreasing")
        if self.info_cutoff > self.issued_at:
            raise ValueError("info_cutoff after issue time")
        return self


class ProposedPosition(Record):
    security_id: str
    current_qty: Decimal
    target_qty: Decimal                    # executable now (for a daily-lane/2 buy: the funded quantity only)
    est_price: Decimal | None
    est_value: Decimal | None
    est_cost: Decimal | None
    reason: str
    # daily-lane/2 buys (audit of 2423501, F3): the evaluated EGP value target, whether settled cash funds it now, and the
    # part that is only a conditional target until more cash settles. None for other proposals.
    target_value: Decimal | None = None
    funding: Literal["FUNDED", "PARTLY_FUNDED", "UNFUNDED"] | None = None
    unfunded_value: Decimal | None = None


class PortfolioProposal(Record):
    proposal_id: str
    as_of_session: date
    lane: Lane = Lane.PROPOSAL
    profile_id: str
    profile_version: str
    method: str                            # "capped_equal_weight_v1"
    positions: list[ProposedPosition]
    cash_available: Decimal | None
    cash_reserve: Decimal
    constraints_applied: list[str]
    blocked: list[str] = Field(default_factory=list)   # reasons proposals could not be made
    origin: Origin


class RiskAssessment(Record):
    assessment_id: str
    as_of_session: date
    security_id: str | None                # None = portfolio level
    volatility_ann: float | None = None
    downside_q05_20d: float | None = None
    liquidity_days_to_exit: float | None = None
    concentration_weight: float | None = None
    event_exposure: list[str] = Field(default_factory=list)
    data_quality_flags: list[str] = Field(default_factory=list)
    vetoes: list[str] = Field(default_factory=list)   # deterministic constraint failures
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "UNKNOWN"] = "UNKNOWN"
    origin: Origin


class Recommendation(Record):
    recommendation_id: str
    report_id: str
    as_of_session: date
    security_id: str
    action: Action
    reason: str
    forecast_ids: list[str] = Field(default_factory=list)
    gross_opportunity: float | None = None   # median forecast return at primary horizon
    net_opportunity: float | None = None     # after declared round-trip costs, None if costs unknown
    risk_assessment_id: str | None = None
    forecast_confidence: Literal["LOW", "MEDIUM", "HIGH", "NONE"] = "NONE"
    proposed_qty_change: Decimal | None = None
    exit_conditions: list[str] = Field(default_factory=list)
    coverage_flags: list[str] = Field(default_factory=list)
    origin: Origin


class LedgerEvent(Record):
    event_id: str                          # idempotency key (stable per submission)
    lane: Lane
    account_id: str
    event_type: LedgerEventType
    event_date: date                       # trade/ex/payment date
    recorded_at: datetime
    security_id: str | None = None
    quantity: Decimal | None = None        # shares (positive)
    price: Decimal | None = None
    amount: Decimal | None = None          # cash amount (positive), currency below
    fees: Decimal = Decimal("0")
    currency: str = "EGP"
    settlement_date: date | None = None
    reference_id: str | None = None        # corporate action id / related event / correction target
    note: str | None = None
    origin: Origin
    entered_by: str = "owner"

    @model_validator(mode="after")
    def _shape(self) -> "LedgerEvent":
        t = self.event_type
        if self.lane == Lane.PROPOSAL:
            raise ValueError("proposals are not ledger events")
        if t in (LedgerEventType.BUY_FILL, LedgerEventType.SELL_FILL):
            if not self.security_id or not self.quantity or self.quantity <= 0 or self.price is None or self.price <= 0:
                raise ValueError("fills need security_id, positive quantity and price")
        if t in (LedgerEventType.CASH_DEPOSIT, LedgerEventType.CASH_WITHDRAWAL, LedgerEventType.FEE):
            if self.amount is None or self.amount <= 0:
                raise ValueError("cash events need positive amount")
        if t == LedgerEventType.CORRECTION and not self.reference_id:
            raise ValueError("correction must reference the corrected event")
        if self.fees < 0:
            raise ValueError("fees cannot be negative")
        return self


class RiskProfile(Record):
    profile_id: str
    version: str
    label: str
    max_positions: int
    max_weight_per_name: Decimal
    cash_reserve_pct: Decimal
    max_participation_adv: Decimal          # share of 20d average volume per day
    max_days_to_exit: Decimal
    min_forecast_confidence: Literal["LOW", "MEDIUM", "HIGH"]
    allow_new_buys: bool = True
    notes: str = ""


# ------------------------------------------------------------------ the owner's saved question
class Ref(BaseModel):
    """One pointer leaving a saved question. ``ref_digest`` is the pointed-at record's ``Record.digest()`` where
    that record lives in this store, and ``""`` where it cannot be checked (a quant pointer with no quant home)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ref_kind: Literal["report", "security", "library", "memory", "quant"]
    ref_id: str
    ref_digest: str = ""


DISPOSITIONS = ("OPEN", "ANSWERED", "ABANDONED", "NOT_ACTIONABLE")


def question_thread_id(question: str, as_of_session: date, origin: Origin) -> str:
    """The thread's identity, derived rather than issued: ``campaign.py:266``'s construction with its clock term
    removed, so the same question under the same lens and origin always lands on the same thread and a retry can
    never mint a second copy of one fact."""
    return "t_" + content_hash([question, as_of_session.isoformat(), origin.value])[:16]


class SavedQuestion(Record):
    """What the owner asked, when they asked it, and what they concluded. Purely the **workflow** register (R-36):
    saving this validates nothing, changes no gate and authorises no trade - and there is no field here that could
    claim otherwise. Append-only: an edit writes ``@r2`` beside ``@r1``, it never rewrites it."""

    record_key: str
    thread_id: str = Field(pattern=r"^t_[0-9a-f]{16}$")
    revision: int = Field(ge=1)
    amends: str | None = None
    question: str = Field(min_length=1, max_length=200)
    as_of_session: date
    security_id: str | None = None          # only a verified join puts a value here (research/question.py)
    refs: tuple[Ref, ...] = ()
    conclusion: str = Field(min_length=1, max_length=2000)
    disposition: Literal["OPEN", "ANSWERED", "ABANDONED", "NOT_ACTIONABLE"]
    disposition_reason: str = ""
    origin: Origin

    @field_validator("disposition", mode="before")
    @classmethod
    def _workflow_vocabulary_only(cls, v: Any) -> Any:
        if v not in DISPOSITIONS:
            raise ValueError(
                f"disposition {v!r} is not a workflow status. The registers are separate (R-36): research "
                "eligibility and investment validation are recorded elsewhere and never here. Use OPEN, "
                "ANSWERED, ABANDONED or NOT_ACTIONABLE.")
        return v

    @field_validator("question")
    @classmethod
    def _owners_own_words(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("question must not be blank, and is never auto-filled from a ticker or name")
        return v

    @field_validator("refs")
    @classmethod
    def _pointers_are_capped(cls, v: tuple[Ref, ...]) -> tuple[Ref, ...]:
        if len(v) > 20:
            raise ValueError(f"at most 20 refs (a saved question carries pointers, not an export): got {len(v)}")
        return v

    @field_validator("security_id")
    @classmethod
    def _a_join_or_nothing(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("security_id is either a verified join or absent; an empty string is neither")
        return v

    @model_validator(mode="after")
    def _shape(self) -> "SavedQuestion":
        if self.thread_id != question_thread_id(self.question, self.as_of_session, self.origin):
            raise ValueError(f"thread_id {self.thread_id!r} is not the derivation of this question, lens and origin")
        if self.record_key != f"{self.thread_id}@r{self.revision}":
            raise ValueError(f"record_key must be {self.thread_id}@r{self.revision}")
        expected_amends = None if self.revision == 1 else f"{self.thread_id}@r{self.revision - 1}"
        if self.amends != expected_amends:
            raise ValueError(f"revision {self.revision} amends {expected_amends!r}, not {self.amends!r}")
        if self.disposition in ("ABANDONED", "NOT_ACTIONABLE") and len(self.disposition_reason.strip()) < 3:
            raise ValueError(f"{self.disposition} needs a disposition_reason of at least 3 characters")
        return self

