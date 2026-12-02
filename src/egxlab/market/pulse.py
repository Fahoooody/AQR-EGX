"""Descriptive breadth and relative volume from one retained EGX snapshot's histories."""
from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import Any, Mapping

from egxlab.staging.bar_reconciliation import BarObservation
from egxlab.staging.daily_enrichment import _load_official_bars

VOLUME_WINDOW = 20
VOLUME_THRESHOLD = Decimal("2")
RESULT_LIMIT = 10


def summarize_pulse(
    histories: Mapping[str, Mapping[date, BarObservation]], *,
    equities: int, snapshot_file: str | None,
) -> dict[str, Any]:
    days = sorted({day for bars in histories.values() for day in bars})
    measured = days[-1] if days else None
    previous = days[-2] if len(days) >= 2 else None
    baseline = days[-VOLUME_WINDOW - 1:-1]
    directions: Counter[str] = Counter()
    volume_coverage = 0
    unusual = []
    for isin, bars in histories.items():
        current = bars.get(measured) if measured else None
        if current is None:
            continue
        prior = bars.get(previous) if previous else None
        if prior is not None and current.adjustment_basis == prior.adjustment_basis:
            direction = ("advancing" if current.close > prior.close else
                         "declining" if current.close < prior.close else "unchanged")
            directions[direction] += 1
        if len(baseline) < VOLUME_WINDOW or current.volume is None:
            continue
        volumes = [bars[day].volume for day in baseline if day in bars]
        if len(volumes) != VOLUME_WINDOW or any(volume is None for volume in volumes):
            continue
        typical = median(volume for volume in volumes if volume is not None)
        if typical <= 0:
            continue
        volume_coverage += 1
        multiple = current.volume / typical
        if multiple >= VOLUME_THRESHOLD:
            unusual.append((multiple, isin, current.volume, typical))
    unusual.sort(key=lambda item: (-item[0], item[1]))
    return {
        "snapshot_file": snapshot_file, "observed_date": measured, "previous_observed_date": previous,
        "equities": equities, "with_history": len(histories), "breadth_coverage": sum(directions.values()),
        "advancing": directions["advancing"], "declining": directions["declining"],
        "unchanged": directions["unchanged"], "volume_coverage": volume_coverage,
        "baseline_count": VOLUME_WINDOW, "volume_threshold": str(VOLUME_THRESHOLD),
        "unusual_count": len(unusual),
        "unusual": [{"isin": isin, "volume": str(volume), "median_volume": str(typical), "multiple": str(multiple)}
                    for multiple, isin, volume, typical in unusual[:RESULT_LIMIT]],
    }


def build_market_pulse(market_home: Path | None, snapshot: dict[str, Any] | None, *, cutoff: date | None) -> dict[str, Any]:
    doc = snapshot or {}
    cards = {card["isin"]: card for card in (doc.get("securities") or [])
             if card.get("isin") and card.get("instrument_type") == "EQUITY"}
    histories: dict[str, dict[date, BarObservation]] = {}
    tickers = {}
    if market_home is not None and cutoff is not None:
        for isin, card in cards.items():
            hist = card.get("history") or {}
            if hist.get("source") != "EGX_PUBLIC_BETA" or "QUARANTINED" in str(hist.get("quality") or ""):
                continue
            try:
                bars, problems = _load_official_bars(market_home, card)
            except OSError:
                continue
            if problems:
                continue
            usable = {bar.session_date: bar for bar in bars if bar.session_date <= cutoff}
            if usable:
                histories[isin] = usable
                tickers[isin] = (card.get("provider_tickers") or {}).get("egx") or isin
    data = summarize_pulse(histories, equities=len(cards), snapshot_file=doc.get("_file"))
    for row in data["unusual"]:
        row["ticker"] = tickers[row["isin"]]
    return data
