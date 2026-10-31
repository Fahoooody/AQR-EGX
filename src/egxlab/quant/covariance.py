"""Marchenko-Pastur covariance cleaning (catalogue QR-B08). Random-matrix-theory filtering of the sample correlation
matrix, compared against the raw sample and Ledoit-Wolf shrinkage on identical inputs, then out of sample after costs.

Why
---
The sample covariance of N assets from T sessions is a noisy estimator. When T is not much larger than N its
eigenvalues spread far beyond the true ones, so a mean-variance optimiser fits noise and produces extreme, unstable
weights. Random matrix theory gives the eigenvalue distribution of a *pure-noise* sample covariance matrix
(Marchenko & Pastur 1967). Laloux, Cizeau, Bouchaud & Potters (1999, "Noise dressing of financial correlation
matrices") identify that band in an equity correlation matrix and treat the eigenvalues inside it as consistent with
noise, while allowing that some of them "might contain some information". Their concluding suggestion is only that a
better procedure *would be* a single constant eigenvalue for the band with the trace preserved - a proposal, not a
removal rule - and they do not rescale to a unit diagonal. The clipping-plus-rescale algorithm implemented here
follows later sources (Laloux et al. 2000; Lopez de Prado 2020), which are not in the verification library.

Version history
---------------
* ``mp-cleaning/5`` (T-016): ``train_rows_rank_deficient`` is computed on the CENTRED training matrix (the rank the
  sample covariance and the cleaner actually see); ``covariance_raw_note`` claims a PyPortfolioOpt PSD amendment only
  when that library changed the matrix; the duplicate-baseline drop uses an absolute tolerance; and the docstring
  names the nominal ``sigma^2 = 1``, the one-sided band and the historical measurements. Cleaning arithmetic is
  unchanged.
* ``mp-cleaning/4`` (T-011): the out-of-sample figures are measured from the capital before the entry trade (frontier
  ``efficient-frontier/3``), so the entry cost is inside every ``oos_*`` figure. Cleaning arithmetic is unchanged.
* ``mp-cleaning/3`` (T-006): the summary states the estimation window (``estimation_first_session``,
  ``estimation_last_session``; the row count is ``n_train_rows``) so a study can show that the published
  ``covariance_cleaned`` lies inside a consuming method's training window. Numbers are unchanged.
* ``mp-cleaning/2``: earlier behaviour.

Conventions - read this before comparing with another implementation
--------------------------------------------------------------------
``T`` is the number of usable **training** rows, ``N`` the number of assets. The aspect ratio is

    q = T / N          (observations per asset, NOT assets per observation)

and the Marchenko-Pastur edges for a **correlation** matrix are

    lambda_plus  = (1 + sqrt(1/q))^2 = (1 + sqrt(N/T))^2     upper edge
    lambda_minus = (1 - sqrt(1/q))^2 = (1 - sqrt(N/T))^2     lower edge

so ``lambda_minus == 0`` exactly at ``q = 1`` (T = N), ``lambda_plus -> 4`` as q -> 1, and both edges move towards 1
as q grows (many observations per asset: the noise band narrows onto 1). The root must be ``sqrt(N/T)``; putting
``sqrt(T/N)`` there instead is the classic error in this method - at T=1000, N=10 it gives an upper edge of 121 rather
than 1.21, a band so wide that every eigenvalue is noise and cleaning returns the identity. ``mp_edges`` is the single
place q is formed, and ``spectrum`` reports the edges it used.

The edges above are P012's expression with its **nominal ``sigma^2 = 1``**, i.e. for the correlation matrix of
unit-variance standardised returns. P012 also treats the market mode separately and fits a smaller ``sigma^2`` (about
0.85 on its data, 0.74 in its example); with a smaller value both edges shrink and more eigenvalues count as signal.
**That refinement is NOT implemented here**: the engine always uses the nominal ``sigma^2 = 1``.

When ``q < 1`` (more assets than training rows) the sample correlation matrix has rank at most T, so it carries N - T
*exact* zero eigenvalues sitting below ``lambda_minus``, which is the edge of the *continuous* part of the limiting
distribution. Those zeros are inside the band the rule replaces, so cleaning lifts them to the band average: on a
rank-deficient sample this is regularisation, not the Laloux et al. removal of information-free noise.

Method
------
1. Sample correlation ``C`` from the training rows only. A row with a gap or a withheld return in any asset is
   dropped, never filled (``complete``).
2. Eigendecompose ``C = V diag(lambda) V'`` (``numpy.linalg.eigh``; C is symmetric, so the eigenvector matrix is
   orthogonal and the reconstruction is exact up to floating point).
3. **Noise band**: every eigenvalue ``lambda_i <= lambda_plus`` is noise. Replace those by their common average
   ("constant residual eigenvalue" clipping, the procedure P012 proposes in its concluding paragraph), keeping the
   eigenvalues above the edge. Because the replaced values average to the values they replace, the sum of eigenvalues
   - the trace - is unchanged. The rule is **one-sided**: it replaces every eigenvalue at or below ``lambda_plus``,
   including one below ``lambda_minus``. P012's band is two-sided, ``lambda_minus <= lambda <= lambda_plus``; the
   one-sided choice also lifts the exact zeros a rank-deficient sample has below ``lambda_minus`` (see above).
4. Rebuild ``V diag(lambda_cleaned) V'`` and **rescale to unit diagonal** (``C / sqrt(diag C diag C')``): clipping
   raises the noise variance, which would leave a matrix that is not a correlation matrix; the rescale restores
   ``diag == 1``. This is a stated choice, not an accident: the alternative (no rescale) leaves diagonal entries
   above 1 and is not a correlation matrix.
5. Back to covariance with the **sample standard deviations**, ``Sigma_cleaned = diag(sd) C_cleaned diag(sd)``, so
   the variances are preserved exactly (``diag(Sigma_cleaned) == diag(Sigma_sample)``) and only the correlations are
   changed. The cleaning is a statement about dependence, not about volatility.

What is and is not claimed
--------------------------
* Estimation is training-only; every fitted number here comes from the first ``train_fraction`` of sessions. The
  out-of-sample figures are after modeled fees and ASSUMED spread/slippage, on the panel's data (synthetic, demo or
  restricted staged), and are not investment validation.
* The MP edges are an asymptotic (T, N -> infinity, N/T fixed) result for i.i.d. observations. A short or strongly
  non-stationary training window breaks that assumption, and then the edge is a heuristic threshold, not a
  distributional statement. ``aspect_ratio_q`` and ``n_train_rows`` are in the summary so this can be judged.
* Cleaning removes noise *inside the band*; it does not fix a missing factor, a stale price or a survivorship-biased
  universe, and it cannot make a singular sample usable for the assets it cannot see.

The comparison
--------------
Three covariance estimators are built from the same training rows and the same expected returns, and their
allocations are held out of sample side by side: ``sample`` (raw), ``mp_cleaned`` (this method) and ``ledoit_wolf``
(PyPortfolioOpt's ``CovarianceShrinkage``). ``mode`` selects which of the three supplies the engine's comparable
``oos_*`` figures; all three are always computed and reported, so the choice is visible rather than implied.

Refusal classification
----------------------
A ``MethodRefused`` (recorded as REFUSED) is the method declining because of the *data or the parameters it was given*:
no observations, a non-finite entry, an asset with zero variance, ``min_weight > max_weight``, too few test sessions.
A plain ``ValueError`` (recorded as FAILED) is left where the input breaks the function's own contract in a way the
data cannot cause - a non-square matrix, an unknown estimator name - so a bug stays visible as a bug rather than
masquerading as a domain refusal.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant import frontier as FR
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "mp-cleaning/5"
PPY = 252
MODES = ("mp_cleaned", "sample", "ledoit_wolf")


def session_iso(x: Any) -> str:
    """A panel session label as an ISO date (the form estimation windows are stated and compared in)."""
    return pd.Timestamp(x).date().isoformat()

SPEC = EngineSpec(
    name="covariance", version=VERSION, title="Marchenko-Pastur covariance cleaning",
    summary=("Random-matrix-theory cleaning of the training-only sample correlation matrix (eigenvalues inside the "
             "Marchenko-Pastur noise band replaced by their common average, rescaled to unit diagonal, variances "
             "preserved), compared with the raw sample and Ledoit-Wolf covariance through their long-only allocations "
             "and out of sample after costs."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("train_fraction", "float", 0.6, "share of sessions used for estimation", 0.2, 0.9),
        ParamSpec("mode", "choice", "mp_cleaned", "which estimator supplies the comparable oos_* figures",
                  choices=MODES),
        ParamSpec("n_eigen_report", "int", 5, "leading eigenvalues listed in the summary", 1, 60),
        ParamSpec("objective", "choice", "min_variance", "allocation objective (frontier's optimiser)",
                  choices=("min_variance", "max_sharpe")),
        ParamSpec("risk_free_rate", "float", 0.0, "annual risk-free rate (max_sharpe), an ASSUMPTION", -0.5, 1.0),
        ParamSpec("min_weight", "float", 0.0, "minimum weight per asset in the risky sleeve", 0.0, 1.0),
        ParamSpec("max_weight", "float", 1.0, "maximum weight per asset in the risky sleeve (concentration)", 0.01, 1.0),
        ParamSpec("cash_weight", "float", 0.0, "fixed cash sleeve", 0.0, 0.99),
        ParamSpec("max_turnover", "float", 2.0, "L1 turnover limit from equal weight (2 = no limit)", 0.0, 2.0),
        ParamSpec("rebalance_every", "int", 20, "out-of-sample rebalancing interval (sessions)", 1, 250),
        ParamSpec("initial_value", "float", 1_000_000.0, "out-of-sample starting value (EGP)", 1_000.0, 1e10),
    ),
    uses_costs=True, min_assets=2,
    limitations=(
        "The Marchenko-Pastur edges are an asymptotic i.i.d. result (T, N -> infinity at fixed N/T). On a short or "
        "non-stationary training window the edge is a heuristic threshold, not a distributional statement.",
        "Cleaning rewrites the correlations inside the noise band only: it cannot supply a missing factor, repair a "
        "stale or survivorship-biased price history, or make a sample that is singular in the true dependence usable.",
        "Cleaning is a variance-reduction step, not an unconditional improvement. It was strictly better than the raw "
        "sample correlation on every i.i.d. null tested (200 draws at each of seven ratios, win-rate 1.00), but under "
        "a planted one-factor structure it moves AWAY from the true correlation once q = T/N is large enough for the "
        "noise band to sit under the signal (at N=20, T=600 the Frobenius error rises from about 0.64 to 1.36 on the "
        "in-repo generator). The historical 0.6485 -> 1.3301 figures predate the guard and have no recorded seed, so "
        "they are indicative, not reproducible as stated. The gain holds when the truth is flat inside the band; a "
        "panel with genuine low-rank dependence at high q is not that case.",
        "The cleaner refuses an input that is not positive semi-definite: MP band-averaging on a spectrum that already "
        "has negative eigenvalues returns a matrix that is neither PSD nor bounded by +-1, and a matrix like that is "
        "not a covariance of anything. Sample covariances of complete rows are PSD by construction, so the refusal "
        "marks a matrix that came from somewhere else.",
        "Long only, with the lab's modeled fees and ASSUMED spread/slippage. Out-of-sample figures are on the panel's "
        "data (synthetic, demo or restricted staged), not investment validation.",
        "Rows with a gap or a withheld return are dropped from estimation and excluded from out-of-sample wealth.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "AVAILABLE only on SUITABLE_LIMITED staged panels",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="portfolio",
    purpose=("Does removing the eigenvalues inside the Marchenko-Pastur noise band from the training-only sample "
             "correlation matrix change the long-only allocation, and does that allocation beat the raw sample and "
             "Ledoit-Wolf estimators out of sample after costs?"),
    inputs=("close (EGP, close-to-close simple returns)",),
    timing=("daily sessions; estimation on the first train_fraction of the panel only, no look-ahead; rebalancing "
            "periodic on the remaining sessions"),
    produces=("covariance_cleaned",),
    comparable=("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown"),
    evidence="IMPLEMENTED")


# ----------------------------------------------------------------------------------------------- the method
def complete(returns: pd.DataFrame) -> pd.DataFrame:
    """Training rows with every asset observed and unmasked; a gap or a withheld return drops the row, never filled."""
    return returns.dropna(how="any")


def mp_edges(n_obs: int, n_assets: int) -> tuple[float, float]:
    """(lambda_plus, lambda_minus) of the Marchenko-Pastur band for a correlation matrix, with ``q = T / N``.

    ``lambda_plus = (1 + sqrt(1/q))^2`` and ``lambda_minus = (1 - sqrt(1/q))^2``, ``q = n_obs / n_assets``. At
    ``q = 1`` the lower edge is exactly 0; as q grows both edges approach 1 from above and below 1 respectively.
    ``lambda_minus`` bounds the CONTINUOUS part of the limiting spectrum: below ``q = 1`` the sample matrix also has
    ``n_assets - n_obs`` exact zeros, which lie under the edge and are therefore in the band the cleaner replaces."""
    if n_obs < 1 or n_assets < 1:
        raise MethodRefused(f"need at least one observation and one asset, got T={n_obs}, N={n_assets}")
    q = n_obs / n_assets
    root = math.sqrt(1.0 / q)
    return (1.0 + root) ** 2, (1.0 - root) ** 2


def _decompose(corr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Eigenvalues (descending) and eigenvectors of a symmetric matrix; the eigenvectors stay orthonormal."""
    lam, vec = np.linalg.eigh(0.5 * (corr + corr.T))
    order = np.argsort(lam)[::-1]
    return lam[order], vec[:, order]


PSD_TOL = 1e-8          # relative to the spectrum's own scale: float noise, not a negative eigenvalue


def _psd_tolerance(lam: np.ndarray) -> float:
    return PSD_TOL * max(1.0, float(np.max(np.abs(lam))))


def clean_correlation(corr: np.ndarray | pd.DataFrame, n_obs: int
                      ) -> tuple[np.ndarray, dict[str, Any]]:
    """Clip the eigenvalues inside the MP noise band to their common average and rescale to unit diagonal.

    Returns the cleaned correlation matrix (ndarray, same shape) and a report: ``n_noise``, ``n_signal``,
    ``lambda_plus``, ``lambda_minus``, the raw and cleaned eigenvalues, ``trace_before``/``trace_after`` and the
    maximum asymmetry of the result. A non-finite input or an asset with zero variance is refused rather than
    patched.

    The input must be a POSITIVE SEMI-DEFINITE correlation matrix, and is checked for it. That is not pedantry: the
    band average is a statement about the noise eigenvalues of a valid spectrum, and a matrix with a genuinely
    negative eigenvalue has no such thing. Pushing one through the unguarded algorithm can return a result that is
    neither PSD nor bounded by +-1, i.e. a matrix that is a covariance of nothing. A historical measurement on this
    host (taken before the guard) recorded 197 of 300 hand-built non-PSD matrices coming back invalid; that figure is
    not reproducible as stated and does not describe the guarded code - the in-repo builder reproduces 0 of 300
    invalid outputs, and invalid outputs need a much more indefinite input (149 of 300 on random unit-diagonal
    matrices with entries in U(-1.5, 1.5)). The engine's own inputs (the sample covariance of complete rows) are PSD
    by construction, so the refusal marks a caller who supplied something else - a repaired, stale or hand-edited
    matrix."""
    c = np.asarray(corr, dtype=float)
    if c.ndim != 2 or c.shape[0] != c.shape[1] or c.shape[0] < 1:
        raise ValueError(f"a correlation matrix must be square, got shape {c.shape}")
    if not np.isfinite(c).all():
        raise MethodRefused("the correlation matrix has a non-finite entry (an asset with no usable training return?)")
    n = c.shape[0]
    lam_plus, lam_minus = mp_edges(n_obs, n)
    lam, vec = _decompose(c)
    tol = _psd_tolerance(lam)
    if lam.min() < -tol:
        raise MethodRefused(f"the input is not a positive semi-definite correlation matrix: its smallest eigenvalue is "
                            f"{lam.min():.6g}, below the float-noise tolerance {-tol:.3g}. MP clipping averages the "
                            f"noise eigenvalues of a valid spectrum; on a matrix that already has negative ones the "
                            f"result is neither positive semi-definite nor bounded by +-1, so nothing is reported. A "
                            f"sample covariance of complete rows is positive semi-definite by construction, so this "
                            f"matrix did not come from one.")
    is_noise = lam <= lam_plus                     # "at or below lambda_plus" - the stated rule, no epsilon
    lam_clean = lam.copy()
    n_noise = int(is_noise.sum())
    if n_noise:
        lam_clean[is_noise] = float(lam[is_noise].mean())
    rebuilt = (vec * lam_clean) @ vec.T
    diag = np.diag(rebuilt)
    if np.any(diag <= 0):
        raise ValueError("clipping produced a non-positive variance: the input is not a correlation matrix")
    scale = np.sqrt(diag)
    cleaned = rebuilt / np.outer(scale, scale)      # unit diagonal: a correlation matrix must stay one
    cleaned = 0.5 * (cleaned + cleaned.T)
    check = np.linalg.eigvalsh(cleaned)
    ctol = _psd_tolerance(check)
    if check.min() < -ctol or np.abs(cleaned).max() > 1.0 + 10 * ctol:
        raise MethodRefused(f"cleaning did not leave a valid correlation matrix (smallest eigenvalue "
                            f"{check.min():.6g}, largest entry magnitude {np.abs(cleaned).max():.6g}): the rescale to "
                            f"unit diagonal is what breaks when the band average is not positive. Nothing is reported; "
                            f"shrink the input or widen the training window.")
    report = {"n_noise": n_noise, "n_signal": n - n_noise, "lambda_plus": lam_plus, "lambda_minus": lam_minus,
              "eigenvalues": lam, "cleaned_eigenvalues": lam_clean, "is_noise": is_noise,
              "post_rescale_eigenvalues": np.sort(check)[::-1],
              "trace_before": float(np.trace(c)), "trace_after": float(np.trace(cleaned)),
              "max_asymmetry": float(np.abs(cleaned - cleaned.T).max()),
              "input_min_eigenvalue": float(lam.min()), "cleaned_min_eigenvalue": float(check.min()),
              "psd_tolerance": float(tol)}
    return cleaned, report


def spectrum_table(corr: np.ndarray | pd.DataFrame, n_obs: int) -> pd.DataFrame:
    """One row per eigenvalue, largest first: the value, both MP edges, whether it is inside the noise band, the value
    it was replaced by, and the returned matrix's own spectrum.

    ``cleaned_value`` is the eigenvalue the REBUILD uses; ``after_rescale`` is the spectrum of the matrix actually
    handed back, because the final rescale to unit diagonal moves the signal eigenvalues too. A historical
    measurement on a planted one-factor gave a top eigenvalue 9.420 -> 9.032 (-4.1 per cent); it has no recorded
    seed and reproduces in range only (-3.7 to -4.6 per cent across seeds), so those decimals are illustrative, not
    reproducible as stated."""
    cleaned, rep = clean_correlation(corr, n_obs)
    lam = rep["eigenvalues"]
    return pd.DataFrame({"eigenvalue": lam, "lambda_minus": rep["lambda_minus"], "lambda_plus": rep["lambda_plus"],
                         "is_noise": rep["is_noise"], "cleaned_value": rep["cleaned_eigenvalues"],
                         "after_rescale": rep["post_rescale_eigenvalues"]},
                        index=pd.Index(np.arange(1, len(lam) + 1), name="rank"))


def mp_clean_cov(cov: np.ndarray | pd.DataFrame, n_obs: int) -> tuple[np.ndarray, dict[str, Any]]:
    """MP-clean a covariance matrix through its correlation matrix, preserving the sample variances exactly.

    ``Sigma_cleaned = diag(sd) C_cleaned diag(sd)`` with ``sd`` the sample standard deviations of the input, so
    ``diag(Sigma_cleaned) == diag(Sigma)`` and only the dependence is rewritten. Returns the cleaned covariance and
    the report of ``clean_correlation`` plus ``spectrum`` (the ``spectrum_table`` frame), ``trace_preserved`` and
    ``diagonal_preserved``.

    The input covariance must be positive semi-definite: it is standardised to a correlation and ``clean_correlation``
    refuses a non-PSD one, so a hand-supplied or already-repaired covariance is refused rather than cleaned."""
    s = np.asarray(cov, dtype=float)
    if s.ndim != 2 or s.shape[0] != s.shape[1] or s.shape[0] < 1:
        raise ValueError(f"a covariance matrix must be square, got shape {s.shape}")
    if not np.isfinite(s).all():
        raise MethodRefused("the covariance matrix has a non-finite entry (an asset with no usable training return?)")
    var = np.diag(s)
    if np.any(var <= 0):
        raise MethodRefused("an asset has zero or negative sample variance: its correlation is undefined, so the "
                            "correlation matrix cannot be cleaned (drop that asset or use another covariance)")
    sd = np.sqrt(var)
    corr = s / np.outer(sd, sd)
    cleaned_corr, rep = clean_correlation(corr, n_obs)
    cleaned = cleaned_corr * np.outer(sd, sd)
    rep["trace_preserved"] = bool(abs(rep["trace_after"] - rep["trace_before"]) <= 1e-10)
    rep["trace_preserved_note"] = ("on the correlation the two traces are both exactly N - unit diagonal before and "
                                   "after - so this flag is an identity, not evidence. The preservation that means "
                                   "something here is diagonal_preserved: the covariance variances, carried back by "
                                   "diag(sd) C diag(sd).")
    rep["diagonal_preserved"] = bool(np.allclose(np.diag(cleaned), var, rtol=1e-12, atol=1e-15))
    rep["spectrum"] = pd.DataFrame({"eigenvalue": rep["eigenvalues"], "lambda_minus": rep["lambda_minus"],
                                    "lambda_plus": rep["lambda_plus"], "is_noise": rep["is_noise"],
                                    "cleaned_value": rep["cleaned_eigenvalues"],
                                    "after_rescale": rep["post_rescale_eigenvalues"]},
                                   index=pd.Index(np.arange(1, len(rep["eigenvalues"]) + 1), name="rank"))
    return cleaned, rep


def covariance_for(train: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Annualised covariance of the training rows under one of the three estimators, all from the same rows."""
    if mode not in MODES:
        raise ValueError(f"unknown covariance mode {mode!r}; choose from {list(MODES)}")
    p = {"expected_returns": "mean", "ema_span": 120,
         "covariance": "ledoit_wolf" if mode == "ledoit_wolf" else "sample"}
    mu, cov = FR.estimate(train, p)                      # frontier's own guard and estimators, not a second copy
    if mode == "mp_cleaned":
        cleaned, _ = mp_clean_cov(cov.to_numpy(), n_obs=len(train))
        cov = pd.DataFrame(cleaned, index=cov.index, columns=cov.columns)
    return cov.astype(float)


def _frontier_params(p: dict[str, Any]) -> dict[str, Any]:
    """The parameter set ``frontier``'s optimiser and out-of-sample engine read (one shared optimiser, not a copy)."""
    return {"expected_returns": "mean", "ema_span": 120, "covariance": "sample", "objective": p["objective"],
            "target_return": 0.10, "target_volatility": 0.20, "risk_free_rate": p["risk_free_rate"],
            "min_weight": p["min_weight"], "max_weight": p["max_weight"], "cash_weight": p["cash_weight"],
            "max_turnover": p["max_turnover"], "rebalance_every": p["rebalance_every"],
            "initial_value": p["initial_value"]}


def _diagnostics(mode: str, w: pd.Series | None, diag: dict, mu: pd.Series, cov: pd.DataFrame, cash_weight: float,
                 cash_rate_ann: float, risk_free_rate: float) -> dict[str, Any]:
    """One row per covariance mode: optimiser status, conditioning, and the sleeve-reported weights.

    The sleeve figures come from ``frontier.sleeve_report`` — the same arithmetic the frontier engine reports, so the
    two engines cannot disagree about what a cash weight means."""
    row: dict[str, Any] = {"mode": mode, "status": diag["status"], "reason": diag.get("reason"),
                           "condition_number": None, "cash_weight": float(cash_weight),
                           **{k: None for k in FR.SLEEVE_KEYS}}
    eig = np.linalg.eigvalsh(0.5 * (cov.to_numpy() + cov.to_numpy().T))
    row["condition_number"] = float(eig.max() / eig.min()) if eig.min() > 0 else None
    if w is None:
        return row
    row.update(FR.sleeve_report(w, mu, cov, cash_weight, cash_rate_ann, risk_free_rate))
    return row


# -------------------------------------------------------------------------------------------------- the engine
@register(SPEC)
def run(panel: ResearchPanel, p: dict[str, Any], seed: int | None, cost: CostAssumptions) -> EngineResult:
    if p["min_weight"] > p["max_weight"]:
        raise MethodRefused("min_weight must not exceed max_weight")
    r = panel.returns().iloc[1:]
    n_train = int(len(r) * p["train_fraction"])
    if len(r) - n_train < 20:
        raise MethodRefused("need at least 20 test sessions")
    train_all, test = r.iloc[:n_train], r.iloc[n_train:]
    train = complete(train_all)
    fp = _frontier_params(p)
    try:
        mu, cov_sample = FR.estimate(train, fp)          # training-only mean and raw sample covariance
    except MethodRefused:
        raise                                            # already classified at the estimator boundary
    except ValueError as e:
        # the frontier estimator's own data guard (too few complete rows for N assets). It is a statement about THIS
        # panel, not about the caller, so it must reach the register as REFUSED with its reason, not as a crash.
        raise MethodRefused(f"this panel cannot feed the covariance estimator: {e}") from e
    covs = {"sample": cov_sample, "mp_cleaned": covariance_for(train, "mp_cleaned"),
            "ledoit_wolf": covariance_for(train, "ledoit_wolf")}
    _, mp_rep = mp_clean_cov(cov_sample.to_numpy(), n_obs=len(train))
    # what the "raw sample" label can honestly carry: PPO's sample_cov amends a matrix only when its PSD check fails,
    # which is a property of the matrix it was given, not of the rank alone. The rank that matters is the CENTRED
    # training matrix's: that is the rank of the sample covariance the PSD check and the cleaner actually see.
    centred_train = train.to_numpy() - train.to_numpy().mean(axis=0)
    rank_deficient = bool(np.linalg.matrix_rank(centred_train) < min(train.shape))
    plain_sample = (train.cov() * PPY).to_numpy()
    amended = not np.allclose(cov_sample.to_numpy(), plain_sample, rtol=1e-12, atol=1e-15)
    if amended:
        raw_note = ("PyPortfolioOpt's sample_cov amended the eigenvalues it found non-positive: covariance_raw is "
                    "PPO's sample covariance AFTER that amendment, not an untouched covariance of the data")
    elif rank_deficient:
        raw_note = ("the centred training matrix is rank-deficient, but PyPortfolioOpt returned the sample covariance "
                    "unchanged, so covariance_raw is the plain sample covariance of exactly these rows (the cleaner's "
                    "band average is what regularises the zero eigenvalues)")
    else:
        raw_note = ("the training rows have full column rank, so PyPortfolioOpt's PSD check passes untouched and "
                    "covariance_raw is the sample covariance of exactly these rows")

    alloc: dict[str, pd.Series] = {}
    diags = []
    for mode in MODES:
        w, diag = FR.optimise(mu, covs[mode], train, fp)
        if w is not None:
            alloc[mode] = w.reindex(mu.index)
        diags.append(_diagnostics(mode, None if w is None else w.reindex(mu.index), diag, mu, covs[mode],
                                  p["cash_weight"], cost.cash_rate_annual, p["risk_free_rate"]))
    selected = p["mode"]
    sel_diag = next(d for d in diags if d["mode"] == selected)

    usable_test = test.notna().all(axis=1)
    summary: dict[str, Any] = {
        "mode": selected, "status": sel_diag["status"], "reason": sel_diag["reason"],
        "objective": p["objective"], "aspect_ratio_q": len(train) / train.shape[1],
        "n_assets": int(train.shape[1]), "n_train_rows": int(len(train)),
        "n_train_rows_dropped": int(len(train_all) - len(train)),
        # the window the published covariance was estimated on (T-006): a consumer in a study checks it against ITS
        # OWN training window before using covariance_cleaned
        "estimation_first_session": session_iso(train.index[0]),
        "estimation_last_session": session_iso(train.index[-1]),
        "n_test_rows_used": int(usable_test.sum()),
        "n_test_rows_excluded_gap_or_mask": int((~usable_test).sum()),
        "n_noise_eigenvalues": int(mp_rep["n_noise"]), "n_signal_eigenvalues": int(mp_rep["n_signal"]),
        "lambda_plus": float(mp_rep["lambda_plus"]), "lambda_minus": float(mp_rep["lambda_minus"]),
        "trace_preserved": bool(mp_rep["trace_preserved"]), "diagonal_preserved": bool(mp_rep["diagonal_preserved"]),
        "trace_preserved_note": mp_rep["trace_preserved_note"],
        "max_asymmetry": float(mp_rep["max_asymmetry"]),
        "input_min_eigenvalue": float(mp_rep["input_min_eigenvalue"]),
        "cleaned_min_eigenvalue": float(mp_rep["cleaned_min_eigenvalue"]),
        "psd_tolerance": float(mp_rep["psd_tolerance"]),
        "covariance_raw_note": raw_note, "train_rows_rank_deficient": rank_deficient,
        "min_eigenvalue": float(np.linalg.eigvalsh(0.5 * (covs["mp_cleaned"].to_numpy()
                                                         + covs["mp_cleaned"].to_numpy().T)).min()),
        "is_psd": bool(np.linalg.eigvalsh(0.5 * (covs["mp_cleaned"].to_numpy()
                                                + covs["mp_cleaned"].to_numpy().T)).min() >= -1e-10),
        "top_eigenvalues": [float(x) for x in mp_rep["eigenvalues"][: p["n_eigen_report"]]],
        "cash_weight": p["cash_weight"],
        "convention_note": "q = T/N with T training rows and N assets; lambda_plus=(1+sqrt(1/q))^2, "
                           "lambda_minus=(1-sqrt(1/q))^2",
        "eigenvalues_are_in_sample": True,
    }
    if alloc:
        wt = pd.DataFrame({m: w * (1 - p["cash_weight"]) for m, w in alloc.items()}, index=mu.index)
        wt.loc["CASH"] = p["cash_weight"]
    else:
        # every estimator was infeasible: an empty allocation is reported as such, never a fabricated portfolio
        wt = pd.DataFrame()
    artifacts: dict[str, Any] = {
        "spectrum": mp_rep["spectrum"], "covariance_raw": covs["sample"],
        "covariance_cleaned": covs["mp_cleaned"],
        "correlation_cleaned": pd.DataFrame(covs["mp_cleaned"].to_numpy()
                                           / np.outer(np.sqrt(np.diag(covs["mp_cleaned"].to_numpy())),
                                                      np.sqrt(np.diag(covs["mp_cleaned"].to_numpy()))),
                                           index=mu.index, columns=mu.index),
        "allocation": wt,
        "allocation_diagnostics": pd.DataFrame(diags).set_index("mode"),
    }
    weights: dict[str, pd.Series] = dict(alloc)
    base = FR.baselines(train)
    # the sample baseline is the sample mode's own portfolio under the same bounds: listing it twice would show one
    # portfolio as two independent lines of evidence, so it is dropped and the fact is recorded
    dropped = []
    if "sample" in alloc and np.allclose(alloc["sample"].reindex(mu.index).to_numpy(),
                                         base["sample_min_variance"].reindex(mu.index).to_numpy(),
                                         rtol=0, atol=1e-12):
        dropped.append("sample_min_variance")
    weights.update({k: v for k, v in base.items() if k not in dropped})
    summary["duplicate_baselines_dropped"] = dropped
    curves, table = FR.oos(test, weights, fp, cost)
    artifacts.update(oos_wealth=curves, oos_comparison=table)
    if selected in alloc:
        sel = table[table["portfolio"] == selected].iloc[0]
        summary.update({f"oos_{k}": sel[k] for k in ("total_return", "vol_ann", "sharpe_ann", "max_drawdown")},
                       oos_rebalance_costs=sel["rebalance_costs"])
        summary.update({k: sel_diag[k] for k in ("risky_expected_return_ann", "risky_volatility_ann",
                                                 "risky_sharpe_ann", "risky_max_weight", "risky_effective_n",
                                                 "total_expected_return_ann", "total_volatility_ann",
                                                 "total_sharpe_ann", "cash_return_assumed_ann")})
    for m in MODES:
        if m in alloc:
            summary[f"oos_{m}_total_return"] = table.loc[table["portfolio"] == m, "total_return"].iloc[0]
    for b in base:
        if b not in dropped:
            summary[f"oos_{b}_total_return"] = table.loc[table["portfolio"] == b, "total_return"].iloc[0]
    return EngineResult({k: (float(v) if isinstance(v, np.floating) else v) for k, v in summary.items()}, artifacts)


__all__ = ["SPEC", "run", "complete", "mp_edges", "clean_correlation", "spectrum_table", "mp_clean_cov",
           "covariance_for", "MODES"]
