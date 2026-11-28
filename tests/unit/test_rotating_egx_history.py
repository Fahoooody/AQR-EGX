from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

from scripts.egx_full_history import CAIRO, plan_history


NOW = datetime(2026, 11, 28, 19, 45, tzinfo=CAIRO)
TODAY = NOW.date().isoformat()


@pytest.fixture
def db():
    with sqlite3.connect(":memory:") as conn:
        conn.executescript("""
            CREATE TABLE provider_calls(source,cairo_day);
            CREATE TABLE source_state(source,cooldown_until_utc);
            CREATE TABLE securities(isin,symbol,active_current);
            CREATE TABLE tasks(id,source,kind,key,isin,day_key);
            CREATE TABLE attempts(id,task_id,origin,status,cairo_day);
            CREATE TABLE captures(attempt_id,row_count);
        """)
        yield conn


def evening(db, status="succeeded"):
    db.execute("INSERT INTO tasks VALUES(1,'egx','snapshot','current-market:evening',NULL,?)", (TODAY,))
    db.execute("INSERT INTO attempts VALUES(1,1,'network',?,?)", (status, TODAY))
    db.execute("INSERT INTO captures VALUES(1,222)")


def history(db, number, date=None, kind="refresh", status="succeeded", active=1):
    isin = f"EGS{number:09d}"
    db.execute("INSERT INTO securities VALUES(?,?,?)", (isin, f"STOCK-{number}", active))
    if date:
        db.execute("INSERT INTO tasks VALUES(?,'egx',?,?,?,?)", (number, kind, isin, isin, date))
        db.execute("INSERT INTO attempts VALUES(?,?,'network',?,?)", (number, number, status, date))
        db.execute("INSERT INTO captures VALUES(?,?)", (number, 50 if status == "succeeded" else 0))


def test_reserves_evening_before_sweep_and_honors_source_cooldown(db):
    assert plan_history(db, NOW)["status"] == "NO_EVENING_CAPTURE"
    evening(db, status="failed")
    assert plan_history(db, NOW)["status"] == "NO_EVENING_CAPTURE"
    db.execute("UPDATE attempts SET status='succeeded' WHERE id=1")
    db.execute("INSERT INTO source_state VALUES('egx',?)", ((NOW + timedelta(hours=1)).isoformat(),))
    assert plan_history(db, NOW)["status"] == "COOLDOWN"


def test_full_sweep_rotates_and_skips_recent_or_failed_names(db):
    evening(db)
    db.executemany("INSERT INTO provider_calls VALUES('egx',?)", [(TODAY,)] * 22)
    db.execute("INSERT INTO provider_calls VALUES('yahoo',?)", (TODAY,))
    history(db, 2, "2026-11-01")
    history(db, 3, "2026-10-30")
    history(db, 4)
    history(db, 5, "2026-11-27", status="failed")
    history(db, 6, TODAY, kind="daily")
    history(db, 7, "2026-11-27")
    history(db, 8, active=0)
    plan = plan_history(db, NOW)
    assert plan["remaining"] == 3 and plan["window_days"] == 1095
    assert [x["symbol"] for x in plan["selected"]] == ["STOCK-4", "STOCK-3", "STOCK-2"]
    db.executemany("INSERT INTO provider_calls VALUES('egx',?)", [(TODAY,)] * 3)
    assert plan_history(db, NOW)["status"] == "DAILY_CAP_REACHED"


@pytest.mark.skipif(not shutil.which("powershell.exe"), reason="Windows-only collector hook")
@pytest.mark.parametrize(("sweep", "expected_exit"), [("missing", 1), ("quick", 0), ("stall", 124)])
def test_market_publisher_runs_after_every_sweep_outcome(tmp_path, sweep, expected_exit):
    app = tmp_path / "app"
    (app / "scripts").mkdir(parents=True)
    (app / "scripts" / "Run-Market-Pipeline.ps1").write_text(
        'param([string]$CollectorRoot)\nWrite-Output "ORIGINAL_MARKET_PUBLISHER_RAN"\nexit 3\n',
        encoding="ascii",
    )
    hook = Path(__file__).resolve().parents[2] / "scripts" / "Run-History-Then-Market.ps1"
    python = tmp_path / "does-not-exist.exe"
    pid_file = tmp_path / "descendant.pid"
    if sweep != "missing":
        hook = Path(shutil.copy(hook, tmp_path))
        python = sys.executable
    if sweep == "quick":
        hook.with_name("egx_full_history.py").write_text("print('NO_ELIGIBLE_HISTORIES')\n", encoding="ascii")
    if sweep == "stall":
        hook.with_name("egx_full_history.py").write_text(
            "import pathlib, subprocess, sys, time\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
            f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid))\n"
            "time.sleep(30)\n",
            encoding="ascii",
        )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(hook),
         "-AppRoot", str(app), "-AppPython", str(python), "-LogRoot", str(tmp_path / "runs"),
         "-HistoryTimeoutSeconds", "3"],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 3
    assert "ORIGINAL_MARKET_PUBLISHER_RAN" in result.stdout
    receipt = next((tmp_path / "runs").glob("*/history.json"))
    assert json.loads(receipt.read_text(encoding="utf-8-sig"))["exit_code"] == expected_exit
    if sweep == "stall":
        pid = int(pid_file.read_text())
        process_check = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", f"if (Get-Process -Id {pid} -ErrorAction SilentlyContinue) {{ exit 1 }}"],
            capture_output=True, timeout=10,
        )
        assert process_check.returncode == 0, f"History subprocess {pid} survived the deadline"
