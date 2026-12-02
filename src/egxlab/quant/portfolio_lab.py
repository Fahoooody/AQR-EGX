"""Portfolio lab: skfolio and Riskfolio-Lib optimizers on one long-only, fully invested interface (T-147 B12).

Research-venv only: skfolio and riskfolio-lib are imported at module level and are NOT installed on the app's shared
interpreter (pyproject extra ``research2``). ``quant/frontier.py`` is untouched; its ``hrp`` is an HRP-family
construction, this module has the exact Lopez de Prado (2016) HRP (single linkage, Pearson-based distance
``sqrt((1-rho)/2)``, quasi-diagonal order, recursive bisection with inverse-variance cluster weights).

``optimize`` takes simple returns (dates x assets, complete rows only: a NaN is refused, never filled) and uses only
those rows as the training window; the caller must pass nothing from after the decision date.

Turnover: sum |w - prev_weights| <= turnover_limit (an explicit L1 constraint).

Risk-free rate (``max_sharpe``): the mean of the ``rf_annual`` series over the training window (or the float), annual
to per-period by ``(1+r)^(1/252)-1``. The ratio maximised is (mu'w - rf) / risk with skfolio's MeanRisk.

Covariance: skfolio ``EmpiricalPrior`` with the covariance estimator ``sample`` (EmpiricalCovariance), sklearn
``LedoitWolf`` / ``OAS`` (exactly sklearn's), or ``denoised`` (Marchenko-Pastur eigenvalue clipping, Lopez de Prado
2020 ch.2, skfolio ``DenoiseCovariance``). ``min_cdar`` goes through Riskfolio and uses its historical (sample) inputs,
so ``cov`` is not applied there and a non-default ``cov`` is refused.
"""
from __future__ import annotations

from typing import Any

import cvxpy as cp
import numpy as np
import pandas as pd
import riskfolio as rp
import skfolio
from skfolio.cluster import HierarchicalClustering, LinkageMethod
from skfolio.measures import RiskMeasure
from skfolio.moments import OAS, DenoiseCovariance, EmpiricalCovariance, LedoitWolf
from skfolio.optimization import (HierarchicalEqualRiskContribution, HierarchicalRiskParity, MeanRisk,
                                  NestedClustersOptimization, ObjectiveFunction)
from skfolio.prior import EmpiricalPrior
from skfolio.seriation import HierarchicalSeriation

PPY = 252
METHODS = ("hrp", "herc", "nco", "min_variance", "max_sharpe", "min_cvar", "min_cdar", "turnover")
COVS = ("sample", "ledoit_wolf", "oas", "denoised")


def _prior(cov: str) -> EmpiricalPrior:
    est = {"sample": EmpiricalCovariance(), "ledoit_wolf": LedoitWolf(), "oas": OAS(),
           "denoised": DenoiseCovariance()}.get(cov)
    if est is None:
        raise ValueError(f"unknown cov {cov!r}; choose from {list(COVS)}")
    return EmpiricalPrior(covariance_estimator=est)


def rf_per_period(rf_annual: pd.Series | float | None, index: pd.Index) -> float:
    """Mean annual risk-free rate over the training dates, converted to one period."""
    if rf_annual is None:
        return 0.0
    r = float(rf_annual.reindex(index).mean()) if isinstance(rf_annual, pd.Series) else float(rf_annual)
    if not np.isfinite(r):
        raise ValueError("rf_annual has no value on the training window")
    return (1.0 + r) ** (1.0 / PPY) - 1.0


def optimize(returns: pd.DataFrame, method: str, *, rf_annual: pd.Series | float | None = None, cov: str = "sample",
             turnover_limit: float | None = None, prev_weights: pd.Series | None = None,
             risk_measure: str | None = None, seed: int = 0) -> dict[str, Any]:
    """Long-only weights summing to 1 on ``returns`` (the training window). Returns a dict with ``weights`` (Series),
    ``method``, ``cov``, ``risk_measure`` (an skfolio RiskMeasure name, honoured by hrp/herc/nco/min_variance), ``rf_per_period``, ``library_versions`` and ``training_window``."""
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; choose from {list(METHODS)}")
    if returns.shape[1] < 2 or returns.shape[0] < returns.shape[1] + 2:
        raise ValueError("need at least 2 assets and more rows than assets")
    if not np.isfinite(returns.to_numpy(float)).all():
        raise ValueError("returns must have complete finite rows only; drop gaps, never fill them")
    cols = list(returns.columns)
    prior = _prior(cov)
    rf = rf_per_period(rf_annual, returns.index) if method == "max_sharpe" else 0.0
    rm = {} if risk_measure is None else {"risk_measure": RiskMeasure[risk_measure.upper()]}   # e.g. "cvar"
    single = HierarchicalClustering(linkage_method=LinkageMethod.SINGLE)
    if method == "hrp":
        m = HierarchicalRiskParity(prior_estimator=prior, **rm, seriation_estimator=HierarchicalSeriation(hierarchical_clustering_estimator=single))
    elif method == "herc":
        m = HierarchicalEqualRiskContribution(prior_estimator=prior, **rm)
    elif method == "nco":
        m = NestedClustersOptimization(inner_estimator=MeanRisk(prior_estimator=prior, **rm))
    elif method == "min_variance":
        m = MeanRisk(prior_estimator=prior, **rm)
    elif method == "max_sharpe":
        m = MeanRisk(objective_function=ObjectiveFunction.MAXIMIZE_RATIO, risk_free_rate=rf, prior_estimator=prior)
    elif method == "min_cvar":
        m = MeanRisk(risk_measure=RiskMeasure.CVAR, cvar_beta=0.95, prior_estimator=prior)
    elif method == "turnover":
        if turnover_limit is None or prev_weights is None:
            raise ValueError("turnover needs turnover_limit and prev_weights")
        # skfolio's max_turnover bounds each asset's |change| (L-infinity), not the portfolio L1; so add the L1 explicitly
        pw = prev_weights.reindex(cols).to_numpy(float)
        m = MeanRisk(prior_estimator=prior, add_constraints=lambda w: [cp.norm1(w - pw) <= turnover_limit])
    if method == "min_cdar":
        if cov != "sample":
            raise ValueError("min_cdar uses Riskfolio's historical inputs; cov must be 'sample'")
        p = rp.Portfolio(returns=returns)
        p.assets_stats(method_mu="hist", method_cov="hist")
        w = p.optimization(model="Classic", rm="CDaR", obj="MinRisk", rf=0, l=0, hist=True)
        if w is None:
            raise RuntimeError("Riskfolio CDaR optimisation failed")
        weights = w["weights"].reindex(cols).astype(float)
    else:
        weights = pd.Series(m.fit(returns).weights_, index=cols, dtype=float)
    weights = weights.clip(lower=0.0)          # solver noise of order -1e-12 on a long-only problem
    weights = weights / weights.sum()
    return {"weights": weights, "method": method, "cov": cov, "risk_measure": risk_measure or "default",
            "rf_per_period": rf, "seed": seed,
            "library_versions": {"skfolio": skfolio.__version__, "riskfolio": rp.__version__ if hasattr(rp, "__version__") else "7.4.1"},
            "training_window": (returns.index[0], returns.index[-1], len(returns))}


def riskfolio_hrp(returns: pd.DataFrame) -> pd.Series:
    """Riskfolio's HRP (single linkage, Pearson distance, variance) for the cross-check against skfolio."""
    w = rp.HCPortfolio(returns=returns).optimization(model="HRP", codependence="pearson", rm="MV", rf=0,
                                                      linkage="single", leaf_order=True)
    return w["weights"].reindex(returns.columns).astype(float)


__all__ = ["optimize", "riskfolio_hrp", "rf_per_period", "METHODS", "COVS"]
