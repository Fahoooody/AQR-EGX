"""Verification of the quant engines against INDEPENDENT expectations.

SYNTHETIC EVIDENCE ONLY: every input here is constructed or seeded; passing these tests does not validate any
investment performance, edge or data. Each expected value comes from the construction of the input, a closed form,
brute force or a perturbation property, never from calling the code under test a second way:

1. maximum Sharpe: the tangency closed form, a brute-force simplex grid under bounds, and the summary recomputed;
2. momentum: the liquidity screen on a panel whose median traded value is known by construction (``>=`` boundary), and
   the walk-forward chronology, a causality perturbation and a dominated-variant selection;
3. pairs: z-score thresholds, next-session fills, quantities, costs and borrow computed by hand;
4. Monte Carlo: the dependence the generators must keep (cross-correlation, lag-1 autocorrelation of a block bootstrap
   is phi * (1 - 1/L)) and no block across a gap;
5. ``egxlab quant verify`` detects a damaged artifact and says which experiment and artifact.
"""
from __future__ import annotations

import json
import math
import shutil
import sqlite3
import subprocess
import sys
from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from egxlab import cli
from egxlab.quant import frontier as FR
from egxlab.quant import momentum as MO
from egxlab.quant import montecarlo as MC
from egxlab.quant import pairs as PA
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions, synthetic_panel
from egxlab.quant.workbench import validate_params


# ============================================================================================ 1. maximum Sharpe
def _fp(**kw):
    return validate_params(FR.SPEC, kw)


MU3 = np.array([0.08, 0.12, 0.06])
COV3 = np.array([[0.04, 0.006, 0.004], [0.006, 0.09, 0.012], [0.004, 0.012, 0.0225]])
MU4 = np.array([0.07, 0.11, 0.05, 0.09])
COV4 = np.array([[0.04, 0.006, 0.004, 0.002], [0.006, 0.09, 0.012, 0.01],
                 [0.004, 0.012, 0.0225, 0.003], [0.002, 0.01, 0.003, 0.0625]])


def _series(mu, cov):
    idx = [f"A{i}" for i in range(len(mu))]
    return pd.Series(mu, idx), pd.DataFrame(cov, idx, idx)


@pytest.mark.parametrize("mu,cov", [(MU3, COV3), (MU4, COV4)], ids=["3 assets", "4 assets"])
@pytest.mark.parametrize("rf", [0.0, 0.02])
def test_max_sharpe_interior_solution_is_the_tangency_portfolio(mu, cov, rf):
    # closed form: w* = inv(cov)(mu - rf) / sum(...), strictly inside (0, 1) for these inputs
    x = np.linalg.solve(cov, mu - rf)
    w_star = x / x.sum()
    assert (w_star > 0.05).all() and (w_star < 0.95).all()
    m, c = _series(mu, cov)
    w, diag = FR.optimise(m, c, pd.DataFrame(), _fp(objective="max_sharpe", risk_free_rate=rf, max_weight=1.0))
    assert diag["status"] == "OPTIMAL"
    assert w.to_numpy() == pytest.approx(w_star, abs=1e-4)


def _simplex_grid(step=0.002):
    n = int(round(1 / step))
    g = np.arange(n + 1)
    i, j = np.meshgrid(g, g, indexing="ij")
    k = n - i - j
    ok = k >= 0
    return np.stack([i[ok], j[ok], k[ok]], axis=1) * step


@pytest.mark.parametrize("rf,lo,hi", [(0.0, 0.0, 0.38), (0.0, 0.0, 0.35), (0.02, 0.1, 0.36), (0.0, 0.1, 0.34)])
def test_max_sharpe_with_binding_concentration_matches_a_brute_force_grid(rf, lo, hi):
    x = np.linalg.solve(COV3, MU3 - rf)
    assert (x / x.sum()).max() > hi                                # the cap really binds on the unconstrained optimum
    grid = _simplex_grid()
    ok = ((grid >= lo - 1e-9) & (grid <= hi + 1e-9)).all(axis=1)
    cand = grid[ok]
    sharpe = (cand @ MU3 - rf) / np.sqrt(np.einsum("ij,jk,ik->i", cand, COV3, cand))
    best = cand[sharpe.argmax()]
    m, c = _series(MU3, COV3)
    w, diag = FR.optimise(m, c, pd.DataFrame(), _fp(objective="max_sharpe", risk_free_rate=rf, min_weight=lo,
                                                    max_weight=hi))
    assert diag["status"] == "OPTIMAL"
    w = w.to_numpy()
    engine_sharpe = (w @ MU3 - rf) / math.sqrt(w @ COV3 @ w)
    assert engine_sharpe >= sharpe.max() - 1e-6                     # the continuous optimum is never below the grid's
    assert np.abs(w - best).max() < 0.01
    assert (w >= lo - 1e-9).all() and (w <= hi + 1e-9).all() and w.sum() == pytest.approx(1.0, abs=1e-9)


def test_max_sharpe_end_to_end_weights_and_summary_sharpe_are_consistent():
    panel = synthetic_panel(seed=1, n_assets=4, n_sessions=500)
    res = FR.run(panel, _fp(objective="max_sharpe", max_weight=0.5, cash_weight=0.1, risk_free_rate=0.0), 0,
                 CostAssumptions())
    assert res.summary["status"] == "OPTIMAL"
    sel = res.artifacts["weights"]["selected"]
    risky = sel.drop("CASH")
    assert (risky >= 0).all() and (risky <= 0.5 * 0.9 + 1e-9).all()
    assert sel["CASH"] == pytest.approx(0.1, abs=1e-12) and sel.sum() == pytest.approx(1.0, abs=1e-9)
    # recompute the Sharpe from the stored estimates and covariance (the risky sleeve alone: cash is excluded)
    mu = res.artifacts["estimates"]["expected_return_ann"].reindex(risky.index).to_numpy()
    cov = res.artifacts["covariance_ann"].reindex(index=risky.index, columns=risky.index).to_numpy()
    w = risky.to_numpy() / 0.9
    assert w.sum() == pytest.approx(1.0, abs=1e-9)
    assert res.summary["risky_sharpe_ann"] == pytest.approx((w @ mu - 0.0) / math.sqrt(w @ cov @ w), rel=1e-9)
    assert res.summary["risky_expected_return_ann"] == pytest.approx(w @ mu, rel=1e-9)
    # the total figures are the same weights with the 10% cash sleeve added at the assumed 0% cash rate
    assert res.summary["total_expected_return_ann"] == pytest.approx(0.9 * (w @ mu), rel=1e-9)
    assert res.summary["total_volatility_ann"] == pytest.approx(0.9 * math.sqrt(w @ cov @ w), rel=1e-9)
    assert res.summary["total_sharpe_ann"] == pytest.approx(res.summary["risky_sharpe_ann"], rel=1e-9)


# ================================================================================================== 2. momentum
def _qh(tmp_path):
    return {"qhome": QuantHome(tmp_path / "q")}


def _mp(**kw):
    return validate_params(MO.SPEC, kw)


def _panel_from(closes: dict[str, list[float]], volumes: dict[str, list[float]], start=date(2024, 1, 7)):
    n = len(next(iter(closes.values())))
    idx = pd.Index(sun_thu_sessions(start, n), name="session")
    close = pd.DataFrame(closes, index=idx).astype(float)
    vol = pd.DataFrame(volumes, index=idx).astype(float)
    return ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=idx, columns=close.columns), vol,
                         {c: "constructed" for c in close.columns}, {"generator": "constructed for verification"})


# prices (in cents) that divide 3e8 exactly, so close x volume is EXACTLY EGP 3,000,000.00 for a volume of 3e8 / cents
X_CENTS = [2000, 2500, 3000, 4000, 5000, 6000, 7500, 8000, 10000, 12000, 12500, 15000, 20000, 25000]
TURNOVER = Decimal("3000000")


def _liquidity_panel(n=130):
    xc = [X_CENTS[min(i // 9, len(X_CENTS) - 1)] for i in range(n)]            # never falls: the strongest signal
    close_x = [c / 100 for c in xc]
    # volume pattern 10x, 1x, 1x, 0.5x (period 4): any 5 consecutive sessions hold values {10T,T,T,T/2} plus one repeat,
    # so the MEDIAN is exactly 3,000,000 = T while the MEAN is >= 2.6T and the MIN is T/2 (a mean, max or min filter
    # would each give a different answer at the equal threshold); 1.5e8 / cents is an integer for every price used
    mult = {0: 10 * 3 * 10 ** 8, 1: 3 * 10 ** 8, 2: 3 * 10 ** 8, 3: 15 * 10 ** 7}
    vol_x = [mult[i % 4] // c for i, c in enumerate(xc)]
    closes = {"XX": close_x,
              "B1": [round(30 * 0.999 ** i, 2) for i in range(n)],             # every other asset falls: X ranks first
              "C1": [round(40 * 0.9985 ** i, 2) for i in range(n)],
              "D1": [round(25 * 0.999 ** i, 2) for i in range(n)]}
    vols = {"XX": vol_x, "B1": [1_000_000] * n, "C1": [1_000_000] * n, "D1": [1_000_000] * n}
    return _panel_from(closes, vols), xc, vol_x


LIQ = dict(lookback=15, skip=0, rebalance=5, top_k=1, liq_window=5, n_folds=2, min_train=20, holdout_sessions=0,
           initial_cash=100_000.0, benchmark="none")


def _bought(tmp_path, panel, min_adv):
    res = MO.run(panel, _mp(**LIQ, min_adv_egp=min_adv), 0, CostAssumptions(), _qh(tmp_path))
    t = res.artifacts["trades"]
    return set(t.loc[t["side"] == "BUY", "security"]), len(t)


def test_liquidity_screen_uses_the_median_traded_value_and_admits_the_equal_boundary(tmp_path):
    panel, xc, vol_x = _liquidity_panel()
    # by hand: X's traded value in every session, and the median/mean of every 5-session window ending on a session
    tv = [Decimal(str(c / 100)) * v for c, v in zip(xc, vol_x)]
    for i in range(len(tv)):
        window = tv[max(0, i - 4):i + 1]
        if len(window) == 5:
            assert sorted(window)[2] == TURNOVER                                     # median exactly the threshold
            assert sum(window) / 5 > TURNOVER * Decimal("2.5")                       # mean/max would be far above
            assert min(window) == TURNOVER / 2                                       # and the min far below
    assert (panel.close.drop(columns="XX").to_numpy() * panel.volume.drop(columns="XX").to_numpy() > 10 ** 7).all()

    # unrestricted: X has the strongest momentum at every decision and is held
    held0, n0 = _bought(tmp_path, panel, 0.0)
    assert "XX" in held0 and n0 > 0
    # threshold exactly equal to X's median: the rule is liquidity >= min_adv_egp, so X stays eligible
    heldeq, _ = _bought(tmp_path, panel, float(TURNOVER))
    assert "XX" in heldeq
    # one centime above the median (still far below X's mean): X is excluded at every decision, others are traded
    held_above, n_above = _bought(tmp_path, panel, float(TURNOVER) + 0.01)
    assert "XX" not in held_above and n_above > 0 and held_above <= {"B1", "C1", "D1"}
    # one centime below the median: eligible again
    heldbelow, _ = _bought(tmp_path, panel, float(TURNOVER) - 0.01)
    assert "XX" in heldbelow


# ------------------------------------------------------------------------------------------- walk-forward
WF = dict(lookback=15, skip=0, rebalance=10, top_k=2, grid_top_k=[1, 3], n_folds=4, min_train=40, holdout_sessions=0,
          liq_window=5, benchmark="none")


def _folds(res) -> pd.DataFrame:
    f = res.artifacts["walk_forward_folds"].copy()
    return f


def test_walk_forward_folds_are_chronological_and_selection_uses_only_earlier_data(tmp_path):
    base = synthetic_panel(seed=11, n_assets=5, n_sessions=300, momentum=0.5)
    sessions = [d.isoformat() for d in base.sessions]
    p = _mp(**WF)
    a = MO.run(base, p, 3, CostAssumptions(), _qh(tmp_path / "a"))
    fa = _folds(a)
    assert len(fa) == 4 and list(fa["fold"]) == [0, 1, 2, 3]

    # chronology, read from the dates the folds report against the panel's own calendar
    tests = [(f["test"][0], f["test"][1]) for _, f in fa.iterrows()]
    trains = [(f["train"][0], f["train"][1], f["train"][2]) for _, f in fa.iterrows()]
    for (t0, t1), (_, tr_last, _) in zip(tests, trains):
        assert tr_last < t0 <= t1
    for k in range(3):
        assert tests[k][1] < tests[k + 1][0]                                         # test windows never overlap
        assert sessions.index(tests[k + 1][0]) == sessions.index(tests[k][1]) + 1     # and tile the later sessions
        assert trains[k][2] < trains[k + 1][2] and trains[k][0] == trains[0][0]       # expanding window, same start
    # the last session has no next-session return (label horizon 1): it is immature, so the last test ends the day before
    assert tests[-1][1] == sessions[-2] and fa.loc[3, "n_immature_test"] == 1
    for _, f in fa.iterrows():
        cut = f["training_cutoff"]
        assert f["train"][1] < cut < f["test"][0]                                    # label horizon 1: purged
        assert sessions.index(f["test"][0]) == sessions.index(cut) + 1               # test starts right after the cutoff
        assert f["n_purged"] >= 1 and f["n_embargoed"] == 0
        assert f["selected_variant"] in (0, 1, 2)

    # perturbation: scale every return from fold k's test start onward by a random factor; the choices of folds 0..k
    # (and their training Sharpe, a function of earlier data only) must not move; the later fold must see the change
    k = 2
    cut_date = pd.Timestamp(fa.loc[k, "test"][0]).date()
    rng = np.random.default_rng(2026)
    r = base.close.pct_change().copy()
    after = [d >= cut_date for d in base.close.index]
    r.loc[after] = r.loc[after].to_numpy() * rng.uniform(0.3, 2.5, size=(sum(after), r.shape[1]))
    closes = base.close.copy()
    first_after = after.index(True)
    for i in range(first_after, len(closes)):
        closes.iloc[i] = closes.iloc[i - 1].to_numpy() * (1 + r.iloc[i].to_numpy())
    assert (closes.iloc[:first_after].to_numpy() == base.close.iloc[:first_after].to_numpy()).all()
    assert not np.allclose(closes.iloc[first_after:].to_numpy(), base.close.iloc[first_after:].to_numpy())
    other = ResearchPanel("SYNTHETIC", closes, base.withheld, base.volume, base.knowledge,
                          {**base.provenance, "perturbed_after": cut_date.isoformat()})
    b = MO.run(other, p, 3, CostAssumptions(), _qh(tmp_path / "b"))
    fb = _folds(b)
    for j in range(k + 1):
        assert fb.loc[j, "test"] == fa.loc[j, "test"] and fb.loc[j, "train"] == fa.loc[j, "train"]
        assert fb.loc[j, "selected_variant"] == fa.loc[j, "selected_variant"]
        assert fb.loc[j, "train_sharpe"] == pytest.approx(fa.loc[j, "train_sharpe"], rel=1e-12, abs=1e-15)
    assert fb.loc[k + 1, "train_sharpe"] != pytest.approx(fa.loc[k + 1, "train_sharpe"], rel=1e-9)


def _dominance_panel(n=240):
    def path(start, drift, seed):
        z = np.random.default_rng(seed).normal(0, 0.002, n)
        return [round(float(x), 2) for x in start * np.exp(np.cumsum(drift + z))]
    return _panel_from({"AA": path(30, 0.004, 1), "BB": path(40, -0.004, 2), "CC": path(40, -0.004, 3)},
                       {c: [5_000_000] * n for c in ("AA", "BB", "CC")})


@pytest.mark.parametrize("top_k,grid,expected", [(1, [3], 0), (3, [1], 1)], ids=["best is the base", "best is the grid"])
def test_a_variant_that_dominates_every_training_window_is_selected_in_every_fold(tmp_path, top_k, grid, expected):
    # AA rises 0.4% a day, BB and CC fall 0.4% a day: holding only AA (top_k=1) beats holding all three in any window
    panel = _dominance_panel()
    p = _mp(lookback=15, skip=0, rebalance=5, top_k=top_k, grid_top_k=grid, n_folds=3, min_train=40,
            holdout_sessions=0, liq_window=5, benchmark="none")
    res = MO.run(panel, p, 0, CostAssumptions(), _qh(tmp_path))
    f = _folds(res)
    assert len(f) == 3 and set(f["selected_variant"]) == {expected}
    assert (f["train_sharpe"] > 0).all()


# ===================================================================================================== 3. pairs
ALPHA, BETA, MEAN, SD = 0.10, 0.8, 0.03, 0.02
PB = 50.0
N_TRAIN, N_SESSIONS = 5, 30


def _pa(z: float) -> float:
    """The A close whose fixed-normalised z is ``z``: z = (log A - ALPHA - BETA log B - MEAN) / SD."""
    return math.exp(z * SD + MEAN + ALPHA + BETA * math.log(PB))


def _z_of(pa: float) -> float:
    s = math.log(pa) - ALPHA - BETA * math.log(PB)
    return (s - MEAN) / SD


def _pairs_play(zs: list[float], pins: dict[str, int] | None = None, cost: CostAssumptions | None = None, **over):
    """Drive z to ``zs[k]`` at the k-th test session (offset k; z = 0 before, the last z held after). ``pins`` makes a threshold exactly equal
    to |actual z| of the given offset, so boundary cases are exact in floating point."""
    z_all = [0.0] * N_TRAIN + list(zs) + [zs[-1]] * (N_SESSIONS - N_TRAIN - len(zs))      # the last z is held
    pa = [_pa(z) for z in z_all]
    idx = pd.Index(sun_thu_sessions(date(2024, 1, 7), N_SESSIONS), name="session")
    close = pd.DataFrame({"AA": pa, "BB": [PB] * N_SESSIONS}, index=idx)
    panel = ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=idx, columns=close.columns), None)
    p = dict(validate_params(PA.SPEC, {"max_pairs": 1, "gross_per_pair": 0.5, "max_hold": 1000}))
    p.update(over)
    actual = [_z_of(x) for x in pa]
    for name, off in (pins or {}).items():
        p[name] = abs(actual[N_TRAIN + off])
    sel = pd.DataFrame([{"pair": "AA/BB", "a": "AA", "b": "BB", "alpha": ALPHA, "beta": BETA, "mean": MEAN, "sd": SD}])
    tdf, cdf, st = PA.simulate(panel, sel, p, cost or CostAssumptions(borrow_bps_annual=0.0), N_TRAIN)
    return tdf, cdf, st, panel, actual, p


def _offset_of(panel, trades_session: str) -> int:
    return [d.isoformat() for d in panel.sessions].index(trades_session) - N_TRAIN


def _budget(p):
    return p["initial_cash"] / p["max_pairs"] * p["gross_per_pair"]


def test_pairs_entry_at_exactly_entry_z_fills_next_session_and_just_below_does_not():
    E = 2.0
    zs = [0, 0, E * (1 - 1e-9), 0, 0, 0, E, 1.5, 1.5, 1.5]                  # just below at offset 2; equal at offset 6
    tdf, _, st, panel, actual, p = _pairs_play(zs, pins={"entry_z": 6})
    assert actual[N_TRAIN + 2] < p["entry_z"] <= actual[N_TRAIN + 6] and p["entry_z"] == actual[N_TRAIN + 6]
    assert len(tdf) == 2                                                     # only the boundary session traded
    assert set(tdf["session"]) == {panel.sessions[N_TRAIN + 7].isoformat()}  # signal at offset 6, fill at offset 7
    close = panel.close
    pa7, pb7 = float(close["AA"].iloc[N_TRAIN + 7]), float(close["BB"].iloc[N_TRAIN + 7])
    a, b = tdf.iloc[0], tdf.iloc[1]
    # z > 0: the spread is rich -> short A (value N / beta), long B (value N); both at the NEXT session's close
    assert (a["security"], a["side"], a["price"]) == ("AA", "SELL", pa7)
    assert (b["security"], b["side"], b["price"]) == ("BB", "BUY", pb7)
    assert a["quantity"] == math.floor(_budget(p) / BETA / pa7) and b["quantity"] == math.floor(_budget(p) / pb7)
    assert a["reason"].startswith("entry") and st["failed_fills"] == 0


def test_pairs_negative_entry_is_symmetric_and_quantities_follow_the_hedge_ratio():
    E = 2.0
    zs = [0, 0, -E, 1.5 * -1, -1.5, -1.5]
    tdf, _, _, panel, actual, p = _pairs_play(zs, pins={"entry_z": 2})
    assert p["entry_z"] == abs(actual[N_TRAIN + 2])
    assert len(tdf) == 2 and set(tdf["session"]) == {panel.sessions[N_TRAIN + 3].isoformat()}
    pa3, pb3 = float(panel.close["AA"].iloc[N_TRAIN + 3]), float(panel.close["BB"].iloc[N_TRAIN + 3])
    a, b = tdf.iloc[0], tdf.iloc[1]
    # z < 0: the spread is cheap -> long A (value N), short B (value beta N)
    assert (a["security"], a["side"], a["price"]) == ("AA", "BUY", pa3)
    assert (b["security"], b["side"], b["price"]) == ("BB", "SELL", pb3)
    assert a["quantity"] == math.floor(_budget(p) / pa3) and b["quantity"] == math.floor(BETA * _budget(p) / pb3)
    assert (b["quantity"] * pb3) / (a["quantity"] * pa3) == pytest.approx(BETA, rel=1e-3)   # hedge ratio, up to whole shares


def test_pairs_never_enter_at_or_beyond_stop_z_but_do_just_below_it():
    S = 4.0
    zs = [0, 0, S, 0, 1.5 * S, 0, 0, S * (1 - 1e-9), S * (1 - 1e-9), S * (1 - 1e-9)]
    tdf, _, _, panel, actual, p = _pairs_play(zs, pins={"stop_z": 2})
    assert p["stop_z"] == abs(actual[N_TRAIN + 2]) > actual[N_TRAIN + 7] > p["entry_z"]
    # offset 2 (== stop) and 4 (> stop) do not enter; offset 7 (just below) does, filled at offset 8
    assert len(tdf) == 2 and set(tdf["session"]) == {panel.sessions[N_TRAIN + 8].isoformat()}
    assert tdf.iloc[0]["reason"].startswith("entry")


def _hold_then(path_after_entry: list[float], dirn: int, pins: dict[str, int], **over):
    """Enter at offset 2 (|z| = 2.5, fill at offset 3), then follow ``path_after_entry`` from offset 3."""
    zs = [0, 0, 2.5 * dirn] + [x * dirn if isinstance(x, float) else x for x in path_after_entry]
    return _pairs_play(zs, pins=pins, **over)


@pytest.mark.parametrize("dirn", [1, -1], ids=["rich spread (short A)", "cheap spread (long A)"])
def test_pairs_exit_at_exactly_exit_z_but_not_just_outside_it(dirn):
    X = 0.5
    # offset 4: just OUTSIDE exit (still open); offset 6: |z| == exit_z -> exit signal, fill at offset 7
    path = [1.0, X * (1 + 1e-9), 1.0, X, 1.0, 1.0]
    tdf, _, _, panel, actual, p = _hold_then(path, dirn, pins={"exit_z": 6})
    assert p["exit_z"] == abs(actual[N_TRAIN + 6]) < abs(actual[N_TRAIN + 4])
    assert [(r["session"], r["reason"][:4]) for _, r in tdf.iterrows()] == \
        [(panel.sessions[N_TRAIN + 3].isoformat(), "entr")] * 2 + [(panel.sessions[N_TRAIN + 7].isoformat(), "exit")] * 2
    entry, exit_ = tdf.iloc[:2], tdf.iloc[2:]
    # the exit closes exactly what was opened, at the exit session's closes
    assert list(exit_["security"]) == list(entry["security"])
    assert list(exit_["quantity"]) == list(entry["quantity"])
    assert list(exit_["side"]) == ["SELL" if s == "BUY" else "BUY" for s in entry["side"]]
    assert list(exit_["price"]) == [float(panel.close[s].iloc[N_TRAIN + 7]) for s in exit_["security"]]


def test_pairs_exit_when_z_crosses_to_the_other_side_of_the_band():
    # documented rule: an open short-spread position exits when z <= exit_z, a long-spread one when z >= -exit_z, so a
    # move THROUGH the band exits too
    tdf, _, _, panel, _, _ = _hold_then([1.0, -1.0, -1.0], 1, pins={})
    assert set(tdf["session"]) == {panel.sessions[N_TRAIN + 3].isoformat(), panel.sessions[N_TRAIN + 5].isoformat()}
    tdf, _, _, panel, _, _ = _hold_then([1.0, -1.0, -1.0], -1, pins={})      # actual z: -2.5, then -1.0, +1.0
    assert set(tdf["session"]) == {panel.sessions[N_TRAIN + 3].isoformat(), panel.sessions[N_TRAIN + 5].isoformat()}


@pytest.mark.parametrize("dirn", [1, -1])
def test_pairs_stop_at_or_beyond_stop_z_closes_the_position_and_just_below_does_not(dirn):
    S = 4.0
    # offset 4: just below the stop (holds, even though it keeps diverging); offset 5: == stop -> stopped, fill at 6
    path = [1.0, S * (1 - 1e-9), S]
    tdf, _, _, panel, actual, p = _hold_then(path, dirn, pins={"stop_z": 5})
    assert abs(actual[N_TRAIN + 4]) < p["stop_z"] == abs(actual[N_TRAIN + 5])
    stops = tdf[tdf["reason"].str.startswith("stop")]
    assert len(stops) == 2 and set(stops["session"]) == {panel.sessions[N_TRAIN + 6].isoformat()}
    assert len(tdf) == 4
    # beyond the stop
    tdf, _, _, panel, _, _ = _hold_then([1.0, 1.7 * S], dirn, pins={})
    assert set(tdf[tdf["reason"].str.startswith("stop")]["session"]) == {panel.sessions[N_TRAIN + 5].isoformat()}


@pytest.mark.parametrize("H", [1, 3, 4, 7])
def test_pairs_max_hold_signal_after_max_hold_sessions_fills_one_session_later(H):
    # entry filled at offset 3 ("since"); z stays between exit and stop; the max-hold SIGNAL is raised once H sessions
    # have passed since the fill (offset 3 + H) and, like every signal, FILLS at the next session (offset 3 + H + 1),
    # so the position is held H + 1 sessions between fills; never earlier
    tdf, _, _, panel, _, _ = _hold_then([1.5] * 14, 1, pins={}, max_hold=H)
    sessions = [r["session"] for _, r in tdf.iterrows()]
    assert sessions == [panel.sessions[N_TRAIN + 3].isoformat()] * 2 + [panel.sessions[N_TRAIN + 3 + H + 1].isoformat()] * 2
    assert all(r["reason"] == "max hold" for _, r in tdf.iloc[2:].iterrows())


@pytest.mark.parametrize("dirn", [1, -1])
def test_pairs_costs_borrow_and_cash_match_a_hand_calculation(dirn):
    cost = CostAssumptions(spread_bps=10.0, slippage_bps=5.0, borrow_bps_annual=400.0)
    # enter at offset 2 (fill 3), hold, exit when z returns to 0 at offset 6 (fill 7)
    tdf, cdf, st, panel, _, p = _pairs_play([0, 0, 2.5 * dirn, 1.5 * dirn, 1.5 * dirn, 1.5 * dirn, 0.0, 0.0, 0.0],
                                            cost=cost)
    assert len(tdf) == 4
    fee, bps = 2.0, (10.0 + 5.0) / 1e4
    for _, t in tdf.iterrows():
        assert t["notional"] == pytest.approx(t["quantity"] * t["price"])
        assert t["costs"] == pytest.approx(fee + t["notional"] * bps, rel=1e-12)       # EGP 2 + 15 bps of the notional
    assert st["fees"] == pytest.approx(4 * fee) and st["spread_slippage"] == pytest.approx(tdf["notional"].sum() * bps)

    # borrow: the short leg, per session from the session after the fill through the exit session, on the PREVIOUS close
    short_sec = "AA" if dirn == 1 else "BB"
    q = float(tdf[(tdf["security"] == short_sec)].iloc[0]["quantity"])
    expected = 0.0
    for off in range(4, 8):
        d, d0 = panel.sessions[N_TRAIN + off], panel.sessions[N_TRAIN + off - 1]
        prev_close = float(panel.close[short_sec].iloc[N_TRAIN + off - 1])
        expected += q * prev_close * 400.0 / 1e4 * (d - d0).days / 365.0
    assert st["borrow"] == pytest.approx(expected, rel=1e-12) and expected > 0

    # cash: flat at the end, so equity = cash = initial + sells - buys - fees/spread/slippage - borrow
    sells = tdf.loc[tdf["side"] == "SELL", "notional"].sum()
    buys = tdf.loc[tdf["side"] == "BUY", "notional"].sum()
    assert cdf["open_pairs"].iloc[-1] == 0 and cdf["long_value"].iloc[-1] == 0 == cdf["short_liability"].iloc[-1]
    assert cdf["equity"].iloc[-1] == pytest.approx(p["initial_cash"] + sells - buys - tdf["costs"].sum() - expected,
                                                   rel=1e-12)
    # the two legs are fills of the same session
    assert tdf["session"].iloc[0] == tdf["session"].iloc[1] and tdf["session"].iloc[2] == tdf["session"].iloc[3]


# ============================================================================================ 4. Monte Carlo
RHO, PHI, SIGMA = 0.7, 0.4, 0.01


def _ar1_panel(n=20_000, n_assets=3, seed=42):
    """Returns r_t = phi r_{t-1} + e_t with cross-correlated e (rho): the stationary cross-correlation is rho and the
    lag-1 autocorrelation of each asset is phi, by construction."""
    rng = np.random.default_rng(seed)
    sigma = SIGMA * math.sqrt(1 - PHI ** 2)                                     # unit stationary variance x SIGMA^2
    cov = sigma ** 2 * (np.full((n_assets, n_assets), RHO) + np.eye(n_assets) * (1 - RHO))
    e = rng.multivariate_normal(np.zeros(n_assets), cov, size=n)
    r = np.zeros((n, n_assets))
    for t in range(1, n):
        r[t] = PHI * r[t - 1] + e[t]
    idx = pd.Index(sun_thu_sessions(date(2024, 1, 7), n), name="session")
    close = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=idx, columns=[f"S{i}" for i in range(n_assets)])
    return ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=idx, columns=close.columns), None)


@pytest.fixture(scope="module")
def ar1():
    return _ar1_panel()


def _mp4(**kw):
    return validate_params(MC.SPEC, kw)


def _offdiag(m):
    return m[np.triu_indices_from(m, 1)]


def _acf1_of(R, i):
    x, y = R[:, :-1, i].ravel(), R[:, 1:, i].ravel()
    return float(np.corrcoef(x, y)[0, 1]), len(x)


def test_the_constructed_panel_has_the_stated_dependence(ar1):
    r = ar1.returns().to_numpy()[1:]
    corr = np.corrcoef(r, rowvar=False)
    assert _offdiag(corr) == pytest.approx([RHO] * 3, abs=0.02)
    for i in range(3):
        assert np.corrcoef(r[:-1, i], r[1:, i])[0, 1] == pytest.approx(PHI, abs=0.03)


@pytest.mark.parametrize("block_len", [10.0, 1.0])
def test_historical_block_keeps_cross_correlation_and_lag1_autocorrelation_phi_times_one_minus_one_over_L(ar1, block_len):
    r = ar1.returns().to_numpy()[1:]
    corr_hat = np.corrcoef(r, rowvar=False)
    phi_hat = np.array([np.corrcoef(r[:-1, i], r[1:, i])[0, 1] for i in range(3)])
    p = _mp4(method="historical_block", block_len=block_len, n_paths=4000, horizon=100)
    R, gen = MC.scenarios(ar1, p, np.random.default_rng(7))
    assert R.shape == (4000, 100, 3) and np.isfinite(R).all()
    sim_corr = np.corrcoef(R.reshape(-1, 3), rowvar=False)
    assert np.abs(_offdiag(sim_corr) - _offdiag(corr_hat)).max() < 0.01
    # a join occurs with probability 1/L at each step; a lag-1 pair inside a block keeps the sample's phi, a pair across
    # a join is two independent draws (autocorrelation 0): E[acf1] = phi_hat * (1 - 1/L)
    n_pairs = 4000 * 99
    se = 1.5 / math.sqrt(n_pairs)                                                   # conservative: pairs overlap in blocks
    for i in range(3):
        acf, n = _acf1_of(R, i)
        assert n == n_pairs
        assert acf == pytest.approx(phi_hat[i] * (1 - 1 / block_len), abs=6 * se)
    if block_len == 1.0:
        assert gen["joins_per_path"] == 100.0                                       # every step starts a new block
    else:
        # the first block starts at step 0, then each of the 99 later steps starts one with probability 1/L
        assert gen["joins_per_path"] == pytest.approx(1 + 99 / block_len, rel=0.02)
        # and a naive "no joins" model (phi itself) is clearly rejected
        assert abs(_acf1_of(R, 0)[0] - phi_hat[0]) > 6 * se


@pytest.mark.parametrize("method", ["parametric_normal", "parametric_t"])
def test_parametric_scenarios_keep_correlation_and_have_no_serial_dependence(ar1, method):
    lr = np.log1p(ar1.returns().to_numpy()[1:])
    corr_hat = np.corrcoef(lr, rowvar=False)
    p = _mp4(method=method, t_df=5.0, n_paths=4000, horizon=100)
    R, gen = MC.scenarios(ar1, p, np.random.default_rng(11))
    sim = np.log1p(R)
    assert np.abs(_offdiag(np.corrcoef(sim.reshape(-1, 3), rowvar=False)) - _offdiag(corr_hat)).max() < 0.01
    n_pairs = 4000 * 99
    for i in range(3):
        acf, _ = _acf1_of(sim, i)
        assert abs(acf) < 6 / math.sqrt(n_pairs)                                    # i.i.d.: 0 up to sampling error


def test_historical_blocks_never_straddle_a_gap_or_a_withheld_return():
    n = 200
    rng = np.random.default_rng(3)
    r = rng.normal(0.0005, 0.01, (n, 3))
    close = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=pd.Index(sun_thu_sessions(date(2024, 1, 7), n), name="session"),
                         columns=["S0", "S1", "S2"])
    close.iloc[50, 1] = np.nan                                                      # a missing close: returns 50 and 51 unusable
    withheld = pd.DataFrame(False, index=close.index, columns=close.columns)
    withheld.iloc[120, 2] = True                                                    # a masked return on row 120
    panel = ResearchPanel("SYNTHETIC", close, withheld, None)
    hand_runs = [(1, 49), (52, 119), (121, 199)]                                    # by hand, row 0 has no prior close
    assert panel.valid_blocks() == hand_runs
    bad = {0, 50, 51, 120}

    idx, new = MC.run_respecting_indices(hand_runs, 150, 12.0, 400, np.random.default_rng(5))
    assert not (set(idx.ravel().tolist()) & bad)                                   # an unusable row is never sampled
    run_of = {i: k for k, (a, b) in enumerate(hand_runs) for i in range(a, b + 1)}
    a, b = idx[:, :-1], idx[:, 1:]
    inside = ~new[:, 1:]                                                            # positions continuing a block
    assert np.all(b[inside] == a[inside] + 1)                                       # consecutive source rows ...
    assert all(run_of[int(x)] == run_of[int(y)] for x, y in zip(a[inside], b[inside]))   # ... of the same usable run
    straddle = ((a <= 49) & (b >= 52)) | ((a <= 119) & (a >= 52) & (b >= 121))
    assert not (straddle & inside).any()
    assert np.all(new[:, 1:][b != a + 1])                                           # every discontinuity is a flagged join
    assert new[:, 0].all() and 0 < new[:, 1:].mean() < 0.2

    R, _ = MC.scenarios(panel, _mp4(method="historical_block", block_len=12.0, n_paths=300, horizon=80),
                        np.random.default_rng(1))
    assert np.isfinite(R).all()


# ================================================================================================== 5. quant verify
def _cli(*args):
    cli.main(["--mode", "demo", *args])


@pytest.fixture(scope="module")
def template_home(tmp_path_factory):
    home = tmp_path_factory.mktemp("quant_verify_home")
    _cli("--home", str(home), "quant", "run", "--engine", "montecarlo", "--seed", "7",
         "--panel", json.dumps({"kind": "synthetic", "seed": 1, "n_assets": 3, "n_sessions": 250}),
         "--params", json.dumps({"n_paths": 200, "horizon": 20}))
    _cli("--home", str(home), "quant", "run", "--engine", "options", "--panel", '{"kind": "none"}', "--params", "{}")
    recs = QuantHome(home / "quant_workbench").list()
    assert sorted(r.engine for r in recs) == ["montecarlo", "options"] and all(r.status == "SUCCEEDED" for r in recs)
    return home


def _verify(home):
    out = subprocess.run([sys.executable, "-m", "egxlab.cli", "--mode", "demo", "--home", str(home), "quant", "verify"],
                         capture_output=True, text=True, timeout=240)
    return out.returncode, json.loads(out.stdout)


def _victim(home, engine="montecarlo", artifact="wealth_bands"):
    q = QuantHome(home / "quant_workbench")
    rec = next(r for r in q.list() if r.engine == engine)
    return q, rec, artifact, q.folder / rec.artifacts[artifact]["path"]


def test_verify_is_clean_on_untouched_experiments(template_home):
    code, rep = _verify(template_home)
    assert code == 0 and rep["problems"] == [] and rep["experiments"] == 2
    assert rep["by_status"] == {"SUCCEEDED": 2, "FAILED": 0, "REFUSED": 0}
    assert rep["artifacts_checked"] == sum(len(r.artifacts) for r in QuantHome(template_home / "quant_workbench").list())


def _tamper_flip(path):
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0x01
    path.write_bytes(bytes(data))


def _tamper_append(path):
    path.write_bytes(path.read_bytes() + b"\n")


def _tamper_delete(path):
    path.unlink()


@pytest.mark.parametrize("artifact", ["wealth_bands", "generator"], ids=["table", "json"])
@pytest.mark.parametrize("how", [_tamper_flip, _tamper_append, _tamper_delete],
                         ids=["flip one byte", "append a byte", "delete the file"])
def test_verify_reports_the_damaged_experiment_and_artifact_and_exits_non_zero(template_home, tmp_path, how, artifact):
    home = tmp_path / "home"
    shutil.copytree(template_home, home)
    q, rec, name, path = _victim(home, "montecarlo", artifact)
    other = next(r for r in q.list() if r.engine == "options")
    how(path)
    code, rep = _verify(home)
    assert code == 2
    assert [(p["experiment_id"], p["artifact"]) for p in rep["problems"]] == [(rec.experiment_id, name)]
    assert rep["experiments"] == 2 and rep["by_status"]["SUCCEEDED"] == 2
    assert rep["artifacts_checked"] == len(rec.artifacts) + len(other.artifacts)      # a count taken from the records, not proof the other was checked: see the both-damaged test
    if how is not _tamper_delete:
        assert "sha256" in rep["problems"][0]["problem"]


def test_verify_reports_an_edited_stored_hash(template_home, tmp_path):
    home = tmp_path / "home"
    shutil.copytree(template_home, home)
    q, rec, name, path = _victim(home, "montecarlo", "terminal_quantiles")
    other = next(r for r in q.list() if r.engine == "options")
    con = sqlite3.connect(q.db)
    try:
        (payload,) = con.execute("SELECT payload FROM docs WHERE kind='QuantExperiment' AND id=?",
                                 (rec.experiment_id,)).fetchone()
        body = json.loads(payload)
        assert body["artifacts"][name]["sha256"] == rec.artifacts[name]["sha256"]
        body["artifacts"][name]["sha256"] = "0" * 64                                 # the file is untouched, the record lies
        con.execute("DROP TRIGGER docs_no_update")      # the register is append-only; a tamperer with file access removes that
        con.execute("UPDATE docs SET payload=? WHERE kind='QuantExperiment' AND id=?",
                    (json.dumps(body), rec.experiment_id))
        con.commit()
    finally:
        con.close()
    code, rep = _verify(home)
    assert code == 2
    assert [(p["experiment_id"], p["artifact"]) for p in rep["problems"]] == [(rec.experiment_id, name)]
    assert rep["artifacts_checked"] == len(rec.artifacts) + len(other.artifacts)


def test_liquidity_window_ends_on_the_decision_session():
    # liq_window=1 and a decision every session: the liquidity is the traded value of the decision session itself. X
    # trades EGP 3,000,000 on session J only (otherwise < 1,000,000). With the threshold at 1,000,000 X is eligible
    # at the decision on J alone: bought at J + 1 (next-session fill) and sold at J + 2. A window ending one session
    # earlier would buy at J + 2.
    import tempfile
    from pathlib import Path

    n, J = 100, 60
    xc = [X_CENTS[min(i // 9, len(X_CENTS) - 1)] for i in range(n)]
    vol_x = [3 * 10 ** 8 // c if i == J else 5000 for i, c in enumerate(xc)]
    assert all(xc[i] / 100 * vol_x[i] < 1_000_000 for i in range(n) if i != J) and xc[J] / 100 * vol_x[J] == 3_000_000
    closes = {"XX": [c / 100 for c in xc], "B1": [round(30 * 0.999 ** i, 2) for i in range(n)],
              "C1": [round(40 * 0.9985 ** i, 2) for i in range(n)]}
    panel = _panel_from(closes, {"XX": vol_x, "B1": [1_000_000] * n, "C1": [1_000_000] * n})
    with tempfile.TemporaryDirectory() as d:
        p = _mp(**{**LIQ, "liq_window": 1, "rebalance": 1}, min_adv_egp=1_000_000.0)
        t = MO.run(panel, p, 0, CostAssumptions(), {"qhome": QuantHome(Path(d) / "q")}).artifacts["trades"]
    x = t[t["security"] == "XX"]
    s = [d_.isoformat() for d_ in panel.sessions]
    assert list(x["side"]) == ["BUY", "SELL"] and list(x["session"]) == [s[J + 1], s[J + 2]]


def test_verify_reports_damage_in_every_experiment_not_only_the_first(template_home, tmp_path):
    home = tmp_path / "home"
    shutil.copytree(template_home, home)
    q, mc, mc_name, mc_path = _victim(home, "montecarlo", "wealth_bands")
    opt = next(r for r in q.list() if r.engine == "options")
    opt_name = sorted(opt.artifacts)[0]
    _tamper_flip(mc_path)
    _tamper_append(q.folder / opt.artifacts[opt_name]["path"])
    code, rep = _verify(home)
    assert code == 2
    assert sorted((p["experiment_id"], p["artifact"]) for p in rep["problems"]) ==         sorted([(mc.experiment_id, mc_name), (opt.experiment_id, opt_name)])
