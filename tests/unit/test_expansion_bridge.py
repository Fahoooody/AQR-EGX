"""Read-only bridge from the expansion package into a separate review home. Synthetic package only (built here), no
network, no real package files. Each control is a counterexample that must be refused, plus the positive control."""
from __future__ import annotations

import csv
import hashlib
import json
import socket
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.staging import expansion as X
from egxlab.staging.core import bars_of, series_rows

IMPL = "f" * 64


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _write(p: Path, data: bytes | str) -> str:
    p.parent.mkdir(parents=True, exist_ok=True)
    b = data.encode("utf-8") if isinstance(data, str) else data
    p.write_bytes(b)
    return _sha(b)


ROWS = ("date,date_utc,epoch,open,high,low,close,adj_close,volume,row_notes\n"
        "2026-01-04,2026-01-04,1,10,11,9,10.5,9.9,100,\n"
        "2026-01-05,2026-01-05,2,10.5,12,10,11.25,10.6,120,\n"
        "2026-01-06,2026-01-06,3,,,,,,0,no_close\n")
EVENTS = ("date,kind,amount,numerator,denominator,split_ratio,provenance,record_status,note\n"
          "2026-01-05,dividend,0.5,,,,provider_stated_unverified,provider_stated,\n")


def make_package(root: Path, symbols: dict[str, dict]) -> Path:
    """symbols: {symbol: {isin, master_ccy, meta_ccy, grant, observations, drop_meta, in_master, mirror}}"""
    root.mkdir(parents=True, exist_ok=True)
    led = sqlite3.connect(root / "ledger.tmp")
    led.execute("CREATE TABLE derivations (derivation_id TEXT, raw_sha256 TEXT, rows_sha256 TEXT, meta_sha256 TEXT, "
                "events_sha256 TEXT, integrity TEXT)")
    led.execute("CREATE TABLE observations (observed_at_utc TEXT, url TEXT, status INTEGER, sha256 TEXT)")
    entries, master, acceptance = [], [], []
    for sym, o in symbols.items():
        raw = json.dumps({"chart": sym}).encode()
        raw_sha = _sha(raw)
        _write(root / "data" / "raw" / raw_sha[:2] / f"{raw_sha}.bin", raw)
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
        obs = o.get("observations", ["2026-10-06T18:00:00+00:00"])
        _write(root / "data" / "raw" / raw_sha[:2] / f"{raw_sha}.meta.json",
               json.dumps({"url": url, "observed_at_utc": obs[0], "status": 200, "content_sha256": raw_sha}))
        for t in obs[1:]:                     # the same bytes captured again on a later date
            led.execute("INSERT INTO observations VALUES (?,?,?,?)", (t, url, 200, raw_sha))
        did = f"D_{sym.replace('.', '_')}"
        d = root / "data" / "captures" / "derivations" / did
        meta = {"currency": o.get("meta_ccy", "EGP"), "symbol": sym, "raw_sha256": raw_sha, "derivation_id": did,
                "parser_version": "yahoo_chart_parser/3.0.0", "price_basis": "UNKNOWN", "adjustment_basis": "UNKNOWN"}
        for k in o.get("drop_meta", []):
            meta.pop(k)
        rs = _write(d / "rows.csv", o.get("rows", ROWS))
        ms = _write(d / "meta.json", json.dumps(meta))
        es = _write(d / "corporate_actions.csv", EVENTS)
        led.execute("INSERT INTO derivations VALUES (?,?,?,?,?,?)", (did, raw_sha, rs, ms, es, "verified"))
        rows_path = d / "rows.csv"
        if o.get("mirror"):                   # index points at a convenience mirror instead of the derivation
            rows_path = root / "data" / "captures" / f"yahoo_{sym}" / "rows.csv"
            _write(rows_path, ROWS)
        entries.append({"security": sym, "logical_key": f"yahoo:{sym}", "selected_derivation_id": did,
                        "authoritative_rows_path": str(rows_path), "authoritative_events_path": str(d / "corporate_actions.csv"),
                        "authoritative_meta_path": str(d / "meta.json"), "rows_sha256": rs, "n_rows": 3, "raw_sha256": raw_sha,
                        "impl_fingerprint": IMPL, "impl_fingerprint_matches_current": True,
                        "replayable_by_current_implementation": True})
        if o.get("in_master", True):
            master.append({"instrument_id": o["isin"], "isin": o["isin"], "primary_ticker": sym, "name_en": sym, "name_ar": "",
                           "currency": "", "currency_code": o.get("master_ccy", "EGP"), "instrument_type": "equity",
                           "exchange": "EGX", "listing_status": "current_snapshot_only", "sector": "", "market_code": "",
                           "identity_confidence": "HIGH", "identity_evidence": "test", "first_observed_utc": "",
                           "source": "synthetic registry", "admission": "RESEARCH_ONLY", "limitations": ""})
        grant = o.get("grant", True)
        acceptance.append({"security": sym, "source": "yahoo_chart", "acceptance": {
            "close_only_descriptive": {"allowed": grant, "reasons": [] if grant else ["not granted"]}}})
    led.commit()
    led.close()
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "ledger.tmp").replace(root / "data" / "ledger.sqlite")
    _write(root / "verification" / "derivation_index.json", json.dumps({"n_symbols": len(entries), "entries": entries}))
    _write(root / "verification" / "acceptance_by_use.json", json.dumps({"entries": acceptance}))
    sm = root / "data" / "security_master" / "securities.csv"
    sm.parent.mkdir(parents=True, exist_ok=True)
    with open(sm, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(master[0].keys()) if master else ["primary_ticker", "isin"])
        w.writeheader()
        w.writerows(master)
    return root


def tree_hashes(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): _sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the bridge must not open network connections")
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def review(tmp_path):
    s = Store.open(tmp_path / "review" / "egxlab.sqlite")
    yield s
    s.close()


def test_only_verified_close_prices_are_staged_and_every_counterexample_is_refused(tmp_path, review, no_network):
    pkg = make_package(tmp_path / "pkg", {
        "GOOD.CA": {"isin": "EGS000000001"},
        "CCYX.CA": {"isin": "EGS000000002", "master_ccy": "USD", "meta_ccy": "EGP"},
        "NOID.CA": {"isin": "EGS000000003", "in_master": False},
        "NOMETA.CA": {"isin": "EGS000000004", "drop_meta": ["currency"]},
        "MIRR.CA": {"isin": "EGS000000005", "mirror": True},
        "NOGRANT.CA": {"isin": "EGS000000006", "grant": False},
    })
    before = tree_hashes(pkg)
    out = X.import_package(review, pkg)
    codes = {r["symbol"]: r["code"] for r in out["rejected"]}
    assert codes == {"CCYX.CA": "CURRENCY_MISMATCH", "NOID.CA": "IDENTITY_UNRESOLVED", "NOMETA.CA": "METADATA_MISSING",
                     "MIRR.CA": "OUTSIDE_SELECTED_DERIVATION", "NOGRANT.CA": "USE_NOT_GRANTED"}
    (row,) = series_rows(review)
    assert (row["source_symbol"], row["isin"], row["price_basis"], row["admission"]) == (
        "GOOD.CA", "EGS000000001", "UNKNOWN", "RESEARCH_ONLY")
    assert json.loads(row["fields"]) == ["close"]
    bars = bars_of(review, row["series_id"])
    assert [(b["session"], b["close"], b["open"], b["high"], b["low"], b["volume"]) for b in bars] == [
        ("2026-01-04", "10.5", None, None, None, None), ("2026-01-05", "11.25", None, None, None, None)]   # no invented OHLC
    meta = json.loads(row["payload"])
    assert all(not a["applied"] for a in meta["provider_actions"])                 # provider events kept, never applied
    assert tree_hashes(pkg) == before                                               # the package is untouched


def test_a_changed_file_outside_the_selected_derivation_hash_is_refused(tmp_path, review):
    pkg = make_package(tmp_path / "pkg", {"GOOD.CA": {"isin": "EGS000000001"}})
    rows = next((pkg / "data" / "captures" / "derivations").rglob("rows.csv"))
    rows.write_text(ROWS.replace("11.25", "12.25"), encoding="utf-8")
    out = X.import_package(review, pkg)
    assert out["rejected"][0]["code"] == "HASH_MISMATCH" and not series_rows(review)


@pytest.mark.parametrize("rows", [ROWS.replace("11.25", "0"), ROWS.replace("11.25", "-1"), ROWS.replace("11.25", "nan"),
                                  ROWS.replace("11.25", "1e999"), ROWS.replace("11.25", "abc"),
                                  ROWS.replace("2026-01-06,2026-01-06,3,,,,,,0,no_close", "2026-01-05,2026-01-05,3,,,,11.5,,0,")])
def test_a_history_with_an_impossible_or_duplicated_close_is_refused_whole(tmp_path, review, rows):
    pkg = make_package(tmp_path / "pkg", {"BAD.CA": {"isin": "EGS000000009", "rows": rows}})
    out = X.import_package(review, pkg)
    assert [r["code"] for r in out["rejected"]] == ["INVALID_CLOSES"] and not series_rows(review)


def test_corrupt_raw_bytes_are_refused(tmp_path, review):
    pkg = make_package(tmp_path / "pkg", {"GOOD.CA": {"isin": "EGS000000001"}})
    blob = next((pkg / "data" / "raw").rglob("*.bin"))
    blob.write_bytes(blob.read_bytes() + b" ")
    assert X.import_package(review, pkg)["rejected"][0]["code"] == "RAW_HASH_MISMATCH"


def test_repeat_captures_stay_distinct_and_reimport_is_idempotent(tmp_path, review):
    pkg = make_package(tmp_path / "pkg", {"GOOD.CA": {"isin": "EGS000000001", "observations": [
        "2026-10-06T18:00:00+00:00", "2026-10-07T18:00:00+00:00"]}})
    first = X.import_package(review, pkg)
    obs = review.conn.execute("SELECT fetched_at, content_hash FROM observations ORDER BY fetched_at").fetchall()
    assert first["observations_new"] == 2 and len(obs) == 2 and obs[0][1] == obs[1][1] and obs[0][0] != obs[1][0]
    again = X.import_package(review, pkg)
    assert (again["staged_new"], again["unchanged"], again["observations_new"]) == (0, 1, 0)
    assert len(series_rows(review)) == 1


def test_a_production_home_is_refused(tmp_path):
    from egxlab.pipeline import DailyReport

    pkg = make_package(tmp_path / "pkg", {"GOOD.CA": {"isin": "EGS000000001"}})
    s = Store.open(tmp_path / "prod" / "egxlab.sqlite")
    rep = DailyReport(report_id="rep_x", run_id="run_x", as_of_session="2026-01-05",
                      issued_at=datetime(2026, 1, 5, tzinfo=timezone.utc), mode="real", origin=C.Origin.REAL, body={},
                      numeric_hash="h")
    with s.tx():
        s.put(rep, id_field="report_id")
    with pytest.raises(PermissionError, match="separate review home"):
        X.import_package(s, pkg)
    assert not series_rows(s)
    s.close()


def test_the_review_decision_comes_from_the_existing_gates_not_the_package(tmp_path, review):
    pkg = make_package(tmp_path / "pkg", {"GOOD.CA": {"isin": "EGS000000001"}})
    X.import_package(review, pkg)
    d = X.review_decision(review, now=datetime(2026, 10, 7, tzinfo=timezone.utc), out_dir=tmp_path / "decisions")
    u = d["uses"]
    assert d["series"] == 1 and u["recommendation"]["admitted"] == 0 and u["research_ohlc"]["decision"] == "NOT_ALLOWED"
    assert u["research_close_only"]["decision_counts"]["SUITABLE_LIMITED"] == 0   # basis not established on its own data
    assert sorted(p.suffix for p in (tmp_path / "decisions").iterdir()) == [".json", ".md"]
