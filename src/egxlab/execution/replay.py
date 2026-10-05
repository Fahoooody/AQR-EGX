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
* Costs come from the RuleBook. In strict mode an unknown required cost rule (or lot / cap)
  rejects the order with ``"unknown rule: <TYPE>"``; nothing fills at zero cost silently.
* Daily OHLCV cannot prove an intraday fill at the open/close; these are modelled fills.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Sequence

import pandas as pd

from egxlab import contracts as C
from egxlab.contracts import utcnow
from egxlab.execution.rules import COST_RULES, RuleBook, UnknownRule
from egxlab.ledger.book import BookState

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
    required_cost_rules: tuple[C.RuleType, ...] = COST_RULES
    origin: C.Origin = C.Origin.DEMO
    recorded_at: datetime | None = None


@dataclass
class ReplayResult:
    fills: list[C.LedgerEvent]
    rejections: list[tuple[Order, str]]
    unknowns: list[str]
    notes: list[str]
    book: BookState


@dataclass
class _Live:
    order: Order
    remaining: Decimal | None
    waited: int = 0
    attempted: bool = False
    carry_left: int = 0
    last_reason: str = ""
    done: bool = False


def _d(x: Any) -> Decimal | None:
    if x is None or (isinstance(x, float) and x != x):
        return None
    return x if isinstance(x, Decimal) else Decimal(str(x))


def simulate(orders: Sequence[Order], bars: pd.DataFrame, rulebook: RuleBook, book: BookState,
             params: ReplayParams = ReplayParams()) -> ReplayResult:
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
    calendar = sorted({s for (_, s) in rows})
    live = [_Live(o, o.quantity) for o in orders]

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
                rule = rulebook.get(C.RuleType.PRICE_LIMIT, s)
            except UnknownRule as e:
                unk(f"{e}: cannot test limit-lock of {o.security_id} on {s} (high == low)")
                return None
            pc = _d(rows[(o.security_id, prev[-1])].get("close")) if prev else None
            if pc is None or cl is None:
                unk(f"no previous close for {o.security_id} before {s}: limit-lock untested")
                return None
            tol = ZERO
            try:
                tol = rulebook.tick(pc, s)
            except UnknownRule:
                unk(f"unknown rule: TICK_SIZE on {s}: limit-lock test uses the exact limit")
            up, down = Decimal(str(rule.value.get("up"))), Decimal(str(rule.value.get("down")))
            if cl >= pc * (1 + up) - tol or cl <= pc * (1 - down) + tol:
                return f"limit-locked {o.security_id} on {s} (high == low at price limit)"
        return None

    def affordable(qmax: Decimal, price: Decimal, s: date) -> Decimal:
        lot, avail = rulebook.lot(s), book.available_cash
        if avail <= 0:
            return ZERO
        cost = lambda n: rulebook.costs("BUY", n * lot, price, s, strict=params.strict,  # noqa: E731
                                        required=params.required_cost_rules).cash_out
        lo, hi = 0, int(qmax / lot)
        if cost(hi) <= avail:
            return hi * lot
        while lo < hi - 1:  # invariant: cost(lo) <= avail < cost(hi)
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if cost(mid) <= avail else (lo, mid)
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
                    if st.waited >= params.max_wait_sessions:
                        finish(st, f"no eligible session within {params.max_wait_sessions} sessions after {o.signal_session}: {why}")
                continue
            first = not st.attempted
            st.attempted = True
            if first:
                st.carry_left = params.carry_sessions
            bar = rows[(o.security_id, s)]
            price = _d(bar[params.price_basis])
            try:
                lot = rulebook.lot(s)
                cap = params.participation_cap if params.participation_cap is not None else rulebook.participation_cap(s)
                if st.remaining is None:
                    st.remaining = rulebook.round_lot(o.target_value / price, s)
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
                cap_qty = rulebook.round_lot(cap * _d(bar["volume"]), s)
                q = min(st.remaining, cap_qty)
                reason = f"participation cap {cap} x volume {_d(bar['volume'])} = {cap_qty} on {s}" if q < st.remaining else ""
                if o.side == "BUY" and q > 0:
                    qa = affordable(q, price, s)
                    if qa < q:
                        reason = f"available cash {book.available_cash} on {s} limits buy to {qa}"
                        q = qa
                costs = rulebook.costs(o.side, q, price, s, strict=params.strict, required=params.required_cost_rules) if q > 0 else None
            except UnknownRule as e:
                unk(str(e))
                finish(st, f"unknown rule: {e.rule_type.value}")
                continue
            if costs is not None:
                for u in costs.unknown:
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
                          f"tax={costs.tax}; rules={','.join(costs.rule_ids)}"))
                book.apply(ev)
                fills.append(ev)
                st.remaining -= q
            if st.remaining <= 0:
                st.done = True
                continue
            st.last_reason = reason or f"nothing filled on {s}"
            if st.carry_left <= 0:
                finish(st, f"expired remainder {st.remaining}: {st.last_reason}")
    last = calendar[-1] if calendar else None
    for st in live:
        if not st.done:
            rem = st.remaining if st.remaining is not None else st.order.target_value
            finish(st, f"no eligible session in data after {st.order.signal_session} (data ends {last}); "
                       f"unfilled {rem}" + (f": {st.last_reason}" if st.last_reason else ""))
    return ReplayResult(fills, rejections, unknowns, notes, book)


__all__ = ["Order", "ReplayParams", "ReplayResult", "simulate"]
