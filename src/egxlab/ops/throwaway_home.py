"""Throwaway homes for sample and evidence runs, with a guarded reset.

A sample script must never delete a folder that holds real records. By default it gets a NEW temporary directory.
An explicit ``--home`` is reset only when all of these hold:

* the resolved path carries the marker file written when this module created it (``MARKER``) and the marker's
  purpose matches;
* it is not the repository root, the user's home directory, a filesystem root, or an ancestor of any of them;
* it is neither the configured data home (``EGXLAB_HOME`` / ``config/egxlab.toml`` / ``<repo>/data``), an ancestor
  of it, nor anything inside it;
* it is not a symlink (the resolved target is checked, and a symlinked home is refused outright).

A non-existent path is created and marked. An existing empty directory without a marker is adopted (marked). Any
other existing directory is refused, so an existing portfolio home is never touched.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from egxlab.config import ROOT, load_settings

MARKER = ".egxlab-throwaway-home"


class UnsafeHomeError(RuntimeError):
    pass


def _protected() -> tuple[list[Path], list[Path]]:
    """(directories that must not be reset or contain the target's ancestors, data homes whose insides are off-limits)."""
    data_homes = {(ROOT / "data").resolve()}
    try:
        data_homes.add(load_settings().home.resolve())     # the owner's configured data home (actual portfolio)
    except Exception:  # noqa: BLE001  config problems must not weaken the guard
        pass
    return sorted({ROOT.resolve(), Path.home().resolve()}), sorted(data_homes)


def _write_marker(path: Path, purpose: str) -> None:
    (path / MARKER).write_text(json.dumps({"purpose": purpose, "created_by": "egxlab.ops.throwaway_home"}), encoding="utf-8")


def new_home(purpose: str) -> Path:
    """A fresh, marked temporary directory (never an existing folder)."""
    p = Path(tempfile.mkdtemp(prefix=f"egxlab_{purpose}_")).resolve()
    _write_marker(p, purpose)
    return p


def check_resettable(path: Path, purpose: str) -> Path:
    """Return the resolved path if it may be reset for ``purpose``; raise ``UnsafeHomeError`` otherwise."""
    raw = Path(path).expanduser()
    if raw.is_symlink():
        raise UnsafeHomeError(f"{raw} is a symlink; refusing to reset it")
    p = raw.resolve()
    if p == Path(p.anchor):
        raise UnsafeHomeError(f"{p} is a filesystem root")
    roots, data_homes = _protected()
    for q in roots + data_homes:
        if p == q or p in q.parents:
            raise UnsafeHomeError(f"{p} is (or contains) a protected directory: {q}")
    for q in data_homes:
        if q in p.parents:
            raise UnsafeHomeError(f"{p} is inside the data home {q}; use a temporary directory")
    if not p.exists():
        return p
    if not p.is_dir():
        raise UnsafeHomeError(f"{p} exists and is not a directory")
    m = p / MARKER
    if not m.exists():
        if any(p.iterdir()):
            raise UnsafeHomeError(f"{p} is a non-empty directory without the {MARKER} marker; refusing to delete it")
        return p
    try:
        meta = json.loads(m.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise UnsafeHomeError(f"{m} is unreadable: {e}") from e
    if meta.get("purpose") != purpose:
        raise UnsafeHomeError(f"{p} is marked for {meta.get('purpose')!r}, not {purpose!r}")
    return p


def reset_home(path: Path, purpose: str) -> Path:
    """Guarded reset: delete a marked throwaway home of this purpose and recreate it empty and marked."""
    p = check_resettable(path, purpose)
    if p.exists():
        shutil.rmtree(p)
    p.mkdir(parents=True)
    _write_marker(p, purpose)
    return p


def prepare_home(path: str | os.PathLike | None, purpose: str) -> Path:
    return new_home(purpose) if path is None else reset_home(Path(path), purpose)


__all__ = ["MARKER", "UnsafeHomeError", "new_home", "check_resettable", "reset_home", "prepare_home"]
