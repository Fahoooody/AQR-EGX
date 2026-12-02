"""Next-eligible-session execution replay on daily bars (PAPER lane). See DR-003.

* A decision made after the close of ``signal_session`` can only fill on a *later* session
  of the bar calendar (sessions observed in ``bars``); same-session fills are impossible.
* A session is eligible for a security if it has a bar, volume > 0, a usable price on the
  declared basis (``open`` default, or ``close``) and is not limit-locked (high == low at a
  move of at least the PRICE_LIMIT rule; unknown PRICE_LIMIT -> flagged, not assumed).
* Ineligible sessions are skipped; the first eligible session must come within
  ``max_wait_sessions`` calendar sessions, else the order is rejected (stale/missing data).
* Fill qty <= participation cap x bar volume, rounded down to the LOT_SIZE lot; buys are
  limited to ``available_cash`` (settled cash minus purchase obligations) including costs;
  sells are limited to shares held (no shorting). A remainder carries for ``carry_sessions``
  further calendar sessions, then expires (reported in ``rejections``).
* Costs come from ``params.cost_model`` (a fee profile, :mod:`egxlab.execution.fees`; the pipeline and
  research runner pass the configured one, default ``owner-flat-egp2``: EGP 2 once per executed order ID)
  or, when it is None, from the RuleBook via ``RuleBook.order_costs``. Either way the fills of one order are one broker
  order, so order-level fee components (e.g. a fixed brokerage per order) are charged once on the
  cumulative executed notional and each fill books only its incremental attribution; execution-level
  components are charged per fill. A remainder carried to a later session stays the same order unless
  ``carry_is_new_order`` (a declared assumption either way: the owner's broker decides). Placement-
  charged (refund-policy) components cannot be booked fill-by-fill and are treated as unknown.
  In strict mode an unknown required cost rule (or lot / cap) rejects the order with
  ``"unknown rule: <TYPE>"``; nothing fills at zero cost silently.
* Rules are looked up for the order's :class:`TradeContext` (``context_for(security_id)`` or
  ``context``); unknown applicability blocks like an unknown rule.
* Daily OHLCV cannot prove an intraday fill at the open/close; these are modelled fills.
* A replay interval can be split into consecutive calls without changing a result: with
  ``release_open_at_end`` the orders still live when the bars end come back as :class:`OpenOrder` states
  (``ReplayResult.open``: remaining quantity, wait / carry clocks, fills so far, lifetimes) instead of an "end of
  data" rejection, and the next call takes them as ``carried`` (processed before its new orders; clocks, order ID and
  fee attribution continue, nothing is re-initialised). ``process_from`` makes earlier sessions of ``bars`` context
  only (previous-close lookups for the limit-lock test); they are not processed.
* ``fee_inclusive_targets`` (opt-in) sizes a BUY value target to the largest lot multiple whose notional plus that
  execution's fee attribution stays within the target; the default keeps ``round_lot(target / price)``.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Callable, Literal, Sequence

import pandas as pd

from egxlab import contracts as C
from egxlab.contracts import utcnow
from egxlab.execution.rules import COST_RULES, LAB_SCOPE, OrderCostBreakdown, RuleBook, TradeContext, UnknownRule
from egxlab.ledger.book import BookState

if TYPE_CHECKING:
    from egxlab.execution.fees import CostModel

ZERO = Decimal(0)


@dataclass(frozen=True)
class Order:
    order_id: str
    security_id: str
    side: Literal["BUY", "SELL"]
    signal_session: date                 # decision made after this session's close
    quantity: Decimal | None = None
    target_value: Decimal | None = None  # EGP notional; converted to lots at the fill price

    def __post_init__(self) -> None:
        if self.side not in ("BUY", "SELL"):
            raise ValueError("side must be BUY or SELL")
        if (self.quantity is None) == (self.target_value is None):
            raise ValueError("give exactly one of quantity / target_value")
        v = self.quantity if self.quantity is not None else self.target_value
        if v is None or v <= 0:
            raise ValueError("quantity / target_value must be positive")


@dataclass(frozen=True)
class ReplayParams:
    account_id: str = "paper"
    price_basis: Literal["open", "close"] = "open"
    participation_cap: Decimal | None = None   # None -> MAX_PARTICIPATION rule, else unknown
    max_wait_sessions: int = 5
    carry_sessions: int = 0
    strict: bool = True
    required_cost_rules: tuple[C.RuleType | str, ...] = COST_RULES
    origin: C.Origin = C.Origin.DEMO
    recorded_at: datetime | None = None
    context: TradeContext = LAB_SCOPE                               # rule applicability context
    context_for: Callable[[str], TradeContext] | None = None        # per-security context (overrides ``context``)
    carry_is_new_order: bool = False                                # True: each session's fill is its own broker order
    cost_model: "CostModel | None" = None                           # fee profile; None -> RuleBook cost rules
    fee_inclusive_targets: bool = False   # BUY value target -> largest lot multiple with notional + fee <= target
    release_open_at_end: bool = False     # live orders at the end of the bars -> ReplayResult.open, not a rejection
    process_from: date | None = None      # sessions before this are context only (lookups), not processed
    round_to_tick: bool = False           # fill price rounded to the TICK_SIZE rule (BUY up, SELL down: never better)


@dataclass
class OpenOrder:
    """An order's replay state, released at the end of one ``simulate`` call and carried into the next."""
    order: Order
    remaining: Decimal | None            # None = value target not yet converted to shares
    waited: int = 0                      # ineligible sessions counted before the first eligible one
    attempted: bool = False              # had its first eligible session
    carry_left: int = 0                  # further sessions a remainder may carry (after the first eligible one)
    last_reason: str = ""
    executions: list[tuple[Decimal, Decimal, date]] = field(default_factory=list)   # (qty, price, session) fills so far
    max_wait_sessions: int | None = None   # per-order lifetime; None -> params.max_wait_sessions
    carry_sessions: int | None = None      # per-order; None -> params.carry_sessions


@dataclass
class ReplayResult:
    fills: list[C.LedgerEvent]
    rejections: list[tuple[Order, str]]
    unknowns: list[str]
    notes: list[str]
    book: BookState
    open: list[OpenOrder] = field(default_factory=list)


@dataclass
class _Live(OpenOrder):
    done: bool = False


def _d(x: Any) -> Decimal | None:
    if x is None or (isinstance(x, float) and x != x):
        return None
    return x if isinstance(x, Decimal) else Decimal(str(x))


def simulate(orders: Sequence[Order], bars: pd.DataFrame, rulebook: RuleBook, book: BookState,
             params: ReplayParams = ReplayParams(), carried: Sequence[OpenOrder] = ()) -> ReplayResult:
    book = book.copy()
    fills: list[C.LedgerEvent] = []
    rejections: list[tuple[Order, str]] = []
    unknowns: list[str] = []
    notes: list[str] = []
    rec_at = params.recorded_at or utcnow()

    def unk(msg: str) -> None:
        if msg not in unknowns:
            unknowns.append(msg)

    rows: dict[tuple[str, date], dict[str, Any]] = {}
    by_sec: dict[str, list[date]] = {}
    for r in bars.to_dict("records"):
        s = r["session"].date() if isinstance(r["session"], (pd.Timestamp, datetime)) else r["session"]
        rows[(r["security_id"], s)] = r
        by_sec.setdefault(r["security_id"], []).append(s)
    for v in by_sec.values():
        v.sort()
    calendar = sorted({s for (_, s) in rows if params.process_from is None or s >= params.process_from})
    live = [_Live(**{**{f.name: getattr(c, f.name) for f in fields(OpenOrder)}, "executions": list(c.executions)})
            for c in carried]                                  # the caller's states are copied, never mutated
    live += [_Live(o, o.quantity) for o in orders]

    def ctx_of(o: Order) -> TradeContext:
        return params.context_for(o.security_id) if params.context_for is not None else params.context

    def order_costs(o: Order, prior: list[tuple[Decimal, Decimal, date]], q: Decimal, price: Decimal, s: date) -> OrderCostBreakdown:
        fees = params.cost_model if params.cost_model is not None else rulebook
        oc = fees.order_costs(o.side, [*prior, (q, price, s)], ctx_of(o), strict=params.strict,
                              required=params.required_cost_rules)
        placed = [x for x in oc.lines if x.kind == "placement"]
        if placed:
            raise UnknownRule(placed[0].rule_type, s, f"{placed[0].rule_id} charges at placement with a refund policy; "
                              "not bookable fill-by-fill in replay")
        return oc

    def ineligible(o: Order, s: date) -> str | None:
        bar = rows.get((o.security_id, s))
        if bar is None:
            return f"no bar for {o.security_id} on {s} (suspended or missing)"
        vol = _d(bar.get("volume"))
        if vol is None or vol <= 0:
            return f"zero/missing volume for {o.security_id} on {s}"
        if _d(bar.get(params.price_basis)) is None:
            return f"missing {params.price_basis} price for {o.security_id} on {s}"
        hi, lo, cl = _d(bar.get("high")), _d(bar.get("low")), _d(bar.get("close"))
        if hi is not None and hi == lo:
            prev = [d for d in by_sec[o.security_id] if d < s]
            try:
                rule = rulebook.get(C.RuleType.PRICE_LIMIT, s, ctx_of(o))
            except UnknownRule as e:
                unk(f"{e}: cannot test limit-lock of {o.security_id} on {s} (high == low)")
                return None
            pc = _d(rows[(o.security_id, prev[-1])].get("close")) if prev else None
            if pc is None or cl is None:
                unk(f"no previous close for {o.security_id} before {s}: limit-lock untested")
                return None
            tol = ZERO
            try:
                tol = rulebook.tick(pc, s, ctx_of(o))
            except UnknownRule:
                unk(f"unknown rule: TICK_SIZE on {s}: limit-lock test uses the exact limit")
            up, down = Decimal(str(rule.value.get("up"))), Decimal(str(rule.value.get("down")))
            if cl >= pc * (1 + up) - tol or cl <= pc * (1 - down) + tol:
                return f"limit-locked {o.security_id} on {s} (high == low at price limit)"
        return None

    def fit(o: Order, prior: list[tuple[Decimal, Decimal, date]], qmax: Decimal, price: Decimal, s: date,
            budget: Decimal) -> Decimal:
        """Largest lot multiple <= qmax whose notional + this fill's incremental fee attribution fits ``budget``."""
        lot = rulebook.lot(s, ctx_of(o))
        if budget <= 0:
            return ZERO

        def cost(n: int) -> Decimal:              # this fill's notional + its incremental fee attribution
            return n * lot * price + order_costs(o, prior, n * lot, price, s).executions[-1].total
        lo, hi = 0, int(qmax / lot)
        if hi <= 0:
            return ZERO
        if cost(hi) <= budget:
            return hi * lot
        while lo < hi - 1:  # invariant: cost(lo) <= budget < cost(hi)
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if cost(mid) <= budget else (lo, mid)
        return lo * lot

    def finish(st: _Live, reason: str) -> None:
        st.done = True
        rejections.append((st.order, reason))

    for s in calendar:
        book.advance(s)
        for st in live:
            o = st.order
            if st.done or s <= o.signal_session:
                continue
            if st.attempted:
                if st.carry_left <= 0:
                    finish(st, f"expired remainder {st.remaining}: {st.last_reason}")
                    continue
                st.carry_left -= 1
            why = ineligible(o, s)
            if why:
                notes.append(f"{o.order_id}: skipped {s}: {why}")
                st.last_reason = why
                if not st.attempted:
                    st.waited += 1
                    max_wait = st.max_wait_sessions if st.max_wait_sessions is not None else params.max_wait_sessions
                    if st.waited >= max_wait:
                        finish(st, f"no eligible session within {max_wait} sessions after {o.signal_session}: {why}")
                continue
            first = not st.attempted
            st.attempted = True
            if first:
                st.carry_left = st.carry_sessions if st.carry_sessions is not None else params.carry_sessions
            bar = rows[(o.security_id, s)]
            price = _d(bar[params.price_basis])
            cx = ctx_of(o)
            if params.round_to_tick:
                try:
                    price = rulebook.round_tick(price, s, "up" if o.side == "BUY" else "down", cx)
                except UnknownRule as e:
                    unk(str(e))
                    finish(st, f"unknown rule: {e.rule_type.value}")
                    continue
            if first and st.waited:
                notes.append(f"{o.order_id}: queued {st.waited} session(s) before first fill on {s}")
            prior = [] if params.carry_is_new_order else st.executions
            try:
                lot = rulebook.lot(s, cx)
                cap = params.participation_cap if params.participation_cap is not None else rulebook.participation_cap(s, cx)
                if st.remaining is None:
                    if params.fee_inclusive_targets and o.side == "BUY":
                        st.remaining = fit(o, prior, o.target_value / price, price, s, o.target_value)
                        if st.remaining <= 0:
                            finish(st, f"target value {o.target_value} below one lot incl. fees ({lot} at {price})")
                            continue
                    else:
                        st.remaining = rulebook.round_lot(o.target_value / price, s, cx)
                        if st.remaining <= 0:
                            finish(st, f"target value {o.target_value} below one lot ({lot}) at {price}")
                            continue
                if o.side == "SELL":
                    held = book.shares.get(o.security_id, ZERO)
                    if st.remaining > held:
                        notes.append(f"{o.order_id}: sell clipped from {st.remaining} to held {held} (no shorting)")
                        st.remaining = held
                    if held <= 0:
                        finish(st, f"no {o.security_id} shares held (no shorting)")
                        continue
                cap_qty = rulebook.round_lot(cap * _d(bar["volume"]), s, cx)
                q = min(st.remaining, cap_qty)
                reason = f"participation cap {cap} x volume {_d(bar['volume'])} = {cap_qty} on {s}" if q < st.remaining else ""
                if o.side == "BUY" and q > 0:
                    qa = fit(o, prior, q, price, s, book.available_cash)
                    if qa < q:
                        reason = f"available cash {book.available_cash} on {s} limits buy to {qa}"
                        q = qa
                oc = order_costs(o, prior, q, price, s) if q > 0 else None
            except UnknownRule as e:
                unk(str(e))
                finish(st, f"unknown rule: {e.rule_type.value}")
                continue
            if oc is not None:
                costs = oc.executions[-1]
                for u in oc.unknown:
                    unk(f"unknown rule: {u} on {s}: costed at zero (non-strict)")
                sd, why_sd = book.settlement.settlement_date(s)
                if sd is None:
                    unk(f"SETTLEMENT_UNKNOWN for fill of {o.order_id} on {s}: {why_sd}")
                ev = C.LedgerEvent(
                    event_id=f"paper:{params.account_id}:{o.order_id}:{s.isoformat()}", lane=C.Lane.PAPER,
                    account_id=params.account_id, event_type=C.LedgerEventType.BUY_FILL if o.side == "BUY" else C.LedgerEventType.SELL_FILL,
                    event_date=s, recorded_at=rec_at, security_id=o.security_id, quantity=q, price=price, fees=costs.total,
                    settlement_date=sd, reference_id=o.order_id, origin=params.origin, entered_by="system:replay",
                    note=(f"simulated {params.price_basis} fill; commission={costs.commission} exchange_fee={costs.exchange_fee} "
                          f"tax={costs.tax}; order execution #{costs.index + 1} (order-level fees attributed incrementally); "
                          f"rules={','.join(oc.rule_ids)}"))
                book.apply(ev)
                fills.append(ev)
                st.executions = [*prior, (q, price, s)]
                st.remaining -= q
            if st.remaining <= 0:
                st.done = True
                continue
            st.last_reason = reason or f"nothing filled on {s}"
            if st.carry_left <= 0:
                finish(st, f"expired remainder {st.remaining}: {st.last_reason}")
    last = calendar[-1] if calendar else None
    open_orders: list[OpenOrder] = []
    for st in live:
        if st.done:
            continue
        if params.release_open_at_end:      # the caller resumes it; lifetimes are fixed now, against these params
            open_orders.append(OpenOrder(
                st.order, st.remaining, st.waited, st.attempted, st.carry_left, st.last_reason, list(st.executions),
                st.max_wait_sessions if st.max_wait_sessions is not None else params.max_wait_sessions,
                st.carry_sessions if st.carry_sessions is not None else params.carry_sessions))
            continue
        rem = st.remaining if st.remaining is not None else st.order.target_value
        finish(st, f"no eligible session in data after {st.order.signal_session} (data ends {last}); "
                   f"unfilled {rem}" + (f": {st.last_reason}" if st.last_reason else ""))
    return ReplayResult(fills, rejections, unknowns, notes, book, open_orders)


__all__ = ["OpenOrder", "Order", "ReplayParams", "ReplayResult", "simulate"]
