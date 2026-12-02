"""End-to-end CIB Q1 2026 synthetic earnings verification & PIT replay tests (T-105).

Uses a clearly labeled Origin.FIXTURE synthetic filing mirroring CIB's Q1 2026
consolidated income statement (PDF p.4: Net profit for the period = 17,822,042
in EGP thousands -> 17,822,042,000 EGP). Raw third-party PDF bytes are not
retained in the repository due to source website/RNS terms.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from egxlab import contracts as C
from egxlab.api.app import create_app
from egxlab.config import load_settings
from egxlab.db.store import Store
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
    list_confirmed_facts,
    list_proposals,
    save_proposal,
    verify_and_store_fact,
)

CIB_RNS_SOURCE_URL = "https://www.rns-pdf.londonstockexchange.com/rns/9499D_1-2026-5-12.pdf#page=4"
CIB_SYNTH_REV2_URL = "https://example.invalid/synthetic/cib-2026q1-restatement-v2.pdf#page=4"

ISSUER_ID = "iss_cib_egx_synth"
SECURITY_ID = "sec_cib_comi_synth"


def _cib_q1_benchmark(
    *,
    expected_signed_value: float = 17_822_042.0,
    raw_cell_text: str = "17,822,042",
    row_label: str = "Net profit for the period",
) -> SourceQuoteBenchmark:
    return SourceQuoteBenchmark(
        issuer_id=ISSUER_ID,
        security_id=SECURITY_ID,
        metric_name="net_profit_for_the_period",
        period_start=date(2026, 1, 1),
        period_end=date(2026, 3, 31),
        fiscal_period_label="2026Q1",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000,
        expected_signed_value=expected_signed_value,
        raw_cell_text=raw_cell_text,
        row_label=row_label,
    )


def _cib_q1_proposal(
    *,
    fact_id: str = "fact_synth_cib_2026q1_np_v1",
    raw_numeric_value: float = 17_822_042.0,
    raw_cell_text: str = "17,822,042",
    reporting_basis: ReportingBasis = ReportingBasis.CONSOLIDATED,
    unit_multiplier: int = 1_000,
    row_label: str = "Net profit for the period",
    document_id: str = "doc_synth_cib_2026q1_consolidated_r1",
    document_revision: int = 1,
    source_url: str | None = CIB_RNS_SOURCE_URL,
    document_sha256: str | None = None,
    release_ts: datetime = datetime(2026, 5, 12, 8, 0, tzinfo=timezone.utc),
    observed_ts: datetime = datetime(2026, 5, 12, 9, 0, tzinfo=timezone.utc),
    second_check: SecondCheckRecord | None = None,
    revision_number: int = 1,
    supersedes_fact_id: str | None = None,
) -> NumericFactProposal:
    return NumericFactProposal(
        fact_id=fact_id,
        issuer_id=ISSUER_ID,
        security_id=SECURITY_ID,
        metric_name="net_profit_for_the_period",
        period_start=date(2026, 1, 1),
        period_end=date(2026, 3, 31),
        fiscal_period_label="2026Q1",
        reporting_basis=reporting_basis,
        currency="EGP",
        unit_multiplier=unit_multiplier,
        raw_numeric_value=raw_numeric_value,
        sign=1,
        extraction_method=ExtractionMethod.OCR_PROPOSAL,
        source_anchor=SourceAnchor(
            document_id=document_id,
            document_revision=document_revision,
            page_number=4,
            table_or_section_id="condensed_consolidated_interim_income_statement",
            row_label=row_label,
            column_label="Mar. 31, 2026 (EGP Thousands)",
            raw_cell_text=raw_cell_text,
            release_ts=release_ts,
            observed_ts=observed_ts,
            source_url=source_url,
            document_sha256=document_sha256,
        ),
        second_check=second_check,
        arithmetic_checks=[
            ArithmeticCrossCheck(
                relation_name="pbt_minus_taxes_equals_net_profit",
                expected_value=17_822_042.0,
                actual_value=25_563_151.0 - 6_366_847.0 - 1_374_262.0,
                passed=True,
            ),
            ArithmeticCrossCheck(
                relation_name="shareholders_plus_nci_equals_net_profit",
                expected_value=17_822_042.0,
                actual_value=17_822_085.0 - 43.0,
                passed=True,
            ),
        ],
        revision_number=revision_number,
        supersedes_fact_id=supersedes_fact_id,
    )


def _cib_second_check(
    *,
    verified_value: float = 17_822_042.0,
    verified_unit_multiplier: int = 1_000,
    verified_reporting_basis: ReportingBasis = ReportingBasis.CONSOLIDATED,
    checked_at: datetime = datetime(2026, 5, 12, 10, 0, tzinfo=timezone.utc),
    checker_id: str = "independent_reviewer_a",
) -> SecondCheckRecord:
    return SecondCheckRecord(
        checker_id=checker_id,
        channel="INDEPENDENT_REVIEWER",
        verified_value=verified_value,
        verified_currency="EGP",
        verified_unit_multiplier=verified_unit_multiplier,
        verified_sign=1,
        verified_period_end=date(2026, 3, 31),
        verified_reporting_basis=verified_reporting_basis,
        checked_at=checked_at,
    )


def test_cib_q1_verification_records_all_clocks_provenance_and_requires_second_check() -> None:
    bench = _cib_q1_benchmark()
    ledger = FactRevisionLedger()

    # 1. Missing second check stays CANDIDATE and cannot enter confirmed outputs.
    pending = evaluate_numeric_fact_gate(_cib_q1_proposal(second_check=None), original_source_quote=bench, ledger=ledger)
    assert pending.status == FactStatus.CANDIDATE
    assert "SECOND_CHECK_REQUIRED" in pending.reasons
    assert export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 6, 1, tzinfo=timezone.utc)) == []

    # 2. Verification clock earlier than observation clock is rejected.
    bad_clock = evaluate_numeric_fact_gate(
        _cib_q1_proposal(second_check=_cib_second_check(checked_at=datetime(2026, 5, 12, 8, 30, tzinfo=timezone.utc))),
        original_source_quote=bench,
        ledger=ledger,
    )
    assert bad_clock.status == FactStatus.REJECTED
    assert "INVALID_EVIDENCE_CLOCKS" in bad_clock.reasons

    # 3. Conflicting second check is rejected.
    conflict = evaluate_numeric_fact_gate(
        _cib_q1_proposal(second_check=_cib_second_check(verified_value=17_822_085.0)),
        original_source_quote=bench,
        ledger=ledger,
    )
    assert conflict.status == FactStatus.REJECTED
    assert "SECOND_CHECK_MISMATCH" in conflict.reasons

    # 4. Valid second check confirms the normalized figure with all three clocks and optional document hash.
    synth_bytes = b"%PDF-1.4\n% synthetic retainable fixture for T-105\n"
    synth_sha = hashlib.sha256(synth_bytes).hexdigest()
    verified_at = datetime(2026, 5, 12, 10, 0, tzinfo=timezone.utc)
    confirmed = evaluate_numeric_fact_gate(
        _cib_q1_proposal(second_check=_cib_second_check(checked_at=verified_at), document_sha256=synth_sha),
        original_source_quote=bench,
        ledger=ledger,
    )
    assert confirmed.status == FactStatus.CONFIRMED
    assert confirmed.confirmed_fact is not None
    cf = confirmed.confirmed_fact
    assert cf.issuer_id == ISSUER_ID
    assert cf.security_id == SECURITY_ID
    assert cf.reporting_basis == ReportingBasis.CONSOLIDATED
    assert cf.raw_numeric_value == 17_822_042.0
    assert cf.currency == "EGP"
    assert cf.unit_multiplier == 1_000
    assert cf.scaled_value == 17_822_042_000.0
    assert cf.page_number == 4
    assert cf.row_label == "Net profit for the period"
    assert cf.document_revision == 1
    assert cf.source_url == CIB_RNS_SOURCE_URL
    assert cf.document_sha256 == synth_sha
    assert cf.release_ts == datetime(2026, 5, 12, 8, 0, tzinfo=timezone.utc)
    assert cf.observed_ts == datetime(2026, 5, 12, 9, 0, tzinfo=timezone.utc)
    assert cf.verified_at == verified_at


@pytest.mark.parametrize(
    ("case", "proposal_kwargs", "expected_reason"),
    [
        (
            "standalone_basis_and_value",
            {
                "raw_numeric_value": 17_738_347.0,
                "raw_cell_text": "17,738,347",
                "reporting_basis": ReportingBasis.STANDALONE,
                "second_check": _cib_second_check(
                    verified_value=17_738_347.0,
                    verified_reporting_basis=ReportingBasis.STANDALONE,
                ),
            },
            "SCOPE_MISMATCH",
        ),
        (
            "standalone_value_mislabeled_consolidated",
            {
                "raw_numeric_value": 17_738_347.0,
                "raw_cell_text": "17,738,347",
                "reporting_basis": ReportingBasis.CONSOLIDATED,
                "second_check": _cib_second_check(verified_value=17_738_347.0),
            },
            "SOURCE_VALUE_MISMATCH",
        ),
        (
            "bank_shareholders_row_and_value",
            {
                "raw_numeric_value": 17_822_085.0,
                "raw_cell_text": "17,822,085",
                "row_label": "Bank's shareholders",
                "second_check": _cib_second_check(verified_value=17_822_085.0),
            },
            "ROW_LABEL_MISMATCH",
        ),
        (
            "bank_shareholders_row_label_even_with_net_profit_value",
            {
                "raw_numeric_value": 17_822_042.0,
                "raw_cell_text": "17,822,042",
                "row_label": "Bank's shareholders",
                "second_check": _cib_second_check(verified_value=17_822_042.0),
            },
            "ROW_LABEL_MISMATCH",
        ),
        (
            "wrong_scale_units_instead_of_thousands",
            {
                "unit_multiplier": 1,
                "second_check": _cib_second_check(verified_unit_multiplier=1),
            },
            "SCALE_MISMATCH",
        ),
        (
            "wrong_scale_millions_instead_of_thousands",
            {
                "unit_multiplier": 1_000_000,
                "second_check": _cib_second_check(verified_unit_multiplier=1_000_000),
            },
            "SCALE_MISMATCH",
        ),
    ],
)
def test_regressions_reject_standalone_shareholders_and_wrong_scale(
    case: str,
    proposal_kwargs: dict,
    expected_reason: str,
) -> None:
    bench = _cib_q1_benchmark()
    ledger = FactRevisionLedger()
    dec = evaluate_numeric_fact_gate(_cib_q1_proposal(**proposal_kwargs), original_source_quote=bench, ledger=ledger)
    assert dec.status == FactStatus.REJECTED, f"Expected REJECTED for {case}"
    assert expected_reason in dec.reasons, f"{case}: expected {expected_reason} in {dec.reasons}"
    assert export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 6, 1, tzinfo=timezone.utc)) == []


def test_pit_correction_replay_pending_and_no_retroactive_verification_leakage(tmp_path: Path) -> None:
    db_path = tmp_path / "cib_replay.sqlite"
    with Store.open(db_path) as store:
        # Stage & verify v1 (original CIB Q1 2026 consolidated net profit = 17,822,042 x 1,000)
        p1 = _cib_q1_proposal(
            fact_id="fact_synth_cib_2026q1_np_v1",
            release_ts=datetime(2026, 5, 12, 8, 0, tzinfo=timezone.utc),
            observed_ts=datetime(2026, 5, 12, 9, 0, tzinfo=timezone.utc),
            second_check=None,
            revision_number=1,
        )
        b1 = _cib_q1_benchmark()
        save_proposal(store, p1, benchmark=b1, origin=C.Origin.FIXTURE, recorded_at=datetime(2026, 5, 12, 9, 5, tzinfo=timezone.utc))
        d1 = verify_and_store_fact(
            store,
            fact_id=p1.fact_id,
            checker_id="independent_reviewer_a",
            verified_value=17_822_042.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000,
            verified_sign=1,
            verified_period_end=date(2026, 3, 31),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 5, 12, 10, 0, tzinfo=timezone.utc),
            allowed_origins={C.Origin.FIXTURE},
        )
        assert d1.status == FactStatus.CONFIRMED

        # Cutoff AFTER v1 observed (09:00) but BEFORE v1 verified (10:00) must NOT see v1!
        t0_pre_v1_verify = datetime(2026, 5, 12, 9, 30, tzinfo=timezone.utc)
        assert list_confirmed_facts(store, origins={C.Origin.FIXTURE}, cutoff_ts=t0_pre_v1_verify) == []

        # Cutoff AFTER v1 verified (May 15) returns v1.
        t1_after_v1 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
        run_before_v2 = list_confirmed_facts(store, origins={C.Origin.FIXTURE}, cutoff_ts=t1_after_v1)
        assert len(run_before_v2) == 1
        assert run_before_v2[0].fact_id == "fact_synth_cib_2026q1_np_v1"
        assert run_before_v2[0].fact.scaled_value == 17_822_042_000.0

        # Introduce clearly synthetic later revision v2 (PENDING second check).
        p2 = _cib_q1_proposal(
            fact_id="fact_synth_cib_2026q1_np_v2_synthetic_revision",
            raw_numeric_value=17_910_000.0,
            raw_cell_text="17,910,000",
            document_id="doc_synth_cib_2026q1_consolidated_r2_synthetic",
            document_revision=2,
            source_url=CIB_SYNTH_REV2_URL,
            release_ts=datetime(2026, 5, 18, 8, 0, tzinfo=timezone.utc),
            observed_ts=datetime(2026, 5, 18, 9, 0, tzinfo=timezone.utc),
            second_check=None,
            revision_number=2,
            supersedes_fact_id=p1.fact_id,
        )
        b2 = _cib_q1_benchmark(expected_signed_value=17_910_000.0, raw_cell_text="17,910,000")
        save_proposal(store, p2, benchmark=b2, origin=C.Origin.FIXTURE, recorded_at=datetime(2026, 5, 18, 9, 5, tzinfo=timezone.utc))

        # Pending revision MUST leave previously verified v1 available!
        t2_pending = datetime(2026, 5, 18, 12, 0, tzinfo=timezone.utc)
        run_while_v2_pending = list_confirmed_facts(store, origins={C.Origin.FIXTURE}, cutoff_ts=t2_pending)
        assert len(run_while_v2_pending) == 1
        assert run_while_v2_pending[0].fact_id == "fact_synth_cib_2026q1_np_v1"
        assert run_while_v2_pending[0].fact.scaled_value == 17_822_042_000.0
        proposals_at_t2 = {p.fact_id: p.status for p in list_proposals(store, origins={C.Origin.FIXTURE}, cutoff_ts=t2_pending)}
        assert proposals_at_t2[p1.fact_id] == FactStatus.CONFIRMED
        assert proposals_at_t2[p2.fact_id] == FactStatus.CANDIDATE

        # Approve synthetic revision v2 later on May 20 10:00Z.
        d2 = verify_and_store_fact(
            store,
            fact_id=p2.fact_id,
            checker_id="independent_reviewer_b",
            verified_value=17_910_000.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000,
            verified_sign=1,
            verified_period_end=date(2026, 3, 31),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 5, 20, 10, 0, tzinfo=timezone.utc),
            allowed_origins={C.Origin.FIXTURE},
        )
        assert d2.status == FactStatus.CONFIRMED

        # Earlier cutoff T1 (May 15) STILL gets v1.
        replay_t1 = list_confirmed_facts(store, origins={C.Origin.FIXTURE}, cutoff_ts=t1_after_v1)
        assert [r.fact_id for r in replay_t1] == ["fact_synth_cib_2026q1_np_v1"]
        assert replay_t1[0].fact.scaled_value == 17_822_042_000.0

        # Cutoff AFTER v2 was observed (May 18 09:00) but BEFORE v2 was verified (May 20 10:00) STILL gets v1!
        t2_pre_v2_verify = datetime(2026, 5, 19, 12, 0, tzinfo=timezone.utc)
        replay_t2_pre_verify = list_confirmed_facts(store, origins={C.Origin.FIXTURE}, cutoff_ts=t2_pre_v2_verify)
        assert [r.fact_id for r in replay_t2_pre_verify] == ["fact_synth_cib_2026q1_np_v1"]
        assert replay_t2_pre_verify[0].fact.scaled_value == 17_822_042_000.0

        # Later cutoff T3 (May 20 12:00, after v2 verified) gets approved v2!
        t3_after_v2 = datetime(2026, 5, 20, 12, 0, tzinfo=timezone.utc)
        replay_t3 = list_confirmed_facts(store, origins={C.Origin.FIXTURE}, cutoff_ts=t3_after_v2)
        assert [r.fact_id for r in replay_t3] == ["fact_synth_cib_2026q1_np_v2_synthetic_revision"]
        assert replay_t3[0].fact.scaled_value == 17_910_000_000.0
        assert replay_t3[0].fact.verified_at == datetime(2026, 5, 20, 10, 0, tzinfo=timezone.utc)


def test_api_numeric_facts_exposes_source_url_verified_at_and_pit_cutoffs(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    settings = load_settings(home=home, mode="demo")
    with Store.open(settings.db_path) as store:
        p1 = _cib_q1_proposal(
            fact_id="fact_synth_cib_2026q1_np_v1",
            second_check=None,
            revision_number=1,
        )
        save_proposal(store, p1, benchmark=_cib_q1_benchmark(), origin=C.Origin.FIXTURE, recorded_at=datetime(2026, 5, 12, 9, 5, tzinfo=timezone.utc))
        verify_and_store_fact(
            store,
            fact_id=p1.fact_id,
            checker_id="independent_reviewer_a",
            verified_value=17_822_042.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000,
            verified_sign=1,
            verified_period_end=date(2026, 3, 31),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 5, 12, 10, 0, tzinfo=timezone.utc),
            allowed_origins={C.Origin.FIXTURE},
        )

    app = create_app(settings, port=8801, token="tok-t105")
    with TestClient(app, base_url="http://127.0.0.1:8801") as client:
        # Before verification clock -> not in confirmed
        r_pre = client.get(f"/api/v1/research/numeric-facts?security_id={SECURITY_ID}&as_of=2026-05-12T09:30:00Z")
        assert r_pre.status_code == 200
        assert r_pre.json()["data"]["confirmed"] == []

        # After verification clock -> present with source_url, verified_at, normalized scaled_value
        r_post = client.get(f"/api/v1/research/numeric-facts?security_id={SECURITY_ID}&as_of=2026-05-15T12:00:00Z")
        assert r_post.status_code == 200
        confirmed = r_post.json()["data"]["confirmed"]
        assert len(confirmed) == 1
        row = confirmed[0]
        assert row["source_url"] == CIB_RNS_SOURCE_URL
        assert row["document_sha256"] is None
        assert row["verified_at"] == "2026-05-12T10:00:00Z"
        assert row["scaled_value"] == 17_822_042_000.0
        assert row["page_number"] == 4
        assert row["row_label"] == "Net profit for the period"


def test_api_pending_loss_proposal_preserves_negative_raw_and_sign_contract(tmp_path: Path) -> None:
    """Confirm a valid loss proposal (raw_numeric_value < 0, sign == -1) passes the API contract and stays negative."""
    home = tmp_path / "loss_home"
    home.mkdir()
    settings = load_settings(home=home, mode="demo")
    with Store.open(settings.db_path) as store:
        loss_p = _cib_q1_proposal(
            fact_id="fact_synth_cib_2026q1_nci_loss",
            raw_numeric_value=-43.0,
            unit_multiplier=1_000,
            row_label="Non-Controlling Interest",
            raw_cell_text="(43)",
            second_check=None,
        ).model_copy(update={"metric_name": "non_controlling_interest", "sign": -1})
        loss_bench = _cib_q1_benchmark(
            expected_signed_value=-43.0,
            row_label="Non-Controlling Interest",
            raw_cell_text="(43)",
        ).model_copy(update={"metric_name": "non_controlling_interest"})
        save_proposal(
            store,
            loss_p,
            benchmark=loss_bench,
            origin=C.Origin.FIXTURE,
            recorded_at=datetime(2026, 5, 12, 9, 5, tzinfo=timezone.utc),
        )

    app = create_app(settings, port=8801, token="tok-t105-loss")
    with TestClient(app, base_url="http://127.0.0.1:8801") as client:
        r_pend = client.get(f"/api/v1/research/numeric-facts?security_id={SECURITY_ID}")
        assert r_pend.status_code == 200
        proposals = r_pend.json()["data"]["proposals"]
        assert len(proposals) == 1
        p = proposals[0]
        assert p["status"] == "CANDIDATE"
        assert p["raw_numeric_value"] == -43.0
        assert p["sign"] == -1
        assert p["unit_multiplier"] == 1_000

    with Store.open(settings.db_path) as store:
        dec = verify_and_store_fact(
            store,
            fact_id="fact_synth_cib_2026q1_nci_loss",
            checker_id="independent_reviewer_a",
            verified_value=-43.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000,
            verified_sign=-1,
            verified_period_end=date(2026, 3, 31),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 5, 12, 10, 0, tzinfo=timezone.utc),
            allowed_origins={C.Origin.FIXTURE},
        )
        assert dec.status == FactStatus.CONFIRMED
        assert dec.confirmed_fact is not None
        assert dec.confirmed_fact.signed_value == -43.0
        assert dec.confirmed_fact.scaled_value == -43_000.0

def _date_only_anchor(proposal: NumericFactProposal, release_date: date) -> SourceAnchor:
    return SourceAnchor.model_validate({
        **proposal.source_anchor.model_dump(), "release_ts": None, "source_release_date": release_date,
    })


def test_date_only_release_preserves_unknown_hour_and_real_visibility_boundary():
    reviewed = _cib_q1_proposal(second_check=_cib_second_check())
    reviewed = reviewed.model_copy(update={"source_anchor": _date_only_anchor(reviewed, date(2026, 5, 12))})
    ledger = FactRevisionLedger()
    decision = evaluate_numeric_fact_gate(reviewed, original_source_quote=_cib_q1_benchmark(), ledger=ledger)
    assert decision.status == FactStatus.CONFIRMED
    assert decision.confirmed_fact is not None
    assert decision.confirmed_fact.release_ts is None
    assert decision.confirmed_fact.source_release_date == date(2026, 5, 12)
    assert export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 5, 12, 9, 30, tzinfo=timezone.utc)) == []
    exported = export_confirmed_engine_inputs(ledger, cutoff_ts=datetime(2026, 5, 12, 10, 1, tzinfo=timezone.utc))
    assert [row.fact_id for row in exported] == [reviewed.fact_id]


def test_date_only_source_cannot_be_observed_before_its_cairo_release_date():
    reviewed = _cib_q1_proposal(second_check=_cib_second_check())
    reviewed = reviewed.model_copy(update={"source_anchor": _date_only_anchor(reviewed, date(2026, 5, 13))})
    decision = evaluate_numeric_fact_gate(reviewed, original_source_quote=_cib_q1_benchmark())
    assert decision.status == FactStatus.REJECTED
    assert "INVALID_EVIDENCE_CLOCKS" in decision.reasons


def test_source_requires_a_release_date_or_timestamp():
    with pytest.raises(ValueError, match="release timestamp or source release date"):
        SourceAnchor.model_validate({**_cib_q1_proposal().source_anchor.model_dump(), "release_ts": None})


def test_numeric_facts_api_keeps_date_only_provenance(tmp_path: Path):
    settings = load_settings(home=tmp_path, mode="demo")
    proposal = _cib_q1_proposal(second_check=_cib_second_check())
    proposal = proposal.model_copy(update={"source_anchor": _date_only_anchor(proposal, date(2026, 5, 12))})
    with Store.open(settings.db_path) as store:
        save_proposal(store, proposal, benchmark=_cib_q1_benchmark(), origin=C.Origin.FIXTURE,
                      recorded_at=datetime(2026, 5, 12, 10, 0, tzinfo=timezone.utc), evaluate=True)
    app = create_app(settings, port=8801, token="t115-date-only")
    with TestClient(app, base_url="http://127.0.0.1:8801") as client:
        result = client.get(f"/api/v1/research/numeric-facts?security_id={SECURITY_ID}").json()["data"]
    assert result["confirmed"][0]["release_ts"] is None
    assert result["confirmed"][0]["source_release_date"] == "2026-05-12"
    assert result["proposals"][0]["release_ts"] is None
    assert result["proposals"][0]["source_release_date"] == "2026-05-12"
