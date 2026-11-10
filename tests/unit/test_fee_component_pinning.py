"""T-063: a saved run pins the exact version of every fee component it priced with, and a later tariff revision cannot
change what an earlier run pinned. Synthetic REAL/VERIFIED rows (fake sha256 evidence) model a broker schedule whose cost
rows are told apart by ``component=`` (the shape of config/market_rules_public.csv's Thndr/EGX rows)."""
from __future__ import annotations

from datetime import date

import pytest

from egxlab import contracts as C
from egxlab.execution import definition as DEF
from egxlab.execution.fee_estimate import estimate, rule_identity
from egxlab.execution.rules import RuleBook, TradeContext

EVIDENCE = "https://example.invalid/tariff sha256:" + "a" * 64 + " retrieved 2026-11-10T00:00:00Z evidence:t063"
CTX = TradeContext(market="EGX", instrument="equity", currency="EGP", broker="thndr", plan="standard")


def rule(rid: str, rt: C.RuleType, scope: str, value: dict, eff: date, **kw) -> C.MarketRuleVersion:
    return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope=scope, value=value, effective_from=eff,
                               origin=C.Origin.REAL, verification=C.Verification.VERIFIED, primary_source=EVIDENCE, **kw)


def schedule() -> list[C.MarketRuleVersion]:
    d0 = date(2026, 8, 18)
    return [
        rule("brk-v1", C.RuleType.COMMISSION, "market=EGX;broker=thndr;plan=standard;component=brokerage",
             {"level": "order", "rate": "0.001", "fixed": "2"}, d0),
        rule("egx-v1", C.RuleType.EXCHANGE_FEE, "market=EGX;instrument=equity;component=EGX",
             {"rate": "0.0001", "max": "5000"}, date(2023, 9, 25)),
        rule("tax-v1", C.RuleType.TAX, "market=EGX;instrument=equity", {"rate": "0.0005"}, date(2026, 7, 29)),
    ]


@pytest.mark.invariant
def test_rule_schedule_run_pins_each_component_version():
    rb = RuleBook(schedule())
    pinned = DEF.rules_in_force(rb, date(2026, 11, 10), CTX, cost_profile="egx-broker-schedule")
    by_id = {r.rule_id: r for r in schedule()}
    assert pinned["COMMISSION:brokerage"] == rule_identity(by_id["brk-v1"])
    assert pinned["EXCHANGE_FEE:EGX"] == rule_identity(by_id["egx-v1"])
    # obligations of the profile with no usable version are pinned as UNKNOWN, never omitted
    assert pinned["EXCHANGE_FEE:MCDR"] == "UNKNOWN" and pinned["EXCHANGE_FEE:FRA"] == "UNKNOWN"
    assert pinned["EXCHANGE_FEE:IPF"] == "UNKNOWN"
    assert pinned["TAX"] == rule_identity(by_id["tax-v1"])   # the unnamed TAX row keeps its type-level key


@pytest.mark.invariant
def test_pinned_identities_match_the_estimate_lines():
    rules = schedule()
    pinned = DEF.rules_in_force(RuleBook(rules), date(2026, 11, 10), CTX, cost_profile="egx-broker-schedule")
    est = estimate(rules, side="BUY", executions=[("500", "10.00", date(2026, 11, 10))], broker="thndr", plan="standard")
    for c in est.components:
        if c.status == "VERIFIED":
            assert pinned[c.component] == c.versions[0].identity


@pytest.mark.invariant
def test_later_revision_cannot_change_an_earlier_run():
    run_day = date(2026, 11, 10)
    before = DEF.rules_in_force(RuleBook(schedule()), run_day, CTX, cost_profile="egx-broker-schedule")
    est_before = estimate(schedule(), side="BUY", executions=[("500", "10.00", run_day)], broker="thndr", plan="standard")
    revised = schedule() + [rule("brk-v2", C.RuleType.COMMISSION, "market=EGX;broker=thndr;plan=standard;component=brokerage",
                                 {"level": "order", "rate": "0.0015", "fixed": "2"}, date(2026, 12, 1))]
    after = DEF.rules_in_force(RuleBook(revised), run_day, CTX, cost_profile="egx-broker-schedule")
    est_after = estimate(revised, side="BUY", executions=[("500", "10.00", run_day)], broker="thndr", plan="standard")
    assert after == before
    assert est_after.identity == est_before.identity and est_after.usable_total == est_before.usable_total
    # on and after the revision's date the pinned brokerage version differs, so the deployment check refuses
    later = DEF.rules_in_force(RuleBook(revised), date(2026, 12, 1), CTX, cost_profile="egx-broker-schedule")
    assert later["COMMISSION:brokerage"] != before["COMMISSION:brokerage"]
    assert later["COMMISSION:brokerage"].startswith("brk-v2@")


@pytest.mark.invariant
def test_another_plans_optional_component_is_not_pinned():
    """Review F3: a named component that does not apply to the run's context and is not required is not part of the
    definition, so adding such a row later never refuses an earlier evaluation."""
    extra = rule("trader-extra", C.RuleType.EXCHANGE_FEE, "market=EGX;broker=thndr;plan=trader;component=platform",
                 {"level": "order", "fixed": "1"}, date(2026, 8, 18))
    before = DEF.rules_in_force(RuleBook(schedule()), date(2026, 11, 10), CTX, cost_profile="egx-broker-schedule")
    after = DEF.rules_in_force(RuleBook(schedule() + [extra]), date(2026, 11, 10), CTX, cost_profile="egx-broker-schedule")
    assert after == before and "EXCHANGE_FEE:platform" not in after


@pytest.mark.invariant
def test_a_backdated_correction_is_detected_never_absorbed():
    """A corrected version effective on or before the run day changes the recomputed identity, so deployment_problems
    reports EXECUTION_RULES_CHANGED against the identities the run stored; the stored run itself is never rewritten."""
    run_day = date(2026, 11, 10)
    stored = DEF.rules_in_force(RuleBook(schedule()), run_day, CTX, cost_profile="egx-broker-schedule")
    fix = rule("brk-v1b", C.RuleType.COMMISSION, "market=EGX;broker=thndr;plan=standard;component=brokerage",
               {"level": "order", "rate": "0.001", "min": "2"}, date(2026, 9, 1))
    now = DEF.rules_in_force(RuleBook(schedule() + [fix]), run_day, CTX, cost_profile="egx-broker-schedule")
    assert now["COMMISSION:brokerage"].startswith("brk-v1b@") and stored["COMMISSION:brokerage"].startswith("brk-v1@")


@pytest.mark.invariant
def test_profiles_that_do_not_price_from_rules_pin_no_component_keys():
    rb = RuleBook(schedule())
    flat = DEF.rules_in_force(rb, date(2026, 11, 10), CTX, cost_profile="owner-flat-egp2")
    assert not any(":" in k for k in flat)
    none = DEF.rules_in_force(rb, date(2026, 11, 10), CTX)
    assert not any(":" in k for k in none)


@pytest.mark.invariant
def test_unnamed_component_books_keep_their_previous_keys():
    """A book whose cost rows name no component (the demo shape) gains no component keys under the 'rulebook' profile,
    so identities of runs priced that way are unchanged."""
    rules = [C.MarketRuleVersion(rule_id=f"fx-{rt.value}", rule_type=rt, scope="EGX", value={"rate": "0.001"},
                                 effective_from=date(2026, 1, 1), origin=C.Origin.FIXTURE)
             for rt in (C.RuleType.COMMISSION, C.RuleType.EXCHANGE_FEE, C.RuleType.TAX)]
    rb = RuleBook(rules, allow_origins={C.Origin.FIXTURE})
    pinned = DEF.rules_in_force(rb, date(2026, 11, 10), CTX, cost_profile="rulebook")
    assert {k for k in pinned if k in ("COMMISSION", "EXCHANGE_FEE", "TAX")} == {"COMMISSION", "EXCHANGE_FEE", "TAX"}
    assert not any(":" in k for k in pinned)
