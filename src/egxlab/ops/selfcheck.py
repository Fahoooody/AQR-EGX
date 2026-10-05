"""Installation self-check that produces a JSON evidence file (run it on the owner's PC).

Every check runs against throwaway homes under ``--work`` and never touches the configured data home.
Checks: environment probe, test suite, demo daily lane plus report reproduction, real-mode empty report,
dashboard health over HTTP, a real OS-level kill of a daily run followed by recovery (stale writer lock,
same run id, no duplicates), and backup → restore to an empty folder → report reproduction.
"""
from __future__ import annotations

import json
import os
import platform
import socket
import sqlite3
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path
from typing import Any, Callable

from egxlab.config import ROOT, load_settings
from egxlab.contracts import utcnow


def _uv_egxlab(*args: str) -> list[str]:
    return [sys.executable, "-m", "egxlab.cli", *args]


def _run(cmd: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, env=env)


def check_env(work: Path) -> dict[str, Any]:
    from egxlab.ops.env import measure

    return measure(work)


def check_tests(work: Path) -> dict[str, Any]:
    p = _run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider"], timeout=1800)
    tail = (p.stdout.strip().splitlines() or [""])[-1]
    assert p.returncode == 0, tail
    pi = _run([sys.executable, "-m", "pytest", "-m", "invariant", "-p", "no:cacheprovider"], timeout=1800)
    return {"suite": tail, "invariants": (pi.stdout.strip().splitlines() or [""])[-1]}


def check_demo_daily(work: Path) -> dict[str, Any]:
    from egxlab import pipeline
    from egxlab.ops import demo

    st = load_settings(home=work / "demo", mode="demo")
    s = demo.build(st)
    try:
        r = demo.replay(s, st, 25)[-1]
        problems = pipeline.verify_report(s, r.report.report_id, r.paths["json"])
        assert r.status == "COMPLETE" and not problems, problems
        return {"report": r.report.report_id, "status": r.status, "cards": len(r.report.body["cards"]),
                "paper_events": (r.report.body.get("paper") or {}).get("events")}
    finally:
        s.close()


def check_real_empty(work: Path) -> dict[str, Any]:
    p = _run(_uv_egxlab("--mode", "real", "--home", str(work / "real"), "daily"))
    assert p.returncode == 0, p.stderr[-500:]
    out = json.loads(p.stdout)
    assert any(f.startswith("NO_REAL_PRICE_DATA") for f in out["flags"]), out["flags"]
    return {"status": out["status"], "flags": out["flags"]}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check_dashboard(work: Path) -> dict[str, Any]:
    port = _free_port()
    app = ROOT / "src" / "egxlab" / "ui" / "app.py"
    proc = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(app), "--server.headless", "true", "--server.port", str(port),
                             "--server.address", "127.0.0.1", "--", "--mode", "demo", "--home", str(work / "demo")],
                            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        t0 = time.time()
        while time.time() - t0 < 90:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=3) as r:
                    if r.status == 200:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as page:
                            return {"health": 200, "index_bytes": len(page.read()), "startup_s": round(time.time() - t0, 1)}
            except Exception:
                time.sleep(1)
        raise AssertionError("dashboard did not become healthy within 90 s")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def check_kill_and_recover(work: Path) -> dict[str, Any]:
    """Kill a daily run mid-flight at the OS level, then rerun: same run id, COMPLETE, no duplicate runs/reports."""
    from egxlab.ops import demo

    home = work / "kill"
    st = load_settings(home=home, mode="demo")
    demo.build(st).close()
    db = st.db_path
    proc = subprocess.Popen(_uv_egxlab("--mode", "demo", "--home", str(home), "daily"), cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    started = None
    t0 = time.time()
    while time.time() - t0 < 60 and proc.poll() is None:
        try:
            c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
            row = c.execute("SELECT run_id, status FROM runs WHERE kind='daily_report'").fetchone()
            c.close()
            if row and row[1] == "STARTED":
                started = row[0]
                break
        except sqlite3.OperationalError:
            pass
        time.sleep(0.05)
    killed = proc.poll() is None
    proc.kill()                                     # SIGKILL / TerminateProcess: no cleanup runs
    proc.wait(timeout=10)
    lock_left = db.with_suffix(db.suffix + ".writer.lock").exists()
    p = _run(_uv_egxlab("--mode", "demo", "--home", str(home), "daily"))
    assert p.returncode == 0, p.stderr[-800:]
    out = json.loads(p.stdout)
    c = sqlite3.connect(db)
    runs = c.execute("SELECT run_id, status FROM runs WHERE kind='daily_report'").fetchall()
    reports = c.execute("SELECT COUNT(*) FROM docs WHERE kind='DailyReport'").fetchone()[0]
    c.close()
    assert len(runs) == 1 and runs[0][1] == "COMPLETE" and reports == 1, (runs, reports)
    return {"killed_mid_run": killed and started is not None, "run_id_at_kill": started, "stale_lock_left": lock_left,
            "recovered_status": out["status"], "same_run_id": started is None or runs[0][0] == started, "reports": reports}


def check_backup_restore(work: Path) -> dict[str, Any]:
    from egxlab import pipeline
    from egxlab.db.store import Store
    from egxlab.ops import backup

    st = load_settings(home=work / "demo", mode="demo")
    s = Store.open(st.db_path)
    try:
        r = pipeline.run_daily(s, st)
    finally:
        s.close()
    b = backup.snapshot(st.home, st.db_path.name, work / "backups")
    target = work / "restored"
    backup.restore(b.path, target)
    s2 = Store.open(target / st.db_path.name)
    try:
        saved = target / r.paths["json"].relative_to(st.home)
        problems = pipeline.verify_report(s2, r.report.report_id, saved)
        from egxlab.ledger.writer import verify_chain

        chain = verify_chain(s2)
    finally:
        s2.close()
    assert not problems and chain[0], (problems, chain)
    return {"backup": b.path.name, "integrity": b.manifest["integrity_check"], "restic": b.restic, "report_reproduced": True,
            "chain_ok": chain[0]}


CHECKS: list[tuple[str, Callable[[Path], dict[str, Any]]]] = [
    ("environment", check_env), ("tests", check_tests), ("demo_daily", check_demo_daily), ("real_mode_empty", check_real_empty),
    ("dashboard", check_dashboard), ("kill_and_recover", check_kill_and_recover), ("backup_restore", check_backup_restore),
]


def run(work: Path, out: Path, skip: set[str] = frozenset()) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    rev = _run(["git", "rev-parse", "HEAD"]).stdout.strip() or "unknown"
    ev: dict[str, Any] = {"started_at": utcnow().isoformat(), "platform": platform.platform(), "python": sys.version.split()[0],
                          "git_commit": rev, "checks": {}}
    for name, fn in CHECKS:
        if name in skip:
            ev["checks"][name] = {"status": "SKIPPED"}
            continue
        t0 = time.time()
        try:
            ev["checks"][name] = {"status": "PASS", "detail": fn(work), "seconds": round(time.time() - t0, 1)}
        except Exception as e:  # record and continue
            ev["checks"][name] = {"status": "FAIL", "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:],
                                  "seconds": round(time.time() - t0, 1)}
    ev["finished_at"] = utcnow().isoformat()
    ev["all_passed"] = all(c["status"] in ("PASS", "SKIPPED") for c in ev["checks"].values())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ev, indent=2, default=str), encoding="utf-8")
    return ev
