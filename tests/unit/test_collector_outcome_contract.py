"""The collector's run record after T-024: the two readers in this repository must keep working unchanged.

T-024 adds an ``outcome`` object to ``runs/<stamp>/run.json`` and to each step a boolean ``optional``. It removes
nothing: every step keeps its real ``exit_code``, and the ``public-document-sample`` step keeps its name. These tests
read records of the shapes the repaired launcher writes and check that

* ``egxlab.api.status.collector_runs`` still derives PARTIAL from the failed step and still shows it,
* an aborted run is still "not recorded as finished" rather than "COMPLETE",
* ``egxlab.market.build._document_component`` still finds the documents step and still reports what it collected.

Records are written the way the installed launcher writes them: ``Set-Content -Encoding utf8`` under Windows PowerShell
5.1 produces **UTF-8 with a BOM**. That matters, and one test below records it: ``_document_component`` reads the record
as plain ``utf-8``, so the step's exit code has always read as ``None`` there. The repair does not change that, in
either direction; the component's state comes from what the step collected, which is unaffected.

The companion harness (``outputs/tasks/T-024/tests``) is what proves the launcher writes these shapes; this file proves
the readers accept them.
"""
from __future__ import annotations

import json
from pathlib import Path

from egxlab.api import status as status_api
from egxlab.market import build as market_build

STAMP = "20261029T173004969Z"
ALL_STEPS = ["egx-market-observation", "egx-history-refresh", "yahoo-history", "egx-history",
             "public-document-sample", "status", "collection-report", "market-pipeline"]


def _record(*, documents_exit: int, outcome: dict | None, finished: str | None = "2026-10-29T17:34:46Z",
            names: list[str] | None = None) -> dict:
    records = []
    for name in (ALL_STEPS if names is None else names):
        code = documents_exit if name == "public-document-sample" else 0
        entry = {"step": name, "exit_code": code, "timed_out": False,
                 "stdout": f"runs/{STAMP}/{name}.stdout.txt", "stderr": f"runs/{STAMP}/{name}.stderr.txt"}
        if outcome is not None:
            entry["optional"] = name == "public-document-sample"
        records.append(entry)
    record = {"started_stamp_utc": STAMP, "finished_at_utc": finished, "steps": records,
              "admission": "RESEARCH_ONLY", "production_eligible": False,
              "note": "Process completion is separate from per-stock quality and source availability."}
    if outcome is not None:
        record["outcome"] = outcome
    return record


def _root(tmp_path: Path, record: dict, *, documents_stdout: str | None = None, bom: bool = True) -> Path:
    run = tmp_path / "runs" / STAMP
    run.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps(record, indent=2), encoding="utf-8-sig" if bom else "utf-8")
    if documents_stdout is not None:
        # The step log is written by the child process itself, so it never carries a BOM.
        (run / "public-document-sample.stdout.txt").write_text(documents_stdout, encoding="utf-8")
        (run / "public-document-sample.stderr.txt").write_text("", encoding="utf-8")
    return tmp_path


DOCUMENTS_STDOUT = json.dumps({
    "egx_headline_count": 4,
    "reports": [],
    "errors": [{"source": "CIB_INDEX", "error": "SourceRejected: Returned an access-rejected page"}],
    "finished_at_utc": "2026-10-29T17:31:04Z",
})

DEGRADED_OUTCOME = {
    "state": "DEGRADED_OPTIONAL_SOURCE", "exit_code": 2,
    "failed_steps": ["public-document-sample"], "optional_failed_steps": ["public-document-sample"],
    "optional_steps": ["public-document-sample"],
    "market_pipeline": {"state": "OK", "exit_code": 0, "published": True, "source": "printed run record"},
    "degradations": [{"kind": "optional_source_failed", "step": "public-document-sample", "exit_code": 1,
                      "timed_out": False, "detail": "an optional source failed"}],
    "reasons": ["optional step public-document-sample exited 1"], "error": None,
}

ABORTED_OUTCOME = {
    "state": "ERROR", "exit_code": 4, "failed_steps": [], "optional_failed_steps": [],
    "optional_steps": ["public-document-sample"], "market_pipeline": None, "degradations": [],
    "reasons": ["the launcher failed: the child could not be started"],
    "error": "the child could not be started",
}


def test_collector_runs_still_reports_partial_from_the_failed_documents_step(tmp_path):
    root = _root(tmp_path, _record(documents_exit=1, outcome=DEGRADED_OUTCOME), documents_stdout=DOCUMENTS_STDOUT)
    runs = status_api.collector_runs(root)
    assert len(runs) == 1
    run = runs[0]
    assert run.status == "PARTIAL", run.status_text
    assert "public-document-sample" in run.status_text
    assert len(run.steps) == 8
    documents = [s for s in run.steps if s.step == "public-document-sample"]
    assert documents and documents[0].exit_code == 1


def test_collector_runs_reads_a_record_written_before_the_repair(tmp_path):
    """A run recorded before T-024 has no outcome object; nothing in the reader may depend on it."""
    root = _root(tmp_path, _record(documents_exit=1, outcome=None), documents_stdout=DOCUMENTS_STDOUT)
    run = status_api.collector_runs(root)[0]
    assert run.status == "PARTIAL"
    assert [s.step for s in run.steps if s.exit_code != 0] == ["public-document-sample"]


def test_an_aborted_run_is_not_reported_as_complete(tmp_path):
    """The launcher records an abort with no finish time on purpose: six clean steps are not a complete run."""
    names = ALL_STEPS[:6]
    root = _root(tmp_path, _record(documents_exit=0, outcome=ABORTED_OUTCOME, finished=None, names=names))
    run = status_api.collector_runs(root)[0]
    assert run.status == "RUNNING_OR_INTERRUPTED"
    assert run.steps and all(s.exit_code == 0 for s in run.steps)


def test_an_aborted_run_keeps_the_documents_attempt_readable(tmp_path):
    """An abort after the documents step must not hide what that step collected or failed on."""
    names = ALL_STEPS[:6]
    root = _root(tmp_path, _record(documents_exit=1, outcome=ABORTED_OUTCOME, finished=None, names=names),
                 documents_stdout=DOCUMENTS_STDOUT)
    component = market_build._document_component(root)
    assert component["state"] == "PARTIAL"
    assert component["latest_success"]["headlines"] == 4


def test_document_component_under_the_installed_encoding(tmp_path):
    """As installed, the record has a BOM and ``_document_component`` reads plain UTF-8, so the exit code reads as None.

    That gap is older than this task and lives in the reader, not in the collector: the step record below does carry
    ``exit_code: 1``. It is asserted rather than papered over, so nobody mistakes it for something the repair caused or
    fixed. The component's state still reflects the blocked source, which is what the snapshot shows.
    """
    root = _root(tmp_path, _record(documents_exit=1, outcome=DEGRADED_OUTCOME), documents_stdout=DOCUMENTS_STDOUT)
    component = market_build._document_component(root)
    assert component["latest_attempt"]["exit_code"] is None
    assert component["latest_attempt"]["status"] == "partially collected"
    assert component["state"] == "PARTIAL"
    assert component["latest_success"]["headlines"] == 4


def test_document_component_reads_the_step_exit_code_without_the_bom(tmp_path):
    """The step record itself is intact: with the BOM out of the way the reader finds the exit code."""
    root = _root(tmp_path, _record(documents_exit=1, outcome=DEGRADED_OUTCOME), documents_stdout=DOCUMENTS_STDOUT, bom=False)
    component = market_build._document_component(root)
    assert component["latest_attempt"]["exit_code"] == 1
    assert component["state"] == "PARTIAL"


def test_document_component_reads_a_record_written_before_the_repair(tmp_path):
    root = _root(tmp_path, _record(documents_exit=1, outcome=None), documents_stdout=DOCUMENTS_STDOUT)
    component = market_build._document_component(root)
    assert component["state"] == "PARTIAL"


def test_outcome_is_additive_and_does_not_change_the_step_contract():
    """The fields the readers use must be present and unchanged in both shapes."""
    for outcome in (None, DEGRADED_OUTCOME):
        record = _record(documents_exit=1, outcome=outcome)
        for step in record["steps"]:
            assert set(step) >= {"step", "exit_code", "timed_out", "stdout", "stderr"}
        assert set(record) >= {"started_stamp_utc", "finished_at_utc", "steps", "admission",
                               "production_eligible", "note"}
