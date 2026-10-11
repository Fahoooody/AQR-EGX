"""D1 residuals (independent audit of 44f9134, R1/R2): a failed run is recorded FAILED whenever it is unfinished, and the
best-effort traceback log never gates the database record.

Policy: a run is FINALIZED only as COMPLETE or PARTIAL and a failed retry leaves it untouched. An unfinished registered run
(STARTED or FAILED) is recorded FAILED even if its immutable report is already stored (the detail then carries ``report_id``).
The log file and the database update are independent; the original exception object always escapes, carrying the outcome as
``egx_run_state``. KeyboardInterrupt/SystemExit record nothing. SYNTHETIC DEMO homes only."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone

import pytest

from egxlab import cli, pipeline
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo

from tests.invariants.test_d1_missing_held_price import _hold

pytestmark = pytest.mark.invariant


@pytest.fixture
def demo(tmp_path):
    st = load_settings(None, home=tmp_path / "home", mode="demo")
    s = Store.open(st.db_path)
    build_demo(s, sessions=200)
    pipeline.seed_demo_ledger(s)
    yield s, st
    s.close()


def _runs(s):
    return [dict(r) for r in s.conn.execute("SELECT run_id, status, detail, finished_at FROM runs")]


def _reports(s):
    return s.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='DailyReport'").fetchone()[0]


def _raiser(exc):
    def f(*a, **k):
        raise exc
    return f


# ------------------------------------------------------------------------------------------ R1: export failure
def test_r1_first_export_failure_is_recorded_failed_with_the_report_id_and_the_retry_completes(demo, monkeypatch):
    s, st = demo
    issued = datetime.now(timezone.utc)
    real = pipeline.write_report_files
    err = OSError("synthetic export target unavailable")
    monkeypatch.setattr(pipeline, "write_report_files", _raiser(err))
    with pytest.raises(OSError) as ei:
        pipeline.run_daily(s, st, issued_at=issued)
    assert ei.value is err                                          # the original object, not a wrapper
    assert _reports(s) == 1
    [run] = _runs(s)
    assert run["status"] == "FAILED" and run["finished_at"]
    d = json.loads(run["detail"])
    assert d["error"].startswith("OSError: synthetic export")
    rid = s.conn.execute("SELECT json_extract(payload,'$.report_id') FROM docs WHERE kind='DailyReport'").fetchone()[0]
    assert d["report_id"] == rid and "after the report was stored" in d["note"]
    assert d["log"] == f"logs/{run['run_id']}.log" and (st.home / "logs" / f"{run['run_id']}.log").exists()
    assert ei.value.egx_run_state["outcome"] == "recorded_failed"

    monkeypatch.setattr(pipeline, "write_report_files", real)
    r = pipeline.run_daily(s, st, issued_at=issued)                 # same run, same explicit issued_at
    assert r.status == "COMPLETE" and r.report.run_id == run["run_id"] and r.report.report_id == rid
    assert [x["status"] for x in _runs(s)] == ["COMPLETE"] and _reports(s) == 1
    assert pipeline.verify_report(s, r.report.report_id, r.paths["json"]) == []


# ------------------------------------------------------------------------------------------ R2: logging failure
def test_r2_a_logging_failure_does_not_skip_the_database_failure_record(demo, monkeypatch):
    s, st = demo
    (st.home / "logs").write_text("an ordinary file occupies the logs directory path", encoding="utf-8")
    err = RuntimeError("synthetic assessment failure")
    monkeypatch.setattr(pipeline, "assess_security", _raiser(err))
    with pytest.raises(RuntimeError) as ei:
        pipeline.run_daily(s, st)
    assert ei.value is err
    [run] = _runs(s)
    assert run["status"] == "FAILED" and run["finished_at"]
    d = json.loads(run["detail"])
    assert d["error"] == "RuntimeError: synthetic assessment failure"
    assert d["log"] is None and d["log_error"]                      # no log is claimed; the logging error is recorded
    assert (st.home / "logs").is_file()                             # nothing was written over the obstruction
    assert _reports(s) == 0
    state = ei.value.egx_run_state
    assert state["outcome"] == "recorded_failed" and state["log_written"] is False


# ------------------------------------------------------------------------------------------ controls
def test_a_failed_retry_keeps_a_finalized_partial_run_unchanged(demo, monkeypatch):
    s, st = demo
    _hold(s, st)
    assert pipeline.run_daily(s, st).status == "PARTIAL"
    before = _runs(s)
    err = RuntimeError("retry failure")
    monkeypatch.setattr(pipeline, "assess_security", _raiser(err))
    with pytest.raises(RuntimeError) as ei:
        pipeline.run_daily(s, st)
    assert ei.value is err and _runs(s) == before and _reports(s) == 1
    assert ei.value.egx_run_state["outcome"] == "finalized_kept"


def test_a_complete_run_is_still_reused(demo):
    s, st = demo
    first = pipeline.run_daily(s, st)
    again = pipeline.run_daily(s, st)
    assert first.status == "COMPLETE" and again.reused and again.report.report_id == first.report.report_id
    assert _reports(s) == 1


@pytest.mark.parametrize("exc", [KeyboardInterrupt("stop"), SystemExit(3)])
def test_non_exception_interrupts_leave_the_run_started_and_unrecorded(demo, monkeypatch, exc):
    s, st = demo
    monkeypatch.setattr(pipeline, "assess_security", _raiser(exc))
    with pytest.raises(type(exc)) as ei:
        pipeline.run_daily(s, st)
    assert ei.value is exc and not hasattr(ei.value, "egx_run_state")
    assert [x["status"] for x in _runs(s)] == ["STARTED"] and not (st.home / "logs").exists()


def test_a_database_update_failure_still_raises_the_original_and_reports_not_recorded(demo, monkeypatch):
    s, st = demo
    err = RuntimeError("synthetic assessment failure")
    monkeypatch.setattr(pipeline, "assess_security", _raiser(err))
    monkeypatch.setattr(s, "finish_run", _raiser(OSError("database unavailable")))
    with pytest.raises(RuntimeError) as ei:
        pipeline.run_daily(s, st)
    assert ei.value is err
    state = ei.value.egx_run_state
    assert state["outcome"] == "not_recorded" and "database unavailable" in state["reason"] and state["log_written"] is True
    assert [x["status"] for x in _runs(s)] == ["STARTED"]


def test_a_failure_before_the_run_is_registered_is_not_registered(demo):
    s, st = demo
    with pytest.raises(ValueError) as ei:
        pipeline.run_daily(s, st, knowledge="bogus")
    assert ei.value.egx_run_state["outcome"] == "not_registered" and ei.value.egx_run_state["run_id"] is None
    assert _runs(s) == []


# ------------------------------------------------------------------------------------------ scheduled command messages
def _args(st):
    return argparse.Namespace(config=None, mode=st.mode, home=str(st.home), profile=None)


@pytest.mark.parametrize("state,needle", [
    ({"run_id": "r", "outcome": "recorded_failed", "reason": "x", "log_written": True}, "recorded FAILED"),
    ({"run_id": None, "outcome": "not_registered", "reason": "x", "log_written": False}, "no run was registered"),
    ({"run_id": "r", "outcome": "finalized_kept", "reason": "finalized as PARTIAL", "log_written": True},
     "earlier final status was kept"),
    ({"run_id": "r", "outcome": "not_recorded", "reason": "x", "log_written": False}, "could not be recorded"),
])
def test_scheduled_command_states_the_real_outcome_and_takes_no_backup(tmp_path, monkeypatch, state, needle):
    st = load_settings(None, home=tmp_path / "home", mode="demo")
    Store.open(st.db_path).close()

    def fake(*a, **k):
        e = RuntimeError("stub failure")
        e.egx_run_state = state
        raise e

    monkeypatch.setattr(pipeline, "run_daily", fake)
    with pytest.raises(SystemExit) as e:
        cli.cmd_scheduled(_args(st))
    msg = str(e.value.code)
    assert needle in msg and "stub failure" in msg and "no backup or checkpoint was taken" in msg
    if state["outcome"] != "recorded_failed":
        assert "recorded FAILED" not in msg
    assert not (st.home / "checkpoints.jsonl").exists()
    assert not st.backups_dir.exists() or not list(st.backups_dir.iterdir())
