"""The exponential Hawkes engine (QR-B05): the closed form, parameter recovery, the compensator, the null control and
reproducibility. Synthetic event streams only; no network.

The decisive tests are the hand-computed log-likelihood — the only check that can catch a wrong recursion in the
intensity or the compensator, which is the defect this engine had on its first run — and the residual goodness-of-fit
pair, which pins the naive KS p-value down as a statistic rather than a test.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest
from scipy import stats

from egxlab.quant import hawkes as H
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import synthetic_panel
from egxlab.quant.workbench import MethodRefused, run_experiment


# ----------------------------------------------------------------------------------------------- the closed form
def test_loglik_matches_a_hand_computation_to_machine_precision():
    ts = np.array([0.5, 1.0, 2.0])
    horizon, mu, alpha, beta = 3.0, 0.4, 0.5, 1.2
    lam = [mu,
           mu + alpha * math.exp(-beta * (1.0 - 0.5)),
           mu + alpha * (math.exp(-beta * (2.0 - 0.5)) + math.exp(-beta * (2.0 - 1.0)))]
    tail = sum(1.0 - math.exp(-beta * (horizon - t)) for t in ts)
    hand = sum(math.log(x) for x in lam) - mu * horizon - (alpha / beta) * tail
    assert H.loglik(ts, horizon, mu, alpha, beta) == pytest.approx(hand, abs=1e-12)


def test_intensity_matches_a_hand_computation():
    ts = np.array([0.5, 1.0, 2.0])
    mu, alpha, beta = 0.4, 0.5, 1.2
    # lags from t = 2.5 to the three events are 2.0, 1.5 and 0.5 sessions
    hand = mu + alpha * (math.exp(-beta * 2.0) + math.exp(-beta * 1.5) + math.exp(-beta * 0.5))
    assert H.intensity(2.5, ts, mu, alpha, beta) == pytest.approx(hand, abs=1e-12)


def test_an_event_at_or_after_t_does_not_raise_the_intensity_at_t():
    """Only STRICTLY earlier events contribute. An event at t itself must not add alpha (exp(0) = 1 is the trap)."""
    ts = np.array([0.5, 1.0, 2.0])
    assert H.intensity(0.5 - 1e-12, ts, 0.4, 0.5, 1.2) == pytest.approx(0.4, abs=1e-9)
    assert H.intensity(0.5, ts, 0.4, 0.5, 1.2) == pytest.approx(0.4, abs=1e-9)
    # and just after it, exactly one jump of size alpha
    assert H.intensity(0.5 + 1e-12, ts, 0.4, 0.5, 1.2) == pytest.approx(0.4 + 0.5, abs=1e-6)


def test_compensator_equals_the_analytic_integral_on_one_event():
    # a single event at t=1: Lambda(1) = mu*1 + (alpha/beta)(1 - exp(0)) = mu
    lam = H.compensator(np.array([1.0]), 5.0, 0.3, 0.9, 2.0)
    assert lam[0] == pytest.approx(0.3, abs=1e-12)


def test_compensator_increments_are_positive_and_the_residuals_are_a_probability():
    ev = H.simulate_hawkes(0.5, 0.6, 1.5, 500.0, seed=3)
    lam = H.compensator(ev, 500.0, 0.5, 0.6, 1.5)
    assert np.all(np.diff(lam) > 0)
    r = H.transformed_residuals(ev, 500.0, 0.5, 0.6, 1.5)
    assert np.all((r > 0) & (r <= 1))


# ----------------------------------------------------------------------------------------------- simulation
def test_the_simulated_rate_matches_the_stationary_rate():
    mu, alpha, beta = 0.5, 0.6, 1.5
    ev = H.simulate_hawkes(mu, alpha, beta, 4000.0, seed=11)
    theoretical = mu / (1 - alpha / beta)
    # the count over one long window is Poisson-ish; allow 4 standard deviations of the count
    sd = math.sqrt(theoretical * 4000.0)
    assert abs(ev.size - theoretical * 4000.0) < 4 * sd


def test_a_supercritical_parameter_set_is_refused():
    with pytest.raises(MethodRefused, match="supercritical"):
        H.simulate_hawkes(0.5, 2.0, 1.5, 100.0, seed=1)


def test_simulation_is_reproducible_and_seed_dependent():
    a = H.simulate_hawkes(0.5, 0.6, 1.5, 500.0, seed=7)
    b = H.simulate_hawkes(0.5, 0.6, 1.5, 500.0, seed=7)
    c = H.simulate_hawkes(0.5, 0.6, 1.5, 500.0, seed=8)
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_event_times_are_strictly_increasing_and_inside_the_window():
    ev = H.simulate_hawkes(0.8, 0.5, 2.0, 300.0, seed=2)
    assert np.all(np.diff(ev) > 0)
    assert ev[0] > 0 and ev[-1] < 300.0


# ----------------------------------------------------------------------------------------------- estimation
def test_parameter_recovery_on_a_simulated_stream():
    mu, alpha, beta = 0.5, 0.6, 1.5
    ev = H.simulate_hawkes(mu, alpha, beta, 4000.0, seed=11)
    f = H.fit(ev, 4000.0, n_starts=4)
    assert f["converged"] is True
    # tolerances are the observed asymptotic standard errors, not an arbitrary percentage
    se = f["se"]
    assert se is not None, "the information matrix should be well behaved on this sample"
    assert abs(f["mu"] - mu) < 4 * se["mu"]
    assert abs(f["alpha"] - alpha) < 4 * se["alpha"]
    assert abs(f["beta"] - beta) < 4 * se["beta"]
    assert f["branching_ratio"] == pytest.approx(alpha / beta, abs=0.10)


def test_the_compensator_residuals_are_uniform_AT_THE_TRUE_PARAMETERS():
    """The time-change transform is checked with the parameters that generated the stream.

    Testing it at the FITTED parameters is not a uniformity test: estimation makes the residuals systematically too
    well-behaved (see test_the_naive_residual_p_value_is_not_a_test_and_the_calibrated_one_is)."""
    ev = H.simulate_hawkes(0.5, 0.6, 1.5, 3000.0, seed=11)
    r = H.transformed_residuals(ev, 3000.0, 0.5, 0.6, 1.5)
    ks = stats.kstest(r, "uniform")
    assert ks.pvalue > 0.01, f"compensator residuals are not uniform: KS p={ks.pvalue:.4g}"
    assert r.mean() == pytest.approx(0.5, abs=0.03)


def test_a_poisson_stream_is_not_mistaken_for_a_self_exciting_one():
    rng = np.random.default_rng(5)
    ev = np.sort(rng.uniform(0.0, 3000.0, size=1500))
    f = H.fit(ev, 3000.0)
    poi = H.poisson_fit(ev, 3000.0)
    assert f["branching_ratio"] < 0.15, "a memoryless stream must not show strong self-excitation"
    # the Hawkes model buys two extra parameters: it must NOT win on this sample
    assert poi["aic"] - f["aic"] < 5.0


def test_the_fit_is_deterministic():
    ev = H.simulate_hawkes(0.5, 0.6, 1.5, 1500.0, seed=4)
    a = H.fit(ev, 1500.0, n_starts=3)
    b = H.fit(ev, 1500.0, n_starts=3)
    assert (a["mu"], a["alpha"], a["beta"]) == (b["mu"], b["alpha"], b["beta"])


def test_too_few_events_is_refused():
    with pytest.raises(MethodRefused, match="at least"):
        H.fit(np.array([1.0, 2.0, 3.0]), 10.0)


def test_duplicate_event_times_are_refused():
    ev = np.concatenate([H.simulate_hawkes(0.5, 0.6, 1.5, 200.0, seed=1), [5.0, 5.0]])
    with pytest.raises(MethodRefused, match="strictly increasing"):
        H.fit(ev, 200.0)


def test_an_event_outside_the_window_is_refused():
    with pytest.raises(MethodRefused, match="inside the window"):
        H.fit(np.linspace(1, 50, 60), 40.0)


def test_event_times_before_the_window_origin_are_refused():
    """The likelihood integrates from 0 and anchors the history there, so a negative index is fitted as a gap."""
    ev = np.arange(-2.0, 10.0, 0.5)                       # 24 events, enough to clear MIN_EVENTS
    assert ev.size >= H.MIN_EVENTS
    with pytest.raises(MethodRefused, match="before the window origin"):
        H.fit(ev, 40.0)


def test_a_non_finite_event_time_is_refused():
    ev = np.linspace(1.0, 30.0, 40)
    ev[7] = np.nan
    with pytest.raises(MethodRefused, match="non-finite"):
        H.fit(ev, 40.0)
    ev[7] = np.inf
    with pytest.raises(MethodRefused, match="non-finite"):
        H.fit(ev, 40.0)


def test_a_supercritical_fit_is_refused_rather_than_reported():
    # a bursty stream that drives the optimiser toward alpha/beta >= 1 must not come back as a usable model
    rng = np.random.default_rng(1)
    base = np.sort(rng.uniform(0, 100.0, 40))
    burst = base[:40] + rng.normal(0, 0.02, 40)
    ev = np.sort(np.concatenate([base, burst]))
    ev = ev[(ev > 0) & (ev < 100.0)]
    try:
        f = H.fit(ev, 100.0)
    except MethodRefused as e:
        assert "not stationary" in str(e) or "at least" in str(e)
    else:
        assert f["branching_ratio"] < 1.0, "a reported fit must always be subcritical"


# ----------------------------------------------------------------------------------------------- the engine
def test_the_engine_runs_through_the_workbench_on_a_simulated_stream(tmp_path):
    home = QuantHome(tmp_path / "q")
    rec, new = run_experiment(home, "hawkes", panel_spec={"kind": "none"},
                              params={"source": "simulated", "mu": 0.5, "alpha": 0.6, "beta": 1.5,
                                      "n_sessions": 3000}, seed=11)
    assert new is True and rec.status == "SUCCEEDED", rec.error
    s = rec.summary
    assert s["n_events"] > 1000
    assert 0.0 < s["branching_ratio"] < 1.0
    assert s["recovery_rel_error"] < 0.25
    assert 0.0 <= s["ks_statistic"] <= 1.0
    assert s["ks_pvalue"] is None and s["ks_pvalue_kind"] == "DESCRIPTIVE_ONLY"
    assert "hawkes_intensity" in rec.artifacts
    assert rec.artifacts["hawkes_intensity"]["kind"] == "table"


def test_the_engine_runs_on_a_panel_event_stream(tmp_path):
    home = QuantHome(tmp_path / "q")
    panel = synthetic_panel(seed=9, n_assets=3, n_sessions=900, jump_prob=0.03)
    rec, _ = run_experiment(home, "hawkes",
                            panel_spec={"kind": "synthetic", "seed": 9, "n_assets": 3, "n_sessions": 900,
                                        "jump_prob": 0.03},
                            params={"source": "panel_threshold", "threshold_quantile": 0.95}, seed=1)
    assert rec.status in ("SUCCEEDED", "REFUSED"), rec.error
    if rec.status == "SUCCEEDED":
        assert rec.summary["n_events"] >= H.MIN_EVENTS
        assert rec.summary["unit"].startswith("session")
        # the same inputs return the stored record rather than recomputing
        again, created = run_experiment(home, "hawkes",
                                        panel_spec={"kind": "synthetic", "seed": 9, "n_assets": 3,
                                                    "n_sessions": 900, "jump_prob": 0.03},
                                        params={"source": "panel_threshold", "threshold_quantile": 0.95}, seed=1)
        assert created is False and again.experiment_id == rec.experiment_id
    assert panel.securities[0] == "SYN01"


def test_a_simulated_run_without_a_seed_is_refused():
    with pytest.raises(MethodRefused, match="seed"):
        H.run(None, {"source": "simulated", "mu": 0.5, "alpha": 0.6, "beta": 1.5, "n_sessions": 500,
                     "intensity_points": 50, "n_starts": 2, "security": "", "threshold_quantile": 0.95,
                     "volume_quantile": 0.0, "train_fraction": 0.6, "resid_n_mc": 0}, None, None)


def test_the_threshold_source_needs_a_panel():
    with pytest.raises(MethodRefused, match="panel"):
        H.run(None, {"source": "panel_threshold", "security": "", "threshold_quantile": 0.95, "volume_quantile": 0.0,
                     "train_fraction": 0.6, "mu": 0.3, "alpha": 0.6, "beta": 1.5, "n_sessions": 500,
                     "intensity_points": 50, "n_starts": 2, "resid_n_mc": 0}, 1, None)


# --------------------------------------------------------------------------------- the residual goodness of fit
def test_a_calibrated_p_value_without_a_seed_is_refused():
    """A Monte-Carlo p-value whose draws are not reproducible is not a reproducible result."""
    panel = synthetic_panel(seed=9, n_assets=3, n_sessions=900, jump_prob=0.03)
    with pytest.raises(MethodRefused, match="resid_n_mc"):
        H.run(panel, {"source": "panel_threshold", "security": "", "threshold_quantile": 0.95,
                      "volume_quantile": 0.0, "train_fraction": 0.6, "mu": 0.3, "alpha": 0.6, "beta": 1.5,
                      "n_sessions": 500, "intensity_points": 50, "n_starts": 2, "resid_n_mc": 20}, None, None)


def test_the_naive_residual_p_value_is_not_a_test_and_the_calibrated_one_is():
    """The defect this repair removes, kept as a regression test.

    On streams generated by the model itself, a plain ``kstest`` of the fitted-parameter residuals almost never
    rejects: estimation makes the residuals look too uniform. Measured on this host over 60 true-Hawkes streams the
    naive p-value rejected 0 times at the 5% level (median 0.80). The calibrated p-value is computed against the
    distribution the procedure actually produces, so it behaves like a p-value.
    """
    ev = H.simulate_hawkes(0.5, 0.6, 1.5, 700.0, seed=11)
    f = H.fit(ev, 700.0)
    naive = stats.kstest(H.transformed_residuals(ev, 700.0, f["mu"], f["alpha"], f["beta"]), "uniform").pvalue
    assert naive > 0.05, "this fixture is meant to show the naive statistic failing to reject on a true null"

    g = H.calibrate_residual_ks(ev, 700.0, f, n_mc=40, seed=1234)
    assert g["kind"] == "parametric_bootstrap_calibrated"
    assert g["RESID_GOF_VERSION"] == H.RESID_GOF_VERSION
    assert g["ks_statistic"] == pytest.approx(H.residual_ks(ev, 700.0, f["mu"], f["alpha"], f["beta"]))
    assert 0.0 < g["pvalue"] <= 1.0
    assert g["resid_valid_draws"] >= max(10, math.ceil(H.MIN_RESID_VALID_FRACTION * 40))
    assert g["resid_valid_draws"] + g["resid_draws_too_short"] + g["resid_draws_non_stationary"] == 40
    assert g["pvalue"] != naive                          # a Monte-Carlo p-value is not the table one


def test_the_calibration_is_reproducible_and_seed_dependent():
    ev = H.simulate_hawkes(0.5, 0.6, 1.5, 400.0, seed=5)
    f = H.fit(ev, 400.0)
    a = H.calibrate_residual_ks(ev, 400.0, f, n_mc=20, seed=77)
    b = H.calibrate_residual_ks(ev, 400.0, f, n_mc=20, seed=77)
    c = H.calibrate_residual_ks(ev, 400.0, f, n_mc=20, seed=78)
    assert a["pvalue"] == b["pvalue"]
    assert a["resid_seed"] == 77
    assert a["pvalue"] != c["pvalue"], "the draws must actually be driven by the seed"


def test_too_few_usable_draws_withholds_the_pvalue():
    """A calibration cannot silently report a p-value from a handful of draws."""
    ev = H.simulate_hawkes(0.5, 0.6, 1.5, 400.0, seed=5)
    f = H.fit(ev, 400.0)
    g = H.calibrate_residual_ks(ev, 400.0, f, n_mc=4, seed=3)
    assert g["kind"] == "WITHHELD_INSUFFICIENT_DRAWS"
    assert g["pvalue"] is None
    assert g["ks_statistic"] == pytest.approx(H.residual_ks(ev, 400.0, f["mu"], f["alpha"], f["beta"]))
    assert "would not describe" in g["why"]


def test_the_engine_reports_the_calibration_it_ran(tmp_path):
    home = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(home, "hawkes", panel_spec={"kind": "none"},
                            params={"source": "simulated", "mu": 0.5, "alpha": 0.6, "beta": 1.5,
                                    "n_sessions": 400, "n_starts": 2, "resid_n_mc": 20}, seed=21)
    assert rec.status == "SUCCEEDED", rec.error
    s = rec.summary
    assert s["ks_pvalue_kind"] == "parametric_bootstrap_calibrated"
    assert 0.0 < s["ks_pvalue"] <= 1.0
    assert s["resid_n_mc"] == 20 and s["resid_valid_draws"] >= 10
    assert rec.artifacts["fit"]["kind"] == "json"
    gof = json.loads(home.artifact(rec.experiment_id, "fit")[0])["residual_gof"]
    assert gof["resid_seed"] == 21 and gof["resid_n_starts"] == 2
    assert gof["resid_n_mc"] == 20 == s["resid_n_mc"]


def test_the_residual_gof_limitation_is_carried_on_every_record(tmp_path):
    home = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(home, "hawkes", panel_spec={"kind": "none"},
                            params={"source": "simulated", "n_sessions": 400, "n_starts": 2}, seed=4)
    assert rec.status == "SUCCEEDED", rec.error
    assert any("ks_pvalue" in x for x in rec.limitations), rec.limitations


# ======================================================================================= T-003 regressions
# F-1 input order, F-2 small resid_n_mc, F-4 plug-in disclosure. Wording is checked only through a few stable words.
def _t003_valid_stream():
    ev = H.simulate_hawkes(0.5, 0.6, 1.5, 150.0, seed=3)
    assert ev.size >= 60 and np.all(np.diff(ev) > 0)
    return ev


_T003_FITTED = {"mu": 0.5, "alpha": 0.6, "beta": 1.5}
_T003_CALLS = {
    "fit": lambda ev, T: H.fit(ev, T, n_starts=1),
    "compensator": lambda ev, T: H.compensator(ev, T, 0.5, 0.6, 1.5),
    "transformed_residuals": lambda ev, T: H.transformed_residuals(ev, T, 0.5, 0.6, 1.5),
    "residual_ks": lambda ev, T: H.residual_ks(ev, T, 0.5, 0.6, 1.5),
    "calibrate_residual_ks": lambda ev, T: H.calibrate_residual_ks(ev, T, _T003_FITTED, n_mc=10, seed=1, n_starts=1),
}


@pytest.mark.parametrize("name", list(_T003_CALLS))
@pytest.mark.parametrize("how", ["shuffled", "reversed"])
def test_t003_an_unsorted_stream_is_refused_not_sorted(name, how):
    ev = _t003_valid_stream()
    ev = ev[::-1].copy() if how == "reversed" else np.random.default_rng(1).permutation(ev)
    assert not np.all(np.diff(ev) > 0)
    with pytest.raises(MethodRefused, match="increasing order"):
        _T003_CALLS[name](ev, 150.0)


def test_t003_the_sorted_stream_still_gives_a_calibrated_p_value():
    """The T-002 reproduction: the shuffled copy used to come back 'calibrated'; the sorted one still does."""
    ev = _t003_valid_stream()
    f = H.fit(ev, 150.0, n_starts=2)
    g = H.calibrate_residual_ks(ev, 150.0, f, n_mc=20, seed=1, n_starts=2)
    assert g["kind"] == "parametric_bootstrap_calibrated" and 0.0 < g["pvalue"] <= 1.0
    with pytest.raises(MethodRefused, match="increasing order"):
        H.calibrate_residual_ks(np.random.default_rng(5).permutation(ev), 150.0, f, n_mc=10, seed=1, n_starts=2)


@pytest.mark.parametrize("name", ["residual_ks", "calibrate_residual_ks", "compensator", "transformed_residuals"])
@pytest.mark.parametrize("bad,regex", [("duplicate", "duplicate"), ("negative", "before the window origin"),
                                       ("nan", "non-finite"), ("inf", "non-finite"), ("at_horizon", "inside the window")])
def test_t003_duplicate_negative_non_finite_and_late_streams_are_refused(name, bad, regex):
    ev = _t003_valid_stream()
    if bad == "duplicate":
        ev = np.insert(ev, 5, ev[5])
    elif bad == "negative":
        ev = np.concatenate(([-0.5], ev))
    elif bad == "nan":
        ev[7] = np.nan
    elif bad == "inf":
        ev[-1] = np.inf
    else:
        ev = np.concatenate((ev, [150.0]))
    with pytest.raises(MethodRefused, match=regex):
        _T003_CALLS[name](ev, 150.0)


def test_t003_an_empty_stream_still_has_empty_residuals():
    assert H.compensator(np.empty(0), 10.0, 0.5, 0.6, 1.5).size == 0
    assert H.transformed_residuals(np.empty(0), 10.0, 0.5, 0.6, 1.5).size == 0


def _t003_params(**over):
    p = {"source": "simulated", "mu": 0.5, "alpha": 0.5, "beta": 1.0, "n_sessions": 150, "n_starts": 2,
         "resid_n_mc": 0}
    p.update(over)
    return p


@pytest.mark.parametrize("n_mc", [1, 5, 9])
def test_t003_run_refuses_a_resid_n_mc_between_1_and_9_before_any_work(tmp_path, monkeypatch, n_mc):
    def boom(*a, **k):
        raise AssertionError("work started before the resid_n_mc refusal")
    monkeypatch.setattr(H, "fit", boom)
    monkeypatch.setattr(H, "simulate_hawkes", boom)
    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "hawkes", panel_spec={"kind": "none"},
                            params=_t003_params(resid_n_mc=n_mc), seed=11)
    assert rec.status == "REFUSED", (rec.status, rec.error)
    assert "resid_n_mc" in rec.error and "10" in rec.error


@pytest.mark.parametrize("n_mc", [0, 10])
def test_t003_run_still_accepts_resid_n_mc_0_and_10(tmp_path, n_mc):
    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "hawkes", panel_spec={"kind": "none"},
                            params=_t003_params(resid_n_mc=n_mc), seed=11)
    assert rec.status == "SUCCEEDED", rec.error
    assert rec.summary["resid_n_mc"] == n_mc


def _t003_scripted(monkeypatch, outcomes, n_mc):
    """calibrate_residual_ks with H.simulate_hawkes / H.fit scripted per draw: 'valid' or 'refused'."""
    obs = np.sort(np.random.default_rng(777).uniform(0.0, 100.0, 40))
    calls = []

    def fake_sim(mu, alpha, beta, horizon, *, seed):
        calls.append(1)
        return np.linspace(0.5, 95.0, 40)

    def fake_fit(events, horizon, *, n_starts=4):
        if outcomes[len(calls) - 1] == "refused":
            raise MethodRefused("scripted: not stationary")
        return {"mu": 0.4, "alpha": 0.3, "beta": 1.1}

    monkeypatch.setattr(H, "simulate_hawkes", fake_sim)
    monkeypatch.setattr(H, "fit", fake_fit)
    return H.calibrate_residual_ks(obs, 100.0, {"mu": 0.4, "alpha": 0.3, "beta": 1.1}, n_mc=n_mc, seed=5, n_starts=2)


@pytest.mark.parametrize("n_mc,n_valid,condition", [
    (5, 5, "min_draws_requested"), (20, 9, "min_valid_draws"), (40, 15, "valid_fraction")])
def test_t003_the_withholding_reason_names_the_binding_condition(monkeypatch, n_mc, n_valid, condition):
    out = _t003_scripted(monkeypatch, ["valid"] * n_valid + ["refused"] * (n_mc - n_valid), n_mc)
    assert out["kind"] == "WITHHELD_INSUFFICIENT_DRAWS" and out["pvalue"] is None
    assert out["resid_valid_draws"] == n_valid
    assert out["resid_withheld_condition"] == condition
    assert "would not describe" in out["why"]
    if condition == "min_draws_requested":
        assert "only 5 of 5" not in out["why"], "all draws were usable: the reason must not claim otherwise"


def test_t003_the_reported_path_carries_a_plug_in_disclosure(monkeypatch):
    out = _t003_scripted(monkeypatch, ["valid"] * 20, 20)
    assert out["kind"] == "parametric_bootstrap_calibrated" and out["pvalue"] is not None
    assert out["resid_withheld_condition"] is None
    why = out["why"].lower()
    assert why.strip() and "fitted" in why and "plug-in" in why and "resid_valid_draws" in why
    assert "exact" not in why.replace("not exact", "")


def test_t003_the_disclosure_is_persisted_and_the_limitation_is_listed(tmp_path):
    home = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(home, "hawkes", panel_spec={"kind": "none"},
                            params={"source": "simulated", "mu": 0.5, "alpha": 0.6, "beta": 1.5,
                                    "n_sessions": 400, "n_starts": 2, "resid_n_mc": 20}, seed=21)
    assert rec.status == "SUCCEEDED", rec.error
    assert rec.summary["ks_pvalue_kind"] == "parametric_bootstrap_calibrated"
    back = QuantHome(tmp_path / "q").get(rec.experiment_id)
    note = back.summary["ks_pvalue_note"]
    assert note.strip() and "fitted" in note.lower() and "plug-in" in note.lower()
    gof = json.loads(QuantHome(tmp_path / "q").artifact(rec.experiment_id, "fit")[0])["residual_gof"]
    assert gof["why"] == note
    assert any("plug-in" in x.lower() for x in back.limitations), back.limitations


# --------------------------------------------------------------- T-003 review corrections
def test_t003_the_disclosure_bounds_the_claim_and_does_not_assert_validity(tmp_path):
    note = H.PLUG_IN_NOTE
    assert "not exact" in note and "not proved" in note
    assert "valid in large samples" not in note
    assert "resid_draws_non_stationary" in note
    rec, _ = run_experiment(QuantHome(tmp_path / "q"), "hawkes", panel_spec={"kind": "none"}, params=_t003_params(),
                            seed=11)
    lim = " ".join(rec.limitations)
    assert "not exact" in lim and "not proved" in lim and "valid in large samples" not in lim


def test_t003_loglik_refuses_an_unordered_stream_and_intensity_does_not_depend_on_order():
    ev = _t003_valid_stream()
    good = H.loglik(ev, 150.0, 0.5, 0.6, 1.5)
    assert math.isfinite(good) and good < 0
    with pytest.raises(MethodRefused, match="increasing order"):
        H.loglik(ev[::-1].copy(), 150.0, 0.5, 0.6, 1.5)
    shuffled = np.random.default_rng(2).permutation(ev)
    t = np.linspace(0.0, 150.0, 37)
    np.testing.assert_allclose(H.intensity(t, shuffled, 0.5, 0.6, 1.5), H.intensity(t, ev, 0.5, 0.6, 1.5), rtol=1e-12)


def test_t003_a_non_1d_stream_and_a_bad_horizon_are_refused():
    ev = _t003_valid_stream()
    with pytest.raises(MethodRefused, match="1-D"):
        H.residual_ks(ev.reshape(-1, 1), 150.0, 0.5, 0.6, 1.5)
    for bad in (float("nan"), float("inf"), 0.0, -5.0):
        for stream in (ev, np.empty(0)):
            with pytest.raises(MethodRefused, match="horizon"):
                H.compensator(stream, bad, 0.5, 0.6, 1.5)


def test_t003_calibrate_refuses_an_observed_stream_too_short_to_have_been_fitted():
    ev = np.arange(1.0, H.MIN_EVENTS)             # MIN_EVENTS - 1 valid events
    for stream in (ev, np.empty(0)):
        with pytest.raises(MethodRefused, match="fewer than"):
            H.calibrate_residual_ks(stream, 100.0, _T003_FITTED, n_mc=10, seed=1, n_starts=1)


def test_t003_the_reason_states_the_requirement_that_actually_binds(monkeypatch):
    out = _t003_scripted(monkeypatch, ["valid"] * 9 + ["refused"] * 31, 40)
    assert out["resid_withheld_condition"] == "min_valid_draws"
    assert "20" in out["why"]


def test_t003_the_descriptive_payload_carries_a_null_withheld_condition(tmp_path):
    home = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(home, "hawkes", panel_spec={"kind": "none"}, params=_t003_params(), seed=11)
    assert rec.status == "SUCCEEDED", rec.error
    gof = json.loads(QuantHome(tmp_path / "q").artifact(rec.experiment_id, "fit")[0])["residual_gof"]
    assert gof["kind"] == "DESCRIPTIVE_ONLY" and "resid_withheld_condition" in gof
    assert gof["resid_withheld_condition"] is None
