"""Any-pair lab (T-146 B11): cointegration and spread diagnostics for ANY two ISINs, from point-in-time lakehouse closes.

For two aligned close series (log prices): Engle-Granger (statsmodels ``coint``), Johansen trace and max-eigenvalue
tests at 5% (``coint_johansen``, constant, one lagged difference), the Kalman hedge ratio (``kalman.fit_hyperparameters``
on the first ``TRAIN_FRACTION`` of the sessions, ``filter_states`` over all of them, so each filtered beta is causal),
the OLS-spread half-life (``pairs.half_life``), a z-score of the spread with +-2 sigma bands over a stated window, a
valuation ratio (P/E and P/B of A over B) and a fundamentals scorecard side by side when fundamentals exist.
Nothing here is a trade signal: a cointegration test on a short sample is a screening diagnostic, not evidence of an edge.
Only bars at the allowed consensus tiers are used and the tiers actually used are reported.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import coint
from statsmodels.tsa.vector_ar.vecm import coint_johansen

from egxlab.lakehouse.pit import ALLOWED_TIERS, NoFundamentals, closes_asof, fundamentals_asof
from egxlab.lakehouse.store import Lakehouse
from egxlab.quant.kalman import check_regressor, filter_states, fit_hyperparameters, ols_beta
from egxlab.quant.pairs import half_life
from egxlab.quant.valuation import SCATTER
from egxlab.quant.workbench import MethodRefused

MIN_SESSIONS = 60
TRAIN_FRACTION = 0.6
BETA_RW_VAR = 1e-4       # stated, not estimated (as in the Kalman engine)
BAND = 2.0


def _johansen(la: np.ndarray, lb: np.ndarray) -> dict[str, Any]:
    r = coint_johansen(np.column_stack([la, lb]), det_order=0, k_ar_diff=1)
    trace, maxeig, cvt, cvm = r.lr1, r.lr2, r.cvt[:, 1], r.cvm[:, 1]     # column 1 = the 5% critical value

    def rank(stat, cv):
        k = 0
        while k < 2 and stat[k] > cv[k]:
            k += 1
        return k
    return {"trace": [float(x) for x in trace], "trace_crit_5pct": [float(x) for x in cvt],
            "max_eig": [float(x) for x in maxeig], "max_eig_crit_5pct": [float(x) for x in cvm],
            "rank_trace": rank(trace, cvt), "rank_max_eig": rank(maxeig, cvm)}


def _ratios(price: float, f: dict[str, float]) -> dict[str, float | None]:
    mc = price * f["shares_outstanding"] if "shares_outstanding" in f else None
    return {m: (SCATTER[m][1](mc, f) if mc is not None and set(SCATTER[m][0]) <= set(f) else None) for m in ("pe", "pb")}


def analyse_pair(a: pd.Series, b: pd.Series, *, window: int = 120, fund_a: dict[str, float] | None = None,
                 fund_b: dict[str, float] | None = None) -> dict[str, Any]:
    """Diagnostics for two close series indexed by trade date (inner-joined here); ``fund_*`` = latest PIT fields."""
    df = pd.concat({"a": a, "b": b}, axis=1, join="inner").dropna()
    n = len(df)
    if n < MIN_SESSIONS:
        raise MethodRefused(f"only {n} common sessions: at least {MIN_SESSIONS} are needed")
    if (df <= 0).any().any():
        raise MethodRefused("closes must be positive")
    if not 10 <= window <= n:
        raise MethodRefused(f"window must be between 10 and the {n} common sessions")
    la, lb = np.log(df["a"].to_numpy(float)), np.log(df["b"].to_numpy(float))
    check_regressor(lb, "log B")
    stat, p, crit = coint(la, lb)
    train_n = int(n * TRAIN_FRACTION)
    x = lb - float(np.mean(lb[:train_n]))
    pb0 = ols_beta(la[:train_n], x[:train_n])
    prior = (float(np.mean(la[:train_n] - pb0 * x[:train_n])), pb0)
    fit = fit_hyperparameters(la[:train_n], x[:train_n], BETA_RW_VAR, prior)
    beta = filter_states(la, x, BETA_RW_VAR, fit["params"], prior)["beta_filtered"]
    ols = ols_beta(la, lb)
    spread = la - ols * lb
    w = spread[-window:]
    z = (w - w.mean()) / w.std(ddof=1) if w.std(ddof=1) > 0 else np.full(len(w), np.nan)
    out: dict[str, Any] = {
        "sessions": n, "first_date": pd.Timestamp(df.index[0]).date().isoformat(), "last_date": pd.Timestamp(df.index[-1]).date().isoformat(),
        "engle_granger": {"statistic": float(stat), "p_value": float(p), "crit_5pct": float(crit[1]),
                          "cointegrated_5pct": bool(p < 0.05)},
        "johansen": _johansen(la, lb),
        "kalman": {"beta_filtered_last": float(beta[-1]), "beta_filtered": [float(v) for v in beta],
                   "prior_beta_ols_train": pb0, "sigma_obs2": fit["sigma_obs2"], "converged": fit["converged"],
                   "train_sessions": train_n, "beta_rw_var": BETA_RW_VAR},
        "ols_hedge_ratio": ols, "half_life_sessions": half_life(spread),
        "z_spread": {"window": window, "z_last": None if np.isnan(z[-1]) else float(z[-1]), "band": BAND,
                     "outside_band": bool(abs(z[-1]) > BAND) if np.isfinite(z[-1]) else None,
                     "lower_band_spread": float(w.mean() - BAND * w.std(ddof=1)),
                     "upper_band_spread": float(w.mean() + BAND * w.std(ddof=1))},
        "status": "SCREENING DIAGNOSTIC (not a trade signal or an investment edge)"}
    if fund_a is None or fund_b is None:
        out["valuation_ratio"] = out["scorecard"] = "UNKNOWN: fundamentals not available for both ISINs"
        return out
    ra, rb = _ratios(float(df["a"].iloc[-1]), fund_a), _ratios(float(df["b"].iloc[-1]), fund_b)
    out["valuation_ratio"] = {m: (ra[m] / rb[m] if ra[m] is not None and rb[m] else None) for m in ra}
    out["scorecard"] = {k: {"a": fund_a.get(k), "b": fund_b.get(k)} for k in sorted(set(fund_a) | set(fund_b))}
    return out


def pair_lab(home: Any, isin_a: str, isin_b: str, knowledge_ts: datetime, *, window: int = 120,
             allowed_tiers: tuple[str, ...] = ALLOWED_TIERS) -> dict[str, Any]:
    """:func:`analyse_pair` on the lakehouse closes known at ``knowledge_ts`` (allowed tiers only; tiers reported)."""
    if isin_a == isin_b:
        raise MethodRefused("choose two different ISINs")
    con = Lakehouse(home).connect()
    closes = closes_asof(con, knowledge_ts, allowed_tiers)
    sel = closes[closes["isin"].isin([isin_a, isin_b])]
    for i in (isin_a, isin_b):
        if (sel["isin"] == i).sum() == 0:
            raise MethodRefused(f"no allowed-tier closes for {i} known at {knowledge_ts.isoformat()}")
    px = sel.pivot(index="trade_date", columns="isin", values="close").astype(float)
    funds: list[dict[str, float] | None] = []
    try:
        fund = fundamentals_asof(con, knowledge_ts)
        for i in (isin_a, isin_b):
            g = fund[fund["isin"] == i]
            funds.append({f: float(r["value"]) for f, r in
                          ((f, gg.sort_values("as_of_date").iloc[-1]) for f, gg in g.groupby("field"))} or None)
    except NoFundamentals:
        funds = [None, None]
    out = analyse_pair(px[isin_a], px[isin_b], window=window, fund_a=funds[0], fund_b=funds[1])
    out.update(isin_a=isin_a, isin_b=isin_b, knowledge_ts=knowledge_ts.isoformat(),
               tiers_used=sorted(sel["tier"].unique().tolist()), allowed_tiers=list(allowed_tiers))
    return out


__all__ = ["analyse_pair", "pair_lab"]
