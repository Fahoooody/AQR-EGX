"""T-063: itemized fee estimate by broker, plan and trade date. Expected amounts are the independent hand calculations in
outputs/tasks/T-063/research/WORKED_EXAMPLES.md (ids E1..E11), written from the tariff evidence by a separate worker
before the engine output was checked. The rule rows mirror the evidenced terms (outputs/tasks/T-063/research/
EVIDENCE_PACKET.md); verification flags are set per test to exercise each status."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from egxlab import contracts as C
from egxlab.execution.fee_estimate import estimate

EVIDENCE = "https://example.invalid/tariff sha256:" + "b" * 64 + " retrieved 2026-11-10T00:00:00Z evidence:t063"
DAY = date(2026, 11, 10)
BRK = "market=EGX;broker=thndr;plan=standard;component=brokerage"
TRADER = "market=EGX;broker=thndr;plan=trader;component=brokerage"


def row(rid, rt, scope, value, eff, verified=False) -> C.MarketRuleVersion:
    return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope=scope, value=value, effective_from=eff, origin=C.Origin.REAL,
                               verification=C.Verification.VERIFIED if verified else C.Verification.UNVERIFIED,
                               primary_source=EVIDENCE if verified else None)


def brokerage(verified=True):     # Thndr order-fees table (updated 2026-08-18): EGP 2 + 0.1% per order
    return row("thndr-std", C.RuleType.COMMISSION, BRK, {"level": "order", "rate": "0.001", "fixed": "2"},
               date(2026, 8, 18), verified)


def egx_fee(verified=True):       # PM Decree 3674/2023: 0.01% per operation, max EGP 5,000; level not stated
    return row("egx-fee", C.RuleType.EXCHANGE_FEE, "market=EGX;instrument=equity;component=EGX",
               {"rate": "0.0001", "max": "5000"}, date(2023, 9, 25), verified)


def stamp(verified=True):         # Law 153/2026: 0.05% each of buyer and seller from 29 Jul 2026
    return row("stamp", C.RuleType.TAX, "market=EGX;instrument=equity", {"rate": "0.0005"}, date(2026, 7, 29), verified)


def broker_reported():            # Thndr-reported third-party terms (no primary source): UNVERIFIED
    return [row("mcdr", C.RuleType.EXCHANGE_FEE, "market=EGX;instrument=equity;component=MCDR",
                {"level": "order", "rate": "0.0001", "max": "5000"}, date(2026, 8, 18)),
            row("fra", C.RuleType.EXCHANGE_FEE, "market=EGX;instrument=equity;component=FRA",
                {"level": "execution", "rate": "0.00005", "min": "1", "max": "250"}, date(2026, 8, 18)),
            row("ipf", C.RuleType.EXCHANGE_FEE, "market=EGX;instrument=equity;component=risk_insurance",
                {"level": "order", "rate": "0.00005"}, date(2026, 8, 18))]


def comp(est, label):
    return next(c for c in est.components if c.component == label)


def one(price="10.00", qty="500", day=DAY):
    return [(qty, price, day)]


THREE = [("100", "10.00", DAY), ("150", "10.05", DAY), ("250", "9.98", DAY)]


@pytest.mark.invariant
@pytest.mark.parametrize("side", ["BUY", "SELL"])
def test_e1_e2_standard_brokerage_single_fill(side):
    est = estimate([brokerage()], side=side, executions=one(), broker="thndr", plan="standard")
    c = comp(est, "COMMISSION:brokerage")
    assert (c.status, c.amount, c.versions[0].per_execution) == ("VERIFIED", Decimal("7.00"), (Decimal("7.00"),))


@pytest.mark.invariant
def test_e3_partial_fills_order_level_charge_once_with_incremental_attribution():
    c = comp(estimate([brokerage()], side="BUY", executions=THREE, broker="thndr", plan="standard"), "COMMISSION:brokerage")
    assert c.amount == Decimal("7.00")
    assert c.versions[0].per_execution == (Decimal("3.00"), Decimal("1.51"), Decimal("2.49"))


@pytest.mark.invariant
def test_e4_execution_level_minimum_applies_per_fill_and_stays_unverified():
    est = estimate(broker_reported(), side="BUY", executions=THREE, broker="thndr", plan="standard")
    fra = comp(est, "EXCHANGE_FEE:FRA")
    assert fra.status == "UNVERIFIED" and fra.amount == Decimal("3.00")
    assert fra.versions[0].per_execution == (Decimal("1.00"), Decimal("1.00"), Decimal("1.00"))
    assert est.usable_total == 0          # what-if amounts are never added to the usable total


@pytest.mark.invariant
def test_e5_rounding_half_up_to_the_piastre():
    c = comp(estimate([brokerage()], side="BUY", executions=one("1.237", "1001"), broker="thndr", plan="standard"),
             "COMMISSION:brokerage")
    assert c.amount == Decimal("3.24")


@pytest.mark.invariant
def test_e6_exchange_fee_cap_and_plain_rate():
    big = comp(estimate([egx_fee()], side="BUY", executions=one("60.00", "1000000"), broker="thndr", plan="standard"),
               "EXCHANGE_FEE:EGX")
    small = comp(estimate([egx_fee()], side="BUY", executions=one(), broker="thndr", plan="standard"), "EXCHANGE_FEE:EGX")
    assert (big.status, big.amount, small.amount) == ("VERIFIED", Decimal("5000.00"), Decimal("0.50"))


@pytest.mark.invariant
def test_undeclared_fee_level_on_a_multi_fill_order_is_missing_not_zero():
    c = comp(estimate([egx_fee()], side="BUY", executions=THREE, broker="thndr", plan="standard"), "EXCHANGE_FEE:EGX")
    assert c.status == "MISSING" and c.amount is None and "level" in c.reason


@pytest.mark.invariant
def test_e7_trader_readings_conflict_and_neither_is_chosen():
    rules = [row("trader-min2", C.RuleType.COMMISSION, TRADER, {"level": "order", "rate": "0.001", "min": "2"},
                 date(2026, 11, 3)),
             row("trader-fixed2", C.RuleType.COMMISSION, TRADER, {"level": "order", "rate": "0.001", "fixed": "2"},
                 date(2026, 11, 3))]
    est = estimate(rules, side="BUY", executions=one(), broker="thndr", plan="trader", obligations=["COMMISSION:brokerage"])
    c = comp(est, "COMMISSION:brokerage")
    assert c.status == "CONFLICT" and c.amount is None
    assert {v.rule_id: v.amount for v in c.versions} == {"trader-min2": Decimal("5.00"), "trader-fixed2": Decimal("7.00")}
    assert est.what_if_range == (Decimal("5.00"), Decimal("7.00")) and not est.complete


@pytest.mark.invariant
@pytest.mark.parametrize("day,expected", [(date(2026, 11, 10), "2.50"), (date(2026, 7, 29), "2.50"), (date(2026, 7, 28), None)])
def test_e8_stamp_duty_and_its_effective_date_boundary(day, expected):
    c = comp(estimate([stamp()], side="BUY", executions=one(day=day), broker="thndr", plan="standard"), "TAX")
    if expected is None:
        assert c.status == "MISSING" and c.amount is None
    else:
        assert (c.status, c.amount) == ("VERIFIED", Decimal(expected))


@pytest.mark.invariant
def test_e9_day_before_the_earliest_evidenced_tariff_has_no_term():
    est = estimate([brokerage()], side="BUY", executions=one(day=date(2026, 8, 17)), broker="thndr", plan="standard")
    c = comp(est, "COMMISSION:brokerage")
    assert c.status == "MISSING" and c.amount is None and est.what_if_range is None


@pytest.mark.invariant
def test_e10_primary_only_total_and_broker_reported_what_if():
    """Brokerage as shipped (UNVERIFIED until confirmed), EGX and stamp duty primary-evidenced, the rest broker-reported."""
    rules = [brokerage(verified=False), egx_fee(), stamp(), *broker_reported()]
    est = estimate(rules, side="BUY", executions=one(), broker="thndr", plan="standard")
    assert est.usable_total == Decimal("3.00")                          # E10.total_primary
    assert est.what_if_range == (Decimal("11.75"), Decimal("11.75"))    # E10.total_with_broker_reported
    assert not est.complete
    amounts = {c.component: (c.status, c.amount) for c in est.components}
    assert amounts == {"COMMISSION:brokerage": ("UNVERIFIED", Decimal("7.00")),
                       "EXCHANGE_FEE:EGX": ("VERIFIED", Decimal("0.50")),
                       "EXCHANGE_FEE:FRA": ("UNVERIFIED", Decimal("1.00")),
                       "EXCHANGE_FEE:IPF": ("UNVERIFIED", Decimal("0.25")),
                       "EXCHANGE_FEE:MCDR": ("UNVERIFIED", Decimal("0.50")),
                       "TAX": ("VERIFIED", Decimal("2.50"))}


@pytest.mark.invariant
def test_missing_obligations_are_listed_and_block_the_total():
    est = estimate([brokerage()], side="BUY", executions=one(), broker="thndr", plan="standard")
    assert set(est.unresolved) == {"EXCHANGE_FEE:EGX", "EXCHANGE_FEE:MCDR", "EXCHANGE_FEE:FRA", "EXCHANGE_FEE:IPF", "TAX"}
    assert all(c.amount is None for c in est.components if c.status == "MISSING")
    assert est.what_if_range is None and not est.complete


@pytest.mark.invariant
def test_unknown_plan_is_missing_with_a_reason_not_a_guess():
    c = comp(estimate([brokerage()], side="BUY", executions=one(), broker="thndr", plan=None), "COMMISSION:brokerage")
    assert c.status == "MISSING" and "plan" in c.reason


@pytest.mark.invariant
def test_e11_later_revision_applies_only_from_its_date():
    rules = [brokerage(), row("thndr-std-v2", C.RuleType.COMMISSION, BRK, {"level": "order", "rate": "0.0015", "fixed": "2"},
                              date(2026, 12, 1), True)]
    before = comp(estimate(rules, side="BUY", executions=one(), broker="thndr", plan="standard"), "COMMISSION:brokerage")
    after = comp(estimate(rules, side="BUY", executions=one(day=date(2026, 12, 1)), broker="thndr", plan="standard"),
                 "COMMISSION:brokerage")
    assert (before.amount, before.versions[0].rule_id) == (Decimal("7.00"), "thndr-std")
    assert (after.amount, after.versions[0].rule_id) == (Decimal("9.50"), "thndr-std-v2")


@pytest.mark.invariant
def test_fixture_rules_are_labelled_fixture_not_verified():
    fx = C.MarketRuleVersion(rule_id="fx", rule_type=C.RuleType.COMMISSION, scope=BRK,
                             value={"level": "order", "rate": "0.001", "fixed": "2"}, effective_from=date(2026, 1, 1),
                             origin=C.Origin.FIXTURE)
    real_only = comp(estimate([fx], side="BUY", executions=one(), broker="thndr", plan="standard"), "COMMISSION:brokerage")
    demo = comp(estimate([fx], side="BUY", executions=one(), broker="thndr", plan="standard",
                         allow_origins=[C.Origin.FIXTURE]), "COMMISSION:brokerage")
    assert demo.status == "FIXTURE" and demo.amount == Decimal("7.00")
    assert real_only.status != "VERIFIED"


def test_rejects_bad_orders():
    with pytest.raises(ValueError):
        estimate([brokerage()], side="BUY", executions=[], broker="thndr", plan="standard")
    with pytest.raises(ValueError):
        estimate([brokerage()], side="BUY", executions=one(), broker="thndr", plan="standard", trade_date=date(2026, 11, 11))
