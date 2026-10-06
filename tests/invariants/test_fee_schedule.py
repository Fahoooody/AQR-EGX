"""Fee schedule, rule scope/applicability and usability invariants.

Every rule built here is a clearly-labelled FIXTURE (test values, NOT evidence of real EGX/broker terms)
unless the test is about REAL-origin refusal. All expected amounts are hand-computed in comments.
"""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timezone
from decimal import Decimal as Dec
from pathlib import Path

import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab.execution.replay import Order, ReplayParams, simulate
from egxlab.execution.rules import (LAB_SCOPE, AmbiguousRule, RuleBook, ScopeError, TradeContext, UnknownRule, parse_scope,
                                    reconcile)
from egxlab.ingest import csv_import as CI
from egxlab.ledger.book import SettlementPolicy, rebuild

pytestmark = pytest.mark.invariant
R = C.RuleType
ROOT = Path(__file__).resolve().parents[2]
D0 = date(2026, 3, 1)
FX = frozenset({C.Origin.FIXTURE})
EVIDENCE = "https://test.invalid/notice sha256:" + "0f" * 32 + " retrieved 2026-01-02T00:00:00+00:00 evidence:ev1"


def rule(rid, rt, value, scope="market=EGX", frm=date(2020, 1, 1), origin=C.Origin.FIXTURE, **kw):
    return C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope=scope, value=value, effective_from=frm, origin=origin, **kw)


# ------------------------------------------------------------------------------------------- scope grammar
def test_scope_grammar_structured_and_legacy():
    assert parse_scope("market=EGX;broker=thndr;plan=standard;component=brokerage").constraints == (
        ("broker", "thndr"), ("component", "brokerage"), ("market", "EGX"), ("plan", "standard"))
    assert parse_scope("EGX").constraints == (("market", "EGX"),)
    assert dict(parse_scope("EGX:equities").constraints) == {"market": "EGX", "instrument": "equity"}
    assert dict(parse_scope("EGX:listed_equities").constraints) == {"market": "EGX", "instrument": "equity"}
    assert dict(parse_scope("broker:thndr").constraints) == {"broker": "thndr"}
    assert dict(parse_scope("EGX:main_market_high_and_moderate_activity").constraints) == {"market": "EGX", "segment": "main_high_moderate"}
    assert parse_scope("sim").sim and parse_scope("").constraints == ()
    for bad in ("t", "venue=EGX", "market=EGX;market=X", "broker=", "EGX:bonds"):
        with pytest.raises(ScopeError):
            parse_scope(bad)
    # an unparseable scope blocks the lookup instead of being ignored
    with pytest.raises(UnknownRule, match="unparseable scope"):
        RuleBook([rule("c", R.LOT_SIZE, {"lot": 1}, scope="t")], allow_origins=FX).lot(D0)


# --------------------------------------------------------------------------------------------- usability
def test_real_rules_need_verified_and_primary_evidence():
    lot = {"lot": 1}
    real = frozenset({C.Origin.REAL})
    unver = rule("u", R.LOT_SIZE, lot, origin=C.Origin.REAL)
    no_ev = rule("n", R.LOT_SIZE, lot, origin=C.Origin.REAL, verification=C.Verification.VERIFIED, primary_source="broker tariff doc #T-1")
    ok = rule("v", R.LOT_SIZE, lot, origin=C.Origin.REAL, verification=C.Verification.VERIFIED, primary_source=EVIDENCE)
    with pytest.raises(UnknownRule, match="UNVERIFIED"):
        RuleBook([unver], allow_origins=real).lot(D0)
    with pytest.raises(UnknownRule, match="no primary evidence"):
        RuleBook([no_ev], allow_origins=real).lot(D0)
    assert RuleBook([ok], allow_origins=real).lot(D0) == 1
    # MANUAL is held to the same bar
    man = no_ev.model_copy(update={"origin": C.Origin.MANUAL})
    with pytest.raises(UnknownRule, match="no primary evidence"):
        RuleBook([man], allow_origins={C.Origin.MANUAL}).lot(D0)
    # 'sim' scope is a simulation assumption: a REAL lot rule cannot hide behind it
    sim_real = ok.model_copy(update={"scope": "sim", "rule_id": "s"})
    with pytest.raises(UnknownRule, match="sim"):
        RuleBook([sim_real], allow_origins=real).lot(D0)
    # FIXTURE rules are usable unverified, but only when explicitly allowed
    fx = rule("f", R.LOT_SIZE, lot)
    assert RuleBook([fx], allow_origins=FX).lot(D0) == 1
    with pytest.raises(UnknownRule, match="FIXTURE rule refused"):
        RuleBook([fx]).lot(D0)


def test_verified_twin_wins_but_newer_or_more_specific_unverified_blocks():
    real = frozenset({C.Origin.REAL})
    v = dict(origin=C.Origin.REAL, verification=C.Verification.VERIFIED, primary_source=EVIDENCE)
    twin_u = rule("lot-research", R.LOT_SIZE, {"lot": 5}, origin=C.Origin.REAL, frm=date(2026, 1, 1))
    twin_v = rule("lot-research-verified", R.LOT_SIZE, {"lot": 1}, frm=date(2026, 1, 1), **v)
    assert RuleBook([twin_u, twin_v], allow_origins=real).lot(D0) == 1           # unverified research twin set aside
    newer_u = rule("lot-newer", R.LOT_SIZE, {"lot": 10}, origin=C.Origin.REAL, frm=date(2026, 2, 1))
    with pytest.raises(UnknownRule, match="lot-newer is UNVERIFIED"):               # never falls back to the older version
        RuleBook([twin_v, newer_u], allow_origins=real).lot(D0)
    specific_u = rule("lot-ccy", R.LOT_SIZE, {"lot": 10}, scope="market=EGX;currency=EGP", origin=C.Origin.REAL)
    with pytest.raises(UnknownRule, match="lot-ccy is UNVERIFIED"):
        RuleBook([twin_v, specific_u], allow_origins=real).lot(D0, LAB_SCOPE.with_(currency="EGP"))


# ------------------------------------------------------------------------------------------ applicability
def test_unknown_applicability_blocks_and_most_specific_wins():
    rb = RuleBook([rule("lim-generic", R.PRICE_LIMIT, {"up": "0.2", "down": "0.2"}),
                   rule("lim-low", R.PRICE_LIMIT, {"up": "0.05", "down": "0.05"}, scope="market=EGX;segment=low_activity")],
                  allow_origins=FX)
    with pytest.raises(UnknownRule, match="context has no segment") as ei:     # segment unknown: never guessed
        rb.get(R.PRICE_LIMIT, D0, LAB_SCOPE)
    assert "lim-low" in ei.value.detail
    assert rb.get(R.PRICE_LIMIT, D0, LAB_SCOPE.with_(segment="low_activity")).rule_id == "lim-low"     # most specific
    assert rb.get(R.PRICE_LIMIT, D0, LAB_SCOPE.with_(segment="main_high_moderate")).rule_id == "lim-generic"
    # a rule for another market does not apply; with nothing else it is unknown
    other = RuleBook([rule("x", R.LOT_SIZE, {"lot": 1}, scope="market=XYZ")], allow_origins=FX)
    with pytest.raises(UnknownRule, match="no version applies"):
        other.lot(D0, LAB_SCOPE)
    # latest effective_from wins among equally specific matches; equal date -> ambiguous
    rb2 = RuleBook([rule("l1", R.LOT_SIZE, {"lot": 1}), rule("l2", R.LOT_SIZE, {"lot": 10}, frm=date(2026, 1, 1))], allow_origins=FX)
    assert rb2.lot(D0) == 10
    with pytest.raises(AmbiguousRule):
        RuleBook([rule("l1", R.LOT_SIZE, {"lot": 1}), rule("l3", R.LOT_SIZE, {"lot": 2})], allow_origins=FX).lot(D0)


def test_thndr_trader_contradiction_is_ambiguous_and_unknown_plan_blocks():
    """Public candidate rows (FIXTURE here) for the Trader plan: two interpretations, same scope and date."""
    sc = "market=EGX;broker=thndr;plan=trader;component=brokerage"
    rb = RuleBook([rule("std", R.COMMISSION, {"level": "order", "rate": "0.001", "fixed": "2"},
                        scope="market=EGX;broker=thndr;plan=standard;component=brokerage"),
                   rule("trader-min", R.COMMISSION, {"level": "order", "rate": "0.001", "min": "2"}, scope=sc),
                   rule("trader-fixed", R.COMMISSION, {"level": "order", "rate": "0.001", "fixed": "2"}, scope=sc)], allow_origins=FX)
    thndr = LAB_SCOPE.with_(broker="thndr")
    with pytest.raises(UnknownRule, match="context has no plan"):
        rb.get(R.COMMISSION, D0, thndr, component="brokerage")
    with pytest.raises(AmbiguousRule, match="trader-fixed, trader-min"):
        rb.get(R.COMMISSION, D0, thndr.with_(plan="trader"), component="brokerage")
    assert rb.get(R.COMMISSION, D0, thndr.with_(plan="standard"), component="brokerage").rule_id == "std"
    with pytest.raises(UnknownRule, match="context has no broker, plan"):
        rb.get(R.COMMISSION, D0, LAB_SCOPE, component="brokerage")


# --------------------------------------------------------------------------------------------- fee model
EX3 = [(Dec(100), Dec("10.00"), date(2026, 3, 1)), (Dec(250), Dec("10.10"), date(2026, 3, 2)), (Dec(50), Dec("10.05"), date(2026, 3, 3))]
# notionals 1,000.00 / 2,525.00 / 502.50; cumulative 1,000.00 / 3,525.00 / 4,027.50


def fee_book(**over):
    rs = {"c": rule("c", R.COMMISSION, {"level": "order", "rate": "0.001", "fixed": "2"}),
          "x": rule("x", R.EXCHANGE_FEE, {"level": "execution", "rate": "0.0002", "min": "0.25"}, scope="market=EGX;component=PEREXEC"),
          "t": rule("t", R.TAX, {"level": "execution", "buy_rate": "0", "sell_rate": "0.0005"})}
    rs.update(over)
    return RuleBook([r for r in rs.values() if r is not None], allow_origins=FX)


def test_order_filled_in_three_executions_hand_computed():
    oc = fee_book().order_costs("SELL", EX3, LAB_SCOPE)
    # brokerage (order level): A(cum) = money(0.001*cum + 2): 3.00, 5.525->5.53, 6.0275->6.03 -> attributions 3.00, 2.53, 0.50
    # PEREXEC (execution level, min 0.25): 0.20->0.25, 0.505->0.51, 0.1005->0.10->0.25 = 1.01
    # sell tax (execution level 0.05%): 0.50, 1.2625->1.26, 0.25125->0.25 = 2.01
    assert [x.commission for x in oc.executions] == [Dec("3.00"), Dec("2.53"), Dec("0.50")]
    assert [x.exchange_fee for x in oc.executions] == [Dec("0.25"), Dec("0.51"), Dec("0.25")]
    assert [x.tax for x in oc.executions] == [Dec("0.50"), Dec("1.26"), Dec("0.25")]
    assert [x.total for x in oc.executions] == [Dec("3.75"), Dec("4.30"), Dec("1.00")]
    assert oc.by_component() == {"COMMISSION": Dec("6.03"), "EXCHANGE_FEE:PEREXEC": Dec("1.01"), "TAX": Dec("2.01")}
    assert oc.total == Dec("9.05") == oc.attributed_total                         # fill-by-fill booking sums exactly
    order_lines = [x for x in oc.lines if x.rule_type == R.COMMISSION]
    assert len(order_lines) == 1 and order_lines[0].level == "order"               # fixed fee charged once
    assert sum(1 for x in oc.lines if x.component == "EXCHANGE_FEE:PEREXEC") == 3   # per-execution component charged 3 times
    assert all(isinstance(x.amount, Dec) and x.amount == x.amount.quantize(Dec("0.01")) for x in oc.lines)


def test_regression_old_fixed_fee_per_fill_differs():
    rb = fee_book()
    per_fill = sum(rb.costs("SELL", q, p, s, LAB_SCOPE).commission for q, p, s in EX3)
    # old behaviour (each fill priced as its own order): 3.00 + (2 + 2.525 -> 4.53) + (2 + 0.5025 -> 2.50) = 10.03
    assert per_fill == Dec("10.03")
    assert rb.order_costs("SELL", EX3, LAB_SCOPE).by_component()["COMMISSION"] == Dec("6.03") != per_fill   # 4.00 = two repeated fixed fees


def test_min_and_cap_at_order_versus_execution_level():
    floor_o = fee_book(c=rule("c", R.COMMISSION, {"level": "order", "rate": "0.001", "min": "5"}))
    floor_e = fee_book(c=rule("c", R.COMMISSION, {"level": "execution", "rate": "0.001", "min": "5"}))
    # order level: A(4,027.50) = 4.03 -> min 5.00 once (attributed 5.00, 0, 0); execution level: 1.00/2.53/0.50 -> 5.00 each = 15.00
    o = floor_o.order_costs("BUY", EX3, LAB_SCOPE)
    assert [x.commission for x in o.executions] == [Dec("5.00"), Dec("0.00"), Dec("0.00")] and o.by_component()["COMMISSION"] == Dec("5.00")
    assert floor_e.order_costs("BUY", EX3, LAB_SCOPE).by_component()["COMMISSION"] == Dec("15.00")
    big = [(Dec(3000), Dec("10.00"), D0), (Dec(5000), Dec("10.00"), D0)]           # 30,000.00 then 50,000.00
    cap_o = fee_book(c=rule("c", R.COMMISSION, {"level": "order", "rate": "0.001", "max": "40"}))
    cap_e = fee_book(c=rule("c", R.COMMISSION, {"level": "execution", "rate": "0.001", "max": "40"}))
    # order level: A(30,000) = 30.00, A(80,000) = 80 -> cap 40.00: attributions 30.00, 10.00; execution level: 30.00 + min(50, 40) = 70.00
    assert [x.commission for x in cap_o.order_costs("BUY", big, LAB_SCOPE).executions] == [Dec("30.00"), Dec("10.00")]
    assert cap_e.order_costs("BUY", big, LAB_SCOPE).by_component()["COMMISSION"] == Dec("70.00")


def test_refund_line_for_unfilled_remainder_is_separate():
    ref = {"level": "order", "rate": "0.001", "fixed": "1", "min": "8"}
    rb_rate = fee_book(c=rule("c", R.COMMISSION, {**ref, "refund": {"basis": "unexecuted_rate"}}))
    rb_rec = fee_book(c=rule("c", R.COMMISSION, {**ref, "refund": {"basis": "recompute_on_executed"}}))
    # intended 10,000.00: placement A = max(10 + 1, 8) = 11.00; executed 4,027.50, unexecuted 5,972.50
    oc = rb_rate.order_costs("BUY", EX3, LAB_SCOPE, intended_notional=Dec("10000.00"), closed=True)
    lines = {x.kind: x.amount for x in oc.lines if x.rule_type == R.COMMISSION}
    assert lines == {"placement": Dec("11.00"), "refund": Dec("-5.97")}            # 0.001 * 5,972.50 = 5.9725 -> 5.97
    assert oc.placement == Dec("11.00") and oc.refund == Dec("-5.97")
    assert all(x.commission == 0 for x in oc.executions)                          # not attributable fill-by-fill
    rec = rb_rec.order_costs("BUY", EX3, LAB_SCOPE, intended_notional=Dec("10000.00"), closed=True)
    # A(executed) = max(4.0275 + 1 -> 5.03, 8) = 8.00 -> refund 11.00 - 8.00 = 3.00
    assert {x.kind: x.amount for x in rec.lines if x.rule_type == R.COMMISSION} == {"placement": Dec("11.00"), "refund": Dec("-3.00")}
    open_order = rb_rate.order_costs("BUY", EX3, LAB_SCOPE, intended_notional=Dec("10000.00"))
    assert [x.kind for x in open_order.lines if x.rule_type == R.COMMISSION] == ["placement"]   # no refund before close
    with pytest.raises(UnknownRule, match="intended notional"):
        rb_rate.order_costs("BUY", EX3, LAB_SCOPE)


def test_undeclared_level_only_for_single_execution_and_unknown_components_listed():
    rb = fee_book(c=rule("c", R.COMMISSION, {"rate": "0.001", "fixed": "2"}))      # no 'level'
    assert rb.order_costs("BUY", EX3[:1], LAB_SCOPE).by_component()["COMMISSION"] == Dec("3.00")   # both levels agree
    with pytest.raises(UnknownRule, match="declares no fee level"):
        rb.order_costs("BUY", EX3, LAB_SCOPE)
    nonstrict = rb.order_costs("BUY", EX3, LAB_SCOPE, strict=False)
    assert nonstrict.unknown == ("COMMISSION",) and "COMMISSION" not in nonstrict.by_component()
    # a required component with no rule: strict raises, non-strict lists it (never zero silently)
    req = ("COMMISSION", "TAX", "EXCHANGE_FEE:FRA")
    with pytest.raises(UnknownRule, match="component=FRA"):
        fee_book().order_costs("BUY", EX3, LAB_SCOPE, required=req)
    assert fee_book().order_costs("BUY", EX3, LAB_SCOPE, required=req, strict=False).unknown == ("EXCHANGE_FEE:FRA",)


# ------------------------------------------------------------------------------------------------ replay
S = [date(2026, 3, 1), date(2026, 3, 2), date(2026, 3, 3), date(2026, 3, 4), date(2026, 3, 5)]
REC = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)


def replay_book(extra=()):
    base = [rule("c", R.COMMISSION, {"level": "order", "rate": "0.001", "fixed": "2"}),
            rule("x", R.EXCHANGE_FEE, {"level": "execution", "rate": "0.0005"}),
            rule("t", R.TAX, {"level": "execution", "buy_rate": "0", "sell_rate": "0.001"}),
            rule("l", R.LOT_SIZE, {"lot": 1}), rule("s", R.SETTLEMENT_LAG_SESSIONS, {"sessions": 2})]
    return RuleBook(base + list(extra), allow_origins=FX)


def run_replay(rb, **kw):
    bars = pd.DataFrame([dict(security_id="SEC_A", session=s, open=10.0, high=10.2, low=9.8, close=10.0, volume=1000, value_traded=None)
                         for s in S])
    dep = C.LedgerEvent(event_id="dep", lane=C.Lane.PAPER, account_id="paper", event_type=C.LedgerEventType.CASH_DEPOSIT,
                        event_date=S[0], recorded_at=REC, origin=C.Origin.FIXTURE, amount=Dec("100000.00"))
    book = rebuild([dep], S[0], SettlementPolicy.from_rulebook(rb, S))
    o = Order("o1", "SEC_A", "BUY", S[0], quantity=Dec(300))
    return simulate([o], bars, rb, book, ReplayParams(participation_cap=Dec("0.1"), carry_sessions=2, origin=C.Origin.FIXTURE,
                                                      recorded_at=REC, **kw))


def test_replay_charges_order_level_fees_cumulatively_across_partial_fills():
    # cap 0.1 x 1,000 = 100 shares per session @ 10.00 -> three fills of 1,000.00
    # brokerage A(cum): 3.00, 4.00, 5.00 -> attributions 3.00, 1.00, 1.00; exchange 0.50 per fill -> fees 3.50, 1.50, 1.50 = 6.50
    res = run_replay(replay_book())
    assert [(f.event_date, f.quantity, f.fees) for f in res.fills] == [(S[1], Dec(100), Dec("3.50")), (S[2], Dec(100), Dec("1.50")),
                                                                     (S[3], Dec(100), Dec("1.50"))]
    assert sum(f.fees for f in res.fills) == Dec("6.50") and res.rejections == []
    # declared alternative: each session's fill is its own broker order -> the fixed fee recurs (3.50 x 3)
    alt = run_replay(replay_book(), carry_is_new_order=True)
    assert [f.fees for f in alt.fills] == [Dec("3.50")] * 3
    # undeclared fee level: the 2nd execution of the order cannot be costed -> rejected, never charged a guess
    undeclared = RuleBook([r.model_copy(update={"value": {"rate": "0.001", "fixed": "2"}}) if r.rule_id == "c" else r
                           for r in replay_book().rules], allow_origins=FX)
    res = run_replay(undeclared)
    assert len(res.fills) == 1 and res.rejections[0][1] == "unknown rule: COMMISSION"
    # placement-charged (refund policy) fees are not bookable fill-by-fill -> blocked
    refund = RuleBook([r.model_copy(update={"value": {"level": "order", "rate": "0.001", "refund": {"basis": "unexecuted_rate"}}})
                       if r.rule_id == "c" else r for r in replay_book().rules], allow_origins=FX)
    res = run_replay(refund)
    assert res.fills == [] and res.rejections[0][1] == "unknown rule: COMMISSION"
    # an unknown broker blocks a broker-scoped commission (applicability unknown)
    scoped = RuleBook([r.model_copy(update={"scope": "market=EGX;broker=thndr"}) if r.rule_id == "c" else r
                       for r in replay_book().rules], allow_origins=FX)
    res = run_replay(scoped)
    assert res.fills == [] and any("context has no broker" in u for u in res.unknowns)
    assert [f.fees for f in run_replay(scoped, context=LAB_SCOPE.with_(broker="thndr")).fills] == [Dec("3.50"), Dec("1.50"), Dec("1.50")]


# ---------------------------------------------------------------------------------------- reconciliation
def _public_as(tmp_path: Path, origin: str) -> Path:
    dst = tmp_path / f"market_rules_public_{origin.lower()}.csv"
    shutil.copy(ROOT / "config" / "market_rules_public.csv", dst)
    prov = json.loads((ROOT / "config" / "market_rules_public.csv.provenance.json").read_text(encoding="utf-8"))
    prov["origin"] = origin
    if origin == "FIXTURE":
        prov["notes"] = "TEST: public candidate rows loaded as FIXTURE so the RuleBook computes them; not evidence"
    Path(str(dst) + ".provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    return dst


def test_thndr_5000_example_does_not_reconcile_and_names_missing_components(tmp_path, store):
    rep = CI.import_csv(store, _public_as(tmp_path, "FIXTURE"), "market_rules")
    assert not rep.quarantine_ids, rep
    rb = RuleBook(store.query(C.MarketRuleVersion), allow_origins=FX)
    (case,) = json.loads((ROOT / "config" / "fee_reconciliation_cases.json").read_text(encoding="utf-8"))["cases"]
    assert case["expected_total"] == "11.75" and case["source_url"].endswith("638558-thndr-order-fees")
    std = LAB_SCOPE.with_(broker="thndr", plan="standard", currency="EGP")      # plan is a test assumption (not stated by the case)
    r = reconcile(case, rb, std)
    # brokerage 2 + 0.1% x 5,000 = 7.00; stamp 0.05% = 2.50; EGX 0.01% = 0.50; MCDR 0.01% = 0.50; IPF 0.005% = 0.25 -> 10.75
    assert r.components == {"COMMISSION:brokerage": Dec("7.00"), "EXCHANGE_FEE:EGX": Dec("0.50"), "EXCHANGE_FEE:IPF": Dec("0.25"),
                            "EXCHANGE_FEE:MCDR": Dec("0.50"), "TAX": Dec("2.50")}
    assert r.status == "BLOCKED" and r.computed_total == Dec("10.75") and r.residual == Dec("1.00")
    # risk_insurance is an alias of IPF (rules.COMPONENT_ALIASES): the IPF row satisfies it; only FRA is missing
    assert r.missing == ("EXCHANGE_FEE:FRA",)
    # unknown plan blocks the brokerage component too; the Trader plan is ambiguous
    assert "COMMISSION:brokerage" in reconcile(case, rb, std.with_(plan=None)).missing
    assert "COMMISSION:brokerage" in reconcile(case, rb, std.with_(plan="trader")).missing
    # even ignoring the missing components the known ones do not add up: never reported as reconciled
    partial = dict(case, required_components=["COMMISSION:brokerage", "TAX", "EXCHANGE_FEE:EGX", "EXCHANGE_FEE:MCDR"])
    r2 = reconcile(partial, rb, std)
    assert r2.status == "NOT_RECONCILED" and r2.residual == Dec("1.00")


def test_public_rows_are_unusable_as_real_until_verified(tmp_path, store):
    from egxlab import pipeline

    CI.import_csv(store, _public_as(tmp_path, "REAL"), "market_rules")
    rb = pipeline.rulebook_for(store, "real")
    ctx = LAB_SCOPE.with_(broker="thndr", plan="standard", currency="EGP")
    with pytest.raises(UnknownRule, match="UNVERIFIED"):
        rb.costs("BUY", Dec(100), Dec("50.00"), date(2026, 10, 5), ctx)
    with pytest.raises(UnknownRule):
        rb.lot(date(2026, 10, 5), ctx)


# ---------------------------------------------------------------------------------------------- importer
def _rules_csv(tmp_path: Path, name: str, rows: list[str]) -> Path:
    p = tmp_path / name
    p.write_text("rule_id,rule_type,scope,value_json,effective_from,verification,primary_source,notes\n" + "\n".join(rows) + "\n", encoding="utf-8")
    Path(str(p) + ".provenance.json").write_text(json.dumps({
        "dataset": "market_rules", "origin": "REAL", "source_id": "csv:owner", "source_identity": "test-constructed (mechanics)",
        "source_url": None, "retrieved_at": "2026-01-02T00:00:00+00:00", "published_at_policy": "unknown", "retention_basis": "test",
        "default_currency": "EGP", "date_format": None, "notes": "not market data"}), encoding="utf-8")
    return p


def test_importer_copies_primary_source_and_requires_evidence_for_verified(tmp_path, store):
    rows = [f'r_ok,LOT_SIZE,EGX,"{{""lot"": 1}}",2026-01-01,VERIFIED,{EVIDENCE},',
            'r_doc,LOT_SIZE,EGX,"{""lot"": 1}",2026-01-01,VERIFIED,broker tariff doc #T-1,',
            'r_unv,TICK_SIZE,EGX,"{""bands"": [[null, ""0.01""]]}",2026-01-01,UNVERIFIED,,']
    path = _rules_csv(tmp_path, "r.csv", rows)
    rep = CI.import_csv(store, path)
    assert rep.counts.get("quarantined") == 1 and rep.counts.get("inserted") == 2
    ok, unv = store.get(C.MarketRuleVersion, "r_ok"), store.get(C.MarketRuleVersion, "r_unv")
    assert ok.primary_source == EVIDENCE and ok.has_primary_evidence and ok.verification == C.Verification.VERIFIED
    assert unv.primary_source is None and "primary_source" not in unv.model_dump(mode="json")
    # idempotent re-import: identical rows are 'unchanged', nothing conflicts
    again = CI.import_csv(store, path)
    assert again.counts.get("unchanged") == 2 and not again.counts.get("inserted")
    rb = RuleBook(store.query(C.MarketRuleVersion), allow_origins={C.Origin.REAL})
    assert rb.lot(D0) == 1


def test_records_without_primary_source_keep_their_stored_hash():
    """A record stored before ``primary_source`` existed serialised exactly these keys; the field is
    omitted when None so its content hash (store idempotency key) is unchanged."""
    r = rule("old", R.LOT_SIZE, {"lot": 1}, origin=C.Origin.REAL)
    legacy_keys = {"schema_version", "rule_id", "rule_type", "scope", "value", "effective_from", "effective_to", "adopted_at",
                   "published_at", "origin", "observation_id", "verification", "notes"}
    dumped = r.model_dump(mode="json")
    assert set(dumped) == legacy_keys
    assert C.MarketRuleVersion.model_validate_json(C.canonical_json(dumped)) == r
    assert C.content_hash(dumped) == r.digest()


def test_trade_context_describe_marks_unknowns():
    assert TradeContext().describe() == "market=EGX;segment=?;instrument=?;currency=?;broker=?;plan=?"
    assert LAB_SCOPE.instrument == "equity" and LAB_SCOPE.segment is None
