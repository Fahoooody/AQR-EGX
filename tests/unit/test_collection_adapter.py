"""Collector -> staging adapter (egxlab.staging.collection) and the usage matrix, on SYNTHETIC captures in the collector's own
format (no vendor data in the repository). Covers: idempotent and interrupted imports, raw hash checks, identity and currency
conflicts, source disagreement between a quote and a history, stale observations, corporate-action timing and look-ahead.
An optional check runs read-only against the owner's real collector state when it exists on this PC.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from egxlab.db.store import Store
from egxlab.staging import collection as CL
from egxlab.staging import core as SC
from egxlab.staging import matrix as MX

ISIN_A, ISIN_U, ISIN_B, ISIN_C = "EGS00000A011", "EGS00000U011", "EGS00000B011", "EGS00000C011"
FETCHED = "2026-10-06T03:52:58+00:00"
HIST_COLS = ["isin", "symbol", "currency", "date", "source_timestamp", "open", "high", "low", "close", "adj_close", "volume", "price_basis",
             "adjusted_price_basis", "record_status", "quality_flags", "admission", "source_record_index", "source_isin", "source_name",
             "timestamp_semantics", "source", "capture_id", "attempt_id", "source_url", "raw_sha256", "fetched_at_utc"]
SNAP_COLS = ["isin", "reuters", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice", "openPrice", "prevClose", "high", "low",
             "volume", "value", "trades", "source_last_trade_date", "source_write_time", "raw_sha256", "fetched_at_utc", "source_url"]


def _raw(root: Path, payload: bytes) -> str:
    sha = hashlib.sha256(payload).hexdigest()
    p = CL.raw_path(root, sha)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)
    return sha


def _capture(root: Path, name: str, prov: dict, rows: list[dict], cols: list[str], quality: dict | None = None, events: list | None = None) -> None:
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


def _hist_rows(isin: str, closes: list[tuple[str, str]], sha: str, ccy: str = "EGP", status: str = "PARSED_RESEARCH_ONLY") -> list[dict]:
    return [{"isin": isin, "symbol": "AAAA.CA", "currency": ccy, "date": d, "close": c, "volume": "1000", "record_status": status,
             "quality_flags": "[]", "source_record_index": i, "source_isin": isin, "raw_sha256": sha, "fetched_at_utc": FETCHED}
            for i, (d, c) in enumerate(closes)]


# Sun-Thu sessions 2026-07-26 .. 2026-09-14 (no listed holidays in between); a 2:1 bonus goes ex on 2026-09-08
SESSIONS = [d.isoformat() for d in (date(2026, 7, 26) + timedelta(n) for n in range(51)) if d.weekday() not in (4, 5)]
PRE = ["10", "10.2", "10.1", "10.3", "10.4"]
CLOSES = [PRE[i % 5] for i, d in enumerate(SESSIONS) if d < "2026-09-08"] + ["5.3", "5.25", "5.4", "5.5", "5.45"]


@pytest.fixture
def collector(tmp_path) -> Path:
    """A small collector state: an EGX history with a 2:1 bonus drop, a quarantined Yahoo capture with that event, a snapshot
    with one explained and one unexplained quote, an empty capture and a capture whose raw file was altered."""
    root = tmp_path / "data"
    closes = list(zip(SESSIONS, CLOSES))
    sha = _raw(root, b'{"egx": "history A"}')
    rows = _hist_rows(ISIN_A, closes, sha)
    rows.append({**rows[0], "date": "2026-10-09", "source_record_index": 99})                                        # labelled after fetch
    rows.append({**rows[0], "date": "2026-09-15", "close": "", "source_record_index": 98})                          # missing close
    _capture(root, "20261006T0001Z_1", {"source": "egx", "kind": "backfill", "isin": ISIN_A, "symbol": "AAAA.CA", "raw_sha256": sha,
                                        "fetched_at_utc": FETCHED, "url": "https://example.test/pvp?isin=A", "http_status": 200,
                                        "mapping_sha256": "m1"}, rows, HIST_COLS, {"status": "PARSED_RESEARCH_ONLY", "flags": ["close_volume_only"]})
    ysha = _raw(root, json.dumps({"chart": {"result": [{"meta": {"currency": "USD", "instrumentType": "MUTUALFUND"}}]}}).encode())
    yrows = [{**r, "open": r["close"], "high": r["close"], "low": r["close"], "adj_close": r["close"]}
             for r in _hist_rows(ISIN_A, closes[:8], ysha, status="QUARANTINED")]
    _capture(root, "20261006T0002Z_2", {"source": "yahoo", "kind": "backfill", "isin": ISIN_A, "symbol": "AAAA.CA", "raw_sha256": ysha,
                                        "fetched_at_utc": FETCHED, "url": "https://example.test/chart/AAAA.CA", "http_status": 200}, yrows, HIST_COLS,
             {"status": "QUARANTINED", "errors": ["instrument_type_mismatch"]},
             [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1}])
    _capture(root, "20261006T0003Z_3", {"source": "egx", "kind": "backfill", "isin": ISIN_U, "symbol": "UUUU.CA", "fetched_at_utc": FETCHED,
                                        "http_status": 200}, [], HIST_COLS, {"status": "QUARANTINED"})
    bad = _raw(root, b'{"egx": "history U"}')
    CL.raw_path(root, bad).write_bytes(b"tampered")
    _capture(root, "20261006T0004Z_4", {"source": "egx", "kind": "backfill", "isin": ISIN_U, "symbol": "UUUU.CA", "raw_sha256": bad,
                                        "fetched_at_utc": FETCHED, "http_status": 200}, _hist_rows(ISIN_U, closes, bad, ccy="USD"), HIST_COLS, {})
    # stray rows of another ISIN: 1 in 151 (isolated -> WARNING) vs 1 in 11 (taints the capture -> BLOCKING)
    for isin, n, name in ((ISIN_B, 150, "20261006T0006Z_6"), (ISIN_C, 10, "20261006T0007Z_7")):
        bsha = _raw(root, f'{{"egx": "history {isin}"}}'.encode())
        brows = _hist_rows(isin, [(f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "20") for i in range(n)], bsha)
        brows.append({**brows[0], "date": "2026-09-16", "isin": ISIN_U, "source_isin": ISIN_U, "source_record_index": 999})
        _capture(root, name, {"source": "egx", "kind": "backfill", "isin": isin, "symbol": "BBBB.CA", "raw_sha256": bsha,
                              "fetched_at_utc": FETCHED, "http_status": 200}, brows, HIST_COLS, {})
    ssha = _raw(root, b'{"market-watch": "page 1"}')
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


def _store(tmp_path) -> Store:
    return Store.open(tmp_path / "home" / "lab.db")


def test_import_stages_captures_with_provenance_and_rejects_bad_rows(tmp_path, collector):
    s = _store(tmp_path)
    out = CL.import_collection(s, collector)
    egx = [h for h in out["history_series"] if h["source"] == "EGX_PUBLIC_BETA" and h["isin"] == ISIN_A][0]
    assert egx["rows"] == len(SESSIONS) and egx["basis"] == "RAW" and egx["raw_verified"] is True and egx["last"] == "2026-09-14"
    rej = out["rejects"]["by_reason"]
    assert rej["date_after_fetch"] == 1 and rej["missing_or_nonpositive_close"] == 1 and rej["row_identity_mismatch"] == 2
    assert out["empty_captures"][0]["capture"] == "20261006T0003Z_3"
    ser = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")
    prov = json.loads(ser["payload"])["provenance"]
    assert prov["capture_id"] == "20261006T0001Z_1" and prov["fetched_at_utc"] == FETCHED and prov["mapping_sha256"] == "m1"
    assert prov["raw_status"] == "MATCH" and prov["quality_flags"] == ["close_volume_only"] and prov["basis_status"] == "TESTED_RAW"
    bars = SC.bars_of(s, ser["series_id"])
    assert all(b["open"] is None and b["high"] is None and b["low"] is None for b in bars)          # missing OHLC never filled
    assert bars[0]["source_date_label"].startswith("date=2026-07-26")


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
    # none of the Yahoo-only problems block the EGX history; the quote's stale label blocks only the quote
    assert [i for i in SC.issues(s, ISIN_A) if i["severity"] == "BLOCKING" and SC.issue_applies(i, egx["series_id"])] == []
    # an isolated stray row is rejected and only warned about; a capture where strays are common is blocked (scoped to it)
    (b,) = [i for i in SC.issues(s, ISIN_B) if i["kind"] == "IDENTITY"]
    (c,) = [i for i in SC.issues(s, ISIN_C) if i["kind"] == "IDENTITY"]
    assert b["severity"] == "WARNING" and json.loads(b["evidence"])["share"] == "0.0066"
    assert c["severity"] == "BLOCKING" and json.loads(c["evidence"])["share"] == "0.0909"


def test_quote_label_evidence_explained_vs_unexplained_disagreement(tmp_path, collector):
    s = _store(tmp_path)
    out = CL.import_collection(s, collector)
    ev = {e["isin"]: e for e in out["snapshot_label_evidence"][0]["instruments"]}
    assert ev[ISIN_A]["finding"] == "QUOTE_IS_SESSION_AFTER_LABEL" and ev[ISIN_A]["candidate_session"] == "2026-09-15"
    assert ev[ISIN_A]["label"] == "2026-09-14"                                                      # label kept, not shifted
    q = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA_QUOTE")
    assert q["last_session"] == "2026-09-14"
    assert ev[ISIN_U]["finding"] == "UNEXPLAINED"                                                   # prevClose 9.0 != history 5.45
    dc = [i for i in SC.issues(s, ISIN_U) if i["kind"] == "DATE_CONFLICT"]
    assert len(dc) == 1 and "series_ids" not in json.loads(dc[0]["evidence"])                       # unexplained: ISIN-wide
    assert not [i for i in SC.issues(s, ISIN_A) if i["kind"] == "DATE_CONFLICT"]


def test_corporate_action_timing_is_tested_and_masked(tmp_path, collector):
    s = _store(tmp_path)
    out = CL.import_collection(s, collector)
    egx = [h for h in out["history_series"] if h["source"] == "EGX_PUBLIC_BETA" and h["isin"] == ISIN_A][0]
    (t,) = egx["event_drop_tests"]
    before = CLOSES[SESSIONS.index("2026-09-08") - 1]
    assert t["ex_date"] == "2026-09-08" and t["result"] == "DROP_SEEN"
    assert t["close_before"] == before and t["close_on"] == "5.3" and t["daily_sigma"] < 0.04
    rows = MX.usage_matrix(s, now=datetime(2026, 9, 15, 13, tzinfo=timezone.utc), calendar=SC.EgxCalendar.load())
    r = next(x for x in rows if x["source"] == "EGX_PUBLIC_BETA" and x["isin"] == ISIN_A)
    assert r["masks"]["event_ex_dates"] == ["2026-09-08"] and r["masks"]["unexplained_jumps"] == []
    # a drop with no evidenced event is masked as an unexplained jump instead
    assert MX.masked_sessions([{"session": "a", "close": "10"}, {"session": "b", "close": "5"}], set()) == {"event_ex_dates": [], "unexplained_jumps": ["b"]}


def test_matrix_separates_capture_research_and_recommendation(tmp_path, collector, monkeypatch):
    s = _store(tmp_path)
    CL.import_collection(s, collector)
    monkeypatch.setattr(MX, "MIN_RESEARCH_SESSIONS", 5)
    rows = MX.usage_matrix(s, now=datetime(2026, 10, 6, 13, tzinfo=timezone.utc), calendar=SC.EgxCalendar.load())
    by = {(r["isin"], r["source"]): r for r in rows}
    a = by[(ISIN_A, "EGX_PUBLIC_BETA")]
    assert a["capture"] == "CAPTURED" and a["parse"] == "RAW_VERIFIED" and a["research_close_only"] == "SUITABLE_LIMITED"
    assert a["research_ohlc"] == "NOT_SUITABLE" and a["execution_backtest"] == "DISABLED" and a["recommendation"] == "NOT_ADMITTED"
    assert any(x.startswith("STALE") for x in a["reasons"]["recommendation"])                       # stale vs the expected session
    assert any("survivorship" in c for c in a["conditions"])
    y = by[(ISIN_A, "YAHOO_CHART")]
    assert y["research_close_only"] == "NOT_SUITABLE" and "ISSUE:PROVIDER_INSTRUMENT_TYPE" in y["reasons"]["research_close_only"]
    u = by[(ISIN_U, "EGX_PUBLIC_BETA")]
    assert u["research_close_only"] == "NOT_SUITABLE" and "raw payload not re-hashed" in u["reasons"]["research_close_only"]
    assert any(x.startswith("currency USD") for x in u["reasons"]["research_close_only"])
    summ = MX.summarize(rows)
    # one stray row does not block B (only its untested basis without any corporate-action source does); C's strays do
    assert "ISSUE:IDENTITY" not in by[(ISIN_B, "EGX_PUBLIC_BETA")]["reasons"]["research_close_only"]
    assert by[(ISIN_B, "EGX_PUBLIC_BETA")]["reasons"]["research_close_only"] == ["basis untested on this series and no corporate-action source for the ISIN"]
    assert "ISSUE:IDENTITY" in by[(ISIN_C, "EGX_PUBLIC_BETA")]["reasons"]["research_close_only"]
    assert summ["isins_recommendation_admitted"] == 0 and summ["isins_research_close_only"] == 1


def test_collector_state_is_never_modified(tmp_path, collector):
    before = {p: p.read_bytes() for p in collector.rglob("*") if p.is_file()}
    CL.import_collection(_store(tmp_path), collector)
    after = {p: p.read_bytes() for p in collector.rglob("*") if p.is_file()}
    assert before == after


REAL = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/egx_collection_v1/data")


@pytest.mark.skipif(not (REAL / "captures").exists(), reason="the owner's collector state is not on this machine")
def test_real_collector_state_imports_idempotently(tmp_path):
    s = _store(tmp_path)
    first = CL.import_collection(s, REAL)
    again = CL.import_collection(s, REAL)
    assert first["series_inserted"] > 0 and again["series_inserted"] == 0 and again["issues_added"] == 0
    assert all(h["raw_verified"] for h in first["history_series"])


def _bars(closes: list[str]) -> list:
    return [SC.StagedBar(date.fromisoformat(d), c) for d, c in zip(SESSIONS, closes)]


def test_event_test_discriminates_and_a_contradiction_blocks():
    # noisy series (about 3-5% daily moves): a 1.1 bonus is within ordinary moves -> INCONCLUSIVE, never DROP_SEEN
    noisy = [str(round(10 * (1.04 if i % 2 else 0.97) ** (i % 3), 3)) for i in range(len(SESSIONS))]
    (t,) = CL.event_drop_tests(_bars(noisy), [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 11, "denominator": 10}])
    assert t["result"] == "INCONCLUSIVE"
    assert CL.basis_from_tests(CL.load_basis()["EGX_PUBLIC_BETA"], [t]) == ("UNKNOWN", "ROUTE_INFERRED_RAW")
    # an adjusted-looking series (no drop at a 2:1 event) contradicts the route determination
    flat = [PRE[i % 5] for i in range(len(SESSIONS))]
    (n,) = CL.event_drop_tests(_bars(flat), [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1}])
    assert n["result"] == "NO_DROP"
    assert CL.basis_from_tests(CL.load_basis()["EGX_PUBLIC_BETA"], [n]) == ("UNKNOWN", "CONTRADICTED")
    # dividends are never tested as splits, whichever provider format they use
    assert CL.event_drop_tests(_bars(flat), [{"type": "dividend", "date": "2026-09-08"}, {"event_kind": "DIVIDEND", "date": "2026-09-08"}]) == []


def test_label_inference_requires_the_exact_next_session_and_a_consistent_history():
    cal = SC.EgxCalendar.load()
    hist = {date(2026, 9, 14): SC.StagedBar(date(2026, 9, 14), "5.45")}
    D = __import__("decimal").Decimal
    ok = CL.label_finding(date(2026, 9, 14), date(2026, 9, 15), D("5.6"), D("5.45"), D("50"), hist, cal)
    assert ok["finding"] == "QUOTE_IS_SESSION_AFTER_LABEL" and ok["history_at_candidate"] == "NOT_YET_PUBLISHED"
    skipped = CL.label_finding(date(2026, 9, 14), date(2026, 9, 16), D("5.6"), D("5.45"), D("50"), hist, cal)
    assert skipped["finding"] == "UNEXPLAINED" and "not the next session" in skipped["why"]
    lagged = {**hist, date(2026, 9, 15): SC.StagedBar(date(2026, 9, 15), "5.7")}                       # history disagrees
    assert CL.label_finding(date(2026, 9, 14), date(2026, 9, 15), D("5.6"), D("5.45"), D("50"), lagged, cal)["finding"] == "UNEXPLAINED"
    assert CL.label_finding(date(2026, 9, 14), date(2026, 9, 15), D("5.6"), D("5.45"), D("0"), hist, cal)["finding"] == "UNEXPLAINED"
    same = CL.label_finding(date(2026, 9, 14), date(2026, 9, 15), D("5.45"), D("5.45"), D("3"), hist, cal)
    assert same["finding"] == "QUOTE_EQUALS_HISTORY_AT_LABEL"                                        # unchanged price: no inference


def test_a_superseded_basis_determination_is_not_relied_on(tmp_path, collector, monkeypatch):
    s = _store(tmp_path)
    CL.import_collection(s, collector)
    egx = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")
    assert SC.basis_superseded(egx) is None
    newer = {k: {**v, "version": "2099-01-01.1"} for k, v in CL.load_basis().items()}
    monkeypatch.setattr(CL, "load_basis", lambda path=None: newer)
    assert "superseded" in SC.basis_superseded(egx)
    (d,) = SC.admission_report(s, [ISIN_A], now=datetime(2026, 9, 15, 13, tzinfo=timezone.utc), calendar=SC.EgxCalendar.load())
    assert any("superseded" in r for r in d.reasons)
