"""Research runner: determinism, cost stress, gate-metric completeness (DEMO data, FIXTURE rules)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.execution.rules import RuleBook
from egxlab.ingest.demo import build_demo
from egxlab.research import runner as RN
from tests.invariants.test_research_trials_complete import CFG, hyp

GATE_KEYS = ("oos_sessions", "dsr", "max_drawdown", "net_mean_ci_low", "net_mean_2x_cost")


@pytest.fixture(scope="module")
def data_path(tmp_path_factory):
    p = tmp_path_factory.mktemp("runner") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=260)
    return p


@pytest.fixture(scope="module")
def two_runs(data_path, tmp_path_factory):
    outs = []
    for k in range(2):
        with Store.open_readonly(data_path) as ro, Store.open(tmp_path_factory.mktemp(f"w{k}") / "t.sqlite") as w:
            outs.append(RN.run_hypothesis(ro, w, hyp(), config=CFG, seed=11, code_revision="test"))
    return outs


def test_metrics_deterministic_for_fixed_seed(two_runs):
    a, b = two_runs
    assert a.metrics == b.metrics
    assert a.oos_returns.equals(b.oos_returns)
    assert [t.config_hash for t in a.trials] == [t.config_hash for t in b.trials]
    assert [t.metrics for t in a.trials] == [t.metrics for t in b.trials]


def test_gate_metrics_present_and_consistent(two_runs):
    m = two_runs[0].metrics
    assert all(m.get(k) is not None for k in GATE_KEYS)
    assert m["oos_sessions"] == len(two_runs[0].oos_returns.dropna())
    assert m["net_mean"] == pytest.approx(float(np.nanmean(two_runs[0].oos_returns)))
    assert m["net_mean_ci_low"] <= m["net_mean"] <= m["net_mean_ci_high"]
    assert 0 <= m["max_drawdown"] < 1 and 0 <= m["dsr"] <= 1
    assert 0 < m["avg_participation"] <= m["max_participation"] <= 0.10 + 1e-12   # FIXTURE cap 10%
    assert {g.name for g in two_runs[0].gates} >= {"oos_sessions", "deflated_sharpe_prob", "net_mean_2x_cost"}
    sel = two_runs[0].selection
    assert sel.status == (C.TrialStatus.SUCCEEDED if all(g.passed for g in two_runs[0].gates) else C.TrialStatus.FAILED)


def test_higher_costs_lower_net_mean(two_runs):
    m = two_runs[0].metrics
    assert m["cost_stress_multiplier"] == 2.0
    assert m["net_mean_2x_cost"] < m["net_mean"]


def test_scaled_rulebook_hand_values():
    r = lambda rid, rt, v: C.MarketRuleVersion(rule_id=rid, rule_type=rt, scope="sim", value=v,  # noqa: E731
                                               effective_from=date(2020, 1, 1), origin=C.Origin.FIXTURE)
    rb = RuleBook([r("c", C.RuleType.COMMISSION, {"rate": "0.0015", "min": "5"}),
                   r("t", C.RuleType.TAX, {"buy_rate": "0", "sell_rate": "0.001"}),
                   r("l", C.RuleType.LOT_SIZE, {"lot": 1})], allow_origins={C.Origin.FIXTURE})
    s = RN.scaled_rulebook(rb, 2.0)
    d = date(2024, 1, 1)
    assert s.get(C.RuleType.COMMISSION, d).value == {"rate": "0.00300", "min": "10.0"}
    assert s.get(C.RuleType.TAX, d).value == {"buy_rate": "0.0", "sell_rate": "0.0020"}
    assert s.get(C.RuleType.LOT_SIZE, d).value == {"lot": 1}
    # sell 1,000 x 10.00: commission max(30.00, 10.00) = 30.00, tax 20.00 (vs 15.00 / 10.00 at 1x)
    c1 = rb.costs("SELL", Decimal(1000), Decimal(10), d, required=(C.RuleType.COMMISSION,))
    c2 = s.costs("SELL", Decimal(1000), Decimal(10), d, required=(C.RuleType.COMMISSION,))
    assert (c1.commission, c1.tax, c2.commission, c2.tax) == (Decimal("15.00"), Decimal("10.00"), Decimal("30.00"), Decimal("20.00"))
    assert rb.get(C.RuleType.COMMISSION, d).value["rate"] == "0.0015"            # original untouched
