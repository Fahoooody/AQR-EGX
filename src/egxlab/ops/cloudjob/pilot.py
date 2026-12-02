"""The acceptance rules for the one-live/one-offline pilot (T-094).

The job's own exit codes are not changed by this module. A live collection that publishes a PARTIAL snapshot is still
``DEGRADED_MARKET_OUTPUT`` (exit 3), exactly as the Windows launcher reports it. What this module adds is a separate,
stricter answer to a different question: *is that honest failure the specific one the pilot was allowed to produce?*

A PASS requires all of the following, and nothing less:

* the live and offline records name the same **exact image digest**;
* the required whole-market capture step succeeded without a source refusal;
* the build said PARTIAL, published a snapshot, and its only unhealthy component was the one deliberately out of scope
  (Mubasher, which is not packaged in the pilot);
* the live process kept its own exit code 3, rather than being relabelled successful;
* the offline execution made **no source requests** and restored the very database object the live execution published,
  comparing both its generation and its SHA-256;
* the scheduled restore profile stayed inside its byte bound and left the raw archive in the bucket.
"""
from __future__ import annotations

import re
from typing import Any

from egxlab.ops.cloudjob import DEGRADED_MARKET_OUTPUT, HEALTHY, EXIT_CODES

EXPECTED_LIVE_EXIT_CODE = EXIT_CODES[DEGRADED_MARKET_OUTPUT]      # 3, not 0
EXPECTED_OFFLINE_EXIT_CODE = EXIT_CODES[HEALTHY]                  # 0: the restore itself succeeded
PLANNED_MISSING_COMPONENTS = ("mubasher",)
REQUIRED_CAPTURE_STEP = "egx-market-observation"
REQUIRED_EGX_COMPONENTS = ("egx_whole_market", "egx_price_history")
SOURCE_REFUSALS = (401, 403, 429)
UNHEALTHY_COMPONENT_STATES = frozenset({"FAILED", "UNAVAILABLE", "BLOCKED", "PARTIAL", "STALE"})
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def valid_digest(value: Any) -> bool:
    return isinstance(value, str) and bool(DIGEST_RE.fullmatch(value))


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"name": name, "ok": bool(ok), "detail": detail}


def _int(value: Any, default: int = -1) -> int:
    """0 is a real exit code; `value or default` would wrongly turn it into the default."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _summary(checks: list[dict]) -> dict:
    return {"accepted": all(c["ok"] for c in checks), "checks": checks,
            "failed_checks": [c["name"] for c in checks if not c["ok"]]}


def _unhealthy_components(pipeline: dict) -> list[str]:
    states = pipeline.get("component_states") or {}
    listed = set()
    for key in ("failed_components", "unavailable_components", "degraded_components"):
        listed.update(pipeline.get(key) or [])
    for name, state in states.items() if isinstance(states, dict) else []:
        if str(state).upper() in UNHEALTHY_COMPONENT_STATES:
            listed.add(str(name))
    return sorted(listed)


def expected_partial_acceptance(record: dict, *, image_digest: str | None = None) -> dict:
    """Whether this live record is the bounded PARTIAL the pilot was permitted to produce."""
    record = record or {}
    expected_digest = image_digest or record.get("image_digest")
    outcome = record.get("outcome") or {}
    pipeline = outcome.get("market_pipeline") or {}
    steps = {s.get("step"): s for s in (record.get("steps") or []) if isinstance(s, dict)}
    capture = steps.get(REQUIRED_CAPTURE_STEP) or {}
    states = pipeline.get("component_states") or {}
    unhealthy = _unhealthy_components(pipeline)
    refusals = [r for r in (record.get("source_refusals") or [])
                if isinstance(r, dict) and r.get("step") == REQUIRED_CAPTURE_STEP
                and int(r.get("http_status") or 0) in SOURCE_REFUSALS]
    backup = record.get("backup") or {}
    exit_code = _int(outcome.get("exit_code"))
    checks = [
        _check("image_digest_bound", valid_digest(expected_digest)
               and record.get("image_digest") == expected_digest,
               f"record={record.get('image_digest')!r}, expected={expected_digest!r}"),
        _check("live_record_kind", record.get("kind") == "live-collection",
               f"kind={record.get('kind')!r}"),
        _check("required_egx_capture_succeeded",
               bool(capture) and _int(capture.get("exit_code")) == 0
               and not capture.get("timed_out"),
               f"{REQUIRED_CAPTURE_STEP} exit={capture.get('exit_code')!r}"),
        _check("no_capture_source_refusal", not refusals,
               f"{len(refusals)} 401/403/429 refusal(s) on {REQUIRED_CAPTURE_STEP}"),
        _check("build_state_is_expected_partial", str(pipeline.get("state") or "").upper() == "PARTIAL",
               f"build state={pipeline.get('state')!r}"),
        _check("snapshot_published",
               bool(pipeline.get("published")) and bool(pipeline.get("publishable"))
               and bool(record.get("snapshot_file")),
               f"published={pipeline.get('published')!r}, publishable={pipeline.get('publishable')!r}, "
               f"snapshot={record.get('snapshot_file')!r}"),
        _check("state_published_for_the_next_execution",
               bool(backup.get("db_object")) and bool(backup.get("db_generation"))
               and bool(backup.get("db_sha256")) and not backup.get("error"),
               f"db_object={backup.get('db_object')!r}, generation={backup.get('db_generation')!r}, "
               f"error={backup.get('error')!r}"),
        _check("required_egx_components_ok",
               all(str(states.get(name) or "").upper() not in UNHEALTHY_COMPONENT_STATES
                   for name in REQUIRED_EGX_COMPONENTS),
               ", ".join(f"{name}={states.get(name)!r}" for name in REQUIRED_EGX_COMPONENTS)),
        _check("missing_components_in_plan_scope",
               unhealthy == sorted(PLANNED_MISSING_COMPONENTS),
               f"unhealthy={unhealthy}, allowed={list(PLANNED_MISSING_COMPONENTS)}"),
        _check("collector_exit_code_preserved",
               exit_code == EXPECTED_LIVE_EXIT_CODE,
               f"exit={exit_code!r}, expected={EXPECTED_LIVE_EXIT_CODE}"),
    ]
    return _summary(checks)


def offline_restore_acceptance(record: dict, *, image_digest: str,
                               expected_db_object: str | None = None,
                               expected_db_generation: int | None = None,
                               expected_db_sha256: str | None = None) -> dict:
    """Whether the second execution restored the first one's database, without any source request."""
    record = record or {}
    expected = record.get("expected") or {}
    restored = record.get("restore") or {}
    outcome = record.get("outcome") or {}
    target_object = expected_db_object or expected.get("db_object")
    target_generation = expected_db_generation if expected_db_generation is not None else expected.get("db_generation")
    target_sha = expected_db_sha256 or expected.get("db_sha256")
    generation_ok = (target_generation is not None and restored.get("db_generation") is not None
                     and int(restored["db_generation"]) == int(target_generation))
    sha_ok = (isinstance(target_sha, str) and bool(SHA256_RE.fullmatch(target_sha))
              and restored.get("db_sha256") == target_sha
              and restored.get("local_db_sha256") == target_sha)
    object_ok = bool(target_object) and restored.get("db_object") == target_object
    limit = int(restored.get("limit_bytes") or 0)
    downloaded = int(restored.get("downloaded_bytes") or 0)
    raw_skipped = int(restored.get("skipped_raw_objects") or 0) > 0 \
        and int(restored.get("skipped_raw_bytes") or 0) > 0
    checks = [
        _check("image_digest_bound", valid_digest(image_digest)
               and record.get("image_digest") == image_digest,
               f"record={record.get('image_digest')!r}, expected={image_digest!r}"),
        _check("offline_record_kind", record.get("kind") == "offline-restore",
               f"kind={record.get('kind')!r}"),
        _check("no_source_requests", record.get("source_requests") == []
               and not record.get("steps"),
               f"source_requests={record.get('source_requests')!r}, steps={record.get('steps')!r}"),
        _check("restore_exit_code_preserved",
               _int(outcome.get("exit_code")) == EXPECTED_OFFLINE_EXIT_CODE
               and str(outcome.get("state") or "") == HEALTHY,
               f"exit={outcome.get('exit_code')!r}, state={outcome.get('state')!r}"),
        _check("restored_db_object", object_ok,
               f"expected={target_object!r}, restored={restored.get('db_object')!r}"),
        _check("restored_db_generation", generation_ok,
               f"expected={target_generation!r}, restored={restored.get('db_generation')!r}"),
        _check("restored_db_sha256", sha_ok,
               f"expected={str(target_sha)[:12]}…, restored={str(restored.get('db_sha256'))[:12]}…"),
        _check("restore_profile_bounded", restored.get("profile") == "bounded",
               f"profile={restored.get('profile')!r}"),
        _check("restore_within_byte_bound", bool(limit) and downloaded <= limit,
               f"downloaded={downloaded}, limit={limit}"),
        _check("raw_archive_preserved", record.get("archive_preserved") is True,
               f"archive_preserved={record.get('archive_preserved')!r}"),
        _check("raw_archive_left_in_bucket", raw_skipped,
               f"skipped_raw_objects={restored.get('skipped_raw_objects')!r}, "
               f"skipped_raw_bytes={restored.get('skipped_raw_bytes')!r}"),
    ]
    return _summary(checks)
