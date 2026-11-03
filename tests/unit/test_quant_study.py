"""Presets, multi-method studies, composition and the joint analysis (DR-014).

The point of these tests is the *honesty* of the joint report, not that it produces a number: a study must record which
methods ran, which refused and why, which outputs fed which, where comparable metrics agree or disagree in sign, which
members are correlated evidence, and what therefore is and is not supported. Synthetic data only; no network.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import study as S
from egxlab.quant import workbench as W
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec

warnings.filterwarnings("ignore", category=DeprecationWarning)


def _home(tmp_path):
    return QuantHome(tmp_path / "quant")


PANEL = {"kind": "synthetic", "seed": 7, "n_assets": 6, "n_sessions": 500, "pairs": 3, "pair_half_life": 8}
COSTS = {"borrow_bps_annual": 300.0}


# ----------------------------------------------------------------------------------------------- presets
def test_preset_is_saved_once_and_reopens_with_its_members(tmp_path):
    home = _home(tmp_path)
    p, new = S.save_preset(home, name="two strategies", panel=PANEL, costs=COSTS,
                           members=[{"engine": "pairs", "params": {"max_pairs": 2}},
                                    {"engine": "frontier", "params": {"objective": "min_variance"}}])
    assert new is True and p.preset_id.startswith("qp_")
    again, new2 = S.save_preset(home, name="two strategies", panel=PANEL, costs=COSTS,
                                members=[{"engine": "pairs", "params": {"max_pairs": 2}},
                                         {"engine": "frontier", "params": {"objective": "min_variance"}}])
    assert new2 is False and again.preset_id == p.preset_id
    assert len(S.list_presets(home)) == 1
    reopened = home.get_kind(S.QuantPreset, p.preset_id)
    assert [m["engine"] for m in reopened.members] == ["pairs", "frontier"]
    # defaults are filled from the engine's own spec, so a preset is a complete definition
    assert reopened.members[1]["params"]["objective"] == "min_variance"
    assert "train_fraction" in reopened.members[0]["params"]


def test_a_preset_is_a_different_record_when_a_parameter_differs(tmp_path):
    home = _home(tmp_path)
    a, _ = S.save_preset(home, name="p", panel=PANEL, members=[{"engine": "frontier", "params": {}}])
    b, _ = S.save_preset(home, name="p", panel=PANEL,
                         members=[{"engine": "frontier", "params": {"objective": "max_sharpe"}}])
    assert a.preset_id != b.preset_id


def test_a_preset_refuses_an_unknown_engine_and_an_unknown_parameter(tmp_path):
    home = _home(tmp_path)
    with pytest.raises(ValueError, match="unknown engine"):
        S.save_preset(home, name="x", panel=PANEL, members=[{"engine": "no_such_engine"}])
    with pytest.raises(ValueError, match="unknown parameter"):
        S.save_preset(home, name="x", panel=PANEL,
                      members=[{"engine": "frontier", "params": {"not_a_param": 1}}])
    with pytest.raises(ValueError, match="name"):
        S.save_preset(home, name="", panel=PANEL, members=[{"engine": "frontier"}])
    with pytest.raises(ValueError, match="1 to"):
        S.save_preset(home, name="x", panel=PANEL, members=[])
    assert S.list_presets(home) == []


def test_a_preset_refuses_an_unbuildable_panel(tmp_path):
    home = _home(tmp_path)
    with pytest.raises(ValueError):
        S.save_preset(home, name="x", panel={"kind": "synthetic", "n_assets": 4},   # no seed
                      members=[{"engine": "frontier"}])
    with pytest.raises(ValueError, match="unknown panel kind"):
        S.save_preset(home, name="x", panel={"kind": "magic"}, members=[{"engine": "frontier"}])


# ----------------------------------------------------------------------------------------------- composition contracts
def _spec(name, *, produces=(), requires=(), comparable=(), family="test"):
    return EngineSpec(name=name, version="t/1", title=name, summary="", panel_kinds=("synthetic",),
                      params=(ParamSpec("scale", "float", 1.0, "a scale", 0.1, 10.0),), uses_costs=False,
                      limitations=(), capability={"backend_complete": "YES"}, family=family, produces=produces,
                      requires=requires, comparable=comparable, needs_context=bool(requires))


@pytest.fixture
def ported_engines():
    """Two throwaway engines with a real produces/requires port, registered only for the duration of one test."""
    made = []

    def add(spec, fn):
        W.register(spec)(fn)          # the real registration path, so its contract checks apply
        made.append(spec.name)

    def producer(panel, p, seed, cost):
        n = len(panel.sessions)
        return EngineResult({"oos_sharpe_ann": 0.5 * p["scale"], "n": n},
                            {"frame": pd.DataFrame({"v": np.arange(3, dtype=float) * p["scale"]})})

    def consumer(panel, p, seed, cost, ctx):
        up = ctx["upstream"]["frame"]
        return EngineResult({"oos_sharpe_ann": -0.5 * p["scale"] * float(up["v"].sum()),
                             "consumed_rows": int(len(up))}, {})

    add(_spec("zz_producer", produces=("frame",), comparable=("oos_sharpe_ann",)), producer)
    add(_spec("zz_consumer", requires=("frame",), comparable=("oos_sharpe_ann",)), consumer)
    yield
    for name in made:
        W.ENGINES.pop(name, None)


def test_a_declared_port_is_actually_fed_to_the_consumer(ported_engines, tmp_path):
    home = _home(tmp_path)
    preset, _ = S.save_preset(home, name="composed", panel={"kind": "synthetic", "seed": 3, "n_assets": 3,
                                                            "n_sessions": 60},
                              members=[{"engine": "zz_consumer", "params": {"scale": 2.0}},
                                       {"engine": "zz_producer", "params": {"scale": 3.0}}],
                              feeds=[{"from": "zz_producer", "to": "zz_consumer", "port": "frame"}])
    assert [(f["from"], f["to"], f["port"]) for f in preset.feeds] == [(1, 0, "frame")]
    study, _ = S.run_study(home, preset)
    # the consumer ran second and received the producer's frame (3 rows), which its summary proves
    cons = next(m for m in study.members if m["engine"] == "zz_consumer")
    prod = next(m for m in study.members if m["engine"] == "zz_producer")
    assert cons["status"] == "SUCCEEDED" and prod["status"] == "SUCCEEDED"
    assert cons["summary"]["consumed_rows"] == 3
    dep = study.joint["output_dependencies"][0]
    assert dep["port"] == "frame" and dep["satisfied"] is True and dep["declared"] is True
    # the dependency is also recorded as correlated evidence: the two results share their inputs
    assert any("consumes" in c["reason"] for c in study.joint["correlated_evidence"])


def test_a_member_related_to_the_producer_only_through_a_bridge_is_one_unit(tmp_path):
    """Ruling (a'): P (family fa) feeds C (fb) through a port; D (fb) shares only C's family. Links are unioned
    transitively, so P, C and D are ONE evidence unit and the conclusion says one line of evidence. The rule can only
    under-count independent evidence, never overclaim."""
    home = _home(tmp_path)
    names = []

    def add(spec, fn):
        W.register(spec)(fn)
        names.append(spec.name)

    def producer(panel, p, seed, cost):
        return EngineResult({"oos_sharpe_ann": 0.4}, {"frame": pd.DataFrame({"v": [1.0, 2.0, 3.0]})})

    def consumer(panel, p, seed, cost, ctx):
        return EngineResult({"oos_sharpe_ann": 0.3}, {})

    def other(panel, p, seed, cost):
        return EngineResult({"oos_sharpe_ann": 0.2}, {})
    try:
        add(_spec("zz_bp", produces=("frame",), comparable=("oos_sharpe_ann",), family="fa"), producer)
        add(_spec("zz_bc", requires=("frame",), comparable=("oos_sharpe_ann",), family="fb"), consumer)
        add(_spec("zz_bd", comparable=("oos_sharpe_ann",), family="fb"), other)
        preset, _ = S.save_preset(home, name="bridge", panel={"kind": "synthetic", "seed": 2, "n_assets": 3,
                                                              "n_sessions": 40},
                                  members=[{"engine": "zz_bp"}, {"engine": "zz_bc"}, {"engine": "zz_bd"}],
                                  feeds=[{"from": "zz_bp", "to": "zz_bc", "port": "frame"}])
        study, _ = S.run_study(home, preset)
    finally:
        for n in names:
            W.ENGINES.pop(n, None)
    assert [m["status"] for m in study.members] == ["SUCCEEDED"] * 3
    assert [u["members"] for u in study.joint["evidence_units"]] == [[0, 1, 2]]
    text = " ".join(study.joint["supported_conclusions"])
    assert "one line of evidence" in text and "independent evidence units" not in text, text


def test_the_same_consumer_with_a_different_upstream_is_a_different_experiment(ported_engines, tmp_path):
    home = _home(tmp_path)
    panel = {"kind": "synthetic", "seed": 3, "n_assets": 3, "n_sessions": 60}
    ids = []
    for scale in (3.0, 4.0):
        preset, _ = S.save_preset(home, name=f"c{scale}", panel=panel,
                                  members=[{"engine": "zz_consumer", "params": {"scale": 2.0}},
                                           {"engine": "zz_producer", "params": {"scale": scale}}],
                                  feeds=[{"from": "zz_producer", "to": "zz_consumer", "port": "frame"}])
        study, _ = S.run_study(home, preset)
        ids.append(next(m["experiment_id"] for m in study.members if m["engine"] == "zz_consumer"))
    assert ids[0] != ids[1], "a consumer fed a different upstream must not reuse the earlier experiment"


def test_a_missing_upstream_is_recorded_as_not_run_not_guessed(ported_engines, tmp_path):
    home = _home(tmp_path)
    preset, _ = S.save_preset(home, name="orphan", panel={"kind": "synthetic", "seed": 3, "n_assets": 3,
                                                          "n_sessions": 60},
                              members=[{"engine": "zz_consumer"}])
    study, _ = S.run_study(home, preset)
    assert study.members[0]["status"] == "NOT_RUN"
    assert "upstream" in (study.members[0]["error"] or "")
    assert study.joint["methods_run"] == []
    assert any("unanswered" in q for q in study.joint["unanswered_questions"])


def test_a_cycle_in_the_feeds_is_refused():
    members = [{"index": 0, "engine": "a"}, {"index": 1, "engine": "b"}]
    with pytest.raises(ValueError, match="cycle"):
        S._topological_order(members, [{"from": 0, "to": 1, "port": "p"}, {"from": 1, "to": 0, "port": "p"}])


def test_a_feed_naming_a_port_nobody_produces_is_refused(tmp_path):
    home = _home(tmp_path)
    with pytest.raises(ValueError, match="does not produce"):
        S.save_preset(home, name="bad", panel=PANEL, members=[{"engine": "pairs"}, {"engine": "frontier"}],
                      feeds=[{"from": 0, "to": 1, "port": "no_such_port"}])


# ----------------------------------------------------------------------------------------------- the study run
def test_a_study_saves_every_member_as_its_own_experiment(tmp_path):
    home = _home(tmp_path)
    preset, _ = S.save_preset(home, name="two", panel=PANEL, costs=COSTS,
                              members=[{"engine": "pairs", "params": {"max_pairs": 2}},
                                       {"engine": "frontier", "params": {"objective": "min_variance"}}])
    study, new = S.run_study(home, preset)
    assert new is True and study.study_id.startswith("qs_")
    assert [m["status"] for m in study.members] == ["SUCCEEDED", "SUCCEEDED"]
    stored = home.list()
    for m in study.members:
        assert any(r.experiment_id == m["experiment_id"] for r in stored), "each member is a real saved experiment"
    assert len(stored) == 2


def test_a_study_is_idempotent_for_the_same_preset(tmp_path):
    home = _home(tmp_path)
    preset, _ = S.save_preset(home, name="two", panel=PANEL, costs=COSTS,
                              members=[{"engine": "pairs"}, {"engine": "frontier"}])
    a, new1 = S.run_study(home, preset)
    b, new2 = S.run_study(home, preset)
    assert new1 is True and new2 is False and a.study_id == b.study_id
    assert len(home.list_kind(S.QuantStudy)) == 1


def test_every_member_is_recorded_on_the_same_panel(tmp_path):
    home = _home(tmp_path)
    preset, _ = S.save_preset(home, name="two", panel=PANEL, costs=COSTS,
                              members=[{"engine": "pairs"}, {"engine": "frontier"}])
    study, _ = S.run_study(home, preset)
    assert study.joint["panel"]["consistent"] is True
    assert len(study.joint["panel"]["digests"]) == 1
    assert study.joint["panel"]["origin"] == "SYNTHETIC"


def test_comparable_metrics_are_compared_and_classified(tmp_path):
    home = _home(tmp_path)
    preset, _ = S.save_preset(home, name="cmp", panel=PANEL, costs=COSTS,
                              members=[{"engine": "pairs", "params": {"max_pairs": 3}},
                                       {"engine": "frontier", "params": {"objective": "min_variance"}}])
    study, _ = S.run_study(home, preset)
    cmp = {c["metric"]: c for c in study.joint["comparisons"]}
    assert "oos_sharpe_ann" in cmp and "oos_max_drawdown" in cmp
    # only metrics both engines declare comparable are compared: momentum's absent keys never appear
    declared = set(W.load_engines()["pairs"][0].comparable) & set(W.load_engines()["frontier"][0].comparable)
    assert set(cmp) <= declared
    sharpe = cmp["oos_sharpe_ann"]
    assert sharpe["directional"] is True
    assert sharpe["verdict"] in ("AGREE_SIGN", "DISAGREE_SIGN", "NO_SIGNAL")
    assert sharpe["families"] == ["portfolio", "strategy"] and sharpe["alternatives"] is False
    # a non-directional metric gets values only, never an agreement verdict
    assert cmp["oos_max_drawdown"]["directional"] is False
    assert cmp["oos_max_drawdown"]["verdict"] == "VALUES_ONLY"


def test_a_disagreement_in_sign_is_reported_as_a_finding_not_a_tie(tmp_path):
    """Two engines are made to report opposite signs; the report must say no conclusion is supported."""
    home = _home(tmp_path)
    spec_a = _spec("zz_up", comparable=("oos_sharpe_ann",), family="a")
    spec_b = _spec("zz_down", comparable=("oos_sharpe_ann",), family="b")
    W.ENGINES["zz_up"] = (spec_a, lambda panel, p, seed, cost: EngineResult({"oos_sharpe_ann": 0.4}, {}))
    W.ENGINES["zz_down"] = (spec_b, lambda panel, p, seed, cost: EngineResult({"oos_sharpe_ann": -0.4}, {}))
    try:
        preset, _ = S.save_preset(home, name="split", panel={"kind": "synthetic", "seed": 2, "n_assets": 3,
                                                             "n_sessions": 40},
                                  members=[{"engine": "zz_up"}, {"engine": "zz_down"}])
        study, _ = S.run_study(home, preset)
        c = study.joint["comparisons"][0]
        assert c["verdict"] == "DISAGREE_SIGN"
        assert any("No supported conclusion" in s and "disagree in sign" in s
                   for s in study.joint["supported_conclusions"])
    finally:
        W.ENGINES.pop("zz_up", None)
        W.ENGINES.pop("zz_down", None)


def test_members_of_one_family_are_called_correlated_evidence_not_confirmation(tmp_path):
    home = _home(tmp_path)
    for name in ("zz_a1", "zz_a2"):
        W.ENGINES[name] = (_spec(name, comparable=("oos_sharpe_ann",), family="same"),
                           lambda panel, p, seed, cost: EngineResult({"oos_sharpe_ann": 0.3}, {}))
    try:
        preset, _ = S.save_preset(home, name="fam", panel={"kind": "synthetic", "seed": 2, "n_assets": 3,
                                                           "n_sessions": 40},
                                  members=[{"engine": "zz_a1"}, {"engine": "zz_a2"}])
        study, _ = S.run_study(home, preset)
        assert study.joint["comparisons"][0]["verdict"] == "AGREE_SIGN"
        assert study.joint["comparisons"][0]["alternatives"] is True
        assert any("same method family" in c["reason"] for c in study.joint["correlated_evidence"])
        assert any("one line of evidence reported twice" in s for s in study.joint["supported_conclusions"])
    finally:
        for name in ("zz_a1", "zz_a2"):
            W.ENGINES.pop(name, None)


def test_a_refused_member_does_not_stop_the_study_and_leaves_a_question_open(tmp_path):
    home = _home(tmp_path)
    # pairs refuses without a stated borrow assumption; frontier still runs
    preset, _ = S.save_preset(home, name="half", panel=PANEL, costs=None,
                              members=[{"engine": "pairs"}, {"engine": "frontier"}])
    study, _ = S.run_study(home, preset)
    statuses = {m["engine"]: m["status"] for m in study.members}
    assert statuses == {"pairs": "REFUSED", "frontier": "SUCCEEDED"}
    not_run = study.joint["methods_not_run"]
    assert [m["engine"] for m in not_run] == ["pairs"]
    assert "borrow" in (not_run[0]["reason"] or "")
    assert any("unanswered" in q and "pairs" in q for q in study.joint["unanswered_questions"])


def test_no_shared_comparable_metric_is_stated_as_no_comparison(tmp_path):
    home = _home(tmp_path)
    preset, _ = S.save_preset(home, name="incomparable", panel=PANEL,
                              members=[{"engine": "montecarlo"}, {"engine": "factors"}])
    study, _ = S.run_study(home, preset)
    if len(study.joint["methods_run"]) >= 2:
        assert study.joint["comparisons"] == []
        assert any("nothing in this study is comparable" in q for q in study.joint["unanswered_questions"])


def test_the_joint_report_never_emits_a_score_or_an_average(tmp_path):
    home = _home(tmp_path)
    preset, _ = S.save_preset(home, name="two", panel=PANEL, costs=COSTS,
                              members=[{"engine": "pairs"}, {"engine": "frontier"}])
    study, _ = S.run_study(home, preset)
    text = str(study.joint).lower()
    for forbidden in ("confidence_score", "overall_score", "buy_signal", "recommendation", "average_score"):
        assert forbidden not in text
    assert study.joint["version"] == S.JOINT_VERSION
    assert study.joint["evidence_states"]           # each member's strongest claim is carried through
    assert "investment validation is not validated" in " ".join(study.joint["rules"]).lower()


def test_topological_order_keeps_the_preset_order_when_nothing_depends(tmp_path):
    members = [{"index": 0, "engine": "a"}, {"index": 1, "engine": "b"}, {"index": 2, "engine": "c"}]
    assert S._topological_order(members, []) == [0, 1, 2]
    assert S._topological_order(members, [{"from": 2, "to": 0, "port": "p"}]) == [1, 2, 0]
