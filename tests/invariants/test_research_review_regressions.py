"""Regressions for the independent review of the exploratory loop (2026-10-07). Each test reproduces a reviewer's
scenario and asserts the corrected behaviour. DEMO data, FIXTURE rules and the fixture provider only."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.agents.research_fixtures import FixtureResearchProvider
from egxlab.agents.roles import exact_numbers
from egxlab.db.store import Store
from egxlab.features.spec import field, op
from egxlab.ingest.demo import build_demo
from egxlab.marketdata import sessions as market_sessions
from egxlab.research import campaign as CP
from egxlab.research import evidence as EV
from egxlab.research import loop
from egxlab.research import memory as MEM
from egxlab.research import registry as REG
from egxlab.research import runner as RN
from tests.invariants.test_research_memory_loop import (DEMO, _campaign, _copy, _first_proposal, _manual_trial, _run,
                                                        _script)

pytestmark = pytest.mark.invariant
LONG = {"op": "ts_return", "args": [{"field": "close"}], "window": 200}       # warm-up longer than the research period
NEW_SHAPE = {"op": "ts_mean", "args": [{"op": "ts_log_return", "args": [{"field": "close"}], "window": 1}], "window": 20}


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    p = tmp_path_factory.mktemp("review") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=220)
    return p


@pytest.fixture
def fresh(base, tmp_path):
    s = Store.open(_copy(base, tmp_path / "w.sqlite"))
    yield s
    s.close()


def _sel(s: Store, prop: CP.ProposalRecord) -> C.TrialRecord:
    return next(t for t in s.query(C.TrialRecord) if t.hypothesis_id == prop.hypothesis_id
                and t.config.get("stage") == "walk_forward_selection")


# 1 ----------------------------------------------------------------------------------------------------------------
def test_repeating_a_technical_error_is_refused_or_retried_never_wedged(fresh, monkeypatch):
    s = fresh
    camp = _campaign(s)
    broken = {**_first_proposal(), "title": "Very long lookback", "expr": LONG}
    rep, _ = _run(s, camp, _script(broken, broken), n=2)
    p1, p2 = CP.proposals(s, camp.campaign_id)
    assert CP.results(s, camp.campaign_id)[0].outcome == "TECHNICAL_ERROR"
    assert p2.status == "DUPLICATE" and "only repeat that error" in p2.reasons[0] and rep.stop_reason == "DUPLICATE_PROPOSAL"
    assert CP.usage(s, camp)["iterations_finished"] == 2
    # under another code revision the same configuration is a retry, with its own hypothesis
    rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=_script(broken), critic=None, code_revision="v2")
    p3 = CP.proposals(s, camp.campaign_id)[2]
    assert p3.status == "ACCEPTED" and p3.kind == "retry" and p3.hypothesis_id != p1.hypothesis_id
    assert any("retry of an earlier attempt" in r for r in p3.reasons) and rep.iterations[0].outcome == "TECHNICAL_ERROR"

    # an unexpected software error ends its iteration instead of blocking every later run
    def boom(*a, **k):
        raise RuntimeError("synthetic loop bug")
    monkeypatch.setattr(loop, "_critique", boom)
    rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=_script(_first_proposal()), code_revision="v2")
    assert rep.stop_reason.startswith("LOOP_ERROR: RuntimeError") and CP.iteration_state(s, camp.campaign_id)["open"] is None
    monkeypatch.undo()
    rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=FixtureResearchProvider(), code_revision="v2")
    assert rep.iterations[0].iteration == 5 and not rep.iterations[0].resumed


# 2 ----------------------------------------------------------------------------------------------------------------
def test_single_variant_experiments_are_deflated_against_the_whole_search_or_withheld(fresh):
    s = fresh
    camp = _campaign(s)
    single = {**_first_proposal(), "title": "Single variant, new structure", "expr": NEW_SHAPE, "grid": [{}]}
    _run(s, camp, _script(single))
    first = _sel(s, CP.proposals(s, camp.campaign_id)[0])
    assert first.metrics["dsr"] is None and first.metrics["dsr_unavailable_few_trials"] == 1.0
    assert "deflated_sharpe_prob" in CP.results(s, camp.campaign_id)[0].failed_checks
    # with earlier variants in the campaign, a one-variant experiment of another structure is deflated by their spread
    camp2 = _campaign(s, title="with a search behind it")
    untested_shape = {"op": "ts_rank", "args": [{"field": "close"}], "window": 20}       # its family has one variant only
    _run(s, camp2, _script(_first_proposal(), {**single, "expr": untested_shape}), n=2)
    p2 = CP.proposals(s, camp2.campaign_id)[1]
    second = _sel(s, p2)
    assert len(p2.run_config["search_accounting"]["trial_sharpes"]) >= 2
    assert second.metrics["var_trial_sharpes"] > 0 and second.metrics["dsr_sr0"] > 0


# 3 ----------------------------------------------------------------------------------------------------------------
def test_critic_numbers_must_equal_view_values_at_their_written_precision(fresh):
    assert exact_numbers("mean net return per session was +0.45%", [0.0, 0.000184]) == ["0.45%"]
    assert exact_numbers("Sharpe was 0.004", [0.0, -0.0169]) == ["0.004"]
    assert exact_numbers("mean 0.018% over 278 sessions; probability 0.8025", [0.000184, 278.0, 0.802474]) == []
    s = fresh
    camp = _campaign(s)
    critic = FixtureResearchProvider(script={"critic": [lambda view: {
        "concerns": [{"text": "The mean net return per session was +0.45%, about 1.1% per week.", "cites": [view["result_id"]]}],
        "alternative_explanations": [], "further_tests": [], "assessment": "inconclusive"}]})
    loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=FixtureResearchProvider(), critic=critic,
                      code_revision="t")
    crit = CP.critiques(s, camp.campaign_id)[0]
    assert len(crit.rejected) == 1 and not any("0.45%" in c for c in crit.concerns)


# 4 ----------------------------------------------------------------------------------------------------------------
def test_descriptive_fields_and_number_types_do_not_defeat_duplicate_detection(fresh):
    s = fresh
    camp = _campaign(s)
    _run(s, camp, _script(_first_proposal()))
    base_p = _first_proposal()
    for variant in ({**base_p, "horizon_sessions": base_p["horizon_sessions"] + 1},
                    {**base_p, "params": {**base_p["params"], "min_adv_egp": 0}}):
        rep, _ = _run(s, camp, _script(variant))
        assert CP.proposals(s, camp.campaign_id)[-1].status == "DUPLICATE" and rep.stop_reason == "DUPLICATE_PROPOSAL"
    _run(s, camp, _script({**base_p, "params": {**base_p["params"], "cash_buffer": "0.02"}}))
    last = CP.proposals(s, camp.campaign_id)[-1]
    assert last.status == "REJECTED_INVALID" and "cash_buffer must be a number" in last.reasons[0]
    assert CP.usage(s, camp)["trials"] == 3                                  # only the first experiment ran


# 5 and 12 ---------------------------------------------------------------------------------------------------------
def test_the_trial_budget_holds_for_repeated_grid_entries_and_retries(fresh, monkeypatch):
    s = fresh
    path = s.path
    camp = _campaign(s, budgets=CP.Budgets(max_trials=3))
    _run(s, camp, _script({**_first_proposal(), "grid": [{"top_k": 2}, {"top_k": 2}, {"top_k": 2}]}))
    p = CP.proposals(s, camp.campaign_id)[0]
    assert p.status == "ACCEPTED" and len(p.run_config["grid"]) == 1 and CP.usage(s, camp)["trials"] == 2
    camp2 = _campaign(s, title="retry budget", budgets=CP.Budgets(max_trials=4))
    orig = RN.purged_walk_forward

    def crash(*a, **k):
        raise KeyboardInterrupt("simulated crash during selection")
    monkeypatch.setattr(RN, "purged_walk_forward", crash)
    with pytest.raises(KeyboardInterrupt):
        _run(s, camp2, _script({**_first_proposal(), "grid": [{"top_k": 4}, {"top_k": 5}]}))
    monkeypatch.setattr(RN, "purged_walk_forward", orig)
    assert CP.usage(s, camp2)["trials"] == 2
    s.close()
    s = Store.open(path)
    rep, _ = _run(s, camp2)
    assert CP.usage(s, camp2)["trials"] == 2 <= camp2.budgets.max_trials       # the retry would need 3; 2 remain
    assert rep.stop_reason.startswith("BUDGET_TRIALS") and rep.iterations[0].outcome == "NOT_RUN"
    m = MEM.heads(s, camp2.campaign_id)[0]                                   # the stopped iteration still has memory
    assert m.outcome == "NOT_RUN" and "not run" in m.observation.statements[0] and MEM.verify(s) == []
    s.close()


# 6 ----------------------------------------------------------------------------------------------------------------
def test_a_forged_version_that_changes_the_outcome_is_detected_and_never_retrieved(fresh):
    s = fresh
    camp = _campaign(s)
    _run(s, camp)
    m = MEM.heads(s, camp.campaign_id)[0]
    assert m.outcome == "FAILED_CHECKS"
    last = MEM.chain(s)[-1]
    forged = m.model_copy(update={"memory_id": "mem_forged", "version": 2, "supersedes": m.memory_id, "seq": last.seq + 1,
                                  "prev_hash": last.digest(), "outcome": "PASSED_CHECKS", "trial_ids": []})
    with s.tx():
        s.put(forged, id_field="memory_id")
    problems = MEM.verify(s)
    assert any("outcome differs" in p for p in problems) and any("trial_ids differs" in p for p in problems)
    pk = EV.build_packet(s, _campaign(s, title="later reader"), 1)
    assert pk.excluded.get("integrity_failed") == 1 and "mem:mem_forged" not in {i.item_id for i in pk.items}


# 7 ----------------------------------------------------------------------------------------------------------------
def test_the_deflated_sharpe_test_ignores_variants_whose_windows_end_after_the_research_end(base, tmp_path):
    dsr = []
    for k, change_later_prices in enumerate((False, True)):
        s = Store.open(_copy(base, tmp_path / f"db{k}.sqlite"))
        try:
            later = _campaign(s, title="sees more", final_sessions=30)
            narrow_end = market_sessions(s, origins=[DEMO])[-61]
            if change_later_prices:                                         # prices only after the narrow campaign's end
                cols = ("security_id, session, open, high, low, close, volume, value_traded, trades, currency, adjusted, "
                        "origin, observation_id, available_at, recorded_at, verification, version")
                s.conn.execute(f"INSERT INTO price_bars({cols}) SELECT security_id, session, open, high, low, "
                               f"CAST(close AS REAL) * (1 + 0.03 * (CAST(substr(session, 9, 2) AS INTEGER) % 5 - 2)), "
                               f"volume, value_traded, trades, currency, adjusted, origin, observation_id, available_at, "
                               f"recorded_at, verification, version + 1 FROM price_bars WHERE session > ?",
                               (narrow_end.isoformat(),))
            _run(s, later)
            narrow = _campaign(s, title="earlier boundary", final_sessions=60)
            assert narrow.policy.research_end == narrow_end
            _run(s, narrow, _script({**_first_proposal(), "expr": {**_first_proposal()["expr"], "window": 10}}))
            dsr.append(_sel(s, CP.proposals(s, narrow.campaign_id)[0]).metrics["dsr"])
        finally:
            s.close()
    assert dsr[0] is not None and dsr[0] == dsr[1]                         # nothing after the research end shapes it


# 8 ----------------------------------------------------------------------------------------------------------------
def test_a_real_model_consulted_on_real_data_prevents_an_untouched_claim(fresh):
    s = fresh
    demo_camp = _campaign(s)
    real = demo_camp.model_copy(update={"campaign_id": "cmp_real_test", "origin": C.Origin.REAL})
    with s.tx():
        s.put(real, id_field="campaign_id")
    # selection-provenance/1 (2026-10-08): without a record of how the idea was chosen outside the application, a REAL
    # final period cannot be called untouched; with a clean record and no exposure it can, until a real model is asked
    assert CP.final_test_status(s, real)["status"] == "CANNOT_ESTABLISH"
    from egxlab.research import provenance as PV
    PV.record(s, subject_kind="campaign", subject_id=real.campaign_id, origin=C.Origin.REAL, idea_source="OWNER",
              hypothesis_ai="NONE", features_ai="NONE", parameters_ai="NONE", exposures_complete=True,
              evidence_refs=["owner note"], statement="owner idea; no AI selection", recorded_by="Owner",
              recorded_at=datetime(2026, 10, 7, tzinfo=timezone.utc))
    assert CP.final_test_status(s, real)["status"] == "UNTOUCHED"           # no REAL records exposed it
    call = CP.ModelCallRecord(call_id="mcl_t", campaign_id="cmp_real_test", iteration=1, role=loop.RESEARCHER, attempt=1,
                              provider="anthropic", model="claude-x", status="OK", input_digest="d",
                              at=datetime(2026, 10, 7, tzinfo=timezone.utc), origin=C.Origin.REAL)
    with s.tx():
        s.put(call, id_field="call_id")
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and st["reasons"][0].startswith("MODEL_KNOWLEDGE: anthropic:claude-x")
    assert CP.final_test_status(s, demo_camp)["status"] == "UNTOUCHED"     # fictional demo data cannot be known


# 9, 10 ------------------------------------------------------------------------------------------------------------
def test_malformed_legacy_formulas_and_holdout_metric_keys_are_excluded(fresh):
    s = fresh
    camp = _campaign(s)
    end = camp.policy.research_end
    cal = market_sessions(s, origins=[DEMO])
    bad = C.Hypothesis(hypothesis_id="hyp_t_bad", family="legacy", title="old", sources=[], rationale="r", universe="u",
                       inputs=[], formula={"expr": {"name": "momentum"}}, horizon_sessions=5, rebalance="5", entry_exit="e",
                       costs="c", constraints="k", benchmark="b", failure_conditions="f", trial_budget=1,
                       created_at=datetime(2025, 1, 1, tzinfo=timezone.utc), created_by="owner", origin=DEMO)
    REG.register_hypothesis(s, bad)
    REG.record_trial(s, _manual_trial("t_bad", {"kind": "setup"}, {}, config={"stage": "setup"}))
    REG.record_trial(s, _manual_trial("t_ho", {"research": [cal[0].isoformat(), end.isoformat(), 0]},
                                      {"net_mean": 0.001, "holdout_net_mean": 0.0123}))
    pk = EV.build_packet(s, camp, 1)
    assert pk.excluded == {"read_final_holdout": 1, "unrepresentable": 1}
    assert "0.0123" not in EV.render_packet(pk)
    assert any(r.startswith("HOLDOUT_READ") and "t_ho" in r for r in CP.final_test_status(s, camp)["reasons"])
    rep, _ = _run(s, camp)                                                  # the loop still runs on this origin
    assert rep.iterations[0].proposal_status == "ACCEPTED"


# 11 ---------------------------------------------------------------------------------------------------------------
def test_both_sides_of_a_conflict_are_shown_even_at_the_packet_limit(fresh):
    s = fresh
    camp = _campaign(s)
    end = camp.policy.research_end.isoformat()
    first = market_sessions(s, origins=[DEMO])[0].isoformat()
    mom = {"expr": op("ts_return", field("close"), window=20)}
    other = {"expr": op("ts_std", field("close"), window=20)}
    for tid, formula, passed in (("t_a_fail", mom, False), ("t_c_other", other, False), ("t_d_other", other, False),
                                 ("t_z_pass", {"expr": op("ts_return", field("close"), window=40)}, True)):
        h = C.Hypothesis(hypothesis_id=f"hyp_{tid}", family=f"fam_{tid}", title=tid, sources=[], rationale="r",
                         universe="u", inputs=[], formula=formula, horizon_sessions=5, rebalance="5", entry_exit="e",
                         costs="c", constraints="k", benchmark="b", failure_conditions="f", trial_budget=1,
                         created_at=datetime(2025, 1, 1, tzinfo=timezone.utc), created_by="owner", origin=DEMO)
        REG.register_hypothesis(s, h)
        t = _manual_trial(tid, {"research": [first, end, 0]}, {"net_mean": 0.001 if passed else -0.001,
                                                                 "gate_net_mean_ci_low": 1.0 if passed else 0.0},
                          config={"stage": "walk_forward_selection", "variants": [{"top_k": 2}]})
        REG.record_trial(s, t.model_copy(update={"status": C.TrialStatus.SUCCEEDED if passed else C.TrialStatus.FAILED}))
    pk = EV.build_packet(s, camp, 1, max_items=3)                            # 2 result items + 1 source
    ids = {i.item_id for i in pk.items}
    assert {"run:t_a_fail", "run:t_z_pass"} <= ids
    a = next(i for i in pk.items if i.item_id == "run:t_a_fail")
    assert a.conflicts_with == ["run:t_z_pass"]
