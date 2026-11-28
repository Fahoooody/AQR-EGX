"""Stdlib-only Egypt macroeconomic, FX, and reserve collector with append-only storage.

Collects research-only macro series from public, unauthenticated free sources:
1. World Bank API v2 (CPI inflation, GDP, GDP growth, FX reserves, official LCU/USD)
2. IMF DataMapper API v1 (real GDP growth, CPI inflation, current account, gross debt)
3. Public CBE FX daily reference mirror (explicitly tagged as an unverified mirror)

Every observation preserves ``Decimal`` precision, ``recorded_at_utc``, ``raw_sha256``,
and leaves ``available_at_utc=None`` rather than fabricating a point-in-time release clock.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Callable, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ADMISSION = "RESEARCH_ONLY"
PRODUCTION_ELIGIBLE = False
MAX_RESPONSE_BYTES = 5_000_000
ALLOWED_MACRO_HOSTS = frozenset({"api.worldbank.org", "www.imf.org", "raw.githubusercontent.com", "open.er-api.com"})
_INDICATOR_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

WORLD_BANK_DEFAULT_INDICATORS: tuple[str, ...] = (
    "FP.CPI.TOTL.ZG",
    "NY.GDP.MKTP.CD",
    "NY.GDP.MKTP.KD.ZG",
    "FI.RES.TOTL.CD",
    "PA.NUS.FCRF",
    "FR.INR.LEND",
    "FR.INR.DPST",
    "FR.INR.RINR",
)
IMF_DEFAULT_INDICATORS: tuple[str, ...] = (
    "NGDP_RPCH",
    "PCPIPCH",
    "BCA_NGDPD",
    "GGXWDG_NGDP",
)
OPEN_ER_API_URL = "https://open.er-api.com/v6/latest/USD"
CBE_MIRROR_URL = (
    "https://raw.githubusercontent.com/AllRates-Today/central-bank-exchange-rates/main/data/cbe/latest.json"
)
CBE_DEFAULT_CURRENCIES: tuple[str, ...] = ("USD", "EUR", "GBP", "SAR", "AED", "KWD")
USER_AGENT = "AQR-EGX-Research-Macro/1.0"


class MacroFetchError(RuntimeError):
    """Raised when a macro source response cannot be fetched or parsed."""

    def __init__(self, message: str, *, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


@dataclass(frozen=True)
class MacroObservation:
    source: str
    source_tier: str
    indicator: str
    indicator_name: str
    country_or_pair: str
    source_period: str
    value: Decimal
    unit: str
    recorded_at_utc: str
    available_at_utc: str | None
    raw_sha256: str
    source_url: str
    admission: str = ADMISSION
    production_eligible: bool = PRODUCTION_ELIGIBLE


def _require_aware_utc(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _to_decimal(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        d = Decimal(text)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    return d


def parse_world_bank_response(
    raw: bytes,
    *,
    indicator: str,
    retrieved_at: datetime,
    source_url: str,
) -> list[MacroObservation]:
    """Parse a World Bank v2 JSON response into immutable ``MacroObservation`` rows."""
    recorded = _require_aware_utc(retrieved_at)
    digest = sha256(raw).hexdigest()
    try:
        payload = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise MacroFetchError(f"invalid World Bank JSON: {exc}") from exc
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise MacroFetchError("World Bank response must be a 2-element JSON array")

    observations: list[MacroObservation] = []
    for row in payload[1]:
        if not isinstance(row, dict):
            continue
        val = _to_decimal(row.get("value"))
        period = str(row.get("date") or "").strip()
        if val is None or not period:
            continue
        ind_obj = row.get("indicator") if isinstance(row.get("indicator"), dict) else {}
        country_obj = row.get("country") if isinstance(row.get("country"), dict) else {}
        ind_id = str(ind_obj.get("id") or indicator)
        ind_name = str(ind_obj.get("value") or ind_id)
        country_code = str(row.get("countryiso3code") or country_obj.get("id") or "EGY")
        observations.append(
            MacroObservation(
                source="WORLD_BANK_V2",
                source_tier="OFFICIAL_MULTILATERAL_API",
                indicator=ind_id,
                indicator_name=ind_name,
                country_or_pair=country_code,
                source_period=period,
                value=val,
                unit=str(row.get("unit") or ""),
                recorded_at_utc=recorded,
                available_at_utc=None,
                raw_sha256=digest,
                source_url=source_url,
            )
        )
    return observations


def parse_imf_response(
    raw: bytes,
    *,
    indicator: str,
    retrieved_at: datetime,
    source_url: str,
    country: str = "EGY",
) -> list[MacroObservation]:
    """Parse an IMF DataMapper v1 JSON response into immutable ``MacroObservation`` rows."""
    recorded = _require_aware_utc(retrieved_at)
    digest = sha256(raw).hexdigest()
    try:
        payload = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise MacroFetchError(f"invalid IMF JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise MacroFetchError("IMF response must be a JSON object")

    values_root = payload.get("values")
    if not isinstance(values_root, dict):
        raise MacroFetchError("IMF response missing values object")
    ind_map = values_root.get(indicator)
    if ind_map is None:
        return []
    if not isinstance(ind_map, dict):
        raise MacroFetchError("IMF indicator entry must be a JSON object")
    series = ind_map.get(country)
    if series is None:
        return []
    if not isinstance(series, dict):
        raise MacroFetchError("IMF indicator series must map period -> number")

    observations: list[MacroObservation] = []
    for period, raw_val in sorted(series.items()):
        val = _to_decimal(raw_val)
        period_str = str(period).strip()
        if val is None or not period_str:
            continue
        observations.append(
            MacroObservation(
                source="IMF_DATAMAPPER_V1",
                source_tier="OFFICIAL_MULTILATERAL_API",
                indicator=indicator,
                indicator_name=indicator,
                country_or_pair=country,
                source_period=period_str,
                value=val,
                unit="",
                recorded_at_utc=recorded,
                available_at_utc=None,
                raw_sha256=digest,
                source_url=source_url,
            )
        )
    return observations


def parse_cbe_fx_response(
    raw: bytes,
    *,
    retrieved_at: datetime,
    source_url: str = CBE_MIRROR_URL,
    currencies: Sequence[str] = CBE_DEFAULT_CURRENCIES,
) -> list[MacroObservation]:
    """Parse a public CBE FX mirror JSON snapshot into buy/sell/mid ``Decimal`` rows."""
    recorded = _require_aware_utc(retrieved_at)
    digest = sha256(raw).hexdigest()
    try:
        payload = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise MacroFetchError(f"invalid CBE mirror JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise MacroFetchError("CBE mirror payload must be a JSON object")
    if payload.get("error"):
        raise MacroFetchError(f"CBE mirror error: {payload.get('error')} ({payload.get('code') or 'unknown'})")

    source_date = str(
        payload.get("date")
        or payload.get("rate_date")
        or payload.get("updated_at")
        or payload.get("last_updated")
        or payload.get("timestamp")
        or ""
    ).strip()
    if not source_date:
        source_date = "UNKNOWN"

    if "rates" in payload:
        rates_obj = payload["rates"]
        if not isinstance(rates_obj, dict):
            raise MacroFetchError("CBE mirror rates field must be a JSON object")
    else:
        rates_obj = payload

    wanted = {c.upper() for c in currencies}
    observations: list[MacroObservation] = []
    for code, entry in sorted(rates_obj.items()):
        ccy = str(code).upper().strip()
        if ccy not in wanted:
            continue
        if isinstance(entry, dict):
            buy_raw = entry.get("buy") if entry.get("buy") is not None else entry.get("bid")
            sell_raw = entry.get("sell") if entry.get("sell") is not None else entry.get("ask")
            mid_raw = entry.get("mid") if entry.get("mid") is not None else entry.get("rate")
            buy = _to_decimal(buy_raw)
            sell = _to_decimal(sell_raw)
            mid = _to_decimal(mid_raw)
            if mid is None and buy is not None and sell is not None:
                mid = (buy + sell) / Decimal("2")
            parts = (("BUY", buy), ("SELL", sell), ("MID", mid))
        else:
            parts = (("RATE", _to_decimal(entry)),)
        for kind, val in parts:
            if val is None:
                continue
            if val <= 0:
                raise MacroFetchError(f"non-positive CBE FX rate for {ccy} {kind}: {val}")
            observations.append(
                MacroObservation(
                    source="CBE_FX_MIRROR",
                    source_tier="PUBLIC_MIRROR_OF_CBE_UNVERIFIED_PRIMARY",
                    indicator=f"EGP_{ccy}_{kind}",
                    indicator_name=f"CBE {ccy}/EGP {kind.title()} Reference",
                    country_or_pair=f"{ccy}/EGP",
                    source_period=source_date,
                    value=val,
                    unit="EGP",
                    recorded_at_utc=recorded,
                    available_at_utc=None,
                    raw_sha256=digest,
                    source_url=source_url,
                )
            )
    return observations


def parse_open_er_api_response(
    raw: bytes,
    *,
    retrieved_at: datetime,
    source_url: str = OPEN_ER_API_URL,
    currencies: Sequence[str] = CBE_DEFAULT_CURRENCIES,
) -> list[MacroObservation]:
    """Parse ``open.er-api.com/v6/latest/USD`` into ``EGP/{CCY}`` ``Decimal`` cross-rates."""
    recorded = _require_aware_utc(retrieved_at)
    digest = sha256(raw).hexdigest()
    try:
        payload = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise MacroFetchError(f"invalid open.er-api JSON: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("result") != "success":
        raise MacroFetchError("open.er-api response did not report result=success")
    rates = payload.get("rates")
    if not isinstance(rates, dict):
        raise MacroFetchError("open.er-api response missing rates object")
    egp_per_usd = _to_decimal(rates.get("EGP"))
    if egp_per_usd is None or egp_per_usd <= 0:
        raise MacroFetchError("open.er-api response missing positive EGP rate")

    source_date = str(payload.get("time_last_update_utc") or "").strip() or "UNKNOWN"
    wanted = [c.upper().strip() for c in currencies]
    observations: list[MacroObservation] = []
    for ccy in wanted:
        if ccy == "USD":
            val = egp_per_usd.quantize(Decimal("0.000001"))
        else:
            ccy_per_usd = _to_decimal(rates.get(ccy))
            if ccy_per_usd is None or ccy_per_usd <= 0:
                continue
            val = (egp_per_usd / ccy_per_usd).quantize(Decimal("0.000001"))
        observations.append(
            MacroObservation(
                source="OPEN_ER_API_V6",
                source_tier="PUBLIC_FX_AGGREGATOR_UNVERIFIED_PRIMARY",
                indicator=f"EGP_{ccy}_MID",
                indicator_name=f"Open ER-API {ccy}/EGP Indicative Cross",
                country_or_pair=f"{ccy}/EGP",
                source_period=source_date,
                value=val,
                unit="EGP",
                recorded_at_utc=recorded,
                available_at_utc=None,
                raw_sha256=digest,
                source_url=source_url,
            )
        )
    return observations


_SCHEMA = """
CREATE TABLE IF NOT EXISTS macro_fetches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_url TEXT NOT NULL,
    recorded_at_utc TEXT NOT NULL,
    http_status INTEGER,
    raw_sha256 TEXT,
    bytes INTEGER,
    observation_count INTEGER NOT NULL,
    error TEXT
);
CREATE TABLE IF NOT EXISTS macro_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_tier TEXT NOT NULL,
    indicator TEXT NOT NULL,
    indicator_name TEXT NOT NULL,
    country_or_pair TEXT NOT NULL,
    source_period TEXT NOT NULL,
    value_decimal TEXT NOT NULL,
    unit TEXT NOT NULL,
    recorded_at_utc TEXT NOT NULL,
    available_at_utc TEXT,
    raw_sha256 TEXT NOT NULL,
    source_url TEXT NOT NULL,
    admission TEXT NOT NULL,
    production_eligible INTEGER NOT NULL,
    UNIQUE(source, indicator, country_or_pair, source_period, raw_sha256)
);
"""


class MacroLedger:
    """Append-only SQLite store for Egypt macro, FX, and reserve observations."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript(_SCHEMA)

    def record_fetch(
        self,
        *,
        source: str,
        source_url: str,
        recorded_at: datetime,
        http_status: int | None,
        raw_sha256: str | None,
        byte_count: int | None,
        observations: Sequence[MacroObservation],
        error: str | None = None,
    ) -> int:
        recorded = _require_aware_utc(recorded_at)
        inserted = 0
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                """INSERT INTO macro_fetches(
                    source, source_url, recorded_at_utc, http_status, raw_sha256, bytes, observation_count, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (source, source_url, recorded, http_status, raw_sha256, byte_count, len(observations), error),
            )
            for obs in observations:
                cur = conn.execute(
                    """INSERT OR IGNORE INTO macro_observations(
                        source, source_tier, indicator, indicator_name, country_or_pair,
                        source_period, value_decimal, unit, recorded_at_utc, available_at_utc,
                        raw_sha256, source_url, admission, production_eligible
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        obs.source,
                        obs.source_tier,
                        obs.indicator,
                        obs.indicator_name,
                        obs.country_or_pair,
                        obs.source_period,
                        str(obs.value),
                        obs.unit,
                        obs.recorded_at_utc,
                        obs.available_at_utc,
                        obs.raw_sha256,
                        obs.source_url,
                        obs.admission,
                        1 if obs.production_eligible else 0,
                    ),
                )
                inserted += cur.rowcount
        return inserted


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validate_indicator(code: str) -> str:
    cleaned = (code or "").strip()
    if cleaned in {".", ".."} or not _INDICATOR_RE.fullmatch(cleaned):
        raise ValueError(f"invalid macro indicator code: {code!r}")
    return cleaned


def _default_get(url: str, timeout: float = 20.0) -> tuple[int, bytes]:
    parsed = urlsplit(url)
    if (
        parsed.scheme.lower() != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
        or parsed.hostname not in ALLOWED_MACRO_HOSTS
    ):
        raise MacroFetchError(f"URL host or authority outside macro allowlist: {parsed.hostname}")
    req = Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with build_opener(_NoRedirects()).open(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 200) or 200)
            body = resp.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        with exc:
            raise MacroFetchError(f"HTTP Error {exc.code}: {exc.reason}", http_status=exc.code) from exc
    if status >= 400:
        raise MacroFetchError(f"unexpected HTTP status {status}", http_status=status)
    if len(body) > MAX_RESPONSE_BYTES:
        raise MacroFetchError(f"response exceeded {MAX_RESPONSE_BYTES} bytes")
    return status, body


def collect_egypt_macro(
    out_dir: Path,
    *,
    fetcher: Callable[[str], tuple[int, bytes]] = _default_get,
    wb_indicators: Sequence[str] = WORLD_BANK_DEFAULT_INDICATORS,
    imf_indicators: Sequence[str] = IMF_DEFAULT_INDICATORS,
    include_cbe_mirror: bool = False,
    include_open_er_api: bool = True,
) -> dict[str, Any]:
    """Fetch public World Bank, IMF, and CBE mirror datasets into an append-only ledger."""
    validated_wb = [_validate_indicator(ind) for ind in wb_indicators]
    validated_imf = [_validate_indicator(ind) for ind in imf_indicators]
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger = MacroLedger(out_dir / "egypt_macro.sqlite")
    results: list[dict[str, Any]] = []
    total_inserted = 0
    total_parsed = 0

    def _run_one(source: str, url: str, parser: Callable[[bytes, datetime], list[MacroObservation]]) -> None:
        nonlocal total_inserted, total_parsed
        now = datetime.now(timezone.utc)
        try:
            status, raw = fetcher(url)
            if status >= 400:
                raise MacroFetchError(f"HTTP status {status}", http_status=status)
            digest = sha256(raw).hexdigest()
            obs = parser(raw, now)
            inserted = ledger.record_fetch(
                source=source,
                source_url=url,
                recorded_at=now,
                http_status=status,
                raw_sha256=digest,
                byte_count=len(raw),
                observations=obs,
            )
            total_parsed += len(obs)
            total_inserted += inserted
            results.append(
                {
                    "source": source,
                    "url": url,
                    "status": "OK",
                    "http_status": status,
                    "raw_sha256": digest,
                    "parsed": len(obs),
                    "inserted": inserted,
                }
            )
        except (HTTPError, URLError, HTTPException, OSError, MacroFetchError, ValueError) as exc:
            err = f"{type(exc).__name__}: {exc}"
            http_status = getattr(exc, "http_status", None)
            if http_status is None:
                http_status = getattr(exc, "code", None)
            ledger.record_fetch(
                source=source,
                source_url=url,
                recorded_at=now,
                http_status=http_status,
                raw_sha256=None,
                byte_count=None,
                observations=(),
                error=err,
            )
            results.append({"source": source, "url": url, "status": "ERROR", "http_status": http_status, "error": err})

    for ind in validated_wb:
        url = f"https://api.worldbank.org/v2/country/EGY/indicator/{ind}?format=json&per_page=100"
        _run_one(
            "WORLD_BANK_V2",
            url,
            lambda raw, dt, i=ind, u=url: parse_world_bank_response(raw, indicator=i, retrieved_at=dt, source_url=u),
        )

    for ind in validated_imf:
        url = f"https://www.imf.org/external/datamapper/api/v1/{ind}/EGY"
        _run_one(
            "IMF_DATAMAPPER_V1",
            url,
            lambda raw, dt, i=ind, u=url: parse_imf_response(raw, indicator=i, retrieved_at=dt, source_url=u),
        )

    if include_open_er_api:
        _run_one(
            "OPEN_ER_API_V6",
            OPEN_ER_API_URL,
            lambda raw, dt: parse_open_er_api_response(raw, retrieved_at=dt, source_url=OPEN_ER_API_URL),
        )

    if include_cbe_mirror:
        _run_one(
            "CBE_FX_MIRROR",
            CBE_MIRROR_URL,
            lambda raw, dt: parse_cbe_fx_response(raw, retrieved_at=dt, source_url=CBE_MIRROR_URL),
        )

    summary = {
        "admission": ADMISSION,
        "production_eligible": PRODUCTION_ELIGIBLE,
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "ledger": str(ledger.path),
        "total_parsed": total_parsed,
        "total_inserted": total_inserted,
        "fetches": results,
    }
    (out_dir / "latest_macro_run.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--include-cbe", action="store_true", help="opt in to CBE FX mirror fetch")
    parser.add_argument("--skip-open-er", action="store_true", help="skip open.er-api.com FX fetch")
    args = parser.parse_args(argv)
    summary = collect_egypt_macro(
        args.out,
        include_cbe_mirror=args.include_cbe,
        include_open_er_api=not args.skip_open_er,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "ADMISSION",
    "ALLOWED_MACRO_HOSTS",
    "CBE_DEFAULT_CURRENCIES",
    "CBE_MIRROR_URL",
    "IMF_DEFAULT_INDICATORS",
    "MacroFetchError",
    "MacroLedger",
    "MacroObservation",
    "OPEN_ER_API_URL",
    "PRODUCTION_ELIGIBLE",
    "WORLD_BANK_DEFAULT_INDICATORS",
    "collect_egypt_macro",
    "parse_cbe_fx_response",
    "parse_imf_response",
    "parse_open_er_api_response",
    "parse_world_bank_response",
]
