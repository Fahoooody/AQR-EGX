"""Presets, multi-method studies and the joint analysis (DR-014).

The workbench runs ONE method per experiment. A *study* runs several methods on the same data and adds a joint
report; a *preset* is the saved, named definition of such a study (panel, members, parameters, seeds, costs) that
can be reopened and re-run. Both live in the same register as the experiments they produce — one home, one writer
lock, one append-only ``docs`` table — so nothing here is a second experiment framework.

Composition, not averaging
--------------------------
A member may consume an earlier member's output through a **declared port**. An engine names the artifacts it
publishes in ``EngineSpec.produces`` and the ports it needs in ``EngineSpec.requires``; a port name is an artifact
name. When member B requires port ``p`` and member A produces it, A runs first and B receives ``p`` as
``context["upstream"]["p"]``. The upstream value is part of B's experiment id, so feeding B a different covariance
produces a different, separately recorded experiment.

Every upstream value travels with its **provenance** (``upstream_provenance``): the producer's experiment id, engine,
version, panel digest and estimation window. The consumer, which alone knows its own training window, must refuse an
upstream value that was not estimated on the same panel inside that window (T-006): a producer fitted on a longer
window than its consumer's would hand the consumer's test rows to its "training" statistics.

The joint report never averages unrelated outputs and never emits a universal score. It records which methods ran,
which refused and why, what data and assumptions they shared, which declared dependencies were satisfied, where
*comparable* metrics agree or disagree in sign, which members are correlated evidence rather than independent
confirmation, and therefore what the study does and does not support.

What "comparable" means
-----------------------
``EngineSpec.comparable`` lists summary keys whose meaning and units are identical across engines. Only the
intersection across members is compared. Sign agreement is classified only for the keys in ``DIRECTIONAL`` — a
performance measure where the sign carries the claim. Every other shared key is shown side by side as values, with
no agreement verdict attached, because two methods reporting a tail index do not "confirm" each other by having the
same sign.

Evidence is not a ladder to be climbed by implication: a study that ran only on synthetic data records
``SYNTHETIC_ONLY`` for its members, and nothing in this module can raise that to market or investment validation.
"""
from __future__ import annotations

import json
import math
from datetime import datetime
from typing import Any

import pandas as pd
from pydantic import Field

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.quant import workbench as W
from egxlab.quant.experiments import QuantHome

PRESET_VERSION = "quant-preset/1"
STUDY_VERSION = "quant-study/1"
JOINT_VERSION = "joint-analysis/2"   # /2 (T-043): evidence units, exact zero has no sign, non-finite values not compared
MAX_MEMBERS = 12

# summary keys whose SIGN carries the claim. A shared key outside this set is reported as values only: two methods
# reporting the same kind of number do not confirm each other merely by having the same sign.
DIRECTIONAL = ("oos_total_return", "oos_mean_return", "oos_sharpe_ann", "excess_return_ann",
               "objective_improvement_vs_twap", "mean_pnl", "risky_expected_return_ann",
               "total_expected_return_ann")


class QuantPreset(C.Record):
    """A saved selection: data, methods, parameters and seeds. Data, not code — nothing executable is stored."""
    preset_id: str
    version: str = PRESET_VERSION
    name: str
    description: str = ""
    panel: dict[str, Any]
    members: list[dict[str, Any]]
    feeds: list[dict[str, Any]] = Field(default_factory=list)
    costs: dict[str, Any] | None = None
    seed: int | None = None
    created_at_utc: str
    code_revision: str = "unknown"


class QuantStudy(C.Record):
    """The record of actually running a preset: one experiment id per member plus the joint report."""
    study_id: str
    version: str = STUDY_VERSION
    preset_id: str | None = None
    name: str
    panel: dict[str, Any] | None = None
    members: list[dict[str, Any]] = Field(default_factory=list)
    joint: dict[str, Any] = Field(default_factory=dict)
    created_at_utc: str
    code_revision: str = "unknown"


# ------------------------------------------------------------------------------------------------ validation
def _engines() -> dict[str, tuple[W.EngineSpec, Any]]:
    return W.load_engines()


def validate_member(m: dict[str, Any], engines: dict[str, tuple[W.EngineSpec, Any]], index: int) -> dict[str, Any]:
    """One member, with its parameters validated against the engine's own spec (unknown keys refused)."""
    if not isinstance(m, dict):
        raise ValueError(f"member {index} must be an object")
    unknown = sorted(set(m) - {"engine", "params", "seed", "label"})
    if unknown:
        raise ValueError(f"member {index}: unknown field(s) {unknown}")
    engine = m.get("engine")
    if engine not in engines:
        raise ValueError(f"member {index}: unknown engine {engine!r}" + W.unavailable_note(str(engine), short=True))
    spec, _ = engines[engine]
    params = W.validate_params(spec, m.get("params") or {})
    seed = W.check_seed(m.get("seed"), f"member {index} seed")
    label = str(m.get("label") or spec.title)[:200]
    return {"index": index, "engine": engine, "params": params, "seed": seed, "label": label}


def validate_panel_spec(panel: dict[str, Any], *, demo_store: Any = None, staging_store: Any = None) -> dict[str, Any]:
    """A panel spec that ``build_panel`` will accept. Synthetic and 'none' are built here (cheap, pure); demo and
    staged are structurally checked now and re-validated against the store when the study actually runs."""
    if not isinstance(panel, dict):
        raise ValueError("panel must be an object")
    kind = panel.get("kind", "none")
    if kind not in W.PANEL_KINDS:
        raise ValueError(f"unknown panel kind {kind!r}")
    if kind in ("synthetic", "none"):
        W.build_panel(panel)                      # the workbench's own validation, not a second copy of the rules
        return dict(panel)
    if kind == "demo" and demo_store is None:
        raise ValueError("a demo panel needs a demo home")
    if kind == "staged":
        isins = panel.get("isins") or []
        if not isinstance(isins, list) or not isins or len(isins) > 50:
            raise ValueError("a staged panel needs 1-50 ISINs")
        isins_str = [str(x) for x in isins]
        pins = panel.get("series_ids")
        if pins is not None and (not isinstance(pins, dict) or len(pins) > 50 or set(pins) - set(isins_str) or
                                 not all(isinstance(v, str) for v in pins.values())):
            raise ValueError("series_ids must map requested ISINs (at most 50) to series id strings")
        ev = panel.get("external_split_evidence")
        if ev is not None:
            W.validate_external_split_evidence(ev)
    return dict(panel)


def resolve_feeds(feeds: list[dict[str, Any]], members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Explicit ``feeds`` plus every edge implied by one member's ``produces`` meeting another's ``requires``.

    An edge is ``{"from": member index, "to": member index, "port": name}``. ``from``/``to`` may be a member index
    or an engine name (the first member using that engine). Duplicates are collapsed. A cycle is refused."""
    engines = _engines()
    by_engine: dict[str, list[int]] = {}
    for m in members:
        by_engine.setdefault(m["engine"], []).append(m["index"])

    def ref(v: Any, what: str) -> int:
        if isinstance(v, bool) or not isinstance(v, (int, str)):
            raise ValueError(f"{what} must be a member index or an engine name")
        if isinstance(v, int):
            if not 0 <= v < len(members):
                raise ValueError(f"{what}: no member {v}")
            return v
        if v not in by_engine:
            raise ValueError(f"{what}: no member uses engine {v!r}")
        return by_engine[v][0]

    edges: dict[tuple[int, int, str], dict[str, Any]] = {}
    for f in feeds:
        # a stored preset carries the resolved edges, which also say whether the edge was declared or inferred
        if not isinstance(f, dict) or set(f) - {"declared"} != {"from", "to", "port"}:
            raise ValueError("each feed must be exactly {from, to, port}")
        if "declared" in f and not isinstance(f["declared"], bool):
            raise ValueError("feed.declared must be true or false")
        a, b, port = ref(f["from"], "feed.from"), ref(f["to"], "feed.to"), str(f["port"])
        if a == b:
            raise ValueError(f"feed {port}: a member cannot feed itself")
        if port not in engines[members[a]["engine"]][0].produces:
            raise ValueError(f"feed {port}: {members[a]['engine']} does not produce it "
                             f"(produces {list(engines[members[a]['engine']][0].produces)})")
        wants = engines[members[b]["engine"]][0].requires + engines[members[b]["engine"]][0].optional_requires
        if port not in wants:
            raise ValueError(f"feed {port}: {members[b]['engine']} does not accept it "
                             f"(requires {list(engines[members[b]['engine']][0].requires)}, "
                             f"optional {list(engines[members[b]['engine']][0].optional_requires)})")
        edges[(a, b, port)] = {"from": a, "to": b, "port": port, "declared": bool(f.get("declared", True))}
    # an optional port is wired automatically when some other member produces it: that is what "optional" means
    for b in members:
        spec_b = engines[b["engine"]][0]
        for port in spec_b.requires + spec_b.optional_requires:
            if any(e["to"] == b["index"] and e["port"] == port for e in edges.values()):
                continue
            for a in members:
                if a["index"] != b["index"] and port in engines[a["engine"]][0].produces:
                    edges[(a["index"], b["index"], port)] = {"from": a["index"], "to": b["index"], "port": port,
                                                             "declared": False}
                    break
    out = list(edges.values())
    _topological_order(members, out)
    return out


def _topological_order(members: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[int]:
    """Member indices, dependencies first. Ties keep the preset's order so a study is reproducible."""
    n = len(members)
    indeg = {i: 0 for i in range(n)}
    out: dict[int, list[int]] = {i: [] for i in range(n)}
    for e in edges:
        out[e["from"]].append(e["to"])
        indeg[e["to"]] += 1
    ready = sorted([i for i in range(n) if indeg[i] == 0])
    order: list[int] = []
    while ready:
        i = ready.pop(0)
        order.append(i)
        for j in out[i]:
            indeg[j] -= 1
            if indeg[j] == 0:
                ready.append(j)
        ready.sort()
    if len(order) != n:
        raise ValueError("the declared feeds form a cycle: a study's methods cannot depend on each other in a loop")
    return order


# ------------------------------------------------------------------------------------------------ presets
def preset_id(name: str, panel: dict[str, Any], members: list[dict[str, Any]], feeds: list[dict[str, Any]],
              costs: dict[str, Any] | None, seed: int | None) -> str:
    return "qp_" + content_hash([PRESET_VERSION, name, panel, members, feeds, costs, seed])[:24]


def save_preset(qhome: QuantHome, *, name: str, panel: dict[str, Any], members: list[dict[str, Any]],
                description: str = "", feeds: list[dict[str, Any]] | None = None,
                costs: dict[str, Any] | None = None, seed: int | None = None,
                demo_store: Any = None, code_revision: str = "unknown") -> tuple[QuantPreset, bool]:
    """Validate and store a preset. Saving the same selection twice is a no-op that returns the stored record."""
    name = (name or "").strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("a preset needs a name of 1-120 characters")
    if not isinstance(members, list) or not 1 <= len(members) <= MAX_MEMBERS:
        raise ValueError(f"a preset needs 1 to {MAX_MEMBERS} methods")
    engines = _engines()
    ms = [validate_member(m, engines, i) for i, m in enumerate(members)]
    ps = validate_panel_spec(panel, demo_store=demo_store)
    fs = resolve_feeds(list(feeds or []), ms)
    sd = W.check_seed(seed)
    cst = dict(costs or {}) or None
    pid = preset_id(name, ps, [{"engine": m["engine"], "params": m["params"], "seed": m["seed"], "label": m["label"]}
                               for m in ms], fs, cst, sd)
    rec = QuantPreset(preset_id=pid, name=name, description=str(description)[:2000], panel=ps,
                      members=[{"engine": m["engine"], "params": m["params"], "seed": m["seed"], "label": m["label"]}
                               for m in ms], feeds=fs, costs=cst, seed=sd, created_at_utc=utcnow().isoformat(),
                      code_revision=code_revision)
    stored, new = qhome.put(rec, "preset_id")
    return stored, new


def list_presets(qhome: QuantHome) -> list[QuantPreset]:
    return qhome.list_kind(QuantPreset)


# ------------------------------------------------------------------------------------------------ the run
def study_id(preset: QuantPreset, member_ids: list[str | None]) -> str:
    """Content hash of the preset, the members' experiment ids AND the joint-analysis version: a change in how the
    joint report is computed is a different analysis, so it gets a different study id rather than silently rewriting
    what an earlier study concluded."""
    return "qs_" + content_hash([STUDY_VERSION, JOINT_VERSION, preset.preset_id, member_ids])[:24]


def run_study(qhome: QuantHome, preset: QuantPreset, *, demo_store: Any = None, staging_store: Any = None,
              now: datetime | None = None, code_revision: str = "unknown",
              store: Any = None, enrichment_home: Path | None = None) -> tuple[QuantStudy, bool]:
    """Run every member of ``preset`` through the ordinary workbench path and record the study with its joint report.

    Each member is saved as its own experiment, so every one of them stays individually reproducible, inspectable
    and comparable. A member that refuses or fails does not stop the study: its state and reason are recorded and the
    joint report says which question is therefore unanswered."""
    engines = _engines()
    ms = [validate_member(m, engines, i) for i, m in enumerate(preset.members)]
    edges = resolve_feeds(list(preset.feeds), ms)
    order = _topological_order(ms, edges)
    by_index = {m["index"]: m for m in ms}
    produced: dict[str, Any] = {}                 # port -> the artifact a downstream member will receive
    provenance: dict[str, dict[str, Any]] = {}    # port -> who produced it, on which panel and which rows
    records: dict[int, dict[str, Any]] = {}
    for i in order:
        m = by_index[i]
        spec, _ = engines[m["engine"]]
        need = {p: produced[p] for p in (spec.requires + spec.optional_requires) if p in produced}
        upstream_missing = [p for p in spec.requires if p not in need]
        if upstream_missing:
            records[i] = {"engine": m["engine"], "label": m["label"], "params": m["params"], "seed": m["seed"],
                          "status": "NOT_RUN", "experiment_id": None,
                          "error": f"upstream output(s) {upstream_missing} were not produced by any earlier member"}
            continue
        try:
            rec, new = W.run_experiment(qhome, m["engine"], panel_spec=preset.panel, params=m["params"],
                                        seed=m["seed"] if m["seed"] is not None else preset.seed,
                                        costs=preset.costs, demo_store=demo_store, staging_store=staging_store,
                                        now=now, code_revision=code_revision, upstream=need,
                                        upstream_provenance={p: provenance[p] for p in need}, store=store,
                                        enrichment_home=enrichment_home)
        except (ValueError, TypeError, OverflowError) as e:
            records[i] = {"engine": m["engine"], "label": m["label"], "params": m["params"], "seed": m["seed"],
                          "status": "REFUSED", "experiment_id": None, "error": f"{e}"}
            continue
        records[i] = {"engine": m["engine"], "label": m["label"], "params": m["params"], "seed": m["seed"],
                      "status": rec.status, "experiment_id": rec.experiment_id, "error": rec.error, "new": new,
                      "engine_version": rec.engine_version, "summary": dict(rec.summary),
                      "panel_digest": (rec.panel or {}).get("digest"), "origin": rec.origin}
        if rec.status == "SUCCEEDED":
            for port in spec.produces:
                if port in rec.artifacts:
                    try:
                        produced[port] = _read_artifact(qhome, rec, port)
                        provenance[port] = upstream_provenance(rec, produced[port])
                    except (KeyError, ValueError, OSError):
                        pass                          # a missing port is reported, never silently faked
    member_ids = [records[i].get("experiment_id") for i in range(len(ms))]
    sid = study_id(preset, member_ids)
    old = qhome.get_kind(QuantStudy, sid)
    if old is not None:
        return old, False
    joint = joint_report([records[i] for i in range(len(ms))], ms, engines, edges, preset)
    study = QuantStudy(study_id=sid, preset_id=preset.preset_id, name=preset.name,
                       panel=_panel_from(records), members=[records[i] for i in range(len(ms))], joint=joint,
                       created_at_utc=utcnow().isoformat(), code_revision=code_revision)
    stored, new = qhome.put(study, "study_id")
    return stored, new


def upstream_provenance(rec: Any, value: Any) -> dict[str, Any]:
    """What a consumer needs to place a producer's output in time: who made it, on which panel, from which rows. The
    window comes from the producer's own summary (``None`` if the producer does not state one). ``artifact_digest`` binds
    the record to the exact value handed to the consumer (the workbench's own upstream digest)."""
    s = rec.summary
    return {"experiment_id": rec.experiment_id, "engine": rec.engine, "engine_version": rec.engine_version,
            "panel_digest": (rec.panel or {}).get("digest"),
            "estimation_first_session": s.get("estimation_first_session"),
            "estimation_last_session": s.get("estimation_last_session"), "n_rows": s.get("n_train_rows"),
            "artifact_digest": W._upstream_digest(value)}


def _read_artifact(qhome: QuantHome, rec: Any, name: str) -> Any:
    meta = rec.artifacts[name]
    return qhome.table(rec.experiment_id, name) if meta["kind"] == "table" else \
        json.loads(qhome.artifact(rec.experiment_id, name)[0])


def _panel_from(records: dict[int, dict[str, Any]]) -> dict[str, Any] | None:
    for i in sorted(records):
        if records[i].get("panel_digest"):
            return {"digest": records[i]["panel_digest"], "origin": records[i].get("origin")}
    return None


# ------------------------------------------------------------------------------------------------ joint report
def _finite_value(record: dict[str, Any], key: str) -> float | None:
    """A member's number for ``key``, or None when it is absent, not a number, or not finite. NaN is a missing
    number, never a zero: it has no sign and must not enter an agreement count."""
    v = (record.get("summary") or {}).get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def _classify(values: list[float], directional: bool) -> tuple[str, str]:
    """The verdict for one comparable metric, and why. Never a score.

    An exact zero has no sign (T-043, director ruling c): it is neither agreement nor disagreement, is not counted,
    and a metric whose only signed value is one member's cannot be called consistent."""
    if not values:
        return "NO_VALUE", "no member reported this metric"
    if not directional:
        return "VALUES_ONLY", ("reported side by side; the sign of this metric carries no claim, so no agreement "
                               "verdict is attached")
    pos = [v for v in values if v > 0]
    neg = [v for v in values if v < 0]
    zeros = len(values) - len(pos) - len(neg)
    if pos and neg:
        return "DISAGREE_SIGN", "the methods reporting it disagree in sign"
    if not pos and not neg:
        return "NO_SIGNAL", "every method reporting it is exactly zero"
    if len(pos) + len(neg) == 1:
        return "NO_SIGN_COMPARISON", ("only one method reports a non-zero value; an exact zero has no sign, so no "
                                      "agreement and no disagreement can be asserted")
    why = "the methods reporting it agree in sign"
    if zeros:
        why += f"; {zeros} exactly-zero value(s) have no sign and are not counted"
    return "AGREE_SIGN", why


def _evidence_units(records: list[dict[str, Any]], engines: dict[str, tuple[W.EngineSpec, Any]],
                    edges: list[dict[str, Any]]) -> tuple[dict[int, int], dict[int, list[str]], dict[int, set[str]]]:
    """Group the members that ran into evidence units (T-043, director ruling a).

    Two members belong to one unit when one consumes the other's output through a port (transitively), when they are
    runs of the same engine on the same panel, or when they belong to one method family. A unit is ONE line of
    evidence however many members it has. Returns (member -> unit id, unit id -> reasons, unit id -> cause kinds)."""
    # Rule (director ruling a', T-043): the links are UNIONED transitively, so P (family fa) feeding C (fb), with D (fb)
    # sharing only C's family, put P, C and D in ONE unit although D is related to P only through C. This is
    # deliberately conservative: it can only merge units (under-count independent evidence), never overclaim.
    ran = [i for i, r in enumerate(records) if r.get("status") == "SUCCEEDED"]
    parent = {i: i for i in ran}

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    links: list[tuple[int, int, str, str]] = []
    for e in edges:
        if e["from"] in parent and e["to"] in parent:
            a, b = records[e["from"]], records[e["to"]]
            links.append((e["from"], e["to"], "output dependency",
                          f"{b['engine']} consumes {a['engine']}'s {e['port']} output: the two results share their "
                          f"inputs and cannot be counted as separate evidence"))
    same_run: dict[tuple[str, Any], list[int]] = {}
    fam: dict[str, list[int]] = {}
    for i in ran:
        same_run.setdefault((records[i]["engine"], records[i].get("panel_digest")), []).append(i)
        fam.setdefault(engines[records[i]["engine"]][0].family, []).append(i)
    for (eng, _), ms in sorted(same_run.items(), key=lambda kv: kv[1]):
        for a, b in zip(ms, ms[1:]):
            links.append((a, b, "repeated runs of one engine",
                          f"repeated runs of {eng} on the same panel are one line of evidence, not separate methods"))
    for k, ms in sorted(fam.items(), key=lambda kv: kv[1]):
        for a, b in zip(ms, ms[1:]):
            links.append((a, b, "same method family",
                          f"same method family ({k}): their results are not independent confirmations of each other"))
    for a, b, _, _ in links:
        parent[find(a)] = find(b)
    unit = {i: find(i) for i in ran}
    reasons: dict[int, list[str]] = {}
    kinds: dict[int, set[str]] = {}
    for a, _, kind, why in links:
        u = unit[a]
        if why not in reasons.setdefault(u, []):
            reasons[u].append(why)
        kinds.setdefault(u, set()).add(kind)
    return unit, reasons, kinds


def joint_report(records: list[dict[str, Any]], members: list[dict[str, Any]],
                 engines: dict[str, tuple[W.EngineSpec, Any]], edges: list[dict[str, Any]],
                 preset: QuantPreset) -> dict[str, Any]:
    """The joint analysis: what ran, what did not, what was shared, what feeds what, where the numbers agree, and
    which of those numbers are correlated evidence rather than independent confirmation."""
    ran = [r for r in records if r.get("status") == "SUCCEEDED"]
    not_run = [r for r in records if r.get("status") != "SUCCEEDED"]
    digests = sorted({r["panel_digest"] for r in records if r.get("panel_digest")})
    origins = sorted({r.get("origin") for r in records if r.get("origin")})

    methods_run = [{"member": i, "engine": r["engine"], "label": r["label"],
                    "title": engines[r["engine"]][0].title, "family": engines[r["engine"]][0].family,
                    "purpose": engines[r["engine"]][0].purpose, "evidence": engines[r["engine"]][0].evidence,
                    "engine_version": r.get("engine_version"), "experiment_id": r.get("experiment_id"),
                    "summary": {k: v for k, v in (r.get("summary") or {}).items()
                                if isinstance(v, (int, float, bool, str)) or v is None}}
                   for i, r in enumerate(records) if r.get("status") == "SUCCEEDED"]
    methods_not_run = [{"member": i, "engine": r["engine"], "label": r["label"], "status": r["status"],
                        "reason": (r.get("error") or "")[:600] or None,
                        "purpose": engines[r["engine"]][0].purpose, "experiment_id": r.get("experiment_id")}
                       for i, r in enumerate(records) if r.get("status") != "SUCCEEDED"]

    # comparable metrics: a metric is compared when at least TWO members declare it comparable. The comparison is
    # over those members only — a method that does not declare a metric is never pulled into its comparison just
    # because its summary happens to carry a key with that name.
    declarers: dict[str, set[str]] = {}
    for r in ran:
        for k in engines[r["engine"]][0].comparable:
            declarers.setdefault(k, set()).add(r["engine"])
    shared_keys = sorted(k for k, v in declarers.items() if len(v) >= 2)
    unit_of, unit_reasons, unit_kinds = _evidence_units(records, engines, edges)
    comparisons = []
    compared_members: dict[str, list[int]] = {}          # metric -> member index of each entry of its "values"
    non_finite: list[str] = []
    for key in shared_keys:
        idx = [i for i, r in enumerate(records) if r.get("status") == "SUCCEEDED" and r["engine"] in declarers[key]]
        for i in idx:
            raw = (records[i].get("summary") or {}).get(key)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool) and _finite_value(records[i], key) is None:
                non_finite.append(f"{records[i]['engine']} reported a non-finite value for {key}: it is not compared "
                                  f"(a missing number is not a zero and has no sign).")
        idx = [i for i in idx if _finite_value(records[i], key) is not None]
        vals = [(records[i]["engine"], records[i].get("experiment_id"), _finite_value(records[i], key)) for i in idx]
        if len(vals) < 2:
            continue
        numbers = [float(v) for _, _, v in vals]
        lo, hi = min(numbers), max(numbers)
        span = hi - lo
        denom = max(abs(lo), abs(hi), 1e-12)
        verdict, why = _classify(numbers, key in DIRECTIONAL)
        fams = {engines[e][0].family for e, _, _ in vals}
        if len(fams) > 1:
            why += ("; these are different methods' own measurements on the same data, not two estimates of one "
                    "quantity")
        compared_members[key] = idx
        comparisons.append({"metric": key, "directional": key in DIRECTIONAL,
                            "values": [{"engine": e, "experiment_id": x, "value": v} for e, x, v in vals],
                            "min": lo, "max": hi, "spread": span, "relative_spread": span / denom,
                            "families": sorted(fams), "alternatives": len(fams) == 1,
                            "verdict": verdict, "note": why})

    # evidence units: members joined by a port (transitively), repeated runs of one engine on one panel, or one
    # family are ONE line of evidence. correlated_evidence lists each such group once, with every reason.
    groups: dict[int, list[int]] = {}
    for i, u in unit_of.items():
        groups.setdefault(u, []).append(i)
    evidence_units = [{"members": sorted(ms), "engines": sorted({records[i]["engine"] for i in ms})}
                      for _, ms in sorted(groups.items(), key=lambda kv: min(kv[1]))]
    correlated = [{"engines": sorted({records[i]["engine"] for i in ms}), "members": sorted(ms),
                   "reason": "; ".join(unit_reasons[u])}
                  for u, ms in sorted(groups.items(), key=lambda kv: min(kv[1])) if len(ms) > 1 and u in unit_reasons]

    dependencies = [{"from_member": e["from"], "from_engine": records[e["from"]]["engine"],
                     "to_member": e["to"], "to_engine": records[e["to"]]["engine"], "port": e["port"],
                     "declared": e["declared"],
                     "satisfied": records[e["from"]].get("status") == "SUCCEEDED" and
                                  records[e["to"]].get("status") == "SUCCEEDED"}
                    for e in edges]

    # supported conclusions, from fixed rules only: no model, no averaging, no score
    supported, unanswered = [], []
    for c in comparisons:
        if c["verdict"] == "DISAGREE_SIGN":
            shown = ", ".join("%s=%.4g" % (v["engine"], v["value"]) for v in c["values"])
            supported.append(f"No supported conclusion about {c['metric']}: the methods that report it disagree in "
                             f"sign ({shown}). The disagreement is itself the finding, not a tie to be broken.")
        elif c["verdict"] == "AGREE_SIGN":
            # only members with a sign are counted (an exact zero has none), and a unit is counted once
            signed = [i for i, v in zip(compared_members[c["metric"]], c["values"]) if v["value"] != 0]
            units = {unit_of[i] for i in signed}
            if len(units) == 1:
                u = next(iter(units))
                n = len(signed)
                cause = ", ".join(sorted(unit_kinds.get(u, {"same method family"})))
                supported.append(f"{c['metric']} agrees in sign for {n} members, but they form one line of evidence "
                                 f"({cause}) on the same panel: this is one line of evidence reported "
                                 f"{'twice' if n == 2 else str(n) + ' times'}, not independent confirmation.")
            else:
                supported.append(f"{c['metric']} agrees in sign across {len(units)} independent evidence units "
                                 f"({len(signed)} members; members of one unit are counted once) on the same panel. "
                                 f"That is consistent evidence under the study's assumptions; it is not out-of-sample "
                                 f"validation and not market evidence.")
        elif c["verdict"] == "NO_SIGN_COMPARISON":
            supported.append(f"No supported conclusion about {c['metric']}: only one method reports a non-zero value "
                             f"and an exact zero has no sign, so the study can say neither that the methods agree "
                             f"nor that they disagree.")
        elif c["verdict"] == "NO_SIGNAL":
            supported.append(f"{c['metric']} is zero for every method that reports it: this study provides no "
                             f"evidence on that question either way.")
    for r in not_run:
        spec = engines[r["engine"]][0]
        why = (r.get("error") or r.get("status") or "unknown").split("\n")[0][:300]
        unanswered.append(f"{spec.purpose or spec.title} is unanswered: {r['engine']} did not run ({r['status']}) — {why}")
    unanswered.extend(sorted(set(non_finite)))
    only_one = [k for k in shared_keys
                if sum(1 for r in ran if r["engine"] in declarers[k] and _finite_value(r, k) is not None) == 1]
    for k in only_one:
        unanswered.append(f"{k} was reported by only one method: nothing in this study corroborates or contradicts it.")
    if len(ran) < 2:
        unanswered.append("Only one method ran: this study compares nothing and its joint section has no content "
                          "beyond that method's own result.")
    if len(ran) >= 2 and not shared_keys:
        unanswered.append("The methods that ran declare no metric with the same meaning and units, so nothing in this "
                          "study is comparable: their results stand separately and the joint section adds no "
                          "cross-method evidence.")
    if len(ran) >= 2 and shared_keys and not comparisons:
        unanswered.append("Some methods declare the same comparable metrics, but no two of them actually reported a "
                          "numeric value for the same one: nothing was compared.")
    if len(ran) >= 2 and not shared_keys:
        pass
    elif len(ran) >= 2:
        unpaired = sorted({m["engine"] for m in methods_run} - {v["engine"] for c in comparisons for v in c["values"]})
        if unpaired:
            unanswered.append(f"Nothing in this study corroborates or contradicts {', '.join(unpaired)}: no other "
                              f"member declares a metric with the same meaning and units.")

    evidence_counts: dict[str, int] = {}
    for r in ran:
        st = engines[r["engine"]][0].evidence
        evidence_counts[st] = evidence_counts.get(st, 0) + 1

    return {
        "version": JOINT_VERSION,
        "preset_id": preset.preset_id,
        "name": preset.name,
        "panel": {"digests": digests, "origin": origins[0] if len(origins) == 1 else origins,
                  "consistent": len(digests) <= 1,
                  "note": ("every member ran on the same panel" if len(digests) <= 1 else
                           "MEMBERS RAN ON DIFFERENT PANELS: differences may come from the data, not the methods")},
        "shared_assumptions": {"costs": preset.costs, "preset_seed": preset.seed,
                               "note": "members share the panel, the cost assumptions and the preset seed; a member "
                                       "may override the seed, and its recorded seed is the one that applied"},
        "methods_run": methods_run,
        "methods_not_run": methods_not_run,
        "output_dependencies": dependencies,
        "comparisons": comparisons,
        "correlated_evidence": correlated,
        "evidence_units": evidence_units,
        "evidence_states": evidence_counts,
        "supported_conclusions": supported,
        "unanswered_questions": unanswered,
        "rules": ["Outputs are never averaged and no universal score is produced.",
                  "Only metrics declared comparable by both engines are compared.",
                  "Sign agreement is classified only for directional performance measures.",
                  "Methods in one family, linked by a declared output dependency (transitively), or repeated runs of one engine on one panel form ONE evidence unit; a unit is counted once.",
                  "An exact zero has no sign: it is neither agreement nor disagreement and is not counted.",
                  "Synthetic results say nothing about any market; investment validation is NOT VALIDATED."],
    }


__all__ = ["QuantPreset", "QuantStudy", "PRESET_VERSION", "STUDY_VERSION", "JOINT_VERSION", "DIRECTIONAL",
           "MAX_MEMBERS", "validate_member", "validate_panel_spec", "resolve_feeds", "preset_id", "save_preset",
           "list_presets", "run_study", "upstream_provenance", "study_id", "joint_report"]
