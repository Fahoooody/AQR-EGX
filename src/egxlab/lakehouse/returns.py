"""Causal total returns from raw consensus closes plus split/dividend effective on the ex-date. The value at t of one
share held at the previous bar is P_t * prod(s_k) + sum_j D_j * prod(s_k for ex_k <= ex_j), actions in ex-date order
(D_j is per post-action share at its own ex-date: the shares held then are those after every split up to and including
that date, so a split on the same date applies before that dividend, and the cash is not reinvested);
ret_t = value / close_{t-1} - 1. No back-adjusted price series is produced.
Actions are the output of reconcile_actions: AGREE and SINGLE_SOURCE rows are applied (the latter flagged
ACTION_SINGLE_SOURCE:<kind>, plus ACTION_QUARANTINED_SOURCE when the vendor flags say QUARANTINED); CONFLICT rows are never
applied, the spanning return is flagged ACTION_CONFLICT:<kind>:<ex_date> so a researcher can exclude it. When the share count
changed by an unknown factor (kind SPLIT: bonus, rights or split without a usable ratio) the return itself is NaN: the
price drop is not a loss, and no factor is inferred from it. A dividend whose
currency differs from the bar currency is not applied (ACTION_CURRENCY_MISMATCH). bar_flags_t / bar_flags_prev carry the
consensus flags of the two bars (AUTHORITY_OVER_DISAGREEMENT, CLOSE_ONLY, OUTLIER:*)."""
import numpy as np
import pandas as pd

OUT = ["isin", "trade_date", "prev_date", "gap_days", "close", "prev_close", "split_factor", "dividend", "ret",
       "tier_t", "tier_prev", "flags", "bar_flags_t", "bar_flags_prev"]


def total_returns(consensus_df: pd.DataFrame, actions: pd.DataFrame, *, allowed_tiers=("A", "B", "C"),
                  currency: dict | None = None) -> pd.DataFrame:
    """currency: isin -> bar currency (default EGP)."""
    by_isin = {k: list(g.itertuples()) for k, g in actions.groupby("isin")} if len(actions) else {}
    rows = []
    for isin, g in consensus_df.sort_values(["isin", "trade_date"]).groupby("isin"):
        g = g.reset_index(drop=True)
        pos = np.flatnonzero((g["tier"].isin(allowed_tiers) & g["close"].notna()).to_numpy())
        u = list(g.iloc[pos].itertuples())
        a = by_isin.get(isin, [])
        for k in range(1, len(u)):
            prev, cur = u[k - 1], u[k]
            flags = ["SPANS_EXCLUDED_BAR"] if pos[k] - pos[k - 1] > 1 else []
            unknown = False
            applied = []  # (ex_date, kind, value) in ex-date order
            for r in sorted((x for x in a if prev.trade_date < x.ex_date <= cur.trade_date), key=lambda x: x.ex_date):
                if r.tier == "CONFLICT" or r.value is None or pd.isna(r.value):
                    flags.append(f"ACTION_CONFLICT:{r.kind}:{str(r.ex_date)[:10]}")
                    unknown = unknown or r.kind == "SPLIT"
                    continue
                if r.kind == "DIVIDEND" and isinstance(r.currency, str) and r.currency != (currency or {}).get(isin, "EGP"):
                    flags.append("ACTION_CURRENCY_MISMATCH")
                    continue
                if r.tier == "SINGLE_SOURCE":
                    flags.append(f"ACTION_SINGLE_SOURCE:{r.kind}")
                    if "QUARANTINED" in str(r.vendor_flags):
                        flags.append("ACTION_QUARANTINED_SOURCE")
                applied.append((r.ex_date, r.kind, float(r.value)))
            s = float(np.prod([v for _, kd, v in applied if kd == "SPLIT"]))
            d = sum(v for _, kd, v in applied if kd == "DIVIDEND")
            value = cur.close * s + sum(v * np.prod([w for e2, k2, w in applied if k2 == "SPLIT" and e2 <= e]) for e, kd, v in applied if kd == "DIVIDEND")
            rows.append({"isin": isin, "trade_date": cur.trade_date, "prev_date": prev.trade_date,
                         "gap_days": (cur.trade_date - prev.trade_date).days, "close": cur.close,
                         "prev_close": prev.close, "split_factor": s, "dividend": d,
                         "ret": np.nan if unknown else value / prev.close - 1, "tier_t": cur.tier, "tier_prev": prev.tier,
                         "flags": ",".join(dict.fromkeys(flags)), "bar_flags_t": cur.flags, "bar_flags_prev": prev.flags})
    return pd.DataFrame(rows, columns=OUT)
