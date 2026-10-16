"""Momentum Strategy Backtester (``quant.momentum``) on synthetic panels: it runs the lab's own research runner and
replay, so fees follow the owner fee model exactly, fills come only after a decision, a later price never changes an
earlier trade, time-series momentum holds cash when no trend is positive, the holdout is counted, and data whose
execution gate is disabled (staged) or whose returns are masked is refused for replay."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.quant import momentum as M
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import PanelRefused, ResearchPanel, synthetic_panel
from egxlab.quant.workbench import run_experiment, validate_params

PANEL = {"kind": "synthetic", "seed": 11, "n_assets": 5, "n_sessions": 260, "momentum": 0.5}
BASE = {"lookback": 40, "skip": 2, "rebalance": 10, "top_k": 2, "holdout_sessions": 0, "n_folds": 3, "min_train": 40,
        "liq_window": 5}


def _run(tmp_path, panel_spec=PANEL, **params):
    return run_experiment(QuantHome(tmp_path / "q"), "momentum", panel_spec=panel_spec, params={**BASE, **params},
                          seed=3)


def _trial_count(path) -> int:
    s = Store.open_readonly(path)
    try:
        return len(s.query(C.TrialRecord))
    finally:
        s.close()


def test_replay_books_owner_fees_per_order_and_fills_only_after_a_decision(tmp_path):
    rec, new = _run(tmp_path)
    assert rec.status == "SUCCEEDED", rec.error
    s = rec.summary
    assert s["n_trades"] > 0 and s["fees_total"] == pytest.approx(2.0 * s["n_trades"])      # EGP 2 per executed order
    q = QuantHome(tmp_path / "q")
    trades, curves = q.table(rec.experiment_id, "trades"), q.table(rec.experiment_id, "equity_curves")
    panel = synthetic_panel(**{k: v for k, v in PANEL.items() if k != "kind"})
    first_decision = panel.sessions[max(BASE["lookback"], BASE["liq_window"] - 1)]
    assert min(trades["session"]) > first_decision.isoformat()                                  # never the decision session
    assert curves["strategy_after_modeled_fees"].iloc[0] == pytest.approx(1_000_000.0)
    assert "benchmark_equal_weight" in curves.columns and s["benchmark_total_return"] is not None
    assert s["result_basis"] == "after modeled fees" and "retrospective" in s["knowledge_clock"]
    n = _trial_count(tmp_path / "q" / "trials.sqlite")
    again, new2 = _run(tmp_path)
    assert new and not new2 and again.experiment_id == rec.experiment_id
    assert _trial_count(tmp_path / "q" / "trials.sqlite") == n and n >= 2                  # a repeat adds no trial


def test_a_later_price_never_changes_an_earlier_trade(tmp_path):
    panel = synthetic_panel(**{k: v for k, v in PANEL.items() if k != "kind"})
    cut = panel.sessions[150]
    later = panel.close.copy()
    later.loc[[d for d in later.index if d > cut]] *= 1.7                       # a very different future
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, panel.volume, panel.knowledge,
                          {**panel.provenance, "perturbed_after": cut.isoformat()})
    p = validate_params(M.SPEC, BASE)
    a = M.run(panel, p, 3, CostAssumptions(), {"qhome": QuantHome(tmp_path / "a")})
    b = M.run(other, p, 3, CostAssumptions(), {"qhome": QuantHome(tmp_path / "b")})
    ta, tb = a.artifacts["trades"], b.artifacts["trades"]
    early = lambda t: t[t["session"] <= cut.isoformat()].reset_index(drop=True)  # noqa: E731
    assert len(early(ta)) > 0
    pd.testing.assert_frame_equal(early(ta), early(tb))
    ea, eb = a.artifacts["equity_curves"], b.artifacts["equity_curves"]
    pd.testing.assert_series_equal(ea.loc[:cut.isoformat(), "strategy_after_modeled_fees"],
                                   eb.loc[:cut.isoformat(), "strategy_after_modeled_fees"])


def test_time_series_momentum_holds_cash_when_no_trend_is_positive(tmp_path):
    down = {"kind": "synthetic", "seed": 2, "n_assets": 4, "n_sessions": 200, "drift_ann": -2.0, "vol_ann": 0.05}
    ts, _ = _run(tmp_path, down, signal="time_series")
    cs, _ = _run(tmp_path, down, signal="cross_sectional")
    assert ts.status == cs.status == "SUCCEEDED", (ts.error, cs.error)
    assert ts.summary["n_trades"] == 0 and ts.summary["backtest_total_return"] == pytest.approx(0.0)
    assert cs.summary["n_trades"] > 0 and cs.summary["backtest_total_return"] < 0
    assert cs.summary["benchmark_total_return"] < 0


def test_the_holdout_is_read_only_when_asked_and_every_read_is_counted(tmp_path):
    a, _ = _run(tmp_path, holdout_sessions=30)
    assert a.summary["holdout_accesses"] == 0 and a.summary["holdout_sharpe"] is None
    b, _ = _run(tmp_path, holdout_sessions=30, evaluate_holdout=True)
    # 30 holdout sessions give 29 session-to-session returns (the runner's count)
    assert b.summary["holdout_accesses"] == 1 and b.summary["holdout_sessions"] == 29
    c, _ = _run(tmp_path, holdout_sessions=30, top_k=3)                            # same family: the earlier read counts
    assert c.summary["holdout_accesses"] == 1


def test_replay_is_refused_for_masked_returns_and_for_open_fills_without_ohlc(tmp_path):
    masked = {**PANEL, "mask_prob": 0.02}
    r, _ = _run(tmp_path, masked)
    assert r.status == "REFUSED" and "signal_study" in r.error
    o, _ = _run(tmp_path, fill_price="open")
    assert o.status == "REFUSED" and "OHLC" in o.error
    s, _ = _run(tmp_path, masked, mode="signal_study", signal="time_series")
    assert s.status == "SUCCEEDED" and s.summary["withheld_returns_in_panel"] > 0


def test_staged_data_is_refused_for_replay_before_any_trade():
    panel = synthetic_panel(seed=1, n_assets=3, n_sessions=80)
    staged = ResearchPanel("STAGED_RESEARCH", panel.close, panel.withheld, panel.volume, panel.knowledge, {})
    with pytest.raises(PanelRefused, match="DISABLED"):
        M.run(staged, validate_params(M.SPEC, BASE), 0, CostAssumptions(), {"qhome": None})


def test_signal_and_forward_windows_are_causal_and_never_bridge_a_mask():
    panel = synthetic_panel(seed=5, n_assets=3, n_sessions=120)
    d = panel.sessions[60]
    later = panel.close.copy()
    later.loc[[x for x in later.index if x > d]] *= 2.0
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, panel.volume)
    for sig in ("cross_sectional", "trend_ma"):
        a, b = M.signal_panel(panel, sig, 20, 2), M.signal_panel(other, sig, 20, 2)
        pd.testing.assert_frame_equal(a.loc[:d], b.loc[:d])
    w = panel.withheld.copy()
    w.iloc[70, 0] = True
    masked = ResearchPanel("SYNTHETIC", panel.close, w, panel.volume)
    col = M.forward_returns(masked, 5).iloc[:, 0]
    # the masked return ends on row 70: every forward window starting on rows 65..69 contains it
    assert col.iloc[65:70].isna().all() and np.isfinite(col.iloc[64]) and np.isfinite(col.iloc[70])
    full = M.forward_returns(panel, 5).iloc[63, 0]
    assert full == pytest.approx(panel.close.iloc[68, 0] / panel.close.iloc[63, 0] - 1)


def test_signal_study_hit_rate_is_tested_against_one_half(tmp_path):
    r, _ = _run(tmp_path, mode="signal_study", signal="time_series", horizon=10)
    s = r.summary
    assert r.status == "SUCCEEDED" and 0 <= s["hit_rate_mean"] <= 1
    assert s["hit_rate_t"] is None or abs(s["hit_rate_t"]) < 30
