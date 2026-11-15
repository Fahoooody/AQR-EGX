"""Persistence, origin isolation, PIT as-of, verification API, and DEMO seeding for numeric facts (T-092)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from starlette.testclient import TestClient

from egxlab import contracts as C
from egxlab.api.app import WRITE_ACTIONS, create_app
from egxlab.api.service import ReadService
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.extract.numeric_gate import (
    ArithmeticCrossCheck,
    ExtractionMethod,
    FactStatus,
    NumericFactProposal,
    ReportingBasis,
    SecondCheckRecord,
    SourceAnchor,
    SourceQuoteBenchmark,
    list_confirmed_facts,
    list_fact_events,
    list_proposals,
    save_proposal,
    verify_and_store_fact,
)
from egxlab.ops import demo
from egxlab.ui import actions

CAIRO = ZoneInfo("Africa/Cairo")


def _anchor(doc_id: str, rev: int, raw: str, obs: datetime) -> SourceAnchor:
    return SourceAnchor(
        document_id=doc_id,
        document_revision=rev,
        page_number=3,
        table_or_section_id="income_statement",
        row_label="Profit for the period",
        column_label="2026Q3 (EGP millions)",
        raw_cell_text=raw,
        release_ts=datetime(2026, 11, 1, 16, 0, tzinfo=CAIRO),
        observed_ts=obs,
    )


def _prop(
    fact_id: str,
    *,
    security_id: str = "DEMO-FXA",
    issuer_id: str = "iss_alpha",
    raw_value: float = 1200.0,
    raw_text: str = "1,200.0",
    obs: datetime | None = None,
    rev: int = 1,
    supersedes: str | None = None,
    second_check: SecondCheckRecord | None = None,
) -> tuple[NumericFactProposal, SourceQuoteBenchmark]:
    obs_ts = obs or datetime(2026, 11, 1, 16, 10, tzinfo=CAIRO)
    p = NumericFactProposal(
        fact_id=fact_id,
        issuer_id=issuer_id,
        security_id=security_id,
        metric_name="net_income",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        raw_numeric_value=raw_value,
        sign=1,
        extraction_method=ExtractionMethod.OCR_PROPOSAL,
        source_anchor=_anchor(f"doc_{fact_id}", rev, raw_text, obs_ts),
        second_check=second_check,
        arithmetic_checks=[
            ArithmeticCrossCheck(
                relation_name="ebt_minus_tax_equals_ni",
                expected_value=raw_value,
                actual_value=raw_value,
                passed=True,
            )
        ],
        revision_number=rev,
        supersedes_fact_id=supersedes,
    )
    bench = SourceQuoteBenchmark(
        issuer_id=issuer_id,
        security_id=security_id,
        metric_name="net_income",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 9, 30),
        fiscal_period_label="2026Q3",
        reporting_basis=ReportingBasis.CONSOLIDATED,
        currency="EGP",
        unit_multiplier=1_000_000,
        expected_signed_value=raw_value,
        raw_cell_text=raw_text,
    )
    return p, bench


def test_store_persistence_restatement_quarantine_and_origin_isolation(tmp_path: Path) -> None:
    st_real = load_settings(home=tmp_path / "real_home", mode="real")
    s = Store.open(st_real.db_path)
    try:
        # 1. Stage a REAL OCR proposal without second check -> stays CANDIDATE
        p1, b1 = _prop(
            "fact_real_comi_2026q3_v1",
            security_id="sec_comi",
            issuer_id="iss_comi",
            raw_value=500.0,
            raw_text="500.0",
            obs=datetime(2026, 11, 1, 16, 10, tzinfo=CAIRO),
        )
        save_proposal(
            s,
            p1,
            benchmark=b1,
            origin=C.Origin.REAL,
            recorded_at=datetime(2026, 11, 1, 16, 12, tzinfo=timezone.utc),
        )
        # Also stage a DEMO proposal in the same DB to assert strict origin filtering
        pd_prop, pd_bench = _prop(
            "fact_demo_leaked_v1",
            security_id="DEMO-FXA",
            issuer_id="iss_demo",
            raw_value=999.0,
            raw_text="999.0",
        )
        save_proposal(
            s,
            pd_prop,
            benchmark=pd_bench,
            origin=C.Origin.DEMO,
            recorded_at=datetime(2026, 11, 1, 16, 15, tzinfo=timezone.utc),
        )

        real_props = list_proposals(s, origins={C.Origin.REAL, C.Origin.MANUAL})
        assert [r.fact_id for r in real_props] == ["fact_real_comi_2026q3_v1"]
        assert real_props[0].status == FactStatus.CANDIDATE

        # Cross-origin verification must refuse DEMO proposal from REAL origins
        with pytest.raises(ValueError, match="origin"):
            verify_and_store_fact(
                s,
                fact_id="fact_demo_leaked_v1",
                checker_id="reviewer_1",
                verified_value=999.0,
                verified_currency="EGP",
                verified_unit_multiplier=1_000_000,
                verified_sign=1,
                verified_period_end=date(2026, 9, 30),
                verified_reporting_basis=ReportingBasis.CONSOLIDATED,
                checked_at=datetime(2026, 11, 1, 17, 0, tzinfo=timezone.utc),
                allowed_origins={C.Origin.REAL, C.Origin.MANUAL},
            )

        # Bad second check (scale mismatch) rejects & opens quarantine row without confirming
        bad_dec = verify_and_store_fact(
            s,
            fact_id="fact_real_comi_2026q3_v1",
            checker_id="reviewer_1",
            verified_value=500.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000,
            verified_sign=1,
            verified_period_end=date(2026, 9, 30),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 11, 1, 17, 5, tzinfo=timezone.utc),
            allowed_origins={C.Origin.REAL, C.Origin.MANUAL},
        )
        assert bad_dec.status == FactStatus.REJECTED
        assert any("SECOND_CHECK" in r for r in bad_dec.reasons)
        assert list_confirmed_facts(s, origins={C.Origin.REAL, C.Origin.MANUAL}) == []
        assert len(s.quarantined(unresolved_only=True)) == 1

        # Matching second check confirms v1
        ok1 = verify_and_store_fact(
            s,
            fact_id="fact_real_comi_2026q3_v1",
            checker_id="reviewer_1",
            verified_value=500.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000_000,
            verified_sign=1,
            verified_period_end=date(2026, 9, 30),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 11, 1, 17, 10, tzinfo=timezone.utc),
            allowed_origins={C.Origin.REAL, C.Origin.MANUAL},
        )
        assert ok1.status == FactStatus.CONFIRMED and ok1.confirmed_fact is not None

        # Versioned restatement v2 at Nov 3 preserves PIT replay
        p2, b2 = _prop(
            "fact_real_comi_2026q3_v2",
            security_id="sec_comi",
            issuer_id="iss_comi",
            raw_value=540.0,
            raw_text="540.0",
            obs=datetime(2026, 11, 3, 10, 0, tzinfo=CAIRO),
            rev=2,
            supersedes="fact_real_comi_2026q3_v1",
        )
        save_proposal(
            s,
            p2,
            benchmark=b2,
            origin=C.Origin.REAL,
            recorded_at=datetime(2026, 11, 3, 8, 5, tzinfo=timezone.utc),
        )
        ok2 = verify_and_store_fact(
            s,
            fact_id="fact_real_comi_2026q3_v2",
            checker_id="reviewer_2",
            verified_value=540.0,
            verified_currency="EGP",
            verified_unit_multiplier=1_000_000,
            verified_sign=1,
            verified_period_end=date(2026, 9, 30),
            verified_reporting_basis=ReportingBasis.CONSOLIDATED,
            checked_at=datetime(2026, 11, 3, 8, 20, tzinfo=timezone.utc),
            allowed_origins={C.Origin.REAL, C.Origin.MANUAL},
        )
        assert ok2.status == FactStatus.CONFIRMED

        pit_nov2 = list_confirmed_facts(
            s,
            origins={C.Origin.REAL, C.Origin.MANUAL},
            cutoff_ts=datetime(2026, 11, 2, 12, 0, tzinfo=CAIRO),
        )
        assert [r.fact.fact_id for r in pit_nov2] == ["fact_real_comi_2026q3_v1"]

        pit_nov4 = list_confirmed_facts(
            s,
            origins={C.Origin.REAL, C.Origin.MANUAL},
            cutoff_ts=datetime(2026, 11, 4, 12, 0, tzinfo=CAIRO),
        )
        assert [r.fact.fact_id for r in pit_nov4] == ["fact_real_comi_2026q3_v2"]
        assert len(list_fact_events(s, origins={C.Origin.REAL, C.Origin.MANUAL})) >= 3
    finally:
        s.close()

    # ReadService filters excluded DEMO origin in REAL mode
    out = ReadService(st_real).numeric_facts()
    assert out.data.excluded_other_origin == 1
    assert [f.fact_id for f in out.data.confirmed] == ["fact_real_comi_2026q3_v2"]


def test_demo_seeding_and_http_api_verify_workflow(tmp_path: Path) -> None:
    assert "numeric-fact-verify" in WRITE_ACTIONS
    st = load_settings(home=tmp_path / "demo_home", mode="demo")
    demo.build(st, fresh=True).close()

    port = 8799
    origin = f"http://127.0.0.1:{port}"
    client = TestClient(create_app(st, port=port, token="tok-t092"), base_url=origin)

    r_get = client.get("/api/v1/research/numeric-facts")
    assert r_get.status_code == 200, r_get.text
    d = r_get.json()["data"]
    assert d["excluded_other_origin"] == 0
    assert any(c["fact_id"] == "fact_demo_fxa_2026q3_ni_v2" for c in d["confirmed"])
    pending = [p for p in d["proposals"] if p["status"] == "CANDIDATE"]
    assert len(pending) >= 1
    cand = pending[0]

    # Action endpoint refuses wrong verified value and records rejection without confirming
    r_bad = client.post(
        "/api/v1/actions/numeric-fact-verify",
        headers={"origin": origin, "x-egx-session": "tok-t092"},
        json={
            "fact_id": cand["fact_id"],
            "checker_id": "owner_e2e",
            "verified_value": cand["raw_numeric_value"] + 100.0,
            "verified_currency": cand["currency"],
            "verified_unit_multiplier": cand["unit_multiplier"],
            "verified_sign": cand["sign"],
            "verified_period_end": cand["period_end"],
            "verified_reporting_basis": cand["reporting_basis"],
            "confirmed": True,
        },
    )
    assert r_bad.status_code == 200 and r_bad.json()["data"]["ok"] is False

    # Confirming with matching benchmark promotes proposal to CONFIRMED
    r_ok = client.post(
        "/api/v1/actions/numeric-fact-verify",
        headers={"origin": origin, "x-egx-session": "tok-t092"},
        json={
            "fact_id": cand["fact_id"],
            "checker_id": "owner_e2e",
            "verified_value": cand["raw_numeric_value"],
            "verified_currency": cand["currency"],
            "verified_unit_multiplier": cand["unit_multiplier"],
            "verified_sign": cand["sign"],
            "verified_period_end": cand["period_end"],
            "verified_reporting_basis": cand["reporting_basis"],
            "confirmed": True,
        },
    )
    assert r_ok.status_code == 200 and r_ok.json()["data"]["ok"] is True

    # Retry with identical values is idempotent
    r_dup = client.post(
        "/api/v1/actions/numeric-fact-verify",
        headers={"origin": origin, "x-egx-session": "tok-t092"},
        json={
            "fact_id": cand["fact_id"],
            "checker_id": "owner_e2e",
            "verified_value": cand["raw_numeric_value"],
            "verified_currency": cand["currency"],
            "verified_unit_multiplier": cand["unit_multiplier"],
            "verified_sign": cand["sign"],
            "verified_period_end": cand["period_end"],
            "verified_reporting_basis": cand["reporting_basis"],
            "confirmed": True,
        },
    )
    assert r_dup.status_code == 200 and r_dup.json()["data"]["ok"] is True

    r_after = client.get("/api/v1/research/numeric-facts").json()["data"]
    assert any(c["fact_id"] == cand["fact_id"] for c in r_after["confirmed"])

    # Direct UI helper sanity
    ok_direct, msg_direct = actions.submit_numeric_fact_verification(
        st.db_path,
        fact_id=cand["fact_id"],
        checker_id="owner_e2e",
        verified_value=cand["raw_numeric_value"],
        verified_currency=cand["currency"],
        verified_unit_multiplier=cand["unit_multiplier"],
        verified_sign=cand["sign"],
        verified_period_end=date.fromisoformat(cand["period_end"]),
        verified_reporting_basis=ReportingBasis(cand["reporting_basis"]),
        confirmed=False,
    )
    assert ok_direct is False and "confirm" in msg_direct.lower()
