"""Session evidence for one Cairo day from two EGX market-watch snapshots of the owner's collector (read-only).

Usage:  uv run python scripts/research/snapshot_session_evidence.py --collector-root <egx_collection_v1/data> --before <capture>
            --after <capture> --day YYYY-MM-DD --out-json <full json> [--out-summary-json <counts and identifiers only>]

Question: did the public market-watch route show fresh trading activity on ``--day`` between an earlier snapshot (e.g. the
06:53 Cairo probe) and a later one taken after the assumed publication time (the lab calendar's 14:30 close + 60 min)?

* Values are read from the collector's raw pages, each re-hashed against the sha256 its request recorded; a page that does not
  match is not used and the snapshot is marked incomplete. The collector's rows.csv is only cross-checked against the raw pages
  (both directions). An incomplete snapshot, or a later snapshot taken before the assumed publication time, gives no verdict.
* Per instrument (by ISIN), with the session fields that changed recorded as ``changed_fields``:
  - ABSENT_BEFORE / ABSENT_AFTER: not in that snapshot. The market-watch response is an observed source set of unverified
    completeness; absence is not evidence of delisting.
  - UNCHANGED: no session field changed.
  - INSUFFICIENT_EVIDENCE: a prerequisite is missing. A chronology claim needs a valid writeTime in both snapshots; a price
    chain needs a finite positive earlier close and later previous close; an activity claim needs a trade count. ``why``
    names what is missing.
  - METADATA_ONLY: only writeTime and/or the lastTradeDate label changed. A writer timestamp refresh is metadata updating, not
    evidence of fresh trades.
  - ALREADY_AT_DAY_BEFORE: the earlier snapshot was already written on the day. CHANGED_NOT_TO_DAY: the later writeTime is not
    on the day.
  - ADVANCED_CHAIN_BREAK: written on the day, but the later previous close is not the earlier close.
  - ADVANCED_TO_DAY_NO_TRADES: chained and rolled forward, with a trade count of 0.
  - ADVANCED_ACTIVITY_UNCHANGED: chained and traded, but no activity field (prices other than the previous close, volume,
    value, trades) changed: a rollover, not fresh activity.
  - ADVANCED_TO_DAY: chained, traded, and at least one activity field changed. Equal values in some fields are expected on
    genuine sessions; no rule requires every number to change.
* Session activity (``verdict``) is separate from individual instruments' anomalies, so one absent security or one chain break
  does not refute activity elsewhere:
  - FRESH_ACTIVITY_OBSERVED: at least one instrument is ADVANCED_TO_DAY (``session_activity`` gives how many of how many);
  - ROLLOVER_WITHOUT_FRESH_ACTIVITY: none is, but some rolled forward;
  - NO_NEW_SESSION_OBSERVED: every compared instrument is UNCHANGED or METADATA_ONLY. The feed was not refreshed, or no session
    took place; this does not say which;
  - INSUFFICIENT_EVIDENCE: otherwise;
  - NOT_APPLICABLE: the inputs cannot answer the question.
  Every instrument not counted as fresh activity is listed by class in ``not_counted_as_fresh_activity``.
* Every verdict is PROVISIONAL: the lab calendar is not VERIFIED, writeTime carries no stated timezone, and this is one public
  website route, not an exchange notice. Source labels (lastTradeDate) are reported as given, never shifted.

This is calendar evidence for the owner's review. It changes no calendar, staging record, admission or recommendation.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from egxlab.staging.collection import raw_path, verify_raw
from egxlab.staging.core import CAIRO, EgxCalendar

SCHEMA = "egxlab-session-evidence/2"
METADATA_FIELDS = ("lastTradeDate", "writeTime")
ACTIVITY_FIELDS = ("lastPrice", "closePrice", "openPrice", "high", "low", "volume", "value", "trades")
SESSION_FIELDS = METADATA_FIELDS + ("lastPrice", "closePrice", "openPrice", "prevClose", "high", "low", "volume", "value", "trades")
CSV_FIELDS = ("reuters", "currShort") + SESSION_FIELDS
CLASSES = ("ADVANCED_TO_DAY", "ADVANCED_TO_DAY_NO_TRADES", "ADVANCED_ACTIVITY_UNCHANGED", "ADVANCED_CHAIN_BREAK", "METADATA_ONLY",
           "UNCHANGED", "INSUFFICIENT_EVIDENCE", "CHANGED_NOT_TO_DAY", "ALREADY_AT_DAY_BEFORE", "ABSENT_BEFORE", "ABSENT_AFTER")
ROLLED = ("ADVANCED_TO_DAY_NO_TRADES", "ADVANCED_ACTIVITY_UNCHANGED")
SOURCE_REASONS = ["writeTime carries no stated timezone; its date is read as the Cairo date",
                  "one public website route (market-watch), not an exchange notice",
                  "not yet corroborated by EGX history bars for the day"]
CAVEATS = ["an unchanged later snapshot means the feed was not refreshed or no session took place; it does not establish which",
           "a writer timestamp refresh alone is metadata updating, not evidence of fresh trades",
           "session activity is reported apart from individual instruments' anomalies; one anomaly does not refute activity elsewhere",
           "source date labels (lastTradeDate) are reported as given and never shifted",
           "values are read from hash-verified raw pages; the collector's rows.csv is only cross-checked",
           "evidence for the owner's calendar review only: no calendar, staging, admission or recommendation is changed"]
SOURCE_SET = ("UNVERIFIED: the market-watch response is an observed source set, not a verified listing; an instrument absent "
              "from it may not have traded or may not have been served, and absence is not evidence of delisting")


def _dec(x: Any) -> Decimal | None:
    if x in (None, "") or isinstance(x, bool):
        return None
    try:
        v = Decimal(str(x))
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _positive(x: Any) -> Decimal | None:
    v = _dec(x)
    return v if v is not None and v > 0 else None


def _same(a: Any, b: Any) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    x, y = _dec(a), _dec(b)
    if x is not None and y is not None:
        return x == y
    return str(a).strip() == str(b).strip()


def _write_date(s: Any) -> date | None:
    for fmt in ("%Y%m%d%H%M", "%Y%m%d%H%M%S"):
        try:
            return datetime.strptime(str(s or ""), fmt).date()
        except ValueError:
            pass
    return None


def _utc(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _cairo(t: datetime | None) -> str | None:
    return t.astimezone(CAIRO).strftime("%Y-%m-%d %H:%M:%S") if t else None


def load_snapshot(root: Path, capture: Path) -> dict[str, Any]:
    """isin -> record from the capture's raw pages (re-hashed), with the page checks and a two-way rows.csv cross-check."""
    root, capture = Path(root), Path(capture)
    prov = json.loads((capture / "provenance.json").read_text(encoding="utf-8-sig"))
    pages: list[dict[str, Any]] = []
    records: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    totals: set[int] = set()
    for i, req in enumerate(prov.get("requests") or [], 1):
        sha = req.get("raw_sha256")
        ok, check = verify_raw(root, sha)
        page = {"page": i, "raw_sha256": sha, "check": check, "http_status": req.get("http_status"),
                "fetched_at_utc": req.get("fetched_at_utc"), "http_date": req.get("http_date")}
        pages.append(page)
        if not ok:
            problems.append(f"page {i}: raw {check}")
            continue
        doc = json.loads(raw_path(root, sha).read_bytes())
        data = doc.get("data", {}).get("data") if isinstance(doc.get("data"), dict) else None
        total = doc.get("totalCount")
        if doc.get("success") is not True or not isinstance(data, list) or type(total) is not int:
            problems.append(f"page {i}: not a market-watch envelope")
            continue
        page["rows"] = len(data)
        totals.add(total)
        for it in data:
            isin = it.get("isin") if isinstance(it, dict) else None
            if not isin or isin in records:
                problems.append(f"page {i}: missing or duplicate ISIN {isin!r}")
                continue
            records[isin] = {"isin": isin, **{k: it.get(k) for k in CSV_FIELDS}}
    total = next(iter(totals)) if len(totals) == 1 else None
    if not pages:
        problems.append("no page requests recorded")
    if total is None:
        problems.append(f"advertised totalCount missing or changing across pages: {sorted(totals)}")
    elif len(records) != total:
        problems.append(f"{len(records)} records read for an advertised totalCount of {total}")
    csv_mismatches: list[dict[str, Any]] = []
    seen: set[str] = set()
    if (capture / "rows.csv").exists():
        with (capture / "rows.csv").open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                isin = row.get("isin") or ""
                seen.add(isin)
                rec = records.get(isin)
                if rec is None:
                    csv_mismatches.append({"isin": isin, "field": "row", "csv": "present", "raw": None})
                    continue
                csv_mismatches += [{"isin": isin, "field": f, "csv": row[f], "raw": rec.get(f)}
                                   for f in CSV_FIELDS if f in row and not _same(row[f], rec.get(f))]
    csv_mismatches += [{"isin": isin, "field": "row", "csv": None, "raw": "present"} for isin in sorted(set(records) - seen)]
    pairs = Counter(f"{str(r.get('lastTradeDate') or '')[:10]} / {_write_date(r.get('writeTime'))}" for r in records.values())
    fetched = _utc(prov.get("fetched_at_utc"))
    return {"capture": capture.name, "fetched_at_utc": prov.get("fetched_at_utc"), "fetched_at_cairo": _cairo(fetched), "pages": pages,
            "total_count": total, "records": records, "complete": not problems, "problems": problems,
            "csv_mismatches": csv_mismatches, "label_pairs": dict(sorted(pairs.items()))}


def classify(b: dict[str, Any] | None, a: dict[str, Any] | None, day: date) -> dict[str, Any]:
    """{class, changed_fields, why} for one instrument (see the module docstring for the classes)."""
    if b is None or a is None:
        return {"class": "ABSENT_BEFORE" if b is None else "ABSENT_AFTER", "changed_fields": [],
                "why": "not in that snapshot's observed source set (completeness unverified; not evidence of delisting)"}
    changed = [f for f in SESSION_FIELDS if not _same(b.get(f), a.get(f))]

    def out(cls: str, why: str = "") -> dict[str, Any]:
        return {"class": cls, "changed_fields": changed, "why": why}
    if not changed:
        return out("UNCHANGED")
    wb, wa = _write_date(b.get("writeTime")), _write_date(a.get("writeTime"))
    if wb is None or wa is None:
        return out("INSUFFICIENT_EVIDENCE", "no chronology: writeTime missing or invalid in the "
                   + " and ".join(n for n, w in (("earlier", wb), ("later", wa)) if w is None) + " snapshot")
    if set(changed) <= set(METADATA_FIELDS):
        return out("METADATA_ONLY", "only " + " and ".join(changed) + " changed: metadata updating, not evidence of fresh trades")
    if wb >= day:
        return out("ALREADY_AT_DAY_BEFORE", f"earlier snapshot already written {wb}")
    if wa != day:
        return out("CHANGED_NOT_TO_DAY", f"later snapshot written {wa}")
    close_b, prev_a = _positive(b.get("closePrice")), _positive(a.get("prevClose"))
    if close_b is None or prev_a is None:
        return out("INSUFFICIENT_EVIDENCE", "no price chain: the earlier close and the later previous close must both be finite and positive")
    if close_b != prev_a:
        return out("ADVANCED_CHAIN_BREAK", "the later previous close is not the earlier close")
    trades = _dec(a.get("trades"))
    if trades is None or trades < 0:
        return out("INSUFFICIENT_EVIDENCE", "no activity claim: the later trade count is missing or invalid")
    if trades == 0:
        return out("ADVANCED_TO_DAY_NO_TRADES")
    if not any(f in changed for f in ACTIVITY_FIELDS):
        return out("ADVANCED_ACTIVITY_UNCHANGED", "only the reference price rolled forward; every activity field repeats")
    return out("ADVANCED_TO_DAY")


def _header(s: dict[str, Any]) -> dict[str, Any]:
    return {k: s[k] for k in ("capture", "fetched_at_utc", "fetched_at_cairo", "pages", "total_count", "complete", "problems", "label_pairs")} | \
        {"csv_mismatch_count": len(s["csv_mismatches"])}


def compare(before: dict[str, Any], after: dict[str, Any], day: date, cal: EgxCalendar) -> dict[str, Any]:
    why_na: list[str] = []
    for name, s in (("before", before), ("after", after)):
        if not s["complete"]:
            why_na.append(f"{name} snapshot incomplete: {'; '.join(s['problems']) or 'raw pages not all verified'}")
    fb, fa = _utc(before["fetched_at_utc"]), _utc(after["fetched_at_utc"])
    published = datetime.combine(day, cal.close_local, CAIRO) + timedelta(minutes=cal.publish_lag_minutes)
    if fa is None or fa < published:
        why_na.append(f"after snapshot fetched {_cairo(fa)} Cairo, before the assumed publication time {_cairo(published)} "
                      f"(calendar close {cal.close_local:%H:%M} + {cal.publish_lag_minutes} min)")
    if fb is None or fa is None or fb >= fa:
        why_na.append("before snapshot was not fetched before the after snapshot")
    instruments = []
    for isin in sorted(set(before["records"]) | set(after["records"])):
        b, a = before["records"].get(isin), after["records"].get(isin)
        view = {k: v for k, v in (("before", b), ("after", a)) if v is not None}
        instruments.append({"isin": isin, "reuters": (a or b or {}).get("reuters"), **classify(b, a, day),
                            **{k: {f: v.get(f) for f in ("lastTradeDate", "writeTime", "prevClose", "closePrice", "trades", "volume")}
                               for k, v in view.items()}})
    counts = Counter(i["class"] for i in instruments)
    compared = sum(1 for i in instruments if not i["class"].startswith("ABSENT"))
    if why_na:
        verdict = "NOT_APPLICABLE"
    elif counts["ADVANCED_TO_DAY"]:
        verdict = "FRESH_ACTIVITY_OBSERVED"
    elif any(counts[c] for c in ROLLED):
        verdict = "ROLLOVER_WITHOUT_FRESH_ACTIVITY"
    elif compared and counts["UNCHANGED"] + counts["METADATA_ONLY"] == compared:
        verdict = "NO_NEW_SESSION_OBSERVED"
    else:
        verdict = "INSUFFICIENT_EVIDENCE"
    return {"schema": SCHEMA, "day": day.isoformat(), "verdict": verdict, "status": "PROVISIONAL",
            "provisional_because": cal.provisional_reasons(day, day) + SOURCE_REASONS, "why_not_applicable": why_na,
            "calendar": {"verification": cal.verification, "day_counted_as_session": cal.is_session(day),
                         "day_uncertain": day in cal.uncertain, "assumed_publication_cairo": _cairo(published)},
            "session_activity": {"instruments_with_fresh_activity": counts["ADVANCED_TO_DAY"], "instruments_compared": compared},
            "not_counted_as_fresh_activity": {c: counts[c] for c in CLASSES if c != "ADVANCED_TO_DAY" and counts[c]},
            "counts": {c: counts[c] for c in CLASSES},
            "source_set": {"before_rows": len(before["records"]), "after_rows": len(after["records"]),
                           "absent_before": counts["ABSENT_BEFORE"], "absent_after": counts["ABSENT_AFTER"], "completeness": SOURCE_SET},
            "caveats": CAVEATS, "before": _header(before), "after": _header(after), "instruments": instruments}


def public_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Counts, page hashes, label pairs, ISINs by class and changed-field counts: no prices, volumes or per-row values."""
    out = {k: v for k, v in result.items() if k != "instruments"}
    by_class: dict[str, list[str]] = {}
    fields: dict[str, Counter] = {}
    for i in result["instruments"]:
        by_class.setdefault(i["class"], []).append(i["isin"])
        fields.setdefault(i["class"], Counter()).update(i["changed_fields"])
    out["isins_by_class"] = {c: sorted(by_class[c]) for c in CLASSES if c in by_class}
    out["changed_field_counts_by_class"] = {c: {f: fields[c][f] for f in SESSION_FIELDS if fields[c][f]} for c in CLASSES if c in fields}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--collector-root", required=True, help="the collector's state directory (egx_collection_v1/data); read only")
    ap.add_argument("--before", required=True, help="earlier snapshot capture folder name")
    ap.add_argument("--after", required=True, help="later snapshot capture folder name")
    ap.add_argument("--day", required=True, help="the Cairo day in question, YYYY-MM-DD")
    ap.add_argument("--out-json", required=True, help="full result incl. per-instrument values (keep it out of git)")
    ap.add_argument("--out-summary-json", help="counts, hashes and identifiers only")
    a = ap.parse_args(argv)
    root = Path(a.collector_root)
    before = load_snapshot(root, root / "captures" / a.before)
    after = load_snapshot(root, root / "captures" / a.after)
    res = compare(before, after, date.fromisoformat(a.day), EgxCalendar.load())
    Path(a.out_json).write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    if a.out_summary_json:
        Path(a.out_summary_json).write_text(json.dumps(public_summary(res), indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    act = res["session_activity"]
    print(f"{a.day}: {res['verdict']} ({res['status']}); fresh activity {act['instruments_with_fresh_activity']} of "
          f"{act['instruments_compared']} compared; not counted {res['not_counted_as_fresh_activity']}; csv mismatches before/after "
          f"{res['before']['csv_mismatch_count']}/{res['after']['csv_mismatch_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
