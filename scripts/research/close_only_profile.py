"""Descriptive close/volume profile of the series the usage matrix rates SUITABLE_LIMITED for close-only research.

Usage:  uv run python scripts/research/close_only_profile.py --home <REAL research home> --out-csv <csv> [--out-md <md>]

What is (and is not) computed, so no number reads as more than it is:

* Every observation is kept. Sessions the matrix masks (first bar on/after a provider-reported split/bonus ex-date, and
  close-to-close moves above 25% that no evidenced event explains) are LISTED with their raw move for investigation.
* Full-period drawdown and return are computed only when the series has no masked session. Otherwise they are WITHHELD:
  concatenating the remaining returns would hide the masked moves (a -40% day would simply disappear).
* Instead, statistics are reported on the LONGEST CONTIGUOUS SEGMENT with no masked session inside: its dates, length,
  annualised volatility, return and maximum drawdown. A segment is a sub-period, not the series.
* ``censored_ann_vol_pct`` uses all unmasked returns and is labelled censored.
* There is no "last 250 retained returns" figure: a count of retained returns is not a fixed horizon.
* Liquidity (median close x volume) and zero-volume days use every session.

Returns are nominal EGP price returns on the EGX history (dividends excluded). The universe is today's listing only
(survivorship bias). This is a data description, not a strategy test: nothing here is a forecast, a backtest result or advice.
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.staging.core import EgxCalendar, bars_of
from egxlab.staging.matrix import usage_matrix

COLS = ["ticker", "isin", "basis_status", "first_session", "last_session", "sessions", "masked_sessions", "extreme_moves",
        "full_period_status", "full_period_return_pct", "full_period_max_drawdown_pct", "segment_start", "segment_end", "segment_sessions",
        "segment_ann_vol_pct", "segment_return_pct", "segment_max_drawdown_pct", "censored_ann_vol_pct", "median_traded_value_egp_m",
        "zero_volume_days"]


def _stats(rets: list[float]) -> dict[str, float | None]:
    """Return, max drawdown and annualised volatility of a CONTIGUOUS run of log returns."""
    idx, peak, mdd = 0.0, 0.0, 0.0
    for x in rets:
        idx += x
        peak = max(peak, idx)
        mdd = min(mdd, idx - peak)
    return {"ret": round((math.exp(idx) - 1) * 100, 1) if rets else None, "mdd": round((math.exp(mdd) - 1) * 100, 1) if rets else None,
            "vol": round(statistics.stdev(rets) * math.sqrt(250) * 100, 1) if len(rets) > 2 else None}


def describe(r: dict[str, Any], bars: list[dict[str, Any]]) -> dict[str, Any]:
    masked = set(r["masks"]["event_ex_dates"]) | set(r["masks"]["unexplained_jumps"])
    rets: list[tuple[str, float | None]] = []                       # (session, log return or None when masked)
    extreme = []
    prev = None
    for b in bars:
        c = float(b["close"])
        if prev is not None:
            lr = math.log(c / prev)
            if b["session"] in masked:
                kind = "event" if b["session"] in r["masks"]["event_ex_dates"] else "unexplained"
                extreme.append(f"{b['session']} {kind} {math.exp(lr) - 1:+.1%}")
                rets.append((b["session"], None))
            else:
                rets.append((b["session"], lr))
        prev = c
    # contiguous runs of unmasked returns
    segments, cur = [], []
    for sess, x in rets:
        if x is None:
            if cur:
                segments.append(cur)
            cur = []
        else:
            cur.append((sess, x))
    if cur:
        segments.append(cur)
    longest = max(segments, key=len) if segments else []
    seg = _stats([x for _, x in longest])
    full = _stats([x for _, x in rets]) if not masked and rets else None
    values = [float(b["close"]) * float(b["volume"] or 0) for b in bars]
    kept = [x for _, x in rets if x is not None]
    return {"ticker": r["ticker"], "isin": r["isin"], "basis_status": r.get("basis_status"), "first_session": r["first_session"],
            "last_session": r["last_session"], "sessions": len(bars), "masked_sessions": len(masked), "extreme_moves": "; ".join(extreme) or None,
            "full_period_status": "COMPUTED (no masked session)" if full else f"WITHHELD ({len(masked)} masked session(s))",
            "full_period_return_pct": full["ret"] if full else None, "full_period_max_drawdown_pct": full["mdd"] if full else None,
            "segment_start": longest[0][0] if longest else None, "segment_end": longest[-1][0] if longest else None,
            "segment_sessions": len(longest), "segment_ann_vol_pct": seg["vol"], "segment_return_pct": seg["ret"],
            "segment_max_drawdown_pct": seg["mdd"],
            "censored_ann_vol_pct": round(statistics.stdev(kept) * math.sqrt(250) * 100, 1) if len(kept) > 2 else None,
            "median_traded_value_egp_m": round(statistics.median(values) / 1e6, 2) if values else None,
            "zero_volume_days": sum(1 for b in bars if not float(b["volume"] or 0))}


def profile(rows: list[dict], store: Store) -> list[dict]:
    """One series per ISIN among the matrix's SUITABLE_LIMITED EGX histories (the latest, then the longest)."""
    best: dict[str, tuple] = {}
    for r in rows:
        if r["source"] != "EGX_PUBLIC_BETA" or r["research_close_only"] != "SUITABLE_LIMITED":
            continue
        key = (r["last_session"] or "", r["n_rows"])
        if r["isin"] not in best or key > best[r["isin"]][0]:
            best[r["isin"]] = (key, r)
    out = [describe(r, bars_of(store, r["series_id"])) for _, r in best.values()]
    return sorted(out, key=lambda x: -(x["median_traded_value_egp_m"] or 0))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", required=True)
    ap.add_argument("--out-csv", required=True)
    ap.add_argument("--out-md")
    ap.add_argument("--now", help="ISO time for the matrix (default: now)")
    a = ap.parse_args(argv)
    st = load_settings(home=Path(a.home), mode="real")
    s = Store.open(st.db_path)
    try:
        now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
        prof = profile(usage_matrix(s, now=now, calendar=EgxCalendar.load()), s)
    finally:
        s.close()
    with Path(a.out_csv).open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        w.writeheader()
        w.writerows(prof)
    if a.out_md:
        lines = ["| " + " | ".join(COLS) + " |", "|" + "---|" * len(COLS)]
        lines += ["| " + " | ".join("—" if p[c] is None else str(p[c]) for c in COLS) + " |" for p in prof]
        Path(a.out_md).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(prof)} series profiled -> {a.out_csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
