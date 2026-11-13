"""Fixed income and FX engine on QuantLib (DR-011, roadmap phase 7).

Four instruments on user-stated HYPOTHETICAL inputs (no panel, no quotes, no calibration; origin HYPOTHETICAL_INPUTS):

* ``bond``: fixed-rate bond (``FixedRateBond``, Unadjusted backward schedule on ``NullCalendar``; ``settlement_days``
  defaults to 2 calendar days, an assumption and not a verified EGX rule). Price from a yield or
  the yield from a clean price (exactly one; neither = par illustration at the coupon rate), accrued interest, dirty
  price, Macaulay and modified duration, convexity, DV01 (``BondFunctions``), the cash-flow schedule with discount
  factors and present values, and a price/yield grid (yielding values inside ``(-100%, MAX_YIELD]``).
* ``tbill``: bank-discount bill (Act/360): price, discount, money-market and bond-equivalent yields.
* ``fx_forward``: covered interest parity forward for a stated quote direction (quote currency per 1 base currency),
  forward points, implied rate differential and a reverse-direction check.
* ``curve``: continuously-compounded zero curve, linear interpolation on zero rates (flat before the first node;
  ``ZeroCurve``): discount factors, forward rates and annual par yields.

Units: prices per 100 face; durations in years; convexity in years^2; DV01 = price lost per +1bp (0.0001) per 100 face;
rates as decimals. ``evaluation_date`` (shared with the options engine) sets QuantLib's global date for a bond valuation
and restores it afterwards.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd
import QuantLib as ql

from egxlab.quant.options import evaluation_date
from egxlab.quant.workbench import EngineResult, EngineSpec, ParamSpec, register

VERSION = "fixed-income/1"
FREQUENCIES = (1, 2, 4, 12)
DAY_COUNTS = ("act365", "act360", "30_360", "actact_isma")
INSTRUMENTS = ("bond", "tbill", "fx_forward", "curve")
MAX_YIELD = 5.0
NOT_GIVEN = -1.0                                 # sentinel for yield / discount_yield (a rate of -100% is meaningless)
ONE_BP = 1e-4
CALENDAR_NOTE = "NullCalendar (calendar days, no holiday adjustment; EGX holidays are not used)"

SPEC = EngineSpec(
    name="fixed_income", version=VERSION, title="Fixed income and FX (QuantLib)",
    summary=("Fixed-rate bond analytics (price, yield, accrued, duration, convexity, DV01, cash flows), T-bill yields, "
             "FX forwards from covered interest parity and a zero curve, all on hypothetical inputs."),
    panel_kinds=("none",), uses_costs=False,
    params=(
        ParamSpec("instrument", "choice", "bond", "instrument", choices=INSTRUMENTS),
        ParamSpec("valuation_date", "str", "2026-10-15", "valuation date (ISO, calendar)"),
        ParamSpec("settlement_days", "int", 2, "bond: calendar days from valuation to settlement (an ASSUMPTION, not a "
                                               "verified EGX rule)", 0, 10),
        ParamSpec("day_count", "choice", "act365", "day count (bond accrual and yield; FX and curve year fractions; "
                                                    "actact_isma only for bonds)", choices=DAY_COUNTS),
        ParamSpec("face", "float", 100.0, "bond / T-bill face amount (prices are per 100 face)", 1.0, 1e12),
        ParamSpec("coupon_rate", "float", 0.08, "bond: annual coupon rate, decimal", 0.0, 1.0),
        ParamSpec("frequency", "choice", 2, "bond: coupons per year", choices=FREQUENCIES),
        ParamSpec("issue_date", "str", "2026-04-15", "bond: issue date (ISO); the schedule runs backward from maturity"),
        ParamSpec("maturity_date", "str", "2031-04-15", "bond: maturity date (ISO)"),
        ParamSpec("yield", "float", NOT_GIVEN, "bond: yield, decimal (-1 = not given; give exactly one of yield and "
                                               "clean_price; neither = par illustration at the coupon rate)", -1.0, 5.0),
        ParamSpec("clean_price", "float", 0.0, "bond: clean price per 100 face (0 = not given)", 0.0, 1000.0),
        ParamSpec("compounding", "choice", "compounded", "bond yield compounding (at the coupon frequency, or continuous)",
                  choices=("compounded", "continuous")),
        ParamSpec("days_to_maturity", "int", 91, "T-bill: days to maturity", 1, 365),
        ParamSpec("discount_yield", "float", NOT_GIVEN, "T-bill: bank discount yield, Act/360, decimal (-1 = not given; give "
                                                        "exactly one of discount_yield and price)", -1.0, 1.0),
        ParamSpec("price", "float", 0.0, "T-bill: price per 100 face (0 = not given)", 0.0, 1000.0),
        ParamSpec("spot", "float", 50.0, "FX spot: units of QUOTE currency per 1 unit of BASE currency", 1e-6, 1e9),
        ParamSpec("base_currency", "str", "USD", "FX base currency code (the 1 unit)"),
        ParamSpec("quote_currency", "str", "EGP", "FX quote currency code (the price currency)"),
        ParamSpec("base_rate", "float", 0.04, "FX: base-currency interest rate, decimal", -0.5, 5.0),
        ParamSpec("quote_rate", "float", 0.25, "FX: quote-currency interest rate, decimal", -0.5, 5.0),
        ParamSpec("rate_convention", "choice", "continuous", "FX rate convention", choices=("continuous", "simple")),
        ParamSpec("tenor_days", "int", 90, "FX forward tenor in calendar days", 1, 3650),
        ParamSpec("curve_tenors", "list_float", [0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0],
                  "curve: node tenors in years (strictly increasing; mapped to round(years x 365) days)", 0.01, 100.0),
        ParamSpec("curve_zero_rates", "list_float", [0.05, 0.052, 0.055, 0.057, 0.058, 0.06, 0.061],
                  "curve: continuously-compounded zero rates at the nodes, decimal (flat extrapolation before the first node)",
                  -0.5, 5.0),
    ),
    limitations=(
        "Inputs are HYPOTHETICAL user-stated parameters, not quotes: no market data is used, and there is no calibration "
        "to market data (none is admitted). No EGX bond, T-bill, FX forward or curve quote, and no executable price, is "
        "implied.",
        "Conventions: NullCalendar (calendar days; EGX holidays are not used), Unadjusted dates, schedule generated "
        "backward from maturity, no end-of-month rule. settlement_days (default 2) is an assumption, not a verified EGX "
        "settlement rule. Day counts are as chosen; T-bill discount is bank discount on Act/360.",
        "FX forwards follow covered interest parity from the two stated rates only: no cross-currency basis, bid/offer, "
        "capital controls, non-deliverability or availability of such a forward in any market is implied.",
        "The curve is a set of stated zero rates interpolated linearly (flat before the first node); it is not bootstrapped "
        "from instruments and there is no credit, liquidity or convexity adjustment. Yields are model inversions of "
        "stated prices, not market yields.",
    ),
    capability={"backend_complete": "YES", "gui_complete": "YES (quant workbench)", "synthetic_verified": "YES",
                "restricted_historical_tested": "NOT APPLICABLE (no admitted quotes)",
                "production_data_eligible": "NO", "investment_validated": "NO"},
    family="pricing",
    purpose=('What do the stated curve, cash-flow and FX inputs imply for value and risk?'),
    comparable=())


# ----------------------------------------------------------------------------------------------------------- helpers
def _qd(d: date) -> ql.Date:
    return ql.Date(d.day, d.month, d.year)


def _pd(q: ql.Date) -> date:
    return date(q.year(), q.month(), q.dayOfMonth())


def _dc(name: str) -> ql.DayCounter:
    return {"act365": ql.Actual365Fixed, "act360": ql.Actual360, "30_360": lambda: ql.Thirty360(ql.Thirty360.USA),
            "actact_isma": lambda: ql.ActualActual(ql.ActualActual.ISMA)}[name]()


def _freq(f: int) -> int:
    return {1: ql.Annual, 2: ql.Semiannual, 4: ql.Quarterly, 12: ql.Monthly}[f]


def _parse_date(text: str, name: str) -> date:
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an ISO date (YYYY-MM-DD), got {text!r}") from None


# ------------------------------------------------------------------------------------------------------------- bonds
@dataclass(frozen=True)
class Bond:
    face: float
    coupon_rate: float
    frequency: int
    issue: date
    maturity: date
    valuation: date
    settlement_days: int = 2
    day_count: str = "act365"
    compounding: str = "compounded"

    @property
    def settlement(self) -> date:
        return self.valuation + timedelta(days=self.settlement_days)         # NullCalendar: calendar days

    def check(self) -> None:
        if not (math.isfinite(self.face) and self.face > 0):
            raise ValueError("face must be positive")
        if not (math.isfinite(self.coupon_rate) and 0 <= self.coupon_rate <= 1):
            raise ValueError("coupon_rate must be within [0, 1]")
        if self.frequency not in FREQUENCIES:
            raise ValueError(f"frequency must be one of {list(FREQUENCIES)}")
        if self.day_count not in DAY_COUNTS or self.compounding not in ("compounded", "continuous"):
            raise ValueError("unknown day_count or compounding")
        if self.settlement_days < 0:
            raise ValueError("settlement_days must not be negative")
        if self.issue >= self.maturity:
            raise ValueError("issue_date must be before maturity_date")
        if self.valuation < self.issue:
            raise ValueError("valuation_date must not be before issue_date (forward-start bonds are not modeled)")
        if self.settlement >= self.maturity:
            raise ValueError("maturity_date must be after the settlement date (the bond has matured by settlement)")
        if (self.maturity - self.issue).days > 36_600:
            raise ValueError("maturity_date must be within 100 years of issue_date")


def _make(b: Bond) -> tuple[ql.FixedRateBond, ql.DayCounter, int, int]:
    """The QuantLib bond; call inside ``evaluation_date(b.valuation)`` (the settlement date comes from it)."""
    dc, freq = _dc(b.day_count), _freq(b.frequency)
    sched = ql.Schedule(_qd(b.issue), _qd(b.maturity), ql.Period(freq), ql.NullCalendar(), ql.Unadjusted, ql.Unadjusted,
                        ql.DateGeneration.Backward, False)
    bond = ql.FixedRateBond(b.settlement_days, b.face, sched, [b.coupon_rate], dc)
    return bond, dc, (ql.Compounded if b.compounding == "compounded" else ql.Continuous), freq


def _check_yield(b: Bond, y: float) -> None:
    if not math.isfinite(y) or not (-1.0 < y <= MAX_YIELD) or (b.compounding == "compounded" and 1 + y / b.frequency <= 0):
        raise ValueError(
            f"yield {y} is outside (-100%, {MAX_YIELD:.0%}] or invalid for {b.compounding} compounding at frequency {b.frequency}"
        )


def bond_metrics(b: Bond, *, yield_: float | None = None, clean_price: float | None = None) -> dict[str, Any]:
    """Prices, accrued interest, yield, durations, convexity and DV01 (per 100 face) from exactly one of a yield or a
    clean price."""
    if (yield_ is None) == (clean_price is None):
        raise ValueError("give exactly one of yield or clean_price")
    b.check()
    with evaluation_date(b.valuation):
        bond, dc, comp, freq = _make(b)
        if clean_price is not None:
            if not (math.isfinite(clean_price) and clean_price > 0):
                raise ValueError("clean_price must be positive")
            try:
                y = ql.BondFunctions.bondYield(bond, ql.BondPrice(clean_price, ql.BondPrice.Clean), dc, comp, freq,
                                               ql.Date(), 1e-12, 1000, 0.05)
            except RuntimeError as e:
                raise ValueError(f"clean_price {clean_price:g} has no yield for this bond ({e})") from e
            if not -1.0 < y <= MAX_YIELD:
                raise ValueError(f"clean_price {clean_price:g} implies a yield of {y:.4g}, outside (-100%, "
                                 f"{MAX_YIELD:.0%}]; it is refused")
        else:
            y = float(yield_)
        _check_yield(b, y)
        clean = ql.BondFunctions.cleanPrice(bond, y, dc, comp, freq)
        dirty = bond.dirtyPrice(y, dc, comp, freq)
        up, dn = bond.dirtyPrice(y + ONE_BP, dc, comp, freq), bond.dirtyPrice(y - ONE_BP, dc, comp, freq)
        bpv = ql.BondFunctions.basisPointValue(bond, y, dc, comp, freq)
        try:
            prev = _pd(ql.BondFunctions.previousCashFlowDate(bond)).isoformat()
        except (RuntimeError, ValueError):
            prev = None
        # QuantLib's Macaulay/Modified types need a compounded rate. The cash-flow-weighted time (Duration.Simple) is the
        # Macaulay duration for any rate, and for a continuous yield the modified duration equals it.
        mac = ql.BondFunctions.duration(bond, y, dc, comp, freq,
                                        ql.Duration.Macaulay if comp == ql.Compounded else ql.Duration.Simple)
        mod = ql.BondFunctions.duration(bond, y, dc, comp, freq, ql.Duration.Modified) if comp == ql.Compounded else mac
        return {
            "clean_price": clean, "accrued_interest": bond.accruedAmount(), "dirty_price": dirty, "yield": y,
            "macaulay_duration": mac, "modified_duration": mod,
            "convexity": ql.BondFunctions.convexity(bond, y, dc, comp, freq),
            "dv01": -bpv * 100.0 / b.face,                                  # QuantLib BPV is in face currency units
            "dv01_central_difference": -(up - dn) / 2,
            "settlement_date": _pd(bond.settlementDate()).isoformat(), "previous_coupon_date": prev,
            "next_coupon_date": _pd(ql.BondFunctions.nextCashFlowDate(bond)).isoformat()}


def bond_cashflows(b: Bond, y: float) -> pd.DataFrame:
    """Remaining cash flows after settlement with the discount factor at yield ``y`` and the present value. Discount
    factors chain period by period from the settlement date exactly as QuantLib's yield NPV does, so the PVs sum to the
    dirty price x face / 100."""
    b.check()
    _check_yield(b, y)
    with evaluation_date(b.valuation):
        bond, dc, comp, freq = _make(b)
        settle, rate = bond.settlementDate(), ql.InterestRate(y, dc, comp, freq)
        rows, last, df = [], settle, 1.0
        for cf in bond.cashflows():
            if cf.hasOccurred(settle):
                continue
            when, coupon = cf.date(), ql.as_coupon(cf)
            if when != last:
                rs, re = (coupon.referencePeriodStart(), coupon.referencePeriodEnd()) if coupon else (ql.Date(), ql.Date())
                df *= rate.discountFactor(last, when, rs, re)
            last = when
            rows.append({"date": _pd(when).isoformat(), "type": "coupon" if coupon else "redemption",
                         "amount": cf.amount(), "discount_factor": df, "pv": cf.amount() * df})
    return pd.DataFrame(rows, columns=["date", "type", "amount", "discount_factor", "pv"])


def price_yield_grid(b: Bond, y: float) -> pd.DataFrame:
    """Clean price, dirty price and modified duration for valid yields within +/- 300bp of ``y`` (steps of 25bp)."""
    b.check()
    _check_yield(b, y)
    rows = []
    for bp in range(-300, 301, 25):
        yy = y + bp * ONE_BP
        if yy > MAX_YIELD or yy <= -1.0 or (b.compounding == "compounded" and 1 + yy / b.frequency <= 0):
            continue
        m = bond_metrics(b, yield_=yy)
        rows.append({"yield": yy, "clean_price": m["clean_price"], "dirty_price": m["dirty_price"],
                     "modified_duration": m["modified_duration"]})
    return pd.DataFrame(rows).set_index(pd.Index(range(len(rows)), name="point"))


# ------------------------------------------------------------------------------------------------------------ T-bills
def tbill_metrics(face: float, days: int, *, discount_yield: float | None = None, price: float | None = None) -> dict[str, Any]:
    """Bank-discount T-bill (Act/360): price per 100 face from the discount yield or the reverse, the money-market yield
    (simple, Act/360) and the bond-equivalent yield (365-day basis; the Treasury quadratic beyond 182 days)."""
    if (discount_yield is None) == (price is None):
        raise ValueError("give exactly one of discount_yield or price")
    if not (math.isfinite(face) and face > 0 and isinstance(days, int) and days >= 1):
        raise ValueError("face must be positive and days_to_maturity a positive integer")
    t360 = days / 360.0
    if discount_yield is not None:
        price = 100.0 * (1.0 - discount_yield * t360)
    if not (math.isfinite(price) and price > 0):
        raise ValueError("price must be positive (a discount yield this high implies a non-positive price)")
    d = (100.0 - price) / 100.0 / t360
    mmy = (100.0 - price) / price / t360
    if days <= 182:
        bey = (100.0 - price) / price * 365.0 / days
    else:
        a, b, c = days / 730.0 - 0.25, days / 365.0, (price - 100.0) / price
        bey = (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)
    return {"price": price, "price_amount": price * face / 100.0, "discount_yield": d, "money_market_yield": mmy,
            "bond_equivalent_yield": bey, "discount_amount": (100.0 - price) * face / 100.0,
            "days_to_maturity": days, "face": face}


# --------------------------------------------------------------------------------------------------------- FX forward
def _fx_point(spot: float, base_rate: float, quote_rate: float, days: int, convention: str, day_count: str,
              valuation: date) -> dict[str, float]:
    if day_count == "actact_isma":
        raise ValueError("day_count actact_isma applies to bonds only; use act365, act360 or 30_360 for FX")
    dc, comp = _dc(day_count), (ql.Continuous if convention == "continuous" else ql.Simple)
    v = _qd(valuation)
    mat = v + days
    t = dc.yearFraction(v, mat)
    if not t > 0:
        raise ValueError(f"the tenor has zero length under {day_count} from this valuation date; choose another tenor or "
                         "day count")
    if convention == "simple" and min(1 + base_rate * t, 1 + quote_rate * t) <= 0:
        raise ValueError("a simple rate this negative gives a non-positive discount factor; refused")
    dfb = ql.FlatForward(v, base_rate, dc, comp).discount(mat)
    dfq = ql.FlatForward(v, quote_rate, dc, comp).discount(mat)
    return {"year_fraction": dc.yearFraction(v, mat), "forward_rate": spot * dfb / dfq, "df_base": dfb, "df_quote": dfq,
            "reverse_parity": (1.0 / spot) * dfq / dfb}


def fx_forward(spot: float, base_rate: float, quote_rate: float, tenor_days: int, convention: str, day_count: str,
               valuation: date) -> dict[str, Any]:
    """Forward = spot x DF_base / DF_quote (covered interest parity); spot and forward are quote currency per 1 base."""
    if not (math.isfinite(spot) and spot > 0) or tenor_days < 1:
        raise ValueError("spot must be positive and tenor_days at least 1")
    pt = _fx_point(spot, base_rate, quote_rate, tenor_days, convention, day_count, valuation)
    t, fwd = pt["year_fraction"], pt["forward_rate"]
    ratio = fwd / spot
    implied_quote = (math.log(ratio) / t + base_rate) if convention == "continuous" else (ratio * (1 + base_rate * t) - 1) / t
    return {"spot": spot, "forward_rate": fwd, "forward_points": fwd - spot, "forward_points_x10000": 1e4 * (fwd - spot),
            "year_fraction": t, "tenor_days": tenor_days, "annualised_forward_premium_simple": (ratio - 1) / t,
            "implied_quote_rate": implied_quote, "implied_rate_differential": implied_quote - base_rate,
            "discount_factor_base": pt["df_base"], "discount_factor_quote": pt["df_quote"],
            "reverse_spot": 1.0 / spot, "reverse_forward": 1.0 / fwd, "reverse_forward_from_parity": pt["reverse_parity"],
            "reverse_check_difference": pt["reverse_parity"] - 1.0 / fwd}


# ------------------------------------------------------------------------------------------------------- zero curve
def curve_table(tenors: list[float], zero_rates: list[float], valuation: date) -> pd.DataFrame:
    """Discount factor, continuous zero rate, forward to the next row and annual par yield on the union of the node
    tenors and the whole years up to the last node. Zero rates are interpolated linearly in time (flat before the first
    node); tenors are mapped to round(years x 365) calendar days (Act/365)."""
    if not tenors or len(tenors) != len(zero_rates):
        raise ValueError("curve_tenors and curve_zero_rates must be non-empty lists of equal length")
    days = [int(round(t * 365)) for t in tenors]
    if days[0] < 1 or any(b <= a for a, b in zip(days, days[1:])):
        raise ValueError("curve_tenors must be strictly increasing and map to distinct positive days (round(years x 365))")
    v, dc = _qd(valuation), ql.Actual365Fixed()
    zc = ql.ZeroCurve([v] + [v + d for d in days], [float(zero_rates[0])] + [float(r) for r in zero_rates], dc,
                      ql.NullCalendar(), ql.Linear(), ql.Continuous)
    grid = sorted(set(days) | {365 * k for k in range(1, days[-1] // 365 + 1)})
    df = np.array([zc.discount(v + d) for d in grid])
    t = np.array(grid) / 365.0
    fwd = np.full(len(grid), np.nan)
    fwd[:-1] = np.log(df[:-1] / df[1:]) / np.diff(t)
    years = [k for k in range(1, days[-1] // 365 + 1)]
    annual_df = np.array([zc.discount(v + 365 * k) for k in years])
    par = np.full(len(grid), np.nan)
    for i, d in enumerate(grid):
        if d % 365 == 0:
            n = d // 365
            par[i] = (1.0 - annual_df[n - 1]) / annual_df[:n].sum()
    return pd.DataFrame({"date": [(valuation + timedelta(days=d)).isoformat() for d in grid], "discount_factor": df,
                         "zero_rate": -np.log(df) / t, "forward_to_next": fwd, "par_yield": par},
                        index=pd.Index(t, name="tenor_years"))


# ------------------------------------------------------------------------------------------------------- the engine
def _units(instrument: str, base: str = "", quote: str = "") -> dict[str, Any]:
    if instrument == "bond":
        return {
            "clean_price": "price per 100 face, quoted (excludes accrued interest)",
            "accrued_interest": "per 100 face, by the day count from the previous coupon date to the settlement date",
            "dirty_price": "per 100 face; clean price + accrued interest = the PV of the remaining cash flows at the yield",
            "yield": "decimal per year, compounded at the coupon frequency (or continuous when chosen), on the stated day count",
            "macaulay_duration": "years (PV-weighted average time to cash flows)",
            "modified_duration": "years = Macaulay / (1 + y/f) for compounded yields; relative price change per 1.00 of yield",
            "convexity": "years^2 = (d2 Price / dy2) / dirty price",
            "dv01": ("price per 100 face LOST for +1bp (0.0001) of yield; QuantLib BondFunctions.basisPointValue "
                     "(first-order), rescaled to 100 face"),
            "dv01_central_difference": "same unit; -(P(y+1bp) - P(y-1bp)) / 2 on the dirty price",
            "cashflows": "date; amount in face currency units; discount factor from the settlement date at the yield; "
                         "pv = amount x discount factor (sums to dirty price x face / 100)",
            "price_yield_grid": "clean and dirty price per 100 face and modified duration for yield +/- 300bp in 25bp steps",
            "calendar": CALENDAR_NOTE, "schedule": "Unadjusted, backward from maturity, no end-of-month rule",
            "settlement_days": "calendar days from valuation to settlement; an assumption, not a verified EGX rule"}
    if instrument == "tbill":
        return {
            "price": "per 100 face = 100 x (1 - discount_yield x days / 360)", "price_amount": "price x face / 100",
            "discount_yield": "bank discount on Act/360: (100 - price) / 100 x 360 / days",
            "money_market_yield": "simple yield on Act/360: (100 - price) / price x 360 / days",
            "bond_equivalent_yield": ("simple yield on a 365-day basis for up to 182 days; beyond that the Treasury "
                                      "quadratic (semiannual compounding) a*y^2 + b*y + c = 0, a = days/730 - 0.25, "
                                      "b = days/365, c = (price - 100) / price"),
            "calendar": "days to maturity counted from settlement; settlement_days is not used"}
    if instrument == "fx_forward":
        return {
            "quote_direction": f"{quote} per 1 {base}",
            "spot": f"{quote} per 1 {base}", "forward_rate": f"{quote} per 1 {base} = spot x DF_{base} / DF_{quote}",
            "forward_points": f"forward - spot, in {quote} per 1 {base}",
            "forward_points_x10000": "forward points x 10,000 (pips on a 4-decimal quote)",
            "annualised_forward_premium_simple": "(forward / spot - 1) / year fraction",
            "implied_quote_rate": f"the {quote} rate implied by the forward given the stated {base} rate",
            "implied_rate_differential": f"implied {quote} rate - {base} rate (decimal per year)",
            "reverse_forward": f"1 / forward = {base} per 1 {quote}; reverse_forward_from_parity re-derives it with the "
                               "currency roles swapped",
            "rate_convention": "continuous: DF = exp(-r T); simple: DF = 1 / (1 + r T), T by the day count",
            "forward_curve": "forward rate and points by tenor from 0 to tenor_days"}
    return {"zero_rate": "continuously compounded, per year, Act/365",
            "discount_factor": "exp(-zero_rate x years)",
            "forward_to_next": "continuously compounded forward rate between this row's tenor and the next row's",
            "par_yield": "annual-coupon par yield at whole years = (1 - DF_N) / sum(DF_1..DF_N); empty elsewhere",
            "tenor_years": "calendar days / 365; node tenors are mapped to round(years x 365) days",
            "interpolation": "linear in time on zero rates; flat before the first node",
            "calendar": CALENDAR_NOTE}


@register(SPEC)
def run(panel: None, p: dict[str, Any], seed: int | None, cost: None) -> EngineResult:
    val = _parse_date(p["valuation_date"], "valuation_date")
    kind = p["instrument"]
    common = {"instrument": kind, "valuation_date": val.isoformat(), "calendar": CALENDAR_NOTE,
              "origin_note": "hypothetical inputs, not quotes; no EGX instrument, quote or executable price implied"}
    if kind == "bond":
        return _run_bond(p, val, common)
    if kind == "tbill":
        d_given, p_given = p["discount_yield"] > NOT_GIVEN, p["price"] > 0
        if d_given == p_given:
            raise ValueError("give exactly one of discount_yield or price")
        m = tbill_metrics(p["face"], p["days_to_maturity"], discount_yield=p["discount_yield"] if d_given else None,
                          price=p["price"] if p_given else None)
        return EngineResult({**common, **m, "quote_basis": "discount_yield" if d_given else "price",
                             "calendar": "days counted from settlement; no calendar used"}, {"units": _units("tbill")})
    if kind == "fx_forward":
        return _run_fx(p, val, common)
    tab = curve_table(p["curve_tenors"], p["curve_zero_rates"], val)
    last_int = tab["par_yield"].dropna()
    return EngineResult(
        {**common, "n_nodes": len(p["curve_tenors"]), "max_tenor_years": float(tab.index[-1]),
         "zero_rate_max_tenor": float(tab["zero_rate"].iloc[-1]), "discount_factor_max_tenor": float(tab["discount_factor"].iloc[-1]),
         "par_yield_last_whole_year": float(last_int.iloc[-1]) if len(last_int) else None,
         "interpolation": "linear on continuously-compounded zero rates (flat before the first node), Act/365",
         "units_note": "rates are decimals per year; see the units artifact"},
        {"curve_table": tab, "units": _units("curve")})


def _run_bond(p: dict[str, Any], val: date, common: dict[str, Any]) -> EngineResult:
    b = Bond(face=p["face"], coupon_rate=p["coupon_rate"], frequency=p["frequency"],
             issue=_parse_date(p["issue_date"], "issue_date"), maturity=_parse_date(p["maturity_date"], "maturity_date"),
             valuation=val, settlement_days=p["settlement_days"], day_count=p["day_count"], compounding=p["compounding"])
    y_given, c_given = p["yield"] > NOT_GIVEN, p["clean_price"] > 0
    if y_given and c_given:
        raise ValueError("give exactly one of yield or clean_price (not both)")
    if c_given:
        m, basis = bond_metrics(b, clean_price=p["clean_price"]), "clean_price"
    elif y_given:
        m, basis = bond_metrics(b, yield_=p["yield"]), "yield"
    else:
        m, basis = bond_metrics(b, yield_=b.coupon_rate), "neither given: yield set to the coupon rate (par illustration)"
    cf = bond_cashflows(b, m["yield"])
    summary = {**common, "face": b.face, "coupon_rate": b.coupon_rate, "frequency": b.frequency,
               "issue_date": b.issue.isoformat(), "maturity_date": b.maturity.isoformat(),
               "settlement_days": b.settlement_days, "day_count": b.day_count, "compounding": b.compounding,
               "quote_basis": basis, **m, "years_to_maturity_act365": (b.maturity - b.settlement).days / 365.0,
               "cashflow_count": len(cf),
               "cashflow_pv_minus_dirty": float(cf["pv"].sum() - m["dirty_price"] * b.face / 100.0),
               "schedule": "Unadjusted, backward from maturity, NullCalendar",
               "units_note": ("prices per 100 face; durations in years; convexity in years^2; DV01 = price lost per +1bp "
                              "per 100 face; yield a decimal; see the units artifact")}
    return EngineResult(summary, {"cashflows": cf, "price_yield_grid": price_yield_grid(b, m["yield"]),
                                  "units": _units("bond")})


def _run_fx(p: dict[str, Any], val: date, common: dict[str, Any]) -> EngineResult:
    base, quote = str(p["base_currency"]).strip().upper(), str(p["quote_currency"]).strip().upper()
    for c in (base, quote):
        if not (len(c) == 3 and c.isalpha()):
            raise ValueError(f"currency codes must be three letters, got {c!r}")
    if base == quote:
        raise ValueError("base_currency and quote_currency must differ")
    args = (p["base_rate"], p["quote_rate"])
    m = fx_forward(p["spot"], *args, p["tenor_days"], p["rate_convention"], p["day_count"], val)
    days = sorted({int(x) for x in np.linspace(0, p["tenor_days"], 13).round()})
    rows = []
    for d in days:
        if d == 0:
            rows.append({"tenor_days": 0, "year_fraction": 0.0, "forward_rate": p["spot"], "forward_points": 0.0})
            continue
        pt = _fx_point(p["spot"], *args, d, p["rate_convention"], p["day_count"], val)
        rows.append({"tenor_days": d, "year_fraction": pt["year_fraction"], "forward_rate": pt["forward_rate"],
                     "forward_points": pt["forward_rate"] - p["spot"]})
    summary = {**common, "pair": f"{base}/{quote}", "quote_direction": f"{quote} per 1 {base}", "base_currency": base,
               "quote_currency": quote, "base_rate": p["base_rate"], "quote_rate": p["quote_rate"],
               "rate_convention": p["rate_convention"], "day_count": p["day_count"], **m,
               "units_note": (f"spot and forward are {quote} per 1 {base}; forward points = forward - spot; rates are "
                              "decimals per year; see the units artifact")}
    return EngineResult(summary, {"forward_curve": pd.DataFrame(rows).set_index(pd.Index(range(len(rows)), name="point")),
                                  "units": _units("fx_forward", base, quote)})


__all__ = ["SPEC", "run", "Bond", "bond_metrics", "bond_cashflows", "price_yield_grid", "tbill_metrics", "fx_forward",
           "curve_table"]
