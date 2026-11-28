"""Optional GLEIF LEI corroboration adapter for Egyptian issuers.

Corroborates entity legal names or LEIs against the public GLEIF ``/api/v1/lei-records`` API
while preserving raw JSON bytes' SHA-256 digest and retrieval time. Mirrors ``openfigi.py``:
entity corroboration never mutates ``security_versions``, never identifies a traded security on
its own, and never certifies historical continuity (``historical_identity_certified=False``).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from egxlab import contracts as C
from egxlab.identity.openfigi import CorroborationStatus

GLEIF_CORROBORATION_VERSION = "gleif-corroboration/1"
GLEIF_API_URL = "https://api.gleif.org/api/v1/lei-records"
MAX_RESPONSE_BYTES = 5_000_000

GLEIF_LIMITATIONS: list[str] = [
    "GLEIF identifies legal entities (LEIs), not traded equity securities or ISIN share classes.",
    "Name matching is ambiguous without independent issuer verification.",
    "This corroboration never mutates SecurityVersion or certifies historical identity continuity.",
]


class GLEIFError(ValueError):
    pass


@dataclass(frozen=True)
class GLEIFQuery:
    legal_name: str | None = None
    lei: str | None = None
    country: str = "EG"

    def to_params(self) -> dict[str, str]:
        lei_clean = (self.lei or "").strip().upper()
        name_clean = (self.legal_name or "").strip()
        if lei_clean:
            return {"filter[lei]": lei_clean}
        if not name_clean:
            raise GLEIFError("GLEIFQuery requires either non-empty lei or legal_name")
        params = {"filter[entity.legalName]": name_clean}
        country_clean = (self.country or "").strip().upper()
        if country_clean:
            params["filter[entity.legalAddress.country]"] = country_clean
        return params


class GLEIFMatch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    lei: str
    legal_name: str | None = None
    jurisdiction: str | None = None
    entity_status: str | None = None
    registration_status: str | None = None
    headquarters_country: str | None = None
    bic_codes: list[str] = Field(default_factory=list)


class GLEIFItemCorroboration(C.Record):
    corroboration_id: str
    version: str = GLEIF_CORROBORATION_VERSION
    origin: C.Origin = C.Origin.REAL
    retrieved_at: datetime
    query: dict[str, str]
    status: CorroborationStatus
    matches: list[GLEIFMatch] = Field(default_factory=list)
    raw_response_sha256: str
    warning: str | None = None
    error: str | None = None
    historical_identity_certified: Literal[False] = False
    limitations: list[str] = Field(default_factory=lambda: list(GLEIF_LIMITATIONS))

    @field_validator("retrieved_at")
    @classmethod
    def _aware_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("retrieved_at must be timezone-aware")
        return value.astimezone(timezone.utc)


def _extract_match(entry: Any) -> GLEIFMatch | None:
    if not isinstance(entry, dict):
        return None
    attrs = entry.get("attributes") if isinstance(entry.get("attributes"), dict) else {}
    entity = attrs.get("entity") if isinstance(attrs.get("entity"), dict) else {}
    reg = attrs.get("registration") if isinstance(attrs.get("registration"), dict) else {}
    legal = entity.get("legalName") if isinstance(entity.get("legalName"), dict) else {}
    hq = entity.get("headquartersAddress") if isinstance(entity.get("headquartersAddress"), dict) else {}
    lei = entry.get("id") or attrs.get("lei")
    if not isinstance(lei, str) or not lei.strip():
        return None
    bics = attrs.get("bic")
    bic_list = [str(b) for b in bics if isinstance(b, str)] if isinstance(bics, list) else []
    return GLEIFMatch(
        lei=lei.strip().upper(),
        legal_name=legal.get("name") if isinstance(legal.get("name"), str) else None,
        jurisdiction=entity.get("jurisdiction") if isinstance(entity.get("jurisdiction"), str) else None,
        entity_status=entity.get("status") if isinstance(entity.get("status"), str) else None,
        registration_status=reg.get("status") if isinstance(reg.get("status"), str) else None,
        headquarters_country=hq.get("country") if isinstance(hq.get("country"), str) else None,
        bic_codes=bic_list,
    )


def parse_gleif_response(
    raw_response: bytes | str,
    *,
    query: GLEIFQuery,
    retrieved_at: datetime,
    origin: C.Origin = C.Origin.REAL,
) -> GLEIFItemCorroboration:
    """Parse a GLEIF ``/api/v1/lei-records`` response without mutating local master identity."""
    if retrieved_at.tzinfo is None:
        raise ValueError("retrieved_at must be timezone-aware")
    params = query.to_params()
    raw_bytes = raw_response if isinstance(raw_response, (bytes, bytearray)) else str(raw_response).encode("utf-8")
    raw_sha = hashlib.sha256(raw_bytes).hexdigest()
    utc_retrieved = retrieved_at.astimezone(timezone.utc)

    try:
        parsed = json.loads(raw_bytes.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise GLEIFError(f"invalid GLEIF JSON response: {exc}") from exc
    if not isinstance(parsed, dict):
        raise GLEIFError("GLEIF response must be a JSON object")

    errors = parsed.get("errors")
    if isinstance(errors, list) and errors:
        status = CorroborationStatus.ERROR
        matches: list[GLEIFMatch] = []
        warning = None
        err_msg = str(errors[0].get("detail") or errors[0].get("title") or "GLEIF error") if isinstance(errors[0], dict) else str(errors[0])
    else:
        data = parsed.get("data")
        if not isinstance(data, list):
            raise GLEIFError("GLEIF response missing data array")
        matches = [m for m in (_extract_match(item) for item in data) if m is not None]
        err_msg = None
        if not matches:
            status = CorroborationStatus.MISSING
            warning = "No matching LEI records returned by GLEIF."
        elif len(matches) == 1:
            status = CorroborationStatus.EXACT
            warning = None
        else:
            status = CorroborationStatus.AMBIGUOUS
            warning = f"Returned {len(matches)} candidate LEI records; manual issuer verification required."

    cid = "gleif_" + C.content_hash(
        {"v": GLEIF_CORROBORATION_VERSION, "q": params, "sha": raw_sha, "at": utc_retrieved.isoformat(), "o": origin.value}
    )[:24]
    return GLEIFItemCorroboration(
        corroboration_id=cid,
        origin=origin,
        retrieved_at=utc_retrieved,
        query=params,
        status=status,
        matches=matches,
        raw_response_sha256=raw_sha,
        warning=warning,
        error=err_msg,
        historical_identity_certified=False,
    )


def fetch_gleif(
    query: GLEIFQuery,
    *,
    retrieved_at: datetime | None = None,
    origin: C.Origin = C.Origin.REAL,
    client: httpx.Client | None = None,
    url: str = GLEIF_API_URL,
    timeout: float = 15.0,
) -> GLEIFItemCorroboration:
    """Query the public GLEIF LEI records endpoint via an injected or temporary ``httpx.Client``."""
    params = query.to_params()
    when = retrieved_at or datetime.now(timezone.utc)
    if when.tzinfo is None:
        raise ValueError("retrieved_at must be timezone-aware")

    def _get(c: httpx.Client) -> bytes:
        resp = c.get(url, params=params, headers={"Accept": "application/vnd.api+json"})
        resp.raise_for_status()
        raw = resp.content
        if len(raw) > MAX_RESPONSE_BYTES:
            raise GLEIFError(f"GLEIF response exceeded {MAX_RESPONSE_BYTES} bytes")
        return raw

    if client is not None:
        raw_bytes = _get(client)
    else:
        with httpx.Client(timeout=timeout) as owned:
            raw_bytes = _get(owned)

    return parse_gleif_response(raw_bytes, query=query, retrieved_at=when, origin=origin)


__all__ = [
    "GLEIF_API_URL",
    "GLEIF_CORROBORATION_VERSION",
    "GLEIF_LIMITATIONS",
    "GLEIFError",
    "GLEIFItemCorroboration",
    "GLEIFMatch",
    "GLEIFQuery",
    "fetch_gleif",
    "parse_gleif_response",
]
