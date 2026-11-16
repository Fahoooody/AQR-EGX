"""``python -m egxlab.ops.cloudjob`` — run the daily collection, or retrieve its newest approved snapshot.

Subcommands
-----------
``run``           take the lease, restore state, bootstrap the mapping if the state is empty, run the plan, publish
                  the state, release the lease, and exit with the run's own code (0/1/2/3/4).
``plan``          print the step plan as JSON without making a request. The pilot's dry check.
``pull``          copy the newest *servable* snapshot and the history files it references from durable storage into a
                  local market home, verifying every hash, and write a receipt. This is how the local application
                  sees the cloud's work when the PC is back on.
``verify-state``  restore a copy of the durable state into a scratch directory and verify it, changing nothing.
``offline-restore`` the pilot's second execution: restore the published database with **no source requests**, check its
                  object generation and hash against the first execution, and write its own evidence record.
``status``        print what the store holds: object counts, the two state pointers and the lease.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import sys
import tempfile
from dataclasses import replace as dataclass_replace
from datetime import datetime, timezone
from pathlib import Path

from egxlab.ops.cloudjob import ADMISSION, ERROR, EXIT_CODES, VERSION
from egxlab.ops.cloudjob import pilot as pilot_module
from egxlab.ops.cloudjob import plan as plan_module
from egxlab.ops.cloudjob import runner, state as state_module
from egxlab.ops.cloudjob.state import BOUNDED_RESTORE, FULL_RESTORE, restore_profile_from_env
from egxlab.ops.cloudjob.plan import RunConfig, Step
from egxlab.ops.cloudjob.store import RemoteStore, StoreError, sha256_file, store_from_env

DEFAULT_WORK_DIR = "/state"
DEFAULT_APP_ROOT = "/app"
# The image copies the repository's `cloud/` directory to /app/cloud, so the collector sits beside its mapping rather
# than at /app/collector. These defaults have to match cloud/Dockerfile or the first cloud run fails to find collect.py;
# tests/unit/test_cloud_deploy_plan.py resolves them through the Dockerfile's COPY instructions for exactly that reason.
DEFAULT_COLLECTOR_DIR = "/app/cloud/collector"
DEFAULT_MAPPING = "/app/cloud/mapping/egx_current_mapping.csv"


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(3)


def _paths() -> tuple[Path, Path, Path, Path]:
    work = Path(_env("AQR_WORK_DIR", DEFAULT_WORK_DIR) or DEFAULT_WORK_DIR)
    return (work, work / "collector" / "data", work / "market",
            Path(_env("AQR_COLLECTOR_DIR", DEFAULT_COLLECTOR_DIR) or DEFAULT_COLLECTOR_DIR))


def _config(work: Path, collector_root: Path, market_home: Path, collector_dir: Path) -> RunConfig:
    app_root = Path(_env("AQR_APP_ROOT", DEFAULT_APP_ROOT) or DEFAULT_APP_ROOT)
    config = plan_module.config_from_env(collector_dir=collector_dir, app_root=app_root,
                                        collector_root=collector_root, market_home=market_home)
    units = config.units_path or (app_root / "config" / "mubasher_units.json")
    if units and Path(units).is_file():
        config = dataclass_replace(config, units_path=Path(units))
    return config


def _bootstrap_step(config: RunConfig) -> Step | None:
    """The mapping setup the collector requires before its first batch, as a step rather than a precondition.

    ``Run-Collection.ps1`` throws when ``manifest.json`` is absent ("run the documented plan/import setup"). A fresh
    cloud state has no manifest at all, so the equivalent of that manual setup is performed once, from the mapping
    packaged with the image, and recorded like any other step.
    """
    if (Path(config.collector_root) / "manifest.json").is_file():
        return None
    mapping = Path(_env("AQR_MAPPING", DEFAULT_MAPPING) or DEFAULT_MAPPING)
    if not mapping.is_file():
        raise ValueError(f"empty state and no mapping to bootstrap from: {mapping} is missing")
    return Step(name="collector-plan-bootstrap",
                argv=("collect.py", "--root", str(config.collector_root), "plan", "--mapping", str(mapping)),
                timeout_seconds=config.step_timeout_seconds)


def _upload_run_evidence(store: RemoteStore, run_dir: Path, run_id: str) -> None:
    """The run record and its step logs are evidence. They travel with the state, under the run's own id."""
    for path in sorted(Path(run_dir).glob("*")):
        if not path.is_file():
            continue
        store.put(path, f"{state_module.RUNS_PREFIX}/{run_id}/{path.name}")


def _identity(record: dict, run_id: str, kind: str) -> dict:
    """Bind this record to the exact image and the Cloud Run execution that produced it.

    A mutable tag cannot do this: a rebuilt image can reuse it. `deploy.sh` resolves the digest after the build and
    passes it into the job as `AQR_IMAGE_DIGEST`; both pilot records carry the same value.
    """
    record["kind"] = kind
    record["image_digest"] = _env("AQR_IMAGE_DIGEST")
    record["execution_name"] = _env("CLOUD_RUN_EXECUTION", run_id)
    return record


def cmd_run(args) -> int:
    store = store_from_env(os.environ)
    work, collector_root, market_home, collector_dir = _paths()
    run_id = args.run_id or _run_id()
    run_dir = Path(_env("AQR_RUN_DIR") or (work / "runs" / run_id))
    run_dir.mkdir(parents=True, exist_ok=True)
    ttl = int(_env("AQR_LEASE_TTL", str(state_module.LEASE_TTL_SECONDS)) or state_module.LEASE_TTL_SECONDS)
    holder = f"{_env('K_SERVICE', 'local')}/{_env('CLOUD_RUN_EXECUTION', run_id)}"

    lease = None
    try:
        lease = state_module.acquire_lease(store, holder=holder, run_id=run_id, ttl_seconds=ttl)
    except state_module.LeaseRefused as exc:
        record = runner.error_record(run_id, f"overlapping writer refused: {exc}")
        _identity(record, run_id, "live-collection")
        record["outcome"]["reasons"] = [f"another execution owns the state: {exc}"]
        runner.write_json(run_dir / "run.json", record)
        print(json.dumps({"run_id": run_id, "refused": "OVERLAPPING_WRITER", "detail": str(exc),
                          "admission": ADMISSION}), file=sys.stderr)
        return EXIT_CODES[ERROR]
    except StoreError as exc:
        print(json.dumps({"run_id": run_id, "error": f"StoreError: {exc}", "admission": ADMISSION}), file=sys.stderr)
        return EXIT_CODES[ERROR]

    try:
        config = _config(work, collector_root, market_home, collector_dir)
        restored = state_module.restore(store, collector_root=collector_root, market_home=market_home,
                                        max_download_bytes=int(_env("AQR_MAX_DOWNLOAD_BYTES", "2000000000") or 2_000_000_000),
                                        profile=restore_profile_from_env(os.environ))
        bootstrap = _bootstrap_step(config)
        if bootstrap is not None:
            # The plan step is what writes manifest.json; the rest of the plan is computed after it runs, because
            # `--daily` versus backfill depends on the tasks it creates.
            bootstrap_record = runner.run_plan([bootstrap], config, run_dir, run_id=f"{run_id}-bootstrap")
            if bootstrap_record["outcome"]["state"] != "HEALTHY":
                record = dict(bootstrap_record)
                record["run_id"] = run_id
                _identity(record, run_id, "live-collection")
                record["bootstrap_failed"] = True
                record["restore"] = restored.as_dict()
                record["note"] = "the mapping bootstrap failed, so no collection step was attempted"
                record["pilot_acceptance"] = pilot_module.expected_partial_acceptance(
                    record, image_digest=record.get("image_digest"))
                runner.write_json(run_dir / "run.json", record)
                state_module.backup(store, collector_root=collector_root, market_home=market_home, run_id=run_id,
                                    outcome_state=record["outcome"]["state"])
                _upload_run_evidence(store, run_dir, run_id)
                print(json.dumps(record, indent=1, ensure_ascii=False, default=str))
                return int(record["outcome"]["exit_code"])
        pending = plan_module.pending_backfills(collector_root)
        planned = plan_module.plan_steps(config, pending)
        record = runner.run_plan(planned, config, run_dir, run_id=run_id)
        _identity(record, run_id, "live-collection")
        record["restore"] = restored.as_dict()
        record["pending_backfills"] = pending
        record["mapping_bootstrap"] = bootstrap.name if bootstrap else "existing state"
        try:
            backup = state_module.backup(store, collector_root=collector_root, market_home=market_home,
                                         run_id=run_id, outcome_state=record["outcome"]["state"])
            record["backup"] = backup.as_dict()
        except Exception as exc:                      # a failed publish is reported, and it is not silent
            record["backup"] = {"error": f"{type(exc).__name__}: {exc}"}
            record["outcome"]["reasons"].append(f"the state was not published: {type(exc).__name__}: {exc}")
            if record["outcome"]["state"] == "HEALTHY":
                record["outcome"] = {**record["outcome"], "state": ERROR, "exit_code": EXIT_CODES[ERROR]}
        # A separate judgement, never a rewrite of the collector's exit code: the pilot may accept this exact PARTIAL
        # while the job still exits 3 and says DEGRADED_MARKET_OUTPUT.
        record["pilot_acceptance"] = pilot_module.expected_partial_acceptance(
            record, image_digest=record.get("image_digest"))
        runner.write_json(run_dir / "run.json", record)
        try:
            _upload_run_evidence(store, run_dir, run_id)
        except Exception as exc:
            record["outcome"]["reasons"].append(f"the run evidence was not uploaded: {type(exc).__name__}: {exc}")
            runner.write_json(run_dir / "run.json", record)
        print(json.dumps(record, indent=1, ensure_ascii=False, default=str))
        return int(record["outcome"]["exit_code"])
    except Exception as exc:
        record = runner.error_record(run_id, f"{type(exc).__name__}: {exc}")
        _identity(record, run_id, "live-collection")
        runner.write_json(run_dir / "run.json", record)
        try:
            _upload_run_evidence(store, run_dir, run_id)
        except Exception:
            pass
        print(json.dumps({"run_id": run_id, "error": record["outcome"]["error"], "admission": ADMISSION}),
              file=sys.stderr)
        return EXIT_CODES[ERROR]
    finally:
        if lease is not None:
            state_module.release_lease(store, lease)


def cmd_offline_restore(args) -> int:
    """The pilot's second execution: restore, verify, and make no source request at all.

    This is not a substitute for a daily run and it never rewrites the first run's verdict. It is a separate execution
    of the same image, reading only durable storage, whose whole job is to prove that the database published by the
    first execution can be restored byte for byte and generation for generation.
    """
    store = store_from_env(os.environ)
    work, collector_root, market_home, _ = _paths()
    run_id = args.run_id or _run_id()
    run_dir = Path(_env("AQR_RUN_DIR") or (work / "runs" / run_id))
    run_dir.mkdir(parents=True, exist_ok=True)
    ttl = int(_env("AQR_LEASE_TTL", str(state_module.LEASE_TTL_SECONDS)) or state_module.LEASE_TTL_SECONDS)
    holder = f"offline/{_env('CLOUD_RUN_EXECUTION', run_id)}"

    lease = None
    try:
        lease = state_module.acquire_lease(store, holder=holder, run_id=run_id, ttl_seconds=ttl)
    except state_module.LeaseRefused as exc:
        record = runner.error_record(run_id, f"overlapping writer refused: {exc}")
        _identity(record, run_id, "offline-restore")
        record["outcome"]["reasons"] = [f"another execution owns the state: {exc}"]
        runner.write_json(run_dir / "offline-restore.json", record)
        print(json.dumps({"run_id": run_id, "refused": "OVERLAPPING_WRITER", "detail": str(exc),
                          "admission": ADMISSION}), file=sys.stderr)
        return EXIT_CODES[ERROR]

    try:
        source_id = args.expected_run_id
        source = store.read_json(f"{state_module.RUNS_PREFIX}/{source_id}/run.json")
        if source is None:
            raise ValueError(f"the live run {source_id} has no published record in durable storage")
        first_backup = source.get("backup") or {}
        expected = {"run_id": source_id, "db_object": first_backup.get("db_object"),
                    "db_generation": first_backup.get("db_generation"), "db_sha256": first_backup.get("db_sha256")}
        if not all(expected.values()):
            raise ValueError(f"the live run {source_id} did not publish a verified database to compare against")
        pointer = store.read_json(state_module.LAST_GOOD) or {}
        pointer_keys = {"db_object": "object", "db_generation": "generation", "db_sha256": "sha256"}
        for key, pointer_key in pointer_keys.items():
            if pointer.get(pointer_key) != expected[key]:
                raise ValueError(f"last_good.json does not name the database published by {source_id} ({key})")

        raw_prefix = f"{state_module.TREE_PREFIX}/raw/"
        raw_before = sorted(info.name for info in store.list(raw_prefix))
        restored = state_module.restore(store, collector_root=collector_root, market_home=market_home,
                                        max_download_bytes=int(_env("AQR_MAX_DOWNLOAD_BYTES", "2000000000") or 2_000_000_000),
                                        profile=restore_profile_from_env(os.environ))
        raw_after = sorted(info.name for info in store.list(raw_prefix))
        local_db = Path(collector_root) / state_module.DB_NAME
        local_sha = sha256_file(local_db) if local_db.is_file() else None
        restored_dict = restored.as_dict()
        restored_dict["local_db_sha256"] = local_sha

        record = {
            "run_id": run_id, "kind": "offline-restore", "source_run_id": source_id,
            "started_stamp_utc": _stamp(),
            "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "expected": expected, "restore": restored_dict, "local_db_sha256": local_sha,
            "raw_archive": {"objects_before": len(raw_before), "objects_after": len(raw_after),
                            "unchanged": raw_before == raw_after},
            "archive_preserved": raw_before == raw_after,
            "source_requests": [], "steps": [],
            "outcome": {"state": "HEALTHY", "exit_code": EXIT_CODES["HEALTHY"], "failed_steps": [],
                        "optional_failed_steps": [], "market_pipeline": None, "degradations": [], "reasons": [],
                        "error": None},
            "admission": ADMISSION, "production_eligible": False,
            "note": "Read-only verification of the first execution's published database. No source request was made.",
        }
        _identity(record, run_id, "offline-restore")
        acceptance = pilot_module.offline_restore_acceptance(
            record, image_digest=record.get("image_digest") or "",
            expected_db_object=expected["db_object"], expected_db_generation=expected["db_generation"],
            expected_db_sha256=expected["db_sha256"])
        record["pilot_acceptance"] = acceptance
        if not acceptance["accepted"]:
            record["outcome"] = {**record["outcome"], "state": ERROR, "exit_code": EXIT_CODES[ERROR],
                                 "reasons": [f"offline restore check failed: {name}"
                                             for name in acceptance["failed_checks"]],
                                 "error": "the published database was not verified"}
        runner.write_json(run_dir / "offline-restore.json", record)
        runner.write_json(run_dir / "run.json", record)
        try:
            _upload_run_evidence(store, run_dir, run_id)
        except Exception as exc:
            record["outcome"]["reasons"].append(f"the evidence was not uploaded: {type(exc).__name__}: {exc}")
            record["outcome"]["error"] = "the offline restore evidence was not published"
            record["outcome"]["state"] = ERROR
            record["outcome"]["exit_code"] = EXIT_CODES[ERROR]
            runner.write_json(run_dir / "offline-restore.json", record)
        print(json.dumps(record, indent=1, ensure_ascii=False, default=str))
        return int(record["outcome"]["exit_code"])
    except Exception as exc:
        record = runner.error_record(run_id, f"{type(exc).__name__}: {exc}")
        _identity(record, run_id, "offline-restore")
        runner.write_json(run_dir / "offline-restore.json", record)
        try:
            _upload_run_evidence(store, run_dir, run_id)
        except Exception:
            pass
        print(json.dumps({"run_id": run_id, "error": record["outcome"]["error"], "admission": ADMISSION}),
              file=sys.stderr)
        return EXIT_CODES[ERROR]
    finally:
        if lease is not None:
            state_module.release_lease(store, lease)


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def cmd_plan(args) -> int:
    work, collector_root, market_home, collector_dir = _paths()
    if args.collector_root:
        collector_root = Path(args.collector_root)
    config = _config(work, collector_root, market_home, collector_dir)
    known = (Path(collector_root) / "manifest.json").is_file()
    pending = plan_module.pending_backfills(collector_root) if known else {"yahoo": False, "egx": False}
    steps = plan_module.plan_steps(config, pending)
    print(json.dumps({"mode": "PLAN_ONLY_NO_REQUESTS", "version": VERSION, "config": config.as_dict(),
                      "pending_backfills": pending if known else "unknown_state_assumed_none",
                      "bootstrap_required": not known,
                      "steps": [s.as_dict() for s in steps], "admission": ADMISSION}, indent=1))
    return 0


def _servable(document: dict) -> bool:
    outcome = document.get("outcome") if isinstance(document.get("outcome"), dict) else {}
    state = str(outcome.get("state") or "").upper()
    if state in ("FAILED", "EMPTY", "UNAVAILABLE"):
        return False
    return bool(outcome.get("publishable"))


def cmd_pull(args) -> int:
    store = store_from_env(os.environ)
    market_home = Path(args.market_home or _env("AQR_MARKET_HOME") or (Path(_env("AQR_WORK_DIR", DEFAULT_WORK_DIR)
                                                                          or DEFAULT_WORK_DIR) / "market"))
    market_home.mkdir(parents=True, exist_ok=True)
    objects = store.read_json(state_module.MARKET_OBJECTS) or {}
    names = sorted((o.name for o in store.list(f"{state_module.MARKET_PREFIX}/")
                    if o.name.rsplit("/", 1)[-1].startswith("market_snapshot_")), reverse=True)
    if not names:
        print(json.dumps({"pulled": None, "reason": "no snapshot in durable state", "admission": ADMISSION}))
        return 1
    with tempfile.TemporaryDirectory() as folder:
        for name in names:
            local = Path(folder) / name.rsplit("/", 1)[-1]
            store.get(name, local)
            expected = (objects.get(name.rsplit("/", 1)[-1]) or {}).get("sha256")
            actual = sha256_file(local)
            if expected and expected != actual:
                continue
            try:
                document = json.loads(local.read_text(encoding="utf-8"))
            except ValueError:
                continue
            if not _servable(document):
                continue
            destination = market_home / local.name
            if destination.is_file() and sha256_file(destination) == actual:
                pass
            else:
                shutil.copyfile(local, destination)
            pulled = {"snapshot": local.name, "sha256": actual,
                      "built_at_utc": document.get("built_at_utc"),
                      "published_at_utc": document.get("published_at_utc"),
                      "outcome_state": (document.get("outcome") or {}).get("state"),
                      "history_files": 0}
            for card in document.get("securities") or []:
                series = (card.get("history") or {}).get("series_id") if isinstance(card, dict) else None
                if not series:
                    continue
                target = market_home / "history" / f"{series}.json"
                if target.is_file():
                    continue
                payload = store.get(f"{state_module.MARKET_PREFIX}/history/{series}.json", target)
                if payload is None:
                    continue
                if sha256_file(target) != series:      # the file name is its own content hash
                    target.unlink()
                    continue
                pulled["history_files"] += 1
            receipt = {"pulled_at_utc": datetime.now(timezone.utc).isoformat(), "market_home": str(market_home),
                       "source": "cloud durable state", **pulled, "admission": ADMISSION}
            runner.write_json(market_home / ".cloud_pull.json", receipt)
            print(json.dumps(receipt, indent=1, ensure_ascii=False))
            return 0
    print(json.dumps({"pulled": None, "reason": "no servable snapshot in durable state", "admission": ADMISSION}))
    return 1


def cmd_verify_state(args) -> int:
    store = store_from_env(os.environ)
    summary = state_module.state_summary(store)
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    if args.restore:
        with tempfile.TemporaryDirectory() as folder:
            profile = (BOUNDED_RESTORE if args.profile == "bounded" else FULL_RESTORE) if args.profile \
                else restore_profile_from_env(os.environ)
            report = state_module.restore(store, collector_root=Path(folder) / "collector",
                                          market_home=Path(folder) / "market",
                                          max_download_bytes=int(args.max_download_bytes), profile=profile)
            print(json.dumps({"restore": report.as_dict(), "verified": True}, indent=1))
    return 0


def cmd_status(args) -> int:
    store = store_from_env(os.environ)
    print(json.dumps(state_module.state_summary(store), indent=1, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m egxlab.ops.cloudjob", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run the daily collection once")
    run.add_argument("--run-id", help="use this run id instead of a fresh one")
    run.set_defaults(fn=cmd_run)
    offline = sub.add_parser("offline-restore", help="restore the pilot's published database without source requests")
    offline.add_argument("--expected-run-id", required=True,
                         help="the live run whose published database this execution must restore")
    offline.add_argument("--run-id", help="use this run id instead of a fresh one")
    offline.set_defaults(fn=cmd_offline_restore)
    plan_cmd = sub.add_parser("plan", help="print the step plan without making a request")
    plan_cmd.add_argument("--collector-root", help="read pending tasks from this state directory")
    plan_cmd.set_defaults(fn=cmd_plan)
    pull = sub.add_parser("pull", help="copy the newest servable snapshot into a local market home")
    pull.add_argument("--market-home", help="destination (default AQR_MARKET_HOME or <work>/market)")
    pull.set_defaults(fn=cmd_pull)
    verify = sub.add_parser("verify-state", help="summarise the store and optionally restore a copy to check it")
    verify.add_argument("--restore", action="store_true", help="also restore into a scratch directory and verify")
    verify.add_argument("--profile", choices=("full", "bounded"),
                        help="restore profile; default AQR_RESTORE_PROFILE or full")
    verify.add_argument("--max-download-bytes", default="2000000000")
    verify.set_defaults(fn=cmd_verify_state)
    status = sub.add_parser("status", help="print the store summary")
    status.set_defaults(fn=cmd_status)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args))
    except (ValueError, StoreError, OSError) as exc:
        return runner.main_guard(exc)


if __name__ == "__main__":                                   # pragma: no cover
    raise SystemExit(main())
