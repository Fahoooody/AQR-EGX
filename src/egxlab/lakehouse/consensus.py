"""Per-bar consensus across sources. Tiers: A 3+ agree, B 2 agree, C single valid source, D disagree (values
withheld), X every source bar fails OHLC sanity. consensus/2: a valid official EGX bar wins a disagreement (tier C). Single-bar vendor glitches become D/X bars, not a blocked security.
consensus/3: two or more disjoint source sets of the same maximal size tied on spread are ambiguous: tier D with flag
AMBIGUOUS_AGREEMENT (the official-wins rule then applies as for any D).
Agreement means every member's close is within rel_tol of the set's MEDIAN close, so a 3-set may span up to 2 x rel_tol."""
import math
from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

PRICES = ["open", "high", "low", "close"]
COLUMNS = ["isin", "trade_date", *PRICES, "volume", "tier", "n_sources", "agreeing_sources", "outlier_sources",
           "flags", "rule_version"]


@dataclass(frozen=True)
class ConsensusRule:
    version: str = "consensus/3"
    rel_tol: float = 0.005
    # The exchange's own feed is the primary record of its closing prices: when sources disagree and no two agree,
    # a valid authority bar is used (tier C, flag AUTHORITY_OVER_DISAGREEMENT) instead of withholding the value.
    authority: tuple[str, ...] = ("EGX_OFFICIAL",)


def _f(v) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def _valid(r) -> bool:
    """The close decides: positive, and inside [low, high] when the source reports them (low <= high, both > 0).
    Close-only sources (the official EGX feed) are valid. A bad open is flagged by _open_flag, not disqualifying."""
    o, h, l, c = (_f(r[k]) for k in PRICES)
    if c is None or c <= 0:
        return False
    if h is not None or l is not None:
        if h is None or l is None or l <= 0 or l > h or not (l <= c <= h):
            return False
    return o is None or o > 0


def _open_flag(r) -> bool:
    o, h, l = (_f(r[k]) for k in ("open", "high", "low"))
    return o is not None and h is not None and l is not None and not (l <= o <= h)


def _agreeing(valid: pd.DataFrame, rel_tol: float) -> tuple[list[str], bool]:
    """Largest source set whose closes are all within rel_tol of the set's median close (empty if no pair), and whether
    two disjoint sets of that size tie on the smallest spread (then the choice would be arbitrary)."""
    close = valid.set_index("source_id")["close"].astype(float)
    for size in range(len(close), 1, -1):
        found = []
        for combo in combinations(sorted(close.index), size):
            vals = close[list(combo)]
            m = vals.median()
            if (abs(vals - m) / m <= rel_tol).all():
                found.append((vals.max() - vals.min(), combo))
        if found:
            found.sort()
            tied = [c for s, c in found if math.isclose(s, found[0][0], rel_tol=1e-9, abs_tol=1e-12)]
            ambiguous = any(set(a).isdisjoint(b) for a, b in combinations(tied, 2))
            return ([] if ambiguous else list(found[0][1])), ambiguous
    return [], False


def consensus(bars_asof_df: pd.DataFrame, rule: ConsensusRule) -> pd.DataFrame:
    out = []
    for (isin, day), g in bars_asof_df.groupby(["isin", "trade_date"], sort=True):
        ok = g.apply(_valid, axis=1)
        valid, flags = g[ok], [f"OHLC_INVALID:{s}" for s in sorted(g.loc[~ok, "source_id"])]
        flags += [f"OPEN_OUTSIDE_RANGE:{s}" for s in sorted(valid.loc[valid.apply(_open_flag, axis=1), "source_id"])]
        row = dict.fromkeys(PRICES + ["volume"], np.nan)
        agree: list[str] = []
        if valid.empty:
            tier = "X"
        elif len(valid) == 1:
            tier, agree = "C", list(valid["source_id"])
        else:
            agree, ambiguous = _agreeing(valid, rule.rel_tol)
            tier = "A" if len(agree) >= 3 else "B" if len(agree) == 2 else "D"
            if ambiguous:
                flags.append("AMBIGUOUS_AGREEMENT")
            if tier == "D":
                auth = [s for s in rule.authority if s in set(valid["source_id"])]
                if auth:
                    tier, agree = "C", [auth[0]]
                    flags.append("AUTHORITY_OVER_DISAGREEMENT")
                else:
                    flags.append("NO_CONSENSUS")
        outliers = sorted(set(valid["source_id"]) - set(agree))
        flags += [f"OUTLIER:{s}" for s in outliers]
        if agree:
            a = valid[valid["source_id"].isin(agree)]
            row = {k: (float(pd.to_numeric(a[k], errors="coerce").median()) if a[k].notna().any() else np.nan)
                   for k in PRICES}
            if all(pd.isna(row[k]) for k in ("open", "high", "low")):
                flags.append("CLOSE_ONLY")
            vol = pd.to_numeric(a["volume"], errors="coerce").median()
            row["volume"] = vol  # NaN when no agreeing source reported volume
        out.append({"isin": isin, "trade_date": day, **row, "tier": tier, "n_sources": len(g),
                    "agreeing_sources": ",".join(sorted(agree)), "outlier_sources": ",".join(outliers),
                    "flags": ",".join(flags), "rule_version": rule.version})
    return pd.DataFrame(out, columns=COLUMNS)
