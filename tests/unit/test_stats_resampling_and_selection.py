"""Hand-checked tests for block bootstrap, PSR/DSR and PBO (CSCV)."""
from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import pytest

from egxlab.research import stats as ST

PHI = NormalDist().cdf
INV = NormalDist().inv_cdf


# ------------------------------------------------------------------ bootstrap
@pytest.mark.invariant
@pytest.mark.parametrize("method", ["stationary", "circular"])
def test_synchronized_bootstrap_keeps_cross_section_intact(method):
    rng = np.random.default_rng(0)
    panel = rng.normal(size=(50, 4))
    panel[3, 2] = np.nan                                  # missing bar stays with its row
    samples, idx = ST.synchronized_block_bootstrap(panel, block_len=5, n_boot=30, method=method, seed=3)
    assert samples.shape == (30, 50, 4)
    for b in range(30):
        np.testing.assert_array_equal(samples[b], panel[idx[b]])     # whole rows, same session index for all stocks
    # every resampled row is exactly one original row
    rows = {tuple(np.nan_to_num(r, nan=999.0)) for r in panel}
    assert all(tuple(np.nan_to_num(r, nan=999.0)) in rows for r in samples.reshape(-1, 4))


def test_circular_blocks_are_contiguous_mod_n():
    idx = ST.block_bootstrap_indices(10, 4, 5, "circular", seed=1)
    for row in idx:
        for k in range(0, 10, 4):
            blk = row[k:k + 4]
            assert all((b - a) % 10 == 1 for a, b in zip(blk, blk[1:]))


def test_stationary_mean_block_length():
    idx = ST.block_bootstrap_indices(2000, 10, 4, "stationary", seed=2)
    breaks = np.mean(np.diff(idx, axis=1) % 2000 != 1)
    assert 0.07 < breaks < 0.13                           # new block w.p. 1/10 (plus rare self-continuations)


def test_bootstrap_ci_mean_and_sharpe():
    rng = np.random.default_rng(5)
    r = rng.normal(0.001, 0.01, 500)
    ci = ST.bootstrap_ci(r, "mean", block_len=10, n_boot=500, seed=1)
    assert ci.estimate == pytest.approx(r.mean())
    assert ci.lower < ci.estimate < ci.upper
    ci2 = ST.bootstrap_ci(np.column_stack([r, 2 * r]), "sharpe", block_len=10, n_boot=300, seed=1)
    # scaling a series does not change its Sharpe; synchronized resampling gives identical columns
    np.testing.assert_allclose(ci2.lower[0], ci2.lower[1])
    assert ci2.estimate[0] == pytest.approx(r.mean() / r.std(ddof=1))


# ------------------------------------------------------------------ PSR / DSR
def test_psr_hand_values():
    # SR=0.1/period, n=101, normal moments: z = 0.1*sqrt(100)/sqrt(1 + 0.5*0.01)
    z = 1.0 / math.sqrt(1.005)
    assert ST.probabilistic_sharpe_ratio(0.1, 101) == pytest.approx(0.5 * (1 + math.erf(z / math.sqrt(2))), abs=1e-12)
    # skew -1, kurtosis 6: var term 1 + 0.1 + 5/4*0.01 = 1.1125
    z2 = 1.0 / math.sqrt(1.1125)
    assert ST.probabilistic_sharpe_ratio(0.1, 101, skew=-1, kurtosis=6) == pytest.approx(PHI(z2), abs=1e-12)
    assert ST.probabilistic_sharpe_ratio(0.0, 50) == pytest.approx(0.5)


def test_expected_max_sharpe_and_dsr_hand_values():
    g = 0.5772156649015329
    e_max = 0.1 * ((1 - g) * INV(0.9) + g * INV(1 - 1 / (10 * math.e)))
    assert e_max == pytest.approx(0.1 * ((1 - g) * 1.2815516 + g * 1.7898), abs=2e-4)   # table-value cross-check
    assert ST.expected_max_sharpe(10, 0.01) == pytest.approx(e_max, abs=1e-12)
    assert ST.expected_max_sharpe(1, 0.01) == 0.0
    d = ST.deflated_sharpe_ratio(0.2, 101, n_trials=10, var_trial_sharpes=0.01)
    z = (0.2 - e_max) * 10 / math.sqrt(1 + 0.5 * 0.04)
    assert d.sr0 == pytest.approx(e_max) and d.dsr == pytest.approx(PHI(z), abs=1e-12)
    # more trials -> higher bar -> lower DSR
    assert ST.deflated_sharpe_ratio(0.2, 101, 100, 0.01).dsr < d.dsr


# ------------------------------------------------------------------ PBO
@pytest.mark.invariant
def test_pbo_known_answers():
    rng = np.random.default_rng(0)
    base = rng.normal(0, 0.01, size=(160, 5))
    dominant = base.copy()
    dominant[:, 0] += 0.05                                 # always best IS and OOS
    assert ST.probability_of_backtest_overfitting(dominant, 8).pbo == 0.0
    identical = np.repeat(base[:, :1], 4, axis=1)          # no information to select on
    res = ST.probability_of_backtest_overfitting(identical, 8)
    assert res.pbo == 0.5 and np.allclose(res.logits, 0.0) and res.n_combinations == 70
    # S=2: strategy A good in first half, B good in second -> IS winner is always OOS loser
    rev = np.zeros((20, 2))
    rev[:10, 0], rev[10:, 0] = 0.01, -0.01
    rev[:10, 1], rev[10:, 1] = -0.01, 0.01
    rev += rng.normal(0, 1e-4, rev.shape)
    r = ST.probability_of_backtest_overfitting(rev, 2, metric="mean")
    assert r.pbo == 1.0 and r.n_combinations == 2
    assert r.logits == pytest.approx([math.log((1 / 3) / (2 / 3))] * 2)


def test_spa_wrapper_detects_clearly_better_model():
    pytest.importorskip("arch")
    rng = np.random.default_rng(0)
    bench = rng.normal(1.0, 0.1, 300)
    models = np.column_stack([bench - 0.2 + rng.normal(0, 0.1, 300), bench + rng.normal(0, 0.1, 300)])
    pv = ST.hansen_spa(bench, models, block_size=5, reps=300, seed=1)
    assert set(pv) == {"lower", "consistent", "upper"} and pv["consistent"] < 0.05
