"""The research workbench through the local API (DR-010): reads change nothing; the two write actions take only bounded
settings behind the existing origin/token/JSON checks; unsupported models, paths, code, extra fields and real mode are
refused; nothing reaches a report. Isolated DEMO home; no network."""
from __future__ import annotations

import hashlib
import socket
import warnings

import pytest

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ops import demo

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8798
ORIGIN = f"http://127.0.0.1:{PORT}"
W = {"origin": ORIGIN, "x-egx-session": "tok-ml"}
RF = {"n_estimators": 20, "max_depth": 3, "min_samples_leaf": 20, "seed": 3}


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    h = tmp_path_factory.mktemp("mlhome")
    st = load_settings(None, home=h, mode="demo")
    s = demo.build(st)
    try:
        demo.replay(s, st, 2)
    finally:
        s.close()
    return h


@pytest.fixture
def no_network(monkeypatch):
    real = socket.socket.connect

    def guard(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"unexpected network connection to {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", guard)


def _client(home, mode="demo"):
    st = load_settings(None, home=home, mode=mode)
    return TestClient(create_app(st, port=PORT, token="tok-ml"), base_url=ORIGIN), st


def _reports(st):
    with Store.open_readonly(st.db_path) as s:
        return sorted((r[0], r[1]) for r in s.conn.execute("SELECT id, payload_hash FROM docs WHERE kind='DailyReport'"))


def test_overview_is_read_only_and_labelled_demo_research(home, no_network):
    c, st = _client(home)
    before = hashlib.sha256(st.db_path.read_bytes()).hexdigest()
    r = c.get("/api/v1/ml")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["context"] == "RESEARCH" and body["meta"]["demo"] is True
    d = body["data"]
    assert d["available"] and d["refusal"] is None and d["threshold"] == 0.5
    assert {m["model_id"] for m in d["catalogue"]} == {"base_rate", "random_forest", "lightgbm"}
    assert any("NOT VALIDATED" in x for x in d["limitations"])
    assert hashlib.sha256(st.db_path.read_bytes()).hexdigest() == before
    assert "ml-build-dataset" in c.get("/api/v1/session").json()["data"]["write_actions"]


def test_build_run_and_read_a_result_end_to_end(home, no_network):
    c, st = _client(home)
    reports = _reports(st)
    r = c.post("/api/v1/actions/ml-build-dataset", headers=W, json={"horizon": 5, "holdout_fraction": 0.2})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["ok"] and d["dataset_id"].startswith("mld_") and "DEMO research record only" in d["effect"]
    again = c.post("/api/v1/actions/ml-build-dataset", headers=W, json={"horizon": 5, "holdout_fraction": 0.2}).json()
    assert again["data"]["ok"] and again["data"]["dataset_id"] == d["dataset_id"] and "Already built" in again["data"]["message"]
    run = c.post("/api/v1/actions/ml-run", headers=W, json={"dataset_id": d["dataset_id"], "model_id": "random_forest",
                                                            "params": RF, "n_folds": 3}).json()["data"]
    assert run["ok"] and run["status"] == "COMPLETED" and run["run_id"].startswith("mlr_"), run
    detail = c.get(f"/api/v1/ml/runs/{run['run_id']}").json()["data"]
    assert detail["status"] == "COMPLETED" and detail["dataset"]["dataset_id"] == d["dataset_id"]
    res = detail["result"]
    assert len(res["folds"]) == 3 and res["summary"]["research"]["baseline"]["n"] == res["summary"]["research"]["model"]["n"]
    over = c.get("/api/v1/ml").json()["data"]
    assert [x["run_id"] for x in over["runs"]] == [run["run_id"]] and over["datasets"][0]["variations"] == 1
    rerun = c.post("/api/v1/actions/ml-run", headers=W, json={"dataset_id": d["dataset_id"], "model_id": "random_forest",
                                                              "params": RF, "n_folds": 3}).json()["data"]
    assert rerun["ok"] and rerun["run_id"] == run["run_id"] and "Not recomputed" in rerun["message"]
    assert _reports(st) == reports                                  # nothing reached a report
    assert detail["artifact_check"] == "OK"
    pred = st.home / "research" / "ml" / "demo" / res["artifact"]   # a modified predictions file is reported
    pred.write_bytes(pred.read_bytes() + b"tampered\n")
    again = c.get(f"/api/v1/ml/runs/{run['run_id']}").json()["data"]
    assert again["artifact_check"].startswith("ARTIFACT_MODIFIED")


@pytest.mark.parametrize("body,status", [
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "xgboost"}, 422),
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "random_forest", "script": "import os"}, 422),
    ({"dataset_id": "../../demo.sqlite", "model_id": "base_rate"}, 422),
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "base_rate", "params": {"x": [1]}}, 422),
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "base_rate", "n_folds": 50}, 422),
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "random_forest", "model_path": "C:/m.pkl"}, 422),
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "base_rate", "examine_holdout": "yes"}, 422),
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "base_rate", "examine_holdout": 1}, 422),
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "random_forest", "params": {"seed": True}}, 422),
    ({"dataset_id": "mld_0123456789abcdef0123", "model_id": "base_rate", "n_folds": 3.0}, 422),
])
def test_unsupported_models_paths_code_and_extra_fields_are_refused_before_anything_runs(home, body, status):
    c, _ = _client(home)
    r = c.post("/api/v1/actions/ml-run", headers=W, json=body)
    assert r.status_code == status, r.text
    r = c.post("/api/v1/actions/ml-build-dataset", headers=W, json={"horizon": 5, "csv_path": "C:/prices.csv"})
    assert r.status_code == 422
    assert c.post("/api/v1/actions/ml-build-dataset", headers=W, json={"horizon": True}).status_code == 422


def test_out_of_bound_params_and_unknown_datasets_are_refused_with_reasons(home):
    c, _ = _client(home)
    ds = c.post("/api/v1/actions/ml-build-dataset", headers=W, json={}).json()["data"]["dataset_id"]
    for params in ({"n_estimators": 100000}, {"criterion": "entropy"}, {"max_features": "all"}):
        d = c.post("/api/v1/actions/ml-run", headers=W, json={"dataset_id": ds, "model_id": "random_forest",
                                                              "params": params}).json()["data"]
        assert not d["ok"] and d["message"].startswith("Refused") and d["effect"] == "", d
    d = c.post("/api/v1/actions/ml-run", headers=W, json={"dataset_id": "mld_" + "0" * 20, "model_id": "base_rate"}).json()
    assert not d["data"]["ok"] and "no DEMO workbench dataset" in d["data"]["message"]
    assert c.get("/api/v1/ml/runs/mlr_" + "0" * 20).status_code == 404
    assert c.get("/api/v1/ml/runs/..%2F..%2Fdemo.sqlite").status_code == 404


def test_write_protection_applies_to_the_workbench_actions(home):
    c, _ = _client(home)
    body = {"horizon": 5}
    assert c.post("/api/v1/actions/ml-build-dataset", json=body).status_code == 403
    assert c.post("/api/v1/actions/ml-build-dataset", headers={**W, "x-egx-session": "wrong"}, json=body).status_code == 403
    assert c.post("/api/v1/actions/ml-build-dataset", headers={**W, "origin": "http://evil.example"},
                  json=body).status_code == 403
    assert c.post("/api/v1/actions/ml-build-dataset", headers={**W, "content-type": "text/plain"},
                  content=b'{"horizon": 5}').status_code == 415


def test_real_mode_refuses_the_pilot_without_taking_the_writer_lock(home, monkeypatch):
    c, st = _client(home, mode="real")
    from egxlab.ui import actions

    def no_lock(*a, **k):
        raise AssertionError("the writer lock must not be taken in real mode")
    monkeypatch.setattr(actions, "_with_writer", no_lock)
    for path, body in (("/api/v1/actions/ml-build-dataset", {"horizon": 5}),
                       ("/api/v1/actions/ml-run", {"dataset_id": "mld_" + "0" * 20, "model_id": "base_rate"})):
        d = c.post(path, headers=W, json=body).json()["data"]
        assert not d["ok"] and "DEMO data" in d["message"]
    assert not st.db_path.exists()
