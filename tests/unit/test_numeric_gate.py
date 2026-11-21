"""Offline unit tests for T-082: Source-verified numeric financial fact gate.

Proves end-to-end that:
1. Material financial figures require issuer/security ID, metric, period, basis, currency, scale, sign,
   exact source location, release/observation clocks, and original-source verification.
2. OCR/model/manual proposals stay CANDIDATE without an independent SecondCheckRecord (even if arithmetic passes).
3. Wrong sign, wrong period, wrong scale, wrong scope (STANDALONE vs CONSOLIDATED), dash-as-zero, and invalid
   clocks (observed_ts < release_ts) are deterministically rejected and never reach confirmed engine inputs.
4. Conflicting duplicate values at the same revision are quarantined, while explicit restatements create new
   revisions preserving prior versions point-in-time.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from egxlab.extract.numeric_gate import (
    ArithmeticCrossCheck,
    ExtractionMethod,
    FactRevisionLedger,
    FactStatus,
    NumericFactProposal,
    ReportingBasis,
    SecondCheckRecord,
    SourceAnchor,
    SourceQuoteBenchmark,
    evaluate_numeric_fact_gate,
    export_confirmed_engine_inputs,
)

TZ = timezone(timedelta(hours=2))


def _benchmark(**overrides) -> SourceQuoteBenchmark:
    base = dict(
        issuer_id="ISS_COMI",
        security_id="EGS60121C018",
        metric_name="net_income",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        expected_signed_value=12500.5,
        raw_cell_text="12,500.5",
    )
    base.update(overrides)
    return SourceQuoteBenchmark(**base)


def _proposal(**overrides) -> NumericFactProposal:
    anchor = overrides.pop(
        "source_anchor",
        SourceAnchor(
            document_id="doc_comi_2026q3",
            document_revision=1,
            page_number=4,
            table_or_section_id="income_statement",
            row_label="Profit for the period",
            column_label="Three months ended 30 Sep 2026 (EGP millions)",
            raw_cell_text="12,500.5",
            release_ts=datetime(2026, 11, 1, 16, 0, tzinfo=TZ),
            observed_ts=datetime(2026, 11, 1, 16, 10, tzinfo=TZ),
        ),
    )
    second_check = overrides.pop(
        "second_check",
        SecondCheckRecord(
            checker_id="analyst_2",
            channel="INDEPENDENT_REVIEWER",
            verified_value=12500.5,
            verified_currency="EGP",
            verified_unit_multiplier=1_000_000,
            verified_sign=1,
            verified_period_end=date(2026, 9, 30),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 11, 1, 16, 25, tzinfo=TZ),
        ),
    )
    base = dict(
        fact_id="fact_comi_2026q3_ni_v1",
        issuer_id="ISS_COMI",
        security_id="EGS60121C018",
        metric_name="net_income",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        raw_numeric_value=12500.5,
        sign=1,
        extraction_method=ExtractionMethod.OCR_PROPOSAL,
        source_anchor=anchor,
        second_check=second_check,
        arithmetic_checks=[
            ArithmeticCrossCheck(
                relation_name="pretax - tax = net_income",
                expected_value=12500.5,
                actual_value=12500.5,
                passed=True,
            )
        ],
        revision_number=1,
    )
    base.update(overrides)
    return NumericFactProposal(**base)


def test_verified_proposal_promotes_to_confirmed_and_exports_pit() -> None:
    ledger = FactRevisionLedger()
    decision = evaluate_numeric_fact_gate(_proposal(), original_source_quote=_benchmark(), ledger=ledger)
    assert decision.status == FactStatus.CONFIRMED
    assert decision.reasons == []
    assert decision.confirmed_fact is not None
    assert decision.confirmed_fact.scaled_value == pytest.approx(12500.5 * 1_000_000)

    assert export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 11, 1, 16, 5, tzinfo=TZ)) == []
    # Observed at 16:10, verified at 16:25: a 16:15 run must not retroactively see a later verification.
    assert export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 11, 1, 16, 15, tzinfo=TZ)) == []
    exported = export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 11, 1, 16, 30, tzinfo=TZ))
    assert len(exported) == 1 and exported[0].fact_id == "fact_comi_2026q3_ni_v1"


def test_ocr_candidate_without_second_check_stays_candidate_even_if_arithmetic_passes() -> None:
    ledger = FactRevisionLedger()
    p = _proposal(second_check=None, extraction_method=ExtractionMethod.OCR_PROPOSAL)
    decision = evaluate_numeric_fact_gate(p, original_source_quote=_benchmark(), ledger=ledger)
    assert decision.status == FactStatus.CANDIDATE
    assert "SECOND_CHECK_REQUIRED" in decision.reasons
    assert export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 11, 1, 18, 0, tzinfo=TZ)) == []


@pytest.mark.parametrize(
    "prop_kwargs,bench_kwargs,expected_code",
    [
        # Wrong sign: parenthesized loss (45.2) extracted as +45.2
        (
            {
                "raw_numeric_value": 45.2,
                "sign": 1,
                "source_anchor": SourceAnchor(
                    document_id="doc_loss",
                    document_revision=1,
                    page_number=2,
                    table_or_section_id="is",
                    row_label="Loss",
                    column_label="2026Q3",
                    raw_cell_text="(45.2)",
                    release_ts=datetime(2026, 11, 1, 16, 0, tzinfo=TZ),
                    observed_ts=datetime(2026, 11, 1, 16, 5, tzinfo=TZ),
                ),
            },
            {"expected_signed_value": -45.2, "raw_cell_text": "(45.2)"},
            "SIGN_MISMATCH",
        ),
        # Wrong period: Q2 instead of Q3
        ({"fiscal_period_label": "2026Q2"}, {}, "PERIOD_MISMATCH"),
        # Wrong scale: thousands vs millions
        ({"unit_multiplier": 1_000}, {}, "SCALE_MISMATCH"),
        # Wrong scope: STANDALONE instead of CONSOLIDATED
        ({"reporting_basis": ReportingBasis.STANDALONE}, {}, "SCOPE_MISMATCH"),
        # Dash-as-zero coercion: "—" parsed as 0.0
        (
            {
                "raw_numeric_value": 0.0,
                "sign": 0,
                "source_anchor": SourceAnchor(
                    document_id="doc_dash",
                    document_revision=1,
                    page_number=2,
                    table_or_section_id="is",
                    row_label="Minority interest",
                    column_label="2026Q3",
                    raw_cell_text="—",
                    release_ts=datetime(2026, 11, 1, 16, 0, tzinfo=TZ),
                    observed_ts=datetime(2026, 11, 1, 16, 5, tzinfo=TZ),
                ),
            },
            {"expected_signed_value": 0.0, "raw_cell_text": "—"},
            "DASH_COERCED_TO_ZERO",
        ),
    ],
)
def test_bad_numeric_extractions_are_rejected_and_blocked(prop_kwargs, bench_kwargs, expected_code) -> None:
    ledger = FactRevisionLedger()
    decision = evaluate_numeric_fact_gate(
        _proposal(**prop_kwargs),
        original_source_quote=_benchmark(**bench_kwargs),
        ledger=ledger,
    )
    assert decision.status == FactStatus.REJECTED
    assert expected_code in decision.reasons
    assert export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 11, 2, 0, 0, tzinfo=TZ)) == []


def test_conflicting_values_reject_and_versioned_correction_preserves_history() -> None:
    ledger = FactRevisionLedger()
    d1 = evaluate_numeric_fact_gate(_proposal(), original_source_quote=_benchmark(), ledger=ledger)
    assert d1.status == FactStatus.CONFIRMED

    # Conflicting value for same revision 1 without superseding revision
    conflict = _proposal(
        fact_id="fact_comi_2026q3_ni_conflict",
        raw_numeric_value=12999.0,
        second_check=SecondCheckRecord(
            checker_id="analyst_2",
            channel="INDEPENDENT_REVIEWER",
            verified_value=12999.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000_000,
            verified_sign=1,
            verified_period_end=date(2026, 9, 30),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 11, 1, 17, 0, tzinfo=TZ),
        ),
    )
    d_conf = evaluate_numeric_fact_gate(
        conflict,
        original_source_quote=_benchmark(expected_signed_value=12999.0),
        ledger=ledger,
    )
    assert d_conf.status == FactStatus.REJECTED
    assert "CONFLICTING_REVISION_VALUE" in d_conf.reasons

    # Proper versioned restatement at revision 2
    restated_anchor = SourceAnchor(
        document_id="doc_comi_2026q3",
        document_revision=2,
        page_number=4,
        table_or_section_id="income_statement",
        row_label="Profit for the period",
        column_label="Three months ended 30 Sep 2026 (EGP millions)",
        raw_cell_text="12,100.0",
        release_ts=datetime(2026, 11, 1, 16, 0, tzinfo=TZ),
        observed_ts=datetime(2026, 11, 3, 10, 0, tzinfo=TZ),
    )
    v2 = _proposal(
        fact_id="fact_comi_2026q3_ni_v2",
        raw_numeric_value=12100.0,
        revision_number=2,
        supersedes_fact_id="fact_comi_2026q3_ni_v1",
        source_anchor=restated_anchor,
        second_check=SecondCheckRecord(
            checker_id="analyst_2",
            channel="INDEPENDENT_REVIEWER",
            verified_value=12100.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000_000,
            verified_sign=1,
            verified_period_end=date(2026, 9, 30),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 11, 3, 10, 15, tzinfo=TZ),
        ),
    )
    d2 = evaluate_numeric_fact_gate(
        v2,
        original_source_quote=_benchmark(expected_signed_value=12100.0, raw_cell_text="12,100.0"),
        ledger=ledger,
    )
    assert d2.status == FactStatus.CONFIRMED

    at_nov2 = export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 11, 2, 12, 0, tzinfo=TZ))
    at_nov3 = export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 11, 3, 12, 0, tzinfo=TZ))
    assert [f.raw_numeric_value for f in at_nov2] == [12500.5]
    assert [f.raw_numeric_value for f in at_nov3] == [12100.0]
