"""Causal point-in-time execution-replay backtester for Alpha & HRP strategies (T-152, A01/A02).

Key guarantees:
- Signal generation at month-end ``t0`` reads ONLY prices ``trade_date <= t0`` and
  DuckDB / Shariah / macro rows with ``available_at <= kt(t0)`` (zero future leakage).
- Rebalance orders generated at ``t0`` execute starting on session ``t > t0``
  (``next_close`` by default), never at signal close ``t0``.
- Enforces configurable broker fee profiles (``egxlab.execution.fees`` / statutory EGX),
  adverse slippage (bps), ADV/session volume participation limits, suspension / zero-volume
  refusals with limited carry, integer share lots, and ``T+settlement_sessions`` cash settlement.
- Never silently substitutes nominal returns or zero inflation/FX when CPI, FX, or Gold
  series are missing: reports ``missing_*_months``, availability flags, and explicit warnings.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timezone
from decimal import Decimal, ROUND_FLOOR
from typing import Any, Callable, Sequence

import duckdb
import numpy as np
import pandas as pd
import polars as pl
from skfolio import RiskMeasure
from skfolio.optimization import HierarchicalRiskParity

from egxlab.execution.fee_simulator import order_fee
from egxlab.execution.fees import FlatOrderFee, ScenarioOrderFee, cost_model, get_profile
from egxlab.execution.rules import RuleBook
from egxlab.research.shariah import screen_lake

UTC = timezone.utc
ZERO = Decimal("0")
CENT = Decimal("0.01")


def _d(v: Any) -> Decimal:
    return Decimal(str(v))


def _q2(v: Decimal) -> float:
    return float(v.quantize(CENT))


def resolve_fee_fn(
    fee_profile_id: str | None = None,
    *,
    rt_cost_bps: float | None = None,
) -> tuple[Callable[[str, int, Decimal, date], Decimal], str]:
    """Return ``(fee_fn(side, shares, price, on_date) -> Decimal, resolved_profile_id)``."""
    pid = (fee_profile_id or "").strip()
    if not pid:
        if rt_cost_bps is not None:
            if isinstance(rt_cost_bps, bool) or not math.isfinite(float(rt_cost_bps)) or float(rt_cost_bps) < 0:
                raise ValueError("rt_cost_bps must be a finite non-negative number")
            one_way_rate = _d(rt_cost_bps) / Decimal("20000")

            def _bps_fee(side: str, shares: int, price: Decimal, on_date: date) -> Decimal:
                if shares <= 0 or price <= ZERO:
                    return ZERO
                return (Decimal(shares) * price * one_way_rate).quantize(CENT)

            return _bps_fee, "custom_bps"
        pid = "statutory_t1"

    if pid in ("statutory_t1", "egx-statutory", "statutory"):
        def _stat_fee(side: str, shares: int, price: Decimal, on_date: date) -> Decimal:
            if shares <= 0 or price <= ZERO:
                return ZERO
            notional = (Decimal(shares) * price).quantize(CENT)
            return order_fee(notional, "T1")["TOTAL"].quantize(CENT)

        return _stat_fee, "statutory_t1"

    try:
        profile = get_profile(pid)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Unknown fee_profile_id {pid!r}: {exc}") from exc

    model = cost_model(profile, RuleBook([]))
    if isinstance(model, FlatOrderFee):
        def _flat_fee(side: str, shares: int, price: Decimal, on_date: date) -> Decimal:
            if shares <= 0 or price <= ZERO:
                return ZERO
            return model.costs(side, Decimal(shares), price, on_date).total.quantize(CENT)

        return _flat_fee, profile.profile_id

    if isinstance(model, ScenarioOrderFee):
        def _scen_fee(side: str, shares: int, price: Decimal, on_date: date) -> Decimal:
            if shares <= 0 or price <= ZERO:
                return ZERO
            return model.charge(side, Decimal(shares) * price).quantize(CENT)

        return _scen_fee, profile.profile_id

    raise ValueError(
        f"Fee profile {pid!r} (kind={profile.kind}) requires a configured broker RuleBook; "
        "select 'statutory_t1', 'owner-flat-egp2', or a 'scenario-*' profile."
    )


def _zscore_cs(s: pd.Series) -> pd.Series:
    std = float(s.std(ddof=0)) if s.notna().sum() > 1 else 0.0
    if not math.isfinite(std) or std < 1e-12:
        return pd.Series(0.0, index=s.index)
    return ((s - float(s.mean())) / std).fillna(0.0)


def _cap_sector_weights(weights: pd.Series, sectors: dict[str, str], max_sector_frac: float) -> pd.Series:
    w = weights.clip(lower=0.0).copy()
    tot = float(w.sum())
    if w.empty or tot <= 0.0:
        return w
    w /= tot
    if max_sector_frac >= 0.999:
        return w
    sec_map = pd.Series({i: sectors.get(i) or "Unclassified" for i in w.index})
    n_secs = max(1, int(sec_map.nunique()))
    cap = max(max_sector_frac, (1.0 / n_secs) + 1e-6)
    for _ in range(25):
        sec_sums = w.groupby(sec_map).sum()
        over = sec_sums[sec_sums > cap + 1e-9]
        if over.empty:
            break
        excess = 0.0
        for s_name, s_val in over.items():
            idx = sec_map[sec_map == s_name].index
            w.loc[idx] *= cap / float(s_val)
            excess += float(s_val) - cap
        under_secs = sec_sums[sec_sums < cap - 1e-9].index
        under_idx = sec_map[sec_map.isin(under_secs)].index
        under_sum = float(w.loc[under_idx].sum())
        if under_sum > 0.0 and excess > 0.0:
            w.loc[under_idx] *= (under_sum + excess) / under_sum
        else:
            break
    tot_final = float(w.sum())
    return (w / tot_final) if tot_final > 0.0 else w


def compute_bt_metrics(
    rets: np.ndarray,
    *,
    start_date: pd.Timestamp | date | None,
    end_date: pd.Timestamp | date | None,
    rf_rets: np.ndarray | None = None,
    daily_nav: np.ndarray | None = None,
) -> dict[str, float]:
    """Compute geometric CAGR, annualized vol, excess-return Sharpe, peak-to-trough MDD, Calmar, and total return.

    - Prepends ``1.0`` before drawdown peak scanning (and uses ``daily_nav`` when provided so intra-month drawdowns count).
    - Measures ``years`` from ``start_date`` to ``end_date`` (including Period 1!).
    - Subtracts matching ``rf_rets`` before computing Sharpe (annualized excess return / annualized excess vol).
    """
    if len(rets) == 0:
        return {
            "cagr_pct": 0.0,
            "ann_vol_pct": 0.0,
            "sharpe": 0.0,
            "max_dd_pct": 0.0,
            "calmar": 0.0,
            "total_return_pct": 0.0,
        }
    clean = np.asarray(rets, dtype=float)
    eq = np.cumprod(1.0 + clean)
    if start_date is not None and end_date is not None:
        sd = pd.Timestamp(start_date)
        ed = pd.Timestamp(end_date)
        years = max(len(clean) / 12.0 if (ed - sd).days <= 0 else (ed - sd).days / 365.25, 1.0 / 252.0)
    else:
        years = max(len(clean) / 12.0, 1.0 / 12.0)

    tot = float(eq[-1] - 1.0)
    cagr = (float(eq[-1]) ** (1.0 / years) - 1.0) * 100.0 if eq[-1] > 0 else -100.0
    ann_vol = float(np.std(clean, ddof=1) * math.sqrt(12.0) * 100.0) if len(clean) > 1 else 0.0

    if rf_rets is not None and len(rf_rets) == len(clean):
        excess = clean - np.asarray(rf_rets, dtype=float)
    else:
        excess = clean
    ex_vol = float(np.std(excess, ddof=1) * math.sqrt(12.0) * 100.0) if len(excess) > 1 else ann_vol
    ann_ex_ret = float(np.mean(excess) * 12.0 * 100.0)
    sharpe = (ann_ex_ret / ex_vol) if ex_vol > 1e-6 else 0.0

    dd_path = np.asarray(daily_nav, dtype=float) if (daily_nav is not None and len(daily_nav) > 0) else eq
    eq_with_base = np.concatenate(([1.0], dd_path / float(dd_path[0]))) if (daily_nav is not None and len(daily_nav) > 0 and dd_path[0] > 0) else np.concatenate(([1.0], eq))
    peaks = np.maximum.accumulate(eq_with_base)
    mdd = float(np.min((eq_with_base / peaks) - 1.0) * 100.0)
    calmar = (cagr / abs(mdd)) if mdd < -1e-6 else 0.0
    return {
        "cagr_pct": round(cagr, 2),
        "ann_vol_pct": round(ann_vol, 2),
        "sharpe": round(sharpe, 2),
        "max_dd_pct": round(mdd, 2),
        "calmar": round(calmar, 2),
        "total_return_pct": round(tot * 100.0, 2),
    }


def _kt_for_day(d: date, cap_kt: datetime | None) -> datetime:
    kt = datetime.combine(d, time(23, 59, 59), tzinfo=UTC)
    return min(kt, cap_kt) if cap_kt is not None else kt


def _pit_macro_value(
    mac_rows: pd.DataFrame,
    series_id: str,
    as_of_day: date,
    kt: datetime,
    *,
    max_age_days: int | None = None,
) -> float | None:
    """Strict PIT lookup: latest revision with available_at <= kt for latest period_date <= as_of_day."""
    if mac_rows.empty:
        return None
    sub = mac_rows[
        (mac_rows["series_id"] == series_id)
        & (mac_rows["period_dt"] <= as_of_day)
        & (mac_rows["avail_dt"] <= kt)
    ]
    if sub.empty:
        return None
    row = sub.sort_values(["period_dt", "avail_dt"]).iloc[-1]
    if max_age_days is not None and (as_of_day - row["period_dt"]).days > max_age_days:
        return None
    val = row["val"]
    return float(val) if pd.notna(val) else None


@dataclass
class ReplayCurveRow:
    date: str
    strat_nom: float
    bm_nom: float
    strat_real: float
    strat_usd: float
    bm_usd: float
    dd_usd_pct: float
    eq_weight: float


@dataclass
class ReplayAnnualRow:
    year: int
    months: int
    strat_nom_pct: float
    bm_nom_pct: float
    strat_real_pct: float
    strat_usd_pct: float
    bm_usd_pct: float
    alpha_usd_pct: float
    pct_hedged: float
    real_complete: bool = True
    usd_complete: bool = True


@dataclass
class ReplayBacktestOutput:
    start_date: str
    end_date: str
    months: int
    avg_monthly_turnover_pct: float
    pct_months_hedged: float
    nominal: dict[str, float]
    real: dict[str, float]
    usd: dict[str, float]
    benchmark_usd: dict[str, float]
    curve: list[ReplayCurveRow] = field(default_factory=list)
    annual_returns: list[ReplayAnnualRow] = field(default_factory=list)
    fee_profile_id: str = "statutory_t1"
    slippage_bps: float = 0.0
    max_adv_participation_pct: float = 10.0
    settlement_sessions: int = 2
    fill_basis: str = "next_close"
    total_fees_egp: float = 0.0
    unfilled_orders_count: int = 0
    liquidity_capped_orders_count: int = 0
    real_data_available: bool = True
    usd_data_available: bool = True
    gold_data_available: bool = True
    tbill_data_available: bool = True
    missing_cpi_months: int = 0
    missing_fx_months: int = 0
    missing_gold_months: int = 0
    missing_tbill_months: int = 0
    data_quality_warnings: list[str] = field(default_factory=list)


def share_break_flag(columns: Sequence[str]) -> pl.Expr:
    """True on the first return after a share count changed by an unknown factor (bonus, rights or split without a ratio)."""
    return (pl.col("flags").fill_null("").str.contains("ACTION_CONFLICT:SPLIT", literal=True) if "flags" in columns else pl.lit(False)).alias("share_break")


def rolling_since_break(px: pd.DataFrame, share_break: pd.DataFrame, window: int, min_periods: int, stat: str) -> pd.DataFrame:
    """Rolling ``stat`` of ``px`` that restarts at every share break: prices on its two sides do not compare."""
    out = getattr(px.rolling(window, min_periods=min_periods), stat)()
    for isin in share_break.columns[share_break.any()]:
        parts = px[isin].groupby(share_break[isin].cumsum())
        out[isin] = parts.transform(lambda s: getattr(s.rolling(window, min_periods=min_periods), stat)())
    return out


def run_causal_alpha_replay(
    *,
    con: duckdb.DuckDBPyConnection,
    bars_df: pl.DataFrame,
    sort: str = "mf_hrp",
    top_n: int = 30,
    min_adv_egp: float = 500_000.0,
    max_sector_pct: float = 30.0,
    shariah_only: bool = False,
    hedge_mode: str = "sma10_50_50",
    rt_cost_bps: float | None = 100.0,
    fee_profile_id: str | None = None,
    slippage_bps: float = 0.0,
    max_adv_participation_pct: float = 10.0,
    capital_egp: float = 1_000_000.0,
    settlement_sessions: int = 2,
    fill_basis: str = "next_close",
    start_date: date | None = None,
    end_date: date | None = None,
    knowledge_ts: datetime | None = None,
    exclude_tickers: Sequence[str] = (),
    tv_map: dict[str, dict[str, Any]] | None = None,
    tv_fetched_at: datetime | None = None,
    sectors: dict[str, str] | None = None,
    shariah_proxy_fn: Callable[[dict[str, Any]], tuple[str, float | None, float | None]] | None = None,
) -> ReplayBacktestOutput:
    """Execute a strictly causal, T+settlement execution-replay backtest over lakehouse snapshots."""
    for pname, pval in (
        ("min_adv_egp", min_adv_egp),
        ("max_sector_pct", max_sector_pct),
        ("slippage_bps", slippage_bps),
        ("max_adv_participation_pct", max_adv_participation_pct),
        ("capital_egp", capital_egp),
    ):
        if isinstance(pval, bool) or not math.isfinite(float(pval)):
            raise ValueError(f"{pname} must be a finite number")
    if rt_cost_bps is not None and (isinstance(rt_cost_bps, bool) or not math.isfinite(float(rt_cost_bps))):
        raise ValueError("rt_cost_bps must be a finite number")
    if not 0.0 < max_adv_participation_pct <= 100.0:
        raise ValueError("max_adv_participation_pct must be in (0, 100]")
    if settlement_sessions < 0:
        raise ValueError("settlement_sessions must be >= 0")
    if slippage_bps < 0:
        raise ValueError("slippage_bps must be >= 0")
    if capital_egp <= 0:
        raise ValueError("capital_egp must be > 0")
    if fill_basis not in ("next_close", "next_open"):
        raise ValueError("fill_basis must be 'next_close' or 'next_open'")

    fee_fn, resolved_profile = resolve_fee_fn(fee_profile_id, rt_cost_bps=rt_cost_bps if not fee_profile_id else None)
    excl_set = {str(t).strip().upper() for t in exclude_tickers if str(t).strip()}

    bar_end_limit = end_date
    if knowledge_ts is not None:
        kt_d = knowledge_ts.date()
        bar_end_limit = min(bar_end_limit, kt_d) if bar_end_limit is not None else kt_d
    if bar_end_limit is not None:
        bars_df = bars_df.filter(pl.col("trade_date") <= bar_end_limit)
    if knowledge_ts is not None:
        try:
            avail_pairs = con.execute(
                "SELECT DISTINCT isin, CAST(trade_date AS DATE) AS trade_date FROM bars_raw WHERE available_at <= ?",
                [knowledge_ts],
            ).pl()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"strict PIT bars_raw filter failed: {exc}") from exc
        if not avail_pairs.is_empty():
            bars_df = bars_df.join(avail_pairs.with_columns(pl.col("trade_date").cast(pl.Date)), on=["isin", "trade_date"], how="semi")
        else:
            bars_df = bars_df.head(0)

    pdf = bars_df.to_pandas()
    if pdf.empty:
        empty_m = compute_bt_metrics(np.array([]), start_date=None, end_date=None)
        return ReplayBacktestOutput(
            start_date="", end_date="", months=0, avg_monthly_turnover_pct=0.0, pct_months_hedged=0.0,
            nominal=empty_m, real=empty_m, usd=empty_m, benchmark_usd=empty_m,
            fee_profile_id=resolved_profile, slippage_bps=float(slippage_bps),
            max_adv_participation_pct=float(max_adv_participation_pct),
            settlement_sessions=int(settlement_sessions), fill_basis=fill_basis,
        )

    pdf["trade_date"] = pd.to_datetime(pdf["trade_date"])
    r_nom = pdf.pivot(index="trade_date", columns="isin", values="r_nom").sort_index()
    close = pdf.pivot(index="trade_date", columns="isin", values="close").sort_index()
    vol = pdf.pivot(index="trade_date", columns="isin", values="volume").sort_index()
    val = pdf.pivot(index="trade_date", columns="isin", values="val_traded").sort_index()
    open_px = pdf.pivot(index="trade_date", columns="isin", values="open").sort_index() if "open" in pdf.columns else close
    split_f = (
        pdf.pivot(index="trade_date", columns="isin", values="split_factor").sort_index()
        if "split_factor" in pdf.columns
        else pd.DataFrame(1.0, index=close.index, columns=close.columns)
    )
    sf_clean = split_f.fillna(1.0).where(lambda x: x > 0.0, 1.0)
    div_ps = (
        pdf.pivot(index="trade_date", columns="isin", values="dividend").sort_index().fillna(0.0)
        if "dividend" in pdf.columns
        else pd.DataFrame(0.0, index=close.index, columns=close.columns)
    )
    cum_sf = sf_clean.cumprod(axis=0)
    fwd_adj = close * cum_sf

    dates = r_nom.index

    eff_cap_kt = knowledge_ts if knowledge_ts is not None else _kt_for_day(pd.Timestamp(dates.max()).date(), None)
    sec_all = con.execute(
        "SELECT isin, ticker, status, first_trade_date, last_trade_date, available_at, recorded_at "
        "FROM securities WHERE available_at <= ?",
        [eff_cap_kt],
    ).df()
    if not sec_all.empty:
        sec_all["avail_dt"] = pd.to_datetime(sec_all["available_at"], utc=True)
        sec_all["rec_dt"] = pd.to_datetime(sec_all["recorded_at"], utc=True)

    mac_all = con.execute(
        "SELECT series_id, period_date, CAST(value AS DOUBLE) AS val, available_at "
        "FROM macro_series "
        "WHERE series_id IN ('EG.TBILL.YIELD.MONTHLY','EG.GOLD21K.EGP_GRAM_PARITY','EG.CPI.INDEX','EG.USDEGP.DAILY') "
        "AND available_at <= ?",
        [eff_cap_kt],
    ).df()
    if not mac_all.empty:
        mac_all["period_dt"] = pd.to_datetime(mac_all["period_date"]).dt.date
        mac_all["avail_dt"] = pd.to_datetime(mac_all["available_at"], utc=True)

    has_fund_table = False
    fund_all = pd.DataFrame()
    snap_shares_all = pd.DataFrame()
    divs_all = pd.DataFrame()
    try:
        tbls = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        has_fund_table = "fundamentals" in tbls
        if shariah_only and has_fund_table:
            fcols = {r[0] for r in con.execute("DESCRIBE fundamentals").fetchall()}
            if "line_item" in fcols:
                fund_all = con.execute(
                    "SELECT * FROM fundamentals WHERE available_at <= ? AND isin IS NOT NULL AND period_type = 'FY' "
                    "AND check_status NOT IN ('IDENTITY_FAILED', 'PERIOD_IDENTITY_FAILED')",
                    [eff_cap_kt],
                ).df()
            else:
                fund_all = con.execute("SELECT * FROM fundamentals WHERE available_at <= ?", [eff_cap_kt]).df()
            if not fund_all.empty:
                fund_all["avail_dt"] = pd.to_datetime(fund_all["available_at"], utc=True)
                if "fundamentals_snapshot" in tbls:
                    snap_shares_all = con.execute(
                        "SELECT isin, value, unit, as_of_date, available_at FROM fundamentals_snapshot "
                        "WHERE field='shares_outstanding' AND available_at <= ?",
                        [eff_cap_kt],
                    ).df()
                    if not snap_shares_all.empty:
                        snap_shares_all["avail_dt"] = pd.to_datetime(snap_shares_all["available_at"], utc=True)
                if "corporate_actions" in tbls:
                    divs_all = con.execute(
                        "SELECT isin, ex_date, cash_amount, available_at FROM corporate_actions "
                        "WHERE kind='DIVIDEND' AND available_at <= ?",
                        [eff_cap_kt],
                    ).df()
                    if not divs_all.empty:
                        divs_all["avail_dt"] = pd.to_datetime(divs_all["available_at"], utc=True)
    except Exception:  # noqa: BLE001
        has_fund_table = False

    # Fixed causal rolling window constants — never parameterized by global series length (prefix-invariant)
    share_break = (pdf.pivot(index="trade_date", columns="isin", values="share_break").reindex_like(fwd_adj).eq(True)
                   if "share_break" in pdf.columns else fwd_adj.notna() & False)
    log_r = np.log1p(r_nom)
    mom_12_1 = np.expm1(
        log_r.rolling(252, min_periods=20).sum()
        - log_r.rolling(21, min_periods=5).sum()
    )
    high_52w = fwd_adj / rolling_since_break(fwd_adj, share_break, 252, 20, "max")
    vol_60 = r_nom.rolling(60, min_periods=10).std()
    down_r = r_nom.where(r_nom < 0, 0.0)
    down_vol_60 = np.sqrt((down_r ** 2).rolling(60, min_periods=10).mean())
    sma_126 = rolling_since_break(fwd_adj, share_break, 126, 20, "mean") / cum_sf
    med_val_60 = val.rolling(60, min_periods=5).median()
    obs_count_60 = r_nom.notna().rolling(60).sum()

    month_ends = pd.Series(dates, index=dates).groupby(dates.to_period("M")).last().tolist()
    if start_date is not None:
        sd_ts = pd.Timestamp(start_date)
        pre_ends = [d for d in month_ends if d < sd_ts]
        filtered_ends = [d for d in month_ends if d >= sd_ts]
    else:
        pre_ends = []
        post_2012 = [d for d in month_ends if d >= pd.Timestamp("2012-01-01")]
        if len(post_2012) >= 6:
            pre_ends = [d for d in month_ends if d < pd.Timestamp("2012-01-01")]
            filtered_ends = post_2012
        else:
            filtered_ends = month_ends
    reb_dates = filtered_ends[:-1]

    min_obs_req = 20
    max_sec_frac = float(max_sector_pct) / 100.0
    adv_frac = Decimal(str(max_adv_participation_pct)) / Decimal("100")
    slip_frac = Decimal(str(slippage_bps)) / Decimal("10000")

    date_to_idx = {d: i for i, d in enumerate(dates)}

    # Ledger state for execution replay
    cash_settled = _d(capital_egp)
    unsettled: dict[int, Decimal] = {}
    positions: dict[str, int] = {}
    last_known_px: dict[str, Decimal] = {}
    tbill_bal = ZERO
    gold_bal = ZERO
    bm_cum = [1.0]

    rec_dates: list[pd.Timestamp] = []
    strat_nom_l: list[float] = []
    strat_real_l: list[float] = []
    strat_usd_l: list[float] = []
    bm_nom_l: list[float] = []
    bm_usd_l: list[float] = []
    rf_nom_l: list[float] = []
    rf_real_l: list[float] = []
    rf_usd_l: list[float] = []
    cpi_ok_l: list[bool] = []
    fx_ok_l: list[bool] = []
    to_l: list[float] = []
    eq_w_l: list[float] = []
    daily_nav_usd_l: list[float] = []
    daily_nav_nom_l: list[float] = []

    total_fees_egp = ZERO
    unfilled_orders = 0
    liquidity_capped_orders = 0
    missing_cpi_months = 0
    missing_fx_months = 0
    missing_gold_months = 0
    missing_tbill_months = 0
    unexplained_jumps = 0
    warnings: list[str] = []

    first_t0: pd.Timestamp | None = None
    max_carry_sessions = 5

    def _resolve_pit_universe(t0_day: date, kt: datetime) -> tuple[set[str], dict[str, str], set[str]]:
        allowed: set[str] = set()
        sec_map: dict[str, str] = {}
        sh_pass: set[str] = set()

        tkr_by_isin: dict[str, str] = {}
        delisted: set[str] = set()
        has_sec_at_kt = False
        if not sec_all.empty:
            s_sub = sec_all[sec_all["avail_dt"] <= kt]
            if not s_sub.empty:
                has_sec_at_kt = True
                s_latest = s_sub.sort_values(["avail_dt", "rec_dt"]).groupby("isin", as_index=False).last()
                for _, row in s_latest.iterrows():
                    isin = str(row["isin"])
                    tkr_by_isin[isin] = str(row["ticker"] or isin)
                    ftd = row.get("first_trade_date")
                    ltd = row.get("last_trade_date")
                    st_u = str(row.get("status") or "").upper()
                    if pd.notna(ftd) and pd.Timestamp(ftd).date() > t0_day:
                        delisted.add(isin)
                    if st_u in ("DELISTED", "INACTIVE") and pd.notna(ltd) and pd.Timestamp(ltd).date() < t0_day:
                        delisted.add(isin)

        # TradingView map ONLY if its snapshot knowledge timestamp <= kt (zero look-ahead!)
        use_tv = bool(tv_map) and (tv_fetched_at is not None and tv_fetched_at <= kt)
        sec_hint_map: dict[str, str] = {}
        for isin in r_nom.columns:
            tkr = tkr_by_isin.get(isin, isin)
            if sectors and (isin in sectors or tkr.upper() in sectors):
                sec_hint_map[isin] = str(sectors.get(isin) or sectors.get(tkr.upper()) or "Unclassified")
            elif use_tv and tv_map is not None and (tv_s := tv_map.get(tkr.upper(), {}).get("sector")):
                sec_hint_map[isin] = str(tv_s)

        sh_lake_status: dict[str, str] = {}
        if shariah_only and has_fund_table and not fund_all.empty:
            f_sub = fund_all[fund_all["avail_dt"] <= kt]
            if not f_sub.empty:
                from egxlab.research.shariah import ShariahRule, screen_isin

                if "line_item" in f_sub.columns:
                    date_col = "fiscal_period_end" if "fiscal_period_end" in f_sub.columns else "as_of_date"
                    f_sub = f_sub.sort_values(["avail_dt"]).groupby(["isin", "line_item", date_col], as_index=False).last()
                else:
                    f_sub = f_sub.sort_values(["avail_dt"]).groupby(["isin", "field", "as_of_date"], as_index=False).last()
                    f_sub = f_sub.rename(columns={"field": "line_item"})
                if "fiscal_period_end" not in f_sub.columns and "as_of_date" in f_sub.columns:
                    f_sub["fiscal_period_end"] = f_sub["as_of_date"]
                if "currency" not in f_sub.columns:
                    f_sub["currency"] = "EGP"
                sn_sub = snap_shares_all[snap_shares_all["avail_dt"] <= kt] if not snap_shares_all.empty else snap_shares_all
                dv_sub = divs_all[divs_all["avail_dt"] <= kt] if not divs_all.empty else divs_all
                rule_obj = ShariahRule()
                for isin_c in f_sub["isin"].unique():
                    isin_s = str(isin_c)
                    if isin_s not in r_nom.columns:
                        continue
                    c_ts = pd.Timestamp(t0_day)
                    px_val = close.at[c_ts, isin_s] if (c_ts in close.index and isin_s in close.columns) else np.nan
                    c_dict = (
                        {"value": Decimal(str(float(px_val))), "trade_date": str(t0_day), "tier": "B"}
                        if pd.notna(px_val) and float(px_val) > 0
                        else None
                    )
                    sh_cands = []
                    if not sn_sub.empty:
                        for sr in sn_sub[sn_sub["isin"] == isin_s].itertuples():
                            if str(sr.unit) == "shares" and pd.Timestamp(sr.as_of_date).date() <= t0_day:
                                sh_cands.append({"value": Decimal(str(sr.value)), "available_at": sr.available_at, "source": "snapshot"})
                    sh_best = max(sh_cands, key=lambda x: x["available_at"]) if sh_cands else None
                    div_best = None
                    if not dv_sub.empty:
                        d_m = dv_sub[dv_sub["isin"] == isin_s].sort_values("ex_date")
                        if not d_m.empty:
                            dr = d_m.iloc[-1]
                            div_best = {"value": Decimal(str(dr["cash_amount"])), "ex_date": str(pd.Timestamp(dr["ex_date"]).date()), "available_at": dr["available_at"]}
                    res_s = screen_isin(
                        isin_s, tkr_by_isin.get(isin_s, isin_s), kt, f_sub[f_sub["isin"] == isin_s],
                        close=c_dict, shares=sh_best, sector=sec_hint_map.get(isin_s),
                        dividend=div_best, rule=rule_obj,
                    )
                    sh_lake_status[isin_s] = str(res_s["status"])

        for isin in r_nom.columns:
            if isin in delisted:
                continue
            if has_sec_at_kt and isin not in tkr_by_isin:
                continue
            tkr = tkr_by_isin.get(isin, isin)
            if tkr.upper() in excl_set or isin.upper() in excl_set:
                continue
            allowed.add(isin)
            sec_map[isin] = sec_hint_map.get(isin, "Unclassified")
            lake_st = sh_lake_status.get(isin)
            if lake_st == "COMPLIANT":
                sh_pass.add(isin)
            elif lake_st == "NON_COMPLIANT":
                continue
            elif use_tv and tv_map is not None:
                tv_r = tv_map.get(tkr.upper(), {})
                if shariah_proxy_fn is not None and shariah_proxy_fn(tv_r)[0] == "PASS":
                    sh_pass.add(isin)
        return allowed, sec_map, sh_pass

    # Warm benchmark cumulative index across pre-start_date months (if any) so Month 1 regime filter has SMA10 history
    if pre_ends and filtered_ends:
        warm_chain = [*pre_ends[-10:], filtered_ends[0]]
        for wa, wb in zip(warm_chain[:-1], warm_chain[1:]):
            w_day = pd.Timestamp(wa).date()
            w_kt = _kt_for_day(w_day, knowledge_ts)
            w_allowed, _, _ = _resolve_pit_universe(w_day, w_kt)
            w_elig = (
                r_nom.columns.isin(w_allowed)
                & (obs_count_60.loc[wa] >= min_obs_req)
                & (close.loc[wa] >= 0.25)
                & (med_val_60.loc[wa] >= float(min_adv_egp))
                & r_nom.loc[wa].notna()
                & high_52w.loc[wa].notna()
                & vol_60.loc[wa].notna()
            )
            w_top = med_val_60.loc[wa].where(w_elig).dropna().nlargest(75).index
            if len(w_top) == 0:
                bm_cum.append(bm_cum[-1])
            else:
                w_win = (dates > wa) & (dates <= wb)
                w_r = r_nom.loc[w_win, w_top].fillna(0.0)
                w_m = float(((1.0 + w_r).prod(axis=0) - 1.0).mean())
                bm_cum.append(bm_cum[-1] * (1.0 + w_m))

    def _portfolio_nav(s_ts: pd.Timestamp) -> Decimal:
        nonlocal tbill_bal, gold_bal
        eq_mv = ZERO
        for isin, sh in positions.items():
            if sh <= 0:
                continue
            c_val = close.at[s_ts, isin] if isin in close.columns else np.nan
            px_d = _d(c_val) if pd.notna(c_val) and float(c_val) > 0 else last_known_px.get(isin, ZERO)
            if pd.notna(c_val) and float(c_val) > 0:
                last_known_px[isin] = _d(c_val)
            eq_mv += Decimal(sh) * px_d
        return cash_settled + sum(unsettled.values(), ZERO) + tbill_bal + gold_bal + eq_mv

    def _apply_corporate_actions(s_ts: pd.Timestamp) -> None:
        """Held shares follow splits and earn dividends on the first bar on or after the ex-date, before any order.
        The benchmark's returns include both. shortcut: the dividend is spendable on the ex-date, not on its later payment date."""
        nonlocal cash_settled, unexplained_jumps
        for isin in list(positions):
            c_val = close.at[s_ts, isin]
            if pd.isna(c_val) or float(c_val) <= 0:
                continue
            factor, div = float(sf_clean.at[s_ts, isin]), float(div_ps.at[s_ts, isin])
            r_t = r_nom.at[s_ts, isin]
            if factor != 1.0 and div > 0.0 and not pd.isna(r_t):
                # The feed sums the dividends; the recorded return knows which ones came before the split, per old share.
                prev_c = close[isin].loc[:s_ts].dropna().iloc[-2]
                per_old = max(0.0, float(prev_c) * (1.0 + float(r_t)) - float(c_val) * factor)
                cash_settled += (Decimal(positions[isin]) * _d(per_old)).quantize(CENT)
                div = 0.0
            if factor != 1.0:
                new_sh = Decimal(positions[isin]) * _d(factor)
                whole = int(new_sh.to_integral_value(rounding=ROUND_FLOOR))
                cash_settled += ((new_sh - whole) * _d(c_val)).quantize(CENT)       # fraction paid out at the close
                positions[isin] = whole
            if div > 0.0:
                cash_settled += (Decimal(positions[isin]) * _d(div)).quantize(CENT)
            if pd.isna(r_nom.at[s_ts, isin]):
                unexplained_jumps += 1
            if positions[isin] <= 0:
                positions.pop(isin)

    for i, t0 in enumerate(reb_dates):
        t1 = reb_dates[i + 1] if i + 1 < len(reb_dates) else dates.max()
        if t1 <= t0:
            continue
        t0_day = pd.Timestamp(t0).date()
        t1_day = pd.Timestamp(t1).date()
        kt_t0 = _kt_for_day(t0_day, knowledge_ts)
        kt_t1 = _kt_for_day(t1_day, knowledge_ts)

        allowed_isins, sectors_map, shariah_pass_isins = _resolve_pit_universe(t0_day, kt_t0)

        elig = (
            r_nom.columns.isin(allowed_isins)
            & (obs_count_60.loc[t0] >= min_obs_req)
            & (close.loc[t0] >= 0.25)
            & (med_val_60.loc[t0] >= float(min_adv_egp))
            & r_nom.loc[t0].notna()
            & high_52w.loc[t0].notna()
            & vol_60.loc[t0].notna()
        )
        top75 = med_val_60.loc[t0].where(elig).dropna().nlargest(75).index
        if len(top75) == 0:
            for s_ts in dates[(dates > t0) & (dates <= t1)]:
                _apply_corporate_actions(s_ts)
            continue

        if first_t0 is None:
            first_t0 = t0
            daily_nav_nom_l.append(float(capital_egp))
            fx_init = _pit_macro_value(mac_all, "EG.USDEGP.DAILY", t0_day, kt_t0, max_age_days=21)
            if fx_init is not None and fx_init > 0:
                daily_nav_usd_l.append(float(capital_egp) / fx_init)

        pool = [isin for isin in top75 if (not shariah_only or isin in shariah_pass_isins)]

        # Benchmark forward monthly return over (t0, t1] computed strictly from t0's top75
        win = (dates > t0) & (dates <= t1)
        bm_r = r_nom.loc[win, top75].fillna(0.0)
        bm_nom_m = float(((1.0 + bm_r).prod(axis=0) - 1.0).mean())

        bm_above = (bm_cum[-1] >= float(np.mean(bm_cum[-10:]))) if len(bm_cum) >= 10 else True
        breadth = float((close.loc[t0, top75] > sma_126.loc[t0, top75]).mean())
        bm_cum.append(bm_cum[-1] * (1.0 + bm_nom_m))

        eq_w = 1.0
        if hedge_mode == "sma10_50_50" and not bm_above:
            eq_w = 0.0
        elif hedge_mode == "breadth50_tbill" and breadth < 0.50:
            eq_w = 0.0
        elif not pool:
            eq_w = 0.0

        # Compute target weights at signal t0
        w_target = pd.Series(0.0, index=r_nom.columns)
        if eq_w > 0.0 and pool:
            z_m = _zscore_cs(mom_12_1.loc[t0, pool])
            z_h = _zscore_cs(high_52w.loc[t0, pool])
            z_v = _zscore_cs(-vol_60.loc[t0, pool])
            z_dv = _zscore_cs(-down_vol_60.loc[t0, pool])
            sc = (0.45 * z_m + 0.30 * z_h + 0.25 * z_v) if sort == "mf_hrp" else (0.50 * z_h + 0.50 * z_dv)
            picks = sc.dropna().nlargest(min(top_n, len(sc))).index
            if len(picks) > 0:
                hist = r_nom.loc[:t0, picks].tail(126).fillna(0.0)
                nz = hist.columns[hist.std() > 1e-6]
                if len(nz) >= 3:
                    try:
                        hrp = HierarchicalRiskParity(risk_measure=RiskMeasure.VARIANCE)
                        hrp.fit(hist[nz].to_numpy())
                        w_sub = pd.Series(hrp.weights_, index=nz).clip(lower=0.0).reindex(picks).fillna(0.0)
                        w_sub /= float(w_sub.sum()) if float(w_sub.sum()) > 0 else 1.0
                    except Exception:  # noqa: BLE001
                        inv = (1.0 / vol_60.loc[t0, picks].clip(lower=1e-4)).fillna(1.0)
                        w_sub = inv / float(inv.sum())
                else:
                    inv = (1.0 / vol_60.loc[t0, picks].clip(lower=1e-4)).fillna(1.0)
                    w_sub = inv / float(inv.sum())
                w_sub = _cap_sector_weights(w_sub, sectors_map, max_sec_frac)
                w_target.loc[w_sub.index] = w_sub.values * eq_w

        # Liquidate/reinvest hedges at start of execution window if switching modes
        start_nav = _portfolio_nav(t0)
        if eq_w > 0.0 and (tbill_bal > ZERO or gold_bal > ZERO):
            # Move defensive hedge capital back into settled cash to fund equity purchases (less switch fee if applicable)
            hedge_cash = tbill_bal + gold_bal
            sw_fee = fee_fn("SELL", 1, hedge_cash, dates[date_to_idx[t0] + 1].date() if date_to_idx[t0] + 1 < len(dates) else t1_day) if hedge_cash > ZERO else ZERO
            # Keep flat per-order or bps switch fee reasonable and bounded by balance
            sw_fee = min(hedge_cash, sw_fee)
            total_fees_egp += sw_fee
            cash_settled += hedge_cash - sw_fee
            tbill_bal = ZERO
            gold_bal = ZERO

        # Plan order target notionals relative to start_nav at t0; shares execute on session(s) s > t0!
        # Use signal close t0 as indicative reference only for sizing target shares once executed at s > t0,
        # OR determine target_notional = start_nav * w_target[isin] and size shares at session s fill price!
        desired_notional: dict[str, Decimal] = {}
        active_isins = set(positions.keys()) | set(w_target[w_target > 0].index)
        for isin in sorted(active_isins):
            tgt_val = start_nav * _d(float(w_target.get(isin, 0.0)))
            desired_notional[isin] = tgt_val

        win_dates = dates[win]
        traded_notional_period = ZERO
        # Only place BUY targets for ISINs whose target notional exceeds current held value at t0
        pending_buy_notional: dict[str, Decimal] = {}
        for isin, tgt in desired_notional.items():
            if tgt <= ZERO:
                continue
            c_t0 = close.at[t0, isin] if isin in close.columns else np.nan
            px_t0 = _d(c_t0) if pd.notna(c_t0) and float(c_t0) > 0 else last_known_px.get(isin, ZERO)
            held_t0_val = Decimal(positions.get(isin, 0)) * px_t0
            if tgt > held_t0_val:
                pending_buy_notional[isin] = tgt
        pending_sell_done: set[str] = set()
        attempts_left = {isin: max_carry_sessions for isin in active_isins}
        hedge_entry_day: date | None = t0_day if (tbill_bal > ZERO or gold_bal > ZERO) else None
        pending_sell_unfilled: set[str] = set()

        t0_tb_rate = _pit_macro_value(mac_all, "EG.TBILL.YIELD.MONTHLY", t0_day, kt_t0, max_age_days=184)
        g_entry_cached: dict[date, float | None] = {}

        def _accrued_hedge_mtm(cur_day: date) -> tuple[Decimal, Decimal]:
            if tbill_bal <= ZERO and gold_bal <= ZERO:
                return ZERO, ZERO
            h_start = hedge_entry_day or t0_day
            h_days = max(0, (cur_day - h_start).days)
            tb_m = tbill_bal
            if tbill_bal > ZERO and t0_tb_rate is not None and h_days > 0:
                tb_m = (tbill_bal * _d((1.0 + t0_tb_rate) ** (h_days / 365.0))).quantize(CENT)
            g_m = gold_bal
            if gold_bal > ZERO and h_days > 0:
                g_h0 = g_entry_cached.get(h_start)
                if h_start not in g_entry_cached:
                    g_h0 = _pit_macro_value(mac_all, "EG.GOLD21K.EGP_GRAM_PARITY", h_start, _kt_for_day(h_start, knowledge_ts), max_age_days=21)
                    g_entry_cached[h_start] = g_h0
                g_now = _pit_macro_value(mac_all, "EG.GOLD21K.EGP_GRAM_PARITY", cur_day, _kt_for_day(cur_day, knowledge_ts), max_age_days=21)
                if g_h0 is not None and g_h0 > 0 and g_now is not None:
                    g_m = (gold_bal * _d(g_now / g_h0)).quantize(CENT)
            return tb_m, g_m

        ord_sell_cum_sh: dict[str, int] = {}
        ord_sell_paid_fee: dict[str, Decimal] = {}
        ord_buy_cum_sh: dict[str, int] = {}
        ord_buy_paid_fee: dict[str, Decimal] = {}

        for s_ts in win_dates:
            s_idx = date_to_idx[s_ts]
            s_day = pd.Timestamp(s_ts).date()

            # 1. Settle any sell proceeds whose settlement session <= s_idx
            settled_keys = [k for k in unsettled if k <= s_idx]
            for k in settled_keys:
                cash_settled += unsettled.pop(k)

            held_before = dict(positions)
            _apply_corporate_actions(s_ts)
            for filled in (ord_sell_cum_sh, ord_buy_cum_sh):            # part-filled orders continue in new shares
                for isin in filled:
                    if held_before.get(isin):
                        filled[isin] = int(filled[isin] * float(sf_clean.at[s_ts, isin]))

            # 2. Execute SELL / trim orders first on session s (t > t0)
            for isin in list(positions.keys()):
                held_sh = positions.get(isin, 0)
                if held_sh <= 0 or isin in pending_sell_done:
                    continue
                tgt_val = desired_notional.get(isin, ZERO)
                if fill_basis == "next_open" and isin in open_px.columns:
                    op_v = open_px.at[s_ts, isin]
                    raw_px_f = op_v if (pd.notna(op_v) and float(op_v) > 0) else (close.at[s_ts, isin] if isin in close.columns else np.nan)
                else:
                    raw_px_f = close.at[s_ts, isin] if isin in close.columns else np.nan
                vol_f = vol.at[s_ts, isin] if isin in vol.columns else np.nan
                val_f = val.at[s_ts, isin] if isin in val.columns else np.nan
                if pd.isna(raw_px_f) or float(raw_px_f) <= 0 or pd.isna(vol_f) or float(vol_f) <= 0:
                    pending_sell_unfilled.add(isin)
                    attempts_left[isin] = attempts_left.get(isin, 1) - 1
                    continue

                sell_px = (_d(raw_px_f) * (Decimal("1") - slip_frac)).quantize(Decimal("0.0001"))
                if sell_px <= ZERO:
                    continue
                tgt_sh = int((tgt_val / sell_px).to_integral_value(rounding=ROUND_FLOOR)) if tgt_val > ZERO else 0
                want_sell = max(0, held_sh - tgt_sh)
                if want_sell <= 0:
                    pending_sell_unfilled.discard(isin)
                    pending_sell_done.add(isin)
                    continue

                cap_egp = _d(val_f) * adv_frac if pd.notna(val_f) and float(val_f) > 0 else ZERO
                max_sh = int((cap_egp / sell_px).to_integral_value(rounding=ROUND_FLOOR)) if cap_egp > ZERO else 0
                if want_sell > max_sh:
                    liquidity_capped_orders += 1
                    fill_sh = max_sh
                else:
                    fill_sh = want_sell

                if fill_sh > 0:
                    notional = Decimal(fill_sh) * sell_px
                    prev_sh_s = ord_sell_cum_sh.get(isin, 0)
                    prev_fee_s = ord_sell_paid_fee.get(isin, ZERO)
                    cum_fee_s = fee_fn("SELL", prev_sh_s + fill_sh, sell_px, s_day)
                    fee = min(notional, max(ZERO, cum_fee_s - prev_fee_s))
                    ord_sell_cum_sh[isin] = prev_sh_s + fill_sh
                    ord_sell_paid_fee[isin] = prev_fee_s + fee
                    total_fees_egp += fee
                    traded_notional_period += notional
                    positions[isin] = held_sh - fill_sh
                    if positions[isin] <= 0:
                        positions.pop(isin, None)
                    last_known_px[isin] = _d(raw_px_f)
                    net_proceeds = max(ZERO, notional - fee)
                    settle_idx = s_idx + settlement_sessions
                    if settle_idx <= s_idx:
                        cash_settled += net_proceeds
                    else:
                        unsettled[settle_idx] = unsettled.get(settle_idx, ZERO) + net_proceeds
                    if fill_sh == want_sell:
                        pending_sell_unfilled.discard(isin)
                        pending_sell_done.add(isin)
                    else:
                        pending_sell_unfilled.add(isin)
                else:
                    pending_sell_unfilled.add(isin)
                    attempts_left[isin] = attempts_left.get(isin, 1) - 1

            # 3. Execute BUY orders up to available SETTLED cash & ADV cap
            for isin in list(pending_buy_notional.keys()):
                if eq_w <= 0.0:
                    pending_buy_notional.pop(isin, None)
                    continue
                if attempts_left.get(isin, 0) <= 0:
                    unfilled_orders += 1
                    pending_buy_notional.pop(isin, None)
                    continue
                if fill_basis == "next_open" and isin in open_px.columns:
                    op_v = open_px.at[s_ts, isin]
                    raw_px_f = op_v if (pd.notna(op_v) and float(op_v) > 0) else (close.at[s_ts, isin] if isin in close.columns else np.nan)
                else:
                    raw_px_f = close.at[s_ts, isin] if isin in close.columns else np.nan
                vol_f = vol.at[s_ts, isin] if isin in vol.columns else np.nan
                val_f = val.at[s_ts, isin] if isin in val.columns else np.nan
                if pd.isna(raw_px_f) or float(raw_px_f) <= 0 or pd.isna(vol_f) or float(vol_f) <= 0:
                    attempts_left[isin] = attempts_left.get(isin, 1) - 1
                    continue

                buy_px = (_d(raw_px_f) * (Decimal("1") + slip_frac)).quantize(Decimal("0.0001"))
                if buy_px <= ZERO:
                    pending_buy_notional.pop(isin, None)
                    continue
                held_val = Decimal(positions.get(isin, 0)) * buy_px
                need_val = pending_buy_notional[isin] - held_val
                if need_val < buy_px:
                    pending_buy_notional.pop(isin, None)
                    continue

                # Wait for unsettled sell proceeds without burning suspension carry; if out of cash permanently, stop cleanly
                has_unsettled = any(v > ZERO for v in unsettled.values())
                if cash_settled < buy_px:
                    if not has_unsettled:
                        pending_buy_notional.pop(isin, None)
                    continue

                want_sh = int((need_val / buy_px).to_integral_value(rounding=ROUND_FLOOR))
                cap_egp = _d(val_f) * adv_frac if pd.notna(val_f) and float(val_f) > 0 else ZERO
                max_sh = int((cap_egp / buy_px).to_integral_value(rounding=ROUND_FLOOR)) if cap_egp > ZERO else 0
                if want_sh > max_sh:
                    liquidity_capped_orders += 1
                    fill_sh = max_sh
                else:
                    fill_sh = want_sh

                if fill_sh == 0:
                    attempts_left[isin] = attempts_left.get(isin, 1) - 1
                    continue

                prev_sh_b = ord_buy_cum_sh.get(isin, 0)
                prev_fee_b = ord_buy_paid_fee.get(isin, ZERO)

                def _inc_buy_fee(q_try: int) -> Decimal:
                    if q_try <= 0:
                        return ZERO
                    return max(ZERO, fee_fn("BUY", prev_sh_b + q_try, buy_px, s_day) - prev_fee_b)

                # Fee-inclusive settled cash ceiling
                lo, hi = 0, fill_sh
                cost_hi = Decimal(hi) * buy_px + _inc_buy_fee(hi)
                if cost_hi <= cash_settled:
                    aff_sh = hi
                else:
                    while lo < hi - 1:
                        mid = (lo + hi) // 2
                        cost_m = Decimal(mid) * buy_px + _inc_buy_fee(mid)
                        if cost_m <= cash_settled:
                            lo = mid
                        else:
                            hi = mid
                    aff_sh = lo
                fill_sh = aff_sh

                if fill_sh == 0:
                    if not has_unsettled:
                        pending_buy_notional.pop(isin, None)
                    continue

                notional = Decimal(fill_sh) * buy_px
                fee = _inc_buy_fee(fill_sh)
                if notional + fee <= cash_settled:
                    ord_buy_cum_sh[isin] = prev_sh_b + fill_sh
                    ord_buy_paid_fee[isin] = prev_fee_b + fee
                    cash_settled -= (notional + fee)
                    total_fees_egp += fee
                    traded_notional_period += notional
                    positions[isin] = positions.get(isin, 0) + fill_sh
                    last_known_px[isin] = _d(raw_px_f)
                    if fill_sh == want_sh:
                        pending_buy_notional.pop(isin, None)
                    elif fill_sh < min(want_sh, max_sh) and not has_unsettled:
                        pending_buy_notional.pop(isin, None)
                else:
                    pending_buy_notional.pop(isin, None)

            # Allocate settled defensive cash if eq_w == 0 and no equities remain
            if eq_w == 0.0 and cash_settled > Decimal("1") and not positions:
                if hedge_entry_day is None:
                    hedge_entry_day = s_day
                if hedge_mode == "sma10_50_50":
                    half = (cash_settled / Decimal("2")).quantize(CENT)
                    tbill_bal += half
                    gold_bal += (cash_settled - half)
                else:
                    tbill_bal += cash_settled
                cash_settled = ZERO

            # Daily mark-to-market snapshot including accrued defensive hedges
            tb_mtm, gold_mtm = _accrued_hedge_mtm(s_day)
            base_nav = _portfolio_nav(s_ts) - tbill_bal - gold_bal + tb_mtm + gold_mtm
            d_nav = float(base_nav)
            daily_nav_nom_l.append(d_nav)
            fx_day = _pit_macro_value(mac_all, "EG.USDEGP.DAILY", s_day, _kt_for_day(s_day, knowledge_ts), max_age_days=21)
            if fx_day is not None and fx_day > 0:
                daily_nav_usd_l.append(d_nav / fx_day)
            else:
                daily_nav_usd_l.append(float("nan"))

        # Count any still-pending BUY/SELL orders whose carry/liquid sessions were exhausted without fill
        for isin in list(pending_buy_notional.keys()):
            if eq_w > 0.0:
                unfilled_orders += 1
        unfilled_orders += len(pending_sell_unfilled)

        # End-of-period macro PIT lookup (strictly available_at <= kt, with staleness bounds)
        dt_days = max(1, (t1_day - t0_day).days)
        hedge_start_day = hedge_entry_day or t0_day
        hedge_dt_days = max(0, (t1_day - hedge_start_day).days)
        hedge_kt = _kt_for_day(hedge_start_day, knowledge_ts)

        tb0 = _pit_macro_value(mac_all, "EG.TBILL.YIELD.MONTHLY", t0_day, kt_t0, max_age_days=184)
        if tb0 is None:
            missing_tbill_months += 1
            tb_nom = 0.0
            tb_hedge_ret = 0.0
        else:
            tb_nom = (1.0 + tb0) ** (dt_days / 365.0) - 1.0
            tb_hedge_ret = (1.0 + tb0) ** (hedge_dt_days / 365.0) - 1.0 if hedge_dt_days > 0 else 0.0

        g0 = _pit_macro_value(mac_all, "EG.GOLD21K.EGP_GRAM_PARITY", hedge_start_day, hedge_kt, max_age_days=21)
        g1 = _pit_macro_value(mac_all, "EG.GOLD21K.EGP_GRAM_PARITY", t1_day, kt_t1, max_age_days=21)
        if g0 is not None and g1 is not None and g0 > 0:
            gold_nom = (g1 / g0) - 1.0 if hedge_dt_days > 0 else 0.0
        else:
            gold_nom = None
            if hedge_mode == "sma10_50_50":
                missing_gold_months += 1

        # Accrue defensive sleeve return pro-rata from hedge_entry_day (no silent Gold = T-Bill substitution!)
        if tbill_bal > ZERO:
            tbill_bal = (tbill_bal * _d(1.0 + tb_hedge_ret)).quantize(CENT)
        if gold_bal > ZERO and gold_nom is not None:
            gold_bal = (gold_bal * _d(1.0 + gold_nom)).quantize(CENT)

        end_nav = _portfolio_nav(t1)
        if daily_nav_nom_l:
            daily_nav_nom_l[-1] = float(end_nav)
            f_end_day = _pit_macro_value(mac_all, "EG.USDEGP.DAILY", t1_day, kt_t1, max_age_days=21)
            if f_end_day is not None and f_end_day > 0 and daily_nav_usd_l:
                daily_nav_usd_l[-1] = float(end_nav) / f_end_day
        p_nom = float(end_nav / start_nav) - 1.0 if start_nav > ZERO else 0.0

        # Strict PIT CPI & FX deflation (no silent fallback!)
        c0 = _pit_macro_value(mac_all, "EG.CPI.INDEX", t0_day, kt_t0, max_age_days=75)
        c1 = _pit_macro_value(mac_all, "EG.CPI.INDEX", t1_day, kt_t1, max_age_days=75)
        if c0 is not None and c1 is not None and c0 > 0 and c1 > 0:
            cpi_chg = (c1 / c0) - 1.0
            p_real = (1.0 + p_nom) / (1.0 + cpi_chg) - 1.0
            rf_real = (1.0 + tb_nom) / (1.0 + cpi_chg) - 1.0
        else:
            missing_cpi_months += 1
            cpi_chg = None
            p_real = 0.0
            rf_real = 0.0

        f0 = _pit_macro_value(mac_all, "EG.USDEGP.DAILY", t0_day, kt_t0, max_age_days=21)
        f1 = _pit_macro_value(mac_all, "EG.USDEGP.DAILY", t1_day, kt_t1, max_age_days=21)
        if f0 is not None and f1 is not None and f0 > 0 and f1 > 0:
            fx_chg = (f1 / f0) - 1.0
            p_usd = (1.0 + p_nom) / (1.0 + fx_chg) - 1.0
            bm_usd_m = (1.0 + bm_nom_m) / (1.0 + fx_chg) - 1.0
            rf_usd = (1.0 + tb_nom) / (1.0 + fx_chg) - 1.0
        else:
            missing_fx_months += 1
            fx_chg = None
            p_usd = 0.0
            bm_usd_m = 0.0
            rf_usd = 0.0

        to_period = float(traded_notional_period / (Decimal("2") * start_nav)) if start_nav > ZERO else 0.0

        rec_dates.append(pd.Timestamp(t1))
        strat_nom_l.append(p_nom)
        strat_real_l.append(p_real)
        strat_usd_l.append(p_usd)
        bm_nom_l.append(bm_nom_m)
        bm_usd_l.append(bm_usd_m)
        rf_nom_l.append(tb_nom)
        rf_real_l.append(rf_real)
        rf_usd_l.append(rf_usd)
        cpi_ok_l.append(cpi_chg is not None)
        fx_ok_l.append(fx_chg is not None)
        to_l.append(to_period)
        eq_w_l.append(eq_w)

    real_ok = len(rec_dates) > 0 and missing_cpi_months == 0
    usd_ok = len(rec_dates) > 0 and missing_fx_months == 0
    gold_ok = len(rec_dates) == 0 or missing_gold_months == 0
    tbill_ok = len(rec_dates) == 0 or missing_tbill_months == 0

    if missing_cpi_months > 0:
        warnings.append(f"CPI series missing for {missing_cpi_months} month(s); real-return series is incomplete (never substituted with nominal).")
    if missing_fx_months > 0:
        warnings.append(f"USD/EGP FX series missing for {missing_fx_months} month(s); USD-return series is incomplete (never substituted with nominal).")
    if missing_gold_months > 0:
        warnings.append(f"Gold 21K series missing for {missing_gold_months} month(s); gold sleeve stayed unremunerated (never substituted with T-bill).")
    if missing_tbill_months > 0:
        warnings.append(f"T-Bill yield missing for {missing_tbill_months} month(s); excess Sharpe uses 0% risk-free rate for missing months.")
    if unexplained_jumps > 0:
        warnings.append(f"{unexplained_jumps} price jump(s) on held shares have no recorded split or dividend; they count in the strategy but not in the benchmark.")
    if unfilled_orders > 0:
        warnings.append(f"{unfilled_orders} order(s) expired unfilled due to suspension or missing volume.")

    sn = np.asarray(strat_nom_l, dtype=float)
    sr = np.asarray(strat_real_l, dtype=float)
    su = np.asarray(strat_usd_l, dtype=float)
    bn = np.asarray(bm_nom_l, dtype=float)
    bu = np.asarray(bm_usd_l, dtype=float)
    rfn = np.asarray(rf_nom_l, dtype=float)
    rfr = np.asarray(rf_real_l, dtype=float)
    rfu = np.asarray(rf_usd_l, dtype=float)

    curve: list[ReplayCurveRow] = []
    if len(rec_dates) > 0:
        sn_eq = np.cumprod(1.0 + sn)
        bn_eq = np.cumprod(1.0 + bn)
        sr_eq = np.cumprod(1.0 + sr)
        su_eq = np.cumprod(1.0 + su)
        bu_eq = np.cumprod(1.0 + bu)
        peaks_u = np.maximum.accumulate(np.concatenate(([1.0], su_eq)))[1:]
        dd_u = ((su_eq / peaks_u) - 1.0) * 100.0
        for idx, dt_p in enumerate(rec_dates):
            curve.append(ReplayCurveRow(
                date=str(dt_p.date()),
                strat_nom=round(float(sn_eq[idx]) * 100.0, 2),
                bm_nom=round(float(bn_eq[idx]) * 100.0, 2),
                strat_real=round(float(sr_eq[idx]) * 100.0, 2),
                strat_usd=round(float(su_eq[idx]) * 100.0, 2),
                bm_usd=round(float(bu_eq[idx]) * 100.0, 2),
                dd_usd_pct=round(float(dd_u[idx]), 2),
                eq_weight=round(float(eq_w_l[idx]), 2),
            ))

    annual_rows: list[ReplayAnnualRow] = []
    if len(rec_dates) > 0:
        by_year: dict[int, list[int]] = {}
        for idx, dt_p in enumerate(rec_dates):
            by_year.setdefault(int(dt_p.year), []).append(idx)
        for yr in sorted(by_year):
            idxs = by_year[yr]
            yr_real_ok = all(cpi_ok_l[i] for i in idxs)
            yr_usd_ok = all(fx_ok_l[i] for i in idxs)
            s_n = round((float(np.prod(1.0 + sn[idxs])) - 1.0) * 100.0, 2)
            b_n = round((float(np.prod(1.0 + bn[idxs])) - 1.0) * 100.0, 2)
            s_r = round((float(np.prod(1.0 + sr[idxs])) - 1.0) * 100.0, 2) if yr_real_ok else 0.0
            s_u = round((float(np.prod(1.0 + su[idxs])) - 1.0) * 100.0, 2) if yr_usd_ok else 0.0
            b_u = round((float(np.prod(1.0 + bu[idxs])) - 1.0) * 100.0, 2) if yr_usd_ok else 0.0
            pct_h = round(float(np.mean([eq_w_l[i] < 0.5 for i in idxs]) * 100.0), 1)
            annual_rows.append(ReplayAnnualRow(
                year=yr, months=len(idxs), strat_nom_pct=s_n, bm_nom_pct=b_n,
                strat_real_pct=s_r, strat_usd_pct=s_u, bm_usd_pct=b_u,
                alpha_usd_pct=round(s_u - b_u, 2) if yr_usd_ok else 0.0, pct_hedged=pct_h,
                real_complete=yr_real_ok, usd_complete=yr_usd_ok,
            ))

    end_ts = rec_dates[-1] if rec_dates else None
    nav_nom_arr = np.asarray(daily_nav_nom_l, dtype=float) if daily_nav_nom_l else None
    has_clean_daily_usd = (
        usd_ok
        and len(daily_nav_usd_l) == len(daily_nav_nom_l)
        and bool(daily_nav_usd_l)
        and all(math.isfinite(x) for x in daily_nav_usd_l)
    )
    nav_usd_arr = np.asarray(daily_nav_usd_l, dtype=float) if has_clean_daily_usd else None

    nom_m = compute_bt_metrics(sn, start_date=first_t0, end_date=end_ts, rf_rets=rfn, daily_nav=nav_nom_arr)
    real_m = compute_bt_metrics(sr, start_date=first_t0, end_date=end_ts, rf_rets=rfr) if real_ok else compute_bt_metrics(np.array([]), start_date=None, end_date=None)
    usd_m = compute_bt_metrics(su, start_date=first_t0, end_date=end_ts, rf_rets=rfu, daily_nav=nav_usd_arr) if usd_ok else compute_bt_metrics(np.array([]), start_date=None, end_date=None)
    bm_usd_m_set = compute_bt_metrics(bu, start_date=first_t0, end_date=end_ts, rf_rets=rfu) if usd_ok else compute_bt_metrics(np.array([]), start_date=None, end_date=None)

    return ReplayBacktestOutput(
        start_date=str(first_t0.date()) if first_t0 is not None else "",
        end_date=str(rec_dates[-1].date()) if rec_dates else "",
        months=len(rec_dates),
        avg_monthly_turnover_pct=round(float(np.mean(to_l) * 100.0), 2) if to_l else 0.0,
        pct_months_hedged=round(float(np.mean([w < 0.5 for w in eq_w_l]) * 100.0), 1) if eq_w_l else 0.0,
        nominal=nom_m,
        real=real_m,
        usd=usd_m,
        benchmark_usd=bm_usd_m_set,
        curve=curve,
        annual_returns=annual_rows,
        fee_profile_id=resolved_profile,
        slippage_bps=float(slippage_bps),
        max_adv_participation_pct=float(max_adv_participation_pct),
        settlement_sessions=int(settlement_sessions),
        fill_basis=fill_basis,
        total_fees_egp=_q2(total_fees_egp),
        unfilled_orders_count=unfilled_orders,
        liquidity_capped_orders_count=liquidity_capped_orders,
        real_data_available=real_ok,
        usd_data_available=usd_ok,
        gold_data_available=gold_ok,
        tbill_data_available=tbill_ok,
        missing_cpi_months=missing_cpi_months,
        missing_fx_months=missing_fx_months,
        missing_gold_months=missing_gold_months,
        missing_tbill_months=missing_tbill_months,
        data_quality_warnings=warnings,
    )


__all__ = [
    "ReplayAnnualRow",
    "ReplayBacktestOutput",
    "ReplayCurveRow",
    "compute_bt_metrics",
    "resolve_fee_fn",
    "run_causal_alpha_replay",
]
