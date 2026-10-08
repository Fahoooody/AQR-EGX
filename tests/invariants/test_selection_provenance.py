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
