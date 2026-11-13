"""T-070: GET /api/v1/engine-settings/run-pins. A read-only view of what each daily report and research trial pinned: a field
the record lacks is `not_pinned` (never zero or blank), an explicit unknown is `unknown`, the fee identity is `derived` and
equals `cost_identity`. Isolated DEMO homes only; no network."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.contracts import canonical_json
from egxlab.db.store import Store
from egxlab.execution import fees as F
from egxlab.execution.definition import cost_identity
from egxlab.ops import demo
from egxlab.pipeline import DailyReport, run_daily

pytest.importorskip("starlette")
pytest.importorskip("httpx")
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8801
ORIGIN = f"http://127.0.0.1:{PORT}"
URL = "/api/v1/engine-settings/run-pins"
AT = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)


def client(home):
    st = load_settings(None, home=home, mode="demo")
    return TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN), st


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    h = tmp_path_factory.mktemp("pinshome")
    st = load_settings(None, home=h, mode="demo")
    s = demo.build(st)
    try:
        demo.replay(s, st, 2)
    finally:
        s.close()
    return h


def trial(n, *, code_revision="rev-abc", config=None, started=AT):
    cfg = config if config is not None else {"stage": "variant", "cost_profile": "owner-flat-egp2", "broker": None,
                                              "broker_plan": None}
    return C.TrialRecord(trial_id=f"tr_pins_{n}", hypothesis_id="h_pins", family="fam_pins", trial_number=n, config=cfg,
                         config_hash="c" * 64, code_revision=code_revision, data_hash="d" * 64, universe_version="u1",
                         rule_versions=["rule-a", "rule-b"], seed=7, split_spec={}, status=C.TrialStatus.SUCCEEDED,
                         started_at=started, finished_at=started, origin=C.Origin.DEMO)


def counts(st):
    with Store.open_readonly(st.db_path) as s:
        return (s.conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0],
                s.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0])


def test_a_demo_report_pins_each_field_and_derives_the_fee_identity(home):
    c, _ = client(home)
    r = c.get(URL)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["context"] == "SYSTEM"
    reps = body["data"]["reports"]
    assert reps
    for row in reps:
        assert row["risk_profile"]["state"] == "pinned" and "@" in row["risk_profile"]["value"]
        pid = row["fee_profile"]["value"]
        assert row["fee_profile"]["state"] == "pinned" and pid == "owner-flat-egp2"
        assert row["fee_profile"]["note"]                                   # the profile label
        fi = row["fee_identity"]
        assert fi["state"] == "derived" and fi["value"] == cost_identity(pid)   # exactly the engine's identity
        assert "derived from the recorded fee terms" in fi["note"]
        assert row["rule_ids"]["state"] == "pinned" and row["rule_ids"]["value"] is not None
        assert row["rule_versions"]["state"] == "pinned" and "COST_PROFILE=" in (row["rule_versions"]["value"] or "")
        assert "PRICE_LIMIT=UNKNOWN" in (row["rule_versions"]["value"] or "")
        assert row["rule_versions"]["note"] == "1 rule(s) recorded as UNKNOWN when the run started"
        assert row["code_revision"]["state"] in ("pinned", "unknown") and row["code_revision"]["value"]
        assert row["numeric_hash"]["state"] == "pinned" and len(row["numeric_hash"]["value"]) == 64
        assert row["approval_id"]["state"] in ("pinned", "not_pinned")
        assert row["run_id"] and row["report_id"] and row["mode"] == "demo"
    issued = [r_["issued_at"] for r_ in reps]
    assert issued == sorted(issued, reverse=True)


def test_trial_states_unknown_pinned_and_not_pinned(home):
    st = load_settings(None, home=home, mode="demo")
    pol = {"stage": "continuous_policy", "cost_profile": "owner-flat-egp2", "broker": "thndr", "broker_plan": "standard",
           "rules_in_force": {"TAX": "stamp@abcd", "COST_PROFILE": "owner-flat-egp2@0123456789abcdef"}}
    with Store.open(st.db_path) as s:
        s.put(trial(1, code_revision="unknown"), id_field="trial_id")
        s.put(trial(2, config=pol), id_field="trial_id")
        s.put(trial(3), id_field="trial_id")
    c, _ = client(home)
    rows = {t["trial_id"]: t for t in c.get(URL).json()["data"]["trials"]}
    t1, t2, t3 = rows["tr_pins_1"], rows["tr_pins_2"], rows["tr_pins_3"]
    assert t1["code_revision"] == {"value": "unknown", "state": "unknown", "note": None}
    assert t3["code_revision"]["state"] == "pinned" and t3["code_revision"]["value"] == "rev-abc"
    assert t2["rules_in_force"]["state"] == "pinned"
    assert t2["rules_in_force"]["value"] == "COST_PROFILE=owner-flat-egp2@0123456789abcdef; TAX=stamp@abcd"
    assert t3["rules_in_force"]["state"] == "not_pinned" and t3["rules_in_force"]["value"] is None
    assert t2["broker_plan"]["value"] == "standard" and t2["broker_plan"]["note"] == "broker thndr"
    assert t3["broker_plan"]["state"] == "not_pinned" and t3["broker_plan"]["value"] is None
    assert t3["config_hash"]["value"] == "c" * 64 and t3["data_hash"]["value"] == "d" * 64
    assert t3["universe_version"]["value"] == "u1" and t3["seed"]["value"] == "7"
    assert t3["rule_versions"]["value"] == "rule-a, rule-b" and t3["cost_profile"]["value"] == "owner-flat-egp2"
    assert (t3["family"], t3["trial_number"]) == ("fam_pins", 3)


def test_a_report_without_cost_model_has_no_fee_pin(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    with Store.open(st.db_path) as s:
        body = {"profile": {"id": "balanced", "version": 2, "label": "Balanced"}, "inputs": {"rule_ids": [], "approval_id": None}}
        rep = DailyReport(report_id="rep_bare", run_id="run_bare", as_of_session=AT.date(), issued_at=AT, mode="demo",
                          origin=C.Origin.DEMO, body=body, numeric_hash="n" * 64)
        s.put(rep, id_field="report_id")
    c, _ = client(tmp_path)
    row = c.get(URL).json()["data"]["reports"][0]
    for k in ("fee_profile", "fee_identity", "rule_ids", "approval_id", "rule_versions", "code_revision"):
        assert row[k]["state"] == "not_pinned" and row[k]["value"] is None, k
    assert row["risk_profile"] == {"value": "balanced@2", "state": "pinned", "note": None}


def test_the_route_writes_nothing(home):
    c, st = client(home)
    before = counts(st)
    for _ in range(2):
        assert c.get(URL).status_code == 200
    assert counts(st) == before


def test_an_empty_home_returns_empty_lists(tmp_path):
    c, st = client(tmp_path)
    r = c.get(URL)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["reports"] == [] and r.json()["data"]["trials"] == []
    assert not st.db_path.exists()                                          # reading never creates the store
    st2 = replace(st)
    with Store.open(st2.db_path):
        pass
    assert c.get(URL).json()["data"]["reports"] == []                       # a store with no records: still empty


def test_derived_identity_equals_cost_identity_for_every_shipped_profile(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    shipped = F.load_profiles()
    assert "scenario-pct-1.1" in shipped and len(shipped) > 1
    with Store.open(st.db_path) as s:
        for i, (pid, p) in enumerate(sorted(shipped.items())):
            body = {"profile": {"id": "balanced", "version": 1, "label": "B"}, "inputs": {"rule_ids": ["r"], "approval_id": None},
                    "cost_model": json.loads(canonical_json(p.describe()))}      # stored exactly as the pipeline stores it
            s.put(DailyReport(report_id=f"rep_p{i}", run_id=f"run_p{i}", as_of_session=AT.date(), issued_at=AT.replace(minute=i),
                              mode="demo", origin=C.Origin.DEMO, body=body, numeric_hash="n" * 64), id_field="report_id")
    c, _ = client(tmp_path)
    rows = c.get(URL).json()["data"]["reports"]
    assert len(rows) == len(shipped)
    for row in rows:
        pid = row["fee_profile"]["value"]
        assert row["fee_identity"]["state"] == "derived" and row["fee_identity"]["value"] == cost_identity(pid), pid


def test_unavailable_is_unknown_seed_zero_is_pinned_and_unknown_rules_are_noted(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    t = trial(1, config={"stage": "continuous_policy", "cost_profile": "owner-flat-egp2",
                         "rules_in_force": {"TAX": "stamp@abcd", "LISTING": "UNKNOWN", "SETTLEMENT": "UNKNOWN"}})
    t = t.model_copy(update={"data_hash": "unavailable", "seed": 0})
    ok = trial(2, config={"stage": "continuous_policy", "rules_in_force": {"TAX": "stamp@abcd"}})
    with Store.open(st.db_path) as s:
        s.put(t, id_field="trial_id")
        s.put(ok, id_field="trial_id")
    c, _ = client(tmp_path)
    rows = {r["trial_id"]: r for r in c.get(URL).json()["data"]["trials"]}
    assert rows["tr_pins_1"]["data_hash"]["state"] == "unknown" and rows["tr_pins_1"]["data_hash"]["value"] == "unavailable"
    assert rows["tr_pins_1"]["seed"] == {"value": "0", "state": "pinned", "note": None}
    r = rows["tr_pins_1"]["rules_in_force"]
    assert r["state"] == "pinned" and r["value"] == "LISTING=UNKNOWN; SETTLEMENT=UNKNOWN; TAX=stamp@abcd"
    assert r["note"] == "2 rule(s) recorded as UNKNOWN when the run started"
    assert rows["tr_pins_2"]["rules_in_force"]["note"] is None


def test_a_locked_database_is_a_fault_not_an_empty_list(tmp_path, monkeypatch):
    st = load_settings(None, home=tmp_path, mode="demo")
    Store.open(st.db_path).close()

    def locked(self, *a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(Store, "query", locked)
    c = TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN, raise_server_exceptions=False)
    r = c.get(URL)
    assert r.status_code >= 500, r.text
    assert "reports" not in (r.json().get("data") or {})


def test_daily_report_pins_rules_in_force_with_unknown_note_and_code_revision(tmp_path):
    st = load_settings(None, home=tmp_path / "real_home", mode="real")
    with Store.open(st.db_path) as s:
        res = run_daily(s, st, issued_at=AT)
        assert "rules_in_force" in res.report.body and "code_revision" in res.report.body
        legacy = DailyReport(
            report_id="rep_explicit_pin",
            run_id="run_explicit_pin",
            as_of_session=AT.date(),
            issued_at=AT.replace(minute=5),
            mode="real",
            origin=C.Origin.REAL,
            body={
                "profile": {"id": "balanced", "version": 2, "label": "Balanced"},
                "cost_model": {"profile": "owner-flat-egp2", "label": "Owner flat"},
                "rules_in_force": {"LOT_SIZE": "lot@1234", "SETTLEMENT_LAG_SESSIONS": "UNKNOWN"},
                "code_revision": "abc1234",
                "inputs": {"rule_ids": [], "approval_id": None},
            },
            numeric_hash="m" * 64,
        )
        all_known = DailyReport(
            report_id="rep_all_known_pin",
            run_id="run_all_known_pin",
            as_of_session=AT.date(),
            issued_at=AT.replace(minute=10),
            mode="real",
            origin=C.Origin.REAL,
            body={
                "profile": {"id": "balanced", "version": 2, "label": "Balanced"},
                "cost_model": {"profile": "owner-flat-egp2", "label": "Owner flat"},
                "rules_in_force": {"LOT_SIZE": "lot@1234", "PRICE_LIMIT": "lim@5678"},
                "code_revision": "def5678",
                "inputs": {"rule_ids": [], "approval_id": None},
            },
            numeric_hash="k" * 64,
        )
        s.put(legacy, id_field="report_id")
        s.put(all_known, id_field="report_id")

    c = TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN)
    rows = {r["report_id"]: r for r in c.get(URL).json()["data"]["reports"]}
    explicit = rows["rep_explicit_pin"]
    assert explicit["code_revision"] == {"value": "abc1234", "state": "pinned", "note": None}
    assert explicit["rule_versions"]["state"] == "pinned"
    assert explicit["rule_versions"]["value"] == "LOT_SIZE=lot@1234; SETTLEMENT_LAG_SESSIONS=UNKNOWN"
    assert explicit["rule_versions"]["note"] == "1 rule(s) recorded as UNKNOWN when the run started"

    known_row = rows["rep_all_known_pin"]
    assert known_row["code_revision"] == {"value": "def5678", "state": "pinned", "note": None}
    assert known_row["rule_versions"] == {"value": "LOT_SIZE=lot@1234; PRICE_LIMIT=lim@5678", "state": "pinned", "note": None}

    generated = rows[res.report.report_id]
    assert generated["rule_versions"]["state"] == "pinned"
    assert "COST_PROFILE=" in (generated["rule_versions"]["value"] or "")
    assert "UNKNOWN" in (generated["rule_versions"]["note"] or "")
    assert generated["code_revision"]["state"] in ("pinned", "unknown") and generated["code_revision"]["value"]
