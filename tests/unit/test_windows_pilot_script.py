"""scripts/windows_pilot.ps1 control flow, exercised with PowerShell 7 against stub git/uv/windows_verify scripts.

Proves step recording, verdict/exit codes, bundle contents and the input hash manifest. It does not prove behaviour on a real
Windows PC (real uv, git, Task Scheduler, vendor data); that needs scripts/windows_pilot.ps1 run on Windows.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PWSH = shutil.which("pwsh") or ("/opt/pwsh/pwsh" if os.path.exists("/opt/pwsh/pwsh") else None)
pytestmark = pytest.mark.skipif(PWSH is None, reason="PowerShell 7 (pwsh) not installed")
MARKER = "VENDOR-SECRET-MARKER"


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    work = tmp_path_factory.mktemp("pilot")
    p = subprocess.run([PWSH, "-NoProfile", "-File", str(ROOT / "tests/ps/pilot_harness.ps1"), "-Work", str(work)],
                       capture_output=True, text=True, timeout=600)
    assert p.returncode == 0, p.stderr[-2000:]
    rows = [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
    return {r["scenario"]: r for r in rows}


def summary(r):
    return json.loads((Path(r["bundle"]) / "summary.json").read_text(encoding="utf-8"))


def steps(r):
    return {s["name"]: s for s in summary(r)["steps"]}


def test_pass_path_exit_0_and_every_step_recorded(results):
    r = results["pass"]
    assert r["exit"] == 0, r["stdout"]
    s = summary(r)
    assert s["verdict"] == "PASS" and s["exit_code"] == 0 and s["failures"] == [] and s["skipped"] == []
    st = steps(r)
    assert [x["name"] for x in s["steps"]] == ["environment", "verify", "scheduler", "scheduler_cleanup", "pilot_inputs", "pilot_report",
                                                 "rule_evidence", "bundle"]
    assert all(x["status"] == "PASS" for x in st.values())
    for x in st.values():
        assert {"status", "duration_sec", "exit_code", "message", "started_at"} <= set(x)
    assert st["verify"]["exit_code"] == 0 and st["pilot_report"]["exit_code"] == 0
    assert s["started_at"] and s["finished_at"]
    env = s["environment"]
    assert env["git_commit"] == "0123456789abcdef0123456789abcdef01234567" and env["git_dirty"] is False
    assert env["uv_version"].startswith("uv 0.9.99") and env["powershell_version"] and env["os_version"]


def test_pass_path_zip_and_manifests(results):
    r = results["pass"]
    bundle, zp = Path(r["bundle"]), Path(r["zip"])
    assert zp.exists() and zp.parent == bundle.parent and zp.name == bundle.name + ".zip"
    names = zipfile.ZipFile(zp).namelist()
    assert f"{bundle.name}/summary.json" in names and f"{bundle.name}/bundle_manifest.json" in names
    assert all(n.startswith(bundle.name + "/") and "\\" not in n for n in names)
    on_disk = sorted(f"{bundle.name}/{p.relative_to(bundle).as_posix()}" for p in bundle.rglob("*") if p.is_file())
    assert sorted(names) == on_disk
    bm = json.loads((bundle / "bundle_manifest.json").read_text(encoding="utf-8"))
    for row in bm["files"]:
        assert hashlib.sha256((bundle / row["path"]).read_bytes()).hexdigest() == row["sha256"]
    assert (bundle / "verify_evidence" / "selfcheck_windows_stub.json").exists()
    assert any(p.suffix == ".txt" for p in (bundle / "logs").iterdir())


def test_input_manifest_hashes_match_and_no_vendor_file_is_copied(results):
    r = results["pass"]
    bundle, pilot = Path(r["bundle"]), Path(r["pilot_dir"])
    m = json.loads((bundle / "pilot_inputs_manifest.json").read_text(encoding="utf-8"))
    real = {p.relative_to(pilot).as_posix(): p for p in pilot.rglob("*") if p.is_file()}
    assert {f["path"] for f in m["files"]} == set(real) == {"CLAUDE_DATA_HANDOFF.md", "captures/prices.csv", "captures/sub/deep.json"}
    for f in m["files"]:
        data = real[f["path"]].read_bytes()
        assert f["size"] == len(data) and f["sha256"] == hashlib.sha256(data).hexdigest()
    assert m["file_count"] == 3
    for p in bundle.rglob("*"):                                    # nothing from PilotDir (by name or content) in the bundle
        if p.is_file():
            assert p.name not in ("prices.csv", "CLAUDE_DATA_HANDOFF.md", "deep.json"), p
            assert MARKER not in p.read_text(encoding="utf-8", errors="ignore"), p
    with zipfile.ZipFile(r["zip"]) as z:
        assert all(MARKER not in z.read(n).decode("utf-8", "ignore") for n in z.namelist())


def test_report_runs_in_a_new_temp_home_never_the_data_home(results):
    log = results["pass"]["uv_log"]
    report = next(x for x in log if "run_pilot_report.py" in x)
    assert "--home" not in report and "--out" in report and results["pass"]["pilot_dir"] in report
    assert any("verify-public --live --evidence-dir" in x for x in log)


def test_rule_evidence_not_requested_is_skipped_but_not_partial(results):
    r = results["pass_no_rules"]
    assert r["exit"] == 0 and steps(r)["rule_evidence"]["status"] == "SKIPPED" and summary(r)["verdict"] == "PASS"
    assert not any("verify-public" in x for x in r["uv_log"])


def test_skip_scheduler_is_partial_exit_2(results):
    r = results["skip_scheduler"]
    assert r["exit"] == 2, r["stdout"]
    s = summary(r)
    st = steps(r)
    assert s["verdict"] == "PARTIAL" and st["scheduler"]["status"] == "SKIPPED" and st["verify"]["status"] == "SKIPPED"
    assert not any(x["status"] == "FAIL" for x in st.values()) and Path(r["zip"]).exists()
    assert "-TestScheduler" not in (Path(r["bundle"]) / "logs" / "windows_verify.stdout.txt").read_text(encoding="utf-8")


def test_failing_verify_is_fail_exit_1_but_later_steps_run_and_bundle_is_written(results):
    r = results["verify_fails"]
    assert r["exit"] == 1, r["stdout"]
    s = summary(r)
    st = steps(r)
    assert s["verdict"] == "FAIL" and st["verify"]["status"] == "FAIL" and st["verify"]["exit_code"] == 1
    assert st["scheduler"]["status"] == "FAIL"
    assert st["pilot_inputs"]["status"] == "PASS" and st["pilot_report"]["status"] == "PASS" and st["rule_evidence"]["status"] == "PASS"
    assert Path(r["zip"]).exists() and (Path(r["bundle"]) / "pilot_inputs_manifest.json").exists()
    assert any(f.startswith("verify:") for f in s["failures"])


def test_missing_pilot_dir_is_fail_exit_1_with_a_clear_message(results):
    r = results["missing_dir"]
    assert r["exit"] == 1
    st = steps(r)
    assert st["pilot_inputs"]["status"] == "FAIL" and "does not exist" in st["pilot_inputs"]["message"]
    assert r["pilot_dir"] in st["pilot_inputs"]["message"]
    assert st["pilot_report"]["status"] == "SKIPPED" and not any("run_pilot_report.py" in x for x in r["uv_log"])
    assert Path(r["zip"]).exists() and not (Path(r["bundle"]) / "pilot_inputs_manifest.json").exists()


@pytest.mark.parametrize("scenario, code", [("rules_403", "403"), ("rules_429", "429")])
def test_rule_evidence_http_block_fails_that_step(results, scenario, code):
    r = results[scenario]
    st = steps(r)
    assert st["rule_evidence"]["status"] == "FAIL" and code in st["rule_evidence"]["message"] and "no credentials" in st["rule_evidence"]["message"]
    assert r["exit"] == 1 and summary(r)["verdict"] == "FAIL"
    assert st["verify"]["status"] == "PASS" and st["pilot_report"]["status"] == "PASS"       # the other steps are unaffected


def test_failing_data_report_is_fail(results):
    r = results["report_fails"]
    st = steps(r)
    assert r["exit"] == 1 and st["pilot_report"]["status"] == "FAIL" and st["pilot_report"]["exit_code"] == 5


def test_dirty_tree_is_recorded_with_a_warning(results):
    r = results["dirty_tree"]
    s = summary(r)
    assert r["exit"] == 0 and s["environment"]["git_dirty"] is True and any("dirty" in w for w in s["warnings"])


def test_no_credentials_are_stored(results):
    for r in results.values():
        if r["bundle"]:
            text = (Path(r["bundle"]) / "summary.json").read_text(encoding="utf-8").lower()
            assert "api_key" not in text and "password" not in text and "token" not in text


def test_pilot_script_parses_and_is_no_longer_marked_draft():
    src = ROOT / "scripts/windows_pilot.ps1"
    cmd = (f"$e=$null; [System.Management.Automation.Language.Parser]::ParseFile('{src.as_posix()}', [ref]$null, [ref]$e) | Out-Null; "
           "if ($e) { $e | % { $_.Message }; exit 1 }")
    p = subprocess.run([PWSH, "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr
    text = src.read_text(encoding="utf-8")
    head = text[:3000]
    assert "DRAFT" not in head and "do-not-run" not in head.lower()
    assert "not yet run" in head and "end-to-end on the owner's PC with real data" in head


def test_pilot_script_avoids_pwsh7_only_syntax():
    # Windows PowerShell 5.1 has no ??, ?., ternary or && / ||; the owner may run the script with `powershell`.
    cmd = (f"$t=$null; $e=$null; $ast=[System.Management.Automation.Language.Parser]::ParseFile('{(ROOT / 'scripts/windows_pilot.ps1').as_posix()}', [ref]$t, [ref]$e); "
           "$bad = $ast.FindAll({ param($n) $n -is [System.Management.Automation.Language.TernaryExpressionAst] -or "
           "$n -is [System.Management.Automation.Language.PipelineChainAst] -or $n -is [System.Management.Automation.Language.NullConditionalMemberAccessAst] }, $true); "
           "$ops = @($t | Where-Object { $_.Text -in '??','??=','?.','?[' }); "
           "if ($bad.Count -or $ops.Count) { 'pwsh7-only syntax found'; exit 1 }")
    p = subprocess.run([PWSH, "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stdout + p.stderr


@pytest.mark.skipif(os.name != "nt" or shutil.which("powershell") is None, reason="Windows PowerShell 5.1 only exists on Windows")
def test_same_scenarios_pass_under_windows_powershell_5_1(tmp_path):
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}      # a pwsh-7 module path breaks 5.1 autoload
    p = subprocess.run([shutil.which("powershell"), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(ROOT / "tests/ps/pilot_harness.ps1"), "-Work", str(tmp_path)], capture_output=True, text=True, timeout=900, env=env)
    assert p.returncode == 0, p.stderr[-2000:]
    rows = {r["scenario"]: r for r in (json.loads(x) for x in p.stdout.splitlines() if x.startswith("{"))}
    expected = {"pass": 0, "pass_no_rules": 0, "skip_scheduler": 2, "verify_fails": 1, "missing_dir": 1,
                "rules_403": 1, "rules_429": 1, "report_fails": 1, "dirty_tree": 0,
                "outer_timeout": 1, "outer_timeout_unkillable": 1, "outer_timeout_foreign": 1}
    assert {k: v["exit"] for k, v in rows.items()} == expected, rows["pass"]["stdout"]
    s = summary(rows["pass"])
    assert s["environment"]["powershell_edition"] == "Desktop" and s["environment"]["powershell_version"].startswith("5.1")



def test_outer_timeout_after_task_registration_is_recovered_by_the_parent(results):
    """The verifier registered its task, then hung and was killed by the pilot's outer deadline before any finally ran.
    The pilot recovers ONLY that task from the ownership record: stop the task, stop its leftover process, confirm both
    stopped, then unregister. The verify step itself still FAILs (timed out), so the run is FAIL, exit 1."""
    r = results["outer_timeout"]
    assert r["exit"] == 1, r["stdout"]
    st = steps(r)
    assert st["verify"]["status"] == "FAIL" and "timed out after 8 s and was killed" in st["verify"]["message"]
    c = st["scheduler_cleanup"]
    assert c["status"] == "PASS" and "execution confirmed stopped" in c["message"]
    cl = c["details"]["cleanup"]
    assert cl["owner_verified"] and cl["execution_stopped"] and cl["unregistered"] and cl["processes_stopped"] == [4001]
    assert c["details"]["state_reported_by_verifier"] == "registered"                # the killed verifier never cleaned up
    assert r["sched_state"]["calls"] == ["Stop:EGXQuantLabSelfTest-stubhang0001", "Kill:4001", "Unregister:EGXQuantLabSelfTest-stubhang0001"]
    assert r["sched_state"]["procs"] in ([], None) and not dict(r["sched_state"]["tasks"])
    own = json.loads((Path(r["bundle"]) / "scheduler_ownership.json").read_text(encoding="utf-8"))
    assert own["state"] == "removed" and own["parent_cleanup"]["status"] == "PASS"


def test_unconfirmed_stop_after_outer_timeout_is_fail_with_recovery(results):
    r = results["outer_timeout_unkillable"]
    c = steps(r)["scheduler_cleanup"]
    assert r["exit"] == 1 and c["status"] == "FAIL"
    assert "still alive after stop: python.exe pid 4001" in c["message"] and "Recovery: Stop-ScheduledTask -TaskName 'EGXQuantLabSelfTest-stubhang0001'" in c["message"]
    assert not c["details"]["cleanup"]["execution_stopped"]
    assert json.loads((Path(r["bundle"]) / "scheduler_ownership.json").read_text(encoding="utf-8"))["state"] == "cleanup_incomplete"


def test_parent_never_touches_a_same_named_task_without_this_runs_token(results):
    r = results["outer_timeout_foreign"]
    c = steps(r)["scheduler_cleanup"]
    assert r["exit"] == 1 and c["status"] == "FAIL" and "was NOT touched" in c["message"]
    assert r["sched_state"]["calls"] == [] and "EGXQuantLabSelfTest-stubhang0001" in dict(r["sched_state"]["tasks"])
