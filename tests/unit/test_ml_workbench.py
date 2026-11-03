"""Research workbench pilot (DR-010): causal datasets, purged chronological folds, the base-rate baseline on the same
examples, immutable records and artifacts, honest failure states. Synthetic bars and an isolated DEMO home only; no
network, no real home, nothing feeds a report."""
from __future__ import annotations

import socket
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab import marketdata as md
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ops import demo
from egxlab.research.ml import dataset as D
from egxlab.research.ml import models as M
from egxlab.research.ml import workbench as W

UTC = timezone.utc
SMALL_RF = {"n_estimators": 20, "max_depth": 3, "min_samples_leaf": 20, "seed": 11}


# ------------------------------------------------------------------------------------------ synthetic bars
def _bars(n=60, secs=("A", "B"), close=None, skip=(), vol=None):
    cal = [date(2024, 1, 1) + timedelta(days=i) for i in range(n)]
    rng = np.random.default_rng(5)
    rows = []
    for s in secs:
        px = 10.0
        for i, d in enumerate(cal):
            px = close(s, i) if close else px * float(np.exp(rng.normal(0, 0.02)))
            if (s, i) in skip:
                continue
            rows.append({"security_id": s, "session": d, "close": px, "volume": (vol(s, i) if vol else 1000.0),
                         "available_at": datetime(d.year, d.month, d.day, 13, tzinfo=UTC).isoformat(),
                         "recorded_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat()})
    return pd.DataFrame(rows), cal


def _rows(df, actions=(), h=5):
    return D.build_rows(df, list(actions), horizon=h, knowledge="available")


def test_unknown_tail_outcomes_are_never_a_class():
    """The LSE script turned `(future_close > close)` into 0 for rows whose future close was unknown."""
    df, cal = _bars(40)
    rows, excl = _rows(df)
    tail = rows[rows["session"] > cal[-6]]
    assert len(tail) == 2 * 5 and (tail["label_status"] == D.TAIL).all() and tail[D.LABEL_ID].isna().all()
    assert excl["LABEL_UNLABELLED_TAIL"] == 10
    lab = rows[rows["label_status"] == D.LABELLED]
    assert lab[D.LABEL_ID].notna().all() and set(lab[D.LABEL_ID]) <= {0, 1}
    assert (lab["label_end"] == [cal[cal.index(s) + 5] for s in lab["session"]]).all()


def test_missing_sessions_duplicates_invalid_values_and_no_trade_have_explicit_outcomes():
    df, cal = _bars(60, skip={("A", 30)})
    dup = df[(df["security_id"] == "B") & (df["session"] == cal[25])].assign(close=99.0)
    df = pd.concat([df, dup], ignore_index=True)
    df.loc[(df["security_id"] == "B") & (df["session"] == cal[45]), "close"] = 0.0
    rows, excl = _rows(df)
    assert excl["DUPLICATE_ROW"] == 2 and excl["INVALID_VALUE"] == 1
    assert not ((rows["security_id"] == "A") & (rows["session"] == cal[30])).any()
    # A: feature windows t-20..t that contain session 30 (t = 31..50) are excluded, never bridged
    a = rows[rows["security_id"] == "A"]
    assert not a["session"].between(cal[31], cal[50]).any()
    # A: label windows t..t+5 that contain session 30 (t = 25..29) are kept as rows but never labelled
    assert set(a.loc[a["session"].between(cal[25], cal[29]), "label_status"]) == {"EXCLUDED_MISSING_SESSION_IN_WINDOW"}
    df2, _ = _bars(60, vol=lambda s, i: 0.0 if (s, i) == ("A", 40) else 1000.0)
    _, excl2 = _rows(df2)
    assert excl2["NO_TRADE_IN_WINDOW"] == 20                        # t = 40..59 for A: session 40 is in the window


def test_a_corporate_action_inside_a_window_excludes_it_and_a_rename_does_not():
    df, cal = _bars(60)
    split = C.CorporateAction(action_id="ca_t_split", security_id="A", action_type=C.CorporateActionType.STOCK_SPLIT,
                              origin=C.Origin.FIXTURE, ex_date=cal[35], ratio_new=Decimal(2), ratio_old=Decimal(1))
    rename = C.CorporateAction(action_id="ca_t_ren", security_id="B", action_type=C.CorporateActionType.RENAME,
                               origin=C.Origin.FIXTURE, ex_date=cal[35])
    rows, excl = _rows(df, [split, rename])
    a, b = rows[rows["security_id"] == "A"], rows[rows["security_id"] == "B"]
    assert excl["CORPORATE_ACTION_IN_WINDOW"] == 20                 # t = 35..54: cal[t-20] < ex <= cal[t]
    assert set(a.loc[a["session"].between(cal[30], cal[34]), "label_status"]) == {"EXCLUDED_CORPORATE_ACTION_IN_WINDOW"}
    assert len(b) == 60 - 20 and (b["label_status"].isin([D.LABELLED, D.TAIL])).all()


def test_features_and_labels_use_no_later_data():
    """Perturbing every bar after session k changes no feature at or before k and no label that ended by k."""
    df, cal = _bars(80)
    rows, _ = _rows(df)
    k = cal[55]
    later = df["session"] > k
    rng = np.random.default_rng(9)
    df2 = df.copy()
    df2.loc[later, "close"] = df2.loc[later, "close"] * rng.uniform(0.5, 1.5, later.sum())
    df2.loc[later, "volume"] = df2.loc[later, "volume"] * rng.uniform(0.1, 5.0, later.sum())
    rows2, _ = _rows(df2)
    key = ["security_id", "session"]
    a = rows[rows["session"] <= k].set_index(key)
    b = rows2[rows2["session"] <= k].set_index(key)
    pd.testing.assert_frame_equal(a[list(D.FEATURES) + ["feature_available_at"]],
                                  b[list(D.FEATURES) + ["feature_available_at"]])
    ended = a["label_end"].notna() & (a["label_end"] <= k)
    assert ended.sum() > 0
    assert (a.loc[ended, D.LABEL_ID] == b.loc[ended, D.LABEL_ID]).all()


def test_label_and_feature_times_are_the_latest_bar_of_their_windows():
    df, cal = _bars(40)
    rows, _ = _rows(df)
    r = rows[(rows["label_status"] == D.LABELLED)].iloc[0]
    assert r["feature_available_at"] == datetime(r["session"].year, r["session"].month, r["session"].day, 13, tzinfo=UTC)
    e = r["label_end"]
    assert r["label_available_at"] == datetime(e.year, e.month, e.day, 13, tzinfo=UTC)


def test_csv_round_trip_is_exact_and_the_bytes_are_deterministic():
    df, _ = _bars(50)
    rows, _ = _rows(df)
    data = D.to_csv_bytes(rows)
    back = D.from_csv_bytes(data)
    assert D.to_csv_bytes(back) == data
    pd.testing.assert_frame_equal(back[list(D.FEATURES)], rows[list(D.FEATURES)])


# --------------------------------------------------------------------------------------------- metrics
def test_metric_definitions_and_unavailable_reasons():
    m = W.metrics(np.array([1, 0, 1, 1]), np.array([0.8, 0.4, 0.6, 0.3]), 0.5)
    assert m["accuracy"] == 0.75 and m["brier"] == pytest.approx(0.2125)
    assert m["log_loss"] == pytest.approx(-np.mean(np.log([0.8, 0.6, 0.6, 0.3])))
    assert m["auc"] == pytest.approx(2 / 3) and m["unavailable"] == {}
    one = W.metrics(np.array([1, 1]), np.array([0.6, 0.7]), 0.5)
    assert one["auc"] is None and "one class" in one["unavailable"]["auc"]
    sure = W.metrics(np.array([0, 1]), np.array([1.0, 0.9]), 0.5)
    assert sure["log_loss"] is None and "infinite" in sure["unavailable"]["log_loss"]
    none = W.metrics(np.array([]), np.array([]), 0.5)
    assert all(none[k] is None for k in ("accuracy", "brier", "log_loss", "auc"))
    cmp_ = W.comparison(m, {**m, "brier": 0.25})
    assert cmp_["brier_skill"] == pytest.approx(1 - 0.2125 / 0.25)


def test_only_approved_models_and_bounded_params():
    assert M.validate_params("random_forest", {})["seed"] == 7
    for bad in ({"n_estimators": 5000}, {"max_depth": 0}, {"criterion": "entropy"}, {"code": "import os"},
                {"max_features": "all"}):
        with pytest.raises(ValueError):
            M.validate_params("random_forest", bad)
    for mid in ("xgboost", "sklearn.ensemble.RandomForestClassifier", "../models/x.pkl"):
        with pytest.raises(ValueError, match="unknown model"):
            M.validate_params(mid, {})
    with pytest.raises(ValueError):
        M.validate_params("base_rate", {"rate": 0.9})


# ------------------------------------------------------------------------------------------ DEMO home runs
@pytest.fixture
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


def _open(st):
    return Store.open(st.db_path)


def _pred(home_dir, res):
    return pd.read_csv(W.ml_root(home_dir, "demo") / res.artifact)


def test_a_run_trains_only_on_labels_known_at_each_cutoff_and_compares_with_the_baseline(home, no_network):
    h, st = home
    with _open(st) as s:
        ds, new = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        spec, res, ran = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=SMALL_RF)
        rows = W.load_rows(h, "demo", ds)
    assert new and ran and res.status == "COMPLETED" and res.summary["folds_evaluated"] == 4
    assert max(rows["session"]) == ds.data_end                       # the last session is kept (review finding 1)
    lab = rows[rows["label_status"] == D.LABELLED]
    pred = _pred(h, res)
    # research scores never use a holdout outcome (review finding 3)
    research = pred[pred["set"] == "fold"]
    assert (pd.to_datetime(research["label_end"]).dt.date < ds.holdout_start).all()
    assert res.folds[-1]["test_label_in_holdout_rows"] > 0
    for f in res.folds:
        cut = datetime.fromisoformat(f["train_cutoff"])
        start = date.fromisoformat(f["test_start"])
        assert datetime.fromisoformat(f["train_last_label_known"]) <= cut and f["purged_rows"] > 0
        assert date.fromisoformat(f["train_last"]) < start
        known = np.array([lt <= cut and ft <= cut for lt, ft in zip(lab["label_available_at"], lab["feature_available_at"])])
        train = lab[(lab["session"] < start).to_numpy() & known]
        assert len(train) == f["train_rows"]
        part = pred[pred["fold"] == f["fold"]]
        # the baseline is the fold's training base rate (never derived from test outcomes), on the same rows
        assert np.allclose(part["p_baseline"], train[D.LABEL_ID].mean()) and len(part) == f["test_rows"]
        assert part["p_model"].between(0, 1).all() and part["y"].isin([0, 1]).all()
        assert f["model"]["n"] == f["baseline"]["n"] == f["test_rows"]
        assert f["diagnostics"]["oob_note"].startswith("out-of-bag")
    assert "holdout" not in res.summary and spec.holdout is None
    assert (pd.to_datetime(pred["session"]).dt.date < ds.holdout_start).all()


def test_models_never_see_test_rows_while_fitting(home, monkeypatch):
    """Preprocessing or fitting on test rows (a leak) is caught: every fit gets exactly the fold's training rows."""
    h, st = home
    calls = []
    real = M.fit_predict

    def spy(model_id, params, X_train, y_train, X_test):
        calls.append((model_id, X_train.copy(), X_test.copy()))
        return real(model_id, params, X_train, y_train, X_test)
    monkeypatch.setattr(M, "fit_predict", spy)
    with _open(st) as s:
        ds, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        _, res, _ = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=SMALL_RF)
    assert res.status == "COMPLETED" and len(calls) == 2 * len(res.folds)
    for (mid, X_tr, X_te), f in zip(calls, [f for f in res.folds for _ in (0, 1)]):
        assert len(X_tr) == f["train_rows"] and len(X_te) == f["test_rows"]
        assert not ({tuple(r) for r in X_tr} & {tuple(r) for r in X_te}), mid


def test_appended_and_revised_later_data_cannot_change_earlier_predictions(home, no_network):
    h, st = home
    with _open(st) as s:
        cal = md.sessions(s, origins=[C.Origin.DEMO])
        ds_a, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2, data_end=cal[300])
        rows_a = W.load_rows(h, "demo", ds_a)
        spec_a = W.run_spec(ds_a, rows_a, model_id="random_forest", params=SMALL_RF, n_folds=3, min_train_rows=200,
                            examine_holdout=False)
        bar = md.bars_asof(s, None, origins=[C.Origin.DEMO], start=cal[320], end=cal[320]).iloc[0]
        obs = C.SourceObservation(observation_id="obs_test_revision", origin=C.Origin.DEMO, source_id="demo:test",
                                  source_identity="test revision", fetched_at=datetime(2026, 1, 2, tzinfo=UTC),
                                  content_hash="x", parser_version="test")
        md.put_bars(s, [md.Bar(bar["security_id"], cal[320], None, None, None, Decimal(str(bar["close"])) * 3,
                               Decimal(str(bar["volume"])))], obs, available_at=datetime(2026, 1, 2, tzinfo=UTC))
        ds_b, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        rows_b = W.load_rows(h, "demo", ds_b)
    assert ds_b.dataset_id != ds_a.dataset_id and len(rows_b) > len(rows_a)
    folds_a, _, pred_a = W._evaluate(rows_a, spec_a)
    folds_b, _, pred_b = W._evaluate(rows_b, spec_a)
    pd.testing.assert_frame_equal(pred_a, pred_b)
    assert [f["train_rows"] for f in folds_a] == [f["train_rows"] for f in folds_b]


def test_a_row_whose_features_were_revised_after_the_cutoff_is_never_trained_on(home):
    """Review finding 2: a bar revised later changes the features of rows that were otherwise known; at a cutoff before
    the revision those rows were not known, so they are purged even though their outcome was."""
    h, st = home
    with _open(st) as s:
        cal = md.sessions(s, origins=[C.Origin.DEMO])
        bar = md.bars_asof(s, None, origins=[C.Origin.DEMO], start=cal[150], end=cal[150]).iloc[0]
        obs = C.SourceObservation(observation_id="obs_test_mid_revision", origin=C.Origin.DEMO, source_id="demo:test",
                                  source_identity="test revision", fetched_at=datetime(2026, 1, 2, tzinfo=UTC),
                                  content_hash="x", parser_version="test")
        md.put_bars(s, [md.Bar(bar["security_id"], cal[150], None, None, None, Decimal(str(bar["close"])) * 2,
                               Decimal(str(bar["volume"])))], obs, available_at=datetime(2026, 1, 2, tzinfo=UTC))
        ds, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        _, res, _ = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")
        rows = W.load_rows(h, "demo", ds)
    late = rows[[t == datetime(2026, 1, 2, tzinfo=UTC) for t in rows["feature_available_at"]]]
    assert len(late) == 21                                           # t = 150..170 for that security
    hit = 0
    for f in res.folds:
        cut, start = datetime.fromisoformat(f["train_cutoff"]), date.fromisoformat(f["test_start"])
        assert f["skipped"] is None
        assert datetime.fromisoformat(f["train_last_label_known"]) <= cut
        hit += int(((late["session"] < start) & (late["label_status"] == D.LABELLED)).sum() > 0)
    assert hit > 0                                                   # some fold had such rows before its window
    lab = rows[rows["label_status"] == D.LABELLED]
    for f in res.folds:
        cut, start = datetime.fromisoformat(f["train_cutoff"]), date.fromisoformat(f["test_start"])
        both = sum(1 for s_, lt, ft in zip(lab["session"], lab["label_available_at"], lab["feature_available_at"])
                   if s_ < start and lt <= cut and ft <= cut)
        assert f["train_rows"] == both


def test_single_class_training_is_skipped_with_its_reason():
    df, _ = _bars(120, close=lambda s, i: 10 * 1.01 ** i)              # always up: one class only
    rows, _ = _rows(df)
    hold = D.holdout_start(rows, 0.2)
    spec = W.MLRun(run_id="mlr_test", origin=C.Origin.FIXTURE, data_mode="demo", dataset_id="mld_test",
                   rows_sha256="x", features=W.FEATURE_COLS, label={}, model_id="random_forest",
                   models_version=M.MODELS_VERSION, params=M.validate_params("random_forest", SMALL_RF),
                   threshold=M.THRESHOLD, min_train_rows=20, folds=W.plan_folds(rows, hold, 2), holdout=None,
                   holdout_start=hold.isoformat(), implementation={})
    folds, summary, pred = W._evaluate(rows, spec)
    assert {f["skipped"] for f in folds} == {"SINGLE_CLASS_TRAINING"} and pred.empty
    assert summary["folds_evaluated"] == 0 and summary["research"]["model"]["unavailable"]["brier"] == "no evaluated rows"
    spec2 = spec.model_copy(update={"min_train_rows": 5000})
    assert {f["skipped"] for f in W._evaluate(rows, spec2)[0]} == {"INSUFFICIENT_TRAINING_ROWS"}


def test_identical_requests_reuse_and_any_change_is_a_new_run(home, monkeypatch):
    h, st = home
    with _open(st) as s:
        ds, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        again, new = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        assert again == ds and not new
        a, ra, _ = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")
        b, rb, ran = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")
        assert (a.run_id, ra.result_id, ran) == (b.run_id, rb.result_id, False)
        c, _, _ = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate", n_folds=3)
        monkeypatch.setattr(W, "code_sha256", lambda: "changed-implementation")
        d, _, ran_d = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")
        assert len({a.run_id, c.run_id, d.run_id}) == 3 and ran_d
        assert s.get(W.MLRun, a.run_id) == a                          # the earlier record is unchanged
        h10, _ = W.build_dataset(s, h, "demo", horizon=10, holdout_fraction=0.2)
        assert h10.dataset_id != ds.dataset_id
        near, new_near = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2000001)   # review finding 5
        assert new_near and near.dataset_id != ds.dataset_id and near.holdout_fraction == 0.2000001


def test_a_modified_or_conflicting_artifact_is_refused_never_used_or_overwritten(home):
    h, st = home
    with _open(st) as s:
        ds, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        p = W.ml_root(h, "demo") / ds.artifact
        p.write_bytes(p.read_bytes().replace(b"LABELLED", b"LABELLEd", 1))
        n_runs = len(s.query(W.MLRun))
        with pytest.raises(W.WorkbenchRefused, match="ARTIFACT_MODIFIED"):
            W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")
        assert len(s.query(W.MLRun)) == n_runs
        with pytest.raises(W.WorkbenchRefused, match="ARTIFACT_CONFLICT"):
            W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        with pytest.raises(W.WorkbenchRefused, match="leaves the workbench folder"):
            W.read_artifact(W.ml_root(h, "demo"), "../../demo.sqlite", "x")


def test_a_failure_is_recorded_as_failed_and_an_interruption_never_completes(home, monkeypatch):
    h, st = home
    with _open(st) as s:
        ds, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)

        def boom(*a, **k):
            raise RuntimeError("fit exploded")
        monkeypatch.setattr(M, "fit_predict", boom)
        spec, res, _ = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")
        assert res.status == "FAILED" and "fit exploded" in res.error and res.artifact is None and not res.summary
        monkeypatch.undo()
        _, res_b, ran_b = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")
        assert ran_b and res_b.status == "COMPLETED"                  # a failed run is retried, never reused
        assert [a["status"] for a in W.run_view(s, spec)["attempts"]] == ["FAILED", "COMPLETED"]

        def stop(*a, **k):
            raise KeyboardInterrupt
        monkeypatch.setattr(W, "_evaluate", stop)
        with pytest.raises(KeyboardInterrupt):
            W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=SMALL_RF)
        monkeypatch.undo()
        rf = [r for r in s.query(W.MLRun) if r.model_id == "random_forest"][0]
        view = W.run_view(s, rf)
        assert view["status"] == "IN_PROGRESS" and view["result"] is None
        later = datetime.now(UTC) + timedelta(seconds=W.MAX_ATTEMPT_SECONDS + 1)
        assert W.run_view(s, rf, now=later)["status"] == "INTERRUPTED"
        _, res2, ran = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=SMALL_RF)
        view = W.run_view(s, rf)
        assert ran and res2.status == "COMPLETED"
        assert [a["status"] for a in view["attempts"]] == ["INTERRUPTED", "COMPLETED"]


def test_the_holdout_is_examined_only_on_request_and_every_look_is_counted(home):
    h, st = home
    with _open(st) as s:
        ds, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="base_rate")
        assert W.holdout_looks(s, ds.dataset_id) == 0
        spec, res, _ = W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=SMALL_RF,
                             examine_holdout=True)
        assert res.summary["holdout"]["model"]["n"] == ds.counts["holdout_labelled"]
        assert W.holdout_looks(s, ds.dataset_id) == 1
        view = W.overview(s, "demo")
    d = next(x for x in view["datasets"] if x["dataset_id"] == ds.dataset_id)
    assert (d["holdout_looks"], d["variations"]) == (1, 2)
    hold = [f for f in res.folds if f["set"] == "holdout"][0]
    assert hold["test_first"] == ds.holdout_start.isoformat()
    assert datetime.fromisoformat(hold["train_last_label_known"]) <= datetime.fromisoformat(hold["train_cutoff"])


def test_the_pilot_writes_only_research_records_and_refuses_real_mode(home, no_network):
    h, st = home
    with _open(st) as s:
        before = {k: n for k, n in s.conn.execute("SELECT kind, COUNT(*) FROM docs GROUP BY kind")}
        bars = s.conn.execute("SELECT COUNT(*) FROM price_bars").fetchone()[0]
        ds, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.2)
        W.run(s, h, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=SMALL_RF)
        after = {k: n for k, n in s.conn.execute("SELECT kind, COUNT(*) FROM docs GROUP BY kind")}
        assert s.conn.execute("SELECT COUNT(*) FROM price_bars").fetchone()[0] == bars
        for mode in ("real", "Demo"):
            with pytest.raises(W.WorkbenchRefused, match="DEMO data"):
                W.build_dataset(s, h, mode, horizon=5, holdout_fraction=0.2)
            with pytest.raises(W.WorkbenchRefused, match="DEMO data"):
                W.run(s, h, mode, dataset_id=ds.dataset_id, model_id="base_rate")
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    assert changed == {"MLDataset", "MLRun", "MLRunAttempt", "MLRunResult"}
    written = {p.relative_to(h).parts[:3] for p in h.rglob("*") if p.is_file() and p.suffix == ".csv"}
    assert written == {("research", "ml", "demo")}


# ------------------------------------------------------------------------------------- T-039 regressions
@pytest.mark.parametrize("column,bad", [("close", float("inf")), ("close", float("-inf")), ("close", float("nan")),
                                        ("volume", float("inf")), ("volume", float("-inf")), ("volume", float("nan"))])
def test_a_non_finite_close_or_volume_is_an_invalid_value_and_never_labels_or_feeds_a_row(column, bad):
    df, cal = _bars(60)
    k = 30
    df.loc[(df["security_id"] == "A") & (df["session"] == cal[k]), column] = bad
    rows, excl = _rows(df, h=3)
    assert excl["INVALID_VALUE"] == 1
    a = rows[rows["security_id"] == "A"]
    touched = a[(a["session"] >= cal[k]) & (a["session"] <= cal[k + 20])]       # feature window holds the bad session
    assert (touched["session"] != cal[k]).all()
    assert (a[a["label_end"] == cal[k]]["label_status"] != D.LABELLED).all()
    assert np.isfinite(rows[list(D.FEATURES)].to_numpy(dtype=float)).all()
    assert not ((a["session"] > cal[k]) & (a["session"] <= cal[k + 20]) & (a["label_status"] == D.LABELLED)).any()


def test_the_calibration_disclosure_covers_every_model_and_documents_ece():
    line = next(x for x in W.LIMITATIONS if "calibrat" in x.lower())
    assert "random forest" in line and "LightGBM" in line and "not calibrated" in line and "ECE" in line


def test_a_holdout_run_says_it_counted_and_overlapping_looks_are_shared(home):
    h, st = home
    with _open(st) as s:
        a, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.3)
        b, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.1)
        _, first, _ = W.run(s, h, "demo", dataset_id=a.dataset_id, model_id="base_rate", examine_holdout=True)
        assert len(first.warnings) == 1 and "counted as a holdout look" in first.warnings[0]
        assert (W.own_holdout_looks(s, b.dataset_id), W.holdout_looks(s, b.dataset_id)) == (0, 1)
        _, plain, _ = W.run(s, h, "demo", dataset_id=b.dataset_id, model_id="base_rate")
        assert plain.warnings == []                                              # research runs are not looks
        _, second, _ = W.run(s, h, "demo", dataset_id=b.dataset_id, model_id="base_rate", examine_holdout=True)
        assert any("overlap" in w and a.dataset_id in w and "1 look(s)" in w for w in second.warnings)
        assert (W.own_holdout_looks(s, b.dataset_id), W.holdout_looks(s, b.dataset_id)) == (1, 2)
        assert W.holdout_looks(s, a.dataset_id) == 2                             # symmetric: B's look spends A's holdout too
        far = W.examined_overlaps(s, s.get(W.MLDataset, a.dataset_id), a.data_end + timedelta(days=1))
        assert far == []                                                         # nothing reaches past the data end


# ----------------------------------------------------------------------------- T-042: research exposure of a holdout
def _scored_sessions(home_dir, res):
    p = _pred(home_dir, res)
    return {date.fromisoformat(str(x)[:10]) for x in p.loc[p["set"] == "fold", "session"]}


def test_research_on_a_later_dataset_is_recorded_as_exposure_of_an_older_holdout_and_warned(home):
    """T-039 review F1: B's research folds score sessions inside A's holdout; nothing counted or warned it. The exposure is a
    separate record (not a look), shown with A, and a later holdout run on A warns."""
    h, st = home
    with _open(st) as s:
        a, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.3)
        b, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.1)
        spec_b, res_b, _ = W.run(s, h, "demo", dataset_id=b.dataset_id, model_id="base_rate")
        spec_a, _, _ = W.run(s, h, "demo", dataset_id=a.dataset_id, model_id="base_rate")
        inside = {d for d in _scored_sessions(h, res_b) if a.holdout_start <= d <= a.data_end}   # independent oracle
        assert inside                                                  # the scenario really exposes A's holdout
        expected = [{"dataset_id": b.dataset_id, "sessions": len(inside), "run_ids": [spec_b.run_id], "upper_bound": False,
                     "tuning_ids": []}]
        assert W.research_exposure(s, a, h, "demo") == expected
        assert W.research_exposure(s, b, h, "demo") == []             # A's research ends before B's holdout starts
        assert (W.own_holdout_looks(s, a.dataset_id), W.holdout_looks(s, a.dataset_id)) == (0, 0)   # not a look
        view = W.overview(s, "demo", home=h)
        rows = {d["dataset_id"]: d for d in view["datasets"]}
        assert rows[a.dataset_id]["research_exposure"] == expected and rows[b.dataset_id]["research_exposure"] == []
        assert rows[a.dataset_id]["holdout_looks_shared"] == 0 and rows[a.dataset_id]["holdout_looks_own"] == 0
        det = W.run_detail(s, spec_a.run_id, home=h, mode="demo")
        assert det["dataset"]["research_exposure"] == expected
        _, held, _ = W.run(s, h, "demo", dataset_id=a.dataset_id, model_id="base_rate", examine_holdout=True)
        msg = next(w for w in held.warnings if "exposed to research" in w)
        assert b.dataset_id in msg and spec_b.run_id in msg and f"{len(inside)} session(s)" in msg
        assert "counted as a holdout look" in held.warnings[0]
        assert W.own_holdout_looks(s, a.dataset_id) == 1             # still exactly one look: exposure added none


def test_a_failed_research_run_counts_its_planned_windows_as_an_upper_bound(home, monkeypatch):
    h, st = home
    with _open(st) as s:
        a, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.3)
        b, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.1)
        monkeypatch.setattr(M, "fit_predict", lambda *x, **k: (_ for _ in ()).throw(RuntimeError("boom")))
        spec_b, res_b, _ = W.run(s, h, "demo", dataset_id=b.dataset_id, model_id="base_rate")
        assert res_b.status == "FAILED"
        exp = W.research_exposure(s, a, h, "demo")
        assert [(e["dataset_id"], e["run_ids"]) for e in exp] == [(b.dataset_id, [spec_b.run_id])] and exp[0]["sessions"] > 0


def test_exposed_holdouts_names_the_datasets_a_research_run_scored_sessions_of(home):
    h, st = home
    with _open(st) as s:
        a, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.3)
        b, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.1)
        assert W.exposed_holdouts(s, b, h, "demo") == []             # nothing run yet
        W.run(s, h, "demo", dataset_id=b.dataset_id, model_id="base_rate")
        got = W.exposed_holdouts(s, b, h, "demo")
        assert [(g["dataset_id"], g["sessions"] > 0) for g in got] == [(a.dataset_id, True)]
        assert W.exposed_holdouts(s, a, h, "demo") == []


def test_an_upper_bound_exposure_says_up_to_and_a_completed_one_keeps_the_exact_wording(home, monkeypatch):
    """T-042 review F1: a run without a completed result counts its planned windows, so the text must say 'up to N'."""
    h, st = home
    with _open(st) as s:
        a, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.3)
        b, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.1)
        _, ok, _ = W.run(s, h, "demo", dataset_id=b.dataset_id, model_id="base_rate")
        exact = W.research_exposure(s, a, h, "demo")
        assert exact[0]["upper_bound"] is False
        note = W.exposure_note(W.exposed_holdouts(s, b, h, "demo"), "this run")
        assert f"scored {exact[0]['sessions']} session(s)" in note and "up to" not in note and "upper bound" not in note
        w = next(x for x in W.holdout_warnings(s, a, 0, home=h, mode="demo") if "exposed to research" in x)
        assert f"{exact[0]['sessions']} session(s) inside it were scored by" in w and "up to" not in w
        monkeypatch.setattr(M, "fit_predict", lambda *x, **k: (_ for _ in ()).throw(RuntimeError("boom")))
        spec_f, res_f, _ = W.run(s, h, "demo", dataset_id=b.dataset_id, model_id="random_forest", params=SMALL_RF)
        assert res_f.status == "FAILED"
        up = W.research_exposure(s, a, h, "demo")[0]
        assert up["upper_bound"] is True and spec_f.run_id in up["run_ids"]
        note = W.exposure_note(W.exposed_holdouts(s, b, h, "demo", {spec_f.run_id}), "this run")
        assert f"scored up to {up['sessions']} session(s)" in note and "upper bound" in note
        w = next(x for x in W.holdout_warnings(s, a, 0, home=h, mode="demo") if "exposed to research" in x)
        assert f"up to {up['sessions']} session(s)" in w and "planned" in w


def test_an_unreadable_exposing_dataset_is_unknown_with_its_own_sentence(home):
    """T-042 review F2: a missing or modified artifact must not read as 'scored by 0 research run(s) ()'."""
    h, st = home
    with _open(st) as s:
        a, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.3)
        b, _ = W.build_dataset(s, h, "demo", horizon=5, holdout_fraction=0.1)
        W.run(s, h, "demo", dataset_id=b.dataset_id, model_id="base_rate")
        art = W.ml_root(h, "demo") / b.artifact
        art.write_bytes(art.read_bytes() + b"tampered")
        exp = W.research_exposure(s, a, h, "demo")
        assert len(exp) == 1 and exp[0]["unknown"] is True and exp[0]["sessions"] is None
        w = [x for x in W.holdout_warnings(s, a, 0, home=h, mode="demo") if b.dataset_id in x]
        assert len(w) == 1 and "could not be determined (artifact missing or modified)" in w[0]
        assert "0 research run" not in w[0] and "()" not in w[0]
        note = W.exposure_note(W.exposed_holdouts(s, b, h, "demo"), "this run")
        assert "could not be determined (artifact missing or modified)" in note and a.dataset_id in note
