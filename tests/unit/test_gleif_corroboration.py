from __future__ import annotations

from datetime import datetime, timezone
import json

import httpx
import pytest

from egxlab import contracts as C
from egxlab.identity.gleif import GLEIFError, GLEIFItemCorroboration, GLEIFQuery, fetch_gleif, parse_gleif_response
from egxlab.identity.openfigi import CorroborationStatus


def _gleif_entry(lei: str, name: str, status: str = "ACTIVE") -> dict:
    return {
        "id": lei,
        "attributes": {
            "lei": lei,
            "entity": {
                "legalName": {"name": name},
                "jurisdiction": "EG",
                "status": status,
                "headquartersAddress": {"country": "EG"},
            },
            "registration": {"status": "ISSUED"},
            "bic": ["CIBEEGCXXXX"],
        },
    }


def test_parse_gleif_exact_ambiguous_missing_and_error_states():
    now = datetime(2026, 11, 28, 13, 0, tzinfo=timezone.utc)
    q = GLEIFQuery(legal_name="Commercial International Bank", country="EG")

    exact_raw = json.dumps({"data": [_gleif_entry("549300ABC12345678901", "Commercial International Bank (Egypt) S.A.E.")]}).encode()
    exact = parse_gleif_response(exact_raw, query=q, retrieved_at=now)
    assert exact.status == CorroborationStatus.EXACT
    assert exact.historical_identity_certified is False
    assert exact.matches[0].lei == "549300ABC12345678901"
    assert exact.matches[0].bic_codes == ["CIBEEGCXXXX"]

    amb_raw = json.dumps({"data": [_gleif_entry("LEI1", "Bank A"), _gleif_entry("LEI2", "Bank B")]}).encode()
    amb = parse_gleif_response(amb_raw, query=q, retrieved_at=now)
    assert amb.status == CorroborationStatus.AMBIGUOUS
    assert amb.historical_identity_certified is False

    miss = parse_gleif_response(json.dumps({"data": []}).encode(), query=q, retrieved_at=now)
    assert miss.status == CorroborationStatus.MISSING

    err = parse_gleif_response(json.dumps({"errors": [{"detail": "Rate limit"}]}).encode(), query=q, retrieved_at=now)
    assert err.status == CorroborationStatus.ERROR
    assert err.error == "Rate limit"


def test_gleif_rejects_naive_datetime_and_empty_query():
    with pytest.raises(GLEIFError):
        GLEIFQuery().to_params()
    with pytest.raises(ValueError):
        parse_gleif_response(b'{"data": []}', query=GLEIFQuery(lei="123"), retrieved_at=datetime(2026, 11, 28))
    assert GLEIFQuery(lei=" 549300abc ").to_params() == {"filter[lei]": "549300ABC"}
    with pytest.raises(GLEIFError):
        parse_gleif_response(b"{bad", query=GLEIFQuery(lei="123"), retrieved_at=datetime(2026, 11, 28, tzinfo=timezone.utc))


def test_gleif_origin_disambiguates_cid_and_fetch_gleif_uses_mock_transport():
    now = datetime(2026, 11, 28, 13, 0, tzinfo=timezone.utc)
    payload = json.dumps({"data": [_gleif_entry("549300ABC12345678901", "CIB")]}).encode()
    real = parse_gleif_response(payload, query=GLEIFQuery(lei="549300ABC12345678901"), retrieved_at=now, origin=C.Origin.REAL)
    fix = parse_gleif_response(payload, query=GLEIFQuery(lei="549300ABC12345678901"), retrieved_at=now, origin=C.Origin.FIXTURE)
    assert real.corroboration_id != fix.corroboration_id

    transport = httpx.MockTransport(lambda req: httpx.Response(200, content=payload))
    with httpx.Client(transport=transport) as client:
        res = fetch_gleif(GLEIFQuery(lei="549300ABC12345678901"), retrieved_at=now, client=client)
    assert isinstance(res, GLEIFItemCorroboration)
    assert res.status == CorroborationStatus.EXACT
    assert res.historical_identity_certified is False
