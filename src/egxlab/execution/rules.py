"""Versioned market/broker rules for simulation. Unknown rules block; nothing is invented.

Rule value conventions (``MarketRuleVersion.value``):

* SETTLEMENT_LAG_SESSIONS: ``{"sessions": 2}``  (trade session + N sessions of the calendar)
* COMMISSION / EXCHANGE_FEE: ``{"rate": "0.001", "min": "0", "fixed": "2"}``  (``min``/``fixed`` optional; fee = max(rate*notional + fixed, min))
* TAX: ``{"buy_rate": "0", "sell_rate": "0.001"}``
* TICK_SIZE: ``{"bands": [[upper_price_or_null, tick], ...]}`` (price <= upper uses tick)
* LOT_SIZE: ``{"lot": 1}``;  PRICE_LIMIT: ``{"up": "0.2", "down": "0.2"}``
* MAX_PARTICIPATION: ``{"cap": "0.1"}``  (simulation assumption, not a market rule)

FIXTURE/DEMO rules are only returned when the RuleBook was explicitly built to allow them.
Rules whose verification is REJECTED/SUPERSEDED/QUARANTINED are never used.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Iterable, Literal

from egxlab import contracts as C

PIASTRE = Decimal("0.01")
_EXCLUDED_VERIFICATION = {C.Verification.REJECTED, C.Verification.SUPERSEDED, C.Verification.QUARANTINED}
COST_RULES = (C.RuleType.COMMISSION, C.RuleType.EXCHANGE_FEE, C.RuleType.TAX)


class UnknownRule(LookupError):
    def __init__(self, rule_type: C.RuleType, on_date: date, detail: str = ""):
        self.rule_type, self.on_date, self.detail = rule_type, on_date, detail
        super().__init__(f"unknown rule: {rule_type.value} on {on_date.isoformat()}" + (f" ({detail})" if detail else ""))


class AmbiguousRule(UnknownRule):
    pass


def D(v: object) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v))


def money(v: Decimal) -> Decimal:
    """Declared convention: each cost item is rounded half-up to the piastre."""
    return v.quantize(PIASTRE, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class CostBreakdown:
    side: str
    quantity: Decimal
    price: Decimal
    notional: Decimal
    commission: Decimal
    exchange_fee: Decimal
    tax: Decimal
    rule_ids: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()        # rule types that were unknown (non-strict mode only)

    @property
    def total(self) -> Decimal:
        return self.commission + self.exchange_fee + self.tax

    @property
    def cash_out(self) -> Decimal:       # buy: what leaves cash
        return self.notional + self.total

    @property
    def cash_in(self) -> Decimal:        # sell: what arrives in cash
        return self.notional - self.total


@dataclass
class RuleBook:
    rules: list[C.MarketRuleVersion]
    allow_origins: frozenset[C.Origin] = field(default_factory=lambda: frozenset({C.Origin.REAL}))

    def __post_init__(self) -> None:
        self.allow_origins = frozenset(self.allow_origins)

    # ------------------------------------------------------------------ lookup
    def candidates(self, rule_type: C.RuleType, on_date: date) -> list[C.MarketRuleVersion]:
        return [r for r in self.rules if r.rule_type == rule_type and r.effective_from <= on_date
                and (r.effective_to is None or on_date < r.effective_to)]

    def get(self, rule_type: C.RuleType, on_date: date) -> C.MarketRuleVersion:
        cands = self.candidates(rule_type, on_date)
        usable = [r for r in cands if r.origin in self.allow_origins and r.verification not in _EXCLUDED_VERIFICATION]
        if not usable:
            refused = sorted({r.origin.value for r in cands if r.origin not in self.allow_origins})
            detail = f"{'/'.join(refused)} rule refused (not allowed in this mode)" if refused else (
                "no usable version" if cands else "no version effective on this date")
            raise UnknownRule(rule_type, on_date, detail)
        latest = max(r.effective_from for r in usable)
        top = [r for r in usable if r.effective_from == latest]
        if len(top) > 1:
            raise AmbiguousRule(rule_type, on_date, f"{len(top)} versions effective from {latest}: "
                                + ", ".join(sorted(r.rule_id for r in top)))
        return top[0]

    def has(self, rule_type: C.RuleType, on_date: date) -> bool:
        try:
            self.get(rule_type, on_date)
            return True
        except UnknownRule:
            return False

    def all_of(self, rule_type: C.RuleType) -> list[C.MarketRuleVersion]:
        """All allowed versions of one type (e.g. settlement lags for a SettlementPolicy)."""
        return [r for r in self.rules if r.rule_type == rule_type and r.origin in self.allow_origins
                and r.verification not in _EXCLUDED_VERIFICATION]

    # ----------------------------------------------------------------- helpers
    def tick(self, price: Decimal, on_date: date) -> Decimal:
        bands = self.get(C.RuleType.TICK_SIZE, on_date).value["bands"]
        for upper, tick in sorted(bands, key=lambda b: (b[0] is None, D(b[0]) if b[0] is not None else 0)):
            if upper is None or price <= D(upper):
                return D(tick)
        raise UnknownRule(C.RuleType.TICK_SIZE, on_date, f"no band covers price {price}")

    def round_tick(self, price: Decimal, on_date: date, mode: Literal["nearest", "down", "up"] = "nearest") -> Decimal:
        t = self.tick(price, on_date)
        rnd = {"nearest": ROUND_HALF_UP, "down": ROUND_FLOOR, "up": ROUND_CEILING}[mode]
        return ((price / t).quantize(Decimal(1), rounding=rnd) * t).normalize()

    def lot(self, on_date: date) -> Decimal:
        lot = D(self.get(C.RuleType.LOT_SIZE, on_date).value["lot"])
        if lot <= 0:
            raise UnknownRule(C.RuleType.LOT_SIZE, on_date, "non-positive lot")
        return lot

    def round_lot(self, qty: Decimal, on_date: date) -> Decimal:
        lot = self.lot(on_date)
        return max(Decimal(0), (qty / lot).to_integral_value(rounding=ROUND_FLOOR) * lot)

    def participation_cap(self, on_date: date) -> Decimal:
        return D(self.get(C.RuleType.MAX_PARTICIPATION, on_date).value["cap"])

    def costs(self, side: Literal["BUY", "SELL"], quantity: Decimal, price: Decimal, on_date: date, *,
              strict: bool = True, required: Iterable[C.RuleType] = COST_RULES) -> CostBreakdown:
        """Itemised costs. In strict mode any unknown *required* rule raises ``UnknownRule``;
        otherwise the item is zero and listed in ``unknown`` (never silently)."""
        required = set(required)
        notional = quantity * price
        items: dict[C.RuleType, Decimal] = {}
        ids: list[str] = []
        unknown: list[str] = []
        for rt in COST_RULES:
            try:
                r = self.get(rt, on_date)
            except UnknownRule:
                if strict and rt in required:
                    raise
                unknown.append(rt.value)
                items[rt] = Decimal(0)
                continue
            ids.append(r.rule_id)
            if rt == C.RuleType.TAX:
                rate = D(r.value.get("buy_rate" if side == "BUY" else "sell_rate", "0"))
                items[rt] = money(notional * rate)
            else:
                # rate x notional plus an optional fixed per-order amount (e.g. "EGP 2 + 0.1%"), floored at min
                amt = money(notional * D(r.value.get("rate", "0"))) + money(D(r.value.get("fixed", "0")))
                items[rt] = max(amt, money(D(r.value.get("min", "0")))) if quantity > 0 else Decimal(0)
        return CostBreakdown(side, quantity, price, notional, items[C.RuleType.COMMISSION], items[C.RuleType.EXCHANGE_FEE],
                             items[C.RuleType.TAX], tuple(ids), tuple(unknown))


__all__ = ["RuleBook", "UnknownRule", "AmbiguousRule", "CostBreakdown", "COST_RULES", "money", "PIASTRE"]
