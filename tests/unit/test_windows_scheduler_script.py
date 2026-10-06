"""Windows Task Scheduler verification logic, exercised with PowerShell 7 against stub cmdlets.

Proves control flow (unique name, no overwrite, try/finally cleanup, bounded polling, failure propagation, new-invocation
identification via the invocation log, stop-confirm-then-unregister on timeout).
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


def _idx(calls, prefix, start=0):
    return next(i for i, c in enumerate(calls) if i >= start and c.startswith(prefix))


def _log(r):
    return [json.loads(x) for x in r["log_lines"]]


def test_success_runs_twice_verifies_and_cleans_up(results):
    r = results["success"]
    assert r["status"] == "PASS" and r["unregistered"] and r["remaining_tasks"] == []
    assert sum(c.startswith("Start:") for c in r["calls"]) == 2                    # first run + idempotent rerun
    assert any(c.startswith("Register:") and "force=False" in c for c in r["calls"])  # never -Force (no overwrite)
    assert r["task_name"].startswith("EGXQuantLabSelfTest-") and len(r["task_name"]) == len("EGXQuantLabSelfTest-") + 12
    assert r["stop"] is None and not any(c.startswith("Stop:") for c in r["calls"])   # nothing to stop on the happy path


def test_success_identifies_two_distinct_invocations_via_the_log(results):
    r = results["success"]
    assert r["action_execute"] == "powershell.exe"
    assert "egx_scheduled_invocation.ps1" in r["action_argument"] and "-LogPath" in r["action_argument"]
    g1, g2 = (run["invocation"] for run in r["runs"])
    assert g1 and g2 and g1 != g2 and r["invocations"] == [g1, g2]
    assert [(e["event"], e["invocation"]) for e in _log(r)] == [("start", g1), ("end", g1), ("start", g2), ("end", g2)]
    for run in r["runs"]:                                   # timings recorded, and the exit codes come from the new invocation
        assert run["started"] and run["completed"] and run["invocation_exit"] == 0 and run["last_task_result"] == 0
        assert run["start_at"] and run["end_at"] and run["start_wait_sec"] is not None and run["run_sec"] is not None


@pytest.mark.parametrize("scenario, needle", [
    ("task_fails", "task exit code 1"),
    ("verify_fails", "verification failed"),
    ("never_finishes", "did not finish within 1 s"),
    ("stop_unconfirmed", "did not finish within 1 s"),
    ("register_denied", "Access is denied"),
])
def test_failures_fail_and_always_clean_up(results, scenario, needle):
    r = results[scenario]
    assert r["status"] == "FAIL" and any(needle in p for p in r["problems"])
    assert r["remaining_tasks"] == [], "temporary task left behind"
    if scenario == "register_denied":
        assert not any(c.startswith("Unregister:") for c in r["calls"])            # nothing registered, nothing removed


def test_old_logic_accepted_the_stale_result_new_logic_waits_for_the_new_invocation(results):
    old = results["old_logic_accepts_stale"]            # pre-fix logic: previous LastTaskResult 0 accepted, new run not begun
    assert old["old_completed"] is True and old["old_last_task_result"] == 0 and old["second_invocation_started"] is False
    r = results["delayed_start"]
    assert r["stale_snapshots"] >= 4                      # polls where the stub still showed Ready / LastTaskResult 0 for run 2
    assert r["status"] == "PASS" and r["problems"] == [] and r["remaining_tasks"] == []
    run1, run2 = r["runs"]
    assert run2["start_polls"] > run1["start_polls"] and run2["start_polls"] >= 5   # it kept polling instead of finishing early
    ev = _log(r)
    assert [e["event"] for e in ev] == ["start", "end", "start", "end"] and run2["invocation"] == ev[2]["invocation"] != ev[0]["invocation"]
    assert run2["end_at"] >= run2["start_at"] and run2["completed"] and run2["invocation_exit"] == 0


@pytest.mark.parametrize("scenario, needle", [
    ("second_never_starts", "no new task invocation started"),
    ("stale_lastruntime", "LastRunTime did not advance"),
])
def test_second_start_that_never_happens_fails_instead_of_passing_on_the_stale_result(results, scenario, needle):
    r = results[scenario]
    assert r["status"] == "FAIL" and r["timed_out"]
    msg = next(p for p in r["problems"] if "run 2" in p)
    assert needle in msg and "LastTaskResult 0" in msg and "not accepted" in msg
    run1, run2 = r["runs"]
    assert run1["completed"] and run1["verify_exit"] == 0
    assert run2["started"] is False and run2["completed"] is False and run2["verify_exit"] is None   # no verification of a run that never began
    assert sum(c.startswith("Start:") for c in r["calls"]) == 2
    assert r["unregistered"] and r["remaining_tasks"] == []


def test_a_repeated_invocation_id_is_not_a_new_invocation(results):
    r = results["reused_invocation"]
    assert r["status"] == "FAIL" and any("same as the previous run" in p for p in r["problems"])


def test_timeout_stops_task_confirms_it_stopped_then_unregisters(results):
    r = results["never_finishes"]
    calls = r["calls"]
    stop, unreg = _idx(calls, "Stop:"), _idx(calls, "Unregister:")
    between = calls[stop + 1:unreg]
    assert stop < unreg and not any(c.startswith("Start:") for c in calls[stop:])
    assert any(c.endswith("state=Running") for c in between), "stub still reported Running right after Stop (polling is needed)"
    assert any(c.endswith("state=Ready") for c in between), "must see the task not running before unregistering"
    assert between.index(next(c for c in between if c.endswith("state=Ready"))) > between.index(next(c for c in between if c.endswith("state=Running")))
    assert r["stop"] == {"requested": True, "confirmed": True, "final_state": "Ready", "error": None}
    assert r["status"] == "FAIL" and r["timed_out"] and r["unregistered"] and r["remaining_tasks"] == []


def test_unconfirmed_stop_is_a_failure_but_unregister_is_still_attempted(results):
    r = results["stop_unconfirmed"]
    assert r["status"] == "FAIL" and r["stop"]["requested"] and not r["stop"]["confirmed"] and r["stop"]["final_state"] == "Running"
    assert any("could not be confirmed stopped" in p for p in r["problems"])
    assert _idx(r["calls"], "Stop:") < _idx(r["calls"], "Unregister:")
    assert r["unregistered"] and r["remaining_tasks"] == []


@pytest.mark.parametrize("scenario, code", [("wrapper_exit0", 0), ("wrapper_exit3", 3)])
def test_wrapper_logs_start_and_end_and_propagates_the_exit_code(results, scenario, code):
    r = results[scenario]
    start, end = (json.loads(x) for x in r["log_lines"])
    assert r["exit"] == code
    assert start["event"] == "start" and end["event"] == "end" and end["exit"] == code
    assert start["invocation"] == end["invocation"] and len(start["invocation"]) == 36 and start["at"] and end["at"]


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


def test_ownership_record_is_persisted_before_registration_and_marks_the_task(results):
    r = results["success"]
    own = r["ownership"]
    assert own["schema"] == "egx_scheduler_ownership/1" and own["task_name"] == r["task_name"] and len(own["owner_tag"]) == 32
    assert own["description"].endswith("owner-tag:" + own["owner_tag"])          # the task itself carries the token
    assert own["process_marker"].endswith("scheduled_task_home") and own["state"] == "removed"
    assert own["cleanup"]["status"] == "PASS" and own["cleanup"]["execution_stopped"] and own["cleanup"]["owner_verified"]
    # a run that never registered (registration denied) still leaves a record a parent can act on, and nothing to remove
    d = results["register_denied"]["ownership"]
    assert d["state"] == "removed" and d["cleanup"]["task_found"] is False and d["cleanup"]["unregistered"]


def test_surviving_child_processes_are_stopped_and_confirmed_before_cleanup_passes(results):
    r = results["orphan_process"]
    c = r["cleanup"]
    assert c["stop"]["confirmed"] and [p["pid"] for p in c["processes_found"]] == [4001, 4002]
    assert c["processes_stopped"] == [4001, 4002] and c["processes_remaining"] == [] and c["execution_stopped"]
    assert r["remaining_procs"] == [] and r["remaining_tasks"] == [] and r["unregistered"]
    calls = r["calls"]
    assert _idx(calls, "Stop:") < _idx(calls, "Kill:") < _idx(calls, "Unregister:")   # task, then processes, then unregister
    assert r["status"] == "FAIL" and all("did not finish" in p for p in r["problems"])  # the timeout itself is still a failure


def test_unconfirmed_process_stop_is_fail_with_recovery_commands(results):
    r = results["unkillable_process"]
    c = r["cleanup"]
    assert c["status"] == "FAIL" and not c["execution_stopped"] and [p["pid"] for p in c["processes_remaining"]] == [4001]
    assert any("still alive after stop" in p and "pid 4001" in p for p in r["problems"])
    assert any(x.startswith("Stop-ScheduledTask -TaskName 'EGXQuantLabSelfTest-") for x in c["recovery"])
    assert any("Win32_Process" in x and "scheduled_task_home" in x for x in c["recovery"])
    assert r["ownership"]["state"] == "cleanup_incomplete"
