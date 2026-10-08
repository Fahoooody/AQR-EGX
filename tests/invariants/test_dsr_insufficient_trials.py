"""Audit item D1: the deflated Sharpe ratio is withheld, never silently reduced to an undeflated probability, whenever
fewer than two valid trial Sharpes make the spread of trial Sharpes unestimable - on a direct run (no search accounting,
an empty one, or a populated one) as well as on the campaign path. An unestimable variance is recorded as unavailable,
distinct from an estimated zero, and the deflated-Sharpe gate fails. DEMO data / FIXTURE rules only (not evidence)."""
from __future__ import annotations

import numpy as np
import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo
from egxlab.research import campaign as CP
from egxlab.research import registry as REG
from egxlab.research import runner as RN
from egxlab.research import stats as ST
from tests.invariants.test_research_memory_loop import _campaign, _copy, _first_proposal, _run, _script
from tests.invariants.test_research_review_regressions import NEW_SHAPE, _sel
from tests.invariants.test_research_trials_complete import CFG, hyp

pytestmark = pytest.mark.invariant

GATE = "deflated_sharpe_prob"
FAMILY = "dsr_few_trials"


@pytest.fixture(scope="module")
def data_path(tmp_path_factory):
    p = tmp_path_factory.mktemp("dsr_few") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=220)                          # the audit's synthetic market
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


@pytest.fixture
def fresh(data_path, tmp_path):
    s = Store.open(_copy(data_path, tmp_path / "campaign.sqlite"))
    yield s
    s.close()


def _direct(ro, writer, *, grid=None, accounting=None, family=FAMILY):
    """The audit scenario by default: one variant, seed 11, a small bootstrap, no search accounting at all."""
    cfg = {**CFG, "grid": [{"top_k": 2}] if grid is None else grid, "n_boot": 32}
    if accounting is not None:
        cfg["search_accounting"] = accounting
    return RN.run_hypothesis(ro, writer, hyp(hid=f"hyp_{family}", family=family), config=cfg, seed=11,
                             code_revision="dsr-few-trials")


def _stored_selection(writer, out, family=FAMILY) -> C.TrialRecord:
    return next(t for t in REG.family_trials(writer, family) if t.trial_id == out.selection.trial_id)


def _variant_sharpes(out) -> list[float]:
    return [t.metrics["sharpe"] for t in out.trials if t.config.get("stage") == "variant" and t.metrics.get("sharpe") is not None]


def _assert_dsr_withheld(m, *, n_trial_sharpes: int, n_family: int, n_search: int) -> None:
    assert m["sharpe"] is not None                              # a Sharpe exists: only the deflation is unavailable
    assert m["dsr"] is None
    assert m["dsr_unavailable_few_trials"] == 1.0
    assert m["var_trial_sharpes"] is None                       # unavailable, never an encoded 0.0
    assert m["var_trial_sharpes_unavailable"] == 1.0
    assert m["n_trial_sharpes"] == n_trial_sharpes
    assert m.get("dsr_sr0") is None                             # no luck benchmark was invented from an invented variance
    assert (m["n_trials_family"], m["n_trials_search"]) == (n_family, n_search)     # trial counting is untouched


def _assert_gate_fails(out, writer, family=FAMILY) -> None:
    gate = next(g for g in out.gates if g.name == GATE)
    assert gate.passed is False and gate.value is None
    assert out.metrics[f"gate_{GATE}"] == 0.0
    stored = _stored_selection(writer, out, family)
    assert stored.status == C.TrialStatus.FAILED and GATE in stored.error
    assert stored.metrics["dsr"] is None and stored.metrics["var_trial_sharpes"] is None
    assert stored.metrics["var_trial_sharpes_unavailable"] == 1.0
    # re-evaluating what was stored gives the same verdict: a missing DSR fails, nothing defaults to pass
    again = next(g for g in REG.evaluate_gates(REG.GateSpec(gate_spec_id="t"), stored.metrics, 0) if g.name == GATE)
    assert again.passed is False and again.value is None


# 1, 2 -------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("accounting, extra", [
    pytest.param(None, 0, id="no_search_accounting"),
    pytest.param({}, 0, id="empty_search_accounting"),
    pytest.param({"extra_trials": 0, "basis": "test"}, 0, id="populated_without_trial_sharpes"),
    pytest.param({"extra_trials": 3, "basis": "test", "trial_sharpes": [None, None]}, 3, id="populated_invalid_sharpes"),
])
def test_one_variant_withholds_the_dsr_whether_search_accounting_is_absent_empty_or_populated(ro, writer, accounting, extra):
    out = _direct(ro, writer, accounting=accounting)
    assert out.selection is not None and out.selection.status != C.TrialStatus.ERROR
    _assert_dsr_withheld(out.metrics, n_trial_sharpes=1, n_family=2, n_search=2 + extra)
    _assert_gate_fails(out, writer)


# 3 ----------------------------------------------------------------------------------------------------------------
def test_failed_variants_in_the_same_run_count_as_trials_but_contribute_no_sharpe(ro, writer):
    out = _direct(ro, writer, grid=[{"top_k": 2}, {"top_k": 0}, {"top_k": 0}])
    assert [t.status for t in out.trials[:3]] == [C.TrialStatus.SUCCEEDED, C.TrialStatus.ERROR, C.TrialStatus.ERROR]
    _assert_dsr_withheld(out.metrics, n_trial_sharpes=1, n_family=4, n_search=4)
    _assert_gate_fails(out, writer)


def test_failed_attempts_from_an_earlier_run_in_the_family_count_but_contribute_no_sharpe(ro, writer):
    first = _direct(ro, writer, grid=[{"top_k": 0}])                       # nothing runs: a variant and a selection error
    assert [t.status for t in first.trials] == [C.TrialStatus.ERROR, C.TrialStatus.ERROR]
    out = _direct(ro, writer, grid=[{"top_k": 2}])
    _assert_dsr_withheld(out.metrics, n_trial_sharpes=1, n_family=4, n_search=4)
    _assert_gate_fails(out, writer)


# 4 ----------------------------------------------------------------------------------------------------------------
def _assert_estimated(m, sharpes: list[float], *, n_family: int, n_search: int) -> None:
    assert m["dsr"] is not None and 0.0 <= m["dsr"] <= 1.0 and m["dsr_sr0"] is not None
    assert isinstance(m["var_trial_sharpes"], float)
    assert m["var_trial_sharpes"] == pytest.approx(float(np.var(sharpes, ddof=1)), abs=1e-15)
    assert m["var_trial_sharpes_unavailable"] == 0.0
    assert not m.get("dsr_unavailable_few_trials")
    assert m["n_trial_sharpes"] == len(sharpes)
    assert (m["n_trials_family"], m["n_trials_search"]) == (n_family, n_search)     # trial counting is untouched


def test_two_variants_in_the_family_give_an_estimated_variance_and_a_dsr(ro, writer):
    out = _direct(ro, writer, grid=[{"top_k": 2}, {"top_k": 3}])
    _assert_estimated(out.metrics, _variant_sharpes(out), n_family=3, n_search=3)
    gate = next(g for g in out.gates if g.name == GATE)
    assert gate.value == out.metrics["dsr"]                                 # judged on the computed DSR, not withheld


def test_two_valid_accounting_sharpes_give_an_estimated_variance_and_a_dsr(ro, writer):
    acct = {"extra_trials": 3, "basis": "test", "trial_sharpes": [0.05, -0.02]}
    out = _direct(ro, writer, accounting=acct)
    _assert_estimated(out.metrics, _variant_sharpes(out) + [0.05, -0.02], n_family=2, n_search=5)


def test_exactly_two_valid_trial_sharpes_are_enough_to_estimate(ro, writer):
    out = _direct(ro, writer, accounting={"extra_trials": 0, "basis": "test", "trial_sharpes": [0.04, None]})
    _assert_estimated(out.metrics, _variant_sharpes(out) + [0.04], n_family=2, n_search=2)


def test_a_genuinely_estimated_zero_variance_is_kept_and_not_flagged_unavailable(ro, writer):
    out = _direct(ro, writer, grid=[{"top_k": 2}, {"top_k": 2}])            # two identical variants: spread estimated as 0
    assert len(set(_variant_sharpes(out))) == 1
    _assert_estimated(out.metrics, _variant_sharpes(out), n_family=3, n_search=3)
    assert out.metrics["var_trial_sharpes"] == 0.0 and out.metrics["var_trial_sharpes_unavailable"] == 0.0


# the illustrative sample of the audit ----------------------------------------------------------------------------
def test_the_runner_never_deflates_with_an_invented_variance(ro, writer, monkeypatch):
    # at stats level a Sharpe of 0.10 over 250 observations with 2 counted trials and variance encoded as 0 clears the gate
    illustrative = ST.deflated_sharpe_ratio(0.1, 250, 2, 0.0, skew=0.0, kurtosis=3.0)
    assert round(illustrative.dsr, 3) == 0.942 and illustrative.dsr >= REG.GateSpec(gate_spec_id="t").min_dsr
    calls = []
    real = ST.deflated_sharpe_ratio

    def spy(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)
    monkeypatch.setattr(ST, "deflated_sharpe_ratio", spy)
    out = _direct(ro, writer)                                               # one trial Sharpe: variance cannot be estimated
    assert calls == [] and out.metrics["dsr"] is None                       # the formula is never reached, so no 0.0 is fed in
    with Store.open(writer.path.parent / "second.sqlite") as w2:
        out2 = _direct(ro, w2, grid=[{"top_k": 2}, {"top_k": 3}])
    assert len(calls) == 1 and calls[0][3] == out2.metrics["var_trial_sharpes"] > 0     # only an estimated spread is used


# 5: the campaign path ---------------------------------------------------------------------------------------------
def test_campaign_experiments_record_the_variance_as_unavailable_or_estimated(fresh):
    s = fresh
    camp = _campaign(s)
    single = {**_first_proposal(), "title": "Single variant, new structure", "expr": NEW_SHAPE, "grid": [{}]}
    _run(s, camp, _script(single))
    first = _sel(s, CP.proposals(s, camp.campaign_id)[0])
    assert first.metrics["dsr"] is None and first.metrics["dsr_unavailable_few_trials"] == 1.0
    assert first.metrics["var_trial_sharpes"] is None and first.metrics["var_trial_sharpes_unavailable"] == 1.0
    assert first.metrics["n_trial_sharpes"] < 2
    assert "deflated_sharpe_prob" in CP.results(s, camp.campaign_id)[0].failed_checks
    # with earlier variants behind it, the spread is estimated and the flag is clear
    camp2 = _campaign(s, title="with a search behind it")
    untested_shape = {"op": "ts_rank", "args": [{"field": "close"}], "window": 20}
    _run(s, camp2, _script(_first_proposal(), {**single, "expr": untested_shape}), n=2)
    second = _sel(s, CP.proposals(s, camp2.campaign_id)[1])
    assert second.metrics["var_trial_sharpes"] > 0 and second.metrics["var_trial_sharpes_unavailable"] == 0.0
    assert second.metrics["dsr"] is not None and second.metrics["n_trial_sharpes"] >= 2
