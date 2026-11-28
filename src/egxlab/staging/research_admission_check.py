"""Read-only staging-to-research admission readiness evaluator.

Checks official snapshot histories (and optional EODHD cross-source reconciliation)
against bar-count, finite-Decimal price, monotonic-date, and conflict gates.
Never mutates stores or admits canonical bars (``canonical_admitted=False``,
``calendar_verified=False``).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
from typing import Any, Literal

from egxlab.market.build import latest_snapshot
from egxlab.staging.daily_enrichment import reconcile_eodhd_vs_official

_SERIES_ID_RE = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True)
class SecurityAdmissionStatus:
    isin: str
    symbol: str
    bar_count: int
    earliest_date: str | None
    latest_date: str | None
    status: str
    reasons: tuple[str, ...]
    cross_source_status: str
    calendar_verified: Literal[False] = False


def evaluate_admission_readiness(
    market_home: Path,
    eodhd_home: Path | None = None,
    *,
    min_bars: int = 60,
) -> dict[str, Any]:
    """Evaluate per-security readiness for research-only replay without admitting bars."""
    if type(min_bars) is not int or min_bars < 1:
        raise ValueError("min_bars must be a positive integer")
    snap_path = latest_snapshot(market_home)
    if snap_path is None:
        return {
            "status": "NO_OFFICIAL_SNAPSHOT",
            "calendar_verified": False,
            "canonical_admitted": False,
            "securities_total": 0,
            "counts_by_status": {},
            "securities": [],
        }

    snap = json.loads(snap_path.read_text(encoding="utf-8-sig"))
    recon_by_isin: dict[str, dict[str, Any]] = {}
    if eodhd_home is not None and eodhd_home.is_dir():
        recon = reconcile_eodhd_vs_official(market_home, eodhd_home)
        for item in recon.get("stocks", []):
            recon_by_isin[str(item.get("isin") or "")] = item

    rows: list[SecurityAdmissionStatus] = []
    counts: dict[str, int] = {
        "ELIGIBLE_RESEARCH_ONLY": 0,
        "QUARANTINED_CONFLICT": 0,
        "INSUFFICIENT_HISTORY": 0,
    }
    for card in snap.get("securities", []):
        if not isinstance(card, dict):
            continue
        isin = str(card.get("isin") or "")
        symbol = str(card.get("symbol") or (card.get("provider_tickers") or {}).get("egx") or isin)
        hist = card.get("history") if isinstance(card.get("history"), dict) else {}
        series_id = hist.get("series_id")
        reasons: list[str] = []
        dates: list[date] = []
        bad_prices = False

        if hist.get("available") and isinstance(series_id, str) and _SERIES_ID_RE.fullmatch(series_id):
            hist_file = market_home / "history" / f"{series_id}.json"
            if hist_file.is_file():
                doc = json.loads(hist_file.read_bytes().decode("utf-8-sig"), parse_float=Decimal)
                for pt in doc.get("points", []):
                    if not isinstance(pt, dict):
                        continue
                    try:
                        day = date.fromisoformat(str(pt.get("session") or ""))
                        close = Decimal(str(pt.get("close")))
                        if not close.is_finite() or close <= 0:
                            bad_prices = True
                            continue
                        dates.append(day)
                    except (ValueError, ArithmeticError):
                        bad_prices = True
            else:
                reasons.append("missing_history_file")
        else:
            reasons.append("no_official_history")

        unique_dates = sorted(set(dates))
        if len(unique_dates) != len(dates):
            reasons.append("duplicate_official_dates")
        if bad_prices:
            reasons.append("non_positive_or_invalid_close")
        if len(unique_dates) < min_bars:
            reasons.append(f"below_min_bars_{min_bars}")

        recon_item = recon_by_isin.get(isin)
        cross_status = "UNCHECKED"
        has_conflict = False
        if recon_item is not None:
            cnts = recon_item.get("counts", {})
            if recon_item.get("conflict_count", 0) > 0:
                has_conflict = True
                cross_status = "CONFLICT_OR_SPLIT_BASIS_DIFF"
                reasons.append("cross_source_conflict_or_split_basis")
            elif cnts.get("MATCH", 0) or cnts.get("ROUNDING_DIFF", 0):
                cross_status = "CORROBORATED_WITH_EODHD"
            elif cnts.get("PRIMARY_MISSING_SECONDARY_PRESENT", 0):
                cross_status = "EODHD_ONLY"
            else:
                cross_status = "NO_OVERLAP"

        if bad_prices or has_conflict or len(unique_dates) != len(dates):
            status = "QUARANTINED_CONFLICT"
        elif len(unique_dates) < min_bars:
            status = "INSUFFICIENT_HISTORY"
        else:
            status = "ELIGIBLE_RESEARCH_ONLY"

        counts[status] += 1
        rows.append(
            SecurityAdmissionStatus(
                isin=isin,
                symbol=symbol,
                bar_count=len(unique_dates),
                earliest_date=unique_dates[0].isoformat() if unique_dates else None,
                latest_date=unique_dates[-1].isoformat() if unique_dates else None,
                status=status,
                reasons=tuple(reasons),
                cross_source_status=cross_status,
            )
        )

    return {
        "status": "OK",
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "snapshot_file": snap_path.name,
        "min_bars": min_bars,
        "calendar_verified": False,
        "canonical_admitted": False,
        "securities_total": len(rows),
        "counts_by_status": counts,
        "securities": [asdict(r) for r in rows],
    }


__all__ = ["SecurityAdmissionStatus", "evaluate_admission_readiness"]
