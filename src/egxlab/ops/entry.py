"""Owner entries to the ACTUAL lane: fills, cash movements, fees and corrections.

Idempotency: ``event_id`` is derived from the submission's content plus a client
``submission_id`` (a form or CLI nonce). A retried submission (same nonce) never duplicates, and
a nonce reused with different values is refused (``OwnerSubmission``). A genuinely repeated
identical trade is recorded with a new nonce. Corrections are new events that reference the
corrected one; nothing is overwritten.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store
from egxlab.ledger.writer import LedgerWriter, events


def _eid(kind: str, submission_id: str, **fields) -> str:
    return f"own:{kind}:" + content_hash({"s": submission_id, **{k: str(v) for k, v in fields.items()}})[:24]


def record_fill(store: Store, *, account_id: str, side: Literal["BUY", "SELL"], security_id: str, trade_date: date,
                quantity: Decimal, price: Decimal, fees: Decimal, settlement_date: date | None, submission_id: str,
                note: str = "", origin: C.Origin = C.Origin.MANUAL) -> tuple[str, bool]:
    t = C.LedgerEventType.BUY_FILL if side == "BUY" else C.LedgerEventType.SELL_FILL
    eid = _eid("fill", submission_id, a=account_id, side=side, sec=security_id, d=trade_date, q=quantity, p=price, f=fees)
    ev = C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=account_id, event_type=t, event_date=trade_date,
                       recorded_at=utcnow(), security_id=security_id, quantity=quantity, price=price, fees=fees,
                       settlement_date=settlement_date, note=note or None, origin=origin)
    return eid, _append_once(store, ev, "fill", submission_id)


def record_cash(store: Store, *, account_id: str, kind: Literal["DEPOSIT", "WITHDRAWAL", "FEE", "DIVIDEND_PAYMENT"],
                on: date, amount: Decimal, submission_id: str, security_id: str | None = None, reference_id: str | None = None,
                note: str = "", origin: C.Origin = C.Origin.MANUAL) -> tuple[str, bool]:
    t = {"DEPOSIT": C.LedgerEventType.CASH_DEPOSIT, "WITHDRAWAL": C.LedgerEventType.CASH_WITHDRAWAL,
         "FEE": C.LedgerEventType.FEE, "DIVIDEND_PAYMENT": C.LedgerEventType.DIVIDEND_PAYMENT}[kind]
    eid = _eid("cash", submission_id, a=account_id, k=kind, d=on, amt=amount, sec=security_id)
    ev = C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=account_id, event_type=t, event_date=on, recorded_at=utcnow(),
                       amount=amount, security_id=security_id, reference_id=reference_id, note=note or None, origin=origin)
    return eid, _append_once(store, ev, "cash", submission_id)


def record_correction(store: Store, *, account_id: str, corrects_event_id: str, on: date, reason: str, submission_id: str,
                      origin: C.Origin = C.Origin.MANUAL) -> tuple[str, bool]:
    known = {e.event_id for e in events(store, C.Lane.ACTUAL, account_id)}
    if corrects_event_id not in known:
        raise ValueError(f"no ACTUAL event {corrects_event_id} in account {account_id}")
    if not reason.strip():
        raise ValueError("a correction needs a reason")
    eid = _eid("corr", submission_id, a=account_id, ref=corrects_event_id)
    ev = C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=account_id, event_type=C.LedgerEventType.CORRECTION,
                       event_date=on, recorded_at=utcnow(), reference_id=corrects_event_id, note=reason, origin=origin)
    return eid, _append_once(store, ev, "corr", submission_id)


class OwnerSubmission(C.Record):
    """Which entry a submission id produced. A submission id is used for one set of values only: reusing it with different
    values (for example after editing a form whose first send had an unknown outcome) is refused, never recorded twice."""
    submission_key: str                    # "<kind>:<account>:<submission id>"
    event_id: str
    origin: C.Origin


class SubmissionReused(ValueError):
    pass


def _append_once(store: Store, ev: C.LedgerEvent, kind: str, submission_id: str) -> bool:
    key = f"{kind}:{ev.account_id}:{submission_id}"
    with store.tx() as conn:
        prior = store.get(OwnerSubmission, key)
        if prior is not None and prior.event_id != ev.event_id:
            raise SubmissionReused(f"this submission was already recorded with different values (entry {prior.event_id}); "
                                   "nothing was changed. If that entry is wrong, record a correction; to record another "
                                   "entry, reload the page and enter it again")
        if conn.execute("SELECT 1 FROM ledger_events WHERE event_id=?", (ev.event_id,)).fetchone() is not None:
            return False  # retry of the same submission: recorded_at differs, but it is the same event
        if prior is None:
            store.put(OwnerSubmission(submission_key=key, event_id=ev.event_id, origin=ev.origin), id_field="submission_key")
        return LedgerWriter(store)._append(conn, ev)          # same transaction as the submission record
