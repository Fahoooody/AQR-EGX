"""The quant workbench: engine registry, parameter validation, panel construction and the one run path that saves
every attempt as a reproducible experiment (DR-011).

Each engine module registers an ``EngineSpec`` (name, version, title, parameter specs, the panel kinds it accepts, its
fixed limitations and its capability statuses) and a ``run(panel, params, seed, costs) -> EngineResult`` function. The
workbench validates parameters against the spec (unknown keys and out-of-range values are refused, defaults filled),
builds the panel, runs the engine, and saves the result, a refusal or a failure in the experiment register.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.metadata as md
import math
import traceback
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

from egxlab.contracts import utcnow
from egxlab.quant import panel as P
from egxlab.quant.costs import CostAssumptions, CostRefused
from egxlab.quant.experiments import QuantExperiment, QuantHome, experiment_id, new_record

ENGINE_MODULES = ("momentum", "pairs", "montecarlo", "frontier", "options", "fixed_income", "factors", "valuation",
                  "derivatives_lab")
PANEL_KINDS = ("synthetic", "demo", "staged", "none")
CAPABILITY_COLUMNS = ("backend_complete", "gui_complete", "synthetic_verified", "restricted_historical_tested",
                      "production_data_eligible", "investment_validated")


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: str                         # int | float | bool | choice | str | list_float | list_str
    default: Any
    help: str
    min: float | None = None
    max: float | None = None
    choices: tuple[Any, ...] = ()

    def check(self, v: Any) -> Any:
        if self.kind == "int":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or float(v) != int(v):
                raise ValueError(f"{self.name} must be an integer")
            v = int(v)
        elif self.kind == "float":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise ValueError(f"{self.name} must be a finite number")
            v = float(v)
        elif self.kind == "bool":
            if not isinstance(v, bool):
                raise ValueError(f"{self.name} must be true or false")
        elif self.kind == "choice":                 # the listed choice itself: 2.0 -> 2; True is not 1
            hit = [c for c in self.choices if c == v and isinstance(c, bool) == isinstance(v, bool)]
            if not hit:
                raise ValueError(f"{self.name} must be one of {list(self.choices)}")
            v = hit[0]
        elif self.kind == "str":
            if not isinstance(v, str) or len(v) > 200:
                raise ValueError(f"{self.name} must be a short text")
        elif self.kind in ("list_float", "list_str"):
            if not isinstance(v, list) or len(v) > 200:
                raise ValueError(f"{self.name} must be a list (at most 200 items)")
            return [ParamSpec(self.name, "float" if self.kind == "list_float" else "str", None, "", self.min, self.max).check(x)
                    for x in v]
        if self.kind in ("int", "float") and ((self.min is not None and v < self.min) or (self.max is not None and v > self.max)):
            raise ValueError(f"{self.name} must be within [{self.min}, {self.max}]")
        return v

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "default": self.default, "help": self.help, "min": self.min,
                "max": self.max, "choices": list(self.choices)}


@dataclass(frozen=True)
class EngineSpec:
    name: str
    version: str
    title: str
    summary: str
    panel_kinds: tuple[str, ...]
    params: tuple[ParamSpec, ...]
    uses_costs: bool
    limitations: tuple[str, ...]
    capability: dict[str, str]
    min_assets: int = 1
    needs_context: bool = False       # run(..., context) receives {"qhome": QuantHome, "demo_store": Store | None}

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "version": self.version, "title": self.title, "summary": self.summary,
                "panel_kinds": list(self.panel_kinds), "params": [p.describe() for p in self.params],
                "uses_costs": self.uses_costs, "limitations": list(self.limitations), "capability": self.capability,
                "min_assets": self.min_assets}


@dataclass
class EngineResult:
    summary: dict[str, Any]
    artifacts: dict[str, Any] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)


ENGINES: dict[str, tuple[EngineSpec, Callable[..., EngineResult]]] = {}


def register(spec: EngineSpec) -> Callable[[Callable[..., EngineResult]], Callable[..., EngineResult]]:
    if set(spec.capability) - set(CAPABILITY_COLUMNS):
        raise ValueError(f"{spec.name}: unknown capability columns")
    if not set(spec.panel_kinds) <= set(PANEL_KINDS):
        raise ValueError(f"{spec.name}: unknown panel kind")

    def deco(fn: Callable[..., EngineResult]) -> Callable[..., EngineResult]:
        ENGINES[spec.name] = (spec, fn)
        return fn
    return deco


def load_engines() -> dict[str, tuple[EngineSpec, Callable[..., EngineResult]]]:
    for m in ENGINE_MODULES:
        try:
            importlib.import_module(f"egxlab.quant.{m}")
        except ModuleNotFoundError as e:
            if e.name != f"egxlab.quant.{m}":
                raise
    return ENGINES


def validate_params(spec: EngineSpec, params: dict[str, Any]) -> dict[str, Any]:
    known = {p.name: p for p in spec.params}
    unknown = sorted(set(params) - set(known))
    if unknown:
        raise ValueError(f"unknown parameter(s) for {spec.name}: {unknown}")
    return {name: p.check(params.get(name, p.default)) for name, p in known.items()}


# what each engine's results also depend on, beyond the quant core and the engine file (paths under src/egxlab)
SHARED_DEPS = ("staging/matrix.py", "execution/fees.py", "contracts.py", "config.py", "db/store.py")
ENGINE_DEPS = {
    "momentum": ("research/runner.py", "research/registry.py", "research/stats.py", "research/validation.py",
                 "execution/definition.py", "execution/replay.py", "execution/rules.py", "ledger/book.py",
                 "features/spec.py", "features/ops.py", "features/snapshots.py", "features/baseline.py", "marketdata.py",
                 "identity/master.py"),
    "fixed_income": ("quant/options.py",), "derivatives_lab": ("quant/options.py", "quant/fixed_income.py"),
    "pairs": ("quant/momentum.py",), "frontier": ("quant/momentum.py", "quant/montecarlo.py"),
    "factors": ("quant/momentum.py",),
}


def implementation(engine: str) -> dict[str, Any]:
    """Source sha256 of the engine, the quant core and every module its results depend on, and the versions of the
    numerical libraries. A change in any of them gives a new experiment id (never a stale stored result)."""
    pkg = Path(__file__).resolve().parents[1]
    files = [f"quant/{f}" for f in ("panel.py", "costs.py", "experiments.py", "workbench.py", f"{engine}.py")]
    files += [f for f in SHARED_DEPS + ENGINE_DEPS.get(engine, ()) if f not in files]
    h = hashlib.sha256()
    for f in files:
        p = pkg / f
        if p.exists():
            h.update(f.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n"))
    out: dict[str, Any] = {"source_sha256": h.hexdigest(), "files": files}
    for lib in ("numpy", "pandas", "scipy", "statsmodels", "arch", "PyPortfolioOpt", "cvxpy", "QuantLib", "scikit-learn",
                "lightgbm"):
        try:
            out[lib] = md.version(lib)
        except md.PackageNotFoundError:
            out[lib] = "not installed"
    return out


MAX_SEED = 2 ** 63 - 1                              # numpy and QuantLib take any non-negative seed; SQLite holds 64 bits


def check_seed(seed: Any, name: str = "seed") -> int | None:
    """A random seed is None (where the engine allows it) or a whole number in [0, 2^63 - 1]; booleans are refused."""
    if seed is None:
        return None
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= MAX_SEED:
        raise ValueError(f"{name} must be a whole number from 0 to {MAX_SEED}, got {seed!r}")
    return seed


def build_panel(spec: dict[str, Any], *, demo_store: Any = None, staging_store: Any = None,
                now: datetime | None = None) -> P.ResearchPanel | None:
    kind = spec.get("kind", "none")
    if kind == "none":
        return None
    if kind == "synthetic":
        keys = ("seed", "n_assets", "n_sessions", "drift_ann", "vol_ann", "corr", "momentum", "pairs", "pair_half_life",
                "jump_prob", "missing_prob", "mask_prob")
        unknown = sorted(set(spec) - set(keys) - {"kind", "start"})
        if unknown:
            raise ValueError(f"unknown synthetic panel field(s): {unknown}")
        kw = {k: spec[k] for k in keys if k in spec}
        if "start" in spec:
            kw["start"] = date.fromisoformat(str(spec["start"]))
        if "seed" not in kw:
            raise ValueError("a synthetic panel needs a seed")
        check_seed(kw["seed"], "the synthetic panel seed")
        if not 1 <= int(kw.get("n_assets", 8)) <= 60 or not 3 <= int(kw.get("n_sessions", 500)) <= 5000:
            raise ValueError("synthetic panel size out of range (1-60 assets, 3-5000 sessions)")
        return P.synthetic_panel(**kw)
    if kind == "demo":
        if demo_store is None:
            raise P.PanelRefused("no demo home is available in this mode")
        return P.demo_panel(demo_store)
    if kind == "staged":
        if staging_store is None:
            raise P.PanelRefused("no staging home is configured")
        isins = spec.get("isins") or []
        if not isinstance(isins, list) or not isins or len(isins) > 50:
            raise ValueError("a staged panel needs 1-50 ISINs")
        isins = [str(x) for x in isins]
        pins = spec.get("series_ids")
        if pins is not None and (not isinstance(pins, dict) or len(pins) > 50 or set(pins) - set(isins) or
                                 not all(isinstance(v, str) for v in pins.values())):
            raise ValueError("series_ids must map requested ISINs (at most 50) to series id strings")
        return P.staged_panel(staging_store, isins, now=now or utcnow(), series_ids=pins)
    raise ValueError(f"unknown panel kind {kind!r}")


def replay_panel_spec(record: Any) -> dict[str, Any]:
    """The panel spec that re-runs a saved staged experiment on exactly the series it recorded (its actual inputs).

    The series are pinned, but masks and issues are rebuilt from the store as it is NOW. The replay reproduces the same
    digest and experiment id only on an unchanged store; a later capture of the ISIN (for example one reporting a split)
    can add a mask and so yields a different, visibly recorded digest and experiment id, never a silent identical one."""
    prov = (getattr(record, "panel", None) or {}).get("provenance") or {}
    if prov.get("selection_policy") != P.STAGED_SELECTION:
        raise ValueError("only an experiment on a staged panel recorded under staged-selection/1 can be replayed")
    return {"kind": "staged", "isins": list(record.panel["securities"]), "series_ids": dict(prov["series_ids"])}


def run_experiment(qhome: QuantHome, engine: str, *, panel_spec: dict[str, Any], params: dict[str, Any],
                   seed: int | None = None, costs: dict[str, Any] | None = None, demo_store: Any = None,
                   staging_store: Any = None, now: datetime | None = None,
                   code_revision: str = "unknown") -> tuple[QuantExperiment, bool]:
    """Run ``engine`` once and save the outcome (SUCCEEDED, REFUSED or FAILED). Same inputs -> the stored record."""
    load_engines()
    if engine not in ENGINES:
        raise ValueError(f"unknown engine {engine!r}")
    spec, fn = ENGINES[engine]
    kind = panel_spec.get("kind", "none")
    if kind not in spec.panel_kinds:
        raise ValueError(f"{engine} accepts panels {list(spec.panel_kinds)}, not {kind!r}")
    p = validate_params(spec, params)
    seed = check_seed(seed)
    cost = CostAssumptions.from_params(costs or {}) if spec.uses_costs else None
    impl = implementation(engine)
    version = f"{spec.version}+{impl['source_sha256'][:12]}"
    base = dict(engine=engine, engine_version=version, seed=seed, code_revision=code_revision,
                capability=dict(spec.capability), costs=cost.describe() if cost else None)
    try:
        panel = build_panel(panel_spec, demo_store=demo_store, staging_store=staging_store, now=now)
    except P.PanelRefused as e:
        prm = {"panel_spec": panel_spec, **p}
        eid = experiment_id(engine, version, None, prm, seed, base["costs"])
        rec = new_record(experiment_id=eid, origin=str(kind).upper(), label="REFUSED", status="REFUSED", params=prm,
                         error=f"{e}" + (f" {e.reasons}" if e.reasons else ""), limitations=list(spec.limitations), **base)
        return qhome.save(rec, {"implementation": impl})
    if panel is not None and len(panel.securities) < spec.min_assets:
        raise ValueError(f"{engine} needs at least {spec.min_assets} securities")
    origin = panel.origin if panel is not None else "HYPOTHETICAL_INPUTS"
    label = panel.label if panel is not None else ("HYPOTHETICAL INPUTS: user-stated parameters, not market quotes, "
                                                   "listed instruments or executable prices")
    eid = experiment_id(engine, version, panel.digest() if panel is not None else None, p, seed, base["costs"])
    common = dict(experiment_id=eid, origin=origin, label=label, params=p,
                  panel=panel.describe() if panel is not None else None, **base)
    old = qhome.get(eid)
    if old is not None:
        return old, False
    try:
        res = fn(panel, p, seed, cost, {"qhome": qhome, "demo_store": demo_store}) if spec.needs_context else             fn(panel, p, seed, cost)
        rec = new_record(status="SUCCEEDED", summary=res.summary, limitations=list(spec.limitations) + res.limitations,
                         **common)
        return qhome.save(rec, {**res.artifacts, "implementation": impl})
    except (CostRefused, P.PanelRefused) as e:
        rec = new_record(status="REFUSED", error=str(e), limitations=list(spec.limitations), **common)
    except Exception as e:  # noqa: BLE001 - every attempt is recorded with its reason
        tb = "".join(traceback.format_exception(e)[-3:])[-1500:]
        # a failure is stored under its own attempt id, so the next identical run retries instead of returning it
        n_failed = sum(1 for r in qhome.list() if r.experiment_id.startswith(eid + ".failed"))
        rec = new_record(status="FAILED", error=f"{type(e).__name__}: {e}\n{tb}", limitations=list(spec.limitations),
                         **{**common, "experiment_id": f"{eid}.failed{n_failed + 1}"})
    return qhome.save(rec, {"implementation": impl})


def compare(qhome: QuantHome, ids: list[str]) -> dict[str, Any]:
    """Side-by-side summaries of saved experiments (only like with like: the engines and origins are shown)."""
    recs = [qhome.get(i) for i in ids]
    missing = [i for i, r in zip(ids, recs) if r is None]
    if missing:
        raise KeyError(f"unknown experiment(s): {missing}")
    keys = sorted({k for r in recs for k, v in r.summary.items() if isinstance(v, (int, float, str)) or v is None})
    rows = {k: {r.experiment_id: r.summary.get(k) for r in recs} for k in keys}
    return {"experiments": [{"experiment_id": r.experiment_id, "engine": r.engine, "origin": r.origin, "label": r.label,
                             "status": r.status, "params": r.params, "panel_digest": (r.panel or {}).get("digest")}
                            for r in recs],
            "same_engine": len({r.engine for r in recs}) == 1,
            "same_panel": len({(r.panel or {}).get("digest") for r in recs}) == 1, "metrics": rows}


__all__ = ["ParamSpec", "EngineSpec", "EngineResult", "register", "load_engines", "validate_params", "build_panel",
           "run_experiment", "compare", "implementation", "ENGINES", "CAPABILITY_COLUMNS"]
