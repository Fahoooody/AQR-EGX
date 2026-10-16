"""Probe Windows byte-range lock semantics the candidate protocol relies on (scratch files only)."""
import json
import msvcrt
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OFF = 1 << 20
FLAGS = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)


def lock(fd):
    os.lseek(fd, OFF, os.SEEK_SET)
    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)


def unlock(fd):
    os.lseek(fd, OFF, os.SEEK_SET)
    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


CHILD = r"""
import msvcrt, os, sys
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT | os.O_BINARY)
os.lseek(fd, 1 << 20, 0); msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
print("LOCKED", flush=True); sys.stdin.readline()
"""


def try_lock(path):
    fd = os.open(path, FLAGS)
    try:
        lock(fd)
        unlock(fd)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def main():
    work = HERE / "oslock_work"
    work.mkdir(exist_ok=True)
    p = work / "x.writer.lock"
    r = {}
    a = os.open(p, FLAGS)
    lock(a)
    r["lock_beyond_eof_ok"] = True
    os.ftruncate(a, 0); os.lseek(a, 0, 0); os.write(a, b"egxlab-writer/2 pid=1")
    r["truncate_write_while_locked_ok"] = True
    b = os.open(p, FLAGS)
    try:
        lock(b); r["same_process_second_handle_locks"] = True
    except OSError as e:
        r["same_process_second_handle_locks"] = False; r["second_handle_err"] = repr(e)
    os.lseek(b, 0, 0); r["other_handle_reads_content"] = os.read(b, 100).decode()
    os.close(b)
    try:
        os.unlink(p); r["unlink_while_open_succeeds"] = True
    except OSError as e:
        r["unlink_while_open_succeeds"] = False; r["unlink_err"] = repr(e)
    try:
        p.write_text("foreign-owner-token"); r["foreign_overwrite_while_locked"] = "succeeded"
    except OSError as e:
        r["foreign_overwrite_while_locked"] = repr(e)
    unlock(a); os.close(a)
    r["reacquire_after_unlock_close"] = try_lock(p)
    # child kill: lock released?
    c = subprocess.Popen([sys.executable, "-c", CHILD, str(p)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    r["child_ready"] = c.stdout.readline().strip()
    r["held_by_child_blocks_parent"] = not try_lock(p)
    c.kill(); c.wait(timeout=10)
    t0 = time.perf_counter(); ok = False
    while time.perf_counter() - t0 < 5:
        if try_lock(p):
            ok = True; break
        time.sleep(0.01)
    r["after_kill_acquired"] = ok; r["after_kill_delay_s"] = round(time.perf_counter() - t0, 4)
    print(json.dumps(r, indent=2))


if __name__ == "__main__":
    main()
