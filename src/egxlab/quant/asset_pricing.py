"""Asset-pricing econometrics: Fama-MacBeth, Shanken, GRS, two-way FE, MCS/SPA, quantile sorts.

Pure functions over pandas, no I/O, deterministic (bootstrap functions take an explicit seed). Software evidence only:
nothing here validates an investment edge. Callers own causality: characteristics must be known at the date they are
paired with a forward return.
"""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np
import pandas as pd
from scipy import stats as sps

from egxlab.quant.factors import ewc_mean, hac_mean


def fama_macbeth(panel: pd.DataFrame, y: str, xs: Sequence[str], *, nw_lags: int | None = None) -> dict[str, Any]:
    """Fama-MacBeth (1973) two-pass regression via ``linearmodels.FamaMacBeth``; ``panel`` indexed (entity, time).

    Pass 1: for every period t, OLS ``y_it = a_t + x_it' lambda_t + e_it``. Pass 2: ``lambda = mean_t lambda_t``, with the
    Newey-West (Bartlett) long-run variance of the lambda_t series divided by T and scaled by T/(T-1) (linearmodels'
    ``debiased`` convention), so ``se = sqrt( (T/(T-1)) (1/T) [g0 + 2 sum_{l<=L} (1 - l/(L+1)) g_l] )``. ``nw_lags`` is L;
    None uses linearmodels' automatic Newey-West bandwidth (reported as ``"auto"``). p-values use Student-t(T-1).
    """
    import statsmodels.api as sm
    from linearmodels import FamaMacBeth

    cols = [y, *xs]
    d = panel[cols].replace([np.inf, -np.inf], np.nan).dropna()
    res = FamaMacBeth(d[y], sm.add_constant(d[list(xs)])).fit(cov_type="kernel", bandwidth=nw_lags, kernel="bartlett")
    lam_t = res.all_params
    return {
        "lambda": res.params, "se": res.std_errors, "t": res.tstats, "p": res.pvalues,
        "avg_rsquared": float(res.avg_rsquared), "n_periods": int(len(lam_t)),
        "n_entities": int(res.entity_info["total"]), "nw_lags": "auto" if nw_lags is None else int(nw_lags),
        "lambda_series": lam_t,
    }


def shanken_correction(lambdas: pd.Series, lambda_se: pd.Series, factor_returns: pd.DataFrame) -> dict[str, pd.Series]:
    """Shanken (1992) errors-in-variables correction of Fama-MacBeth standard errors for K factor premia.

    ``var_j = (1 + c) * se_j**2 + (Sigma_f)_jj / T`` with ``c = lambda' Sigma_f^{-1} lambda`` (Sigma_f the ddof=1 covariance
    of the T factor-return observations; for traded factors ``lambda`` is the factor mean). Note ``Sigma_f / T``: Shanken's
    ``(1/T)[(1+c) (B'S^-1 B)^-1 + Sigma_f]`` with ``se**2`` standing for the first block, already divided by T. The
    corrected SE is therefore never below the FM SE. Pass only the factor premia (no intercept), aligned with the columns.
    """
    f = factor_returns[list(lambdas.index)]
    t = len(f.dropna())
    sig = np.atleast_2d(f.cov().to_numpy())
    lam = lambdas.to_numpy(dtype=float)
    c = float(lam @ np.linalg.solve(sig, lam))
    var = (1.0 + c) * lambda_se.to_numpy(dtype=float) ** 2 + np.diag(sig) / t
    se = pd.Series(np.sqrt(var), index=lambdas.index)
    return {"se": se, "t": lambdas / se, "c": c}


def grs_test(excess_returns: pd.DataFrame, factors: pd.DataFrame) -> dict[str, Any]:
    """Gibbons-Ross-Shanken (1989) test that all N alphas are zero.

    Time-series OLS ``r_it = a_i + b_i' f_t + e_it``; ``Sigma`` = residual covariance (MLE, divide by T), ``Omega`` = factor
    covariance (MLE). ``F = (T-N-K)/N * a' Sigma^{-1} a / (1 + mu' Omega^{-1} mu) ~ F(N, T-N-K)`` under normal
    iid errors. Refuses (ValueError) when ``T <= N + K + 1``.
    """
    r = excess_returns.to_numpy(dtype=float)
    f = factors.to_numpy(dtype=float)
    t, n = r.shape
    k = f.shape[1]
    if len(f) != t:
        raise ValueError("excess_returns and factors need the same number of rows")
    if t <= n + k + 1:
        raise ValueError(f"GRS needs T > N + K + 1; got T={t}, N={n}, K={k}")
    x = np.column_stack([np.ones(t), f])
    beta, *_ = np.linalg.lstsq(x, r, rcond=None)
    alpha = beta[0]
    resid = r - x @ beta
    sigma = resid.T @ resid / t
    mu = f.mean(axis=0)
    fc = f - mu
    omega = fc.T @ fc / t
    stat = float(alpha @ np.linalg.solve(sigma, alpha)) / (1.0 + float(mu @ np.linalg.solve(omega, mu)))
    F = (t - n - k) / n * stat
    return {"F": float(F), "p": float(sps.f.sf(F, n, t - n - k)), "alphas": pd.Series(alpha, index=excess_returns.columns),
            "df": (n, t - n - k)}


def fe_regression(df: pd.DataFrame, formula: str, *, cluster: tuple[str, ...] = ("entity", "time")) -> tuple[pd.DataFrame, int]:
    """Fixed-effects OLS via ``pyfixest.feols`` (``"y ~ x1 + x2 | entity + time"``), CRV1 multi-way clustered SEs.

    Cameron-Gelbach-Miller (2011) two-way clustering as implemented by pyfixest; the cluster columns must be in ``df``.
    Returns (DataFrame coef/se/t/p indexed by regressor, nobs).
    """
    import pyfixest as pf

    fit = pf.feols(formula, df, vcov={"CRV1": "+".join(cluster)})
    tidy = fit.tidy()
    out = pd.DataFrame({"coef": tidy["Estimate"], "se": tidy["Std. Error"], "t": tidy["t value"], "p": tidy["Pr(>|t|)"]})
    return out, int(fit._N)


def model_confidence_set(losses: pd.DataFrame, *, size: float = 0.10, reps: int = 1000, block_size: int | None = None,
                         seed: int) -> dict[str, Any]:
    """Hansen-Lunde-Nason (2011) Model Confidence Set, ``arch.bootstrap.MCS`` (range statistic, stationary bootstrap).

    Returns ``included`` (models in the set at level ``size``), ``pvalues`` (MCS p-values, listed in elimination order,
    best model last with p = 1) and ``elimination_order``.
    """
    from arch.bootstrap import MCS

    m = MCS(losses, size=size, reps=reps, block_size=block_size, seed=seed)
    m.compute()
    pv = m.pvalues["Pvalue"]
    return {"included": list(m.included), "pvalues": pv, "elimination_order": list(pv.index[:-1])}


def spa_test(benchmark_losses: pd.Series, model_losses: pd.DataFrame, *, reps: int = 1000, seed: int) -> pd.Series:
    """Hansen (2005) Superior Predictive Ability test, ``arch.bootstrap.SPA`` (studentized, stationary bootstrap).

    H0: no model has lower expected loss than the benchmark. Returns the lower / consistent / upper p-values; small
    values reject H0 (some model beats the benchmark). The ``consistent`` p-value is the usual headline.
    """
    from arch.bootstrap import SPA

    s = SPA(benchmark_losses, model_losses, reps=reps, seed=seed)
    s.compute()
    return s.pvalues


def quantile_sort(characteristic: pd.DataFrame, forward_returns: pd.DataFrame, *, q: int = 5,
                  weights: pd.DataFrame | None = None, nw_lag: int = 4) -> dict[str, Any]:
    """Univariate quantile-sorted portfolios (dates x assets) and the Q_q - Q_1 spread.

    Per date, assets with both a characteristic and a forward return are ranked (ties: rank ``first``) into q buckets
    ``floor((rank-1) q / n)``; dates with fewer than q such assets are dropped. Bucket return is the equal- (or
    ``weights``-) weighted mean. ``characteristic`` at t must be known at t and ``forward_returns`` at t strictly after it.
    Per column: mean, Newey-West t (``hac_mean``, ``nw_lag`` lags) and equal-weighted-cosine t (``ewc_mean``).
    """
    rows: dict[Any, np.ndarray] = {}
    for date in characteristic.index.intersection(forward_returns.index):
        c, r = characteristic.loc[date], forward_returns.loc[date]
        ok = c.notna() & r.notna()
        if ok.sum() < q:
            continue
        c, r = c[ok], r[ok]
        b = ((c.rank(method="first").to_numpy() - 1) * q // len(c)).astype(int)
        w = np.ones(len(c)) if weights is None else weights.loc[date].reindex(c.index).to_numpy(dtype=float)
        rv = r.to_numpy(dtype=float)
        rows[date] = np.array([np.average(rv[b == j], weights=w[b == j]) for j in range(q)])
    names = [f"Q{j + 1}" for j in range(q)]
    ret = pd.DataFrame.from_dict(rows, orient="index", columns=names)
    ret[f"Q{q}-Q1"] = ret[f"Q{q}"] - ret["Q1"]
    summary = pd.DataFrame({col: {"mean": float(ret[col].mean()), "t_nw": hac_mean(ret[col], nw_lag)["t_hac"],
                                  "t_ewc": ewc_mean(ret[col])["t_hac"]} for col in ret}).T
    return {"returns": ret, "summary": summary}
