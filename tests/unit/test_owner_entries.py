"""The shared owner-entry rules (the browser API, the CLI and the Streamlit fallback all write through egxlab.ops.entry):
one submission, one set of values; an earlier outcome is resolved before any eligibility check; the proposed effective
ledger must rebuild; refusals leave nothing behind. Synthetic stores only."""
from __future__ import annotations

from datetime import date
from decimal import Decimal as D

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.ledger.book import rebuild
from egxlab.ledger.writer import LedgerWriter, events
from egxlab.ops import entry as E

ACC, SEC, OTHER = "main", "SEC_A", "SEC_B"


@pytest.fixture
def s(tmp_path):
    st = Store.open(tmp_path / "demo.sqlite")
    yield st
    st.close()


def fill(s, sid, side="BUY", q="10", d=date(2026, 1, 5), settle=None, note="", price="5", fees="2", sec=SEC):
    return E.record_fill(s, account_id=ACC, side=side, security_id=sec, trade_date=d, quantity=D(q), price=D(price),
                         fees=D(fees), settlement_date=settle, submission_id=sid, note=note, origin=C.Origin.DEMO, mode="demo")


def correct(s, sid, target, on=date(2026, 1, 9), reason="typed the wrong entry", replacement=None):
    return E.record_correction(s, account_id=ACC, corrects_event_id=target, on=on, reason=reason, submission_id=sid,
                               origin=C.Origin.DEMO, mode="demo", replacement=replacement)


def evs(s):
    return events(s, C.Lane.ACTUAL, ACC)


def counts(s):
    return len(evs(s)), len(s.query(E.OwnerSubmission))


def shares(s, as_of=date(2026, 12, 31)):
    return rebuild(evs(s), as_of).shares.get(SEC, D(0))


# ------------------------------------------------------------------------------------------------ one submission
def test_a_changed_settlement_date_or_note_under_the_same_submission_is_refused_and_nothing_is_written(s):
    eid, new = fill(s, "sub-fill-0001", settle=date(2026, 1, 7), note="initial")
    assert new
    same = fill(s, "sub-fill-0001", q="10.00", fees="2.0", settle=date(2026, 1, 7), note=" initial ")   # normalised equal
    assert same == (eid, False)
    before = counts(s)
    with pytest.raises(E.SubmissionReused):
        fill(s, "sub-fill-0001", settle=date(2026, 1, 8), note="initial")
    with pytest.raises(E.SubmissionReused):
        fill(s, "sub-fill-0001", settle=date(2026, 1, 7), note="changed note")
    with pytest.raises(E.SubmissionReused):
        fill(s, "sub-fill-0001", q="11", settle=date(2026, 1, 7), note="initial")
    assert counts(s) == before
    (ev,) = evs(s)
    assert ev.settlement_date == date(2026, 1, 7) and ev.note == "initial"


def test_cash_reference_and_note_are_part_of_the_submission(s):
    kw = dict(account_id=ACC, kind="DIVIDEND_PAYMENT", on=date(2026, 1, 6), amount=D("50"), submission_id="sub-cash-0001",
              security_id=SEC, reference_id="ref-1", note="Q4", origin=C.Origin.DEMO, mode="demo")
    eid, new = E.record_cash(s, **kw)
    assert new and E.record_cash(s, **{**kw, "amount": D("50.00")}) == (eid, False)
    for change in ({"reference_id": "ref-2"}, {"note": "Q3"}, {"on": date(2026, 1, 7)}):
        with pytest.raises(E.SubmissionReused):
            E.record_cash(s, **{**kw, **change})
    assert counts(s) == (1, 1)


def test_an_exact_retry_of_a_saved_correction_succeeds_although_its_target_is_no_longer_correctable(s):
    buy, _ = fill(s, "sub-buy-0001")
    cid, new = correct(s, "sub-corr-0001", buy)
    assert new
    assert correct(s, "sub-corr-0001", buy) == (cid, False)               # the lost-response retry
    with pytest.raises(E.SubmissionReused):
        correct(s, "sub-corr-0001", buy, reason="another reason")
    with pytest.raises(E.SubmissionReused):
        correct(s, "sub-corr-0001", buy, on=date(2026, 1, 10))
    with pytest.raises(E.EntryRefused, match="already corrected"):
        correct(s, "sub-corr-0002", buy)                                  # a genuinely new correction is still refused
    with pytest.raises(E.EntryRefused, match="itself a correction"):
        correct(s, "sub-corr-0003", cid)
    assert counts(s) == (2, 2)


def test_a_legacy_entry_without_a_submission_record_is_matched_through_its_saved_event(s):
    eid = E._eid("fill", "old-form-01", a=ACC, side="BUY", sec=SEC, d=date(2026, 1, 5), q=D(10), p=D(5), f=D(2))
    LedgerWriter(s).append(C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=ACC, event_type=C.LedgerEventType.BUY_FILL,
                                         event_date=date(2026, 1, 5), recorded_at=C.utcnow(), security_id=SEC, quantity=D(10),
                                         price=D(5), fees=D(2), origin=C.Origin.DEMO))
    assert fill(s, "old-form-01") == (eid, False)
    with pytest.raises(E.SubmissionReused):
        fill(s, "old-form-01", settle=date(2026, 1, 7))
    assert counts(s) == (1, 0)


# ------------------------------------------------------------------------------------------------ effective ledger
def test_selling_more_than_is_held_is_refused_with_nothing_written(s):
    fill(s, "sub-buy-0010")
    before = counts(s)
    with pytest.raises(E.EntryRefused, match="short selling is not supported"):
        fill(s, "sub-sell-0011", side="SELL", q="11", d=date(2026, 1, 6))
    assert counts(s) == before                                            # no event and no submission record
    fill(s, "sub-sell-0005", side="SELL", q="5", d=date(2026, 1, 6))      # a valid partial sale
    fill(s, "sub-sell-0005b", side="SELL", q="5", d=date(2026, 1, 7))     # and the rest
    assert shares(s) == 0
    with pytest.raises(E.EntryRefused):
        fill(s, "sub-sell-0001", side="SELL", q="1", d=date(2026, 1, 8))


def test_a_backdated_sale_before_the_purchase_is_refused(s):
    fill(s, "sub-buy-0020", d=date(2026, 1, 5))
    with pytest.raises(E.EntryRefused):
        fill(s, "sub-sell-0020", side="SELL", q="5", d=date(2026, 1, 4))
    assert counts(s) == (1, 1)


def test_cancelling_a_purchase_that_a_later_sale_relies_on_is_refused_unless_replaced_atomically(s):
    buy, _ = fill(s, "sub-buy-0030")
    fill(s, "sub-sell-0030", side="SELL", q="5", d=date(2026, 1, 6))
    before = counts(s)
    with pytest.raises(E.EntryRefused, match="record the right purchase together with this correction"):
        correct(s, "sub-corr-0030", buy)
    with pytest.raises(E.EntryRefused):                                   # a replacement that still does not add up
        correct(s, "sub-corr-0031", buy, replacement=E.Replacement(side="BUY", security_id=SEC, trade_date=date(2026, 1, 5),
                                                                 quantity=D(3), price=D(5)))
    assert counts(s) == before
    cid, new = correct(s, "sub-corr-0032", buy, replacement=E.Replacement(side="BUY", security_id=SEC,
                                                                        trade_date=date(2026, 1, 5), quantity=D(12), price=D(5)))
    assert new and counts(s) == (before[0] + 2, before[1] + 1) and shares(s) == 7
    assert correct(s, "sub-corr-0032", buy, replacement=E.Replacement(side="BUY", security_id=SEC, trade_date=date(2026, 1, 5),
                                                                    quantity=D(12), price=D(5))) == (cid, False)


def test_an_exact_retry_succeeds_even_when_a_new_identical_entry_would_now_be_refused(s):
    fill(s, "sub-buy-0040")
    first, _ = fill(s, "sub-sell-0040", side="SELL", q="5", d=date(2026, 1, 6))
    fill(s, "sub-sell-0041", side="SELL", q="5", d=date(2026, 1, 7))
    assert fill(s, "sub-sell-0040", side="SELL", q="5", d=date(2026, 1, 6)) == (first, False)
    with pytest.raises(E.EntryRefused):
        fill(s, "sub-sell-0042", side="SELL", q="5", d=date(2026, 1, 6))


def test_an_already_inconsistent_history_accepts_only_an_entry_that_resolves_it(s):
    fill(s, "sub-buy-0050")
    w = LedgerWriter(s)                                                   # an earlier version accepted an oversell
    w.append(C.LedgerEvent(event_id="old:oversell", lane=C.Lane.ACTUAL, account_id=ACC, event_type=C.LedgerEventType.SELL_FILL,
                           event_date=date(2026, 1, 6), recorded_at=C.utcnow(), security_id=SEC, quantity=D(11), price=D(5),
                           fees=D(2), origin=C.Origin.DEMO))
    with pytest.raises(E.EntryRefused, match="already inconsistent"):
        fill(s, "sub-buy-0051", sec=OTHER)
    eid, new = fill(s, "sub-buy-0052", q="1", d=date(2026, 1, 4))         # the missing purchase resolves it
    assert new and shares(s) == 0


def test_corporate_action_shares_count_toward_a_sale(s):
    with s.tx():
        s.put(C.CorporateAction(action_id="ca_split_demo", security_id=SEC, action_type=C.CorporateActionType.STOCK_SPLIT,
                                origin=C.Origin.DEMO, ex_date=date(2026, 1, 10), ratio_new=D(2), ratio_old=D(1)),
              id_field="action_id")
    fill(s, "sub-buy-0060")
    fill(s, "sub-sell-0060", side="SELL", q="15", d=date(2026, 1, 12))    # 10 shares became 20 at the split
    with pytest.raises(E.EntryRefused):
        fill(s, "sub-sell-0061", side="SELL", q="6", d=date(2026, 1, 12))


def test_a_failed_write_of_a_correction_and_its_replacement_rolls_back_both(s, monkeypatch):
    buy, _ = fill(s, "sub-buy-0070")
    before = counts(s)
    real = LedgerWriter._append
    calls = {"n": 0}

    def flaky(self, conn, ev):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("disk full")
        return real(self, conn, ev)
    monkeypatch.setattr(LedgerWriter, "_append", flaky)
    with pytest.raises(RuntimeError):
        correct(s, "sub-corr-0070", buy, replacement=E.Replacement(side="BUY", security_id=SEC, trade_date=date(2026, 1, 5),
                                                                  quantity=D(12), price=D(5)))
    monkeypatch.setattr(LedgerWriter, "_append", real)
    assert counts(s) == before
