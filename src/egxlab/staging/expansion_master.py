"""Names and identity notes for the staged expansion series, from the package's own hashed security master.

``import_master(package_root, review_home)`` reads ``data/security_master/`` of the expansion package (read only),
verifies ``securities.csv``, ``aliases.csv``, ``relationships.json`` and ``conflicts.json`` against the hashes in
``MASTER_MANIFEST.json``, and writes one JSON document, ``<review_home>/staging/expansion_master.json`` (atomic replace).
Nothing is written to the package. A missing file or a hash mismatch refuses the whole import and leaves any earlier
document untouched. An exact repeat leaves the document byte-identical and is reported as unchanged.

The document is display information for the research-only staging view: English and Arabic names, the primary ticker,
the registry currency, instrument type and listing status, the aliases with their observation times, and the master's
relationships and conflicts, kept as evidence. Same-name pairs with different ISINs (for example VLMR/VLMRA) stay two
securities; nothing here merges, renames or resolves an identity, and nothing here admits a series for any use.

``load_master(review_home)`` reads the document back and checks its own content digest; a damaged or foreign document is
treated as absent (names show as unavailable), never partly used.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import platform
import tempfile
from pathlib import Path
from typing import Any

DOC_SCHEMA = "expansion_master_doc/1"
MODULE_VERSION = "expansion-master/1"
FILES = ("securities.csv", "aliases.csv", "relationships.json", "conflicts.json")
DOC_PATH = Path("staging") / "expansion_master.json"
_KEEP = ("isin", "primary_ticker", "name_en", "name_ar", "currency_code", "instrument_type", "exchange", "listing_status",
         "sector", "identity_confidence", "identity_evidence", "source", "admission", "limitations", "first_observed_utc")
_ALIAS_TYPES = ("ticker", "name_en", "name_ar")


class MasterRefused(ValueError):
    """The package's master could not be verified; nothing was written."""


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _read_verified(folder: Path) -> tuple[dict[str, Any], dict[str, bytes], str]:
    mf = folder / "MASTER_MANIFEST.json"
    if not mf.is_file():
        raise MasterRefused(f"{mf} is missing")
    mbytes = mf.read_bytes()
    try:
        manifest = json.loads(mbytes)
        outputs = dict(manifest["outputs"])
    except (ValueError, KeyError, TypeError) as e:
        raise MasterRefused(f"MASTER_MANIFEST.json is not a readable manifest ({e})") from e
    blobs: dict[str, bytes] = {}
    for name in FILES:
        want = outputs.get(name)
        if not want:
            raise MasterRefused(f"MASTER_MANIFEST.json records no hash for {name}")
        p = folder / name
        if not p.is_file():
            raise MasterRefused(f"{name} is missing")
        b = p.read_bytes()
        if _sha(b) != want:
            raise MasterRefused(f"{name} does not match its recorded hash (expected {want[:12]}…, found {_sha(b)[:12]}…)")
        blobs[name] = b
    return manifest, blobs, _sha(mbytes)


def build_document(package_root: Path) -> dict[str, Any]:
    """The verified document for ``package_root`` (raises ``MasterRefused``). Pure: writes nothing."""
    folder = Path(package_root) / "data" / "security_master"
    manifest, blobs, manifest_sha = _read_verified(folder)
    securities: dict[str, dict[str, Any]] = {}
    for r in csv.DictReader(io.StringIO(blobs["securities.csv"].decode("utf-8-sig"))):
        isin = (r.get("isin") or "").strip()
        if not isin:
            continue                                      # an instrument without an ISIN has no stable identity here
        if isin in securities:
            raise MasterRefused(f"securities.csv lists ISIN {isin} twice")
        securities[isin] = {k: (r.get(k) or "").strip() or None for k in _KEEP} | {"aliases": []}
    for r in csv.DictReader(io.StringIO(blobs["aliases.csv"].decode("utf-8-sig"))):
        isin = (r.get("instrument_id") or "").strip()
        if isin in securities and r.get("alias_type") in _ALIAS_TYPES and (r.get("alias_value") or "").strip():
            securities[isin]["aliases"].append({"type": r["alias_type"], "value": r["alias_value"].strip(),
                                                "observed_at_utc": r.get("observed_at_utc") or None,
                                                "source": r.get("source") or None})
    try:
        rel = json.loads(blobs["relationships.json"])
        con = json.loads(blobs["conflicts.json"])
    except ValueError as e:
        raise MasterRefused(f"relationships.json or conflicts.json is not readable JSON ({e})") from e
    if not isinstance(rel, dict) or not isinstance(con, dict):
        raise MasterRefused("relationships.json and conflicts.json must each hold one JSON object")
    body = {
        "schema": DOC_SCHEMA, "module_version": MODULE_VERSION,
        "master_version": manifest.get("master_version"), "master_generated_at_utc": manifest.get("generated_at_utc"),
        "manifest_sha256": manifest_sha, "files": {n: _sha(blobs[n]) for n in FILES},
        "limitations": list(manifest.get("limitations") or []),
        "securities": securities,
        "relationships": list(rel.get("relationships") or []),
        "conflicts": list(con.get("conflicts") or []),
        "archive_only_series": list(con.get("archive_only_series") or []),
        "transformation": {"module": MODULE_VERSION, "python": platform.python_version()},
    }
    return body | {"content_sha256": _sha(_canon(body))}


def import_master(package_root: Path, review_home: Path) -> dict[str, Any]:
    """Verify the package's master and write the review home's document (see the module docstring)."""
    package_root, review_home = Path(package_root), Path(review_home)
    if _within(review_home, package_root):
        raise MasterRefused("the review home may not be inside the package (the package stays read only)")
    doc = build_document(package_root)
    out = review_home / DOC_PATH
    stored = load_master(review_home)                     # verified against its own digest; a damaged one reads as None
    if stored is not None and stored.get("content_sha256") == doc["content_sha256"]:
        return {"written": False, "unchanged": True, "path": str(out), "securities": len(doc["securities"]),
                "relationships": len(doc["relationships"]), "conflicts": len(doc["conflicts"]),
                "content_sha256": doc["content_sha256"]}
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out.parent, prefix=".master-", suffix=".json")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8"))
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return {"written": True, "unchanged": False, "path": str(out), "securities": len(doc["securities"]),
            "relationships": len(doc["relationships"]), "conflicts": len(doc["conflicts"]),
            "content_sha256": doc["content_sha256"]}


def load_master(review_home: Path | None) -> dict[str, Any] | None:
    """The verified document, or None when it is absent, unreadable, of another schema or fails its own digest."""
    if review_home is None:
        return None
    p = Path(review_home) / DOC_PATH
    try:
        doc = json.loads(p.read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("schema") != DOC_SCHEMA:
        return None
    body = {k: v for k, v in doc.items() if k != "content_sha256"}
    return doc if _sha(_canon(body)) == doc.get("content_sha256") else None


def identity_notes(doc: dict[str, Any] | None, isin: str | None) -> list[dict[str, Any]]:
    """The master's relationships and conflicts that mention ``isin`` (evidence only; nothing is merged)."""
    if not doc or not isin:
        return []
    out = []
    for r in doc.get("relationships") or []:
        if isin in (r.get("isins") or []):
            out.append({"kind": r.get("kind"), "isins": r.get("isins"), "tickers": r.get("tickers"),
                        "currencies": r.get("currency_short_codes"), "reading": r.get("reading"), "merged": False})
    for c in doc.get("conflicts") or []:
        if isin in json.dumps(c, ensure_ascii=False):
            out.append({"kind": "conflict", "detail": c, "merged": False})
    return out


__all__ = ["import_master", "build_document", "load_master", "identity_notes", "MasterRefused", "DOC_PATH", "DOC_SCHEMA"]
