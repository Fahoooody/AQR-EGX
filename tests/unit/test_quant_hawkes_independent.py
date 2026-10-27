"""T-002 independent verification of the Hawkes residual-calibration repair (hawkes/1, RESID_GOF_VERSION
"hawkes-resid-gof/1"). Written from the method, not from tests/unit/test_quant_hawkes.py.

Everything is imported as ``from egxlab.quant import hawkes as H`` and attributes are read INSIDE tests, so that
against an older module each test fails on its own assertion or AttributeError and not as one collection error.

References (none taken from hawkes.py): R1 hand closed form + scipy.integrate.quad of the piecewise intensity; R2 the
order-statistic KS formula; R3 a test-local CLUSTER simulator (Hawkes & Oakes 1974: Poisson immigrants on [0, T), each
event has Poisson(alpha/beta) children at Exp(beta) delays), a different algorithm from the engine's Ogata thinning;
R4 hand-computed bootstrap bookkeeping with monkeypatched simulate/fit.

Layout: SECTION A deterministic implementation checks (R1, R2, C1-C4, S3 exact-retry); SECTION B statistical
evidence (S0, S1, S2, S3 Monte-Carlo agreement), marked ``slow``.

Statistical design (all seeds fixed here):
  true process  mu=0.5, alpha=0.5, beta=1.0 (branching 0.5), window T=150 (about 150 events per stream)
  stream i uses numpy default_rng([SEED_STREAMS, i]); fits use n_starts=NS=2 everywhere (observed fit AND refits)
  S0 / S1: R_NAIVE = 500 streams.  S2: first R_CAL = 240 of the same streams, B = 19 bootstrap draws each,
  calibrate seed = SEED_CAL + i.  S3: B = 100, seeds 20261027 and 20261028 on one stream.
  every statistical assertion is at level 0.001 (two-sided where it is two-sided).
  Minimum detectable miscalibration at R_CAL=240 (99.9% binomial interval): P(p<=0.1) must lie in
  0.1 +- 3.29*sqrt(0.09/240) = [0.0364, 0.1636]; P(p<=0.5) in 0.5 +- 3.29*sqrt(0.25/240) = [0.340, 0.660].
  S1 compares with the binomial lower 0.001 quantile of Bin(500, 0.10).
A withheld or failed replicate in S2 is counted and reported in the assertion message, never silently dropped.
"""
from __future__ import annotations

import functools
import json
import math

import numpy as np
import pytest
from scipy import integrate, stats

from egxlab.quant import hawkes as H
from egxlab.quant.experiments import QuantHome
from egxlab.quant.workbench import MethodRefused, run_experiment

MU, ALPHA, BETA, T_WIN = 0.5, 0.5, 1.0, 150.0
NS = 2
SEED_STREAMS, SEED_CAL = 20261027, 777_000
R_NAIVE, R_CAL, B_CAL = 500, 240, 19
LEVEL = 0.001


# =============================================================================================== references
def ref_cluster_sim(mu, alpha, beta, T, rng):
    """R3: immigrants Poisson(mu) on [0, T); each event spawns Poisson(alpha/beta) children at Exp(beta) delays;
    iterate until no new events; drop times >= T; sort. Exact for the empty-history convention."""
    queue = list(rng.uniform(0.0, T, rng.poisson(mu * T)))
    out = []
    while queue:
        t = queue.pop()
        out.append(t)
        for d in rng.exponential(1.0 / beta, rng.poisson(alpha / beta)):
            if t + d < T:
                queue.append(t + d)
    return np.sort(np.asarray(out, dtype=float))


def ref_compensator(t, mu, alpha, beta):
    """Lambda(t_i) = mu t_i + (alpha/beta) sum_{j<i} (1 - exp(-beta (t_i - t_j)))."""
    t = np.asarray(t, dtype=float)
    d = t[:, None] - t[None, :]
    return mu * t + (alpha / beta) * np.where(d > 0, 1.0 - np.exp(-beta * np.where(d > 0, d, 0.0)), 0.0).sum(axis=1)


def ref_residuals(t, mu, alpha, beta):
    lam = ref_compensator(t, mu, alpha, beta)
    return 1.0 - np.exp(-np.diff(lam, prepend=0.0))


def ref_ks_distance(u):
    """R2: D = max_i max(i/n - u_(i), u_(i) - (i-1)/n)."""
    s = np.sort(np.asarray(u, dtype=float))
    n = s.size
    i = np.arange(1, n + 1)
    return float(max(np.max(i / n - s), np.max(s - (i - 1) / n)))


def ref_quad_compensator(ev, mu, alpha, beta):
    """R1b: integrate the piecewise intensity numerically, segment by segment (breakpoints at the events)."""
    edges = [0.0] + [float(e) for e in ev]
    acc, out = 0.0, []
    for a, b in zip(edges[:-1], edges[1:]):
        past = [e for e in ev if e <= a]
        val, _ = integrate.quad(lambda s: mu + alpha * sum(math.exp(-beta * (s - e)) for e in past), a, b,
                                epsabs=1e-13, epsrel=1e-13)
        acc += val
        out.append(acc)
    return np.asarray(out)


# ============================================================================================ SECTION A
def test_r1_compensator_hand_closed_form_and_quad():
    """t=[1,2,4], mu=.5, alpha=.8, beta=2, T=5.
    Lambda(1) = .5*1 = 0.5                                   (no earlier event)
    Lambda(2) = .5*2 + (.8/2)(1-e^-2)                       = 1 + .4(1-e^-2)
    Lambda(4) = .5*4 + .4[(1-e^-6) + (1-e^-4)]              = 2 + .4(2 - e^-6 - e^-4)
    u_i = 1 - exp(-(Lambda_i - Lambda_{i-1})), Lambda_0 = 0."""
    t = np.array([1.0, 2.0, 4.0])
    mu, a, b, T = 0.5, 0.8, 2.0, 5.0
    e2, e4, e6 = math.exp(-2), math.exp(-4), math.exp(-6)
    hand = np.array([0.5, 1.0 + 0.4 * (1 - e2), 2.0 + 0.4 * (2 - e6 - e4)])
    quad = ref_quad_compensator(t, mu, a, b)
    np.testing.assert_allclose(quad, hand, rtol=1e-9)
    np.testing.assert_allclose(H.compensator(t, T, mu, a, b), hand, rtol=1e-9)
    u_hand = 1.0 - np.exp(-np.array([hand[0], hand[1] - hand[0], hand[2] - hand[1]]))
    np.testing.assert_allclose(H.transformed_residuals(t, T, mu, a, b), u_hand, rtol=1e-9)


def test_r1_compensator_random_stream_against_quad():
    rng = np.random.default_rng(31)
    t = np.sort(rng.uniform(0, 20, 12))
    mu, a, b = 0.7, 0.4, 1.3
    quad = ref_quad_compensator(t, mu, a, b)
    np.testing.assert_allclose(H.compensator(t, 20.0, mu, a, b), quad, rtol=1e-9)
    np.testing.assert_allclose(ref_compensator(t, mu, a, b), quad, rtol=1e-9)        # the reference agrees with itself
    u = 1.0 - np.exp(-np.diff(quad, prepend=0.0))
    np.testing.assert_allclose(H.transformed_residuals(t, 20.0, mu, a, b), u, rtol=1e-9)


def test_r2_ks_distance_order_statistic_formula():
    rng = np.random.default_rng(32)
    t = ref_cluster_sim(0.4, 0.3, 1.2, 100.0, rng)
    assert t.size > 20
    d_ref = ref_ks_distance(ref_residuals(t, 0.45, 0.25, 1.1))
    assert 0 < d_ref < 1
    assert H.residual_ks(t, 100.0, 0.45, 0.25, 1.1) == pytest.approx(d_ref, rel=1e-9)
    # the order-statistic formula itself agrees with scipy on a hand case: u = (.1,.4,.9), n=3
    assert ref_ks_distance([0.1, 0.4, 0.9]) == pytest.approx(max(1 / 3 - 0.1, 0.4 - 1 / 3, 2 / 3 - 0.4, 0.9 - 2 / 3,
                                                                 1 - 0.9, 0.9 - 2 / 3))


def _sim_params(**over):
    p = {"source": "simulated", "mu": MU, "alpha": ALPHA, "beta": BETA, "n_sessions": 150, "n_starts": NS,
         "resid_n_mc": 0}
    p.update(over)
    return p


def test_c1_default_is_descriptive_and_reloads_identically(tmp_path):
    qh = QuantHome(tmp_path / "q")
    rec, created = run_experiment(qh, "hawkes", panel_spec={"kind": "none"}, params=_sim_params(), seed=11)
    assert rec.status == "SUCCEEDED", rec.error
    s = rec.summary
    assert s["ks_pvalue"] is None
    assert s["ks_pvalue_kind"] == "DESCRIPTIVE_ONLY"
    assert s["ks_pvalue_note"].strip() and "estimat" in s["ks_pvalue_note"].lower()
    assert math.isfinite(s["ks_statistic"]) and 0 < s["ks_statistic"] < 1
    assert s["resid_n_mc"] == 0
    # the statistic is the order-statistic distance of residuals recomputed from the saved events and fitted params
    ev = qh.table(rec.experiment_id, "events")["time"].to_numpy()
    d_ref = ref_ks_distance(ref_residuals(ev, s["mu"], s["alpha"], s["beta"]))
    assert s["ks_statistic"] == pytest.approx(d_ref, rel=1e-9)
    comp = qh.table(rec.experiment_id, "compensator")
    np.testing.assert_allclose(comp["compensator"].to_numpy(), ref_compensator(ev, s["mu"], s["alpha"], s["beta"]),
                               rtol=1e-9)
    # reload from a fresh handle: persisted summary and the "fit" artifact residual_gof agree
    back = QuantHome(tmp_path / "q").get(rec.experiment_id)
    assert back is not None and back.status == "SUCCEEDED"
    assert back.summary["ks_pvalue"] is None and back.summary["ks_pvalue_kind"] == "DESCRIPTIVE_ONLY"
    assert back.summary["ks_pvalue_note"] == s["ks_pvalue_note"]
    data, _meta = QuantHome(tmp_path / "q").artifact(rec.experiment_id, "fit")
    gof = json.loads(data)["residual_gof"]
    assert gof["pvalue"] is None and gof["kind"] == back.summary["ks_pvalue_kind"]
    assert gof["why"] == back.summary["ks_pvalue_note"]
    assert gof["ks_statistic"] == pytest.approx(back.summary["ks_statistic"], rel=1e-12)
    assert gof["RESID_GOF_VERSION"] == "hawkes-resid-gof/1"


# ------------------------------------------------------------------ C2 / R4: p-value bookkeeping, injected outcomes
BK_T = 100.0


def _bk_pool(n=45):
    rng = np.random.default_rng(4242)
    pool = []
    for _ in range(n):
        ev = np.sort(rng.uniform(0.0, BK_T, int(rng.integers(25, 60))))
        pool.append((ev, (float(rng.uniform(0.2, 0.8)), float(rng.uniform(0.1, 0.7)), float(rng.uniform(0.5, 2.0)))))
    return pool


def _bk_observed():
    rng = np.random.default_rng(777)
    return np.sort(rng.uniform(0.0, BK_T, 40)), {"mu": 0.40, "alpha": 0.30, "beta": 1.10}


def _scripted(monkeypatch, outcomes, *, n_mc, obs_fit=None, n_starts=3, seed=5):
    """Run H.calibrate_residual_ks with H.simulate_hawkes / H.fit replaced by scripted outcomes per draw index:
    'valid' (pool stream + pool params), 'tie' (the observed stream and params: identical statistic),
    'short' (5 events), 'refused' (stream long enough, fit raises MethodRefused)."""
    pool = _bk_pool()
    obs_ev, default_fit = _bk_observed()
    fitted = dict(obs_fit or default_fit)
    sims, fits, last = [], [], {}

    def fake_sim(mu, alpha, beta, horizon, *, seed):
        k = len(sims)
        sims.append({"mu": mu, "alpha": alpha, "beta": beta, "horizon": horizon, "seed": seed})
        last["k"] = k
        if outcomes[k] == "short":
            arr = np.linspace(0.5, 9.5, 5)
        elif outcomes[k] == "tie":
            arr = obs_ev.copy()
        else:
            arr = pool[k][0].copy()
        sims[-1]["events"] = arr.copy()
        return arr

    def fake_fit(events, horizon, *, n_starts=4):
        k = last["k"]
        fits.append({"k": k, "events": np.asarray(events).copy(), "horizon": horizon, "n_starts": n_starts})
        if outcomes[k] == "refused":
            raise MethodRefused("scripted: not stationary")
        if outcomes[k] == "tie":
            return dict(fitted)
        mu, a, b = pool[k][1]
        return {"mu": mu, "alpha": a, "beta": b}

    monkeypatch.setattr(H, "simulate_hawkes", fake_sim)
    monkeypatch.setattr(H, "fit", fake_fit)
    out = H.calibrate_residual_ks(obs_ev, BK_T, fitted, n_mc=n_mc, seed=seed, n_starts=n_starts)
    stats_ref = {}
    for k, o in enumerate(outcomes):
        if o == "valid":
            stats_ref[k] = ref_ks_distance(ref_residuals(pool[k][0], *pool[k][1]))
    obs_ref = ref_ks_distance(ref_residuals(obs_ev, fitted["mu"], fitted["alpha"], fitted["beta"]))
    return out, sims, fits, fitted, obs_ref, stats_ref, pool


MIXED = ["valid", "short", "valid", "refused", "tie", "valid", "valid", "short", "valid", "valid", "refused",
         "valid", "valid", "valid"]


def test_c2_bookkeeping_pvalue_counters_and_call_contract(monkeypatch):
    out, sims, fits, fitted, obs_ref, stats_ref, pool = _scripted(monkeypatch, MIXED, n_mc=len(MIXED))
    n_short, n_refused = MIXED.count("short"), MIXED.count("refused")
    n_valid = MIXED.count("valid") + MIXED.count("tie")
    assert (out["resid_draws_too_short"], out["resid_draws_non_stationary"], out["resid_valid_draws"]) == \
        (n_short, n_refused, n_valid)
    assert out["resid_n_mc"] == len(MIXED) and out["resid_n_starts"] == 3 and out["resid_seed"] == 5
    assert out["ks_statistic"] == pytest.approx(obs_ref, rel=1e-9)
    # every draw was simulated from the FITTED parameters over the SAME horizon, with its own distinct seed
    assert len(sims) == len(MIXED)
    for c in sims:
        assert (c["mu"], c["alpha"], c["beta"], c["horizon"]) == (fitted["mu"], fitted["alpha"], fitted["beta"], BK_T)
    assert len({c["seed"] for c in sims}) == len(sims)
    # refit with the same horizon and n_starts; never for a too-short stream
    assert len(fits) == len(MIXED) - n_short
    assert all(f["horizon"] == BK_T and f["n_starts"] == 3 for f in fits)
    assert {f["k"] for f in fits} == {k for k, o in enumerate(MIXED) if o != "short"}
    # each refit received exactly the stream returned by the matching simulate call, in order, and (except the scripted
    # 'tie' draw, which IS the observed stream by construction) never the observed stream
    obs_stream = _bk_observed()[0]
    assert [f["k"] for f in fits] == sorted(f["k"] for f in fits)
    for f in fits:
        np.testing.assert_array_equal(f["events"], sims[f["k"]]["events"])
        if MIXED[f["k"]] != "tie":
            assert f["events"].shape != obs_stream.shape or not np.array_equal(f["events"], obs_stream)
    # p = (1 + #{T* >= T_obs}) / (1 + B_valid): ties count, computed by hand from the reference statistics
    for s in stats_ref.values():
        assert abs(s - obs_ref) > 1e-6, "scripted draws must not sit within rounding of the observed statistic"
    n_ge = sum(s >= obs_ref for s in stats_ref.values()) + MIXED.count("tie")
    assert 1 < n_ge < n_valid, "the script must exercise both sides of the observed statistic"
    assert out["kind"] == "parametric_bootstrap_calibrated" and out["why"].strip() and "fitted" in out["why"]
    assert out["pvalue"] == pytest.approx((1 + n_ge) / (1 + n_valid), rel=1e-12)


def test_c2_pvalue_extremes_and_ties(monkeypatch):
    # all draws tie with the observed statistic: every one counts as >=, so p = 1
    out = _scripted(monkeypatch, ["tie"] * 12, n_mc=12)[0]
    assert out["resid_valid_draws"] == 12 and out["pvalue"] == pytest.approx(1.0)
    # observed statistic far above every draw: p = 1/(1+B_valid), never 0
    bad_fit = {"mu": 5.0, "alpha": 0.01, "beta": 0.1}
    out, _s, _f, _fit, obs_ref, stats_ref, _p = _scripted(monkeypatch, ["valid"] * 12, n_mc=12, obs_fit=bad_fit)
    assert all(s < obs_ref for s in stats_ref.values())
    assert out["pvalue"] == pytest.approx(1 / 13, rel=1e-12)


@pytest.mark.parametrize("n_mc,n_valid,reported", [
    (20, 9, False), (20, 10, True), (40, 19, False), (40, 20, True),
    (10, 9, False), (10, 10, True), (21, 10, False), (21, 11, True)])
def test_c2_withholding_threshold_edges(monkeypatch, n_mc, n_valid, reported):
    """required = max(10, ceil(n_mc/2)): 20->10, 40->20, 10->10, 21->11."""
    rest = n_mc - n_valid
    outcomes = ["valid"] * n_valid + ["short"] * (rest // 2) + ["refused"] * (rest - rest // 2)
    out = _scripted(monkeypatch, outcomes, n_mc=n_mc)[0]
    assert out["resid_valid_draws"] == n_valid
    assert out["resid_draws_too_short"] + out["resid_draws_non_stationary"] == rest
    if reported:
        assert out["kind"] == "parametric_bootstrap_calibrated" and out["pvalue"] is not None
    else:
        assert out["kind"] == "WITHHELD_INSUFFICIENT_DRAWS" and out["pvalue"] is None and out["why"].strip()


@pytest.mark.parametrize("n_mc", range(1, 10))
def test_c2_small_n_mc_is_always_withheld_even_if_all_draws_valid(monkeypatch, n_mc):
    """Observed behaviour: the floor of 10 valid draws means n_mc in 1..9 can never yield a p-value. The 'why' text
    for this case is recorded in VERIFIER_NOTES (it says 'only n of n draws ...' which is inaccurate when all drew)."""
    out = _scripted(monkeypatch, ["valid"] * n_mc, n_mc=n_mc)[0]
    assert out["resid_valid_draws"] == n_mc
    assert out["pvalue"] is None and out["kind"] == "WITHHELD_INSUFFICIENT_DRAWS" and out["why"].strip()


def test_c3_withheld_direct_all_draws_unusable(monkeypatch):
    out = _scripted(monkeypatch, ["short"] * 8 + ["refused"] * 12, n_mc=20)[0]
    assert out["pvalue"] is None and out["kind"] == "WITHHELD_INSUFFICIENT_DRAWS"
    assert out["why"].strip()
    assert out["resid_valid_draws"] == 0 and out["resid_draws_too_short"] == 8 and out["resid_draws_non_stationary"] == 12
    assert math.isfinite(out["ks_statistic"])           # the descriptive statistic is still reported


def test_c3_withheld_through_run_experiment(tmp_path, monkeypatch):
    """Injection: after the stream is simulated (first call, real simulator), every bootstrap draw is too short."""
    real_sim = H.simulate_hawkes
    n_calls = []

    def sim(mu, alpha, beta, horizon, *, seed):
        n_calls.append(1)
        return real_sim(mu, alpha, beta, horizon, seed=seed) if len(n_calls) == 1 else np.linspace(0.5, 9.5, 5)

    monkeypatch.setattr(H, "simulate_hawkes", sim)
    qh = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(qh, "hawkes", panel_spec={"kind": "none"}, params=_sim_params(resid_n_mc=20), seed=11)
    assert rec.status == "SUCCEEDED", rec.error
    s = rec.summary
    assert s["ks_pvalue"] is None and s["ks_pvalue_kind"] == "WITHHELD_INSUFFICIENT_DRAWS"
    assert s["ks_pvalue_note"].strip()
    assert s["resid_n_mc"] == 20 and s["resid_valid_draws"] == 0 and math.isfinite(s["ks_statistic"])
    back = QuantHome(tmp_path / "q").get(rec.experiment_id)
    assert back.summary["ks_pvalue"] is None and back.summary["ks_pvalue_kind"] == "WITHHELD_INSUFFICIENT_DRAWS"
    gof = json.loads(QuantHome(tmp_path / "q").artifact(rec.experiment_id, "fit")[0])["residual_gof"]
    assert gof["pvalue"] is None and gof["kind"] == "WITHHELD_INSUFFICIENT_DRAWS" and gof["why"].strip()


def test_c2_calibrated_through_run_experiment_and_exact_retry(tmp_path):
    p = _sim_params(resid_n_mc=12)
    rec, _ = run_experiment(QuantHome(tmp_path / "a"), "hawkes", panel_spec={"kind": "none"}, params=p, seed=11)
    assert rec.status == "SUCCEEDED", rec.error
    s = rec.summary
    assert s["resid_n_mc"] == 12 and 0 <= s["resid_valid_draws"] <= 12
    assert s["ks_pvalue_kind"] == "parametric_bootstrap_calibrated", s      # deterministic for the fixed seed
    v = s["resid_valid_draws"]
    assert v >= 10 and s["ks_pvalue_note"].strip() and "fitted" in s["ks_pvalue_note"]
    assert 1 / (v + 1) - 1e-12 <= s["ks_pvalue"] <= 1.0
    assert s["ks_pvalue"] * (v + 1) == pytest.approx(round(s["ks_pvalue"] * (v + 1)), abs=1e-9)   # on the lattice
    # the persisted "fit" artifact, read from a fresh handle, agrees with the summary
    gof = json.loads(QuantHome(tmp_path / "a").artifact(rec.experiment_id, "fit")[0])["residual_gof"]
    assert gof["pvalue"] == s["ks_pvalue"] and gof["kind"] == s["ks_pvalue_kind"]
    assert gof["resid_n_mc"] == s["resid_n_mc"] and gof["resid_valid_draws"] == s["resid_valid_draws"]
    assert gof["ks_statistic"] == pytest.approx(s["ks_statistic"], rel=1e-12)
    # same seed, independent home: identical summary (reproducibility through the workbench)
    rec2, _ = run_experiment(QuantHome(tmp_path / "b"), "hawkes", panel_spec={"kind": "none"}, params=p, seed=11)
    assert rec2.summary == rec.summary and rec2.experiment_id == rec.experiment_id
    # same home, same inputs: the stored record, not a recomputation
    rec3, created = run_experiment(QuantHome(tmp_path / "a"), "hawkes", panel_spec={"kind": "none"}, params=p, seed=11)
    assert created is False and rec3.summary == rec.summary


def test_run_wires_calibrate_with_the_fitted_stream_horizon_and_params(tmp_path, monkeypatch):
    """run -> calibrate_residual_ks wiring: same events as the fitted stream, horizon = n_sessions, n_mc, n_starts, seed."""
    seen = []
    real_cal, real_fit = H.calibrate_residual_ks, H.fit
    fit_args = []

    def spy_fit(events, horizon, *, n_starts=4):
        fit_args.append((np.asarray(events).copy(), horizon, n_starts))
        return real_fit(events, horizon, n_starts=n_starts)

    def spy_cal(events, horizon, fitted, *, n_mc, seed, n_starts=4):
        seen.append({"events": np.asarray(events).copy(), "horizon": horizon, "n_mc": n_mc, "seed": seed,
                     "n_starts": n_starts, "fitted": dict(fitted)})
        return real_cal(events, horizon, fitted, n_mc=n_mc, seed=seed, n_starts=n_starts)

    monkeypatch.setattr(H, "fit", spy_fit)
    monkeypatch.setattr(H, "calibrate_residual_ks", spy_cal)
    qh = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(qh, "hawkes", panel_spec={"kind": "none"},
                            params=_sim_params(resid_n_mc=11, n_starts=3, n_sessions=140), seed=23)
    assert rec.status == "SUCCEEDED", rec.error
    assert len(seen) == 1
    c = seen[0]
    saved = qh.table(rec.experiment_id, "events")["time"].to_numpy()
    np.testing.assert_allclose(c["events"], saved, rtol=1e-12)
    assert c["horizon"] == 140.0 and c["n_mc"] == 11 and c["n_starts"] == 3 and c["seed"] == 23
    np.testing.assert_array_equal(fit_args[0][0], c["events"])             # fitted on the same stream it calibrates
    assert fit_args[0][1:] == (140.0, 3)
    assert c["fitted"]["mu"] == rec.summary["mu"] and c["fitted"]["beta"] == rec.summary["beta"]


def test_c2_calibrate_same_seed_identical_dict_and_seed_changes_draws():
    rng = np.random.default_rng(55)
    ev = ref_cluster_sim(MU, ALPHA, BETA, T_WIN, rng)
    f = H.fit(ev, T_WIN, n_starts=NS)
    a = H.calibrate_residual_ks(ev, T_WIN, f, n_mc=12, seed=9, n_starts=NS)
    b = H.calibrate_residual_ks(ev, T_WIN, f, n_mc=12, seed=9, n_starts=NS)
    assert a == b
    assert a["resid_seed"] == 9 and a["resid_n_starts"] == NS


# ------------------------------------------------------------------------------------------------ C4 refusal
def _good_stream(n=30):
    return np.arange(1.0, n + 1.0)


@pytest.mark.parametrize("bad", [-0.5, float("nan"), float("inf"), float("-inf")])
def test_c4_fit_refuses_bad_event_times(bad):
    for position in ("first", "last"):                    # fit sorts, so position must not matter
        ev = _good_stream()
        if position == "first":
            ev = np.concatenate(([bad], ev))
        else:
            ev = np.concatenate((ev, [bad]))
        with pytest.raises(MethodRefused) as ei:
            H.fit(ev, 100.0, n_starts=1)
        assert str(ei.value).strip()


@pytest.mark.parametrize("bad", [-3.0, float("nan"), float("inf"), float("-inf")])
def test_c4_refusal_is_recorded_as_refused_not_failed(tmp_path, monkeypatch, bad):
    """INJECTION: no workbench input route supplies raw event times, so H.events_from_panel is patched to return a
    stream containing the bad time. The route from panel_threshold through run -> fit -> run_experiment is real."""
    stream = np.concatenate(([bad], np.arange(1.0, 40.0)))
    monkeypatch.setattr(H, "events_from_panel", lambda *a, **k: (stream, {"threshold": 0.0, "threshold_quantile": 0.9}))
    qh = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(qh, "hawkes", panel_spec={"kind": "synthetic", "seed": 3, "n_assets": 1, "n_sessions": 300},
                            params={"source": "panel_threshold"}, seed=1)
    assert rec.status == "REFUSED", (rec.status, rec.error)
    err = (rec.error or "").lower()
    assert ("finite" in err) if not math.isfinite(bad) else ("origin" in err or "negative" in err or "before" in err)
    assert QuantHome(tmp_path / "q").get(rec.experiment_id).status == "REFUSED"
    assert not rec.summary.get("ks_pvalue_kind")


# ============================================================================================ SECTION B
@functools.lru_cache(maxsize=None)
def _stream(i):
    return ref_cluster_sim(MU, ALPHA, BETA, T_WIN, np.random.default_rng([SEED_STREAMS, i]))


@functools.lru_cache(maxsize=None)
def _fit(i):
    try:
        return H.fit(_stream(i), T_WIN, n_starts=NS)
    except MethodRefused:
        return None


@functools.lru_cache(maxsize=None)
def s0_stats():
    p = np.array([stats.kstest(ref_residuals(_stream(i), MU, ALPHA, BETA), "uniform").pvalue for i in range(R_NAIVE)])
    return {"R": R_NAIVE, "mean_events": float(np.mean([_stream(i).size for i in range(R_NAIVE)])),
            "ks_of_pvalues": float(stats.kstest(p, "uniform").pvalue), "frac_le_0.05": float(np.mean(p <= 0.05)),
            "frac_le_0.10": float(np.mean(p <= 0.10)), "median_p": float(np.median(p))}


@functools.lru_cache(maxsize=None)
def s1_stats():
    ps, refused = [], 0
    for i in range(R_NAIVE):
        f = _fit(i)
        if f is None:
            refused += 1
            continue
        ps.append(stats.kstest(ref_residuals(_stream(i), f["mu"], f["alpha"], f["beta"]), "uniform").pvalue)
    ps = np.array(ps)
    n, c10 = ps.size, int(np.sum(ps <= 0.10))
    return {"R_used": n, "fit_refused": refused, "ks_of_pvalues": float(stats.kstest(ps, "uniform").pvalue),
            "count_le_0.10": c10, "expected_if_uniform": 0.1 * n, "binom_cdf_at_count": float(stats.binom.cdf(c10, n, 0.1)),
            "binom_lower_0.001_quantile": int(stats.binom.ppf(LEVEL, n, 0.1)), "frac_le_0.05": float(np.mean(ps <= 0.05)),
            "median_p": float(np.median(ps)), "mean_p": float(np.mean(ps))}


@functools.lru_cache(maxsize=None)
def s2_results():
    rows = []        # (valid_draws, p) for reported; None-p for withheld
    n_fit_refused = n_withheld = 0
    for i in range(R_CAL):
        f = _fit(i)
        if f is None:
            n_fit_refused += 1
            continue
        out = H.calibrate_residual_ks(_stream(i), T_WIN, f, n_mc=B_CAL, seed=SEED_CAL + i, n_starts=NS)
        if out["pvalue"] is None:
            n_withheld += 1
            continue
        rows.append((out["resid_valid_draws"], out["pvalue"]))
    return rows, n_fit_refused, n_withheld


def _cell_prob(v, lo, hi):
    """P(lo < p <= hi) when p is uniform on {1/(v+1), ..., 1}."""
    return (math.floor(hi * (v + 1) + 1e-9) - math.floor(lo * (v + 1) + 1e-9)) / (v + 1)


@functools.lru_cache(maxsize=None)
def s2_stats():
    rows, n_fit_refused, n_withheld = s2_results()
    p = np.array([r[1] for r in rows])
    v = [r[0] for r in rows]
    edges = np.linspace(0.0, 1.0, 11)
    obs = np.array([np.sum((p > lo + 1e-12) & (p <= hi + 1e-12)) for lo, hi in zip(edges[:-1], edges[1:])], float)
    exp = np.array([sum(_cell_prob(vi, lo, hi) for vi in v) for lo, hi in zip(edges[:-1], edges[1:])])
    chi2 = float(np.sum((obs - exp) ** 2 / exp))
    out = {"R_reported": len(rows), "fit_refused": n_fit_refused, "withheld": n_withheld,
           "draws_valid_min": min(v), "n_replicates_with_fewer_than_B_valid": int(sum(x < B_CAL for x in v)),
           "bin_counts": obs.tolist(), "chi2": chi2, "chi2_p": float(stats.chi2.sf(chi2, 9))}
    for x in (0.1, 0.5):
        q = [_cell_prob(vi, 0.0, x) for vi in v]
        m, var = sum(q), sum(qi * (1 - qi) for qi in q)
        c = int(np.sum(p <= x + 1e-12))
        out[f"P(p<={x})"] = {"count": c, "expected": m, "z": (c - m) / math.sqrt(var), "freq": c / len(v)}
    return out


@pytest.mark.slow
def test_s0_control_true_parameter_ks_pvalues_are_uniform():
    s = s0_stats()
    assert s["mean_events"] > 100
    assert s["ks_of_pvalues"] >= LEVEL, s


@pytest.mark.slow
def test_s1_naive_same_data_pvalue_is_not_uniform_the_original_defect():
    s = s1_stats()
    assert s["R_used"] >= 0.95 * R_NAIVE, s
    assert s["ks_of_pvalues"] < LEVEL, s
    assert s["binom_cdf_at_count"] < LEVEL, s               # too few rejections at 0.10: p-values are too large
    assert s["count_le_0.10"] < s["binom_lower_0.001_quantile"] and s["median_p"] > 0.5, s


@pytest.mark.slow
@pytest.mark.timeout(1500)
def test_s2_calibrated_pvalue_is_uniform_on_the_lattice():
    s = s2_stats()
    assert s["R_reported"] >= 0.9 * R_CAL, s                # withheld / refused replicates are findings, see message
    problems = []
    if s["chi2_p"] < LEVEL:
        problems.append(f"chi-square on 10 equiprobable bins rejects: {s}")
    for x in (0.1, 0.5):
        if abs(s[f"P(p<={x})"]["z"]) > stats.norm.isf(LEVEL / 2):
            problems.append(f"P(p<={x}) outside the 99.9% binomial interval: {s[f'P(p<={x})']}")
    assert not problems, "; ".join(problems) + f" | full: {s}"


@pytest.mark.slow
@pytest.mark.timeout(600)
def test_s3_two_seeds_agree_within_monte_carlo_error():
    B = 100
    ev = _stream(3)
    f = _fit(3)
    assert f is not None
    a = H.calibrate_residual_ks(ev, T_WIN, f, n_mc=B, seed=20261027, n_starts=NS)
    b = H.calibrate_residual_ks(ev, T_WIN, f, n_mc=B, seed=20261028, n_starts=NS)
    again = H.calibrate_residual_ks(ev, T_WIN, f, n_mc=B, seed=20261027, n_starts=NS)
    assert again == a                                      # same seed -> identical dict
    assert a["pvalue"] is not None and b["pvalue"] is not None
    pooled = (a["pvalue"] + b["pvalue"]) / 2
    tol = max(4 * math.sqrt(2 * pooled * (1 - pooled) / B), 1 / (B + 1))
    assert abs(a["pvalue"] - b["pvalue"]) <= tol, (a["pvalue"], b["pvalue"], tol)
    print(f"S3 p1={a['pvalue']} p2={b['pvalue']} pooled={pooled} tol={tol}")
    assert a["resid_seed"] != b["resid_seed"]
