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


# ------------------------------------------------------------------------------------------------ legacy entries (audit F1)
# Entries written before submission records existed (3e9a04d) carry only their derived id, which hashes the spelling of
# the values ("10" vs "10.00"). These build such entries exactly as that version did: no OwnerSubmission record.
def legacy_fill(s, sid, q="10", price="5", fees="2", d=date(2026, 1, 5), side="BUY", sec=SEC):
    eid = E._eid("fill", sid, a=ACC, side=side, sec=sec, d=d, q=D(q), p=D(price), f=D(fees))
    t = C.LedgerEventType.BUY_FILL if side == "BUY" else C.LedgerEventType.SELL_FILL
    LedgerWriter(s).append(C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=ACC, event_type=t, event_date=d,
                                         recorded_at=C.utcnow(), security_id=sec, quantity=D(q), price=D(price), fees=D(fees),
                                         origin=C.Origin.DEMO))
    return eid


def legacy_cash(s, sid, amount="100", d=date(2026, 1, 2)):
    eid = E._eid("cash", sid, a=ACC, k="DEPOSIT", d=d, amt=D(amount), sec=None)
    LedgerWriter(s).append(C.LedgerEvent(event_id=eid, lane=C.Lane.ACTUAL, account_id=ACC, event_type=C.LedgerEventType.CASH_DEPOSIT,
                                         event_date=d, recorded_at=C.utcnow(), amount=D(amount), origin=C.Origin.DEMO))
    return eid


def cash(s, sid, amount, d=date(2026, 1, 2)):
    return E.record_cash(s, account_id=ACC, kind="DEPOSIT", on=d, amount=D(amount), submission_id=sid, origin=C.Origin.DEMO,
                         mode="demo")


def test_a_formatting_only_retry_of_a_legacy_purchase_returns_the_original_and_writes_nothing(s):
    eid = legacy_fill(s, "legacy-review-01", q="10", price="5", fees="2")
    before = counts(s)
    assert fill(s, "legacy-review-01", q="10.00", price="5.00", fees="2.0") == (eid, False)
    assert fill(s, "legacy-review-01", q="1E+1", price="5.000", fees="2.00") == (eid, False)
    assert counts(s) == before == (1, 0)
    assert shares(s) == D(10)


def test_a_legacy_submission_reused_with_a_changed_value_is_refused_and_nothing_is_written(s):
    legacy_fill(s, "legacy-review-02")
    before = counts(s)
    for changed in (dict(q="11"), dict(price="5.01"), dict(fees="3"), dict(d=date(2026, 1, 6)), dict(note="different"),
                    dict(settle=date(2026, 1, 7))):
        with pytest.raises(E.SubmissionReused):
            fill(s, "legacy-review-02", **changed)
    assert counts(s) == before and shares(s) == D(10)


def test_an_identical_trade_under_a_new_submission_id_is_a_new_entry_next_to_a_legacy_one(s):
    old = legacy_fill(s, "legacy-review-03")
    eid, new = fill(s, "fresh-form-03", q="10.00", price="5.00", fees="2.0")
    assert new and eid != old and counts(s) == (2, 1)
    assert shares(s) == D(20)                     # two intentional purchases: values alone never merge entries


def test_a_formatting_only_retry_of_a_legacy_cash_entry_returns_the_original(s):
    eid = legacy_cash(s, "legacy-cash-01", amount="100")
    assert cash(s, "legacy-cash-01", "100.00") == (eid, False)
    with pytest.raises(E.SubmissionReused):
        cash(s, "legacy-cash-01", "101")
    assert counts(s) == (1, 0)


def test_a_legacy_correction_retry_is_resolved_before_its_target_check_and_a_changed_one_is_refused(s):
    buy = legacy_fill(s, "legacy-buy-04")
    ceid = E._eid("corr", "legacy-corr-04", a=ACC, ref=buy)
    LedgerWriter(s).append(C.LedgerEvent(event_id=ceid, lane=C.Lane.ACTUAL, account_id=ACC, event_type=C.LedgerEventType.CORRECTION,
                                         event_date=date(2026, 1, 9), recorded_at=C.utcnow(), reference_id=buy,
                                         note="typed the wrong entry", origin=C.Origin.DEMO))
    assert correct(s, "legacy-corr-04", buy) == (ceid, False)                     # its target is corrected now: still a retry
    with pytest.raises(E.SubmissionReused):
        correct(s, "legacy-corr-04", buy, reason="another reason")
    with pytest.raises(E.SubmissionReused):                                      # a replacement was never part of it
        correct(s, "legacy-corr-04", buy, replacement=E.Replacement(side="BUY", security_id=SEC, trade_date=date(2026, 1, 5),
                                                                  quantity=D(12), price=D(5)))
    assert counts(s) == (2, 0)


def test_recovering_a_legacy_retry_never_attempts_a_write(s, monkeypatch):
    eid = legacy_fill(s, "legacy-review-05")

    def no_write(self, conn, ev):
        raise AssertionError("a resolved retry must not append anything")
    monkeypatch.setattr(LedgerWriter, "_append", no_write)
    assert fill(s, "legacy-review-05", q="10.000") == (eid, False)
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


# ------------------------------------------------------------------------- audit R1 (review of be88ed6): page reload
# The audit's synthetic purchase (BUY 10 at EGP 5 with EGP 2 fees). Before the repair a reloaded page re-entered it under a
# NEW submission id, which this code rightly records as a second trade. The repaired page keeps the original id and
# payload across the reload and resends exactly that; this pins the server contract that recovery relies on.
AUDIT_BUY = dict(side="BUY", sec="SEC_SYNTHETIC", d=date(2026, 10, 8), q="10", price="5", fees="2")


def test_the_resend_after_a_reload_carries_the_original_submission_and_records_one_purchase_of_10(s):
    first = fill(s, "9c9ff3e7ba4e448be89397226096395d", **AUDIT_BUY)      # committed; its response was lost
    again = fill(s, "9c9ff3e7ba4e448be89397226096395d", **AUDIT_BUY)      # the restored entry, sent again unchanged
    assert first == (first[0], True) and again == (first[0], False)
    assert counts(s) == (1, 1)
    assert rebuild(evs(s), date(2026, 12, 31)).shares["SEC_SYNTHETIC"] == D(10)


def test_a_deliberate_new_identical_purchase_after_resolution_is_a_second_entry(s):
    fill(s, "9c9ff3e7ba4e448be89397226096395d", **AUDIT_BUY)
    fill(s, "ec693d54bc3f94fbf0b70c40fe94effa", **AUDIT_BUY)              # "Record another entry": a new submission
    assert counts(s) == (2, 2)
    assert rebuild(evs(s), date(2026, 12, 31)).shares["SEC_SYNTHETIC"] == D(20)
