"""Almgren-Chriss optimal execution (catalogue QR-B12). SYNTHETIC research only: this engine reads no market data.

**The question.** Liquidate a fixed quantity ``X`` of one instrument over a fixed horizon ``T``. Trading fast pays
market impact; trading slowly carries price risk. This engine solves the trade-off explicitly and reports the whole
(expected cost, cost standard deviation) frontier, not a single schedule.

**Model (discrete-time Almgren & Chriss 2000, the form this module implements).** The horizon is ``N = n_slices``
intervals of length ``tau = horizon_days / n_slices`` sessions. Holdings are ``x_0 = X`` down to ``x_N = 0`` and the
trade in interval ``k`` is ``n_k = x_{k-1} - x_k`` (shares, positive for a sell programme).

* Temporary impact acts on the price actually obtained in interval ``k``::

      S~_k = S_{k-1} - (eta / tau) * n_k

  ``eta`` therefore has units ``EGP * session / share^2`` (``tau`` in sessions, ``n`` in shares, so
  ``(eta/tau)*n_k^2`` is EGP). The cost of interval ``k`` is ``(eta/tau) * n_k^2``.
* Permanent impact moves the unaffected price for every later interval::

      S_k = S_{k-1} - gamma * n_k + sigma * sqrt(tau) * xi_k,     xi_k ~ N(0, 1) i.i.d.

  ``gamma`` has units ``EGP / share^2`` (the price change per share traded is ``gamma * n_k``). ``sigma`` is the
  per-share price volatility per sqrt(session), in ``EGP/share/sqrt(session)``; it is derived here from an annualised
  *return* volatility ``sigma_ann`` and the stated ``initial_price`` by ``sigma = initial_price * sigma_ann /
  sqrt(252)``. ``S_0 = initial_price``.

**Decomposition of the expected cost.** The implementation shortfall of the programme is ``C = X S_0 - sum_k n_k
S~_k``. Substituting the two impact laws and taking expectations::

    E[C] = (eta/tau) * sum_k n_k^2                      [temporary component]
         + gamma * sum_k n_k * (X - x_{k-1})            [permanent component]
         + 0                                            [the random walk has zero mean]

and the permanent component telescopes to ``(1/2) gamma X^2 - (1/2) gamma sum_k n_k^2``: the gross permanent charge
``(1/2) gamma X^2`` is charged whatever the schedule, but a schedule that trades in *large* slices pays back
``(1/2) gamma sum_k n_k^2``. So the two components are reported separately (``temp_cost`` and ``perm_cost`` per slice,
``expected_cost_temporary`` / ``expected_cost_permanent`` in the summary) and ``perm_gross_cost = (1/2) gamma X^2``
is reported alongside them so the payback is visible rather than hidden.

**Variance.** With the same substitution the coefficient on ``xi_j`` is ``-sigma sqrt(tau) x_j``, so::

    Var[C] = sigma^2 * tau * sum_{k=1..N} x_k^2

(the remaining holdings after each trade, not the trades). Note ``x_N = 0``, so the last term contributes nothing.

**Objective and closed form.** Minimise ``E[C] + lam Var[C]``; ``lam`` has units ``1/EGP``. Writing
``eta_tilde = eta/tau - gamma/2`` (units ``EGP/share^2``) the objective is, up to the constant ``(1/2) gamma X^2``::

    J(x) = eta_tilde * sum_k n_k^2 + lam * sigma^2 * tau * sum_k x_k^2

The continuous-time Euler-Lagrange equation of this objective is ``eta * x'' = lam * sigma^2 * x`` with
``x(0) = X, x(T) = 0``, whose solution is the closed form used for the reported schedule::

    x_k = X * sinh(kappa * (N - k) * tau) / sinh(kappa * N * tau),     kappa = sqrt(lam * sigma^2 / eta)

**Which eta gives which kappa (the convention this module fixes).** ``kappa = sqrt(lam sigma^2 / eta)`` holds for the
``eta`` of the *temporary* law ``S~_k = S_{k-1} - (eta/tau) n_k`` written above, i.e. ``eta`` in
``EGP*session/share^2``. A module that instead writes the temporary law as ``S~_k = S_{k-1} - eta' n_k`` (impact per
share, no ``tau``) uses ``kappa = sqrt(lam sigma^2 / (eta' * tau))``; the two are the same model with
``eta = eta' * tau``. ``gamma`` does **not** appear in ``kappa``: under this closed form a larger permanent impact
leaves the schedule unchanged and only shifts the expected cost. That is a property of the continuous closed form; the
*exact* discrete optimum does depend on ``gamma`` through ``eta_tilde`` (see below), and the difference is reported.

**Continuous versus exact discrete optimum (stated, not hidden).** The exact minimiser of the discrete objective
``J`` satisfies the linear recurrence ``eta_tilde (x_{j+1} - 2 x_j + x_{j-1}) = lam sigma^2 tau x_j``, whose solution
is the same sinh shape with ``theta = arccosh(1 + lam sigma^2 tau / (2 eta_tilde))`` in place of ``kappa tau``, i.e.
``kappa_discrete = theta / tau``. As ``tau -> 0`` with ``T`` fixed, ``eta_tilde -> eta/tau`` and
``theta/tau -> sqrt(lam sigma^2 / eta) = kappa``, so the reported closed form converges to the exact discrete optimum.
The measured order (asserted in the tests) is **first order** in ``tau`` when ``gamma > 0`` — the ``O(tau)`` term is
the permanent-impact payback ``-gamma/2`` inside ``eta_tilde`` — and **second order** when ``gamma = 0``. Both
schedules are computed and both objectives are reported (``exact_discrete_objective``,
``closed_form_objective_gap``); the closed form is the reported ``schedule`` because it is the catalogue's definition,
and the gap makes the discretisation error an output rather than an assumption.

**Domain.** ``run()`` refuses (``MethodRefused``) when ``eta/tau <= gamma/2`` (``eta_tilde <= 0``, equality included):
there the reported interior schedule and frontier are not a valid cost/risk trade-off (T-033 DEFECT-1, repaired in T-036).

**Units are part of the result.** ``total_shares`` in shares (fractional shares are allowed and stated as such: the
model is continuous in quantity and does not model lot sizes), ``initial_price`` in EGP/share, ``sigma_ann`` as an
annualised return volatility (dimensionless), ``sigma`` in EGP/share/sqrt(session), ``eta`` in EGP*session/share^2,
``gamma`` in EGP/share^2, ``lam`` in 1/EGP, ``tau`` in sessions, every cost in EGP and also in basis points of the
initial notional ``X * initial_price``.

**Limitations.** SYNTHETIC: the engine takes no price, no volume, no order book and no venue rule, so nothing here is
an EGX-tradeable schedule and no order is ever sent. The random walk is arithmetic and can in principle cross zero
(the count of such paths is reported). Impact is linear and deterministic in the slice size, with no spread, no fee,
no queue, no partial fill, no intraday seasonality and no volume constraint; ``CostAssumptions`` is deliberately not
applied because the impact coefficients are this model's own cost terms. No parameter is estimated from data.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

VERSION = "almgren-chriss/2"
SESSIONS_PER_YEAR = 252

CONVENTION = (
    "discrete Almgren-Chriss (2000), N slices of tau = horizon_days/n_slices sessions; x_0 = X, x_N = 0, "
    "n_k = x_{k-1} - x_k; TEMPORARY: S~_k = S_{k-1} - (eta/tau) n_k (eta in EGP*session/share^2); PERMANENT: "
    "S_k = S_{k-1} - gamma n_k (gamma in EGP/share^2); E[C] = (eta/tau) sum n_k^2 + gamma sum_k n_k (X - x_{k-1}) "
    "= (eta/tau) sum n_k^2 + (1/2) gamma X^2 - (1/2) gamma sum n_k^2; Var[C] = sigma^2 tau sum_k x_k^2; objective "
    "E[C] + lam Var[C] (lam in 1/EGP); closed form x_k = X sinh(kappa (N-k) tau)/sinh(kappa N tau) with "
    "kappa = sqrt(lam sigma^2 / eta); risk-neutral limit lam = 0 gives TWAP (equal slices)"
)

SPEC = EngineSpec(
    name="execution", version=VERSION, title="Almgren-Chriss optimal execution (synthetic)",
    summary=("Discrete Almgren-Chriss liquidation: temporary and permanent impact separated, the closed-form schedule, "
             "the (expected cost, cost std) efficient frontier over risk aversion, the risk-neutral TWAP limit, the "
             "exact discrete optimum for comparison, and a seeded Monte Carlo check of the analytic cost moments."),
    panel_kinds=("none",),   # the engine reads no panel: a data origin on its result would be a false claim
    params=(
        ParamSpec("n_slices", "int", 10, "number of intervals N the horizon is split into", 2, 500),
        ParamSpec("total_shares", "float", 100_000.0, "quantity to liquidate X (shares; fractional allowed)", 1.0, 1e12),
        ParamSpec("initial_price", "float", 20.0, "starting unaffected price S_0 (EGP per share)", 0.01, 1e6),
        ParamSpec("sigma_ann", "float", 0.30, "annualised RETURN volatility of the price (dimensionless)", 0.001, 5.0),
        ParamSpec("horizon_days", "float", 10.0, "liquidation horizon T (sessions)", 0.5, 250.0),
        ParamSpec("eta", "float", 2e-6, "temporary impact coefficient (EGP*session/share^2; cost = (eta/tau) n^2)",
                  1e-12, 1e3),
        ParamSpec("gamma", "float", 4e-7, "permanent impact coefficient (EGP/share^2; price move = gamma n)", 0.0, 1e3),
        ParamSpec("lam", "float", 1e-7, "risk aversion on cost variance (1/EGP)", 0.0, 1e-2),
        ParamSpec("n_frontier", "int", 12, "points on the (expected cost, cost std) frontier", 3, 60),
        ParamSpec("n_mc_paths", "int", 4000, "Monte Carlo price paths for the realised-cost check", 200, 200_000),
    ),
    uses_costs=False, min_assets=1,
    limitations=(
        "SYNTHETIC: no price, volume, order book or venue rule is read; nothing here is an EGX-tradeable schedule and "
        "no order is ever sent.",
        "Impact is linear and deterministic in slice size: no bid-ask spread, fee, queue, partial fill, volume "
        "constraint or intraday seasonality. CostAssumptions is not applied (eta and gamma are this model's costs).",
        "The unaffected price is an arithmetic random walk with constant volatility and no drift; it can cross zero "
        "(the number of such simulated paths is reported).",
        "The reported schedule is the continuous closed form, not the exact discrete optimum: the objective gap is "
        "reported so the discretisation error is visible.",
        "No parameter is estimated from data; results are properties of the stated assumptions only.",
        "run() refuses when eta/tau <= gamma/2 (eta_tilde <= 0): there the interior schedule and frontier are not a "
        "valid cost/risk trade-off. Use more slices, a shorter horizon, a lower gamma or a higher eta.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT RUN (the model reads no market data)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="execution",
    purpose=("Liquidate a stated quantity over a stated horizon, trading expected market impact against the variance "
             "of the execution cost, and report the whole frontier rather than one schedule."),
    inputs=("total_shares (shares, stated)", "initial_price (EGP/share, stated)", "sigma_ann (annualised return vol)",
            "eta (EGP*session/share^2)", "gamma (EGP/share^2)", "lam (1/EGP)"),
    timing=("one horizon of horizon_days sessions split into n_slices intervals; no calendar, no intraday "
            "microstructure, no look-ahead (the schedule is fixed before any price is drawn)"),
    produces=("execution_schedule", "cost_variance_frontier"),
    comparable=("expected_cost", "cost_std", "objective"),
    evidence="NUMERICALLY_VERIFIED",
)


# --------------------------------------------------------------------------------------------- closed forms
def _sinh_ratio(a: float, b: float) -> float:
    """``sinh(a) / sinh(b)`` for ``0 <= a <= b`` without overflow (``b`` may be hundreds)."""
    if a <= 0.0:
        return 0.0
    return math.exp(a - b) * (-math.expm1(-2.0 * a)) / (-math.expm1(-2.0 * b))


def kappa_of(lam: float, sigma: float, eta: float) -> float:
    """The closed-form decay rate ``kappa = sqrt(lam sigma^2 / eta)`` (units 1/session) for ``eta`` in
    EGP*session/share^2. ``lam = 0`` gives ``kappa = 0`` (risk-neutral)."""
    if eta <= 0:
        raise MethodRefused("eta must be positive (temporary impact coefficient, EGP*session/share^2)")
    if lam < 0:
        raise MethodRefused("lam must be non-negative (risk aversion on cost variance, 1/EGP)")
    if lam == 0:
        return 0.0
    return math.sqrt(lam * sigma * sigma / eta)


def _enforce(x: np.ndarray, total_shares: float) -> np.ndarray:
    """Hold the schedule's exact invariants: ``x_0 = X``, ``x_N = 0``, non-negative and monotone non-increasing."""
    out = np.clip(np.asarray(x, dtype=float).copy(), 0.0, None)
    out = np.minimum.accumulate(out)
    out[0] = float(total_shares)
    out[-1] = 0.0
    return out


def twap_holdings(n_slices: int, total_shares: float) -> np.ndarray:
    """Equal slices: ``x_k = X (N-k)/N`` (the risk-neutral ``lam = 0`` schedule)."""
    k = np.arange(n_slices + 1, dtype=float)
    return _enforce(total_shares * (1.0 - k / n_slices), total_shares)


def closed_form_holdings(n_slices: int, total_shares: float, kappa: float, tau: float) -> np.ndarray:
    """``x_k = X sinh(kappa (N-k) tau) / sinh(kappa N tau)``; ``kappa = 0`` gives exactly the TWAP schedule."""
    if kappa <= 0.0:
        return twap_holdings(n_slices, total_shares)
    b = kappa * tau * n_slices
    x = np.array([total_shares * _sinh_ratio(kappa * tau * (n_slices - k), b) for k in range(n_slices + 1)])
    return _enforce(x, total_shares)


def eta_tilde(eta: float, gamma: float, tau: float) -> float:
    """``eta_tilde = eta/tau - gamma/2`` (EGP/share^2): the effective temporary coefficient of the DISCRETE objective,
    after the permanent-impact payback ``-(1/2) gamma sum n_k^2`` is folded in."""
    return eta / tau - 0.5 * gamma


def exact_discrete_holdings(n_slices: int, total_shares: float, sigma: float, eta: float, gamma: float, lam: float,
                            tau: float) -> np.ndarray:
    """The exact minimiser of the discrete objective: the sinh schedule with ``kappa tau = theta`` where
    ``cosh(theta) = 1 + lam sigma^2 tau / (2 eta_tilde)``. Raises when ``eta_tilde <= 0``, because then the discrete
    problem has no interior minimum (the permanent payback more than pays for infinite trading)."""
    et = eta_tilde(eta, gamma, tau)
    if et <= 0:
        raise MethodRefused(f"eta/tau = {eta / tau:.6g} does not exceed gamma/2 = {gamma / 2:.6g}: the discrete problem "
                         "has no interior optimum (permanent-impact payback exceeds the temporary charge), so the "
                         "exact discrete schedule is undefined for these parameters")
    if lam == 0:
        return twap_holdings(n_slices, total_shares)
    c = lam * sigma * sigma * tau / et                      # cosh(theta) = 1 + c/2, c >= 0
    theta = 2.0 * math.asinh(math.sqrt(c) / 2.0)            # numerically stable for tiny c
    return closed_form_holdings(n_slices, total_shares, theta / tau, tau)


# --------------------------------------------------------------------------------------------- cost moments
def trades_of(x: np.ndarray) -> np.ndarray:
    """Slice sizes ``n_k = x_{k-1} - x_k`` (shares, positive for a sell programme)."""
    return -np.diff(np.asarray(x, dtype=float))


def expected_cost_parts(x: np.ndarray, total_shares: float, eta: float, gamma: float, tau: float
                        ) -> tuple[float, float, float]:
    """``(temporary, permanent, total)`` expected cost of the schedule, in EGP.

    temporary = ``(eta/tau) sum n_k^2``; permanent = ``gamma sum_k n_k (X - x_{k-1})`` = ``(1/2) gamma X^2 -
    (1/2) gamma sum n_k^2``. Both are the exact discrete expectations of the model above, not approximations."""
    n = trades_of(x)
    temp = (eta / tau) * float(np.sum(n * n))
    perm = gamma * float(np.sum(n * (total_shares - np.asarray(x, dtype=float)[:-1])))
    return temp, perm, temp + perm


def cost_variance(x: np.ndarray, sigma: float, tau: float) -> float:
    """``Var[C] = sigma^2 tau sum_k x_k^2`` (EGP^2)."""
    xx = np.asarray(x, dtype=float)[1:]                      # x_1..x_N; x_N = 0 so including it changes nothing
    return sigma * sigma * tau * float(np.sum(xx * xx))


def expected_price_path(x: np.ndarray, total_shares: float, eta: float, gamma: float, tau: float,
                        initial_price: float) -> np.ndarray:
    """Expected price obtained in each slice, ``E[S~_k] = S_0 - gamma (X - x_{k-1}) - (eta/tau) n_k`` (EGP/share)."""
    n = trades_of(x)
    return initial_price - gamma * (total_shares - np.asarray(x, dtype=float)[:-1]) - (eta / tau) * n


def schedule_frame(x: np.ndarray, total_shares: float, eta: float, gamma: float, tau: float, sigma: float,
                   initial_price: float, label: str) -> pd.DataFrame:
    """The per-slice table: holdings, trades, expected price, the two cost components and the variance share."""
    n = trades_of(x)
    temp, perm, _ = expected_cost_parts(x, total_shares, eta, gamma, tau)
    px = expected_price_path(x, total_shares, eta, gamma, tau, initial_price)
    var_total = cost_variance(x, sigma, tau)
    var_contrib = sigma * sigma * tau * np.asarray(x, dtype=float)[1:] ** 2
    df = pd.DataFrame({
        "slice": np.arange(1, len(n) + 1),
        "holdings_before": np.asarray(x, dtype=float)[:-1],
        "trade": n,
        "holdings_after": np.asarray(x, dtype=float)[1:],
        "expected_price": px,
        "temp_cost": (eta / tau) * n * n,
        "perm_cost": gamma * n * (total_shares - np.asarray(x, dtype=float)[:-1]),
        "variance_contribution": var_contrib,
    })
    df.insert(0, "schedule", label)
    df.attrs.update(temp=temp, perm=perm, variance=var_total)
    return df


def simulate_realised_cost(x: np.ndarray, total_shares: float, eta: float, gamma: float, tau: float, sigma: float,
                           initial_price: float, n_paths: int, rng: np.random.Generator
                           ) -> tuple[np.ndarray, np.ndarray, int]:
    """Monte Carlo the FULL price path and the realised implementation shortfall, independently of the closed form.

    For each path the unaffected price is ``S_k = S_{k-1} - gamma n_k + sigma sqrt(tau) xi_k`` and the price obtained
    in slice ``k`` is ``S~_k = S_{k-1} - (eta/tau) n_k``; the realised cost is ``X S_0 - sum_k n_k S~_k``. Returns the
    per-path cost (EGP), the per-path minimum unaffected price, and how many paths went non-positive."""
    n = trades_of(x)
    N = len(n)
    xi = rng.standard_normal((n_paths, N))
    S = np.empty((n_paths, N + 1))
    S[:, 0] = initial_price
    for k in range(N):
        S[:, k + 1] = S[:, k] - gamma * n[k] + sigma * math.sqrt(tau) * xi[:, k]
    obtained = S[:, :-1] - (eta / tau) * n[None, :]
    revenue = np.sum(n[None, :] * obtained, axis=1)
    return total_shares * initial_price - revenue, S.min(axis=1), int(np.sum(S.min(axis=1) <= 0.0))


def frontier_rows(lams: np.ndarray, n_slices: int, total_shares: float, sigma: float, eta: float, gamma: float,
                  tau: float) -> pd.DataFrame:
    """One row per risk aversion: the closed-form schedule's expected cost, cost std and objective."""
    rows = []
    for lam in np.asarray(lams, dtype=float):
        kap = kappa_of(float(lam), sigma, eta)
        x = closed_form_holdings(n_slices, total_shares, kap, tau)
        temp, perm, total = expected_cost_parts(x, total_shares, eta, gamma, tau)
        var = cost_variance(x, sigma, tau)
        n = trades_of(x)
        twap_n = total_shares / n_slices
        rows.append({"lam": float(lam), "kappa": kap, "expected_cost": total, "expected_cost_temporary": temp,
                     "expected_cost_permanent": perm, "variance": var, "cost_std": math.sqrt(var),
                     "objective": total + float(lam) * var, "mean_trade": float(n.mean()),
                     "max_trade": float(n.max()),
                     "first_trade_share": float(n[0] / twap_n) if twap_n > 0 else None,
                     "trade_concentration": float(np.sum(n * n) / (total_shares * total_shares / n_slices))})
    return pd.DataFrame(rows)


def _strategy_row(label: str, x: np.ndarray, total_shares: float, sigma: float, eta: float, gamma: float, tau: float,
                  lam: float) -> dict[str, Any]:
    temp, perm, total = expected_cost_parts(x, total_shares, eta, gamma, tau)
    var = cost_variance(x, sigma, tau)
    n = trades_of(x)
    return {"strategy": label, "expected_cost": total, "expected_cost_temporary": temp, "expected_cost_permanent": perm,
            "variance": var, "cost_std": math.sqrt(var), "objective": total + lam * var,
            "mean_trade": float(n.mean()), "max_trade": float(n.max()), "n_slices": len(n)}


@register(SPEC)
def run(panel: ResearchPanel | None, p: dict[str, Any], seed: int | None, cost: CostAssumptions | None) -> EngineResult:
    """Solve the discrete Almgren-Chriss programme for the stated parameters and report the frontier and diagnostics."""
    if seed is None:
        raise MethodRefused("the Monte Carlo check of the analytic cost moments needs a seed (reproducibility); pass one")
    N = int(p["n_slices"])
    X = float(p["total_shares"])
    lam = float(p["lam"])
    eta = float(p["eta"])
    gamma = float(p["gamma"])
    T = float(p["horizon_days"])
    s0 = float(p["initial_price"])
    if N < 2:
        raise MethodRefused("n_slices must be at least 2 (a single slice has no trade-off to solve)")
    if X <= 0:
        raise MethodRefused("total_shares must be positive")
    if not p["sigma_ann"] > 0:
        raise MethodRefused("sigma_ann must be positive (annualised return volatility)")
    if eta <= 0:
        raise MethodRefused("eta must be positive (temporary impact coefficient, EGP*session/share^2); a zero temporary "
                         "impact would make infinitely fast trading free")
    if gamma < 0:
        raise MethodRefused("gamma must be non-negative (permanent impact coefficient, EGP/share^2)")
    if lam < 0:
        raise MethodRefused("lam must be non-negative (risk aversion on cost variance, 1/EGP)")
    if T <= 0:
        raise MethodRefused("horizon_days must be positive (sessions)")
    if s0 <= 0:
        raise MethodRefused("initial_price must be positive (EGP per share)")

    tau = T / N
    if eta / tau <= gamma / 2.0:
        raise MethodRefused(
            f"eta/tau = {eta / tau:.6g} does not exceed gamma/2 = {gamma / 2.0:.6g} (eta = {eta:.6g}, tau = {tau:.6g} "
            f"sessions, gamma = {gamma:.6g}): eta_tilde = eta/tau - gamma/2 must be positive. Outside that bound the "
            "reported interior schedule and frontier are not a valid cost/risk trade-off (expected cost does not rise as "
            "risk aversion rises: it is flat at eta_tilde = 0 and falls for eta_tilde < 0; over sell-only schedules "
            "selling everything in slice 1 is a minimum, not unique at lam = 0). Use more slices "
            "(n_slices), a shorter horizon_days, a lower gamma or a higher eta so that eta/tau > gamma/2")
    sigma = s0 * float(p["sigma_ann"]) / math.sqrt(SESSIONS_PER_YEAR)     # EGP/share per sqrt(session)
    notional = X * s0
    kappa = kappa_of(lam, sigma, eta)
    x = closed_form_holdings(N, X, kappa, tau)
    x_twap = twap_holdings(N, X)

    temp, perm, total = expected_cost_parts(x, X, eta, gamma, tau)
    var = cost_variance(x, sigma, tau)
    objective = total + lam * var
    twap_temp, twap_perm, twap_total = expected_cost_parts(x_twap, X, eta, gamma, tau)
    twap_var = cost_variance(x_twap, sigma, tau)
    twap_objective = twap_total + lam * twap_var

    # ---- the exact discrete optimum, and the gap between it and the reported closed form
    exact_note = "computed"
    try:
        x_exact = exact_discrete_holdings(N, X, sigma, eta, gamma, lam, tau)
        exact_temp, exact_perm, exact_total = expected_cost_parts(x_exact, X, eta, gamma, tau)
        exact_var = cost_variance(x_exact, sigma, tau)
        exact_objective = exact_total + lam * exact_var
        exact_gap = objective - exact_objective
        exact_kappa = (2.0 * math.asinh(math.sqrt(lam * sigma * sigma * tau / eta_tilde(eta, gamma, tau)) / 2.0) / tau
                       if lam > 0 else 0.0)
    except ValueError as e:
        x_exact, exact_objective, exact_gap, exact_kappa = None, None, None, None
        exact_note = str(e)

    # ---- frontier
    lam_ref = (twap_total / twap_var) if twap_var > 0 else (lam if lam > 0 else 1e-8)
    lam_ref = lam_ref if lam_ref > 0 else 1e-8
    n_pos = max(1, int(p["n_frontier"]) - 1)
    lams = np.unique(np.concatenate([[0.0], np.geomspace(lam_ref / 100.0, lam_ref * 100.0, n_pos), [lam]]))
    frontier = frontier_rows(lams, N, X, sigma, eta, gamma, tau)

    # ---- seeded Monte Carlo of the realised cost, checked against the analytic moments
    rng = np.random.default_rng(seed)
    mc, mc_min_price, mc_nonpos = simulate_realised_cost(x, X, eta, gamma, tau, sigma, s0, int(p["n_mc_paths"]), rng)
    M = len(mc)
    mc_mean, mc_sd = float(mc.mean()), float(mc.std(ddof=1))
    se_mean = mc_sd / math.sqrt(M)
    sd_se = math.sqrt(2.0 / (M - 1)) * math.sqrt(var) if var > 0 else 0.0
    mc_z_mean = (mc_mean - total) / se_mean if se_mean > 0 else 0.0
    mc_sd_ratio = mc_sd / math.sqrt(var) if var > 0 else None

    comparison = pd.DataFrame([
        _strategy_row("almgren_chriss", x, X, sigma, eta, gamma, tau, lam),
        _strategy_row("twap", x_twap, X, sigma, eta, gamma, tau, lam),
        *([_strategy_row("exact_discrete", x_exact, X, sigma, eta, gamma, tau, lam)] if x_exact is not None else []),
    ])

    summary: dict[str, Any] = {
        "convention": CONVENTION,
        "n_slices": N, "total_shares": X, "horizon_days": T, "tau_sessions": tau,
        "initial_price": s0, "sigma_ann": float(p["sigma_ann"]), "sigma_price_per_sqrt_session": sigma,
        "eta": eta, "gamma": gamma, "lam": lam, "kappa": kappa,
        "eta_units": "EGP*session/share^2: cost of slice k = (eta/tau) * n_k^2 with tau in sessions and n_k in shares",
        "gamma_units": "EGP/share^2: the unaffected price falls by gamma * n_k per share traded",
        "sigma_units": "EGP/share per sqrt(session); derived as initial_price * sigma_ann / sqrt(252)",
        "lam_units": "1/EGP: the objective is expected_cost (EGP) + lam * variance (EGP^2)",
        "tau_units": "sessions (horizon_days / n_slices)",
        "expected_cost": total, "expected_cost_temporary": temp, "expected_cost_permanent": perm,
        "perm_gross_cost": 0.5 * gamma * X * X,
        "cost_variance": var, "cost_std": math.sqrt(var), "objective": objective,
        "expected_cost_bps": total / notional * 1e4 if notional > 0 else None,
        "cost_std_bps": math.sqrt(var) / notional * 1e4 if notional > 0 else None,
        "initial_notional": notional,
        "twap_expected_cost": twap_total, "twap_cost_std": math.sqrt(twap_var), "twap_objective": twap_objective,
        "objective_improvement_vs_twap": twap_objective - objective,
        "objective_improvement_vs_twap_pct": ((twap_objective - objective) / twap_objective * 100.0
                                             if twap_objective > 0 else None),
        "exact_discrete_objective": exact_objective, "closed_form_objective_gap": exact_gap,
        "kappa_discrete": exact_kappa, "exact_discrete_status": exact_note,
        "frontier_points": int(len(frontier)),
        "risk_neutral_limit": "lam = 0 gives kappa = 0 and exactly equal slices (TWAP)",
        "monte_carlo": {"paths": M, "realised_cost_mean": mc_mean, "realised_cost_sd": mc_sd,
                        "analytic_mean": total, "analytic_sd": math.sqrt(var),
                        "standard_error_of_mean": se_mean, "z_of_mean_vs_analytic": mc_z_mean,
                        "realised_sd_over_analytic_sd": mc_sd_ratio,
                        "tolerance_note": "|mean - analytic| is judged against the sample's own standard error; the "
                                          "sample sd against its asymptotic standard error sqrt(2/(M-1)) * sd",
                        "paths_with_nonpositive_price": mc_nonpos, "lowest_price_seen": float(mc_min_price.min())},
        "status": "SYNTHETIC (no market data read; not an executable schedule)",
    }
    artifacts: dict[str, Any] = {
        "schedule": schedule_frame(x, X, eta, gamma, tau, sigma, s0, "almgren_chriss"),
        "frontier": frontier,
        "comparison": comparison,
    }
    if x_exact is not None:
        artifacts["schedule_exact_discrete"] = schedule_frame(x_exact, X, eta, gamma, tau, sigma, s0, "exact_discrete")
    return EngineResult(summary, artifacts)


__all__ = ["SPEC", "run", "CONVENTION", "kappa_of", "eta_tilde", "twap_holdings", "closed_form_holdings",
           "exact_discrete_holdings", "trades_of", "expected_cost_parts", "cost_variance", "expected_price_path",
           "simulate_realised_cost", "frontier_rows", "schedule_frame"]
