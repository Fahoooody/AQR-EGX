"""Offline EGX disclosure recovery using retained request evidence and page bytes.

A complete day means complete within the supplied feed capture and its filters.
The source's date label has no certified timezone. This ledger does not admit
data, certify publication time, or imply the app knew a record before import.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from typing import Iterable
from zoneinfo import ZoneInfo

from egxlab.staging.egx_disclosures import (
    FEED_URL,
    MAX_RESPONSE_BYTES,
    DisclosureFetchError,
    RequestEvidence,
    SourceRefused,
    build_payload,
    parse_feed,
)

CAIRO = ZoneInfo("Africa/Cairo")
MAX_PAGE_BATCH_SPAN = timedelta(minutes=15)
MAX_DISCLOSURE_CODE = 2**63 - 1


@dataclass(frozen=True)
class CapturedPage:
    body: bytes
    request: RequestEvidence


@dataclass(frozen=True)
class DayResult:
    state: str
    reason: str
    item_count: int = 0


@dataclass(frozen=True)
class DayStatus:
    last_attempt_at_utc: str | None
    last_complete_at_utc: str | None
    result: DayResult


@dataclass(frozen=True)
class Revision:
    code: int
    source_published_raw: str
    heading_en: str
    heading_ar: str
    first_seen_at_utc: str
    content_sha256: str
    page_sha256: str


def _utc(value: datetime) -> str:
    if value.utcoffset() is None:
        raise ValueError("capture and attempt times must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _read_day(
    day: date, pages: Iterable[CapturedPage], attempted_at: str
) -> tuple[list[Revision], str]:
    revisions: list[Revision] = []
    hashes: list[str] = []
    codes: set[int] = set()
    expected = None
    page_count = 0
    batch_start = previous_finish = None
    for page_count, page in enumerate(pages, start=1):
        req = page.request
        params = req.parameters
        size = params.get("pageSize")
        if (
            req.url != FEED_URL
            or req.method != "POST"
            or req.cookies_sent
            or req.authorization_sent
            or type(size) is not int
            or params != build_payload(page=page_count, page_size=size, date_from=str(day), date_to=str(day))
        ):
            raise ValueError("page request does not match the day, filter and page expected")
        started = datetime.fromisoformat(req.started_at_utc)
        finished = datetime.fromisoformat(req.finished_at_utc)
        started_at, captured_at = _utc(started), _utc(finished)
        if started.astimezone(CAIRO).date() <= day:
            raise ValueError("a capture before the requested Cairo day ended cannot close the gap")
        if batch_start is None:
            batch_start = started
        if (
            not started_at <= captured_at <= attempted_at
            or (previous_finish is not None and previous_finish > started_at)
            or finished - batch_start > MAX_PAGE_BATCH_SPAN
        ):
            raise ValueError("pages are outside one ordered capture batch")
        previous_finish = captured_at
        if req.status in {401, 403, 429}:
            raise SourceRefused(f"feed refused access (HTTP {req.status})")
        digest = sha256(page.body).hexdigest()
        if (
            req.truncated
            or req.status not in range(200, 300)
            or req.raw_sha256 != digest
            or req.response_bytes != len(page.body)
            or len(page.body) > MAX_RESPONSE_BYTES
        ):
            raise ValueError("page evidence is incomplete, mismatched or outside capture time")
        capture = parse_feed(page.body, request=req)
        total = capture.total_count
        if type(total) is not int or total < 0:
            raise ValueError("page has no usable total item count")
        expected_pages = max(1, (total + size - 1) // size)
        metadata = (total, size, capture.total_pages)
        if expected is None:
            expected = metadata
        if (
            expected != metadata
            or type(capture.page_number) is not int
            or capture.page_number != page_count
            or type(capture.page_size) is not int
            or capture.page_size != size
            or type(capture.total_pages) is not int
            or capture.total_pages not in ({0, 1} if total == 0 else {expected_pages})
            or page_count > expected_pages
            or len(capture.records) != min(size, total - (page_count - 1) * size)
            or capture.invalid_rows
            or capture.duplicate_codes
        ):
            raise ValueError("missing, invalid, duplicate or inconsistent page rows")
        hashes.append(f"{digest}:{captured_at}")
        for item in capture.records:
            if type(item.code) is not int or not 0 < item.code <= MAX_DISCLOSURE_CODE or item.code in codes:
                raise ValueError("duplicate or invalid disclosure code across pages")
            if datetime.fromisoformat(item.published_at_raw).date() != day:
                raise ValueError("the source date label is outside the requested day")
            codes.add(item.code)
            fingerprint = sha256(json.dumps(
                item.source, sort_keys=True, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")).hexdigest()
            revisions.append(Revision(
                item.code, item.published_at_raw, item.heading_en, item.heading_ar,
                captured_at, fingerprint, digest,
            ))
    if expected is None or page_count != max(1, expected[2]) or len(codes) != expected[0]:
        raise ValueError("the capture did not prove complete pagination")
    return revisions, sha256(":".join(hashes).encode("ascii")).hexdigest()


_SCHEMA = """
CREATE TABLE IF NOT EXISTS recovery_attempt (
    day TEXT NOT NULL,
    attempted_at TEXT NOT NULL,
    state TEXT NOT NULL,
    reason TEXT NOT NULL,
    item_count INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    PRIMARY KEY (day, attempted_at)
);
CREATE TABLE IF NOT EXISTS recovery_sighting (
    code INTEGER NOT NULL,
    captured_at TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    heading_en TEXT NOT NULL,
    heading_ar TEXT NOT NULL,
    source_published_raw TEXT NOT NULL,
    page_sha256 TEXT NOT NULL,
    PRIMARY KEY (code, captured_at)
);
"""


class RecoveryLedger:
    """Durable progress for the existing EGX issuer disclosure feed."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript(_SCHEMA)

    def replay(
        self, day: date, pages: Iterable[CapturedPage], *, attempted_at: datetime
    ) -> DayResult:
        stamp = _utc(attempted_at)
        if day > attempted_at.astimezone(CAIRO).date():
            raise ValueError("the requested day is after the Cairo day of the attempt")
        items: list[Revision] = []
        fingerprint = ""
        try:
            items, fingerprint = _read_day(day, pages, stamp)
        except SourceRefused as exc:
            result = DayResult("REFUSED", str(exc))
        except (DisclosureFetchError, OSError, KeyError, ValueError, AttributeError, TypeError) as exc:
            result = DayResult("INCOMPLETE", str(exc))
        else:
            result = DayResult("COMPLETE", "All captured feed pages accounted for", len(items))
        return self._record_attempt(day, stamp, result, items, fingerprint)

    def record_failure(self, day: date, state: str, reason: str, *, attempted_at: datetime) -> DayResult:
        if state not in {"REFUSED", "INCOMPLETE"} or day >= attempted_at.astimezone(CAIRO).date():
            raise ValueError("record a refusal or incomplete attempt for an ended day")
        return self._record_attempt(day, _utc(attempted_at), DayResult(state, reason), [], "")

    def _record_attempt(self, day: date, stamp: str, result: DayResult,
                        items: list[Revision], fingerprint: str) -> DayResult:
        row = (result.state, result.reason, result.item_count, fingerprint)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            prior = conn.execute(
                "SELECT state, reason, item_count, fingerprint FROM recovery_attempt WHERE day=? AND attempted_at=?",
                (str(day), stamp),
            ).fetchone()
            if prior is not None:
                if prior != row:
                    raise ValueError("different attempt evidence is already recorded at this time")
                return result
            for item in items:
                self._record_sighting(conn, item)
            conn.execute("INSERT INTO recovery_attempt VALUES (?, ?, ?, ?, ?, ?)", (str(day), stamp, *row))
        return result

    @staticmethod
    def _record_sighting(conn: sqlite3.Connection, item: Revision) -> None:
        key = (item.code, item.first_seen_at_utc)
        prior = conn.execute(
            "SELECT content_sha256 FROM recovery_sighting WHERE code=? AND captured_at=?", key
        ).fetchone()
        if prior is not None:
            if prior[0] != item.content_sha256:
                raise ValueError("different content for the same disclosure and capture time")
            return
        conn.execute(
            "INSERT INTO recovery_sighting VALUES (?, ?, ?, ?, ?, ?, ?)",
            (*key, item.content_sha256, item.heading_en, item.heading_ar, item.source_published_raw, item.page_sha256),
        )

    def due_days(self, first: date, through: date, *, overlap_days: int = 3, limit: int = 7) -> tuple[date, ...]:
        if first > through or overlap_days < 0 or limit < 1:
            raise ValueError("choose an ordered date span, nonnegative overlap and a positive day limit")
        with closing(sqlite3.connect(self.path)) as conn:
            latest = {
                date.fromisoformat(day): (state, attempted_at)
                for day, state, attempted_at in conn.execute(
                    """SELECT a.day, a.state, a.attempted_at FROM recovery_attempt a WHERE a.day BETWEEN ? AND ?
                    AND a.attempted_at = (SELECT max(b.attempted_at) FROM recovery_attempt b WHERE b.day=a.day)""",
                    (str(first), str(through)),
                )
            }
        due = []
        for offset in range((through - first).days + 1):
            day = first + timedelta(days=offset)
            state, last = latest.get(day, ("MISSING", ""))
            if state != "COMPLETE" or (through - day).days < overlap_days:
                due.append((state == "COMPLETE", last, day))
        return tuple(day for _, _, day in sorted(due)[:limit])

    def day_status(self, day: date) -> DayStatus:
        with closing(sqlite3.connect(self.path)) as conn:
            last = conn.execute(
                """SELECT attempted_at, state, reason, item_count,
                          (SELECT max(b.attempted_at) FROM recovery_attempt b
                           WHERE b.day=a.day AND b.state='COMPLETE')
                   FROM recovery_attempt a
                   WHERE day=? ORDER BY attempted_at DESC LIMIT 1""", (str(day),),
            ).fetchone()
        if last is None:
            return DayStatus(None, None, DayResult("MISSING", "No saved recovery attempt for this date"))
        attempted, state, reason, count, complete = last
        return DayStatus(attempted, complete, DayResult(state, reason, count))

    def revisions(self, code: int) -> tuple[Revision, ...]:
        with closing(sqlite3.connect(self.path)) as conn:
            rows = conn.execute(
                """SELECT code, source_published_raw, heading_en, heading_ar, captured_at, content_sha256, page_sha256
                FROM (SELECT *, lag(content_sha256) OVER (ORDER BY captured_at) AS previous
                      FROM recovery_sighting WHERE code=?)
                WHERE previous IS NULL OR previous <> content_sha256 ORDER BY captured_at""",
                (code,),
            )
            return tuple(Revision(*row) for row in rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, type=Path, help="Path to a separate scratch or research ledger.")
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan", help="List the next dates needing capture or an overlap recheck.")
    plan.add_argument("first", type=date.fromisoformat)
    plan.add_argument("through", type=date.fromisoformat)
    plan.add_argument("--overlap-days", type=int, default=3)
    plan.add_argument("--limit", type=int, default=7)
    status = sub.add_parser("status", help="Show the last attempt and last complete capture for a date.")
    status.add_argument("day", type=date.fromisoformat)
    replay = sub.add_parser("replay", help="Validate a saved single-day manifest and its page files.")
    replay.add_argument("manifest", type=Path)
    args = parser.parse_args(argv)
    try:
        ledger = RecoveryLedger(args.ledger)
        if args.command == "plan":
            days = ledger.due_days(args.first, args.through, overlap_days=args.overlap_days, limit=args.limit)
            print(json.dumps({"due_days": [str(day) for day in days]}))
            return 0
        if args.command == "status":
            print(json.dumps(asdict(ledger.day_status(args.day))))
            return 0
        manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
        pages = (
            CapturedPage((args.manifest.parent / page["file"]).read_bytes(), RequestEvidence(**page["request"]))
            for page in manifest["pages"]
        )
        result = ledger.replay(
            date.fromisoformat(manifest["day"]), pages,
            attempted_at=datetime.fromisoformat(manifest["attempted_at_utc"]),
        )
    except (KeyError, OSError, TypeError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(asdict(result)))
    return 0 if result.state == "COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
