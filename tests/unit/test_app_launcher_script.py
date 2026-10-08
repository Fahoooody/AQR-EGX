"""The Windows launcher (scripts/egx_app.ps1) forwards the data-folder options to the application (audit F6). The real
script runs from a temporary copy with a stub "Python" that only records the arguments it was given; nothing is
started, built or collected, and no port is opened."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# egx_app.cmd (the shortcut) uses Windows PowerShell 5.1; PowerShell 7 is checked too when installed
SHELLS = [s for s in (shutil.which("powershell"), shutil.which("pwsh")) if s]
pytestmark = pytest.mark.skipif(not SHELLS or os.name != "nt", reason="needs PowerShell on Windows")


@pytest.fixture(params=SHELLS or [None], ids=lambda s: Path(s).stem if s else "none")
def shell(request):
    return request.param

STUB = """@echo off
if "%~1"=="-c" (
  echo python-ok
  exit /b 0
)
>"%~dp0args.txt" (for %%A in (%*) do @echo %%~A)
exit /b 0
"""


@pytest.fixture
def launcher(tmp_path):
    root = tmp_path / "egx app"                                   # a space in the path, as on many Windows profiles
    (root / "scripts").mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / "egx_app.ps1", root / "scripts" / "egx_app.ps1")
    (root / "web" / "dist").mkdir(parents=True)
    (root / "web" / "dist" / "index.html").write_text("<!doctype html>", encoding="utf-8")   # no build is attempted
    stub = tmp_path / "stub python" / "python.cmd"
    stub.parent.mkdir()
    stub.write_text(STUB, encoding="ascii")
    return root, stub


def run(launcher, shell, *args):
    root, stub = launcher
    env = {k: v for k, v in os.environ.items() if not k.startswith("EGXLAB_")}
    env["EGXLAB_PYTHON"] = str(stub)
    # input is redirected (no person at the console), so the launcher must never wait for Enter here
    p = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(root / "scripts" / "egx_app.ps1"), *args],
                       capture_output=True, text=True, env=env, timeout=120, stdin=subprocess.DEVNULL)
    recorded = stub.parent / "args.txt"
    return p, (recorded.read_text(encoding="utf-8", errors="replace").split("\n") if recorded.exists() else None)


def after_app(argv):
    argv = [x.strip() for x in argv if x.strip()]
    return argv[argv.index("app") + 1:], argv[:argv.index("app")]


def test_the_staging_bridge_and_collector_folders_are_forwarded_after_the_app_command(launcher, shell, tmp_path):
    staging, bridge, collector, home = (tmp_path / "data dir" / n for n in ("review home", "bridge home", "collector", "app"))
    p, argv = run(launcher, shell, "-Mode", "real", "-HomeDir", str(home), "-StagingHome", str(staging), "-BridgeHome", str(bridge),
                  "-CollectorRoot", str(collector), "-Port", "8799", "-NoBrowser")
    assert p.returncode == 0, p.stdout + p.stderr
    app_args, global_args = after_app(argv)
    assert global_args[-4:] == ["--mode", "real", "--home", str(home)]
    rest = [x for x in app_args if x != "--no-browser"]
    assert dict(zip(rest[::2], rest[1::2])) == {"--port": "8799", "--staging-home": str(staging),
                                                 "--bridge-home": str(bridge), "--collector-root": str(collector)}
    assert "--no-browser" in app_args


def test_folders_that_are_not_given_are_not_invented(launcher, shell):
    p, argv = run(launcher, shell, "-Mode", "demo", "-Port", "8798", "-NoBrowser")
    assert p.returncode == 0, p.stdout + p.stderr
    app_args, _ = after_app(argv)
    assert not {"--staging-home", "--bridge-home", "--collector-root"} & set(app_args)


def test_unknown_unix_style_options_are_rejected_not_silently_ignored(launcher, shell):
    """The earlier instruction `egx_app.cmd --staging-home ...` was unsupported; the launcher must not start as if the
    folder had been accepted."""
    p, argv = run(launcher, shell, "--staging-home", "C:\\somewhere", "-NoBrowser")
    assert p.returncode != 0 and argv is None


FAILING = """@echo off
if "%~1"=="-c" (
  echo python-ok
  exit /b 0
)
echo Port 8799 already serves this home with different data folders than requested. It was left running. 1>&2
exit /b 3
"""


def test_a_refused_start_keeps_its_exit_code_and_says_the_interface_stopped(launcher, shell):
    """When the program refuses to start (for example another interface serves other folders on the port), a double-clicked
    window would otherwise close before the message can be read: the launcher says it stopped, keeps the exit code, and
    waits for Enter only when a person is at the console (review of the F6 repair)."""
    _, stub = launcher
    stub.write_text(FAILING, encoding="ascii")
    p, _ = run(launcher, shell, "-Mode", "real", "-Port", "8799", "-NoBrowser")
    assert p.returncode == 3, p.stdout + p.stderr
    assert "stopped" in p.stdout and "exit code 3" in p.stdout and "message above" in p.stdout
