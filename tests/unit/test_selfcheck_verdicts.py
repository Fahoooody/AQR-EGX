"""Regression tests: the self-check must reject incomplete or unproven verification evidence."""
from __future__ import annotations

import subprocess

import pytest

from egxlab.ops import selfcheck as sc

GOOD_KILL = {"run_id_at_kill": "run_x", "alive_at_kill": True, "writer_lock_held_at_kill": True, "recovered_status": "COMPLETE",
             "runs_after": [["run_x", "COMPLETE"]], "reports_after": 1, "report_run_ids": ["run_x"],
             "writer_lock_held_after_recovery": False}


def test_good_kill_evidence_is_accepted():
    assert sc.evaluate_kill_evidence(GOOD_KILL) == []


@pytest.mark.parametrize("patch, expected", [
    ({"alive_at_kill": False}, "already exited"),
    ({"run_id_at_kill": None}, "no STARTED run"),
    ({"writer_lock_held_at_kill": False}, "did not hold the writer lock"),
    ({"recovered_status": "PARTIAL"}, "recovery status"),
    ({"runs_after": [["run_other", "COMPLETE"]]}, "differs from interrupted"),
    ({"runs_after": [["run_x", "COMPLETE"], ["run_y", "COMPLETE"]]}, "exactly 1 daily run"),
    ({"reports_after": 2}, "exactly 1 report"),
    ({"report_run_ids": ["run_other"]}, "not the interrupted run"),
    ({"writer_lock_held_after_recovery": True}, "still held"),
])
def test_incomplete_kill_evidence_is_rejected(patch, expected):
    problems = sc.evaluate_kill_evidence({**GOOD_KILL, **patch})
    assert problems and any(expected in p for p in problems)


def _cp(code: int, tail: str) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(["pytest"], code, stdout=f"....\n{tail}\n", stderr="")


def test_invariant_suite_failure_fails_the_tests_check(monkeypatch):
    calls = iter([_cp(0, "316 passed in 50.0s"), _cp(1, "2 failed, 107 passed, 207 deselected in 40.0s")])
    monkeypatch.setattr(sc, "_run", lambda cmd, timeout=900: next(calls))
    with pytest.raises(AssertionError, match="invariant suite: pytest exit code 1"):
        sc.check_tests(None)


@pytest.mark.parametrize("res, msg", [
    (_cp(0, "no tests ran in 0.01s"), "expected >0 passed"),
    (_cp(0, "1 failed, 10 passed in 1s"), "expected >0 passed and 0 failed"),
    (_cp(5, "no tests collected"), "exit code 5"),
])
def test_pytest_summary_judgement(res, msg):
    with pytest.raises(AssertionError, match=msg):
        sc.judge_pytest("suite", sc.summarize_pytest(res))
    sc.judge_pytest("suite", sc.summarize_pytest(_cp(0, "12 passed, 3 deselected in 1.0s")))


def test_skipped_required_check_is_partial_not_pass():
    all_pass = {n: {"status": "PASS"} for n in sc.REQUIRED}
    assert sc.verdict(all_pass) == "PASS"
    assert sc.verdict({**all_pass, "dashboard": {"status": "SKIPPED"}}) == "PARTIAL"
    missing = dict(all_pass)
    missing.pop("scheduled_command")
    assert sc.verdict(missing) == "PARTIAL"
    assert sc.verdict({**all_pass, "dashboard": {"status": "SKIPPED"}, "tests": {"status": "FAIL"}}) == "FAIL"


def test_run_marks_partial_and_not_all_passed(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "CHECKS", [("environment", lambda w: {"ok": True})])
    ev = sc.run(tmp_path / "w", tmp_path / "ev.json", skip=set())
    assert ev["verdict"] == "PARTIAL" and ev["all_passed"] is False   # 7 required checks never ran


def test_verify_scheduled_home_detects_missing_outputs(tmp_path):
    from egxlab.config import load_settings
    from egxlab.db.store import Store

    st = load_settings(home=tmp_path / "h", mode="demo")
    Store.open(st.db_path).close()                       # empty store: nothing was scheduled
    r = sc.verify_scheduled_home(st.home, "demo")
    assert any("expected 1 report" in p for p in r["problems"])
    assert any("no scheduled backup" in p for p in r["problems"])
