"""Numeraire views over causal returns. Missing macro data gives NULL (NaN) plus a flag, never 0."""
import pandas as pd


def _latest(dates: pd.Series, macro: pd.DataFrame, series: str, strict: bool) -> pd.Series:
    """Latest value of `series` with period_date <= date (< date when strict); NaN if none."""
    m = macro[macro["series_id"] == series]
    if m.empty or dates.empty:
        return pd.Series(float("nan"), index=dates.index)
    sort_by = [c for c in ("period_date", "available_at") if c in m.columns]
    m = pd.DataFrame({"p": pd.to_datetime(m["period_date"]), "v": m["value"].astype(float),
                      **{c: m[c] for c in sort_by[1:]}}).sort_values(["p", *sort_by[1:]], kind="stable")
    left = pd.DataFrame({"d": pd.to_datetime(dates), "i": range(len(dates))}).sort_values("d")
    got = pd.merge_asof(left, m[["p", "v"]], left_on="d", right_on="p", allow_exact_matches=not strict)
    return pd.Series(got.sort_values("i")["v"].to_numpy(), index=dates.index)


def _flag(df: pd.DataFrame, mask: pd.Series, code: str) -> None:
    df.loc[mask, "flags"] = df.loc[mask, "flags"].map(lambda f: f"{f},{code}" if f else code)


def return_views(returns_df: pd.DataFrame, macro_asof_df: pd.DataFrame, *, tbill_series: str, cpi_series: str,
                 fx_series: str) -> pd.DataFrame:
    df = returns_df.copy()
    df["ret_nominal"] = df["ret"]
    y = _latest(df["trade_date"], macro_asof_df, tbill_series, strict=True)  # known strictly before the session
    df["rf"] = y * df["gap_days"] / 365
    df["ret_excess"] = df["ret"] - df["rf"]
    _flag(df, df["rf"].isna(), "NO_RF")
    for col, series, code in (("ret_real", cpi_series, "NO_CPI"), ("ret_usd", fx_series, "NO_FX")):
        now = _latest(df["trade_date"], macro_asof_df, series, strict=False)
        prev = _latest(df["prev_date"], macro_asof_df, series, strict=False)
        df[col] = (1 + df["ret"]) * prev / now - 1
        _flag(df, df[col].isna(), code)
    return df
