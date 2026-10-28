"""Instrument classification: one table, two implementations, no disagreement.

The collector writes ``instrument_kind`` onto every retained row; the application re-reads the same rows from the raw pages
and classifies them again. If the two disagree, the same security changes identity depending on which path served it — a
subscription right enters an equity view, a fund certificate is counted as a share, or a brokerage company named "…Bonds
Brok." becomes a bond.

The cases live in ``tests/fixtures/instrument_kind_cases.json``. The collector package carries a byte-identical copy; the
live check here fails if the two drift. The fixture is byte-exact: ``.gitattributes`` marks it ``-text`` so no checkout
converts its line endings, and a default test pins its SHA-256.

Live check (``--live-data`` only, read only): ``LIVE_COLLECTOR_COPY`` below is the one external path this module declares.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from egxlab.staging import market_watch as MW

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "instrument_kind_cases.json"
LIVE_COLLECTOR_COPY = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/aqr_market_data_foundation_20261025/"
                           "collector_candidate/fixtures/instrument_kind_cases.json")
# Provenance of the pin: the committed blob HEAD:tests/fixtures/instrument_kind_cases.json (LF) and the collector copy at
# LIVE_COLLECTOR_COPY both hashed to this value on 2026-10-28 (T-021). Update it only together with the collector copy.
FIXTURE_SHA256 = "acdca821322397dd1ba600588acbb4c63404de6efb1b3ced952366ed459d12c2"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_the_application_classifies_every_case_as_the_shared_table_says(case):
    assert MW.instrument_kind(case["row"]) == case["kind"], case["why"]
    assert MW.instrument_kind_basis(case["row"]) == case["basis"], case["why"]


def test_a_basis_of_default_never_claims_a_source_classification():
    """``DEFAULT_EQUITY`` means nothing in the row said otherwise. If it ever accompanies a non-EQUITY kind, the basis field
    has stopped meaning what it says."""
    for case in CASES:
        kind, basis = MW.instrument_kind(case["row"]), MW.instrument_kind_basis(case["row"])
        if basis == "DEFAULT_EQUITY":
            assert kind == "EQUITY", case["id"]
        if basis == "SOURCE_TYPE_FIELD":
            assert kind in ("BOND", "FUND"), case["id"]


def test_the_named_identities_stay_distinct():
    """The four identities the brief names, as one assertion: shares, rights, bonds and funds are not one bucket."""
    kinds = {c["id"]: MW.instrument_kind(c["row"]) for c in CASES}
    assert kinds["ordinary_share"] == "EQUITY"
    assert kinds["rights_by_lowercase_provider_token"] == "RIGHTS"
    assert kinds["bond_by_source_type"] == "BOND"
    assert kinds["etf_by_name"] == kinds["fund_certificate_by_name"] == "FUND"
    assert kinds["brokerage_company_named_bonds_is_not_a_bond"] == "EQUITY"      # EASB, by name alone


def test_the_shared_table_is_the_exact_bytes_the_collector_copy_was_made_from():
    """The contract is byte identity with the collector's copy. A checkout that converted line endings (CRLF) would change
    these bytes and break that identity without any content change; ``.gitattributes`` forbids the conversion."""
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256


@pytest.mark.live_data
def test_the_collector_copy_of_the_table_is_byte_identical():
    """Live check: reads ``LIVE_COLLECTOR_COPY`` (read only) and requires it to be byte-identical to the fixture."""
    assert LIVE_COLLECTOR_COPY.read_bytes() == FIXTURE.read_bytes(), (
        "the collector's fixture and the application's have drifted; update both from one table")
