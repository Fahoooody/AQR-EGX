"""Numeraire views over causal returns. Missing macro data gives NULL (NaN) plus a flag, never 0.

Causal views (usable as signal inputs): nominal and excess. rf is the T-bill yield KNOWN AT THE START of the holding
period: the latest row of `tbill_series` with available_at <= the Cairo session close of prev_date, accrued simple ACT/365.
Ex-post measurements (never signal inputs): real and USD. Real deflates by realised CPI, interpolated log-linearly between
monthly observations placed on day 15 of their month (no extrapolation). USD uses a daily EGP-per-USD series (latest value
with period_date <= date, no interpolation) and is NaN when that value is more than FX_MAX_STALE_DAYS old."""
from datetime import date, datetime

import numpy as np
import pandas as pd

from egxlab.staging.core import CAIRO, EgxCalendar

FX_MAX_STALE_DAYS = 7


def _series(macro: pd.DataFrame, series: str) -> pd.DataFrame:
    m = macro[macro["series_id"] == series]
    out = pd.DataFrame({"p": pd.to_datetime(m["period_date"]), "v": m["value"].astype(float)})
    if "available_at" in m.columns:
        out["a"] = pd.to_datetime(m["available_at"], utc=True)
    return out.sort_values("p", kind="stable")


def _rf_yield(prev_dates: pd.Series, macro: pd.DataFrame, series: str) -> pd.Series:
    """Yield of the latest period published by the Cairo close of each prev_date; NaN if none known."""
    m, close, cache = _series(macro, series), EgxCalendar.load().close_local, {}
    for d in prev_dates.unique():
        cut = pd.Timestamp(datetime.combine(d if isinstance(d, date) else d.date(), close, CAIRO)).tz_convert("UTC")
        known = m[m["a"] <= cut] if len(m) else m
        cache[d] = known["v"].iloc[-1] if len(known) else float("nan")
    return prev_dates.map(cache).astype(float)


def _cpi_level(dates: pd.Series, macro: pd.DataFrame, series: str) -> pd.Series:
    """Log-linear daily CPI between monthly points placed on day 15; NaN outside the first and last point."""
    m = _series(macro, series)
    m = m[m["v"] > 0].drop_duplicates("p", keep="last")
    d = pd.to_datetime(dates)
    if m.empty:
        return pd.Series(float("nan"), index=dates.index)
    x = np.array([p.toordinal() + 14 for p in m["p"]])
    xd = np.array([t.toordinal() for t in d])
    level = np.exp(np.interp(xd, x, np.log(m["v"].to_numpy())))
    return pd.Series(np.where((xd < x[0]) | (xd > x[-1]), np.nan, level), index=dates.index)


def _fx_level(dates: pd.Series, macro: pd.DataFrame, series: str) -> pd.Series:
    """Latest value with period_date <= date; NaN if none or older than FX_MAX_STALE_DAYS."""
    m = _series(macro, series)
    if m.empty or dates.empty:
        return pd.Series(float("nan"), index=dates.index)
    left = pd.DataFrame({"d": pd.to_datetime(dates), "i": range(len(dates))}).sort_values("d")
    got = pd.merge_asof(left, m[["p", "v"]], left_on="d", right_on="p").sort_values("i")
    stale = (got["d"] - got["p"]).dt.days > FX_MAX_STALE_DAYS
    return pd.Series(got["v"].where(~stale).to_numpy(), index=dates.index)


def _flag(df: pd.DataFrame, mask: pd.Series, code: str) -> None:
    df.loc[mask, "flags"] = df.loc[mask, "flags"].map(lambda f: f"{f},{code}" if f else code)


def return_views(returns_df: pd.DataFrame, macro_asof_df: pd.DataFrame, *, tbill_series: str, cpi_series: str,
                 fx_series: str) -> pd.DataFrame:
    df = returns_df.copy()
    df["ret_nominal"] = df["ret"]
    df["rf"] = _rf_yield(df["prev_date"], macro_asof_df, tbill_series) * df["gap_days"] / 365
    df["ret_excess"] = df["ret"] - df["rf"]
    _flag(df, df["rf"].isna(), "NO_RF")
    for col, level, series, code in (("ret_real", _cpi_level, cpi_series, "NO_CPI"), ("ret_usd", _fx_level, fx_series, "NO_FX")):
        df[col] = (1 + df["ret"]) * level(df["prev_date"], macro_asof_df, series) / level(df["trade_date"], macro_asof_df, series) - 1
        _flag(df, df[col].isna(), code)
    return df
