"""Chronological linear regression study (DR-011, catalogue capability "regression" — a distinct requirement from
"mean reversion"). PREDICTIVE research only.

**Question.** Does a stated linear model, fitted on past sessions only, predict the next ``horizon`` sessions' simple
return of a stated target security better than an interpretable baseline — and is the answer stable enough to be
believed? This is a forecast study, not a backtest: it reports rank association (an information coefficient) and
forecast error. No costs, fills, capacity or position are modelled, nothing here is executable, and **an information
coefficient is a rank correlation, not a return and not a profit**.

**Features.** Every column at session ``t`` is computed from sessions ``<= t`` only. A feature that read ``t+1`` would
be a defect, not a choice. Lookbacks are stated in the column name as ``_lb<n>`` (``n`` = the number of trailing
sessions of data, ending at and including ``t``, that the value needs):

* ``ret_lag{k}_lb{k+1}`` — the one-session simple return ending at session ``t-k`` (a lagged return; lookback
  ``k+1`` sessions). ``lags`` chooses which lags exist; the defaults are 1, 5 and 20 sessions.
* ``vol{w}_lb{w+1}`` — the sample standard deviation (ddof 1) of the ``w`` one-session log returns ending at ``t``
  (rolling volatility; lookback ``w+1``).
* ``mom{m}_lb{m+1}`` — the cumulative log return over the ``m`` sessions ending at ``t``: positive = momentum,
  negative = mean reversion (lookback ``m+1``).
* ``peer_mean_lb2`` — the equal-weight mean of the *peers'* one-session simple returns ending at ``t`` (lookback 2
  closes per peer). The target is excluded from its own peer mean, so the target never enters its own feature. It is
  present only when the panel has at least two securities besides the target; a peer's masked or missing return is
  excluded from the mean and at least two peers must have a usable return on that session, so a withheld return never
  enters the feature. Peers' closes for session ``t`` are known at ``t``'s close, so this is causal.

Every feature is built from ``panel.returns()`` / ``panel.log_returns()``, which are NaN across a gap or a withheld
return, and a rolling window containing one is NaN: **gaps and masks are never bridged**.

**Target.** ``y_t = close_{t+h} / close_t - 1`` over the next ``horizon`` sessions, compounded from ``horizon`` usable
one-session returns: a forward window that touches a gap or a withheld return is excluded, never bridged. The
definition is ``momentum.forward_returns``' but it is computed forward rather than by reversing the series, because a
reversed ``rolling`` inherits a last-bits dependence on the whole tail of the sample (see :func:`forward_return`); with
the forward computation, a change in the test window cannot reach a training target at all, so the purge's guarantee is
bit-exact. A row is usable only when its features, its forward window **and** its trailing ``h``-session return
(``c_t / c_{t-h} - 1``, the naive baseline's input) are all complete, so every model and every baseline is scored on
exactly the same rows.

**Overlapping targets.** With ``horizon > 1`` consecutive targets share sessions, so the effective sample is much
smaller than the row count: a row count of 500 with ``horizon = 20`` carries roughly 25 independent observations. The
row count is reported, the overlap is stated, and a **stationary block bootstrap** (Politis & Romano 1994;
``research.stats.block_bootstrap_indices``, geometric block lengths with mean ``block_len`` and wrap-around, reused)
gives the interval on the information coefficient and on the error differential. The block bootstrap is the
mitigation, **not a cure**: it assumes stationarity and dependence that decays within ``block_len`` sessions, and the
IID standard error reported beside it is invalid here (it under-covers, which the test suite measures).

**Chronology.** One chronological split at ``train_fraction`` of the usable rows, then a **purge** and an optional
**embargo**. A training row at session ``t`` has a target window ``[t, t+horizon]``; it is admissible only when that
window ends strictly before the first test row's feature session, and only when ``t`` is at least
``purge + embargo`` sessions before it. The default purge is the horizon, and a purge shorter than the horizon is
refused: training targets would overlap test features and the fit would see the answer. ``refit_every > 0`` runs a
rolling origin (an expanding window): each block of ``refit_every`` test sessions gets its own fit on the rows whose
targets were realised before that block, purged the same way, and **every fit is counted as a trial**.

**Models.** ``baseline_zero`` (predicts exactly 0), ``baseline_mean`` (the training mean of ``y``),
``baseline_previous`` (the last observed return: the trailing ``h``-session return ``c_t/c_{t-h}-1`` at the row's own
feature session, known at ``t``'s close, so a naive persistence forecast), ``ols``, ``ridge``, ``lasso``,
``elastic_net``. Standardisation is fitted on the **training rows only** and applied to the test rows; a scaler fitted
on the full sample is leakage and never appears. The penalised models are fitted on a design whose features **and
target** are standardised with training-row statistics, so ``alpha`` does not depend on the panel's return scale (the
same ``alpha`` means the same thing on a 3%-volatility and a 30%-volatility series); they are deterministic (single
thread, no random seed is used). ``ols`` is fitted with statsmodels on the raw design so its standard errors and
t-statistics are the library's, not this module's. The penalised estimators' standard errors are **not** reported:
their sampling distribution is not the OLS one, and inventing one would be a fabricated diagnostic.

``alpha`` is one number for two penalties that are not equally sharp, and that asymmetry is stated rather than hidden:
on the standardised design ridge shrinks by roughly ``n/(n + alpha)`` at an orthogonal design, so it needs an
``alpha`` of the order of the row count to bite, while the lasso zeroes a standardised coefficient whose absolute
correlation with the target is below ``alpha``, so ``alpha`` of order 0.01–0.1 bites. The default 0.05 is a stated
value, not a tuned one: no grid is searched, and a caller who sweeps ``alpha`` must count the sweep as trials.

``l1_ratio`` mixes the two penalties, and ``l1_ratio = 0`` is ridge only in the sense of ``Ridge``'s
``alpha_ridge = n * alpha`` on this ``n``-row standardised design (the same orthogonal-design shrink
``n/(n + alpha)`` above); stated alone as "0 = ridge" it would overstate the equivalence. ``elastic_net`` is the
**naive elastic net** of Zou & Hastie (2005), not their corrected estimate: it applies
``alpha * (l1_ratio * |beta|_1 + (1 - l1_ratio) / 2 * |beta|_2^2)`` directly, whereas the paper's corrected
coefficients are ``(1 + lambda_2)`` times these (its design rescaling), with
``lambda_2 = alpha * (1 - l1_ratio)``. Reading these coefficients against the paper's uncorrected table is
consistent; against its corrected table it is not.

**Headline selection.** ``best_model``/``best_ic``/``best_ic_ci_*``/``oos_ic``/``oos_r2`` are the figures of the
requested candidate with the highest information coefficient **on the test window**, and ``baseline_model`` is the
requested baseline with the highest one on the same window. The selection and the scoring therefore use the same
rows, and the reported interval is the winner's own: it is not adjusted for the selection. With several candidates
the maximum flatters the winner; with one candidate the candidate side selects nothing (the baseline side still
selects). ``beats_baseline_ic_ci`` inherits both choices and is not a test of superiority; the limitations below
state what was measured about it.

**Units.** ``oos_r2`` is dimensionless (1 - SSE / SSE around the *test window's own mean*, so it can be negative);
``mae`` is in simple-return units per session-row; ``ic`` is a Spearman rank correlation in [-1, 1]; ``hit_rate`` is a
share of rows where the sign of the forecast matches the sign of the realised return. Nothing here is EGP, a return, a
profit or a probability of profit.

**Inference.** The OLS coefficients come with classical standard errors (``SE_CONVENTION`` names the formula), and
those numbers mean something only when the design identifies each slope separately. A column-pivoted QR of the design
gives a maximal independent set of columns (:func:`design_identification`): a column outside that set is reported with
``NaN`` standard error and t-statistic, and because ``pinv`` *splits* one slope between collinear twins - leaving the
twin it keeps with half the coefficient and an enormous error bar, measured SE 3.9e8 against 0.0395 for the same data's
independent sub-design - the fit is re-run on the retained sub-design instead of merely masking the dropped column.
A design that is technically full rank but conditioned above ``CONDITION_WARN`` keeps its numbers and gets a warning
beside them, because there the error bars are dominated by float rounding rather than by the data.

**Limitations.** (1) A linear model in these features is a statement about this sample, not a law; a non-linear or
interacted relation is invisible to it. (2) The information coefficient measures association on the test window only and
carries no costs, fills, capacity or borrow, so it is not a tradable result. (3) Trials are counted but not corrected:
the ``trials`` artifact is the honest denominator for a deflated judgement made elsewhere, not a correction. (4) With
``horizon > 1`` the effective sample is smaller than the row count and the block interval is indicative. (5) No
hyper-parameter grid is searched here — ``alpha`` and ``l1_ratio`` are stated values, not tuned ones; a caller who
sweeps them must count the sweep as trials. (6) Synthetic or demo panels say nothing about any market; staged real data
is restricted close-only research, and investment validation is NOT VALIDATED. (7) The headline candidate and the
baseline it is compared with are both chosen on the test window they are scored on, and nothing here adjusts for that
selection; ``beats_baseline_ic_ci`` is anti-conservative and is NOT a test of superiority. In T-014's recorded
probes and calibration test (not re-measured by this task) the flag fired at 19%/21% against a nominal 2.5% at
``h=5`` and 10.3%/12.3% at ``h=1``, while the U7a calibration test measured a declared 0.95 interval at ``h=20`` with
``n_boot=200`` for ``baseline_previous`` covering a true information coefficient of zero only 0.72 of the time;
overlapping targets are the largest single contributor to the excess at ``h=5``, not selection alone, and the
calibration question is OPEN. (8) ``elastic_net`` is the naive elastic net of Zou
& Hastie (2005): the recorded coefficients are the uncorrected ones, and the paper's corrected estimate is
``(1 + lambda_2)`` times them.
"""
from __future__ import annotations

import math
import warnings
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps

from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register
from egxlab.research.stats import block_bootstrap_indices

VERSION = "regression-study/2"
MODEL_IDS = ("baseline_zero", "baseline_mean", "baseline_previous", "ols", "ridge", "lasso", "elastic_net")
BASELINES = ("baseline_zero", "baseline_mean", "baseline_previous")
LINEAR = ("ols", "ridge", "lasso", "elastic_net")
MIN_TEST_ROWS = 10              # fewer test rows and an information coefficient is not worth reporting
MIN_BOOT_FINITE = 50            # fewer finite bootstrap replicates and the interval is withheld, not guessed
CI_LEVEL = 0.95
OVERLAP_NOTE = ("with horizon > 1 consecutive targets share sessions, so the effective sample is much smaller than the "
                "row count; the block bootstrap is the mitigation, not a cure, and the IID standard error reported "
                "beside it is invalid here (it under-covers)")
IC_UNITS = "Spearman rank correlation in [-1, 1]: an association, NOT a return and NOT a profit"

SPEC = EngineSpec(
    name="regression", version=VERSION, title="Chronological linear regression study",
    summary=("A stated linear model fitted on past sessions only (with a purged and optionally embargoed chronological "
             "split, train-only standardisation and an optional rolling origin) against zero, training-mean and "
             "naive-persistence baselines: out-of-sample R2, MAE, a Spearman information coefficient with a "
             "block-bootstrap interval, sign hit rate, the error differential against every baseline, and every fit "
             "counted as a trial. The headline candidate and baseline are selected on the test window they are scored "
             "on with no selection adjustment, and elastic_net is the naive Zou-Hastie form (the paper's corrected "
             "coefficients are (1 + lambda_2) times the recorded ones)."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("target", "str", "", "security whose forward return is the target (empty = the panel's first)"),
        ParamSpec("horizon", "int", 5, "forward return horizon in sessions", 1, 250),
        ParamSpec("train_fraction", "float", 0.6, "share of usable rows used for the first fit", 0.2, 0.8),
        ParamSpec("purge", "int", -1, "sessions removed at the boundary (-1 = the horizon; a shorter purge is refused)",
                  -1, 250),
        ParamSpec("embargo", "int", 0, "further sessions removed before the test window", 0, 250),
        ParamSpec("models", "list_str", ["baseline_zero", "baseline_mean", "baseline_previous", "ols"],
                  "models fitted (see MODEL_IDS)"),
        ParamSpec("lags", "list_float", [1.0, 5.0, 20.0], "lags (whole sessions) of the lagged one-session returns",
                  1, 250),
        ParamSpec("vol_window", "int", 20, "sessions of the rolling volatility feature", 5, 250),
        ParamSpec("mom_window", "int", 20, "sessions of the rolling momentum feature", 2, 250),
        ParamSpec("alpha", "float", 0.05, "regularisation strength on the standardised design (ridge/lasso/elastic net)",
                  0.0, 1e6),
        ParamSpec("l1_ratio", "float", 0.5, "elastic net mixing (1 = lasso, 0 = ridge only when alpha_ridge = n * alpha); "
                                          "elastic_net is the naive elastic net of Zou & Hastie 2005, whose corrected "
                                          "coefficients are (1 + lambda_2) times these, lambda_2 = alpha * (1 - l1_ratio)",
                  0.0, 1.0),
        ParamSpec("refit_every", "int", 0, "0 = one fit; N = refit every N test sessions (each fit is a trial)", 0, 1000),
        ParamSpec("n_boot", "int", 1000, "block-bootstrap replications", 200, 10000),
        ParamSpec("block_len", "int", 20, "mean block length of the block bootstrap (sessions)", 1, 250),
        ParamSpec("min_train_rows", "int", 60, "minimum training rows after the purge", 20, 2000),
    ),
    uses_costs=False, min_assets=1,
    limitations=(
        "A PREDICTIVE study: it reports an information coefficient and forecast error, not a return. No costs, fills, "
        "capacity or borrow are modelled and nothing here is executable.",
        "With horizon > 1 the targets overlap, so the effective sample is far smaller than the row count; the block "
        "bootstrap interval is the mitigation, not a cure.",
        "Trials are counted and listed but not corrected: the trial count is the honest denominator for a deflated "
        "judgement, not the correction itself.",
        "A linear model in these features cannot see a non-linear or interacted relation, and one sample says nothing "
        "about a later regime.",
        "Synthetic and demo panels say nothing about EGX securities; staged real data is restricted close-only "
        "research. No investment validation.",
        "The headline candidate and the baseline it is compared with are both selected on the test window they are "
        "scored on, and that selection is not adjusted for. beats_baseline_ic_ci is anti-conservative and is NOT a "
        "test of superiority: in T-014's recorded probes and calibration test (not re-measured here) the flag fired at "
        "19% and 21% against a nominal 2.5% at h=5, and 10.3% and 12.3% at h=1, while U7a measured a declared 0.95 "
        "interval at h=20 with n_boot=200 for baseline_previous covering a true information coefficient of zero only "
        "0.72 of the time. Overlapping targets "
        "are the largest single contributor to the excess at h=5, not selection alone. The calibration question is OPEN.",
        "elastic_net is the naive elastic net of Zou & Hastie (2005): the coefficients are the uncorrected ones, and "
        "the paper's corrected estimate is (1 + lambda_2) times them. l1_ratio = 0 equals ridge only at "
        "alpha_ridge = n * alpha on the standardised training design.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT RUN (close-only staged panels can run it; none was run here)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="regression",
    purpose=("Does a stated linear model, fitted on past sessions only, predict the next horizon sessions' return of a "
             "stated target security better than an interpretable baseline, and is the answer stable enough to be "
             "believed?"),
    inputs=("close (EGP per share, unadjusted, close-to-close simple and log returns)",
            "withheld masks (a withheld return is NaN, never adjusted)"),
    timing=("daily sessions; features from sessions <= t; the target spans (t, t+horizon]; a single chronological split "
            "with a purge of at least the horizon and an optional embargo, so no training target window overlaps a "
            "test feature session"),
    comparable=("oos_ic", "oos_r2"),
    evidence="NUMERICALLY_VERIFIED")


# ----------------------------------------------------------------------------------------------- features and target
def forward_return(panel: ResearchPanel, target: str, horizon: int) -> pd.Series:
    """``y_t = c_{t+h} / c_t - 1``, compounded from the ``horizon`` usable one-session returns that FOLLOW session
    ``t``: NaN when any of them is missing or withheld, so a gap or a mask is never bridged.

    This is ``momentum.forward_returns``' definition, computed FORWARD (a trailing rolling sum shifted back by
    ``horizon``) instead of by reversing the series. The reason is a measured one, not a preference: a reversed
    ``rolling`` keeps a running accumulator that starts at the END of the sample, so every forward return inherits a
    last-bits dependence on the whole tail, and replacing the test window perturbs training targets at the 1e-17 level.
    Computed forward, a change at session ``s`` can only reach rows ``t`` with ``t < s <= t + h`` — exactly the rows
    the purge removes — so the chronological guarantee is bit-exact, not merely exact in expectation."""
    r = panel.returns()[target]
    return np.expm1(np.log1p(r).rolling(horizon, min_periods=horizon).sum().shift(-horizon))


def trailing_return(panel: ResearchPanel, target: str, horizon: int) -> pd.Series:
    """The ``horizon``-session simple return ENDING at each session, ``c_t / c_{t-h} - 1``, compounded from ``horizon``
    usable one-session returns: NaN when any of them is missing or withheld. The trailing mirror of
    :func:`egxlab.quant.momentum.forward_returns` (which has no trailing counterpart); gaps are never bridged."""
    r = panel.returns()[target]
    return np.expm1(np.log1p(r).rolling(horizon, min_periods=horizon).sum())


def feature_matrix(panel: ResearchPanel, target: str, lags: list[int], vol_window: int, mom_window: int
                   ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The causal feature matrix and its definitions. Every column at session t uses sessions <= t only."""
    r = panel.returns()[target]
    lr = panel.log_returns()[target]
    cols: dict[str, pd.Series] = {}
    defs: list[dict[str, Any]] = []
    for k in lags:
        name = f"ret_lag{k}_lb{k + 1}"
        cols[name] = r.shift(k)
        defs.append({"feature": name, "kind": "lagged return", "lookback_sessions": k + 1,
                     "uses_sessions": f"t-{k}-1 .. t-{k}",
                     "definition": f"one-session simple return ending at session t-{k}"})
    name = f"vol{vol_window}_lb{vol_window + 1}"
    cols[name] = lr.rolling(vol_window, min_periods=vol_window).std(ddof=1)
    defs.append({"feature": name, "kind": "rolling volatility", "lookback_sessions": vol_window + 1,
                 "uses_sessions": f"t-{vol_window} .. t",
                 "definition": f"sample standard deviation (ddof 1) of the {vol_window} one-session log returns "
                               f"ending at t"})
    name = f"mom{mom_window}_lb{mom_window + 1}"
    cols[name] = lr.rolling(mom_window, min_periods=mom_window).sum()
    defs.append({"feature": name, "kind": "rolling momentum", "lookback_sessions": mom_window + 1,
                 "uses_sessions": f"t-{mom_window} .. t",
                 "definition": f"cumulative log return over the {mom_window} sessions ending at t (positive = momentum, "
                               f"negative = mean reversion)"})
    peers = [s for s in panel.securities if s != target]
    if len(peers) >= 2:
        pr = panel.returns()[peers]
        n_usable = pr.notna().sum(axis=1)
        name = "peer_mean_lb2"
        cols[name] = pr.mean(axis=1, skipna=True).where(n_usable >= 2)
        defs.append({"feature": name, "kind": "cross-sectional peer mean", "lookback_sessions": 2,
                     "uses_sessions": "t-1 .. t (per peer)",
                     "definition": "equal-weight mean of the peers' one-session simple returns ending at t, the target "
                                   "excluded from its own peer mean; at least two peers must have a usable return"})
    return pd.DataFrame(cols, index=panel.close.index), pd.DataFrame(defs)


def study_rows(panel: ResearchPanel, target: str, horizon: int, lags: list[int], vol_window: int, mom_window: int
               ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The complete rows: features, the forward target and the trailing return, on sessions where all three exist.

    A row is kept only when every feature, the forward ``horizon``-session target AND the trailing ``horizon``-session
    return are present, so every model and every baseline is scored on exactly the same rows. Nothing is filled."""
    feats, defs = feature_matrix(panel, target, lags, vol_window, mom_window)
    empty = [c for c in feats.columns if int(feats[c].notna().sum()) == 0]
    if empty:
        raise MethodRefused(
            f"feature(s) {empty} are never computable on this panel: the lookback needs more usable sessions than the "
            f"panel has ({len(panel.sessions)} sessions, {int(panel.returns()[target].notna().sum())} usable returns of "
            f"{target}); shorten lags/vol_window/mom_window or supply a longer history")
    out = feats.copy()
    out["target"] = forward_return(panel, target, horizon)
    out["previous"] = trailing_return(panel, target, horizon)
    out = out.dropna(how="any")
    if len(out) == 0:
        counts = {c: int(feats[c].notna().sum()) for c in feats.columns}
        raise MethodRefused(
            f"no session has a complete feature row, a complete forward {horizon}-session target and a complete "
            f"trailing {horizon}-session return (non-missing feature counts {counts}, usable returns "
            f"{int(panel.returns()[target].notna().sum())}): shorten the horizon or the lookbacks, or supply a longer "
            f"history")
    return out, defs


# ----------------------------------------------------------------------------------------------- chronology
def train_rows_for(session_pos: np.ndarray, first_test_row: int, horizon: int, purge: int, embargo: int = 0
                   ) -> tuple[np.ndarray, int, int]:
    """Training row indices admissible for a fit whose first test row is ``first_test_row``, and what each rule removed.

    A training row at session position ``t`` has a target window ``[t, t + horizon]``. It is admissible only when

    * ``t + horizon < first_test`` — the target-overlap rule: no training target window reaches the first test row's
      feature session (and therefore none reaches any later test row's, the positions being sorted), and
    * ``t < first_test - purge - embargo`` — the stated purge and embargo, which are at least as strict.

    Rows at or after the origin are never training rows. Nothing else is a rule."""
    s = np.asarray(session_pos, dtype=int)
    first = int(s[first_test_row])
    before = np.arange(len(s)) < int(first_test_row)
    overlap = (s + int(horizon)) >= first
    within = s >= (first - int(purge) - int(embargo))
    ok = ~(overlap | within) & before
    return (np.flatnonzero(ok), int((overlap & before).sum()), int((within & ~overlap & before).sum()))


def _blocks(n_rows: int, n_train: int, refit_every: int) -> list[tuple[int, int]]:
    """(start, stop) row ranges of the test blocks: one block, or rolling origins of ``refit_every`` rows."""
    if not refit_every:
        return [(n_train, n_rows)]
    return [(a, min(a + refit_every, n_rows)) for a in range(n_train, n_rows, refit_every)]


# ----------------------------------------------------------------------------------------------- fitting
def _standardised_slopes(coef: np.ndarray, sd: np.ndarray, sy: float) -> np.ndarray:
    """A raw-scale slope expressed per one standard deviation of its feature, in standard deviations of the target:
    ``coef * sd_j / sy``. The one scale on which a slope means the same thing across features and across panels."""
    return np.asarray(coef, dtype=float) * np.asarray(sd, dtype=float) / sy


# ----------------------------------------------------------------------------------------------- inference guards
SE_CONVENTION = (
    "classical homoskedastic OLS standard errors: sigma^2 = SSR/(n - k) and Cov = sigma^2 (X'X)^-1, t-statistics on "
    "n - k degrees of freedom (the statsmodels OLS defaults). These are NOT HC0/HC1/HC2/HC3 and NOT a "
    "Newey-West/HAC covariance - on one fixture the same slope's SE differed by 5.0e-3 / 4.6e-3 / 4.5e-3 / 4.1e-3 from "
    "HC0-3 and by 9.2e-3 from HAC - and they are only valid when the errors are independent and homoskedastic.")

RANK_TOL = 1e-10      # a pivot this small relative to the largest one is a dependence, not a direction to estimate
# A design conditioned above this is full rank only in name. The reason is the solver, not the statistics: the normal
# equations square the condition number, so at 1e6 the OLS system keeps about four of float64's fifteen digits and the
# standard errors are rounding as much as sampling. Calibrated against this engine's own feature matrices, where the
# largest measured value is 18.1 (synthetic panels, 13.7-18.1 over 6-9 columns); a 1e-9 noise twin measures 3.3e7.
CONDITION_WARN = 1e6


def design_identification(Xc: np.ndarray) -> dict[str, Any]:
    """Which columns of a design are SEPARATELY ESTIMABLE, from a pivoted QR factorisation.

    ``numpy.linalg.pinv`` - which is what the least-squares path falls back to when ``X'X`` is singular - happily
    returns a coefficient vector for a rank-deficient design, and what it returns is not an estimate. Measured on this
    host, against a fixture whose true second slope is -0.1997: duplicating that column exactly splits the slope as
    -0.0998 on BOTH copies, SE 0.0198 each, ``t = -5.05`` on each, so the coefficient is halved and the inference is
    double-counted; giving it a 1e-9 relative noise twin returns slopes of +8.1e5 and -8.1e5 with SE 3.9e5 each and
    ``t = +/-2.07`` - two enormous opposite "significant" coefficients that only sum to the real one.

    The pivots of ``R`` from a column-pivoted QR give a maximal independent set of columns: the first ``rank`` pivots
    are the columns that carry the design, and a column outside that set is not separately identified - its
    coefficient is a property of the solver's tie-break, not of the data. The tolerance is relative to the largest
    pivot, so a genuinely collinear column and a numerically collinear one (1e-12 perturbation) are both excluded.

    What the fields mean. ``design_rank`` / ``identified_columns`` are the verdict; ``rank_deficient`` is its boolean
    form. ``design_condition`` is the conditioning of the RETAINED sub-design (largest pivot over smallest kept
    pivot) - it is not infinite when the design is rank-deficient, because the collapsed direction was dropped from it,
    so read it together with ``dropped_pivot_ratio``: that is the largest dropped pivot as a share of the largest
    pivot overall, and it measures how far below ``RANK_TOL`` the collapsed column sits (measured here: an exact
    duplicate at 9.0e-17, a 1.3e-13-shifted twin at 1.1e-16, a 1e-12-noise twin at 3.0e-11). ``near_singular`` is
    ``design_condition > CONDITION_WARN``: the case the tolerance cannot see - a 1e-9-noise twin is full rank at
    condition 3.3e7, so its two twins differ by nine of fifteen significant digits and the reported error bars carry
    the rounding of a near-dependence alongside the sampling error."""
    A = np.asarray(Xc, dtype=float)
    if A.ndim != 2:
        raise ValueError(f"design_identification needs a 2-D design, got shape {A.shape}")
    from scipy import linalg
    n_rows, n_cols = A.shape
    if n_cols == 0:
        return {"design_rank": 0, "n_design_columns": 0, "identified_columns": np.empty(0, dtype=bool),
                "design_condition": None, "dropped_pivot_ratio": None, "near_singular": False,
                "rank_deficient": False}
    # The pivot ratios are only meaningful on a unitless design: one column expressed in basis points instead of
    # returns has a raw condition number of 1.0e6 on this fixture without any dependence in it at all, which would
    # read as near-singular. Scaling a column scales its pivot by the same factor, so the rank verdict is unchanged
    # and the measured conditioning is 3.33 either way; what is left is geometry.
    col_scale = np.max(np.abs(A), axis=0)
    col_scale[col_scale <= 0] = 1.0
    _, r_, piv = linalg.qr(A / col_scale, pivoting=True, mode="economic")
    diag = np.abs(np.diag(r_))
    if not np.isfinite(diag).all() or diag[0] <= 0:
        return {"design_rank": 0, "n_design_columns": int(n_cols),
                "identified_columns": np.zeros(n_cols, dtype=bool), "design_condition": None,
                "dropped_pivot_ratio": None, "near_singular": False, "rank_deficient": True,
                "identification_note": "the design has no non-degenerate direction at all"}
    keep = int(min(n_rows, n_cols))
    rank = int(np.count_nonzero(diag[:keep] > RANK_TOL * diag[0]))      # pivots descend, so the count is a prefix
    identified = np.zeros(n_cols, dtype=bool)
    identified[piv[:rank]] = True
    cond = float(diag[0] / diag[rank - 1])
    dropped = float(diag[rank] / diag[0]) if rank < n_cols else None
    near_singular = cond > CONDITION_WARN
    return {"design_rank": rank, "n_design_columns": int(n_cols), "identified_columns": identified,
            "design_condition": cond, "dropped_pivot_ratio": dropped,
            "near_singular": near_singular,
            "rank_deficient": bool(rank < n_cols),
            "identification_note": (
                f"{n_cols - rank} of {n_cols} design columns are not separately identified at pivot tolerance "
                f"{RANK_TOL:g} of the largest pivot (the largest dropped pivot is {dropped:.3g} of it); their "
                f"coefficients and standard errors are a solver tie-break, not an estimate"
                if rank < n_cols else
                ("every design column is separately identified" +
                 (f" - but the sub-design is conditioned at {cond:.3g}, above {CONDITION_WARN:g}: the slopes are "
                  f"formally identified and their standard errors are dominated by float rounding of a near-dependence"
                  if near_singular else "")))}


def residual_diagnostics(resid: np.ndarray, n_params: int, lags: int = 5) -> dict[str, Any]:
    """Serial-dependence screens on the TRAINING residuals: Durbin-Watson, the first residual autocorrelations, and a
    Ljung-Box statistic.

    These are screens, not tests of the classical null. Ljung-Box is derived for the true errors of a process, and OLS
    residuals are not those: they are orthogonalised against the design, which shrinks the low-order
    autocorrelations. So a passing screen is weaker evidence than the p-value suggests, and a failing one is worth
    reading as a warning about the standard errors, which assume independent errors (``SE_CONVENTION``).

    The measured consequence of ignoring this, through this engine's own ``fit_model``: nominal-95 per cent interval
    coverage is 0.9475 on iid errors but falls to 0.8675 at residual autocorrelation rho=0.3 and 0.7150 at rho=0.6
    with persistent (AR(1), phi=0.9) regressors. The point estimates stay unbiased; the reported uncertainty does not."""
    e = np.asarray(resid, dtype=float)
    e = e[np.isfinite(e)]
    n = e.size
    out: dict[str, Any] = {"resid_n": int(n), "durbin_watson": None, "resid_acf": {}, "ljung_box_lags": lags,
                           "ljung_box_p": None, "resid_screen": "not computed (too few residuals)"}
    if n <= n_params + 2:
        return out
    ss = float(np.sum(e ** 2))
    if ss <= 0:
        out["resid_screen"] = "the training residuals are identically zero: no screen is defined"
        return out
    out["durbin_watson"] = float(np.sum(np.diff(e) ** 2) / ss)
    ec = e - float(np.mean(e))
    den = float(np.sum(ec ** 2))
    for L in range(1, min(lags, n - 1) + 1):
        out["resid_acf"][f"lag{L}"] = float(np.sum(ec[:-L] * ec[L:]) / den)
    # Ljung-Box, computed here rather than borrowed: the formula is two lines and the residual-versus-error caveat
    # above is the part that matters, not the arithmetic.
    L = min(lags, n - 1)
    q = float(n * (n + 2) * sum(out["resid_acf"][f"lag{k}"] ** 2 / (n - k) for k in range(1, L + 1)))
    out["ljung_box_stat"] = q
    out["ljung_box_p"] = float(sps.chi2.sf(q, L))
    out["resid_screen"] = ("the residuals are consistent with no serial dependence at these lags (a screen, not a "
                           "test: see the docstring)" if out["ljung_box_p"] > 0.05 else
                           "the training residuals are serially dependent: the classical standard errors below are "
                           "invalid for this sample and the coverage they promise is optimistic")
    return out


def fit_model(model_id: str, Xtr: np.ndarray, ytr: np.ndarray, Xte: np.ndarray, *, alpha: float = 0.05,
              l1_ratio: float = 0.5, previous_test: np.ndarray | None = None) -> dict[str, Any]:
    """Fit ONE model on the training rows only and predict the test rows. The only place any fitting happens.

    The standardisation (mean and scale, of the features and — for the penalised fits — of the target) is computed on
    the training rows and applied to the test rows: nothing about ``Xte`` or the test target reaches the scaler, and
    the scaler is returned so a caller can prove it. ``previous_test`` is used only by ``baseline_previous`` and is the
    trailing ``horizon``-session return at each test row (known at that row's close), not a fitted quantity.
    Coefficients are returned on the raw feature scale, with ``coef_standardised`` = the slope per one standard
    deviation of the feature in standard deviations of the target (so slopes are comparable across features and
    panels). Standard errors and t-statistics exist only for ``ols``, under ``SE_CONVENTION``, and are NaN for a
    column the design does not separately identify; every linear fit also carries ``design_identification`` output
    and ``residual_diagnostics`` on its own training residuals."""
    Xtr = np.asarray(Xtr, dtype=float)
    ytr = np.asarray(ytr, dtype=float)
    Xte = np.asarray(Xte, dtype=float)
    if Xtr.ndim != 2 or Xte.ndim != 2 or Xtr.shape[1] != Xte.shape[1]:
        raise MethodRefused(f"design shapes {Xtr.shape} and {Xte.shape} do not match a training/test split")
    mu = Xtr.mean(axis=0)
    sd = Xtr.std(axis=0, ddof=0)
    const = ~np.isfinite(sd) | (sd <= 0)
    sd = np.where(const, 1.0, sd)
    my = float(np.mean(ytr))
    sy = float(np.std(ytr, ddof=0))
    sy = sy if math.isfinite(sy) and sy > 0 else 1.0
    p = Xtr.shape[1]
    out: dict[str, Any] = {"model": model_id, "scaler_mean": mu, "scaler_scale": sd, "constant_in_train": const,
                           "coef": np.zeros(p), "intercept": 0.0, "coef_standardised": np.zeros(p),
                           "std_error": np.full(p, np.nan), "t_stat": np.full(p, np.nan),
                           "intercept_std_error": float("nan"), "intercept_t": float("nan"),
                           "converged": None, "n_iter": None, "note": "",
                           "design_rank": None, "n_design_columns": None, "identified_columns": None,
                           "design_condition": None, "dropped_pivot_ratio": None, "near_singular": None, "rank_deficient": None, "identification_note": None,
                           "resid_diag": None, "se_convention": None, "solver_agreed_rank_deficient": None,
                           "refit_on_identified_subdesign": False}
    if model_id == "baseline_zero":
        out["pred"] = np.zeros(len(Xte))
        out["note"] = "predicts exactly 0 for every test row (no fitted parameter)"
        return out
    if model_id == "baseline_mean":
        mean = float(np.mean(ytr))
        out["pred"] = np.full(len(Xte), mean)
        out["intercept"] = mean
        out["note"] = f"predicts the training mean {mean!r} for every test row (no feature slope)"
        return out
    if model_id == "baseline_previous":
        if previous_test is None:
            raise MethodRefused("baseline_previous needs the trailing return of each test row; none was supplied")
        out["pred"] = np.asarray(previous_test, dtype=float)
        out["note"] = ("predicts the last observed return: the trailing horizon-session return at each row's own "
                       "feature session (known at that close), no fitted parameter")
        return out
    if model_id == "ols":
        import statsmodels.api as sm
        from statsmodels.tools.sm_exceptions import SingularMatrixWarning
        Xc = np.column_stack([np.ones(len(Xtr)), Xtr])
        ident = design_identification(Xc)
        out.update(ident)
        ok = ident["identified_columns"]
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            full = sm.OLS(ytr, Xc).fit()
        singular_warned = any(issubclass(w.category, SingularMatrixWarning) for w in caught)
        # statsmodels' own rank check and this one must agree, or one of them is wrong about the design
        out["solver_agreed_rank_deficient"] = bool(singular_warned == ident["rank_deficient"])
        # Masking only the dropped column is not enough: on a degenerate design the pinv fit SPLITS one slope between
        # the twins, so the twin it keeps carries half the coefficient and a meaningless standard error (measured here:
        # 3.9e8 on a 1e-12-perturbed design, 0.0395 on the same data's maximal independent sub-design). Re-fit on that
        # sub-design and scatter its parameters back into full-length arrays; the dropped entries stay NaN.
        n_kept = int(np.count_nonzero(ok))
        if ident["rank_deficient"]:
            keep_idx = np.flatnonzero(ok)
            fit = sm.OLS(ytr, Xc[:, keep_idx]).fit()
            params = np.full(Xc.shape[1], np.nan)
            bse = np.full(Xc.shape[1], np.nan)
            params[keep_idx] = fit.params
            bse[keep_idx] = fit.bse
        else:
            fit, params, bse = full, np.asarray(full.params, dtype=float), np.asarray(full.bse, dtype=float)
        out["refit_on_identified_subdesign"] = bool(ident["rank_deficient"])
        out["pred"] = np.asarray(fit.predict(np.column_stack([np.ones(len(Xte)), Xte])[:, np.flatnonzero(ok)]),
                                 dtype=float)
        out["intercept"] = float(params[0])
        out["coef"] = np.asarray(params[1:], dtype=float)
        est = np.asarray(bse, dtype=float)
        out["intercept_std_error"] = float(est[0])
        out["intercept_t"] = (float(out["intercept"] / est[0]) if ok[0] and est[0] > 0 else float("nan"))
        out["std_error"] = est[1:]
        out["t_stat"] = np.where(ok[1:], out["coef"] / np.where(est[1:] > 0, est[1:], np.nan), np.nan)
        out["resid_diag"] = residual_diagnostics(np.asarray(fit.resid, dtype=float), n_params=n_kept)
        out["se_convention"] = SE_CONVENTION
        out["coef_standardised"] = _standardised_slopes(out["coef"], sd, sy)
        out["note"] = ("statsmodels OLS on the raw (unstandardised) design with a constant: the parameters are the "
                       "library's, fitted on training rows only. " + SE_CONVENTION + " "
                       + ident["identification_note"]
                       + (" The fit was re-run on the maximal independent sub-design, so the retained coefficients are "
                          "those of that sub-design; the dropped columns are reported as NaN."
                          if out["refit_on_identified_subdesign"] else "")
                       + " " + out["resid_diag"]["resid_screen"]
                       + ("" if out["solver_agreed_rank_deficient"] else
                          " Note: this rank check and statsmodels' own SingularMatrixWarning disagree on this design - "
                          "it sits on the borderline where a dependence is numerical rather than exact, which is "
                          "itself a reason not to trust an inference drawn from it."))
        return out
    if model_id in ("ridge", "lasso", "elastic_net"):
        from sklearn.exceptions import ConvergenceWarning
        from sklearn.linear_model import ElasticNet, Lasso, Ridge
        Ztr, Zte = (Xtr - mu) / sd, (Xte - mu) / sd
        yz = (ytr - my) / sy
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            if model_id == "ridge":
                est: Any = Ridge(alpha=float(alpha), fit_intercept=True)
            elif model_id == "lasso":
                est = Lasso(alpha=float(alpha), fit_intercept=True, max_iter=50000, tol=1e-10, selection="cyclic")
            else:
                est = ElasticNet(alpha=float(alpha), l1_ratio=float(l1_ratio), fit_intercept=True, max_iter=50000,
                                 tol=1e-10, selection="cyclic")
            est.fit(Ztr, yz)
        coef_z = np.asarray(est.coef_, dtype=float)
        raw = coef_z * sy / sd
        out["pred"] = my + sy * np.asarray(est.predict(Zte), dtype=float)
        out["coef"] = raw
        out["coef_standardised"] = coef_z
        out["intercept"] = my + sy * float(est.intercept_) - float(np.sum(raw * mu))
        n_iter = getattr(est, "n_iter_", None)
        out["n_iter"] = int(np.max(np.atleast_1d(n_iter))) if n_iter is not None else None
        out["converged"] = not any(issubclass(w.category, ConvergenceWarning) for w in caught)
        ident = design_identification(np.column_stack([np.ones(len(Xtr)), Xtr]))
        out.update(ident)
        # no classical inference is claimed for a penalised fit, so no coefficient is masked as unidentified; the rank
        # is reported because the PENALTY, not the data, is what decides between collinear columns here.
        resid = ytr - (my + sy * np.asarray(est.predict(Ztr), dtype=float))
        out["resid_diag"] = residual_diagnostics(resid, n_params=1 + p)
        out["note"] = (f"{model_id} fitted on the standardised design (features AND target standardised on the training "
                       f"rows, so alpha does not depend on the panel's return scale; alpha={alpha!r}"
                       + (f", l1_ratio={l1_ratio!r}" if model_id == "elastic_net" else "")
                       + "); the reported coefficient is the equivalent RAW-scale slope, and no standard error is "
                         "reported because the penalised estimator's sampling distribution is not the OLS one. "
                       + ("This is the NAIVE elastic net of Zou & Hastie (2005): the corrected estimate is "
                          "(1 + lambda_2) times these coefficients. " if model_id == "elastic_net" else "")
                       + ident["identification_note"] + (f" With collinear columns the penalty picks among them: "
                                                           f"which column gets the coefficient is a property of alpha "
                                                           f"and l1_ratio, not of the data."
                                                           if ident["rank_deficient"] else ""))
        return out
    raise MethodRefused(f"unknown model {model_id!r}: the approved models are {', '.join(MODEL_IDS)}")


# ----------------------------------------------------------------------------------------------- metrics
def _spearman(a: np.ndarray, b: np.ndarray) -> float:
    """Spearman rank correlation over the rows where both are finite; NaN when undefined (fewer than 3 rows, or a
    constant side)."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    m = np.isfinite(a) & np.isfinite(b)
    if int(m.sum()) < 3:
        return float("nan")
    ra, rb = sps.rankdata(a[m]), sps.rankdata(b[m])
    if float(np.std(ra)) == 0.0 or float(np.std(rb)) == 0.0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def _r2(y: np.ndarray, pred: np.ndarray) -> float:
    """1 - SSE / SST around the TEST window's own mean (so it can be negative; no training quantity enters)."""
    m = np.isfinite(y) & np.isfinite(pred)
    if int(m.sum()) < 2:
        return float("nan")
    yy, pp = y[m], pred[m]
    sst = float(np.sum((yy - yy.mean()) ** 2))
    if sst <= 0:
        return float("nan")
    return 1.0 - float(np.sum((yy - pp) ** 2)) / sst


def _hit_rate(y: np.ndarray, pred: np.ndarray) -> tuple[float, int]:
    """Share of rows whose forecast and realised return share a sign, over rows where both are non-zero."""
    m = np.isfinite(y) & np.isfinite(pred) & (pred != 0) & (y != 0)
    if not bool(m.any()):
        return float("nan"), 0
    return float(np.mean(np.sign(pred[m]) == np.sign(y[m]))), int(m.sum())


def _interval(vals: np.ndarray, level: float = CI_LEVEL) -> tuple[float, float]:
    """Percentile interval over the finite bootstrap replicates; withheld (NaN, NaN) when too few are finite."""
    v = np.asarray(vals, dtype=float)
    v = v[np.isfinite(v)]
    if len(v) < MIN_BOOT_FINITE:
        return float("nan"), float("nan")
    a = (1.0 - level) / 2.0
    return float(np.quantile(v, a)), float(np.quantile(v, 1.0 - a))


def _iso(d: Any) -> str:
    """A session label as an ISO date, whatever the panel's index holds (the panel's index may hold date objects)."""
    return pd.Timestamp(d).date().isoformat()


def _clean(d: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe: numpy scalars to Python, non-finite floats to None."""
    out: dict[str, Any] = {}
    for k, v in d.items():
        if isinstance(v, (bool, np.bool_)):
            out[k] = bool(v)
        elif isinstance(v, (np.integer,)):
            out[k] = int(v)
        elif isinstance(v, (float, np.floating)):
            out[k] = float(v) if math.isfinite(float(v)) else None
        elif isinstance(v, (list, tuple)):
            out[k] = [float(x) if isinstance(x, (float, np.floating)) else x for x in v]
        else:
            out[k] = v
    return out


# ----------------------------------------------------------------------------------------------- the study
@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: Any) -> EngineResult:
    if not panel.securities:
        raise MethodRefused("the panel has no securities, so there is nothing to regress: this is a refusal about the "
                            "data, not a caller error")
    target = p["target"] or panel.securities[0]
    if target not in panel.securities:
        raise MethodRefused(f"target {target!r} is not in the panel; it holds {panel.securities[:20]}")
    models = list(dict.fromkeys(p["models"]))
    if not models:
        raise MethodRefused(f"no model requested: name at least one of {', '.join(MODEL_IDS)}")
    unknown = [m for m in models if m not in MODEL_IDS]
    if unknown:
        raise MethodRefused(f"unknown model(s) {unknown}: the approved models are {', '.join(MODEL_IDS)}")
    lags: list[int] = []
    for v in p["lags"]:
        if float(v) != int(v) or int(v) < 1:
            raise MethodRefused(f"lags must be whole session counts of at least 1, got {v!r}")
        lags.append(int(v))
    lags = sorted(set(lags))
    if not lags:
        raise MethodRefused("lags is empty: there would be no lagged-return feature")
    h = int(p["horizon"])
    n_sessions = len(panel.sessions)
    if h >= n_sessions:
        raise MethodRefused(f"horizon {h} sessions is not shorter than the panel's {n_sessions} sessions: no forward "
                            f"return exists, so nothing can be predicted")
    purge = h if int(p["purge"]) < 0 else int(p["purge"])
    if purge < h:
        raise MethodRefused(f"purge {purge} is shorter than the horizon {h}: training targets would overlap the test "
                            f"features and the fit would see part of the answer; use purge >= horizon")
    embargo = int(p["embargo"])
    refit = int(p["refit_every"])
    if 0 < refit < MIN_TEST_ROWS:
        raise MethodRefused(f"refit_every {refit} is neither 0 (one fit) nor at least {MIN_TEST_ROWS} test sessions: a "
                            f"shorter block has too few rows to score")

    rows, defs = study_rows(panel, target, h, lags, p["vol_window"], p["mom_window"])
    feature_cols = [c for c in rows.columns if c not in ("target", "previous")]
    X = rows[feature_cols].to_numpy(dtype=float)
    y = rows["target"].to_numpy(dtype=float)
    prev = rows["previous"].to_numpy(dtype=float)
    n = len(rows)
    min_train = int(p["min_train_rows"])
    if n < min_train + MIN_TEST_ROWS:
        raise MethodRefused(f"only {n} rows have a complete feature set, a complete forward {h}-session target and a "
                            f"complete trailing {h}-session return; min_train_rows {min_train} plus {MIN_TEST_ROWS} test "
                            f"rows are required. Shorten the horizon or the lookbacks, or supply a longer history")
    k = int(n * float(p["train_fraction"]))
    if k < min_train:
        raise MethodRefused(f"the split leaves {k} training rows, below min_train_rows {min_train}: raise "
                            f"train_fraction or lower min_train_rows")
    if n - k < MIN_TEST_ROWS:
        raise MethodRefused(f"the split leaves {n - k} test rows, below the {MIN_TEST_ROWS} needed to score: lower "
                            f"train_fraction")
    session_pos = panel.close.index.get_indexer(rows.index)
    if (session_pos < 0).any():
        raise MethodRefused("the usable rows are not on the panel's session index")
    n_feat = len(feature_cols)
    if k <= n_feat + 1:
        raise MethodRefused(f"{k} training rows cannot estimate {n_feat} features plus an intercept: supply more "
                            f"history or fewer features")

    blocks = _blocks(n, k, refit)
    pred = {m: np.full(n, np.nan) for m in models}
    trials: list[dict[str, Any]] = []
    coef_rows: list[dict[str, Any]] = []
    scaler_rows: list[dict[str, Any]] = []
    first_block: dict[str, Any] = {}
    first_fit_inference: dict[str, Any] = {}
    first_train: np.ndarray = np.zeros(0, dtype=int)
    n_fits = 0
    for bi, (b0, b1) in enumerate(blocks):
        tr, dropped_overlap, dropped_embargo = train_rows_for(session_pos, b0, h, purge, embargo)
        if len(tr) <= n_feat + 1:
            raise MethodRefused(f"block {bi} (test rows {b0}-{b1 - 1}) keeps only {len(tr)} training rows for {n_feat} "
                                f"features plus an intercept: raise train_fraction, lower the purge/embargo or supply "
                                f"more history")
        te = np.arange(b0, b1)
        # every block, not only the first: a later expanding window can be constant where the first was not (a run of
        # identical forward returns at the end of the training history), and pinv would fit it silently.
        if float(np.std(y[tr], ddof=0)) <= 0.0:
            raise MethodRefused(f"block {bi} (test rows {b0}-{b1 - 1}) has a constant target over its {len(tr)} "
                                f"training rows (every value is {float(y[tr][0])!r}): a regression cannot be estimated "
                                f"and R2 and the information coefficient are undefined. Supply a series whose forward "
                                f"return varies, or lower train_fraction so the window is not degenerate")
        if bi == 0:
            first_train = tr
            first_block = {"train_rows": int(len(tr)), "dropped_overlap": dropped_overlap,
                           "dropped_embargo": dropped_embargo,
                           "train_first_session": _iso(rows.index[tr[0]]),
                           "train_last_session": _iso(rows.index[tr[-1]]),
                           "test_first_session": _iso(rows.index[b0]),
                           "test_last_session": _iso(rows.index[n - 1])}
        for m in models:
            params_txt = "none" if m in BASELINES or m == "ols" else (
                f"alpha={p['alpha']!r}" + (f", l1_ratio={p['l1_ratio']!r}" if m == "elastic_net" else ""))
            try:
                res = fit_model(m, X[tr], y[tr], X[te], alpha=p["alpha"], l1_ratio=p["l1_ratio"],
                                previous_test=prev[te])
            except Exception as e:  # noqa: BLE001 - a failed fit is a recorded trial, never a silent gap
                n_fits += 1
                trials.append({"trial_id": len(trials) + 1, "model": m, "block": bi, "params": params_txt,
                               "n_train_rows": int(len(tr)), "n_test_rows": int(len(te)), "metric_name": "oos_ic",
                               "metric": float("nan"), "status": "FAILED", "note": f"{type(e).__name__}: {e}"[:300]})
                continue
            n_fits += 1
            pred[m][te] = res["pred"]
            ic_block = _spearman(y[te], res["pred"])
            trials.append({"trial_id": len(trials) + 1, "model": m, "block": bi, "params": params_txt,
                           "n_train_rows": int(len(tr)), "n_test_rows": int(len(te)), "metric_name": "oos_ic",
                           "metric": ic_block, "status": "FIT", "note": res["note"][:300]})
            if m in LINEAR:
                ident = res["identified_columns"]
                for j, f in enumerate(["const", *feature_cols]):
                    coef_rows.append({
                        "block": bi, "model": m, "feature": f,
                        "coefficient": float(res["intercept"]) if j == 0 else float(res["coef"][j - 1]),
                        "coefficient_standardised": (float("nan") if j == 0
                                                     else float(res["coef_standardised"][j - 1])),
                        "std_error": float(res["intercept_std_error"]) if j == 0 else float(res["std_error"][j - 1]),
                        "t_statistic": float(res["intercept_t"]) if j == 0 else float(res["t_stat"][j - 1]),
                        "separately_identified": (bool(ident[j]) if ident is not None else None),
                        "converged": res["converged"], "basis": res["note"],
                        "se_convention": res["se_convention"] or "no classical standard error is reported for this "
                                                                "estimator (penalised or baseline)"})
                if bi == 0 and m == "ols" and res["resid_diag"] is not None:
                    first_fit_inference = {"model": m, "design_rank": res["design_rank"],
                                          "n_design_columns": res["n_design_columns"],
                                          "rank_deficient": res["rank_deficient"],
                                          "solver_agreed_rank_deficient": res["solver_agreed_rank_deficient"],
                                          "refit_on_identified_subdesign": res["refit_on_identified_subdesign"],
                                          "design_condition": res["design_condition"],
                                          "near_singular": res["near_singular"],
                                          "dropped_pivot_ratio": res["dropped_pivot_ratio"],
                                          "identification_note": res["identification_note"],
                                          "n_unidentified": int(np.count_nonzero(~res["identified_columns"]))
                                          if res["identified_columns"] is not None else None,
                                          **{k: v for k, v in res["resid_diag"].items() if k != "resid_acf"},
                                          **{f"resid_{k}": v for k, v in res["resid_diag"]["resid_acf"].items()}}
            if m == models[0]:
                # the scaler is a function of the training rows alone, so it is the same for every model of a block
                for j, f in enumerate(feature_cols):
                    scaler_rows.append({"block": bi, "feature": f, "mean": float(res["scaler_mean"][j]),
                                        "scale": float(res["scaler_scale"][j]),
                                        "constant_in_train": bool(res["constant_in_train"][j])})

    y_test = y[k:]
    n_test = len(y_test)
    pred_test = {m: pred[m][k:] for m in models}
    # seed=None and seed=0 are different statements: one is "the caller fixed nothing", the other "the caller fixed 0".
    boot_seed = 0 if seed is None else int(seed)
    boot = block_bootstrap_indices(n_test, p["block_len"], p["n_boot"], "stationary", boot_seed)
    ic = np.full(len(models), np.nan)
    mae = np.full(len(models), np.nan)
    r2 = np.full(len(models), np.nan)
    hit = np.full(len(models), np.nan)
    hit_n = np.zeros(len(models), dtype=int)
    distinct = np.zeros(len(models), dtype=int)
    ic_boot = np.full((len(boot), len(models)), np.nan)
    mae_boot = np.full((len(boot), len(models)), np.nan)
    for j, m in enumerate(models):
        pr = pred_test[m]
        finite = np.isfinite(pr) & np.isfinite(y_test)
        distinct[j] = int(len(np.unique(pr[finite]))) if bool(finite.any()) else 0
        ic[j] = _spearman(y_test, pr)
        if bool(finite.any()):
            mae[j] = float(np.mean(np.abs(y_test[finite] - pr[finite])))
        r2[j] = _r2(y_test, pr)
        hit[j], hit_n[j] = _hit_rate(y_test, pr)
    for b in range(len(boot)):
        idx = boot[b]
        yb = y_test[idx]
        for j, m in enumerate(models):
            pb = pred_test[m][idx]
            ic_boot[b, j] = _spearman(yb, pb)
            ok = np.isfinite(yb) & np.isfinite(pb)
            if bool(ok.any()):
                mae_boot[b, j] = float(np.mean(np.abs(yb[ok] - pb[ok])))

    zero_j = models.index("baseline_zero") if "baseline_zero" in models else None
    metric_rows: list[dict[str, Any]] = []
    for j, m in enumerate(models):
        lo, hi = _interval(ic_boot[:, j])
        n_fin = int(np.sum(np.isfinite(ic_boot[:, j])))
        se = (math.sqrt(max(0.0, 1.0 - ic[j] ** 2) / (n_test - 1)) if math.isfinite(ic[j]) and n_test > 1
              else float("nan"))
        zq = float(sps.norm.ppf(0.5 + CI_LEVEL / 2.0))
        mae_diff_zero = (mae[j] - mae[zero_j]) if zero_j is not None and math.isfinite(mae[j]) else float("nan")
        metric_rows.append({
            "model": m, "kind": "BASELINE" if m in BASELINES else "CANDIDATE", "n_rows": int(n_test),
            "pred_distinct_values": int(distinct[j]),
            "oos_r2": r2[j], "mae": mae[j], "ic": ic[j], "ic_ci_low": lo, "ic_ci_high": hi,
            "ic_boot_finite": n_fin,
            "ic_iid_se": se, "ic_iid_low": (ic[j] - zq * se) if math.isfinite(se) else float("nan"),
            "ic_iid_high": (ic[j] + zq * se) if math.isfinite(se) else float("nan"),
            "hit_rate": hit[j], "n_hit_scored": int(hit_n[j]),
            "mae_diff_vs_zero": mae_diff_zero,
            "beats_baseline_zero": (bool(mae_diff_zero < 0) if math.isfinite(mae_diff_zero) else None),
        })
    metrics = pd.DataFrame(metric_rows)

    def _best(ids: list[str]) -> int | None:
        cand = [(float(ic[models.index(m)]), -models.index(m)) for m in ids
                if math.isfinite(float(ic[models.index(m)]))]
        return -int(max(cand)[1]) if cand else None

    cand_ids = [m for m in models if m not in BASELINES] or list(models)
    best_j = _best(cand_ids)
    base_ids = [m for m in models if m in BASELINES]
    base_j = _best(base_ids)
    ic_diff = ic_diff_lo = ic_diff_hi = float("nan")
    if best_j is not None and base_j is not None:
        ic_diff = float(ic[best_j] - ic[base_j])
        ic_diff_lo, ic_diff_hi = _interval(ic_boot[:, best_j] - ic_boot[:, base_j])

    err_rows: list[dict[str, Any]] = []
    for m in models:
        if m in BASELINES:
            continue
        jm = models.index(m)
        for bm in base_ids:
            jb = models.index(bm)
            d = mae_boot[:, jm] - mae_boot[:, jb]
            lo, hi = _interval(d)
            err_rows.append({"model": m, "baseline": bm, "n_rows": int(n_test),
                             "mean_abs_error_diff": float(mae[jm] - mae[jb]),
                             "ci_low": lo, "ci_high": hi, "ci_level": CI_LEVEL,
                             "note": "mean |error| of the model MINUS the baseline's, per test row: positive = the "
                                     "model's absolute error is larger (worse); percentile block-bootstrap interval"})
    error_differential = pd.DataFrame(err_rows, columns=["model", "baseline", "n_rows", "mean_abs_error_diff",
                                                         "ci_low", "ci_high", "ci_level", "note"])

    scored = [m for m in models if math.isfinite(float(ic[models.index(m)]))]
    not_scored = [m for m in models if m not in scored]
    cand_txt, base_txt = ", ".join(cand_ids), ", ".join(base_ids)
    if len(cand_ids) == 1:
        headline_selection = (
            f"best_model, best_ic, best_ic_ci_low/high, oos_ic and oos_r2 are the figures of the 1 candidate "
            f"({cand_txt}): with 1 candidate the candidate side selects nothing, so only that candidate's own "
            f"interval is reported and it is not adjusted. baseline_model and baseline_ic still select the baseline "
            f"with the highest information coefficient on the same test window among the {len(base_ids)} requested "
            f"baseline(s) ({base_txt}); that baseline selection is not adjusted either.")
    else:
        headline_selection = (
            f"best_model, best_ic, best_ic_ci_low/high, oos_ic and oos_r2 are the figures of the single candidate "
            f"with the highest Spearman information coefficient on the test window among the {len(cand_ids)} "
            f"candidates ({cand_txt}); the reported interval is that winner's own and it is not adjusted for the "
            f"selection. baseline_model and baseline_ic choose the baseline with the highest information coefficient "
            f"on the same test window among the {len(base_ids)} requested baseline(s) ({base_txt}), also not "
            f"adjusted.")
    beats_baseline_ic_ci_note = (
        "beats_baseline_ic_ci is anti-conservative and is NOT a test of superiority. It is the lower bound of a "
        "percentile stationary-bootstrap interval on the selected candidate's information coefficient MINUS the "
        "selected baseline's, both chosen on the test window they are scored on, with no selection adjustment. Its "
        "measured null rejection rate is far above the nominal 2.5% one-sided size: 19% (candidate ols only) and 21% "
        "(four candidates) over 150 replications at h=5 with n_boot=200 (sel_probe.py), and 10.3% and 12.3% at h=1 "
        "over 300 replications with n_boot=500 (T-014 REVIEW_1.md addendum), under a null whose true information "
        "coefficient is zero, with selecting the best of several candidates adding roughly 2-4 points on top. Those "
        "probes were not re-measured by this task. Overlapping targets - not selection alone - are the largest single "
        "contributor to the excess at h=5: with baseline_previous at h=20 and n_boot=200 the U7a calibration test in "
        "the T-014 independent suite measured a declared 0.95 interval covering a true information coefficient of zero "
        "only 0.72 of the time (its IID interval 0.33). Those measurements cover only those configurations: the "
        "default h=5 with n_boot=1000 was not measured, and this is not a calibration of the flag for other horizons, "
        "panels or model sets. Correcting the intervals is OPEN and is not done by this record.")
    summary = _clean({
        "target": target, "horizon": h, "train_fraction": float(p["train_fraction"]),
        "n_usable_rows": int(n), "n_features": int(n_feat),
        "n_train_rows": int(first_block["train_rows"]), "n_test_rows": int(n_test),
        "n_train_rows_note": ("the FIRST fit's training rows; a rolling origin expands the window, so each later fit "
                              "uses more rows (see the trials artifact)"),
        "purged_sessions": int(purge), "embargo_sessions": int(embargo),
        "train_rows_dropped_by_purge": int(first_block["dropped_overlap"]),
        "train_rows_dropped_by_embargo": int(first_block["dropped_embargo"]),
        "train_first_session": first_block["train_first_session"],
        "train_last_session": first_block["train_last_session"],
        "test_first_session": first_block["test_first_session"],
        "test_last_session": first_block["test_last_session"],
        "models": models, "baselines_requested": [m for m in models if m in BASELINES],
        "models_without_defined_ic": not_scored,
        "features": feature_cols, "peer_feature": ("peer_mean_lb2" if "peer_mean_lb2" in feature_cols
                                                   else "omitted (the panel has fewer than two peers)"),
        "refit_every": int(refit), "n_blocks": len(blocks), "n_fits": int(n_fits), "n_trials": int(len(trials)),
        "n_trials_failed": int(sum(1 for t in trials if t["status"] != "FIT")),
        "hyperparameter_grid": ("none: alpha and l1_ratio are stated values, not searched; a caller who sweeps them must "
                                "count the sweep as trials"),
        "best_model": models[best_j] if best_j is not None else None,
        "best_oos_r2": float(r2[best_j]) if best_j is not None else float("nan"),
        "best_ic": float(ic[best_j]) if best_j is not None else float("nan"),
        "best_ic_ci_low": _interval(ic_boot[:, best_j])[0] if best_j is not None else float("nan"),
        "best_ic_ci_high": _interval(ic_boot[:, best_j])[1] if best_j is not None else float("nan"),
        "baseline_model": models[base_j] if base_j is not None else None,
        "baseline_ic": float(ic[base_j]) if base_j is not None else float("nan"),
        "beats_baseline_ic": (bool(ic[best_j] > ic[base_j]) if best_j is not None and base_j is not None else None),
        "best_vs_baseline_ic_diff": ic_diff,
        "ic_diff_ci_low": ic_diff_lo, "ic_diff_ci_high": ic_diff_hi,
        "beats_baseline_ic_ci": (bool(ic_diff_lo > 0) if math.isfinite(ic_diff_lo) else None),
        "headline_selection": headline_selection,
        "beats_baseline_ic_ci_note": beats_baseline_ic_ci_note,
        "oos_ic": float(ic[best_j]) if best_j is not None else float("nan"),
        "oos_r2": float(r2[best_j]) if best_j is not None else float("nan"),
        "ci_level": CI_LEVEL, "n_boot": int(p["n_boot"]), "block_len": int(p["block_len"]),
        "bootstrap": "stationary block bootstrap (research.stats.block_bootstrap_indices), seed " + str(boot_seed),
        "bootstrap_seed": boot_seed,
        "bootstrap_seed_source": ("the caller's seed" if seed is not None else
                                  "no seed was supplied, so the bootstrap defaults to seed 0; the intervals are "
                                  "reproducible but not seeded by the caller"),
        "ic_units": IC_UNITS, "overlap_note": OVERLAP_NOTE if h > 1 else "horizon 1: targets do not overlap",
        "coefficients_basis": ("fitted on training rows only; the standard errors and t-statistics are IN-SAMPLE "
                               "diagnostics of the fit under the classical homoskedastic convention (se_convention), "
                               "and are null for any column the design does not separately identify. They are not "
                               "out-of-sample evidence."),
        "se_convention": SE_CONVENTION if "ols" in models else (
            "no classical standard error is reported: none of the requested models is ols (the baselines have no "
            "slope to test and a penalised fit's sampling distribution is not the OLS one)"),
        "ols_first_fit_inference": first_fit_inference or None,
        "ols_inference_note": ("" if first_fit_inference else
                               "no ols among the requested models: no classical standard error or t-statistic is "
                               "reported anywhere in this record"),
        "status": ("PREDICTIVE STUDY: an information coefficient and forecast error, no costs, fills, capacity or "
                   "position; not executable and not a profit"),
    })
    predictions = pd.DataFrame({"actual": y_test, **{m: pred_test[m] for m in models}},
                               index=pd.Index([_iso(d) for d in rows.index[k:]], name="session"))
    segment = np.where(np.arange(n) >= k, "test", "purged")
    segment[first_train] = "train"
    features_df = pd.DataFrame(X, columns=feature_cols,
                               index=pd.Index([_iso(d) for d in rows.index], name="session"))
    features_df["first_fit_segment"] = segment
    extra_limits: list[str] = []
    if first_fit_inference:
        if first_fit_inference["rank_deficient"]:
            extra_limits.append(
                f"{first_fit_inference['n_unidentified']} of the {first_fit_inference['n_design_columns']} design "
                f"columns are not separately identified: their standard errors and t-statistics are null, and the "
                f"reported coefficients are those of a re-fit on the maximal independent sub-design")
        if first_fit_inference.get("near_singular"):
            extra_limits.append(
                f"the first fit's design is full rank but conditioned at {first_fit_inference['design_condition']:.3g} "
                f"(above {CONDITION_WARN:g}): the columns are separated by less than a few significant digits of "
                f"float64, so the standard errors of the near-dependent slopes measure rounding as much as sampling. "
                f"Drop or combine the columns before reading a t-statistic off them")
        if first_fit_inference.get("ljung_box_p") is not None and first_fit_inference["ljung_box_p"] <= 0.05:
            extra_limits.append(
                f"the first fit's training residuals are serially dependent (Durbin-Watson "
                f"{first_fit_inference['durbin_watson']:.3f}, Ljung-Box p {first_fit_inference['ljung_box_p']:.3g}): "
                f"the classical standard errors assume independent errors, and on this kind of sample nominal-95 "
                f"intervals were measured to cover only 0.87 (residual rho 0.3) to 0.72 (rho 0.6 with persistent "
                f"regressors). The point estimates are unaffected; the reported uncertainty is optimistic")
    return EngineResult(
        summary,
        {"features": features_df, "feature_definitions": defs, "predictions": predictions, "metrics": metrics,
         "trials": pd.DataFrame(trials), "coefficients": pd.DataFrame(
             coef_rows, columns=["block", "model", "feature", "coefficient", "coefficient_standardised", "std_error",
                                 "t_statistic", "separately_identified", "converged", "basis", "se_convention"]),
         "error_differential": error_differential,
         "scaler": pd.DataFrame(scaler_rows, columns=["block", "feature", "mean", "scale", "constant_in_train"])},
        ["The information coefficient is a rank association on the test window, not a return, and no costs, fills or "
         "capacity are modelled: this is not a tradable result.",
         "Trials are counted and listed, not corrected; the count is the denominator for a deflated judgement.",
         OVERLAP_NOTE if h > 1 else "horizon 1: targets do not overlap.",
         "Coefficient standard errors are in-sample diagnostics of the fit under the classical homoskedastic "
         "convention, not out-of-sample evidence; they are valid only when the errors are independent and "
         "homoskedastic, which the ols_first_fit_inference screen tests (see se_convention).",
         "The headline candidate and baseline are selected on the test window they are scored on, with no selection "
         "adjustment, and beats_baseline_ic_ci is anti-conservative, not a test of superiority (see "
         "beats_baseline_ic_ci_note)."] + extra_limits)


__all__ = ["SPEC", "run", "feature_matrix", "study_rows", "forward_return", "trailing_return",
           "train_rows_for", "fit_model", "design_identification", "residual_diagnostics", "SE_CONVENTION",
           "RANK_TOL", "CONDITION_WARN",
           "MODEL_IDS", "BASELINES", "LINEAR", "VERSION", "CI_LEVEL"]
