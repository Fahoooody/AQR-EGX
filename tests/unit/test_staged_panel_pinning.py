"""Pinned price inputs for staged research runs (staged-selection/1): deterministic tie handling, exact series selection,
the recorded inputs, no mixing of currencies or price bases, and replay from the recorded inputs."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from egxlab.db.store import Store
from egxlab.quant import panel as P
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import EngineResult, EngineSpec, build_panel, register, replay_panel_spec, run_experiment
from egxlab.staging.core import StagedBar, StagedSeries, put_series

NOW = datetime(2026, 10, 16, 12, tzinfo=timezone.utc)
A, B = "EGS00000A011", "EGS00000B019"


def _series(isin: str, sha: str = "a" * 64, symbol: str = "AAAA.CA", fetched: str = "2025-08-01T17:30:00+00:00",
            basis: str = "UNKNOWN", n: int = 130) -> StagedSeries:
    sessions = P.sun_thu_sessions(date(2025, 1, 5), n)
    bars = [StagedBar(session=d, close=str(round(10 + 0.01 * i, 2)), volume="100") for i, d in enumerate(sessions)]
    return StagedSeries(source="EGX_PUBLIC_BETA", source_symbol=symbol, isin=isin, currency="EGP", price_basis=basis,
                        raw_sha256=sha, fetched_at=fetched, bars=bars, raw_verified=True,
                        provenance={"basis_status": "EVENT_CONSISTENT", "parse_check": {"status": "MATCH"},
                                    "capture_id": "cap_" + sha[:4],
                                    "event_selection": {"policy": "event-source/1", "status": "SELECTED",
                                                        "selected_capture_id": "cap_" + sha[:4],
                                        "selected_raw_sha256": sha}})


def _store(tmp_path, name, *series) -> Store:
    s = Store.open(tmp_path / name / "review.sqlite")
    for x in series:
        put_series(s, x)
    return s


def _twins():
    return _series(A, "a" * 64), _series(A, "c" * 64)       # two captures of one ISIN, identical in every ranked field


def test_tied_captures_choose_the_same_series_in_either_insertion_order(tmp_path):
    one, two = _twins()
    s1, s2 = _store(tmp_path, "x", one, two), _store(tmp_path, "y", two, one)
    try:
        p1, p2 = P.staged_panel(s1, [A], now=NOW), P.staged_panel(s2, [A], now=NOW)
        assert p1.provenance["series_ids"] == p2.provenance["series_ids"] and p1.digest() == p2.digest()
        assert p1.provenance["series_ids"][A] == max(one.series_id, two.series_id)     # last key: series_id, descending
        assert p1.provenance["series"][A]["pinned"] is False and p1.provenance["selection_policy"] == "staged-selection/1"
    finally:
        s1.close(), s2.close()


def test_explicit_selection_uses_that_series_and_records_the_inputs(tmp_path):
    one, two = _twins()
    s = _store(tmp_path, "h", one, two)
    try:
        other = min(one.series_id, two.series_id)
        p = P.staged_panel(s, [A], now=NOW, series_ids={A: other})
        want = one if one.series_id == other else two
        rec = p.provenance["series"][A]
        assert p.provenance["series_ids"] == {A: other} and rec["series_id"] == other and rec["pinned"] is True
        assert rec["capture_id"] == "cap_" + want.raw_sha256[:4] and rec["raw_sha256"] == want.raw_sha256
        assert rec["fetched_at_utc"] == "2025-08-01T17:30:00+00:00"
        assert rec["event_selection"] == {"policy": "event-source/1", "status": "SELECTED",
                                          "selected_capture_id": "cap_" + want.raw_sha256[:4],
                                          "selected_raw_sha256": want.raw_sha256}
        assert p.digest() != P.staged_panel(s, [A], now=NOW).digest()          # the pin is part of the identity
    finally:
        s.close()


def test_pins_that_cannot_be_honoured_are_refused(tmp_path):
    one, _ = _twins()
    bad = replace(_series(B, "b" * 64, "BBBB.CA"), raw_verified=None)
    good_b = _series(B, "d" * 64, "DDDD.CA")
    s = _store(tmp_path, "h", one, bad, good_b)
    try:
        for ids, isins, needle in (({A: "ser_nope"}, [A], "ser_nope"),                       # unknown id
                                   ({A: good_b.series_id}, [A], "EGS00000B019"),             # an id of another ISIN
                                   ({B: bad.series_id}, [B], "raw payload not re-hashed"),   # NOT_SUITABLE
                                   ({B: good_b.series_id}, [A], B)):                         # ISIN not requested
            with pytest.raises(P.PanelRefused) as e:
                P.staged_panel(s, isins, now=NOW, series_ids=ids)
            assert needle in str(e.value) or needle in json.dumps(e.value.reasons)
    finally:
        s.close()


def test_series_of_different_price_basis_are_never_combined(tmp_path):
    s = _store(tmp_path, "h", _series(A, "a" * 64), _series(B, "b" * 64, "BBBB.CA", basis="RAW"))
    try:
        with pytest.raises(P.PanelRefused, match="price_basis"):
            P.staged_panel(s, [A, B], now=NOW)
        assert P.staged_panel(s, [B], now=NOW).provenance["series_ids"][B]
    finally:
        s.close()


@pytest.mark.parametrize("field,value", [("currency", "USD"), ("basis_status", "UNRESOLVED")])
def test_currency_or_basis_status_mismatch_is_refused(tmp_path, monkeypatch, field, value):
    from egxlab.staging import matrix
    s = _store(tmp_path, "h", _series(A, "a" * 64), _series(B, "b" * 64, "BBBB.CA"))
    real = matrix.usage_matrix
    monkeypatch.setattr(matrix, "usage_matrix", lambda *a, **k: [{**r, field: value} if r["isin"] == B else r
                                                                   for r in real(*a, **k)])
    try:
        with pytest.raises(P.PanelRefused, match=field):
            P.staged_panel(s, [A, B], now=NOW)
    finally:
        s.close()


TOY = EngineSpec(name="toy_pin_test", version="toy/1", title="toy", summary="", panel_kinds=("staged",), params=(),
                 uses_costs=False, limitations=("toy",), capability={"backend_complete": "YES"})


@register(TOY)
def _toy(panel, p, seed, cost):
    return EngineResult({"n": float(panel.returns().stack().count())}, {})


def test_replay_from_the_recorded_inputs_reproduces_the_run_until_the_series_is_unsuitable(tmp_path):
    one, two = _twins()
    s = _store(tmp_path, "h", one, two)
    q = QuantHome(tmp_path / "q")
    try:
        pin = min(one.series_id, two.series_id)
        spec = {"kind": "staged", "isins": [A], "series_ids": {A: pin}}
        a, new = run_experiment(q, "toy_pin_test", panel_spec=spec, params={}, staging_store=s, now=NOW)
        assert a.status == "SUCCEEDED" and new and a.panel["provenance"]["series_ids"] == {A: pin}
        again = replay_panel_spec(a)
        assert again == {"kind": "staged", "isins": [A], "series_ids": {A: pin}}
        b, new2 = run_experiment(q, "toy_pin_test", panel_spec=again, params={}, staging_store=s, now=NOW)
        assert not new2 and b.experiment_id == a.experiment_id and b.panel["digest"] == a.panel["digest"]
        # an unpinned run records its actual inputs; replaying them pins exactly those series
        u, _ = run_experiment(q, "toy_pin_test", panel_spec={"kind": "staged", "isins": [A]}, params={},
                              staging_store=s, now=NOW)
        assert replay_panel_spec(u)["series_ids"] == u.panel["provenance"]["series_ids"]
        u2, new3 = run_experiment(q, "toy_pin_test", panel_spec=replay_panel_spec(u), params={}, staging_store=s, now=NOW)
        assert not new3 and u2.experiment_id == u.experiment_id and u2.panel["digest"] == u.panel["digest"]
        assert u2.panel["provenance"]["series"][A]["pinned"] is False       # the record still shows how it was chosen
        assert P.staged_panel(s, [A], now=NOW).digest() == P.staged_panel(
            s, [A], now=NOW, series_ids=u.panel["provenance"]["series_ids"]).digest()
        with s.tx():
            s.conn.execute("UPDATE staged_series SET payload=json_set(payload,'$.raw_verified',json('false')) "
                           "WHERE series_id=?", (pin,))
        c, _ = run_experiment(q, "toy_pin_test", panel_spec=again, params={}, staging_store=s, now=NOW)
        assert c.status == "REFUSED" and pin in c.error and "raw payload not re-hashed" in c.error
    finally:
        s.close()


def test_replay_refuses_a_record_without_a_staged_panel(tmp_path):
    q = QuantHome(tmp_path / "q")
    with pytest.raises(ValueError):
        replay_panel_spec(type("R", (), {"panel": None})())


def test_build_panel_validates_series_ids(tmp_path):
    s = _store(tmp_path, "h", _series(A))
    try:
        for bad in ([A], {A: 5}, {B: "x"}, {A: "x", B: "y"}):
            with pytest.raises(ValueError):
                build_panel({"kind": "staged", "isins": [A], "series_ids": bad}, staging_store=s, now=NOW)
    finally:
        s.close()


def test_synthetic_and_demo_panel_digests_are_unchanged():
    # captured from HEAD 70c8f77 (synthetic) before this change
    assert P.synthetic_panel(seed=4, n_assets=4, n_sessions=60, pairs=1, missing_prob=0.05,
                             mask_prob=0.05).digest() == "d89baec0d309329af04ea45141a4a83fbe19edea21953f9b6f2fc23fdb799fa5"
    assert P.synthetic_panel(seed=9).digest() == "0bf0077e05e858b6976fbef15371bae3ccfeb0356ff736c3ccfe85923a565c9f"
    assert P.PANEL_VERSION == "research-panel/1"


# ------------------------------------------------------------------------------------------ repair round (review)
@pytest.mark.parametrize("text", ["0001-01-01T00:00:00+01:00", "not a time", None, ""])
def test_an_odd_fetch_time_never_raises_and_is_recorded_as_unknown(tmp_path, text):
    assert P._utc(text) is None
    s = _store(tmp_path, "h", _series(A, fetched=text))
    try:
        p = P.staged_panel(s, [A], now=NOW)
        assert p.provenance["series"][A]["fetched_at_utc"] is None
    finally:
        s.close()


def test_fetch_times_are_recorded_as_utc_instants(tmp_path):
    s = _store(tmp_path, "h", _series(A, "a" * 64, fetched="2025-08-01T19:30:00+02:00"),
               _series(B, "b" * 64, "BBBB.CA", fetched="2025-08-01T17:30:00"))
    try:
        p = P.staged_panel(s, [A, B], now=NOW)
        assert {p.provenance["series"][i]["fetched_at_utc"] for i in (A, B)} == {"2025-08-01T17:30:00+00:00"}
    finally:
        s.close()


def test_twins_differing_only_in_fetch_time_choose_the_later_fetch_in_either_order(tmp_path):
    ids = {sha: _series(A, sha).series_id for sha in ("a" * 64, "c" * 64)}
    low = min(ids, key=ids.get)                       # the later fetch goes to the series that loses the series_id tie-break
    other = "c" * 64 if low == "a" * 64 else "a" * 64
    late, early = _series(A, low, fetched="2025-09-01T00:00:00+00:00"), _series(A, other)
    s1, s2 = _store(tmp_path, "x", late, early), _store(tmp_path, "y", early, late)
    try:
        for s in (s1, s2):
            assert P.staged_panel(s, [A], now=NOW).provenance["series_ids"][A] == ids[low]
    finally:
        s1.close(), s2.close()


def test_build_panel_series_id_errors_are_plain_value_errors_and_record_nothing(tmp_path):
    s = _store(tmp_path, "h", _series(A))
    q = QuantHome(tmp_path / "q")
    try:
        for bad in ([A], {A: 5}, {B: "x"}):
            with pytest.raises(ValueError) as e:
                run_experiment(q, "toy_pin_test", panel_spec={"kind": "staged", "isins": [A], "series_ids": bad},
                               params={}, staging_store=s, now=NOW)
            assert type(e.value) is ValueError
        assert q.list() == []
    finally:
        s.close()


def test_replay_refuses_a_staged_record_without_a_selection_policy():
    rec = type("R", (), {"panel": {"securities": [A], "provenance": {"series_ids": {A: "ser_x"}}}})()
    with pytest.raises(ValueError, match="staged-selection/1"):
        replay_panel_spec(rec)


def test_replay_after_a_new_capture_with_a_split_is_a_different_visible_run_never_a_silent_identical_one(tmp_path):
    s = _store(tmp_path, "h", _series(A))
    q = QuantHome(tmp_path / "q")
    try:
        a, _ = run_experiment(q, "toy_pin_test", panel_spec={"kind": "staged", "isins": [A]}, params={},
                              staging_store=s, now=NOW)
        put_series(s, replace(_series(A, "e" * 64, "EEEE.CA", fetched="2025-07-01T00:00:00+00:00"),
                              provider_actions=[{"date": "2025-02-04", "event_kind": "SPLIT"}]))
        b, new = run_experiment(q, "toy_pin_test", panel_spec=replay_panel_spec(a), params={}, staging_store=s, now=NOW)
        assert new and b.experiment_id != a.experiment_id and b.panel["digest"] != a.panel["digest"]
        assert b.panel["provenance"]["series_ids"] == a.panel["provenance"]["series_ids"]      # same pinned series
        assert "2025-02-04" not in a.panel["provenance"]["series"][A]["masks"]
        assert "2025-02-04" in b.panel["provenance"]["series"][A]["masks"]                      # the change is recorded
    finally:
        s.close()


def test_demo_panel_digest_still_hashes_its_provenance_verbatim(tmp_path):
    import math
    from egxlab.contracts import content_hash
    from egxlab.ingest.demo import build_demo
    s = Store.open(tmp_path / "d" / "demo.sqlite")
    try:
        build_demo(s, sessions=200)
        p = P.demo_panel(s)
        cells = lambda df: None if df is None else [[None if (isinstance(v, float) and math.isnan(v)) else
                                                     (format(float(v), ".12g") if not isinstance(v, (bool, type(True))) else bool(v))
                                                     for v in row] for row in df.to_numpy(dtype=object)]
        assert p.digest() == content_hash({"version": "research-panel/1", "origin": "DEMO",
                                           "sessions": [d.isoformat() for d in p.sessions], "securities": p.securities,
                                           "close": cells(p.close), "withheld": cells(p.withheld), "volume": cells(p.volume),
                                           "knowledge": p.knowledge, "provenance": p.provenance})
    finally:
        s.close()
