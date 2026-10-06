"""Broker fee-schedule gates (milestone-4 review findings 1 and 3).

Every rule version here is a synthetic FIXTURE built in the test: the component rates are the published
facts recorded in docs/handoff/review_m4/published_fee_facts.csv, used as TEST VALUES ONLY. Nothing here is
evidence of a real EGX/broker tariff, admits a rule, or settles an effective date (the brokerage-formula
contradiction and the stamp-duty effective-date question stay open). Expected amounts are hand-computed.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal as Dec

import pytest

from egxlab import contracts as C
from egxlab.execution import fees
from egxlab.execution.rules import LAB_SCOPE, AmbiguousRule, RuleBook, UnknownRule, reconcile
from tests.invariants.test_fee_schedule import EVIDENCE, FX, ROOT, rule

R = C.RuleType
ON = date(2026, 10, 5)
CTX = LAB_SCOPE.with_(broker="thndr", plan="standard", currency="EGP")      # plan is a test assumption
PROFILE = fees.get_profile("egx-broker-schedule")
ONE = [(Dec(100), Dec("50.00"), ON)]                                          # EGP 5,000 in one execution
TWO = [(Dec(50), Dec("50.00"), ON), (Dec(50), Dec("50.00"), ON)]               # the same order in two executions


def schedule(*, fra: dict | None | bool = True, ipf_spelling: str = "risk_insurance", extra=(), real: bool = False) -> RuleBook:
    """FIXTURE schedule from published_fee_facts.csv (stamp_duty_standard as TAX). ``fra=None`` drops FRA."""
    kw = dict(origin=C.Origin.REAL, verification=C.Verification.VERIFIED, primary_source=EVIDENCE) if real else {}
    fra_value = {"level": "execution", "rate": "0.00005", "min": "1", "max": "250"} if fra is True else fra
    rows = [rule("fx-brokerage", R.COMMISSION, {"level": "order", "rate": "0.001", "fixed": "2", "min": "0"},
                 scope="market=EGX;broker=thndr;plan=standard;component=brokerage", **kw),
            rule("fx-egx", R.EXCHANGE_FEE, {"level": "order", "rate": "0.0001", "min": "0", "max": "5000"},
                 scope="market=EGX;component=EGX", **kw),
            rule("fx-mcdr", R.EXCHANGE_FEE, {"level": "order", "rate": "0.0001", "min": "0", "max": "5000"},
                 scope="market=EGX;component=MCDR", **kw),
            rule(f"fx-{ipf_spelling}", R.EXCHANGE_FEE, {"level": "order", "rate": "0.00005", "min": "0", "max": "5000"},
                 scope=f"market=EGX;component={ipf_spelling}", **kw),
            rule("fx-stamp", R.TAX, {"level": "order", "rate": "0.0005"}, **kw)]
    if fra_value is not None:
        rows.append(rule("fx-fra", R.EXCHANGE_FEE, fra_value, scope="market=EGX;component=FRA", **kw))
    return RuleBook(rows + list(extra), allow_origins=frozenset({C.Origin.REAL}) if real else FX)


# ----------------------------------------------------------------------------- finding 1: mandatory gate
@pytest.mark.parametrize("real", [False, True], ids=["fixture", "real-verified-synthetic"])
def test_fra_removed_strict_raises_via_rulebook(real):
    rb = schedule(fra=None, real=real)
    with pytest.raises(UnknownRule, match="component=FRA"):
        rb.costs("BUY", Dec(100), Dec("50.00"), ON, CTX, required=PROFILE.required)
    with pytest.raises(UnknownRule, match="component=FRA"):
        rb.order_costs("BUY", TWO, CTX, required=PROFILE.required)
    # non-strict: listed, costed at zero, never silent (7.00 + 0.50 + 0.50 + 0.25 + 2.50 = 10.75)
    cb = rb.costs("BUY", Dec(100), Dec("50.00"), ON, CTX, strict=False, required=PROFILE.required)
    assert cb.unknown == ("EXCHANGE_FEE:FRA",) and cb.total == Dec("10.75")


def test_fra_removed_strict_raises_via_cost_model():
    model = fees.cost_model("egx-broker-schedule", schedule(fra=None))
    assert isinstance(model, fees.RuleScheduleFee)
    with pytest.raises(UnknownRule, match="component=FRA"):
        model.costs("BUY", Dec(100), Dec("50.00"), ON, CTX)
    with pytest.raises(UnknownRule, match="component=FRA"):
        model.order_costs("BUY", ONE, CTX)
    with pytest.raises(UnknownRule, match="component=FRA"):
        fees.round_trip(model, Dec(100), Dec("50.00"), ON, CTX)
    # an FRA row for another scope does not satisfy the obligation either
    other = schedule(fra=None, extra=[rule("fx-fra-x", R.EXCHANGE_FEE, {"level": "execution", "rate": "0.00005"},
                                           scope="market=XYZ;component=FRA")])
    with pytest.raises(UnknownRule, match="component=FRA"):
        fees.cost_model("egx-broker-schedule", other).costs("BUY", Dec(100), Dec("50.00"), ON, CTX)


def test_exemption_is_an_explicit_zero_rule_not_an_absent_row():
    model = fees.cost_model("egx-broker-schedule", schedule(fra={"level": "execution", "rate": "0"}))
    cb = model.costs("BUY", Dec(100), Dec("50.00"), ON, CTX)
    assert cb.unknown == () and cb.total == Dec("10.75")
    assert [(x.component, x.amount) for x in cb.lines if x.component == "EXCHANGE_FEE:FRA"] == [("EXCHANGE_FEE:FRA", Dec("0.00"))]


# ------------------------------------------------------------------------------- alias IPF = risk_insurance
def test_ipf_and_risk_insurance_both_applicable_rejected():
    dup = rule("fx-IPF", R.EXCHANGE_FEE, {"level": "order", "rate": "0.00005"}, scope="market=EGX;component=IPF")
    rb = schedule(extra=[dup])
    for comp in ("IPF", "risk_insurance"):
        with pytest.raises(AmbiguousRule, match="duplicate obligation component=IPF"):
            rb.get(R.EXCHANGE_FEE, ON, CTX, component=comp)
    with pytest.raises(AmbiguousRule, match="duplicate obligation"):
        fees.cost_model("egx-broker-schedule", rb).costs("BUY", Dec(100), Dec("50.00"), ON, CTX)
    with pytest.raises(AmbiguousRule, match="duplicate obligation"):          # default type-level requirement too
        rb.costs("BUY", Dec(100), Dec("50.00"), ON, CTX)
    # non-strict: listed once under the canonical label, never charged (let alone twice)
    oc = rb.order_costs("BUY", ONE, CTX, strict=False, required=PROFILE.required)
    assert oc.unknown == ("EXCHANGE_FEE:IPF",)
    assert not any(x.component in ("EXCHANGE_FEE:IPF", "EXCHANGE_FEE:risk_insurance") for x in oc.lines)
    assert oc.total == Dec("11.50")                                           # 11.75 - 0.25 (the blocked IPF), not 12.00


def test_requirement_satisfied_across_spellings():
    for spelling in ("risk_insurance", "IPF"):
        rb = schedule(ipf_spelling=spelling)
        for req in ("EXCHANGE_FEE:IPF", "EXCHANGE_FEE:risk_insurance"):
            cb = rb.costs("BUY", Dec(100), Dec("50.00"), ON, CTX, required=("COMMISSION:brokerage", "EXCHANGE_FEE:FRA", req))
            assert cb.unknown == () and cb.total == Dec("11.75")
            ipf = [x for x in cb.lines if x.rule_type == R.EXCHANGE_FEE and x.rule_id == f"fx-{spelling}"]
            assert [(x.component, x.amount) for x in ipf] == [("EXCHANGE_FEE:IPF", Dec("0.25"))]   # canonical label, once
    # an undecided (unverified) row under the other spelling cannot be ruled out as a duplicate: blocks
    pending = rule("pub-ipf", R.EXCHANGE_FEE, {"rate": "0.00005"}, scope="market=EGX;component=IPF", origin=C.Origin.REAL)
    rb = schedule(real=True, extra=[pending])
    with pytest.raises(UnknownRule, match="alias spelling IPF is undecided"):
        rb.costs("BUY", Dec(100), Dec("50.00"), ON, CTX, required=PROFILE.required)


# ------------------------------------------------------------------------------- broker / plan context
@pytest.mark.parametrize("ctx, missing", [(LAB_SCOPE, "broker, plan"), (CTX.with_(plan=None), "plan"),
                                          (CTX.with_(broker=None), "broker")])
def test_missing_broker_or_plan_context_blocks_via_rule_schedule_fee(ctx, missing):
    model = fees.cost_model("egx-broker-schedule", schedule())
    with pytest.raises(UnknownRule, match=f"needs {missing} from owner settings"):
        model.costs("BUY", Dec(100), Dec("50.00"), ON, ctx)
    with pytest.raises(UnknownRule, match=f"needs {missing} from owner settings"):
        model.order_costs("BUY", ONE, ctx, strict=False)                      # checked first, even non-strict
    with pytest.raises(UnknownRule, match="needs broker, plan"):
        model.costs("BUY", Dec(100), Dec("50.00"), ON, None)                  # no context at all = LAB_SCOPE


# ------------------------------------------------------------------------------ finding 3: reconciliation
def test_reconciliation_fixture_single_and_two_executions():
    (case,) = json.loads((ROOT / "config" / "fee_reconciliation_cases.json").read_text(encoding="utf-8"))["cases"]
    rb = schedule()
    # one execution of 5,000: brokerage 2 + 5.00 = 7.00; EGX 0.50; MCDR 0.50; FRA 0.25 -> min 1.00; IPF 0.25; stamp 2.50
    r1 = reconcile(case, rb, CTX)
    assert r1.status == "RECONCILED" and r1.computed_total == Dec("11.75") and r1.residual == 0 and r1.missing == ()
    assert r1.components == {"COMMISSION:brokerage": Dec("7.00"), "EXCHANGE_FEE:EGX": Dec("0.50"), "EXCHANGE_FEE:FRA": Dec("1.00"),
                             "EXCHANGE_FEE:IPF": Dec("0.25"), "EXCHANGE_FEE:MCDR": Dec("0.50"), "TAX": Dec("2.50")}
    # the same order in two executions of 2,500: FRA 0.125 -> 0.13 -> min 1.00 per execution (2.00); every
    # order-level component (brokerage fixed fee, IPF = risk_insurance) charged once on the order total -> 12.75
    two = dict(case, case_id="fixture-egp5000-two-executions", expected_total="12.75",
               executions=[{"quantity": "50", "price": "50.00"}, {"quantity": "50", "price": "50.00"}])
    r2 = reconcile(two, rb, CTX)
    assert r2.status == "RECONCILED" and r2.computed_total == Dec("12.75") and r2.components["EXCHANGE_FEE:FRA"] == Dec("2.00")
    oc = fees.cost_model("egx-broker-schedule", rb).order_costs("BUY", TWO, CTX)
    assert oc.total == Dec("12.75") == oc.attributed_total
    assert sum(1 for x in oc.lines if x.component == "EXCHANGE_FEE:FRA") == 2
    assert [x.amount for x in oc.lines if x.component == "COMMISSION:brokerage"] == [Dec("7.00")]   # fixed 2 once
    assert [x.amount for x in oc.lines if x.component == "EXCHANGE_FEE:IPF"] == [Dec("0.25")]
    # without FRA the case blocks and names it (the review probe's silent 10.75)
    r3 = reconcile(case, schedule(fra=None), CTX)
    assert r3.status == "BLOCKED" and r3.missing == ("EXCHANGE_FEE:FRA",) and r3.computed_total == Dec("10.75")
