"""The routes probed on 2026-11-03 are registered as named gaps, not kept as a memory.

What these tests guard is narrow and deliberate: a registered source must not be able to *become* usable,
permitted or reachable by being written down. Registration is the act that turns "we tried this and it did
not work" into an obligation the next reader can see, so each row is checked for four things — it is not
CERTIFIED, its refusal actually reaches the caller with the reason, its terms note still says unreviewed,
and its gap sentence points at the route that stands in for it.
"""
from __future__ import annotations

import re

import pytest

from egxlab.ingest import sources as S
from egxlab.staging import admission_evidence as ae

# The five routes this task dealt with on 2026-11-03. Four were contacted from this machine; one
# (egx.xbrl) exists only as a research-package claim and is registered precisely so that nobody later
# reads its presence in the registry as a probe.
PROBED = ("egx.beta_disclosures", "egx.xbrl", "cibeg.ir", "mubasher.api", "enterpriseam.wp_rest")
CONTACTED = ("egx.beta_disclosures", "cibeg.ir", "mubasher.api", "enterpriseam.wp_rest")

# What the machine actually reached, row by row. An invented-but-plausible URL for a route we never
# resolved is the failure this pins.
URL_HOSTS = {
    "egx.beta_disclosures": "beta.egx.com.eg",
    "cibeg.ir": "www.cibeg.com",
    "mubasher.api": "www.mubasher.info",
    "enterpriseam.wp_rest": "enterpriseam.com",
}

# Status is not a style choice: BLOCKED_BY_NETWORK claims an access control stopped us, UNCERTIFIED
# claims only that nothing certified the route. Swapping them would either invent a block or hide one.
EXPECTED_STATUS = {
    "egx.beta_disclosures": S.SourceStatus.UNCERTIFIED,
    "egx.xbrl": S.SourceStatus.UNCERTIFIED,
    "cibeg.ir": S.SourceStatus.BLOCKED_BY_NETWORK,
    "mubasher.api": S.SourceStatus.UNCERTIFIED,
    "enterpriseam.wp_rest": S.SourceStatus.UNCERTIFIED,
}

# Words that would turn a note about what is *unknown* into a claim about what is *allowed*.
ENTITLEMENT_CLAIMS = ("permission granted", "is permitted", "are permitted", "may be redistributed",
                      "may redistribute", "licence granted", "grants the right", "no restriction",
                      "legal assurance", "reviewed and cleared", "PERMITTED", "CERTIFIED")


def entry(source_id: str) -> S.SourceEntry:
    return S.get_source(source_id)


def permissions() -> dict[str, dict[str, str]]:
    return {r["source"].strip(): r for r in ae.load_permissions()}


# ---------------------------------------------------------------- the registration itself
@pytest.mark.parametrize("source_id", PROBED)
def test_a_probed_route_is_registered_rather_than_remembered(source_id):
    assert source_id in S.REGISTRY
    assert entry(source_id).source_id == source_id


@pytest.mark.parametrize("source_id", PROBED)
def test_writing_a_source_down_never_certifies_it(source_id):
    e = entry(source_id)
    assert e.status is not S.SourceStatus.CERTIFIED
    assert e.usable is False


def test_the_certified_set_is_unchanged_by_the_new_rows():
    # The owner's documented manual route is still the only usable source. A new row must not slip in.
    assert [e.source_id for e in S.certified_sources()] == ["csv:owner"]


@pytest.mark.parametrize("source_id,status", sorted(EXPECTED_STATUS.items()))
def test_the_status_records_the_shape_actually_observed(source_id, status):
    assert entry(source_id).status is status


def test_no_new_row_invents_a_status_outside_the_existing_vocabulary():
    assert {entry(sid).status for sid in PROBED} <= {S.SourceStatus.UNCERTIFIED, S.SourceStatus.BLOCKED_BY_NETWORK}


@pytest.mark.parametrize("source_id", PROBED)
def test_the_url_is_only_a_host_this_task_reached(source_id):
    e = entry(source_id)
    if source_id in URL_HOSTS:
        assert e.url and URL_HOSTS[source_id] in e.url
    else:
        assert e.url is None, "a route nobody located must not be given a plausible address"


# ---------------------------------------------------------------- the refusal is the product
@pytest.mark.parametrize("source_id", PROBED)
def test_calling_a_registered_gap_is_refused_with_its_reason(source_id):
    e = entry(source_id)
    with pytest.raises(S.SourceUnavailable) as caught:
        S.run_adapter(source_id)
    message = str(caught.value)
    assert message.startswith(f"{source_id} is {e.status.value}: ")
    assert message == f"{source_id} is {e.status.value}: {e.reason}"
    # The refusal is the operator's whole briefing, so the standing-in route has to survive into it.
    assert S.INTAKE_ROUTE in message


@pytest.mark.parametrize("source_id", PROBED)
def test_the_attached_adapter_is_a_stub_that_refuses_too(source_id):
    with pytest.raises(S.SourceUnavailable, match="disabled stub"):
        entry(source_id).adapter()


@pytest.mark.parametrize("source_id", PROBED)
def test_no_live_adapter_was_half_built_for_a_registered_gap(source_id):
    assert entry(source_id).adapter.__name__.startswith("disabled_")


# ---------------------------------------------------------------- terms: unknown, not allowed
@pytest.mark.parametrize("source_id", PROBED)
def test_the_terms_note_still_records_what_has_not_been_reviewed(source_id):
    note = entry(source_id).terms_note
    assert "not yet reviewed" in note
    for claim in ENTITLEMENT_CLAIMS:
        assert claim not in note, f"{source_id} terms note asserts an entitlement ({claim!r}) the owner has not decided"


@pytest.mark.parametrize("source_id", PROBED)
def test_the_whole_row_makes_no_legal_or_licence_claim(source_id):
    text = " ".join((entry(source_id).terms_note, entry(source_id).reason))
    assert not re.search(r"\b(we are allowed|legally clear|redistribution is permitted)\b", text)


@pytest.mark.parametrize("source_id", PROBED)
def test_every_gap_names_the_route_that_stands_in_for_it(source_id):
    assert S.INTAKE_ROUTE in entry(source_id).reason


@pytest.mark.parametrize("source_id", CONTACTED)
def test_a_contacted_route_cites_the_day_it_was_contacted(source_id):
    assert "2026-11-03" in entry(source_id).reason


def test_the_unprobed_route_does_not_borrow_a_response_code_from_a_real_probe():
    """egx.xbrl was never reached, so it may not read as though something answered."""
    reason = entry("egx.xbrl").reason
    assert not re.search(r"\b(200|30[0-9]|4[0-9][0-9])\b", reason), reason
    assert "2026-11-03" in reason  # it still says when the decision to register was made


def test_the_blocked_row_names_the_access_control_it_did_not_bypass():
    reason = entry("cibeg.ir").reason
    assert "Incapsula" in reason and "not bypassed" in reason


def test_the_robots_disallowing_row_says_the_path_was_not_requested():
    reason = entry("mubasher.api").reason
    assert "Disallow" in reason and "no request was made" in reason


def test_the_reachable_row_separates_accessibility_from_entitlement():
    row = entry("enterpriseam.wp_rest")
    assert "X-WP-Total" in row.reason, "the working route must record the evidence that it worked"
    assert "not a licence" in row.terms_note, "robots permission and a 200 are not reuse rights"


def test_the_exchange_row_records_what_the_waf_got_between():
    reason = entry("egx.beta_disclosures").reason
    assert "BIG-IP" in reason and "Request Rejected" in reason


# ---------------------------------------------------------------- the licence mirror
def test_the_licence_register_mirrors_every_probed_route():
    rows = permissions()
    for source_id in PROBED:
        row = rows.get(source_id)
        assert row is not None, f"{source_id} is registered as a source but has no licence row"
        assert row["decision"] == "UNDECIDED", "a probe is not an owner decision"
        assert not row["use"].strip() and not row["decided_by"].strip() and not row["decided_at"].strip()
        assert row["evidence"].strip(), "the row must point at the recorded probe"
        assert "owner" in row["notes"].lower()


@pytest.mark.parametrize("source_id", CONTACTED)
def test_the_evidence_column_points_at_the_recorded_probe(source_id):
    assert "2026-11-03" in permissions()[source_id]["evidence"]


def test_the_unprobed_route_cites_the_claim_it_rests_on():
    assert "SRC-040" in permissions()["egx.xbrl"]["evidence"]


def test_registering_sources_created_no_permission_for_anyone():
    # The shipped register must still admit nothing: every row UNDECIDED until the owner decides.
    assert ae.permitted_for_recommendation() == frozenset()


def test_the_rows_that_predated_this_task_are_untouched():
    rows = permissions()
    assert [r["source"] for r in ae.load_permissions()] == [
        "EGX_PUBLIC_BETA", "EGX_PUBLIC_BETA_QUOTE", "YAHOO_CHART",
        "KAGGLE:mahmoudalrefaey/egx-egyptian-stocks-2021-2026",
        "KAGGLE:noureldinomran/egyptian-stock-exchange-egx30",
        "KAGGLE:theahmedrmdan/latest-egx-ipos-ohlcv-data", *PROBED]
    for source_id in ("EGX_PUBLIC_BETA", "EGX_PUBLIC_BETA_QUOTE", "YAHOO_CHART"):
        assert rows[source_id]["decision"] == "UNDECIDED"


def test_the_header_of_the_licence_register_is_unchanged():
    first = ae.PERMISSIONS_CSV.read_text(encoding="utf-8").splitlines()[0]
    assert first == ",".join(ae.PERMISSION_FIELDS)
