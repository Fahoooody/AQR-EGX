"""T-044 acceptance of the equal-weighted cosine (EWC) HAC test in ``egxlab.quant.factors`` (``factor-evaluation/4``).

Source: Lazarus, Lewis, Stock & Watson (2018), "HAR Inference: Recommendations for Practice", JBES 36(4), eq. (10):
``Lam_j = sqrt(2/T) sum_t z_t cos(pi j (t - 1/2) / T)``, ``Omega = (1/B) sum_{j=1..B} Lam_j Lam_j'``, ``B = nu =
floor(0.4 T^(2/3))`` (eq. (4), footnote 3), t-ratio referred to Student ``t_nu``.

E1 conformance uses two oracles that never call ``ewc_mean``: ``scipy.fft.dct(type=2, norm="ortho")`` and a literal
double-loop transcription of eq. (10). nu is checked against an exact integer rule (``8 n^2 >= 125 k^3``).
E3-E6 are pre-registered calibration simulations (criteria fixed in docs/tasks/T-044 before any EWC number existed).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy import fft as sfft
from scipy import stats as sps

from egxlab.quant import factors as F
from egxlab.quant.momentum import forward_returns
from egxlab.quant.panel import ResearchPanel


# ------------------------------------------------------------------------------------------------ independent oracles
def oracle_nu(n: int) -> int:
    """largest k with k <= 0.4 n^(2/3)  <=>  k^3 <= 0.064 n^2  <=>  125 k^3 <= 8 n^2 (exact integers)."""
    k = 0
    while 125 * (k + 1) ** 3 <= 8 * n * n:
        k += 1
    return k


def oracle_dct(x, nu):
    z = np.asarray(x, dtype=float) - np.mean(x)
    lam = sfft.dct(z, type=2, norm="ortho")[1:nu + 1]
    omega = float(np.mean(lam ** 2))
    se = math.sqrt(omega / len(z))
    t = float(np.mean(x)) / se
    return lam, omega, se, t, float(2 * sps.t.sf(abs(t), df=nu))


def oracle_loop(x, nu):
    """Eq. (10) literally: Lam_j = sqrt(2/T) sum_{t=1..T} z_t cos(pi j (t - 1/2)/T); Omega = (1/B) sum Lam_j^2."""
    T = len(x)
    mean = sum(x) / T
    z = [v - mean for v in x]
    lam = []
    for j in range(1, nu + 1):
        s = 0.0
        for t in range(1, T + 1):
            s += z[t - 1] * math.cos(math.pi * j * (t - 0.5) / T)
        lam.append(math.sqrt(2.0 / T) * s)
    omega = sum(v * v for v in lam) / nu
    se = math.sqrt(omega / T)
    t_stat = mean / se
    return lam, omega, se, t_stat, float(2 * sps.t.sf(abs(t_stat), df=nu))


# ------------------------------------------------------------------------------------------------ E1 conformance
@pytest.mark.parametrize("n,nu", [(4, 1), (5, 1), (20, 2), (64, 6), (125, 10), (300, 17)])
def test_E1_ewc_equals_both_independent_oracles(n, nu):
    assert oracle_nu(n) == nu
    for seed in range(5):
        x = np.random.default_rng(1000 * n + seed).normal(0.03, 0.2, n)
        r = F.ewc_mean(pd.Series(x))
        assert r["df"] == nu and r["method"] == "EWC" and r["n"] == n
        for lam, omega, se, t, p in (oracle_dct(x, nu), oracle_loop(list(x), nu)):
            np.testing.assert_allclose(r["lam"], lam, rtol=1e-10, atol=1e-13)
            assert r["omega"] == pytest.approx(omega, rel=1e-10)
            assert r["se_hac"] == pytest.approx(se, rel=1e-10)
            assert r["t_hac"] == pytest.approx(t, rel=1e-10)
            assert r["p_hac"] == pytest.approx(p, rel=1e-10)
        assert r["mean"] == pytest.approx(x.mean(), rel=1e-12)


def test_E1_nu_rule_matches_the_exact_integer_rule_including_the_rounding_cases():
    for n in range(4, 401):
        x = np.random.default_rng(n).normal(size=n)
        assert F.ewc_mean(pd.Series(x))["df"] == oracle_nu(n), n
    assert oracle_nu(125) == 10 and F.ewc_mean(pd.Series(np.random.default_rng(1).normal(size=125)))["df"] == 10
    assert oracle_nu(3) == 0


def test_E1_too_few_points_gives_no_t_and_says_so():
    for n in (2, 3):
        r = F.ewc_mean(pd.Series(np.random.default_rng(n).normal(size=n)))
        assert r["df"] == 0 and r["t_hac"] is None and r["p_hac"] is None and r["se_hac"] is None
        assert "cosine" in r["note"] and r["method"] == "EWC"
    one = F.ewc_mean(pd.Series([0.2]))
    assert one["t_hac"] is None and "fewer than two" in one["note"]
    assert F.ewc_mean(pd.Series([], dtype=float))["mean"] is None


def test_E1_nan_points_are_dropped_and_a_constant_series_has_no_t():
    x = np.random.default_rng(7).normal(size=30)
    with_nan = pd.Series(np.insert(x, [3, 10], np.nan))
    a, b = F.ewc_mean(with_nan), F.ewc_mean(pd.Series(x))
    assert a["n"] == 30 and a["t_hac"] == b["t_hac"] and a["p_hac"] == b["p_hac"]
    const = F.ewc_mean(pd.Series([0.5] * 20))
    assert const["t_hac"] is None and const["p_hac"] is None


# ------------------------------------------------------------------------------------------------ E3 exactness (iid)
@pytest.mark.parametrize("n", [20, 64])
def test_E3_iid_gaussian_ic_rejection_is_nominal(n):
    reps = 20_000
    rej = 0
    for rep in range(reps):
        x = np.random.default_rng(940_000 + rep).normal(0.0, 1.0, n)
        rej += F.ewc_mean(pd.Series(x))["p_hac"] < 0.05
    rate = rej / reps
    half = 3 * math.sqrt(0.05 * 0.95 / reps)
    print(f"\nE3 n={n} reps={reps}: EWC 5% rejection {rate:.4f} (band {0.05 - half:.4f}..{0.05 + half:.4f})")
    assert 0.05 - half <= rate <= 0.05 + half
