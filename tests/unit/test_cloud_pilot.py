"""The one-live/one-offline pilot contract and its bounded restore (T-094).

A PARTIAL result is not a blank cheque. These tests make the gate fail for each of the ways it could otherwise accept the
wrong failure: a failed EGX capture, a missing publication, an out-of-scope component, a relabelled exit code, a mutable
image, or a second execution that restored a different database generation or hash.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from egxlab.ops.cloudjob import pilot, state as S
from egxlab.ops.cloudjob.store import LocalDirStore, sha256_file

DIGEST = "sha256:" + "a" * 64
SHA = "b" * 64
REPO = Path(__file__).resolve().parents[2]


def live_record() -> dict:
    return {
        "kind": "live-collection", "run_id": "live-1", "image_digest": DIGEST,
        "steps": [{"step": "egx-market-observation", "exit_code": 0, "timed_out": False}],
        "source_refusals": [],
        "snapshot_file": "/state/market/market_snapshot_latest.json",
        "backup": {"db_object": "state/db/manifest-live-1.sqlite", "db_generation": 7, "db_sha256": SHA},
        "outcome": {
            "state": "DEGRADED_MARKET_OUTPUT", "exit_code": 3,
            "market_pipeline": {
                "state": "PARTIAL", "published": True, "publishable": True,
                "component_states": {"egx_whole_market": "OK", "egx_price_history": "OK", "mubasher": "UNAVAILABLE"},
                "failed_components": [], "unavailable_components": ["mubasher"], "degraded_components": ["mubasher"],
            },
        },
    }


def offline_record() -> dict:
    return {
        "kind": "offline-restore", "run_id": "offline-1", "image_digest": DIGEST,
        "source_requests": [], "steps": [], "archive_preserved": True,
        "expected": {"run_id": "live-1", "db_object": "state/db/manifest-live-1.sqlite",
                     "db_generation": 7, "db_sha256": SHA},
        "restore": {"db_object": "state/db/manifest-live-1.sqlite", "db_generation": 7, "db_sha256": SHA,
                    "local_db_sha256": SHA, "profile": "bounded", "limit_bytes": 100000,
                    "downloaded_bytes": 12000, "skipped_raw_objects": 2, "skipped_raw_bytes": 64},
        "outcome": {"state": "HEALTHY", "exit_code": 0},
    }


def test_expected_partial_is_accepted_only_with_the_scoped_conditions():
    assert pilot.expected_partial_acceptance(live_record(), image_digest=DIGEST)["accepted"] is True

    cases = {
        "required_egx_capture_succeeded": lambda r: r["steps"][0].update(exit_code=1),
        "no_capture_source_refusal": lambda r: r["source_refusals"].append(
            {"step": "egx-market-observation", "http_status": 429}),
        "build_state_is_expected_partial": lambda r: r["outcome"]["market_pipeline"].update(state="OK"),
        "snapshot_published": lambda r: r["outcome"]["market_pipeline"].update(published=False),
        "state_published_for_the_next_execution": lambda r: r["backup"].update(db_generation=None),
        "missing_components_in_plan_scope": lambda r: r["outcome"]["market_pipeline"]["component_states"].update(
            egx_documents="BLOCKED"),
        "collector_exit_code_preserved": lambda r: r["outcome"].update(exit_code=0),
        "image_digest_bound": lambda r: r.update(image_digest=DIGEST[:-1] + "b"),
    }
    for name, damage in cases.items():
        record = copy.deepcopy(live_record())
        damage(record)
        verdict = pilot.expected_partial_acceptance(record, image_digest=DIGEST)
        assert verdict["accepted"] is False, name
        assert name in verdict["failed_checks"], (name, verdict["failed_checks"])


def test_offline_restore_must_match_generation_hash_and_image():
    assert pilot.offline_restore_acceptance(offline_record(), image_digest=DIGEST)["accepted"] is True

    cases = {
        "restored_db_generation": lambda r: r["restore"].update(db_generation=8),
        "restored_db_sha256": lambda r: r["restore"].update(local_db_sha256="c" * 64),
        "restored_db_object": lambda r: r["restore"].update(db_object="state/db/manifest-other.sqlite"),
        "no_source_requests": lambda r: r.update(source_requests=[{"source": "egx"}]),
        "restore_profile_bounded": lambda r: r["restore"].update(profile="full"),
        "restore_within_byte_bound": lambda r: r["restore"].update(downloaded_bytes=100001),
        "raw_archive_preserved": lambda r: r.update(archive_preserved=False),
        "raw_archive_left_in_bucket": lambda r: r["restore"].update(skipped_raw_objects=0, skipped_raw_bytes=0),
    }
    for name, damage in cases.items():
        record = copy.deepcopy(offline_record())
        damage(record)
        verdict = pilot.offline_restore_acceptance(record, image_digest=DIGEST)
        assert verdict["accepted"] is False, name
        assert name in verdict["failed_checks"], (name, verdict["failed_checks"])


def make_db(path: Path) -> Path:
    spec = importlib.util.spec_from_file_location("pilot_collect", REPO / "cloud" / "collector" / "collect.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    try:
        connection.executescript(module.SCHEMA)
        connection.execute("INSERT INTO securities(isin,symbol,mapping_json,mapping_sha256) VALUES (?,?,?,?)",
                           ("EGS1", "AAA.CA", "{}", "0" * 64))
        connection.commit()
    finally:
        connection.close()
    return path


def write(store: LocalDirStore, source: Path, name: str):
    return store.put(source, name, if_generation_match=0).generation


def test_bounded_restore_keeps_the_raw_archive_remote_and_reports_the_db_generation(tmp_path):
    store = LocalDirStore(tmp_path / "bucket")
    db = write(store, make_db(tmp_path / "source.sqlite"), f"{S.DB_PREFIX}/manifest-live-1.sqlite")
    store.write_json(S.LAST_GOOD, {"object": f"{S.DB_PREFIX}/manifest-live-1.sqlite", "generation": db,
                                   "sha256": sha256_file(tmp_path / "source.sqlite")})

    payload = tmp_path / "payload.bin"
    payload.write_bytes(b"x" * 16)
    write(store, payload, f"{S.TREE_PREFIX}/raw/aa/blob.bin")
    # Sixty-two small captures exercise the 60-folder window without making the fixture slow.
    for index in range(62):
        write(store, payload, f"{S.TREE_PREFIX}/captures/20261101T{index:06d}Z/provenance.json")
    write(store, payload, f"{S.TREE_PREFIX}/manifest.json")
    write(store, payload, f"{S.TREE_PREFIX}/mapping/map.csv")
    write(store, payload, f"{S.TREE_PREFIX}/documents/raw/doc.html")
    write(store, payload, f"{S.TREE_PREFIX}/runs/live-1/run.json")
    write(store, payload, f"{S.MARKET_PREFIX}/index.json")

    report = S.restore(store, collector_root=tmp_path / "local" / "data", market_home=tmp_path / "local" / "market",
                       max_download_bytes=100000, profile=S.BOUNDED_RESTORE)
    assert report.profile == "bounded"
    assert report.db_generation == db
    assert report.capture_window == 60
    assert report.limit_bytes == 100000
    assert 0 < report.downloaded_bytes <= report.limit_bytes
    assert report.skipped_objects >= 3 and report.skipped_bytes > 0
    assert report.skipped_raw_objects == 1 and report.skipped_raw_bytes == 16

    local = tmp_path / "local" / "data"
    assert (local / S.DB_NAME).is_file()
    assert (local / "captures" / "20261101T000061Z" / "provenance.json").is_file()
    assert not (local / "captures" / "20261101T000000Z" / "provenance.json").exists()
    assert not (local / "raw" / "aa" / "blob.bin").exists()
    assert (tmp_path / "local" / "market" / "index.json").is_file()

    # Bounding is not deletion: every skipped object is still in the private bucket.
    names = {o.name for o in store.list("state/tree/")}
    assert f"{S.TREE_PREFIX}/raw/aa/blob.bin" in names
    assert f"{S.TREE_PREFIX}/captures/20261101T000000Z/provenance.json" in names


def test_the_evidence_helper_binds_both_records_to_one_digest(tmp_path):
    executions = tmp_path / "executions.tsv"
    # Newest first, as gcloud returns it: the offline restore ran last and is therefore first here. The helper must
    # match by the execution name inside each record, not by list position.
    executions.write_text("exec-offline\t1\t0\nexec-live\t0\t1\n", encoding="utf-8")
    live = live_record()
    live["execution_name"] = "exec-live"
    offline = offline_record()
    offline["execution_name"] = "exec-offline"
    live_path = tmp_path / "live.json"
    offline_path = tmp_path / "offline.json"
    live_path.write_text(json.dumps(live), encoding="utf-8")
    offline_path.write_text(json.dumps(offline), encoding="utf-8")

    def invoke() -> tuple[int, dict[str, str]]:
        result = subprocess.run(
            [sys.executable, str(REPO / "cloud" / "deploy" / "pilot-evidence.py"),
             f"--executions={executions}", f"--live-file={live_path}", f"--offline-file={offline_path}",
             f"--image-digest={DIGEST}",
             "--image=europe-west1-docker.pkg.dev/p/r/j@" + DIGEST,
             "--job=j", "--region=europe-west1", "--bucket=b"],
            cwd=REPO, capture_output=True, text=True)
        return result.returncode, dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)

    code, fields = invoke()
    assert code == 0, fields
    assert fields["verdict"] == "PASS"
    assert fields["image_digest"] == DIGEST
    assert fields["live_execution"] == "exec-live" and fields["offline_execution"] == "exec-offline"
    assert fields["restored_db_generation_match"] == "yes"
    assert fields["restored_db_sha256_match"] == "yes"
    assert fields["restore_profile"] == "bounded"
    assert fields["raw_archive_skipped"] == "yes"

    offline["restore"]["db_generation"] = 8
    offline_path.write_text(json.dumps(offline), encoding="utf-8")
    code, fields = invoke()
    assert code != 0
    assert fields["verdict"] == "FAIL"
    assert fields["restored_db_generation_match"] == "no"
