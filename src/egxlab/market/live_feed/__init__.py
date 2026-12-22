"""Unified live market feed, EGX disclosure ingestion, and structured intelligence.

Consolidates what previously lived separately under ``aer/pipeline`` with the core
TradingView scanner, EGX calendar, lakehouse observation classifier, and Gemini
Interactions client so the application operates as one cohesive system.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil

from egxlab.config import ROOT


def maybe_migrate_legacy_aer_db(
    target_path: Path,
    *,
    mode: str = "real",
    legacy_path: Path | None = None,
) -> bool:
    """Copy legacy ``aer/data/aer.duckdb`` non-destructively into runtime ``target_path`` on first real load."""
    if mode != "real" or target_path.exists():
        return False
    src = Path(legacy_path) if legacy_path is not None else (ROOT / "aer" / "data" / "aer.duckdb")
    if not src.is_file():
        return False
    try:
        if src.resolve() == target_path.resolve():
            return False
    except OSError:
        return False
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = target_path.with_suffix(".duckdb.tmp")
    shutil.copy2(src, tmp)
    src_wal = Path(f"{src}.wal")
    if src_wal.is_file():                           # rows DuckDB has not folded into the main file yet
        shutil.copy2(src_wal, f"{target_path}.wal")
    os.replace(tmp, target_path)
    return True


def default_aer_db_path(
    root: Path | None = None,
    *,
    mode: str | None = None,
    home_dir: Path | None = None,
    migrate: bool = False,
) -> Path:
    """Resolve the canonical AER analytical DuckDB path (respecting ``EGXLAB_AER_DB`` and ``home_dir``)."""
    env = os.environ.get("EGXLAB_AER_DB", "").strip()
    if env:
        return Path(env)
    if home_dir is not None and mode == "real":
        target = Path(home_dir) / "aer.duckdb"
        if migrate:
            maybe_migrate_legacy_aer_db(target, mode=mode)
        return target
    if home_dir is not None and mode == "demo":
        return Path(home_dir) / "demo_aer.duckdb"
    return (root or ROOT) / "aer" / "data" / "aer.duckdb"


__all__ = [
    "default_aer_db_path",
    "llm",
    "radar",
    "refinery",
    "sync",
    "tv_scanner",
]
