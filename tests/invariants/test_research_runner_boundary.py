"""Runner extensions used by the exploratory loop: a date-pinned research end, search accounting for the deflated
Sharpe test, and honest holdout flags on the error path. DEMO data / FIXTURE rules only (not evidence)."""
from __future__ import annotations

from datetime import date

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.features.spec import expr_from_formula
from egxlab.ingest.demo import build_demo
from egxlab.research import runner as RN
from tests.invariants.test_research_trials_complete import CFG, hyp

pytestmark = pytest.mark.invariant


@pytest.fixture(scope="module")
def data_path(tmp_path_factory):
    p = tmp_path_factory.mktemp("boundary") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=220)
    return p


@pytest.fixture
def ro(data_path):
    s = Store.open_readonly(data_path)
    yield s
    s.close()


@pytest.fixture
def writer(tmp_path):
    s = Store.open(tmp_path / "trials.sqlite")
    yield s
    s.close()


def _calendar(ro) -> list[date]:
    return RN._Context(ro, expr_from_formula(hyp().formula), {**RN.DEFAULT_CONFIG, **CFG}).calendar


def test_research_end_pins_the_research_calendar_by_date(ro, writer):
    cal = _calendar(ro)
    end = cal[170]
    out = RN.run_hypothesis(ro, writer, hyp(), config={**CFG, "research_end": end.isoformat()}, seed=0, code_revision="t")
    assert out.selection is not None and out.selection.status != C.TrialStatus.ERROR
    for t in out.trials:
        assert t.split_spec["research"][1] == end.isoformat()               # no trial observes a later session
        assert not t.used_holdout
    assert max(out.oos_returns.index) < end                                 # the last return ends at the research end
    ctx = RN._Context(ro, expr_from_formula(hyp().formula), {**RN.DEFAULT_CONFIG, **CFG})
    assert out.selection.data_hash == ctx.data_hash(end)


def test_research_end_before_the_data_or_unparseable_is_an_error(ro, writer):
    out = RN.run_hypothesis(ro, writer, hyp(), config={**CFG, "research_end": "1990-01-01"}, seed=0, code_revision="t")
    assert [t.status for t in out.trials] == [C.TrialStatus.ERROR] and "research_end" in out.trials[0].error


def test_search_accounting_adds_related_trials_to_the_deflated_sharpe_count(ro, writer, tmp_path):
    base = RN.run_hypothesis(ro, writer, hyp(), config=CFG, seed=3, code_revision="t")
    with Store.open(tmp_path / "other.sqlite") as w2:
        more = RN.run_hypothesis(ro, w2, hyp(), config={**CFG, "search_accounting": {"extra_trials": 40, "basis": "test"}},
                                 seed=3, code_revision="t")
    assert base.metrics["n_trials_family"] == 3 and more.metrics["n_trials_family"] == 3
    assert more.metrics["n_trials_search"] == 43 and base.metrics["n_trials_search"] == 3
    assert more.metrics["dsr"] < base.metrics["dsr"]                        # more searching, less credit
    assert more.selection.config["search_accounting"] == {"extra_trials": 40, "basis": "test"}


def test_selection_error_after_holdout_access_is_flagged_as_holdout_use(ro, writer, monkeypatch):
    cal = _calendar(ro)
    orig = RN.simulate_variant

    def fail_on_full_period(ctx, p, end, cost_multiplier=1.0):
        if end == cal[-1]:                                                  # only the holdout simulation reaches the end
            raise RuntimeError("synthetic failure inside the holdout evaluation")
        return orig(ctx, p, end, cost_multiplier)
    monkeypatch.setattr(RN, "simulate_variant", fail_on_full_period)
    out = RN.run_hypothesis(ro, writer, hyp(), config={**CFG, "holdout_sessions": 25, "evaluate_holdout": True}, seed=0,
                            code_revision="t")
    sel = out.selection
    assert sel.status == C.TrialStatus.ERROR and "synthetic failure" in sel.error
    assert sel.used_holdout is True                                         # the guard was read before the failure
    assert [a["prior"] for a in out.holdout_accesses] == [False]
