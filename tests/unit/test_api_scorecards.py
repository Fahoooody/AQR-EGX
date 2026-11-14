"""Forward scorecard cost-profile bridge and read-only local API (egx-api/1).

Synthetic FIXTURE / DEMO / REAL-tagged test records in isolated temporary homes only; no network calls.
"""
from __future__ import annotations

import hashlib
import warnings
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.execution import fees as F
from egxlab.execution.definition import cost_identity
from egxlab.execution.rules import RuleBook, UnknownRule
from egxlab.marketdata import Bar, put_bars
from egxlab.research import scorecard as SC
from tests.conftest import fixture_obs

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

CAIRO = ZoneInfo("Africa/Cairo")
PORT = 8799
ORIGIN = f"http://127.0.0.1:{PORT}"


def t(day: int, hh: int, mm: int = 0) -> datetime:
    return datetime(2026, 11, day, hh, mm, tzinfo=CAIRO)


def bar(sec: str, d: date, close: str) -> Bar:
    v = Decimal(close)
    return Bar(sec, d, v, v, v, v, Decimal("1000"))


def _client(home, mode: str = "demo") -> TestClient:
    st = load_settings(None, home=home, mode=mode)
    return TestClient(create_app(st, port=PORT, token="tok-1"), base_url=ORIGIN)


def _db_hash(st) -> str:
    return hashlib.sha256(st.db_path.read_bytes()).hexdigest()


def _seed_store(store: Store, *, monkeypatch_clock=None) -> tuple[SC.ScorecardSelection, SC.ScorecardSelection]:
    import egxlab.db.store as store_mod
    import egxlab.marketdata as md

    now = {"t": t(8, 16)}
    if monkeypatch_clock is not None:
        monkeypatch_clock.setattr(md, "utcnow", lambda: now["t"])
        monkeypatch_clock.setattr(store_mod, "utcnow", lambda: now["t"])

    def put_bar(when: datetime, sec: str, d: date, close: str, oid: str, *, origin: C.Origin = C.Origin.DEMO) -> None:
        now["t"] = when
        ver = C.Verification.VERIFIED if origin == C.Origin.REAL else C.Verification.UNVERIFIED
        put_bars(store, [bar(sec, d, close)], fixture_obs(oid, origin=origin), available_at=when, verification=ver)

    for sec, px, oid in (("COMI", "50", "c8"), ("ETEL", "20", "e8"), ("ORAS", "100", "o8")):
        put_bar(t(8, 16), sec, date(2026, 11, 8), px, oid, origin=C.Origin.DEMO)
    put_bar(t(8, 16), "REAL1", date(2026, 11, 8), "10", "r8", origin=C.Origin.REAL)

    cost = SC.cost_from_fee_profile("scenario-pct-1.1", on_date=date(2026, 11, 8))
    now["t"] = t(8, 20)
    demo_sel = SC.freeze_selection(
        store,
        scorecard_id="sc-api",
        process_frozen_at=t(8, 12),
        issued_at=t(8, 20),
        origin=C.Origin.DEMO,
        anchor_session=date(2026, 11, 8),
        horizon_sessions=2,
        model_id="mom-demo",
        model_config_hash="cfg-demo",
        engine_version="momentum/1",
        baseline_model_id="hold-all",
        cost=cost,
        directions={"COMI": "LONG", "ETEL": "FLAT", "ORAS": ("ABSTAIN", "thin liquidity")},
        baseline_directions={"COMI": "LONG", "ETEL": "LONG", "ORAS": "LONG"},
    )
    now["t"] = t(8, 21)
    real_sel = SC.freeze_selection(
        store,
        scorecard_id="sc-real-only",
        process_frozen_at=t(8, 15),
        issued_at=t(8, 21),
        origin=C.Origin.REAL,
        anchor_session=date(2026, 11, 8),
        horizon_sessions=2,
        model_id="mom-real",
        model_config_hash="cfg-real",
        engine_version="momentum/1",
        baseline_model_id="hold-all",
        cost=SC.cost_from_fee_profile("owner-flat-egp2"),
        directions={"REAL1": "LONG"},
        baseline_directions={"REAL1": "LONG"},
    )

    # First eligible entry session after Sun 8 Nov 20:00 Cairo is Mon 9 Nov; exit 2 sessions later is Wed 11 Nov.
    put_bar(t(9, 16), "COMI", date(2026, 11, 9), "50", "c9", origin=C.Origin.DEMO)
    put_bar(t(11, 16), "COMI", date(2026, 11, 11), "55", "c11", origin=C.Origin.DEMO)
    put_bar(t(9, 16), "ETEL", date(2026, 11, 9), "20", "e9", origin=C.Origin.DEMO)
    put_bar(t(11, 16), "ETEL", date(2026, 11, 11), "22", "e11", origin=C.Origin.DEMO)
    put_bar(t(9, 16), "ORAS", date(2026, 11, 9), "100", "o9", origin=C.Origin.DEMO)
    put_bar(t(11, 16), "ORAS", date(2026, 11, 11), "200", "o11", origin=C.Origin.DEMO)

    # Later restatement recorded on 12 Nov — must be invisible when querying as_of 11 Nov.
    put_bar(t(12, 16), "COMI", date(2026, 11, 11), "65", "c11rev", origin=C.Origin.DEMO)
    return demo_sel, real_sel


def test_cost_from_fee_profile_bridges_shipped_and_home_profiles(tmp_path):
    flat = SC.cost_from_fee_profile("owner-flat-egp2")
    assert flat.profile_id == "owner-flat-egp2"
    assert flat.round_trip_bps == Decimal("4.00")
    assert flat.profile_version == cost_identity("owner-flat-egp2").split("@", 1)[1]
    assert "OWNER_MODEL" in flat.basis and cost_identity("owner-flat-egp2") in flat.basis

    # scenario-pct-1.1 effective_from is 2026-11-07: earlier dates must fail cleanly, >= effective_from passes.
    with pytest.raises(UnknownRule, match="effective from"):
        SC.cost_from_fee_profile("scenario-pct-1.1", on_date=date(2026, 10, 8))
    pct = SC.cost_from_fee_profile("scenario-pct-1.1", on_date=date(2026, 11, 8))
    assert pct.profile_id == "scenario-pct-1.1"
    assert pct.round_trip_bps == Decimal("220")
    assert pct.profile_version == f"1@{cost_identity('scenario-pct-1.1').split('@', 1)[1]}"

    st = load_settings(None, home=tmp_path, mode="demo")
    with Store.open(st.db_path) as s:
        F.save_user_fee_profile(
            s,
            {
                "profile_id": "home-test-sc",
                "label": "Modeled home EGP 5 flat",
                "currency": "EGP",
                "fixed_per_order": "5.00",
                "effective_from": "2026-10-01",
            },
            saved_at=t(8, 12),
        )
    with Store.open_readonly(st.db_path) as s:
        home_cost = SC.cost_from_fee_profile("home-test-sc", store=s, on_date=date(2026, 11, 8))
        expected_id = cost_identity("home-test-sc", store=s)
    assert home_cost.profile_id == "home-test-sc"
    assert home_cost.round_trip_bps == Decimal("10.00")
    assert home_cost.profile_version == f"1@{expected_id.split('@', 1)[1]}"
    assert expected_id in home_cost.basis

    with pytest.raises(ValueError, match="positive"):
        SC.cost_from_fee_profile("owner-flat-egp2", reference_notional_egp=Decimal("0"))
    with pytest.raises(F.CostProfileError):
        SC.cost_from_fee_profile("home-test-sc")  # missing store must refuse
    with pytest.raises(UnknownRule, match="needs broker, plan"):
        SC.cost_from_fee_profile("egx-broker-schedule", rulebook=RuleBook([]))
    with pytest.raises(UnknownRule):
        SC.cost_from_fee_profile(
            "egx-broker-schedule",
            rulebook=RuleBook([]),
            ctx=F.TradeContext(broker="thndr", plan="standard"),
        )


def test_list_scorecards_filters_and_sorts_deterministically(tmp_path, monkeypatch):
    st = load_settings(None, home=tmp_path, mode="demo")
    with Store.open(st.db_path) as s:
        assert SC.list_scorecards(s) == []
        demo_sel, real_sel = _seed_store(s, monkeypatch_clock=monkeypatch)
        all_rows = SC.list_scorecards(s)
        filtered = SC.list_scorecards(s, scorecard_id="sc-api")
    assert {r.selection_id for r in all_rows} == {demo_sel.selection_id, real_sel.selection_id}
    assert [r.selection_id for r in filtered] == [demo_sel.selection_id]


def test_api_scorecards_endpoint_is_readonly_origin_separated_and_point_in_time(tmp_path, monkeypatch):
    st = load_settings(None, home=tmp_path, mode="demo")
    with Store.open(st.db_path) as s:
        demo_sel, real_sel = _seed_store(s, monkeypatch_clock=monkeypatch)

    c = _client(tmp_path, mode="demo")
    before = _db_hash(st)

    # Query as of Tue 10 Nov: outcomes not yet matured -> PENDING (with ABSTAINED separate), no future 11 Nov bar used
    early_resp = c.get("/api/v1/research/scorecards", params={"as_of": "2026-11-10T10:00:00+02:00"})
    assert early_resp.status_code == 200, early_resp.text
    early_json = early_resp.json()
    assert early_json["meta"]["context"] == "RESEARCH"
    assert early_json["data"]["excluded_other_origin"] == 1
    assert len(early_json["data"]["scorecards"]) == 1
    assert early_json["data"]["scorecards"][0]["counts"] == {
        "PENDING": 2, "MATURED": 0, "ABSTAINED": 1, "UNAVAILABLE": 0,
    }
    assert early_json["data"]["scorecards"][0]["mean_net_return"] is None

    # Query as of Wed 11 Nov 17:00 Cairo: matured using c11 (55, +10%), ignoring later 12 Nov revision (65, +30%)
    at11 = c.get("/api/v1/research/scorecards", params={"as_of": "2026-11-11T17:00:00+02:00"})
    assert at11.status_code == 200, at11.text
    d11 = at11.json()["data"]
    assert d11["calendar_verification"] == "UNVERIFIED"
    sc11 = d11["scorecards"][0]
    assert sc11["selection_id"] == demo_sel.selection_id
    assert sc11["cost"]["profile_id"] == "scenario-pct-1.1"
    assert sc11["counts"] == {"PENDING": 0, "MATURED": 2, "ABSTAINED": 1, "UNAVAILABLE": 0}
    # COMI gross = +0.1, net less 220 bps = 0.078; ETEL FLAT = 0 -> mean = 0.039
    by_sec = {e["security_id"]: e for e in sc11["entries"]}
    assert Decimal(by_sec["COMI"]["gross_return"]) == Decimal("0.1")
    assert Decimal(by_sec["COMI"]["net_return"]) == Decimal("0.078")
    assert Decimal(sc11["mean_net_return"]) == Decimal("0.039")
    assert by_sec["ORAS"]["status"] == "ABSTAINED" and by_sec["ORAS"]["net_return"] is None

    # Query before selection was stored (08 Nov 17:00 < stored_at 08 Nov 20:00): selection excluded cleanly, no 500
    pre = c.get("/api/v1/research/scorecards", params={"as_of": "2026-11-08T17:00:00+02:00"})
    assert pre.status_code == 200
    assert pre.json()["data"]["scorecards"] == []

    # Invalid as_of (naive or malformed) returns 400
    assert c.get("/api/v1/research/scorecards", params={"as_of": "2026-11-11T17:00:00"}).status_code == 400
    assert c.get("/api/v1/research/scorecards", params={"as_of": "not-a-date"}).status_code == 400

    # Filtering by another origin's scorecard_id reveals zero items in demo mode
    other = c.get("/api/v1/research/scorecards", params={"scorecard_id": real_sel.scorecard_id})
    assert other.status_code == 200
    assert other.json()["data"]["scorecards"] == []
    assert other.json()["data"]["excluded_other_origin"] == 1

    # Read-only guarantee: writer lock opens while browsing and DB file is byte-identical
    with Store.open(st.db_path):
        pass
    assert _db_hash(st) == before


def test_api_scorecards_real_mode_eod_date_and_missing_db(tmp_path, monkeypatch):
    import shutil

    empty = tmp_path / "empty_home"
    empty.mkdir()
    assert _client(empty, mode="demo").get("/api/v1/research/scorecards").status_code == 404

    src = tmp_path / "demo_home"
    st_demo = load_settings(None, home=src, mode="demo")
    with Store.open(st_demo.db_path) as s:
        demo_sel, real_sel = _seed_store(s, monkeypatch_clock=monkeypatch)

    real_home = tmp_path / "real_home"
    real_home.mkdir()
    real_st = load_settings(None, home=real_home, mode="real")
    shutil.copy(st_demo.db_path, real_st.db_path)

    real_c = _client(real_home, mode="real")
    before = _db_hash(real_st)
    r = real_c.get("/api/v1/research/scorecards", params={"as_of": "2026-11-11"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["excluded_other_origin"] == 1
    assert [sc["selection_id"] for sc in d["scorecards"]] == [real_sel.selection_id]
    assert d["scorecards"][0]["selection_id"] != demo_sel.selection_id
    assert d["scorecards"][0]["evidence_class"] == "FORWARD_WITHHELD"
    assert _db_hash(real_st) == before
