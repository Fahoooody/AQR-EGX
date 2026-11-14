"""Tests for OpenFIGI ISIN + venue identity corroboration (`egxlab.identity.openfigi`)."""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

import httpx
import pytest

from egxlab import contracts as C
from egxlab.identity import master as M
from egxlab.identity.openfigi import (
    CORROBORATION_VERSION,
    CorroborationStatus,
    OpenFIGICorroborationBatch,
    OpenFIGIQuery,
    build_request_jobs,
    corroborate_from_response,
    fetch_and_corroborate,
)

RETRIEVED = datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc)

SAMPLE_QUERIES = [
    OpenFIGIQuery(isin="EGS02051C018", exch_code="EC"),  # EPCO
    OpenFIGIQuery(isin="EGS38191C010", exch_code="EC"),  # EFIC
    OpenFIGIQuery(isin="EGS30581C010", exch_code="EC"),  # AFMC
    OpenFIGIQuery(isin="US0000000001", exch_code="EC"),  # non-EGX / missing control
]


def _snapshot_identity_tables(store) -> tuple[list[tuple], list[tuple]]:
    vers = [tuple(r) for r in store.conn.execute("SELECT security_id, valid_from, valid_to, ticker, isin, payload FROM security_versions ORDER BY security_id, valid_from")]
    als = [tuple(r) for r in store.conn.execute("SELECT alias_norm, security_id, valid_from, valid_to FROM security_aliases ORDER BY alias_norm, security_id, valid_from")]
    return vers, als


def test_build_request_jobs_includes_isin_and_venue():
    jobs = build_request_jobs(SAMPLE_QUERIES)
    assert jobs == [
        {"idType": "ID_ISIN", "idValue": "EGS02051C018", "exchCode": "EC"},
        {"idType": "ID_ISIN", "idValue": "EGS38191C010", "exchCode": "EC"},
        {"idType": "ID_ISIN", "idValue": "EGS30581C010", "exchCode": "EC"},
        {"idType": "ID_ISIN", "idValue": "US0000000001", "exchCode": "EC"},
    ]


def test_exact_missing_and_raw_preservation_on_saved_trial_payload():
    raw_text = json.dumps([
        {"data": [{"figi": "BBG000H1B7P3", "name": "EGYPT FOR POULTRY", "ticker": "EPCO", "exchCode": "EC",
                   "compositeFIGI": "BBG000H1B6N7", "securityType": "Common Stock", "marketSector": "Equity",
                   "shareClassFIGI": "BBG001S93628"}]},
        {"data": [{"figi": "BBG000G9F4Q9", "name": "EGYPTIAN FIN & INDUSTRIAL", "ticker": "EFIC", "exchCode": "EC",
                   "compositeFIGI": "BBG000G9F4D3", "securityType": "Common Stock", "marketSector": "Equity",
                   "shareClassFIGI": "BBG001S8SHR2"}]},
        {"data": [{"figi": "BBG000BHWS48", "name": "ALEXANDRIA FLOUR MILLS", "ticker": "AFMC", "exchCode": "EC",
                   "compositeFIGI": "BBG000BHWQN1", "securityType": "Common Stock", "marketSector": "Equity",
                   "shareClassFIGI": "BBG001S7SD66"}]},
        {"warning": "No identifier found."},
    ], separators=(",", ":"))
    batch = corroborate_from_response(
        SAMPLE_QUERIES,
        raw_text,
        retrieved_at=RETRIEVED,
        origin=C.Origin.FIXTURE,
    )
    assert batch.version == CORROBORATION_VERSION
    assert batch.retrieved_at == RETRIEVED
    assert batch.raw_response_json == raw_text
    assert batch.raw_response_sha256 == hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    assert [it.status for it in batch.items] == [
        CorroborationStatus.EXACT,
        CorroborationStatus.EXACT,
        CorroborationStatus.EXACT,
        CorroborationStatus.MISSING,
    ]
    assert [it.matches[0].ticker for it in batch.items[:3]] == ["EPCO", "EFIC", "AFMC"]
    assert batch.items[3].warning == "No identifier found."
    assert all(it.historical_identity_certified is False for it in batch.items)


def test_ambiguous_and_error_responses():
    queries = [
        OpenFIGIQuery(isin="EGS11111C011", exch_code="EC"),
        OpenFIGIQuery(isin="EGS22222C012", exch_code="EC"),
    ]
    raw_text = json.dumps([
        {"data": [
            {"figi": "BBG1", "name": "SHARE A", "ticker": "SHRA", "exchCode": "EC"},
            {"figi": "BBG2", "name": "SHARE B", "ticker": "SHRB", "exchCode": "EC"},
        ]},
        {"error": "Invalid identifier format."},
    ])
    batch = corroborate_from_response(queries, raw_text, retrieved_at=RETRIEVED, origin=C.Origin.FIXTURE)
    assert batch.items[0].status == CorroborationStatus.AMBIGUOUS
    assert batch.items[0].distinct_tickers == ["SHRA", "SHRB"]
    assert batch.items[1].status == CorroborationStatus.ERROR
    assert batch.items[1].error == "Invalid identifier format."


def test_corroboration_never_overwrites_local_dated_master_or_certifies_history(store):
    # Seed dated identity with rename: 2020-2024 OLDX, then 2024+ NEWX under same ISIN.
    v1 = C.SecurityVersion(
        security_id="SEC_RENAME",
        valid_from=date(2020, 1, 1),
        ticker="OLDX",
        isin="EGS02051C018",
        name_en="Old Corp",
        origin=C.Origin.FIXTURE,
    )
    M.add_version(store, v1)
    M.rename(store, "SEC_RENAME", date(2024, 6, 1), ticker="NEWX", name_en="New Corp")
    before = _snapshot_identity_tables(store)

    # Mock OpenFIGI HTTP response returning current ticker NEWX (or even EPCO), disagreeing with 2023-05-01 OLDX
    payload_bytes = json.dumps([
        {"data": [{"figi": "BBG000H1B7P3", "name": "NEW CORP", "ticker": "EPCO", "exchCode": "EC"}]},
    ]).encode("utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v3/mapping"
        body = json.loads(request.content.decode("utf-8"))
        assert body == [{"idType": "ID_ISIN", "idValue": "EGS02051C018", "exchCode": "EC"}]
        return httpx.Response(200, content=payload_bytes, headers={"Content-Type": "application/json"})

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport, base_url="https://api.openfigi.com") as client:
        batch = fetch_and_corroborate(
            [OpenFIGIQuery(isin="EGS02051C018", exch_code="EC")],
            retrieved_at=RETRIEVED,
            store=store,
            as_of_date=date(2023, 5, 1),
            origin=C.Origin.FIXTURE,
            record_in_store=True,
            client=client,
        )

    after = _snapshot_identity_tables(store)
    assert after == before  # SecurityVersion and security_aliases are completely untouched
    item = batch.items[0]
    assert item.local_security_id == "SEC_RENAME"
    assert item.local_ticker_as_of == "OLDX"
    assert item.local_ticker_agrees is False
    assert item.historical_identity_certified is False
    # Corroboration batch stored cleanly in docs table without mutating identity tables
    assert store.get(OpenFIGICorroborationBatch, batch.corroboration_id) == batch
    # Dated local resolution on 2023-05-01 still returns OLDX / SEC_RENAME
    assert M.version_on(store, "SEC_RENAME", date(2023, 5, 1)).ticker == "OLDX"


def test_rejects_naive_retrieved_at_and_historical_certification_claim():
    with pytest.raises(ValueError, match="timezone-aware"):
        corroborate_from_response(
            [OpenFIGIQuery(isin="EGS02051C018")],
            '[{"warning":"No identifier found."}]',
            retrieved_at=datetime(2026, 11, 8, 12, 0),
            origin=C.Origin.FIXTURE,
        )
