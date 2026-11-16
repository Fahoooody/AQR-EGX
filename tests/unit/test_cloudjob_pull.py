"""How the local application gets the cloud's newest approved snapshot (T-094).

The local app serves whatever ``latest_snapshot`` finds in its market home: files named by the index *and* files present
but missing from it, ranked by the snapshot's own build time. So retrieval only has to put a servable snapshot and the
history files it references into that folder, with every byte verified, and leave a receipt saying where it came from.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from egxlab.ops.cloudjob import cli
from egxlab.ops.cloudjob import state as S


def snapshot(name: str, *, state: str = "COMPLETE", publishable: bool = True, built: str = "2026-11-16T17:34:21+00:00",
             series: list[str] | None = None) -> dict:
    cards = [{"isin": f"EGS00000000{index}", "history": {"series_id": value}}
             for index, value in enumerate(series or [])]
    return {"schema": "aqr.market.snapshot/1", "built_at_utc": built, "published_at_utc": built,
            "outcome": {"state": state, "exit_code": 0 if state == "COMPLETE" else 2, "publishable": publishable},
            "securities": cards, "counts": {"securities": len(cards)}}


def publish(store, name: str, document: dict, *, history: dict[str, list] | None = None) -> None:
    """Publish a snapshot the way the build does: histories first, addressed by their own hash, then the document."""
    objects = store.read_json(S.MARKET_OBJECTS) or {}
    digests = []
    for body in (history or {}).values():
        blob = json.dumps(body).encode()
        digest = hashlib.sha256(blob).hexdigest()
        source = Path(store.root) / "_tmp_history.json"
        source.write_bytes(blob)
        store.put(source, f"{S.MARKET_PREFIX}/history/{digest}.json")
        source.unlink()
        objects[f"history/{digest}.json"] = {"sha256": digest, "size": len(blob), "generation": 1,
                                             "uploaded_at_utc": "2026-11-16T17:35:00+00:00", "run_id": "r"}
        digests.append(digest)
    for card, digest in zip(document.get("securities") or [], digests):
        card["history"]["series_id"] = digest
    payload = json.dumps(document, indent=1).encode()
    path = Path(store.root) / "_tmp_snapshot.json"
    path.write_bytes(payload)
    info = store.put(path, f"{S.MARKET_PREFIX}/{name}")
    path.unlink()
    objects[name] = {"sha256": hashlib.sha256(payload).hexdigest(), "size": len(payload),
                     "generation": info.generation, "uploaded_at_utc": "2026-11-16T17:35:00+00:00", "run_id": "r"}
    store.write_json(S.MARKET_OBJECTS, objects)


@pytest.fixture()
def store(tmp_path):
    from egxlab.ops.cloudjob.store import LocalDirStore
    return LocalDirStore(tmp_path / "bucket")


def test_the_newest_servable_snapshot_and_its_history_are_pulled(monkeypatch, store, tmp_path):
    monkeypatch.setenv("AQR_STATE_DIR", str(store.root))
    publish(store, "market_snapshot_20261116T173421Z.json", snapshot("a", series=["abc123"]),
            history={"abc123": [{"date": "2026-11-16", "close": "10.5"}]})
    local = tmp_path / "local_market"

    assert cli.main(["pull", "--market-home", str(local)]) == 0
    assert (local / "market_snapshot_20261116T173421Z.json").is_file()
    histories = list((local / "history").glob("*.json"))
    assert len(histories) == 1
    # A history file is addressed by its own content hash, and that is what was verified on the way in.
    assert hashlib.sha256(histories[0].read_bytes()).hexdigest() == histories[0].stem
    receipt = json.loads((local / ".cloud_pull.json").read_text(encoding="utf-8"))
    assert receipt["snapshot"] == "market_snapshot_20261116T173421Z.json"
    assert receipt["outcome_state"] == "COMPLETE"
    assert receipt["history_files"] == 1
    assert receipt["admission"] == "RESEARCH_ONLY"


def test_a_failed_or_empty_snapshot_is_never_pulled(monkeypatch, store, tmp_path):
    monkeypatch.setenv("AQR_STATE_DIR", str(store.root))
    publish(store, "market_snapshot_20261115T173421Z.json", snapshot("good"))
    publish(store, "market_snapshot_20261116T173421Z.json",
            snapshot("bad", state="FAILED", publishable=False, built="2026-11-16T17:34:21+00:00"))
    local = tmp_path / "local_market"

    assert cli.main(["pull", "--market-home", str(local)]) == 0
    assert (local / "market_snapshot_20261115T173421Z.json").is_file()
    assert not (local / "market_snapshot_20261116T173421Z.json").exists()


def test_a_snapshot_whose_bytes_do_not_match_its_recorded_hash_is_refused(monkeypatch, store, tmp_path):
    monkeypatch.setenv("AQR_STATE_DIR", str(store.root))
    publish(store, "market_snapshot_20261115T173421Z.json", snapshot("good"))
    publish(store, "market_snapshot_20261116T173421Z.json", snapshot("newer"))
    objects = store.read_json(S.MARKET_OBJECTS)
    objects["market_snapshot_20261116T173421Z.json"]["sha256"] = "0" * 64      # a record that does not match
    store.write_json(S.MARKET_OBJECTS, objects)
    local = tmp_path / "local_market"

    assert cli.main(["pull", "--market-home", str(local)]) == 0
    assert (local / "market_snapshot_20261115T173421Z.json").is_file()
    assert not (local / "market_snapshot_20261116T173421Z.json").exists()


def test_pulling_nothing_reports_it_rather_than_inventing_a_snapshot(monkeypatch, store, tmp_path):
    monkeypatch.setenv("AQR_STATE_DIR", str(store.root))
    local = tmp_path / "local_market"
    assert cli.main(["pull", "--market-home", str(local)]) == 1
    assert not (local / ".cloud_pull.json").exists()


def test_a_pull_is_repeatable_and_does_not_duplicate_history(monkeypatch, store, tmp_path):
    monkeypatch.setenv("AQR_STATE_DIR", str(store.root))
    publish(store, "market_snapshot_20261116T173421Z.json", snapshot("a", series=["abc123"]),
            history={"abc123": [{"date": "2026-11-16"}]})
    local = tmp_path / "local_market"
    assert cli.main(["pull", "--market-home", str(local)]) == 0
    first = json.loads((local / ".cloud_pull.json").read_text(encoding="utf-8"))
    assert cli.main(["pull", "--market-home", str(local)]) == 0
    second = json.loads((local / ".cloud_pull.json").read_text(encoding="utf-8"))
    assert second["snapshot"] == first["snapshot"]
    assert second["history_files"] == 0                     # already local, and its hash already matched
