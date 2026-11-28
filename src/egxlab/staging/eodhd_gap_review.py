"""Compare a retained EODHD response against AQR's published EGX prices, offline."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from egxlab.market.build import HISTORY_SCHEMA, ISIN_SHAPE


def _load(path: Path, expected_hash: str | None = None):
    with path.open("rb") as stream:
        body = stream.read(4_000_001)
    if len(body) > 4_000_000:
        raise ValueError(f"Review input exceeds 4 MB: {path.name}")
    digest = hashlib.sha256(body).hexdigest()
    if expected_hash is not None and digest != expected_hash:
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return json.loads(body, parse_float=Decimal), digest


def _day(value: str) -> str:
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected a YYYY-MM-DD Cairo session date")
    return value


def _number(value: int | Decimal, *, volume: bool = False) -> Decimal:
    if type(value) not in (int, Decimal):
        raise ValueError("Market fields must be finite JSON numbers")
    number = Decimal(value)
    if not number.is_finite() or (number < 0 if volume else number <= 0):
        raise ValueError("Invalid market value")
    if volume and number != number.to_integral_value():
        raise ValueError("Volume must be an integer")
    return number


def _pinned(folder: Path, record: dict):
    if not re.fullmatch(r"[a-f0-9]{64}", record.get("sha256", "")):
        raise ValueError("A retained input needs its SHA-256")
    return _load(folder / record["path"], record["sha256"])


def _candidate_rows(doc: list) -> dict[str, dict]:
    if not isinstance(doc, list):
        raise ValueError("EODHD did not return a daily bar array")
    rows = {}
    for row in doc:
        if not isinstance(row, dict):
            raise ValueError("Expected an EODHD daily bar object")
        day = _day(row["date"])
        if day in rows:
            raise ValueError(f"Duplicate EODHD date: {day}")
        fields = {name: _number(row[name]) for name in ("open", "high", "low", "close")}
        if not (
            fields["low"] <= fields["open"] <= fields["high"]
            and fields["low"] <= fields["close"] <= fields["high"]
        ):
            raise ValueError(f"Invalid OHLC range: {day}")
        if "adjusted_close" in row:
            fields["adjusted_close"] = _number(row["adjusted_close"])
        fields["volume"] = _number(row["volume"], volume=True)
        rows[day] = fields
    return rows


def compare_case(case_path: Path) -> dict:
    case, case_hash = _load(case_path)
    folder = case_path.parent
    isin, symbol = case["isin"], case["symbol"]
    if not ISIN_SHAPE.fullmatch(isin) or not re.fullmatch(r"[A-Z0-9]{1,20}\.EGX", symbol):
        raise ValueError("Expected a mapped EGX ISIN and EODHD symbol")
    if not case["identity_evidence"].strip() or not case["session_evidence"].strip():
        raise ValueError("Record the evidence for identity and declared sessions")
    if case["period"] != "d":
        raise ValueError("Use the provider's daily period")
    captured_at = datetime.fromisoformat(case["captured_at"])
    if captured_at.utcoffset() is None:
        raise ValueError("Use a timezone-aware provider capture time")
    calendar = {_day(day): state for day, state in case["sessions"].items()}
    if not calendar or not set(calendar.values()) <= {"open", "closed", "unknown"}:
        raise ValueError("Declare session evidence as open, closed or unknown")
    candidate_doc, candidate_hash = _pinned(folder, case["eodhd"])
    candidate = _candidate_rows(candidate_doc)
    first, last = min(calendar), max(calendar)
    latest_cairo_day = captured_at.astimezone(ZoneInfo("Africa/Cairo")).date().isoformat()
    if last > latest_cairo_day:
        raise ValueError("The comparison window ends after the provider capture date")
    if (date.fromisoformat(last) - date.fromisoformat(first)).days > 366:
        raise ValueError("A comparison covers at most one year of calendar dates")
    if case["origin"] not in ("FIXTURE", "RETAINED_PROVIDER_SAMPLE"):
        raise ValueError("Declare whether the sample is a fixture or a retained provider response")
    if any(day < first or day > last for day in candidate):
        raise ValueError("EODHD response contains bars outside the declared comparison window")


    official = {}
    official_hash = None
    if case.get("official"):
        reference, official_hash = _pinned(folder, case["official"])
        if (reference["schema"], reference["source"], reference["isin"]) != (
            HISTORY_SCHEMA, "EGX_PUBLIC_BETA", isin
        ):
            raise ValueError("Official history has the wrong schema, source or ISIN")
        for row in reference["points"]:
            day = _day(row["session"])
            if day < first or day > last:
                continue
            if day in official:
                raise ValueError(f"Duplicate official date: {day}")
            official[day] = {
                "close": _number(row["close"]),
                "basis": row["price_basis"],
                "capture": row["capture"],
            }

    open_days = sorted(day for day, state in calendar.items() if state == "open")
    seen = [day for day in open_days if day in candidate]
    intervals = []
    for left, right in zip(seen, seen[1:]):
        cursor = date.fromisoformat(left) + timedelta(days=1)
        end = date.fromisoformat(right)
        intervening = []
        while cursor < end:
            intervening.append(calendar.get(cursor.isoformat(), "unknown"))
            cursor += timedelta(days=1)
        if "unknown" not in intervening:
            intervals.append(1 + intervening.count("open"))
    cadence = "UNDETERMINED"
    uncovered_intervals = max(0, len(seen) - 1 - len(intervals))
    if uncovered_intervals:
        cadence = "INCOMPLETE_CALENDAR_EVIDENCE"
    elif len(intervals) >= 2:
        if all(interval == 1 for interval in intervals):
            cadence = "DAILY_SPACING_OBSERVED"
        elif 1 in intervals:
            cadence = "IRREGULAR_OR_MIXED_SPACING"
        else:
            cadence = "SPARSE_OR_COARSER"

    rows = []
    for day in sorted(calendar.keys() | candidate.keys() | official.keys()):
        state = calendar.get(day, "unknown")
        egx = official.get(day)
        eodhd = candidate.get(day)
        flags = []
        if eodhd is not None:
            if state == "closed":
                flags.append("EODHD_ON_DECLARED_CLOSURE")
            elif state == "unknown":
                flags.append("EODHD_ON_UNCLASSIFIED_DATE")
        elif state == "open":
            flags.append("EODHD_MISSING_ON_DECLARED_SESSION")
        if egx is None and eodhd is not None:
            flags.append("EODHD_ONLY")
        if egx is not None and eodhd is not None:
            equal = egx["close"] == eodhd["close"]
            if egx["basis"] == "RAW":
                flags.append("CLOSES_EQUAL" if equal else "CLOSES_DIFFER")
            else:
                flags.append("OFFICIAL_BASIS_NOT_CONFIRMED_RAW")
                flags.append("NUMERIC_CLOSES_EQUAL" if equal else "NUMERIC_CLOSES_DIFFER")
        rows.append({"date": day, "declared_session": state, "official": egx, "eodhd": eodhd, "flags": flags})

    return {
        "schema": "aqr.egx.eodhd-gap-review/1",
        "admission": "RESEARCH_ONLY",
        "origin": case["origin"],
        "identity_binding": "CAPTURE_ATTESTATION_ONLY; the response array contains no identity fields",
        "isin": isin,
        "symbol": symbol,
        "source": "EODHD",
        "capture_time": captured_at.isoformat(),
        "identity_evidence": case["identity_evidence"],
        "session_evidence": case["session_evidence"],
        "input_sha256": {"case": case_hash, "eodhd": candidate_hash, "official_egx": official_hash},
        "basis": {"eodhd_ohlc": "RAW_AS_DOCUMENTED", "eodhd_adjusted_close": "SPLIT_AND_DIVIDEND",
                  "eodhd_volume": "SPLIT_ADJUSTED_AS_DOCUMENTED"},
        "cadence": cadence,
        "open_session_intervals_in_declared_calendar": intervals,
        "unclassified_intervals": uncovered_intervals,
        "declared_open_sessions": len(open_days),
        "eodhd_bars_on_declared_open_sessions": len(seen),
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path, help="Local case JSON with pinned source files and declared session evidence")
    args = parser.parse_args()
    try:
        result = compare_case(args.case)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(2, f"Comparison refused: {error}\n")
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
