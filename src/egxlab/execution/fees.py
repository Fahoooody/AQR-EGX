"""Fee profiles: the one place research, replay, sizing and daily reports get modeled order fees from.

``Settings.cost_profile`` (default ``owner-flat-egp2``) names a profile in ``config/fee_profiles.json``:

* ``flat_per_order`` (:class:`FlatOrderFee`): a fixed amount per executed order ID, buy or sell. Charged once
  per order however many partial fills it has (the whole charge is attributed to the first execution); an
  order with no execution costs 0; a replacement order with a new ID is a new order. Every other fee is an
  explicit modeling exclusion, never evidence of a zero charge. Status ``OWNER_MODEL``: provenance is the
  owner's instruction, not a VERIFIED tariff, so no rule evidence is required or fabricated.
* ``rule_schedule`` (:class:`RuleScheduleFee`): the RuleBook fee schedule, with the profile's mandatory
  obligations passed as ``required`` (a missing mandatory component blocks in strict mode) and the context
  attributes it needs (e.g. broker, plan) checked before any rule lookup.

Both return the RuleBook's :class:`OrderCostBreakdown` / :class:`CostBreakdown`, so callers book them the same
way. Profiles change modeled fees only: spread, slippage, liquidity, partial fills, settlement and corporate
actions stay in the execution simulation, and fees already entered in the ACTUAL ledger are never rewritten.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Literal, Protocol, Sequence

from egxlab import contracts as C
from egxlab.config import ROOT
from egxlab.execution.rules import (COST_RULES, LAB_SCOPE, ZERO, CostBreakdown, CostLine, D, Execution, ExecutionCost,
                                    OrderCostBreakdown, RuleBook, TradeContext, UnknownRule)

PROFILES_PATH = ROOT / "config" / "fee_profiles.json"
DEFAULT_PROFILE = "owner-flat-egp2"
OWNER_MODEL = "OWNER_MODEL"
RESULT_BASIS = "after modeled fees"
FEE_KEYS = ("rate", "buy_rate", "sell_rate", "fixed", "min", "max")


class CostProfileError(ValueError):
    """Unknown or malformed fee profile (a configuration error, never silently defaulted)."""


@dataclass(frozen=True)
class FeeProfile:
    profile_id: str
    kind: Literal["flat_per_order", "rule_schedule"]
    status: str
    label: str
    result_basis: str = RESULT_BASIS
    currency: str | None = None
    fixed_per_order: Decimal | None = None
    required: tuple[str, ...] = ()
    requires_context: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    provenance: str = ""

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "FeeProfile":
        kind = d.get("kind")
        if kind not in ("flat_per_order", "rule_schedule"):
            raise CostProfileError(f"fee profile {d.get('profile_id')!r}: unknown kind {kind!r}")
        p = cls(profile_id=str(d["profile_id"]), kind=kind, status=str(d["status"]), label=str(d["label"]),
                result_basis=str(d.get("result_basis", RESULT_BASIS)), currency=d.get("currency"),
                fixed_per_order=None if d.get("fixed_per_order") is None else Decimal(str(d["fixed_per_order"])),
                required=tuple(d.get("required", ())), requires_context=tuple(d.get("requires_context", ())),
                excluded=tuple(d.get("excluded", ())), provenance=str(d.get("provenance", "")))
        if kind == "flat_per_order":
            if p.fixed_per_order is None or p.fixed_per_order < 0 or not p.currency:
                raise CostProfileError(f"fee profile {p.profile_id}: flat_per_order needs currency and fixed_per_order >= 0")
            if p.status == C.Verification.VERIFIED.value:
                raise CostProfileError(f"fee profile {p.profile_id}: an owner model is never a VERIFIED tariff")
        bad = [k for k in p.requires_context if k not in ("market", "segment", "instrument", "currency", "broker", "plan")]
        if bad:
            raise CostProfileError(f"fee profile {p.profile_id}: unknown context attribute(s) {bad}")
        return p

    def describe(self) -> dict[str, Any]:
        """What the report shows about the fee model."""
        return {"profile_id": self.profile_id, "kind": self.kind, "status": self.status, "label": self.label,
                "result_basis": self.result_basis, "currency": self.currency,
                "fixed_per_order": None if self.fixed_per_order is None else str(self.fixed_per_order),
                "required": list(self.required), "excluded": list(self.excluded), "provenance": self.provenance}


@lru_cache(maxsize=8)
def _load(path: str) -> dict[str, FeeProfile]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    out: dict[str, FeeProfile] = {}
    for d in raw.get("profiles", []):
        p = FeeProfile.from_dict(d)
        if p.profile_id in out:
            raise CostProfileError(f"duplicate fee profile {p.profile_id}")
        out[p.profile_id] = p
    return out


def load_profiles(path: str | Path | None = None) -> dict[str, FeeProfile]:
    return dict(_load(str(path or PROFILES_PATH)))


def get_profile(profile_id: str | None = None, path: str | Path | None = None) -> FeeProfile:
    pid = profile_id or DEFAULT_PROFILE
    profiles = load_profiles(path)
    if pid not in profiles:
        raise CostProfileError(f"unknown fee profile {pid!r} (known: {', '.join(sorted(profiles))})")
    return profiles[pid]


class CostModel(Protocol):
    profile: FeeProfile

    def order_costs(self, side: Literal["BUY", "SELL"], executions: Sequence[Execution], ctx: TradeContext | None = None, *,
                    strict: bool = True, required: Iterable[C.RuleType | str] | None = None,
                    placed_on: date | None = None, intended_notional: Decimal | None = None,
                    closed: bool = False) -> OrderCostBreakdown: ...

    def costs(self, side: Literal["BUY", "SELL"], quantity: Decimal, price: Decimal, on_date: date,
              ctx: TradeContext | None = None, *, strict: bool = True,
              required: Iterable[C.RuleType | str] | None = None) -> CostBreakdown: ...

    def scaled(self, multiplier: float) -> "CostModel": ...


def _executions(side: str, executions: Sequence[Execution]) -> list[tuple[Decimal, Decimal, date]]:
    if side not in ("BUY", "SELL"):
        raise ValueError("side must be BUY or SELL")
    ex = [(D(q), D(p), s) for q, p, s in executions]
    if any(q <= 0 or p < 0 for q, p, _ in ex):
        raise ValueError("execution quantity must be positive and price non-negative")
    return ex


@dataclass(frozen=True)
class FlatOrderFee:
    """``profile.fixed_per_order`` per executed order ID; ``required`` is ignored (other fees are excluded by profile)."""

    profile: FeeProfile
    multiplier: Decimal = Decimal(1)

    @property
    def rule_id(self) -> str:
        return f"fee_profile:{self.profile.profile_id}" + ("" if self.multiplier == 1 else f"*x{self.multiplier}")

    @property
    def component(self) -> str:
        return f"{C.RuleType.COMMISSION.value}:flat_per_order"

    def order_costs(self, side, executions, ctx=None, *, strict=True, required=None, placed_on=None,
                    intended_notional=None, closed=False) -> OrderCostBreakdown:
        ex = _executions(side, executions)
        when = placed_on or (ex[0][2] if ex else date.min)
        ccy = (ctx or LAB_SCOPE).currency
        unknown: tuple[str, ...] = ()
        fee = (self.profile.fixed_per_order or ZERO) * self.multiplier
        if ccy is not None and ccy != self.profile.currency:
            err = UnknownRule(C.RuleType.COMMISSION, when, f"fee profile {self.profile.profile_id} is "
                              f"{self.profile.currency}-denominated; trade currency {ccy}")
            if strict:
                raise err
            unknown, fee = (self.component,), ZERO
        notionals = [q * p for q, p, _ in ex]
        lines: list[CostLine] = []
        execs: list[ExecutionCost] = []
        for k, (q, p, s) in enumerate(ex):     # the whole charge sits on the first execution; later fills add 0
            a = CostLine(self.component, C.RuleType.COMMISSION, self.rule_id, "order", "attribution", fee if k == 0 else ZERO, k)
            execs.append(ExecutionCost(k, q, p, s, notionals[k], (a,)))
        if ex:                                  # no execution, no fee
            lines.append(CostLine(self.component, C.RuleType.COMMISSION, self.rule_id, "order", "charge", fee))
        return OrderCostBreakdown(side, tuple(execs), tuple(lines), (self.rule_id,) if ex else (), unknown,
                                  None if intended_notional is None else D(intended_notional))

    def costs(self, side, quantity, price, on_date, ctx=None, *, strict=True, required=None) -> CostBreakdown:
        ex = [(D(quantity), D(price), on_date)] if quantity > 0 else []
        oc = self.order_costs(side, ex, ctx, strict=strict, placed_on=on_date)
        return CostBreakdown(side, D(quantity), D(price), D(quantity) * D(price), oc.total, ZERO, ZERO,
                             oc.rule_ids, oc.unknown, oc.lines)

    def scaled(self, multiplier: float) -> "FlatOrderFee":
        return replace(self, multiplier=self.multiplier * Decimal(str(multiplier)))


def scale_rulebook_fees(rb: RuleBook, multiplier: float) -> RuleBook:
    """Copy of ``rb`` with every money/rate term of COMMISSION / EXCHANGE_FEE / TAX multiplied (cost stress);
    fee level and refund policy unchanged. Stored rule versions are untouched; a local simulation assumption."""
    m = Decimal(str(multiplier))
    out = []
    for r in rb.rules:
        if r.rule_type in COST_RULES:
            v = dict(r.value)
            for k in FEE_KEYS:
                if k in v and v[k] is not None:
                    v[k] = str(Decimal(str(v[k])) * m)
            r = r.model_copy(update={"value": v, "rule_id": f"{r.rule_id}*x{multiplier}"})
        out.append(r)
    return RuleBook(out, allow_origins=rb.allow_origins)


@dataclass(frozen=True)
class RuleScheduleFee:
    """RuleBook fees with the profile's mandatory obligations; a caller's ``required`` adds to them."""

    profile: FeeProfile
    rulebook: RuleBook
    extra_required: tuple[C.RuleType | str, ...] = field(default=())

    def _required(self, required: Iterable[C.RuleType | str] | None) -> tuple[C.RuleType | str, ...]:
        base: tuple[C.RuleType | str, ...] = self.profile.required or COST_RULES
        return tuple(dict.fromkeys([*base, *self.extra_required, *(required or ())]))

    def _check_context(self, ctx: TradeContext | None, when: date) -> None:
        c = ctx or LAB_SCOPE
        missing = [k for k in self.profile.requires_context if c.value(k) is None]
        if missing:
            raise UnknownRule(C.RuleType.COMMISSION, when, f"fee profile {self.profile.profile_id} needs "
                              f"{', '.join(missing)} from owner settings; context {c.describe()}")

    def order_costs(self, side, executions, ctx=None, *, strict=True, required=None, placed_on=None,
                    intended_notional=None, closed=False) -> OrderCostBreakdown:
        self._check_context(ctx, placed_on or (executions[0][2] if executions else date.min))
        return self.rulebook.order_costs(side, executions, ctx, strict=strict, required=self._required(required),
                                         placed_on=placed_on, intended_notional=intended_notional, closed=closed)

    def costs(self, side, quantity, price, on_date, ctx=None, *, strict=True, required=None) -> CostBreakdown:
        self._check_context(ctx, on_date)
        return self.rulebook.costs(side, quantity, price, on_date, ctx, strict=strict, required=self._required(required))

    def scaled(self, multiplier: float) -> "RuleScheduleFee":
        return replace(self, rulebook=scale_rulebook_fees(self.rulebook, multiplier))


def cost_model(profile: FeeProfile | str | None, rulebook: RuleBook) -> CostModel:
    p = profile if isinstance(profile, FeeProfile) else get_profile(profile)
    if p.kind == "flat_per_order":
        return FlatOrderFee(p)
    return RuleScheduleFee(p, rulebook)


def cost_model_for(settings: Any, rulebook: RuleBook) -> CostModel:
    """The configured profile (``settings.cost_profile``; default ``owner-flat-egp2``)."""
    return cost_model(getattr(settings, "cost_profile", None) or DEFAULT_PROFILE, rulebook)


def round_trip(model: CostModel, quantity: Decimal, price: Decimal, on_date: date, ctx: TradeContext | None = None
               ) -> tuple[Decimal, Decimal]:
    """(fees, notional) of buying then selling ``quantity`` at ``price`` as two single-execution orders."""
    q, p = D(quantity), D(price)
    fees = model.costs("BUY", q, p, on_date, ctx).total + model.costs("SELL", q, p, on_date, ctx).total
    return fees, q * p


__all__ = ["CostModel", "CostProfileError", "DEFAULT_PROFILE", "FeeProfile", "FlatOrderFee", "OWNER_MODEL", "RESULT_BASIS",
           "RuleScheduleFee", "cost_model", "cost_model_for", "get_profile", "load_profiles", "round_trip",
           "scale_rulebook_fees"]
