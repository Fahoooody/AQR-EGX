"""Regressions for the independent review of ac3f16f (F3-F10, F12, F13) and the demo-split mask gap. Each test failed
before its fix."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import factors as F
from egxlab.quant import momentum as M
from egxlab.quant import montecarlo as MC
from egxlab.quant import pairs as PR
from egxlab.quant import workbench as QW
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import PanelRefused, ResearchPanel, synthetic_panel


def _break(panel: ResearchPanel, col: int, row: int) -> ResearchPanel:
    """A 2-for-1 level break at ``row`` in column ``col``, correctly withheld (as an event mask would)."""
    c = panel.close.copy()
    c.iloc[row:, col] = c.iloc[row:, col] / 2
    w = panel.withheld.copy()
    w.iloc[row, col] = True
    return ResearchPanel("SYNTHETIC", c, w, panel.volume, panel.knowledge, {**panel.provenance, "break": row})


def test_f4_signals_never_bridge_a_withheld_level_break():
    panel = _break(synthetic_panel(seed=1, n_assets=4, n_sessions=200), 0, 100)
    for sig in ("cross_sectional", "trend_ma"):
        s = M.signal_panel(panel, sig, 20, 2).iloc[:, 0]
        assert s.iloc[102:118].isna().all(), sig                      # windows containing the break are unknown
        assert s.iloc[130:].notna().all() and s.iloc[60:100].notna().all()
    fp = F.factor_panels(panel, QW.validate_params(F.SPEC, {"lookback": 20, "skip": 2, "vol_window": 20}))
    assert fp["momentum"].iloc[102:118, 0].isna().all() and fp["reversal"].iloc[100:105, 0].isna().all()


def test_f3_benchmark_and_strategy_share_their_first_session(tmp_path):
    panel = synthetic_panel(seed=11, n_assets=5, n_sessions=260, momentum=0.5)
    p = QW.validate_params(M.SPEC, {"lookback": 40, "skip": 2, "rebalance": 10, "top_k": 2, "holdout_sessions": 0,
                                    "n_folds": 3, "min_train": 40, "liq_window": 5})
    curves = M.run(panel, p, 3, CostAssumptions(), {"qhome": QuantHome(tmp_path / "q")}).artifacts["equity_curves"]
    first = curves.iloc[0]
    assert first["benchmark_equal_weight"] == pytest.approx(first["strategy_after_modeled_fees"]) == pytest.approx(1e6)


def test_f5_pairs_refuse_a_masked_break_in_the_test_window():
    gen = dict(seed=21, n_assets=6, n_sessions=1000, pairs=2, pair_half_life=5.0, corr=0.2, vol_ann=0.3)
    panel = _break(synthetic_panel(**gen), 1, 800)
    with pytest.raises(PanelRefused, match="test window"):
        PR.run(panel, QW.validate_params(PR.SPEC, {"max_pairs": 2}), 0, CostAssumptions(borrow_bps_annual=500))


def test_f6_the_identity_covers_the_replay_code_and_the_demo_store(tmp_path):
    impl = QW.implementation("momentum")
    assert {"research/runner.py", "execution/definition.py", "execution/replay.py", "ledger/book.py"} <= set(impl["files"])
    from egxlab.db.store import Store
    from egxlab.ingest.demo import build_demo
    from egxlab.quant.panel import demo_panel
    s = Store.open(tmp_path / "d" / "egx.sqlite")
    try:
        build_demo(s, seed=7, sessions=120)
        assert demo_panel(s).provenance["store_digest"]
    finally:
        s.close()


def test_f7_momentum_family_spans_signals_and_lengths_of_one_source(tmp_path):
    a = synthetic_panel(seed=11, n_assets=5, n_sessions=260)
    b = synthetic_panel(seed=11, n_assets=5, n_sessions=259)
    assert M.family_for(a, "cross_sectional") == M.family_for(b, "time_series")
    assert M.family_for(a, "cross_sectional") != M.family_for(synthetic_panel(seed=12, n_assets=5, n_sessions=260), "x")


def test_f8_a_failed_run_is_retried_not_returned(tmp_path, monkeypatch):
    q = QuantHome(tmp_path / "q")
    spec, fn = QW.load_engines()["valuation"]
    calls = {"n": 0}

    def flaky(panel, p, seed, cost):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient")
        return fn(panel, p, seed, cost)
    monkeypatch.setitem(QW.ENGINES, "valuation", (spec, flaky))
    a, _ = QW.run_experiment(q, "valuation", panel_spec={"kind": "none"}, params={})
    b, new = QW.run_experiment(q, "valuation", panel_spec={"kind": "none"}, params={})
    assert a.status == "FAILED" and b.status == "SUCCEEDED" and new and calls["n"] == 2
    c, again = QW.run_experiment(q, "valuation", panel_spec={"kind": "none"}, params={})
    assert not again and c.experiment_id == b.experiment_id and calls["n"] == 2
    assert {r.status for r in q.list()} == {"FAILED", "SUCCEEDED"}


def test_f10_a_short_never_earns_from_borrowing():
    with pytest.raises(ValueError, match="rebate"):
        CostAssumptions(borrow_bps_annual=50, short_rebate_bps_annual=100)


def test_f12_real_mode_register_is_outside_the_configured_home(tmp_path):
    from egxlab.api.quant_view import quant_home_folder
    home = tmp_path / "real_home"
    assert not quant_home_folder(home, "real").resolve().is_relative_to(home.resolve())
    assert quant_home_folder(home, "demo").resolve().is_relative_to(home.resolve())


def test_f13_monte_carlo_pays_for_the_initial_allocation():
    R = np.zeros((1, 2, 2))
    W, _ = MC.wealth_paths(R, np.array([0.5, 0.5]), QW.validate_params(MC.SPEC, {"initial_value": 1000.0}),
                           CostAssumptions(spread_bps=100))
    assert W[0, 0] == pytest.approx(1000 - (2 * 2 + 0.01 * 1000))


def test_demo_split_is_masked_in_the_demo_panel(tmp_path):
    from egxlab.db.store import Store
    from egxlab.ingest.demo import build_demo, sec_id
    from egxlab.quant.panel import demo_panel
    s = Store.open(tmp_path / "d" / "egx.sqlite")
    try:
        summ = build_demo(s, seed=7, sessions=200)
        p = demo_panel(s)
    finally:
        s.close()
    split = date.fromisoformat(summ.events["split"])
    assert bool(p.withheld.at[split, sec_id("FXE")]) and (p.returns().stack().dropna().abs() <= 0.25).all()
