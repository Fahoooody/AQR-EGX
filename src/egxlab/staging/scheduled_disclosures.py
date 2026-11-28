"""Run bounded EGX disclosure metadata recovery inside the native EGX budget."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, build_opener

from egxlab.staging.egx_disclosures import FEED_URL, DisclosureFetchError, EgxDisclosureClient, SourceRefused

if __package__:
    from .disclosure_recovery import CAIRO, CapturedPage, RecoveryLedger
else:
    from disclosure_recovery import CAIRO, CapturedPage, RecoveryLedger

EGX_CAP = 25
RECOVERY_CAP = 4
PAGE_SIZE = 100
MIN_INTERVAL = 2.5
SINCE = date(2026, 10, 26)
FIRST_KNOWN_MISSED_DAY = date(2026, 11, 26)
KIND = "disclosure-day"


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SharedEGXOpener:
    def __init__(self, writer, attempt_id: int, day: date):
        self.writer = writer
        self.attempt_id = attempt_id
        self.day = day
        self.transport = build_opener(NoRedirects())
        self.raw = b""
        self.last_call = None
        self.sent = 0

    @contextmanager
    def open(self, request, *, timeout):
        if request.full_url != FEED_URL or request.get_method() != "POST":
            raise ValueError("Only the reviewed disclosure route may be used")
        self.raw = b""
        db = self.writer.db
        source = db.execute("SELECT * FROM source_state WHERE source='egx'").fetchone()
        clock = datetime.now(timezone.utc)
        if source["last_call_at_utc"]:
            delay = MIN_INTERVAL - (clock - datetime.fromisoformat(source["last_call_at_utc"])).total_seconds()
            if delay > 0:
                time.sleep(min(MIN_INTERVAL, delay))
        clock = datetime.now(timezone.utc)
        if clock.astimezone(CAIRO).date() != self.day:
            raise DisclosureFetchError("Cairo day changed before dispatch")
        with self.writer.transaction():
            if source["cooldown_until_utc"] and datetime.fromisoformat(source["cooldown_until_utc"]) > clock:
                raise DisclosureFetchError("Shared EGX cooldown is active")
            if _allowance(db, self.day) <= 0:
                raise DisclosureFetchError("Shared EGX allowance is exhausted")
            self.last_call = db.execute(
                """INSERT INTO provider_calls(source,attempt_id,utc_day,cairo_day,started_at_utc,source_url)
                   VALUES('egx',?,?,?,?,?)""",
                (self.attempt_id, str(clock.date()), str(self.day), clock.isoformat(), FEED_URL),
            ).lastrowid
            db.execute("UPDATE source_state SET last_call_at_utc=? WHERE source='egx'", (clock.isoformat(),))
        self.sent += 1
        try:
            with self.transport.open(request, timeout=timeout) as response:
                read = response.read

                def read_page(size):
                    self.raw = read(size)
                    return self.raw

                response.read = read_page
                yield response
        except HTTPError as error:
            db.execute("UPDATE provider_calls SET http_status=? WHERE id=?", (error.code, self.last_call))
            raise


def _allowance(db, today: date) -> int:
    total, caught_up = db.execute(
        """SELECT count(*),coalesce(sum(CASE WHEN t.kind=? THEN 1 ELSE 0 END),0)
           FROM provider_calls c LEFT JOIN attempts a ON a.id=c.attempt_id LEFT JOIN tasks t ON t.id=a.task_id
           WHERE c.source='egx' AND c.cairo_day=?""", (KIND, str(today)),
    ).fetchone()
    return max(0, min(EGX_CAP - total, RECOVERY_CAP - caught_up))


def recover_day(
    writer,
    ledger: RecoveryLedger,
    target: date,
    today: date,
    limit: int,
    *,
    page_size: int = PAGE_SIZE,
) -> dict:
    if type(page_size) is not int or not 1 <= page_size <= 100:
        raise ValueError("page_size must be between 1 and 100")
    task = writer.ensure_task("egx", KIND, "public-issuer-disclosures", day=str(target))
    attempt_id, capture_path = writer.claim(task, "network")
    opener = SharedEGXOpener(writer, attempt_id, today)
    client = EgxDisclosureClient(opener=opener, min_interval_seconds=MIN_INTERVAL, timeout=20.0)
    pages = []
    items = []
    receipts = []
    error = None
    try:
        for index in range(1, limit + 1):
            before = opener.sent
            try:
                page = client.fetch(page=index, page_size=page_size, date_from=str(target), date_to=str(target))
            except DisclosureFetchError as exc:
                error = exc
                if opener.sent > before:
                    writer.db.execute("UPDATE provider_calls SET http_status=?,error=? WHERE id=?",
                                      (exc.status or (exc.request.status if exc.request else None), str(exc), opener.last_call))
                break
            receipts.append(page.request.shareable())
            writer.db.execute("UPDATE provider_calls SET http_status=?,bytes=? WHERE id=?",
                              (page.request.status, page.request.response_bytes, opener.last_call))
            pages.append(CapturedPage(opener.raw, page.request))
            items.extend({"code": row.code, "source_time_label": row.published_at_raw,
                          "time_status": row.publication_time_status, "title_en": row.heading_en,
                          "title_ar": row.heading_ar, "isin": row.isin, "section": row.section,
                          "link": f"https://beta.egx.com.eg/en/news/{row.code}"} for row in page.records)
            if type(page.total_pages) is not int or page.total_pages <= index or page.total_pages > limit:
                break
        captured_at = datetime.now(timezone.utc)
        if isinstance(error, SourceRefused):
            until = (captured_at + timedelta(hours=24)).isoformat()
            writer.db.execute("UPDATE source_state SET cooldown_until_utc=? WHERE source='egx'", (until,))
        if error is not None:
            state = "REFUSED" if isinstance(error, SourceRefused) else "INCOMPLETE"
            outcome = ledger.record_failure(target, state, str(error), attempted_at=captured_at)
        else:
            outcome = ledger.replay(target, pages, attempted_at=captured_at)
        result = {"day": str(target), **asdict(outcome), "requests": opener.sent,
                  "page_evidence": receipts, "records": items if outcome.state == "COMPLETE" else []}
        writer.finish(task, attempt_id, capture_path, {
            "source": "egx", "kind": KIND, "day_key": str(target), "url": FEED_URL,
            "disclosure_state": outcome.state, "records_retained": outcome.item_count,
            "body_retained": False,
        }, error=None if outcome.state == "COMPLETE" else outcome.reason)
        return result
    except (OSError, ValueError, TypeError, KeyError) as exc:
        writer.finish(task, attempt_id, capture_path, {"source": "egx", "kind": KIND, "url": FEED_URL},
                      error=f"Disclosure recovery failed: {type(exc).__name__}")
        raise


def run(collector_root: Path, archive: Path, *, page_size: int = PAGE_SIZE) -> dict:
    if type(page_size) is not int or not 1 <= page_size <= 100:
        raise ValueError("page_size must be between 1 and 100")
    native_path = collector_root.parent / "collect.py"
    spec = importlib.util.spec_from_file_location("aqr_native_collector", native_path)
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    today = datetime.now(timezone.utc).astimezone(CAIRO).date()
    through = today - timedelta(days=1)
    archive.mkdir(parents=True, exist_ok=True)
    ledger = RecoveryLedger(archive / "disclosure_recovery.sqlite")
    due = list(ledger.due_days(SINCE, through, overlap_days=2, limit=RECOVERY_CAP))
    if ledger.day_status(FIRST_KNOWN_MISSED_DAY).last_attempt_at_utc is None and FIRST_KNOWN_MISSED_DAY <= through:
        due = [FIRST_KNOWN_MISSED_DAY] + [target for target in due if target != FIRST_KNOWN_MISSED_DAY]
    with native.Collector(collector_root).writer() as writer:
        source = writer.db.execute("SELECT cooldown_until_utc FROM source_state WHERE source='egx'").fetchone()
        if source[0] and datetime.fromisoformat(source[0]) > datetime.now(timezone.utc):
            return {"state": "COOLDOWN", "requests": 0, "until": source[0]}
        completed = []
        for target in due:
            limit = _allowance(writer.db, today)
            if not limit:
                break
            outcome = recover_day(writer, ledger, target, today, limit, page_size=page_size)
            completed.append({k: v for k, v in outcome.items() if k not in {"records", "page_evidence"}})
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            with (archive / f"{target}-{stamp}.json").open("x", encoding="utf-8") as handle:
                json.dump(outcome, handle, indent=2, ensure_ascii=False)
            if outcome["state"] == "REFUSED" or outcome["requests"] == 0:
                break
    return {"state": "CHECKED" if completed else "NO_AVAILABLE_WORK",
            "requests": sum(day["requests"] for day in completed), "days": completed}


def _validated_page_size(raw: str) -> int:
    value = int(raw)
    if not 1 <= value <= 100:
        raise argparse.ArgumentTypeError("page-size must be between 1 and 100")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collector-root", required=True, type=Path)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--page-size", type=_validated_page_size, default=PAGE_SIZE)
    args = parser.parse_args()
    print(json.dumps({"admission": "RESEARCH_ONLY", **run(args.collector_root, args.archive, page_size=args.page_size)}, indent=2))


if __name__ == "__main__":
    main()
