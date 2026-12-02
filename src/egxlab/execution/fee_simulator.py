"""Statutory + broker fee SIMULATOR (T-146 B11): what an investing pattern costs under the owner-supplied EGX charges.

Every number here is a labelled OWNER_SUPPLIED scenario (``config/egx_statutory_fees.json``, source "owner prompt
2026-12-02"), not a VERIFIED tariff, and it never touches the ledger fee model ``owner-flat-egp2``
(``fees.DEFAULT_PROFILE``) or any ledger row. A broker whose commission is UNKNOWN is refused unless the caller supplies
a rate: no commission is ever invented. Money is ``Decimal``; shares are whole (floor).

Modes: ``lump_sum`` (buy once, sell at the end), ``dca`` (buy ``amount`` every ``dca_every`` sessions, sell all at the
end), ``cycling`` (``trips_per_month`` round trips a month, held T0 same day or T1 overnight) and ``drag`` (annualised
fee drag in bps for a stated turnover). Per-order fee = EGX + MCDR + FRA + risk insurance + stamp duty (+ commission),
each with its cap and minimum applied to that order.
"""
from __future__ import annotations

import json
from decimal import ROUND_FLOOR, Decimal
from functools import lru_cache
from math import ceil
from typing import Any, Sequence

from egxlab.config import ROOT
from egxlab.execution.fees import DEFAULT_PROFILE
from egxlab.execution.rules import ZERO, D

PATH = ROOT / "config" / "egx_statutory_fees.json"
LABEL = "OWNER_SUPPLIED scenario (owner prompt 2026-12-02); not a verified tariff"
SESSIONS_PER_MONTH = 21          # shortcut: a flat 21-session month and 5-session week, not the EGX calendar
MODES = ("lump_sum", "dca", "cycling", "drag")


class FeeSimulationRefused(ValueError):
    """The simulation cannot answer with the inputs given (unknown commission, no whole share, ...)."""


@lru_cache(maxsize=1)
def config() -> dict[str, Any]:
    return json.loads(PATH.read_text(encoding="utf-8"))


def brokers() -> tuple[str, ...]:
    return tuple(config()["brokers"])


def _capped(value: Decimal, rate: Decimal, lo: Decimal | None, hi: Decimal | None) -> Decimal:
    fee = value * rate
    if lo is not None:
        fee = max(fee, lo)
    if hi is not None:
        fee = min(fee, hi)
    return fee


def resolve_commission(broker: str, commission_rate: Decimal | None) -> tuple[str, Decimal]:
    """``("rate", fraction)`` per order, or ``("plan", EGP per 30 days)``; refuses an UNKNOWN commission."""
    if broker not in config()["brokers"]:
        raise FeeSimulationRefused(f"unknown broker {broker!r}; presets: {', '.join(brokers())}")
    if commission_rate is not None:
        if not (ZERO <= commission_rate < 1):
            raise FeeSimulationRefused("commission_rate must be a fraction in [0, 1)")
        return "rate", commission_rate
    plan = config()["brokers"][broker].get("plan")
    if plan:
        return "plan", D(plan["fee_per_30_days"])
    raise FeeSimulationRefused(f"the {broker} commission is UNKNOWN: pass commission_rate; none is invented")


def order_fee(value: Decimal, hold: str, commission: tuple[str, Decimal] = ("plan", ZERO),
              commission_min: Decimal = ZERO) -> dict[str, Decimal]:
    """Per-order fee breakdown for one executed side of ``value`` (EGP). ``hold``: ``T0`` or ``T1``."""
    if hold not in ("T0", "T1"):
        raise FeeSimulationRefused("hold must be T0 or T1")
    cfg = config()
    out = {c["id"]: _capped(value, D(c["rate"]), None if c["min_per_order"] is None else D(c["min_per_order"]),
                            None if c["max_per_order"] is None else D(c["max_per_order"]))
           for c in cfg["components"]}
    out[cfg["stamp_duty"]["id"]] = value * D(cfg["stamp_duty"][hold])
    if commission[0] == "rate":
        out["COMMISSION"] = max(value * commission[1], commission_min)
    out["TOTAL"] = sum(out.values(), ZERO)
    return out


def path_from_returns(start_price: Decimal, returns: Sequence[float]) -> list[Decimal]:
    """A price path compounded from research returns (e.g. the lakehouse ``ret`` column), in Decimal."""
    path = [D(start_price)]
    for r in returns:
        path.append(path[-1] * (1 + D(r)))
    return path


def _shares(amount: Decimal, price: Decimal) -> int:
    n = int((amount / price).to_integral_value(rounding=ROUND_FLOOR))
    if n < 1:
        raise FeeSimulationRefused(f"amount {amount} buys no whole share at price {price}")
    return n


def simulate(mode: str, *, prices: Sequence[Decimal], amount: Decimal, broker: str,
             commission_rate: Decimal | None = None, commission_min: Decimal = ZERO, dca_every: int = 5,
             trips_per_month: int = 4, hold: str = "T1", turnover: Decimal = Decimal(2),
             portfolio_value: Decimal | None = None) -> dict[str, Any]:
    """Run one mode; returns the per-order breakdown, totals and drag. ``prices``: one price per session."""
    if mode not in MODES:
        raise FeeSimulationRefused(f"mode must be one of {MODES}")
    comm = resolve_commission(broker, commission_rate)
    prices = [D(p) for p in prices]
    amount = D(amount)
    if amount <= 0 or not prices or any(p <= 0 for p in prices):
        raise FeeSimulationRefused("amount and prices must be positive and non-empty")
    n = len(prices)
    head = {"label": LABEL, "mode": mode, "broker": broker, "ledger_fee_model": DEFAULT_PROFILE,
            "ledger_fee_model_changed": False, "commission_basis": comm[0] if comm[0] == "plan" else f"rate {comm[1]}"}
    if mode == "drag":
        value = D(portfolio_value if portfolio_value is not None else amount)
        side = order_fee(amount, hold, comm, commission_min)["TOTAL"]
        traded = D(turnover) * value
        plan = comm[1] * Decimal(365) / 30 if comm[0] == "plan" else ZERO
        fees = traded * side / amount + plan
        return {**head, "per_side_fee": side, "per_side_bps": side / amount * 10000, "annual_traded_value": traded,
                "annual_plan_fee": plan, "annual_fees": fees, "drag_bps": fees / value * 10000}
    # (session, side, price, shares, hold) legs
    legs: list[tuple[int, str, Decimal, int, str]] = []
    if mode == "lump_sum":
        h = "T1" if n > 1 else "T0"
        sh = _shares(amount, prices[0])
        legs = [(0, "BUY", prices[0], sh, h), (n - 1, "SELL", prices[-1], sh, h)]
    elif mode == "dca":
        if dca_every < 1:
            raise FeeSimulationRefused("dca_every must be at least 1 session")
        held = 0
        for i in range(0, n, dca_every):
            sh = _shares(amount, prices[i])
            held += sh
            legs.append((i, "BUY", prices[i], sh, "T1"))
        # shortcut: all DCA legs carry T1 stamp duty, even a buy on the final session sold the same day
        legs.append((n - 1, "SELL", prices[-1], held, "T1"))
    else:
        months = n // SESSIONS_PER_MONTH
        if months < 1 or trips_per_month < 1:
            raise FeeSimulationRefused(f"cycling needs at least {SESSIONS_PER_MONTH} sessions and 1 trip per month")
        trips = trips_per_month * months
        last = n - 2 if hold == "T1" and n > 1 else n - 1
        for j in range(trips):
            i = j * last // max(trips - 1, 1) if trips > 1 else 0
            j_sell = i + 1 if hold == "T1" else i
            sh = _shares(amount, prices[i])
            legs += [(i, "BUY", prices[i], sh, hold), (j_sell, "SELL", prices[j_sell], sh, hold)]
    orders = []
    for s, side, px, sh, h in legs:
        v = px * sh
        orders.append({"session": s, "side": side, "shares": sh, "price": px, "value": v, "hold": h,
                       **order_fee(v, h, comm, commission_min)})
    statutory = sum((o["TOTAL"] - o.get("COMMISSION", ZERO) for o in orders), ZERO)
    commission = sum((o.get("COMMISSION", ZERO) for o in orders), ZERO)
    plan = comm[1] * ceil(ceil(n * 7 / 5) / 30) if comm[0] == "plan" else ZERO
    buys = sum((o["value"] for o in orders if o["side"] == "BUY"), ZERO)
    sells = sum((o["value"] for o in orders if o["side"] == "SELL"), ZERO)
    total = statutory + commission + plan
    return {**head, "orders": orders, "n_orders": len(orders), "statutory_fees": statutory,
            "commission_fees": commission, "plan_fees": plan, "total_fees": total, "invested": buys,
            "gross_pnl": sells - buys, "net_pnl": sells - buys - total, "fees_pct_of_invested": total / buys * 100}


__all__ = ["FeeSimulationRefused", "MODES", "brokers", "config", "order_fee", "path_from_returns",
           "resolve_commission", "simulate"]
