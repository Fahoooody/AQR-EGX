"""Reproduce the review's two writer-lock defects on the current checkout, synthetic homes only.

Adapted copy of verify_review.py (review_deepseek_comprehensive_20261011): same worker and dead-PID barrier,
but writes only under this script's folder and imports egxlab from the repo checkout.
"""
import json
import multiprocessing as mp
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def worker(db, barrier, output, slow):
    from egxlab.db import store as S
    actual_check = S._pid_alive

    def synchronized_check(pid):
        alive = actual_check(pid)
        if not alive:
            try:
                barrier.wait(timeout=8)
            except Exception as e:  # noqa: BLE001
                output.put({"barrier": type(e).__name__})
            if slow:
                time.sleep(0.3)
        return alive
    S._pid_alive = synchronized_check
    opened = None
    try:
        handle = S.Store.open(db)
        opened = time.perf_counter()
        time.sleep(1)
        end = time.perf_counter()
        handle.close()
        output.put({"outcome": "OPENED", "start": opened, "end": end})
    except Exception as exc:  # noqa: BLE001
        output.put({"outcome": type(exc).__name__, "detail": str(exc), "start": opened})


def main(tag):
    import egxlab.db.store as S
    work = HERE / f"work_{tag}"
    work.mkdir(parents=True, exist_ok=False)
    db = work / "lock_race.sqlite"
    S.Store.open(db).close()
    lock = db.with_suffix(db.suffix + ".writer.lock")
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    dead_pid = child.pid
    child.wait(timeout=10)
    assert not S._pid_alive(dead_pid)
    lock.write_text(str(dead_pid), encoding="ascii")
    ctx = mp.get_context("spawn")
    barrier, out = ctx.Barrier(2), ctx.Queue()
    ws = [ctx.Process(target=worker, args=(str(db), barrier, out, slow)) for slow in (False, True)]
    for p in ws:
        p.start()
    for p in ws:
        p.join(timeout=20)
    for p in ws:
        if p.is_alive():
            p.terminate(); p.join(timeout=5)
            raise RuntimeError("own synthetic worker timed out")
    records = []
    while not out.empty():
        records.append(out.get(timeout=3))
    opened = [r for r in records if r.get("outcome") == "OPENED"]
    overlap = max(0.0, min(r["end"] for r in opened) - max(r["start"] for r in opened)) if len(opened) == 2 else 0.0

    rel_db = work / "release_owner.sqlite"
    store = S.Store.open(rel_db)
    replacement = rel_db.with_suffix(rel_db.suffix + ".writer.lock")
    replacement.write_text("foreign-owner-token", encoding="ascii")
    try:
        store.close()
        close_err = None
    except Exception as e:  # noqa: BLE001
        close_err = repr(e)
    result = {"store_module": S.__file__, "writer_race": {"records": records, "ownership_interval_intersection_s": overlap},
              "release_owner": {"replacement_lock_survived_close": replacement.exists(), "close_error": close_err}}
    (HERE / f"result_{tag}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
