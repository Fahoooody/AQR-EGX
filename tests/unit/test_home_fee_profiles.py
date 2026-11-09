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
