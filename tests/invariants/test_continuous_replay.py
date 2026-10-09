"""Continuous portfolio replay (DR-009 ``continuous-replay/1``): the hand-calculated Examples A-F of DR-009 section 11
(base and cost stress), the section 4a corporate-action boundaries, causality and one-book invariants.

Every expected number below is the literal figure of DR-009 section 11 (computed by hand there, not by this code).
FIXTURE data and rules only (labelled test values, not evidence of real EGX or broker terms): two securities X and Y,
lot 1, participation cap 10%, ``owner-flat-egp2`` (EGP 2 per executed order ID, OWNER_MODEL), initial cash EGP 10,000,
``top_k = 1``, ``cash_buffer = 0``, ``min_trade_frac = 0``, ``price_basis = open``. Candidate A ranks X first (factor
``-close``), candidate B ranks Y first (factor ``close``). Session k of the examples is ``S[k]``.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from egxlab import contracts as C
from egxlab import marketdata as md
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.features.spec import field, op
from egxlab.identity import master
from egxlab.ledger.book import SettlementPolicy, rebuild
from egxlab.research import continuous as CR
from egxlab.research import runner as RN
from tests.conftest import fixture_obs

pytestmark = pytest.mark.invariant

S = [date(2026, 3, 1) + timedelta(days=i) for i in range(14)]
X, Y = "SEC_X", "SEC_Y"
REC0 = datetime(2026, 1, 1, tzinfo=timezone.utc)            # every base bar is recorded before every decision
R = C.RuleType
CFG = dict(origin="FIXTURE", knowledge="recorded", allow_rule_origins=["FIXTURE"], initial_cash="10000",
           cost_profile="owner-flat-egp2", required_cost_rules=[])
PARAMS = dict(top_k=1, cash_buffer=0.0, min_trade_frac=0.0, price_basis="open", rebalance=10, liq_window=1,
              min_adv_egp=0.0)
CAND_A = DEF.definition(op("neg", field("close")), PARAMS, CFG, "FIXTURE")
CAND_B = DEF.definition(field("close"), PARAMS, CFG, "FIXTURE")


def _rules(settle: int) -> list[C.MarketRuleVersion]:
    def r(rid, rt, v, scope="EGX"):
        return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope=scope, value=v, effective_from=date(2020, 1, 1),
                                   origin=C.Origin.FIXTURE, notes="FIXTURE test value")
    return [r("fx_lot", R.LOT_SIZE, {"lot": 1}), r("fx_cap", R.MAX_PARTICIPATION, {"cap": "0.10"}, "sim"),
            r("fx_settle", R.SETTLEMENT_LAG_SESSIONS, {"sessions": settle}),
            r("fx_limit", R.PRICE_LIMIT, {"up": "0.6", "down": "0.6"}), r("fx_tick", R.TICK_SIZE, {"bands": [[None, "0.01"]]})]


def _bar(sec: str, s: date, price, volume) -> md.Bar:
    p = D(str(price))
    return md.Bar(sec, s, p, p + D("0.05"), p - D("0.05"), p, D(str(volume)), None, 1)


def make_store(path, monkeypatch, *, settle=0, x=None, y=None, sessions=range(0, 10), actions=(), x_missing=()) -> str:
    """x / y: session index -> (price, volume); defaults X 10.00 and Y 20.00, volume 1,000,000. ``x_missing``: session
    indices without an X bar (a suspended day)."""
    x, y = x or {}, y or {}
    with Store.open(path) as st:
        for sec in (X, Y):
            master.add_version(st, C.SecurityVersion(security_id=sec, valid_from=date(2025, 1, 1), ticker=sec[-1],
                                                     origin=C.Origin.FIXTURE))
        for r in _rules(settle):
            st.put(r)
        for a in actions:
            st.put(a)
        monkeypatch.setattr(md, "utcnow", lambda: REC0)
        bars = [_bar(X, S[i], *x.get(i, (10, 1_000_000))) for i in sessions if i not in x_missing] + \
               [_bar(Y, S[i], *y.get(i, (20, 1_000_000))) for i in sessions]
        md.put_bars(st, bars, fixture_obs(), available_at=REC0)
        monkeypatch.undo()
    return path


def schedule(choices, end, cands=(CAND_A, CAND_B)) -> CR.SelectionSchedule:
    """A hand-made schedule: fold decisions ``(session index, candidate index)``."""
    return CR.SelectionSchedule(tuple(cands), CR.expand_decisions(cands, S, [(S[i], c) for i, c in choices], S[end]),
                                S[end], "given (DR-009 example)")


def run(path, sched, mult=1.0, **cfg):
    with Store.open_readonly(path) as ro:
        return CR.run_continuous(ro, {**CFG, **cfg}, sched, mult)


def fills(r):
    return [(e.event_date, e.security_id, e.event_type.value[:3], e.quantity, e.price, e.fees) for e in r.fills]


def split(sec, ex, verification=C.Verification.VERIFIED, aid="ca_split"):
    return C.CorporateAction(action_id=aid, security_id=sec, action_type=C.CorporateActionType.STOCK_SPLIT,
                             origin=C.Origin.FIXTURE, ex_date=ex, ratio_new=D(2), ratio_old=D(1), verification=verification)


def dividend(sec, ex, pay, verification=C.Verification.VERIFIED, aid="ca_div"):
    return C.CorporateAction(action_id=aid, security_id=sec, action_type=C.CorporateActionType.CASH_DIVIDEND,
                             origin=C.Origin.FIXTURE, ex_date=ex, payment_date=pay, cash_per_share=D("0.50"),
                             verification=verification)


# ------------------------------------------------------------------ Example A: T+0 switch
def test_example_a_switch_at_t0_costs_two_order_fees(tmp_path, monkeypatch):
    p = make_store(tmp_path / "a.sqlite", monkeypatch, settle=0)
    r = run(p, schedule([(2, 0), (4, 1)], 5))
    assert fills(r) == [(S[3], X, "BUY", D(999), D(10), D(2)), (S[5], X, "SEL", D(999), D(10), D(2)),
                        (S[5], Y, "BUY", D(499), D(20), D(2))]
    assert [r.equity[S[i]] for i in (2, 3, 4, 5)] == [D("10000"), D("9998.00"), D("9998.00"), D("9994.00")]
    assert r.states[S[5]]["shares"] == {Y: D(499)} and r.book.available_cash == D("14.00")
    assert (r.switches, r.switch_fees, r.fees_total) == (1, D("4.00"), D("6.00"))
    assert r.returns.loc[S[5]] == pytest.approx((9994 - 9998) / 9998)          # -0.0400%, not a stitched 0%
    assert not r.withheld and not r.rejections and r.unit == "ADAPTIVE_POLICY"
    s = run(p, schedule([(2, 0), (4, 1)], 5), 2.0)                             # stress: EGP 4 per order ID
    assert s.switch_fees == D("8.00") and [d["active"] for d in s.decisions] == [d["active"] for d in r.decisions]


# ------------------------------------------------------------------ Example B: T+2 cash drag
def test_example_b_unsettled_proceeds_do_not_fund_the_buy(tmp_path, monkeypatch):
    p = make_store(tmp_path / "b.sqlite", monkeypatch, settle=2)
    r = run(p, schedule([(2, 0), (4, 1)], 7))
    assert [f for f in fills(r) if f[0] >= S[5]] == [(S[5], X, "SEL", D(999), D(10), D(2)),
                                                    (S[7], Y, "BUY", D(499), D(20), D(2))]
    assert [r.equity[S[i]] for i in (5, 6, 7)] == [D("9996.00"), D("9996.00"), D("9994.00")]
    assert r.cash_weight.loc[S[5]] == 1.0 and r.cash_weight.loc[S[6]] == 1.0       # the drag is reported
    assert r.book.available_cash == D("14.00") and not r.rejections
    # the same interval ending at session 6: the replay rejects the remainder with its own reason
    r6 = run(p, schedule([(2, 0), (4, 1)], 6))
    assert r6.equity[S[6]] == D("9996.00") and len(r6.rejections) == 1
    oid, why = r6.rejections[0]
    assert oid.endswith(f"{Y}:B") and why.startswith("no eligible session in data after") and "unfilled 499" in why


# ------------------------------------------------------------------ Example C: partial fills, one order ID
def test_example_c_partial_fills_carry_with_one_fee(tmp_path, monkeypatch):
    p = make_store(tmp_path / "c.sqlite", monkeypatch, settle=0, y={i: (20, 500) for i in range(10)})
    r = run(p, schedule([(2, 0), (4, 1)], 7))
    ys = [f for f in fills(r) if f[1] == Y]
    assert ys == [(S[5], Y, "BUY", D(50), D(20), D(2)), (S[6], Y, "BUY", D(50), D(20), D(0)),
                  (S[7], Y, "BUY", D(50), D(20), D(0))]
    assert r.book.cash_settled == D("6994.00") and r.equity[S[7]] == D("9994.00")
    assert len({e.reference_id for e in r.fills if e.security_id == Y}) == 1
    (oid, why), = r.rejections
    assert "unfilled 349" in why and why.startswith("no eligible session in data after")


# ------------------------------------------------------------------ Example D: split after a complete buy
def test_example_d_split_of_a_security_bought_in_the_interval(tmp_path, monkeypatch):
    p = make_store(tmp_path / "d.sqlite", monkeypatch, x={i: (5, 1_000_000) for i in range(7, 10)},
                   actions=[split(X, S[7])])
    sched = schedule([(4, 0)], 9)
    r = run(p, sched)
    assert fills(r) == [(S[5], X, "BUY", D(999), D(10), D(2))]
    adj = [e for e in r.events if e.event_type == C.LedgerEventType.SHARE_ADJUSTMENT]
    assert [(e.event_date, e.quantity, e.price) for e in adj] == [(S[7], D(999), D(2))]
    assert r.states[S[7]]["shares"] == {X: D(1998)} and r.equity[S[7]] == D("9998.00") and r.equity[S[9]] == D("9998.00")
    assert not r.cancellations and not r.withheld
    s = run(p, sched, 2.0)
    assert s.equity[S[9]] == D("9996.00") and s.book.cash_settled == D("6.00")


# ------------------------------------------------------------------ Example E: split with a partial remainder
def _store_e(tmp_path, monkeypatch, verification=C.Verification.VERIFIED):
    y = {i: (20, 500) for i in range(7)} | {i: (10, 1000) for i in range(7, 10)}
    return make_store(tmp_path / f"e_{verification.value}.sqlite", monkeypatch, y=y,
                      actions=[split(Y, S[7], verification)])


def test_example_e_split_cancels_and_replaces_with_remaining_lifetime(tmp_path, monkeypatch):
    p = _store_e(tmp_path, monkeypatch)
    sched = schedule([(4, 1)], 9)
    r = run(p, sched)
    o1 = f"{S[4]}:{Y}:B"
    o2 = f"{o1}~{S[7].isoformat()}"
    assert [(e.event_date, e.reference_id, e.quantity, e.price, e.fees) for e in r.fills] == [
        (S[5], o1, D(50), D(20), D(2)), (S[6], o1, D(50), D(20), D(0)),
        (S[7], o2, D(100), D(10), D(2)), (S[8], o2, D(100), D(10), D(0)), (S[9], o2, D(100), D(10), D(0))]
    (c,) = r.cancellations
    assert (c["order_id"], c["reason"], c["executed"], c["remaining"], c["session"]) == \
        (o1, CR.CANCELLED_FOR_ACTION, D(100), D(399), S[7])
    # O2: the remaining EGP target 10,000 - 2,000 - 2 = 7,998.00, O1's remaining carry of 3 sessions (7 to 9)
    assert (c["replaced_by"], c["replacement_target"], c["replacement_wait"], c["replacement_carry"]) == \
        (o2, D("7998.00"), 3, 3)
    (oid, why), = r.rejections                                  # O2's remainder 499 at the interval end
    assert oid == o2 and "unfilled 499" in why
    assert r.book.cash_settled == D("4996.00") and r.states[S[9]]["shares"] == {Y: D(500)}
    assert r.equity[S[9]] == D("9996.00") and r.fees_total == D("4.00") and not r.withheld
    s = run(p, sched, 2.0)
    assert (s.equity[S[9]], s.fees_total, s.book.cash_settled) == (D("9992.00"), D("8.00"), D("4992.00"))
    assert [e.quantity for e in s.fills] == [D(50), D(50), D(100), D(100), D(100)]
    assert s.cancellations[0]["replacement_target"] == D("7996.00")           # 10,000 - 2,000 - 4


def test_example_e_without_a_sourced_factor_is_withheld(tmp_path, monkeypatch):
    p = _store_e(tmp_path, monkeypatch, C.Verification.UNVERIFIED)
    r = run(p, schedule([(4, 1)], 9))
    (c,) = r.cancellations
    assert c["reason"] == CR.UNSUPPORTED_ACTION_ADJUSTMENT and c["executed"] == D(100)
    assert all(e.reference_id == f"{S[4]}:{Y}:B" for e in r.fills) and len(r.fills) == 2       # no O2
    assert r.withheld and r.withheld[0].startswith(CR.UNSUPPORTED_ACTION_ADJUSTMENT)
    assert r.metrics()["result_withheld"] == 1.0


# ------------------------------------------------------------------ Example F: confirmed cash dividend
def _store_f(tmp_path, monkeypatch, verification=C.Verification.VERIFIED):
    x = {i: (10, 500) for i in range(7)} | {i: (D("9.50"), 500) for i in range(7, 10)}
    return make_store(tmp_path / f"f_{verification.value}.sqlite", monkeypatch, x=x,
                      actions=[dividend(X, S[7], S[9], verification)])


def test_example_f_dividend_keeps_the_order_id_and_books_entitlement_and_payment(tmp_path, monkeypatch):
    p = _store_f(tmp_path, monkeypatch)
    sched = schedule([(4, 0)], 9)
    r = run(p, sched)
    o1 = f"{S[4]}:{X}:B"
    assert [(e.event_date, e.reference_id, e.quantity, e.price, e.fees) for e in r.fills] == [
        (S[5], o1, D(50), D(10), D(2)), (S[6], o1, D(50), D(10), D(0)), (S[7], o1, D(50), D("9.5"), D(0)),
        (S[8], o1, D(50), D("9.5"), D(0)), (S[9], o1, D(50), D("9.5"), D(0))]
    ent = [e for e in r.events if e.event_type == C.LedgerEventType.DIVIDEND_ENTITLEMENT]
    pay = [e for e in r.events if e.event_type == C.LedgerEventType.DIVIDEND_PAYMENT]
    assert [(e.event_date, e.quantity, e.amount) for e in ent] == [(S[7], D(100), D("50.00"))]
    assert [(e.event_date, e.amount) for e in pay] == [(S[9], D("50.00"))]
    assert r.equity[S[7]] == D("9998.00") and r.equity[S[9]] == D("9998.00")
    assert r.book.cash_settled == D("7623.00") and r.states[S[9]]["shares"] == {X: D(250)} and not r.book.receivables
    assert not r.cancellations and not r.withheld and r.fees_total == D("2.00")
    (oid, why), = r.rejections
    assert oid == o1 and "unfilled 749" in why                  # O1's own contractual end, no replacement
    s = run(p, sched, 2.0)
    assert (s.equity[S[9]], s.fees_total, s.book.cash_settled) == (D("9996.00"), D("4.00"), D("7621.00"))


def test_example_f_unconfirmed_dividend_withholds_but_leaves_the_order(tmp_path, monkeypatch):
    p = _store_f(tmp_path, monkeypatch, C.Verification.UNVERIFIED)
    r = run(p, schedule([(4, 0)], 9))
    assert [e.quantity for e in r.fills] == [D(50)] * 5 and len({e.reference_id for e in r.fills}) == 1
    assert not [e for e in r.events if e.event_type == C.LedgerEventType.DIVIDEND_ENTITLEMENT]
    assert r.withheld and r.withheld[0].startswith(CR.DIVIDEND_UNCONFIRMED)


def test_two_actions_of_one_security_on_one_session_are_refused(tmp_path, monkeypatch):
    p = make_store(tmp_path / "two.sqlite", monkeypatch, x={i: (5, 1_000_000) for i in range(7, 10)},
                   actions=[split(X, S[7]), dividend(X, S[7], S[9])])
    r = run(p, schedule([(4, 0)], 9))
    assert r.withheld and "2 actions" in r.withheld[0]
    assert not [e for e in r.events if e.event_type in (C.LedgerEventType.SHARE_ADJUSTMENT,
                                                        C.LedgerEventType.DIVIDEND_ENTITLEMENT)]


# ------------------------------------------------------------------ causality and one book
def test_future_values_change_nothing_before_them(tmp_path, monkeypatch):
    """DR-009 section 10.1: different (extreme) bars after session 6 leave every decision, fill and mark through 6."""
    y = {i: (20, 500) for i in range(10)}
    a = make_store(tmp_path / "base.sqlite", monkeypatch, y=y)
    b = make_store(tmp_path / "wild.sqlite", monkeypatch,
                   y=y | {i: (900_000, 1) for i in range(7, 10)}, x={i: (D("0.01"), 10**9) for i in range(7, 10)})
    sched = schedule([(2, 0), (4, 1)], 9)
    ra, rb = run(a, sched), run(b, sched)
    upto = lambda r: ([(d["session"], d["ranked"], d["orders"], d["equity"]) for d in r.decisions],  # noqa: E731
                      [f for f in fills(r) if f[0] <= S[6]], {s: v for s, v in r.equity.items() if s <= S[6]})
    assert upto(ra) == upto(rb)
    assert ra.equity[S[9]] != rb.equity[S[9]]                    # the control: the future itself differs


def test_revision_recorded_after_a_decision_does_not_change_it(tmp_path, monkeypatch):
    """DR-009 section 10.2: with knowledge=recorded a bar revised after the cutoff leaves the decision and its orders."""
    p = make_store(tmp_path / "rev.sqlite", monkeypatch)
    sched = schedule([(2, 0), (4, 1)], 6)
    before = run(p, sched)

    def revise(path, when):
        with Store.open(path) as st:
            monkeypatch.setattr(md, "utcnow", lambda: when)
            md.put_bars(st, [_bar(Y, S[4], 5, 1_000_000)], fixture_obs("obs_rev"), available_at=when)  # Y now below X
            monkeypatch.undo()

    key = lambda r: [(d["session"], d["ranked"], d["orders"], d["equity"]) for d in r.decisions]  # noqa: E731
    revise(p, RN._cutoff(S[4]) + timedelta(seconds=1))
    assert key(run(p, sched)) == key(before)
    early = make_store(tmp_path / "rev_early.sqlite", monkeypatch)       # control: known before the cutoff, it decides
    revise(early, RN._cutoff(S[4]) - timedelta(hours=1))
    assert key(run(early, sched)) != key(before)


def test_one_book_equals_the_pure_rebuild_of_its_events_every_session(tmp_path, monkeypatch):
    """DR-009 section 10.5: nothing is re-initialised at a switch or a boundary; the owned book is the rebuild."""
    p = make_store(tmp_path / "one.sqlite", monkeypatch, settle=2, y={i: (20, 500) for i in range(7)} |
                   {i: (10, 1000) for i in range(7, 10)}, actions=[split(Y, S[7])])
    r = run(p, schedule([(2, 0), (4, 1)], 9))
    with Store.open_readonly(p) as ro:
        rb = RN._Context(ro, CAND_A["expr"], {**RN.DEFAULT_CONFIG, **CFG}).rulebook
    pol = SettlementPolicy.from_rulebook(rb, S[:10])
    for s in r.sessions:
        assert CR._state(rebuild(r.events, s, pol)) == r.states[s], s
    d2 = next(d for d in r.decisions if d["session"] == S[4])
    assert d2["switch"] and d2["equity"] == r.equity[S[4]]       # the switch decision sees the carried book
    assert r.cancellations and r.cancellations[0]["reason"] == CR.CANCELLED_FOR_ACTION


def test_stress_replays_the_frozen_schedule(tmp_path, monkeypatch):
    p = make_store(tmp_path / "st.sqlite", monkeypatch, y={i: (20, 500) for i in range(10)})
    sched = schedule([(2, 0), (4, 1)], 9)
    base, stress = run(p, sched), run(p, sched, 2.0)
    assert base.schedule_hash == stress.schedule_hash == sched.schedule_hash
    assert [(d["session"], d["active"], d["orders"]) for d in base.decisions] == \
        [(d["session"], d["active"], d["orders"]) for d in stress.decisions]
    assert stress.fees_total == 2 * base.fees_total
