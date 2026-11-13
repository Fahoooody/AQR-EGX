"""Transparent baseline forecasters (labelled controls, ``EvidenceStatus.BASELINE``).

Input is one security's close series indexed by trading session. Pass it on the
*market* session calendar (e.g. a column of ``marketdata.close_panel``) so missing bars
are NaN and "h sessions" means h market sessions; if ``sessions`` is given the series is
reindexed onto it. Every function first truncates the series to sessions
``<= anchor_session``, so rows after the anchor can never influence a forecast.

Common abstention rules (-> ``EvidenceStatus.UNSUPPORTED`` with a reason):

* stale anchor: no valid close *at* the anchor session (last bar older than the anchor);
* fewer than ``min_history`` valid closes up to the anchor.

Quantile-support rule (``supported_levels``): a level ``tau`` is reported only if the
effective independent sample ``n_eff`` satisfies ``n_eff * min(tau, 1-tau) >= 1``, i.e.
at least one effective observation is expected beyond it. So q05/q95 need ``n_eff >= 20``,
q25/q75 need ``n_eff >= 4``; below 4 the model abstains (a lone median is not offered as
a distribution). For overlapping h-session windows ``n_eff = floor(n_windows / h)``.
"""
from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal
from statistics import NormalDist
from typing import Any, Sequence

import numpy as np
import pandas as pd

from egxlab.contracts import EvidenceStatus, ForecastDistribution, ForecastTarget, Origin, content_hash

LEVELS = (0.05, 0.25, 0.50, 0.75, 0.95)
MIN_EFF_FOR_ANY = 4


def qkey(tau: float) -> str:
    return f"q{int(round(tau * 100)):02d}"


def supported_levels(n_eff: int, levels: Sequence[float] = LEVELS) -> list[float]:
    """Levels backed by the sample under the ``n_eff * min(tau,1-tau) >= 1`` rule."""
    if n_eff < MIN_EFF_FOR_ANY:
        return []
    return [t for t in levels if n_eff * min(t, 1 - t) >= 1 - 1e-12]


def _prepare(close: pd.Series, anchor_session: date, sessions: Sequence[date] | None) -> pd.Series:
    s = close.copy()
    s.index = [pd.Timestamp(d).date() for d in s.index]
    s = s[~s.index.duplicated(keep="last")].sort_index()
    if sessions is not None:
        s = s.reindex(sorted(sessions))
    s = s[[d <= anchor_session for d in s.index]].astype(float)
    return s.where(s > 0)


def _build(*, model: str, params: dict[str, Any], security_id: str, anchor_session: date, anchor_price: float | None,
           horizon: int, issued_at: datetime, info_cutoff: datetime, origin: Origin, quantiles: dict[str, float] | None = None,
           mean: float | None = None, label: str | None = None, sample_size: int | None = None,
           abstain: str | None = None) -> ForecastDistribution:
    model_id = f"baseline.{model}.v1"
    cfg_hash = content_hash(params)
    ap = None if anchor_price is None else Decimal(repr(anchor_price))
    qs = {} if abstain else (quantiles or {})
    mv = None if abstain else mean
    lbl = None if abstain else label
    fid = "fc_" + content_hash([
        model_id, cfg_hash, security_id, anchor_session, horizon,
        issued_at, info_cutoff, origin, ap, qs, mv, lbl, sample_size, abstain,
    ])[:24]
    return ForecastDistribution(
        forecast_id=fid, security_id=security_id, issued_at=issued_at, info_cutoff=info_cutoff,
        anchor_session=anchor_session, anchor_price=ap,
        target=ForecastTarget.PRICE, horizon_sessions=horizon, model_id=model_id, model_config_hash=cfg_hash,
        quantiles=qs, mean=mv,
        interval_label=lbl,
        evidence_status=EvidenceStatus.UNSUPPORTED if abstain else EvidenceStatus.BASELINE,
        origin=origin, abstain_reason=abstain, sample_size=sample_size)


def _common(close, security_id, anchor_session, horizon, issued_at, info_cutoff, origin, sessions, model, params,
            min_history):
    if horizon < 1:
        raise ValueError("horizon_sessions >= 1")
    s = _prepare(close, anchor_session, sessions)
    kw = dict(model=model, params=params, security_id=security_id, anchor_session=anchor_session, horizon=horizon,
              issued_at=issued_at, info_cutoff=info_cutoff, origin=origin)
    valid = s.dropna()
    if valid.empty or valid.index[-1] != anchor_session:
        last = valid.index[-1].isoformat() if not valid.empty else "none"
        return s, None, _build(**kw, anchor_price=None, abstain=f"stale anchor: last valid close {last} < anchor {anchor_session}")
    p0 = float(valid.iloc[-1])
    if len(valid) < min_history:
        return s, p0, _build(**kw, anchor_price=p0, sample_size=len(valid),
                             abstain=f"insufficient history: {len(valid)} valid closes < min_history {min_history}")
    return s, p0, kw


def no_change(close: pd.Series, *, security_id: str, anchor_session: date, horizon_sessions: int, issued_at: datetime,
              info_cutoff: datetime, origin: Origin, sessions: Sequence[date] | None = None) -> ForecastDistribution:
    """Random-walk control: median price at ``t+h`` = anchor close. Only q50 is reported -
    this model has no dispersion estimate, so no interval is claimed. ``mean`` is left
    undefined (under a multiplicative random walk the mean differs from the median)."""
    params = {"model": "no_change", "horizon_sessions": horizon_sessions, "target": "PRICE"}
    s, p0, kw = _common(close, security_id, anchor_session, horizon_sessions, issued_at, info_cutoff, origin, sessions,
                        "no_change", params, min_history=1)
    if isinstance(kw, ForecastDistribution):
        return kw
    return _build(**kw, anchor_price=p0, quantiles={"q50": p0}, sample_size=1,
                  label="point forecast: median = anchor close (no interval)")


def h_session_log_returns(s: pd.Series, h: int) -> np.ndarray:
    """Overlapping log(P[t+h]/P[t]) over calendar positions, both ends valid."""
    lp = np.log(s.to_numpy(dtype=float))
    r = lp[h:] - lp[:-h] if len(lp) > h else np.array([])
    return r[~np.isnan(r)]


def empirical(close: pd.Series, *, security_id: str, anchor_session: date, horizon_sessions: int, issued_at: datetime,
              info_cutoff: datetime, origin: Origin, min_history: int = 120, sessions: Sequence[date] | None = None
              ) -> ForecastDistribution:
    """Anchor close x exp(empirical quantiles of the security's own h-session log returns).

    Overlapping windows up to the anchor; effective independent sample ``n_eff =
    floor(n_windows / h)`` drives the quantile-support rule. Assumes the past return
    distribution (unconditional, all regimes in the window pooled) is representative of
    the next ``h`` sessions. Quantiles: numpy linear interpolation (Hyndman-Fan type 7).
    """
    h = horizon_sessions
    params = {"model": "empirical", "horizon_sessions": h, "min_history": min_history, "levels": list(LEVELS),
              "quantile_method": "linear", "support_rule": "n_eff*min(tau,1-tau)>=1; n_eff>=4", "target": "PRICE"}
    s, p0, kw = _common(close, security_id, anchor_session, h, issued_at, info_cutoff, origin, sessions, "empirical",
                        params, min_history)
    if isinstance(kw, ForecastDistribution):
        return kw
    r = h_session_log_returns(s, h)
    n_eff = len(r) // h
    levels = supported_levels(n_eff)
    if not levels:
        return _build(**kw, anchor_price=p0, sample_size=len(r),
                      abstain=f"insufficient effective sample: {len(r)} overlapping {h}-session windows, n_eff={n_eff} < {MIN_EFF_FOR_ANY}")
    qv = np.quantile(r, levels)
    quantiles = {qkey(t): p0 * math.exp(v) for t, v in zip(levels, qv)}
    kind = "central 90% predictive interval" if 0.05 in levels else "central 50% interval only (q05/q95 unsupported)"
    label = f"{kind} (empirical {h}-session log returns, overlapping n={len(r)}, effective independent ~n/h={n_eff})"
    return _build(**kw, anchor_price=p0, quantiles=quantiles, label=label, sample_size=len(r))


def drift_vol(close: pd.Series, *, security_id: str, anchor_session: date, horizon_sessions: int, issued_at: datetime,
              info_cutoff: datetime, origin: Origin, lookback: int = 250, min_history: int = 120,
              use_drift: bool = True, sessions: Sequence[date] | None = None) -> ForecastDistribution:
    """Lognormal control: 1-session log returns over the trailing ``lookback`` calendar
    sessions are assumed i.i.d. Normal(mu, sigma^2), so
    ``log P[t+h] ~ N(log P[t] + h*mu, h*sigma^2)``. Only returns between consecutive
    sessions with valid closes are used (gaps are skipped, not bridged). ``mean`` is the
    lognormal conditional mean ``P exp(h mu + h sigma^2 / 2)``. Ignores fat tails,
    volatility clustering and price limits; quantile support uses ``n_eff`` = number of
    1-session returns.
    """
    h = horizon_sessions
    params = {"model": "drift_vol", "horizon_sessions": h, "lookback": lookback, "min_history": min_history,
              "use_drift": use_drift, "levels": list(LEVELS), "target": "PRICE"}
    s, p0, kw = _common(close, security_id, anchor_session, h, issued_at, info_cutoff, origin, sessions, "drift_vol",
                        params, min_history)
    if isinstance(kw, ForecastDistribution):
        return kw
    r = h_session_log_returns(s.iloc[-(lookback + 1):], 1)
    levels = supported_levels(len(r))
    if len(r) < 2 or not levels:
        return _build(**kw, anchor_price=p0, sample_size=len(r),
                      abstain=f"insufficient 1-session returns in lookback: {len(r)}")
    mu = float(np.mean(r)) if use_drift else 0.0
    sd = float(np.std(r, ddof=1))
    nd = NormalDist()
    quantiles = {qkey(t): p0 * math.exp(h * mu + nd.inv_cdf(t) * sd * math.sqrt(h)) for t in levels}
    kind = "central 90% predictive interval" if 0.05 in levels else "central 50% interval only (q05/q95 unsupported)"
    label = (f"{kind} (lognormal, trailing {len(r)} 1-session returns, "
             f"mu={mu:.6g}, sigma={sd:.6g}, i.i.d. normal assumption)")
    return _build(**kw, anchor_price=p0, quantiles=quantiles, mean=p0 * math.exp(h * mu + h * sd * sd / 2),
                  label=label, sample_size=len(r))


__all__ = ["LEVELS", "supported_levels", "qkey", "no_change", "empirical", "drift_vol", "h_session_log_returns"]
