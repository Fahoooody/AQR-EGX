"""Options and Greeks engine on QuantLib (DR-011, roadmap phase 5).

Black-Scholes-Merton vanilla options on user-stated HYPOTHETICAL inputs (spot, strike, flat volatility, flat
continuously-compounded rate and dividend yield, a calendar-day maturity). There is no panel and no market data: the
workbench labels the origin HYPOTHETICAL_INPUTS, and nothing here implies listed EGX options, option chains or executable
prices, or any calibration to market data (none is admitted).

* European: ``AnalyticEuropeanEngine``; the Greeks are QuantLib's analytic ones, rescaled to the units below.
* American: ``BinomialVanillaEngine("crr")`` or ``FdBlackScholesVanillaEngine``. These engines do not provide every
  Greek, so delta, gamma, vega, rho and theta are central finite differences of the same engine (bump sizes in the
  ``units`` artifact).
* Implied volatility inverts the chosen engine (European: ``VanillaOption.impliedVolatility``; American: Brent's method
  on the chosen engine) and refuses a price outside the no-arbitrage bounds.
* Units: price per option (before quantity and multiplier); delta per 1.00 of spot; gamma per 1.00 of spot; vega per 1
  volatility point (0.01); theta per calendar day; rho per 1% (0.01) of the rate. ``position_*`` columns multiply by
  quantity x multiplier.

Every public function sets ``Settings.evaluationDate`` from the market's valuation date for its own duration only and
restores the previous value in a ``finally`` (under a lock: QuantLib's setting is process-global), so runs are
reproducible and leak no state.
"""
from __future__ import annotations

import math
import threading
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Iterator

import numpy as np
import pandas as pd
import QuantLib as ql
from scipy.optimize import brentq

from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "options-workbench/1"
MIN_VOL, MAX_VOL = 1e-4, 5.0
VOL_POINT, RATE_PCT = 0.01, 0.01                 # vega per 0.01 of vol, rho per 0.01 of rate
# American central-difference bumps. Gamma uses a wider spot bump because lattice prices are not smooth in spot (a 1%
# bump gave gamma errors of 8-40% on a binomial tree; 5% is within about 1%).
BUMPS = {"spot_delta": 0.01, "spot_gamma": 0.05, "vol": 0.01, "rate": 1e-4, "time_days": 1}
MAX_EXTRA_LEGS = 9
MAX_AMERICAN_WORK = 4e9                          # (pricings x steps^2 x engine weight); ~15 s at the bound
FD_WEIGHT = 10                                   # an FD pricing costs about ten binomial pricings of the same steps
DAY_COUNTS = ("act365", "act360", "30_360")
_LOCK = threading.RLock()

SPEC = EngineSpec(
    name="options", version=VERSION, title="Options and Greeks (QuantLib)",
    summary=("Black-Scholes-Merton vanilla European/American options on hypothetical inputs: price, Greeks with explicit "
             "units, implied volatility, payoff and sensitivity grids and a small multi-leg portfolio."),
    panel_kinds=("none",), uses_costs=False,
    params=(
        ParamSpec("option_type", "choice", "call", "option type", choices=("call", "put")),
        ParamSpec("exercise", "choice", "european", "exercise style", choices=("european", "american")),
        ParamSpec("spot", "float", 100.0, "underlying price (hypothetical)", 1e-6, 1e9),
        ParamSpec("strike", "float", 100.0, "strike", 1e-6, 1e9),
        ParamSpec("vol", "float", 0.2, "flat annual volatility, decimal (0.2 = 20%)", MIN_VOL, MAX_VOL),
        ParamSpec("rate", "float", 0.05, "flat continuously-compounded annual rate, decimal", -0.5, 1.0),
        ParamSpec("dividend_yield", "float", 0.0, "continuous dividend yield, decimal", 0.0, 1.0),
        ParamSpec("valuation_date", "str", "2026-10-15", "valuation date (ISO, calendar)"),
        ParamSpec("maturity_days", "int", 180, "calendar days to expiry (ignored when expiry_date is given)", 1, 3650),
        ParamSpec("expiry_date", "str", "", "expiry date (ISO); empty = valuation_date + maturity_days"),
        ParamSpec("day_count", "choice", "act365", "day count for the year fraction", choices=DAY_COUNTS),
        ParamSpec("quantity", "int", 1, "contracts (negative = HYPOTHETICAL short; no borrow, margin or assignment)",
                  -1_000_000, 1_000_000),
        ParamSpec("multiplier", "float", 1.0, "underlying units per contract", 1e-6, 1e6),
        ParamSpec("american_method", "choice", "binomial_crr", "American pricing engine", choices=("binomial_crr", "fd")),
        ParamSpec("steps", "int", 400, "American engine steps (binomial steps, or FD time and space nodes)", 50, 5000),
        ParamSpec("market_price", "float", 0.0, "optional hypothetical option price for implied volatility (0 = none)",
                  0.0, 1e9),
        ParamSpec("extra_legs", "list_str", [], f"extra legs 'type:strike:quantity' (same underlying and maturity; at "
                                                f"most {MAX_EXTRA_LEGS})"),
        ParamSpec("grid_points", "int", 41, "points on the payoff and sensitivity grids", 11, 201),
    ),
    limitations=(
        "Inputs are HYPOTHETICAL user-stated parameters, not quotes: no market data is used, and there is no calibration "
        "to market data (none is admitted).",
        "No listed EGX options or option chains and no executable prices are implied. Values are model values under "
        "Black-Scholes-Merton: flat volatility, flat continuously-compounded rate, continuous dividend yield; no smile "
        "or skew, discrete dividends, jumps, stochastic volatility, transaction costs, borrow, margin or assignment.",
        "Conventions: NullCalendar (calendar days; EGX holidays are not used), day count as chosen, valuation date as "
        "stated. Quantity and multiplier are hypothetical; a negative quantity is a hypothetical short.",
        "American Greeks are finite differences of the chosen engine (bump sizes in the units artifact) and carry its "
        "discretization noise; European Greeks are analytic.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT APPLICABLE (no admitted quotes)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="pricing",
    purpose=('What do the stated option parameters imply for price and Greeks under the stated model?'),
    comparable=())


# ------------------------------------------------------------------------------------------------ market and helpers
@dataclass(frozen=True)
class Market:
    spot: float
    vol: float
    rate: float
    dividend_yield: float
    valuation: date
    expiry: date
    day_count: str = "act365"

    def __post_init__(self) -> None:
        if not (math.isfinite(self.spot) and self.spot > 0):
            raise ValueError("spot must be positive")
        if not (math.isfinite(self.vol) and self.vol > 0):
            raise ValueError("vol must be positive")
        if self.day_count not in DAY_COUNTS:
            raise ValueError(f"day_count must be one of {list(DAY_COUNTS)}")


def _qdate(d: date) -> ql.Date:
    return ql.Date(d.day, d.month, d.year)


def _dc(name: str) -> ql.DayCounter:
    return {"act365": ql.Actual365Fixed, "act360": ql.Actual360,
            "30_360": lambda: ql.Thirty360(ql.Thirty360.USA)}[name]()


def year_fraction(m: Market) -> float:
    return _dc(m.day_count).yearFraction(_qdate(m.valuation), _qdate(m.expiry))


@contextmanager
def evaluation_date(d: date) -> Iterator[None]:
    """Set QuantLib's global evaluation date for the block and restore the previous value afterwards."""
    with _LOCK:
        settings = ql.Settings.instance()
        previous = settings.evaluationDate
        settings.evaluationDate = _qdate(d)
        try:
            yield
        finally:
            settings.evaluationDate = previous


def _check(m: Market, kind: str, strike: float, exercise: str, method: str, steps: int) -> None:
    if kind not in ("call", "put"):
        raise ValueError("option type must be call or put")
    if exercise not in ("european", "american"):
        raise ValueError("exercise must be european or american")
    if method not in ("binomial_crr", "fd"):
        raise ValueError("american_method must be binomial_crr or fd")
    if not (math.isfinite(strike) and strike > 0):
        raise ValueError("strike must be positive")
    if m.expiry <= m.valuation:
        raise ValueError("expiry must be after the valuation date")
    if not 2 <= steps <= 100_000:
        raise ValueError("steps out of range")


def _intrinsic(kind: str, spot: float, strike: float) -> float:
    return max(spot - strike, 0.0) if kind == "call" else max(strike - spot, 0.0)


class _Model:
    """One option with its market quotes. Quotes can be overridden for a single valuation (bumps, grids). Must be created
    and used inside ``evaluation_date(m.valuation)`` because QuantLib values lazily."""

    def __init__(self, m: Market, kind: str, strike: float, exercise: str, method: str, steps: int):
        self.m, self.kind, self.strike, self.exercise = m, kind, strike, exercise
        self.expired = m.expiry <= m.valuation
        if self.expired:
            return
        v, e, dc = _qdate(m.valuation), _qdate(m.expiry), _dc(m.day_count)
        self.quotes = {"spot": ql.SimpleQuote(m.spot), "vol": ql.SimpleQuote(m.vol), "rate": ql.SimpleQuote(m.rate),
                       "q": ql.SimpleQuote(m.dividend_yield)}
        self.process = ql.BlackScholesMertonProcess(
            ql.QuoteHandle(self.quotes["spot"]),
            ql.YieldTermStructureHandle(ql.FlatForward(v, ql.QuoteHandle(self.quotes["q"]), dc, ql.Continuous)),
            ql.YieldTermStructureHandle(ql.FlatForward(v, ql.QuoteHandle(self.quotes["rate"]), dc, ql.Continuous)),
            ql.BlackVolTermStructureHandle(ql.BlackConstantVol(v, ql.NullCalendar(), ql.QuoteHandle(self.quotes["vol"]),
                                                               dc)))
        payoff = ql.PlainVanillaPayoff(ql.Option.Call if kind == "call" else ql.Option.Put, strike)
        if exercise == "european":
            self.option = ql.VanillaOption(payoff, ql.EuropeanExercise(e))
            self.option.setPricingEngine(ql.AnalyticEuropeanEngine(self.process))
        else:
            self.option = ql.VanillaOption(payoff, ql.AmericanExercise(v, e))
            self.option.setPricingEngine(ql.BinomialVanillaEngine(self.process, "crr", steps) if method == "binomial_crr"
                                         else ql.FdBlackScholesVanillaEngine(self.process, steps, steps))

    def value(self, **override: float) -> float:
        """NPV with the named quotes (spot, vol, rate, q) temporarily replaced."""
        if self.expired:
            return _intrinsic(self.kind, override.get("spot", self.m.spot), self.strike)
        old = {k: self.quotes[k].value() for k in override}
        for k, x in override.items():
            self.quotes[k].setValue(x)
        try:
            return self.option.NPV()
        finally:
            for k, x in old.items():
                self.quotes[k].setValue(x)

    def analytic_delta_gamma(self, spot: float) -> tuple[float, float]:
        old = self.quotes["spot"].value()
        self.quotes["spot"].setValue(spot)
        try:
            return self.option.delta(), self.option.gamma()
        finally:
            self.quotes["spot"].setValue(old)


# ------------------------------------------------------------------------------------------------------- pricing
def price(m: Market, kind: str, strike: float, *, exercise: str = "european", method: str = "binomial_crr",
          steps: int = 400) -> float:
    _check(m, kind, strike, exercise, method, steps)
    with evaluation_date(m.valuation):
        return _Model(m, kind, strike, exercise, method, steps).value()


def greeks(m: Market, kind: str, strike: float, *, exercise: str = "european", method: str = "binomial_crr",
           steps: int = 400) -> dict[str, float]:
    """price, delta, gamma, vega (per vol point), theta (per calendar day), rho (per 1% rate) for one option."""
    _check(m, kind, strike, exercise, method, steps)
    with evaluation_date(m.valuation):
        mod = _Model(m, kind, strike, exercise, method, steps)
        if exercise == "european":
            o = mod.option
            return {"price": o.NPV(), "delta": o.delta(), "gamma": o.gamma(), "vega": o.vega() * VOL_POINT,
                    "theta": o.theta() / 365.0, "rho": o.rho() * RATE_PCT}
        p0 = mod.value()
        h, hg = BUMPS["spot_delta"] * m.spot, BUMPS["spot_gamma"] * m.spot
        up, dn = mod.value(spot=m.spot + h), mod.value(spot=m.spot - h)
        gup, gdn = mod.value(spot=m.spot + hg), mod.value(spot=m.spot - hg)
        hv = min(BUMPS["vol"], m.vol / 2)
        vega = (mod.value(vol=m.vol + hv) - mod.value(vol=m.vol - hv)) / (2 * hv) * VOL_POINT
        hr = BUMPS["rate"]
        rho = (mod.value(rate=m.rate + hr) - mod.value(rate=m.rate - hr)) / (2 * hr) * RATE_PCT
        day = timedelta(days=5)
        vals = []
        for shift in (day, -day):                 # same expiry, valuation 5 calendar days later / earlier
            ms = replace(m, valuation=m.valuation + shift)
            with evaluation_date(ms.valuation):
                vals.append(_Model(ms, kind, strike, exercise, method, steps).value())
        dt = _dc(m.day_count).yearFraction(_qdate(m.valuation - day), _qdate(m.valuation + day))
        return {"price": p0, "delta": (up - dn) / (2 * h), "gamma": (gup - 2 * p0 + gdn) / (hg * hg), "vega": vega,
                "theta": (vals[0] - vals[1]) / dt / 365.0, "rho": rho}


def no_arbitrage_bounds(m: Market, kind: str, strike: float, *, exercise: str = "european") -> tuple[float, float]:
    """(lower, upper) model-free bounds on the option price: the forward-discounted intrinsic value (the intrinsic value
    for an American option) and the discounted underlying (call) or strike (put)."""
    t = year_fraction(m)
    s, k = m.spot * math.exp(-m.dividend_yield * t), strike * math.exp(-m.rate * t)
    lo = max(s - k, 0.0) if kind == "call" else max(k - s, 0.0)
    hi = s if kind == "call" else k
    if exercise == "american":
        lo = max(lo, _intrinsic(kind, m.spot, strike))
        hi = m.spot if kind == "call" else strike
    return lo, hi


def implied_vol(m: Market, kind: str, strike: float, market_price: float, *, exercise: str = "european",
                method: str = "binomial_crr", steps: int = 400) -> float:
    """Volatility at which the chosen engine reproduces ``market_price``; ValueError when none exists."""
    _check(m, kind, strike, exercise, method, steps)
    lo, hi = no_arbitrage_bounds(m, kind, strike, exercise=exercise)
    if not (math.isfinite(market_price) and lo < market_price < hi):
        raise ValueError(f"market_price {market_price:g} is outside the no-arbitrage bounds ({lo:.6g}, {hi:.6g}) for this "
                         f"{exercise} {kind}: no volatility reproduces it, so implied volatility is refused")
    unreachable = (f"market_price {market_price:g} needs a volatility outside [{MIN_VOL:g}, {MAX_VOL:g}]; implied "
                   "volatility is refused")
    with evaluation_date(m.valuation):
        mod = _Model(m, kind, strike, exercise, method, steps)
        if exercise == "european":
            try:
                return float(mod.option.impliedVolatility(market_price, mod.process, 1e-8, 1000, MIN_VOL, MAX_VOL))
            except RuntimeError as e:
                raise ValueError(unreachable) from e
        f = lambda v: mod.value(vol=v) - market_price          # noqa: E731
        lo_v, f_lo = None, None
        for v0 in (MIN_VOL, 1e-3, 5e-3, 1e-2, 2e-2, 5e-2, 0.1):     # a CRR tree cannot price very low vols when r != q
            try:
                f_lo = f(v0)
            except RuntimeError:
                continue
            lo_v = v0
            break
        if lo_v is None or f_lo > 0 or f(MAX_VOL) < 0:
            raise ValueError(unreachable + ("" if lo_v in (None, MIN_VOL) else
                                            f" (the {method} engine prices volatilities from {lo_v:g} only)"))
        return float(brentq(f, lo_v, MAX_VOL, xtol=1e-10, rtol=1e-12, maxiter=200))


# ------------------------------------------------------------------------------------------------------- the engine
def _parse_date(text: str, name: str) -> date:
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD), got {text!r}") from None


def _parse_leg(text: str) -> tuple[str, float, int]:
    parts = text.split(":")
    try:
        if len(parts) != 3 or parts[0] not in ("call", "put"):
            raise ValueError
        strike, qty = float(parts[1]), float(parts[2])
        if not (math.isfinite(strike) and strike > 0 and math.isfinite(qty) and qty != 0 and qty == int(qty)):
            raise ValueError
    except (ValueError, OverflowError):
        raise ValueError(f"extra_legs entry {text!r} must be 'call|put:strike:quantity' with a positive strike and a "
                         "non-zero integer quantity") from None
    return parts[0], strike, int(qty)


def _units(american: bool, method: str, steps: int) -> dict[str, Any]:
    return {
        "price": "currency of the underlying per option (one unit of underlying), before quantity and multiplier",
        "delta": "change in price per 1.00 change in spot",
        "gamma": "change in delta per 1.00 change in spot",
        "vega": "change in price per 1 volatility point (vol +0.01 absolute, e.g. 20% -> 21%)",
        "theta": ("change in price per 1/365 year of model time under the chosen day count (negative = decay); equals "
                  "per calendar day under Act/365; not per year"),
        "rho": "change in price per +1% (0.01) in the continuously-compounded rate",
        "implied_vol": "annualised volatility as a decimal (0.20 = 20%)",
        "position_*": "per-option value or Greek x quantity x multiplier; the portfolio row sums the legs",
        "rates_and_yields": "decimals, continuously compounded (0.05 = 5% per year)",
        "time": "year fraction from the valuation date to expiry by the chosen day count",
        "calendar": "NullCalendar: calendar days, no business-day adjustment; EGX holidays are not used",
        "payoff_grid": "spot axis from 0.5x to 1.5x the stated spot; payoff at expiry and value today are position values",
        "sensitivity_grid": ("per row: portfolio_delta and portfolio_gamma at 'spot', and portfolio_value_vs_vol at 'vol' "
                             "(0.25x to 2x the stated vol); position values"),
        "finite_difference_bumps": (
            {"spot": (f"delta: +/- {BUMPS['spot_delta']:.0%} of spot; gamma: +/- {BUMPS['spot_gamma']:.0%} of spot (second "
                      "difference); grid delta and gamma are gradients of the value grid"),
             "vol": f"+/- {BUMPS['vol']:g} absolute (or half the vol if smaller), reported per 0.01",
             "rate": f"+/- {BUMPS['rate']:g} absolute (1 bp), reported per 0.01",
             "time": ("valuation date +/- 5 calendar days with the same expiry, theta = (later - earlier) / model year "
                      "fraction between them / 365"),
             "engine": f"{'binomial CRR' if method == 'binomial_crr' else 'FD Black-Scholes'}, {steps} steps"}
            if american else "none: European Greeks are analytic (QuantLib AnalyticEuropeanEngine)"),
    }


@register(SPEC)
def run(panel: None, p: dict[str, Any], seed: int | None, cost: None) -> EngineResult:
    val = _parse_date(p["valuation_date"], "valuation_date")
    if p["expiry_date"]:
        exp = _parse_date(p["expiry_date"], "expiry_date")
        if exp <= val:
            raise ValueError("expiry_date must be after valuation_date")
    else:
        exp = val + timedelta(days=p["maturity_days"])
    if (exp - val).days > 3650:
        raise ValueError("expiry_date must be within 3650 days of valuation_date")
    if p["quantity"] == 0:
        raise ValueError("quantity must be a non-zero integer")
    if len(p["extra_legs"]) > MAX_EXTRA_LEGS:
        raise ValueError(f"extra_legs allows at most {MAX_EXTRA_LEGS} extra legs")
    m = Market(spot=p["spot"], vol=p["vol"], rate=p["rate"], dividend_yield=p["dividend_yield"], valuation=val,
               expiry=exp, day_count=p["day_count"])
    ex, method, steps, n = p["exercise"], p["american_method"], p["steps"], p["grid_points"]
    american = ex == "american"
    legs = [(p["option_type"], p["strike"], p["quantity"])] + [_parse_leg(s) for s in p["extra_legs"]]
    if american:
        pricings = len(legs) * (11 + 2 * n) + (80 if p["market_price"] > 0 else 0)
        work = pricings * steps * steps * (FD_WEIGHT if method == "fd" else 1)
        if work > MAX_AMERICAN_WORK:
            raise ValueError(f"about {pricings} American pricings at {steps} steps ({method}) exceed the work bound; "
                             "reduce steps, grid_points or the number of legs")
    mult = p["multiplier"]
    spots = np.linspace(0.5 * m.spot, 1.5 * m.spot, n)
    vols = np.linspace(0.25 * m.vol, 2.0 * m.vol, n)

    iv = None
    if p["market_price"] > 0:
        iv = implied_vol(m, legs[0][0], legs[0][1], p["market_price"], exercise=ex, method=method, steps=steps)

    rows: list[dict[str, Any]] = []
    payoff: dict[str, np.ndarray] = {}
    port_exp, port_val = np.zeros(n), np.zeros(n)
    port_delta, port_gamma, port_vol = np.zeros(n), np.zeros(n), np.zeros(n)
    with evaluation_date(val):
        for i, (kind, strike, qty) in enumerate(legs, start=1):
            g = greeks(m, kind, strike, exercise=ex, method=method, steps=steps)
            k = qty * mult
            rows.append({"leg": f"leg{i}", "type": kind, "strike": strike, "quantity": qty, **g,
                         **{f"position_{x}": k * g[x if x != "value" else "price"]
                            for x in ("value", "delta", "gamma", "vega", "theta", "rho")}})
            mod = _Model(m, kind, strike, ex, method, steps)
            at_exp = k * np.array([_intrinsic(kind, s, strike) for s in spots])
            today = k * np.array([mod.value(spot=float(s)) for s in spots])
            if american:
                delta = np.gradient(today, spots)
                gamma = np.gradient(delta, spots)
            else:
                dg = np.array([mod.analytic_delta_gamma(float(s)) for s in spots])
                delta, gamma = k * dg[:, 0], k * dg[:, 1]
            payoff[f"leg{i}_payoff_at_expiry"], payoff[f"leg{i}_value_today"] = at_exp, today
            port_exp += at_exp
            port_val += today
            port_delta += delta
            port_gamma += gamma
            port_vol += k * np.array([mod.value(vol=float(v)) for v in vols])
    payoff["portfolio_payoff_at_expiry"], payoff["portfolio_value_today"] = port_exp, port_val
    total = {"leg": "portfolio", **{c: None for c in ("type", "strike", "quantity", "price", "delta", "gamma", "vega",
                                                       "theta", "rho")}}
    total.update({c: float(sum(r[c] for r in rows)) for c in rows[0] if c.startswith("position_")})
    table = pd.DataFrame(rows + [total])
    first, port = rows[0], table.iloc[-1]
    intrinsic = _intrinsic(legs[0][0], m.spot, legs[0][1])
    summary: dict[str, Any] = {
        "option_type": legs[0][0], "exercise": ex, "pricing_engine": ("AnalyticEuropeanEngine" if not american else
                                                                       ("BinomialVanillaEngine crr" if method == "binomial_crr"
                                                                        else "FdBlackScholesVanillaEngine")),
        "steps": steps if american else None, "spot": m.spot, "strike": legs[0][1], "vol": m.vol, "rate": m.rate,
        "dividend_yield": m.dividend_yield, "valuation_date": val.isoformat(), "expiry_date": exp.isoformat(),
        "maturity_days": (exp - val).days, "year_fraction": year_fraction(m), "day_count": m.day_count,
        "calendar": "NullCalendar (EGX holidays not used)",
        "price": first["price"], "delta": first["delta"], "gamma": first["gamma"], "vega": first["vega"],
        "theta": first["theta"], "rho": first["rho"], "intrinsic": intrinsic, "time_value": first["price"] - intrinsic,
        "market_price": p["market_price"] if p["market_price"] > 0 else None, "implied_vol": iv,
        "greeks_method": ("analytic (QuantLib AnalyticEuropeanEngine)" if not american else
                          "finite difference on the chosen American engine (central bumps; see units)"),
        "quantity": legs[0][2], "multiplier": mult, "n_legs": len(legs),
        "portfolio_value": float(port["position_value"]), "portfolio_delta": float(port["position_delta"]),
        "portfolio_gamma": float(port["position_gamma"]), "portfolio_vega": float(port["position_vega"]),
        "portfolio_theta": float(port["position_theta"]), "portfolio_rho": float(port["position_rho"]),
        "units_note": ("price per option; delta/gamma per 1.00 of spot; vega per vol point (0.01); theta per calendar day; "
                       "rho per 1% rate; portfolio_* are position values (quantity x multiplier); see the units artifact"),
        "origin_note": "hypothetical inputs, not quotes; no listed EGX options or executable prices implied",
    }
    grids = pd.DataFrame(payoff, index=pd.Index(spots, name="spot"))
    sens = pd.DataFrame({"spot": spots, "portfolio_delta": port_delta, "portfolio_gamma": port_gamma, "vol": vols,
                         "portfolio_value_vs_vol": port_vol}, index=pd.Index(np.arange(n), name="point"))
    return EngineResult(summary, {"payoff_grid": grids, "sensitivity_grid": sens, "greeks_by_leg": table,
                                  "units": _units(american, method, steps)})


__all__ = ["SPEC", "run", "Market", "price", "greeks", "implied_vol", "no_arbitrage_bounds", "year_fraction",
           "evaluation_date"]
