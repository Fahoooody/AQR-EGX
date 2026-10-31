"""The collection-run reader and the launcher's outcome contract (T-024).

The launcher now writes `outcome` into `runs/<stamp>/run.json`: a state, an exit code, the failed steps, the pipeline's
own verdict and the reasons. This reader has to use it, and has to keep doing exactly what it did for every record
written before that field existed.

What is asserted here is the reader's *result* and the *wording the page shows*, not merely that parsing succeeds:
`status` drives the coloured pill, `status_text` is the paragraph under it, and `steps` is the table of exit codes.
A run whose every step exited 0 must not read as a healthy collection when the build said its output was incomplete.

Precedence, in this order:

1. no readable record            -> RUNNING_OR_INTERRUPTED
2. no finished_at_utc            -> RUNNING_OR_INTERRUPTED, whatever `outcome` says (its error text is still carried)
3. the step record               -> FAILED when no step completed, PARTIAL when some failed, COMPLETE when all are clean
4. the launcher's verdict        -> can only move that towards less healthy: a degraded verdict makes a clean or partly
                                    failed run PARTIAL, a critical verdict does the same when no step failed, and an
                                    error verdict adds the launcher's own message — to the step wording, or in place of
                                    it when no step failed
5. no outcome, or one this build cannot read -> step 3's result, exactly as before
"""
from __future__ import annotations

import json
from pathlib import Path

from egxlab.api import status as status_api

STAMP = "20261029T173004969Z"
MARKET_LEAD = "Collection finished, but the market output is incomplete."
UNVERIFIED_LEAD = "Collection finished, but the market output could not be verified."
OPTIONAL_TEXT = ("Collection finished, but an optional source failed: public-document-sample exited 1."
                 " The market output is complete.")
CRITICAL_TEXT = "Collection finished, but the run reported a critical failure. The market pipeline reported FAILED."

CLEAN_STEPS = [
    ("egx-market-observation", 0), ("egx-history-refresh", 0), ("yahoo-history", 0), ("egx-history", 0),
    ("public-document-sample", 0), ("status", 0), ("collection-report", 0), ("market-pipeline", 0),
]
OK_PIPELINE = {"state": "OK", "exit_code": 0, "published": True, "source": "printed run record"}

# The launcher's exit code for each state, so a fixture cannot describe a record the launcher would never write.
EXIT_CODES = {"HEALTHY": 0, "DEGRADED_OPTIONAL_SOURCE": 2, "DEGRADED_MARKET_OUTPUT": 3, "CRITICAL": 1, "ERROR": 4}


def _outcome(state: str, *, pipeline: dict | None = None, optional_failed: list[str] | None = None,
             failed: list[str] | None = None, reasons: list[str] | None = None, error: str | None = None) -> dict:
    return {
        "state": state, "exit_code": EXIT_CODES.get(state, 0),
        "failed_steps": list(failed or []),
        "optional_failed_steps": list(optional_failed or []),
        "optional_steps": ["public-document-sample"],
        "market_pipeline": pipeline,
        "degradations": [], "reasons": list(reasons or []), "error": error,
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
    assert run.status_text == MARKET_LEAD + " The build reported PARTIAL and published the snapshot."


def test_market_degraded_without_a_readable_verdict_is_unverified_not_incomplete(tmp_path):
    """An unreadable verdict is weaker than an incomplete one, and the sentence must not overstate it."""
    steps = [(n, 1 if n == "public-document-sample" else 0) for n, _ in CLEAN_STEPS]
    outcome = _outcome("DEGRADED_MARKET_OUTPUT", pipeline=None, optional_failed=["public-document-sample"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == (UNVERIFIED_LEAD + " The build left no readable verdict."
                               " The optional source also failed: public-document-sample.")


def test_market_degraded_without_a_publication_state_does_not_invent_one(tmp_path):
    outcome = _outcome("DEGRADED_MARKET_OUTPUT", pipeline={"state": "PARTIAL", "exit_code": 2})
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status_text == MARKET_LEAD + " The build reported PARTIAL and its publication state is not recorded."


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
    outcome = _outcome("DEGRADED_OPTIONAL_SOURCE", pipeline=OK_PIPELINE, optional_failed=["public-document-sample"],
                       reasons=["optional step public-document-sample exited 1"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == OPTIONAL_TEXT


def test_optional_source_degradation_claims_nothing_about_a_market_build_that_did_not_run(tmp_path):
    """A run with no pipeline step has no market verdict, so it must not be told its market output is complete."""
    steps = [(n, 1 if n == "public-document-sample" else 0) for n, _ in CLEAN_STEPS if n != "market-pipeline"]
    outcome = _outcome("DEGRADED_OPTIONAL_SOURCE", pipeline=None, optional_failed=["public-document-sample"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == "Collection finished, but an optional source failed: public-document-sample exited 1."


def test_optional_source_degradation_claims_nothing_when_the_pipeline_did_not_succeed(tmp_path):
    """A pipeline that ran and did not report OK is not evidence that the market output is complete."""
    steps = [(n, 1 if n == "public-document-sample" else 0) for n, _ in CLEAN_STEPS]
    outcome = _outcome("DEGRADED_OPTIONAL_SOURCE", pipeline={"state": "UNAVAILABLE", "exit_code": 4, "published": False},
                       optional_failed=["public-document-sample"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status_text == "Collection finished, but an optional source failed: public-document-sample exited 1."


def test_optional_source_degradation_claims_nothing_when_the_snapshot_was_not_published(tmp_path):
    steps = [(n, 1 if n == "public-document-sample" else 0) for n, _ in CLEAN_STEPS]
    outcome = _outcome("DEGRADED_OPTIONAL_SOURCE",
                       pipeline={"state": "OK", "exit_code": 0, "published": False},
                       optional_failed=["public-document-sample"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status_text == "Collection finished, but an optional source failed: public-document-sample exited 1."


def test_optional_source_degradation_without_a_named_step_still_reads_as_a_sentence(tmp_path):
    outcome = _outcome("DEGRADED_OPTIONAL_SOURCE", pipeline=OK_PIPELINE)
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status_text == "Collection finished, but an optional source failed. The market output is complete."


def test_healthy_run_still_reads_complete(tmp_path):
    run = _one(_root(tmp_path, outcome=_outcome("HEALTHY", pipeline=OK_PIPELINE)))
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
    outcome = _outcome("CRITICAL", failed=["egx-market-observation"], reasons=["required step egx-market-observation exited 1"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == "Partial: 1 of 8 steps failed (egx-market-observation)"


def test_an_error_outcome_with_a_finish_time_is_not_complete(tmp_path):
    """Defensive: the launcher writes an ERROR record without a finish time, but a record that has one must still read."""
    outcome = _outcome("ERROR", error="The child could not be started.")
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == "Collection finished, but the run reported an error. The child could not be started."


def test_an_error_outcome_with_no_step_records_keeps_the_launchers_reason(tmp_path):
    """A pre-flight failure has a finish time and no steps: 'no step completed' alone would hide why."""
    outcome = _outcome("ERROR", error="Run the documented plan/import setup before starting a batch.")
    run = _one(_root(tmp_path, steps=[], outcome=outcome))
    assert run.status == "FAILED"
    assert run.status_text == ("Failed: no step completed."
                               " Run the documented plan/import setup before starting a batch.")


def test_an_error_outcome_adds_its_message_to_a_partly_failed_step_record(tmp_path):
    """The step wording names what failed; the launcher's own message says why the run stopped."""
    steps = [(n, 1 if n == "status" else 0) for n, _ in CLEAN_STEPS]
    outcome = _outcome("ERROR", error="the child process could not be started")
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == ("Partial: 1 of 8 steps failed (status). The child process could not be started.")


def test_an_error_outcome_without_error_text_falls_back_to_its_reasons(tmp_path):
    outcome = _outcome("ERROR", reasons=["the launcher stopped before it reported an outcome"])
    run = _one(_root(tmp_path, steps=[], outcome=outcome))
    assert run.status == "FAILED"
    assert run.status_text == ("Failed: no step completed."
                               " The launcher stopped before it reported an outcome.")


def test_a_publication_flag_that_is_not_a_boolean_is_not_read_as_one(tmp_path):
    """`published: 1` is not the record saying it published; the sentence says the state is not recorded."""
    outcome = _outcome("DEGRADED_MARKET_OUTPUT", pipeline={"state": "PARTIAL", "exit_code": 2, "published": 1})
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status_text == MARKET_LEAD + " The build reported PARTIAL and its publication state is not recorded."


def test_a_pipeline_state_that_is_only_whitespace_is_not_a_verdict(tmp_path):
    """`""` and `" "` name no state; the sentence must not become 'The build reported .'"""
    for index, state in enumerate(("", "   ")):
        root = tmp_path / f"blank-{index}"
        outcome = _outcome("DEGRADED_MARKET_OUTPUT", pipeline={"state": state, "exit_code": 2, "published": True})
        run = _one(_root(root, outcome=outcome))
        assert run.status == "PARTIAL"
        assert run.status_text == (UNVERIFIED_LEAD + " The build left no readable verdict.")


def test_a_critical_outcome_with_every_step_failed_stays_failed(tmp_path):
    """The strongest step statement wins; a critical verdict adds nothing to it."""
    steps = [(n, 1) for n, _ in CLEAN_STEPS]
    outcome = _outcome("CRITICAL", reasons=["required step egx-market-observation exited 1"])
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "FAILED"
    assert run.status_text == "Failed: no step completed"


def test_an_unpublished_pipeline_does_not_claim_the_market_output_is_complete(tmp_path):
    """Only a boolean `true` is the record saying it published; 1, 0 and an absent flag are not."""
    steps = [(n, 1 if n == "public-document-sample" else 0) for n, _ in CLEAN_STEPS]
    for index, published in enumerate((1, 0, None)):
        root = tmp_path / f"published-{index}"
        outcome = _outcome("DEGRADED_OPTIONAL_SOURCE",
                           pipeline={"state": "OK", "exit_code": 0, "published": published},
                           optional_failed=["public-document-sample"])
        run = _one(_root(root, steps=steps, outcome=outcome))
        assert run.status_text == "Collection finished, but an optional source failed: public-document-sample exited 1."


def test_an_inconsistent_market_verdict_is_not_called_incomplete(tmp_path):
    """A record the launcher would not write: it says the market is degraded while its own pipeline says OK."""
    outcome = _outcome("DEGRADED_MARKET_OUTPUT", pipeline={"state": "OK", "exit_code": 0, "published": True})
    run = _one(_root(tmp_path, outcome=outcome))
    assert run.status == "PARTIAL"
    assert run.status_text == ("Collection finished, but the market output could not be verified."
                               " The build reported OK.")


# --------------------------------------------------------------------------------------------------- precedence

def test_a_missing_finish_time_beats_any_outcome(tmp_path):
    """An aborted run must stay 'not recorded as finished', however much the record claims."""
    outcome = _outcome("DEGRADED_MARKET_OUTPUT",
                       pipeline={"state": "PARTIAL", "exit_code": 2, "published": True, "source": "printed run record"})
    run = _one(_root(tmp_path, outcome=outcome, finished=None))
    assert run.status == "RUNNING_OR_INTERRUPTED"
    assert run.status_text == "Not recorded as finished"


def test_a_missing_finish_time_carries_the_launchers_error_text(tmp_path):
    """A crashed launcher and a run still in progress must not read identically: the reason is in the record."""
    outcome = _outcome("ERROR", error="Cannot find path 'C:\\collector\\build_report.py' because it does not exist.")
    run = _one(_root(tmp_path, outcome=outcome, finished=None))
    assert run.status == "RUNNING_OR_INTERRUPTED"
    assert run.status_text == ("Not recorded as finished. Cannot find path 'C:\\collector\\build_report.py'"
                               " because it does not exist.")


def test_an_unreadable_record_is_still_running_or_interrupted(tmp_path):
    run_dir = tmp_path / "runs" / STAMP
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text("{not json", encoding="utf-8")
    run = _one(tmp_path)
    assert run.status == "RUNNING_OR_INTERRUPTED"
    assert run.status_text == "No readable run record (still running, or interrupted)"
    assert run.steps == []


def test_an_outcome_does_not_rescue_a_run_whose_steps_all_failed(tmp_path):
    """'No step completed' is the stronger statement and stays, whatever the verdict calls itself."""
    steps = [(n, 1) for n, _ in CLEAN_STEPS]
    outcome = _outcome("DEGRADED_MARKET_OUTPUT", pipeline={"state": "PARTIAL", "exit_code": 2, "published": True})
    run = _one(_root(tmp_path, steps=steps, outcome=outcome))
    assert run.status == "FAILED"
    assert run.status_text == "Failed: no step completed"


def test_an_outcome_without_any_step_record_does_not_read_complete(tmp_path):
    outcome = _outcome("DEGRADED_MARKET_OUTPUT", pipeline={"state": "PARTIAL", "exit_code": 2, "published": True})
    run = _one(_root(tmp_path, steps=[], outcome=outcome))
    assert run.status == "FAILED"
    assert run.status_text == "Failed: no step completed"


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
    run = _one(_root(tmp_path, outcome=_outcome("SOMETHING_THIS_BUILD_DOES_NOT_KNOW")))
    assert run.status == "COMPLETE"
    assert run.status_text == "All 8 steps exited normally (data quality is checked separately)"


def test_a_malformed_outcome_never_raises_and_falls_back(tmp_path):
    """A string, a list, a null and a non-string state are all records this reader must survive."""
    for index, bad in enumerate(("degraded", ["DEGRADED_MARKET_OUTPUT"], None, {"state": 42}, {"state": ""}, {})):
        root = tmp_path / f"case-{index}"
        run = _one(_root(root, outcome=bad))
        assert run.status == "COMPLETE", bad
        assert run.status_text == "All 8 steps exited normally (data quality is checked separately)", bad
