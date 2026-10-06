"""Adapter: the owner's local research collector (``egx_collection_v1``) -> source staging (RESEARCH_ONLY).

The collector (separate package, own Windows task) acquires and preserves evidence; this module only READS its state
directory and stages each capture through the existing staging API (``put_series`` / ``put_issue``). It never writes to
the collector's folders, never merges sources and never fills missing fields.

Per capture (``captures/<capture_id>/{provenance.json, quality.json, rows.csv, events.json}``):

* EGX ``price-volume-points`` history  -> one ``EGX_PUBLIC_BETA`` series (close + volume only; OHLC stays missing).
* Yahoo chart history                  -> one ``YAHOO_CHART`` series (OHLC, close, adj_close kept as reported).
* EGX market-watch snapshot            -> one ``EGX_PUBLIC_BETA_QUOTE`` single-bar series per row, labelled exactly as the
  source labelled it (``lastTradeDate``); the session it describes is analysed, never shifted.

Raw bytes are re-hashed from the collector's content-addressed store (``raw/<aa>/<sha256>.bin``); a capture whose raw
file is missing or does not match is staged with ``raw_verified`` False (admission then blocks it). Provenance (capture
and attempt ids, URL, fetch time, HTTP date, mapping hash, parser/quality status and flags) is kept in the series
payload. Re-running is idempotent: a series is identified by (source, symbol, basis, raw sha256, price field), and an
interrupted import resumes by re-running.

Issues raised here are scoped to the series they concern (``evidence["series_ids"]``), so a quarantined Yahoo capture or a
quote's unresolved date label does not block a clean EGX history series of the same ISIN. ISIN-wide problems stay
ISIN-wide.

The three Kaggle archives the collector normalised are byte-identical to the ones ``staging import-pilot`` already stages
(sha256 checked in ``archive_overlap``), so their derived views are not staged a second time.
"""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator

from egxlab.config import ROOT
from egxlab.db.store import Store
from egxlab.staging.core import EgxCalendar, StagedBar, StagedIssue, StagedSeries, put_issue, put_series
from egxlab.staging.pilot import SRC_HISTORY, SRC_QUOTE, SRC_YAHOO, _ccy, _put_bar, _Rejects, ohlc_violation

ADAPTER_VERSION = "collection-adapter/1"
BASIS_PATH = ROOT / "config" / "basis_determinations.json"
ROW_STATES_STAGED = {"PARSED_RESEARCH_ONLY", "QUARANTINED"}
EVENT_SIGMAS = 3.0                          # an event is testable only if |ln ratio| exceeds 3 x the series' robust daily sigma


# --------------------------------------------------------------------------- reading the collector's state (read-only)
@dataclass
class Capture:
    path: Path
    provenance: dict[str, Any]
    quality: dict[str, Any] | None
    rows: list[dict[str, str]]
    events: list[dict[str, Any]]

    @property
    def source(self) -> str:
        return str(self.provenance.get("source", ""))

    @property
    def kind(self) -> str:
        return str(self.provenance.get("kind", ""))


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def iter_captures(root: Path) -> Iterator[Capture]:
    """Every capture folder with a provenance record, in folder (time) order. Missing optional files read as empty."""
    for d in sorted((Path(root) / "captures").iterdir()):
        p = d / "provenance.json"
        if not d.is_dir() or not p.exists():
            continue
        rows: list[dict[str, str]] = []
        if (d / "rows.csv").exists():
            with (d / "rows.csv").open(encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
        yield Capture(d, _json(p), _json(d / "quality.json") if (d / "quality.json").exists() else None, rows,
                      _json(d / "events.json") if (d / "events.json").exists() else [])


def raw_path(root: Path, sha: str) -> Path:
    """The collector's content-addressed raw file for ``sha`` (independent of the absolute path it recorded)."""
    return Path(root) / "raw" / sha[:2] / f"{sha}.bin"


def verify_raw(root: Path, sha: str | None) -> tuple[bool, str]:
    if not sha:
        return False, "NO_RAW_SHA"
    p = raw_path(root, sha)
    if not p.exists():
        return False, "RAW_MISSING"
    ok = hashlib.sha256(p.read_bytes()).hexdigest() == sha
    return ok, ("MATCH" if ok else "MISMATCH")


def archive_overlap(root: Path, pilot_dir: Path | None) -> list[dict[str, Any]]:
    """Each collector archive folder vs the pilot's Kaggle zips: same sha256 -> already staged by import-pilot."""
    pilot_hashes: dict[str, str] = {}
    if pilot_dir and Path(pilot_dir).exists():
        for z in Path(pilot_dir).rglob("*.zip"):
            pilot_hashes[hashlib.sha256(z.read_bytes()).hexdigest()] = z.name
    out = []
    adir = Path(root) / "archives"
    for d in sorted(adir.glob("*")) if adir.exists() else []:
        prefix = d.name.rsplit("_", 1)[-1]
        match = next((n for h, n in pilot_hashes.items() if h.startswith(prefix)), None)
        out.append({"archive": d.name, "sha256_prefix": prefix, "same_as_pilot_zip": match})
    return out


# --------------------------------------------------------------------------- basis determinations
def load_basis(path: Path | None = None) -> dict[str, dict[str, Any]]:
    doc = _json(path or BASIS_PATH)
    return {d["source"]: {**d, "version": doc.get("version")} for d in doc.get("determinations", [])}


def _dec(x: Any) -> Decimal | None:
    if x in (None, ""):
        return None
    try:
        v = Decimal(str(x))
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _robust_sigma(closes: list[float]) -> float | None:
    """1.4826 x median absolute daily log return: a daily-move scale that a few event days cannot inflate."""
    import math
    import statistics
    r = [abs(math.log(b / a)) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
    return 1.4826 * statistics.median(r) if len(r) >= 20 else None


def event_drop_tests(bars: list[StagedBar], events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For each provider-reported split/bonus inside the series window, compare the close-to-close log move from the last bar
    before the ex-date to the first bar on/after it with ln(event ratio):

    * INCONCLUSIVE when |ln ratio| <= EVENT_SIGMAS x the series' robust daily sigma (an ordinary day could look the same);
    * DROP_SEEN when the observed move is closer to ln(ratio) than to 0 (as-traded prices);
    * NO_DROP otherwise (adjusted prices, or a provider event that did not happen).
    """
    import math
    by_day = {b.session: b for b in bars}
    days = sorted(by_day)
    sigma = _robust_sigma([float(by_day[d].close) for d in days if _dec(by_day[d].close)])
    out = []
    for e in events:
        if "DIV" in str(e.get("event_kind") or e.get("type") or e.get("event_type") or "").upper():
            continue
        num, den = _dec(e.get("numerator")), _dec(e.get("denominator"))
        try:
            ex = date.fromisoformat(str(e.get("date"))[:10])
        except ValueError:
            continue
        if not num or not den or not days or ex <= days[0] or ex > days[-1]:
            continue
        ratio = num / den
        prev = [d for d in days if d < ex]
        on = next((d for d in days if d >= ex), None)
        c0 = _dec(by_day[prev[-1]].close)
        c1 = _dec(by_day[on].close) if on else None
        if not c0 or not c1:
            continue
        seen = c0 / c1
        lr, lo = math.log(float(ratio)), math.log(float(seen))
        if sigma is None or abs(lr) <= EVENT_SIGMAS * sigma:
            result = "INCONCLUSIVE"
        else:
            result = "DROP_SEEN" if abs(lo - lr) < abs(lo) else "NO_DROP"
        out.append({"ex_date": ex.isoformat(), "first_bar_on_or_after": on.isoformat() if on else None, "event_ratio": str(ratio),
                    "close_before": str(c0), "close_on": str(c1), "observed_ratio": str(seen.quantize(Decimal("0.0001"))),
                    "ln_event": round(lr, 4), "ln_observed": round(lo, 4), "daily_sigma": None if sigma is None else round(sigma, 4),
                    "result": result})
    return out


def basis_from_tests(det: dict[str, Any], tests: list[dict[str, Any]]) -> tuple[str, str]:
    """(price_basis, basis_status) for one series under the route determination ``det``. RAW only when the series' own data
    passes at least one discriminating event test and fails none; otherwise UNKNOWN with the reason."""
    if not det or det.get("status") != "EMPIRICAL" or det.get("basis") != "RAW":
        return "UNKNOWN", "NO_DETERMINATION"
    results = {t["result"] for t in tests}
    if "NO_DROP" in results:
        return "UNKNOWN", "CONTRADICTED"
    if "DROP_SEEN" in results:
        return "RAW", "TESTED_RAW"
    return "UNKNOWN", "ROUTE_INFERRED_RAW"          # route determination applies, but this series has no discriminating event


# --------------------------------------------------------------------------- staging one capture
@dataclass
class _Out:
    series: list[StagedSeries] = field(default_factory=list)
    issues: list[StagedIssue] = field(default_factory=list)


def _provenance(c: Capture, root: Path, raw_status: str) -> dict[str, Any]:
    p, q = c.provenance, c.quality or {}
    return {"adapter": ADAPTER_VERSION, "collector_root": str(root), "capture_id": c.path.name, "attempt_id": p.get("call_id"),
            "source_url": p.get("final_url") or p.get("url"), "fetched_at_utc": p.get("fetched_at_utc"), "http_date": p.get("http_date"),
            "http_status": p.get("http_status"), "origin": p.get("origin"), "mapping_sha256": p.get("mapping_sha256"),
            "mapping_observed_at_utc": p.get("mapping_observed_at_utc"), "universe_status": p.get("universe_status"),
            "raw_sha256": p.get("raw_sha256"), "raw_file": f"raw/{(p.get('raw_sha256') or '')[:2]}/{p.get('raw_sha256')}.bin",
            "raw_status": raw_status, "parser_quality_status": q.get("status") or p.get("parser_quality_status"),
            "quality_flags": q.get("flags", []), "quality_errors": q.get("errors", []), "admission": "RESEARCH_ONLY"}


def _fetched_day(ts: Any) -> date | None:
    """The Cairo calendar day of an acquisition timestamp (UTC ISO). A source label later than this day is impossible."""
    try:
        from egxlab.staging.core import CAIRO
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(CAIRO).date()
    except (TypeError, ValueError):
        return None


def _history(c: Capture, root: Path, basis: dict[str, dict[str, Any]], rej: _Rejects,
             other_events: list[dict[str, Any]] | None = None) -> _Out:
    out = _Out()
    p = c.provenance
    src = SRC_HISTORY if c.source == "egx" else SRC_YAHOO
    isin, symbol = p.get("isin"), p.get("symbol") or p.get("isin")
    ok, raw_status = verify_raw(root, p.get("raw_sha256"))
    fetched = _fetched_day(p.get("fetched_at_utc"))
    bars: dict[date, StagedBar] = {}
    quarantined = 0
    ident_bad: list[str] = []
    ccys: set[str | None] = set()
    for r in c.rows:
        where = f"{c.path.name}#{r.get('source_record_index')}"
        if r.get("isin") != isin or (r.get("source_isin") and r.get("source_isin") != isin):
            ident_bad.append(where)
            rej.add("row_identity_mismatch", where)
            continue
        if r.get("record_status") not in ROW_STATES_STAGED:
            rej.add(f"row_state:{r.get('record_status')}", where)
            continue
        try:
            d = date.fromisoformat((r.get("date") or "")[:10])
        except ValueError:
            rej.add("bad_date", where)
            continue
        if fetched is not None and d > fetched:
            rej.add("date_after_fetch", where)                       # a label after acquisition is future information
            continue
        close = _dec(r.get("close"))
        if close is None or close <= 0:
            rej.add("missing_or_nonpositive_close", where)          # never substituted
            continue
        ccys.add(r.get("currency") or None)
        flags = json.loads(r.get("quality_flags") or "[]")
        if r.get("record_status") == "QUARANTINED":
            quarantined += 1
            flags = sorted(set(flags) | {"QUARANTINED_BY_COLLECTOR"})
        b = StagedBar(d, str(close), r.get("volume") or None, r.get("open") or None, r.get("high") or None, r.get("low") or None,
                      adj_close=r.get("adj_close") or None, source_date_label=f"date={r.get('date')};source_timestamp={r.get('source_timestamp')}",
                      flags=flags)
        _put_bar(bars, b, rej, where)
    if not bars:
        rej.add("capture:no_usable_rows", c.path.name)
        return out
    det = basis.get(src, {})
    ordered = sorted(bars.values(), key=lambda b: b.session)
    # EGX captures carry no events: test their closes against the provider events another source reported for the ISIN
    tested = c.events or (other_events or [])
    tests = event_drop_tests(ordered, tested)
    s_basis, basis_status = basis_from_tests(det, tests) if src == SRC_HISTORY else ("UNKNOWN", det.get("status") or "NO_DETERMINATION")
    ccy = next(iter(ccys)) if len(ccys) == 1 else None
    s = StagedSeries(src, symbol, isin, ccy, s_basis, p.get("raw_sha256") or "", p.get("fetched_at_utc"),
                     ordered,
                     basis_evidence=(f"{basis_status} under {det.get('status')} determination {det.get('version')}: {det.get('meaning')}"
                                     if det else "no determination"),
                     price_field="close", source_url=p.get("final_url") or p.get("url"), raw_verified=ok,
                     notes=([f"{quarantined} of {len(bars)} rows quarantined by the collector"] if quarantined else [])
                     + (["close and volume only; open/high/low not provided by this route"] if src == SRC_HISTORY else []),
                     provider_actions=c.events, provenance=_provenance(c, root, raw_status))
    s.provenance["event_drop_tests"] = tests
    s.provenance["basis_status"] = basis_status
    s.provenance["basis_version"] = det.get("version")
    s.provenance["event_source"] = "own capture" if c.events else ("other source's provider events (unverified)" if tested else None)
    out.series.append(s)
    sid = [s.series_id]
    if not ok:
        out.issues.append(StagedIssue("RAW_HASH_MISMATCH" if raw_status == "MISMATCH" else "RAW_MISSING", "BLOCKING",
                                      f"collector raw file {raw_status} for {c.path.name}",
                                      {"series_ids": sid, "raw_status": raw_status, "raw_sha256": p.get("raw_sha256")}, isin))
    if len(ccys) > 1:
        out.issues.append(StagedIssue("CURRENCY_CONFLICT", "BLOCKING", f"rows of {c.path.name} carry several currencies",
                                      {"series_ids": sid, "currencies": sorted(str(x) for x in ccys)}, isin))
    if ident_bad:
        # the rows themselves were rejected; an isolated stray row (<= 1% of the capture) does not taint the rest of the series
        share = len(ident_bad) / max(len(c.rows), 1)
        out.issues.append(StagedIssue("IDENTITY", "WARNING" if share <= 0.01 else "BLOCKING",
                                      f"{len(ident_bad)} of {len(c.rows)} rows of {c.path.name} carry another ISIN than the capture's (rejected)",
                                      {"series_ids": sid, "examples": ident_bad[:5], "share": f"{share:.4f}"}, isin))
    if src == SRC_YAHOO:
        errors = json.dumps((c.quality or {}).get("errors") or []) + json.dumps((c.quality or {}).get("flags") or [])
        if quarantined or "instrument_type_mismatch" in errors:
            out.issues.append(StagedIssue("PROVIDER_INSTRUMENT_TYPE", "BLOCKING",
                                          "Yahoo labels this Cairo listing MUTUALFUND (as it does every .CA name captured); EGX lists it with "
                                          "symbol type C. Kept quarantined: no metadata exception has been approved",
                                          {"series_ids": sid, "capture": c.path.name}, isin))
        if det.get("status") == "INCONSISTENT":
            out.issues.append(StagedIssue("BASIS_INCONSISTENT", "BLOCKING", f"Yahoo close basis is inconsistent ({det.get('version')})",
                                          {"series_ids": sid, "determination": det.get("evidence", "")[:300]}, isin))
        meta_ccy = p.get("meta_currency")
        if meta_ccy and ccy and meta_ccy != ccy:
            out.issues.append(StagedIssue("CURRENCY_CONFLICT", "BLOCKING", f"Yahoo metadata currency {meta_ccy} differs from the mapped {ccy}",
                                          {"series_ids": sid, "yahoo": meta_ccy, "mapped": ccy}, isin))
    if src == SRC_HISTORY:
        if quarantined:
            out.issues.append(StagedIssue("COLLECTOR_QUARANTINE", "BLOCKING", f"{quarantined} rows of {c.path.name} were quarantined by the collector",
                                          {"series_ids": sid, "capture": c.path.name, "quality_errors": (c.quality or {}).get("errors", [])}, isin))
        for t in tests:
            if t["result"] == "NO_DROP":
                # the series contradicts the route's RAW determination (or the provider event is wrong): block until resolved
                out.issues.append(StagedIssue("BASIS_CONTRADICTED", "BLOCKING",
                                              f"provider-reported event on {t['ex_date']} (ratio {t['event_ratio']}) shows no matching drop in this close",
                                              {"series_ids": sid, **t}, isin, date.fromisoformat(t["ex_date"])))
    return out


def _yahoo_meta_currency(root: Path, c: Capture) -> str | None:
    sha = c.provenance.get("raw_sha256")
    p = raw_path(root, sha) if sha else None
    if not p or not p.exists():
        return None
    try:
        res = (json.loads(p.read_bytes()).get("chart") or {}).get("result") or []
        return (res[0].get("meta") or {}).get("currency") if res else None
    except (ValueError, AttributeError):
        return None


def label_finding(label: date, write_date: date | None, quote_close: Decimal, prev_close: Decimal | None, trades: Decimal | None,
                  history: dict[date, StagedBar], cal: EgxCalendar) -> dict[str, Any]:
    """Which session does a quote labelled ``label`` describe? Evidence only (the quote keeps its label). The quote is taken to
    describe the next session only when ALL hold: the history has a bar at the label and its close equals the quote's
    prevClose; the quote traded; its write date is exactly the next calendar session after the label (no session skipped,
    none missing); and, if the history already has that next session, its close equals the quote's close."""
    at_label = history.get(label)
    if at_label is None:
        return {"finding": "NO_HISTORY_AT_LABEL"}
    h = _dec(at_label.close)
    if h == quote_close:
        return {"finding": "QUOTE_EQUALS_HISTORY_AT_LABEL", "history_close_at_label": at_label.close}
    if prev_close is None or prev_close != h or not trades or write_date is None or write_date <= label:
        return {"finding": "UNEXPLAINED", "history_close_at_label": at_label.close}
    nxt = cal.next_session(label)
    if write_date != nxt:
        return {"finding": "UNEXPLAINED", "history_close_at_label": at_label.close, "why": f"write date {write_date} is not the next session {nxt}"}
    later = history.get(nxt)
    if later is not None and _dec(later.close) != quote_close:
        return {"finding": "UNEXPLAINED", "history_close_at_label": at_label.close,
                "why": f"history close {later.close} on {nxt} differs from the quote close {quote_close}"}
    return {"finding": "QUOTE_IS_SESSION_AFTER_LABEL", "history_close_at_label": at_label.close, "candidate_session": nxt.isoformat(),
            "history_at_candidate": "MATCHES" if later is not None else "NOT_YET_PUBLISHED",
            "candidate_session_provisional": cal.provisional_reasons(label, nxt)}


def _snapshot(c: Capture, root: Path, histories: dict[str, list[StagedBar]], rej: _Rejects) -> tuple[_Out, list[dict[str, Any]]]:
    """Single-bar quote series as labelled, plus per-instrument evidence about which session each quote describes."""
    out, evidence = _Out(), []
    cal = EgxCalendar.load()
    raw_ok: dict[str, tuple[bool, str]] = {}
    for r in c.rows:
        sha = r.get("raw_sha256") or ""
        if sha not in raw_ok:
            raw_ok[sha] = verify_raw(root, sha)
        ccy = _ccy(r.get("currShort"))
        label = (r.get("source_last_trade_date") or r.get("lastTradeDate") or "")[:10]
        try:
            d = date.fromisoformat(label)
        except ValueError:
            rej.add("quote:bad_lastTradeDate", r.get("isin", ""))
            continue
        close = _dec(r.get("closePrice"))
        if ccy is None or close is None:
            rej.add("quote:currency_or_close_missing", r.get("isin", ""))
            continue
        wt = r.get("source_write_time") or r.get("writeTime") or ""
        bar = StagedBar(d, str(close), r.get("volume") or None, r.get("openPrice") or None, r.get("high") or None, r.get("low") or None,
                        value_traded=r.get("value") or None, source_date_label=f"lastTradeDate={r.get('lastTradeDate')};writeTime={wt}",
                        flags=["OPEN_SEMANTICS_UNVERIFIED"])
        if ohlc_violation(bar):
            bar.flags.append("OHLC_RANGE")
        s = StagedSeries(SRC_QUOTE, r.get("reuters") or r["isin"], r["isin"], ccy, "UNKNOWN", sha, r.get("fetched_at_utc"), [bar],
                         basis_evidence="current quote; basis not stated", price_field="closePrice", source_url=r.get("source_url"),
                         raw_verified=raw_ok[sha][0], notes=["current market-watch snapshot, not a historical bar", "lastPrice is not used as a close"],
                         provenance={**_provenance(c, root, raw_ok[sha][1]), "raw_sha256": sha,
                                     "raw_file": f"raw/{sha[:2]}/{sha}.bin", "snapshot_day": c.provenance.get("day_key")})
        out.series.append(s)
        # Which session does this quote describe? Evidence only; the bar keeps the source's own label.
        ev: dict[str, Any] = {"isin": r["isin"], "label": label, "writeTime": wt, "prevClose": r.get("prevClose"), "closePrice": r.get("closePrice"),
                              "trades": r.get("trades"), "volume": r.get("volume"), "currency": ccy}
        hb = {b.session: b for b in histories.get(r["isin"], [])}
        try:
            wdate: date | None = datetime.strptime(wt[:12], "%Y%m%d%H%M").date()     # writeTime has no stated timezone
        except ValueError:
            wdate = None
        ev.update(label_finding(d, wdate, close, _dec(r.get("prevClose")), _dec(r.get("trades")), hb, cal))
        at_label = hb.get(d)
        evidence.append(ev)
        out.issues.append(StagedIssue("SESSION_LABEL_UNVERIFIED", "BLOCKING",
                                      f"quote labelled {label} written {wt}: {ev['finding']}; the label is kept as the source gave it",
                                      {"series_ids": [s.series_id], **ev}, r["isin"], d))
        if ev["finding"] == "UNEXPLAINED":
            out.issues.append(StagedIssue("DATE_CONFLICT", "BLOCKING",
                                          f"quote close {close} labelled {label} differs from the history close {at_label.close if at_label else '-'} "
                                          f"and its prevClose {r.get('prevClose')} does not explain it", {"evidence": ev}, r["isin"], d))
    return out, evidence


def import_collection(store: Store, root: Path, *, pilot_dir: Path | None = None, basis_path: Path | None = None) -> dict[str, Any]:
    """Stage every capture of the collector's state directory ``root`` (its ``data`` folder). Idempotent; read-only on ``root``."""
    root = Path(root)
    basis = load_basis(basis_path)
    rej = _Rejects()
    caps = list(iter_captures(root))
    counts = {"inserted": 0, "existing": 0, "issues": 0}
    by_kind: dict[str, int] = {}
    histories: dict[str, list[StagedBar]] = {}
    empty: list[dict[str, Any]] = []
    staged: list[dict[str, Any]] = []

    def stage(o: _Out) -> None:
        for s in o.series:
            counts["inserted" if put_series(store, s) else "existing"] += 1
        for i in o.issues:
            counts["issues"] += put_issue(store, i)

    events_by_isin: dict[str, list[dict[str, Any]]] = {}
    for c in caps:
        if c.events and c.provenance.get("isin"):
            events_by_isin.setdefault(c.provenance["isin"], c.events)
    for c in caps:                                     # histories first: the snapshot analysis compares against them
        if c.kind == "snapshot":
            continue
        key = f"{c.source}:{c.kind}"
        by_kind[key] = by_kind.get(key, 0) + 1
        if not c.rows:
            empty.append({"capture": c.path.name, "source": c.source, "symbol": c.provenance.get("symbol"),
                          "http_status": c.provenance.get("http_status"), "state": (c.quality or {}).get("status")})
            continue
        if c.source == "yahoo":
            c.provenance["meta_currency"] = _yahoo_meta_currency(root, c)
        o = _history(c, root, basis, rej, events_by_isin.get(c.provenance.get("isin") or ""))
        for s in o.series:
            if s.source == SRC_HISTORY:
                prev = histories.get(s.isin or "")
                if prev is None or s.bars[-1].session >= prev[-1].session:
                    histories[s.isin or ""] = s.bars
            staged.append({"capture": c.path.name, "source": s.source, "symbol": s.source_symbol, "isin": s.isin, "currency": s.currency,
                           "rows": len(s.bars), "first": s.bars[0].session.isoformat(), "last": s.bars[-1].session.isoformat(),
                           "basis": s.price_basis, "raw_verified": s.raw_verified, "series_id": s.series_id,
                           "event_drop_tests": s.provenance.get("event_drop_tests", [])})
        stage(o)
    label_evidence: list[dict[str, Any]] = []
    for c in caps:
        if c.kind != "snapshot":
            continue
        by_kind["egx:snapshot"] = by_kind.get("egx:snapshot", 0) + 1
        o, ev = _snapshot(c, root, histories, rej)
        label_evidence.append({"capture": c.path.name, "fetched_at_utc": c.provenance.get("fetched_at_utc"), "rows": len(c.rows), "instruments": ev})
        stage(o)
    findings: dict[str, int] = {}
    for le in label_evidence:
        for e in le["instruments"]:
            findings[e["finding"]] = findings.get(e["finding"], 0) + 1
    return {"adapter": ADAPTER_VERSION, "collector_root": str(root), "captures": len(caps), "captures_by_kind": by_kind,
            "series_inserted": counts["inserted"], "series_already_present": counts["existing"], "issues_added": counts["issues"],
            "empty_captures": empty, "history_series": staged, "rejects": rej.as_dict(), "snapshot_label_findings": findings,
            "snapshot_label_evidence": label_evidence, "archive_overlap": archive_overlap(root, pilot_dir),
            "basis_version": next(iter(basis.values()), {}).get("version")}


__all__ = ["ADAPTER_VERSION", "Capture", "archive_overlap", "event_drop_tests", "import_collection", "iter_captures", "load_basis",
           "raw_path", "verify_raw"]
