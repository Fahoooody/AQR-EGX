"""Session evidence from two EGX market-watch snapshots of one Cairo day (scripts/research/snapshot_session_evidence.py), on
SYNTHETIC captures in the collector's own layout with raw pages in the market-watch format. No vendor data in the repository.

The comparison is evidence, never proof: every verdict is PROVISIONAL, values are read from the hash-verified raw pages (the
collector's rows.csv is only cross-checked), and an unchanged evening snapshot is reported as "no new session observed", not
as a holiday.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from datetime import date
from pathlib import Path

from egxlab.config import ROOT
from egxlab.staging.core import EgxCalendar

DAY = date(2026, 10, 6)
PROBE_AT = "2026-10-06T03:53:50+00:00"        # 06:53 Cairo
EVENING_AT = "2026-10-06T17:30:10+00:00"      # 20:30 Cairo
CSV_COLS = ["isin", "reuters", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice", "openPrice", "prevClose", "high",
            "low", "volume", "value", "trades", "raw_sha256", "fetched_at_utc"]


def _mod():
    spec = importlib.util.spec_from_file_location("snapshot_session_evidence", ROOT / "scripts" / "research" / "snapshot_session_evidence.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _item(isin: str, label: str, write: str, prev: str, close: str, trades: int, volume: int) -> dict:
    return {"isin": isin, "reuters": isin[3:7] + ".CA", "currShort": "EGP", "lastTradeDate": f"{label}T00:00:00", "writeTime": write,
            "lastPrice": float(close), "closePrice": float(close), "openPrice": float(prev), "prevClose": float(prev),
            "high": float(close), "low": float(prev), "volume": volume, "value": volume * float(close), "trades": trades}


def _capture(root: Path, name: str, fetched: str, items: list[dict], page_size: int = 2, edit_csv: dict | None = None) -> Path:
    """A collector snapshot capture: raw pages under root/raw, provenance listing every page request, and rows.csv."""
    cap = root / "captures" / name
    cap.mkdir(parents=True)
    requests, rows = [], []
    for start in range(0, len(items), page_size):
        page = items[start:start + page_size]
        payload = json.dumps({"success": True, "totalCount": len(items), "data": {"data": page}}).encode()
        sha = hashlib.sha256(payload).hexdigest()
        (root / "raw" / sha[:2]).mkdir(parents=True, exist_ok=True)
        (root / "raw" / sha[:2] / f"{sha}.bin").write_bytes(payload)
        requests.append({"url": f"https://example.invalid/market-watch?Page={start // page_size + 1}", "raw_sha256": sha,
                         "http_status": 200, "fetched_at_utc": fetched})
        rows += [{**it, "raw_sha256": sha, "fetched_at_utc": fetched} for it in page]
    for isin, changes in (edit_csv or {}).items():
        next(r for r in rows if r["isin"] == isin).update(changes)
    (cap / "provenance.json").write_text(json.dumps({"source": "egx", "kind": "snapshot", "day_key": DAY.isoformat(),
                                                     "fetched_at_utc": fetched, "requests": requests}), encoding="utf-8")
    with (cap / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return cap


A, B, C = "EGS00000A011", "EGS00000B011", "EGS00000C011"
PROBE = [_item(A, "2026-10-04", "202610051535", "10", "10.5", 40, 1000), _item(B, "2026-10-04", "202610051535", "20", "19", 12, 300),
         _item(C, "2026-10-04", "202610051535", "5", "5", 0, 0)]


def _compare(tmp_path: Path, evening: list[dict], evening_at: str = EVENING_AT, **kw) -> dict:
    m = _mod()
    before = m.load_snapshot(tmp_path, _capture(tmp_path, "probe", PROBE_AT, PROBE))
    after = m.load_snapshot(tmp_path, _capture(tmp_path, "evening", evening_at, evening, **kw))
    return m.compare(before, after, DAY, EgxCalendar.load())


def test_evening_snapshot_written_on_the_day_with_chained_prev_close_is_session_evidence(tmp_path: Path):
    evening = [_item(A, "2026-10-05", "202610061535", "10.5", "10.8", 55, 1500), _item(B, "2026-10-05", "202610061535", "19", "19.4", 8, 200),
               _item(C, "2026-10-05", "202610061535", "5", "5", 0, 0)]
    r = _compare(tmp_path, evening)
    cls = {i["isin"]: i["class"] for i in r["instruments"]}
    assert cls == {A: "ADVANCED_TO_DAY", B: "ADVANCED_TO_DAY", C: "ADVANCED_TO_DAY_NO_TRADES"}
    assert r["verdict"] == "SESSION_OBSERVED" and r["status"] == "PROVISIONAL"
    # the real calendar lists 6 Oct as uncertain and is not VERIFIED: both reasons are carried
    assert any("uncertain session status on 2026-10-06" in x for x in r["provisional_because"])
    assert any(x.startswith("calendar ") for x in r["provisional_because"])
    # the source's own label is reported as given (one session behind writeTime here), never shifted
    assert r["after"]["label_pairs"] == {"2026-10-05 / 2026-10-06": 3} and r["before"]["label_pairs"] == {"2026-10-04 / 2026-10-05": 3}


def test_unchanged_evening_snapshot_is_no_new_session_observed_not_a_holiday(tmp_path: Path):
    r = _compare(tmp_path, [dict(i) for i in PROBE])
    assert {i["class"] for i in r["instruments"]} == {"UNCHANGED"}
    assert r["verdict"] == "NO_NEW_SESSION_OBSERVED" and r["status"] == "PROVISIONAL"
    assert any("not refreshed" in x for x in r["caveats"]) and "HOLIDAY" not in json.dumps(r).upper()


def test_broken_prev_close_chain_or_missing_instrument_gives_mixed_evidence(tmp_path: Path):
    evening = [_item(A, "2026-10-05", "202610061535", "10.5", "10.8", 55, 1500),
               _item(B, "2026-10-05", "202610061535", "18", "19.4", 8, 200)]          # prevClose 18 is not the probe's close 19
    r = _compare(tmp_path, evening)
    cls = {i["isin"]: i["class"] for i in r["instruments"]}
    assert cls == {A: "ADVANCED_TO_DAY", B: "ADVANCED_CHAIN_BREAK", C: "MISSING_AFTER"}
    assert r["verdict"] == "MIXED" and r["counts"]["ADVANCED_CHAIN_BREAK"] == 1


def test_values_come_from_hash_verified_raw_pages_and_csv_edits_are_flagged(tmp_path: Path):
    m = _mod()
    cap = _capture(tmp_path, "probe", PROBE_AT, PROBE, edit_csv={B: {"closePrice": "99"}})
    s = m.load_snapshot(tmp_path, cap)
    assert [p["check"] for p in s["pages"]] == ["MATCH", "MATCH"] and s["total_count"] == 3
    assert s["records"][B]["closePrice"] == 19.0                                       # the raw value, not the edited CSV
    assert s["csv_mismatches"] == [{"isin": B, "field": "closePrice", "csv": "99", "raw": 19.0}]
    # a tampered raw page is not used, and the snapshot is marked incomplete
    sha = s["pages"][1]["raw_sha256"]
    (tmp_path / "raw" / sha[:2] / f"{sha}.bin").write_bytes(b'{"tampered": true}')
    t = m.load_snapshot(tmp_path, cap)
    assert t["pages"][1]["check"] == "MISMATCH" and C not in t["records"] and t["complete"] is False


def test_incomplete_raw_or_an_evening_snapshot_taken_before_publication_gives_no_verdict(tmp_path: Path):
    evening = [_item(A, "2026-10-05", "202610061535", "10.5", "10.8", 55, 1500)]
    early = _compare(tmp_path, evening, evening_at="2026-10-06T09:00:00+00:00")       # 12:00 Cairo, before close + publish lag
    assert early["verdict"] == "NOT_APPLICABLE" and any("publication" in x for x in early["why_not_applicable"])
    m = _mod()
    b = m.load_snapshot(tmp_path, tmp_path / "captures" / "probe")
    b["complete"] = False
    r = m.compare(b, m.load_snapshot(tmp_path, tmp_path / "captures" / "evening"), DAY, EgxCalendar.load())
    assert r["verdict"] == "NOT_APPLICABLE" and any("incomplete" in x for x in r["why_not_applicable"])


def test_public_summary_carries_counts_and_identifiers_but_no_prices(tmp_path: Path):
    evening = [_item(A, "2026-10-05", "202610061535", "10.5", "10.8", 55, 1500), _item(B, "2026-10-05", "202610061535", "19", "19.4", 8, 200),
               _item(C, "2026-10-05", "202610061535", "5", "5", 0, 0)]
    m = _mod()
    pub = m.public_summary(_compare(tmp_path, evening))
    text = json.dumps(pub)
    assert pub["verdict"] == "SESSION_OBSERVED" and pub["isins_by_class"]["ADVANCED_TO_DAY"] == [A, B]
    assert "10.8" not in text and "closePrice" not in text and "instruments" not in pub
