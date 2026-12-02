"""Durable state: the lease, the SQLite round trip, and what survives a failed run (T-094).

The claims under test are the ones the owner asked for: SQLite is restored to local storage before it is opened, a
consistent backup is saved afterward, two executions cannot write at once, and a failed run leaves the last good
state recoverable rather than replacing it.
"""
from __future__ import annotations

import importlib.util
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from egxlab.ops.cloudjob import state as S
from egxlab.ops.cloudjob.store import LocalDirStore, StoreConflict, sha256_file

REPO = Path(__file__).resolve().parents[2]


def collector_module():
    """The packaged collector, imported as a module, so the schema under test is the real one."""
    path = REPO / "cloud" / "collector" / "collect.py"
    spec = importlib.util.spec_from_file_location("aqr_packaged_collect", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def make_db(path: Path, *, securities: int = 2, tasks: int = 3) -> Path:
    """A collector-shaped database, built from the collector's own schema."""
    schema = collector_module().SCHEMA
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    try:
        connection.executescript(schema)
        for index in range(securities):
            connection.execute("INSERT INTO securities(isin,symbol,mapping_json,mapping_sha256) VALUES (?,?,?,?)",
                               (f"EGS0000000{index:02d}", f"SYM{index}.CA", "{}", "0" * 64))
        for index in range(tasks):
            connection.execute("INSERT INTO tasks(source,kind,key,day_key) VALUES (?,?,?,?)",
                               ("egx", "daily", f"key{index}", ""))
        connection.commit()
    finally:
        connection.close()
    return path


def test_a_consistent_copy_verifies_and_carries_the_rows(tmp_path):
    source = make_db(tmp_path / "live" / "manifest.sqlite", securities=4, tasks=6)
    copy = S.sqlite_backup(source, tmp_path / "copy" / "manifest.sqlite")
    verified = S.verify_sqlite(copy)
    assert verified["integrity"] == "ok"
    assert verified["counts"]["securities"] == 4
    assert verified["counts"]["tasks"] == 6
    assert verified["sha256"] == sha256_file(copy)


def test_a_copy_that_is_not_a_collector_database_is_refused(tmp_path):
    broken = tmp_path / "broken.sqlite"
    connection = sqlite3.connect(str(broken))
    connection.execute("CREATE TABLE unrelated(x INTEGER)")
    connection.commit()
    connection.close()
    with pytest.raises(ValueError, match="missing tables"):
        S.verify_sqlite(broken)
    empty = tmp_path / "empty.sqlite"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="missing or empty"):
        S.verify_sqlite(empty)


def test_the_lease_is_create_only_and_a_second_execution_is_refused(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    first = S.acquire_lease(store, holder="job/exec-1", run_id="r1")
    assert first.generation == 1
    with pytest.raises(S.LeaseRefused, match="exec-1"):
        S.acquire_lease(store, holder="job/exec-2", run_id="r2")
    S.release_lease(store, first)
    second = S.acquire_lease(store, holder="job/exec-2", run_id="r2")
    assert second.run_id == "r2"


def test_an_expired_lease_can_be_taken_over_but_a_live_one_cannot(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    now = datetime.now(timezone.utc)
    stale = S.acquire_lease(store, holder="job/exec-old", run_id="old", ttl_seconds=60,
                            now=now - timedelta(hours=2))
    taken = S.acquire_lease(store, holder="job/exec-new", run_id="new", now=now)
    assert taken.run_id == "new"
    # The old execution must not delete the new lease when it finally exits.
    S.release_lease(store, stale)
    assert (store.read_json(S.LEASE_NAME) or {}).get("run_id") == "new"


def test_a_released_lease_is_gone_and_the_next_run_takes_it(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    lease = S.acquire_lease(store, holder="a", run_id="r1")
    S.release_lease(store, lease)
    assert store.stat(S.LEASE_NAME) is None


def test_first_run_is_empty_state_and_the_second_restores_it(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    collector_root = tmp_path / "work" / "collector" / "data"
    market_home = tmp_path / "work" / "market"
    empty = S.restore(store, collector_root=collector_root, market_home=market_home)
    assert empty.empty_state is True
    assert empty.db_object is None

    make_db(collector_root / S.DB_NAME)
    (collector_root / "captures" / "c1").mkdir(parents=True)
    (collector_root / "captures" / "c1" / "provenance.json").write_text("{}", encoding="utf-8")
    (collector_root / "collector.lock").write_text("lock body", encoding="utf-8")
    (collector_root / "staging" / "import").mkdir(parents=True)
    (collector_root / "staging" / "import" / "big.bin").write_bytes(b"x" * 10)
    market_home.mkdir(parents=True, exist_ok=True)
    (market_home / "market_snapshot_20261116T173421Z.json").write_text('{"a": 1}', encoding="utf-8")

    published = S.backup(store, collector_root=collector_root, market_home=market_home, run_id="run-1",
                         outcome_state="HEALTHY")
    assert published.db_object == f"{S.DB_PREFIX}/manifest-run-1.sqlite"
    assert published.last_good_updated and published.last_healthy_updated
    assert published.tree_uploaded == 1                        # captures/c1/provenance.json only
    assert published.market_uploaded == 1

    # A lock body, the database side files and derived import staging are never uploaded.
    names = {o.name for o in store.list("state/")}
    assert not any("collector.lock" in n for n in names)
    assert not any("staging" in n for n in names)
    assert not any(n.endswith("-wal") or n.endswith("-shm") for n in names)

    # A fresh container restores the database and the evidence it needs.
    restored = S.restore(store, collector_root=tmp_path / "second" / "data", market_home=tmp_path / "second" / "market")
    assert restored.empty_state is False
    assert restored.db_counts["securities"] == 2
    assert (tmp_path / "second" / "data" / "captures" / "c1" / "provenance.json").is_file()
    assert (tmp_path / "second" / "market" / "market_snapshot_20261116T173421Z.json").is_file()


def test_a_failed_run_keeps_the_last_good_and_last_healthy_state(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    collector_root = tmp_path / "work" / "collector" / "data"
    market_home = tmp_path / "work" / "market"
    make_db(collector_root / S.DB_NAME, securities=3)

    first = S.backup(store, collector_root=collector_root, market_home=market_home, run_id="run-good",
                     outcome_state="HEALTHY")
    healthy_pointer = store.read_json(S.LAST_HEALTHY)
    assert healthy_pointer["object"] == first.db_object

    # The failed run still publishes its own state (the collector's progress is real), but it must not claim health.
    failed = S.backup(store, collector_root=collector_root, market_home=market_home, run_id="run-failed",
                      outcome_state="CRITICAL")
    assert failed.last_good_updated is True
    assert failed.last_healthy_updated is False
    assert (store.read_json(S.LAST_GOOD) or {})["object"] == failed.db_object
    assert (store.read_json(S.LAST_HEALTHY) or {})["object"] == healthy_pointer["object"]

    # Both generations are still there: the failed run did not replace the last good one.
    objects = {o.name for o in store.list(S.DB_PREFIX) if o.name.endswith(".sqlite")}
    assert {first.db_object, failed.db_object} <= objects

    # And the healthy generation restores.
    restored = S.restore(store, collector_root=tmp_path / "restore" / "data",
                         market_home=tmp_path / "restore" / "market")
    assert restored.db_counts["securities"] == 3


def test_pruning_keeps_the_pointed_at_generations(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    collector_root = tmp_path / "work" / "collector" / "data"
    make_db(collector_root / S.DB_NAME)
    market_home = tmp_path / "work" / "market"
    published = []
    for index in range(10):
        state = "HEALTHY" if index == 0 else "CRITICAL"
        published.append(S.backup(store, collector_root=collector_root, market_home=market_home,
                                  run_id=f"run-{index:02d}", outcome_state=state, keep=3))
    objects = {o.name for o in store.list(S.DB_PREFIX) if o.name.endswith(".sqlite")}
    # Three kept, plus the one `last_healthy` still names: a pointer is never pruned away from under the reader.
    assert len(objects) == 4
    assert (store.read_json(S.LAST_HEALTHY) or {})["object"] in objects      # run-00, kept although it is oldest
    assert (store.read_json(S.LAST_GOOD) or {})["object"] in objects         # run-09, the newest


def test_a_copy_that_fails_verification_is_never_published(tmp_path, monkeypatch):
    store = LocalDirStore(tmp_path / "bucket")
    collector_root = tmp_path / "work" / "collector" / "data"
    make_db(collector_root / S.DB_NAME)
    market_home = tmp_path / "work" / "market"

    def refuse(path):
        raise ValueError("manifest.sqlite failed integrity_check: database disk image is malformed")

    monkeypatch.setattr(S, "verify_sqlite", refuse)
    with pytest.raises(ValueError, match="integrity_check"):
        S.backup(store, collector_root=collector_root, market_home=market_home, run_id="run-bad",
                 outcome_state="HEALTHY")
    assert store.stat(S.LAST_GOOD) is None
    assert [o.name for o in store.list(S.DB_PREFIX) if o.name.endswith(".sqlite")] == []


def test_an_unbounded_download_is_refused_rather_than_started(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    payload = tmp_path / "payload.bin"
    payload.write_bytes(b"x" * 4096)
    store.put(payload, f"{S.TREE_PREFIX}/raw/aa/blob.bin")
    with pytest.raises(ValueError, match="download bound"):
        S.restore(store, collector_root=tmp_path / "w" / "data", market_home=tmp_path / "w" / "market",
                  max_download_bytes=1024)


def test_state_summary_reports_the_pointers_and_the_lease(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    collector_root = tmp_path / "work" / "collector" / "data"
    make_db(collector_root / S.DB_NAME)
    S.backup(store, collector_root=collector_root, market_home=tmp_path / "work" / "market", run_id="run-1",
             outcome_state="HEALTHY")
    summary = S.state_summary(store)
    assert summary["last_good"]["run_id"] == "run-1"
    assert summary["last_healthy"]["run_id"] == "run-1"
    assert summary["lease"] is None
    assert summary["objects"] >= 1


def test_an_object_name_cannot_escape_the_store_root(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    payload = tmp_path / "x.bin"
    payload.write_bytes(b"x")
    with pytest.raises(Exception):
        store.put(payload, "../outside.bin")


def test_generation_preconditions_are_enforced(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    payload = tmp_path / "x.bin"
    payload.write_bytes(b"x")
    info = store.put(payload, "a/b.bin", if_generation_match=0)
    assert info.generation == 1
    with pytest.raises(StoreConflict):
        store.put(payload, "a/b.bin", if_generation_match=0)
    assert json.loads(json.dumps({"ok": True})) == {"ok": True}
