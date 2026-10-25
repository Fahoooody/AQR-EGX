"""Read a Mubasher capture exported by the information service (offline, hash-verified, no JavaScript executed).

The information service (``egx_service``) owns acquisition: it fetches public Mubasher pages inside the provider's own
budget and pacing, parses them WITHOUT executing the site's JavaScript, and writes one capture document per run. This
module only reads that document. It makes no network call, so the application can never become a second scraper and the
shared request budget stays with the service.

The capture document (``aqr.mubasher.capture/1``) is a list of pages, each with its own ``kind``, ``url``, fetch time,
raw sha256 and ``parse_state``. ``parse_state`` is the field that keeps an honest record of what happened:

* ``PARSED``        — the page yielded the records it is expected to yield;
* ``TEMPLATE_ONLY`` — the page returned an unexpanded template (the Mubasher corporate-action table does this) and
                      therefore contains NO records. It is reported as a gap, never as a successful collection;
* ``BLOCKED``       — the source refused or challenged the request (bot check, 403, robots disallow);
* ``FAILED``        — the request or the parse failed;
* ``NO_DATA``       — the page loaded and genuinely had nothing to give.

A page contributes records only when ALL of these hold, not just the declared state:

* ``parse_state`` is ``PARSED``;
* its retained bytes are present, contained in the capture folder, small enough to be evidence rather than an accident,
  readable, and hash to the ``raw_sha256`` the page declares (``RAW_HASH_MATCH``);
* every nested object it carries has the shape this reader consumes.

Anything else is a reported gap with an actionable reason. A page that declares ``PARSED`` but cannot be re-hashed is
not evidence, and a malformed page is not admitted merely to keep the build running.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

SCHEMA = "aqr.mubasher.capture/1"
PARSED, TEMPLATE_ONLY, BLOCKED, FAILED, NO_DATA = "PARSED", "TEMPLATE_ONLY", "BLOCKED", "FAILED", "NO_DATA"
PARSE_STATES = (PARSED, TEMPLATE_ONLY, BLOCKED, FAILED, NO_DATA)

QUOTE, STATEMENTS, ANNOUNCEMENTS, CORPORATE_ACTIONS = "quote", "statements", "announcements", "corporate_actions"
PAGE_KINDS = (QUOTE, STATEMENTS, ANNOUNCEMENTS, CORPORATE_ACTIONS)

RAW_HASH_MATCH, RAW_HASH_MISMATCH = "RAW_HASH_MATCH", "RAW_HASH_MISMATCH"
RAW_MISSING, RAW_UNREADABLE = "RAW_MISSING", "RAW_UNREADABLE"
RAW_TOO_LARGE, RAW_PATH_REJECTED, NO_RAW_DECLARED = "RAW_TOO_LARGE", "RAW_PATH_REJECTED", "NO_RAW_DECLARED"

#: A saved public page is tens or hundreds of kilobytes. Sixteen megabytes is far above any real page and still bounds
#: what one capture can make the application read/hash at startup.
MAX_RAW_BYTES = 16 * 1024 * 1024
_CHUNK = 1024 * 1024

_DRIVE = re.compile(r"^[A-Za-z]:")
_NUMERIC_QUOTE_FIELDS = ("last", "change", "change_pct", "open", "prev_close", "high", "low", "volume", "turnover")


class MubasherExportError(ValueError):
    """The capture document as a whole cannot be used: unreadable, not JSON, or not ``aqr.mubasher.capture/1``.

    A single malformed page does NOT raise: it becomes a reported gap, so one bad page cannot hide the pages that are
    sound. Only a document that cannot be interpreted at all is an error.
    """


@dataclass
class Page:
    kind: str
    issuer: str | None
    url: str | None
    fetched_at_utc: str | None
    raw_sha256: str | None
    raw_verification: str
    http_status: int | None
    parse_state: str
    reason: str | None
    payload: dict[str, Any] = field(default_factory=dict)
    shape_errors: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        """True only for a parsed page whose raw bytes re-hash to the declared sha256 AND whose shapes are valid."""
        return (self.parse_state == PARSED and self.kind in PAGE_KINDS and not self.shape_errors
                and self.raw_verification == RAW_HASH_MATCH)

    @property
    def effective_state(self) -> str:
        """What the page actually is, which may be less than what it declared."""
        if self.kind not in PAGE_KINDS:
            return "UNKNOWN_KIND"
        if self.parse_state not in PARSE_STATES:
            return "UNKNOWN_STATE"
        if self.parse_state != PARSED:
            return self.parse_state
        if self.shape_errors:
            return "INVALID_SHAPE"
        if self.raw_verification != RAW_HASH_MATCH:
            return "RAW_UNVERIFIED"
        return PARSED

    def gap_reason(self) -> str:
        if self.shape_errors:
            return "; ".join(self.shape_errors)
        if self.parse_state == PARSED and self.raw_verification != RAW_HASH_MATCH:
            return {
                NO_RAW_DECLARED: "the page declares no raw sha256, so its records are not verified evidence",
                RAW_MISSING: "the retained raw bytes are missing, so the parse cannot be re-checked",
                RAW_UNREADABLE: "the retained raw bytes cannot be read, so the parse cannot be re-checked",
                RAW_TOO_LARGE: f"the retained raw file is larger than {MAX_RAW_BYTES} bytes and was not hashed",
                RAW_PATH_REJECTED: "raw_file is outside the capture folder, so it is not part of this capture",
                RAW_HASH_MISMATCH: "the retained raw bytes do not hash to the declared sha256",
            }.get(self.raw_verification, f"raw verification is {self.raw_verification}")
        return self.reason or "the page did not yield the records it was expected to yield"

    def gap(self) -> dict[str, Any]:
        return {"kind": self.kind, "issuer": self.issuer, "url": self.url, "parse_state": self.effective_state,
                "declared_parse_state": self.parse_state, "raw_verification": self.raw_verification,
                "reason": self.gap_reason()}

    def documents(self, key: str) -> list[dict[str, Any]]:
        """The records this page contributes under ``key`` — empty unless the page is a verified, well-shaped parse."""
        if not self.usable:
            return []
        got = self.payload.get(key)
        return [r for r in got if isinstance(r, dict)] if isinstance(got, list) else []


@dataclass
class Capture:
    path: Path
    schema: str
    captured_at_utc: str | None
    adapter: str | None
    source: dict[str, Any]
    pages: list[Page]

    def by_kind(self, kind: str) -> list[Page]:
        return [p for p in self.pages if p.kind == kind]

    def for_issuer(self, issuer: str, kind: str | None = None) -> list[Page]:
        want = (issuer or "").strip().upper()
        return [p for p in self.pages if (p.issuer or "").strip().upper() == want and (kind is None or p.kind == kind)]

    def gaps(self) -> list[dict[str, Any]]:
        """Every page that is NOT a verified, well-shaped parse, with the actionable reason — what is missing, and why."""
        return [p.gap() for p in self.pages if not p.usable]

    def statements(self) -> Iterator[tuple[str, dict[str, Any], Page]]:
        for p in self.by_kind(STATEMENTS):
            if not p.usable:
                continue
            doc = p.payload.get("statements")
            if isinstance(doc, dict) and doc.get("periods"):
                yield (p.issuer or "").upper(), doc, p

    def quote_rows(self) -> Iterator[tuple[str, dict[str, Any], Page]]:
        for p in self.by_kind(QUOTE):
            if p.usable and isinstance(p.payload.get("quote"), dict):
                yield (p.issuer or "").upper(), p.payload["quote"], p

    def announcements(self) -> Iterator[tuple[str | None, dict[str, Any], Page]]:
        for p in self.by_kind(ANNOUNCEMENTS):
            for rec in p.documents("announcements"):
                yield p.issuer, rec, p


# --------------------------------------------------------------------------- raw bytes
def _resolve_raw(raw_file: Any, base: Path) -> tuple[Path | None, str]:
    """Resolve a declared ``raw_file`` inside ``base`` or say why it is refused.

    A capture is a folder: the pages it parsed are kept under it. Accepting an absolute path, a UNC path, a drive-relative
    path or a ``..`` segment would let a capture point the reader at any file on the machine and then "verify" it against
    a hash the capture itself declares. That is not verification, so such a path is rejected before it is opened.
    """
    if not isinstance(raw_file, str) or not raw_file.strip():
        return None, RAW_MISSING
    if "\x00" in raw_file:
        return None, RAW_PATH_REJECTED
    text = raw_file.strip()
    if text.startswith(("/", "\\")) or _DRIVE.match(text):
        return None, RAW_PATH_REJECTED
    if any(part == ".." for part in re.split(r"[\\/]+", text)):
        return None, RAW_PATH_REJECTED
    try:
        root = base.resolve()
        target = (base / text).resolve()
        target.relative_to(root)
    except (OSError, ValueError, RuntimeError):
        return None, RAW_PATH_REJECTED
    return target, ""


def _hash_bounded(path: Path) -> tuple[str | None, str]:
    """sha256 of a file read in bounded chunks; a file above ``MAX_RAW_BYTES`` is refused rather than read whole."""
    h = hashlib.sha256()
    total = 0
    try:
        with path.open("rb") as fh:
            while True:
                block = fh.read(_CHUNK)
                if not block:
                    break
                total += len(block)
                if total > MAX_RAW_BYTES:
                    return None, RAW_TOO_LARGE
                h.update(block)
    except OSError:
        return None, RAW_UNREADABLE
    return h.hexdigest(), RAW_HASH_MATCH


def _verify(raw_file: Any, sha: Any, base: Path) -> str:
    """Re-hash a page's retained bytes. A declared hash that does not match is a failure, not a warning."""
    if not isinstance(sha, str) or not sha.strip():
        return NO_RAW_DECLARED
    path, problem = _resolve_raw(raw_file, base)
    if path is None:
        return problem
    if not path.is_file():
        return RAW_MISSING
    try:
        if path.stat().st_size > MAX_RAW_BYTES:
            return RAW_TOO_LARGE
    except OSError:
        return RAW_UNREADABLE
    digest, problem = _hash_bounded(path)
    if digest is None:
        return problem
    return RAW_HASH_MATCH if digest == sha.strip().lower() else RAW_HASH_MISMATCH


# --------------------------------------------------------------------------- shapes
def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _shape_errors(kind: str, raw: dict[str, Any]) -> list[str]:
    """Every nested shape this reader consumes, checked before any record is admitted.

    The previous version checked only top level fields, so ``statements.periods[i].sections`` being an object (rather than
    a list) crashed the whole build, and a non-object element inside a retained page did the same. A shape that cannot be
    read is reported here — the page becomes a gap — instead of raising at some later iteration.
    """
    errors: list[str] = []
    state = raw.get("parse_state")
    parsed = state == PARSED

    for key in ("missing_fields", "notes"):
        if key in raw and not (isinstance(raw[key], list) and all(isinstance(x, str) for x in raw[key])):
            errors.append(f"{key} is not a list of strings")

    if kind in (ANNOUNCEMENTS, CORPORATE_ACTIONS):
        for key in (ANNOUNCEMENTS, CORPORATE_ACTIONS):
            if key in raw and not (isinstance(raw[key], list) and all(isinstance(x, dict) for x in raw[key])):
                errors.append(f"{key} is not a list of objects")
    if "documents" in raw and not (isinstance(raw["documents"], list) and all(isinstance(x, str) for x in raw["documents"])):
        errors.append("documents is not a list of URLs")

    if not parsed:
        return errors

    if kind == QUOTE:
        quote = raw.get("quote")
        if not isinstance(quote, dict):
            errors.append("quote is not an object")
        else:
            for key in _NUMERIC_QUOTE_FIELDS:
                if key in quote and quote[key] is not None and not _is_number(quote[key]):
                    errors.append(f"quote.{key} is not a number")
            for key in ("source_clock", "delay_notice", "currency_label"):
                if key in quote and quote[key] is not None and not isinstance(quote[key], str):
                    errors.append(f"quote.{key} is not text")

    if kind == STATEMENTS:
        doc = raw.get("statements")
        if not isinstance(doc, dict):
            errors.append("statements is not an object")
            return errors
        periods = doc.get("periods")
        if not isinstance(periods, list):
            errors.append("statements.periods is not a list")
            return errors
        for i, period in enumerate(periods):
            if not isinstance(period, dict):
                errors.append(f"statements.periods[{i}] is not an object")
                continue
            sections = period.get("sections")
            if not isinstance(sections, list):
                errors.append(f"statements.periods[{i}].sections is not a list")
                continue
            for j, section in enumerate(sections):
                if not isinstance(section, dict):
                    errors.append(f"statements.periods[{i}].sections[{j}] is not an object")
                    continue
                records = section.get("records")
                if not isinstance(records, list):
                    errors.append(f"statements.periods[{i}].sections[{j}].records is not a list")
                    continue
                for k, record in enumerate(records):
                    where = f"statements.periods[{i}].sections[{j}].records[{k}]"
                    if not isinstance(record, dict):
                        errors.append(f"{where} is not an object")
                        continue
                    values = record.get("values")
                    if not isinstance(values, dict):
                        errors.append(f"{where}.values is not an object")
                        continue
                    for year, value in values.items():
                        if value is not None and not _is_number(value):
                            errors.append(f"{where}.values[{year!r}] is not a number")

    if kind == ANNOUNCEMENTS and not isinstance(raw.get("announcements"), list):
        errors.append("announcements is not a list")
    if kind == CORPORATE_ACTIONS and not isinstance(raw.get("corporate_actions"), list):
        errors.append("corporate_actions is not a list")
    return errors


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


# --------------------------------------------------------------------------- document
def _page(i: int, raw: Any, base: Path) -> Page:
    if not isinstance(raw, dict):
        return Page(kind="unknown", issuer=None, url=None, fetched_at_utc=None, raw_sha256=None,
                    raw_verification=NO_RAW_DECLARED, http_status=None, parse_state="UNPARSEABLE",
                    reason=f"page {i} is a {type(raw).__name__}, not an object",
                    shape_errors=[f"page {i} is not an object"])
    kind = raw.get("kind")
    kind_text = kind if isinstance(kind, str) else "unknown"
    state = raw.get("parse_state")
    state_text = state if isinstance(state, str) else "UNPARSEABLE"
    errors: list[str] = []
    if kind not in PAGE_KINDS:
        errors.append(f"page {i} has unknown kind {kind!r} (expected one of {PAGE_KINDS})")
    if state not in PARSE_STATES:
        errors.append(f"page {i} ({kind_text}) has unknown parse_state {state!r} (expected one of {PARSE_STATES})")
    issuer = raw.get("issuer")
    if issuer is not None and not isinstance(issuer, str):
        errors.append(f"page {i} issuer is not text")
    for key in ("url", "fetched_at_utc"):
        if raw.get(key) is not None and not isinstance(raw.get(key), str):
            errors.append(f"page {i} {key} is not text")
    http_status = raw.get("http_status")
    if http_status is not None and not isinstance(http_status, int):
        errors.append(f"page {i} http_status is not an integer")
    reason = raw.get("reason")
    if reason is not None and not isinstance(reason, str):
        errors.append(f"page {i} reason is not text")
    errors.extend(_shape_errors(kind_text, raw))
    return Page(kind=kind_text, issuer=_text(issuer), url=_text(raw.get("url")),
                fetched_at_utc=_text(raw.get("fetched_at_utc")), raw_sha256=_text(raw.get("raw_sha256")),
                raw_verification=_verify(raw.get("raw_file"), raw.get("raw_sha256"), base),
                http_status=http_status if isinstance(http_status, int) else None,
                parse_state=state_text, reason=_text(reason),
                payload={k: v for k, v in raw.items()
                         if k in ("quote", "statements", "announcements", "corporate_actions", "documents",
                                  "missing_fields", "notes")},
                shape_errors=errors)


def load_export(path: Path | str) -> Capture:
    """Read and validate one capture document. Raises ``MubasherExportError`` rather than guessing at a wrong document."""
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise MubasherExportError(f"the Mubasher capture cannot be read: {e}") from e
    except ValueError as e:
        raise MubasherExportError(f"the Mubasher capture is not valid JSON: {e}") from e
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise MubasherExportError(
            f"the Mubasher capture is not {SCHEMA} "
            f"(found {doc.get('schema') if isinstance(doc, dict) else type(doc).__name__})")
    pages_raw = doc.get("pages")
    if not isinstance(pages_raw, list):
        raise MubasherExportError("the Mubasher capture has no pages list")
    base = path.parent
    pages = [_page(i, raw, base) for i, raw in enumerate(pages_raw)]
    return Capture(path=path, schema=SCHEMA, captured_at_utc=_text(doc.get("captured_at_utc")),
                   adapter=_text(doc.get("adapter")),
                   source=doc.get("source") if isinstance(doc.get("source"), dict) else {}, pages=pages)


__all__ = ["SCHEMA", "Capture", "Page", "MubasherExportError", "load_export", "MAX_RAW_BYTES", "PARSED",
           "TEMPLATE_ONLY", "BLOCKED", "FAILED", "NO_DATA", "QUOTE", "STATEMENTS", "ANNOUNCEMENTS",
           "CORPORATE_ACTIONS", "PAGE_KINDS", "PARSE_STATES", "RAW_HASH_MATCH", "RAW_HASH_MISMATCH", "RAW_MISSING",
           "RAW_UNREADABLE", "RAW_TOO_LARGE", "RAW_PATH_REJECTED", "NO_RAW_DECLARED"]
