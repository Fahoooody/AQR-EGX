"""DR-012: record an EGX page the OWNER saved in a browser (``egxlab rules owner-capture``).

The lab did not fetch these pages and cannot prove where they came from, so they are kept apart from the LIVE archive
(``data/verification/rule_evidence``): their own root, sidecar transport ``OWNER_CAPTURE``, and a calendar route that only
ever writes ``VERIFIED_OWNER_CAPTURE`` (research only; never admission). Append-only: an existing sha256 is never rewritten.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from egxlab.config import ROOT

OWNER_CAPTURE_ROOT = ROOT / "data" / "verification" / "owner_captures"
CONTENT_TYPES = {"html": "text/html", "htm": "text/html", "pdf": "application/pdf", "mhtml": "multipart/related", "txt": "text/plain"}
ATTESTATION = "page saved by the owner from the URL above; the lab did not fetch it and cannot prove its origin"
_RULE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class OwnerCaptureRefused(ValueError):
    pass


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def capture(*, rule_id: str, file: Path, url: str, captured_at: str, captured_by: str, browser: str,
            root: Path | None = None) -> tuple[dict[str, Any], bool]:
    """Copy ``file`` into the owner-capture root and write its sidecar. Returns (sidecar, newly_recorded)."""
    root = Path(root or OWNER_CAPTURE_ROOT)
    if not _RULE_ID.fullmatch(rule_id or ""):
        raise OwnerCaptureRefused(f"rule_id {rule_id!r} is not a plain check id")
    target = (root / rule_id).resolve()
    if any(p.name.lower().startswith("rule_evidence") for p in (target, *target.parents)):
        raise OwnerCaptureRefused("refusing to write into a rule_evidence folder: that is the LIVE archive")
    src = Path(file)
    ext = src.suffix.lstrip(".").lower()
    if ext not in CONTENT_TYPES:
        raise OwnerCaptureRefused(f"file extension {ext!r} not allowed; use one of {', '.join(sorted(CONTENT_TYPES))}")
    if not src.is_file():
        raise OwnerCaptureRefused(f"file {src} does not exist")
    if (urlsplit(url).scheme not in ("http", "https") or not _host(url) or "\\" in url or "@" in urlsplit(url).netloc
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url)):
        raise OwnerCaptureRefused(f"url {url!r} is not a plain http(s) URL (no backslash, whitespace, control characters or '@' in the host part)")
    try:
        when = datetime.fromisoformat(captured_at)
    except ValueError:
        when = None
    if when is None or when.utcoffset() is None:
        raise OwnerCaptureRefused(f"captured_at {captured_at!r} must be ISO-8601 with a UTC offset, e.g. 2026-10-17T10:00:00+03:00")
    body = src.read_bytes()
    sha = hashlib.sha256(body).hexdigest()
    meta = {"transport": "OWNER_CAPTURE", "rule_id": rule_id, "url": url, "host": _host(url), "captured_at": captured_at,
            "captured_by": captured_by, "browser": browser, "sha256": sha, "size": len(body), "content_type": CONTENT_TYPES[ext],
            "http_status": None, "archive_file": f"{sha}.{ext}", "attestation": ATTESTATION}
    d = root / rule_id
    side = d / f"{sha}.json"
    if side.exists():
        old = json.loads(side.read_text(encoding="utf-8"))
        if {k: v for k, v in old.items() if k != "recorded_at"} != meta:
            raise OwnerCaptureRefused(f"{sha} is already recorded with different details; evidence is append-only")
        return old, False
    d.mkdir(parents=True, exist_ok=True)
    archive = d / meta["archive_file"]
    if not archive.exists():
        shutil.copyfile(src, archive)
    meta["recorded_at"] = datetime.now(timezone.utc).isoformat()
    side.write_text(json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return meta, True


def load_owner_capture(root: Path, rule_id: str, evidence: str) -> tuple[dict[str, Any], bytes]:
    """The sidecar and re-hashed bytes of ONE owner capture, or :class:`OwnerCaptureRefused`. Never reads the LIVE archive."""
    ev = evidence.split("/")[-1].strip().lower()
    d = Path(root) / rule_id
    cands = sorted(p for p in d.glob("*.json") if p.stem.startswith(ev)) if d.is_dir() else []
    if len(ev) < 12 or len(cands) != 1:
        raise OwnerCaptureRefused(f"evidence {evidence!r} does not identify exactly one owner capture for {rule_id!r} (give the full sha256)")
    side = cands[0]
    try:
        meta = json.loads(side.read_text(encoding="utf-8"))
    except ValueError as e:
        raise OwnerCaptureRefused(f"sidecar {side.name} is not valid JSON") from e
    sha = str(meta.get("sha256", ""))
    name = str(meta.get("archive_file", ""))
    archive = d / name
    if sha != side.stem or Path(name).name != name or not name.startswith(sha) or not archive.is_file():
        raise OwnerCaptureRefused(f"sidecar {side.name} is inconsistent with the archive file name")
    body = archive.read_bytes()
    if hashlib.sha256(body).hexdigest() != sha:
        raise OwnerCaptureRefused(f"archived file {name} was modified: its sha256 no longer matches {sha}")
    if meta.get("rule_id") != rule_id:
        raise OwnerCaptureRefused("sidecar belongs to a different rule_id")
    if meta.get("transport") != "OWNER_CAPTURE":
        raise OwnerCaptureRefused("sidecar transport is not OWNER_CAPTURE")
    if _host(str(meta.get("url", ""))) != meta.get("host"):
        raise OwnerCaptureRefused("sidecar host is inconsistent with its url")
    return meta, body


def main(argv: list[str] | None = None) -> int:
    """``egxlab rules owner-capture``."""
    import argparse

    ap = argparse.ArgumentParser(prog="egxlab rules owner-capture",
                                 description="Record an EGX page you saved in your browser as research-only calendar evidence (DR-012)")
    ap.add_argument("--rule-id", required=True, help="the check id to file the page under, e.g. egx-trading-calendar")
    ap.add_argument("--file", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--captured-at", required=True, help="ISO-8601 with offset, e.g. 2026-10-17T10:00:00+03:00")
    ap.add_argument("--captured-by", required=True)
    ap.add_argument("--browser", required=True, help="name and version")
    ap.add_argument("--evidence-root", default=str(OWNER_CAPTURE_ROOT))
    a = ap.parse_args(argv)
    try:
        meta, new = capture(rule_id=a.rule_id, file=Path(a.file), url=a.url, captured_at=a.captured_at,
                            captured_by=a.captured_by, browser=a.browser, root=Path(a.evidence_root))
    except OwnerCaptureRefused as e:
        print(f"REFUSED: {e}")
        return 2
    print(f"{'recorded' if new else 'already recorded'}: {a.rule_id}/{meta['sha256']} (OWNER_CAPTURE, host {meta['host']})")
    return 0
