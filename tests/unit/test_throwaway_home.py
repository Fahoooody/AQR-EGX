"""The sample/evidence scripts may only reset marked throwaway homes; real data homes are never touched."""
import hashlib
import runpy
import sys
from pathlib import Path

import pytest

from egxlab.config import ROOT
from egxlab.ops.throwaway_home import MARKER, UnsafeHomeError, check_resettable, new_home, prepare_home, reset_home

SCRIPT = ROOT / "scripts" / "real_sample" / "run_pilot_report.py"


def _portfolio(tmp_path: Path) -> Path:
    home = tmp_path / "my_portfolio"
    (home / "reports" / "real").mkdir(parents=True)
    (home / "egxlab.sqlite").write_bytes(b"SQLite format 3\x00 owner ledger")
    (home / "reports" / "real" / "rep_1.md").write_text("actual report", encoding="utf-8")
    return home


def _snapshot(d: Path) -> dict[str, str]:
    return {str(p.relative_to(d)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.rglob("*")) if p.is_file()}


def test_existing_portfolio_directory_is_never_deleted_by_the_sample_script(tmp_path, monkeypatch):
    home = _portfolio(tmp_path)
    before = _snapshot(home)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), str(tmp_path / "no_pilot"), "--home", str(home), "--out", str(tmp_path / "out")])
    with pytest.raises(UnsafeHomeError, match="without the .* marker"):
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert _snapshot(home) == before


def test_configured_data_home_and_repository_are_refused(tmp_path, monkeypatch):
    home = _portfolio(tmp_path)
    (home / MARKER).write_text('{"purpose": "pilot-report"}', encoding="utf-8")    # even a forged marker does not help
    monkeypatch.setenv("EGXLAB_HOME", str(home))
    for target in (home, home / "reports", home.parent, ROOT, ROOT / "data", ROOT / "data" / "pilot_real_home", Path.home()):
        with pytest.raises(UnsafeHomeError):
            check_resettable(target, "pilot-report")
    assert (home / "egxlab.sqlite").exists()


def test_default_is_a_new_marked_temporary_directory():
    a, b = prepare_home(None, "pilot-report"), prepare_home(None, "pilot-report")
    assert a != b and (a / MARKER).exists() and list(a.iterdir()) == [a / MARKER]


def test_marked_home_of_same_purpose_can_be_reset_others_cannot(tmp_path):
    h = reset_home(tmp_path / "throwaway", "pilot-report")            # new path: created and marked
    (h / "egxlab.sqlite").write_text("x", encoding="utf-8")
    reset_home(h, "pilot-report")
    assert not (h / "egxlab.sqlite").exists() and (h / MARKER).exists()
    with pytest.raises(UnsafeHomeError, match="marked for"):
        reset_home(h, "selfcheck")
    other = tmp_path / "unmarked"
    other.mkdir()
    (other / "notes.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(UnsafeHomeError):
        reset_home(other, "pilot-report")
    assert (other / "notes.txt").read_text(encoding="utf-8") == "keep"


def test_symlinked_home_is_refused(tmp_path):
    target = new_home("pilot-report")
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as e:          # Windows without Developer Mode / SeCreateSymbolicLinkPrivilege (WinError 1314)
        pytest.skip(f"cannot create a symlink here: {e}")
    with pytest.raises(UnsafeHomeError, match="symlink"):
        reset_home(link, "pilot-report")
    assert (target / MARKER).exists()
