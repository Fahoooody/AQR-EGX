"""Session evidence for one Cairo day from two EGX market-watch snapshots of the owner's collector (read-only).

Usage:  uv run python scripts/research/snapshot_session_evidence.py --collector-root <egx_collection_v1/data> --before <capture>
            --after <capture> --day YYYY-MM-DD --out-json <full json> [--out-summary-json <counts and identifiers only>]

Question: did the public market-watch route move to a new session on ``--day`` between an earlier snapshot (e.g. the 06:53
Cairo probe) and a later one taken after the assumed publication time (the lab calendar's 14:30 close + 60 min)?

* Values are read from the collector's raw pages, each re-hashed against the sha256 its request recorded; a page that does not
  match is not used and the snapshot is marked incomplete. The collector's rows.csv is only cross-checked against the raw pages
  (both directions). An incomplete snapshot, or a later snapshot taken before the assumed publication time, gives no verdict.
* Per instrument (by ISIN): UNCHANGED (every session field equal); ADVANCED_TO_DAY (the later writeTime falls on ``--day``,
  the earlier one before it, the later previous close equals the earlier close, and it traded); ADVANCED_TO_DAY_NO_TRADES
  (the same without trades); ADVANCED_CHAIN_BREAK (written on the day, but the previous close does not chain to the earlier
  close); CHANGED_NOT_TO_DAY; ALREADY_AT_DAY_BEFORE (the earlier snapshot was already written on the day); MISSING_BEFORE or
  MISSING_AFTER.
* Verdict: SESSION_OBSERVED when every instrument in both snapshots advanced to the day with a chained previous close (at least
  one traded) and none is missing; NO_NEW_SESSION_OBSERVED when every instrument is unchanged (the feed was not refreshed, or no
  session took place: this does not say which); MIXED otherwise; NOT_APPLICABLE when the inputs cannot answer the question.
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

SCHEMA = "egxlab-session-evidence/1"
SESSION_FIELDS = ("lastTradeDate", "writeTime", "lastPrice", "closePrice", "openPrice", "prevClose", "high", "low", "volume", "value", "trades")
CSV_FIELDS = ("reuters", "currShort") + SESSION_FIELDS
CLASSES = ("ADVANCED_TO_DAY", "ADVANCED_TO_DAY_NO_TRADES", "ADVANCED_CHAIN_BREAK", "UNCHANGED", "CHANGED_NOT_TO_DAY",
           "ALREADY_AT_DAY_BEFORE", "MISSING_BEFORE", "MISSING_AFTER")
ADVANCED = ("ADVANCED_TO_DAY", "ADVANCED_TO_DAY_NO_TRADES")
SOURCE_REASONS = ["writeTime carries no stated timezone; its date is read as the Cairo date",
                  "one public website route (market-watch), not an exchange notice",
                  "not yet corroborated by EGX history bars for the day"]
CAVEATS = ["an unchanged later snapshot means the feed was not refreshed or no session took place; it does not establish which",
           "source date labels (lastTradeDate) are reported as given and never shifted",
           "values are read from hash-verified raw pages; the collector's rows.csv is only cross-checked",
           "evidence for the owner's calendar review only: no calendar, staging, admission or recommendation is changed"]


def _dec(x: Any) -> Decimal | None:
    if x in (None, "") or isinstance(x, bool):
        return None
    try:
        v = Decimal(str(x))
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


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


def classify(b: dict[str, Any] | None, a: dict[str, Any] | None, day: date) -> str:
    if b is None:
        return "MISSING_BEFORE"
    if a is None:
        return "MISSING_AFTER"
    if all(_same(b.get(f), a.get(f)) for f in SESSION_FIELDS):
        return "UNCHANGED"
    wb, wa = _write_date(b.get("writeTime")), _write_date(a.get("writeTime"))
    if wb is not None and wb >= day:
        return "ALREADY_AT_DAY_BEFORE"
    if wa != day:
        return "CHANGED_NOT_TO_DAY"
    if not _same(a.get("prevClose"), b.get("closePrice")):
        return "ADVANCED_CHAIN_BREAK"
    trades = _dec(a.get("trades"))
    return "ADVANCED_TO_DAY" if trades is not None and trades > 0 else "ADVANCED_TO_DAY_NO_TRADES"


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
        instruments.append({"isin": isin, "reuters": (a or b or {}).get("reuters"), "class": classify(b, a, day),
                            **{k: {f: v.get(f) for f in ("lastTradeDate", "writeTime", "prevClose", "closePrice", "trades", "volume")}
                               for k, v in view.items()}})
    counts = Counter(i["class"] for i in instruments)
    common = sum(1 for i in instruments if not i["class"].startswith("MISSING"))
    if why_na:
        verdict = "NOT_APPLICABLE"
    elif common and counts["UNCHANGED"] == common and common == len(instruments):
        verdict = "NO_NEW_SESSION_OBSERVED"
    elif counts["ADVANCED_TO_DAY"] > 0 and sum(counts[c] for c in ADVANCED) == len(instruments):
        verdict = "SESSION_OBSERVED"
    else:
        verdict = "MIXED"
    return {"schema": SCHEMA, "day": day.isoformat(), "verdict": verdict, "status": "PROVISIONAL",
            "provisional_because": cal.provisional_reasons(day, day) + SOURCE_REASONS, "why_not_applicable": why_na,
            "calendar": {"verification": cal.verification, "day_counted_as_session": cal.is_session(day),
                         "day_uncertain": day in cal.uncertain, "assumed_publication_cairo": _cairo(published)},
            "counts": {c: counts[c] for c in CLASSES}, "instruments_compared": common, "caveats": CAVEATS,
            "before": _header(before), "after": _header(after), "instruments": instruments}


def public_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Counts, page hashes, label pairs and ISINs by class: no prices, volumes or per-row values (vendor data stays local)."""
    out = {k: v for k, v in result.items() if k != "instruments"}
    by_class: dict[str, list[str]] = {}
    for i in result["instruments"]:
        by_class.setdefault(i["class"], []).append(i["isin"])
    out["isins_by_class"] = {c: sorted(by_class[c]) for c in CLASSES if c in by_class}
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
    nonzero = {c: n for c, n in res["counts"].items() if n}
    print(f"{a.day}: {res['verdict']} ({res['status']}); {nonzero}; csv mismatches before/after "
          f"{res['before']['csv_mismatch_count']}/{res['after']['csv_mismatch_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
