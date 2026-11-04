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

CAIRO = timezone(timedelta(hours=2))
START = date(2020, 1, 1)
T1 = datetime(2026, 11, 3, 9, 0, tzinfo=CAIRO)
T2 = T1 + timedelta(hours=4)
T3 = T1 + timedelta(days=2)
ON_DATE = date(2026, 11, 3)

STATEMENT = """Consolidated Financial Statements
For the full year 2025
Revenue 3,400 million EGP
Net profit 1,250.5 million EGP
"""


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
def deliver(home, body, *, key="cib-2025-fy", at=T1, persisted_at=None, uses=("search",), granted_by="Owner",
            source_id="fixture:egx-beta", url="https://example.invalid/bulletin/1", **kw):
    """One delivery through the real capture path, with the caller's clocks and, when given, the write clock.

    ``persisted_at`` is the trusted instant: what a worker would take from ``utcnow()`` when the row actually
    landed. ``recorded_at`` and ``available_at`` are the clocks the *delivery* declares, and a late-arriving
    retry declares an old one — which is exactly the leak the review reproduced.
    """
    st, s, _ = home
    return CP.capture(s, st, source_id=source_id, url=url, body=body, requested_at=at, responded_at=at,
                      status=200, run_id="run-1", granted_by=granted_by, retention_basis="synthetic test material",
                      source_identity="Test Issuer IR", doc_key=key, headers={"content-type": "text/plain"},
                      promote_uses=uses, persisted_at=persisted_at, **kw)


def test_a_late_retry_of_an_old_delivery_is_absent_from_the_instant_it_claims(home):
    """A document is usable here from the later of its delivery clock and the moment this system actually wrote it."""
    st, s, _ = home
    res = deliver(home, STATEMENT.encode(), at=T1, persisted_at=T3)
    assert res.version.available_at == res.version.recorded_at == T3, "the write clock bounds the library row"
    assert X.snapshot(s, T2)["documents"] == [], "the retry had not happened yet at T2, whatever its page says"
    late = X.snapshot(s, T3)["documents"]
    assert [d["doc_key"] for d in late] == ["cib-2025-fy"]
    assert "No document version was available at this instant" in R.render(s, st, T2)["markdown"]


def test_a_review_written_late_with_an_earlier_declared_date_reaches_no_earlier_view(home):
    """The engine-facing feed is the same guarantee: a confirmation this system had not yet made is not a fact."""
    st, s, _ = home
    observe(s, "obs-1")
    cand = of_metric(F.propose(s, observation_id="obs-1", text=STATEMENT, available_at=T1, recorded_at=T1,
                               doc_key=None), "net_profit_or_loss")
    F.confirm_by_owner(s, fact_id=cand.fact_id, by="owner", at=T1, persisted_at=T3)
    early = X.snapshot(s, T2)
    assert early["facts"] == [] and early["excluded"] == {"candidate": 2}, early["excluded"]
    assert X.publish(s, at=T2).created == (), "a publish pass at T2 cannot see a T3 write"
    assert X.claims_at(s, T2) == [] and X.engine_payload(s, T2)["rows"] == []
    at_t3 = X.snapshot(s, T3)
    assert [r["fact_id"] for r in at_t3["facts"]] == [cand.fact_id]
    assert at_t3["excluded"] == {"candidate": 1}, "the other reading is still an open candidate at T3"
    assert len(X.publish(s, at=T3).created) == 1
    assert X.claims_at(s, T2) == [], "the claim written later still keeps its write clock, not its declared one"


def test_a_candidate_written_late_is_absent_from_an_earlier_instant_even_with_the_page_already_there(home):
    """Both halves of the review's case: the extraction *and* the document it cites arrived late."""
    st, s, _ = home
    observe(s, "obs-1")
    add_doc(home, "early.txt", STATEMENT, now=T1, key="early-doc")
    F.propose(s, observation_id="obs-1", text=STATEMENT, available_at=T1, recorded_at=T1, doc_key="early-doc",
              persisted_at=T3)
    assert X.snapshot(s, T2)["facts"] == [] and X.snapshot(s, T2)["counts"]["excluded"] == 0
    assert X.snapshot(s, T2)["excluded"] == {}, "not even the open count may reach back"
    assert X.snapshot(s, T3)["counts"]["excluded"] == 2


def test_a_tag_written_late_with_an_earlier_available_at_is_absent_from_an_earlier_view(home):
    st, s, _ = home
    observe(s, "obs-1")
    E.tag_document(s, observation_id="obs-1", text=STATEMENT, on_date=ON_DATE, available_at=T1, recorded_at=T1,
                   issuer_text="Fictional Bank", origin=C.Origin.FIXTURE, persisted_at=T3)
    assert X.snapshot(s, T2)["events"] == [] and X.snapshot(s, T2)["counts"]["events"] == 0
    assert X.snapshot(s, T3)["events"], "the same tag is readable at its own write instant"


def test_a_grant_written_late_does_not_move_an_earlier_view_or_the_feed_under_it(home):
    """The gate is read as it stood at the instant, so a permission row written later cannot widen or narrow history."""
    st, s, _ = home
    deliver(home, STATEMENT.encode(), at=T1, uses=("search", "assistant_context"))
    observe(s, "obs-1")
    cand = of_metric(propose(s, obs="obs-1", at=T1, doc="cib-2025-fy"), "net_profit_or_loss")
    confirm(s, cand, at=T1)
    deliver(home, STATEMENT.replace("1,250.5", "1,254.0").encode(), at=T2, revision_reason="restated",
            uses=("search",), persisted_at=T3)
    assert len(X.publish(s, at=T2, use="search").created) == 1, "the feed under the older instant has a row to hide"
    for use in ("search", "assistant_context"):
        body = X.snapshot(s, T2, use=use)
        assert [d["doc_key"] for d in body["documents"]] == ["cib-2025-fy"], use
        assert len(body["facts"]) == 1, f"{use}: {body['access']}"
        assert len(X.claims_at(s, T2, use=use)) == 1, use
    later = X.snapshot(s, T3, use="assistant_context")
    assert later["facts"] == [] and later["access"]["withheld"]["facts"] == 1, "the narrowing does reach T3"
    assert X.claims_at(s, T3, use="assistant_context") == []


def test_a_source_health_view_ignores_an_attempt_this_system_had_not_recorded_yet(home):
    """The window a health judgement covers is a claim about the source; the write clock is a fact about us."""
    st, s, _ = home
    deliver(home, STATEMENT.encode(), at=T1, persisted_at=T3)
    early = H.derive(s, source_id="fixture:egx-beta", as_of=T2, record=False, origin=C.Origin.DEMO)
    assert early.state is SourceState.UNKNOWN and early.attempts == 0, early.reason
    assert X.snapshot(s, T2)["sources"] == [], "an attempt not yet written is not even a source to report"
    late = H.derive(s, source_id="fixture:egx-beta", as_of=T3, record=False)
    assert late.attempts == 1 and late.state is SourceState.HEALTHY, late.reason
    assert [r["source_id"] for r in X.snapshot(s, T3)["sources"]] == ["fixture:egx-beta"]


def test_a_row_with_no_write_clock_is_counted_as_unbounded_rather_than_assumed_safe(home):
    """The guarantee binds a row that carries the clock; a row that does not is bounded only by what it declares.

    Silence here would be the leak wearing a different coat: a report that said "nothing later than this instant
    appears" over rows written with no write clock would be claiming a property the record cannot support.
    """
    st, s, _ = home
    observe(s, "obs-1")
    add_doc(home, "no-clock.txt", STATEMENT, now=T1, key="no-clock")
    propose(s, obs="obs-1", at=T1, doc="no-clock")
    body = X.snapshot(s, T2)
    assert body["persistence"]["unbounded"] > 0 and body["persistence"]["bounded"] == 0, body["persistence"]
    assert any("no write clock" in note for note in body["notes"]), body["notes"]

    deliver(home, STATEMENT.encode(), key="clocked", at=T1, persisted_at=T3)
    assert X.snapshot(s, T2)["counts"]["documents"] == 1, "the clocked document is still absent at T2"
    bounded = X.snapshot(s, T3)
    assert bounded["persistence"]["bounded"] >= 1, bounded["persistence"]


def test_the_write_clock_is_part_of_the_vocabulary_the_report_answers(home):
    joined = " ".join(f"{q} {f}" for q, f in X.VOCABULARY).lower()
    assert "persisted_at" in joined, "the trusted write instant has a named field, not a implied one"
    body = X.snapshot(home[1], T2)
    assert any("persisted_at" in f.lower() for _q, f in X.VOCABULARY)
    assert any("persisted_at" in row["field"] for row in body["vocabulary"])


def test_late_arrivals_leave_the_earlier_snapshot_report_and_digest_byte_identical(home):
    """Rebuilding an issued report after the world moved must give the bytes it gave then, digest included.

    A digest that moves is not cosmetic: ``newsdoc.report.save`` names the file by the digest, so a shifted digest
    means the earlier report was silently edited by state that did not exist when it was written.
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
    """The claim feed and the snapshot are two views of one rule: a reader at T1 sees what was on the record at T1."""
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
    assert X.claims_at(s, T2) == [], "the feed a reader at T2 may use stays empty"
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
    st, s, _ = home
    add_doc(home, "w.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner",
                     basis="owner withdrew the grant on request", now=T3)
    body = X.snapshot(s, T3)
    assert body["documents"] == [] and body["facts"] == []
    assert withheld(body) == {"cib-2025-fy": "WITHDRAWN"}
    assert "no use at all" in body["access"]["documents"][0]["detail"]


def test_a_later_grant_or_withdrawal_cannot_rewrite_an_earlier_snapshot_or_report(home):
    """Direction of time applies to permission records too: they arrive, and an arrival is after the cutoff or not.

    This is what makes the previous two tests honest rather than a leak: a grant given at T3 does not open the T2
    view (so a new revision can never retroactively broaden access), and a withdrawal at T3 does not reach back and
    edit a view the system already issued. Both halves keep the digest and the rendered bytes.
    """
    st, s, _ = home
    add_doc(home, "g.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T1)
    first = X.snapshot(s, T2, use="assistant_context")
    assert first["documents"] == [] and withheld(first) == {"cib-2025-fy": "USE_NOT_GRANTED"}
    before_report = R.render(s, st, T2, use="assistant_context")["markdown_sha256"]

    L.set_permission(s, "cib-2025-fy", uses=["search", "assistant_context"], granted_by="Owner",
                     basis="owner widened the grant", now=T3)
    again = X.snapshot(s, T2, use="assistant_context")
    assert again == first and again["digest"] == first["digest"], "a T3 grant must not open a T2 view"
    assert R.render(s, st, T2, use="assistant_context")["markdown_sha256"] == before_report
    widened = X.snapshot(s, T3, use="assistant_context")
    assert len(widened["documents"]) == 1 and widened["access"]["withheld"] == {"documents": 0, "facts": 0,
                                                                               "events": 0}

    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner", basis="withdrawn again", now=T3 + timedelta(days=1))
    assert X.snapshot(s, T2, use="assistant_context") == again, \
        "and a later withdrawal leaves the earlier instant it was never part of"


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
    """Append-only means the claim stays; what changes is which readers may use it, and that is the gate's job."""
    st, s, _ = home
    add_doc(home, "h.txt", STATEMENT)
    observe(s, "obs-1")
    confirm(s, of_metric(propose(s, doc="cib-2025-fy"), "net_profit_or_loss"), at=T2)
    assert len(X.publish(s, at=T2).created) == 1
    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner", basis="withdrawn after publication", now=T3)

    assert len(claims(s)) == 1, "nothing is deleted and no claim is edited"
    before_withdrawal = X.engine_payload(s, T2)
    assert len(X.claims_at(s, T2)) == 1, "the reader at T2 still reads what the system told them then"
    assert X.claims_at(s, T3) == [], "the same reader at T3 may not act on material the owner withdrew"
    assert X.engine_payload(s, T3)["rows"] == []
    assert X.engine_payload(s, T2) == before_withdrawal, "the withdrawal changes T3's feed, not T2's"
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


def test_the_live_library_path_still_reads_the_newest_grant_at_a_historical_cutoff(home):
    """Characterisation, not endorsement: this is the governed-code gap the export does not inherit.

    ``library.eligible`` filters both clocks but takes ``ps[-1]`` and ``latest.sensitivity`` from whatever the
    store holds *now* (``library.py:579``, ``:586``), so a grant or a mark written after the cutoff changes what
    a historical scope sees. That is deliberate for a withdrawal (a page taken back should not come back for an
    old date) and it is *not* the rule an issued snapshot can follow, because the snapshot's whole claim is that
    rebuilding an earlier instant gives the bytes it gave then. The two readings cannot both hold in one call, so
    the export gates on its own view and the library change is isolated for owner approval — see the task record.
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
        "the live path now answers a T2 question with a T3 grant — the divergence to be decided, not hidden"
    assert X.snapshot(s, T2)["documents"] == [], "the export keeps the cutoff it was given"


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
    assert len(X.claims_at(s, T2)) == 1
    L.set_permission(s, "cib-2025-fy", uses=[], granted_by="Owner", basis="withdrawn", now=T3)
    assert X.claims_at(s, T3) == [], "a cut-off citation must not read as 'no document behind this number'"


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
    assert X.claims_at(store, T2) == [], "recorded_at T3 is not available knowledge at T2"
    assert len(X.claims_at(store, T3)) == 1
    rebuilt = X.claims_at(store, T2, ignore_recorded=True)
    assert len(rebuilt) == 1, "an explicit history rebuild is allowed, and only through the named parameter"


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
    assert [c.value for c in X.claims_at(store, T2)] == [Decimal("1250.5")]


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
    assert X.claims_at(store, T2, security_ids={"EGX0001"}) == []
    assert len(X.claims_at(store, T2, security_ids={None})) == 1, "absence is a value the reader can ask about"
    assert "unattributed" in X.snapshot(store, T2)["notes"][0]


def test_the_engine_payload_is_plain_json_and_each_row_traces_to_one_review(store):
    observe(store, "obs-1")
    net = of_metric(propose(store), "net_profit_or_loss")
    review = confirm(store, net, at=T2)
    X.publish(store, at=T2)
    payload = X.engine_payload(store, T2)
    assert C.content_hash({"v": X.EXPORT_VERSION, "rows": payload["rows"]}) == payload["digest"], \
        "the feed's digest is described by the rows it carries, not by whatever the builder had in hand"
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
