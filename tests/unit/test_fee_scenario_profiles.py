"""Scenario fee profiles (T-057): fixed + percentage of executed value by side, minimum and maximum per executed order,
versioned and dated, never a verified tariff. Hand-calculated expectations; no store, data or network."""
from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from egxlab import contracts as C
from egxlab.execution import fees as F
from egxlab.execution.definition import cost_identity
from egxlab.execution.rules import LAB_SCOPE, UnknownRule

S = date(2026, 11, 10)
BASE = dict(profile_id="t-scn", kind="scenario", status="SCENARIO", currency="EGP", version="1",
            effective_from="2026-11-01", label="SCENARIO: test profile (editable example, not a verified fee schedule)",
            provenance="test fixture")


def prof(**kw) -> F.FeeProfile:
    return F.FeeProfile.from_dict({**BASE, **kw})


def model(**kw) -> F.CostModel:
    return F.cost_model(prof(**kw), rulebook=None)  # type: ignore[arg-type]  # scenario never reads the RuleBook


# --------------------------------------------------------------------------------------------- the existing profiles


# sha16 of describe() for the three shipped profiles at base 492178b; must not move (saved definitions bind them)
PINNED = {"owner-flat-egp2": "1588fa03d2a13bf7", "rulebook": "db12f07acc478532",
          "egx-broker-schedule": "36a4a3bd1092614d"}   # measured on unchanged base code: stamp 20261109T135340326Z_fa0383


def test_existing_profiles_keep_their_identity():
    got = {pid: cost_identity(pid).split("@", 1)[1] for pid in PINNED}
    assert got == PINNED
    assert set(F.get_profile("owner-flat-egp2").describe()) == {
        "profile_id", "kind", "status", "label", "result_basis", "currency", "fixed_per_order", "required",
        "excluded", "provenance"}


# ------------------------------------------------------------------------------------------------------ validation


@pytest.mark.parametrize("kw, msg", [
    ({"status": "VERIFIED"}, "SCENARIO"), ({"status": "OWNER_MODEL"}, "SCENARIO"),
    ({"version": None}, "version"), ({"effective_from": None}, "effective_from"), ({"currency": None}, "currency"),
    ({"effective_from": "1 Nov"}, "effective_from"), ({"buy_rate": "-0.001"}, "buy_rate"), ({"sell_rate": "1"}, "sell_rate"),
    ({"fixed_per_order": "-1"}, "fixed_per_order"), ({"min_per_order": "5", "max_per_order": "4"}, "max_per_order"),
    ({"buy_rate": "abc"}, "buy_rate"),
])
def test_malformed_scenario_profiles_are_refused(kw, msg):
    with pytest.raises(F.CostProfileError, match=msg):
        prof(**kw)


def test_a_scenario_profile_describes_its_version_date_units_and_basis():
    d = prof(fixed_per_order="2", buy_rate="0.011", sell_rate="0.012", min_per_order="5", max_per_order="500").describe()
    assert d["status"] == "SCENARIO" and d["version"] == "1" and d["effective_from"] == "2026-11-01"
    assert (d["fixed_per_order"], d["buy_rate"], d["sell_rate"], d["min_per_order"], d["max_per_order"]) == (
        "2", "0.011", "0.012", "5", "500")
    assert "fraction of executed trade value" in d["units"]["buy_rate"] and d["units"]["fixed_per_order"].startswith("EGP")
    assert "not a verified" in d["label"]


# ------------------------------------------------------------------------------------------- hand-calculated fees


def test_percentage_fee_by_side():
    m = model(buy_rate="0.011", sell_rate="0.0125")
    # 100 shares at 10.00 = EGP 1,000 traded: buy 1.1% = 11.00, sell 1.25% = 12.50
    assert m.costs("BUY", D(100), D("10.00"), S).total == D("11.00")
    assert m.costs("SELL", D(100), D("10.00"), S).total == D("12.50")
    assert m.costs("BUY", D(100), D("10.00"), S).commission == D("11.00")


def test_fixed_plus_percentage_with_minimum_and_maximum():
    m = model(fixed_per_order="2", buy_rate="0.001", sell_rate="0.001", min_per_order="5", max_per_order="20")
    assert m.costs("BUY", D(100), D("10"), S).total == D(5)         # 2 + 1.00 = 3.00 -> floored at 5
    assert m.costs("BUY", D(1000), D("10"), S).total == D(12)       # 2 + 10.00 = 12.00
    assert m.costs("BUY", D(100000), D("10"), S).total == D(20)     # 2 + 1,000 -> capped at 20


def test_flat_scenarios_from_the_founder_examples():
    for pid, fee in (("scenario-flat-egp3", D(3)), ("scenario-flat-egp4", D(4))):
        p = F.get_profile(pid)
        assert p.kind == "scenario" and p.status == "SCENARIO"
        assert F.cost_model(p, None).costs("BUY", D(7), D("1.5"), S).total == fee  # type: ignore[arg-type]
    p = F.get_profile("scenario-pct-1.1")
    assert F.cost_model(p, None).costs("SELL", D(10), D(100), S).total == D(11)  # type: ignore[arg-type]
    assert all("not a verified" in F.get_profile(x).label
               for x in ("scenario-flat-egp3", "scenario-flat-egp4", "scenario-pct-1.1"))


def test_one_charge_per_executed_order_across_partial_fills_and_exact_attribution():
    m = model(fixed_per_order="2", buy_rate="0.011", min_per_order="5")
    ex = [(D(30), D("10.00"), S), (D(30), D("10.10"), S), (D(40), D("9.95"), date(2026, 11, 11))]
    oc = m.order_costs("BUY", ex)
    notional = D(30) * D("10.00") + D(30) * D("10.10") + D(40) * D("9.95")       # 300 + 303 + 398 = 1001
    assert notional == D("1001.00") and oc.total == D(2) + D("0.011") * notional  # 13.011
    assert oc.total == D("13.011")
    assert sum((e.total for e in oc.executions), D(0)) == oc.total
    assert len([x for x in oc.lines if x.kind == "charge"]) == 1
    # attributed incrementally: the first fill carries the charge of a 300-value order, 2 + 3.30 = 5.30 (above the 5 floor)
    assert oc.executions[0].total == D("5.30")


@pytest.mark.parametrize("kw", [
    {"fixed_per_order": "3"}, {"buy_rate": "0.011"}, {"fixed_per_order": "2", "buy_rate": "0.001", "min_per_order": "5"},
    {"fixed_per_order": "2", "buy_rate": "0.01", "max_per_order": "6"},
])
def test_review_1_replay_booking_fill_by_fill_charges_the_order_once(kw):
    """Replay books ``order_costs(prior + [fill]).executions[-1]`` at each fill (execution/replay.py). The parts booked
    that way must sum to the order's charge, and an earlier fill's part must not change when later fills arrive."""
    m = model(**kw)
    fills = [(D(10), D(10), S), (D(30), D(10), S), (D(25), D("10.40"), date(2026, 11, 11))]
    booked, prior_parts = D(0), []
    for k in range(1, len(fills) + 1):
        oc = m.order_costs("BUY", fills[:k])
        parts = [e.total for e in oc.executions]
        assert parts[:-1] == prior_parts and all(x >= 0 for x in parts)
        booked += parts[-1]
        prior_parts = parts
    assert booked == m.order_costs("BUY", fills).total


def test_attributions_sum_exactly_and_the_cap_binds_across_fills():
    m = model(fixed_per_order="1")
    oc = m.order_costs("SELL", [(D(1), D(1), S)] * 3)                 # EGP 1 over three equal fills: all on the first
    assert [e.total for e in oc.executions] == [D(1), D(0), D(0)] and oc.total == D(1)
    capped = model(buy_rate="0.01", max_per_order="6").order_costs("BUY", [(D(40), D(10), S), (D(40), D(10), S)])
    assert [e.total for e in capped.executions] == [D(4), D(2)] and capped.total == D(6)   # 4.00, then 8.00 -> cap 6
    zero = model(fixed_per_order="2").order_costs("BUY", [(D(5), D(0), S), (D(5), D(3), S)])  # zero-price fill
    assert [e.total for e in zero.executions] == [D(2), D(0)] and zero.total == D(2)


def test_no_execution_costs_nothing():
    oc = model(fixed_per_order="2", min_per_order="5").order_costs("BUY", [])
    assert oc.total == 0 and oc.lines == () and oc.rule_ids == ()


def test_scaled_scenario_multiplies_the_whole_order_fee():
    m = model(fixed_per_order="2", buy_rate="0.001", min_per_order="5").scaled(2.0)
    assert m.costs("BUY", D(100), D(10), S).total == D(10)               # 2 x max(2 + 1, 5)


# ---------------------------------------------------------------------------------- unknown terms block, not zero


def test_a_trade_before_the_effective_date_is_unknown():
    m = model(buy_rate="0.011")
    with pytest.raises(UnknownRule, match="effective"):
        m.costs("BUY", D(10), D(10), date(2026, 10, 31))
    oc = m.order_costs("BUY", [(D(10), D(10), date(2026, 10, 31))], strict=False)
    assert oc.total == 0 and oc.unknown == ("COMMISSION:scenario",)


def test_another_currency_is_unknown():
    m = model(buy_rate="0.011")
    usd = LAB_SCOPE.with_(currency="USD")
    with pytest.raises(UnknownRule, match="USD"):
        m.costs("BUY", D(10), D(10), S, usd)
    assert m.order_costs("BUY", [(D(10), D(10), S)], usd, strict=False).unknown == ("COMMISSION:scenario",)


# --------------------------------------------------------------------------------------------- binding to results


def test_every_edit_changes_the_identity_a_result_is_bound_to():
    base = C.content_hash(prof(buy_rate="0.011").describe())
    for kw in ({"buy_rate": "0.0111"}, {"version": "2"}, {"effective_from": "2026-11-02"}, {"min_per_order": "1"},
               {"sell_rate": "0.011"}, {"currency": "USD"}):
        assert C.content_hash(prof(**{"buy_rate": "0.011", **kw}).describe()) != base, kw
    assert F.ScenarioOrderFee(prof(buy_rate="0.011")).rule_id == "fee_profile:t-scn@1"


def test_definition_identity_uses_the_shipped_scenario_profile():
    pid, digest = cost_identity("scenario-pct-1.1").split("@", 1)
    assert pid == "scenario-pct-1.1" and len(digest) == 16


def test_the_quant_panel_simulator_still_refuses_a_scenario_profile():
    from egxlab.quant.costs import CostAssumptions, CostRefused

    with pytest.raises(CostRefused):
        CostAssumptions(fee_profile="scenario-pct-1.1").fee_per_order


def test_scenario_profiles_are_never_verified_evidence():
    assert all(p.status != C.Verification.VERIFIED.value for p in F.load_profiles().values())
