"""Hill / EVT tail risk (DR-011, catalogue QR-B06). An estimation engine: it answers "how heavy is the loss tail, and
what loss does that imply at a stated level, with what uncertainty?", not "will this lose money".

**Sign convention, stated once and repeated in every output.** Simple returns ``r`` are converted to **losses**
``L = -r``, so the right tail of ``L`` is the left tail of ``r``. ``xi`` below is always the tail index of that right
tail of losses (``xi = 1/alpha`` with ``alpha`` the tail exponent); a LARGE ``xi`` means a HEAVY LEFT tail of returns.
``VaR`` and ``ES`` are reported as **positive loss magnitudes as a fraction of position value** (0.05 = a 5% loss).
Returns are NOT demeaned: VaR is an absolute loss level, not a loss relative to the mean. The summary carries a
``convention`` string so a reader cannot mistake which tail was measured.

* **Hill.** From the ``k`` largest losses, ``xi = (1/k) * sum_i log(L_(i) / L_(k+1))``, with the asymptotic standard
  error ``xi / sqrt(k)``. ``k`` comes from a threshold: ``threshold_mode="quantile"`` sets ``u`` at the
  ``threshold_quantile`` of losses, ``threshold_mode="k"`` sets ``u`` at the ``(k+1)``-th largest loss. Both estimators
  are driven by that threshold and cover the same exceedances - by construction, since ``k`` is recomputed as
  ``sum(L > u)`` with the same strict predicate the GPD uses - but Hill's own
  operating point is the order statistic ``L_(k+1)``, reported as ``hill_anchor``: it equals ``u`` exactly only in
  ``threshold_mode="k"``, and sits at or below it in quantile mode.
* **Generalised Pareto.** ``scipy.stats.genpareto.fit`` with ``floc=0`` to the exceedances ``L - u`` over ``u``,
  giving shape ``xi_gpd`` and scale ``beta_gpd``. The Kolmogorov-Smirnov (KS) distance between the exceedances and the
  fitted GPD is reported as a **descriptive** statistic; it is never turned into a naive ``kstest`` p-value, because the
  null distribution of that distance changes when the parameters are estimated from the same sample.
* **Calibrated goodness of fit.** With ``gof_n_mc > 0`` two p-values are computed and named separately:
  ``ks_pvalue_fixed_threshold`` uses ``scipy.stats.goodness_of_fit`` (the parameters are re-estimated in every
  Monte-Carlo draw, so it accounts for parameter estimation but NOT for choosing the threshold from the same data), and
  ``ks_pvalue_selection_adjusted`` uses a semi-parametric Monte-Carlo that re-selects the threshold with the same rule
  in every draw (empirical body below the threshold, fitted GPD tail). The generic ``ks_pvalue`` is the
  selection-adjusted one when available, else the fixed-threshold one, and says which in ``ks_pvalue_kind``. Both are
  withheld (``None``) when a Ljung-Box screen finds serial dependence in the exceedance indicator or in the squared
  losses, because the fit's independence assumption is then unverified. The screen is TWO 0.05 tests joined by OR, so
  it withholds about 10 per cent of genuinely independent samples, and its squared-loss arm is near-powerless on heavy
  tails - ``dependence_screen_scope`` carries both numbers so a reader sees a withholding as a screen limit as often as
  a clustering finding. Even when reported, a p-value is the
  probability of a KS distance at least this large under the stated null; it is not proof that the tail is correct. The
  two p-values are computed from the same seed, so they are correlated draws of one null, not two independent tests.
* **VaR and Expected Shortfall** from the fitted GPD, at each stated level:
  ``VaR_p = u + (beta/xi) * ((n/n_u * (1-p))^(-xi) - 1)`` and ``ES_p = VaR_p/(1-xi) + (beta - xi*u)/(1-xi)``.
  ``ES`` exists only for ``xi < 1``; at ``xi >= 1`` the mean of the fitted tail is infinite and ``ES`` is REFUSED with
  the reason recorded, never replaced by a finite number.
* **Uncertainty.** The Hill standard error above assumes independent observations. Financial returns are not
  independent: extremes cluster, so the effective number of independent tail observations is below ``k`` and the IID
  interval UNDER-COVERS. A stationary block-bootstrap interval (``research.stats.block_bootstrap_indices``, reused, not
  re-implemented) is therefore reported beside it, and the summary says plainly that the IID interval is not valid for
  dependent returns. Both are sampling-uncertainty statements under their own assumptions, not probabilities.
* **Threshold sensitivity.** A single ``k`` is not defensible, so ``hill_path`` reports ``xi``, its IID standard error
  and the block-bootstrap interval across a grid of ``k``. The Hill estimator is biased for large ``k`` (more so for
  light tails) and noisy for small ``k``; the plateau, not one row, is the estimate. The bias is not a prose warning
  only: at the default operating point (``k`` = 5 per cent of ``n``) it was measured over 200 t(3) studies at +0.135,
  about 3 standard errors, which puts a nominal-90 per cent block interval off the TRUE index with 6.5 per cent
  coverage, while the same machinery covers a bias-free Pareto(3) index 85.5 per cent of the time.
  ``xi_hill_bias_scope`` says so in the summary.
* **Limitations.** (1) ``xi`` and the GPD parameters are estimated from a finite sample of one regime; they do not
  forecast a change of regime. (2) The block bootstrap assumes stationarity and dependence that decays within
  ``block_len``; overlapping extremes in a short sample make the interval indicative, not a guarantee. (3) The
  equal-weighted portfolio series is a fixed-weight, daily-rebalanced construction over rows where every security has a
  usable return; rows are dropped, never filled, so the series is not the P&L of any account. (4) Nothing here is
  investment validation and nothing reaches the ledger.

**Refusal classification.** A ``MethodRefused`` (recorded as REFUSED) is this method declining because of the data or
the parameters it was given: no observations, a non-finite return, a threshold that leaves too few exceedances, an
identical-exceedance sample with no GPD scale, ``xi >= 1`` where ES is undefined, a missing seed for a resampling
estimate. A plain ``ValueError`` (recorded as FAILED) is left where the input breaks the function's own contract and no
panel could cause it - ``k`` not an integer, ``n_mc`` negative, an unknown ``threshold_mode``, a VaR level outside
``(0, 1)`` - so a caller bug stays visible as a caller bug instead of masquerading as a domain refusal.
"""
from __future__ import annotations

import math
from typing import Any, Callable

import numpy as np
import pandas as pd
from scipy import stats as sps

from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register
from egxlab.research.stats import bootstrap_ci

VERSION = "tail-risk/2"
GOF_VERSION = "evt-gof/1"
# Relative tolerance on the tail probability (n/n_u)(1-p) when testing a VaR level against the validity bound
# 1 - n_u/n: (1000/50)*(1-0.95) evaluates to 1.0000000000000009, which must count as ON the bound, not below it.
BOUND_TOLERANCE = 1e-9
CONVENTION = ("losses = -returns; xi is the tail index of the RIGHT tail of losses = the LEFT tail of returns; "
              "var and es are POSITIVE loss magnitudes as a fraction of position value (0.05 = a 5% loss)")
MIN_EXCEEDANCES = 10            # fewer than this and neither the Hill SE nor the GPD fit means anything
DEPENDENCE_ALPHA = 0.05         # screen level of EACH Ljung-Box test (the screen ORs two of them: see SCREEN_SCOPE)
DEPENDENCE_MAX_LAG = 10
# The calibration needs this many usable draws - but not as a flat floor: see _selection_adjusted_gof, which requires
# max(MIN_CALIBRATION_REPS, 0.5 * n_mc), so at the SPEC default n_mc = 199 the real floor is 100 valid draws.
MIN_CALIBRATION_REPS = 20

SCREEN_SCOPE = (
    "two 0.05 Ljung-Box tests joined by OR, so this screen withholds the p-values of about 10% of genuinely "
    "independent samples (measured over 200 iid trials each: 9.0% normal, 12.0% t(3), 11.0% exact Pareto(3)) and a "
    "withheld pair is therefore as likely to be the screen over-firing as to be clustering. Its squared-loss arm is "
    "also near-powerless on the heavy tails this engine targets: with no finite fourth moment the chi-square reference "
    "is wrong and that p-value piles up near 1 (measured on 60 iid GPD c=0.3 samples: median 0.990, 65% above 0.95, "
    "6.7% below 0.05). It does fire on clustered data - 49/60 on hand-built GARCH(1,1) with t(4) innovations - but by "
    "the same 49/60 whether alpha+beta is 0.98 or 0.50, so what it detects is co-occurring extremes, not persistence")

HILL_BIAS_SCOPE = (
    "xi_hill, its IID standard error and its block-bootstrap interval all describe the Hill ESTIMATOR at the operating "
    "point k_used, not the distribution's tail index. Hill is biased upward once k reaches a few per cent of n: "
    "measured over 200 studies of t(3) losses with n=1000 and k=100 (the default 5% operating point) the mean xi_hat "
    "is 0.4681 against a true 0.3333 - a bias of +0.1348, about 3 standard errors - so a nominal-90% block interval "
    "covers the TRUE index in 6.5% of studies while covering its own rep's point estimate in 200 of 200. On exact "
    "Pareto(3) data, where the bias vanishes (mean 0.3329, -0.01 SE), the same machinery covers the true index 85.5% "
    "of the time. Read the plateau of hill_path, not the headline row, and treat a comparison with a known index as a "
    "bias question before an inference question")

SPEC = EngineSpec(
    name="tails", version=VERSION, title="Hill / EVT tail risk (loss tail, VaR and Expected Shortfall)",
    summary=("Simple returns are converted to losses, the Hill tail index is estimated from the k largest losses with "
             "its IID standard error, a generalised Pareto is fitted to the exceedances with a descriptive KS distance "
             "and calibrated p-values (fixed-threshold and threshold-selection-adjusted, withheld when the exceedances "
             "are serially dependent), and VaR and Expected Shortfall follow from the fitted tail with an explicit "
             "refusal when xi >= 1. A block-bootstrap interval is reported beside the IID one because the IID interval "
             "under-covers on dependent returns, and the whole threshold-sensitivity path is reported because a single "
             "k is not defensible."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("threshold_mode", "choice", "quantile", "how the tail threshold is chosen",
                  choices=("quantile", "k")),
        ParamSpec("threshold_quantile", "float", 0.95, "threshold at this quantile of LOSSES (threshold_mode=quantile)",
                  0.80, 0.995),
        ParamSpec("k_tail", "int", 100, "number of largest losses above the threshold (threshold_mode=k)", 20, 2000),
        ParamSpec("var_levels", "list_float", [0.95, 0.99], "loss levels for the VaR/ES table", 0.5, 0.9999),
        ParamSpec("block_len", "float", 20.0, "mean block length of the stationary bootstrap (sessions)", 1.0, 250.0),
        ParamSpec("n_boot", "int", 400, "bootstrap resamples for the Hill interval", 50, 5000),
        ParamSpec("ci_level", "float", 0.90, "confidence level of the Hill intervals", 0.5, 0.999),
        ParamSpec("k_grid_points", "int", 10, "rows of the threshold-sensitivity path", 3, 40),
        ParamSpec("min_obs", "int", 250, "minimum usable return observations", 50, 20000),
        ParamSpec("gof_n_mc", "int", 199, "Monte-Carlo draws for the calibrated GPD goodness-of-fit p-values (0 = "
                  "descriptive only)", 0, 2000),
    ),
    uses_costs=False, min_assets=1,
    family="risk",
    purpose=("Estimate the tail index of the loss distribution and the loss at a stated level, with the uncertainty that "
             "the sample actually supports."),
    inputs=("close (EGP per share, positive)", "withheld (masked returns excluded)"),
    timing=("One observation per session close-to-close return; the whole usable sample is used (a tail is a property of "
            "the sample, not a forecast fitted on a training split)."),
    produces=("tail_index", "tail_uncertainty", "var_es"),
    comparable=(),
    evidence="IMPLEMENTED",
    limitations=(
        "The IID Hill standard error is NOT valid for dependent returns: extremes cluster, so it under-covers. The "
        "block-bootstrap interval beside it is the dependence-aware one; both are sampling uncertainty, not probability.",
        "One sample, one regime: xi and the GPD parameters describe this sample and do not forecast a regime change. "
        "Hill is biased for large k and noisy for small k, so the plateau of the threshold-sensitivity path is the "
        "estimate, not one row.",
        "The equal-weighted portfolio series drops rows where any security has a gap or a withheld return; it is not the "
        "P&L of any account and no cost is modelled.",
        "Hill and GPD share the exceedance SET because threshold_from_mode recomputes k as the number of losses "
        "strictly above the threshold it returns - the same predicate gpd_fit uses - so the two are the same "
        "observations by construction, not by a check that could fail. They do NOT always share the threshold VALUE: "
        "Hill's anchor is the (k+1)-th largest loss, reported as hill_anchor, which equals the GPD threshold exactly "
        "only in threshold_mode='k'. In quantile mode it sits at or below it, so 'xi_hill' and 'xi_gpd' are "
        "near-identical operating points, not one identical threshold.",
        "xi_hill and its two intervals describe the Hill ESTIMATOR at k_used, not the distribution's tail index: Hill "
        "is biased upward once k reaches a few per cent of n (measured over 200 studies of t(3) losses, n=1000, k=100: "
        "mean 0.468 against a true 0.333, about 3 standard errors, so a nominal-90% interval covers the true index in "
        "6.5% of studies, while the same machinery covers a bias-free Pareto(3) index 85.5% of the time). See "
        "xi_hill_bias_scope; the plateau of hill_path is the estimate.",
        "The dependence screen is two 0.05 Ljung-Box tests joined by OR, so it withholds the calibrated p-values of "
        "about 10% of genuinely independent samples (measured: 9.0% normal, 12.0% t(3), 11.0% Pareto(3)), and its "
        "squared-loss arm is near-powerless on the heavy tails this engine targets (median p 0.990 on iid GPD c=0.3). "
        "See dependence_screen_scope: a withheld pair is not evidence of clustering, and a passed screen is not "
        "evidence of independence.",
        "A calibrated goodness-of-fit p-value is conditional on the stated semi-parametric null and on the dependence "
        "screen: it can reject a GPD tail, and failing to reject is not evidence that the tail is GPD. When dependence "
        "is detected, both p-values are withheld rather than reported as if the observations were independent.",
        "Not independent evidence of the 'montecarlo' engine's hist_1session_var/hist_1session_es: that is the empirical "
        "counterpart of this EVT estimate on the same panel, so agreement between them is one line of evidence.",
        "This is UNCONDITIONAL extreme-value theory applied to raw losses (McNeil and Frey, 1999, p.9-10). Their "
        "conditional method first filters the returns with an AR-GARCH model and applies EVT to the standardised "
        "residuals; that GARCH-filtered step is NOT implemented here, so VaR and ES do not respond to current "
        "volatility: after a calm month and after a turbulent one the same sample gives the same number. P020 finds the "
        "unconditional form much less satisfactory for non-iid returns.",
        "A VaR/ES level below 1 - n_u/n (the exceedance probability of the threshold) lies outside what the fitted tail "
        "covers, so it is reported as not estimable with the bound named in that level's note, not extrapolated; a level "
        "exactly at the bound reports the threshold itself.",
        "No investment validation and nothing reaches the ledger.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)",
                "synthetic_verified": "YES (parameter recovery, hand calculations, sign convention, refused moments, "
                                      "threshold sensitivity and dependence controls in tests/unit/test_quant_tails.py)",
                "restricted_historical_tested": "NOT RUN (no SUITABLE_LIMITED panel has been passed through this engine)",
                "production_data_eligible": "NO", "investment_validated": "NO"})


# ----------------------------------------------------------------------------------------------- sign convention
def to_losses(returns) -> np.ndarray:
    """``L = -r``. The right tail of ``L`` is the left tail of ``r``; a non-finite return is refused, not dropped
    silently (the caller decides what to do with a gap)."""
    r = np.asarray(returns, dtype=float).ravel()
    if r.size == 0:
        raise MethodRefused("no returns to convert to losses")
    if not np.all(np.isfinite(r)):
        raise MethodRefused("the return series has a non-finite value; drop or mask it before estimating a tail")
    return -r


def _require_finite(x: np.ndarray, who: str) -> None:
    """The public helpers refuse a non-finite loss instead of returning NaN/inf or silently dropping it (NaN > u is
    False, so a NaN would otherwise vanish from the exceedances while still counting as an observation)."""
    if not np.all(np.isfinite(x)):
        raise MethodRefused(f"{who} needs finite losses but the series has {int(np.sum(~np.isfinite(x)))} non-finite "
                            "value(s) (NaN or inf); drop or mask them before estimating a tail")


# ----------------------------------------------------------------------------------------------- Hill estimator
def hill_estimate(losses, k: int) -> tuple[float, float]:
    """Hill tail index and its IID asymptotic standard error from the ``k`` largest losses.

    ``xi = (1/k) * sum_{i=1..k} log(L_(i) / L_(k+1))``, ``se = xi / sqrt(k)``. The standard error assumes independent
    observations; on dependent returns it under-covers and the caller must report a block-bootstrap interval too.
    """
    arr = np.asarray(losses, dtype=float).ravel()
    _require_finite(arr, "hill_estimate")
    s = np.sort(arr)[::-1]
    if not isinstance(k, (int, np.integer)) or isinstance(k, bool):
        raise ValueError(f"k must be an int or np.integer, got {k!r}")
    if k < 2:
        raise MethodRefused(f"the Hill estimator needs at least 2 tail observations, got k={k}")
    if k >= len(s):
        raise MethodRefused(f"k={k} must be below the number of observations ({len(s)})")
    if not s[k] > 0:
        raise MethodRefused(f"the (k+1)-th largest loss is {s[k]:.6g}: the Hill estimator needs POSITIVE losses. Raise "
                         "threshold_quantile so the threshold sits inside the loss tail, or use a series with losses")
    xi = float(np.mean(np.log(s[:k] / s[k])))
    return xi, float(xi / math.sqrt(k))


def hill_statistic(k: int) -> Callable[[np.ndarray], np.ndarray]:
    """A vectorised Hill estimator for ``bootstrap_ci``: takes an array ``(..., T, 1)``, reduces the last time axis,
    and returns ``(..., 1)``. A resample whose (k+1)-th largest loss is non-positive gives NaN, which the percentile
    interval then ignores rather than inventing a value."""
    def f(a: np.ndarray) -> np.ndarray:
        a2 = np.asarray(a, dtype=float)[..., 0]
        s = np.sort(a2, axis=-1)[..., ::-1]
        if s.shape[-1] <= k:
            raise MethodRefused(f"k={k} must be below the resample length ({s.shape[-1]})")
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = np.mean(np.log(s[..., :k] / s[..., k:k + 1]), axis=-1)
        return np.asarray(xi, dtype=float)[..., None]
    return f


def hill_ci(losses, k: int, *, block_len: float, n_boot: int, level: float, seed: int | None) -> dict[str, Any]:
    """Stationary block-bootstrap percentile interval for the Hill index (dependence-aware; reuses
    ``research.stats.bootstrap_ci`` rather than re-implementing a bootstrap)."""
    if seed is None:
        raise MethodRefused("the block-bootstrap interval needs a seed (pass seed=...); the rest of the engine is "
                         "deterministic but a resampling interval is not")
    ci = bootstrap_ci(np.asarray(losses, dtype=float), hill_statistic(k), block_len=block_len, n_boot=n_boot,
                      level=level, method="stationary", seed=seed)
    return {"ci_low": float(ci.lower), "ci_high": float(ci.upper), "block_len": float(block_len),
            "n_boot": int(n_boot), "level": float(level)}


# ----------------------------------------------------------------------------------------------- generalised Pareto
def _ks_statistic(ex: np.ndarray, shape: float, scale: float) -> float:
    """The KS distance between the exceedances and the fitted GPD. Descriptive only: its null distribution depends on
    the fitted parameters and on how the threshold was chosen, so it is never reported as a naive p-value."""
    return float(sps.kstest(ex, "genpareto", args=(shape, 0.0, scale)).statistic)


def _lag_autocorr(x: np.ndarray, lag: int) -> float:
    z = np.asarray(x, dtype=float)
    z = z - z.mean()
    den = float(np.dot(z, z))
    return float(np.dot(z[:-lag], z[lag:]) / den) if den > 0 else 0.0


def _ljung_box_p(x: np.ndarray, lags: int) -> float | None:
    """Ljung-Box p-value for no autocorrelation up to ``lags`` (chi-square with ``lags`` degrees of freedom)."""
    z = np.asarray(x, dtype=float)
    n = len(z)
    if n <= lags + 1 or not np.ptp(z) > 0:
        return None
    q = n * (n + 2) * sum(_lag_autocorr(z, h) ** 2 / (n - h) for h in range(1, lags + 1))
    return float(sps.chi2.sf(q, lags))


def exceedance_dependence(losses, threshold: float, *, alpha: float = DEPENDENCE_ALPHA,
                          max_lag: int = DEPENDENCE_MAX_LAG) -> dict[str, Any]:
    """A Ljung-Box screen for serial dependence in the exceedance indicator and in the squared losses.

    The GPD fit treats exceedances as independent draws. Volatility clustering makes extreme losses arrive in runs, so
    the screen tests both the indicator ``1{L > u}`` and the squared losses. A non-significant result is NOT evidence of
    independence; it only means this screen found no linear autocorrelation up to ``max_lag``.

    What the two tests cost and what they cannot see - both measured on this host (200 trials per distribution, the
    engine's own functions, no re-implementation; scripts and raw output in the continuation evidence folder) and both
    carried in ``screen_scope`` so no reader has to remember them. Two 5 per cent tests are joined by OR, so the screen
    withholds the p-values of about 10 per cent of genuinely independent samples: 9.0% on iid normal losses, 12.0% on
    iid t(3), 11.0% on exact Pareto(3). And the squared-loss test is weak precisely where this module is used most:
    when the loss distribution has no finite fourth moment (iid GPD c=0.3) the chi-square reference is wrong and its
    p-value piles up near 1 (median 0.990 with 65% above 0.95 over 60 samples), so it fails to detect clustering in
    heavy-tailed data rather than falsely detecting it. It does fire on clustered data - 49/60 hand-built GARCH(1,1)
    samples with t(4) innovations - but identically often at alpha+beta = 0.98 and at 0.50, so what it is reading is
    extremes arriving together, not the persistence parameter the name suggests.
    """
    x = np.asarray(losses, dtype=float).ravel()
    _require_finite(x, "exceedance_dependence")
    ind = (x > threshold).astype(float)
    n, nu = len(x), int(ind.sum())
    rec: dict[str, Any] = {"n": n, "n_exceedances": nu, "max_lag": int(max_lag), "screen_alpha": float(alpha),
                           "lag1_autocorr_exceedance": None, "ljung_box_p_exceedance": None,
                           "ljung_box_p_squared_loss": None, "dependent": False, "status": "SCREENED", "note": "",
                           "screen_scope": SCREEN_SCOPE}
    if nu < MIN_EXCEEDANCES or n - nu < 2 * max_lag:
        rec["status"] = "UNDETERMINED"
        rec["note"] = (f"the dependence screen needs at least {MIN_EXCEEDANCES} exceedances and {2 * max_lag} body "
                       f"observations; this sample has {nu} and {n - nu}")
        return rec
    rec["lag1_autocorr_exceedance"] = _lag_autocorr(ind, 1)
    rec["ljung_box_p_exceedance"] = _ljung_box_p(ind, max_lag)
    rec["ljung_box_p_squared_loss"] = _ljung_box_p((x - x.mean()) ** 2, max_lag)
    hits = [(name, p) for name, p in (("exceedance indicator", rec["ljung_box_p_exceedance"]),
                                      ("squared losses", rec["ljung_box_p_squared_loss"]))
            if p is not None and p < alpha]
    rec["dependent"] = bool(hits)
    rec["note"] = (f"dependence detected at the {alpha:g} Ljung-Box screen on the "
                   + " and ".join(f"{name} (p={p:.4g})" for name, p in hits)
                   + "; the fit assumes independent exceedances, so that assumption is unverified") if hits else \
                  (f"the {alpha:g} Ljung-Box screen found no evidence of dependence up to {max_lag} lags (this does "
                   "not establish independence; a significant result would have withheld the p-values)")
    return rec


def _fixed_threshold_gof(ex: np.ndarray, shape: float, scale: float, n_mc: int, seed: int
                         ) -> tuple[float | None, str]:
    """Refit Monte-Carlo KS p-value at a FIXED threshold, via ``scipy.stats.goodness_of_fit``.

    Each draw is generated from the fitted GPD with ``loc=0`` and refitted (``loc`` held at 0), so the p-value accounts
    for estimating the shape and scale. It does NOT account for having chosen the threshold from the same sample.
    """
    try:
        res = sps.goodness_of_fit(sps.genpareto, ex, known_params={"loc": 0.0},
                                  fit_params={"c": float(shape), "scale": float(scale)},
                                  n_mc_samples=int(n_mc), statistic="ks", random_state=np.random.default_rng(seed))
    except Exception as e:  # noqa: BLE001 - a failed calibration is reported, not hidden
        return None, f"scipy.stats.goodness_of_fit failed ({type(e).__name__}: {e})"
    p = float(res.pvalue)
    if not math.isfinite(p) or not 0.0 <= p <= 1.0:
        return None, f"scipy.stats.goodness_of_fit returned an invalid p-value ({p!r})"
    return p, ""


def _selection_adjusted_gof(losses, threshold: float, shape: float, scale: float, selection: dict[str, Any],
                            n_mc: int, seed: int) -> tuple[float | None, int, str]:
    """Semi-parametric Monte-Carlo p-value that re-selects the threshold with the SAME rule in every draw.

    Null: the observations below the threshold are exchangeable draws from the empirical body, and the excesses over
    the threshold are draws from the fitted GPD. Each draw re-applies the threshold rule (quantile or k), refits the
    GPD above the new threshold and recomputes the KS distance, so the threshold search is part of the null procedure.
    The p-value is conditional on the empirical body and on the fitted tail parameters, and is only valid when the
    exceedances pass the dependence screen.
    """
    x = np.asarray(losses, dtype=float).ravel()
    n = len(x)
    body = x[x <= threshold]
    n_u = int(np.sum(x > threshold))
    mode = selection.get("mode")
    if mode not in ("quantile", "k"):
        return None, 0, f"threshold selection mode {mode!r} is not one of 'quantile', 'k'"
    q = float(selection.get("quantile", 0.95))
    k_tail = int(selection.get("k_tail", 0))
    if mode == "quantile" and not 0 < q < 1:
        return None, 0, f"selection quantile {q} is not strictly between 0 and 1"
    if mode == "k" and not 0 < k_tail < n:
        return None, 0, f"selection k_tail={k_tail} is not strictly between 0 and {n}"
    if len(body) < 2 or n_u < MIN_EXCEEDANCES:
        return None, 0, "the body or the tail is too short to reproduce the threshold rule"
    observed = _ks_statistic(x[x > threshold] - threshold, shape, scale)
    rng = np.random.default_rng(seed)
    stats, failures = [], 0
    for _ in range(int(n_mc)):
        try:
            sim = np.concatenate([rng.choice(body, size=n - n_u, replace=True),
                                  threshold + sps.genpareto.rvs(shape, loc=0.0, scale=scale, size=n_u,
                                                                random_state=rng)])
            rng.shuffle(sim)
            u = float(np.quantile(sim, q)) if mode == "quantile" else float(np.sort(sim)[::-1][k_tail])
            ex = sim[sim > u] - u
            if len(ex) < MIN_EXCEEDANCES or not np.ptp(ex) > 0:
                failures += 1
                continue
            s, _loc, b = sps.genpareto.fit(ex, floc=0)
            if not (math.isfinite(s) and math.isfinite(b) and b > 0):
                failures += 1
                continue
            stats.append(_ks_statistic(ex, s, b))
        except Exception:  # noqa: BLE001 - a draw that cannot be reproduced is counted, not used
            failures += 1
    if len(stats) < max(MIN_CALIBRATION_REPS, int(0.5 * n_mc)):
        return None, len(stats), (f"only {len(stats)} of {n_mc} threshold-reselecting draws produced a usable fit; no "
                                  "selection-adjusted p-value is reported")
    arr = np.asarray(stats, dtype=float)
    p = float((1 + np.sum(arr >= observed)) / (1 + len(arr)))
    return p, len(stats), ("" if failures == 0 else f"{failures} draw(s) had no usable fit and were left out")


def gpd_fit(losses, threshold: float, *, selection: dict[str, Any] | None = None, n_mc: int = 0,
            seed: int | None = None, dependence_alpha: float = DEPENDENCE_ALPHA) -> dict[str, Any]:
    """Generalised Pareto fit to the exceedances over ``threshold`` with ``floc=0``.

    Always returns the descriptive KS distance. With ``n_mc > 0`` and a seed, it also returns calibrated p-values:
    ``ks_pvalue_fixed_threshold`` (``scipy.stats.goodness_of_fit``; accounts for parameter estimation but not threshold
    choice) and, when ``selection`` describes the threshold rule, ``ks_pvalue_selection_adjusted`` (re-selects the
    threshold in every draw). The generic ``ks_pvalue`` is the selection-adjusted one when available, else the
    fixed-threshold one, and ``ks_pvalue_kind`` says which. Both are withheld if the exceedances are serially dependent.
    """
    x = np.asarray(losses, dtype=float).ravel()
    _require_finite(x, "gpd_fit")
    ex = x[x > threshold] - threshold
    if len(ex) < MIN_EXCEEDANCES:
        raise MethodRefused(f"only {len(ex)} losses exceed the threshold {threshold:.6g}: at least {MIN_EXCEEDANCES} are "
                         "needed to fit a generalised Pareto")
    if not np.ptp(ex) > 0:
        raise MethodRefused(f"all {len(ex)} exceedances over {threshold:.6g} are identical: a GPD scale is unidentified")
    if isinstance(n_mc, bool) or not isinstance(n_mc, (int, np.integer)) or n_mc < 0:
        raise ValueError(f"n_mc must be a whole number >= 0, got {n_mc!r}")
    try:
        shape, _loc, scale = sps.genpareto.fit(ex, floc=0)
    except (RuntimeError, ValueError, FloatingPointError) as e:
        raise MethodRefused(f"the generalised Pareto fit failed ({type(e).__name__}: {e}); the tail is too short or too "
                         "discrete at this threshold") from e
    if not (math.isfinite(shape) and math.isfinite(scale) and scale > 0):
        raise MethodRefused(f"the generalised Pareto fit returned a non-finite or non-positive scale ({scale!r}); no tail "
                         "fit is reported")
    dep = exceedance_dependence(x, threshold, alpha=dependence_alpha)
    out: dict[str, Any] = {
        "gof_version": GOF_VERSION, "xi_gpd": float(shape), "beta_gpd": float(scale), "threshold": float(threshold),
        "n_exceedances": int(len(ex)), "n_observations": int(len(x)),
        "ks_statistic": _ks_statistic(ex, shape, scale),
        "ks_statistic_note": ("descriptive KS distance against the fitted GPD; never a naive kstest p-value because the "
                              "null distribution changes when the parameters and threshold are estimated on the same "
                              "sample"),
        "gof_status": "DESCRIPTIVE_ONLY", "gof_n_mc": int(n_mc), "gof_seed": seed,
        "ks_pvalue": None, "ks_pvalue_kind": None,
        "ks_pvalue_fixed_threshold": None, "ks_pvalue_selection_adjusted": None,
        "gof_selection_valid_draws": 0, "gof_note": "", "dependence": dep}
    if n_mc == 0:
        out["gof_note"] = ("no calibrated p-value was requested (gof_n_mc=0): ks_statistic is descriptive and "
                           "ks_pvalue is withheld")
        return out
    if seed is None:
        raise MethodRefused("a calibrated GPD goodness-of-fit p-value needs a seed (pass seed=...): its Monte-Carlo "
                            "null is a resampling estimate and must be reproducible")
    if dep["status"] == "UNDETERMINED" or dep["dependent"]:
        out["gof_status"] = "WITHHELD_DEPENDENT" if dep["dependent"] else "WITHHELD_DEPENDENCE_UNDETERMINED"
        out["gof_note"] = "inferential p-values withheld: " + dep["note"]
        return out
    p_fixed, why_fixed = _fixed_threshold_gof(ex, shape, scale, n_mc, seed)
    p_sel: float | None = None
    n_sel, why_sel = 0, ("no threshold rule was supplied, so the fixed-threshold p-value cannot account for choosing "
                         "the threshold from the same data")
    if selection is not None:
        p_sel, n_sel, why_sel = _selection_adjusted_gof(x, threshold, shape, scale, selection, n_mc, seed)
    out.update(ks_pvalue_fixed_threshold=p_fixed, ks_pvalue_selection_adjusted=p_sel,
               gof_selection_valid_draws=int(n_sel))
    if p_sel is not None:
        out.update(gof_status="SELECTION_ADJUSTED", ks_pvalue=p_sel, ks_pvalue_kind="selection_adjusted")
    elif p_fixed is not None:
        out.update(gof_status="FIXED_THRESHOLD_ONLY", ks_pvalue=p_fixed, ks_pvalue_kind="fixed_threshold")
    else:
        out["gof_status"] = "CALIBRATION_FAILED"
    notes = ["ks_pvalue_fixed_threshold: scipy.stats.goodness_of_fit re-estimates the parameters in every draw with "
             "loc fixed at 0; it does NOT account for choosing the threshold on the same data"]
    if selection is not None:
        notes.append("ks_pvalue_selection_adjusted: every draw re-selects the threshold by the same rule from an "
                     "empirical body plus a fitted GPD tail, so threshold choice is part of the null procedure")
    notes.append("both p-values are drawn from the same seed, so they are correlated reproductions of one null rather "
                 "than two independent confirmations")
    if why_fixed:
        notes.append(f"fixed-threshold calibration: {why_fixed}")
    if why_sel:
        notes.append(f"selection-adjusted calibration: {why_sel}")
    notes.append(dep["note"])
    out["gof_note"] = "; ".join(notes)
    return out


# ----------------------------------------------------------------------------------------------- VaR and ES
def var_gpd(xi: float, beta: float, threshold: float, n: int, n_exceedances: int, level: float) -> float:
    """Loss VaR at ``level`` from a GPD tail: ``u + (beta/xi) * ((n/n_u (1-level))^(-xi) - 1)``, with the ``xi = 0``
    exponential limit ``u - beta*log(n/n_u (1-level))``."""
    if not 0 < level < 1:
        raise ValueError(f"the VaR level must be strictly between 0 and 1, got {level!r}")
    if n <= 0 or n_exceedances <= 0 or n_exceedances > n:
        raise ValueError(f"n and n_exceedances must satisfy 0 < n_exceedances <= n, got n={n!r}, "
                         f"n_exceedances={n_exceedances!r}")
    if not beta > 0:
        raise MethodRefused(f"the GPD scale must be positive, got {beta}")
    tail_prob = (n / n_exceedances) * (1.0 - level)
    if tail_prob <= 0:
        raise MethodRefused(f"level {level} is beyond the fitted tail (tail probability {tail_prob:.3g})")
    if tail_prob > 1.0 + BOUND_TOLERANCE:
        raise MethodRefused(f"level {level:g} is below the validity bound 1 - n_u/n = {1.0 - n_exceedances / n:.4g}: the "
                            "fitted tail only covers levels beyond the threshold's exceedance probability, so VaR and ES "
                            "are not estimable there. Choose a level at or above the bound, or lower the threshold "
                            "(threshold_quantile / k_tail)")
    if tail_prob > 1.0:                      # on the bound within float error: P020 eq. (10) reduces to u (S4b convention)
        return float(threshold)
    if abs(xi) < 1e-12:
        return float(threshold - beta * math.log(tail_prob))
    return float(threshold + (beta / xi) * (tail_prob ** (-xi) - 1.0))


def expected_shortfall_gpd(var: float, xi: float, beta: float, threshold: float) -> float:
    """Closed-form GPD Expected Shortfall ``ES = VaR/(1-xi) + (beta - xi*u)/(1-xi)``.

    Refused for ``xi >= 1``: the mean of the fitted tail is then infinite (or undefined), so there is no finite ES and
    returning one would be a fabrication. Also refused for ``var <= 0``, which is not a loss.
    """
    if not math.isfinite(xi) or not math.isfinite(beta) or not math.isfinite(var) or not math.isfinite(threshold):
        raise MethodRefused("ES needs finite inputs")
    if xi >= 1.0:
        raise MethodRefused(f"Expected Shortfall is undefined: the fitted tail index xi={xi:.4f} >= 1, so the mean of the "
                         "fitted tail is infinite. Report xi >= 1 as a refusal, not a finite ES")
    if var <= 0:
        raise MethodRefused(f"the VaR is {var:.6g}, which is not a loss; ES is not defined here")
    return float(var / (1.0 - xi) + (beta - xi * threshold) / (1.0 - xi))


def var_es_table(xi: float, beta: float, threshold: float, n: int, n_exceedances: int, levels: list[float],
                 method: str = "gpd") -> pd.DataFrame:
    """One row per level: ``level, var, es, method, note``. An undefined ES is a row with ``es=None`` and the reason."""
    rows = []
    for lv in levels:
        try:
            v = var_gpd(xi, beta, threshold, n, n_exceedances, lv)
        except ValueError as e:
            rows.append({"level": float(lv), "var": None, "es": None, "method": method, "note": f"VaR refused: {e}"})
            continue
        try:
            es = expected_shortfall_gpd(v, xi, beta, threshold)
            note = ""
        except ValueError as e:
            es, note = None, str(e)
        rows.append({"level": float(lv), "var": v, "es": es, "method": method, "note": note})
    return pd.DataFrame(rows, columns=["level", "var", "es", "method", "note"])


# ----------------------------------------------------------------------------------------------- threshold choice
def threshold_from_mode(losses, mode: str, threshold_quantile: float, k_tail: int) -> tuple[float, int]:
    """``(threshold, k)`` from the chosen rule, with ``k`` recomputed as the number of losses strictly above the
    threshold so that the Hill estimator and the GPD exceedance set are always the same set of observations."""
    x = np.asarray(losses, dtype=float).ravel()
    if mode == "quantile":
        u = float(np.quantile(x, threshold_quantile))
    elif mode == "k":
        if k_tail >= len(x):
            raise MethodRefused(f"k_tail={k_tail} must be below the number of observations ({len(x)})")
        u = float(np.sort(x)[::-1][k_tail])
    else:
        raise ValueError(f"threshold_mode must be 'quantile' or 'k', got {mode!r}")
    k = int(np.sum(x > u))
    if k < max(2, MIN_EXCEEDANCES):
        raise MethodRefused(f"the threshold {u:.6g} leaves only {k} losses above it: at least "
                         f"{max(2, MIN_EXCEEDANCES)} are needed (lower the threshold or lengthen the sample)")
    if k >= len(x):
        raise MethodRefused("the threshold leaves every observation in the tail; no body is left")
    return u, k


def hill_anchor(losses, k: int) -> float:
    """The loss the Hill estimator actually divides by: ``L_(k+1)``, the ``(k+1)``-th largest.

    Hill is defined at an order statistic, not at an arbitrary quantile, so this is its operating point. In
    ``threshold_mode="k"`` it is exactly the GPD threshold; in ``"quantile"`` mode it is at or below it, which is why
    the engine reports both numbers instead of claiming one shared threshold."""
    s = np.sort(np.asarray(losses, dtype=float).ravel())[::-1]
    if not 1 <= k < len(s):
        raise MethodRefused(f"the anchor needs 1 <= k < the number of observations, got k={k} and n={len(s)}")
    return float(s[k])


def k_grid(n: int, points: int) -> list[int]:
    """A log-spaced grid of tail counts from 1% to 25% of the sample, at least 10 and always below ``n``."""
    if n < 40:
        raise MethodRefused(f"{n} observations is too few for a threshold-sensitivity path")
    lo = max(10, int(math.ceil(0.01 * n)))
    hi = max(lo + 1, int(math.floor(0.25 * n)))
    hi = min(hi, n - 1)
    if hi <= lo:
        return [lo]
    ks = np.unique(np.round(np.geomspace(lo, hi, points)).astype(int))
    return [int(k) for k in ks if 2 <= k < n]


def hill_path(losses, ks: list[int], *, block_len: float, n_boot: int, level: float, seed: int | None) -> pd.DataFrame:
    """The threshold-sensitivity table: for each ``k``, the threshold (the ``(k+1)``-th largest loss), the Hill index,
    its IID standard error and the block-bootstrap interval. A row whose bootstrap is degenerate keeps its IID columns
    and leaves the interval empty, with the reason in ``note``."""
    x = np.asarray(losses, dtype=float).ravel()
    _require_finite(x, "hill_path")
    s = np.sort(x)[::-1]
    rows = []
    for k in ks:
        rec: dict[str, Any] = {"k": int(k), "threshold": float(s[k]), "xi": None, "se_iid": None, "ci_low": None,
                               "ci_high": None, "ci_level": float(level), "note": ""}
        try:
            rec["xi"], rec["se_iid"] = hill_estimate(x, k)
        except ValueError as e:
            rec["note"] = f"Hill refused: {e}"
            rows.append(rec)
            continue
        try:
            rec.update(hill_ci(x, k, block_len=block_len, n_boot=n_boot, level=level, seed=seed))
        except (ValueError, IndexError) as e:
            rec["note"] = f"bootstrap refused: {e}"
        rows.append(rec)
    return pd.DataFrame(rows, columns=["k", "threshold", "xi", "se_iid", "ci_low", "ci_high", "ci_level", "note"])


# ----------------------------------------------------------------------------------------------- the panel path
def portfolio_returns(panel: ResearchPanel) -> tuple[pd.Series, int]:
    """Equal-weighted portfolio return per session over the rows where EVERY security has a usable return (rows with a
    gap or a withheld return are dropped and counted, never filled)."""
    r = panel.returns().iloc[1:]                    # the first row has no return
    if r.empty:
        raise MethodRefused("the panel has no return sessions (it needs at least two sessions)")
    ok = r.notna().all(axis=1)
    dropped = int((~ok).sum())
    if int(ok.sum()) == 0:
        raise MethodRefused("no session has a usable return for every security (gaps or withheld returns throughout)")
    return r[ok].mean(axis=1), dropped


def by_security(panel: ResearchPanel, p: dict[str, Any], seed: int | None) -> pd.DataFrame:
    """The same two estimates per security, so the portfolio figure can be compared with its parts. A security that
    cannot be estimated carries its reason instead of a number."""
    rows = []
    for sec in panel.securities:
        rec: dict[str, Any] = {"security": sec, "n_obs": 0, "xi_hill": None, "xi_hill_se_iid": None, "xi_gpd": None,
                               "n_exceedances": None, "ks_statistic": None, "gof_status": None, "note": ""}
        r = panel.returns()[sec].dropna()
        rec["n_obs"] = int(len(r))
        try:
            if len(r) < p["min_obs"]:
                raise MethodRefused(f"only {len(r)} usable returns; min_obs is {p['min_obs']}")
            losses = to_losses(r.to_numpy(dtype=float))
            u, k = threshold_from_mode(losses, p["threshold_mode"], p["threshold_quantile"], p["k_tail"])
            rec["xi_hill"], rec["xi_hill_se_iid"] = hill_estimate(losses, k)
            # per-security rows are descriptive: one calibrated Monte-Carlo per security is not requested here
            f = gpd_fit(losses, u, n_mc=0)
            rec["xi_gpd"], rec["n_exceedances"] = f["xi_gpd"], f["n_exceedances"]
            rec["ks_statistic"], rec["gof_status"] = f["ks_statistic"], f["gof_status"]
        except ValueError as e:
            rec["note"] = str(e)
        rows.append(rec)
    return pd.DataFrame(rows)


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions) -> EngineResult:
    if seed is None:
        raise MethodRefused("the tails engine needs a seed: its block-bootstrap interval is a resampling estimate and must "
                         "be reproducible")
    if not p["var_levels"]:
        raise MethodRefused("var_levels is empty: at least one loss level is needed for the VaR/ES table")
    port, dropped = portfolio_returns(panel)
    n = len(port)
    if n < p["min_obs"]:
        raise MethodRefused(f"only {n} usable portfolio returns; min_obs is {p['min_obs']} (lengthen the panel or lower "
                         "min_obs)")
    losses = to_losses(port.to_numpy(dtype=float))
    u, k = threshold_from_mode(losses, p["threshold_mode"], p["threshold_quantile"], p["k_tail"])
    xi_hill, se_iid = hill_estimate(losses, k)
    selection = ({"mode": "quantile", "quantile": float(p["threshold_quantile"])} if p["threshold_mode"] == "quantile"
                 else {"mode": "k", "k_tail": int(p["k_tail"])})
    fit = gpd_fit(losses, u, selection=selection, n_mc=int(p["gof_n_mc"]), seed=seed)
    # A structural invariant, not a data condition: threshold_from_mode sets k = sum(x > u) and gpd_fit counts
    # len(x[x > u]) on the same array with the same strict predicate, so the two cannot differ on this path. It is
    # checked because the set-identity is what makes xi_hill and xi_gpd comparable: if a future change lets a caller
    # bring its own k, breaking that silently would compare two different tails and still print one number.
    if fit["n_exceedances"] != k:
        raise MethodRefused(f"the Hill tail count ({k}) and the GPD exceedance count ({fit['n_exceedances']}) differ "
                            "although both are computed from the same predicate on the same array: this engine's own "
                            "construction has changed, and the two estimates would no longer describe one set of "
                            "observations")
    ci = hill_ci(losses, k, block_len=p["block_len"], n_boot=p["n_boot"], level=p["ci_level"], seed=seed)
    table = var_es_table(fit["xi_gpd"], fit["beta_gpd"], u, n, fit["n_exceedances"], list(p["var_levels"]))
    path = hill_path(losses, k_grid(n, p["k_grid_points"]), block_len=p["block_len"], n_boot=p["n_boot"],
                     level=p["ci_level"], seed=seed)
    if table["var"].isna().all():
        # Whole-run refusal (director rule, T-030): valid levels are kept, but when NO requested level lies on or beyond
        # the validity bound there is nothing to report and the reason must not hide in an artifact note.
        raise MethodRefused(f"no requested VaR/ES level is estimable: the levels {[float(v) for v in p['var_levels']]} all "
                            f"lie below the validity bound 1 - n_u/n = {1.0 - fit['n_exceedances'] / n:.4g} (n_u="
                            f"{fit['n_exceedances']}, n={n}). Request a level at or above the bound, or lower "
                            "threshold_quantile / raise k_tail")

    def at(level: float, col: str) -> float | None:
        row = table[np.isclose(table["level"], level)]
        if row.empty:
            return None
        v = row[col].iloc[0]
        return None if v is None or (isinstance(v, float) and not math.isfinite(v)) else float(v)

    xi_ge_1 = bool(fit["xi_gpd"] >= 1.0)
    # Only a real ES refusal (a level whose VaR exists but whose ES does not, e.g. xi >= 1) belongs under the ES label; a
    # level refused for lying below the validity bound keeps its reason in its own note.
    es_note = next((str(r["note"]) for _, r in table.iterrows()
                    if r["note"] and pd.notna(r["var"]) and pd.isna(r["es"])), "")
    z = float(sps.norm.ppf(0.5 + 0.5 * p["ci_level"]))          # the normal quantile of the stated level
    iid_vs_boot = (f"the IID interval [{xi_hill - z * se_iid:.4f}, {xi_hill + z * se_iid:.4f}] assumes independent "
                   "observations and under-covers on dependent returns; the block-bootstrap interval "
                   f"[{ci['ci_low']:.4f}, {ci['ci_high']:.4f}] is the dependence-aware one")
    summary = {"convention": CONVENTION, "series_label": "equal-weighted portfolio (rows with every security usable)",
               "n_obs": int(n), "rows_dropped_gap_or_mask": dropped,
               "threshold_mode": p["threshold_mode"], "threshold": float(u),
               "hill_anchor": hill_anchor(losses, k),
               "hill_anchor_is_threshold": bool(hill_anchor(losses, k) == float(u)),
               "threshold_quantile": p["threshold_quantile"], "k_used": int(k),
               "xi_hill": float(xi_hill), "xi_hill_se_iid": float(se_iid),
               "xi_hill_ci_low": ci["ci_low"], "xi_hill_ci_high": ci["ci_high"], "ci_level": p["ci_level"],
               "block_len": p["block_len"], "n_boot": p["n_boot"],
               "xi_gpd": float(fit["xi_gpd"]), "beta_gpd": float(fit["beta_gpd"]),
               "n_exceedances": int(fit["n_exceedances"]),
               "ks_statistic": fit["ks_statistic"], "gof_status": fit["gof_status"],
               "ks_pvalue": fit["ks_pvalue"], "ks_pvalue_kind": fit["ks_pvalue_kind"],
               "ks_pvalue_fixed_threshold": fit["ks_pvalue_fixed_threshold"],
               "ks_pvalue_selection_adjusted": fit["ks_pvalue_selection_adjusted"],
               "gof_n_mc": fit["gof_n_mc"], "gof_selection_valid_draws": fit["gof_selection_valid_draws"],
               "gof_note": fit["gof_note"],
               "exceedances_dependent": fit["dependence"]["dependent"],
               "dependence_screen_status": fit["dependence"]["status"],
               "dependence_ljung_box_p_exceedance": fit["dependence"]["ljung_box_p_exceedance"],
               "dependence_ljung_box_p_squared_loss": fit["dependence"]["ljung_box_p_squared_loss"],
               "dependence_screen_alpha": fit["dependence"]["screen_alpha"],
               "dependence_screen_scope": fit["dependence"]["screen_scope"],
               "xi_hill_bias_scope": HILL_BIAS_SCOPE,
               "var_95": at(0.95, "var"), "es_95": at(0.95, "es"),
               "var_99": at(0.99, "var"), "es_99": at(0.99, "es"),
               "xi_ge_1": xi_ge_1, "es_refused_reason": es_note or None,
               "uncertainty_note": iid_vs_boot,
               "hill_path_k_min": int(path["k"].min()), "hill_path_k_max": int(path["k"].max())}
    return EngineResult(summary, {"hill_path": path, "tail_fit": fit, "var_es": table,
                                  "tail_by_security": by_security(panel, p, seed),
                                  "portfolio_losses_summary": {"mean_loss": float(np.mean(losses)),
                                                               "max_loss": float(np.max(losses)),
                                                               "sd_loss": float(np.std(losses, ddof=1))}})


__all__ = ["SPEC", "run", "to_losses", "hill_estimate", "hill_statistic", "hill_ci", "gpd_fit", "var_gpd",
           "expected_shortfall_gpd", "var_es_table", "threshold_from_mode", "hill_anchor", "k_grid", "hill_path",
           "portfolio_returns",
           "by_security", "exceedance_dependence", "CONVENTION", "MIN_EXCEEDANCES", "DEPENDENCE_ALPHA",
           "DEPENDENCE_MAX_LAG", "MIN_CALIBRATION_REPS", "SCREEN_SCOPE", "HILL_BIAS_SCOPE",
           "GOF_VERSION", "VERSION"]
