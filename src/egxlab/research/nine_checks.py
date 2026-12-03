"""Nine checks (T-146 B11): Piotroski (2000) F-score from point-in-time fundamentals, plus two anomaly flags.

Nine binary signals, each 1, 0 or ``UNKNOWN``. A missing input makes the signal UNKNOWN, never 0; the score is the sum
of the known signals and is reported with ``n_known`` (a 6 of 6 known is not a 6 of 9). Deltas compare the latest annual
period with the one about a year earlier (``as_of_date`` 320 to 410 days before); without it every delta is UNKNOWN.

Industrial signals (fields of the lakehouse ``fundamentals`` table): ROA > 0 (net_income / total_assets), CFO > 0 (cfo),
change in ROA > 0, accrual (cfo > net_income), change in leverage < 0 (long_term_debt / total_assets), change in current
ratio > 0 (current_assets / current_liabilities), no new equity (shares_outstanding not above the prior year),
change in gross margin > 0 (gross_profit / revenue), change in asset turnover > 0 (revenue / total_assets).

Bank variant (``bank=True``; own convention, not Piotroski's): the current ratio is replaced by the change in loans /
deposits (a LOWER ratio is the more liquid, so the signal is delta < 0), gross margin by the change in net interest
margin (net_interest_income / total_assets, delta > 0) and asset turnover by the change in fee income / assets
(fee_income / total_assets, delta > 0). Leverage uses long_term_debt as for industrials.

Anomaly flags: ``unusual_volume`` (latest volume above 3 x the median of the 60 sessions before it, using only sessions
up to the as-of date) and ``filing_cadence`` (days since the last fundamentals ``available_at`` against the company's
median gap between filings; overdue above 1.5 x). Too little history gives UNKNOWN, not a quiet "no flag".
"""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from egxlab.lakehouse.pit import closes_asof, fundamentals_asof
from egxlab.lakehouse.store import Lakehouse

UNKNOWN = "UNKNOWN"
VOLUME_MULT, VOLUME_WINDOW, OVERDUE_FACTOR = 3.0, 60, 1.5


def _ratio(f: dict[str, float] | None, num: str, den: str) -> float | None:
    if f is None or num not in f or den not in f or f[den] == 0:
        return None
    return f[num] / f[den]


def _delta(cur, prev, ratio) -> float | None:
    a, b = ratio(cur), ratio(prev)
    return None if a is None or b is None else a - b


def _flag(v: float | None, test) -> int | str:
    return UNKNOWN if v is None else int(bool(test(v)))


def piotroski(cur: dict[str, float], prev: dict[str, float] | None, *, bank: bool = False) -> dict[str, Any]:
    """F-score from the latest period ``cur`` and the one a year earlier ``prev`` (fields as in the module docstring)."""
    roa = lambda f: _ratio(f, "net_income", "total_assets")                          # noqa: E731
    lev = lambda f: _ratio(f, "long_term_debt", "total_assets")                      # noqa: E731
    s: dict[str, int | str] = {
        "roa_positive": _flag(roa(cur), lambda v: v > 0),
        "cfo_positive": _flag(cur.get("cfo"), lambda v: v > 0),
        "roa_improved": _flag(_delta(cur, prev, roa), lambda v: v > 0),
        "accrual_cfo_above_net_income": _flag(None if "cfo" not in cur or "net_income" not in cur
                                              else cur["cfo"] - cur["net_income"], lambda v: v > 0),
        "leverage_fell": _flag(_delta(cur, prev, lev), lambda v: v < 0)}
    new_eq = None if prev is None or "shares_outstanding" not in cur or "shares_outstanding" not in prev \
        else cur["shares_outstanding"] - prev["shares_outstanding"]
    if bank:
        s["loans_to_deposits_fell"] = _flag(_delta(cur, prev, lambda f: _ratio(f, "loans", "deposits")), lambda v: v < 0)
    else:
        s["current_ratio_improved"] = _flag(_delta(cur, prev, lambda f: _ratio(f, "current_assets", "current_liabilities")),
                                            lambda v: v > 0)
    s["no_new_equity"] = _flag(new_eq, lambda v: v <= 0)
    if bank:
        s["net_interest_margin_improved"] = _flag(_delta(cur, prev, lambda f: _ratio(f, "net_interest_income", "total_assets")),
                                                  lambda v: v > 0)
        s["fee_income_to_assets_improved"] = _flag(_delta(cur, prev, lambda f: _ratio(f, "fee_income", "total_assets")),
                                                   lambda v: v > 0)
    else:
        s["gross_margin_improved"] = _flag(_delta(cur, prev, lambda f: _ratio(f, "gross_profit", "revenue")), lambda v: v > 0)
        s["asset_turnover_improved"] = _flag(_delta(cur, prev, lambda f: _ratio(f, "revenue", "total_assets")),
                                             lambda v: v > 0)
    known = [v for v in s.values() if v != UNKNOWN]
    return {"variant": "bank" if bank else "industrial", "signals": s, "score": sum(known), "n_known": len(known),
            "n_signals": len(s), "note": f"{sum(known)} of {len(known)} known signals (of {len(s)})"}


def unusual_volume(volumes: pd.Series, as_of: date) -> dict[str, Any]:
    """``volumes`` indexed by session date. Uses only sessions up to ``as_of``; the latest is compared with the median of
    the ``VOLUME_WINDOW`` sessions before it."""
    v = volumes[[d <= as_of for d in volumes.index]].dropna().sort_index()
    if len(v) < VOLUME_WINDOW + 1:
        return {"flag": UNKNOWN, "reason": f"needs {VOLUME_WINDOW + 1} sessions up to {as_of}, has {len(v)}"}
    med = float(np.median(v.iloc[-VOLUME_WINDOW - 1:-1]))
    last = float(v.iloc[-1])
    return {"flag": bool(med > 0 and last > VOLUME_MULT * med), "latest_volume": last, "median_60": med,
            "multiple": None if med <= 0 else last / med, "session": str(v.index[-1])}


def filing_cadence(available_at: list[datetime], knowledge_ts: datetime) -> dict[str, Any]:
    """Days since the latest filing known at ``knowledge_ts`` against the median gap between this company's filings."""
    ts = sorted({t for t in available_at if t <= knowledge_ts})
    if len(ts) < 3:
        return {"flag": UNKNOWN, "reason": f"needs 3 filings to have a median gap, has {len(ts)}"}
    med = float(np.median([(b - a).total_seconds() / 86400 for a, b in zip(ts, ts[1:])]))
    since = (knowledge_ts - ts[-1]).total_seconds() / 86400
    return {"flag": bool(med > 0 and since > OVERDUE_FACTOR * med), "days_since_last": since, "median_gap_days": med,
            "overdue_factor": OVERDUE_FACTOR, "last_available_at": ts[-1].isoformat()}


def nine_checks(home: Any, isin: str, knowledge_ts: datetime, *, bank: bool = False) -> dict[str, Any]:
    """F-score and anomaly flags for ``isin`` from the lakehouse as known at ``knowledge_ts`` (point in time)."""
    with closing(Lakehouse(home).connect(read_only=True)) as con:
        fund = fundamentals_asof(con, knowledge_ts)          # raises NoFundamentals: nothing is scored from nothing
        g = fund[fund["isin"] == isin]
        periods = {d: {r.field: float(r.value) for r in gg.itertuples()} for d, gg in g.groupby("as_of_date")}
        out: dict[str, Any] = {"isin": isin, "knowledge_ts": knowledge_ts.isoformat()}
        if periods:
            cur_d = max(periods)
            prev_d = next((d for d in sorted(periods, reverse=True) if 320 <= (pd.Timestamp(cur_d) - pd.Timestamp(d)).days <= 410), None)
            out["f_score"] = piotroski(periods[cur_d], periods.get(prev_d), bank=bank) | {
                "current_period": pd.Timestamp(cur_d).date().isoformat(),
                "prior_period": None if prev_d is None else pd.Timestamp(prev_d).date().isoformat()}
        else:
            out["f_score"] = {"score": None, "n_known": 0, "note": f"{UNKNOWN}: no fundamentals for {isin}"}
        c = closes_asof(con, knowledge_ts, isins=[isin])
        vol = pd.Series(c["volume"].to_numpy(), index=[pd.Timestamp(d).date() for d in c["trade_date"]])
        out["unusual_volume"] = unusual_volume(vol, knowledge_ts.date()) if len(c) else {"flag": UNKNOWN, "reason": "no bars"}
        out["filing_cadence"] = filing_cadence([pd.Timestamp(t).to_pydatetime() for t in g["available_at"].unique()],
                                               knowledge_ts)
        return out


__all__ = ["UNKNOWN", "filing_cadence", "nine_checks", "piotroski", "unusual_volume"]
