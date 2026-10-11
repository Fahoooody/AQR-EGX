"""The runner's opt-in continuous stage (DR-009): candidate trials on one comparable basis, the policy trial with base and
stress books on one frozen schedule, D1 kept, and a point-in-time selection whose frozen candidate set survives a later
error (DR-009 section 10.3). DEMO data and FIXTURE rules only; results are not evidence of any investment edge."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from egxlab import contracts as C
from egxlab import marketdata as md
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.execution import definition as DEF
from egxlab.features.spec import expr_from_formula
from egxlab.ingest.demo import build_demo
from egxlab.research import continuous as CR
from egxlab.research import runner as RN
from egxlab.research import strategy_binding as SB
from egxlab.research.validation import purged_walk_forward
from tests.invariants.test_research_trials_complete import CFG, hyp

pytestmark = pytest.mark.invariant
EARLY = datetime(2019, 1, 1, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def demo_path(tmp_path_factory):
    """DEMO bars recorded before every decision (so the recorded clock sees them), 260 sessions."""
    p = tmp_path_factory.mktemp("cont") / "data.sqlite"
    mp = pytest.MonkeyPatch()
    mp.setattr(md, "utcnow", lambda: EARLY)
    with Store.open(p) as s:
        build_demo(s, sessions=260)
    mp.undo()
    return p


def run(demo_path, tmp_path, **cfg):
    with Store.open_readonly(demo_path) as ro, Store.open(tmp_path / "trials.sqlite") as w:
        out = RN.run_hypothesis(ro, w, hyp(), config={**CFG, "continuous": True, **cfg}, seed=3, code_revision="test")
        stored = {t.trial_id: w.get(C.TrialRecord, t.trial_id) for t in out.trials}
        support = SB.supporting_trial_problems(w, out.continuous) if out.continuous else None
    return out, stored, support


def _sessions(demo_path):
    with Store.open_readonly(demo_path) as ro:
        return sorted(set(md.bars_asof(ro, None, origins=[C.Origin.DEMO])["session"]))


def test_the_policy_trial_rests_on_comparable_stored_candidate_trials(demo_path, tmp_path):
    # research end pinned before the DEMO dividend (UNVERIFIED, so a book holding it would be withheld)
    out, stored, support = run(demo_path, tmp_path, research_end=_sessions(demo_path)[150].isoformat())
    stages = [t.config["stage"] for t in out.trials]
    assert stages == ["variant", "variant", "walk_forward_selection", "continuous_candidate", "continuous_candidate",
                      "continuous_policy"]
    pol = out.continuous
    assert pol is out.trials[-1] and pol.status != C.TrialStatus.ERROR, pol.error
    cfg, m = pol.config, pol.metrics
    assert cfg["unit"] == "ADAPTIVE_POLICY" and content_hash(cfg["schedule"]) == cfg["schedule_hash"]
    cands = [stored[i] for i in cfg["candidate_trial_ids"]]
    assert sorted(cfg["comparable_trial_ids"]) == sorted(cfg["candidate_trial_ids"]) and m["n_trial_sharpes"] == 2
    # aligned windows: every candidate and the policy cover exactly the same sessions from the same first decision
    assert {c.config["basis_hash"] for c in cands} == {cfg["basis_hash"]}
    assert {c.metrics["sessions"] for c in cands} == {m["oos_sessions"]}
    assert m["n_trials_family"] == pol.trial_number and m["cost_stress_multiplier"] == 2.0
    assert m["net_mean_2x_cost"] is not None and m["net_mean_2x_cost"] <= m["net_mean"]
    assert m["stress_fees_total"] == pytest.approx(2 * m["fees_total"])
    assert support == []
    d = SB.derive(pol)
    assert d["unit"] == "ADAPTIVE_POLICY" and d["problems"] == [] and SB.unit_problems(d["unit"])
    # the stitched diagnostic is still recorded, unchanged in kind
    assert stored[out.selection.trial_id].config["stage"] == "walk_forward_selection"


def test_an_unconfirmed_dividend_withholds_the_book_and_its_sharpe_never_enters_the_spread(demo_path, tmp_path):
    """Over the whole DEMO period one candidate (and the policy) holds DEMO-FXF over its UNVERIFIED dividend: the
    result is withheld with the reason, never approximated, and only stored SUCCEEDED candidates are comparable."""
    out, stored, support = run(demo_path, tmp_path)
    pol = out.continuous
    cands = [stored[i] for i in pol.config["candidate_trial_ids"]]
    withheld = [c for c in cands if c.status == C.TrialStatus.FAILED]
    assert withheld and all((c.error or "").startswith("RESULT_WITHHELD: DIVIDEND_UNCONFIRMED") for c in withheld)
    assert pol.config["comparable_trial_ids"] == [c.trial_id for c in cands if c.status == C.TrialStatus.SUCCEEDED]
    assert pol.metrics["n_trial_sharpes"] == len(pol.config["comparable_trial_ids"]) < 2 and pol.metrics["dsr"] is None
    assert pol.status == C.TrialStatus.FAILED and pol.error.startswith("RESULT_WITHHELD: DIVIDEND_UNCONFIRMED")
    assert pol.metrics["result_withheld"] == 1.0
    # binding also blocks it: a selected candidate's own trial did not succeed
    assert support and all(p.startswith("SUPPORTING_TRIAL_NOT_SUCCEEDED") for p in support)


def test_a_single_candidate_is_a_fixed_candidate_and_d1_still_withholds_the_deflation(demo_path, tmp_path):
    out, stored, support = run(demo_path, tmp_path, grid=[{"top_k": 2}])
    pol = out.continuous
    assert pol.config["unit"] == "FIXED_CANDIDATE" and support == []
    assert pol.metrics["n_trial_sharpes"] == 1 and pol.metrics["dsr"] is None
    assert pol.metrics["dsr_unavailable_few_trials"] == 1.0 and pol.status == C.TrialStatus.FAILED
    assert "deflated_sharpe_prob" in (pol.error or "")
    d = SB.derive(pol)
    assert d["unit"] == "FIXED_CANDIDATE" and d["body"]["definition"]["version"] == DEF.DEFINITION_VERSION
    assert d["body"]["rules_in_force"] == pol.config["rules_in_force"] and not d["problems"]


def _setup(demo_path):
    cfg = {**RN.DEFAULT_CONFIG, **CFG, "knowledge": "recorded"}
    expr = expr_from_formula(hyp().formula)
    cands = [DEF.definition(expr, {**RN.DEFAULT_PARAMS, **g}, cfg, "DEMO") for g in CFG["grid"]]
    with Store.open_readonly(demo_path) as ro:
        ctx = RN._Context(ro, expr, cfg)
        obs = RN.simulate_variant(ctx, dict(cands[0]["params"]), ctx.calendar[-1]).obs
    folds = purged_walk_forward(obs, 1, 3, 0, 40)
    return cfg, cands, obs, folds


def test_a_later_candidate_error_never_changes_earlier_folds(demo_path, monkeypatch):
    """DR-009 section 10.3: a candidate that errors only after fold 2's cutoff keeps its fold 1 and fold 2 scores and
    choices; at fold 3 it is recorded as not selectable, and it stays in the frozen candidate set."""
    cfg, cands, obs, folds = _setup(demo_path)
    with Store.open_readonly(demo_path) as ro:
        base = CR.select_schedule(ro, cfg, cands, obs, folds)
    real = RN.simulate_variant
    cut = folds[1].training_cutoff

    def failing(ctx, p, end, *a, **k):
        if p["top_k"] == cands[1]["params"]["top_k"] and end > cut:
            raise RuntimeError("candidate 1 fails on data after fold 2's cutoff")
        return real(ctx, p, end, *a, **k)

    monkeypatch.setattr(RN, "simulate_variant", failing)
    with Store.open_readonly(demo_path) as ro:
        later = CR.select_schedule(ro, cfg, cands, obs, folds)
    assert later.candidates == base.candidates
    assert later.selections[:2] == base.selections[:2]
    assert later.selections[2]["scores"][1] is None and "candidate 1" in later.selections[2]["reasons"][0]
    assert later.selections[2]["active"] == 0

    def all_fail(ctx, p, end, *a, **k):                    # every candidate errors after fold 2's cutoff
        if end > cut:
            raise RuntimeError("no data")
        return real(ctx, p, end, *a, **k)

    monkeypatch.setattr(RN, "simulate_variant", all_fail)
    with Store.open_readonly(demo_path) as ro, pytest.raises(ValueError, match="no selectable candidate"):
        CR.select_schedule(ro, cfg, cands, obs, folds)      # never an erroring candidate chosen by its index


def test_a_revision_recorded_after_a_fold_cutoff_leaves_that_selection(demo_path, tmp_path, monkeypatch):
    """DR-009 section 10.2 for selection: training scores use only bars recorded by the fold's cutoff."""
    cfg, cands, obs, folds = _setup(demo_path)
    with Store.open_readonly(demo_path) as ro:
        base = CR.select_schedule(ro, cfg, cands, obs, folds)
        bars = md.bars_asof(ro, None, origins=[C.Origin.DEMO])
    copy = tmp_path / "rev.sqlite"
    copy.write_bytes(demo_path.read_bytes())
    # D3: the legacy variant replay is point in time, so a recorded revision reaches a later selection only through the
    # decisions made after it was recorded (their factor windows and sizing closes). Revise every bar of fold 2's cutoff
    # session, recorded just after that cutoff: folds 1 and 2 cannot see it, fold 3's decisions can (the control).
    target = folds[1].training_cutoff
    when = DEF.decision_cutoff(folds[1].training_cutoff) + timedelta(hours=1)          # just after fold 2's cutoff
    rev = [md.Bar(row["security_id"], target, *(Decimal(str(row[c])) * 3 for c in ("open", "high", "low", "close")),
                  Decimal(str(row["volume"])), None, 1) for _, row in bars[bars["session"] == target].iterrows()]
    with Store.open(copy) as st:
        monkeypatch.setattr(md, "utcnow", lambda: when)
        md.put_bars(st, rev, C.SourceObservation(
            observation_id="obs_rev", origin=C.Origin.DEMO, source_id="demo:revision", source_identity="test revision",
            fetched_at=when, content_hash="rev", parser_version="test"), available_at=when)
        monkeypatch.undo()
    with Store.open_readonly(copy) as ro:
        after = CR.select_schedule(ro, cfg, cands, obs, folds)
    assert after.selections[:2] == base.selections[:2]
    assert after.selections[2]["scores"] != base.selections[2]["scores"]          # the control: fold 3 sees it
