"""Workbench runs (``ml-run/2``): chronological, purged evaluation of an approved model against the training base rate.

**Datasets** are built only from DEMO bars of a DEMO home (real-data fitting is outside this pilot) and stored as an
immutable record plus a CSV artifact whose SHA-256 the record holds. Reading an artifact re-checks the hash.

**Folds** are fixed before any fit and recorded explicitly. The labelled research sessions (before the declared
holdout) are cut into ``n_folds + 1`` consecutive blocks. Fold k tests block k and trains on rows before it whose label
was known (``label_available_at``) at the fold's cutoff, the moment the first test session's features became known.
Rows before the test window whose outcome was not yet known are purged (counted), never trained on. The holdout is
evaluated only when a run explicitly asks for it, and every such look is counted on the dataset.

**Identity:** ``run_id`` hashes the dataset (id and rows hash), model id and full parameters, the threshold, the fold
plan with its cutoffs, the holdout choice and the implementation (source hash of this package and library versions). A
completed run is never recomputed. Each execution is an attempt, recorded before it starts; it ends with a COMPLETED or
FAILED result. An attempt without a result is reported as INTERRUPTED once it is older than ``MAX_ATTEMPT_SECONDS`` or
superseded by a later attempt.

**Boundary:** outputs are research statistics about direction probabilities on synthetic data. They feed no report,
strategy, gate, recommendation or order."""
from __future__ import annotations

import hashlib
import os
import platform
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store
from egxlab.marketdata import bars_asof
from egxlab.research.ml import dataset as D
from egxlab.research.ml import models as M

RUN_VERSION = "ml-run/2"
MAX_ATTEMPT_SECONDS = 900
MAX_ROWS = 200_000
FEATURE_COLS = list(D.FEATURES)
PILOT_ONLY = ("The research workbench pilot runs on DEMO data in a DEMO home only; real-data fitting is outside this "
              "pilot.")
LIMITATIONS = [
    "DEMO data: generated prices, not market evidence. Nothing here is investment validation (NOT VALIDATED).",
    "A direction probability is not an expected price, a return forecast, a risk level or an instruction; no costs, "
    "liquidity or position sizing are modelled.",
    "Research only: no result feeds the daily report, a strategy, a gate, a recommendation or an order.",
    "Folds reuse one dataset; comparing many settings on the same folds overstates the best of them.",
    "Once the holdout has been examined it is no longer untouched; the number of looks is shown with the dataset and "
    "includes looks at any other dataset whose holdout sessions overlap it.",
    "Out-of-bag accuracy is a diagnostic only, never chronological out-of-sample evidence.",
    "Model probabilities (random forest vote shares and LightGBM p(up)) are raw, not calibrated confidence; no "
    "calibration is fitted. ECE (10 equal-width probability bins; |mean p - observed up rate| weighted by bin share) "
    "diagnoses that miscalibration and does not correct it.",
    "No embargo is added: features use only sessions up to t, and a training row is used only when its features and "
    "its outcome were both known at the fold cutoff, so no training label ends after the cutoff (one may end exactly "
    "at the first test session, whose close is known then); overlapping labels inside the training set remain "
    "correlated. Research test rows whose label ends inside the holdout are not scored (counted per fold).",
    "Features use the latest bar versions known at the dataset cutoff: a later revision replaces the original value "
    "(earlier vintages are not kept per row). The DEMO data has no revisions.",
    "Rows next to a suspension, a missing session, a no-trade day or a corporate action are excluded, so the model is "
    "never scored around such events; the exclusion counts are shown with the dataset.",
    "A run is synchronous and holds the single writer lock; an attempt running longer than 15 minutes is shown as "
    "INTERRUPTED until its result is recorded.",
]


class WorkbenchRefused(ValueError):
    """A request the workbench declines (the message says why)."""


class MLDataset(C.Record):
    dataset_id: str
    version: str = D.DATASET_VERSION
    origin: C.Origin
    knowledge: Literal["available"]
    cutoff: datetime                   # only bar versions known (on the knowledge clock) by this time are used
    first_session: date
    data_end: date
    horizon: int
    holdout_fraction: float
    holdout_start: date
    definitions: dict[str, Any]
    source: dict[str, Any]
    counts: dict[str, int]
    exclusions: dict[str, int]
    artifact: str                      # relative to the workbench folder of this home and mode
    rows_sha256: str
    code_sha256: str
    built_at: datetime


class MLRun(C.Record):
    run_id: str
    version: str = RUN_VERSION
    origin: C.Origin
    data_mode: Literal["demo"]
    dataset_id: str
    rows_sha256: str
    features: list[str]
    label: dict[str, Any]
    model_id: str
    models_version: str
    params: dict[str, Any]
    threshold: float
    min_train_rows: int
    folds: list[dict[str, str | int]]
    holdout: dict[str, str] | None
    holdout_start: str                 # research test rows must have their whole label window before it
    implementation: dict[str, str]


class MLRunAttempt(C.Record):
    attempt_id: str
    run_id: str
    origin: C.Origin
    attempt: int
    started_at: datetime


class MLRunResult(C.Record):
    result_id: str
    attempt_id: str
    run_id: str
    origin: C.Origin
    status: Literal["COMPLETED", "FAILED"]
    finished_at: datetime
    folds: list[dict[str, Any]] = []
    summary: dict[str, Any] = {}
    warnings: list[str] = []           # holdout runs: that the run counted as a look, and any earlier or overlapping look
    artifact: str | None = None
    artifact_sha256: str | None = None
    error: str | None = None


# --------------------------------------------------------------------------------------------- plumbing
def ml_root(home: Path, mode: str) -> Path:
    return Path(home) / "research" / "ml" / mode


def _inside(root: Path, rel: str) -> Path:
    p = (root / rel).resolve()
    if root.resolve() not in p.parents:
        raise WorkbenchRefused(f"artifact path {rel!r} leaves the workbench folder")
    return p


def _write_artifact(root: Path, rel: str, data: bytes) -> None:
    """Write once: an existing artifact must already hold exactly these bytes."""
    p = _inside(root, rel)
    if p.exists():
        if D.sha256(p.read_bytes()) != D.sha256(data):
            raise WorkbenchRefused(f"ARTIFACT_CONFLICT: {rel} exists with different content; artifacts are never "
                                   "overwritten")
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f"{p.name}.tmp{os.getpid()}")
    tmp.write_bytes(data)
    os.replace(tmp, p)


def read_artifact(root: Path, rel: str, sha: str) -> bytes:
    p = _inside(root, rel)
    if not p.exists():
        raise WorkbenchRefused(f"ARTIFACT_MISSING: {rel} is not in this home")
    data = p.read_bytes()
    if D.sha256(data) != sha:
        raise WorkbenchRefused(f"ARTIFACT_MODIFIED: {rel} no longer matches its recorded SHA-256")
    return data


def code_sha256() -> str:
    """Source hash of this package (line endings normalised, so checkouts with CRLF and LF agree)."""
    here = Path(__file__).parent
    return content_hash({n: hashlib.sha256((here / n).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                         for n in ("__init__.py", "dataset.py", "models.py", "workbench.py")})


def implementation() -> dict[str, str]:
    return {"code_sha256": code_sha256(), "python": platform.python_version(), **M.library_versions()}


def _iso(t: Any) -> str:
    return t.isoformat()


# --------------------------------------------------------------------------------------------- datasets
def build_dataset(store: Store, home: Path, mode: str, *, horizon: int, holdout_fraction: float,
                  data_end: date | None = None) -> tuple[MLDataset, bool]:
    """Build (or find) the dataset of this home's DEMO bars up to ``data_end``. Returns (record, newly built)."""
    if mode != "demo":
        raise WorkbenchRefused(PILOT_ONLY)
    if not 1 <= horizon <= 20:
        raise WorkbenchRefused("horizon must be 1 to 20 sessions")
    origin = C.Origin.DEMO
    latest = bars_asof(store, None, knowledge="available", origins=[origin])
    if latest.empty:
        raise WorkbenchRefused("this home has no DEMO bars: build the demo first")
    end = data_end or max(latest["session"])
    latest = latest[latest["session"] <= end]
    if latest.empty:
        raise WorkbenchRefused(f"no DEMO bars on or before {end}")
    # the latest version of every bar up to `end`; the knowledge cutoff is the latest time any of them became known.
    # (Not a second `bars_asof(cutoff)`: before the 2026-10-10 repair it compared the stored local-offset strings as
    # text and dropped the last session; independent review of the pilot, finding 1. Kept as the dataset's rule.)
    cutoff = max(D._utc(x) for x in latest["available_at"])
    bars = latest
    actions = [a for a in store.query(C.CorporateAction) if a.origin == origin and a.ex_date and a.ex_date <= end]
    rows, excl = D.build_rows(bars, actions, horizon=horizon, knowledge="available")
    if len(rows) > MAX_ROWS:
        raise WorkbenchRefused(f"{len(rows)} rows exceed the pilot bound of {MAX_ROWS}")
    hold = D.holdout_start(rows, holdout_fraction)
    csv = D.to_csv_bytes(rows)
    sha = D.sha256(csv)
    defs = D.definitions(horizon)
    observations = []
    for oid in sorted(set(bars["observation_id"])):
        o = store.get_observation(oid)
        m = re.fullmatch(r"obs_demo_prices_s(\d+)_n(\d+)", oid)          # the DEMO generator's own identity
        observations.append({"observation_id": oid, "source_identity": o.source_identity if o else None,
                             "generator": o.parser_version if o else None, "content_hash": o.content_hash if o else None,
                             "origin": o.origin.value if o else None,
                             "seed": int(m.group(1)) if m else None, "sessions": int(m.group(2)) if m else None})
    cols = ["security_id", "session", "close", "volume", "version", "available_at"]
    source = {"origin": origin.value, "observations": observations,
              "bars_sha256": content_hash([[str(v) for v in r] for r in bars[cols].itertuples(index=False, name=None)]),
              "actions_sha256": content_hash(sorted((a.model_dump(mode="json") for a in actions),
                                                    key=lambda d: d["action_id"])),
              "knowledge": "available", "cutoff": cutoff.isoformat(), "data_end": end.isoformat(),
              "holdout_fraction": holdout_fraction}
    did = D.dataset_id(sha, defs, hold, source)
    rel = f"datasets/{did}.csv"
    _write_artifact(ml_root(home, mode), rel, csv)
    old = store.get(MLDataset, did)
    if old is not None:
        return old, False
    lab = rows["label_status"] == D.LABELLED
    counts = {"rows": len(rows), "labelled": int(lab.sum()), "unlabelled_tail": int((rows["label_status"] == D.TAIL).sum()),
              "label_excluded": int((~lab & (rows["label_status"] != D.TAIL)).sum()),
              "securities": int(rows["security_id"].nunique()), "up": int((rows.loc[lab, D.LABEL_ID] == 1).sum()),
              "not_up": int((rows.loc[lab, D.LABEL_ID] == 0).sum()),
              "research_labelled": int((lab & (rows["session"] < hold)).sum()),
              "holdout_labelled": int((lab & (rows["session"] >= hold)).sum())}
    rec = MLDataset(dataset_id=did, origin=origin, knowledge="available", cutoff=cutoff, first_session=min(rows["session"]),
                    data_end=end, horizon=horizon, holdout_fraction=holdout_fraction, holdout_start=hold, definitions=defs,
                    source=source, counts=counts, exclusions=excl, artifact=rel, rows_sha256=sha,
                    code_sha256=code_sha256(), built_at=utcnow())
    store.put(rec, id_field="dataset_id")
    return rec, True


def load_rows(home: Path, mode: str, ds: MLDataset) -> pd.DataFrame:
    return D.from_csv_bytes(read_artifact(ml_root(home, mode), ds.artifact, ds.rows_sha256))


# ------------------------------------------------------------------------------------------------ folds
def _first_known(rows: pd.DataFrame, session: date) -> datetime:
    return min(rows.loc[rows["session"] == session, "feature_available_at"])


def plan_folds(rows: pd.DataFrame, hold: date, n_folds: int) -> list[dict[str, str | int]]:
    """Explicit expanding-window folds over the labelled research sessions (before ``hold``)."""
    if not 2 <= n_folds <= 8:
        raise WorkbenchRefused("n_folds must be 2 to 8")
    lab = rows[rows["label_status"] == D.LABELLED]
    research = sorted(set(lab.loc[lab["session"] < hold, "session"]))
    k = n_folds + 1
    if len(research) < 5 * k:
        raise WorkbenchRefused(f"{len(research)} labelled research sessions are too few for {n_folds} folds")
    out: list[dict[str, str | int]] = []
    for f in range(1, k):
        start, end = research[len(research) * f // k], research[len(research) * (f + 1) // k - 1]
        out.append({"fold": f, "train_cutoff": _iso(_first_known(rows, start)), "test_start": _iso(start),
                    "test_end": _iso(end)})
    return out


def plan_holdout(rows: pd.DataFrame, hold: date) -> dict[str, str]:
    lab = rows[rows["label_status"] == D.LABELLED]
    sessions = sorted(set(lab.loc[lab["session"] >= hold, "session"]))
    if not sessions:
        raise WorkbenchRefused("the holdout has no labelled sessions")
    return {"train_cutoff": _iso(_first_known(rows, hold)), "test_start": _iso(hold), "test_end": _iso(sessions[-1])}


# ---------------------------------------------------------------------------------------------- metrics
def metrics(y: np.ndarray, p: np.ndarray, threshold: float) -> dict[str, Any]:
    """Accuracy at the fixed threshold, Brier score, log loss (when finite) and AUC (when both classes occur). An
    unavailable metric is None with its reason."""
    y, p = np.asarray(y, dtype=float), np.asarray(p, dtype=float)
    n, up = len(y), int(y.sum())
    out: dict[str, Any] = {"n": n, "up": up, "up_rate": up / n if n else None, "unavailable": {}}
    if n == 0:
        for k in ("accuracy", "brier", "log_loss", "auc", "ece"):
            out[k] = None
            out["unavailable"][k] = "no evaluated rows"
        return out
    # expected calibration error over 10 equal-width probability bins (|mean p - up rate| weighted by bin share)
    bins = np.clip((p * 10).astype(int), 0, 9)
    out["ece"] = float(sum(abs(p[bins == b].mean() - y[bins == b].mean()) * (bins == b).mean()
                           for b in range(10) if (bins == b).any()))
    out["accuracy"] = float(np.mean((p >= threshold).astype(float) == y))
    out["brier"] = float(np.mean((p - y) ** 2))
    if np.any((p <= 0) & (y == 1)) or np.any((p >= 1) & (y == 0)):
        out["log_loss"] = None
        out["unavailable"]["log_loss"] = "a probability of exactly 0 or 1 was wrong, so log loss is infinite"
    else:
        with np.errstate(divide="ignore", invalid="ignore"):
            terms = np.where(y == 1, np.log(np.where(p > 0, p, 1.0)), np.log(np.where(p < 1, 1 - p, 1.0)))
        out["log_loss"] = float(-np.mean(terms))
    if 0 < up < n:
        r = rankdata(p)
        out["auc"] = float((r[y == 1].sum() - up * (up + 1) / 2) / (up * (n - up)))
    else:
        out["auc"] = None
        out["unavailable"]["auc"] = "only one class among the evaluated rows"
    return out


def comparison(model: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """The model against the baseline on the same rows. Brier skill = 1 - Brier(model) / Brier(baseline)."""
    out: dict[str, Any] = {"unavailable": {}}
    for k in ("accuracy", "brier", "log_loss", "auc"):
        a, b = model.get(k), base.get(k)
        out[f"{k}_difference"] = None if a is None or b is None else a - b
    if model.get("brier") is None or not base.get("brier"):
        out["brier_skill"] = None
        out["unavailable"]["brier_skill"] = "the baseline Brier score is zero or unavailable"
    else:
        out["brier_skill"] = 1 - model["brier"] / base["brier"]
    return out


# ------------------------------------------------------------------------------------------------- runs
def run_spec(ds: MLDataset, rows: pd.DataFrame, *, model_id: str, params: dict[str, Any] | None, n_folds: int,
             min_train_rows: int, examine_holdout: bool) -> MLRun:
    if not 50 <= min_train_rows <= 5000:
        raise WorkbenchRefused("min_train_rows must be 50 to 5000")
    p = M.validate_params(model_id, params)
    folds = plan_folds(rows, ds.holdout_start, n_folds)
    holdout = plan_holdout(rows, ds.holdout_start) if examine_holdout else None
    body = {"version": RUN_VERSION, "origin": ds.origin.value, "data_mode": "demo", "dataset_id": ds.dataset_id,
            "rows_sha256": ds.rows_sha256, "features": FEATURE_COLS, "label": ds.definitions["label"], "model_id": model_id, "models_version": M.MODELS_VERSION, "params": p,
            "threshold": M.THRESHOLD, "min_train_rows": min_train_rows, "folds": folds, "holdout": holdout,
            "holdout_start": ds.holdout_start.isoformat(),
            "implementation": implementation()}
    return MLRun(run_id="mlr_" + content_hash(body)[:20], **body)


def _window(lab: pd.DataFrame, rows: pd.DataFrame, cutoff: datetime, start: date, end: date,
            labels_before: date | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    before = lab[lab["session"] < start]
    # a training row needs both its outcome and its features known at the cutoff (a later revision of a feature-window
    # bar makes the row unknown then; review finding 2)
    known = [lt <= cutoff and ft <= cutoff for lt, ft in zip(before["label_available_at"], before["feature_available_at"])]
    train = before[known]
    test = lab[(lab["session"] >= start) & (lab["session"] <= end)]
    spill = 0
    if labels_before is not None:                 # research scores never use holdout outcomes (review finding 3)
        keep = [e < labels_before for e in test["label_end"]]
        spill = len(test) - sum(keep)
        test = test[keep]
    in_window = rows[(rows["session"] >= start) & (rows["session"] <= end)]
    info = {"train_rows": len(train), "purged_rows": len(before) - len(train), "test_label_in_holdout_rows": spill,
            "train_first": _iso(min(train["session"])) if len(train) else None,
            "train_last": _iso(max(train["session"])) if len(train) else None,
            "train_last_label_end": _iso(max(train["label_end"])) if len(train) else None,
            "train_last_label_known": _iso(max(train["label_available_at"])) if len(train) else None,
            "train_up_rate": float(train[D.LABEL_ID].mean()) if len(train) else None,
            "test_rows": len(test), "test_unscored_rows": len(in_window) - len(test),
            "test_first": _iso(min(test["session"])) if len(test) else None,
            "test_last": _iso(max(test["session"])) if len(test) else None,
            "train_cutoff": _iso(cutoff)}
    if len(train) and max(max(train["label_available_at"]), max(train["feature_available_at"])) > cutoff:   # never
        raise AssertionError("a training row was not known at the fold cutoff")
    if len(test) and len(train) and max(train["session"]) >= start:
        raise AssertionError("a training row is not before the test window")
    return train, test, info


def _evaluate(rows: pd.DataFrame, run: MLRun) -> tuple[list[dict[str, Any]], dict[str, Any], pd.DataFrame]:
    lab = rows[rows["label_status"] == D.LABELLED]
    windows = [("fold", f["fold"], f["train_cutoff"], f["test_start"], f["test_end"]) for f in run.folds]
    if run.holdout:
        windows.append(("holdout", 0, run.holdout["train_cutoff"], run.holdout["test_start"], run.holdout["test_end"]))
    folds, preds = [], []
    for kind, n, cut, s0, s1 in windows:
        train, test, info = _window(lab, rows, datetime.fromisoformat(str(cut)), date.fromisoformat(str(s0)),
                                    date.fromisoformat(str(s1)),
                                    date.fromisoformat(run.holdout_start) if kind == "fold" else None)
        info = {"set": kind, "fold": n, "test_start": str(s0), "test_end": str(s1), **info}
        y_tr = train[D.LABEL_ID].to_numpy(dtype=int)
        why = ("INSUFFICIENT_TRAINING_ROWS" if len(train) < run.min_train_rows else
               "SINGLE_CLASS_TRAINING" if len(set(y_tr)) < 2 else "EMPTY_TEST_WINDOW" if not len(test) else None)
        if why:
            folds.append({**info, "skipped": why})
            continue
        X_tr, X_te = train[FEATURE_COLS].to_numpy(dtype=float), test[FEATURE_COLS].to_numpy(dtype=float)
        y_te = test[D.LABEL_ID].to_numpy(dtype=int)
        p_m, diag = M.fit_predict(run.model_id, run.params, X_tr, y_tr, X_te)
        p_b, _ = M.fit_predict("base_rate", {}, X_tr, y_tr, X_te)
        mm, mb = metrics(y_te, p_m, run.threshold), metrics(y_te, p_b, run.threshold)
        folds.append({**info, "skipped": None, "model": mm, "baseline": mb, "comparison": comparison(mm, mb),
                      "diagnostics": diag})
        preds.append(pd.DataFrame({"set": kind, "fold": n, "security_id": test["security_id"].to_numpy(),
                                   "session": test["session"].to_numpy(), "label_end": test["label_end"].to_numpy(),
                                   "y": y_te, "p_model": p_m, "p_baseline": p_b}))
    pred = pd.concat(preds, ignore_index=True) if preds else pd.DataFrame(
        columns=["set", "fold", "security_id", "session", "label_end", "y", "p_model", "p_baseline"])
    summary: dict[str, Any] = {"folds_evaluated": sum(1 for f in folds if f["set"] == "fold" and not f["skipped"]),
                               "folds_skipped": sum(1 for f in folds if f["set"] == "fold" and f["skipped"])}
    for kind in ("fold", "holdout"):
        if kind == "holdout" and not run.holdout:
            continue
        part = pred[pred["set"] == kind]
        y = part["y"].to_numpy(dtype=int)
        mm = metrics(y, part["p_model"].to_numpy(dtype=float), run.threshold)
        mb = metrics(y, part["p_baseline"].to_numpy(dtype=float), run.threshold)
        summary["research" if kind == "fold" else "holdout"] = {"model": mm, "baseline": mb,
                                                               "comparison": comparison(mm, mb)}
    return folds, summary, pred


def _pred_csv(pred: pd.DataFrame) -> bytes:
    lines = ["set,fold,security_id,session,label_end,y,p_model,p_baseline"]
    for r in pred.itertuples(index=False):
        lines.append(f"{r.set},{int(r.fold)},{r.security_id},{r.session.isoformat()},{r.label_end.isoformat()},{int(r.y)},"
                     f"{float(r.p_model)!r},{float(r.p_baseline)!r}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def attempts(store: Store, run_id: str) -> list[MLRunAttempt]:
    return sorted(store.query(MLRunAttempt, where="json_extract(payload,'$.run_id')=?", params=(run_id,)),
                  key=lambda a: a.attempt)


def results(store: Store, run_id: str) -> dict[str, MLRunResult]:
    return {r.attempt_id: r for r in store.query(MLRunResult, where="json_extract(payload,'$.run_id')=?",
                                                 params=(run_id,))}


def attempt_status(a: MLRunAttempt, res: MLRunResult | None, later: bool, now: datetime | None = None) -> str:
    if res is not None:
        return res.status
    if later or (now or utcnow()) - a.started_at > timedelta(seconds=MAX_ATTEMPT_SECONDS):
        return "INTERRUPTED"
    return "IN_PROGRESS"


def run(store: Store, home: Path, mode: str, *, dataset_id: str, model_id: str, params: dict[str, Any] | None = None,
        n_folds: int = 4, min_train_rows: int = 200, examine_holdout: bool = False) -> tuple[MLRun, MLRunResult, bool]:
    """Run (or find the completed run of) an approved model on a stored dataset. Returns (run, result, newly run)."""
    if mode != "demo":
        raise WorkbenchRefused(PILOT_ONLY)
    ds = store.get(MLDataset, dataset_id)
    if ds is None or ds.origin != C.Origin.DEMO:
        raise WorkbenchRefused(f"no DEMO workbench dataset {dataset_id!r} in this home")
    rows = load_rows(home, mode, ds)
    spec = run_spec(ds, rows, model_id=model_id, params=params, n_folds=n_folds, min_train_rows=min_train_rows,
                    examine_holdout=examine_holdout)
    store.put(spec, id_field="run_id")
    done = results(store, spec.run_id)
    prior = attempts(store, spec.run_id)
    for a in prior:
        r = done.get(a.attempt_id)
        if r is not None and r.status == "COMPLETED":
            return spec, r, False
    n = (prior[-1].attempt if prior else 0) + 1
    warnings = (holdout_warnings(store, ds, own_holdout_looks(store, dataset_id), home=home, mode=mode)
                if spec.holdout else [])
    att = MLRunAttempt(attempt_id=f"{spec.run_id}.a{n}", run_id=spec.run_id, origin=spec.origin, attempt=n,
                       started_at=utcnow())
    store.put(att, id_field="attempt_id")
    try:
        folds, summary, pred = _evaluate(rows, spec)
        data = _pred_csv(pred)
        rel = f"runs/{spec.run_id}/{att.attempt_id}.predictions.csv"
        _write_artifact(ml_root(home, mode), rel, data)
        res = MLRunResult(result_id=f"{att.attempt_id}.result", attempt_id=att.attempt_id, run_id=spec.run_id,
                          origin=spec.origin, status="COMPLETED", finished_at=utcnow(), folds=folds, summary=summary,
                          warnings=warnings, artifact=rel, artifact_sha256=D.sha256(data))
    except Exception as e:  # noqa: BLE001 - recorded as this attempt's FAILED result, never hidden
        res = MLRunResult(result_id=f"{att.attempt_id}.result", attempt_id=att.attempt_id, run_id=spec.run_id,
                          origin=spec.origin, status="FAILED", finished_at=utcnow(),
                          warnings=warnings, error=f"{type(e).__name__}: {str(e)[:500]}")
    store.put(res, id_field="result_id")
    return spec, res, True


# ------------------------------------------------------------------------------------------------ reads
def own_holdout_looks(store: Store, dataset_id: str) -> int:
    """Attempts that evaluated this dataset's holdout (failed and interrupted attempts may have looked too)."""
    examined = {r.run_id for r in store.query(MLRun, where="json_extract(payload,'$.dataset_id')=?", params=(dataset_id,))
                if r.holdout}
    return sum(len(attempts(store, rid)) for rid in examined)


def examined_overlaps(store: Store, ds: MLDataset, since: date) -> list[dict[str, Any]]:
    """Other datasets of the same origin whose holdout sessions (holdout_start .. data_end) reach ``since`` .. ``ds.data_end``
    and whose holdout was examined (``since`` is the holdout start for a holdout, the first session for a selection)."""
    out = []
    for other in store.query(MLDataset):
        looks = own_holdout_looks(store, other.dataset_id)
        if (other.dataset_id != ds.dataset_id and other.origin == ds.origin and looks > 0
                and other.holdout_start <= ds.data_end and other.data_end >= since):
            out.append({"dataset_id": other.dataset_id, "holdout_start": other.holdout_start.isoformat(),
                        "data_end": other.data_end.isoformat(), "looks": looks})
    return out


def holdout_looks(store: Store, dataset_id: str) -> int:
    """Holdout looks that spend this dataset's holdout: its own attempts plus the examined holdouts of every other
    dataset whose holdout sessions overlap it (looks are shared by overlapping sessions, not per dataset id)."""
    ds = store.get(MLDataset, dataset_id)
    own = own_holdout_looks(store, dataset_id)
    return own if ds is None else own + sum(o["looks"] for o in examined_overlaps(store, ds, ds.holdout_start))


def holdout_warnings(store: Store, ds: MLDataset, own_before: int, *, home: Path | None = None,
                     mode: str = "demo") -> list[str]:
    """What a holdout run must say: it counts as a look, an earlier own or overlapping look spent this holdout, and (with a
    ``home`` to read the datasets from) research on another dataset already scored sessions inside it."""
    out = ["This run examined the holdout and counted as a holdout look; the holdout is no longer untouched."]
    if own_before:
        out.append(f"WARNING: this dataset's holdout was already examined {own_before} time(s) before this run.")
    over = examined_overlaps(store, ds, ds.holdout_start)
    if over:
        out.append(f"WARNING: dataset(s) {', '.join(o['dataset_id'] for o in over)} overlap this dataset's holdout sessions "
                   f"and their holdout was examined ({sum(o['looks'] for o in over)} look(s)); this holdout is not an "
                   "untouched test.")
    if home is not None:
        for e in research_exposure(store, ds, home, mode):
            if e.get("unknown"):
                out.append(f"WARNING: research exposure of this holdout from dataset {e['dataset_id']} could not be "
                           "determined (artifact missing or modified); treat this holdout as possibly exposed.")
                continue
            what = ("were planned to be scored (a run without a completed result counts its planned folds) by"
                    if e.get("upper_bound") else "were scored by")
            out.append(f"WARNING: this holdout was already exposed to research on dataset {e['dataset_id']}: "
                       f"{_sessions_text(e['sessions'], e.get('upper_bound'))} inside it {what} {len(e['run_ids'])} "
                       f"research run(s) ({', '.join(e['run_ids'])}); this is a research exposure, not a holdout look, but "
                       "this holdout is not an untouched test for anything selected on that dataset.")
    return out


# --------------------------------------------------------------------------------------- research exposure (T-042)
def _sessions_text(n: int | None, upper_bound: bool | None = False) -> str:
    if n is None:
        return "an unknown number of sessions"
    return f"up to {n} session(s)" if upper_bound else f"{n} session(s)"


def _scored_sessions(store: Store, home: Path, mode: str, b: MLDataset,
                     run_ids: set[str] | None = None) -> tuple[dict[str, set[date]], set[str]] | None:
    """For every research (no-holdout) run of dataset ``b`` that has an attempt: the sessions its folds scored (evaluated
    folds of its completed result; a run without one is counted by its planned fold windows, an upper bound). ``None`` when
    the dataset's rows cannot be read back."""
    runs = [r for r in store.query(MLRun, where="json_extract(payload,'$.dataset_id')=?", params=(b.dataset_id,))
            if r.holdout is None and attempts(store, r.run_id) and (run_ids is None or r.run_id in run_ids)]
    if not runs:
        return {}, set()
    try:
        rows = load_rows(home, mode, b)
    except WorkbenchRefused:
        return None
    lab = rows[rows["label_status"] == D.LABELLED]
    lab = lab[[e < b.holdout_start for e in lab["label_end"]]]          # research test rows end before the holdout
    sessions = sorted(set(lab["session"]))
    out: dict[str, set[date]] = {}
    bound: set[str] = set()                       # runs counted by planned windows (no completed result)
    for r in runs:
        done = [x for x in results(store, r.run_id).values() if x.status == "COMPLETED"]
        if done:
            wins = [(f["test_first"], f["test_last"]) for f in done[0].folds
                    if f.get("set") == "fold" and not f.get("skipped") and f.get("test_first")]
        else:
            bound.add(r.run_id)
            wins = [(f["test_start"], f["test_end"]) for f in r.folds]
        spans = [(date.fromisoformat(str(x)), date.fromisoformat(str(y))) for x, y in wins]
        out[r.run_id] = {s for s in sessions if any(x <= s <= y for x, y in spans)}
    return out, bound


def _tuning_ids(store: Store, dataset_id: str, run_ids: set[str]) -> list[str]:
    from egxlab.research.ml import tuning as TU            # deferred: tuning imports this module
    out = []
    for t in store.query(TU.MLTuning, where="json_extract(payload,'$.dataset_id')=?", params=(dataset_id,)):
        if any(tr["run_id"] in run_ids for res in TU.results(store, t.tuning_id) for tr in res.trials):
            out.append(t.tuning_id)
    return sorted(out)


def _exposure(store: Store, b: MLDataset, a: MLDataset, scored: tuple[dict[str, set[date]], set[str]] | None) -> dict[str, Any] | None:
    """What dataset ``b``'s research scored inside dataset ``a``'s holdout window (``holdout_start .. data_end``)."""
    if scored is None:
        return {"dataset_id": b.dataset_id, "sessions": None, "run_ids": [], "tuning_ids": [], "unknown": True,
                "upper_bound": False}
    scored, bound = scored
    inside = {rid: {s for s in ss if a.holdout_start <= s <= a.data_end} for rid, ss in scored.items()}
    inside = {rid: ss for rid, ss in inside.items() if ss}
    if not inside:
        return None
    return {"dataset_id": b.dataset_id, "sessions": len(set().union(*inside.values())), "run_ids": sorted(inside),
            "upper_bound": bool(bound & set(inside)), "tuning_ids": _tuning_ids(store, b.dataset_id, set(inside))}


def _could_reach(b: MLDataset, a: MLDataset) -> bool:
    """Cheap pre-check: b's research region (first session .. its holdout start) can meet a's holdout window."""
    return (b.dataset_id != a.dataset_id and b.origin == a.origin and b.first_session <= a.data_end
            and b.holdout_start > a.holdout_start)


def research_exposure(store: Store, ds: MLDataset, home: Path, mode: str) -> list[dict[str, Any]]:
    """Research exposure of ``ds``'s holdout (rule 9: access is recorded and consumes independence): per other dataset whose
    research runs or tunings scored sessions inside ``ds``'s holdout window, the distinct session count, the run ids and the
    tuning ids. This is NOT a holdout look and is not part of ``holdout_looks``; it is read from the stored runs."""
    out = []
    for b in sorted(store.query(MLDataset), key=lambda x: x.dataset_id):
        if _could_reach(b, ds):
            e = _exposure(store, b, ds, _scored_sessions(store, home, mode, b))
            if e:
                out.append(e)
    return out


def exposed_holdouts(store: Store, b: MLDataset, home: Path, mode: str,
                     run_ids: set[str] | None = None) -> list[dict[str, Any]]:
    """The reverse view: which other datasets' holdout windows did ``b``'s research runs (optionally only ``run_ids``) score
    sessions inside. Each entry names the exposed dataset in ``dataset_id``."""
    others = [a for a in sorted(store.query(MLDataset), key=lambda x: x.dataset_id) if _could_reach(b, a)]
    if not others:
        return []
    scored = _scored_sessions(store, home, mode, b, run_ids)
    out = []
    for a in others:
        e = _exposure(store, b, a, scored)
        if e:
            out.append({**e, "dataset_id": a.dataset_id})
    return out


def exposure_note(exposed: list[dict[str, Any]], subject: str) -> str:
    """The plain-words record of what ``subject`` (a run or tuning) scored inside other datasets' holdouts."""
    known = [e for e in exposed if not e.get("unknown")]
    unknown = [e for e in exposed if e.get("unknown")]
    parts = "; ".join(f"{_sessions_text(e['sessions'], e.get('upper_bound'))} inside the holdout of dataset "
                      f"{e['dataset_id']}" for e in known)
    text = "RESEARCH EXPOSURE:"
    if known:
        text += (f" {subject} scored {parts}"
                 + (" (an upper bound: planned folds of a run without a completed result)"
                    if any(e.get("upper_bound") for e in known) else "")
                 + "; this is a research exposure, not a holdout look, but that holdout is no longer independent of the "
                   "selection made here.")
    if unknown:
        text += (f" Research exposure of the holdout of dataset {', '.join(e['dataset_id'] for e in unknown)} could not be "
                 "determined (artifact missing or modified); treat it as possibly exposed.")
    return text


def _looks(store: Store, dataset_id: str) -> dict[str, int]:
    """Both look counts, labelled: shared (overlap-aware) and own (this dataset only); ``holdout_looks`` = shared."""
    shared = holdout_looks(store, dataset_id)
    return {"holdout_looks": shared, "holdout_looks_shared": shared, "holdout_looks_own": own_holdout_looks(store, dataset_id)}


def run_view(store: Store, spec: MLRun, now: datetime | None = None) -> dict[str, Any]:
    atts, res = attempts(store, spec.run_id), results(store, spec.run_id)
    rows = []
    for i, a in enumerate(atts):
        r = res.get(a.attempt_id)
        rows.append({"attempt_id": a.attempt_id, "attempt": a.attempt, "started_at": _iso(a.started_at),
                     "finished_at": _iso(r.finished_at) if r else None,
                     "status": attempt_status(a, r, i < len(atts) - 1, now), "error": r.error if r else None})
    latest = next((res[a.attempt_id] for a in reversed(atts) if res.get(a.attempt_id) and
                   res[a.attempt_id].status == "COMPLETED"), None)
    return {"run": spec.model_dump(mode="json"), "attempts": rows,
            "status": rows[-1]["status"] if rows else "NOT_STARTED",
            "result": latest.model_dump(mode="json") if latest else None}


def overview(store: Store, mode: str, home: Path | None = None) -> dict[str, Any]:
    datasets = sorted(store.query(MLDataset), key=lambda d: d.built_at, reverse=True)
    run_rows = []
    for r in store.query(MLRun):
        v = run_view(store, r)
        head = ((v["result"] or {}).get("summary") or {}).get("research")
        run_rows.append({"run_id": r.run_id, "dataset_id": r.dataset_id, "model_id": r.model_id, "params": r.params,
                         "folds": len(r.folds), "holdout_examined": r.holdout is not None, "status": v["status"],
                         "attempts": len(v["attempts"]),
                         "started_at": v["attempts"][-1]["started_at"] if v["attempts"] else None,
                         "research": head})
    run_rows.sort(key=lambda x: x["started_at"] or "", reverse=True)
    return {"pilot": "DEMO research workbench (DR-010)", "available": mode == "demo",
            "refusal": None if mode == "demo" else PILOT_ONLY,
            "datasets": [{**d.model_dump(mode="json"), **_looks(store, d.dataset_id),
                          "research_exposure": research_exposure(store, d, home, mode) if home is not None else None,
                          "variations": sum(1 for r in run_rows if r["dataset_id"] == d.dataset_id)}
                         for d in datasets],
            "runs": run_rows, "catalogue": M.catalogue_view(), "threshold": M.THRESHOLD,
            "feature_definitions": [{"id": k, "definition": v} for k, v in D.FEATURES.items()],
            "limitations": LIMITATIONS}


def artifact_check(home: Path, mode: str, rel: str | None, sha: str | None) -> str | None:
    """OK, or why the stored predictions file can no longer back its result (review finding 6)."""
    if not rel or not sha:
        return None
    try:
        read_artifact(ml_root(home, mode), rel, sha)
    except WorkbenchRefused as e:
        return str(e)
    return "OK"


def run_detail(store: Store, run_id: str, *, home: Path, mode: str) -> dict[str, Any] | None:
    spec = store.get(MLRun, run_id)
    if spec is None:
        return None
    ds = store.get(MLDataset, spec.dataset_id)
    v = run_view(store, spec)
    res = v["result"] or {}
    dataset = ({**ds.model_dump(mode="json"), "research_exposure": research_exposure(store, ds, home, mode)}
               if ds else None)
    return {**v, "dataset": dataset,
            "artifact_check": artifact_check(home, mode, res.get("artifact"), res.get("artifact_sha256")),
            **_looks(store, spec.dataset_id), "limitations": LIMITATIONS}


__all__ = ["RUN_VERSION", "MAX_ATTEMPT_SECONDS", "LIMITATIONS", "PILOT_ONLY", "WorkbenchRefused", "MLDataset", "MLRun",
           "MLRunAttempt", "MLRunResult", "ml_root", "read_artifact", "code_sha256", "implementation", "build_dataset",
           "load_rows", "plan_folds", "plan_holdout", "metrics", "comparison", "run_spec", "run", "attempts", "results",
           "attempt_status", "own_holdout_looks", "examined_overlaps", "holdout_looks",
           "holdout_warnings", "research_exposure", "exposed_holdouts", "exposure_note", "run_view", "overview", "run_detail"]
