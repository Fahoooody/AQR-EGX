"""JKP-aligned EGX characteristic library on a research snapshot (T-145 B8). RESEARCH_ONLY: software evidence, not an edge.

Definitions follow Jensen, Kelly and Pedersen (2023), "Is There a Replication Crisis in Finance?" (J. Finance) where an
EGX equivalent exists: momentum ret_12_1, reversal ret_1_0, low volatility rvol_252d, ZRD zero_trades_252d (Lesmond, Ogden
and Trzcinka 1999), Amihud (2002) ami_252d, Dimson (1979) beta_dimson_252d, size, be_me, ope_be, at_gr1. Windows are
trading-day rows of the market calendar (21 = one month, 252 = one year).

Point in time. A characteristic at month-end t uses only (a) snapshot bars/returns dated <= t (the snapshot was built from
as-of reads) and (b) macro, statement and vendor-snapshot rows whose ``available_at`` <= the EGX close of t (14:30 Cairo),
enforced by timestamp comparison, never by convention. Forward returns are the compounded returns of the NEXT calendar
month only (dates > t), so they never overlap a characteristic window. The final, still open calendar month of the
snapshot yields no characteristic row and no forward return. Missing or thin inputs give NaN (never 0); ``coverage`` says
how many rows were usable.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from egxlab.lakehouse.asof import fundamentals_asof, macro_asof, snapshot_asof
from egxlab.lakehouse.research_snapshot import _git_head, _sha
from egxlab.lakehouse.store import Lakehouse
from egxlab.quant.asset_pricing import fama_macbeth, quantile_sort, shanken_correction

CHARS = ["ret_12_1", "ret_1_0", "rvol_252d", "zero_trades_252d", "ami_252d", "beta_dimson_252d", "beta_fx_252d",
         "size", "be_me", "ope_be", "at_gr1"]
TIERS = {"B": ("A", "B"), "C": ("A", "B", "C")}
NUMERAIRE = {"nominal": "ret", "excess": "ret_excess", "real": "ret_real", "usd": "ret_usd"}
FX_SERIES = "EG.USDEGP.DAILY"
WIN, MONTH, MIN_OBS, MIN_AMI, MIN_BETA, MIN_MKT = 252, 21, 200, 100, 150, 10
MARKET_LABEL = "equal_weighted_AB(C)_snapshot_index"  # market cap is not known point-in-time for most names


def _tiers(min_tier: str) -> tuple[str, ...]:
    if min_tier not in TIERS:
        raise ValueError(f"min_tier must be one of {sorted(TIERS)}")
    return TIERS[min_tier]


def _utc(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, utc=True).dt.tz_convert(None).astype("datetime64[ns]")


def _cutoff(dates: pd.Series) -> pd.Series:
    """EGX close (14:30 Cairo) of each date, as naive UTC (every availability timestamp here is naive UTC)."""
    return (pd.to_datetime(dates).astype("datetime64[ns]") + pd.Timedelta(hours=14, minutes=30)).dt.tz_localize("Africa/Cairo").dt.tz_convert(None).astype("datetime64[ns]")


def _load(snapshot_dir, min_tier: str):
    d = Path(snapshot_dir)
    r = pd.read_parquet(d / "returns.parquet")
    c = pd.read_parquet(d / "consensus.parquet", columns=["isin", "trade_date", "volume"])
    ok = _tiers(min_tier)
    r = r[r["tier_t"].isin(ok) & r["tier_prev"].isin(ok)]
    r["trade_date"], c["trade_date"] = r["trade_date"].astype("datetime64[ns]"), c["trade_date"].astype("datetime64[ns]")
    return r, c


def _ols_window(y: np.ndarray, x: np.ndarray, end: int, row_ok: np.ndarray, min_obs: int) -> np.ndarray:
    """OLS of every column of ``y`` (T x N) on ``x`` (T x K) over the rows (end-WIN, end] that pass ``row_ok``; NaN when
    a column has fewer than ``min_obs`` usable rows. Returns N x K."""
    lo = max(0, end - WIN + 1)
    ys, xs, ok = y[lo:end + 1], x[lo:end + 1], row_ok[lo:end + 1] & np.isfinite(x[lo:end + 1]).all(axis=1)
    m = np.isfinite(ys) & ok[:, None]
    xs = np.nan_to_num(xs)
    a = xs[None, :, :] * m.T[:, :, None]  # N x S x K, unusable rows zeroed
    xtx, xty = np.einsum("nsk,sl->nkl", a, xs), np.einsum("nsk,ns->nk", a, np.nan_to_num(ys).T)
    b = np.einsum("nkl,nl->nk", np.linalg.pinv(xtx), xty)
    b[m.sum(axis=0) < min_obs] = np.nan
    return b


def _fx_returns(cal: pd.DatetimeIndex, home, knowledge_ts):
    lake = Lakehouse.create(Path(home))
    con = lake.connect()
    try:
        macro = macro_asof(con, knowledge_ts)
    finally:
        con.close()
    fx = macro[macro["series_id"] == FX_SERIES][["period_date", "value", "available_at"]].copy()
    fx["period_date"], fx["value"], fx["available_at"] = pd.to_datetime(fx["period_date"]).astype("datetime64[ns]"), fx["value"].astype(float), _utc(fx["available_at"])
    fx = fx[fx["value"] > 0].sort_values("period_date")
    left = pd.DataFrame({"period_date": cal})
    m = pd.merge_asof(left, fx, on="period_date")  # latest fx dated <= the market date
    dfx = m["value"].pct_change().to_numpy()
    avail = pd.concat([m["available_at"], m["available_at"].shift(1)], axis=1).max(axis=1)  # a change needs two fx values
    return dfx, avail


def _fundamental_features(rows: pd.DataFrame, home, knowledge_ts) -> pd.DataFrame:
    """rows: isin, trade_date, close. Adds mcap, mcap_source, be_me, ope_be, at_gr1 using only available_at <= cutoff(t)."""
    out = rows.copy()
    out["cutoff"] = _cutoff(out["trade_date"])
    lake = Lakehouse.create(Path(home))
    con = lake.connect()
    try:
        snap, fund = snapshot_asof(con, knowledge_ts), fundamentals_asof(con, knowledge_ts)
    finally:
        con.close()
    srt = out.sort_values("cutoff")
    sh = snap[snap["field"] == "shares_outstanding"][["isin", "value", "available_at"]].copy()
    sh["value"], sh["available_at"] = sh["value"].astype(float), _utc(sh["available_at"])
    out = out.merge(pd.merge_asof(srt[["isin", "trade_date", "cutoff"]], sh.sort_values("available_at"), left_on="cutoff",
                                  right_on="available_at", by="isin")[["isin", "trade_date", "value"]]
                    .rename(columns={"value": "shares"}), on=["isin", "trade_date"], how="left")
    out["mcap_source"] = np.where(out["shares"].notna(), "vendor_snapshot", None)
    f = fund[fund["consolidated"].ne(False)].copy() if len(fund) else fund
    if len(f):
        f["egp"] = f["value"].astype(float) * f["unit_multiplier"].astype(float)
        f["available_at"], f["fpe"] = _utc(f["available_at"]), pd.to_datetime(f["fiscal_period_end"])

    def latest(item, ptype=None):
        """Per (isin, t): the statement value with the latest fiscal period among rows available at the close of t."""
        g = f[f["line_item"] == item] if len(f) else f
        if ptype and len(g):
            g = g[g["period_type"] == ptype]
        if not len(g):
            return pd.DataFrame(columns=["isin", "trade_date", "egp", "fpe"])
        g = g.sort_values(["isin", "available_at"])
        best = g.groupby("isin")["fpe"].cummax()
        g.loc[g["fpe"] < best, ["egp", "fpe"]] = np.nan  # a later filing of an older period (comparative) is not newer
        g[["egp", "fpe"]] = g.groupby("isin")[["egp", "fpe"]].ffill()
        m = pd.merge_asof(srt[["isin", "trade_date", "cutoff"]], g[["isin", "available_at", "egp", "fpe"]].sort_values("available_at"), left_on="cutoff",
                          right_on="available_at", by="isin")
        return m[["isin", "trade_date", "egp", "fpe"]]

    def col(df, name):
        return out[["isin", "trade_date"]].merge(df.rename(columns={"egp": name}), on=["isin", "trade_date"], how="left")[name].to_numpy(dtype=float)

    stmt_sh = latest("shares_outstanding")
    use = out["shares"].isna()
    if len(stmt_sh):
        out.loc[use, "shares"] = col(stmt_sh, "x")[use.to_numpy()]
        out.loc[use & out["shares"].notna(), "mcap_source"] = "statement"
    out["mcap"] = out["close"].astype(float) * out["shares"]
    eq, op, ta = latest("total_equity"), latest("operating_profit", "FY"), latest("total_assets", "FY")
    out["be"] = col(eq, "be")
    out["size"] = np.where(out["mcap"] > 0, np.log(out["mcap"].where(out["mcap"] > 0)), np.nan)
    out["be_me"] = np.where(out["mcap"] > 0, out["be"] / out["mcap"], np.nan)
    opx = op.merge(eq.rename(columns={"egp": "be", "fpe": "fpe_be"}), on=["isin", "trade_date"], how="left")
    opx["ope_be"] = np.where(opx["fpe"].notna() & (opx["fpe"] == opx["fpe_be"]) & (opx["be"] != 0), opx["egp"] / opx["be"], np.nan)
    out["ope_be"] = out[["isin", "trade_date"]].merge(opx[["isin", "trade_date", "ope_be"]], on=["isin", "trade_date"], how="left")["ope_be"].to_numpy()
    if len(ta):  # prior-year total assets: the FY row one fiscal year earlier that was also available at the close of t
        prior = f[(f["line_item"] == "total_assets") & (f["period_type"] == "FY")][["isin", "fpe", "egp", "available_at"]]
        t2 = ta.dropna(subset=["fpe"]).assign(fpe_prev=lambda d: d["fpe"] - pd.DateOffset(years=1) + pd.offsets.MonthEnd(0))
        t2 = t2.merge(out[["isin", "trade_date", "cutoff"]], on=["isin", "trade_date"])
        t2 = t2.merge(prior.rename(columns={"fpe": "fpe_prev", "egp": "ta_prev"}), on=["isin", "fpe_prev"])
        t2 = t2[t2["available_at"] <= t2["cutoff"]].sort_values("available_at").drop_duplicates(["isin", "trade_date"], keep="last")
        t2["at_gr1"] = np.where(t2["ta_prev"] > 0, t2["egp"] / t2["ta_prev"] - 1.0, np.nan)
        out["at_gr1"] = out[["isin", "trade_date"]].merge(t2[["isin", "trade_date", "at_gr1"]], on=["isin", "trade_date"], how="left")["at_gr1"].to_numpy()
    else:
        out["at_gr1"] = np.nan
    return out[["isin", "trade_date", "mcap_source", "size", "be_me", "ope_be", "at_gr1"]]


def characteristics(snapshot_dir, *, home, knowledge_ts: datetime, min_tier: str = "B", lags: int = 2) -> pd.DataFrame:
    """One row per (isin, completed month), keyed by that month's last session ``trade_date``. The stock is observed at its
    own last bar of the month (``obs_date``) provided that bar is within the month's last 5 sessions, else it has no row
    that month; every window and every availability cutoff ends at ``obs_date``. See the module docstring for PIT rules.

    Dimson beta: r_i,s regressed on r_m,s+k for k = -lags..+lags (default 2, the owner's request; JKP/Dimson use +-1) and the
    slopes summed. Rows with s + lags > t are excluded so no market return after t is used. Market = equal-weighted index of
    the allowed-tier stocks in the snapshot (``MARKET_LABEL``), needing >= 10 stocks that day. FX beta: b_fx of
    r_i = a + b_m r_m + b_fx dFX (daily % change of EGP per USD); fx values enter only once their ``available_at`` is <= the
    close of t. Betas need >= 150 usable days of the 252-day window.
    """
    if knowledge_ts.tzinfo is None:
        raise ValueError("knowledge_ts must be timezone-aware")
    r, c = _load(snapshot_dir, min_tier)
    cal = pd.DatetimeIndex(sorted(r["trade_date"].unique())).astype("datetime64[ns]")
    R = r.pivot(index="trade_date", columns="isin", values="ret").reindex(cal)
    C = r.pivot(index="trade_date", columns="isin", values="close").reindex(cal)
    V = c.pivot_table(index="trade_date", columns="isin", values="volume", aggfunc="last").reindex(index=cal, columns=R.columns)
    present = R.notna()
    n252 = present.rolling(WIN, min_periods=1).sum()
    gate = n252 >= MIN_OBS
    L = np.log1p(R)
    f = {"ret_12_1": np.expm1(L.rolling(WIN - MONTH, min_periods=1).sum().shift(MONTH)).where(gate),
         "ret_1_0": np.expm1(L.rolling(MONTH, min_periods=1).sum()).where(present.rolling(MONTH).sum() >= MONTH // 2),
         "rvol_252d": R.rolling(WIN, min_periods=MIN_OBS).std(),
         "zero_trades_252d": ((R == 0) & present).rolling(WIN, min_periods=1).sum().div(n252).where(gate)}
    dv = (C * V).where(V > 0)
    f["ami_252d"] = (R.abs() / dv).rolling(WIN, min_periods=MIN_AMI).mean() * 1e6
    mkt = R.mean(axis=1).where(R.notna().sum(axis=1) >= MIN_MKT)
    mk = mkt.to_numpy()
    xd = np.column_stack([np.ones(len(cal))] + [pd.Series(mk).shift(-k).to_numpy() for k in range(-lags, lags + 1)])
    dfx, fx_avail = _fx_returns(cal, home, knowledge_ts)
    xf = np.column_stack([np.ones(len(cal)), mk, dfx])
    cut = _cutoff(pd.Series(cal)).to_numpy()
    fxa = pd.to_datetime(fx_avail, utc=True).dt.tz_convert(None).to_numpy()  # NaT compares False: fx not yet known
    pos = {d: i for i, d in enumerate(cal)}
    Y, idx = R.to_numpy(dtype=float), np.arange(len(cal))
    tier = r.pivot(index="trade_date", columns="isin", values="tier_t").reindex(cal)
    obs_rows = []  # one observation per (stock, completed month): its last bar, if within the month's last 5 sessions
    for p, g in list(pd.Series(cal).groupby(cal.to_period("M")))[:-1]:  # the final calendar month is still open
        has = C.loc[g.iloc[-5:]].notna()
        obs = has.iloc[::-1].idxmax()  # latest session with a bar
        k = has.any().to_numpy()
        obs_rows.append(pd.DataFrame({"isin": R.columns[k], "trade_date": g.iloc[-1], "obs_date": obs.to_numpy()[k]}))
    out = pd.concat(obs_rows, ignore_index=True)
    out["obs_date"] = out["obs_date"].astype("datetime64[ns]")
    ri, ci = out["obs_date"].map(pos).to_numpy(), R.columns.get_indexer(out["isin"])
    out["tier"], out["close"] = tier.to_numpy()[ri, ci], C.to_numpy()[ri, ci]
    for k, w in f.items():
        out[k] = w.to_numpy()[ri, ci]
    for name, X, rowok, col in (("beta_dimson_252d", xd, lambda e: idx <= e - lags, None), ("beta_fx_252d", xf, lambda e: fxa <= cut[e], 2)):
        out[name] = np.nan
        for d, ix in out.groupby("obs_date").indices.items():  # betas only on the dates some stock is observed
            e = pos[d]
            b = _ols_window(Y, X, e, rowok(e), MIN_BETA)
            b = b[:, 1:].sum(axis=1) if col is None else b[:, col]
            out.iloc[ix, out.columns.get_loc(name)] = b[ci[ix]]
    # fundamentals and shares are read as of the observation date's close, never the month-end's
    fund = _fundamental_features(out[["isin", "obs_date", "close"]].rename(columns={"obs_date": "trade_date"}), home, knowledge_ts)
    out = out.merge(fund.rename(columns={"trade_date": "obs_date"}), on=["isin", "obs_date"], how="left")
    out.attrs["market_label"] = MARKET_LABEL
    return out[["isin", "trade_date", "obs_date", "tier", "mcap_source", *CHARS]]


def forward_returns(snapshot_dir, horizon: str = "1m", numeraire: str = "excess", min_tier: str = "B") -> pd.DataFrame:
    """Wide (month-end characteristic date x isin) return of the NEXT calendar month, compounded from daily returns of the
    chosen numeraire (excess | nominal | real | usd) on dates strictly after the characteristic date. NaN if the stock has no
    return that month; the open final month is never used."""
    if horizon != "1m":
        raise ValueError("only horizon='1m' is implemented")
    r, _ = _load(snapshot_dir, min_tier)
    col = NUMERAIRE[numeraire]
    r = r.assign(m=pd.to_datetime(r["trade_date"]).dt.to_period("M"), lr=np.log1p(r[col]))
    cal = pd.Series(sorted(r["trade_date"].unique()))
    last = cal.groupby(pd.DatetimeIndex(cal).to_period("M")).max()
    g = r.dropna(subset=["lr"]).groupby(["m", "isin"])["lr"].sum().pipe(np.expm1).unstack("isin")
    g = g[g.index < last.index[-1]]  # complete months only
    g.index = g.index - 1  # month m's characteristic date predicts month m+1: re-key by the previous month
    g = g.reindex(last.index[:-1])
    g.index = pd.DatetimeIndex(last.iloc[:-1].to_numpy())
    return g


def _clean(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (pd.Series, pd.Index)):
        return _clean(o.to_dict())
    if isinstance(o, (float, np.floating)):
        return None if not math.isfinite(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    return o


def _z(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Cross-sectional z-score of ranks per date (outlier-robust, as for Amihud and size)."""
    rk = df.groupby("trade_date")[cols].rank()
    return (rk - rk.groupby(df["trade_date"]).transform("mean")) / rk.groupby(df["trade_date"]).transform("std")


def factor_report(snapshot_dir, *, home, knowledge_ts: datetime, min_tier: str = "B", numeraire: str = "excess") -> dict[str, Any]:
    """Coverage, quintile sorts (Q1..Q5, Q5-Q1; NW and EWC t) and Fama-MacBeth for every characteristic, plus a Shanken
    correction for the Dimson beta against the traded equal-weighted market (the only estimated beta with a traded factor)."""
    ch = characteristics(snapshot_dir, home=home, knowledge_ts=knowledge_ts, min_tier=min_tier)
    fwd = forward_returns(snapshot_dir, numeraire=numeraire, min_tier=min_tier)
    cov = {"market": MARKET_LABEL, "min_tier": min_tier, "rows": int(len(ch)), "months": int(ch["trade_date"].nunique()),
           "assets": int(ch["isin"].nunique()), "tier_rows": ch["tier"].value_counts().to_dict(),
           "mcap_source": ch["mcap_source"].value_counts().to_dict(), "characteristics": {}}
    sorts, summ, fm = [], {}, {}
    y = fwd.stack().rename("y")
    y.index.names = ["trade_date", "isin"]
    pnl = ch.set_index(["trade_date", "isin"]).join(y.to_frame())
    for k in CHARS:
        s = ch[k]
        cov["characteristics"][k] = {"rows_with_value": int(s.notna().sum()), "share": float(s.notna().mean()),
                                     "assets": int(ch.loc[s.notna(), "isin"].nunique()),
                                     "months": int(ch.loc[s.notna(), "trade_date"].nunique())}
        wide = ch.pivot(index="trade_date", columns="isin", values=k)
        try:
            qs = quantile_sort(wide, fwd)
        except (KeyError, ValueError):
            summ[k] = {"status": "NO_SORTABLE_MONTHS"}
            continue
        summ[k] = _clean(qs["summary"].to_dict(orient="index")) | {"months": int(len(qs["returns"]))}
        sorts.append(qs["returns"].assign(characteristic=k).rename_axis("trade_date").reset_index())
    d = pnl.reset_index()
    for k in CHARS:  # univariate Fama-MacBeth on the standardized characteristic, then one joint model
        fm[k] = _fm(d, [k])
    joint = [k for k in CHARS if cov["characteristics"][k]["share"] >= 0.5]
    fm["joint"] = _fm(d, joint) | {"characteristics": joint}
    fm["beta_dimson_252d_shanken"] = _shanken_beta(d, numeraire, fwd)
    return {"coverage": cov, "sorts": pd.concat(sorts, ignore_index=True) if sorts else pd.DataFrame(), "sort_summary": summ,
            "fama_macbeth": fm, "characteristics": ch}


def _fm(d: pd.DataFrame, xs: list[str]) -> dict[str, Any]:
    if not xs:
        return {"status": "NO_CHARACTERISTICS"}
    z = _z(d, xs)
    p = pd.concat([d[["trade_date", "isin", "y"]], z.add_prefix("z_")], axis=1).dropna()
    p = p[p.groupby("trade_date")["y"].transform("size") >= max(20, 3 * len(xs))]
    if p["trade_date"].nunique() < 12:
        return {"status": "TOO_FEW_MONTHS", "months": int(p["trade_date"].nunique())}
    res = fama_macbeth(p.set_index(["isin", "trade_date"]), "y", [f"z_{k}" for k in xs])
    return _clean({k: res[k] for k in ("lambda", "se", "t", "p", "avg_rsquared", "n_periods", "n_entities", "nw_lags")})


def _shanken_beta(d, numeraire, fwd) -> dict[str, Any]:
    """FM of next-month return on the raw Dimson beta; lambda is the beta price, the traded factor is the equal-weighted
    market's next-month return in the same numeraire (cross-section mean of fwd)."""
    p = d[["trade_date", "isin", "y", "beta_dimson_252d"]].dropna()
    p = p[p.groupby("trade_date")["y"].transform("size") >= 20]
    if p["trade_date"].nunique() < 12:
        return {"status": "TOO_FEW_MONTHS"}
    res = fama_macbeth(p.set_index(["isin", "trade_date"]), "y", ["beta_dimson_252d"])
    lam, se = res["lambda"].drop("const"), res["se"].drop("const")
    fac = fwd.mean(axis=1).loc[p["trade_date"].unique()].dropna().to_frame("beta_dimson_252d")
    sh = shanken_correction(lam, se, fac)
    return _clean({"lambda": lam, "t_fm": res["t"].drop("const"), "t_shanken": sh["t"], "se_shanken": sh["se"], "c": sh["c"],
                   "n_periods": res["n_periods"], "factor": "equal-weighted market " + numeraire + " return"})


def write_factors(snapshot_dir, *, home, min_tier: str = "B", numeraire: str = "excess") -> Path:
    """Run ``factor_report`` and write it under <snapshot_dir>/factors/tier_<min_tier>_<numeraire>/; refuses to overwrite."""
    snap = Path(snapshot_dir)
    out = snap / "factors" / f"tier_{min_tier}_{numeraire}"
    if out.exists():
        raise FileExistsError(f"{out} exists; factor outputs are never overwritten")
    man = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    rep = factor_report(snap, home=home, knowledge_ts=datetime.fromisoformat(man["knowledge_ts"]), min_tier=min_tier, numeraire=numeraire)
    out.mkdir(parents=True)
    rep["characteristics"].to_parquet(out / "characteristics.parquet", index=False)
    rep["sorts"].to_parquet(out / "sorts.parquet", index=False)
    for name, key in (("fama_macbeth.json", "fama_macbeth"), ("coverage.json", "coverage"), ("sort_summary.json", "sort_summary")):
        (out / name).write_text(json.dumps(_clean(rep[key]), indent=2), encoding="utf-8")
    files = {p.name: _sha(p) for p in sorted(out.glob("*")) if p.name != "manifest.json"}
    (out / "manifest.json").write_text(json.dumps({
        "label": "RESEARCH_ONLY", "input_snapshot_id": man["snapshot_id"], "input_snapshot_sha256": man["snapshot_sha256"],
        "min_tier": min_tier, "numeraire": numeraire, "market": MARKET_LABEL, "code_git_commit": _git_head(),
        "output_sha256": files}, indent=2), encoding="utf-8")
    return out
