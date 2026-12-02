"""Bounded, standard-library inspection of research-only EGX provider data.

Public interfaces:
    parse_yahoo(payload: bytes, mapping: dict) -> (rows, events, quality)
    parse_egx_history(payload: bytes, mapping: dict) -> (rows, events, quality)
    inventory_archive(path, dataset) -> JSON-serializable inventory
    iter_archive_price_rows(path, dataset, mappings=None) -> normalized row iterator

``dataset`` is a source identifier or a dict of caller-supplied source metadata.
``mappings`` is an iterable of explicit security mappings, or a dict keyed by
symbol. Archive mapping files remain uploader assertions. No security is joined
by name, no shared ISIN/currency lines are collapsed, and no executable archive
content is extracted or executed. All output remains RESEARCH_ONLY. Missing
values are None; downstream CSV writers should leave them blank.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_JSON_BYTES = 20 * 1024 * 1024
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_FILES = 1000
MAX_RATIO = 1000
MAX_ROWS = 250_000
MAX_MAPPING_ROWS = 10_000
MAX_README_BYTES = 1024 * 1024
MAX_CSV_FIELD_BYTES = 1024 * 1024
ADMISSION = "RESEARCH_ONLY"
_CURRENCY = {"L.E": "EGP", "L.E.": "EGP", "EGP": "EGP", "US$": "USD", "USD": "USD"}
_ISIN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


class DataInspectionError(ValueError):
    """Input is unsafe or cannot be interpreted under this bounded contract."""


def _currency(mapping: dict) -> str | None:
    value = mapping.get("currency") or mapping.get("currShort")
    return _CURRENCY.get(str(value).strip(), str(value).strip() or None) if value is not None else None


def _symbol(mapping: dict) -> str | None:
    value = mapping.get("symbol") or mapping.get("reuters")
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    return value if re.fullmatch(r"[A-Z0-9]+\.CA", value) else None


def _native_symbol(mapping: dict) -> str | None:
    value = mapping.get("symbol") or mapping.get("reuters")
    if isinstance(value, str) and re.fullmatch(r"[A-Z0-9]+(?:\.CA)?", value.strip()):
        return value.strip().removesuffix(".CA")
    return None


def _base_row(mapping: dict) -> dict:
    return {"isin": mapping.get("isin"), "symbol": _symbol(mapping),
            "currency": _currency(mapping), "date": None, "source_timestamp": None,
            "open": None, "high": None, "low": None, "close": None,
            "adj_close": None, "volume": None, "price_basis": "UNKNOWN",
            "adjusted_price_basis": None, "record_status": "QUARANTINED",
            "quality_flags": "[]", "admission": ADMISSION}


def _mapping_conflicts(mapping: dict) -> list[str]:
    issues = []
    currency, short = mapping.get("currency"), mapping.get("currShort")
    if currency and short and _CURRENCY.get(str(currency).strip(), str(currency).strip()) != _CURRENCY.get(str(short).strip(), str(short).strip()):
        issues.append("mapping_currency_conflict")
    symbol, reuters = mapping.get("symbol"), mapping.get("reuters")
    if symbol and reuters and symbol != reuters:
        issues.append("mapping_symbol_conflict")
    if _currency(mapping) not in ("EGP", "USD"):
        issues.append("unsupported_or_missing_mapping_currency")
    return issues


def _number(value, field: str, flags: list[str], *, volume: bool = False,
            allow_text: bool = False):
    if value is None or (allow_text and isinstance(value, str) and not value.strip()):
        flags.append("missing_" + field)
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, str)):
        flags.append("invalid_" + field)
        return None
    if isinstance(value, str) and not allow_text:
        flags.append("invalid_" + field)
        return None
    try:
        num = Decimal(value.strip()) if isinstance(value, str) else Decimal(str(value))
        if not num.is_finite() or num < 0:
            raise ValueError("nonfinite or negative")
        if field in ("open", "high", "low", "close", "adj_close") and num == 0:
            flags.append("non_positive_" + field)
            raise ValueError("nonpositive traded price")
        if volume:
            if num != num.to_integral_value() or num > 2**63 - 1:
                raise ValueError("fractional volume")
            return int(num)
        result = float(num)
        if not math.isfinite(result) or (num != 0 and result == 0):
            raise ValueError("overflow")
        return result
    except (InvalidOperation, ValueError, OverflowError):
        flags.append("invalid_" + field)
        return None


def _json(payload: bytes):
    if not isinstance(payload, bytes) or len(payload) > MAX_JSON_BYTES:
        raise DataInspectionError("payload_size_or_type_invalid")
    try:
        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise DataInspectionError("duplicate_json_object_key")
                result[key] = value
            return result
        # Nonstandard NaN/Infinity are retained as values and rejected at fields.
        return json.loads(payload.decode("utf-8-sig"), object_pairs_hook=unique_object)
    except DataInspectionError:
        raise
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise DataInspectionError("invalid_utf8_json") from exc


def _now_date(mapping: dict | None = None) -> date:
    if mapping and mapping.get("_as_of_date"):
        return date.fromisoformat(str(mapping["_as_of_date"]))
    try:
        return datetime.now(ZoneInfo("Africa/Cairo")).date()
    except ZoneInfoNotFoundError:
        # Conservative current-day boundary: Cairo is ahead of UTC.
        return (datetime.now(timezone.utc) + timedelta(hours=3)).date()


def _epoch_date(value, flags: list[str]) -> str | None:
    if isinstance(value, bool) or not isinstance(value, int):
        flags.append("invalid_timestamp")
        return None
    try:
        utc = datetime.fromtimestamp(value, timezone.utc)
        try:
            return utc.astimezone(ZoneInfo("Africa/Cairo")).date().isoformat()
        except ZoneInfoNotFoundError:
            # No substitute DST schedule is invented. A day is usable only if
            # both contemporary Cairo offsets agree; ambiguity is quarantined.
            flags.append("timezone_database_unavailable")
            dates = {(utc + timedelta(hours=n)).date().isoformat() for n in (2, 3)}
            if len(dates) == 1 and utc.year >= 1970:
                return dates.pop()
            flags.append("session_date_timezone_ambiguous")
            return None
    except (OSError, OverflowError, ValueError):
        flags.append("invalid_timestamp")
        return None


def _session_flags(session: str | None, today: date, flags: list[str], *, check_weekday=True):
    if session is None:
        return
    day = date.fromisoformat(session)
    if check_weekday and day.weekday() in (4, 5):
        flags.append("non_session_weekday")
    if day >= today:
        flags.append("incomplete_unverified")
        if day > today:
            flags.append("future_session_date")


def _ohlc_flags(row: dict, flags: list[str]):
    lo, hi = row.get("low"), row.get("high")
    if lo is not None and hi is not None:
        if lo > hi:
            flags.append("invalid_high_low_range")
        else:
            for field in ("open", "close"):
                value = row.get(field)
                if value is not None and not lo <= value <= hi:
                    flags.extend([field + "_outside_range", "ohlc_semantics_unverified"])


def _quarantine(flags: list[str]) -> bool:
    exact = {"missing_close", "missing_volume", "duplicate_timestamp", "timestamp_out_of_order",
             "duplicate_session_date", "date_out_of_order", "non_session_weekday",
             "incomplete_unverified", "future_session_date", "invalid_high_low_range",
             "session_date_timezone_ambiguous", "isin_mismatch", "ticker_mismatch",
             "exchange_mismatch", "identity_unmapped", "currency_mismatch"}
    exact.add("source_timezone_offset_not_cairo")
    return any(flag.startswith("invalid_") or flag in exact for flag in flags)


def _finish_row(row: dict, flags: list[str], errors: list[str]):
    unique = sorted(set(flags + errors))
    row["quality_flags"] = json.dumps(unique, ensure_ascii=False)
    row["record_status"] = "QUARANTINED" if errors or _quarantine(unique) else "PARSED_RESEARCH_ONLY"
    return row


def _mark_duplicates(rows: list[dict], errors: list[str], *, timestamps=False):
    dates = Counter(row["date"] for row in rows if row.get("date"))
    epochs = Counter(row["source_timestamp"] for row in rows
                     if timestamps and isinstance(row.get("source_timestamp"), int)
                     and not isinstance(row.get("source_timestamp"), bool))
    for row in rows:
        issues = json.loads(row["quality_flags"])
        if row.get("date") and dates[row["date"]] > 1:
            issues.append("duplicate_session_date")
        ts = row.get("source_timestamp")
        if timestamps and isinstance(ts, int) and not isinstance(ts, bool) and epochs[ts] > 1:
            issues.append("duplicate_timestamp")
        _finish_row(row, issues, errors)


def _quality(rows: list[dict], flags: list[str], errors: list[str], metadata=None) -> dict:
    counts = Counter()
    for row in rows:
        counts.update(json.loads(row["quality_flags"]))
    valid = sum(row["record_status"] == "PARSED_RESEARCH_ONLY" for row in rows)
    dates = [row["date"] for row in rows if row.get("date")]
    status = ("QUARANTINED" if errors or not valid else
              "PARTIAL_RESEARCH_ONLY" if valid != len(rows) else "PARSED_RESEARCH_ONLY")
    return {"status": status, "admission": ADMISSION, "row_count": len(rows),
            "parsed_row_count": valid, "quarantined_row_count": len(rows) - valid,
            "first_date": min(dates) if dates else None, "last_date": max(dates) if dates else None,
            "flags": sorted(set(flags + list(counts))), "errors": sorted(set(errors)),
            "issue_counts": dict(sorted(counts.items())), "metadata": metadata or {},
            "calendar_validation": "WEEKDAY_CHECK_ONLY_NO_HOLIDAY_CALENDAR",
            "raw_price_basis": "UNKNOWN", "pit_announcement_times_available": False,
            "fresh_quote_available": False,
            "parsed_first_date": min((r["date"] for r in rows if r.get("date") and r["record_status"] == "PARSED_RESEARCH_ONLY"), default=None),
            "parsed_last_date": max((r["date"] for r in rows if r.get("date") and r["record_status"] == "PARSED_RESEARCH_ONLY"), default=None)}


def parse_yahoo(payload: bytes, mapping: dict) -> tuple[list[dict], list[dict], dict]:
    """Validate raw chart v8 data. Rejected records survive as quarantine rows."""
    rows, events, errors, flags = [], [], [], ["provider_adjustment_unverified"]
    meta = {}
    if not isinstance(mapping, dict):
        return [], [], _quality([], flags, ["invalid_mapping_schema"])
    try:
        obj = _json(payload)
        chart = obj.get("chart") if isinstance(obj, dict) else None
        if not isinstance(chart, dict) or chart.get("error") is not None:
            raise DataInspectionError("yahoo_chart_error_or_schema")
        result = chart.get("result")
        if not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict):
            raise DataInspectionError("yahoo_result_schema")
        data = result[0]
        meta = data.get("meta")
        if not isinstance(meta, dict):
            raise DataInspectionError("yahoo_metadata_schema")
        expected_symbol, expected_currency = _symbol(mapping), _currency(mapping)
        errors.extend(_mapping_conflicts(mapping))
        if not expected_symbol or meta.get("symbol") != expected_symbol:
            errors.append("symbol_mismatch")
        if not expected_currency or meta.get("currency") != expected_currency:
            errors.append("currency_mismatch")
        if meta.get("dataGranularity") != "1d":
            errors.append("granularity_mismatch")
        if meta.get("exchangeTimezoneName") != "Africa/Cairo":
            errors.append("timezone_mismatch")
        if meta.get("instrumentType") != "EQUITY":
            errors.append("instrument_type_mismatch")
        if meta.get("exchangeName") not in ("CAI", "EGX"):
            errors.append("exchange_mismatch")
        if not isinstance(mapping.get("isin"), str) or not _ISIN.fullmatch(mapping["isin"]):
            errors.append("invalid_mapping_isin")
        timestamps = data.get("timestamp")
        indicators = data.get("indicators")
        if not isinstance(timestamps, list) or len(timestamps) > MAX_ROWS or not isinstance(indicators, dict):
            raise DataInspectionError("yahoo_timestamp_or_indicator_schema")
        quotes = indicators.get("quote")
        if not isinstance(quotes, list) or len(quotes) != 1 or not isinstance(quotes[0], dict):
            raise DataInspectionError("yahoo_quote_schema")
        quote = quotes[0]
        for field in ("open", "high", "low", "close", "volume"):
            if not isinstance(quote.get(field), list) or len(quote[field]) != len(timestamps):
                raise DataInspectionError("array_length_mismatch_" + field)
        adjusted = None
        if "adjclose" in indicators:
            adj = indicators["adjclose"]
            if (not isinstance(adj, list) or len(adj) != 1 or not isinstance(adj[0], dict)
                    or not isinstance(adj[0].get("adjclose"), list)
                    or len(adj[0]["adjclose"]) != len(timestamps)):
                raise DataInspectionError("array_length_mismatch_adjclose")
            adjusted = adj[0]["adjclose"]
        else:
            flags.append("missing_adjusted_close_array")
        seen_ts, seen_dates, previous_ts = set(), set(), None
        today = _now_date(mapping)
        for i, ts in enumerate(timestamps):
            row, issues = _base_row(mapping), []
            row.update(source_timestamp=ts, source_record_index=i)
            row["date"] = _epoch_date(ts, issues)
            _session_flags(row["date"], today, issues)
            if isinstance(ts, int) and not isinstance(ts, bool):
                if ts in seen_ts:
                    issues.append("duplicate_timestamp")
                if previous_ts is not None and ts < previous_ts and "incomplete_unverified" not in issues:
                    issues.append("timestamp_out_of_order")
                seen_ts.add(ts)
                if "incomplete_unverified" not in issues and row["date"] is not None:
                    previous_ts = ts
            if row["date"] is not None:
                if row["date"] in seen_dates:
                    issues.append("duplicate_session_date")
                seen_dates.add(row["date"])
            for field in ("open", "high", "low", "close", "volume"):
                row[field] = _number(quote[field][i], field, issues, volume=field == "volume")
            if adjusted is not None:
                row["adj_close"] = _number(adjusted[i], "adj_close", issues)
                row["adjusted_price_basis"] = "PROVIDER_ADJUSTED_UNVERIFIED"
            _ohlc_flags(row, issues)
            rows.append(_finish_row(row, issues, errors))
        _mark_duplicates(rows, errors, timestamps=True)
        event_groups = data.get("events", {})
        if not isinstance(event_groups, dict):
            errors.append("invalid_events_schema")
        else:
            for group, entries in event_groups.items():
                if not isinstance(entries, dict) or len(entries) > MAX_ROWS:
                    errors.append("invalid_events_schema")
                    continue
                for source_key, source in entries.items():
                    if not isinstance(source, dict):
                        errors.append("invalid_event_record")
                        continue
                    issues = []
                    ts = source.get("date")
                    source_date = _epoch_date(ts, issues)
                    if str(ts) != source_key:
                        issues.append("event_timestamp_key_mismatch")
                    event = {"isin": mapping.get("isin"), "symbol": expected_symbol,
                             "currency": expected_currency, "event_type": group,
                             "event_kind": {"dividends": "DIVIDEND", "splits": "SPLIT", "capitalGains": "CAPITAL_GAIN"}.get(group, "UNKNOWN_PROVIDER_EVENT"),
                             "date": source_date, "source_date": source_date,
                             "source_timestamp": ts, "source_event_key": source_key,
                             "announcement_timestamp": None, "pit_available_timestamp": None,
                             "amount": None, "numerator": None, "denominator": None,
                             "split_ratio": None, "admission": ADMISSION,
                             "raw_event": json.dumps(source, ensure_ascii=False)}
                    if group in ("dividends", "capitalGains"):
                        event["amount"] = _number(source.get("amount"), "amount", issues)
                        if event["amount"] is None:
                            issues.append("invalid_event_amount")
                    elif group == "splits":
                        for field in ("numerator", "denominator"):
                            event[field] = _number(source.get(field), field, issues)
                            if event[field] is None or event[field] == 0:
                                issues.append("invalid_split_" + field)
                        event["split_ratio"] = source.get("splitRatio")
                        ratio = source.get("splitRatio")
                        if ratio is not None:
                            try:
                                match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?):([0-9]+(?:\.[0-9]+)?)", ratio)
                                if not match:
                                    raise ValueError("invalid ratio")
                                numerator, denominator = Decimal(match.group(1)), Decimal(match.group(2))
                                if numerator <= 0 or denominator <= 0:
                                    raise ValueError("nonpositive ratio")
                                if event["numerator"] is None or event["denominator"] is None or numerator * Decimal(str(event["denominator"])) != denominator * Decimal(str(event["numerator"])):
                                    raise ValueError("ratio mismatch")
                            except (TypeError, ValueError, InvalidOperation):
                                issues.append("invalid_split_ratio")
                        issues.append("provider_split_ratio_unverified")
                    else:
                        issues.append("unknown_event_type")
                    issues.append("source_event_date_not_pit_announcement")
                    # Corporate-action dates need not be trading-session dates.
                    _session_flags(source_date, today, issues, check_weekday=False)
                    events.append(_finish_row(event, issues, errors))
        # Errors discovered in events also quarantine the entire capture.
        if errors:
            for row in rows + events:
                _finish_row(row, json.loads(row["quality_flags"]), errors)
    except (DataInspectionError, TypeError, KeyError, IndexError, ValueError) as exc:
        errors.append(str(exc) if isinstance(exc, DataInspectionError) else "yahoo_schema_invalid")
        rows, events = [], []
    quality = _quality(rows, flags, errors, meta)
    if isinstance(meta, dict) and meta.get("regularMarketTime") is not None:
        market_flags = []
        market_date = _epoch_date(meta["regularMarketTime"], market_flags)
        if market_date != quality["last_date"]:
            quality["flags"].append("regular_market_time_differs_from_history_end")
        quality["flags"] = sorted(set(quality["flags"] + market_flags + ["regular_market_quote_unverified"]))
    quality["event_count"] = len(events)
    quality["identity_validation"] = "MATCHED_PROVIDER_SYMBOL_CURRENCY_METADATA_MAPPING_ISIN_ASSERTION_ONLY"
    quality["quarantined_event_count"] = sum(e["record_status"] == "QUARANTINED" for e in events)
    event_issues = Counter()
    for event in events:
        event_issues.update(json.loads(event["quality_flags"]))
    quality["event_issue_counts"] = dict(sorted(event_issues.items()))
    return rows, events, quality


def _egx_date(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T00:00:00(?:\.0+)?", value):
        raise DataInspectionError("invalid_trade_date")
    return date.fromisoformat(value[:10]).isoformat()


def parse_egx_history(payload: bytes, mapping: dict) -> tuple[list[dict], list[dict], dict]:
    """Inspect official close/volume points; midnight strings are date labels."""
    rows, errors = [], []
    flags = ["close_volume_only", "source_midnight_is_date_label", "price_basis_unverified"]
    metadata = {}
    if not isinstance(mapping, dict):
        return [], [], _quality([], flags, ["invalid_mapping_schema"])
    try:
        obj = _json(payload)
        if not isinstance(obj, dict) or obj.get("success") is not True or not isinstance(obj.get("data"), list):
            raise DataInspectionError("egx_history_success_or_schema")
        data = obj["data"]
        if len(data) > MAX_ROWS:
            raise DataInspectionError("row_limit_exceeded")
        if not isinstance(mapping.get("isin"), str) or not _ISIN.fullmatch(mapping["isin"]):
            errors.append("invalid_mapping_isin")
        if _currency(mapping) is None:
            errors.append("missing_mapping_currency")
        errors.extend(_mapping_conflicts(mapping))
        metadata = {k: obj.get(k) for k in ("success", "totalCount", "pageNumber", "pageSize", "totalPages")}
        if obj.get("totalCount") is None:
            flags.append("total_count_unverified")
        elif isinstance(obj["totalCount"], bool) or not isinstance(obj["totalCount"], int) or obj["totalCount"] != len(data):
            errors.append("total_count_mismatch")
        previous, seen = None, set()
        today = _now_date(mapping)
        for i, item in enumerate(data):
            if not isinstance(item, dict):
                raise DataInspectionError("egx_record_schema")
            row, issues = _base_row(mapping), []
            row.update(source_timestamp=item.get("tradeDate"), source_record_index=i,
                       source_isin=item.get("isinCode"), source_name=item.get("name"),
                       timestamp_semantics="SOURCE_DATE_LABEL_NO_INTRADAY_TIMESTAMP")
            if item.get("isinCode") != mapping.get("isin"):
                issues.append("isin_mismatch")
            try:
                row["date"] = _egx_date(item.get("tradeDate"))
            except (DataInspectionError, ValueError):
                issues.append("invalid_trade_date")
            session = row["date"]
            _session_flags(session, today, issues)
            if session is not None:
                if session in seen:
                    issues.append("duplicate_session_date")
                if previous is not None and session < previous and "incomplete_unverified" not in issues:
                    issues.append("date_out_of_order")
                if "incomplete_unverified" not in issues:
                    previous = session
                seen.add(session)
            row["close"] = _number(item.get("closePrice"), "close", issues)
            row["volume"] = _number(item.get("tradeVolume"), "volume", issues, volume=True)
            rows.append(_finish_row(row, issues, errors))
        _mark_duplicates(rows, errors)
    except (DataInspectionError, TypeError, KeyError, ValueError) as exc:
        errors.append(str(exc) if isinstance(exc, DataInspectionError) else "egx_schema_invalid")
        rows = []
    quality = _quality(rows, flags, errors, metadata)
    quality["identity_validation"] = "PER_ROW_PROVIDER_ISIN_MATCH_CURRENCY_FROM_MAPPING"
    return rows, [], quality


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_entries(archive: zipfile.ZipFile):
    infos = archive.infolist()
    if len(infos) > MAX_FILES:
        raise DataInspectionError("archive_file_limit_exceeded")
    total, seen = 0, set()
    for info in infos:
        # ZipInfo normalizes Windows backslashes, but orig_filename preserves
        # the central-directory spelling that this contract must inspect.
        name = getattr(info, "orig_filename", info.filename)
        normalized = name.replace("\\", "/")
        pieces = normalized.split("/")
        if (not name or "\x00" in name or normalized.startswith("/") or ":" in normalized
                or any(p in (".", "..") for p in pieces)
                or any(not p for p in pieces[:-1])
                or ("\\" in name) or name in seen):
            raise DataInspectionError("unsafe_or_duplicate_archive_entry_name")
        seen.add(name)
        if info.flag_bits & 1:
            raise DataInspectionError("encrypted_archive_entry")
        if info.file_size > MAX_FILE_BYTES:
            raise DataInspectionError("archive_entry_size_limit_exceeded")
        if info.file_size and (not info.compress_size or info.file_size / info.compress_size > MAX_RATIO):
            raise DataInspectionError("archive_entry_compression_ratio_exceeded")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise DataInspectionError("archive_total_size_limit_exceeded")
    return infos


def _read_entry(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    with archive.open(info, "r") as source:
        payload = source.read(MAX_FILE_BYTES + 1)
    if len(payload) > MAX_FILE_BYTES or len(payload) != info.file_size:
        raise DataInspectionError("archive_actual_size_mismatch_or_limit")
    return payload


def _csv_data(payload: bytes):
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeError as exc:
        raise DataInspectionError("csv_not_utf8") from exc
    # A bounded source cannot consume arbitrary memory through a single field.
    csv.field_size_limit(MAX_CSV_FIELD_BYTES)
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    fields = reader.fieldnames
    if not fields or any(not field for field in fields) or len(set(fields)) != len(fields):
        raise DataInspectionError("invalid_or_duplicate_csv_header")
    return fields, reader


def _price_schema(fields: list[str]) -> str | None:
    actual = set(fields)
    yahoo = {"Date", "Open", "High", "Low", "Close", "Volume", "Dividends", "Stock Splits"}
    if actual in (yahoo, yahoo | {"Capital Gains"}):
        return "yahoo_uploader"
    if actual == {"Date", "Price", "Open", "High", "Low", "Vol.", "Change %"}:
        return "investing_style_uploader"
    if actual == {"date", "open", "high", "low", "close", "volume", "ticker", "exchange"}:
        return "egx_ohlcv_uploader"
    return None


def _archive_date(value: str, schema: str) -> str:
    if schema == "investing_style_uploader":
        if not re.fullmatch(r"\d{2}/\d{2}/\d{4}", value):
            raise ValueError("invalid MM/DD/YYYY")
        return datetime.strptime(value, "%m/%d/%Y").date().isoformat()
    if schema == "egx_ohlcv_uploader":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}/00:00:00", value):
            raise ValueError("invalid source date label")
        return datetime.strptime(value, "%Y-%m-%d/00:00:00").date().isoformat()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2} 00:00:00[+-]\d{2}:\d{2}", value):
        raise ValueError("invalid offset date label")
    parsed = datetime.fromisoformat(value)
    # This is the uploader's date label. Offset compatibility is checked and
    # quarantined separately, so a contradictory timezone does not erase it.
    return parsed.date().isoformat()


def _file_symbol(name: str, schema: str) -> str:
    stem = PurePosixPath(name).stem
    if schema == "egx_ohlcv_uploader":
        match = re.fullmatch(r"EGX_([A-Z0-9]+)_ohlcv", stem)
        if not match:
            raise DataInspectionError("unrecognized_price_filename")
        return match.group(1)
    if not re.fullmatch(r"[A-Z0-9]+", stem):
        raise DataInspectionError("unrecognized_price_filename")
    return stem


def _archive_volume(value: str, issues: list[str]):
    text = value.strip()
    suffix = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([KMB])", text)
    if suffix:
        issues.append("volume_suffix_estimate_unverified")
        number = Decimal(suffix.group(1)) * {"K": 1000, "M": 1_000_000, "B": 1_000_000_000}[suffix.group(2)]
        return _number(number, "volume", issues, volume=True)
    if text == "-":
        issues.append("missing_volume")
        return None
    return _number(text, "volume", issues, volume=True, allow_text=True)


def _archive_row(source: dict, schema: str, symbol: str, mapping: dict | None, i: int,
                 today: date, previous: str | None, seen: set[str]) -> dict:
    row, issues = _base_row(mapping or {"symbol": symbol}), []
    row.update(source_symbol=symbol, source_record_index=i,
               identity_status="EXPLICIT_MAPPING_ASSERTION" if mapping else "FILENAME_SYMBOL_ONLY_UNMAPPED",
               source_timestamp=source.get("date" if schema == "egx_ohlcv_uploader" else "Date"))
    if not mapping or not mapping.get("isin"):
        issues.append("identity_unmapped")
    elif _native_symbol(mapping) != symbol:
        issues.append("ticker_mismatch")
    try:
        row["date"] = _archive_date(row["source_timestamp"], schema)
        if schema == "yahoo_uploader" and datetime.fromisoformat(row["source_timestamp"]).utcoffset() not in (timedelta(hours=2), timedelta(hours=3)):
            issues.append("source_timezone_offset_not_cairo")
    except (ValueError, TypeError):
        issues.append("invalid_trade_date")
    if row["date"]:
        if row["date"] in seen:
            issues.append("duplicate_session_date")
        # Investing CSVs are explicitly newest first; other sources oldest first.
        if previous and ((schema == "investing_style_uploader" and row["date"] > previous)
                         or (schema != "investing_style_uploader" and row["date"] < previous)):
            issues.append("date_out_of_order")
        seen.add(row["date"])
    for field in ("open", "high", "low", "close"):
        key = field if schema == "egx_ohlcv_uploader" else "Price" if field == "close" and schema == "investing_style_uploader" else field.title()
        row[field] = _number(source.get(key), field, issues, allow_text=True)
    volume_key = "volume" if schema == "egx_ohlcv_uploader" else "Vol." if schema == "investing_style_uploader" else "Volume"
    raw_volume = source.get(volume_key, "")
    row["volume"] = _archive_volume(raw_volume, issues)
    row["source_volume"] = raw_volume
    row["volume_basis"] = "PROVIDER_ROUNDED_ESTIMATE_UNVERIFIED" if "volume_suffix_estimate_unverified" in issues else "PROVIDER_REPORTED_UNVERIFIED"
    if schema == "egx_ohlcv_uploader":
        if source.get("ticker") != symbol:
            issues.append("ticker_mismatch")
        if source.get("exchange") != "EGX":
            issues.append("exchange_mismatch")
    if row["currency"] is None:
        issues.append("missing_currency")
    _session_flags(row["date"], today, issues)
    _ohlc_flags(row, issues)
    issues.append("uploader_price_basis_unverified")
    return _finish_row(row, issues, [])


def _explicit_mappings(mappings) -> dict[str, dict]:
    if mappings is None:
        return {}
    rows = mappings.values() if isinstance(mappings, dict) else mappings
    indexed = {}
    for mapping in rows:
        if not isinstance(mapping, dict) or not _native_symbol(mapping):
            raise DataInspectionError("invalid_explicit_mapping")
        symbol = _native_symbol(mapping)
        if symbol in indexed and indexed[symbol] != mapping:
            raise DataInspectionError("ambiguous_explicit_symbol_mapping")
        indexed[symbol] = mapping
    return indexed


def _uploader_mapping_inputs(archive: zipfile.ZipFile, infos: list[zipfile.ZipInfo]):
    inputs, indexed, total_rows = [], {}, 0
    for info in infos:
        if PurePosixPath(info.filename).name not in ("all_stocks_list.csv", "symbols.csv", "failed_stocks.csv"):
            continue
        payload = _read_entry(archive, info)
        fields, reader = _csv_data(payload)
        expected_fields = {
            "all_stocks_list.csv": {"country", "name", "full_name", "isin", "currency", "symbol"},
            "symbols.csv": {"Security Name", "Symbol"},
            "failed_stocks.csv": {"symbol", "name", "ticker"},
        }[PurePosixPath(info.filename).name]
        if set(fields) != expected_fields:
            raise DataInspectionError("mapping_csv_fieldset_mismatch")
        items = []
        for i, source in enumerate(reader):
            if i >= MAX_MAPPING_ROWS:
                raise DataInspectionError("mapping_row_limit_exceeded")
            total_rows += 1
            if total_rows > MAX_MAPPING_ROWS:
                raise DataInspectionError("archive_mapping_row_limit_exceeded")
            if None in source or any(v is None for v in source.values()):
                raise DataInspectionError("mapping_row_width_mismatch")
            items.append(source)
            if "isin" in source and "symbol" in source and info.filename.endswith("all_stocks_list.csv"):
                symbol = source["symbol"]
                if symbol in indexed and indexed[symbol] != source:
                    raise DataInspectionError("ambiguous_uploader_symbol_mapping")
                indexed[symbol] = source
        inputs.append({"filename": info.filename, "sha256": hashlib.sha256(payload).hexdigest(),
                       "fields": fields, "row_count": len(items), "records": items,
                       "identity_status": "UPLOADER_ASSERTION_NOT_CANONICAL_SECURITY_MASTER",
                       "purpose": "FAILED_SYMBOL_LIST" if "failed_stocks" in info.filename else "MAPPING_INPUT",
                       "admission": ADMISSION})
    return inputs, indexed


def iter_archive_price_rows(path, dataset, mappings=None) -> Iterator[dict]:
    """Stream bounded normalized price rows; never yields mapping/failed-list rows.

    Without explicit mappings, uploader ISIN/currency mappings are preserved as
    assertions; sources lacking an ISIN remain identity_unmapped quarantine.
    Events embedded in CSVs remain raw source fields, not PIT events.
    """
    path = Path(path)
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise DataInspectionError("archive_size_limit_exceeded")
    explicit = _explicit_mappings(mappings)
    with zipfile.ZipFile(path) as archive:
        infos = _safe_entries(archive)
        _, uploader = _uploader_mapping_inputs(archive, infos)
        for info in infos:
            if info.is_dir() or not info.filename.lower().endswith(".csv"):
                continue
            payload = _read_entry(archive, info)
            fields, reader = _csv_data(payload)
            schema = _price_schema(fields)
            if not schema:
                continue
            symbol = _file_symbol(info.filename, schema)
            mapping = explicit.get(symbol) or uploader.get(symbol)
            seen, previous = set(), None
            entry_hash = hashlib.sha256(payload).hexdigest()
            today = _now_date(mapping)
            for i, source in enumerate(reader):
                if i >= MAX_ROWS:
                    raise DataInspectionError("price_row_limit_exceeded")
                if None in source or any(v is None for v in source.values()):
                    raise DataInspectionError("price_row_width_mismatch")
                row = _archive_row(source, schema, symbol, mapping, i, today, previous, seen)
                previous = row["date"] or previous
                row.update(source_archive_entry=info.filename, source_entry_sha256=entry_hash,
                           source_dataset=dataset.get("id", dataset.get("slug")) if isinstance(dataset, dict) else str(dataset),
                           source_fields=json.dumps(source, ensure_ascii=False))
                if not explicit.get(symbol) and mapping:
                    row["identity_status"] = "UPLOADER_MAPPING_ASSERTION"
                yield row


def inventory_archive(path, dataset) -> dict:
    """Read every bounded CSV, proving file coverage from actual price rows.

    Archive errors are returned with status QUARANTINED; partial scans never
    claim complete coverage. README and mapping claims are recorded verbatim.
    """
    path = Path(path)
    result = {"dataset": dataset, "archive_path": str(path.resolve()), "sha256": None,
              "archive_bytes": None, "status": "QUARANTINED", "admission": ADMISSION,
              "files": [], "mapping_inputs": [], "readmes": [], "flags": [], "errors": [],
              "price_file_count": 0, "mapping_file_count": 0, "price_row_count": 0,
              "parsed_row_count": 0, "quarantined_row_count": 0, "issue_counts": {},
              "price_file_symbols": [], "price_file_symbol_count": 0,
              "symbols": [], "symbol_count": 0, "first_date": None, "last_date": None,
              "coverage_status": "UNPROVEN", "raw_price_basis": "UNKNOWN",
              "version_identity": "ARCHIVE_AND_MEMBER_CONTENT_SHA256",
              "calendar_validation": "WEEKDAY_CHECK_ONLY_NO_HOLIDAY_CALENDAR",
              "bounds": {"archive_bytes": MAX_ARCHIVE_BYTES, "total_uncompressed_bytes": MAX_TOTAL_BYTES,
                         "entry_bytes": MAX_FILE_BYTES, "files": MAX_FILES,
                         "compression_ratio": MAX_RATIO, "rows_per_price_file": MAX_ROWS,
                         "mapping_rows_per_file": MAX_MAPPING_ROWS, "utf8_only": True,
                         "extracts_or_executes_archive_content": False}}
    try:
        result["archive_bytes"] = path.stat().st_size
        if result["archive_bytes"] > MAX_ARCHIVE_BYTES:
            raise DataInspectionError("archive_size_limit_exceeded")
        result["sha256"] = _sha256_file(path)
        symbols, file_symbols, all_dates, currencies = set(), set(), [], set()
        archive_issues = Counter()
        with zipfile.ZipFile(path) as archive:
            infos = _safe_entries(archive)
            inputs, mappings = _uploader_mapping_inputs(archive, infos)
            result["mapping_inputs"] = inputs
            result["mapping_file_count"] = sum(x["purpose"] == "MAPPING_INPUT" for x in inputs)
            result["uncompressed_bytes"] = sum(info.file_size for info in infos)
            for info in infos:
                if info.is_dir():
                    continue
                payload = _read_entry(archive, info)
                entry = {"filename": info.filename, "sha256": hashlib.sha256(payload).hexdigest(),
                         "bytes": info.file_size, "compressed_bytes": info.compress_size,
                         "zip_timestamp_label": list(info.date_time),
                         "zip_timestamp_semantics": "ZIP_METADATA_NOT_PUBLICATION_OR_PIT_TIME",
                         "kind": "NON_PRICE_CONTENT", "flags": []}
                result["files"].append(entry)
                if "readme" in PurePosixPath(info.filename).name.lower():
                    if len(payload) > MAX_README_BYTES:
                        raise DataInspectionError("readme_preservation_limit_exceeded")
                    raw = payload.decode("utf-8-sig")
                    result["readmes"].append({"filename": info.filename, "sha256": entry["sha256"],
                                              "raw_text": raw})
                    text = raw.lower()
                    if "yahoo" in text:
                        result["flags"].append("uploader_claims_yahoo_upstream_no_independent_lineage")
                    if "cc0" in text and "all rights reserved" in text:
                        result["flags"].append("uploader_license_contradiction_cc0_and_all_rights_reserved")
                if not info.filename.lower().endswith(".csv"):
                    continue
                fields, reader = _csv_data(payload)
                entry["fields"] = fields
                schema = _price_schema(fields)
                if not schema:
                    entry["kind"] = "MAPPING_OR_METADATA_CSV" if any(x["filename"] == info.filename for x in inputs) else "UNRECOGNIZED_CSV"
                    count = 0
                    for source in reader:
                        count += 1
                        if count > MAX_ROWS:
                            raise DataInspectionError("csv_row_limit_exceeded")
                        if None in source or any(v is None for v in source.values()):
                            raise DataInspectionError("csv_row_width_mismatch")
                    entry["row_count"] = count
                    if entry["kind"] == "UNRECOGNIZED_CSV":
                        entry["flags"].append("unrecognized_csv_fieldset_no_price_interpretation")
                    continue
                symbol = _file_symbol(info.filename, schema)
                file_symbols.add(symbol)
                mapping = mappings.get(symbol)
                entry.update(kind="PRICE_CSV", schema=schema, symbol=symbol,
                             identity_status="UPLOADER_MAPPING_ASSERTION" if mapping else "FILENAME_SYMBOL_ONLY_UNMAPPED",
                             isin=mapping.get("isin") if mapping else None,
                             currency=_currency(mapping) if mapping else None,
                             date_format="MM/DD/YYYY" if schema == "investing_style_uploader" else
                             "YYYY-MM-DD/00:00:00_LABEL" if schema == "egx_ohlcv_uploader" else
                             "ISO_OFFSET_LOCAL_DATE_LABEL", raw_price_basis="UNKNOWN")
                if entry["currency"]:
                    currencies.add(entry["currency"])
                seen, previous, count, dated_close_count, numeric_valid_count, parsed_count = set(), None, 0, 0, 0, 0
                issues, dates = Counter(), []
                today = _now_date(mapping)
                for i, source in enumerate(reader):
                    if i >= MAX_ROWS:
                        raise DataInspectionError("price_row_limit_exceeded")
                    if None in source or any(v is None for v in source.values()):
                        raise DataInspectionError("price_row_width_mismatch")
                    row = _archive_row(source, schema, symbol, mapping, i, today, previous, seen)
                    previous = row["date"] or previous
                    row_flags = json.loads(row["quality_flags"])
                    issues.update(row_flags)
                    count += 1
                    parsed_count += row["record_status"] == "PARSED_RESEARCH_ONLY"
                    if row["date"]:
                        dates.append(row["date"])
                        if row["close"] is not None:
                            dated_close_count += 1
                    if all(row[field] is not None for field in ("open", "high", "low", "close", "volume")) and not any(f.startswith("invalid_") for f in row_flags):
                        numeric_valid_count += 1
                entry.update(row_count=count, dated_close_row_count=dated_close_count,
                             parsed_row_count=parsed_count, quarantined_row_count=count - parsed_count,
                             numerically_valid_row_count=numeric_valid_count,
                             unique_date_count=len(seen), first_date=min(dates) if dates else None,
                             last_date=max(dates) if dates else None, issue_counts=dict(sorted(issues.items())),
                             flags=sorted(issues), coverage_status="PROVEN_FROM_PRICE_CSV" if dated_close_count else "NO_VALID_DATED_CLOSE_ROWS")
                result["price_file_count"] += 1
                result["price_row_count"] += count
                result["parsed_row_count"] += parsed_count
                result["quarantined_row_count"] += count - parsed_count
                archive_issues.update(issues)
                if dated_close_count:
                    symbols.add(symbol)
                    all_dates.extend((min(dates), max(dates)))
            result["currencies_from_uploader_mapping"] = sorted(currencies)
            result["issue_counts"] = dict(sorted(archive_issues.items()))
            if result["quarantined_row_count"]:
                result["flags"].append("quarantined_rows_present_see_file_issue_counts")
            if "USD" in currencies and any("egyptian pound (egp)" in x["raw_text"].lower() for x in result["readmes"]):
                result["flags"].append("readme_egp_blanket_claim_conflicts_with_usd_mapping_lines")
            result["symbols"], result["symbol_count"] = sorted(symbols), len(symbols)
            result["price_file_symbols"], result["price_file_symbol_count"] = sorted(file_symbols), len(file_symbols)
            result["first_date"] = min(all_dates) if all_dates else None
            result["last_date"] = max(all_dates) if all_dates else None
            result["status"] = "INVENTORIED_RESEARCH_ONLY"
            result["coverage_status"] = "PROVEN_FROM_PRICE_CSV" if symbols else "NO_PRICE_COVERAGE_PROVEN"
            result["flags"].extend(["uploader_security_identity_unverified", "uploader_price_basis_unverified",
                                    "adjustment_and_pit_events_unverified", "historical_universe_not_point_in_time"])
    except (DataInspectionError, zipfile.BadZipFile, OSError, UnicodeError, csv.Error, ValueError) as exc:
        result["errors"].append(str(exc) if isinstance(exc, DataInspectionError) else type(exc).__name__ + ": " + str(exc))
        result["coverage_status"] = "PARTIAL_SCAN_NOT_COMPLETE_COVERAGE" if result["files"] else "UNPROVEN"
    result["flags"] = sorted(set(result["flags"]))
    return result
