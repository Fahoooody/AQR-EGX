"""Engine Settings, read-only fee-profile view (T-058): every profile the lab prices with, its exact description and the
identity results are bound to, the home's configured default, and which run paths can apply it. Demo home only."""
from __future__ import annotations

import hashlib
from dataclasses import replace

import pytest

from egxlab.config import load_settings
from egxlab.execution import fees as F
from egxlab.execution.definition import cost_identity

pytest.importorskip("starlette")
pytest.importorskip("httpx")
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import WRITE_ACTIONS, create_app  # noqa: E402

PORT = 8801
ORIGIN = f"http://127.0.0.1:{PORT}"
URL = "/api/v1/engine-settings/fee-profiles"


def client(tmp_path, **overrides):
    st = replace(load_settings(None, home=tmp_path, mode="demo"), **overrides)
    return TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN), st


def rows(body) -> dict[str, dict]:
    return {r["profile_id"]: r for r in body["data"]["profiles"]}


def test_every_profile_is_listed_with_its_exact_description_and_identity(tmp_path):
    c, _ = client(tmp_path)
    r = c.get(URL)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["context"] == "SYSTEM" and body["meta"]["mode"] == "demo"
    got = rows(body)
    shipped = F.load_profiles()
    assert set(got) == set(shipped)
    for pid, p in shipped.items():
        assert got[pid]["description"] == p.describe()                      # the dict the identity hashes, unaltered
        assert got[pid]["identity"] == cost_identity(pid)
        assert got[pid]["kind"] == p.kind and got[pid]["status"] == p.status and got[pid]["label"] == p.label
    assert got["scenario-pct-1.1"]["description"]["buy_rate"] == "0.011"
    assert got["scenario-pct-1.1"]["description"]["effective_from"] == "2026-11-07"


def test_the_configured_default_is_marked(tmp_path):
    c, st = client(tmp_path)
    data = c.get(URL).json()["data"]
    assert data["configured_profile"] == st.cost_profile == "owner-flat-egp2" and data["configured_known"] is True
    assert [r["profile_id"] for r in data["profiles"] if r["is_configured_default"]] == ["owner-flat-egp2"]


def test_an_unknown_configured_profile_is_reported_not_defaulted(tmp_path):
    c, _ = client(tmp_path, cost_profile="no-such-profile")
    data = c.get(URL).json()["data"]
    assert data["configured_profile"] == "no-such-profile" and data["configured_known"] is False
    assert not any(r["is_configured_default"] for r in data["profiles"])
    assert "no-such-profile" in data["configured_note"]


def test_usable_in_tells_the_truth_about_each_run_path(tmp_path):
    from egxlab.quant.costs import CostAssumptions, CostRefused

    c, _ = client(tmp_path)
    got = rows(c.get(URL).json())
    for pid, row in got.items():
        ca = CostAssumptions(fee_profile=pid)
        try:
            ca.order_fee_terms()
            accepted = True
        except CostRefused:
            accepted = False
        assert ca.supports_quant_panel() is accepted, pid
        assert row["usable_in"]["quant_panel"]["supported"] is accepted, pid  # matches what the simulator actually does
        assert row["usable_in"]["replay"]["supported"] is True
    note = got["rulebook"]["usable_in"]["replay"]["note"]
    assert "run's mode" in note and "REAL needs VERIFIED" in note                 # demo replay may use FIXTURE/DEMO rules
    assert got["egx-broker-schedule"]["requires_context"] == ["broker", "plan"]


def test_review_1_the_configured_note_names_only_the_paths_that_read_the_setting(tmp_path):
    """Settings.cost_profile is read by the daily pipeline only; research runs name their own profile (default
    owner-flat-egp2). The note must not claim more."""
    c, _ = client(tmp_path, cost_profile="scenario-flat-egp3")
    data = c.get(URL).json()["data"]
    assert "daily report" in data["configured_note"] and "research runs" in data["configured_note"].lower()
    assert "owner-flat-egp2" in data["configured_note"]
    assert "unless a run names another profile" not in data["configured_note"]
    unknown = client(tmp_path, cost_profile="no-such-profile")[0].get(URL).json()["data"]["configured_note"]
    assert "daily report refuses to start" in unknown and "runs that need fees" not in unknown


def test_review_4_an_empty_setting_means_the_default_profile_as_cost_model_for_does(tmp_path):
    c, _ = client(tmp_path, cost_profile="")
    data = c.get(URL).json()["data"]
    assert data["configured_profile"] == F.DEFAULT_PROFILE and data["configured_known"] is True


def test_review_3_a_broken_profile_config_is_a_server_fault(tmp_path, monkeypatch):
    def broken(path=None):
        raise F.CostProfileError("duplicate fee profile x")

    monkeypatch.setattr(F, "load_profiles", broken)
    c, _ = client(tmp_path)
    r = c.get(URL)
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal"


def test_the_edit_note_says_how_each_kind_of_profile_changes(tmp_path):
    # T-060: home scenario profiles are now saved through fee-profile-save; shipped ones still change only in the file
    c, _ = client(tmp_path)
    data = c.get(URL).json()["data"]
    assert data["editable"] is True
    assert "config/fee_profiles.json" in data["edit_note"] and "home-" in data["edit_note"] and "identity" in data["edit_note"]


def test_the_view_is_read_only(tmp_path):
    c, st = client(tmp_path)
    c.get("/api/v1/session")                                                  # opens the home first
    before = hashlib.sha256(st.db_path.read_bytes()).hexdigest() if st.db_path.exists() else None
    assert c.get(URL).status_code == 200
    after = hashlib.sha256(st.db_path.read_bytes()).hexdigest() if st.db_path.exists() else None
    assert before == after
    # the only fee write is the separate save action (T-060); this listing itself takes no POST
    assert [a for a in WRITE_ACTIONS if "fee" in a or "engine" in a] == ["fee-profile-save"]
    assert c.post(URL, json={}, headers={"origin": ORIGIN, "x-egx-session": "tok"}).status_code in (404, 405)


# ------------------------------------------------------------------------------------------- home profiles (T-060)
SAVE = "/api/v1/actions/fee-profile-save"
W = {"origin": ORIGIN, "x-egx-session": "tok"}
HOME = {"profile_id": "home-broker-a", "label": "Broker A: 0.15% each side, minimum EGP 5", "buy_rate": "0.0015",
        "sell_rate": "0.0015", "min_per_order": "5", "effective_from": "2026-11-01"}


def test_saving_needs_this_page_s_origin_and_session(tmp_path):
    c, st = client(tmp_path)
    assert c.post(SAVE, json=HOME).status_code == 403
    assert c.post(SAVE, json=HOME, headers={"origin": ORIGIN, "x-egx-session": "wrong"}).status_code == 403
    assert not st.db_path.exists() or not any(r["profile_id"] == "home-broker-a" for r in c.get(URL).json()["data"]["profiles"])


def test_a_saved_home_profile_is_listed_with_its_identity_and_each_edit_adds_a_version(tmp_path):
    from egxlab.db.store import Store

    c, st = client(tmp_path)
    r = c.post(SAVE, json=HOME, headers=W).json()["data"]
    assert r["ok"] is True and "version 1" in r["message"] and "SCENARIO ASSUMPTION" in r["effect"]
    again = c.post(SAVE, json=HOME, headers=W).json()["data"]
    assert again["ok"] is True and "Already saved" in again["message"]
    row = rows(c.get(URL).json())["home-broker-a"]
    with Store.open_readonly(st.db_path) as s:
        ident_v1 = cost_identity("home-broker-a", store=s)
    assert row["source"] == "home" and row["versions"] == 1 and row["identity"] == ident_v1
    assert row["status"] == "SCENARIO" and row["description"]["version"] == "1"
    assert row["usable_in"]["quant_panel"]["supported"] is True
    assert rows(c.get(URL).json())["owner-flat-egp2"]["source"] == "shipped"
    r2 = c.post(SAVE, json={**HOME, "buy_rate": "0.002"}, headers=W).json()["data"]
    assert r2["ok"] is True and "version 2" in r2["message"]
    row2 = rows(c.get(URL).json())["home-broker-a"]
    assert row2["versions"] == 2 and row2["identity"] != ident_v1 and row2["description"]["buy_rate"] == "0.002"


@pytest.mark.parametrize("bad", [{"profile_id": "broker-a1"}, {"buy_rate": "1.5"}, {"max_per_order": "1"}])
def test_an_invalid_home_profile_is_refused_and_nothing_is_saved(tmp_path, bad):
    c, _ = client(tmp_path)
    r = c.post(SAVE, json={**HOME, **bad}, headers=W)
    assert r.status_code == 200 and r.json()["data"]["ok"] is False and r.json()["data"]["message"].startswith("Refused")
    assert not any(p["source"] == "home" for p in c.get(URL).json()["data"]["profiles"])


def test_review_4_a_database_file_without_tables_lists_the_shipped_profiles(tmp_path):
    import sqlite3

    c, st = client(tmp_path)
    st.db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(st.db_path)
    con.execute("CREATE TABLE unrelated (x)")            # a file that exists but is not yet a store
    con.commit()
    con.close()
    r = c.get(URL)
    assert r.status_code == 200, r.text
    got = rows(r.json())
    assert set(got) == set(F.load_profiles()) and all(p["source"] == "shipped" for p in got.values())
