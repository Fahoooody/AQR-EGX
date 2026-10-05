"""RuleBook invariants: unknown rules block, FIXTURE refused unless allowed, hand-checked helpers."""
from __future__ import annotations

from datetime import date
from decimal import Decimal as Dec

import pytest

from egxlab import contracts as C
from egxlab.execution.rules import AmbiguousRule, RuleBook, UnknownRule

pytestmark = pytest.mark.invariant
R = C.RuleType


def rule(rid, rt, value, frm=date(2020, 1, 1), to=None, origin=C.Origin.FIXTURE, **kw):
    return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope="sim", value=value, effective_from=frm,
                               effective_to=to, origin=origin, **kw)


FIX = [rule("c", R.COMMISSION, {"rate": "0.001", "min": "2"}), rule("x", R.EXCHANGE_FEE, {"rate": "0.0005"}),
       rule("t", R.TAX, {"buy_rate": "0", "sell_rate": "0.001"}), rule("l", R.LOT_SIZE, {"lot": 10}),
       rule("k", R.TICK_SIZE, {"bands": [[None, "0.05"], ["5", "0.001"], ["50", "0.01"]]})]


def test_fixture_rules_refused_unless_allowed():
    with pytest.raises(UnknownRule, match="FIXTURE rule refused") as ei:
        RuleBook(FIX).get(R.COMMISSION, date(2026, 3, 1))
    assert ei.value.rule_type == R.COMMISSION and ei.value.on_date == date(2026, 3, 1)
    assert RuleBook(FIX, allow_origins={C.Origin.FIXTURE}).get(R.COMMISSION, date(2026, 3, 1)).rule_id == "c"


def test_unknown_dated_and_ambiguous_rules():
    rb = RuleBook([rule("c1", R.COMMISSION, {"rate": "0.001"}, to=date(2026, 1, 1)),
                   rule("c2", R.COMMISSION, {"rate": "0.002"}, frm=date(2026, 1, 1)),
                   rule("bad", R.COMMISSION, {"rate": "0.009"}, frm=date(2026, 2, 1), verification=C.Verification.REJECTED),
                   rule("s1", R.SETTLEMENT_LAG_SESSIONS, {"sessions": 2}, frm=date(2026, 1, 1)),
                   rule("s2", R.SETTLEMENT_LAG_SESSIONS, {"sessions": 1}, frm=date(2026, 1, 1))],
                  allow_origins={C.Origin.FIXTURE})
    assert rb.get(R.COMMISSION, date(2025, 12, 31)).rule_id == "c1"
    assert rb.get(R.COMMISSION, date(2026, 3, 1)).rule_id == "c2"          # REJECTED version ignored
    with pytest.raises(UnknownRule, match="unknown rule: COMMISSION on 2019-12-31"):
        rb.get(R.COMMISSION, date(2019, 12, 31))
    with pytest.raises(AmbiguousRule):
        rb.get(R.SETTLEMENT_LAG_SESSIONS, date(2026, 3, 1))
    with pytest.raises(UnknownRule, match="TAX"):
        rb.get(R.TAX, date(2026, 3, 1))


def test_tick_lot_and_cost_breakdown_hand_calculated():
    rb = RuleBook(FIX, allow_origins={C.Origin.FIXTURE})
    day = date(2026, 3, 1)
    assert rb.round_tick(Dec("4.1234"), day) == Dec("4.123")               # band <=5: tick 0.001
    assert rb.round_tick(Dec("12.344"), day) == Dec("12.34")               # band <=50: tick 0.01
    assert rb.round_tick(Dec("60.12"), day) == Dec("60.10")                # open band: tick 0.05
    assert rb.round_tick(Dec("60.12"), day, "up") == Dec("60.15")
    assert rb.round_lot(Dec("1239"), day) == Dec("1230")                    # lot 10, rounded down
    # SELL 1000 @ 12.345: notional 12,345.00; commission 12.345 -> 12.35; exchange 6.1725 -> 6.17; tax 12.345 -> 12.35
    c = rb.costs("SELL", Dec(1000), Dec("12.345"), day)
    assert (c.notional, c.commission, c.exchange_fee, c.tax, c.total) == (Dec("12345"), Dec("12.35"), Dec("6.17"), Dec("12.35"), Dec("30.87"))
    assert c.cash_in == Dec("12314.13")
    # BUY 10 @ 10.00: commission 0.10 < min 2.00; exchange 0.05; tax 0 -> 2.05
    c = rb.costs("BUY", Dec(10), Dec("10.00"), day)
    assert (c.commission, c.exchange_fee, c.tax, c.cash_out) == (Dec("2.00"), Dec("0.05"), Dec("0.00"), Dec("102.05"))


def test_unknown_cost_rule_strict_raises_nonstrict_flags():
    rb = RuleBook(FIX[1:], allow_origins={C.Origin.FIXTURE})               # no COMMISSION
    with pytest.raises(UnknownRule, match="unknown rule: COMMISSION"):
        rb.costs("BUY", Dec(10), Dec("10"), date(2026, 3, 1))
    c = rb.costs("BUY", Dec(10), Dec("10"), date(2026, 3, 1), strict=False)
    assert c.commission == 0 and c.unknown == ("COMMISSION",)


def test_fixed_plus_rate_commission_is_additive():
    """Thndr-style published fee 'EGP 2 + 0.1% per order' (rule values are a test fixture, not verified):
    100 shares x 50.00 = 5,000.00 notional -> 0.1% = 5.00, plus fixed 2.00 = 7.00 (hand-calculated)."""
    from datetime import date
    from decimal import Decimal as D

    from egxlab import contracts as C
    from egxlab.execution.rules import RuleBook

    def rule(rid, rt, v):
        return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope="market=EGX", value=v, effective_from=date(2026, 1, 1),
                                   origin=C.Origin.FIXTURE)
    rb = RuleBook([rule("c", C.RuleType.COMMISSION, {"rate": "0.001", "fixed": "2"}),
                   rule("e", C.RuleType.EXCHANGE_FEE, {"rate": "0"}), rule("t", C.RuleType.TAX, {"buy_rate": "0", "sell_rate": "0"})],
                  allow_origins=frozenset({C.Origin.FIXTURE}))
    c = rb.costs("BUY", D(100), D("50.00"), date(2026, 10, 1))
    assert c.commission == D("7.00") and c.total == D("7.00")
    small = rb.costs("BUY", D(1), D("1.000"), date(2026, 10, 1))        # 0.001 -> 0.00 after rounding, + 2.00
    assert small.commission == D("2.00")
