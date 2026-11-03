"""Hill / EVT tail risk (``quant.tails``): the controls that make a tail index a measurement rather than a number.

The tests below are the ones that catch the failures this class of code actually has: a sign error (measuring the right
tail of returns and calling it the left tail of losses), an estimator that is not the one documented (checked against a
hand calculation at 1e-12), an unsupported moment quietly replaced by a finite number, a single ``k`` presented as if it
were the answer, and an IID standard error reported as if returns were independent.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from egxlab.quant import tails as T
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import synthetic_panel
from egxlab.quant.workbench import run_experiment, validate_params


def _p(**kw):
    return validate_params(T.SPEC, kw)


def ar1_t(n: int, phi: float, df: float, seed: int) -> np.ndarray:
    """A standardised AR(1) with Student-t innovations: heavy-tailed marginals AND strongly persistent dependence, i.e.
    the case where an IID standard error is not valid."""
    r = np.random.default_rng(seed)
    e = r.standard_t(df, n) * math.sqrt((df - 2) / df)
    x = np.zeros(n)
    for t in range(1, n):
        x[t] = phi * x[t - 1] + e[t]
    return x / x.std()


def _gpd_null_fixture(n: int = 400, q: float = 0.90, seed: int = 3):
    """Deterministic draws from a GPD (xi=0.3, beta=1) with the threshold chosen by the quantile rule."""
    x = sps.genpareto.rvs(0.3, loc=0.0, scale=1.0, size=n, random_state=np.random.default_rng(seed))
    u, k = T.threshold_from_mode(x, "quantile", q, 100)
    return x, u, {"mode": "quantile", "quantile": q}, k


def _non_gpd_tail_fixture(seed: int = 0):
    """A shuffled iid sample whose exceedances are a two-point mixture (around 1 and 3), which no GPD can fit."""
    r = np.random.default_rng(seed)
    body = np.full(300, -0.5) + 0.01 * r.standard_normal(300)
    tail = np.concatenate([r.normal(1.0, 0.02, 80), r.normal(3.0, 0.02, 20)])
    x = np.concatenate([body, tail])
    r.shuffle(x)
    u, k = T.threshold_from_mode(x, "k", 0.75, 100)
    return x, u, {"mode": "k", "k_tail": 100}


# ------------------------------------------------------------------------------------------- 1. parameter recovery
def test_hill_recovers_a_known_tail_index():
    """Hill must recover a known tail index within its OWN asymptotic standard error, not within an arbitrary band.

    The tolerance is ``3 * xi/sqrt(k)`` because that is the only spread the estimator justifies; it is therefore valid
    only where the asymptotic approximation holds. That is exactly why the engine reports the whole threshold-
    sensitivity path: for a light tail the O(1/k) bias swamps the standard error well before k reaches n/10, so a
    single k is not a defensible estimate. The last block below measures that on Student-t(5) - the bias alone puts
    the estimate outside its own 3-SE band, which is the failure mode the sensitivity path exists to expose.
    """
    x = np.random.default_rng(0).standard_t(3.0, 20000)          # xi = 1/df = 1/3
    xi, se = T.hill_estimate(x, 100)
    assert abs(xi - 1 / 3.0) <= 3 * se, f"t(3): xi {xi:.4f} vs 1/3 with se {se:.4f}"
    assert se == pytest.approx(xi / math.sqrt(100), rel=1e-12)   # the documented standard error, exactly

    y = np.random.default_rng(2).pareto(1.5, 20000) + 1.0        # xi = 1/alpha = 2/3
    xi2, se2 = T.hill_estimate(y, 500)
    assert abs(xi2 - 1 / 1.5) <= 3 * se2, f"Pareto(1.5): xi {xi2:.4f} vs {1 / 1.5:.4f} with se {se2:.4f}"

    z = np.random.default_rng(3).pareto(2.5, 20000) + 1.0        # xi = 1/alpha = 0.4
    xi3, se3 = T.hill_estimate(z, 250)
    assert abs(xi3 - 0.4) <= 3 * se3, f"Pareto(2.5): xi {xi3:.4f} vs 0.4 with se {se3:.4f}"

    # the counter-example, measured rather than asserted in prose: t(5) has a light tail, and at k = 1% of n the
    # estimate is 3.48 SE above 1/df on this seeded draw. The three recovery checks above use k <= 1.25% of n and
    # heavier tails, which is why they pass; this is why the engine reports a threshold-sensitivity path and a
    # bias-scope note instead of one headline xi. Only the SIGN and the ORDER of magnitude are pinned here, not the
    # value: a specific seeded draw is not a property of the estimator.
    v = np.random.default_rng(0).standard_t(5.0, 20000)           # xi = 1/df = 0.2
    xi5, se5 = T.hill_estimate(v, 200)
    bias_se = (xi5 - 0.2) / se5
    assert bias_se > 1.0, f"t(5) at k=200: expected the documented upward bias, measured {bias_se:+.2f} SE"


# ------------------------------------------------------------------------------------- 2. independent hand checks
def test_hill_matches_a_hand_calculation_exactly():
    """Six fixed losses, k=5: xi = (1/5) * sum log(L_(i)/L_(6)). Written out by hand, not by calling the estimator."""
    s = np.array([10.0, 8.0, 6.0, 5.0, 4.0, 3.0])
    hand = (math.log(10 / 3) + math.log(8 / 3) + math.log(6 / 3) + math.log(5 / 3) + math.log(4 / 3)) / 5.0
    xi, se = T.hill_estimate(s, 5)
    assert xi == pytest.approx(hand, abs=1e-12)
    assert se == pytest.approx(hand / math.sqrt(5), abs=1e-12)
    # the order statistics are taken by magnitude, not by position
    shuffled = np.array([3.0, 10.0, 4.0, 8.0, 5.0, 6.0])
    assert T.hill_estimate(shuffled, 5)[0] == pytest.approx(hand, abs=1e-12)


def test_hill_uses_the_documented_k_plus_one_anchor_not_the_kth_order_statistic():
    """An independent deterministic fixture for the anchor convention, because a reference calculation that anchored
    on the k-th largest instead of the documented (k+1)-th is a different estimator, not an exact cross-check.

    Documented: xi = (1/k) sum log(L_(i) / L_(k+1)), so the anchor here is s[5] = 6.0. The alternative convention
    anchors on s[k-1] = s[4] = 7.0 and is a different number (by log(7/6) = 0.154 here), so this fixture separates them.
    """
    s = np.array([100.0, 10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0])
    k = 5
    documented = float(np.mean(np.log(s[:k] / s[k])))       # anchor s[5] = 6
    kth_anchor = float(np.mean(np.log(s[:k] / s[k - 1])))   # anchor s[4] = 7, a different convention
    xi, se = T.hill_estimate(s, k)
    assert xi == pytest.approx(documented, abs=1e-12)
    assert se == pytest.approx(documented / math.sqrt(k), abs=1e-12)
    assert abs(kth_anchor - documented) > 0.03, "the fixture must discriminate the two anchors"
    assert abs(xi - kth_anchor) > 0.03, "the estimator matched the k-th anchor, not the documented (k+1)-th"


def test_var_and_es_match_the_closed_form_by_hand():
    """The GPD VaR and ES formulas, written out arithmetically. A wrong sign or a wrong (1-xi) exponent fails here."""
    xi, beta, u, n, n_u, level = 0.3, 0.5, 1.0, 500, 50, 0.95
    tail_prob = (500 / 50) * (1.0 - 0.95)                       # = 0.5
    var_hand = 1.0 + (0.5 / 0.3) * (0.5 ** (-0.3) - 1.0)
    es_hand = var_hand / (1.0 - 0.3) + (0.5 - 0.3 * 1.0) / (1.0 - 0.3)
    assert T.var_gpd(xi, beta, u, n, n_u, level) == pytest.approx(var_hand, abs=1e-12)
    assert T.expected_shortfall_gpd(var_hand, xi, beta, u) == pytest.approx(es_hand, abs=1e-12)

    # the xi = 0 (exponential) limit of the VaR, and the ES at xi = 0.5 with u = 0 written out in full
    assert T.var_gpd(0.0, 2.0, 0.5, 1000, 100, 0.99) == pytest.approx(0.5 - 2.0 * math.log(0.1), abs=1e-12)
    v = 2.0 * (0.1 ** (-0.5) - 1.0)
    assert T.var_gpd(0.5, 1.0, 0.0, 1000, 100, 0.99) == pytest.approx(v, abs=1e-12)
    assert T.expected_shortfall_gpd(v, 0.5, 1.0, 0.0) == pytest.approx(v / 0.5 + 1.0 / 0.5, abs=1e-12)


# ---------------------------------------------------------------------------------- 2b. GPD goodness-of-fit inference
def test_the_ks_statistic_is_descriptive_and_a_naive_p_value_is_never_reported():
    """The defect this replaces: a KS distance against parameters fitted on the same exceedances, then an ordinary
    ``kstest`` p-value. With no calibration requested the distance is still reported, but there is no p-value."""
    x, u, _sel, _k = _gpd_null_fixture()
    f = T.gpd_fit(x, u)
    assert f["gof_status"] == "DESCRIPTIVE_ONLY"
    assert 0.0 <= f["ks_statistic"] <= 1.0
    for key in ("ks_pvalue", "ks_pvalue_fixed_threshold", "ks_pvalue_selection_adjusted"):
        assert f[key] is None, f"{key} was reported without a calibration"
    assert "descriptive" in f["ks_statistic_note"].lower()


def test_the_calibrated_fixed_threshold_p_value_matches_an_independent_monte_carlo():
    """Independent control: recalibrate by hand (different RNG stream, same stated procedure) and compare. This also
    shows the calibrated p-value is materially different from the naive one, which is why it cannot be substituted.

    The tolerance is 3 Monte-Carlo standard errors of the DIFFERENCE of two 199-draw estimates (each about 0.035 at
    p near 0.5, so about 0.05 for the difference), i.e. it is a reproducibility check on a stochastic estimate, not an
    exact-formula check.
    """
    x, u, sel, _k = _gpd_null_fixture()
    f = T.gpd_fit(x, u, selection=sel, n_mc=199, seed=0)
    ex = x[x > u] - u
    shape, _loc, scale = sps.genpareto.fit(ex, floc=0)
    observed = float(sps.kstest(ex, "genpareto", args=(shape, 0.0, scale)).statistic)
    rng = np.random.default_rng(7)
    n_mc, hits = 199, 0
    for _ in range(n_mc):
        sim = sps.genpareto.rvs(shape, loc=0.0, scale=scale, size=len(ex), random_state=rng)
        s, _l, b = sps.genpareto.fit(sim, floc=0)
        hits += float(sps.kstest(sim, "genpareto", args=(s, 0.0, b)).statistic) >= observed
    independent = (1 + hits) / (1 + n_mc)
    assert f["ks_pvalue_fixed_threshold"] == pytest.approx(independent, abs=0.15)
    assert 0.0 <= f["ks_pvalue"] <= 1.0
    naive = float(sps.kstest(ex, "genpareto", args=(shape, 0.0, scale)).pvalue)
    assert abs(f["ks_pvalue_fixed_threshold"] - naive) > 0.05, "the calibrated and naive p-values must not coincide"


def test_calibrated_p_values_reject_a_tail_that_is_not_generalised_pareto():
    """An alternative control: a two-point mixture tail is not GPD, and both calibrated p-values reject it."""
    x, u, sel = _non_gpd_tail_fixture()
    f = T.gpd_fit(x, u, selection=sel, n_mc=99, seed=0)
    assert f["dependence"]["dependent"] is False
    assert f["gof_status"] == "SELECTION_ADJUSTED"
    assert f["ks_pvalue_fixed_threshold"] <= 0.05
    assert f["ks_pvalue_selection_adjusted"] <= 0.05


def test_dependent_exceedances_withhold_the_inferential_p_values():
    """The fit assumes independent exceedances. Clustered large losses fail the Ljung-Box screen, so no calibrated
    p-value is reported at all (the descriptive KS distance remains)."""
    rng = np.random.default_rng(4)
    x = 0.01 * rng.standard_normal(1000)
    for start in (100, 300, 500, 700):
        x[start:start + 30] = 1.0 + 0.1 * rng.standard_normal(30)
    u, _k = T.threshold_from_mode(x, "quantile", 0.88, 100)
    f = T.gpd_fit(x, u, selection={"mode": "quantile", "quantile": 0.88}, n_mc=99, seed=0)
    assert f["dependence"]["dependent"] is True
    assert f["dependence"]["ljung_box_p_exceedance"] < T.DEPENDENCE_ALPHA
    assert f["gof_status"] == "WITHHELD_DEPENDENT"
    assert f["ks_pvalue"] is None and f["ks_pvalue_fixed_threshold"] is None
    assert f["ks_pvalue_selection_adjusted"] is None
    assert "withheld" in f["gof_note"]


def test_the_two_p_values_separate_threshold_choice_from_parameter_estimation():
    x, u, sel, _k = _gpd_null_fixture()
    f = T.gpd_fit(x, u, selection=sel, n_mc=99, seed=0)
    assert f["gof_status"] == "SELECTION_ADJUSTED" and f["ks_pvalue_kind"] == "selection_adjusted"
    assert f["ks_pvalue"] == f["ks_pvalue_selection_adjusted"]
    assert "does NOT account for choosing the threshold" in f["gof_note"]
    g = T.gpd_fit(x, u, n_mc=99, seed=0)                     # no threshold rule supplied
    assert g["gof_status"] == "FIXED_THRESHOLD_ONLY" and g["ks_pvalue_kind"] == "fixed_threshold"
    assert g["ks_pvalue_selection_adjusted"] is None
    assert "no threshold rule was supplied" in g["gof_note"]


def test_calibrated_goodness_of_fit_is_reproducible_and_needs_a_seed():
    x, u, sel, _k = _gpd_null_fixture()
    a = T.gpd_fit(x, u, selection=sel, n_mc=49, seed=5)
    b = T.gpd_fit(x, u, selection=sel, n_mc=49, seed=5)
    assert a["ks_pvalue"] == b["ks_pvalue"]
    with pytest.raises(ValueError, match="needs a seed"):
        T.gpd_fit(x, u, selection=sel, n_mc=49, seed=None)



# -------------------------------------------------------------------------------------------- 3. sign convention
def test_a_heavy_left_tail_is_measured_and_a_heavy_right_tail_is_not():
    """The classic bug: applying the estimator to returns instead of losses reports the RIGHT tail and calls it the
    left one. A series with a planted heavy LEFT tail must give a large xi on its losses and a small xi if the sign is
    ignored; the mirror series (heavy RIGHT tail) must NOT be reported as a heavy left tail."""
    n = 20000
    g = np.random.default_rng(7)
    ret = g.standard_normal(n) * 0.01
    heavy = g.random(n) < 0.05
    ret[heavy] = -np.abs(g.standard_t(2.0, int(heavy.sum()))) * 0.02      # 5% of returns are big losses

    xi_left = T.hill_estimate(T.to_losses(ret), 200)[0]
    xi_wrong_sign = T.hill_estimate(ret, 200)[0]                          # the bug: returns treated as losses
    assert xi_left > 0.4, f"the planted left tail gives xi {xi_left:.4f}"
    assert xi_wrong_sign < 0.25, f"the wrong sign gives xi {xi_wrong_sign:.4f}"
    assert xi_left > 2 * xi_wrong_sign

    mirrored = -ret                                                        # now the RIGHT tail of returns is heavy
    xi_right = T.hill_estimate(T.to_losses(mirrored), 200)[0]
    assert xi_right < 0.25, f"a heavy right tail of returns must not be reported as a heavy loss tail ({xi_right:.4f})"
    assert xi_left > 2 * xi_right

    # to_losses is exactly the negative, so the same tail is measured whether the sign is applied before or after
    assert T.hill_estimate(T.to_losses(ret), 200)[0] == pytest.approx(T.hill_estimate(-ret, 200)[0], abs=1e-12)
    assert np.array_equal(T.to_losses(np.array([0.01, -0.02, 0.0])), np.array([-0.01, 0.02, 0.0]))


# ------------------------------------------------------------------------------------------ 4. unsupported moments
def test_xi_at_or_above_one_refuses_expected_shortfall():
    """At xi >= 1 the mean of the fitted tail is infinite: ES must be refused, never replaced by a finite number."""
    with pytest.raises(ValueError, match="undefined"):
        T.expected_shortfall_gpd(0.10, 1.0, 0.05, 0.02)              # exactly 1 is already undefined
    with pytest.raises(ValueError, match="xi=1.2000"):
        T.expected_shortfall_gpd(0.10, 1.2, 0.05, 0.02)
    table = T.var_es_table(1.2, 0.05, 0.02, 1000, 100, [0.95, 0.99])
    assert len(table) == 2
    assert table["es"].isna().all(), "a finite ES was fabricated at xi >= 1"
    assert table["var"].notna().all(), "VaR is still finite at xi >= 1 and must be reported"
    assert all("infinite" in note for note in table["note"])
    # just below 1 the ES is finite and very large, which is the honest shape of the answer
    es = T.expected_shortfall_gpd(0.10, 0.99, 0.05, 0.02)
    assert math.isfinite(es) and es > 10 * 0.10
    with pytest.raises(ValueError, match="not a loss"):
        T.expected_shortfall_gpd(-0.01, 0.3, 0.05, 0.02)


# ---------------------------------------------------------------------------------------- 5. threshold sensitivity
def test_the_hill_path_has_a_plateau_on_a_pareto_and_sits_near_zero_on_a_gaussian():
    """On a Pareto sample the estimate must be stable across a wide range of k (the plateau); on a Gaussian sample it
    must be near zero. The Gaussian values are small but not zero - Hill is biased upward on light tails - so the
    assertion is that it is far below the heavy-tailed case, which is the discrimination that matters."""
    y = np.random.default_rng(3).pareto(2.5, 20000) + 1.0
    vals = [T.hill_estimate(y, k)[0] for k in (100, 200, 400, 800, 1600)]
    assert max(vals) - min(vals) < 0.10, f"the plateau is not flat: {[round(v, 4) for v in vals]}"
    assert all(abs(v - 0.4) < 0.15 for v in vals)

    g = np.random.default_rng(5).standard_normal(20000)
    gv = [T.hill_estimate(g, k)[0] for k in (50, 100, 200)]
    assert max(abs(v) for v in gv) < 0.20, f"a Gaussian tail must sit near 0, got {[round(v, 4) for v in gv]}"
    assert max(gv) < 0.5 * min(vals), "the Gaussian and Pareto cases are not separated"

    # and the engine's own path is reported over a real grid, not a single k
    path = T.hill_path(y, T.k_grid(20000, 8), block_len=20.0, n_boot=100, level=0.90, seed=0)
    assert len(path) >= 5 and path["k"].is_monotonic_increasing
    assert path["ci_low"].notna().all() and (path["ci_low"] < path["xi"]).all() and (path["xi"] < path["ci_high"]).all()


# --------------------------------------------------------------------------------------------- 6. dependent data
def test_the_iid_standard_error_under_covers_on_dependent_data():
    """On an AR(1) with high persistence the block-bootstrap interval must be WIDER than the IID interval: extremes
    cluster, so the effective tail sample is smaller than k and the IID standard error is too small.

    Honest caveat, measured on four seeds of this exact construction (n=8000, phi=0.9, t(3), k=200, block_len=50):
    the width ratios were 1.80, 3.78, 1.37 and 1.71. The DIRECTION holds on every seed; the MAGNITUDE is itself noisy
    because the Hill estimate is noisy. So this is a direction-of-effect control, not a coverage certification, and it
    is not used anywhere as a coverage claim. The median ratio is asserted above 1.5; every seed above 1.0.
    """
    ratios = []
    for seed in (11, 12, 13, 14):
        r = ar1_t(8000, 0.9, 3.0, seed)
        xi, se = T.hill_estimate(r, 200)
        ci = T.hill_ci(r, 200, block_len=50, n_boot=500, level=0.90, seed=0)
        width_iid = 2 * 1.6449 * se
        width_boot = ci["ci_high"] - ci["ci_low"]
        ratios.append(width_boot / width_iid)
        assert width_boot > width_iid, f"seed {seed}: the block interval is not wider (ratio {ratios[-1]:.2f})"
        assert ci["ci_low"] < xi < ci["ci_high"]
    assert float(np.median(ratios)) > 1.5, f"median block/IID width ratio {np.median(ratios):.2f}"

    # on independent data the two intervals agree in width, so the widening above is dependence and not the bootstrap
    ind = np.random.default_rng(21).standard_t(3.0, 8000)
    xi_i, se_i = T.hill_estimate(ind, 200)
    ci_i = T.hill_ci(ind, 200, block_len=50, n_boot=500, level=0.90, seed=0)
    assert (ci_i["ci_high"] - ci_i["ci_low"]) < 1.6 * (2 * 1.6449 * se_i)


# ---------------------------------------------------------------------------------------- 7. degenerate inputs
def test_degenerate_inputs_are_refused_with_actionable_messages():
    with pytest.raises(ValueError, match="at least 2 tail observations"):
        T.hill_estimate(np.arange(1.0, 11.0), 1)
    with pytest.raises(ValueError, match="must be below the number of observations"):
        T.hill_estimate(np.arange(1.0, 11.0), 10)
    with pytest.raises(ValueError, match="POSITIVE losses"):
        T.hill_estimate(np.array([-1.0, -2.0, -3.0, -4.0, -5.0, -6.0]), 3)   # the tail is on the wrong side
    with pytest.raises(ValueError, match="non-finite"):
        T.to_losses(np.array([0.01, np.nan, 0.02]))
    with pytest.raises(ValueError, match="no returns"):
        T.to_losses(np.array([]))
    with pytest.raises(ValueError, match="only 3 losses exceed"):
        T.gpd_fit(np.array([1.0, 2.0, 3.0, 0.1, 0.2]), 0.5)
    with pytest.raises(ValueError, match="identical"):
        T.gpd_fit(np.array([2.0] * 30 + [0.1]), 1.0)
    with pytest.raises(ValueError, match="strictly between 0 and 1"):
        T.var_gpd(0.3, 0.5, 1.0, 500, 50, 1.5)
    with pytest.raises(ValueError, match="0 < n_exceedances"):
        T.var_gpd(0.3, 0.5, 1.0, 50, 500, 0.95)
    with pytest.raises(ValueError, match="must be positive"):
        T.var_gpd(0.3, -0.5, 1.0, 500, 50, 0.95)
    with pytest.raises(ValueError, match="threshold_mode must be"):
        T.threshold_from_mode(np.arange(1.0, 101.0), "median", 0.95, 10)
    with pytest.raises(ValueError, match="leaves only"):
        T.threshold_from_mode(np.arange(1.0, 101.0), "quantile", 0.9999, 10)
    with pytest.raises(ValueError, match="must be below the number of observations"):
        T.threshold_from_mode(np.arange(1.0, 101.0), "k", 0.95, 100)
    with pytest.raises(ValueError, match="needs a seed"):
        T.hill_ci(np.random.default_rng(0).standard_normal(500), 50, block_len=10, n_boot=50, level=0.9, seed=None)


def test_the_engine_refuses_rather_than_guessing():
    panel = synthetic_panel(seed=3, n_assets=3, n_sessions=300)
    with pytest.raises(ValueError, match="needs a seed"):
        T.run(panel, _p(), None, CostAssumptions())
    with pytest.raises(ValueError, match="min_obs"):
        T.run(panel, _p(min_obs=5000), 0, CostAssumptions())
    with pytest.raises(ValueError, match="leaves only"):
        T.run(panel, _p(threshold_quantile=0.995), 0, CostAssumptions())
    with pytest.raises(ValueError, match="var_levels is empty"):
        T.run(panel, _p(var_levels=[]), 0, CostAssumptions())


def test_a_refusal_is_recorded_through_the_workbench(tmp_path):
    """A refusal must become a recorded REFUSED attempt with the reason, not a silent number and not a crash."""
    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "tails",
                            panel_spec={"kind": "synthetic", "seed": 3, "n_assets": 3, "n_sessions": 300},
                            params={"min_obs": 5000}, seed=0)
    assert rec.status == "REFUSED"
    assert "min_obs" in (rec.error or "")


# ------------------------------------------------------------------------------------------- the panel path
def test_engine_artifacts_and_the_workbench_path(tmp_path):
    panel = synthetic_panel(seed=3, n_assets=5, n_sessions=800)
    res = T.run(panel, _p(gof_n_mc=99), 0, CostAssumptions())
    s = res.summary
    for key in ("xi_hill", "xi_hill_se_iid", "xi_gpd", "n_exceedances", "var_95", "es_95", "xi_ge_1", "convention"):
        assert key in s, key
    assert "LEFT tail of returns" in s["convention"] and "POSITIVE loss magnitudes" in s["convention"]
    assert s["n_exceedances"] == s["k_used"] > 0
    assert 0 < s["xi_hill_ci_low"] < s["xi_hill"] < s["xi_hill_ci_high"]
    assert "under-covers" in s["uncertainty_note"]
    assert s["var_95"] > 0 and s["es_95"] > s["var_95"], "ES must exceed VaR for a loss tail"
    assert s["var_99"] > s["var_95"]
    assert s["xi_ge_1"] is False

    path = res.artifacts["hill_path"]
    assert list(path.columns) == ["k", "threshold", "xi", "se_iid", "ci_low", "ci_high", "ci_level", "note"]
    assert len(path) >= 3 and (path["threshold"] > 0).all()
    table = res.artifacts["var_es"]
    assert list(table.columns) == ["level", "var", "es", "method", "note"]
    assert set(table["level"]) == {0.95, 0.99} and (table["method"] == "gpd").all()
    fit = res.artifacts["tail_fit"]
    for key in ("xi_gpd", "beta_gpd", "threshold", "n_exceedances", "ks_statistic", "ks_statistic_note",
                "gof_status", "gof_n_mc", "ks_pvalue", "ks_pvalue_kind", "ks_pvalue_fixed_threshold",
                "ks_pvalue_selection_adjusted", "gof_note", "dependence"):
        assert key in fit, key
    assert fit["beta_gpd"] > 0 and 0.0 <= fit["ks_statistic"] <= 1.0
    assert fit["gof_status"] in ("SELECTION_ADJUSTED", "FIXED_THRESHOLD_ONLY", "WITHHELD_DEPENDENT",
                                 "WITHHELD_DEPENDENCE_UNDETERMINED", "CALIBRATION_FAILED", "DESCRIPTIVE_ONLY")
    assert fit["gof_n_mc"] == 99
    if fit["ks_pvalue"] is None:
        assert fit["gof_status"].startswith("WITHHELD") or fit["gof_status"] == "CALIBRATION_FAILED"
    else:
        assert 0.0 <= fit["ks_pvalue"] <= 1.0
        assert fit["ks_pvalue"] == (fit["ks_pvalue_selection_adjusted"]
                                    if fit["ks_pvalue_kind"] == "selection_adjusted"
                                    else fit["ks_pvalue_fixed_threshold"])
    assert fit["dependence"]["status"] in ("SCREENED", "UNDETERMINED")
    assert s["gof_status"] == fit["gof_status"] and s["ks_pvalue"] == fit["ks_pvalue"]
    sec = res.artifacts["tail_by_security"]
    assert list(sec["security"]) == panel.securities and sec["xi_hill"].notna().all()
    assert set(sec["gof_status"]) == {"DESCRIPTIVE_ONLY"}, "per-security rows are descriptive, not calibrated"

    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "tails",
                            panel_spec={"kind": "synthetic", "seed": 3, "n_assets": 5, "n_sessions": 800},
                            params={"gof_n_mc": 99}, seed=0)
    assert rec.status == "SUCCEEDED", rec.error
    assert rec.summary["xi_hill"] == pytest.approx(s["xi_hill"], rel=1e-12)
    assert rec.summary["n_exceedances"] == s["n_exceedances"]
    assert rec.summary["gof_status"] == s["gof_status"] and rec.summary["ks_pvalue"] == s["ks_pvalue"]


def test_the_engine_reports_descriptive_only_when_no_calibration_is_requested():
    """``gof_n_mc=0`` must still report the KS distance and the fit, but no inferential p-value anywhere; with a
    calibration requested the engine reports one (on independent synthetic returns the screen does not withhold)."""
    panel = synthetic_panel(seed=3, n_assets=5, n_sessions=800)
    s = T.run(panel, _p(gof_n_mc=99), 0, CostAssumptions()).summary
    assert s["gof_status"] in ("SELECTION_ADJUSTED", "FIXED_THRESHOLD_ONLY"), (s["gof_status"], s["gof_note"])

    s0 = T.run(panel, _p(gof_n_mc=0), 0, CostAssumptions()).summary
    assert s0["gof_status"] == "DESCRIPTIVE_ONLY"
    assert 0.0 <= s0["ks_statistic"] <= 1.0
    assert s0["ks_pvalue"] is None and s0["ks_pvalue_fixed_threshold"] is None
    assert s0["ks_pvalue_selection_adjusted"] is None
    assert s0["xi_gpd"] is not None and s0["var_95"] > 0


def test_the_headline_fields_carry_their_own_measured_scope():
    """The review's finding was that the screen and the Hill bias are real but invisible where an owner reads them.

    The p-values are withheld by TWO 0.05 tests (so ~10% of genuinely independent samples lose their inference), and
    ``xi_hill`` describes the estimator at ``k_used`` rather than the distribution's tail index (measured: +0.13 bias,
    6.5% true-index coverage on t(3) at the default 5% operating point). Both are properties of the procedure, so the
    summary must ship the caveat with the number instead of leaving it in the module docstring.
    """
    panel = synthetic_panel(seed=3, n_assets=5, n_sessions=800)
    s = T.run(panel, _p(gof_n_mc=0), 0, CostAssumptions()).summary
    assert "two 0.05" in s["dependence_screen_scope"] and "GARCH" in s["dependence_screen_scope"]
    assert "ESTIMATOR" in s["xi_hill_bias_scope"] and "k_used" in s["xi_hill_bias_scope"]
    # the SPEC limitations point at these exact fields, so a reader cannot get the number without the scope
    assert any("xi_hill_bias_scope" in lim for lim in T.SPEC.limitations)
    assert any("dependence_screen_scope" in lim for lim in T.SPEC.limitations)


def test_rows_with_a_gap_or_a_mask_are_dropped_and_counted():
    panel = synthetic_panel(seed=9, n_assets=3, n_sessions=900, mask_prob=0.002)
    res = T.run(panel, _p(gof_n_mc=0), 0, CostAssumptions())
    assert res.summary["rows_dropped_gap_or_mask"] > 0
    assert res.summary["n_obs"] + res.summary["rows_dropped_gap_or_mask"] == len(panel.sessions) - 1
    port, dropped = T.portfolio_returns(panel)
    assert dropped == res.summary["rows_dropped_gap_or_mask"] and len(port) == res.summary["n_obs"]


def test_threshold_mode_k_agrees_with_the_quantile_path():
    """``threshold_mode="k"`` must put the threshold at the (k+1)-th largest loss and report k exceedances, so the Hill
    and GPD estimates always describe the same observations."""
    losses = np.random.default_rng(1).standard_t(3.0, 2000)
    u, k = T.threshold_from_mode(losses, "k", 0.95, 100)
    assert k == 100
    assert u == pytest.approx(float(np.sort(losses)[::-1][100]), rel=1e-12)
    assert int(np.sum(losses > u)) == 100
    u2, k2 = T.threshold_from_mode(losses, "quantile", 0.95, 100)
    assert k2 == int(np.sum(losses > u2)) == int(round(0.05 * len(losses))) == 100
    # at 5% of 2000 the two rules pick the SAME order statistic (k = 100 either way), so the thresholds coincide
    assert u2 == pytest.approx(u, rel=1e-4)
    # a lower quantile is a lower threshold and a larger tail
    u3, k3 = T.threshold_from_mode(losses, "quantile", 0.90, 100)
    assert u3 < u and k3 == 200


# --------------------------------------------------------------------------- the Hill/GPD operating point (P1-B)
def test_hill_and_gpd_cover_the_same_observations_and_the_anchor_is_reported():
    """'Within one standard error' is not a cross-check, and neither is comparing estimators run at different
    thresholds. This fixture pins the three things that must be identical for xi_hill and xi_gpd to describe one tail:
    the exceedance set, k, and - in threshold_mode='k' - the threshold value itself. The (k+1)-th anchor is reported so
    a quantile-mode reader cannot mistake it for the GPD threshold."""
    panel = synthetic_panel(seed=3, n_assets=5, n_sessions=800)
    port, _ = T.portfolio_returns(panel)
    losses = T.to_losses(port.to_numpy(dtype=float))

    # threshold_mode="k": the GPD threshold IS the (k+1)-th largest loss, so both estimators share one value
    u, k = T.threshold_from_mode(losses, "k", 0.95, 60)
    anchor = T.hill_anchor(losses, k)
    assert anchor == u, "in k-mode the Hill anchor and the GPD threshold must be the same number"
    assert int(np.sum(losses > u)) == k
    fit = T.gpd_fit(losses, u, n_mc=0)
    assert fit["n_exceedances"] == k, "the two estimators must describe the same observations"
    assert T.hill_estimate(losses, k)[0] == pytest.approx(
        float(np.mean(np.log(np.sort(losses)[::-1][:k] / anchor))), abs=1e-12)

    # through the engine: the reported keys carry the distinction, and it flips with the mode
    res_k = T.run(panel, _p(threshold_mode="k", k_tail=60), 0, CostAssumptions())
    assert res_k.summary["hill_anchor_is_threshold"] is True
    assert res_k.summary["hill_anchor"] == pytest.approx(res_k.summary["threshold"], abs=1e-12)
    res_q = T.run(panel, _p(threshold_mode="quantile", threshold_quantile=0.95), 0, CostAssumptions())
    s = res_q.summary
    assert s["hill_anchor"] <= s["threshold"] + 1e-15
    assert s["n_exceedances"] == s["k_used"]
    assert s["hill_anchor_is_threshold"] is (s["hill_anchor"] == s["threshold"])

    with pytest.raises(T.MethodRefused, match="1 <= k <"):
        T.hill_anchor(np.array([3.0, 2.0, 1.0]), 3)


# ------------------------------------------------------------------------- T-040 repairs (DEFECT-1, DEFECT-2, DEFECT-3)
def _bound_run(seed=71, **over):
    """n = 1000 sessions at threshold_quantile 0.99 -> k = 10, so the validity bound 1 - n_u/n is 0.99."""
    from egxlab.quant.panel import ResearchPanel
    r = 0.01 * np.random.default_rng(seed).standard_t(4, 1000) / math.sqrt(2.0)
    close = 100.0 * np.concatenate([[1.0], np.cumprod(1.0 + r)])
    idx = pd.date_range("2018-01-01", periods=len(close), freq="B")
    df = pd.DataFrame({"A": close}, index=idx)
    panel = ResearchPanel(origin="SYNTHETIC", close=df, withheld=pd.DataFrame(False, index=idx, columns=df.columns))
    return T.run(panel, _p(threshold_quantile=0.99, gof_n_mc=0, n_boot=50, **over), 5, CostAssumptions())


def test_versions_after_the_t040_repair():
    assert T.VERSION == "tail-risk/2" and T.SPEC.version == "tail-risk/2"
    assert T.GOF_VERSION == "evt-gof/1"                          # the GOF output did not change


def test_a_level_exactly_on_the_validity_bound_reports_the_threshold_despite_float_error():
    assert (1000 / 50) * (1 - 0.95) > 1.0                       # the float error that a naive `> 1` test would trip on
    for xi in (-0.2, 0.0, 0.3):
        assert T.var_gpd(xi, 1.0, 2.0, 1000, 50, 0.95) == 2.0   # S4b: VaR = u exactly on the bound (not a hair below)
    with pytest.raises(T.MethodRefused, match="0.95") as e:
        T.var_gpd(0.3, 1.0, 2.0, 1000, 50, 0.94)                 # strictly below: not estimable, bound named
    assert "validity bound" in str(e.value)


def test_a_below_bound_level_keeps_its_reason_in_its_own_note_not_under_the_es_label():
    res = _bound_run()
    s = res.summary
    t = res.artifacts["var_es"].set_index("level")
    assert pd.isna(t.loc[0.95, "var"]) and "0.99" in t.loc[0.95, "note"]
    assert s["var_95"] is None and s["es_95"] is None
    assert s["var_99"] is not None                               # the valid level is kept
    assert s["es_refused_reason"] is None, "a below-bound level must not surface as an ES refusal"


def test_a_real_es_refusal_still_surfaces_under_the_es_label(monkeypatch):
    orig = T.gpd_fit

    def heavy(*a, **kw):
        out = orig(*a, **kw)
        out["xi_gpd"] = 1.2
        return out
    monkeypatch.setattr(T, "gpd_fit", heavy)
    s = _bound_run().summary
    assert s["xi_ge_1"] is True and s["es_refused_reason"] and "infinite" in s["es_refused_reason"]
    assert "validity bound" not in s["es_refused_reason"]      # the below-bound level 0.95 is a different reason


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_public_helpers_refuse_a_non_finite_loss(bad):
    x = np.arange(1.0, 401.0)
    x[3] = bad
    with pytest.raises(T.MethodRefused, match="non-finite"):
        T.hill_estimate(x, 10)
    with pytest.raises(T.MethodRefused, match="non-finite"):
        T.gpd_fit(x, 350.0)
    with pytest.raises(T.MethodRefused, match="non-finite"):
        T.hill_path(x, [10], block_len=5.0, n_boot=50, level=0.9, seed=1)
    with pytest.raises(T.MethodRefused, match="non-finite"):
        T.exceedance_dependence(x, 350.0)


def test_the_limitations_state_unconditional_evt_and_the_validity_bound():
    text = " ".join(T.SPEC.limitations).lower()
    assert "unconditional" in text and "current volatility" in text and "garch" in text
    assert "1 - n_u/n" in text


def test_a_run_where_no_requested_level_is_valid_is_refused_naming_the_bound_and_the_levels():
    """T-040 review item A: 3000 sessions at threshold_quantile 0.995 give k = 15 and a bound of 0.995, so the default
    levels 0.95 and 0.99 are both below it: refuse the run instead of succeeding with every VaR/ES empty."""
    with pytest.raises(T.MethodRefused, match="no requested VaR/ES level") as e:
        T.run(synthetic_panel(seed=3, n_assets=3, n_sessions=3000),
              _p(gof_n_mc=0, n_boot=50, threshold_quantile=0.995), 1, CostAssumptions())
    msg = str(e.value)
    assert "0.995" in msg and "0.95" in msg and "0.99" in msg


def test_a_mixed_run_still_returns_the_valid_levels():
    res = _bound_run(var_levels=[0.95, 0.99, 0.999])             # bound 0.99: 0.95 refused, 0.99 and 0.999 valid
    s = res.summary
    assert s["var_95"] is None and s["var_99"] is not None and s["var_99"] > s["threshold"] - 1e-12
    t = res.artifacts["var_es"].set_index("level")
    assert pd.isna(t.loc[0.95, "var"]) and t.loc[0.999, "var"] > t.loc[0.99, "var"]
