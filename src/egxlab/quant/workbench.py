"""The quant workbench: engine registry, parameter validation, panel construction and the one run path that saves
every attempt as a reproducible experiment (DR-011).

Each engine module registers an ``EngineSpec`` (name, version, title, parameter specs, the panel kinds it accepts, its
fixed limitations and its capability statuses) and a ``run(panel, params, seed, costs) -> EngineResult`` function. The
workbench validates parameters against the spec (unknown keys and out-of-range values are refused, defaults filled),
builds the panel, runs the engine, and saves the result, a refusal or a failure in the experiment register.
"""
from __future__ import annotations

import ast
import copy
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
                  "derivatives_lab", "regression", "kalman", "tails", "covariance", "epo", "hawkes", "orderbook",
                  "marketmaking", "execution", "gsquant", "fee_simulator")
PANEL_KINDS = ("synthetic", "demo", "staged", "none")
CAPABILITY_COLUMNS = ("backend_complete", "gui_complete", "synthetic_verified", "restricted_historical_tested",
                      "production_data_eligible", "investment_validated")
# the method contract's evidence ladder: each state is a separate claim and none implies the next
EVIDENCE_STATES = ("IMPLEMENTED", "NUMERICALLY_VERIFIED", "SYNTHETIC_ONLY", "REAL_DATA_TESTED", "INVESTMENT_VALIDATED")


@dataclass(frozen=True)
class ParamSpec:
    name: str
    kind: str                         # int | float | bool | choice | str | list_float | list_str
    default: Any
    help: str
    min: float | None = None
    max: float | None = None
    choices: tuple[Any, ...] = ()

    def _finite(self, v: Any) -> float:
        """``v`` as a finite float. A number beyond float range (an integer literal such as 10**400), inf, -inf and
        NaN are refused as a ValueError naming this parameter, never an OverflowError that the API turns into a 500."""
        try:
            f = float(v)
        except OverflowError:
            raise ValueError(f"{self.name} must be a finite number (this one is beyond the range of a float)") from None
        if not math.isfinite(f):
            raise ValueError(f"{self.name} must be a finite number")
        return f

    def check(self, v: Any) -> Any:
        if self.kind == "int":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{self.name} must be an integer")
            f = self._finite(v)
            if isinstance(v, float) and f != int(f):
                raise ValueError(f"{self.name} must be an integer")
            v = int(v)
        elif self.kind == "float":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{self.name} must be a finite number")
            v = self._finite(v)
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
    # ---- the rest of the method contract (DR-014). All optional, so the engines written before it stay valid.
    family: str = "core"              # grouping for the interface and for "these are not independent evidence"
    purpose: str = ""                 # the mathematical question the method answers, in one sentence
    inputs: tuple[str, ...] = ()      # what it reads from the panel, with units where a unit exists
    timing: str = ""                  # frequency / timing / look-ahead assumption
    produces: tuple[str, ...] = ()    # named output ports a downstream method may consume
    requires: tuple[str, ...] = ()    # named ports this method consumes and cannot run without
    optional_requires: tuple[str, ...] = ()   # ports it will use when a study supplies them, else falls back
    comparable: tuple[str, ...] = ()  # summary keys whose meaning and units are identical across engines
    evidence: str = "IMPLEMENTED"     # the strongest claim actually established (see EVIDENCE_STATES)

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "version": self.version, "title": self.title, "summary": self.summary,
                "panel_kinds": list(self.panel_kinds), "params": [p.describe() for p in self.params],
                "uses_costs": self.uses_costs, "limitations": list(self.limitations), "capability": self.capability,
                "min_assets": self.min_assets, "family": self.family, "purpose": self.purpose,
                "inputs": list(self.inputs), "timing": self.timing, "produces": list(self.produces),
                "requires": list(self.requires), "optional_requires": list(self.optional_requires),
                "comparable": list(self.comparable), "evidence": self.evidence}


class MethodRefused(ValueError):
    """The method declines to answer with the inputs it was given: too few observations, a degenerate series, an
    undefined quantity, a parameter combination the mathematics cannot support. That is a REFUSAL, recorded as
    REFUSED with its reason, and it is a different claim from a crash (FAILED). It subclasses ValueError so a caller
    that only knows about ValueError still catches it."""


@dataclass
class EngineResult:
    summary: dict[str, Any]
    artifacts: dict[str, Any] = field(default_factory=dict)
    limitations: list[str] = field(default_factory=list)


ENGINES: dict[str, tuple[EngineSpec, Callable[..., EngineResult]]] = {}
# engine module name -> why it could not be imported, rebuilt by every load_engines() call. A declared engine that
# fails to import is an absent capability, never a silent one: the reason stays here so the API, the CLI and
# run_experiment can say which engine is missing and why instead of the registry quietly having one fewer entry.
ENGINE_LOAD_ERRORS: dict[str, str] = {}
NOT_REGISTERED = "NotRegistered"      # reason prefix: the module imported but did not register its declared engine


def unavailable_note(engine: str, *, short: bool = False) -> str:
    """The sentence that says why a declared engine cannot run, or "" when it was never declared. An import failure
    and a missing registration are different reasons and are worded differently."""
    why = ENGINE_LOAD_ERRORS.get(engine)
    if not why:
        return ""
    if why.startswith(NOT_REGISTERED):
        return (f" (declared but not registered: {why})" if short else
                f" - this method is declared but not available, because it is not registered: {why}")
    return (f" (declared but its module failed to import: {why})" if short else
            f" - its module failed to import, so this method is not available: {why}")


def register(spec: EngineSpec) -> Callable[[Callable[..., EngineResult]], Callable[..., EngineResult]]:
    if set(spec.capability) - set(CAPABILITY_COLUMNS):
        raise ValueError(f"{spec.name}: unknown capability columns")
    if not set(spec.panel_kinds) <= set(PANEL_KINDS):
        raise ValueError(f"{spec.name}: unknown panel kind")
    if spec.evidence not in EVIDENCE_STATES:
        raise ValueError(f"{spec.name}: unknown evidence state {spec.evidence!r}")
    if (spec.requires or spec.optional_requires) and not spec.needs_context:
        # an engine that consumes upstream output must receive the context it arrives in, or it can never run
        raise ValueError(f"{spec.name}: declares upstream port(s) but does not set needs_context")
    if set(spec.requires) & set(spec.produces) or set(spec.optional_requires) & set(spec.produces):
        raise ValueError(f"{spec.name}: a port cannot be both required and produced")
    if set(spec.requires) & set(spec.optional_requires):
        raise ValueError(f"{spec.name}: a port cannot be both required and optional")

    def deco(fn: Callable[..., EngineResult]) -> Callable[..., EngineResult]:
        ENGINES[spec.name] = (spec, fn)
        return fn
    return deco


_ENGINE_REQUIRED_DEPS: dict[str, tuple[str, ...]] = {
    "frontier": ("pypfopt", "cvxpy"),
    "covariance": ("pypfopt",),
    "epo": ("pypfopt",),
}


def load_engines() -> dict[str, tuple[EngineSpec, Callable[..., EngineResult]]]:
    """Import every declared engine module and return the registry.

    A module that cannot be imported is recorded in ``ENGINE_LOAD_ERRORS`` with its reason and left out of the
    registry; the other engines still load. Skipping one is therefore a visible missing capability, not a silent
    reduction of the lab: ``unavailable_engines()`` reports it and ``run_experiment`` refuses by name."""
    import importlib.util

    ENGINE_LOAD_ERRORS.clear()
    for m in ENGINE_MODULES:
        missing_dep = next(
            (dep for dep in _ENGINE_REQUIRED_DEPS.get(m, ()) if importlib.util.find_spec(dep) is None),
            None,
        )
        if missing_dep is not None:
            ENGINE_LOAD_ERRORS[m] = f"ModuleNotFoundError: No module named '{missing_dep}'"
            ENGINES.pop(m, None)
            continue
        try:
            importlib.import_module(f"egxlab.quant.{m}")
        except Exception as e:  # noqa: BLE001 - one broken engine must not take the whole registry down
            ENGINE_LOAD_ERRORS[m] = f"{type(e).__name__}: {e}"
            ENGINES.pop(m, None)
    for m in ENGINE_MODULES:
        # a module that imports cleanly but registers nothing under its declared name is just as absent (T-035 DEFECT-6)
        if m not in ENGINES and m not in ENGINE_LOAD_ERRORS:
            ENGINE_LOAD_ERRORS[m] = NOT_REGISTERED + f" (the module egxlab.quant.{m} imported but registered no engine named {m!r})"
    return ENGINES


def unavailable_engines() -> list[dict[str, str]]:
    """Engines the interface declares that are not in the registry, with the import failure that removed them.

    ``load_engines()`` must have run (it rebuilds the record on every call). An entry here means the method cannot be
    run at all in this installation - which is a different claim from an engine that loads and then refuses."""
    return [{"module": m, "engine": m, "error": ENGINE_LOAD_ERRORS[m]} for m in ENGINE_MODULES if m in ENGINE_LOAD_ERRORS]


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
    # engines added after DR-014: the modules whose code decides their numbers must be in their own digest, or an
    # edit there would re-serve a stored result under the id the pre-edit code produced.
    "covariance": ("quant/frontier.py",),
    "epo": ("quant/covariance.py", "quant/frontier.py"),
    "tails": ("research/stats.py",), "regression": ("research/stats.py",),
}


def _quant_imports(pkg: Path, rel: str) -> list[str]:
    """The quant modules (``quant/x.py``) that the file ``rel`` imports, wherever the import statement sits:
    ``from egxlab.quant import x``, ``from egxlab.quant.x import y``, ``import egxlab.quant.x`` and relative forms."""
    try:
        tree = ast.parse((pkg / rel).read_bytes().decode("utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return []                                  # an unreadable file is simply not followed; it is hashed as listed
    found: list[str] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                parts = a.name.split(".")
                if parts[:2] == ["egxlab", "quant"] and len(parts) >= 3:
                    found.append(parts[2])
        elif isinstance(n, ast.ImportFrom):
            parts = (n.module or "").split(".") if n.module else []
            if n.level == 0 and parts[:2] == ["egxlab", "quant"]:
                parts = parts[2:]
            elif n.level == 1 and rel.startswith("quant/"):
                pass                               # `from . import x` / `from .x import y` inside the quant package
            elif n.level == 2 and rel.startswith("quant/") and parts[:1] == ["quant"]:
                parts = parts[1:]                  # `from ..quant import x` / `from ..quant.x import y`
            else:
                continue
            if parts:
                found.append(parts[0])
            else:
                found += [a.name for a in n.names]
    return [f"quant/{m}.py" for m in found if m.isidentifier() and (pkg / "quant" / f"{m}.py").exists()]


def quant_import_closure(pkg: Path, seeds: list[str]) -> list[str]:
    """Every ``quant/*.py`` file reachable from ``seeds`` through imports within ``egxlab.quant`` (the seeds included),
    in a deterministic order: the seeds first as given, then the rest sorted by name."""
    seen: set[str] = set()
    todo = [f for f in seeds if f.startswith("quant/")]
    while todo:
        rel = todo.pop()
        if rel in seen:
            continue
        seen.add(rel)
        todo += _quant_imports(pkg, rel)
    return [f for f in seeds if f in seen] + sorted(seen - set(seeds))


def implementation(engine: str) -> dict[str, Any]:
    """Source sha256 of the engine, the quant core, every module its results depend on and EVERY quant module they
    import, directly or transitively (T-043), and the versions of the numerical libraries. A change in any of them gives
    a new experiment id (never a stale stored result).

    Files that were already listed keep their position, so an engine whose import closure adds nothing keeps the digest
    it had; the modules the closure adds are appended sorted by name."""
    pkg = Path(__file__).resolve().parents[1]
    files = [f"quant/{f}" for f in ("panel.py", "costs.py", "experiments.py", "workbench.py", f"{engine}.py")]
    files += [f for f in SHARED_DEPS + ENGINE_DEPS.get(engine, ()) if f not in files]
    files = files + [f for f in quant_import_closure(pkg, files) if f not in files]
    h = hashlib.sha256()
    for f in files:
        p = pkg / f
        if p.exists():
            h.update(f.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n"))
    out: dict[str, Any] = {"source_sha256": h.hexdigest(), "files": files}
    for lib in ("numpy", "pandas", "scipy", "statsmodels", "arch", "PyPortfolioOpt", "cvxpy", "QuantLib", "scikit-learn",
                "lightgbm", "gs-quant"):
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


def validate_external_split_evidence(ev: Any) -> dict[str, set[str]]:
    """Validate pinned ``external_split_evidence`` payloads and return normalized ``{KEY: {YYYY-MM-DD, ...}}``."""
    if not isinstance(ev, dict) or not isinstance(ev.get("split_dates"), dict):
        raise ValueError("external_split_evidence must be a dict with a split_dates mapping")
    extra_ev_keys = sorted(set(ev) - {"source", "sha256", "fetched_at_utc", "split_dates"})
    if extra_ev_keys:
        raise ValueError(f"unknown external_split_evidence field(s): {extra_ev_keys}")
    for meta_key in ("source", "sha256", "fetched_at_utc"):
        mv = ev.get(meta_key)
        if mv is not None and (not isinstance(mv, str) or len(mv) > 128):
            raise ValueError(f"external_split_evidence.{meta_key} must be null or a string (at most 128 chars)")
    raw_sd_map = ev["split_dates"]
    if len(raw_sd_map) > 100:
        raise ValueError("external_split_evidence.split_dates supports at most 100 security keys")
    out: dict[str, set[str]] = {}
    for k, vs in raw_sd_map.items():
        if not isinstance(k, str) or not k.strip() or len(k) > 32:
            raise ValueError("external_split_evidence.split_dates keys must be non-empty strings (at most 32 chars)")
        if not isinstance(vs, list) or len(vs) > 100 or not all(isinstance(d, str) for d in vs):
            raise ValueError("external_split_evidence.split_dates values must be lists of at most 100 date strings")
        parsed_dates: set[str] = set()
        for d in vs:
            ds = d.strip()
            if len(ds) != 10:
                raise ValueError(f"invalid ISO date in external_split_evidence.split_dates: {d!r}")
            try:
                if date.fromisoformat(ds).isoformat() != ds:
                    raise ValueError(f"invalid ISO date in external_split_evidence.split_dates: {d!r}")
            except ValueError as exc:
                raise ValueError(f"invalid ISO date in external_split_evidence.split_dates: {d!r}") from exc
            parsed_dates.add(ds)
        out.setdefault(k.strip().upper(), set()).update(parsed_dates)
    return out


def build_panel(spec: dict[str, Any], *, demo_store: Any = None, staging_store: Any = None,
                now: datetime | None = None, enrichment_home: Path | None = None) -> P.ResearchPanel | None:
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
        sizes = {}
        for field_name, default in (("n_assets", 8), ("n_sessions", 500)):
            raw = kw.get(field_name, default)
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"{field_name} must be a whole number")
            try:
                ok = math.isfinite(float(raw)) and float(raw) == int(raw)
            except OverflowError:
                ok = False
            if not ok:
                raise ValueError(f"{field_name} must be a finite whole number (got {raw!r})")
            sizes[field_name] = int(raw)
        if not 1 <= sizes["n_assets"] <= 60 or not 3 <= sizes["n_sessions"] <= 5000:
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
        ev = spec.get("external_split_evidence")
        extra_split_dates: dict[str, set[str]] | None = None
        extra_split_evidence: dict[str, Any] | None = None
        if ev is not None:
            extra_split_dates = validate_external_split_evidence(ev)
            extra_split_evidence = ev
        elif enrichment_home is not None:
            from egxlab.staging.corporate_actions import load_eodhd_split_evidence
            extra_split_dates, extra_split_evidence = load_eodhd_split_evidence(enrichment_home)
        return P.staged_panel(
            staging_store, isins, now=now or utcnow(), series_ids=pins,
            extra_split_dates=extra_split_dates, extra_split_evidence=extra_split_evidence,
        )
    raise ValueError(f"unknown panel kind {kind!r}")


def replay_panel_spec(record: Any) -> dict[str, Any]:
    """The panel spec that re-runs a saved staged experiment on exactly the series it recorded (its actual inputs).

    The series and any recorded external split evidence are pinned, while store-level masks and issues are rebuilt from
    the store as it is NOW. The replay reproduces the same digest and experiment id only on an unchanged store; a later
    capture of the ISIN (for example one reporting a split) can add a mask and so yields a different, visibly recorded
    digest and experiment id, never a silent identical one."""
    prov = (getattr(record, "panel", None) or {}).get("provenance") or {}
    if prov.get("selection_policy") != P.STAGED_SELECTION:
        raise ValueError("only an experiment on a staged panel recorded under staged-selection/1 can be replayed")
    out: dict[str, Any] = {"kind": "staged", "isins": list(record.panel["securities"]),
                           "series_ids": dict(prov["series_ids"])}
    if isinstance(prov.get("external_split_evidence"), dict):
        out["external_split_evidence"] = copy.deepcopy(prov["external_split_evidence"])
    return out


def run_experiment(qhome: QuantHome, engine: str, *, panel_spec: dict[str, Any], params: dict[str, Any],
                   seed: int | None = None, costs: dict[str, Any] | None = None, demo_store: Any = None,
                   staging_store: Any = None, now: datetime | None = None,
                   code_revision: str = "unknown", upstream: dict[str, Any] | None = None,
                   upstream_provenance: dict[str, Any] | None = None,
                   store: Any = None, enrichment_home: Path | None = None) -> tuple[QuantExperiment, bool]:
    """Run ``engine`` once and save the outcome (SUCCEEDED, REFUSED or FAILED). Same inputs -> the stored record.

    ``upstream`` carries the outputs of earlier methods in a study, keyed by the port names the engine declares in
    ``requires``. It is part of the experiment's identity: an engine fed a different covariance is a different
    experiment, never a silently reused one. ``upstream_provenance`` carries, per port, who produced it and on which
    panel and rows (T-006); it is passed to the engine as ``context["upstream_provenance"]`` so the consumer can check
    the information timing, and it is part of the identity too (a different producer is a different experiment)."""
    load_engines()
    if engine not in ENGINES:
        raise ValueError(f"unknown engine {engine!r}" + (unavailable_note(engine) or " (not a declared engine module)"))
    spec, fn = ENGINES[engine]
    kind = panel_spec.get("kind", "none")
    if kind not in spec.panel_kinds:
        raise ValueError(f"{engine} accepts panels {list(spec.panel_kinds)}, not {kind!r}")
    p = validate_params(spec, params)
    seed = check_seed(seed)
    up = dict(upstream or {})
    missing = [r for r in spec.requires if r not in up]
    if missing:
        raise ValueError(f"{engine} needs upstream output(s) {missing}; nothing was supplied")
    extra = [k for k in up if k not in spec.requires and k not in spec.optional_requires]
    if extra:
        raise ValueError(f"{engine} does not accept upstream output(s) {extra}")
    cost = None
    exec_scenario = None
    if spec.uses_costs:
        from egxlab.execution import fees as F
        from egxlab.execution import scenarios as ES

        active_store = F.pin_home_profiles(ES.pin_home_execution_profiles(store or demo_store or staging_store))
        raw_costs = dict(costs or {})
        exec_pid = raw_costs.pop("execution_profile", None)
        if exec_pid is not None:
            ep = ES.get_execution_profile(str(exec_pid), store=active_store)
            base_cost = ep.to_cost_assumptions(store=active_store)
            merged = {
                "fee_profile": base_cost.fee_profile,
                "spread_bps": base_cost.spread_bps,
                "slippage_bps": base_cost.slippage_bps,
                "impact_bps_at_full_volume": base_cost.impact_bps_at_full_volume,
                "linear_impact_bps": base_cost.linear_impact_bps,
                "cash_reserve_pct": base_cost.cash_reserve_pct,
                "min_trade_egp": base_cost.min_trade_egp,
                "settlement_days": base_cost.settlement_days,
                "effective_from": base_cost.effective_from,
                "excluded": base_cost.excluded,
                **{
                    k: (float(v) if k not in ("fee_profile", "settlement_days", "effective_from", "excluded") and isinstance(v, int) and not isinstance(v, bool) else v)
                    for k, v in raw_costs.items()
                },
            }
            cost = CostAssumptions.from_params(merged, store=active_store)
            overrides = {
                k: raw_costs[k]
                for k in raw_costs
                if k in CostAssumptions.__dataclass_fields__ and getattr(cost, k) != getattr(base_cost, k)
            }
            exec_scenario = {"identity": ep.identity(), **ep.describe(), **({"overrides": overrides} if overrides else {})}
        else:
            cost = CostAssumptions.from_params(raw_costs, store=active_store)
    impl = implementation(engine)
    version = f"{spec.version}+{impl['source_sha256'][:12]}"
    prov = dict(upstream_provenance or {})
    stray = [k for k in prov if k not in up]
    if stray:
        raise ValueError(f"{engine}: provenance given for port(s) {stray} that carry no upstream output")
    up_digest = {k: _upstream_digest(v) for k, v in sorted(up.items())}
    # an engine with no upstream output hashes exactly as it did before composition existed, so every
    # experiment saved earlier keeps its id
    up_ident = {"upstream": up_digest, **({"upstream_provenance": prov} if prov else {})}
    ident = {**p, **up_ident} if up_digest else dict(p)
    cost_desc = cost.describe() if cost else None
    if cost_desc is not None and exec_scenario is not None:
        cost_desc = {**cost_desc, "execution_scenario": exec_scenario}
    base = dict(engine=engine, engine_version=version, seed=seed, code_revision=code_revision,
                capability=dict(spec.capability), costs=cost_desc)
    try:
        panel = build_panel(panel_spec, demo_store=demo_store, staging_store=staging_store, now=now,
                            enrichment_home=enrichment_home)
    except P.PanelRefused as e:
        prm = {"panel_spec": panel_spec, **p}
        eid = experiment_id(engine, version, None, ({**prm, **up_ident} if up_digest else prm), seed,
                            base["costs"])
        rec = new_record(experiment_id=eid, origin=str(kind).upper(), label="REFUSED", status="REFUSED", params=prm,
                         error=f"{e}" + (f" {e.reasons}" if e.reasons else ""), limitations=list(spec.limitations), **base)
        return qhome.save(rec, {"implementation": impl})
    if panel is not None and len(panel.securities) < spec.min_assets:
        raise ValueError(f"{engine} needs at least {spec.min_assets} securities")
    origin = panel.origin if panel is not None else "HYPOTHETICAL_INPUTS"
    label = panel.label if panel is not None else ("HYPOTHETICAL INPUTS: user-stated parameters, not market quotes, "
                                                   "listed instruments or executable prices")
    eid = experiment_id(engine, version, panel.digest() if panel is not None else None, ident, seed, base["costs"])
    common = dict(experiment_id=eid, origin=origin, label=label, params=p,
                  panel=panel.describe() if panel is not None else None, **base)
    old = qhome.get(eid)
    if old is not None:
        return old, False
    try:
        ctx = {"qhome": qhome, "demo_store": demo_store, "upstream": up, "upstream_provenance": prov}
        res = fn(panel, p, seed, cost, ctx) if spec.needs_context else fn(panel, p, seed, cost)
        rec = new_record(status="SUCCEEDED", summary=res.summary, limitations=list(spec.limitations) + res.limitations,
                         **common)
        return qhome.save(rec, {**res.artifacts, "implementation": impl})
    except (CostRefused, P.PanelRefused, MethodRefused) as e:
        rec = new_record(status="REFUSED", error=str(e), limitations=list(spec.limitations), **common)
    except Exception as e:  # noqa: BLE001 - every attempt is recorded with its reason
        tb = "".join(traceback.format_exception(e)[-3:])[-1500:]
        # a failure is stored under its own attempt id, so the next identical run retries instead of returning it
        n_failed = sum(1 for r in qhome.list() if r.experiment_id.startswith(eid + ".failed"))
        rec = new_record(status="FAILED", error=f"{type(e).__name__}: {e}\n{tb}", limitations=list(spec.limitations),
                         **{**common, "experiment_id": f"{eid}.failed{n_failed + 1}"})
    return qhome.save(rec, {"implementation": impl})


def _upstream_digest(value: Any) -> str:
    """A stable identity for an upstream output, so a study that fed a different covariance is a different experiment."""
    import pandas as pd
    from egxlab.contracts import content_hash

    if isinstance(value, pd.DataFrame):
        return content_hash({"frame": [[str(i)] + [format(float(v), ".12g") if isinstance(v, (int, float)) else str(v)
                                                   for v in row] for i, row in zip(value.index, value.to_numpy())],
                             "columns": [str(c) for c in value.columns]})
    return content_hash(value)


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


__all__ = ["ParamSpec", "EngineSpec", "EngineResult", "MethodRefused", "register", "load_engines", "validate_params",
           "build_panel", "run_experiment", "compare", "implementation", "ENGINES", "ENGINE_LOAD_ERRORS",
           "unavailable_engines", "CAPABILITY_COLUMNS", "EVIDENCE_STATES"]
