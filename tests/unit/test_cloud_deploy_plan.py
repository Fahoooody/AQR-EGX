"""The deployment plan has to be correct before anyone spends money on it.

These tests do not contact Google Cloud. `cloud/deploy/verify-plan.py` is the real check — it parses every command the
plan prints, resolves the container paths through the Dockerfile's COPY instructions, and exercises the cutover gate. The
tests here run it, and guard the two container paths that would otherwise fail at run time rather than at build time.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from egxlab.ops.cloudjob import cli

ROOT = Path(__file__).resolve().parents[2]
VERIFIER = ROOT / "cloud" / "deploy" / "verify-plan.py"


def _posix_shell() -> str | None:
    """Git Bash, not the WSL launcher that `bash` often resolves to on Windows."""
    for candidate in (os.environ.get("AQR_BASH"),
                      r"C:\Program Files\Git\bin\bash.exe", r"C:\Program Files (x86)\Git\bin\bash.exe",
                      r"C:\Program Files\Git\usr\bin\bash.exe", shutil.which("bash")):
        if candidate and "system32" not in candidate.lower() and Path(candidate).is_file():
            return candidate
    return None


def test_deployment_plan_passes_the_offline_verifier() -> None:
    shell = _posix_shell()
    if shell is None or shutil.which("git") is None:
        pytest.skip("the plan verifier needs a POSIX shell and git")
    env = dict(os.environ, AQR_BASH=shell)
    result = subprocess.run([sys.executable, str(VERIFIER)], cwd=ROOT, capture_output=True, text=True, env=env)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"


def test_container_paths_are_where_the_image_puts_them() -> None:
    """The image copies `cloud/` to /app/cloud, so the collector is not at /app/collector.

    This is not pedantry: the first cloud execution would start, look for collect.py in a directory that does not exist,
    and report a failure that looks like a missing file rather than a wrong constant.
    """
    assert cli.DEFAULT_COLLECTOR_DIR == "/app/cloud/collector"
    assert cli.DEFAULT_MAPPING == "/app/cloud/mapping/egx_current_mapping.csv"


def test_every_container_path_is_produced_by_a_copy() -> None:
    dockerfile = (ROOT / "cloud" / "Dockerfile").read_text(encoding="utf-8")
    copies = [(line.split()[1], line.split()[2]) for line in dockerfile.splitlines()
              if line.strip().startswith("COPY ") and len(line.split()) == 3]
    for container_path in (cli.DEFAULT_COLLECTOR_DIR, cli.DEFAULT_MAPPING):
        assert any(container_path == dest or container_path.startswith(dest.rstrip("/") + "/")
                   for _, dest in copies), f"{container_path} is not produced by any COPY"


def test_the_pilot_script_cannot_create_a_schedule() -> None:
    """The pilot is manual. A scheduler created during setup would fire whether or not the pilot passed."""
    source = (ROOT / "cloud" / "deploy" / "deploy.sh").read_text(encoding="utf-8")
    assert "scheduler jobs create" not in source
    assert "scheduler jobs update" not in source
    assert "one manual live collection" in source
    assert "offline-restore" in source
    cutover = (ROOT / "cloud" / "deploy" / "cutover.sh").read_text(encoding="utf-8")
    assert "scheduler jobs create" in cutover
    for gate in ("live_collections=1", "offline_restores=1", "image_digest", "restored_db_generation_match=yes",
                 "restored_db_sha256_match=yes", "restore_profile=bounded", "raw_archive_skipped=yes"):
        assert gate in cutover, f"the cutover gate does not check {gate}"
