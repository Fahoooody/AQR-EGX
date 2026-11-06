"""T-044 acceptance of the equal-weighted cosine (EWC) HAC test in ``egxlab.quant.factors`` (``factor-evaluation/5`` since T-045; the T-044 calibration below was measured at ``/4``).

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


def test_E1_the_nu_guard_matters_at_n_1000_and_n_3375():
    """0.4 n^(2/3) is 39.99999999999999 at n = 1000 and 89.99999999999999 at n = 3375 in floating point; without the
    1e-9 guard in ewc_mean this test fails (nu would be 39 and 89). n = 125 is exact and does not exercise the guard."""
    assert oracle_nu(1000) == 40 and oracle_nu(3375) == 90
    for n, nu in ((1000, 40), (3375, 90)):
        assert F.ewc_mean(pd.Series(np.random.default_rng(n).normal(size=n)))["df"] == nu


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


# ------------------------------------------------------------------------------------------------ panel simulations
def _p(**kw):
    from egxlab.quant.workbench import validate_params
    return validate_params(F.SPEC, kw)


def _noise_panel(c) -> ResearchPanel:
    idx = pd.Index(pd.bdate_range("2024-01-07", periods=len(c)).date, name="session")
    cols = [f"S{j}" for j in range(c.shape[1])]
    return ResearchPanel("SYNTHETIC", pd.DataFrame(c, index=idx, columns=cols), pd.DataFrame(False, index=idx, columns=cols))


_SIM = {}


def _rates(factors, T, reps, seed0, h=20, reb=5, N=20):
    """Pure-noise panels (iid daily log returns, sd 0.02): per factor, the 5 % rejection rates of the EWC test and,
    for contrast, of the retained Newey-West t (lag ceil(h/reb)-1, t(n-1)). Same design as the J9 tests."""
    key = (tuple(factors), T, reps, seed0)
    if key in _SIM:
        return _SIM[key]
    p = _p(lookback=60, skip=5, reversal_window=5, vol_window=20)
    lag = F.overlap_lag(h, reb)
    out = {f: {"ewc": 0, "nw": 0, "valid": 0, "ewc_lower": 0} for f in factors}
    for rep in range(reps):
        rng = np.random.default_rng(seed0 + rep)
        panel = _noise_panel(100.0 * np.exp(np.cumsum(rng.normal(0, 0.02, (T, N)), axis=0)))
        fwd = forward_returns(panel, h)
        fp = F.factor_panels(panel, p)
        for f in factors:
            ic = F.evaluate(fp[f], fwd, reb, 3)["ic"]
            e, w = F.ewc_mean(ic), F.hac_mean(ic, lag)
            if e["t_hac"] is None or w["t_hac"] is None:
                continue
            o = out[f]
            o["valid"] += 1
            o["ewc"] += e["p_hac"] < 0.05
            o["ewc_lower"] += e["p_hac"] < 0.05 and e["t_hac"] < 0
            o["nw"] += w["p_hac"] < 0.05
    _SIM[key] = {f: (o["ewc"] / o["valid"], o["nw"] / o["valid"], o["valid"], o["ewc_lower"] / o["valid"])
                 for f, o in out.items()}
    return _SIM[key]


@pytest.mark.timeout(900)
def test_E4_j9_design_ewc_rejection_within_the_declared_bound():
    """Declared bound unchanged from J9: <= 2 x 0.05 + 2 se = 0.128 (momentum 60/5, T = 400, N = 20, h = 20,
    rebalance = 5, 240 replications, seeds 910000+). The Newey-West J9 xfail stays in test_quant_factors_independent."""
    ewc, nw, valid, _ = _rates(["momentum"], 400, 240, 910_000)["momentum"]
    bound = 2 * 0.05 + 2 * math.sqrt(0.05 * 0.95 / 240)
    print(f"\nE4 momentum T=400 reps={valid}: EWC rejection {ewc:.4f}, Newey-West {nw:.4f} (bound {bound:.4f})")
    assert valid == 240
    assert ewc <= 0.128, f"EWC rejection {ewc:.4f} above the declared bound 0.128"


@pytest.mark.timeout(3600)       # 1000 panel replications; the first parametrisation computes both factors
@pytest.mark.parametrize("factor", ["momentum", "low_volatility"])
def test_E5_fresh_seed_ewc_rejection_within_nominal_plus_three_mc_se(factor):
    reps = 1000
    res = _rates(["momentum", "low_volatility"], 400, reps, 930_000)[factor]
    ewc, nw, valid, lower = res
    bound = 0.05 + 3 * math.sqrt(0.05 * 0.95 / reps)
    print(f"\nE5 {factor} T=400 reps={valid}: EWC rejection {ewc:.4f} (two-sided, of which negative-t {lower:.4f}), "
          f"Newey-West {nw:.4f}; bound {bound:.4f}")
    assert valid == reps
    assert ewc <= 0.0707, f"EWC rejection {ewc:.4f} above the pre-registered bound 0.0707"


@pytest.mark.timeout(1800)
def test_E6_informational_other_designs_and_power_no_pass_fail_beyond_sanity():
    """Informational and data-dependent (rates printed); not evidence of equal power. The power design is the
    implementer's: a first drift sd of 0.0007 was near null and was replaced by 0.002 after seeing that, and 40
    replications (MC se about 0.08) cannot tell EWC from Newey-West power; the review's 200 fresh replications gave EWC
    0.490 against Newey-West 0.665 (raw). Sanity bound only: 0 < rate < 0.5 for the null designs; for the
    planted-effect power design, 0 < rate <= 1."""
    a = _rates(["reversal"], 400, 30, 910_000)["reversal"]
    b = _rates(["momentum"], 160, 40, 910_000)["momentum"]
    print(f"\nE6 reversal T=400 reps={a[2]}: EWC {a[0]:.4f}, Newey-West {a[1]:.4f}")
    print(f"E6 momentum T=160 reps={b[2]}: EWC {b[0]:.4f}, Newey-West {b[1]:.4f}")
    for rate in (a[0], a[1], b[0], b[1]):
        assert 0.0 < rate < 0.5
    pe, pn, pv = _power(40, 950_000)
    print(f"E6 power (planted persistent cross-sectional drift, T=400, N=20, momentum 10/0, h=20, reb=5, reps={pv}): "
          f"EWC {pe:.4f}, Newey-West {pn:.4f}")
    assert 0.0 < pe <= 1.0 and 0.0 < pn <= 1.0


def _power(reps, seed0, T=400, N=20, h=20, reb=5):
    p = _p(lookback=10, skip=0, reversal_window=5, vol_window=20)
    lag = F.overlap_lag(h, reb)
    e = w = valid = 0
    for rep in range(reps):
        rng = np.random.default_rng(seed0 + rep)
        r = np.zeros((T, N))
        drift = np.zeros(N)
        for t in range(T):
            if t % 60 == 0:
                drift = rng.normal(0, 0.002, N)
            r[t] = drift + rng.normal(0, 0.02, N)
        panel = _noise_panel(100.0 * np.exp(np.cumsum(r, axis=0)))
        ic = F.evaluate(F.factor_panels(panel, p)["momentum"], forward_returns(panel, h), reb, 3)["ic"]
        a, b = F.ewc_mean(ic), F.hac_mean(ic, lag)
        if a["t_hac"] is None or b["t_hac"] is None:
            continue
        valid += 1
        e += a["p_hac"] < 0.05
        w += b["p_hac"] < 0.05
    return e / valid, w / valid, valid


# ------------------------------------------------------------------------------------------------ R2 / R3 / R4 engine
def test_version_columns_and_retained_newey_west_exports():
    assert F.VERSION == F.SPEC.version == "factor-evaluation/6"
    assert {"hac_mean", "ewc_mean", "overlap_lag"} <= set(F.__all__)
    panel = _noise_panel(100.0 * np.exp(np.cumsum(np.random.default_rng(3).normal(0, 0.02, (300, 8)), axis=0)))
    res = F.run(panel, _p(lookback=60, skip=5, horizons=[5, 20], rebalance=5), None, None)
    ic = res.artifacts["ic_summary"]
    assert "hac_lag" not in ic.columns and {"hac_df", "train_hac_df", "holdout_hac_df"} <= set(ic.columns)
    row = ic[(ic["factor"] == "momentum") & (ic["horizon"] == 20)].iloc[0]
    ev = F.evaluate(F.factor_panels(panel, _p(lookback=60, skip=5, horizons=[5, 20], rebalance=5))["momentum"],
                    forward_returns(panel, 20), 5, 3)["ic"]
    e = F.ewc_mean(ev)
    assert row["ic_t_hac"] == e["t_hac"] and row["ic_p_hac"] == e["p_hac"] and row["hac_df"] == e["df"] == oracle_nu(e["n"])
    assert "ic_lag_policy" not in res.summary and "Lazarus" in res.summary["ic_inference_policy"]
    assert F.hac_mean(ev, 3)["lag"] == 3 and F.overlap_lag(20, 5) == 3


# ------------------------------------------------------------------------------------------------ RR2 numerically zero variance
@pytest.mark.parametrize("x", [[1, .5, .5, 1], [0.1] * 20, [0.0] * 20, [0.2, 0.5, 0.1, 0.5, 0.2], [0.3, 0.1, 0.9, 0.9, 0.1, 0.3]],
                         ids=["1-.5-.5-1", "const-0.1", "zeros", "palindrome-n5", "palindrome-n6"])
def test_RR2_a_numerically_zero_variance_gives_no_t_and_a_note(x):
    """The variance is zero in exact arithmetic (constant series, or a palindrome whose first cosine is orthogonal to
    it); floating-point noise must not turn it into a huge t and a p near 1e-17."""
    r = F.ewc_mean(pd.Series(x, dtype=float))
    assert r["t_hac"] is None and r["p_hac"] is None
    assert "numerically zero" in r["note"]


def test_RR2_control_a_genuine_series_scaled_down_keeps_its_t():
    x = np.random.default_rng(11).normal(0.3, 1.0, 30)
    a, b = F.ewc_mean(pd.Series(x)), F.ewc_mean(pd.Series(x * 1e-6))
    assert b["t_hac"] is not None and b["note"] is None
    assert b["t_hac"] == pytest.approx(a["t_hac"], rel=1e-9) and b["p_hac"] == pytest.approx(a["p_hac"], rel=1e-9)
