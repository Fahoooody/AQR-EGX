"""daily-lane/2 runs the evaluated execution definition exactly as the continuous replay evaluated it (DR-009 section 9),
the scoped deployment check refuses changed rules, costs or identity, and legacy evidence is never upgraded.

The paper account is driven one daily run at a time (the real path: ``pipeline.definition_paper_step``), with partial
fills carried across runs, a confirmed dividend's entitlement and payment, and two decision intervals; after every run
its ledger must equal the research book's (``research.continuous.run_continuous``) up to that session. FIXTURE/DEMO data
only; no REAL record, approval or holding is touched, and nothing is sent to a broker."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import numpy as np
import pytest

from egxlab import contracts as C
from egxlab import marketdata as md
from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.execution import fees as F
from egxlab.execution.rules import RuleBook
from egxlab.features.spec import expr_from_formula
from egxlab.ingest.demo import build_demo
from egxlab.ledger import writer as lw
from egxlab.ledger.book import SettlementPolicy
from egxlab.research import continuous as CR
from egxlab.research import registry as REG
from egxlab.research import runner as RN
from egxlab.research import strategy_binding as SB
from egxlab.research import workflow
from tests.evidence_helpers import AT, GOOD, bound_packet, hypothesis
from tests.invariants.test_continuous_replay import CFG, PARAMS, S, X, dividend, make_store

pytestmark = pytest.mark.invariant
STATEMENT = "I approve this version for paper use"
R3 = {**PARAMS, "rebalance": 3}
CAND = DEF.definition({"op": "neg", "args": [{"field": "close"}]}, R3, CFG, "FIXTURE")


def _ledger(events):
    keep = (C.LedgerEventType.BUY_FILL, C.LedgerEventType.SELL_FILL, C.LedgerEventType.DIVIDEND_ENTITLEMENT,
            C.LedgerEventType.DIVIDEND_PAYMENT, C.LedgerEventType.SHARE_ADJUSTMENT)
    return [(e.event_date, e.event_type.value, e.security_id, e.quantity, e.price, e.fees, e.amount,
             e.reference_id if e.event_type in (C.LedgerEventType.BUY_FILL, C.LedgerEventType.SELL_FILL) else None)
            for e in events if e.event_type in keep]


def test_the_daily_paper_account_follows_the_continuous_replay_run_by_run(tmp_path, monkeypatch):
    # X 10.00 then 9.50 from session 7 (volume 500: 50 a session), no X bar on session 5 (the first order waits a
    # session), a VERIFIED EGP 0.50 dividend ex 7 paid 9; rebalance 3
    x = {i: (10, 500) for i in range(7)} | {i: (D("9.50"), 500) for i in range(7, 12)}
    p = make_store(tmp_path / "lane2.sqlite", monkeypatch, x=x, sessions=range(0, 12), actions=[dividend(X, S[7], S[9])],
                   x_missing=(5,), settle=2)
    sched = CR.SelectionSchedule((CAND,), CR.expand_decisions([CAND], S, [(S[4], 0)], S[10]), S[10], CR.FIXED_RULE)
    assert [d.session for d in sched.decisions] == [S[4], S[7]]              # an uninterrupted cadence of 3 sessions
    with Store.open_readonly(p) as ro:
        research = CR.run_continuous(ro, CFG, sched)
    assert research.rejections and research.cancellations == [] and not research.withheld

    settings = load_settings(home=tmp_path / "home", mode="demo")
    approval = SimpleNamespace(approval_id="apr_lane2_test",
                               strategy_spec={"execution_definition": CAND, "execution": {"initial_cash": "10000"}})
    with Store.open(p) as st:
        rb = RuleBook(st.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE})
        bars = md.bars_asof(st, None, origins=[C.Origin.FIXTURE])
        account = pipeline.definition_account(approval)
        for k in range(4, 11):                                             # one daily run per session, 4 to 10
            as_of = S[k]
            # forward use: only the sessions up to the run are known (settlement T+2 runs past them, review H1)
            cal = sorted(s for s in set(bars["session"]) if s <= as_of)
            pol = SettlementPolicy.from_rulebook(rb, cal)
            prices = {sec: D(str(v)) for sec, v in bars[bars["session"] == as_of].set_index("security_id")["close"].items()}
            out = pipeline.definition_paper_step(st, settings, approval, rb, pol, cal, as_of,
                                                 DEF.decision_cutoff(as_of) + timedelta(hours=9), C.Origin.FIXTURE,
                                                 prices, cost_model=F.cost_model("owner-flat-egp2", rb))
            assert not (out["withheld"] or out["history_changed"] or out["refused"]), out
            paper = _ledger(lw.events(st, C.Lane.PAPER, account))
            assert paper == [e for e in _ledger(research.events) if e[0] <= as_of], as_of
            book = pipeline.rebuild(lw.events(st, C.Lane.PAPER, account), as_of, pol)
            assert (book.shares, book.cash_settled) == (research.states[as_of]["shares"],
                                                        research.states[as_of]["cash_settled"]), as_of
            assert out["decision_today"] == (k in (4, 7, 10))
            # an order is rejected only when its interval ends (sessions 7 and 10), with the research replay's reason;
            # a run inside an interval rejects nothing (its orders are still live)
            ended = {7: S[4], 10: S[7]}.get(k)
            assert out["rejections"] == [f"{oid}: {why}" for oid, why in research.rejections
                                         if ended and oid.startswith(f"{ended}:")], as_of
        decs = sorted((d for d in st.query(DEF.DefinitionDecision) if d.account_id == account), key=lambda d: d.session)
    assert [d.session for d in decs] == [S[4], S[7], S[10]]
    for d, r in zip(decs, research.decisions):                               # same decisions: targets, equity, orders
        assert (d.session, d.ranked, d.equity, [o["order_id"] for o in d.orders]) == \
            (r["session"], r["ranked"], r["equity"], r["orders"])
    # the first order waited out session 5, then carried as one order ID with one fee; the dividend on the 50 shares
    # held at ex 7's open was booked at 7 and credited at 9
    fills = [e for e in research.fills if e.reference_id == f"{S[4]}:{X}:B"]
    assert [(e.event_date, e.quantity) for e in fills] == [(S[6], D(50)), (S[7], D(50))]
    assert sum(e.fees for e in fills) == D("2.00")
    assert [(e.event_date, e.amount) for e in research.events if e.event_type in (
        C.LedgerEventType.DIVIDEND_ENTITLEMENT, C.LedgerEventType.DIVIDEND_PAYMENT)] == [(S[7], D("25.00")), (S[9], D("25.00"))]
    assert any(oid == f"{S[4]}:{X}:B" for oid, _ in research.rejections)       # its remainder ended with the interval


def test_deployment_compares_only_the_scoped_inputs(tmp_path, monkeypatch):
    p = make_store(tmp_path / "dep.sqlite", monkeypatch)
    with Store.open(p) as st:
        rb = RuleBook(st.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE})
        ev = DEF.rules_in_force(rb, S[9], DEF.scope_context(CAND), cost_profile="owner-flat-egp2")
        assert ev["COST_PROFILE"].startswith("owner-flat-egp2@") and "COMMISSION" not in ev   # a flat profile reads none
        ok = dict(origin=C.Origin.FIXTURE, cost_profile="owner-flat-egp2", broker=None, plan=None, rulebook=rb, on_date=S[9])
        assert DEF.deployment_problems(CAND, ev, **ok) == []
        # unrelated later records (a commission rule) change nothing the deployment uses
        st.put(C.MarketRuleVersion(rule_id="fx_comm", rule_type=C.RuleType.COMMISSION, scope="EGX", value={"rate": "0.01"},
                                   effective_from=date(2026, 3, 5), origin=C.Origin.FIXTURE, notes="FIXTURE"))
        rb2 = RuleBook(st.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE})
        assert DEF.deployment_problems(CAND, ev, **{**ok, "rulebook": rb2}) == []
        # a new lot-size version in force on the decision date is a different execution definition
        st.put(C.MarketRuleVersion(rule_id="fx_lot_v2", rule_type=C.RuleType.LOT_SIZE, scope="EGX", value={"lot": 10},
                                   effective_from=date(2026, 3, 5), origin=C.Origin.FIXTURE, notes="FIXTURE"))
        rb3 = RuleBook(st.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE})
    codes = lambda probs: {x.split(":", 1)[0] for x in probs}  # noqa: E731
    assert codes(DEF.deployment_problems(CAND, ev, **{**ok, "rulebook": rb3})) == {"EXECUTION_RULES_CHANGED"}
    assert DEF.deployment_problems(CAND, ev, **{**ok, "rulebook": rb3, "on_date": S[3]}) == []   # not yet in force
    assert codes(DEF.deployment_problems(CAND, ev, **{**ok, "cost_profile": "broker-schedule"})) == \
        {"DEPLOYMENT_COST_PROFILE_MISMATCH"}
    assert codes(DEF.deployment_problems(CAND, ev, **{**ok, "origin": C.Origin.REAL})) == {"DEPLOYMENT_ORIGIN_MISMATCH"}
    assert codes(DEF.deployment_problems(CAND, ev, **{**ok, "broker": "thndr"})) == {"DEPLOYMENT_BROKER_MISMATCH"}
    stale = {**CAND, "execution": {**CAND["execution"], "knowledge": "available"}}
    assert codes(DEF.deployment_problems(stale, ev, **ok)) == {"DEPLOYMENT_KNOWLEDGE_MISMATCH"}


# ------------------------------------------------------------------ evidence binding of continuous trials
def continuous_trial(s: Store, h: C.Hypothesis, body: dict, rules: dict, *, other: dict | None = None,
                     metrics: dict | None = None, candidates: list[dict] | None = None) -> C.TrialRecord:
    """Runner-shaped ``continuous_candidate`` and ``continuous_policy`` trials (as ``run_hypothesis`` writes them with
    ``continuous: true``); ``other`` is an earlier candidate on the same basis (the second comparable Sharpe)."""
    REG.register_hypothesis(s, h)
    run_cfg = {k: v for k, v in {**RN.DEFAULT_CONFIG, "origin": h.origin.value, "allow_rule_origins": ["FIXTURE", "DEMO"]}.items()
               if k not in ("grid", "params")}
    basis = {"version": CR.CONTINUOUS_VERSION, "first_decision": "2020-06-01", "end": "2020-12-30", "data_hash": "data-hash-test",
             "initial_cash": "1000000", "cadence": CR.CADENCE_RULE}
    common = {**run_cfg, "formula": h.formula, "basis": basis, "basis_hash": C.content_hash(basis)}
    split = {"kind": "continuous_replay", "basis": basis, "research": ["2020-01-02", "2020-12-30", 250]}
    context = SB.comparison_context(      # as run_hypothesis records it (comparison-context/1), synthetic evidence
        origin=h.origin.value, cfg=common, data_hash="data-hash-test", code_revision="test", rule_versions=[],
        universe_version="u", research=split["research"],
        evidence={"availability_sha256": "a" * 64, "calendar_sha256": "c" * 64, "actions_sha256": "d" * 64,
                  "cost_identity": DEF.cost_identity(common["cost_profile"])})
    common.update(comparison_context=context, comparison_context_hash=C.content_hash(context))

    def put(cfg, status, met):
        n = REG.next_trial_number(s, h.family)
        t = C.TrialRecord(trial_id=f"tr_{C.content_hash([h.family, n, h.hypothesis_id])[:24]}", hypothesis_id=h.hypothesis_id,
                          family=h.family, trial_number=n, config=cfg, config_hash=C.content_hash(cfg), code_revision="test",
                          data_hash="data-hash-test", universe_version="u", rule_versions=[], seed=1, split_spec=split,
                          status=status, metrics=met, started_at=AT, finished_at=AT, origin=h.origin)
        REG.record_trial(s, t)
        return t

    cands = candidates or [body]
    comparable = []
    if other is not None:
        comparable.append(put({"stage": "continuous_candidate", "candidate": 0, "definition": other,
                               "definition_id": DEF.definition_id(other), **common}, C.TrialStatus.SUCCEEDED,
                              {"sharpe": 0.04}).trial_id)
    ids = [put({"stage": "continuous_candidate", "candidate": i, "definition": c, "definition_id": DEF.definition_id(c),
                **common}, C.TrialStatus.SUCCEEDED, {"sharpe": 0.06 + 0.01 * i}).trial_id for i, c in enumerate(cands)]
    sched = CR.SelectionSchedule(tuple(cands), (CR.Decision(0, date(2020, 6, 1), len(cands) - 1),), date(2020, 12, 30),
                                 CR.FIXED_RULE if len(cands) == 1 else CR.SELECTION_RULE, (),
                                 ({"fold": 0, "session": "2020-06-01", "active": len(cands) - 1, "scores": None,
                                   "reasons": []},))
    n = REG.next_trial_number(s, h.family)
    sharpes = ([0.04] if other is not None else []) + [0.06 + 0.01 * i for i in range(len(cands))]
    m = {**GOOD, "n_trials_family": float(n), "n_trials_search": float(n), "n_trial_sharpes": float(len(sharpes)),
         "var_trial_sharpes": float(np.var(sharpes, ddof=1)), "var_trial_sharpes_unavailable": 0.0, **(metrics or {})}
    cfg = {"stage": "continuous_policy", "candidates": cands, "candidate_trial_ids": ids, **common,
           "gate_spec": REG.GateSpec(gate_spec_id="default", origin=h.origin).model_dump(mode="json"), "variant_trial_ids": [],
           "unit": sched.unit, "selection_rule": sched.selection, "schedule": sched.body(), "schedule_hash": sched.schedule_hash,
           "rules_in_force": rules, "comparable_trial_ids": sorted(comparable + ids)}
    return put(cfg, C.TrialStatus.SUCCEEDED, m)


def test_a_continuous_fixed_candidate_runs_in_daily_lane_2_end_to_end(tmp_path, monkeypatch):
    settings = load_settings(home=tmp_path / "demo", mode="demo")
    monkeypatch.setattr(md, "utcnow", lambda: datetime(2019, 1, 1, tzinfo=timezone.utc))   # bars known before decisions
    with Store.open(settings.db_path) as s:
        build_demo(s, sessions=200)
    monkeypatch.undo()
    h = hypothesis("h_cont", origin=C.Origin.DEMO, family="fam_cont")
    expr = expr_from_formula(h.formula)
    run_cfg = {**RN.DEFAULT_CONFIG, "origin": "DEMO", "allow_rule_origins": ["FIXTURE", "DEMO"]}
    body = DEF.definition(expr, {**RN.DEFAULT_PARAMS, "rebalance": 3}, run_cfg, "DEMO")
    other = DEF.definition(expr, {**RN.DEFAULT_PARAMS, "rebalance": 3, "top_k": 5}, run_cfg, "DEMO")
    with Store.open(settings.db_path) as s:
        cal = sorted(set(md.bars_asof(s, None, origins=[C.Origin.DEMO])["session"]))
        rules = DEF.rules_in_force(pipeline.rulebook_for(s, "demo"), cal[-1], DEF.scope_context(body),
                                   cost_profile="owner-flat-egp2")
        t = continuous_trial(s, h, body, rules, other=other)
        packet, binding = workflow.package_selection(s, h, t, holdout_accesses=[])
        workflow.record_selection_status(s, h, packet, binding)
        assert binding.evaluation_unit == "FIXED_CANDIDATE" and binding.approvable, binding.blocking
        assert packet.strategy_spec["execution_definition"] == body and binding.daily_lane["version"] == SB.DAILY_LANE_V2
        REG.approve(s, packet.packet_id, approved_by="Owner", statement=STATEMENT)
        lw.LedgerWriter(s).append(C.LedgerEvent(           # the DEMO owner's cash, so the proposal has something to size
            event_id="demo_owner_cash", lane=C.Lane.ACTUAL, account_id=settings.account_id,
            event_type=C.LedgerEventType.CASH_DEPOSIT, event_date=cal[0], recorded_at=datetime(2019, 1, 1, tzinfo=timezone.utc),
            amount=D("100000"), origin=C.Origin.DEMO))
        reports = [pipeline.run_daily(s, settings, as_of=d).report.body for d in cal[-4:]]
        account = pipeline.definition_account(REG.active_approval(s))
        decs = sorted((d.session for d in s.query(DEF.DefinitionDecision) if d.account_id == account))
    for rep in reports:
        flags = rep["coverage"]["flags"]
        assert not any(f.startswith("STRATEGY_REFUSED") for f in flags), flags
        assert "RISK_OVERLAY_NOT_APPLIED" in " ".join(flags) and rep["paper"]["lane"] == "daily-lane/2"
    assert decs == [cal[-4], cal[-1]]                                          # every 3 sessions
    assert reports[0]["proposal"]["method"] == DEF.DEFINITION_VERSION and reports[0]["proposal"]["positions"]
    assert reports[1]["proposal"]["blocked"][0].startswith("REBALANCE_NOT_DUE")
    # changed market rules after evaluation: the same approval is refused with the scoped reason
    with Store.open(settings.db_path) as s:
        s.put(C.MarketRuleVersion(rule_id="fx_lot_changed", rule_type=C.RuleType.LOT_SIZE, scope="EGX", value={"lot": 100},
                                  effective_from=cal[-1], origin=C.Origin.FIXTURE, notes="FIXTURE"))
        rep = pipeline.run_daily(s, settings, as_of=cal[-1], force_new_run=True).report.body
    assert any(f.startswith("STRATEGY_REFUSED") and "EXECUTION_RULES_CHANGED" in f for f in rep["coverage"]["flags"])
    assert rep["paper"] is None and rep["proposal"] is None


def test_an_adaptive_continuous_policy_is_evidence_but_not_deployable(store):
    h = hypothesis("h_ad", family="fam_ad")
    expr = expr_from_formula(h.formula)
    run_cfg = {**RN.DEFAULT_CONFIG, "origin": "FIXTURE", "allow_rule_origins": ["FIXTURE", "DEMO"]}
    a = DEF.definition(expr, RN.DEFAULT_PARAMS, run_cfg, "FIXTURE")
    b = DEF.definition(expr, {**RN.DEFAULT_PARAMS, "top_k": 5}, run_cfg, "FIXTURE")
    t = continuous_trial(store, h, a, {"LOT_SIZE": "x"}, candidates=[a, b])
    packet, binding = workflow.package_selection(store, h, t, holdout_accesses=[])
    assert binding.evaluation_unit == "ADAPTIVE_POLICY" and not binding.approvable
    assert binding.blocking[0].startswith("EVALUATION_UNIT_NOT_APPROVABLE: ADAPTIVE_POLICY")
    assert not SB.daily_lane_support(packet.strategy_spec)["supported"]
    with pytest.raises(REG.ApprovalRefused, match="EVALUATION_UNIT_NOT_APPROVABLE"):
        REG.approve(store, packet.packet_id, approved_by="Owner", statement=STATEMENT)


def test_legacy_evidence_is_never_upgraded_to_daily_lane_2(store):
    """Control: a legacy fixed-candidate packet stays daily-lane/1 (refused for the daily lane), and a packet that adds an
    execution definition to legacy evidence is a specification mismatch, not a daily-lane/2 strategy."""
    legacy = bound_packet(store)
    assert "execution_definition" not in legacy.strategy_spec
    sup = SB.daily_lane_support(legacy.strategy_spec)
    assert sup["version"] == SB.DAILY_LANE_VERSION and not sup["supported"]
    spec = legacy.strategy_spec
    forged_spec = {**spec, "execution_definition": DEF.definition(spec["expr"], spec["params"], spec["execution"], "FIXTURE"),
                   "evaluated_rules": {"LOT_SIZE": "x"}}
    assert SB.daily_lane_support(forged_spec)["version"] == SB.DAILY_LANE_V2       # it would select the new lane ...
    h = store.get(C.Hypothesis, legacy.hypothesis_id)
    sel = store.get(C.TrialRecord, store.get(SB.EvidenceBinding, spec["evidence_binding_id"]).selection_trial_id)
    forged = REG.build_packet(store, hypothesis=h, strategy_version=legacy.strategy_version + "/forged",
                              strategy_spec=forged_spec, gate_spec=legacy.gate_spec, metrics=dict(sel.metrics),
                              holdout_accesses=[], input_hashes=dict(legacy.input_hashes), origin=legacy.origin)
    problems = SB.verify_for_approval(store, forged)                           # ... but its evidence never was continuous
    assert any(p.startswith("STRATEGY_SPEC_MISMATCH") and "execution_definition" in p for p in problems)
    with pytest.raises(REG.ApprovalRefused, match="STRATEGY_SPEC_MISMATCH"):
        REG.approve(store, forged.packet_id, approved_by="Owner", statement=STATEMENT)
