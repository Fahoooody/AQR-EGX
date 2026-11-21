"""Owner write actions shared by the browser API and the Streamlit fallback.

Each action opens a writer ``Store`` only for the duration of the call and closes it, so the daily job is never blocked by
an idle interface. Results are ``(ok, message)`` pairs; nothing here raises for expected refusals (writer locked,
validation, an entry the ledger cannot accept, failed gates). The rules themselves live in ``egxlab.ops.entry`` (one
submission, one set of values; the proposed ledger must rebuild) and ``egxlab.research.registry`` (approval), so the CLI
follows the same rules.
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
Mode = Literal["demo", "real"]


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


def _result(eid: str, new: bool, what: str, flags: list[str] | None = None) -> tuple[bool, str]:
    if new:
        note = (" Note: " + "; ".join(flags) + " (recorded anyway: record the matching deposit if it is missing).") if flags else ""
        return True, (f"Recorded {what}: {eid}. The report book updates at the next daily run; the event list below is "
                      f"live.{note}")
    return True, f"Already recorded (same submission): {eid}. Nothing was duplicated."


def submit_fill(db_path: Path, *, account_id: str, side: Literal["BUY", "SELL"], security_id: str, trade_date: date,
                quantity: Decimal, price: Decimal, fees: Decimal, settlement_date: date | None, submission_id: str,
                note: str = "", origin: C.Origin = C.Origin.MANUAL, mode: Mode | None = None,
                checks: list[entry.NewActionCheck] | tuple = ()) -> tuple[bool, str]:
    def go(s: Store) -> tuple[bool, str]:
        eid, new, flags = entry.record_fill_ex(s, account_id=account_id, side=side, security_id=security_id,
                                               trade_date=trade_date, quantity=quantity, price=price, fees=fees,
                                               settlement_date=settlement_date, submission_id=submission_id, note=note,
                                               origin=origin, mode=mode, checks=checks)
        return _result(eid, new, f"{side} fill", flags)
    return _with_writer(db_path, go)


def submit_cash(db_path: Path, *, account_id: str, kind: Literal["DEPOSIT", "WITHDRAWAL", "FEE", "DIVIDEND_PAYMENT"], on: date,
                amount: Decimal, submission_id: str, security_id: str | None = None, note: str = "",
                origin: C.Origin = C.Origin.MANUAL, mode: Mode | None = None,
                checks: list[entry.NewActionCheck] | tuple = ()) -> tuple[bool, str]:
    def go(s: Store) -> tuple[bool, str]:
        eid, new = entry.record_cash(s, account_id=account_id, kind=kind, on=on, amount=amount, submission_id=submission_id,
                                     security_id=security_id, note=note, origin=origin, mode=mode, checks=checks)
        return _result(eid, new, kind.lower().replace("_", " "))
    return _with_writer(db_path, go)


def submit_correction(db_path: Path, *, account_id: str, corrects_event_id: str, on: date, reason: str,
                      submission_id: str, origin: C.Origin = C.Origin.MANUAL, mode: Mode | None = None,
                      replacement: entry.Replacement | None = None,
                      checks: list[entry.NewActionCheck] | tuple = ()) -> tuple[bool, str]:
    def go(s: Store) -> tuple[bool, str]:
        eid, new = entry.record_correction(s, account_id=account_id, corrects_event_id=corrects_event_id, on=on, reason=reason,
                                           submission_id=submission_id, origin=origin, mode=mode, replacement=replacement,
                                           checks=checks)
        return _result(eid, new, "correction with its replacement" if replacement else "correction")
    return _with_writer(db_path, go)


def submit_approval(db_path: Path, *, packet_id: str, approved_by: str, statement: str, confirmed: bool,
                    eligibility: Callable[[], str | None] | None = None) -> tuple[bool, str]:
    """``eligibility`` (a re-check of the packet, e.g. by the API) runs only for a new approval: the same owner repeating
    the same statement for an already approved packet gets the earlier approval back (a retry after a lost response)."""
    if not confirmed:
        return False, "Refused: tick the confirmation box to approve."

    def go(s: Store) -> tuple[bool, str]:
        prior = registry.matching_approval(s, packet_id, approved_by=approved_by, statement=statement)
        if prior is not None:
            return True, f"Already approved (same owner and statement): {prior.approval_id}. Nothing was duplicated."
        if eligibility is not None and (why := eligibility()):
            return False, f"Refused: {why}"
        rec = registry.approve(s, packet_id, approved_by=approved_by, statement=statement)
        return True, f"Approved: {rec.approval_id} (origin {rec.origin.value})."
    return _with_writer(db_path, go)


def submit_fee_profile(db_path: Path, definition: dict, *, saved_at) -> tuple[bool, str]:
    """Save a home SCENARIO fee profile (T-060): an identical save adds nothing, a change adds a new version, and every
    earlier version stays stored. Invalid terms are refused before anything is written."""
    from egxlab.execution.fees import save_user_fee_profile

    def go(s: Store) -> tuple[bool, str]:
        rec, new = save_user_fee_profile(s, definition, saved_at=saved_at)
        if not new:
            return True, f"Already saved: {rec.profile_id} version {rec.version} has exactly these terms. Nothing was added."
        return True, (f"Saved {rec.profile_id} version {rec.version}. Runs that name it from now on use this version; "
                      "results already recorded keep the version they ran with.")
    return _with_writer(db_path, go)


def submit_execution_profile(db_path: Path, definition: dict, *, saved_at) -> tuple[bool, str]:
    """Save an editable home execution scenario profile (T-100): append-only versioned assumptions."""
    from egxlab.execution.scenarios import save_user_execution_profile

    def go(s: Store) -> tuple[bool, str]:
        rec, new = save_user_execution_profile(s, definition, saved_at=saved_at)
        if not new:
            return True, f"Already saved: {rec.profile_id} version {rec.version} has identical execution terms."
        return True, (
            f"Saved execution scenario {rec.profile_id} version {rec.version}. "
            "Future runs selecting it bind to this version; prior recorded experiments keep their saved assumptions."
        )

    return _with_writer(db_path, go)


def submit_shorting_profile(db_path: Path, definition: dict, *, saved_at) -> tuple[bool, str]:
    """Save an editable opt-in competition shorting profile (T-101); real-market execution stays blocked."""
    from egxlab.execution.shorting import save_user_shorting_profile

    def go(s: Store) -> tuple[bool, str]:
        rec, new = save_user_shorting_profile(s, definition, saved_at=saved_at)
        if not new:
            return True, f"Already saved: {rec.profile_id} version {rec.version} has identical shorting terms."
        return True, (
            f"Saved shorting profile {rec.profile_id} version {rec.version} (HYPOTHETICAL_COMPETITION_SHORTING only; "
            "default paths stay long-only and real-market shorting remains blocked)."
        )

    return _with_writer(db_path, go)


def submit_numeric_fact_verification(
    db_path: Path,
    *,
    fact_id: str,
    checker_id: str,
    verified_value: float,
    verified_currency: str,
    verified_unit_multiplier: int,
    verified_sign: Literal[-1, 0, 1],
    verified_period_end: date,
    verified_reporting_basis: str,
    confirmed: bool,
    allowed_origins: tuple[C.Origin, ...] | None = None,
) -> tuple[bool, str]:
    """Run an independent second check for a stored numeric fact proposal under the DB writer lock."""
    from egxlab.extract.numeric_gate import FactStatus, verify_and_store_fact

    if not confirmed:
        return False, "Refused: tick the verification confirmation box before submitting."
    who = checker_id.strip()
    if len(who) < 2:
        return False, "Refused: enter a reviewer / checker identifier (at least 2 characters)."

    def go(s: Store) -> tuple[bool, str]:
        dec = verify_and_store_fact(
            s,
            fact_id=fact_id,
            checker_id=who,
            verified_value=verified_value,
            verified_currency=verified_currency,
            verified_unit_multiplier=verified_unit_multiplier,
            verified_sign=verified_sign,
            verified_period_end=verified_period_end,
            verified_reporting_basis=verified_reporting_basis,
            allowed_origins=allowed_origins,
        )
        if dec.status == FactStatus.CONFIRMED:
            return True, f"Confirmed {fact_id} as source-verified (checker: {who})."
        reasons = ", ".join(dec.reasons) or "numeric gate failed"
        return False, f"Rejected and quarantined {fact_id}: {reasons}."

    return _with_writer(db_path, go)
