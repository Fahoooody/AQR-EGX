"""Rule-first event tagging: what fires, what stage the document states, and how history is kept.

Three properties are the point of this slice, and each has a test that fails without it:

1. a status phrase is evidence only for the sentence it sits in;
2. an issuer this system could not match stays unmatched — a later decision supersedes the row, it does
   not rewrite it;
3. nothing is invented: no rule, no event, no security id, no period.

Synthetic announcement text in a temporary home. No network, no model, no production store.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.identity import master as M
from egxlab.newsdoc import events as E
from egxlab.newsdoc.records import DocumentEvent, EventType, EventStatus, LinkStatus

CAIRO = timezone(timedelta(hours=2))
START = date(2020, 1, 1)
T1 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
T2 = T1 + timedelta(hours=4)
T3 = T1 + timedelta(days=2)
ON_DATE = date(2026, 11, 3)

AR_DIVIDEND = ("أوصى مجلس الإدارة بتوزيع أرباح نقدية على المساهمين عن العام المالي 2025 "
               "بواقع 0.50 جنيه للسهم")
EN_APPROVAL = ("The Board of Directors approved the distribution of free shares to shareholders for the "
               "year ended 31 December 2025")
TWO_SENTENCES = "Net profit rose in FY2025. Trading suspension of the shares was also announced."
WITHDRAWN = ("The company withdrew its earlier proposal. The general assembly decided to cancel the "
             "distribution of dividends approved last month")
BARE_DIVIDEND = "تم توزيع الكوبون بواقع 0.25 جنيه للسهم"
UNRELATED = "The weather in Cairo was mild and the office moved to a new building."


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s
    s.close()


@pytest.fixture
def master(home):
    _, s = home
    M.add_version(s, C.SecurityVersion(security_id="EGX0001", valid_from=START, ticker="CIB",
                                       name_en="Commercial International Bank Egypt",
                                       name_ar="التجارى الدولى مصر", issuer_id="ISS-CIB", origin=C.Origin.FIXTURE))
    M.add_version(s, C.SecurityVersion(security_id="EGX0002", valid_from=START, ticker="ONE",
                                       name_en="United Company", origin=C.Origin.FIXTURE))
    M.add_version(s, C.SecurityVersion(security_id="EGX0003", valid_from=START, ticker="TWO",
                                       name_en="United Company", origin=C.Origin.FIXTURE))
    return s


def tag(store, text, *, issuer="CIB", at=T1, obs="obs-1", doc="doc-1", **kw):
    return E.tag_document(store, observation_id=obs, text=text, on_date=ON_DATE, available_at=at,
                          recorded_at=at, issuer_text=issuer, doc_key=doc, origin=C.Origin.FIXTURE, **kw)


def rows(store):
    return store.query(DocumentEvent)


# ------------------------------------------------------------------ what fires
def test_an_arabic_board_recommendation_tags_the_dividend_and_its_stage(master):
    hits = E.scan(AR_DIVIDEND)
    by_type = {h.event_type: h for h in hits}
    assert by_type[EventType.DIVIDEND].status is EventStatus.ANNOUNCED
    assert by_type[EventType.GOVERNANCE].status is EventStatus.ANNOUNCED
    assert any(h.keyword == "توزيع أرباح" for h in hits)


def test_an_english_board_approval_tags_the_capital_action_and_the_governance_act(master):
    hits = {h.event_type: h for h in E.scan(EN_APPROVAL)}
    assert hits[EventType.CAPITAL_ACTION].status is EventStatus.APPROVED
    assert hits[EventType.GOVERNANCE].status is EventStatus.APPROVED
    assert hits[EventType.CAPITAL_ACTION].keyword == "free shares"


def test_capital_action_does_not_fire_on_a_plain_cash_dividend(master):
    types = {h.event_type for h in E.scan(AR_DIVIDEND)}
    assert EventType.DIVIDEND in types
    assert EventType.CAPITAL_ACTION not in types


def test_withdrawal_outranks_approval_inside_the_same_sentence(master):
    hits = {h.event_type: h for h in E.scan(WITHDRAWN)}
    assert hits[EventType.DIVIDEND].status is EventStatus.WITHDRAWN
    assert "priority order" in hits[EventType.DIVIDEND].status_basis


def test_the_board_mention_alone_does_not_create_a_governance_event(master):
    """A dividend sentence with no actor in it is one event, not two."""
    types = {h.event_type for h in E.scan(BARE_DIVIDEND)}
    assert types == {EventType.DIVIDEND}


def test_a_name_without_a_decision_verb_is_not_a_governance_event(master):
    hits = E.scan("Shares of United Company traded flat while the board of directors receives no order today.")
    assert EventType.GOVERNANCE not in {h.event_type for h in hits}


def test_no_rule_fires_on_an_unrelated_page(master):
    res = tag(master, UNRELATED)
    assert res.events == () and res.hits == () and res.link is None
    assert rows(master) == []
    assert "coverage fact" in res.reason


def test_scanning_is_deterministic_and_names_the_rule_that_fired(master):
    first, second = E.scan(AR_DIVIDEND), E.scan(AR_DIVIDEND)
    assert first == second
    assert {h.rule_id for h in first} <= {rid for rid, _et, _p in E.TYPE_RULES}
    assert all(h.rule_id.endswith(".v2") for h in first)
    assert E.RULE_VERSION == "newsdoc.events/2"


def test_the_tagging_fold_folds_letters_exactly_like_the_master(master):
    """Linking uses the master's folding; tagging must use the same letters, or a name could match in one
    place and not the other. Punctuation is the only deliberate difference (it carries sentence ends)."""
    name = "شركة التجاري الدولي (مصر)"
    assert " ".join(E.fold(name).replace("(", " ").replace(")", " ").split()) == M.normalize_alias(name)


def test_uppercase_at_the_start_of_a_sentence_does_not_hide_an_english_rule(master):
    """Without casefolding every English phrase rule silently died on sentence-initial capitals while
    Arabic, which has no case, kept passing — the tests would have looked green and meant nothing."""
    assert any(h.event_type is EventType.RESULTS for h in E.scan("Net profit rose."))
    assert any(h.event_type is EventType.RESULTS for h in E.scan("net profit rose."))


# ------------------------------------------------------------------ status scoping (the leak)
def test_a_status_word_does_not_travel_from_one_sentence_to_the_next(master):
    hits = {h.event_type: h for h in E.scan(TWO_SENTENCES)}
    assert hits[EventType.RESULTS].status is EventStatus.UNKNOWN
    assert hits[EventType.TRADING_STATUS].status is EventStatus.ANNOUNCED
    assert "same sentence" in hits[EventType.TRADING_STATUS].status_basis
    assert "carries 2 event phrases" in hits[EventType.RESULTS].status_basis


def test_the_same_status_word_inside_the_sentence_does_attach(master):
    hits = {h.event_type: h for h in E.scan("Net profit was announced in FY2025. The office moved.")}
    assert hits[EventType.RESULTS].status is EventStatus.ANNOUNCED


def test_a_single_event_document_may_take_its_status_from_elsewhere_but_says_so(master):
    hits = {h.event_type: h for h in E.scan("Net profit rose in FY2025. Nothing else. It was recommended only.")}
    hit = hits[EventType.RESULTS]
    assert hit.status is EventStatus.ANNOUNCED
    assert "document-level" in hit.status_basis


# ------------------------------------------------------------------ linking through the tag
def test_a_matched_issuer_is_written_on_every_event_of_the_document(master):
    res = tag(master, EN_APPROVAL)
    assert res.link.status is LinkStatus.MATCHED and res.link.security_id == "EGX0001"
    assert {e.security_id for e in res.events} == {"EGX0001"}
    assert {e.issuer_id for e in res.events} == {"ISS-CIB"}
    assert all(e.link_status is LinkStatus.MATCHED for e in res.events)
    assert res.tagged_security_ids == ("EGX0001",)


def test_an_arabic_issuer_name_links_the_same_way(master):
    res = tag(master, AR_DIVIDEND, issuer="التجاري الدولي مصر")
    assert res.link.security_id == "EGX0001"
    assert all(e.security_id == "EGX0001" for e in res.events)


def test_an_unmatched_issuer_still_keeps_the_event_and_records_the_state(master):
    res = tag(master, BARE_DIVIDEND, issuer="Farafsha Cement Company")
    event = res.events[0]
    assert event.link_status is LinkStatus.UNMATCHED
    assert event.security_id is None and event.issuer_id is None
    assert res.link.quarantine_id and res.link.quarantine_id in event.notes
    assert master.conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0] == 1
    assert master.quarantined()[0]["record_kind"] == "DocumentEvent"


def test_an_ambiguous_issuer_never_becomes_a_security_id_on_the_event(master):
    res = tag(master, BARE_DIVIDEND, issuer="United Company")
    assert res.link.status is LinkStatus.AMBIGUOUS
    assert res.events[0].security_id is None
    assert res.events[0].link_status is LinkStatus.AMBIGUOUS


def test_an_issuer_the_master_only_learned_later_is_unmatched_on_the_earlier_date(master):
    """Date-scoped identity: a security listed in June cannot be the link of a March announcement."""
    res = E.tag_document(master, observation_id="obs-1", text=BARE_DIVIDEND, on_date=date(2026, 3, 1),
                         available_at=T1, recorded_at=T1, issuer_text="Delta New Listing",
                         origin=C.Origin.FIXTURE)
    M.add_version(master, C.SecurityVersion(security_id="EGX0009", valid_from=date(2026, 6, 1),
                                            ticker="DLTA", name_en="Delta New Listing", origin=C.Origin.FIXTURE))
    assert res.events[0].link_status is LinkStatus.UNMATCHED
    later = E.tag_document(master, observation_id="obs-2", text=BARE_DIVIDEND, on_date=date(2026, 6, 2),
                           available_at=T3, recorded_at=T3, issuer_text="Delta New Listing",
                           origin=C.Origin.FIXTURE)
    assert later.events[-1].security_id == "EGX0009"


# ------------------------------------------------------------------ period
def test_the_period_is_taken_from_the_text_and_kept_in_the_event_key(master):
    res = tag(master, AR_DIVIDEND, issuer="CIB")
    dividend = [e for e in res.events if e.event_type is EventType.DIVIDEND][0]
    assert dividend.period == "2025-FY"
    assert dividend.event_key == E.event_key(event_type=EventType.DIVIDEND, identity="sid:EGX0001",
                                             period="2025-FY")


def test_a_year_alone_is_not_a_period_and_the_reason_is_written_down(master):
    res = tag(master, "The company paid EGP 12 in 2025 as a dividend coupon.", issuer="CIB")
    dividend = [e for e in res.events if e.event_type is EventType.DIVIDEND][0]
    assert dividend.period is None
    assert "period note: only a year appears" in dividend.notes


def test_a_period_supplied_by_the_caller_wins_and_is_attributable(master):
    res = tag(master, BARE_DIVIDEND, issuer="CIB", period="2026-Q1")
    assert res.events[0].period == "2026-Q1"


# ------------------------------------------------------------------ dedupe, supersession, history
def test_retagging_the_same_state_appends_nothing(master):
    first = tag(master, AR_DIVIDEND)
    again = tag(master, AR_DIVIDEND, at=T2, obs="obs-2", doc="doc-2")
    assert len(again.deduplicated) == len(first.events)
    assert len(rows(master)) == len(first.events)
    assert {e.event_id for e in again.events} == {e.event_id for e in first.events}


def test_a_status_change_supersedes_and_leaves_the_earlier_row_intact(master):
    announced = tag(master, AR_DIVIDEND, at=T1)
    dividend_id = [e.event_id for e in announced.events if e.event_type is EventType.DIVIDEND][0]
    approved_text = AR_DIVIDEND.replace("أوصى", "اعتمد")
    approved = tag(master, approved_text, at=T2, obs="obs-2", doc="doc-2")
    new = [e for e in approved.events if e.event_type is EventType.DIVIDEND and e.supersedes][-1]
    assert new.event_status is EventStatus.APPROVED
    assert new.supersedes == dividend_id
    assert new.event_key == [e for e in announced.events if e.event_id == dividend_id][0].event_key
    stored = {e.event_id: e for e in rows(master)}
    assert stored[dividend_id].event_status is EventStatus.ANNOUNCED, "the old row must not be edited"
    superseded = [e for e in approved.events if e.supersedes]
    assert len(superseded) == 2, "both the dividend and the board act changed state"
    assert len(rows(master)) == len(announced.events) + len(superseded)


def test_a_security_id_learned_later_supersedes_rather_than_rewriting_the_unmatched_row(master):
    """This is the test for "deduplication that does not rewrite history with future knowledge"."""
    before = tag(master, BARE_DIVIDEND, issuer="Farafsha Cement Company", at=T1)
    old = before.events[0]
    assert old.link_status is LinkStatus.UNMATCHED and old.security_id is None
    M.add_version(master, C.SecurityVersion(security_id="EGX0007", valid_from=START, ticker="FRFC",
                                            name_en="Farafsha Cement Company", origin=C.Origin.FIXTURE))
    after = tag(master, BARE_DIVIDEND, issuer="Farafsha Cement Company", at=T2, obs="obs-2", doc="doc-2")
    new = after.events[0]
    assert new.security_id == "EGX0007" and new.event_key != old.event_key
    assert new.supersedes == old.event_id
    stored = {e.event_id: e for e in rows(master)}
    assert stored[old.event_id].link_status is LinkStatus.UNMATCHED
    assert stored[old.event_id].security_id is None
    assert len(stored) == 2


def test_a_superseding_row_records_what_it_replaced_in_its_notes(master):
    tag(master, AR_DIVIDEND, at=T1)
    approved = tag(master, AR_DIVIDEND.replace("أوصى", "اعتمد"), at=T2, obs="obs-2", doc="doc-2")
    new = [e for e in approved.events if e.supersedes][0]
    assert "supersedes de_" in new.notes and "ANNOUNCED" in new.notes and "APPROVED" in new.notes


def test_interrupted_tagging_restarts_without_duplicates(master):
    tag(master, AR_DIVIDEND, at=T1)
    res = tag(master, AR_DIVIDEND, at=T1, obs="obs-1", doc="doc-1")   # same call replayed after a crash
    assert res.events and all(e.event_id for e in res.events)
    assert len(rows(master)) == len(E.scan(AR_DIVIDEND))
    replay = tag(master, AR_DIVIDEND, at=T1)
    assert len(rows(master)) == len(E.scan(AR_DIVIDEND)) and replay.deduplicated


# ------------------------------------------------------------------ point-in-time view
def test_visible_is_the_state_the_system_held_at_that_instant(master):
    tag(master, AR_DIVIDEND, at=T1)
    at_t1 = E.visible(master, T1)
    assert at_t1 and all(e.event_status is not EventStatus.EFFECTIVE for e in at_t1)
    approved = tag(master, AR_DIVIDEND.replace("أوصى", "اعتمد"), at=T2, obs="obs-2", doc="doc-2")
    keys = {e.event_key for e in approved.events if e.supersedes}
    at_t2 = {e.event_key: e for e in E.visible(master, T2)}
    at_t1_again = {e.event_key: e for e in E.visible(master, T1)}
    for key in keys:
        assert at_t2[key].event_status is EventStatus.APPROVED
        assert at_t1_again[key].event_status is EventStatus.ANNOUNCED, "a later approval must not leak backwards"


def test_visible_before_anything_was_tagged_is_empty(master):
    tag(master, AR_DIVIDEND, at=T1)
    assert E.visible(master, T1 - timedelta(microseconds=1)) == ()


def test_visible_filters_by_security(master):
    tag(master, BARE_DIVIDEND, issuer="United Company", at=T1)
    tag(master, AR_DIVIDEND, issuer="CIB", at=T2, obs="obs-2", doc="doc-2")
    cib = E.visible(master, T2, security_id="EGX0001")
    assert cib and {e.security_id for e in cib} == {"EGX0001"}
    assert E.visible(master, T2, security_id="EGX0002") == (), "an ambiguous tag has no security to filter on"
    unresolved = [e for e in E.visible(master, T2) if e.link_status is LinkStatus.AMBIGUOUS]
    assert unresolved and all(e.security_id is None for e in unresolved)


def test_a_backfill_cannot_supersede_the_state_that_was_current(master):
    """A row that only became available at T3 must not be treated as the prior state of a tag whose
    available_at is T1; otherwise a late arrival silently edits the history of what was known when."""
    late = tag(master, AR_DIVIDEND.replace("أوصى", "اعتمد"), at=T3)
    backfill = tag(master, AR_DIVIDEND, at=T1, obs="obs-0", doc="doc-0")
    assert all(e.supersedes is None for e in backfill.events)
    assert {e.event_key for e in late.events} & {e.event_key for e in backfill.events}
    current = {e.event_key: e for e in E.visible(master, T3)}
    for e in backfill.events:
        if e.event_type in {x.event_type for x in late.events}:
            assert current[e.event_key].available_at == T3


def test_events_are_written_through_the_existing_store_with_two_clocks(master):
    res = tag(master, AR_DIVIDEND, at=T1)
    for e in res.events:
        assert e.available_at == T1 and e.recorded_at == T1
        assert e.origin is C.Origin.FIXTURE
        assert e.rule_version == E.RULE_VERSION
        assert e.excerpt and len(e.excerpt) <= 400
        assert "rule: ev." in e.notes
    stored = rows(master)
    assert len(stored) == len(res.events)
    assert master.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='DocumentEvent'").fetchone()[0] == len(res.events)
