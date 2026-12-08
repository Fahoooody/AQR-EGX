"""Transparent valuation scenarios (DR-011, roadmap phase 7): DCF, dividend discount, relative multiples, residual
income and justified P/B (valuation-scenarios/2).

Every input is a user-stated HYPOTHETICAL assumption: the lab admits no dated fundamental data, so nothing here is a
fair value of a listed EGX security, a target price or a recommendation. The arithmetic is shown in full:

* ``dcf``: free cash flow grows at ``growth`` for ``years`` years from ``base_cash_flow``; terminal value by the Gordon
  formula at ``terminal_growth`` (refused unless discount rate > terminal growth); optional mid-year discounting;
  equity = enterprise value - net debt; per share = equity / shares.
* ``ddm``: the same two-stage structure on dividends per share at the cost of equity (no net debt).
* ``relative``: the company's metric (EPS for P/E, EBITDA for EV/EBITDA) times the peer multiples' quartiles; EV
  multiples subtract net debt; per share = equity / shares.

* ``residual_income`` (bank RI): value = B0 + sum_t (ROE - r) * B_(t-1) / (1+r)^t + a Gordon terminal on the next
  year's residual income at ``terminal_growth``; book value compounds at ROE x (1 - payout). Refused unless r > g.
* ``justified_pb``: (ROE - g) / (r - g) times book value per share; refused unless r > g.

A sensitivity grid varies the discount rate and terminal growth (DCF/DDM/RI/justified P/B); the peer range is the
relative grid. ``fill_from_lakehouse`` only SUGGESTS inputs from point-in-time fundamentals (with their source facts);
they stay the user's confirmed assumptions. ``sector_scatter`` places each ISIN on a multiple-vs-multiple chart.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
from typing import Any, Callable

import numpy as np
import pandas as pd

from egxlab.lakehouse.pit import closes_asof, fundamentals_asof
from egxlab.lakehouse.store import Lakehouse
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "valuation-scenarios/2"

SPEC = EngineSpec(
    name="valuation", version=VERSION, title="Valuation scenarios (DCF, dividend discount, multiples, residual income)",
    summary="Two-stage DCF and dividend discount models and peer-multiple valuation on stated hypothetical inputs, "
            "with sensitivity grids.",
    panel_kinds=("none",),
    params=(
        ParamSpec("method", "choice", "dcf", "valuation method", choices=("dcf", "ddm", "relative", "residual_income", "justified_pb")),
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
        ParamSpec("book_value", "float", 1000.0, "residual_income / justified_pb: book value of equity (EGP millions)",
                  -1e12, 1e12),
        ParamSpec("roe", "float", 0.20, "residual_income / justified_pb: return on equity", -1.0, 5.0),
        ParamSpec("payout", "float", 0.30, "residual_income: dividend payout ratio (book grows at ROE x (1 - payout))",
                  0.0, 1.0),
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


def residual_income(book: float, roe: float, payout: float, years: int, gt: float, r: float) -> tuple[float, pd.DataFrame]:
    """Equity value = B0 + PV of (ROE - r) * B_(t-1) for ``years`` years + Gordon terminal on year ``years``+1's RI."""
    if r <= gt:
        raise MethodRefused(f"discount rate {r} must exceed terminal growth {gt} (Gordon terminal value)")
    rows, b = [], book
    for t in range(1, years + 1):
        ri = (roe - r) * b
        rows.append({"year": str(t), "opening_book": b, "residual_income": ri, "discount_factor": (1 + r) ** -t,
                     "pv": ri * (1 + r) ** -t})
        b *= 1 + roe * (1 - payout)
    tv = (roe - r) * b / (r - gt)
    rows.append({"year": f"terminal (after {years})", "opening_book": b, "residual_income": (roe - r) * b,
                 "discount_factor": (1 + r) ** -years, "pv": tv * (1 + r) ** -years})
    df = pd.DataFrame(rows)
    return book + float(df["pv"].sum()), df


def justified_pb(roe: float, gt: float, r: float) -> float:
    if r <= gt:
        raise MethodRefused(f"discount rate {r} must exceed growth {gt} (justified P/B = (ROE - g) / (r - g))")
    return (roe - gt) / (r - gt)


def sensitivity_grid(value_at: Callable[[float, float], float], r0: float, g0: float, step: float) -> pd.DataFrame:
    """Per-share value over discount rate (rows) and growth (columns), +-3 steps; a refused cell is None."""
    grid = []
    for r in (r0 + k * step for k in range(-3, 4)):
        row: dict[str, Any] = {"discount_rate": round(r, 6)}
        for gt in (g0 + k * step for k in range(-3, 4)):
            try:
                row[f"g={gt:.4f}"] = value_at(r, gt)
            except ValueError:
                row[f"g={gt:.4f}"] = None
        grid.append(row)
    return pd.DataFrame(grid).set_index("discount_rate")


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
        art["sensitivity_per_share"] = sensitivity_grid(
            lambda r, gt: (lambda v: (v - p["net_debt"]) / p["shares"] if m == "dcf" else v)(
                two_stage(p["base_cash_flow"], p["growth"], p["years"], gt, r, p["mid_year"])[0]),
            p["discount_rate"], p["terminal_growth"], p["grid_step"])
    elif m in ("residual_income", "justified_pb"):
        r, gt = p["discount_rate"], p["terminal_growth"]
        if m == "residual_income":
            equity, art["schedule"] = residual_income(p["book_value"], p["roe"], p["payout"], p["years"], gt, r)
            summary = {"method": m, "equity_value": equity, "value_per_share": equity / p["shares"],
                       "implied_pb": equity / p["book_value"] if p["book_value"] else None,
                       "units": "EGP millions; per share in EGP"}
            per_share = equity / p["shares"]
            art["sensitivity_per_share"] = sensitivity_grid(
                lambda rr, g: residual_income(p["book_value"], p["roe"], p["payout"], p["years"], g, rr)[0] / p["shares"],
                r, gt, p["grid_step"])
        else:
            pb = justified_pb(p["roe"], gt, r)
            per_share = pb * p["book_value"] / p["shares"]
            summary = {"method": m, "justified_pb": pb, "value_per_share": per_share, "units": "EGP per share"}
            art["sensitivity_per_share"] = sensitivity_grid(
                lambda rr, g: justified_pb(p["roe"], g, rr) * p["book_value"] / p["shares"], r, gt, p["grid_step"])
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


# ---- investor-tools lab: lakehouse-backed helpers (point in time; they suggest, the user confirms)
# lakehouse ``fundamentals`` field -> valuation input
SUGGEST = {"book_value": "book_value", "roe": "roe", "net_debt": "net_debt", "shares": "shares_outstanding",
           "last_dividend": "dividend_per_share"}
_CONFIRM = "SUGGESTED from point-in-time fundamentals: confirm each as your own assumption before using it"


def _normalize_fund_rows(df: pd.DataFrame, con: Any, knowledge_ts: datetime) -> pd.DataFrame:
    """Ensure ``total_equity`` maps to ``book_value`` and ``fundamentals_snapshot`` fills ``shares_outstanding``."""
    out = df.copy()
    if not out.empty and "field" in out.columns:
        fields_present = set(out["field"].astype(str))
        if "book_value" not in fields_present and "total_equity" in fields_present:
            eq_rows = out[out["field"] == "total_equity"].copy()
            eq_rows["field"] = "book_value"
            out = pd.concat([out, eq_rows], ignore_index=True)
        if "shares_outstanding" not in fields_present:
            try:
                snap = con.execute(
                    "SELECT isin, 'shares_outstanding' AS field, CAST(value AS DOUBLE) AS value, "
                    "CAST(as_of_date AS DATE) AS as_of_date, available_at, NULL AS fact_id "
                    "FROM fundamentals_snapshot WHERE field='shares_outstanding' AND available_at <= ? "
                    "QUALIFY row_number() OVER (PARTITION BY isin ORDER BY available_at DESC) = 1",
                    [knowledge_ts],
                ).df()
                if not snap.empty:
                    out = pd.concat([out, snap], ignore_index=True)
            except Exception:
                pass
    return out


def _latest(df: pd.DataFrame) -> dict[str, pd.Series]:
    """Per field, the row with the latest as_of_date."""
    return {f: g.sort_values("as_of_date").iloc[-1] for f, g in df.groupby("field")}


def fill_from_lakehouse(home: Any, isin: str, knowledge_ts: datetime) -> dict[str, Any]:
    """Suggested inputs (book value, ROE, net debt, shares, last dividend) with their source facts. Refuses when the
    lakehouse has no ``fundamentals`` table or nothing for ``isin`` known at ``knowledge_ts``."""
    with closing(Lakehouse(home).connect()) as con:
        df = _normalize_fund_rows(fundamentals_asof(con, knowledge_ts), con, knowledge_ts)
    df = df[df["isin"] == isin]
    if df.empty:
        raise MethodRefused(f"no fundamentals for {isin} known at {knowledge_ts.isoformat()}")
    last = _latest(df)
    inputs = {k: float(last[f]["value"]) for k, f in SUGGEST.items() if f in last}
    sources = {k: {"field": SUGGEST[k], "fact_id": last[SUGGEST[k]].get("fact_id"),
                   "as_of_date": str(last[SUGGEST[k]]["as_of_date"]), "available_at": str(last[SUGGEST[k]]["available_at"])}
               for k in inputs}
    return {"isin": isin, "knowledge_ts": knowledge_ts.isoformat(), "status": _CONFIRM, "inputs": inputs,
            "sources": sources, "missing": [k for k in SUGGEST if k not in inputs]}


SCATTER = {  # metric -> (fundamentals fields needed, formula over market cap and the fields)
    "pe": (("net_income",), lambda mc, f: mc / f["net_income"] if f["net_income"] > 0 else None),
    "pb": (("book_value",), lambda mc, f: mc / f["book_value"] if f["book_value"] > 0 else None),
    "roe": (("net_income", "book_value"), lambda mc, f: f["net_income"] / f["book_value"] if f["book_value"] > 0 else None),
    "de": (("total_debt", "book_value"), lambda mc, f: f["total_debt"] / f["book_value"] if f["book_value"] > 0 else None),
    "ev_ebitda": (("net_debt", "ebitda"), lambda mc, f: (mc + f["net_debt"]) / f["ebitda"] if f["ebitda"] > 0 else None),
}


def sector_scatter(home: Any, knowledge_ts: datetime, x: str, y: str) -> dict[str, Any]:
    """Per-ISIN (x, y) points for e.g. P/E vs D/E, EV/EBITDA, P/B vs ROE. Market cap = latest allowed-tier consensus
    close known at ``knowledge_ts`` x shares known then; a point with a missing or non-positive input is omitted and
    counted, never filled with 0."""
    if x not in SCATTER or y not in SCATTER:
        raise MethodRefused(f"x and y must be among {sorted(SCATTER)}")
    with closing(Lakehouse(home).connect()) as con:
        fund = _normalize_fund_rows(fundamentals_asof(con, knowledge_ts), con, knowledge_ts)
        isins_need = sorted(fund["isin"].dropna().astype(str).unique().tolist())
        closes = closes_asof(con, knowledge_ts, isins=isins_need) if isins_need else pd.DataFrame(columns=["isin", "trade_date", "close", "volume", "tier"])
    px = {i: g.sort_values("trade_date").iloc[-1] for i, g in closes.groupby("isin")} if not closes.empty else {}
    need = {"shares_outstanding", *SCATTER[x][0], *SCATTER[y][0]}
    points, omitted = [], 0
    for isin, g in fund.groupby("isin"):
        last = _latest(g)
        if isin not in px or not need <= set(last):
            omitted += 1
            continue
        f = {k: float(v["value"]) for k, v in last.items()}
        mc = float(px[isin]["close"]) * f["shares_outstanding"]
        vx, vy = SCATTER[x][1](mc, f), SCATTER[y][1](mc, f)
        if vx is None or vy is None:
            omitted += 1
            continue
        points.append({"isin": isin, x: vx, y: vy, "market_cap": mc, "price_date": str(px[isin]["trade_date"]),
                       "price_tier": px[isin]["tier"]})
    return {"x": x, "y": y, "knowledge_ts": knowledge_ts.isoformat(), "points": points, "omitted": omitted}


__all__ = ["SPEC", "run", "two_stage", "residual_income", "justified_pb", "sensitivity_grid", "fill_from_lakehouse",
           "sector_scatter"]
