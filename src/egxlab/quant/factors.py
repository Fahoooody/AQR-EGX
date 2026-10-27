"""Factor evaluation and exposures (DR-011, roadmap phase 7) on close-only panels.

Factors are computed for each session from closes (and volume) known at that session's close only:

* ``momentum``: log return over ``lookback`` sessions ending ``skip`` sessions ago;
* ``reversal``: minus the log return over the last ``reversal_window`` sessions;
* ``low_volatility``: minus the standard deviation of the last ``vol_window`` usable daily returns;
* ``liquidity``: log of the median close x volume over ``vol_window`` sessions (NULL volume stays missing).

Evaluation at every ``rebalance``-th session: Spearman rank IC against the forward return over each horizon in
``horizons`` (compounded from usable one-session returns only; a forward window with a gap or mask is excluded), the
top-minus-bottom quantile spread, IC mean, t-statistic, hit rate and factor rank correlations.

**Inference.** IC series sampled every ``rebalance`` sessions overlap whenever ``h > rebalance``, which inflates an iid
t-statistic. Both are reported: the iid t (``ic_t``) and a Newey–West (Bartlett-kernel) HAC t (``ic_t_hac``) with lag
``ceil(h / rebalance) - 1`` — zero, i.e. no overlap correction, when the horizons do not overlap. p-values refer to a
zero mean IC and are **not** probabilities of profit. The factor x horizon family is declared: every combination
evaluated appears in ``ic_summary`` (a combination with too few points is kept with that fact, not dropped), and
Holm-adjusted p-values over the whole family are reported on the training window.

**Training and holdout.** The factor/horizon is chosen on the first ``train_fraction`` of sessions only; forward
windows are truncated at the split so a training IC never reads a price from the holdout. The holdout IC for that one
chosen combination is reported beside it and marked as already used: re-running this engine on the same panel reuses
the holdout, so it is one-shot evidence.

Exposures: each security's time-series beta to each factor's long-short (top minus bottom tercile by the PREVIOUS
session's factor) return and to the equal-weight market return, by OLS on complete rows. Descriptive research; no
trades, no costs.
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

VERSION = "factor-evaluation/2"
FACTORS = ("momentum", "reversal", "low_volatility", "liquidity")

SPEC = EngineSpec(
    name="factors", version=VERSION, title="Factor evaluation and exposures",
    summary=("Causal close-only factors (momentum, reversal, low volatility, liquidity): rank IC by horizon with iid and "
             "Newey–West t-statistics, quantile spreads, factor correlations and per-security exposures."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("lookback", "int", 120, "momentum lookback (sessions)", 5, 500),
        ParamSpec("skip", "int", 5, "momentum skip (sessions)", 0, 60),
        ParamSpec("reversal_window", "int", 5, "reversal window (sessions)", 1, 60),
        ParamSpec("vol_window", "int", 60, "volatility / liquidity window (sessions)", 10, 500),
        ParamSpec("horizons", "list_float", [1, 5, 20], "forward horizons (sessions)", 1, 250),
        ParamSpec("rebalance", "int", 5, "evaluate every n sessions", 1, 250),
        ParamSpec("quantiles", "int", 3, "quantile buckets for the spread", 2, 10),
        ParamSpec("train_fraction", "float", 0.7, "share of sessions used to choose the factor/horizon", 0.3, 0.95),
    ),
    uses_costs=False, min_assets=3,
    limitations=(
        "Descriptive association with later returns: no trades, costs, capacity or execution; not a strategy result.",
        "Overlapping forward windows inflate the iid t (still shown): read the HAC (Newey–West) t, which uses lag "
        "ceil(h/rebalance) - 1. No minimum-sample cut-off is imposed; a window with too few points says so.",
        "The factor/horizon is chosen on the training window only; the holdout is reported for that choice and is "
        "already used, so re-running on the same panel is not fresh evidence.",
        "Close-only factors; no fundamentals are used (no dated fundamental inputs are admitted).",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "AVAILABLE only on SUITABLE_LIMITED staged panels",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="factor",
    purpose=('Which recorded factors carry a cross-sectional relation to forward returns, and is that relation larger than sampling noise under overlapping horizons?'),
    comparable=())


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


def hac_mean(ic: pd.Series, lag: int) -> dict[str, Any]:
    """Mean IC with an iid t and a Newey–West (Bartlett) HAC t for ``lag`` lags.

    The IC series is sampled every ``rebalance`` sessions; with a forward horizon ``h > rebalance`` consecutive ICs
    share ``h - rebalance`` sessions of forward return and are positively autocorrelated, so the iid standard error is
    too small. The HAC variance of the mean is
    ``(1/T) [g0 + 2 sum_{l=1..L} (1 - l/(L+1)) gl]`` with ``gl = (1/T) sum_t d_t d_{t-l}`` and ``d_t = ic_t - mean``;
    ``lag = 0`` reduces to the heteroskedasticity-robust variance with no autocorrelation correction (and the t then
    equals the iid t up to the ddof used for its standard deviation).

    The p-value is two-sided from a Student-t with ``n - 1`` degrees of freedom and tests a **zero mean IC**; it is not
    a probability that the factor is profitable. No minimum sample size is imposed: with fewer than two points no t is
    reported, and with ``n <= lag + 1`` a note says the HAC estimate is based on fewer points than lags.
    """
    x = pd.Series(ic, dtype=float).dropna().to_numpy()
    n = len(x)
    out: dict[str, Any] = {"n": n, "lag": int(lag), "mean": float(x.mean()) if n else None, "se_iid": None,
                           "t_iid": None, "se_hac": None, "t_hac": None, "p_hac": None, "note": None}
    if n < 2:
        out["note"] = "fewer than two IC points: no t-statistic"
        return out
    d = x - x.mean()
    se_iid = float(x.std(ddof=1)) / math.sqrt(n)
    var = float(d @ d) / n
    for l in range(1, int(lag) + 1):
        if l >= n:
            break
        var += 2.0 * (1.0 - l / (lag + 1.0)) * float(d[l:] @ d[:-l]) / n
    se_hac = math.sqrt(max(var, 0.0) / n)
    out.update(se_iid=se_iid, t_iid=(out["mean"] / se_iid) if se_iid > 0 else None,
               se_hac=se_hac, t_hac=(out["mean"] / se_hac) if se_hac > 0 else None)
    if out["t_hac"] is not None:
        out["p_hac"] = float(2.0 * sps.t.sf(abs(out["t_hac"]), df=n - 1))
    if n <= int(lag) + 1:
        out["note"] = f"{n} IC points for {int(lag)} lags: the HAC estimate rests on fewer points than lags"
    return out


def overlap_lag(horizon: int, rebalance: int) -> int:
    """Newey–West lag implied by an overlapping forward horizon sampled every ``rebalance`` sessions."""
    return max(0, math.ceil(horizon / max(1, rebalance)) - 1)


def _num(x: Any) -> float | None:
    """A finite float or None: missing and non-finite values never reach the summary as NaN."""
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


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
    from statsmodels.stats.multitest import multipletests

    if p["skip"] >= p["lookback"]:
        raise ValueError("skip must be smaller than lookback")
    if not p["horizons"]:
        raise ValueError("give at least one horizon")
    fp = factor_panels(panel, p)
    r = panel.returns()
    sessions = panel.sessions
    n_train = int(len(sessions) * p["train_fraction"])
    if n_train < 2 or len(sessions) - n_train < 2:
        raise ValueError("need at least two sessions in each of the training and holdout windows")
    horizons = sorted({int(x) for x in p["horizons"]})
    ic_rows, series = [], {}
    for h in horizons:
        fwd = forward_returns(panel, h)
        # a training IC must not read a price from the holdout: drop forward windows that would cross the split
        fwd_train = fwd.iloc[:n_train].copy()
        fwd_train.iloc[max(0, n_train - h):] = np.nan
        fwd_hold = fwd.iloc[n_train:]
        lag = overlap_lag(h, p["rebalance"])
        for name, f in fp.items():
            ev = evaluate(f, fwd, p["rebalance"], p["quantiles"])
            series[f"{name}_h{h}"] = ev
            full = hac_mean(ev["ic"], lag)
            tr = hac_mean(evaluate(f.iloc[:n_train], fwd_train, p["rebalance"], p["quantiles"])["ic"], lag)
            ho = hac_mean(evaluate(f.iloc[n_train:], fwd_hold, p["rebalance"], p["quantiles"])["ic"], lag)
            ic_rows.append({"factor": name, "horizon": h, "points": len(ev),
                            "ic_mean": float(ev["ic"].dropna().mean()) if ev["ic"].notna().any() else None,
                            "ic_t": _t(ev["ic"]) if len(ev) else None,
                            "ic_t_hac": full["t_hac"], "ic_p_hac": full["p_hac"],
                            "ic_hit_rate": float((ev["ic"].dropna() > 0).mean()) if ev["ic"].notna().any() else None,
                            "spread_mean": float(ev["spread"].mean()) if len(ev) else None,
                            "hac_lag": lag, "overlap": "overlapping (iid t overstated)" if lag else "non-overlapping",
                            "train_points": tr["n"], "train_ic_mean": tr["mean"],
                            "train_ic_t_hac": tr["t_hac"], "train_ic_p_hac": tr["p_hac"],
                            "holdout_points": ho["n"], "holdout_ic_mean": ho["mean"],
                            "holdout_ic_t_hac": ho["t_hac"],
                            "inference_note": tr["note"] or ho["note"]})
    ic = pd.DataFrame(ic_rows)
    # family accounting: the searched family is every factor x horizon combination in this run
    ic["train_ic_p_holm"] = np.nan
    tested = ic["train_ic_p_hac"].notna()
    if tested.any():
        ic.loc[tested, "train_ic_p_holm"] = multipletests(ic.loc[tested, "train_ic_p_hac"].to_numpy(), method="holm")[1]
    train_ok = ic["train_ic_mean"].notna()
    best = ic.loc[ic["train_ic_mean"].abs().idxmax()] if train_ok.any() else None
    ic["selected_on_training"] = False
    if best is not None:
        ic.loc[best.name, "selected_on_training"] = True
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
    summary = {"factors": ", ".join(fp), "horizons": ", ".join(str(h) for h in horizons),
               "evaluation_points": int(ic["points"].max()) if len(ic) else 0,
               "strongest_factor": None if best is None else f"{best['factor']} h{int(best['horizon'])}",
               "strongest_ic_mean": None if best is None else _num(best["ic_mean"]),
               "strongest_ic_t": None if best is None else _num(best["ic_t"]),
               "strongest_ic_t_hac": None if best is None else _num(best["ic_t_hac"]),
               "strongest_factor_selected_on": "training window only (holdout reported once, not used to choose)",
               "strongest_train_ic_mean": None if best is None else _num(best["train_ic_mean"]),
               "strongest_train_ic_t_hac": None if best is None else _num(best["train_ic_t_hac"]),
               "strongest_train_ic_p_hac": None if best is None else _num(best["train_ic_p_hac"]),
               "strongest_train_ic_p_holm": None if best is None else _num(best["train_ic_p_holm"]),
               "strongest_holdout_ic_mean": None if best is None else _num(best["holdout_ic_mean"]),
               "strongest_holdout_ic_t_hac": None if best is None else _num(best["holdout_ic_t_hac"]),
               "train_sessions": n_train, "holdout_sessions": len(sessions) - n_train,
               "train_last_session": sessions[n_train - 1].isoformat(),
               "holdout_first_session": sessions[n_train].isoformat(),
               "search_family": (f"{len(fp)} factors x {len(horizons)} horizons = {len(ic)} combinations; "
                                 f"{int(tested.sum())} with a training HAC p; Holm-adjusted over that family"),
               "family_size": int(tested.sum()),
               "ic_lag_policy": "Newey–West lag = ceil(h/rebalance) - 1 (0 when the horizon does not overlap)",
               "holdout_note": ("the holdout is reported once, for the train-selected combination; re-running this engine "
                                "on the same panel reuses it, so it is marked as used evidence"),
               "withheld_returns_in_panel": int(panel.withheld.to_numpy(dtype=bool).sum()),
               "note": "descriptive association; p-values refer to a zero mean IC, not to profitability"}
    cum = (1 + ls.fillna(0)).cumprod()
    cum.index = pd.Index([pd.Timestamp(d).date().isoformat() for d in cum.index], name="session")
    return EngineResult(summary, {"ic_summary": ic, "factor_rank_correlation": corr, "exposures": pd.DataFrame(exp_rows),
                                  "long_short_cumulative": cum,
                                  **{f"ic_series_{k}": v.set_index("session") for k, v in series.items() if len(v)}})


__all__ = ["SPEC", "run", "factor_panels", "evaluate", "long_short", "hac_mean", "overlap_lag", "FACTORS"]
