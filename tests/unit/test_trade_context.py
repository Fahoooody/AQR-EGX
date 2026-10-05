"""Broker and plan come only from the owner's settings; unset means unknown, and rules scoped on them block."""
from datetime import date
from decimal import Decimal

import pytest

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.execution.rules import RuleBook, UnknownRule
from egxlab.pipeline import trade_context

RULE = C.MarketRuleVersion(rule_id="t-comm", rule_type=C.RuleType.COMMISSION, scope="market=EGX;broker=thndr;plan=standard;component=brokerage",
                           value={"rate": "0.001", "fixed": "2", "level": "order"}, effective_from=date(2026, 1, 1), origin=C.Origin.FIXTURE)


def test_unset_broker_or_plan_blocks_broker_scoped_fees(store, tmp_path):
    rb = RuleBook([RULE], allow_origins=frozenset({C.Origin.FIXTURE}))
    unset = trade_context(store, None, date(2026, 10, 5), load_settings(home=tmp_path))
    assert unset.broker is None and unset.plan is None
    with pytest.raises(UnknownRule):
        rb.get(C.RuleType.COMMISSION, date(2026, 10, 5), unset, component="brokerage")
    st = load_settings(home=tmp_path, broker="thndr", broker_plan="standard")
    ctx = trade_context(store, None, date(2026, 10, 5), st)
    assert rb.get(C.RuleType.COMMISSION, date(2026, 10, 5), ctx, component="brokerage").rule_id == "t-comm"
    assert rb.order_costs("BUY", [(Decimal(100), Decimal(50), date(2026, 10, 5))], ctx,
                          required=["COMMISSION:brokerage"]).total == Decimal("7.00")
