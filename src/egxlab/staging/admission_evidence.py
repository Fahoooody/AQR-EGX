"""Owner decisions and primary evidence that admission depends on: permitted use of sources, and the EGX calendar.

* **Permitted use** is the owner's decision, recorded per source in ``config/source_permissions.csv``. Only rows with
  ``decision=PERMITTED`` and ``use`` covering ``recommendation`` count. The registry ships with every source UNDECIDED,
  so nothing is admitted until the owner records a decision (a licence such as CC0 is evidence for the decision, not the
  decision itself).
* **Calendar** status is derived from every row of ``config/egx_calendar.csv``, never from the header alone. The calendar
  is VERIFIED only when every coverage and holiday row carries VERIFIED primary evidence (``sha256:`` of an
  archived page) and no ``uncertain`` row remains. A row is confirmed with ``confirm_calendar_row``: the archived page
  (collected by ``egxlab rules verify-public``) is re-hashed and the quote must appear in it verbatim and contain the date.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from egxlab.config import ROOT

PERMISSIONS_CSV = ROOT / "config" / "source_permissions.csv"
CALENDAR_CSV = ROOT / "config" / "egx_calendar.csv"
EVIDENCE_ROOT = ROOT / "data" / "verification" / "rule_evidence"
SHA_RE = re.compile(r"sha256:[0-9a-f]{64}")
PERMISSION_FIELDS = ["source", "decision", "use", "decided_by", "decided_at", "evidence", "notes"]


# --------------------------------------------------------------------------- permitted use
def load_permissions(path: Path | None = None) -> list[dict[str, str]]:
    p = Path(path or PERMISSIONS_CSV)
    if not p.exists():
        return []
    return list(csv.DictReader(p.read_text(encoding="utf-8").splitlines()))


def permitted_for_recommendation(path: Path | None = None) -> frozenset[str]:
    """Sources the owner has PERMITTED for recommendation use, with who/when recorded. Anything else is not permitted."""
    out = set()
    for r in load_permissions(path):
        uses = {u.strip() for u in (r.get("use") or "").split("|")}
        if (r.get("decision") or "").strip().upper() == "PERMITTED" and "recommendation" in uses \
                and (r.get("decided_by") or "").strip() and (r.get("decided_at") or "").strip():
            out.add(r["source"].strip())
    return frozenset(out)


# --------------------------------------------------------------------------- calendar
def calendar_coverage(rows: list[dict[str, str]]) -> tuple[date, date]:
    """Return the bounds of contiguous, non-overlapping coverage, including every annual row."""
    try:
        spans = sorted(
            (date.fromisoformat(r["date"]), date.fromisoformat(r["until"]))
            for r in rows if r["kind"] == "coverage"
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("calendar coverage contains an invalid date") from exc
    if not spans or any(start > end for start, end in spans):
        raise ValueError("calendar coverage needs at least one non-inverted range")
    if any(start.year != end.year for start, end in spans):
        raise ValueError("calendar coverage ranges must stay within a single year")
    for (_, previous_end), (next_start, _) in zip(spans, spans[1:]):
        if (next_start - previous_end).days != 1:
            raise ValueError("calendar coverage ranges must be contiguous and must not overlap")
    return spans[0][0], spans[-1][1]


def calendar_status(rows: list[dict[str, str]]) -> tuple[str, list[str]]:
    """(overall verification, reasons it is not VERIFIED) derived from every calendar row."""
    why: list[str] = []
    try:
        calendar_coverage(rows)
    except ValueError as exc:
        why.append(str(exc))
    for r in rows:
        k = r["kind"]
        if k == "uncertain":
            why.append(f"{r['date']} session status uncertain")
        elif k in ("coverage", "holiday", "session_confirmed", "exceptional_closure", "session_hours"):
            if r.get("verification") != "VERIFIED" or not SHA_RE.search(r.get("primary_source") or ""):
                why.append(f"{k} {r['date']} not VERIFIED with archived primary evidence")
    if not why:
        return "VERIFIED", []
    return ("CONFLICT" if any("uncertain" in w for w in why) else "UNVERIFIED"), why


class CalendarConfirmRefused(ValueError):
    pass


@dataclass
class CalendarConfirmation:
    date: str
    kind: str
    primary_source: str
    quote: str


def confirm_calendar_row(*, day: date, kind: str, evidence_rule_id: str, evidence: str, quote: str,
                         calendar_csv: Path | None = None, evidence_root: Path | None = None) -> CalendarConfirmation:
    """Mark one calendar date VERIFIED from archived primary evidence and rewrite the calendar CSV.

    ``kind``: ``holiday`` (exchange closed), ``session`` (exchange open: an ``uncertain`` row becomes
    ``session_confirmed``) or ``coverage`` (the archived page is the complete list for the coverage year; ``day`` is the
    coverage start). The quote must occur verbatim in the re-hashed archived page and must contain ``day`` (or, for
    coverage, its year)."""
    from egxlab.ops.rules_evidence import _load_evidence, dates_in, norm_text, page_text

    if kind not in ("holiday", "session", "coverage"):
        raise CalendarConfirmRefused(f"unknown kind {kind!r}")
    if len(quote.strip()) < 8:
        raise CalendarConfirmRefused("quote too short")
    try:
        meta, _path, body = _load_evidence(Path(evidence_root or EVIDENCE_ROOT), evidence_rule_id, evidence)
    except Exception as e:  # noqa: BLE001  any evidence problem refuses the confirmation
        raise CalendarConfirmRefused(f"evidence unusable: {e}") from e
    if meta.get("transport") != "LIVE":
        raise CalendarConfirmRefused("evidence is not a LIVE capture; FIXTURE evidence cannot verify the real calendar")
    qn, text = norm_text(quote), norm_text(page_text(body))
    if qn not in text:
        raise CalendarConfirmRefused("quote does not occur verbatim in the archived page")
    if kind == "coverage":
        if str(day.year) not in qn:
            raise CalendarConfirmRefused(f"coverage quote does not mention {day.year}")
    elif day not in dates_in(qn):
        raise CalendarConfirmRefused(f"quote does not contain the date {day.isoformat()}")
    src = f"{meta['url']} sha256:{meta['sha256']} retrieved {meta['retrieved_at']} evidence:{evidence_rule_id}/{evidence}"
    return _write_calendar_row(Path(calendar_csv or CALENDAR_CSV), day, kind, src, quote, "VERIFIED")


def _write_calendar_row(path: Path, day: date, kind: str, src: str, quote: str, verification: str) -> CalendarConfirmation:
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    fields = list(rows[0].keys()) if rows else []
    if "primary_source" not in fields:
        fields.append("primary_source")
    target_kinds = {"holiday": ("holiday", "uncertain"), "session": ("uncertain",), "coverage": ("coverage",)}[kind]
    iso = day.isoformat()
    hit = [r for r in rows if r["kind"] in target_kinds and r["date"] == iso]
    if kind == "coverage":
        try:
            calendar_coverage(rows)
        except ValueError as exc:
            raise CalendarConfirmRefused(str(exc)) from exc
    else:
        want = {"holiday": "holiday", "session": "session_confirmed"}[kind]
        # a date never ends with two contradictory rows: every non-coverage row of the date is considered
        same = [r for r in rows if r["date"] == iso and r["kind"] != "coverage"]
        live = [r for r in same if r.get("verification") == "VERIFIED"]
        if live and verification != "VERIFIED":
            raise CalendarConfirmRefused(f"{iso} is already VERIFIED from LIVE evidence; an owner capture never replaces or "
                                         "contradicts a LIVE-verified row")
        if any(r["kind"] != want for r in live):
            raise CalendarConfirmRefused(f"{kind} {iso} contradicts a LIVE-verified row for that date")
        hit += [r for r in same if r["kind"] == "session_confirmed" and r.get("verification") != "VERIFIED" and r not in hit]
    if kind == "holiday" and not hit:
        rows.append({k: "" for k in fields} | {"kind": "holiday", "date": day.isoformat()})
        hit = [rows[-1]]
    if not hit:
        raise CalendarConfirmRefused(f"no {'/'.join(target_kinds)} row for {day.isoformat()}")
    for r in hit:
        r["kind"] = {"holiday": "holiday", "session": "session_confirmed", "coverage": "coverage"}[kind]
        r["verification"] = verification
        r["primary_source"] = src
        r["note"] = (r.get("note") or "") + f" | confirmed: \"{quote.strip()}\""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    path.write_text(buf.getvalue(), encoding="utf-8")
    return CalendarConfirmation(day.isoformat(), kind, src, quote.strip())


OWNER_CAPTURE_HOSTS = frozenset({"egx.com.eg", "www.egx.com.eg", "beta.egx.com.eg"})


def confirm_calendar_row_owner_capture(*, day: date, kind: str, evidence_rule_id: str, evidence: str, quote: str,
                                       calendar_csv: Path | None = None, owner_root: Path | None = None) -> CalendarConfirmation:
    """DR-012: mark one calendar date ``VERIFIED_OWNER_CAPTURE`` (research only; ``calendar_status`` still says not VERIFIED)
    from a page the owner saved from an EGX host. ``kind`` is ``holiday`` or ``session``; ``coverage`` is refused. Never
    writes ``VERIFIED`` and never replaces a row that is already ``VERIFIED``."""
    from egxlab.ops.owner_capture import OWNER_CAPTURE_ROOT, OwnerCaptureRefused, load_owner_capture
    from egxlab.ops.rules_evidence import dates_in, norm_text, page_text

    if kind == "coverage":
        raise CalendarConfirmRefused("an owner capture never verifies the coverage row (the whole-year list)")
    if kind not in ("holiday", "session"):
        raise CalendarConfirmRefused(f"unknown kind {kind!r}")
    if len(quote.strip()) < 8:
        raise CalendarConfirmRefused("quote too short")
    try:
        meta, body = load_owner_capture(Path(owner_root or OWNER_CAPTURE_ROOT), evidence_rule_id, evidence)
    except OwnerCaptureRefused as e:
        raise CalendarConfirmRefused(f"evidence unusable: {e}") from e
    if meta["host"] not in OWNER_CAPTURE_HOSTS:
        raise CalendarConfirmRefused(f"host {meta['host']!r} is not an EGX host; only egx.com.eg pages can confirm the calendar")
    qn = norm_text(quote)
    if qn not in norm_text(page_text(body)):
        raise CalendarConfirmRefused("quote does not occur verbatim in the saved page")
    if day not in dates_in(qn):
        raise CalendarConfirmRefused(f"quote does not contain the date {day.isoformat()}")
    sha = meta["sha256"]
    src = (f"owner_capture sha256:{sha} {meta['url']} captured_by={meta['captured_by']} captured_at={meta['captured_at']} "
           f"evidence:{evidence_rule_id}/{sha}")
    return _write_calendar_row(Path(calendar_csv or CALENDAR_CSV), day, kind, src, quote, "VERIFIED_OWNER_CAPTURE")


__all__ = ["load_permissions", "permitted_for_recommendation", "calendar_status", "confirm_calendar_row",
           "confirm_calendar_row_owner_capture", "CalendarConfirmRefused", "PERMISSION_FIELDS"]

