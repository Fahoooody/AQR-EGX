"""Session evidence from two EGX market-watch snapshots of one Cairo day (scripts/research/snapshot_session_evidence.py), on
SYNTHETIC captures in the collector's own layout with raw pages in the market-watch format. No vendor data in the repository.

The comparison is evidence, never proof: every verdict is PROVISIONAL, values are read from the hash-verified raw pages (the
collector's rows.csv is only cross-checked), an unchanged evening snapshot is reported as "no new session observed", not as a
holiday, and session-activity evidence is reported apart from individual instruments' anomalies. The counterexamples of the
review of 00b2dd3 (C:/Users/mofah/Documents/ChatGPT/AQR/outputs/collector_review_00b2dd3/snapshot_edges.py) and of the review of
99f5183 (collector_review_99f5183/review_edges.py: invalid activity values, writer time after the page observation) are tests here.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from dataclasses import replace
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


def _snap(records: list[dict], fetched: str) -> dict:
    """An already-loaded snapshot (complete, verified), as load_snapshot returns it."""
    return {"capture": fetched, "fetched_at_utc": fetched, "fetched_at_cairo": None, "pages": [], "total_count": len(records),
            "records": {r["isin"]: r for r in records}, "complete": True, "problems": [], "csv_mismatches": [], "label_pairs": {}}


def _pair(before: dict, after: dict) -> dict:
    return _mod().compare(_snap([before], PROBE_AT), _snap([after], EVENING_AT), DAY, EgxCalendar.load())


def _rec(write: str | None, **values) -> dict:
    """The reviewer's record: every trading number 10 unless overridden."""
    return {"isin": A, "reuters": "SYN.CA", "currShort": "EGP", "lastTradeDate": "2026-10-04", "writeTime": write, "lastPrice": 10,
            "closePrice": 10, "openPrice": 10, "prevClose": 10, "high": 10, "low": 10, "volume": 1000, "value": 10000, "trades": 12, **values}


def test_evening_snapshot_with_chained_prices_and_new_activity_is_fresh_activity_evidence(tmp_path: Path, monkeypatch):
    evening = [_item(A, "2026-10-05", "202610061535", "10.5", "10.8", 55, 1500), _item(B, "2026-10-05", "202610061535", "19", "19.4", 8, 200),
               _item(C, "2026-10-05", "202610061535", "5", "5", 0, 0)]
    r = _compare(tmp_path, evening)
    cls = {i["isin"]: i["class"] for i in r["instruments"]}
    # C did not trade and its numbers are identical: only its label and writer timestamp moved, which says nothing
    assert cls == {A: "ADVANCED_TO_DAY", B: "ADVANCED_TO_DAY", C: "METADATA_ONLY"}
    assert r["verdict"] == "FRESH_ACTIVITY_OBSERVED" and r["status"] == "PROVISIONAL"
    assert r["session_activity"]["instruments_with_fresh_activity"] == 2 and r["session_activity"]["instruments_compared"] == 3
    assert next(i for i in r["instruments"] if i["isin"] == C)["changed_fields"] == ["lastTradeDate", "writeTime"]
    # the shipped calendar has no uncertain rows but is not VERIFIED: still PROVISIONAL, with no uncertain reason
    assert not any("uncertain" in x for x in r["provisional_because"])
    assert any(x.startswith("calendar ") for x in r["provisional_because"])
    # a calendar listing 6 Oct as uncertain carries both reasons
    unc = replace(EgxCalendar.load(), verification="CONFLICT", uncertain=frozenset({date(2026, 10, 6)}))
    monkeypatch.setattr(EgxCalendar, "load", classmethod(lambda cls, path=None: unc))
    r2 = _compare(tmp_path / "unc", evening)
    assert any("uncertain session status on 2026-10-06" in x for x in r2["provisional_because"])
    assert any(x.startswith("calendar ") for x in r2["provisional_because"])
    # the source's own label is reported as given (one session behind writeTime here), never shifted
    assert r["after"]["label_pairs"] == {"2026-10-05 / 2026-10-06": 3} and r["before"]["label_pairs"] == {"2026-10-04 / 2026-10-05": 3}


def test_unchanged_evening_snapshot_is_no_new_session_observed_not_a_holiday(tmp_path: Path):
    r = _compare(tmp_path, [dict(i) for i in PROBE])
    assert {i["class"] for i in r["instruments"]} == {"UNCHANGED"}
    assert r["verdict"] == "NO_NEW_SESSION_OBSERVED" and r["status"] == "PROVISIONAL"
    assert any("not refreshed" in x for x in r["caveats"]) and "HOLIDAY" not in json.dumps(r).upper()


def test_chain_break_and_absence_are_reported_apart_from_session_activity(tmp_path: Path):
    evening = [_item(A, "2026-10-05", "202610061535", "10.5", "10.8", 55, 1500),
               _item(B, "2026-10-05", "202610061535", "18", "19.4", 8, 200)]          # prevClose 18 is not the probe's close 19
    r = _compare(tmp_path, evening)
    cls = {i["isin"]: i["class"] for i in r["instruments"]}
    assert cls == {A: "ADVANCED_TO_DAY", B: "ADVANCED_CHAIN_BREAK", C: "ABSENT_AFTER"}
    # one instrument's anomaly does not refute the activity seen elsewhere; both are reported
    assert r["verdict"] == "FRESH_ACTIVITY_OBSERVED"
    assert r["not_counted_as_fresh_activity"] == {"ADVANCED_CHAIN_BREAK": 1, "ABSENT_AFTER": 1}
    # market-watch membership is an observed source set of unverified completeness; absence is never a delisting
    assert r["source_set"]["completeness"].startswith("UNVERIFIED") and r["source_set"]["absent_after"] == 1
    absent = next(i for i in r["instruments"] if i["isin"] == C)
    assert "not evidence of delisting" in absent["why"] and not any("DELIST" in i["class"] for i in r["instruments"])


def test_review_counterexamples_without_prerequisites_are_not_session_evidence():
    """Review of 00b2dd3 (snapshot_edges.py): each of these was ADVANCED_TO_DAY / SESSION_OBSERVED."""
    # 1. earlier close and later previous close both missing: no price chain can be claimed
    r1 = _pair(_rec("202610051535", closePrice=None), _rec("202610061535", prevClose=None))
    assert r1["instruments"][0]["class"] == "INSUFFICIENT_EVIDENCE" and "price chain" in r1["instruments"][0]["why"]
    # 2. earlier writeTime missing: no chronology can be claimed
    r2 = _pair(_rec(None), _rec("202610061535"))
    assert r2["instruments"][0]["class"] == "INSUFFICIENT_EVIDENCE" and "writeTime" in r2["instruments"][0]["why"]
    # 3. only the writer timestamp changes: metadata updated, not fresh trades
    r3 = _pair(_rec("202610051535"), _rec("202610061535"))
    assert r3["instruments"][0]["class"] == "METADATA_ONLY" and r3["instruments"][0]["changed_fields"] == ["writeTime"]
    assert (r1["verdict"], r2["verdict"], r3["verdict"]) == ("INSUFFICIENT_EVIDENCE", "INSUFFICIENT_EVIDENCE", "NO_NEW_SESSION_OBSERVED")
    # a non-positive chain price or an unparseable timestamp is no better than a missing one
    assert _pair(_rec("202610051535", closePrice=0), _rec("202610061535", prevClose=0, closePrice=11))["instruments"][0]["class"] == "INSUFFICIENT_EVIDENCE"
    assert _pair(_rec("garbage"), _rec("202610061535", closePrice=11))["instruments"][0]["class"] == "INSUFFICIENT_EVIDENCE"
    assert _pair(_rec("202610051535", closePrice=11), _rec("202610061535", prevClose=11, closePrice=12, trades=None)
                 )["instruments"][0]["class"] == "INSUFFICIENT_EVIDENCE"                      # no trade count: no activity claim


def test_genuine_session_with_coincidentally_equal_numbers_still_counts_and_changed_fields_are_recorded():
    # close moved and the reference chained; volume, value and trades happen to repeat: still fresh activity
    r = _pair(_rec("202610051535", closePrice=11), _rec("202610061535", lastTradeDate="2026-10-05", prevClose=11, closePrice=12))
    i = r["instruments"][0]
    assert i["class"] == "ADVANCED_TO_DAY" and r["verdict"] == "FRESH_ACTIVITY_OBSERVED"
    assert i["changed_fields"] == ["lastTradeDate", "writeTime", "closePrice", "prevClose"]
    # the reference rolled forward but every activity number repeats: a rollover, not fresh activity
    roll = _pair(_rec("202610051535", closePrice=11, prevClose=10), _rec("202610061535", closePrice=11, prevClose=11))
    assert roll["instruments"][0]["class"] == "ADVANCED_ACTIVITY_UNCHANGED" and roll["verdict"] == "ROLLOVER_WITHOUT_FRESH_ACTIVITY"
    idle = _pair(_rec("202610051535", closePrice=11, trades=0), _rec("202610061535", closePrice=11, prevClose=11, trades=0))
    assert idle["instruments"][0]["class"] == "ADVANCED_TO_DAY_NO_TRADES"


def _captured_pair(tmp_path: Path, name: str, before: dict, after: dict) -> dict:
    """Complete, hash-verified single-record captures (the setup of review_edges.py in collector_review_99f5183)."""
    m, case = _mod(), tmp_path / name
    b = m.load_snapshot(case, _capture(case, "before", PROBE_AT, [before]))
    a = m.load_snapshot(case, _capture(case, "after", EVENING_AT, [after]))
    assert b["complete"] and a["complete"] and not b["csv_mismatches"] and not a["csv_mismatches"]
    return m.compare(b, a, DAY, EgxCalendar.load())


def test_activity_needs_a_change_between_valid_numbers_not_a_missing_or_invalid_value(tmp_path: Path):
    """Review of 99f5183, finding 1: a value that disappears, turns negative or malformed, or a fractional trade count, was
    counted as fresh activity. Raw changed_fields are kept; qualifying activity changes are listed separately."""
    before = _rec("202610051535")
    for name, after, bad in (("missing_volume", _rec("202610061535", volume=None), "volume"),
                             ("negative_volume", _rec("202610061535", volume=-1), "volume"),
                             ("malformed_high", _rec("202610061535", high="not-a-price"), "high"),
                             ("fractional_trades", _rec("202610061535", trades=0.5), "trades")):
        r = _captured_pair(tmp_path, name, before, after)
        i = r["instruments"][0]
        assert i["class"] == "INSUFFICIENT_EVIDENCE" and r["verdict"] == "INSUFFICIENT_EVIDENCE", name
        assert i["changed_fields"] == ["writeTime", bad] and i["activity_changes"] == [], name
        assert any(x.startswith(bad + ":") for x in i["invalid_values"]), name
    # control: a change between two valid numbers is fresh activity, and repeated valid values do not stop it
    ok = _captured_pair(tmp_path, "control", before, _rec("202610061535", volume=1001))
    assert ok["instruments"][0]["class"] == "ADVANCED_TO_DAY" and ok["instruments"][0]["activity_changes"] == ["volume"]
    assert ok["verdict"] == "FRESH_ACTIVITY_OBSERVED"
    # a valid change still counts when another field turns invalid; the invalid field is recorded, not used
    mixed = _pair(before, _rec("202610061535", volume=1001, high="not-a-price"))["instruments"][0]
    assert mixed["class"] == "ADVANCED_TO_DAY" and mixed["activity_changes"] == ["volume"]
    assert mixed["invalid_values"] == ["high: later 'not-a-price' is not a finite positive price"]


def test_writer_time_after_the_page_observation_withholds_activity_and_the_timezone_is_an_assumption(tmp_path: Path):
    """Review of 99f5183, finding 2: a writer time of 23:59 on a page observed at 20:30 Cairo was accepted."""
    r = _captured_pair(tmp_path, "future_writer", _rec("202610051535"), _rec("202610062359", volume=1001))
    i = r["instruments"][0]
    assert i["class"] == "CHRONOLOGY_CONTRADICTED" and r["verdict"] == "INSUFFICIENT_EVIDENCE"
    assert "after the page was observed" in i["why"]
    assert i["after"]["writeTime"] == "202610062359" and i["after"]["writer_time_assumed_cairo"].startswith("2026-10-06T23:59:00")
    assert i["after"]["observed_at_utc"] == EVENING_AT                                   # the record's own raw page
    assert "ASSUMED" in r["chronology"]["writer_timezone"] and "no clock tolerance" in r["chronology"]["tolerance"]
    # an earlier snapshot written after it was observed is contradictory too
    early = _pair(_rec("202610060700"), _rec("202610061535", volume=1001))["instruments"][0]
    assert early["class"] == "CHRONOLOGY_CONTRADICTED"
    # an observation inside the writer's minute cannot be ordered: unverifiable, withheld
    same_minute = _pair(_rec("202610051535"), _rec("202610062030", volume=1001))["instruments"][0]
    assert same_minute["class"] == "INSUFFICIENT_EVIDENCE" and "cannot be ordered" in same_minute["why"]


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
    assert pub["verdict"] == "FRESH_ACTIVITY_OBSERVED" and pub["isins_by_class"]["ADVANCED_TO_DAY"] == [A, B]
    assert pub["changed_field_counts_by_class"]["METADATA_ONLY"] == {"lastTradeDate": 1, "writeTime": 1}
    assert "10.8" not in text and "instruments" not in pub and '"closePrice": 10' not in text
