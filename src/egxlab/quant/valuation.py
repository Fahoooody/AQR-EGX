"""Transparent valuation scenarios (DR-011, roadmap phase 7): DCF, dividend discount and relative multiples.

Every input is a user-stated HYPOTHETICAL assumption: the lab admits no dated fundamental data, so nothing here is a
fair value of a listed EGX security, a target price or a recommendation. The arithmetic is shown in full:

* ``dcf``: free cash flow grows at ``growth`` for ``years`` years from ``base_cash_flow``; terminal value by the Gordon
  formula at ``terminal_growth`` (refused unless discount rate > terminal growth); optional mid-year discounting;
  equity = enterprise value - net debt; per share = equity / shares.
* ``ddm``: the same two-stage structure on dividends per share at the cost of equity (no net debt).
* ``relative``: the company's metric (EPS for P/E, EBITDA for EV/EBITDA) times the peer multiples' quartiles; EV
  multiples subtract net debt; per share = equity / shares.

A sensitivity grid varies the discount rate and terminal growth (DCF/DDM); the peer range is the relative grid.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "valuation-scenarios/1"

SPEC = EngineSpec(
    name="valuation", version=VERSION, title="Valuation scenarios (DCF, dividend discount, multiples)",
    summary="Two-stage DCF and dividend discount models and peer-multiple valuation on stated hypothetical inputs, "
            "with sensitivity grids.",
    panel_kinds=("none",),
    params=(
        ParamSpec("method", "choice", "dcf", "valuation method", choices=("dcf", "ddm", "relative")),
        ParamSpec("base_cash_flow", "float", 100.0, "DCF: last free cash flow (EGP millions) / DDM: dividend per share",
                  -1e9, 1e9),
        ParamSpec("growth", "float", 0.10, "stage-1 annual growth", -0.9, 2.0),
        ParamSpec("years", "int", 5, "stage-1 years", 1, 30),
        ParamSpec("terminal_growth", "float", 0.03, "terminal annual growth", -0.5, 0.5),
        ParamSpec("discount_rate", "float", 0.20, "discount rate (WACC for DCF, cost of equity for DDM)", 0.0, 2.0),
        ParamSpec("mid_year", "bool", False, "discount cash flows at mid-year"),
        ParamSpec("net_debt", "float", 0.0, "net debt (EGP millions; DCF and EV multiples)", -1e12, 1e12),
        ParamSpec("shares", "float", 100.0, "shares outstanding (millions)", 1e-6, 1e12),
        ParamSpec("multiple_type", "choice", "pe", "relative: multiple", choices=("pe", "ev_ebitda")),
        ParamSpec("metric", "float", 10.0, "relative: EPS (EGP) for P/E or EBITDA (EGP millions) for EV/EBITDA",
                  -1e12, 1e12),
        ParamSpec("peer_multiples", "list_float", [8.0, 10.0, 12.0], "relative: peer multiples", -1e6, 1e6),
        ParamSpec("current_price", "float", 0.0, "optional hypothetical price per share for comparison (0 = none)",
                  0.0, 1e9),
        ParamSpec("grid_step", "float", 0.01, "sensitivity step for the rate grid", 0.001, 0.1),
    ),
    uses_costs=False, min_assets=0,
    limitations=(
        "HYPOTHETICAL inputs: no dated fundamental data is admitted; this is not a fair value, target price or "
        "recommendation for any listed security.",
        "Two-stage constant-growth models are highly sensitive to the discount rate and terminal growth (see the grid).",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT APPLICABLE (no admitted fundamentals)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="valuation",
    purpose=('What do the recorded fundamentals imply under the stated valuation identities?'),
    comparable=())


def two_stage(base: float, g: float, years: int, gt: float, r: float, mid_year: bool) -> tuple[float, pd.DataFrame]:
    """Present value of ``years`` growing flows and a Gordon terminal value; the schedule of each flow's PV."""
    if r <= gt:
        raise MethodRefused(f"discount rate {r} must exceed terminal growth {gt} (Gordon terminal value)")
    rows, flow = [], base
    for t in range(1, years + 1):
        flow = flow * (1 + g)
        tt = t - 0.5 if mid_year else t
        rows.append({"year": str(t), "flow": flow, "discount_factor": (1 + r) ** -tt, "pv": flow * (1 + r) ** -tt})
    tv = flow * (1 + gt) / (r - gt)
    tt = years - 0.5 if mid_year else years
    rows.append({"year": f"terminal (after {years})", "flow": tv, "discount_factor": (1 + r) ** -tt,
                 "pv": tv * (1 + r) ** -tt})
    df = pd.DataFrame(rows)
    return float(df["pv"].sum()), df


@register(SPEC)
def run(panel: Any, p: dict[str, Any], seed: int | None, cost: Any) -> EngineResult:
    m = p["method"]
    art: dict[str, Any] = {}
    if m in ("dcf", "ddm"):
        value, sched = two_stage(p["base_cash_flow"], p["growth"], p["years"], p["terminal_growth"], p["discount_rate"],
                                 p["mid_year"])
        if m == "dcf":
            equity = value - p["net_debt"]
            per_share = equity / p["shares"]
            summary: dict[str, Any] = {"method": "dcf", "enterprise_value": value, "net_debt": p["net_debt"],
                                       "equity_value": equity, "value_per_share": per_share,
                                       "units": "EGP millions; per share in EGP"}
        else:
            per_share = value
            summary = {"method": "ddm", "value_per_share": per_share, "units": "EGP per share"}
        summary["terminal_value_share_of_total"] = float(sched["pv"].iloc[-1] / value) if value else None
        art["schedule"] = sched
        step = p["grid_step"]
        grid = []
        for r in (p["discount_rate"] + k * step for k in range(-3, 4)):
            row: dict[str, Any] = {"discount_rate": round(r, 6)}
            for gt in (p["terminal_growth"] + k * step for k in range(-3, 4)):
                try:
                    v, _ = two_stage(p["base_cash_flow"], p["growth"], p["years"], gt, r, p["mid_year"])
                    row[f"g={gt:.4f}"] = (v - p["net_debt"]) / p["shares"] if m == "dcf" else v
                except ValueError:
                    row[f"g={gt:.4f}"] = None
            grid.append(row)
        art["sensitivity_per_share"] = pd.DataFrame(grid).set_index("discount_rate")
    else:
        mult = np.asarray(p["peer_multiples"], dtype=float)
        if len(mult) < 1:
            raise MethodRefused("give at least one peer multiple")
        qs = {"min": mult.min(), "q1": np.quantile(mult, 0.25), "median": np.median(mult), "q3": np.quantile(mult, 0.75),
              "max": mult.max()}
        rows = []
        for k, x in qs.items():
            if p["multiple_type"] == "pe":
                rows.append({"stat": k, "multiple": float(x), "value_per_share": float(p["metric"] * x)})
            else:
                ev = p["metric"] * x
                rows.append({"stat": k, "multiple": float(x), "enterprise_value": float(ev),
                             "equity_value": float(ev - p["net_debt"]),
                             "value_per_share": float((ev - p["net_debt"]) / p["shares"])})
        table = pd.DataFrame(rows).set_index("stat")
        per_share = float(table.loc["median", "value_per_share"])
        summary = {"method": f"relative ({p['multiple_type']})", "peers": len(mult), "median_multiple": float(qs["median"]),
                   "value_per_share": per_share, "value_per_share_q1": float(table.loc["q1", "value_per_share"]),
                   "value_per_share_q3": float(table.loc["q3", "value_per_share"]), "units": "EGP per share"}
        art["peer_range"] = table
    if p["current_price"] > 0:
        summary["hypothetical_price"] = p["current_price"]
        summary["value_vs_hypothetical_price"] = per_share / p["current_price"] - 1
    summary["status"] = "HYPOTHETICAL INPUTS (not a fair value or target price)"
    return EngineResult(summary, art)


__all__ = ["SPEC", "run", "two_stage"]
