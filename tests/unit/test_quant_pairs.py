"""Pairs backtester (``quant.pairs``): training-only selection finds the generated cointegrated pairs and their hedge
ratios, later prices never change the screen, shorts are refused without a borrow assumption, both legs fill together
at the next session or not at all, and the cash ledger reconciles exactly with the trades and carry. Half-life
diagnostics: exact AR(1) identity, agreement with statsmodels, seeded recovery with calibrated intervals, named
degenerate/unit-root/inadmissible cases, regular vs missing sessions, uncertainty surfaced in the screen and a broken
hedge relationship flagged out of sample."""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import pairs as PR
from egxlab.quant.costs import CostAssumptions, CostRefused
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions, synthetic_panel
from egxlab.quant.workbench import run_experiment, validate_params

GEN = dict(seed=21, n_assets=6, n_sessions=1000, pairs=2, pair_half_life=5.0, corr=0.2, vol_ann=0.3)
COST = CostAssumptions(spread_bps=5, slippage_bps=5, borrow_bps_annual=800, cash_rate_annual=0.10)


def _p(**kw):
    return validate_params(PR.SPEC, {"max_pairs": 2, **kw})


def _ar1(rng: np.random.Generator, n: int, phi: float, burn: int = 500, sd: float = 1.0) -> np.ndarray:
    s = np.empty(n + burn)
    s[0] = 0.0
    for t in range(1, n + burn):
        s[t] = phi * s[t - 1] + rng.normal(0.0, sd)
    return s[burn:]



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


# ==================================================================== QRP-003 half-life diagnostics
def test_the_ar1_half_life_is_exact_on_a_deterministic_decay():
    s = np.zeros(200)
    s[0] = 1.0
    for t in range(1, 200):
        s[t] = 0.9 * s[t - 1]
    d = PR.ar1_diag(s)
    assert d["status"] == "mean_reverting"
    assert d["phi"] == pytest.approx(0.9, abs=1e-12)
    assert d["half_life"] == pytest.approx(-math.log(2) / math.log(0.9), rel=1e-12)
    # the same quantity in two units: phi = exp(-theta) per observation and half_life = ln 2 / theta
    assert d["theta_per_obs"] == pytest.approx(-math.log(0.9), rel=1e-12)
    assert math.exp(-d["theta_per_obs"]) == pytest.approx(d["phi"], rel=1e-14)
    assert d["n_obs"] == 200 and d["spacing_regular"] is None      # no dates, no calendar claim


def test_the_ar1_estimator_agrees_with_statsmodels():
    from statsmodels.tsa.ar_model import AutoReg

    x = _ar1(np.random.default_rng(7), 400, 0.93)
    d = PR.ar1_diag(x)
    res = AutoReg(x, 1, trend="c").fit()
    assert d["phi"] == pytest.approx(res.params[1], abs=1e-10)
    # AutoReg divides its covariance by nobs rather than nobs - parameters, so its bse is slightly smaller; ours is the
    # textbook OLS standard error and therefore the more conservative of the two (probe: 0.0157698 vs 0.0157303)
    assert d["phi_se"] >= res.bse[1]
    assert d["phi_se"] == pytest.approx(res.bse[1], rel=0.01)


def test_half_life_recovers_a_generated_value_with_calibrated_uncertainty():
    phi = math.exp(-math.log(2) / 10.0)                       # generated half-life is exactly 10 observations
    hls, covered = [], []
    for r in range(300):
        d = PR.ar1_diag(_ar1(np.random.default_rng(3000 + r), 2000, phi))
        hls.append(d["half_life"])
        lo, hi = d["half_life_ci95"]
        covered.append(lo is not None and hi is not None and lo <= 10.0 <= hi)
    # tolerances from evidence/p3_qrp3_probe.py at n = 2000: median 9.86 (-1.4%), coverage 0.945, sd 1.29
    assert np.median(hls) == pytest.approx(10.0, rel=0.05)
    assert 0.88 <= float(np.mean(covered)) <= 0.99
    assert float(np.std(hls, ddof=1)) < 1.6


def test_degenerate_and_non_mean_reverting_spreads_are_named_not_converted():
    assert PR.ar1_diag(np.full(100, 3.0))["status"] == "degenerate_constant"
    growth = 1.02 ** np.arange(200.0)                          # a pure exponential: phi = 1.02 with a near-perfect fit
    d = PR.ar1_diag(growth)
    assert d["status"] == "no_mean_reversion" and d["half_life"] is None and d["phi"] > 1
    d = PR.ar1_diag(_ar1(np.random.default_rng(14), 2000, -0.5))
    assert d["status"] == "oscillatory_or_inadmissible" and d["half_life"] is None
    assert PR.ar1_diag(np.arange(9.0))["status"] == "insufficient_data"
    assert PR.ar1_diag(np.r_[np.zeros(50), np.nan])["status"] == "non_finite_input"
    # half_life() keeps its old contract: the point estimate or None, never a fabricated number
    assert PR.half_life(growth) is None and PR.half_life(1.0 + 0.5 * np.arange(100.0)) is None


def test_a_random_walk_gets_a_wide_interval_instead_of_a_confident_half_life():
    d = PR.ar1_diag(_ar1(np.random.default_rng(12), 2000, 1.0))       # a seeded random walk, no mean reversion
    assert d["phi"] > 0.98
    assert d["half_life"] is not None and d["half_life"] > 40          # an ~100-session "half-life" that is not there
    assert d["half_life_ci95"][1] is None or d["half_life_ci95"][1] > 200   # the data do not pin it down
    assert d["half_life_se"] > 0.2 * d["half_life"]


def test_missing_sessions_are_diagnosed_and_get_no_calendar_half_life():
    dates = sun_thu_sessions(date(2024, 1, 7), 500)
    x = _ar1(np.random.default_rng(22), 500, math.exp(-math.log(2) / 12.0))
    d = PR.ar1_diag(x, dates)
    assert d["spacing_regular"] is True and d["max_gap_days"] == 3          # Sun-Thu weeks: three-day weekend gaps
    assert d["mean_gap_days"] == pytest.approx(1.396794, abs=1e-5)          # 697 calendar days over 499 gaps
    assert d["half_life_calendar_days"] == pytest.approx(d["half_life"] * d["mean_gap_days"], rel=1e-12)
    assert d["theta_per_day"] == pytest.approx(d["theta_per_obs"] / d["mean_gap_days"], rel=1e-12)
    keep = [i for i in range(500) if not 200 <= i < 240]                    # a 40-session block is missing
    g = PR.ar1_diag(x[keep], [dates[i] for i in keep])
    assert g["spacing_regular"] is False and g["max_gap_days"] >= 40
    assert g["status"] == "mean_reverting"                                  # the per-observation estimate still exists
    assert g["half_life_calendar_days"] is None and g["theta_per_day"] is None and "irregular" in g["note"]
    with pytest.raises(ValueError):
        PR.ar1_diag(x, dates[:-1])


def test_the_screen_reports_half_life_uncertainty_and_calendar_units():
    panel = synthetic_panel(**GEN)
    scr = PR.screen(panel, _p(), 500)                                       # screen() is train-only (invariance above)
    for k in ("phi", "phi_se", "half_life_se", "half_life_ci95_low", "half_life_ci95_high", "half_life_status",
              "half_life_calendar_days", "spacing_mean_gap_days", "spacing_regular",
              "half_life_interval_leaves_band"):
        assert k in scr.columns, k
    sel = scr[scr["selected"]]
    assert len(sel) == 2
    for _, r in sel.iterrows():                                            # generated at pair_half_life = 5
        assert r["half_life_status"] == "mean_reverting" and 3.0 < r["half_life"] < 8.0
        assert r["half_life_ci95_low"] < r["half_life"] < r["half_life_ci95_high"]
        assert r["spacing_regular"] is True and r["half_life_calendar_days"] is not None
        assert r["half_life_calendar_days"] == pytest.approx(r["half_life"] * r["spacing_mean_gap_days"], rel=1e-12)


def test_the_summary_counts_selected_pairs_whose_half_life_interval_leaves_the_band():
    panel = synthetic_panel(**GEN)
    tight = PR.run(panel, _p(min_half_life=2.0, max_half_life=6.0), 0, COST)
    flagged = tight.artifacts["pair_screen"].query("selected")["half_life_interval_leaves_band"]
    # generated at 5.0 with ~500 training sessions: the interval reaches past 6, so the point estimate passes the band
    # while its uncertainty does not — counted, never hidden, and selection itself is unchanged
    assert tight.summary["pairs_selected"] == 2 and int(flagged.sum()) == 2
    assert tight.summary["selected_half_life_interval_outside_band"] == 2
    wide = PR.run(panel, _p(min_half_life=2.0, max_half_life=60.0), 0, COST)
    assert wide.summary["selected_half_life_interval_outside_band"] == 0


def test_a_broken_hedge_relationship_in_the_test_window_is_flagged():
    panel = synthetic_panel(**GEN)
    n_train = 500
    close = panel.close.copy()
    col = close.columns.get_loc("SYN02")
    close.iloc[n_train:, col] = np.exp(2.0 * np.log(close.iloc[n_train:, col].to_numpy()))   # hedge ratio halves
    broken = ResearchPanel("SYNTHETIC", close, panel.withheld, panel.volume)
    st = PR.stability(broken, PR.screen(panel, _p(), n_train).query("selected"), n_train).set_index("pair")
    row = st.loc["SYN01/SYN02"]
    assert row["test_beta"] == pytest.approx(row["train_beta"] / 2, rel=0.1)
    assert bool(row["beta_change_flag"]) is True
    assert st.loc["SYN03/SYN04", "test_beta"] == pytest.approx(st.loc["SYN03/SYN04", "train_beta"], rel=0.15)
    assert bool(st.loc["SYN03/SYN04", "beta_change_flag"]) is False           # the untouched pair is not flagged

