"""Read the collector's retained whole-market (market-watch) pages, including the captures its own parser rejected.

Why this module exists
----------------------
The collector's snapshot step validates every row before it keeps any: one row that fails a per-row rule raises
``SnapshotFailure`` and the WHOLE capture is written with no ``rows.csv``. Between 18 and 25 October 2026 that happened
every day because one legitimate new listing — the subscription-rights instrument ``KORA_r1.CA`` — carries a lowercase
letter in its provider token, which the collector's ``[A-Z0-9][A-Z0-9.=_-]{0,63}`` rule rejects.

The bytes of every page were still retained in the collector's content-addressed store. This module reads them, verifies
each page against the sha256 the collector recorded, and rebuilds the observation. It is deliberately NOT a substitute for
fixing the collector: the collector still discards the universe, and every observation built here says so.

Rules this module keeps
-----------------------
* The identifier rule is the collector's, widened only to accept the case the provider actually uses. The ISIN check is
  unchanged and remains strict.
* A row that fails a per-row rule is REJECTED AND REPORTED with its raw values. It is never silently dropped and never
  quietly coerced into an identity.
* Advertised, returned, accepted and rejected are separate numbers; ``partial_universe`` is true when they differ.
* The original source values are kept on every row exactly as the source sent them.
* Nothing is downloaded. A page whose bytes do not match its recorded sha256 is refused, not used.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Iterator

# The collector's own rules, mirrored here so the two can be compared field by field (see ``egx_collection_v1/collect.py``).
ISIN_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
# Widened from ``[A-Z0-9][A-Z0-9.=_-]{0,63}`` to accept lowercase, which the provider uses for rights instruments
# (``KORA_r1.CA``). Nothing else about the shape changed.
IDENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.=_-]{0,63}\Z")
RIGHTS_TOKEN = re.compile(r"_r\d+\.CA\Z", re.IGNORECASE)

REQUIRED = ("reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice", "openPrice",
            "volume", "high", "low")

# Row-level rejection reasons. Each is attributable to the row itself, which is what makes row-level quarantine honest.
BAD_ISIN = "invalid_isin"
BAD_IDENTIFIER = "invalid_source_identifier"
BAD_NAME = "invalid_name_or_currency"
BAD_SCHEMA = "incomplete_row_schema"
BAD_NUMBER = "invalid_source_number"
BAD_DATE = "invalid_source_date_label"
DUPLICATE = "duplicate_isin"


class CaptureUnreadable(ValueError):
    """A capture's provenance record cannot be read, so nothing about that capture can be asserted."""


def instrument_kind_basis(row: dict[str, Any]) -> str:
    """How the instrument kind was decided, so a default is never mistaken for an observation.

    ``SOURCE_TYPE_FIELD`` — the source's own ``typeName`` said bond or fund;
    ``SOURCE_NAME``       — the source's name or provider token said rights, ETF or fund certificates;
    ``DEFAULT_EQUITY``    — nothing in the row said otherwise, so EQUITY is the fallback, not a statement by the source.

    This exists because 218 of the 224 rows in the 25 October universe are the fallback: reporting them all as
    ``SOURCE_NAME`` would claim the source classified them, which it did not.
    """
    name = str(row.get("name") or "").lower()
    type_name = str(row.get("typeName") or "").lower()
    token = str(row.get("reuters") or "")
    if "subscription rights" in name or "rights of" in name or RIGHTS_TOKEN.search(token):
        return "SOURCE_NAME"
    if "bond" in type_name or "fund" in type_name or "etf" in type_name:
        return "SOURCE_TYPE_FIELD"
    if ("etf" in name or "etf" in token.lower() or "exchange traded" in name or "index fund" in name
            or "fund certificate" in name or "certificates of" in name or "investment fund" in name
            or "mutual fund" in name):
        return "SOURCE_NAME"
    return "DEFAULT_EQUITY"


def instrument_kind(row: dict[str, Any]) -> str:
    """What the source's own fields say the instrument is.

    A subscription-rights instrument is a different security from the underlying share (its own ISIN, its own price and
    volume, and no comparability with an equity's), so it must not enter an equity view as one. ``symbolType`` does not
    distinguish any of these cases — the rights row, the bond, the index ETF and the two fund-certificate lines all carry
    the same ``C`` — so the source NAME and the provider token are the evidence used. Where the name says nothing, the row
    is reported as EQUITY, which is what the great majority of the universe is, and the classification basis is recorded
    beside it so a wrong guess is visible rather than silent.
    """
    name = str(row.get("name") or "").lower()
    token = str(row.get("reuters") or "").lower()
    type_name = str(row.get("typeName") or "").lower()
    if "subscription rights" in name or "rights of" in name or RIGHTS_TOKEN.search(token):
        return "RIGHTS"
    # BOND is decided by the source's own type field only. A name-based rule is wrong here: "Egyptian Arabian (Themar) for
    # Securities & Bonds Brokerage" is a brokerage COMPANY, not a bond, and a name that merely contains "bond" would put a
    # company into the bond category. Where the source states no type, the row stays EQUITY (the great majority of the
    # universe) and the classification basis beside it says so.
    if "bond" in type_name:
        return "BOND"
    if ("etf" in name or "etf" in token or "etf" in type_name or "exchange traded" in name or "index fund" in name
            or "fund certificate" in name or "certificates of" in name or "investment fund" in name
            or "mutual fund" in name or "fund" in type_name):
        return "FUND"
    return "EQUITY"


def _reject(row: dict[str, Any]) -> str | None:
    """Why this row cannot be accepted as an observation, or None. Every reason is visible in the row itself."""
    if not isinstance(row, dict):
        return BAD_SCHEMA
    if any(k not in row for k in REQUIRED):
        return BAD_SCHEMA
    if not ISIN_RE.match(str(row.get("isin") or "")):
        return BAD_ISIN
    if not isinstance(row.get("reuters"), str) or (row["reuters"] and not IDENT_RE.match(row["reuters"])):
        return BAD_IDENTIFIER
    if not isinstance(row.get("name"), str) or not row["name"].strip() or not isinstance(row.get("currShort"), str):
        return BAD_NAME
    for field in ("lastPrice", "closePrice", "openPrice", "volume", "high", "low"):
        v = row.get(field)
        if v is None or isinstance(v, bool):
            return BAD_NUMBER
        try:
            num = float(str(v))
        except (TypeError, ValueError):
            return BAD_NUMBER
        if num != num or num in (float("inf"), float("-inf")) or num < 0:
            return BAD_NUMBER
    for field in ("lastTradeDate", "writeTime"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            return BAD_DATE
    if not re.match(r"\d{4}-\d{2}-\d{2}", str(row["lastTradeDate"])):
        return BAD_DATE
    return None


def _verified(root: Path, sha: str) -> bool:
    """True only when the retained bytes still hash to ``sha``. A hash merely being PRESENT is not verification."""
    if not sha:
        return False
    p = Path(root) / "raw" / sha[:2] / f"{sha}.bin"
    return p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == sha


def _raw_page(root: Path, sha: str) -> tuple[dict[str, Any] | None, str]:
    """The retained page for ``sha``, re-hashed. Returns (document, verification)."""
    p = Path(root) / "raw" / sha[:2] / f"{sha}.bin"
    if not p.is_file():
        return None, "RAW_MISSING"
    data = p.read_bytes()
    if hashlib.sha256(data).hexdigest() != sha:
        return None, "RAW_HASH_MISMATCH"
    try:
        return json.loads(data), "RAW_HASH_MATCH"
    except ValueError:
        return None, "RAW_NOT_JSON"


def _read_json_record(cap: Path, filename: str) -> dict[str, Any]:
    """Read a capture JSON object record, or raise ``CaptureUnreadable``."""
    try:
        rec = json.loads((cap / filename).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CaptureUnreadable(f"{cap.name}: {filename} cannot be read ({type(e).__name__}: {e})") from e
    if not isinstance(rec, dict):
        raise CaptureUnreadable(f"{cap.name}: {filename} is not a JSON object")
    return rec


def _read_provenance(cap: Path) -> dict[str, Any]:
    """The capture's provenance, or ``CaptureUnreadable`` naming the record and the parse failure."""
    return _read_json_record(cap, "provenance.json")


def _normalize_interruption_provenance(raw_intr: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize an ``interruption.json`` record into snapshot provenance if it represents a whole-market attempt.

    Non-snapshot interruptions (such as history or empty-request attempts with no ``kind == "snapshot"``) return
    ``None`` so they are not misclassified as whole-market snapshot attempts.
    """
    requests = [r for r in (raw_intr.get("requests") or []) if isinstance(r, dict)]
    is_snapshot = raw_intr.get("kind") == "snapshot" or any(
        "market-watch" in str(r.get("source_url") or r.get("final_url") or r.get("url") or "").lower()
        for r in requests
    )
    if not is_snapshot:
        return None
    first_req = requests[0] if requests else {}
    started_raw = str(raw_intr.get("started_at_utc") or "").strip()
    fallback_day = started_raw[:10] if len(started_raw) >= 10 else None
    day_key = raw_intr.get("day_key") or first_req.get("cairo_day") or first_req.get("utc_day") or fallback_day
    fetched_at_utc = (
        raw_intr.get("fetched_at_utc")
        or first_req.get("fetched_at_utc")
        or first_req.get("started_at_utc")
        or raw_intr.get("started_at_utc")
        or raw_intr.get("finished_at_utc")
    )
    base_err = str(raw_intr.get("error") or "Collector attempt interrupted").strip()
    req_err = next(
        (str(r.get("error")).strip() for r in requests if isinstance(r.get("error"), str) and r.get("error").strip()),
        None,
    )
    combined_err = f"{base_err} ({req_err})" if req_err and req_err not in base_err else base_err
    return {
        "source": raw_intr.get("source") or "egx",
        "kind": "snapshot",
        "day_key": day_key,
        "fetched_at_utc": fetched_at_utc,
        "finished_at_utc": raw_intr.get("finished_at_utc"),
        "error": combined_err,
        "requests": requests,
        "_interrupted_capture": True,
    }


def read_snapshot_pages(root: Path | str, capture: Path | str, *,
                        provenance: dict[str, Any] | None = None) -> dict[str, Any]:
    """Rebuild one snapshot capture's observation from its retained pages.

    Returns ``{rows, coverage, pages, fetched_at_utc, day_key, collector_status, collector_error, verification,
    advertised}``. ``rows`` carry every original source field plus ``instrument_kind`` and ``raw_verified``.

    ``provenance`` lets a caller that already parsed the record pass it in, so one record is parsed once and a capture cannot
    be judged from a different read than the one the caller used to choose its path.
    """
    root, cap = Path(root), Path(capture)
    if provenance is not None:
        prov = provenance
    elif (cap / "provenance.json").is_file():
        prov = _read_provenance(cap)
    elif (cap / "interruption.json").is_file():
        raw_intr = _read_json_record(cap, "interruption.json")
        prov = _normalize_interruption_provenance(raw_intr) or raw_intr
    else:
        prov = _read_provenance(cap)
    requests = [r for r in prov.get("requests") or [] if isinstance(r, dict) and r.get("raw_sha256")]
    rows: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    rejected_rows: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    advertised: int | None = None
    seen: set[str] = set()
    verification: set[str] = set()

    for req in requests:
        sha = str(req["raw_sha256"])
        doc, check = _raw_page(root, sha)
        verification.add(check)
        pages.append({"raw_sha256": sha, "verification": check, "http_status": req.get("http_status"),
                      "source_url": req.get("source_url") or req.get("final_url") or req.get("url")})
        if doc is None:
            continue
        if check != "RAW_HASH_MATCH":
            # Bytes that do not match the hash the collector recorded are not evidence. A page that fails verification
            # contributes no records at all — previously it was reported as mismatched and then used anyway.
            continue
        total = doc.get("totalCount")
        if isinstance(total, int):
            advertised = total if advertised is None else advertised
        data = (doc.get("data") or {}).get("data") if isinstance(doc.get("data"), dict) else None
        if not isinstance(data, list):
            pages[-1]["envelope"] = "NOT_A_MARKET_WATCH_PAGE"
            continue
        for item in data:
            why = _reject(item)
            if why is None and item["isin"] in seen:
                why = DUPLICATE
            if why:
                rejected[why] = rejected.get(why, 0) + 1
                safe = item if isinstance(item, dict) else {}
                rejected_rows.append({"reason": why, "isin": safe.get("isin"),
                                      "reuters": safe.get("reuters"), "name": safe.get("name")})
                continue
            seen.add(item["isin"])
            out = dict(item)
            out.update(instrument_kind=instrument_kind(item), raw_sha256=sha,
                       source_url=req.get("source_url") or req.get("final_url") or req.get("url"),
                       fetched_at_utc=req.get("fetched_at_utc") or prov.get("fetched_at_utc"),
                       raw_verified=True,
                       source_last_trade_date=item.get("lastTradeDate"), source_write_time=item.get("writeTime"),
                       date_status="UNVERIFIED_LASTTRADEDATE_VS_WRITETIME",
                       open_semantics="SOURCE_FIELD_UNVERIFIED_AS_TRADED_OPEN", price_basis="UNKNOWN")
            rows.append(out)

    returned = len(rows) + sum(rejected.values())
    # The collection time, in order of how directly the record states it. A failed capture's provenance often carries no
    # top-level `fetched_at_utc` (only `finished_at_utc` and the attempt id in the folder name), and leaving it null makes a
    # quote look like it has no collection time at all.
    collected = prov.get("fetched_at_utc") or prov.get("finished_at_utc") or next(
        (r.get("fetched_at_utc") for r in requests if r.get("fetched_at_utc")), None)
    return {
        "capture": cap.name, "day_key": prov.get("day_key"), "fetched_at_utc": collected,
        "collector_status": "SUCCEEDED" if not prov.get("error") else "FAILED",
        "collector_error": prov.get("error"),
        "source": "interrupted_capture" if prov.get("_interrupted_capture") else "recovered_from_raw",
        "rows": rows, "pages": pages,
        "verification": sorted(verification),
        "coverage": coverage_record(advertised, len(rows), rejected_rows, rejected),
        "rejected_rows": rejected_rows[:50],          # kept at top level for existing consumers; coverage is the source
    }


def _capture_dirs(root: Path) -> Iterator[Path]:
    """Every capture folder that has a provenance or interruption record, oldest first.

    The record is NOT parsed here. It used to be parsed to filter for snapshot captures and then parsed again by the caller,
    so a record could change between the two reads — and an unreadable one was silently dropped by the filter and then raised
    by the caller, killing the build. The caller now parses it once and turns a bad record into a reported gap.
    """
    caps = Path(root) / "captures"
    if not caps.is_dir():
        return
    for d in sorted(caps.iterdir()):
        if d.is_dir() and ((d / "provenance.json").is_file() or (d / "interruption.json").is_file()):
            yield d


def coverage_record(advertised: int | None, accepted: int, rejected_rows: list[dict[str, Any]],
                    rejected_reasons: dict[str, int], *, expect_complete_when_empty: bool = False) -> dict[str, Any]:
    """THE coverage record. Both paths call this, because building it twice is how three separate defects happened.

    The invariants a consumer can assert on the result:
      * ``returned == accepted + rejected``
      * ``rejected == sum(rejected_reasons.values())``
      * ``len(rejected_rows) + rejected_rows_truncated == rejected``

    ``partial_universe`` is true whenever anything was rejected, whenever the advertised count is unknown, or whenever
    returned falls short of advertised. A capture that claims success but delivered no rows is NOT a complete empty
    universe — that distinction is the whole point of the field.
    """
    rejected = len(rejected_rows)
    returned = accepted + rejected
    # An empty result is complete ONLY when the caller says an empty universe is a legitimate outcome for this source.
    # `0 == 0` would otherwise make a capture that delivered nothing look like a full universe — the exact over-claim
    # this field exists to prevent, and the regression a shared builder introduced by not carrying the clause over.
    complete = (advertised is not None and returned == advertised
                and (accepted > 0 or expect_complete_when_empty))
    return {
        "advertised": advertised, "returned": returned, "accepted": accepted, "rejected": rejected,
        "rejected_reasons": dict(rejected_reasons),
        "partial_universe": bool(rejected or not complete),
        "rejected_rows": rejected_rows[:50],
        "rejected_rows_listed": min(rejected, 50),
        "rejected_rows_truncated": max(0, rejected - 50),
    }


def _rows_from_capture(root: Path, cap: Path) -> tuple[list[dict[str, Any]], dict[str, int], list[dict[str, Any]]]:
    """A successful capture's own rows, verified and validated the same way the recovered path does.

    A row from ``rows.csv`` is NOT trusted because the capture says it succeeded: its raw page is re-hashed here, and the
    row goes through the same per-row rules as a recovered row. Without this, a successful capture's rows claimed
    ``RAW_HASH_MATCH`` on the strength of a hash merely being present, and a non-ISIN or a non-finite number would have
    reached the snapshot unchecked — the false provenance would have become the normal path the moment the collector was
    repaired.
    """
    import csv

    f = cap / "rows.csv"
    if not f.is_file():
        return [], {}, []
    with f.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}
    rejected_rows: list[dict[str, Any]] = []
    verified: dict[str, bool] = {}
    for r in rows:
        r = dict(r)
        sha = r.get("raw_sha256") or ""
        if sha not in verified:
            verified[sha] = _verified(root, sha) if sha else False
        r["raw_verified"] = verified[sha]
        why = _reject(r)                               # the same rules a recovered row must pass
        if why is not None:
            # A dropped row must be COUNTED, or the coverage numbers cannot reconcile: 222 rows minus two rejected
            # would have read as 222 accepted out of 222 returned, which is the "partial presented as complete" defect
            # this module exists to prevent. It was doing exactly that on the capture path.
            rejected[why] = rejected.get(why, 0) + 1
            rejected_rows.append({"reason": why, "isin": r.get("isin"), "reuters": r.get("reuters"),
                                  "name": r.get("name")})
            continue
        r.setdefault("instrument_kind", instrument_kind(r))
        out.append(r)
    return out, rejected, rejected_rows


def whole_market_observations(root: Path | str,
                              problems: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """One observation per snapshot capture, oldest first.

    A successful capture uses its own ``rows.csv``. A failed capture is rebuilt from the retained pages, and keeps its
    failure: ``collector_status`` stays ``FAILED`` with the collector's error, and ``source`` says
    ``recovered_from_raw`` so a reader can never mistake the recovery for a successful collection.

    A capture whose ``provenance.json`` cannot be read becomes an observation with ``collector_status: "UNREADABLE"``, no
    rows and an unknown universe. It is reported, never dropped: dropping it would make a corrupt newest capture look like
    an older successful one is current. ``problems`` collects the same gaps for a caller that reports them separately.
    """
    root = Path(root)
    out: list[dict[str, Any]] = []
    for cap in _capture_dirs(root):
        try:
            if (cap / "provenance.json").is_file():
                prov = _read_provenance(cap)
            else:
                intr = _read_json_record(cap, "interruption.json")
                prov = _normalize_interruption_provenance(intr)
                if prov is None:
                    continue
        except CaptureUnreadable as e:
            if problems is not None:
                problems.append({"capture": cap.name, "code": "PROVENANCE_UNREADABLE", "error": str(e)})
            out.append({
                "capture": cap.name, "day_key": None, "fetched_at_utc": None,
                "collector_status": "UNREADABLE", "collector_error": str(e),
                "source": "unreadable_provenance", "rows": [], "pages": [],
                "verification": ["PROVENANCE_UNREADABLE"],
                "coverage": coverage_record(None, 0, [], {}),   # unknown universe: partial by definition, never complete
                "rejected_rows": [],
            })
            continue
        # The record parsed. A non-snapshot capture (a history, a refresh) is not a whole-market observation.
        if prov.get("kind") != "snapshot":
            continue
        failed = bool(prov.get("error"))
        if failed:
            out.append(read_snapshot_pages(root, cap, provenance=prov))
            continue
        rows, rejected, rejected_rows = _rows_from_capture(root, cap)
        quality = {}
        qf = cap / "quality.json"
        if qf.is_file():
            try:
                parsed = json.loads(qf.read_text(encoding="utf-8"))
                quality = parsed if isinstance(parsed, dict) else {}
            except (OSError, ValueError):
                quality = {}
        out.append({
            "capture": cap.name, "day_key": prov.get("day_key"), "fetched_at_utc": prov.get("fetched_at_utc"),
            "collector_status": "SUCCEEDED", "collector_error": None, "source": "capture",
            # Derived from the rows' own verification, never from "there are rows": the same defect class as claiming a
            # hash matched because a hash was present.
            "rows": rows, "pages": [],
            "verification": (["RAW_HASH_MATCH"] if rows and all(r.get("raw_verified") is True for r in rows)
                             else (["UNVERIFIED"] if rows else ["NO_ROWS"])),
            "coverage": coverage_record(quality.get("row_count"), len(rows), rejected_rows, rejected),
            "rejected_rows": rejected_rows[:50],      # kept at top level for existing consumers; coverage is the source
        })
    return out


__all__ = ["read_snapshot_pages", "whole_market_observations", "instrument_kind", "CaptureUnreadable",
           "ISIN_RE", "IDENT_RE", "BAD_ISIN", "BAD_IDENTIFIER", "BAD_NAME", "BAD_SCHEMA", "BAD_NUMBER", "BAD_DATE",
           "DUPLICATE"]
