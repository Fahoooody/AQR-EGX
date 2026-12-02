"""Per-bar consensus across sources. Tiers: A 3+ agree, B 2 agree, C single valid source, D disagree (values
withheld), X every source bar fails OHLC sanity. Single-bar vendor glitches become D/X bars, not a blocked security."""
from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

PRICES = ["open", "high", "low", "close"]
COLUMNS = ["isin", "trade_date", *PRICES, "volume", "tier", "n_sources", "agreeing_sources", "outlier_sources",
           "flags", "rule_version"]


@dataclass(frozen=True)
class ConsensusRule:
    version: str = "consensus/1"
    rel_tol: float = 0.005


def _valid(r) -> bool:
    o, h, l, c = (float(r[k]) for k in PRICES)
    return min(o, h, l, c) > 0 and l <= h and l <= o <= h and l <= c <= h


def _agreeing(valid: pd.DataFrame, rel_tol: float) -> list[str]:
    """Largest source set whose closes are all within rel_tol of the set's median close (empty if no pair)."""
    close = valid.set_index("source_id")["close"].astype(float)
    for size in range(len(close), 1, -1):
        best = None
        for combo in combinations(sorted(close.index), size):
            vals = close[list(combo)]
            m = vals.median()
            if (abs(vals - m) / m <= rel_tol).all():
                key = (vals.max() - vals.min(), combo)
                best = key if best is None or key < best else best
        if best:
            return list(best[1])
    return []


def consensus(bars_asof_df: pd.DataFrame, rule: ConsensusRule) -> pd.DataFrame:
    out = []
    for (isin, day), g in bars_asof_df.groupby(["isin", "trade_date"], sort=True):
        ok = g.apply(_valid, axis=1)
        valid, flags = g[ok], [f"OHLC_INVALID:{s}" for s in sorted(g.loc[~ok, "source_id"])]
        row = dict.fromkeys(PRICES + ["volume"], np.nan)
        agree: list[str] = []
        if valid.empty:
            tier = "X"
        elif len(valid) == 1:
            tier, agree = "C", list(valid["source_id"])
        else:
            agree = _agreeing(valid, rule.rel_tol)
            tier = "A" if len(agree) >= 3 else "B" if len(agree) == 2 else "D"
            if tier == "D":
                flags.append("NO_CONSENSUS")
        outliers = sorted(set(valid["source_id"]) - set(agree))
        flags += [f"OUTLIER:{s}" for s in outliers]
        if agree:
            a = valid[valid["source_id"].isin(agree)]
            row = {k: float(a[k].astype(float).median()) for k in PRICES}
            vol = pd.to_numeric(a["volume"], errors="coerce").median()
            row["volume"] = vol  # NaN when no agreeing source reported volume
        out.append({"isin": isin, "trade_date": day, **row, "tier": tier, "n_sources": len(g),
                    "agreeing_sources": ",".join(sorted(agree)), "outlier_sources": ",".join(outliers),
                    "flags": ",".join(flags), "rule_version": rule.version})
    return pd.DataFrame(out, columns=COLUMNS)
