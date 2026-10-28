"""Enhanced Portfolio Optimization (catalogue QR-B09): the simple form follows Pedersen, Babu & Levine (2021); the
anchored form is an AQR-lab anchor-plus-budget-tilt construction, not the Pedersen-Babu-Levine anchored EPO.

Version history
---------------
* ``epo/5`` (T-011): the out-of-sample figures are measured from the capital before the entry trade (frontier
  ``efficient-frontier/3``), so the entry cost is inside every ``oos_*`` figure. EPO arithmetic is unchanged.
* ``epo/4`` (T-006): an upstream ``covariance_cleaned`` is used only when its provenance proves it was estimated on the
  same panel and no later than this engine's own last training session; otherwise the run is REFUSED. Accepted runs
  record ``upstream_provenance`` and ``upstream_window_verified: true``; ``upstream_window_unknown`` is gone (T-004 F-4).
* ``epo/3`` (T-005): the budget normalisation is refused when it implies non-positive risk aversion (``s <= 0``) or a
  gross exposure above ``GROSS_EXPOSURE_LIMIT`` (AQR policy, see below); the unused anchor is no longer evaluated in the
  simple form; the anchored form is relabelled as an AQR construction. Records saved under ``epo/2`` are unchanged.
* ``epo/2``: earlier behaviour (OPTIMAL weights for ``s < 0`` and for a near-zero ``s``, T-004 findings F-1, F-2, F-6).

The problem
-----------
Mean-variance weights ``w ∝ Sigma^-1 mu`` are extremely sensitive to estimation error in ``mu``: a signal-to-noise ratio
of a few percent on the means makes the inverse covariance amplify noise into extreme, unstable positions. EPO keeps
the mean-variance structure and shrinks *both* inputs towards a neutral target, which is a form of the James-Stein /
Ledoit-Wolf logic applied to the portfolio problem rather than only to the covariance.

The formulation, written out so a reader can check it
-----------------------------------------------------
Let ``mu`` be the annualised expected returns and ``Sigma`` the annualised covariance, both estimated on the training
rows only. With two shrinkage intensities ``phi, omega in [0, 1]``:

    (1) signal shrinkage        mu_s      = (1 - phi) * mu
    (2) covariance shrinkage    Sigma_s   = (1 - omega) * Sigma + omega * diag(Sigma)

``phi = 1`` removes the signal entirely; ``phi = 0`` keeps it. ``omega = 0`` keeps the full covariance; ``omega = 1``
keeps only its diagonal, i.e. treats the assets as uncorrelated.

    (3) simple EPO              w ∝ Sigma_s^-1 mu_s,  normalised so that sum(w) = 1
    (4) AQR anchored form       w = w_anchor + (1/gamma) * Sigma_s^-1 mu_s
                                with gamma solved from sum(w) = 1:
                                    gamma = sum(Sigma_s^-1 mu_s) / (1 - sum(w_anchor))

(3) matches the CRAN ``epo`` reference simple-EPO direction whenever ``s = sum(Sigma_s^-1 mu_s) > 0`` (T-004 tests
H1-H3 and R1; the paper text itself was not read, so conformance to the paper is not claimed). (4) is **an AQR-lab
construction (anchor plus budget tilt), not the Pedersen-Babu-Levine anchored EPO**: the published anchored form has
reference endpoints (no shrinkage gives mean-variance, full shrinkage gives the anchor) that (4) does not have, and no
claim of conformance to it is made (T-004 F-3, T-005 D-2; the summary says so with
``published_method_conformance``). In (4) the anchor is what you would hold without a view, and the tilt is the
mean-variance direction scaled to whatever budget the anchor leaves. Its limiting case is exact and worth stating:
**when the anchor is already fully invested (sum(w_anchor) = 1) the budget constraint admits no tilt at all, so
gamma is infinite and the anchored weights equal the anchor exactly.** This module returns the anchor unchanged in
that case (``gamma: None``) rather than a numerical tilt of size 1e-17. A non-degenerate anchor-plus-budget-tilt
portfolio therefore needs an anchor that is *not* fully invested, which is what the ``anchor_cash`` parameter exposes. The other
degenerate corner is ``phi = 1`` with an under-invested anchor: the signal is exactly zero, so there is no tilt to
complete the anchor to a fully invested portfolio, and this module reports DEGENERATE with that reason rather than
recording the sum check as an infeasible constraint set.

What ``phi`` does, and does not, do under a budget normalisation
----------------------------------------------------------------
``mu_s = (1 - phi) * mu`` is a positive scalar multiple of ``mu``. Both (3) and (4) divide by a scale that carries
the same factor - ``sum(Sigma_s^-1 mu_s)`` in (3), and ``gamma = sum(Sigma_s^-1 mu_s) / (1 - sum(w_anchor))`` in (4)
- so ``(1 - phi)`` cancels and **the weights are invariant to phi** for every ``phi < 1``:

    (3)  (1-phi) Sigma_s^-1 mu / sum((1-phi) Sigma_s^-1 mu) = Sigma_s^-1 mu / sum(Sigma_s^-1 mu)
    (4)  w_anchor + Sigma_s^-1 (1-phi) mu * (1 - sum w_anchor) / sum(Sigma_s^-1 (1-phi) mu)   [same cancellation]

``phi`` therefore bites only at ``phi = 1``, where the signal is *exactly* zero rather than merely scaled, and the
simple form has no solution. This is a property of pinning gamma by ``sum(w) = 1``, which is the form specified for
this engine. A formulation that held gamma fixed as a stated risk aversion, rather than solving it from the budget,
would let phi scale the tilt; this engine does not do that (whether the published method does is not claimed here).
The engine says so in the summary (``phi_cancels_under_budget_normalisation: true``) and the
``signal_shrinkage_path`` artifact carries ``signal_l1 = ||Sigma_s^-1 mu_s||_1``, which *does* shrink with phi, next to
weights that do not. A reader comparing flat phi-curves against another EPO implementation would otherwise conclude
this engine is broken.

Sign and leverage of the budget normalisation (epo/3)
-----------------------------------------------------
Write ``tilt = Sigma_s^-1 mu_s`` and ``s = sum(tilt)``. The normalised tangency ``tilt / s`` is the budget-constrained
mean-variance solution ``w_gmv + (1/g)(tilt - s w_gmv)`` with risk aversion ``g = s`` (the anchored form has
``gamma = s / (1 - sum(w_anchor))``). It is a positive-risk-aversion solution **only when ``s > 0``**: when ``s < 0``
it is a utility minimum that tilts against the signal, and as ``s -> 0+`` the weights grow without bound. The engine
therefore refuses, in this order, and returns no weights:

1. ``s <= 0`` (gamma <= 0 in the anchored form): DEGENERATE, ``refusal_rule = "non_positive_normalisation"``;
2. a non-finite tilt, sum or weight vector: UNDEFINED;
3. ``sum|w| > GROSS_EXPOSURE_LIMIT``: DEGENERATE, ``refusal_rule = "gross_exposure_limit"``.

``GROSS_EXPOSURE_LIMIT = 10.0`` is an **AQR policy** (owner decision, 2026-10-28), not a mathematical result. It is
exact and inclusive (exactly 10 is accepted, there is no tolerance band) and is applied to the unconstrained weights
before the long-only and cap projections. Because ``|s| <= 1e-12 * sum|tilt|`` implies ``sum|w| >= 1e12``, this rule
subsumes the earlier absolute ``DEGENERATE_TOL`` test (T-004 F-8) and is scale invariant. An anchored form whose anchor
is already fully invested uses no tilt and returns the anchor, so no sign question arises.

Consequence of the policy: a training window whose shrunk minimum-variance portfolio has a non-positive expected return
(so ``s <= 0``), or whose normalised tilt needs gross exposure above 10, yields NO EPO weights (status DEGENERATE). This
is common on falling or noisy windows (about 35% of random synthetic draws in the T-005 review probe); the comparison
set (equal weight, inverse volatility, minimum variance, maximum Sharpe) is still reported.

Long only is an extension, not the paper
----------------------------------------
The paper's solutions are unconstrained and can short. The lab has no shorting, so when ``long_only`` is set the
negative weights are clipped to zero and the remainder is renormalised; when ``max_weight`` binds, the excess is
capped and redistributed pro rata among the uncapped names (water-filling). Both are **projections of the EPO
solution onto the feasible set, not the solution of the constrained optimisation problem**, and the summary says so
with ``constrained_extension: true``. The in-sample figures of the constrained weights are reported next to the
unconstrained ones so the cost of the constraint is visible rather than implied.

What is and is not claimed
--------------------------
* ``mu`` and ``Sigma`` are training-only (the first ``train_fraction`` of sessions); the shrinkage paths are
  **in-sample diagnostics** and are labelled as such, never presented as performance.
* ``Sigma`` comes from ``mode`` (sample, Ledoit-Wolf or the Marchenko-Pastur cleaned estimate of
  ``egxlab.quant.covariance``) or, when a study supplies the ``covariance_cleaned`` port, from that upstream output.
  The summary records which with ``covariance_source: "own" | "upstream"``. On rank-deficient training rows
  PyPortfolioOpt replaces a covariance that fails its PSD check with a spectrally corrected one (the same caveat the
  covariance engine documents): the "sample" label then denotes that amended matrix, which is why the shrunk
  covariance's condition number is recorded and a value above ``COND_MAX`` is reported ``UNDEFINED``. Without that
  guard ``np.linalg.solve`` does not raise on a merely near-singular matrix - on a 4-asset fixture with assets
  ``C = A + B`` and condition 1.4e16 it returned a weight of 22.3 and the engine called it OPTIMAL.
* Out-of-sample figures are after modeled fees and ASSUMED spread/slippage on the panel's own data, and are not
  investment validation.
* An upstream covariance must prove its information timing. A study passes, with the port, the producer's provenance
  (experiment id, engine, version, panel digest, first and last estimation session, row count). This engine accepts
  the covariance only if the panel digest equals its own and ``estimation_last_session`` is no later than its own last
  training session; a covariance with no provenance, another panel, or a longer window (one that saw this engine's test
  rows) is REFUSED. The accepted provenance is recorded as ``upstream_provenance`` with
  ``upstream_window_verified: true``. The provenance carries ``artifact_digest``, the workbench digest of the exact
  matrix handed over; a matrix whose digest differs (or a provenance without one) is REFUSED, so the stated window
  cannot be paired with another matrix. The provenance is read from the producer's stored record by the study; a
  caller of ``run_experiment`` that supplies a self-consistent provenance by hand still asserts the window itself,
  which the check cannot re-derive.

This module is deterministic: it draws no random numbers and ignores ``seed`` (recorded, not used).

Refusal classification
----------------------
A ``MethodRefused`` (recorded as REFUSED) is the method declining because of the *inputs it was given*: an asset with
zero volatility under the inverse-volatility anchor, a non-finite expected return or covariance, too few test
sessions, too few complete training rows for the covariance (the guard in ``frontier.estimate``, shared with the
frontier and covariance engines), an upstream covariance fitted on a different universe. An EPO solution that simply
cannot be formed - a
singular shrunk covariance (``UNDEFINED``), an exactly zero signal or a refused normalisation (``DEGENERATE``, see
above), or a constraint set that cannot be
satisfied such as ``max_weight * n < 1`` (``INFEASIBLE``) - is **not** an exception: it is reported in the summary as
``status`` and ``reason``, the record is written SUCCEEDED, and the comparison set (equal weight, inverse volatility,
minimum variance, maximum Sharpe) is still produced so a reader can see what the listed alternatives would have done.
Nothing in that case claims an EPO portfolio: there is no ``epo`` column and no ``oos_*`` figure. A plain
``ValueError`` (recorded as FAILED) stays where the call itself violates this module's contract - an unknown anchor or
estimator name, a covariance whose shape does not match the expected returns, an upstream port that is not a table or
not symmetric - so a wiring or programming error is never filed as a domain refusal.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant import covariance as CV
from egxlab.quant import frontier as FR
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, _upstream_digest, register

VERSION = "epo/5"
PPY = 252
ANCHORS = ("equal_weight", "inverse_volatility")
MODES = ("sample", "ledoit_wolf", "marchenko_pastur")
GROSS_EXPOSURE_LIMIT = 10.0         # AQR policy (not a theorem): sum|w| of the unconstrained weights, exact and inclusive
CONFORMANCE = ("simple form: matches the CRAN epo reference simple-EPO direction when sum(Sigma_s^-1 mu_s) > 0 "
               "(T-004 tests H1-H3, R1); the paper text itself was not read, so conformance to the paper is not "
               "claimed. anchored form: an AQR anchor-plus-budget-tilt construction; conformance to the published "
               "anchored EPO is not claimed.")
COND_MAX = 1e12                     # beyond this the inverse amplifies rounding by >1e12: the weights are noise

SPEC = EngineSpec(
    name="epo", version=VERSION,
    title="Enhanced Portfolio Optimization (simple form after Pedersen-Babu-Levine; anchored form is an AQR construction)",
    summary=("Mean-variance weights with the signal shrunk by phi and the covariance shrunk towards its diagonal by "
             "omega: the simple form follows Pedersen-Babu-Levine; the anchored form is an AQR-lab anchor-plus-budget-"
             "tilt construction, not the Pedersen-Babu-Levine anchored EPO. A normalisation that implies non-positive "
             "risk aversion or a gross exposure above the AQR policy limit of 10 is refused. A labelled long-only "
             "extension is available; both shrinkage paths are in-sample diagnostics and the weights are compared "
             "with equal weight, inverse volatility, minimum variance and the un-shrunk maximum-Sharpe portfolio out "
             "of sample after costs."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("phi", "float", 0.5, "signal shrinkage (1 - phi) applied to the expected returns", 0.0, 1.0),
        ParamSpec("omega", "float", 0.5, "covariance shrinkage towards diag(Sigma)", 0.0, 1.0),
        ParamSpec("anchored", "bool", False, "use the AQR anchor-plus-budget-tilt construction instead of the simple "
                                             "form (not the Pedersen-Babu-Levine anchored EPO)"),
        ParamSpec("anchor", "choice", "equal_weight", "the anchor portfolio of the AQR anchored construction",
                  choices=ANCHORS),
        ParamSpec("anchor_cash", "float", 0.0, "cash share of the anchor in the AQR anchored construction (0 = fully "
                                               "invested: the tilt is then zero)", 0.0, 0.99),
        ParamSpec("long_only", "bool", True, "clip negatives and renormalise (a constrained extension)"),
        ParamSpec("mode", "choice", "sample", "own covariance estimator (ignored when upstream supplies one)",
                  choices=MODES),
        ParamSpec("max_weight", "float", 1.0, "maximum weight per asset in the risky sleeve (concentration)", 0.01, 1.0),
        ParamSpec("cash_weight", "float", 0.0, "fixed cash sleeve", 0.0, 0.99),
        ParamSpec("train_fraction", "float", 0.6, "share of sessions used for estimation", 0.2, 0.9),
        ParamSpec("n_grid", "int", 11, "points on each shrinkage path", 3, 51),
        ParamSpec("rebalance_every", "int", 20, "out-of-sample rebalancing interval (sessions)", 1, 250),
        ParamSpec("initial_value", "float", 1_000_000.0, "out-of-sample starting value (EGP)", 1_000.0, 1e10),
    ),
    uses_costs=True, min_assets=2,
    limitations=(
        "The anchored form is an AQR-lab anchor-plus-budget-tilt construction, not the Pedersen-Babu-Levine anchored "
        "EPO: it lacks the published form's reference endpoints and conformance to the published method is not claimed "
        "(T-004 F-3). The simple form matches the CRAN epo reference simple-EPO direction when its normalisation sum is "
        "positive (T-004 tests H1-H3, R1); the paper text itself was not read.",
        "Under the AQR exposure and sign policy, a training window whose shrunk minimum-variance portfolio has a "
        "non-positive expected return (or whose normalised tilt needs gross exposure above 10) yields no EPO weights "
        "(status DEGENERATE). This is common on falling or noisy windows (about 35% of random synthetic draws in the "
        "T-005 review probe); the comparison set is still reported.",
        "A normalisation sum s = 1'Sigma_s^-1 mu_s that is zero or negative (non-positive risk aversion, so the tilt "
        "would point against the signal) is refused as DEGENERATE. A gross exposure sum|w| above 10, checked on the "
        "unconstrained weights before any long-only or cap projection, is also refused. The limit of 10 is an AQR "
        "policy, not a mathematical result; it is exact and inclusive.",
        "The long-only and concentration results are projections of the EPO solution onto the feasible set, not the "
        "solution of the constrained optimisation problem; the summary marks them constrained_extension: true.",
        "phi and omega are stated parameters, not estimated from the data: no cross-validation chooses them here, and "
        "the shrinkage paths are in-sample diagnostics rather than evidence about out-of-sample performance. Under "
        "the budget normalisation this engine implements, phi cancels out of both forms (see the module docstring), "
        "so its only observable effect is the phi = 1 degeneracy.",
        "Increasing omega moves the weights towards the diagonal-covariance solution, but that is an observed "
        "property of well-conditioned cases, not a theorem: on 200 4-asset cases drawn as Sigma = A A^T / 4 + 1e-6 I "
        "and mu ~ N(0.15, 0.08^2), an 11-point omega path failed to be monotone (L1 distance to the omega = 1 "
        "solution) 3 times without the long-only projection and 20 times with it. The engine does not claim it.",
        "The expected returns are arithmetic sample means (the same estimator the frontier engine uses) and remain "
        "noisy; EPO shrinks that noise, it does not measure it.",
        "An upstream covariance is accepted only with provenance showing the same panel and an estimation window ending "
        "no later than this engine's last training session; the provenance is taken from the producer's stored record "
        "in a study and is asserted, not re-derived, when supplied by hand (its artifact digest must match the matrix).",
        "Out-of-sample figures are after modeled fees and ASSUMED spread/slippage on the panel's own data (synthetic, "
        "demo or restricted staged), not investment validation.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "AVAILABLE only on SUITABLE_LIMITED staged panels",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="portfolio",
    purpose=("With the expected returns shrunk by phi and the covariance shrunk towards its diagonal by omega, what "
             "long-only allocation does the mean-variance solution give, and does it beat equal weight, inverse "
             "volatility, minimum variance and the un-shrunk maximum-Sharpe portfolio out of sample after costs?"),
    inputs=("close (EGP, close-to-close simple returns)",),
    timing=("daily sessions; estimation on the first train_fraction of the panel only, no look-ahead; rebalancing "
            "periodic on the remaining sessions"),
    produces=("epo_weights",),
    optional_requires=("covariance_cleaned",),
    needs_context=True,
    comparable=("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown"),
    evidence="IMPLEMENTED")


# ------------------------------------------------------------------------------------------------ the method
def anchor_portfolio(sd: np.ndarray, kind: str, cash: float = 0.0) -> np.ndarray:
    """The anchor weights over the risky sleeve: equal weight or inverse volatility, scaled to ``1 - cash``."""
    sd = np.asarray(sd, dtype=float)
    if kind == "equal_weight":
        w = np.full(len(sd), 1.0 / len(sd))
    elif kind == "inverse_volatility":
        if np.any(sd <= 0):
            raise MethodRefused("inverse-volatility anchor needs a strictly positive volatility for every asset")
        iv = 1.0 / sd
        w = iv / iv.sum()
    else:
        raise ValueError(f"unknown anchor {kind!r}; choose from {list(ANCHORS)}")
    return w * (1.0 - cash)


def shrink(mu: np.ndarray, cov: np.ndarray, phi: float, omega: float) -> tuple[np.ndarray, np.ndarray]:
    """(1) ``mu_s = (1 - phi) mu`` and (2) ``Sigma_s = (1 - omega) Sigma + omega diag(Sigma)``."""
    for name, v in (("phi", phi), ("omega", omega)):
        if not (0.0 <= float(v) <= 1.0):
            raise ValueError(f"{name} must be in [0, 1], got {v!r}")
    mu_s = (1.0 - float(phi)) * np.asarray(mu, dtype=float)
    s = np.asarray(cov, dtype=float)
    cov_s = (1.0 - float(omega)) * s + float(omega) * np.diag(np.diag(s))
    return mu_s, cov_s


def _cap_and_redistribute(w: np.ndarray, max_weight: float) -> np.ndarray:
    """Water-filling projection onto {sum w = 1, 0 <= w_i <= max_weight}: cap every name above the cap and spread the
    excess over the names that still have room, in proportion to their current weight (equally among names whose
    weight is zero, where "in proportion" is undefined).

    The excess is never spread onto a name that is already at the cap, and each pass adds at most each name's remaining
    room, so whatever a pass cannot place is carried into the next one; a pass therefore either places the whole excess
    or fills at least one name to the cap, and the loop terminates in at most n passes. The earlier version
    redistributed pro rata over every non-offending name INCLUDING the ones it had just capped; that oscillates between
    two names and refused 28/200, 106/200 and 114/200 FEASIBLE random cases at (n=6, cap=0.4), (n=6, cap=0.3) and
    (n=10, cap=0.2). And when every name with room had zero weight it returned a vector summing to n*cap instead of 1
    (5/200 at n=4, cap=0.5), which the caller then reported as INFEASIBLE."""
    out = np.array(w, dtype=float)
    excess = float(np.maximum(out - max_weight, 0.0).sum())
    out[out > max_weight] = max_weight
    for _ in range(len(out) + 1):
        if excess <= 0.0:
            return out
        room = max_weight - out
        free = room > 0.0
        if not free.any():
            break
        base = out[free]
        share = base / base.sum() if base.sum() > 0 else np.full(len(base), 1.0 / len(base))
        give = np.minimum(share * excess, room[free])
        out[free] = base + give
        excess -= float(give.sum())
    if float(out.max()) > max_weight + 1e-9 or abs(float(out.sum()) - 1.0) > 1e-10:
        raise MethodRefused(f"could not satisfy max_weight={max_weight} while summing to 1 over {len(out)} assets")
    return out


def _condition_number(cov: np.ndarray) -> float | None:
    """lambda_max / lambda_min of the symmetric part of ``cov``; None when that spectrum is not usable (non-finite,
    or a non-positive smallest eigenvalue). ``np.linalg.solve`` does not raise for a merely near-singular matrix, so
    this is the guard that keeps a rounding-noise "solution" out of the register."""
    s = 0.5 * (np.asarray(cov, dtype=float) + np.asarray(cov, dtype=float).T)
    try:
        eig = np.linalg.eigvalsh(s)
    except np.linalg.LinAlgError:
        return None
    lo, hi = float(eig[0]), float(eig[-1])
    if not math.isfinite(lo) or not math.isfinite(hi) or lo <= 0.0 or hi <= 0.0:
        return None
    return hi / lo


def epo_weights(mu: np.ndarray, cov: np.ndarray, *, phi: float, omega: float, anchor: str = "equal_weight",
                anchored: bool = False, anchor_cash: float = 0.0, long_only: bool = False, max_weight: float = 1.0
                ) -> tuple[np.ndarray | None, dict[str, Any]]:
    """The EPO weights over the risky sleeve (summing to 1), or None with a diagnosis.

    Implements (3) or (4) of the module docstring exactly, then - if asked - the labelled constrained extension.
    Returns ``(weights, diagnosis)`` where the diagnosis carries ``status`` (OPTIMAL / DEGENERATE / INFEASIBLE /
    UNDEFINED), ``reason``, ``gamma`` (None when it is infinite), ``tilt_sum``, ``constrained_extension``,
    ``normalisation_scale`` (s, or s/budget for the anchored form; kept visible even when refused),
    ``refusal_rule`` (None, "non_positive_normalisation" or "gross_exposure_limit"), ``gross_exposure`` (sum|w| of the
    unconstrained weights; None when none were formed) and ``gross_exposure_limit``."""
    mu_v = np.asarray(mu, dtype=float).ravel()
    cov_m = np.asarray(cov, dtype=float)
    n = len(mu_v)
    if cov_m.shape != (n, n):
        raise ValueError(f"covariance shape {cov_m.shape} does not match {n} expected returns")
    if not np.isfinite(mu_v).all() or not np.isfinite(cov_m).all():
        raise MethodRefused("expected returns or covariance contain a non-finite value")
    mu_s, cov_s = shrink(mu_v, cov_m, phi, omega)
    # the anchor is evaluated only where it is used: the simple form must classify a zero-variance asset the same way
    # whichever anchor is named (T-004 F-7)
    w_anchor = anchor_portfolio(np.sqrt(np.diag(cov_m)), anchor, anchor_cash) if anchored else None
    diag: dict[str, Any] = {"status": "OPTIMAL", "reason": None, "gamma": None, "tilt_sum": None,
                            "tilt_l1": None, "constrained_extension": False, "phi": float(phi),
                            "omega": float(omega), "anchor": anchor, "anchored": bool(anchored),
                            "refusal_rule": None, "gross_exposure": None, "normalisation_scale": None,
                            "gross_exposure_limit": GROSS_EXPOSURE_LIMIT}
    cond = _condition_number(cov_s)
    diag["cov_condition_number"] = cond
    if cond is None:
        diag.update(status="UNDEFINED",
                    reason="the shrunk covariance is singular or not positive definite (its spectrum is not usable), "
                           "so Sigma_s^-1 mu_s is not defined. Set omega > 0 (the diagonal keeps it invertible) or "
                           "choose a shrinkage covariance mode.")
        return None, diag
    if cond > COND_MAX:
        diag.update(status="UNDEFINED",
                    reason=f"the shrunk covariance is numerically singular: its condition number {cond:.1e} exceeds "
                           f"{COND_MAX:.0e}, so Sigma_s^-1 mu_s is dominated by rounding error rather than by the "
                           f"signal (np.linalg.solve does not raise on such a matrix: on a rank-deficient fixture it "
                           f"returned a weight of 22.3 at condition 1.4e16). Set omega > 0 (the diagonal keeps it "
                           f"invertible), drop or merge the linearly dependent assets, or choose a shrinkage mode.")
        return None, diag
    try:
        tilt = np.linalg.solve(cov_s, mu_s)
    except np.linalg.LinAlgError:
        diag.update(status="UNDEFINED", reason="the shrunk covariance is singular: Sigma_s^-1 mu_s is not defined. "
                                               "Set omega > 0 (the diagonal keeps it invertible) or choose a "
                                               "shrinkage covariance mode.")
        return None, diag
    if not np.isfinite(tilt).all():
        diag.update(status="UNDEFINED", reason="Sigma_s^-1 mu_s is not finite (ill-conditioned covariance)")
        return None, diag
    with np.errstate(all="ignore"):
        tilt_l1 = float(np.abs(tilt).sum())
        s = float(tilt.sum())
    if not math.isfinite(s):
        diag.update(status="UNDEFINED", reason="the sum of Sigma_s^-1 mu_s overflows: the tilt is finite but its "
                                               "normalisation is not defined")
        return None, diag
    diag["tilt_sum"] = s
    diag["tilt_l1"] = tilt_l1
    zero_signal = tilt_l1 == 0.0
    if zero_signal:
        if not anchored:
            diag.update(status="DEGENERATE",
                        reason="the shrunk signal is exactly zero (phi = 1), so w ∝ Sigma_s^-1 mu_s cannot be "
                               "normalised: the simple EPO has no solution. Use the anchored form, or phi < 1.")
            return None, diag
        w = w_anchor.copy()
        if abs(float(w.sum()) - 1.0) > 1e-12:
            diag.update(status="DEGENERATE",
                        reason=f"the shrunk signal is exactly zero (phi = 1), so the anchored form is the anchor, and "
                               f"anchor_cash={float(anchor_cash)} leaves it invested {float(w.sum()):.6f} of the "
                               f"risky sleeve: with no tilt available it cannot sum to 1. Use phi < 1, or "
                               f"anchor_cash = 0 to hold the anchor itself.")
            return None, diag
        diag["reason"] = ("the shrunk signal is zero, so the anchored form returns the anchor exactly (gamma is "
                          "undefined)")
        return _finish(w, diag, long_only, max_weight, n)
    if anchored:
        budget = 1.0 - float(w_anchor.sum())
        if abs(budget) <= 1e-12:
            w = w_anchor.copy()
            diag["reason"] = ("the anchor is already fully invested (sum(w_anchor) = 1), so sum(w) = 1 admits no "
                              "tilt: gamma is infinite and the anchored form is the anchor exactly. Set anchor_cash "
                              "> 0 for an anchor-plus-budget-tilt portfolio.")
            return _finish(w, diag, long_only, max_weight, n)
        scale, scale_name = s / budget, "gamma = sum(Sigma_s^-1 mu_s) / (1 - sum(w_anchor))"
    else:
        budget, scale, scale_name = 1.0, s, "g = sum(Sigma_s^-1 mu_s)"
    # (1) a normalisation scale that is not positive is a risk aversion that is not positive: the normalised tilt would
    # point against the signal (a utility minimum), so no weights are formed
    diag["normalisation_scale"] = float(scale)
    if not scale > 0.0:
        diag.update(status="DEGENERATE", refusal_rule="non_positive_normalisation",
                    reason=f"sum(Sigma_s^-1 mu_s) = {s:.3e} and the implied risk aversion {scale_name} = {scale:.3e} "
                           f"is not positive, so the normalised tilt would point against the signal; no weights are "
                           f"reported")
        return None, diag
    if anchored:
        diag["gamma"] = float(scale)
    with np.errstate(all="ignore"):
        w = w_anchor + tilt * (budget / s) if anchored else tilt / s     # w_anchor + (1/gamma) * tilt, or tilt / s
        gross = float(np.abs(w).sum())
    # (2) a non-finite result is undefined
    if not np.isfinite(w).all() or not math.isfinite(gross):
        diag.update(status="UNDEFINED", reason="the normalised EPO weights are not finite")
        return None, diag
    # (3) AQR policy limit on the gross exposure of the unconstrained weights, before any projection
    diag["gross_exposure"] = gross
    if gross > GROSS_EXPOSURE_LIMIT:
        diag.update(status="DEGENERATE", refusal_rule="gross_exposure_limit",
                    reason=f"the unconstrained weights have gross exposure sum|w| = {gross:.6g}, above the AQR policy "
                           f"limit of {GROSS_EXPOSURE_LIMIT:g}: sum(Sigma_s^-1 mu_s) = {s:.3e} is too small relative "
                           f"to the tilt for a bounded portfolio; no weights are reported")
        return None, diag
    return _finish(w, diag, long_only, max_weight, n)


def _finish(w: np.ndarray, diag: dict[str, Any], long_only: bool, max_weight: float, n: int
            ) -> tuple[np.ndarray | None, dict[str, Any]]:
    """Apply the labelled constrained extension and the units check; never silently relax a constraint."""
    w = np.asarray(w, dtype=float)
    if long_only:
        clipped = np.clip(w, 0.0, None)
        if clipped.sum() <= 0:
            diag.update(status="INFEASIBLE",
                        reason="every EPO weight is negative, so clipping to zero leaves no portfolio to renormalise")
            return None, diag
        if not np.allclose(clipped, w, atol=1e-15):
            diag["constrained_extension"] = True
            diag["reason"] = ((diag["reason"] + "; ") if diag["reason"] else "") + \
                "negatives clipped to zero and renormalised (a constrained extension, not the paper's optimum)"
        w = clipped / clipped.sum()
    if max_weight < 1.0:
        if max_weight * n < 1.0 - 1e-12:
            diag.update(status="INFEASIBLE",
                        reason=f"max_weight={max_weight} over {n} assets cannot sum to 1 "
                               f"({max_weight} x {n} = {max_weight * n:.6f} < 1)")
            return None, diag
        if not long_only and float(w.min()) < 0.0:
            diag.update(status="INFEASIBLE",
                        reason="max_weight with short positions is not a well-defined projection (the excess cannot "
                               "be redistributed over negative weights): set long_only=true, or max_weight=1")
            return None, diag
        if float(w.max()) > max_weight + 1e-12:
            diag["constrained_extension"] = True
            diag["reason"] = ((diag["reason"] + "; ") if diag["reason"] else "") + \
                f"weights above max_weight={max_weight} capped and the excess redistributed (a constrained extension)"
        w = _cap_and_redistribute(w, max_weight)
    total = float(w.sum())
    if not math.isfinite(total) or abs(total - 1.0) > 1e-10:
        diag.update(status="INFEASIBLE", reason=f"the weights sum to {total!r}, not 1: the constraint set is not "
                                                f"satisfiable as stated")
        return None, diag
    if not np.isfinite(w).all():
        diag.update(status="UNDEFINED", reason="the weights contain a non-finite value")
        return None, diag
    return w, diag


# ---------------------------------------------------------------------------------------------------- the engine
def _frontier_params(p: dict[str, Any]) -> dict[str, Any]:
    """The parameter set ``frontier``'s optimiser and out-of-sample engine read (one shared optimiser, not a copy)."""
    return {"expected_returns": "mean", "ema_span": 120, "covariance": "sample", "objective": "min_variance",
            "target_return": 0.10, "target_volatility": 0.20, "risk_free_rate": 0.0,
            "min_weight": 0.0, "max_weight": p["max_weight"], "cash_weight": p["cash_weight"],
            "max_turnover": 2.0, "rebalance_every": p["rebalance_every"], "initial_value": p["initial_value"]}


def covariance_from(train: pd.DataFrame, mode: str) -> pd.DataFrame:
    """The training-only covariance under ``mode``; Marchenko-Pastur cleaning reuses ``quant.covariance``."""
    if mode not in MODES:
        raise ValueError(f"unknown covariance mode {mode!r}; choose from {list(MODES)}")
    if mode == "marchenko_pastur":
        return CV.covariance_for(train, "mp_cleaned")
    return CV.covariance_for(train, mode)


def _in_sample(w: np.ndarray, mu: np.ndarray, cov: np.ndarray) -> dict[str, float | None]:
    """In-sample diagnostics of ``w`` against the unshrunk training mean and covariance (so phi and omega do not move
    the yardstick; "unshrunk" means before phi and omega, not that the covariance is the plain sample estimator).
    Explicitly in-sample: these numbers are not performance."""
    var = float(w @ cov @ w)
    vol = math.sqrt(max(var, 0.0))
    ret = float(w @ mu)
    return {"in_sample_return_ann": ret, "in_sample_vol_ann": vol,
            "in_sample_sharpe": (ret / vol) if vol > 0 else None}


def _path(mu_v: np.ndarray, cov_v: np.ndarray, assets: list[str], grid: np.ndarray, key: str,
          fixed: dict[str, Any], cash: float) -> pd.DataFrame:
    """One row per value of ``key`` in ``grid``: the weights, the in-sample diagnostics and the solver's status."""
    rows, index = [], []
    for x in grid:
        kw = {**fixed, key: float(x)}
        w, d = epo_weights(mu_v, cov_v, **kw)
        row: dict[str, Any] = {"status": d["status"], "gamma": d["gamma"], "signal_l1": d["tilt_l1"],
                               "constrained_extension": d["constrained_extension"]}
        if w is None:
            row.update({a: np.nan for a in assets})
            row.update({"CASH": np.nan, "in_sample_return_ann": None, "in_sample_vol_ann": None,
                        "in_sample_sharpe": None})
        else:
            row.update({a: float(w[i]) for i, a in enumerate(assets)})
            row.update({"CASH": cash, **{k: (None if v is None else float(v))
                                         for k, v in _in_sample(w, mu_v, cov_v).items()}})
        rows.append(row)
        index.append(float(x))
    return pd.DataFrame(rows, index=pd.Index(index, name=key))


def _upstream_covariance(up: dict[str, Any], columns: pd.Index) -> pd.DataFrame:
    """The ``covariance_cleaned`` port as a covariance matrix on this engine's assets, or a refusal."""
    raw = up.get("covariance_cleaned")
    if not isinstance(raw, pd.DataFrame):
        raise ValueError("the upstream covariance_cleaned port is not a table; a study must supply the covariance "
                         "matrix itself, not a description of it")
    missing = [c for c in columns if str(c) not in [str(x) for x in raw.columns]]
    if missing:
        raise MethodRefused(f"the upstream covariance has no column for {missing}: it was fitted on a different "
                            f"universe ({list(map(str, raw.columns))[:8]}...)")
    cov = raw.copy()
    cov.columns = [str(c) for c in cov.columns]
    cov.index = [str(i) for i in cov.index]
    cov = cov.reindex(index=[str(c) for c in columns], columns=[str(c) for c in columns]).astype(float)
    if cov.isna().to_numpy().any():
        raise MethodRefused("the upstream covariance is not square on this engine's assets (missing rows or columns)")
    if not np.allclose(cov.to_numpy(), cov.to_numpy().T, atol=1e-10):
        raise ValueError("the upstream covariance is not symmetric")
    return cov


def _check_upstream_window(context: dict[str, Any] | None, raw: Any, panel: ResearchPanel,
                           last_training_session: str) -> dict[str, Any]:
    """The provenance of the upstream covariance, or a refusal: the covariance must come from this panel and must have
    been estimated on rows no later than this engine's own last training session (T-004 F-4)."""
    prov = ((context or {}).get("upstream_provenance") or {}).get("covariance_cleaned")
    if not isinstance(prov, dict):
        raise MethodRefused("the upstream covariance carries no provenance, so it cannot be shown to have been estimated "
                            "inside this engine's training window; a study supplies it, a direct run must state it")
    if prov.get("panel_digest") != panel.digest():
        raise MethodRefused("the upstream covariance was estimated on a different panel "
                            f"(digest {str(prov.get('panel_digest'))[:12]}, this run {panel.digest()[:12]}): its rows "
                            "cannot be placed inside this engine's training window")
    got = _upstream_digest(raw)
    if prov.get("artifact_digest") != got:
        raise MethodRefused("the upstream covariance is not bound to its provenance: "
                            + ("the provenance carries no artifact_digest" if not prov.get("artifact_digest") else
                               f"artifact_digest {str(prov['artifact_digest'])[:12]} differs from the matrix received "
                               f"({got[:12]})") + ", so the stated estimation window may describe another matrix")
    last = prov.get("estimation_last_session")
    if not isinstance(last, str) or not last:
        raise MethodRefused("the upstream covariance states no estimation window, so it cannot be shown to lie inside "
                            "this engine's training window")
    if last > last_training_session:
        raise MethodRefused(f"the upstream covariance was estimated up to {last}, after this engine's training window "
                            f"ends ({last_training_session}): it contains this engine's test sessions, so out-of-sample "
                            "figures computed with it would use future information")
    return dict(prov)


@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions,
        context: dict[str, Any] | None = None) -> EngineResult:
    up = dict((context or {}).get("upstream") or {})
    r = panel.returns().iloc[1:]
    n_train = int(len(r) * p["train_fraction"])
    if len(r) - n_train < 20:
        raise MethodRefused("need at least 20 test sessions")
    train_all, test = r.iloc[:n_train], r.iloc[n_train:]
    train = CV.complete(train_all)
    fp = _frontier_params(p)
    mu, cov_sample = FR.estimate(train, fp)              # training-only mean and raw sample covariance
    source = "upstream" if "covariance_cleaned" in up else "own"
    cov = _upstream_covariance(up, mu.index) if source == "upstream" else covariance_from(train, p["mode"])
    provenance = (_check_upstream_window(context, up["covariance_cleaned"], panel, CV.session_iso(train_all.index[-1]))
                  if source == "upstream" else None)
    assets = [str(c) for c in mu.index]
    mu_v, cov_v = mu.to_numpy(), cov.to_numpy()

    w, diag = epo_weights(mu_v, cov_v, phi=p["phi"], omega=p["omega"], anchor=p["anchor"],
                          anchored=p["anchored"], anchor_cash=p["anchor_cash"], long_only=p["long_only"],
                          max_weight=p["max_weight"])
    usable_test = test.notna().all(axis=1)
    summary: dict[str, Any] = {
        "status": diag["status"], "reason": diag["reason"], "covariance_source": source,
        "phi": p["phi"], "omega": p["omega"], "anchor": p["anchor"], "anchored": p["anchored"],
        "anchor_cash": p["anchor_cash"], "long_only": p["long_only"], "max_weight": p["max_weight"],
        "constrained_extension": bool(diag["constrained_extension"]), "gamma": diag["gamma"],
        "tilt_sum": diag["tilt_sum"], "mode": p["mode"], "refusal_rule": diag["refusal_rule"],
        "gross_exposure": diag["gross_exposure"], "gross_exposure_limit": diag["gross_exposure_limit"],
        "normalisation_scale": diag["normalisation_scale"],
        "gross_exposure_limit_note": ("the limit is an AQR policy, not a mathematical result; it is exact and "
                                      "inclusive and applies to the unconstrained weights before any projection"),
        "published_method_conformance": CONFORMANCE,
        "cov_condition_number": diag.get("cov_condition_number"),
        "phi_cancels_under_budget_normalisation": True,
        "phi_note": ("mu_s = (1 - phi) mu is a positive multiple of mu and both normalisations divide by the same "
                     "factor, so the weights are invariant to phi for phi < 1; phi bites only at phi = 1 (zero "
                     "signal). signal_l1 in the shrinkage path does shrink with phi."),
        "upstream_provenance": {"covariance_cleaned": provenance} if provenance else None,
        "upstream_window_verified": True if provenance else None,
        "n_assets": int(train.shape[1]), "n_train_rows": int(len(train)),
        "n_train_rows_dropped": int(len(train_all) - len(train)),
        "n_test_rows_used": int(usable_test.sum()),
        "n_test_rows_excluded_gap_or_mask": int((~usable_test).sum()),
        "cash_weight": p["cash_weight"],
        "in_sample_note": ("in_sample_* figures use the unshrunk training mean and covariance (before phi and omega): "
                           "diagnostics, not performance"),
    }
    if p["anchored"]:
        summary["anchored_construction"] = "aqr_anchor_plus_budget_tilt"
    if w is not None:
        summary.update({k: float(v) for k, v in _in_sample(w, mu_v, cov_v).items() if v is not None})
        summary.update(risky_sum_weights=float(w.sum()), risky_max_weight=float(w.max()),
                       risky_min_weight=float(w.min()), risky_effective_n=float(1.0 / (w ** 2).sum()))
        sleeve = 1.0 - p["cash_weight"]
        summary.update(
            cash_return_assumed_ann=float(cost.cash_rate_annual),
            total_in_sample_return_ann=float(sleeve * summary["in_sample_return_ann"]
                                             + p["cash_weight"] * cost.cash_rate_annual),
            total_in_sample_vol_ann=float(sleeve * summary["in_sample_vol_ann"]),
            sleeve_note=("in_sample_* and risky_* describe the sleeve that sums to 1 inside ``weights``; "
                         "total_in_sample_* add the CASH row at the assumed cash rate with zero risk, so they follow "
                         "from the same weights by arithmetic"))
    # ---- the comparison set: the EPO portfolio plus the stated alternatives, all on the same training rows
    anchor_w = anchor_portfolio(np.sqrt(np.diag(cov_v)), p["anchor"], p["anchor_cash"])   # a baseline in its own right
    base = FR.baselines(train)
    weights: dict[str, pd.Series] = {"equal_weight": base["equal_weight"],
                                     "inverse_volatility": base["inverse_volatility"]}
    # the anchor is a baseline in its own right whenever it is not the same portfolio as one already listed: with the
    # default anchor (equal weight, no cash) it IS that baseline, and listing one portfolio twice under two names
    # would present a single holding as two independent lines of comparison
    same_as = next((k for k in ("equal_weight", "inverse_volatility")
                    if np.allclose(anchor_w, weights[k].reindex(mu.index).to_numpy(), atol=1e-12)), None)
    summary["anchor_equals_baseline"] = same_as
    if same_as is None:
        weights["anchor"] = pd.Series(anchor_w, index=mu.index)
    if w is not None:
        weights["epo"] = pd.Series(w, index=mu.index)
    minvar, minvar_diag = FR.optimise(mu, cov_sample, train, {**fp, "objective": "min_variance"})
    if minvar is not None:
        weights["min_variance"] = minvar.reindex(mu.index)
    maxsh, maxsh_diag = FR.optimise(mu, cov_sample, train, {**fp, "objective": "max_sharpe"})
    summary["max_sharpe_unshrunk_status"] = maxsh_diag["status"]
    summary["min_variance_status"] = minvar_diag["status"]
    if maxsh is not None:
        weights["max_sharpe_unshrunk"] = maxsh.reindex(mu.index)
    wt = pd.DataFrame({k: v * (1 - p["cash_weight"]) for k, v in weights.items()}, index=mu.index)
    wt.loc["CASH"] = p["cash_weight"]
    grid = np.linspace(0.0, 1.0, p["n_grid"])
    fixed = {"anchor": p["anchor"], "anchored": p["anchored"], "anchor_cash": p["anchor_cash"],
             "long_only": p["long_only"], "max_weight": p["max_weight"]}
    artifacts: dict[str, Any] = {
        "weights": wt,
        # a port name IS an artifact name (study.py): the declared ``epo_weights`` port must exist under exactly that
        # name or a downstream member could never be fed. It is the same frame as ``weights``.
        "epo_weights": wt,
        "signal_shrinkage_path": _path(mu_v, cov_v, assets, grid, "phi", {**fixed, "omega": p["omega"]},
                                       p["cash_weight"]),
        "covariance_shrinkage_path": _path(mu_v, cov_v, assets, grid, "omega", {**fixed, "phi": p["phi"]},
                                           p["cash_weight"]),
    }
    curves, table = FR.oos(test, weights, fp, cost)
    artifacts.update(oos_wealth=curves, oos_comparison=table)
    if "epo" in weights:
        sel = table[table["portfolio"] == "epo"].iloc[0]
        summary.update({f"oos_{k}": sel[k] for k in ("total_return", "vol_ann", "sharpe_ann", "max_drawdown")},
                       oos_rebalance_costs=sel["rebalance_costs"])
    for name in ("anchor", "equal_weight", "inverse_volatility", "min_variance", "max_sharpe_unshrunk"):
        if name in weights:
            summary[f"oos_{name}_total_return"] = table.loc[table["portfolio"] == name, "total_return"].iloc[0]
    return EngineResult({k: (float(v) if isinstance(v, np.floating) else v) for k, v in summary.items()}, artifacts)


__all__ = ["SPEC", "run", "epo_weights", "shrink", "anchor_portfolio", "covariance_from", "MODES", "ANCHORS"]
