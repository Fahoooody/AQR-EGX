"""Collect a private, bounded EODHD comparison for unresolved EGX histories."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

from egxlab.market.build import ISIN_SHAPE, latest_snapshot
from egxlab.staging.core import EgxCalendar
if __package__:
    from .eodhd_gap_review import _candidate_rows, compare_case
else:
    from eodhd_gap_review import _candidate_rows, compare_case

CAIRO = ZoneInfo("Africa/Cairo")
FREE_CAP = 20
FIELDS = frozenset(("date", "open", "high", "low", "close", "adjusted_close", "volume"))
ENDPOINT = "https://eodhd.com/api/eod/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _request(path: str, query: dict, token: str) -> tuple[str, bytes | None]:
    params = urlencode({"api_token": token, "fmt": "json", **query})
    request = Request(f"https://eodhd.com/api/{path}?{params}", headers={"Accept": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=8) as response:
            body = response.read(1_000_001)
    except HTTPError as error:
        with error:
            return f"HTTP_{error.code}", None
    except (URLError, TimeoutError, OSError):
        return "CONNECTION_ERROR", None
    if len(body) > 1_000_000:
        return "RESPONSE_TOO_LARGE", None
    return "DATA", body


def fetch(symbol: str, first: date, last: date, token: str) -> tuple[str, bytes | None]:
    status, body = _request(f"eod/{symbol}", {"period": "d", "from": first, "to": last}, token)
    if body is None:
        return status, None
    if len(body) > 1_000_000:
        return "RESPONSE_TOO_LARGE", None
    try:
        rows = json.loads(body, parse_float=Decimal)
        if not isinstance(rows, list) or any(not isinstance(row, dict) or row.keys() - FIELDS for row in rows):
            return "INVALID_RESPONSE", None
        _candidate_rows(rows)
    except (ValueError, TypeError, KeyError):
        return "INVALID_RESPONSE", None
    return ("DATA" if rows else "NO_DATA"), body


@dataclass(frozen=True)
class Usage:
    used: int
    limit: int
    extra: int
    counter_is_current: bool = True

    @property
    def remaining(self) -> int:
        return max(0, min(FREE_CAP, self.limit) - self.used)


def read_usage(token: str, day: date) -> Usage | None:
    _, raw = _request("user", {}, token)
    if raw is None:
        return None
    try:
        # Do not retain or print the account response. It also contains profile fields.
        usage = json.loads(raw)
        values = [usage[key] for key in ("apiRequests", "dailyRateLimit", "extraLimit")]
        if any(not re.fullmatch(r"[0-9]{1,10}", str(value)) for value in values):
            return None
        used, limit, extra = map(int, values)
        counter_day = date.fromisoformat(usage["apiRequestsDate"])
        if counter_day > day or not limit:
            return None
        return Usage(used if counter_day == day else 0, limit, extra, counter_day == day)
    except (ValueError, KeyError, TypeError):
        return None


class DailyQuota:
    def __init__(self, token: str, day: date, usage: Usage, journal: Path):
        self.token = token
        self.day = day
        self.usage = usage
        self.attempted = 0
        self.extra_initial = usage.extra
        self.before = usage.used
        self.journal = journal
        with closing(sqlite3.connect(journal)) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS reservations (
                    id INTEGER PRIMARY KEY, used_before INTEGER NOT NULL, used_after INTEGER
                )
            """)
            previous = db.execute("SELECT used_after FROM reservations ORDER BY id DESC LIMIT 1").fetchone()
        # A crash or a stale provider counter leaves the rest of this UTC day on hold.
        self.held = previous is not None and (
            previous[0] is None or not usage.counter_is_current or usage.used < previous[0]
        )

    @property
    def remaining(self) -> int:
        if self.held:
            return 0
        local_remaining = max(0, min(FREE_CAP, self.usage.limit) - self.before - self.attempted)
        return min(self.usage.remaining, local_remaining)

    def request(self, action):
        if not self.remaining or datetime.now(timezone.utc).date() != self.day:
            return "QUOTA_OR_DAY_BOUNDARY", None
        # This insert must commit before dispatch, even when the provider resets its counter lazily.
        with closing(sqlite3.connect(self.journal)) as db, db:
            row = db.execute("INSERT INTO reservations(used_before) VALUES(?)", (self.usage.used,))
            reservation = row.lastrowid
        self.attempted += 1
        status, raw = action()
        current = read_usage(self.token, self.day)
        if (current is None or not current.counter_is_current or current.extra != self.extra_initial
                or current.used != self.usage.used + 1):
            self.held = True
            return "QUOTA_UNRECONCILED", None
        with closing(sqlite3.connect(self.journal)) as db, db:
            db.execute("UPDATE reservations SET used_after=? WHERE id=?", (current.used, reservation))
        self.usage = current
        return status, raw


def catalogue_rows(raw: bytes) -> dict[str, str]:
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("Provider listing is not an array")
    by_isin: dict[str, list[str]] = {}
    by_code: dict[str, set[str]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid provider listing row")
        isin, ticker = row.get("Isin"), row.get("Code")
        if (row.get("Exchange"), row.get("Currency"), row.get("Type")) != ("EGX", "EGP", "Common Stock"):
            continue
        if not isinstance(isin, str) or not ISIN_SHAPE.fullmatch(isin):
            continue
        if not isinstance(ticker, str):
            continue
        norm_ticker = ticker.strip().upper()
        for suf in (".EGX", ".CA", ".EY"):
            if norm_ticker.endswith(suf):
                norm_ticker = norm_ticker[: -len(suf)]
                break
        if not re.fullmatch(r"[A-Z0-9]{1,20}", norm_ticker):
            continue
        by_isin.setdefault(isin, []).append(norm_ticker)
        by_code.setdefault(norm_ticker, set()).add(isin)
    return {isin: symbols[0] for isin, symbols in by_isin.items()
            if len(set(symbols)) == 1 and len(by_code[symbols[0]]) == 1}


def get_catalogue(state: Path, quota: DailyQuota) -> tuple[dict[str, str], str | None, str]:
    saved = sorted(state.glob("catalogue-????-??-??.json"), reverse=True)
    if saved and (quota.day - date.fromisoformat(saved[0].stem[-10:])).days < 14:
        raw = saved[0].read_bytes()
        return catalogue_rows(raw), hashlib.sha256(raw).hexdigest(), "CACHED"
    status, raw = quota.request(lambda: _request("exchange-symbol-list/EGX", {}, quota.token))
    if raw is None:
        return {}, None, status
    matches = catalogue_rows(raw)
    if not matches:
        return {}, None, "CATALOGUE_NO_VERIFIED_IDENTITIES"
    # Retain only the documented identity fields, never unexpected provider content.
    clean = json.dumps([
        {"Isin": isin, "Code": ticker, "Exchange": "EGX", "Currency": "EGP", "Type": "Common Stock"}
        for isin, ticker in sorted(matches.items())
    ], separators=(",", ":")).encode()
    destination = state / f"catalogue-{quota.day}.json"
    with destination.open("xb") as stream:
        stream.write(clean)
    return matches, hashlib.sha256(clean).hexdigest(), "FETCHED"


def _collect(market_home: Path, calendar_path: Path, state: Path, token: str, now: datetime) -> dict:
    result = {"source": "EODHD", "admission": "RESEARCH_ONLY", "requests": 0, "symbols": []}
    market = latest_snapshot(market_home)
    if market is None:
        return {**result, "state": "NO_OFFICIAL_SNAPSHOT"}
    snapshot_bytes = market.read_bytes()
    cards = {card["isin"]: card for card in json.loads(snapshot_bytes)["securities"]}
    calendar = EgxCalendar.load(calendar_path)
    calendar_hash = hashlib.sha256(calendar_path.read_bytes()).hexdigest()
    day_utc = now.astimezone(timezone.utc).date()
    first, last = day_utc - timedelta(days=365), day_utc - timedelta(days=1)
    sessions = {}
    for offset in range((last - first).days + 1):
        session = first + timedelta(days=offset)
        status = "unknown"
        if not calendar.provisional_reasons(session, session):
            status = "open" if calendar.is_session(session) else "closed"
        sessions[session.isoformat()] = status

    usage = read_usage(token, day_utc)
    if usage is None:
        return {**result, "state": "QUOTA_UNVERIFIED"}
    quota = DailyQuota(token, day_utc, usage, state / f"quota-{day_utc}.sqlite")
    result["utc_quota_date"] = day_utc.isoformat()
    result["official_snapshot"] = {"name": market.name, "sha256": hashlib.sha256(snapshot_bytes).hexdigest()}
    result["usage_before"] = quota.before
    if quota.held:
        return {**result, "state": "QUOTA_UNRECONCILED", "usage_after": usage.used}
    if not quota.remaining:
        return {**result, "state": "FREE_QUOTA_USED", "usage_after": usage.used}

    catalogue, catalogue_hash, catalogue_status = get_catalogue(state, quota)
    result["catalogue"] = catalogue_status
    result["catalogue_sha256"] = catalogue_hash
    result["requests"] = quota.attempted
    result["usage_after"] = quota.usage.used
    if not catalogue:
        return {**result, "state": "QUOTA_UNRECONCILED" if quota.held else "CATALOGUE_UNAVAILABLE"}

    bucket = state / day_utc.isoformat()
    bucket.mkdir(parents=True, exist_ok=True)
    halted = bucket / "provider_hold"
    # Use previous attempts to rotate; include the pilot's saved day folders.
    last_attempt = {}
    for previous_day in sorted(state.glob("????-??-??"), reverse=True):
        if previous_day.is_dir():
            for folder in previous_day.iterdir():
                if folder.is_dir() and re.fullmatch(r"[A-Z0-9]{1,20}", folder.name):
                    last_attempt.setdefault(folder.name, previous_day.name)
    candidates = [
        (last_attempt.get(ticker, ""), bool(cards[isin]["history"].get("available")), isin, ticker)
        for isin, ticker in catalogue.items()
        if isin in cards and cards[isin]["currency"] == "EGP"
        and cards[isin]["instrument_type"] == "EQUITY"
    ]
    for _, _, isin, ticker in sorted(candidates):
        if not quota.remaining or halted.exists():
            break
        folder = bucket / ticker
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        if quota.attempted:
            time.sleep(0.2)
        symbol = f"{ticker}.EGX"
        status, raw = quota.request(lambda: fetch(symbol, first, last, token))
        receipt = {"symbol": symbol, "isin": isin, "state": status}
        result["symbols"].append(receipt)
        if status in {"HTTP_401", "HTTP_402", "HTTP_403", "HTTP_429", "QUOTA_OR_DAY_BOUNDARY", "QUOTA_UNRECONCILED"}:
            halted.touch()
            break
        if raw is None:
            continue

        capture = datetime.now(timezone.utc)
        (folder / "eodhd.json").write_bytes(raw)
        metadata = {
            "symbol": symbol, "isin": isin, "period": "d", "captured_at": capture.isoformat(),
            "origin": "RETAINED_PROVIDER_SAMPLE", "eodhd": {
                "path": "eodhd.json", "sha256": hashlib.sha256(raw).hexdigest(),
            },
            "identity_evidence": f"Same ISIN, EGP equity in AQR and EODHD catalogue SHA-256 {catalogue_hash}",
            "session_evidence": f"AQR EGX calendar SHA-256 {calendar_hash}; unverified dates are unknown",
            "sessions": sessions,
        }
        series = cards[isin]["history"].get("series_id")
        if isinstance(series, str) and re.fullmatch(r"[a-f0-9]{64}", series):
            metadata["official"] = {"path": str(market_home / "history" / f"{series}.json"), "sha256": series}
        case = folder / "case.json"
        case.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        try:
            comparison = compare_case(case)
        except (OSError, ValueError, TypeError, KeyError):
            receipt["state"] = "CAPTURE_REQUIRES_REVIEW"
            continue
        path = folder / "comparison.json"
        path.write_text(json.dumps(comparison, indent=2, default=str) + "\n", encoding="utf-8")
        receipt["daily_rows"] = sum(row["eodhd"] is not None for row in comparison["rows"])
        receipt["comparison"] = str(path)
    return {**result, "state": "QUOTA_UNRECONCILED" if quota.held else "CHECKED",
            "requests": quota.attempted, "usage_after": quota.usage.used,
            "extra_balance_unchanged": None if quota.held else quota.usage.extra == quota.extra_initial}


def report(market_home: Path, calendar_path: Path, state: Path, token: str | None, now: datetime) -> dict:
    if not token:
        return {"source": "EODHD", "admission": "RESEARCH_ONLY", "state": "KEY_REQUIRED", "requests": 0}
    if not re.fullmatch(r"[A-Za-z0-9._-]{8,200}", token):
        return {"source": "EODHD", "admission": "RESEARCH_ONLY", "state": "INVALID_LOCAL_KEY", "requests": 0}
    state.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(state / "collector-lock.sqlite", timeout=0)) as lock:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode == sqlite3.SQLITE_BUSY:
                return {"source": "EODHD", "admission": "RESEARCH_ONLY", "state": "COLLECTOR_BUSY", "requests": 0}
            raise
        return _collect(market_home, calendar_path, state, token, now)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--market-home", type=Path, required=True)
    parser.add_argument("--calendar", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = report(args.market_home.resolve(), args.calendar, args.state.resolve(),
                        os.environ.get("EODHD_API_TOKEN"), datetime.now(timezone.utc))
    except (OSError, ValueError, TypeError, KeyError):
        # Never print a request URL, an environment value or a rejected response.
        result = {"source": "EODHD", "admission": "RESEARCH_ONLY", "state": "LOCAL_ERROR"}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
