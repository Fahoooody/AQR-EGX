"""The collection-run reader and the launcher's outcome contract (T-024).

The launcher now writes `outcome` into `runs/<stamp>/run.json`: a state, an exit code, the failed steps, the pipeline's
own verdict and the reasons. This reader has to use it, and has to keep doing exactly what it did for every record
written before that field existed.

What is asserted here is the reader's *result* and the *wording the page shows*, not merely that parsing succeeds:
`status` drives the coloured pill, `status_text` is the paragraph under it, and `steps` is the table of exit codes.
A run whose every step exited 0 must not read as a healthy collection when the build said its output was incomplete.

Precedence, in this order:

1. no readable record            -> RUNNING_OR_INTERRUPTED
2. no finished_at_utc            -> RUNNING_OR_INTERRUPTED, whatever `outcome` says
3. a recognised outcome          -> PARTIAL when the steps look clean or partly failed
4. no outcome, or one this build cannot read -> the step-derived result, exactly as before
"""
from __future__ import annotations

import json
from pathlib import Path

from egxlab.api import status as status_api

STAMP = "20261029T173004969Z"
MARKET_TEXT = "Collection finished, but the market output is incomplete."
OPTIONAL_TEXT = "Collection finished, but an optional source failed: public-document-sample exited 1. The market data is complete."
CRITICAL_TEXT = "Collection finished, but the run reported a critical failure. The market pipeline reported FAILED."

CLEAN_STEPS = [
    ("egx-market-observation", 0), ("egx-history-refresh", 0), ("yahoo-history", 0), ("egx-history", 0),
    ("public-document-sample", 0), ("status", 0), ("collection-report", 0), ("market-pipeline", 0),
]


def _outcome(state: str, *, pipeline: dict | None = None, optional_failed: list[str] | None = None,
             reasons: list[str] | None = None) -> dict:
    return {
        "state": state, "exit_code": 3 if state.startswith("DEGRADED_MARKET") else 2,
        "failed_steps": list(optional_failed or []),
        "optional_failed_steps": list(optional_failed or []),
        "optional_steps": ["public-document-sample"],
        "market_pipeline": pipeline,
        "degradations": [], "reasons": list(reasons or []), "error": None,
    }


def _root(tmp_path: Path, *, steps=CLEAN_STEPS, outcome: dict | None = None,
          finished: str | None = "2026-10-29T17:34:46Z", record: dict | None = None) -> Path:
    run = tmp_path / "runs" / STAMP
    run.mkdir(parents=True)
    if record is None:
        record = {
            "started_stamp_utc": STAMP, "finished_at_utc": finished,
            "steps": [{"step": n, "exit_code": c, "timed_out": False,
                       "stdout": f"runs/{STAMP}/{n}.stdout.txt", "stderr": f"runs/{STAMP}/{n}.stderr.txt"}
                      for n, c in steps],
            "admission": "RESEARCH_ONLY", "production_eligible": False, "note": "n",
        }
        if outcome is not None:
            record["outcome"] = outcome
    (run / "run.json").write_text(json.dumps(record), encoding="utf-8-sig")   # as the launcher writes it
    return tmp_path


def _one(tmp_path: Path):
    runs = status_api.collector_runs(tmp_path)
    assert len(runs) == 1
    return runs[0]


# ---------------------------------------------------------------------------------------------------- degraded market

def test_market_degraded_is_partial_with_the_market_wording(tmp_path):
    """Every step exited 0. The build still said the snapshot was incomplete, so the run is not healthy."""
    outcome = _outcome("DEGRADED_MARKET_OUTPUT",
                       pipeline={"state": "PARTIAL", "exit_code": 2, "published": True, "source": "printed run record"})
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == MARKET_TEXT + " The build reported PARTIAL and published the snapshot."


def test_market_degraded_without_a_readable_verdict_says_so_and_names_the_optional_failure(tmp_path):
    steps = [(n, 1 if n == "public-document-sample" else 0) for n, _ in CLEAN_STEPS]
    outcome = _outcome("DEGRADED_MARKET_OUTPUT", pipeline=None, optional_failed=["public-document-sample"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == (MARKET_TEXT + " The build left no readable verdict."
                               " The document source also failed: public-document-sample.")


def test_market_degraded_keeps_every_step_exit_code_and_log_path(tmp_path):
    """The wording must not come at the cost of the step table: exit codes and log paths stay as recorded."""
    outcome = _outcome("DEGRADED_MARKET_OUTPUT",
                       pipeline={"state": "PARTIAL", "exit_code": 2, "published": True, "source": "printed run record"})
    run = _one(_root(tmp_path, outcome=outcome))
    assert [s.step for s in run.steps] == [n for n, _ in CLEAN_STEPS]
    assert [s.exit_code for s in run.steps] == [0] * 8
    assert run.steps[-1].step == "market-pipeline"


# ------------------------------------------------------------------------------------------------ degraded optional

def test_optional_source_degradation_is_distinguished_from_healthy_completion(tmp_path):
    steps = [(n, 1 if n == "public-document-sample" else 0) for n, _ in CLEAN_STEPS]
    outcome = _outcome("DEGRADED_OPTIONAL_SOURCE", optional_failed=["public-document-sample"],
                       reasons=["optional step public-document-sample exited 1"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == OPTIONAL_TEXT


def test_healthy_run_still_reads_complete(tmp_path):
    outcome = _outcome("HEALTHY", pipeline={"state": "OK", "exit_code": 0, "published": True, "source": "printed run record"})
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status == "COMPLETE"
    assert run.status_text == "All 8 steps exited normally (data quality is checked separately)"


# ---------------------------------------------------------------------------------------------------------- critical

def test_a_critical_outcome_is_never_complete(tmp_path):
    """The pipeline reported FAILED while its process exited 0: no step failed, and the run is still not healthy."""
    outcome = _outcome("CRITICAL", pipeline={"state": "FAILED", "exit_code": 5, "published": False, "source": "printed run record"},
                       reasons=["the market pipeline reported FAILED"])
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == CRITICAL_TEXT


def test_a_critical_outcome_with_failed_steps_keeps_the_step_wording(tmp_path):
    """When the steps themselves failed, the step evidence is what the page should show."""
    steps = [(n, 1 if n == "egx-market-observation" else 0) for n, _ in CLEAN_STEPS]
    outcome = _outcome("CRITICAL", reasons=["required step egx-market-observation exited 1"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == "Partial: 1 of 8 steps failed (egx-market-observation)"


# --------------------------------------------------------------------------------------------------- precedence

def test_a_missing_finish_time_beats_any_outcome(tmp_path):
    """An aborted run must stay 'not recorded as finished', however much the record claims."""
    outcome = _outcome("DEGRADED_MARKET_OUTPUT",
                       pipeline={"state": "PARTIAL", "exit_code": 2, "published": True, "source": "printed run record"})
    run = _one(_root(tmp_path, outcome=outcome, finished=None))
    assert run.status == "RUNNING_OR_INTERRUPTED"
    assert run.status_text == "Not recorded as finished"


def test_an_unreadable_record_is_still_running_or_interrupted(tmp_path):
    run_dir = tmp_path / "runs" / STAMP
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text("{not json", encoding="utf-8")
    run = _one(tmp_path)
    assert run.status == "RUNNING_OR_INTERRUPTED"
    assert run.status_text == "No readable run record (still running, or interrupted)"
    assert run.steps == []


# ------------------------------------------------------------------------------------------- historical and malformed

def test_a_record_without_an_outcome_reads_exactly_as_before(tmp_path):
    steps = [(n, 1 if n == "public-document-sample" else 0) for n, _ in CLEAN_STEPS]
    run = _one(_root(tmp_path, steps=steps))
    assert run.status == "PARTIAL"
    assert run.status_text == "Partial: 1 of 8 steps failed (public-document-sample)"


def test_a_legacy_clean_record_reads_complete(tmp_path):
    run = _one(_root(tmp_path))
    assert run.status == "COMPLETE"
    assert run.status_text == "All 8 steps exited normally (data quality is checked separately)"


def test_an_unknown_outcome_state_falls_back_to_the_step_record(tmp_path):
    outcome = _outcome("SOMETHING_THIS_BUILD_DOES_NOT_KNOW")
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status == "COMPLETE"
    assert run.status_text == "All 8 steps exited normally (data quality is checked separately)"


def test_a_malformed_outcome_never_raises_and_falls_back(tmp_path):
    """A string, a list, a null and a non-string state are all records this reader must survive."""
    for index, bad in enumerate(("degraded", ["DEGRADED_MARKET_OUTPUT"], None, {"state": 42}, {"state": ""}, {})):
        root = tmp_path / f"case-{index}"
        run = _one(_root(root, outcome=bad))
        assert run.status == "COMPLETE", bad
        assert run.status_text == "All 8 steps exited normally (data quality is checked separately)", bad
