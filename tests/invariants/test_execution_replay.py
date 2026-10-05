"""Next-eligible-session replay invariants, every number hand-calculated in comments.

FIXTURE rules (labelled test values, not evidence of real EGX/broker terms):
commission 0.1% (min 2.00) per ORDER on cumulative notional, exchange fee 0.05% and tax buy 0 / sell 0.1%
per EXECUTION (fee levels declared since order-level charging; see tests/invariants/test_fee_schedule.py), lot 10, tick 0.01,
price limit +-20%, settlement 2 sessions; participation cap 10% unless stated.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal as Dec

import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab.execution.replay import Order, ReplayParams, simulate
from egxlab.execution.rules import RuleBook
from egxlab.ledger.book import SettlementPolicy, rebuild
from egxlab.marketdata import Bar, bars_asof, put_bars
from tests.conftest import fixture_obs

pytestmark = pytest.mark.invariant
R, T = C.RuleType, C.LedgerEventType
REC = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)
d = date
S = [d(2026, 3, 1), d(2026, 3, 2), d(2026, 3, 3), d(2026, 3, 4), d(2026, 3, 5), d(2026, 3, 8), d(2026, 3, 9), d(2026, 3, 10)]


def rule(rid, rt, value):
    return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope="sim", value=value, effective_from=d(2020, 1, 1), origin=C.Origin.FIXTURE)


def rules(commission="0.001", drop=()):
    rs = [rule("c", R.COMMISSION, {"level": "order", "rate": commission, "min": "2"}),
          rule("x", R.EXCHANGE_FEE, {"level": "execution", "rate": "0.0005"}),
          rule("t", R.TAX, {"level": "execution", "buy_rate": "0", "sell_rate": "0.001"}), rule("l", R.LOT_SIZE, {"lot": 10}),
          rule("k", R.TICK_SIZE, {"bands": [[None, "0.01"]]}), rule("p", R.PRICE_LIMIT, {"up": "0.2", "down": "0.2"}),
          rule("s", R.SETTLEMENT_LAG_SESSIONS, {"sessions": 2}), rule("m", R.MAX_PARTICIPATION, {"cap": "0.1"})]
    return [r for r in rs if r.rule_type not in drop]


def rb(**kw):
    return RuleBook(rules(**kw), allow_origins={C.Origin.FIXTURE})


def ev(event_id, event_type, day, **kw):
    return C.LedgerEvent(event_id=event_id, lane=C.Lane.PAPER, account_id="paper", event_type=event_type, event_date=day,
                         recorded_at=REC, origin=C.Origin.FIXTURE, **kw)


def book(events, rulebook=None, as_of=S[0]):
    return rebuild(events, as_of, SettlementPolicy.from_rulebook(rulebook or rb(), S))


def frame(sec_a: dict, sec_b=True) -> pd.DataFrame:
    """sec_a: {session: (open, high, low, close, volume)}; SEC_B trades every session (defines the calendar)."""
    rows = [dict(security_id="SEC_A", session=s, open=o, high=h, low=lo, close=c, volume=v, value_traded=None)
            for s, (o, h, lo, c, v) in sec_a.items()]
    if sec_b:
        rows += [dict(security_id="SEC_B", session=s, open=50.0, high=51.0, low=49.0, close=50.0, volume=1e6, value_traded=None) for s in S]
    return pd.DataFrame(rows)


P = ReplayParams(participation_cap=Dec("0.1"), origin=C.Origin.FIXTURE, recorded_at=REC)
CASH = [ev("dep", T.CASH_DEPOSIT, S[0], amount=Dec("100000.00"))]


def test_same_session_fill_impossible_next_open_price(store):
    obs = fixture_obs()
    bars = [Bar("SEC_A", S[0], Dec("10.00"), Dec("10.60"), Dec("9.90"), Dec("10.50"), Dec(50000)),
            Bar("SEC_A", S[1], Dec("11.00"), Dec("11.50"), Dec("10.80"), Dec("11.20"), Dec(100000))]
    bars += [Bar("SEC_B", s, Dec(50), Dec(51), Dec(49), Dec(50), Dec(1000)) for s in S[:4]]
    put_bars(store, bars, obs, available_at=REC)
    df = bars_asof(store)
    orders = [Order("o1", "SEC_A", "BUY", S[0], quantity=Dec(100)), Order("late", "SEC_A", "BUY", S[3], quantity=Dec(10))]
    res = simulate(orders, df, rb(), book(CASH), P)
    (f,) = res.fills
    assert all(x.event_date > o.signal_session for x, o in zip(res.fills, orders))
    # filled at 03-02 open 11.00, not at 03-01 (signal session) open 10.00 / close 10.50
    # notional 1,100.00; commission max(1.10, 2.00) = 2.00; exchange 0.55; tax 0 -> fees 2.55; settles 03-04
    assert (f.event_date, f.price, f.quantity, f.fees, f.settlement_date, f.lane) == (S[1], Dec("11.00"), Dec(100), Dec("2.55"), S[3], C.Lane.PAPER)
    assert res.book.shares == {"SEC_A": Dec(100)} and res.book.cost_basis["SEC_A"] == Dec("1102.55")
    assert res.book.cash_settled == Dec("98897.45")    # book advanced to 03-04: 100,000.00 - 1,102.55
    assert [(o.order_id, "no eligible session in data" in r) for o, r in res.rejections] == [("late", True)]
    close = simulate(orders[:1], df, rb(), book(CASH), ReplayParams(participation_cap=Dec("0.1"), price_basis="close", recorded_at=REC))
    assert close.fills[0].price == Dec("11.20") and close.fills[0].event_date == S[1]


SUSP = {S[0]: (19.0, 19.6, 18.9, 19.5, 10000), S[2]: (19.5, 19.5, 19.5, 19.5, 0),
        S[3]: (20.0, 20.5, 19.8, 20.2, 5055), S[4]: (21.0, 21.2, 20.9, 21.0, 2000)}


def test_suspension_skipped_partial_fill_and_expired_remainder():
    o = Order("o1", "SEC_A", "BUY", S[0], quantity=Dec(800))
    res = simulate([o], frame(SUSP), rb(), book(CASH), P)
    # 03-02 no bar, 03-03 zero volume -> first eligible 03-04; cap 0.1*5,055 = 505.5 -> lot 10 -> 500 @ 20.00
    # notional 10,000.00; commission 10.00; exchange 5.00 -> fees 15.00
    (f,) = res.fills
    assert (f.event_date, f.quantity, f.price, f.fees) == (S[3], Dec(500), Dec("20.0"), Dec("15.00"))
    assert any("2026-03-02" in n and "no bar" in n for n in res.notes) and any("2026-03-03" in n and "zero" in n for n in res.notes)
    assert res.rejections[0][1].startswith("expired remainder 300")
    assert res.book.shares == {"SEC_A": Dec(500)} and res.book.cash_settled == Dec("89985.00")
    # carry 1 session: 03-05 cap 0.1*2,000 = 200 @ 21.00 = 4,200.00; commission 4.20 exchange 2.10 -> 6.30; 100 expires
    res = simulate([o], frame(SUSP), rb(), book(CASH), ReplayParams(participation_cap=Dec("0.1"), carry_sessions=1, recorded_at=REC))
    assert [(x.event_date, x.quantity, x.fees) for x in res.fills] == [(S[3], Dec(500), Dec("15.00")), (S[4], Dec(200), Dec("6.30"))]
    assert res.rejections[0][1].startswith("expired remainder 100")
    # basis 10,015.00 + 4,206.30 = 14,221.30; cash 100,000 - 14,221.30 = 85,778.70 (both settled by 03-10)
    assert res.book.cost_basis["SEC_A"] == Dec("14221.30") and res.book.cash_settled == Dec("85778.70")
    # stale data: no eligible bar within 2 sessions -> rejected, nothing filled
    res = simulate([o], frame(SUSP), rb(), book(CASH), ReplayParams(participation_cap=Dec("0.1"), max_wait_sessions=2, recorded_at=REC))
    assert res.fills == [] and "no eligible session within 2 sessions" in res.rejections[0][1]


LOCK = {S[0]: (19.8, 20.1, 19.7, 20.0, 10000), S[1]: (16.0, 16.0, 16.0, 16.0, 5000),
        S[2]: (16.5, 16.8, 16.2, 16.6, 4000), S[3]: (16.6, 16.9, 16.4, 16.7, 4000)}


def test_limit_locked_session_blocked_then_partial_sell_exact_cash():
    base = [ev("dep", T.CASH_DEPOSIT, S[0], amount=Dec("1000.00")),
            ev("open", T.OPENING_POSITION, S[0], security_id="SEC_A", quantity=Dec(1000), price=Dec("15.00"))]
    o = Order("s1", "SEC_A", "SELL", S[0], quantity=Dec(600))
    res = simulate([o], frame(LOCK), rb(), book(base), P)
    # 03-02: high == low == 16.00 = 20.00 * (1 - 0.2) -> limit-locked, skipped
    # 03-03: cap 0.1*4,000 = 400 @ 16.50 = 6,600.00; commission 6.60, exchange 3.30, sell tax 6.60 -> 16.50
    # proceeds 6,583.50 settle 03-05; basis removed 15,000*400/1,000 = 6,000.00; realized 583.50
    (f,) = res.fills
    assert (f.event_date, f.quantity, f.price, f.fees, f.settlement_date) == (S[2], Dec(400), Dec("16.5"), Dec("16.50"), S[4])
    assert any("limit-locked" in n for n in res.notes)
    assert res.rejections[0][1].startswith("expired remainder 200")
    mid = rebuild(base + res.fills, S[3], SettlementPolicy.from_rulebook(rb(), S))
    assert mid.shares == {"SEC_A": Dec(600)} and mid.cost_basis["SEC_A"] == Dec("9000.00")
    assert mid.realized_pnl == Dec("583.50") and mid.pending_in == {S[4]: Dec("6583.50")}
    assert mid.cash_settled == Dec("1000.00") and mid.available_cash == Dec("1000.00")
    assert res.book.cash_settled == Dec("7583.50")      # after 03-05: 1,000.00 + 6,583.50
    # PRICE_LIMIT unknown: the lock cannot be tested -> flagged; fill happens at 16.00 (cap 500)
    res2 = simulate([o], frame(LOCK), rb(drop=(R.PRICE_LIMIT,)), book(base, rb(drop=(R.PRICE_LIMIT,))), P)
    assert res2.fills[0].event_date == S[1] and any("PRICE_LIMIT" in u for u in res2.unknowns)


def test_buy_funded_only_by_settled_cash():
    base = [ev("open", T.OPENING_POSITION, S[0], security_id="SEC_A", quantity=Dec(1000), price=Dec("10.00"))]
    a = {S[0]: (10.0, 10.2, 9.9, 10.0, 1e6), S[1]: (12.0, 12.2, 11.9, 12.0, 1e6)}
    orders = [Order("sell", "SEC_A", "SELL", S[0], quantity=Dec(1000)),
              Order("buy_early", "SEC_B", "BUY", S[1], quantity=Dec(100)),
              Order("buy_late", "SEC_B", "BUY", S[2], quantity=Dec(100))]
    res = simulate(orders, frame(a), rb(), book(base), P)
    # sell 03-02 @12.00: 12,000 - (12.00 + 6.00 + 12.00) = 11,970.00, settles 03-04
    # buy_early fills 03-03: available 0 (proceeds unsettled) -> nothing filled, expires
    # buy_late fills 03-04 after settlement: 100 @ 50.00 + 5.00 + 2.50 = 5,007.50
    assert [(x.reference_id, x.event_date, x.fees) for x in res.fills] == [("sell", S[1], Dec("30.00")), ("buy_late", S[3], Dec("7.50"))]
    (rej,) = res.rejections
    assert rej[0].order_id == "buy_early" and "available cash 0" in rej[1]
    assert res.book.cash_settled == Dec("6962.50")      # 11,970.00 - 5,007.50


MONO = {S[1]: (10.0, 10.5, 9.8, 10.2, 1e6), S[7]: (10.4, 10.5, 10.3, 10.4, 1e6)}


def test_monotonic_in_commission_and_participation():
    cash = [ev("dep", T.CASH_DEPOSIT, S[0], amount=Dec("10000.00"))]
    o = Order("b", "SEC_A", "BUY", S[0], target_value=Dec("100000"))
    out = []
    for rate in ["0.001", "0.002", "0.005", "0.01"]:
        r = rb(commission=rate)
        res = simulate([o], frame(MONO), r, book(cash, r), P)
        out.append((res.book.shares.get("SEC_A", Dec(0)), res.book.equity({"SEC_A": Dec("10.40"), "SEC_B": Dec(50)})))
    # 0.1%: 99 lots: 9,900 + 9.90 + 4.95 = 9,914.85 <= 10,000 (100 lots = 10,015 too much) -> 990 sh, cash 85.15,
    #       equity 85.15 + 990*10.40 = 10,381.15.   1%: 98 lots: 9,800 + 98 + 4.90 = 9,902.90 -> 980 sh, equity 10,289.10
    assert out[0] == (Dec(990), Dec("10381.15")) and out[-1] == (Dec(980), Dec("10289.10"))
    assert out[1][1] == Dec("10371.25") and out[2][1] == Dec("10341.55")
    assert all(a[0] >= b[0] and a[1] >= b[1] for a, b in zip(out, out[1:]))
    a = {S[1]: (10.0, 10.5, 9.8, 10.2, 2000)}
    filled = []
    for cap in ["0.5", "0.1", "0.05", "0.01"]:
        res = simulate([Order("b", "SEC_A", "BUY", S[0], quantity=Dec(900))], frame(a), rb(), book(CASH),
                       ReplayParams(participation_cap=Dec(cap), recorded_at=REC))
        filled.append(sum((f.quantity for f in res.fills), Dec(0)))
    assert filled == [Dec(900), Dec(200), Dec(100), Dec(20)]   # min(900, lot-floor(cap*2,000))


def test_unknown_rules_block_or_are_flagged():
    a = {S[1]: (10.0, 10.5, 9.8, 10.2, 1e6)}
    o = Order("b", "SEC_A", "BUY", S[0], quantity=Dec(100))
    res = simulate([o], frame(a), rb(drop=(R.COMMISSION,)), book(CASH), P)
    assert res.fills == [] and res.rejections == [(o, "unknown rule: COMMISSION")]
    assert any("COMMISSION" in u for u in res.unknowns)
    # FIXTURE rules in a REAL-only RuleBook are refused -> first needed rule (LOT_SIZE) is unknown
    res = simulate([o], frame(a), RuleBook(rules()), book(CASH), P)
    assert res.rejections == [(o, "unknown rule: LOT_SIZE")] and any("FIXTURE rule refused" in u for u in res.unknowns)
    # no participation cap from params or rule -> rejected, never unlimited
    res = simulate([o], frame(a), rb(drop=(R.MAX_PARTICIPATION,)), book(CASH), ReplayParams(recorded_at=REC))
    assert res.rejections == [(o, "unknown rule: MAX_PARTICIPATION")]
    # non-strict mode fills but flags the zero-cost item: 1,000.00 + 0 + 0.50 exchange
    res = simulate([o], frame(a), rb(drop=(R.COMMISSION,)), book(CASH), ReplayParams(participation_cap=Dec("0.1"), strict=False, recorded_at=REC))
    assert res.fills[0].fees == Dec("0.50") and any("COMMISSION" in u and "zero" in u for u in res.unknowns)
    # unknown settlement: fill carries no settlement date, flagged; sale proceeds never become available
    base = [ev("open", T.OPENING_POSITION, S[0], security_id="SEC_A", quantity=Dec(100), price=Dec("9.00"))]
    nos = rb(drop=(R.SETTLEMENT_LAG_SESSIONS,))
    res = simulate([Order("s", "SEC_A", "SELL", S[0], quantity=Dec(100))], frame(a), nos, book(base, nos), P)
    assert res.fills[0].settlement_date is None and any("SETTLEMENT_UNKNOWN" in u for u in res.unknowns)
    # proceeds 1,000.00 - (2.00 + 0.50 + 1.00) = 996.50 pending with unknown date; available stays 0
    assert res.book.unknown_settlement_in == Dec("996.50") and res.book.available_cash == Dec("0")
    assert any("SETTLEMENT_UNKNOWN" in u for u in res.book.unknowns)
