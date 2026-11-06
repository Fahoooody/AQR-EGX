"""One instant of what this system knew, and the only feed the engine may read from it.

The property under test is the direction of time. A review, a correction, a rejection, or a document that
arrived later must not appear in an earlier snapshot — not as a value, not as a count, not in the digest —
and rebuilding that earlier snapshot after those arrivals must give the same bytes it gave before. Everything
else here is plumbing towards that claim: the timestamp vocabulary stated once, the existing two-clock filter
reused rather than re-derived, and a publish pass that replays without duplicating.

Synthetic documents in a temporary home. No network, no model, no production store, no engine mathematics.
"""
from __future__ import annotations

import csv
import inspect
import io
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab import library as L
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.identity import master as M
from egxlab.newsdoc import capture as CP
from egxlab.newsdoc import events as E
from egxlab.newsdoc import export as X
from egxlab.newsdoc import facts as F
from egxlab.newsdoc import health as H
from egxlab.newsdoc import report as R
from egxlab.newsdoc.records import LinkStatus, SourceState
from tests.newsdelivery import chain_claim

CAIRO = timezone(timedelta(hours=2))
START = date(2020, 1, 1)
T1 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
T2 = T1 + timedelta(hours=4)
T3 = T1 + timedelta(days=2)
T4 = T3 + timedelta(days=1)
ON_DATE = date(2026, 11, 3)

STATEMENT = """Consolidated Financial Statements
For the full year 2025
Revenue 3,400 million EGP
Net profit 1,250.5 million EGP
"""

# The records-only reading is reached by naming an ask, not by leaving a flag at a default. One module-level ask
# keeps the reconstructions in this file comparable — the identity of a records-only body includes who requested it.
AUDIT = X.AuditRequest(requested_by="Owner's audit", purpose="check what the grants in force at the instant permitted")


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s, tmp_path
    s.close()


@pytest.fixture
def store(home):
    return home[1]


def observe(store, oid, *, at=T1, identity="Test Issuer IR", source_id="test.ir"):
    """An observation row, so a published claim cites something this system actually held."""
    store.put_observation(C.SourceObservation(
        observation_id=oid, origin=C.Origin.FIXTURE, source_id=source_id, source_identity=identity,
        fetched_at=at, content_hash="sha-" + oid, parser_version="test/1",
        retention_basis="synthetic fixture"))


def propose(store, text=STATEMENT, *, obs="obs-1", at=T1, doc=None, **kw):
    return F.propose(store, observation_id=obs, text=text, available_at=at, recorded_at=at, doc_key=doc, **kw)


def of_metric(result, metric):
    rows = [c for c in result.candidates if c.metric == metric]
    assert len(rows) == 1, f"expected one {metric} candidate, got {[c.metric for c in result.candidates]}"
    return rows[0]


def confirm(store, cand, *, at=T2, value=None):
    return F.confirm_by_owner(store, fact_id=cand.fact_id, by="owner", at=at, typed_value=value)


def claims(store):
    return store.query(C.EvidenceClaim)


def add_doc(home, name, text, *, key="cib-2025-fy", now=T1, published_at=None, reason=None,
            sensitivity="normal", uses=("search",), granted_by="Owner"):
    st, s, tmp = home
    p = Path(tmp) / name
    p.write_bytes(text.encode("utf-8"))
    return L.add_document(s, st, p, doc_key=key, source="fictional test source", granted_by=granted_by,
                          basis="synthetic test material", now=now, published_at=published_at,
                          title=text.splitlines()[0], reason=reason, sensitivity=sensitivity, uses=list(uses))


# ------------------------------------------------------------------ the vocabulary, stated once
def test_the_vocabulary_names_every_clock_the_research_package_raises():
    """The package speaks of six times; each one is a field on a record that already exists here."""
    joined = " ".join(f"{q} {f}" for q, f in X.VOCABULARY).lower()
    for phrase in ("source says it published", "when we asked", "usable here", "extraction became usable",
                   "review put a fact in force", "as_of"):
        assert phrase in joined, phrase
    assert "available_at" in joined and "recorded_at" in joined, "rule 2's two clocks are the pair everything maps to"
    assert "publicationclaim" in joined, "a source-stated date is kept as a claim, never as availability"


def test_the_snapshot_carries_its_own_vocabulary_so_a_reader_can_check_the_field_names(home):
    body = X.snapshot(home[1], T2)
    assert body["vocabulary"] == [{"question": q, "field": f} for q, f in X.VOCABULARY]
    assert body["policy"] == F.POLICY_VERSION and body["rule_version"] == E.RULE_VERSION
    assert body["export_version"] == X.EXPORT_VERSION


def test_a_source_date_on_the_page_does_not_make_a_document_available_before_we_held_it(home):
    add_doc(home, "a.txt", STATEMENT, now=T1, published_at=None)
    before = X.snapshot(home[1], T1 - timedelta(minutes=1))
    assert before["documents"] == [] and before["counts"]["documents"] == 0
    after = X.snapshot(home[1], T2)
    row = after["documents"][0]
    assert row["published_at"] is None and row["available_at"] == T1.isoformat()
    assert row["recorded_at"] == T1.isoformat()


def test_a_source_certified_publication_time_is_kept_beside_availability_not_replacing_it(home):
    """Rule 2 allows availability to come from the source when the source is certified; both fields stay visible."""
    published = T1 - timedelta(days=90)
    add_doc(home, "b.txt", STATEMENT, now=T1, published_at=published)
    row = X.snapshot(home[1], T2)["documents"][0]
    assert row["published_at"] == published.isoformat() and row["available_at"] == published.isoformat()
    assert row["recorded_at"] == T1.isoformat(), "when this system wrote the row is a separate fact from availability"


def test_a_failed_request_is_an_attempt_and_never_a_document(home):
    st, s, _ = home
    CP.capture(s, st, source_id="egx.missing", url="https://egx.invalid/listing", body=b"<html>Not Found</html>",
               granted_by="synthetic test harness",
               requested_at=T1, run_id="run-1", status=404, responded_at=T1 + timedelta(seconds=2),
               headers={"content-type": "text/html; charset=utf-8"})
    H.derive(s, source_id="egx.missing", as_of=T2)
    body = X.snapshot(s, T2, source_ids=["egx.missing"])
    assert body["documents"] == [] and body["facts"] == []
    src = body["sources"][0]
    assert src["state"] != SourceState.HEALTHY.value
    assert src["attempts"] == 1 and len(src["basis_attempts"]) == 1
    assert "HTTP_ERROR" in src["reason"], "the health sentence names the outcome, not a guess about why"


def test_the_source_view_says_unknown_when_nothing_was_judged(store):
    row = X.source_rows(store, T2, source_ids=["never.tried"])[0]
    assert row["state"] == "UNKNOWN"
    assert "UNKNOWN" in row["reason"] and "not as healthy" in row["reason"]
    assert "usable" in row["reason"] and "instant this system wrote it" in row["reason"], \
        "the sentence names the clock that bound the attempt, not merely that nothing was found"


# ------------------------------------------------------------------ the direction of time
def test_a_review_made_at_t3_is_invisible_to_a_reader_at_t2(store):
    net = of_metric(propose(store), "net_profit_or_loss")
    confirm(store, net, at=T3)
    assert X.snapshot(store, T2)["facts"] == []
    assert len(X.snapshot(store, T3)["facts"]) == 1


def test_an_earlier_snapshot_reproduces_byte_for_byte_after_a_later_correction(store):
    """The whole point of the as_of argument: rebuilding T2 after T3 must not change T2."""
    net = of_metric(propose(store), "net_profit_or_loss")
    confirm(store, net, at=T2)
    first = X.snapshot(store, T2)
    confirm(store, net, at=T3, value="1,300")
    again = X.snapshot(store, T2)
    assert again == first and again["digest"] == first["digest"]
    assert X.canonical(again) == X.canonical(first)
    later = X.snapshot(store, T3)
    assert [r["value"] for r in later["facts"] if r["metric"] == "net_profit_or_loss"] == ["1300"]
    assert later["digest"] != first["digest"]


def test_a_later_rejection_removes_the_fact_only_from_the_later_view(store):
    rev = of_metric(propose(store), "revenue")
    confirm(store, rev, at=T2)
    assert len(X.snapshot(store, T2)["facts"]) == 1
    F.reject(store, fact_id=rev.fact_id, by="owner", at=T3, note="comparative column, not this year")
    assert len(X.snapshot(store, T2)["facts"]) == 1, "the engine's earlier snapshot must reproduce, not be edited"
    assert X.snapshot(store, T3)["facts"] == []


def test_an_extraction_that_arrived_later_is_absent_from_the_earlier_view(home):
    st, s, _ = home
    propose(s, obs="obs-1")
    before = X.snapshot(s, T2)
    propose(s, obs="obs-2", at=T3, doc="other-doc", text="Total assets 12,000 million EGP\nFY 2024\n")
    after = X.snapshot(s, T2)
    assert after == before and after["digest"] == before["digest"]
    assert len(X.snapshot(s, T3)["facts"]) == 0 and X.snapshot(s, T3)["excluded"].get("candidate") == 3


def test_unconfirmed_readings_are_counted_in_the_open_rather_than_hidden(home):
    st, s, _ = home
    propose(s)
    body = X.snapshot(s, T2)
    assert body["facts"] == [] and body["counts"]["excluded"] == 2
    assert body["excluded"] == {"candidate": 2}
    assert any("row label" in n for n in body["notes"]), "the snapshot says what it left out and why"


def test_a_tag_that_resolved_later_supersedes_rather_than_rewriting_history(home):
    st, s, _ = home
    observe(s, "obs-1")
    first = E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1,
                           recorded_at=T1, issuer_text="Farid Bank", origin=C.Origin.FIXTURE)
    assert {e.link_status for e in first.events} == {LinkStatus.UNMATCHED}
    M.add_version(s, C.SecurityVersion(security_id="EGX0777", valid_from=START, ticker="FBD",
                                       name_en="Farid Bank", issuer_id="ISS-FBD", origin=C.Origin.FIXTURE))
    second = E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T3,
                            recorded_at=T3, issuer_text="Farid Bank", origin=C.Origin.FIXTURE)
    assert any(e.link_status is LinkStatus.MATCHED for e in second.events)

    at_t2 = X.snapshot(s, T2)
    assert at_t2["events"] and all(e["link_status"] == "UNMATCHED" for e in at_t2["events"])
    at_t3 = X.snapshot(s, T3)
    assert any(e["link_status"] == "MATCHED" and e["security_id"] == "EGX0777" for e in at_t3["events"])
    assert X.snapshot(s, T2)["digest"] == at_t2["digest"], "resolving the issuer later must not edit the T2 view"
    # One real event is one row: the matched row supersedes the unmatched one across the key change, so a
    # view that groups by event_key alone would report the same event twice, once as unresolved.
    assert len(at_t3["events"]) == 1, [(e["link_status"], e["event_key"], e["event_id"]) for e in at_t3["events"]]
    assert at_t3["events"][0]["link_status"] == "MATCHED"


def test_a_document_backfilled_after_the_cutoff_is_invisible_before_it_was_recorded(home):
    """The availability clock alone leaks: a certified early publication date makes ``available_at`` the past.

    ``library.eligible`` filters a historical scope on both clocks (``library.py:575``). The snapshot must not be
    the one place in this package that reads only one of them, or a backfill reaches backwards into a view the
    system already issued.
    """
    st, s, _ = home
    add_doc(home, "backfill.txt", STATEMENT, now=T3, published_at=T1 - timedelta(days=90))
    row = (L.versions(s, "cib-2025-fy"))[0]
    assert row.available_at <= T2 and row.recorded_at == T3, "the split this test needs: usable then, not yet held then"
    assert X.snapshot(s, T2)["documents"] == [], "recorded after the cutoff is absent whatever the page prints"
    late = X.snapshot(s, T3)["documents"]
    assert [d["doc_key"] for d in late] == ["cib-2025-fy"] and late[0]["recorded_at"] == T3.isoformat()


def test_an_extraction_recorded_after_the_cutoff_is_invisible_even_when_the_page_was_available_then(home):
    st, s, _ = home
    observe(s, "obs-1")
    cand = of_metric(F.propose(s, observation_id="obs-1", text=STATEMENT, available_at=T1, recorded_at=T2, doc_key=None),
                     "net_profit_or_loss")
    confirm(s, cand, at=T2)
    assert X.snapshot(s, T1)["facts"] == [] and X.snapshot(s, T1)["excluded"] == {}, \
        "a candidate this system had not yet written is not a row and not even a count"
    at_t2 = X.snapshot(s, T2)
    assert [r["fact_id"] for r in at_t2["facts"]] == [cand.fact_id]


def test_a_tag_recorded_after_the_cutoff_is_invisible_to_an_earlier_view(home):
    st, s, _ = home
    observe(s, "obs-1")
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T3,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE)
    assert X.snapshot(s, T2)["events"] == [], "a tag written later cannot annotate an earlier instant"
    assert X.snapshot(s, T3)["events"], "the same tag is visible at its own instant"


# ------------------------------------------------------- the trusted write clock (blocker 5, Claude 9f154c9)
def deliver(home, body, *, key="cib-2025-fy", at=T1, uses=("search",), granted_by="Owner",
            source_id="fixture:egx-beta", url="https://example.invalid/bulletin/1", claim=True, **kw):
    """One delivery through the real capture path, on the clocks the delivery declares.

    The write clock is not this helper's to state — production reads it inside ``capture`` and so does the test,
    through the pinned ``clock`` fixture. A test that wants a late arrival moves that clock forward before
    calling, which is the only way to ask "what if this row had not been written yet?" without the suite
    depending on today's date.

    ``claim`` carries the ordering answer a fetcher that has read the chain gives (see
    ``tests/newsdelivery.py``): for a document the record already holds, that claim — and not any clock the
    delivery declares — is what lets a restatement register. ``claim=False`` is the refused shape.
    """
    st, s, _ = home
    if claim and "expected_predecessor" not in kw:
        kw["expected_predecessor"] = chain_claim(s, source_id=source_id, url=url, requested_at=at,
                                                 body=body, doc_key=key)
    return CP.capture(s, st, source_id=source_id, url=url, body=body, requested_at=at, responded_at=at,
                      status=200, run_id="run-1", granted_by=granted_by, retention_basis="synthetic test material",
                      source_identity="Test Issuer IR", doc_key=key, headers={"content-type": "text/plain"},
                      promote_uses=uses, **kw)


def test_a_late_retry_of_an_old_delivery_is_absent_from_the_instant_it_claims(home, clock):
    """A document is usable here from the later of its delivery clock and the moment this system actually wrote it."""
    st, s, _ = home
    clock.at(T3)
    res = deliver(home, STATEMENT.encode(), at=T1)
    assert res.attempt.persisted_at == T3, "the writer stamped the instant the row landed, not the one the page claims"
    assert res.version.available_at == res.version.recorded_at == T3, "the write clock bounds the library row"
    assert X.snapshot(s, T2)["documents"] == [], "the retry had not happened yet at T2, whatever its page says"
    late = X.snapshot(s, T3)["documents"]
    assert [d["doc_key"] for d in late] == ["cib-2025-fy"]
    assert "No document version was available at this instant" in R.render(s, st, T2)["markdown"]


def test_a_review_written_late_with_an_earlier_declared_date_reaches_no_earlier_view(home, clock):
    """The engine-facing feed is the same guarantee: a confirmation this system had not yet made is not a fact."""
    st, s, _ = home
    observe(s, "obs-1")
    cand = of_metric(F.propose(s, observation_id="obs-1", text=STATEMENT, available_at=T1, recorded_at=T1,
                               doc_key=None), "net_profit_or_loss")
    clock.at(T3)
    F.confirm_by_owner(s, fact_id=cand.fact_id, by="owner", at=T1)
    early = X.snapshot(s, T2)
    assert early["facts"] == [] and early["excluded"] == {"candidate": 2}, early["excluded"]
    assert X.publish(s, at=T2).created == (), "a publish pass at T2 cannot see a T3 write"
    assert X.claims_at(s, T2).claims == () and X.engine_payload(s, T2)["rows"] == []
    at_t3 = X.snapshot(s, T3)
    assert [r["fact_id"] for r in at_t3["facts"]] == [cand.fact_id]
    assert at_t3["excluded"] == {"candidate": 1}, "the other reading is still an open candidate at T3"
    assert len(X.publish(s, at=T3).created) == 1
    assert X.claims_at(s, T2).claims == (), "the claim written later still keeps its write clock, not its declared one"


def test_a_candidate_written_late_is_absent_from_an_earlier_instant_even_with_the_page_already_there(home, clock):
    """Both halves of the review's case: the extraction *and* the document it cites arrived late."""
    st, s, _ = home
    observe(s, "obs-1")
    add_doc(home, "early.txt", STATEMENT, now=T1, key="early-doc")
    clock.at(T3)
    F.propose(s, observation_id="obs-1", text=STATEMENT, available_at=T1, recorded_at=T1, doc_key="early-doc")
    assert X.snapshot(s, T2)["facts"] == [] and X.snapshot(s, T2)["counts"]["excluded"] == 0
    assert X.snapshot(s, T2)["excluded"] == {}, "not even the open count may reach back"
    assert X.snapshot(s, T3)["counts"]["excluded"] == 2


def test_a_tag_written_late_with_an_earlier_available_at_is_absent_from_an_earlier_view(home, clock):
    st, s, _ = home
    observe(s, "obs-1")
    clock.at(T3)
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T1,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE)
    assert X.snapshot(s, T2)["events"] == [] and X.snapshot(s, T2)["counts"]["events"] == 0
    assert X.snapshot(s, T3)["events"], "the same tag is readable at its own write instant"


def test_a_grant_written_late_does_not_open_an_earlier_view(home, clock):
    """Historical evidence inclusion, tested on its own: a permission row arriving later widens nothing.

    The delivery at T3 restates the page and carries a *wider* grant; the instant under the reader's question is
    T2, where the grant in force covered ``search`` alone. Both the served view and the records-only reconstruction
    refuse the wider use, so the axis a caller chooses can only take rows away, never hand them back.
    """
    st, s, _ = home
    deliver(home, STATEMENT.encode(), at=T1, uses=("search",))
    observe(s, "obs-1")
    cand = of_metric(propose(s, obs="obs-1", at=T1, doc="cib-2025-fy"), "net_profit_or_loss")
    confirm(s, cand, at=T1)
    assert len(X.publish(s, at=T1, use="search").created) == 1, "a row exists for the gate to refuse or keep"
    clock.at(T3)
    deliver(home, STATEMENT.replace("1,250.5", "1,254.0").encode(), at=T2, revision_reason="restated",
            uses=("search", "assistant_context"))
    for ask in (None, AUDIT):
        body = X.snapshot(s, T2, use="assistant_context", records_only=ask)
        assert body["documents"] == [] and body["facts"] == []
        assert withheld(body) == {"cib-2025-fy": "USE_NOT_GRANTED"}, f"records_only={ask}"
        assert X.claims_at(s, T2, use="assistant_context", records_only=ask).claims == ()
    for ask in (None, AUDIT):
        assert len(X.snapshot(s, T2, use="search", records_only=ask)["facts"]) == 1, \
            "the use the instant did grant keeps its row on both readings"
        assert len(X.claims_at(s, T2, use="search", records_only=ask).claims) == 1


def test_a_narrowing_written_late_holds_an_older_view_back_when_it_is_served_now(home, clock):
    """Current access, tested apart from inclusion: a grant taken back since applies to a historical view today.

    The same instant, the same rows, two callers. The one being served now gets the document withheld and the
    reason names the standing record; the one who asked for the records-only reconstruction gets the rows the
    instant's own grant permitted, with the section that says what the reading is and who requested it. Nothing in
    the store changes between them, and the reconstruction is not the issued artifact — its digest differs.
    """
    st, s, _ = home
    deliver(home, STATEMENT.encode(), at=T1, uses=("search", "assistant_context"))
    observe(s, "obs-1")
    cand = of_metric(propose(s, obs="obs-1", at=T1, doc="cib-2025-fy"), "net_profit_or_loss")
    confirm(s, cand, at=T1)
    assert len(X.publish(s, at=T1, use="assistant_context").created) == 1
    clock.at(T3)
    deliver(home, STATEMENT.replace("1,250.5", "1,254.0").encode(), at=T2, revision_reason="restated",
            uses=("search",))

    body = X.snapshot(s, T2, use="assistant_context")
    assert body["documents"] == [] and body["facts"] == [] and body["access"]["withheld"] == {
        "documents": 1, "facts": 1, "events": 0}, body["access"]
    assert withheld(body) == {"cib-2025-fy": "NOW_USE_NOT_GRANTED"}
    assert "narrowing" in body["access"]["documents"][0]["detail"]
    assert body["access"]["axis"] == "served" and body["access"]["by_standing_record"] == 1
    assert any("restriction the record carries" in n for n in body["notes"])
    assert X.claims_at(s, T2, use="assistant_context").claims == ()
    assert X.engine_payload(s, T2, use="assistant_context")["rows"] == []

    issued = X.snapshot(s, T2, use="assistant_context", records_only=AUDIT)
    assert [d["doc_key"] for d in issued["documents"]] == ["cib-2025-fy"] and len(issued["facts"]) == 1
    assert issued["access"]["axis"] == "records-only reconstruction" and issued["access"]["by_standing_record"] == 0
    assert issued["access"]["requested_by"] == "Owner's audit"
    assert len(X.claims_at(s, T2, use="assistant_context", records_only=AUDIT).claims) == 1
    assert len(claims(s)) == 1, "the narrowing deleted and edited nothing: it changed who is shown the row"
    assert issued["digest"] != body["digest"], "the two readings of one instant are two artifacts, not one body " \
                                               "with a footnote"


def test_a_source_health_view_ignores_an_attempt_this_system_had_not_recorded_yet(home, clock):
    """The window a health judgement covers is a claim about the source; the write clock is a fact about us."""
    st, s, _ = home
    clock.at(T3)
    deliver(home, STATEMENT.encode(), at=T1)
    early = H.derive(s, source_id="fixture:egx-beta", as_of=T2, record=False, origin=C.Origin.DEMO)
    assert early.state is SourceState.UNKNOWN and early.attempts == 0, early.reason
    assert X.snapshot(s, T2)["sources"] == [], "an attempt not yet written is not even a source to report"
    late = H.derive(s, source_id="fixture:egx-beta", as_of=T3, record=False)
    assert late.attempts == 1 and late.state is SourceState.HEALTHY, late.reason
    assert [r["source_id"] for r in X.snapshot(s, T3)["sources"]] == ["fixture:egx-beta"]


def test_a_row_written_before_the_write_clock_exists_is_counted_as_unbounded_rather_than_assumed_safe(home, clock):
    """The guarantee binds a row that carries the clock; a row that does not is bounded only by what it declares.

    Every writer stamps now, so the only rows without a clock are ones a store already held from before it —
    and silence about them would be the leak wearing a different coat: a report claiming "nothing later than
    this instant appears" over a row whose write instant is unknown would be claiming a property the record
    cannot support. The row is kept, counted, and named.
    """
    st, s, _ = home
    observe(s, "obs-1")
    add_doc(home, "no-clock.txt", STATEMENT, now=T1, key="no-clock")
    clock.unstamped()
    legacy = propose(s, obs="obs-1", at=T1, doc="no-clock").candidates[0]
    clock.epoch()
    body = X.snapshot(s, T2)
    assert body["persistence"]["unbounded"] > 0 and body["persistence"]["bounded"] == 0, body["persistence"]
    assert any("no write clock" in note for note in body["notes"]), body["notes"]

    clock.at(T3)
    deliver(home, STATEMENT.encode(), key="clocked", at=T1)
    assert X.snapshot(s, T2)["counts"]["documents"] == 1, "the clocked document is still absent at T2"
    bounded = X.snapshot(s, T3)
    assert bounded["persistence"]["bounded"] >= 1, bounded["persistence"]
    assert legacy.persisted_at is None, "a row the store held before the clock exists stays without one"
    assert X.snapshot(s, T2)["excluded"] == {"candidate": 2}, ("an unbounded row is still bounded by what it "
                                                               "declared, so it reaches the earlier view — which "
                                                               "is why the note counts it rather than vouching for it")


def test_the_library_rows_behind_a_view_are_counted_as_declared_only(home, clock):
    """The write clock bounds the rows this package writes, and the report says where its reach stops.

    ``persistence`` counts three populations, because one number would be a claim the record cannot support: the
    newsdoc rows bounded by a clock this system stamped, the rows it has with no clock at all, and the library
    rows the document list and the access gate are built from — which have no clock field to carry. A filing made
    through the library's own path declares its ``recorded_at``; capture sets it from the trusted clock. Both are
    true statements, but only the second is one the view can vouch for.
    """
    st, s, _ = home
    add_doc(home, "d.txt", STATEMENT, now=T1)
    observe(s, "obs-1")
    clock.at(T3)
    propose(s, obs="obs-1", at=T1, doc="d.txt")
    deliver(home, STATEMENT.replace("1,250.5", "1,254.0").encode(), key="other-doc", at=T3)
    body = X.snapshot(s, T3)
    assert body["persistence"]["bounded"] == 3, \
        f"two extractions and the delivery attempt, all stamped by the writer: {body['persistence']}"
    assert body["persistence"]["unbounded"] == 0, body["persistence"]
    assert body["persistence"]["declared_only"] >= 4, \
        "two version rows and two permission rows, none of which carries a write clock"
    assert any("no write-clock field" in n for n in body["notes"]), body["notes"]
    row = [r for r in body["vocabulary"] if "access" in r["field"]][0]
    assert "standing" in row["field"] and "evidence" in row["field"], row


def test_the_write_clock_is_part_of_the_vocabulary_the_report_answers(home):
    joined = " ".join(f"{q} {f}" for q, f in X.VOCABULARY).lower()
    assert "persisted_at" in joined, "the trusted write instant has a named field, not a implied one"
    body = X.snapshot(home[1], T2)
    assert any("persisted_at" in f.lower() for _q, f in X.VOCABULARY)
    assert any("persisted_at" in row["field"] for row in body["vocabulary"])


def test_every_surface_loses_rows_whose_only_later_clock_is_the_one_this_system_wrote(home, clock):
    """The write clock is the *only* bound here, on all three surfaces at once.

    Every declared clock on these rows says T1 — the extraction's availability, its recorded instant, the tag's
    and the review's own dates — so a reader at T2 would see all of it if the view consulted declared time alone.
    What keeps them out is ``persisted_at``, stamped at T3 inside each writer. This is the case the review asked to
    reproduce on the snapshot, the report and the engine feed *separately*: the report has to render the same bytes
    it rendered before those rows existed, and the feed has to keep its digest, because a reader who was handed
    either one at T2 cannot be shown a document this system had not written yet.
    """
    st, s, _ = home
    observe(s, "obs-1")
    add_doc(home, "d.txt", STATEMENT, key="surface-doc", now=T1)
    first_cand = of_metric(propose(s, doc="surface-doc", at=T1), "net_profit_or_loss")
    confirm(s, first_cand, at=T1)
    assert len(X.publish(s, at=T2).created) == 1, "one confirmed row is the baseline the later writes may not touch"

    snap_body, snap_digest = X.canonical(X.snapshot(s, T2)), X.snapshot(s, T2)["digest"]
    report_sha = R.render(s, st, T2)["markdown_sha256"]
    feed = X.engine_payload(s, T2)

    clock.at(T3)
    observe(s, "obs-2")
    late_cand = of_metric(propose(s, obs="obs-2", doc="surface-doc", at=T1), "revenue")
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T1,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE)
    F.confirm_by_owner(s, fact_id=late_cand.fact_id, by="owner", at=T1)

    after = X.snapshot(s, T2)
    assert X.canonical(after) == snap_body, "a row written after the instant cannot enter it, whatever it declares"
    assert after["digest"] == snap_digest
    assert R.render(s, st, T2)["markdown_sha256"] == report_sha, "the report a T2 reader was handed still renders alike"
    assert X.engine_payload(s, T2)["digest"] == feed["digest"], "and the feed did not gain a row either"
    assert len(X.claims_at(s, T2).claims) == 1, "only the review already written at T1 backs a T2 claim"
    assert X.claims_at(s, T2).digest == X.engine_payload(s, T2)["digest"], \
        "the labelled feed and the payload are one answer in two encodings, so they carry one identity"

    at_t3 = X.snapshot(s, T3)
    assert len(at_t3["facts"]) == 2 and at_t3["events"], "the same three writes are visible at their own instant"
    assert len(X.publish(s, at=T3).created) == 1, "the late confirmation reaches the feed only at T3"
    assert X.canonical(X.snapshot(s, T2)) == snap_body, "and publishing at T3 still leaves the T2 view untouched"


def test_the_engine_feed_is_bounded_by_the_write_clock_when_every_declared_clock_says_earlier(home, clock):
    """One row, one surface, one bound: a confirmation dated T1 and written at T3 is not a T2 fact.

    Stated apart from the snapshot case because the feed is what a quantitative run consumes, and a run handed a
    claim this system had not yet written would carry the leak into the engine, where nothing downstream can see it.
    """
    st, s, _ = home
    observe(s, "obs-1")
    add_doc(home, "feed.txt", STATEMENT, key="feed-doc", now=T1)
    clock.at(T3)
    cand = of_metric(propose(s, doc="feed-doc", at=T1), "net_profit_or_loss")
    F.confirm_by_owner(s, fact_id=cand.fact_id, by="owner", at=T1)

    assert X.engine_payload(s, T2)["rows"] == [], "the declared date alone would have handed this row out"
    assert X.claims_at(s, T2).claims == ()
    assert X.publish(s, at=T2).created == (), "a publish pass at T2 has nothing to write"
    assert X.snapshot(s, T2)["facts"] == [] and X.snapshot(s, T2)["excluded"] == {}
    assert len(X.publish(s, at=T3).created) == 1
    rows = X.engine_payload(s, T3)["rows"]
    assert len(rows) == 1 and rows[0]["recorded_at"] == T3.isoformat(), rows


def test_the_health_rows_a_view_shows_are_counted_as_rows_with_no_write_clock_column(home, clock):
    """Counting what is bounded means naming the rows the guarantee does not reach, not leaving them out.

    ``SourceHealth`` has no ``persisted_at`` column, so a view cannot vouch for when the judgement was written —
    only for the attempts inside its window, which are bounded by their own clocks. Before any health row is on the
    record the count is zero even though the view may still show sources (a source with no usable attempt is
    reported as UNKNOWN, and UNKNOWN is not a record); after one is recorded, the count says so in words. The
    population is a sum over ``no_column_of``, so this row reads the health entry rather than the total.
    """
    st, s, _ = home
    deliver(home, STATEMENT.encode(), at=T1)
    body = X.snapshot(s, T3)
    assert body["sources"] and body["persistence"]["no_column_of"]["source_health"] == 0, \
        "the source is listed from its attempt, but no health row has been recorded yet"

    H.derive(s, source_id="fixture:egx-beta", as_of=T2, record=True, origin=C.Origin.DEMO)
    shown = X.snapshot(s, T3)
    assert [r["source_id"] for r in shown["sources"] if "health_id" in r] == ["fixture:egx-beta"]
    assert shown["persistence"]["no_column_of"]["source_health"] == 1, shown["persistence"]
    assert shown["persistence"]["no_column"] == sum(shown["persistence"]["no_column_of"].values())
    note = [n for n in shown["notes"] if "newsdoc.health" in n]
    assert len(note) == 1 and note[0].startswith("1 source state(s) of the 1 shown here"), shown["notes"]
    assert "no write-clock column at all" in note[0], note[0]
    assert X.snapshot(s, T1)["persistence"]["no_column_of"]["source_health"] == 0, \
        "a health row whose window starts later is not a row this instant shows"


def test_the_two_claim_types_behind_a_view_are_counted_as_rows_with_no_write_clock_too(home, clock):
    """G3-2: the counts named every row the guarantee reaches and silently skipped two it does not.

    A publication claim is a date the source printed, held in ``PublicationClaim`` with the instant this system
    read it; a feed row is the shared ``contracts.EvidenceClaim``, whose clocks are the ``available_at`` and
    ``recorded_at`` the publisher passed. Neither type has a ``persisted_at`` column, so neither is bounded by a
    clock this system read for itself — and before this test they appeared in *no* population at all, which left
    the snapshot free to imply that the whole view was bounded. They are counted now, named in their own entry of
    ``no_column_of``, and the note says which of the three kinds each count belongs to.
    """
    st, s, _ = home
    clock.at(T3)
    observe(s, "obs-1")
    add_doc(home, "clockless.txt", STATEMENT, key="clockless", now=T1)
    cand = of_metric(propose(s, doc="clockless", at=T1), "net_profit_or_loss")
    confirm(s, cand, at=T2)

    before = X.snapshot(s, T2)
    assert before["persistence"]["no_column_of"] == {"source_health": 0, "publication_claims": 0, "feed_claims": 0}, \
        before["persistence"]
    assert not [n for n in before["notes"] if "publication claim" in n], "nothing is reported that is not on the record"

    claim = CP.parse_publication_claim(s, source_id="fixture:egx-beta", raw_value="2026-03-31", observed_at=T3)
    published = X.publish(s, at=T3)
    assert claim is not None and len(published.created) == 1, published

    body = X.snapshot(s, T3)
    kinds = body["persistence"]["no_column_of"]
    assert kinds["publication_claims"] == 1 and kinds["feed_claims"] == 1, kinds
    assert body["persistence"]["no_column"] == sum(kinds.values()), body["persistence"]
    note = [n for n in body["notes"] if "publication claim(s)" in n]
    assert len(note) == 1 and "1 publication claim(s) and 1 feed claim(s)" in note[0], body["notes"]
    assert "no write-clock column either" in note[0], note[0]
    assert body["facts"], "the feed row and its claim are real rows of this view, not a fixture beside it"


def test_late_arrivals_leave_the_earlier_snapshot_report_and_digest_byte_identical(home):
    """Rebuilding an issued report after the world moved must give the bytes it gave then, digest included.

    A digest that moves is not cosmetic: ``newsdoc.report.save`` names the file by the digest, so a shifted digest
    means the earlier report was silently edited by state that did not exist when it was written.

    What this test bounds is the *declared* clocks — ``available_at``/``recorded_at`` say ``T3``, and the default
    pin leaves the write clock inert. The same three surfaces under a late write with an early declaration are in
    :func:`test_every_surface_loses_rows_whose_only_later_clock_is_the_one_this_system_wrote`.
    """
    st, s, _ = home
    observe(s, "obs-1")
    add_doc(home, "early.txt", STATEMENT, now=T1, key="early-doc")
    confirm(s, of_metric(propose(s, doc="early-doc"), "net_profit_or_loss"), at=T1)
    first = X.snapshot(s, T1)
    assert first["counts"]["documents"] == 1 and first["counts"]["facts"] == 1
    before_body, before_report = X.canonical(first), R.render(s, st, T1)["markdown_sha256"]

    add_doc(home, "late-doc.txt", STATEMENT, now=T3, published_at=T1, key="late-doc")
    observe(s, "obs-2")
    F.propose(s, observation_id="obs-2", text=STATEMENT, available_at=T1, recorded_at=T3, doc_key="late-doc")
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T3,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE)

    again = X.snapshot(s, T1)
    assert X.canonical(again) == before_body, "a later arrival must not rewrite an earlier instant, not one character"
    assert again["digest"] == first["digest"]
    assert R.render(s, st, T1)["markdown_sha256"] == before_report
    assert X.snapshot(s, T3)["digest"] != first["digest"], "the same arrivals are visible at their own instant"


def test_the_engine_feed_keeps_the_same_line_the_snapshot_keeps(home):
    """The claim feed and the snapshot are two views of one rule: a reader at T1 sees what was on the record at T1.

    The rows here declare ``recorded_at=T3``, so at the default (inert) write-clock pin this is the *declared* clock
    doing the bounding; :func:`test_the_engine_feed_is_bounded_by_the_write_clock_when_every_declared_clock_says_earlier`
    moves the pin and covers the other clock.
    """
    st, s, _ = home
    observe(s, "obs-1")
    cand = of_metric(F.propose(s, observation_id="obs-1", text=STATEMENT, available_at=T1, recorded_at=T3, doc_key=None),
                     "net_profit_or_loss")
    confirm(s, cand, at=T3)
    body = X.snapshot(s, T2)
    assert body["facts"] == [] and body["counts"]["excluded"] == 0
    feed_before = X.engine_payload(s, T2)
    run = X.publish(s, at=T3)
    assert len(run.created) == 1, run.reason
    assert X.claims_at(s, T2).claims == (), "the feed a reader at T2 may use stays empty"
    assert X.claims_at(s, T2).withheld == 0, "nothing was gated here: the row was not on the record yet, which is " \
                                             "a different fact and the feed keeps the two apart"
    assert X.engine_payload(s, T2)["digest"] == feed_before["digest"], "publishing later must not move an earlier feed"
    assert X.engine_payload(s, T2)["rows"] == []
    at_t3 = X.engine_payload(s, T3)
    assert len(at_t3["rows"]) == 1 and at_t3["rows"][0]["recorded_at"] == T3.isoformat()
    assert [r["fact_id"] for r in X.snapshot(s, T3)["facts"]] == [cand.fact_id], "both views agree at T3"


def test_the_counts_move_with_the_rows_and_the_digest_covers_every_section(home):
    st, s, _ = home
    observe(s, "obs-1")
    add_doc(home, "c.txt", STATEMENT)
    propose(s, doc="cib-2025-fy")
    before = X.snapshot(s, T2)
    assert before["counts"] == {"facts": 0, "events": 0, "documents": 1, "sources": 0, "excluded": 2}
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T2)
    after = X.snapshot(s, T2)
    assert after["counts"]["facts"] == len(after["facts"]) == 1
    assert after["digest"] != before["digest"]
    described = {k: v for k, v in after.items() if k != "digest"}
    assert C.content_hash(described) == after["digest"], "the digest describes the body it is reported beside"


# ------------------------------------------------------------------ what one stated use may show
def withheld(body):
    """The document keys the access gate refused, with the reason code it gave for each."""
    return {row["doc_key"]: row["reason"] for row in body["access"]["documents"]}


@pytest.mark.parametrize("mark", ["restricted", "holdout"])
def test_a_marked_document_leaves_every_section_of_the_view_and_the_absence_is_counted(home, mark):
    """A mark is not a formatting preference: nothing derived from the page may ride out in the export either.

    The library refuses to index restricted or holdout text (``library.py:582``). A snapshot that printed the
    title, the event excerpt or the extracted number would hand over the same text through another door, so the
    gate covers all three sections — and the counts say how many rows went that way rather than dropping them.
    """
    st, s, _ = home
    add_doc(home, "m.txt", STATEMENT, sensitivity=mark)
    observe(s, "obs-1")
    res = propose(s, obs="obs-1", at=T1, doc="cib-2025-fy")
    for metric in ("revenue", "net_profit_or_loss"):
        confirm(s, of_metric(res, metric), at=T1)
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T1,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE, doc_key="cib-2025-fy")
    body = X.snapshot(s, T2)
    assert body["documents"] == [] and body["facts"] == [] and body["events"] == []
    assert body["counts"] == {"facts": 0, "events": 0, "documents": 0, "sources": 0, "excluded": 0}
    acc = body["access"]
    assert acc["use"] == "search", "the default view is the least-privileged one, and it is named in the body"
    assert acc["withheld"] == {"documents": 1, "facts": 2, "events": 1}, acc
    assert withheld(body) == {"cib-2025-fy": mark.upper()}
    assert mark in acc["documents"][0]["detail"]
    # the same material stays withheld for the other use: a mark is not a per-use setting
    assert X.snapshot(s, T2, use="assistant_context")["facts"] == []


def test_a_row_that_cites_no_library_document_is_ungoverned_rather_than_permitted(home):
    """An extraction with no document behind it has no grant to check, so it cannot be reported as cleared."""
    st, s, _ = home
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="never-filed"), "net_profit_or_loss"), at=T2)
    body = X.snapshot(s, T2)
    assert len(body["facts"]) == 1, "the number stays — the gate is about library access, not about missing keys"
    assert body["access"]["ungoverned"] == {"facts": 1, "events": 0}
    assert body["access"]["withheld"] == {"documents": 0, "facts": 0, "events": 0}
    assert any("no library document" in n for n in body["notes"])


def test_a_document_granted_for_one_use_only_is_absent_from_the_other_view(home):
    st, s, _ = home
    add_doc(home, "a.txt", STATEMENT, uses=["assistant_context"])
    body = X.snapshot(s, T2)
    assert body["documents"] == [] and withheld(body) == {"cib-2025-fy": "USE_NOT_GRANTED"}
    assert "assistant_context" in body["access"]["documents"][0]["detail"]
    assert len(X.snapshot(s, T2, use="assistant_context")["documents"]) == 1


def test_a_document_whose_only_version_arrived_after_the_instant_is_refused_for_the_clock_not_the_mark(home):
    """The gate reads the same two clocks as the row filter, so a late filing is absent for the same reason twice."""
    st, s, _ = home
    add_doc(home, "n.txt", STATEMENT, now=T3)
    observe(s, "obs-1")
    res = propose(s, obs="obs-1", at=T1, doc="cib-2025-fy")
    for metric in ("revenue", "net_profit_or_loss"):
        confirm(s, of_metric(res, metric), at=T1)
    body = X.snapshot(s, T2)
    assert body["documents"] == []
    assert withheld(body) == {"cib-2025-fy": "NO_VERSION_AT_INSTANT"}
    assert body["access"]["withheld"] == {"documents": 0, "facts": 2, "events": 0}, \
        "the version row was already absent on the clock, so it is the two readings citing it the gate refused"
    assert len(X.snapshot(s, T3)["facts"]) == 2


def test_an_owner_withdrawal_hides_the_document_from_every_view_rendered_after_it(home):
    """A withdrawal binds the view served today at *every* cutoff, and the instant it describes for audit.

    The withdrawn text has more than one door out: the title in the document list, the number in the fact table,
    the sentence in the event excerpt. The gate closes the document, so all three go with it, and the counts say
    how many rows left through that door rather than leaving the reader to guess at an empty table.
    """
    st, s, _ = home
    add_doc(home, "w.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T1,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE, doc_key="cib-2025-fy")
    issued = X.snapshot(s, T2)
    assert issued["documents"] and issued["facts"] and issued["events"], "granted, so all three sections are full"
    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner",
                     basis="owner withdrew the grant on request", now=T3)
    body = X.snapshot(s, T3)
    assert body["documents"] == [] and body["facts"] == []
    assert withheld(body) == {"cib-2025-fy": "WITHDRAWN"}
    assert "no use at all" in body["access"]["documents"][0]["detail"]

    served = X.snapshot(s, T2)
    assert served["documents"] == [] and served["facts"] == [] and served["events"] == []
    assert withheld(served) == {"cib-2025-fy": "NOW_WITHDRAWN"}
    assert served["access"]["withheld"] == {"documents": 1, "facts": 1, "events": 1}, served["access"]
    md = R.render(s, st, T2)["markdown"]
    for leak in ("Consolidated Financial Statements", "1,250.5", "3,400"):
        assert leak not in md, f"{leak!r} reached a report served after the withdrawal"
    audit = X.snapshot(s, T2, records_only=AUDIT)
    assert (audit["documents"], audit["facts"], audit["events"]) == (issued["documents"], issued["facts"],
                                                                     issued["events"]), \
        "the rows an earlier serving showed are still reachable for a caller who names the ask, because the " \
        "withdrawal narrows who is served, not what the record holds"
    assert audit["counts"] == issued["counts"] and audit["access"]["axis"] == "records-only reconstruction"
    assert audit["digest"] != issued["digest"], "the body names the axis and the ask that produced it, so a " \
                                                "reconstruction cannot be passed off as the served one"


def test_a_mark_added_after_the_instant_holds_an_older_view_back_when_it_is_served_now(home):
    """A restrictive mark is a standing restriction, not a footnote to the version it landed on.

    The page in force at T2 was normal; the restatement that arrived at T3 is marked ``restricted``. A view served
    today at T2 must not hand on the marked material's title, its numbers or the sentence a tag fired on, while
    the audit reading of the same instant still shows what was issued then. At T3 the refusal comes from the
    instant's own reading, so the reason code differs and says which axis spoke.
    """
    st, s, _ = home
    add_doc(home, "m1.txt", STATEMENT, key="cib-2025-fy")
    observe(s, "obs-1")
    res = propose(s, obs="obs-1", at=T1, doc="cib-2025-fy")
    for metric in ("revenue", "net_profit_or_loss"):
        confirm(s, of_metric(res, metric), at=T1)
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T1,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE, doc_key="cib-2025-fy")
    issued = X.snapshot(s, T2)
    assert len(issued["documents"]) == 1 and len(issued["facts"]) == 2 and len(issued["events"]) == 1

    add_doc(home, "m2.txt", STATEMENT.replace("1,250.5", "1,254.0"), key="cib-2025-fy", now=T3,
            sensitivity="restricted", reason="owner marked the restatement restricted")
    served = X.snapshot(s, T2)
    assert served["documents"] == [] and served["facts"] == [] and served["events"] == []
    assert withheld(served) == {"cib-2025-fy": "NOW_RESTRICTED"}
    assert served["access"]["withheld"] == {"documents": 1, "facts": 2, "events": 1}, served["access"]
    md = R.render(s, st, T2)["markdown"]
    for leak in ("Consolidated Financial Statements", "1,250.5", "3,400"):
        assert leak not in md, f"{leak!r} reached a report served after the mark"
    assert "RESTRICTED" in md, "and the report says what it held back instead of going quiet"

    at_the_mark = X.snapshot(s, T3)
    assert withheld(at_the_mark) == {"cib-2025-fy": "RESTRICTED"}, "at T3 the instant itself refuses: no NOW_* needed"
    assert X.snapshot(s, T2, records_only=AUDIT)["facts"], \
        "the records-only reading of T2 keeps the rows that instant permitted, mark on the later one aside"


def test_an_issued_report_stays_on_disk_unchanged_while_a_later_serving_is_written_beside_it(home):
    """Preserving an artifact and enforcing today's restriction on it are two jobs, and the file names keep both.

    A report is saved under its own digest, so a view that changed because of an access change cannot overwrite
    the file already issued — it lands as a second file. The first file's bytes are the audit record; the second is
    what this system will hand a reader now. Reproducing the first is a read of that file (:func:`replay`), not a
    second serving and not a reconstruction: the withdrawal cannot edit bytes already issued, and no new call can
    put them back into circulation as a fresh report.
    """
    st, s, _ = home
    add_doc(home, "f.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    issued = R.render(s, st, T2)
    issued_digest, issued_sha = issued["digest"], issued["markdown_sha256"]
    first_path = R.save(s, st, T2)
    first_text = first_path.read_text(encoding="utf-8")
    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner", basis="withdrawn", now=T3)

    second_path = R.save(s, st, T2)
    assert second_path != first_path, "the withheld view is a different artifact, not an edit of the old one"
    assert first_path.read_text(encoding="utf-8") == first_text, "the issued bytes are untouched"
    assert "Consolidated Financial Statements" in first_text and "1,250.5" in first_text
    second_text = second_path.read_text(encoding="utf-8")
    assert "Consolidated Financial Statements" not in second_text and "1,250.5" not in second_text
    assert "NOW_WITHDRAWN" in second_text and "served" in second_text
    audit_text = R.to_markdown(X.snapshot(s, T2, records_only=AUDIT), mode=st.mode)
    assert "records-only reconstruction" in audit_text, "the reconstruction says what it is, so it cannot be " \
                                                        "mistaken for a report to hand on"
    replay = R.replay(st, issued_digest)
    assert replay["markdown"] == first_text and replay["markdown_sha256"] == issued_sha, \
        "the issued bytes come back exactly, from the file"
    assert replay["axis"] == "served", "and it carries the axis of the pass that issued it, not a new one"
    with pytest.raises(ValueError, match="render"):
        R.render(s, st, T2, records_only=AUDIT)


def test_a_later_grant_cannot_rewrite_an_earlier_snapshot_or_report(home):
    """Direction of time applies to permission records too, on both axes, when the instant already refused.

    A grant given at T3 for a use the T2 instant did not have does not open that view on either reading, so a new
    revision can never retroactively broaden access and the issued bytes and digest stay reproducible. The
    document is withheld for the *instant's* reason, not a standing one: an access change can only ever take rows
    away from a served view, never move the reason a historical reading already had.
    """
    st, s, _ = home
    add_doc(home, "g.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    first = {ask: X.snapshot(s, T2, use="assistant_context", records_only=ask) for ask in (None, AUDIT)}
    assert first[None]["documents"] == [] and withheld(first[None]) == {"cib-2025-fy": "USE_NOT_GRANTED"}
    assert first[AUDIT]["access"]["axis"] == "records-only reconstruction", (
        "the reconstruction names itself; the rows under it are the same because nothing was withheld by the "
        "record as it stands")
    before_report = R.render(s, st, T2, use="assistant_context")["markdown_sha256"]

    L.set_permission(s, "cib-2025-fy", uses=["search", "assistant_context"], granted_by="Owner",
                     basis="owner widened the grant", now=T3)
    for ask in (None, AUDIT):
        again = X.snapshot(s, T2, use="assistant_context", records_only=ask)
        assert again == first[ask] and again["digest"] == first[ask]["digest"], \
            "a T3 grant must not open a T2 view, on either reading"
        assert X.claims_at(s, T2, use="assistant_context", records_only=ask).claims == ()
    assert R.render(s, st, T2, use="assistant_context")["markdown_sha256"] == before_report
    assert len(X.snapshot(s, T3, use="assistant_context")["documents"]) == 1, "the widening reaches its own instant"

    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner", basis="withdrawn again", now=T4)
    for ask in (None, AUDIT):
        served = X.snapshot(s, T2, use="assistant_context", records_only=ask)
        assert withheld(served) == {"cib-2025-fy": "USE_NOT_GRANTED"}, \
            "the instant's own refusal still speaks first: a withdrawal after it cannot re-reason a refused view"
        assert served == first[ask], "and the bytes each reading produced are unchanged, because nothing was " \
                                     "being handed on under either axis"


# ------------------------------------------------------------------ the gate on the engine-facing feed
def test_publish_refuses_a_fact_whose_document_the_use_does_not_allow(home):
    st, s, _ = home
    add_doc(home, "p.txt", STATEMENT, sensitivity="restricted")
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T2)
    res = X.publish(s, at=T2)
    assert res.created == () and res.replayed == () and len(res.refused) == 1
    assert "cib-2025-fy" in res.refused[0][1] and "RESTRICTED" in res.refused[0][1]
    assert claims(s) == [], "a VERIFIED claim the fundamental role reads is exactly the door this must close"
    assert "refused" in res.reason


def test_an_owner_withdrawal_hides_the_feed_from_later_readers_without_editing_the_record(home):
    """Append-only means the claim stays; what changes is who may be handed it, and that is the gate's job.

    A run asking for the feed *now*, at an older cutoff, is refused: the withdrawal is on the record and the
    numbers came off a page the owner took back. The same question asked as a records-only reconstruction still
    returns the row, and the claim itself is untouched in both readings. Re-running the publish pass afterwards,
    at either instant, writes nothing — the withdrawal is not a reason the rows can be re-issued.
    """
    st, s, _ = home
    add_doc(home, "h.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T2)
    assert len(X.publish(s, at=T2).created) == 1
    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner", basis="withdrawn after publication", now=T3)

    assert len(claims(s)) == 1, "nothing is deleted and no claim is edited"
    served = X.engine_payload(s, T2)
    assert served["rows"] == [] and served["withheld_claims"] == 1 and served["axis"] == "served", \
        "a gated feed must not read like a small one"
    assert served["governed_by"] == "evidence at the instant + standing record"
    assert X.claims_at(s, T2).claims == (), "a run served today does not act on material the owner withdrew"
    audit = X.engine_payload(s, T2, records_only=AUDIT)
    assert audit["axis"] == "records-only reconstruction" and audit["requested_by"] == "Owner's audit"
    assert len(audit["rows"]) == 1 and audit["withheld_claims"] == 0, "the row an earlier serving handed is audited"
    assert audit["digest"] != served["digest"], "identical-looking feeds on different axes are different answers"
    assert len(X.claims_at(s, T2, records_only=AUDIT).claims) == 1
    assert X.engine_payload(s, T3)["rows"] == [] and X.claims_at(s, T3).claims == ()
    after = X.publish(s, at=T3)
    assert after.created == () and len(after.refused) == 1
    assert "claims_at" in after.refused[0][1], "the pass says the earlier claim stays and who can no longer read it"
    assert len(claims(s)) == 1, "and it says that without touching the record"


def test_the_report_carries_no_word_from_a_withheld_document_and_says_what_it_withdrew(home):
    st, s, _ = home
    add_doc(home, "r.txt", STATEMENT, sensitivity="restricted")
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T1,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE, doc_key="cib-2025-fy")
    out = R.render(s, st, T2)
    md = out["markdown"]
    for leak in ("Consolidated Financial Statements", "1,250.5", "3,400"):
        assert leak not in md, f"{leak!r} reached the report through a section the gate missed"
    assert "search" in md and "RESTRICTED" in md, "the report states the use it was gated for and what it held back"
    assert out["digest"] == out["snapshot"]["digest"]
    assert R.render(s, st, T2)["markdown_sha256"] == out["markdown_sha256"], "a gate must not be a coin flip"


def test_the_live_library_path_still_widens_an_earlier_scope_with_a_later_grant(home):
    """Characterisation, not endorsement: the governed path reads one axis, the export reads two.

    ``library.eligible`` filters both clocks but takes ``ps[-1]`` and ``latest.sensitivity`` from whatever the
    store holds *now* (``library.py:579``, ``:586``), so a grant written after the cutoff changes what a
    historical scope sees. For a *restriction* that is the behavior this export now copies — see the standing
    axis above — and the governed path has no way to ask the other question at all, because a live scope that
    silently reopened an earlier instant would answer a different question from the one asked. The export keeps
    both readings, names which one produced a body, and requires an ask to take the second; making the library's
    own live path do the same is the governed change held for owner approval (see the task record).
    """
    st, s, tmp = home
    add_doc(home, "l.txt", STATEMENT, uses=["assistant_context"])
    scope = L.Scope(as_of=T2, use="search")
    kept, why = L.eligible(s, st, scope)
    assert kept == [] and dict(why) == {"NO_PERMISSION": 1}
    L.set_permission(s, "cib-2025-fy", uses=["search"], granted_by="Owner", basis="granted after the cutoff",
                     now=T3)
    after = L.eligible(s, st, scope)
    assert [v.doc_key for v in after[0]] == ["cib-2025-fy"], \
        "the live path answers a T2 question with a T3 grant — the widening an issued view cannot allow"
    assert X.snapshot(s, T2)["documents"] == [], "the export keeps the cutoff it was given, on both axes"
    assert X.snapshot(s, T2, records_only=AUDIT)["documents"] == []


def test_a_citation_cut_to_length_still_carries_the_document_the_gate_reads(home):
    """The reader-side gate has only the citation text to go on, so its access token must survive the length cap.

    A truncated span that lost ``doc:`` would read as *no document* and be handed to the engine — the gate would
    fail open on long row labels, which is exactly where a table extraction gets long. The withdrawal below is
    what proves the token is still there: the row disappears from the feed at T3.
    """
    st, s, _ = home
    add_doc(home, "t.txt", STATEMENT)
    observe(s, "obs-1")
    cand = F.propose(s, observation_id="obs-1", text="", available_at=T1, recorded_at=T1, doc_key="cib-2025-fy",
                     cells=(F.TableCell(row_label="Net profit " + " long tail" * 60, column_label="FY 2025",
                                        raw="1,250.5", page=3),)).candidates[0]
    confirm(s, cand, at=T1)
    assert len(X.publish(s, at=T1).created) == 1
    claim = claims(s)[0]
    assert len(claim.evidence_span) == X.SPAN_MAX, "this citation really is at the cap"
    assert len(X.claims_at(s, T2).claims) == 1
    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner", basis="withdrawn", now=T3)
    assert X.claims_at(s, T3).claims == (), "a cut-off citation must not read as 'no document behind this number'"
    assert X.claims_at(s, T2).claims == (), "and the withdrawal reaches a feed served now for the older instant too"
    assert X.claims_at(s, T2).withheld == 1, "the feed says one row was gated rather than that none existed"
    assert len(X.claims_at(s, T2, records_only=AUDIT).claims) == 1, "while the row itself stays on the record"


# ------------------------------------------------------------------ the digest must see every section
def test_no_section_of_the_snapshot_is_invisible_to_its_digest(home):
    """A digest computed over part of the view would replay a silently-dropped section as an unchanged snapshot.

    Two things have to hold, and only the first is a state question: each step adds state that belongs to one
    counted section, so no step may leave the digest where it was; and every key in the body must contribute to
    the digest, which no amount of state change can prove for the constants (``vocabulary``, ``policy``,
    ``rule_version``, ``notes``) — so those are proved by dropping each key and watching the hash move.
    """
    st, s, _ = home
    empty = X.snapshot(s, T3)
    assert empty["counts"] == {"facts": 0, "events": 0, "documents": 0, "sources": 0, "excluded": 0}
    steps = []
    add_doc(home, "d.txt", STATEMENT, now=T1)
    steps.append(("documents", X.snapshot(s, T3)))
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T2)
    steps.append(("facts", X.snapshot(s, T3)))
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T2, recorded_at=T2,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE)
    steps.append(("events", X.snapshot(s, T3)))
    CP.capture(s, st, source_id="egx.missing", url="https://egx.invalid/listing", body=b"<html>Not Found</html>",
               granted_by="synthetic test harness", requested_at=T1, run_id="run-1", status=404,
               responded_at=T1 + timedelta(seconds=2), headers={"content-type": "text/html"})
    H.derive(s, source_id="egx.missing", as_of=T3)
    steps.append(("sources", X.snapshot(s, T3)))

    previous = empty
    for name, body in steps:
        assert body["digest"] != previous["digest"], f"state added to {name} left the digest unchanged"
        moved = [k for k in body["counts"] if body["counts"][k] != previous["counts"][k]]
        assert name in moved, f"the step named for {name} moved {moved} instead"
        assert C.content_hash({k: v for k, v in body.items() if k != "digest"}) == body["digest"]
        previous = body
    assert {k: v for k, v in previous["counts"].items() if v} == \
           {"facts": 1, "events": 1, "documents": 1, "sources": 1, "excluded": 1}
    for k, v in previous["counts"].items():
        assert v != empty["counts"][k], f"{k} never entered a view this digest described"

    # The half the state cannot reach: a key the builder left out of the hash would be silently replaceable, so
    # every key of the body — including the constants above — has to change the digest when it is dropped.
    full = previous
    for key in full:
        if key == "digest":
            continue
        assert C.content_hash({k: v for k, v in full.items() if k not in ("digest", key)}) != full["digest"], \
            f"{key} could change and the digest would not know"
    assert set(full) == {"export_version", "as_of", "vocabulary", "policy", "rule_version", "facts", "events",
                         "documents", "sources", "excluded", "access", "notes", "counts", "persistence", "digest"}, \
        "a new snapshot section is a new digest obligation, so adding one must be said here as well"


# ------------------------------------------------------------------ the engine-facing feed
def test_publish_writes_nothing_for_a_candidate_no_review_adopted(store):
    observe(store, "obs-1")
    propose(store)
    res = X.publish(store, at=T2)
    assert res.created == () and res.replayed == ()
    assert claims(store) == []
    assert "0 claim(s) written" in res.reason


def test_a_published_claim_keeps_the_two_clocks_of_the_evidence_it_states(store):
    observe(store, "obs-1")
    net = of_metric(propose(store, doc="cib-2025-fy"), "net_profit_or_loss")
    review = confirm(store, net, at=T2)
    X.publish(store, at=T2)
    claim = claims(store)[0]
    assert claim.claim_type == X.CLAIM_TYPE and claim.verification is C.Verification.VERIFIED
    assert claim.metric == "net_profit_or_loss" and claim.value == Decimal("1250.5")
    assert claim.period == "2025-FY" and claim.unit == "EGP millions" and claim.currency == "EGP"
    assert claim.available_at == net.available_at, "availability comes from the extraction, not from this call"
    assert claim.recorded_at == review.at, "the decision's own instant, so an early reader cannot see it"
    assert claim.claim_id.startswith("nfc_") and claim.supersedes is None
    assert f"fact:{net.fact_id} " in claim.evidence_span and f"review:{review.review_id}" in claim.evidence_span
    assert f"anchor:{net.anchor}" in claim.evidence_span and "as_printed:'1,250.5'" in claim.evidence_span


def test_claims_at_refuses_a_confirmation_the_reader_could_not_have_had(store):
    observe(store, "obs-1")
    net = of_metric(propose(store), "net_profit_or_loss")
    confirm(store, net, at=T3)
    X.publish(store, at=T3)
    assert X.claims_at(store, T2).claims == (), "recorded_at T3 is not available knowledge at T2"
    assert len(X.claims_at(store, T3).claims) == 1
    rebuilt = X.claims_at(store, T2, ignore_recorded=True)
    assert len(rebuilt.claims) == 1, "an explicit history rebuild is allowed, and only through the named parameter"
    assert rebuilt.digest != X.claims_at(store, T2).digest, \
        "the relaxed clock changes which rows a reader is told about, so it cannot share the gated feed's identity"


def test_publishing_twice_creates_nothing_and_says_it_replayed(store):
    observe(store, "obs-1")
    confirm(store, of_metric(propose(store), "net_profit_or_loss"), at=T2)
    first = X.publish(store, at=T2)
    again = X.publish(store, at=T2)
    assert len(first.created) == 1 and again.created == ()
    assert len(again.replayed) == 1
    assert len(claims(store)) == 1, "a restart writes no duplicate rows"


def test_an_interrupted_publish_restarts_from_the_state_not_from_a_cursor(store):
    """The first pass ran while only one fact had been adopted; the second must finish the job, not repeat it."""
    observe(store, "obs-1")
    res = propose(store)
    rev, net = of_metric(res, "revenue"), of_metric(res, "net_profit_or_loss")
    confirm(store, rev, at=T2)
    first = X.publish(store, at=T2)
    assert len(first.created) == 1 and len(claims(store)) == 1
    confirm(store, net, at=T2)
    second = X.publish(store, at=T2)
    assert len(second.created) == 1 and len(second.replayed) == 1, "the earlier claim is recognised, not rewritten"
    assert len(claims(store)) == 2
    third = X.publish(store, at=T2)
    assert third.created == () and len(third.replayed) == 2 and len(claims(store)) == 2


def test_a_correction_supersedes_the_earlier_claim_instead_of_editing_it(store):
    observe(store, "obs-1")
    net = of_metric(propose(store), "net_profit_or_loss")
    confirm(store, net, at=T2)
    X.publish(store, at=T2)
    old = claims(store)[0]
    confirm(store, net, at=T3, value="1,300")
    X.publish(store, at=T3)
    new = [c for c in claims(store) if c.claim_id != old.claim_id][0]
    assert new.supersedes == old.claim_id and new.value == Decimal("1300")
    kept = [c for c in claims(store) if c.claim_id == old.claim_id][0]
    assert kept.value == Decimal("1250.5"), "the claim the engine used at T2 still reads what it read then"
    assert [c.value for c in X.claims_at(store, T2).claims] == [Decimal("1250.5")]


def test_a_fact_with_no_observation_row_is_refused_not_published(store):
    net = of_metric(propose(store), "net_profit_or_loss")
    confirm(store, net, at=T2)
    res = X.publish(store, at=T2)
    assert res.created == () and res.replayed == () and len(res.refused) == 1
    assert any("never held" in why for _id, why in res.refused)
    assert claims(store) == []
    assert "refused" in res.reason


def test_a_confirmed_fact_for_an_unlinked_issuer_is_exported_unattributed_not_guessed(store):
    observe(store, "obs-1")
    confirm(store, of_metric(propose(store), "revenue"), at=T2)
    X.publish(store, at=T2)
    claim = claims(store)[0]
    assert claim.security_id is None
    assert X.claims_at(store, T2, security_ids={"EGX0001"}).claims == ()
    assert len(X.claims_at(store, T2, security_ids={None}).claims) == 1, \
        "absence is a value the reader can ask about"
    assert "unattributed" in X.snapshot(store, T2)["notes"][0]


def test_the_engine_payload_is_plain_json_and_each_row_traces_to_one_review(store):
    observe(store, "obs-1")
    net = of_metric(propose(store), "net_profit_or_loss")
    review = confirm(store, net, at=T2)
    X.publish(store, at=T2)
    payload = X.engine_payload(store, T2)
    assert payload["digest"] == X.claims_at(store, T2).digest, \
        "the payload and the labelled feed are one answer in two encodings: one identity, not two claims about it"
    assert payload["digest"] != C.content_hash({"v": X.EXPORT_VERSION, "rows": payload["rows"]}), (
        "the feed's identity is more than its rows — use, cutoff, axis and ask are inside it, so a feed cannot be "
        "re-labelled as another axis by hashing the numbers alone")
    row = payload["rows"][0]
    assert row["value"] == "1250.5" and row["verification"] == "VERIFIED"
    assert f"review:{review.review_id}" in row["citation"]
    assert X.engine_payload(store, T2)["digest"] == payload["digest"], "a rebuild of the same instant is stable"


def test_facts_csv_renders_the_same_rows_as_the_snapshot_and_nothing_else(store):
    observe(store, "obs-1")
    confirm(store, of_metric(propose(store), "net_profit_or_loss"), at=T2)
    body = X.snapshot(store, T2)
    parsed = list(csv.reader(io.StringIO(X.facts_csv(body))))
    assert parsed[0][0] == "fact_id" and len(parsed) == len(body["facts"]) + 1
    assert parsed[1][parsed[0].index("value")] == "1250.5"
    assert parsed[1][parsed[0].index("confirmation_method")] == "OWNER_TYPED"


def test_the_export_writes_into_the_existing_store_and_adds_no_second_one(store):
    """No new table, no new identifier scheme: the feed is EvidenceClaim rows in the docs table."""
    tables = {r[0] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "docs" in tables
    observe(store, "obs-1")
    confirm(store, of_metric(propose(store), "net_profit_or_loss"), at=T2)
    X.publish(store, at=T2)
    after = {r[0] for r in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert after == tables
    kinds = {r[0] for r in store.conn.execute("SELECT DISTINCT kind FROM docs")}
    assert "EvidenceClaim" in kinds and "FinancialFact" not in kinds
    ids = [c.claim_id for c in claims(store)]
    assert all(i.startswith("nfc_") for i in ids) and len(ids) == len(set(ids))


def test_nothing_in_the_export_reaches_a_quantitative_function(store):
    """The contract is data, not a call: this module never imports the engine's mathematics."""
    src = Path(__file__).resolve()
    text = (src.parents[2] / "src" / "egxlab" / "newsdoc" / "export.py").read_text(encoding="utf-8")
    for forbidden in ("import egxlab.quant", "from egxlab.quant", "from egxlab.features", "from egxlab.forecast",
                      "from egxlab.portfolio", "from egxlab.execution"):
        assert forbidden not in text


# ------------------------------------------------------------------ issuing, reconstructing, reproducing (G4-1, G4-3)
def test_an_issued_report_is_reproduced_from_its_file_and_a_reconstruction_is_not_that(home):
    """Three operations that used to be one flag, separated until each can be told from the others.

    ``save`` issues, ``replay`` reads back what was issued, and an :class:`AuditRequest` reads the instant's own
    grants. The middle one consults nothing but the file — not the store, not today's access record — which is the
    only reason it can honestly say *these* bytes went out then. A reconstruction that happens to carry the same
    rows is a different artifact with a different digest, and asking to replay it is the question this answers with
    "we never issued that".
    """
    st, s, _ = home
    add_doc(home, "r.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    issued = R.render(s, st, T2)
    path = R.save(s, st, T2)

    back = R.replay(st, issued["digest"])
    assert back["markdown"] == issued["markdown"] and back["digest"] == issued["digest"]
    assert back["snapshot"] == issued["snapshot"] and back["path"] == path
    assert back["identity"] == {"as_of": T2.isoformat(), "use": "search", "security_id": None, "source_ids": None}
    assert back["axis"] == "served" and "reproduced exactly" in back["reason"]
    assert R.replay(st, issued["digest"][:12])["digest"] == issued["digest"], \
        "the short form a filename carries names the same artifact"

    recon = X.snapshot(s, T2, records_only=AUDIT)
    assert (recon["documents"], recon["facts"]) == (issued["snapshot"]["documents"], issued["snapshot"]["facts"]), \
        "with nothing taken back, the two readings really do carry the same rows"
    assert recon["digest"] != issued["digest"], "and are still different artifacts, because identity is not rows"
    with pytest.raises(R.ReportReplayError, match="never issued"):
        R.replay(st, recon["digest"])

    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner", basis="withdrawn", now=T3)
    again = R.replay(st, issued["digest"])
    assert again["markdown"] == issued["markdown"], "a withdrawal since cannot edit bytes already issued"
    assert R.render(s, st, T2)["markdown"] != issued["markdown"], "while a fresh serving of the same instant does " \
                                                                  "change — which is why it is not a reproduction"
    path.write_text("tampered", encoding="utf-8")
    with pytest.raises(R.ReportReplayError, match="the file changed"):
        R.replay(st, issued["digest"])


def test_replay_refuses_every_way_an_artifact_cannot_be_attributed_to_one_issuance(home):
    """A missing envelope, a truncated handle or a digest nobody issued is answered with a refusal, never a substitute.

    The tempting failure is to compute *something* when the file cannot be checked: a re-render would be a new
    serving wearing the old artifact's name, and a digest with no file behind it is a claim about an issuance that
    never happened.
    """
    st, s, _ = home
    add_doc(home, "e.txt", STATEMENT)
    issued = R.render(s, st, T2)
    path = R.save(s, st, T2)
    envelope = path.with_suffix(".json")
    assert envelope.exists()

    with pytest.raises(R.ReportReplayError, match="not a report identity"):
        R.replay(st, issued["digest"][:11])
    with pytest.raises(R.ReportReplayError, match="not a report identity"):
        R.replay(st, "not-hex-at-all-0000000000")
    with pytest.raises(R.ReportReplayError, match="never issued"):
        R.replay(st, C.content_hash({"nothing": "issued"}))

    envelope.unlink()
    with pytest.raises(R.ReportReplayError, match="no .*beside it"):
        R.replay(st, issued["digest"])


def test_an_edited_stored_body_is_refused_even_when_the_markdown_still_renders(home):
    """The body is checked by hash, not by whether the prose happens to print the field that changed.

    ``persistence`` — how many rows are bounded by a write clock this system read — is in the body and not in the
    rendered page, so editing it leaves the markdown byte-identical and a re-render check passes it. That is the
    whole reason the envelope's digest is re-computed over the stored body: an artifact whose accounting was quietly
    rewritten must not come back labelled "reproduced exactly".
    """
    st, s, _ = home
    add_doc(home, "p.txt", STATEMENT)
    issued = R.render(s, st, T2)
    path = R.save(s, st, T2)
    envelope_path = path.with_suffix(".json")
    envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
    assert R.replay(st, issued["digest"])["digest"] == issued["digest"], "before the edit, replay works"

    tampered = dict(envelope["snapshot"], persistence={"bounded": 0, "unbounded": 999, "no_column": 0})
    markdown = path.read_text(encoding="utf-8")
    assert R.to_markdown(tampered, mode=st.mode) == markdown, \
        "this field is not printed, so only the digest over the body can see the edit"
    envelope_path.write_text(json.dumps(dict(envelope, snapshot=tampered), ensure_ascii=False), encoding="utf-8")

    with pytest.raises(R.ReportReplayError, match="edited after issue"):
        R.replay(st, issued["digest"])


def test_a_rewritten_markdown_is_refused_by_its_own_hash(home):
    """The other direction of the same promise: text on disk that does not hash to what was recorded."""
    st, s, _ = home
    add_doc(home, "q.txt", STATEMENT)
    issued = R.render(s, st, T2)
    path = R.save(s, st, T2)
    path.write_text(path.read_text(encoding="utf-8") + "\nEverything was withheld.\n", encoding="utf-8")

    with pytest.raises(R.ReportReplayError, match="the file changed"):
        R.replay(st, issued["digest"])


def test_a_reconstruction_may_show_rows_that_were_never_issued_and_says_so(home):
    """G4-3's other half: the reconstruction is not bound to what got handed out, so it must not claim to be.

    A document the record holds and the instant granted has rows in a reconstruction even if no report and no
    publish pass ever ran for it. That is what makes it useful for checking the grants and what makes it dangerous
    as an artifact, so the body itself carries the sentence that separates the two.
    """
    st, s, _ = home
    add_doc(home, "n.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    assert list(s.query(C.EvidenceClaim)) == [], "no publish pass ran, so nothing was issued to the engine"

    recon = X.snapshot(s, T2, records_only=AUDIT)
    assert len(recon["documents"]) == 1 and len(recon["facts"]) == 1
    assert recon["access"]["axis"] == "records-only reconstruction"
    assert any("not a reproduction of an issued artifact" in n for n in recon["notes"]), recon["notes"]
    assert any("cannot be saved as a report or published as a claim" in n for n in recon["notes"])
    md = R.to_markdown(recon, mode=st.mode)
    for leak in ("not a serving", "records-only reconstruction", "Owner's audit"):
        assert leak in md, leak
    with pytest.raises(R.ReportReplayError, match="never issued"):
        R.replay(st, recon["digest"])


# ------------------------------------------------------------------ no bypass reaches an issuance (G4-2, G4-5)
def test_no_call_takes_a_bypass_flag_any_more(home):
    """The removed keyword is a contract, not a convention: the old call shape must not keep working quietly.

    ``**kwargs`` plumbing would let ``enforce_current=False`` through as an ignored option, which is worse than a
    TypeError because every caller would keep its old behaviour and no test would notice. So the keyword is
    rejected where it used to live, the signatures state what is left, and the source is read for the word itself —
    a note to whoever adds it back that removing the bypass was the finding.
    """
    st, s, _ = home
    add_doc(home, "b.txt", STATEMENT)
    for fn, args in ((X.snapshot, (s, T2)), (X.claims_at, (s, T2)), (X.engine_payload, (s, T2))):
        with pytest.raises(TypeError, match="enforce_current"):
            fn(*args, enforce_current=False)
    for fn, args in ((R.render, (s, st, T2)), (R.save, (s, st, T2))):
        with pytest.raises(TypeError, match="enforce_current"):
            fn(*args, enforce_current=False)
        with pytest.raises(ValueError, match="replay"):
            fn(*args, records_only=AUDIT)

    assert sorted(inspect.signature(X.publish).parameters) == ["at", "security_id", "store", "use"], \
        "publish writes into the present, so the standing record is always consulted and no axis is selectable"
    here = Path(__file__).resolve().parents[2] / "src" / "egxlab" / "newsdoc"
    for name in ("export.py", "report.py"):
        assert "enforce_current" not in (here / name).read_text(encoding="utf-8"), name


def test_an_ask_is_a_thing_with_two_answers_not_a_boolean(home):
    """A records-only reading is authorised by what it can say, and a blank is not an answer.

    Both fields have to be filled in, because the point of the ask is that the body can name who requested it and
    what it checks; an empty string would let a caller take the un-narrowed reading for no reason at all, which is
    the bypass this replaces in a different coat.
    """
    st, s, _ = home
    for blank in ("", "   ", "\n"):
        with pytest.raises(ValueError, match="is a serving"):
            X.AuditRequest(requested_by=blank, purpose="check the grant in force")
        with pytest.raises(ValueError, match="is a serving"):
            X.AuditRequest(requested_by="Owner's audit", purpose=blank)
    with pytest.raises(ValueError, match="is a serving"):
        X.snapshot(s, T2, records_only=X.AuditRequest(requested_by="Owner's audit", purpose=""))
    ask = X.AuditRequest(requested_by="Owner's audit", purpose="check the grant in force")
    body = X.snapshot(s, T2, records_only=ask)
    assert body["access"]["requested_by"] == "Owner's audit" and body["access"]["purpose"] == "check the grant in force"


def test_publishing_at_an_old_instant_after_a_withdrawal_writes_no_verified_claim(home):
    """G4-5: the default publish path has no way to reach the un-narrowed reading, at any cutoff.

    Two documents, one withdrawn and one left granted, in the same pass — so the refusal is the gate speaking and
    not an unrelated failure to find the row. Without the control a mutant that simply skipped the standing axis
    in ``publish`` would look like a pass that wrote nothing for both.
    """
    st, s, _ = home
    add_doc(home, "w1.txt", STATEMENT, key="withdrawn-doc")
    add_doc(home, "w2.txt", STATEMENT, key="granted-doc")
    # Two observations, one per document: one candidate per (observation, metric, period), so a second extraction of
    # the same figure from the same observation would collide rather than stand for the other page.
    for oid, key in (("obs-1", "withdrawn-doc"), ("obs-2", "granted-doc")):
        observe(s, oid)
        confirm(s, of_metric(propose(s, obs=oid, at=T1, doc=key), "net_profit_or_loss"), at=T1)
    L.set_permission(s, "withdrawn-doc", uses=[], granted_by="Owner", basis="withdrawn", now=T3)

    run = X.publish(s, at=T2)
    assert len(run.created) == 1 and set(run.created) == {c.claim_id for c in claims(s)}, \
        "the granted document still publishes at the old instant, and it is the only row written"
    assert X.snapshot(s, T2)["documents"], "and the granted key is readable"
    assert len(run.refused) == 1 and "withdrawn-doc" in run.refused[0][1]
    assert "NOW_WITHDRAWN" in run.refused[0][1], "the refusal names the standing record, not the instant"
    second = X.publish(s, at=T2)
    assert second.created == () and len(second.replayed) == 1 and len(second.refused) == 1, \
        "a second pass recognises the granted row it already wrote and still refuses the withdrawn one"
    assert len(claims(s)) == 1, "and no retry of an old instant widens the feed"
    with pytest.raises(TypeError, match="enforce_current"):
        X.publish(s, at=T2, enforce_current=False)


# ------------------------------------------------------------------ the feed says which reading it is (G4-4)
def test_the_feed_identity_covers_the_axis_and_the_ask_as_well_as_the_rows(home):
    """Same rows, same instant, same use, different readings — and no way to pass one off as the other.

    A digest over the rows alone lets a records-only feed be presented as a served one whenever the gate happens
    not to bite, which is the common case. So the axis, the use, the cutoff and the ask are inside the identity,
    and the two surfaces that hand these rows out — the labelled feed and the engine payload — compute it once.

    Deleting the ``axis`` key from that hash is not testable here and is not a defect: an axis is decided by whether
    an ask is present, and both of its fields are already in the hash, so the rows-only control in
    ``test_the_engine_payload_is_plain_json_and_each_row_traces_to_one_review`` is the assertion that carries the
    weight.
    """
    st, s, _ = home
    add_doc(home, "i.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    assert len(X.publish(s, at=T2).created) == 1

    served = X.claims_at(s, T2)
    recon = X.claims_at(s, T2, records_only=AUDIT)
    other = X.claims_at(s, T2, records_only=X.AuditRequest(requested_by="Compliance", purpose="check the mark"))
    assert served.claims == recon.claims, "nothing was taken back, so the rows really are identical"
    assert served.axis == "served" and recon.axis == "records-only reconstruction"
    assert served.requested_by is None and recon.requested_by == "Owner's audit"
    assert served.digest != recon.digest, "identical rows on different axes are different answers"
    assert recon.digest != other.digest, "and different asks are different readings even on the same axis"
    assert served.withheld == recon.withheld == 0
    for ask, feed in ((None, served), (AUDIT, recon)):
        payload = X.engine_payload(s, T2, records_only=ask)
        assert payload["digest"] == feed.digest, "one identity for one feed, computed in one place"
        assert payload["rows"] == [X._feed_row(c) for c in feed.claims]
        assert payload["axis"] == feed.axis and payload["governed_by"] == (
            "evidence at the instant + standing record" if ask is None else "evidence at the instant only")


def test_a_normal_later_version_does_not_make_a_marked_version_readable(home):
    """G4-6, the half this package owns: a mark travels with the version that carries it, not with the key.

    The key-level gate asks about the version in force at the instant and the one standing now, and both are the
    normal restatement — so on its own it would list the marked version's title as a row of an allowed key, an
    absence nobody counted. Only the *title in the list* is closed here. Fact and event rows cite the document key
    and never a version id, so the body says plainly that it cannot claim every number under the key came from an
    unmarked version; who may read the text of a marked revision at all is the library's question, and the governed
    answer is the held Gate 5 candidate.
    """
    st, s, _ = home
    marked_text = "RESTRICTED WORKING NOTE\nNet profit 1,250.5 million EGP\n"
    add_doc(home, "v1.txt", marked_text, key="cib-2025-fy", now=T1, sensitivity="restricted",
            reason="owner marked this revision restricted")
    add_doc(home, "v2.txt", STATEMENT, key="cib-2025-fy", now=T1 + timedelta(hours=1),
            reason="owner restated the page as a normal revision")

    rows = X.document_rows(s, T2)
    assert [r["version"] for r in rows] == [1, 2], "both versions are on the record at the instant, un-gated"
    body = X.snapshot(s, T2)
    assert [d["version"] for d in body["documents"]] == [2], "the marked row leaves the list the use may read"
    assert body["access"]["withheld"]["documents"] == 1
    assert body["access"]["marked_versions"] == [
        {"doc_key": "cib-2025-fy", "version": 1, "version_id": rows[0]["version_id"], "mark": "restricted"}]
    assert withheld(body) == {}, "the key itself is not refused: this is a version-level hold, not a withdrawal"
    assert body["access"]["by_standing_record"] == 0

    md = R.render(s, st, T2)["markdown"]
    assert "RESTRICTED WORKING NOTE" not in md, "the title is the leak, and the title is gone"
    assert "Consolidated Financial Statements" in md
    assert "marked `restricted`" in md, "the report names the version it held back instead of going quiet"
    assert "never a version id" in md, "and states the limit of what the hold covers"


def test_the_labeled_feed_refuses_to_be_mistaken_for_a_list(home):
    """A feed-shaped return that quietly supported ``len()`` or ``== []`` would make a gated feed look a small one.

    The rows moved onto ``.claims`` and the type stopped being a tuple on purpose: a consumer that compares it to
    ``[]`` gets ``False`` rather than an empty-looking answer, and one that calls ``len()`` gets a TypeError rather
    than the number of fields on the label. Both mistakes used to be silent.
    """
    st, s, _ = home
    feed = X.claims_at(s, T2)
    assert feed.claims == () and feed.withheld == 0
    assert feed != [] and feed != (), "a feed never compares equal to a list, so an empty check cannot pass quietly"
    with pytest.raises(TypeError, match="no len"):
        len(feed)
    with pytest.raises(TypeError):
        list(feed)
    assert [c.claim_id for c in feed.claims] == []

