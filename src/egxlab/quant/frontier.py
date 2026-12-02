"""Efficient Frontier Portfolio Optimizer (DR-011, roadmap phase 5). PyPortfolioOpt 1.6 on CVXPY 1.9.

* **Training only.** Expected returns and the covariance are estimated on the first ``train_fraction`` of sessions,
  from complete usable rows only (a row with a gap or a withheld return in any asset is dropped, never filled):
  annualised arithmetic mean or exponentially weighted mean of simple returns; sample, Ledoit-Wolf or oracle
  approximating shrinkage covariance.
* **Objectives:** minimum variance; a target annual return; maximum Sharpe (only when some asset's expected return
  exceeds the risk-free rate, otherwise refused as undefined); a target annual volatility; hierarchical risk parity.
* **Constraints:** long only (the lab has no shorting), per-asset bounds on the risky sleeve (concentration), a fixed
  cash sleeve, and an optional L1 turnover limit from the equal-weight starting portfolio. An infeasible target is
  reported as INFEASIBLE with the attainable range, never silently relaxed.
* **Two sleeves, reported separately.** The stored ``weights`` frame has one row per asset that sums to
  ``1 - cash_weight`` plus a ``CASH`` row. ``risky_*`` summary figures describe the asset sleeve alone (which sums to
  1); ``total_*`` figures add the cash sleeve at the assumed ``cash_rate_annual`` with zero risk, so they follow from
  the same weights by arithmetic and are not a second estimate. The frontier table and the ``estimates`` artifact are
  the risky sleeve; scale by ``1 - cash_weight`` to read them as portfolio figures.
* **Frontier:** minimum-variance return to the highest attainable return under the same constraints.
* **Out of sample:** the chosen weights and three baselines (equal weight, inverse volatility, sample minimum variance)
  are held over the remaining sessions with periodic rebalancing, paying the modeled fee per traded asset and the
  assumed spread/slippage (``montecarlo.wealth_paths``). Test rows with a gap or mask are excluded and counted.
  Every ``oos_*`` figure is measured from ``initial_value``, the capital BEFORE the entry trade, so the cost of buying
  the first allocation is inside total return, CAGR, volatility, Sharpe and drawdown (``efficient-frontier/3``).

Labels (T-011, owner decisions D-a and D-b; the estimators are unchanged)
* ``oracle_approximating`` is scikit-learn's simplified OAS shrinkage (via PyPortfolioOpt). It differs from Chen et al.
  (2010) eq. (23) by about 1 to 2 percent; the API value stays ``oracle_approximating``.
* ``hrp`` is an AQR hierarchical construction in the HRP family (condensed-distance single linkage, quasi-diagonal
  order, recursive bisection; the exact Lopez de Prado HRP is in ``quant/portfolio_lab.py``). It is not shown to be Lopez de Prado (2016)'s procedure (the paper is not in the library);
  the API value stays ``hrp``.

Version history
* ``efficient-frontier/3`` (T-011): OOS figures measured from ``initial_value`` (entry cost included); a target return
  or volatility that is slack under the E-V rule keeps its answer but is diagnosed (``reason``, ``delivered_return``,
  ``delivered_volatility``); an unreachable volatility target states the long-only floor; maximum Sharpe is solved on a
  rescaled problem so a risk-free rate just below the best expected return is feasible.
* ``efficient-frontier/2``: earlier behaviour.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant.costs import CostAssumptions
from egxlab.quant.momentum import perf
from egxlab.quant.montecarlo import wealth_paths
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "efficient-frontier/3"
PPY = 252

SPEC = EngineSpec(
    name="frontier", version=VERSION, title="Efficient frontier portfolio optimizer",
    summary=("Training-only mean/covariance (with shrinkage), minimum variance, target return, maximum Sharpe where "
             "valid, target volatility and an AQR hierarchical construction in the HRP family (not shown to be Lopez "
             "de Prado 2016) under long-only, concentration, cash and turnover constraints; frontier and "
             "out-of-sample comparison with baselines after costs."),
    panel_kinds=("synthetic", "demo", "staged"),
    params=(
        ParamSpec("train_fraction", "float", 0.6, "share of sessions used for estimation", 0.2, 0.9),
        ParamSpec("expected_returns", "choice", "mean", "expected-return estimator", choices=("mean", "ema")),
        ParamSpec("ema_span", "int", 120, "EMA span in sessions", 5, 2000),
        ParamSpec("covariance", "choice", "ledoit_wolf",
                  "covariance estimator (oracle_approximating = scikit-learn's simplified OAS, not Chen et al. eq. 23)",
                  choices=("sample", "ledoit_wolf", "oracle_approximating")),
        ParamSpec("objective", "choice", "min_variance",
                  "optimisation objective (hrp = AQR hierarchical construction in the HRP family, not shown to be "
                  "Lopez de Prado 2016)",
                  choices=("min_variance", "target_return", "max_sharpe", "target_volatility", "hrp")),
        ParamSpec("target_return", "float", 0.10, "target annual return (target_return)", -1.0, 5.0),
        ParamSpec("target_volatility", "float", 0.20, "target annual volatility (target_volatility)", 0.001, 5.0),
        ParamSpec("risk_free_rate", "float", 0.0, "annual risk-free rate (max_sharpe), an ASSUMPTION", -0.5, 1.0),
        ParamSpec("min_weight", "float", 0.0, "minimum weight per asset in the risky sleeve", 0.0, 1.0),
        ParamSpec("max_weight", "float", 1.0, "maximum weight per asset in the risky sleeve (concentration)", 0.01, 1.0),
        ParamSpec("cash_weight", "float", 0.0, "fixed cash sleeve", 0.0, 0.99),
        ParamSpec("max_turnover", "float", 2.0, "L1 turnover limit from equal weight (2 = no limit)", 0.0, 2.0),
        ParamSpec("frontier_points", "int", 15, "points on the frontier", 3, 60),
        ParamSpec("rebalance_every", "int", 20, "out-of-sample rebalancing interval (sessions)", 1, 250),
        ParamSpec("initial_value", "float", 1_000_000.0, "out-of-sample starting value (EGP)", 1_000.0, 1e10),
    ),
    uses_costs=True, min_assets=2,
    limitations=(
        "Estimated means are noisy; maximum-Sharpe and target-return weights are sensitive to them (estimation error is "
        "not modeled beyond shrinking the covariance).",
        "Long only: the lab has no shorting or leverage. Out-of-sample figures are after modeled fees and ASSUMED "
        "spread/slippage, on the panel's data (synthetic, demo or restricted staged), not investment validation.",
        "Rows with a gap or withheld return are dropped from estimation and excluded from out-of-sample wealth.",
        "A missing close costs TWO excluded test rows (the gap return and the next), the held assets' price move across "
        "the gap and the other assets' returns on those rows are dropped from wealth, and rebalancing counts surviving "
        "rows, not sessions.",
        "oos_sharpe_ann subtracts no risk-free rate and annualises with sqrt(252) (Lo 2002's IID rule), which overstates "
        "an annual Sharpe under positive serial correlation; risky_/total_ Sharpe do subtract the risk-free rate.",
        "covariance=oracle_approximating is scikit-learn's simplified OAS shrinkage, which differs from Chen et al. "
        "(2010) eq. (23) by about 1 to 2 percent; the estimator is labelled, not changed.",
        "objective=hrp is an AQR hierarchical construction in the HRP family (condensed-distance single linkage), not "
        "shown to be Lopez de Prado (2016)'s procedure; the paper is not in the library.",
        "Maximum Sharpe with a risk-free rate within about 1e-5 of the best expected return may not be solved: the "
        "solver's non-optimal outcome is reported as UNSUPPORTED with its status, not as an infeasible problem.",
        "The first out-of-sample return is the first session's return net of the entry cost (curves start at "
        "initial_value, the capital before the entry trade).",
        "A target return below the minimum-variance return, or a target volatility above the maximum-return portfolio's, "
        "returns the E-V efficient portfolio (minimum variance for the return OR MORE, maximum return for the "
        "volatility OR LESS) with a reason and delivered_return / delivered_volatility.",
        "risky_* and total_* figures describe the chosen weights on the TRAINING mean and covariance (plus the assumed "
        "cash rate): they are in-sample descriptions, not performance. Only the oos_* figures are out of sample.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "AVAILABLE only on SUITABLE_LIMITED staged panels",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="portfolio",
    purpose=('Given a training-only mean and covariance, which long-only allocation is efficient under the stated constraints, and does it beat the stated baselines out of sample after costs?'),
    comparable=("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown"))


def complete(returns: pd.DataFrame) -> pd.DataFrame:
    return returns.dropna(how="any")


def estimate(train: pd.DataFrame, p: dict[str, Any]) -> tuple[pd.Series, pd.DataFrame]:
    from pypfopt import expected_returns as ER
    from pypfopt import risk_models as RM

    if len(train) < max(30, 2 * train.shape[1]):
        raise MethodRefused(f"only {len(train)} complete training rows: too few to estimate a covariance")
    if p["expected_returns"] == "mean":
        mu = train.mean() * PPY
    else:
        mu = ER.ema_historical_return(train, returns_data=True, compounding=False, span=p["ema_span"], frequency=PPY)
    if p["covariance"] == "sample":
        cov = RM.sample_cov(train, returns_data=True, frequency=PPY)
    else:
        sh = RM.CovarianceShrinkage(train, returns_data=True, frequency=PPY)
        cov = sh.ledoit_wolf() if p["covariance"] == "ledoit_wolf" else sh.oracle_approximating()
    return mu.astype(float), cov.astype(float)


def _ef(mu: pd.Series, cov: pd.DataFrame, p: dict[str, Any], w0: np.ndarray):
    import cvxpy as cp
    from pypfopt import EfficientFrontier

    ef = EfficientFrontier(mu, cov, weight_bounds=(p["min_weight"], p["max_weight"]))
    if p["max_turnover"] < 2.0:
        ef.add_constraint(lambda w: cp.sum(cp.abs(w - w0)) <= p["max_turnover"])
    return ef


def attainable_return_range(mu: pd.Series, p: dict[str, Any], w0: np.ndarray) -> tuple[float, float] | None:
    """(lowest, highest) expected return attainable under the bounds and turnover limit (an LP), or None if empty."""
    import cvxpy as cp

    w = cp.Variable(len(mu))
    cons = [cp.sum(w) == 1, w >= p["min_weight"], w <= p["max_weight"]]
    if p["max_turnover"] < 2.0:
        cons.append(cp.sum(cp.abs(w - w0)) <= p["max_turnover"])
    out = []
    for sense in (cp.Minimize, cp.Maximize):
        pr = cp.Problem(sense(mu.to_numpy() @ w), cons)
        pr.solve()
        if pr.status not in ("optimal", "optimal_inaccurate"):
            return None
        out.append(float(pr.value))
    return out[0], out[1]


def hrp_weights(train: pd.DataFrame, cov_df: pd.DataFrame | None = None) -> pd.Series:
    """An AQR hierarchical construction in the HRP family (not shown to be Lopez de Prado 2016's procedure; the paper is
    not in the library), with public SciPy only: single-linkage clustering of the condensed correlation distance
    sqrt((1 - rho) / 2), quasi-diagonal order, recursive bisection by inverse-variance cluster variance.
    (PyPortfolioOpt 1.6.0's HRPOpt calls a private SciPy constant that SciPy 1.18 removed.)"""
    from scipy.cluster.hierarchy import leaves_list, linkage
    from scipy.spatial.distance import squareform

    cov = (cov_df if cov_df is not None else train.cov()).reindex(index=train.columns, columns=train.columns).to_numpy()
    sd = np.sqrt(np.diag(cov))
    corr = cov / np.outer(sd, sd)                     # the chosen estimator's correlation
    dist = np.sqrt(np.clip((1 - corr) / 2, 0, None))
    np.fill_diagonal(dist, 0)
    order = list(leaves_list(linkage(squareform(dist, checks=False), method="single")))
    w = np.ones(len(order))

    def cluster_var(idx: list[int]) -> float:
        c = cov[np.ix_(idx, idx)]
        iv = 1 / np.diag(c)
        iv /= iv.sum()
        return float(iv @ c @ iv)
    stack = [order]
    while stack:
        items = stack.pop()
        if len(items) < 2:
            continue
        a, b = items[: len(items) // 2], items[len(items) // 2:]
        va, vb = cluster_var(a), cluster_var(b)
        alpha = 1 - va / (va + vb)
        w[a] *= alpha
        w[b] *= 1 - alpha
        stack += [a, b]
    return pd.Series(w / w.sum(), index=train.columns, dtype=float)


def optimise(mu: pd.Series, cov: pd.DataFrame, train: pd.DataFrame, p: dict[str, Any]) -> tuple[pd.Series | None, dict]:
    """Risky-sleeve weights (summing to 1) for the objective, or None with an INFEASIBLE / UNDEFINED diagnosis."""
    from pypfopt.exceptions import OptimizationError

    n = len(mu)
    w0 = np.full(n, 1.0 / n)
    if p["min_weight"] * n > 1 + 1e-12 or p["max_weight"] * n < 1 - 1e-12:
        return None, {"status": "INFEASIBLE", "reason": f"weight bounds [{p['min_weight']}, {p['max_weight']}] cannot sum "
                                                         f"to 1 over {n} assets"}
    rng = attainable_return_range(mu, p, w0)
    diag: dict[str, Any] = {"attainable_return_min": rng[0] if rng else None,
                            "attainable_return_max": rng[1] if rng else None}
    if rng is None:
        return None, {**diag, "status": "INFEASIBLE", "reason": "the constraints admit no portfolio"}
    obj = p["objective"]
    if obj == "hrp":
        if p["max_turnover"] < 2.0 or p["min_weight"] > 0 or p["max_weight"] < 1:
            return None, {**diag, "status": "UNSUPPORTED", "reason": "HRP here takes no weight or turnover constraints"}
        return hrp_weights(train, cov).reindex(mu.index), {**diag, "status": "OPTIMAL"}
    if obj == "target_return" and not rng[0] - 1e-9 <= p["target_return"] <= rng[1] + 1e-9:
        return None, {**diag, "status": "INFEASIBLE",
                      "reason": f"target return {p['target_return']} outside the attainable range [{rng[0]:.4f}, {rng[1]:.4f}]"}
    if obj == "max_sharpe" and p["max_turnover"] < 2.0:
        return None, {**diag, "status": "UNSUPPORTED", "reason": "PyPortfolioOpt's maximum-Sharpe change of variables "
                                                                 "cannot carry a turnover limit; use target_return or "
                                                                 "target_volatility with the limit"}
    if obj == "max_sharpe" and not (mu > p["risk_free_rate"]).any():
        return None, {**diag, "status": "UNDEFINED", "reason": "maximum Sharpe is undefined: no asset's expected return "
                                                               "exceeds the risk-free rate"}
    if obj == "target_volatility":
        floor = _long_only_floor(mu, cov, p, w0)
        if floor is not None:
            diag["attainable_volatility_min"] = floor
            if p["target_volatility"] < floor * (1 - 1e-7):
                return None, {**diag, "status": "INFEASIBLE",
                              "reason": f"target volatility {p['target_volatility']} is below the long-only minimum "
                                        f"volatility {floor:.4f} attainable under the weight bounds and turnover limit"}
    ef = _ef(mu, cov, p, w0)
    try:
        if obj == "min_variance":
            ef.min_volatility()
        elif obj == "target_return":
            ef.efficient_return(p["target_return"])
        elif obj == "max_sharpe":
            return _max_sharpe(mu, cov, p, diag)
        else:
            ef.efficient_risk(p["target_volatility"])
    except (OptimizationError, ValueError) as e:
        return None, {**diag, "status": "INFEASIBLE", "reason": f"{type(e).__name__}: {str(e)[:300]}"}
    out = pd.Series(ef.weights, index=mu.index, dtype=float).clip(lower=0)
    delivered_r = float(out.to_numpy() @ mu.to_numpy())
    delivered_v = math.sqrt(max(float(out.to_numpy() @ cov.to_numpy() @ out.to_numpy()), 0.0))
    slack = None
    if obj == "target_return" and delivered_r > p["target_return"] + 1e-6:
        slack = (f"target return {p['target_return']} is below the minimum-variance return; the E-V rule (minimum "
                 f"variance for the target return or more) delivers {delivered_r:.4f}")
    elif obj == "target_volatility" and delivered_v < p["target_volatility"] - 1e-5:
        slack = (f"target volatility {p['target_volatility']} is above the maximum-return portfolio's volatility; the "
                 f"E-V rule (maximum return for the target volatility or less) delivers {delivered_v:.4f}")
    if slack:
        diag = {**diag, "reason": slack, "delivered_return": delivered_r, "delivered_volatility": delivered_v}
    return out, {**diag, "status": "OPTIMAL"}


def _long_only_floor(mu: pd.Series, cov: pd.DataFrame, p: dict[str, Any], w0: np.ndarray) -> float | None:
    """Lowest volatility attainable under the actual bounds and turnover limit (own minimum-variance solve)."""
    try:
        ef = _ef(mu, cov, p, w0)
        ef.min_volatility()
        w = np.asarray(list(ef.weights))
        return math.sqrt(max(float(w @ cov.to_numpy() @ w), 0.0))
    except Exception:  # noqa: BLE001 - without a floor the solver's own message is reported
        return None


def _max_sharpe(mu: pd.Series, cov: pd.DataFrame, p: dict[str, Any], diag: dict) -> tuple[pd.Series | None, dict]:
    """Maximum Sharpe by the Cornuejols-Tutuncu change of variables (as PyPortfolioOpt does) but rescaled by the best
    excess return: z = y * max(mu - rf), so z stays O(1) however close the best mu is to the risk-free rate (the
    unscaled y reaches 1 / (mu - rf) and the solver then reports infeasible). Weights are w = z / sum(z)."""
    import cvxpy as cp

    a = (mu - p["risk_free_rate"]).to_numpy(dtype=float)
    z, k = cp.Variable(len(a)), cp.Variable(nonneg=True)
    pr = cp.Problem(cp.Minimize(cp.quad_form(z, cp.psd_wrap(cov.to_numpy()))),
                    [cp.sum(z) == k, (a / a.max()) @ z == 1, z >= p["min_weight"] * k, z <= p["max_weight"] * k])
    pr.solve()
    if pr.status in ("infeasible", "infeasible_inaccurate"):
        return None, {**diag, "status": "INFEASIBLE", "reason": f"maximum Sharpe solver status {pr.status}"}
    if pr.status not in ("optimal", "optimal_inaccurate") or z.value is None or not k.value:
        return None, {**diag, "status": "UNSUPPORTED",
                      "reason": f"maximum Sharpe solver status {pr.status} at risk-free rate {p['risk_free_rate']}: not "
                                f"solved, and not shown infeasible (a rate within about 1e-5 of the best expected return "
                                f"may not be solved)"}
    w = pd.Series(z.value / k.value, index=mu.index, dtype=float).clip(lower=0)
    return w / w.sum(), {**diag, "status": "OPTIMAL"}


def frontier(mu: pd.Series, cov: pd.DataFrame, p: dict[str, Any], rf: float) -> pd.DataFrame:
    n = len(mu)
    w0 = np.full(n, 1.0 / n)
    cols = ["target_return", "expected_return", "volatility", "sharpe"]
    rng = attainable_return_range(mu, p, w0)
    if rng is None:
        return pd.DataFrame(columns=cols)
    try:
        ef = _ef(mu, cov, p, w0)
        ef.min_volatility()
        lo = float(np.asarray(list(ef.weights)) @ mu.to_numpy())
    except Exception:  # noqa: BLE001 - an empty frontier is reported, not hidden
        return pd.DataFrame(columns=cols)
    rows = []
    for t in np.linspace(lo, rng[1] - 1e-6 * max(1.0, abs(rng[1])), p["frontier_points"]):
        try:
            ef = _ef(mu, cov, p, w0)
            ef.efficient_return(float(t))
        except Exception:  # noqa: BLE001 - an unsolvable point is left out
            continue
        w = np.asarray(list(ef.weights))
        vol = math.sqrt(max(float(w @ cov.to_numpy() @ w), 0.0))
        ret = float(w @ mu.to_numpy())
        rows.append({"target_return": float(t), "expected_return": ret, "volatility": vol,
                     "sharpe": (ret - rf) / vol if vol > 0 else None, **{f"w_{k}": float(x) for k, x in zip(mu.index, w)}})
    return pd.DataFrame(rows)


def baselines(train: pd.DataFrame) -> dict[str, pd.Series]:
    from pypfopt import EfficientFrontier
    from pypfopt import risk_models as RM

    n = train.shape[1]
    sd = train.std(ddof=1)
    ef = EfficientFrontier(None, RM.sample_cov(train, returns_data=True, frequency=PPY), weight_bounds=(0, 1))
    ef.min_volatility()
    return {"equal_weight": pd.Series(1.0 / n, index=train.columns), "inverse_volatility": (1 / sd) / (1 / sd).sum(),
            "sample_min_variance": pd.Series(ef.weights, index=train.columns, dtype=float).clip(lower=0)}


SLEEVE_KEYS = ("risky_expected_return_ann", "risky_volatility_ann", "risky_sharpe_ann", "risky_max_weight",
               "risky_effective_n", "risky_sum_weights", "cash_weight", "cash_return_assumed_ann",
               "total_expected_return_ann", "total_volatility_ann", "total_sharpe_ann", "sharpe_excess_rate_ann")


def sleeve_report(w: pd.Series, mu: pd.Series, cov: pd.DataFrame, cash_weight: float, cash_rate_ann: float,
                  risk_free_rate: float) -> dict[str, Any]:
    """Risky-sleeve and total-portfolio figures from one weight vector and the stated assumptions.

    ``w`` sums to 1 over the risky assets; the ``CASH`` row of the stored weights is outside it. Cash is assumed to
    earn ``cash_rate_ann`` with zero variance and zero covariance with every asset, so the total figures are arithmetic
    rather than a second estimate: total return = (1 - c) r + c r_cash, total volatility = (1 - c) vol. Both Sharpe
    ratios subtract the same ``risk_free_rate``, which is why they agree exactly when the cash rate equals it — holding
    risk-free cash next to a portfolio scales its excess return and its volatility by the same (1 - c) and cannot
    change its Sharpe. Reporting both makes the sleeve choice visible instead of silently rebasing the numbers."""
    wv = w.to_numpy(dtype=float)
    var = float(wv @ cov.to_numpy() @ wv)
    vol = math.sqrt(max(var, 0.0))
    ret = float(wv @ mu.to_numpy())
    k = 1.0 - float(cash_weight)
    tot_ret = k * ret + float(cash_weight) * float(cash_rate_ann)
    tot_vol = k * vol
    return {"risky_expected_return_ann": ret, "risky_volatility_ann": vol,
            "risky_sharpe_ann": (ret - risk_free_rate) / vol if vol > 0 else None,
            "risky_max_weight": float(wv.max()), "risky_effective_n": float(1 / (wv ** 2).sum()),
            "risky_sum_weights": float(wv.sum()),
            "cash_weight": float(cash_weight), "cash_return_assumed_ann": float(cash_rate_ann),
            "total_expected_return_ann": tot_ret, "total_volatility_ann": tot_vol,
            "total_sharpe_ann": (tot_ret - risk_free_rate) / tot_vol if tot_vol > 0 else None,
            "sharpe_excess_rate_ann": float(risk_free_rate),
            "sleeve_note": ("risky_* describe the sleeve that sums to 1 inside ``weights``; total_* add the CASH row at "
                            "the assumed cash rate with zero risk; total_* and risky_* Sharpe agree when that cash rate "
                            "is the excess rate used here")}


def oos(test: pd.DataFrame, weights: dict[str, pd.Series], p: dict[str, Any], cost: CostAssumptions
        ) -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = complete(test)
    R = rows.to_numpy(dtype=float)[None, :, :]
    curves, table = {}, []
    sim = {"initial_value": p["initial_value"], "rebalance": "periodic", "rebalance_every": p["rebalance_every"]}
    for name, w in weights.items():
        wv = w.reindex(test.columns).to_numpy(dtype=float) * (1 - p["cash_weight"])
        W, rc = wealth_paths(R, wv, sim, cost)
        W0 = W[0].copy()
        W0[0] = p["initial_value"]            # the capital before the entry trade: the entry cost is inside every figure
        curves[name] = W0
        table.append({"portfolio": name, **perf(pd.Series(W0)), "rebalance_costs": rc["rebalance_costs_mean"],
                      "risky_turnover_from_equal_weight": float(np.abs(w.to_numpy() - 1 / len(w)).sum())})
    idx = pd.Index(["start"] + [pd.Timestamp(d).date().isoformat() for d in rows.index], name="session")
    return pd.DataFrame(curves, index=idx), pd.DataFrame(table)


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
    mu, cov = estimate(train, p)
    w, diag = optimise(mu, cov, train, p)
    usable_test = test.notna().all(axis=1)
    summary: dict[str, Any] = {"objective": p["objective"], "status": diag["status"], "reason": diag.get("reason"),
                               "attainable_return_min": diag.get("attainable_return_min"),
                               "attainable_return_max": diag.get("attainable_return_max"),
                               "train_rows_used": len(train), "train_rows_dropped": len(train_all) - len(train),
                               "test_rows_used": int(usable_test.sum()),
                               "test_rows_excluded_gap_or_mask": int((~usable_test).sum()),
                               "covariance": p["covariance"], "expected_returns": p["expected_returns"],
                               "cash_weight": p["cash_weight"],
                               **{k: diag[k] for k in ("delivered_return", "delivered_volatility", "attainable_volatility_min")
                                  if k in diag}}
    est = pd.DataFrame({"expected_return_ann": mu, "volatility_ann": np.sqrt(np.diag(cov.to_numpy()))}, index=mu.index)
    artifacts: dict[str, Any] = {"estimates": est, "covariance_ann": cov,
                                 "frontier": frontier(mu, cov, p, p["risk_free_rate"])}
    base = baselines(train)
    weights = dict(base)
    if w is not None:
        wv = w.to_numpy()
        summary.update(sleeve_report(w, mu, cov, p["cash_weight"], cost.cash_rate_annual, p["risk_free_rate"]),
                       risky_turnover_from_equal_weight=float(np.abs(wv - 1 / len(wv)).sum()))
        weights = {"selected": w, **base}
    wt = pd.DataFrame({k: v.reindex(mu.index) * (1 - p["cash_weight"]) for k, v in weights.items()})
    wt.loc["CASH"] = p["cash_weight"]
    curves, table = oos(test, weights, p, cost)
    artifacts.update(weights=wt, oos_wealth=curves, oos_comparison=table)
    if w is not None:
        sel = table[table["portfolio"] == "selected"].iloc[0]
        summary.update({f"oos_{k}": sel[k] for k in ("total_return", "vol_ann", "sharpe_ann", "max_drawdown")},
                       oos_rebalance_costs=sel["rebalance_costs"])
    for b in base:
        summary[f"oos_{b}_total_return"] = table.loc[table["portfolio"] == b, "total_return"].iloc[0]
    return EngineResult({k: (float(v) if isinstance(v, np.floating) else v) for k, v in summary.items()}, artifacts)


__all__ = ["SPEC", "run", "estimate", "optimise", "frontier", "baselines", "attainable_return_range",
           "sleeve_report"]
