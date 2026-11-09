"""The GS Quant provider (T-055): wiring Goldman's offline gs-quant functions to the admitted panel.

Two worlds, both tested: with the optional package installed the provider runs through the normal workbench entry
points and keeps GS conventions (volatility in annualized percent, drawdown a negative ratio); without it the engine
stays declared and visibly unavailable with an install hint, and the rest of the lab is unaffected. Goldman's formulas
are NOT re-derived or benchmarked (owner decision): the checks here are admission (gaps/masks never filled), units and
signs, session dates, offline operation, and saved-result provenance.
"""
from __future__ import annotations

import hashlib
import json
import socket
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.quant import panel as P
from egxlab.quant import workbench as W
from egxlab.quant.experiments import QuantHome
from egxlab.staging.core import StagedBar, StagedSeries, put_series

try:
    import gs_quant
    HAVE_GS = True
except ImportError:
    HAVE_GS = False

needs_gs = pytest.mark.skipif(not HAVE_GS, reason="optional gs-quant not installed; the absence tests still run")
NOW = datetime(2026, 11, 7, 12, tzinfo=timezone.utc)
PORT = 8794
ORIGIN = f"http://127.0.0.1:{PORT}"
HDR = {"origin": ORIGIN, "x-egx-session": "tok-t055"}
PANEL_SPEC = {"kind": "synthetic", "seed": 7, "n_assets": 3, "n_sessions": 120}


def _panel(closes: dict[str, list[float]], withheld: dict[str, list[bool]] | None = None) -> P.ResearchPanel:
    sessions = P.sun_thu_sessions(date(2026, 1, 4), len(next(iter(closes.values()))))
    c = pd.DataFrame(closes, index=pd.Index(sessions, name="session"), dtype=float)
    w = pd.DataFrame(withheld or {k: [False] * len(v) for k, v in closes.items()}, index=c.index)
    return P.ResearchPanel("SYNTHETIC", c, w)


def _run_direct(panel: P.ResearchPanel, window: int = 3, returns_type: str = "simple") -> W.EngineResult:
    spec, fn = W.ENGINES["gsquant"]
    return fn(panel, {"window": window, "returns_type": returns_type}, None, None)


def _client(home, mode="demo"):
    from starlette.testclient import TestClient
    from egxlab.api.app import create_app
    st = load_settings(None, home=home, mode=mode)
    return TestClient(create_app(st, port=PORT, token="tok-t055"), base_url=ORIGIN), st


# --------------------------------------------------------------------------- both worlds: the declared catalogue
def test_gsquant_is_declared_and_either_registered_or_visibly_unavailable():
    W.load_engines()
    assert "gsquant" in W.ENGINE_MODULES
    if HAVE_GS:
        assert "gsquant" in W.ENGINES
        spec = W.ENGINES["gsquant"][0]
        assert spec.name == "gsquant" and not spec.uses_costs and spec.evidence == "SYNTHETIC_ONLY"
        assert spec.capability["investment_validated"] == "NO" and spec.capability["production_data_eligible"] == "NO"
        assert {p.name for p in spec.params} == {"window", "returns_type"}
        assert W.unavailable_note("gsquant") == ""
    else:
        assert "gsquant" not in W.ENGINES
        note = W.unavailable_note("gsquant")
        assert "gs-quant" in note and "uv sync --extra gsquant" in note
        assert any(u["engine"] == "gsquant" and "gs-quant" in u["error"] for u in W.unavailable_engines())


@pytest.mark.skipif(HAVE_GS, reason="package installed; the absence path cannot occur in this environment")
def test_absent_provider_is_refused_by_name_and_records_nothing(tmp_path):
    q = QuantHome(tmp_path / "q")
    with pytest.raises(ValueError, match="unknown engine 'gsquant'") as e:
        W.run_experiment(q, "gsquant", panel_spec=PANEL_SPEC, params={})
    assert "gs-quant" in str(e.value)
    assert q.list() == []
    c, st = _client(tmp_path / "h")
    d = c.get("/api/v1/quant/engines").json()["data"]
    assert "gsquant" not in {x["name"] for x in d["engines"]}
    assert any(u["engine"] == "gsquant" and "gs-quant" in u["error"] for u in d["unavailable"])
    r = c.post("/api/v1/actions/quant-run", headers=HDR,
               json={"engine": "gsquant", "panel": PANEL_SPEC, "params": {}, "confirm": "RESEARCH_ONLY"}).json()["data"]
    assert r["ok"] is False and "gs-quant" in r["message"] and r["experiment_id"] is None
    assert QuantHome(st.home / "quant_workbench").list() == []


# --------------------------------------------------------------------------- package present: wiring and admission
@needs_gs
def test_gs_returns_equal_the_panel_contract_simple_and_log():
    p = _panel({"A": [10, 11, np.nan, 12, 13, 14], "B": [5, 5.5, 6, 6.6, 6.6, 7]},
               {"A": [False] * 6, "B": [False, False, False, False, True, False]})
    res = _run_direct(p)
    pd.testing.assert_frame_equal(res.artifacts["returns"], p.returns())
    res_log = _run_direct(p, returns_type="logarithmic")
    pd.testing.assert_frame_equal(res_log.artifacts["returns"], p.log_returns())
    r = res.artifacts["returns"]
    assert np.isnan(r["A"].iloc[2]) and np.isnan(r["A"].iloc[3])      # the gap never becomes a one-session return
    assert np.isnan(r["B"].iloc[4])                                   # the withheld return stays withheld


@needs_gs
def test_gs_conventions_percent_vol_negative_drawdown_and_session_dates():
    # holiday gap: drop one session from the Sun-Thu calendar; explicit annualization must survive irregular spacing
    p = _panel({"A": [100, 101, 102, 103, 104, 105, 106, 107], "B": [100, 99, 98, 97, 96, 95, 94, 93]})
    sessions = [d for i, d in enumerate(p.sessions) if i != 3]
    p = P.ResearchPanel("SYNTHETIC", p.close.loc[sessions], p.withheld.loc[sessions])
    res = _run_direct(p, window=3)
    vol, dd, std = res.artifacts["realized_vol_ann_pct"], res.artifacts["max_drawdown"], res.artifacts["rolling_std"]
    assert list(vol.index) == list(p.close.index)                     # session dates preserved, ramp-up is NaN
    assert (vol.dropna().to_numpy() >= 0).all()
    both = vol.notna() & std.notna()
    # GS unit convention (vol = std x sqrt(252) x 100), a units check, not a formula re-derivation
    np.testing.assert_allclose(vol[both].to_numpy(), std[both].to_numpy() * np.sqrt(252) * 100, rtol=1e-9)
    assert (dd["A"].dropna() == 0).all()                              # rising series: no drawdown
    assert dd["B"].iloc[0] == 0 and (dd["B"].iloc[1:] < 0).all()      # falling series: negative ratios (GS sign)
    assert res.summary["window"] == 3 and res.summary["sessions"] == 7


@needs_gs
def test_withheld_extreme_move_return_statistics_exclude_it_and_drawdown_discloses_the_raw_path():
    # the spike's ending returns are withheld; the usable return statistics must not see a 90x move
    p = _panel({"A": [10, 11, 1000, 12, 13, 14, 15, 16]},
               {"A": [False, False, True, True, False, False, False, False]})
    res = _run_direct(p, window=3)
    r = res.artifacts["returns"]["A"]
    assert np.isnan(r.iloc[2]) and np.isnan(r.iloc[3])
    assert r.dropna().abs().max() < 0.5
    assert res.artifacts["realized_vol_ann_pct"]["A"].dropna().max() < 100   # a leaked spike would be thousands of %
    assert res.artifacts["rolling_mean"]["A"].dropna().abs().max() < 0.5
    # GS max_drawdown runs on the RAW close path by design: the 1000 -> 12 collapse IS the worst drawdown, and the
    # saved result must say so rather than let a consumer read it as an unmasked-return statistic
    assert res.artifacts["per_security"].loc["A", "max_drawdown"] == pytest.approx(12 / 1000 - 1)
    spec = W.ENGINES["gsquant"][0]
    assert any("RAW close path" in lim and "withheld" in lim for lim in spec.limitations)
    assert "RAW closes, unmasked" in res.artifacts["provider"]["conventions"]["max_drawdown_input"]


@needs_gs
def test_missing_close_never_becomes_a_return_and_gs_window_conventions_hold():
    p = _panel({"A": [10, 11, np.nan, 12, 13, 14, 15, 16]})
    res = _run_direct(p, window=3)
    # the return contract is the admission-critical part: a gap never becomes a one-session return
    assert np.isnan(res.artifacts["returns"]["A"].iloc[2]) and np.isnan(res.artifacts["returns"]["A"].iloc[3])
    assert res.artifacts["returns"]["A"].isna().sum() == p.returns()["A"].isna().sum()
    # GS convention preserved: the max_drawdown path is a rolling-window statistic (min_periods=0, skips NaN), so a
    # missing-close session carries the window's worst drawdown, not an observation of that session; never positive
    dd = res.artifacts["max_drawdown"]["A"]
    assert (dd.dropna() <= 0).all()
    assert res.artifacts["per_security"].loc["A", "max_drawdown"] == pytest.approx(float(dd.min()))
    # falsify the carry-forward wording on a falling path: the gap session must carry the prior running worst
    q = _panel({"A": [10, 9, np.nan, 8, 8.5, 9]})
    dd2 = _run_direct(q, window=3).artifacts["max_drawdown"]["A"]
    assert dd2.iloc[1] == pytest.approx(-0.1) and dd2.iloc[2] == pytest.approx(-0.1)


@needs_gs
def test_offline_call_touches_no_network(monkeypatch):
    def no_connect(*a, **k):
        raise AssertionError("the GS Quant provider must not open a network connection")
    monkeypatch.setattr(socket.socket, "connect", no_connect)
    monkeypatch.setattr(socket, "create_connection", no_connect)
    p = _panel({"A": [10, 11, 12, 13, 14, 15]})
    res = _run_direct(p)
    assert res.summary["provider"] == "GS Quant"


@needs_gs
def test_window_refusals_and_parameter_validation(tmp_path):
    q = QuantHome(tmp_path / "q")
    rec, new = W.run_experiment(q, "gsquant", panel_spec={**PANEL_SPEC, "n_sessions": 40},
                                params={"window": 40}, seed=None)
    assert new and rec.status == "REFUSED" and "window" in (rec.error or "")
    with pytest.raises(ValueError, match="window"):
        W.run_experiment(q, "gsquant", panel_spec=PANEL_SPEC, params={"window": 1})
    with pytest.raises(ValueError, match="returns_type"):
        W.run_experiment(q, "gsquant", panel_spec=PANEL_SPEC, params={"returns_type": "absolute"})


@needs_gs
def test_saved_provenance_provider_version_and_reproducibility(tmp_path):
    q = QuantHome(tmp_path / "q")
    rec, new = W.run_experiment(q, "gsquant", panel_spec=PANEL_SPEC, params={"window": 21}, seed=None)
    assert new and rec.status == "SUCCEEDED", rec.error
    assert rec.engine == "gsquant" and rec.engine_version.startswith("gsquant-provider/1+")
    assert rec.summary["provider"] == "GS Quant" and rec.summary["gs_quant_version"] == gs_quant.__version__
    assert rec.origin == "SYNTHETIC" and "SYNTHETIC" in rec.label
    impl = json.loads(q.artifact(rec.experiment_id, "implementation")[0])
    assert impl["gs-quant"] == gs_quant.__version__
    prov = json.loads(q.artifact(rec.experiment_id, "provider")[0])
    assert prov["package"] == "gs-quant" and prov["package_version"] == gs_quant.__version__
    assert prov["pinned_release"] == "2.2.5" and prov["version_matches_pin"] is True
    assert prov["gs_session_required"] is False
    assert any("RAW close path" in lim for lim in rec.limitations)     # the drawdown disclosure is persisted
    assert "min skips NaN" in prov["conventions"]["missing_close_sessions"]
    again, reused = W.run_experiment(q, "gsquant", panel_spec=PANEL_SPEC, params={"window": 21}, seed=None)
    assert not reused and again.experiment_id == rec.experiment_id
    other, _ = W.run_experiment(q, "gsquant", panel_spec=PANEL_SPEC, params={"window": 10}, seed=None)
    assert other.experiment_id != rec.experiment_id


@needs_gs
def test_staged_admission_path_masks_and_provenance(tmp_path):
    s = Store.open(tmp_path / "review.sqlite")
    try:
        sessions = P.sun_thu_sessions(date(2025, 1, 5), 133)
        sessions = [d for i, d in enumerate(sessions) if i not in (40, 41, 42)]
        bars = [StagedBar(session=d, close=str(round(10 + 0.01 * i, 2)), volume="100")
                for i, d in enumerate(sessions)]
        series = StagedSeries(source="EGX_PUBLIC_BETA", source_symbol="AAAA.CA", isin="EGS00000A011", currency="EGP",
                              price_basis="UNKNOWN", raw_sha256="a" * 64, fetched_at="2025-08-01T17:30:00+00:00",
                              bars=bars, raw_verified=True,
                              provider_actions=[{"date": "2025-02-04", "event_kind": "SPLIT"}],
                              provenance={"basis_status": "EVENT_CONSISTENT", "parse_check": {"status": "MATCH"}})
        put_series(s, series)
        q = QuantHome(tmp_path / "q")
        rec, new = W.run_experiment(q, "gsquant", panel_spec={"kind": "staged", "isins": ["EGS00000A011"]},
                                    params={"window": 21}, seed=None, staging_store=s, now=NOW)
        assert new and rec.status == "SUCCEEDED", rec.error
        assert rec.origin == "STAGED_RESEARCH" and "RESEARCH_ONLY" in rec.label
        assert rec.panel["provenance"]["selection_policy"] == P.STAGED_SELECTION
        table = q.table(rec.experiment_id, "returns")
        col = table["EGS00000A011"]
        assert col.isna().sum() >= 4                       # the 3-session gap plus the SPLIT-masked return
    finally:
        s.close()


@needs_gs
def test_the_normal_api_entry_point_runs_lists_and_exports_the_provider(tmp_path):
    c, st = _client(tmp_path / "h")
    d = c.get("/api/v1/quant/engines").json()["data"]
    gs = next(e for e in d["engines"] if e["name"] == "gsquant")
    assert {p["name"] for p in gs["params"]} == {"window", "returns_type"} and not gs["uses_costs"]
    assert "synthetic" in gs["available_panels"]
    body = {"engine": "gsquant", "panel": PANEL_SPEC, "params": {"window": 21}, "seed": None, "costs": None,
            "confirm": "RESEARCH_ONLY"}
    r = c.post("/api/v1/actions/quant-run", headers=HDR, json=body).json()["data"]
    assert r["ok"] and r["status"] == "SUCCEEDED" and r["new"], r
    eid = r["experiment_id"]
    det = c.get(f"/api/v1/quant/experiments/{eid}").json()["data"]
    assert det["experiment"]["engine"] == "gsquant"
    assert det["contents"]["provider"]["kind"] == "json"
    assert det["contents"]["provider"]["value"]["package_version"] == gs_quant.__version__
    table = det["contents"]["per_security"]
    assert table["kind"] == "table" and len(table["rows"]) == 3
    ex = c.get(f"/api/v1/quant/experiments/{eid}/export/returns")
    assert ex.status_code == 200 and ex.headers["content-type"].startswith("text/csv")
    rec = QuantHome(st.home / "quant_workbench").get(eid)
    assert hashlib.sha256(ex.content).hexdigest() == rec.artifacts["returns"]["sha256"]
    rows = c.get("/api/v1/quant/experiments").json()["data"]["experiments"]
    assert rows[0]["engine"] == "gsquant"
    assert any(item["key"] == "provider" and item["value"] == "GS Quant" for item in rows[0]["summary"])