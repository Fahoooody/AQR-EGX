"""Bounded, training-only tuning of the DR-010 workbench (``ml-tuning/1``).

A tuning declares a small grid of catalogue parameters for one approved model, one objective and one direction before any
fit. Every candidate is an ordinary workbench run (``workbench.run``, never the holdout), so each trial keeps the run's
folds, attempts, results and artifact. The selected candidate is the best pooled research (pre-holdout) score among the
completed trials, ties to the earliest candidate in declared order. Nothing about how a single run fits, folds, scores
or records changes here.

The selected score is optimistically biased by the selection itself and no correction is applied; the holdout is never
examined by tuning, so an unbiased estimate needs a separate explicit holdout run (which counts as a look).

**Records** are append-only: ``MLTuning`` (the declared spec, content-addressed) and numbered ``MLTuningResult`` records
(``<tuning_id>.r<n>``). A COMPLETED latest result is returned as it is; a PARTIAL one (some trial FAILED) is retried by a
repeat, which appends the next result. DEMO data in a DEMO home only, like the workbench."""
from __future__ import annotations

import hashlib
import itertools
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store
from egxlab.research.ml import models as M
from egxlab.research.ml import workbench as W

TUNING_VERSION = "ml-tuning/1"
TUNABLE = ("random_forest", "lightgbm")
MAX_KEYS, MAX_VALUES, MAX_CANDIDATES = 4, 6, 12
OBJECTIVES = {"brier": "lower", "log_loss": "lower", "auc": "higher"}
BIAS_NOTE = ("SELECTION BIAS: the selected candidate's research score is optimistically biased by selection among "
             "{n} trials in this tuning; {total} research runs ({model_n} of {model}) and {t} tuning(s) exist on this "
             "dataset, and every one of them is a look at the same research folds; no multiple-testing correction is "
             "applied; an unbiased estimate needs the holdout, which tuning never examines; evaluate the selected params "
             "with an explicit holdout run, which counts as a holdout look; the only valid holdout evaluation of the "
             "selected params is an explicit holdout run on this dataset ({dataset_id}) while no overlapping dataset's "
             "holdout has been examined.")
HOLDOUT_WARNING = ("WARNING: this dataset's holdout was already examined {n} time(s) before this tuning, so it is no "
                   "longer an untouched test for this selection.")
OVERLAP_WARNING = ("WARNING: dataset(s) {ids} share sessions with this dataset and their holdout was examined "
                   "({looks} look(s)); outcomes from those sessions may inform this selection, so neither holdout is an "
                   "untouched test for it.")


class MLTuning(C.Record):
    tuning_id: str
    version: str = TUNING_VERSION
    origin: C.Origin
    dataset_id: str
    rows_sha256: str
    model_id: str
    grid: dict[str, list[Any]]
    candidates: list[dict[str, Any]]           # validated full parameter sets, declared order
    n_folds: int
    min_train_rows: int
    objective: str
    direction: str
    selection_rule: str
    implementation: dict[str, str]
    created_at: datetime


class MLTuningResult(C.Record):
    result_id: str                             # <tuning_id>.r<number>
    tuning_id: str
    origin: C.Origin
    number: int
    status: Literal["COMPLETED", "PARTIAL"]
    finished_at: datetime
    trials: list[dict[str, Any]]
    n_trials: int
    selected: dict[str, Any] | None
    selection_reason: str
    objective_range: dict[str, Any] | None
    holdout_looks_before: int
    holdout_looks_after: int
    overlapping_examined_holdouts: list[dict[str, Any]]    # other datasets on shared sessions whose holdout was looked at
    research_runs_on_dataset: dict[str, Any]               # every research run (no holdout) on the dataset, after the trials
    tunings_on_dataset: int
    notes: list[str]


def tuning_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def implementation() -> dict[str, str]:
    return {**W.implementation(), "tuning_sha256": tuning_sha256()}


# ------------------------------------------------------------------------------------------------- the grid
def candidates(model_id: str, grid: dict[str, Any]) -> list[dict[str, Any]]:
    """The validated candidates of a grid in declared order (keys sorted, values as given), identical ones dropped."""
    if model_id not in TUNABLE:
        raise W.WorkbenchRefused(f"tuning supports {', '.join(TUNABLE)}; {model_id!r} is not tunable (base_rate is the "
                                 "baseline)")
    if not isinstance(grid, dict) or not grid:
        raise W.WorkbenchRefused("the grid needs at least one parameter")
    if len(grid) > MAX_KEYS:
        raise W.WorkbenchRefused(f"the grid has {len(grid)} parameters; at most {MAX_KEYS} are allowed")
    known = M.CATALOGUE[model_id]["params"].model_fields
    for k, vals in grid.items():
        if k == "seed":
            raise W.WorkbenchRefused("seed cannot be tuned: searching over seeds only mines noise")
        if k not in known:
            raise W.WorkbenchRefused(f"unknown parameter {k!r} for {model_id}; allowed: "
                                     f"{', '.join(n for n in known if n != 'seed')}")
        if not isinstance(vals, (list, tuple)) or not vals:
            raise W.WorkbenchRefused(f"{k} needs at least one value (a list)")
        if len(vals) > MAX_VALUES:
            raise W.WorkbenchRefused(f"{k} has {len(vals)} values; at most {MAX_VALUES} are allowed")
        if any(isinstance(v, bool) or isinstance(v, (list, tuple, dict)) for v in vals):
            raise W.WorkbenchRefused(f"{k}: values are numbers or strings")
    total = math.prod(len(v) for v in grid.values())
    if total > MAX_CANDIDATES:
        raise W.WorkbenchRefused(f"the grid has {total} candidates; at most {MAX_CANDIDATES} are allowed")
    keys = sorted(grid)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for combo in itertools.product(*(grid[k] for k in keys)):
        try:
            p = M.validate_params(model_id, dict(zip(keys, combo)))
        except ValueError as e:
            raise W.WorkbenchRefused(f"a grid value is refused: {e}") from None
        h = content_hash(p)
        if h not in seen:
            seen.add(h)
            out.append(p)
    return out


# --------------------------------------------------------------------------------------------------- reads
def results(store: Store, tuning_id: str) -> list[MLTuningResult]:
    return sorted(store.query(MLTuningResult, where="json_extract(payload,'$.tuning_id')=?", params=(tuning_id,)),
                  key=lambda r: r.number)


def tunings(store: Store) -> list[dict[str, Any]]:
    """The overview rows, newest first."""
    out = []
    for t in sorted(store.query(MLTuning), key=lambda x: x.created_at, reverse=True):
        res = results(store, t.tuning_id)
        last = res[-1] if res else None
        out.append({"tuning_id": t.tuning_id, "dataset_id": t.dataset_id, "model_id": t.model_id, "objective": t.objective,
                    "n_trials": len(t.candidates), "status": last.status if last else "NOT_STARTED",
                    "selected_params": last.selected["params"] if last and last.selected else None,
                    "created_at": t.created_at.isoformat()})
    return out


def tuning_detail(store: Store, tuning_id: str) -> dict[str, Any] | None:
    spec = store.get(MLTuning, tuning_id)
    if spec is None:
        return None
    res = results(store, tuning_id)
    shared, own = W.holdout_looks(store, spec.dataset_id), W.own_holdout_looks(store, spec.dataset_id)
    results_json = [{**r.model_dump(mode="json"), "holdout_looks_own_before": r.holdout_looks_before,
                     "holdout_looks_own_after": r.holdout_looks_after} for r in res]   # the saved before/after are own counts
    return {"tuning": spec.model_dump(mode="json"), "results": results_json,
            "status": res[-1].status if res else "NOT_STARTED", "holdout_looks": shared,
            "holdout_looks_shared": shared, "holdout_looks_own": own}


# --------------------------------------------------------------------------------------------------- tuning
def _trial(i: int, params: dict[str, Any], spec: W.MLRun, res: W.MLRunResult, objective: str) -> dict[str, Any]:
    model = (res.summary.get("research") or {}).get("model") or {}
    value = model.get(objective) if res.status == "COMPLETED" else None
    finite = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if value is not None and not finite:                    # NaN or infinity is never a score (and never selectable)
        value, why = None, f"{objective} is not finite"
    else:
        why = res.error if res.status == "FAILED" else (
            None if value is not None else (model.get("unavailable") or {}).get(objective, f"{objective} is unavailable"))
    return {"candidate_index": i, "params": params, "run_id": spec.run_id, "result_id": res.result_id,
            "status": res.status, "objective_value": value,
            "folds_evaluated": res.summary.get("folds_evaluated") if res.status == "COMPLETED" else None,
            "unavailable_reason": why}


def tune(store: Store, home: Path, mode: str, *, dataset_id: str, model_id: str, grid: dict[str, Any], n_folds: int = 4,
         min_train_rows: int = 200, objective: str = "brier") -> tuple[MLTuning, MLTuningResult, bool]:
    """Run (or find the completed tuning of) a declared grid. Returns (spec, result, newly run)."""
    if mode != "demo":
        raise W.WorkbenchRefused(W.PILOT_ONLY)
    if objective not in OBJECTIVES:
        raise W.WorkbenchRefused(f"objective must be one of {', '.join(OBJECTIVES)}")
    cands = candidates(model_id, grid)
    ds = store.get(W.MLDataset, dataset_id)
    if ds is None or ds.origin != C.Origin.DEMO:
        raise W.WorkbenchRefused(f"no DEMO workbench dataset {dataset_id!r} in this home")
    # fold and training-row settings are refused here, before anything is recorded or fitted
    W.run_spec(ds, W.load_rows(home, mode, ds), model_id=model_id, params=cands[0], n_folds=n_folds,
               min_train_rows=min_train_rows, examine_holdout=False)
    direction = OBJECTIVES[objective]
    body = {"version": TUNING_VERSION, "origin": ds.origin.value, "dataset_id": dataset_id, "rows_sha256": ds.rows_sha256,
            "model_id": model_id, "candidates": cands,
            "n_folds": n_folds, "min_train_rows": min_train_rows, "objective": objective, "direction": direction,
            "selection_rule": (f"the candidate with the {direction} pooled research (pre-holdout) {objective} among the "
                               "COMPLETED trials with a value; ties go to the earliest candidate in declared order; "
                               "the holdout is never examined"),
            "implementation": implementation()}
    tid = "mlt_" + content_hash(body)[:20]            # the raw grid is not hashed: equivalent grids are one tuning
    spec = store.get(MLTuning, tid)
    if spec is None:
        spec = MLTuning(tuning_id=tid, created_at=utcnow(), grid={k: list(v) for k, v in sorted(grid.items())}, **body)
        store.put(spec, id_field="tuning_id")
    prior = results(store, tid)
    if prior and prior[-1].status == "COMPLETED":
        return spec, prior[-1], False
    looks_before = W.own_holdout_looks(store, dataset_id)
    overlapping = W.examined_overlaps(store, ds, ds.first_session)   # other datasets on shared sessions, holdout examined
    trials, held_out = [], True
    for i, params in enumerate(spec.candidates):
        run, res, _ = W.run(store, home, mode, dataset_id=dataset_id, model_id=model_id, params=params, n_folds=n_folds,
                            min_train_rows=min_train_rows, examine_holdout=False)
        held_out = held_out and run.holdout is None
        trials.append(_trial(i, params, run, res, objective))
    looks_after = W.own_holdout_looks(store, dataset_id)
    if looks_after != looks_before or not held_out:        # an explicit check: an assert would vanish under python -O
        raise AssertionError("tuning must never examine the holdout")
    scored = [t for t in trials if t["status"] == "COMPLETED" and t["objective_value"] is not None]
    best = None
    for t in scored:                           # strictly better only, so a tie keeps the earlier candidate
        if best is None or (t["objective_value"] < best["objective_value"] if direction == "lower"
                            else t["objective_value"] > best["objective_value"]):
            best = t
    selected, reason = None, f"no completed trial has a {objective} value, so nothing was selected"
    if best is not None:
        run_res = store.get(W.MLRunResult, best["result_id"])
        selected = {"candidate_index": best["candidate_index"], "params": best["params"], "run_id": best["run_id"],
                    "result_id": best["result_id"], "objective_value": best["objective_value"],
                    "comparison": run_res.summary["research"]["comparison"]}
        reason = (f"candidate {best['candidate_index']} has the {direction} {objective} "
                  f"({best['objective_value']!r}) among {len(scored)} scored of {len(trials)} trials")
    values = [t["objective_value"] for t in scored]
    research = [r for r in store.query(W.MLRun, where="json_extract(payload,'$.dataset_id')=?", params=(dataset_id,))
                if r.holdout is None]
    by_model = {m: sum(1 for r in research if r.model_id == m) for m in sorted({r.model_id for r in research})}
    runs_on = {"total": len(research), "by_model": by_model}
    n_tunings = len(store.query(MLTuning, where="json_extract(payload,'$.dataset_id')=?", params=(dataset_id,)))
    notes = [BIAS_NOTE.format(n=len(trials), total=len(research), model_n=by_model.get(model_id, 0), model=model_id,
                              t=n_tunings, dataset_id=dataset_id)]
    if looks_before > 0:
        notes.append(HOLDOUT_WARNING.format(n=looks_before))
    if overlapping:
        notes.append(OVERLAP_WARNING.format(ids=", ".join(o["dataset_id"] for o in overlapping),
                                            looks=sum(o["looks"] for o in overlapping)))
    exposed = W.exposed_holdouts(store, ds, home, mode, {t["run_id"] for t in trials})
    if exposed:
        notes.append(W.exposure_note(exposed, "this tuning's research folds"))
    result = MLTuningResult(
        result_id=f"{tid}.r{len(prior) + 1}", tuning_id=tid, origin=spec.origin, number=len(prior) + 1,
        status="COMPLETED" if all(t["status"] == "COMPLETED" for t in trials) else "PARTIAL", finished_at=utcnow(),
        trials=trials, n_trials=len(trials), selected=selected, selection_reason=reason,
        objective_range={"min": min(values), "max": max(values), "n_scored": len(values)} if values else None,
        holdout_looks_before=looks_before, holdout_looks_after=looks_after, overlapping_examined_holdouts=overlapping,
        research_runs_on_dataset=runs_on, tunings_on_dataset=n_tunings, notes=notes)
    store.put(result, id_field="result_id")
    return spec, result, True


__all__ = ["TUNING_VERSION", "TUNABLE", "OBJECTIVES", "BIAS_NOTE", "HOLDOUT_WARNING", "OVERLAP_WARNING", "MLTuning", "MLTuningResult",
           "tuning_sha256", "implementation", "candidates", "results", "tunings", "tuning_detail", "tune"]
