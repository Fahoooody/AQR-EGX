"""The quant workbench through the local API: engines and experiments are read-only views of a separate experiment
register; the one write action (quant-run) sits behind the origin/token/JSON checks, records every accepted attempt as a
reproducible experiment, refuses bad input with nothing recorded, and serves only artifacts whose sha256 still matches.
Synthetic data only; no network."""
from __future__ import annotations

import hashlib
import warnings

import pytest

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.quant.experiments import QuantHome

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8797
ORIGIN = f"http://127.0.0.1:{PORT}"
W = {"origin": ORIGIN, "x-egx-session": "tok-q"}
PANEL = {"kind": "synthetic", "seed": 5, "n_assets": 4, "n_sessions": 150}
PARAMS = {"mode": "signal_study", "lookback": 20, "horizon": 5}
RUN = {"engine": "momentum", "panel": PANEL, "params": PARAMS, "seed": 1, "costs": None, "confirm": "RESEARCH_ONLY"}


def _client(home, mode="demo", **kw):
    st = load_settings(None, home=home, mode=mode)
    return TestClient(create_app(st, port=PORT, token="tok-q", **kw), base_url=ORIGIN), st


def _records(st):
    return QuantHome(st.home / "quant_workbench").list()


def test_engines_list_momentum_with_params_costs_and_capabilities(tmp_path):
    c, _ = _client(tmp_path)
    d = c.get("/api/v1/quant/engines").json()["data"]
    mom = next(e for e in d["engines"] if e["name"] == "momentum")
    assert {p["name"] for p in mom["params"]} >= {"lookback", "mode", "horizon"}
    assert "synthetic" in mom["available_panels"] and mom["uses_costs"]
    assert {f["name"] for f in d["cost_fields"]} >= {"spread_bps", "slippage_bps", "impact_bps_at_full_volume",
                                                     "borrow_bps_annual", "fee_profile"}
    assert "investment_validated" in d["capability_columns"]
    # the catalogue on screen is the catalogue that runs: nothing is silently missing. The one legitimate absence is
    # the optional GS Quant provider (T-055), and only with a reason naming the package and its install extra
    assert all(u["module"] == "gsquant" and "gs-quant" in u["error"] for u in d["unavailable"])


def test_demo_and_staged_panels_are_offered_only_where_they_are_allowed(tmp_path):
    demo_home, real_home, review = tmp_path / "demo", tmp_path / "real", tmp_path / "review"
    st = load_settings(None, home=demo_home, mode="demo")
    Store.open(st.db_path).close()                              # a demo home with a database
    c, _ = _client(demo_home, staging_home=review)
    panels = c.get("/api/v1/quant/engines").json()["data"]["available_panels"]
    assert "synthetic" in panels and "demo" in panels and "staged" not in panels
    c, _ = _client(real_home, mode="real", staging_home=review)
    panels = c.get("/api/v1/quant/engines").json()["data"]["available_panels"]
    assert "synthetic" in panels and "staged" in panels and "demo" not in panels
    c, _ = _client(real_home, mode="real")
    assert "staged" not in c.get("/api/v1/quant/engines").json()["data"]["available_panels"]
    d = c.post("/api/v1/actions/quant-run", headers=W, json={**RUN, "panel": {"kind": "demo"}}).json()["data"]
    assert not d["ok"] and "not available" in d["message"]


def test_write_protection_and_nothing_recorded_without_it(tmp_path):
    c, st = _client(tmp_path)
    assert c.post("/api/v1/actions/quant-run", json=RUN).status_code == 403
    assert c.post("/api/v1/actions/quant-run", headers={**W, "x-egx-session": "wrong"}, json=RUN).status_code == 403
    assert c.post("/api/v1/actions/quant-run", headers={**W, "origin": "http://evil.example"}, json=RUN).status_code == 403
    assert c.post("/api/v1/actions/quant-run", headers=W, json={**RUN, "confirm": "yes"}).status_code == 422
    assert _records(st) == []
    assert "quant-run" in c.get("/api/v1/session").json()["data"]["write_actions"]


def test_run_list_detail_export_repeat_and_tamper(tmp_path):
    c, st = _client(tmp_path)
    assert c.get("/api/v1/quant/experiments").json()["data"]["experiments"] == []
    d = c.post("/api/v1/actions/quant-run", headers=W, json=RUN).json()["data"]
    assert d["ok"] and d["status"] == "SUCCEEDED" and d["new"] and d["experiment_id"].startswith("qx_"), d
    eid = d["experiment_id"]
    rows = c.get("/api/v1/quant/experiments").json()["data"]["experiments"]
    assert [r["experiment_id"] for r in rows] == [eid]
    assert rows[0]["origin"] == "SYNTHETIC" and rows[0]["status"] == "SUCCEEDED" and 0 < len(rows[0]["summary"]) <= 8
    again = c.post("/api/v1/actions/quant-run", headers=W, json=RUN).json()["data"]
    assert again["ok"] and not again["new"] and again["experiment_id"] == eid and "already recorded" in again["message"].lower()
    assert len(_records(st)) == 1

    det = c.get(f"/api/v1/quant/experiments/{eid}").json()["data"]
    assert det["experiment"]["experiment_id"] == eid
    table = det["contents"]["signal_study"]
    assert table["kind"] == "table" and table["rows"] and len(table["rows"][0]) == len(table["columns"])
    assert table["truncated"] is False
    assert det["contents"]["implementation"]["kind"] == "json" and isinstance(det["contents"]["implementation"]["value"], dict)
    assert c.get("/api/v1/quant/experiments/qx_nope").status_code == 404

    ex = c.get(f"/api/v1/quant/experiments/{eid}/export/signal_study")
    assert ex.status_code == 200 and ex.headers["content-type"].startswith("text/csv")
    assert "attachment" in ex.headers["content-disposition"]
    rec = _records(st)[0]
    assert hashlib.sha256(ex.content).hexdigest() == rec.artifacts["signal_study"]["sha256"]
    assert c.get(f"/api/v1/quant/experiments/{eid}/export/implementation").headers["content-type"].startswith("application/json")
    assert c.get(f"/api/v1/quant/experiments/{eid}/export/nope").status_code == 404

    f = st.home / "quant_workbench" / rec.artifacts["signal_study"]["path"]
    f.write_bytes(f.read_bytes() + b"tampered\n")
    for url in (f"/api/v1/quant/experiments/{eid}/export/signal_study", f"/api/v1/quant/experiments/{eid}"):
        r = c.get(url)
        assert r.status_code == 409 and "sha256" in r.json()["error"]["message"], r.text


def test_invalid_input_is_refused_and_nothing_is_recorded(tmp_path):
    c, st = _client(tmp_path)
    bad = [{**RUN, "params": {**PARAMS, "lookback": 1}},                      # below the minimum
           {**RUN, "params": {**PARAMS, "nope": 1}},                          # unknown parameter
           {**RUN, "engine": "nope"},
           {**RUN, "panel": {"kind": "synthetic"}},                           # no seed
           {**RUN, "costs": {"spread_bps": -1}}]
    for body in bad:
        d = c.post("/api/v1/actions/quant-run", headers=W, json=body).json()["data"]
        assert not d["ok"] and d["experiment_id"] is None and d["message"].startswith("Refused"), (body, d)
    assert _records(st) == []


def test_compare_two_experiments(tmp_path):
    c, _ = _client(tmp_path)
    ids = [c.post("/api/v1/actions/quant-run", headers=W,
                  json={**RUN, "params": {**PARAMS, "lookback": lb}}).json()["data"]["experiment_id"] for lb in (20, 30)]
    d = c.get("/api/v1/quant/compare", params={"ids": ",".join(ids)}).json()["data"]
    assert d["same_engine"] and d["same_panel"] and [e["experiment_id"] for e in d["experiments"]] == ids
    assert d["metrics"]
    assert c.get("/api/v1/quant/compare", params={"ids": ids[0]}).status_code == 400
    assert c.get("/api/v1/quant/compare", params={"ids": f"{ids[0]},qx_nope"}).status_code == 404
