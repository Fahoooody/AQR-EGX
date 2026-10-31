"""Time-varying hedge ratio (``quant.kalman``): the planted-beta controls that make the filter's claim checkable at all.

Every test here is a control on the estimator, not a claim about a market. The four that matter are the planted changing
beta (does the filter track a known move?), the constant-beta limit (does it invent a move?), causality (does a filtered
state at t use only data up to t?) and the covariance (is the recursion numerically sound?). The synthetic pairs are
built with a MEAN-ZERO log B on purpose: with a log price near 3.4 a step in beta shifts the level of log A as well as
its slope, and a fixed OLS ratio then becomes a spurious-regression artefact that would make the comparison meaningless.
"""
from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd
import pytest
from statsmodels.tools.numdiff import approx_fprime, approx_fprime_cs

from egxlab.quant import kalman as K
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, synthetic_panel, sun_thu_sessions
from egxlab.quant.workbench import run_experiment, validate_params

BETA_RW_VAR = 1e-4          # the engine's documented default


def _p(**kw):
    return validate_params(K.SPEC, kw)


def planted_pair(n: int = 500, betas: tuple[float, float] = (0.5, 1.5), seed: int = 0, sig_b: float = 0.019,
                 sig_a: float = 0.001, sig_eps: float = 0.002) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``log A = alpha + beta_t * log B + eps`` with a mean-zero log B random walk, an alpha random walk and a beta that
    STEPS from ``betas[0]`` to ``betas[1]`` at the halfway session. Returns (log A, log B, true beta path)."""
    rng = np.random.default_rng(seed)
    log_b = np.cumsum(rng.normal(0.0, sig_b, n))
    beta = np.where(np.arange(n) < n // 2, betas[0], betas[1])
    alpha = np.cumsum(rng.normal(0.0, sig_a, n))
    log_a = alpha + beta * log_b + rng.normal(0.0, sig_eps, n)
    return log_a, log_b, beta


def _run_filter(log_a: np.ndarray, log_b: np.ndarray, train_n: int, beta_rw_var: float = BETA_RW_VAR,
                prior: tuple[float, float] | None = None) -> tuple[dict, dict, np.ndarray]:
    """The engine's own two steps (training-only centre + prior, then a forward filter) on an explicit pair."""
    centre = float(np.mean(log_b[:train_n]))
    x = log_b - centre
    if prior is None:
        pb = K.ols_beta(log_a[:train_n], x[:train_n])
        prior = (float(np.mean(log_a[:train_n] - pb * x[:train_n])), pb)
    fit = K.fit_hyperparameters(log_a[:train_n], x[:train_n], beta_rw_var, prior)
    return fit, K.filter_states(log_a, x, beta_rw_var, fit["params"], prior), x


# ---------------------------------------------------------------------------------------- 1. planted changing beta
def test_planted_step_beta_is_tracked():
    """The filter must follow a beta that steps 0.5 -> 1.5 halfway, and beat a fixed (training-window) OLS ratio in the
    second half. Both bounds are far outside what the five seeds below actually produce, so this is a real control."""
    h = 250
    for seed in range(5):
        log_a, log_b, beta = planted_pair(seed=seed)
        _, st, x = _run_filter(log_a, log_b, h)
        fb = st["beta_filtered"]
        ols_fixed = K.ols_beta(log_a[:h], x[:h])          # one ratio estimated on the first half and held
        corr = float(np.corrcoef(fb, beta)[0, 1])
        mae2 = float(np.abs(fb[h:] - beta[h:]).mean())
        ols_mae2 = float(np.abs(ols_fixed - beta[h:]).mean())
        assert corr > 0.8, f"seed {seed}: filtered beta correlates {corr:.3f} with the true path"
        assert mae2 < ols_mae2, f"seed {seed}: filter MAE {mae2:.3f} is not better than the fixed OLS {ols_mae2:.3f}"
        # the fixed OLS ratio is the first-half level (0.5), so its second-half error is ~1.0 by construction
        assert ols_mae2 == pytest.approx(1.0, abs=0.1)
        assert mae2 < 0.25, f"seed {seed}: filter MAE {mae2:.3f} in the second half"
        # and it ends near the true 1.5, not halfway
        assert fb[-1] == pytest.approx(1.5, abs=0.2), f"seed {seed}: last filtered beta {fb[-1]:.3f}"


# ----------------------------------------------------------------------------------------- 2. constant-beta limit
def test_constant_beta_stays_put_and_does_not_drift():
    """With a constant true beta the filtered path must stay near it and must not drift. The 0.05 / 0.15 tolerances are
    set from the observed cross-seed spread of the second-half mean (<= 0.014 over these four seeds), i.e. ~3.5x that
    spread, NOT from the filter's own reported covariance - that covariance is over-confident whenever sigma_alpha^2 is
    pinned at a bound, which is the usual case on a persistent regressor."""
    h = 250
    for seed in range(4):
        log_a, log_b, beta = planted_pair(betas=(0.8, 0.8), seed=seed)
        _, st, _ = _run_filter(log_a, log_b, h)
        fb = st["beta_filtered"]
        mean1, mean2 = float(fb[50:h].mean()), float(fb[h:].mean())
        assert abs(mean2 - 0.8) <= 0.05, f"seed {seed}: second-half mean {mean2:.4f} is not close to 0.8"
        assert abs(mean2 - mean1) <= 0.05, f"seed {seed}: the hedge ratio drifted by {mean2 - mean1:+.4f}"
        assert float(np.max(np.abs(fb[50:] - 0.8))) <= 0.15, f"seed {seed}: max deviation from 0.8 too large"
        assert bool(np.all(beta == 0.8))


# ----------------------------------------------------------------------------------------------------- 3. causality
def test_filtered_states_are_causal_and_smoothed_states_are_not():
    """Run the filter on the first 70% of sessions, then on the whole sample with the SAME parameters and prior: the
    filtered states over the common prefix must be bit-for-bit identical, and perturbing only the future observations
    must leave every past filtered value untouched. The smoothed states must then move - otherwise the two are the same
    object and the distinction the engine reports would be a fiction."""
    n, k = 500, 350
    log_a, log_b, _ = planted_pair(seed=1)
    centre = float(np.mean(log_b[:250]))
    x = log_b - centre
    pb = K.ols_beta(log_a[:250], x[:250])
    prior = (float(np.mean(log_a[:250] - pb * x[:250])), pb)
    fit = K.fit_hyperparameters(log_a[:250], x[:250], BETA_RW_VAR, prior)
    params = fit["params"]

    prefix = K.filter_states(log_a[:k], x[:k], BETA_RW_VAR, params, prior)
    whole = K.filter_states(log_a, x, BETA_RW_VAR, params, prior)
    assert np.array_equal(prefix["beta_filtered"], whole["beta_filtered"][:k])
    assert np.array_equal(prefix["alpha_filtered"], whole["alpha_filtered"][:k])
    assert np.array_equal(prefix["state_cov"][:, :, :], whole["state_cov"][:, :, :k])

    perturbed_a = log_a.copy()
    perturbed_a[k:] = perturbed_a[k:] + 0.05 * np.sin(np.arange(n - k) / 7.0)
    pert = K.filter_states(perturbed_a, x, BETA_RW_VAR, params, prior)
    assert np.array_equal(pert["beta_filtered"][:k], whole["beta_filtered"][:k])
    assert np.array_equal(pert["alpha_filtered"][:k], whole["alpha_filtered"][:k])

    # the smoother, by contrast, uses the whole window: it MUST move on the prefix when the future changes
    assert np.max(np.abs(prefix["beta_smoothed"] - whole["beta_smoothed"][:k])) > 1e-6
    assert np.max(np.abs(pert["beta_smoothed"][:k] - whole["beta_smoothed"][:k])) > 1e-6
    # and the summary says so in words, so a reader cannot mistake one for the other
    panel = synthetic_panel(seed=3, n_assets=2, n_sessions=300, pairs=1)
    res = K.run(panel, _p(), 0, CostAssumptions())
    assert res.summary["beta_smoothed_is_retrospective"] is True


# ---------------------------------------------------------------------------------------- 4. covariance behaviour
def test_filtered_covariance_is_symmetric_and_positive_definite():
    """The filtered state covariance must be symmetric and positive definite at EVERY session. statsmodels accumulates
    with ``dot``, so exact symmetry is not guaranteed; 1e-12 relative is a numerical-noise bound, not a weakening."""
    log_a, log_b, _ = planted_pair(seed=2)
    _, st, _ = _run_filter(log_a, log_b, 250)
    cov = st["state_cov"]
    assert cov.shape == (2, 2, len(log_a))
    assert np.all(np.isfinite(cov))
    asym = np.max(np.abs(cov - np.transpose(cov, (1, 0, 2))), axis=(0, 1))
    scale = np.max(np.abs(cov), axis=(0, 1))
    assert np.all(asym <= 1e-12 * np.maximum(scale, 1e-300))
    eig = np.linalg.eigvalsh(np.moveaxis(cov, 2, 0))
    assert np.all(eig > 0), f"smallest eigenvalue {eig.min():.3e}"


# ------------------------------------------------------------------------------------------ 5. degenerate input
def test_constant_regressor_is_refused():
    """A constant B series makes the hedge ratio unidentified. The engine must refuse with an actionable message rather
    than return its prior as if it were an estimate."""
    flat = np.full(300, np.log(25.0))
    with pytest.raises(ValueError, match="constant"):
        K.check_regressor(flat, "log B")
    with pytest.raises(ValueError, match="unidentified"):
        K.check_regressor(np.log(np.full(300, 25.0)), "log B")
    # a numerically constant series (1e-15 jitter) is also refused
    jitter = np.log(25.0) + np.linspace(0, 1e-13, 300)
    with pytest.raises(ValueError, match="constant"):
        K.check_regressor(jitter, "log B")
    # and through the panel path
    sessions = sun_thu_sessions(__import__("datetime").date(2024, 1, 7), 300)
    rng = np.random.default_rng(0)
    a = np.exp(np.cumsum(rng.normal(0, 0.02, 300)) + np.log(30.0))
    b = np.full(300, 25.0)
    idx = pd.Index(sessions, name="session")
    panel = ResearchPanel("SYNTHETIC", pd.DataFrame({"A": a, "B": b}, index=idx),
                          pd.DataFrame(False, index=idx, columns=["A", "B"]))
    with pytest.raises(ValueError, match="constant"):
        K.run(panel, _p(min_obs=40), 0, CostAssumptions())


def test_short_or_degenerate_windows_are_refused():
    panel = synthetic_panel(seed=3, n_assets=3, n_sessions=200)
    with pytest.raises(ValueError, match="min_obs"):
        K.run(panel, _p(min_obs=500), 0, CostAssumptions())
    with pytest.raises(ValueError, match="not in the panel"):
        K.run(panel, _p(pair="SYN01/NOPE"), 0, CostAssumptions())
    with pytest.raises(ValueError, match="itself"):
        K.run(panel, _p(pair="SYN01/SYN01"), 0, CostAssumptions())
    with pytest.raises(ValueError, match="must be written"):
        K.run(panel, _p(pair="SYN01"), 0, CostAssumptions())
    one = synthetic_panel(seed=3, n_assets=1, n_sessions=200)
    with pytest.raises(ValueError, match="needs two securities"):
        K.run(one, _p(), 0, CostAssumptions())
    with pytest.raises(ValueError, match="at least two rows"):
        K.ols_beta(np.array([1.0]), np.array([1.0]))
    with pytest.raises(ValueError, match="varying regressor"):
        K.ols_beta(np.array([1.0, 2.0]), np.array([3.0, 3.0]))


# ------------------------------------------------------------------------------------- no look-ahead on the panel
def test_hyperparameters_and_prior_use_training_sessions_only():
    """Scaling every close AFTER the training window must not change the fitted variances, the regressor centre or the
    prior: those are training-only statistics."""
    panel = synthetic_panel(seed=5, n_assets=3, n_sessions=400, pairs=1)
    n = len(panel.sessions)
    train_n = int(n * 0.5)
    later = panel.close.copy()
    cut = train_n + 1
    later.iloc[cut:] = later.iloc[cut:].to_numpy() * np.linspace(1.0, 1.5, n - cut)[:, None]
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, panel.volume)
    a = K.run(panel, _p(), 0, CostAssumptions())
    b = K.run(other, _p(), 0, CostAssumptions())
    for key in ("sigma_obs2", "sigma_alpha2", "loglik", "ols_beta_train"):
        assert a.summary[key] == pytest.approx(b.summary[key], rel=1e-12), key
    assert a.artifacts["fit"]["regressor_centre_log_b"] == pytest.approx(b.artifacts["fit"]["regressor_centre_log_b"])
    # but the test-window filtered path must have moved, or the check above would be vacuous
    assert not np.allclose(a.artifacts["hedge_paths"]["beta_filtered"].to_numpy()[-50:],
                           b.artifacts["hedge_paths"]["beta_filtered"].to_numpy()[-50:])


def test_a_gap_never_becomes_adjacent_sessions():
    """A missing close splits the usable window; the engine must use the longest contiguous run and never treat the two
    sides of the gap as consecutive sessions."""
    sessions = sun_thu_sessions(__import__("datetime").date(2024, 1, 7), 400)
    rng = np.random.default_rng(4)
    log_b = np.cumsum(rng.normal(0, 0.02, 400))
    log_a = 0.7 * log_b + rng.normal(0, 0.002, 400)
    close = pd.DataFrame({"A": np.exp(log_a), "B": np.exp(log_b)}, index=pd.Index(sessions, name="session"))
    close.iloc[150:200, :] = np.nan                              # a 50-session gap in both
    panel = ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=close.index, columns=close.columns))
    first, last = K.usable_window(panel, "A", "B")
    assert not (first <= 150 <= last and first <= 199 <= last), "the window straddles the gap"
    assert last < 150 or first > 199
    assert last - first + 1 == 200                               # the longest side, not the whole 400 rows


def test_masked_returns_are_excluded_from_the_window():
    panel = synthetic_panel(seed=7, n_assets=3, n_sessions=300, pairs=1, mask_prob=0.02)
    first, last = K.usable_window(panel, "SYN01", "SYN02")
    assert not panel.withheld[["SYN01", "SYN02"]].iloc[first + 1:last + 1].to_numpy(dtype=bool).any()


# ----------------------------------------------------------------------------------------------- reporting contract
def test_beta_rw_var_is_reported_and_controls_tracking_speed():
    """The random-walk variance is a STATED choice, so it must appear in the summary and must actually change how far
    the filter is willing to move: a larger value tracks the planted step faster."""
    h = 250
    log_a, log_b, beta = planted_pair(seed=0)
    _, slow, _ = _run_filter(log_a, log_b, h, beta_rw_var=1e-8)
    _, fast, _ = _run_filter(log_a, log_b, h, beta_rw_var=1e-2)
    assert abs(fast["beta_filtered"][-1] - 1.5) < abs(slow["beta_filtered"][-1] - 1.5)
    assert float(np.abs(fast["beta_filtered"][h:] - beta[h:]).mean()) < float(
        np.abs(slow["beta_filtered"][h:] - beta[h:]).mean())


def test_engine_reports_its_fit_and_runs_through_the_workbench(tmp_path):
    panel = synthetic_panel(seed=6, n_assets=4, n_sessions=500, pairs=2)
    res = K.run(panel, _p(pair="SYN01/SYN02"), 0, CostAssumptions())
    assert res.summary["pair"] == "SYN01/SYN02"
    assert res.summary["converged"] is True
    assert res.summary["sessions_used"] == 500
    assert res.summary["filter_cov_min_eigenvalue"] > 0
    assert res.summary["sigma_alpha2_at_bound"] in (True, False)
    assert isinstance(res.summary["stability"], str) and len(res.summary["stability"]) > 40
    hp = res.artifacts["hedge_paths"]
    assert list(hp.columns) == ["beta_filtered", "beta_smoothed", "alpha_filtered",
                                "beta_filtered_sd", "beta_smoothed_sd", "ols_beta_rolling"]
    assert hp.index.name == "session" and len(hp) == 500
    assert hp["ols_beta_rolling"].iloc[:59].isna().all()          # the rolling reference is causal
    assert (hp["beta_filtered_sd"].to_numpy() > 0).all() and (hp["beta_smoothed_sd"].to_numpy() > 0).all()
    assert res.summary["beta_last_sd"] == pytest.approx(float(hp["beta_filtered_sd"].iloc[-1]))
    assert res.summary["beta_sd_mean"] == pytest.approx(float(hp["beta_filtered_sd"].mean()))
    inv = res.artifacts["innovations"]
    assert np.isfinite(inv["std_forecast_error"].to_numpy(dtype=float)[1:]).all()
    assert (inv["forecast_error_var"].to_numpy(dtype=float)[1:] > 0).all()
    fit = res.artifacts["fit"]
    assert fit["sigma_obs2"] > 0 and fit["sigma_alpha2"] >= 0
    assert fit["deterministic"] is True and fit["seed_used"] is False
    assert fit["train_last_session"] < fit["test_last_session"]

    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "kalman",
                            panel_spec={"kind": "synthetic", "seed": 6, "n_assets": 4, "n_sessions": 500, "pairs": 2},
                            params={"pair": "SYN01/SYN02"})
    assert rec.status == "SUCCEEDED", rec.error
    assert rec.summary["pair"] == "SYN01/SYN02" and rec.summary["converged"] is True


def test_the_uncertainty_port_is_the_filter_covariance_diagonal():
    """SPEC declares ``hedge_ratio_uncertainty`` as a port, so the artifact must carry it, and it must be the filtered
    covariance's beta diagonal rather than some unrelated scale. Reproduced here from the REPORTED fit numbers (the
    centre and prior in the ``fit`` artifact), so a change in either the emitted columns or the fit is visible."""
    panel = synthetic_panel(seed=6, n_assets=2, n_sessions=300, pairs=1)
    res = K.run(panel, _p(), 0, CostAssumptions())
    fit, hp = res.artifacts["fit"], res.artifacts["hedge_paths"]
    first, last = K.usable_window(panel, "SYN01", "SYN02")
    close = panel.close.astype(float)
    log_a = np.log(close["SYN01"].to_numpy(dtype=float)[first:last + 1])
    log_b = np.log(close["SYN02"].to_numpy(dtype=float)[first:last + 1])
    x = log_b - fit["regressor_centre_log_b"]
    st = K.filter_states(log_a, x, _p()["beta_rw_var"], K.pack(fit["sigma_obs2"], fit["sigma_alpha2"]),
                         (fit["prior_mean_alpha"], fit["prior_mean_beta"]))
    assert np.allclose(hp["beta_filtered"].to_numpy(), st["beta_filtered"], rtol=1e-9, atol=1e-12)
    assert np.allclose(hp["beta_filtered_sd"].to_numpy(), np.sqrt(np.maximum(st["state_cov"][1, 1, :], 0.0)),
                       rtol=1e-9, atol=0.0)
    assert np.allclose(hp["beta_smoothed_sd"].to_numpy(),
                       np.sqrt(np.maximum(st["smoothed_state_cov"][1, 1, :], 0.0)), rtol=1e-9, atol=0.0)
    # a smoother cannot widen a covariance, so the retrospective column is never the wider interval
    assert (hp["beta_smoothed_sd"].to_numpy() <= hp["beta_filtered_sd"].to_numpy() * (1 + 1e-12) + 1e-15).all()


def test_the_reported_score_is_a_real_complex_step_derivative():
    """statsmodels differentiates this likelihood by the COMPLEX-STEP method. A ``float()`` cast anywhere in the
    parameter path makes every such derivative exactly zero, and a zero gradient is what an optimiser reads as
    stationary - so the reported ``converged`` flag would be measuring nothing. Three controls: no ``ComplexWarning``
    escapes the fit (the pre-repair code raised three), the score is non-zero where the likelihood is genuinely steep,
    and it equals a central finite difference of the same log-likelihood. The exact gradient magnitudes quoted in an
    earlier docstring were measured on an unrecorded fixture and are not asserted (T-013 R7); only the agreement is."""
    h = 250
    log_a, log_b, _ = planted_pair(seed=0)
    x = log_b - float(np.mean(log_b[:h]))
    pb = K.ols_beta(log_a[:h], x[:h])
    prior = (float(np.mean(log_a[:h] - pb * x[:h])), pb)
    mod = K.TVPHedge(log_a[:h], x[:h], BETA_RW_VAR, prior)
    start = np.array([mod.start_params[0], math.log(1e-6)])
    with warnings.catch_warnings():
        warnings.simplefilter("error", np.exceptions.ComplexWarning)
        res = mod.fit(start_params=start, disp=False, maxiter=500, method="lbfgs")
    p = np.asarray(res.params)
    assert np.all(np.isfinite(p))

    trial = p - np.array([1.0, 0.0])
    cs = np.asarray(approx_fprime_cs(trial, mod.loglike))
    central = np.asarray(approx_fprime(trial, mod.loglike, epsilon=1e-5, centered=True))
    assert abs(cs[0]) > 1e2, f"the complex-step gradient is {cs}, which is the zero-gradient defect"
    assert cs[0] == pytest.approx(central[0], rel=1e-6)
    # the second component is ~7e-5, so only a relative tolerance says anything; measured agreement is 4.5e-4
    assert cs[1] == pytest.approx(central[1], rel=5e-3)
    assert np.asarray(mod.score(trial)) == pytest.approx(cs, rel=1e-9)


def test_caller_contract_breaks_are_plain_value_errors_not_method_refusals():
    """``MethodRefused`` subclasses ValueError, and the workbench records it as a domain REFUSAL. A mismatched array
    length or a bad variance is a pipeline bug in the caller, not a statement that this data cannot support the
    method, so check the exact class rather than the ValueError ancestry."""
    with pytest.raises(ValueError) as e_len:
        K.TVPHedge(np.zeros(10), np.zeros(9), BETA_RW_VAR)
    assert type(e_len.value) is ValueError and "same length" in str(e_len.value)
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError) as e_bad:
            K.TVPHedge(np.zeros(10), np.zeros(10), bad)
        assert type(e_bad.value) is ValueError and "beta_rw_var" in str(e_bad.value)
    with pytest.raises(ValueError) as e_pack:
        K.pack(0.0, 1e-6)
    assert type(e_pack.value) is ValueError and "sigma_obs^2" in str(e_pack.value)
    # a data-driven break, by contrast, IS a refusal: the two classes must not have been collapsed into one
    with pytest.raises(K.MethodRefused):
        K.check_regressor(np.full(300, math.log(25.0)), "log B")
    assert issubclass(K.MethodRefused, ValueError) and K.MethodRefused is not ValueError


def test_the_headline_fields_carry_their_own_measured_scope():
    """The coverage and centring claims are exactly the kind a reader would otherwise take on trust, and both are
    measured counter-examples to the earlier prose, so the summary must carry them next to the fields they qualify.
    T-018 moved this pin from the unreproduced decimals (which it used to require) to the repaired text: the scope
    is still shipped and referenced, and the figures T-013 could not reproduce are gone with the reason stated."""
    panel = synthetic_panel(seed=6, n_assets=2, n_sessions=300, pairs=1)
    s = K.run(panel, _p(), 0, CostAssumptions()).summary
    for fig in ("94.59", "78.74", "0.0271", "1.81", "0.265", "3.403"):
        assert fig not in s["filter_coverage_scope"] and fig not in s["centring_scope"]
    assert "not reproducible as stated" in s["filter_coverage_scope"] and "not reproducible as stated" in s["centring_scope"]
    assert any("filter_coverage_scope" in lim for lim in K.SPEC.limitations)
    assert any("centring_scope" in lim for lim in K.SPEC.limitations)
    # these are long-form qualifications, so they must be APPENDED: the list view shows the first eight scalar keys
    keys = list(s)
    assert keys.index("filter_coverage_scope") > keys.index("stability") > 7


def test_a_degenerate_panel_is_refused_through_the_workbench(tmp_path):
    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "kalman",
                            panel_spec={"kind": "synthetic", "seed": 3, "n_assets": 3, "n_sessions": 200},
                            params={"min_obs": 500})
    assert rec.status in ("REFUSED", "FAILED")
    assert "min_obs" in (rec.error or "")


def test_pack_unpack_round_trip_and_bounds():
    for so2, sa2 in ((1e-6, 1e-8), (4e-5, 4e-5), (1e-4, 1e-7)):
        got = K.unpack(K.pack(so2, sa2))
        assert got["sigma_obs2"] == pytest.approx(so2, rel=1e-9)
        assert got["sigma_alpha2"] == pytest.approx(sa2, rel=1e-6)
    # sigma_alpha^2 = 0 is CLIPPED to the documented lower bound (1e-12 x sigma_obs^2), not silently kept at zero:
    # the engine must not claim a variance it cannot represent.
    zero = K.unpack(K.pack(1e-4, 0.0))
    assert zero["sigma_alpha2"] == pytest.approx(1e-12 * 1e-4, rel=1e-9)
    assert zero["q"] == pytest.approx(1e-12, rel=1e-9)
    with pytest.raises(ValueError):
        K.pack(0.0, 1e-6)
    with pytest.raises(ValueError):
        K.pack(float("nan"), 1e-6)
    with pytest.raises(ValueError):
        K.pack(1e-6, -1.0)
    with pytest.raises(ValueError):
        K.TVPHedge(np.zeros(10), np.zeros(10), -1.0)          # a negative random-walk variance is not a model
