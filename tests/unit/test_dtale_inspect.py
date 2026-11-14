"""Offline unit tests for T-080: D-Tale local copied-export inspection helper.

Verifies that:
1. Collector exports are copied to an isolated analyst scratch workspace before inspection.
2. Mutating or inspecting the copy leaves the authoritative export directory byte-identical
   (verified via SHA-256 tree manifests before and after inspection).
3. Tabular anomalies (missing prices, duplicate symbol/date rows, stale dates, suspicious OHLC/jumps)
   are deterministically detected.
4. D-Tale session binding refuses non-loopback hosts and refuses direct access to the authoritative source directory.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from egxlab.ops.dtale_inspect import (
    DtaleSecurityError,
    inspect_copied_collector_export,
    launch_dtale_on_copy,
    snapshot_export_tree,
    stage_collector_export_copy,
)


def _write_authoritative_export(root: Path) -> None:
    (root / "prices").mkdir(parents=True, exist_ok=True)
    (root / "prices" / "COMI.csv").write_text(
        "\n".join([
            "symbol,isin,date,open,high,low,close,volume",
            "COMI,EGS60121C018,2026-11-01,80.0,82.0,79.5,81.0,100000",
            "COMI,EGS60121C018,2026-11-01,80.0,82.0,79.5,81.0,100000",  # duplicate key
            "COMI,EGS60121C018,2026-11-02,81.0,83.0,80.5,,120000",       # missing close
            "COMI,EGS60121C018,2026-11-03,82.0,80.0,84.0,85.0,-10",      # high < low, close outside range, neg volume
            "COMI,EGS60121C018,2026-11-04,85.0,160.0,84.0,155.0,90000",  # oversized daily jump > 50%
        ]) + "\n",
        encoding="utf-8",
    )
    (root / "prices" / "HRHO.csv").write_text(
        "\n".join([
            "symbol,isin,date,open,high,low,close,volume",
            "HRHO,EGS69101C011,2026-10-15,21.0,21.5,20.8,21.2,50000",   # stale relative to 2026-11-05
        ]) + "\n",
        encoding="utf-8",
    )
    (root / "summary.json").write_text(json.dumps({"capture": "test_001"}) + "\n", encoding="utf-8")


def test_stage_inspect_and_protect_authoritative_export(tmp_path: Path) -> None:
    auth_root = tmp_path / "authoritative_export"
    scratch_root = tmp_path / "analyst_scratch"
    _write_authoritative_export(auth_root)
    before = snapshot_export_tree(auth_root)

    staged = stage_collector_export_copy(auth_root, scratch_root)
    assert staged.copy_mode == "ANALYST_SCRATCH_COPY_ONLY"
    assert staged.copy_root.resolve() != auth_root.resolve()
    assert staged.pre_snapshot.manifest_digest == before.manifest_digest

    # Simulate interactive analyst edits/deletions inside the scratch copy.
    (staged.copy_root / "summary.json").write_text('{"capture": "edited_in_scratch"}\n', encoding="utf-8")
    (staged.copy_root / "analyst_note.txt").write_text("scratch edit only\n", encoding="utf-8")

    report = inspect_copied_collector_export(
        staged,
        as_of_date=date(2026, 11, 5),
        stale_calendar_days=5,
        max_abs_daily_return=0.50,
    )
    assert report.source_integrity_verified is True
    assert report.post_snapshot.manifest_digest == before.manifest_digest
    assert snapshot_export_tree(auth_root).manifest_digest == before.manifest_digest

    assert len(report.missing_price_rows) >= 1
    assert any(d.symbol == "COMI" and d.session == "2026-11-01" for d in report.duplicate_keys)
    assert any(s.symbol == "HRHO" for s in report.stale_symbols)
    reasons = {r.reason for r in report.suspicious_value_rows}
    assert {"HIGH_BELOW_LOW", "CLOSE_OUTSIDE_RANGE", "NEGATIVE_VOLUME", "OVERSIZED_RETURN"} <= reasons


def test_dtale_launcher_enforces_localhost_and_isolated_copy_boundary(tmp_path: Path) -> None:
    auth_root = tmp_path / "authoritative_export"
    scratch_root = tmp_path / "analyst_scratch"
    _write_authoritative_export(auth_root)
    staged = stage_collector_export_copy(auth_root, scratch_root)

    with pytest.raises(DtaleSecurityError, match="loopback"):
        launch_dtale_on_copy(staged, "prices/COMI.csv", host="0.0.0.0")

    with pytest.raises(DtaleSecurityError, match="copy"):
        launch_dtale_on_copy(staged, "../authoritative_export/prices/COMI.csv", host="127.0.0.1")

    info = launch_dtale_on_copy(staged, "prices/COMI.csv", host="127.0.0.1", open_browser=False)
    assert info.target_path.resolve().parent.parent == staged.copy_root.resolve()
    assert info.row_count == 5
    assert info.host == "127.0.0.1"
    assert info.source_integrity_verified is True
