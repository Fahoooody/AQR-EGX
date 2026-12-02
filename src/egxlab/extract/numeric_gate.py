"""Source-verified numeric financial fact gate (T-082).

Enforces strict provenance, dual evidence clocks, original-source verification,
independent second checks for OCR/model/manual figures, and versioned restatements
before any material financial value can reach confirmed UI fields or engine inputs.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Iterable, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store


_DASH_ZERO_TOKENS = {"-", "--", "---", "—", "–", "n/a", "na", "nil", "none", "null", ""}


def _ensure_aware(dt: datetime, field_name: str) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware.")
    return dt.astimezone(timezone.utc)


class ExtractionMethod(str, Enum):
    STRUCTURED_FEED = "STRUCTURED_FEED"
    TABLE_PARSER = "TABLE_PARSER"
    OCR_PROPOSAL = "OCR_PROPOSAL"
    MODEL_PROPOSAL = "MODEL_PROPOSAL"
    MANUAL_ENTRY = "MANUAL_ENTRY"


class ReportingBasis(str, Enum):
    CONSOLIDATED = "CONSOLIDATED"
    STANDALONE = "STANDALONE"
    UNKNOWN = "UNKNOWN"


class FactStatus(str, Enum):
    CANDIDATE = "CANDIDATE"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


class SourceAnchor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    document_revision: int = Field(ge=1)
    page_number: int = Field(ge=1)
    table_or_section_id: str = Field(min_length=1)
    row_label: str = Field(min_length=1)
    column_label: str = Field(min_length=1)
    raw_cell_text: str
    release_ts: datetime | None = None
    source_release_date: date | None = None
    observed_ts: datetime
    source_url: str | None = None
    document_sha256: str | None = None

    @model_validator(mode="after")
    def _check_aware(self) -> SourceAnchor:
        if self.release_ts is None and self.source_release_date is None:
            raise ValueError("supply a release timestamp or source release date")
        if self.release_ts is not None:
            _ensure_aware(self.release_ts, "source_anchor.release_ts")
        _ensure_aware(self.observed_ts, "source_anchor.observed_ts")
        return self


class SecondCheckRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checker_id: str = Field(min_length=1)
    channel: Literal["INDEPENDENT_REVIEWER", "INDEPENDENT_DETERMINISTIC_EXTRACTOR"]
    verified_value: float
    verified_currency: str = Field(min_length=1)
    verified_unit_multiplier: int = Field(gt=0)
    verified_sign: Literal[-1, 0, 1]
    verified_period_end: date
    verified_reporting_basis: ReportingBasis
    checked_at: datetime

    @model_validator(mode="after")
    def _check_aware(self) -> SecondCheckRecord:
        _ensure_aware(self.checked_at, "second_check.checked_at")
        return self


class ArithmeticCrossCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relation_name: str = Field(min_length=1)
    expected_value: float
    actual_value: float
    tolerance: float = Field(default=1e-6, ge=0.0)
    passed: bool


class SourceQuoteBenchmark(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issuer_id: str = Field(min_length=1)
    security_id: str = Field(min_length=1)
    metric_name: str = Field(min_length=1)
    period_start: date
    period_end: date
    fiscal_period_label: str = Field(min_length=1)
    reporting_basis: ReportingBasis
    currency: str = Field(min_length=1)
    unit_multiplier: int = Field(gt=0)
    expected_signed_value: float
    raw_cell_text: str
    row_label: str | None = None


class NumericFactProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str = Field(min_length=1)
    issuer_id: str = Field(min_length=1)
    security_id: str = Field(min_length=1)
    metric_name: str = Field(min_length=1)
    period_start: date
    period_end: date
    fiscal_period_label: str = Field(min_length=1)
    reporting_basis: ReportingBasis
    currency: str = Field(min_length=1)
    unit_multiplier: int = Field(gt=0)
    raw_numeric_value: float
    sign: Literal[-1, 0, 1]
    extraction_method: ExtractionMethod
    source_anchor: SourceAnchor
    second_check: SecondCheckRecord | None = None
    arithmetic_checks: list[ArithmeticCrossCheck] = Field(default_factory=list)
    revision_number: int = Field(default=1, ge=1)
    supersedes_fact_id: str | None = None


class ConfirmedNumericFact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fact_id: str
    issuer_id: str
    security_id: str
    metric_name: str
    period_start: date
    period_end: date
    fiscal_period_label: str
    reporting_basis: Literal[ReportingBasis.CONSOLIDATED, ReportingBasis.STANDALONE]
    currency: str
    unit_multiplier: int
    raw_numeric_value: float
    sign: Literal[-1, 0, 1]
    signed_value: float
    scaled_value: float
    extraction_method: ExtractionMethod
    document_id: str
    document_revision: int
    page_number: int
    table_or_section_id: str
    row_label: str
    column_label: str
    raw_cell_text: str
    release_ts: datetime | None = None
    source_release_date: date | None = None
    observed_ts: datetime
    verified_at: datetime | None = None
    source_url: str | None = None
    document_sha256: str | None = None
    revision_number: int
    supersedes_fact_id: str | None = None
    second_checker_id: str | None = None
    evidence_sha256: str


class NumericGateDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_id: str
    status: FactStatus
    reasons: list[str] = Field(default_factory=list)
    confirmed_fact: ConfirmedNumericFact | None = None


class FactRevisionLedger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[NumericGateDecision] = Field(default_factory=list)
    confirmed_by_id: dict[str, ConfirmedNumericFact] = Field(default_factory=dict)
    quarantined_fact_ids: list[str] = Field(default_factory=list)


def _logical_key(issuer_id: str, metric_name: str, period_end: date, reporting_basis: ReportingBasis) -> tuple[str, str, date, ReportingBasis]:
    return (issuer_id, metric_name, period_end, reporting_basis)


def _signed_proposal_value(raw_val: float, sign: int) -> tuple[float, bool]:
    if raw_val == 0:
        return (0.0, False) if sign == 0 else (0.0, True)
    if (raw_val < 0 and sign == 1) or (raw_val > 0 and sign == -1):
        return (math.copysign(abs(raw_val), sign), True)
    return (math.copysign(abs(raw_val), sign), False)


def _record_decision(ledger: FactRevisionLedger | None, decision: NumericGateDecision) -> NumericGateDecision:
    if ledger is not None:
        ledger.decisions.append(decision)
        if decision.status == FactStatus.CONFIRMED and decision.confirmed_fact is not None:
            ledger.confirmed_by_id[decision.fact_id] = decision.confirmed_fact
    return decision


def evaluate_numeric_fact_gate(
    proposal: NumericFactProposal,
    *,
    original_source_quote: SourceQuoteBenchmark,
    ledger: FactRevisionLedger | None = None,
) -> NumericGateDecision:
    """Validate provenance, clocks, units, sign, scope, second check, and revision integrity."""
    reasons: list[str] = []
    anchor = proposal.source_anchor
    release_utc = anchor.release_ts.astimezone(timezone.utc) if anchor.release_ts is not None else None
    observed_utc = anchor.observed_ts.astimezone(timezone.utc)

    if release_utc is not None and observed_utc < release_utc:
        reasons.append("INVALID_EVIDENCE_CLOCKS")

    if anchor.source_release_date is not None:
        cairo = ZoneInfo("Africa/Cairo")
        if (
            observed_utc.astimezone(cairo).date() < anchor.source_release_date
            or (release_utc is not None and release_utc.astimezone(cairo).date() != anchor.source_release_date)
        ) and "INVALID_EVIDENCE_CLOCKS" not in reasons:
            reasons.append("INVALID_EVIDENCE_CLOCKS")

    raw_text_norm = anchor.raw_cell_text.strip().lower()
    bench_text_norm = original_source_quote.raw_cell_text.strip().lower()
    if (raw_text_norm in _DASH_ZERO_TOKENS or bench_text_norm in _DASH_ZERO_TOKENS) and proposal.raw_numeric_value == 0.0:
        reasons.append("DASH_COERCED_TO_ZERO")

    if proposal.issuer_id != original_source_quote.issuer_id or proposal.security_id != original_source_quote.security_id:
        reasons.append("IDENTITY_MISMATCH")
    if proposal.metric_name != original_source_quote.metric_name:
        reasons.append("METRIC_MISMATCH")
    if (
        proposal.period_start != original_source_quote.period_start
        or proposal.period_end != original_source_quote.period_end
        or proposal.fiscal_period_label != original_source_quote.fiscal_period_label
    ):
        reasons.append("PERIOD_MISMATCH")
    if proposal.reporting_basis == ReportingBasis.UNKNOWN or proposal.reporting_basis != original_source_quote.reporting_basis:
        reasons.append("SCOPE_MISMATCH")
    if proposal.currency != original_source_quote.currency:
        reasons.append("CURRENCY_MISMATCH")
    if proposal.unit_multiplier != original_source_quote.unit_multiplier:
        reasons.append("SCALE_MISMATCH")
    if (
        original_source_quote.row_label is not None
        and anchor.row_label.strip().lower() != original_source_quote.row_label.strip().lower()
    ):
        reasons.append("ROW_LABEL_MISMATCH")

    proposed_signed, internal_sign_conflict = _signed_proposal_value(proposal.raw_numeric_value, proposal.sign)
    bench_val = original_source_quote.expected_signed_value
    parenthesized_negative = anchor.raw_cell_text.strip().startswith("(") and anchor.raw_cell_text.strip().endswith(")")
    if internal_sign_conflict:
        reasons.append("SIGN_MISMATCH")
    elif parenthesized_negative and proposed_signed >= 0:
        reasons.append("SIGN_MISMATCH")
    elif bench_val != 0.0 and proposed_signed != 0.0 and ((bench_val < 0) != (proposed_signed < 0)):
        reasons.append("SIGN_MISMATCH")
    elif not math.isclose(proposed_signed, bench_val, rel_tol=1e-9, abs_tol=1e-9):
        reasons.append("SOURCE_VALUE_MISMATCH")

    if reasons:
        return _record_decision(
            ledger,
            NumericGateDecision(fact_id=proposal.fact_id, status=FactStatus.REJECTED, reasons=reasons),
        )

    # Arithmetic checks supplement verification, never substitute for independent second checks on manual/OCR/model values.
    requires_second_check = proposal.extraction_method in {
        ExtractionMethod.OCR_PROPOSAL,
        ExtractionMethod.MODEL_PROPOSAL,
        ExtractionMethod.MANUAL_ENTRY,
    }
    sc = proposal.second_check
    if requires_second_check and sc is None:
        return _record_decision(
            ledger,
            NumericGateDecision(fact_id=proposal.fact_id, status=FactStatus.CANDIDATE, reasons=["SECOND_CHECK_REQUIRED"]),
        )
    if sc is not None:
        if sc.checked_at.astimezone(timezone.utc) < observed_utc:
            return _record_decision(
                ledger,
                NumericGateDecision(fact_id=proposal.fact_id, status=FactStatus.REJECTED, reasons=["INVALID_EVIDENCE_CLOCKS"]),
            )
        if (
            not math.isclose(sc.verified_value, proposed_signed, rel_tol=1e-9, abs_tol=1e-9)
            or sc.verified_currency != proposal.currency
            or sc.verified_unit_multiplier != proposal.unit_multiplier
            or sc.verified_sign != proposal.sign
            or sc.verified_period_end != proposal.period_end
            or sc.verified_reporting_basis != proposal.reporting_basis
        ):
            return _record_decision(
                ledger,
                NumericGateDecision(fact_id=proposal.fact_id, status=FactStatus.REJECTED, reasons=["SECOND_CHECK_MISMATCH"]),
            )

    if ledger is not None:
        key = _logical_key(proposal.issuer_id, proposal.metric_name, proposal.period_end, proposal.reporting_basis)
        same_key_facts = [
            f for f in ledger.confirmed_by_id.values()
            if _logical_key(f.issuer_id, f.metric_name, f.period_end, f.reporting_basis) == key
        ]
        for existing in same_key_facts:
            if existing.revision_number == proposal.revision_number:
                if existing.fact_id == proposal.fact_id and math.isclose(existing.signed_value, proposed_signed):
                    return _record_decision(
                        ledger,
                        NumericGateDecision(
                            fact_id=proposal.fact_id,
                            status=FactStatus.CONFIRMED,
                            reasons=[],
                            confirmed_fact=existing,
                        ),
                    )
                if proposal.fact_id not in ledger.quarantined_fact_ids:
                    ledger.quarantined_fact_ids.append(proposal.fact_id)
                return _record_decision(
                    ledger,
                    NumericGateDecision(
                        fact_id=proposal.fact_id,
                        status=FactStatus.REJECTED,
                        reasons=["CONFLICTING_REVISION_VALUE"],
                    ),
                )
        if proposal.revision_number > 1:
            prior = next((f for f in same_key_facts if f.fact_id == proposal.supersedes_fact_id), None)
            if prior is None or prior.revision_number >= proposal.revision_number or observed_utc < prior.observed_ts.astimezone(timezone.utc):
                return _record_decision(
                    ledger,
                    NumericGateDecision(
                        fact_id=proposal.fact_id,
                        status=FactStatus.REJECTED,
                        reasons=["INVALID_SUPERSEDING_REVISION"],
                    ),
                )

    verified_utc = sc.checked_at.astimezone(timezone.utc) if sc is not None else None
    evidence_payload: dict[str, Any] = {
        "fact_id": proposal.fact_id,
        "issuer_id": proposal.issuer_id,
        "security_id": proposal.security_id,
        "metric_name": proposal.metric_name,
        "period_end": proposal.period_end.isoformat(),
        "reporting_basis": proposal.reporting_basis.value,
        "currency": proposal.currency,
        "unit_multiplier": proposal.unit_multiplier,
        "signed_value": proposed_signed,
        "document_id": anchor.document_id,
        "document_revision": anchor.document_revision,
        "release_ts": release_utc.isoformat() if release_utc is not None else None,
        "observed_ts": observed_utc.isoformat(),
        "revision_number": proposal.revision_number,
    }
    if anchor.source_release_date is not None:
        evidence_payload["source_release_date"] = anchor.source_release_date.isoformat()
    if verified_utc is not None:
        evidence_payload["verified_at"] = verified_utc.isoformat()
    if anchor.source_url is not None:
        evidence_payload["source_url"] = anchor.source_url
    if anchor.document_sha256 is not None:
        evidence_payload["document_sha256"] = anchor.document_sha256
    evidence_sha = hashlib.sha256(json.dumps(evidence_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    confirmed = ConfirmedNumericFact(
        fact_id=proposal.fact_id,
        issuer_id=proposal.issuer_id,
        security_id=proposal.security_id,
        metric_name=proposal.metric_name,
        period_start=proposal.period_start,
        period_end=proposal.period_end,
        fiscal_period_label=proposal.fiscal_period_label,
        reporting_basis=proposal.reporting_basis,  # validated != UNKNOWN above
        currency=proposal.currency,
        unit_multiplier=proposal.unit_multiplier,
        raw_numeric_value=proposal.raw_numeric_value,
        sign=proposal.sign,
        signed_value=proposed_signed,
        scaled_value=proposed_signed * proposal.unit_multiplier,
        extraction_method=proposal.extraction_method,
        document_id=anchor.document_id,
        document_revision=anchor.document_revision,
        page_number=anchor.page_number,
        table_or_section_id=anchor.table_or_section_id,
        row_label=anchor.row_label,
        column_label=anchor.column_label,
        raw_cell_text=anchor.raw_cell_text,
        release_ts=release_utc,
        source_release_date=anchor.source_release_date,
        observed_ts=observed_utc,
        verified_at=verified_utc,
        source_url=anchor.source_url,
        document_sha256=anchor.document_sha256,
        revision_number=proposal.revision_number,
        supersedes_fact_id=proposal.supersedes_fact_id,
        second_checker_id=sc.checker_id if sc is not None else None,
        evidence_sha256=evidence_sha,
    )
    return _record_decision(
        ledger,
        NumericGateDecision(fact_id=proposal.fact_id, status=FactStatus.CONFIRMED, reasons=[], confirmed_fact=confirmed),
    )


def _eligible_ts_utc(fact: ConfirmedNumericFact) -> datetime:
    """Point-in-time eligibility instant: cannot precede either observation or verification."""
    obs = fact.observed_ts.astimezone(timezone.utc)
    if fact.verified_at is not None:
        return max(obs, fact.verified_at.astimezone(timezone.utc))
    return obs


def export_confirmed_engine_inputs(ledger: FactRevisionLedger, *, cutoff_ts: datetime) -> list[ConfirmedNumericFact]:
    """Return latest visible CONFIRMED revision per logical key eligible at ``cutoff_ts`` (observed & verified)."""
    cutoff_utc = _ensure_aware(cutoff_ts, "cutoff_ts")
    latest_by_key: dict[tuple[str, str, date, ReportingBasis], ConfirmedNumericFact] = {}
    for fact in ledger.confirmed_by_id.values():
        if fact.fact_id in ledger.quarantined_fact_ids:
            continue
        if _eligible_ts_utc(fact) > cutoff_utc:
            continue
        key = _logical_key(fact.issuer_id, fact.metric_name, fact.period_end, fact.reporting_basis)
        prev = latest_by_key.get(key)
        if prev is None or fact.revision_number > prev.revision_number:
            latest_by_key[key] = fact
    return sorted(latest_by_key.values(), key=lambda f: (f.issuer_id, f.metric_name, f.period_end, f.revision_number))


# -------------------------------------------------------------------- Store persistence (T-092)
class NumericProposalRecord(C.Record):
    proposal_id: str
    fact_id: str
    issuer_id: str
    security_id: str
    origin: C.Origin
    recorded_at: datetime
    proposal: NumericFactProposal
    benchmark: SourceQuoteBenchmark


class ConfirmedNumericFactRecord(C.Record):
    fact_id: str
    issuer_id: str
    security_id: str
    origin: C.Origin
    recorded_at: datetime
    fact: ConfirmedNumericFact


class NumericDecisionEventRecord(C.Record):
    event_id: str
    fact_id: str
    security_id: str
    origin: C.Origin
    recorded_at: datetime
    status: FactStatus
    reasons: list[str] = Field(default_factory=list)
    checker_id: str | None = None


class StoredProposalView(BaseModel):
    model_config = ConfigDict(frozen=True)
    fact_id: str
    issuer_id: str
    security_id: str
    origin: C.Origin
    recorded_at: datetime
    proposal: NumericFactProposal
    benchmark: SourceQuoteBenchmark
    status: FactStatus
    reasons: list[str]
    second_checker_id: str | None = None


def _origin_set(origins: Iterable[C.Origin | str] | None) -> set[C.Origin] | None:
    if origins is None:
        return None
    return {C.Origin(o) for o in origins}


def save_proposal(
    store: Store,
    proposal: NumericFactProposal,
    *,
    benchmark: SourceQuoteBenchmark,
    origin: C.Origin,
    recorded_at: datetime | None = None,
    evaluate: bool = False,
) -> NumericProposalRecord:
    """Persist a staged numeric fact proposal and its immutable source-quote benchmark."""
    ts = _ensure_aware(recorded_at or utcnow(), "recorded_at")
    orig = C.Origin(origin)
    rec = NumericProposalRecord(
        proposal_id=proposal.fact_id,
        fact_id=proposal.fact_id,
        issuer_id=proposal.issuer_id,
        security_id=proposal.security_id,
        origin=orig,
        recorded_at=ts,
        proposal=proposal,
        benchmark=benchmark,
    )
    store.put(rec, id_field="proposal_id", as_of=proposal.period_end)
    if evaluate and proposal.second_check is not None:
        ledger = load_revision_ledger(store, origins={orig})
        dec = evaluate_numeric_fact_gate(proposal, original_source_quote=benchmark, ledger=ledger)
        _record_decision_in_store(store, rec=rec, dec=dec, checked_at=ts, checker_id=proposal.second_check.checker_id)
    return rec


def _record_decision_in_store(
    store: Store,
    *,
    rec: NumericProposalRecord,
    dec: NumericGateDecision,
    checked_at: datetime,
    checker_id: str | None,
) -> None:
    ev_id = "nfe_" + content_hash(
        {
            "fact_id": rec.fact_id,
            "recorded_at": checked_at.isoformat(),
            "status": dec.status.value,
            "reasons": dec.reasons,
            "checker_id": checker_id,
        }
    )[:20]
    ev = NumericDecisionEventRecord(
        event_id=ev_id,
        fact_id=rec.fact_id,
        security_id=rec.security_id,
        origin=rec.origin,
        recorded_at=checked_at,
        status=dec.status,
        reasons=list(dec.reasons),
        checker_id=checker_id,
    )
    store.put(ev, id_field="event_id", as_of=rec.proposal.period_end)
    if dec.status == FactStatus.CONFIRMED and dec.confirmed_fact is not None:
        cf_rec = ConfirmedNumericFactRecord(
            fact_id=rec.fact_id,
            issuer_id=rec.issuer_id,
            security_id=rec.security_id,
            origin=rec.origin,
            recorded_at=checked_at,
            fact=dec.confirmed_fact,
        )
        store.put(cf_rec, id_field="fact_id", as_of=dec.confirmed_fact.period_end)
    elif dec.status == FactStatus.REJECTED:
        store.quarantine(
            "ConfirmedNumericFact",
            ", ".join(dec.reasons) or "numeric_gate_rejected",
            {
                "fact_id": rec.fact_id,
                "security_id": rec.security_id,
                "reasons": dec.reasons,
                "checker_id": checker_id,
            },
        )


def load_revision_ledger(
    store: Store,
    *,
    origins: Iterable[C.Origin | str] | None = None,
) -> FactRevisionLedger:
    """Reconstruct a ``FactRevisionLedger`` from stored confirmed facts within ``origins``."""
    allowed = _origin_set(origins)
    ledger = FactRevisionLedger()
    records = sorted(
        store.query(ConfirmedNumericFactRecord),
        key=lambda r: (r.fact.revision_number, r.recorded_at),
    )
    for rec in records:
        if allowed is not None and rec.origin not in allowed:
            continue
        ledger.confirmed_by_id[rec.fact_id] = rec.fact
    return ledger


def verify_and_store_fact(
    store: Store,
    *,
    fact_id: str,
    checker_id: str,
    verified_value: float,
    verified_currency: str,
    verified_unit_multiplier: int,
    verified_sign: Literal[-1, 0, 1],
    verified_period_end: date,
    verified_reporting_basis: ReportingBasis | str,
    checked_at: datetime | None = None,
    channel: Literal["INDEPENDENT_REVIEWER", "INDEPENDENT_DETERMINISTIC_EXTRACTOR"] = "INDEPENDENT_REVIEWER",
    allowed_origins: Iterable[C.Origin | str] | None = None,
) -> NumericGateDecision:
    """Attach an independent second check to a stored proposal, run the numeric gate, and persist the outcome."""
    prop_rec = store.get(NumericProposalRecord, fact_id)
    if prop_rec is None:
        raise ValueError(f"Unknown numeric fact proposal: {fact_id}")
    allowed = _origin_set(allowed_origins)
    if allowed is not None and prop_rec.origin not in allowed:
        raise ValueError(f"Refused cross-origin verification: {fact_id} belongs to origin {prop_rec.origin.value}")

    basis = verified_reporting_basis if isinstance(verified_reporting_basis, ReportingBasis) else ReportingBasis(verified_reporting_basis)
    existing_cf = store.get(ConfirmedNumericFactRecord, fact_id)
    if existing_cf is not None:
        ef = existing_cf.fact
        same = (
            math.isclose(ef.raw_numeric_value, float(verified_value), rel_tol=0.0, abs_tol=1e-9)
            and ef.currency.upper() == verified_currency.strip().upper()
            and ef.unit_multiplier == verified_unit_multiplier
            and ef.sign == verified_sign
            and ef.period_end == verified_period_end
            and ef.reporting_basis == basis
            and ef.second_checker_id == checker_id
        )
        if same:
            return NumericGateDecision(fact_id=fact_id, status=FactStatus.CONFIRMED, reasons=[], confirmed_fact=ef)
        raise ValueError(f"Fact {fact_id} is already CONFIRMED; submit a restatement revision instead.")

    checked = _ensure_aware(checked_at or utcnow(), "checked_at")
    second_check = SecondCheckRecord(
        checker_id=checker_id,
        channel=channel,
        verified_value=verified_value,
        verified_currency=verified_currency,
        verified_unit_multiplier=verified_unit_multiplier,
        verified_sign=verified_sign,
        verified_period_end=verified_period_end,
        verified_reporting_basis=basis,
        checked_at=checked,
    )
    updated_proposal = prop_rec.proposal.model_copy(update={"second_check": second_check})
    ledger = load_revision_ledger(store, origins={prop_rec.origin})
    decision = evaluate_numeric_fact_gate(
        updated_proposal,
        original_source_quote=prop_rec.benchmark,
        ledger=ledger,
    )
    _record_decision_in_store(store, rec=prop_rec, dec=decision, checked_at=checked, checker_id=checker_id)
    return decision


def list_proposals(
    store: Store,
    *,
    origins: Iterable[C.Origin | str] | None = None,
    cutoff_ts: datetime | None = None,
    security_id: str | None = None,
) -> list[StoredProposalView]:
    """Return stored numeric fact proposals overlaid with their latest verification status."""
    allowed = _origin_set(origins)
    cut_utc = _ensure_aware(cutoff_ts, "cutoff_ts") if cutoff_ts is not None else None
    props = store.query(NumericProposalRecord, security_id=security_id)
    events = store.query(NumericDecisionEventRecord, security_id=security_id)
    confirmed = store.query(ConfirmedNumericFactRecord, security_id=security_id)

    events_by_fact: dict[str, list[NumericDecisionEventRecord]] = {}
    for ev in events:
        if allowed is not None and ev.origin not in allowed:
            continue
        if cut_utc is not None and ev.recorded_at.astimezone(timezone.utc) > cut_utc:
            continue
        events_by_fact.setdefault(ev.fact_id, []).append(ev)

    confirmed_by_fact: dict[str, ConfirmedNumericFactRecord] = {}
    for cf in confirmed:
        if allowed is not None and cf.origin not in allowed:
            continue
        if cut_utc is not None and _eligible_ts_utc(cf.fact) > cut_utc:
            continue
        confirmed_by_fact[cf.fact_id] = cf

    out: list[StoredProposalView] = []
    for p in props:
        if allowed is not None and p.origin not in allowed:
            continue
        if cut_utc is not None and p.proposal.source_anchor.observed_ts.astimezone(timezone.utc) > cut_utc:
            continue
        cf = confirmed_by_fact.get(p.fact_id)
        evs = sorted(events_by_fact.get(p.fact_id, []), key=lambda e: e.recorded_at)
        if cf is not None:
            status = FactStatus.CONFIRMED
            reasons: list[str] = []
            checker_id = cf.fact.second_checker_id
        elif evs:
            last = evs[-1]
            status = last.status
            reasons = list(last.reasons)
            checker_id = last.checker_id
        else:
            status = FactStatus.CANDIDATE
            reasons = ["SECOND_CHECK_REQUIRED"] if p.proposal.second_check is None else ["PENDING_EVALUATION"]
            checker_id = p.proposal.second_check.checker_id if p.proposal.second_check else None
        out.append(
            StoredProposalView(
                fact_id=p.fact_id,
                issuer_id=p.issuer_id,
                security_id=p.security_id,
                origin=p.origin,
                recorded_at=p.recorded_at,
                proposal=p.proposal,
                benchmark=p.benchmark,
                status=status,
                reasons=reasons,
                second_checker_id=checker_id,
            )
        )
    return out


def list_confirmed_facts(
    store: Store,
    *,
    origins: Iterable[C.Origin | str] | None = None,
    cutoff_ts: datetime | None = None,
    security_id: str | None = None,
) -> list[ConfirmedNumericFactRecord]:
    """Return latest visible CONFIRMED revision per logical key up to ``cutoff_ts`` (PIT-safe)."""
    allowed = _origin_set(origins)
    cut = _ensure_aware(cutoff_ts, "cutoff_ts") if cutoff_ts is not None else datetime.now(timezone.utc)
    records = [
        r
        for r in store.query(ConfirmedNumericFactRecord, security_id=security_id)
        if allowed is None or r.origin in allowed
    ]
    rec_by_id = {r.fact_id: r for r in records}
    ledger = FactRevisionLedger(confirmed_by_id={r.fact_id: r.fact for r in records})
    latest = export_confirmed_engine_inputs(ledger, cutoff_ts=cut)
    return [rec_by_id[f.fact_id] for f in latest if f.fact_id in rec_by_id]


def list_fact_events(
    store: Store,
    *,
    origins: Iterable[C.Origin | str] | None = None,
    cutoff_ts: datetime | None = None,
    security_id: str | None = None,
) -> list[NumericDecisionEventRecord]:
    """Return chronological verification decision events within ``origins``."""
    allowed = _origin_set(origins)
    cut_utc = _ensure_aware(cutoff_ts, "cutoff_ts") if cutoff_ts is not None else None
    out: list[NumericDecisionEventRecord] = []
    for ev in store.query(NumericDecisionEventRecord, security_id=security_id):
        if allowed is not None and ev.origin not in allowed:
            continue
        if cut_utc is not None and ev.recorded_at.astimezone(timezone.utc) > cut_utc:
            continue
        out.append(ev)
    return sorted(out, key=lambda e: (e.recorded_at, e.event_id))


def seed_demo_numeric_facts(store: Store) -> int:
    """Seed deterministic DEMO-only numeric disclosure proposals (v1/v2 restatement + pending OCR candidate).

    All records carry ``Origin.DEMO`` so they are invisible in ``REAL`` homes. Idempotent on repeat calls."""
    from zoneinfo import ZoneInfo

    from egxlab.ingest.demo import sec_id

    cairo = ZoneInfo("Africa/Cairo")
    sec_fxa = sec_id("FXA")
    sec_fxb = sec_id("FXB")
    added = 0

    def _stage(
        prop: NumericFactProposal,
        bench: SourceQuoteBenchmark,
        *,
        recorded_at: datetime,
        confirm_at: datetime | None = None,
    ) -> None:
        nonlocal added
        existing = store.get(NumericProposalRecord, prop.fact_id)
        if existing is None:
            save_proposal(
                store,
                prop,
                benchmark=bench,
                origin=C.Origin.DEMO,
                recorded_at=recorded_at,
                evaluate=False,
            )
            added += 1
        if confirm_at is not None and prop.second_check is not None and store.get(ConfirmedNumericFactRecord, prop.fact_id) is None:
            verify_and_store_fact(
                store,
                fact_id=prop.fact_id,
                checker_id=prop.second_check.checker_id,
                verified_value=prop.second_check.verified_value,
                verified_currency=prop.second_check.verified_currency,
                verified_unit_multiplier=prop.second_check.verified_unit_multiplier,
                verified_sign=prop.second_check.verified_sign,
                verified_period_end=prop.second_check.verified_period_end,
                verified_reporting_basis=prop.second_check.verified_reporting_basis,
                checked_at=confirm_at,
                channel=prop.second_check.channel,
                allowed_origins={C.Origin.DEMO},
            )

    p1 = NumericFactProposal(
        fact_id="fact_demo_fxa_2026q3_ni_v1",
        issuer_id="iss_demo_fxa",
        security_id=sec_fxa,
        metric_name="net_income",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        raw_numeric_value=1250.0,
        sign=1,
        extraction_method=ExtractionMethod.TABLE_PARSER,
        source_anchor=SourceAnchor(
            document_id="doc_demo_fxa_2026q3_r1",
            document_revision=1,
            page_number=3,
            table_or_section_id="income_statement",
            row_label="Profit for the period",
            column_label="2026Q3 (EGP millions)",
            raw_cell_text="1,250.0",
            release_ts=datetime(2026, 11, 1, 14, 0, tzinfo=cairo),
            observed_ts=datetime(2026, 11, 1, 14, 10, tzinfo=cairo),
            source_url="https://example.invalid/demo/fxa-2026q3-r1.pdf#page=3",
        ),
        second_check=SecondCheckRecord(
            checker_id="reviewer_demo",
            channel="INDEPENDENT_REVIEWER",
            verified_value=1250.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000_000,
            verified_sign=1,
            verified_period_end=date(2026, 9, 30),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 11, 1, 14, 20, tzinfo=cairo),
        ),
        arithmetic_checks=[
            ArithmeticCrossCheck(relation_name="ebt_minus_tax_equals_ni", expected_value=1250.0, actual_value=1250.0, passed=True),
        ],
        revision_number=1,
    )
    b1 = SourceQuoteBenchmark(
        issuer_id="iss_demo_fxa",
        security_id=sec_fxa,
        metric_name="net_income",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        expected_signed_value=1250.0,
        raw_cell_text="1,250.0",
    )
    _stage(p1, b1, recorded_at=datetime(2026, 11, 1, 12, 12, tzinfo=timezone.utc), confirm_at=datetime(2026, 11, 1, 12, 20, tzinfo=timezone.utc))

    p2 = NumericFactProposal(
        fact_id="fact_demo_fxa_2026q3_ni_v2",
        issuer_id="iss_demo_fxa",
        security_id=sec_fxa,
        metric_name="net_income",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        raw_numeric_value=1180.5,
        sign=1,
        extraction_method=ExtractionMethod.TABLE_PARSER,
        source_anchor=SourceAnchor(
            document_id="doc_demo_fxa_2026q3_r2",
            document_revision=2,
            page_number=4,
            table_or_section_id="income_statement",
            row_label="Profit for the period",
            column_label="2026Q3 (EGP millions)",
            raw_cell_text="1,180.5",
            release_ts=datetime(2026, 11, 1, 14, 0, tzinfo=cairo),
            observed_ts=datetime(2026, 11, 3, 10, 0, tzinfo=cairo),
            source_url="https://example.invalid/demo/fxa-2026q3-r2.pdf#page=4",
        ),
        second_check=SecondCheckRecord(
            checker_id="reviewer_demo",
            channel="INDEPENDENT_REVIEWER",
            verified_value=1180.5,
            verified_currency="EGP",
            verified_unit_multiplier=1_000_000,
            verified_sign=1,
            verified_period_end=date(2026, 9, 30),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 11, 3, 10, 10, tzinfo=cairo),
        ),
        arithmetic_checks=[
            ArithmeticCrossCheck(relation_name="ebt_minus_tax_equals_ni", expected_value=1180.5, actual_value=1180.5, passed=True),
        ],
        revision_number=2,
        supersedes_fact_id="fact_demo_fxa_2026q3_ni_v1",
    )
    b2 = b1.model_copy(update={"expected_signed_value": 1180.5, "raw_cell_text": "1,180.5"})
    _stage(p2, b2, recorded_at=datetime(2026, 11, 3, 8, 5, tzinfo=timezone.utc), confirm_at=datetime(2026, 11, 3, 8, 10, tzinfo=timezone.utc))

    p3 = NumericFactProposal(
        fact_id="fact_demo_fxb_2026q3_rev_v1",
        issuer_id="iss_demo_fxb",
        security_id=sec_fxb,
        metric_name="revenue",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        raw_numeric_value=4820.0,
        sign=1,
        extraction_method=ExtractionMethod.OCR_PROPOSAL,
        source_anchor=SourceAnchor(
            document_id="doc_demo_fxb_2026q3_r1",
            document_revision=1,
            page_number=2,
            table_or_section_id="income_statement",
            row_label="Revenue",
            column_label="2026Q3 (EGP millions)",
            raw_cell_text="4,820.0",
            release_ts=datetime(2026, 11, 2, 14, 0, tzinfo=cairo),
            observed_ts=datetime(2026, 11, 2, 14, 15, tzinfo=cairo),
            source_url="https://example.invalid/demo/fxb-2026q3-r1.pdf#page=2",
        ),
        second_check=None,
        arithmetic_checks=[
            ArithmeticCrossCheck(relation_name="segment_sum_equals_revenue", expected_value=4820.0, actual_value=4820.0, passed=True),
        ],
        revision_number=1,
    )
    b3 = SourceQuoteBenchmark(
        issuer_id="iss_demo_fxb",
        security_id=sec_fxb,
        metric_name="revenue",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        expected_signed_value=4820.0,
        raw_cell_text="4,820.0",
    )
    _stage(p3, b3, recorded_at=datetime(2026, 11, 2, 12, 20, tzinfo=timezone.utc), confirm_at=None)
    return added
