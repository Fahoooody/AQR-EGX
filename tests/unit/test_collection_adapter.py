"""Collector -> staging adapter (egxlab.staging.collection), the usage matrix and the research profile, on SYNTHETIC captures
in the collector's own format, with raw payloads in the providers' own formats (EGX price-volume-points `data[]`, Yahoo chart
`timestamp`/`indicators`/`events`), so the app's independent re-parse can reconcile them. No vendor data in the repository.

Covers: idempotent and interrupted imports; raw-hash and parse reconciliation (a CSV edited while its raw bytes stay intact);
identity, currency and instrument conflicts and their scoping; quote/history disagreement; stale observations; corporate-
action timing (fit, contradiction, oversized moves, gaps, overlaps); collector quarantine; revised determinations (new
current derivative, previous kept); censored statistics. Counterexamples 1-5 of the external review of 1458296
(the owner's collector_review_20261006 folder) are tests here, as are the counterexamples of the
review of af99da3 (collector_review_af99da3): two-way raw reconciliation (deleted rows, invented OHLC, erased or altered
volume), capture-level quarantine and contradictory quality, quality and calendar revisions in the derivative identity, and
dated, gap-aware profile periods. The review of 41f5784 (collector_review_41f5784/calendar_edge.py) adds profile returns with an
off-calendar or uncertain endpoint and a calendar status derived for the period.

T-021: every default test stays in ``tmp_path``. The import-idempotency and reconciliation rule that used to run only on the
owner's real collector state (two imports of hundreds of captures, 730 s) runs by default on a small synthetic state shaped like
it, and as a ``live_data`` check (``--live-data``, read only) on the real one: ``LIVE_COLLECTOR_ROOT`` is the one external path
this module declares.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import statistics
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest

from egxlab.config import ROOT
from egxlab.db.store import Store
from egxlab.staging import collection as CL
from egxlab.staging import core as SC
from egxlab.staging import matrix as MX

ISIN_A, ISIN_U, ISIN_B, ISIN_C, ISIN_Q = "EGS00000A011", "EGS00000U011", "EGS00000B011", "EGS00000C011", "EGS00000Q011"
FETCHED = "2026-10-06T03:52:58+00:00"
NOW = datetime(2026, 10, 6, 13, tzinfo=timezone.utc)
HIST_COLS = ["isin", "symbol", "currency", "date", "source_timestamp", "open", "high", "low", "close", "adj_close", "volume", "price_basis",
             "adjusted_price_basis", "record_status", "quality_flags", "admission", "source_record_index", "source_isin", "source_name",
             "timestamp_semantics", "source", "capture_id", "attempt_id", "source_url", "raw_sha256", "fetched_at_utc"]
SNAP_COLS = ["isin", "reuters", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice", "openPrice", "prevClose", "high", "low",
             "volume", "value", "trades", "source_last_trade_date", "source_write_time", "raw_sha256", "fetched_at_utc", "source_url"]


def sessions(start: date, end: date) -> list[str]:
    return [(start + timedelta(n)).isoformat() for n in range((end - start).days + 1) if (start + timedelta(n)).weekday() not in (4, 5)]


# Sun-Thu sessions 2026-07-26 .. 2026-09-14 (no listed holidays in between); a 2:1 bonus goes ex on 2026-09-08
SESSIONS = sessions(date(2026, 7, 26), date(2026, 9, 14))
PRE = ["10", "10.2", "10.1", "10.3", "10.4"]
CLOSES = [PRE[i % 5] for i, d in enumerate(SESSIONS) if d < "2026-09-08"] + ["5.3", "5.25", "5.4", "5.5", "5.45"]
FLAT = [PRE[i % 5] for i in range(len(SESSIONS))]                 # no drop at the 2:1 event: contradicts as-traded prices


def _raw(root: Path, payload: bytes) -> str:
    sha = hashlib.sha256(payload).hexdigest()
    p = CL.raw_path(root, sha)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)
    return sha


def _egx_payload(isin: str, closes: list[tuple[str, str]]) -> bytes:
    return json.dumps({"data": [{"isinCode": isin, "name": "Synthetic", "tradeDate": f"{d}T00:00:00", "closePrice": float(c), "tradeVolume": 1000}
                                for d, c in closes], "success": True, "totalCount": len(closes)}).encode()


def _yahoo_payload(closes: list[tuple[str, str]], splits: list[tuple[str, int, int]], currency: str = "EGP") -> bytes:
    from egxlab.staging.core import CAIRO

    def ts(d: str) -> int:
        return int(datetime.combine(date.fromisoformat(d), time(10), CAIRO).timestamp())
    px = [float(c) for _, c in closes]
    return json.dumps({"chart": {"result": [{"meta": {"currency": currency, "instrumentType": "MUTUALFUND"},
                                             "timestamp": [ts(d) for d, _ in closes],
                                             "indicators": {"quote": [{"open": px, "high": px, "low": px, "close": px, "volume": [1000] * len(closes)}],
                                                            "adjclose": [{"adjclose": px}]},
                                             "events": {"splits": {str(ts(d)): {"date": ts(d), "numerator": n, "denominator": m}
                                                                   for d, n, m in splits}}}],
                                 "error": None}}).encode()


def _capture(root: Path, name: str, prov: dict, rows: list[dict], cols: list[str], quality: dict | None = None, events: list | None = None) -> Path:
    d = root / "captures" / name
    d.mkdir(parents=True)
    (d / "provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    if quality is not None:
        (d / "quality.json").write_text(json.dumps(quality), encoding="utf-8")
    (d / "events.json").write_text(json.dumps(events or []), encoding="utf-8")
    with (d / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return d


def _rows(isin: str, closes: list[tuple[str, str]], sha: str, ccy: str = "EGP", status: str = "PARSED_RESEARCH_ONLY") -> list[dict]:
    return [{"isin": isin, "symbol": "AAAA.CA", "currency": ccy, "date": d, "close": c, "volume": "1000", "record_status": status,
             "quality_flags": "[]", "source_record_index": i, "source_isin": isin, "raw_sha256": sha, "fetched_at_utc": FETCHED}
            for i, (d, c) in enumerate(closes)]


def _egx_capture(root: Path, name: str, isin: str, closes: list[tuple[str, str]], *, extra_rows: list[dict] | None = None,
                 status: str = "PARSED_RESEARCH_ONLY", quality: dict | None = None, ccy: str = "EGP", kind: str = "backfill") -> Path:
    sha = _raw(root, _egx_payload(isin, closes))
    rows = _rows(isin, closes, sha, ccy=ccy, status=status) + (extra_rows or [])
    return _capture(root, name, {"source": "egx", "kind": kind, "isin": isin, "symbol": "AAAA.CA", "raw_sha256": sha,
                                 "fetched_at_utc": FETCHED, "url": f"https://example.test/pvp?isin={isin}", "http_status": 200,
                                 "mapping_sha256": "m1"}, rows, HIST_COLS, quality if quality is not None else
                    {"status": "PARSED_RESEARCH_ONLY", "flags": ["close_volume_only"], "row_count": len(closes)})


def _yahoo_capture(root: Path, name: str, isin: str, closes: list[tuple[str, str]], splits: list[tuple[str, int, int]], currency="USD",
                   *, clean: bool = False, fetched: str = FETCHED) -> Path:
    """Default: the owner's real Yahoo state, quarantined as MUTUALFUND (instrument_type_mismatch). ``clean``: an unquarantined,
    recognised capture (the only kind that may supply corporate-action events for eligibility, event-source/1)."""
    sha = _raw(root, _yahoo_payload(closes, splits, currency))
    state = "PARSED_RESEARCH_ONLY" if clean else "QUARANTINED"
    rows = [{**r, "open": r["close"], "high": r["close"], "low": r["close"], "adj_close": r["close"], "fetched_at_utc": fetched}
            for r in _rows(isin, closes, sha, status=state)]
    events = [{"event_kind": "SPLIT", "date": d, "numerator": n, "denominator": m} for d, n, m in splits]
    quality = ({"status": state, "flags": [], "row_count": len(closes)} if clean
               else {"status": state, "errors": ["instrument_type_mismatch"]})
    return _capture(root, name, {"source": "yahoo", "kind": "backfill", "isin": isin, "symbol": "AAAA.CA", "raw_sha256": sha,
                                 "fetched_at_utc": fetched, "url": "https://example.test/chart/AAAA.CA", "http_status": 200}, rows, HIST_COLS,
                    quality, events)


@pytest.fixture
def collector(tmp_path) -> Path:
    """A: EGX history with a 2:1 bonus drop (event-consistent) + its quarantined Yahoo capture reporting that split; U: altered raw
    file (USD); B: 1 stray row in 151 (isolated); C: 1 stray row in 11; an empty capture; a snapshot with an explained and an
    unexplained quote."""
    root = tmp_path / "data"
    a = list(zip(SESSIONS, CLOSES))
    stray_after_fetch = {**_rows(ISIN_A, a[:1], "x")[0], "date": "2026-10-09", "source_record_index": 99}
    missing_close = {**_rows(ISIN_A, a[:1], "x")[0], "date": "2026-09-15", "close": "", "source_record_index": 98}
    _egx_capture(root, "20261006T0001Z_1", ISIN_A, a, extra_rows=[stray_after_fetch, missing_close])
    _yahoo_capture(root, "20261006T0002Z_2", ISIN_A, a[:-2], [("2026-09-08", 2, 1)])
    _capture(root, "20261006T0003Z_3", {"source": "egx", "kind": "backfill", "isin": ISIN_U, "symbol": "UUUU.CA", "fetched_at_utc": FETCHED,
                                        "http_status": 200}, [], HIST_COLS, {"status": "QUARANTINED"})
    u = _egx_capture(root, "20261006T0004Z_4", ISIN_U, a, ccy="USD")
    CL.raw_path(root, json.loads((u / "provenance.json").read_text())["raw_sha256"]).write_bytes(b"tampered")
    for isin, n, name in ((ISIN_B, 150, "20261006T0006Z_6"), (ISIN_C, 10, "20261006T0007Z_7")):
        closes = [(d, "20") for d in sessions(date(2026, 1, 4), date(2026, 9, 14))[:n]]
        stray = {**_rows(isin, closes[:1], "x")[0], "date": "2026-09-16", "isin": ISIN_U, "source_isin": ISIN_U, "source_record_index": 999}
        _egx_capture(root, name, isin, closes, extra_rows=[stray])
    ssha = _raw(root, b'{"data": {"data": []}}')
    snap = [{"isin": ISIN_A, "reuters": "AAAA.CA", "currShort": "L.E", "lastTradeDate": "2026-09-14T00:00:00", "writeTime": "202609151535",
             "closePrice": "5.6", "openPrice": "5.5", "prevClose": "5.45", "high": "5.7", "low": "5.4", "volume": "900", "trades": "50"},
            {"isin": ISIN_U, "reuters": "UUUU.CA", "currShort": "US$", "lastTradeDate": "2026-09-14T00:00:00", "writeTime": "202609151535",
             "closePrice": "9.9", "openPrice": "9.9", "prevClose": "9.0", "high": "9.9", "low": "9.9", "volume": "10", "trades": "1"}]
    for r in snap:
        r.update(source_last_trade_date=r["lastTradeDate"], source_write_time=r["writeTime"], raw_sha256=ssha, fetched_at_utc=FETCHED,
                 source_url="https://example.test/market-watch")
    _capture(root, "20261006T0005Z_5", {"source": "egx", "kind": "snapshot", "fetched_at_utc": FETCHED, "day_key": "2026-10-06"}, snap, SNAP_COLS,
             {"status": "PARSED_RESEARCH_ONLY"})
    return root


@pytest.fixture
def collector_with_events(collector) -> Path:
    """``collector`` plus a clean (unquarantined) Yahoo capture of A reporting the 2:1 split: the event source for eligibility
    (event-source/1). The fixture's own Yahoo capture of A stays quarantined, so it can no longer supply events."""
    _yahoo_capture(collector, "20261006T0002Z_2b", ISIN_A, list(zip(SESSIONS, CLOSES))[:-3], [("2026-09-08", 2, 1)], currency="EGP", clean=True)
    return collector


def _store(tmp_path, name: str = "home") -> Store:
    return Store.open(tmp_path / name / "lab.db")


def _row(rows: list[dict], isin: str, source: str = "EGX_PUBLIC_BETA", current: bool | None = True) -> dict:
    return next(r for r in rows if r["isin"] == isin and r["source"] == source and (current is None or r.get("current_derivative") == current))


def _matrix(s: Store) -> list[dict]:
    return MX.usage_matrix(s, now=NOW, calendar=SC.EgxCalendar.load())


# --------------------------------------------------------------------------- import, provenance, reconciliation
def test_import_stages_captures_with_provenance_and_rejects_bad_rows(tmp_path, collector_with_events):
    s = _store(tmp_path)
    out = CL.import_collection(s, collector_with_events)
    egx = [h for h in out["history_series"] if h["source"] == "EGX_PUBLIC_BETA" and h["isin"] == ISIN_A][0]
    assert egx["rows"] == len(SESSIONS) and egx["basis"] == "UNKNOWN" and egx["basis_status"] == "EVENT_CONSISTENT"
    assert egx["raw_verified"] is True and egx["parse_check"] == "MATCH" and egx["last"] == "2026-09-14"
    rej = out["rejects"]["by_reason"]
    assert rej["date_after_fetch"] == 1 and rej["missing_or_nonpositive_close"] == 1 and rej["row_identity_mismatch"] == 2
    assert out["empty_captures"][0]["capture"] == "20261006T0003Z_3"
    ser = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")
    pl = json.loads(ser["payload"])
    prov, der = pl["provenance"], pl["derivation"]
    assert prov["capture_id"] == "20261006T0001Z_1" and prov["fetched_at_utc"] == FETCHED and prov["mapping_sha256"] == "m1"
    assert prov["raw_status"] == "MATCH" and prov["parse_check"]["status"] == "MATCH"
    assert prov["event_source"] == "event-source/1 SELECTED: capture 20261006T0002Z_2b"          # was: another source's raw payload
    assert prov["event_selection"]["status"] == "SELECTED" and prov["basis_status"] == "EVENT_CONSISTENT"
    assert der["determination_version"] == CL.load_basis()["EGX_PUBLIC_BETA"]["version"] and der["reparse"] == CL.REPARSE_VERSION
    assert der["rows_csv_sha256"] and der["mapping_sha256"] == "m1" and der["events_sha256"]
    bars = SC.bars_of(s, ser["series_id"])
    assert all(b["open"] is None and b["high"] is None and b["low"] is None for b in bars)          # missing OHLC never filled
    assert bars[0]["source_date_label"].startswith("date=2026-07-26")


def test_csv_edited_while_raw_bytes_intact_is_a_parse_mismatch(tmp_path, collector):
    """Review counterexample 3: a matching raw hash alone must not imply a verified parse."""
    d = collector / "captures" / "20261006T0001Z_1"
    with (d / "rows.csv").open(encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        cols, rows = rd.fieldnames, list(rd)
    assert rows[0]["close"] == "10"
    rows[0]["close"] = "123.45"                                       # only the derived CSV changes
    with (d / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    s = _store(tmp_path)
    CL.import_collection(s, collector)
    ser = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")
    pl = json.loads(ser["payload"])
    assert pl["raw_verified"] is True                                 # the raw bytes are intact ...
    assert pl["provenance"]["parse_check"]["status"] == "MISMATCH"    # ... but the staged rows are not what they say
    assert "2026-07-26: close 123.45 vs raw 10.0" in pl["provenance"]["parse_check"]["examples"]
    (iss,) = [i for i in SC.issues(s, ISIN_A) if i["kind"] == "RAW_PARSE_MISMATCH"]
    assert iss["severity"] == "BLOCKING" and json.loads(iss["evidence"])["series_ids"] == [ser["series_id"]]
    r = _row(_matrix(s), ISIN_A)
    assert r["research_close_only"] == "NOT_SUITABLE" and "ISSUE:RAW_PARSE_MISMATCH" in r["reasons"]["research_close_only"]
    (dec,) = SC.admission_report(s, [ISIN_A], now=NOW, calendar=SC.EgxCalendar.load())
    assert any(x.startswith("PARSE_UNVERIFIED") or "RAW_PARSE_MISMATCH" in x for x in dec.reasons)


def test_reimport_is_idempotent_and_an_interrupted_import_resumes(tmp_path, collector, monkeypatch):
    s = _store(tmp_path)
    real = CL.put_series
    calls = {"n": 0}

    def flaky(store, series):
        calls["n"] += 1
        if calls["n"] == 3:
            raise RuntimeError("power cut")
        return real(store, series)
    monkeypatch.setattr(CL, "put_series", flaky)
    with pytest.raises(RuntimeError):
        CL.import_collection(s, collector)
    monkeypatch.setattr(CL, "put_series", real)
    first = CL.import_collection(s, collector)
    again = CL.import_collection(s, collector)
    total = s.conn.execute("SELECT COUNT(*) FROM staged_series").fetchone()[0]
    assert first["series_inserted"] + 2 == total and again["series_inserted"] == 0 and again["issues_added"] == 0
    assert again["series_already_present"] == total
    assert s.conn.execute("SELECT COUNT(*) FROM (SELECT series_id, session FROM staged_bars GROUP BY 1, 2 HAVING COUNT(*) > 1)").fetchone()[0] == 0
    sel = s.conn.execute("SELECT COUNT(*), COUNT(DISTINCT raw_key) FROM staged_series_selection").fetchone()
    assert sel[0] == sel[1]                                           # re-import adds no redundant selections


def test_raw_hash_mismatch_currency_and_instrument_conflicts_are_scoped_to_their_series(tmp_path, collector):
    s = _store(tmp_path)
    CL.import_collection(s, collector)
    u = next(r for r in SC.series_rows(s, ISIN_U) if r["source"] == "EGX_PUBLIC_BETA")
    assert json.loads(u["payload"])["raw_verified"] is False
    kinds = {i["kind"]: json.loads(i["evidence"]) for i in SC.issues(s, ISIN_A)}
    yahoo = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "YAHOO_CHART")
    egx = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")
    for k in ("PROVIDER_INSTRUMENT_TYPE", "BASIS_INCONSISTENT", "CURRENCY_CONFLICT"):
        assert kinds[k]["series_ids"] == [yahoo["series_id"]]
    assert kinds["CURRENCY_CONFLICT"]["yahoo"] == "USD" and kinds["CURRENCY_CONFLICT"]["mapped"] == "EGP"
    assert [i for i in SC.issues(s, ISIN_A) if i["severity"] == "BLOCKING" and SC.issue_applies(i, egx["series_id"])] == []
    (b,) = [i for i in SC.issues(s, ISIN_B) if i["kind"] == "IDENTITY"]
    (c,) = [i for i in SC.issues(s, ISIN_C) if i["kind"] == "IDENTITY"]
    assert b["severity"] == "WARNING" and json.loads(b["evidence"])["share"] == "0.0066"
    assert c["severity"] == "BLOCKING" and json.loads(c["evidence"])["share"] == "0.0909"


def test_quote_label_evidence_is_provisional_and_unexplained_disagreement_stays_isin_wide(tmp_path, collector):
    s = _store(tmp_path)
    out = CL.import_collection(s, collector)
    ev = {e["isin"]: e for e in out["snapshot_label_evidence"][0]["instruments"]}
    a = ev[ISIN_A]
    assert a["finding"] == "QUOTE_IS_SESSION_AFTER_LABEL" and a["candidate_session"] == "2026-09-15" and a["label"] == "2026-09-14"
    assert a["status"] == "PROVISIONAL" and any("calendar" in x for x in a["provisional_because"])   # unverified calendar
    q = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA_QUOTE")
    assert q["last_session"] == "2026-09-14"                                                          # label kept, not shifted
    assert ev[ISIN_U]["finding"] == "UNEXPLAINED"
    dc = [i for i in SC.issues(s, ISIN_U) if i["kind"] == "DATE_CONFLICT"]
    assert len(dc) == 1 and "series_ids" not in json.loads(dc[0]["evidence"])


# --------------------------------------------------------------------------- corporate-action evidence
def _bars(closes: list[str], days: list[str] | None = None) -> list:
    return [SC.StagedBar(date.fromisoformat(d), c) for d, c in zip(days or SESSIONS, closes)]


def test_event_test_fits_contradicts_or_is_inconclusive():
    (t,) = CL.event_drop_tests(_bars(CLOSES), [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1}])
    assert t["result"] == "DROP_SEEN" and t["z_as_traded"] < CL.EVENT_Z_FIT < t["z_continuous"] and "not validated" in t["method"]
    # noisy series: a 1.1 bonus is within ordinary moves -> both hypotheses fit -> INCONCLUSIVE
    noisy = [str(round(10 * (1.04 if i % 2 else 0.97) ** (i % 3), 3)) for i in range(len(SESSIONS))]
    (n,) = CL.event_drop_tests(_bars(noisy), [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 11, "denominator": 10}])
    assert n["result"] == "INCONCLUSIVE" and "both hypotheses fit" in n["reason"]
    # no drop at a 2:1 event -> contradicts as-traded prices
    (f,) = CL.event_drop_tests(_bars(FLAT), [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1}])
    assert f["result"] == "NO_DROP"
    det = CL.load_basis()["EGX_PUBLIC_BETA"]
    assert CL.basis_from_tests(det, [t]) == ("UNKNOWN", "EVENT_CONSISTENT")       # never RAW: event evidence only
    assert CL.basis_from_tests(det, [f]) == ("UNKNOWN", "CONTRADICTED") and CL.basis_from_tests(det, [n]) == ("UNKNOWN", "ROUTE_INFERRED")
    # dividends are never tested as splits, whichever provider format they use
    assert CL.event_drop_tests(_bars(FLAT), [{"type": "dividend", "date": "2026-09-08"}, {"event_kind": "DIVIDEND", "date": "2026-09-08"}]) == []


def test_oversized_move_gap_and_overlap_are_inconclusive_not_drop_seen():
    """Review counterexample 4: a reported 2:1 with an observed 10:1 move must not count as evidence."""
    days = sessions(date(2026, 1, 4), date(2026, 3, 1))
    closes = [str(100 + (i % 2) * 0.2) for i in range(len(days))]
    ex = days.index("2026-02-05")
    closes[ex:] = ["10"] * (len(days) - ex)
    (t,) = CL.event_drop_tests(_bars(closes, days), [{"event_kind": "SPLIT", "date": "2026-02-05", "numerator": 2, "denominator": 1}])
    assert t["result"] == "INCONCLUSIVE" and "neither hypothesis fits" in t["reason"]
    assert CL.basis_from_tests(CL.load_basis()["EGX_PUBLIC_BETA"], [t]) == ("UNKNOWN", "ROUTE_INFERRED")
    # a suspension: no bars for the 8 sessions before the ex-date
    gap_days = [d for d in SESSIONS if not ("2026-08-27" <= d < "2026-09-08")]
    gap = [c for d, c in zip(SESSIONS, CLOSES) if d in gap_days]
    (g,) = CL.event_drop_tests(_bars(gap, gap_days), [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1}])
    assert g["result"] == "INCONCLUSIVE" and g["reason"].startswith("gap:")
    # two provider actions within 10 days cannot be told apart
    ov = CL.event_drop_tests(_bars(CLOSES), [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1},
                                             {"event_kind": "SPLIT", "date": "2026-09-01", "numerator": 11, "denominator": 10}])
    assert {x["result"] for x in ov} == {"INCONCLUSIVE"} and all("overlapping" in x["reason"] for x in ov)


def test_contradicted_basis_blocks_research(tmp_path, monkeypatch):
    root = tmp_path / "data"
    flat = list(zip(SESSIONS, FLAT))
    _egx_capture(root, "20261006T0001Z_1", ISIN_A, flat)
    _yahoo_capture(root, "20261006T0002Z_2", ISIN_A, flat, [("2026-09-08", 2, 1)], currency="EGP", clean=True)
    s = _store(tmp_path)
    CL.import_collection(s, root)
    (i,) = [x for x in SC.issues(s, ISIN_A) if x["kind"] == "BASIS_CONTRADICTED"]
    assert i["severity"] == "BLOCKING"
    monkeypatch.setattr(MX, "MIN_RESEARCH_SESSIONS", 5)
    r = _row(_matrix(s), ISIN_A)
    assert r["research_close_only"] == "NOT_SUITABLE" and "ISSUE:BASIS_CONTRADICTED" in r["reasons"]["research_close_only"]
    assert r["basis_status"] == "CONTRADICTED"


def test_quarantined_egx_history_is_not_research_suitable(tmp_path):
    """Review counterexample 1, with the unchanged 120-session minimum (130 sessions here)."""
    root = tmp_path / "data"
    days = sessions(date(2026, 3, 1), date(2026, 9, 14))
    closes = [PRE[i % 5] for i, d in enumerate(days) if d < "2026-09-08"] + ["5.3", "5.25", "5.4", "5.5", "5.45"]
    assert len(days) >= MX.MIN_RESEARCH_SESSIONS
    pairs = list(zip(days, closes))
    _egx_capture(root, "20261006T0001Z_1", ISIN_Q, pairs, status="QUARANTINED", quality={"status": "QUARANTINED", "errors": ["synthetic"]})
    _yahoo_capture(root, "20261006T0002Z_2", ISIN_Q, pairs, [("2026-09-08", 2, 1)], currency="EGP", clean=True)
    s = _store(tmp_path)
    CL.import_collection(s, root)
    egx = next(x for x in SC.series_rows(s, ISIN_Q) if x["source"] == "EGX_PUBLIC_BETA")
    (i,) = [x for x in SC.issues(s, ISIN_Q) if x["kind"] == "COLLECTOR_QUARANTINE" and SC.issue_applies(x, egx["series_id"])]
    assert i["severity"] == "BLOCKING"
    r = _row(_matrix(s), ISIN_Q)
    assert r["basis_status"] == "EVENT_CONSISTENT" and r["parse"] == "PARSE_RECONCILED"          # everything else would pass
    assert r["research_close_only"] == "NOT_SUITABLE" and "ISSUE:COLLECTOR_QUARANTINE" in r["reasons"]["research_close_only"]
    assert "COLLECTOR_QUARANTINE" in MX.INTEGRITY_KINDS and "BASIS_CONTRADICTED" in MX.INTEGRITY_KINDS


def test_any_unlisted_blocking_kind_also_blocks_research(tmp_path, collector):
    s = _store(tmp_path)
    CL.import_collection(s, collector)
    egx = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")
    SC.put_issue(s, SC.StagedIssue("SOMETHING_NEW", "BLOCKING", "a kind nobody listed", {"series_ids": [egx["series_id"]]}, ISIN_A))
    r = _row(_matrix(s), ISIN_A)
    assert r["research_close_only"] == "NOT_SUITABLE" and "ISSUE:SOMETHING_NEW" in r["reasons"]["research_close_only"]


def test_corporate_action_timing_is_masked_on_the_first_bar_on_or_after_the_ex_date(tmp_path, collector):
    s = _store(tmp_path)
    CL.import_collection(s, collector)
    r = _row(_matrix(s), ISIN_A)
    assert r["masks"]["event_ex_dates"] == ["2026-09-08"] and r["masks"]["unexplained_jumps"] == []
    # the name did not trade on the ex-date: the first bar after it carries the event and is masked
    bars = [{"session": d, "close": c} for d, c in zip(SESSIONS, CLOSES) if d != "2026-09-08"]
    assert MX.masked_sessions(bars, {"2026-09-08"})["event_ex_dates"] == ["2026-09-09"]
    assert MX.masked_sessions([{"session": "a", "close": "10"}, {"session": "b", "close": "5"}], set()) == {"event_ex_dates": [], "unexplained_jumps": ["b"]}


# --------------------------------------------------------------------------- derivative identity and revisions
@pytest.mark.parametrize("isin,status", [(ISIN_A, "EVENT_CONSISTENT"), (ISIN_B, "EVENT_EVIDENCE_UNRESOLVED")])
def test_revised_determination_creates_a_new_current_derivative_and_keeps_the_old(tmp_path, collector_with_events, monkeypatch, isin, status):
    """Review counterexample 2, for an unchanged-result revision of an event-consistent series and of an unresolved one."""
    collector = collector_with_events
    s = _store(tmp_path)
    CL.import_collection(s, collector)
    (old,) = [r for r in SC.series_rows(s, isin) if r["source"] == "EGX_PUBLIC_BETA"]
    assert json.loads(old["payload"])["provenance"]["basis_status"] == status and SC.is_current(s, old)
    newer = {k: {**v, "version": "2099-01-01.1"} for k, v in CL.load_basis().items()}
    monkeypatch.setattr(CL, "load_basis", lambda path=None: newer)
    assert "superseded" in SC.basis_superseded(old)
    CL.import_collection(s, collector)
    hist = [r for r in SC.series_rows(s, isin) if r["source"] == "EGX_PUBLIC_BETA"]
    assert len(hist) == 2 and old["series_id"] in {r["series_id"] for r in hist}                      # previous version preserved
    (new,) = [r for r in hist if r["series_id"] != old["series_id"]]
    assert json.loads(new["payload"])["provenance"]["basis_version"] == "2099-01-01.1"
    assert json.loads(new["payload"])["provenance"]["basis_status"] == status and new["raw_sha256"] == old["raw_sha256"]
    old = next(r for r in hist if r["series_id"] == old["series_id"])
    assert SC.is_current(s, new) and not SC.is_current(s, old) and SC.basis_superseded(new) is None
    (dec,) = SC.admission_report(s, [isin], now=NOW, calendar=SC.EgxCalendar.load())
    assert dec.best_series != old["series_id"] and not any("superseded" in x.lower() for x in dec.reasons)
    stale = _row(_matrix(s), isin, current=False)
    assert stale["research_close_only"] == "NOT_SUITABLE" and any("superseded derivative" in x for x in stale["reasons"]["research_close_only"])


# --------------------------------------------------------------------------- matrix and profile
def test_matrix_separates_capture_research_and_recommendation(tmp_path, collector_with_events, monkeypatch):
    s = _store(tmp_path)
    CL.import_collection(s, collector_with_events)
    monkeypatch.setattr(MX, "MIN_RESEARCH_SESSIONS", 5)
    rows = _matrix(s)
    a = _row(rows, ISIN_A)
    assert a["capture"] == "CAPTURED" and a["parse"] == "PARSE_RECONCILED" and a["research_close_only"] == "SUITABLE_LIMITED"
    assert a["research_ohlc"] == "NOT_SUITABLE" and a["execution_backtest"] == "DISABLED" and a["recommendation"] == "NOT_ADMITTED"
    assert any(x.startswith("STALE") for x in a["reasons"]["recommendation"])
    assert any("survivorship" in c for c in a["conditions"]) and any("dividend treatment" in c for c in a["conditions"])
    y = next(r for r in rows if r["isin"] == ISIN_A and r["source"] == "YAHOO_CHART" and r["capture"] == "CAPTURED"
             and "ISSUE:PROVIDER_INSTRUMENT_TYPE" in r["reasons"]["research_close_only"])               # the quarantined Yahoo series
    assert y["research_close_only"] == "NOT_SUITABLE" and "ISSUE:PROVIDER_INSTRUMENT_TYPE" in y["reasons"]["research_close_only"]
    u = _row(rows, ISIN_U)
    assert "raw payload not re-hashed" in u["reasons"]["research_close_only"]
    assert any(x.startswith("currency USD") for x in u["reasons"]["research_close_only"])
    # B: one isolated stray row does not block, but its basis is untested (an empty provider event list proves nothing)
    b = _row(rows, ISIN_B)
    assert "ISSUE:IDENTITY" not in b["reasons"]["research_close_only"] and b["research_close_only"] == "NOT_SUITABLE"
    assert any("not event-consistent" in x for x in b["reasons"]["research_close_only"])
    assert "ISSUE:IDENTITY" in _row(rows, ISIN_C)["reasons"]["research_close_only"]
    summ = MX.summarize(rows)
    assert summ["isins_recommendation_admitted"] == 0 and summ["isins_research_close_only"] == 1


def _profile_module():
    spec = importlib.util.spec_from_file_location("close_only_profile", ROOT / "scripts" / "research" / "close_only_profile.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _prow(bars: list[dict]) -> dict:
    return {"ticker": "SYN", "isin": "SYN", "first_session": bars[0]["session"], "last_session": bars[-1]["session"],
            "masks": MX.masked_sessions(bars, set())}


def test_profile_withholds_full_period_metrics_when_a_move_is_masked():
    """Review counterexample 5 (1458296): a masked -40% day must not vanish into a 0% full-period drawdown."""
    p = _profile_module()
    bars = [{"session": "2026-01-01", "close": "100", "volume": "1000"}, {"session": "2026-01-04", "close": "60", "volume": "1000"},
            {"session": "2026-01-05", "close": "60", "volume": "1000"}]
    d = p.describe(_prow(bars), bars)
    assert d["full_period_status"] == "WITHHELD (1 masked session(s))" and d["full_period_max_drawdown_pct"] is None
    assert d["full_period_return_pct"] is None and d["extreme_moves"] == "2026-01-04 unexplained -40.0%"
    # the segment after the masked move is a sub-period: its anchor is the close it starts from
    assert (d["segment_anchor"], d["segment_end"], d["segment_observations"], d["segment_returns"]) == ("2026-01-04", "2026-01-05", 2, 1)
    assert "return_last_250_used_pct" not in d and d["segment_ann_vol_pct_250d"] is None              # too short to annualise
    # nothing masked, consecutive sessions: full-period figures are computed and equal the segment's
    days = ["2026-01-04", "2026-01-05", "2026-01-06", "2026-01-08", "2026-01-11"]                        # 7 Jan is a listed holiday
    calm = [{"session": d, "close": str(100 - i), "volume": "1"} for i, d in enumerate(days, 1)]
    c = p.describe(_prow(calm), calm)
    assert c["gap_returns"] == 0 and c["full_period_status"] == "COMPUTED on observed closes; no gap under the provisional calendar"
    assert c["full_period_max_drawdown_pct"] == c["segment_max_drawdown_pct"] == -4.0                 # 95 / 99 - 1
    assert c["segment_anchor"] == "2026-01-04" and c["segment_observations"] == 5 and c["segment_returns"] == 4


def test_profile_breaks_segments_at_gaps_and_keeps_the_anchor_date():
    """Review af99da3 finding 4: observations separated by a long missing interval are not one contiguous daily segment."""
    p = _profile_module()
    bars = [{"session": d, "close": c, "volume": "1000"} for d, c in
            [("2026-01-04", "100"), ("2026-01-05", "101"), ("2026-03-01", "102"), ("2026-03-02", "103"), ("2026-03-03", "104")]]
    d = p.describe(_prow(bars), bars)
    assert d["observations"] == 5 and d["returns"] == 4 and d["daily_returns"] == 3 and d["gap_returns"] == 1
    assert d["unresolved_gaps"].startswith("2026-01-05->2026-03-01 (") and "sessions)" in d["unresolved_gaps"]
    assert (d["segment_anchor"], d["segment_end"], d["segment_observations"], d["segment_returns"]) == ("2026-03-01", "2026-03-03", 3, 2)
    assert d["segment_return_pct"] == round((104 / 102 - 1) * 100, 1)                                 # from the anchor close
    assert d["segment_ann_vol_pct_250d"] is None                                                       # no daily annualisation across the gap
    assert "unresolved gap" in d["full_period_status"] and d["calendar_status"].startswith("PROVISIONAL")
    # a weekday gap outside the calendar's holiday coverage is unresolved too (it may be a holiday or missing data)
    old = [{"session": d, "close": "10", "volume": "1"} for d in ("2025-06-01", "2025-06-02", "2025-06-04", "2025-06-05")]
    assert p.describe(_prow(old), old)["gap_returns"] == 1


def _verified_cal(holidays: set[date], uncertain: frozenset = frozenset()) -> SC.EgxCalendar:
    """A HYPOTHETICAL verified calendar (synthetic dates; asserts nothing about the real EGX calendar)."""
    return replace(SC.EgxCalendar.load(), holidays=frozenset(holidays), uncertain=uncertain, verification="VERIFIED")


def test_profile_return_with_an_off_calendar_endpoint_is_not_daily_even_when_it_spans_one_session():
    """Review of 41f5784 (calendar_edge.py): 4 -> 6 Jan spans one counted session (5 Jan), but 6 Jan is a holiday in this
    hypothetical calendar, so neither the return ending on it nor the one starting on it is DAILY. Observations are kept."""
    p = _profile_module()
    cal = _verified_cal({date(2026, 1, 6)})
    bars = [{"session": d, "close": c, "volume": "1000"} for d, c in
            [("2026-01-04", "100"), ("2026-01-06", "102"), ("2026-01-07", "101"), ("2026-01-08", "103")]]
    rets = p.returns_of(bars, set(), cal)
    assert [(x["class"], x["sessions"], x["masked"]) for x in rets] == [("OFF_CALENDAR", 1, False), ("OFF_CALENDAR", 1, False), ("DAILY", 1, False)]
    d = p.describe(_prow(bars), bars, cal)
    assert d["observations"] == 4 and d["returns"] == 3 and d["daily_returns"] == 1 and d["off_calendar_returns"] == 2
    assert (d["segment_anchor"], d["segment_end"], d["segment_returns"]) == ("2026-01-07", "2026-01-08", 1)
    assert d["segment_ann_vol_pct_250d"] is None and d["censored_ann_vol_time_scaled_pct"] is None   # nothing annualised
    assert "2026-01-06" in d["calendar_flags"] and d["masked_returns"] == 0 and d["extreme_moves"] is None
    assert d["calendar_status"].startswith("VERIFIED")                       # verified, covering the period, nothing uncertain


def test_profile_flags_uncertain_dates_separately_from_event_masks():
    """6 Oct 2026 uncertain (a calendar with that row; the shipped one has none since the 2026 correction): a return touching
    it is unresolved, not DAILY, and a mask on the same return stays a mask (both are reported)."""
    p = _profile_module()
    cal = replace(SC.EgxCalendar.load(), verification="CONFLICT", uncertain=frozenset({date(2026, 10, 6), date(2026, 10, 8)}))
    bars = [{"session": d, "close": c, "volume": "1"} for d, c in
            [("2026-10-04", "100"), ("2026-10-05", "101"), ("2026-10-06", "102"), ("2026-10-07", "140")]]
    r = {"ticker": "SYN", "isin": "SYN", "masks": {"event_ex_dates": [], "unexplained_jumps": ["2026-10-07"]}}
    shipped = p.describe(r, bars)
    assert (shipped["daily_returns"], shipped["calendar_uncertain_returns"]) == (3, 0)      # shipped calendar: no uncertain rows
    d = p.describe(r, bars, cal)
    assert (d["daily_returns"], d["calendar_uncertain_returns"], d["masked_returns"]) == (1, 2, 1)
    assert d["extreme_moves"] == "2026-10-07 unexplained +37.3%" and "2026-10-06 uncertain" in d["calendar_flags"]
    assert d["segment_returns"] == 1 and d["calendar_status"].startswith("PROVISIONAL")
    # a gap whose session count depends on the uncertain date is unresolved too (it is 1 or 2 sessions)
    skip = [{"session": s, "close": "10", "volume": "1"} for s in ("2026-10-05", "2026-10-07")]
    assert [x["class"] for x in p.returns_of(skip, set(), cal)] == ["CALENDAR_UNCERTAIN"]
    # a masked return keeps its calendar class (DAILY here) and still breaks the daily segment
    jan = [{"session": s, "close": c, "volume": "1"} for s, c in (("2026-01-04", "100"), ("2026-01-05", "150"), ("2026-01-06", "151"))]
    m = p.describe({"ticker": "SYN", "isin": "SYN", "masks": {"event_ex_dates": ["2026-01-05"], "unexplained_jumps": []}}, jan)
    assert (m["daily_returns"], m["masked_returns"], m["segment_anchor"], m["segment_returns"]) == (2, 1, "2026-01-05", 1)


def test_profile_calendar_status_follows_verification_and_coverage_of_the_actual_period():
    p = _profile_module()
    cal = _verified_cal(set())
    assert p.calendar_status(cal, date(2026, 2, 1), date(2026, 3, 1)).startswith("VERIFIED")
    outside = p.calendar_status(cal, date(2025, 12, 1), date(2026, 3, 1))
    assert outside.startswith("PROVISIONAL") and "2025-12-01..2025-12-31 outside the holiday coverage" in outside
    unc = p.calendar_status(_verified_cal(set(), frozenset({date(2026, 2, 10)})), date(2026, 2, 1), date(2026, 3, 1))
    assert unc.startswith("PROVISIONAL") and "uncertain session status on 2026-02-10" in unc
    conflict = replace(SC.EgxCalendar.load(), verification="CONFLICT", uncertain=frozenset({date(2026, 2, 10)}))
    assert "calendar CONFLICT" in p.calendar_status(conflict, date(2026, 2, 1), date(2026, 3, 1))
    assert p.calendar_status(SC.EgxCalendar.load(), date(2026, 2, 1), date(2026, 3, 1)) == "PROVISIONAL: calendar UNVERIFIED"


def test_profile_keeps_missing_volume_distinct_from_observed_zero():
    p = _profile_module()
    bars = [{"session": d, "close": "10", "volume": v} for d, v in
            [("2026-02-01", "1000"), ("2026-02-02", None), ("2026-02-03", "0"), ("2026-02-04", "")]]
    d = p.describe(_prow(bars), bars)
    assert d["volume_missing_days"] == 2 and d["zero_volume_days"] == 1
    assert d["median_close_x_volume_proxy_egp_m"] == round(statistics.median([10 * 1000, 0]) / 1e6, 2)   # observed volumes only
    assert "median_close_x_volume_proxy_egp_m" in _profile_module().COLS and "median_traded_value_egp_m" not in d


# --------------------------------------------------------------------------- review of af99da3: reconciliation, quality, identity
def _suitable(root: Path, volumes: list | None = None) -> Path:
    """A research-suitable EGX capture (182 sessions, a discriminating 2:1 event) plus its Yahoo capture reporting the split."""
    days = sessions(date(2026, 1, 4), date(2026, 9, 14))
    pairs = [(d, PRE[i % 5]) for i, d in enumerate(days) if d < "2026-09-08"]
    pairs += list(zip([d for d in days if d >= "2026-09-08"], ["5.3", "5.25", "5.4", "5.5", "5.45"]))
    cap = _egx_capture(root, "20261006T0001Z_1", ISIN_A, pairs)
    _yahoo_capture(root, "20261006T0002Z_2", ISIN_A, pairs, [("2026-09-08", 2, 1)], currency="EGP", clean=True)
    return cap


def _edit_csv(cap: Path, edit) -> None:
    with (cap / "rows.csv").open(encoding="utf-8-sig", newline="") as fh:
        rd = csv.DictReader(fh)
        cols, rows = list(rd.fieldnames), list(rd)
    rows = edit(rows)
    with (cap / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def _egx_state(s: Store) -> tuple[dict, dict, list[str]]:
    ser = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA" and SC.is_current(s, r))
    row = next(r for r in _matrix(s) if r.get("series_id") == ser["series_id"])
    kinds = [i["kind"] for i in SC.issues(s, ISIN_A) if i["severity"] == "BLOCKING" and SC.issue_applies(i, ser["series_id"])]
    return json.loads(ser["payload"]), row, kinds


def test_baseline_suitable_capture_reconciles_in_both_directions(tmp_path):
    _suitable(tmp_path / "data")
    s = _store(tmp_path)
    CL.import_collection(s, tmp_path / "data")
    pl, row, kinds = _egx_state(s)
    pc = pl["provenance"]["parse_check"]
    assert pc["status"] == "MATCH" and pc["raw_records"] == pc["raw_usable"] == pc["staged_rows"] == 182
    assert pc["omitted"] == pc["unexpected"] == 0 and pc["unsupported_fields"] == []
    assert row["research_close_only"] == "SUITABLE_LIMITED" and row["research_ohlc"] == "NOT_SUITABLE" and kinds == []


def test_collector_history_refresh_capture_is_staged_as_a_full_history_beside_the_original_backfill(tmp_path):
    """The collector's bounded refresh (kind "refresh", full 1095-day window) re-captures a history that already has a backfill:
    both captures are kept and staged, each reconciled with its own raw payload, and the refreshed series still carries the
    corporate-action evidence that research suitability needs."""
    root = tmp_path / "data"
    _suitable(root)
    days = sessions(date(2026, 1, 4), date(2026, 9, 15))
    pairs = [(d, PRE[i % 5]) for i, d in enumerate(days) if d < "2026-09-08"]
    pairs += list(zip([d for d in days if d >= "2026-09-08"], ["5.3", "5.25", "5.4", "5.5", "5.45", "5.5"]))
    _egx_capture(root, "20261007T1730Z_9", ISIN_A, pairs, kind="refresh")
    s = _store(tmp_path)
    out = CL.import_collection(s, root)
    assert out["captures_by_kind"]["egx:refresh"] == 1 and out["captures_by_kind"]["egx:backfill"] == 1
    hist = {h["capture"]: h for h in out["history_series"] if h["source"] == "EGX_PUBLIC_BETA"}
    assert hist["20261006T0001Z_1"]["last"] == "2026-09-14" and hist["20261007T1730Z_9"]["last"] == "2026-09-15"
    assert {h["parse_check"] for h in hist.values()} == {"MATCH"} and hist["20261007T1730Z_9"]["basis_status"] == "EVENT_CONSISTENT"
    rows = {r["series_id"]: r for r in _matrix(s) if r["source"] == "EGX_PUBLIC_BETA"}
    assert rows[hist["20261007T1730Z_9"]["series_id"]]["research_close_only"] == "SUITABLE_LIMITED"
    assert hist["20261006T0001Z_1"]["series_id"] in rows                                     # the original series is kept


@pytest.mark.parametrize("case,edit,expect", [
    ("deleted_row", lambda rows: [r for i, r in enumerate(rows) if i != 20], "usable raw record not staged (no derived row)"),
    ("invented_ohlc", lambda rows: [{**r, "open": r["close"], "high": "50", "low": "1"} for r in rows], "open 10 not provided by the source"),
    ("erased_volume", lambda rows: [{**r, "volume": ""} if i == 20 else r for i, r in enumerate(rows)], "volume missing vs raw 1000"),
    ("altered_volume", lambda rows: [{**r, "volume": "2000"} if i == 20 else r for i, r in enumerate(rows)], "volume 2000 vs raw 1000"),
    ("excluded_by_row_state", lambda rows: [{**r, "record_status": "REJECTED"} if i == 20 else r for i, r in enumerate(rows)],
     "usable raw record not staged (derived row state REJECTED)"),
])
def test_derived_csv_omissions_inventions_and_field_edits_fail_reconciliation(tmp_path, case, edit, expect):
    """Review af99da3 finding 1: a deleted row, invented OHLC, an erased or altered volume, or a raw-valid row the derived file
    excludes, each with the raw bytes intact, must not reconcile (and must not unlock OHLC research)."""
    cap = _suitable(tmp_path / "data")
    _edit_csv(cap, edit)
    s = _store(tmp_path)
    CL.import_collection(s, tmp_path / "data")
    pl, row, kinds = _egx_state(s)
    pc = pl["provenance"]["parse_check"]
    assert pl["raw_verified"] is True and pc["status"] == "MISMATCH" and any(expect in x for x in pc["examples"]), pc["examples"]
    assert "RAW_PARSE_MISMATCH" in kinds
    assert row["research_close_only"] == "NOT_SUITABLE" and row["research_ohlc"] == "NOT_SUITABLE"
    if case == "invented_ohlc":
        assert pc["unsupported_fields"] == ["high", "low", "open"]


def test_raw_records_the_source_itself_rejects_are_accounted_for(tmp_path):
    """A raw record with no close (and an identical duplicate) is a validated rejection, not an omission; volume 0 stays 0."""
    root = tmp_path / "data"
    days = sessions(date(2026, 1, 4), date(2026, 9, 14))
    pairs = [(d, PRE[i % 5]) for i, d in enumerate(days) if d < "2026-09-08"]
    pairs += list(zip([d for d in days if d >= "2026-09-08"], ["5.3", "5.25", "5.4", "5.5", "5.45"]))
    data = [{"isinCode": ISIN_A, "tradeDate": f"{d}T00:00:00", "closePrice": float(c), "tradeVolume": 0 if i == 5 else 1000}
            for i, (d, c) in enumerate(pairs)]
    data.insert(10, {**data[9]})                                                  # identical duplicate of one record
    data.append({"isinCode": ISIN_A, "tradeDate": "2026-09-15T00:00:00", "closePrice": None, "tradeVolume": 0})
    sha = _raw(root, json.dumps({"data": data}).encode())
    rows = _rows(ISIN_A, pairs, sha)
    rows[5]["volume"] = "0"
    rows.append({**rows[-1], "date": "2026-09-15", "close": "", "volume": "0"})
    _capture(root, "20261006T0001Z_1", {"source": "egx", "kind": "backfill", "isin": ISIN_A, "symbol": "AAAA.CA", "raw_sha256": sha,
                                        "fetched_at_utc": FETCHED, "http_status": 200, "mapping_sha256": "m1"}, rows, HIST_COLS,
             {"status": "PARSED_RESEARCH_ONLY", "row_count": len(data), "parsed_row_count": len(rows), "quarantined_row_count": 0})
    s = _store(tmp_path)
    CL.import_collection(s, root)
    pl, _, kinds = _egx_state(s)
    pc = pl["provenance"]["parse_check"]
    assert pc["status"] == "MATCH" and pc["raw_rejected"] == {"duplicate_session": 1, "missing_or_nonpositive_close": 1}
    assert kinds == [] and SC.bars_of(s, next(r for r in SC.series_rows(s, ISIN_A))["series_id"])[5]["volume"] == "0"


@pytest.mark.parametrize("quality,expect", [
    ({"status": "QUARANTINED", "errors": ["synthetic capture-level quarantine"]}, {"COLLECTOR_QUARANTINE", "QUALITY_INCONSISTENT"}),
    ({"status": "PARSED_RESEARCH_ONLY", "errors": ["an error without a status change"]}, {"QUALITY_INCONSISTENT"}),
    ({"status": "SOMETHING_NEW"}, {"QUALITY_STATE_UNRECOGNISED"}),
    (None, {"QUALITY_STATE_UNRECOGNISED"}),
])
def test_capture_level_quarantine_and_contradictory_quality_block_research(tmp_path, quality, expect):
    """Review af99da3 finding 2: quality.json QUARANTINED while every row keeps PARSED_RESEARCH_ONLY must block; so must a
    contradictory or unrecognised quality state (acceptance is never inferred from the absence of flagged rows)."""
    cap = _suitable(tmp_path / "data")
    if quality is None:
        (cap / "quality.json").unlink()
    else:
        (cap / "quality.json").write_text(json.dumps(quality), encoding="utf-8")
    s = _store(tmp_path)
    CL.import_collection(s, tmp_path / "data")
    pl, row, kinds = _egx_state(s)
    assert expect <= set(kinds), kinds
    assert pl["provenance"]["parse_check"]["status"] == "MATCH" and row["basis_status"] == "EVENT_CONSISTENT"   # all else passes
    assert row["research_close_only"] == "NOT_SUITABLE" and all(f"ISSUE:{k}" in row["reasons"]["research_close_only"] for k in expect)
    assert expect <= MX.INTEGRITY_KINDS


def test_quality_revision_creates_a_new_current_derivative(tmp_path):
    """Review af99da3 finding 3A: new quality errors with an unchanged status must not keep the old series id and evidence."""
    cap = _suitable(tmp_path / "data")
    s = _store(tmp_path)
    CL.import_collection(s, tmp_path / "data")
    (old,) = [r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA"]
    q = json.loads((cap / "quality.json").read_text(encoding="utf-8"))
    q["errors"] = ["new quality error without status change"]
    (cap / "quality.json").write_text(json.dumps(q), encoding="utf-8")
    CL.import_collection(s, tmp_path / "data")
    hist = [r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA"]
    (new,) = [r for r in hist if r["series_id"] != old["series_id"]]
    old = next(r for r in hist if r["series_id"] == old["series_id"])
    assert SC.is_current(s, new) and not SC.is_current(s, old)                                         # old kept, not current
    assert json.loads(new["payload"])["provenance"]["quality_errors"] == ["new quality error without status change"]
    assert json.loads(old["payload"])["provenance"]["quality_errors"] == []
    sel = [r[0] for r in s.conn.execute("SELECT series_id FROM staged_series_selection ORDER BY seq")]
    assert sel.index(old["series_id"]) < sel.index(new["series_id"])                                   # selection history kept


def test_calendar_revision_changes_the_derivative_identity(tmp_path):
    """Review af99da3 finding 3B: a different calendar changes event-test session counts, so it must change the series id.
    (The synthetic holiday asserts nothing about the actual EGX calendar.)"""
    from dataclasses import replace
    cap = _suitable(tmp_path / "data")
    _edit_csv(cap, lambda rows: [r for r in rows if not ("2026-09-02" <= r["date"] < "2026-09-08")])
    c = next(x for x in CL.iter_captures(tmp_path / "data") if x.source == "egx")
    events = [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1}]
    cal1 = SC.EgxCalendar.load()
    cal2 = replace(cal1, holidays=cal1.holidays | {date(2026, 9, 7)})
    sel = CL.select_event_source([{"capture_id": "y", "raw_sha256": "s", "fetched_at_utc": FETCHED, "acceptable": True, "reasons": [],
                                   "events": events}])
    one = CL._history(c, tmp_path / "data", CL.load_basis(), CL._Rejects(), sel, events, cal=cal1).series[0]
    two = CL._history(c, tmp_path / "data", CL.load_basis(), CL._Rejects(), sel, events, cal=cal2).series[0]
    assert one.provenance["event_drop_tests"][0]["sessions_spanned"] != two.provenance["event_drop_tests"][0]["sessions_spanned"]
    assert one.series_id != two.series_id and one.raw_key == two.raw_key
    assert one.derivation["calendar_sha256"] != two.derivation["calendar_sha256"]


def test_existing_id_with_different_content_is_refused_and_occurrences_are_recorded(tmp_path):
    """Duplicate ids must carry identical content; a second read of the same capture from another folder is an occurrence."""
    import shutil
    _suitable(tmp_path / "data")
    s = _store(tmp_path)
    CL.import_collection(s, tmp_path / "data")
    shutil.copytree(tmp_path / "data", tmp_path / "moved" / "data")
    again = CL.import_collection(s, tmp_path / "moved" / "data")
    assert again["series_inserted"] == 0
    ser = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")
    occ = [json.loads(r[0])["collector_root"] for r in
           s.conn.execute("SELECT occurrence FROM staged_series_occurrence WHERE series_id=?", (ser["series_id"],))]
    assert sorted(occ) == sorted([(tmp_path / "data").as_posix(), (tmp_path / "moved" / "data").as_posix()])
    caps = {x.source: x for x in CL.iter_captures(tmp_path / "data")}
    events = CL.reparse_raw(tmp_path / "data", caps["yahoo"])["events"]
    selection = json.loads(ser["payload"])["provenance"]["event_selection"]            # the selection the import recorded
    forged = CL._history(caps["egx"], tmp_path / "data", CL.load_basis(), CL._Rejects(), selection, events, cal=SC.EgxCalendar.load()).series[0]
    assert forged.series_id == ser["series_id"]                                     # same identity inputs ...
    forged.bars[0].close = "99"                                                     # ... different content
    with pytest.raises(SC.StagedSeriesConflict):
        SC.put_series(s, forged)
    assert len(SC.bars_of(s, forged.series_id)) == len(forged.bars) and SC.bars_of(s, forged.series_id)[0]["close"] != "99"


def test_collector_state_is_never_modified(tmp_path, collector):
    before = {p: p.read_bytes() for p in collector.rglob("*") if p.is_file()}
    CL.import_collection(_store(tmp_path), collector)
    after = {p: p.read_bytes() for p in collector.rglob("*") if p.is_file()}
    assert before == after


LIVE_COLLECTOR_ROOT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/egx_collection_v1/data")


@pytest.fixture
def reconciling_collector(tmp_path) -> Path:
    """A synthetic state shaped like the owner's: two EGX histories that reconcile with their raw payloads, and a Yahoo history
    whose raw payload disagrees with itself (it keys a 4:3 split at one day while the event's own date field says the next day,
    as the real NCCW.CA payload did on 2026-10-09). Every raw file is intact, so every series is ``raw_verified``."""
    root = tmp_path / "data"
    a = list(zip(SESSIONS, CLOSES))
    _egx_capture(root, "20261006T0001Z_1", ISIN_A, a)
    _egx_capture(root, "20261006T0002Z_2", ISIN_B, [(d, "20") for d in SESSIONS[:30]])
    split_day = "2026-09-08"
    doc = json.loads(_yahoo_payload(a[:-2], [(split_day, 4, 3)]))
    (key,) = doc["chart"]["result"][0]["events"]["splits"]
    doc["chart"]["result"][0]["events"]["splits"][key]["date"] += 86400       # the event's own date is the day after its key
    sha = _raw(root, json.dumps(doc).encode())
    rows = [{**r, "open": r["close"], "high": r["close"], "low": r["close"], "adj_close": r["close"]}
            for r in _rows(ISIN_A, a[:-2], sha, status="QUARANTINED")]
    _capture(root, "20261006T0003Z_3", {"source": "yahoo", "kind": "backfill", "isin": ISIN_A, "symbol": "AAAA.CA",
                                        "raw_sha256": sha, "fetched_at_utc": FETCHED, "url": "https://example.test/chart/AAAA.CA",
                                        "http_status": 200}, rows, HIST_COLS,
             {"status": "QUARANTINED", "errors": ["instrument_type_mismatch"]},
             [{"event_kind": "SPLIT", "date": "2026-09-09", "numerator": 4, "denominator": 3}])   # the collector took the date field
    return root


def _check_a_collector_state_imports_idempotently_and_reconciles(tmp_path, root: Path):
    s = _store(tmp_path)
    first = CL.import_collection(s, root)
    again = CL.import_collection(s, root)
    assert first["series_inserted"] > 0 and again["series_inserted"] == 0 and again["issues_added"] == 0
    assert all(h["raw_verified"] for h in first["history_series"])
    # Every history reconciles two-way, except where the provider's raw event list disagrees with itself (2026-10-09: the
    # Yahoo NCCW.CA payload keys a 4:3 split at 2020-10-07 while the event's own date field says 2020-10-08). Such a
    # series has no row differences, but its event lists differ, and it is BLOCKED (RAW_PARSE_MISMATCH), never resolved
    # by picking one date.
    disagreeing = 0
    for h in first["history_series"]:
        if h["parse_check"] == "MATCH":
            continue
        disagreeing += 1
        payload = json.loads(s.conn.execute("SELECT payload FROM staged_series WHERE series_id=?", (h["series_id"],)).fetchone()[0])
        pc = payload["provenance"]["parse_check"]
        assert pc["row_mismatches"] == 0 and not pc["raw_conflicts"] and pc["event_mismatches"], h["capture"]
        issues = [json.loads(r[0]) for r in s.conn.execute("SELECT evidence FROM staged_issues WHERE kind='RAW_PARSE_MISMATCH'")]
        assert any(h["series_id"] in (e.get("series_ids") or []) for e in issues), h["capture"]
    return first, disagreeing


def test_a_collector_state_imports_idempotently_and_reconciles(tmp_path, reconciling_collector):
    first, disagreeing = _check_a_collector_state_imports_idempotently_and_reconciles(tmp_path, reconciling_collector)
    assert disagreeing == 1, [(h["source"], h["parse_check"], h["raw_verified"]) for h in first["history_series"]]  # the self-disagreeing Yahoo payload only
    assert len(first["history_series"]) == 3


@pytest.mark.live_data
# Its own budget, because it does real work at the scale of the owner's state: two imports of 381 captures / 2 551 series take
# 327 s measured on this PC (211 s + 135 s), so the project's global 300 s would kill it mid-run and hide its assertion. The
# budget is raised here rather than globally so no other test gets a longer leash than it needs; the test itself is unchanged.
@pytest.mark.timeout(900)
def test_live_collector_state_imports_idempotently_and_reconciles(tmp_path):
    """Reads ``LIVE_COLLECTOR_ROOT`` (read only; the import writes only the temporary store under ``tmp_path``)."""
    _check_a_collector_state_imports_idempotently_and_reconciles(tmp_path, LIVE_COLLECTOR_ROOT)


def test_prices_the_raw_record_shows_as_unusable_are_expected_missing_not_differences(tmp_path):
    """Capture 20261023T173017779980Z_314 (Yahoo EGBE.CA) reports 258 NEGATIVE adj_close values. The collector's own parser
    (egx_collection_v1/inspect_data.py::_number) refuses a price that is not a finite, strictly positive number, so it staged
    None for those 258 and recorded issue_counts.invalid_adj_close == 258; the app's re-parse kept the negative value and
    reported 258 differences. The same rule now produces the EXPECTED value, and the number of refused values is recorded per
    field — but only for values the raw record itself shows as unusable: a POSITIVE adj_close the collector dropped is still a
    difference, so the check is not weakened. Synthetic payload in the provider's own format (no vendor data)."""
    from egxlab.staging.core import CAIRO

    days = sessions(date(2026, 1, 4), date(2026, 1, 15))
    closes = ["10.5", "10.7", "11.0", "10.9", "11.2", "11.4", "11.1", "11.6", "11.8", "12.0"][:len(days)]
    adj = [float(c) for c in closes]
    adj[2], adj[5] = -0.20965903997421265, 0.0                 # the provider's own unusable adjusted closes: negative, zero
    unusable = (2, 5)

    def payload() -> bytes:
        def ts(d: str) -> int:
            return int(datetime.combine(date.fromisoformat(d), time(10), CAIRO).timestamp())
        px = [float(c) for c in closes]
        return json.dumps({"chart": {"result": [{"meta": {"currency": "USD", "instrumentType": "MUTUALFUND"},
                                                 "timestamp": [ts(d) for d in days],
                                                 "indicators": {"quote": [{"open": px, "high": px, "low": px, "close": px,
                                                                           "volume": [1000] * len(days)}],
                                                                "adjclose": [{"adjclose": adj}]},
                                                 "events": {"splits": {}}}], "error": None}}).encode()

    def capture(root: Path, name: str, blank_adj: tuple[int, ...]) -> Path:
        """A collector state dir with one Yahoo backfill whose derived CSV holds None (empty) for the adj_close of ``blank_adj``."""
        sha = _raw(root, payload())
        rows = [{**r, "open": r["close"], "high": r["close"], "low": r["close"],
                 "adj_close": "" if i in blank_adj else r["close"], "fetched_at_utc": FETCHED}
                for i, r in enumerate(_rows(ISIN_A, list(zip(days, closes)), sha, ccy="USD"))]
        _capture(root, name, {"source": "yahoo", "kind": "backfill", "isin": ISIN_A, "symbol": "AAAA.CA",
                              "raw_sha256": sha, "fetched_at_utc": FETCHED, "url": "https://example.test/chart/AAAA.CA",
                              "http_status": 200}, rows, HIST_COLS,
                 {"status": "PARSED_RESEARCH_ONLY", "row_count": len(days)})
        return root

    def parse_check(root: Path, home: str) -> dict:
        s = _store(tmp_path, home)
        CL.import_collection(s, root)
        ser = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "YAHOO_CHART")
        return json.loads(ser["payload"])["provenance"]["parse_check"]

    # staged exactly as the collector stages it: the values its parser refuses are None, everything else is as reported
    ok = parse_check(capture(tmp_path / "data", "20261023T173017779980Z_314", unusable), "home")
    assert ok["status"] == "MATCH" and ok["row_mismatches"] == 0 and ok["event_mismatches"] == []
    assert ok["invalid_source_values"] == {"adj_close": 2}                     # reported, not silently dropped
    assert ok["raw_usable"] == ok["staged_rows"] == len(days) and ok["omitted"] == ok["unexpected"] == 0
    # the counterexample: a POSITIVE adj_close that the collector nulled is a difference, so nothing was made weaker
    bad = parse_check(capture(tmp_path / "bad", "20261023T173017779980Z_315", unusable + (3,)), "home2")
    assert bad["status"] == "MISMATCH" and bad["row_mismatches"] == 1
    assert bad["invalid_source_values"] == {"adj_close": 2}
    assert f"{days[3]}: adj_close missing vs raw {float(closes[3])}" in bad["examples"], bad["examples"]



# --------------------------------------------------------------------------- repeated market-watch pages (audit finding F1)
# The collector may fetch a byte-identical market-watch page in two captures (it happened on 7 and 8 Oct 2026). Each capture is
# a separate acquisition observation: both are retained, each with its own fetch time and capture provenance; the later one is
# explicitly marked as a repeat of bytes already seen, never as fresh trading.
QUOTE = "EGX_PUBLIC_BETA_QUOTE"
CAP1, CAP2, CAP3 = "20261007T0300Z_1", "20261008T0300Z_2", "20261009T0300Z_3"
FETCH = {CAP1: "2026-10-07T03:00:00+00:00", CAP2: "2026-10-08T03:00:00+00:00", CAP3: "2026-10-09T03:00:00+00:00"}
LABEL_SOURCE = "lastTradeDate=2026-09-14T00:00:00;writeTime=202609151535"
PAGE_ROWS = (("AAAA.CA", ISIN_A, "5.6"), ("BBBB.CA", ISIN_B, "7.1"))


def _page_bytes(rows=PAGE_ROWS) -> bytes:
    return json.dumps({"data": {"data": [{"reuters": r, "isin": i, "closePrice": c} for r, i, c in rows]}}).encode()


def _snap_capture(root: Path, name: str, *, page: bytes | None = None, quality: dict | None | str = "default", rows=PAGE_ROWS) -> Path:
    """A one-page market-watch snapshot capture whose rows carry the page's raw sha256 and the page's fetch time."""
    sha = _raw(root, page if page is not None else _page_bytes(rows))
    out = []
    for reuters, isin, close in rows:
        r = {"isin": isin, "reuters": reuters, "currShort": "L.E", "lastTradeDate": "2026-09-14T00:00:00", "writeTime": "202609151535",
             "closePrice": close, "openPrice": "5.5", "prevClose": "5.45", "high": "7.2", "low": "5.4", "volume": "900", "trades": "50",
             "raw_sha256": sha, "fetched_at_utc": FETCH.get(name, FETCHED), "source_url": "https://example.test/market-watch"}
        r.update(source_last_trade_date=r["lastTradeDate"], source_write_time=r["writeTime"])
        out.append(r)
    q = {"status": "PARSED_RESEARCH_ONLY", "row_count": len(out)} if quality == "default" else quality
    return _capture(root, name, {"source": "egx", "kind": "snapshot", "fetched_at_utc": FETCH.get(name, FETCHED),
                                 "day_key": FETCH.get(name, FETCHED)[:10], "parser_quality_status": "PARSED_RESEARCH_ONLY"}, out, SNAP_COLS, q)


@pytest.fixture
def repeated(tmp_path) -> Path:
    """Two snapshot captures (two rows each) whose page bytes are identical; only fetch time and capture differ."""
    root = tmp_path / "data"
    _snap_capture(root, CAP1)
    _snap_capture(root, CAP2)
    return root


def _quotes(s: Store, isin: str | None = None) -> list[dict]:
    """Staged quote series (row + parsed payload), in capture order."""
    out = [{**r, "pl": json.loads(r["payload"])} for r in SC.series_rows(s, isin) if r["source"] == QUOTE]
    return sorted(out, key=lambda r: (r["pl"]["provenance"]["capture_id"], r["source_symbol"]))


def _frozen(s: Store, series_id: str) -> tuple:
    """A stored series exactly as it sits in the database: its row and its bars."""
    return tuple(s.conn.execute("SELECT * FROM staged_series WHERE series_id=?", (series_id,)).fetchone()), SC.bars_of(s, series_id)


def _state(s: Store) -> dict:
    """Everything an import writes that must be identical between a clean import and an interrupted-then-resumed one."""
    return {"series": {r[0]: r[1] for r in s.conn.execute("SELECT series_id, payload FROM staged_series")},
            "bars": sorted(tuple(r) for r in s.conn.execute("SELECT * FROM staged_bars")),
            "issues": {r[0]: (r[1], r[2]) for r in s.conn.execute("SELECT issue_id, kind, evidence FROM staged_issues")}}


def _repeat_note(sha: str, earlier: str) -> str:
    return f"REPEATED_RAW_PAGE: raw page {sha[:16]} is byte-identical to capture {earlier}: not new market data"


def test_identical_raw_pages_in_two_captures_are_both_retained_and_the_later_is_marked_a_repeat(tmp_path, repeated):
    """F1: the second import of a byte-identical page used to compute the first one's id with different content
    (fetched_at, capture provenance) and raise StagedSeriesConflict."""
    s = _store(tmp_path)
    out = CL.import_collection(s, repeated)
    sha = hashlib.sha256(_page_bytes()).hexdigest()
    assert out["series_inserted"] == 4 and out["series_already_present"] == 0
    for isin in (ISIN_A, ISIN_B):
        first, second = _quotes(s, isin)
        assert first["series_id"] != second["series_id"]
        assert (first["pl"]["provenance"]["capture_id"], second["pl"]["provenance"]["capture_id"]) == (CAP1, CAP2)
        # both acquisition observations kept with their own fetch time, exact raw hash and the source's own labels
        assert (first["fetched_at"], second["fetched_at"]) == (FETCH[CAP1], FETCH[CAP2])
        assert first["raw_sha256"] == second["raw_sha256"] == sha == first["pl"]["provenance"]["raw_sha256"]
        assert first["pl"]["raw_verified"] is True and second["pl"]["raw_verified"] is True
        for q in (first, second):
            (bar,) = SC.bars_of(s, q["series_id"])
            assert bar["session"] == "2026-09-14" and bar["source_date_label"] == LABEL_SOURCE      # label kept, not shifted
            assert q["pl"]["price_field"] == "closePrice" and q["pl"]["price_basis"] == "UNKNOWN"
            assert q["pl"]["provenance"]["parser_quality_status"] == "PARSED_RESEARCH_ONLY"
        # only the later capture is a repeat, and it says so; the first is not touched by the later one
        assert not any(n.startswith("REPEATED_RAW_PAGE") for n in first["pl"]["notes"])
        assert [n for n in second["pl"]["notes"] if n.startswith("REPEATED_RAW_PAGE")] == [_repeat_note(sha, CAP1)]
        assert second["pl"]["derivation"]["repeats_capture"] == CAP1 and first["pl"]["derivation"]["repeats_capture"] is None
        # each observation keeps its own SESSION_LABEL_UNVERIFIED issue (scoped to its series)
        for q in (first, second):
            assert [i for i in SC.issues(s, isin) if i["kind"] == "SESSION_LABEL_UNVERIFIED"
                    and q["series_id"] in json.loads(i["evidence"])["series_ids"]]
    assert [e["capture"] for e in out["snapshot_label_evidence"]] == [CAP1, CAP2]
    assert out["snapshot_label_evidence"][0]["repeated_raw_pages"] == {}
    assert out["snapshot_label_evidence"][1]["repeated_raw_pages"] == {sha[:16]: CAP1}


def test_a_third_identical_page_names_the_first_capture_and_leaves_earlier_observations_unchanged(tmp_path, repeated):
    s = _store(tmp_path)
    CL.import_collection(s, repeated)
    before = {q["series_id"]: _frozen(s, q["series_id"]) for q in _quotes(s)}
    _snap_capture(repeated, CAP3)
    out = CL.import_collection(s, repeated)
    assert out["series_inserted"] == 2 and out["series_already_present"] == 4
    assert all(_frozen(s, k) == v for k, v in before.items())                                      # nothing rewritten
    sha = hashlib.sha256(_page_bytes()).hexdigest()
    (third,) = [q for q in _quotes(s, ISIN_A) if q["pl"]["provenance"]["capture_id"] == CAP3]
    assert [n for n in third["pl"]["notes"] if n.startswith("REPEATED_RAW_PAGE")] == [_repeat_note(sha, CAP1)]   # the original sighting


def test_a_capture_that_sorts_earlier_changes_the_later_identity_instead_of_conflicting(tmp_path):
    """Folder order is the order of 'earlier'. If a capture that sorts before an already imported one turns up carrying the same
    page, the already imported capture is no longer the first sighting: that is a new derived series, never a conflict."""
    root = tmp_path / "data"
    _snap_capture(root, CAP2)
    s = _store(tmp_path)
    CL.import_collection(s, root)
    (alone,) = [q for q in _quotes(s, ISIN_A)]
    assert not any(n.startswith("REPEATED_RAW_PAGE") for n in alone["pl"]["notes"])
    _snap_capture(root, CAP1)                                                                     # sorts before CAP2
    out = CL.import_collection(s, root)
    assert out["series_inserted"] == 4 and out["series_already_present"] == 0
    at_cap2 = [q for q in _quotes(s, ISIN_A) if q["pl"]["provenance"]["capture_id"] == CAP2]
    assert len(at_cap2) == 2 and alone["series_id"] in {q["series_id"] for q in at_cap2}
    (now,) = [q for q in at_cap2 if q["series_id"] != alone["series_id"]]
    assert any(n.startswith("REPEATED_RAW_PAGE") and n.endswith(f"capture {CAP1}: not new market data") for n in now["pl"]["notes"])


def test_a_genuine_same_id_different_content_conflict_still_raises(tmp_path, repeated):
    s = _store(tmp_path)
    CL.import_collection(s, repeated)
    c = next(x for x in CL.iter_captures(repeated) if x.path.name == CAP2)
    first_seen = {hashlib.sha256(_page_bytes()).hexdigest(): CAP1}

    def rebuilt() -> SC.StagedSeries:
        return CL._snapshot(c, repeated, {}, CL._Rejects(), page_first_seen=first_seen)[0].series[0]
    forged = rebuilt()
    assert forged.series_id in {q["series_id"] for q in _quotes(s, forged.isin)}                  # the same identity ...
    forged.bars[0].close = "99"                                                                    # ... different content
    with pytest.raises(SC.StagedSeriesConflict):
        SC.put_series(s, forged)
    assert SC.bars_of(s, forged.series_id)[0]["close"] != "99"
    with pytest.raises(SC.StagedSeriesConflict):
        SC.put_series(s, replace(rebuilt(), notes=["something else"]))
    assert SC.put_series(s, rebuilt()) is False                                                    # the genuine copy is still just present


def test_same_capture_retry_and_reopened_store_insert_nothing(tmp_path, repeated):
    s = _store(tmp_path)
    first = CL.import_collection(s, repeated)
    retry = CL.import_collection(s, repeated)                                                      # same capture(s), same session
    assert first["series_inserted"] == 4 and retry["series_inserted"] == 0 and retry["issues_added"] == 0
    assert retry["series_already_present"] == 4
    before = _state(s)
    s.close()
    s2 = _store(tmp_path)                                                                          # a new session on the same database
    reopened = CL.import_collection(s2, repeated)
    assert reopened["series_inserted"] == 0 and reopened["issues_added"] == 0 and reopened["series_already_present"] == 4
    assert _state(s2) == before
    assert s2.conn.execute("SELECT COUNT(*) FROM staged_series WHERE source=?", (QUOTE,)).fetchone()[0] == 4
    s2.close()


@pytest.mark.parametrize("fail_at", [1, 2, 3, 4])
def test_interrupted_import_of_repeated_pages_resumes_without_conflict(tmp_path, repeated, monkeypatch, fail_at):
    """A failure between (or inside) the two observations of the same page, then a re-run: completes, no conflict, and the
    final state equals a clean import."""
    clean = Store.open(tmp_path / "clean" / "lab.db")
    CL.import_collection(clean, repeated)
    want = _state(clean)
    clean.close()
    s = _store(tmp_path)
    real, calls = CL.put_series, {"n": 0}

    def flaky(store, series):
        calls["n"] += 1
        if calls["n"] == fail_at:
            raise RuntimeError("power cut")
        return real(store, series)
    monkeypatch.setattr(CL, "put_series", flaky)
    with pytest.raises(RuntimeError):
        CL.import_collection(s, repeated)
    monkeypatch.setattr(CL, "put_series", real)
    done = CL.import_collection(s, repeated)
    assert done["series_inserted"] + done["series_already_present"] == 4
    assert _state(s) == want
    assert CL.import_collection(s, repeated)["series_inserted"] == 0


def test_a_revised_quality_record_derives_a_new_quote_series_and_keeps_the_previous_one(tmp_path, repeated):
    s = _store(tmp_path)
    CL.import_collection(s, repeated)
    before = {q["series_id"]: _frozen(s, q["series_id"]) for q in _quotes(s)}
    (repeated / "captures" / CAP2 / "quality.json").write_text(
        json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": 2, "flags": ["revised_by_parser"]}), encoding="utf-8")
    out = CL.import_collection(s, repeated)
    assert out["series_inserted"] == 2 and out["series_already_present"] == 2                      # CAP2's two rows only
    after = _quotes(s)
    assert len(after) == 6 and set(before) <= {q["series_id"] for q in after}
    assert all(_frozen(s, k) == v for k, v in before.items())                                      # previous series: identical rows
    at_cap2 = [q for q in after if q["pl"]["provenance"]["capture_id"] == CAP2 and q["isin"] == ISIN_A]
    (old,) = [q for q in at_cap2 if q["series_id"] in before]
    (new,) = [q for q in at_cap2 if q["series_id"] not in before]
    assert old["pl"]["derivation"]["quality_sha256"] != new["pl"]["derivation"]["quality_sha256"]
    assert new["pl"]["provenance"]["quality_flags"] == ["revised_by_parser"] and old["pl"]["provenance"]["quality_flags"] == []
    assert new["pl"]["notes"] == old["pl"]["notes"]                                                # same repeat note on both


def test_a_revised_quote_derivation_version_derives_new_series_and_keeps_the_previous_ones(tmp_path, repeated, monkeypatch):
    s = _store(tmp_path)
    CL.import_collection(s, repeated)
    before = {q["series_id"]: _frozen(s, q["series_id"]) for q in _quotes(s)}
    assert {q["pl"]["derivation"]["quote_derivation"] for q in _quotes(s)} == {CL.QUOTE_DERIVATION_VERSION} == {"quote-derivation/1"}
    monkeypatch.setattr(CL, "QUOTE_DERIVATION_VERSION", "quote-derivation/2")
    out = CL.import_collection(s, repeated)
    assert out["series_inserted"] == 4 and out["series_already_present"] == 0
    after = _quotes(s)
    assert len(after) == 8 and set(before) <= {q["series_id"] for q in after}
    assert all(_frozen(s, k) == v for k, v in before.items())
    assert CL.import_collection(s, repeated)["series_inserted"] == 0                               # and the new version is idempotent too


def _legacy_quote_series(root: Path, capture: str, reuters: str) -> SC.StagedSeries:
    """The quote series exactly as the pre-F1 adapter built it: no derivation, identity = (source, symbol, basis, raw sha, field)."""
    c = next(x for x in CL.iter_captures(root) if x.path.name == capture)
    r = next(x for x in c.rows if x["reuters"] == reuters)
    sha = r["raw_sha256"]
    bar = SC.StagedBar(date.fromisoformat(r["lastTradeDate"][:10]), r["closePrice"], r["volume"], r["openPrice"], r["high"], r["low"],
                       value_traded=None, source_date_label=f"lastTradeDate={r['lastTradeDate']};writeTime={r['source_write_time']}",
                       flags=["OPEN_SEMANTICS_UNVERIFIED"])
    return SC.StagedSeries(QUOTE, r["reuters"], r["isin"], "EGP", "UNKNOWN", sha, r["fetched_at_utc"], [bar],
                           basis_evidence="current quote; basis not stated", price_field="closePrice", source_url=r["source_url"], raw_verified=True,
                           notes=["current market-watch snapshot, not a historical bar", "lastPrice is not used as a close"],
                           provenance={**CL._provenance(c, root, "MATCH"), "raw_sha256": sha, "raw_file": f"raw/{sha[:2]}/{sha}.bin",
                                       "snapshot_day": c.provenance.get("day_key")})


def test_legacy_quote_series_keep_their_ids_rows_and_hashes_when_reimported_with_the_new_derivation(tmp_path, repeated):
    s = _store(tmp_path)
    legacy = _legacy_quote_series(repeated, CAP1, "AAAA.CA")
    sha = hashlib.sha256(_page_bytes()).hexdigest()
    assert legacy.series_id == "ser_" + SC.content_hash([QUOTE, "AAAA.CA", "UNKNOWN", sha, "closePrice"])[:20]    # no derivation in the id
    assert SC.put_series(s, legacy) is True
    frozen = _frozen(s, legacy.series_id)
    payload_hash = hashlib.sha256(s.conn.execute("SELECT payload FROM staged_series WHERE series_id=?", (legacy.series_id,)).fetchone()[0].encode()).hexdigest()
    out = CL.import_collection(s, repeated)
    assert out["series_inserted"] == 4 and out["series_already_present"] == 0                       # every new-identity series is added
    assert _frozen(s, legacy.series_id) == frozen                                                  # row, recorded_at, payload and bars untouched
    assert hashlib.sha256(s.conn.execute("SELECT payload FROM staged_series WHERE series_id=?", (legacy.series_id,)).fetchone()[0].encode()
                          ).hexdigest() == payload_hash
    assert json.loads(frozen[0][-2])["derivation"] == {}                       # payload column: still no derivation
    at_cap1 = [q for q in _quotes(s, ISIN_A) if q["pl"]["provenance"]["capture_id"] == CAP1]
    assert len(at_cap1) == 2 and legacy.series_id in {q["series_id"] for q in at_cap1}
    (new,) = [q for q in at_cap1 if q["series_id"] != legacy.series_id]
    assert new["pl"]["derivation"]["capture"] == CAP1 and new["fetched_at"] == FETCH[CAP1]
    assert CL.import_collection(s, repeated)["series_inserted"] == 0


def test_history_series_ids_are_unchanged_by_the_quote_derivation(tmp_path, monkeypatch):
    """The quote fix must not move any history identity. The calendar and basis determination are frozen so the id depends only on the
    adapter's history derivation. The id with market-watch snapshots present equals the id without them (the structural guard), and
    GOLDEN pins it. GOLDEN was ser_bfee827f42fccbf21eca under collection-adapter/3 (captured before the quote derivation); under /4 the
    adapter version and event_selection_sha256 are identity inputs by design, so it became ser_b56762a709b9bc0ace9a (reverting those two
    inputs reproduces the old value). It is ser_748635dfd0d3e83dc8f0 under egxlab-reparse/3, because the re-parse's EXPECTED values
    changed — a price the raw record itself shows as unusable is now expected-missing, per the collector's own rule — and the parser
    version is a derivation input by design. Nothing was weakened and no staged bar changed."""
    cal = SC.EgxCalendar(frozenset({date(2026, 1, 7)}), date(2026, 1, 1), date(2026, 12, 31), "UNVERIFIED", frozenset({date(2026, 10, 6)}))
    det = {"source": "EGX_PUBLIC_BETA", "status": "EMPIRICAL_EVENT_EVIDENCE", "meaning": "synthetic", "version": "frozen-1"}
    monkeypatch.setattr(SC.EgxCalendar, "load", classmethod(lambda cls, path=None: cal))
    monkeypatch.setattr(CL, "load_basis", lambda path=None: {"EGX_PUBLIC_BETA": det, "YAHOO_CHART": {**det, "source": "YAHOO_CHART"}})
    root = tmp_path / "data"
    _egx_capture(root, "20261006T0001Z_1", ISIN_A, list(zip(SESSIONS, CLOSES)))
    plain = tmp_path / "plain"
    _egx_capture(plain, "20261006T0001Z_1", ISIN_A, list(zip(SESSIONS, CLOSES)))
    _snap_capture(root, CAP1)
    _snap_capture(root, CAP2)
    out = CL.import_collection(_store(tmp_path), root)
    (hist,) = out["history_series"]
    assert CL.ADAPTER_VERSION == "collection-adapter/4" and hist["source"] == "EGX_PUBLIC_BETA"
    assert hist["series_id"] == CL.import_collection(_store(tmp_path, "plain"), plain)["history_series"][0]["series_id"]
    # Moved from ser_b56762a709b9bc0ace9a by egxlab-reparse/3 (the re-parse's expected values changed, see the docstring above).
    assert hist["series_id"] == "ser_748635dfd0d3e83dc8f0"


def _tree(root: Path) -> dict[str, tuple]:
    """Every file and directory under ``root``: size, content hash (files) and modification time."""
    return {p.relative_to(root).as_posix(): (p.is_dir(), p.stat().st_size, None if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest(),
                                              p.stat().st_mtime_ns) for p in sorted(root.rglob("*"))} | {".": (True, 0, None, root.stat().st_mtime_ns)}


def test_reading_the_collector_folder_changes_nothing_in_it_and_opens_no_sqlite_file(tmp_path, repeated, monkeypatch):
    """Not a byte, a file, a directory or a modification time in the collector folder changes, and no SQLite file is opened there
    (the collector's own manifest database is never touched: planted decoys stay exactly as they are, with no -wal/-shm beside them)."""
    import sqlite3
    (repeated / "manifest.sqlite").write_bytes(b"not a database: the adapter must never open this")
    (repeated / "collector.lock").write_text("123", encoding="utf-8")
    s = _store(tmp_path)                                                                           # the lab's own database lives elsewhere
    before = _tree(repeated)
    opened: list[str] = []
    real_connect = sqlite3.connect

    def spy(database, *a, **k):
        opened.append(str(database))
        return real_connect(database, *a, **k)
    monkeypatch.setattr(sqlite3, "connect", spy)
    CL.import_collection(s, repeated)
    CL.import_collection(s, repeated)
    monkeypatch.setattr(sqlite3, "connect", real_connect)
    assert _tree(repeated) == before
    assert not any(repeated.as_posix() in Path(p).as_posix() for p in opened)
    assert not list(repeated.rglob("*-wal")) and not list(repeated.rglob("*-shm")) and not list(repeated.rglob("*.writer.lock"))


# fixed in core.py (raw_key keys quote derivations per capture); failed (xfail) before that change
def test_reimporting_repeated_pages_adds_no_selection_rows_and_supersedes_no_observation(tmp_path, repeated):
    s = _store(tmp_path)
    CL.import_collection(s, repeated)
    n = s.conn.execute("SELECT COUNT(*) FROM staged_series_selection").fetchone()[0]
    CL.import_collection(s, repeated)
    assert s.conn.execute("SELECT COUNT(*) FROM staged_series_selection").fetchone()[0] == n
    assert all(SC.is_current(s, q) for q in _quotes(s))
