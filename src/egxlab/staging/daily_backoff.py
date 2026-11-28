"""Per-ISIN daily failure backoff helper for EGX history collection.

Prevents the daily collector from repeatedly burning scarce EGX daily calls on
ISINs whose most recent network attempt failed (for example F5 WAF HTTP-200 HTML
rejections) within ``DAILY_FAILED_BACKOFF_DAYS`` Cairo days.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Mapping, Sequence

DAILY_FAILED_BACKOFF_DAYS = 7


def select_daily_candidates(
    securities: Sequence[Mapping[str, Any]],
    last_captured: Mapping[str, str],
    last_failed: Mapping[str, str],
    *,
    today_cairo: date,
    backoff_days: int = DAILY_FAILED_BACKOFF_DAYS,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Filter out recently failed ISINs (unless ``force=True``) and sort oldest-captured first."""
    if type(backoff_days) is not int or backoff_days < 0:
        raise ValueError("backoff_days must be a non-negative integer")
    cutoff = (today_cairo - timedelta(days=backoff_days)).isoformat()
    selected: list[dict[str, Any]] = []
    for row in securities:
        isin = row.get("isin")
        if not isinstance(isin, str) or not isin:
            continue
        failed_day = last_failed.get(isin)
        captured_day = last_captured.get(isin, "")
        if not force and failed_day and failed_day > cutoff and (not captured_day or failed_day >= captured_day[:10]):
            continue
        selected.append(dict(row))
    selected.sort(key=lambda row: (last_captured.get(row["isin"], ""), row["isin"]))
    return selected


__all__ = ["DAILY_FAILED_BACKOFF_DAYS", "select_daily_candidates"]
