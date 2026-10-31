"""Acceptance 1 - the join filter refuses what the resolver would accept (R-35).

`resolve()` is deliberately generous: ISIN, then ticker, then name, then a fuzzy suggestion that can
auto-resolve. That is right for a search box and wrong for a saved record, where a join becomes a
`security_id` on the row. `verified_join` is the filter that keeps them apart: only a 12-character
alphanumeric key, only an exact ISIN match, joins.
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from egxlab import contracts as C
from egxlab.identity import master as M
from egxlab.identity.master import ResolutionStatus as RS
from egxlab.research import question as Q

CAIRO = ZoneInfo("Africa/Cairo")
LENS = date(2024, 6, 1)


def ver(sid, ticker, en=None, ar=None, vf=date(2024, 1, 1), vt=None, isin=None, status=C.ListingStatus.LISTED):
    return C.SecurityVersion(security_id=sid, valid_from=vf, valid_to=vt, ticker=ticker, name_en=en, name_ar=ar,
                             isin=isin, status=status, origin=C.Origin.FIXTURE)


def one_security(store):
    M.add_version(store, ver("S1", "FXA", "Fixture Alpha Bank", "بنك ألفا التجريبي", isin="ZZDEMO000001"))
    return store


# ------------------------------------------------------------------ (a) a name or ticker is not a key
def test_a_ticker_or_name_never_reaches_the_resolver(store, monkeypatch):
    one_security(store)
    M.add_version(store, ver("S2", "CEM12345678", "Suez Cement"))

    def never(*a, **k):
        raise AssertionError("the resolver was entered for a name or ticker")

    monkeypatch.setattr(M, "resolve", never)
    for text in ("FXA", "fxa", "Fixture Alpha Bank", "بنك ألفا التجريبي", "CEM12345678",
                 "", None, "   ", "ZZDEMO00001"):         # 11 characters, blank, missing
        assert Q.verified_join(store, text, LENS) == (None, "NOT_A_KEY"), text


def test_a_shape_passing_unknown_isin_does_reach_the_fuzzy_branch(store, monkeypatch):
    """The filter, not the resolver, is what stands between an unknown 12-character key and a fuzzy join."""
    one_security(store)

    def boom(query, choices, **kw):
        raise AssertionError(f"reached fuzzy with {query!r}")

    monkeypatch.setattr(M.process, "extract", boom)
    with pytest.raises(AssertionError):
        Q.verified_join(store, "US4592003012", LENS)     # a real-shaped ISIN for a security not in this home


# ------------------------------------------------------------------- (b) even a RESOLVED gets refused
def test_a_fuzzy_auto_resolve_is_refused_by_the_filter(store, monkeypatch):
    """`resolve()` will auto-resolve a ≥ 99 fuzzy match with a clear margin; `verified_join` must not join it."""
    one_security(store)
    monkeypatch.setattr(M.process, "extract",
                        lambda q, choices, **kw: [(text, 100.0, i) for i, text in choices.items()])
    r = M.resolve(store, "ZZDEMO00OOOI", LENS)            # 12 alphanumeric, three letters where the digits are
    assert r.status is RS.RESOLVED and r.security_id == "S1"
    assert [c.match for c in r.candidates] == ["fuzzy"], "the fixture must exercise the fuzzy branch"
    assert Q.verified_join(store, "ZZDEMO00OOOI", LENS) == (None, "NOT_A_KEY")


def test_a_real_fuzzy_auto_resolve_of_a_long_name_is_refused(store):
    """Same refusal with no stub: a 100-character name with one typo does auto-resolve `resolve()`."""
    long_name = "Company " + "x" * 92                      # ratio 2*99/200 = 99.0 - exactly the auto threshold
    M.add_version(store, ver("S9", "LONGCO", long_name, isin="ZZDEMO000009"))
    typo = "Company " + "x" * 45 + "y" + "x" * 46
    r = M.resolve(store, typo, LENS)
    assert r.status is RS.RESOLVED and r.security_id == "S9" and r.candidates[0].match == "fuzzy"
    assert Q.verified_join(store, typo, LENS) == (None, "NOT_A_KEY")


def test_the_closest_near_miss_that_passes_the_shape_gate_still_suggests_only(store):
    """A 12/12 comparison scores at most 91.7 with one character different, so a gated input can never
    auto-resolve by name; the suggestion is refused by both the threshold and the `match == "isin"` filter."""
    one_security(store)
    M.add_version(store, ver("S3", "EGX123456789", "abcdefghij12", isin="ZZDEMO000003"))
    r = M.resolve(store, "abcdefghij13", LENS)             # differs from the alias by one character
    assert r.status is RS.NOT_FOUND and r.candidates and r.candidates[0].score < 99.0
    assert Q.verified_join(store, "abcdefghij13", LENS) == (None, "NOT_A_KEY")


# ------------------------------------------------------------------------------ (c) and (d) the two shapes
def test_two_securities_sharing_one_isin_join_nothing(store):
    """`verdict()` de-duplicates by `security_id`, so this is the only way an ISIN can be ambiguous."""
    shared = "ZZSHARED0001"
    assert len(shared) == 12 and shared.isalnum(), "a 13-character key would be refused by the shape gate, not by the filter"
    M.add_version(store, ver("S1", "AAA", "First Shared", isin=shared))
    M.add_version(store, ver("S2", "BBB", "Second Shared", isin=shared))
    assert M.resolve(store, shared, LENS).status is RS.AMBIGUOUS
    assert Q.verified_join(store, shared, LENS) == (None, "AMBIGUOUS")


def test_two_date_versions_of_one_security_are_a_history_not_a_collision(store):
    shared = "ZZSHARED0002"
    M.add_version(store, ver("S1", "AAA", "Old Name Co", isin=shared, vt=date(2024, 7, 1)))
    M.add_version(store, ver("S1", "AAA", "New Name Co", isin=shared, vf=date(2024, 7, 1)))
    vs = M.versions_for(store, "S1")
    assert [(v.name_en, v.valid_from) for v in vs] == [("Old Name Co", date(2024, 1, 1)), ("New Name Co", date(2024, 7, 1))]
    assert Q.verified_join(store, shared, date(2024, 8, 1)) == ("S1", "JOINED")
    assert Q.verified_join(store, shared, LENS) == ("S1", "JOINED")


# ------------------------------------------------------------------------------- (e) and (f) exact answers
def test_arabic_indic_digits_pass_the_shape_gate_and_are_refused_by_the_filter(store):
    text = "١٢٣٤٥٦٧٨٩٠١٢"
    assert len(text) == 12 and text.isalnum(), "the gate accepts these characters; the filter must refuse them"
    one_security(store)
    assert M.resolve(store, text, LENS).status is RS.NOT_FOUND
    assert Q.verified_join(store, text, LENS) == (None, "NOT_A_KEY")


def test_the_join_is_pinned_to_the_lens_the_question_was_asked_under(store):
    M.add_version(store, ver("S4", "NEWCO", "Later Listing Co", isin="ZZDEMO000004", vf=date(2024, 7, 1)))
    assert Q.verified_join(store, "ZZDEMO000004", date(2024, 8, 1)) == ("S4", "JOINED")
    assert Q.verified_join(store, "ZZDEMO000004", LENS) == (None, "NOT_A_KEY")


def test_a_suspended_or_delisted_security_still_joins_on_its_isin(store):
    """`resolve()` says nothing about status and `verified_join` adds nothing: the listing state stays where it is
    modelled, and a join is not an investment statement about it."""
    M.add_version(store, ver("S5", "PAUSED", "Suspended Co", isin="ZZDEMO000005", status=C.ListingStatus.SUSPENDED))
    assert Q.verified_join(store, "ZZDEMO000005", LENS) == ("S5", "JOINED")


def test_a_single_exact_isin_joins(store):
    one_security(store)
    assert Q.verified_join(store, "ZZDEMO000001", LENS) == ("S1", "JOINED")
    assert Q.verified_join(store, "zzdemo000001", LENS) == ("S1", "JOINED")
    assert Q.verified_join(store, "  ZZDEMO000001  ", LENS) == ("S1", "JOINED")


def test_the_join_vocabulary_is_closed(store):
    assert Q.JOIN_STATUSES == ("JOINED", "AMBIGUOUS", "NOT_A_KEY")
    seen = {Q.verified_join(store, text, LENS)[1]
            for text in ("ZZDEMO000001", "FXA", "Fixture Alpha Bank", "UNKNOWN12345", "١٢٣٤٥٦٧٨٩٠١٢", "")}
    assert seen <= set(Q.JOIN_STATUSES)
    assert "RESOLVED" not in seen and "NOT_CHECKED" not in seen, "the pointer vocabulary must not leak in here"


# ------------------------------------------------------------------------------------------------ pointers
def test_a_report_pointer_resolves_and_a_missing_one_does_not(store):
    from egxlab.pipeline import DailyReport
    row = DailyReport(report_id="rpt_deadbeef", run_id="run_1", as_of_session=LENS,
                      issued_at=datetime(2024, 6, 2, 15, 0, tzinfo=CAIRO), mode="demo", origin=C.Origin.DEMO,
                      body={"securities": []}, numeric_hash="0" * 64)
    store.put(row, id_field="report_id")
    assert Q.check_ref(store, C.Ref(ref_kind="report", ref_id="rpt_deadbeef")) == "RESOLVED"
    assert Q.check_ref(store, C.Ref(ref_kind="report", ref_id="rpt_missing")) == "NOT_FOUND"


def test_a_security_pointer_resolves_against_the_identity_history(store):
    one_security(store)
    assert Q.check_ref(store, C.Ref(ref_kind="security", ref_id="S1")) == "RESOLVED"
    assert Q.check_ref(store, C.Ref(ref_kind="security", ref_id="S9")) == "NOT_FOUND"


def test_a_library_pointer_resolves_on_version_id(store):
    from egxlab import library as L
    now = datetime(2024, 6, 1, 12, 0, tzinfo=CAIRO)
    v = L.LibraryVersion(version_id="libv_deadbeef", doc_key="doc_key_1", version=1, title="EGX listing rules",
                         file_name="rules.pdf", original_sha256="a" * 64, extension="pdf", media_type="application/pdf",
                         source="exchange website", available_at=now, recorded_at=now, text_sha256="b" * 64,
                         passages=3, extractor="test", origin=C.Origin.FIXTURE)
    store.put(v, id_field="version_id")
    assert Q.check_ref(store, C.Ref(ref_kind="library", ref_id="libv_deadbeef")) == "RESOLVED"
    assert Q.check_ref(store, C.Ref(ref_kind="library", ref_id="doc_key_1")) == "NOT_FOUND"


def test_a_memory_pointer_resolves_across_the_research_address_space(store):
    from egxlab.research import campaign as CP
    p = CP.ProposalRecord(proposal_id="prop_deadbeef", campaign_id="cmp_1", iteration=1, packet_id="pkt_1",
                          memory_versions=[], proposer="test", model_call_ids=[], raw=None, status="ACCEPTED",
                          created_at=datetime(2024, 6, 1, 12, 0, tzinfo=CAIRO), origin=C.Origin.DEMO)
    store.put(p, id_field="proposal_id")
    assert Q.check_ref(store, C.Ref(ref_kind="memory", ref_id="prop_deadbeef")) == "RESOLVED"
    assert Q.check_ref(store, C.Ref(ref_kind="memory", ref_id="nope")) == "NOT_FOUND"


def test_a_quant_pointer_without_a_quant_home_is_not_checked(store):
    """The second database being absent is not evidence that the pointer is wrong."""
    r = C.Ref(ref_kind="quant", ref_id="mlr_" + "0" * 20)
    assert Q.check_ref(store, r) == "NOT_CHECKED"
    assert Q.check_ref(store, r, quant_home=_EmptyHome()) == "NOT_FOUND"
    assert Q.check_ref(store, r, quant_home=_HomeWith("mlr_" + "0" * 20)) == "RESOLVED"


class _EmptyHome:
    def get(self, rid):
        return None


class _HomeWith:
    def __init__(self, rid):
        self.rid = rid

    def get(self, rid):
        return object() if rid == self.rid else None


def test_the_pointer_vocabulary_is_closed():
    assert Q.POINTER_STATUSES == ("RESOLVED", "NOT_FOUND", "NOT_CHECKED")
    assert not (set(Q.POINTER_STATUSES) & set(Q.JOIN_STATUSES)), "two vocabularies, never one badge"


def test_check_ref_refuses_a_kind_it_cannot_reach(store):
    """Every `Ref` literal has a checker today, so this branch is only reachable from a kind added later without
    one. It fails loudly rather than reporting `NOT_FOUND` for a pointer the code never looked at."""
    one_security(store)

    class _LaterKind:
        ref_kind = "finding"
        ref_id = "fnd_1"
        ref_digest = ""

    with pytest.raises(ValueError):
        Q.check_ref(store, _LaterKind())
