"""Book rebuild invariants with hand-calculated expectations (EGP, to the piastre)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal as Dec

import pytest

from egxlab import contracts as C
from egxlab.execution.rules import RuleBook
from egxlab.ledger.book import BookError, SettlementPolicy, derive_corporate_action_events, rebuild
from egxlab.ledger.writer import LedgerWriter, events

pytestmark = pytest.mark.invariant
T = C.LedgerEventType
REC = datetime(2026, 3, 1, 12, tzinfo=timezone.utc)
d = date


def ev(event_id: str, event_type: C.LedgerEventType, day: date, **kw) -> C.LedgerEvent:
    base = dict(event_id=event_id, lane=C.Lane.ACTUAL, account_id="acct1", event_type=event_type, event_date=day,
                recorded_at=REC, origin=C.Origin.FIXTURE)
    base.update(kw)
    return C.LedgerEvent(**base)


# Explicit session calendar (not weekday arithmetic): 6 and 7 March are not sessions.
CAL = [d(2026, 3, 1), d(2026, 3, 2), d(2026, 3, 3), d(2026, 3, 4), d(2026, 3, 5), d(2026, 3, 8), d(2026, 3, 9)]
LAG2 = C.MarketRuleVersion(rule_id="fx_settle_t2", rule_type=C.RuleType.SETTLEMENT_LAG_SESSIONS, scope="EGX",
                           value={"sessions": 2}, effective_from=d(2020, 1, 1), origin=C.Origin.FIXTURE,
                           notes="FIXTURE: test value, not evidence of the real EGX cycle")


def test_split_dividend_fees_reconcile_to_the_piastre(store):
    """Deposit 20,000.00; buy 100 @150.00 fee 15.60 (settles 03-04); 2-for-1 split ex 03-05;
    cash dividend 1.25/share ex 03-08 paid 03-10; sell 50 @80.00 fee 4.20 on 03-09 (settles 03-11);
    custody FEE 10.00 on 03-10."""
    w = LedgerWriter(store)
    w.append_many([
        ev("dep", T.CASH_DEPOSIT, d(2026, 3, 1), amount=Dec("20000.00")),
        ev("buy", T.BUY_FILL, d(2026, 3, 2), security_id="SEC_A", quantity=Dec("100"), price=Dec("150.00"),
           fees=Dec("15.60"), settlement_date=d(2026, 3, 4)),
        ev("sell", T.SELL_FILL, d(2026, 3, 9), security_id="SEC_A", quantity=Dec("50"), price=Dec("80.00"),
           fees=Dec("4.20"), settlement_date=d(2026, 3, 11)),
    ])
    actions = [
        C.CorporateAction(action_id="ca_split", security_id="SEC_A", action_type=C.CorporateActionType.STOCK_SPLIT,
                          origin=C.Origin.FIXTURE, ex_date=d(2026, 3, 5), ratio_new=Dec(2), ratio_old=Dec(1)),
        C.CorporateAction(action_id="ca_div", security_id="SEC_A", action_type=C.CorporateActionType.CASH_DIVIDEND,
                          origin=C.Origin.FIXTURE, ex_date=d(2026, 3, 8), payment_date=d(2026, 3, 10),
                          cash_per_share=Dec("1.25")),
    ]
    # FIXTURE actions are refused unless explicitly allowed
    assert derive_corporate_action_events(actions, events(store, C.Lane.ACTUAL, "acct1"), C.Lane.ACTUAL, "acct1",
                                          recorded_at=REC) == []
    derived = derive_corporate_action_events(actions, events(store, C.Lane.ACTUAL, "acct1"), C.Lane.ACTUAL, "acct1",
                                             allow_origins=[C.Origin.FIXTURE], recorded_at=REC)
    split, div = derived
    assert (split.event_type, split.quantity, split.price) == (T.SHARE_ADJUSTMENT, Dec(100), Dec(2))
    # held at ex-date open = 200 post-split shares; 200 x 1.25 = 250.00
    assert (div.event_type, div.quantity, div.amount, div.settlement_date) == (T.DIVIDEND_ENTITLEMENT, Dec(200), Dec("250.00"), d(2026, 3, 10))
    assert w.append_many(derived) == 2
    # re-running derivation is idempotent (deterministic ids already present)
    assert derive_corporate_action_events(actions, events(store, C.Lane.ACTUAL, "acct1"), C.Lane.ACTUAL, "acct1",
                                          allow_origins=[C.Origin.FIXTURE], recorded_at=REC) == []
    w.append_many([
        ev("divpay", T.DIVIDEND_PAYMENT, d(2026, 3, 10), security_id="SEC_A", amount=Dec("250.00"), reference_id=div.event_id),
        ev("custody", T.FEE, d(2026, 3, 10), amount=Dec("10.00")),
    ])
    evs = events(store, C.Lane.ACTUAL, "acct1")

    # 03-03: buy not yet settled. cash 20,000.00; obligation 15,015.60 (100*150 + 15.60); available 4,984.40
    b = rebuild(evs, d(2026, 3, 3))
    assert b.cash_settled == Dec("20000.00") and b.pending_out == {d(2026, 3, 4): Dec("15015.60")}
    assert b.available_cash == Dec("4984.40")

    # 03-08 (after split, on dividend ex-date): 200 shares, basis 15,015.60, avg 75.078; receivable 250.00
    b = rebuild(evs, d(2026, 3, 8))
    assert b.shares == {"SEC_A": Dec("200")}
    assert b.cost_basis["SEC_A"] == Dec("15015.60") and b.avg_cost("SEC_A") == Dec("75.078")
    assert b.receivables_total == Dec("250.00") and b.cash_settled == Dec("4984.40")
    assert b.available_cash == Dec("4984.40")          # receivable cannot fund a purchase

    # 03-09: sell 50 -> basis removed 15,015.60*50/200 = 3,753.90; proceeds 4,000.00-4.20 = 3,995.80
    # realized 3,995.80 - 3,753.90 = 241.90; pending in 3,995.80 on 03-11; still 250.00 receivable
    b = rebuild(evs, d(2026, 3, 9))
    assert b.shares == {"SEC_A": Dec("150")} and b.cost_basis["SEC_A"] == Dec("11261.70")
    assert b.avg_cost("SEC_A") == Dec("75.078")
    assert b.realized_pnl == Dec("241.90")
    assert b.pending_in == {d(2026, 3, 11): Dec("3995.80")}
    assert b.available_cash == Dec("4984.40")          # unsettled proceeds not available

    # 03-10: dividend paid (+250.00), custody fee (-10.00): cash 4,984.40 + 250.00 - 10.00 = 5,224.40
    b = rebuild(evs, d(2026, 3, 10))
    assert b.receivables_total == Dec("0") and b.receivables == {}
    assert b.cash_settled == Dec("5224.40") and b.available_cash == Dec("5224.40")
    assert b.fees_total == Dec("29.80")                # 15.60 + 4.20 + 10.00
    assert b.dividend_income == Dec("250.00")

    # 03-11: sale proceeds settle: 5,224.40 + 3,995.80 = 9,220.20
    b = rebuild(evs, d(2026, 3, 11))
    assert b.cash_settled == Dec("9220.20") and b.pending == {}
    # equity at 82.00: 9,220.20 + 150*82 = 21,520.20 ; check = deposit + realized + dividend - custody + unrealized
    # unrealized = 12,300 - 11,261.70 = 1,038.30 ; 20,000 + 241.90 + 250 - 10 + 1,038.30 = 21,520.20
    assert b.equity({"SEC_A": Dec("82.00")}) == Dec("21520.20")
    assert b.errors == [] and b.unknowns == []
    assert any("MIXED_ORIGINS" in x for x in b.warnings) is False


def test_settled_cash_only_funds_buys():
    """Opening 1,000 SEC_A @10.00, no cash. Sell 1,000 @12.00 fees 30.00 on 03-02 -> proceeds 11,970.00 at T+2
    (FIXTURE lag) = 03-04. A buy of 5,007.50 on 03-03 is unfunded (flagged); on 03-04 it is fine."""
    pol = SettlementPolicy.from_rulebook(RuleBook([LAG2], allow_origins={C.Origin.FIXTURE}), CAL)
    base = [ev("open", T.OPENING_POSITION, d(2026, 3, 1), security_id="SEC_A", quantity=Dec(1000), price=Dec("10.00")),
            ev("sell", T.SELL_FILL, d(2026, 3, 2), security_id="SEC_A", quantity=Dec(1000), price=Dec("12.00"), fees=Dec("30.00"))]
    b = rebuild(base, d(2026, 3, 3), pol)
    assert b.pending_in == {d(2026, 3, 4): Dec("11970.00")} and b.available_cash == Dec("0")
    assert b.realized_pnl == Dec("1970.00")            # 11,970 - 10,000
    early = base + [ev("buy", T.BUY_FILL, d(2026, 3, 3), security_id="SEC_B", quantity=Dec(100), price=Dec("50.00"), fees=Dec("7.50"))]
    b = rebuild(early, d(2026, 3, 3), pol)
    assert any("INSUFFICIENT_AVAILABLE_CASH" in e and "buy" in e for e in b.errors)
    late = base + [ev("buy", T.BUY_FILL, d(2026, 3, 4), security_id="SEC_B", quantity=Dec(100), price=Dec("50.00"), fees=Dec("7.50"))]
    b = rebuild(late, d(2026, 3, 4), pol)
    # buy settles T+2 = 03-08 (03-06/07 are not sessions); available 11,970.00 - 5,007.50 = 6,962.50
    assert b.errors == [] and b.pending_out == {d(2026, 3, 8): Dec("5007.50")}
    assert b.available_cash == Dec("6962.50")
    assert rebuild(late, d(2026, 3, 8), pol).cash_settled == Dec("6962.50")


def test_settlement_policy_uses_calendar_and_never_assumes_t2():
    pol = SettlementPolicy.from_rulebook(RuleBook([LAG2], allow_origins={C.Origin.FIXTURE}), CAL)
    assert pol.settlement_date(d(2026, 3, 4)) == (d(2026, 3, 8), None)
    assert pol.settlement_date(d(2026, 3, 7))[0] is None               # not a session
    assert pol.settlement_date(d(2026, 3, 8))[0] is None               # calendar too short
    # FIXTURE lag rule refused by a REAL-only RuleBook -> no policy -> unknown
    refused = SettlementPolicy.from_rulebook(RuleBook([LAG2]), CAL)
    assert refused.settlement_date(d(2026, 3, 4))[0] is None
    evs = [ev("dep", T.CASH_DEPOSIT, d(2026, 3, 1), amount=Dec("1000.00")),
           ev("open", T.OPENING_POSITION, d(2026, 3, 1), security_id="SEC_A", quantity=Dec(10), price=Dec("10.00")),
           ev("sell", T.SELL_FILL, d(2026, 3, 2), security_id="SEC_A", quantity=Dec(10), price=Dec("12.00")),
           ev("buy", T.BUY_FILL, d(2026, 3, 2), security_id="SEC_B", quantity=Dec(10), price=Dec("20.00"))]
    b = rebuild(evs, d(2026, 3, 9), refused)
    # unknown settlement: proceeds 120.00 never available; obligation 200.00 always deducted
    assert b.unknown_settlement_in == Dec("120.00") and b.unknown_settlement_out == Dec("200.00")
    assert b.cash_settled == Dec("1000.00") and b.available_cash == Dec("800.00")
    assert sum("SETTLEMENT_UNKNOWN" in u for u in b.unknowns) == 2
    # an explicit confirmation settles the flow
    b = rebuild(evs + [ev("conf", T.SETTLEMENT_CONFIRMATION, d(2026, 3, 9), reference_id="sell", amount=Dec("120.00"))], d(2026, 3, 9), refused)
    assert b.cash_settled == Dec("1120.00") and b.unknown_settlement_in == Dec("0")


def test_reverse_split_fractions_cash_in_lieu_or_flag():
    """10 shares @8.00 (basis 80.00), 1-for-4 reverse split -> 2.5 shares.
    With cash-in-lieu 18.00: keep 2 shares; fractional 0.5 carries 80*0.5/2.5 = 16.00 basis;
    realized 18.00 - 16.00 = 2.00; basis 64.00 (avg 32.00); cash +18.00."""
    base = [ev("open", T.OPENING_POSITION, d(2026, 3, 1), security_id="SEC_A", quantity=Dec(10), price=Dec("8.00"))]
    adj = dict(security_id="SEC_A", price=Dec("0.25"))
    b = rebuild(base + [ev("rs", T.SHARE_ADJUSTMENT, d(2026, 3, 2), amount=Dec("18.00"), **adj)], d(2026, 3, 2))
    assert b.shares == {"SEC_A": Dec(2)} and b.cost_basis["SEC_A"] == Dec("64.00") and b.avg_cost("SEC_A") == Dec("32.00")
    assert b.realized_pnl == Dec("2.00") and b.cash_settled == Dec("18.00")
    b = rebuild(base + [ev("rs", T.SHARE_ADJUSTMENT, d(2026, 3, 2), **adj)], d(2026, 3, 2))
    assert b.shares == {"SEC_A": Dec("2.5")} and b.cost_basis["SEC_A"] == Dec("80.00")
    assert any("FRACTIONAL_SHARES_UNRESOLVED" in w for w in b.warnings)


def test_no_shorting_and_negative_cash_flagged():
    base = [ev("dep", T.CASH_DEPOSIT, d(2026, 3, 1), amount=Dec("100.00")),
            ev("open", T.OPENING_POSITION, d(2026, 3, 1), security_id="SEC_A", quantity=Dec(10), price=Dec("8.00"))]
    with pytest.raises(BookError, match="no shorting"):
        rebuild(base + [ev("s", T.SELL_FILL, d(2026, 3, 2), security_id="SEC_A", quantity=Dec(11), price=Dec("9"))], d(2026, 3, 2))
    b = rebuild(base + [ev("w", T.CASH_WITHDRAWAL, d(2026, 3, 2), amount=Dec("150.00"))], d(2026, 3, 2))
    assert b.cash_settled == Dec("-50.00")
    assert any("NEGATIVE_CASH" in e for e in b.errors) and any("INSUFFICIENT_AVAILABLE_CASH" in e for e in b.errors)


def test_dividend_entitlement_uses_holders_at_ex_date_open():
    """Buy on the ex-date gets no dividend; sell on the ex-date keeps it. 100 held, sell 40 and buy 30 on ex-date:
    entitlement = 100 * 0.50 = 50.00; partial payment 45.00 leaves 5.00 receivable (flagged)."""
    evs = [ev("dep", T.CASH_DEPOSIT, d(2026, 3, 1), amount=Dec("1000.00")),
           ev("open", T.OPENING_POSITION, d(2026, 3, 1), security_id="SEC_A", quantity=Dec(100), price=Dec("5.00")),
           ev("s", T.SELL_FILL, d(2026, 3, 3), security_id="SEC_A", quantity=Dec(40), price=Dec("6.00"), settlement_date=d(2026, 3, 3)),
           ev("b", T.BUY_FILL, d(2026, 3, 3), security_id="SEC_A", quantity=Dec(30), price=Dec("6.00"), settlement_date=d(2026, 3, 3)),
           ev("ent", T.DIVIDEND_ENTITLEMENT, d(2026, 3, 3), security_id="SEC_A", price=Dec("0.50"), reference_id="ca1"),
           ev("pay", T.DIVIDEND_PAYMENT, d(2026, 3, 9), security_id="SEC_A", amount=Dec("45.00"), reference_id="ca1")]
    b = rebuild(evs, d(2026, 3, 4))
    assert b.receivables_total == Dec("50.00") and b.shares == {"SEC_A": Dec(90)}
    b = rebuild(evs, d(2026, 3, 9))
    # cash 1000 + 240 - 180 + 45 = 1105.00 ; receivable 5.00 outstanding
    assert b.cash_settled == Dec("1105.00") and b.receivables_total == Dec("5.00")
    assert any("leaves receivable" in w for w in b.warnings)
