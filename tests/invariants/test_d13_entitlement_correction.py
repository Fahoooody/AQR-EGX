"""D13 (independent audit): a correction (or a backdated fill) must not silently make a RECORDED derived corporate-action
event stale.

``derive_corporate_action_events`` writes each entitlement / share adjustment once, with ``quantity`` = the holding at the
ex-date open, and never re-derives it; ``rebuild`` only warns when the holding later differs. So a correction that changes the
pre-ex-date holding used to be accepted while the dividend income / receivable stayed on the old quantity (a warning only).

Policy (``ops.entry.ledger_problem``, the one gate the owner API / CLI / Streamlit entries and the CSV ledger import share):
an entry that makes the holding at a recorded event's ex-date open differ from the event's recorded ``quantity`` is refused
(``CORRECTION_CONFLICTS_WITH_RECORDED_ENTITLEMENT``); nothing is written, restated, deleted or guessed. A mismatch that already
exists and is unchanged by the entry does not block it; ``entitlement_inconsistencies`` reports such histories explicitly.

SYNTHETIC temporary stores only (MANUAL owner entries, REAL-labelled VERIFIED actions built here); no real data."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest

from egxlab import cli
from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ledger.book import SettlementPolicy, derive_corporate_action_events, rebuild
from egxlab.ledger.writer import LedgerWriter, events, verify_chain
from egxlab.ops import entry as E
from egxlab.ui import actions

pytestmark = pytest.mark.invariant

ACC, SEC, OTHER = "main", "SEC_A", "SEC_B"
EX, PAY = date(2026, 2, 1), date(2026, 2, 10)
REC = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
ALLOW = {C.Origin.REAL, C.Origin.MANUAL}
DIV_ID = f"ca:ACTUAL:{ACC}:ca_div"
SPLIT_ID = f"ca:ACTUAL:{ACC}:ca_adj"
REFUSAL = "CORRECTION_CONFLICTS_WITH_RECORDED_ENTITLEMENT"


def _action(kind: str) -> C.CorporateAction:
    A = C.CorporateActionType
    if kind == "div":
        return C.CorporateAction(action_id="ca_div", security_id=SEC, action_type=A.CASH_DIVIDEND, origin=C.Origin.REAL,
                                 ex_date=EX, payment_date=PAY, cash_per_share=D("1.00"), verification=C.Verification.VERIFIED)
    ratio = (D(2), D(1)) if kind == "split" else (D(11), D(10))
    return C.CorporateAction(action_id="ca_adj", security_id=SEC,
                             action_type=A.STOCK_SPLIT if kind == "split" else A.BONUS_SHARES, origin=C.Origin.REAL,
                             ex_date=EX, ratio_new=ratio[0], ratio_old=ratio[1], verification=C.Verification.VERIFIED)


def build(path, kinds=("div",), *, paid: bool = False, other_security: bool = False) -> str:
    """A real-mode account: a deposit, a purchase of 100 SEC_A (2026-01-05) and the recorded derived event(s). Returns the
    purchase's event id."""
    with Store.open(path) as s:
        E.record_cash(s, account_id=ACC, kind="DEPOSIT", on=date(2026, 1, 2), amount=D(5000), submission_id="sub-dep-1",
                      origin=C.Origin.MANUAL, mode="real")
        buy, _ = E.record_fill(s, account_id=ACC, side="BUY", security_id=SEC, trade_date=date(2026, 1, 5), quantity=D(100),
                               price=D(10), fees=D(0), settlement_date=None, submission_id="sub-buy-1",
                               origin=C.Origin.MANUAL, mode="real")
        if other_security:
            E.record_fill(s, account_id=ACC, side="BUY", security_id=OTHER, trade_date=date(2026, 1, 6), quantity=D(100),
                          price=D(5), fees=D(0), settlement_date=None, submission_id="sub-buy-2", origin=C.Origin.MANUAL,
                          mode="real")
        acts = [_action(k) for k in kinds]
        with s.tx():
            for a in acts:
                s.put(a, id_field="action_id")
        derived = derive_corporate_action_events(acts, events(s, C.Lane.ACTUAL, ACC), C.Lane.ACTUAL, ACC,
                                                 allow_origins=ALLOW, recorded_at=REC)
        assert len(derived) == len(kinds)
        LedgerWriter(s).append_many(derived)
        if paid:
            E.record_cash(s, account_id=ACC, kind="DIVIDEND_PAYMENT", on=PAY, amount=D("100.00"), security_id=SEC,
                          reference_id=DIV_ID, submission_id="sub-pay-1", origin=C.Origin.MANUAL, mode="real")
    return buy


def snap(path) -> dict:
    """Everything a refused entry must leave untouched."""
    with Store.open_readonly(path) as s:
        evs = events(s, C.Lane.ACTUAL, ACC)
        book = rebuild(evs, date(2026, 3, 1), SettlementPolicy.unknown())
        return {"chain": verify_chain(s), "events": [e.model_dump(mode="json") for e in evs],
                "rows": s.conn.execute("SELECT COUNT(*) FROM ledger_events").fetchone()[0],
                "submissions": sorted(x.submission_key for x in s.query(E.OwnerSubmission)),
                "shares": dict(book.shares), "income": book.dividend_income, "receivables": book.receivables_total,
                "warnings": list(book.warnings)}


def correct(path, buy_eid, qty: str | None = "50", *, price: str = "10", on: date = date(2026, 1, 6), sub: str = "sub-corr-1",
            sec: str = SEC, trade_date: date = date(2026, 1, 5)) -> tuple[bool, str]:
    """The owner API's action (``actions.submit_correction``): the purchase is cancelled and, with ``qty``, replaced."""
    repl = None if qty is None else E.Replacement(side="BUY", security_id=sec, trade_date=trade_date, quantity=D(qty),
                                                  price=D(price))
    return actions.submit_correction(path, account_id=ACC, corrects_event_id=buy_eid, on=on, reason="typed the wrong entry",
                                     submission_id=sub, origin=C.Origin.MANUAL, mode="real", replacement=repl)


def fill(path, side="BUY", q="20", d=date(2026, 1, 20), sec=SEC, price="10", sub="sub-fill-x") -> tuple[bool, str]:
    return actions.submit_fill(path, account_id=ACC, side=side, security_id=sec, trade_date=d, quantity=D(q), price=D(price),
                               fees=D(0), settlement_date=None, submission_id=sub, origin=C.Origin.MANUAL, mode="real")


def assert_refused_and_untouched(path, before, ok_msg, *, event_id=DIV_ID, recorded="100", held="50", ex="2026-02-01"):
    ok, msg = ok_msg
    assert not ok, msg
    assert REFUSAL in msg and event_id in msg and ex in msg, msg
    assert f"{recorded} shares" in msg and f"holds {held} there" in msg, msg
    assert "nothing was written" in msg
    assert snap(path) == before


@pytest.fixture
def db(tmp_path):
    return tmp_path / "real.sqlite"


# ------------------------------------------------------------------------------------------------ the regression
def test_correction_to_fewer_shares_after_a_recorded_entitlement_is_refused_and_writes_nothing(db):
    buy = build(db)
    before = snap(db)
    assert before["income"] == D("100.00") and before["shares"] == {SEC: D(100)}
    first = correct(db, buy)
    assert_refused_and_untouched(db, before, first)
    again = correct(db, buy)                                   # the same submission id again: refuses identically
    assert again == first
    assert snap(db) == before
    after = snap(db)
    assert not [e for e in after["events"] if e["event_type"] == "CORRECTION"]
    assert not [e for e in after["events"] if e["event_id"].startswith("own:repl:")]
    assert "corr:main:sub-corr-1" not in after["submissions"]
    with Store.open(db) as s:                                   # the shared entry point refuses with the typed exception
        with pytest.raises(E.EntryRefused, match=REFUSAL):
            E.record_correction(s, account_id=ACC, corrects_event_id=buy, on=date(2026, 1, 6), reason="typed the wrong entry",
                                submission_id="sub-corr-1", origin=C.Origin.MANUAL, mode="real",
                                replacement=E.Replacement(side="BUY", security_id=SEC, trade_date=date(2026, 1, 5),
                                                          quantity=D(50), price=D(10)))
    assert snap(db) == before


def test_chronological_variant_correction_recorded_after_the_ex_date_is_refused(db, monkeypatch):
    monkeypatch.setattr(E, "utcnow", lambda: datetime(2026, 2, 3, 12, tzinfo=timezone.utc))
    buy = build(db)
    before = snap(db)
    assert_refused_and_untouched(db, before, correct(db, buy, on=date(2026, 2, 3)))
    # cancelling the purchase outright (no replacement) leaves nothing held at the ex-date open
    assert_refused_and_untouched(db, before, correct(db, buy, qty=None, on=date(2026, 2, 3), sub="sub-corr-2"), held="0")


def test_paid_income_is_still_protected(db):
    buy = build(db, paid=True)
    before = snap(db)
    assert before["receivables"] == D(0) and before["income"] == D("100.00")
    assert_refused_and_untouched(db, before, correct(db, buy))


@pytest.mark.parametrize("kind", ["split", "bonus"])
def test_a_correction_before_a_recorded_split_or_bonus_is_accepted_and_flows_into_the_share_count(db, kind):
    """Lead review: a recorded share adjustment is applied to the holding at that time (``_adjust``), not to its recorded
    quantity, so correcting the purchase from 100 to 50 gives 100 (split 2:1) or 55 (bonus 11:10) shares afterwards; there
    is no stale amount to protect, so the correction is accepted."""
    buy = build(db, (kind,))
    before = snap(db)
    assert before["shares"][SEC] == (D(200) if kind == "split" else D(110))
    ok, msg = correct(db, buy)
    assert ok, msg
    after = snap(db)
    assert after["shares"][SEC] == (D(100) if kind == "split" else D(55))
    assert after["rows"] > before["rows"]


def test_a_backdated_fill_before_the_ex_date_is_refused_the_same_way(db):
    build(db)
    before = snap(db)
    assert_refused_and_untouched(db, before, fill(db, "BUY", "20"), held="120")
    assert_refused_and_untouched(db, before, fill(db, "SELL", "10", sub="sub-fill-y"), held="90")


# ------------------------------------------------------------------------------------------------ CSV route
def test_csv_ledger_import_of_the_conflicting_correction_is_refused(tmp_path, capsys):
    st = load_settings(None, home=tmp_path / "home", mode="real")
    buy = build(st.db_path)
    before = snap(st.db_path)
    csv = tmp_path / "ledger.csv"
    csv.write_text("event_id,lane,account_id,event_type,event_date,reference_id,note\n"
                   f"imp:corr:1,ACTUAL,{ACC},CORRECTION,2026-02-03,{buy},typed the wrong entry\n", encoding="utf-8")
    (tmp_path / "ledger.csv.provenance.json").write_text(json.dumps({
        "origin": "MANUAL", "source_identity": "unit-test owner file", "retrieved_at": "2026-02-03T09:30:00+02:00",
        "published_at_policy": "unknown", "retention_basis": "test data", "default_currency": "EGP"}), encoding="utf-8")
    cli.main(["--mode", "real", "--home", str(tmp_path / "home"), "import", str(csv), "--kind", "ledger"])
    rep = json.loads(capsys.readouterr().out)
    assert rep["counts"]["quarantined"] == 1 and rep["counts"].get("inserted", 0) == 0
    after = snap(st.db_path)
    assert after == before
    ev = C.LedgerEvent(event_id="imp:corr:2", lane=C.Lane.ACTUAL, account_id=ACC, event_type=C.LedgerEventType.CORRECTION,
                       event_date=date(2026, 2, 3), recorded_at=REC, reference_id=buy, note="x", origin=C.Origin.MANUAL)
    with Store.open(st.db_path) as s:                                           # and the sink itself says why
        with pytest.raises(E.EntryRefused, match=REFUSAL):
            E.append_imported_event(s, ev, "real")
    assert snap(st.db_path) == before


# ------------------------------------------------------------------------------------------------ controls (accepted)
def test_a_price_only_correction_is_accepted_and_is_idempotent(db):
    buy = build(db)
    ok, msg = correct(db, buy, qty="100", price="11")
    assert ok and "Recorded" in msg, msg
    once = snap(db)
    again_ok, again_msg = correct(db, buy, qty="100", price="11")
    assert again_ok and "Already recorded" in again_msg, again_msg
    assert snap(db) == once
    assert once["shares"] == {SEC: D(100)} and once["income"] == D("100.00")


def test_a_correction_of_a_security_without_a_corporate_action_is_accepted(db):
    build(db, other_security=True)
    with Store.open_readonly(db) as s:
        other = next(e.event_id for e in events(s, C.Lane.ACTUAL, ACC) if e.security_id == OTHER)
    ok, msg = correct(db, other, qty="50", price="5", sec=OTHER, trade_date=date(2026, 1, 6), on=date(2026, 1, 7), sub="sub-corr-b")
    assert ok, msg
    assert snap(db)["shares"] == {SEC: D(100), OTHER: D(50)}


def test_entries_that_leave_the_ex_date_holding_unchanged_are_accepted(db):
    build(db)
    assert fill(db, "BUY", "30", d=date(2026, 2, 5), sub="sub-late-1")[0]            # after the ex-date
    with Store.open_readonly(db) as s:
        late = next(e.event_id for e in events(s, C.Lane.ACTUAL, ACC) if e.event_date == date(2026, 2, 5))
    ok, msg = correct(db, late, qty="20", trade_date=date(2026, 2, 5), on=date(2026, 2, 6), sub="sub-corr-late")
    assert ok, msg
    after = snap(db)
    assert after["shares"] == {SEC: D(120)} and after["income"] == D("100.00")       # entitlement still matches its ex-date


def test_ordinary_cash_warnings_still_do_not_block_an_entry(db):
    build(db, other_security=True)
    with Store.open(db) as s:                          # 10 x 1000 on top of 5000 cash: flagged, recorded anyway
        eid, new, flags = E.record_fill_ex(s, account_id=ACC, side="BUY", security_id=OTHER, trade_date=date(2026, 2, 5),
                                           quantity=D(10), price=D(1000), fees=D(0), settlement_date=None,
                                           submission_id="sub-big-1", origin=C.Origin.MANUAL, mode="real")
    assert new and any("INSUFFICIENT_AVAILABLE_CASH" in f or "NEGATIVE_CASH" in f for f in flags), flags


# ------------------------------------------------------------------------------------------------ diagnostic
def _simulate_pre_fix_correction(db, buy, qty="50"):
    """What an older version accepted: the correction and its replacement written straight through the ledger writer."""
    corr = C.LedgerEvent(event_id="own:corr:prefix", lane=C.Lane.ACTUAL, account_id=ACC,
                         event_type=C.LedgerEventType.CORRECTION, event_date=date(2026, 1, 6), recorded_at=REC,
                         reference_id=buy, note="typed the wrong entry", origin=C.Origin.MANUAL)
    repl = C.LedgerEvent(event_id="own:repl:prefix", lane=C.Lane.ACTUAL, account_id=ACC, event_type=C.LedgerEventType.BUY_FILL,
                         event_date=date(2026, 1, 5), recorded_at=REC, security_id=SEC, quantity=D(qty), price=D(10),
                         fees=D(0), origin=C.Origin.MANUAL)
    with Store.open(db) as s:
        LedgerWriter(s).append_many([corr, repl])


def test_entitlement_inconsistencies_reports_an_already_stale_history_and_does_not_block_unrelated_entries(db):
    buy = build(db, other_security=True)
    with Store.open_readonly(db) as s:
        assert E.entitlement_inconsistencies(s, ACC, "real") == []
    _simulate_pre_fix_correction(db, buy)
    with Store.open_readonly(db) as s:
        found = E.entitlement_inconsistencies(s, ACC, "real")
    assert len(found) == 1 and DIV_ID in found[0] and "100" in found[0] and "50" in found[0] and "2026-02-01" in found[0]
    before = snap(db)
    assert before["income"] == D("100.00") and before["shares"][SEC] == D(50)         # nothing is restated
    # unrelated entries: a deposit, a purchase of another security, a purchase of SEC_A after the ex-date
    with Store.open(db) as s:
        E.record_cash(s, account_id=ACC, kind="DEPOSIT", on=date(2026, 2, 2), amount=D(100), submission_id="sub-dep-2",
                      origin=C.Origin.MANUAL, mode="real")
    assert fill(db, "BUY", "5", d=date(2026, 2, 5), sec=OTHER, sub="sub-fill-o")[0]
    assert fill(db, "BUY", "5", d=date(2026, 2, 6), sub="sub-fill-late")[0]
    with Store.open_readonly(db) as s:
        assert len(E.entitlement_inconsistencies(s, ACC, "real")) == 1                # still reported, still unchanged
    # an entry that changes the mismatch (the ex-date holding moves from 50 to 70) is refused
    bad = fill(db, "BUY", "20", d=date(2026, 1, 20), sub="sub-fill-bad")
    assert not bad[0] and REFUSAL in bad[1] and "holds 70 there" in bad[1], bad
