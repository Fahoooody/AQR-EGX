"""Collect a private, bounded EODHD comparison for unresolved EGX histories."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

from egxlab.market.build import latest_snapshot
from egxlab.staging.core import EgxCalendar
if __package__:
    from .eodhd_gap_review import _candidate_rows, compare_case
else:
    from eodhd_gap_review import _candidate_rows, compare_case

CAIRO = ZoneInfo("Africa/Cairo")
TARGETS = {
    "EGS3G0Z1C014": "SWDY",
    "EGS30AL1C012": "OLFI",
    "EGS7D5P1C019": "ACTF",
}
FIELDS = frozenset(("date", "open", "high", "low", "close", "adjusted_close", "volume"))
ENDPOINT = "https://eodhd.com/api/eod/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(symbol: str, first: date, last: date, token: str) -> tuple[str, bytes | None]:
    query = urlencode({"api_token": token, "fmt": "json", "period": "d", "from": first, "to": last})
    request = Request(f"{ENDPOINT}{symbol}?{query}", headers={"Accept": "application/json"})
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
    try:
        rows = json.loads(body, parse_float=Decimal)
        if not isinstance(rows, list) or any(not isinstance(row, dict) or row.keys() - FIELDS for row in rows):
            return "INVALID_RESPONSE", None
        _candidate_rows(rows)
    except (ValueError, TypeError, KeyError):
        return "INVALID_RESPONSE", None
    return ("DATA" if rows else "NO_DATA"), body


def report(market_home: Path, calendar_path: Path, state: Path, token: str | None, now: datetime) -> dict:
    result = {"source": "EODHD", "admission": "RESEARCH_ONLY", "requests": 0, "symbols": []}
    if not token:
        return {**result, "state": "KEY_REQUIRED"}
    if not re.fullmatch(r"[A-Za-z0-9._-]{8,200}", token):
        return {**result, "state": "INVALID_LOCAL_KEY"}
    market = latest_snapshot(market_home)
    if market is None:
        return {**result, "state": "NO_OFFICIAL_SNAPSHOT"}

    snapshot_bytes = market.read_bytes()
    cards = {card["isin"]: card for card in json.loads(snapshot_bytes)["securities"]}
    calendar = EgxCalendar.load(calendar_path)
    today = now.astimezone(CAIRO).date()
    first, last = today - timedelta(days=32), today - timedelta(days=1)
    sessions = {}
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        status = "unknown"
        if not calendar.provisional_reasons(day, day):
            status = "open" if calendar.is_session(day) else "closed"
        sessions[day.isoformat()] = status
    result["official_snapshot"] = {"name": market.name, "sha256": hashlib.sha256(snapshot_bytes).hexdigest()}
    bucket = state / today.isoformat()
    bucket.mkdir(parents=True, exist_ok=True)
    try:
        (bucket / "run-claim").mkdir()
    except FileExistsError:
        return {**result, "state": "ALREADY_RUN_TODAY"}
    halted = bucket / "provider_hold"
    for isin, ticker in TARGETS.items():
        symbol = f"{ticker}.EGX"
        card = cards.get(isin)
        if card is None or card["provider_tickers"]["egx"] != f"{ticker}.CA" or card["currency"] != "EGP":
            continue
        history = card["history"]
        latest = history.get("last_session")
        # Prioritize missing histories. A dated history still qualifies when its reported end is materially old.
        if history.get("available") and latest and date.fromisoformat(latest) >= last - timedelta(days=5):
            continue
        if halted.exists():
            result["symbols"].append({"symbol": symbol, "state": "PROVIDER_HOLD"})
            break
        folder = bucket / ticker
        try:
            folder.mkdir()
        except FileExistsError:
            result["symbols"].append({"symbol": symbol, "state": "ALREADY_ATTEMPTED_TODAY"})
            continue
        if result["requests"]:
            time.sleep(1.1)
        status, raw = fetch(symbol, first, last, token)
        result["requests"] += 1
        receipt = {"symbol": symbol, "isin": isin, "state": status}
        result["symbols"].append(receipt)
        if status in {"HTTP_401", "HTTP_403", "HTTP_429"}:
            halted.touch()
        if raw is None:
            continue
        capture = datetime.now(timezone.utc)
        (folder / "eodhd.json").write_bytes(raw)
        metadata = {
            "symbol": symbol, "isin": isin, "period": "d", "captured_at": capture.isoformat(),
            "origin": "RETAINED_PROVIDER_SAMPLE", "eodhd": {
                "path": "eodhd.json", "sha256": hashlib.sha256(raw).hexdigest(),
            },
            "identity_evidence": f"AQR used {ENDPOINT}{symbol} for {isin}, matched by the retained EGX market card",
            "session_evidence": f"AQR EGX calendar SHA-256 {hashlib.sha256(calendar_path.read_bytes()).hexdigest()}; unverified dates are unknown",
            "sessions": sessions,
        }
        series = history.get("series_id")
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
        receipt["comparison"] = str(path)
    return {**result, "state": "CHECKED"}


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
