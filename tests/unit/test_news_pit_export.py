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


def add_doc(home, name, text, *, key="cib-2025-fy", now=T1, published_at=None, reason=None):
    st, s, tmp = home
    p = Path(tmp) / name
    p.write_bytes(text.encode("utf-8"))
    return L.add_document(s, st, p, doc_key=key, source="fictional test source", granted_by="Owner",
                          basis="synthetic test material", now=now, published_at=published_at,
                          title=text.splitlines()[0], reason=reason)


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
                         "documents", "sources", "excluded", "notes", "counts", "digest"}, \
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
