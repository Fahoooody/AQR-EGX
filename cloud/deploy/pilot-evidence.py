#!/usr/bin/env python3
"""Turn the two cloud read-backs into one small, checkable pilot evidence record.

This runs on the operator's machine, not in the container. `record-pilot.sh` does the `gcloud` reads and hands this
script the resulting files. The acceptance itself lives in `egxlab.ops.cloudjob.pilot`, so the offline verifier and the
real evidence writer cannot drift into two different definitions of PASS.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from egxlab.ops.cloudjob import pilot  # noqa: E402  (path set above so this works from a plain checkout)

DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def read_json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def read_executions(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split("\t")
        if len(parts) < 3 or not parts[0]:
            continue
        try:
            rows.append({"name": parts[0], "succeeded": int(parts[1]), "failed": int(parts[2])})
        except ValueError:
            continue
    return rows


def one(records: list[dict], kind: str, label: str) -> dict | None:
    matches = [r for r in records if r.get("kind") == kind]
    if len(matches) != 1:
        print(f"error: expected one {label} record, found {len(matches)}", file=sys.stderr)
        return None
    return matches[0]


def execution_for(executions: list[dict], name: str | None, label: str) -> dict | None:
    """Match by the execution name recorded inside the run record, never by list position.

    The executions are read newest first, so the offline restore is usually first. A positional mapping swapped the
    two records and made a correct pilot fail; kind-based matching also catches a rerun of the live collection.
    """
    matches = [e for e in executions if e["name"] == name]
    if len(matches) != 1:
        print(f"error: expected one execution named {name!r} for {label}, found {len(matches)}", file=sys.stderr)
        return None
    return matches[0]


def yes(value: bool) -> str:
    return "yes" if value else "no"


def build(args) -> tuple[dict, bool]:
    digest = args.image_digest.strip()
    executions = read_executions(Path(args.executions))
    if len(executions) != 2:
        print(f"error: expected two executions, found {len(executions)}", file=sys.stderr)
        return {}, False
    live_records = [r for p in args.live_files if (r := read_json(Path(p)))]
    offline_records = [r for p in args.offline_files if (r := read_json(Path(p)))]
    live = one(live_records, "live-collection", "live collection")
    offline = one(offline_records, "offline-restore", "offline restore")
    if live is None or offline is None or not DIGEST_RE.fullmatch(digest):
        return {}, False
    live_exec = execution_for(executions, live.get("execution_name"), "live collection")
    offline_exec = execution_for(executions, offline.get("execution_name"), "offline restore")
    if live_exec is None or offline_exec is None or live_exec["name"] == offline_exec["name"]:
        return {}, False

    live_check = pilot.expected_partial_acceptance(live, image_digest=digest)
    first_backup = live.get("backup") or {}
    offline_check = pilot.offline_restore_acceptance(
        offline, image_digest=digest,
        expected_db_object=first_backup.get("db_object"),
        expected_db_generation=first_backup.get("db_generation"),
        expected_db_sha256=first_backup.get("db_sha256"))
    expected = offline.get("expected") or {}
    restored = offline.get("restore") or {}
    raw = offline.get("raw_archive") or {}
    archive_ok = (raw.get("unchanged") is True if raw else offline.get("archive_preserved") is True)
    generation_match = (first_backup.get("db_generation") is not None
                        and expected.get("db_generation") == first_backup.get("db_generation")
                        and restored.get("db_generation") == first_backup.get("db_generation"))
    sha_match = (bool(first_backup.get("db_sha256"))
                 and expected.get("db_sha256") == first_backup.get("db_sha256")
                 and restored.get("db_sha256") == first_backup.get("db_sha256")
                 and restored.get("local_db_sha256") == first_backup.get("db_sha256"))
    limit = int(restored.get("limit_bytes") or 0)
    downloaded = int(restored.get("downloaded_bytes") or 0)
    within = bool(limit) and downloaded <= limit
    raw_skipped = int(restored.get("skipped_raw_objects") or 0) > 0 \
        and int(restored.get("skipped_raw_bytes") or 0) > 0
    live_counts_ok = live_exec["succeeded"] == 0 and live_exec["failed"] == 1
    offline_counts_ok = offline_exec["succeeded"] == 1 and offline_exec["failed"] == 0
    persisted = bool(first_backup.get("db_object")) and bool(offline.get("run_id"))
    passed = (live_check["accepted"] and offline_check["accepted"] and live_counts_ok
              and offline_counts_ok and bool(generation_match) and bool(sha_match)
              and within and persisted and archive_ok and raw_skipped)

    lines = {
        "pilot_mode": "one-live-one-offline",
        "job": args.job, "region": args.region, "bucket": args.bucket,
        "image": args.image, "image_digest": digest,
        "executions_found": str(len(executions)),
        "live_collections": "1", "offline_restores": "1",
        "live_run_id": str(live.get("run_id") or ""),
        "live_execution": live_exec["name"],
        "live_exit_code": str((live.get("outcome") or {}).get("exit_code")),
        "live_reported_outcome": str((live.get("outcome") or {}).get("state")),
        "live_execution_succeeded": str(live_exec["succeeded"]),
        "live_execution_failed": str(live_exec["failed"]),
        "live_execution_counts_expected": yes(live_counts_ok),
        "live_pilot_accepted": yes(live_check["accepted"]),
        "live_failed_checks": ",".join(live_check["failed_checks"]) or "none",
        "offline_run_id": str(offline.get("run_id") or ""),
        "offline_execution": offline_exec["name"],
        "offline_exit_code": str((offline.get("outcome") or {}).get("exit_code")),
        "offline_execution_succeeded": str(offline_exec["succeeded"]),
        "offline_execution_failed": str(offline_exec["failed"]),
        "offline_execution_counts_expected": yes(offline_counts_ok),
        "offline_pilot_accepted": yes(offline_check["accepted"]),
        "offline_failed_checks": ",".join(offline_check["failed_checks"]) or "none",
        "expected_db_object": str(first_backup.get("db_object") or ""),
        "expected_db_generation": str(first_backup.get("db_generation") or ""),
        "expected_db_sha256": str(first_backup.get("db_sha256") or ""),
        "restored_db_object": str(restored.get("db_object") or ""),
        "restored_db_generation": str(restored.get("db_generation") or ""),
        "restored_db_sha256": str(restored.get("db_sha256") or ""),
        "restored_db_generation_match": yes(generation_match),
        "restored_db_sha256_match": yes(sha_match),
        "restore_profile": str(restored.get("profile") or ""),
        "restore_limit_bytes": str(limit), "restore_downloaded_bytes": str(downloaded),
        "restore_within_limit": yes(within),
        "raw_archive_objects_before": str(raw.get("objects_before", "")),
        "raw_archive_objects_after": str(raw.get("objects_after", "")),
        "raw_archive_preserved": yes(archive_ok),
        "raw_archive_skipped_objects": str(restored.get("skipped_raw_objects") or 0),
        "raw_archive_skipped_bytes": str(restored.get("skipped_raw_bytes") or 0),
        "raw_archive_skipped": yes(raw_skipped),
        "missing_components": ",".join(pilot.PLANNED_MISSING_COMPONENTS),
        "snapshot_file": str(live.get("snapshot_file") or ""),
        "state_persisted": yes(persisted),
        "verdict": "PASS" if passed else "FAIL",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    return lines, passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executions", required=True, help="TSV: name, succeededCount, failedCount (live first)")
    parser.add_argument("--live-file", action="append", default=[], dest="live_files")
    parser.add_argument("--offline-file", action="append", default=[], dest="offline_files")
    parser.add_argument("--image-digest", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--job", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--bucket", required=True)
    args = parser.parse_args()
    lines, passed = build(args)
    if lines:
        for key, value in lines.items():
            print(f"{key}={value}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
