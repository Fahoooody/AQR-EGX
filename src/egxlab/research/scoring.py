"""Forecast scoring: pinball loss, interval coverage, approximate CRPS, maturity-gated evaluation.

Forecast evaluation (does the predictive distribution match the realised value at
the target session?) is kept separate from trading evaluation (next-eligible-fill P&L).
Only *mature* forecasts are scored: a forecast anchored at session ``a`` with horizon
``h`` matures at the session ``h`` trading sessions after ``a``; it is scoreable only if
that session is ``<= as_of`` in the calendar known at ``as_of``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Mapping, Sequence

import numpy as np
import pandas as pd

from egxlab.contracts import EvidenceStatus, ForecastDistribution, ForecastTarget


def qlevel(key: str) -> float:
    """``"q05" -> 0.05``."""
    if not (key.startswith("q") and key[1:].isdigit()):
        raise ValueError(f"bad quantile key {key!r}")
    return int(key[1:]) / 100.0


def pinball_loss(y, q_pred, tau: float) -> np.ndarray | float:
    """Quantile (pinball) loss ``max(tau*(y-q), (tau-1)*(y-q))`` elementwise."""
    if not 0 < tau < 1:
        raise ValueError("tau in (0,1)")
    d = np.asarray(y, dtype=float) - np.asarray(q_pred, dtype=float)
    out = np.maximum(tau * d, (tau - 1) * d)
    return float(out) if out.ndim == 0 else out


def interval_coverage(y, lower, upper) -> dict[str, float]:
    """Empirical coverage of ``[lower, upper]`` (inclusive) and mean width, NaNs dropped."""
    y, lo, hi = (np.asarray(a, dtype=float) for a in (y, lower, upper))
    ok = ~(np.isnan(y) | np.isnan(lo) | np.isnan(hi))
    y, lo, hi = y[ok], lo[ok], hi[ok]
    if y.size == 0:
        return {"n": 0, "coverage": float("nan"), "mean_width": float("nan")}
    return {"n": int(y.size), "coverage": float(np.mean((y >= lo) & (y <= hi))), "mean_width": float(np.mean(hi - lo))}


def crps_weights(levels: Sequence[float]) -> np.ndarray:
    """Midpoint-rule weights on [0,1] for sorted quantile levels (sum to 1)."""
    t = np.asarray(sorted(levels), dtype=float)
    edges = np.concatenate([[0.0], (t[1:] + t[:-1]) / 2, [1.0]])
    return np.diff(edges)


def crps_from_quantiles(y: float, quantiles: Mapping[str, float]) -> float:
    """Approximate CRPS from a finite quantile set.

    Uses ``CRPS = 2 * integral_0^1 pinball_tau(y, Q(tau)) dtau`` with the integrand held
    piecewise constant around each available level (midpoint rule: for
    q05,q25,q50,q75,q95 the weights are .15,.225,.25,.225,.15). This ignores tail shape
    beyond the outer quantiles and is only comparable between forecasts that report the
    same quantile set. For a point forecast (q50 only) it equals ``|y - q50|`` (= the
    CRPS of a point mass).
    """
    items = sorted((qlevel(k), v) for k, v in quantiles.items())
    if not items:
        raise ValueError("no quantiles")
    w = crps_weights([t for t, _ in items])
    return float(2 * sum(wi * pinball_loss(y, q, t) for wi, (t, q) in zip(w, items)))


@dataclass
class EvaluationResult:
    as_of: date
    counts: dict[str, int]
    rows: pd.DataFrame                       # one row per scored forecast
    pinball_mean: dict[str, float] = field(default_factory=dict)
    coverage_90: dict[str, float] = field(default_factory=dict)
    coverage_50: dict[str, float] = field(default_factory=dict)
    crps_mean: float | None = None
    excluded: list[tuple[str, str]] = field(default_factory=list)   # (forecast_id, reason)


def evaluate_mature(forecasts: Sequence[ForecastDistribution], realized: pd.DataFrame | Callable[[str, date], float | None],
                    as_of: date, sessions: Sequence[date] | None = None) -> EvaluationResult:
    """Score only forecasts whose target session has matured by ``as_of``.

    ``realized`` is a ``sessions x security_id`` close panel (rows after ``as_of`` are
    ignored) or a callable ``(security_id, session) -> close | None``. ``sessions`` is
    the trading calendar; if omitted, the panel's index is used (required for a
    callable). Target session = calendar[index(anchor) + h], which must be ``<= as_of``.
    PRICE forecasts are scored on the close; LOG_RETURN on ``log(close_T / anchor_price)``;
    other targets are excluded (``unscoreable_target``). Abstained forecasts are counted,
    never scored. ``counts`` reports every exclusion reason.
    """
    if isinstance(realized, pd.DataFrame):
        panel = realized.loc[[d for d in realized.index if d <= as_of]]
        cal = sorted(d for d in (sessions if sessions is not None else panel.index) if d <= as_of)

        def get(sec: str, d: date):
            if sec not in panel.columns or d not in panel.index:
                return None
            v = panel.at[d, sec]
            return None if pd.isna(v) else float(v)
    else:
        if sessions is None:
            raise ValueError("sessions calendar required with a callable realized source")
        cal = sorted(d for d in sessions if d <= as_of)
        get = realized
    pos = {d: i for i, d in enumerate(cal)}
    counts = dict(n_input=len(forecasts), n_scored=0, n_immature=0, n_abstained=0, n_missing_realized=0,
                  n_unscoreable_target=0, n_anchor_unknown=0)
    excluded: list[tuple[str, str]] = []
    rows = []
    for f in forecasts:
        def skip(key, reason):
            counts[key] += 1
            excluded.append((f.forecast_id, reason))
        if f.evidence_status == EvidenceStatus.UNSUPPORTED or not f.quantiles:
            skip("n_abstained", "abstained/no quantiles"); continue
        if f.anchor_session not in pos:
            skip("n_anchor_unknown", "anchor session not in calendar known at as_of"); continue
        ti = pos[f.anchor_session] + f.horizon_sessions
        if ti >= len(cal):
            skip("n_immature", "target session not yet reached"); continue
        target_session = cal[ti]
        if f.target not in (ForecastTarget.PRICE, ForecastTarget.LOG_RETURN):
            skip("n_unscoreable_target", f"target {f.target.value} not scored here"); continue
        px = get(f.security_id, target_session)
        if px is None or (f.target == ForecastTarget.LOG_RETURN and not f.anchor_price):
            skip("n_missing_realized", f"no realized close at {target_session}"); continue
        y = px if f.target == ForecastTarget.PRICE else math.log(px / float(f.anchor_price))
        row = {"forecast_id": f.forecast_id, "security_id": f.security_id, "model_id": f.model_id,
               "anchor_session": f.anchor_session, "target_session": target_session, "realized": y,
               "crps_approx": crps_from_quantiles(y, f.quantiles)}
        for k, q in f.quantiles.items():
            row[f"pinball_{k}"] = pinball_loss(y, q, qlevel(k))
        if "q05" in f.quantiles and "q95" in f.quantiles:
            row["covered_90"] = float(f.quantiles["q05"] <= y <= f.quantiles["q95"])
            row["width_90"] = f.quantiles["q95"] - f.quantiles["q05"]
        if "q25" in f.quantiles and "q75" in f.quantiles:
            row["covered_50"] = float(f.quantiles["q25"] <= y <= f.quantiles["q75"])
            row["width_50"] = f.quantiles["q75"] - f.quantiles["q25"]
        rows.append(row)
        counts["n_scored"] += 1
    df = pd.DataFrame(rows)
    res = EvaluationResult(as_of, counts, df, excluded=excluded)
    if not df.empty:
        res.pinball_mean = {c[8:]: float(df[c].mean()) for c in df.columns if c.startswith("pinball_")}
        res.crps_mean = float(df["crps_approx"].mean())
        if "covered_90" in df:
            sub = df.dropna(subset=["covered_90"])
            res.coverage_90 = {"n": int(len(sub)), "coverage": float(sub["covered_90"].mean()),
                               "mean_width": float(sub["width_90"].mean())}
        if "covered_50" in df:
            sub = df.dropna(subset=["covered_50"])
            res.coverage_50 = {"n": int(len(sub)), "coverage": float(sub["covered_50"].mean()),
                               "mean_width": float(sub["width_50"].mean())}
    return res


__all__ = ["qlevel", "pinball_loss", "interval_coverage", "crps_weights", "crps_from_quantiles", "EvaluationResult",
           "evaluate_mature"]
