"""Canonical SQLite store with a single controlled writer.

* ``Store.open(path)`` opens read/write and applies migrations; it takes an exclusive OS lock on
  ``<db>.writer.lock`` so only one process writes canonical records at a time. The lock is held for the
  store's lifetime and released by ``close`` or by the OS when the process dies; the file persists and
  ownership never depends on the PID text it holds.
* ``Store.open_readonly(path)`` is what research/candidate code receives: SQLite
  ``mode=ro`` so any write raises.
* Every ``put`` is idempotent: same id + same payload is a no-op, same id + different
  payload raises ``IdempotencyConflict`` (corrections must be new records).
* Ledger events form a SHA-256 hash chain. The chain is tamper-*evident* only relative
  to checkpoints retained elsewhere (see ``ops.backup``), not administrator-proof.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, TypeVar

from egxlab import contracts as C
from egxlab.contracts import canonical_json, content_hash, utcnow

GENESIS = "0" * 64
MIGRATIONS = [Path(__file__).with_name("schema_001.sql"), Path(__file__).with_name("schema_002_staging.sql"),
              Path(__file__).with_name("schema_003_staging_selection.sql"), Path(__file__).with_name("schema_004_staging_occurrence.sql")]

T = TypeVar("T", bound=C.Record)

_LOCK_BYTE = 1 << 20  # Windows locks one byte here so the holder text at offset 0 stays readable
_LOCK_FORMAT = "egxlab-writer/2"


class IdempotencyConflict(Exception):
    pass


class WriterLocked(Exception):
    pass


class ReadOnlyStore(Exception):
    pass


def _iso(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v.isoformat() if hasattr(v, "isoformat") else v)


class Store:
    def __init__(self, conn: sqlite3.Connection, path: Path, writable: bool, lock_fd: int | None):
        self.conn = conn
        self.path = path
        self.writable = writable
        self._lock_fd = lock_fd
        self._tx_depth = 0

    # ------------------------------------------------------------------ lifecycle
    @classmethod
    def open(cls, path: str | os.PathLike, *, take_lock: bool = True) -> "Store":
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        lock_fd = _acquire_writer_lock(path.with_suffix(path.suffix + ".writer.lock")) if take_lock else None
        conn = None
        try:
            conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=5000")
            store = cls(conn, path, True, lock_fd)
            store.migrate()
            return store
        except BaseException:
            try:
                if conn is not None:
                    conn.close()
            finally:
                if lock_fd is not None:
                    _release_writer_lock(lock_fd)
            raise

    @classmethod
    def open_readonly(cls, path: str | os.PathLike) -> "Store":
        path = Path(path)
        uri = f"{path.resolve().as_uri()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return cls(conn, path, False, None)

    def close(self) -> None:
        try:
            self.conn.close()
        finally:
            if self._lock_fd is not None:
                fd, self._lock_fd = self._lock_fd, None
                _release_writer_lock(fd)

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def migrate(self) -> None:
        self.conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
        done = {r[0] for r in self.conn.execute("SELECT name FROM schema_migrations")}
        for m in MIGRATIONS:
            if m.name in done:
                continue
            # executescript manages its own transaction; record the migration afterwards.
            self.conn.executescript(m.read_text(encoding="utf-8"))
            self.conn.execute("INSERT INTO schema_migrations VALUES (?,?)", (m.name, utcnow().isoformat()))
        self.conn.execute("CREATE INDEX IF NOT EXISTS ix_docs_kind_origin ON docs(kind, origin)")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """One write transaction (BEGIN IMMEDIATE ... COMMIT). Inside an open ``tx()`` a nested ``tx()`` is a SAVEPOINT: its
        failure rolls back only its own block, and nothing of either is visible or durable until the OUTERMOST block
        commits, so a caller can make several helpers that each own a ``tx()`` one atomic batch. A transaction this
        handle did not open is never joined. Code that needs its write durable at once (a model attempt reservation)
        refuses to run inside an open transaction (``conn.in_transaction``)."""
        self._require_writable()
        depth = self._tx_depth
        if depth:
            name = f"egx_tx_{depth}"
            self.conn.execute(f"SAVEPOINT {name}")
            self._tx_depth = depth + 1
            try:
                yield self.conn
            except BaseException:
                if self.conn.in_transaction:       # SQLite may already have rolled everything back: keep the cause
                    self.conn.execute(f"ROLLBACK TO {name}")
                    self.conn.execute(f"RELEASE {name}")
                raise
            else:
                self.conn.execute(f"RELEASE {name}")
            finally:
                self._tx_depth = depth
            return
        if self.conn.in_transaction:
            raise RuntimeError("a transaction not opened by Store.tx() is active on this connection; refusing to join it")
        self.conn.execute("BEGIN IMMEDIATE")
        self._tx_depth = 1
        try:
            yield self.conn
        except BaseException:
            if self.conn.in_transaction:
                self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")
        finally:
            self._tx_depth = 0

    def _require_writable(self) -> None:
        if not self.writable:
            raise ReadOnlyStore("this store handle is read-only")

    # -------------------------------------------------------------- generic docs
    def put(self, rec: C.Record, *, id_field: str | None = None, as_of: Any = None) -> bool:
        """Insert an append-only record. Returns True if newly written, False if identical exists."""
        self._require_writable()
        kind = type(rec).__name__
        payload = rec.model_dump(mode="json")
        rid = payload[id_field] if id_field else _default_id(rec, payload)
        phash = content_hash(payload)
        sec = payload.get("security_id")
        if as_of is None:
            as_of = payload.get("as_of_session") or payload.get("anchor_session") or payload.get("event_date")
        row = self.conn.execute("SELECT payload_hash FROM docs WHERE kind=? AND id=?", (kind, rid)).fetchone()
        if row is not None:
            if row[0] == phash:
                return False
            raise IdempotencyConflict(f"{kind} {rid} already exists with different content")
        self.conn.execute(
            "INSERT INTO docs(kind,id,security_id,as_of,origin,payload,payload_hash,recorded_at) VALUES (?,?,?,?,?,?,?,?)",
            (kind, rid, sec, _iso(as_of), payload.get("origin", "UNKNOWN"), canonical_json(payload), phash, utcnow().isoformat()),
        )
        return True

    def get(self, cls: type[T], rid: str) -> T | None:
        row = self.conn.execute("SELECT payload FROM docs WHERE kind=? AND id=?", (cls.__name__, rid)).fetchone()
        return cls.model_validate_json(row[0]) if row else None

    def query(self, cls: type[T], *, security_id: str | None = None, as_of: Any = None, where: str = "", params: tuple = ()) -> list[T]:
        sql = "SELECT payload FROM docs WHERE kind=?"
        args: list[Any] = [cls.__name__]
        if security_id is not None:
            sql += " AND security_id=?"
            args.append(security_id)
        if as_of is not None:
            sql += " AND as_of=?"
            args.append(_iso(as_of))
        if where:
            sql += " AND " + where
            args.extend(params)
        sql += " ORDER BY recorded_at, id"
        return [cls.model_validate_json(r[0]) for r in self.conn.execute(sql, args)]

    # ------------------------------------------------------------ observations
    def put_observation(self, obs: C.SourceObservation) -> bool:
        self._require_writable()
        payload = obs.model_dump(mode="json")
        row = self.conn.execute("SELECT payload FROM observations WHERE observation_id=?", (obs.observation_id,)).fetchone()
        if row is not None:
            if json.loads(row[0]) == payload:
                return False
            raise IdempotencyConflict(f"observation {obs.observation_id} differs")
        self.conn.execute(
            "INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (obs.observation_id, obs.origin.value, obs.source_id, obs.source_url, _iso(obs.published_at), _iso(obs.fetched_at),
             obs.content_hash, obs.parser_version, obs.verification.value, canonical_json(payload), utcnow().isoformat()),
        )
        return True

    def get_observation(self, oid: str) -> C.SourceObservation | None:
        row = self.conn.execute("SELECT payload FROM observations WHERE observation_id=?", (oid,)).fetchone()
        return C.SourceObservation.model_validate_json(row[0]) if row else None

    # ------------------------------------------------------------------ quarantine
    def quarantine(self, kind: str, reason: str, payload: dict[str, Any], observation_id: str | None = None) -> str:
        self._require_writable()
        qid = "q_" + content_hash({"k": kind, "r": reason, "p": payload})[:20]
        self.conn.execute(
            "INSERT OR IGNORE INTO quarantine(quarantine_id,record_kind,observation_id,reason,payload,created_at) VALUES (?,?,?,?,?,?)",
            (qid, kind, observation_id, reason, canonical_json(payload), utcnow().isoformat()),
        )
        return qid

    def quarantined(self, unresolved_only: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM quarantine" + (" WHERE resolution IS NULL" if unresolved_only else "") + " ORDER BY created_at"
        return [dict(r) for r in self.conn.execute(sql)]

    # ------------------------------------------------------------------- runs/usage
    def start_run(self, run_id: str, kind: str, as_of: Any = None) -> bool:
        """Idempotent run registration. Returns False if the run already COMPLETED."""
        self._require_writable()
        row = self.conn.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is not None:
            return row[0] != "COMPLETE"
        self.conn.execute("INSERT INTO runs(run_id,kind,as_of,status,started_at) VALUES (?,?,?,?,?)",
                          (run_id, kind, _iso(as_of), "STARTED", utcnow().isoformat()))
        return True

    def finish_run(self, run_id: str, status: str, detail: dict[str, Any]) -> None:
        self._require_writable()
        self.conn.execute("UPDATE runs SET status=?, finished_at=?, detail=? WHERE run_id=?",
                          (status, utcnow().isoformat(), canonical_json(detail), run_id))

    def run(self, run_id: str) -> dict[str, Any] | None:
        r = self.conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return dict(r) if r else None

    def record_usage(self, *, run_id: str | None, role: str, provider: str, model: str | None,
                     input_tokens: int | None, output_tokens: int | None, cost_usd: str | None, status: str) -> None:
        self._require_writable()
        self.conn.execute(
            "INSERT INTO usage(run_id,role,provider,model,input_tokens,output_tokens,cost_usd,status,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (run_id, role, provider, model, input_tokens, output_tokens, cost_usd, status, utcnow().isoformat()))


def _default_id(rec: C.Record, payload: dict[str, Any]) -> str:
    for k in payload:
        if k.endswith("_id") and k not in ("security_id", "issuer_id", "observation_id", "hypothesis_id", "report_id", "profile_id", "account_id", "reference_id", "parent_id", "risk_assessment_id"):
            return str(payload[k])
    for k in ("hypothesis_id", "profile_id"):
        if k in payload:
            return str(payload[k]) + (f"@{payload['version']}" if k == "profile_id" and "version" in payload else "")
    raise ValueError(f"cannot infer id for {type(rec).__name__}")


def _try_os_lock(fd: int) -> bool:
    """Take the exclusive OS lock on ``fd`` without blocking; False means another owner holds it."""
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, _LOCK_BYTE, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _read_holder(fd: int) -> str:
    os.lseek(fd, 0, os.SEEK_SET)
    return os.read(fd, 200).decode("utf-8", errors="replace").strip()


def _acquire_writer_lock(lock_path: Path) -> int:
    """Own ``lock_path`` by holding an OS exclusive lock on an open descriptor; the file is never deleted.

    The text inside is informational only. A legacy bare-PID text (written before OS locks) whose process is
    alive or cannot be proven gone is refused, because that writer cannot have been using this protocol."""
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0))
    try:
        locked = _try_os_lock(fd)
    except BaseException:
        os.close(fd)
        raise
    if not locked:
        try:
            text = _read_holder(fd)
        finally:
            os.close(fd)
        raise WriterLocked(f"another writer holds {lock_path} ({text or 'no holder details'})")
    try:
        prior = _read_holder(fd)
        if prior.isascii() and prior.isdigit() and _pid_alive(int(prior)):
            raise WriterLocked(f"a writer from an earlier egxlab version may still hold {lock_path} (pid {prior}); "
                               "delete the file only after confirming no such writer runs")
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, f"{_LOCK_FORMAT} pid={os.getpid()}".encode())
        return fd
    except BaseException:
        _release_writer_lock(fd)
        raise


def _release_writer_lock(fd: int) -> None:
    try:
        if os.name == "nt":  # unlock explicitly: Windows may release locks of a closed handle lazily
            import msvcrt

            os.lseek(fd, _LOCK_BYTE, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def _pid_alive(pid: int) -> bool:
    """True unless the process is provably gone (access denied or any other doubt counts as alive)."""
    if pid == os.getpid():
        return True
    if os.name == "nt":
        # os.kill on Windows terminates the process, so query it instead.
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.GetExitCodeProcess.restype = wintypes.BOOL
        k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() != 87  # ERROR_INVALID_PARAMETER: no such process
        try:
            code = wintypes.DWORD()
            if not k.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            k.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True
