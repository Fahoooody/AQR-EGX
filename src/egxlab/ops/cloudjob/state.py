"""Durable state: one lease, a consistent SQLite round trip, and pointers that keep the last good state recoverable.

The rules this module exists to keep
------------------------------------
1. **SQLite is restored to local job storage before it is opened.** A container's disk is empty and the database must
   not be opened over a network filesystem: WAL mode, its shared-memory file and its locking are all local-disk
   assumptions. What travels is a *consistent copy* made with SQLite's own backup API, never a byte copy of a live
   database, and never its ``-wal``/``-shm`` side files.
2. **A consistent backup is saved afterward, and verified before it is published.** The copy is checked with
   ``PRAGMA integrity_check`` and the expected tables; a copy that fails is never uploaded and never pointed at.
3. **Overlapping writers are refused.** The collector's own ``ProcessLock`` protects one machine. Two Cloud Run
   executions are two machines, so the job takes a lease object in durable storage, created with a generation
   precondition (create-only), with a TTL so a killed execution cannot block the next day forever.
4. **A failed run leaves the last good state recoverable.** Every backup is a new object; the previous generations stay.
   Two pointers are written only after their target verified: ``last_good.json`` (newest verified backup, whatever the
   run's outcome) and ``last_healthy.json`` (newest verified backup from a run that was not CRITICAL or ERROR). Pruning
   never removes an object a pointer names.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from egxlab.ops.cloudjob.store import ObjectInfo, RemoteStore, StoreConflict, sha256_file

#: Object layout. Everything lives under one private bucket; the prefix separates this job from anything else there.
DB_PREFIX = "state/db"
TREE_PREFIX = "state/tree"
MARKET_PREFIX = "state/market"
RUNS_PREFIX = "state/runs"
LEASE_NAME = "state/lock.json"
LAST_GOOD = f"{DB_PREFIX}/last_good.json"
LAST_HEALTHY = f"{DB_PREFIX}/last_healthy.json"
MARKET_OBJECTS = f"{MARKET_PREFIX}/objects.json"

DB_NAME = "manifest.sqlite"
#: Backups kept. Seven is a week: enough to recover from a bad run discovered late, small enough to stay trivial.
KEEP_BACKUPS = 7
#: A run that is killed cannot hold the lease for more than this.
LEASE_TTL_SECONDS = 3 * 3600

#: Never uploaded: a lock body is not evidence, and the database's side files are a local-disk detail.
VOLATILE_NAMES = ("collector.lock", "manifest.sqlite-wal", "manifest.sqlite-shm", "manifest.sqlite.tmp")
#: Derived import staging from a different tool (`staging/`, 322 MB on the owner's PC). The job neither reads nor
#: produces it, and copying it would move data that has nothing to do with the daily run.
EXCLUDED_PREFIXES = ("staging/",)
#: Files the collector writes atomically; a leftover temporary is not evidence.
TEMP_MARKER = ".tmp-"

HEALTHY_OUTCOMES = ("HEALTHY", "DEGRADED_MARKET_OUTPUT", "DEGRADED_OPTIONAL_SOURCE")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


class LeaseRefused(RuntimeError):
    """Another execution owns the state."""


@dataclass
class Lease:
    holder: str
    run_id: str
    acquired_at_utc: str
    expires_at_utc: str
    generation: int | None = None

    def as_dict(self) -> dict:
        return {"holder": self.holder, "run_id": self.run_id, "acquired_at_utc": self.acquired_at_utc,
                "expires_at_utc": self.expires_at_utc, "generation": self.generation}


def acquire_lease(store: RemoteStore, *, holder: str, run_id: str, ttl_seconds: int = LEASE_TTL_SECONDS,
                  now: datetime | None = None) -> Lease:
    """Take the state's lease, or refuse. Create-only, with one takeover attempt for an expired lease.

    The takeover is safe because it is a delete conditional on the generation that was read: if another execution
    replaced the lease in between, the delete fails and this one refuses instead of stealing it.
    """
    now = now or _now()
    body = {"holder": holder, "run_id": run_id, "acquired_at_utc": _iso(now),
            "expires_at_utc": _iso(now + timedelta(seconds=ttl_seconds))}
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder) / "lock.json"
        src.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        try:
            info = store.put(src, LEASE_NAME, if_generation_match=0)
            return Lease(holder=holder, run_id=run_id, acquired_at_utc=body["acquired_at_utc"],
                         expires_at_utc=body["expires_at_utc"], generation=info.generation)
        except StoreConflict:
            pass
    current = store.stat(LEASE_NAME)
    existing = store.read_json(LEASE_NAME) or {}
    if current is not None and _lease_expired(existing, now):
        try:
            store.delete(LEASE_NAME, if_generation_match=current.generation)
        except StoreConflict as exc:
            raise LeaseRefused(
                f"another execution holds the state lease ({existing.get('holder')}, run {existing.get('run_id')}); "
                "the lease changed while this one tried to take it over") from exc
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "lock.json"
            src.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
            try:
                info = store.put(src, LEASE_NAME, if_generation_match=0)
            except StoreConflict as exc:
                raise LeaseRefused("another execution took the state lease first") from exc
        return Lease(holder=holder, run_id=run_id, acquired_at_utc=body["acquired_at_utc"],
                     expires_at_utc=body["expires_at_utc"], generation=info.generation)
    raise LeaseRefused(
        f"another execution holds the state lease: {existing.get('holder')} run {existing.get('run_id')}, "
        f"expires {existing.get('expires_at_utc')}")


def _lease_expired(body: dict, now: datetime) -> bool:
    expires = body.get("expires_at_utc")
    if not expires:
        return True
    try:
        return datetime.fromisoformat(str(expires)) <= now
    except ValueError:
        return True


def release_lease(store: RemoteStore, lease: Lease) -> None:
    """Give the lease back. Only the generation this execution took is deleted."""
    try:
        store.delete(LEASE_NAME, if_generation_match=lease.generation)
    except StoreConflict:
        # Someone else already took over (the lease expired and another run claimed it). Not this run's to delete.
        pass


def sqlite_backup(source: Path, destination: Path) -> Path:
    """A consistent copy of ``source`` at ``destination``, made with SQLite's own backup API.

    The source is opened read-only. If it is in WAL mode with a non-empty ``-wal``, the backup API still produces a
    consistent copy (that is what it is for); a byte copy would not.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.unlink()
    source_uri = Path(source).resolve().as_uri() + "?mode=ro"
    src = sqlite3.connect(source_uri, uri=True, timeout=30)
    try:
        dst = sqlite3.connect(str(destination))
        try:
            src.backup(dst)
            dst.commit()
        finally:
            dst.close()
    finally:
        src.close()
    return destination


REQUIRED_TABLES = ("securities", "tasks", "attempts", "captures", "source_state", "provider_calls")


def verify_sqlite(path: Path) -> dict:
    """Integrity check plus the tables the run depends on. Raises when the copy is not usable."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"{path.name} is missing or empty")
    connection = sqlite3.connect(str(path.resolve().as_uri()) + "?mode=ro", uri=True, timeout=30)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        verdict = str(result[0]) if result else "no result"
        if verdict.lower() != "ok":
            raise ValueError(f"{path.name} failed integrity_check: {verdict}")
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = [name for name in REQUIRED_TABLES if name not in tables]
        if missing:
            raise ValueError(f"{path.name} is missing tables: {', '.join(missing)}")
        counts = {}
        for name in ("securities", "tasks", "attempts", "captures", "provider_calls"):
            counts[name] = connection.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
    finally:
        connection.close()
    return {"integrity": "ok", "counts": counts, "bytes": path.stat().st_size, "sha256": sha256_file(path)}


def latest_db_object(store: RemoteStore) -> ObjectInfo | None:
    """The newest published backup, by name (names carry the run stamp, so lexical order is chronological)."""
    objects = [o for o in store.list(DB_PREFIX) if o.name.endswith(".sqlite")]
    if not objects:
        return None
    return sorted(objects, key=lambda o: o.name)[-1]


@dataclass(frozen=True)
class RestoreProfile:
    """Which parts of the durable state a container actually has to bring down to its local disk.

    ``None`` for a prefix family means "everything", which preserves the original full restore used by local recovery.
    The scheduled job uses :data:`BOUNDED_RESTORE`: the raw archive and old captures stay in the bucket, while the
    manifest, mapping, recent capture folders, document state and run records — the inputs the next run actually reads —
    are restored. A window is expressed as ``(prefix, number of newest child folders)``; it applies only to that prefix.
    """

    name: str
    tree_prefixes: tuple[str, ...] | None = None
    market_prefixes: tuple[str, ...] | None = None
    max_bytes: int = 2_000_000_000
    recent_tree_families: tuple[tuple[str, int], ...] = ()


FULL_RESTORE = RestoreProfile("full")
BOUNDED_RESTORE = RestoreProfile(
    "bounded",
    # `raw/`, `archives/` and `staging/` are deliberately absent. They remain complete in the private bucket; they
    # are not inputs to the next collection or to the market build. Captures are inputs, so a recent window is kept.
    tree_prefixes=("manifest.json", "mapping/", "captures/", "documents/", "runs/"),
    market_prefixes=("index.json",),
    max_bytes=256 * 1024 * 1024,           # the job has 2 GiB; leave room for Python, SQLite and the build
    recent_tree_families=(("captures/", 60),),
)


def restore_profile_from_env(env: dict | None = None) -> RestoreProfile:
    """`AQR_RESTORE_PROFILE=bounded` is what the scheduled job sets; local recovery keeps the full default."""
    value = (env or os.environ).get("AQR_RESTORE_PROFILE", "").strip().lower()
    return BOUNDED_RESTORE if value == "bounded" else FULL_RESTORE


def _profile_allows(relative: str, prefixes: tuple[str, ...] | None) -> bool:
    if prefixes is None:
        return True
    return any(relative == p.rstrip("/") or relative.startswith(p.rstrip("/") + "/") for p in prefixes)


def _window_for(relative: str, families: tuple[tuple[str, int], ...]) -> str | None:
    """The child folder a relative name belongs to, or ``None`` when it is not under a windowed prefix."""
    for prefix, _ in families:
        if relative.startswith(prefix):
            return relative[len(prefix):].split("/", 1)[0]
    return None


@dataclass
class RestoreReport:
    db_object: str | None = None
    db_sha256: str | None = None
    db_generation: int | None = None
    db_bytes: int = 0
    db_counts: dict = field(default_factory=dict)
    tree_objects: int = 0
    tree_bytes: int = 0
    market_objects: int = 0
    market_bytes: int = 0
    skipped_objects: int = 0
    skipped_bytes: int = 0
    skipped_raw_objects: int = 0
    skipped_raw_bytes: int = 0
    profile: str = "full"
    limit_bytes: int = 0
    downloaded_bytes: int = 0
    capture_window: int | None = None
    seconds: float = 0.0
    empty_state: bool = False

    def as_dict(self) -> dict:
        return {"db_object": self.db_object, "db_sha256": self.db_sha256,
                "db_generation": self.db_generation, "db_bytes": self.db_bytes,
                "db_counts": self.db_counts, "tree_objects": self.tree_objects, "tree_bytes": self.tree_bytes,
                "market_objects": self.market_objects, "market_bytes": self.market_bytes,
                "skipped_objects": self.skipped_objects, "skipped_bytes": self.skipped_bytes,
                "skipped_raw_objects": self.skipped_raw_objects, "skipped_raw_bytes": self.skipped_raw_bytes,
                "profile": self.profile, "limit_bytes": self.limit_bytes,
                "downloaded_bytes": self.downloaded_bytes, "capture_window": self.capture_window,
                "seconds": round(self.seconds, 2), "empty_state": self.empty_state}


def restore(store: RemoteStore, *, collector_root: Path, market_home: Path,
            max_download_bytes: int = 2_000_000_000, profile: RestoreProfile | None = None) -> RestoreReport:
    """Bring the durable state down to local disk. Missing state is not an error: it is a first run.

    A bounded profile skips objects it does not need instead of failing on them: the raw archive stays in the bucket,
    untouched and complete. The byte bound still applies to everything actually downloaded, including the database.
    """
    began = time.monotonic()
    profile = profile or FULL_RESTORE
    bound = min(max_download_bytes, profile.max_bytes)
    collector_root = Path(collector_root)
    market_home = Path(market_home)
    collector_root.mkdir(parents=True, exist_ok=True)
    market_home.mkdir(parents=True, exist_ok=True)
    report = RestoreReport(profile=profile.name, limit_bytes=bound)

    database = latest_db_object(store)
    if database is not None:
        target = collector_root / DB_NAME
        store.get(database.name, target)
        verified = verify_sqlite(target)
        report.db_object = database.name
        report.db_sha256 = verified["sha256"]
        report.db_generation = database.generation
        report.db_bytes = verified["bytes"]
        report.db_counts = verified["counts"]
    else:
        report.empty_state = True
    if report.db_bytes > bound:
        raise ValueError(f"the published database is {report.db_bytes} bytes, above the {bound} byte download bound")

    # A window is chosen from object *names* before any of them is downloaded, so a large raw archive cannot crowd out
    # the recent captures the next build actually reads. Older captures stay in the bucket, not on the job's disk.
    windows: dict[str, set[str]] = {}
    for prefix, limit in profile.recent_tree_families:
        children = set()
        full = f"{TREE_PREFIX}/{prefix}"
        for info in store.list(full):
            relative = info.name[len(full):]
            child = _window_for(f"{prefix}{relative}", ((prefix, limit),))
            if child and "/" in relative[len(child):]:
                children.add(child)
        windows[prefix] = set(sorted(children, reverse=True)[:limit])
        if prefix == "captures/":
            report.capture_window = limit

    families = ((TREE_PREFIX, collector_root, profile.tree_prefixes),
                (MARKET_PREFIX, market_home, profile.market_prefixes))
    for prefix, destination, allowed in families:
        full = f"{prefix}/"
        for info in store.list(full):
            relative = info.name[len(full):]
            if not relative or relative == "objects.json":
                continue
            if not _profile_allows(relative, allowed):
                report.skipped_objects += 1
                report.skipped_bytes += info.size
                if prefix == TREE_PREFIX and relative.startswith("raw/"):
                    report.skipped_raw_objects += 1
                    report.skipped_raw_bytes += info.size
                continue
            child = _window_for(relative, profile.recent_tree_families)
            if child is not None:
                owners = next((p for p in windows if relative.startswith(p)), None)
                if owners is not None and child not in windows[owners]:
                    report.skipped_objects += 1
                    report.skipped_bytes += info.size
                    if prefix == TREE_PREFIX and relative.startswith("raw/"):
                        report.skipped_raw_objects += 1
                        report.skipped_raw_bytes += info.size
                    continue
            path = destination / relative
            if path.is_file() and path.stat().st_size == info.size:
                continue
            if report.db_bytes + report.tree_bytes + report.market_bytes + info.size > bound:
                raise ValueError(f"durable state exceeds the {bound} byte download bound; refusing to "
                                 "start a run that would read an unbounded amount of state")
            store.get(info.name, path)
            if prefix == TREE_PREFIX:
                report.tree_objects += 1
                report.tree_bytes += info.size
            else:
                report.market_objects += 1
                report.market_bytes += info.size
    report.downloaded_bytes = report.db_bytes + report.tree_bytes + report.market_bytes
    report.seconds = time.monotonic() - began
    return report


@dataclass
class BackupReport:
    db_object: str | None = None
    db_sha256: str | None = None
    db_generation: int | None = None
    db_bytes: int = 0
    db_counts: dict = field(default_factory=dict)
    tree_uploaded: int = 0
    tree_bytes: int = 0
    market_uploaded: int = 0
    market_bytes: int = 0
    pruned: list[str] = field(default_factory=list)
    last_good_updated: bool = False
    last_healthy_updated: bool = False
    seconds: float = 0.0

    def as_dict(self) -> dict:
        return {"db_object": self.db_object, "db_sha256": self.db_sha256,
                "db_generation": self.db_generation, "db_bytes": self.db_bytes,
                "db_counts": self.db_counts, "tree_uploaded": self.tree_uploaded, "tree_bytes": self.tree_bytes,
                "market_uploaded": self.market_uploaded, "market_bytes": self.market_bytes,
                "pruned": self.pruned, "last_good_updated": self.last_good_updated,
                "last_healthy_updated": self.last_healthy_updated, "seconds": round(self.seconds, 2)}


def _skippable(relative: str) -> bool:
    name = relative.rsplit("/", 1)[-1]
    if name in VOLATILE_NAMES or TEMP_MARKER in name:
        return True
    return any(relative.startswith(prefix) for prefix in EXCLUDED_PREFIXES)


def _files_under(root: Path):
    root = Path(root)
    if not root.is_dir():
        return
    for path in sorted(root.rglob("*")):
        if path.is_file():
            yield path, path.relative_to(root).as_posix()


def backup(store: RemoteStore, *, collector_root: Path, market_home: Path, run_id: str, outcome_state: str,
           keep: int = KEEP_BACKUPS) -> BackupReport:
    """Publish this run's state: a verified database copy, new evidence, the published snapshots, then the pointers.

    Order matters. The database copy is verified before anything points at it, and the pointers are written last, so a
    crash anywhere in the middle leaves the previous pointers intact and the previous generations still present.
    """
    began = time.monotonic()
    collector_root = Path(collector_root)
    market_home = Path(market_home)
    report = BackupReport()

    # 1. The database: a consistent copy, verified, then uploaded under a name that cannot collide.
    database = collector_root / DB_NAME
    if database.is_file():
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / DB_NAME
            sqlite_backup(database, copy)
            verified = verify_sqlite(copy)
            name = f"{DB_PREFIX}/manifest-{run_id}.sqlite"
            info = store.put(copy, name, if_generation_match=0)
            report.db_object = name
            report.db_sha256 = verified["sha256"]
            report.db_generation = info.generation
            report.db_bytes = verified["bytes"]
            report.db_counts = verified["counts"]
        pointer = {"run_id": run_id, "outcome_state": outcome_state, "object": report.db_object,
                   "sha256": report.db_sha256, "bytes": report.db_bytes, "counts": report.db_counts,
                   "generation": info.generation, "written_at_utc": _iso(_now())}
        store.write_json(LAST_GOOD, pointer)
        report.last_good_updated = True
        if outcome_state in HEALTHY_OUTCOMES:
            store.write_json(LAST_HEALTHY, pointer)
            report.last_healthy_updated = True
        report.pruned = prune_backups(store, keep=keep)

    # 2. Evidence that is new since the last run. Names are compared once, so a normal day uploads a handful of files.
    existing = {info.name for info in store.list(f"{TREE_PREFIX}/")}
    for path, relative in _files_under(collector_root):
        if relative == DB_NAME or _skippable(relative):
            continue
        name = f"{TREE_PREFIX}/{relative}"
        if name in existing:
            continue
        info = store.put(path, name)
        report.tree_uploaded += 1
        report.tree_bytes += info.size

    # 3. The published snapshots, their content-addressed histories and the index.
    market_objects = store.read_json(MARKET_OBJECTS) or {}
    for path, relative in _files_under(market_home):
        name = f"{MARKET_PREFIX}/{relative}"
        known = market_objects.get(relative)
        size = path.stat().st_size
        if known and known.get("size") == size and known.get("sha256") == sha256_file(path):
            continue
        info = store.put(path, name)
        market_objects[relative] = {"sha256": sha256_file(path), "size": size, "generation": info.generation,
                                    "uploaded_at_utc": _iso(_now()), "run_id": run_id}
        report.market_uploaded += 1
        report.market_bytes += info.size
    if report.market_uploaded:
        store.write_json(MARKET_OBJECTS, market_objects)
    report.seconds = time.monotonic() - began
    return report


def prune_backups(store: RemoteStore, *, keep: int = KEEP_BACKUPS) -> list[str]:
    """Delete old database copies, never one a pointer names. Returns the objects removed."""
    objects = sorted((o for o in store.list(DB_PREFIX) if o.name.endswith(".sqlite")), key=lambda o: o.name)
    if len(objects) <= keep:
        return []
    protected = set()
    for pointer_name in (LAST_GOOD, LAST_HEALTHY):
        body = store.read_json(pointer_name) or {}
        if body.get("object"):
            protected.add(str(body["object"]))
    removed = []
    for info in objects[:-keep]:
        if info.name in protected:
            continue
        store.delete(info.name)
        removed.append(info.name)
    return removed


def state_summary(store: RemoteStore) -> dict:
    """What is in the store, without downloading it: the answer to "is the state where I think it is?"."""
    objects = list(store.list("state/"))
    by_prefix: dict[str, int] = {}
    for info in objects:
        key = "/".join(info.name.split("/")[:2])
        by_prefix[key] = by_prefix.get(key, 0) + 1
    return {"objects": len(objects), "by_prefix": by_prefix,
            "last_good": store.read_json(LAST_GOOD), "last_healthy": store.read_json(LAST_HEALTHY),
            "lease": store.read_json(LEASE_NAME)}
