"""Time-varying hedge ratio by maximum likelihood (DR-011, catalogue QR-B07). An estimation and diagnostic engine: it
answers "how has the hedge ratio between A and B moved, and how much do the data constrain it at each session?", not
"does this make money".

* **Model.** ``log A_t = alpha_t + beta_t * x_t + eps_t`` with ``eps_t ~ N(0, sigma_obs^2)``, and ``alpha_t``, ``beta_t``
  independent random walks with per-session variances ``sigma_alpha^2`` and ``beta_rw_var``. ``x_t = log B_t - c`` where
  ``c`` is the mean of ``log B`` over the TRAINING sessions only.

  Centring is a real choice and it is NOT free, and the earlier version of this docstring asserted the opposite. On a
  planted 0.5 -> 1.5 beta step at a realistic log-price level, the centred path tracks the level shift by wandering,
  with a median RMSE and range many times the uncentred path's, while the uncentred path does better only because its
  fitted ``sigma_alpha^2`` collapses to its lower bound and ``alpha`` freezes. The mechanism is the one the model
  forces, not a solver artefact: a step in ``beta`` moves the LEVEL of ``log A`` by ``delta_beta * log B``, of order
  the log-price level itself, and once ``x`` is centred near zero that level move no longer belongs to ``beta`` at
  all - it belongs to ``alpha``, whose variance is estimated on a training window in which beta is constant. So the
  centred filter pays for the level shift with a wildly wandering hedge ratio, and the uncentred one pays for it by
  freezing ``alpha``: with a frozen ``alpha``, ``beta`` must carry every level change on its own. Neither arm is
  right; centring is kept because it makes ``beta`` the slope over the traded range - which is what a hedge ratio is -
  and because the alternative silently deletes the level dynamics from the model. The consequence is stated where it
  can be read: ``beta_range`` is reported next to ``regressor_centre_log_b``, and a path whose range is a large
  multiple of the plausible elasticity range should be read as the level-shift problem, not as a moving hedge. The
  numeric figures printed here in an earlier version came from an unrecorded generator and are not reproducible as
  stated; they are removed rather than restated, and T-013's closest recorded procedure reproduced only the direction.
* **Estimation.** ``sigma_obs^2`` and ``sigma_alpha^2`` are maximum likelihood; ``beta_rw_var`` is NOT estimated - it is
  a stated parameter, because it is the single number that decides how fast the hedge ratio is allowed to move, and
  hiding it inside an optimiser would hide the assumption that drives the answer. It is reported in the summary and in
  the ``fit`` artifact. The likelihood is maximised with statsmodels' state-space machinery (``MLEModel``: the Kalman
  recursion is statsmodels', there is no second hand-written one) from three starting values of the signal-to-noise
  ratio, because the likelihood is flat in ``sigma_alpha^2`` when ``alpha`` is nearly constant. The best log-likelihood
  is kept and a boundary hit is recorded in the summary, never silently accepted.

  The parameters are kept in whatever dtype the caller hands in, and the bound clipping is done on the real part with
  the imaginary part carried through, because statsmodels differentiates this likelihood by the COMPLEX-STEP method by
  default. ``float(params[0])`` - the obvious way to clip - discards the imaginary part, which makes every
  complex-step derivative of this model exactly zero; and since a zero gradient is what an optimiser reads as
  stationary, the reported ``converged`` flag becomes a measurement of nothing. Two things had to change: the clips
  (``_clip_real``) and the ``state_cov`` assignment, which must write the whole matrix at once - statsmodels' slice
  setter re-casts the matrix to the dtype of the value being written, so assigning the real ``beta_rw_var`` into
  ``[1, 1]`` after a complex ``sigma_alpha^2`` into ``[0, 0]`` silently converted the matrix back to float64. After
  the repair ``score()`` reproduces the complex-step gradient, that gradient agrees with a central finite difference
  at a deliberately off-optimum point, and no ``ComplexWarning`` is raised anywhere in ``fit`` (T-013 R5 re-checked
  the agreement against its own Richardson difference). The fitted values do not move, because the optimiser's
  descent came from finite differences either way: this changes the evidence for convergence, not the answer. The
  exact magnitudes quoted in an earlier version were measured on an unrecorded fixture and are not reproducible as
  stated; they are removed rather than restated.
* **Filtered vs smoothed.** ``beta_filtered`` at session t uses closes up to and including t and is the only column a
  rule may act on. ``beta_smoothed`` uses the whole window and is retrospective; the two are separate columns and the
  summary never mixes them.
* **No look-ahead.** ``c``, ``sigma_obs^2``, ``sigma_alpha^2`` and the initial state come from the first
  ``train_fraction`` of the usable window. The filter then runs forward over the whole window, so a filtered state in
  the test window reads only training estimates plus observations up to that session. Inside the training window a
  filtered state does depend on hyper-parameters fitted on the whole training window; that in-sample property is
  stated here rather than removed. The prior mean is itself a training-window OLS fit, and the filter then re-reads
  that same training window, so a training-window filtered state is in-sample twice over - once for the prior and
  once for the hyper-parameters. No test-window row enters either estimate.
* **Units.** ``beta`` is the elasticity of A's price to B's price (dimensionless, log-log); ``alpha`` is in log-price
  units; ``sigma_obs^2``, ``sigma_alpha^2`` and ``beta_rw_var`` are per-session log-price^2; ``loglik`` is in nats;
  ``std_forecast_error`` is in standard deviations of the one-step forecast. Nothing here is a return, a P&L or an
  executable hedge.
* **Limitations, stated as limitations.** (1) ``beta_rw_var`` is a user choice, not an estimate: a larger value tracks
  faster and is noisier. (2) With a near-random-walk regressor ``alpha_t`` and ``beta_t`` are collinear, so a filtered
  hedge ratio can sit between two true regimes for many sessions; the planted-step control in
  ``tests/unit/test_quant_kalman.py`` measures that gap instead of hiding it. (3) A random-walk beta is a persistence
  assumption, not a model of why a hedge ratio changes (index rebalancing, a capital action, a regime break). (4) A
  constant ``sigma_obs^2`` ignores heteroskedastic closes, which biases the filter's own covariance. (5) The engine is
  deterministic and does not use the seed. (6) Sessions with a gap or a withheld return are excluded by taking the
  longest usable run; the state transition is per session, so sessions are never treated as adjacent across a gap.
"""
from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.mlemodel import MLEModel

from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "kalman-hedge/2"

# the two estimated parameters live in a well-conditioned parametrisation: log(sigma_obs) and log(sigma_alpha^2/sigma_obs^2)
PARAM_NAMES = ("log_sigma_obs", "log_q")
LOG_SIGMA_OBS_BOUNDS = (math.log(1e-8), math.log(10.0))
LOG_Q_BOUNDS = (math.log(1e-12), math.log(1e4))
Q_STARTS = (1e-12, 1e-6, 1e-2)     # sigma_alpha^2 / sigma_obs^2 starting values (the likelihood is flat in that ratio)
BOUND_FACTOR = 10.0                # "at the bound" = within a factor of 10 of it (log_q is on a log scale)

# What the filter's own uncertainty column is worth, measured rather than assumed. Pointwise: the true beta inside
# +/- 1.96 * beta_filtered_sd, the engine's own training-only centre, prior and maximum-likelihood variances.
FILTER_COVERAGE_SCOPE = (
    "beta_filtered_sd is the filtered state covariance of THIS model, so it is calibrated only while this model is "
    "right - and the product is sold for the case where it is not. T-013 re-ran the closest recorded procedure and "
    "reproduced the direction: the true beta falls inside +/-1.96 * beta_filtered_sd at close to the nominal rate "
    "when beta really is constant, but at a much lower rate when beta steps, and the mean reported sd is the same in "
    "both scenarios while the RMSE against the true beta is several times larger under the step - the interval is "
    "the width of the estimation noise and never grows to cover a regime change, because a random walk with a "
    "training-window variance has no way to know one happened. Fixing the hyper-parameters at their fitted values "
    "instead of re-estimating them per replicate does not change that. The innovation column is the channel that "
    "does react: its test-window standardised sd is far above 1 across the planted step and near 1 when the model "
    "holds. The numeric figures printed here in an earlier version came from an unrecorded generator and are not "
    "reproducible as stated; they are removed rather than restated.")


def _dtype_of(values) -> type:
    """``complex`` if any element carries an imaginary part, else ``float``.

    statsmodels differentiates this likelihood by the complex-step method (``MLEModel.fit`` defaults to
    ``optim_complex_step = not ssm._complex_endog``, i.e. True here), and complex-step recovers a derivative from the
    IMAGINARY part of one function evaluation. The idiomatic ``np.asarray(params, dtype=float)`` - which this module
    used until now - silently discards that part, so every complex-step derivative of this model came back exactly
    zero, and a zero gradient is what an optimiser reads as "stationary". The convergence evidence therefore has to be
    built on a differentiation channel that actually sees the model. Nothing here changes the fitted values - the
    optimiser's descent came from finite differences either way - it makes the reported score real instead of
    vacuously zero and stops the silent discard from propagating."""
    return complex if np.any(np.imag(np.asarray(values, dtype=complex))) or np.iscomplexobj(values) else float


def _clip_real(value, bounds: tuple[float, float]):
    """Clip the REAL part of a parameter to its bounds and carry the imaginary part through untouched.

    ``min(max(v, lo), hi)`` is undefined on a complex scalar, and casting to float is what destroyed the complex-step
    derivative. A parameter already pinned at a bound has a genuinely non-differentiable likelihood there, so this is
    a pass-through of the imaginary part, not a claim that the bound is smooth."""
    v = complex(value) if np.iscomplexobj(value) else float(value)
    real = min(max(v.real, bounds[0]), bounds[1])
    return real if not np.iscomplexobj(value) else complex(real, v.imag)

CENTRING_SCOPE = (
    "x is centred on the TRAINING mean of log B (regressor_centre_log_b), which is what makes beta an elasticity over "
    "the traded range rather than a level-carrying slope. The cost is real and was measured: on a planted 0.5 -> 1.5 "
    "beta step at a high log-price level, the centred beta path wanders far more than the uncentred one, because a "
    "step in beta moves the LEVEL of log A by delta_beta * log B - of order the log-price level itself - and a centred "
    "regressor cannot express that move through beta at all; it is carried by alpha instead. The uncentred path looks "
    "better only because its fitted sigma_alpha^2 collapses to its lower bound and alpha freezes, forcing beta to "
    "carry every level change. So a large beta_range on a high-level pair is evidence about this trade-off before it "
    "is evidence about a hedge ratio; the shipped planted-step fixture builds log B mean-zero, where centring is a "
    "near no-op and this cannot be seen. The numeric figures (RMSE, range and variance ratios) printed here in an "
    "earlier version came from an unrecorded generator and are not reproducible as stated; they are removed rather "
    "than restated, and T-013's closest recorded procedure reproduced only the direction.")

# The reported ``loglik`` is a TRAINING-window number. It is stated beside the value rather than left to be inferred
# from the code, and the key is not renamed, so a reader who already reads ``loglik`` keeps doing so.
LOG_LIKELIHOOD_SCOPE = (
    "loglik is the Kalman-filter log-likelihood of log A over the TRAINING window only (the first train_fraction of "
    "the usable window), in nats, at the reported sigma_obs^2 and sigma_alpha^2 with beta_rw_var fixed. It is not a "
    "full-window likelihood: no test-window row enters it, so it is in-sample here and must not be read as "
    "out-of-sample performance; test-window adequacy is reported separately through the standardised innovations.")

SPEC = EngineSpec(
    name="kalman", version=VERSION, title="Time-varying hedge ratio (Kalman filter, maximum likelihood)",
    summary=("A local-level time-varying-parameter regression of log price A on centred log price B: sigma_obs^2 and "
             "sigma_alpha^2 by maximum likelihood through statsmodels' state space, the beta random-walk variance "
             "stated as a parameter, filtered and smoothed hedge-ratio paths, standardised innovations, and a rolling "
             "OLS beta as a fixed-ratio reference."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("pair", "str", "", "hedge pair as 'A/B' (default: the first two securities in panel order)"),
        ParamSpec("train_fraction", "float", 0.5, "share of the usable window used to fit c, sigma_obs^2 and "
                                                  "sigma_alpha^2", 0.2, 0.8),
        ParamSpec("beta_rw_var", "float", 1e-4, "beta random-walk variance per session, log-price^2 (a STATED choice, "
                                                "not an estimate)", 1e-9, 1e-2),
        ParamSpec("z_window", "int", 60, "window of the rolling-OLS hedge-ratio reference (sessions, past only)", 10, 500),
        ParamSpec("min_obs", "int", 120, "minimum usable sessions in the longest gap-free run of the pair", 40, 5000),
    ),
    uses_costs=False, min_assets=2,
    family="estimation",
    purpose=("Estimate a hedge ratio that is allowed to change over time, with a filter covariance that says how much "
             "the data constrain it at each session."),
    inputs=("close (EGP per share, positive; its log is used)", "withheld (masked returns excluded)"),
    timing=("One observation per session close; the filtered state at t uses closes up to t only. Hyper-parameters and "
            "the regressor centre come from the first train_fraction of the usable window."),
    produces=("hedge_ratio_path", "hedge_ratio_uncertainty", "innovations"),
    comparable=(),
    evidence="IMPLEMENTED",
    limitations=(
        "beta_rw_var is a STATED parameter, not an estimate: it sets how fast the hedge ratio may move and therefore how "
        "much of a move the filter reports.",
        "With a near-random-walk regressor alpha_t and beta_t are collinear, so a filtered hedge ratio can sit between "
        "two true regimes for many sessions; a constant sigma_obs^2 ignores heteroskedasticity.",
        "beta_smoothed uses the whole window and is retrospective only; it must never be read as a tradeable signal.",
        "beta_filtered_sd (and the smoothed column beside it) covers the estimation noise of THIS model, not the risk "
        "that the model is wrong: T-013 reproduced the direction - coverage of a true beta is close to nominal while "
        "beta is constant and falls well below it across a planted step, with the reported sd unchanged - so a hedge "
        "ratio whose sd did not grow when the innovation sd did is the signal to read. See filter_coverage_scope.",
        "Centring x on the training mean of log B is a modelling choice with a measured cost: at a high log-price level "
        "a planted beta step moves the level of log A by an amount a centred regressor cannot carry through beta, so "
        "the centred path wanders while the uncentred path looks better only because sigma_alpha^2 collapses to its "
        "lower bound and alpha stops moving. See centring_scope, and read beta_range against regressor_centre_log_b "
        "before reading a large move as a changing hedge ratio.",
        "The prior mean is a training-window OLS fit and the filter then re-reads that same training window, so a "
        "training-window filtered state is in-sample twice over, once for the prior and once for the hyper-parameters; "
        "no test-window row enters either estimate.",
        "Not independent evidence of the 'pairs' engine's training-window hedge ratio: that is the constant-beta special "
        "case of this model on the same closes, so agreement between the two is one line of evidence.",
        "Deterministic: the seed is not used. No P&L, no returns, no executable hedge; nothing reaches the ledger.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)",
                "synthetic_verified": "YES (planted-beta, constant-beta, causality, covariance and degenerate-input "
                                      "controls in tests/unit/test_quant_kalman.py)",
                "restricted_historical_tested": "NOT RUN (no SUITABLE_LIMITED pair has been passed through this engine)",
                "production_data_eligible": "NO", "investment_validated": "NO"})


# ----------------------------------------------------------------------------------------------- the state-space model
class TVPHedge(MLEModel):
    """``log A_t = alpha_t + beta_t x_t + eps_t``. State ``[alpha_t, beta_t]``, both random walks: ``T = I``, ``R = I``,
    ``Q = diag(sigma_alpha^2, beta_rw_var)``, ``H = sigma_obs^2``, time-varying ``Z_t = [1, x_t]``.

    Parameters are ``log_sigma_obs`` and ``log_q`` with ``q = sigma_alpha^2 / sigma_obs^2``. The ratio/scale
    parametrisation is used because the likelihood is far better conditioned in it than in ``(sigma_obs^2,
    sigma_alpha^2)``, where the two trade off almost exactly. ``beta_rw_var`` is held fixed and written into ``Q``.

    ``loglike`` is the Kalman-filter likelihood of ``log A``; it is statsmodels' recursion, not a second implementation.
    """

    def __init__(self, endog: np.ndarray, x: np.ndarray, beta_rw_var: float,
                 prior_mean: tuple[float, float] | None = None, prior_sd: tuple[float, float] = (1.0, 1.0)):
        y = np.asarray(endog, dtype=float).reshape(-1)
        xx = np.asarray(x, dtype=float).reshape(-1)
        # Caller-contract breaks are plain ValueErrors, NOT MethodRefused: the workbench records a MethodRefused as a
        # domain REFUSAL ("this data cannot support this method"), and a mismatched array length is a pipeline bug in
        # whoever built the model, not a property of the market. The same split governs tails.py and regression.py.
        if len(xx) != len(y):
            raise ValueError(f"the regressor and the dependent series must have the same length, got {len(xx)} and "
                             f"{len(y)}")
        if not (beta_rw_var > 0 and math.isfinite(beta_rw_var)):
            raise ValueError(f"beta_rw_var must be a finite positive number, got {beta_rw_var!r}")
        super().__init__(y, k_states=2, k_posdef=2)
        self._x = xx
        self._beta_rw_var = float(beta_rw_var)
        self._prior_mean = tuple(prior_mean) if prior_mean is not None else (float(y[0]), 0.0)
        self._prior_sd = tuple(prior_sd)
        self.ssm["design"] = np.zeros((1, 2, self.nobs))
        self.ssm["design", 0, 0, :] = 1.0
        self.ssm["design", 0, 1, :] = xx
        self.ssm["transition"] = np.eye(2)
        self.ssm["selection"] = np.eye(2)
        self.ssm["state_cov"] = np.diag([0.0, self._beta_rw_var])
        self.ssm["obs_cov"] = np.zeros((1, 1))
        # A finite, stated prior on (alpha, beta). The default (alpha at the first log price, beta at 0) makes the FIRST
        # innovation exactly zero, so the first filtered beta is the prior, not an estimate; ``run`` therefore passes a
        # training-only OLS prior and reports which prior was used. ``initialize_known`` keeps the recursion
        # deterministic and reproducible.
        self.ssm.initialize_known(np.array(self._prior_mean, dtype=float),
                                  np.diag(np.square(np.array(self._prior_sd, dtype=float))))

    # ---- statsmodels hooks. (statsmodels 0.15 clones through ``_clone_from_init_kwds``; ``MLEModel`` has no ``_clone``.)
    def _clone_from_init_kwds(self, endog, **kwargs):
        x = kwargs.get("exog", self._x)
        if len(np.asarray(x)) != len(np.asarray(endog)):
            raise ValueError(f"a clone needs a regressor with the new endog's length (pass exog=...): got "
                             f"{len(np.asarray(x))} against {len(np.asarray(endog))}")
        return TVPHedge(np.asarray(endog, dtype=float), np.asarray(x, dtype=float), self._beta_rw_var,
                        self._prior_mean, self._prior_sd)

    @property
    def param_names(self) -> list[str]:
        return list(PARAM_NAMES)

    @property
    def start_params(self) -> np.ndarray:
        d = np.diff(np.asarray(self.endog, dtype=float).ravel())
        sd = float(np.std(d)) if len(d) else 0.0
        if not math.isfinite(sd) or sd <= 0:
            sd = 1e-4
        return np.array([min(max(math.log(sd), LOG_SIGMA_OBS_BOUNDS[0]), LOG_SIGMA_OBS_BOUNDS[1]),
                         math.log(Q_STARTS[1])])

    def transform_params(self, unconstrained):
        # complex-safe: statsmodels differentiates the likelihood by the complex-step method, and clipping or casting
        # away the imaginary part makes that derivative exactly zero - see _clip_real.
        u = np.array(unconstrained, dtype=_dtype_of(unconstrained), copy=True)
        u[0] = _clip_real(u[0], LOG_SIGMA_OBS_BOUNDS)
        u[1] = _clip_real(u[1], LOG_Q_BOUNDS)
        return u

    def untransform_params(self, constrained):
        return np.asarray(constrained)

    def update(self, params, **kwargs):
        params = super().update(params, **kwargs)
        log_so = _clip_real(params[0], LOG_SIGMA_OBS_BOUNDS)
        log_q = _clip_real(params[1], LOG_Q_BOUNDS)
        sigma_obs2 = np.exp(2.0 * log_so)
        self.ssm["obs_cov", 0, 0] = sigma_obs2
        # ONE assignment for the whole state covariance, not three element assignments: statsmodels' slice setter
        # re-casts the matrix to the dtype of whatever is being written (``np.array(value).dtype``), so writing the
        # real ``beta_rw_var`` into element [1, 1] after a complex ``sigma_alpha^2`` into [0, 0] silently converts the
        # matrix back to float64 and destroys the imaginary part the complex-step derivative is made of. Measured:
        # element-wise assignment left ``state_cov`` float64 with zero imaginary part, so the ``log_q`` derivative was
        # exactly 0.0 while the finite-difference derivative of the same parameter was -1.78e-4.
        self.ssm["state_cov", :, :] = np.array([[np.exp(log_q) * sigma_obs2, 0.0], [0.0, self._beta_rw_var]])

    def loglike(self, params, *args, **kwargs):
        """The Kalman-filter log-likelihood of ``log A`` under this model (statsmodels' recursion, reused). A non-finite
        parameter vector returns ``-inf`` so the optimiser backs off instead of propagating NaN into the filter.

        The finiteness test is on the real AND imaginary parts (``np.isfinite`` on a complex value is the conjunction
        of both), and nothing here casts to float, so the complex-step derivative survives to the state space."""
        arr = np.asarray(params)
        if not bool(np.all(np.isfinite(arr))):
            return -np.inf
        return super().loglike(params, *args, **kwargs)


# ----------------------------------------------------------------------------------------------- estimation
def pack(sigma_obs2: float, sigma_alpha2: float) -> np.ndarray:
    """``(sigma_obs^2, sigma_alpha^2)`` -> the model parameters ``(log_sigma_obs, log_q)``, clipped to the bounds."""
    if not (math.isfinite(sigma_obs2) and sigma_obs2 > 0) or not (math.isfinite(sigma_alpha2) and sigma_alpha2 >= 0):
        raise ValueError(f"sigma_obs^2 must be finite and positive and sigma_alpha^2 finite and non-negative, got "
                         f"sigma_obs2={sigma_obs2!r} sigma_alpha2={sigma_alpha2!r}")
    so = min(max(0.5 * math.log(sigma_obs2), LOG_SIGMA_OBS_BOUNDS[0]), LOG_SIGMA_OBS_BOUNDS[1])
    lq = math.log(sigma_alpha2 / sigma_obs2) if sigma_alpha2 > 0 else -math.inf
    return np.array([so, min(max(lq, LOG_Q_BOUNDS[0]), LOG_Q_BOUNDS[1])])


def unpack(params: np.ndarray) -> dict[str, float]:
    p = np.asarray(params, dtype=float)
    so2 = math.exp(2.0 * min(max(float(p[0]), LOG_SIGMA_OBS_BOUNDS[0]), LOG_SIGMA_OBS_BOUNDS[1]))
    q = math.exp(min(max(float(p[1]), LOG_Q_BOUNDS[0]), LOG_Q_BOUNDS[1]))
    return {"sigma_obs2": so2, "sigma_alpha2": q * so2, "q": q}


def fit_hyperparameters(log_a: np.ndarray, x: np.ndarray, beta_rw_var: float,
                        prior_mean: tuple[float, float] | None = None) -> dict[str, Any]:
    """Maximum-likelihood ``sigma_obs^2`` and ``sigma_alpha^2`` (with ``beta_rw_var`` fixed) from several starts of the
    signal-to-noise ratio, keeping the highest log-likelihood. Reports convergence and boundary hits, and raises rather
    than returning a non-finite estimate."""
    y = np.asarray(log_a, dtype=float)
    xx = np.asarray(x, dtype=float)
    if len(y) < 30:
        raise MethodRefused(f"only {len(y)} observations: at least 30 are needed to estimate the two variances")
    best: dict[str, Any] | None = None
    attempts: list[dict[str, Any]] = []
    for q0 in Q_STARTS:
        mod = TVPHedge(y, xx, beta_rw_var, prior_mean)
        start = np.array([mod.start_params[0], min(max(math.log(q0), LOG_Q_BOUNDS[0]), LOG_Q_BOUNDS[1])])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")          # the convergence flag is read and reported instead
            try:
                res = mod.fit(start_params=start, disp=False, maxiter=500, method="lbfgs")
            except (np.linalg.LinAlgError, ValueError, FloatingPointError) as e:
                attempts.append({"q_start": q0, "error": f"{type(e).__name__}: {e}"})
                continue
        llf = float(res.llf)
        conv = bool(res.mle_retvals.get("converged", False))
        attempts.append({"q_start": q0, "loglik": llf if math.isfinite(llf) else None, "converged": conv})
        if not math.isfinite(llf) or not np.all(np.isfinite(res.params)):
            continue
        if best is None or llf > best["loglik"]:
            best = {"params": np.asarray(res.params, dtype=float), "loglik": llf, "converged": conv, "q_start": q0}
    if best is None:
        raise MethodRefused("the maximum-likelihood fit produced no finite log-likelihood from any starting value; the "
                         "pair is degenerate for this model (try another beta_rw_var or a longer window)")
    est = unpack(best["params"])
    at_lo = math.log(est["q"]) <= LOG_Q_BOUNDS[0] + math.log(BOUND_FACTOR)
    at_hi = math.log(est["q"]) >= LOG_Q_BOUNDS[1] - math.log(BOUND_FACTOR)
    so = 0.5 * math.log(est["sigma_obs2"])
    so_at = so <= LOG_SIGMA_OBS_BOUNDS[0] + math.log(BOUND_FACTOR) or \
        so >= LOG_SIGMA_OBS_BOUNDS[1] - math.log(BOUND_FACTOR)
    return {"params": best["params"], **est, "loglik": best["loglik"], "converged": best["converged"],
            "q_start_used": best["q_start"], "attempts": attempts,
            "sigma_alpha2_at_bound": bool(at_lo or at_hi), "sigma_obs2_at_bound": bool(so_at),
            "bound_note": ("sigma_alpha^2 is within a factor of 10 of a bound, where the likelihood is flat: it is "
                           "reported but NOT identified by these data" if (at_lo or at_hi)
                           else "sigma_alpha^2 is interior")}


def filter_states(log_a: np.ndarray, x: np.ndarray, beta_rw_var: float, params: np.ndarray,
                  prior_mean: tuple[float, float] | None = None) -> dict[str, np.ndarray]:
    """Run the filter (and then the smoother) once with FIXED parameters and return the paths.

    Causality is a property of this function: ``beta_filtered[t]`` is a function of ``log_a[:t+1]``, ``x[:t+1]`` and
    the parameters only. ``beta_smoothed`` uses the whole input and is retrospective.
    """
    mod = TVPHedge(np.asarray(log_a, dtype=float), np.asarray(x, dtype=float), beta_rw_var, prior_mean)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = mod.smooth(np.asarray(params, dtype=float))
    ff = res.filter_results
    fe = np.asarray(ff.forecasts_error[0], dtype=float)
    fev = np.asarray(ff.forecasts_error_cov[0, 0, :], dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        std = np.where(fev > 0, fe / np.sqrt(fev), np.nan)
    return {"alpha_filtered": np.asarray(res.filtered_state[0], dtype=float),
            "beta_filtered": np.asarray(res.filtered_state[1], dtype=float),
            "alpha_smoothed": np.asarray(res.smoothed_state[0], dtype=float),
            "beta_smoothed": np.asarray(res.smoothed_state[1], dtype=float),
            "state_cov": np.asarray(res.filtered_state_cov, dtype=float),
            "smoothed_state_cov": np.asarray(res.smoothed_state_cov, dtype=float),
            "forecast_error": fe, "forecast_error_var": fev, "std_forecast_error": std}


def rolling_ols_beta(log_a: np.ndarray, x: np.ndarray, window: int) -> np.ndarray:
    """Slope of ``log A`` on ``x`` over the trailing ``window`` sessions ending at t (NaN until the window is full).
    A causal fixed-ratio reference: what a static hedge ratio re-estimated on a rolling basis would be, with no
    time-variation prior at all."""
    y = pd.Series(np.asarray(log_a, dtype=float))
    xs = pd.Series(np.asarray(x, dtype=float))
    var = xs.rolling(window, min_periods=window).var()
    cov = xs.rolling(window, min_periods=window).cov(y)
    with np.errstate(divide="ignore", invalid="ignore"):
        return (cov / var).to_numpy(dtype=float)


def ols_beta(log_a: np.ndarray, x: np.ndarray) -> float:
    """Ordinary least-squares slope of ``log A`` on ``x`` over the rows given."""
    a = np.asarray(log_a, dtype=float)
    b = np.asarray(x, dtype=float)
    if len(a) < 2:
        raise MethodRefused("a least-squares slope needs at least two rows")
    if np.ptp(b) <= 0:
        raise MethodRefused("a least-squares slope needs a varying regressor")
    return float(np.polyfit(b, a, 1)[0])


def _training_residual_at_float_floor(log_a: np.ndarray, x: np.ndarray, alpha: float, beta: float) -> bool:
    """True when the training residuals ``log A - (alpha + beta x)`` are indistinguishable from zero at the float64
    unit roundoff, relative to the data's own scale.

    The scale ``max(1, max|log A|, max|x|)`` is a log-price magnitude, so it is dimensionless and currency-invariant:
    rescaling every price shifts ``log A`` and ``x`` by constants and cannot change whether the residual sits at the
    floor. An absolute variance floor does not survive that test - a genuine planted pair with ``sigma_obs^2`` near
    1e-11 has a meaningful interval and would be mislabelled degenerate. ``1e3 * eps`` (~2.2e-13) absorbs the
    accumulation error of a least-squares residual while staying far below any real observation noise."""
    y = np.asarray(log_a, dtype=float)
    xx = np.asarray(x, dtype=float)
    resid = y - (alpha + beta * xx)
    scale = max(1.0, float(np.max(np.abs(y))), float(np.max(np.abs(xx))))
    return bool(float(np.sqrt(np.mean(resid ** 2))) <= 1e3 * np.finfo(float).eps * scale)


def check_regressor(x: np.ndarray, name: str = "log B") -> None:
    """Refuse a regressor that carries no information. A constant (or numerically constant) series makes the hedge ratio
    unidentified, and the filter would return its prior as if that were an estimate."""
    v = np.asarray(x, dtype=float)
    if not np.all(np.isfinite(v)):
        raise MethodRefused(f"{name} has a non-finite value; a hedge ratio needs finite log prices")
    if len(v) < 2:
        raise MethodRefused(f"{name} needs at least two observations, got {len(v)}")
    spread = float(np.ptp(v))
    scale = max(float(np.max(np.abs(v))), 1.0)
    if spread <= 1e-10 * scale:
        raise MethodRefused(f"{name} is constant over the window (range {spread:.3g} against a scale of {scale:.3g}): a "
                         "hedge ratio against a constant regressor is unidentified, so no fit is reported")
    if float(np.var(v, ddof=1)) <= 0:
        raise MethodRefused(f"{name} has zero sample variance: the hedge ratio is unidentified")


# ----------------------------------------------------------------------------------------------- the panel path
def usable_window(panel: ResearchPanel, a: str, b: str) -> tuple[int, int]:
    """Row positions [first, last] of the closes in the LONGEST run where both securities have a usable return, so the
    window contains no gap and no withheld return (a gap never becomes false adjacency)."""
    blocks = panel.valid_blocks(columns=[a, b])
    if not blocks:
        raise MethodRefused(f"no session has a usable return for both {a} and {b} (gaps or withheld returns throughout)")
    s, e = max(blocks, key=lambda r: (r[1] - r[0], -r[0]))
    if s < 1:
        # unreachable through ``panel.returns()`` (row 0 has no return), but a -1 slice would silently take the LAST row
        raise MethodRefused(f"the usable run of {a}/{b} starts at the first session, which has no return; no window")
    return s - 1, e                     # a return at row s needs the close at row s-1


def resolve_pair(panel: ResearchPanel, spec_pair: str) -> tuple[str, str]:
    secs = panel.securities
    if spec_pair:
        parts = [s.strip() for s in spec_pair.split("/")]
        if len(parts) != 2 or not parts[0] or not parts[1]:
            raise MethodRefused(f"pair must be written 'A/B', got {spec_pair!r}")
        a, b = parts
        missing = [s for s in (a, b) if s not in secs]
        if missing:
            raise MethodRefused(f"not in the panel: {missing} (panel securities: {secs})")
        if a == b:
            raise MethodRefused("the hedge ratio of a security against itself is 1 by definition; choose two securities")
        return a, b
    if len(secs) < 2:
        raise MethodRefused(f"a hedge ratio needs two securities, the panel has {len(secs)}")
    return secs[0], secs[1]


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions) -> EngineResult:
    a, b = resolve_pair(panel, p["pair"])
    first, last = usable_window(panel, a, b)
    close = panel.close.astype(float)
    log_a = np.log(close[a].to_numpy(dtype=float)[first:last + 1])
    log_b = np.log(close[b].to_numpy(dtype=float)[first:last + 1])
    sessions = panel.sessions[first:last + 1]
    n = len(log_a)
    if n < p["min_obs"]:
        raise MethodRefused(f"the longest gap-free run of {a}/{b} is {n} sessions but min_obs is {p['min_obs']} "
                         "(lower min_obs, or supply a panel with a longer clean run)")
    check_regressor(log_b, f"log {b}")
    train_n = int(n * p["train_fraction"])
    if train_n < 30 or n - train_n < 10:
        raise MethodRefused(f"train_fraction {p['train_fraction']} leaves {train_n} training and {n - train_n} test "
                         "sessions; at least 30 training and 10 test sessions are needed")
    check_regressor(log_b[:train_n], f"log {b} over the training window")
    centre = float(np.mean(log_b[:train_n]))            # training-only constant, never recomputed later
    x = log_b - centre
    # a training-only OLS prior, so that the FIRST filtered beta is an estimate rather than the prior mean
    prior_beta = ols_beta(log_a[:train_n], x[:train_n])
    prior_alpha = float(np.mean(log_a[:train_n] - prior_beta * x[:train_n]))
    prior_mean = (prior_alpha, prior_beta)
    residual_at_floor = _training_residual_at_float_floor(log_a[:train_n], x[:train_n], prior_alpha, prior_beta)
    fit = fit_hyperparameters(log_a[:train_n], x[:train_n], p["beta_rw_var"], prior_mean)
    # A degenerate pair is FLAGGED, not refused: the hedge ratio is still the exact ratio, and the interval is still
    # finite - what is unidentified is the observation-noise variance, not the slope. The flag combines the fitted
    # parameter sitting at the sigma_obs bound with a data-level test, because a duplicate or constant series can leave
    # the fit just above the bound while the training residuals are already at the float64 floor.
    observation_noise_degenerate = bool(fit["sigma_obs2_at_bound"] or residual_at_floor)
    degenerate_note = (
        "the observation-noise estimate is bound-limited or the training residuals sit at the float64 floor: the hedge "
        "ratio is identified and reported, but sigma_obs^2 is not, so the path and its sd are an exact-fit diagnostic "
        "rather than a calibrated interval" if observation_noise_degenerate
        else "the observation-noise variance is interior and the training residuals are above the float64 floor")
    st = filter_states(log_a, x, p["beta_rw_var"], fit["params"], prior_mean)
    beta_f, beta_s, alpha_f = st["beta_filtered"], st["beta_smoothed"], st["alpha_filtered"]
    ols = rolling_ols_beta(log_a, x, min(p["z_window"], n))
    both = np.isfinite(ols) & np.isfinite(beta_f)
    max_diff = float(np.max(np.abs(beta_f[both] - ols[both]))) if both.any() else None
    ols_train = prior_beta
    # a model-adequacy diagnostic: if the model fits, the standardised one-step forecast errors have unit variance and
    # are serially uncorrelated. A test-window sd far from 1 means the hedge ratio or the variance is misspecified.
    std_fe = st["std_forecast_error"]
    std_fe_test = std_fe[train_n:]
    innovation_sd_test = float(np.std(std_fe_test, ddof=1)) if np.sum(np.isfinite(std_fe_test)) > 2 else None
    innovation_acf1_test = None
    if innovation_sd_test is not None:
        v = std_fe_test[np.isfinite(std_fe_test)]
        if len(v) > 3 and np.std(v) > 0:
            innovation_acf1_test = float(np.corrcoef(v[:-1], v[1:])[0, 1])
    cov = st["state_cov"]
    smooth_cov = st["smoothed_state_cov"]
    sym = float(np.max(np.abs(cov - np.transpose(cov, (1, 0, 2)))))
    eig_min = float(np.min(np.linalg.eigvalsh(np.moveaxis(cov, 2, 0))))
    cov_scale = float(np.max(np.abs(cov)))
    fev_all = st["forecast_error_var"]
    min_fev = float(np.min(fev_all[fev_all > 0])) if np.any(fev_all > 0) else None
    if not eig_min > 0:
        raise MethodRefused(f"the filtered state covariance is not positive definite (minimum eigenvalue {eig_min:.3g} "
                         f"against a largest covariance entry of {cov_scale:.3g}); the fit is numerically invalid and no "
                         "hedge ratio is reported. At the observation-noise lower bound the recursion can lose positive "
                         "definiteness to float64 rounding in the covariance accumulation even where a hand-run "
                         "recursion still reproduces the path; it is refused anyway, because the engine would then be "
                         "reporting intervals derived from a covariance it cannot interpret. The actionable repair is a "
                         "larger sigma_obs, i.e. a pair whose returns are not near-deterministic.")
    idx = pd.Index(sessions, name="session")
    # the declared `hedge_ratio_uncertainty` port has to be an actual column: the filtered covariance's beta diagonal
    # is exactly that number, and withholding it while the spec declares it is how an over-confident interval gets
    # read as an absent one.
    beta_sd_f = np.sqrt(np.maximum(cov[1, 1, :], 0.0))
    beta_sd_s = np.sqrt(np.maximum(smooth_cov[1, 1, :], 0.0))
    hedge_paths = pd.DataFrame({"beta_filtered": beta_f, "beta_smoothed": beta_s, "alpha_filtered": alpha_f,
                                "beta_filtered_sd": beta_sd_f, "beta_smoothed_sd": beta_sd_s,
                                "ols_beta_rolling": ols}, index=idx)
    innovations = pd.DataFrame({"std_forecast_error": st["std_forecast_error"],
                                "forecast_error": st["forecast_error"],
                                "forecast_error_var": st["forecast_error_var"]}, index=idx)
    fit_out = {"pair": f"{a}/{b}", "beta_rw_var": p["beta_rw_var"], "sigma_obs2": fit["sigma_obs2"],
               "sigma_alpha2": fit["sigma_alpha2"], "q_signal_to_noise": fit["q"], "loglik": fit["loglik"],
               "converged": fit["converged"], "q_start_used": fit["q_start_used"], "attempts": fit["attempts"],
               "sigma_alpha2_at_bound": fit["sigma_alpha2_at_bound"], "sigma_obs2_at_bound": fit["sigma_obs2_at_bound"],
               "bound_note": fit["bound_note"], "regressor_centre_log_b": centre,
               "loglik_scope": LOG_LIKELIHOOD_SCOPE, "observation_noise_degenerate": observation_noise_degenerate,
               "degenerate_note": degenerate_note,
               "prior_mean_alpha": prior_alpha, "prior_mean_beta": prior_beta,
               "prior_sd": [1.0, 1.0], "prior_source": "training-window OLS (training sessions only)",
               "train_sessions": int(train_n), "total_sessions": int(n),
               "train_first_session": sessions[0].isoformat(), "train_last_session": sessions[train_n - 1].isoformat(),
               "test_first_session": sessions[train_n].isoformat(), "test_last_session": sessions[-1].isoformat(),
               "deterministic": True, "seed_used": False}
    span = float(np.max(beta_f) - np.min(beta_f))
    beta_sd_last, beta_sd_mean = float(beta_sd_f[-1]), float(np.mean(beta_sd_f))
    cov_note = "the filtered covariance is positive definite at every session"
    stability = (f"beta moved from {beta_f[0]:.3f} to {beta_f[-1]:.3f} (range {span:.3f}) against a training-window "
                 f"fixed OLS ratio of {ols_train:.3f}; filtered vs rolling-OLS max |difference| "
                 f"{'n/a (no full OLS window)' if max_diff is None else format(max_diff, '.3f')}. {cov_note} "
                 f"(max asymmetry {sym:.2e}). Pointwise beta sd {beta_sd_last:.4f} at the last session "
                 f"({beta_sd_mean:.4f} on average), which covers this model's estimation noise only: coverage of a true "
                 "beta is close to nominal while beta is constant and falls well below it across a planted step at the "
                 "same sd - see filter_coverage_scope. Observation noise: "
                 f"{'flag raised - ' if observation_noise_degenerate else ''}{degenerate_note}. {fit['bound_note']}. "
                 "Test-window standardised innovations: sd "
                 f"{'n/a' if innovation_sd_test is None else format(innovation_sd_test, '.3f')} (1.000 is an adequate "
                 "model), lag-1 correlation "
                 f"{'n/a' if innovation_acf1_test is None else format(innovation_acf1_test, '.3f')}.")
    summary = {"pair": f"{a}/{b}", "beta_first": float(beta_f[0]), "beta_last": float(beta_f[-1]),
               "beta_min": float(np.min(beta_f)), "beta_max": float(np.max(beta_f)), "beta_range": span,
               "beta_last_smoothed": float(beta_s[-1]),
               "beta_filtered_vs_ols_max_abs_diff": max_diff, "ols_beta_train": ols_train,
               "ols_beta_window": p["z_window"], "loglik": fit["loglik"], "converged": fit["converged"],
               "sigma_obs2": fit["sigma_obs2"], "sigma_alpha2": fit["sigma_alpha2"],
               "sigma_alpha2_at_bound": fit["sigma_alpha2_at_bound"], "beta_rw_var": p["beta_rw_var"],
               "innovation_sd_test": innovation_sd_test, "innovation_acf1_test": innovation_acf1_test,
               "train_fraction": p["train_fraction"], "train_last_session": sessions[train_n - 1].isoformat(),
               "test_last_session": sessions[-1].isoformat(), "sessions_used": int(n),
               "filter_cov_min_eigenvalue": eig_min, "filter_cov_max_asymmetry": sym,
               "beta_smoothed_is_retrospective": True, "stability": stability,
               # appended after the fields the list view already shows, so the headline columns keep their meaning
               "beta_last_sd": beta_sd_last, "beta_sd_mean": beta_sd_mean,
               "regressor_centre_log_b": centre, "min_forecast_error_var": min_fev,
               "filter_cov_scale": cov_scale,
               "filter_coverage_scope": FILTER_COVERAGE_SCOPE, "centring_scope": CENTRING_SCOPE,
               "loglik_scope": LOG_LIKELIHOOD_SCOPE, "sigma_obs2_at_bound": fit["sigma_obs2_at_bound"],
               "observation_noise_degenerate": observation_noise_degenerate, "degenerate_note": degenerate_note}
    return EngineResult(summary, {"hedge_paths": hedge_paths, "innovations": innovations, "fit": fit_out,
                                  "pair": {"a": a, "b": b}})


__all__ = ["SPEC", "run", "TVPHedge", "pack", "unpack", "fit_hyperparameters", "filter_states", "rolling_ols_beta",
           "ols_beta", "check_regressor", "usable_window", "resolve_pair", "PARAM_NAMES", "VERSION",
           "FILTER_COVERAGE_SCOPE", "CENTRING_SCOPE", "LOG_LIKELIHOOD_SCOPE"]
