"""Unified live market feed, EGX disclosure ingestion, and structured intelligence.

Consolidates what previously lived separately under ``aer/pipeline`` with the core
TradingView scanner, EGX calendar, lakehouse observation classifier, and Gemini
Interactions client so the application operates as one cohesive system.
"""
from __future__ import annotations

import os
from pathlib import Path

from egxlab.config import ROOT


def default_aer_db_path(root: Path | None = None) -> Path:
    """Resolve the canonical AER analytical DuckDB path (respecting ``EGXLAB_AER_DB``)."""
    env = os.environ.get("EGXLAB_AER_DB", "").strip()
    if env:
        return Path(env)
    return (root or ROOT) / "aer" / "data" / "aer.duckdb"


__all__ = [
    "default_aer_db_path",
    "llm",
    "radar",
    "refinery",
    "sync",
    "tv_scanner",
]
