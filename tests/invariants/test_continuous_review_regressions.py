"""Regressions for the independent review of the DR-009 implementation (2026-10-09; read-only, requested as Opus): each
case failed, or behaved silently wrong, before its repair. FIXTURE data only; nothing is sent to a broker."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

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
from egxlab.identity import master
from egxlab.ledger import writer as lw
from egxlab.ledger.book import SettlementPolicy
from egxlab.research import continuous as CR
from egxlab.research import strategy_binding as SB
from tests.conftest import fixture_obs
from tests.evidence_helpers import hypothesis
from tests.invariants.test_continuous_daily_lane import continuous_trial
from tests.invariants.test_continuous_replay import (CFG, PARAMS, REC0, S, X, Y, _rules, dividend, make_store, run,
                                                     schedule, split)

pytestmark = pytest.mark.invariant
A = C.CorporateActionType


def act(sec, typ, ex, aid, verification=C.Verification.VERIFIED, **kw):
    return C.CorporateAction(action_id=aid, security_id=sec, action_type=typ, origin=C.Origin.FIXTURE, ex_date=ex,
                             verification=verification, **kw)


def cand(rebalance):
    return DEF.definition({"op": "neg", "args": [{"field": "close"}]}, {**PARAMS, "rebalance": rebalance}, CFG, "FIXTURE")


class Lane:
    """The daily-lane/2 paper account driven run by run, with only the sessions up to each run known (forward use)."""

    def __init__(self, tmp_path, body, evaluated_rules=None):
        self.settings = load_settings(home=tmp_path / "home", mode="demo")
        self.approval = SimpleNamespace(approval_id="apr_review", strategy_spec={
            "execution_definition": body, "execution": {"initial_cash": "10000"}, "evaluated_rules": evaluated_rules or {}})
        self.account = pipeline.definition_account(self.approval)

    def run(self, st, k):
        rb = RuleBook(st.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE})
        bars = md.bars_asof(st, None, origins=[C.Origin.FIXTURE])
        cal = sorted(s for s in set(bars["session"]) if s <= S[k])
        prices = {sec: D(str(v)) for sec, v in bars[bars["session"] == S[k]].set_index("security_id")["close"].items()}
        return pipeline.definition_paper_step(st, self.settings, self.approval, rb, SettlementPolicy.from_rulebook(rb, cal),
                                              cal, S[k], DEF.decision_cutoff(S[k]) + timedelta(hours=9), C.Origin.FIXTURE,
                                              prices, cost_model=F.cost_model("owner-flat-egp2", rb))

    def ledger(self, st):
        return [e.event_id for e in lw.events(st, C.Lane.PAPER, self.account)]


# ------------------------------------------------------------------ H1 / M1 / P7: the paper account never diverges silently
X_SPLIT_PRICES = {i: (10, 500) for i in range(7)} | {i: (5, 1000) for i in range(7, 12)}


@pytest.mark.parametrize("rebalance, runs_before", [(3, range(4, 8)), (5, range(4, 8))])
def test_m1_a_corporate_action_recorded_after_its_session_stops_the_paper_account(tmp_path, monkeypatch, rebalance,
                                                                                  runs_before):
    """rebalance 3: the split's interval had completed (decision at 7); rebalance 5: the interval was still open and the
    unadjusted ex-date fill was stored. Either way the late record must stop the account, not split or double-book."""
    p = make_store(tmp_path / "late.sqlite", monkeypatch, x=X_SPLIT_PRICES, sessions=range(0, 12))
    lane = Lane(tmp_path, cand(rebalance))
    with Store.open(p) as st:
        for k in runs_before:
            assert not lane.run(st, k)["history_changed"]
        before = lane.ledger(st)
        st.put(split(X, S[7]))                                   # recorded after session 7 was processed
        out = lane.run(st, 8)
        assert out["history_changed"] and out["history_changed"][0].startswith("PAPER_HISTORY_CHANGED")
        assert lane.ledger(st) == before and out["decided"] == [] and not out["decision_today"]


def test_p7_a_bar_revised_inside_the_open_interval_stops_with_a_reason_not_an_exception(tmp_path, monkeypatch):
    p = make_store(tmp_path / "rev.sqlite", monkeypatch, x={i: (10, 500) for i in range(12)}, sessions=range(0, 12))
    lane = Lane(tmp_path, cand(5))
    with Store.open(p) as st:
        for k in (4, 5, 6):
            lane.run(st, k)
        when = DEF.decision_cutoff(S[6]) + timedelta(hours=10)
        monkeypatch.setattr(md, "utcnow", lambda: when)
        md.put_bars(st, [md.Bar(X, S[5], D(10), D("10.05"), D("9.95"), D(10), D(300), None, 1)], fixture_obs("obs_rev"),
                    available_at=when)                           # session 5's volume corrected after its fill was stored
        monkeypatch.undo()
        out = lane.run(st, 7)
    assert any("reproduced differently" in h for h in out["history_changed"])


def test_p7_a_revision_after_an_interval_completed_never_reopens_it(tmp_path, monkeypatch):
    """A completed interval replays on the bars known at its end's cutoff: a later correction changes nothing stored."""
    p = make_store(tmp_path / "rev2.sqlite", monkeypatch, x={i: (10, 500) for i in range(12)}, sessions=range(0, 12))
    lane = Lane(tmp_path, cand(3))
    with Store.open(p) as st:
        for k in range(4, 8):                                    # interval 5..7 completed, decision at 7
            lane.run(st, k)
        when = DEF.decision_cutoff(S[7]) + timedelta(hours=10)
        monkeypatch.setattr(md, "utcnow", lambda: when)
        md.put_bars(st, [md.Bar(X, S[5], D(10), D("10.05"), D("9.95"), D(10), D(300), None, 1)], fixture_obs("obs_rev"),
                    available_at=when)
        monkeypatch.undo()
        out = lane.run(st, 8)
    assert not out["history_changed"] and not out["withheld"]


def test_missed_runs_and_a_catch_up_decision_follow_the_research_book(tmp_path, monkeypatch):
    x = {i: (10, 500) for i in range(7)} | {i: (D("9.50"), 500) for i in range(7, 12)}
    p = make_store(tmp_path / "miss.sqlite", monkeypatch, x=x, sessions=range(0, 12), settle=2,
                   actions=[dividend(X, S[7], S[9])])
    body = cand(3)
    with Store.open_readonly(p) as ro:
        research = CR.run_continuous(ro, CFG, CR.SelectionSchedule((body,), CR.expand_decisions([body], S, [(S[4], 0)], S[10]),
                                                                   S[10], CR.FIXED_RULE))
        rb = RuleBook(ro.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE})
    rules = DEF.rules_in_force(rb, S[4], DEF.scope_context(body), cost_profile="owner-flat-egp2")
    lane = Lane(tmp_path, body, rules)
    with Store.open(p) as st:
        lane.run(st, 4)
        out = lane.run(st, 10)                                   # runs on sessions 5 to 9 missed
        stored = [(e.event_date, e.event_type, e.quantity, e.price, e.amount) for e in lw.events(st, C.Lane.PAPER, lane.account)
                  if e.event_type != C.LedgerEventType.CASH_DEPOSIT]
    assert out["decided"] == [S[7].isoformat(), S[10].isoformat()] and not out["refused"]
    assert stored == [(e.event_date, e.event_type, e.quantity, e.price, e.amount) for e in research.events
                      if e.event_type != C.LedgerEventType.CASH_DEPOSIT]


def test_i3_a_catch_up_decision_is_checked_against_the_rules_in_force_on_its_own_session(tmp_path, monkeypatch):
    p = make_store(tmp_path / "i3.sqlite", monkeypatch, x={i: (10, 500) for i in range(12)}, sessions=range(0, 12))
    body = cand(3)
    with Store.open(p) as st:
        rules = DEF.rules_in_force(RuleBook(st.query(C.MarketRuleVersion), allow_origins={C.Origin.FIXTURE}), S[4],
                                   DEF.scope_context(body), cost_profile="owner-flat-egp2")
        lane = Lane(tmp_path, body, rules)
        lane.run(st, 4)
        st.put(C.MarketRuleVersion(rule_id="fx_lot_v2", rule_type=C.RuleType.LOT_SIZE, scope="EGX", value={"lot": 10},
                                   effective_from=S[6], origin=C.Origin.FIXTURE, notes="FIXTURE"))
        out = lane.run(st, 9)                                    # the decision due at 7 is made late: refused
    assert out["refused"] and out["refused"][0].startswith("EXECUTION_RULES_CHANGED") and out["decided"] == []


# ------------------------------------------------------------------ corporate actions in the replay
def test_m2_a_fractional_bonus_is_withheld_not_kept(tmp_path, monkeypatch):
    p = make_store(tmp_path / "bonus.sqlite", monkeypatch, x={i: (8, 1_000_000) for i in range(7, 10)},
                   actions=[act(X, A.BONUS_SHARES, S[7], "ca_bonus", ratio_new=D(5), ratio_old=D(4))])
    r = run(p, schedule([(4, 0)], 9))                            # 999 x 5/4 = 1,248.75 shares
    assert r.withheld and "fractional share" in r.withheld[0]
    assert r.states[S[9]]["shares"][X] == D(999) and "1248.75" not in str(r.states)


def test_m4_a_split_while_the_security_has_no_bar_is_marked_in_post_split_terms(tmp_path, monkeypatch):
    p = make_store(tmp_path / "nobar.sqlite", monkeypatch, x={9: (5, 1_000_000)}, x_missing=(7, 8),
                   actions=[split(X, S[7])])
    r = run(p, schedule([(4, 0)], 9))
    assert [r.equity[S[i]] for i in (6, 7, 8, 9)] == [D("9998.00")] * 4      # 1,998 x 10.00 / 2 + 8.00, then 5.00
    assert any("adjusted by the share factor" in w for w in r.warnings)
    assert r.metrics()["max_drawdown"] == pytest.approx(2 / 10_000)          # the EGP 2 fee, not a phantom 50%


def test_l1_an_undated_delisting_or_rights_issue_of_a_held_security_withholds(tmp_path, monkeypatch):
    for typ in (A.DELISTING, A.RIGHTS_ISSUE):
        p = make_store(tmp_path / f"undated_{typ.value}.sqlite", monkeypatch, actions=[act(X, typ, None, f"ca_{typ.value}")])
        r = run(p, schedule([(4, 0)], 9))
        assert r.withheld and "has no ex-date" in r.withheld[0], typ


def test_l2_a_replacement_of_a_replacement_keeps_its_own_remaining_wait(tmp_path, monkeypatch):
    # no X bar on sessions 5 to 8; 2:1 splits ex 6 and ex 7; X trades at 2.50 on session 9
    p = make_store(tmp_path / "chain.sqlite", monkeypatch, x={9: (D("2.50"), 1_000_000)}, x_missing=(5, 6, 7, 8),
                   actions=[split(X, S[6], aid="ca_s1"), split(X, S[7], aid="ca_s2")])
    r = run(p, schedule([(4, 0)], 9))
    assert [c["replacement_wait"] for c in r.cancellations] == [4, 3]     # 5 - 1 waited, then 4 - 1 waited
    assert [(e.event_date, e.quantity) for e in r.fills] == [(S[9], D(3999))]   # 2.5q + 2 <= 10,000


def _locked_store(path, monkeypatch, actions):
    """X trades at 10.00 until session 5, has no bar on 6 and is locked up from 7 (high == low, +65% vs 10.00)."""
    with Store.open(path) as st:
        for sec in (X, Y):
            master.add_version(st, C.SecurityVersion(security_id=sec, valid_from=date(2025, 1, 1), ticker=sec[-1],
                                                     origin=C.Origin.FIXTURE))
        for r in _rules(0):
            st.put(r)
        for a in actions:
            st.put(a)
        monkeypatch.setattr(md, "utcnow", lambda: REC0)
        bars = []
        for i in range(10):
            if i >= 7:
                bars.append(md.Bar(X, S[i], D("16.5"), D("16.5"), D("16.5"), D("16.5"), D(500), None, 1))
            elif i != 6:
                bars.append(md.Bar(X, S[i], D(10), D("10.05"), D("9.95"), D(10), D(500), None, 1))
            bars.append(md.Bar(Y, S[i], D(20), D("20.05"), D("19.95"), D(20), D(1_000_000), None, 1))
        md.put_bars(st, bars, fixture_obs(), available_at=REC0)
        monkeypatch.undo()
    return path


def test_l3_a_boundary_split_keeps_the_limit_lock_context_of_the_unsplit_replay(tmp_path, monkeypatch):
    plain = run(_locked_store(tmp_path / "a.sqlite", monkeypatch, []), schedule([(4, 0)], 9))
    cut = run(_locked_store(tmp_path / "b.sqlite", monkeypatch, [dividend(X, S[7], S[9])]), schedule([(4, 0)], 9))
    fills = lambda r: [(e.event_date, e.quantity, e.price) for e in r.fills]  # noqa: E731
    assert fills(cut) == fills(plain) and not any(d == S[7] for d, _, _ in fills(plain))      # 7 is limit-locked


def test_l8_a_rejected_or_superseded_action_is_not_a_boundary(tmp_path, monkeypatch):
    for v in (C.Verification.REJECTED, C.Verification.SUPERSEDED):
        p = make_store(tmp_path / f"rej_{v.value}.sqlite", monkeypatch, actions=[split(X, S[7], v)])
        r = run(p, schedule([(4, 0)], 9))
        assert not r.withheld and not r.cancellations and r.states[S[9]]["shares"] == {X: D(999)}, v


# ------------------------------------------------------------------ causality of fills
def test_l4_a_fill_bar_revised_after_the_next_decision_leaves_that_decision(tmp_path, monkeypatch):
    body = cand(2)
    sched = CR.SelectionSchedule((body,), CR.expand_decisions([body], S, [(S[4], 0)], S[9]), S[9], CR.FIXED_RULE)
    # the decision at 6 and the book it decides on (positions, cash) after the interval's fills
    key = lambda r: ([(d["session"], d["equity"], d["orders"]) for d in r.decisions if d["session"] == S[6]],  # noqa: E731
                     r.states[S[6]])

    def revised(name, when):
        p = make_store(tmp_path / name, monkeypatch, x={i: (10, 500) for i in range(10)})
        with Store.open(p) as st:              # session 5's X volume corrected 500 -> 1,000 (100 shares fill, not 50)
            monkeypatch.setattr(md, "utcnow", lambda: when)
            md.put_bars(st, [md.Bar(X, S[5], D(10), D("10.05"), D("9.95"), D(10), D(1000), None, 1)], fixture_obs("o5"),
                        available_at=when)
            monkeypatch.undo()
        return run(p, sched)

    base = run(make_store(tmp_path / "base.sqlite", monkeypatch, x={i: (10, 500) for i in range(10)}), sched)
    assert key(revised("late.sqlite", DEF.decision_cutoff(S[6]) + timedelta(hours=1))) == key(base)
    assert key(revised("early.sqlite", DEF.decision_cutoff(S[5]) + timedelta(hours=1))) != key(base)   # control


# ------------------------------------------------------------------ binding
def test_l7_approval_recomputes_the_comparable_spread_from_stored_trials(store):
    h = hypothesis("h_l7", family="fam_l7")
    run_cfg = {**CFG, "allow_rule_origins": ["FIXTURE", "DEMO"]}
    expr = expr_from_formula(h.formula)
    a = DEF.definition(expr, PARAMS, run_cfg, "FIXTURE")
    b = DEF.definition(expr, {**PARAMS, "top_k": 2}, run_cfg, "FIXTURE")
    t = continuous_trial(store, h, a, {"LOT_SIZE": "x"}, other=b, metrics={"n_trial_sharpes": 3.0})   # claims 3, has 2
    assert any(p.startswith("COMPARABLE_SPREAD_MISMATCH") for p in SB.supporting_trial_problems(store, t))
    honest = continuous_trial(store, hypothesis("h_l7b", family="fam_l7b"), a, {"LOT_SIZE": "x"}, other=b)
    assert SB.supporting_trial_problems(store, honest) == []


def test_i2_an_unbound_specification_never_selects_daily_lane_2():
    spec = {"spec_version": SB.SPEC_VERSION, "evaluation_unit": "FIXED_CANDIDATE", "expr": cand(3)["expr"],
            "params": cand(3)["params"], "execution_definition": cand(3), "evaluated_rules": {"LOT_SIZE": "x"}}
    assert SB.daily_lane_support(spec)["supported"] and SB.definition_of(spec) is None
    assert SB.definition_of({**spec, "evidence_binding_id": "evb_x"}) == cand(3)
