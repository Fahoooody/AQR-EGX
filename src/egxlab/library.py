"""Governed document library: the owner's reading material, kept so that it can be cited and never silently changed.

**What is kept.** Each added file is stored byte for byte under ``<home>/library/<mode>/originals/<sha256><ext>``
(content-addressed and marked read-only) and described by append-only records in the canonical store:

* ``LibraryOriginal``: the file's hash, size and type;
* ``LibraryVersion``: one version of a document (``doc_key``). A changed file under the same key becomes a new version
  that names the one it supersedes and why. Earlier versions are never removed;
* ``LibraryPassage``: the citable passages of a version, with exact offsets (and page numbers for PDFs) into the
  extracted text. Passages are cited exactly as stored;
* ``LibraryPermission``: who allowed which uses (``search``, ``assistant_context``) and on what basis. A change appends a
  record that supersedes the previous one; an empty list withdraws every use.

**Restrictions come before retrieval.** For each question the eligible passages are chosen first and only they are
indexed (a throwaway in-memory SQLite FTS5 index per question):

* the document's data origin must match the scope (DEMO material is never searched in a REAL scope, and the reverse);
* ``holdout`` and ``restricted`` documents are never indexed;
* the current permission must allow the use; a withdrawal applies to every later use, whatever the as-of date;
* point in time: the version used is the latest one both available (published) and recorded at or before the cutoff.
  A document recorded after the cutoff is not backdated, even if its stated publication is earlier. A research
  campaign's ``research_end`` caps the cutoff.

Restricted text therefore cannot influence what is found or how it is ranked.

**Answers.** The library cites passages; it does not compose an answer. When too little of the question is found it
abstains. Passages from different documents are shown side by side and are not reconciled. Generated answers would
need a configured model and are not part of this version, so the assistant reports itself unavailable and nothing is
sent anywhere.
"""
from __future__ import annotations

import math
import os
import re
import sqlite3
import stat
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from egxlab import contracts as C
from egxlab.config import Settings
from egxlab.contracts import Record, content_hash, utcnow
from egxlab.db.store import Store
from egxlab.extract.common import detect_language, end_of_day_cairo
from egxlab.identity.master import normalize_alias

METHOD_VERSION = "library/1"
Sensitivity = Literal["normal", "restricted", "holdout"]
Use = Literal["search", "assistant_context"]
USES: tuple[str, ...] = ("search", "assistant_context")
TYPES = {".txt": "text/plain", ".md": "text/markdown", ".html": "text/html", ".htm": "text/html", ".pdf": "application/pdf"}
MAX_BYTES = 25_000_000
KEY = re.compile(r"^[a-z0-9][a-z0-9._-]{1,79}$")
SHORT_PARAGRAPH = 60            # a heading this short is kept with the paragraph after it
LONG_PASSAGE = 1200             # longer paragraphs are cut at a sentence end
MAX_PASSAGES = 6
MAX_PER_DOCUMENT = 3
QUESTION_MAX = 500


class LibraryError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ records
class LibraryOriginal(Record):
    original_id: str
    sha256: str
    size: int
    media_type: str
    extension: str
    origin: C.Origin
    first_recorded_at: datetime


class LibraryVersion(Record):
    version_id: str
    doc_key: str
    version: int
    supersedes: str | None = None
    revision_reason: str | None = None
    title: str
    file_name: str
    original_sha256: str
    extension: str
    media_type: str
    language: str | None = None
    source: str
    source_url: str | None = None          # kept as text; never fetched
    published_at: datetime | None = None
    available_at: datetime                 # publication if stated, else when it was added
    recorded_at: datetime
    sensitivity: Sensitivity = "normal"
    security_ids: list[str] = Field(default_factory=list)
    text_sha256: str
    passages: int
    extractor: str
    method_version: str = METHOD_VERSION
    origin: C.Origin


class LibraryPassage(Record):
    passage_id: str
    version_id: str
    doc_key: str
    ordinal: int
    page: int | None = None
    start: int
    end: int
    text: str
    text_sha256: str
    origin: C.Origin


class LibraryPermission(Record):
    permission_id: str
    doc_key: str
    seq: int
    uses: list[Use]
    granted_by: str
    basis: str
    recorded_at: datetime
    supersedes: str | None = None
    origin: C.Origin


# ------------------------------------------------------------------------------------------------ results
class AssistantState(BaseModel):
    available: bool
    reason: str


class Citation(BaseModel):
    passage_id: str
    doc_key: str
    version_id: str
    version: int
    title: str
    source: str
    source_url: str | None
    language: str | None
    page: int | None
    start: int
    end: int
    text: str
    available_at: datetime
    recorded_at: datetime
    original_sha256: str
    revision_reason: str | None
    matched_terms: list[str]
    coverage: float
    score: float


class Answer(BaseModel):
    question: str
    outcome: Literal["CITED_PASSAGES", "ABSTAIN"]
    abstain_reason: str | None = None
    answer: str | None = None              # never composed in this version
    passages: list[Citation] = Field(default_factory=list)
    sources: int = 0
    conflict_note: str | None = None
    excluded: dict[str, int] = Field(default_factory=dict)
    searched_documents: int = 0
    cutoff: datetime
    use: str
    origin: str
    terms: list[str] = Field(default_factory=list)
    assistant: AssistantState
    method_version: str = METHOD_VERSION


EXCLUSION_TEXT = {
    "OTHER_ORIGIN": "from another data origin (demo and real material are never mixed)",
    "HOLDOUT": "marked as final-period (holdout) material",
    "RESTRICTED": "marked restricted",
    "NO_PERMISSION": "no current permission for this use",
    "AVAILABLE_AFTER_CUTOFF": "published after the cutoff",
    "RECORDED_AFTER_CUTOFF": "added to the library after the cutoff (never backdated)",
    "INTEGRITY_FAILED": "the stored original failed its hash check",
}


@dataclass(frozen=True)
class AddResult:
    created: bool
    version: LibraryVersion
    message: str


@dataclass(frozen=True)
class Scope:
    """What a question may see: a knowledge cutoff, the intended use, an optional research end and the data origin."""
    as_of: datetime
    use: Use = "search"
    research_end: date | None = None
    origin: C.Origin | None = None         # default: the home's mode (DEMO or REAL)

    def cutoff(self) -> datetime:
        cut = self.as_of
        if self.research_end is not None:
            cut = min(cut, end_of_day_cairo(self.research_end))
        return cut


# ------------------------------------------------------------------------------------------------ storage
def library_dir(settings: Settings) -> Path:
    return settings.home / "library" / settings.mode


def original_path(settings: Settings, sha256: str, extension: str) -> Path:
    return library_dir(settings) / "originals" / f"{sha256}{extension}"


def keep_bytes(settings: Settings, raw: bytes, *, extension: str = ".bin") -> tuple[str, Path]:
    """Store raw bytes content-addressed and return (sha256, path). Public entry for capture code.

    Holding a byte here does NOT make it a library document: only ``add_document`` creates a
    ``LibraryVersion`` that search or the assistant can see. Failed, challenged and empty responses
    are retained this way as evidence of an attempt without being promoted to content.
    """
    sha = content_hash(raw)
    return sha, _keep_original(settings, sha, extension, raw)


def _origin(settings: Settings) -> C.Origin:
    return C.Origin.DEMO if settings.mode == "demo" else C.Origin.REAL


def _sha_file(p: Path) -> str | None:
    try:
        return content_hash(p.read_bytes())
    except OSError:
        return None


def _keep_original(settings: Settings, sha: str, ext: str, raw: bytes) -> Path:
    dest = original_path(settings, sha, ext)
    if dest.exists():
        if _sha_file(dest) != sha:
            raise LibraryError(f"The stored original {dest.name} fails its hash check; run `egxlab library verify`.")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".incoming-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    os.chmod(dest, stat.S_IREAD)
    return dest


def _extract(raw: bytes, ext: str, *, origin: C.Origin, source: str, now: datetime) -> tuple[str, tuple[str, ...], str, str | None]:
    """Return (text, pages, extractor, title found in the file)."""
    if ext in (".txt", ".md"):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise LibraryError(f"The file is not UTF-8 text ({e.reason}).") from e
        first = next((ln.strip().lstrip("#").strip() for ln in text.splitlines() if ln.strip()), None)
        return text, (), "utf8-text", first
    from egxlab.extract.common import ExtractError
    kw = dict(origin=origin, source_id="library", source_identity=source, fetched_at=now)
    try:
        if ext == ".pdf":
            from egxlab.extract.pdf import extract_pdf
            d = extract_pdf(raw, **kw)
            return d.text, d.pages, "pymupdf", d.title
        from egxlab.extract.html import extract_html
        d = extract_html(raw, **kw)
        return d.text, (), "html", d.title
    except ExtractError as e:
        raise LibraryError(f"No text could be extracted: {e}") from e


def _paragraphs(body: str) -> list[tuple[int, int]]:
    spans, pos = [], 0
    for m in re.finditer(r"\n[ \t\r]*\n\s*", body):
        spans.append((pos, m.start()))
        pos = m.end()
    spans.append((pos, len(body)))
    out = []
    for a, b in spans:
        while a < b and body[a].isspace():
            a += 1
        while b > a and body[b - 1].isspace():
            b -= 1
        if b > a:
            out.append((a, b))
    return out


def _split_long(body: str, a: int, b: int) -> list[tuple[int, int]]:
    out = []
    while b - a > LONG_PASSAGE:
        window = body[a:a + LONG_PASSAGE]
        cut = max(window.rfind(x) for x in (". ", "؟ ", "? ", "! ", ".\n", "\n"))
        if cut < LONG_PASSAGE // 4:
            cut = window.rfind(" ")
        cut = a + (cut + 1 if cut > 0 else LONG_PASSAGE)
        out.append((a, cut))
        a = cut
        while a < b and body[a].isspace():
            a += 1
    if b > a:
        out.append((a, b))
    return out


def _chunks(body: str) -> list[tuple[int, int]]:
    paras = _paragraphs(body)
    merged: list[tuple[int, int]] = []
    start: int | None = None
    for i, (a, b) in enumerate(paras):
        first = a if start is None else start
        if b - a < SHORT_PARAGRAPH and i + 1 < len(paras):
            start = first                      # keep a heading with what follows it
            continue
        start = None
        merged.append((first, b))
    return [s for a, b in merged for s in _split_long(body, a, b)]


# ------------------------------------------------------------------------------------------------ text matching
_TOKEN = re.compile(r"\w+", re.UNICODE)
_ARABIC = re.compile(r"[؀-ۿ]")
_AR_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال")
STOPWORDS = set("""
a an the of in on at to for and or is are was were be been being what which who whom whose how why when where did does
do done with by from that this these those it its as about into than then there their they them we you your i me my our
not no any can could would should will may might has have had please tell show give
في من على الى عن ما ماذا هل كيف متى اين التي الذي الذين هذا هذه ذلك تلك ان او و ثم لم لن قد كان كانت هو هي هم مع بين عند
كل اي لماذا
""".split())


def _stem(tok: str) -> str:
    if _ARABIC.search(tok):
        for p in _AR_PREFIXES:
            if tok.startswith(p) and len(tok) - len(p) >= 2:
                return tok[len(p):]
        return tok
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def index_terms(text: str) -> list[str]:
    """Comparison form for indexing: normalised Arabic and English words, light prefix/plural stripping."""
    return [_stem(t) for t in _TOKEN.findall(normalize_alias(text))]


def query_terms(text: str) -> list[str]:
    seen: list[str] = []
    for t in _TOKEN.findall(normalize_alias(text)):
        if t in STOPWORDS:
            continue
        s = _stem(t)
        if s and s not in STOPWORDS and s not in seen:
            seen.append(s)
    return seen


def _needed(n: int) -> int:
    return n if n <= 2 else math.ceil(n / 2)


# ------------------------------------------------------------------------------------------------ reads
def _by_key(store: Store, cls: type[Record], key: str) -> list[Any]:
    return store.query(cls, where="json_extract(payload,'$.doc_key')=?", params=(key,))


def versions(store: Store, doc_key: str) -> list[LibraryVersion]:
    return sorted(_by_key(store, LibraryVersion, doc_key), key=lambda v: v.version)


def permissions(store: Store, doc_key: str) -> list[LibraryPermission]:
    return sorted(_by_key(store, LibraryPermission, doc_key), key=lambda p: p.seq)


def passages_of(store: Store, version_ids: list[str]) -> list[LibraryPassage]:
    if not version_ids:
        return []
    marks = ",".join("?" * len(version_ids))
    rows = store.query(LibraryPassage, where=f"json_extract(payload,'$.version_id') IN ({marks})", params=tuple(version_ids))
    return sorted(rows, key=lambda p: (p.version_id, p.ordinal))


def assistant_state(settings: Settings) -> AssistantState:
    p = settings.ai.provider
    if p == "none":
        return AssistantState(available=False, reason="No AI model is configured, so nothing is generated or sent anywhere. "
                                                      "The library shows the matching passages with their citations.")
    return AssistantState(available=False, reason=f"A model provider ('{p}') is configured, but generated answers from the "
                                                  "library are not part of this version. Only cited passages are shown; "
                                                  "nothing is sent to a model.")


def catalogue(store: Store, settings: Settings) -> list[dict[str, Any]]:
    allv = store.query(LibraryVersion)
    perms = store.query(LibraryPermission)
    out = []
    for key in sorted({v.doc_key for v in allv}):
        vs = sorted((v for v in allv if v.doc_key == key), key=lambda v: v.version)
        ps = sorted((p for p in perms if p.doc_key == key), key=lambda p: p.seq)
        last, perm = vs[-1], (ps[-1] if ps else None)
        orig = original_path(settings, last.original_sha256, last.extension)
        out.append({
            "doc_key": key, "title": last.title, "version": last.version, "versions": [
                {"version": v.version, "version_id": v.version_id, "recorded_at": v.recorded_at, "available_at": v.available_at,
                 "revision_reason": v.revision_reason, "original_sha256": v.original_sha256, "passages": v.passages}
                for v in vs],
            "source": last.source, "source_url": last.source_url, "language": last.language,
            "published_at": last.published_at, "available_at": last.available_at, "recorded_at": last.recorded_at,
            "sensitivity": last.sensitivity, "file_name": last.file_name, "media_type": last.media_type,
            "passages": last.passages, "origin": last.origin.value,
            "uses": list(perm.uses) if perm else [], "permission_basis": perm.basis if perm else None,
            "permission_by": perm.granted_by if perm else None, "permission_at": perm.recorded_at if perm else None,
            "original_present": orig.exists() and orig.stat().st_size > 0,
            "original_intact": _sha_file(orig) == last.original_sha256,
        })
    return sorted(out, key=lambda d: d["recorded_at"], reverse=True)


def verify(store: Store, settings: Settings) -> list[str]:
    """Problems found: missing or altered originals, passage text that no longer matches its hash, wrong counts."""
    problems = []
    for v in store.query(LibraryVersion):
        p = original_path(settings, v.original_sha256, v.extension)
        got = _sha_file(p)
        if got is None:
            problems.append(f"{v.doc_key} v{v.version}: original {p.name} is missing")
        elif got != v.original_sha256:
            problems.append(f"{v.doc_key} v{v.version}: original {p.name} fails its hash check")
        ps = passages_of(store, [v.version_id])
        if len(ps) != v.passages:
            problems.append(f"{v.doc_key} v{v.version}: {len(ps)} passages stored, {v.passages} expected")
        for x in ps:
            if content_hash(x.text) != x.text_sha256:
                problems.append(f"{v.doc_key} v{v.version}: passage {x.ordinal} fails its hash check")
    return problems


# ------------------------------------------------------------------------------------------------ writes
def add_document(store: Store, settings: Settings, path: str | os.PathLike, *, doc_key: str, source: str, granted_by: str,
                 basis: str, title: str | None = None, source_url: str | None = None,
                 published_at: date | datetime | None = None, language: str | None = None,
                 security_ids: list[str] | tuple[str, ...] = (), sensitivity: Sensitivity = "normal",
                 uses: list[str] | tuple[str, ...] = ("search",), reason: str | None = None,
                 now: datetime | None = None) -> AddResult:
    """Add a file as a new document or a new version of ``doc_key``. Re-adding identical bytes changes nothing."""
    if not KEY.match(doc_key or ""):
        raise LibraryError("The document key must be 2-80 characters: lowercase letters, digits, dots, dashes or underscores.")
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in TYPES:
        raise LibraryError(f"Unsupported file type '{ext or '(none)'}': add .txt, .md, .html or .pdf files.")
    if sensitivity not in ("normal", "restricted", "holdout"):
        raise LibraryError(f"Unknown sensitivity '{sensitivity}'.")
    bad = [u for u in uses if u not in USES]
    if bad:
        raise LibraryError(f"Unknown use(s): {', '.join(bad)}.")
    if not source.strip() or not granted_by.strip() or not basis.strip():
        raise LibraryError("Say where the document came from, who allows its use and on what basis.")
    raw = p.read_bytes()
    if len(raw) > MAX_BYTES:
        raise LibraryError(f"The file is larger than {MAX_BYTES // 1_000_000} MB.")
    if not raw.strip():
        raise LibraryError("The file is empty.")
    now = now or utcnow()
    origin = _origin(settings)
    sha = content_hash(raw)
    prior = versions(store, doc_key)
    if prior and prior[-1].original_sha256 == sha and prior[-1].sensitivity == sensitivity:
        return AddResult(False, prior[-1], f"Already in the library as {doc_key} version {prior[-1].version}; nothing changed.")
    # the same bytes with a different mark (e.g. now restricted) is a new version too, so the change has a reason
    if prior and prior[-1].origin != origin:
        raise LibraryError(f"{doc_key} belongs to {prior[-1].origin.value} material; it cannot be revised from this home.")
    if prior and not (reason or "").strip():
        raise LibraryError(f"{doc_key} already has version {prior[-1].version}; give a reason for the revision.")
    text, pages, extractor, found_title = _extract(raw, ext, origin=origin, source=source, now=now)
    if not text.strip():
        raise LibraryError("The file is empty: it has no extractable text.")
    bodies = [(i + 1, body) for i, body in enumerate(pages)] if pages else [(None, text)]
    chunks = [(page, a, b, body[a:b]) for page, body in bodies for a, b in _chunks(body)]
    if not chunks:
        raise LibraryError("The file is empty: it has no extractable text.")
    if isinstance(published_at, datetime):
        pub = C._aware(published_at)
    elif isinstance(published_at, date):
        pub = end_of_day_cairo(published_at)
    else:
        pub = None
    n = (prior[-1].version + 1) if prior else 1
    vid = "lv_" + content_hash([doc_key, n, sha])[:24]
    version = LibraryVersion(
        version_id=vid, doc_key=doc_key, version=n, supersedes=prior[-1].version_id if prior else None,
        revision_reason=reason.strip() if prior and reason else None, title=(title or found_title or p.stem)[:300],
        file_name=p.name[:200], original_sha256=sha, extension=ext, media_type=TYPES[ext],
        language=language or detect_language(text), source=source.strip()[:300], source_url=source_url,
        published_at=pub, available_at=pub or now, recorded_at=now, sensitivity=sensitivity,
        security_ids=list(security_ids), text_sha256=content_hash(text), passages=len(chunks), extractor=extractor,
        origin=origin)
    _keep_original(settings, sha, ext, raw)                    # before the records: an orphan file is harmless
    with store.tx():
        oid = "lo_" + sha[:24]
        if store.get(LibraryOriginal, oid) is None:
            store.put(LibraryOriginal(original_id=oid, sha256=sha, size=len(raw), media_type=TYPES[ext], extension=ext,
                                      origin=origin, first_recorded_at=now), id_field="original_id")
        store.put(version, id_field="version_id")
        for i, (page, a, b, body) in enumerate(chunks):
            store.put(LibraryPassage(passage_id="lp_" + content_hash([vid, i])[:24], version_id=vid, doc_key=doc_key,
                                     ordinal=i, page=page, start=a, end=b, text=body, text_sha256=content_hash(body),
                                     origin=origin), id_field="passage_id")
        if not permissions(store, doc_key):
            _put_permission(store, doc_key, list(uses), granted_by, basis, now, origin, None, 1)
    what = "Added" if n == 1 else f"Added version {n} (supersedes version {n - 1})"
    return AddResult(True, version, f"{what}: {doc_key}, {len(chunks)} passages.")


def _put_permission(store: Store, doc_key: str, uses: list[str], by: str, basis: str, now: datetime, origin: C.Origin,
                    prev: str | None, seq: int) -> LibraryPermission:
    rec = LibraryPermission(permission_id="lpm_" + content_hash([doc_key, seq])[:24], doc_key=doc_key, seq=seq,
                            uses=[u for u in USES if u in uses], granted_by=by.strip()[:120], basis=basis.strip()[:300],
                            recorded_at=now, supersedes=prev, origin=origin)
    store.put(rec, id_field="permission_id")
    return rec


def set_permission(store: Store, doc_key: str, *, uses: list[str], granted_by: str, basis: str,
                   now: datetime | None = None) -> LibraryPermission:
    """Append a permission record for ``doc_key``; it replaces the previous one for every later use."""
    bad = [u for u in uses if u not in USES]
    if bad:
        raise LibraryError(f"Unknown use(s): {', '.join(bad)}.")
    if not granted_by.strip() or not basis.strip():
        raise LibraryError("Say who decides and on what basis.")
    vs = versions(store, doc_key)
    if not vs:
        raise LibraryError(f"No document with key {doc_key}.")
    with store.tx():
        hist = permissions(store, doc_key)
        prev = hist[-1] if hist else None
        return _put_permission(store, doc_key, list(uses), granted_by, basis, now or utcnow(), vs[-1].origin,
                               prev.permission_id if prev else None, (prev.seq + 1) if prev else 1)


# ------------------------------------------------------------------------------------------------ retrieval
def eligible(store: Store, settings: Settings, scope: Scope) -> tuple[list[LibraryVersion], Counter[str]]:
    """The version of each document that this scope may search, and why the others were left out (per document)."""
    origin = scope.origin or _origin(settings)
    cut = scope.cutoff()
    allv = store.query(LibraryVersion)
    perms = store.query(LibraryPermission)
    keep: list[LibraryVersion] = []
    why: Counter[str] = Counter()
    for key in sorted({v.doc_key for v in allv}):
        vs = sorted((v for v in allv if v.doc_key == key), key=lambda v: v.version)
        ps = sorted((p for p in perms if p.doc_key == key), key=lambda p: p.seq)
        latest = vs[-1]
        known = [v for v in vs if v.available_at <= cut and v.recorded_at <= cut]
        chosen = known[-1] if known else None
        # a mark on the version that would be used, or on the current version, excludes the document: a later "normal"
        # version never reopens an earlier marked one, and a new mark applies to every later use
        marks = {latest.sensitivity} | ({chosen.sensitivity} if chosen is not None else set())
        if latest.origin != origin:
            why["OTHER_ORIGIN"] += 1
        elif "holdout" in marks:
            why["HOLDOUT"] += 1
        elif "restricted" in marks:
            why["RESTRICTED"] += 1
        elif not ps or scope.use not in ps[-1].uses:
            why["NO_PERMISSION"] += 1
        elif chosen is not None:
            keep.append(chosen)
        elif vs[0].available_at > cut:
            why["AVAILABLE_AFTER_CUTOFF"] += 1
        else:
            why["RECORDED_AFTER_CUTOFF"] += 1
    return keep, why


def _intact(settings: Settings, v: LibraryVersion) -> bool:
    return _sha_file(original_path(settings, v.original_sha256, v.extension)) == v.original_sha256


def ask(store: Store, settings: Settings, question: str, scope: Scope) -> Answer:
    """Cited passages for a question within ``scope``, or an abstention. Nothing is generated and nothing leaves the PC."""
    q = (question or "").strip()[:QUESTION_MAX]
    origin = scope.origin or _origin(settings)
    base: dict[str, Any] = dict(question=q, cutoff=scope.cutoff(), use=scope.use, origin=origin.value,
                                assistant=assistant_state(settings))
    terms = query_terms(q)
    allowed, why = eligible(store, settings, scope)
    base.update(excluded=dict(sorted(why.items())), searched_documents=len(allowed), terms=terms)
    if not terms:
        return Answer(outcome="ABSTAIN", abstain_reason="The question has no searchable words.", **base)
    if not allowed:
        return Answer(outcome="ABSTAIN", abstain_reason="No document in the library may be searched for this question at "
                                                         "this date (see what was left out).", **base)
    by_id = {v.version_id: v for v in allowed}
    rows = sorted(passages_of(store, list(by_id)), key=lambda p: (by_id[p.version_id].doc_key, p.ordinal))
    toks = [set(index_terms(p.text)) for p in rows]
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE p USING fts5(body, tokenize='unicode61 remove_diacritics 2')")
        db.executemany("INSERT INTO p(rowid, body) VALUES (?, ?)", [(i, " ".join(index_terms(r.text))) for i, r in enumerate(rows)])
        match = " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
        hits = db.execute("SELECT rowid, bm25(p) FROM p WHERE p MATCH ? ORDER BY bm25(p), rowid", (match,)).fetchall()
    finally:
        db.close()
    need = _needed(len(terms))
    scored = []
    for rowid, bm in hits:
        got = [t for t in terms if t in toks[rowid]]
        if len(got) >= need:
            scored.append((-len(got) / len(terms), bm, rowid, got))
    scored.sort()
    out: list[Citation] = []
    per_doc: Counter[str] = Counter()
    checked: dict[str, bool] = {}
    for cov, bm, rowid, got in scored:
        r = rows[rowid]
        v = by_id[r.version_id]
        if v.version_id not in checked:
            checked[v.version_id] = _intact(settings, v)
            if not checked[v.version_id]:
                why["INTEGRITY_FAILED"] += 1
        if not checked[v.version_id] or per_doc[v.doc_key] >= MAX_PER_DOCUMENT:
            continue
        per_doc[v.doc_key] += 1
        out.append(Citation(passage_id=r.passage_id, doc_key=v.doc_key, version_id=v.version_id, version=v.version,
                            title=v.title, source=v.source, source_url=v.source_url, language=v.language, page=r.page,
                            start=r.start, end=r.end, text=r.text, available_at=v.available_at, recorded_at=v.recorded_at,
                            original_sha256=v.original_sha256, revision_reason=v.revision_reason, matched_terms=got,
                            coverage=round(-cov, 4), score=round(-bm, 6)))
        if len(out) >= MAX_PASSAGES:
            break
    base["excluded"] = dict(sorted(why.items()))
    if not out:
        return Answer(outcome="ABSTAIN", abstain_reason="No permitted passage contains enough of the question's words, so "
                                                         "nothing is cited. The library does not guess.", **base)
    n = len({c.doc_key for c in out})
    note = (f"These passages come from {n} different documents. They are shown separately and are not reconciled; "
            "check which source is newer and more authoritative.") if n > 1 else None
    return Answer(outcome="CITED_PASSAGES", passages=out, sources=n, conflict_note=note, **base)


def ingest_demo_library(store: Store, settings: Settings, fixtures_dir: Path) -> int:
    """Load the fictional demo documents (``fixtures/library/manifest.json``) with fixed times, so the demo is repeatable.
    A file already stored under its key, in any version, is skipped. Returns the number of versions added."""
    import json

    if settings.mode != "demo":
        raise LibraryError("Demo documents go only into a demo home.")
    manifest = json.loads((fixtures_dir / "manifest.json").read_text(encoding="utf-8"))
    n = 0
    for d in manifest["documents"]:
        path = fixtures_dir / d["file"]
        if any(v.original_sha256 == content_hash(path.read_bytes()) for v in versions(store, d["key"])):
            continue
        r = add_document(store, settings, path, doc_key=d["key"], source=d["source"], granted_by="demo fixture",
                         basis="fictional demo material", published_at=date.fromisoformat(d["published"]) if d.get("published") else None,
                         language=d.get("language"), sensitivity=d.get("sensitivity", "normal"), uses=d.get("uses", ["search"]),
                         reason=d.get("reason"), now=datetime.fromisoformat(d["recorded"]))
        n += int(r.created)
    return n


__all__ = ["add_document", "ask", "catalogue", "eligible", "permissions", "set_permission", "verify", "versions",
           "Answer", "Citation", "LibraryError", "Scope", "EXCLUSION_TEXT"]
