"""Owner decisions and primary evidence that admission depends on: permitted use of sources, and the EGX calendar.

* **Permitted use** is the owner's decision, recorded per source in ``config/source_permissions.csv``. Only rows with
  ``decision=PERMITTED`` and ``use`` covering ``recommendation`` count. The registry ships with every source UNDECIDED,
  so nothing is admitted until the owner records a decision (a licence such as CC0 is evidence for the decision, not the
  decision itself).
* **Calendar** status is derived from every row of ``config/egx_calendar.csv``, never from the header alone. The calendar
  is VERIFIED only when the coverage row and every holiday row carry VERIFIED primary evidence (``sha256:`` of an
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
def calendar_status(rows: list[dict[str, str]]) -> tuple[str, list[str]]:
    """(overall verification, reasons it is not VERIFIED) derived from every calendar row."""
    why: list[str] = []
    cov = [r for r in rows if r["kind"] == "coverage"]
    if len(cov) != 1:
        why.append("calendar needs exactly one coverage row")
    for r in rows:
        k = r["kind"]
        if k == "uncertain":
            why.append(f"{r['date']} session status uncertain")
        elif k in ("coverage", "holiday", "session_confirmed"):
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
    path = Path(calendar_csv or CALENDAR_CSV)
    rows = list(csv.DictReader(path.read_text(encoding="utf-8").splitlines()))
    fields = list(rows[0].keys()) if rows else []
    if "primary_source" not in fields:
        fields.append("primary_source")
    src = f"{meta['url']} sha256:{meta['sha256']} retrieved {meta['retrieved_at']} evidence:{evidence_rule_id}/{evidence}"
    target_kinds = {"holiday": ("holiday", "uncertain"), "session": ("uncertain",), "coverage": ("coverage",)}[kind]
    hit = [r for r in rows if r["kind"] in target_kinds and r["date"] == day.isoformat()]
    if kind == "holiday" and not hit:
        rows.append({k: "" for k in fields} | {"kind": "holiday", "date": day.isoformat()})
        hit = [rows[-1]]
    if not hit:
        raise CalendarConfirmRefused(f"no {'/'.join(target_kinds)} row for {day.isoformat()}")
    for r in hit:
        r["kind"] = {"holiday": "holiday", "session": "session_confirmed", "coverage": "coverage"}[kind]
        r["verification"] = "VERIFIED"
        r["primary_source"] = src
        r["note"] = (r.get("note") or "") + f" | confirmed: \"{quote.strip()}\""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in fields})
    path.write_text(buf.getvalue(), encoding="utf-8")
    return CalendarConfirmation(day.isoformat(), kind, src, quote.strip())


__all__ = ["load_permissions", "permitted_for_recommendation", "calendar_status", "confirm_calendar_row",
           "CalendarConfirmRefused", "PERMISSION_FIELDS"]

