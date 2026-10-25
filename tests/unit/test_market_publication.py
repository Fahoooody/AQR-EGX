"""Publication of market snapshots: what is kept, what a snapshot resolves to, and what is refused.

A market home is evidence, so publication has three jobs the previous implementation did not do:
* a later build must not replace an earlier snapshot's history (the histories are content-addressed, and each snapshot
  names the address it was built with);
* two builds must not lose each other's index entry, and a reader must never see a half-written document;
* a corrupt or explicitly unpublished snapshot must not be served, and must not hide the last good one.

A field read from a capture may not become a path segment: a non-ISIN history key is refused, and the refusal is recorded.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest

from egxlab.market import build as B

ISIN = "EGS60121C018"
T1 = "2026-10-25T10:00:00+00:00"
T2 = "2026-10-25T11:00:00+00:00"


def _points(closes: list[float]) -> list[dict]:
    return [{"session": f"2026-10-{20 + i:02d}", "close": c, "volume": 100 * (i + 1), "price_basis": "UNKNOWN"}
            for i, c in enumerate(closes)]


def _doc(built: str, closes: list[float] | None = None, *, isin: str = ISIN, outcome: dict | None = None) -> dict:
    doc = {"schema": B.SCHEMA, "builder": "test", "built_at_utc": built,
           "collection": [], "counts": {"securities": 1},
           "securities": [{"isin": isin, "history": {"available": closes is not None, "series_id": None}}]}
    if closes is not None:
        doc["_bars"] = {isin: _points(closes)}
    if outcome is not None:
        doc["outcome"] = outcome
    return doc


def _history_files(home: Path) -> list[Path]:
    return sorted(p for p in (home / "history").glob("*.json"))


def test_a_later_build_does_not_replace_an_earlier_builds_history(tmp_path):
    """The series is addressed by its content. Two builds that observe different sessions keep two files, and the first
    snapshot still points at the bytes it was built with."""
    home = tmp_path / "home"
    first = B.write_snapshot(_doc(T1, [120.0, 121.0]), home)
    second = B.write_snapshot(_doc(T2, [120.0, 121.0, 122.03]), home)
    files = _history_files(home)
    assert len(files) == 2
    sid1 = json.loads(first.read_text(encoding="utf-8"))["securities"][0]["history"]["series_id"]
    sid2 = json.loads(second.read_text(encoding="utf-8"))["securities"][0]["history"]["series_id"]
    assert sid1 != sid2
    served = json.loads((home / "history" / f"{sid1}.json").read_text(encoding="utf-8"))
    assert [p["close"] for p in served["points"]] == [120.0, 121.0]      # the first build's evidence is intact


def test_the_same_series_is_stored_once(tmp_path):
    home = tmp_path / "home"
    B.write_snapshot(_doc(T1, [120.0, 121.0]), home)
    B.write_snapshot(_doc(T2, [120.0, 121.0]), home)
    assert len(_history_files(home)) == 1


def test_a_non_isin_history_key_is_refused_and_never_becomes_a_path(tmp_path):
    """S-10: ``../../escaped_isin`` in ``_bars`` wrote ``escaped_isin.json`` OUTSIDE the market home."""
    home = tmp_path / "home"
    doc = _doc(T1)
    doc["_bars"] = {"../../escaped_isin": _points([1.0])}
    B.write_snapshot(doc, home)
    assert not (tmp_path / "escaped_isin.json").exists()
    written = json.loads((home / "market_snapshot_20261025T100000Z.json").read_text(encoding="utf-8"))
    assert written["history_problems"][0]["isin"] == "../../escaped_isin"
    assert _history_files(home) == []


def test_concurrent_builds_do_not_drop_each_others_index_entry(tmp_path):
    home = tmp_path / "home"

    def write(i: int) -> Path:
        stamp = f"2026-10-25T10:00:{i:02d}+00:00"
        return B.write_snapshot({"schema": B.SCHEMA, "built_at_utc": stamp, "securities": [], "counts": {},
                                 "collection": []}, home)

    with ThreadPoolExecutor(max_workers=6) as pool:
        paths = list(pool.map(write, range(6)))
    entries = json.loads((home / "index.json").read_text(encoding="utf-8"))["snapshots"]
    assert sorted(e["file"] for e in entries) == sorted(p.name for p in paths)
    for p in paths:
        assert json.loads(p.read_text(encoding="utf-8"))["schema"] == B.SCHEMA     # no half-written document
    assert B.latest_snapshot(home) == max(paths, key=lambda p: p.name)


def test_a_truncated_snapshot_is_skipped_and_the_previous_one_keeps_serving(tmp_path):
    """S-13/S-16: a truncated file used to read as "nothing has been built", hiding a good snapshot behind it."""
    home = tmp_path / "home"
    good = B.write_snapshot(_doc(T1, [120.0]), home)
    bad = home / "market_snapshot_20261025T110000Z.json"
    bad.write_text('{"schema": "aqr.market.snapshot/1", "built', encoding="utf-8")
    problems: list[str] = []
    assert B.latest_snapshot(home, problems) == good
    assert any(bad.name in p and "not valid JSON" in p for p in problems)


def test_a_snapshot_of_the_wrong_schema_is_not_served(tmp_path):
    home = tmp_path / "home"
    good = B.write_snapshot(_doc(T1), home)
    (home / "market_snapshot_20261025T110000Z.json").write_text(json.dumps({"schema": "other/1", "built_at_utc": T2}),
                                                               encoding="utf-8")
    assert B.latest_snapshot(home) == good


def test_an_unpublished_snapshot_does_not_replace_the_last_good_one(tmp_path):
    """An EMPTY/FAILED attempt is written as evidence but marked unpublishable; it must not become the served state."""
    home = tmp_path / "home"
    good = B.write_snapshot(_doc(T1), home)
    second = B.write_snapshot(_doc(T2, outcome={"state": "EMPTY", "publishable": False}), home)
    assert second.is_file()
    problems: list[str] = []
    assert B.latest_snapshot(home, problems) == good
    assert any(second.name in p and "EMPTY" in p for p in problems)


def test_a_snapshot_missing_from_the_index_is_still_found(tmp_path):
    """A lost index entry must not hide a snapshot that exists: the index is an aid, not the only witness."""
    home = tmp_path / "home"
    first = B.write_snapshot(_doc(T1), home)
    second = B.write_snapshot(_doc(T2), home)
    index = json.loads((home / "index.json").read_text(encoding="utf-8"))
    index["snapshots"] = [e for e in index["snapshots"] if e["file"] != second.name]
    (home / "index.json").write_text(json.dumps(index), encoding="utf-8")
    assert B.latest_snapshot(home) == second
    assert first.is_file()


def test_an_index_entry_pointing_outside_the_home_is_ignored(tmp_path):
    home = tmp_path / "home"
    good = B.write_snapshot(_doc(T1), home)
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"schema": B.SCHEMA, "built_at_utc": "2027-01-01T00:00:00+00:00"}),
                       encoding="utf-8")
    index = json.loads((home / "index.json").read_text(encoding="utf-8"))
    index["snapshots"].append({"file": "../outside.json", "built_at_utc": "2027-01-01T00:00:00+00:00"})
    (home / "index.json").write_text(json.dumps(index), encoding="utf-8")
    assert B.latest_snapshot(home) == good


def test_latest_snapshot_orders_by_parsed_time_not_by_string(tmp_path):
    """``2026-10-25T09:00:00+02:00`` is EARLIER than ``2026-10-25T08:00:00+00:00``; sorting the strings would say otherwise."""
    home = tmp_path / "home"
    early = B.write_snapshot(_doc("2026-10-25T09:00:00+02:00"), home)
    late = B.write_snapshot(_doc("2026-10-25T08:00:00+00:00"), home)
    assert B.latest_snapshot(home) == late
    assert early.is_file()
