"""The run's verdict, its exit code and its record (T-094).

Every case here is a way a run can end, and each one must end in the same place ``Run-Collection.ps1`` ends: the
process exit code, the record and the reason all agree, and a nonzero code is never turned into a success.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from egxlab.ops.cloudjob import runner
from egxlab.ops.cloudjob.plan import RunConfig, Step


def config(tmp_path: Path, **kw) -> RunConfig:
    base = dict(collector_dir=tmp_path / "collector", app_root=tmp_path / "app",
                collector_root=tmp_path / "state" / "data", market_home=tmp_path / "state" / "market",
                python=sys.executable, step_timeout_seconds=60, pipeline_timeout_seconds=60)
    base.update(kw)
    cfg = RunConfig(**base)
    for folder in (cfg.app_root, cfg.collector_dir, cfg.collector_root, cfg.market_home):
        Path(folder).mkdir(parents=True, exist_ok=True)
    return cfg


def stub(tmp_path: Path, name: str, body: str) -> Path:
    folder = tmp_path / "collector"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.py"
    path.write_text(body, encoding="utf-8")
    return path


def step(name: str, script: str, optional: bool = False) -> Step:
    return Step(name=name, argv=(f"{script}.py",), optional=optional, timeout_seconds=60)


def market_step(tmp_path: Path, script_body: str) -> Step:
    path = tmp_path / f"market_{abs(hash(script_body))}.py"
    path.write_text(script_body, encoding="utf-8")
    return Step(name="market-pipeline", argv=(sys.executable, str(path)), kind="market", timeout_seconds=60)


def test_all_steps_succeed_is_healthy_and_zero(tmp_path):
    stub(tmp_path, "ok", "print('{\"attempted\": 1}')\n")
    record = runner.run_plan([step("one", "ok"), step("two", "ok")], config(tmp_path), tmp_path / "run",
                             run_id="r1")
    assert record["outcome"]["state"] == "HEALTHY"
    assert record["outcome"]["exit_code"] == 0
    assert record["outcome"]["failed_steps"] == []
    assert record["admission"] == "RESEARCH_ONLY"
    assert record["production_eligible"] is False


def test_a_required_step_failing_is_critical_one(tmp_path):
    stub(tmp_path, "bad", "import sys\nsys.exit(1)\n")
    stub(tmp_path, "ok", "print('fine')\n")
    record = runner.run_plan([step("one", "bad"), step("two", "ok")], config(tmp_path), tmp_path / "run", run_id="r2")
    assert record["outcome"]["state"] == "CRITICAL"
    assert record["outcome"]["exit_code"] == 1
    assert record["outcome"]["failed_steps"] == ["one"]
    assert "required step one exited 1" in record["outcome"]["reasons"]


def test_an_optional_step_failing_degrades_but_does_not_fail(tmp_path):
    stub(tmp_path, "bad", "import sys\nsys.exit(1)\n")
    stub(tmp_path, "ok", "print('fine')\n")
    record = runner.run_plan([step("one", "ok"), step("documents", "bad", optional=True)],
                             config(tmp_path), tmp_path / "run", run_id="r3")
    assert record["outcome"]["state"] == "DEGRADED_OPTIONAL_SOURCE"
    assert record["outcome"]["exit_code"] == 2
    assert record["outcome"]["failed_steps"] == ["documents"]
    assert record["outcome"]["optional_failed_steps"] == ["documents"]
    # It stopped being critical; it did not stop being a failure.
    assert record["outcome"]["degradations"][0]["kind"] == "optional_source_failed"


def test_a_partial_build_is_degraded_market_output(tmp_path):
    market = market_step(tmp_path, "print('Market snapshot 2026-11-16T17:34:21+00:00 -> /m/s.json')\n"
                                   "print('  outcome: PARTIAL (exit 2); published')\n")
    record = runner.run_plan([market], config(tmp_path), tmp_path / "run", run_id="r4")
    assert record["outcome"]["state"] == "DEGRADED_MARKET_OUTPUT"
    assert record["outcome"]["exit_code"] == 3
    assert record["outcome"]["market_pipeline"]["state"] == "PARTIAL"
    assert record["outcome"]["market_pipeline"]["published"] is True
    assert record["snapshot_file"] == "/m/s.json"


def test_a_failed_build_is_critical(tmp_path):
    market = market_step(tmp_path, "print('Market snapshot 2026-11-16T17:34:21+00:00 -> /m/s.json')\n"
                                   "print('  outcome: FAILED (exit 1); NOT published')\n")
    record = runner.run_plan([market], config(tmp_path), tmp_path / "run", run_id="r5")
    assert record["outcome"]["state"] == "CRITICAL"
    assert record["outcome"]["exit_code"] == 1
    assert "the market pipeline reported FAILED" in record["outcome"]["reasons"]


def test_a_zero_exit_without_a_verdict_is_not_healthy(tmp_path):
    market = market_step(tmp_path, "print('something unparseable')\n")
    record = runner.run_plan([market], config(tmp_path), tmp_path / "run", run_id="r6")
    assert record["outcome"]["state"] == "DEGRADED_MARKET_OUTPUT"
    assert record["outcome"]["degradations"][0]["kind"] == "market_verdict_unreadable"


def test_a_stray_line_before_the_record_does_not_hide_the_verdict(tmp_path):
    market = market_step(tmp_path, "print('a host warning')\nprint('{')\n"
                                   "print(' \"outcome\": {\"state\": \"COMPLETE\", \"exit_code\": 0, "
                                   "\"published\": true}')\nprint('}')\n")
    record = runner.run_plan([market], config(tmp_path), tmp_path / "run", run_id="r7")
    assert record["outcome"]["state"] == "HEALTHY"


def test_a_timeout_is_124_and_critical(tmp_path):
    stub(tmp_path, "slow", "import time\ntime.sleep(5)\n")
    cfg = config(tmp_path)
    slow = Step(name="one", argv=("slow.py",), timeout_seconds=1)
    record = runner.run_plan([slow], cfg, tmp_path / "run", run_id="r8")
    assert record["steps"][0]["timed_out"] is True
    assert record["steps"][0]["exit_code"] == 124
    assert record["outcome"]["state"] == "CRITICAL"


def test_a_missing_interpreter_refuses_to_report_success(tmp_path):
    stub(tmp_path, "ok", "print('fine')\n")
    cfg = config(tmp_path, python=str(tmp_path / "no-such-python"))
    with pytest.raises(RuntimeError, match="did not produce an exit code"):
        runner.run_plan([step("one", "ok")], cfg, tmp_path / "run", run_id="r9")


def test_step_logs_are_kept_as_evidence(tmp_path):
    stub(tmp_path, "ok", "print('hello out')\nimport sys\nprint('hello err', file=sys.stderr)\n")
    run_dir = tmp_path / "run"
    runner.run_plan([step("one", "ok")], config(tmp_path), run_dir, run_id="r10")
    assert "hello out" in (run_dir / "one.stdout.txt").read_text(encoding="utf-8")
    assert "hello err" in (run_dir / "one.stderr.txt").read_text(encoding="utf-8")
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["steps"][0]["started_at_utc"] and record["steps"][0]["finished_at_utc"]
    assert record["steps"][0]["duration_seconds"] >= 0


def test_a_source_refusal_is_recorded_without_stopping_the_plan(tmp_path):
    stub(tmp_path, "refused", "print('{\"http_status\": 429, \"error\": \"cooldown\"}')\n")
    stub(tmp_path, "ok", "print('fine')\n")
    record = runner.run_plan([step("one", "refused"), step("two", "ok")], config(tmp_path), tmp_path / "run",
                             run_id="r11")
    assert record["source_refusals"] == [{"step": "one", "http_status": 429}]
    assert [s["step"] for s in record["steps"]] == ["one", "two"]   # the next step still ran
    assert record["outcome"]["state"] == "HEALTHY"                  # a refusal is not a crash


def test_the_record_carries_the_limits_that_were_asked_for(tmp_path):
    stub(tmp_path, "ok", "print('fine')\n")
    cfg = config(tmp_path, batch_size=7, daily_call_cap=9, interval=4.0)
    record = runner.run_plan([step("one", "ok")], cfg, tmp_path / "run", run_id="r12")
    assert record["limits"] == {"batch_size": 7, "interval": 4.0, "daily_call_cap": 9, "snapshot_phase": "evening",
                                "refresh_symbols": ["COMI.CA", "INFI.CA", "ARAB.CA"]}


def test_the_machine_readable_outcome_carries_component_states(tmp_path):
    outcome = {"state": "PARTIAL", "exit_code": 2, "publishable": True, "published": True,
               "component_states": {"egx_whole_market": "OK", "egx_price_history": "OK", "mubasher": "UNAVAILABLE"},
               "failed_components": [], "unavailable_components": ["mubasher"], "degraded_components": ["mubasher"],
               "required": ["egx_whole_market", "egx_price_history", "mubasher"], "reasons": ["mubasher is UNAVAILABLE"]}
    body = ("print('Market snapshot 2026-11-16T17:34:21+00:00 -> /m/s.json')\n"
            "print('  outcome: PARTIAL (exit 2); published')\n"
            f"print('  outcome-json: {json.dumps(outcome)}')\n")
    market = market_step(tmp_path, body)
    record = runner.run_plan([market], config(tmp_path), tmp_path / "run", run_id="r-json")
    pipeline = record["outcome"]["market_pipeline"]
    assert pipeline["source"] == "outcome-json line"
    assert pipeline["component_states"]["egx_whole_market"] == "OK"
    assert pipeline["unavailable_components"] == ["mubasher"]
    assert record["outcome"]["exit_code"] == 3                   # the verdict never rewrites the code


def test_an_error_record_says_the_launcher_failed(tmp_path):
    record = runner.error_record("r13", "ValueError: no durable state configured")
    assert record["outcome"]["state"] == "ERROR"
    assert record["outcome"]["exit_code"] == 4
    assert record["finished_at_utc"] is None      # an aborted run must not look like a finished one
    assert "the launcher failed" in record["outcome"]["reasons"][0]
