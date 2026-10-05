"""Append-only, hash-chained writer for ``ledger_events``.

* ``append`` is idempotent on ``event_id``: identical payload -> no-op (returns False);
  different payload under the same id -> ``IdempotencyConflict``.
* Every row carries ``payload_hash = sha256(canonical payload)`` and
  ``chain_hash = sha256(prev_hash + payload_hash)``; the first row chains from GENESIS.
  The chain is tamper-*evident* (relative to externally retained checkpoints), not tamper-proof.
* Corrections are new ``CORRECTION`` events whose ``reference_id`` names the corrected
  event in the same lane/account. Rows are never UPDATEd or DELETEd (schema triggers).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date
from typing import Iterable

from egxlab import contracts as C
from egxlab.contracts import canonical_json, content_hash, utcnow
from egxlab.db.store import GENESIS, IdempotencyConflict, Store


class LedgerError(ValueError):
    pass


def chain_step(prev_hash: str, payload_hash: str) -> str:
    return hashlib.sha256((prev_hash + payload_hash).encode("ascii")).hexdigest()


class LedgerWriter:
    def __init__(self, store: Store):
        self.store = store

    def append(self, event: C.LedgerEvent) -> bool:
        """Write one event in its own transaction. True = new row, False = identical duplicate."""
        with self.store.tx() as conn:
            return self._append(conn, event)

    def append_many(self, events: Iterable[C.LedgerEvent]) -> int:
        """Atomically append several events (all or nothing). Returns number of new rows."""
        with self.store.tx() as conn:
            return sum(1 for e in events if self._append(conn, e))

    def _append(self, conn: sqlite3.Connection, event: C.LedgerEvent) -> bool:
        payload = event.model_dump(mode="json")
        phash = content_hash(payload)
        row = conn.execute("SELECT payload_hash FROM ledger_events WHERE event_id=?", (event.event_id,)).fetchone()
        if row is not None:
            if row[0] == phash:
                return False
            raise IdempotencyConflict(f"ledger event {event.event_id} already exists with different content; "
                                      "submit a CORRECTION event instead")
        if event.event_type == C.LedgerEventType.CORRECTION:
            ref = conn.execute("SELECT lane, account_id FROM ledger_events WHERE event_id=?", (event.reference_id,)).fetchone()
            if ref is None:
                raise LedgerError(f"correction {event.event_id} references unknown event {event.reference_id}")
            if (ref[0], ref[1]) != (event.lane.value, event.account_id):
                raise LedgerError(f"correction {event.event_id} must be in the same lane/account as {event.reference_id}")
        last = conn.execute("SELECT chain_hash FROM ledger_events ORDER BY seq DESC LIMIT 1").fetchone()
        prev = last[0] if last else GENESIS
        conn.execute(
            "INSERT INTO ledger_events(event_id,lane,account_id,event_type,event_date,security_id,origin,payload,"
            "payload_hash,prev_hash,chain_hash,recorded_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (event.event_id, event.lane.value, event.account_id, event.event_type.value, event.event_date.isoformat(),
             event.security_id, event.origin.value, canonical_json(payload), phash, prev, chain_step(prev, phash),
             utcnow().isoformat()))
        return True


def verify_chain(store: Store) -> tuple[bool, int | None]:
    """Recompute payload and chain hashes in ``seq`` order. Returns (ok, first_bad_seq)."""
    prev = GENESIS
    cols = "seq,event_id,lane,account_id,event_type,event_date,security_id,origin,payload,payload_hash,prev_hash,chain_hash"
    for r in store.conn.execute(f"SELECT {cols} FROM ledger_events ORDER BY seq"):
        try:
            payload = json.loads(r["payload"])
        except ValueError:
            return False, r["seq"]
        phash = content_hash(payload)
        indexed = (payload.get("event_id"), payload.get("lane"), payload.get("account_id"), payload.get("event_type"),
                   payload.get("event_date"), payload.get("security_id"), payload.get("origin"))
        if (phash != r["payload_hash"] or r["prev_hash"] != prev or r["chain_hash"] != chain_step(prev, phash)
                or indexed != (r["event_id"], r["lane"], r["account_id"], r["event_type"], r["event_date"],
                               r["security_id"], r["origin"])):
            return False, r["seq"]
        prev = r["chain_hash"]
    return True, None


def events(store: Store, lane: C.Lane, account_id: str, upto: date | None = None) -> list[C.LedgerEvent]:
    """Events of one lane/account in append (``seq``) order, optionally with event_date <= upto."""
    sql = "SELECT payload FROM ledger_events WHERE lane=? AND account_id=?"
    args: list[str] = [lane.value, account_id]
    if upto is not None:
        sql += " AND event_date <= ?"
        args.append(upto.isoformat())
    sql += " ORDER BY seq"
    return [C.LedgerEvent.model_validate_json(r[0]) for r in store.conn.execute(sql, args)]


__all__ = ["LedgerWriter", "LedgerError", "verify_chain", "events", "chain_step", "IdempotencyConflict"]
