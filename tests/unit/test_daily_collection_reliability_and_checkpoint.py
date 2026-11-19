"""Daily collection reliability, run->snapshot->status tracing, and failed-day checkpoints (T-090)."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from egxlab import pipeline
from egxlab.api import status as status_api
from egxlab.api.service import ReadService
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ops import backup, demo

STEPS_ORDER = [
    "egx-market-observation",
    "egx-history-refresh",
    "yahoo-history",
    "egx-history",
    "public-document-sample",
    "status",
    "collection-report",
    "market-pipeline",
]


def _write_collector_run(
    collector_root: Path,
    stamp: str,
    *,
    finished_at: str,
    failed_codes: dict[str, int],
    stderr_by_step: dict[str, str] | None = None,
    outcome_state: str,
    pipeline_verdict: dict,
    reasons: list[str],
    market_stdout: dict | None = None,
) -> Path:
    rdir = collector_root / "runs" / stamp
    rdir.mkdir(parents=True, exist_ok=True)
    stderr_by_step = stderr_by_step or {}
    steps = []
    for name in STEPS_ORDER:
        stdout_p = rdir / f"{name}.stdout.txt"
        stderr_p = rdir / f"{name}.stderr.txt"
        if name == "market-pipeline" and market_stdout is not None:
            stdout_p.write_text(json.dumps(market_stdout, indent=2), encoding="utf-8")
        elif not stdout_p.exists():
            stdout_p.write_text("", encoding="utf-8")
        stderr_p.write_text(stderr_by_step.get(name, ""), encoding="utf-8")
        steps.append({
            "step": name,
            "exit_code": failed_codes.get(name, 0),
            "timed_out": False,
            "stdout": str(stdout_p),
            "stderr": str(stderr_p),
            "optional": name == "public-document-sample",
        })
    record = {
        "started_stamp_utc": stamp,
        "finished_at_utc": finished_at,
        "steps": steps,
        "outcome": {
            "state": outcome_state,
            "exit_code": 1 if outcome_state == "CRITICAL" else 3,
            "failed_steps": list(failed_codes.keys()),
            "optional_failed_steps": [s for s in failed_codes if s == "public-document-sample"],
            "optional_steps": ["public-document-sample"],
            "market_pipeline": pipeline_verdict,
            "degradations": [],
            "reasons": reasons,
            "error": None,
        },
        "admission": "RESEARCH_ONLY",
        "production_eligible": False,
        "note": "Process completion is separate from per-stock quality and source availability.",
    }
    (rdir / "run.json").write_text(json.dumps(record, indent=2), encoding="utf-8-sig")
    return rdir


def test_critical_run_with_partial_published_pipeline_surfaces_both_step_and_pipeline_trace(tmp_path):
    """Models 20261114T173003957Z: required step exit 1 (Circular reference) + market-pipeline PARTIAL published=True."""
    collector = tmp_path / "collector_data"
    market_home = tmp_path / "market_home"
    market_home.mkdir()
    snap = market_home / "market_snapshot_20261114T173454Z.json"
    snap.write_text(json.dumps({"snapshot_id": "20261114T173454Z", "stocks": []}), encoding="utf-8")

    # Older degraded run (2026-11-13)
    _write_collector_run(
        collector,
        "20261113T173003718Z",
        finished_at="2026-11-13T17:32:54Z",
        failed_codes={"public-document-sample": 1},
        stderr_by_step={"public-document-sample": "403 Forbidden"},
        outcome_state="DEGRADED_MARKET_OUTPUT",
        pipeline_verdict={"state": "PARTIAL", "exit_code": 2, "published": True, "source": "printed run record"},
        reasons=["optional step public-document-sample exited 1"],
        market_stdout={
            "snapshot_file": str(market_home / "market_snapshot_20261113T173210Z.json"),
            "outcome": {"state": "PARTIAL", "exit_code": 2, "published": True},
            "steps": [{"step": "mubasher-collect", "exit_code": 2}, {"step": "market-build", "exit_code": 0}],
        },
    )

    # Latest critical run (2026-11-14)
    _write_collector_run(
        collector,
        "20261114T173003957Z",
        finished_at="2026-11-14T17:36:11Z",
        failed_codes={"egx-market-observation": 1, "public-document-sample": 1},
        stderr_by_step={
            "egx-market-observation": '{"error": "ValueError: Circular reference detected", "admission": "RESEARCH_ONLY"}',
        },
        outcome_state="CRITICAL",
        pipeline_verdict={"state": "PARTIAL", "exit_code": 2, "published": True, "source": "printed run record"},
        reasons=[
            "required step egx-market-observation exited 1",
            "optional step public-document-sample exited 1",
            "the market pipeline published a PARTIAL snapshot (its own exit code 2)",
        ],
        market_stdout={
            "started_stamp_utc": "20261114T173429808Z",
            "snapshot_file": str(snap),
            "mubasher_capture_note": "newest capture on disk, 96 h old; this run did not export a new one",
            "outcome": {"state": "PARTIAL", "exit_code": 2, "published": True},
            "steps": [
                {"step": "mubasher-collect", "exit_code": 2, "timed_out": False},
                {"step": "market-build", "exit_code": 0, "timed_out": False},
            ],
        },
    )

    # Stage matching interrupted capture produced after Circular reference crash in collect.py
    cap_dir = collector / "captures" / "20261114T173006392499Z_735"
    cap_dir.mkdir(parents=True)
    (cap_dir / "interruption.json").write_text(
        json.dumps(
            {
                "attempt_id": 735,
                "task_id": 4323,
                "capture": str(cap_dir),
                "started_at_utc": "2026-11-14T17:30:06.392499+00:00",
                "finished_at_utc": "2026-11-14T17:30:19.429357+00:00",
                "error": "Previous collector interrupted",
                "requests": [
                    {
                        "id": 847,
                        "source_url": "https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50",
                        "started_at_utc": "2026-11-14T17:30:06.397089+00:00",
                        "cairo_day": "2026-11-14",
                        "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
                        "raw_sha256": None,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    runs = status_api.collector_runs(collector, limit=6)
    assert len(runs) == 2
    latest = runs[0]
    assert latest.stamp == "20261114T173003957Z"
    assert latest.status == "PARTIAL"
    assert "egx-market-observation" in latest.status_text
    assert "PARTIAL" in latest.status_text and "published the snapshot" in latest.status_text

    traces = status_api.trace_collector_runs(collector, market_home=market_home, limit=6)
    assert [t["stamp"] for t in traces] == ["20261114T173003957Z", "20261113T173003718Z"]
    t_latest = traces[0]
    assert t_latest["outcome_state"] == "CRITICAL"
    obs_fail = next(s for s in t_latest["failed_steps"] if s["step"] == "egx-market-observation")
    assert obs_fail["optional"] is False
    assert "Circular reference detected" in obs_fail["stderr_tail"]
    assert t_latest["interrupted_captures"] == [
        {
            "capture": "20261114T173006392499Z_735",
            "attempt_id": 735,
            "task_id": 4323,
            "started_at_utc": "2026-11-14T17:30:06.392499+00:00",
            "finished_at_utc": "2026-11-14T17:30:19.429357+00:00",
            "error": "Previous collector interrupted",
            "request_errors": ["URLError: <urlopen error [Errno 11001] getaddrinfo failed>"],
            "source_urls": ["https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50"],
        }
    ]
    assert traces[1]["interrupted_captures"] == []
    assert t_latest["market_pipeline"]["snapshot_file"] == str(snap)
    assert t_latest["market_pipeline"]["snapshot_exists"] is True
    assert "96 h old" in (t_latest["market_pipeline"]["mubasher_capture_note"] or "")
    assert t_latest["market_pipeline"]["substeps"][0]["step"] == "mubasher-collect"
    assert t_latest["market_pipeline"]["substeps"][0]["exit_code"] == 2
    assert traces[1]["market_pipeline"]["snapshot_exists"] is False

    home = tmp_path / "app_home"
    home.mkdir()
    st = load_settings(None, home=home, mode="real")
    summary = status_api.source_outage_and_staleness_summary(
        ReadService(st),
        collector_root=collector,
        market_home=market_home,
        now=datetime(2026, 11, 15, 8, 0, tzinfo=timezone.utc),
    )
    assert summary["latest_collector_run_trace"]["stamp"] == "20261114T173003957Z"
    assert len(summary["recent_collector_run_traces"]) == 2
    assert summary["overall_state"] in ("OUTAGE", "PARTIAL")
    assert not st.db_path.exists()


def test_create_failed_day_checkpoint_and_run_daily_hook_isolate_and_never_mask(tmp_path, monkeypatch):
    st = load_settings(home=tmp_path / "home", mode="demo")
    s = demo.build(st, fresh=True)
    cp_root = tmp_path / "failed_checkpoints"
    try:
        # 1. Direct helper creates a verified backup + sibling failure JSON + optional checkpoint log
        cp_log = tmp_path / "checkpoints.jsonl"
        res = backup.create_failed_day_checkpoint(
            st.home,
            st.db_path.name,
            cp_root,
            run_id="run_test_001",
            error=RuntimeError("boom-step"),
            as_of=date(2026, 11, 14),
            checkpoint_log=cp_log,
        )
        bk_dir = Path(res["backup_dir"])
        assert bk_dir.exists()
        assert res["manifest_ok"] is True
        assert res["problems"] == []
        assert backup.verify(bk_dir) == []
        meta_path = Path(res["failure_context_path"])
        assert meta_path.exists()
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert meta["run_id"] == "run_test_001"
        assert meta["error_type"] == "RuntimeError"
        assert "boom-step" in meta["error_message"]
        assert cp_log.exists()

        # 2. Pipeline failure triggers failed_day_backup_dir cleanly and still re-raises original exception
        real_assess = pipeline.assess_security

        def explode(**kw):
            raise RuntimeError("synthetic mid-pipeline boom")

        monkeypatch.setattr(pipeline, "assess_security", explode)
        with pytest.raises(RuntimeError, match="synthetic mid-pipeline boom") as exc_info:
            pipeline.run_daily(s, st, failed_day_backup_dir=cp_root)
        monkeypatch.setattr(pipeline, "assess_security", real_assess)

        state = exc_info.value.egx_run_state  # type: ignore[attr-defined]
        assert state["outcome"] == "recorded_failed"
        bk_info = state["failed_day_backup"]
        assert bk_info["ok"] is True
        assert bk_info["manifest_ok"] is True
        assert backup.verify(Path(bk_info["backup_dir"])) == []

        # 3. Unusable backup target (a regular file instead of directory) must NEVER mask the pipeline exception
        bad_dest = tmp_path / "not_a_dir"
        bad_dest.write_text("file-blocks-mkdir", encoding="utf-8")
        monkeypatch.setattr(pipeline, "assess_security", explode)
        with pytest.raises(RuntimeError, match="synthetic mid-pipeline boom") as exc_info2:
            pipeline.run_daily(s, st, force_new_run=True, failed_day_backup_dir=bad_dest)
        monkeypatch.setattr(pipeline, "assess_security", real_assess)

        state2 = exc_info2.value.egx_run_state  # type: ignore[attr-defined]
        assert state2["failed_day_backup"]["ok"] is False
        assert state2["failed_day_backup"]["error"]
    finally:
        s.close()


def test_collector_snapshot_fetch_failure_circular_reference_reproduction_and_fix(tmp_path):
    """Offline reproduction of the ``egx_collection_v1/collect.py`` snapshot FetchFailure crash:
    appending ``exc.metadata`` into ``requests`` and then assigning ``exc.metadata["requests"] = requests``
    creates a cycle so ``json.dumps(..., allow_nan=False)`` raises ``ValueError: Circular reference detected``.
    Copying ``exc.metadata`` without ``"requests"`` breaks the cycle on both Page 1 and Page 2 failures."""

    class _FetchFailure(Exception):
        def __init__(self, metadata: dict) -> None:
            self.metadata = metadata
            super().__init__(metadata.get("error", "Fetch failed"))

    def _run_snapshot_error_flow(*, buggy: bool, prior_pages: int) -> dict:
        requests: list[dict] = [
            {
                "id": 846,
                "source_url": "https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50",
                "http_status": 200,
                "raw_sha256": "a" * 64,
            }
            for _ in range(prior_pages)
        ]
        fail_meta = {
            "id": 847,
            "attempt_id": 735,
            "source": "egx",
            "source_url": f"https://beta.egx.com.eg/api/bff/egx/market-watch?Page={prior_pages + 1}&PageSize=50",
            "started_at_utc": "2026-11-14T17:30:06.397089+00:00",
            "utc_day": "2026-11-14",
            "cairo_day": "2026-11-14",
            "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
            "raw_sha256": None,
        }
        provenance: dict = {"source": "egx", "kind": "snapshot", "day_key": "2026-11-14"}
        try:
            try:
                raise _FetchFailure(fail_meta)
            except _FetchFailure as exc:
                if buggy:
                    requests.append(exc.metadata)
                else:
                    requests.append({k: v for k, v in exc.metadata.items() if k != "requests"})
                exc.metadata["requests"] = requests
                raise
        except _FetchFailure as exc:
            provenance.update(exc.metadata)
            provenance["error"] = exc.metadata.get("error", "Fetch failed")
        return provenance

    # 1. Exact bug reproduces ValueError: Circular reference detected (and prevents provenance.json write)
    broken = _run_snapshot_error_flow(buggy=True, prior_pages=0)
    with pytest.raises(ValueError, match="Circular reference detected"):
        json.dumps(broken, ensure_ascii=False, indent=2, allow_nan=False)

    # 2. Candidate fix serializes cleanly on both Page 1 (0 prior pages) and Page 2 (1 prior page)
    for prior in (0, 1):
        fixed = _run_snapshot_error_flow(buggy=False, prior_pages=prior)
        prov_path = tmp_path / f"provenance_prior_{prior}.json"
        prov_path.write_text(
            json.dumps(fixed, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        parsed = json.loads(prov_path.read_text(encoding="utf-8"))
        assert parsed["kind"] == "snapshot"
        assert parsed["error"] == "URLError: <urlopen error [Errno 11001] getaddrinfo failed>"
        assert len(parsed["requests"]) == prior + 1
        assert "requests" not in parsed["requests"][-1]


def test_trace_collector_runs_surfaces_failed_snapshot_provenance_even_when_step_exits_zero(tmp_path):
    """Post-patch collector writes valid snapshot provenance.json with 'error' instead of crashing
    with ValueError/interruption.json and exits 0 from egx-market-observation.
    trace_collector_runs must surface failed_snapshot_captures + note without mutating interrupted_captures."""
    collector = tmp_path / "collector_root"
    runs_dir = collector / "runs"
    cap_dir = collector / "captures" / "20261118T173004766351Z_807"
    run_dir = runs_dir / "20261118T173002994Z"
    cap_dir.mkdir(parents=True)
    run_dir.mkdir(parents=True)

    (cap_dir / "provenance.json").write_text(
        json.dumps(
            {
                "source": "egx",
                "kind": "snapshot",
                "day_key": "2026-11-18",
                "fetched_at_utc": "2026-11-18T17:30:04.768655+00:00",
                "finished_at_utc": "2026-11-18T17:30:15.925260+00:00",
                "task_id": 5664,
                "attempt_id": 807,
                "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
                "requests": [
                    {
                        "call_id": 923,
                        "url": "https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50&SortBy=name&SortDescending=false",
                        "fetched_at_utc": "2026-11-18T17:30:04.768655+00:00",
                        "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (cap_dir.parent / "20261118T173005999999Z_808").mkdir()
    (cap_dir.parent / "20261118T173005999999Z_808" / "provenance.json").write_text(
        json.dumps(
            {
                "source": "egx",
                "kind": "history",
                "day_key": "2026-11-18",
                "fetched_at_utc": "2026-11-18T17:30:06+00:00",
                "error": "ignored non-snapshot error",
                "requests": [],
            }
        ),
        encoding="utf-8",
    )

    (run_dir / "run.json").write_text(
        json.dumps(
            {
                "started_stamp_utc": "20261118T173002994Z",
                "started_at_utc": "2026-11-18T17:30:02.994000+00:00",
                "finished_at_utc": "2026-11-18T17:33:47.991853+00:00",
                "steps": [
                    {"step": "egx-market-observation", "exit_code": 0, "timed_out": False, "optional": False},
                    {"step": "market-pipeline", "exit_code": 0, "timed_out": False, "optional": False},
                ],
                "outcome": {
                    "state": "DEGRADED_MARKET_OUTPUT",
                    "exit_code": 3,
                    "reasons": ["the market pipeline published a PARTIAL snapshot (its own exit code 2)"],
                },
                "admission": "RESEARCH_ONLY",
                "production_eligible": False,
            }
        ),
        encoding="utf-8",
    )

    traces = status_api.trace_collector_runs(collector, limit=6)
    assert len(traces) == 1
    t = traces[0]
    assert t["interrupted_captures"] == []
    assert t["failed_snapshot_captures"] == [
        {
            "capture": "20261118T173004766351Z_807",
            "attempt_id": 807,
            "task_id": 5664,
            "started_at_utc": "2026-11-18T17:30:04.768655+00:00",
            "finished_at_utc": "2026-11-18T17:30:15.925260+00:00",
            "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
            "request_errors": ["URLError: <urlopen error [Errno 11001] getaddrinfo failed>"],
            "source_urls": [
                "https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50&SortBy=name&SortDescending=false"
            ],
        }
    ]
    assert t["snapshot_capture_error_note"]
    assert "getaddrinfo failed" in t["snapshot_capture_error_note"]

    # Successful snapshot provenance (error: null) must NOT trigger failed_snapshot_captures,
    # and unreadable run.json must still preserve the consistent empty schema.
    ok_cap = collector / "captures" / "20261116T173007344090Z_783"
    ok_run = runs_dir / "20261116T173005102Z"
    bad_run = runs_dir / "20261115T000000000Z"
    ok_cap.mkdir(parents=True)
    ok_run.mkdir(parents=True)
    bad_run.mkdir(parents=True)
    (ok_cap / "provenance.json").write_text(
        json.dumps(
            {
                "source": "egx",
                "kind": "snapshot",
                "fetched_at_utc": "2026-11-16T17:30:07.349218+00:00",
                "finished_at_utc": "2026-11-16T17:30:16.099900+00:00",
                "task_id": 5217,
                "attempt_id": 783,
                "error": None,
                "requests": [],
            }
        ),
        encoding="utf-8",
    )
    (ok_run / "run.json").write_text(
        json.dumps(
            {
                "started_stamp_utc": "20261116T173005102Z",
                "started_at_utc": "2026-11-16T17:30:05.102000+00:00",
                "finished_at_utc": "2026-11-16T17:34:08.218690+00:00",
                "steps": [{"step": "egx-market-observation", "exit_code": 0, "timed_out": False, "optional": False}],
                "outcome": {"state": "OK", "exit_code": 0, "reasons": []},
            }
        ),
        encoding="utf-8",
    )
    (bad_run / "run.json").write_text("{not-json", encoding="utf-8")

    traces2 = status_api.trace_collector_runs(collector, limit=6)
    by_stamp = {row["stamp"]: row for row in traces2}
    assert by_stamp["20261116T173005102Z"]["failed_snapshot_captures"] == []
    assert by_stamp["20261116T173005102Z"]["snapshot_capture_error_note"] is None
    assert by_stamp["20261115T000000000Z"]["readable"] is False
    assert by_stamp["20261115T000000000Z"]["failed_snapshot_captures"] == []
    assert by_stamp["20261115T000000000Z"]["snapshot_capture_error_note"] is None


