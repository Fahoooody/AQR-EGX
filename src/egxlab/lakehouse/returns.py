"""Causal total returns from raw consensus closes plus split/dividend effective on the ex-date:
ret_t = (close_t + D_t) * s_t / close_{t-1} - 1. No back-adjusted price series is produced.
Actions are the output of reconcile_actions: AGREE and SINGLE_SOURCE rows are applied (the latter flagged
ACTION_SINGLE_SOURCE:<kind>); CONFLICT rows are never applied, the spanning return is flagged
ACTION_CONFLICT:<kind>:<ex_date> so a researcher can exclude it."""
import numpy as np
import pandas as pd

OUT = ["isin", "trade_date", "prev_date", "gap_days", "close", "prev_close", "split_factor", "dividend", "ret",
       "tier_t", "tier_prev", "flags"]


def total_returns(consensus_df: pd.DataFrame, actions: pd.DataFrame, *, allowed_tiers=("A", "B", "C")) -> pd.DataFrame:
    by_isin = {k: list(g.itertuples()) for k, g in actions.groupby("isin")} if len(actions) else {}
    rows = []
    for isin, g in consensus_df.sort_values(["isin", "trade_date"]).groupby("isin"):
        g = g.reset_index(drop=True)
        pos = np.flatnonzero((g["tier"].isin(allowed_tiers) & g["close"].notna()).to_numpy())
        u = list(g.iloc[pos].itertuples())
        a = by_isin.get(isin, [])
        for k in range(1, len(u)):
            prev, cur = u[k - 1], u[k]
            s, d, flags = 1.0, 0.0, ["SPANS_EXCLUDED_BAR"] if pos[k] - pos[k - 1] > 1 else []
            for r in (x for x in a if prev.trade_date < x.ex_date <= cur.trade_date):
                if r.tier == "CONFLICT" or r.value is None or pd.isna(r.value):
                    flags.append(f"ACTION_CONFLICT:{r.kind}:{str(r.ex_date)[:10]}")
                    continue
                if r.tier == "SINGLE_SOURCE":
                    flags.append(f"ACTION_SINGLE_SOURCE:{r.kind}")
                if r.kind == "SPLIT":
                    s *= float(r.value)
                else:
                    d += float(r.value)
            rows.append({"isin": isin, "trade_date": cur.trade_date, "prev_date": prev.trade_date,
                         "gap_days": (cur.trade_date - prev.trade_date).days, "close": cur.close,
                         "prev_close": prev.close, "split_factor": s, "dividend": d,
                         "ret": (cur.close + d) * s / prev.close - 1, "tier_t": cur.tier, "tier_prev": prev.tier,
                         "flags": ",".join(dict.fromkeys(flags))})
    return pd.DataFrame(rows, columns=OUT)
