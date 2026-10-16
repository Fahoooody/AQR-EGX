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
    borrow_bps_annual: float | None = None
    short_rebate_bps_annual: float = 0.0
    cash_rate_annual: float = 0.0

    def __post_init__(self) -> None:
        for k in ("spread_bps", "slippage_bps", "impact_bps_at_full_volume", "short_rebate_bps_annual"):
            v = getattr(self, k)
            if not math.isfinite(v) or v < 0:
                raise ValueError(f"{k} must be a finite non-negative number")
        if self.borrow_bps_annual is not None and (not math.isfinite(self.borrow_bps_annual) or self.borrow_bps_annual < 0):
            raise ValueError("borrow_bps_annual must be a finite non-negative number")
        if self.borrow_bps_annual is not None and self.short_rebate_bps_annual > self.borrow_bps_annual:
            raise ValueError("short_rebate_bps_annual must not exceed borrow_bps_annual (a short never earns from "
                             "borrowing in this research)")
        if not math.isfinite(self.cash_rate_annual) or not -0.5 < self.cash_rate_annual < 1:
            raise ValueError("cash_rate_annual must be a plausible annual rate")

    @property
    def fee_per_order(self) -> Decimal:
        p = get_profile(self.fee_profile)
        if p.kind != "flat_per_order" or p.fixed_per_order is None:
            raise CostRefused(f"fee profile {self.fee_profile} ({p.kind}) needs the RuleBook replay; a panel simulator "
                              "cannot apply it")
        return Decimal(str(p.fixed_per_order))

    def order_cost(self, notional: float, participation: float | None = None) -> dict[str, float]:
        """Cost of ONE executed order of absolute ``notional``: modeled fee + assumed spread, slippage and impact."""
        n = abs(float(notional))
        if n == 0:
            return {"fee": 0.0, "spread": 0.0, "slippage": 0.0, "impact": 0.0, "total": 0.0}
        part = 0.0 if participation is None or not math.isfinite(participation) else max(0.0, participation)
        c = {"fee": float(self.fee_per_order), "spread": n * self.spread_bps / 1e4, "slippage": n * self.slippage_bps / 1e4,
             "impact": n * self.impact_bps_at_full_volume / 1e4 * math.sqrt(part)}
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
        p = get_profile(self.fee_profile)
        return {"version": COST_VERSION, **asdict(self), "fee": {"profile": p.profile_id, "status": p.status,
                                                                 "label": p.label, "result_basis": p.result_basis},
                "assumptions": {k: "ASSUMPTION (user-stated; not a verified market term)" for k in
                                ("spread_bps", "slippage_bps", "impact_bps_at_full_volume", "cash_rate_annual")},
                "short_terms": ("HYPOTHETICAL: no verified EGX borrowing or short execution; research only"
                                if self.borrow_bps_annual is not None else "not used")}

    @classmethod
    def from_params(cls, p: dict[str, Any]) -> "CostAssumptions":
        keys = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in p.items() if k in keys})


__all__ = ["CostAssumptions", "CostRefused", "COST_VERSION"]
