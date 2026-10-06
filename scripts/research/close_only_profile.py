"""Descriptive close/volume profile of the series the usage matrix rates SUITABLE_LIMITED for close-only research.

Usage:  uv run python scripts/research/close_only_profile.py --home <REAL research home> --out-csv <csv> [--out-md <md>]

What is (and is not) computed, so no number reads as more than it is:

* Every return carries its anchor date (the starting close), its end date and the sessions it spans under the lab's EGX
  calendar. That calendar is UNVERIFIED and lists holidays only for its coverage window; outside it, sessions are counted on
  weekdays (Sun-Thu), so a gap there may be a holiday or missing data: it is an UNRESOLVED gap, never assumed continuous.
* A return is DAILY when it spans exactly one session, a GAP return when it spans more, OFF-CALENDAR when it ends on a day
  the calendar does not count as a session. Sessions the matrix masks (first bar on/after a provider-reported split/bonus
  ex-date; unexplained moves above 25%) are MASKED and listed with their raw move.
* Segment statistics use the LONGEST run of consecutive DAILY unmasked returns. A segment is a sub-period, not the series:
  its anchor date (first close used), end date, observation count (closes) and return count are reported. Its annualised
  volatility is sqrt(250) x the daily standard deviation: the 250-session year is an assumption, and continuity rests on the
  provisional calendar.
* Full-period return and drawdown are WITHHELD when any session is masked. Otherwise they are computed on the observed
  closes and the status states how many unresolved gaps they span.
* ``censored_ann_vol_time_scaled_pct`` uses every unmasked return that spans at least one session, counting a k-session
  return as k sessions: sqrt(250 x sum(r^2) / sum(k)) with a zero-mean assumption. Masked moves are excluded (censored).
* Volume: a missing volume stays missing (``volume_missing_days``); only an observed 0 is a zero-volume day. Close x volume is
  a TRADED-VALUE PROXY (the close is not the average execution price), not verified executed turnover.

Returns are nominal EGP price returns on the EGX history (dividends excluded). The universe is today's listing only
(survivorship bias). This is a data description, not a strategy test: nothing here is a forecast, a backtest result or advice.
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.staging.core import EgxCalendar, bars_of
from egxlab.staging.matrix import usage_matrix

ANNUAL_SESSIONS = 250
COLS = ["ticker", "isin", "basis_status", "calendar_status", "first_observation", "last_observation", "observations", "returns",
        "daily_returns", "gap_returns", "off_calendar_returns", "masked_returns", "extreme_moves", "unresolved_gaps",
        "full_period_status", "full_period_return_pct", "full_period_max_drawdown_pct", "segment_anchor", "segment_end",
        "segment_observations", "segment_returns", "segment_return_pct", "segment_max_drawdown_pct", "segment_ann_vol_pct_250d",
        "censored_ann_vol_time_scaled_pct", "median_close_x_volume_proxy_egp_m", "volume_missing_days", "zero_volume_days"]


def _num(x: Any) -> Decimal | None:
    if x in (None, ""):
        return None
    try:
        v = Decimal(str(x))
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _path(rets: list[float]) -> tuple[float, float]:
    """(total return, max drawdown) in % of a run of log returns, starting at the anchor close (level 0)."""
    idx, peak, mdd = 0.0, 0.0, 0.0
    for x in rets:
        idx += x
        peak = max(peak, idx)
        mdd = min(mdd, idx - peak)
    return round((math.exp(idx) - 1) * 100, 1), round((math.exp(mdd) - 1) * 100, 1)


def calendar_status(cal: EgxCalendar) -> str:
    return (f"PROVISIONAL: calendar {cal.verification}; holidays listed {cal.covered_from}..{cal.covered_to} only, "
            "weekday counting outside")


def returns_of(bars: list[dict[str, Any]], masked: set[str], cal: EgxCalendar) -> list[dict[str, Any]]:
    """One record per consecutive pair of observations: anchor and end dates, sessions spanned, log return, class."""
    out = []
    obs = [(b["session"], float(_num(b["close"]) or 0)) for b in bars if (_num(b["close"]) or 0) > 0]
    for (d0, c0), (d1, c1) in zip(obs, obs[1:]):
        k = len(cal.sessions_between(date.fromisoformat(d0) + timedelta(days=1), date.fromisoformat(d1)))
        cls = "MASKED" if d1 in masked else ("DAILY" if k == 1 else ("GAP" if k > 1 else "OFF_CALENDAR"))
        out.append({"anchor": d0, "end": d1, "sessions": k, "lr": math.log(c1 / c0), "class": cls})
    return out


def describe(r: dict[str, Any], bars: list[dict[str, Any]], cal: EgxCalendar | None = None) -> dict[str, Any]:
    cal = cal or EgxCalendar.load()
    events, jumps = set(r["masks"]["event_ex_dates"]), set(r["masks"]["unexplained_jumps"])
    rets = returns_of(bars, events | jumps, cal)
    extreme = [f"{x['end']} {'event' if x['end'] in events else 'unexplained'} {math.exp(x['lr']) - 1:+.1%}"
               for x in rets if x["class"] == "MASKED"]
    gaps = [x for x in rets if x["class"] == "GAP"]
    # longest run of consecutive DAILY returns (masked, gap and off-calendar returns all break a segment)
    runs: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for x in rets:
        if x["class"] == "DAILY":
            cur.append(x)
        else:
            runs.append(cur)
            cur = []
    runs.append(cur)
    seg = max(runs, key=len)
    seg_ret, seg_mdd = _path([x["lr"] for x in seg]) if seg else (None, None)
    n_masked = sum(1 for x in rets if x["class"] == "MASKED")
    full: tuple[float | None, float | None]
    if n_masked:
        full_status, full = f"WITHHELD ({n_masked} masked session(s))", (None, None)
    else:
        full = _path([x["lr"] for x in rets]) if rets else (None, None)
        full_status = "COMPUTED on observed closes; " + (f"spans {len(gaps)} unresolved gap(s), drawdown observed only on available closes"
                                                          if gaps else "no gap under the provisional calendar")
    usable = [x for x in rets if x["class"] != "MASKED" and x["sessions"] >= 1]
    span = sum(x["sessions"] for x in usable)
    vols = [_num(b.get("volume")) for b in bars]
    proxy = [float(_num(b["close"]) or 0) * float(v) for b, v in zip(bars, vols) if v is not None]
    gap_text = "; ".join(f"{x['anchor']}->{x['end']} ({x['sessions']} sessions)" for x in gaps[:5])
    return {"ticker": r["ticker"], "isin": r["isin"], "basis_status": r.get("basis_status"), "calendar_status": calendar_status(cal),
            "first_observation": bars[0]["session"] if bars else None, "last_observation": bars[-1]["session"] if bars else None,
            "observations": len(bars), "returns": len(rets), "daily_returns": sum(1 for x in rets if x["class"] == "DAILY"),
            "gap_returns": len(gaps), "off_calendar_returns": sum(1 for x in rets if x["class"] == "OFF_CALENDAR"),
            "masked_returns": n_masked, "extreme_moves": "; ".join(extreme) or None,
            "unresolved_gaps": (gap_text + (f"; +{len(gaps) - 5} more" if len(gaps) > 5 else "")) or None,
            "full_period_status": full_status, "full_period_return_pct": full[0], "full_period_max_drawdown_pct": full[1],
            "segment_anchor": seg[0]["anchor"] if seg else None, "segment_end": seg[-1]["end"] if seg else None,
            "segment_observations": len(seg) + 1 if seg else 0, "segment_returns": len(seg),
            "segment_return_pct": seg_ret, "segment_max_drawdown_pct": seg_mdd,
            "segment_ann_vol_pct_250d": (round(statistics.stdev([x["lr"] for x in seg]) * math.sqrt(ANNUAL_SESSIONS) * 100, 1)
                                         if len(seg) > 2 else None),
            "censored_ann_vol_time_scaled_pct": (round(math.sqrt(ANNUAL_SESSIONS * sum(x["lr"] ** 2 for x in usable) / span) * 100, 1)
                                                 if len(usable) > 2 else None),
            "median_close_x_volume_proxy_egp_m": round(statistics.median(proxy) / 1e6, 2) if proxy else None,
            "volume_missing_days": sum(1 for v in vols if v is None), "zero_volume_days": sum(1 for v in vols if v is not None and v == 0)}


def profile(rows: list[dict], store: Store, cal: EgxCalendar | None = None) -> list[dict]:
    """One series per ISIN among the matrix's SUITABLE_LIMITED EGX histories (the latest, then the longest)."""
    cal = cal or EgxCalendar.load()
    best: dict[str, tuple] = {}
    for r in rows:
        if r["source"] != "EGX_PUBLIC_BETA" or r["research_close_only"] != "SUITABLE_LIMITED":
            continue
        key = (r["last_session"] or "", r["n_rows"])
        if r["isin"] not in best or key > best[r["isin"]][0]:
            best[r["isin"]] = (key, r)
    out = [describe(r, bars_of(store, r["series_id"]), cal) for _, r in best.values()]
    return sorted(out, key=lambda x: -(x["median_close_x_volume_proxy_egp_m"] or 0))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", required=True)
    ap.add_argument("--out-csv", required=True)
    ap.add_argument("--out-md")
    ap.add_argument("--now", help="ISO time for the matrix (default: now)")
    a = ap.parse_args(argv)
    st = load_settings(home=Path(a.home), mode="real")
    s = Store.open(st.db_path)
    cal = EgxCalendar.load()
    try:
        now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
        prof = profile(usage_matrix(s, now=now, calendar=cal), s, cal)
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
