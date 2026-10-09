"""Strategy-selection provenance (``selection-provenance/1``) recorded outside application model calls.

The campaign's attempt journal shows only the models the application itself asked. A hypothesis chosen earlier by an
external AI chat or a person who had seen later outcomes leaves no trace there, and a ``fixture``/``none`` proposer says
nothing about how the idea was selected. Missing provenance stays unknown; generic coding help is not selection.
DEMO data, a copied store per test and synthetic provenance records only."""
from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo
from egxlab.research import campaign as CP
from egxlab.research import loop
from egxlab.research import provenance as PV
from tests.invariants.test_research_memory_loop import _campaign, _copy

pytestmark = pytest.mark.invariant
AT = datetime(2026, 10, 8, 12, tzinfo=timezone.utc)
CODING = "Claude Code wrote generic replay, ledger and test code; it did not choose the hypothesis, features or parameters"
CLEAN = dict(idea_source="OWNER", hypothesis_ai="NONE", features_ai="NONE", parameters_ai="NONE",
             models=[PV.ModelUse(provider="anthropic", model="claude (coding assistant)", roles=["software"])],
             software_assistance=[CODING], known_exposures=[], exposures_complete=True,
             evidence_refs=["owner research note 2026-10-01 (hypothesis written before any data was viewed)"],
             statement="the owner chose the idea and its parameters from the cited paper", recorded_by="Owner")


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    p = tmp_path_factory.mktemp("prov") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=220)
    return p


@pytest.fixture
def fresh(base, tmp_path):
    s = Store.open(_copy(base, tmp_path / "w.sqlite"))
    yield s
    s.close()


def _real(s: Store, cid: str = "cmp_real_prov") -> CP.ResearchCampaign:
    real = _campaign(s).model_copy(update={"campaign_id": cid, "origin": C.Origin.REAL})
    with s.tx():
        s.put(real, id_field="campaign_id")
    return real


def _record(s: Store, camp: CP.ResearchCampaign, **kw) -> PV.SelectionProvenance:
    return PV.record(s, subject_kind="campaign", subject_id=camp.campaign_id, origin=camp.origin, recorded_at=AT,
                     **{**CLEAN, **kw})


def _codes(st: dict) -> list[str]:
    return [r.split(":", 2)[1].strip() if r.startswith("SELECTION_") else r.split(":", 1)[0] for r in st["reasons"]]


def test_missing_legacy_provenance_stays_unknown_and_nothing_is_rewritten(fresh):
    s = fresh
    real = _real(s)
    before = s.conn.execute("SELECT kind, id, payload_hash FROM docs ORDER BY kind, id").fetchall()
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and st["untouched"] is False
    assert "SELECTION_PROVENANCE_MISSING" in _codes(st) and st["selection"]["status"] == "UNKNOWN"
    after = s.conn.execute("SELECT kind, id, payload_hash FROM docs ORDER BY kind, id").fetchall()
    assert before == after                                 # nothing written, nothing upgraded


def test_external_ai_selection_with_a_fixture_proposer_keeps_its_uncertainty(fresh):
    s = fresh
    real = _real(s)
    call = CP.ModelCallRecord(call_id="mcl_fx", campaign_id=real.campaign_id, iteration=1, role=loop.RESEARCHER, attempt=1,
                              provider="fixture", model="fixture-v1", status="MOCK", input_digest="d", at=AT,
                              origin=C.Origin.REAL)
    with s.tx():
        s.put(call, id_field="call_id")
    assert CP.model_knowledge_reasons(s, real) == []      # the fixture proposer itself knows nothing
    _record(s, real, idea_source="EXTERNAL_AI", hypothesis_ai="SELECTED", parameters_ai="ASSISTED",
            models=[PV.ModelUse(provider="anthropic", model="claude (external chat)", roles=["hypothesis", "parameters"])],
            statement="the hypothesis and its window were suggested in an external Claude chat")
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and "MODEL_TRAINING_BOUNDARY_UNKNOWN" in _codes(st)


def test_a_self_declared_cutoff_does_not_establish_independence(fresh):
    s = fresh
    real = _real(s)
    _record(s, real, idea_source="EXTERNAL_AI", hypothesis_ai="SELECTED",
            models=[PV.ModelUse(provider="anthropic", model="claude", roles=["hypothesis"], training_boundary=date(2020, 1, 1),
                                boundary_status="SELF_DECLARED", boundary_scopes=list(PV.BOUNDARY_SCOPES),
                                boundary_evidence=["the model said its cutoff was 2020"])])
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and "MODEL_TRAINING_BOUNDARY_UNKNOWN" in _codes(st)


def test_generic_coding_assistance_is_not_strategy_selection(fresh):
    s = fresh
    real = _real(s)
    _record(s, real)
    st = CP.final_test_status(s, real)
    assert st["selection"]["status"] == "ESTABLISHED" and st["status"] == "UNTOUCHED"


def test_a_documented_boundary_must_precede_the_window_and_cover_pretraining_fine_tuning_and_retrieval(fresh):
    s = fresh
    real = _real(s)
    start = real.policy.final_start
    full = list(PV.BOUNDARY_SCOPES)
    use = dict(provider="lab", model="dated-model-2019", roles=["features"], boundary_status="DOCUMENTED",
               boundary_scopes=full, boundary_evidence=["model card section 3 (pretraining, instruction data, no retrieval)"])
    ok = PV.assess(s, "campaign", real.campaign_id, (start, real.policy.final_end), C.Origin.REAL,
                   draft=PV.draft(subject_kind="campaign", subject_id=real.campaign_id, origin=C.Origin.REAL, recorded_at=AT,
                                  **{**CLEAN, "features_ai": "SELECTED",
                                     "models": [PV.ModelUse(training_boundary=date(2019, 1, 1), **use)]}))
    assert ok["status"] == "ESTABLISHED"
    late = PV.ModelUse(training_boundary=start, **use)
    no_retrieval = PV.ModelUse(training_boundary=date(2019, 1, 1), **{**use, "boundary_scopes": ["pretraining", "fine_tuning"]})
    for m, want in ((late, "EXPOSED"), (no_retrieval, "UNKNOWN")):
        r = PV.assess(s, "campaign", real.campaign_id, (start, real.policy.final_end), C.Origin.REAL,
                      draft=PV.draft(subject_kind="campaign", subject_id=real.campaign_id, origin=C.Origin.REAL,
                                     recorded_at=AT, **{**CLEAN, "features_ai": "SELECTED", "models": [m]}))
        assert r["status"] == want


def test_a_known_outcome_exposure_or_an_incomplete_record_blocks_an_independent_claim(fresh):
    s = fresh
    real = _real(s)
    p = real.policy
    seen = PV.OutcomeExposure(who="owner", start=p.final_start, end=p.final_start, description="looked at the chart")
    _record(s, real, known_exposures=[seen])
    st = CP.final_test_status(s, real)
    assert st["status"] == "PREVIOUSLY_EXPOSED" and "OUTCOME_EXPOSURE" in _codes(st)
    other = _real(s, "cmp_real_prov2")
    _record(s, other, exposures_complete=False)
    assert "OUTCOME_EXPOSURE_UNRECORDED" in _codes(CP.final_test_status(s, other))
    third = _real(s, "cmp_real_prov3")
    _record(s, third, evidence_refs=[])
    assert "NO_SUPPORTING_EVIDENCE" in _codes(CP.final_test_status(s, third))


def test_data_access_exposure_and_selection_independence_are_reported_apart(fresh):
    s = fresh
    real = _real(s)
    _record(s, real)
    p = real.policy
    ex = CP.ExposureRecord(exposure_id="exp_t", campaign_id="cmp_other", packet_id="pkt_t", market="EGX",
                           origin=C.Origin.REAL, recipient="researcher", periods=[[p.final_start, p.final_end]], at=AT)
    with s.tx():
        s.put(ex, id_field="exposure_id")
    st = CP.final_test_status(s, real)
    assert st["status"] == "PREVIOUSLY_EXPOSED" and st["selection"]["status"] == "ESTABLISHED"
    assert st["data_access"] and all(r.startswith("EXPOSED") for r in st["data_access"])


def test_provenance_is_append_only_idempotent_and_corrections_supersede(fresh, tmp_path):
    s = fresh
    real = _real(s)
    a = _record(s, real)
    again = _record(s, real)                                   # a retry of the same statement
    assert again.provenance_id == a.provenance_id and len(PV.records(s, "campaign", real.campaign_id)) == 1
    h0 = s.conn.execute("SELECT payload_hash FROM docs WHERE kind='SelectionProvenance' AND id=?", (a.provenance_id,)).fetchone()
    with pytest.raises(ValueError, match="reason"):
        _record(s, real, idea_source="MIXED", supersedes=a.provenance_id)
    b = _record(s, real, idea_source="MIXED", supersedes=a.provenance_id, correction_reason="the paper was found by a colleague")
    assert [x.provenance_id for x in PV.heads(s, "campaign", real.campaign_id)] == [b.provenance_id]
    other = _real(s, "cmp_real_other")
    with pytest.raises(ValueError, match="subject"):
        _record(s, other, supersedes=b.provenance_id, correction_reason="wrong subject")
    # a second correction of the same version forks the history: ambiguous, so unknown
    _record(s, real, idea_source="OWNER", supersedes=a.provenance_id, correction_reason="a parallel correction")
    assert PV.assess(s, "campaign", real.campaign_id, (real.policy.final_start, real.policy.final_end),
                     C.Origin.REAL)["status"] == "UNKNOWN"
    path = s.path
    s.close()
    with Store.open(path) as s2:                               # reopened: same records, same hashes
        h1 = s2.conn.execute("SELECT payload_hash FROM docs WHERE kind='SelectionProvenance' AND id=?",
                             (a.provenance_id,)).fetchone()
        assert h0 == h1 and PV.records(s2, "campaign", real.campaign_id)[0].version == PV.PROVENANCE_VERSION


def test_demo_campaigns_remain_explicitly_fictional(fresh):
    s = fresh
    demo = _campaign(s)
    st = CP.final_test_status(s, demo)
    assert st["status"] == "UNTOUCHED" and st["selection"]["status"] == "NOT_APPLICABLE"


# ------------------------------------------------------------------ independent review of the controls (2026-10-08)
@pytest.mark.parametrize("source", ["EXTERNAL_AI", "INTERNAL_LOOP", "MIXED"])
def test_an_ai_or_mixed_idea_source_without_recorded_involvement_is_not_independent(fresh, source):
    """H2: EXTERNAL_AI / INTERNAL_LOOP / MIXED with every involvement NONE and no model was reported ESTABLISHED."""
    s = fresh
    real = _real(s)
    _record(s, real, idea_source=source, models=[])
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and "IDEA_SOURCE_INCONSISTENT" in _codes(st)


@pytest.mark.parametrize("provider", ["fixture", "mock", "none"])
def test_an_offline_provider_is_never_training_boundary_evidence(fresh, provider):
    """M5: a fixture/mock/none 'model' marked DOCUMENTED passed; its rules were written by someone who must be recorded."""
    s = fresh
    real = _real(s)
    _record(s, real, idea_source="INTERNAL_LOOP", hypothesis_ai="SELECTED",
            models=[PV.ModelUse(provider=provider, model="fixture-v1", roles=["hypothesis"], training_boundary=date(2019, 1, 1),
                                boundary_status="DOCUMENTED", boundary_scopes=list(PV.BOUNDARY_SCOPES),
                                boundary_evidence=["fixture rules"])])
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and "OFFLINE_PROVIDER_NOT_EVIDENCE" in _codes(st)


def test_a_correction_cannot_remove_a_declared_exposure_model_or_involvement(fresh):
    """M4: a correction removed a declared outcome exposure and the status went back to UNTOUCHED."""
    s = fresh
    real = _real(s)
    p = real.policy
    seen = PV.OutcomeExposure(who="owner", start=p.final_start, end=p.final_start, description="looked at the chart")
    a = _record(s, real, known_exposures=[seen])
    _record(s, real, supersedes=a.provenance_id, correction_reason="I did not really look")
    st = CP.final_test_status(s, real)
    assert st["status"] == "PREVIOUSLY_EXPOSED" and "OUTCOME_EXPOSURE" in _codes(st)
    other = _real(s, "cmp_real_corr2")
    b = _record(s, other, idea_source="EXTERNAL_AI", hypothesis_ai="SELECTED",
                models=[PV.ModelUse(provider="anthropic", model="claude (external chat)", roles=["hypothesis"])])
    _record(s, other, idea_source="OWNER", hypothesis_ai="NONE", models=[], supersedes=b.provenance_id,
            correction_reason="rewritten as an owner idea")
    st = CP.final_test_status(s, other)
    assert st["status"] == "CANNOT_ESTABLISH" and "MODEL_TRAINING_BOUNDARY_UNKNOWN" in _codes(st)


def test_a_record_of_another_origin_does_not_count(fresh):
    """L4: a DEMO-origin statement for a REAL campaign is not REAL evidence."""
    s = fresh
    real = _real(s)
    PV.record(s, subject_kind="campaign", subject_id=real.campaign_id, origin=C.Origin.DEMO, recorded_at=AT, **CLEAN)
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and "SELECTION_PROVENANCE_MISSING" in _codes(st)


# ------------------------------------------------------------------ independent audit of df22f11 (F3, F4)
W = (date(2020, 1, 1), date(2020, 12, 31))
FULL = list(PV.BOUNDARY_SCOPES)


def _use(boundary, status="DOCUMENTED"):
    return PV.ModelUse(provider="lab", model="same-model", roles=["features"], training_boundary=boundary,
                       boundary_status=status, boundary_scopes=FULL, boundary_evidence=["model card"])


def _hyp_record(s, **kw):
    return PV.record(s, subject_kind="hypothesis", subject_id="hyp_f3", origin=C.Origin.REAL, recorded_at=AT,
                     **{**CLEAN, "features_ai": "SELECTED", **kw})


def _hyp_status(s, window=W):
    return PV.assess(s, "hypothesis", "hyp_f3", window, C.Origin.REAL)


def test_a_correction_of_the_same_model_cannot_erase_a_declared_exposure(fresh):
    """F3: same provider/model, cutoff 2021 (EXPOSED for 2020) corrected to 2019 became ESTABLISHED by omission."""
    s = fresh
    a = _hyp_record(s, models=[_use(date(2021, 1, 1))])
    assert _hyp_status(s)["status"] == "EXPOSED"
    _hyp_record(s, models=[_use(date(2019, 1, 1))], supersedes=a.provenance_id, correction_reason="cutoff corrected")
    st = _hyp_status(s)
    assert st["status"] == "EXPOSED" and any("MODEL_TRAINING_COVERS_WINDOW" in r for r in st["reasons"])
    assert any("MODEL_FACTS_CONFLICT" in r for r in st["reasons"])


def test_a_later_documented_boundary_may_resolve_an_earlier_unknown_one(fresh):
    s = fresh
    a = _hyp_record(s, models=[_use(None, status="UNKNOWN")])
    assert _hyp_status(s)["status"] == "UNKNOWN"
    _hyp_record(s, models=[_use(date(2019, 1, 1))], supersedes=a.provenance_id, correction_reason="model card found")
    assert _hyp_status(s)["status"] == "ESTABLISHED"


def test_inverted_intervals_are_rejected_and_legacy_malformed_records_assess_unknown(fresh):
    """F4: an exposure 2021-01-01..2019-01-01 was accepted and ignored, so the statement was ESTABLISHED."""
    s = fresh
    bad = PV.OutcomeExposure(who="owner", start=date(2021, 1, 1), end=date(2019, 1, 1), description="typo")
    with pytest.raises(ValueError, match="interval"):
        _hyp_record(s, known_exposures=[bad], models=[_use(date(2019, 1, 1))])
    legacy = PV.draft(subject_kind="hypothesis", subject_id="hyp_f3", origin=C.Origin.REAL, recorded_at=AT,
                      **{**CLEAN, "features_ai": "SELECTED", "models": [_use(date(2019, 1, 1))], "known_exposures": [bad]})
    with s.tx():                                       # as an older version would have stored it
        s.put(legacy, id_field="provenance_id")
    h0 = s.conn.execute("SELECT payload_hash FROM docs WHERE id=?", (legacy.provenance_id,)).fetchone()
    st = _hyp_status(s)
    assert st["status"] == "UNKNOWN" and any("EXPOSURE_INTERVAL_INVALID" in r for r in st["reasons"])
    assert s.conn.execute("SELECT payload_hash FROM docs WHERE id=?", (legacy.provenance_id,)).fetchone() == h0
    assert PV.assess(s, "hypothesis", "hyp_f3", (date(2021, 1, 1), date(2020, 1, 1)), C.Origin.REAL)["status"] == "UNKNOWN"


def test_exposure_overlap_is_endpoint_inclusive(fresh):
    s = fresh
    touch = PV.OutcomeExposure(who="owner", start=date(2019, 6, 1), end=W[0], description="saw the first day")
    _hyp_record(s, models=[_use(date(2019, 1, 1))], known_exposures=[touch])
    assert _hyp_status(s)["status"] == "EXPOSED"


def test_a_draft_must_match_the_assessed_subject_origin_and_version(fresh):
    s = fresh
    d = PV.draft(subject_kind="hypothesis", subject_id="other", origin=C.Origin.REAL, recorded_at=AT,
                 **{**CLEAN, "features_ai": "SELECTED", "models": [_use(date(2019, 1, 1))]})
    st = PV.assess(s, "hypothesis", "hyp_f3", W, C.Origin.REAL, draft=d)
    assert st["status"] == "UNKNOWN" and any("DRAFT_CONTEXT_MISMATCH" in r for r in st["reasons"])


def test_a_correction_preview_is_assessed_with_the_stored_chain(fresh):
    """R5 (audit of d31b812): a matched draft replaced the whole stored history, so an EXPOSED chain previewed as
    ESTABLISHED when the draft omitted the exposure. A preview now joins the stored chain and must correct its one head."""
    s = fresh
    head = _hyp_record(s, models=[_use(date(2019, 1, 1))])
    seen = PV.OutcomeExposure(who="owner", start=date(2020, 2, 1), end=date(2020, 2, 2), description="saw outcomes")
    exposed = _hyp_record(s, models=[_use(date(2019, 1, 1))], known_exposures=[seen], supersedes=head.provenance_id,
                          correction_reason="disclosed an exposure")
    assert _hyp_status(s)["status"] == "EXPOSED"
    base = dict(subject_kind="hypothesis", subject_id="hyp_f3", origin=C.Origin.REAL, recorded_at=AT,
                **{**CLEAN, "features_ai": "SELECTED", "models": [_use(date(2019, 1, 1))]})
    preview = PV.draft(**base, supersedes=exposed.provenance_id, correction_reason="drop the exposure")
    assert PV.assess(s, "hypothesis", "hyp_f3", W, C.Origin.REAL, draft=preview)["status"] == "EXPOSED"
    for stray in (PV.draft(**base), PV.draft(**base, supersedes=head.provenance_id, correction_reason="forks the chain")):
        st = PV.assess(s, "hypothesis", "hyp_f3", W, C.Origin.REAL, draft=stray)       # EXPOSED outranks UNKNOWN
        assert st["status"] != "ESTABLISHED" and any("DRAFT_NOT_A_CORRECTION_OF_HEAD" in r for r in st["reasons"])
    assert _hyp_status(s)["status"] == "EXPOSED" and len(PV.records(s, "hypothesis", "hyp_f3")) == 2   # nothing stored
    # a first statement for a subject with no history is previewed on its own, unless it claims to correct something
    first = PV.draft(**{**base, "subject_id": "hyp_new"})
    assert PV.assess(s, "hypothesis", "hyp_new", W, C.Origin.REAL, draft=first)["status"] == "ESTABLISHED"
    orphan = PV.draft(**{**base, "subject_id": "hyp_new"}, supersedes=exposed.provenance_id, correction_reason="orphan")
    st = PV.assess(s, "hypothesis", "hyp_new", W, C.Origin.REAL, draft=orphan)
    assert st["status"] == "UNKNOWN" and any("DRAFT_NOT_A_CORRECTION_OF_HEAD" in r for r in st["reasons"])


def test_an_inverted_window_or_an_unsupported_version_assesses_unknown(fresh):
    """F4: a statement ESTABLISHED for 2020 is UNKNOWN for an inverted window, for a draft of another version or origin,
    and once a stored statement uses a provenance version this code does not assess."""
    s = fresh
    head = _hyp_record(s, models=[_use(date(2019, 1, 1))])
    assert _hyp_status(s)["status"] == "ESTABLISHED"
    st = _hyp_status(s, window=(W[1], W[0]))
    assert st["status"] == "UNKNOWN" and any("INVALID_EVALUATION_WINDOW" in r for r in st["reasons"])
    d = PV.draft(subject_kind="hypothesis", subject_id="hyp_f3", origin=C.Origin.REAL, recorded_at=AT,
                 supersedes=head.provenance_id, correction_reason="preview of a correction",
                 **{**CLEAN, "features_ai": "SELECTED", "models": [_use(date(2019, 1, 1))]})
    assert PV.assess(s, "hypothesis", "hyp_f3", W, C.Origin.REAL, draft=d)["status"] == "ESTABLISHED"
    for other in (d.model_copy(update={"version": "selection-provenance/0"}), d.model_copy(update={"origin": C.Origin.DEMO})):
        st = PV.assess(s, "hypothesis", "hyp_f3", W, C.Origin.REAL, draft=other)
        assert st["status"] == "UNKNOWN" and any("DRAFT_CONTEXT_MISMATCH" in r for r in st["reasons"])
    legacy = head.model_copy(update={"version": "selection-provenance/0", "provenance_id": "prv_other_version",
                                     "supersedes": head.provenance_id})
    with s.tx():                                       # as another version would have stored it
        s.put(legacy, id_field="provenance_id")
    st = _hyp_status(s)
    assert st["status"] == "UNKNOWN" and any("UNSUPPORTED_VERSION" in r for r in st["reasons"])


# A hypothesis the REAL campaign's loop proposed, stated consistently: the loop chose it with a model whose documented
# training boundary (2019) precedes the 2020 research window.
LOOP = {**CLEAN, "idea_source": "INTERNAL_LOOP", "hypothesis_ai": "SELECTED", "statement": "the campaign's loop proposed it",
        "models": [PV.ModelUse(provider="lab", model="same-model", roles=["hypothesis"], training_boundary=date(2019, 1, 1),
                               boundary_status="DOCUMENTED", boundary_scopes=FULL, boundary_evidence=["model card"])]}


def _proposal(s: Store, camp: CP.ResearchCampaign, hid: str, pid: str) -> None:
    prop = CP.ProposalRecord(proposal_id=pid, campaign_id=camp.campaign_id, iteration=1, packet_id=f"pkt_{pid}",
                             memory_versions=[], proposer="researcher", model_call_ids=[], raw=None, status="ACCEPTED",
                             hypothesis_id=hid, created_at=AT, origin=C.Origin.REAL)
    with s.tx():
        s.put(prop, id_field="proposal_id")


def _decision(s: Store, hid: str, fields: dict):
    from egxlab.research import strategy_binding as SB
    from tests.evidence_helpers import hypothesis, selection_trial

    h = hypothesis(hid, origin=C.Origin.REAL, family=f"fam_{hid}")
    if fields is not None:
        PV.record(s, subject_kind="hypothesis", subject_id=hid, origin=C.Origin.REAL, recorded_at=AT, **fields)
    # no "earlier run" variants: those synthetic trials record no research period, which the campaign's data-access check
    # rightly reads as unknown exposure (search accounting is not what these tests are about)
    sel = selection_trial(s, h, variants=[{}], selected=[0, 0, 0], prior_variants=0)
    return lambda: SB.confirmation_decision(s, hid, sel, h.origin)


def test_a_model_consulted_by_the_proposing_campaign_keeps_the_confirmation_unknown(fresh):
    """F5: a campaign-proposed hypothesis with a consistent statement and a clean campaign is ESTABLISHED; once the
    campaign consulted a pretrained model on REAL data, the decision is UNKNOWN (its training data may include the window)."""
    s = fresh
    decide = _decision(s, "hyp_conf", LOOP)
    camp = _real(s, "cmp_real_conf")
    _record(s, camp)
    _proposal(s, camp, "hyp_conf", "prp_conf")
    d = decide()
    assert d["status"] == "ESTABLISHED" and d["campaigns"] == [camp.campaign_id], d["reasons"]
    call = CP.ModelCallRecord(call_id="mcl_conf", campaign_id=camp.campaign_id, iteration=1, role=loop.RESEARCHER, attempt=1,
                              provider="anthropic", model="claude-x", status="OK", input_digest="d", at=AT,
                              origin=C.Origin.REAL)
    with s.tx():
        s.put(call, id_field="call_id")
    d = decide()
    assert d["status"] == "UNKNOWN" and any(r.startswith("MODEL_KNOWLEDGE: anthropic:claude-x") for r in d["reasons"])


def test_a_campaign_proposed_hypothesis_needs_a_consistent_statement_and_a_clean_campaign(fresh):
    """Review M1: only the campaign's model knowledge was consulted. A statement saying the owner chose an idea that a REAL
    campaign's loop proposed, a proposing campaign without its own selection record, or one whose statement declares an
    exposure of the window, must not confirm the hypothesis."""
    s = fresh
    owner = _decision(s, "hyp_owner", CLEAN)
    assert owner()["status"] == "ESTABLISHED"                         # standalone: the owner's statement stands
    camp = _real(s, "cmp_real_m1a")
    _record(s, camp)
    _proposal(s, camp, "hyp_owner", "prp_owner")
    d = owner()
    assert d["status"] == "UNKNOWN" and any("PROPOSAL_CONTRADICTS_STATEMENT" in r for r in d["reasons"])

    bare = _decision(s, "hyp_bare", LOOP)
    _proposal(s, _real(s, "cmp_real_m1b"), "hyp_bare", "prp_bare")   # the campaign has no selection record of its own
    d = bare()
    assert d["status"] == "UNKNOWN" and any("cmp_real_m1b" in r and "SELECTION_PROVENANCE_MISSING" in r for r in d["reasons"])

    seen = _decision(s, "hyp_seen", LOOP)
    camp = _real(s, "cmp_real_m1c")
    _record(s, camp, known_exposures=[PV.OutcomeExposure(who="owner", start=date(2020, 3, 1), end=date(2020, 6, 30),
                                                         description="read a report covering the window")])
    _proposal(s, camp, "hyp_seen", "prp_seen")
    d = seen()
    assert d["status"] == "EXPOSED" and any("cmp_real_m1c" in r for r in d["reasons"])

    lost = _decision(s, "hyp_lost", LOOP)
    _proposal(s, _real(s, "cmp_real_m1d"), "hyp_lost", "prp_lost")
    with s.tx():                                                     # a proposal naming a campaign that is not stored
        s.put(CP.ProposalRecord(proposal_id="prp_lost2", campaign_id="cmp_not_stored", iteration=1, packet_id="pkt_lost2",
                                memory_versions=[], proposer="researcher", model_call_ids=[], raw=None, status="ACCEPTED",
                                hypothesis_id="hyp_lost", created_at=AT, origin=C.Origin.REAL), id_field="proposal_id")
    _record(s, s.get(CP.ResearchCampaign, "cmp_real_m1d"))
    d = lost()
    assert d["status"] == "UNKNOWN" and any("CAMPAIGN_UNRESOLVED" in r and "cmp_not_stored" in r for r in d["reasons"])

    # last, because data access is market-wide: a REAL trial with results but no recorded research period leaves the
    # campaign's withheld period possibly seen, so its proposals cannot be confirmed either
    from tests.evidence_helpers import hypothesis, selection_trial
    blind = _decision(s, "hyp_blind", LOOP)
    camp = _real(s, "cmp_real_m1e")
    _record(s, camp)
    _proposal(s, camp, "hyp_blind", "prp_blind")
    assert blind()["status"] == "ESTABLISHED"
    selection_trial(s, hypothesis("hyp_other", origin=C.Origin.REAL, family="fam_other"), variants=[{}], selected=[0, 0, 0])
    d = blind()
    assert d["status"] == "UNKNOWN" and any("cmp_real_m1e DATA_ACCESS: UNKNOWN_PROVENANCE" in r for r in d["reasons"])
