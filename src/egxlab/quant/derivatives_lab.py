"""Derivatives lab (DR-011): theoretical derivative tools on STATED, HYPOTHETICAL inputs.

Seven instruments, one engine (no panel; the workbench labels the origin HYPOTHETICAL_INPUTS):

* ``svi_smile``: raw SVI total-variance smile ``w(k) = a + b(rho(k-m) + sqrt((k-m)^2 + sigma^2))`` over log-moneyness
  ``k = ln(K/F)``, with static-arbitrage checks (Gatheral's butterfly density ``g(k) >= 0``, positive variance, and the
  wing-slope bounds). The parameters are given, never fitted.
* ``barrier``: continuously monitored up/down in/out European barrier options (``AnalyticBarrierEngine``).
* ``asian``: discrete arithmetic-average Asian (seeded ``MCDiscreteArithmeticAPEngine``, plain and geometric control
  variate, both with standard errors) and the closed-form geometric Asian.
* ``digital``: cash-or-nothing European options (``AnalyticEuropeanEngine`` on ``CashOrNothingPayoff``).
* ``interest_rate_swap``: spot-starting fixed-vs-floating swap on one flat or stated zero curve (conventions of
  ``fixed_income.curve_table``): NPV, fair rate, DV01, leg cash flows.
* ``credit_default``: flat hazard-rate credit curve, risky zero-coupon bond prices, and a CDS par spread
  (``MidPointCdsEngine``).
* ``fx_forward_exposure``: seeded Monte Carlo GBM of an FX rate for a forward contract: expected exposure, expected
  positive exposure and potential future exposure over time.

Nothing is calibrated to market data (none is admitted) and no listed instrument or executable price is implied. Every
QuantLib valuation runs inside ``options.evaluation_date`` so the global evaluation date is set for the call and restored.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
import QuantLib as ql
from scipy.stats import norm

from egxlab.quant import options as O
from egxlab.quant.options import DAY_COUNTS, Market, evaluation_date
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "derivatives-lab/1"
INSTRUMENTS = ("svi_smile", "barrier", "asian", "digital", "interest_rate_swap", "credit_default", "fx_forward_exposure")
BARRIER_TYPES = ("up_in", "up_out", "down_in", "down_out")
FREQUENCIES = (1, 2, 4, 12)
MAX_PATH_CELLS = 20_000_000
ONE_BP = 1e-4
CALENDAR_NOTE = "NullCalendar (calendar days, no holiday adjustment; EGX holidays are not used)"
ORIGIN_NOTE = "hypothetical inputs, not quotes; no listed instrument or executable price implied; no calibration"

SPEC = EngineSpec(
    name="derivatives_lab", version=VERSION, title="Derivatives lab (QuantLib)",
    summary=("SVI smile and its arbitrage checks, barrier, Asian and digital options, an interest-rate swap, a flat-hazard "
             "credit curve with a CDS, and an FX forward exposure profile, all on stated hypothetical inputs."),
    panel_kinds=("none",), uses_costs=False,
    params=(
        ParamSpec("instrument", "choice", "barrier", "instrument", choices=INSTRUMENTS),
        ParamSpec("valuation_date", "str", "2026-10-15", "valuation date (ISO, calendar)"),
        ParamSpec("option_type", "choice", "call", "barrier / asian / digital: call or put", choices=("call", "put")),
        ParamSpec("spot", "float", 100.0, "barrier / asian / digital: underlying price", 1e-6, 1e9),
        ParamSpec("strike", "float", 100.0, "barrier / asian / digital: strike", 1e-6, 1e9),
        ParamSpec("vol", "float", 0.2, "flat annual volatility, decimal (barrier, asian, digital, FX exposure)", 1e-4, 5.0),
        ParamSpec("rate", "float", 0.05, "flat continuously-compounded rate, decimal (barrier, asian, digital, credit)",
                  -0.5, 1.0),
        ParamSpec("dividend_yield", "float", 0.0, "continuous dividend yield, decimal", 0.0, 1.0),
        ParamSpec("maturity_days", "int", 180, "calendar days to expiry / final fixing / FX maturity", 1, 3650),
        ParamSpec("day_count", "choice", "act365", "day count for the year fraction (barrier, asian, digital)",
                  choices=DAY_COUNTS),
        ParamSpec("grid_points", "int", 41, "points on the smile, sweep and profile tables", 11, 201),
        ParamSpec("svi_a", "float", 0.04, "SVI a (total variance level)", -1.0, 10.0),
        ParamSpec("svi_b", "float", 0.4, "SVI b (wing slope, >= 0)", 0.0, 10.0),
        ParamSpec("svi_rho", "float", -0.4, "SVI rho (skew, within (-1, 1))", -0.999, 0.999),
        ParamSpec("svi_m", "float", 0.0, "SVI m (horizontal shift of log-moneyness)", -2.0, 2.0),
        ParamSpec("svi_sigma", "float", 0.1, "SVI sigma (smoothness, > 0)", 1e-4, 5.0),
        ParamSpec("forward", "float", 100.0, "SVI: forward price of the underlying", 1e-6, 1e9),
        ParamSpec("expiry_years", "float", 1.0, "SVI: expiry in years", 0.01, 30.0),
        ParamSpec("k_range", "float", 0.6, "SVI: log-moneyness grid runs from -k_range to +k_range", 0.1, 3.0),
        ParamSpec("barrier_type", "choice", "up_out", "barrier: type", choices=BARRIER_TYPES),
        ParamSpec("barrier", "float", 120.0, "barrier level (above spot for up, below spot for down)", 1e-6, 1e9),
        ParamSpec("rebate", "float", 0.0, "barrier: rebate (knock-out: paid at the hit; knock-in: paid at expiry if never "
                                          "knocked in)", 0.0, 1e9),
        ParamSpec("n_fixings", "int", 6, "asian: equally spaced fixings, the last at maturity (at most maturity_days)",
                  1, 250),
        ParamSpec("samples", "int", 20_000, "asian: Monte Carlo samples (the experiment seed is required)", 1000, 200_000),
        ParamSpec("cash", "float", 10.0, "digital: cash paid if in the money at expiry", 1e-6, 1e12),
        ParamSpec("notional", "float", 1_000_000.0, "swap / CDS notional", 1.0, 1e12),
        ParamSpec("swap_type", "choice", "payer", "swap: payer pays fixed, receiver receives fixed",
                  choices=("payer", "receiver")),
        ParamSpec("fixed_rate", "float", 0.05, "swap: fixed rate, decimal", -0.5, 1.0),
        ParamSpec("swap_tenor_years", "int", 5, "swap: tenor in years (spot-starting at valuation_date)", 1, 50),
        ParamSpec("fixed_frequency", "choice", 1, "swap: fixed payments per year", choices=FREQUENCIES),
        ParamSpec("float_frequency", "choice", 2, "swap: floating payments per year", choices=FREQUENCIES),
        ParamSpec("fixed_day_count", "choice", "act365", "swap: fixed leg day count", choices=DAY_COUNTS),
        ParamSpec("float_day_count", "choice", "act365", "swap: floating leg day count", choices=DAY_COUNTS),
        ParamSpec("curve_shape", "choice", "flat", "swap: one flat zero rate or a stated zero curve",
                  choices=("flat", "stated")),
        ParamSpec("flat_rate", "float", 0.05, "swap: flat continuously-compounded zero rate (curve_shape flat)", -0.5, 5.0),
        ParamSpec("curve_tenors", "list_float", [0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0],
                  "swap: node tenors in years (curve_shape stated; strictly increasing; round(years x 365) days)", 0.01, 100.0),
        ParamSpec("curve_zero_rates", "list_float", [0.05, 0.052, 0.055, 0.057, 0.058, 0.06, 0.061],
                  "swap: continuously-compounded zero rates at the nodes (curve_shape stated)", -0.5, 5.0),
        ParamSpec("hazard_rate", "float", 0.03, "credit: flat annual hazard rate, decimal", 1e-6, 5.0),
        ParamSpec("recovery_rate", "float", 0.4, "credit: recovery rate of face", 0.0, 0.99),
        ParamSpec("horizon_years", "int", 5, "credit: horizon and CDS tenor in years", 1, 30),
        ParamSpec("cds_frequency", "choice", 4, "credit: CDS premium payments per year", choices=FREQUENCIES),
        ParamSpec("cds_contract_spread", "float", 0.01, "credit: running spread of the CDS valued, decimal", 0.0, 5.0),
        ParamSpec("fx_spot", "float", 50.0, "FX exposure: spot, QUOTE currency per 1 BASE currency", 1e-6, 1e9),
        ParamSpec("fx_strike", "float", 0.0, "FX exposure: forward strike, same units (0 = at-the-money forward)", 0.0, 1e9),
        ParamSpec("base_currency", "str", "USD", "FX base currency code (the 1 unit)"),
        ParamSpec("quote_currency", "str", "EGP", "FX quote currency code (the price currency)"),
        ParamSpec("base_rate", "float", 0.04, "FX exposure: base-currency rate, decimal", -0.5, 5.0),
        ParamSpec("quote_rate", "float", 0.25, "FX exposure: quote-currency rate, decimal", -0.5, 5.0),
        ParamSpec("fx_position", "choice", "long", "FX exposure: long buys the base currency forward", choices=("long", "short")),
        ParamSpec("fx_notional", "float", 1_000_000.0, "FX exposure: base-currency notional", 1.0, 1e12),
        ParamSpec("n_paths", "int", 5000, "FX exposure: simulated paths (the experiment seed is required)", 100, 100_000),
        ParamSpec("time_steps", "int", 52, "FX exposure: exposure dates between now and maturity", 1, 260),
        ParamSpec("pfe_quantile", "float", 0.95, "FX exposure: PFE quantile", 0.5, 0.999),
    ),
    limitations=(
        "These are theoretical tools on stated inputs. Inputs are HYPOTHETICAL user-stated parameters, not quotes: there "
        "is NO calibration to market quotes (none are admitted), the SVI parameters are never fitted, and no model here is "
        "validated against a market.",
        "No listed instruments and no executable prices are implied; no EGX derivative, curve or FX forward is claimed to "
        "exist. Institutional XVA, reinforcement-learning and high-frequency tooling are out of scope.",
        "Conventions: NullCalendar (calendar days; EGX holidays are not used), day counts as chosen, valuation date as "
        "stated. Barrier, Asian and digital options are European. Barrier monitoring is continuous; rates are flat or a "
        "stated linear-on-zero-rates curve (flat zero rate beyond the last node); the swap is single-curve (no "
        "OIS/basis), spot-starting, with no past fixings.",
        "Exposure is Monte Carlo under the risk-neutral GBM drift with flat volatility; there is no collateral, netting, "
        "close-out, wrong-way risk, funding or CVA. Monte Carlo results carry sampling error (reported).",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT APPLICABLE (no admitted quotes)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="pricing",
    purpose=('What do the stated model inputs imply for price, Greeks and sensitivities?'),
    comparable=())


# ----------------------------------------------------------------------------------------------------------- helpers
def _qd(d: date) -> ql.Date:
    return ql.Date(d.day, d.month, d.year)


def _iso(q: ql.Date) -> str:
    return date(q.year(), q.month(), q.dayOfMonth()).isoformat()


def _dc(name: str) -> ql.DayCounter:
    if name not in DAY_COUNTS:
        raise ValueError(f"day_count must be one of {list(DAY_COUNTS)}")
    return {"act365": ql.Actual365Fixed, "act360": ql.Actual360, "30_360": lambda: ql.Thirty360(ql.Thirty360.USA)}[name]()


def _freq(f: int) -> int:
    if f not in FREQUENCIES:
        raise ValueError(f"frequency must be one of {list(FREQUENCIES)}")
    return {1: ql.Annual, 2: ql.Semiannual, 4: ql.Quarterly, 12: ql.Monthly}[f]


def _parse_date(text: str, name: str) -> date:
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD), got {text!r}") from None


def _process(m: Market) -> ql.BlackScholesMertonProcess:
    """Flat Black-Scholes-Merton process at the market's valuation date (call inside ``evaluation_date``)."""
    v, dc = _qd(m.valuation), _dc(m.day_count)
    return ql.BlackScholesMertonProcess(
        ql.QuoteHandle(ql.SimpleQuote(m.spot)),
        ql.YieldTermStructureHandle(ql.FlatForward(v, m.dividend_yield, dc, ql.Continuous)),
        ql.YieldTermStructureHandle(ql.FlatForward(v, m.rate, dc, ql.Continuous)),
        ql.BlackVolTermStructureHandle(ql.BlackConstantVol(v, ql.NullCalendar(), m.vol, dc)))


def _check_market(m: Market, kind: str, strike: float) -> None:
    if kind not in ("call", "put"):
        raise ValueError("option type must be call or put")
    if not (math.isfinite(strike) and strike > 0):
        raise ValueError("strike must be positive")
    if m.expiry <= m.valuation:
        raise ValueError("expiry must be after the valuation date")
    if O.year_fraction(m) <= 0:
        raise ValueError(f"the expiry has zero length under the {m.day_count} day count")


def _opt_type(kind: str) -> int:
    return ql.Option.Call if kind == "call" else ql.Option.Put


# ------------------------------------------------------------------------------------------------------------- SVI
@dataclass(frozen=True)
class Svi:
    """Raw SVI parameters for total implied variance ``w(k)`` over log-moneyness ``k = ln(K/F)``."""
    a: float
    b: float
    rho: float
    m: float
    sigma: float

    def __post_init__(self) -> None:
        if not (self.b >= 0 and -1 < self.rho < 1 and self.sigma > 0):
            raise ValueError("SVI needs b >= 0, -1 < rho < 1 and sigma > 0")

    def total_variance(self, k: Any) -> Any:
        x = np.asarray(k, dtype=float) - self.m
        return self.a + self.b * (self.rho * x + np.sqrt(x * x + self.sigma ** 2))

    def g(self, k: Any) -> Any:
        """Gatheral's butterfly function; the risk-neutral density is g / sqrt(2 pi w) exp(-d2^2 / 2) / K (>= 0 needed)."""
        kk = np.asarray(k, dtype=float)
        x = kk - self.m
        r = np.sqrt(x * x + self.sigma ** 2)
        w = self.a + self.b * (self.rho * x + r)
        w1 = self.b * (self.rho + x / r)
        w2 = self.b * self.sigma ** 2 / r ** 3
        return (1 - kk * w1 / (2 * w)) ** 2 - w1 ** 2 / 4 * (1 / w + 0.25) + w2 / 2

    @property
    def min_total_variance(self) -> float:
        return self.a + self.b * self.sigma * math.sqrt(1 - self.rho ** 2)


def svi_check(svi: Svi, expiry_years: float, k_range: float, n: int) -> dict[str, Any]:
    """Static-arbitrage checks of a given smile: butterfly g(k) >= 0 on the grid, the global minimum total variance > 0
    and Lee's moment-formula wing bound ``b(1+|rho|) <= 2`` on the total-variance slope. (Gatheral's ``b(1+|rho|) <= 4/T``
    is for SVI in implied variance; in total variance it reads ``<= 4``, which Lee's bound already implies, so the checks
    do not depend on the expiry.) Calendar-spread arbitrage needs several expiries and is not checked."""
    if not (expiry_years > 0 and k_range > 0 and n >= 3):
        raise ValueError("expiry_years and k_range must be positive and n at least 3")
    k = np.linspace(-k_range, k_range, n)
    g = svi.g(k) if svi.min_total_variance > 0 and np.all(svi.total_variance(k) > 0) else np.full(n, np.nan)
    neg = g < 0
    lee = svi.b * (1 + abs(svi.rho))
    i = int(np.nanargmin(g)) if np.isfinite(g).any() else None
    out = {"butterfly_ok": bool(np.isfinite(g).all() and not neg.any()),
           "min_g": float(g[i]) if i is not None else None, "min_g_k": float(k[i]) if i is not None else None,
           "n_negative_g": int(neg.sum()),
           "negative_g_k_min": float(k[neg].min()) if neg.any() else None,
           "negative_g_k_max": float(k[neg].max()) if neg.any() else None,
           "lee_b_1_plus_abs_rho": lee, "lee_slope_ok": bool(lee <= 2.0), "min_total_variance": float(svi.min_total_variance),
           "variance_positive": bool(svi.min_total_variance > 0)}
    out["arbitrage_free_checks_pass"] = bool(out["butterfly_ok"] and out["lee_slope_ok"] and out["variance_positive"])
    return out


def svi_smile(svi: Svi, forward: float, expiry_years: float, k_range: float, n: int) -> pd.DataFrame:
    k = np.linspace(-k_range, k_range, n)
    w = svi.total_variance(k)
    ok = w > 0
    g = np.where(ok, svi.g(k) if ok.all() else np.where(ok, svi.g(np.where(ok, k, 0.0)), np.nan), np.nan)
    return pd.DataFrame({"strike": forward * np.exp(k), "total_variance": w,
                         "implied_vol": np.sqrt(np.where(ok, w, np.nan) / expiry_years), "butterfly_g": g,
                         "g_negative": g < 0}, index=pd.Index(k, name="log_moneyness"))


# --------------------------------------------------------------------------------------------------------- barrier
def barrier_price(m: Market, kind: str, barrier_type: str, strike: float, barrier: float, rebate: float = 0.0) -> float:
    _check_market(m, kind, strike)
    if barrier_type not in BARRIER_TYPES:
        raise ValueError(f"barrier_type must be one of {list(BARRIER_TYPES)}")
    if not (math.isfinite(barrier) and barrier > 0 and math.isfinite(rebate) and rebate >= 0):
        raise ValueError("barrier must be positive and rebate non-negative")
    if barrier_type.startswith("up") and barrier <= m.spot:
        raise ValueError(f"barrier {barrier:g} must be above the spot {m.spot:g} for an up option (already breached)")
    if barrier_type.startswith("down") and barrier >= m.spot:
        raise ValueError(f"barrier {barrier:g} must be below the spot {m.spot:g} for a down option (already breached)")
    bt = {"up_in": ql.Barrier.UpIn, "up_out": ql.Barrier.UpOut, "down_in": ql.Barrier.DownIn,
          "down_out": ql.Barrier.DownOut}[barrier_type]
    with evaluation_date(m.valuation):
        opt = ql.BarrierOption(bt, barrier, rebate, ql.PlainVanillaPayoff(_opt_type(kind), strike),
                               ql.EuropeanExercise(_qd(m.expiry)))
        opt.setPricingEngine(ql.AnalyticBarrierEngine(_process(m)))
        return float(opt.NPV())


# ----------------------------------------------------------------------------------------------------------- Asian
def asian_prices(m: Market, kind: str, strike: float, n_fixings: int, samples: int, seed: int | None) -> dict[str, Any]:
    _check_market(m, kind, strike)
    days = (m.expiry - m.valuation).days
    if not 1 <= n_fixings <= min(days, 250):
        raise ValueError(f"n_fixings must be within [1, min(maturity days, 250)] = [1, {min(days, 250)}]")
    if not 1000 <= samples <= 200_000:
        raise ValueError("samples must be within [1000, 200000]")
    if seed is None:
        raise ValueError("an Asian Monte Carlo run needs a seed (reproducibility)")
    offsets = [int(math.floor(i * days / n_fixings + 0.5)) for i in range(1, n_fixings + 1)]
    if any(b <= a for a, b in zip(offsets, offsets[1:])) or offsets[0] < 1:
        raise ValueError("n_fixings do not map to distinct calendar days")
    qseed = int(seed) % 2_147_483_646 + 1                           # QuantLib treats seed 0 as 'random'
    with evaluation_date(m.valuation):
        proc, v = _process(m), _qd(m.valuation)
        dates = [v + d for d in offsets]
        payoff, ex = ql.PlainVanillaPayoff(_opt_type(kind), strike), ql.EuropeanExercise(dates[-1])
        geo = ql.DiscreteAveragingAsianOption(ql.Average.Geometric, 1.0, 0, dates, payoff, ex)
        geo.setPricingEngine(ql.AnalyticDiscreteGeometricAveragePriceAsianEngine(proc))
        res: dict[str, Any] = {"geometric": float(geo.NPV())}
        for name, cv in (("arithmetic_control_variate", True), ("arithmetic_plain", False)):
            ari = ql.DiscreteAveragingAsianOption(ql.Average.Arithmetic, 0.0, 0, dates, payoff, ex)
            ari.setPricingEngine(ql.MCDiscreteArithmeticAPEngine(proc, "pseudorandom", brownianBridge=True,
                                                                 antitheticVariate=True, controlVariate=cv,
                                                                 requiredSamples=samples, seed=qseed))
            res[name], res[name + "_se"] = float(ari.NPV()), float(ari.errorEstimate())
    res["z_plain_vs_control_variate"] = float((res["arithmetic_plain"] - res["arithmetic_control_variate"])
                                              / res["arithmetic_plain_se"])
    res.update(n_fixings=n_fixings, samples=samples, seed=int(seed),
               fixing_dates=[(m.valuation + timedelta(days=d)).isoformat() for d in offsets])
    return res


# ---------------------------------------------------------------------------------------------------------- digital
def digital_metrics(m: Market, kind: str, strike: float, cash: float) -> dict[str, float]:
    _check_market(m, kind, strike)
    if not (math.isfinite(cash) and cash > 0):
        raise ValueError("cash must be positive")
    t = O.year_fraction(m)
    with evaluation_date(m.valuation):
        opt = ql.VanillaOption(ql.CashOrNothingPayoff(_opt_type(kind), strike, cash), ql.EuropeanExercise(_qd(m.expiry)))
        opt.setPricingEngine(ql.AnalyticEuropeanEngine(_process(m)))
        price, delta, gamma, vega = opt.NPV(), opt.delta(), opt.gamma(), opt.vega() * O.VOL_POINT
    d2 = (math.log(m.spot / strike) + (m.rate - m.dividend_yield - 0.5 * m.vol ** 2) * t) / (m.vol * math.sqrt(t))
    df = math.exp(-m.rate * t)
    return {"price": float(price), "delta": float(delta), "gamma": float(gamma), "vega": float(vega),
            "closed_form": cash * df * float(norm.cdf(d2 if kind == "call" else -d2)), "discount_factor": df,
            "year_fraction": t}


# ------------------------------------------------------------------------------------------------------------- swap
def make_curve(valuation: date, *, flat_rate: float | None = None, tenors: list[float] | None = None,
               zero_rates: list[float] | None = None, shift: float = 0.0) -> ql.YieldTermStructure:
    """Continuously-compounded Act/365 zero curve at ``valuation``: one flat rate, or stated nodes with linear
    interpolation on zero rates (flat before the first node), the conventions of ``fixed_income.curve_table``. Beyond the
    last node the zero rate stays flat: a node with the last rate is added 100 years further, because QuantLib would
    otherwise extrapolate the last instantaneous forward. ``shift`` is added to every zero rate."""
    if (flat_rate is None) == (tenors is None):
        raise ValueError("curve: give either flat_rate or curve_tenors with curve_zero_rates, not both or neither")
    v, dc = _qd(valuation), ql.Actual365Fixed()
    if flat_rate is not None:
        return ql.FlatForward(v, flat_rate + shift, dc, ql.Continuous)
    if not tenors or zero_rates is None or len(tenors) != len(zero_rates):
        raise ValueError("curve_tenors and curve_zero_rates must be non-empty lists of equal length")
    days = [int(round(t * 365)) for t in tenors]
    if days[0] < 1 or any(b <= a for a, b in zip(days, days[1:])):
        raise ValueError("curve_tenors must be strictly increasing and map to distinct positive days (round(years x 365))")
    rates = [float(r) + shift for r in zero_rates]
    zc = ql.ZeroCurve([v] + [v + d for d in days] + [v + days[-1] + 100 * 365], [rates[0]] + rates + [rates[-1]], dc,
                      ql.NullCalendar(), ql.Linear(), ql.Continuous)
    zc.enableExtrapolation()
    return zc


def swap_metrics(valuation: date, *, notional: float, fixed_rate: float, payer: bool, tenor_years: int,
                 fixed_frequency: int, float_frequency: int, fixed_day_count: str, float_day_count: str,
                 flat_rate: float | None = None, curve_tenors: list[float] | None = None,
                 curve_zero_rates: list[float] | None = None) -> tuple[dict[str, Any], pd.DataFrame, pd.DataFrame]:
    if not (notional > 0 and tenor_years >= 1):
        raise ValueError("notional must be positive and tenor_years at least 1")
    ff, lf = _freq(fixed_frequency), _freq(float_frequency)
    fdc, ldc = _dc(fixed_day_count), _dc(float_day_count)

    def build(shift: float) -> tuple[ql.VanillaSwap, ql.YieldTermStructure]:
        curve = make_curve(valuation, flat_rate=flat_rate, tenors=curve_tenors, zero_rates=curve_zero_rates, shift=shift)
        handle = ql.YieldTermStructureHandle(curve)
        cal, v = ql.NullCalendar(), _qd(valuation)
        end = v + ql.Period(tenor_years, ql.Years)
        idx = ql.IborIndex("HYP", ql.Period(12 // float_frequency, ql.Months), 0, ql.USDCurrency(), cal, ql.Unadjusted,
                           False, ldc, handle)
        sched = lambda f: ql.Schedule(v, end, ql.Period(f), cal, ql.Unadjusted, ql.Unadjusted,   # noqa: E731
                                      ql.DateGeneration.Forward, False)
        sw = ql.VanillaSwap(ql.VanillaSwap.Payer if payer else ql.VanillaSwap.Receiver, notional, sched(ff), fixed_rate,
                            fdc, sched(lf), idx, 0.0, ldc)
        sw.setPricingEngine(ql.DiscountingSwapEngine(handle))
        return sw, curve

    with evaluation_date(valuation):
        swap, curve = build(0.0)
        npv, fair, fixed_bps = swap.NPV(), swap.fairRate(), swap.fixedLegBPS()
        up, dn = build(ONE_BP)[0].NPV(), build(-ONE_BP)[0].NPV()
        fixed_rows, float_rows = [], []
        for cf in swap.fixedLeg():
            c = ql.as_coupon(cf)
            df = curve.discount(cf.date())
            fixed_rows.append({"payment_date": _iso(cf.date()), "accrual_start": _iso(c.accrualStartDate()),
                               "accrual_end": _iso(c.accrualEndDate()), "amount": cf.amount(), "discount_factor": df,
                               "pv": cf.amount() * df})
        for cf in swap.floatingLeg():
            c = ql.as_floating_rate_coupon(cf)
            df = curve.discount(cf.date())
            float_rows.append({"payment_date": _iso(cf.date()), "accrual_start": _iso(c.accrualStartDate()),
                               "accrual_end": _iso(c.accrualEndDate()), "fixing_date": _iso(c.fixingDate()),
                               "forward_rate": c.rate(), "amount": cf.amount(), "discount_factor": df,
                               "pv": cf.amount() * df})
    fixed, flt = pd.DataFrame(fixed_rows), pd.DataFrame(float_rows)
    res = {"npv": float(npv), "fair_rate": float(fair), "fixed_rate": fixed_rate, "dv01": float((up - dn) / 2),
           "annuity_pv01": abs(float(fixed_bps)), "fixed_leg_bps": float(fixed_bps), "fixed_leg_pv": float(fixed["pv"].sum()),
           "floating_leg_pv": float(flt["pv"].sum()), "notional": notional, "swap_type": "payer" if payer else "receiver",
           "tenor_years": tenor_years,
           "curve": (f"flat zero rate {flat_rate:g} (continuous, Act/365)" if flat_rate is not None else
                     f"stated zero curve, {len(curve_tenors)} nodes (continuous, Act/365, linear on zero rates, "
                     "flat zero rate beyond the last node)")}
    return res, fixed, flt


# ------------------------------------------------------------------------------------------------------------ credit
def credit_metrics(valuation: date, *, hazard_rate: float, recovery: float, rate: float, horizon_years: int,
                   cds_frequency: int, notional: float, contract_spread: float) -> tuple[dict[str, Any], pd.DataFrame]:
    if not (math.isfinite(hazard_rate) and hazard_rate > 0):
        raise ValueError("hazard_rate must be positive")
    if not (0 <= recovery < 1):
        raise ValueError("recovery must be within [0, 1)")
    if not (1 <= horizon_years <= 100 and notional > 0 and contract_spread >= 0):
        raise ValueError("horizon_years must be at least 1, notional positive and contract_spread non-negative")
    freq = _freq(cds_frequency)
    with evaluation_date(valuation):
        v, dc = _qd(valuation), ql.Actual365Fixed()
        disc = ql.FlatForward(v, rate, dc, ql.Continuous)
        hz = ql.FlatHazardRate(v, ql.QuoteHandle(ql.SimpleQuote(hazard_rate)), dc)
        rows = []
        for t in range(1, horizon_years + 1):
            d = v + 365 * t
            s, df = hz.survivalProbability(d), disc.discount(d)
            recov_leg = recovery + (1 - recovery) * s
            rows.append({"years": float(t), "survival_probability": s, "default_probability": 1 - s,
                         "risk_free_zero_coupon_price": df, "risky_zero_coupon_price": df * recov_leg,
                         "credit_spread_continuous": -math.log(recov_leg) / t})
        sched = ql.Schedule(v, v + ql.Period(horizon_years, ql.Years), ql.Period(freq), ql.NullCalendar(), ql.Following,
                            ql.Unadjusted, ql.DateGeneration.Forward, False)
        cds = ql.CreditDefaultSwap(ql.Protection.Buyer, notional, contract_spread, sched, ql.Following, ql.Actual360())
        cds.setPricingEngine(ql.MidPointCdsEngine(ql.DefaultProbabilityTermStructureHandle(hz), recovery,
                                                  ql.YieldTermStructureHandle(disc)))
        par, npv, bps = cds.fairSpread(), cds.NPV(), cds.couponLegBPS()
    tab = pd.DataFrame(rows).set_index("years")
    last = tab.iloc[-1]
    tri = hazard_rate * (1 - recovery)
    res = {"hazard_rate": hazard_rate, "recovery_rate": recovery, "rate": rate, "horizon_years": horizon_years,
           "survival_probability_horizon": float(last["survival_probability"]),
           "default_probability_horizon": float(last["default_probability"]),
           "risky_zero_coupon_price_horizon": float(last["risky_zero_coupon_price"]),
           "risk_free_zero_coupon_price_horizon": float(last["risk_free_zero_coupon_price"]),
           "credit_spread_horizon": float(last["credit_spread_continuous"]), "credit_triangle_spread": tri,
           "cds_par_spread": float(par), "cds_par_spread_over_triangle": float(par) / tri, "cds_contract_spread": contract_spread,
           "cds_npv_protection_buyer": float(npv), "cds_spread_pv01": abs(float(bps)), "notional": notional}
    return res, tab


# ---------------------------------------------------------------------------------------------------- FX exposure
def fx_exposure(*, spot: float, strike: float, base_rate: float, quote_rate: float, vol: float, maturity_days: int,
                long: bool, notional: float, n_paths: int, steps: int, quantile: float,
                seed: int | None) -> tuple[dict[str, Any], pd.DataFrame]:
    """Exposure of an FX forward (long = buy ``notional`` of base currency at ``strike``, quote currency per base) under
    risk-neutral GBM with drift ``quote_rate - base_rate``. Value at t: sign x notional x (S_t e^{-rb tau} - K e^{-rq tau}),
    tau = T - t, in quote currency."""
    if seed is None:
        raise ValueError("an exposure simulation needs a seed (reproducibility)")
    if not (spot > 0 and strike > 0 and vol > 0 and notional > 0 and maturity_days >= 1 and n_paths >= 1 and steps >= 1):
        raise ValueError("spot, strike, vol, notional, maturity_days, n_paths and steps must be positive")
    if not 0.5 <= quantile < 1:
        raise ValueError("quantile must be within [0.5, 1)")
    if n_paths * steps > MAX_PATH_CELLS:
        raise ValueError(f"n_paths x steps = {n_paths * steps} exceeds the bound {MAX_PATH_CELLS}")
    T, sign, mu = maturity_days / 365.0, (1.0 if long else -1.0), quote_rate - base_rate
    times = np.linspace(0.0, T, steps + 1)
    dt = T / steps
    rng = np.random.default_rng(seed)
    s = np.full(n_paths, float(spot))
    cols = {k: np.zeros(steps + 1) for k in ("ee", "ene", "pfe", "ee_stderr", "ee_analytic", "mean_mtm")}
    for i, t in enumerate(times):
        if i > 0:
            s = s * np.exp((mu - 0.5 * vol * vol) * dt + vol * math.sqrt(dt) * rng.standard_normal(n_paths))
        tau = T - t
        v = sign * notional * (s * math.exp(-base_rate * tau) - strike * math.exp(-quote_rate * tau))
        pos, neg = np.maximum(v, 0.0), np.maximum(-v, 0.0)
        cols["ee"][i], cols["ene"][i], cols["mean_mtm"][i] = pos.mean(), neg.mean(), v.mean()
        cols["pfe"][i] = np.quantile(pos, quantile)
        cols["ee_stderr"][i] = pos.std(ddof=1) / math.sqrt(n_paths) if i > 0 else 0.0
        cols["ee_analytic"][i] = _fx_ee_analytic(spot, strike, base_rate, quote_rate, vol, t, tau, sign, notional)
    tab = pd.DataFrame({"t_years": times, **cols}, index=pd.Index(np.arange(steps + 1), name="step"))
    i_ee, i_pfe = int(tab["ee"].idxmax()), int(tab["pfe"].idxmax())
    summary = {"position": "long" if long else "short", "notional": notional, "spot": spot, "fx_strike": strike,
               "forward_rate": spot * math.exp(mu * T), "maturity_years": T, "n_paths": n_paths, "steps": steps, "seed": int(seed),
               "mtm_today": float(tab["mean_mtm"].iloc[0]), "pfe_quantile": quantile,
               "expected_positive_exposure": float(np.trapezoid(tab["ee"], tab["t_years"]) / T),
               "expected_negative_exposure": float(np.trapezoid(tab["ene"], tab["t_years"]) / T),
               "max_ee": float(tab["ee"].max()), "max_ee_time_years": float(tab["t_years"].iloc[i_ee]),
               "max_pfe": float(tab["pfe"].max()), "max_pfe_time_years": float(tab["t_years"].iloc[i_pfe]),
               "ee_at_maturity": float(tab["ee"].iloc[-1])}
    return summary, tab


def _fx_ee_analytic(spot: float, strike: float, rb: float, rq: float, vol: float, t: float, tau: float, sign: float,
                    notional: float) -> float:
    """E[max(V_t, 0)] in closed form: S_t is lognormal with mean spot e^{(rq-rb)t}."""
    k_eff = strike * math.exp(-(rq - rb) * tau)                       # V_t = sign N e^{-rb tau} (S_t - k_eff)
    fwd = spot * math.exp((rq - rb) * t)
    scale = notional * math.exp(-rb * tau)
    if t <= 0:
        return max(sign * scale * (spot - k_eff), 0.0)
    sd = vol * math.sqrt(t)
    d1 = (math.log(fwd / k_eff) + 0.5 * sd * sd) / sd
    d2 = d1 - sd
    if sign > 0:
        return scale * (fwd * float(norm.cdf(d1)) - k_eff * float(norm.cdf(d2)))
    return scale * (k_eff * float(norm.cdf(-d2)) - fwd * float(norm.cdf(-d1)))


# ------------------------------------------------------------------------------------------------------------ units
def _units(instrument: str, base: str = "", quote: str = "") -> dict[str, Any]:
    if instrument == "svi_smile":
        return {"log_moneyness": "k = ln(K / forward)", "strike": "forward x exp(k)",
                "total_variance": "w(k) = a + b(rho(k - m) + sqrt((k - m)^2 + sigma^2)); implied variance x expiry (dimensionless)",
                "implied_vol": "sqrt(w / expiry_years), annualised decimal", "butterfly_g": "Gatheral's g(k); the density is "
                "g / (K sqrt(2 pi w)) exp(-d2^2 / 2), so g < 0 means negative risk-neutral density (butterfly arbitrage)",
                "lee_slope_ok": "b(1 + |rho|) <= 2 (Lee moment formula on the total-variance wings; independent of expiry)",
                "fit": "parameters are inputs; nothing is fitted"}
    if instrument == "barrier":
        return {"price": "currency per option (one unit of underlying), continuous barrier monitoring",
                "knock_in / knock_out": "same strike, barrier and direction, zero rebate; in + out = vanilla",
                "rebate": "knock-out: paid at the hit; knock-in: paid at expiry if never knocked in",
                "barrier_sweep": "barrier level (same side of spot as the chosen type) against knock-in, knock-out and "
                                 "vanilla prices", "time": "year fraction by the chosen day count"}
    if instrument == "asian":
        return {"geometric_price": "closed form, discrete geometric average of the fixings, per option",
                "arithmetic_control_variate": "Monte Carlo, geometric closed form as control variate; per option",
                "arithmetic_plain": "Monte Carlo without control variate; per option",
                "*_se": "standard error of that Monte Carlo estimate, same units as price",
                "z_plain_vs_control_variate": "(plain - control variate) / plain standard error",
                "fixing_schedule": "equally spaced calendar-day fixings (rounded), the last at maturity; averaging starts at "
                                   "the first fixing and there are no past fixings"}
    if instrument == "digital":
        return {"price": "currency, cash-or-nothing option paying `cash` if in the money at expiry",
                "delta": "change in price per 1.00 of spot", "gamma": "change in delta per 1.00 of spot",
                "vega": "change in price per 1 volatility point (0.01)",
                "closed_form": "cash x exp(-rT) x N(+/-d2)", "digital_profile": "price and delta against spot"}
    if instrument == "interest_rate_swap":
        return {"npv": "currency; payer = pay fixed and receive floating (positive when floating is worth more)",
                "fair_rate": "fixed rate that makes the NPV zero (decimal per year, on the fixed leg day count)",
                "dv01": "NPV change per +1bp (0.0001) parallel move of all zero rates, central difference (per 1bp)",
                "annuity_pv01": "value of 1bp on the fixed rate: |QuantLib fixedLegBPS| (per 1bp of fixed rate)",
                "fixed_leg / floating_leg": "payment and accrual dates, amounts, discount factors from the curve, and pv",
                "curve": "continuous Act/365 zero rates; single curve for forecasting and discounting",
                "rates": "decimals per year"}
    if instrument == "credit_default":
        return {"survival_probability": "exp(-hazard x years), Act/365", "default_probability": "1 - survival",
                "risky_zero_coupon_price": "per 1 face = DF x (R + (1 - R) x survival); recovery of face paid at maturity",
                "credit_spread_continuous": "-ln(risky / risk-free price ratio) / years = -ln(R + (1 - R) S) / years",
                "cds_par_spread": "running premium (decimal per year, Act/360, regular schedule from valuation) with zero NPV",
                "credit_triangle_spread": "hazard x (1 - recovery), the continuous-time approximation",
                "cds_npv_protection_buyer": "currency; positive when the contract spread is below the par spread",
                "cds_spread_pv01": "value of 1bp of running spread (per 1bp)"}
    return {"quote_direction": f"{quote} per 1 {base}", "ee": f"expected exposure E[max(V, 0)] in {quote}",
            "ene": f"expected negative exposure E[max(-V, 0)] in {quote}",
            "pfe": "potential future exposure: the pfe_quantile quantile of max(V, 0) at each date",
            "expected_positive_exposure": "time-average of EE over the life (trapezoid), in the quote currency",
            "ee_stderr": "Monte Carlo standard error of EE", "ee_analytic": "closed-form EE under the same lognormal law",
            "mean_mtm": "mean value of the position (signed)",
            "value": "sign x notional x (S_t e^{-rb tau} - K e^{-rq tau}), tau = T - t; Act/365 time"}


# ------------------------------------------------------------------------------------------------------ the engine
@register(SPEC)
def run(panel: None, p: dict[str, Any], seed: int | None, cost: None) -> EngineResult:
    val = _parse_date(p["valuation_date"], "valuation_date")
    kind = p["instrument"]
    common = {"instrument": kind, "valuation_date": val.isoformat(), "calendar": CALENDAR_NOTE, "origin_note": ORIGIN_NOTE}
    if kind == "svi_smile":
        return _run_svi(p, common)
    if kind == "interest_rate_swap":
        return _run_swap(p, val, common)
    if kind == "credit_default":
        return _run_credit(p, val, common)
    if kind == "fx_forward_exposure":
        return _run_fx(p, val, seed, common)
    m = Market(spot=p["spot"], vol=p["vol"], rate=p["rate"], dividend_yield=p["dividend_yield"], valuation=val,
               expiry=val + timedelta(days=p["maturity_days"]), day_count=p["day_count"])
    market = {"option_type": p["option_type"], "spot": m.spot, "strike": p["strike"], "vol": m.vol, "rate": m.rate,
              "dividend_yield": m.dividend_yield, "expiry_date": m.expiry.isoformat(), "maturity_days": p["maturity_days"],
              "day_count": m.day_count, "year_fraction": O.year_fraction(m), "exercise": "european",
              "rate_convention": "rate and dividend_yield are continuously compounded annual decimals"}
    if kind == "barrier":
        return _run_barrier(p, m, {**common, **market})
    if kind == "asian":
        return _run_asian(p, m, seed, {**common, **market})
    return _run_digital(p, m, {**common, **market})


def _run_svi(p: dict[str, Any], common: dict[str, Any]) -> EngineResult:
    svi = Svi(p["svi_a"], p["svi_b"], p["svi_rho"], p["svi_m"], p["svi_sigma"])
    chk = svi_check(svi, p["expiry_years"], p["k_range"], p["grid_points"])
    tab = svi_smile(svi, p["forward"], p["expiry_years"], p["k_range"], p["grid_points"])
    neg = tab.loc[tab["g_negative"], "strike"]
    summary = {**common, "svi_a": svi.a, "svi_b": svi.b, "svi_rho": svi.rho, "svi_m": svi.m, "svi_sigma": svi.sigma,
               "forward": p["forward"], "expiry_years": p["expiry_years"], "k_range": p["k_range"], **chk,
               "negative_g_strike_min": float(neg.min()) if len(neg) else None,
               "negative_g_strike_max": float(neg.max()) if len(neg) else None,
               "atm_total_variance": float(svi.total_variance(0.0)),
               "atm_implied_vol": (math.sqrt(float(svi.total_variance(0.0)) / p["expiry_years"])
                                   if svi.total_variance(0.0) > 0 else None),
               "fit_note": "parameters are stated inputs; no fitting and no calibration to quotes",
               "checks_note": ("butterfly checked on the grid only; calendar-spread arbitrage needs several expiries and "
                               "is not checked; the Lee slope bound is reported separately")}
    return EngineResult(summary, {"smile": tab, "units": _units("svi_smile")})


def _run_barrier(p: dict[str, Any], m: Market, common: dict[str, Any]) -> EngineResult:
    bt, K, kind = p["barrier_type"], p["strike"], p["option_type"]
    price = barrier_price(m, kind, bt, K, p["barrier"], p["rebate"])
    direction = bt.split("_")[0]
    kin, kout = (barrier_price(m, kind, f"{direction}_{s}", K, p["barrier"]) for s in ("in", "out"))
    vanilla = O.price(m, kind, K)
    levels = m.spot * (np.linspace(1.02, 1.8, p["grid_points"]) if direction == "up" else np.linspace(0.2, 0.98, p["grid_points"]))
    sweep = pd.DataFrame(
        [{"barrier": float(b), "knock_in": barrier_price(m, kind, f"{direction}_in", K, float(b)),
          "knock_out": barrier_price(m, kind, f"{direction}_out", K, float(b)), "vanilla": vanilla} for b in levels],
        index=pd.Index(range(len(levels)), name="point"))
    summary = {**common, "barrier_type": bt, "barrier": p["barrier"], "rebate": p["rebate"], "price": price,
               "knock_in_price": kin, "knock_out_price": kout, "vanilla_price": vanilla,
               "knock_in_plus_knock_out_minus_vanilla": kin + kout - vanilla,
               "pricing_engine": "AnalyticBarrierEngine", "monitoring": "continuous (no discrete-monitoring correction)",
               "units_note": "price per option (one unit of underlying); parity diagnostics use zero rebate"}
    return EngineResult(summary, {"barrier_sweep": sweep, "units": _units("barrier")})


def _run_asian(p: dict[str, Any], m: Market, seed: int | None, common: dict[str, Any]) -> EngineResult:
    r = asian_prices(m, p["option_type"], p["strike"], p["n_fixings"], p["samples"], seed)
    dates = r.pop("fixing_dates")
    summary = {**common, "n_fixings": r["n_fixings"], "samples": r["samples"], "seed": r["seed"],
               "geometric_price": r["geometric"], "arithmetic_price": r["arithmetic_control_variate"],
               "arithmetic_price_se": r["arithmetic_control_variate_se"],
               "arithmetic_control_variate": r["arithmetic_control_variate"],
               "arithmetic_control_variate_se": r["arithmetic_control_variate_se"],
               "arithmetic_plain": r["arithmetic_plain"], "arithmetic_plain_se": r["arithmetic_plain_se"],
               "z_plain_vs_control_variate": r["z_plain_vs_control_variate"], "vanilla_price": O.price(m, p["option_type"], p["strike"]),
               "mc_note": ("arithmetic_price is the control-variate estimate; every Monte Carlo figure has a reported "
                           "standard error and the plain estimate should lie within about 3 standard errors of it"),
               "units_note": "price per option; standard errors in the same units"}
    sched = pd.DataFrame({"fixing_date": dates, "calendar_days": [(date.fromisoformat(d) - m.valuation).days for d in dates]},
                         index=pd.Index(range(1, len(dates) + 1), name="fixing"))
    return EngineResult(summary, {"fixing_schedule": sched, "units": _units("asian")})


def _run_digital(p: dict[str, Any], m: Market, common: dict[str, Any]) -> EngineResult:
    kind, K, cash = p["option_type"], p["strike"], p["cash"]
    d = digital_metrics(m, kind, K, cash)
    other = digital_metrics(m, "put" if kind == "call" else "call", K, cash)
    spots = np.linspace(0.5 * m.spot, 1.5 * m.spot, p["grid_points"])
    prof = pd.DataFrame([{"spot": float(s), **{k: v for k, v in digital_metrics(Market(
        spot=float(s), vol=m.vol, rate=m.rate, dividend_yield=m.dividend_yield, valuation=m.valuation, expiry=m.expiry,
        day_count=m.day_count), kind, K, cash).items() if k in ("price", "delta")}} for s in spots],
        index=pd.Index(range(len(spots)), name="point"))
    summary = {**common, "cash": cash, "price": d["price"], "delta": d["delta"], "gamma": d["gamma"], "vega": d["vega"],
               "closed_form_price": d["closed_form"], "discount_factor": d["discount_factor"],
               "call_plus_put_minus_discounted_cash": d["price"] + other["price"] - cash * d["discount_factor"],
               "pricing_engine": "AnalyticEuropeanEngine on CashOrNothingPayoff",
               "units_note": "price in currency; delta/gamma per 1.00 of spot; vega per vol point (0.01)"}
    return EngineResult(summary, {"digital_profile": prof, "units": _units("digital")})


def _run_swap(p: dict[str, Any], val: date, common: dict[str, Any]) -> EngineResult:
    flat = p["flat_rate"] if p["curve_shape"] == "flat" else None
    stated = p["curve_shape"] == "stated"
    res, fixed, flt = swap_metrics(
        val, notional=p["notional"], fixed_rate=p["fixed_rate"], payer=p["swap_type"] == "payer", tenor_years=p["swap_tenor_years"],
        fixed_frequency=p["fixed_frequency"], float_frequency=p["float_frequency"], fixed_day_count=p["fixed_day_count"],
        float_day_count=p["float_day_count"], flat_rate=flat, curve_tenors=p["curve_tenors"] if stated else None,
        curve_zero_rates=p["curve_zero_rates"] if stated else None)
    summary = {**common, **res, "fixed_frequency": p["fixed_frequency"], "float_frequency": p["float_frequency"],
               "fixed_day_count": p["fixed_day_count"], "float_day_count": p["float_day_count"],
               "curve_note": "single curve for forecasting and discounting; spot-starting; no past fixings; zero spread",
               "fair_rate_convention": "simple annual rate accrued on the fixed-leg day count and frequency",
               "units_note": "currency; DV01 per +1bp parallel zero-rate move; annuity_pv01 per 1bp of fixed rate"}
    return EngineResult(summary, {"fixed_leg": fixed, "floating_leg": flt, "units": _units("interest_rate_swap")})


def _run_credit(p: dict[str, Any], val: date, common: dict[str, Any]) -> EngineResult:
    res, tab = credit_metrics(val, hazard_rate=p["hazard_rate"], recovery=p["recovery_rate"], rate=p["rate"],
                              horizon_years=p["horizon_years"], cds_frequency=p["cds_frequency"], notional=p["notional"],
                              contract_spread=p["cds_contract_spread"])
    summary = {**common, **res, "cds_engine": "MidPointCdsEngine on a flat hazard rate and a flat risk-free rate",
               "cds_schedule": f"regular schedule from valuation_date, {p['cds_frequency']} per year, Act/360 (not IMM dates)",
               "zcb_recovery_convention": "recovery of face at maturity: price = DF x (R + (1 - R) x survival)",
               "cds_conventions": ("premium on Act/360 with accrued premium paid on default; protection and accrual at "
                                   "mid-period (MidPoint); hazard and the triangle are per Act/365 year, so "
                                   "cds_par_spread_over_triangle includes the 365/360 factor; the CDS pays recovery at "
                                   "default, unlike the zero-coupon bond"),
               "units_note": "prices per 1 face; spreads decimals per year; survival Act/365"}
    return EngineResult(summary, {"credit_curve": tab, "units": _units("credit_default")})


def _run_fx(p: dict[str, Any], val: date, seed: int | None, common: dict[str, Any]) -> EngineResult:
    base, quote = str(p["base_currency"]).strip().upper(), str(p["quote_currency"]).strip().upper()
    for c in (base, quote):
        if not (len(c) == 3 and c.isalpha()):
            raise ValueError(f"currency codes must be three letters, got {c!r}")
    if base == quote:
        raise ValueError("base_currency and quote_currency must differ")
    T = p["maturity_days"] / 365.0
    fwd0 = p["fx_spot"] * math.exp((p["quote_rate"] - p["base_rate"]) * T)
    strike = p["fx_strike"] if p["fx_strike"] > 0 else fwd0
    summary, tab = fx_exposure(spot=p["fx_spot"], strike=strike, base_rate=p["base_rate"], quote_rate=p["quote_rate"],
                               vol=p["vol"], maturity_days=p["maturity_days"], long=p["fx_position"] == "long",
                               notional=p["fx_notional"], n_paths=p["n_paths"], steps=p["time_steps"],
                               quantile=p["pfe_quantile"], seed=seed)
    summary = {**common, **summary, "pair": f"{base}/{quote}", "quote_direction": f"{quote} per 1 {base}",
               "base_rate": p["base_rate"], "quote_rate": p["quote_rate"], "vol": p["vol"],
               "strike_basis": "at-the-money forward" if p["fx_strike"] <= 0 else "stated",
               "exposure_convention": f"EE, ENE and PFE are undiscounted time-t values in {quote} at each exposure date",
               "measure_note": ("exposure under the risk-neutral GBM drift (quote rate - base rate) with flat volatility; "
                                "no collateral, netting, close-out, wrong-way risk, funding or CVA; sampling error is reported"),
               "units_note": f"exposures in {quote}; time in years (Act/365); see the units artifact"}
    return EngineResult(summary, {"exposure_profile": tab, "units": _units("fx_forward_exposure", base, quote)})


__all__ = ["SPEC", "run", "Svi", "svi_check", "svi_smile", "barrier_price", "asian_prices", "digital_metrics", "make_curve",
           "swap_metrics", "credit_metrics", "fx_exposure"]
