"""Bounded training-only tuning of the DR-010 workbench: a declared, capped grid; every candidate is an ordinary workbench
run that never examines the holdout; the selection is the best pooled research score (ties to the earliest candidate);
trials are recorded append-only, failed ones included; a repeat reuses what is complete. DEMO home only, no network."""
from __future__ import annotations

import socket
import warnings
from datetime import date

import numpy as np
import pandas as pd
import pytest

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ops import demo
from egxlab.research.ml import models as M
from egxlab.research.ml import tuning as T
from egxlab.research.ml import workbench as W

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

GRID = {"n_estimators": [20], "max_depth": [2, 3], "min_samples_leaf": [20, 40]}      # 4 candidates
PORT = 8797
ORIGIN = f"http://127.0.0.1:{PORT}"
HDR = {"origin": ORIGIN, "x-egx-session": "tok-mlt"}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    real = socket.socket.connect

    def guard(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"unexpected network connection to {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", guard)


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    s = demo.build(st, with_strategy=False)
    s.close()
    return tmp_path, st


def _ds(s, h):
    return W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)[0]


def _counts(s):
    return {c.__name__: len(s.query(c)) for c in (W.MLRun, W.MLRunAttempt, W.MLRunResult, T.MLTuning, T.MLTuningResult)}


def _research(s, run_id, objective):
    done = [r for r in W.results(s, run_id).values() if r.status == "COMPLETED"]
    return done[0].summary["research"]["model"][objective] if done else None


# ------------------------------------------------------------------------------------------------ refusals
def test_refusals_happen_before_anything_is_recorded(home):
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        base = _counts(s)
        kw = dict(dataset_id=ds.dataset_id, model_id="random_forest", grid=GRID)

        def refused(match, **over):
            with pytest.raises(W.WorkbenchRefused, match=match):
                T.tune(s, h, over.pop("mode", "demo"), **{**kw, **over})
            assert _counts(s) == base

        refused("DEMO data", mode="real")
        refused("base_rate", model_id="base_rate", grid={})
        refused("unknown", grid={"criterion": ["gini"]})
        refused("seed", grid={"seed": [1, 2]})
        refused("at most 12", grid={"n_estimators": [10, 20, 30], "max_depth": [1, 2, 3, 4], "min_samples_leaf": [20, 30]})
        refused("at most 4", model_id="lightgbm", grid={"n_estimators": [20], "learning_rate": [0.1], "num_leaves": [4],
                                                         "max_depth": [2], "subsample": [0.8]})
        refused("at most 6", grid={"max_depth": [1, 2, 3, 4, 5, 6, 7]})
        refused("n_estimators", grid={"n_estimators": [20, 100000]})
        refused("at least one", grid={"max_depth": []})
        refused("at least one", grid={})
        refused("numbers or strings", grid={"max_depth": [True]})
        refused("objective", objective="accuracy")
        refused("n_folds", n_folds=50)
        refused("no DEMO workbench dataset", dataset_id="mld_" + "0" * 20)


def test_the_candidate_cap_is_twelve(home):
    h, st = home
    big = {"n_estimators": [10, 20, 30], "max_depth": [1, 2, 3, 4], "min_samples_leaf": [20, 30]}       # 24
    with pytest.raises(W.WorkbenchRefused, match="12"):
        T.candidates("random_forest", big)
    assert len(T.candidates("random_forest", {"n_estimators": [10, 20, 30], "max_depth": [1, 2, 3, 4]})) == 12


# ------------------------------------------------------------------------------- trials never see the holdout
def test_every_trial_is_a_stored_run_that_never_examines_the_holdout(home):
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        spec, res, new = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=GRID)
        assert new and res.status == "COMPLETED" and res.n_trials == len(res.trials) == 4
        assert (res.holdout_looks_before, res.holdout_looks_after) == (0, 0) and W.holdout_looks(s, ds.dataset_id) == 0
        for t in res.trials:
            run = s.get(W.MLRun, t["run_id"])
            assert run.holdout is None and run.params == spec.candidates[t["candidate_index"]]
            done = W.results(s, run.run_id)[f"{run.run_id}.a1"]
            assert done.result_id == t["result_id"] and "holdout" not in done.summary
            pred = pd.read_csv(W.ml_root(h, "demo") / done.artifact)
            assert set(pred["set"]) == {"fold"}
            assert (pd.to_datetime(pred["label_end"]).dt.date < date.fromisoformat(ds.holdout_start.isoformat())).all()
        assert [(x["model_id"], x["objective"], x["n_trials"]) for x in T.tunings(s)] == [("random_forest", "brier", 4)]


# --------------------------------------------------------------------------------------------- selection
@pytest.mark.parametrize("objective,best", [("brier", min), ("log_loss", min), ("auc", max)])
def test_the_selection_is_the_best_stored_research_score_recomputed_independently(home, objective, best):
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        spec, res, _ = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=GRID,
                              objective=objective)
        scores = [_research(s, t["run_id"], objective) for t in res.trials]
        assert all(v is not None for v in scores) and len(set(scores)) > 1
        want = scores.index(best(scores))                       # first index of the best value
        assert res.selected["candidate_index"] == want and res.selected["objective_value"] == scores[want]
        assert res.selected["params"] == spec.candidates[want] and res.selected["run_id"] == res.trials[want]["run_id"]
        assert res.objective_range == {"min": min(scores), "max": max(scores), "n_scored": 4}
        r = s.get(W.MLRun, res.selected["run_id"])
        done = [x for x in W.results(s, r.run_id).values()][0]
        assert res.selected["comparison"] == done.summary["research"]["comparison"]
        assert spec.direction == ("higher" if objective == "auc" else "lower") and spec.objective == objective


def test_a_tie_goes_to_the_first_candidate_in_declared_order(home):
    """With five features sqrt and log2 both pick two features per split, so the two forests are identical."""
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        for objective in ("brier", "auc"):                       # auc is "higher is better": ties still go to the first
            for order in (["sqrt", "log2"], ["log2", "sqrt"]):
                grid = {"n_estimators": [20], "max_features": order}
                spec, res, _ = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=grid,
                                      objective=objective)
                a, b = (_research(s, t["run_id"], objective) for t in res.trials)
                assert a == b and res.selected["candidate_index"] == 0
                assert res.selected["params"]["max_features"] == order[0]


def test_candidates_that_validate_identically_are_deduplicated_in_a_stable_order():
    c = T.candidates("random_forest", {"n_estimators": [20, 20.0, 25], "max_depth": [3, 2]})
    assert [(x["max_depth"], x["n_estimators"]) for x in c] == [(3, 20), (3, 25), (2, 20), (2, 25)]
    assert c == T.candidates("random_forest", {"max_depth": [3, 2], "n_estimators": [20, 20.0, 25]})
    assert all(x == M.validate_params("random_forest", x) for x in c) and all(x["seed"] == 7 for x in c)


def test_a_failing_candidate_is_a_failed_trial_never_selected_and_a_repeat_retries_it(home, monkeypatch):
    h, st = home
    real = M.fit_predict

    def flaky(model_id, params, *a, **k):
        if params.get("max_depth") == 2:
            raise RuntimeError("fit exploded")
        return real(model_id, params, *a, **k)
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        monkeypatch.setattr(M, "fit_predict", flaky)
        grid = {"n_estimators": [20], "max_depth": [2, 3]}
        spec, res, new = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=grid)
        assert new and res.status == "PARTIAL" and res.n_trials == 2 and res.result_id == f"{spec.tuning_id}.r1"
        bad, good = res.trials
        assert bad["status"] == "FAILED" and bad["objective_value"] is None and "fit exploded" in bad["unavailable_reason"]
        assert good["status"] == "COMPLETED" and res.selected["candidate_index"] == 1
        assert res.objective_range["n_scored"] == 1
        assert any("among 2 trials" in n for n in res.notes)                   # failed trials are counted in the note
        monkeypatch.setattr(M, "fit_predict", real)
        before = _counts(s)
        spec2, res2, new2 = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=grid)
        assert spec2 == spec and new2 and res2.result_id == f"{spec.tuning_id}.r2" and res2.status == "COMPLETED"
        assert [t["status"] for t in res2.trials] == ["COMPLETED", "COMPLETED"]
        after = _counts(s)
        assert after["MLRun"] == before["MLRun"] and after["MLTuning"] == before["MLTuning"] == 1
        assert after["MLTuningResult"] == 2 and after["MLRunAttempt"] == before["MLRunAttempt"] + 1       # only the retry
        assert [x["status"] for x in W.run_view(s, s.get(W.MLRun, bad["run_id"]))["attempts"]] == ["FAILED", "COMPLETED"]
        assert [r["result_id"] for r in T.tuning_detail(s, spec.tuning_id)["results"]] == [res.result_id, res2.result_id]
        assert s.get(T.MLTuningResult, res.result_id) == res                   # the first result is unchanged
        spec3, res3, new3 = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=grid)
        assert (spec3, res3, new3) == (spec, res2, False)                      # the latest COMPLETED result, not r1
        assert _counts(s) == after


def test_a_repeat_of_a_completed_tuning_changes_nothing(home):
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        a = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=GRID)
        before = _counts(s)
        b = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=GRID)
        assert b[0] == a[0] and b[1] == a[1] and a[2] and not b[2]
        assert _counts(s) == before and before["MLTuning"] == 1 and before["MLTuningResult"] == 1
        other = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=GRID, n_folds=3)
        assert other[0].tuning_id != a[0].tuning_id and other[2]


# ----------------------------------------------------------------------------------------------- notes
def test_the_selection_bias_note_is_always_recorded_and_a_prior_holdout_look_is_warned(home):
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        _, res, _ = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=GRID)
        assert any("optimistically biased by selection among 4 trials" in n and "no multiple-testing correction" in n
                   for n in res.notes)
        assert not any("already examined" in n for n in res.notes)
        W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate", examine_holdout=True)
        assert W.holdout_looks(s, ds.dataset_id) == 1
        _, res2, _ = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                            grid={"n_estimators": [20], "max_depth": [4, 5]})
        assert (res2.holdout_looks_before, res2.holdout_looks_after) == (1, 1)
        assert any("already examined" in n and "no longer an untouched test" in n for n in res2.notes)


def test_a_holdout_look_during_tuning_would_be_caught(home, monkeypatch):
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        real = W.run

        def peek(*a, **k):
            return real(*a, **{**k, "examine_holdout": True})
        monkeypatch.setattr(W, "run", peek)
        with pytest.raises(AssertionError, match="holdout"):
            T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                   grid={"n_estimators": [20], "max_depth": [2]})
        assert _counts(s)["MLTuningResult"] == 0


def test_the_holdout_invariant_is_an_explicit_check_on_every_trial_run(home, monkeypatch):
    """Not an assert (stripped by -O) and not only the look counter: a trial run with a holdout plan is refused even if the
    counter were blind to it."""
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        real = W.run

        def peek(*a, **k):
            return real(*a, **{**k, "examine_holdout": True})
        monkeypatch.setattr(W, "run", peek)
        monkeypatch.setattr(W, "own_holdout_looks", lambda *a, **k: 0)
        with pytest.raises(AssertionError, match="holdout"):
            T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                   grid={"n_estimators": [20], "max_depth": [2]})
        assert _counts(s)["MLTuningResult"] == 0


def test_a_non_finite_objective_is_unavailable_and_never_selected(home, monkeypatch):
    h, st = home
    real = M.fit_predict

    def nan_for_depth_2(model_id, params, X_tr, y_tr, X_te):
        p, diag = real(model_id, params, X_tr, y_tr, X_te)
        return (np.full(len(X_te), np.nan) if params.get("max_depth") == 2 else p), diag
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        monkeypatch.setattr(M, "fit_predict", nan_for_depth_2)
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            spec, res, _ = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                                  grid={"n_estimators": [20], "max_depth": [2, 3]})
        bad, good = res.trials
        assert bad["objective_value"] is None and "not finite" in bad["unavailable_reason"]
        assert good["objective_value"] is not None and res.selected["candidate_index"] == 1
        assert res.objective_range["n_scored"] == 1


# ------------------------------------------------------------------ cumulative search size and equivalent grids
def test_repeated_tunings_report_the_cumulative_research_runs_and_tunings_on_the_dataset(home):
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=GRID)                    # 4 runs
        W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")                                    # a single run
        _, res2, _ = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                            grid={"n_estimators": [20], "max_depth": [4, 5]})                                  # 2 more
        assert res2.n_trials == 2
        assert res2.research_runs_on_dataset == {"total": 7, "by_model": {"base_rate": 1, "random_forest": 6}}
        assert res2.tunings_on_dataset == 2
        note = next(n for n in res2.notes if n.startswith("SELECTION BIAS"))
        assert "among 2 trials in this tuning" in note and "7 research runs (6 of random_forest)" in note
        assert "2 tuning(s)" in note and f"on this dataset ({ds.dataset_id})" in note
        explicit = [r for r in s.query(W.MLRun) if r.dataset_id == ds.dataset_id and r.holdout is None]
        assert len(explicit) == 7                                                      # recomputed independently


def test_equivalent_grids_are_one_tuning(home):
    h, st = home
    with Store.open(st.db_path) as s:
        ds = _ds(s, h)
        first = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                       grid={"n_estimators": [20], "max_depth": [2]})
        before = _counts(s)
        for g in ({"n_estimators": [20.0], "max_depth": [2]}, {"n_estimators": ["20"], "max_depth": [2]},
                  {"n_estimators": [20, 20], "max_depth": [2]}):
            spec, res, new = T.tune(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=g)
            assert spec.tuning_id == first[0].tuning_id and not new and res == first[1]
        assert _counts(s) == before and before["MLTuning"] == 1


# ------------------------------------------------------------------------- holdouts of overlapping datasets
def test_an_examined_holdout_of_an_overlapping_dataset_is_recorded_and_warned(home):
    """Two datasets on the same DEMO bars: a holdout look on A means B's selection used outcomes from A's holdout."""
    h, st = home
    with Store.open(st.db_path) as s:
        a = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.3)[0]
        b = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.1)[0]
        grid = {"n_estimators": [20], "max_depth": [2]}
        _, clean, _ = T.tune(s, h, "demo", dataset_id=b.dataset_id, model_id="random_forest", grid=grid)
        assert clean.overlapping_examined_holdouts == [] and not any("share sessions" in n for n in clean.notes)
        W.run(s, h, "demo", dataset_id=a.dataset_id, model_id="base_rate", examine_holdout=True)
        assert W.holdout_looks(s, a.dataset_id) == 1 and W.own_holdout_looks(s, b.dataset_id) == 0
        assert W.holdout_looks(s, b.dataset_id) == 1                           # overlap-aware: A's examined holdout reaches B
        _, res, _ = T.tune(s, h, "demo", dataset_id=b.dataset_id, model_id="random_forest", grid={**grid, "max_depth": [3]})
        assert res.holdout_looks_before == 0                                   # B's own count does not see A's look
        assert res.overlapping_examined_holdouts == [{"dataset_id": a.dataset_id, "holdout_start": a.holdout_start.isoformat(),
                                                      "data_end": a.data_end.isoformat(), "looks": 1}]
        warn = next(n for n in res.notes if n.startswith("WARNING: dataset(s)"))
        assert a.dataset_id in warn and "share sessions with this dataset" in warn and "1 look(s)" in warn
        assert "neither holdout is an untouched test for it" in warn
        bias = next(n for n in res.notes if n.startswith("SELECTION BIAS"))
        assert f"an explicit holdout run on this dataset ({b.dataset_id}) while no overlapping dataset's holdout has been examined" in bias


# -------------------------------------------------------------------------------------------------- API
@pytest.fixture(scope="module")
def api_home(tmp_path_factory):
    h = tmp_path_factory.mktemp("mltune")
    st = load_settings(None, home=h, mode="demo")
    s = demo.build(st)
    try:
        demo.replay(s, st, 2)
    finally:
        s.close()
    return h


def _client(h, mode="demo"):
    st = load_settings(None, home=h, mode=mode)
    return TestClient(create_app(st, port=PORT, token="tok-mlt"), base_url=ORIGIN), st


def test_the_api_runs_lists_and_details_a_tuning(api_home):
    c, st = _client(api_home)
    assert "ml-tune" in c.get("/api/v1/session").json()["data"]["write_actions"]
    ds = c.post("/api/v1/actions/ml-build-dataset", headers=HDR, json={}).json()["data"]["dataset_id"]
    body = {"dataset_id": ds, "model_id": "random_forest", "n_folds": 3, "objective": "brier",
            "grid": {"n_estimators": [20], "max_depth": [2, 3]}}
    r = c.post("/api/v1/actions/ml-tune", headers=HDR, json=body)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["ok"] and d["tuning_id"].startswith("mlt_") and d["status"] == "COMPLETED", d
    assert "DEMO research record only" in d["effect"]
    again = c.post("/api/v1/actions/ml-tune", headers=HDR, json=body).json()["data"]
    assert again["ok"] and again["tuning_id"] == d["tuning_id"] and "Already completed" in again["message"]
    over = c.get("/api/v1/ml").json()["data"]
    row = next(x for x in over["tunings"] if x["tuning_id"] == d["tuning_id"])
    kinds = {m["model_id"]: {p["name"]: p["type"] for p in m["params"]} for m in over["catalogue"]}   # for decimal entry
    assert kinds["lightgbm"]["colsample_bytree"] == kinds["lightgbm"]["reg_lambda"] == "number"
    assert kinds["lightgbm"]["max_depth"] == kinds["random_forest"]["max_depth"] == "integer"
    assert kinds["random_forest"]["max_features"] == "string"
    assert row["model_id"] == "random_forest" and row["objective"] == "brier" and row["n_trials"] == 2
    assert row["status"] == "COMPLETED" and row["selected_params"]["max_depth"] in (2, 3) and row["created_at"]
    det = c.get(f"/api/v1/ml/tunings/{d['tuning_id']}").json()["data"]
    assert det["tuning"]["tuning_id"] == d["tuning_id"] and len(det["results"]) == 1 and det["holdout_looks"] == 0
    assert len(det["results"][0]["trials"]) == 2 and any("selection" in n.lower() for n in det["results"][0]["notes"])
    assert c.get("/api/v1/ml/tunings/mlt_" + "0" * 20).status_code == 404
    assert c.get("/api/v1/ml/tunings/..%2F..%2Fdemo.sqlite").status_code == 404


@pytest.mark.parametrize("over", [
    {"grid": {"seed": [1, 2]}},
    {"model_id": "base_rate"},
    {"grid": {}},
    {"grid": {"max_depth": []}},
    {"grid": {"max_depth": [1, 2, 3, 4, 5, 6, 7]}},
    {"grid": {"a": [1], "b": [1], "c": [1], "d": [1], "e": [1]}},
    {"grid": {"max_depth": [[1]]}},
    {"grid": {"max_depth": [True]}},
    {"objective": "accuracy"},
    {"n_folds": 50},
    {"examine_holdout": True},
])
def test_the_api_refuses_bad_payloads_before_anything_runs(api_home, over):
    c, st = _client(api_home)
    body = {"dataset_id": "mld_" + "0" * 20, "model_id": "random_forest", "grid": {"max_depth": [2, 3]}, **over}
    assert c.post("/api/v1/actions/ml-tune", headers=HDR, json=body).status_code == 422


def test_the_api_reports_server_side_refusals_and_real_mode_never_takes_the_lock(api_home, monkeypatch):
    c, st = _client(api_home)
    d = c.post("/api/v1/actions/ml-tune", headers=HDR, json={
        "dataset_id": "mld_" + "0" * 20, "model_id": "random_forest", "grid": {"max_depth": [2]}}).json()["data"]
    assert not d["ok"] and d["message"].startswith("Refused") and d["effect"] == ""
    ds = c.post("/api/v1/actions/ml-build-dataset", headers=HDR, json={}).json()["data"]["dataset_id"]
    d = c.post("/api/v1/actions/ml-tune", headers=HDR, json={
        "dataset_id": ds, "model_id": "random_forest", "grid": {"n_estimators": [100000]}}).json()["data"]
    assert not d["ok"] and "n_estimators" in d["message"]
    from egxlab.ui import actions

    def no_lock(*a, **k):
        raise AssertionError("the writer lock must not be taken in real mode")
    monkeypatch.setattr(actions, "_with_writer", no_lock)
    c2, _ = _client(api_home, mode="real")
    d = c2.post("/api/v1/actions/ml-tune", headers=HDR, json={
        "dataset_id": ds, "model_id": "random_forest", "grid": {"max_depth": [2]}}).json()["data"]
    assert not d["ok"] and "DEMO data" in d["message"]


# ------------------------------------------------------------------ T-042: exposure, messages and look labels
def test_a_tuning_on_a_later_dataset_records_and_shows_its_research_exposure_of_an_older_holdout(home):
    h, st = home
    with Store.open(st.db_path) as s:
        a = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.3)[0]
        b = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.1)[0]
        spec, res, _ = T.tune(s, h, "demo", dataset_id=b.dataset_id, model_id="random_forest",
                              grid={"n_estimators": [20], "max_depth": [2, 3]})
        exp = W.research_exposure(s, a, h, "demo")
        assert len(exp) == 1 and exp[0]["dataset_id"] == b.dataset_id and exp[0]["sessions"] > 0
        assert exp[0]["tuning_ids"] == [spec.tuning_id] and sorted(exp[0]["run_ids"]) == sorted(t["run_id"] for t in res.trials)
        note = next(n for n in res.notes if n.startswith("RESEARCH EXPOSURE"))
        assert a.dataset_id in note and f"{exp[0]['sessions']} session(s)" in note and "not a holdout look" in note
        assert W.holdout_looks(s, a.dataset_id) == 0 and res.overlapping_examined_holdouts == []
        det = T.tuning_detail(s, spec.tuning_id)
        assert det["holdout_looks_shared"] == W.holdout_looks(s, b.dataset_id) and det["holdout_looks_own"] == 0
        r0 = det["results"][0]
        assert (r0["holdout_looks_own_before"], r0["holdout_looks_own_after"]) == (0, 0)
        assert "holdout_looks_before" in r0                                   # the saved names are unchanged
        W.run(s, h, "demo", dataset_id=a.dataset_id, model_id="base_rate", examine_holdout=True)
        det = T.tuning_detail(s, spec.tuning_id)
        assert det["holdout_looks"] == det["holdout_looks_shared"] == 1 and det["holdout_looks_own"] == 0


def test_the_action_messages_say_the_looks_overlaps_and_exposure_in_plain_words(home):
    h, st = home
    c, _ = _client(h)
    mk = lambda f: c.post("/api/v1/actions/ml-build-dataset", headers=HDR, json={"holdout_fraction": f}).json()["data"]["dataset_id"]
    a, b = mk(0.3), mk(0.1)
    run = lambda ds, **kw: c.post("/api/v1/actions/ml-run", headers=HDR, json={"dataset_id": ds, "model_id": "base_rate", **kw}).json()["data"]
    r = run(b)                                                      # research on B scores sessions inside A's holdout
    assert r["ok"] and a in r["message"] and "research exposure" in r["message"] and "not a holdout look" in r["message"]
    t = c.post("/api/v1/actions/ml-tune", headers=HDR, json={"dataset_id": b, "model_id": "random_forest", "n_folds": 3,
                                                             "grid": {"n_estimators": [20], "max_depth": [2, 3]}}).json()["data"]
    assert t["ok"] and "The holdout was not examined" in t["message"]
    assert a in t["message"] and "research exposure" in t["message"]
    first = run(a, examine_holdout=True)                            # A's holdout: a look, already exposed to B's research
    assert first["ok"] and "counted as a holdout look" in first["message"] and "exposed to research" in first["message"]
    assert b in first["message"]
    second = run(b, examine_holdout=True)                           # B's holdout: overlaps A's examined holdout
    assert "counted as a holdout look" in second["message"] and "overlap" in second["message"] and a in second["message"]
    assert run(a, examine_holdout=True)["message"].startswith("Already completed")     # a repeat adds no look and says so
    t2 = c.post("/api/v1/actions/ml-tune", headers=HDR, json={"dataset_id": b, "model_id": "random_forest", "n_folds": 3,
                                                              "grid": {"n_estimators": [20], "max_depth": [2, 4]}}).json()["data"]
    assert "WARNING" in t2["message"] and "share sessions" in t2["message"]       # the examined overlap reaches the message


def test_both_look_counts_are_labelled_shared_and_own_in_the_api(home):
    h, st = home
    c, _ = _client(h)
    a = c.post("/api/v1/actions/ml-build-dataset", headers=HDR, json={"holdout_fraction": 0.3}).json()["data"]["dataset_id"]
    b = c.post("/api/v1/actions/ml-build-dataset", headers=HDR, json={"holdout_fraction": 0.1}).json()["data"]["dataset_id"]
    r = c.post("/api/v1/actions/ml-run", headers=HDR, json={"dataset_id": a, "model_id": "base_rate",
                                                            "examine_holdout": True}).json()["data"]
    over = c.get("/api/v1/ml").json()["data"]
    rows = {d["dataset_id"]: d for d in over["datasets"]}
    assert (rows[a]["holdout_looks_shared"], rows[a]["holdout_looks_own"]) == (1, 1)
    assert (rows[b]["holdout_looks_shared"], rows[b]["holdout_looks_own"]) == (1, 0)     # A's look reaches B, B has none of its own
    assert rows[b]["holdout_looks"] == rows[b]["holdout_looks_shared"]
    det = c.get(f"/api/v1/ml/runs/{r['run_id']}").json()["data"]
    assert (det["holdout_looks_shared"], det["holdout_looks_own"]) == (1, 1) and det["holdout_looks"] == 1
    assert det["dataset"]["research_exposure"] == []


def test_the_tune_message_includes_the_selection_bias_note(home):
    h, st = home
    c, _ = _client(h)
    ds = c.post("/api/v1/actions/ml-build-dataset", headers=HDR, json={}).json()["data"]["dataset_id"]
    t = c.post("/api/v1/actions/ml-tune", headers=HDR, json={"dataset_id": ds, "model_id": "random_forest", "n_folds": 3,
                                                             "grid": {"n_estimators": [20], "max_depth": [2, 3]}}).json()["data"]
    assert "SELECTION BIAS" in t["message"] and "The holdout was not examined" in t["message"]
