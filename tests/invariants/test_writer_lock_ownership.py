"""Writer-lock ownership: an OS lock held on the lock file is ownership; PID text never is.

Real subprocesses throughout. Synchronisation is by stdin/stdout handshakes and multiprocessing Barriers,
never by sleeping alone.
"""
from __future__ import annotations

import contextlib
import multiprocessing
import os
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import egxlab.db.store as S
from egxlab.db.store import Store, WriterLocked

pytestmark = pytest.mark.invariant

REPO = Path(__file__).resolve().parents[2]
ENV = {**os.environ, "PYTHONPATH": str(REPO / "src"), "PYTHONIOENCODING": "utf-8"}
V2 = "egxlab-writer/2"

CHILD = r'''
import sys
from egxlab.db.store import Store, WriterLocked
p = sys.argv[1]
held = None
print("HELLO", flush=True)
for line in sys.stdin:
    cmd = line.strip()
    if cmd == "open":
        try:
            held = Store.open(p)
            print("OPENED", flush=True)
        except WriterLocked:
            print("LOCKED", flush=True)
        except Exception as e:
            print("ERROR " + repr(e), flush=True)
    elif cmd == "ro":
        s = Store.open_readonly(p)
        n = s.conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
        s.close()
        print("RO %d" % n, flush=True)
    elif cmd == "close":
        held.close()
        held = None
        print("CLOSED", flush=True)
    elif cmd == "quit":
        break
'''


def lock_of(db: Path) -> Path:
    return db.with_suffix(db.suffix + ".writer.lock")


class Child:
    """A python child running CHILD; commands go over stdin, one reply line each (bounded wait)."""

    def __init__(self, db: Path):
        self.proc = subprocess.Popen([sys.executable, "-c", CHILD, str(db)], cwd=REPO, env=ENV, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()
        assert self.reply() == "HELLO"

    def _pump(self) -> None:
        for line in self.proc.stdout:
            self.lines.put(line.strip())
        self.lines.put(None)

    def reply(self, timeout: float = 30) -> str:
        line = self.lines.get(timeout=timeout)
        assert line is not None, "child exited without replying"
        return line

    def cmd(self, text: str) -> str:
        self.proc.stdin.write(text + "\n")
        self.proc.stdin.flush()
        return self.reply()

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(timeout=10)
        for stream in (self.proc.stdin, self.proc.stdout):
            with contextlib.suppress(Exception):
                stream.close()


@contextlib.contextmanager
def child(db: Path):
    c = Child(db)
    try:
        yield c
    finally:
        c.kill()


def dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait(timeout=30)
    return p.pid


def boom(*a, **k):
    raise RuntimeError("injected failure")


# ---------------------------------------------------------------------------------------------- 1 contention
def test_contention_readonly_and_retry(tmp_path):
    db = tmp_path / "x.sqlite"
    parent = Store.open(db)
    with child(db) as c:
        assert c.cmd("open") == "LOCKED"
        assert c.cmd("ro").startswith("RO ")
        parent.close()
        assert c.cmd("open") == "OPENED"
        assert c.cmd("close") == "CLOSED"


# ---------------------------------------------------------------------------------------------- 2 concurrent recovery
def _worker(db, marker, start_b, dead_b, q, idx):
    import threading as th
    import time as tm

    import egxlab.db.store as store_mod

    real = store_mod._pid_alive

    def wrapped(pid):
        r = real(pid)
        if not r:                       # adversarial scheduling at the real dead-PID check
            try:
                dead_b.wait(2)
            except th.BrokenBarrierError:
                pass
            tm.sleep(0.05 * idx)        # skew the release so a stolen lock is overlapped, not just racy
        return r

    store_mod._pid_alive = wrapped
    out = {"idx": idx, "owned": 0, "violations": 0, "intervals": [], "error": None}
    try:
        start_b.wait(60)
        deadline = tm.monotonic() + 20
        while out["owned"] == 0 and tm.monotonic() < deadline:
            try:
                st = store_mod.Store.open(db)
            except store_mod.WriterLocked:
                tm.sleep(0.02)
                continue
            start = tm.perf_counter()
            out["owned"] += 1
            made = False
            try:
                fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                made = True
            except FileExistsError:
                out["violations"] += 1
            tm.sleep(0.3)               # short hold inside the critical section
            if made:
                os.remove(marker)
            out["intervals"].append((start, tm.perf_counter()))
            st.close()
    except BaseException as e:          # reported, never swallowed
        out["error"] = repr(e)
    q.put(out)


def _stale_legacy_dead(db: Path) -> None:
    lock_of(db).write_text(str(dead_pid()))


def _stale_v2_killed_holder(db: Path) -> None:
    with child(db) as c:
        assert c.cmd("open") == "OPENED"
        c.kill()                        # no cleanup runs
    assert lock_of(db).read_bytes().strip()


def _stale_empty(db: Path) -> None:
    lock_of(db).write_bytes(b"")


def _stale_malformed(db: Path) -> None:
    lock_of(db).write_bytes(b"\xff\xfe junk")


@pytest.mark.parametrize("make_stale", [_stale_legacy_dead, _stale_v2_killed_holder, _stale_empty, _stale_malformed],
                         ids=["legacy-dead-pid", "v2-killed-holder", "empty", "malformed"])
def test_concurrent_stale_recovery_has_one_owner_at_a_time(tmp_path, make_stale):
    db = tmp_path / "x.sqlite"
    make_stale(db)
    marker = tmp_path / "critical.marker"
    ctx = multiprocessing.get_context("spawn")
    n = 4
    start_b, dead_b, q = ctx.Barrier(n), ctx.Barrier(n), ctx.Queue()
    procs = [ctx.Process(target=_worker, args=(db, marker, start_b, dead_b, q, i)) for i in range(n)]
    results = []
    try:
        for p in procs:
            p.start()
        results = [q.get(timeout=90) for _ in procs]
        for p in procs:
            p.join(timeout=20)
    finally:
        for p in procs:
            if p.is_alive():
                p.kill()
                p.join(timeout=10)
    assert [r["error"] for r in results] == [None] * n, results
    ivs = [iv for r in results for iv in r["intervals"]]
    max_inter = max([min(a[1], b[1]) - max(a[0], b[0]) for i, a in enumerate(ivs) for b in ivs[i + 1:]] or [0.0])
    print(f"max interval intersection: {max_inter:.4f}s")
    assert [r["owned"] for r in results] == [1] * n, results
    assert sum(r["violations"] for r in results) == 0, results
    assert max_inter <= 0, f"ownership intervals intersect by {max_inter:.4f}s: {ivs}"


# ---------------------------------------------------------------------------------------------- 3 stale / non-owning release
def test_closing_again_does_not_release_a_later_owner(tmp_path):
    db = tmp_path / "x.sqlite"
    a = Store.open(db)
    a.close()
    with child(db) as c:
        assert c.cmd("open") == "OPENED"
        a.close()
        with pytest.raises(WriterLocked):
            Store.open(db)
        assert c.cmd("close") == "CLOSED"
    Store.open(db).close()


def test_readonly_and_unlocked_stores_release_nothing(tmp_path):
    db = tmp_path / "x.sqlite"
    Store.open(db).close()
    with child(db) as c:
        assert c.cmd("open") == "OPENED"
        Store.open_readonly(db).close()
        Store.open(db, take_lock=False).close()
        with pytest.raises(WriterLocked):
            Store.open(db)
        assert c.cmd("open") == "LOCKED"
        assert c.cmd("close") == "CLOSED"


def test_close_ignores_a_foreign_token_written_over_the_lock(tmp_path):
    db = tmp_path / "x.sqlite"
    a = Store.open(db)
    lock_of(db).write_text("foreign-owner-token")
    a.close()                           # raises nothing
    assert lock_of(db).exists()
    Store.open(db).close()


# ---------------------------------------------------------------------------------------------- 4 crash recovery
def test_killed_owner_releases_the_lock_to_the_os(tmp_path):
    db = tmp_path / "x.sqlite"
    with child(db) as c:
        assert c.cmd("open") == "OPENED"
        with pytest.raises(WriterLocked):
            Store.open(db)
        c.proc.kill()
        c.proc.wait(timeout=10)
        t0 = time.monotonic()
        store = None
        while time.monotonic() - t0 <= 5:
            try:
                store = Store.open(db)
                break
            except WriterLocked:
                time.sleep(0.02)
        delay = time.monotonic() - t0
        assert store is not None, f"lock not re-acquirable within {delay:.2f}s of the kill"
        print(f"crash-recovery delay: {delay:.4f}s")
        store.close()
    assert lock_of(db).exists()


# ---------------------------------------------------------------------------------------------- 5 initialisation failure
def test_migrate_failure_releases_only_its_own_lock(tmp_path, monkeypatch):
    db = tmp_path / "x.sqlite"
    with monkeypatch.context() as m:
        m.setattr(Store, "migrate", boom)
        with pytest.raises(RuntimeError, match="injected"):
            Store.open(db)
    with child(db) as c:
        assert c.cmd("open") == "OPENED"
        assert c.cmd("close") == "CLOSED"
    Store.open(db).close()


def test_connect_failure_releases_only_its_own_lock(tmp_path, monkeypatch):
    db = tmp_path / "x.sqlite"
    with monkeypatch.context() as m:
        m.setattr(sqlite3, "connect", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("injected")))
        with pytest.raises(sqlite3.OperationalError):
            Store.open(db)
    with child(db) as c:
        assert c.cmd("open") == "OPENED"
        assert c.cmd("close") == "CLOSED"
    Store.open(db).close()


def test_failed_init_while_another_owner_holds_leaves_that_owner_alone(tmp_path, monkeypatch):
    db = tmp_path / "x.sqlite"
    with child(db) as c:
        assert c.cmd("open") == "OPENED"
        before = lock_of(db).read_bytes()
        with monkeypatch.context() as m:
            m.setattr(Store, "migrate", boom)
            with pytest.raises(WriterLocked):
                Store.open(db)
        assert c.cmd("open") == "LOCKED"              # the child still owns it
        with pytest.raises(WriterLocked):
            Store.open(db)
        assert lock_of(db).read_bytes() == before
        assert c.cmd("close") == "CLOSED"
    Store.open(db).close()


# ---------------------------------------------------------------------------------------------- 6 liveness
def test_pid_alive_own_and_waited_child(tmp_path):
    assert S._pid_alive(os.getpid()) is True
    assert S._pid_alive(dead_pid()) is False


class _Fn:
    def __init__(self, fn):
        self.fn, self.restype, self.argtypes = fn, None, None

    def __call__(self, *a):
        return self.fn(*a)


def _fake_kernel32(err=0, handle=0, exit_call=1, exit_code=259):
    import ctypes

    def open_process(*a):
        ctypes.set_last_error(err)
        return handle

    def get_exit(h, ref):
        ref._obj.value = exit_code
        return exit_call

    class K32:
        OpenProcess = _Fn(open_process)
        GetExitCodeProcess = _Fn(get_exit)
        CloseHandle = _Fn(lambda h: 1)

    return lambda *a, **k: K32()


@pytest.mark.skipif(os.name != "nt", reason="Windows liveness API")
@pytest.mark.parametrize("fake, expected", [
    (dict(err=5), True),                                     # access denied: uncertain
    (dict(err=87), False),                                   # invalid parameter: no such process
    (dict(err=6), True),
    (dict(handle=1234, exit_call=0), True),                  # exit code unreadable: uncertain
    (dict(handle=1234, exit_code=259), True),
    (dict(handle=1234, exit_code=1), False),
])
def test_pid_alive_windows_errors(monkeypatch, fake, expected):
    import ctypes

    monkeypatch.setattr(ctypes, "WinDLL", _fake_kernel32(**fake))
    assert S._pid_alive(99999999) is expected


@pytest.mark.skipif(os.name == "nt", reason="POSIX liveness API")
@pytest.mark.parametrize("exc, expected", [(PermissionError, True), (ProcessLookupError, False), (OSError, True)])
def test_pid_alive_posix_errors(monkeypatch, exc, expected):
    monkeypatch.setattr(os, "kill", lambda pid, sig: (_ for _ in ()).throw(exc()))
    assert S._pid_alive(99999999) is expected


def test_legacy_lock_with_live_writer_is_refused_until_it_dies(tmp_path):
    db = tmp_path / "x.sqlite"
    live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    try:
        lock_of(db).write_text(str(live.pid))
        with pytest.raises(WriterLocked):
            Store.open(db)
        assert lock_of(db).read_text() == str(live.pid)
        live.kill()
        live.wait(timeout=10)
        Store.open(db).close()
    finally:
        if live.poll() is None:
            live.kill()
            live.wait(timeout=10)


def test_legacy_lock_with_uncertain_liveness_is_refused(tmp_path, monkeypatch):
    db = tmp_path / "x.sqlite"
    lock_of(db).write_text(str(dead_pid()))
    with monkeypatch.context() as m:
        m.setattr(S, "_pid_alive", lambda pid: True)
        with pytest.raises(WriterLocked, match="earlier egxlab"):
            Store.open(db)
    assert lock_of(db).read_text().isdigit()
    Store.open(db).close()              # the refused attempt released its OS lock


# ---------------------------------------------------------------------------------------------- 7 adoption
@pytest.mark.parametrize("text", [b"", b"\xff\xfe junk", b"egxlab-writer/2 pid=1", b"egxlab-writer/2 pid=4294967295",
                                  b"x" * 500], ids=["empty", "malformed", "v2-pid1", "v2-other", "long"])
def test_unowned_text_is_adopted(tmp_path, text):
    db = tmp_path / "x.sqlite"
    lock_of(db).write_bytes(text)
    s = Store.open(db)
    try:
        assert lock_of(db).read_bytes() == f"{V2} pid={os.getpid()}".encode()
    finally:
        s.close()


# ---------------------------------------------------------------------------------------------- 8 same process
def test_same_process_semantics(tmp_path):
    db = tmp_path / "x.sqlite"
    for _ in range(3):
        Store.open(db).close()
    s = Store.open(db)
    try:
        with pytest.raises(WriterLocked):
            Store.open(db)
        assert os.get_inheritable(s._lock_fd) is False
    finally:
        s.close()
    s.close()                           # idempotent
    assert s._lock_fd is None and lock_of(db).exists()


def test_open_readonly_never_creates_a_lock_file(tmp_path):
    db = tmp_path / "plain.sqlite"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE t (a)")
    c.commit()
    c.close()
    Store.open_readonly(db).close()
    assert not lock_of(db).exists()
