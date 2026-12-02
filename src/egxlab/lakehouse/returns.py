"""Causal total returns from raw consensus closes plus split/dividend effective on the ex-date:
ret_t = (close_t + D_t) * s_t / close_{t-1} - 1. No back-adjusted price series is produced."""
import pandas as pd

OUT = ["isin", "trade_date", "prev_date", "gap_days", "close", "prev_close", "split_factor", "dividend", "ret",
       "tier_t", "tier_prev", "flags"]


def total_returns(consensus_df: pd.DataFrame, actions_asof_df: pd.DataFrame, *,
                  allowed_tiers=("A", "B", "C")) -> pd.DataFrame:
    # shortcut: two sources reporting the same (isin, ex_date, kind) are collapsed to the first source_id,
    # so an action is never applied twice; reconcile conflicting amounts before relying on them.
    acts = actions_asof_df.sort_values("source_id").drop_duplicates(["isin", "ex_date", "kind"]) \
        if len(actions_asof_df) else actions_asof_df
    rows = []
    for isin, g in consensus_df.sort_values(["isin", "trade_date"]).groupby("isin"):
        usable = g["tier"].isin(allowed_tiers) & g["close"].notna()
        u = g[usable]
        a = acts[acts["isin"] == isin] if len(acts) else acts
        for prev, cur in zip(u.itertuples(), u.iloc[1:].itertuples()):
            inside = a[(a["ex_date"] > prev.trade_date) & (a["ex_date"] <= cur.trade_date)] if len(a) else a
            s = 1.0
            for f in inside.loc[inside["kind"] == "SPLIT", "split_factor"].dropna() if len(inside) else []:
                s *= float(f)
            d = float(inside.loc[inside["kind"] == "DIVIDEND", "cash_amount"].dropna().astype(float).sum()) if len(inside) else 0.0
            skipped = ((g["trade_date"] > prev.trade_date) & (g["trade_date"] < cur.trade_date)).any()
            rows.append({"isin": isin, "trade_date": cur.trade_date, "prev_date": prev.trade_date,
                         "gap_days": (cur.trade_date - prev.trade_date).days, "close": cur.close,
                         "prev_close": prev.close, "split_factor": s, "dividend": d,
                         "ret": (cur.close + d) * s / prev.close - 1, "tier_t": cur.tier, "tier_prev": prev.tier,
                         "flags": "SPANS_EXCLUDED_BAR" if skipped else ""})
    return pd.DataFrame(rows, columns=OUT)
