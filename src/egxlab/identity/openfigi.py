"""Optional OpenFIGI ISIN + venue identity corroboration adapter.

Corroborates local ISIN + exchange queries against the OpenFIGI ``/v3/mapping`` API
(or a saved response payload) while preserving the exact raw response JSON, SHA-256 digest,
and retrieval timestamp.

Crucial epistemic boundary: OpenFIGI mapping returns *current* reference metadata as of
``retrieved_at``. A lookup never mutates ``security_versions`` or ``security_aliases``,
never overrides dated local ``SecurityVersion`` records, and never certifies historical
identity or share-class continuity (``historical_identity_certified`` is fixed to ``False``).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Literal, Sequence

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.identity import master

CORROBORATION_VERSION = "openfigi-corroboration/1"
OPENFIGI_MAPPING_URL = "https://api.openfigi.com/v3/mapping"

CORROBORATION_LIMITATIONS: list[str] = [
    "OpenFIGI mapping reflects current reference metadata at retrieved_at, not point-in-time historical state.",
    "This corroboration record never overwrites SecurityVersion or security_aliases rows in the local security master.",
    "Exact current ticker agreement does not certify historical listing, rename, or share-class continuity.",
]


class OpenFIGIError(ValueError):
    pass


class CorroborationStatus(str, Enum):
    EXACT = "EXACT"
    MISSING = "MISSING"
    AMBIGUOUS = "AMBIGUOUS"
    ERROR = "ERROR"


@dataclass(frozen=True)
class OpenFIGIQuery:
    isin: str
    exch_code: str = "EC"


class OpenFIGIMatch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", populate_by_name=True)

    figi: str | None = None
    name: str | None = None
    ticker: str | None = None
    exch_code: str | None = Field(default=None, alias="exchCode")
    composite_figi: str | None = Field(default=None, alias="compositeFIGI")
    share_class_figi: str | None = Field(default=None, alias="shareClassFIGI")
    security_type: str | None = Field(default=None, alias="securityType")
    security_type2: str | None = Field(default=None, alias="securityType2")
    market_sector: str | None = Field(default=None, alias="marketSector")
    security_description: str | None = Field(default=None, alias="securityDescription")


class OpenFIGIItemCorroboration(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", use_enum_values=False)

    isin: str
    exch_code: str
    status: CorroborationStatus
    matches: list[OpenFIGIMatch] = Field(default_factory=list)
    distinct_tickers: list[str] = Field(default_factory=list)
    warning: str | None = None
    error: str | None = None
    as_of_date: date | None = None
    local_security_id: str | None = None
    local_ticker_as_of: str | None = None
    local_ticker_agrees: bool | None = None
    historical_identity_certified: Literal[False] = False


class OpenFIGICorroborationBatch(C.Record):
    corroboration_id: str
    version: str = CORROBORATION_VERSION
    origin: C.Origin = C.Origin.REAL
    retrieved_at: datetime
    queries: list[dict[str, str]]
    raw_response_json: str
    raw_response_sha256: str
    items: list[OpenFIGIItemCorroboration]
    limitations: list[str] = Field(default_factory=lambda: list(CORROBORATION_LIMITATIONS))

    @field_validator("retrieved_at")
    @classmethod
    def _aware_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("retrieved_at must be timezone-aware")
        return value.astimezone(timezone.utc)


def build_request_jobs(queries: Sequence[OpenFIGIQuery]) -> list[dict[str, str]]:
    """Build OpenFIGI ``/v3/mapping`` request payload dictionaries."""
    if not queries:
        raise OpenFIGIError("at least one OpenFIGIQuery is required")
    jobs: list[dict[str, str]] = []
    for q in queries:
        isin = (q.isin or "").strip().upper()
        exch = (q.exch_code or "").strip().upper()
        if not isin or not exch:
            raise OpenFIGIError(f"query requires non-empty isin and exch_code, got {q!r}")
        jobs.append({"idType": "ID_ISIN", "idValue": isin, "exchCode": exch})
    return jobs


def _classify_entry(entry: Any) -> tuple[CorroborationStatus, list[OpenFIGIMatch], list[str], str | None, str | None]:
    if not isinstance(entry, dict):
        return CorroborationStatus.ERROR, [], [], None, f"unexpected OpenFIGI entry type: {type(entry).__name__}"
    if entry.get("error"):
        return CorroborationStatus.ERROR, [], [], str(entry.get("warning")) if entry.get("warning") else None, str(entry["error"])
    data = entry.get("data")
    if isinstance(data, list) and data:
        matches = [OpenFIGIMatch.model_validate(item) for item in data]
        tickers = sorted({m.ticker.strip() for m in matches if m.ticker and m.ticker.strip()})
        share_classes = {m.share_class_figi or m.composite_figi or m.figi for m in matches if (m.share_class_figi or m.composite_figi or m.figi)}
        if len(matches) == 1:
            return CorroborationStatus.EXACT, matches, tickers, None, None
        if len(tickers) > 1 or len(share_classes) > 1:
            return CorroborationStatus.AMBIGUOUS, matches, tickers, str(entry.get("warning")) if entry.get("warning") else None, None
        return CorroborationStatus.EXACT, matches, tickers, None, None
    warning = str(entry.get("warning") or "No identifier found.")
    return CorroborationStatus.MISSING, [], [], warning, None


def corroborate_from_response(
    queries: Sequence[OpenFIGIQuery],
    raw_response: bytes | str,
    *,
    retrieved_at: datetime,
    store: Store | None = None,
    as_of_date: date | None = None,
    origin: C.Origin = C.Origin.REAL,
    record_in_store: bool = False,
) -> OpenFIGICorroborationBatch:
    """Parse an OpenFIGI response payload, compare read-only with ``store``, and preserve raw evidence."""
    if retrieved_at.tzinfo is None:
        raise ValueError("retrieved_at must be timezone-aware")
    jobs = build_request_jobs(queries)
    raw_text = raw_response.decode("utf-8") if isinstance(raw_response, (bytes, bytearray)) else str(raw_response)
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise OpenFIGIError(f"invalid OpenFIGI JSON response: {exc}") from exc
    if not isinstance(parsed, list) or len(parsed) != len(jobs):
        raise OpenFIGIError(f"OpenFIGI response list length must match {len(jobs)} queries")

    raw_sha = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    check_date = as_of_date or retrieved_at.date()
    items: list[OpenFIGIItemCorroboration] = []

    for job, entry in zip(jobs, parsed):
        status, matches, tickers, warning, error = _classify_entry(entry)
        local_sid: str | None = None
        local_ticker: str | None = None
        agrees: bool | None = None
        item_as_of: date | None = check_date if store is not None else None
        if store is not None:
            res = master.resolve(store, job["idValue"], check_date)
            if res.resolved and res.security_id:
                local_sid = res.security_id
                ver = master.version_on(store, res.security_id, check_date)
                local_ticker = ver.ticker if ver else None
                if status == CorroborationStatus.EXACT and local_ticker and len(tickers) == 1:
                    agrees = local_ticker.upper() == tickers[0].upper()

        items.append(
            OpenFIGIItemCorroboration(
                isin=job["idValue"],
                exch_code=job["exchCode"],
                status=status,
                matches=matches,
                distinct_tickers=tickers,
                warning=warning,
                error=error,
                as_of_date=item_as_of,
                local_security_id=local_sid,
                local_ticker_as_of=local_ticker,
                local_ticker_agrees=agrees,
                historical_identity_certified=False,
            )
        )

    utc_retrieved = retrieved_at.astimezone(timezone.utc)
    cid = "ofc_" + content_hash({"v": CORROBORATION_VERSION, "q": jobs, "raw_sha": raw_sha, "at": utc_retrieved.isoformat(), "origin": origin.value})[:24]
    batch = OpenFIGICorroborationBatch(
        corroboration_id=cid,
        origin=origin,
        retrieved_at=utc_retrieved,
        queries=jobs,
        raw_response_json=raw_text,
        raw_response_sha256=raw_sha,
        items=items,
    )
    if record_in_store:
        if store is None:
            raise OpenFIGIError("record_in_store=True requires store")
        with store.tx():
            store.put(batch, id_field="corroboration_id", as_of=as_of_date)
    return batch


def fetch_and_corroborate(
    queries: Sequence[OpenFIGIQuery],
    *,
    retrieved_at: datetime | None = None,
    store: Store | None = None,
    as_of_date: date | None = None,
    origin: C.Origin = C.Origin.REAL,
    record_in_store: bool = False,
    api_key: str | None = None,
    client: httpx.Client | None = None,
    url: str = OPENFIGI_MAPPING_URL,
    timeout: float = 15.0,
) -> OpenFIGICorroborationBatch:
    """Query OpenFIGI ``/v3/mapping`` via an injected or temporary ``httpx.Client`` and corroborate."""
    jobs = build_request_jobs(queries)
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["X-OPENFIGI-APIKEY"] = api_key
    when = retrieved_at or datetime.now(timezone.utc)

    def _post(c: httpx.Client) -> bytes:
        resp = c.post(url, json=jobs, headers=headers)
        resp.raise_for_status()
        return resp.content

    if client is not None:
        raw_bytes = _post(client)
    else:
        with httpx.Client(timeout=timeout) as owned:
            raw_bytes = _post(owned)

    return corroborate_from_response(
        queries,
        raw_bytes,
        retrieved_at=when,
        store=store,
        as_of_date=as_of_date,
        origin=origin,
        record_in_store=record_in_store,
    )


__all__ = [
    "CORROBORATION_LIMITATIONS",
    "CORROBORATION_VERSION",
    "CorroborationStatus",
    "OPENFIGI_MAPPING_URL",
    "OpenFIGICorroborationBatch",
    "OpenFIGIError",
    "OpenFIGIItemCorroboration",
    "OpenFIGIMatch",
    "OpenFIGIQuery",
    "build_request_jobs",
    "corroborate_from_response",
    "fetch_and_corroborate",
]
