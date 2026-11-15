"""Monte Carlo Simulation and Risk Engine (DR-011, roadmap phase 4).

Portfolio wealth paths from one of three explicitly labelled generators:

* ``historical_block``: HISTORICAL SCENARIOS. Whole cross-sections (all assets on the same session) are resampled in
  blocks of geometric length (mean ``block_len``; the stationary bootstrap of ``research.stats``, restricted here so a
  block never crosses a gap, a withheld return or the end of the sample: each block lies inside one maximal run of
  sessions where every asset's return is usable, ``panel.valid_blocks``). Missing or masked intervals are never filled
  and never concatenated into false adjacency within a block; joins BETWEEN blocks are the bootstrap's assumption.
* ``parametric_normal`` / ``parametric_t``: PARAMETRIC ASSUMPTIONS. i.i.d. multivariate normal or Student-t (scaled
  to the same covariance) log returns with the mean and covariance estimated on complete usable rows. Volatility
  clustering and regime changes are not modeled.

Neither is risk-neutral pricing: these are real-world scenario distributions of research data, not prices.

Portfolio: target weights (equal or custom) plus a cash weight earning ``cash_rate_annual``; buy-and-hold or periodic
rebalancing back to target, each rebalance paying the modeled fee per traded asset and the assumed spread/slippage on
turnover. Outputs: wealth percentile bands per step, terminal and maximum-drawdown distributions, breach frequencies,
VaR/ES (historical 1-session, simulated horizon), historical worst-window and parametric stresses, and dependence
checks (correlation, return and squared-return autocorrelation) of simulated versus historical. ``n_paths x horizon x
assets`` is bounded.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "montecarlo-risk/2"
MAX_CELLS = 20_000_000
PPY = 252

SPEC = EngineSpec(
    name="montecarlo", version=VERSION, title="Monte Carlo simulation and risk engine",
    summary=("Seeded portfolio wealth paths from gap-respecting block bootstrap (historical scenarios) or parametric "
             "normal/t assumptions; bands, drawdowns, breach frequencies, VaR/ES, stresses and dependence checks."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("method", "choice", "historical_block", "scenario generator",
                  choices=("historical_block", "parametric_normal", "parametric_t")),
        ParamSpec("horizon", "int", 60, "sessions simulated", 1, 1260),
        ParamSpec("n_paths", "int", 2000, "simulated paths", 100, 50_000),
        ParamSpec("block_len", "float", 10.0, "mean block length (historical_block)", 1.0, 250.0),
        ParamSpec("t_df", "float", 5.0, "Student-t degrees of freedom (parametric_t)", 2.5, 100.0),
        ParamSpec("weights", "choice", "equal", "target weights", choices=("equal", "custom")),
        ParamSpec("custom_weights", "list_float", [], "custom weights in the panel's security order", 0.0, 1.0),
        ParamSpec("cash_weight", "float", 0.0, "share held in cash (asset weights scaled to the rest)", 0.0, 1.0),
        ParamSpec("rebalance", "choice", "buy_and_hold", "rebalancing policy", choices=("buy_and_hold", "periodic")),
        ParamSpec("rebalance_every", "int", 20, "sessions between rebalances (periodic)", 1, 250),
        ParamSpec("initial_value", "float", 1_000_000.0, "starting portfolio value (EGP)", 1_000.0, 1e10),
        ParamSpec("drawdown_threshold", "float", 0.2, "breach: maximum drawdown at least this", 0.01, 0.99),
        ParamSpec("loss_threshold", "float", 0.1, "breach: terminal loss at least this", 0.0, 0.99),
        ParamSpec("var_level", "float", 0.95, "VaR/ES confidence level", 0.8, 0.999),
        ParamSpec("stress_vol_multiplier", "float", 2.0, "parametric stress: volatility multiplier", 1.0, 10.0),
        ParamSpec("stress_correlation", "float", 0.9, "parametric stress: common correlation", 0.0, 0.99),
    ),
    uses_costs=True, min_assets=1,
    limitations=(
        "Simulated frequencies are properties of the chosen generator and sample, not probabilities of real outcomes.",
        "Historical scenarios resample the panel's own usable sessions (survivorship and the sample's regime included); "
        "parametric scenarios are i.i.d. assumptions. Neither is risk-neutral derivative pricing.",
        "Rebalancing costs are the modeled fee per traded asset plus ASSUMED spread/slippage; no market impact.",
        "Row inclusion in historical scenarios is non-uniform near gaps: the first rows after each gap (a run's start) are "
        "drawn less often, the first at about 1/block_len of the rate of rows deep inside the run, recovering over about "
        "block_len rows; all later rows, including a run end, share one higher rate. Blocks are truncated at the run end "
        "and the sampling scheme is unchanged. The share of the sample affected grows with block_len times the number "
        "of runs.",
        "parametric_t: the exponential of a Student-t log return has no finite mean for any degrees of freedom, so the "
        "mean terminal return and the mean wealth band are not an expectation and are not reported (null); the median, "
        "percentiles, drawdowns, breach frequencies and VaR/ES are still reported.",
        "Stress conventions: the historical worst window is the daily-rebalanced return of the whole portfolio at its "
        "target weights, with cash earning nothing and no rebalancing costs; the parametric stress sums weighted log "
        "returns over the horizon, ignoring drift and cash (and the cash rate), and takes a normal 2.326-sigma fall.",
        "VaR/ES are empirical: VaR is the linearly interpolated (1 - level) quantile of the returns, and ES is the mean "
        "of all returns at or below it; an observation tied with the quantile is included (the quantile position "
        "(n-1)(1-level) is snapped to an integer within 1e-9 so that floating-point rounding of 1 - level cannot drop "
        "it). Non-finite returns are refused.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "AVAILABLE only on SUITABLE_LIMITED staged panels (none in the v11 "
                                                "home: BLOCKING DATE_CONFLICT)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="simulation",
    purpose=("What is the distribution of a portfolio's outcome under the stated process assumptions, and how wide is it?"),
    comparable=())


# --------------------------------------------------------------------------------------------- scenario generators
def run_respecting_indices(runs: list[tuple[int, int]], horizon: int, block_len: float, n_paths: int,
                           rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Row indices (n_paths x horizon) of a stationary bootstrap whose blocks stay inside one run [start, end], and a
    boolean array marking where a new block starts (the only places rows from different times are joined)."""
    if not runs:
        raise ValueError("no usable run of sessions (every row has a gap or a withheld return)")
    rows = np.concatenate([np.arange(a, b + 1) for a, b in runs])
    run_end = np.concatenate([np.full(b - a + 1, b) for a, b in runs])
    p = 1.0 / block_len
    idx = np.empty((n_paths, horizon), dtype=np.int64)
    new = np.zeros((n_paths, horizon), dtype=bool)
    for k in range(n_paths):
        t = 0
        while t < horizon:
            j = rng.integers(0, len(rows))
            start, end = int(rows[j]), int(run_end[j])
            length = min(int(rng.geometric(p)), end - start + 1, horizon - t)
            idx[k, t:t + length] = np.arange(start, start + length)
            new[k, t] = True
            t += length
    return idx, new


def complete_rows(panel: ResearchPanel) -> np.ndarray:
    r = panel.returns().to_numpy(dtype=float)
    return r[~np.isnan(r).any(axis=1)]


def scenarios(panel: ResearchPanel, p: dict[str, Any], rng: np.random.Generator) -> tuple[np.ndarray, dict[str, Any]]:
    """Simple returns (n_paths x horizon x assets) and a description of the generator."""
    n_assets = len(panel.securities)
    if p["method"] == "historical_block":
        runs = panel.valid_blocks()
        idx, new = run_respecting_indices(runs, p["horizon"], p["block_len"], p["n_paths"], rng)
        r = panel.returns().to_numpy(dtype=float)
        return r[idx], {"label": "HISTORICAL SCENARIOS (gap-respecting synchronized block bootstrap)",
                        "usable_runs": len(runs), "usable_rows": int(sum(b - a + 1 for a, b in runs)),
                        "mean_block_len": p["block_len"], "joins_per_path": float(new.sum(axis=1).mean())}
    hist = complete_rows(panel)
    if len(hist) < max(30, 2 * n_assets):
        raise ValueError(f"only {len(hist)} complete usable rows: too few to estimate a covariance")
    lr = np.log1p(hist)
    mu, cov = lr.mean(axis=0), np.cov(lr, rowvar=False).reshape(n_assets, n_assets)
    z = rng.multivariate_normal(np.zeros(n_assets), cov, size=(p["n_paths"], p["horizon"]))
    if p["method"] == "parametric_t":
        df = p["t_df"]
        s = rng.chisquare(df, size=(p["n_paths"], p["horizon"], 1)) / df
        z = z / np.sqrt(s) * math.sqrt((df - 2) / df)                     # same covariance as the normal
    return np.expm1(mu + z), {"label": f"PARAMETRIC ASSUMPTION ({p['method']}, i.i.d. log returns)",
                              "estimation_rows": len(hist), "mean_log_return": mu.tolist(),
                              "vol_ann": (np.sqrt(np.diag(cov)) * math.sqrt(PPY)).tolist()}


# --------------------------------------------------------------------------------------------- portfolio paths
def target_weights(panel: ResearchPanel, p: dict[str, Any]) -> np.ndarray:
    n = len(panel.securities)
    if p["weights"] == "equal":
        w = np.full(n, 1.0 / n)
    else:
        w = np.asarray(p["custom_weights"], dtype=float)
        if len(w) != n:
            raise ValueError(f"custom_weights needs {n} values (one per security, in panel order)")
        if w.sum() <= 0:
            raise ValueError("custom weights must sum to a positive number")
        w = w / w.sum()
    return w * (1 - p["cash_weight"])


def wealth_paths(R: np.ndarray, w: np.ndarray, p: dict[str, Any], cost: CostAssumptions,
                 *, order_cost_fn: Any = None) -> tuple[np.ndarray, dict]:
    """Wealth (n_paths x horizon+1) for target weights ``w`` (cash = 1 - sum w) under the rebalancing policy.
    A rebalance pays the fee per traded asset plus (spread + slippage) on turnover; cash earns the assumed rate."""
    n_paths, h, _ = R.shape
    bps = (cost.spread_bps + cost.slippage_bps) / 1e4
    if order_cost_fn is not None:
        c0_fee = sum(float(order_cost_fn(float(wj * p["initial_value"]))) for wj in w if wj > 0)
    else:
        fixed, buy_r, sell_r, min_f, max_f = cost.order_fee_terms()
        c0_fee = 0.0
        for wj in w:
            if wj > 0:
                f0 = max(fixed + buy_r * float(wj * p["initial_value"]), min_f)
                if max_f is not None:
                    f0 = min(f0, max_f)
                c0_fee += f0
    c0 = c0_fee + bps * float(w.sum()) * p["initial_value"]                   # buying the initial allocation from cash
    v0 = p["initial_value"] - c0
    hold = np.tile(w * v0, (n_paths, 1))
    cash = np.full(n_paths, v0 * (1 - w.sum()))
    daily_cash = (1 + cost.cash_rate_annual) ** (1 / PPY) - 1
    out = np.empty((n_paths, h + 1))
    out[:, 0] = v0
    paid = np.full(n_paths, c0)
    for t in range(h):
        hold = hold * (1 + R[:, t, :])
        cash = cash * (1 + daily_cash)
        total = hold.sum(axis=1) + cash
        if p["rebalance"] == "periodic" and (t + 1) % p["rebalance_every"] == 0 and t + 1 < h:
            diff = total[:, None] * w[None, :] - hold
            traded = np.abs(diff) > 1e-9 * np.maximum(total[:, None], 1.0)
            if order_cost_fn is not None:
                fee_step = np.array([
                    sum(float(order_cost_fn(abs(float(diff[i, j])))) for j in range(diff.shape[1]) if traded[i, j])
                    for i in range(n_paths)
                ], dtype=float)
            else:
                rates = np.where(diff >= 0.0, buy_r, sell_r)
                per_order = np.maximum(fixed + rates * np.abs(diff), min_f)
                if max_f is not None:
                    per_order = np.minimum(per_order, max_f)
                fee_step = np.where(traded, per_order, 0.0).sum(axis=1)
            c = fee_step + bps * np.abs(diff).sum(axis=1)
            after = total - c
            hold = after[:, None] * w[None, :]
            cash = after * (1 - w.sum())
            paid += c
            total = after
        out[:, t + 1] = total
    return out, {"rebalance_costs_mean": float(paid.mean()), "rebalance_costs_p95": float(np.percentile(paid, 95))}


def max_drawdowns(W: np.ndarray) -> np.ndarray:
    return 1 - (W / np.maximum.accumulate(W, axis=1)).min(axis=1)


def var_es(x: np.ndarray, level: float) -> tuple[float, float]:
    """Loss-positive VaR and ES of returns ``x`` at ``level`` (empirical; ES = mean loss at or beyond VaR)."""
    x = np.asarray(x, dtype=float)
    if not np.all(np.isfinite(x)):
        # Refused rather than excluded: callers feed complete historical rows or simulated terminals, so a non-finite
        # value means an overflow or bad input, and silently dropping it would understate the tail.
        raise ValueError("VaR/ES input contains a non-finite value (NaN or inf)")
    q = float(np.quantile(x, 1 - level))
    # Convention: the tail is every observation at or below the interpolated quantile, ties included. 1 - level is not
    # exact in floating point (1 - 0.8 = 0.19999999999999996), so the interpolated q can land ~1e-17 below an
    # observation that sits exactly on the quantile and a bare ``x <= q`` would drop it. The tail is therefore counted
    # in index space (scale-free, outliers cannot widen it): quantile position pos = (n-1)(1-level), snapped to an
    # integer when within 1e-9 of one; with k = floor(pos) the cut is the order statistic x_(k), and the tail is every
    # observation <= x_(k), so all ties with it are included. Without floating-point trouble this equals ``x <= q``:
    # linear interpolation puts q in [x_(k), x_(k+1)], and q equals x_(k+1) only when pos is an integer (then k = pos
    # and q = x_(k)) or when x_(k+1) = x_(k) (T-031 DEFECT-1).
    pos = (len(x) - 1) * (1 - level)
    if abs(pos - round(pos)) < 1e-9:
        pos = float(round(pos))
    tail = x[x <= np.sort(x)[int(math.floor(pos))]]
    return -q, (-float(tail.mean()) if len(tail) else -q)


def _acf1(x: np.ndarray) -> float | None:
    x = np.asarray(x, dtype=float)
    if len(x) < 3 or np.std(x) == 0:
        return None
    return float(np.corrcoef(x[:-1], x[1:])[0, 1])


def _acf1_runs(runs: list[np.ndarray]) -> float | None:
    """Lag-1 autocorrelation from (x_t, x_t+1) pairs taken inside each gap-free run only."""
    a = np.concatenate([r[:-1] for r in runs]) if runs else np.array([])
    b = np.concatenate([r[1:] for r in runs]) if runs else np.array([])
    if len(a) < 3 or np.std(a) == 0 or np.std(b) == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _mean_corr(m: np.ndarray) -> float | None:
    if m.ndim != 2 or m.shape[1] < 2 or len(m) < 3:
        return None
    c = np.corrcoef(m, rowvar=False)
    return float(c[np.triu_indices_from(c, 1)].mean())


def stresses(panel: ResearchPanel, w: np.ndarray, p: dict[str, Any]) -> list[dict[str, Any]]:
    """The worst historical ``horizon``-session portfolio windows inside gap-free runs (labelled historical), and one
    parametric shock (labelled assumption)."""
    rows = []
    rr = panel.returns().to_numpy(dtype=float)
    for a, b in panel.valid_blocks(min_len=p["horizon"]):
        seg = rr[a:b + 1] @ w
        cum = np.expm1(np.convolve(np.log1p(seg), np.ones(p["horizon"]), "valid"))
        k = int(np.argmin(cum))
        rows.append({"kind": "historical worst window", "start": panel.sessions[a + k].isoformat(),
                     "end": panel.sessions[a + k + p["horizon"] - 1].isoformat(), "portfolio_return": float(cum[k])})
    rows = sorted(rows, key=lambda r: r["portfolio_return"])[:5]
    hist = complete_rows(panel)
    n = len(w)
    if len(hist) >= max(30, 2 * n):
        sd = np.std(np.log1p(hist), axis=0, ddof=1) * p["stress_vol_multiplier"]
        corr = np.full((n, n), p["stress_correlation"]) + np.eye(n) * (1 - p["stress_correlation"])
        port_sd = math.sqrt(float(w @ (np.outer(sd, sd) * corr) @ w) * p["horizon"])
        z = 2.326
        rows.append({"kind": f"parametric assumption: vol x{p['stress_vol_multiplier']}, correlation "
                             f"{p['stress_correlation']}, a {z}-sigma fall over the horizon",
                     "start": None, "end": None, "portfolio_return": float(math.expm1(-z * port_sd))})
    return rows


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions) -> EngineResult:
    if seed is None:
        raise ValueError("a Monte Carlo run needs a seed (reproducibility)")
    n = len(panel.securities)
    if p["n_paths"] * p["horizon"] * n > MAX_CELLS:
        raise ValueError(f"n_paths x horizon x assets = {p['n_paths'] * p['horizon'] * n} exceeds the bound {MAX_CELLS}")
    rng = np.random.default_rng(seed)
    w = target_weights(panel, p)
    R, gen = scenarios(panel, p, rng)
    W, rc = wealth_paths(R, w, p, cost)
    term = W[:, -1] / p["initial_value"] - 1
    dd = max_drawdowns(W)
    qs = [5, 25, 50, 75, 95]
    bands = pd.DataFrame(np.percentile(W, qs, axis=0).T, columns=[f"p{q}" for q in qs],
                         index=pd.Index(np.arange(W.shape[1]), name="step"))
    is_t = p["method"] == "parametric_t"
    if not is_t:                       # E[exp(t log return)] is infinite: no mean is reported under parametric_t (DEFECT-3)
        bands["mean"] = W.mean(axis=0)
    lvl = p["var_level"]
    hist = complete_rows(panel)
    hist_port = hist @ w if len(hist) else np.array([])
    hv, he = var_es(hist_port, lvl) if len(hist_port) >= 20 else (None, None)
    rr = panel.returns().to_numpy(dtype=float)
    runs = [rr[a:b + 1] @ w for a, b in panel.valid_blocks(min_len=3)]          # lag pairs never cross a gap
    sv, se = var_es(term, lvl)
    sim_rows = R.reshape(-1, n)
    k = min(200, len(R))
    sq = [_acf1((R[i] @ w) ** 2) for i in range(k)] if p["horizon"] > 2 else []
    dep = {"hist_mean_pairwise_corr": _mean_corr(hist), "sim_mean_pairwise_corr": _mean_corr(sim_rows[:200_000]),
           "hist_port_acf1": _acf1_runs(runs), "hist_port_sq_acf1": _acf1_runs([x ** 2 for x in runs]),
           "sim_port_sq_acf1": float(np.mean([x for x in sq if x is not None])) if any(x is not None for x in sq) else None}
    summary = {"generator": gen["label"], "horizon": p["horizon"], "n_paths": p["n_paths"],
               "terminal_return_mean": None if is_t else float(term.mean()), "terminal_return_p5": float(np.percentile(term, 5)),
               "terminal_return_p50": float(np.percentile(term, 50)), "terminal_return_p95": float(np.percentile(term, 95)),
               "max_drawdown_p50": float(np.percentile(dd, 50)), "max_drawdown_p95": float(np.percentile(dd, 95)),
               "breach_drawdown_freq": float((dd >= p["drawdown_threshold"]).mean()),
               "breach_terminal_loss_freq": float((term <= -p["loss_threshold"]).mean()),
               "sim_horizon_var": sv, "sim_horizon_es": se, "hist_1session_var": hv, "hist_1session_es": he,
               "sim_1session_var": var_es(R[:, 0, :] @ w, lvl)[0], "var_level": lvl, **rc,
               **{f"dep_{x}": v for x, v in dep.items()},
               "frequencies_note": "simulated frequencies under the stated generator; not real-world probabilities",
               "pricing_note": "real-world scenarios; not risk-neutral pricing"}
    if is_t:
        summary["terminal_return_mean_note"] = ("not reported: the mean of exp(t-distributed log return) is infinite, "
                                                "so a sample mean is not an expectation; see the median and percentiles")
    grid = np.linspace(0.01, 0.99, 99)
    tq = pd.DataFrame({"terminal_return": np.quantile(term, grid), "max_drawdown": np.quantile(dd, grid)},
                      index=pd.Index(np.round(grid, 2), name="quantile"))
    return EngineResult(summary, {"wealth_bands": bands, "terminal_quantiles": tq,
                                  "stresses": pd.DataFrame(stresses(panel, w, p)), "generator": gen,
                                  "weights": {s: float(x) for s, x in zip(panel.securities, w)}})


__all__ = ["SPEC", "run", "run_respecting_indices", "scenarios", "wealth_paths", "var_es", "max_drawdowns",
           "target_weights", "stresses"]
