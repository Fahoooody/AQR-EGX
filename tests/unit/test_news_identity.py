"""Linking captured documents to the existing security master, with uncertainty kept as a state.

The master at ``src/egxlab/identity/master.py`` is the only identity scheme in this project; this layer
must not add a second one, must not pick a security when the master says there are two, and must not let
a name that became true later resolve at an earlier date. Every test below is about one of those three.

Synthetic names only, written into a temporary home. No network, no real issuer data, no production store.
"""
from __future__ import annotations

from datetime import date

import pytest

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.identity import master as M
from egxlab.newsdoc import identity as I
from egxlab.newsdoc.records import LinkStatus

START = date(2020, 1, 1)


@pytest.fixture
def home(tmp_path):
    st = load_settings(None, home=tmp_path)
    s = Store.open(st.db_path)
    yield st, s
    s.close()


@pytest.fixture
def master(home):
    """Two securities, one of which shares its English name with the other, and one that renames later."""
    _, s = home
    M.add_version(s, C.SecurityVersion(security_id="EGX0001", valid_from=START, ticker="CIB",
                                       name_en="Commercial International Bank Egypt",
                                       name_ar="التجارى الدولى مصر", isin="EG01C0112005",
                                       issuer_id="ISS-CIB", origin=C.Origin.FIXTURE))
    M.add_version(s, C.SecurityVersion(security_id="EGX0002", valid_from=START, ticker="EWB",
                                       name_en="United Company", isin="EG01E0112000",
                                       origin=C.Origin.FIXTURE))
    M.add_version(s, C.SecurityVersion(security_id="EGX0003", valid_from=START, ticker="EWBQ",
                                       name_en="United Company", isin="EG01Q0112009",
                                       origin=C.Origin.FIXTURE))
    M.add_version(s, C.SecurityVersion(security_id="EGX0004", valid_from=START, valid_to=date(2026, 5, 1),
                                       ticker="HRHO", name_en="Hermes Holdings", origin=C.Origin.FIXTURE))
    M.add_version(s, C.SecurityVersion(security_id="EGX0004", valid_from=date(2026, 5, 1), ticker="EFGH",
                                       name_en="EFG Hermes Holding", origin=C.Origin.FIXTURE))
    M.add_version(s, C.SecurityVersion(security_id="EGX0005", valid_from=date(2026, 6, 1), ticker="NEWC",
                                       name_en="Elsewedy New Co", origin=C.Origin.FIXTURE))
    return s


def link(store, text, on_date=date(2026, 3, 1), **kw):
    return I.link(store, text, on_date, **kw)


# ------------------------------------------------------------------ exact matches
def test_an_exact_ticker_matches_and_carries_the_issuer_id(master):
    out = link(master, "CIB")
    assert out.status is LinkStatus.MATCHED
    assert out.security_id == "EGX0001"
    assert out.issuer_id == "ISS-CIB"
    assert out.master_status is M.ResolutionStatus.RESOLVED
    assert "EGX0001" in out.reason and "2026-03-01" in out.reason


def test_an_exact_isin_matches(master):
    out = link(master, "EG01C0112005")
    assert out.status is LinkStatus.MATCHED and out.security_id == "EGX0001"
    assert any(c.match == "isin" for c in out.candidates)


def test_arabic_name_variants_fold_onto_the_same_security(master):
    """Hamza, alef-maqsura and ta-marbouta spellings are the same name to the master, so they are the
    same name here too — the linking layer must not be stricter than the master it delegates to."""
    for variant in ("التجارى الدولى مصر", "التجاري الدولي مصر", "  التجاري   الدولي  مصر  "):
        out = link(master, variant)
        assert out.status is LinkStatus.MATCHED, variant
        assert out.security_id == "EGX0001", variant


def test_case_and_punctuation_do_not_change_the_answer(master):
    assert link(master, "cib").security_id == link(master, "CIB").security_id
    assert link(master, "Commercial International Bank Egypt").security_id == "EGX0001"


# ------------------------------------------------------------------ the states that are not guesses
def test_two_securities_sharing_a_name_is_ambiguous_and_names_both(master):
    out = link(master, "United Company")
    assert out.status is LinkStatus.AMBIGUOUS
    assert out.security_id is None, "an ambiguous name must never be resolved to one security"
    assert out.issuer_id is None
    assert {c.security_id for c in out.candidates} == {"EGX0002", "EGX0003"}
    assert "AMBIGUOUS" in out.reason or "2" in out.reason


def test_an_unknown_issuer_is_unmatched_even_when_a_suggestion_exists(master):
    out = link(master, "Elsewedy Electrkc")
    assert out.status is LinkStatus.UNMATCHED
    assert out.security_id is None
    if out.candidates:
        assert all(c.match == "fuzzy" for c in out.candidates)
        assert "suggestions" in out.reason and "not decisions" in out.reason


def test_an_empty_issuer_is_unmatched_and_explains_itself(master):
    for blank in ("", "   ", None):
        out = link(master, blank)                       # type: ignore[arg-type]
        assert out.status is LinkStatus.UNMATCHED and out.security_id is None
        assert "no issuer text" in out.reason


# ------------------------------------------------------------------ the master's dates, not today's
def test_a_security_that_joined_later_is_unmatched_before_it_joined(master):
    assert link(master, "NEWC", on_date=date(2026, 5, 31)).status is LinkStatus.UNMATCHED
    assert link(master, "NEWC", on_date=date(2026, 6, 1)).security_id == "EGX0005"


def test_a_rename_keeps_the_old_ticker_resolvable_on_the_old_date_only(master):
    """Yesterday's news must keep linking to what was true yesterday; today's listing must not rewrite it
    and a stale ticker must not be matched to the new name by a fuzzy guess."""
    before = link(master, "HRHO", on_date=date(2026, 4, 30))
    assert before.status is LinkStatus.MATCHED and before.security_id == "EGX0004"
    after = link(master, "HRHO", on_date=date(2026, 6, 1))
    assert after.status is LinkStatus.UNMATCHED, "the retired ticker is not a security today"
    assert after.security_id is None
    assert all(on.security_id == "EGX0004" for on in after.candidates)


def test_the_new_ticker_is_not_true_before_the_rename_effective_date(master):
    assert link(master, "EFGH", on_date=date(2026, 4, 30)).status is LinkStatus.UNMATCHED
    assert link(master, "EFGH", on_date=date(2026, 5, 1)).security_id == "EGX0004"


# ------------------------------------------------------------------ quarantine and writes
def test_an_unresolved_link_is_quarantined_with_its_suggestions_when_a_payload_is_given(master):
    payload = {"_observation_id": "obs-1", "_rules": ["ev.dividend.v2"]}
    out = link(master, "United Company", record_kind="DocumentEvent", payload=payload, observation_id="obs-1")
    assert out.quarantine_id
    rows = master.quarantined()
    assert len(rows) == 1
    assert rows[0]["record_kind"] == "DocumentEvent" and rows[0]["observation_id"] == "obs-1"
    assert "AMBIGUOUS" in rows[0]["reason"]
    import json
    body = json.loads(rows[0]["payload"])
    assert body["_observation_id"] == "obs-1"
    assert {c["security_id"] for c in body["_suggestions"]} == {"EGX0002", "EGX0003"}


def test_a_resolved_link_writes_nothing_at_all(master):
    payload = {"_observation_id": "obs-1"}
    out = link(master, "CIB", record_kind="DocumentEvent", payload=payload)
    assert out.quarantine_id is None
    assert master.quarantined() == []
    assert master.conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0] == 0


def test_linking_without_a_payload_is_a_pure_read(master):
    out = link(master, "Nobody At All Ltd")
    assert out.status is LinkStatus.UNMATCHED and out.quarantine_id is None
    assert master.quarantined() == []


def test_issuer_text_is_bound_as_a_value_never_read_as_sql(master):
    hostile = "'); DROP TABLE security_versions;--"
    out = link(master, hostile, record_kind="DocumentEvent", payload={"_q": hostile})
    assert out.status is LinkStatus.UNMATCHED
    assert master.conn.execute("SELECT COUNT(*) FROM security_versions").fetchone()[0] == 6
    assert master.conn.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0] == 1


# ------------------------------------------------------------------ the dedupe component
def test_the_identity_component_uses_the_security_id_only_when_matched(master):
    matched = link(master, "CIB")
    ambiguous = link(master, "United Company")
    unmatched = link(master, "Harmless Unknown")
    assert I.identity_component(matched) == "sid:EGX0001"
    assert I.identity_component(ambiguous).startswith("q:")
    assert I.identity_component(unmatched).startswith("q:")
    assert I.identity_component(ambiguous) != I.identity_component(unmatched)
    assert I.identity_component(ambiguous) != "sid:EGX0001"


def test_an_unmatched_query_keys_on_the_text_as_written_not_on_a_later_decision(master):
    """Adding the missing alias later must not make the earlier tag look like it always knew the security."""
    before = link(master, "Elsewedy New Co", on_date=date(2026, 5, 31))
    M.add_alias(master, "EGX0005", "Elsewedy New Co", date(2026, 5, 31), origin=C.Origin.FIXTURE)
    after = link(master, "Elsewedy New Co", on_date=date(2026, 5, 31))
    assert before.status is LinkStatus.UNMATCHED and after.status is LinkStatus.UNMATCHED
    assert I.identity_component(before) == I.identity_component(after)


def test_the_component_for_no_issuer_text_is_stable(master):
    assert I.identity_component(link(master, "")) == "q:none"
