"""Sweep the existing EGX collector's unused daily capacity after the evening capture."""
import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import sys
from zoneinfo import ZoneInfo

from egxlab.staging.collector_bridge import snapshot

CAIRO = ZoneInfo("Africa/Cairo")
DAILY_EGX_CAP = 25
RETRY_DAYS = 7
FULL_HISTORY_DAYS = 1095


def plan_history(db, now):
    """Pick missing histories first and rotate completed histories by their full-capture date."""
    day = now.astimezone(CAIRO).date()
    day_key = day.isoformat()
    used = db.execute("SELECT count(*) FROM provider_calls WHERE source='egx' AND cairo_day=?", (day_key,)).fetchone()[0]
    cap = max(0, DAILY_EGX_CAP - used)
    plan = {"cairo_day": day_key, "window_days": FULL_HISTORY_DAYS, "daily_cap": DAILY_EGX_CAP,
            "calls_used": used, "remaining": cap, "selected": [], "admission": "RESEARCH_ONLY"}
    state = db.execute("SELECT cooldown_until_utc FROM source_state WHERE source='egx'").fetchone()
    until = state[0] if state else None
    if until and datetime.fromisoformat(until) > now:
        return {**plan, "status": "COOLDOWN", "until": until}
    if not cap:
        return {**plan, "status": "DAILY_CAP_REACHED"}
    captured = db.execute("""
        SELECT 1 FROM tasks t JOIN attempts a ON a.task_id=t.id JOIN captures c ON c.attempt_id=a.id
        WHERE t.source='egx' AND t.kind='snapshot' AND t.key='current-market:evening'
          AND t.day_key=? AND a.origin='network' AND a.status='succeeded' AND c.row_count>0
        LIMIT 1
    """, (day_key,)).fetchone()
    if not captured:
        return {**plan, "status": "NO_EVENING_CAPTURE"}

    rows = db.execute("""
        SELECT s.isin, s.symbol, a.id, a.cairo_day, a.status, t.kind, c.row_count
        FROM securities s
        LEFT JOIN tasks t ON t.isin=s.isin AND t.source='egx' AND t.kind IN ('backfill','refresh','daily')
        LEFT JOIN attempts a ON a.task_id=t.id AND a.origin='network'
        LEFT JOIN captures c ON c.attempt_id=a.id
        WHERE s.active_current=1 ORDER BY s.isin, a.id DESC
    """)
    names = {}
    for row in rows:
        isin, symbol, attempt, date, status, kind, count = row
        item = names.setdefault(isin, {"isin": isin, "symbol": symbol, "last_full_day": None,
                                       "last_attempt_day": None, "last_attempt_status": None})
        if attempt is None:
            continue
        if item["last_attempt_day"] is None:
            item.update(last_attempt_day=date, last_attempt_status=status)
        if kind in ("backfill", "refresh") and status == "succeeded" and count:
            item["last_full_day"] = max(item["last_full_day"] or date, date)
    recent = (day - timedelta(days=RETRY_DAYS)).isoformat()
    selected = [item for item in names.values()
                if item["last_attempt_day"] != day_key
                and item["last_attempt_status"] != "running"
                and (item["last_attempt_status"] not in ("failed", "captured_quarantined")
                     or item["last_attempt_day"] <= recent)
                and (item["last_full_day"] is None or item["last_full_day"] <= recent)]
    selected.sort(key=lambda item: (item["last_full_day"] or "", item["last_attempt_day"] or "", item["isin"]))
    return {**plan, "status": "READY" if selected else "NO_ELIGIBLE_HISTORIES", "selected": selected[:cap]}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--collector-root", type=Path, required=True)
    args.add_argument("--collector-python", type=Path, required=True)
    args.add_argument("--plan-only", action="store_true")
    settings = args.parse_args()
    now = datetime.now(CAIRO)
    with snapshot(settings.collector_root) as receipt:
        plan = plan_history(receipt.conn, now)
    print(json.dumps(plan, indent=2), flush=True)
    if settings.plan_only or not plan["selected"]:
        return 0
    if datetime.now(CAIRO).date() != now.date():
        raise RuntimeError("Cairo day changed after the backfill was planned")
    collector = settings.collector_root.parent / "collect.py"
    if not collector.is_file():
        raise FileNotFoundError(collector)
    return subprocess.call([
        str(settings.collector_python), "-B", "-X", "utf8", str(collector), "--root", str(settings.collector_root),
        "collect", "--source", "egx", "--refresh", "--limit", str(len(plan["selected"])),
        "--daily-call-cap", str(DAILY_EGX_CAP), "--interval", "2", "--symbols",
        *(item["isin"] for item in plan["selected"]),
    ], cwd=collector.parent)


if __name__ == "__main__":
    sys.exit(main())
