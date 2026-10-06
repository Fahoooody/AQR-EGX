"""Descriptive close/volume profile of the series the usage matrix rates SUITABLE_LIMITED for close-only research.

Usage:  uv run python scripts/research/close_only_profile.py --home <REAL research home> --out-csv <csv> [--out-md <md>]

Returns are close-to-close on the as-traded (EMPIRICAL RAW) EGX history. Returns on provider-reported corporate-action
ex-dates and on unexplained jumps (|change| > 25%) are EXCLUDED, never adjusted. The universe is today's listing only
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

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.staging.core import EgxCalendar, bars_of
from egxlab.staging.matrix import usage_matrix

COLS = ["ticker", "isin", "basis_status", "first_session", "last_session", "sessions", "returns_used", "returns_excluded", "ann_vol_pct",
        "median_traded_value_egp_m", "zero_volume_days", "return_last_250_used_pct", "max_drawdown_pct", "corporate_action_source"]


def profile(rows: list[dict], store: Store) -> list[dict]:
    """One series per ISIN: a basis tested on its own data first, then the latest, then the longest."""
    best: dict[str, dict] = {}
    for r in rows:
        if r["source"] != "EGX_PUBLIC_BETA" or r["research_close_only"] != "SUITABLE_LIMITED":
            continue
        key = (r["price_basis"] == "RAW", r["last_session"] or "", r["n_rows"])
        if r["isin"] not in best or key > best[r["isin"]][0]:
            best[r["isin"]] = (key, r)
    out = []
    for _, r in best.values():
        bars = bars_of(store, r["series_id"])
        excluded = set(r["masks"]["event_ex_dates"]) | set(r["masks"]["unexplained_jumps"])
        rets, prev = [], None
        for b in bars:
            c = float(b["close"])
            if prev is not None and b["session"] not in excluded:
                rets.append((b["session"], math.log(c / prev)))
            prev = c
        values = [float(b["close"]) * float(b["volume"] or 0) for b in bars]
        idx, peak, mdd = 0.0, 0.0, 0.0
        for _, x in rets:
            idx += x
            peak = max(peak, idx)
            mdd = min(mdd, idx - peak)
        last250 = [x for _, x in rets[-250:]]
        out.append({"ticker": r["ticker"], "isin": r["isin"], "basis_status": r.get("basis_status"), "first_session": r["first_session"], "last_session": r["last_session"],
                    "sessions": len(bars), "returns_used": len(rets), "returns_excluded": len(excluded),
                    "ann_vol_pct": round(statistics.stdev([x for _, x in rets]) * math.sqrt(250) * 100, 1) if len(rets) > 2 else None,
                    "median_traded_value_egp_m": round(statistics.median(values) / 1e6, 2) if values else None,
                    "zero_volume_days": sum(1 for b in bars if not float(b["volume"] or 0)),
                    "return_last_250_used_pct": round((math.exp(sum(last250)) - 1) * 100, 1) if len(rets) >= 250 else None,
                    "max_drawdown_pct": round((math.exp(mdd) - 1) * 100, 1), "corporate_action_source": r["corporate_action_source"]})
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
