"""Combinatorial purged cross-validation, PBO and deflated Sharpe (T-147 B12). Research-venv only (skfolio).

* CPCV: Lopez de Prado (2018), *Advances in Financial Machine Learning*, ch.12 (skfolio ``CombinatorialPurgedCV``).
  ``N`` groups, ``k`` test groups: C(N,k) splits, ``phi = C(N,k) k / N`` recombined backtest paths, each covering every
  observation once. Purging drops training rows within ``purge`` rows before each test block, embargo drops rows after.
* PBO: Bailey, Borwein, Lopez de Prado and Zhu (2017), "The probability of backtest overfitting", J. Computational
  Finance 20(4) (CSCV). Reuses ``research.stats.probability_of_backtest_overfitting``, which follows the paper
  (logit of the IS-best variant's OOS relative rank ``rank/(N+1)``); it counts a tie at logit 0 as half (the paper's
  ``<= 0`` would count it whole; the two differ only on exact ties, which continuous returns do not produce).
* DSR: Bailey and Lopez de Prado (2014), "The deflated Sharpe ratio", J. Portfolio Management 40(5);
  ``research.stats.deflated_sharpe_ratio`` (n_trials and the cross-trial Sharpe variance are inputs).
"""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd
from skfolio.model_selection import CombinatorialPurgedCV

from egxlab.research.stats import (PBOResult, deflated_sharpe_ratio, probability_of_backtest_overfitting,
                                   sharpe_ratio)

deflated_sharpe = deflated_sharpe_ratio


def _cv(n_groups: int, n_test_groups: int, purge: int, embargo: int) -> CombinatorialPurgedCV:
    return CombinatorialPurgedCV(n_folds=n_groups, n_test_folds=n_test_groups, purged_size=purge,
                                 embargo_size=embargo)


def cpcv_paths(n_obs: int, n_groups: int = 6, n_test_groups: int = 2, purge: int = 0, embargo: int = 0) -> dict:
    """``splits``: list of (train_idx, [test_idx per test group]); ``paths``: list of recombined paths, each a list of
    (split_number, test_idx) in time order covering all ``n_obs`` rows once."""
    cv = _cv(n_groups, n_test_groups, purge, embargo)
    X = np.zeros((n_obs, 1))
    splits = list(cv.split(X))
    rec = cv.recombined_paths                       # (n_groups, n_paths): the split holding each group of each path
    folds = [np.flatnonzero(cv.binary_train_test_sets[:, s] == 1) for s in range(len(splits))]
    paths = []
    for j in range(rec.shape[1]):
        path = []
        for g in range(n_groups):
            s = int(rec[g, j])
            path.append((s, splits[s][1][list(folds[s]).index(g)]))
        paths.append(path)
    return {"splits": splits, "paths": paths}


def evaluate_cpcv(returns: pd.DataFrame, strategy_fn: Callable[[pd.DataFrame], pd.Series], n_groups: int = 6,
                  n_test_groups: int = 2, purge: int = 0, embargo: int = 0) -> dict:
    """Run ``strategy_fn(train_returns) -> weights`` on every split, hold the weights over each test group, and
    return the per-period out-of-sample Sharpe of every recombined path (``sharpes``) and its mean/std."""
    cp = cpcv_paths(len(returns), n_groups, n_test_groups, purge, embargo)
    w = [strategy_fn(returns.iloc[tr]).reindex(returns.columns).to_numpy(float) for tr, _ in cp["splits"]]
    X = returns.to_numpy(float)
    sharpes = np.array([sharpe_ratio(np.concatenate([X[idx] @ w[s] for s, idx in path])) for path in cp["paths"]])
    return {"sharpes": sharpes, "mean": float(sharpes.mean()), "std": float(sharpes.std(ddof=1)) if len(sharpes) > 1 else float("nan"),
            "n_splits": len(cp["splits"]), "n_paths": len(cp["paths"])}


def pbo(performance_matrix, n_partitions: int = 16) -> PBOResult:
    """PBO of a T x N matrix of per-period performance (sessions x strategy variants); ``result.pbo`` is the number."""
    return probability_of_backtest_overfitting(performance_matrix, n_splits=n_partitions)


__all__ = ["cpcv_paths", "evaluate_cpcv", "pbo", "deflated_sharpe"]
