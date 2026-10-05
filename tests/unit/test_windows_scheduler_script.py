"""Windows Task Scheduler verification logic, exercised with PowerShell 7 against stub cmdlets.

Proves control flow (unique name, no overwrite, try/finally cleanup, bounded polling, failure propagation).
It does not prove Windows Task Scheduler itself; that needs scripts/windows_verify.ps1 -TestScheduler on Windows.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PWSH = shutil.which("pwsh") or ("/opt/pwsh/pwsh" if os.path.exists("/opt/pwsh/pwsh") else None)
pytestmark = pytest.mark.skipif(PWSH is None, reason="PowerShell 7 (pwsh) not installed")


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    work = tmp_path_factory.mktemp("ps")
    p = subprocess.run([PWSH, "-NoProfile", "-File", str(ROOT / "tests/ps/scheduler_harness.ps1"), "-Work", str(work)],
                       capture_output=True, text=True, timeout=180)
    assert p.returncode == 0, p.stderr[-2000:]
    rows = [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
    return {r["scenario"]: r for r in rows}


def test_success_runs_twice_verifies_and_cleans_up(results):
    r = results["success"]
    assert r["status"] == "PASS" and r["unregistered"] and r["remaining_tasks"] == []
    assert sum(c.startswith("Start:") for c in r["calls"]) == 2                    # first run + idempotent rerun
    assert any(c.startswith("Register:") and "force=False" in c for c in r["calls"])  # never -Force (no overwrite)
    assert r["task_name"].startswith("EGXQuantLabSelfTest-") and len(r["task_name"]) == len("EGXQuantLabSelfTest-") + 12


@pytest.mark.parametrize("scenario, needle", [
    ("task_fails", "task exit code 1"),
    ("verify_fails", "verification failed"),
    ("never_finishes", "did not finish within 1 s"),
    ("register_denied", "Access is denied"),
])
def test_failures_fail_and_always_clean_up(results, scenario, needle):
    r = results[scenario]
    assert r["status"] == "FAIL" and any(needle in p for p in r["problems"])
    assert r["remaining_tasks"] == [], "temporary task left behind"
    if scenario == "register_denied":
        assert not any(c.startswith("Unregister:") for c in r["calls"])            # nothing registered, nothing removed


def test_existing_task_with_same_name_is_never_overwritten(results):
    r = results["name_collision"]
    assert r["status"] == "FAIL" and any("already exists" in p for p in r["problems"])
    assert not any(c.startswith(("Register:", "Unregister:")) for c in r["calls"])
    assert r["remaining_tasks"] == ["EGXQuantLabSelfTest-taken"]                 # the owner's task is untouched


def test_task_names_are_unique():
    out = subprocess.run([PWSH, "-NoProfile", "-Command", f". '{ROOT / 'scripts/lib/EgxScheduler.ps1'}'; 1..20 | % {{ New-EgxSelfTestTaskName }}"],
                         capture_output=True, text=True, timeout=60).stdout.split()
    assert len(out) == 20 and len(set(out)) == 20


def test_windows_verify_script_parses():
    src = (ROOT / "scripts/windows_verify.ps1").as_posix()
    cmd = (f"$e=$null; [System.Management.Automation.Language.Parser]::ParseFile('{src}', [ref]$null, [ref]$e) | Out-Null; "
           "if ($e) { $e | % { $_.Message }; exit 1 }")
    p = subprocess.run([PWSH, "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
