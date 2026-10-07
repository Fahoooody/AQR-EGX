"""Owner write actions for the dashboard.

Each action opens a writer ``Store`` only for the duration of the call and closes it, so the
daily job is never blocked by an idle dashboard. Results are ``(ok, message)`` pairs; nothing
here raises for expected refusals (writer locked, validation, failed gates).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Callable, Literal

from pydantic import ValidationError

from egxlab import contracts as C
from egxlab.db.store import IdempotencyConflict, Store, WriterLocked
from egxlab.ledger.writer import LedgerError
from egxlab.ops import entry
from egxlab.research import registry

LOCKED_MSG = ("The daily job (or another writer) holds the database write lock. Nothing was saved. "
              "Wait for it to finish and submit again; the same submission id makes the retry safe.")


def _with_writer(db_path: Path, fn: Callable[[Store], tuple[bool, str]]) -> tuple[bool, str]:
    try:
        store = Store.open(db_path)
    except WriterLocked as e:
        return False, f"{LOCKED_MSG} ({e})"
    try:
        return fn(store)
    except (ValueError, ValidationError, LedgerError, IdempotencyConflict, registry.ApprovalRefused) as e:
        return False, f"Refused: {e}"
    finally:
        store.close()


def _result(eid: str, new: bool, what: str) -> tuple[bool, str]:
    if new:
        return True, f"Recorded {what}: {eid}. The report book updates at the next daily run; the event list below is live."
    return True, f"Already recorded (same submission): {eid}. Nothing was duplicated."


def submit_fill(db_path: Path, *, account_id: str, side: Literal["BUY", "SELL"], security_id: str, trade_date: date,
                quantity: Decimal, price: Decimal, fees: Decimal, settlement_date: date | None, submission_id: str,
                note: str = "", origin: C.Origin = C.Origin.MANUAL) -> tuple[bool, str]:
    def go(s: Store) -> tuple[bool, str]:
        eid, new = entry.record_fill(s, account_id=account_id, side=side, security_id=security_id, trade_date=trade_date,
                                     quantity=quantity, price=price, fees=fees, settlement_date=settlement_date,
                                     submission_id=submission_id, note=note, origin=origin)
        return _result(eid, new, f"{side} fill")
    return _with_writer(db_path, go)


def submit_cash(db_path: Path, *, account_id: str, kind: Literal["DEPOSIT", "WITHDRAWAL", "FEE", "DIVIDEND_PAYMENT"], on: date,
                amount: Decimal, submission_id: str, security_id: str | None = None, note: str = "",
                origin: C.Origin = C.Origin.MANUAL) -> tuple[bool, str]:
    def go(s: Store) -> tuple[bool, str]:
        eid, new = entry.record_cash(s, account_id=account_id, kind=kind, on=on, amount=amount, submission_id=submission_id,
                                     security_id=security_id, note=note, origin=origin)
        return _result(eid, new, kind.lower().replace("_", " "))
    return _with_writer(db_path, go)


def submit_correction(db_path: Path, *, account_id: str, corrects_event_id: str, on: date, reason: str,
                      submission_id: str, origin: C.Origin = C.Origin.MANUAL) -> tuple[bool, str]:
    def go(s: Store) -> tuple[bool, str]:
        eid, new = entry.record_correction(s, account_id=account_id, corrects_event_id=corrects_event_id, on=on, reason=reason,
                                           submission_id=submission_id, origin=origin)
        return _result(eid, new, "correction")
    return _with_writer(db_path, go)


def submit_approval(db_path: Path, *, packet_id: str, approved_by: str, statement: str, confirmed: bool) -> tuple[bool, str]:
    if not confirmed:
        return False, "Refused: tick the confirmation box to approve."

    def go(s: Store) -> tuple[bool, str]:
        rec = registry.approve(s, packet_id, approved_by=approved_by, statement=statement)
        return True, f"Approved: {rec.approval_id} (origin {rec.origin.value})."
    return _with_writer(db_path, go)
