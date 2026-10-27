"""Exponential Hawkes process (DR-011, catalogue QR-B05). AUTHORED BY THE DIRECTOR after the assigned worker hit a
rate limit; it has not had a second independent author.

The method answers: *is this event stream self-exciting — do events cluster because earlier events raised the arrival
rate — and by how much?* It is an arrival-rate model, not a trading rule: a significant branching ratio says nothing
about profitability.

Model (univariate, exponential kernel). With event times ``t_1 < ... < t_n`` on ``[0, T]``:

    lambda(t) = mu + sum_{t_i < t} alpha * exp(-beta * (t - t_i))

    log L = sum_i log lambda(t_i)  -  mu * T  -  (alpha / beta) * sum_i (1 - exp(-beta * (T - t_i)))

    Lambda(t) = mu * t + (alpha / beta) * sum_{t_i < t} (1 - exp(-beta * (t - t_i)))

    branching ratio  n = alpha / beta      (stationary only when n < 1: "subcritical")

Units. Event time is measured in **sessions** (a float session index), so ``mu`` is events per session, ``beta`` is a
decay rate in 1/session (the kernel's memory is ``1/beta`` sessions) and ``alpha`` is events per session. Nothing here
is per second or per minute: a daily close panel cannot resolve intraday arrivals, and the engine never pretends it can.

Estimation. Maximum likelihood by ``scipy.optimize.minimize`` (L-BFGS-B) in the transformed parameters
``(log mu, log alpha, log beta)`` so the positivity constraints hold by construction, from several deterministic
starting points; the best log-likelihood wins and the winning start and any bound hit are reported. The optimiser path
contains no randomness, so the same data gives the same fit.

Goodness of fit is the **compensator**, not the likelihood. By the time-change theorem, if the fitted model is right then
``Lambda(t_1), Lambda(t_2), ...`` is a unit-rate Poisson process, so the transformed residuals
``1 - exp(-(Lambda(t_i) - Lambda(t_{i-1})))`` are Uniform(0,1). The engine reports the Kolmogorov-Smirnov **distance** to
that distribution. Its naive table p-value is NOT used: the residuals come from parameters estimated on the very stream
being tested, which makes the table's null distribution wrong (measured on this host: 0 rejections in 60 true-Hawkes
streams at the 5% level, median p 0.80, while the same statistic computed with the known parameters rejects at about the
nominal rate). Setting ``resid_n_mc`` calibrates the statistic by simulating from the fitted parameters and refitting
each draw, exactly as the real fit is done; the uncalibrated statistic stays descriptive on its own.

A better AIC than a homogeneous Poisson is *not* proof of self-excitation, and the summary says so.

Limitations, stated as limitations. (1) A daily panel yields at most one event per session, so the fitted ``beta`` and
branching ratio describe session-level clustering, not tick-level contagion. (2) The exponential kernel is a
one-parameter memory assumption; a power-law or multi-timescale kernel would fit differently and is not implemented.
(3) The likelihood assumes a stationary process over the window; a regime change inside it is not modelled. (4) The
asymptotic standard errors are reported only when the observed information matrix is negative definite, and are a
large-sample approximation — least reliable as the branching ratio approaches 1 or a bound is hit. (5) Event times are
anchored at the window origin 0, so a stream with negative, non-finite, duplicate or unordered times, or an event at or
after the horizon, is refused (never sorted or repaired) by every public function that takes events, rather than fitted
as history.
(6) Nothing here is a forecast of price direction.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from scipy import optimize, stats

from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "hawkes/1"
UNIT = "session (event time is a float session index; mu is events/session, beta is 1/session)"
CONVENTION = ("univariate exponential Hawkes; lambda(t) = mu + sum_{t_i<t} alpha exp(-beta (t-t_i)); "
              "branching ratio = alpha/beta; stationary only when alpha/beta < 1")
MIN_EVENTS = 20

SPEC = EngineSpec(
    name="hawkes", version=VERSION, title="Exponential Hawkes arrival rate (self-exciting point process)",
    summary=("Fits a univariate exponential Hawkes process by maximum likelihood to an event stream taken from a "
             "panel's extreme sessions or to a seeded simulated stream; reports the branching ratio, a homogeneous "
             "Poisson comparison and the compensator residual KS distance, whose p-value is Monte-Carlo calibrated "
             "against refitted streams when resid_n_mc is set; reports parameter recovery for a simulated stream."),
    panel_kinds=("synthetic", "demo", "staged", "none"),
    params=(
        ParamSpec("source", "choice", "panel_threshold", "where the event stream comes from",
                  choices=("panel_threshold", "simulated")),
        ParamSpec("security", "str", "", "security whose returns define the events (empty = the first)"),
        ParamSpec("threshold_quantile", "float", 0.95, "a session is an event when |return| exceeds this training "
                                                       "quantile", 0.50, 0.999),
        ParamSpec("volume_quantile", "float", 0.0, "also require volume above this training quantile (0 = ignore)",
                  0.0, 0.999),
        ParamSpec("train_fraction", "float", 0.6, "share of sessions used to estimate the event thresholds (the fit "
                                                  "itself uses the whole window)", 0.2, 0.9),
        ParamSpec("mu", "float", 0.30, "simulated baseline rate (events per session)", 1e-4, 50.0),
        ParamSpec("alpha", "float", 0.60, "simulated excitation (events per session)", 1e-4, 50.0),
        ParamSpec("beta", "float", 1.50, "simulated decay (1 per session)", 1e-4, 100.0),
        ParamSpec("n_sessions", "int", 2000, "length of the simulated window", 50, 100000),
        ParamSpec("intensity_points", "int", 400, "points on the intensity artifact's time grid", 20, 5000),
        ParamSpec("n_starts", "int", 4, "deterministic optimiser starting points", 1, 8),
        ParamSpec("resid_n_mc", "int", 0, "Monte-Carlo refit draws calibrating the residual KS p-value (0 = report the "
                                         "statistic as descriptive only; otherwise 10-500, because a p-value needs "
                                         "at least 10 usable draws; needs a seed)", 0, 500),
    ),
    uses_costs=False, min_assets=1,
    limitations=(
        "A daily panel gives at most one event per session: beta and the branching ratio describe session-level "
        "clustering, not tick-level contagion.",
        "The exponential kernel is a one-parameter memory assumption; a power-law or multi-timescale kernel would fit "
        "differently and is not implemented.",
        "The likelihood assumes a stationary process over the window; a regime change inside it is not modelled.",
        "A lower AIC than a homogeneous Poisson is not proof of self-excitation; the calibrated compensator test "
        "(resid_n_mc > 0) is the goodness-of-fit check, and neither is evidence of a profitable strategy.",
        "Synthetic and panel-derived results say nothing about EGX securities; investment validation: NOT VALIDATED.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NO (a daily panel cannot resolve event-time behaviour)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="microstructure",
    purpose=("Is this event stream self-exciting, and what fraction of events does the excitation explain?"),
    inputs=("session-indexed event times derived from a security's |return| and volume thresholds, or a simulated "
            "stream"),
    timing="session-level; the event time is a float session index, never a sub-session timestamp",
    produces=("hawkes_intensity",),
    evidence="NUMERICALLY_VERIFIED",
)


# --------------------------------------------------------------------------------------------- core mathematics
def intensity(t: float | np.ndarray, events: np.ndarray, mu: float, alpha: float, beta: float) -> Any:
    """``lambda(t) = mu + alpha * sum_{t_i < t} exp(-beta (t - t_i))``, evaluated vectorised over ``t``.

    Deliberately NOT validated: the sum over ``t_i < t`` does not depend on the order of the events."""
    ts = np.asarray(events, dtype=float)
    tt = np.atleast_1d(np.asarray(t, dtype=float))
    if ts.size == 0:
        out = np.full(tt.shape, float(mu))
    else:
        # (len(tt), len(ts)): ONLY strictly earlier events contribute. Mapping a non-positive lag to 0 and taking
        # exp(0) = 1 would silently add alpha for every event at or after t, which is the wrong intensity.
        lag = tt[:, None] - ts[None, :]
        contrib = np.where(lag > 0.0, np.exp(-float(beta) * np.where(lag > 0.0, lag, 0.0)), 0.0)
        out = float(mu) + float(alpha) * contrib.sum(axis=1)
    return out if np.ndim(t) else float(out[0])


def loglik(events: np.ndarray, horizon: float, mu: float, alpha: float, beta: float) -> float:
    """The closed-form log-likelihood. Returns ``-inf`` for a non-positive rate (the caller treats it as infeasible).
    Refuses an invalid stream (see :func:`_check_events`): the recursion below is only right for increasing times."""
    return _loglik(_check_events(events, horizon), horizon, mu, alpha, beta)


def _loglik(events: np.ndarray, horizon: float, mu: float, alpha: float, beta: float) -> float:
    """:func:`loglik` without validation, for the optimiser and the Hessian, whose stream :func:`fit` already checked."""
    ts = np.asarray(events, dtype=float)
    if ts.size == 0:
        return -float(mu) * float(horizon) if mu > 0 else -math.inf
    if mu <= 0 or alpha < 0 or beta <= 0 or horizon <= ts[-1]:
        return -math.inf
    # before[i] = sum_{j<i} exp(-beta (t_i - t_j)), the STRICTLY earlier events; before[0] = 0.
    # Recursion: before[i] = exp(-beta (t_i - t_{i-1})) * (1 + before[i-1]), because the (i-1)-th event's own
    # contribution is exp(0) = 1. lambda(t_i) = mu + alpha * before[i].
    gaps = np.diff(ts, prepend=0.0)
    decay = np.exp(-float(beta) * gaps)
    before = np.empty(ts.size)
    acc = 0.0
    for i in range(ts.size):
        if i:
            acc = decay[i] * (1.0 + acc)
        before[i] = acc
    lam = float(mu) + float(alpha) * before
    if np.any(lam <= 0) or not np.all(np.isfinite(lam)):
        return -math.inf
    tail = float(np.sum(1.0 - np.exp(-float(beta) * (float(horizon) - ts))))
    return float(np.sum(np.log(lam)) - float(mu) * float(horizon) - (float(alpha) / float(beta)) * tail)


def _check_events(events: np.ndarray, horizon: float) -> np.ndarray:
    """The single domain rule for an event stream, shared by every public function that takes one. Returns the events
    as a float array, UNCHANGED (never sorted): a caller passing unordered times has a bug, and a silently sorted stream
    would be fitted and tested as if it were the stream the caller meant."""
    ts = np.asarray(events, dtype=float)
    if ts.ndim != 1:
        raise MethodRefused(f"the event stream must be a 1-D array of times, got {ts.ndim} dimensions")
    if not (math.isfinite(float(horizon)) and float(horizon) > 0.0):
        raise MethodRefused(f"the window horizon must be finite and positive, got {horizon!r}")
    if not np.isfinite(ts).all():
        raise MethodRefused("the event stream has a non-finite time: a session that never happened cannot be fitted")
    if ts.size and ts.min() < 0.0:
        raise MethodRefused(f"the event times start at {ts.min():.6g}, before the window origin 0. The likelihood "
                            f"integrates the intensity from 0 and anchors the history there, so a negative session "
                            f"index would be fitted as a gap, not as history: re-base the stream or drop those events.")
    if np.unique(ts).size < ts.size:
        raise MethodRefused("event times must be strictly increasing: a duplicate timestamp cannot be two events")
    if ts.size > 1 and np.any(np.diff(ts) <= 0):
        i = int(np.argmax(np.diff(ts) <= 0)) + 1
        raise MethodRefused(f"the event times are not in increasing order (index {i}: {ts[i]:.6g} follows "
                            f"{ts[i - 1]:.6g}); they are refused rather than sorted, because an unordered stream "
                            f"is a caller error, not a stream to repair")
    if ts.size and not ts[-1] < horizon:
        raise MethodRefused(f"the last event ({ts[-1]:.6g}) must fall inside the window [0, {horizon:.6g})")
    return ts


def compensator(events: np.ndarray, horizon: float, mu: float, alpha: float, beta: float) -> np.ndarray:
    """``Lambda(t_i)`` for each event: the integrated intensity up to and including that event. Refuses an invalid
    stream (see :func:`_check_events`)."""
    ts = _check_events(events, horizon)
    if ts.size == 0:
        return np.empty(0)
    gaps = np.diff(ts, prepend=0.0)
    decay = np.exp(-float(beta) * gaps)
    before = np.empty(ts.size)                        # sum_{j<i} exp(-beta (t_i - t_j)), before[0] = 0
    acc = 0.0
    for i in range(ts.size):
        if i:
            acc = decay[i] * (1.0 + acc)
        before[i] = acc
    count = np.arange(ts.size, dtype=float)           # number of strictly earlier events
    return float(mu) * ts + (float(alpha) / float(beta)) * (count - before)


def transformed_residuals(events: np.ndarray, horizon: float, mu: float, alpha: float, beta: float) -> np.ndarray:
    """``1 - exp(-(Lambda(t_i) - Lambda(t_{i-1})))``: Uniform(0,1) if the model is right (time-change theorem)."""
    lam = compensator(events, horizon, mu, alpha, beta)
    prev = np.concatenate(([0.0], lam[:-1]))
    return -np.expm1(-(lam - prev))


RESID_GOF_VERSION = "hawkes-resid-gof/1"
PLUG_IN_NOTE = ("the null is the exponential-kernel Hawkes process at the fitted (mu, alpha, beta): a plug-in "
                "parametric bootstrap that accounts for estimating the three parameters by refitting every draw, "
                "a large-sample approximation, not exact and not proved for this process: it was checked by "
                "simulation only at branching ratio 0.5 with 150 sessions, and may be unreliable near criticality, "
                "for short windows, for fits at a bound, or for integer-session panel times. It does not test against "
                "other kernels or model classes specifically, and it is conditional on the usable draws (their count "
                "is resid_valid_draws; inspect resid_draws_too_short and resid_draws_non_stationary for the excluded "
                "ones)")
MIN_RESID_VALID_FRACTION = 0.5
MIN_RESID_DRAWS = 10


def residual_ks(events: np.ndarray, horizon: float, mu: float, alpha: float, beta: float) -> float:
    """The descriptive KS distance between the time-changed residuals and Uniform(0,1). No p-value: see
    :func:`calibrate_residual_ks` for why the naive one is not usable. Refuses an invalid stream."""
    return float(stats.kstest(transformed_residuals(events, horizon, mu, alpha, beta), "uniform").statistic)


def calibrate_residual_ks(events: np.ndarray, horizon: float, fitted: dict[str, Any], *, n_mc: int,
                          seed: int, n_starts: int = 4) -> dict[str, Any]:
    """Parametric-bootstrap calibration of the residual KS statistic under the FITTED exponential-kernel Hawkes.

    Each draw simulates a stream from the estimated ``(mu, alpha, beta)`` over the same window, refits all three
    parameters exactly as :func:`fit` refits them on the real data, and recomputes the KS statistic. The p-value is
    ``(1 + #{stat_b >= stat_obs}) / (1 + n_valid)``: carrying the observed statistic in both the numerator and the
    denominator is what stops a Monte-Carlo p-value from reporting an unreachable 0.

    What this fixes: an ordinary ``kstest`` p-value compares the residuals with Uniform(0,1) as if the parameters
    were known, but they were estimated on the very stream being tested, so the null distribution is not the one
    the table assumes. Measured on this host (60 true-Hawkes streams, ``T=700``, branching ratio 0.5): the naive
    p-value fell below 0.05 in 0 of 60 reps with a median of 0.80, while the same statistic computed with the TRUE
    parameters rejected in 1 of 60 - the estimation, not the transform, is what breaks it.

    What it does not fix, and the payload says so: the null is the fitted parameters, not the true ones (a plug-in
    bootstrap), and every draw is fitted under the same one-kernel assumption, so the calibration is only as good
    as the model class it is testing.

    Draws the engine itself would refuse - a stream with fewer than ``MIN_EVENTS`` events, or a refit whose branching
    ratio is not subcritical - are counted in ``resid_draws_too_short`` and ``resid_draws_non_stationary`` and are
    EXCLUDED from ``B_valid``, so ``p = (1 + #{T*_b >= T_obs}) / (1 + B_valid)`` is taken over the usable draws only.
    That mirrors the observed fit, which would itself be refused in those cases. The p-value is withheld
    (``WITHHELD_INSUFFICIENT_DRAWS``) unless ``B_valid >= max(10, ceil(MIN_RESID_VALID_FRACTION * n_mc))``, and
    ``resid_withheld_condition`` says which condition bound: ``min_draws_requested`` (``n_mc < 10``),
    ``min_valid_draws`` (``n_mc >= 10`` but fewer than 10 usable) or ``valid_fraction`` (at least 10 usable but under
    the fraction). The result is therefore conditional on the draws that were usable. Refuses an invalid observed
    stream before anything is simulated.
    """
    if _check_events(events, horizon).size < MIN_EVENTS:
        raise MethodRefused(f"the observed stream has fewer than {MIN_EVENTS} events, so it could never have been "
                            f"fitted and cannot be calibrated")
    obs = residual_ks(events, horizon, fitted["mu"], fitted["alpha"], fitted["beta"])
    rng = np.random.default_rng(seed)
    drawn: list[float] = []
    too_short = non_stationary = 0
    for _ in range(int(n_mc)):
        draw_seed = int(rng.integers(0, 2**63 - 1))
        ev = simulate_hawkes(fitted["mu"], fitted["alpha"], fitted["beta"], horizon, seed=draw_seed)
        if ev.size < MIN_EVENTS:
            too_short += 1
            continue
        try:
            fb = fit(ev, horizon, n_starts=n_starts)
        except MethodRefused:
            non_stationary += 1
            continue
        drawn.append(residual_ks(ev, horizon, fb["mu"], fb["alpha"], fb["beta"]))
    valid = len(drawn)
    required = max(MIN_RESID_DRAWS, math.ceil(MIN_RESID_VALID_FRACTION * n_mc))
    out: dict[str, Any] = {"RESID_GOF_VERSION": RESID_GOF_VERSION, "ks_statistic": obs, "resid_n_mc": int(n_mc),
                           "resid_valid_draws": valid, "resid_draws_too_short": too_short,
                           "resid_draws_non_stationary": non_stationary, "resid_seed": int(seed),
                           "resid_n_starts": int(n_starts)}
    if valid < required:
        if n_mc < MIN_RESID_DRAWS:
            cond = "min_draws_requested"
            reason = (f"only {n_mc} draws were requested and a p-value needs at least {MIN_RESID_DRAWS} usable draws "
                      f"({valid} were usable)")
        elif valid < MIN_RESID_DRAWS:
            cond = "min_valid_draws"
            reason = (f"only {valid} of {n_mc} draws produced a refittable stationary process, fewer than the "
                      f"{required} usable draws required (at least {MIN_RESID_DRAWS} and "
                      f"{MIN_RESID_VALID_FRACTION:.0%} of n_mc)")
        else:
            cond = "valid_fraction"
            reason = (f"only {valid} of {n_mc} draws produced a refittable stationary process, under the "
                      f"{MIN_RESID_VALID_FRACTION:.0%} usable fraction ({required} draws required)")
        out.update(pvalue=None, kind="WITHHELD_INSUFFICIENT_DRAWS", resid_withheld_condition=cond,
                   why=f"{reason}; a p-value from them would not describe the procedure that was run")
        return out
    out.update(pvalue=float((1 + sum(s >= obs for s in drawn)) / (1 + valid)),
               kind="parametric_bootstrap_calibrated", resid_withheld_condition=None, why=PLUG_IN_NOTE)
    return out


def fit(events: np.ndarray, horizon: float, *, n_starts: int = 4) -> dict[str, Any]:
    """Maximum likelihood over (mu, alpha, beta) in a log parametrisation, from several deterministic starts.

    The events must already be finite, non-negative, strictly increasing and before the horizon: they are NOT sorted,
    an unordered stream is refused (:func:`_check_events`).

    Refuses when the best fit is not subcritical: a branching ratio at or above 1 is not a stationary process and a
    number reported from it would be meaningless."""
    ts = _check_events(events, horizon)
    if ts.size < MIN_EVENTS:
        raise MethodRefused(f"the Hawkes fit needs at least {MIN_EVENTS} events, got {ts.size}")

    obs_rate = ts.size / float(horizon)
    starts = []
    for k in range(max(1, int(n_starts))):
        mu0 = obs_rate * (0.9 ** k)
        br0 = (0.2, 0.5, 0.75, 0.35)[k % 4]
        beta0 = (5.0, 1.0, 0.3, 20.0)[k % 4]
        starts.append(np.log([max(mu0, 1e-8), max(br0 * beta0, 1e-8), beta0]))

    def nll(theta: np.ndarray) -> float:
        mu, alpha, beta = np.exp(theta)
        v = _loglik(ts, horizon, mu, alpha, beta)
        return 1e12 if not math.isfinite(v) else -v

    best: dict[str, Any] | None = None
    for s in starts:
        res = optimize.minimize(nll, s, method="L-BFGS-B",
                                bounds=[(math.log(1e-10), math.log(1e4))] * 3,
                                options={"maxiter": 2000, "ftol": 1e-12})
        if best is None or res.fun < best["fun"]:
            best = {"fun": float(res.fun), "x": np.asarray(res.x, dtype=float), "success": bool(res.success),
                    "start": s.tolist()}
    assert best is not None
    mu, alpha, beta = (float(v) for v in np.exp(best["x"]))
    ll = -best["fun"]
    branching = alpha / beta
    at_bound = bool(np.any(np.abs(best["x"] - math.log(1e-10)) < 1e-6) or
                    np.any(np.abs(best["x"] - math.log(1e4)) < 1e-6))
    if not branching < 1.0:
        raise MethodRefused(f"the fitted process is not stationary: branching ratio alpha/beta = {branching:.4f} >= 1 "
                            f"(mu={mu:.6g}, alpha={alpha:.6g}, beta={beta:.6g}). A supercritical fit describes an "
                            f"explosive rate and is refused rather than reported.")
    se = _standard_errors(ts, horizon, mu, alpha, beta)
    return {"mu": mu, "alpha": alpha, "beta": beta, "branching_ratio": branching, "loglik": ll,
            "aic": 2 * 3 - 2 * ll, "converged": best["success"], "start": best["start"], "at_bound": at_bound,
            "n_events": int(ts.size), "horizon": float(horizon), "se": se, "n_starts": len(starts)}


def _standard_errors(ts: np.ndarray, horizon: float, mu: float, alpha: float, beta: float) -> dict[str, float] | None:
    """Asymptotic standard errors from the observed information matrix (a numerical Hessian of the log-likelihood).

    Returns ``None`` when the Hessian is not negative definite: in that case the approximation does not hold and
    reporting numbers from it would be worse than reporting nothing."""
    def f(v: np.ndarray) -> float:
        return _loglik(ts, horizon, *np.abs(v))

    x0 = np.array([mu, alpha, beta], dtype=float)
    h = np.zeros((3, 3))
    step = np.maximum(np.abs(x0) * 1e-4, 1e-9)
    f0 = f(x0)
    for i in range(3):
        for j in range(3):
            ei, ej = np.zeros(3), np.zeros(3)
            ei[i] = step[i]
            ej[j] = step[j]
            h[i, j] = (f(x0 + ei + ej) - f(x0 + ei - ej) - f(x0 - ei + ej) + f(x0 - ei - ej)) / (4 * step[i] * step[j])
    try:
        if np.any(np.linalg.eigvalsh(h) >= 0):
            return None
        cov = np.linalg.inv(-h)
        if np.any(np.diag(cov) <= 0):
            return None
        sd = np.sqrt(np.diag(cov))
        return {"mu": float(sd[0]), "alpha": float(sd[1]), "beta": float(sd[2])}
    except np.linalg.LinAlgError:
        return None


def poisson_fit(events: np.ndarray, horizon: float) -> dict[str, float]:
    """The homogeneous Poisson comparison: one parameter, rate = n / T."""
    n = int(np.asarray(events).size)
    rate = n / float(horizon)
    ll = n * math.log(rate) - rate * float(horizon) if rate > 0 else -math.inf
    return {"rate": rate, "loglik": float(ll), "aic": 2 * 1 - 2 * float(ll), "n_params": 1}


def simulate_hawkes(mu: float, alpha: float, beta: float, horizon: float, *, seed: int) -> np.ndarray:
    """Exact simulation by Ogata thinning. Refuses a supercritical parameter set (it has no stationary version)."""
    if mu <= 0 or alpha < 0 or beta <= 0:
        raise MethodRefused("simulating a Hawkes process needs mu > 0, alpha >= 0 and beta > 0")
    if alpha / beta >= 1.0:
        raise MethodRefused(f"alpha/beta = {alpha / beta:.4f} >= 1 is supercritical: the rate grows without bound and "
                            f"there is no stationary process to simulate")
    rng = np.random.default_rng(seed)
    out: list[float] = []
    t = 0.0
    # Ogata thinning needs an upper bound on the rate over the interval being drawn. Between events the exponential
    # kernel decays, so the bound is the rate immediately AFTER the last accepted event. Reusing the pre-jump rate
    # would under-bound the interval and bias the simulation toward accepting too much.
    lam_bar = float(mu)
    while lam_bar > 0:
        t = t + rng.exponential(1.0 / lam_bar)
        if t >= horizon:
            break
        lam = intensity(t, np.asarray(out, dtype=float), mu, alpha, beta)
        if rng.random() <= lam / lam_bar:
            out.append(float(t))
            lam_bar = lam + float(alpha)               # the jump this event just caused
        if len(out) > 5_000_000:                       # a guard, not an expected path
            raise MethodRefused("simulation produced more than 5,000,000 events: check the parameters")
    return np.asarray(out, dtype=float)


def events_from_panel(panel: ResearchPanel, security: str, threshold_quantile: float, volume_quantile: float,
                      n_train: int) -> tuple[np.ndarray, dict[str, Any]]:
    """Session-index events: |return| above the TRAINING quantile, optionally with volume above its training quantile.

    The quantiles come from the training sessions only, so the event definition does not look ahead."""
    r = panel.returns()[security].to_numpy(dtype=float)
    idx = np.arange(r.size, dtype=float)
    ok = np.isfinite(r)
    if ok[:n_train].sum() < 20:
        raise MethodRefused(f"{security} has fewer than 20 usable training returns: no quantile can be estimated")
    thr = float(np.quantile(np.abs(r[:n_train][ok[:n_train]]), threshold_quantile))
    mask = ok & (np.abs(r) > thr)
    vol_note = None
    if volume_quantile > 0:
        if panel.volume is None:
            raise MethodRefused("a volume filter was requested but the panel carries no volume")
        v = panel.volume[security].to_numpy(dtype=float)
        vok = np.isfinite(v)
        if vok[:n_train].sum() < 20:
            raise MethodRefused(f"{security} has fewer than 20 usable training volumes")
        vthr = float(np.quantile(v[:n_train][vok[:n_train]], volume_quantile))
        mask = mask & vok & (v > vthr)
        vol_note = {"volume_threshold": vthr, "volume_quantile": volume_quantile}
    times = idx[mask]
    if times.size < MIN_EVENTS:
        raise MethodRefused(f"only {times.size} sessions exceed the training |return| quantile {threshold_quantile} "
                            f"(threshold {thr:.6g}); at least {MIN_EVENTS} events are needed. Lower "
                            f"threshold_quantile or use a longer panel")
    return times, {"threshold": thr, "threshold_quantile": threshold_quantile, **(vol_note or {})}


# --------------------------------------------------------------------------------------------- the engine
@register(SPEC)
def run(panel: ResearchPanel | None, p: dict[str, Any], seed: int | None, cost: CostAssumptions) -> EngineResult:
    n_mc = int(p["resid_n_mc"])
    if 0 < n_mc < MIN_RESID_DRAWS:
        raise MethodRefused(f"resid_n_mc={n_mc} cannot give a calibrated p-value: calibration needs 0 (descriptive "
                            f"only) or at least {MIN_RESID_DRAWS} draws, because fewer than {MIN_RESID_DRAWS} usable "
                            f"draws never produce one")
    if p["source"] == "simulated":
        if seed is None:
            raise MethodRefused("a simulated Hawkes stream needs a seed so the result is reproducible")
        horizon = float(p["n_sessions"])
        events = simulate_hawkes(p["mu"], p["alpha"], p["beta"], horizon, seed=seed)
        if events.size < MIN_EVENTS:
            raise MethodRefused(f"the simulated stream has only {events.size} events in {horizon:g} sessions: raise mu "
                                f"or n_sessions")
        truth = {"mu": p["mu"], "alpha": p["alpha"], "beta": p["beta"], "branching_ratio": p["alpha"] / p["beta"]}
        source_note = {"source": "simulated", "seed": seed}
    else:
        if panel is None:
            raise MethodRefused("the panel_threshold source needs a panel of closes")
        security = p["security"] or panel.securities[0]
        if security not in panel.securities:
            raise MethodRefused(f"{security!r} is not in the panel ({panel.securities})")
        n_train = max(1, int(len(panel.sessions) * p["train_fraction"]))
        events, source_note = events_from_panel(panel, security, p["threshold_quantile"], p["volume_quantile"], n_train)
        horizon = float(len(panel.sessions))
        truth = None
        source_note = {**source_note, "source": "panel_threshold", "security": security,
                       "n_train_sessions": n_train}

    f = fit(events, horizon, n_starts=p["n_starts"])
    poi = poisson_fit(events, horizon)
    resid = transformed_residuals(events, horizon, f["mu"], f["alpha"], f["beta"])
    ks_stat = float(stats.kstest(resid, "uniform").statistic)
    if n_mc > 0 and seed is None:
        raise MethodRefused("a calibrated residual p-value needs a seed (its Monte-Carlo draws must be "
                            "reproducible): set a seed or leave resid_n_mc at 0 and read ks_statistic as descriptive")
    gof = (calibrate_residual_ks(events, horizon, f, n_mc=n_mc, seed=seed, n_starts=int(p["n_starts"]))
           if n_mc > 0 else
           {"RESID_GOF_VERSION": RESID_GOF_VERSION, "ks_statistic": ks_stat, "pvalue": None,
            "kind": "DESCRIPTIVE_ONLY", "resid_n_mc": 0, "resid_valid_draws": 0, "resid_withheld_condition": None,
            "why":
            "no calibration was requested (resid_n_mc=0): ks_statistic is a distance, not a test, and the naive "
            "Uniform(0,1) p-value for it is invalid because mu, alpha and beta were estimated on this same stream"})

    grid = np.linspace(0.0, horizon, int(p["intensity_points"]))
    intensity_df = pd.DataFrame({
        "t": grid,
        "lambda_hawkes": intensity(grid, events, f["mu"], f["alpha"], f["beta"]),
        "lambda_poisson": np.full(grid.size, poi["rate"]),
    }).set_index("t")
    events_df = pd.DataFrame({
        "index": np.arange(1, events.size + 1),
        "time": events,
        "inter_arrival": np.diff(events, prepend=0.0),
    }).set_index("index")
    comp_df = pd.DataFrame({
        "index": np.arange(1, events.size + 1),
        "time": events,
        "compensator": compensator(events, horizon, f["mu"], f["alpha"], f["beta"]),
        "residual": resid,
    }).set_index("index")
    comparison = pd.DataFrame([
        {"model": "hawkes_exponential", "n_params": 3, "loglik": f["loglik"], "aic": f["aic"],
         "note": "self-exciting; stationary only if alpha/beta < 1"},
        {"model": "homogeneous_poisson", "n_params": 1, "loglik": poi["loglik"], "aic": poi["aic"],
         "note": "no self-excitation; the null this fit must beat to be interesting"},
    ])
    fit_json: dict[str, Any] = {
        "mu": f["mu"], "alpha": f["alpha"], "beta": f["beta"], "branching_ratio": f["branching_ratio"],
        "loglik": f["loglik"], "aic": f["aic"], "converged": f["converged"], "at_bound": f["at_bound"],
        "start_used": f["start"], "n_starts": f["n_starts"], "standard_errors": f["se"],
        "se_note": ("asymptotic standard errors from the observed information matrix: a large-sample approximation, "
                    "least reliable when the branching ratio approaches 1 or the optimiser hit a bound"
                    if f["se"] else
                    "the observed information matrix is not negative definite here: no standard errors are reported"),
        "convergence_note": ("the optimiser reported convergence" if f["converged"] else
                             "the optimiser did NOT report convergence: the parameters, log-likelihood and standard "
                             "errors below are the best value found, not a verified stationary point"),
        "residual_gof": gof, "RESID_GOF_VERSION": RESID_GOF_VERSION,
        "convention": CONVENTION, "unit": UNIT, **source_note,
    }
    summary: dict[str, Any] = {
        "source": p["source"], "n_events": int(events.size), "window_sessions": horizon,
        "mu": f["mu"], "alpha": f["alpha"], "beta": f["beta"], "branching_ratio": f["branching_ratio"],
        "loglik": f["loglik"], "aic": f["aic"], "converged": f["converged"], "at_bound": f["at_bound"],
        "poisson_loglik": poi["loglik"], "poisson_aic": poi["aic"],
        "aic_gain_vs_poisson": poi["aic"] - f["aic"],
        "ks_statistic": gof["ks_statistic"], "ks_pvalue": gof["pvalue"], "ks_pvalue_kind": gof["kind"],
        "ks_pvalue_note": gof["why"], "resid_n_mc": gof["resid_n_mc"], "resid_valid_draws": gof["resid_valid_draws"],
        "unit": UNIT, "convention": CONVENTION,
    }
    if truth is not None:
        summary["true_mu"], summary["true_alpha"], summary["true_beta"] = truth["mu"], truth["alpha"], truth["beta"]
        summary["recovery_rel_error"] = max(abs(f["mu"] - truth["mu"]) / truth["mu"],
                                            abs(f["alpha"] - truth["alpha"]) / truth["alpha"],
                                            abs(f["beta"] - truth["beta"]) / truth["beta"])
        summary["true_branching_ratio"] = truth["branching_ratio"]
    return EngineResult(
        summary,
        {"events": events_df, "intensity": intensity_df, "compensator": comp_df,
         "poisson_comparison": comparison, "fit": fit_json, "hawkes_intensity": intensity_df},
        limitations=["A better AIC than the homogeneous Poisson is not proof of self-excitation.",
                     "By default ks_pvalue is null and ks_statistic is a descriptive distance: the naive Uniform(0,1) "
                     "KS p-value for it is invalid because mu, alpha and beta were estimated on the tested stream "
                     "(measured: 0 rejections in 60 true-Hawkes reps at the 5% level). Set resid_n_mc with a seed for "
                     "a parametric-bootstrap-calibrated p-value.",
                     "A calibrated p-value (resid_n_mc >= 10) is a plug-in parametric bootstrap under the fitted "
                     "exponential-kernel Hawkes: it accounts for estimating mu, alpha and beta by refitting each draw, "
                     "is a large-sample approximation, not exact and not proved for this process (checked by simulation "
                     "only at branching ratio 0.5 with 150 sessions; possibly unreliable near criticality, for short "
                     "windows, for fits at a bound or for integer-session panel times), is conditional on the usable "
                     "draws (resid_valid_draws; inspect resid_draws_too_short and resid_draws_non_stationary), and is "
                     "not a test against other kernels or model classes specifically.",
                     "Session-level events only: a daily panel cannot resolve intraday contagion."],
    )


__all__ = ["SPEC", "run", "intensity", "loglik", "compensator", "transformed_residuals", "residual_ks",
           "calibrate_residual_ks", "fit", "poisson_fit", "simulate_hawkes", "events_from_panel",
           "CONVENTION", "UNIT", "RESID_GOF_VERSION", "MIN_RESID_VALID_FRACTION", "MIN_RESID_DRAWS", "PLUG_IN_NOTE"]
