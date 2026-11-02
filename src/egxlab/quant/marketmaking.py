"""Avellaneda-Stoikov market making (catalogue QR-B11). SYNTHETIC research only: this engine reads no market data.

**The question.** A market maker quotes a bid and an ask around a mid price and accumulates inventory as the two sides
fill unequally. Carrying inventory is risky; quoting too far out earns nothing. This engine solves the finite-horizon
inventory-control problem of Avellaneda & Stoikov (2008) in closed form, then *simulates* it against a
symmetric-quoting baseline on the same seeded price paths and the same seeded fill draws, so the comparison is paired.

**Model.** Mid price ``S`` is an arithmetic random walk with volatility ``sigma`` (no drift, no jumps). The maker has
inventory ``q`` (shares), cash ``x``, a finite horizon ``T`` and exponential utility with risk aversion ``gamma``.

* **Reservation (indifference) price.** With the exponential-utility ansatz
  ``v(x, s, q, t) = -exp(-gamma x) exp(-gamma q s) exp(f(q, t))`` and the terminal condition ``v(T) = -exp(-gamma(x+qs))``,
  the HJB equation is solved by ``f(q, t) = (gamma^2 sigma^2 q^2 / 2)(T - t) + C (T - t)``, giving the indifference
  price at which the maker is equally happy to hold ``q`` or to be flat::

      r(s, q, t) = s - q * gamma * sigma^2 * (T - t)

  With ``q > 0`` (long) the reservation price is strictly BELOW the mid: the maker must be paid to keep the position.
* **Optimal quotes.** Maximising each side's fill intensity against the exponential utility gives equal distances from
  the reservation price (the ``gamma``-small approximation of the paper, which drops the two exponential fill terms at
  leading order and is why the answer is affine in ``q`` and linear in ``T - t``)::

      delta^a = delta^b = (1/gamma) * ln(1 + gamma/kappa) + (1/2) * gamma * sigma^2 * (T - t)

  with ``p^a = r + delta^a`` and ``p^b = r - delta^b``. Total spread::

      delta^a + delta^b = gamma * sigma^2 * (T - t) + (2/gamma) * ln(1 + gamma/kappa)

  which is the paper's formula, and it decays to ``(2/gamma) ln(1 + gamma/kappa)`` at ``t = T``.
* **Distances from the mid (the asymmetric form).** Because the quotes are symmetric around ``r`` they are asymmetric
  around ``s``::

      delta^a_mid = (1/gamma) ln(1 + gamma/kappa) + ((1 - 2q)/2) * gamma * sigma^2 * (T - t)
      delta^b_mid = (1/gamma) ln(1 + gamma/kappa) + ((1 + 2q)/2) * gamma * sigma^2 * (T - t)

  and their sum is the spread formula above. This module uses exactly this split. It is the paper's inventory term
  written with the opposite sign convention on ``q`` (the brief's ``(2q+1)/2`` form); with THIS convention a long
  inventory lowers both quotes, which is what actually reduces inventory: the ask gets closer to the mid and the bid
  gets further away. The module's tests assert both properties (reservation below the mid for ``q > 0``, and both
  quotes strictly decreasing in ``q``).
* **Limiting case.** As ``gamma -> 0`` the spread tends to ``2/kappa``: the inventory term vanishes and the
  ``(2/gamma) ln(1 + gamma/kappa)`` term tends to ``2/kappa``. Demonstrated numerically in the tests.

**Fill model: an ASSUMPTION, not a matching engine.** A quote at distance ``delta`` from the mid is filled with
Poisson intensity::

      lambda(delta) = A * exp(-kappa * delta)

and the probability that the side fills at least once inside a step of length ``dt`` is ``1 - exp(-lambda dt)``, with
at most one fill per side per step (the quote is re-posted each step). ``A`` is the fill rate at a zero distance and
``kappa`` the decay of that rate with distance. Nothing here is a queue, a book, a priority rule or a trade-through
model, and no fill is ever sent to any venue.

**Units.** The model is expressed per unit of the asset, so prices are per share throughout. ``mid_price`` in
EGP/share, ``sigma`` in EGP/share/sqrt(minute), ``gamma`` and ``kappa`` in share/EGP (i.e. 1/(EGP per share), so that
``q gamma sigma^2 (T-t)`` is EGP/share and ``kappa * delta`` is dimensionless), ``delta`` in EGP/share, ``A`` in fills
per minute per side, ``horizon_minutes`` in minutes, ``q`` and ``q_max`` and ``lot_shares`` in shares. Every reported
rate carries its unit in the summary.

**Accounting.** ``cash`` starts at zero and ``q`` at zero. An ask fill sells ``lot_shares`` at ``p^a`` (cash up, ``q``
down); a bid fill buys ``lot_shares`` at ``p^b`` (cash down, ``q`` up). Terminal P&L is::

      terminal_pnl = cash + q_terminal * mid_terminal - liquidation_cost - initial_cash      (initial_cash = 0)

with ``terminal_liquidation = "mark_at_mid"`` giving ``liquidation_cost = 0`` (liquidate free at the final mid) or
``"penalise_spread"`` charging ``|q_terminal| * half_spread(0)``, i.e. crossing half the closing spread. This identity
is asserted on every simulated path: no P&L appears from nowhere. The inventory limit ``q_max`` blocks the bid at
``q >= q_max`` and the ask at ``q <= -q_max``; the quotes are floored at zero distance from the mid (never crossing),
and how often that floor binds is reported because the closed form is out of its validity range when it does.

**Limitations.** SYNTHETIC: no market data, no order book, no queue position, no adverse selection, no latency, no
fees, no exchange rules, no lot or tick constraints, no borrow. Fills are the Poisson assumption above. The mid is a
driftless arithmetic random walk with constant volatility, so the model cannot show informed flow, volatility
clustering or a real spread. The reported P&L is the P&L of a simulation under stated assumptions, not evidence that a
strategy is profitable, and it is never an EGX-tradeable result. No live orders, ever.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import EngineResult, EngineSpec, MethodRefused, ParamSpec, register

# /2 (T-027): the saved ``quotes.reservation`` column is the pre-fill reservation price of the quotes in its own row;
# every trading output is unchanged. The version is part of the experiment id, so /1 records are not reinterpreted.
VERSION = "avellaneda-stoikov/2"

FILL_ASSUMPTION = (
    "Poisson: a quote at distance delta from the mid fills with intensity lambda(delta) = A * exp(-kappa * delta); "
    "P(at least one fill in a step of length dt) = 1 - exp(-lambda*dt), at most one fill per side per step. This is an "
    "ASSUMPTION about fills, not a matching-engine fill: no book, queue, priority or adverse selection is modelled."
)

CONVENTION = (
    "Avellaneda-Stoikov (2008) finite horizon, exponential utility, driftless arithmetic mid. "
    "r(s,q,t) = s - q*gamma*sigma^2*(T-t); delta^a = delta^b = (1/gamma)ln(1+gamma/kappa) + "
    "(1/2)gamma*sigma^2*(T-t) measured from r, so p^a = r + delta^a and p^b = r - delta^b; distances from the mid are "
    "delta^a_mid = (1/gamma)ln(1+gamma/kappa) + ((1-2q)/2)gamma*sigma^2*(T-t) and "
    "delta^b_mid = (1/gamma)ln(1+gamma/kappa) + ((1+2q)/2)gamma*sigma^2*(T-t), summing to "
    "gamma*sigma^2*(T-t) + (2/gamma)ln(1+gamma/kappa); long inventory lowers BOTH quotes. "
    "Fills: Poisson lambda = A exp(-kappa delta). Units: prices EGP/share, sigma EGP/share/sqrt(minute), gamma and "
    "kappa share/EGP, A fills/minute/side, q shares, horizon minutes."
)

SPEC = EngineSpec(
    name="marketmaking", version=VERSION, title="Avellaneda-Stoikov market making (synthetic)",
    summary=("Closed-form reservation price and optimal quotes, Poisson fill simulation on seeded mid-price paths, and a "
             "paired same-seed comparison against symmetric quoting: inventory control, P&L distribution and the exact "
             "cash/inventory reconciliation."),
    panel_kinds=("synthetic", "demo", "staged", "none"),
    params=(
        ParamSpec("horizon_minutes", "float", 270.0, "quoting horizon T (minutes; one EGX session is 270)",
                  1.0, 1440.0),
        ParamSpec("n_steps", "int", 270, "simulation steps over the horizon", 10, 5000),
        ParamSpec("mid_price", "float", 20.0, "starting mid price S_0 (EGP per share)", 0.01, 1e6),
        ParamSpec("sigma_bps_per_sqrt_min", "float", 5.0, "mid volatility (bps of the mid per sqrt(minute))",
                  0.0, 1000.0),
        ParamSpec("gamma", "float", 0.02, "risk aversion (share/EGP: 1/(EGP per share))", 0.0, 100.0),
        ParamSpec("kappa", "float", 20.0, "fill-intensity decay with quote distance (share/EGP)", 0.0, 1e6),
        ParamSpec("A", "float", 0.2, "fill intensity at zero distance (fills per minute per side)", 0.0, 1e4),
        ParamSpec("q_max", "int", 200, "inventory limit (shares, either sign)", 1, 10_000_000),
        ParamSpec("lot_shares", "int", 10, "shares per fill", 1, 1_000_000),
        ParamSpec("n_paths", "int", 500, "simulated mid-price paths", 50, 20_000),
        ParamSpec("terminal_liquidation", "choice", "mark_at_mid",
                  "terminal treatment of leftover inventory",
                  choices=("mark_at_mid", "penalise_spread")),
    ),
    uses_costs=False, min_assets=1,
    limitations=(
        "SYNTHETIC: no market data, order book, queue, latency, fee, tick/lot rule or exchange rule is read; nothing "
        "here is an EGX-tradeable strategy and no order is ever sent.",
        "Fills are the Poisson ASSUMPTION lambda = A exp(-kappa delta), not a matching-engine fill; adverse selection "
        "and informed flow are absent, so simulated P&L is optimistic by construction.",
        "The mid is a driftless arithmetic random walk with constant volatility: no clustering, no jumps, no regimes.",
        "The closed-form quotes are the paper's small-gamma approximation and can imply a negative distance from the "
        "mid at extreme inventory; the quotes are floored there and the frequency is reported.",
        "Simulated P&L under stated assumptions is not evidence that market making is profitable.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT RUN (the model reads no market data)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="microstructure",
    purpose=("Quote a bid and an ask around a random-walk mid under inventory risk, and measure whether the inventory "
             "control the closed form prescribes actually reduces inventory and P&L dispersion."),
    inputs=("mid_price (EGP/share, stated)", "sigma_bps_per_sqrt_min (stated)", "gamma, kappa (share/EGP, stated)",
            "A (fills/minute/side, stated)", "q_max, lot_shares (shares, stated)"),
    timing=("one horizon of horizon_minutes split into n_steps steps of dt; the quote at step k uses only the mid at "
            "step k and the inventory after step k-1 (no look-ahead), and fills are drawn inside the step"),
    produces=("inventory_paths", "pnl_distribution", "quotes"),
    comparable=("mean_pnl", "std_pnl", "mean_abs_inventory"),
    evidence="NUMERICALLY_VERIFIED",
)


# --------------------------------------------------------------------------------------------- closed forms
def reservation_price(mid: float | np.ndarray, q: float | np.ndarray, gamma: float, sigma: float,
                      remaining: float) -> float | np.ndarray:
    """``r = s - q gamma sigma^2 (T - t)``. With ``q > 0`` this is strictly below the mid."""
    return mid - q * gamma * sigma * sigma * remaining


def half_spread(remaining: float, gamma: float, kappa: float, sigma: float) -> float:
    """Half of the optimal total spread: ``(1/gamma) ln(1 + gamma/kappa) + (1/2) gamma sigma^2 (T-t)``.

    Measured from the RESERVATION price. At ``remaining = 0`` this is ``(1/gamma) ln(1 + gamma/kappa)``."""
    return (1.0 / gamma) * math.log1p(gamma / kappa) + 0.5 * gamma * sigma * sigma * remaining


def total_spread(remaining: float, gamma: float, kappa: float, sigma: float) -> float:
    """The paper's optimal total spread ``gamma sigma^2 (T-t) + (2/gamma) ln(1 + gamma/kappa)``; ``2/kappa`` as
    ``gamma -> 0`` and exactly ``(2/gamma) ln(1 + gamma/kappa)`` at ``remaining = 0``."""
    return gamma * sigma * sigma * remaining + (2.0 / gamma) * math.log1p(gamma / kappa)


def quote_distances_from_mid(q: float | np.ndarray, remaining: float, gamma: float, kappa: float, sigma: float
                             ) -> tuple[Any, Any]:
    """``(delta_a, delta_b)`` from the MID: the closed form above with the inventory term ``q gamma sigma^2 (T-t)``
    subtracted from the ask distance and added to the bid distance, so both quotes fall as ``q`` rises."""
    shift = np.asarray(q, dtype=float) * gamma * sigma * sigma * remaining
    base = (1.0 / gamma) * math.log1p(gamma / kappa) + 0.5 * gamma * sigma * sigma * remaining
    return base - shift, base + shift


def fill_intensity(delta: float | np.ndarray, A: float, kappa: float) -> Any:
    """Poisson fill intensity at distance ``delta`` from the mid: ``A exp(-kappa delta)`` (per minute, per side)."""
    return A * np.exp(-kappa * np.asarray(delta, dtype=float))


def fill_probability(delta: float | np.ndarray, A: float, kappa: float, dt: float) -> Any:
    """``1 - exp(-lambda(delta) dt)``: the chance the side fills at least once in a step of ``dt`` minutes."""
    return -np.expm1(-fill_intensity(delta, A, kappa) * dt)


# --------------------------------------------------------------------------------------------- simulation
def _simulate(mid: np.ndarray, ua: np.ndarray, ub: np.ndarray, dt: float, *, gamma: float, sigma: float, kappa: float,
              A: float, q_max: int, lot: int, terminal: str, skew: bool, record_path: int | None = None
              ) -> dict[str, Any]:
    """Quote step by step for one strategy. ``skew=True`` is the A-S quotes (inventory shifted); ``skew=False`` quotes
    symmetrically around the mid at the same half-spread. ``mid`` is (paths, steps+1), ``ua``/``ub`` are the shared
    uniform draws (paths, steps) that drive the fills for BOTH strategies."""
    n_paths, n_steps = ua.shape
    q = np.zeros(n_paths)
    cash = np.zeros(n_paths)
    fills = np.zeros(n_paths, dtype=np.int64)
    abs_inv = np.empty((n_paths, n_steps + 1))
    abs_inv[:, 0] = 0.0
    inv_path = np.empty((n_paths, n_steps + 1))
    inv_path[:, 0] = 0.0
    floored = 0
    rec: list[dict[str, Any]] = []
    for k in range(n_steps):
        remaining = (n_steps - k) * dt
        s = mid[:, k]
        base = (1.0 / gamma) * math.log1p(gamma / kappa) + 0.5 * gamma * sigma * sigma * remaining
        if skew:
            shift = q * gamma * sigma * sigma * remaining
            da, db = base - shift, base + shift
        else:
            da = db = np.full(n_paths, base)
        floored += int(np.sum(da < 0.0) + np.sum(db < 0.0))
        da = np.maximum(da, 0.0)
        db = np.maximum(db, 0.0)
        pa, pb = s + da, s - db
        can_ask = q - lot >= -q_max                    # selling reduces q; blocked only at the short limit
        can_bid = q + lot <= q_max                     # buying increases q; blocked at the long limit
        fa = can_ask & (ua[:, k] < fill_probability(da, A, kappa, dt))
        fb = can_bid & (ub[:, k] < fill_probability(db, A, kappa, dt))
        if record_path is not None:
            q_record_before = float(q[record_path])   # the inventory the quotes in this row were posted with
        q = q - lot * fa + lot * fb
        cash = cash + lot * pa * fa - lot * pb * fb
        fills += fa.astype(np.int64) + fb.astype(np.int64)
        abs_inv[:, k + 1] = np.abs(q)
        inv_path[:, k + 1] = q
        if record_path is not None:
            rec.append({"step": k, "minutes_elapsed": k * dt, "mid": float(s[record_path]),
                        "reservation": float(reservation_price(s[record_path], q_record_before, gamma, sigma,
                                                              remaining)),
                        "bid": float(pb[record_path]), "ask": float(pa[record_path]),
                        "spread": float(pa[record_path] - pb[record_path]),
                        "delta_ask_from_mid": float(da[record_path]), "delta_bid_from_mid": float(db[record_path]),
                        "inventory_after": float(q[record_path]), "filled_ask": bool(fa[record_path]),
                        "filled_bid": bool(fb[record_path])})
    mid_terminal = mid[:, -1]
    liq_cost = np.abs(q) * ((1.0 / gamma) * math.log1p(gamma / kappa) if terminal == "penalise_spread" else 0.0)
    pnl = cash + q * mid_terminal - liq_cost
    return {"pnl": pnl, "cash": cash, "q_terminal": q, "mid_terminal": mid_terminal, "liquidation_cost": liq_cost,
            "fills": fills, "abs_inv": abs_inv, "inv_path": inv_path, "time_avg_abs_inv": abs_inv.mean(axis=1),
            "floored_quotes": floored, "quotes": rec}


def _dist_stats(x: np.ndarray) -> dict[str, float]:
    return {"mean": float(np.mean(x)), "std": float(np.std(x, ddof=1)) if len(x) > 1 else 0.0,
            "p05": float(np.percentile(x, 5)), "p25": float(np.percentile(x, 25)),
            "p50": float(np.percentile(x, 50)), "p75": float(np.percentile(x, 75)),
            "p95": float(np.percentile(x, 95)), "min": float(np.min(x)), "max": float(np.max(x))}


@register(SPEC)
def run(panel: ResearchPanel | None, p: dict[str, Any], seed: int | None, cost: CostAssumptions | None) -> EngineResult:
    """Quote, fill and mark P&L for the A-S quotes and for a symmetric baseline on the same seeded paths."""
    if seed is None:
        raise MethodRefused("the market-making simulation needs a seed (reproducibility); pass one")
    gamma = float(p["gamma"])
    kappa = float(p["kappa"])
    A = float(p["A"])
    if gamma <= 0:
        raise MethodRefused("gamma must be positive (risk aversion, share/EGP): at gamma = 0 the reservation price is the "
                         "mid and there is no inventory control to measure")
    if kappa <= 0:
        raise MethodRefused("kappa must be positive (fill-intensity decay, share/EGP): at kappa = 0 the fill intensity "
                         "does not depend on the quote distance")
    if A <= 0:
        raise MethodRefused("A must be positive (fills per minute per side at a zero quote distance)")
    if not p["sigma_bps_per_sqrt_min"] > 0:
        raise MethodRefused("sigma_bps_per_sqrt_min must be positive: a zero-volatility mid makes inventory riskless")
    if not p["mid_price"] > 0:
        raise MethodRefused("mid_price must be positive (EGP per share)")
    if not p["horizon_minutes"] > 0:
        raise MethodRefused("horizon_minutes must be positive")
    n_steps = int(p["n_steps"])
    n_paths = int(p["n_paths"])
    if n_steps < 10:
        raise MethodRefused("n_steps must be at least 10: fewer steps cannot resolve the horizon")
    if n_paths < 50:
        raise MethodRefused("n_paths must be at least 50: fewer paths cannot estimate a P&L distribution")
    lot = int(p["lot_shares"])
    q_max = int(p["q_max"])
    if q_max < lot:
        raise MethodRefused(f"q_max ({q_max}) is below lot_shares ({lot}): no fill could ever fit inside the limit")

    T = float(p["horizon_minutes"])
    dt = T / n_steps
    s0 = float(p["mid_price"])
    sigma = s0 * float(p["sigma_bps_per_sqrt_min"]) / 1e4          # EGP/share per sqrt(minute)
    rng = np.random.default_rng(seed)
    mid = np.empty((n_paths, n_steps + 1))
    mid[:, 0] = s0
    steps = sigma * math.sqrt(dt) * rng.standard_normal((n_paths, n_steps))
    np.cumsum(steps, axis=1, out=mid[:, 1:])
    mid[:, 1:] += s0
    ua = rng.random((n_paths, n_steps))                            # shared by BOTH strategies: a paired design
    ub = rng.random((n_paths, n_steps))

    common = dict(gamma=gamma, sigma=sigma, kappa=kappa, A=A, q_max=q_max, lot=lot,
                  terminal=p["terminal_liquidation"])
    asr = _simulate(mid, ua, ub, dt, skew=True, record_path=0, **common)
    sym = _simulate(mid, ua, ub, dt, skew=False, record_path=0, **common)

    def row(name: str, r: dict[str, Any]) -> dict[str, Any]:
        sd = float(np.std(r["pnl"], ddof=1))
        return {"strategy": name, "mean_pnl": float(np.mean(r["pnl"])), "std_pnl": sd,
                "mean_abs_inventory": float(np.mean(r["time_avg_abs_inv"])),
                "max_abs_inventory": float(np.max(r["abs_inv"])),
                "mean_fills": float(np.mean(r["fills"])), "sharpe_per_path": float(np.mean(r["pnl"]) / sd)
                if sd > 0 else None, "mean_liquidation_cost": float(np.mean(r["liquidation_cost"]))}

    comparison = pd.DataFrame([row("avellaneda_stoikov", asr), row("symmetric_quoting", sym)])

    # reconciliation on every path: pnl == cash + q_terminal * mid_terminal - liquidation_cost - initial_cash
    recon_as = asr["cash"] + asr["q_terminal"] * asr["mid_terminal"] - asr["liquidation_cost"]
    recon_sym = sym["cash"] + sym["q_terminal"] * sym["mid_terminal"] - sym["liquidation_cost"]
    recon_err = max(float(np.max(np.abs(recon_as - asr["pnl"]))), float(np.max(np.abs(recon_sym - sym["pnl"]))))

    steps_idx = np.arange(n_steps + 1)
    inv_df = pd.DataFrame({"step": steps_idx, "minutes_elapsed": steps_idx * dt,
                           "mid_path_0": mid[0],
                           "as_mean_inventory": asr["inv_path"].mean(axis=0),
                           "as_std_inventory": asr["inv_path"].std(axis=0, ddof=1),
                           "as_mean_abs_inventory": asr["abs_inv"].mean(axis=0),
                           "sym_mean_inventory": sym["inv_path"].mean(axis=0),
                           "sym_std_inventory": sym["inv_path"].std(axis=0, ddof=1),
                           "sym_mean_abs_inventory": sym["abs_inv"].mean(axis=0)})
    for i in range(min(4, n_paths)):
        inv_df[f"as_path_{i}"] = asr["inv_path"][i]
        inv_df[f"sym_path_{i}"] = sym["inv_path"][i]

    quotes = pd.DataFrame(asr["quotes"])
    if len(quotes):
        quotes["half_spread"] = 0.5 * quotes["spread"]

    sp0 = total_spread(T, gamma, kappa, sigma)
    summary: dict[str, Any] = {
        "convention": CONVENTION, "fill_assumption": FILL_ASSUMPTION,
        "mean_pnl": float(np.mean(asr["pnl"])), "std_pnl": float(np.std(asr["pnl"], ddof=1)),
        "mean_abs_inventory": float(np.mean(asr["time_avg_abs_inv"])),
        "symmetric_mean_pnl": float(np.mean(sym["pnl"])), "symmetric_std_pnl": float(np.std(sym["pnl"], ddof=1)),
        "symmetric_mean_abs_inventory": float(np.mean(sym["time_avg_abs_inv"])),
        "spread_at_zero_inventory": sp0,
        "spread_at_zero_inventory_bps": sp0 / s0 * 1e4,
        "half_spread_at_zero_inventory": half_spread(T, gamma, kappa, sigma),
        "spread_at_horizon_end": total_spread(0.0, gamma, kappa, sigma),
        "spread_gamma_zero_limit": 2.0 / kappa,
        "mean_fills": float(np.mean(asr["fills"])), "symmetric_mean_fills": float(np.mean(sym["fills"])),
        "sharpe_per_path": comparison.loc[0, "sharpe_per_path"],
        "symmetric_sharpe_per_path": comparison.loc[1, "sharpe_per_path"],
        "inventory_reduction_vs_symmetric_pct": (1.0 - float(np.mean(asr["time_avg_abs_inv"]))
                                                 / float(np.mean(sym["time_avg_abs_inv"]))) * 100.0,
        "std_pnl_reduction_vs_symmetric_pct": (1.0 - float(np.std(asr["pnl"], ddof=1))
                                               / float(np.std(sym["pnl"], ddof=1))) * 100.0,
        "n_paths": n_paths, "n_steps": n_steps, "horizon_minutes": T, "dt_minutes": dt,
        "mid_price": s0, "sigma": sigma, "sigma_ann_equivalent": sigma * math.sqrt(252 * 270) / s0,
        "gamma": gamma, "kappa": kappa, "A": A, "q_max": q_max, "lot_shares": lot,
        "terminal_liquidation": p["terminal_liquidation"],
        "gamma_units": "share/EGP (1/(EGP per share)): q*gamma*sigma^2*(T-t) is a price in EGP/share",
        "kappa_units": "share/EGP: kappa*delta is dimensionless",
        "sigma_units": "EGP/share per sqrt(minute); derived as mid_price * sigma_bps_per_sqrt_min / 1e4",
        "A_units": "fills per minute per side at a zero quote distance",
        "horizon_units": "minutes; dt = horizon_minutes / n_steps",
        "inventory_units": "shares; q_max and lot_shares are shares",
        "reconciliation_max_abs_error": recon_err,
        "floored_quote_count_avellaneda_stoikov": asr["floored_quotes"],
        "floored_quote_count_symmetric": sym["floored_quotes"],
        "paired_design": "both strategies use the SAME mid paths and the SAME uniform fill draws (common random numbers)",
        "status": "SYNTHETIC (no market data read; Poisson fill assumption; not tradeable)",
    }
    artifacts: dict[str, Any] = {
        "inventory_paths": inv_df.set_index("step"),
        "pnl_distribution": {"avellaneda_stoikov": {**_dist_stats(asr["pnl"]),
                                                    "mean_abs_inventory": float(np.mean(asr["time_avg_abs_inv"])),
                                                    "mean_fills": float(np.mean(asr["fills"])), "n_paths": n_paths},
                             "symmetric_quoting": {**_dist_stats(sym["pnl"]),
                                                   "mean_abs_inventory": float(np.mean(sym["time_avg_abs_inv"])),
                                                   "mean_fills": float(np.mean(sym["fills"])), "n_paths": n_paths},
                             "units": "P&L in EGP per path over the horizon; not annualised"},
        "quotes": quotes,
        "comparison": comparison,
    }
    return EngineResult(summary, artifacts)


__all__ = ["SPEC", "run", "CONVENTION", "FILL_ASSUMPTION", "reservation_price", "half_spread", "total_spread",
           "quote_distances_from_mid", "fill_intensity", "fill_probability"]
