"""A cited, deterministic report over one point-in-time snapshot — written by a rule, not by a model.

The snapshot in ``newsdoc.export`` answers "what did this system know at that instant". This module turns that
body into prose, and adds nothing to it. Three properties hold the slice together.

* **Nothing appears without its citation.** Every fact row carries the document, page, anchor and the review that
  put it in force; every tag carries the rule id and the sentence it fired on. A row whose document is unknown says
  so in the cell — it is not quietly dropped and it is not decorated with a plausible source.
* **The renderer computes no facts.** It reads only the snapshot body, so the numbers in the report are the numbers
  in the export, character for character, and re-rendering the same body gives the same bytes. If a reader wants a
  different number they have to change what is *on the record*, not what is *written down*.
* **Emptiness and refusal are stated, not hidden.** A report with no confirmed fact says that, and counts what is
  waiting in review instead. Source states include UNKNOWN, blocked and stale with their evidence sentence, because
  a clean-looking report over an unprobed source is the most misleading thing this layer could produce.
* **Access is the snapshot's, not the renderer's.** ``render`` and ``save`` ask the export for one stated *use* on
  the serving axis and the markdown repeats what it was not allowed to show, with the reason and the record it came
  from. A withheld document's title, excerpt and numbers are simply absent — the report never keeps their shape and
  blanks the contents. Neither function takes the records-only reading: writing an artifact is a serving.
* **Reproduction reads a file.** ``save`` leaves the canonical body and its hashes beside the markdown, and ``replay``
  hands those bytes back by the digest in the name — the only way to say "these are the bytes that went out", since
  re-running a serving after an access change produces different bytes and a different digest. A digest that was
  never issued is refused in words.

Directional-control characters in any document-supplied text are replaced by their code point (``[U+202E]``) and the
report says that it did so: an excerpt is evidence about a page, not instructions to whoever renders it.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from egxlab import contracts as C
from egxlab.config import Settings
from egxlab.db.store import Store
from egxlab.newsdoc import export as X

REPORT_VERSION = "newsdoc.report/1"
MISSING = "not stated"
EXCERPT_MAX = 160


class ReportReplayError(RuntimeError):
    """No issued bytes can be handed back for the artifact asked for — and nothing is computed in their place.

    A failed replay is the answer, not an obstacle to route around: if the digest was never issued, the honest
    statement is that this system issued nothing, and a freshly rendered look-alike would be evidence for a claim
    it cannot support.
    """


def _refuse_reconstruction(what: str, records_only: X.AuditRequest | None) -> None:
    """A serving is a serving. ``newsdoc/export.py`` holds the bounded read; this holds the issuance."""
    if records_only is not None:
        raise ValueError(
            f"report.{what} serves, so it does not take records_only: an artifact written from a records-only "
            f"reconstruction would be a new issuance carrying the name of a reproduction, and the standing record "
            f"is what decides whether text may be handed on now. Read the bytes that were issued with "
            f"newsdoc.report.replay(digest), or render the reconstruction yourself with "
            f"newsdoc.report.to_markdown(newsdoc.export.snapshot(..., records_only=...), mode=...) and let it say "
            f"what it is")

# Bi-directional and zero-width controls can reorder a rendered line while leaving the stored bytes untouched.
_CONTROL = re.compile(r"[\u202a-\u202e\u2066-\u2069\ufeff\u200b-\u200f]")
_NEWLINE = re.compile(r"\s*[\r\n]+\s*")


def _cell(value: Any) -> str:
    """One markdown table cell: collapsed, pipe-escaped, control characters named rather than obeyed."""
    text = MISSING if value is None or value == "" else str(value)
    text = _CONTROL.sub(lambda m: f"[U+{ord(m.group(0)):04X}]", text)
    return _NEWLINE.sub(" ", text).replace("|", "\\|")


def _excerpt(text: Any) -> str:
    body = _cell(text)
    return body if len(body) <= EXCERPT_MAX else body[:EXCERPT_MAX] + "…"


def _cite(fact: dict) -> str:
    """Where this number came from, in the order a reader would check it."""
    parts = []
    parts.append(f"doc `{fact['doc_key']}`" if fact.get("doc_key") else "doc **unknown**")
    if fact.get("page") is not None:
        parts.append(f"p.{fact['page']}")
    if fact.get("anchor"):
        parts.append(f"anchor `{_cell(fact['anchor'])}`")
    if fact.get("row_label"):
        parts.append(f"label `{_cell(fact['row_label'])}`")
    parts.append(f"reviewed {_cell(fact.get('confirmed_at'))} by `{_cell(fact.get('confirmed_by'))}` "
                 f"via `{_cell(fact.get('confirmation_method'))}`")
    parts.append(f"obs `{fact['observation_id']}`" if fact.get("observation_id") else "obs **unknown**")
    return "; ".join(parts)


def banner(mode: str, as_of: datetime, digest: str) -> list[str]:
    """What may be believed about this text — derived from the state that produced it, never asserted."""
    lines = []
    if mode == "demo":
        lines.append("**DEMO home — synthetic fixtures in a temporary directory. Nothing here is evidence about a "
                     "real issuer, and no real source was contacted to produce it.**")
    else:
        lines.append("**REAL home — this home admits records of origin REAL and MANUAL (owner-supplied). REAL does "
                     "not mean VERIFIED: records are used as stored, each with the origin and citation below.**")
    lines.append(f"Written by rule `{REPORT_VERSION}` over export `{X.EXPORT_VERSION}` at instant "
                 f"`{as_of.isoformat()}`. No model wrote any sentence in this report.")
    lines.append(f"Snapshot digest `{digest}` — the same state re-renders to the same bytes; a different digest "
                 f"means different rows, not different wording.")
    lines.append("Two things bound this view, and they are not the same thing. *Later writes*: anything this "
                 "system wrote after the instant above is absent for the rows that carry a write clock "
                 "(``persisted_at``) — attempts, extractions, reviews and tags are each placed no earlier than "
                 "the later of the clock they declare and the clock they were written at, so a later "
                 "review, correction or rejection cannot reach back. Document and permission rows carry no such "
                 "column: ``newsdoc.capture`` sets their recorded instant from this same clock, but a filing made "
                 "outside capture declares its own, so those rows are counted separately rather than promised. "
                 "Counts of the rows this view rests on that carry no write clock appear under *Not handed on* — "
                 "for those the bound is the clock their writer declared, and this report says which is which "
                 "instead of claiming more. Source-health "
                 "rows are in that second group: their state is derived from the bounded attempts of the window, "
                 "while the health record itself carries the window's instant, not a write clock.")
    lines.append("*Current restrictions*: a report newly rendered at an old instant is also gated on the record "
                 "as it stands today, so a document the owner withdrew or marked since that instant is held back "
                 "here rather than riding out of an old report. That is why re-rendering an older instant can "
                 "give different text from the one first issued; the bytes already issued are kept unchanged, in "
                 "the file this pass wrote, and are reproduced by reading *that file* back by its digest "
                 "(``newsdoc.report.replay``) — never by re-running a serving and calling its new bytes the old "
                 "ones.")
    lines.append("Research and manual decision support only: this places no order and is not investment advice.")
    return lines


def to_markdown(body: dict[str, Any], *, mode: str) -> str:
    """The snapshot body as markdown. Pure function of ``body`` and the home's mode — no store, no clock.

    ``mode`` is a property of the home, not of the rows, so it is passed in rather than folded into the body: the
    digest keeps covering exactly the rows, and a demo and a real home holding the same rows share a digest while
    saying different things about what those rows are.
    """
    counts = body["counts"]
    access = body["access"]
    lines = [f"# News and document evidence — as of {body['as_of']}", ""]
    lines += banner(mode, datetime.fromisoformat(body["as_of"]), body["digest"])
    lines += ["", f"Rows on record: {counts['facts']} confirmed fact(s), {counts['events']} event tag(s), "
                  f"{counts['documents']} document version(s), {counts['sources']} source(s). "
                  f"Held back from this instant: {counts['excluded']} reading(s) in another review state.", ""]
    axis = access.get("axis", "served")
    gating = (f"Gated for use `{access['use']}` on the **{axis}** axis: "
              f"{access['withheld']['documents']} document row(s), {access['withheld']['facts']} fact row(s) and "
              f"{access['withheld']['events']} event row(s) were not allowed to appear. A grant written after this "
              f"instant opens nothing here; a withdrawal or mark written after it holds this view back all the "
              f"same, because a report handed to a reader is gated on the standing record as well as the instant.")
    if axis != "served":
        asked = access.get("requested_by") or "**not stated**"
        why = access.get("purpose") or "**not stated**"
        marked = access.get("marked_versions") or []
        gating += (f" This body is a records-only reconstruction — asked for by `{asked}` to check `{why}`, gated "
                   f"on the instant's own grants and on nothing since. It is not a serving, not a view to hand on, "
                   f"and not a reproduction of anything already issued: an issued artifact is the file in the "
                   f"reports directory, and its bytes are read back by digest.")
        if marked:
            gating += (f" {len(marked)} version(s) of an otherwise-readable key carry a restrictive mark on their "
                       f"own row and are named in *What this use was not shown* rather than listed here.")
    lines += [gating, ""]

    lines += ["## Confirmed facts", ""]
    if body["facts"]:
        lines += ["| Security | Metric | Value | Unit | Currency | Period | Scope | As printed | Where it came from |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for f in body["facts"]:
            lines.append(f"| {_cell(f['security_id'])} | {_cell(f['metric'])} | {_cell(f['value'])} | "
                         f"{_cell(f['unit'])} | {_cell(f['currency'])} | {_cell(f['period'])} | "
                         f"{_cell(f['scope'])} | {_cell(f['raw_text'])} ({_cell(f['digit_script'])}, "
                         f"sign {_cell(f['sign'])}) | {_cite(f)} |")
    else:
        lines.append(f"No fact was confirmed at this instant. {counts['excluded']} reading(s) exist in another "
                     f"review state and are listed under *Not handed on*; absence is not agreement.")
    lines.append("")

    lines += ["## Event tags", ""]
    if body["events"]:
        lines += ["| Type | Stage | Link | Security / issuer | Period | Rule | Document | The sentence it fired on |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for e in body["events"]:
            who = e["security_id"] or e["issuer_id"] or "unmatched"
            lines.append(f"| {_cell(e['event_type'])} | {_cell(e['event_status'])} | {_cell(e['link_status'])} | "
                         f"{_cell(who)} | {_cell(e['period'])} | `{_cell(e['rule_id'])}` "
                         f"(`{_cell(e['rule_version'])}`) | `{_cell(e['doc_key'])}` | {_excerpt(e['excerpt'])} |")
    else:
        lines.append("No event tag was visible at this instant.")
    lines.append("")

    lines += ["## Documents held", ""]
    if body["documents"]:
        lines += ["| Document | v | Title | Origin | Publication the source states | Available here | Recorded here "
                  "| Original |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for d in body["documents"]:
            lines.append(f"| `{_cell(d['doc_key'])}` | {d['version']} | {_cell(d['title'])} | {_cell(d['origin'])} | "
                         f"{_cell(d['published_at'])} | {_cell(d['available_at'])} | {_cell(d['recorded_at'])} | "
                         f"`{str(d['original_sha256'])[:12]}…` |")
        lines.append("")
        lines.append("*A date a page prints is a claim, not availability: the two columns above are never merged.*")
    else:
        lines.append("No document version was available at this instant.")
    lines.append("")

    lines += ["## Source states", ""]
    if body["sources"]:
        for s in body["sources"]:
            lines.append(f"- `{_cell(s['source_id'])}` — **{_cell(s['state'])}** over {_cell(s.get('attempts'))} "
                         f"attempt(s): {_cell(s['reason'])}")
    else:
        lines.append("- No source had an attempt on record at this instant, so no source can be reported healthy.")
    lines.append("")

    lines += ["## Not handed on", ""]
    if body["excluded"]:
        for status in sorted(body["excluded"]):
            lines.append(f"- `{status}`: {body['excluded'][status]} reading(s) — visible in the review view, absent "
                         f"from the quantitative feed.")
    else:
        lines.append("- Nothing was held back: no candidate, rejection or quarantine row was on record at this "
                     "instant. This is a count over the rows that exist, not a claim that extraction is complete.")
    for note in body["notes"]:
        lines.append(f"- {note}")
    lines.append("")

    lines += ["## What this use was not shown", ""]
    marked = access.get("marked_versions") or []
    if access["documents"]:
        for row in access["documents"]:
            lines.append(f"- `{_cell(row['doc_key'])}` — `{_cell(row['reason'])}`: {_cell(row['detail'])}")
        lines.append("")
        lines.append("*Only the key, the reason and the rule remain in this section. The title, the page text and "
                     "any number taken from it are absent above, and a withheld row is never replaced by a "
                     "placeholder that keeps its shape.*")
    elif not marked:
        lines.append(f"- Nothing was withheld for use `{_cell(access['use'])}` on the {_cell(axis)} axis: every "
                     f"document row above had a grant in force at the instant and none since, and no mark against "
                     f"either the version in force then or the one standing now.")
    if marked:
        lines.append(f"- {len(marked)} version(s) of a key this use may otherwise read carry a restrictive mark on "
                     f"their **own** row, so their titles are held out of the document list:")
        for row in marked:
            lines.append(f"  - `{_cell(row['doc_key'])}` version {row['version']} — marked "
                         f"`{_cell(row['mark'])}`")
        lines.append("*A normal later version of the same key does not make a marked version's title readable. "
                     "Fact and event rows cite the document key and never a version id, so this is the account of "
                     "the titles held back — not a claim that every number under this key came from an unmarked "
                     "version.*")
    ungoverned = access["ungoverned"]
    if ungoverned["facts"] or ungoverned["events"]:
        lines.append(f"- {ungoverned['facts']} fact row(s) and {ungoverned['events']} event row(s) cite no library "
                     f"document, so no grant governs them. They are reported as ungoverned, not as permitted.")
    lines.append("")

    lines += ["## Which field answers which question", ""]
    lines += ["| Question | Field on the record |", "| --- | --- |"]
    for row in body["vocabulary"]:
        lines.append(f"| {_cell(row['question'])} | {_cell(row['field'])} |")
    lines += ["", f"Policy `{body['policy']}`, rules `{body['rule_version']}`, report `{REPORT_VERSION}`.", ""]
    return "\n".join(lines)


def render(store: Store, settings: Settings, as_of: datetime, *, security_id: str | None = None,
           source_ids: list[str] | None = None, use: str = X.USE_DEFAULT,
           records_only: X.AuditRequest | None = None) -> dict[str, Any]:
    """The snapshot plus its markdown, served. Returns text and the body it was rendered from, and writes nothing.

    ``use`` is stated rather than defaulted away: the same instant rendered for two uses is two different
    documents, and the report names which one the reader is holding.

    A rendered report is always gated on the standing record as well as the instant, and ``records_only`` is
    refused rather than ignored. A markdown of a reconstruction is still producible — ``to_markdown`` takes any body
    and names the axis and the ask inside it — but this function is the door a *report* comes out of, and a report
    is something a reader is handed.
    """
    _refuse_reconstruction("render", records_only)
    body = X.snapshot(store, as_of, security_id=security_id, source_ids=source_ids, use=use)
    markdown = to_markdown(body, mode=settings.mode)
    return {"markdown": markdown, "snapshot": body, "digest": body["digest"],
            "markdown_sha256": C.content_hash(markdown), "report_version": REPORT_VERSION}


def save(store: Store, settings: Settings, as_of: datetime, *, security_id: str | None = None,
         source_ids: list[str] | None = None, use: str = X.USE_DEFAULT,
         records_only: X.AuditRequest | None = None, dest_root: Path | None = None) -> Path:
    """Issue the report under ``reports/``, named by its own digest, and keep the body it was rendered from beside it.

    Two files, one artifact: the markdown a reader holds and the canonical envelope that says which body, which
    mode and which markdown hash those bytes came from. Reports ride along in the backup, and the digest in the name
    is what makes that copy checkable. An issued report is never rewritten: a later access change saves under a new
    digest and the old file stays for audit.

    Like ``render``, this is a serving and refuses ``records_only`` — the bypass the previous version carried could
    write a new report containing material the standing record had taken back, which is a new issuance wearing the
    name of a reproduction.
    """
    _refuse_reconstruction("save", records_only)
    out = render(store, settings, as_of, security_id=security_id, source_ids=source_ids, use=use)
    root = Path(dest_root) if dest_root else settings.reports_dir
    root.mkdir(parents=True, exist_ok=True)
    stamp = as_of.strftime("%Y%m%dT%H%M%SZ")
    who = security_id or "all-securities"
    stem = f"news-{stamp}-{who}-{out['digest'][:12]}"
    envelope = {"report_version": REPORT_VERSION, "mode": settings.mode, "digest": out["digest"],
                "markdown_sha256": out["markdown_sha256"],
                "identity": {"as_of": as_of.isoformat(), "use": use, "security_id": security_id,
                             "source_ids": list(source_ids) if source_ids else None},
                "snapshot": out["snapshot"]}
    wanted = {root / f"{stem}.md": out["markdown"], root / f"{stem}.json": C.canonical_json(envelope) + "\n"}
    for path, text in wanted.items():
        if path.exists() and path.read_text(encoding="utf-8") != text:
            raise RuntimeError(f"{path.name} already holds different bytes; the digest in the name says it should not")
        if not path.exists():
            path.write_text(text, encoding="utf-8")
    return root / f"{stem}.md"


def replay(settings: Settings, digest: str, *, dest_root: Path | None = None) -> dict[str, Any]:
    """Hand back the bytes one issued artifact carries, or refuse in words — this reads files, never the store.

    ``digest`` is the artifact's identity: the 64-character digest its name ends with, or any prefix of at least 12
    characters (the shortest form a report filename ever carries). Exact replay is the only operation that can say
    "these are the bytes that went out then": the store, the clock and today's access record are not consulted, so a
    withdrawal since cannot edit what is returned, and no reconstruction can be dressed up as a reproduction.

    Every refusal is stated rather than papered over, because the honest answer to "what did we issue" is often "we
    issued nothing":

    * no file carries that digest — the artifact was never issued, and nothing is computed in its place;
    * the markdown is there without its envelope, or several artifacts share the prefix — the bytes cannot be
      attributed to one issuance;
    * the envelope's digest, the markdown hash inside it, or the markdown re-rendered from the stored body disagree
      with the file — the artifact moved or the renderer changed, and reproduced-by-whom is then an open question.
    """
    root = Path(dest_root) if dest_root else settings.reports_dir
    token = (digest or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{12,64}", token):
        raise ReportReplayError(
            f"{digest!r} is not a report identity: replay names an issued artifact by its hex digest, or by at least "
            f"the first 12 characters the filename carries. Nothing here re-renders an instant to find a match")
    found = sorted(root.glob(f"news-*-{token[:12]}.md")) if root.is_dir() else []
    if not found:
        raise ReportReplayError(
            f"no report under {root} carries the digest {token[:12]} — this system never issued that artifact, so "
            f"there are no bytes to reproduce. A reconstruction of the instant (newsdoc.export.snapshot with an "
            f"AuditRequest) is a different question and is not offered as an answer to this one")
    if len(found) > 1:
        raise ReportReplayError(f"{token[:12]} names {len(found)} artifacts ({', '.join(p.name for p in found)}); "
                                "supply the full digest of the one that was issued")
    path = found[0]
    envelope_path = path.with_suffix(".json")
    if not envelope_path.exists():
        raise ReportReplayError(
            f"{path.name} has no {envelope_path.name} beside it, so nothing on disk says which body, mode or hash "
            f"these bytes came from — an artifact issued before the envelope existed cannot be replayed, only read")
    envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
    if not envelope.get("digest", "").startswith(token[:12]) and token not in envelope.get("digest", ""):
        raise ReportReplayError(f"{envelope_path.name} records digest {envelope.get('digest')!r}, which is not the "
                                f"{token!r} asked for — the filename and the envelope disagree about what was issued")
    body = envelope["snapshot"]
    # ``snapshot`` hashes its payload and then stores the digest inside that same payload, so the field the envelope
    # carries is the hash of the body *without* it. Re-hashing the stored body has to drop that one key or every
    # honest artifact would read as tampered.
    if C.content_hash({k: v for k, v in body.items() if k != "digest"}) != envelope["digest"]:
        raise ReportReplayError(f"{path.name}: the stored body hashes to "
                                f"{C.content_hash({k: v for k, v in body.items() if k != 'digest'})}, not the "
                                f"{envelope['digest']} the artifact is named by — the bytes were edited after issue")
    markdown = path.read_text(encoding="utf-8")
    if C.content_hash(markdown) != envelope["markdown_sha256"]:
        raise ReportReplayError(f"{path.name}: the markdown on disk hashes to {C.content_hash(markdown)}, not the "
                                f"{envelope['markdown_sha256']} the envelope recorded — the file changed")
    again = to_markdown(body, mode=envelope["mode"])
    if again != markdown:
        raise ReportReplayError(
            f"{path.name}: re-rendering the stored body with rule {REPORT_VERSION} gives different bytes from the "
            f"file, so these issued bytes are not reproducible by this renderer — replaying them anyway would be "
            f"guessing which rule wrote them")
    return {"digest": envelope["digest"], "path": path, "envelope_path": envelope_path, "markdown": markdown,
            "markdown_sha256": envelope["markdown_sha256"], "snapshot": body, "identity": envelope["identity"],
            "report_version": envelope["report_version"], "axis": body["access"]["axis"],
            "reason": f"the bytes issued as {path.name} are reproduced exactly, from the file, without consulting "
                      f"the store or today's access record"}


__all__ = ["REPORT_VERSION", "ReportReplayError", "to_markdown", "render", "save", "replay", "banner"]
