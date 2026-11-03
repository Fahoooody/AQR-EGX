"""Independent verification of engine composition, the workbench registry and the quant API (T-035; DR-011, DR-014).

This is a software-contract verification, not a paper conformance exercise: no paper defines a registry, a saved
experiment or a joint report, so there is no source pin to record (paper conformance is NOT APPLICABLE). Everything is
synthetic or hand-built; no EGX data, no network, nothing here is investment validation.

Independent oracles: toy engines registered in a test-local copy of the registry (``reg`` fixture) whose outputs are
known constants; my own recomputation of the experiment id, the study id, the preset id and the source digest; byte
comparison of artifacts across two homes; a hand table of sign verdicts; my own AST walk of the engines' imports; and
planted-mutation checks that must make the corresponding check fail.

Claim -> test map (frozen specification: ``docs/tasks/T-035-engine-composition-and-registry-verification.md``)
 1 registry reachability
   test_the_declared_catalogue_is_the_t028_scope_and_loads_cleanly
   test_every_engine_runs_through_run_experiment_on_a_compatible_panel
   test_an_incompatible_panel_kind_is_refused_naming_the_accepted_kinds_and_records_nothing
   test_an_unavailable_store_is_a_recorded_refusal_that_says_why
   test_too_few_securities_is_refused_with_the_number_needed
   test_the_ml_workbench_is_reached_through_its_own_routes_and_only_in_a_demo_home
   test_registering_a_contradictory_spec_is_refused_at_registration
 2 parameters and refusals
   test_every_default_passes_its_own_check, test_numeric_bounds_are_closed_intervals_and_refusals_name_the_parameter,
   test_wrong_types_are_refused_naming_the_parameter, test_unknown_parameters_are_refused_for_every_engine,
   test_bound_checks_catch_a_planted_off_by_one, test_a_bad_request_is_refused_through_the_api_with_nothing_recorded,
   test_seed_is_a_whole_number_in_range
   DEFECT-3 (strict xfail): test_defect3_nonfinite_int_parameter_*, test_defect3_json_infinity_*
 3 result presentation
   test_every_result_is_labelled_versioned_limited_and_not_investment_validated,
   test_no_summary_key_calls_anything_a_probability_or_an_edge, test_simulated_frequencies_are_named_frequencies,
   test_numeric_engines_state_their_units
 4 saved experiments
   test_experiment_id_is_the_hash_of_its_inputs, test_same_inputs_give_the_same_id_and_identical_bytes_in_another_home,
   test_a_record_reopens_unchanged_from_a_new_handle, test_a_new_engine_version_is_a_new_experiment_and_the_old_one_is_untouched,
   test_a_new_source_digest_is_a_new_experiment, test_the_source_digest_is_the_hash_of_the_listed_files,
   test_a_changed_artifact_is_refused_on_read, test_refusals_and_failures_are_recorded_attempts,
   test_every_input_changes_the_id, DEFECT-4 (strict xfail): test_defect4_the_digest_covers_the_quant_modules_an_engine_reaches
 5 composition
   test_a_consumer_receives_exactly_the_producers_output, test_a_chain_hands_each_member_its_predecessors_output,
   test_an_optional_port_is_used_when_supplied_and_skipped_otherwise, test_incompatible_feeds_are_refused,
   test_the_workbench_refuses_missing_and_unaccepted_upstream, test_refused_failed_and_unrun_members_are_recorded_not_dropped
   test_a_real_study_composes_covariance_into_epo
 6 joint analysis
   test_sign_verdicts_match_a_hand_table, test_the_sign_check_catches_a_planted_wrong_classifier,
   test_only_declaring_members_are_compared, test_independent_members_count_as_independent_families,
   test_dependent_members_are_recorded_as_correlated, DEFECT-1/2 (strict xfail): test_defect1_*, test_defect2_*,
   test_a_real_study_agrees_with_the_sign_of_its_members_own_numbers, test_evidence_states_are_counted_never_raised
   pins: test_artifact_tags_are_pinned, test_ids_follow_their_stated_formulae
 7 docs/API.md: test_every_api_route_is_documented_as_read_or_write, test_write_action_names_match_the_session_list
 8 the quant routes: test_the_quant_routes_preset_study_and_reads

Review amendments (REVIEW_1, director rulings a-c): the DEFECT-1/1b/2 xfails assert the one-evidence-unit conclusion; DEFECT-5 (zero has no sign); DEFECT-3 covers every OverflowError route; a registry with a deleted engine is a planted mutation. The id oracles (experiment, preset, study) rebuild the stated formulae but reuse the engine's own content_hash/canonical_json (disclosed); the source-digest oracle is fully independent. About 82% of the passes are ParamSpec parametrisations.

Declared limits: ML model mathematics and leakage are T-032; each engine's mathematics is its own verification task;
statistical calibration, real-data and investment-validation claims are NOT ESTABLISHED here.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from egxlab.contracts import content_hash
from egxlab.quant import experiments as X
from egxlab.quant import panel as P
from egxlab.quant import study as S
from egxlab.quant import workbench as W
from egxlab.quant.costs import CostRefused
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import WRITE_ACTIONS, create_app  # noqa: E402
from egxlab.config import load_settings  # noqa: E402

PORT = 8791
ORIGIN = f"http://127.0.0.1:{PORT}"
HDR = {"origin": ORIGIN, "x-egx-session": "tok-t35"}

# the T-028 scope plus the five engines that need no panel or price data
T028_SCOPE = ("frontier", "epo", "covariance", "factors", "regression", "kalman", "pairs", "hawkes", "tails",
              "montecarlo", "execution", "orderbook", "marketmaking")
DECLARED = set(T028_SCOPE) | {"momentum", "options", "fixed_income", "valuation", "derivatives_lab"}

W.load_engines()
REAL = tuple(n for n in W.ENGINE_MODULES)          # other test modules may leave their own toy engines in the registry
SPECS = {n: W.ENGINES[n][0] for n in REAL}

REAL_PANEL = {"kind": "synthetic", "seed": 11, "n_assets": 6, "n_sessions": 600, "pairs": 3, "pair_half_life": 8}
COSTS = {"borrow_bps_annual": 300.0}
TOY_PANEL = {"kind": "synthetic", "seed": 2, "n_assets": 3, "n_sessions": 40}
ORIGIN_WORD = {"SYNTHETIC": "SYNTHETIC", "DEMO": "DEMO", "HYPOTHETICAL_INPUTS": "HYPOTHETICAL"}


# ================================================================================================ helpers
def _spec(name, *, family="toy", produces=(), requires=(), optional=(), comparable=(), version="t/1",
          kinds=("synthetic",), params=None, evidence="IMPLEMENTED", limitations=("toy limitation",)):
    return EngineSpec(name=name, version=version, title=name, summary="", panel_kinds=kinds,
                      params=params if params is not None else (ParamSpec("scale", "float", 1.0, "a scale", 0.1, 10.0),),
                      uses_costs=False, limitations=limitations,
                      capability={"backend_complete": "YES", "investment_validated": "NO"}, family=family,
                      produces=produces, requires=requires, optional_requires=optional, comparable=comparable,
                      needs_context=bool(requires or optional), evidence=evidence)


@pytest.fixture
def reg(monkeypatch):
    """Register toy engines in a private copy of the registry; the real one is untouched afterwards."""
    W.load_engines()
    monkeypatch.setattr(W, "ENGINES", dict(W.ENGINES))

    def add(spec, fn):
        W.register(spec)(fn)
        return spec.name
    return add


@pytest.fixture
def home(tmp_path):
    return QuantHome(tmp_path / "quant")


FRAME = pd.DataFrame({"v": [0.1, 0.25, 7.0]})            # hand-written producer output; sum = 7.35


def _producer(reg, name="zz_p", family="fa", sharpe=0.5):
    def run(panel, p, seed, cost):
        return EngineResult({"oos_sharpe_ann": sharpe, "scale": p["scale"]},
                            {"frame": FRAME * p["scale"], "blob": {"k": [1, 2, 3], "s": "x"}})
    return reg(_spec(name, family=family, produces=("frame", "blob"), comparable=("oos_sharpe_ann",)), run)


def _consumer(reg, name="zz_c", family="fb", sign=1.0):
    def run(panel, p, seed, cost, ctx):
        up = ctx["upstream"]
        frame = up["frame"]
        return EngineResult({"oos_sharpe_ann": sign * 0.1 * float(frame["v"].sum()),
                             "received": [float(x) for x in frame["v"]], "ports": sorted(up),
                             "blob": up.get("blob"), "prov": ctx["upstream_provenance"]}, {})
    return reg(_spec(name, family=family, requires=("frame",), optional=("blob",), comparable=("oos_sharpe_ann",)), run)


def _const(reg, name, family, value, *, key="oos_sharpe_ann", declare=True, evidence="IMPLEMENTED"):
    def run(panel, p, seed, cost):
        return EngineResult({key: value * p["scale"]}, {})
    return reg(_spec(name, family=family, comparable=(key,) if declare else (), evidence=evidence), run)


def _study(home, members, feeds=(), panel=None, costs=None):
    preset, _ = S.save_preset(home, name="t35", panel=panel or TOY_PANEL, members=list(members), feeds=list(feeds),
                              costs=costs)
    study, _ = S.run_study(home, preset)
    return preset, study


def _check_partition(preset, study):
    """Nothing is dropped: every member is in the record, and ran XOR was reported as not run with a reason."""
    j = study.joint
    assert len(study.members) == len(preset.members)
    assert len(j["methods_run"]) + len(j["methods_not_run"]) == len(preset.members)
    for m in j["methods_not_run"]:
        assert m["status"] in ("REFUSED", "FAILED", "NOT_RUN") and m["reason"], m


MANY = re.compile(r"(from|across) ([2-9]|\d{2,}) (families|methods|independent)")


def _units(study):
    """The conclusion text(s) of the joint report."""
    return " ".join(study.joint["supported_conclusions"])


def _client(tmp_path, mode="demo"):
    st = load_settings(None, home=tmp_path, mode=mode)
    return TestClient(create_app(st, port=PORT, token="tok-t35"), base_url=ORIGIN), st


# ======================================================================================== 1 registry
def _catalogue_gaps():
    """Declared engines that are neither registered nor reported as unavailable (a silently shorter catalogue)."""
    reported = {u["engine"] for u in W.unavailable_engines()}
    return sorted(n for n in W.ENGINE_MODULES if n not in W.ENGINES and n not in reported)


def test_a_registry_with_a_deleted_engine_is_caught(monkeypatch, tmp_path):
    """Planted mutation: drop one engine from the registry; the catalogue check must name it, run_experiment must
    refuse it, and the API listing must lack it (so the check is not vacuous)."""
    W.load_engines()
    assert _catalogue_gaps() == []
    monkeypatch.setattr(W, "ENGINES", {k: v for k, v in W.ENGINES.items() if k != "frontier"})
    assert _catalogue_gaps() == ["frontier"]
    with pytest.raises(ValueError, match="unknown engine 'frontier'"):
        W.run_experiment(QuantHome(tmp_path / "q"), "frontier", panel_spec=REAL_PANEL, params={}, costs=COSTS)
    c, _ = _client(tmp_path / "h")
    assert "frontier" not in {e["name"] for e in c.get("/api/v1/quant/engines").json()["data"]["engines"]}


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-6 (presentation): a declared engine module that imports but never registers "
                                       "is in neither the registry nor unavailable_engines() (which lists import failures "
                                       "only), so /quant/engines does not say it is missing, and run_experiment calls it "
                                       "'not a declared engine module' although it is declared")
def test_defect6_a_declared_engine_that_is_not_registered_is_listed_as_unavailable_with_a_reason(monkeypatch, tmp_path):
    W.load_engines()
    monkeypatch.setattr(W, "ENGINES", {k: v for k, v in W.ENGINES.items() if k != "frontier"})
    W.load_engines()                                           # what the API does on every listing
    assert "frontier" in {u["engine"] for u in W.unavailable_engines()}
    assert all(u["error"] for u in W.unavailable_engines() if u["engine"] == "frontier")
    c, _ = _client(tmp_path / "h")
    assert "frontier" in {u["engine"] for u in c.get("/api/v1/quant/engines").json()["data"]["unavailable"]}
    with pytest.raises(ValueError) as e:
        W.run_experiment(QuantHome(tmp_path / "q"), "frontier", panel_spec=REAL_PANEL, params={}, costs=COSTS)
    assert "not a declared engine module" not in str(e.value)


def test_the_declared_catalogue_is_the_t028_scope_and_loads_cleanly():
    assert set(W.ENGINE_MODULES) == DECLARED and len(W.ENGINE_MODULES) == 18
    W.load_engines()
    assert W.ENGINE_LOAD_ERRORS == {} and W.unavailable_engines() == [] and _catalogue_gaps() == []
    for n in T028_SCOPE:
        assert n in W.ENGINES and W.ENGINES[n][0].name == n, n
    for n in REAL:
        assert W.ENGINES[n][0].name == n, "the registered name is the module name the interface declares"
        assert set(W.ENGINES[n][0].panel_kinds) <= set(W.PANEL_KINDS)


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    qh = QuantHome(tmp_path_factory.mktemp("runs") / "q")
    out = {}
    for name in REAL:
        spec = SPECS[name]
        ps = REAL_PANEL if "synthetic" in spec.panel_kinds else {"kind": "none"}
        out[name], _ = W.run_experiment(qh, name, panel_spec=ps, params={}, seed=3,
                                        costs=COSTS if spec.uses_costs else None)
    return qh, out


@pytest.mark.parametrize("name", REAL)
def test_every_engine_runs_through_run_experiment_on_a_compatible_panel(runs, name):
    qh, out = runs
    rec = out[name]
    assert rec.status == "SUCCEEDED", (rec.status, rec.error)
    assert rec.engine == name and rec.summary and "implementation" in rec.artifacts
    assert qh.get(rec.experiment_id).experiment_id == rec.experiment_id, "the run is in the register"
    # the same call again is the stored record, not a recomputation
    ps = REAL_PANEL if "synthetic" in SPECS[name].panel_kinds else {"kind": "none"}
    again, new = W.run_experiment(qh, name, panel_spec=ps, params={}, seed=3,
                                  costs=COSTS if SPECS[name].uses_costs else None)
    assert new is False and again.experiment_id == rec.experiment_id


@pytest.mark.parametrize("name", REAL)
def test_an_incompatible_panel_kind_is_refused_naming_the_accepted_kinds_and_records_nothing(tmp_path, name):
    spec = SPECS[name]
    wrong = [k for k in W.PANEL_KINDS if k not in spec.panel_kinds] + ["magic"]
    for kind in wrong:
        qh = QuantHome(tmp_path / f"q_{kind}")
        with pytest.raises(ValueError) as e:
            W.run_experiment(qh, name, panel_spec={"kind": kind}, params={}, costs=COSTS if spec.uses_costs else None)
        msg = str(e.value)
        assert name in msg and repr(kind) in msg, msg
        assert all(repr(k) in msg or k in msg for k in spec.panel_kinds), (msg, spec.panel_kinds)
        assert not qh.db.exists() and qh.list() == [], "a refused request records nothing"


@pytest.mark.parametrize("name", [n for n in REAL if {"demo", "staged"} & set(SPECS[n].panel_kinds)])
def test_an_unavailable_store_is_a_recorded_refusal_that_says_why(tmp_path, name):
    spec = SPECS[name]
    qh = QuantHome(tmp_path / "q")
    costs = COSTS if spec.uses_costs else None
    if "demo" in spec.panel_kinds:
        rec, new = W.run_experiment(qh, name, panel_spec={"kind": "demo"}, params={}, costs=costs)
        assert rec.status == "REFUSED" and "demo home" in rec.error and rec.origin == "DEMO" and new
    if "staged" in spec.panel_kinds:
        rec, _ = W.run_experiment(qh, name, panel_spec={"kind": "staged", "isins": ["EG0000000001"]}, params={},
                                  costs=costs)
        assert rec.status == "REFUSED" and "staging home" in rec.error
        again, new = W.run_experiment(qh, name, panel_spec={"kind": "staged", "isins": ["EG0000000001"]}, params={},
                                      costs=costs)
        assert not new and again.experiment_id == rec.experiment_id


@pytest.mark.parametrize("name", [n for n in REAL if SPECS[n].min_assets > 1])
def test_too_few_securities_is_refused_with_the_number_needed(tmp_path, name):
    spec = SPECS[name]
    ps = {"kind": "synthetic", "seed": 1, "n_assets": spec.min_assets - 1, "n_sessions": 100}
    with pytest.raises(ValueError, match=rf"at least {spec.min_assets} securities"):
        W.run_experiment(QuantHome(tmp_path / "q"), name, panel_spec=ps, params={}, costs=COSTS if spec.uses_costs else None)


def test_registering_a_contradictory_spec_is_refused_at_registration(reg):
    def fn(panel, p, seed, cost):
        return EngineResult({}, {})
    with pytest.raises(ValueError, match="needs_context|does not set"):
        W.register(EngineSpec(**{**_spec("zz_bad1", requires=("frame",)).__dict__, "needs_context": False}))(fn)
    with pytest.raises(ValueError, match="both required and produced"):
        W.register(_spec("zz_bad2", produces=("a",), requires=("a",)))(fn)
    with pytest.raises(ValueError, match="both required and optional"):
        W.register(_spec("zz_bad3", requires=("a",), optional=("a",)))(fn)
    with pytest.raises(ValueError, match="unknown evidence"):
        W.register(_spec("zz_bad4", evidence="PROVEN"))(fn)
    with pytest.raises(ValueError, match="unknown panel kind"):
        W.register(_spec("zz_bad5", kinds=("real",)))(fn)
    with pytest.raises(ValueError, match="capability"):
        W.register(EngineSpec(**{**_spec("zz_bad6").__dict__, "capability": {"production_ready": "YES"}}))(fn)
    assert not any(n.startswith("zz_bad") for n in W.ENGINES)


# the ML workbench has its own registry and routes (DR-010); it is not in ENGINES
@pytest.fixture(scope="module")
def ml_home(tmp_path_factory):
    from egxlab.ops import demo
    h = tmp_path_factory.mktemp("mlhome")
    st = load_settings(None, home=h, mode="demo")
    s = demo.build(st)
    try:
        demo.replay(s, st, 2)
    finally:
        s.close()
    return h


def test_the_ml_workbench_is_reached_through_its_own_routes_and_only_in_a_demo_home(ml_home, tmp_path):
    assert not ({"base_rate", "random_forest", "lightgbm"} & set(W.ENGINES)), "declared: a separate registry"
    c, _ = _client(ml_home)
    d = c.get("/api/v1/ml").json()["data"]
    assert d["available"] and {m["model_id"] for m in d["catalogue"]} == {"base_rate", "random_forest", "lightgbm"}
    ds = c.post("/api/v1/actions/ml-build-dataset", headers=HDR, json={"horizon": 5, "holdout_fraction": 0.2}).json()["data"]
    assert ds["ok"] and ds["dataset_id"].startswith("mld_"), ds
    run = c.post("/api/v1/actions/ml-run", headers=HDR, json={"dataset_id": ds["dataset_id"], "model_id": "base_rate"}).json()["data"]
    assert run["ok"] and run["run_id"].startswith("mlr_"), run
    assert c.get(f"/api/v1/ml/runs/{run['run_id']}").status_code == 200
    assert c.get("/api/v1/ml/runs/not-an-id").status_code == 404
    # a real-mode home refuses every ML write before any lock and says why
    cr, _ = _client(tmp_path / "real", mode="real")
    for path, body in (("ml-build-dataset", {}), ("ml-run", {"dataset_id": "mld_" + "0" * 20, "model_id": "base_rate"}),
                       ("ml-tune", {"dataset_id": "mld_" + "0" * 20, "model_id": "random_forest",
                                    "grid": {"n_estimators": [10, 20]}})):
        r = cr.post(f"/api/v1/actions/{path}", headers=HDR, json=body).json()["data"]
        assert r["ok"] is False and r["message"].startswith("Refused") and "DEMO" in r["message"], (path, r)


# ====================================================================================== 2 parameters
CASES = [(n, p) for n in REAL for p in SPECS[n].params]
IDS = [f"{n}.{p.name}" for n, p in CASES]


@pytest.mark.parametrize("name,p", CASES, ids=IDS)
def test_every_default_passes_its_own_check(name, p):
    assert p.check(p.default) == p.default


def _bound_cases(p):
    """(value, accepted) from the declared closed interval only; the engine's code is not consulted."""
    step = (lambda x: 1) if p.kind == "int" else (lambda x: max(1e-3, abs(x) * 1e-3))
    out = []
    if p.min is not None:
        out += [(int(p.min) - 1 if p.kind == "int" else p.min - step(p.min), False), (p.min, True)]
    if p.max is not None:
        out += [(int(p.max) + 1 if p.kind == "int" else p.max + step(p.max), False), (p.max, True)]
    return out


def _bound_failures(p):
    bad = []
    for v, ok in _bound_cases(p):
        try:
            got = p.check(v)
        except ValueError as e:
            if ok or p.name not in str(e):
                bad.append((v, ok, f"refused wrongly or without the name: {e}"))
        else:
            if not ok:
                bad.append((v, ok, "accepted outside the interval"))
            elif got != v:
                bad.append((v, ok, f"changed {v} to {got}"))
    return bad


@pytest.mark.parametrize("name,p", [c for c in CASES if c[1].kind in ("int", "float")], ids=[
    i for c, i in zip(CASES, IDS) if c[1].kind in ("int", "float")])
def test_numeric_bounds_are_closed_intervals_and_refusals_name_the_parameter(name, p):
    assert _bound_failures(p) == []
    for v, ok in _bound_cases(p):
        if not ok:
            with pytest.raises(ValueError) as e:
                p.check(v)
            assert "within [" in str(e.value), "the message states the interval"


def test_bound_checks_catch_a_planted_off_by_one():
    p = SPECS["momentum"].params[2]                                   # lookback int 2..500
    assert (p.min, p.max) == (2, 500) and _bound_failures(p) == []
    no_max = ParamSpec(p.name, p.kind, p.default, p.help, p.min, None)  # a check that forgot the upper bound
    wrong = [f for f in _bound_failures_against(no_max, p)]
    assert wrong and wrong[0][2] == "accepted outside the interval"


def _bound_failures_against(mutant, truth):
    bad = []
    for v, ok in _bound_cases(truth):
        try:
            mutant.check(v)
            accepted = True
        except ValueError:
            accepted = False
        if accepted != ok:
            bad.append((v, ok, "accepted outside the interval" if accepted else "refused inside"))
    return bad


@pytest.mark.parametrize("name,p", CASES, ids=IDS)
def test_wrong_types_are_refused_naming_the_parameter(name, p):
    bad = {"int": ["3", True, 2.5, None, [1]], "float": ["1.0", True, None, float("nan"), float("inf"), float("-inf")],
           "bool": [1, 0, "true", None], "choice": ["__no__", None], "str": [5, "x" * 201],
           "list_float": ["1,2", (1.0,), [None], [True], [1.0] * 201, [float("nan")]], "list_str": ["a", [1], ["a"] * 201]}[p.kind]
    for v in bad:
        with pytest.raises(ValueError) as e:
            p.check(v)
        assert p.name in str(e.value), (p.kind, v, str(e.value))
    if p.kind == "choice":
        with pytest.raises(ValueError) as e:
            p.check("__no__")
        assert all(str(c) in str(e.value) for c in p.choices), "the message lists the choices"
        if any(c == 1 and not isinstance(c, bool) for c in p.choices):
            with pytest.raises(ValueError):
                p.check(True)                                         # True is not the choice 1
        for c in p.choices:
            assert p.check(c) == c
        if any(isinstance(c, int) and not isinstance(c, bool) for c in p.choices):
            c = next(c for c in p.choices if isinstance(c, int) and not isinstance(c, bool))
            assert p.check(float(c)) == c and isinstance(p.check(float(c)), int)
    if p.kind == "int":
        assert p.check(float(int(p.default))) == int(p.default) and isinstance(p.check(float(int(p.default))), int)
    if p.kind in ("list_float", "list_str"):
        for v in _bound_cases(p) if p.kind == "list_float" else []:
            val, ok = v
            if ok:
                assert p.check([val]) == [val]
            else:
                with pytest.raises(ValueError) as e:
                    p.check([val])
                assert p.name in str(e.value)


@pytest.mark.parametrize("name", REAL)
def test_unknown_parameters_are_refused_for_every_engine(name):
    spec = SPECS[name]
    with pytest.raises(ValueError) as e:
        W.validate_params(spec, {"__not_a_parameter__": 1})
    assert "__not_a_parameter__" in str(e.value) and name in str(e.value)
    full = W.validate_params(spec, {})
    assert set(full) == {p.name for p in spec.params}, "defaults are filled for every declared parameter"


def test_seed_is_a_whole_number_in_range():
    assert W.check_seed(None) is None and W.check_seed(0) == 0 and W.check_seed(W.MAX_SEED) == W.MAX_SEED
    for bad in (True, -1, W.MAX_SEED + 1, 1.5, "3"):
        with pytest.raises(ValueError, match="seed"):
            W.check_seed(bad)


def test_a_bad_request_is_refused_through_the_api_with_nothing_recorded(tmp_path):
    c, st = _client(tmp_path)
    base = {"engine": "momentum", "panel": {"kind": "synthetic", "seed": 5, "n_assets": 4, "n_sessions": 150},
            "params": {"mode": "signal_study", "lookback": 20, "horizon": 5}, "seed": 1, "confirm": "RESEARCH_ONLY"}
    cases = [({"params": {**base["params"], "lookback": 1}}, "lookback"),
             ({"params": {**base["params"], "mode": "nope"}}, "mode"),
             ({"params": {**base["params"], "zzz": 1}}, "zzz"),
             ({"seed": -5}, None), ({"engine": "tails", "params": {"n_boot": 1}}, "n_boot"),
             ({"panel": {"kind": "synthetic", "seed": 1, "n_assets": 400}}, "range")]
    for patch, word in cases:
        r = c.post("/api/v1/actions/quant-run", headers=HDR, json={**base, **patch})
        if r.status_code == 422:                                     # StrictInt etc. may refuse at the schema
            continue
        d = r.json()["data"]
        assert d["ok"] is False and d["message"].startswith("Refused (nothing recorded)") and d["experiment_id"] is None
        if word:
            assert word in d["message"], d
    assert not QuantHome(st.home / "quant_workbench").db.exists() or QuantHome(st.home / "quant_workbench").list() == []


# --- DEFECT-3: a non-finite value for an integer parameter is not refused as an ordinary ValueError naming it
@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-3: ParamSpec('int').check(inf) raises OverflowError and check(nan) "
                                       "raises a ValueError that does not name the parameter ('cannot convert float NaN to "
                                       "integer'); every other bad value is a ValueError naming the parameter")
@pytest.mark.parametrize("v", [float("inf"), float("-inf"), float("nan")])
def test_defect3_nonfinite_int_parameter_is_a_valueerror_naming_the_parameter(v):
    with pytest.raises(ValueError, match="lookback"):
        SPECS["momentum"].params[2].check(v)


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-3: a JSON body with Infinity for an integer parameter reaches ParamSpec "
                                       "as float('inf') -> OverflowError -> HTTP 500 'Not saved: an unexpected error' instead "
                                       "of the usual 'Refused (nothing recorded)' answer")
def test_defect3_json_infinity_for_an_int_parameter_is_a_refusal_not_a_500(tmp_path):
    c, _ = _client(tmp_path)
    body = ('{"engine":"momentum","panel":{"kind":"synthetic","seed":5,"n_assets":4,"n_sessions":150},'
            '"params":{"mode":"signal_study","lookback":Infinity,"horizon":5},"seed":1,"confirm":"RESEARCH_ONLY"}')
    r = c.post("/api/v1/actions/quant-run", headers={**HDR, "content-type": "application/json"}, content=body)
    assert r.status_code == 200 and r.json()["data"]["ok"] is False
    assert r.json()["data"]["message"].startswith("Refused (nothing recorded)")


HUGE = "1" + "0" * 400                                   # a JSON integer literal beyond float range


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-3: an integer literal beyond float range (10**400) raises OverflowError "
                                       "in ParamSpec.check for int, float and list_float parameters, not a ValueError "
                                       "naming the parameter")
@pytest.mark.parametrize("engine,pname,value", [("momentum", "lookback", 10 ** 400), ("momentum", "cash_buffer", 10 ** 400),
                                                ("momentum", "grid_top_k", [10 ** 400])])
def test_defect3_huge_integers_are_a_valueerror_naming_the_parameter(engine, pname, value):
    p = next(x for x in SPECS[engine].params if x.name == pname)
    with pytest.raises(ValueError, match=pname):
        p.check(value)


def _post_text(c, url, body):
    return c.post(f"/api/v1/actions/{url}", headers={**HDR, "content-type": "application/json"}, content=body)


_RUN = '{{"engine":"momentum","panel":{panel},"params":{params},"seed":1,"confirm":"RESEARCH_ONLY"}}'
_PANEL = '{"kind":"synthetic","seed":5,"n_assets":4,"n_sessions":150}'
_PANEL_INF = '{"kind":"synthetic","seed":5,"n_assets":Infinity,"n_sessions":150}'
_PANEL_SESS_INF = '{"kind":"synthetic","seed":5,"n_assets":4,"n_sessions":Infinity}'
_PARAMS = '{"mode":"signal_study","horizon":5,"lookback":20}'
_PRESET = ('{{"name":"d3","panel":{panel},"members":[{{"engine":"momentum","params":{params}}}],'
           '"confirm":"RESEARCH_ONLY"}}')
DEFECT3_ROUTES = [
    ("quant-run", _RUN.format(panel=_PANEL, params='{"lookback":' + HUGE + "}"), "lookback"),
    ("quant-run", _RUN.format(panel=_PANEL, params='{"cash_buffer":' + HUGE + "}"), "cash_buffer"),
    ("quant-run", _RUN.format(panel=_PANEL, params='{"grid_top_k":[' + HUGE + "]}"), "grid_top_k"),
    ("quant-run", _RUN.format(panel=_PANEL_INF, params=_PARAMS), "n_assets"),
    ("quant-run", _RUN.format(panel=_PANEL_SESS_INF, params=_PARAMS), "n_sessions"),
    ("quant-run", _RUN.format(panel=_PANEL, params='{"lookback":NaN}'), "lookback"),
    ("quant-preset-save", _PRESET.format(panel=_PANEL, params='{"lookback":' + HUGE + "}"), "lookback"),
    ("quant-preset-save", _PRESET.format(panel=_PANEL, params='{"lookback":Infinity}'), "lookback"),
    ("quant-preset-save", _PRESET.format(panel=_PANEL_INF, params=_PARAMS), "n_assets"),
    ("quant-preset-save", _PRESET.format(panel=_PANEL_SESS_INF, params=_PARAMS), "n_sessions"),
]


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-3: every OverflowError route (huge integer literal on int/float/list_float "
                                       "parameters, panel n_assets Infinity, NaN, and quant-preset-save with any of them) "
                                       "must be a refusal naming the parameter (4xx or ok:false), never an HTTP 500 or an "
                                       "unnamed message")
@pytest.mark.parametrize("url,body,pname", DEFECT3_ROUTES,
                         ids=[f"{u}-{n}-{i}" for i, (u, _, n) in enumerate(DEFECT3_ROUTES)])
def test_defect3_every_overflow_route_is_a_named_refusal_not_a_500(tmp_path, url, body, pname):
    c, st = _client(tmp_path)
    r = _post_text(c, url, body)
    assert r.status_code < 500, r.text
    assert pname in r.text, r.text
    if r.status_code == 200:
        assert r.json()["data"]["ok"] is False


# ==================================================================================== 3 presentation
@pytest.mark.parametrize("name", REAL)
def test_every_result_is_labelled_versioned_limited_and_not_investment_validated(runs, name):
    rec, spec = runs[1][name], SPECS[name]
    assert re.fullmatch(re.escape(spec.version) + r"\+[0-9a-f]{12}", rec.engine_version), rec.engine_version
    assert rec.origin in ORIGIN_WORD
    assert rec.origin == ("HYPOTHETICAL_INPUTS" if rec.panel is None else "SYNTHETIC")
    assert rec.label.startswith(ORIGIN_WORD[rec.origin]), rec.label
    assert rec.version == "quant-experiment/1"
    assert rec.limitations and all(l in rec.limitations for l in spec.limitations)
    assert rec.capability == spec.capability and rec.capability["investment_validated"] == "NO"
    assert rec.capability["production_data_eligible"] == "NO"
    assert spec.evidence in ("IMPLEMENTED", "NUMERICALLY_VERIFIED", "SYNTHETIC_ONLY"), \
        "no engine claims real-data testing or investment validation"
    assert rec.panel is None or rec.panel["digest"]


@pytest.mark.parametrize("name", REAL)
def test_no_summary_key_calls_anything_a_probability_or_an_edge(runs, name):
    banned = {"prob", "probability", "probabilities", "edge"}
    for k in runs[1][name].summary:
        assert not (set(k.lower().split("_")) & banned), f"{name}.{k}"


def test_simulated_frequencies_are_named_frequencies(runs):
    s = runs[1]["montecarlo"].summary
    freq = [k for k in s if "breach" in k]
    assert freq and all(k.endswith("_freq") for k in freq), freq
    assert "not real-world probabilities" in s["frequencies_note"]


def test_numeric_engines_state_their_units(runs):
    out = runs[1]
    for n in ("options", "fixed_income", "derivatives_lab"):
        assert isinstance(out[n].summary["units_note"], str) and out[n].summary["units_note"], n
    assert out["valuation"].summary["units"]
    assert out["hawkes"].summary["unit"]
    for n in ("execution", "marketmaking"):
        units = {k: v for k, v in out[n].summary.items() if k.endswith("_units")}
        assert len(units) >= 3 and all(isinstance(v, str) and v for v in units.values()), (n, units)
    # a pair of annualised numbers keeps the suffix that says so
    assert "oos_sharpe_ann" in out["frontier"].summary and "risky_volatility_ann" in out["frontier"].summary


# ============================================================================== 4 saved experiments
def _det(reg, name="zz_det", version="t/1"):
    def run(panel, p, seed, cost):
        return EngineResult({"value": 2 * p["scale"], "seed": seed},
                            {"tbl": pd.DataFrame({"a": [1.0, 2.0 * p["scale"]]}), "js": {"x": [p["scale"], 3]}})
    return reg(_spec(name, version=version), run)


def test_experiment_id_is_the_hash_of_its_inputs(reg, home):
    _det(reg)
    ps = {"kind": "synthetic", "seed": 5, "n_assets": 3, "n_sessions": 30}
    rec, _ = W.run_experiment(home, "zz_det", panel_spec=ps, params={"scale": 2}, seed=4)
    digest = P.synthetic_panel(seed=5, n_assets=3, n_sessions=30).digest()          # panel built independently
    assert rec.experiment_id == "qx_" + content_hash(["quant-experiment/1", "zz_det", rec.engine_version, digest,
                                                       {"scale": 2.0}, 4, None])[:24]
    assert rec.panel["digest"] == digest and rec.params == {"scale": 2.0} and rec.seed == 4


def test_every_input_changes_the_id(reg, home):
    _det(reg)
    base = dict(panel_spec=TOY_PANEL, params={"scale": 2.0}, seed=1)
    ids = {W.run_experiment(home, "zz_det", **base)[0].experiment_id}
    for patch in ({"seed": 2}, {"seed": None}, {"params": {"scale": 3.0}}, {"panel_spec": {**TOY_PANEL, "seed": 3}},
                  {"panel_spec": {**TOY_PANEL, "n_assets": 4}}):
        ids.add(W.run_experiment(home, "zz_det", **{**base, **patch})[0].experiment_id)
    assert len(ids) == 6, "each of seed, params and panel is part of the identity"
    # spelling is not identity: 2 and 2.0, and key order, give the stored record
    same, new = W.run_experiment(home, "zz_det", **{**base, "params": {"scale": 2}})
    assert new is False and same.experiment_id in ids


def test_same_inputs_give_the_same_id_and_identical_bytes_in_another_home(reg, tmp_path):
    _det(reg)
    homes = [QuantHome(tmp_path / "a"), QuantHome(tmp_path / "b")]
    recs = [W.run_experiment(h, "zz_det", panel_spec=TOY_PANEL, params={"scale": 2.5}, seed=9)[0] for h in homes]
    assert recs[0].experiment_id == recs[1].experiment_id
    for name in ("tbl", "js", "implementation"):
        a = (homes[0].folder / recs[0].artifacts[name]["path"]).read_bytes()
        b = (homes[1].folder / recs[1].artifacts[name]["path"]).read_bytes()
        assert a == b and hashlib.sha256(a).hexdigest() == recs[0].artifacts[name]["sha256"]
    drop = {"created_at_utc"}
    assert {k: v for k, v in recs[0].model_dump().items() if k not in drop} == \
           {k: v for k, v in recs[1].model_dump().items() if k not in drop}
    # a repeat in the same home neither adds a record nor a folder
    n_dirs = len(list((homes[0].folder / "experiments").iterdir()))
    again, new = W.run_experiment(homes[0], "zz_det", panel_spec=TOY_PANEL, params={"scale": 2.5}, seed=9)
    assert new is False and len(homes[0].list()) == 1 and len(list((homes[0].folder / "experiments").iterdir())) == n_dirs


def test_a_record_reopens_unchanged_from_a_new_handle(reg, home):
    _det(reg)
    rec, _ = W.run_experiment(home, "zz_det", panel_spec=TOY_PANEL, params={"scale": 3.0}, seed=1)
    reopened = QuantHome(home.folder).get(rec.experiment_id)
    assert reopened == rec and reopened.summary == {"value": 6.0, "seed": 1}
    assert list(QuantHome(home.folder).table(rec.experiment_id, "tbl")["a"]) == [1.0, 6.0]            # hand: 2 * 3.0
    assert json.loads(QuantHome(home.folder).artifact(rec.experiment_id, "js")[0]) == {"x": [3.0, 3]}
    assert QuantHome(home.folder).get("qx_" + "0" * 24) is None


def test_a_new_engine_version_is_a_new_experiment_and_the_old_one_is_untouched(reg, home):
    _det(reg, version="t/1")
    old, _ = W.run_experiment(home, "zz_det", panel_spec=TOY_PANEL, params={}, seed=1)
    frozen = old.model_dump()
    _det(reg, version="t/2")
    new, was_new = W.run_experiment(home, "zz_det", panel_spec=TOY_PANEL, params={}, seed=1)
    assert was_new and new.experiment_id != old.experiment_id
    assert old.engine_version.startswith("t/1+") and new.engine_version.startswith("t/2+")
    assert home.get(old.experiment_id).model_dump() == frozen, "the stored record is never reinterpreted"
    assert {r.experiment_id for r in home.list()} == {old.experiment_id, new.experiment_id}
    # planted mutation: a version that is NOT part of the identity would make these equal; they are not
    assert old.engine_version != new.engine_version


def test_a_new_source_digest_is_a_new_experiment(reg, home, monkeypatch):
    _det(reg)
    a, _ = W.run_experiment(home, "zz_det", panel_spec=TOY_PANEL, params={}, seed=1)
    real = W.implementation
    monkeypatch.setattr(W, "implementation", lambda e: {**real(e), "source_sha256": "ab" * 32})
    b, new = W.run_experiment(home, "zz_det", panel_spec=TOY_PANEL, params={}, seed=1)
    assert new and b.experiment_id != a.experiment_id and b.engine_version == "t/1+" + ("ab" * 32)[:12]
    assert home.get(a.experiment_id).engine_version != b.engine_version


def test_the_source_digest_is_the_hash_of_the_listed_files(tmp_path, monkeypatch):
    def build(root, eol, extra=b""):
        q = root / "egxlab" / "quant"
        q.mkdir(parents=True)
        for f in ("panel", "costs", "experiments", "workbench", "zz_t"):
            (q / f"{f}.py").write_bytes((f"# {f}\nx = 1\n" + extra.decode()).replace("\n", eol).encode())
        return root / "egxlab"

    def expected(pkg):
        files = [f"quant/{f}.py" for f in ("panel", "costs", "experiments", "workbench", "zz_t")] + list(W.SHARED_DEPS)
        h = hashlib.sha256()
        for f in files:
            p = pkg / f
            if p.exists():
                h.update(f.encode() + b"\0" + p.read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()

    def digest(pkg):
        monkeypatch.setattr(W, "__file__", str(pkg / "quant" / "workbench.py"))
        return W.implementation("zz_t")["source_sha256"]

    lf, crlf = build(tmp_path / "lf", "\n"), build(tmp_path / "crlf", "\r\n")
    assert digest(lf) == expected(lf) == digest(crlf), "line endings are not identity"
    changed = build(tmp_path / "chg", "\n", b"y = 2\n")
    assert digest(changed) == expected(changed) != digest(lf), "one changed line is a new digest"
    (lf / "contracts.py").write_text("c = 1\n")                         # a shared dependency enters the digest
    assert digest(lf) == expected(lf) and digest(lf) != digest(crlf)
    (lf / "quant" / "zz_t.py").unlink()                                  # a missing engine file is not silently equal
    assert digest(lf) == expected(lf)


def test_a_changed_artifact_is_refused_on_read(reg, home):
    _det(reg)
    rec, _ = W.run_experiment(home, "zz_det", panel_spec=TOY_PANEL, params={}, seed=1)
    for name, how in (("tbl", "csv"), ("js", "json")):
        path = home.folder / rec.artifacts[name]["path"]
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        with pytest.raises(ValueError, match="sha256"):
            home.artifact(rec.experiment_id, name)
        path.write_bytes(original)
        assert home.artifact(rec.experiment_id, name)[0] == original, "restoring the bytes restores the read"
    (home.folder / rec.artifacts["tbl"]["path"]).unlink()
    with pytest.raises(OSError):
        home.artifact(rec.experiment_id, "tbl")
    with pytest.raises(KeyError):
        home.artifact(rec.experiment_id, "no_such_artifact")


def test_refusals_and_failures_are_recorded_attempts(reg, home):
    def refuses(panel, p, seed, cost):
        raise MethodRefused("the series is too short for this method")

    def crashes(panel, p, seed, cost):
        raise RuntimeError("boom")
    reg(_spec("zz_ref"), refuses)
    reg(_spec("zz_crash"), crashes)
    r1, n1 = W.run_experiment(home, "zz_ref", panel_spec=TOY_PANEL, params={}, seed=1)
    r2, n2 = W.run_experiment(home, "zz_ref", panel_spec=TOY_PANEL, params={}, seed=1)
    assert r1.status == "REFUSED" and r1.error == "the series is too short for this method" and n1 and not n2
    assert r1.experiment_id == r2.experiment_id and r1.experiment_id.startswith("qx_") and "." not in r1.experiment_id
    f1, _ = W.run_experiment(home, "zz_crash", panel_spec=TOY_PANEL, params={}, seed=1)
    f2, new = W.run_experiment(home, "zz_crash", panel_spec=TOY_PANEL, params={}, seed=1)
    assert f1.status == f2.status == "FAILED" and "boom" in f1.error and new
    assert f1.experiment_id.endswith(".failed1") and f2.experiment_id.endswith(".failed2"), "a crash is retried, never replayed"
    assert f1.experiment_id.split(".")[0] == f2.experiment_id.split(".")[0]
    assert len(home.list()) == 3


def test_the_source_digest_covers_every_declared_engine_file():
    for name in REAL:
        impl = W.implementation(name)
        assert f"quant/{name}.py" in impl["files"] and "quant/workbench.py" in impl["files"]
        assert re.fullmatch(r"[0-9a-f]{64}", impl["source_sha256"])


def _quant_closure(name):
    pkg = Path(W.__file__).resolve().parents[1]
    seen, todo = set(), [f"quant/{name}.py"]
    while todo:
        rel = todo.pop()
        if rel in seen or not (pkg / rel).exists():
            continue
        seen.add(rel)
        for n in ast.walk(ast.parse((pkg / rel).read_text(encoding="utf-8"))):
            if isinstance(n, ast.ImportFrom) and n.module == "egxlab.quant":
                todo += [f"quant/{a.name}.py" for a in n.names]
            elif isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("egxlab.quant."):
                todo.append("quant/" + n.module.split(".")[2] + ".py")
            elif isinstance(n, ast.Import):
                todo += ["quant/" + a.name.split(".")[2] + ".py" for a in n.names
                         if a.name.startswith("egxlab.quant.") and a.name.count(".") >= 2]
            elif isinstance(n, ast.ImportFrom) and n.level and rel.startswith("quant/"):
                if n.module is None:
                    todo += [f"quant/{a.name}.py" for a in n.names]
                else:
                    todo.append("quant/" + n.module.split(".")[0] + ".py")
    return seen


@pytest.mark.parametrize("name", [n for n in REAL if len(_quant_closure(n)) > 1])
def test_direct_quant_imports_are_in_the_digest(name):
    pkg = Path(W.__file__).resolve().parents[1]
    direct = set()
    for n in ast.walk(ast.parse((pkg / "quant" / f"{name}.py").read_text(encoding="utf-8"))):
        if isinstance(n, ast.ImportFrom) and n.module == "egxlab.quant":
            direct |= {f"quant/{a.name}.py" for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("egxlab.quant."):
            direct.add("quant/" + n.module.split(".")[2] + ".py")
    assert {d for d in direct if (pkg / d).exists()} <= set(W.implementation(name)["files"])


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-4: the source digest of an engine omits quant modules that its own "
                                       "imports reach transitively (covariance and epo import frontier, which imports "
                                       "momentum and montecarlo; only frontier is listed), so an edit to momentum.py or "
                                       "montecarlo.py would not change their experiment ids and a stale result would be "
                                       "re-served as current")
def test_defect4_the_digest_covers_the_quant_modules_an_engine_reaches():
    for name in REAL:
        assert _quant_closure(name) <= set(W.implementation(name)["files"]) | {f"quant/{name}.py"}, name


# ================================================================================= 5 composition
def test_a_consumer_receives_exactly_the_producers_output(reg, home):
    _producer(reg)
    _consumer(reg)
    preset, study = _study(home, [{"engine": "zz_c"}, {"engine": "zz_p", "params": {"scale": 3.0}}],
                           feeds=[{"from": "zz_p", "to": "zz_c", "port": "frame"}])
    assert [m["engine"] for m in study.members] == ["zz_c", "zz_p"], "members stay in the preset's order"
    cons, prod = study.members
    assert cons["status"] == prod["status"] == "SUCCEEDED"
    hand = [0.1 * 3.0, 0.25 * 3.0, 7.0 * 3.0]
    assert cons["summary"]["received"] == pytest.approx(hand, rel=1e-12)
    saved = home.table(prod["experiment_id"], "frame")["v"].tolist()
    assert cons["summary"]["received"] == pytest.approx(saved, rel=1e-12), "what it got is what the producer stored"
    assert cons["summary"]["ports"] == ["blob", "frame"], "the optional JSON port is wired too, and nothing else"
    assert cons["summary"]["blob"] == {"k": [1, 2, 3], "s": "x"}
    pv = cons["summary"]["prov"]["frame"]
    assert pv["experiment_id"] == prod["experiment_id"] and pv["engine"] == "zz_p"
    assert pv["panel_digest"] == prod["panel_digest"] == cons["panel_digest"]
    dep = {(d["port"], d["satisfied"], d["declared"]) for d in study.joint["output_dependencies"]}
    assert ("frame", True, True) in dep and ("blob", True, False) in dep, "explicit feed declared, optional port inferred"
    # its identity includes what it consumed: another producer output is another consumer experiment
    _, study2 = _study(home, [{"engine": "zz_c"}, {"engine": "zz_p", "params": {"scale": 4.0}}])
    assert study2.members[0]["experiment_id"] != cons["experiment_id"]
    _check_partition(preset, study)


def test_a_chain_hands_each_member_its_predecessors_output(reg, home):
    _producer(reg)

    def mid(panel, p, seed, cost, ctx):
        f = ctx["upstream"]["frame"]
        return EngineResult({"oos_sharpe_ann": 0.3, "got": float(f["v"].sum())}, {"frame2": f * 2.0})

    def last(panel, p, seed, cost, ctx):
        f = ctx["upstream"]["frame2"]
        return EngineResult({"oos_sharpe_ann": 0.2, "got": float(f["v"].sum()), "ports": sorted(ctx["upstream"])}, {})
    reg(_spec("zz_m", family="fm", produces=("frame2",), requires=("frame",), comparable=("oos_sharpe_ann",)), mid)
    reg(_spec("zz_l", family="fl", requires=("frame2",), comparable=("oos_sharpe_ann",)), last)
    _, study = _study(home, [{"engine": "zz_l"}, {"engine": "zz_m"}, {"engine": "zz_p"}])      # worst order, no feeds
    by = {m["engine"]: m for m in study.members}
    assert all(m["status"] == "SUCCEEDED" for m in study.members)
    assert by["zz_m"]["summary"]["got"] == pytest.approx(7.35) and by["zz_l"]["summary"]["got"] == pytest.approx(14.7)
    assert by["zz_l"]["summary"]["ports"] == ["frame2"], "the last member sees its own port, not the root's"
    assert {(d["from_engine"], d["to_engine"]) for d in study.joint["output_dependencies"]} >= {("zz_p", "zz_m"), ("zz_m", "zz_l")}


def test_an_optional_port_is_used_when_supplied_and_skipped_otherwise(reg, home):
    _producer(reg)

    def opt(panel, p, seed, cost, ctx):
        return EngineResult({"had": "frame" in ctx["upstream"],
                             "sum": float(ctx["upstream"]["frame"]["v"].sum()) if "frame" in ctx["upstream"] else None}, {})
    reg(_spec("zz_o", optional=("frame",)), opt)
    _, with_p = _study(home, [{"engine": "zz_o"}, {"engine": "zz_p"}])
    assert with_p.members[0]["summary"] == {"had": True, "sum": pytest.approx(7.35)}
    assert [d["declared"] for d in with_p.joint["output_dependencies"]] == [False]
    _, alone = _study(home, [{"engine": "zz_o"}])
    assert alone.members[0]["status"] == "SUCCEEDED" and alone.members[0]["summary"] == {"had": False, "sum": None}
    assert alone.joint["output_dependencies"] == []


def test_incompatible_feeds_are_refused(reg, home):
    _producer(reg)
    _consumer(reg)
    _const(reg, "zz_plain", "fp", 0.1)
    two = [{"engine": "zz_p"}, {"engine": "zz_plain"}]

    def bad(feed, members=two):
        with pytest.raises(ValueError) as e:
            S.save_preset(home, name="x", panel=TOY_PANEL, members=members, feeds=[feed])
        return str(e.value)
    assert "does not accept" in bad({"from": 0, "to": 1, "port": "frame"})            # the target has no such port
    assert "does not produce" in bad({"from": 1, "to": 0, "port": "frame"})            # the source has no such port
    assert "cannot feed itself" in bad({"from": 0, "to": 0, "port": "frame"})
    assert "exactly" in bad({"from": 0, "to": 1})
    assert "exactly" in bad({"from": 0, "to": 1, "port": "frame", "x": 1})
    assert "member index or an engine name" in bad({"from": True, "to": 1, "port": "frame"})
    assert "no member 7" in bad({"from": 0, "to": 7, "port": "frame"})
    assert "no member uses engine" in bad({"from": "zz_p", "to": "zz_nobody", "port": "frame"})
    # a member is data only: nothing executable or unknown is stored
    with pytest.raises(ValueError, match="unknown field"):
        S.save_preset(home, name="x", panel=TOY_PANEL, members=[{"engine": "zz_p", "script": "import os"}])
    with pytest.raises(ValueError, match="scale"):
        S.save_preset(home, name="x", panel=TOY_PANEL, members=[{"engine": "zz_p", "params": {"scale": 99}}])
    with pytest.raises(ValueError, match="cycle"):
        S._topological_order([{"index": 0}, {"index": 1}, {"index": 2}],
                             [{"from": 0, "to": 1, "port": "p"}, {"from": 1, "to": 2, "port": "p"},
                              {"from": 2, "to": 0, "port": "p"}])
    assert S.list_presets(home) == []


def test_the_workbench_refuses_missing_and_unaccepted_upstream(reg, home):
    _producer(reg)
    _consumer(reg)
    with pytest.raises(ValueError, match="needs upstream output"):
        W.run_experiment(home, "zz_c", panel_spec=TOY_PANEL, params={})
    with pytest.raises(ValueError, match="does not accept upstream"):
        W.run_experiment(home, "zz_p", panel_spec=TOY_PANEL, params={}, upstream={"frame": FRAME})
    with pytest.raises(ValueError, match="provenance given for port"):
        W.run_experiment(home, "zz_c", panel_spec=TOY_PANEL, params={}, upstream={"frame": FRAME},
                         upstream_provenance={"blob": {}})
    assert home.list() == []


def test_refused_failed_and_unrun_members_are_recorded_not_dropped(reg, home):
    _producer(reg, "zz_p")

    def refuse(panel, p, seed, cost):
        raise MethodRefused("too few observations for this method")

    def refuse_cost(panel, p, seed, cost):
        raise CostRefused("a stated borrow assumption is required")

    def crash(panel, p, seed, cost):
        raise RuntimeError("boom")
    reg(_spec("zz_r1", family="r1"), refuse)
    reg(_spec("zz_r2", family="r2"), refuse_cost)
    reg(_spec("zz_cr", family="cr"), crash)
    _consumer(reg, "zz_c")
    members = [{"engine": "zz_p"}, {"engine": "zz_r1"}, {"engine": "zz_r2"}, {"engine": "zz_cr"}, {"engine": "options"}]
    preset, study = _study(home, members)
    st = {m["engine"]: m for m in study.members}
    assert st["zz_p"]["status"] == "SUCCEEDED"
    assert st["zz_r1"]["status"] == "REFUSED" and st["zz_r1"]["error"] == "too few observations for this method"
    assert st["zz_r2"]["status"] == "REFUSED" and "borrow" in st["zz_r2"]["error"]
    assert st["zz_cr"]["status"] == "FAILED" and "boom" in st["zz_cr"]["error"]
    assert st["options"]["status"] == "REFUSED" and "accepts panels ['none']" in st["options"]["error"]
    assert st["options"]["experiment_id"] is None, "refused before any record: said so, not hidden"
    assert st["zz_r1"]["experiment_id"] and home.get(st["zz_r1"]["experiment_id"]).status == "REFUSED"
    _check_partition(preset, study)
    reasons = {m["engine"]: m["reason"] for m in study.joint["methods_not_run"]}
    assert set(reasons) == {"zz_r1", "zz_r2", "zz_cr", "options"} and "too few observations" in reasons["zz_r1"]
    assert all(any(e in q for q in study.joint["unanswered_questions"]) for e in reasons)
    # a refused producer leaves its consumer unrun, with the dependency shown as unsatisfied
    preset2, study2 = _study(home, [{"engine": "zz_r1"}, {"engine": "zz_c"}],
                             feeds=[])
    assert [m["status"] for m in study2.members] == ["REFUSED", "NOT_RUN"]
    assert study2.members[1]["experiment_id"] is None and "upstream" in study2.members[1]["error"]
    assert study2.joint["output_dependencies"] == [] or all(not d["satisfied"] for d in study2.joint["output_dependencies"])
    _check_partition(preset2, study2)


def test_a_real_study_composes_covariance_into_epo(tmp_path):
    qh = QuantHome(tmp_path / "q")
    panel = {"kind": "synthetic", "seed": 7, "n_assets": 6, "n_sessions": 500}
    preset, study = _study(qh, [{"engine": "epo"}, {"engine": "covariance"}], panel=panel)
    assert [(f["from"], f["to"], f["port"], f["declared"]) for f in preset.feeds] == [(1, 0, "covariance_cleaned", False)]
    epo, cov = study.members
    assert epo["status"] == cov["status"] == "SUCCEEDED"
    assert epo["summary"]["covariance_source"] == "upstream" and epo["summary"]["upstream_window_verified"] is True
    assert epo["summary"]["upstream_provenance"]["covariance_cleaned"]["experiment_id"] == cov["experiment_id"]
    standalone, _ = W.run_experiment(qh, "epo", panel_spec=panel, params={}, seed=None)
    assert standalone.experiment_id != epo["experiment_id"], "a composed run is not the standalone run"
    assert standalone.summary["covariance_source"] != "upstream"


# ================================================================================== 6 joint analysis
SIGN_TABLE = [((0.3, 0.1), "AGREE_SIGN"), ((-0.3, -0.1), "AGREE_SIGN"), ((0.3, -0.1), "DISAGREE_SIGN"),
              ((0.3, 0.1, -0.05), "DISAGREE_SIGN"), ((-0.2, -0.4, -0.1), "AGREE_SIGN"), ((0.0, 0.0), "NO_SIGNAL")]


def _hand_verdict_failures(classify):
    bad = []
    for values, want in SIGN_TABLE:
        if classify(list(values), True)[0] != want:
            bad.append((values, want))
    if classify([0.3, -0.1], False)[0] != "VALUES_ONLY" or classify([0.3, 0.1], False)[0] != "VALUES_ONLY":
        bad.append("non-directional")
    if classify([], True)[0] != "NO_VALUE":
        bad.append("empty")
    return bad


def test_the_sign_check_catches_a_planted_wrong_classifier():
    assert _hand_verdict_failures(S._classify) == []
    assert _hand_verdict_failures(lambda v, d: ("AGREE_SIGN", "") if v else ("NO_VALUE", "")) != []     # sign-blind
    assert _hand_verdict_failures(lambda v, d: ("AGREE_SIGN", "") if all(x > 0 for x in v) else ("DISAGREE_SIGN", "")) != []
    assert _hand_verdict_failures(
        lambda v, d: S._classify(v, True) if v else ("NO_VALUE", "")) != [], "ignoring `directional` is caught"


@pytest.mark.parametrize("values,want", SIGN_TABLE)
def test_sign_verdicts_match_a_hand_table(reg, home, values, want):
    names = [_const(reg, f"zz_s{i}", f"fam{i}", v) for i, v in enumerate(values)]
    preset, study = _study(home, [{"engine": n} for n in names])
    c = study.joint["comparisons"]
    assert len(c) == 1 and c[0]["verdict"] == want and c[0]["directional"] is True
    lo, hi = min(values), max(values)
    assert c[0]["values"] == [{"engine": n, "experiment_id": m["experiment_id"], "value": v}
                              for n, m, v in zip(names, study.members, values)]
    assert (c[0]["min"], c[0]["max"], c[0]["spread"]) == (lo, hi, pytest.approx(hi - lo))
    assert c[0]["relative_spread"] == pytest.approx((hi - lo) / max(abs(lo), abs(hi), 1e-12))
    text = " ".join(study.joint["supported_conclusions"])
    if want == "DISAGREE_SIGN":
        assert "No supported conclusion about oos_sharpe_ann" in text and "disagree in sign" in text
    elif want == "AGREE_SIGN":
        assert re.search(rf"(from|across) {len(values)} ", text), text            # the count, not one fixed wording
    else:
        assert "is zero for every method" in text
    _check_partition(preset, study)


def test_a_non_directional_metric_gets_values_and_no_verdict(reg, home):
    for i, v in enumerate((0.3, -0.1)):
        _const(reg, f"zz_n{i}", f"fam{i}", v, key="oos_max_drawdown")
    _, study = _study(home, [{"engine": "zz_n0"}, {"engine": "zz_n1"}])
    c = study.joint["comparisons"][0]
    assert c["verdict"] == "VALUES_ONLY" and c["directional"] is False
    assert study.joint["supported_conclusions"] == [] and "agree" not in c["verdict"].lower()


def test_only_declaring_members_are_compared(reg, home):
    _const(reg, "zz_d1", "f1", 0.4)
    _const(reg, "zz_d2", "f2", 0.2)
    _const(reg, "zz_quiet", "f3", -0.9, declare=False)             # has the key in its summary but never declared it
    _, study = _study(home, [{"engine": "zz_d1"}, {"engine": "zz_d2"}, {"engine": "zz_quiet"}])
    c = study.joint["comparisons"][0]
    assert [v["engine"] for v in c["values"]] == ["zz_d1", "zz_d2"] and c["verdict"] == "AGREE_SIGN"
    assert any("zz_quiet" in q and "corroborates or contradicts" in q for q in study.joint["unanswered_questions"])
    _const(reg, "zz_solo", "f4", 0.5, key="oos_total_return")
    _, solo = _study(home, [{"engine": "zz_solo"}, {"engine": "zz_d1"}])
    assert solo.joint["comparisons"] == [] and any("nothing in this study is comparable" in q for q in solo.joint["unanswered_questions"])


def test_independent_members_count_as_independent_families(reg, home):
    """Control for the defect tests: three unrelated families on one panel are counted as three."""
    for i in range(3):
        _const(reg, f"zz_i{i}", f"fam{i}", 0.1 * (i + 1))
    _, study = _study(home, [{"engine": f"zz_i{i}"} for i in range(3)])
    assert study.joint["correlated_evidence"] == []
    assert re.search(r"(from|across) 3 ", " ".join(study.joint["supported_conclusions"]))


def _dep_engines(reg):
    _producer(reg, "zz_p", "fa", sharpe=0.5)
    _consumer(reg, "zz_c", "fb")


def test_dependent_members_are_recorded_as_correlated(reg, home):
    _dep_engines(reg)
    _, study = _study(home, [{"engine": "zz_p"}, {"engine": "zz_c"}])
    assert any({"zz_p", "zz_c"} <= set(c["engines"]) and c["reason"] for c in study.joint["correlated_evidence"])
    assert all(d["satisfied"] for d in study.joint["output_dependencies"])


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-1: when member B consumes member A's output, correlated_evidence says "
                                       "they 'cannot be counted as separate evidence', but the supported conclusion still "
                                       "reports 'agrees in sign across 2 methods from 2 families ... consistent evidence', "
                                       "counting the derived result as a second independent family")
def test_defect1_a_derived_result_is_not_counted_as_a_second_family(reg, home):
    _dep_engines(reg)
    _, study = _study(home, [{"engine": "zz_p"}, {"engine": "zz_c"}])
    assert study.joint["comparisons"][0]["verdict"] == "AGREE_SIGN"
    text = _units(study)
    assert "one line of evidence" in text and not MANY.search(text), text      # director ruling (a): one evidence unit


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-1b: in a chain A -> B -> C the report flags (A,B) and (B,C) but not (A,C), "
                                       "and still counts 3 families; C is derived from A through B")
def test_defect1_a_transitive_dependence_is_recorded_and_not_counted(reg, home):
    _producer(reg, "zz_p", "fa")

    def mid(panel, p, seed, cost, ctx):
        return EngineResult({"oos_sharpe_ann": 0.3}, {"frame2": ctx["upstream"]["frame"] * 2.0})

    def last(panel, p, seed, cost, ctx):
        return EngineResult({"oos_sharpe_ann": 0.2}, {})
    reg(_spec("zz_m", family="fm", produces=("frame2",), requires=("frame",), comparable=("oos_sharpe_ann",)), mid)
    reg(_spec("zz_l", family="fl", requires=("frame2",), comparable=("oos_sharpe_ann",)), last)
    _, study = _study(home, [{"engine": "zz_p"}, {"engine": "zz_m"}, {"engine": "zz_l"}])
    flagged = [set(c["engines"]) for c in study.joint["correlated_evidence"]]
    for pair in ({"zz_p", "zz_m"}, {"zz_m", "zz_l"}, {"zz_p", "zz_l"}):         # grouped or pairwise reporting both pass
        assert any(pair <= f for f in flagged), pair
    text = _units(study)
    assert "one line of evidence" in text and not MANY.search(text), text


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-2: the same engine run twice on one panel (two members differing only in "
                                       "parameters) is not listed in correlated_evidence and is counted as two methods: "
                                       "'agrees in sign across 3 methods from 2 families'")
def test_defect2_two_runs_of_one_engine_are_not_independent_methods(reg, home):
    _const(reg, "zz_x", "fx", 0.2)
    _const(reg, "zz_y", "fy", 0.3)
    preset, study = _study(home, [{"engine": "zz_x", "params": {"scale": 1.0}}, {"engine": "zz_x", "params": {"scale": 2.0}},
                                  {"engine": "zz_y"}])
    ids = [m["experiment_id"] for m in study.members]
    assert len(set(ids)) == 3 and len({m["panel_digest"] for m in study.members}) == 1     # distinct runs, one panel
    assert any("zz_x" in c["engines"] for c in study.joint["correlated_evidence"])
    text = _units(study)                                  # ruling (a): the two zz_x runs are ONE unit, so 2 units agree
    assert re.search(r"(from|across) 2 ", text) and not re.search(r"(from|across) ([3-9]|\d{2,}) ", text), text


@pytest.mark.xfail(strict=True, reason="T-035 DEFECT-5 (director ruling c): an exact zero has no sign, but (0, +0.4) is "
                                       "reported AGREE_SIGN 'across 2 methods from 2 families ... consistent evidence' "
                                       "and (0, 0, +0.4) as 3 methods from 3 families")
@pytest.mark.parametrize("values", [(0.0, 0.4), (0.0, 0.0, 0.4)])
def test_defect5_a_zero_is_not_a_sign_and_is_not_counted_as_agreement(reg, home, values):
    for i, v in enumerate(values):
        _const(reg, f"zz_z{i}", f"famz{i}", v)
    _, study = _study(home, [{"engine": f"zz_z{i}"} for i in range(len(values))])
    text = _units(study)
    assert study.joint["comparisons"][0]["verdict"] not in ("AGREE_SIGN", "DISAGREE_SIGN"), "a zero has no sign"
    assert "consistent evidence" not in text and not MANY.search(text), text


def test_a_real_study_agrees_with_the_sign_of_its_members_own_numbers(tmp_path):
    qh = QuantHome(tmp_path / "q")
    panel = {"kind": "synthetic", "seed": 7, "n_assets": 6, "n_sessions": 500, "pairs": 3, "pair_half_life": 8}
    preset, study = _study(qh, [{"engine": "pairs", "params": {"max_pairs": 3}},
                                {"engine": "frontier", "params": {"objective": "min_variance"}}], panel=panel, costs=COSTS)
    assert [m["status"] for m in study.members] == ["SUCCEEDED", "SUCCEEDED"]
    for c in study.joint["comparisons"]:
        stored = [qh.get(v["experiment_id"]).summary[c["metric"]] for v in c["values"]]       # numbers from the registry
        assert [v["value"] for v in c["values"]] == pytest.approx(stored)
        signs = np.sign(stored)                  # my own sign function; the zero rule is not taken from the engine
        pos, neg = int((signs > 0).sum()), int((signs < 0).sum())
        if not c["directional"]:
            assert c["verdict"] == "VALUES_ONLY", (c["metric"], stored)
        elif pos and neg:
            assert c["verdict"] == "DISAGREE_SIGN", (c["metric"], stored)
        elif not pos and not neg:
            assert c["verdict"] == "NO_SIGNAL", (c["metric"], stored)
        elif 0 in stored:
            pass                                 # mixed zero: governed by ruling (c), asserted only in the defect5 xfail
        else:
            assert c["verdict"] == "AGREE_SIGN", (c["metric"], stored)
    assert {m["engine"] for m in study.joint["methods_run"]} == {"pairs", "frontier"}
    _check_partition(preset, study)


def test_evidence_states_are_counted_never_raised(reg, home):
    _const(reg, "zz_e1", "f1", 0.1, evidence="SYNTHETIC_ONLY")
    _const(reg, "zz_e2", "f2", 0.1, evidence="SYNTHETIC_ONLY")
    _const(reg, "zz_e3", "f3", 0.1, evidence="IMPLEMENTED")
    _, study = _study(home, [{"engine": "zz_e1"}, {"engine": "zz_e2"}, {"engine": "zz_e3"}])
    assert study.joint["evidence_states"] == {"SYNTHETIC_ONLY": 2, "IMPLEMENTED": 1}
    text = json.dumps(study.joint).lower()
    for forbidden in ("score", "average", "confidence", "recommend"):
        assert f'"{forbidden}' not in text
    assert "investment validation is not validated" in " ".join(study.joint["rules"]).lower()


# ====================================================================================== pinned tags
def test_artifact_tags_are_pinned(reg, home):
    assert X.EXPERIMENT_VERSION == "quant-experiment/1" and S.PRESET_VERSION == "quant-preset/1"
    assert S.STUDY_VERSION == "quant-study/1" and S.JOINT_VERSION == "joint-analysis/1"
    _const(reg, "zz_t1", "f1", 0.1)
    preset, study = _study(home, [{"engine": "zz_t1"}])
    exp = home.get(study.members[0]["experiment_id"])
    assert (exp.version, preset.version, study.version, study.joint["version"]) == (
        "quant-experiment/1", "quant-preset/1", "quant-study/1", "joint-analysis/1")


def test_ids_follow_their_stated_formulae(reg, home, monkeypatch):
    _const(reg, "zz_t1", "f1", 0.1)
    preset, study = _study(home, [{"engine": "zz_t1"}])
    assert preset.preset_id == "qp_" + content_hash(["quant-preset/1", preset.name, preset.panel, preset.members,
                                                     preset.feeds, preset.costs, preset.seed])[:24]
    ids = [m["experiment_id"] for m in study.members]
    assert study.study_id == "qs_" + content_hash(["quant-study/1", "joint-analysis/1", preset.preset_id, ids])[:24]
    # a different joint-analysis version is a different study, never a silent rewrite of the old one
    with monkeypatch.context() as m:
        m.setattr(S, "JOINT_VERSION", "joint-analysis/2")
        assert S.study_id(preset, ids) != study.study_id
    # the same preset and members: the stored study, no second row
    again, new = S.run_study(home, preset)
    assert new is False and again.study_id == study.study_id and len(home.list_kind(S.QuantStudy)) == 1


# ======================================================================================== 7 docs/API.md
def _routes(app):
    from starlette.routing import Route
    out = []
    for r in app.routes:
        if isinstance(r, Route) and r.path.startswith("/api/v1/"):
            out += [(m, r.path) for m in sorted(r.methods - {"HEAD"})]
    return out


def _norm(text):
    return re.sub(r"\{[^}/]*\}", "{}", text)


def test_every_api_route_is_documented_as_read_or_write(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    routes = _routes(create_app(st, port=PORT, token="x"))
    assert len(routes) >= 50, "the route table was read"
    doc = (Path(__file__).resolve().parents[2] / "docs" / "API.md").read_text(encoding="utf-8").splitlines()
    split = next(i for i, ln in enumerate(doc) if ln.startswith("## Writes"))
    missing = []
    for method, path in routes:
        want = re.compile(re.escape(_norm(path)) + r"(?![A-Za-z0-9_/{.\-])")
        lines = [i for i, ln in enumerate(doc) if want.search(_norm(ln))]
        if method == "GET":
            ok = any(i < split for i in lines)
        else:
            ok = any(i > split and method in doc[i] for i in lines)
        if not ok:
            missing.append((method, path))
    assert missing == [], f"undocumented routes (T-025 D-2): {missing}"
    writes = [p for m, p in routes if m != "GET"]
    assert len(writes) == 13 and sum(1 for p in writes if p.startswith("/api/v1/actions/")) == 12


def test_write_action_names_match_the_session_list(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    routes = _routes(create_app(st, port=PORT, token="x"))
    actions = {p.rsplit("/", 1)[1] for m, p in routes if m == "POST" and p.startswith("/api/v1/actions/")} | {"save-layout"}
    assert actions == set(WRITE_ACTIONS)
    doc = (Path(__file__).resolve().parents[2] / "docs" / "API.md").read_text(encoding="utf-8")
    for a in actions - {"save-layout"}:
        assert f"/api/v1/actions/{a}`" in doc, a


# ================================================================================= 8 the quant routes
def test_the_quant_routes_preset_study_and_reads(reg, tmp_path):
    _producer(reg)
    _consumer(reg)
    _const(reg, "zz_k", "fk", 0.7)
    c, st = _client(tmp_path)
    body = {"name": "api", "panel": TOY_PANEL, "confirm": "RESEARCH_ONLY",
            "members": [{"engine": "zz_c"}, {"engine": "zz_p"}, {"engine": "zz_k"}, {"engine": "options"}],
            "feeds": [{"from": "zz_p", "to": "zz_c", "port": "frame"}]}
    for url, b in (("quant-preset-save", body), ("quant-study-run", {"preset_id": "qp_x", "confirm": "RESEARCH_ONLY"})):
        assert c.post(f"/api/v1/actions/{url}", json=b).status_code == 403
        assert c.post(f"/api/v1/actions/{url}", headers={**HDR, "x-egx-session": "no"}, json=b).status_code == 403
        assert c.post(f"/api/v1/actions/{url}", headers={**HDR, "origin": "http://evil.example"}, json=b).status_code == 403
        assert c.post(f"/api/v1/actions/{url}", headers=HDR, json={**b, "confirm": "yes"}).status_code == 422
    home = QuantHome(st.home / "quant_workbench")
    assert home.list() == [] and S.list_presets(home) == []
    # a refused preset records nothing and says why
    r = c.post("/api/v1/actions/quant-preset-save", headers=HDR,
               json={**body, "members": [{"engine": "zz_p", "params": {"scale": 99}}], "feeds": []}).json()["data"]
    assert r["ok"] is False and r["message"].startswith("Refused (nothing saved)") and "scale" in r["message"]
    r = c.post("/api/v1/actions/quant-preset-save", headers=HDR, json=body).json()["data"]
    assert r["ok"] and r["new"] and r["preset_id"].startswith("qp_")
    pid = r["preset_id"]
    assert c.post("/api/v1/actions/quant-preset-save", headers=HDR, json=body).json()["data"]["new"] is False
    assert [p["preset_id"] for p in c.get("/api/v1/quant/presets").json()["data"]["presets"]] == [pid]
    # the study: one refused member (options needs no panel) does not stop the others and is shown with its reason
    s = c.post("/api/v1/actions/quant-study-run", headers=HDR, json={"preset_id": pid, "confirm": "RESEARCH_ONLY"}).json()["data"]
    assert s["ok"] and s["new"] and s["study_id"].startswith("qs_") and "3 of 4 methods ran" in s["message"]
    status = {m["engine"]: m for m in s["members"]}
    assert status["options"]["status"] == "REFUSED" and "accepts panels" in status["options"]["error"]
    assert all(status[e]["status"] == "SUCCEEDED" for e in ("zz_c", "zz_p", "zz_k"))
    again = c.post("/api/v1/actions/quant-study-run", headers=HDR, json={"preset_id": pid, "confirm": "RESEARCH_ONLY"}).json()["data"]
    assert again["new"] is False and again["study_id"] == s["study_id"]
    missing = c.post("/api/v1/actions/quant-study-run", headers=HDR, json={"preset_id": "qp_nope", "confirm": "RESEARCH_ONLY"}).json()["data"]
    assert missing["ok"] is False and "no such preset" in missing["message"] and missing["study_id"] is None
    # reads: list, detail, versions pinned, nothing changes
    before = hashlib.sha256(home.db.read_bytes()).hexdigest()
    lst = c.get("/api/v1/quant/studies").json()["data"]["studies"]
    assert [x["study_id"] for x in lst] == [s["study_id"]] and lst[0]["n_run"] == 3 and lst[0]["n_not_run"] == 1
    det = c.get(f"/api/v1/quant/studies/{s['study_id']}").json()["data"]["study"]
    assert det["version"] == "quant-study/1" and det["joint"]["version"] == "joint-analysis/1"
    assert [m["engine"] for m in det["joint"]["methods_not_run"]] == ["options"]
    assert c.get("/api/v1/quant/studies/qs_nope").status_code == 404
    assert c.get("/api/v1/quant/presets").json()["data"]["presets"][0]["feeds"][0]["port"] == "frame"
    assert hashlib.sha256(home.db.read_bytes()).hexdigest() == before, "reading changes nothing"
    # the catalogue lists the toy engines too (it is the registry), and still reports nothing unavailable
    eng = c.get("/api/v1/quant/engines").json()["data"]
    assert {e["name"] for e in eng["engines"]} >= set(REAL) | {"zz_p", "zz_c", "zz_k"} and eng["unavailable"] == []
    assert all(e["capability"]["investment_validated"] == "NO" for e in eng["engines"] if e["name"] in REAL)   # other modules may register toy engines
    # an engine outside the panel it was offered is refused through quant-run with the accepted kinds named
    r = c.post("/api/v1/actions/quant-run", headers=HDR, json={"engine": "options", "panel": TOY_PANEL, "confirm": "RESEARCH_ONLY"}).json()["data"]
    assert r["ok"] is False and "accepts panels ['none']" in r["message"] and r["experiment_id"] is None
    r = c.post("/api/v1/actions/quant-run", headers=HDR, json={"engine": "no_such", "panel": TOY_PANEL, "confirm": "RESEARCH_ONLY"}).json()["data"]
    assert r["ok"] is False and "unknown engine" in r["message"]
