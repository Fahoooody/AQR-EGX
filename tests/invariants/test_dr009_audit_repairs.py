"""Repairs of the independent audit of 2423501 (DR-009 residual boundaries F1-F3), each failing before its repair.

F1: uncertainty withheld in any re-derived paper interval stops the whole daily-lane/2 account before any new write.
F2: only trials evaluated in the same comparison context (`comparison-context/1`) supply the comparable Sharpe spread,
    in the runner and in approval verification alike; raw search counts stay complete.
F3: the owner's daily-lane/2 proposal keeps the evaluated value targets but shows only funded quantities as executable,
    from one shared settled-cash budget (the evaluated replay's limit; the targets already leave the declared reserve);
    the rest is conditional, with the reason.
The independent review of these repairs added F2-1 (only actions dated in the window), F2-2 (config_hash re-checked) and
F3-1 (the reserve is not subtracted twice).

FIXTURE/DEMO data in temporary stores only; nothing is sent to a broker and no market or model request is made."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal as D

import pytest

from egxlab import contracts as C
from egxlab import marketdata as md
from egxlab import pipeline
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.execution import fees as F
from egxlab.execution.rules import RuleBook
from egxlab.ingest.demo import build_demo
from egxlab.ledger.book import BookState, PendingFlow
from egxlab.research import runner as RN
from egxlab.research import strategy_binding as SB
from tests.invariants.test_continuous_replay import CFG, PARAMS, REC0, S, X, Y, dividend, make_store
from tests.invariants.test_continuous_review_regressions import Lane, cand
from tests.invariants.test_research_trials_complete import CFG as RCFG, hyp

pytestmark = pytest.mark.invariant


def rules_for(st, body):
    rb = RuleBook(st.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE})
    return rb, DEF.rules_in_force(rb, S[4], DEF.scope_context(body), cost_profile="owner-flat-egp2")


def n_decisions(st, lane):
    return len([d for d in st.query(DEF.DefinitionDecision) if d.account_id == lane.account])


# ------------------------------------------------------------------ F1
def test_f1_uncertainty_in_an_earlier_interval_stops_the_whole_account_and_a_retry(tmp_path, monkeypatch):
    p = make_store(tmp_path / "f1.sqlite", monkeypatch, x={i: (10, 500) for i in range(12)}, sessions=range(12))
    body = cand(3)
    with Store.open(p) as st:
        _, rules = rules_for(st, body)
        lane = Lane(tmp_path, body, rules)
        for k in (4, 7, 10):
            assert not lane.run(st, k)["withheld"]
        before, decided = lane.ledger(st), n_decisions(st, lane)
        st.put(dividend(X, S[6], S[7], verification=C.Verification.UNVERIFIED))    # recorded late, first interval
        for _ in range(2):                                                        # the run and a retry
            out = lane.run(st, 11)
            assert any(w.startswith("DIVIDEND_UNCONFIRMED") for w in out["withheld"]), out
            assert out["fills_appended"] == 0 and out["decided"] == [] and not out["decision_today"]
            assert lane.ledger(st) == before and n_decisions(st, lane) == decided   # no new financial write


def test_f1_uncertainty_in_the_current_interval_writes_nothing_new(tmp_path, monkeypatch):
    p = make_store(tmp_path / "f1b.sqlite", monkeypatch, x={i: (10, 500) for i in range(12)}, sessions=range(12))
    body = cand(3)
    with Store.open(p) as st:
        _, rules = rules_for(st, body)
        lane = Lane(tmp_path, body, rules)
        for k in range(4, 9):                                                     # decisions at 4 and 7; 8 processed
            assert not lane.run(st, k)["withheld"]
        before, decided = lane.ledger(st), n_decisions(st, lane)
        st.put(dividend(X, S[9], S[10], verification=C.Verification.UNVERIFIED))  # ex 9: inside the open interval
        out = lane.run(st, 9)
        assert any(w.startswith("DIVIDEND_UNCONFIRMED") for w in out["withheld"])
        assert out["fills_appended"] == 0 and lane.ledger(st) == before            # session 9's fill is not written
        out = lane.run(st, 10)                                                    # a later run does not clear it
        assert out["withheld"] and out["decided"] == [] and lane.ledger(st) == before
        assert n_decisions(st, lane) == decided


def test_f1_a_clean_account_keeps_running(tmp_path, monkeypatch):
    p = make_store(tmp_path / "f1c.sqlite", monkeypatch, x={i: (10, 500) for i in range(12)}, sessions=range(12))
    body = cand(3)
    with Store.open(p) as st:
        _, rules = rules_for(st, body)
        lane = Lane(tmp_path, body, rules)
        outs = [lane.run(st, k) for k in range(4, 12)]
    assert not any(o["withheld"] or o["history_changed"] or o["refused"] for o in outs)
    assert [o["decided"] for o in outs if o["decided"]] == [[S[4].isoformat()], [S[7].isoformat()], [S[10].isoformat()]]
    assert sum(o["fills_appended"] for o in outs) > 0


# ------------------------------------------------------------------ F2
@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    p = tmp_path_factory.mktemp("f2") / "demo.sqlite"
    mp = pytest.MonkeyPatch()
    mp.setattr(md, "utcnow", lambda: REC0.replace(year=2019))
    with Store.open(p) as st:
        build_demo(st, sessions=260)
    mp.undo()
    with Store.open_readonly(p) as ro:
        cal = sorted(set(md.bars_asof(ro, None, origins=[C.Origin.DEMO])["session"]))
    return p, {**RCFG, "continuous": True, "research_end": cal[150].isoformat()}


def _two_runs(demo, tmp_path, second: dict, first: dict | None = None, code=("test", "test"), between=None):
    path, config = demo
    copy = tmp_path / "data.sqlite"
    copy.write_bytes(path.read_bytes())
    with Store.open(tmp_path / "trials.sqlite") as w:
        with Store.open_readonly(copy) as ro:
            a = RN.run_hypothesis(ro, w, hyp(), config={**config, "grid": [{"top_k": 2}], **(first or {})}, seed=3,
                                  code_revision=code[0])
        if between:
            with Store.open(copy) as st:
                between(st)
        with Store.open_readonly(copy) as ro:
            b = RN.run_hypothesis(ro, w, hyp(), config={**config, "grid": [{"top_k": 3}], **second}, seed=3,
                                  code_revision=code[1])
        t = b.continuous
        assert t is not None and t.status != C.TrialStatus.ERROR, t.error if t else b.notes
        stored = {x.trial_id: x for x in w.query(C.TrialRecord)}
        return a.continuous, t, stored, SB.supporting_trial_problems(w, t)


def _clocks(t, stored):
    return [stored[i].config["knowledge"] for i in t.config["comparable_trial_ids"]]


def test_f2_a_spread_never_mixes_information_clocks(demo, tmp_path):
    """The audit's case: `available` then `recorded`. Only the recorded candidate is comparable, so D1 withholds."""
    first, t, stored, problems = _two_runs(demo, tmp_path, {"knowledge": "recorded"}, {"knowledge": "available"})
    assert first.config["basis_hash"] == t.config["basis_hash"]           # the old basis alone could not tell them apart
    assert first.config["comparison_context_hash"] != t.config["comparison_context_hash"]
    assert _clocks(t, stored) == ["recorded"] and t.metrics["n_trial_sharpes"] == 1 and t.metrics.get("dsr") is None
    assert t.metrics["n_trials_family"] == t.trial_number                  # raw attempts still count every trial
    assert problems == []                                                  # the verifier agrees with the runner


def test_f2_honest_candidates_in_one_context_are_comparable(demo, tmp_path):
    first, t, stored, problems = _two_runs(demo, tmp_path, {})
    assert first.config["comparison_context"] == t.config["comparison_context"]
    assert t.metrics["n_trial_sharpes"] == 2 and t.metrics.get("var_trial_sharpes") is not None and problems == []


@pytest.mark.parametrize("change", ["code", "rules", "broker"])
def test_f2_a_changed_code_rule_or_cost_context_is_not_comparable(demo, tmp_path, change):
    kw = {"code": ("test", "test2")} if change == "code" else {}
    if change == "rules":     # a new rule record of an allowed origin changes the rule evidence (context manifest)
        kw["between"] = lambda st: st.put(C.MarketRuleVersion(
            rule_id="fx_extra_tick", rule_type=C.RuleType.TICK_SIZE, scope="EGX", value={"bands": [[None, "0.05"]]},
            effective_from=date(2020, 1, 1), origin=C.Origin.FIXTURE, notes="FIXTURE"))
    second = {"broker": "thndr"} if change == "broker" else {}
    first, t, stored, problems = _two_runs(demo, tmp_path, second, **kw)
    assert first.config["comparison_context_hash"] != t.config["comparison_context_hash"]
    assert t.metrics["n_trial_sharpes"] == 1 and t.metrics.get("dsr") is None and problems == []


@pytest.mark.parametrize("when,comparable", [("after", 2), ("inside", 1)])
def test_f2_only_corporate_actions_dated_in_the_window_change_the_context(demo, tmp_path, when, comparable):
    """Review of the repairs, F2-1: a dividend wholly after the research window cannot affect a replay that stops there,
    so recording it between two honest runs keeps them comparable; one dated inside the window does not."""
    research_end = date.fromisoformat(demo[1]["research_end"])

    def record(st):
        bars = md.bars_asof(st, None, origins=[C.Origin.DEMO])
        cal = sorted(set(bars["session"]))
        i = cal.index(research_end) + (40 if when == "after" else -40)
        st.put(C.CorporateAction(action_id=f"ca_review_{when}", security_id=sorted(set(bars["security_id"]))[0],
                                 action_type=C.CorporateActionType.CASH_DIVIDEND, origin=C.Origin.DEMO,
                                 announced_at=datetime.combine(cal[i - 5], time(12), tzinfo=timezone.utc),
                                 ex_date=cal[i], record_date=cal[i + 1], payment_date=cal[i + 3],
                                 cash_per_share=D("0.10"), verification=C.Verification.VERIFIED))
    first, t, stored, problems = _two_runs(demo, tmp_path, {}, between=record)
    assert t.metrics["n_trial_sharpes"] == comparable and problems == []
    assert (first.config["comparison_context_hash"] == t.config["comparison_context_hash"]) is (comparable == 2)


def test_f2_tampered_or_inconsistent_references_are_refused(demo, tmp_path):
    first, t, stored, _ = _two_runs(demo, tmp_path, {"knowledge": "recorded"}, {"knowledge": "available"})
    with Store.open(tmp_path / "trials.sqlite") as w:
        # a policy that claims the other clock's candidate as comparable
        forged_cfg = {**t.config, "comparable_trial_ids": sorted(first.config["candidate_trial_ids"]
                                                                 + t.config["comparable_trial_ids"])}
        forged = t.model_copy(update={"trial_id": "tr_forged_ref", "config": forged_cfg,
                                      "config_hash": C.content_hash(forged_cfg),
                                      "metrics": {**t.metrics, "n_trial_sharpes": 2.0}})
        problems = SB.supporting_trial_problems(w, forged)
        assert any(p.startswith("COMPARABLE_TRIAL_INVALID") for p in problems)
        assert any(p.startswith("COMPARABLE_SPREAD_MISMATCH") for p in problems)
    # a candidate whose stored context disagrees with its own record is never comparable
    cand_t = stored[t.config["candidate_trial_ids"][0]]
    forged_ctx = {**cand_t.config["comparison_context"], "knowledge": "available"}       # with a matching hash, so
    bad = {**cand_t.config, "comparison_context": forged_ctx,                            # only the record check finds it
           "comparison_context_hash": C.content_hash(forged_ctx)}
    problems = SB.comparison_context_problems(cand_t.model_copy(update={"config": bad}))
    assert any(p.startswith("COMPARISON_CONTEXT_INVALID") and "knowledge" in p for p in problems)
    # a configuration edited after recording, its context left self-consistent, fails its own config_hash (review F2-2)
    edited = cand_t.model_copy(update={"config": {**cand_t.config, "note": "edited in the database"}})
    assert any(p.startswith("COMPARISON_CONTEXT_INVALID") and "config_hash" in p
               for p in SB.comparison_context_problems(edited))
    assert SB.comparison_context_problems(cand_t) == []
    # a trial recorded before comparison-context/1 (no context) is never comparable and never upgraded
    legacy = {k: v for k, v in cand_t.config.items() if not k.startswith("comparison_context")}
    assert any(p.startswith("COMPARISON_CONTEXT_MISSING")
               for p in SB.comparison_context_problems(cand_t.model_copy(update={"config": legacy})))


# ------------------------------------------------------------------ F3
TWO = {**PARAMS, "top_k": 2, "rebalance": 3}


def _proposal(tmp_path, monkeypatch, book, params=TWO):
    p = make_store(tmp_path / "f3.sqlite", monkeypatch)
    body = DEF.definition({"op": "neg", "args": [{"field": "close"}]}, params, CFG, "FIXTURE")
    lane = Lane(tmp_path, body)
    with Store.open(p) as st:
        rb = RuleBook(st.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE})
        return pipeline.definition_proposal(st, lane.approval, {"decision_today": True}, book, S, S[4],
                                            DEF.decision_cutoff(S[4]) + timedelta(hours=1), C.Origin.FIXTURE,
                                            F.cost_model("owner-flat-egp2", rb), rb,
                                            lambda sec: pipeline.trade_context(st, sec, S[4], lane.settings), "prop_f3")


def _book(settled, pending=0):
    b = BookState(cash_settled=D(settled))
    if pending:
        b.pending["sale"] = PendingFlow("sale", S[8], D(pending), X, "sell")
    return b


def _buys(prop):
    return {p.security_id: p for p in prop.positions if p.target_value is not None}


def test_f3_zero_settled_cash_makes_every_target_conditional(tmp_path, monkeypatch):
    prop = _proposal(tmp_path, monkeypatch, _book(0, 10000))       # all wealth is unsettled sale proceeds
    buys = _buys(prop)
    assert {s: (p.target_value, p.funding) for s, p in buys.items()} == {X: (D("5000.00"), "UNFUNDED"),
                                                                        Y: (D("5000.00"), "UNFUNDED")}
    assert all(p.target_qty == p.current_qty and p.est_cost == 0 for p in buys.values())
    assert any(b.startswith("FUNDING") and "settle" in b and S[8].isoformat() in b for b in prop.blocked)


def test_f3_several_buys_share_one_partial_budget(tmp_path, monkeypatch):
    prop = _proposal(tmp_path, monkeypatch, _book(6000, 4000))
    buys = _buys(prop)
    # X first: 10q + 2 <= 5,000 -> 499 (4,992.00); 1,008.00 left: Y 20q + 2 <= 1,008 -> 50 of the 249 targeted
    assert (buys[X].target_qty, buys[X].funding) == (D(499), "FUNDED")
    assert (buys[Y].target_qty, buys[Y].funding, buys[Y].unfunded_value) == (D(50), "PARTLY_FUNDED", D("3998.00"))
    spent = sum((p.est_value + p.est_cost for p in buys.values()), D(0))
    assert spent == D("5994.00") <= D(6000) and any(b.startswith("FUNDING") for b in prop.blocked)


def test_f3_the_reserve_is_left_once_by_the_targets_as_in_the_evaluated_replay(tmp_path, monkeypatch):
    # equity 9,000 (8,100 settled, 900 pending), buffer 10%: the targets are 9,000 x 0.9 / 2 = 4,050 each, so they
    # already leave the 900 reserve. Settled cash pays both (10q + 2 <= 4,050 -> 404; 20q + 2 <= 4,050 -> 202):
    # 8,084 <= 8,100, the limit the evaluated replay applies. Subtracting the reserve a second time (7,200 left) would
    # invent a shortfall that never settles (independent review of the repairs, F3-1).
    prop = _proposal(tmp_path, monkeypatch, _book(8100, 900), {**TWO, "cash_buffer": 0.1})
    buys = _buys(prop)
    spent = sum((p.est_value + p.est_cost for p in buys.values()), D(0))
    assert prop.cash_reserve == D("900.00")
    assert sum((p.target_value for p in buys.values()), D(0)) == D(9000) - prop.cash_reserve
    assert {s: (p.target_qty, p.funding) for s, p in buys.items()} == {X: (D(404), "FUNDED"), Y: (D(202), "FUNDED")}
    assert spent == D("8084.00") <= D(8100) and not prop.blocked


def test_f3_a_funded_proposal_has_no_conditions(tmp_path, monkeypatch):
    prop = _proposal(tmp_path, monkeypatch, _book(10000))
    buys = _buys(prop)
    assert {s: (p.target_qty, p.funding) for s, p in buys.items()} == {X: (D(499), "FUNDED"), Y: (D(249), "FUNDED")}
    assert not prop.blocked


def test_f3_conditional_rows_are_shown_as_suggestions(tmp_path, monkeypatch):
    from egxlab.ui import helpers as H
    prop = _proposal(tmp_path, monkeypatch, _book(0, 10000)).model_dump(mode="json")
    rows = H.proposal_changes(prop)                  # an unfunded target is shown (as conditional), never dropped
    assert {r["security_id"] for r in rows} == {X, Y} and all(r["funding"] == "UNFUNDED" for r in rows)
