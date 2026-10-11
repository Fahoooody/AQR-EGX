"""Owner entries to the ACTUAL lane: fills, cash movements, fees and corrections (the one shared write path for the
browser API, the CLI and the Streamlit fallback).

**One submission, one set of values.** Each entry carries a client ``submission_id`` (a form or CLI nonce). Under the
writer transaction the prior outcome of that submission is resolved FIRST:

* the same submission with the same values (compared field by field on the saved events, normalised; generated
  timestamps excluded) returns the original event id and success, even if the entry would not be accepted as a new
  action any more (for example a correction whose target is now corrected);
* the same submission with any different accepted value (settlement date, note, reference, correction date or reason,
  quantity, ...) is refused and nothing is written;
* only a genuinely new submission is checked for eligibility and then appended.

A genuinely repeated identical trade is a new submission (new nonce). Event ids are derived as before
(``_eid``), so events written by earlier versions keep their ids; submissions written before the ``OwnerSubmission``
record existed are matched through that id and compared on their saved fields.

**The proposed effective ledger must rebuild.** Before a new entry is appended, the account's history plus the new
event(s) is rebuilt exactly as the daily report rebuilds it (same origin scope, corrections excluded, corporate-action
events the report would derive, dated holdings, no short selling). An entry that would make it impossible (selling more
than is held on that date, cancelling a purchase that a later sale relies on, ...) is refused with the reason, and no
event or submission record is left behind. A correction that needs a replacement can carry it: both are validated and
appended atomically. Nothing is invented and no other event is removed. If the recorded history is already inconsistent,
an entry is accepted only when it resolves the inconsistency; otherwise the owner is told which records are missing.
**Recorded entitlements are not restated (D13).** A derived dividend entitlement is written once with the holding at its
ex-date open and a fixed amount, and is never re-derived. An entry (a correction or a backdated fill) that makes that holding
differ from the recorded quantity is refused (``CORRECTION_CONFLICTS_WITH_RECORDED_ENTITLEMENT``, nothing written); a
mismatch that already exists and is unchanged does not block, and ``entitlement_inconsistencies`` reports it. Recorded share
adjustments (split/bonus) are not gated: the book applies them to the holding at that time, so a correction flows through.
Cash shortfalls are reported with the entry (the book flags them) but do not block it: deposits are often recorded late.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable, Literal

from pydantic import Field

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store
from egxlab.ledger.book import (CA_TYPES, BookError, _shares_at_open, derive_corporate_action_events, excluded_by_corrections,
                               rebuild)
from egxlab.ledger.writer import LedgerWriter, events

Mode = Literal["demo", "real"]
NewActionCheck = Callable[[Store], "str | None"]


class OwnerSubmission(C.Record):
    """Which entry (or entries) a submission id produced, with a fingerprint of the accepted values."""
    submission_key: str                    # "<kind>:<account>:<submission id>"
    event_id: str
    origin: C.Origin
    extra_event_ids: list[str] = Field(default_factory=list)       # e.g. the replacement recorded with a correction
    fingerprint: str | None = None                                  # None on records written before 2026-10-08


class SubmissionReused(ValueError):
    pass


class EntryRefused(ValueError):
    """A new entry that cannot be recorded as it stands; nothing was written."""


@dataclass(frozen=True)
class Replacement:
    """The right entry recorded together with a correction (validated and appended atomically)."""
    side: Literal["BUY", "SELL"]
    security_id: str
    trade_date: date
    quantity: Decimal
    price: Decimal
    fees: Decimal = Decimal(0)
    settlement_date: date | None = None
    note: str = ""


def _eid(kind: str, submission_id: str, **fields) -> str:
    return f"own:{kind}:" + content_hash({"s": submission_id, **{k: str(v) for k, v in fields.items()}})[:24]


# ------------------------------------------------------------------------------------------------ canonical values
def _norm(v: object) -> object:
    if isinstance(v, Decimal):
        return format(v.normalize(), "f")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, str):
        return v.strip() or None
    if isinstance(v, C.Origin):
        return v.value
    if hasattr(v, "value"):
        return v.value
    return v


SEMANTIC = ("event_type", "account_id", "lane", "security_id", "event_date", "quantity", "price", "fees", "amount",
            "settlement_date", "reference_id", "note")


def semantic(ev: C.LedgerEvent) -> dict[str, object]:
    """Every accepted value of an owner entry, normalised; generated values (recorded_at, ids) are excluded."""
    return {k: _norm(getattr(ev, k)) for k in SEMANTIC}


def fingerprint(evs: list[C.LedgerEvent]) -> str:
    return content_hash([semantic(e) for e in evs])


def _mode(mode: Mode | None, origin: C.Origin) -> Mode:
    return mode or ("demo" if origin in (C.Origin.DEMO, C.Origin.FIXTURE) else "real")


# ------------------------------------------------------------------------------------------------ effective ledger
def _scope(mode: Mode) -> tuple[set[C.Origin], set[C.Origin], bool]:
    """(event origins, corporate-action origins, apply unverified actions) exactly as the daily report uses them."""
    if mode == "demo":
        return {C.Origin.DEMO, C.Origin.FIXTURE, C.Origin.MANUAL}, {C.Origin.DEMO, C.Origin.FIXTURE}, True
    return {C.Origin.REAL, C.Origin.MANUAL}, {C.Origin.REAL, C.Origin.MANUAL}, False


def account_events(store: Store, account_id: str, mode: Mode) -> list[C.LedgerEvent]:
    ev_origins, _, _ = _scope(mode)
    return [e for e in events(store, C.Lane.ACTUAL, account_id) if e.origin in ev_origins]


def _effective(store: Store, account_id: str, mode: Mode, evs: list[C.LedgerEvent]) -> list[C.LedgerEvent]:
    """``evs`` plus the corporate-action events the daily report would derive for them (recorded ones are not re-derived)."""
    _, ca_origins, all_actions = _scope(mode)
    actions = [a for a in store.query(C.CorporateAction) if a.origin in ca_origins]
    auto = [a for a in actions if all_actions or a.verification == C.Verification.VERIFIED]
    return evs + derive_corporate_action_events(auto, evs, C.Lane.ACTUAL, account_id, allow_origins=ca_origins,
                                                recorded_at=utcnow())


def _rebuild(effective: list[C.LedgerEvent], evs: list[C.LedgerEvent]):
    return rebuild(effective, max([date.today(), *(e.event_date for e in evs)]))


def _book(store: Store, account_id: str, mode: Mode, evs: list[C.LedgerEvent]):
    return _rebuild(_effective(store, account_id, mode, evs), evs)


# ------------------------------------------------------------------------------------------------ recorded entitlements
# Only dividend entitlements are gated: their recorded amount is fixed at the recorded quantity, so a changed holding
# leaves stale income. A recorded share adjustment (split/bonus) is applied to the holding at that time (``_adjust``
# multiplies the current holding by the factor), so a correction before it already flows into the post-adjustment share
# count; refusing it would block a correct entry (lead review, D13).
_RECORDED_CA_TYPES = (C.LedgerEventType.DIVIDEND_ENTITLEMENT,)
CONFLICT = "CORRECTION_CONFLICTS_WITH_RECORDED_ENTITLEMENT"


def _qty(v: Decimal) -> str:
    return format(v.normalize(), "f")


def _stale_entitlements(effective: list[C.LedgerEvent], recorded: set[str]) -> dict[str, tuple[C.LedgerEvent, Decimal]]:
    """Recorded derived corporate-action events whose ``quantity`` no longer equals the holding at their ex-date open in
    ``effective`` (event id -> (event, that holding)). The holding is computed exactly as the derivation computes it
    (``_shares_at_open``: corrections applied, the event itself and same-day events derived after it left out). Events the
    report would derive afresh (not in ``recorded``) are consistent by construction and skipped."""
    excluded = excluded_by_corrections(effective)
    out: dict[str, tuple[C.LedgerEvent, Decimal]] = {}
    for ev in effective:
        if (ev.event_id not in recorded or ev.event_id in excluded or ev.event_type not in _RECORDED_CA_TYPES
                or not (ev.entered_by == "system:corporate_actions" or ev.event_id.startswith("ca:"))
                or ev.security_id is None or ev.quantity is None):
            continue
        before_it = [e for e in effective if e is not ev and not (e.event_type in CA_TYPES and e.event_date == ev.event_date
                                                                    and (e.reference_id or "") > (ev.reference_id or ""))]
        held = _shares_at_open(before_it, ev.security_id, ev.event_date)
        if held != ev.quantity:
            out[ev.event_id] = (ev, held)
    return out


def _stale_text(ev: C.LedgerEvent, held: Decimal) -> str:
    return (f"{ev.event_id} was recorded on {_qty(ev.quantity)} shares at ex-date {ev.event_date.isoformat()}; the effective "
            f"history holds {_qty(held)} there")


def entitlement_inconsistencies(store: Store, account_id: str, mode: Mode) -> list[str]:
    """Recorded derived entitlements / share adjustments whose recorded quantity differs from the holding at their ex-date in
    the account's current history (for example a correction accepted before D13). Reports only: nothing is restated,
    deleted or guessed."""
    base = account_events(store, account_id, mode)
    try:
        stale = _stale_entitlements(_effective(store, account_id, mode, base), {e.event_id for e in base})
    except BookError as e:
        return [f"the recorded history does not rebuild ({e}); recorded entitlements cannot be checked"]
    return [_stale_text(ev, held) for ev, held in stale.values()]


def ledger_problem(store: Store, account_id: str, mode: Mode, new: list[C.LedgerEvent]) -> tuple[str | None, list[str]]:
    """(why the proposed history cannot be accepted, or None; cash flags the new entry adds).

    Besides rebuilding, an entry is refused when it makes the holding at the ex-date open of a RECORDED derived
    corporate-action event differ from that event's recorded quantity (a new mismatch, or a changed one): recorded
    entitlements are never restated, so the owner must resolve it deliberately. An unchanged pre-existing mismatch does not
    block an entry (``entitlement_inconsistencies`` reports it)."""
    base = account_events(store, account_id, mode)
    try:
        proposed = _effective(store, account_id, mode, base + new)
        after = _rebuild(proposed, base + new)
    except BookError as e:
        try:
            _book(store, account_id, mode, base)
        except BookError as already:
            return (f"the recorded history is already inconsistent ({already}) and this entry does not resolve it. "
                    "Record the missing opening position or purchase, or correct the wrong entry, first"), []
        return _explain(str(e), new), []
    try:
        base_effective = _effective(store, account_id, mode, base)
        before_errors = set(_rebuild(base_effective, base).errors)
        before_stale = _stale_entitlements(base_effective, {e.event_id for e in base})
    except BookError:
        before_errors, before_stale = set(), {}
    now_stale = _stale_entitlements(proposed, {e.event_id for e in [*base, *new]})
    fresh = [_stale_text(ev, held) for k, (ev, held) in now_stale.items() if k not in before_stale or before_stale[k][1] != held]
    if fresh:
        return (f"{CONFLICT}: " + "; ".join(fresh) + ". Recorded corporate-action entitlements are not restated "
                "automatically; nothing was written"), []
    return None, [x for x in after.errors if x not in before_errors]


def _explain(reason: str, new: list[C.LedgerEvent]) -> str:
    kinds = {e.event_type for e in new}
    if C.LedgerEventType.CORRECTION in kinds:
        hint = ("cancelling that entry would leave a later sale without the shares it sold. Correct the later sale first, "
                "or record the right purchase together with this correction")
    elif C.LedgerEventType.SELL_FILL in kinds:
        hint = ("on that date fewer shares are recorded than this sale. Record the missing purchase or opening position "
                "first (short selling is not supported), or check the quantity and date")
    else:
        hint = "the history would not add up"
    return f"{hint} ({reason})"


# ------------------------------------------------------------------------------------------------ legacy submissions
_CASH_KIND = {C.LedgerEventType.CASH_DEPOSIT: "DEPOSIT", C.LedgerEventType.CASH_WITHDRAWAL: "WITHDRAWAL",
              C.LedgerEventType.FEE: "FEE", C.LedgerEventType.DIVIDEND_PAYMENT: "DIVIDEND_PAYMENT"}


def _legacy_id(kind: str, submission_id: str, ev: C.LedgerEvent) -> str | None:
    """The id this submission would have given ``ev``'s own saved values (their stored spelling is the spelling the id
    was derived from: the store keeps ``str(Decimal)`` exactly), or None when ``ev`` is not of this kind."""
    if kind == "fill" and ev.event_type in (C.LedgerEventType.BUY_FILL, C.LedgerEventType.SELL_FILL):
        side = "BUY" if ev.event_type == C.LedgerEventType.BUY_FILL else "SELL"
        return _eid("fill", submission_id, a=ev.account_id, side=side, sec=ev.security_id, d=ev.event_date, q=ev.quantity,
                    p=ev.price, f=ev.fees)
    if kind == "cash" and ev.event_type in _CASH_KIND:
        return _eid("cash", submission_id, a=ev.account_id, k=_CASH_KIND[ev.event_type], d=ev.event_date, amt=ev.amount,
                    sec=ev.security_id)
    if kind == "corr" and ev.event_type == C.LedgerEventType.CORRECTION:
        return _eid("corr", submission_id, a=ev.account_id, ref=ev.reference_id)
    return None


def _legacy_binding(conn, kind: str, account_id: str, submission_id: str) -> C.LedgerEvent | None:
    """The entry this submission id produced before submission records existed (3e9a04d), found by re-deriving each
    unbound owner entry's id from its own saved values and this submission id: an exact, verified binding that does not
    depend on how the retry spells its numbers ("10" vs "10.00"). Entries already bound to a submission record are never
    candidates, and matching values alone never bind (an identical trade under another submission id stays separate).
    A record that cannot be read, or more than one match, refuses the retry instead of risking a second entry."""
    bound: set[str] = set()
    for (payload,) in conn.execute("SELECT payload FROM docs WHERE kind=?", (OwnerSubmission.__name__,)):
        sub = OwnerSubmission.model_validate_json(payload)
        bound.update([sub.event_id, *sub.extra_event_ids])
    matches: list[C.LedgerEvent] = []
    for eid, payload in conn.execute("SELECT event_id, payload FROM ledger_events WHERE lane=? AND account_id=? AND "
                                     "event_id LIKE ?", (C.Lane.ACTUAL.value, account_id, f"own:{kind}:%")):
        if eid in bound:
            continue
        try:
            ev = C.LedgerEvent.model_validate_json(payload)
        except ValueError as e:
            raise SubmissionReused(f"an entry recorded before submission records existed ({eid}) cannot be read, so this "
                                   "submission cannot be checked against it safely; nothing was written. Reconcile the "
                                   "records before retrying") from e
        if ev.lane == C.Lane.ACTUAL and ev.account_id == account_id and _legacy_id(kind, submission_id, ev) == eid:
            matches.append(ev)
    if len(matches) > 1:
        raise SubmissionReused(f"this submission matches {len(matches)} entries recorded before submission records existed "
                               f"({', '.join(m.event_id for m in matches)}); nothing was written. Reconcile the records first")
    return matches[0] if matches else None


# ------------------------------------------------------------------------------------------------ the shared write
def _submit(store: Store, kind: str, account_id: str, submission_id: str, new: list[C.LedgerEvent], mode: Mode,
            checks: list[NewActionCheck]) -> tuple[str, bool, list[str]]:
    key = f"{kind}:{account_id}:{submission_id}"
    primary = new[0]
    with store.tx() as conn:
        prior = store.get(OwnerSubmission, key)
        if prior is not None:                                   # resolve the earlier outcome before anything else
            saved = []
            for eid in [prior.event_id, *prior.extra_event_ids]:
                row = conn.execute("SELECT payload FROM ledger_events WHERE event_id=?", (eid,)).fetchone()
                saved.append(C.LedgerEvent.model_validate_json(row[0]) if row else None)
            if all(saved) and [semantic(e) for e in saved] == [semantic(e) for e in new]:
                return prior.event_id, False, []
            raise SubmissionReused(f"this submission was already recorded with different values (entry {prior.event_id}); "
                                   "nothing was changed. If that entry is wrong, record a correction; to record another "
                                   "entry, start a new one")
        legacy = _legacy_binding(conn, kind, account_id, submission_id)
        if legacy is not None:                                  # written before submission records existed
            if semantic(legacy) == semantic(primary) and len(new) == 1:
                return legacy.event_id, False, []
            raise SubmissionReused(f"this submission was already recorded with different values (entry {legacy.event_id}); "
                                   "nothing was changed. If that entry is wrong, record a correction; to record another "
                                   "entry, start a new one")
        for check in checks:                                    # only a genuinely new entry is checked for eligibility
            problem = check(store)
            if problem:
                raise EntryRefused(problem)
        problem, cash_flags = ledger_problem(store, account_id, mode, new)
        if problem:
            raise EntryRefused(problem)
        store.put(OwnerSubmission(submission_key=key, event_id=primary.event_id, origin=primary.origin,
                                  extra_event_ids=[e.event_id for e in new[1:]], fingerprint=fingerprint(new)),
                  id_field="submission_key")
        writer = LedgerWriter(store)
        for e in new:                                           # same transaction as the submission record
            writer._append(conn, e)
    return primary.event_id, True, cash_flags


def _imported_values(ev: C.LedgerEvent) -> dict[str, object]:
    """What an imported event asserts (generated values excluded): the owner-entry values plus currency and origin."""
    return {**semantic(ev), "currency": ev.currency, "origin": ev.origin.value}


def append_imported_event(store: Store, ev: C.LedgerEvent, mode: Mode) -> bool:
    """The ledger sink of the CSV import route (``egxlab import --kind ledger``): one event of a file, through the same
    boundary as an owner entry. Returns True when the event was newly written and False when the same event (same id, same
    values; ``recorded_at`` is generated at each read and ignored) is already recorded, so re-importing a file appends
    nothing. Raises ``EntryRefused`` (a ``ValueError``; the importer quarantines the row) when the id exists with different
    content ("record a correction instead"), when the origin is not one this home's daily report reads
    (``_scope``: demo reads DEMO/FIXTURE/MANUAL, real reads REAL/MANUAL), when the lane is not ACTUAL (paper accounts are
    written by the daily run) or when the account's effective ledger, rebuilt exactly as the report rebuilds it, would no
    longer rebuild with this event (an oversell, a sale before its purchase, a correction of an unknown or corrected entry).
    Under one store transaction with the hash-chained writer; a refused event leaves nothing behind."""
    if ev.lane != C.Lane.ACTUAL:
        raise EntryRefused(f"{ev.event_id}: owner imports record the ACTUAL lane only (lane {ev.lane.value})")
    if ev.origin not in _scope(mode)[0]:
        raise EntryRefused(f"{ev.event_id}: origin {ev.origin.value} is not read by a {mode} home's daily report "
                           f"(it reads {', '.join(sorted(o.value for o in _scope(mode)[0]))})")
    with store.tx() as conn:
        row = conn.execute("SELECT payload FROM ledger_events WHERE event_id=?", (ev.event_id,)).fetchone()
        if row is not None:
            if _imported_values(C.LedgerEvent.model_validate_json(row[0])) == _imported_values(ev):
                return False
            raise EntryRefused(f"ledger event {ev.event_id} already exists with different content; nothing was written. "
                               "Record a correction instead")
        if ev.event_type == C.LedgerEventType.CORRECTION:
            problem = correction_target_check(ev.account_id, ev.reference_id or "", mode)(store)
            if problem:
                raise EntryRefused(f"{ev.event_id}: {problem}")
        problem, _ = ledger_problem(store, ev.account_id, mode, [ev])
        if problem:
            raise EntryRefused(f"{ev.event_id}: {problem}")
        return LedgerWriter(store)._append(conn, ev)


def _fill_event(eid: str, account_id: str, side: str, security_id: str, trade_date: date, quantity: Decimal,
                price: Decimal, fees: Decimal, settlement_date: date | None, note: str, origin: C.Origin) -> C.LedgerEvent:
    t = C.LedgerEventType.BUY_FILL if side == "BUY" else C.LedgerEventType.SELL_FILL
    return C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=account_id, event_type=t, event_date=trade_date,
                         recorded_at=utcnow(), security_id=security_id, quantity=quantity, price=price, fees=fees,
                         settlement_date=settlement_date, note=note or None, origin=origin)


def record_fill(store: Store, *, account_id: str, side: Literal["BUY", "SELL"], security_id: str, trade_date: date,
                quantity: Decimal, price: Decimal, fees: Decimal, settlement_date: date | None, submission_id: str,
                note: str = "", origin: C.Origin = C.Origin.MANUAL, mode: Mode | None = None,
                checks: list[NewActionCheck] | tuple = ()) -> tuple[str, bool]:
    eid, new, _ = record_fill_ex(store, account_id=account_id, side=side, security_id=security_id, trade_date=trade_date,
                                 quantity=quantity, price=price, fees=fees, settlement_date=settlement_date,
                                 submission_id=submission_id, note=note, origin=origin, mode=mode, checks=checks)
    return eid, new


def record_fill_ex(store: Store, *, account_id: str, side: Literal["BUY", "SELL"], security_id: str, trade_date: date,
                   quantity: Decimal, price: Decimal, fees: Decimal, settlement_date: date | None, submission_id: str,
                   note: str = "", origin: C.Origin = C.Origin.MANUAL, mode: Mode | None = None,
                   checks: list[NewActionCheck] | tuple = ()) -> tuple[str, bool, list[str]]:
    eid = _eid("fill", submission_id, a=account_id, side=side, sec=security_id, d=trade_date, q=quantity, p=price, f=fees)
    ev = _fill_event(eid, account_id, side, security_id, trade_date, quantity, price, fees, settlement_date, note, origin)
    return _submit(store, "fill", account_id, submission_id, [ev], _mode(mode, origin), list(checks))


def record_cash(store: Store, *, account_id: str, kind: Literal["DEPOSIT", "WITHDRAWAL", "FEE", "DIVIDEND_PAYMENT"],
                on: date, amount: Decimal, submission_id: str, security_id: str | None = None, reference_id: str | None = None,
                note: str = "", origin: C.Origin = C.Origin.MANUAL, mode: Mode | None = None,
                checks: list[NewActionCheck] | tuple = ()) -> tuple[str, bool]:
    t = {"DEPOSIT": C.LedgerEventType.CASH_DEPOSIT, "WITHDRAWAL": C.LedgerEventType.CASH_WITHDRAWAL,
         "FEE": C.LedgerEventType.FEE, "DIVIDEND_PAYMENT": C.LedgerEventType.DIVIDEND_PAYMENT}[kind]
    eid = _eid("cash", submission_id, a=account_id, k=kind, d=on, amt=amount, sec=security_id)
    ev = C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=account_id, event_type=t, event_date=on, recorded_at=utcnow(),
                       amount=amount, security_id=security_id, reference_id=reference_id, note=note or None, origin=origin)
    eid, new, _ = _submit(store, "cash", account_id, submission_id, [ev], _mode(mode, origin), list(checks))
    return eid, new


def correction_target_check(account_id: str, corrects_event_id: str, mode: Mode,
                            allow_correcting_corrections: bool = False) -> NewActionCheck:
    """The target exists in this home's records of the account, is not already corrected and (unless allowed) is not
    itself a correction."""
    def check(store: Store) -> str | None:
        evs = account_events(store, account_id, mode)
        target = next((e for e in evs if e.event_id == corrects_event_id), None)
        if target is None:
            return "that entry does not exist in this account's records"
        if target.event_type == C.LedgerEventType.CORRECTION and not allow_correcting_corrections:
            return "that entry is itself a correction"
        active = {e.reference_id for e in evs if e.event_type == C.LedgerEventType.CORRECTION}
        if corrects_event_id in active:
            return "that entry was already corrected"
        return None
    return check


def record_correction(store: Store, *, account_id: str, corrects_event_id: str, on: date, reason: str, submission_id: str,
                      origin: C.Origin = C.Origin.MANUAL, mode: Mode | None = None, replacement: Replacement | None = None,
                      checks: list[NewActionCheck] | tuple = ()) -> tuple[str, bool]:
    if not reason.strip():
        raise ValueError("a correction needs a reason")
    m = _mode(mode, origin)
    eid = _eid("corr", submission_id, a=account_id, ref=corrects_event_id)
    corr = C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=account_id, event_type=C.LedgerEventType.CORRECTION,
                         event_date=on, recorded_at=utcnow(), reference_id=corrects_event_id, note=reason, origin=origin)
    new = [corr]
    if replacement is not None:
        r = replacement
        rid = _eid("repl", submission_id, a=account_id, side=r.side, sec=r.security_id, d=r.trade_date, q=r.quantity,
                   p=r.price, f=r.fees)
        new.append(_fill_event(rid, account_id, r.side, r.security_id, r.trade_date, r.quantity, r.price, r.fees,
                               r.settlement_date, r.note, origin))
    eid, created, _ = _submit(store, "corr", account_id, submission_id, new, m,
                              [correction_target_check(account_id, corrects_event_id, m), *checks])
    return eid, created


__all__ = ["append_imported_event", "record_fill", "record_fill_ex", "record_cash", "record_correction", "Replacement", "OwnerSubmission",
           "SubmissionReused", "EntryRefused", "ledger_problem", "semantic", "correction_target_check", "entitlement_inconsistencies"]
