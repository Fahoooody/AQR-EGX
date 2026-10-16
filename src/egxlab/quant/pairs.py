"""Mean-Reversion Pairs Trading Backtester (DR-011, roadmap phase 3). HYPOTHETICAL research only.

Every short leg is hypothetical: the lab has no verified EGX borrowing, short execution or margin terms, so a result
here is never executable and never reaches the ledger. A run without an explicit borrow-cost assumption is refused.

* **Training only.** The panel's first ``train_fraction`` of sessions is the training window. Every candidate pair is
  screened there and only there: Engle-Granger cointegration (statsmodels ``coint``) on log closes, the hedge ratio and
  intercept by OLS of log(A) on log(B), and the spread's half-life from an AR(1) fit. A pair qualifies with p-value
  <= ``pvalue_max`` and half-life within [``min_half_life``, ``max_half_life``]; the ``max_pairs`` lowest p-values are
  traded. The number of pairs tested is reported (multiple testing is not corrected; the p-values are screening scores).
  A pair with a withheld return (mask) or a gap in the training window is excluded, with the reason recorded.
* **Signal.** z = (spread - mean) / sd with the training mean and sd (``zscore = fixed``) or a trailing window of past
  sessions only (``rolling``). Enter when |z| >= ``entry_z`` (short the rich leg, long the cheap leg), exit when z comes
  back inside ``exit_z``, stop out at |z| >= ``stop_z`` or after ``max_hold`` sessions. No signal on a masked session.
* **Execution.** A signal at session t's close fills both legs at the NEXT session's close; if either leg has no close
  then, the fill fails (counted) and is retried on the following sessions up to ``max_wait``. Shares are whole numbers;
  value weights follow the hedge ratio (long value N against short value |beta| N, or the reverse).
* **Accounting.** Cash, long value and short liability are marked at each close (a leg without a close is marked at its
  last close and counted); costs per executed leg order are the modeled fee plus assumed spread and slippage; the short
  leg pays the assumed borrow rate for the calendar days held; idle cash earns the assumed cash rate. Equity = cash +
  long value - short liability.
* **Out of sample.** Trading, metrics and the equity curve cover only the test window; stability compares the test
  window's own hedge ratio, cointegration p-value and half-life with the training estimates (diagnostic, not refit).
"""
from __future__ import annotations

import itertools
import math
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant.costs import CostAssumptions, CostRefused
from egxlab.quant.momentum import perf
from egxlab.quant.panel import PanelRefused, ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "pairs-backtester/1"

SPEC = EngineSpec(
    name="pairs", version=VERSION, title="Mean-reversion pairs backtester (hypothetical shorts)",
    summary=("Training-only cointegration screening and hedge fitting, z-score entries/exits/stops, two-leg accounting "
             "with next-session fills, costs and an explicit borrow assumption; out-of-sample and stability analysis."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("train_fraction", "float", 0.5, "share of sessions used for screening and fitting", 0.2, 0.8),
        ParamSpec("pvalue_max", "float", 0.05, "Engle-Granger p-value screen (training)", 0.0001, 0.5),
        ParamSpec("min_half_life", "float", 2.0, "minimum spread half-life (sessions, training)", 0.5, 500.0),
        ParamSpec("max_half_life", "float", 60.0, "maximum spread half-life (sessions, training)", 1.0, 1000.0),
        ParamSpec("max_pairs", "int", 3, "pairs traded at most", 1, 20),
        ParamSpec("zscore", "choice", "fixed", "z-score normalisation", choices=("fixed", "rolling")),
        ParamSpec("z_window", "int", 40, "rolling z-score window (past sessions only)", 5, 500),
        ParamSpec("entry_z", "float", 2.0, "enter at |z| >= entry_z", 0.5, 6.0),
        ParamSpec("exit_z", "float", 0.5, "exit when |z| <= exit_z", 0.0, 3.0),
        ParamSpec("stop_z", "float", 4.0, "stop out at |z| >= stop_z", 1.0, 20.0),
        ParamSpec("max_hold", "int", 60, "maximum holding sessions", 1, 1000),
        ParamSpec("max_wait", "int", 3, "sessions a failed fill is retried", 0, 20),
        ParamSpec("initial_cash", "float", 1_000_000.0, "starting cash (EGP)", 1_000.0, 1e10),
        ParamSpec("gross_per_pair", "float", 0.5, "long-leg value per pair as a share of initial cash / max_pairs",
                  0.05, 1.0),
        ParamSpec("max_assets_screened", "int", 20, "securities screened at most (pairs grow quadratically)", 2, 40),
    ),
    uses_costs=True, min_assets=2,
    limitations=(
        "HYPOTHETICAL: no verified EGX borrowing, short execution or margin; a short leg is never executable here and "
        "nothing reaches the ledger.",
        "Results are after modeled fees plus the stated spread, slippage, borrow and cash-rate ASSUMPTIONS.",
        "Cointegration p-values over many pairs are screening scores; multiple testing is not corrected.",
        "Fills at the next session's close cannot prove intraday execution; partial fills are not modeled.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT RUN (needs two SUITABLE_LIMITED histories; shorts hypothetical)",
                "production_data_eligible": "NO", "investment_validated": "NO"})


def half_life(spread: np.ndarray) -> float | None:
    """Half-life of an AR(1) spread: delta s_t = a + g s_{t-1}; hl = -ln 2 / ln(1 + g) when -1 < g < 0."""
    s = np.asarray(spread, dtype=float)
    if len(s) < 10:
        return None
    x, y = s[:-1], np.diff(s)
    g = float(np.linalg.lstsq(np.column_stack([np.ones_like(x), x]), y, rcond=None)[0][1])
    if not -1 < g < 0:
        return None
    return float(-math.log(2) / math.log(1 + g))


def fit_pair(la: np.ndarray, lb: np.ndarray) -> dict[str, Any]:
    """Engle-Granger p-value, OLS hedge ratio (log A on log B), intercept, spread mean/sd and half-life."""
    from statsmodels.tsa.stattools import coint

    alpha, beta = np.linalg.lstsq(np.column_stack([np.ones_like(lb), lb]), la, rcond=None)[0]
    spread = la - alpha - beta * lb
    return {"pvalue": float(coint(la, lb)[1]), "alpha": float(alpha), "beta": float(beta), "mean": float(spread.mean()),
            "sd": float(spread.std(ddof=1)), "half_life": half_life(spread)}


def _clean_window(panel: ResearchPanel, cols: list[str], rows: slice) -> str | None:
    if panel.close[cols].iloc[rows].isna().any().any():
        return "gap (missing close) in the window"
    if panel.withheld[cols].iloc[rows].to_numpy(dtype=bool).any():
        return "withheld return (event or extreme-move mask) in the window"
    return None


def screen(panel: ResearchPanel, p: dict[str, Any], n_train: int) -> pd.DataFrame:
    rows = []
    train = slice(0, n_train)
    for a, b in itertools.combinations(panel.securities[: p["max_assets_screened"]], 2):
        rec: dict[str, Any] = {"pair": f"{a}/{b}", "a": a, "b": b, "selected": False}
        why = _clean_window(panel, [a, b], train)
        if why:
            rows.append({**rec, "reason": why})
            continue
        f = fit_pair(np.log(panel.close[a].iloc[train].to_numpy(float)), np.log(panel.close[b].iloc[train].to_numpy(float)))
        rec.update(f)
        hl = f["half_life"]
        if f["pvalue"] > p["pvalue_max"]:
            rec["reason"] = f"p-value {f['pvalue']:.4f} > {p['pvalue_max']}"
        elif hl is None or not p["min_half_life"] <= hl <= p["max_half_life"]:
            rec["reason"] = f"half-life {None if hl is None else round(hl, 2)} outside [{p['min_half_life']}, {p['max_half_life']}]"
        elif not (f["sd"] > 0 and math.isfinite(f["sd"])) or f["beta"] <= 0:
            rec["reason"] = "degenerate spread or non-positive hedge ratio"
        else:
            rec["reason"] = "qualified"
        rows.append(rec)
    df = pd.DataFrame(rows)
    if len(df):
        q = df[df["reason"] == "qualified"].sort_values(["pvalue", "pair"]).head(p["max_pairs"])
        df.loc[q.index, "selected"] = True
        df.loc[q.index, "reason"] = "selected"
    return df


def simulate(panel: ResearchPanel, sel: pd.DataFrame, p: dict[str, Any], cost: CostAssumptions, n_train: int
             ) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Trade the selected pairs over the test window (sessions n_train..end) with next-session close fills."""
    close = panel.close.astype(float)
    withheld = panel.withheld.astype(bool)
    sessions = panel.sessions
    budget = p["initial_cash"] / p["max_pairs"] * p["gross_per_pair"]
    cash = float(p["initial_cash"])
    pos: dict[str, dict[str, Any]] = {}       # pair -> {"qa", "qb" (signed shares), "since", "dir"}
    pending: dict[str, dict[str, Any]] = {}   # pair -> {"target": +1 | -1 | 0 (flat), "age", "why"}
    hist = {r["pair"]: r for _, r in sel.iterrows()}
    last_close: dict[str, float] = {}
    for i in range(n_train):                  # marks before the first test close (never traded on)
        for sec in panel.securities:
            if np.isfinite(close.iloc[i][sec]):
                last_close[sec] = float(close.iloc[i][sec])
    trades, curve = [], []
    st = {"failed_fills": 0, "expired_orders": 0, "fees": 0.0, "spread_slippage": 0.0, "borrow": 0.0,
          "cash_interest": 0.0, "marks_at_last_close": 0, "signals_skipped_masked": 0}

    def zscore(pair: str, i: int) -> float | None:
        r = hist[pair]
        pa, pb = close[r["a"]].iloc[i], close[r["b"]].iloc[i]
        if not (np.isfinite(pa) and np.isfinite(pb)):
            return None
        s = math.log(pa) - r["alpha"] - r["beta"] * math.log(pb)
        if p["zscore"] == "fixed":
            return (s - r["mean"]) / r["sd"]
        lo = i - p["z_window"]
        if lo < 0:
            return None
        win = np.log(close[r["a"]].iloc[lo:i].to_numpy(float)) - r["alpha"] - r["beta"] * np.log(
            close[r["b"]].iloc[lo:i].to_numpy(float))
        if np.isnan(win).any() or win.std(ddof=1) <= 0:
            return None
        return (s - win.mean()) / win.std(ddof=1)

    def order(sec: str, qty: float, px: float, d: date, pair: str, why: str) -> None:
        nonlocal cash
        notional = qty * px
        c = cost.order_cost(notional)
        cash -= notional + c["total"]
        st["fees"] += c["fee"]
        st["spread_slippage"] += c["spread"] + c["slippage"]
        trades.append({"session": d.isoformat(), "pair": pair, "security": sec, "side": "BUY" if qty > 0 else "SELL",
                       "quantity": abs(qty), "price": px, "notional": abs(notional), "costs": c["total"], "reason": why})

    prev = sessions[n_train - 1]
    for i in range(n_train, len(sessions)):
        d = sessions[i]
        row = close.iloc[i]
        days = (d - prev).days
        short_val = sum(-q * last_close[sec] for pair, x in pos.items()
                        for sec, q in ((hist[pair]["a"], x["qa"]), (hist[pair]["b"], x["qb"])) if q < 0)
        if short_val:
            b = cost.borrow_cost(short_val, days)
            cash -= b
            st["borrow"] += b
        own = cash - short_val                    # short proceeds earn only the stated rebate (in borrow_cost)
        if own > 0 and cost.cash_rate_annual:
            it = own * cost.cash_rate_annual * days / 365.0
            cash += it
            st["cash_interest"] += it
        for sec in panel.securities:
            if np.isfinite(row[sec]):
                last_close[sec] = float(row[sec])
        # yesterday's signals fill at today's close: both legs or neither
        for pair in list(pending):
            od, r = pending[pair], hist[pair]
            pa, pb = row[r["a"]], row[r["b"]]
            if not (np.isfinite(pa) and np.isfinite(pb)):
                st["failed_fills"] += 1
                od["age"] += 1
                if od["age"] > p["max_wait"]:
                    st["expired_orders"] += 1
                    del pending[pair]
                continue
            cur = pos.pop(pair, None)
            if cur:
                order(r["a"], -cur["qa"], float(pa), d, pair, od["why"])
                order(r["b"], -cur["qb"], float(pb), d, pair, od["why"])
            if od["target"]:
                beta = r["beta"]
                if od["target"] == -1:           # spread cheap: long A (value N), short B (value beta N)
                    qa, qb = math.floor(budget / pa), -math.floor(beta * budget / pb)
                else:                            # spread rich: short A (value N / beta), long B (value N)
                    qa, qb = -math.floor(budget / beta / pa), math.floor(budget / pb)
                if qa and qb:
                    order(r["a"], qa, float(pa), d, pair, od["why"])
                    order(r["b"], qb, float(pb), d, pair, od["why"])
                    pos[pair] = {"qa": qa, "qb": qb, "since": i, "dir": od["target"]}
            del pending[pair]
        # today's signals, known at today's close, filled at the next session
        for pair, r in hist.items():
            if pair in pending:
                continue
            if withheld.iloc[i][r["a"]] or withheld.iloc[i][r["b"]]:
                st["signals_skipped_masked"] += 1
                continue
            z = zscore(pair, i)
            if z is None:
                continue
            cur = pos.get(pair)
            if cur is None:
                if abs(z) >= p["entry_z"] and abs(z) < p["stop_z"]:
                    pending[pair] = {"target": 1 if z > 0 else -1, "age": 0, "why": f"entry z={z:.2f}"}
            elif abs(z) >= p["stop_z"]:
                pending[pair] = {"target": 0, "age": 0, "why": f"stop z={z:.2f}"}
            elif (cur["dir"] == 1 and z <= p["exit_z"]) or (cur["dir"] == -1 and z >= -p["exit_z"]):
                pending[pair] = {"target": 0, "age": 0, "why": f"exit z={z:.2f}"}
            elif i - cur["since"] >= p["max_hold"]:
                pending[pair] = {"target": 0, "age": 0, "why": "max hold"}
        long_v = short_v = 0.0
        for pair, x in pos.items():
            r = hist[pair]
            for sec, q in ((r["a"], x["qa"]), (r["b"], x["qb"])):
                if not np.isfinite(row[sec]):
                    st["marks_at_last_close"] += 1
                if q > 0:
                    long_v += q * last_close[sec]
                else:
                    short_v += -q * last_close[sec]
        curve.append({"session": d.isoformat(), "equity": cash + long_v - short_v, "cash": cash, "long_value": long_v,
                      "short_liability": short_v, "open_pairs": len(pos)})
        prev = d
    tdf = pd.DataFrame(trades, columns=["session", "pair", "security", "side", "quantity", "price", "notional", "costs",
                                        "reason"])
    return tdf, pd.DataFrame(curve).set_index("session"), st


def stability(panel: ResearchPanel, sel: pd.DataFrame, n_train: int) -> pd.DataFrame:
    out = []
    test = slice(n_train, len(panel.sessions))
    for _, r in sel.iterrows():
        rec = {"pair": r["pair"], "train_beta": r["beta"], "train_pvalue": r["pvalue"], "train_half_life": r["half_life"]}
        why = _clean_window(panel, [r["a"], r["b"]], test)
        if why:
            rec["test_note"] = why
        else:
            f = fit_pair(np.log(panel.close[r["a"]].iloc[test].to_numpy(float)),
                         np.log(panel.close[r["b"]].iloc[test].to_numpy(float)))
            rec.update(test_beta=f["beta"], test_pvalue=f["pvalue"], test_half_life=f["half_life"],
                       beta_change=f["beta"] - r["beta"], test_note="diagnostic re-estimate on the test window (not used)")
        out.append(rec)
    return pd.DataFrame(out)


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions) -> EngineResult:
    if cost.borrow_bps_annual is None:
        raise CostRefused("pairs trading needs a short leg: state a borrow_bps_annual assumption (hypothetical research; "
                          "no verified EGX borrowing exists)")
    if not p["exit_z"] < p["entry_z"] < p["stop_z"]:
        raise ValueError("thresholds must satisfy exit_z < entry_z < stop_z")
    if p["min_half_life"] >= p["max_half_life"]:
        raise ValueError("min_half_life must be below max_half_life")
    n = len(panel.sessions)
    n_train = int(n * p["train_fraction"])
    if n_train < 60 or n - n_train < 20:
        raise ValueError("need at least 60 training and 20 test sessions")
    scr = screen(panel, p, n_train)
    data_excluded = int(scr["reason"].str.contains("gap|withheld").sum()) if len(scr) else 0
    sel = scr[scr["selected"]] if len(scr) else scr
    base = {"pairs_tested": int(len(scr)) - data_excluded, "pairs_excluded_data": data_excluded,
            "pairs_selected": int(len(sel)), "train_first_session": panel.sessions[0].isoformat(),
            "train_last_session": panel.sessions[n_train - 1].isoformat(),
            "test_first_session": panel.sessions[n_train].isoformat(), "test_last_session": panel.sessions[-1].isoformat(),
            "multiple_testing": "not corrected (screening p-values)", "status": "HYPOTHETICAL (shorts not executable)"}
    if sel.empty:
        return EngineResult({**base, "note": "no pair passed the training screen; nothing traded"}, {"pair_screen": scr})
    test = slice(n_train, n)
    masked = [r["pair"] for _, r in sel.iterrows()
              if panel.withheld[[r["a"], r["b"]]].iloc[test].to_numpy(dtype=bool).any()]
    if masked:
        raise PanelRefused(f"withheld return (a level break) in the test window of selected pair(s) {masked}: P&L across "
                           "it cannot be booked; use a panel without masks there")
    tdf, cdf, st = simulate(panel, sel, p, cost, n_train)
    per_pair = (tdf.groupby("pair").agg(orders=("security", "count"), costs=("costs", "sum")).reset_index()
                if len(tdf) else pd.DataFrame(columns=["pair", "orders", "costs"]))
    summary = {**base, "selected": ", ".join(sel["pair"]), "n_orders": int(len(tdf)),
               "failed_fills": st["failed_fills"], "expired_orders": st["expired_orders"], "fees_total": st["fees"],
               "spread_slippage_total": st["spread_slippage"], "borrow_total": st["borrow"],
               "cash_interest_total": st["cash_interest"], "marks_at_last_close": st["marks_at_last_close"],
               "signals_skipped_masked": st["signals_skipped_masked"],
               **{f"oos_{k}": v for k, v in perf(cdf["equity"]).items()}, "final_equity": float(cdf["equity"].iloc[-1])}
    return EngineResult(summary, {"pair_screen": scr, "equity_curve": cdf, "trades": tdf, "per_pair": per_pair,
                                  "stability": stability(panel, sel, n_train)})


__all__ = ["SPEC", "run", "fit_pair", "half_life", "screen", "simulate", "stability"]
