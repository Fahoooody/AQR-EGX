"""Pure book rebuild from ledger events (Decimal throughout). See DR-003.

Semantics (declared, tested in tests/invariants/test_ledger_*.py):

* Corrections: a CORRECTION whose ``reference_id`` names an event removes that event from
  the rebuilt book ("restated" view) whatever the correction's date; a correction of a
  correction restores the original. A replacement, if any, is an ordinary new event.
  For an as-known-at view, pass only events with ``recorded_at <= cutoff``.
* Ordering: by ``event_date``; on the same date OPENING_POSITION first, then corporate
  action events (holders *before* the ex-date open are entitled), then everything else in
  input order.
* Cash: a fill's cash moves on its explicit ``settlement_date``, else on the date the
  ``SettlementPolicy`` derives (SETTLEMENT_LAG_SESSIONS rule + session calendar), else it is
  SETTLEMENT_UNKNOWN (flagged; unknown sale proceeds are never available, unknown purchase
  obligations always reduce available cash). Deposits/withdrawals/fees/dividend payments
  move cash on their ``settlement_date`` or ``event_date``. Nothing assumes T+2.
* ``available_cash = cash_settled - pending purchase obligations (dated + unknown)``.
  Unsettled sale proceeds and dividend receivables never fund a purchase.
* Fees on fills are part of cost basis (buy) / reduce proceeds (sell); ``fees_total`` counts
  fill fees and standalone FEE events. Average-cost basis.
* SHARE_ADJUSTMENT: ``price`` carries the share factor (ratio_new/ratio_old), ``amount`` the
  optional cash-in-lieu for fractions (contract change proposed: a dedicated ``factor`` field).
* Selling more than held raises ``BookError`` (no shorting). Negative cash / unfunded
  purchases are recorded in ``errors`` (never silently allowed).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_FLOOR, Decimal
from typing import Iterable, Mapping, Sequence

from egxlab import contracts as C
from egxlab.contracts import utcnow
from egxlab.execution.rules import LAB_SCOPE, RuleBook, TradeContext, UnknownRule

ZERO = Decimal(0)
T = C.LedgerEventType
CA_TYPES = (T.SHARE_ADJUSTMENT, T.DIVIDEND_ENTITLEMENT)


class BookError(ValueError):
    pass


# --------------------------------------------------------------------- settlement
@dataclass(frozen=True)
class SettlementPolicy:
    """Settlement date = the session ``lag`` sessions after the trade session in ``calendar``.

    Unknown (returns None) when no allowed SETTLEMENT_LAG_SESSIONS version is effective on the
    trade date, the trade date is not a calendar session, or the calendar is too short."""

    lag_rules: tuple[C.MarketRuleVersion, ...] = ()
    calendar: tuple[date, ...] = ()
    context: TradeContext = LAB_SCOPE       # rule applicability context (unknown scoped attributes block)

    @classmethod
    def from_rulebook(cls, rulebook: RuleBook, calendar: Iterable[date], context: TradeContext | None = None) -> "SettlementPolicy":
        return cls(tuple(rulebook.all_of(C.RuleType.SETTLEMENT_LAG_SESSIONS)), tuple(sorted(set(calendar))), context or LAB_SCOPE)

    @classmethod
    def unknown(cls) -> "SettlementPolicy":
        return cls()

    def settlement_date(self, trade_date: date) -> tuple[date | None, str | None]:
        try:
            rule = RuleBook(list(self.lag_rules), allow_origins=frozenset(C.Origin)).get(
                C.RuleType.SETTLEMENT_LAG_SESSIONS, trade_date, self.context)
        except UnknownRule as e:
            return None, str(e)
        lag = int(rule.value.get("sessions", rule.value.get("lag")))
        if trade_date not in self.calendar:
            return None, f"trade date {trade_date} not in session calendar"
        i = self.calendar.index(trade_date) + lag
        if i >= len(self.calendar):
            return None, f"session calendar ends before T+{lag} of {trade_date}"
        return self.calendar[i], None


# --------------------------------------------------------------------- state
@dataclass
class PendingFlow:
    event_id: str
    settle_date: date | None            # None = SETTLEMENT_UNKNOWN
    amount: Decimal                     # signed: + inflow (sale proceeds), - outflow (purchase)
    security_id: str | None
    kind: str


@dataclass
class Receivable:
    key: str                            # entitlement event_id
    security_id: str | None
    ex_date: date
    entitled: Decimal
    outstanding: Decimal
    reference_id: str | None            # corporate action id
    expected_payment: date | None


@dataclass
class BookState:
    settlement: SettlementPolicy = field(default_factory=SettlementPolicy.unknown)
    as_of: date | None = None
    shares: dict[str, Decimal] = field(default_factory=dict)
    cost_basis: dict[str, Decimal] = field(default_factory=dict)   # total basis per security
    realized_pnl: Decimal = ZERO
    cash_settled: Decimal = ZERO
    pending: dict[str, PendingFlow] = field(default_factory=dict)
    receivables: dict[str, Receivable] = field(default_factory=dict)
    fees_total: Decimal = ZERO
    dividend_income: Decimal = ZERO
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    applied: list[str] = field(default_factory=list)

    # ---------------------------------------------------------------- views
    def avg_cost(self, security_id: str) -> Decimal | None:
        q = self.shares.get(security_id, ZERO)
        return self.cost_basis.get(security_id, ZERO) / q if q else None

    def _by_date(self, sign: int) -> dict[date, Decimal]:
        out: dict[date, Decimal] = {}
        for p in self.pending.values():
            if p.settle_date is not None and (p.amount > 0) == (sign > 0) and p.amount != 0:
                out[p.settle_date] = out.get(p.settle_date, ZERO) + abs(p.amount)
        return dict(sorted(out.items()))

    @property
    def pending_in(self) -> dict[date, Decimal]:
        return self._by_date(+1)

    @property
    def pending_out(self) -> dict[date, Decimal]:
        return self._by_date(-1)

    @property
    def unknown_settlement_in(self) -> Decimal:
        return sum((p.amount for p in self.pending.values() if p.settle_date is None and p.amount > 0), ZERO)

    @property
    def unknown_settlement_out(self) -> Decimal:
        return sum((-p.amount for p in self.pending.values() if p.settle_date is None and p.amount < 0), ZERO)

    @property
    def receivables_total(self) -> Decimal:
        return sum((r.outstanding for r in self.receivables.values()), ZERO)

    @property
    def available_cash(self) -> Decimal:
        return self.cash_settled - sum(self.pending_out.values(), ZERO) - self.unknown_settlement_out

    def market_value(self, prices: Mapping[str, Decimal]) -> Decimal:
        missing = [s for s, q in self.shares.items() if q and s not in prices]
        if missing:
            raise BookError(f"no price for {missing}")
        return sum((q * prices[s] for s, q in self.shares.items()), ZERO)

    def equity(self, prices: Mapping[str, Decimal]) -> Decimal:
        """Settled cash + all pending flows (signed) + receivables + marked positions."""
        return (self.cash_settled + sum((p.amount for p in self.pending.values()), ZERO)
                + self.receivables_total + self.market_value(prices))

    def copy(self) -> "BookState":
        return copy.deepcopy(self)

    # ---------------------------------------------------------------- mutation
    def _flag(self, bucket: list[str], msg: str) -> None:
        if msg not in bucket:
            bucket.append(msg)

    def advance(self, to: date) -> None:
        """Settle every dated pending flow due on or before ``to``."""
        if self.as_of is not None and to < self.as_of:
            return
        for eid, p in list(self.pending.items()):
            if p.settle_date is not None and p.settle_date <= to:
                self.cash_settled += p.amount
                del self.pending[eid]
        self.as_of = to
        if self.cash_settled < 0:
            self._flag(self.errors, f"NEGATIVE_CASH: settled cash {self.cash_settled} on {to}")

    def _cash(self, ev: C.LedgerEvent, amount: Decimal, kind: str, settle: date | None, unknown_reason: str | None = None) -> None:
        if settle is not None and settle < ev.event_date:
            self._flag(self.errors, f"{ev.event_id}: settlement_date {settle} before event_date {ev.event_date}")
        if settle is None:
            self.pending[ev.event_id] = PendingFlow(ev.event_id, None, amount, ev.security_id, kind)
            self._flag(self.unknowns, f"SETTLEMENT_UNKNOWN: {ev.event_id} ({kind} {amount}): {unknown_reason}")
        elif self.as_of is not None and settle <= self.as_of:
            self.cash_settled += amount
        else:
            self.pending[ev.event_id] = PendingFlow(ev.event_id, settle, amount, ev.security_id, kind)

    def _fill_settlement(self, ev: C.LedgerEvent) -> tuple[date | None, str | None]:
        if ev.settlement_date is not None:
            return ev.settlement_date, None
        return self.settlement.settlement_date(ev.event_date)

    def apply(self, ev: C.LedgerEvent) -> None:
        self.advance(ev.event_date)
        sec, t = ev.security_id, ev.event_type
        if t == T.CASH_DEPOSIT:
            self._cash(ev, ev.amount, "deposit", ev.settlement_date or ev.event_date)
        elif t == T.CASH_WITHDRAWAL:
            if self.available_cash < ev.amount:
                self._flag(self.errors, f"INSUFFICIENT_AVAILABLE_CASH: {ev.event_id} withdraws {ev.amount}, available {self.available_cash}")
            self._cash(ev, -ev.amount, "withdrawal", ev.settlement_date or ev.event_date)
        elif t == T.FEE:
            self.fees_total += ev.amount
            self._cash(ev, -ev.amount, "fee", ev.settlement_date or ev.event_date)
        elif t == T.BUY_FILL or t == T.RIGHTS_SUBSCRIPTION:
            if not sec or not ev.quantity or ev.price is None:
                raise BookError(f"{ev.event_id}: acquisition needs security, quantity and price")
            out = ev.quantity * ev.price + ev.fees
            if self.available_cash < out:
                self._flag(self.errors, f"INSUFFICIENT_AVAILABLE_CASH: {ev.event_id} needs {out}, available {self.available_cash}")
            self.shares[sec] = self.shares.get(sec, ZERO) + ev.quantity
            self.cost_basis[sec] = self.cost_basis.get(sec, ZERO) + out
            self.fees_total += ev.fees
            if t == T.BUY_FILL:
                sd, why = self._fill_settlement(ev)
            else:
                sd, why = ev.settlement_date or ev.event_date, None
            self._cash(ev, -out, "buy" if t == T.BUY_FILL else "rights", sd, why)
        elif t == T.SELL_FILL:
            held = self.shares.get(sec, ZERO)
            if ev.quantity > held:
                raise BookError(f"{ev.event_id}: sells {ev.quantity} {sec} but only {held} held (no shorting)")
            basis = self.cost_basis.get(sec, ZERO)
            removed = basis if ev.quantity == held else basis * ev.quantity / held
            proceeds = ev.quantity * ev.price - ev.fees
            self.realized_pnl += proceeds - removed
            self.fees_total += ev.fees
            self._set_position(sec, held - ev.quantity, basis - removed)
            sd, why = self._fill_settlement(ev)
            self._cash(ev, proceeds, "sell", sd, why)
        elif t == T.DIVIDEND_ENTITLEMENT:
            held = self.shares.get(sec, ZERO) if sec else ZERO
            if ev.quantity is not None and ev.quantity != held:
                self._flag(self.warnings, f"{ev.event_id}: entitlement quantity {ev.quantity} != shares held {held}")
            if ev.amount is not None:
                amt = ev.amount
            elif ev.price is not None:
                amt = held * ev.price
            else:
                self._flag(self.unknowns, f"DIVIDEND_AMOUNT_UNKNOWN: {ev.event_id}")
                return self._done(ev)
            self.receivables[ev.event_id] = Receivable(ev.event_id, sec, ev.event_date, amt, amt, ev.reference_id, ev.settlement_date)
            self.dividend_income += amt
        elif t == T.DIVIDEND_PAYMENT:
            rec = self._find_receivable(ev.reference_id)
            amt = ev.amount if ev.amount is not None else (rec.outstanding if rec else None)
            if amt is None:
                self._flag(self.unknowns, f"DIVIDEND_PAYMENT_AMOUNT_UNKNOWN: {ev.event_id}")
                return self._done(ev)
            if rec is None:
                self._flag(self.warnings, f"{ev.event_id}: dividend payment without matching entitlement ({ev.reference_id})")
                self.dividend_income += amt
            else:
                rec.outstanding -= amt
                if rec.outstanding != 0:
                    self._flag(self.warnings, f"{ev.event_id}: payment {amt} leaves receivable {rec.key} at {rec.outstanding}")
                if rec.outstanding == 0:
                    del self.receivables[rec.key]
            self._cash(ev, amt, "dividend", ev.settlement_date or ev.event_date)
        elif t == T.SHARE_ADJUSTMENT:
            self._adjust(ev)
        elif t == T.OPENING_POSITION:
            if sec:
                if not ev.quantity:
                    raise BookError(f"{ev.event_id}: opening position needs quantity")
                if ev.price is None:
                    self._flag(self.unknowns, f"COST_BASIS_UNKNOWN: {ev.event_id} {sec}")
                basis = ev.quantity * (ev.price or ZERO)
                self._set_position(sec, self.shares.get(sec, ZERO) + ev.quantity, self.cost_basis.get(sec, ZERO) + basis)
            if ev.amount is not None and not sec:
                self._cash(ev, ev.amount, "opening_cash", ev.settlement_date or ev.event_date)
        elif t == T.SETTLEMENT_CONFIRMATION:
            p = self.pending.pop(ev.reference_id or "", None)
            if p is None:
                self._flag(self.warnings, f"{ev.event_id}: nothing pending for {ev.reference_id}")
            else:
                if ev.amount is not None and ev.amount != abs(p.amount):
                    self._flag(self.warnings, f"{ev.event_id}: confirmed {ev.amount} != pending {abs(p.amount)}")
                self.cash_settled += p.amount
        elif t == T.CORRECTION:
            pass  # handled by rebuild (exclusion)
        else:  # pragma: no cover - enum exhaustive
            self._flag(self.warnings, f"{ev.event_id}: unsupported event type {t.value}")
        self._done(ev)

    def _done(self, ev: C.LedgerEvent) -> None:
        self.applied.append(ev.event_id)
        if self.cash_settled < 0:
            self._flag(self.errors, f"NEGATIVE_CASH: settled cash {self.cash_settled} after {ev.event_id}")

    def _set_position(self, sec: str, qty: Decimal, basis: Decimal) -> None:
        if qty == 0:
            self.shares.pop(sec, None)
            self.cost_basis.pop(sec, None)
        else:
            self.shares[sec], self.cost_basis[sec] = qty, basis

    def _find_receivable(self, ref: str | None) -> Receivable | None:
        if ref is None:
            return None
        if ref in self.receivables:
            return self.receivables[ref]
        hits = [r for r in self.receivables.values() if r.reference_id == ref]
        return hits[0] if len(hits) == 1 else None

    def _adjust(self, ev: C.LedgerEvent) -> None:
        sec, factor = ev.security_id, ev.price
        if not sec or factor is None or factor <= 0:
            self._flag(self.errors, f"{ev.event_id}: share adjustment needs security_id and positive factor (price)")
            return
        held, basis = self.shares.get(sec, ZERO), self.cost_basis.get(sec, ZERO)
        if held == 0:
            self._flag(self.warnings, f"{ev.event_id}: adjustment for {sec} with no position")
            return
        new = held * factor
        whole = new.to_integral_value(rounding=ROUND_FLOOR)
        frac = new - whole
        if frac and ev.amount is not None:
            frac_basis = basis * frac / new
            self.realized_pnl += ev.amount - frac_basis
            self._set_position(sec, whole, basis - frac_basis)
            self._cash(ev, ev.amount, "cash_in_lieu", ev.settlement_date or ev.event_date)
        else:
            if frac:
                self._flag(self.warnings, f"FRACTIONAL_SHARES_UNRESOLVED: {ev.event_id} {sec} {new} (no cash-in-lieu amount)")
            self._set_position(sec, new, basis)


# --------------------------------------------------------------------- rebuild
def excluded_by_corrections(events: Sequence[C.LedgerEvent]) -> set[str]:
    by_target: dict[str, list[str]] = {}
    for e in events:
        if e.event_type == T.CORRECTION and e.reference_id:
            by_target.setdefault(e.reference_id, []).append(e.event_id)
    memo: dict[str, bool] = {}

    def excl(eid: str, depth: int = 0) -> bool:
        if eid not in memo:
            if depth > len(events):
                raise BookError("correction cycle")
            memo[eid] = any(not excl(c, depth + 1) for c in by_target.get(eid, ()))
        return memo[eid]

    return {e.event_id for e in events if excl(e.event_id)}


def _priority(e: C.LedgerEvent) -> int:
    return 0 if e.event_type == T.OPENING_POSITION else 1 if e.event_type in CA_TYPES else 2


def rebuild(events: Sequence[C.LedgerEvent], as_of: date, settlement: SettlementPolicy | None = None) -> BookState:
    """Pure: the book of one lane/account as of the close of ``as_of``."""
    events = list(events)
    keys = {(e.lane, e.account_id) for e in events}
    if len(keys) > 1:
        raise BookError(f"events span several lanes/accounts: {sorted((k[0].value, k[1]) for k in keys)}")
    book = BookState(settlement=settlement or SettlementPolicy.unknown())
    ids = {e.event_id for e in events}
    if len(ids) != len(events):
        raise BookError("duplicate event_id in input")
    for e in events:
        if e.event_type == T.CORRECTION and e.reference_id not in ids:
            book._flag(book.warnings, f"{e.event_id}: corrects {e.reference_id}, which is not in the input")
    origins = {e.origin for e in events}
    if origins & {C.Origin.FIXTURE, C.Origin.DEMO} and origins & {C.Origin.REAL, C.Origin.MANUAL}:
        book._flag(book.warnings, f"MIXED_ORIGINS: {sorted(o.value for o in origins)}")
    excluded = excluded_by_corrections(events)
    live = [(e.event_date, _priority(e), i, e) for i, e in enumerate(events)
            if e.event_date <= as_of and e.event_id not in excluded and e.event_type != T.CORRECTION]
    for *_, e in sorted(live, key=lambda x: x[:3]):
        book.apply(e)
    book.advance(as_of)
    return book


# --------------------------------------------------------------------- corporate actions
def _shares_at_open(events: Sequence[C.LedgerEvent], security_id: str, ex_date: date) -> Decimal:
    pre = [e for e in events if e.event_type == T.CORRECTION or e.event_date < ex_date
           or (e.event_date == ex_date and e.event_type in CA_TYPES)]
    return rebuild(pre, ex_date).shares.get(security_id, ZERO)


def _ca_priority(action_type: C.CorporateActionType) -> int:
    if action_type in (
        C.CorporateActionType.STOCK_SPLIT,
        C.CorporateActionType.BONUS_SHARES,
        C.CorporateActionType.REVERSE_SPLIT,
    ):
        return 0
    if action_type == C.CorporateActionType.CASH_DIVIDEND:
        return 1
    return 2


def derive_corporate_action_events(actions: Iterable[C.CorporateAction], events: Sequence[C.LedgerEvent], lane: C.Lane,
                                   account_id: str, *, allow_origins: Iterable[C.Origin] = (C.Origin.REAL, C.Origin.MANUAL),
                                   recorded_at: datetime | None = None) -> list[C.LedgerEvent]:
    """Entitlement / share-adjustment events implied by corporate actions for positions held at
    the ex-date open. Event ids are ``ca:<lane>:<account>:<action_id>``; ids already present in
    ``events`` are skipped, so re-running is idempotent. Dividend *payments* are never derived
    (cash receipt must be confirmed); the expected payment date goes in ``settlement_date``.
    Rights issues, delistings and renames are not handled here."""
    allow = set(allow_origins)
    mine = [e for e in events if e.lane == lane and e.account_id == account_id]
    existing = {e.event_id for e in mine}
    derived: list[C.LedgerEvent] = []
    rec = recorded_at or utcnow()
    adjust = (C.CorporateActionType.STOCK_SPLIT, C.CorporateActionType.BONUS_SHARES, C.CorporateActionType.REVERSE_SPLIT)
    for a in sorted(actions, key=lambda a: (a.ex_date or date.max, _ca_priority(a.action_type), a.action_id)):
        if a.origin not in allow or a.ex_date is None:
            continue
        if a.action_type != C.CorporateActionType.CASH_DIVIDEND and a.action_type not in adjust:
            continue
        eid = f"ca:{lane.value}:{account_id}:{a.action_id}"
        if eid in existing:
            continue
        held = _shares_at_open(mine + derived, a.security_id, a.ex_date)
        if held <= 0:
            continue
        common = dict(event_id=eid, lane=lane, account_id=account_id, event_date=a.ex_date, recorded_at=rec,
                      security_id=a.security_id, quantity=held, reference_id=a.action_id, origin=a.origin,
                      entered_by="system:corporate_actions", currency=a.currency)
        if a.action_type == C.CorporateActionType.CASH_DIVIDEND:
            ev = C.LedgerEvent(event_type=T.DIVIDEND_ENTITLEMENT, price=a.cash_per_share, amount=held * a.cash_per_share,
                               settlement_date=a.payment_date, note="expected payment date in settlement_date", **common)
        else:
            ev = C.LedgerEvent(event_type=T.SHARE_ADJUSTMENT, price=a.share_factor,
                               note=f"share factor {a.ratio_new}/{a.ratio_old} in price", **common)
        derived.append(ev)
    return derived


def read_audited_book(
    store: Any,
    *,
    account_id: str,
    origins: Iterable[C.Origin] | None = None,
    mode: str = "real",
    as_of: date | None = None,
    fallback_cards: Sequence[Mapping[str, Any]] = (),
    fallback_book: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only audited ledger reduction using canonical ``book.rebuild()`` and ``derive_corporate_action_events()``.

    Handles multi-hop ``CORRECTION`` chains, ``SHARE_ADJUSTMENT`` split multipliers, settlement rules,
    security ticker mapping from ``SecurityVersion`` (+ fallback cards), and sold-out closed positions.
    """
    from egxlab.staging.core import EgxCalendar
    from egxlab.ledger.writer import events as ledger_events

    allowed_origins = set(origins) if origins is not None else None
    evs = [
        e for e in ledger_events(store, C.Lane.ACTUAL, account_id)
        if allowed_origins is None or e.origin in allowed_origins
    ]
    warnings: list[str] = []
    sid_to_ticker: dict[str, str] = {}
    for c in fallback_cards:
        sid = str(c.get("security_id") or "").strip()
        tkr = str(c.get("ticker") or sid).strip().upper()
        if sid and tkr:
            sid_to_ticker[sid] = tkr
    try:
        for sv in store.query(C.SecurityVersion):
            sid = str(sv.security_id or "").strip()
            tkr = str(sv.ticker or sid).strip().upper()
            if sid and tkr:
                sid_to_ticker[sid] = tkr
    except Exception as exc:
        warnings.append(f"TICKERS_NOT_READ: {type(exc).__name__}; positions may show security ids.")

    positions: dict[str, int] = {}
    avg_costs: dict[str, float] = {}
    cash_settled = 0.0
    cash_available = 0.0
    realized_pnl = 0.0
    fees_paid = 0.0

    if evs:
        ca_origins = (
            {C.Origin.DEMO, C.Origin.FIXTURE}
            if mode != "real"
            else {C.Origin.REAL, C.Origin.MANUAL}
        )
        all_actions = mode != "real"
        actions: list[C.CorporateAction] = []
        try:
            actions = [
                a for a in store.query(C.CorporateAction)
                if a.origin in ca_origins and (all_actions or a.verification == C.Verification.VERIFIED)
            ]
        except Exception as exc:
            warnings.append(f"CORPORATE_ACTIONS_NOT_READ: {type(exc).__name__}; splits and dividends are missing from this book.")

        settlement = SettlementPolicy.unknown()
        try:
            rules = store.query(C.MarketRuleVersion)
            rb = RuleBook(rules)
            if rb.all_of(C.RuleType.SETTLEMENT_LAG_SESSIONS):
                cal = EgxCalendar.load()
                settlement = SettlementPolicy.from_rulebook(rb, cal.sessions_between(cal.covered_from, cal.covered_to))
        except Exception as exc:
            warnings.append(f"SETTLEMENT_RULES_NOT_READ: {type(exc).__name__}; unsettled trades stay unsettled.")

        effective_evs = list(evs)
        if actions:
            effective_evs = effective_evs + derive_corporate_action_events(
                actions, evs, C.Lane.ACTUAL, account_id, allow_origins=ca_origins, recorded_at=utcnow(),
            )
        eff_as_of = as_of or max([date.today(), *(e.event_date for e in effective_evs)])
        st = rebuild(effective_evs, eff_as_of, settlement=settlement)
        for sid, qty_dec in sorted(st.shares.items()):
            q_int = int(qty_dec.to_integral_value(rounding=ROUND_FLOOR))
            if q_int > 0:
                tkr = sid_to_ticker.get(sid) or str(sid).strip().upper()
                positions[tkr] = positions.get(tkr, 0) + q_int
                basis_dec = st.cost_basis.get(sid, ZERO)
                if basis_dec > ZERO and qty_dec > ZERO:
                    avg_costs[tkr] = round(float(basis_dec / qty_dec), 4)
        cash_settled = float(st.cash_settled)
        cash_available = float(st.available_cash)
        realized_pnl = float(st.realized_pnl)
        fees_paid = float(st.fees_total)
        warnings.extend(st.errors)
        warnings.extend(st.warnings)
    elif fallback_book:
        try:
            cash_settled = float(fallback_book.get("cash_settled") or 0.0)
            avail = fallback_book.get("available_cash", fallback_book.get("cash_available"))
            cash_available = cash_settled if avail is None else float(avail)
        except Exception:
            cash_settled = 0.0
            cash_available = 0.0
        for sid, qty in sorted((fallback_book.get("positions") or {}).items()):
            try:
                q_int = int(Decimal(str(qty)).to_integral_value(rounding=ROUND_FLOOR))
            except Exception:
                q_int = 0
            if q_int > 0:
                tkr = sid_to_ticker.get(str(sid)) or str(sid).strip().upper()
                positions[tkr] = positions.get(tkr, 0) + q_int

    return {
        "has_ledger_events": bool(evs),
        "positions": positions,
        "avg_costs": avg_costs,
        "cash_settled": cash_settled,
        "cash_available": cash_available,
        "realized_pnl_egp": realized_pnl,
        "fees_paid_egp": fees_paid,
        "sid_to_ticker": sid_to_ticker,
        "warnings": warnings,
    }


__all__ = ["BookState", "BookError", "SettlementPolicy", "PendingFlow", "Receivable", "rebuild", "read_audited_book",
           "derive_corporate_action_events", "excluded_by_corrections"]
