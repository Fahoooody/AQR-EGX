"""Two consecutive executions of the job, end to end, with no network and no cloud (T-094).

The collector and the application are stubbed here on purpose: what is under test is the orchestration the owner asked
for — the lease, the restore-before-open, the mapping bootstrap, the plan the state implies, the publish-after, and
the fact that the second execution starts from the first one's state. The collector's own behaviour is covered by
``test_cloudjob_collector.py`` against the real packaged copy.
"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pytest

from egxlab.ops.cloudjob import cli
from egxlab.ops.cloudjob import state as S

REPO = Path(__file__).resolve().parents[2]
COLLECTOR = REPO / "cloud" / "collector" / "collect.py"

STUB_COLLECT = '''"""A stub with the collector's command surface: plan, collect, status."""
import argparse, importlib.util, json, os, sqlite3, sys
from pathlib import Path

def schema():
    spec = importlib.util.spec_from_file_location("real_collect", r"{collector}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SCHEMA

parser = argparse.ArgumentParser()
parser.add_argument("--root", required=True)
sub = parser.add_subparsers(dest="command", required=True)
plan = sub.add_parser("plan"); plan.add_argument("--mapping")
collect = sub.add_parser("collect")
collect.add_argument("--source"); collect.add_argument("--limit", type=int); collect.add_argument("--daily", action="store_true")
collect.add_argument("--snapshot", action="store_true"); collect.add_argument("--snapshot-phase"); collect.add_argument("--refresh", action="store_true")
collect.add_argument("--symbols", nargs="+"); collect.add_argument("--interval", type=float); collect.add_argument("--daily-call-cap", type=int)
sub.add_parser("status")
args, _ = parser.parse_known_args()
root = Path(args.root); root.mkdir(parents=True, exist_ok=True)

if args.command == "plan":
    connection = sqlite3.connect(str(root / "manifest.sqlite"))
    connection.executescript(schema())
    for index in range(3):
        connection.execute("INSERT OR IGNORE INTO securities(isin,symbol,name,currency,mapping_json,mapping_sha256,active_current) VALUES (?,?,?,?,?,?,1)",
                           (f"EGS00000000{{index}}", f"SYM{{index}}.CA", f"Name {{index}}", "EGP", "{{}}", "0" * 64))
    connection.commit(); connection.close()
    (root / "manifest.json").write_text(json.dumps({{"current_securities": 3, "tasks": [
        {{"source": "egx", "kind": "backfill", "state": "pending", "tasks": 3}},
        {{"source": "yahoo", "kind": "backfill", "state": "pending", "tasks": 3}}]}}), encoding="utf-8")
    print(json.dumps({{"mapped_current_securities": 3, "admission": "RESEARCH_ONLY"}}))
elif args.command == "collect":
    print(json.dumps({{"attempted": 1, "source": args.source, "http_status": 200, "admission": "RESEARCH_ONLY"}}))
    if args.snapshot and os.environ.get("AQR_STUB_FAIL_SNAPSHOT"):
        print(json.dumps({{"error": "URLError: simulated source outage", "admission": "RESEARCH_ONLY"}}), file=sys.stderr)
        raise SystemExit(1)
else:
    print(json.dumps({{"current_securities": 3, "admission": "RESEARCH_ONLY"}}))
'''

STUB_DOCUMENTS = "import sys\nprint('{\"documents\": 1}')\n"
STUB_REPORT = "print('report written')\n"
STUB_APP_CLI = '''"""Stands in for `python -m egxlab.cli market build`."""
print("Market snapshot 2026-11-16T17:34:21+00:00 -> /state/market/market_snapshot_20261116T173421Z.json")
print("  outcome: COMPLETE (exit 0); published")
print("  securities 3 (3 equities, 0 other instruments)")
'''


@pytest.fixture()
def job(tmp_path):
    collector_dir = tmp_path / "collector"
    collector_dir.mkdir()
    (collector_dir / "collect.py").write_text(STUB_COLLECT.format(collector=COLLECTOR), encoding="utf-8")
    (collector_dir / "collect_documents.py").write_text(STUB_DOCUMENTS, encoding="utf-8")
    (collector_dir / "build_report.py").write_text(STUB_REPORT, encoding="utf-8")
    app = tmp_path / "app"
    (app / "egxlab").mkdir(parents=True)
    (app / "egxlab" / "__init__.py").write_text("", encoding="utf-8")
    (app / "egxlab" / "cli.py").write_text(STUB_APP_CLI, encoding="utf-8")
    mapping = tmp_path / "mapping.csv"
    mapping.write_text("isin,reuters,name\nEGS000000001,AAA.CA,Alpha\n", encoding="utf-8")
    bucket = tmp_path / "bucket"
    work = tmp_path / "work"
    return {"collector_dir": collector_dir, "app": app, "mapping": mapping, "bucket": bucket, "work": work,
            "tmp": tmp_path}


def env_for(job) -> dict:
    return {"AQR_STATE_DIR": str(job["bucket"]), "AQR_WORK_DIR": str(job["work"]),
            "AQR_COLLECTOR_DIR": str(job["collector_dir"]), "AQR_APP_ROOT": str(job["app"]),
            "AQR_MAPPING": str(job["mapping"]), "AQR_PYTHON": "python3", "AQR_SKIP_DOCUMENTS": "",
            "AQR_RESTORE_PROFILE": "bounded", "AQR_IMAGE_DIGEST": "sha256:" + "a" * 64}


def test_two_executions_keep_state_and_the_second_restores_the_first(monkeypatch, job):
    for key, value in env_for(job).items():
        monkeypatch.setenv(key, value)

    first = cli.main(["run", "--run-id", "run-1"])
    assert first == 0
    record = json.loads((job["work"] / "runs" / "run-1" / "run.json").read_text(encoding="utf-8"))
    assert record["outcome"]["state"] == "HEALTHY"
    assert record["restore"]["empty_state"] is True
    assert record["mapping_bootstrap"] == "collector-plan-bootstrap"
    assert record["backup"]["db_object"] == f"{S.DB_PREFIX}/manifest-run-1.sqlite"
    assert record["pending_backfills"] == {"yahoo": True, "egx": True}
    # The state was published and the lease was given back.
    store = cli.store_from_env({"AQR_STATE_DIR": str(job["bucket"])})
    assert store.stat(S.LEASE_NAME) is None
    assert (store.read_json(S.LAST_GOOD) or {})["run_id"] == "run-1"
    assert (store.read_json(S.LAST_HEALTHY) or {})["run_id"] == "run-1"
    # The run's own evidence travelled with the state.
    assert store.stat(f"{S.RUNS_PREFIX}/run-1/run.json") is not None
    assert store.stat(f"{S.RUNS_PREFIX}/run-1/egx-market-observation.stdout.txt") is not None

    second = cli.main(["run", "--run-id", "run-2"])
    assert second == 0
    again = json.loads((job["work"] / "runs" / "run-2" / "run.json").read_text(encoding="utf-8"))
    # The second execution started from the first one's database, and did not need to bootstrap the mapping again.
    assert again["restore"]["empty_state"] is False
    assert again["restore"]["db_object"] == f"{S.DB_PREFIX}/manifest-run-1.sqlite"
    assert again["restore"]["db_counts"]["securities"] == 3
    assert again["mapping_bootstrap"] == "existing state"
    assert not any(s["step"] == "collector-plan-bootstrap" for s in again["steps"])
    restored = job["work"] / "collector" / "data" / "manifest.sqlite"
    connection = sqlite3.connect(str(restored))
    try:
        assert connection.execute("SELECT count(*) FROM securities").fetchone()[0] == 3
    finally:
        connection.close()


def test_a_second_execution_is_refused_while_the_lease_is_held(monkeypatch, job):
    for key, value in env_for(job).items():
        monkeypatch.setenv(key, value)
    store = cli.store_from_env({"AQR_STATE_DIR": str(job["bucket"])})
    S.acquire_lease(store, holder="job/other", run_id="other-run")

    code = cli.main(["run", "--run-id", "run-blocked"])
    assert code == 4
    record = json.loads((job["work"] / "runs" / "run-blocked" / "run.json").read_text(encoding="utf-8"))
    assert record["outcome"]["state"] == "ERROR"
    assert "other-run" in record["outcome"]["error"]
    # It refused before touching the state: nothing was published by the refused execution.
    assert (store.read_json(S.LAST_GOOD) or {}).get("run_id") != "run-blocked"


def test_a_failed_step_is_visible_in_the_record_and_the_state_is_still_published(monkeypatch, job):
    for key, value in env_for(job).items():
        monkeypatch.setenv(key, value)
    # The whole-market observation fails the way a source outage would.
    monkeypatch.setenv("AQR_STUB_FAIL_SNAPSHOT", "1")

    code = cli.main(["run", "--run-id", "run-3"])
    assert code == 1
    record = json.loads((job["work"] / "runs" / "run-3" / "run.json").read_text(encoding="utf-8"))
    assert record["outcome"]["state"] == "CRITICAL"
    assert "egx-market-observation" in record["outcome"]["failed_steps"]
    # The failed run still published its state, and the pointer says which run produced it.
    assert record["backup"]["db_object"] == f"{S.DB_PREFIX}/manifest-run-3.sqlite"
    store = cli.store_from_env({"AQR_STATE_DIR": str(job["bucket"])})
    assert (store.read_json(S.LAST_GOOD) or {})["outcome_state"] == "CRITICAL"
    assert store.read_json(S.LAST_HEALTHY) is None      # a failed run never claims health
    # And the failure is readable from the durable state, not only from this machine's disk.
    published = store.read_json(f"{S.RUNS_PREFIX}/run-3/run.json")
    assert published["outcome"]["state"] == "CRITICAL"


def test_the_offline_execution_restores_the_database_published_by_the_first(monkeypatch, job):
    for key, value in env_for(job).items():
        monkeypatch.setenv(key, value)
    # Give the first run a raw archive to publish. The offline restore must skip it, not merely leave it alone.
    raw = job["work"] / "collector" / "data" / "raw" / "aa"
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "blob.bin").write_bytes(b"raw archive evidence")
    assert cli.main(["run", "--run-id", "run-live"]) == 0
    store = cli.store_from_env({"AQR_STATE_DIR": str(job["bucket"])})
    first = store.read_json(f"{S.RUNS_PREFIX}/run-live/run.json")
    assert first["kind"] == "live-collection"
    assert first["image_digest"] == os.environ["AQR_IMAGE_DIGEST"]

    code = cli.main(["offline-restore", "--expected-run-id", "run-live", "--run-id", "offline-1"])
    assert code == 0
    record = json.loads((job["work"] / "runs" / "offline-1" / "offline-restore.json").read_text(encoding="utf-8"))
    assert record["kind"] == "offline-restore"
    assert record["source_requests"] == []
    assert record["expected"]["db_object"] == first["backup"]["db_object"]
    assert record["expected"]["db_generation"] == first["backup"]["db_generation"]
    assert record["expected"]["db_sha256"] == first["backup"]["db_sha256"]
    assert record["restore"]["profile"] == "bounded"
    assert record["pilot_acceptance"]["accepted"] is True
    assert store.stat(f"{S.RUNS_PREFIX}/offline-1/offline-restore.json") is not None
