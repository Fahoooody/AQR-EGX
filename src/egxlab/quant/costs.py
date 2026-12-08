"""The cost contract of the quant engines (DR-011): modeled fees from the configured fee profile, and every other
cost as a separate, labelled ASSUMPTION. Nothing here is a verified market term.

* ``fee``: the fee profile's modeled order fee (default ``owner-flat-egp2``: EGP 2 per executed order, OWNER_MODEL).
  Only flat per-order profiles can be applied by a panel simulator; a rule-schedule profile needs the RuleBook replay
  and is refused here rather than approximated.
* ``spread_bps`` (half-spread paid per side), ``slippage_bps`` and ``impact_bps_at_full_volume`` (scaled by the square
  root of participation) are assumptions the user states; their defaults are zero and are shown as such.
* ``borrow_bps_annual`` and ``short_rebate_bps_annual`` exist only for HYPOTHETICAL short research: no verified
  borrowing or short execution exists for EGX in this lab, so a result using them is never executable.
* ``cash_rate_annual`` is the assumed return on idle cash (default zero).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from egxlab.execution.fees import get_profile

COST_VERSION = "quant-costs/1"


class CostRefused(ValueError):
    pass


@dataclass(frozen=True)
class CostAssumptions:
    fee_profile: str = "owner-flat-egp2"
    spread_bps: float = 0.0
    slippage_bps: float = 0.0
    impact_bps_at_full_volume: float = 0.0
    linear_impact_bps: float = 0.0
    cash_reserve_pct: float = 0.0
    min_trade_egp: float = 0.0
    settlement_days: int | None = None
    effective_from: str | None = None
    excluded: tuple[str, ...] = ()
    borrow_bps_annual: float | None = None
    short_rebate_bps_annual: float = 0.0
    cash_rate_annual: float = 0.0

    def __post_init__(self) -> None:
        for k in (
            "spread_bps", "slippage_bps", "impact_bps_at_full_volume",
            "linear_impact_bps", "cash_reserve_pct", "min_trade_egp", "short_rebate_bps_annual",
        ):
            v = getattr(self, k)
            if not math.isfinite(v) or v < 0:
                raise ValueError(f"{k} must be a finite non-negative number")
        if self.cash_reserve_pct >= 100.0:
            raise ValueError("cash_reserve_pct must be below 100")
        if self.settlement_days is not None and (isinstance(self.settlement_days, bool) or self.settlement_days < 0):
            raise ValueError("settlement_days must be a non-negative integer")
        if self.borrow_bps_annual is not None and (not math.isfinite(self.borrow_bps_annual) or self.borrow_bps_annual < 0):
            raise ValueError("borrow_bps_annual must be a finite non-negative number")
        if self.borrow_bps_annual is not None and self.short_rebate_bps_annual > self.borrow_bps_annual:
            raise ValueError("short_rebate_bps_annual must not exceed borrow_bps_annual (a short never earns from "
                             "borrowing in this research)")
        if not math.isfinite(self.cash_rate_annual) or not -0.5 < self.cash_rate_annual < 1:
            raise ValueError("cash_rate_annual must be a plausible annual rate")

    def with_store(self, store: Any) -> "CostAssumptions":
        from dataclasses import replace

        out = replace(self)
        object.__setattr__(out, "_store", store)
        return out

    def _resolve_profile(self, store: Any = None) -> tuple[Any, Any]:
        st = store if store is not None else getattr(self, "_store", None)
        return get_profile(self.fee_profile, store=st), st

    @property
    def fee_per_order(self) -> Decimal:
        p, _ = self._resolve_profile()
        if p.kind != "flat_per_order" or p.fixed_per_order is None:
            raise CostRefused(f"fee profile {self.fee_profile} ({p.kind}) needs the RuleBook replay; a scalar "
                              "per-order fee is not defined")
        return Decimal(str(p.fixed_per_order))

    def supports_quant_panel(self, *, store: Any = None) -> bool:
        p, _ = self._resolve_profile(store)
        return (p.kind == "flat_per_order" and p.fixed_per_order is not None) or p.kind == "scenario"

    def order_fee_terms(self, *, store: Any = None) -> tuple[float, float, float, float, float | None]:
        """Return ``(fixed, buy_rate, sell_rate, min_per_order, max_per_order)`` or raise ``CostRefused``."""
        p, _ = self._resolve_profile(store)
        if p.kind == "flat_per_order" and p.fixed_per_order is not None:
            return (float(p.fixed_per_order), 0.0, 0.0, 0.0, None)
        if p.kind == "scenario":
            fixed = float(p.fixed_per_order or 0)
            buy_r = float(p.buy_rate or 0)
            sell_r = float(p.sell_rate or 0)
            min_f = float(p.min_per_order or 0)
            max_f = float(p.max_per_order) if p.max_per_order is not None else None
            return (fixed, buy_r, sell_r, min_f, max_f)
        raise CostRefused(f"fee profile {self.fee_profile} ({p.kind}) needs the RuleBook replay; a panel simulator "
                          "cannot apply it")

    def order_fee(self, notional: float = 0.0, *, side: str | None = None, store: Any = None) -> float:
        """Commission fee for ONE executed order of unsigned ``notional`` under flat or SCENARIO profiles."""
        n = abs(float(notional))
        if n == 0.0:
            return 0.0
        fixed, buy_r, sell_r, min_f, max_f = self.order_fee_terms(store=store)
        if side == "BUY":
            rate = buy_r
        elif side == "SELL":
            rate = sell_r
        else:
            rate = buy_r if buy_r == sell_r else (buy_r + sell_r) / 2.0
        fee = max(fixed + rate * n, min_f)
        if max_f is not None:
            fee = min(fee, max_f)
        return float(fee)

    def order_fee_fn(self, *, store: Any = None):
        """Pre-resolve profile terms once for repeated order pricing in simulators (fails fast for RuleBook)."""
        fixed, buy_r, sell_r, min_f, max_f = self.order_fee_terms(store=store)

        def _compute(notional: float, side: str | None = None) -> float:
            n = abs(float(notional))
            if n == 0.0:
                return 0.0
            if side == "BUY":
                rate = buy_r
            elif side == "SELL":
                rate = sell_r
            else:
                rate = buy_r if buy_r == sell_r else (buy_r + sell_r) / 2.0
            fee = max(fixed + rate * n, min_f)
            if max_f is not None:
                fee = min(fee, max_f)
            return float(fee)

        return _compute

    def cost_identity(self, *, store: Any = None) -> dict[str, Any]:
        from egxlab.execution.definition import cost_identity as _cost_identity

        p, st = self._resolve_profile(store)
        return {
            "profile_id": p.profile_id,
            "identity": _cost_identity(p.profile_id, store=st),
            "kind": p.kind,
            "status": p.status,
            "version": p.version,
        }

    def order_cost(self, notional: float, participation: float | None = None, *,
                   side: str | None = None) -> dict[str, float]:
        """Cost of ONE executed order of absolute ``notional``: modeled fee + assumed spread, slippage and impact."""
        n = abs(float(notional))
        if n == 0:
            return {"fee": 0.0, "spread": 0.0, "slippage": 0.0, "impact": 0.0, "total": 0.0}
        part = 0.0 if participation is None or not math.isfinite(participation) else max(0.0, participation)
        imp_sqrt = n * self.impact_bps_at_full_volume / 1e4 * math.sqrt(part)
        imp_lin = n * self.linear_impact_bps / 1e4 * part
        c = {"fee": self.order_fee(n, side=side), "spread": n * self.spread_bps / 1e4,
             "slippage": n * self.slippage_bps / 1e4,
             "impact": imp_sqrt + imp_lin}
        c["total"] = sum(c.values())
        return c

    def borrow_cost(self, short_notional: float, days: int) -> float:
        """Hypothetical borrow cost of holding ``short_notional`` for ``days`` calendar days (refused without a stated
        borrow assumption: a short is never assumed free)."""
        if short_notional <= 0:
            return 0.0
        if self.borrow_bps_annual is None:
            raise CostRefused("a short position needs an explicit borrow_bps_annual assumption (hypothetical research)")
        return short_notional * (self.borrow_bps_annual - self.short_rebate_bps_annual) / 1e4 * days / 365.0

    def describe(self) -> dict[str, Any]:
        from egxlab.execution.definition import cost_identity as _cost_identity

        p, st = self._resolve_profile()
        ident = _cost_identity(p.profile_id, store=st)
        return {"version": COST_VERSION, **asdict(self), "cost_identity": ident,
                "fee": {**p.describe(), "profile": p.profile_id},
                "assumptions": {
                    k: "ASSUMPTION (user-stated; not a verified market term)"
                    for k in (
                        "spread_bps", "slippage_bps", "impact_bps_at_full_volume",
                        "linear_impact_bps", "cash_reserve_pct", "min_trade_egp", "cash_rate_annual",
                    )
                },
                "short_terms": ("HYPOTHETICAL: no verified EGX borrowing or short execution; research only"
                                if self.borrow_bps_annual is not None else "not used")}

    @classmethod
    def from_params(cls, p: dict[str, Any], *, store: Any = None) -> "CostAssumptions":
        keys = set(cls.__dataclass_fields__)
        inst = cls(**{k: v for k, v in p.items() if k in keys})
        if store is not None:
            object.__setattr__(inst, "_store", store)
        return inst


__all__ = ["CostAssumptions", "CostRefused", "COST_VERSION"]
