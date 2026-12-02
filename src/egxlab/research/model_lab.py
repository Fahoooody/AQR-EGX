"""Sealed walk-forward model lab (T-148 B15). RESEARCH_ONLY: software evidence, not an investment edge.

Two phases. ``predict`` writes ``predictions.parquet`` and its SHA-256 for every monthly origin t BEFORE any label at t is
read: a model is fit only on origins s whose label end (s + h trading days) is <= t - embargo (embargo = h >= horizon), so
no training label overlaps or follows t (purge + embargo), and TSFM contexts end at t. ``score`` later verifies that hash,
joins the labels and never rewrites a prediction. Labels are compounded excess returns over the h trading days after the
origin. Every (variant, horizon) ever scored is appended to ``<lab>/trials.jsonl`` (append-only); its line count is the
DSR ``n_trials``. LLMs never produce numbers. A Gemini re-ranker hook is deliberately absent: it needs a paid key (owner
rule: pause before paid API calls). Kronos (GitHub-only code), fine-tuning and Qlib (``pyqlib`` not installed) are skipped.
Known limits: delisting returns are not in the snapshot (survivorship); momentum and reversal are rank scores, not return
forecasts, so they are left out of the MSE comparisons.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from egxlab.lakehouse.research_snapshot import _git_head, _sha
from egxlab.quant.asset_pricing import model_confidence_set, spa_test
from egxlab.quant.egx_factors import CHARS, _clean
from egxlab.quant.factors import hac_mean
from egxlab.research.stats import dsr_from_returns, probability_of_backtest_overfitting

HORIZONS = (1, 5, 20)
MIN_BARS, WINDOW, MIN_TRAIN, CONTEXT, MIN_SEL = 250, 60, 300, 512, 20  # MIN_SEL: fewest origins for MCS/SPA bootstraps
FIRST_ORIGIN, SPLIT = "2008-01-01", "2023-10-01"  # 2008..2023-09 is Yahoo-only (tier C); 2023-10.. is the later regime
SCORE_ONLY = ("mom_ret_12_1", "rev_ret_1_0")  # rank scores, not return forecasts
GRID = {"lgbm": [dict(num_leaves=n, n_estimators=e) for n in (4, 16) for e in (100, 300)],
        "catboost": [dict(depth=d, iterations=i) for d in (3, 5) for i in (100, 300)]}
TSFM_REPOS = {"chronos_bolt_small": "amazon/chronos-bolt-small", "timesfm_2p5_200m": "google/timesfm-2.5-200m-pytorch"}


@dataclass
class Panel:
    R: pd.DataFrame  # daily excess returns, trading calendar x isin (NaN = no bar)
    X: pd.DataFrame  # month-end characteristics: isin, trade_date, tier, ami_252d and CHARS


def load_snapshot(snapshot, min_tier: str = "C", numeraire: str = "excess") -> tuple[Panel, dict]:
    d = Path(snapshot)
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    f = d / "factors" / f"tier_{min_tier}_{numeraire}"
    fm = json.loads((f / "manifest.json").read_text(encoding="utf-8"))
    if fm["input_snapshot_sha256"] != man["snapshot_sha256"]:
        raise ValueError("factor characteristics were built from a different snapshot")
    r = pd.read_parquet(d / "returns.parquet", columns=["isin", "trade_date", "ret_excess"])
    r["trade_date"] = r["trade_date"].astype("datetime64[ns]")
    R = r.pivot(index="trade_date", columns="isin", values="ret_excess").sort_index()
    X = pd.read_parquet(f / "characteristics.parquet")
    X["ope_be"] = pd.to_numeric(X["ope_be"], errors="coerce")
    return Panel(R, X[X["tier"].isin(["A", "B", "C"])].reset_index(drop=True)), man


def labels(R: pd.DataFrame, h: int) -> pd.DataFrame:
    """Compounded excess return over the h sessions after each calendar row (dates x isin); NaN without any bar there or
    when the window runs past the last session. Row i uses only rows i+1..i+h."""
    lr = np.log1p(R).fillna(0.0).to_numpy()
    cs = np.vstack([np.zeros((1, lr.shape[1])), np.cumsum(lr, axis=0)])  # cs[k] = sum of rows < k
    cn = np.vstack([np.zeros((1, lr.shape[1])), np.cumsum(R.notna().to_numpy(), axis=0)])
    out = np.full(lr.shape, np.nan)
    n = len(R) - h
    if n > 0:
        out[:n] = np.where(cn[h + 1:n + h + 1] - cn[1:n + 1] >= 1, np.expm1(cs[h + 1:n + h + 1] - cs[1:n + 1]), np.nan)
    return pd.DataFrame(out, index=R.index, columns=R.columns)


def variants(models) -> dict[str, dict]:
    """Every variant id the chosen model groups evaluate, with its parameters."""
    v: dict[str, dict] = {}
    if "baselines" in models:
        v.update({k: {"family": "baseline"} for k in ("zero", "hist_mean", *SCORE_ONLY)})
    if "gbm" in models:
        for fam, grid in GRID.items():
            for p in grid:
                v[f"{fam}_" + "_".join(f"{k}{x}" for k, x in p.items())] = {"family": fam, "seed": 0, "window_months": WINDOW, **p}
    return v


def _fit_predict(fam: str, p: dict, Xtr, ytr, Xte, threads: int) -> np.ndarray:
    kw = {k: p[k] for k in p if k not in ("family", "seed", "window_months")}
    if fam == "lgbm":
        from lightgbm import LGBMRegressor
        m = LGBMRegressor(learning_rate=0.03, min_child_samples=50, random_state=0, n_jobs=threads, verbose=-1,
                          deterministic=True, force_row_wise=True, **kw)
    else:
        from catboost import CatBoostRegressor
        m = CatBoostRegressor(learning_rate=0.05, random_seed=0, thread_count=threads, verbose=0, allow_writing_files=False, **kw)
    return m.fit(Xtr, ytr).predict(Xte)


def predict(panel: Panel, out_dir, *, horizons=HORIZONS, models=("baselines", "gbm"), tsfm: dict[str, Callable] | None = None,
            first_origin: str = FIRST_ORIGIN, top_liquid: int | None = None, window: int = WINDOW, min_train: int = MIN_TRAIN,
            threads: int = 4, meta: dict | None = None) -> Path:
    """Phase 1. Writes ``predictions.parquet`` and ``manifest.json`` (with the predictions hash) into a NEW ``out_dir``.
    ``tsfm`` maps a variant id to ``f(contexts, max_h) -> (N x max_h)`` median forecasts of the cumulative log excess index."""
    out = Path(out_dir)
    out.mkdir(parents=True)
    R, cal = panel.R, panel.R.index
    pos = {d: i for i, d in enumerate(cal)}
    nbars = R.notna().cumsum().to_numpy()
    col = {c: j for j, c in enumerate(R.columns)}
    X = panel.X.copy()
    X["i"] = X["trade_date"].map(pos)
    X["j"] = X["isin"].map(col)
    X = X.dropna(subset=["i", "j"])
    X["eligible"] = nbars[X["i"].astype(int), X["j"].astype(int)] >= MIN_BARS
    X = X[X["eligible"]].copy()
    feats = [c for c in CHARS if c in X.columns]
    rk = X.groupby("trade_date")[feats].rank(pct=True) - 0.5  # cross-sectional, per date, NaN stays NaN
    X[feats] = rk
    var = variants(models)
    lab = {h: labels(R, h) for h in horizons}
    for h in horizons:
        X[f"y{h}"] = lab[h].to_numpy()[X["i"].astype(int), X["j"].astype(int)]
    by_date = {d: g for d, g in X.groupby("trade_date")}
    all_dates = sorted(by_date)
    origins = [d for d in all_dates if d >= pd.Timestamp(first_origin)]
    lr = np.log1p(R).to_numpy()
    cumlr = np.cumsum(np.nan_to_num(lr), axis=0)
    cum = {c: (np.flatnonzero(np.isfinite(lr[:, j])), np.cumsum(lr[np.isfinite(lr[:, j]), j])) for c, j in col.items()}
    rows: list[pd.DataFrame] = []
    for t in origins:
        i, g = pos[t], by_date[t]
        if top_liquid:
            g = g.nsmallest(top_liquid, "ami_252d")  # liquidity as known at t
        isins = g["isin"].to_numpy()
        j = g["j"].astype(int).to_numpy()

        def emit(variant, h, pred, n_train=0, train_end=pd.NaT):
            ok = np.isfinite(pred)
            rows.append(pd.DataFrame({"origin": t, "isin": isins[ok], "horizon": h, "variant": variant, "pred": pred[ok],
                                      "n_train": n_train, "train_end": train_end}))

        for h in horizons:
            if "baselines" in models:
                emit("zero", h, np.zeros(len(g)))
                emit("hist_mean", h, np.expm1(cumlr[i, j] / nbars[i, j] * h))  # expanding mean daily log excess return, bars <= t
                emit("mom_ret_12_1", h, g["ret_12_1"].to_numpy(dtype=float))  # ranks keep the order, scores need no more
                emit("rev_ret_1_0", h, -g["ret_1_0"].to_numpy(dtype=float))
            if "gbm" in models:
                ok_s = [s for s in all_dates if pos[s] + h <= i - h][-window:]  # label end <= t - embargo (embargo = h)
                if not ok_s:
                    continue
                tr = pd.concat([by_date[s] for s in ok_s])
                tr = tr[tr[f"y{h}"].notna()]
                if len(tr) < min_train:
                    continue
                y = tr[f"y{h}"].clip(*tr[f"y{h}"].quantile([0.01, 0.99]))
                end = cal[max(pos[s] for s in ok_s) + h]
                for vid, p in var.items():
                    if p["family"] in ("lgbm", "catboost"):
                        emit(vid, h, _fit_predict(p["family"], p, tr[feats], y, g[feats], threads), len(tr), end)
        if tsfm:
            ctx = []
            for c in isins:
                p, cs = cum[c]
                k = np.searchsorted(p, i, side="right")
                ctx.append(cs[max(0, k - CONTEXT):k])
            keep = np.array([len(c) >= MIN_BARS for c in ctx])
            if keep.any():
                for vid, f in tsfm.items():
                    fc = f([c for c, kk in zip(ctx, keep) if kk], max(horizons))
                    last = np.array([c[-1] for c, kk in zip(ctx, keep) if kk])
                    for h in horizons:
                        pr = np.full(len(g), np.nan)
                        pr[keep] = np.expm1(np.asarray(fc)[:, h - 1] - last)
                        emit(vid, h, pr)
    pred = pd.concat(rows, ignore_index=True)
    pred.to_parquet(out / "predictions.parquet", index=False)
    man = {"label": "RESEARCH_ONLY", "stamp": out.name, "predictions_sha256": _sha(out / "predictions.parquet"),
           "horizons": list(horizons), "models": list(models), "tsfm": sorted(tsfm or {}), "embargo": "h trading days",
           "first_origin": first_origin, "top_liquid": top_liquid, "variants": {**var, **{k: {"family": "tsfm"} for k in tsfm or {}}},
           "n_predictions": len(pred), "code_git_commit": _git_head(), **(meta or {})}
    (out / "manifest.json").write_text(json.dumps(_clean(man), indent=2), encoding="utf-8")
    return out


def _per_origin(df: pd.DataFrame) -> pd.DataFrame:
    """Per-origin IC, rank IC, Q5-Q1 and cross-sectional MSE of one (variant, horizon) score frame."""
    rows = {}
    for t, g in df.groupby("origin"):
        p, y = g["pred"], g["label"]
        const = p.nunique() < 2
        ic = ric = ls = np.nan
        if len(g) >= 10 and not const:
            ic, ric = p.corr(y), p.rank().corr(y.rank())
            q = pd.qcut(p.rank(method="first"), 5, labels=False)
            ls = y[q == 4].mean() - y[q == 0].mean()
        rows[t] = {"ic": ic, "ric": ric, "ls": ls, "mse": float(((p - y) ** 2).mean()), "n": len(g)}
    return pd.DataFrame.from_dict(rows, orient="index")


def _summ(po: pd.DataFrame) -> dict:
    ic, ric, ls = po["ic"].dropna(), po["ric"].dropna(), po["ls"].dropna()
    sr = float(ls.mean() / ls.std(ddof=1)) if len(ls) > 2 and ls.std(ddof=1) > 0 else None
    return {"n_origins": int(len(po)), "ic": _f(ic.mean()), "ic_t_nw": hac_mean(ic, 2)["t_hac"] if len(ic) > 2 else None,
            "rank_ic": _f(ric.mean()), "rank_ic_t_nw": hac_mean(ric, 2)["t_hac"] if len(ric) > 2 else None,
            "ls_mean": _f(ls.mean()), "ls_sharpe_per_origin": sr, "ls_sharpe_annualised": sr * math.sqrt(12) if sr else None,
            "mse": _f(po["mse"].mean())}


def _f(x):
    return float(x) if x == x else None


def score(run_dir, panel: Panel, *, lab_dir, mlflow_dir=None, seed: int = 0, reps: int = 1000, n_splits: int = 16) -> dict:
    """Phase 2. Verifies the predictions hash, joins labels, appends the trials registry and writes ``scores.parquet``,
    ``summary.json`` and ``score_manifest.json``. Never rewrites a prediction."""
    run = Path(run_dir)
    man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    if _sha(run / "predictions.parquet") != man["predictions_sha256"]:
        raise ValueError("predictions.parquet no longer matches its sealed hash; refusing to score")
    pred = pd.read_parquet(run / "predictions.parquet")
    sc = []
    for h, g in pred.groupby("horizon"):
        lb = labels(panel.R, int(h))
        g = g.copy()
        g["label"] = lb.to_numpy()[lb.index.get_indexer(g["origin"]), lb.columns.get_indexer(g["isin"])]
        sc.append(g.dropna(subset=["label"]))
    sc = pd.concat(sc, ignore_index=True)
    sc.to_parquet(run / "scores.parquet", index=False)
    per = {k: _per_origin(g) for k, g in sc.groupby(["variant", "horizon"])}
    trials = Path(lab_dir) / "trials.jsonl"
    trials.parent.mkdir(parents=True, exist_ok=True)
    with trials.open("a", encoding="utf-8") as fh:
        for (v, h), po in per.items():
            fh.write(json.dumps(_clean({"run": run.name, "variant": v, "params": man["variants"].get(v, {}), "horizon": int(h),
                                        "metrics": _summ(po)}), sort_keys=True) + "\n")
    trial = [json.loads(x) for x in trials.read_text(encoding="utf-8").splitlines()]
    n_trials = len(trial)
    srs = [t["metrics"]["ls_sharpe_per_origin"] for t in trial if t["metrics"]["ls_sharpe_per_origin"] is not None]
    cut = pd.Timestamp(SPLIT)
    periods = {"full": lambda po: po, "yahoo_only_2008_2023-09": lambda po: po[po.index < cut], "2023-10_present": lambda po: po[po.index >= cut]}
    summary: dict = {"label": "RESEARCH_ONLY", "n_trials": n_trials, "periods": {}}
    for pn, sel in periods.items():
        S: dict = {}
        for h in sorted({int(h) for _, h in per}):
            pv = {v: sel(po) for (v, hh), po in per.items() if hh == h}
            tab = {}
            for v, po in pv.items():
                s = _summ(po)
                ls = po["ls"].dropna()
                s["dsr"] = _f(dsr_from_returns(ls, srs, n_trials).dsr) if len(ls) > 3 and ls.std() > 0 and len(srs) > 1 else None
                tab[v] = s
            S[str(h)] = {"variants": tab, **_selection(pv, seed, reps, n_splits)}
        summary["periods"][pn] = S
    (run / "summary.json").write_text(json.dumps(_clean(summary), indent=2), encoding="utf-8")
    (run / "score_manifest.json").write_text(json.dumps({
        "scores_sha256": _sha(run / "scores.parquet"), "summary_sha256": _sha(run / "summary.json"),
        "predictions_sha256": man["predictions_sha256"], "n_trials": n_trials, "code_git_commit": _git_head()}, indent=2), encoding="utf-8")
    if mlflow_dir:
        _mlflow(mlflow_dir, run, man, summary)
    return summary


def _selection(pv: dict[str, pd.DataFrame], seed: int, reps: int, n_splits: int) -> dict:
    out: dict = {}
    ls = pd.DataFrame({v: po["ls"] for v, po in pv.items()})
    ls = ls.loc[:, ls.nunique() > 1].dropna()
    out["pbo"] = (_f(probability_of_backtest_overfitting(ls.to_numpy(), n_splits=n_splits).pbo)
                  if ls.shape[1] >= 2 and len(ls) >= n_splits else None)
    out["pbo_variants"] = list(ls.columns)
    mse = pd.DataFrame({v: po["mse"] for v, po in pv.items() if v not in SCORE_ONLY}).dropna()
    ric = pd.DataFrame({v: -po["ric"] for v, po in pv.items()}).dropna(axis=1, how="all").dropna()
    for name, loss in (("mcs_mse", mse), ("mcs_neg_rank_ic", ric)):
        out[name] = (_clean({"included": model_confidence_set(loss, size=0.10, reps=reps, seed=seed)["included"],
                             "n_origins": len(loss)}) if loss.shape[1] >= 2 and len(loss) >= MIN_SEL else None)
    if "zero" in mse and mse.shape[1] >= 2 and len(mse) >= MIN_SEL:
        out["spa_vs_zero_mse"] = _clean(spa_test(mse["zero"], mse.drop(columns="zero"), reps=reps, seed=seed).to_dict())
    return out


def _mlflow(mlflow_dir, run: Path, man: dict, summary: dict) -> None:
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")  # the brief fixes a local file store; mlflow 3 gates it
    import mlflow

    mlflow.set_tracking_uri(Path(mlflow_dir).resolve().as_uri())
    mlflow.set_experiment("model_lab")
    with mlflow.start_run(run_name=run.name):
        mlflow.log_params({"horizons": man["horizons"], "models": man["models"], "tsfm": man["tsfm"], "top_liquid": man["top_liquid"],
                           "first_origin": man["first_origin"], "n_trials": summary["n_trials"]})
        mlflow.set_tags({"predictions_sha256": man["predictions_sha256"], "snapshot_sha256": man.get("snapshot_sha256", ""),
                         "snapshot_id": man.get("snapshot_id", ""), "git_commit": man.get("code_git_commit") or ""})
        mets = {f"{v}_h{h}_{k}": x for h, d in summary["periods"]["full"].items() for v, m in d["variants"].items()
                for k, x in m.items() if k in ("ic", "rank_ic", "ls_sharpe_per_origin", "mse", "dsr") and x is not None}
        mlflow.log_metrics(mets)
        mlflow.log_artifact(str(run / "summary.json"))


def fetch_model(repo: str, dest) -> dict:
    """Download one Hugging Face repo ONCE (owner-authorised, free) into ``dest`` and write MODEL_MANIFEST.json."""
    from huggingface_hub import HfApi, snapshot_download

    dest = Path(dest)
    rev = HfApi().model_info(repo).sha
    snapshot_download(repo, revision=rev, local_dir=dest)
    files = {p.relative_to(dest).as_posix(): _sha(p) for p in sorted(dest.rglob("*")) if p.is_file() and ".cache" not in p.parts}
    man = {"repo": repo, "revision": rev, "downloaded": datetime.now(timezone.utc).isoformat(), "files_sha256": files}
    (dest / "MODEL_MANIFEST.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    return man


def load_tsfm(name: str, model_dir, threads: int = 8) -> Callable:
    """Offline zero-shot forecaster: ``f(contexts, max_h) -> median cumulative log-index path (N x max_h)``."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch

    torch.set_num_threads(threads)
    if name == "chronos_bolt_small":
        from chronos import BaseChronosPipeline

        pipe = BaseChronosPipeline.from_pretrained(str(model_dir), device_map="cpu", torch_dtype=torch.float32)

        def f(ctx, max_h):
            out = []
            for b in range(0, len(ctx), 128):
                q, _ = pipe.predict_quantiles([torch.tensor(c, dtype=torch.float32) for c in ctx[b:b + 128]],
                                              prediction_length=max_h, quantile_levels=[0.5])
                out.append(q[:, :, 0].numpy())
            return np.vstack(out)
        return f
    import timesfm

    m = timesfm.TimesFM_2p5_200M_torch.from_pretrained(str(model_dir), torch_compile=False)
    m.compile(timesfm.ForecastConfig(max_context=CONTEXT, max_horizon=max(HORIZONS), normalize_inputs=True, per_core_batch_size=64,
                                     use_continuous_quantile_head=True, force_flip_invariance=True, infer_is_positive=False,
                                     fix_quantile_crossing=True))

    def g(ctx, max_h):
        _, q = m.forecast(horizon=max_h, inputs=[np.asarray(c, dtype=np.float32) for c in ctx])
        return q[:, :, 5]  # quantile axis is [mean, q10..q90]: index 5 is the median
    return g


def run(snapshot, *, home=None, horizons=HORIZONS, models=("baselines", "gbm", "tsfm"), top_liquid: int | None = None,
        models_dir=None, mlflow_dir=None, threads: int = 8) -> Path:
    """Real run: models in <outputs>/models, MLflow file store in <outputs>/mlflow (outputs = the lakehouse home's parent)."""
    snap = Path(snapshot)
    panel, sm = load_snapshot(snap)
    tsfm = None
    if "tsfm" in models:
        md = Path(models_dir or snap.parents[2] / "models")
        tsfm = {n: load_tsfm(n, md / r.split("/")[1], threads) for n, r in TSFM_REPOS.items()}
    lab = snap / "model_lab"
    out = lab / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    meta = {"snapshot_id": sm["snapshot_id"], "snapshot_sha256": sm["snapshot_sha256"]}
    predict(panel, out, horizons=horizons, models=tuple(m for m in models if m != "tsfm"), tsfm=tsfm, top_liquid=top_liquid,
            threads=threads, meta=meta)
    score(out, panel, lab_dir=lab, mlflow_dir=mlflow_dir or snap.parents[2] / "mlflow")
    return out
