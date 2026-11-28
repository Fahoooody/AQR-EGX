from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import io
import sqlite3

from egxlab.staging import scheduled_disclosures as scheduled
from egxlab.staging.disclosure_recovery import CAIRO, RecoveryLedger
from egxlab.staging.egx_disclosures import build_payload, build_request


def test_shared_budget_is_booked_before_data_can_leave_and_respects_combined_cap():
    today = datetime.now(timezone.utc).astimezone(CAIRO).date()
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE tasks(id INTEGER, kind TEXT);
            CREATE TABLE attempts(id INTEGER, task_id INTEGER);
            CREATE TABLE source_state(source TEXT, cooldown_until_utc TEXT, last_call_at_utc TEXT);
            CREATE TABLE provider_calls(id INTEGER PRIMARY KEY, source TEXT, attempt_id INTEGER,
              utc_day TEXT, cairo_day TEXT, started_at_utc TEXT, source_url TEXT, http_status INTEGER);
            INSERT INTO source_state VALUES('egx',NULL,NULL);
            INSERT INTO tasks VALUES(1,'refresh'),(2,'disclosure-day');
            INSERT INTO attempts VALUES(1,1),(2,2);
        """)
        db.executemany("INSERT INTO provider_calls(source,attempt_id,cairo_day) VALUES('egx',1,?)",
                       [(str(today),)] * 24)
        assert scheduled._allowance(db, today) == 1

        class Writer:
            def transaction(self):
                return db

        writer = Writer()
        writer.db = db
        opener = scheduled.SharedEGXOpener(writer, 2, today)
        target = str(today - timedelta(days=1))

        class Transport:
            @contextmanager
            def open(self, request, timeout):
                assert scheduled._allowance(db, today) == 0
                yield io.BytesIO(b'{}')

        opener.transport = Transport()
        request = build_request(build_payload(date_from=target, date_to=target))
        with opener.open(request, timeout=1) as response:
            assert response.read(5) == b"{}"
        assert opener.sent == 1
        assert scheduled._allowance(db, today) == 0


def test_access_refusal_stays_retryable_without_retained_rows(tmp_path):
    ledger = RecoveryLedger(tmp_path / "disclosures.sqlite")
    now = datetime.now(timezone.utc)
    ended = now.astimezone(CAIRO).date() - timedelta(days=1)
    result = ledger.record_failure(ended, "REFUSED", "test refusal", attempted_at=now)
    assert result.state == "REFUSED"
    assert ledger.day_status(ended).last_complete_at_utc is None
    assert ledger.due_days(ended, ended) == (ended,)
