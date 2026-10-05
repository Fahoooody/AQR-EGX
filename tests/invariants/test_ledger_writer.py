"""Ledger writer invariants: idempotency, append-only, hash chain, corrections."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from decimal import Decimal as Dec

import pytest

from egxlab import contracts as C
from egxlab.db.store import IdempotencyConflict, Store
from egxlab.ledger.book import rebuild
from egxlab.ledger.writer import LedgerError, LedgerWriter, events, verify_chain

pytestmark = pytest.mark.invariant
T = C.LedgerEventType
REC = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)


def ev(event_id: str, event_type: C.LedgerEventType, d: date, **kw) -> C.LedgerEvent:
    base = dict(event_id=event_id, lane=C.Lane.ACTUAL, account_id="acct1", event_type=event_type, event_date=d,
                recorded_at=REC, origin=C.Origin.FIXTURE)
    base.update(kw)
    return C.LedgerEvent(**base)


def _three(store: Store) -> LedgerWriter:
    w = LedgerWriter(store)
    w.append(ev("dep1", T.CASH_DEPOSIT, date(2026, 3, 1), amount=Dec("10000.00")))
    w.append(ev("buy1", T.BUY_FILL, date(2026, 3, 2), security_id="SEC_A", quantity=Dec("100"), price=Dec("50.00"),
                fees=Dec("5.00"), settlement_date=date(2026, 3, 4)))
    w.append(ev("fee1", T.FEE, date(2026, 3, 3), amount=Dec("1.25")))
    return w


def test_duplicate_submission_writes_one_row(store):
    w = LedgerWriter(store)
    e = ev("dep1", T.CASH_DEPOSIT, date(2026, 3, 1), amount=Dec("10000.00"))
    assert w.append(e) is True
    assert w.append(e) is False                       # identical resubmission: no-op
    assert w.append_many([e, e]) == 0
    assert store.conn.execute("SELECT COUNT(*) FROM ledger_events").fetchone()[0] == 1
    with pytest.raises(IdempotencyConflict):          # same id, different payload
        w.append(ev("dep1", T.CASH_DEPOSIT, date(2026, 3, 1), amount=Dec("10000.01")))
    assert store.conn.execute("SELECT COUNT(*) FROM ledger_events").fetchone()[0] == 1


def test_update_and_delete_are_refused(store):
    _three(store)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        store.conn.execute("UPDATE ledger_events SET payload='{}' WHERE seq=1")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        store.conn.execute("DELETE FROM ledger_events WHERE seq=1")
    assert verify_chain(store) == (True, None)


@pytest.mark.parametrize("tamper,bad_seq", [
    # change the buy price in the payload only -> payload hash mismatch at seq 2
    ("UPDATE ledger_events SET payload=replace(payload,'\"price\":\"50.00\"','\"price\":\"40.00\"') WHERE seq=2", 2),
    # also recompute a matching payload_hash in SQL is impossible without sha256; forge it to a stale value -> seq 2
    ("UPDATE ledger_events SET payload_hash=(SELECT payload_hash FROM ledger_events WHERE seq=1) WHERE seq=2", 2),
    # remove a row entirely -> next row's prev_hash no longer matches -> seq 3
    ("DELETE FROM ledger_events WHERE seq=2", 3),
    # change an indexed column only (account) -> seq 1
    ("UPDATE ledger_events SET account_id='other' WHERE seq=1", 1),
])
def test_chain_detects_tampering_in_copy_without_triggers(store, tmp_path, tamper, bad_seq):
    _three(store)
    assert verify_chain(store) == (True, None)
    copy_path = tmp_path / "copy.sqlite"
    dst = sqlite3.connect(copy_path)
    store.conn.backup(dst)
    dst.execute("DROP TRIGGER ledger_no_update")
    dst.execute("DROP TRIGGER ledger_no_delete")
    dst.execute(tamper)
    dst.commit()
    dst.close()
    ro = Store.open_readonly(copy_path)
    try:
        assert verify_chain(ro) == (False, bad_seq)
    finally:
        ro.conn.close()
    assert verify_chain(store) == (True, None)        # original untouched


def test_recomputed_payload_hash_still_breaks_chain(store, tmp_path):
    """Attacker rewrites payload AND its payload_hash consistently: chain_hash exposes it."""
    _three(store)
    rows = store.conn.execute("SELECT payload FROM ledger_events WHERE seq=2").fetchone()
    forged = rows[0].replace('"price":"50.00"', '"price":"40.00"')
    import json
    fhash = C.content_hash(json.loads(forged))
    dst = sqlite3.connect(tmp_path / "copy2.sqlite")
    store.conn.backup(dst)
    dst.execute("DROP TRIGGER ledger_no_update")
    dst.execute("UPDATE ledger_events SET payload=?, payload_hash=? WHERE seq=2", (forged, fhash))
    dst.commit()
    dst.close()
    ro = Store.open_readonly(tmp_path / "copy2.sqlite")
    try:
        assert verify_chain(ro) == (False, 2)
    finally:
        ro.conn.close()


def test_correction_excludes_corrected_fill(store):
    w = _three(store)
    # owner mistyped 100 shares; corrects buy1 and enters replacement buy1b of 10 shares @ 50.00, fees 2.00
    w.append(ev("corr1", T.CORRECTION, date(2026, 3, 5), reference_id="buy1", note="wrong quantity"))
    w.append(ev("buy1b", T.BUY_FILL, date(2026, 3, 2), security_id="SEC_A", quantity=Dec("10"), price=Dec("50.00"),
                fees=Dec("2.00"), settlement_date=date(2026, 3, 4)))
    assert store.conn.execute("SELECT COUNT(*) FROM ledger_events").fetchone()[0] == 5   # nothing deleted
    evs = events(store, C.Lane.ACTUAL, "acct1")
    b = rebuild(evs, date(2026, 3, 5))
    # shares 10; basis 10*50 + 2 = 502.00; cash 10000 - 502.00 - fee 1.25 = 9496.75
    assert b.shares == {"SEC_A": Dec("10")}
    assert b.cost_basis["SEC_A"] == Dec("502.00")
    assert b.cash_settled == Dec("9496.75")
    assert b.fees_total == Dec("3.25")                # 2.00 fill fee + 1.25 standalone
    assert "buy1" not in b.applied
    # correction of the correction restores the original fill (and the replacement remains)
    evs2 = evs + [ev("corr2", T.CORRECTION, date(2026, 3, 6), reference_id="corr1")]
    assert rebuild(evs2, date(2026, 3, 6)).shares == {"SEC_A": Dec("110")}
    assert verify_chain(store) == (True, None)


def test_correction_must_reference_existing_event_same_account(store):
    w = _three(store)
    with pytest.raises(LedgerError):
        w.append(ev("corrX", T.CORRECTION, date(2026, 3, 5), reference_id="nope"))
    with pytest.raises(LedgerError):
        w.append(ev("corrY", T.CORRECTION, date(2026, 3, 5), reference_id="buy1", account_id="acct2"))
    assert store.conn.execute("SELECT COUNT(*) FROM ledger_events").fetchone()[0] == 3


def test_events_filters_lane_account_and_date(store):
    w = _three(store)
    w.append(ev("p1", T.CASH_DEPOSIT, date(2026, 3, 1), amount=Dec("5"), lane=C.Lane.PAPER))
    assert [e.event_id for e in events(store, C.Lane.ACTUAL, "acct1", upto=date(2026, 3, 2))] == ["dep1", "buy1"]
    assert [e.event_id for e in events(store, C.Lane.PAPER, "acct1")] == ["p1"]
