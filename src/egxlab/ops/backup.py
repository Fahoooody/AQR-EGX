"""Coherent backups, independent checkpoints and verified restore.

* The SQLite database is copied with the SQLite online backup API, which gives a consistent
  snapshot even while a WAL writer is active. Copying the main file alone is not reliable.
* Reports, the registry and the content-addressed ``library/`` originals are copied file by file, and every
  file is hashed into ``manifest.json``. The library bytes are part of the backup because a document row
  whose original is gone is not a restore — ``library.verify`` on the restored home would report a gap.
* ``checkpoint`` appends the ledger chain head to a checkpoint log. Keep that log, or a
  signed copy, on an **independent** destination. The hash chain is tamper-evident only
  relative to checkpoints held elsewhere. It is not administrator-proof immutability.
* Encrypted off-machine copies use restic when the owner configures it
  (``RESTIC_REPOSITORY`` and ``RESTIC_PASSWORD_FILE``). Without that configuration, this module
  reports that no independent backup destination exists rather than pretending one does.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from egxlab.contracts import utcnow

COPY_DIRS = ("reports", "registry", "library", "candidate_evidence", "staging", "decisions")


@dataclass
class BackupResult:
    path: Path
    manifest: dict[str, Any]
    restic: str  # "not configured" | "ok: <snapshot>" | "failed: ..."


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ledger_head(db_path: Path) -> dict[str, Any]:
    conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT seq, chain_hash FROM ledger_events ORDER BY seq DESC LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        row = None
    finally:
        conn.close()
    return {"seq": row[0], "chain_hash": row[1]} if row else {"seq": 0, "chain_hash": "0" * 64}


def snapshot(home: Path, db_name: str, dest_root: Path, *, label: str | None = None) -> BackupResult:
    """Make a coherent snapshot of ``home/db_name`` plus artifact, evidence and registry folders under ``dest_root``."""
    home, dest_root = Path(home), Path(dest_root)
    src_db = home / db_name
    if not src_db.is_file():
        raise FileNotFoundError(f"source database not found: {src_db}")
    stamp = utcnow().strftime("%Y%m%dT%H%M%S%fZ")
    dest = dest_root / f"{label or 'backup'}-{stamp}"
    dest.mkdir(parents=True, exist_ok=False)
    src = sqlite3.connect(src_db)
    dst = sqlite3.connect(dest / db_name)
    try:
        src.backup(dst)  # online, consistent snapshot
    finally:
        dst.close()
        src.close()
    files: dict[str, str] = {db_name: _sha256(dest / db_name)}
    for d in COPY_DIRS:
        sd = home / d
        if sd.exists():
            for p in sorted(sd.rglob("*")):
                if p.is_file():
                    rel = p.relative_to(home)
                    (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest / rel)
                    files[rel.as_posix()] = _sha256(dest / rel)
    manifest = {
        "created_at": utcnow().isoformat(),
        "db_name": db_name,
        "files": files,
        "ledger_head": ledger_head(dest / db_name),
        "integrity_check": _integrity(dest / db_name),
    }
    raw_manifest = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    fd, tmp_path = tempfile.mkstemp(dir=dest, prefix=".manifest-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw_manifest)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, dest / "manifest.json")
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise
    return BackupResult(dest, manifest, _restic_backup(dest))


def _integrity(db: Path) -> str:
    p = Path(db)
    if not p.is_file():
        return "missing"
    if p.stat().st_size == 0:
        return "empty database file"
    try:
        conn = sqlite3.connect(f"file:{p.resolve().as_posix()}?mode=ro", uri=True)
        try:
            return conn.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.DatabaseError as e:
        return f"error: {e}"


def _restic_backup(path: Path) -> str:
    if not (os.environ.get("RESTIC_REPOSITORY") and (os.environ.get("RESTIC_PASSWORD_FILE") or os.environ.get("RESTIC_PASSWORD_COMMAND"))):
        return "not configured (no independent encrypted destination; set RESTIC_REPOSITORY and RESTIC_PASSWORD_FILE)"
    if shutil.which("restic") is None:
        return "not configured (restic executable not found)"
    try:
        out = subprocess.run(["restic", "backup", str(path), "--json", "--tag", "egxlab"], capture_output=True, text=True, timeout=1800)
    except Exception as e:  # pragma: no cover - environment dependent
        return f"failed: {e}"
    return "ok" if out.returncode == 0 else f"failed: {out.stderr.strip()[:300]}"


def _safe_rel(root: Path, rel: str) -> Path | None:
    if not isinstance(rel, str) or not rel or Path(rel).is_absolute():
        return None
    resolved_root = root.resolve()
    candidate = (resolved_root / rel).resolve()
    try:
        candidate.relative_to(resolved_root)
    except ValueError:
        return None
    return None if candidate == resolved_root else candidate


def verify(backup_dir: Path) -> list[str]:
    """Return a list of problems (empty = manifest hashes and SQLite integrity verified)."""
    backup_dir = Path(backup_dir)
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        return ["missing manifest.json"]
    try:
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ["unreadable manifest.json"]
    if not isinstance(m, dict) or not isinstance(m.get("db_name"), str) or not isinstance(m.get("files"), dict):
        return ["invalid manifest.json"]
    problems = []
    for rel, h in m["files"].items():
        p = _safe_rel(backup_dir, str(rel))
        if p is None:
            problems.append(f"invalid path {rel}")
        elif not p.is_file():
            problems.append(f"missing {rel}")
        elif _sha256(p) != h:
            problems.append(f"hash mismatch {rel}")
    db_name = m["db_name"]
    db_path = _safe_rel(backup_dir, db_name)
    if db_path is None:
        problems.append(f"invalid db_name {db_name}")
    elif not db_path.is_file():
        if db_name not in m["files"]:
            problems.append(f"missing {db_name}")
    elif _integrity(db_path) != "ok":
        problems.append("sqlite integrity_check failed")
    return problems


def restore(backup_dir: Path, target_home: Path) -> dict[str, Any]:
    """Restore into an EMPTY directory after verifying the manifest. Never overwrites."""
    backup_dir, target_home = Path(backup_dir), Path(target_home)
    problems = verify(backup_dir)
    if problems:
        raise RuntimeError(f"backup failed verification: {problems}")
    if target_home.exists() and any(target_home.iterdir()):
        raise RuntimeError(f"restore target {target_home} is not empty")
    target_home.mkdir(parents=True, exist_ok=True)
    m = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    for rel in m["files"]:
        src = _safe_rel(backup_dir, str(rel))
        dst = _safe_rel(target_home, str(rel))
        if src is None or dst is None:
            raise RuntimeError(f"unsafe manifest path: {rel!r}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return m


def memory_head(db_path: Path) -> dict[str, Any]:
    """Head of the research-memory hash chain (``research.memory``): its last seq and that entry's digest."""
    from egxlab.contracts import content_hash

    conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT payload FROM docs WHERE kind='ResearchMemoryEntry' "
                           "ORDER BY CAST(json_extract(payload,'$.seq') AS INTEGER) DESC LIMIT 1").fetchone()
    except sqlite3.OperationalError:
        row = None
    finally:
        conn.close()
    if not row:
        return {"memory_seq": 0, "memory_hash": "0" * 64}
    p = json.loads(row[0])
    return {"memory_seq": int(p["seq"]), "memory_hash": content_hash(p)}


def checkpoint(db_path: Path, checkpoint_log: Path, note: str = "") -> dict[str, Any]:
    """Append the current ledger and research-memory heads to a JSONL checkpoint log (keep a copy off-machine)."""
    head = ledger_head(Path(db_path))
    entry = {"at": utcnow().isoformat(), "db": Path(db_path).name, **head, **memory_head(Path(db_path)), "note": note}
    checkpoint_log.parent.mkdir(parents=True, exist_ok=True)
    with checkpoint_log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def check_against_checkpoints(db_path: Path, checkpoint_log: Path) -> list[str]:
    """Each retained checkpoint's (seq, chain_hash) must still be present in the ledger."""
    problems: list[str] = []
    if not checkpoint_log.exists():
        return ["no checkpoint log"]
    conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
    try:
        from egxlab.contracts import content_hash

        for line in checkpoint_log.read_text(encoding="utf-8").splitlines():
            cp = json.loads(line)
            if cp.get("memory_seq"):
                row = conn.execute("SELECT payload FROM docs WHERE kind='ResearchMemoryEntry' "
                                   "AND CAST(json_extract(payload,'$.seq') AS INTEGER)=?", (cp["memory_seq"],)).fetchone()
                if row is None or content_hash(json.loads(row[0])) != cp["memory_hash"]:
                    problems.append(f"research memory differs from checkpoint at seq {cp['memory_seq']} ({cp['at']})")
            if cp["seq"] == 0:
                continue
            row = conn.execute("SELECT chain_hash FROM ledger_events WHERE seq=?", (cp["seq"],)).fetchone()
            if row is None or row[0] != cp["chain_hash"]:
                problems.append(f"ledger differs from checkpoint at seq {cp['seq']} ({cp['at']})")
    finally:
        conn.close()
    return problems


__all__ = ["snapshot", "verify", "restore", "checkpoint", "check_against_checkpoints", "ledger_head", "BackupResult"]


def _safe_failed_label(as_of: Any, run_id: str | None) -> str:
    import re
    day_part = as_of.isoformat() if hasattr(as_of, "isoformat") else (str(as_of) if as_of else "unknown_day")
    raw_run = run_id or "unregistered"
    clean_day = re.sub(r"[^A-Za-z0-9_-]+", "_", day_part).strip("_") or "unknown_day"
    clean_run = re.sub(r"[^A-Za-z0-9_-]+", "_", raw_run).strip("_") or "unregistered"
    return f"failed_day_{clean_day}_{clean_run}"[:96]


def create_failed_day_checkpoint(
    home: Path,
    db_name: str,
    dest_root: Path,
    *,
    run_id: str | None,
    error: BaseException | str,
    as_of: Any = None,
    checkpoint_log: Path | None = None,
) -> dict[str, Any]:
    """Create and verify an isolated backup snapshot plus failure context on a failed pipeline day."""
    import json
    from datetime import datetime, timezone

    dest_dir = Path(dest_root)
    label = _safe_failed_label(as_of, run_id)
    bk = snapshot(Path(home), db_name, dest_dir, label=label)
    problems = verify(bk.path)
    recorded_at = datetime.now(timezone.utc).isoformat()
    err_type = type(error).__name__ if isinstance(error, BaseException) else "Error"
    err_msg = str(error)
    db_integrity = bk.manifest.get("db_integrity") if isinstance(bk.manifest, dict) else None
    context = {
        "recorded_at_utc": recorded_at,
        "run_id": run_id,
        "as_of": as_of.isoformat() if hasattr(as_of, "isoformat") else as_of,
        "label": label,
        "backup_dir": str(bk.path),
        "db_integrity": db_integrity,
        "manifest_ok": problems == [],
        "problems": problems,
        "error_type": err_type,
        "error_message": err_msg,
    }
    meta_path = dest_dir / f"{bk.path.name}.failure.json"
    meta_path.write_text(json.dumps(context, indent=2), encoding="utf-8")
    cp_rec: dict[str, Any] | None = None
    if checkpoint_log is not None:
        cp_rec = checkpoint(Path(home) / db_name, Path(checkpoint_log), note=f"failed_day:{label}")
    return {
        "ok": problems == [],
        "backup_dir": str(bk.path),
        "label": label,
        "db_integrity": db_integrity,
        "manifest_ok": problems == [],
        "problems": problems,
        "failure_context_path": str(meta_path),
        "run_id": run_id,
        "as_of": context["as_of"],
        "error_type": err_type,
        "error_message": err_msg,
        "checkpoint": cp_rec,
    }
