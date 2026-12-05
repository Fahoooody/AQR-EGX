"""Sealed model lab: embargo/purge, predict-then-score seal, append-only trials, metric arithmetic, determinism, MCS."""
import json

import numpy as np
import pandas as pd
import pytest

from egxlab.quant.egx_factors import CHARS
from egxlab.research import model_lab as ML

N_DAYS, N_STK = 1100, 30


def _panel(seed=3, signal=0.0):
    rng = np.random.default_rng(seed)
    cal = pd.bdate_range("2014-01-01", periods=N_DAYS)
    isins = [f"S{i:02d}" for i in range(N_STK)]
    R = pd.DataFrame(rng.normal(0, 0.01, (N_DAYS, N_STK)), index=cal, columns=isins)
    ends = pd.Series(cal).groupby(cal.to_period("M")).max().iloc[:-1]
    rows = []
    for t in ends:
        i = cal.get_loc(t)
        c = rng.normal(size=(N_STK, len(CHARS)))
        if signal:  # plant: ret_12_1 (column 0) really predicts the next 20 sessions
            R.iloc[i + 1:i + 21] += signal * c[:, 0] / 20
        rows.append(pd.DataFrame(c, columns=CHARS).assign(isin=isins, trade_date=t, obs_date=t, tier="C", mcap_source="x"))
    X = pd.concat(rows, ignore_index=True)
    return ML.Panel(R, X)


KW = dict(horizons=(5,), models=("baselines",), first_origin="2015-06-01", min_train=50)


def test_labels_use_only_the_next_h_sessions():
    p = _panel()
    lab = ML.labels(p.R, 5)
    t = 100
    want = np.prod(1 + p.R.iloc[t + 1:t + 6].to_numpy(), axis=0) - 1
    assert np.allclose(lab.iloc[t].to_numpy(), want)
    assert lab.iloc[-5:].isna().all().all()  # window past the last session is unknown


def test_embargo_and_future_independence(tmp_path):
    pytest.importorskip("catboost")
    p = _panel()
    a = ML.predict(p, tmp_path / "a", **{**KW, "models": ("baselines", "gbm")})
    pa = pd.read_parquet(a / "predictions.parquet")
    g = pa[pa["variant"].str.startswith("lgbm")]
    assert len(g)
    cal = p.R.index
    # every training label ended at least h=5 sessions before the origin
    assert all(cal.get_loc(te) <= cal.get_loc(o) - 5 for o, te in zip(g["origin"], g["train_end"]))
    # changing every return after the first origin's date cannot change that origin's predictions
    t0 = g["origin"].min()
    q = _panel()
    q.R.loc[q.R.index > t0] += 0.05
    b = ML.predict(q, tmp_path / "b", **{**KW, "models": ("baselines", "gbm")})
    pb = pd.read_parquet(b / "predictions.parquet")
    cols = ["isin", "horizon", "variant", "pred"]
    x = pa[pa["origin"] == t0][cols].sort_values(cols[:3]).reset_index(drop=True)
    y = pb[pb["origin"] == t0][cols].sort_values(cols[:3]).reset_index(drop=True)
    assert len(x) and x.equals(y)


def test_determinism(tmp_path):
    pytest.importorskip("catboost")
    p = _panel()
    kw = {**KW, "models": ("baselines", "gbm")}
    a, b = ML.predict(p, tmp_path / "a", **kw), ML.predict(p, tmp_path / "b", **kw)
    assert pd.read_parquet(a / "predictions.parquet").equals(pd.read_parquet(b / "predictions.parquet"))


def test_seal_score_cannot_change_predictions_and_refuses_tamper(tmp_path):
    pytest.importorskip("mlflow")
    p = _panel(signal=0.5)
    run = ML.predict(p, tmp_path / "r", **KW)
    sealed = json.loads((run / "manifest.json").read_text())["predictions_sha256"]
    ML.score(run, p, lab_dir=tmp_path / "lab", mlflow_dir=tmp_path / "mlflow", reps=50, n_splits=4)
    assert (tmp_path / "mlflow").is_dir() and any((tmp_path / "mlflow").rglob("predictions_sha256"))  # lineage logged
    assert ML._sha(run / "predictions.parquet") == sealed
    assert {"scores.parquet", "summary.json", "score_manifest.json"} <= {f.name for f in run.iterdir()}
    df = pd.read_parquet(run / "predictions.parquet")
    df.loc[0, "pred"] += 1
    df.to_parquet(run / "predictions.parquet", index=False)
    with pytest.raises(ValueError, match="sealed hash"):
        ML.score(run, p, lab_dir=tmp_path / "lab", reps=50, n_splits=4)
    with pytest.raises(FileExistsError):
        ML.predict(p, run, **KW)


def test_trials_registry_is_append_only_and_counted(tmp_path):
    p = _panel()
    lab = tmp_path / "lab"
    r1 = ML.predict(p, tmp_path / "r1", **KW)
    s1 = ML.score(r1, p, lab_dir=lab, reps=50, n_splits=4)
    first = (lab / "trials.jsonl").read_bytes()
    n1 = len(first.splitlines())
    assert n1 == 4 and s1["n_trials"] == 4  # zero, hist_mean, mom, rev at one horizon
    r2 = ML.predict(p, tmp_path / "r2", **KW)
    s2 = ML.score(r2, p, lab_dir=lab, reps=50, n_splits=4)
    second = (lab / "trials.jsonl").read_bytes()
    assert second.startswith(first) and len(second.splitlines()) == 8 and s2["n_trials"] == 8
    assert json.loads(second.splitlines()[0])["horizon"] == 5


def test_metric_arithmetic(tmp_path):
    p = _panel()
    h = 5
    origin = p.X["trade_date"].unique()[30]
    i = p.R.index.get_loc(origin)
    y = pd.Series(ML.labels(p.R, h).iloc[i])
    df = pd.DataFrame({"origin": origin, "isin": y.index, "pred": y.rank().to_numpy(), "label": y.to_numpy()})  # perfect ordering
    po = ML._per_origin(df)
    assert po["ric"].iloc[0] == pytest.approx(1.0)
    order = y.sort_values()
    k = len(y) // 5  # 30 names -> buckets of 6
    assert po["ls"].iloc[0] == pytest.approx(order.iloc[-k:].mean() - order.iloc[:k].mean())
    assert po["mse"].iloc[0] == pytest.approx(((df["pred"] - df["label"]) ** 2).mean())
    flat = ML._per_origin(df.assign(pred=0.0))
    assert np.isnan(flat["ic"].iloc[0]) and np.isnan(flat["ls"].iloc[0])


def test_mcs_keeps_planted_best_and_pbo_runs():
    rng = np.random.default_rng(0)
    T = 120
    po = {"best": pd.DataFrame({"mse": rng.normal(1, 0.05, T), "ric": rng.normal(0.2, 0.1, T), "ls": rng.normal(0.01, 0.02, T)}),
          "bad": pd.DataFrame({"mse": rng.normal(3, 0.05, T), "ric": rng.normal(-0.2, 0.1, T), "ls": rng.normal(-0.01, 0.02, T)}),
          "zero": pd.DataFrame({"mse": rng.normal(2, 0.05, T), "ric": np.nan, "ls": np.nan})}
    out = ML._selection(po, seed=0, reps=200, n_splits=8)
    assert "best" in out["mcs_mse"]["included"] and "bad" not in out["mcs_mse"]["included"]
    assert out["mcs_neg_rank_ic"]["included"] == ["best"]
    assert out["spa_vs_zero_mse"]["consistent"] < 0.1  # best really beats zero
    assert 0 <= out["pbo"] <= 1


def test_stub_tsfm_predictions_use_context_up_to_origin(tmp_path):
    p = _panel()
    seen = []

    def stub(ctx, max_h):
        seen.append(max(len(c) for c in ctx))
        return np.array([[c[-1]] * max_h for c in ctx]) + 0.01  # flat path plus a constant drift

    run = ML.predict(p, tmp_path / "t", horizons=(1, 5), models=(), tsfm={"stub": stub}, first_origin="2015-06-01")
    df = pd.read_parquet(run / "predictions.parquet")
    assert set(df["variant"]) == {"stub"} and (df["pred"] - np.expm1(0.01)).abs().max() < 1e-12
    assert max(seen) <= ML.CONTEXT


def test_gbm_signal_scores_positive(tmp_path):
    pytest.importorskip("catboost")
    p = _panel(signal=3.0)
    run = ML.predict(p, tmp_path / "g", horizons=(20,), models=("baselines", "gbm"), first_origin="2015-06-01", min_train=100)
    s = ML.score(run, p, lab_dir=tmp_path / "lab", reps=50, n_splits=4)
    v = s["periods"]["full"]["20"]["variants"]
    assert v["mom_ret_12_1"]["rank_ic"] > 0.2 and v["lgbm_num_leaves4_n_estimators300"]["rank_ic"] > 0.1
