"""Pairs backtester (``quant.pairs``): training-only selection finds the generated cointegrated pairs and their hedge
ratios, later prices never change the screen, shorts are refused without a borrow assumption, both legs fill together
at the next session or not at all, and the cash ledger reconciles exactly with the trades and carry."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import pairs as PR
from egxlab.quant.costs import CostAssumptions, CostRefused
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import run_experiment, validate_params

GEN = dict(seed=21, n_assets=6, n_sessions=1000, pairs=2, pair_half_life=5.0, corr=0.2, vol_ann=0.3)
COST = CostAssumptions(spread_bps=5, slippage_bps=5, borrow_bps_annual=800, cash_rate_annual=0.10)


def _p(**kw):
    return validate_params(PR.SPEC, {"max_pairs": 2, **kw})


def test_training_screen_finds_the_generated_pairs_and_hedge_ratios():
    panel = synthetic_panel(**GEN)
    n_train = int(len(panel.sessions) * 0.5)
    scr = PR.screen(panel, _p(), n_train)
    sel = scr[scr["selected"]]
    assert set(sel["pair"]) == {"SYN01/SYN02", "SYN03/SYN04"}
    # the generator writes log B = beta * log A + spread, so OLS of log A on log B estimates about 1 / beta
    for pair, beta in panel.provenance["true_pair_betas"].items():
        est = float(sel.loc[sel["pair"] == pair, "beta"].iloc[0])
        assert est == pytest.approx(1 / beta, rel=0.15)        # finite-sample bias of the reverse regression
    assert len(scr) == 15 and (scr["reason"] != "selected").sum() == 13


def test_later_prices_never_change_the_training_screen():
    panel = synthetic_panel(**GEN)
    n_train = int(len(panel.sessions) * 0.5)
    later = panel.close.copy()
    later.iloc[n_train:] = later.iloc[n_train:].to_numpy() * np.linspace(1, 3, len(later) - n_train)[:, None]
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, panel.volume)
    pd.testing.assert_frame_equal(PR.screen(panel, _p(), n_train), PR.screen(other, _p(), n_train))


def test_shorts_are_refused_without_a_borrow_assumption(tmp_path):
    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "pairs", panel_spec={"kind": "synthetic", **GEN}, params={})
    assert rec.status == "REFUSED" and "borrow_bps_annual" in rec.error
    with pytest.raises(CostRefused):
        PR.run(synthetic_panel(**GEN), _p(), 0, CostAssumptions())


def test_cash_reconciles_exactly_with_trades_costs_and_carry():
    panel = synthetic_panel(**GEN)
    res = PR.run(panel, _p(), 0, COST)
    t, curve, s = res.artifacts["trades"], res.artifacts["equity_curve"], res.summary
    assert s["n_orders"] > 0 and s["n_orders"] % 2 == 0                        # legs always trade together
    assert s["fees_total"] == pytest.approx(2.0 * s["n_orders"])              # EGP 2 per executed leg order
    signed = np.where(t["side"] == "BUY", 1.0, -1.0) * t["quantity"] * t["price"]
    cash = 1_000_000 - signed.sum() - t["costs"].sum() - s["borrow_total"] + s["cash_interest_total"]
    assert curve["cash"].iloc[-1] == pytest.approx(cash, rel=1e-12)
    assert s["borrow_total"] > 0 and s["spread_slippage_total"] == pytest.approx(t["notional"].sum() * 10 / 1e4)
    assert min(t["session"]) > s["test_first_session"]                         # a signal never fills on its own close
    days = (pd.Timestamp(s["test_first_session"]) - pd.Timestamp(s["train_last_session"])).days
    assert curve["equity"].iloc[0] == pytest.approx(1_000_000 * (1 + 0.10 * days / 365))
    assert "HYPOTHETICAL" in s["status"] and len(res.artifacts["stability"]) == 2


def test_a_missing_leg_fails_the_fill_for_both_legs_and_retries():
    panel = synthetic_panel(**GEN)
    base = PR.run(panel, _p(), 0, COST).artifacts["trades"]
    first, pair = base["session"].iloc[0], base["pair"].iloc[0]
    i = panel.sessions.index(pd.Timestamp(first).date())
    close = panel.close.copy()
    close.iloc[i:i + 2, close.columns.get_loc(base["security"].iloc[0])] = np.nan     # one leg dark for two sessions
    gapped = ResearchPanel("SYNTHETIC", close, panel.withheld, panel.volume)
    r = PR.run(gapped, _p(), 0, COST)
    t = r.artifacts["trades"]
    assert r.summary["failed_fills"] >= 2 and first not in set(t.loc[t["pair"] == pair, "session"])
    assert (t.groupby(["session", "pair"]).size() % 2 == 0).all()             # never one leg alone


def test_a_masked_training_window_excludes_the_pair():
    panel = synthetic_panel(**GEN)
    w = panel.withheld.copy()
    w.iloc[30, 0] = True
    masked = ResearchPanel("SYNTHETIC", panel.close, w, panel.volume)
    scr = PR.screen(masked, _p(), 500)
    assert scr.loc[scr["pair"] == "SYN01/SYN02", "reason"].iloc[0].startswith("withheld")
    assert "SYN01/SYN02" not in set(scr.loc[scr["selected"], "pair"])
