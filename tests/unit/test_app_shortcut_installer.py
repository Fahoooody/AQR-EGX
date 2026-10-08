"""The shortcut installer (scripts/install_app_shortcut.ps1) can reproduce a tested launch of scripts/egx_app.cmd (audit R2):
it forwards -HomeDir, -Port, -StagingHome, -BridgeHome and -CollectorRoot into the shortcut's Arguments, quotes them so
they survive cmd.exe and PowerShell -File, refuses values it cannot quote safely, and never overwrites a file it did not
make itself.

Everything runs from a temporary copy of the real scripts (the path has a space, as on many Windows profiles) into a
temporary destination folder, never the real Desktop. The launcher is started with a stub "Python" that only records the
arguments it was given; nothing is built, collected or listened on, and no scheduled task or Windows setting is touched."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
# the installer is checked under Windows PowerShell 5.1 and under PowerShell 7 when installed
SHELLS = [s for s in (shutil.which("powershell"), shutil.which("pwsh")) if s]
pytestmark = pytest.mark.skipif(not SHELLS or os.name != "nt", reason="needs PowerShell on Windows")

DESCRIPTION = "EGX Quant Lab: local browser interface on 127.0.0.1 (manual execution only; places no orders)"
LEFT_UNCHANGED = ("already exists and was not made by this installer for this folder; it was left unchanged. "
                  "Choose another -Name or remove it yourself.")


@pytest.fixture(params=SHELLS or [None], ids=lambda s: Path(s).stem if s else "none")
def shell(request):
    return request.param


# The stub "python" of test_app_launcher_script.py, except that it hands the arguments to a recorder written in Python so
# that non-ASCII letters are recorded exactly (a batch file would write them in the console's code page).
STUB = """@echo off
if "%~1"=="-c" (
  echo python-ok
  exit /b 0
)
"{python}" "%~dp0record_args.py" %*
exit /b %ERRORLEVEL%
"""
RECORDER = """import json, pathlib, sys
pathlib.Path(__file__).with_name("args.json").write_text(json.dumps(sys.argv[1:]), encoding="ascii")
"""


def build_repo(base: Path) -> SimpleNamespace:
    """A fake repository holding the real installer and the real launcher scripts."""
    scripts = base / "scripts"
    scripts.mkdir(parents=True)
    for name in ("install_app_shortcut.ps1", "egx_app.ps1", "egx_app.cmd"):
        shutil.copy2(ROOT / "scripts" / name, scripts / name)
    (base / "web" / "dist").mkdir(parents=True)
    (base / "web" / "dist" / "index.html").write_text("<!doctype html>", encoding="utf-8")   # no build is attempted
    return SimpleNamespace(root=base, installer=scripts / "install_app_shortcut.ps1", cmd=scripts / "egx_app.cmd")


@pytest.fixture
def repo(tmp_path):
    r = build_repo(tmp_path / "egx app")
    stub_dir = tmp_path / "stub python"
    stub_dir.mkdir()
    r.stub = stub_dir / "python.cmd"
    r.stub.write_text(STUB.format(python=sys.executable), encoding="ascii")
    (stub_dir / "record_args.py").write_text(RECORDER, encoding="ascii")
    r.recorded = stub_dir / "args.json"
    r.dest = tmp_path / "shortcut folder"
    r.dest.mkdir()
    r.tmp = tmp_path
    return r


def install(repo, shell, *args, destination=None, installer=None):
    dest = repo.dest if destination is None else destination
    script = repo.installer if installer is None else installer
    return subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Destination", str(dest), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL)


def squash(text: str) -> str:
    """A refusal is a PowerShell error: Windows PowerShell wraps it at the console width, PowerShell 7 adds colour codes and
    a `|` margin. Compare the words only: without colour codes, white space and `|`."""
    return re.sub(r"[\s|]+", "", re.sub(r"\x1b\[[0-9;]*m", "", text))


READ = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:EGX_LNK); "
        "$o = [ordered]@{TargetPath=$s.TargetPath; Arguments=$s.Arguments; WorkingDirectory=$s.WorkingDirectory; "
        "Description=$s.Description; WindowStyle=$s.WindowStyle}; "
        "[IO.File]::WriteAllText($env:EGX_OUT, ($o | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))")
MAKE = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:EGX_LNK); $s.TargetPath = $env:EGX_TARGET; "
        "$s.Arguments = $env:EGX_ARGS; $s.Description = $env:EGX_DESC; $s.Save()")


def powershell(shell, script, repo, **env_extra):
    env = dict(os.environ, **env_extra)
    p = subprocess.run([shell, "-NoProfile", "-Command", script], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, timeout=120, stdin=subprocess.DEVNULL)
    assert p.returncode == 0, p.stdout + p.stderr


def read_shortcut(shell, repo, lnk) -> dict:
    out = repo.tmp / "readback.json"
    out.unlink(missing_ok=True)
    powershell(shell, READ, repo, EGX_LNK=str(lnk), EGX_OUT=str(out))
    return json.loads(out.read_text(encoding="utf-8"))


def make_shortcut(shell, repo, lnk, target, arguments="-x", description="made by someone else"):
    powershell(shell, MAKE, repo, EGX_LNK=str(lnk), EGX_TARGET=str(target), EGX_ARGS=arguments, EGX_DESC=description)
    assert Path(lnk).is_file()


def launch(repo, info):
    """Run what Windows runs for the shortcut: the target through cmd.exe with the stored Arguments, input redirected. The
    stub records what the launcher finally hands to Python (None when it never got that far)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("EGXLAB_")}
    env["EGXLAB_PYTHON"] = str(repo.stub)
    repo.recorded.unlink(missing_ok=True)
    # cmd.exe /s /c strips the outer quotes, as the shell does when it starts a .cmd target
    command = f'cmd.exe /d /s /c ""{info["TargetPath"]}" {info["Arguments"]}"'
    p = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                       cwd=info["WorkingDirectory"], timeout=180, stdin=subprocess.DEVNULL)
    assert p.returncode == 0, p.stdout + p.stderr
    return json.loads(repo.recorded.read_text(encoding="ascii")) if repo.recorded.exists() else None


def folders(tmp: Path) -> dict:
    """Four folders (they need not exist) with spaces and characters that are special to cmd.exe or PowerShell."""
    return {
        "home": str(tmp / "red & blue (copy)" / "home 'a'"),
        "staging": str(tmp / "r\u00e9sum\u00e9 data" / "review expansion (v1)"),
        "bridge": str(tmp / "bridge & collector's home"),
        "collector": str(tmp / "collector (x) & y" / "data"),
    }


def test_all_options_are_forwarded_quoted_and_reach_the_launcher_exactly(repo, shell):
    f = folders(repo.tmp)
    p = install(repo, shell, "-Mode", "real", "-HomeDir", f["home"], "-Port", "8799", "-StagingHome", f["staging"],
                "-BridgeHome", f["bridge"], "-CollectorRoot", f["collector"])
    assert p.returncode == 0, p.stdout + p.stderr
    lnk = repo.dest / "EGX Quant Lab (real).lnk"
    info = read_shortcut(shell, repo, lnk)
    assert info["Arguments"] == (f'-Mode real -HomeDir "{f["home"]}" -Port 8799 -StagingHome "{f["staging"]}" '
                                 f'-BridgeHome "{f["bridge"]}" -CollectorRoot "{f["collector"]}"')
    argv = launch(repo, info)
    assert argv == ["-m", "egxlab.cli", "--mode", "real", "--home", f["home"], "app", "--port", "8799",
                    "--staging-home", f["staging"], "--bridge-home", f["bridge"], "--collector-root", f["collector"]]


def test_a_trailing_backslash_cannot_swallow_the_closing_quote_and_a_drive_root_keeps_its_backslash(repo, shell):
    """`"C:\\some folder\\"` would escape the closing quote (and Windows PowerShell 5.1 mangles such a value when the launcher
    passes it on to Python), so the trailing separator of a folder is dropped; a drive root cannot lose it."""
    home, bridge = str(repo.tmp / "home dir"), str(repo.tmp / "bridge dir")
    p = install(repo, shell, "-HomeDir", home + "\\", "-StagingHome", "C:\\", "-BridgeHome", bridge + "\\/\\", "-Port", "8798")
    assert p.returncode == 0, p.stdout + p.stderr
    info = read_shortcut(shell, repo, repo.dest / "EGX Quant Lab.lnk")
    assert info["Arguments"] == f'-HomeDir "{home}" -Port 8798 -StagingHome "C:\\\\" -BridgeHome "{bridge}"'
    assert launch(repo, info) == ["-m", "egxlab.cli", "--home", home, "app", "--port", "8798", "--staging-home", "C:\\",
                                  "--bridge-home", bridge]


@pytest.mark.parametrize("value", ["C:/data/home folder", "\\\\file server\\share\\home folder", "\\\\?\\C:\\data\\home folder"],
                         ids=["forward-slashes", "unc", "extended-length"])
def test_other_absolute_path_forms_are_accepted_without_the_folder_existing(repo, shell, value):
    p = install(repo, shell, "-BridgeHome", value)
    assert p.returncode == 0, p.stdout + p.stderr
    assert read_shortcut(shell, repo, repo.dest / "EGX Quant Lab.lnk")["Arguments"] == f'-BridgeHome "{value}"'


def test_only_mode_given_keeps_todays_arguments_and_invents_no_folder_options(repo, shell):
    p = install(repo, shell, "-Mode", "real")
    assert p.returncode == 0, p.stdout + p.stderr
    info = read_shortcut(shell, repo, repo.dest / "EGX Quant Lab (real).lnk")
    assert info["Arguments"] == "-Mode real"
    assert launch(repo, info) == ["-m", "egxlab.cli", "--mode", "real", "app", "--port", "8765"]


def test_no_options_gives_no_arguments(repo, shell):
    p = install(repo, shell)
    assert p.returncode == 0, p.stdout + p.stderr
    info = read_shortcut(shell, repo, repo.dest / "EGX Quant Lab.lnk")
    assert info["Arguments"] == ""
    assert launch(repo, info) == ["-m", "egxlab.cli", "app", "--port", "8765"]


def test_the_shortcut_still_starts_minimised_in_the_repository_root_and_only_a_lnk_is_written(repo, shell):
    f = folders(repo.tmp)
    p = install(repo, shell, "-Mode", "real", "-HomeDir", f["home"])
    assert p.returncode == 0, p.stdout + p.stderr
    assert os.listdir(repo.dest) == ["EGX Quant Lab (real).lnk"]
    info = read_shortcut(shell, repo, repo.dest / "EGX Quant Lab (real).lnk")
    assert os.path.normcase(info["TargetPath"]) == os.path.normcase(str(repo.cmd))
    assert os.path.normcase(info["WorkingDirectory"]) == os.path.normcase(str(repo.root))
    assert info["Description"] == DESCRIPTION
    assert info["WindowStyle"] == 7


# ----------------------------------------------------------------------------------------------------------- refusals
REFUSED = [
    # (id, arguments, fragments that the message must contain)
    ("quote-in-home", ["-HomeDir", 'C:\\data\\a"b'], ["-HomeDir", "doublequote"]),
    ("quote-in-staging", ["-StagingHome", 'C:\\data\\"x'], ["-StagingHome", "doublequote"]),
    ("percent-in-bridge", ["-BridgeHome", "C:\\data\\%PATH%"], ["-BridgeHome", "percentsign"]),
    ("percent-in-collector", ["-CollectorRoot", "C:\\100%\\data"], ["-CollectorRoot", "percentsign"]),
    ("newline-in-home", ["-HomeDir", "C:\\data\nmore"], ["-HomeDir", "controlcharacter"]),
    ("tab-in-staging", ["-StagingHome", "C:\\data\tmore"], ["-StagingHome", "controlcharacter"]),
    ("relative-home", ["-HomeDir", "data\\home"], ["-HomeDir", "fullpath"]),
    ("dot-relative-staging", ["-StagingHome", ".\\staging"], ["-StagingHome", "fullpath"]),
    ("drive-relative-bridge", ["-BridgeHome", "C:data"], ["-BridgeHome", "fullpath"]),
    ("rooted-without-drive-collector", ["-CollectorRoot", "\\data"], ["-CollectorRoot", "fullpath"]),
    ("unc-without-share", ["-HomeDir", "\\\\server"], ["-HomeDir", "fullpath"]),
    ("port-below-range", ["-Port", "1023"], ["Port"]),
    ("port-80", ["-Port", "80"], ["Port"]),
    ("port-zero", ["-Port", "0"], ["Port"]),
    ("port-above-range", ["-Port", "65536"], ["Port"]),
    ("port-not-a-number", ["-Port", "abc"], ["Port"]),
    ("unix-style-option", ["--staging-home", "C:\\data\\staging"], ["staging-home"]),
    ("stray-positional-value", ["C:\\data\\staging"], ["C:\\data\\staging"]),
    ("unknown-mode", ["-Mode", "live"], ["Mode"]),
]


@pytest.mark.parametrize("arguments,fragments", [pytest.param(a, m, id=i) for i, a, m in REFUSED])
def test_values_that_cannot_be_quoted_safely_and_unknown_options_are_refused_and_nothing_is_written(repo, shell, arguments, fragments):
    p = install(repo, shell, *arguments)
    assert p.returncode != 0, p.stdout + p.stderr
    assert os.listdir(repo.dest) == []
    text = squash(p.stdout + p.stderr)
    for fragment in fragments:
        assert squash(fragment) in text, (fragment, p.stdout + p.stderr)


def test_one_bad_value_among_good_ones_writes_nothing(repo, shell):
    f = folders(repo.tmp)
    p = install(repo, shell, "-Mode", "real", "-HomeDir", f["home"], "-StagingHome", f["staging"], "-BridgeHome", 'C:\\data\\a"b')
    assert p.returncode != 0
    assert os.listdir(repo.dest) == []


def test_a_missing_destination_folder_is_still_refused(repo, shell):
    p = install(repo, shell, destination=repo.tmp / "no such folder")
    assert p.returncode != 0
    assert squash("Destination folder not found") in squash(p.stdout + p.stderr), p.stdout + p.stderr
    assert not (repo.tmp / "no such folder").exists()


# --------------------------------------------------------------------------------------------------------------- -Name
def test_name_chooses_the_file_name_so_several_shortcuts_can_coexist(repo, shell):
    f = folders(repo.tmp)
    p1 = install(repo, shell, "-Name", "EGX Review (real)", "-Mode", "real", "-HomeDir", f["home"])
    p2 = install(repo, shell, "-Name", "EGX Demo", "-Mode", "demo")
    assert p1.returncode == 0 and p2.returncode == 0, p1.stdout + p1.stderr + p2.stdout + p2.stderr
    assert sorted(os.listdir(repo.dest)) == ["EGX Demo.lnk", "EGX Review (real).lnk"]
    assert read_shortcut(shell, repo, repo.dest / "EGX Review (real).lnk")["Arguments"] == f'-Mode real -HomeDir "{f["home"]}"'
    assert read_shortcut(shell, repo, repo.dest / "EGX Demo.lnk")["Arguments"] == "-Mode demo"


@pytest.mark.parametrize("name", ["a\\b", "a/b", "a:b", "a*b", 'a"b', "a?b", "a<b", "..\\up", "EGX.lnk", "EGX.LNK", "trailing.", "trailing ", "  ", ""],
                         ids=["backslash", "slash", "colon", "star", "quote", "question", "angle", "parent", "lnk", "LNK", "dot", "space", "blank", "empty"])
def test_a_name_that_is_not_a_plain_file_name_is_refused_and_nothing_is_written(repo, shell, name):
    p = install(repo, shell, "-Name", name)
    assert p.returncode != 0, p.stdout + p.stderr
    assert "-Name" in squash(p.stdout + p.stderr), p.stdout + p.stderr
    assert os.listdir(repo.dest) == []
    assert not (repo.tmp / "up.lnk").exists() and not (repo.root / "up.lnk").exists()


# --------------------------------------------------------------------------------------- existing files are never guessed
def snapshot(path: Path):
    return path.read_bytes(), path.stat().st_mtime_ns


def assert_refused_and_unchanged(repo, p, before, lnk):
    assert p.returncode != 0, p.stdout + p.stderr
    assert squash(LEFT_UNCHANGED) in squash(p.stdout + p.stderr), p.stdout + p.stderr
    assert snapshot(lnk) == before
    assert os.listdir(repo.dest) == [lnk.name]


FOREIGN = {
    "other-program": dict(target="C:\\Windows\\notepad.exe", description="my own notepad"),
    "installer-description-but-other-target": dict(target="C:\\Windows\\notepad.exe", description=DESCRIPTION),
    "installer-target-but-other-description": dict(target="REPO_CMD", description="a shortcut somebody edited"),
}


@pytest.mark.parametrize("kind", list(FOREIGN))
@pytest.mark.parametrize("name_args", [[], ["-Name", "My EGX"]], ids=["default-name", "custom-name"])
def test_an_existing_shortcut_not_made_by_this_installer_for_this_folder_is_left_unchanged(repo, shell, kind, name_args):
    lnk = repo.dest / (f"{name_args[1]}.lnk" if name_args else "EGX Quant Lab (real).lnk")
    spec = FOREIGN[kind]
    make_shortcut(shell, repo, lnk, str(repo.cmd) if spec["target"] == "REPO_CMD" else spec["target"], description=spec["description"])
    before = snapshot(lnk)
    p = install(repo, shell, "-Mode", "real", "-HomeDir", str(repo.tmp / "home dir"), *name_args)
    assert_refused_and_unchanged(repo, p, before, lnk)


@pytest.mark.parametrize("content", [b"this is not a shortcut at all", b"", b"L\x00\x00\x00\x01\x14\x02\x00truncated"],
                         ids=["plain-text", "empty", "truncated-header"])
def test_a_plain_file_with_the_shortcut_name_is_left_unchanged(repo, shell, content):
    lnk = repo.dest / "EGX Quant Lab (real).lnk"
    lnk.write_bytes(content)
    before = snapshot(lnk)
    p = install(repo, shell, "-Mode", "real")
    assert_refused_and_unchanged(repo, p, before, lnk)


def test_a_folder_with_the_shortcut_name_is_left_unchanged(repo, shell):
    folder = repo.dest / "EGX Quant Lab (real).lnk"
    folder.mkdir()
    (folder / "keep.txt").write_text("keep me", encoding="utf-8")
    p = install(repo, shell, "-Mode", "real")
    assert p.returncode != 0 and squash(LEFT_UNCHANGED) in squash(p.stdout + p.stderr), p.stdout + p.stderr
    assert (folder / "keep.txt").read_text(encoding="utf-8") == "keep me"
    assert os.listdir(repo.dest) == [folder.name]


def test_a_shortcut_made_by_this_installer_for_another_copy_of_the_repository_is_left_unchanged(repo, shell):
    other = build_repo(repo.tmp / "other copy")
    first = install(repo, shell, "-Mode", "real", installer=other.installer)
    assert first.returncode == 0, first.stdout + first.stderr
    lnk = repo.dest / "EGX Quant Lab (real).lnk"
    before = snapshot(lnk)
    p = install(repo, shell, "-Mode", "real", "-HomeDir", str(repo.tmp / "home dir"))
    assert_refused_and_unchanged(repo, p, before, lnk)


@pytest.mark.parametrize("variant", ["as-made", "upper-case-target", "longer-description"])
def test_a_shortcut_made_by_this_installer_for_this_folder_is_replaced_with_the_new_arguments(repo, shell, variant):
    lnk = repo.dest / "EGX Quant Lab (real).lnk"
    target = str(repo.cmd).upper() if variant == "upper-case-target" else str(repo.cmd)
    description = DESCRIPTION + " [older wording]" if variant == "longer-description" else DESCRIPTION
    make_shortcut(shell, repo, lnk, target, arguments='-Mode real -HomeDir "C:\\old home" -Port 9000', description=description)
    f = folders(repo.tmp)
    p = install(repo, shell, "-Mode", "real", "-StagingHome", f["staging"])
    assert p.returncode == 0, p.stdout + p.stderr
    assert os.listdir(repo.dest) == [lnk.name]
    info = read_shortcut(shell, repo, lnk)
    assert info["Arguments"] == f'-Mode real -StagingHome "{f["staging"]}"'          # nothing of the old arguments is left
    assert info["Description"] == DESCRIPTION
    assert os.path.normcase(info["TargetPath"]) == os.path.normcase(str(repo.cmd))
    assert os.path.normcase(info["WorkingDirectory"]) == os.path.normcase(str(repo.root))
    assert info["WindowStyle"] == 7


def test_running_the_installer_twice_with_the_same_name_updates_its_own_shortcut(repo, shell):
    f = folders(repo.tmp)
    assert install(repo, shell, "-Mode", "real", "-Port", "8801").returncode == 0
    p = install(repo, shell, "-Mode", "real", "-HomeDir", f["home"], "-Port", "8802")
    assert p.returncode == 0, p.stdout + p.stderr
    assert os.listdir(repo.dest) == ["EGX Quant Lab (real).lnk"]
    assert read_shortcut(shell, repo, repo.dest / "EGX Quant Lab (real).lnk")["Arguments"] == f'-Mode real -HomeDir "{f["home"]}" -Port 8802'
