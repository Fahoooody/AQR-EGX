"""Factor evaluation and exposures (DR-011, roadmap phase 7) on close-only panels.

Factors are computed for each session from closes (and volume) known at that session's close only:

* ``momentum``: log return over ``lookback`` sessions ending ``skip`` sessions ago;
* ``reversal``: minus the log return over the last ``reversal_window`` sessions;
* ``low_volatility``: minus the standard deviation of the last ``vol_window`` usable daily returns;
* ``liquidity``: log of the median close x volume over ``vol_window`` sessions (NULL volume stays missing).

Evaluation at every ``rebalance``-th session: Spearman rank IC against the forward return over each horizon in
``horizons`` (compounded from usable one-session returns only; a forward window with a gap or mask is excluded), the
top-minus-bottom quantile spread, IC mean, t-statistic (overlap stated, not corrected) and hit rate; factor rank
correlations. Exposures: each security's time-series beta to each factor's long-short (top minus bottom tercile by the
PREVIOUS session's factor) return and to the equal-weight market return, by OLS on complete rows. Descriptive research;
no trades, no costs.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps

from egxlab.quant.momentum import forward_returns
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "factor-evaluation/1"
FACTORS = ("momentum", "reversal", "low_volatility", "liquidity")

SPEC = EngineSpec(
    name="factors", version=VERSION, title="Factor evaluation and exposures",
    summary=("Causal close-only factors (momentum, reversal, low volatility, liquidity): rank IC by horizon, quantile "
             "spreads, factor correlations and per-security exposures."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("lookback", "int", 120, "momentum lookback (sessions)", 5, 500),
        ParamSpec("skip", "int", 5, "momentum skip (sessions)", 0, 60),
        ParamSpec("reversal_window", "int", 5, "reversal window (sessions)", 1, 60),
        ParamSpec("vol_window", "int", 60, "volatility / liquidity window (sessions)", 10, 500),
        ParamSpec("horizons", "list_float", [1, 5, 20], "forward horizons (sessions)", 1, 250),
        ParamSpec("rebalance", "int", 5, "evaluate every n sessions", 1, 250),
        ParamSpec("quantiles", "int", 3, "quantile buckets for the spread", 2, 10),
    ),
    uses_costs=False, min_assets=3,
    limitations=(
        "Descriptive association with later returns: no trades, costs, capacity or execution; not a strategy result.",
        "Overlapping forward windows overstate t-statistics (not corrected). Small cross-sections give noisy ICs.",
        "Close-only factors; no fundamentals are used (no dated fundamental inputs are admitted).",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "AVAILABLE only on SUITABLE_LIMITED staged panels",
                "production_data_eligible": "NO", "investment_validated": "NO"})


def factor_panels(panel: ResearchPanel, p: dict[str, Any]) -> dict[str, pd.DataFrame]:
    c = panel.close.astype(float)
    r = panel.returns()
    mp = max(5, p["vol_window"] // 2)
    lr = panel.log_returns()
    n, k = p["lookback"] - p["skip"], p["reversal_window"]
    out = {"momentum": lr.shift(p["skip"]).rolling(n, min_periods=n).sum(),      # never bridges a gap or a mask
           "reversal": -lr.rolling(k, min_periods=k).sum(),
           "low_volatility": -r.rolling(p["vol_window"], min_periods=mp).std(ddof=1)}
    if panel.volume is not None:
        out["liquidity"] = np.log((c * panel.volume).rolling(p["vol_window"], min_periods=mp).median())
    return {k: v.replace([np.inf, -np.inf], np.nan) for k, v in out.items()}


def evaluate(f: pd.DataFrame, fwd: pd.DataFrame, rebalance: int, q: int) -> pd.DataFrame:
    rows = []
    for i in range(0, len(f.index), rebalance):
        d = f.index[i]
        s, y = f.loc[d], fwd.loc[d]
        ok = s.notna() & y.notna()
        if ok.sum() < max(3, q):
            continue
        rho = sps.spearmanr(s[ok], y[ok]).statistic
        ranks = s[ok].rank(method="first")
        bucket = np.ceil(ranks / len(ranks) * q).astype(int)
        rows.append({"session": pd.Timestamp(d).date().isoformat(), "n": int(ok.sum()),
                     "ic": float(rho) if np.isfinite(rho) else None,
                     "spread": float(y[ok][bucket == q].mean() - y[ok][bucket == 1].mean())})
    return pd.DataFrame(rows, columns=["session", "n", "ic", "spread"])


def _t(x: pd.Series) -> float | None:
    x = x.dropna().astype(float)
    sd = float(x.std(ddof=1)) if len(x) > 1 else 0.0
    return float(x.mean() / (sd / math.sqrt(len(x)))) if len(x) > 1 and sd > 0 else None


def long_short(f: pd.DataFrame, r: pd.DataFrame) -> pd.Series:
    """Daily return of top-minus-bottom tercile by the previous session's factor value (causal)."""
    prev = f.shift(1)
    out = {}
    for d in r.index:
        s, y = prev.loc[d], r.loc[d]
        ok = s.notna() & y.notna()
        if ok.sum() < 3:
            continue
        k = max(1, int(ok.sum()) // 3)
        order = s[ok].sort_values()
        out[d] = float(y[ok][order.index[-k:]].mean() - y[ok][order.index[:k]].mean())
    return pd.Series(out, dtype=float)


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: Any) -> EngineResult:
    if p["skip"] >= p["lookback"]:
        raise ValueError("skip must be smaller than lookback")
    if not p["horizons"]:
        raise ValueError("give at least one horizon")
    fp = factor_panels(panel, p)
    r = panel.returns()
    ic_rows, series = [], {}
    for h in sorted({int(x) for x in p["horizons"]}):
        fwd = forward_returns(panel, h)
        for name, f in fp.items():
            ev = evaluate(f, fwd, p["rebalance"], p["quantiles"])
            series[f"{name}_h{h}"] = ev
            ic_rows.append({"factor": name, "horizon": h, "points": len(ev),
                            "ic_mean": float(ev["ic"].dropna().mean()) if ev["ic"].notna().any() else None,
                            "ic_t": _t(ev["ic"]) if len(ev) else None,
                            "ic_hit_rate": float((ev["ic"].dropna() > 0).mean()) if ev["ic"].notna().any() else None,
                            "spread_mean": float(ev["spread"].mean()) if len(ev) else None,
                            "overlap": "overlapping (t overstated)" if h > p["rebalance"] else "non-overlapping"})
    ic = pd.DataFrame(ic_rows)
    stacked = pd.DataFrame({k: v.stack(future_stack=True) for k, v in fp.items()}).dropna()
    corr = stacked.rank().corr() if len(stacked) > 3 else pd.DataFrame()
    ls = pd.DataFrame({k: long_short(v, r) for k, v in fp.items()})
    ls["market_equal_weight"] = r.mean(axis=1, skipna=False).reindex(ls.index)
    X = ls.dropna()
    exp_rows = []
    for sec in panel.securities:
        y = r[sec].reindex(X.index)
        ok = y.notna()
        if ok.sum() < max(30, X.shape[1] + 5):
            exp_rows.append({"security": sec, "note": f"only {int(ok.sum())} complete rows"})
            continue
        A = np.column_stack([np.ones(int(ok.sum())), X[ok].to_numpy()])
        yy = y[ok].to_numpy()
        beta, *_ = np.linalg.lstsq(A, yy, rcond=None)
        resid = yy - A @ beta
        exp_rows.append({"security": sec, "alpha_daily": float(beta[0]),
                         **{f"beta_{c}": float(b) for c, b in zip(X.columns, beta[1:])},
                         "r2": float(1 - resid.var() / yy.var()) if yy.var() > 0 else None, "rows": int(ok.sum())})
    best = ic.loc[ic["ic_mean"].abs().idxmax()] if ic["ic_mean"].notna().any() else None
    summary = {"factors": ", ".join(fp), "horizons": ", ".join(str(int(h)) for h in sorted(set(p["horizons"]))),
               "evaluation_points": int(ic["points"].max()) if len(ic) else 0,
               "strongest_factor": None if best is None else f"{best['factor']} h{int(best['horizon'])}",
               "strongest_ic_mean": None if best is None else float(best["ic_mean"]),
               "strongest_ic_t": None if best is None else best["ic_t"],
               "withheld_returns_in_panel": int(panel.withheld.to_numpy(dtype=bool).sum()),
               "note": "descriptive association; not a tradable result"}
    cum = (1 + ls.fillna(0)).cumprod()
    cum.index = pd.Index([pd.Timestamp(d).date().isoformat() for d in cum.index], name="session")
    return EngineResult(summary, {"ic_summary": ic, "factor_rank_correlation": corr, "exposures": pd.DataFrame(exp_rows),
                                  "long_short_cumulative": cum,
                                  **{f"ic_series_{k}": v.set_index("session") for k, v in series.items() if len(v)}})


__all__ = ["SPEC", "run", "factor_panels", "evaluate", "long_short", "FACTORS"]
