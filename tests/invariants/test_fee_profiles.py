"""Owner fee profile ``owner-flat-egp2``: EGP 2 once per executed order ID, other fees excluded (owner instruction of
2026-10-05, docs/handoff/review_m4/USER_COST_MODEL_OVERRIDE.md). Every number is hand-calculated in comments.

Replay scenarios reuse the FIXTURE rules of test_execution_replay (labelled test values: lot 10, cap 10%,
settlement 2 sessions); under the flat profile their cost rules are not used, everything else is.
"""
from __future__ import annotations

from datetime import date as d_
from decimal import Decimal as Dec

import pytest

from egxlab import contracts as C
from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.execution import fees as F
from egxlab.execution.replay import Order, ReplayParams, simulate
from egxlab.execution.rules import LAB_SCOPE, RuleBook, UnknownRule
from egxlab.ingest.demo import build_demo
from egxlab.ledger import writer as lw
from egxlab.ledger.book import SettlementPolicy
from tests.invariants.test_execution_replay import CASH, REC, S, book, frame, rb

pytestmark = pytest.mark.invariant
FLAT = F.cost_model("owner-flat-egp2", rb())
LABEL = "Modeled fees: EGP 2 per executed order; other fees excluded."


def params(**kw) -> ReplayParams:
    return ReplayParams(participation_cap=Dec("0.1"), origin=C.Origin.FIXTURE, recorded_at=REC, cost_model=FLAT, **kw)


# SEC_A: 5,000 shares traded each session at 10.00 -> cap 10% = 500 per session
EVEN = {s: (10.0, 10.2, 9.8, 10.0, 5000) for s in S[:6]}


def test_profile_is_owner_model_default_and_never_verified():
    p = F.get_profile()
    assert (p.profile_id, p.status, p.fixed_per_order, p.currency, p.label) == ("owner-flat-egp2", "OWNER_MODEL", Dec("2.00"), "EGP", LABEL)
    assert p.result_basis == "after modeled fees" and "stamp duty" in p.excluded
    assert load_settings().cost_profile == "owner-flat-egp2"
    with pytest.raises(F.CostProfileError):
        F.FeeProfile.from_dict({**p.describe(), "excluded": list(p.excluded), "status": C.Verification.VERIFIED.value})
    with pytest.raises(F.CostProfileError):
        F.get_profile("no-such-profile")


def test_three_partial_fills_of_one_order_cost_egp_2():
    o = Order("o1", "SEC_A", "BUY", S[0], quantity=Dec(1500))
    res = simulate([o], frame(EVEN), rb(), book(CASH), params(carry_sessions=2))
    # 03-02, 03-03, 03-04: 500 @ 10.00 each; fee 2.00 on the first execution, 0 on the next two
    assert [(f.event_date, f.quantity, f.fees) for f in res.fills] == [(S[1], Dec(500), Dec("2.00")), (S[2], Dec(500), Dec("0.00")),
                                                                     (S[3], Dec(500), Dec("0.00"))]
    assert sum(f.fees for f in res.fills) == Dec("2.00") and res.rejections == []
    # cost basis 15,000.00 + 2.00; cash 100,000.00 - 15,002.00 (settled by 03-08)
    assert res.book.cost_basis["SEC_A"] == Dec("15002.00") and res.book.cash_settled == Dec("84998.00")
    # a remainder treated as a NEW order (new ID) each session is charged again: 3 orders -> 6.00
    res = simulate([o], frame(EVEN), rb(), book(CASH), params(carry_sessions=2, carry_is_new_order=True))
    assert [f.fees for f in res.fills] == [Dec("2.00")] * 3


def test_buy_then_sell_costs_egp_4_and_replacement_order_is_new():
    orders = [Order("b1", "SEC_A", "BUY", S[0], quantity=Dec(100)), Order("s1", "SEC_A", "SELL", S[2], quantity=Dec(100))]
    res = simulate(orders, frame(EVEN), rb(), book(CASH), params())
    # buy 100 @ 10.00 on 03-02 (fee 2.00); sell 100 @ 10.00 on 03-04 (fee 2.00): 4.00 in modeled fees
    assert [(f.reference_id, f.event_date, f.fees) for f in res.fills] == [("b1", S[1], Dec("2.00")), ("s1", S[3], Dec("2.00"))]
    assert res.book.fees_total == Dec("4.00") and res.book.realized_pnl == Dec("-4.00")
    # a replacement order with a new ID is another order: 2.00 more
    rep = [orders[0], Order("b1-replacement", "SEC_A", "BUY", S[0], quantity=Dec(100))]
    res = simulate(rep, frame(EVEN), rb(), book(CASH), params())
    assert [f.fees for f in res.fills] == [Dec("2.00"), Dec("2.00")]


def test_unfilled_cancelled_order_costs_nothing():
    # data ends at the signal session: no eligible session, nothing fills, no fee
    res = simulate([Order("c1", "SEC_A", "BUY", S[0], quantity=Dec(100))], frame({S[0]: EVEN[S[0]]}, sec_b=False), rb(),
                   book(CASH), params())
    assert res.fills == [] and res.book.fees_total == Dec(0) and len(res.rejections) == 1
    oc = FLAT.order_costs("BUY", [])
    assert oc.total == Dec(0) and oc.lines == () and oc.rule_ids == ()


def test_fees_attributed_once_per_order_by_order_costs():
    oc = FLAT.order_costs("SELL", [(Dec(300), Dec("10.00"), S[1]), (Dec(200), Dec("10.10"), S[1]), (Dec(100), Dec("9.90"), S[2])])
    assert oc.total == Dec("2.00") and [e.total for e in oc.executions] == [Dec("2.00"), Dec(0), Dec(0)]
    assert oc.attributed_total == oc.total and oc.unknown == ()
    # a trade in another currency is not covered by an EGP profile: blocks in strict mode, listed as unknown otherwise
    usd = LAB_SCOPE.with_(currency="USD")
    with pytest.raises(UnknownRule):
        FLAT.costs("BUY", Dec(1), Dec(1), S[1], usd)
    assert FLAT.costs("BUY", Dec(1), Dec(1), S[1], usd, strict=False).unknown


def test_after_fee_result_depends_on_trade_size():
    small, notional_s = F.round_trip(FLAT, Dec(100), Dec("10.00"), S[1])      # EGP 1,000 round trip
    big, notional_b = F.round_trip(FLAT, Dec(10000), Dec("10.00"), S[1])      # EGP 100,000 round trip
    assert (small, notional_s, big, notional_b) == (Dec("4.00"), Dec("1000.00"), Dec("4.00"), Dec("100000.00"))
    gross = 0.01                                                               # +1.00% median gross opportunity
    net_small, net_big = gross - float(small / notional_s), gross - float(big / notional_b)
    assert net_small == pytest.approx(0.006) and net_big == pytest.approx(0.00996) and net_small != net_big
    # cost stress doubles the flat fee
    assert F.round_trip(FLAT.scaled(2.0), Dec(100), Dec("10.00"), S[1])[0] == Dec("8.00")


def test_execution_mechanics_unchanged_by_fee_profile():
    """Prices, quantities (participation cap, lots), skipped sessions and settlement dates are the same under the RuleBook
    fee schedule and the flat profile; only fees differ."""
    susp = {S[0]: (19.0, 19.6, 18.9, 19.5, 10000), S[2]: (19.5, 19.5, 19.5, 19.5, 0),
            S[3]: (20.0, 20.5, 19.8, 20.2, 5055), S[4]: (21.0, 21.2, 20.9, 21.0, 2000)}
    o = Order("o1", "SEC_A", "BUY", S[0], quantity=Dec(800))
    rules_res = simulate([o], frame(susp), rb(), book(CASH), ReplayParams(participation_cap=Dec("0.1"), carry_sessions=1, recorded_at=REC))
    flat_res = simulate([o], frame(susp), rb(), book(CASH), params(carry_sessions=1))

    def mech(r):
        return [(f.event_date, f.quantity, f.price, f.settlement_date) for f in r.fills]
    assert mech(flat_res) == mech(rules_res) == [(S[3], Dec(500), Dec("20.0"), S[5]), (S[4], Dec(200), Dec("21.0"), S[6])]
    assert [f.fees for f in rules_res.fills] == [Dec("15.00"), Dec("6.30")]     # RuleBook schedule (test_execution_replay)
    assert [f.fees for f in flat_res.fills] == [Dec("2.00"), Dec("0.00")]       # one order, EGP 2
    assert flat_res.notes == rules_res.notes and [w for _, w in flat_res.rejections] == [w for _, w in rules_res.rejections]


def test_real_mode_tick_lot_settlement_stay_gated_under_flat_profile():
    empty = RuleBook([], allow_origins={C.Origin.REAL})
    flat = F.cost_model("owner-flat-egp2", empty)
    assert flat.costs("BUY", Dec(100), Dec("10.00"), S[1]).total == Dec("2.00")        # fees known without any rule
    res = simulate([Order("o1", "SEC_A", "BUY", S[0], quantity=Dec(100))], frame(EVEN), empty, book(CASH),
                   ReplayParams(origin=C.Origin.FIXTURE, recorded_at=REC, cost_model=flat))
    assert res.fills == [] and res.rejections[0][1] == "unknown rule: LOT_SIZE"
    with pytest.raises(UnknownRule):
        empty.tick(Dec("10.00"), S[1])
    assert SettlementPolicy.from_rulebook(empty, S).settlement_date(S[1])[0] is None


@pytest.fixture
def demo(tmp_path):
    st = load_settings(home=tmp_path / "home", mode="demo")
    s = Store.open(st.db_path)
    build_demo(s, sessions=260)
    pipeline.seed_demo_ledger(s)
    yield s, st
    s.close()


def test_daily_report_uses_profile_per_security_size_and_keeps_actual_fees(demo):
    s, st = demo
    pipeline.register_demo_strategy(s)
    before = [(e.event_id, e.fees) for e in lw.events(s, C.Lane.ACTUAL, st.account_id)]
    r = pipeline.run_daily(s, st)
    body = r.report.body
    after = {e.event_id: e.fees for e in lw.events(s, C.Lane.ACTUAL, st.account_id)}
    assert before and all(after[i] == f for i, f in before)                      # entered fees never rewritten
    assert body["cost_model"]["profile_id"] == "owner-flat-egp2" and body["cost_model"]["status"] == "OWNER_MODEL"
    assert not any(f.startswith("COST_RULES_UNKNOWN") for f in body["coverage"]["flags"])
    sized = [c for c in body["cards"] if c["modeled_round_trip"]]
    assert len(sized) >= 2
    for c in sized:
        rt = c["modeled_round_trip"]
        assert Dec(rt["fees"]) == Dec("4.00") and rt["orders"] == 2                # one buy + one sell order, EGP 2 each
        assert rt["rate"] == pytest.approx(4.0 / float(rt["notional"]))
        if c["gross_opportunity"] is not None:
            assert c["net_opportunity"] == pytest.approx(c["gross_opportunity"] - rt["rate"])
        assert c["net_basis"] == "after modeled fees"
    assert len({c["modeled_round_trip"]["rate"] for c in sized}) > 1                 # trade-size dependent
    for c in body["cards"]:
        if c["modeled_round_trip"] is None:
            assert c["net_opportunity"] is None                                     # no size, no generic round trip
        assert "after costs" not in c["reason"]
    md = r.paths["md"].read_text(encoding="utf-8")
    assert LABEL in md and "after modeled fees" in md and "not after all actual costs" in md
    assert pipeline.verify_report(s, r.report.report_id, r.paths["json"]) == []


def test_real_report_does_not_flag_fees_unknown_under_flat_profile(tmp_path):
    st = load_settings(home=tmp_path / "home", mode="real")
    s = Store.open(st.db_path)
    r = pipeline.run_daily(s, st)
    flags = r.report.body["coverage"]["flags"]
    assert not any(f.startswith("COST_RULES_UNKNOWN") for f in flags) and r.report.body["cost_model"]["label"] == LABEL
    st_rules = load_settings(home=tmp_path / "home2", mode="real", cost_profile="rulebook")
    s2 = Store.open(st_rules.db_path)
    assert any(f.startswith("COST_RULES_UNKNOWN") for f in pipeline.run_daily(s2, st_rules).report.body["coverage"]["flags"])
    s.close()
    s2.close()


def test_usd_quoted_security_is_flagged_alone_not_report_wide(tmp_path):
    """The EGP-denominated owner profile does not price a USD-quoted line (no FX assumption): that security gets
    FEES_NOT_MODELED and no net estimate; the report as a whole does not claim fees are unknown."""
    from egxlab.ingest.csv_import import import_csv
    from tests.invariants.test_real_mode_csv_route import _sessions, _write

    st = load_settings(home=tmp_path / "home", mode="real")
    s = Store.open(st.db_path)
    hdr = "security_id,valid_from,valid_to,ticker,isin,name_en,name_ar,issuer_id,sector,currency,status,aliases"
    import_csv(s, _write(tmp_path / "securities.csv", hdr, ["T1,2026-01-01,,TSTA,,Test Alpha,,I1,Banks,EGP,LISTED,",
                                                            "T2,2026-01-01,,TSTU,,Test Usd,,I2,Banks,USD,LISTED,"], "securities"))
    rows = [f"{t},{d.isoformat()},{p},{p},{p},{p},100000,,50,{c},{c}," for d in _sessions(30) for t, p, c in (("TSTA", 20.0, "EGP"), ("TSTU", 0.5, "USD"))]
    import_csv(s, _write(tmp_path / "prices.csv", "security_ref,date,open,high,low,close,volume,value_traded,trades,currency,unit,published_at",
                         rows, "prices"))
    body = pipeline.run_daily(s, st).report.body
    s.close()
    assert not any(f.startswith("COST_RULES_UNKNOWN") for f in body["coverage"]["flags"])
    flagged = {c["ticker"]: [f for f in c["coverage_flags"] if f.startswith("FEES_NOT_MODELED")] for c in body["cards"]}
    assert flagged["TSTA"] == [] and len(flagged["TSTU"]) == 1 and "USD" in flagged["TSTU"][0]


@pytest.mark.parametrize("broker", ["thndr", None], ids=["broker-configured", "broker-unset"])
def test_broker_schedule_profile_uses_owner_settings_in_the_report_check(tmp_path, broker):
    """Optional ``egx-broker-schedule`` profile in real mode with a complete synthetic VERIFIED schedule (REAL origin,
    sha256 evidence; test values, not real tariffs). The applicability check must use the owner's broker/plan settings:
    configured -> fees known (no COST_RULES_UNKNOWN, no FEES_NOT_MODELED); broker unset -> the broker-scoped brokerage
    rule cannot apply -> blocked report-wide."""
    from egxlab.ingest.csv_import import import_csv
    from tests.invariants.test_real_mode_csv_route import _sessions, _write
    from tests.unit.test_fee_schedule_gates import schedule

    st = load_settings(home=tmp_path / "home", mode="real", cost_profile="egx-broker-schedule", broker=broker,
                       broker_plan="standard" if broker else None)
    s = Store.open(st.db_path)
    hdr = "security_id,valid_from,valid_to,ticker,isin,name_en,name_ar,issuer_id,sector,currency,status,aliases"
    import_csv(s, _write(tmp_path / "securities.csv", hdr, ["T1,2026-01-01,,TSTA,,Test Alpha,,I1,Banks,EGP,LISTED,"], "securities"))
    rows = [f"TSTA,{d.isoformat()},20,20,20,20,100000,,50,EGP,EGP," for d in _sessions(30)]
    import_csv(s, _write(tmp_path / "prices.csv", "security_ref,date,open,high,low,close,volume,value_traded,trades,currency,unit,published_at",
                         rows, "prices"))
    with s.tx():
        for r in schedule(real=True).rules:
            s.put(r.model_copy(update={"effective_from": d_(2020, 1, 1)}))
    body = pipeline.run_daily(s, st).report.body
    s.close()
    assert body["cost_model"]["profile_id"] == "egx-broker-schedule"
    blocked = [f for f in body["coverage"]["flags"] if f.startswith("COST_RULES_UNKNOWN")]
    card_flags = [f for c in body["cards"] for f in c["coverage_flags"] if f.startswith("FEES_NOT_MODELED")]
    if broker:
        assert blocked == [] and card_flags == []
    else:
        assert len(blocked) == 1 and "broker" in blocked[0]
