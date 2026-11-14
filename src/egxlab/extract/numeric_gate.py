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
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    release_ts: datetime
    observed_ts: datetime

    @model_validator(mode="after")
    def _check_aware(self) -> SourceAnchor:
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
    release_ts: datetime
    observed_ts: datetime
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
    release_utc = anchor.release_ts.astimezone(timezone.utc)
    observed_utc = anchor.observed_ts.astimezone(timezone.utc)

    if observed_utc < release_utc:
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
        "release_ts": release_utc.isoformat(),
        "observed_ts": observed_utc.isoformat(),
        "revision_number": proposal.revision_number,
    }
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
        observed_ts=observed_utc,
        revision_number=proposal.revision_number,
        supersedes_fact_id=proposal.supersedes_fact_id,
        second_checker_id=sc.checker_id if sc is not None else None,
        evidence_sha256=evidence_sha,
    )
    return _record_decision(
        ledger,
        NumericGateDecision(fact_id=proposal.fact_id, status=FactStatus.CONFIRMED, reasons=[], confirmed_fact=confirmed),
    )


def export_confirmed_engine_inputs(ledger: FactRevisionLedger, *, cutoff_ts: datetime) -> list[ConfirmedNumericFact]:
    """Return latest visible CONFIRMED revision per logical key with ``observed_ts <= cutoff_ts``."""
    cutoff_utc = _ensure_aware(cutoff_ts, "cutoff_ts")
    latest_by_key: dict[tuple[str, str, date, ReportingBasis], ConfirmedNumericFact] = {}
    for fact in ledger.confirmed_by_id.values():
        if fact.fact_id in ledger.quarantined_fact_ids:
            continue
        if fact.observed_ts.astimezone(timezone.utc) > cutoff_utc:
            continue
        key = _logical_key(fact.issuer_id, fact.metric_name, fact.period_end, fact.reporting_basis)
        prev = latest_by_key.get(key)
        if prev is None or fact.revision_number > prev.revision_number:
            latest_by_key[key] = fact
    return sorted(latest_by_key.values(), key=lambda f: (f.issuer_id, f.metric_name, f.period_end, f.revision_number))
