"""Collection catch-up: what the collector captured, which sessions it missed, and what has since arrived.

Read only. Only each capture's ``provenance.json`` (or ``interruption.json``) and the last good snapshot's ``quality.json``
are read, never rows or raw pages. The collector never backdates a closing snapshot, so a missed session's closing snapshot is
NOT_RECOVERABLE; end-of-day prices can only arrive through later EGX history captures (daily 30-day window, refresh, backfill).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import threading
from typing import Any
from zoneinfo import ZoneInfo

from egxlab.staging.core import EgxCalendar
from egxlab.staging.market_watch import (CaptureUnreadable, _capture_dirs, _normalize_interruption_provenance,
                                         _read_json_record, _read_provenance)

CAIRO = ZoneInfo("Africa/Cairo")
HISTORY_KINDS = ("daily", "refresh", "backfill")
HISTORY_WINDOW_DAYS = 30
NOTES = [
    "The EGX holiday calendar is unverified, so the list of missed sessions is provisional.",
    "A missed day's closing snapshot is never recovered: the collector does not backdate it.",
    "Later history requests show progress. Completion requires the missed session’s prices and expected securities.",
    "News and notice catch-up is not built yet.",
    "The collector runs as its own scheduled Windows task, independent of this app, and only while the PC is on.",
]
_cache_lock = threading.Lock()
_cache: dict[tuple[str, int, str, int, int], dict[str, Any]] = {}
_MIN = datetime.min.replace(tzinfo=timezone.utc)


def _utc(s: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _day(s: Any) -> date | None:
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def _scan(root: Path) -> dict[str, Any]:
    caps = list(_capture_dirs(root))
    latest_mtime_ns = 0
    latest_files = 0
    if caps:
        try:
            latest_mtime_ns = caps[-1].stat().st_mtime_ns
            latest_files = len(list(caps[-1].iterdir()))
        except OSError:
            pass
    key = (str(root / "captures"), len(caps), caps[-1].name if caps else "", latest_mtime_ns, latest_files)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    recs: list[dict[str, Any]] = []
    problems: list[dict[str, str]] = []
    for cap in caps:
        try:
            if (cap / "provenance.json").is_file():
                prov = _read_provenance(cap)
            else:
                prov = _normalize_interruption_provenance(_read_json_record(cap, "interruption.json"))
                if prov is None:
                    continue
        except CaptureUnreadable as e:
            problems.append({"capture": cap.name, "code": "PROVENANCE_UNREADABLE", "error": str(e)})
            continue
        recs.append({"capture": cap.name, "source": prov.get("source"), "kind": prov.get("kind"),
                     "day": _day(prov.get("day_key")), "fetched": _utc(prov.get("fetched_at_utc")),
                     "isin": prov.get("isin"), "error": str(prov["error"]) if prov.get("error") else None})
    for r in recs:
        if r["kind"] == "snapshot" and r["day"] is None:
            problems.append({"capture": r["capture"], "code": "DAY_KEY_UNREADABLE",
                             "error": "snapshot day_key is missing or invalid"})
    snaps = sorted((r for r in recs if r["kind"] == "snapshot"), key=lambda r: (r["fetched"] or _MIN, r["capture"]))
    ok = [r for r in snaps if not r["error"] and r["day"]]
    universe = None
    if ok:
        try:
            rc = json.loads((root / "captures" / ok[-1]["capture"] / "quality.json").read_text(encoding="utf-8")).get("row_count")
            universe = rc if isinstance(rc, int) and not isinstance(rc, bool) else None
        except (OSError, ValueError, AttributeError):
            pass
    out = {"recs": recs, "snaps": snaps, "ok": ok, "problems": problems, "universe": universe}
    with _cache_lock:
        _cache.clear()   # one collector folder per app: keep only the newest scan
        _cache[key] = out
    return out


def _run(r: dict[str, Any], *, attempt: bool = False) -> dict[str, Any]:
    d = {"session_date": r["day"], "collected_at_utc": r["fetched"], "capture": r["capture"]}
    if attempt:
        d |= {"status": "failed" if r["error"] else "succeeded", "error": r["error"]}
    return d


def collection_catch_up(collector_root: Path | None, *, now: datetime | None = None, calendar: EgxCalendar | None = None,
                        lookback_days: int = 30) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(CAIRO).date()
    out: dict[str, Any] = {
        "state": "UNAVAILABLE", "reason": None, "today": today, "today_session": False, "today_collected": False,
        "lookback_days": lookback_days, "last_success": None, "last_attempt": None, "missed_sessions": [],
        "beyond_calendar_dates": [], "calendar_covers_through": None, "calendar_verification": None,
        "problems": [], "notes": list(NOTES)}
    if collector_root is None:
        out["reason"] = "No collector folder is configured."
        return out
    root = Path(collector_root)
    if not root.is_dir():
        out["reason"] = f"The collector folder does not exist: {root}."
        return out
    scan = _scan(root)
    out["problems"] = scan["problems"]
    if not scan["snaps"]:
        out["reason"] = "The collector folder holds no snapshot capture."
        return out
    if not scan["ok"]:
        out["state"], out["reason"] = "PENDING", "No successful collection yet."
        out["last_attempt"] = _run(scan["snaps"][-1], attempt=True)
        return out
    cal = calendar or EgxCalendar.load()
    out["calendar_verification"], out["calendar_covers_through"] = cal.verification, cal.covered_to
    def _after_close(r: dict[str, Any]) -> bool:      # a snapshot taken before close + publish lag is not that day's collection
        if not r["fetched"] or not r["day"]:
            return False
        close_t = cal.session_hours(r["day"]).close_local
        return r["fetched"] > datetime.combine(r["day"], close_t, CAIRO) + timedelta(minutes=cal.publish_lag_minutes)

    ok_days = {r["day"] for r in scan["ok"] if _after_close(r)}
    tried_days = {r["day"] for r in scan["snaps"] if r["day"]}     # a capture exists (failed): the PC was on and it tried
    out["last_success"] = _run(scan["ok"][-1]) if scan["ok"] else None
    out["last_attempt"] = _run(scan["snaps"][-1], attempt=True)
    out["today_session"] = cal.covers(today) and cal.is_session(today)
    out["today_collected"] = today in ok_days
    firsts = [r["day"] for r in scan["snaps"] if r["day"]]
    start = max(min(firsts), today - timedelta(days=lookback_days)) if firsts else today
    d, end = start, today - timedelta(days=1)
    expected: list[date] = []
    while d <= end:
        if not cal.covers(d):
            if d.weekday() not in (4, 5):
                out["beyond_calendar_dates"].append(d)
        elif cal.is_session(d):
            expected.append(d)
        d += timedelta(days=1)
    universe = scan["universe"]
    hist = [r for r in scan["recs"] if r["source"] == "egx" and r["kind"] in HISTORY_KINDS and not r["error"]
            and r["fetched"] and r["day"] and r["isin"]]
    for sess in (x for x in expected if x not in ok_days):
        cutoff = datetime.combine(sess, cal.session_hours(sess).close_local, CAIRO) + timedelta(minutes=cal.publish_lag_minutes)
        n = len({r["isin"] for r in hist if r["fetched"] > cutoff
                 and sess <= r["day"] <= sess + timedelta(days=HISTORY_WINDOW_DAYS)})
        # These files attest requests, not date-level price bars or the expected universe.
        hs = "PARTIAL" if n else "PENDING"
        out["missed_sessions"].append({"session_date": sess, "attempted": sess in tried_days,
                                       "closing_snapshot": "NOT_RECOVERABLE",
                                       "history_securities": n, "universe": universe, "history_state": hs})
    calendar_unknown = bool(out["beyond_calendar_dates"]) or (today.weekday() not in (4, 5) and not cal.covers(today))
    if calendar_unknown:
        out["reason"] = "Collection freshness is unknown for dates outside the calendar range."
    elif out["missed_sessions"]:
        out["reason"] = "Price-history coverage for the missed sessions has not been verified."
    out["state"] = "PENDING" if out["missed_sessions"] or calendar_unknown else "UP_TO_DATE"
    return out
