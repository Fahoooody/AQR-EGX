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


_COUNT = __import__("re").compile(r"(\d+) (passed|failed|error|errors|skipped|deselected)")


def summarize_pytest(p: subprocess.CompletedProcess) -> dict[str, Any]:
    """Exit code plus parsed counts from pytest's summary line (no -q, so the summary is printed)."""
    tail = (p.stdout.strip().splitlines() or [""])[-1]
    counts = {k: int(n) for n, k in _COUNT.findall(tail)}
    return {"returncode": p.returncode, "summary": tail, "passed": counts.get("passed", 0),
            "failed": counts.get("failed", 0) + counts.get("error", 0) + counts.get("errors", 0)}


def judge_pytest(name: str, r: dict[str, Any]) -> None:
    if r["returncode"] != 0:
        raise AssertionError(f"{name}: pytest exit code {r['returncode']} ({r['summary']})")
    if r["failed"] or r["passed"] <= 0:
        raise AssertionError(f"{name}: expected >0 passed and 0 failed, got {r['summary']!r}")


def check_tests(work: Path) -> dict[str, Any]:
    suite = summarize_pytest(_run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider"], timeout=1800))
    judge_pytest("full suite", suite)
    inv = summarize_pytest(_run([sys.executable, "-m", "pytest", "-m", "invariant", "-p", "no:cacheprovider"], timeout=1800))
    judge_pytest("invariant suite", inv)
    return {"suite": suite, "invariants": inv}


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


def evaluate_kill_evidence(ev: dict[str, Any]) -> list[str]:
    """Problems with the kill-and-recover evidence; empty means the check is proven.

    Required: the process was still alive when killed AND a STARTED run was observed before the kill;
    the killed run held the writer lock when it was killed (an OS lock, so the kernel released it with the
    process); recovery finished COMPLETE under exactly that run id; exactly one daily run and one report
    exist; the writer lock is free after recovery."""
    p = []
    if not ev.get("run_id_at_kill"):
        p.append("no STARTED run was observed before the kill")
    if not ev.get("alive_at_kill"):
        p.append("process had already exited before the kill (not interrupted mid-run)")
    if not ev.get("writer_lock_held_at_kill"):
        p.append("the killed run did not hold the writer lock at the kill")
    if ev.get("recovered_status") != "COMPLETE":
        p.append(f"recovery status {ev.get('recovered_status')!r}, expected COMPLETE")
    runs = ev.get("runs_after") or []
    if len(runs) != 1:
        p.append(f"expected exactly 1 daily run after recovery, found {len(runs)}")
    elif runs[0][0] != ev.get("run_id_at_kill"):
        p.append(f"recovered run id {runs[0][0]} differs from interrupted run id {ev.get('run_id_at_kill')}")
    elif runs[0][1] != "COMPLETE":
        p.append(f"run {runs[0][0]} status {runs[0][1]}")
    if ev.get("reports_after") != 1:
        p.append(f"expected exactly 1 report, found {ev.get('reports_after')}")
    if ev.get("report_run_ids") and ev["report_run_ids"] != [ev.get("run_id_at_kill")]:
        p.append(f"report belongs to {ev['report_run_ids']}, not the interrupted run")
    if ev.get("writer_lock_held_after_recovery"):
        p.append("writer lock still held after recovery")
    return p


def _writer_lock_held(db: Path) -> bool:
    """True when another process owns the writer lock (the lock file existing proves nothing)."""
    from egxlab.db.store import Store, WriterLocked

    try:
        Store.open(db).close()
    except WriterLocked:
        return True
    return False


def check_kill_and_recover(work: Path) -> dict[str, Any]:
    """Kill a daily run at the OS level after it is provably STARTED, then rerun and require exact recovery."""
    from egxlab.ops import demo

    home = work / "kill"
    st = load_settings(home=home, mode="demo")
    demo.build(st).close()
    db = st.db_path
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "EGXLAB_TEST_PAUSE_AFTER_RUN_START": "20"}
    proc = subprocess.Popen(_uv_egxlab("--mode", "demo", "--home", str(home), "daily"), cwd=ROOT, env=env,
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
    alive = proc.poll() is None
    held = _writer_lock_held(db)                    # measured before the kill
    proc.kill()                                     # SIGKILL / TerminateProcess: no cleanup runs
    proc.wait(timeout=10)
    ev: dict[str, Any] = {"run_id_at_kill": started, "alive_at_kill": alive, "writer_lock_held_at_kill": held}
    p = _run(_uv_egxlab("--mode", "demo", "--home", str(home), "daily"))
    if p.returncode != 0:
        raise AssertionError(f"recovery run failed: {p.stderr[-800:]}")
    ev["recovered_status"] = json.loads(p.stdout)["status"]
    c = sqlite3.connect(db)
    ev["runs_after"] = [list(r) for r in c.execute("SELECT run_id, status FROM runs WHERE kind='daily_report'")]
    rows = c.execute("SELECT json_extract(payload,'$.run_id') FROM docs WHERE kind='DailyReport'").fetchall()
    c.close()
    ev["reports_after"] = len(rows)
    ev["report_run_ids"] = [r[0] for r in rows]
    ev["writer_lock_held_after_recovery"] = _writer_lock_held(db)
    problems = evaluate_kill_evidence(ev)
    if problems:
        raise AssertionError("; ".join(problems))
    return ev


def check_backup_restore(work: Path) -> dict[str, Any]:
    from egxlab import library, pipeline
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
    st_restored = load_settings(home=target, mode="demo")
    s2 = Store.open(st_restored.db_path)
    try:
        saved = target / r.paths["json"].relative_to(st.home)
        problems = pipeline.verify_report(s2, r.report.report_id, saved)
        lib_problems = library.verify(s2, st_restored)
        from egxlab.ledger.writer import verify_chain

        chain = verify_chain(s2)
    finally:
        s2.close()
    assert not problems and not lib_problems and chain[0], (problems, lib_problems, chain)
    return {"backup": b.path.name, "integrity": b.manifest["integrity_check"], "restic": b.restic,
            "report_reproduced": True, "chain_ok": chain[0], "library_verified": True}


def verify_scheduled_home(home: Path, mode: str = "demo", *, expect_reports: int = 1) -> dict[str, Any]:
    """Verify what ``egxlab scheduled`` left in ``home``: one COMPLETE daily run, its stored report reproduces the
    saved JSON, a verified backup and a consistent checkpoint log. Returns evidence including ``problems``."""
    from egxlab import pipeline
    from egxlab.db.store import Store
    from egxlab.ops import backup

    st = load_settings(home=home, mode=mode)
    problems: list[str] = []
    s = Store.open_readonly(st.db_path)
    try:
        runs = [dict(r) for r in s.conn.execute("SELECT run_id, status FROM runs WHERE kind='daily_report'")]
        reps = s.query(pipeline.DailyReport)
        if len(reps) != expect_reports:
            problems.append(f"expected {expect_reports} report(s), found {len(reps)}")
        if not runs or any(r["status"] != "COMPLETE" for r in runs):
            problems.append(f"daily runs not all COMPLETE: {runs}")
        for rep in reps:
            saved = pipeline._paths(st, rep)["json"]
            if not saved.exists():
                problems.append(f"saved report file missing: {saved.name}")
            else:
                problems += pipeline.verify_report(s, rep.report_id, saved)
    finally:
        s.close()
    backups = sorted(st.backups_dir.glob("scheduled-*")) if st.backups_dir.exists() else []
    if not backups:
        problems.append("no scheduled backup written")
    else:
        problems += [f"backup {backups[-1].name}: {x}" for x in backup.verify(backups[-1])]
    problems += backup.check_against_checkpoints(st.db_path, st.home / "checkpoints.jsonl")
    return {"runs": runs, "reports": [r.report_id for r in reps], "backups": len(backups), "problems": problems}


def check_scheduled_command(work: Path) -> dict[str, Any]:
    """Run the real ``egxlab scheduled`` command twice in an isolated demo home: first run writes, rerun is reused."""
    from egxlab.ops import demo

    home = work / "scheduled"
    st = load_settings(home=home, mode="demo")
    demo.build(st, with_strategy=False).close()
    first = _run(_uv_egxlab("--mode", "demo", "--home", str(home), "scheduled"))
    if first.returncode != 0:
        raise AssertionError(f"scheduled failed: {first.stderr[-800:]}")
    out1 = json.loads(first.stdout)
    v1 = verify_scheduled_home(home)
    second = _run(_uv_egxlab("--mode", "demo", "--home", str(home), "scheduled"))
    if second.returncode != 0:
        raise AssertionError(f"scheduled rerun failed: {second.stderr[-800:]}")
    out2 = json.loads(second.stdout)
    v2 = verify_scheduled_home(home)
    problems = v1["problems"] + v2["problems"]
    if out1["reused"]:
        problems.append("first scheduled run unexpectedly reused an existing report")
    if not out2["reused"] or out2["report"] != out1["report"]:
        problems.append("rerun was not idempotent (expected reused=True with the same report id)")
    if v1["runs"] != v2["runs"] or v1["reports"] != v2["reports"]:
        problems.append("rerun changed stored runs/reports")
    if problems:
        raise AssertionError("; ".join(problems))
    return {"first": {k: out1[k] for k in ("report", "status", "reused")}, "rerun": {k: out2[k] for k in ("report", "reused")},
            "backups_after_rerun": v2["backups"]}


REQUIRED = ("environment", "tests", "demo_daily", "real_mode_empty", "dashboard", "kill_and_recover", "backup_restore",
            "scheduled_command")


def verdict(checks: dict[str, dict[str, Any]]) -> str:
    """FAIL if any check failed; PARTIAL if none failed but a required check was skipped or absent; else PASS."""
    if any(c.get("status") == "FAIL" for c in checks.values()):
        return "FAIL"
    if any(checks.get(n, {}).get("status") != "PASS" for n in REQUIRED):
        return "PARTIAL"
    return "PASS"


CHECKS: list[tuple[str, Callable[[Path], dict[str, Any]]]] = [
    ("environment", check_env), ("tests", check_tests), ("demo_daily", check_demo_daily), ("real_mode_empty", check_real_empty),
    ("dashboard", check_dashboard), ("kill_and_recover", check_kill_and_recover), ("backup_restore", check_backup_restore),
    ("scheduled_command", check_scheduled_command),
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
    ev["verdict"] = verdict(ev["checks"])
    ev["skipped"] = sorted(n for n, c in ev["checks"].items() if c["status"] == "SKIPPED")
    ev["all_passed"] = ev["verdict"] == "PASS"            # skipped required checks never count as a pass
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(ev, indent=2, default=str), encoding="utf-8")
    return ev
