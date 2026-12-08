"""Assemble one inspectable market-data snapshot from the collector's retained state and the Mubasher capture.

Design rules this module obeys
-------------------------------
1. **Read-only.** The collector's state directory is read; nothing is written to it, and its database is not opened.
2. **No network.** Every byte comes from a retained raw payload or from an export the information service already wrote.
3. **A process exit is not a data outcome.** A snapshot capture whose own provenance records an error is ``FAILED`` even
   though its rows may be recoverable from the retained pages; the recovered data is reported separately, with its source
   named as ``recovered_from_raw``.
4. **Partial is partial.** Advertised, returned, accepted and rejected are separate numbers on every observation.
5. **Nothing is normalised by guesswork.** A financial value is shown with the unit the determination records, and the
   cross-category ratio is kept as evidence rather than applied as a multiplier. Missing stays missing.
6. **Display never admits.** Every card carries the research admission status separately from its display labels.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

from egxlab.market import BUILDER, CHECKED, NEEDS_REVIEW, OBSERVED, SCHEMA
from egxlab.market import mubasher as MB

# A quote is displayed as FRESH up to this many calendar days after the session it claims to describe. It is a DISPLAY
# threshold, not a claim about the data: the age and the label's own verification state are always shown next to it.
FRESH_DAYS = 3
# Two independent sources agree when they are within this relative difference. Agreement is reported, never used to pick a
# winner: a disagreement is recorded as a conflict and both values stay visible.
AGREE_TOLERANCE = 0.005

CURRENCY = {"L.E": "EGP", "LE": "EGP", "EGP": "EGP", "USD": "USD", "US$": "USD"}


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def _dec(v: Any) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _num(v: Any) -> float | int | None:
    d = _dec(v)
    if d is None:
        return None
    f = float(d)
    return int(f) if f.is_integer() and abs(f) < 2 ** 53 else f


def _date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def _iso(v: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _ccy(short: Any) -> str | None:
    return CURRENCY.get(str(short or "").strip().upper()) or CURRENCY.get(str(short or "").strip()) or None


def _ticker(reuters: Any) -> str | None:
    """The provider's own ticker, as the source wrote it, without the exchange suffix (``COMI.CA`` -> ``COMI``)."""
    if not isinstance(reuters, str) or not reuters.strip():
        return None
    return reuters.strip().removesuffix(".CA")


# --------------------------------------------------------------------------- collector state
def _history_index(collector_root: Path, problems: list[dict[str, Any]] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Per ISIN: the official close/volume history the collector holds, the quarantined Yahoo histories, and the bars.

    Read through the established adapter (``collection.iter_captures``) so this cannot drift from the import path. Only the
    official EGX route contributes bars; a Yahoo history stays quarantined and contributes none. A session that two
    captures report differently is counted, never averaged: a revision is a fact about the source, not a rounding problem.
    """
    from egxlab.staging import collection as CL

    egx: dict[str, dict[str, Any]] = {}
    yahoo: dict[str, dict[str, Any]] = {}
    bars: dict[str, dict[str, dict[str, Any]]] = {}
    conflicts: dict[str, int] = {}
    for c in CL.iter_captures(collector_root, problems=problems):
        if c.kind == "snapshot" or not c.rows:
            continue
        isin = c.provenance.get("isin")
        if not isin:
            continue
        status = (c.quality or {}).get("status") or c.provenance.get("parser_quality_status")
        dates = sorted({(r.get("date") or "")[:10] for r in c.rows if (r.get("date") or "")[:10]})
        if not dates:
            continue
        bucket = egx if c.source == "egx" else yahoo
        cur = bucket.setdefault(isin, {"sessions": set(), "captures": 0, "quality": set(), "bases": set(),
                                       "symbols": set(), "latest_capture": None})
        cur["sessions"].update(dates)
        cur["captures"] += 1
        cur["quality"].add(str(status))
        cur["bases"].add(str((c.quality or {}).get("raw_price_basis") or "UNKNOWN"))
        if c.provenance.get("symbol"):
            cur["symbols"].add(c.provenance["symbol"])
        cur["latest_capture"] = c.path.name
        if c.source != "egx":
            continue
        for r in c.rows:
            d = (r.get("date") or "")[:10]
            close = _dec(r.get("close"))
            if not d or close is None or close <= 0:
                continue
            slot = bars.setdefault(isin, {})
            prev = slot.get(d)
            if prev is not None and _dec(prev["close"]) != close:
                conflicts[isin] = conflicts.get(isin, 0) + 1
            slot[d] = {"session": d, "close": _num(close), "volume": _num(r.get("volume")),
                       "capture": c.path.name, "price_basis": str((c.quality or {}).get("raw_price_basis") or "UNKNOWN")}
    out = []
    for bucket in (egx, yahoo):
        shaped: dict[str, dict[str, Any]] = {}
        for isin, v in bucket.items():
            s = sorted(v["sessions"])
            shaped[isin] = {"first_session": s[0], "last_session": s[-1], "n_sessions": len(s),
                            "captures": v["captures"], "quality": sorted(v["quality"]), "price_basis": sorted(v["bases"]),
                            "symbols": sorted(v["symbols"]), "latest_capture": v["latest_capture"]}
        out.append(shaped)
    series = {isin: [slot[d] for d in sorted(slot)] for isin, slot in bars.items()}
    for isin, n in conflicts.items():
        if isin in out[0]:
            out[0][isin]["revisions"] = n
    return out[0], out[1], series


def _document_component(
    collector_root: Path,
    *,
    today: date | None = None,
    disclosure_home: Path | None = None,
) -> dict[str, Any]:
    """The document step: prefers official EGX disclosure recovery ledger when supplied with sightings, otherwise
    reads the collector's own run records cleanly.

    The collector step can exit non-zero while still collecting something (headlines), and it can be refused by one
    source while another works.
    """
    ref_today = today or datetime.now(timezone.utc).date()
    ledger_db = (Path(disclosure_home) / "disclosure_recovery.sqlite") if disclosure_home else None
    if ledger_db is not None and ledger_db.is_file():
        try:
            with closing(sqlite3.connect(f"{ledger_db.resolve().as_uri()}?mode=ro", uri=True)) as conn:
                conn.execute("PRAGMA query_only=ON")
                conn.execute("PRAGMA busy_timeout=5000")
                row = conn.execute("SELECT COUNT(*), MAX(captured_at) FROM recovery_sighting").fetchone()
                total_sightings = int(row[0] or 0) if row else 0
                latest_cap = str(row[1]) if row and row[1] else None
                complete_days = 0
                has_attempts = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='recovery_attempt'"
                ).fetchone()
                if has_attempts:
                    drow = conn.execute(
                        "SELECT COUNT(DISTINCT day) FROM recovery_attempt WHERE state='COMPLETE'"
                    ).fetchone()
                    complete_days = int(drow[0] or 0) if drow else 0
            if total_sightings > 0:
                fin_date = _date(latest_cap)
                return {
                    "component": "egx_documents",
                    "label": "Official issuer disclosures (EGX recovery ledger)",
                    "state": "OK",
                    "latest_success": {
                        "collected_at_utc": latest_cap,
                        "rows": total_sightings,
                        "documents": total_sightings,
                        "headlines": 0,
                    },
                    "latest_attempt": {
                        "collected_at_utc": latest_cap,
                        "status": "collected",
                        "exit_code": 0,
                        "error": None,
                    },
                    "freshness_days": (ref_today - fin_date).days if fin_date else None,
                    "coverage": {
                        "advertised": None,
                        "returned": total_sightings,
                        "accepted": total_sightings,
                        "rejected": 0,
                        "rejected_reasons": {},
                    },
                    "recovered": None,
                    "errors": [],
                    "notes": [
                        f"{total_sightings} official EGX disclosure sightings retained across {complete_days} "
                        "completed day(s) (RESEARCH_ONLY). Legacy CIB_INDEX bot-checked scraper retired."
                    ],
                }
        except sqlite3.Error:
            pass

    runs = sorted((collector_root / "runs").glob("*")) if (collector_root / "runs").is_dir() else []
    if not runs:
        return {"component": "egx_documents", "label": "Announcement and document collection (EGX)", "state": "UNAVAILABLE",
                "latest_success": None, "latest_attempt": None, "freshness_days": None, "coverage": None,
                "recovered": None, "errors": [], "notes": ["no collector run records were found"]}
    latest = runs[-1]
    doc: dict[str, Any] = {}
    out = latest / "public-document-sample.stdout.txt"
    record_unreadable = False
    if out.is_file():
        try:
            parsed = json.loads(out.read_text(encoding="utf-8", errors="replace") or "{}")
            doc = parsed if isinstance(parsed, dict) else {}
            record_unreadable = not isinstance(parsed, dict)
        except (OSError, ValueError):
            doc = {}
            record_unreadable = True
    err_text = (latest / "public-document-sample.stderr.txt").read_text(encoding="utf-8", errors="replace") if \
        (latest / "public-document-sample.stderr.txt").is_file() else ""
    code = None
    try:
        run = json.loads((latest / "run.json").read_text(encoding="utf-8"))
        code = next((s.get("exit_code") for s in run.get("steps") or [] if s.get("step") == "public-document-sample"), None)
    except (OSError, ValueError):
        pass
    reports = doc.get("reports") if isinstance(doc.get("reports"), list) else []
    # A malformed record must not abort the report or be counted as if it were a number: a string headline count would
    # have reached ``int()`` and a non-ISO timestamp reached ``date`` subtraction.
    raw_headlines = doc.get("egx_headline_count")
    headlines = raw_headlines if isinstance(raw_headlines, int) and not isinstance(raw_headlines, bool) else None
    errors = [e for e in (doc.get("errors") or []) if isinstance(e, dict)] if isinstance(doc.get("errors"), list) else []
    finished_text = doc.get("finished_at_utc") if isinstance(doc.get("finished_at_utc"), str) else None
    finished = _date(finished_text)
    blocked = any(("bot" in str(e.get("error", "")).lower()) or ("captcha" in str(e.get("error", "")).lower()) for e in errors) \
        or "bot" in err_text.lower()
    got_anything = bool(reports) or bool(headlines)
    if blocked:
        state = "BLOCKED"
    elif errors and got_anything:
        state = "PARTIAL"
    elif errors and not got_anything:
        state = "FAILED"
    elif got_anything:
        state = "OK"
    else:
        state = "FAILED" if code not in (0, None) else "UNAVAILABLE"
    return {
        "component": "egx_documents", "label": "Announcement and document collection (EGX)",
        "state": state,
        "latest_success": ({"collected_at_utc": finished_text, "rows": len(reports) + int(headlines or 0),
                            "documents": len(reports), "headlines": headlines}
                           if got_anything else None),
        # ``status`` must read as a status, not as a process code: the exit code is a separate field, because "exit None"
        # told a reader nothing about whether documents were collected.
        "latest_attempt": {"collected_at_utc": finished_text or latest.name,
                           "status": {"BLOCKED": "blocked", "FAILED": "failed", "PARTIAL": "partially collected",
                                      "OK": "collected", "UNAVAILABLE": "nothing collected"}.get(state, "unknown"),
                           "exit_code": code,
                           "error": "; ".join(f"{e.get('source')}: {e.get('error')}" for e in errors) or None},
        "freshness_days": (datetime.now(timezone.utc).date() - finished).days if finished else None,
        "coverage": {"advertised": None, "returned": len(reports) + int(headlines or 0), "accepted": len(reports),
                     "rejected": len(errors),
                     "rejected_reasons": {str(e.get("source") or "UNKNOWN"): 1 for e in errors}},
        "recovered": None,
        "errors": ([{"code": "SOURCE_BOT_CHECK", "text": "A document source answered with a bot check, so no documents were collected from it.",
                     "action": "Use an accessible route or wait for the source to allow the request."}] if blocked else []) +
                  ([{"code": "SOURCE_REFUSED", "text": f"{e.get('source')}: {e.get('error')}",
                     "action": "Retry within the source's own pacing; this is a source-side refusal, not an empty result."} for e in errors
                    if not blocked]),
        "notes": ([f"{headlines} EGX headlines were saved even though the step exited {code}."] if headlines else []) +
                 (["the newest run's document record cannot be read, so what that run collected is not known"]
                  if record_unreadable else []) +
                 ([] if doc.get("complete_market_disclosure_archive") else
                  ["the disclosure archive is not complete: this is a sample, not a full historical archive"]),
    }


# --------------------------------------------------------------------------- Mubasher assembly
def _units_table(path: Path | None) -> tuple[dict[str, Any], list[str], dict[str, list[dict[str, Any]]]]:
    """The recorded unit determination per (issuer, period label), plus its unresolved findings.

    Absent, partial or unrecognised means UNRESOLVED, never a guess: the determination is a separate document produced by
    a reviewer, and this module only looks values up in it. It never applies a factor — the determination explicitly says
    not to, and the stored values stay exactly as the source gave them.
    """
    if not path or not Path(path).is_file():
        return {}, [], {}
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, [], {}
    rows = doc.get("entries") if isinstance(doc.get("entries"), list) else doc.get("determinations")
    out: dict[str, Any] = {}
    for row in rows or []:
        if isinstance(row, dict) and row.get("issuer") and row.get("period_label_source"):
            out[f"{str(row['issuer']).upper()}|{row['period_label_source']}"] = row
    summary = [s for s in (doc.get("unresolved_summary") or []) if isinstance(s, str)]
    findings: dict[str, list[dict[str, Any]]] = {}
    for f in doc.get("record_findings") or []:
        if isinstance(f, dict) and f.get("issuer") and f.get("period_label_source"):
            key = f"{str(f['issuer']).upper()}|{f['period_label_source']}|{f.get('fiscal_year')}"
            findings.setdefault(key, []).append(f)
    return out, summary, findings


def _period_kind(label: str, determination: dict[str, Any] | None) -> tuple[str, str]:
    if determination and determination.get("period_kind"):
        return str(determination["period_kind"]), str(determination.get("period_basis")
                                                       or determination.get("period_kind_basis") or "DETERMINATION")
    low = (label or "").lower()
    for key, kind in (("first quarter", "INTERIM_Q1"), ("second quarter", "INTERIM_Q2"), ("third quarter", "INTERIM_Q3"),
                      ("fourth quarter", "INTERIM_Q4"), ("annual", "ANNUAL"), ("year end", "ANNUAL")):
        if key in low:
            return kind, "SOURCE_LABEL"
    return "UNKNOWN", "UNRESOLVED"


def _units_disclosure(basis: str, evidence: dict[str, Any] | None) -> str:
    """The sentence the determination requires wherever a unit was inferred rather than printed."""
    if basis != "INFERRED_FROM_CROSS_CATEGORY_RATIO":
        return ""
    ratio = (evidence or {}).get("ratio")
    return (f"units inferred from a cross-category ratio of {ratio}, not from a printed unit note, because the source page "
            "states no scale")


def _financial_summaries(issuer: str, doc: dict[str, Any], page: MB.Page,
                         units: dict[str, Any], base_currency: str | None,
                         findings: dict[str, list[dict[str, Any]]] | None = None) -> list[dict[str, Any]]:
    out = []
    ccy_label = doc.get("currency")
    for period in doc.get("periods") or []:
        if not isinstance(period, dict):
            continue
        label = str(period.get("label") or "")
        det = units.get(f"{issuer}|{label}")
        kind, kind_basis = _period_kind(label, det)
        records = []
        sections = period.get("sections")
        for section in sections if isinstance(sections, list) else []:
            if not isinstance(section, dict):
                continue
            sname = str(section.get("label") or "")
            rows = section.get("records")
            for rec in rows if isinstance(rows, list) else []:
                if not isinstance(rec, dict):
                    continue
                values = rec.get("values") if isinstance(rec.get("values"), dict) else {}
                for year, value in values.items():
                    records.append({"section": sname, "label": str(rec.get("label") or ""), "value": _num(value),
                                    "value_raw": _num(value), "fiscal_year": str(year)})
        if not records:
            continue
        # One summary per (period, fiscal year) so a period is never averaged across years.
        years = sorted({r["fiscal_year"] for r in records})
        for year in years:
            rows = [r for r in records if r["fiscal_year"] == year]
            populated = sum(1 for r in rows if r["value"] is not None)
            state, reason = "PROVISIONAL", "parsed from the saved Mubasher page; not yet checked against a document"
            if populated == 0:
                # A block the source returned empty cannot be "checked": the badge certifies the unit and period, and
                # there is nothing here whose unit could be certified. Claiming CHECKED on an empty block is the exact
                # false assurance this whole delivery is meant to remove.
                state = "NEEDS_REVIEW"
                reason = (f"the source returned no values for this period ({len(rows)} record(s), all null); there is "
                          "nothing to check and nothing is shown as established")
            # A block-level downgrade on the determination's prose was tried and REVERTED: the determination's notes
            # cover a whole period category, so matching a marker phrase there downgraded every year of it — INFI's
            # annual blocks and COMI's Second Quarter blocks all became NEEDS_REVIEW, which is a false alarm and as
            # misleading as a false CHECKED. The badge now states precisely what it certifies (unit and period, not each
            # value), and the refuted record itself is named in the card's warnings, where a reader meets it by name.
            elif det and det.get("units_basis") == "DOCUMENT":
                state = "CHECKED"
                reason = ("the reporting unit and the period are confirmed against a readable official document; the "
                          "individual values are not each verified, and only the document comparison covers them")
            elif det and det.get("units_basis") == "INFERRED_FROM_CROSS_CATEGORY_RATIO":
                reason = _units_disclosure("INFERRED_FROM_CROSS_CATEGORY_RATIO", det.get("ratio_evidence")) or \
                    "units inferred from a cross-category ratio and not applied to the value"
            hits = (findings or {}).get(f"{issuer}|{label}|{year}") or []
            if hits:
                # A record in THIS block is contradicted by a document or by the source's own other block. The finding is
                # structured data from the reviewed determination, so it fires only where a refuted value actually sits —
                # unlike the text match I tried first, which downgraded every year of a category. A CHECKED badge on a
                # block holding a 149x contradiction is the over-claim this delivery exists to remove.
                state = "NEEDS_REVIEW"
                first = hits[0]
                reason = (f"the reporting unit and period are confirmed, but {len(hits)} record(s) in this block are "
                          f"contradicted: {first.get('record')} {first.get('verdict')} "
                          f"(value {first.get('value_in_block')} vs {first.get('reference_value')}). The values are kept "
                          "and the finding is attached; nothing is rescaled.")
            if det and det.get("notes"):
                reason = f"{reason}. {det['notes']}"
            out.append({
                "issuer": issuer, "period_label_source": label, "period_kind": kind, "period_kind_basis": kind_basis,
                "fiscal_year": int(year) if str(year).isdigit() else None,
                "currency_label_source": ccy_label,
                "currency": (det or {}).get("currency") or base_currency,
                "units": (det or {}).get("units") or "UNKNOWN",
                "units_basis": (det or {}).get("units_basis") or "UNRESOLVED",
                "units_evidence": (det or {}).get("ratio_evidence"),
                "scope": (det or {}).get("scope") or "UNKNOWN",
                "scope_basis": (det or {}).get("scope_basis") or "UNRESOLVED",
                "records": [{k: r[k] for k in ("section", "label", "value", "value_raw")} for r in rows],
                "document_urls": [u for u in (period.get("attachments") or {}).values() if isinstance(u, str)],
                "collected_at_utc": page.fetched_at_utc, "state": state, "state_reason": reason,
            })
    _ratio_evidence(out)
    return out


# The records compared when the categories' units are tested against each other. They are the totals a scale difference
# shows up in first, and they exist in every category of every issuer in the sample.
RATIO_RECORDS = ("Total Assets", "Total Liabilities & Shareholders' Equity", "Net Income or Loss")
RATIO_TOLERANCE = 1.0          # a ratio within 1.0 of 1,000 is consistent with a thousands-vs-units difference


def _ratio_evidence(summaries: list[dict[str, Any]]) -> None:
    """Record the cross-category ratio as EVIDENCE, and never apply it.

    The embedded objects report the ``annual budget`` category about 1,000 times smaller than the quarterly categories for
    the same fiscal year. That is either a unit difference (thousands vs units) or a data error, and only a document can say
    which. So the ratio is computed, stored with the two values it came from, and marked consistent or not — while the
    stored values stay exactly as the source gave them. Nothing is multiplied.
    """
    annual = {}
    for s in summaries:
        if s["period_kind"] == "ANNUAL" and s["fiscal_year"]:
            for r in s["records"]:
                if r["label"] in RATIO_RECORDS and r["value"] not in (None, 0):
                    annual[(s["fiscal_year"], r["label"])] = r["value"]
    if not annual:
        return
    for s in summaries:
        if s["period_kind"] == "ANNUAL" or not s["fiscal_year"] or s.get("units_evidence"):
            continue
        for r in s["records"]:
            base = annual.get((s["fiscal_year"], r["label"]))
            if base is None or r["value"] is None:
                continue
            ratio = r["value"] / base
            s["units_evidence"] = {"compared_period": "annual budget", "fiscal_year": s["fiscal_year"],
                                   "record": r["label"], "quarterly_value": r["value"], "annual_value": base,
                                   "ratio": round(ratio, 6), "tolerance": RATIO_TOLERANCE,
                                   "consistent": abs(ratio - 1000.0) <= RATIO_TOLERANCE,
                                   "applied": False,
                                   "note": ("the two categories differ by this factor for the same fiscal year and record; "
                                            "the difference is shown, not applied. Whether it is a unit difference or an "
                                            "error is a determination, not a multiplication.")}
            break


def _mubasher_index(capture: MB.Capture | None, units_path: Path | None,
                    currencies: dict[str, str | None]) -> dict[str, dict[str, Any]]:
    """Per issuer ticker: quote, statements, announcements, actions and the gaps, from one verified capture."""
    if capture is None:
        return {}
    table, summary, findings = _units_table(units_path)
    out: dict[str, dict[str, Any]] = {}

    def bucket(issuer: str) -> dict[str, Any]:
        return out.setdefault(issuer, {"quote": None, "quote_page": None, "financials": [], "announcements": [],
                                       "corporate_actions": [], "gaps": [], "sources": []})

    for issuer, quote, page in capture.quote_rows():
        b = bucket(issuer)
        b["quote"] = quote
        b["quote_page"] = page
        b["sources"].append({"source": "MUBASHER", "kind": "quote", "url": page.url, "raw_sha256": page.raw_sha256,
                             "fetched_at_utc": page.fetched_at_utc, "verification": page.raw_verification})
    for issuer, doc, page in capture.statements():
        b = bucket(issuer)
        b["financials"] = _financial_summaries(issuer, doc, page, table, currencies.get(issuer), findings)
        b["sources"].append({"source": "MUBASHER", "kind": "statement", "url": page.url, "raw_sha256": page.raw_sha256,
                             "fetched_at_utc": page.fetched_at_utc, "verification": page.raw_verification})
    for issuer, rec, page in capture.announcements():
        b = bucket(issuer or "")
        b["announcements"].append({
            "published_at": _date(rec.get("published_at")),
            "published_at_basis": str(rec.get("published_at_basis") or "UNKNOWN"),
            "title": str(rec.get("title") or "")[:400], "url": rec.get("url"),
            "source": str(rec.get("source") or "UNKNOWN"), "issuer_hint": rec.get("issuer_hint"),
            "classification": str(rec.get("classification") or "PROPOSED"), "verified": bool(rec.get("verified")),
            "raw_sha256": page.raw_sha256})
        # The original documents an article links to are kept as their own source references: an aggregator report and
        # the document it reports on are different evidence and are never merged.
        for doc_url in page.payload.get("documents") or []:
            if isinstance(doc_url, str):
                b["sources"].append({"source": str(rec.get("source") or "UNKNOWN"), "kind": "announcement_document",
                                     "url": doc_url, "raw_sha256": None, "fetched_at_utc": page.fetched_at_utc,
                                     "verification": "LINK_ONLY_NOT_FETCHED"})
    for page in capture.by_kind(MB.CORPORATE_ACTIONS):
        b = bucket((page.issuer or "").upper())
        for rec in page.documents("corporate_actions"):
            b["corporate_actions"].append({
                "kind": str(rec.get("kind") or "UNKNOWN").upper(),
                "announced_at": _date(rec.get("announced_at")), "ex_date": _date(rec.get("ex_date")),
                "record_date": _date(rec.get("record_date")), "payment_date": _date(rec.get("payment_date")),
                "entitlement": rec.get("entitlement"), "ratio": rec.get("ratio"), "amount": _num(rec.get("amount")),
                "currency": rec.get("currency"), "source": rec.get("source") or "MUBASHER", "url": rec.get("url") or page.url,
                "state": str(rec.get("state") or "PROPOSED"), "note": rec.get("note")})
        if not page.usable:
            b["gaps"].append({"kind": "corporate_actions", "url": page.url, "parse_state": page.parse_state,
                              "reason": page.reason or "the page did not yield action records"})
    for gap in capture.gaps():
        b = bucket((gap.get("issuer") or "").upper())
        if not any(g.get("kind") == gap["kind"] and g.get("url") == gap.get("url") for g in b["gaps"]):
            b["gaps"].append(gap)
    # The determination's own unresolved findings, attached to the issuer they name: a record it says must be suppressed
    # or that contradicts another block is shown as a finding, never silently dropped or rescaled.
    for issuer, b in out.items():
        b["unresolved"] = [s for s in summary if issuer and s.upper().startswith(issuer + " ")]
    return out


# --------------------------------------------------------------------------- assembly
def _quote_card(row: dict[str, Any], observed_on: date, collected_at: str | None, capture: str,
                today: date) -> dict[str, Any]:
    label = _date((row.get("source_last_trade_date") or row.get("lastTradeDate") or "")[:10])
    price = _num(row.get("closePrice"))
    # Two different ages, kept apart under their own names: how old the OBSERVATION is relative to this build, and how far
    # the provider's session label lagged the observation. Calling the second one "age" (as an earlier version did) let a
    # quote recovered from a week-old capture with a same-day label read ``age_days: 0``.
    observation_age = (today - observed_on).days
    label_lag = (observed_on - label).days if label else None
    if price is None or label is None:
        state = "MISSING"
    elif observation_age < 0:
        # The capture is dated after the build: a clock or date fault. Recency cannot be established from it, and a
        # negative age must never pass as fresh.
        state = "FRESHNESS_UNKNOWN"
    elif observation_age > FRESH_DAYS:
        # The observation itself is older than the window, which is known independently of the label. STALE here says
        # "this observation is old", not "the session label is wrong".
        state = "STALE"
    else:
        # The label is not calendar-verified, so recency relative to the last session is unknown rather than good or bad.
        # STALE here would assert "this quote is old" — false for a current quote, and identical on every row, which
        # stops the field meaning anything. FRESHNESS_UNKNOWN is the honest value.
        state = "FRESHNESS_UNKNOWN"
    return {
        "source": "EGX_PUBLIC_BETA", "price": price, "price_field": "closePrice",
        "session_label": label,
        # ALWAYS UNVERIFIED, and that is the honest value: this builder performs no calendar check, so it has no basis to
        # say a session label is confirmed. (An earlier version wrote this as a ternary with the same string in both
        # branches, which implied a check that never happened.) The collector's own `date_status` says the same thing.
        "session_label_state": "UNVERIFIED",
        "write_time": row.get("source_write_time") or row.get("writeTime"),
        "collected_at_utc": _iso(collected_at),
        "age_days": observation_age, "session_label_lag_days": label_lag, "state": state,
        "source_url": row.get("source_url"), "raw_sha256": row.get("raw_sha256"), "capture": capture,
    }


def _states_for(card: dict[str, Any]) -> dict[str, list[str]]:
    st = {"missing": [], "stale": [], "conflicts": [], "quarantined": [], "failed": []}
    q = card.get("latest_quote")
    if q is None:
        st["missing"].append("no whole-market quote has been observed for this security")
    else:
        if q["price"] is None:
            st["missing"].append("the source returned no closing price")
        if q["session_label_state"] != "VERIFIED":
            st["stale"].append(f"the quote's session label ({q['session_label']}) is not verified against the trading calendar")
        if q["state"] == "STALE" and q["age_days"] is not None:
            st["stale"].append(f"the observation is {q['age_days']} days older than this build")
        if q["age_days"] is not None and q["age_days"] < 0:
            st["conflicts"].append(f"the observation is dated {-q['age_days']} day(s) after this build; its recency "
                                   "cannot be established")
    if card.get("history") and not card["history"].get("available"):
        st["missing"].append("no admitted price history is staged for this security")
    # One entry per distinct problem, not one per record: 25 summaries with an unestablished unit is one finding.
    unresolved = sorted({f"{f['period_label_source']} {f['fiscal_year']}" for f in card.get("financials") or []
                         if f["units_basis"] == "UNRESOLVED"})
    if unresolved:
        shown = ", ".join(unresolved[:3]) + (f" and {len(unresolved) - 3} more" if len(unresolved) > 3 else "")
        st["conflicts"].append(f"the reporting unit is not established for {len(unresolved)} summar"
                               f"{'y' if len(unresolved) == 1 else 'ies'} ({shown})")
    return st


def _labels(card: dict[str, Any]) -> list[str]:
    labels = []
    q = card.get("latest_quote")
    if q and q.get("price") is not None:
        labels.append(OBSERVED)
    if any(s.get("verification") == "RAW_HASH_MATCH" for s in card.get("sources") or []):
        if card.get("financials") and all(f["state"] == "CHECKED" for f in card["financials"]):
            labels.append(CHECKED)
    st = card.get("states") or {}
    if any(st.get(k) for k in ("stale", "conflicts", "quarantined", "failed", "missing")):
        labels.append(NEEDS_REVIEW)
    return labels


def build(collector_root: Path | str, *, mubasher_export: Path | str | None = None, units_path: Path | str | None = None,
          now: datetime | None = None, disclosure_home: Path | str | None = None,
          retired_components: Iterable[str] | None = None) -> dict[str, Any]:
    """Assemble the snapshot document. Pure with respect to its inputs: it writes nothing (``write_snapshot`` does)."""
    from egxlab.staging import market_watch as MW

    root = Path(collector_root)
    built = _now(now)
    today = built.date()

    # A capture record that cannot be read becomes a reported gap. It used to be dropped by the snapshot filter and then
    # raised by the next reader, so one corrupt record killed the build for every source.
    capture_problems: list[dict[str, Any]] = []
    observations = MW.whole_market_observations(root, problems=capture_problems)
    history_egx, history_yahoo, bars = _history_index(root, problems=capture_problems)

    capture: MB.Capture | None = None
    mubasher_error = None
    if mubasher_export:
        try:
            capture = MB.load_export(mubasher_export)
        except MB.MubasherExportError as e:
            mubasher_error = str(e)

    # The latest observation that carries a security wins; earlier ones are kept only as its date/freshness context.
    latest: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for obs in observations:
        for row in obs.get("rows") or []:
            isin = row.get("isin")
            if isin:
                latest[isin] = (row, obs)
    # The screen's universe is the NEWEST observation that actually carries rows: a security that has left the market-watch
    # page is not silently kept on the list as if it were still listed, and the ones that dropped out are counted and named.
    # An observation with no rows is never used as the universe — an empty capture would otherwise erase the whole screen
    # and look like "nothing is listed" instead of "this capture is empty".
    with_rows = [o for o in observations if o.get("rows")]
    newest = with_rows[-1] if with_rows else None
    newest_obs = observations[-1] if observations else None
    # "Empty" is a claim about a capture that says it succeeded and delivered no rows. A record that cannot be read is not
    # empty — its contents are unknown — and a failed capture's shortfall is already reported as a failure.
    empty_newest = bool(newest_obs) and newest_obs.get("collector_status") == "SUCCEEDED" and not newest_obs.get("rows")
    unknown_newest = bool(newest_obs) and newest_obs.get("collector_status") == "UNREADABLE"
    universe = {r.get("isin") for r in (newest or {}).get("rows") or [] if r.get("isin")}
    dropped = sorted(set(latest) - universe) if universe else []

    currencies = {}
    by_ticker: dict[str, str | None] = {}
    for isin, (row, _obs) in latest.items():
        currencies[isin] = _ccy(row.get("currShort"))
        ticker = _ticker(row.get("reuters"))
        if ticker:
            by_ticker[ticker.upper()] = currencies[isin]
    # The Mubasher side is keyed by ISSUER TICKER, not by ISIN, so it needs the ticker-keyed map. Passing the ISIN-keyed one
    # left every financial summary with no currency at all, which read as "the source states no currency" when it does.
    mub = _mubasher_index(capture, Path(units_path) if units_path else None, by_ticker)

    cards = []
    for isin, (row, obs) in sorted(latest.items()):
        if universe and isin not in universe:
            continue
        ticker = _ticker(row.get("reuters"))
        issuer = (ticker or "").upper()
        instrument = str(row.get("instrument_kind") or "UNKNOWN")
        card: dict[str, Any] = {
            "isin": isin, "name_en": row.get("name"), "name_ar": row.get("nameA"),
            "instrument_type": instrument,
            "instrument_type_basis": MW.instrument_kind_basis(row),
            "currency": currencies.get(isin),
            "provider_tickers": {"egx": row.get("reuters"), "yahoo": None, "mubasher": issuer or None},
            "admission": {"research_admission": "NOT_ADMITTED",
                          "reason": "Displayed for inspection only; no admission decision has been made for this security."},
            "latest_quote": _quote_card(row, _date(obs.get("day_key")) or today, obs.get("fetched_at_utc"),
                                        obs.get("capture"), today),
            "volume": {"value": _num(row.get("volume")), "state": "OBSERVED" if row.get("volume") not in (None, "") else "MISSING",
                       "source": "EGX_PUBLIC_BETA"},
            "traded_value": ({"amount": _num(row.get("value")), "currency": currencies.get(isin), "kind": "ACTUAL_REPORTED",
                              "source": "EGX_PUBLIC_BETA", "note": "reported by the exchange's market-watch route"}
                             if _num(row.get("value")) is not None else
                             {"amount": None, "currency": currencies.get(isin), "kind": "UNKNOWN", "source": None,
                              "note": "the source returned no traded value for this row"}),
            "trade_count": {"value": _num(row.get("trades")), "state": "OBSERVED" if row.get("trades") not in (None, "") else "MISSING",
                            "source": "EGX_PUBLIC_BETA"},
            "sources": [], "financials": [], "announcements": [], "corporate_actions": [], "warnings": [],
        }
        close, vol = _dec(row.get("closePrice")), _dec(row.get("volume"))
        if close is not None and vol is not None:
            card["derived"] = {"close_times_volume": {"amount": _num(close * vol), "currency": currencies.get(isin),
                                                      "kind": "ESTIMATE",
                                                      "note": "close x volume; an estimate, not the reported traded value"}}
        if row.get("raw_sha256"):
            card["sources"].append({"source": "EGX_PUBLIC_BETA", "kind": "quote", "url": row.get("source_url"),
                                    "raw_sha256": row.get("raw_sha256"), "fetched_at_utc": obs.get("fetched_at_utc"),
                                    # Defaults to False, not True: an unverified row must never inherit a verified label.
                                    "verification": "RAW_HASH_MATCH" if row.get("raw_verified") is True else "UNVERIFIED"})
        hist = history_egx.get(isin)
        if hist:
            notes = ["official close and volume only; no open/high/low is admitted",
                     "the price basis is not stated by the source"]
            if hist.get("revisions"):
                notes.append(f"{hist['revisions']} session(s) are reported differently by two captures; the later value is "
                             "shown and the revision is counted, not averaged")
            card["history"] = {"available": True, "source": "EGX_PUBLIC_BETA", "first_session": _date(hist["first_session"]),
                               "last_session": _date(hist["last_session"]), "n_rows": hist["n_sessions"],
                               "price_basis": hist["price_basis"][0] if hist["price_basis"] else "UNKNOWN",
                               "quality": ", ".join(hist["quality"]), "series_id": None, "notes": notes}
        elif isin in history_yahoo:
            card["history"] = {"available": False, "source": "YAHOO_FINANCE_CHART_API", "first_session": None, "last_session": None,
                               "n_rows": history_yahoo[isin]["n_sessions"], "price_basis": "UNKNOWN",
                               "quality": ", ".join(history_yahoo[isin]["quality"]), "series_id": None,
                               "notes": ["a Yahoo history exists but is quarantined; it is not shown as a price history"]}
        else:
            card["history"] = {"available": False, "source": None, "first_session": None, "last_session": None, "n_rows": None,
                               "price_basis": None, "quality": None, "series_id": None,
                               "notes": ["no history capture exists for this security"]}
        if instrument == "RIGHTS":
            card["warnings"].append("This is a subscription-rights instrument, not an ordinary share: its price, volume and "
                                    "turnover are not comparable to the underlying equity and it is not part of any equity aggregate.")
        elif instrument == "BOND":
            card["warnings"].append("This is a bond instrument, not an ordinary share: its price is a bond price and is not "
                                    "comparable to an equity price.")
        m = mub.get(issuer)
        if m:
            card["financials"] = m["financials"]
            card["announcements"] = m["announcements"]
            card["corporate_actions"] = m["corporate_actions"]
            card["sources"] += m["sources"]
            q = m.get("quote")
            mub_turnover = _num((q or {}).get("turnover"))
            egx_value = _num((card["traded_value"] or {}).get("amount"))
            if mub_turnover is not None:
                if egx_value is not None:
                    rel = abs(mub_turnover - egx_value) / max(abs(mub_turnover), abs(egx_value))
                    verdict = (f"The two agree within {rel * 100:.6f}% but may share an upstream, so this is not independent "
                               "corroboration" if rel <= AGREE_TOLERANCE else
                               f"The two differ by {rel * 100:.2f}% and both values are kept with no automatic winner")
                else:
                    verdict = "The exchange route reported no traded value for this security"
                card["warnings"].append(
                    f"Mubasher reports turnover {mub_turnover:,.2f} without stating a currency; the exchange route reports "
                    f"{egx_value if egx_value is not None else 'nothing'}"
                    f"{'' if egx_value is None else ' ' + str(card['traded_value'].get('currency') or '')}. {verdict}.")
            for gap in m["gaps"]:
                card.setdefault("_gaps", []).append(gap)
            card["warnings"] += m.get("unresolved") or []
            if any(f["period_kind"] == "NOT_A_DISTINCT_PERIOD" for f in m["financials"]):
                dup = sorted({f["period_label_source"] for f in m["financials"] if f["period_kind"] == "NOT_A_DISTINCT_PERIOD"})
                card["warnings"].append(
                    f"The '{', '.join(dup)}' category is not a distinct period: it reproduces the annual figures exactly. "
                    "It is shown as the source labelled it, but it must not be read as an interim statement and must not be "
                    "added to other quarters.")
        card["states"] = _states_for(card)
        if card.get("currency") and card["currency"] != "EGP":
            # The exchange route labels this security in another currency. That is a claim to check, not a conversion to
            # perform: no FX rate is applied and the amounts are not comparable with EGP figures without one.
            card["states"]["conflicts"].append(
                f"the source labels this security in {card['currency']} while most of the exchange's listings are in EGP; "
                "the currency is not verified and no FX rate is applied")
            card["warnings"].append(
                f"Currency conflict: the exchange route reports this security in {card['currency']}. Prices and traded value "
                "are shown in that currency exactly as reported; nothing is converted and no EGP figure is derived.")
        for gap in card.pop("_gaps", []):
            card["states"]["failed"].append(f"{gap['kind']}: {gap.get('parse_state')} - {gap.get('reason')}")
        if empty_newest:
            # S-02: the universe shown is the newest capture that HAS rows, so every card must say it is not today's.
            # Without this the previous universe was listed as current and the component's PARTIAL state was the only
            # hint — on the cards themselves, nothing said so.
            card["states"]["stale"].append(
                "the newest whole-market capture is empty, so this observation comes from an earlier capture and is not "
                "today's market")
            card["warnings"].append(
                "The newest whole-market capture returned no rows. This security's figures are from an earlier capture; "
                "they are not today's observation.")
        elif unknown_newest:
            card["states"]["stale"].append(
                "the newest whole-market capture's record cannot be read, so whether a newer session was collected is "
                "unknown; this observation comes from an earlier capture")
            card["warnings"].append(
                "The newest whole-market capture record cannot be read. Whether this security was observed in a later "
                "session is unknown; these figures come from the newest capture that could be read.")
        card["display_labels"] = _labels(card)
        cards.append(card)

    # Both enumerations see the same folder, so the same unreadable record is named once.
    unique_problems: dict[tuple[str, str], dict[str, Any]] = {}
    for p in capture_problems:
        unique_problems.setdefault((str(p.get("capture")), str(p.get("code"))), p)
    capture_problems = list(unique_problems.values())
    retired = frozenset(str(c).strip() for c in (retired_components or ()) if str(c).strip())
    disc_path = Path(disclosure_home) if disclosure_home else None
    components = _components(root, observations, history_egx, history_yahoo, capture, mubasher_error, cards, today, built,
                             capture_problems, disclosure_home=disc_path, retired=retired)
    if empty_newest:
        components[0]["notes"].append(
            "The newest snapshot capture carries no rows, so the universe shown is the newest capture that does. An empty "
            "capture is reported as empty, never as a market with nothing listed.")
        components[0]["errors"].append({"code": "EMPTY_CAPTURE", "text": "The newest whole-market capture contains no rows.",
                                        "action": "Check the collector's own log for that run; do not read the previous "
                                                  "universe as today's."})
    if unknown_newest:
        components[0]["notes"].append(
            "The universe shown comes from the newest capture that could be read; the newest attempt's record is unreadable, "
            "so a later session may exist but is not verified and is not shown.")
    if dropped:
        components[0]["notes"].append(
            f"{len(dropped)} securit{'y' if len(dropped) == 1 else 'ies'} present in an earlier snapshot are absent from the "
            f"newest universe and are not listed: {', '.join(dropped[:8])}{'...' if len(dropped) > 8 else ''}")
    counts = {
        "securities": len(cards),
        "equities": sum(1 for c in cards if c["instrument_type"] == "EQUITY"),
        "non_equity_instruments": sum(1 for c in cards if c["instrument_type"] not in ("EQUITY",)),
        "with_quote": sum(1 for c in cards if (c["latest_quote"] or {}).get("price") is not None),
        "with_history": sum(1 for c in cards if (c["history"] or {}).get("available")),
        "with_financials": sum(1 for c in cards if c["financials"]),
        "needing_review": sum(1 for c in cards if NEEDS_REVIEW in c["display_labels"]),
    }
    return {"schema": SCHEMA, "built_at_utc": built.isoformat(), "builder": BUILDER,
            "outcome": _outcome(components, counts, built, retired=retired),
            "inputs": {"collector_root": str(root), "mubasher_export": str(mubasher_export) if mubasher_export else None,
                       "mubasher_export_sha256": _sha(Path(mubasher_export)) if mubasher_export and Path(mubasher_export).is_file() else None,
                       "units_determination": str(units_path) if units_path else None,
                       "disclosure_home": str(disc_path) if disc_path else None,
                       "retired_components": sorted(retired)},
            "collection": components, "counts": counts, "securities": cards,
            # Bars are kept out of the snapshot document (it would be tens of megabytes) and written beside it by
            # ``write_snapshot``, one file per security, so the chart can be served without loading everything.
            "_bars": {isin: series for isin, series in bars.items() if not universe or isin in universe}}


#: What the build is, as a machine reads it. PARTIAL is a warning exit, not a broken run: the snapshot is published and
#: the components that did not deliver are named. EMPTY/UNAVAILABLE/FAILED publish nothing, and each has its own code so a
#: scheduler can tell "the market returned no listings" from "a source failed" without parsing prose.
OUTCOME_EXIT = {"OK": 0, "PARTIAL": 2, "EMPTY": 3, "UNAVAILABLE": 4, "FAILED": 5}
REQUIRED_COMPONENTS = ("egx_whole_market", "egx_price_history", "mubasher")
UNHEALTHY = ("PARTIAL", "STALE", "BLOCKED", "FAILED", "UNAVAILABLE")


def _outcome(components: list[dict[str, Any]], counts: dict[str, int], built: datetime, *,
             retired: frozenset[str] = frozenset()) -> dict[str, Any]:
    """The build's own verdict, computed from the DATA each active component reported — not from any command's exit code.

    ``reasons`` carries the first concrete failure of each unhealthy active component, so a caller that logs only the
    outcome still knows which source was at fault. Retired components keep their honest underlying state inside
    ``component_states`` / ``collection`` without marking the snapshot ``PARTIAL``.
    """
    states = {str(c.get("component")): str(c.get("state") or "UNKNOWN") for c in components}
    active_states = {k: v for k, v in states.items() if k not in retired}
    active_required = [k for k in REQUIRED_COMPONENTS if k not in retired]
    failed = sorted(k for k, v in active_states.items() if v == "FAILED")
    unavailable = sorted(k for k, v in active_states.items() if v in ("UNAVAILABLE", "BLOCKED"))
    degraded = sorted(k for k, v in active_states.items() if v in UNHEALTHY)
    n = int(counts.get("securities") or 0)
    if n > 0:
        state = "OK" if not degraded else "PARTIAL"
    elif any(active_states.get(k) == "FAILED" for k in active_required) or failed:
        state = "FAILED"
    elif degraded:
        state = "UNAVAILABLE"
    else:
        state = "EMPTY"
    reasons: list[str] = []
    for c in components:
        name, st = str(c.get("component")), str(c.get("state") or "UNKNOWN")
        if name in retired or st not in UNHEALTHY:
            continue
        err = next((e for e in c.get("errors") or [] if isinstance(e, dict)), None)
        detail = (f"{err.get('code')}: {err.get('text')}" if err else
                  next((str(x) for x in c.get("notes") or [] if x), ""))
        reasons.append(f"{name} is {st}" + (f" — {detail}" if detail else ""))
    out = {"state": state, "publishable": state in ("OK", "PARTIAL") and n > 0,
           "exit_code": OUTCOME_EXIT[state], "securities": n,
           "required": active_required, "failed_components": failed,
           "unavailable_components": unavailable, "degraded_components": degraded,
           "component_states": states, "reasons": reasons, "built_at_utc": built.isoformat(),
           "published_at_utc": None}
    if retired:
        out["retired_components"] = sorted(retired)
    return out


def _cov(c: Any) -> dict[str, Any] | None:
    """Only the coverage fields the contract declares, so an adapter's extra counters cannot break the response."""
    if not isinstance(c, dict):
        return None
    out = {k: c.get(k) for k in ("advertised", "returned", "accepted", "rejected") if isinstance(c.get(k), int)}
    reasons = c.get("rejected_reasons")
    out["rejected_reasons"] = {str(k): int(v) for k, v in reasons.items() if isinstance(v, int)} if isinstance(reasons, dict) else {}
    # The one flag that says the universe is partial must survive to the client; without it a reader had to infer "partial"
    # from four numbers that do not say which are supposed to reconcile.
    out["partial_universe"] = c.get("partial_universe") if isinstance(c.get("partial_universe"), bool) else None
    return out


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _components(root: Path, observations: list[dict[str, Any]], history_egx: dict[str, Any],
                history_yahoo: dict[str, Any], capture: MB.Capture | None, mubasher_error: str | None,
                cards: list[dict[str, Any]], today: date, built: datetime,
                capture_problems: list[dict[str, Any]] | None = None, *,
                disclosure_home: Path | None = None,
                retired: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """One component per source, each describing its DATA outcome — never a command's exit code."""
    comps: list[dict[str, Any]] = []
    ok = [o for o in observations if o.get("collector_status") == "SUCCEEDED"]
    failed = [o for o in observations if o.get("collector_status") == "FAILED"]
    unreadable = [o for o in observations if o.get("collector_status") == "UNREADABLE"]
    last_ok = ok[-1] if ok else None
    # "Latest success" is a SUCCESS THAT DELIVERED A UNIVERSE. A run that succeeded and returned zero rows is not evidence
    # that securities were collected, and it must not become the reference for freshness either.
    ok_with_rows = [o for o in ok if o.get("rows")]
    last_success = ok_with_rows[-1] if ok_with_rows else None
    last_any = observations[-1] if observations else None
    # Rows recovered from several failed captures are the same securities observed more than once, so the number reported
    # must count distinct ISINs: summing per capture reported 1224 "rows" for a 224-security universe.
    recovered_isins = {str(r.get("isin")) for o in failed for r in (o.get("rows") or [])
                       if isinstance(r, dict) and r.get("isin")}
    recovered_rows = len(recovered_isins)
    state = "UNAVAILABLE"
    if last_any is not None:
        # A failed latest attempt outranks staleness: the collector is discarding every run, and that is the headline even
        # when the retained pages let the application rebuild the universe.
        if last_any.get("collector_status") == "UNREADABLE":
            # The newest record cannot be read, so the latest attempt's outcome is unknown — and an older success must not
            # be presented as current. This is PARTIAL, not FAILED: no source failure is established, only a missing record.
            state = "PARTIAL" if ok else "UNAVAILABLE"
        elif last_any.get("collector_status") != "SUCCEEDED":
            state = "FAILED"
        elif last_success and (today - (_date(last_success.get("day_key")) or today)).days > FRESH_DAYS:
            state = "STALE"
        elif (last_any.get("coverage") or {}).get("partial_universe"):
            state = "PARTIAL"
        else:
            state = "OK"
    newest_capture = (last_any or {}).get("capture")
    newest_problems = [p for p in (capture_problems or [])
                       if last_any is not None and last_any.get("collector_status") == "UNREADABLE"
                       and p.get("capture") == newest_capture]
    older_problems = [p for p in (capture_problems or []) if p not in newest_problems]
    comps.append({
        "component": "egx_whole_market", "label": "Whole-market snapshot (EGX official)",
        "state": state,
        "latest_success": None if not last_success else {
            "session_date": last_success.get("day_key"), "collected_at_utc": last_success.get("fetched_at_utc"),
            "rows": len(last_success.get("rows") or []), "capture": last_success.get("capture")},
        "latest_attempt": None if not last_any else {
            "session_date": last_any.get("day_key"), "collected_at_utc": last_any.get("fetched_at_utc"),
            "status": {"SUCCEEDED": "succeeded", "FAILED": "failed", "UNREADABLE": "unreadable"}.get(
                str(last_any.get("collector_status")), str(last_any.get("collector_status") or "unknown").lower()),
            "error": last_any.get("collector_error"), "capture": last_any.get("capture")},
        "freshness_days": None if not last_success else (today - (_date(last_success.get("day_key")) or today)).days,
        "coverage": _cov((last_any or {}).get("coverage")),
        "recovered": ({"available": recovered_rows > 0, "rows": recovered_rows,
                       "captures": len([o for o in failed if o.get("rows")]),
                       "note": "Rebuilt from retained raw pages after the collector's own capture failed. The collector's "
                               "failure is not cancelled by the recovery: the scheduled step still discards the universe."}
                      if recovered_rows else None),
        "errors": ([{"code": "SNAPSHOT_ABORTED", "text": f"The collector discarded the whole-market snapshot: {last_any.get('collector_error')}.",
                     "action": "The application recovers the retained pages; the collector's failure stands until a run succeeds."}]
                   if last_any and last_any.get("collector_status") == "FAILED" else []) +
                  # Only the newest record changes the meaning of the data shown: it says the latest attempt is unknown.
                  # An older unreadable record is named in the notes instead, so a long-past corrupt folder cannot keep every
                  # later build in error for ever.
                  ([{"code": str(p.get("code") or "PROVENANCE_UNREADABLE"),
                     "text": f"The newest capture record ({p.get('capture')}) cannot be read: {p.get('error')}. Its outcome is "
                             "unknown, so it is counted as neither a successful nor a failed collection and its rows are not used.",
                     "action": "Inspect or restore the record. A capture whose provenance cannot be read is not evidence, and "
                               "an older capture is not a substitute for the newest attempt."}
                    for p in newest_problems]),
        "notes": ([f"{len(unreadable)} capture record(s) cannot be read and are reported as gaps."] if unreadable else []) +
                 ([f"An older capture record cannot be read and is not used: {', '.join(p.get('capture') for p in older_problems)}."]
                  if older_problems else []) +
                 [f"{len(failed)} failed snapshot capture(s) and {len(ok)} successful one(s) are retained.",
                  "The price shown is the source's closePrice against its own lastTradeDate label. On this route that "
                  "field can carry a previous session forward (a row whose lastTradeDate is older than the page's "
                  "writeTime), so a stale label is a property of the source, not only of the collection."],
    })
    hist_last = max((h["last_session"] for h in history_egx.values()), default=None)
    comps.append({
        "component": "egx_price_history", "label": "Price history (EGX official, close and volume)",
        "state": "OK" if history_egx else "UNAVAILABLE",
        "latest_success": None if not hist_last else {"session_date": hist_last, "rows": len(history_egx)},
        "freshness_days": None if not hist_last else (today - (_date(hist_last) or today)).days,
        "notes": ["official close and volume only; open/high/low are not supplied by this route"] +
                 ([f"{len(capture_problems)} capture record(s) cannot be read; any history capture among them is not staged."]
                  if capture_problems else []),
        "errors": [], "coverage": None, "latest_attempt": None, "recovered": None,
    })
    quarantined = [i for i, h in history_yahoo.items() if any("QUARANTIN" in q for q in h["quality"])]
    comps.append({
        "component": "yahoo_price_history", "label": "Price history (Yahoo, quarantined)",
        "state": "BLOCKED" if quarantined else ("OK" if history_yahoo else "UNAVAILABLE"),
        "latest_success": None, "latest_attempt": None, "freshness_days": None, "coverage": None, "recovered": None,
        "notes": [f"{len(history_yahoo)} Yahoo histories retained, {len(quarantined)} quarantined on an instrument-type disagreement."],
        "errors": ([{"code": "INSTRUMENT_TYPE_MISMATCH",
                     "text": "Yahoo identifies these EGX instruments with a different instrument type, so their histories stay quarantined.",
                     "action": "Resolve the instrument type per ISIN before any of these histories is used."}] if quarantined else []),
    })
    comps.append(_document_component(root, today=today, disclosure_home=disclosure_home))
    if capture is None:
        comps.append({"component": "mubasher", "label": "Mubasher structured data", "state": "UNAVAILABLE",
                      "latest_success": None, "latest_attempt": None, "freshness_days": None, "coverage": None,
                      "recovered": None, "errors": ([{"code": "NO_CAPTURE", "text": mubasher_error or "No Mubasher capture was supplied.",
                                                      "action": "Run the information service's Mubasher export."}] if mubasher_error else []),
                      "notes": ["quotes, financial summaries and announcements come from a hash-verified capture; the "
                                "application makes no Mubasher request itself"]})
    else:
        parsed = [p for p in capture.pages if p.usable]
        gaps = capture.gaps()
        bad_hash = [p for p in capture.pages if p.raw_verification == "RAW_HASH_MISMATCH"]
        comps.append({
            "component": "mubasher", "label": "Mubasher structured data",
            # PARTIAL means "some pages were read and some were not". With no usable page at all the source delivered
            # nothing, so the state is FAILED however many gaps explain it.
            "state": ("FAILED" if not parsed else ("PARTIAL" if (gaps or bad_hash) else "OK")),
            # S-18: with no parsed page there was no success to report; the capture time belongs on the attempt, which also
            # carries the reason the pages were not usable.
            "latest_success": ({"collected_at_utc": capture.captured_at_utc, "rows": len(parsed)} if parsed else None),
            "latest_attempt": {"collected_at_utc": capture.captured_at_utc,
                               "status": "captured" if parsed else "no page parsed", "adapter": capture.adapter,
                               "error": None if parsed else (
                                   "; ".join(f"{g['kind']} for {g['issuer'] or 'all issuers'}: {g['reason']}"
                                             for g in gaps[:3]) or "no page parsed")},
            "freshness_days": (today - (_date(capture.captured_at_utc) or today)).days if capture.captured_at_utc else None,
            "coverage": {"advertised": len(capture.pages), "returned": len(parsed), "accepted": len(parsed),
                         "rejected": len(gaps), "rejected_reasons": {g["parse_state"]: sum(1 for x in gaps if x["parse_state"] == g["parse_state"]) for g in gaps}},
            "recovered": None,
            "errors": ([{"code": "RAW_HASH_MISMATCH", "text": f"{len(bad_hash)} page(s) do not match their declared sha256.",
                         "action": "Re-export the capture; a page whose bytes changed is not evidence."}] if bad_hash else []) +
                      ([{"code": g["parse_state"], "text": f"{g['kind']} for {g['issuer'] or 'all issuers'}: {g['reason']}",
                         "action": "Reported as a gap; it is not a successful collection."} for g in gaps]),
            "notes": [f"{len(parsed)} of {len(capture.pages)} page(s) parsed; the rest are reported as gaps."],
        })
    for comp in comps:
        if comp.get("component") in retired:
            comp.setdefault("notes", []).append(
                "Retired from official snapshot outcome (superseded by official EGX BFF / EODHD reconciliation)."
            )
    return comps


# --------------------------------------------------------------------------- publication
#: A market home holds snapshots whose histories are content-addressed, so one series is stored once and every snapshot that
#: referenced it keeps resolving to the same bytes. The ISIN is used here only after it matches the shape an ISIN has: a
#: build may not turn a field it read from a capture into a path segment.
ISIN_SHAPE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
HISTORY_SCHEMA = "aqr.market.history/1"
LOCK_TIMEOUT_S = 15.0
LOCK_STALE_S = 120.0


def _atomic_write(path: Path, data: str | bytes) -> None:
    """Write through a temporary file in the same folder and replace, so a reader never sees a half-written document."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        with tmp.open("wb") as fh:
            fh.write(data.encode("utf-8") if isinstance(data, str) else data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


@contextmanager
def _index_lock(home: Path):
    """An exclusive lock for the read-append-write of ``index.json``; two builds must not drop each other's entry."""
    import socket

    from egxlab.staging.unified_refresh import _is_pid_alive

    lock = home / "index.lock"
    hostname = socket.gethostname()
    deadline = time.monotonic() + LOCK_TIMEOUT_S
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                payload = json.dumps({"pid": os.getpid(), "host": hostname, "ts": datetime.now(timezone.utc).isoformat()})
                os.write(fd, payload.encode("utf-8"))
            finally:
                os.close(fd)
            break
        except FileExistsError:
            stale = False
            try:
                st_lock = lock.stat()
                age = time.time() - st_lock.st_mtime
                stale = age > LOCK_STALE_S
                if not stale and age > 5.0:
                    meta = json.loads(lock.read_text(encoding="utf-8"))
                    if meta.get("host") == hostname and not _is_pid_alive(meta.get("pid")):
                        stale = True
            except (OSError, ValueError):
                pass
            if stale:
                try:
                    lock.unlink()
                except OSError:
                    pass
                continue
            if time.monotonic() > deadline:
                raise TimeoutError(f"the market home index is locked by another build ({lock})")
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def _history_payload(isin: str, series: list[dict[str, Any]]) -> tuple[dict[str, Any], str, bytes]:
    """The canonical history document and its content address.

    Nothing mutable goes into the hash (no build time, no file name): the address is a function of the series alone, so a
    later build that observes the same sessions writes the same address and cannot replace different bytes under it.
    """
    obj = {"schema": HISTORY_SCHEMA, "isin": isin, "source": "EGX_PUBLIC_BETA",
           "price_basis": (series[0].get("price_basis") if series else "UNKNOWN"), "points": series}
    body = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False).encode("utf-8")
    return obj, hashlib.sha256(body).hexdigest(), body


def _index_entries(home: Path) -> list[dict[str, Any]]:
    index = home / "index.json"
    if not index.is_file():
        return []
    try:
        doc = json.loads(index.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = doc.get("snapshots") if isinstance(doc, dict) else None
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def write_snapshot(doc: dict[str, Any], market_home: Path | str) -> Path:
    """Publish one snapshot, its content-addressed histories, and the append-only index.

    Earlier evidence is never overwritten: a history is stored under the hash of its own content, snapshots keep both when
    two builds land in the same second, and the index entry is appended under a lock so a concurrent build cannot drop it.
    An invalid ISIN yields no history file (and is reported in the snapshot) rather than a path outside ``history/``.
    """
    home = Path(market_home)
    home.mkdir(parents=True, exist_ok=True)
    doc = dict(doc)
    bars = doc.pop("_bars", None) or {}
    if not isinstance(bars, dict):
        bars = {}
    hist_dir = home / "history"
    problems: list[dict[str, str]] = []
    by_isin = {str(c.get("isin")): c for c in doc.get("securities") or [] if isinstance(c, dict)}
    for isin, series in bars.items():
        if not isinstance(isin, str) or not ISIN_SHAPE.fullmatch(isin):
            problems.append({"isin": str(isin), "problem": "not an ISIN, so no history file was written"})
            continue
        if not isinstance(series, list):
            problems.append({"isin": isin, "problem": "the history is not a list of points"})
            continue
        obj, sha, body = _history_payload(isin, series)
        path = hist_dir / f"{sha}.json"
        if path.is_file():
            try:
                same = hashlib.sha256(path.read_bytes()).hexdigest() == sha
            except OSError:
                same = False
            if not same:                                   # a file at a content address that does not match is not kept
                _atomic_write(path, body)
        else:
            _atomic_write(path, body)
        card = by_isin.get(isin)
        if card is not None and isinstance(card.get("history"), dict):
            card["history"]["series_id"] = sha             # the API resolves this address; no file name is published
    if problems:
        doc["history_problems"] = problems
    # Publication is its own moment: the build may have taken minutes, and a reader must be able to say when the document
    # it is looking at became servable. It is never made equal to a collection time.
    published_at = datetime.now(timezone.utc).isoformat()
    doc["published_at_utc"] = published_at
    if isinstance(doc.get("outcome"), dict):
        outcome = dict(doc["outcome"])
        outcome["published_at_utc"] = published_at
        doc["outcome"] = outcome
    stamp = _iso(doc["built_at_utc"]).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = home / f"market_snapshot_{stamp}.json"
    n = 1
    while True:
        try:
            with path.open("x", encoding="utf-8", newline="\n") as fh:   # exclusive: two builds keep both files
                fh.write(json.dumps(doc, indent=1, default=str, ensure_ascii=False))
                fh.flush()
                os.fsync(fh.fileno())
            break
        except FileExistsError:
            n += 1
            path = home / f"market_snapshot_{stamp}_{n}.json"
    with _index_lock(home):
        entries = _index_entries(home)
        entries.append({"file": path.name, "built_at_utc": doc["built_at_utc"],
                        "published_at_utc": published_at,
                        "publishable": bool((doc.get("outcome") or {}).get("publishable", True))})
        _atomic_write(home / "index.json", json.dumps({"schema": SCHEMA, "snapshots": entries}, indent=1))
    return path


def _snapshot_usable(path: Path) -> tuple[dict[str, Any] | None, str]:
    """A snapshot this service can serve: readable JSON, the right schema, and not explicitly unpublished."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        return None, f"cannot be read ({e})"
    except ValueError as e:
        return None, f"is not valid JSON ({e})"
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return None, f"is not {SCHEMA}"
    outcome = doc.get("outcome")
    if isinstance(outcome, dict) and outcome.get("publishable") is False:
        return None, f"is marked {outcome.get('state', 'unpublishable')} and is not served"
    try:
        datetime.fromisoformat(str(doc.get("built_at_utc")))
    except (TypeError, ValueError):
        return None, "has no readable built_at_utc"
    return doc, ""


def _safe_snapshot_name(name: str) -> bool:
    return bool(name) and not any(sep in name for sep in ("/", "\\", "..")) and name.endswith(".json")


def latest_snapshot(market_home: Path | str, problems: list[str] | None = None) -> Path | None:
    """The newest SERVABLE snapshot, chosen by its recorded build time — never a corrupt or unpublished file.

    A truncated or unreadable snapshot used to be served as if nothing had ever been built, and an EMPTY attempt could
    replace a good snapshot. Such a file is skipped and named in ``problems``; the previous usable snapshot keeps serving.

    Files named by the index and files present but missing from it are both considered, so an index write that lost an
    entry does not hide a snapshot that exists. Build times come from the index where it has one and from the document
    itself otherwise; the order is by that time, then by index order, so two builds in one second still serve the later.
    """
    home = Path(market_home)
    entries = [e for e in _index_entries(home) if _safe_snapshot_name(str(e.get("file") or ""))]
    by_name = {str(e["file"]): e for e in entries}
    ranked: list[tuple[datetime, int, Path]] = []
    considered: set[str] = set()
    for order, (name, entry) in enumerate(by_name.items()):
        considered.add(name)
        path = home / name
        if not path.is_file():
            if problems is not None:
                problems.append(f"{name}: the index names it but the file is missing")
            continue
        doc, why = _snapshot_usable(path)
        if doc is None:
            if problems is not None:
                problems.append(f"{name}: {why}")
            continue
        built = _parse_built(entry.get("built_at_utc")) or _parse_built(doc.get("built_at_utc"))
        ranked.append((built or datetime.min.replace(tzinfo=timezone.utc), order, path))
    for order, path in enumerate(sorted(home.glob("market_snapshot_*.json"))):
        if path.name in considered:
            continue
        doc, why = _snapshot_usable(path)
        if doc is None:
            if problems is not None:
                problems.append(f"{path.name}: {why} (it is not the served snapshot)")
            continue
        built = _parse_built(doc.get("built_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)
        ranked.append((built, len(by_name) + order, path))
    if not ranked:
        return None
    return max(ranked, key=lambda r: (r[0], r[1]))[2]


def _parse_built(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def newest_snapshot_document(market_home: Path | str) -> tuple[dict[str, Any] | None, Path | None]:
    """The newest readable snapshot, published or not — what status reports when nothing is servable.

    ``latest_snapshot`` refuses an EMPTY/FAILED attempt by design. The status endpoint still has to say that such an
    attempt exists and what it concluded, otherwise its refusal can only be described as "no snapshot", which is false.
    """
    home = Path(market_home)
    best: tuple[datetime, Path] | None = None
    for path in home.glob("market_snapshot_*.json") if home.is_dir() else []:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            continue
        built = _parse_built(doc.get("built_at_utc"))
        if built is not None and (best is None or built > best[0]):
            best = (built, path)
    if best is None:
        return None, None
    doc, why = _snapshot_usable(best[1])
    if doc is None:                                        # readable enough to rank, not usable as a whole
        try:
            doc = json.loads(best[1].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, best[1]
    return doc, best[1]


__all__ = ["build", "write_snapshot", "latest_snapshot", "newest_snapshot_document", "FRESH_DAYS", "AGREE_TOLERANCE",
           "SCHEMA", "ISIN_SHAPE", "OUTCOME_EXIT"]

