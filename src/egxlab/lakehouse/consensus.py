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


def _num_col(df: pd.DataFrame, col: str) -> np.ndarray:
    if col not in df.columns:
        return np.full(len(df), np.nan, dtype=np.float64)
    return pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64)


def _valid_mask(df: pd.DataFrame) -> np.ndarray:
    """Vectorized equivalent of :func:`_valid` across all rows in ``df``."""
    o = _num_col(df, "open")
    h = _num_col(df, "high")
    l = _num_col(df, "low")
    c = _num_col(df, "close")
    ok = np.isfinite(c) & (c > 0.0)
    has_hl = np.isfinite(h) | np.isfinite(l)
    hl_ok = np.isfinite(h) & np.isfinite(l) & (l > 0.0) & (l <= h) & (l <= c) & (c <= h)
    ok &= (~has_hl) | hl_ok
    ok &= (~np.isfinite(o)) | (o > 0.0)
    return ok


def _open_flag_mask(df: pd.DataFrame) -> np.ndarray:
    """Vectorized equivalent of :func:`_open_flag` across all rows in ``df``."""
    o = _num_col(df, "open")
    h = _num_col(df, "high")
    l = _num_col(df, "low")
    has_all = np.isfinite(o) & np.isfinite(h) & np.isfinite(l)
    return has_all & ~((l <= o) & (o <= h))


def _pair_median(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a_na, b_na = ~np.isfinite(a), ~np.isfinite(b)
    return np.where(a_na & b_na, np.nan, np.where(a_na, b, np.where(b_na, a, 0.5 * (a + b))))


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
    if bars_asof_df.empty:
        return pd.DataFrame(columns=COLUMNS)
    df = bars_asof_df.sort_values(["isin", "trade_date", "source_id"], kind="mergesort").reset_index(drop=True)
    n = len(df)
    isins = df["isin"].to_numpy()
    days = df["trade_date"].to_numpy()
    sids = df["source_id"].astype(str).to_numpy()
    o = _num_col(df, "open")
    h = _num_col(df, "high")
    l = _num_col(df, "low")
    c = _num_col(df, "close")
    v = _num_col(df, "volume")
    valid = _valid_mask(df)
    oflag = _open_flag_mask(df)

    # Identify group boundaries in O(N)
    is_new = np.empty(n, dtype=bool)
    is_new[0] = True
    if n > 1:
        is_new[1:] = (isins[1:] != isins[:-1]) | (days[1:] != days[:-1])
    starts = np.flatnonzero(is_new)
    ends = np.empty(len(starts), dtype=np.int64)
    ends[:-1] = starts[1:]
    ends[-1] = n
    counts = ends - starts

    # Vectorized fast-path for valid, clean, agreeing 2-source bars (vast majority of multi-source bars)
    g2 = counts == 2
    s0 = starts[g2]
    s1 = s0 + 1
    both_ok = valid[s0] & valid[s1] & (~oflag[s0]) & (~oflag[s1])
    denom2 = c[s0] + c[s1]
    agree2 = both_ok & (denom2 > 0) & ((np.abs(c[s0] - c[s1]) / denom2) <= rule.rel_tol)
    fast_idx = np.flatnonzero(g2)[agree2]

    parts: list[pd.DataFrame] = []
    if len(fast_idx) > 0:
        f0 = starts[fast_idx]
        f1 = f0 + 1
        mo = _pair_median(o[f0], o[f1])
        mh = _pair_median(h[f0], h[f1])
        ml = _pair_median(l[f0], l[f1])
        mc = _pair_median(c[f0], c[f1])
        mv = _pair_median(v[f0], v[f1])
        close_only = (~np.isfinite(mo)) & (~np.isfinite(mh)) & (~np.isfinite(ml))
        agree_str = np.char.add(np.char.add(sids[f0].astype(str), ","), sids[f1].astype(str))
        parts.append(pd.DataFrame({
            "isin": isins[f0],
            "trade_date": days[f0],
            "open": mo,
            "high": mh,
            "low": ml,
            "close": mc,
            "volume": mv,
            "tier": "B",
            "n_sources": 2,
            "agreeing_sources": agree_str,
            "outlier_sources": "",
            "flags": np.where(close_only, "CLOSE_ONLY", ""),
            "rule_version": rule.version,
        }))

    is_fast_group = np.zeros(len(starts), dtype=bool)
    is_fast_group[fast_idx] = True
    slow_groups = np.flatnonzero(~is_fast_group)

    if len(slow_groups) > 0:
        out = []
        price_arrs = {"open": o, "high": h, "low": l, "close": c}
        for gi in slow_groups:
            st, en = int(starts[gi]), int(ends[gi])
            g_sids = sids[st:en]
            g_valid = valid[st:en]
            g_oflag = oflag[st:en]
            flags = [f"OHLC_INVALID:{g_sids[k]}" for k in range(en - st) if not g_valid[k]]
            flags += [f"OPEN_OUTSIDE_RANGE:{g_sids[k]}" for k in range(en - st) if g_valid[k] and g_oflag[k]]
            row = dict.fromkeys(PRICES + ["volume"], np.nan)
            agree: list[str] = []
            valid_idx = [k for k in range(en - st) if g_valid[k]]
            valid_sids = [g_sids[k] for k in valid_idx]
            if not valid_idx:
                tier = "X"
            elif len(valid_idx) == 1:
                tier, agree = "C", [valid_sids[0]]
            else:
                v_df = pd.DataFrame({"source_id": valid_sids, "close": [c[st + k] for k in valid_idx]})
                agree, ambiguous = _agreeing(v_df, rule.rel_tol)
                tier = "A" if len(agree) >= 3 else "B" if len(agree) == 2 else "D"
                if ambiguous:
                    flags.append("AMBIGUOUS_AGREEMENT")
                if tier == "D":
                    auth = [s for s in rule.authority if s in set(valid_sids)]
                    if auth:
                        tier, agree = "C", [auth[0]]
                        flags.append("AUTHORITY_OVER_DISAGREEMENT")
                    else:
                        flags.append("NO_CONSENSUS")
            outliers = sorted(set(valid_sids) - set(agree))
            flags += [f"OUTLIER:{s}" for s in outliers]
            if agree:
                agree_set = set(agree)
                ak = [st + k for k in valid_idx if g_sids[k] in agree_set]
                for p in PRICES:
                    vals = price_arrs[p][ak]
                    fin = vals[np.isfinite(vals)]
                    row[p] = float(np.median(fin)) if len(fin) else np.nan
                if all(pd.isna(row[k]) for k in ("open", "high", "low")):
                    flags.append("CLOSE_ONLY")
                v_vals = v[ak]
                v_fin = v_vals[np.isfinite(v_vals)]
                row["volume"] = float(np.median(v_fin)) if len(v_fin) else np.nan
            out.append({
                "isin": isins[st],
                "trade_date": days[st],
                **row,
                "tier": tier,
                "n_sources": en - st,
                "agreeing_sources": ",".join(sorted(agree)),
                "outlier_sources": ",".join(outliers),
                "flags": ",".join(flags),
                "rule_version": rule.version,
            })
        parts.append(pd.DataFrame(out, columns=COLUMNS))

    if not parts:
        return pd.DataFrame(columns=COLUMNS)
    res = parts[0] if len(parts) == 1 else pd.concat(parts, ignore_index=True)
    return res.sort_values(["isin", "trade_date"], kind="mergesort").reset_index(drop=True)[COLUMNS]
