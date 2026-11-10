"""Home SCENARIO fee profiles (T-060): append-only versions in the home's store, resolution only with that store (fail
closed without it), shipped identities unchanged, and every edit changing the identity a deployment is checked against.
Isolated FIXTURE store; hand-calculated fees."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest

from egxlab import contracts as C
from egxlab.execution import definition as DEF
from egxlab.execution import fees as F
from egxlab.execution.rules import RuleBook

T1 = datetime(2026, 11, 9, 10, 0, tzinfo=timezone.utc)
T2 = datetime(2026, 11, 9, 11, 0, tzinfo=timezone.utc)
S = date(2026, 11, 10)
PID = "home-broker-a"
BASE = {"profile_id": PID, "label": "Broker A: 0.15% each side, minimum EGP 5", "currency": "EGP", "buy_rate": "0.0015",
        "sell_rate": "0.0015", "min_per_order": "5", "effective_from": "2026-11-01"}
RB = RuleBook([], allow_origins=frozenset({C.Origin.FIXTURE}))


def count(store) -> int:
    return len(store.query(F.UserFeeProfile))


# ---------------------------------------------------------------------------------------------------- saving


def test_save_versions_are_append_only_and_identical_saves_add_nothing(store):
    v1, new = F.save_user_fee_profile(store, BASE, saved_at=T1)
    assert new and v1.version == 1 and v1.record_id == f"{PID}@v1" and v1.origin == C.Origin.MANUAL
    again, new2 = F.save_user_fee_profile(store, dict(BASE), saved_at=T2)
    assert not new2 and again == v1 and count(store) == 1
    v2, new3 = F.save_user_fee_profile(store, {**BASE, "buy_rate": "0.002"}, saved_at=T2)
    assert new3 and v2.version == 2 and count(store) == 2
    assert store.get(F.UserFeeProfile, f"{PID}@v1") == v1                      # the earlier version is untouched
    assert [r.version for r in F.home_versions(store, PID)] == [1, 2]


def test_numbers_are_normalised_so_the_same_terms_are_the_same_version(store):
    F.save_user_fee_profile(store, BASE, saved_at=T1)
    _, new = F.save_user_fee_profile(store, {**BASE, "buy_rate": "0.00150", "min_per_order": "5.0"}, saved_at=T2)
    assert not new and count(store) == 1


@pytest.mark.parametrize("change, msg", [
    ({"profile_id": "broker-a"}, "home-"), ({"profile_id": "home-Broker"}, "home-"), ({"profile_id": "home-"}, "home-"),
    ({"buy_rate": "abc"}, "decimal"), ({"buy_rate": "1.5"}, "buy_rate"), ({"min_per_order": "-1"}, "min_per_order"),
    ({"max_per_order": "4"}, "max_per_order"), ({"effective_from": "1 Nov"}, "effective_from"), ({"label": "  "}, "label"),
    ({"kind": "flat_per_order"}, "takes only"), ({"status": "VERIFIED"}, "takes only"), ({"effective_from": None}, "effective_from"),
])
def test_invalid_profiles_are_refused_before_anything_is_written(store, change, msg):
    with pytest.raises(F.CostProfileError, match=msg):
        F.save_user_fee_profile(store, {**BASE, **change}, saved_at=T1)
    assert count(store) == 0


def test_a_naive_save_time_is_refused(store):
    with pytest.raises(ValueError):
        F.save_user_fee_profile(store, BASE, saved_at=datetime(2026, 11, 9, 10, 0))


# ------------------------------------------------------------------------------------------------- resolution


def test_a_home_profile_resolves_only_with_its_store_and_prices_from_the_latest_version(store):
    F.save_user_fee_profile(store, BASE, saved_at=T1)
    with pytest.raises(F.CostProfileError, match="visible only with its home's store"):
        F.get_profile(PID)
    with pytest.raises(F.CostProfileError):
        DEF.cost_identity(PID)
    p = F.get_profile(PID, store=store)
    assert (p.kind, p.status, p.version) == ("scenario", F.SCENARIO, "1") and p.label.startswith("SCENARIO")
    # 1,000 shares at EGP 10 = EGP 10,000 traded: 0.15 % = 15.00, above the EGP 5 minimum
    assert F.cost_model(PID, RB, store=store).costs("BUY", D(1000), D(10), S).total == D("15.0000")
    assert F.cost_model(PID, RB, store=store).costs("BUY", D(10), D(10), S).total == D(5)    # 0.15 floored at 5
    F.save_user_fee_profile(store, {**BASE, "buy_rate": "0.002"}, saved_at=T2)
    assert F.get_profile(PID, store=store).version == "2"
    assert F.cost_model(PID, RB, store=store).costs("BUY", D(1000), D(10), S).total == D("20.000")


def test_the_configured_profile_needs_the_store_too(store):
    @dataclass
    class Settings:
        cost_profile: str

    F.save_user_fee_profile(store, BASE, saved_at=T1)
    with pytest.raises(F.CostProfileError):
        F.cost_model_for(Settings(PID), RB)
    assert F.cost_model_for(Settings(PID), RB, store=store).profile.profile_id == PID


def test_shipped_profiles_are_unchanged_by_a_home_store(store):
    F.save_user_fee_profile(store, BASE, saved_at=T1)
    pinned = {"owner-flat-egp2": "1588fa03d2a13bf7", "rulebook": "db12f07acc478532", "egx-broker-schedule": "36a4a3bd1092614d"}
    for pid, digest in pinned.items():
        assert DEF.cost_identity(pid, store=store) == DEF.cost_identity(pid) == f"{pid}@{digest}"
    assert set(F.load_profiles(store=store)) == set(F.load_profiles()) | {PID}


# --------------------------------------------------------------------------------------------- binding to runs


def test_every_edit_changes_the_identity_and_an_older_evaluation_is_refused(store):
    F.save_user_fee_profile(store, BASE, saved_at=T1)
    body = {"version": DEF.DEFINITION_VERSION, "origin": C.Origin.FIXTURE.value,
            "execution": {"cost_profile": PID, "broker": None, "broker_plan": None, "knowledge": "recorded"}}
    ctx = DEF.scope_context(body)
    evaluated = DEF.rules_in_force(RB, S, ctx, cost_profile=PID, store=store)
    kw = dict(origin=C.Origin.FIXTURE, cost_profile=PID, broker=None, plan=None, rulebook=RB, on_date=S, store=store)
    assert DEF.deployment_problems(body, evaluated, **kw) == []
    before = DEF.cost_identity(PID, store=store)
    F.save_user_fee_profile(store, {**BASE, "min_per_order": "6"}, saved_at=T2)
    assert DEF.cost_identity(PID, store=store) != before
    problems = DEF.deployment_problems(body, evaluated, **kw)
    assert any(p.startswith("EXECUTION_RULES_CHANGED") and "COST_PROFILE" in p for p in problems)
    without_store = {k: v for k, v in kw.items() if k != "store"}
    with pytest.raises(F.CostProfileError):                       # a caller without the home cannot even check it
        DEF.deployment_problems(body, evaluated, **without_store)


def test_a_resave_of_identical_terms_keeps_the_identity(store):
    F.save_user_fee_profile(store, BASE, saved_at=T1)
    first = DEF.cost_identity(PID, store=store)
    F.save_user_fee_profile(store, BASE, saved_at=T2)
    assert DEF.cost_identity(PID, store=store) == first


# ------------------------------------------------------------------------------------- review fixes (T-060 review)


@pytest.mark.parametrize("given, stored", [("10", "10"), ("1E+1", "10"), ("100.00", "100"), ("0.0000001", "0.0000001")])
def test_review_2_numbers_are_stored_in_plain_notation(store, given, stored):
    rec, _ = F.save_user_fee_profile(store, {**BASE, "min_per_order": given}, saved_at=T1)
    assert rec.definition["min_per_order"] == stored
    assert not any("E" in rec.definition[k] for k in ("buy_rate", "sell_rate", "min_per_order"))


def test_review_3_currency_is_upper_cased_and_must_be_a_three_letter_code(store):
    rec, _ = F.save_user_fee_profile(store, {**BASE, "currency": " egp "}, saved_at=T1)
    assert rec.definition["currency"] == "EGP"
    _, new = F.save_user_fee_profile(store, BASE, saved_at=T2)           # the same terms: no new version
    assert not new
    for bad in ("EG", "EURO", "E1P", "£"):
        with pytest.raises(F.CostProfileError, match="currency"):
            F.save_user_fee_profile(store, {**BASE, "currency": bad}, saved_at=T2)


@pytest.mark.parametrize("cap", ["0", "0.00"])
def test_t061_a_zero_maximum_is_a_zero_cost_profile_and_is_refused(store, cap):
    """T-061 review (ESCALATE, ruled by the lead): buy 0.15 % capped at 0 charges nothing on every order, the same harm
    as a profile with no fee term. A maximum, when set, must be above zero."""
    with pytest.raises(F.CostProfileError, match="max_per_order must be above zero"):
        F.save_user_fee_profile(store, {**BASE, "min_per_order": None, "max_per_order": cap}, saved_at=T1)
    assert count(store) == 0


@pytest.mark.parametrize("terms", [
    {},                                                                    # no fee term at all
    {"buy_rate": "0", "sell_rate": "0", "min_per_order": "0", "fixed_per_order": "0"},
    {"max_per_order": "50"},                                               # a cap alone charges nothing
])
def test_review_1_a_zero_cost_home_profile_is_refused(store, terms):
    d = {k: v for k, v in BASE.items() if k not in F._CHARGING_KEYS} | terms
    with pytest.raises(F.CostProfileError, match="above zero"):
        F.save_user_fee_profile(store, d, saved_at=T1)
    assert count(store) == 0


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_numbers_are_refused(store, bad):
    with pytest.raises(F.CostProfileError, match="finite"):
        F.save_user_fee_profile(store, {**BASE, "buy_rate": bad}, saved_at=T1)


def test_minus_zero_is_zero_so_a_resave_adds_no_version(store):
    F.save_user_fee_profile(store, {**BASE, "fixed_per_order": "0"}, saved_at=T1)
    _, new = F.save_user_fee_profile(store, {**BASE, "fixed_per_order": "-0.00"}, saved_at=T2)
    assert not new and count(store) == 1


def test_a_copied_pin_does_not_recurse():
    import copy

    class S:
        def query(self, cls, **kw):
            return []

    pinned = F.pin_home_profiles(S())
    assert copy.copy(pinned).query(F.UserFeeProfile) == []


def test_review_6_the_id_is_at_most_52_characters(store):
    ok = "home-" + "a" * 47
    assert len(ok) == 52
    F.save_user_fee_profile(store, {**BASE, "profile_id": ok}, saved_at=T1)
    with pytest.raises(F.CostProfileError, match="52"):
        F.save_user_fee_profile(store, {**BASE, "profile_id": ok + "a"}, saved_at=T1)


def test_review_5_a_pinned_store_keeps_one_version_while_a_save_lands(store):
    F.save_user_fee_profile(store, BASE, saved_at=T1)
    pinned = F.pin_home_profiles(store)
    assert F.pin_home_profiles(pinned) is pinned and F.pin_home_profiles(None) is None
    ident = DEF.cost_identity(PID, store=pinned)
    F.save_user_fee_profile(store, {**BASE, "buy_rate": "0.002"}, saved_at=T2)
    assert F.get_profile(PID, store=pinned).version == "1" and DEF.cost_identity(PID, store=pinned) == ident
    assert F.get_profile(PID, store=store).version == "2"                 # the live store sees the new version
    assert pinned.query(C.MarketRuleVersion) == store.query(C.MarketRuleVersion)   # other reads pass through


# ------------------------------------------------------- every pricing or recording site passes the home store

import ast  # noqa: E402
from pathlib import Path  # noqa: E402

SRC = Path(__file__).resolve().parents[2] / "src" / "egxlab"
RESOLVERS = {"cost_model", "cost_model_for", "get_profile", "cost_identity", "rules_in_force", "deployment_problems",
             "_hypothesis"}          # pipeline.load_profiles is the risk-profile loader, not fees


@pytest.mark.parametrize("rel", ["pipeline.py", "research/runner.py", "research/loop.py"])
def test_every_profile_lookup_in_the_run_paths_passes_the_store(rel):
    """A home profile resolves only with its store, so a call site that forgets ``store`` would fail for home profiles
    (or, for a shipped id, silently skip the home). Each lookup in these run paths must pass one (T-060 review).
    Name-based: an aliased import or a ``store=None`` keyword would pass it, so the end-to-end research run below is the
    behavioural proof; the research loop resolves through its writer store, which the writer lock keeps from changing."""
    tree = ast.parse((SRC / rel).read_text(encoding="utf-8"))
    calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
            if name in RESOLVERS:
                passes = any(k.arg == "store" for k in node.keywords) or (name == "_hypothesis" and len(node.args) >= 3)
                calls.append((name, node.lineno, passes))
    assert calls, "the run path was read"
    assert [c for c in calls if not c[2]] == []
    # the deployment context built for strategy_binding carries the store too
    if rel == "pipeline.py":
        dicts = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "dict"
                 and any(k.arg == "cost_profile" for k in n.keywords)]
        assert dicts and all(any(k.arg == "store" for k in d.keywords) for d in dicts)


def test_a_research_run_prices_records_and_binds_one_home_profile_version(tmp_path, monkeypatch):
    """End to end on DEMO bars: a home profile resolves at every runner site (pricing, the recorded description, the
    comparison evidence identity, the rules in force); a site without the store would raise. A save made mid-run does
    not reach the run, which keeps the version it started with."""
    from egxlab import marketdata as md
    from egxlab.db.store import Store
    from egxlab.ingest.demo import build_demo
    from egxlab.research import runner as RN
    from tests.invariants.test_research_trials_complete import CFG, hyp

    p = tmp_path / "data.sqlite"
    with monkeypatch.context() as m:
        m.setattr(md, "utcnow", lambda: datetime(2019, 1, 1, tzinfo=timezone.utc))
        with Store.open(p) as s:
            build_demo(s, sessions=260)
    with Store.open(p) as s:
        F.save_user_fee_profile(s, BASE, saved_at=T1)
        v1 = DEF.cost_identity(PID, store=s)
        v1_desc = F.get_profile(PID, store=s).describe()

    real_pin = RN.pin_home_profiles

    def pin_then_save(store):                    # a v2 lands right after the run pins its view
        pinned = real_pin(store)
        with Store.open(p) as w:
            F.save_user_fee_profile(w, {**BASE, "buy_rate": "0.002"}, saved_at=T2)
        return pinned

    monkeypatch.setattr(RN, "pin_home_profiles", pin_then_save)
    with Store.open_readonly(p) as ro, Store.open(tmp_path / "trials.sqlite") as w:
        out = RN.run_hypothesis(ro, w, hyp(), config={**CFG, "continuous": True, "cost_profile": PID}, seed=3,
                                code_revision="test")
    errors = [(t.config.get("stage"), t.error) for t in out.trials if t.status == C.TrialStatus.ERROR]
    assert errors == [] and out.continuous is not None
    assert out.continuous.config["rules_in_force"]["COST_PROFILE"] == v1
    with Store.open_readonly(p) as ro:
        assert F.get_profile(PID, store=ro).version == "2"
        v2 = DEF.cost_identity(PID, store=ro)
    dumps = [t.model_dump_json() for t in out.trials]
    assert v2 != v1 and all(v2 not in d for d in dumps)        # the mid-run save reached no trial
    assert sum(v1 in d for d in dumps) >= 2                       # bound in the context evidence and the rules in force
    assert v1_desc["buy_rate"] == "0.0015" and all('"buy_rate":"0.002"' not in d for d in dumps)
