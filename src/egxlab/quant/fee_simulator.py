"""Workbench engine for the statutory + broker fee simulator (``egxlab.execution.fee_simulator``).

The arithmetic lives in the execution module; this registers it with a constant price path. Every fee is an
OWNER_SUPPLIED scenario and the ledger fee model ``owner-flat-egp2`` is untouched.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd

from egxlab.execution import fee_simulator as F
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "fee-simulator/1"

SPEC = EngineSpec(
    name="fee_simulator", version=VERSION, title="Statutory + broker fee simulator",
    summary="What lump-sum, DCA and active-cycling patterns cost under the owner-supplied EGX statutory charges and a "
            "named broker, with per-order breakdown and annualised fee drag.",
    panel_kinds=("none",),
    params=(
        ParamSpec("mode", "choice", "lump_sum", "pattern", choices=F.MODES),
        ParamSpec("broker", "choice", "Thndr", "broker preset", choices=F.brokers()),
        ParamSpec("commission_rate", "float", -1.0,
                  "per-order commission as a fraction (0.001 = 0.1%); -1 = none supplied, which is refused for a "
                  "broker whose commission is UNKNOWN", -1.0, 0.1),
        ParamSpec("commission_min", "float", 0.0, "minimum commission per order (EGP)", 0.0, 1e6),
        ParamSpec("amount", "float", 100000.0, "EGP per buy order", 1.0, 1e12),
        ParamSpec("price", "float", 10.0, "constant price per share (EGP)", 1e-6, 1e9),
        ParamSpec("sessions", "int", 60, "number of sessions in the path", 1, 5000),
        ParamSpec("dca_every", "int", 5, "DCA: buy every N sessions", 1, 5000),
        ParamSpec("trips_per_month", "int", 4, "cycling: round trips per month", 1, 100),
        ParamSpec("hold", "choice", "T1", "T0 = same-day round trip, T1 = held overnight", choices=("T0", "T1")),
        ParamSpec("turnover", "float", 2.0, "drag: annual traded value (buys + sells) as a multiple of the portfolio",
                  0.0, 1000.0),
        ParamSpec("portfolio_value", "float", 0.0, "drag: portfolio value in EGP (0 = use amount)", 0.0, 1e12),
    ),
    uses_costs=False, min_assets=0,
    limitations=(
        "OWNER_SUPPLIED scenario fees (owner prompt 2026-12-02), not a verified tariff; the ledger fee model "
        "owner-flat-egp2 is unchanged.",
        "A broker whose commission is UNKNOWN is refused until a commission rate is supplied.",
        "Constant price path in this engine; a lakehouse-derived path is available through the Python API.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "NO", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT APPLICABLE (scenario arithmetic)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="fees", purpose="What do the stated statutory and broker charges cost for this trading pattern?",
    comparable=())


def _d(x: float) -> Decimal:
    return Decimal(str(x))


@register(SPEC)
def run(panel: Any, p: dict[str, Any], seed: int | None, cost: Any) -> EngineResult:
    try:
        r = F.simulate(p["mode"], prices=[_d(p["price"])] * p["sessions"], amount=_d(p["amount"]), broker=p["broker"],
                       commission_rate=None if p["commission_rate"] < 0 else _d(p["commission_rate"]),
                       commission_min=_d(p["commission_min"]), dca_every=p["dca_every"],
                       trips_per_month=p["trips_per_month"], hold=p["hold"], turnover=_d(p["turnover"]),
                       portfolio_value=_d(p["portfolio_value"]) if p["portfolio_value"] > 0 else None)
    except F.FeeSimulationRefused as e:
        raise MethodRefused(str(e)) from None
    orders = r.pop("orders", [])
    # Decimals travel as text so the stored summary stays exact
    summary = {k: str(v) if isinstance(v, Decimal) else v for k, v in r.items()}
    art = {"orders": pd.DataFrame([{k: str(v) for k, v in o.items()} for o in orders])} if orders else {}
    return EngineResult(summary, art)


__all__ = ["SPEC", "run"]
