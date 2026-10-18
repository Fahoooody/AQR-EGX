"""Deterministic, recorded corporate-action event-source selection (policy ``event-source/1``) for staged research eligibility.

Owner decision: quarantined captures must not supply corporate-action events used to establish research eligibility (they stay
available for explicitly labelled diagnostics), and missing acceptable evidence is an UNRESOLVED result, never an empty event
list read as "no actions". Synthetic captures from the collection-adapter fixtures; no vendor data.
"""
from __future__ import annotations

import json

import pytest

from egxlab.staging import collection as CL
from egxlab.staging import core as SC
from egxlab.staging import matrix as MX
from tests.unit.test_collection_adapter import (CLOSES, ISIN_A, SESSIONS, _egx_capture, _matrix, _row, _store, _yahoo_capture)

A = list(zip(SESSIONS, CLOSES))
EGX = "20261006T0001Z_1"
SPLIT = ("2026-09-08", 2, 1)
EARLY, LATE = "2026-10-05T03:00:00+00:00", "2026-10-06T03:00:00+00:00"


@pytest.fixture(autouse=True)
def _few_sessions(monkeypatch):
    monkeypatch.setattr(MX, "MIN_RESEARCH_SESSIONS", 5)          # so the event evidence is the only thing that can fail the series


def _root(tmp_path, *yahoo, name="data"):
    """EGX history of A plus Yahoo captures given as (folder name, splits, kwargs for _yahoo_capture)."""
    root = tmp_path / name
    _egx_capture(root, EGX, ISIN_A, A)
    for n, splits, kw in yahoo:
        _yahoo_capture(root, n, ISIN_A, A[:-2] if "closes" not in kw else kw.pop("closes"), splits, currency="EGP", **kw)
    return root


def _import(tmp_path, root, home="home"):
    s = _store(tmp_path, home)
    CL.import_collection(s, root)
    return s


def _egx_prov(s) -> dict:
    ser = next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")
    return json.loads(ser["payload"])["provenance"]


def _egx_series(s) -> dict:
    return json.loads(next(r for r in SC.series_rows(s, ISIN_A) if r["source"] == "EGX_PUBLIC_BETA")["payload"])


def _sel(s) -> dict:
    return _egx_prov(s)["event_selection"]


def _unresolved(s, status):
    prov = _egx_prov(s)
    assert prov["basis_status"] == "EVENT_EVIDENCE_UNRESOLVED" and prov["event_selection"]["status"] == status
    assert prov["event_drop_tests"] == []                                  # no eligibility test ran on any event
    r = _row(_matrix(s), ISIN_A)
    assert r["research_close_only"] == "NOT_SUITABLE" and r["basis_status"] == "EVENT_EVIDENCE_UNRESOLVED"
    assert any(status in x for x in r["reasons"]["research_close_only"])   # the matrix names the selection status
    return prov


# --------------------------------------------------------------------------- 1. order never decides
def test_selection_does_not_depend_on_folder_order(tmp_path, monkeypatch):
    # folder order (names) and fetch order disagree: the capture named first was fetched LAST
    root = _root(tmp_path, ("20261006T0002Z_a", [SPLIT], {"clean": True, "fetched": LATE}),
                 ("20261006T0003Z_b", [SPLIT], {"clean": True, "fetched": EARLY, "closes": A[:-1]}))
    s1 = _import(tmp_path, root, "h1")
    real = CL.iter_captures
    monkeypatch.setattr(CL, "iter_captures", lambda r: iter(reversed(list(real(r)))))
    s2 = _import(tmp_path, root, "h2")
    p1, p2 = _egx_prov(s1), _egx_prov(s2)
    assert p1["event_selection"] == p2["event_selection"] and p1["basis_status"] == p2["basis_status"] == "EVENT_CONSISTENT"
    assert p1["event_selection"]["status"] == "SELECTED" and p1["event_selection"]["selected_capture_id"] == "20261006T0002Z_a"  # latest fetch
    assert [c["capture_id"] for c in p1["event_selection"]["candidates"]] == ["20261006T0003Z_b", "20261006T0002Z_a"]
    ids = lambda s: sorted(r["series_id"] for r in SC.series_rows(s, ISIN_A))        # noqa: E731
    assert ids(s1) == ids(s2)


def test_pure_selection_ignores_candidate_list_order():
    def cand(cid, fetched, events):
        return {"capture_id": cid, "raw_sha256": cid * 4, "fetched_at_utc": fetched, "acceptable": True, "reasons": [], "events": events}
    ev = [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1}]
    cs = [cand("b", LATE, ev), cand("a", LATE, ev), cand("c", EARLY, ev)]
    r1, r2 = CL.select_event_source(cs), CL.select_event_source(list(reversed(cs)))
    assert r1 == r2 and r1["selected_capture_id"] == "b"                     # ties on time broken by capture id
    assert [c["capture_id"] for c in r1["candidates"]] == ["c", "a", "b"] and "events" not in r1["candidates"][0]


# --------------------------------------------------------------------------- 2. quarantined vs clean
def test_quarantined_capture_cannot_establish_eligibility_but_a_clean_one_can(tmp_path):
    q = _import(tmp_path, _root(tmp_path, ("20261006T0002Z_2", [SPLIT], {}), name="dq"), "hq")
    prov = _unresolved(q, "NO_ACCEPTABLE_SOURCE")
    (cand,) = prov["event_selection"]["candidates"]
    assert cand["acceptable"] is False and cand["n_split_events"] == 1 and prov["event_selection"]["selected_capture_id"] is None
    c = _import(tmp_path, _root(tmp_path, ("20261006T0002Z_2", [SPLIT], {"clean": True}), name="dc"), "hc")
    prov = _egx_prov(c)
    assert prov["event_selection"]["status"] == "SELECTED" and prov["event_selection"]["selected_capture_id"] == "20261006T0002Z_2"
    assert prov["basis_status"] == "EVENT_CONSISTENT" and [t["result"] for t in prov["event_drop_tests"]] == ["DROP_SEEN"]
    assert _row(_matrix(c), ISIN_A)["research_close_only"] == "SUITABLE_LIMITED"


# --------------------------------------------------------------------------- 3. / 4. nothing acceptable, nothing listed
def test_no_yahoo_capture_is_no_acceptable_source_not_route_inferred(tmp_path):
    s = _import(tmp_path, _root(tmp_path))
    prov = _unresolved(s, "NO_ACCEPTABLE_SOURCE")
    assert prov["event_selection"]["candidates"] == [] and prov["event_selection"]["selected_capture_id"] is None


def test_acceptable_capture_with_no_events_is_not_read_as_no_actions(tmp_path):
    s = _import(tmp_path, _root(tmp_path, ("20261006T0002Z_2", [], {"clean": True})))
    prov = _unresolved(s, "NO_EVENTS_LISTED")
    (cand,) = prov["event_selection"]["candidates"]
    assert cand["acceptable"] is True and cand["n_split_events"] == 0


# --------------------------------------------------------------------------- 5. conflicts
@pytest.mark.parametrize("early,late", [([("2026-09-08", 2, 1)], [("2026-09-08", 3, 1)]),         # same date, different ratio
                                        ([("2026-09-08", 2, 1)], [])])                              # known to the earlier one, absent later
def test_conflicting_acceptable_sources_are_ambiguous_and_fail_closed(tmp_path, early, late):
    root = _root(tmp_path, ("20261006T0002Z_e", early, {"clean": True, "fetched": EARLY}),
                 ("20261006T0003Z_l", late, {"clean": True, "fetched": LATE, "closes": A[:-1]}))
    prov = _unresolved(_import(tmp_path, root), "AMBIGUOUS")
    (conf,) = prov["event_selection"]["conflicts"]
    assert conf["ex_date"] == "2026-09-08" and set(conf["capture_ids"]) == {"20261006T0002Z_e", "20261006T0003Z_l"}
    assert prov["event_selection"]["selected_capture_id"] is None


def test_event_after_the_earlier_fetch_is_not_a_conflict(tmp_path):
    root = _root(tmp_path, ("20261006T0002Z_e", [], {"clean": True, "fetched": "2026-09-05T03:00:00+00:00"}),
                 ("20261006T0003Z_l", [SPLIT], {"clean": True, "fetched": LATE, "closes": A[:-1]}))
    prov = _egx_prov(_import(tmp_path, root))
    sel = prov["event_selection"]
    assert sel["status"] == "SELECTED" and sel["selected_capture_id"] == "20261006T0003Z_l" and sel["conflicts"] == []
    assert sel["agreeing_capture_ids"] == ["20261006T0002Z_e", "20261006T0003Z_l"] and prov["basis_status"] == "EVENT_CONSISTENT"


# --------------------------------------------------------------------------- 6. provider identity unresolved
def test_instrument_type_mismatch_capture_is_never_acceptable(tmp_path):
    root = _root(tmp_path, ("20261006T0002Z_2", [SPLIT], {"clean": True}))
    qp = root / "captures" / "20261006T0002Z_2" / "quality.json"
    qp.write_text(json.dumps({"status": "PARSED_RESEARCH_ONLY", "flags": [], "row_count": len(A) - 2,
                              "errors": ["instrument_type_mismatch"]}), encoding="utf-8")
    prov = _unresolved(_import(tmp_path, root), "NO_ACCEPTABLE_SOURCE")
    (cand,) = prov["event_selection"]["candidates"]
    assert cand["acceptable"] is False and any("instrument_type_mismatch" in x for x in cand["reasons"])


def test_unverified_raw_is_never_acceptable(tmp_path):
    root = _root(tmp_path, ("20261006T0002Z_2", [SPLIT], {"clean": True}))
    sha = json.loads((root / "captures" / "20261006T0002Z_2" / "provenance.json").read_text())["raw_sha256"]
    CL.raw_path(root, sha).write_bytes(b"tampered")
    prov = _unresolved(_import(tmp_path, root), "NO_ACCEPTABLE_SOURCE")
    assert prov["event_selection"]["candidates"][0]["acceptable"] is False


# --------------------------------------------------------------------------- 7. diagnostics
def test_quarantined_events_are_labelled_diagnostics_and_never_change_eligibility(tmp_path):
    outs = []
    for n, splits in (("a", [SPLIT]), ("b", [("2026-09-08", 3, 1)])):
        s = _import(tmp_path, _root(tmp_path, ("20261006T0002Z_2", splits, {}), name=f"d{n}"), f"h{n}")
        prov = _egx_prov(s)
        (d,) = prov["diagnostic_event_tests"]
        assert d["label"] == "DIAGNOSTIC_ONLY: not used for eligibility" and d["capture_id"] == "20261006T0002Z_2" and d["tests"]
        r = _row(_matrix(s), ISIN_A)
        outs.append((prov["basis_status"], prov["event_drop_tests"], r["research_close_only"], r["reasons"]["research_close_only"],
                     r["masks"]["event_ex_dates"], d["tests"][0]["result"]))
    assert outs[0][:5] == outs[1][:5] and outs[0][0] == "EVENT_EVIDENCE_UNRESOLVED"
    assert outs[0][5] != outs[1][5]                                         # the diagnostics themselves differ; eligibility does not
    assert outs[0][4] == ["2026-09-08"]                                     # masks still withhold on the union of provider events


# --------------------------------------------------------------------------- 8. recorded in provenance and derivation
def test_selection_is_recorded_and_part_of_the_series_identity(tmp_path):
    assert CL.ADAPTER_VERSION == "collection-adapter/4" and CL.EVENT_SOURCE_POLICY == "event-source/1"
    ok = _import(tmp_path, _root(tmp_path, ("20261006T0002Z_2", [SPLIT], {"clean": True}), name="d1"), "h1")
    none = _import(tmp_path, _root(tmp_path, name="d2"), "h2")
    sel = _sel(ok)
    raw = json.loads((tmp_path / "d1" / "captures" / "20261006T0002Z_2" / "provenance.json").read_text())
    assert sel["policy"] == "event-source/1" and sel["status"] == "SELECTED" and sel["selected_capture_id"] == "20261006T0002Z_2"
    assert sel["selected_raw_sha256"] == raw["raw_sha256"] and sel["selected_fetched_at_utc"] == raw["fetched_at_utc"]
    assert sel["agreeing_capture_ids"] == ["20261006T0002Z_2"] and sel["conflicts"] == []
    (cand,) = sel["candidates"]
    assert cand["raw_sha256"] == raw["raw_sha256"] and cand["acceptable"] is True and cand["reasons"] == [] and cand["n_split_events"] == 1
    pa, pb = _egx_series(ok), _egx_series(none)
    assert pa["provenance"]["event_source"] != pb["provenance"]["event_source"]               # label derived from the selection
    assert pa["derivation"]["event_selection_sha256"] and pa["derivation"]["adapter"] == "collection-adapter/4"
    assert pa["derivation"]["event_selection_sha256"] != pb["derivation"]["event_selection_sha256"]


# --------------------------------------------------------------------------- review repairs: one guard per fixture
CAP = "20261006T0002Z_2"


def _q(root, q):
    (root / "captures" / CAP / "quality.json").write_text(json.dumps(q), encoding="utf-8")


def _refused(tmp_path, root, reason_part=None):
    prov = _unresolved(_import(tmp_path, root), "NO_ACCEPTABLE_SOURCE")
    (cand,) = prov["event_selection"]["candidates"]
    assert cand["acceptable"] is False and (reason_part is None or any(reason_part in x for x in cand["reasons"])), cand["reasons"]


def test_flag_only_instrument_type_mismatch_is_refused_like_the_yahoo_series_own_check(tmp_path):
    root = _root(tmp_path, (CAP, [SPLIT], {"clean": True}))
    _q(root, {"status": "PARSED_RESEARCH_ONLY", "flags": ["instrument_type_mismatch"], "row_count": len(A) - 2})
    _refused(tmp_path, root, "instrument_type_mismatch")


def test_quarantine_alone_refuses(tmp_path):
    root = _root(tmp_path, (CAP, [SPLIT], {"clean": True}))
    _q(root, {"status": "QUARANTINED", "flags": [], "row_count": len(A) - 2})
    p = root / "captures" / CAP / "rows.csv"
    p.write_text(p.read_text(encoding="utf-8").replace("PARSED_RESEARCH_ONLY", "QUARANTINED"), encoding="utf-8")
    _refused(tmp_path, root, "quarantined")


def test_unrecognised_quality_alone_refuses(tmp_path):
    root = _root(tmp_path, (CAP, [SPLIT], {"clean": True}))
    (root / "captures" / CAP / "quality.json").unlink()
    _refused(tmp_path, root, "unrecognised")


def test_contradictory_quality_alone_refuses(tmp_path):
    root = _root(tmp_path, (CAP, [SPLIT], {"clean": True}))
    _q(root, {"status": "PARSED_RESEARCH_ONLY", "flags": [], "row_count": 999})
    _refused(tmp_path, root, "contradict")


def test_raw_hash_mismatch_alone_refuses_while_the_bytes_still_parse(tmp_path):
    root = _root(tmp_path, (CAP, [SPLIT], {"clean": True}))
    sha = json.loads((root / "captures" / CAP / "provenance.json").read_text())["raw_sha256"]
    rp = CL.raw_path(root, sha)
    rp.write_bytes(rp.read_bytes() + b" ")
    _refused(tmp_path, root, "raw file")


def test_unreadable_fetch_time_alone_refuses(tmp_path):
    root = _root(tmp_path, (CAP, [SPLIT], {"clean": True}))
    pp = root / "captures" / CAP / "provenance.json"
    pp.write_text(json.dumps({**json.loads(pp.read_text()), "fetched_at_utc": "garbage"}))
    _refused(tmp_path, root, "fetch time")


def _cand(cid, fetched, events):
    return {"capture_id": cid, "raw_sha256": cid, "fetched_at_utc": fetched, "acceptable": True, "reasons": [], "events": events}


def test_event_dated_on_the_earlier_fetch_day_is_a_conflict():
    ev = [{"event_kind": "SPLIT", "date": "2026-10-05", "numerator": 2, "denominator": 1}]
    assert CL.select_event_source([_cand("e", EARLY, ev), _cand("l", LATE, [])])["status"] == "AMBIGUOUS"
    after = [{"event_kind": "SPLIT", "date": "2026-10-06", "numerator": 2, "denominator": 1}]
    assert CL.select_event_source([_cand("e", EARLY, []), _cand("l", LATE, after)])["status"] == "SELECTED"


def test_candidates_are_ordered_by_the_instant_not_the_timestamp_text():
    ev = [{"event_kind": "SPLIT", "date": "2026-09-08", "numerator": 2, "denominator": 1}]
    x, y = _cand("x", "2026-10-06T03:00:00+00:00", ev), _cand("y", "2026-10-06T05:30:00+03:00", ev)       # y is 02:30Z, earlier
    r = CL.select_event_source([x, y])
    assert [c["capture_id"] for c in r["candidates"]] == ["y", "x"] and r["selected_capture_id"] == "x"
    assert r == CL.select_event_source([y, x])


# --------------------------------------------------------------------------- masks: the conservative union is unchanged
def test_quarantined_raw_events_still_mask_while_eligibility_stays_unresolved(tmp_path):
    root = _root(tmp_path, (CAP, [SPLIT], {}))
    (root / "captures" / CAP / "events.json").write_text("[]", encoding="utf-8")       # the collector's own list is silent; the raw payload lists it
    s = _import(tmp_path, root)
    prov = _unresolved(s, "NO_ACCEPTABLE_SOURCE")
    assert prov["mask_event_dates"] == [{"capture_id": CAP, "dates": ["2026-09-08"]}]
    assert "2026-09-08" in MX.isin_event_dates(SC.series_rows(s, ISIN_A))[0]
    assert _row(_matrix(s), ISIN_A)["masks"]["event_ex_dates"] == ["2026-09-08"]


def test_ambiguous_sources_still_mask_every_listed_date(tmp_path):
    root = _root(tmp_path, ("20261006T0002Z_e", [SPLIT], {"clean": True, "fetched": EARLY}),
                 ("20261006T0003Z_l", [("2026-09-08", 3, 1)], {"clean": True, "fetched": LATE, "closes": A[:-1]}))
    s = _import(tmp_path, root)
    _unresolved(s, "AMBIGUOUS")
    assert _row(_matrix(s), ISIN_A)["masks"]["event_ex_dates"] == ["2026-09-08"]
