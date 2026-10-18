"""DR-013A stage T1: owner-verified transcripts of image-only (PDF) notice captures, in ``<ca-notice root>/transcripts/``.

A transcript is the notice region of ONE page, typed or read by someone and compared by the OWNER, interactively, with a render of
the page. Print headers and footers (including the page URL) are never part of the text, so the owner-asserted footer URL can never
satisfy a quote. Records are append-only and content-hashed; every load re-hashes the capture, the text file and the render.
Verification is the owner's attestation (OWNER_ASSERTED), not an authenticated check; agents must not run it.

The gate refuses a CLI run whose stdin is not a console (NUL, a file, a pipe). A process that holds a hidden console (for example
``< CONIN$`` from an agent shell) passes the gate and then blocks on the phrase without writing anything. Beyond that: the ``_isatty``, ``_input`` and ``_append``
hooks let in-process Python write a VERIFY or REVOKE. The barrier against agents is the worker rule, not the code.
"""
from __future__ import annotations

import ctypes
import hashlib
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Callable

from egxlab.ops.ca_notice import CaNoticeRefused, _append, _id, _now, _read, load_registry
from egxlab.ops.owner_capture import OWNER_CAPTURE_ROOT, OwnerCaptureRefused, load_owner_capture
from egxlab.ops.rules_evidence import norm_text

SCHEMA = "ca-transcript/1"
VERIFICATION_SCHEMA = "ca-verification/1"
DPI = 150
METHODS = ("PDF_TEXT_LAYER", "OCR", "OWNER_TYPED", "ASSISTANT_VISUAL_READING")
DETAIL_NEEDED = {"PDF_TEXT_LAYER": "the library and its version", "OCR": "the engine, version, language and settings",
                 "ASSISTANT_VISUAL_READING": "the model id"}
OMITTABLE = ("PRINT_HEADER_FOOTER", "SITE_NAVIGATION", "CHAT_WIDGET", "COOKIE_BANNER", "IMAGE_WITHOUT_TEXT")
COMPLETENESS = "the text contains every character of the notice region of this page; only the listed categories are omitted"
INTERACTIVE_ONLY = "verification is interactive and owner-only; agents must not run it"
RULE_ID = "ca-notice"


def _dir(root: Path) -> Path:
    return Path(root) / "transcripts"


def _tr(root: Path) -> list[dict[str, Any]]:
    return _read(_dir(root) / "transcripts.jsonl", "transcript_id")


def _vf(root: Path) -> list[dict[str, Any]]:
    return _read(_dir(root) / "verifications.jsonl", "verification_id")


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _store(root: Path, sub: str, ext: str, data: bytes) -> str:
    sha = _sha(data)
    p = _dir(root) / sub / f"{sha}.{ext}"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return sha


def _file(root: Path, sub: str, ext: str, sha: str, what: str) -> bytes:
    p = _dir(root) / sub / f"{sha}.{ext}"
    if not p.is_file():
        raise CaNoticeRefused(f"the transcript {what} {p.name} is missing")
    data = p.read_bytes()
    if _sha(data) != sha:
        raise CaNoticeRefused(f"the transcript {what} {p.name} was modified: its sha256 no longer matches")
    return data


def _text_ok(text: str, url: str, host: str) -> None:
    if not text.strip():
        raise CaNoticeRefused("the transcript text is empty")
    if text[:1] == chr(0xFEFF):
        raise CaNoticeRefused("the transcript text starts with a UTF-8 byte-order mark: save it without BOM")
    if not unicodedata.is_normalized("NFC", text):
        raise CaNoticeRefused("the transcript text is not NFC-normalised")
    if any(0xFB50 <= ord(c) <= 0xFDFF or 0xFE70 <= ord(c) <= 0xFEFF for c in text):
        raise CaNoticeRefused("the transcript text contains Arabic presentation forms (U+FB50-FDFF, U+FE70-FEFF): use logical order")
    flat, h = norm_text(text), (host or "").lower()
    squeezed = norm_text(re.sub("[" + r"\s" + chr(0x2026) + "]+", "", text))                   # a footer wrapped or elided inside the URL
    cut = [m.group(1) for m in re.finditer("://([^" + r"\s" + chr(0x2026) + "]{3,})", text.lower())]                # a host elided after "://"
    if norm_text(url) in flat or (h and (f"://{h}" in flat or f"{h}/" in flat or f"://{h}" in squeezed or any(h.startswith(c) for c in cut))):
        raise CaNoticeRefused("the transcript text contains the capture URL or a fragment of it: the print header/footer must be omitted")


def _utf8(path: Path, what: str) -> bytes:
    data = Path(path).read_bytes()
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as e:
        raise CaNoticeRefused(f"{what} is not valid UTF-8") from e
    return data


# ------------------------------------------------------------------------------------------------------------- transcribe
def transcribe(root: Path, *, source_sha256: str, capture_root: Path | None = None, page: int, language: str, text_path: Path,
               method: str, method_detail: str | None, omitted_regions: list[str], completeness_confirmed: bool,
               produced_by: str, supersedes: str | None = None,
               machine_transcript_path: Path | None = None) -> tuple[dict[str, Any], bool]:
    """Store the transcript text and the page render, then append the sidecar. Returns (sidecar, newly_appended)."""
    import pymupdf

    root = Path(root)
    try:
        meta, body = load_owner_capture(Path(capture_root or OWNER_CAPTURE_ROOT), RULE_ID, source_sha256)
    except OwnerCaptureRefused as e:
        raise CaNoticeRefused(f"capture does not load: {e}") from e
    if meta.get("content_type") != "application/pdf":
        raise CaNoticeRefused("transcripts are only for captures without usable text (PDF)")
    try:
        doc = pymupdf.open(stream=body, filetype="pdf")
    except Exception as e:                                           # noqa: BLE001 - any parser failure is a refusal
        raise CaNoticeRefused(f"the capture is not a readable PDF: {e}") from e
    if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= doc.page_count:
        raise CaNoticeRefused(f"page {page!r} must be an integer from 1 to {doc.page_count}")
    if method not in METHODS:
        raise CaNoticeRefused(f"unknown method {method!r}; one of {', '.join(METHODS)}")
    if method in DETAIL_NEEDED and not (method_detail or "").strip():
        raise CaNoticeRefused(f"{method} needs method_detail naming {DETAIL_NEEDED[method]}")
    if not (language or "").strip() or not (produced_by or "").strip():
        raise CaNoticeRefused("language and produced_by are required")
    raw = _utf8(text_path, "the transcript text file")
    _text_ok(raw.decode("utf-8"), meta["url"], meta["host"])
    regions = list(omitted_regions or [])
    if any(r not in OMITTABLE for r in regions):
        raise CaNoticeRefused(f"unknown omitted region; allowed: {', '.join(OMITTABLE)}")
    if "PRINT_HEADER_FOOTER" not in regions:
        raise CaNoticeRefused("omitted_regions must include PRINT_HEADER_FOOTER (the print footer is always omitted)")
    if completeness_confirmed is not True:
        raise CaNoticeRefused("completeness must be confirmed: " + COMPLETENESS)
    machine = _utf8(machine_transcript_path, "the machine transcript file") if machine_transcript_path else None
    trs = _tr(root)
    png = doc[page - 1].get_pixmap(dpi=DPI, alpha=False).tobytes("png")
    rec = {"schema": SCHEMA, "source_sha256": meta["sha256"], "rule_id": RULE_ID, "page": page, "language": language.strip(),
           "text_sha256": _sha(raw), "method": method, "method_detail": (method_detail or "").strip() or None,
           "machine_transcript_sha256": _sha(machine) if machine is not None else None, "render_sha256": _sha(png),
           "render_tool": f"PyMuPDF {pymupdf.VersionBind}", "dpi": DPI, "alpha": False, "omitted_regions": sorted(set(regions)),
           "completeness": COMPLETENESS, "supersedes": supersedes, "produced_at": _now(), "produced_by": produced_by.strip()}
    same = lambda t: {k: v for k, v in t.items() if k not in ("transcript_id", "produced_at")} == \
        {k: v for k, v in rec.items() if k != "produced_at"}                                        # noqa: E731
    again = next((t for t in trs if same(t)), None)
    if again:                                                              # an exact retry is a no-op
        return again, False
    if supersedes:
        old = next((t for t in trs if t["transcript_id"] == supersedes), None)
        if old is None or old["source_sha256"] != meta["sha256"] or old["page"] != page:
            raise CaNoticeRefused("supersedes must name a transcript of the same capture and page")
        if any(t.get("supersedes") == supersedes for t in trs):
            raise CaNoticeRefused("that transcript is already superseded")
    rec["transcript_id"] = _id(rec, "transcript_id")
    _store(root, "text", "txt", raw)
    _store(root, "render", "png", png)
    if machine is not None:
        _store(root, "text", "txt", machine)
    return rec, _append(_dir(root) / "transcripts.jsonl", rec, "transcript_id")


# ---------------------------------------------------------------------------------------------------------- verification
def _console_stdin() -> bool:
    """True only for a real console: a tty, and on Windows a handle GetConsoleMode accepts (the NUL device passes ``isatty``).

    Refuses a CLI run whose stdin is NUL, a file or a pipe. It does not detect a hidden console: ``< CONIN$`` from an agent shell
    passes and then blocks on the phrase without writing anything."""
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return False
        if sys.platform == "win32":
            import msvcrt

            return bool(ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(sys.stdin.fileno()), ctypes.byref(ctypes.c_ulong())))
        return True
    except Exception:                                                      # noqa: BLE001 - any doubt means not interactive
        return False


def _interactive(_isatty: Callable[[], bool] | None) -> None:
    if not (_isatty or _console_stdin)():
        raise CaNoticeRefused(INTERACTIVE_ONLY)


def _typed(_input: Callable[[str], str], prompt: str, phrase: str) -> None:
    try:
        typed = _input(prompt)
    except (EOFError, KeyboardInterrupt) as e:
        raise CaNoticeRefused("no confirmation phrase was typed: nothing recorded") from e
    if typed.strip() != phrase:
        raise CaNoticeRefused("the confirmation phrase was not typed exactly: nothing recorded")


def verify_transcript(root: Path, transcript_id: str, verified_by: str, *, _input: Callable[[str], str] = input,
                      _isatty: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Owner only. Shows the ids and the render path, then needs the exact phrase ``I VERIFY <first 12 of the transcript id>``.

    The gate stops CLI runs without a console; the ``_isatty``/``_input``/``_append`` hooks still let in-process Python write a VERIFY.
    The barrier against agents is the worker rule, not this code."""
    _interactive(_isatty)
    root = Path(root)
    if not (verified_by or "").strip():
        raise CaNoticeRefused("verified_by is required")
    t = next((x for x in _tr(root) if x["transcript_id"] == transcript_id), None)
    if t is None:
        raise CaNoticeRefused(f"unknown transcript {transcript_id!r}")
    _file(root, "text", "txt", t["text_sha256"], "text")
    _file(root, "render", "png", t["render_sha256"], "render")
    render = _dir(root) / "render" / f"{t['render_sha256']}.png"
    print(f"transcript {t['transcript_id']}\ntext sha256   {t['text_sha256']}\nrender sha256 {t['render_sha256']}\nrender file   {render}")
    print("Compare the WHOLE text with the render, character for character, including numbers, dates and clauses.")
    phrase = f"I VERIFY {t['transcript_id'][:12]}"
    _typed(_input, f"Type exactly '{phrase}' to verify: ", phrase)
    v = {"schema": VERIFICATION_SCHEMA, "kind": "VERIFY", "transcript_id": t["transcript_id"], "text_sha256": t["text_sha256"],
         "render_sha256": t["render_sha256"], "source_sha256": t["source_sha256"],
         "statement": f"I compared the whole text with render {t['render_sha256']}; it matches the notice region character for "
                      "character, including numbers, dates and clauses",
         "attestation": "OWNER_ASSERTED", "verified_by": verified_by.strip(), "verified_at": _now()}
    v["verification_id"] = _id(v, "verification_id")
    _append(_dir(root) / "verifications.jsonl", v, "verification_id")
    return v


def revoke_verification(root: Path, verification_id: str, reason: str, verified_by: str, *, _input: Callable[[str], str] = input,
                        _isatty: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Owner only, interactive, and needs ``I REVOKE <first 12 of the verification id>``. Appends a REVOKE; the transcript is
    unverified again unless a later VERIFY exists."""
    _interactive(_isatty)
    root = Path(root)
    if not (reason or "").strip() or not (verified_by or "").strip():
        raise CaNoticeRefused("reason and verified_by are required")
    vs = _vf(root)
    target = next((v for v in vs if v["verification_id"] == verification_id and v["kind"] == "VERIFY"), None)
    if target is None:
        raise CaNoticeRefused(f"{verification_id!r} is not a recorded VERIFY")
    if any(v["kind"] == "REVOKE" and v["revokes"] == verification_id for v in vs):
        raise CaNoticeRefused("that verification is already revoked")
    print(f"verification {target['verification_id']}\ntranscript   {target['transcript_id']}\nreason       {reason.strip()}")
    phrase = f"I REVOKE {target['verification_id'][:12]}"
    _typed(_input, f"Type exactly '{phrase}' to revoke: ", phrase)
    r = {"schema": VERIFICATION_SCHEMA, "kind": "REVOKE", "revokes": verification_id, "transcript_id": target["transcript_id"],
         "reason": reason.strip(), "attestation": "OWNER_ASSERTED", "verified_by": verified_by.strip(), "verified_at": _now()}
    r["verification_id"] = _id(r, "verification_id")
    _append(_dir(root) / "verifications.jsonl", r, "verification_id")
    return r


# ------------------------------------------------------------------------------------------------------------------- use
def load_transcript_for_use(root: Path, transcript_id: str, capture_root: Path | None = None) -> tuple[dict[str, Any], dict[str, Any], str]:
    """(sidecar, VERIFY record, normalised text) of ONE current, verified, unmodified transcript, or CaNoticeRefused."""
    root = Path(root)
    trs = _tr(root)
    vs = _vf(root)
    t = next((x for x in trs if x["transcript_id"] == transcript_id), None)
    if t is None:
        raise CaNoticeRefused(f"unknown transcript {transcript_id!r}")
    text = _file(root, "text", "txt", t["text_sha256"], "text")
    _file(root, "render", "png", t["render_sha256"], "render")
    try:
        meta, _ = load_owner_capture(Path(capture_root or OWNER_CAPTURE_ROOT), RULE_ID, t["source_sha256"])
    except OwnerCaptureRefused as e:
        raise CaNoticeRefused(f"capture does not load: {e}") from e
    if meta["sha256"] != t["source_sha256"]:
        raise CaNoticeRefused("the capture is not the transcript's source")
    gone = {x["supersedes"] for x in trs if x.get("supersedes")}
    if transcript_id in gone:
        raise CaNoticeRefused(f"TEXT_BASIS_SUPERSEDED: transcript {transcript_id} is superseded by a later transcript")
    if any(x["transcript_id"] != transcript_id and x["transcript_id"] not in gone and x["source_sha256"] == t["source_sha256"]
           and x["page"] == t["page"] for x in trs):
        raise CaNoticeRefused(f"TRANSCRIPT_AMBIGUOUS: another current transcript exists for page {t['page']} of this capture; "
                              "supersede one explicitly")
    revoked = {v["revokes"] for v in vs if v["kind"] == "REVOKE"}
    live = [v for v in vs if v["kind"] == "VERIFY" and v["transcript_id"] == transcript_id and v["verification_id"] not in revoked
            and (v["text_sha256"], v["render_sha256"], v["source_sha256"]) == (t["text_sha256"], t["render_sha256"], t["source_sha256"])]
    if not live:
        raise CaNoticeRefused(f"TRANSCRIPT_UNVERIFIED: transcript {transcript_id} has no current owner verification")
    return t, live[-1], norm_text(text.decode("utf-8"))


# --------------------------------------------------------------------------------------- state and lineage for the evaluator
def transcript_state(root: Path) -> dict[str, set[str]]:
    """Which transcripts, verifications and registry entries are still current (for ``notice_events.evaluate``)."""
    trs, vs = _tr(Path(root)), _vf(Path(root))
    gone = {t["supersedes"] for t in trs if t.get("supersedes")}
    revoked = {v["revokes"] for v in vs if v["kind"] == "REVOKE"}
    cur_t = {t["transcript_id"] for t in trs} - gone
    cur_v = {v["verification_id"] for v in vs if v["kind"] == "VERIFY"} - revoked
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for e in load_registry(Path(root)):
        latest[(e["isin"], e["host"])] = e
    reg = {e["entry_id"] for e in latest.values() if e["kind"] == "REGISTER"
           and all(i in cur_t for i in e.get("transcript_ids") or []) and all(i in cur_v for i in e.get("verification_ids") or [])}
    return {"transcripts": cur_t, "verifications": cur_v, "registry": reg}


def lineage(root: Path, versions: list[dict[str, Any]]) -> dict[str, Any]:
    """Transcript and verification lineage of the given versions (and of the registry entries they froze), for ``report.json``."""
    root = Path(root)
    reg = {e["entry_id"]: e for e in load_registry(root)}
    tids: list[str] = []
    vids: list[str] = []
    for src in [*versions, *(reg[v["registry_entry_id"]] for v in versions if v.get("registry_entry_id") in reg)]:
        tids += [i for i in src.get("transcript_ids") or [] if i not in tids]
        vids += [i for i in src.get("verification_ids") or [] if i not in vids]
    by_id = {t["transcript_id"]: t for t in _tr(root)}
    sha = lambda p: _sha(p.read_bytes()) if p.exists() else None                                    # noqa: E731
    return {"transcripts": [{"transcript_id": i, "text_sha256": by_id.get(i, {}).get("text_sha256"),
                             "render_sha256": by_id.get(i, {}).get("render_sha256"), "method": by_id.get(i, {}).get("method")}
                            for i in tids],
            "verification_ids": vids, "transcripts_jsonl_sha256": sha(_dir(root) / "transcripts.jsonl"),
            "verifications_jsonl_sha256": sha(_dir(root) / "verifications.jsonl")}
