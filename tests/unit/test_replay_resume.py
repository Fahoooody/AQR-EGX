"""Resumable replay orders and opt-in fee-inclusive sizing (execution.replay), every number hand-calculated in comments.

A replay interval can be split into consecutive ``simulate`` calls (e.g. at corporate-action boundaries): orders still
live at the end of one call are released as ``OpenOrder`` states (``release_open_at_end``) and carried into the next
(``carried``) without restarting their clocks or charging the per-order fee twice.

FIXTURE rules (labelled test values, not evidence of real EGX/broker terms): lot 1, tick 0.01, price limit +-20%,
settlement 2 sessions, participation cap 10% unless stated; the RuleBook cost schedule is commission 0.1% (min 2.00) per
ORDER on cumulative notional, exchange fee 0.05% per execution, tax buy 0. The owner profile ``owner-flat-egp2`` is
EGP 2 once per executed order ID. SEC_A trades at a constant 10.00; SEC_B defines the session calendar.
Sessions: S1 = 2026-03-02, S2 = 03-03, S3 = 03-04, S4 = 03-05, S5 = 03-08, S6 = 03-09 (signal session S0 = 03-01).
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal as Dec

import pandas as pd

from egxlab import contracts as C
from egxlab.execution import fees as F
from egxlab.execution.replay import OpenOrder, Order, ReplayParams, simulate
from egxlab.execution.rules import RuleBook
from egxlab.ledger.book import SettlementPolicy, rebuild
from tests.invariants.test_execution_replay import REC, S, ev, rule

R, T = C.RuleType, C.LedgerEventType
S0, S1, S2, S3, S4, S5, S6 = S[:7]


def rules():
    return [rule("c", R.COMMISSION, {"level": "order", "rate": "0.001", "min": "2"}),
            rule("x", R.EXCHANGE_FEE, {"level": "execution", "rate": "0.0005"}),
            rule("t", R.TAX, {"level": "execution", "buy_rate": "0", "sell_rate": "0.001"}), rule("l", R.LOT_SIZE, {"lot": 1}),
            rule("k", R.TICK_SIZE, {"bands": [[None, "0.01"]]}), rule("p", R.PRICE_LIMIT, {"up": "0.2", "down": "0.2"}),
            rule("s", R.SETTLEMENT_LAG_SESSIONS, {"sessions": 2}), rule("m", R.MAX_PARTICIPATION, {"cap": "0.1"})]


RB = RuleBook(rules(), allow_origins={C.Origin.FIXTURE})
FLAT = F.cost_model("owner-flat-egp2", RB)


def params(**kw) -> ReplayParams:
    kw.setdefault("cost_model", FLAT)
    return ReplayParams(participation_cap=Dec("0.1"), origin=C.Origin.FIXTURE, recorded_at=REC, **kw)


def book(cash="100000.00", events=()):
    return rebuild([ev("dep", T.CASH_DEPOSIT, S0, amount=Dec(cash)), *events], S0, SettlementPolicy.from_rulebook(RB, S))


def line(volume):
    return (10.0, 10.2, 9.8, 10.0, volume)


def frame(a: dict, sessions) -> pd.DataFrame:
    """a: {session: (open, high, low, close, volume)} for SEC_A (only the listed sessions); SEC_B trades every session."""
    rows = [dict(security_id="SEC_A", session=s, open=o, high=h, low=lo, close=c, volume=v, value_traded=None)
            for s, (o, h, lo, c, v) in a.items() if s in sessions]
    rows += [dict(security_id="SEC_B", session=s, open=50.0, high=51.0, low=49.0, close=50.0, volume=1e6, value_traded=None)
             for s in sessions]
    return pd.DataFrame(rows)


def evenly(volume, sessions=S) -> dict:
    return {s: line(volume) for s in sessions}


def key(f):
    return (f.event_id, f.reference_id, f.event_date, f.quantity, f.price, f.fees)


def rej(res):
    return [(o.order_id, why) for o, why in res.rejections]


def split(orders, a, p, cut: int, end: int, b=None):
    """One call over S[:end] vs two calls S[:cut+1] (open orders released) and S[cut+1:end] (carrying them and the book)."""
    start = b if b is not None else book()
    one = simulate(orders, frame(a, S[:end]), RB, start, p)
    r1 = simulate(orders, frame(a, S[:cut + 1]), RB, start, replace(p, release_open_at_end=True))
    r2 = simulate([], frame(a, S[cut + 1:end]), RB, r1.book, p, carried=r1.open)
    return one, r1, r2


def book_key(b):
    return (b.shares, b.cost_basis, b.cash_settled, b.fees_total, b.available_cash, b.applied)


# ----------------------------------------------------------------------------------------------- (a) fee-inclusive sizing
def test_fee_inclusive_value_target_never_exceeds_target_incl_fee():
    o = Order("b", "SEC_A", "BUY", S0, target_value=Dec("10000"))
    a, cash = evenly(1e6), book("10000.00")
    res = simulate([o], frame(a, S[:4]), RB, cash, params(fee_inclusive_targets=True))
    # 999 sh * 10.00 = 9,990.00 + EGP 2.00 = 9,992.00 <= 10,000.00; 1,000 sh would cost 10,002.00 -> 999, cash left 8.00
    (f,) = res.fills
    assert (f.event_date, f.quantity, f.price, f.fees) == (S1, Dec(999), Dec("10.0"), Dec("2.00"))
    assert res.rejections == [] and res.open == []
    assert res.book.available_cash == Dec("8.00") and res.book.cost_basis["SEC_A"] == Dec("9992.00")
    # default flag: converted to round_lot(10,000 / 10.00) = 1,000 sh; cash only buys 999, so a remainder of 1 expires
    res = simulate([o], frame(a, S[:4]), RB, cash, params())
    (f,) = res.fills
    assert (f.quantity, f.fees) == (Dec(999), Dec("2.00")) and res.book.available_cash == Dec("8.00")
    assert [(x.order_id, why.startswith("expired remainder 1: available cash")) for x, why in res.rejections] == [("b", True)]


def test_fee_inclusive_below_one_lot_rejects_and_sell_targets_unchanged():
    # 1 sh costs 10.00 + 2.00 = 12.00 > 11: below one lot including fees (default flag: 1 share fits the cash)
    o = Order("small", "SEC_A", "BUY", S0, target_value=Dec("11"))
    res = simulate([o], frame(evenly(1e6), S[:4]), RB, book(), params(fee_inclusive_targets=True))
    assert res.fills == [] and rej(res)[0][1].startswith("target value 11 below one lot incl. fees")
    assert simulate([o], frame(evenly(1e6), S[:4]), RB, book(), params()).fills[0].quantity == Dec(1)
    # a SELL value target keeps round_lot(target / price) = 1,000 sh even with the flag on
    held = [ev("open", T.OPENING_POSITION, S0, security_id="SEC_A", quantity=Dec(2000), price=Dec("9.00"))]
    sell = Order("s", "SEC_A", "SELL", S0, target_value=Dec("10000"))
    res = simulate([sell], frame(evenly(1e6), S[:4]), RB, book("1000.00", held), params(fee_inclusive_targets=True))
    assert [(f.quantity, f.fees) for f in res.fills] == [(Dec(1000), Dec("2.00"))]


def test_fee_inclusive_with_rulebook_schedule():
    # no cost model: RuleBook fees. q sh at 10.00: commission max(2, 0.001 * 10q) + exchange 0.0005 * 10q
    # 998 sh: 9,980 + 9.98 + 4.99 = 9,994.97 <= 10,000; 999 sh: 9,990 + 9.99 + 4.995 = 10,004.985 > 10,000
    o = Order("b", "SEC_A", "BUY", S0, target_value=Dec("10000"))
    res = simulate([o], frame(evenly(1e6), S[:4]), RB, book(), params(cost_model=None, fee_inclusive_targets=True))
    (f,) = res.fills
    assert (f.quantity, f.fees) == (Dec(998), Dec("14.97")) and f.quantity * f.price + f.fees == Dec("9994.97")
    # default: round_lot(10,000 / 10.00) = 1,000 sh -> 10,000 + 10.00 + 5.00 = 10,015.00 (above the target)
    res = simulate([o], frame(evenly(1e6), S[:4]), RB, book(), params(cost_model=None))
    assert (res.fills[0].quantity, res.fills[0].fees) == (Dec(1000), Dec("15.00"))


def test_fee_inclusive_target_survives_split_and_carried_unconverted_target():
    # cap 10% x 4,000 = 400 per session; 999 sh -> 400 (S1), 400 (S2), 199 (S3); the EGP 2 sits on the first fill only
    o = Order("b", "SEC_A", "BUY", S0, target_value=Dec("10000"))
    a, p = evenly(4000), params(fee_inclusive_targets=True, carry_sessions=3)
    one, r1, r2 = split([o], a, p, cut=1, end=5, b=book("10000.00"))
    assert [(f.event_date, f.quantity, f.fees) for f in one.fills] == [(S1, Dec(400), Dec("2.00")), (S2, Dec(400), Dec("0.00")),
                                                                      (S3, Dec(199), Dec("0.00"))]
    assert [key(f) for f in one.fills] == [key(f) for f in r1.fills + r2.fills] and book_key(one.book) == book_key(r2.book)
    assert [(x.remaining, len(x.executions)) for x in r1.open] == [(Dec(599), 1)] and one.rejections == [] == r2.rejections
    # an unattempted target (never converted) is released as remaining=None and converted fee-inclusively on resume
    carried = OpenOrder(o, None, waited=2)
    res = simulate([], frame(evenly(1e6), S[:4]), RB, book("10000.00"), params(fee_inclusive_targets=True), carried=[carried])
    assert [(f.quantity, f.fees) for f in res.fills] == [(Dec(999), Dec("2.00"))] and carried.remaining is None
    # fee attribution continues from the order's executions: EGP 2.00 already paid -> 1,000 sh (10,000.00 + 0) fit; treated as
    # a new order (carry_is_new_order) the remainder pays again -> 999 sh
    paid = OpenOrder(o, None, executions=[(Dec(1), Dec("10.0"), S0)])
    res = simulate([], frame(evenly(1e6), S[:4]), RB, book("10000.00"), params(fee_inclusive_targets=True), carried=[paid])
    assert [(f.quantity, f.fees) for f in res.fills] == [(Dec(1000), Dec("0.00"))]
    res = simulate([], frame(evenly(1e6), S[:4]), RB, book("10000.00"),
                   params(fee_inclusive_targets=True, carry_is_new_order=True), carried=[paid])
    assert [(f.quantity, f.fees) for f in res.fills] == [(Dec(999), Dec("2.00"))]
    r = simulate([o], frame({}, S[:2]), RB, book(), params(release_open_at_end=True))
    assert r.rejections == [] and [(x.remaining, x.attempted, x.waited) for x in r.open] == [(None, False, 1)]


# --------------------------------------------------------------------------------------------------- (b) split equivalence
def test_split_equals_one_call_fills_rejections_and_single_fee():
    # cap 10% x 1,000 = 100 sh per session, carry 4 further sessions after the first eligible one
    # o1 450 sh: S1 100, S2 100, S3 100 | S4 100, S5 50 -> complete; o2 2,000 sh: 100 on S1..S5, carry runs out on S5 -> 1,500 expire
    # o3 signalled on S6: never eligible -> "data ends 03-09" rejection at the end of the data
    orders = [Order("o1", "SEC_A", "BUY", S0, quantity=Dec(450)), Order("o2", "SEC_A", "BUY", S0, quantity=Dec(2000)),
              Order("o3", "SEC_A", "BUY", S6, quantity=Dec(10))]
    a, p = evenly(1000.0), params(carry_sessions=4)
    one, r1, r2 = split(orders, a, p, cut=3, end=7)
    assert [(f.reference_id, f.event_date, f.quantity, f.fees) for f in one.fills if f.reference_id == "o1"] == [
        ("o1", S1, Dec(100), Dec("2.00")), ("o1", S2, Dec(100), Dec("0.00")), ("o1", S3, Dec(100), Dec("0.00")),
        ("o1", S4, Dec(100), Dec("0.00")), ("o1", S5, Dec(50), Dec("0.00"))]
    assert [(f.event_date, f.quantity) for f in one.fills if f.reference_id == "o2"] == [(s, Dec(100)) for s in (S1, S2, S3, S4, S5)]
    assert [(o, why[:19]) for o, why in rej(one)] == [("o2", "expired remainder 1"), ("o3", "no eligible session")]
    assert "expired remainder 1500" in rej(one)[0][1] and rej(one)[0][1].endswith("on 2026-03-08")
    assert "(data ends 2026-03-09)" in rej(one)[1][1]
    # 950 sh * 10.00 + EGP 2.00 per order = 9,504.00 (the second and later fills of an order carry no fee)
    assert one.book.shares == {"SEC_A": Dec(950)} and one.book.cost_basis["SEC_A"] == Dec("9504.00") and one.book.fees_total == Dec("4.00")
    # the split: call 1 ends after S3 with nothing finished; call 2 resumes the clocks and the book
    assert r1.rejections == [] and [x.order.order_id for x in r1.open] == ["o1", "o2", "o3"] and r2.open == []
    assert [key(f) for f in one.fills] == [key(f) for f in r1.fills + r2.fills]
    assert rej(one) == rej(r1) + rej(r2) and book_key(one.book) == book_key(r2.book)
    assert one.unknowns == r1.unknowns + [u for u in r2.unknowns if u not in r1.unknowns]
    for oid in ("o1", "o2"):
        assert sum(f.fees for f in r1.fills + r2.fills if f.reference_id == oid) == Dec("2.00")
    assert all(f.fees == 0 for f in r2.fills)          # the per-order fee was already paid in call 1


def test_split_equals_one_call_with_rulebook_fees_and_every_cut():
    # the RuleBook schedule attributes order-level fees incrementally: the split must reproduce it fill for fill
    orders = [Order("o1", "SEC_A", "BUY", S0, quantity=Dec(450)), Order("o2", "SEC_A", "BUY", S1, quantity=Dec(700))]
    a, p = evenly(1000.0), params(cost_model=None, carry_sessions=3)
    base = simulate(orders, frame(a, S[:7]), RB, book(), p)
    assert len(base.fills) > 4
    for cut in range(0, 6):
        one, r1, r2 = split(orders, a, p, cut=cut, end=7)
        assert [key(f) for f in base.fills] == [key(f) for f in r1.fills + r2.fills], cut
        assert rej(base) == rej(r1) + rej(r2) and book_key(base.book) == book_key(r2.book), cut


# ----------------------------------------------------------------------------------------------------- (c) clock continuity
def test_carry_runs_out_in_second_call_at_the_same_session():
    # carry 3: S1 first fill (carry_left 3), S2 (2), S3 (1), S4 (0) -> 600 of 1,000 expire on S4 = 03-05
    o = Order("o", "SEC_A", "BUY", S0, quantity=Dec(1000))
    a, p = evenly(1000.0), params(carry_sessions=3)
    one, r1, r2 = split([o], a, p, cut=2, end=6)
    assert [(f.event_date, f.quantity) for f in one.fills] == [(S1, Dec(100)), (S2, Dec(100)), (S3, Dec(100)), (S4, Dec(100))]
    assert rej(one)[0][1].startswith("expired remainder 600") and rej(one)[0][1].endswith("on 2026-03-05")
    (x,) = r1.open                                      # after S2: 800 left, carry_left 2, attempted, two fills
    assert (x.remaining, x.carry_left, x.attempted, x.waited, len(x.executions)) == (Dec(800), 2, True, 0, 2)
    assert r1.rejections == [] and rej(r2) == rej(one) and [key(f) for f in r1.fills + r2.fills] == [key(f) for f in one.fills]
    assert [f.event_date for f in r2.fills] == [S3, S4]                # not re-initialised: a fresh carry would run past S4


def test_carry_expires_through_ineligible_sessions_in_the_second_call():
    # S2 and S3 have no SEC_A bar; carry 2: S1 fill (carry_left 2), S2 -> 1, S3 -> 0, S4: expired before any attempt
    a = {S1: line(1000.0), S4: line(1000.0), S5: line(1000.0)}
    o = Order("o", "SEC_A", "BUY", S0, quantity=Dec(1000))
    one, r1, r2 = split([o], a, params(carry_sessions=2), cut=2, end=6)
    assert [f.event_date for f in one.fills] == [S1] and rej(one)[0][1].startswith("expired remainder 900")
    assert [(x.attempted, x.carry_left) for x in r1.open] == [(True, 1)]
    assert rej(r2) == rej(one) and [key(f) for f in r1.fills + r2.fills] == [key(f) for f in one.fills]


def test_unattempted_order_wait_clock_continues_across_the_split():
    # SEC_A has no bar until S5; max_wait 4: S1, S2, S3 | S4 waited reaches 4 -> rejected on S4 (03-05), never fills on S5
    a = {S5: line(1000.0), S6: line(1000.0)}
    o = Order("o", "SEC_A", "BUY", S0, quantity=Dec(100))
    p = params(max_wait_sessions=4)
    one, r1, r2 = split([o], a, p, cut=3, end=7)
    assert one.fills == [] and rej(one)[0][1].startswith("no eligible session within 4 sessions after 2026-03-01: no bar for SEC_A on 2026-03-05")
    (x,) = r1.open
    assert (x.waited, x.attempted, x.remaining) == (3, False, Dec(100)) and r1.rejections == []
    assert rej(r2) == rej(one) and r2.fills == [] and r2.open == []
    # the same order carried with a restarted clock (waited=0) would wait to S5 and fill: the carried count matters
    fresh = simulate([], frame(a, S[4:7]), RB, r1.book, p, carried=[replace(x, waited=0)])
    assert [f.event_date for f in fresh.fills] == [S5] and fresh.rejections == []


# ----------------------------------------------------------------------------------------------- (d) per-order lifetimes
def test_carried_order_uses_its_own_max_wait_sessions():
    o = Order("o", "SEC_A", "BUY", S0, quantity=Dec(100))
    a = {S4: line(1000.0), S5: line(1000.0)}                                    # no SEC_A bar on S1, S2, S3
    bars = frame(a, S[:7])
    # own lifetime 1 < params 5: rejected on the first ineligible session (message names the order's own limit)
    res = simulate([], bars, RB, book(), params(max_wait_sessions=5), carried=[OpenOrder(o, Dec(100), max_wait_sessions=1)])
    assert res.fills == [] and rej(res)[0][1].startswith("no eligible session within 1 sessions after 2026-03-01")
    # own lifetime 10 > params 2: still waiting on S3, fills on S4
    res = simulate([], bars, RB, book(), params(max_wait_sessions=2), carried=[OpenOrder(o, Dec(100), max_wait_sessions=10)])
    assert [f.event_date for f in res.fills] == [S4] and res.rejections == []
    # None -> params
    res = simulate([], bars, RB, book(), params(max_wait_sessions=2), carried=[OpenOrder(o, Dec(100))])
    assert res.fills == [] and rej(res)[0][1].startswith("no eligible session within 2 sessions")


def test_carried_order_uses_its_own_carry_sessions_at_first_eligible_session():
    o = Order("o", "SEC_A", "BUY", S0, quantity=Dec(1000))
    bars = frame(evenly(1000.0), S[:7])                                         # 100 sh per session
    # carry_sessions 2: S1 (carry_left 2), S2 (1), S3 (0) -> 3 fills, params say 0 (would be 1 fill)
    res = simulate([], bars, RB, book(), params(carry_sessions=0), carried=[OpenOrder(o, Dec(1000), carry_sessions=2)])
    assert [f.event_date for f in res.fills] == [S1, S2, S3] and rej(res)[0][1].startswith("expired remainder 700")
    # carry_sessions 0 against params 3: one fill; None -> params (3 -> 4 fills)
    res = simulate([], bars, RB, book(), params(carry_sessions=3), carried=[OpenOrder(o, Dec(1000), carry_sessions=0)])
    assert [f.event_date for f in res.fills] == [S1] and rej(res)[0][1].startswith("expired remainder 900")
    res = simulate([], bars, RB, book(), params(carry_sessions=3), carried=[OpenOrder(o, Dec(1000))])
    assert len(res.fills) == 4
    # an already attempted order keeps its carry_left; carry_sessions is only read at the first eligible session
    st = OpenOrder(o, Dec(900), attempted=True, carry_left=1, carry_sessions=9, executions=[(Dec(100), Dec("10.0"), S0)])
    res = simulate([], bars, RB, book(), params(carry_sessions=9), carried=[st])
    assert [f.event_date for f in res.fills] == [S1] and rej(res)[0][1].startswith("expired remainder 800")
    assert [f.fees for f in res.fills] == [Dec("0.00")]                         # the order was already charged in its prior fill


def test_carried_orders_precede_new_orders_and_are_not_mutated():
    carried = OpenOrder(Order("old", "SEC_A", "BUY", S0, quantity=Dec(50)), Dec(50))
    new = Order("new", "SEC_A", "BUY", S0, quantity=Dec(50))
    res = simulate([new], frame(evenly(1000.0), S[:3]), RB, book(), params(), carried=[carried])
    assert [f.reference_id for f in res.fills] == ["old", "new"]
    assert carried == OpenOrder(Order("old", "SEC_A", "BUY", S0, quantity=Dec(50)), Dec(50)) and carried.executions == []


# ------------------------------------------------------------------------------------------ (e) end of data: default vs release
def test_data_ends_rejection_by_default_and_open_state_when_released():
    o = Order("o", "SEC_A", "BUY", S0, quantity=Dec(450))
    bars, p = frame(evenly(1000.0), S[:3]), params(carry_sessions=4)             # S1, S2 only: 2 x 100 filled, 250 live
    res = simulate([o], bars, RB, book(), p)
    assert res.open == [] and [f.quantity for f in res.fills] == [Dec(100), Dec(100)]
    (why,) = [w for _, w in res.rejections]
    assert why.startswith("no eligible session in data after 2026-03-01 (data ends 2026-03-03); unfilled 250: participation cap")
    rel = simulate([o], bars, RB, book(), replace(p, release_open_at_end=True))
    assert rel.rejections == [] and [key(f) for f in rel.fills] == [key(f) for f in res.fills]
    (x,) = rel.open
    assert (x.order, x.remaining, x.waited, x.attempted, x.carry_left) == (o, Dec(250), 0, True, 3)
    assert x.last_reason.startswith("participation cap 0.1 x volume") and x.last_reason.endswith("= 100 on 2026-03-03")
    assert x.executions == [(Dec(100), Dec("10.0"), S1), (Dec(100), Dec("10.0"), S2)]
    assert (x.max_wait_sessions, x.carry_sessions) == (5, 4)                     # lifetimes resolved against params
    assert rel.book.available_cash == res.book.available_cash and isinstance(x, OpenOrder)
    # an order that has not been eligible yet is released with its waited count
    late = Order("late", "SEC_A", "BUY", S0, quantity=Dec(10))
    rel = simulate([late], frame({S2: line(1000.0)}, S[:3]), RB, book(), replace(p, release_open_at_end=True))
    assert rel.rejections == [] and rel.fills[0].event_date == S2 and rel.open == []
    rel = simulate([late], frame({}, S[:3]), RB, book(), replace(p, release_open_at_end=True))
    assert rel.rejections == [] and [(x.waited, x.attempted, x.remaining) for x in rel.open] == [(2, False, Dec(10))]
    assert "no bar for SEC_A" in rel.open[0].last_reason


# ------------------------------------------------------------------------------------- process_from (context-only sessions)
LOCKED = {S0: (20.0, 20.2, 19.8, 20.0, 1000.0), S1: (20.0, 20.1, 19.8, 20.0, 1000.0), S2: (16.0, 16.0, 16.0, 16.0, 1000.0),
          S3: (16.5, 16.8, 16.2, 16.6, 1000.0), S4: (16.6, 16.9, 16.4, 16.7, 1000.0), S5: (16.7, 17.0, 16.5, 16.8, 1000.0),
          S6: (16.8, 17.1, 16.6, 16.9, 1000.0)}


def test_process_from_context_sessions_are_neither_filled_nor_counted():
    # cap 10% x 1,000 = 100 sh per session, carry 5. S2 = 03-03 is high == low == 16.00 = 20.00 * (1 - 0.2): limit-locked.
    # one call: S1 100 @ 20.00 (carry_left 5), S2 locked (carry_left 4), S3 100 @ 16.50, S4 100 @ 16.60, S5 100 @ 16.70,
    # S6 100 @ 16.80 (carry_left 0) -> 100 of 600 expire on S6; EGP 2.00 on the first fill only
    o = Order("o", "SEC_A", "BUY", S0, quantity=Dec(600))
    p = params(carry_sessions=5)
    one = simulate([o], frame(LOCKED, S[:7]), RB, book(), p)
    assert [(f.event_date, f.quantity, f.price, f.fees) for f in one.fills] == [
        (S1, Dec(100), Dec("20.0"), Dec("2.00")), (S3, Dec(100), Dec("16.5"), Dec("0.00")), (S4, Dec(100), Dec("16.6"), Dec("0.00")),
        (S5, Dec(100), Dec("16.7"), Dec("0.00")), (S6, Dec(100), Dec("16.8"), Dec("0.00"))]
    assert any("limit-locked" in n and "2026-03-03" in n for n in one.notes) and rej(one)[0][1].startswith("expired remainder 100")
    # split at the boundary B = S[cut+1]: call 1 ends at B-1, call 2 gets bars from B-1 (context) with process_from=B
    for cut in (1, 2, 3):               # B = S2 (locked, B-1 normal), S3 (normal, B-1 locked), S4 (normal, B-1 normal)
        b = S[cut + 1]
        r1 = simulate([o], frame(LOCKED, S[:cut + 1]), RB, book(), replace(p, release_open_at_end=True))
        r2 = simulate([], frame(LOCKED, S[cut:7]), RB, r1.book, replace(p, process_from=b), carried=r1.open)
        assert [key(f) for f in one.fills] == [key(f) for f in r1.fills + r2.fills], b
        assert all(f.event_date >= b for f in r2.fills), b              # B-1 (context) is never filled again
        assert one.notes == r1.notes + r2.notes and rej(one) == rej(r1) + rej(r2), b   # ... nor counted (skip note, carry)
        assert book_key(one.book) == book_key(r2.book) and r2.open == [], b
    # without B-1 as context the lock at B = S2 cannot be tested: flagged, and the order fills at 16.00 (wrong)
    r1 = simulate([o], frame(LOCKED, S[:2]), RB, book(), replace(p, release_open_at_end=True))
    blind = simulate([], frame(LOCKED, S[2:7]), RB, r1.book, p, carried=r1.open)
    assert blind.fills[0].event_date == S2 and any("no previous close" in u for u in blind.unknowns)
    # without process_from the context session is processed like any other (a second S1 fill)
    again = simulate([], frame(LOCKED, S[1:7]), RB, r1.book, p, carried=r1.open)
    assert again.fills[0].event_date == S1
    # a process_from after the last bar leaves nothing to process: orders are released / rejected as at the end of data
    none = simulate([], frame(LOCKED, S[:3]), RB, r1.book, replace(p, process_from=S6, release_open_at_end=True), carried=r1.open)
    assert none.fills == [] and none.notes == [] and [x.executions for x in none.open] == [x.executions for x in r1.open]
