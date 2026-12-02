#!/usr/bin/env python3
"""Check the T-094 deployment plan offline, before anything is created in a cloud project.

`gcloud` is not installed on the machine this was prepared on, and installing it would not help: the point of this check is
to prove the *plan* is well formed without contacting Google. It answers four questions:

1. Do the shell scripts parse, and does the plan run end to end with no cloud credentials?
2. Is every command a real gcloud command, with flags that belong to that command, and exactly one build mode?
3. Does the upload manifest describe the reviewed commit, and does the image's Dockerfile only need files that are in it?
4. Does the cutover refuse to run without the two pieces of evidence it requires?

Exit code 0 means every check passed. Nothing here writes to Google Cloud.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "cloud" / "deploy"

#: Flags that take no value. Everything else on a gcloud command line is assumed to take one.
BOOLEAN_FLAGS = {"--uniform-bucket-level-access", "--public-access-prevention", "--quiet", "--async"}

#: The complete command surface the two scripts are allowed to use. A command that is not here is a failure, which is how
#: a typo or an invented flag is caught before it becomes a failed deployment at 19:30.
ALLOWED = {
    ("services", "enable"): {"--project"},
    ("storage", "buckets", "create"): {"--project", "--location", "--uniform-bucket-level-access",
                                       "--public-access-prevention"},
    ("storage", "buckets", "describe"): {"--project"},
    ("storage", "buckets", "add-iam-policy-binding"): {"--project", "--member", "--role"},
    ("iam", "service-accounts", "create"): {"--project", "--display-name"},
    ("iam", "service-accounts", "describe"): {"--project"},
    ("artifacts", "repositories", "create"): {"--project", "--location", "--repository-format", "--description"},
    ("artifacts", "repositories", "describe"): {"--project", "--location"},
    ("artifacts", "repositories", "add-iam-policy-binding"): {"--project", "--location", "--member", "--role"},
    ("artifacts", "docker", "images", "describe"): {"--project", "--format"},
    ("builds", "submit"): {"--project", "--tag", "--config", "--machine-type", "--timeout"},
    ("run", "jobs", "deploy"): {"--project", "--region", "--image", "--tasks", "--parallelism", "--max-retries",
                                "--cpu", "--memory", "--task-timeout", "--service-account", "--set-env-vars"},
    ("run", "jobs", "describe"): {"--project", "--region", "--format"},
    ("run", "jobs", "add-iam-policy-binding"): {"--project", "--region", "--member", "--role"},
    ("scheduler", "jobs", "create"): {"--project", "--location", "--schedule", "--time-zone", "--uri",
                                      "--http-method", "--oauth-service-account-email", "--attempt-deadline",
                                      "--max-retry-attempts"},
    ("scheduler", "jobs", "update"): {"--project", "--location", "--schedule", "--time-zone", "--uri",
                                      "--http-method", "--oauth-service-account-email", "--attempt-deadline",
                                      "--max-retry-attempts"},
    ("scheduler", "jobs", "describe"): {"--project", "--location", "--format"},
    ("scheduler", "jobs", "list"): {"--project", "--location", "--format"},
}

IMAGE_RE = re.compile(r"^[a-z0-9-]+-docker\.pkg\.dev/[^/]+/[^/]+/[^:]+:[A-Za-z0-9._-]+$")


class Failure(Exception):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise Failure(message)


def run(argv: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(argv, cwd=ROOT, text=True, capture_output=True, **kwargs)


def bash() -> str:
    """Find a POSIX shell that can run the scripts.

    On Windows, `bash` on PATH is often the WSL launcher in System32, which cannot run these scripts (and may be blocked
    by policy). Git Bash is preferred explicitly; AQR_BASH overrides the search.
    """
    # A real Git for Windows install is preferred over whatever `bash` happens to resolve to: on this machine that is a
    # tool-vendor's portable copy, and on many Windows machines it is the WSL launcher, which cannot run these scripts.
    candidates = [os.environ.get("AQR_BASH"),
                  r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe",
                  r"C:\Program Files\Git\usr\bin\bash.exe", shutil.which("bash")]
    for candidate in candidates:
        if not candidate:
            continue
        lowered = candidate.lower()
        if "system32" in lowered or "windowsapps" in lowered:
            continue
        if Path(candidate).is_file():
            return candidate
    raise Failure("no POSIX shell found; set AQR_BASH to Git Bash (for example C:\\Program Files\\Git\\bin\\bash.exe)")


# ---------------------------------------------------------------------------------------------------------------------
# 1. Syntax
# ---------------------------------------------------------------------------------------------------------------------
def check_syntax() -> None:
    for script in ("deploy.sh", "cutover.sh", "record-pilot.sh"):
        result = run([bash(), "-n", str(DEPLOY / script)])
        check(result.returncode == 0, f"{script}: bash -n failed\n{result.stderr.strip()}")
    entrypoint = ROOT / "cloud" / "entrypoint.sh"
    result = run(["sh", "-n", str(entrypoint)]) if shutil.which("sh") else run([bash(), "-n", str(entrypoint)])
    check(result.returncode == 0, f"entrypoint.sh: syntax error\n{result.stderr.strip()}")


# ---------------------------------------------------------------------------------------------------------------------
# 2. The plan, and the grammar of every command in it
# ---------------------------------------------------------------------------------------------------------------------
def plan_output(evidence_dir: Path) -> tuple[str, str]:
    """Run the plan against one pinned commit, so a commit landing mid-check cannot make the two halves disagree."""
    head = run(["git", "rev-parse", "HEAD"]).stdout.strip()
    check(bool(head), "could not resolve HEAD")
    env = {k: v for k, v in os.environ.items() if not k.startswith("AQR_")}
    env["AQR_EVIDENCE_DIR"] = str(evidence_dir)
    env["AQR_COMMIT"] = head
    result = run([bash(), str(DEPLOY / "deploy.sh"), "--plan"], env=env)
    check(result.returncode == 0, f"deploy.sh --plan failed\n{result.stdout}\n{result.stderr}")
    return result.stdout, head


def parse_command(line: str) -> tuple[tuple[str, ...], dict[str, str], list[str]]:
    tokens = shlex.split(line.strip())
    check(tokens and tokens[0] == "gcloud", f"not a gcloud command: {line.strip()}")
    rest = tokens[1:]

    # The verb is the longest prefix that names a command, so that a positional argument like a bucket name is not
    # mistaken for part of the command.
    verb: tuple[str, ...] | None = None
    for length in range(min(4, len(rest)), 0, -1):
        candidate = tuple(rest[:length])
        if candidate in ALLOWED:
            verb = candidate
            rest = rest[length:]
            break
    check(verb is not None, f"command not in the reviewed surface: gcloud {' '.join(tokens[1:])}")

    flags: dict[str, str] = {}
    positional: list[str] = []
    while rest:
        token = rest.pop(0)
        if token.startswith("--"):
            if "=" in token:
                name, value = token.split("=", 1)
                flags[name] = value
            elif token in BOOLEAN_FLAGS:
                flags[token] = ""
            else:
                check(bool(rest), f"{token} needs a value: {line.strip()}")
                flags[token] = rest.pop(0)
        else:
            positional.append(token)
    return verb, flags, positional


def check_commands(output: str) -> list[str]:
    # Only the lines the script would run: `  ` in a dry run, `+ ` when applying. The operator instructions printed at
    # the end of the plan are indented further and are deliberately not parsed as commands.
    pattern = re.compile(r"^(?:\+ |  )gcloud ")
    commands = [line for line in output.splitlines() if pattern.match(line)]
    check(bool(commands), "the plan printed no commands")
    for line in commands:
        check(not line.startswith("+ "), f"a dry run must not execute: {line.strip()}")
        verb, flags, positional = parse_command(line)
        check(verb in ALLOWED, f"command not in the reviewed surface: gcloud {' '.join(verb)}")
        unknown = set(flags) - ALLOWED[verb]
        check(not unknown, f"gcloud {' '.join(verb)}: unexpected flag(s) {sorted(unknown)}")

        if verb == ("builds", "submit"):
            # The defect this whole check exists for: --tag and --config are mutually exclusive build modes.
            check(not ("--tag" in flags and "--config" in flags),
                  "builds submit combines --tag and --config; gcloud accepts one build mode only")
            check(("--tag" in flags) ^ ("--config" in flags),
                  "builds submit needs exactly one of --tag or --config")
            check(IMAGE_RE.match(flags.get("--tag", "")), f"image tag is not a valid Artifact Registry reference: "
                                                          f"{flags.get('--tag')}")
            check(len(positional) == 1, "builds submit needs exactly one source directory")

        if verb == ("run", "jobs", "deploy"):
            for flag, value in (("--tasks", "1"), ("--parallelism", "1"), ("--max-retries", "0"),
                                ("--cpu", "1"), ("--memory", "2Gi"), ("--task-timeout", "3600")):
                check(flags.get(flag) == value, f"run jobs deploy: {flag} should be {value}, found {flags.get(flag)}")
            image = flags.get("--image", "")
            check("@sha256:" in image, "run jobs deploy must pin the image by digest, not by a mutable tag")
            check("sha256:<resolved-at-apply>" in image,
                  "run jobs deploy should show the apply-time digest placeholder in a plan")
            env_vars = flags.get("--set-env-vars", "")
            for required in ("AQR_STATE_BUCKET=", "AQR_WORK_DIR=/state", "AQR_COLLECTOR_DIR=/app/cloud/collector",
                             "AQR_RESTORE_PROFILE=bounded", "AQR_IMAGE_DIGEST=sha256:"):
                check(required in env_vars, f"run jobs deploy: environment is missing {required}")

        if verb == ("scheduler", "jobs", "create") or verb == ("scheduler", "jobs", "update"):
            check(flags.get("--schedule") == "30 19 * * *", "the schedule must be 19:30")
            check(flags.get("--time-zone") == "Africa/Cairo", "the schedule must be in Africa/Cairo")
    return commands


def check_pilot_creates_no_scheduler(output: str) -> None:
    source = (DEPLOY / "deploy.sh").read_text(encoding="utf-8")
    check("scheduler jobs create" not in source,
          "deploy.sh mentions creating a scheduler; the pilot must be manual and the schedule belongs to cutover.sh")
    check("scheduler jobs update" not in source, "deploy.sh must not update a scheduler either")
    check("one manual live collection" in source and "offline-restore" in source,
          "the pilot must be one permitted live collection plus one offline restore")
    recorder = (DEPLOY / "record-pilot.sh").read_text(encoding="utf-8")
    check("executions_succeeded=2" not in recorder,
          "the pilot can no longer require two successful executions: the live PARTIAL exits 3")
    check("--image-digest" in recorder and "IMAGE_DIGEST" in recorder,
          "the pilot evidence must be bound to the exact image digest")
    # The check has to look at what a scheduler points at. The schedule is `aqr-daily-collection` and the job is
    # `aqr-daily-collector`, so matching the scheduler's own name can never find it.
    check("httpTarget.uri" in source, "deploy.sh should identify schedulers by their target, not by their name")
    for line in output.splitlines():
        check(not re.search(r"gcloud scheduler jobs (create|update)", line),
              f"the pilot plan creates a schedule: {line.strip()}")


# ---------------------------------------------------------------------------------------------------------------------
# 3. The upload manifest
# ---------------------------------------------------------------------------------------------------------------------
def expected_paths() -> set[str]:
    fixed = {
        "cloud/Dockerfile", "cloud/entrypoint.sh", "cloud/requirements.txt",
        "cloud/collector/collect.py", "cloud/collector/inspect_data.py",
        "cloud/collector/collect_documents.py", "cloud/collector/build_report.py",
        "cloud/collector/PROVENANCE.md", "cloud/mapping/egx_current_mapping.csv",
        "config/mubasher_units.json",
    }
    listed = run(["git", "ls-tree", "-r", "--name-only", "HEAD", "--", "src"])
    check(listed.returncode == 0, "git ls-tree failed")
    return fixed | {line for line in listed.stdout.splitlines() if line.strip()}


def git_bytes(path: str) -> bytes:
    result = subprocess.run(["git", "cat-file", "blob", f"HEAD:{path}"], cwd=ROOT, capture_output=True)
    check(result.returncode == 0, f"cannot read HEAD:{path}")
    return result.stdout


def check_manifest(evidence_dir: Path, head: str) -> dict:
    manifests = sorted(evidence_dir.glob("upload-manifest-*.tsv"))
    check(bool(manifests), "no upload manifest was written")

    def header_commit(path: Path) -> str | None:
        for line in path.read_text(encoding="utf-8").splitlines()[:6]:
            if line.startswith("# commit\t"):
                return line.split("\t", 1)[1]
        return None

    # Older reviewed commits keep their manifests as history. The currently staged tree must have exactly one manifest
    # for the commit the plan actually used; picking the newest filename silently allowed a stale manifest to pass.
    matching = [path for path in manifests if header_commit(path) == head]
    check(len(matching) == 1, f"expected one manifest for {head[:12]}, found {len(matching)} "
                              f"among {len(manifests)} recorded manifests")
    path = matching[0]
    rows: dict[str, tuple[int, str]] = {}
    commit = head
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# commit\t"):
            continue
        if line.startswith("#") or not line.strip():
            continue
        name, size, digest = line.split("\t")
        rows[name] = (int(size), digest)

    expected = expected_paths() | {"Dockerfile"}
    check(set(rows) == expected,
          f"manifest differs from the reviewed allowlist: "
          f"missing {sorted(expected - set(rows))[:5]}, extra {sorted(set(rows) - expected)[:5]}")

    total = 0
    for name, (size, digest) in rows.items():
        source = "cloud/Dockerfile" if name == "Dockerfile" else name
        blob = git_bytes(source)
        check(len(blob) == size, f"{name}: manifest says {size} bytes, git has {len(blob)}")
        check(hashlib.sha256(blob).hexdigest() == digest, f"{name}: sha256 does not match the commit")
        total += size

    check(rows["Dockerfile"][1] == rows["cloud/Dockerfile"][1],
          "the staged root Dockerfile is not byte-identical to cloud/Dockerfile")
    check(total < 32 * 1024 * 1024, f"the upload is {total} bytes, larger than expected for this image")
    return {"path": path, "files": len(rows), "bytes": total, "commit": commit}


# ---------------------------------------------------------------------------------------------------------------------
# 4. The image's needs against the upload list
# ---------------------------------------------------------------------------------------------------------------------
def check_image_inputs(manifest_rows: set[str]) -> None:
    dockerfile = (ROOT / "cloud" / "Dockerfile").read_text(encoding="utf-8")
    copies: list[tuple[str, str]] = []
    for line in dockerfile.splitlines():
        match = re.match(r"^COPY\s+(\S+)\s+(\S+)\s*$", line.strip())
        if match:
            copies.append((match.group(1), match.group(2)))
    check(bool(copies), "no COPY instructions found in the Dockerfile")

    for source, _ in copies:
        present = [row for row in manifest_rows if row == source or row.startswith(source + "/")]
        check(bool(present), f"Dockerfile copies {source}, which is not in the upload list")

    cli = (ROOT / "src" / "egxlab" / "ops" / "cloudjob" / "cli.py").read_text(encoding="utf-8")
    defaults = dict(re.findall(r'^(DEFAULT_[A-Z_]+) = "([^"]+)"', cli, flags=re.MULTILINE))
    for name in ("DEFAULT_COLLECTOR_DIR", "DEFAULT_MAPPING", "DEFAULT_WORK_DIR"):
        check(name in defaults, f"{name} is not defined in cli.py")

    # Resolve each container path back through the COPY map to a path in the upload list. A default that resolves to
    # nothing is a job that starts and immediately fails to find its own collector — the kind of mistake a dry run cannot
    # otherwise see.
    for name in ("DEFAULT_COLLECTOR_DIR", "DEFAULT_MAPPING"):
        container_path = defaults[name]
        mapped = None
        for source, dest in copies:
            if container_path == dest or container_path.startswith(dest.rstrip("/") + "/"):
                mapped = source + container_path[len(dest):]
                break
        check(mapped is not None, f"{name}={container_path} is not produced by any COPY in the Dockerfile")
        if name == "DEFAULT_COLLECTOR_DIR":
            check(any(row.startswith(mapped.rstrip("/") + "/") for row in manifest_rows),
                  f"{name}={container_path} maps to {mapped}, which is not in the upload list")

    check("USER aqr" in dockerfile, "the image should not run as root")
    check("ENTRYPOINT" in dockerfile and "entrypoint.sh" in dockerfile,
          "the image needs the entrypoint that maps arguments to the cloudjob CLI")


# ---------------------------------------------------------------------------------------------------------------------
# 5. The cutover gates
# ---------------------------------------------------------------------------------------------------------------------
def write_evidence(directory: Path, *, job: str, region: str, state: str, next_run: str, verdict: str,
                   persisted: str, project: str = "aqr-pilot-project", **overrides: str) -> tuple[Path, Path]:
    digest = "a" * 64
    values = {
        "pilot_mode": "one-live-one-offline", "job": job, "region": region,
        "image": f"{region}-docker.pkg.dev/{project}/aqr/{job}:1e5992cfa640",
        "image_digest": f"sha256:{digest}", "executions_found": "2", "live_collections": "1",
        "offline_restores": "1", "live_execution_counts_expected": "yes",
        "offline_execution_counts_expected": "yes", "live_pilot_accepted": "yes",
        "offline_pilot_accepted": "yes", "restored_db_generation_match": "yes",
        "restored_db_sha256_match": "yes", "restore_profile": "bounded", "restore_within_limit": "yes",
        "raw_archive_preserved": "yes", "raw_archive_skipped": "yes",
        "state_persisted": persisted, "verdict": verdict,
        "recorded_at_utc": "2026-11-16T00:00:00Z",
    }
    values.update(overrides)
    pilot = directory / "pilot.txt"
    pilot.write_text("".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8")
    windows = directory / "windows.txt"
    windows.write_text("\n".join([
        "task=EGX-Research-Collector-v1", f"state={state}", f"next_run={next_run}",
        "recorded_at_utc=2026-11-16T00:00:00Z",
    ]) + "\n", encoding="utf-8")
    return pilot, windows


def cutover(evidence: list[str]) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["AQR_PROJECT"] = "aqr-pilot-project"
    env["AQR_BUCKET"] = "aqr-pilot-bucket"
    return run([bash(), str(DEPLOY / "cutover.sh"), "--plan", *evidence], env=env)


def check_cutover(tmp: Path) -> None:
    source = (DEPLOY / "cutover.sh").read_text(encoding="utf-8")
    check("scheduler jobs create" in source, "cutover.sh must be the script that creates the schedule")
    check("expected exactly one scheduler" in source, "cutover.sh must verify that exactly one scheduler exists")
    check("httpTarget.uri" in source, "cutover.sh must count schedulers by target URI, not by name")
    for required in ("image_digest", "live_collections=1", "offline_restores=1", "live_pilot_accepted=yes",
                     "offline_pilot_accepted=yes", "restored_db_generation_match=yes",
                     "restored_db_sha256_match=yes", "restore_profile=bounded", "restore_within_limit=yes",
                     "raw_archive_preserved=yes", "raw_archive_skipped=yes"):
        check(required in source, f"cutover.sh does not gate on {required}")

    bare = cutover([])
    check(bare.returncode != 0, "cutover.sh ran without any evidence")
    check("--pilot-evidence" in bare.stderr, "cutover.sh should say what it is missing")

    good_dir = tmp / "good"
    good_dir.mkdir()
    pilot, windows = write_evidence(good_dir, job="aqr-daily-collector", region="europe-west1",
                                    state="Disabled", next_run="none", verdict="PASS", persisted="yes")
    result = cutover([f"--pilot-evidence={pilot}", f"--windows-evidence={windows}"])
    check(result.returncode == 0, f"cutover.sh refused valid evidence\n{result.stdout}\n{result.stderr}")
    check("scheduler jobs create" in result.stdout, "the cutover plan does not create the schedule")

    bad_dir = tmp / "bad"
    bad_dir.mkdir()
    pilot, windows = write_evidence(bad_dir, job="aqr-daily-collector", region="europe-west1",
                                    state="Ready", next_run="2026-11-16T17:30:00Z", verdict="PASS", persisted="yes")
    result = cutover([f"--pilot-evidence={pilot}", f"--windows-evidence={windows}"])
    check(result.returncode != 0, "cutover.sh accepted a Windows task that is still enabled")
    check("not disabled" in result.stderr, "cutover.sh should name the Windows task as the reason")

    failures = [
        ("failed", {"verdict": "FAIL"}),
        ("digest", {"image_digest": ""}),
        ("live", {"live_pilot_accepted": "no"}),
        ("generation", {"restored_db_generation_match": "no"}),
        ("hash", {"restored_db_sha256_match": "no"}),
        ("unbounded", {"restore_profile": "full", "restore_within_limit": "no"}),
        ("archive", {"raw_archive_preserved": "no"}),
        ("raw-skip", {"raw_archive_skipped": "no"}),
    ]
    for name, overrides in failures:
        directory = tmp / name
        directory.mkdir()
        values = {"job": "aqr-daily-collector", "region": "europe-west1", "state": "Disabled",
                  "next_run": "none", "verdict": "PASS", "persisted": "yes"}
        values.update(overrides)
        pilot, windows = write_evidence(directory, **values)
        result = cutover([f"--pilot-evidence={pilot}", f"--windows-evidence={windows}"])
        check(result.returncode != 0, f"cutover.sh accepted {name} evidence")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    try:
        check_syntax()
        print("ok   scripts parse")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            output, head = plan_output(tmp / "evidence")
            commands = check_commands(output)
            print(f"ok   {len(commands)} commands, one build mode, every flag belongs to its command")

            check_pilot_creates_no_scheduler(output)
            print("ok   the pilot creates no scheduler")

            manifest = check_manifest(tmp / "evidence", head)
            print(f"ok   manifest {manifest['files']} files / {manifest['bytes']} bytes from {manifest['commit'][:12]}")

            check_image_inputs(set(expected_paths()) | {"Dockerfile"})
            print("ok   the image only needs files that are in the manifest")

            check_cutover(tmp)
            print("ok   the cutover refuses to run until the pilot passed and the task is disabled")

            if args.verbose:
                for line in commands:
                    print("     " + line.strip())
    except Failure as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
