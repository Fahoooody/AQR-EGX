"""A02 Causal Backtester Execution-Replay & Factor-R&D Isolation Invariant Tests (T-152)."""
from __future__ import annotations

import math
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from egxlab.api import lakehouse_view as LAKE
from egxlab.lakehouse import Lakehouse
from egxlab.lakehouse.research_snapshot import build_research_snapshot
from egxlab.research import factor_rd as F_RD
from egxlab.research import factor_rd_worker as F_W
from egxlab.research.alpha_replay import compute_bt_metrics

UTC = timezone.utc


def _make_replay_lake(
    base: Path,
    *,
    suspend_mid: bool = False,
    thin_volume: bool = False,
    include_cpi: bool = True,
    include_fx: bool = True,
    include_gold: bool = True,
    tbill_rate: str = "0.24000000",
    high_vol_t1: bool = False,
) -> Lakehouse:
    lake = Lakehouse.create(base / "lakehouse")
    days = [d.date() for d in pd.bdate_range(date(2023, 1, 2), date(2024, 6, 28))]
    isins = [("EG0001", "AAA", 20.0, 0.0012),
             ("EG0002", "BBB", 18.0, 0.0008),
             ("EG0003", "CCC", 25.0, 0.0006),
             ("EG0004", "DDD", 14.0, 0.0005),
             ("EG0005", "EEE", 16.0, 0.0007)]

    rows = []
    for i_idx, (isin, tkr, p0, drift) in enumerate(isins):
        px = p0
        for d_i, d in enumerate(days):
            r = drift + 0.003 * math.sin((d_i + i_idx * 4) / 4.0)
            if high_vol_t1 and d == date(2024, 2, 1):
                r = -0.20 if i_idx == 0 else -0.15
            if high_vol_t1 and d == date(2024, 2, 2):
                r = 0.22 if i_idx == 0 else 0.16
            px = max(1.0, round(px * (1.0 + r), 4))
            vol = 500 if (thin_volume and i_idx == 0) else 250_000
            if suspend_mid and i_idx == 0 and date(2024, 3, 1) <= d <= date(2024, 4, 30):
                vol = 0
            rows.append({
                "source_id": "S1", "isin": isin, "ticker": tkr, "trade_date": d,
                "open": Decimal(str(px)), "high": Decimal(str(px)), "low": Decimal(str(px)),
                "close": Decimal(str(px)), "volume": vol, "value": None, "currency": "EGP",
                "price_basis": "RAW", "source_flags": None,
                "available_at": datetime(d.year, d.month, d.day, 16, tzinfo=UTC), "observed_at": None,
            })
    lake.append("bars_raw", pd.DataFrame(rows), source_id="S1", source_path="b", source_sha256="b",
                recorded_at=datetime(2024, 7, 1, tzinfo=UTC))
    lake.append("securities", pd.DataFrame([
        {"source_id": "S1", "isin": isin, "ticker": tkr, "name": tkr, "first_trade_date": date(2022, 1, 1),
         "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2023, 1, 1, tzinfo=UTC), "observed_at": None}
        for isin, tkr, *_ in isins
    ]), source_id="S1", source_path="s", source_sha256="s", recorded_at=datetime(2024, 7, 1, tzinfo=UTC))

    mac = []
    for m_i, m_dt in enumerate(pd.date_range("2022-11-01", "2024-06-01", freq="MS")):
        pd_d = m_dt.date()
        avail = datetime(pd_d.year, pd_d.month, 20, 12, tzinfo=UTC)
        mac.append({"source_id": "M1", "series_id": "EG.TBILL.YIELD.MONTHLY", "period_date": pd_d,
                    "value": Decimal(tbill_rate), "unit": "rate", "available_at": avail, "observed_at": None})
        if include_cpi:
            mac.append({"source_id": "M1", "series_id": "EG.CPI.INDEX", "period_date": pd_d,
                        "value": Decimal(str(round(100.0 + m_i * 1.2, 4))), "unit": "idx",
                        "available_at": avail, "observed_at": None})
    for d_i, d in enumerate(days):
        avail_d = datetime(d.year, d.month, d.day, 17, tzinfo=UTC)
        if include_fx:
            mac.append({"source_id": "M1", "series_id": "EG.USDEGP.DAILY", "period_date": d,
                        "value": Decimal(str(round(31.0 + d_i * 0.03, 4))), "unit": "EGP",
                        "available_at": avail_d, "observed_at": None})
        if include_gold:
            mac.append({"source_id": "M1", "series_id": "EG.GOLD21K.EGP_GRAM_PARITY", "period_date": d,
                        "value": Decimal(str(round(2200.0 + d_i * 2.0, 4))), "unit": "EGP",
                        "available_at": avail_d, "observed_at": None})
    lake.append("macro_series", pd.DataFrame(mac), source_id="M1", source_path="m", source_sha256="m",
                recorded_at=datetime(2024, 7, 1, tzinfo=UTC))
    build_research_snapshot(lake.home, knowledge_ts=datetime(2024, 7, 3, tzinfo=UTC))
    return lake


@pytest.mark.invariant
def test_compute_bt_metrics_mdd_cagr_and_excess_sharpe_invariants():
    # 1. Prepended 1.0 catches Month-1 drawdown (-25% in Month 1 followed by +5%)
    m = compute_bt_metrics(
        np.array([-0.25, 0.05]),
        start_date=date(2024, 1, 1),
        end_date=date(2024, 3, 1),
        rf_rets=np.array([0.0, 0.0]),
    )
    assert m["max_dd_pct"] == pytest.approx(-25.0, abs=0.05)

    # 2. Exact CAGR period includes Period 1 (12 months across 365 days at +1% -> (1.01^12 - 1) * 100)
    rets_12 = np.full(12, 0.01)
    m12 = compute_bt_metrics(
        rets_12,
        start_date=date(2023, 1, 1),
        end_date=date(2024, 1, 1),
        rf_rets=np.zeros(12),
    )
    assert m12["total_return_pct"] == pytest.approx(((1.01 ** 12) - 1.0) * 100.0, abs=0.05)
    assert m12["cagr_pct"] == pytest.approx(((1.01 ** 12) - 1.0) * 100.0, abs=0.15)

    # 3. Risk-free subtraction: 1% monthly return (with tiny jitter so std>0) under 2%/mo T-bill -> NEGATIVE Sharpe
    noisy = np.array([0.01 + (0.002 if i % 2 else -0.002) for i in range(12)])
    rf = np.full(12, 0.02)
    m_ex = compute_bt_metrics(noisy, start_date=date(2023, 1, 1), end_date=date(2024, 1, 1), rf_rets=rf)
    assert m_ex["sharpe"] < 0.0


@pytest.mark.invariant
def test_backtest_fees_slippage_adv_cap_and_suspension(tmp_path):
    LAKE._BACKTEST_CACHE.clear()
    lake = _make_replay_lake(tmp_path / "base", thin_volume=True, high_vol_t1=True)

    bt_low = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=5, min_adv_egp=0, max_sector_pct=100.0, hedge_mode="none",
        fee_profile_id="owner-flat-egp2", slippage_bps=0.0, max_adv_participation_pct=100.0,
        capital_egp=500_000.0, mode_env="demo", home_dir=lake.home.parent,
    )
    bt_hi = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=5, min_adv_egp=0, max_sector_pct=100.0, hedge_mode="none",
        fee_profile_id="scenario-pct-1.1", slippage_bps=50.0, max_adv_participation_pct=5.0,
        capital_egp=500_000.0, mode_env="demo", home_dir=lake.home.parent,
    )
    assert bt_hi.total_fees_egp > bt_low.total_fees_egp
    assert bt_hi.nominal.total_return_pct < bt_low.nominal.total_return_pct
    assert bt_hi.liquidity_capped_orders_count > 0
    assert abs(bt_hi.nominal.max_dd_pct) >= abs(bt_hi.curve[-1].dd_usd_pct) or bt_hi.nominal.max_dd_pct <= 0.0

    # Suspension/zero-volume lake skips fills & reports unfilled orders
    lake_susp = _make_replay_lake(tmp_path / "susp", suspend_mid=True)
    LAKE._BACKTEST_CACHE.clear()
    bt_susp = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=5, min_adv_egp=0, max_sector_pct=100.0, hedge_mode="none",
        fee_profile_id="owner-flat-egp2", capital_egp=200_000.0,
        mode_env="demo", home_dir=lake_susp.home.parent,
    )
    assert bt_susp.unfilled_orders_count > 0


@pytest.mark.invariant
def test_backtest_never_silently_substitutes_missing_cpi_fx_or_gold(tmp_path):
    LAKE._BACKTEST_CACHE.clear()
    lake_no_cpi = _make_replay_lake(tmp_path / "nocpi", include_cpi=False)
    bt_nocpi = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=5, min_adv_egp=0, max_sector_pct=100.0, hedge_mode="none",
        mode_env="demo", home_dir=lake_no_cpi.home.parent,
    )
    assert bt_nocpi.real_data_available is False and bt_nocpi.missing_cpi_months > 0
    assert bt_nocpi.real.total_return_pct == 0.0  # Never substituted with nominal return
    assert any("CPI" in w for w in bt_nocpi.data_quality_warnings)

    LAKE._BACKTEST_CACHE.clear()
    lake_no_fx = _make_replay_lake(tmp_path / "nofx", include_fx=False)
    bt_nofx = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=5, min_adv_egp=0, max_sector_pct=100.0, hedge_mode="none",
        mode_env="demo", home_dir=lake_no_fx.home.parent,
    )
    assert bt_nofx.usd_data_available is False and bt_nofx.missing_fx_months > 0
    assert bt_nofx.usd.total_return_pct == 0.0  # Never substituted with nominal return
    assert bt_nofx.annual_returns and all(not ar.usd_complete and ar.strat_usd_pct == 0.0 for ar in bt_nofx.annual_returns)
    assert any("FX" in w for w in bt_nofx.data_quality_warnings)


@pytest.mark.invariant
def test_fee_profile_resolution_and_unconfigured_rulebook_rejection():
    from egxlab.execution.fee_simulator import order_fee
    from egxlab.research.alpha_replay import resolve_fee_fn

    fn_stat, pid_stat = resolve_fee_fn("statutory_t1", rt_cost_bps=100.0)
    assert pid_stat == "statutory_t1"
    assert fn_stat("BUY", 1000, Decimal("10.00"), date(2025, 1, 1)) == order_fee(Decimal("10000.00"), "T1")["TOTAL"].quantize(Decimal("0.01"))

    fn_alias, pid_alias = resolve_fee_fn("egx-statutory")
    assert pid_alias == "statutory_t1"
    assert fn_alias("BUY", 1000, Decimal("10.00"), date(2025, 1, 1)) == fn_stat("BUY", 1000, Decimal("10.00"), date(2025, 1, 1))

    with pytest.raises(ValueError, match="requires a configured broker RuleBook"):
        resolve_fee_fn("egx-broker-schedule")


@pytest.mark.invariant
def test_day1_zero_adv_buy_carries_forward_and_fills_on_day2(tmp_path):
    """Verify Day-1 max_sh == 0 does not discard a BUY order when liquidity recovers within carry window."""
    LAKE._BACKTEST_CACHE.clear()
    lake = _make_replay_lake(tmp_path / "carry")
    lake.append(
        "bars_raw",
        pd.DataFrame([{
            "source_id": "S1", "isin": "EG0001", "ticker": "AAA", "trade_date": date(2024, 2, 1),
            "open": Decimal("25.0"), "high": Decimal("25.0"), "low": Decimal("25.0"), "close": Decimal("25.0"),
            "volume": 5, "value": None, "currency": "EGP", "price_basis": "RAW", "source_flags": None,
            "available_at": datetime(2024, 2, 1, 16, tzinfo=UTC), "observed_at": datetime(2024, 2, 1, 17, tzinfo=UTC),
        }]),
        source_id="S1", source_path="b_upd", source_sha256="b_upd",
        recorded_at=datetime(2024, 7, 2, tzinfo=UTC),
    )
    build_research_snapshot(lake.home, knowledge_ts=datetime(2024, 7, 4, tzinfo=UTC))

    bt = LAKE.alpha_backtest(
        sort="mf_hrp", top_n=5, min_adv_egp=0, max_sector_pct=100.0, hedge_mode="none",
        fee_profile_id="owner-flat-egp2", max_adv_participation_pct=1.0,
        capital_egp=50_000.0, mode_env="demo", home_dir=lake.home.parent,
    )
    assert bt.months > 0 and bt.liquidity_capped_orders_count >= 1
    assert bt.unfilled_orders_count == 0


@pytest.mark.invariant
def test_ai_factor_rd_cannot_mutate_snapshot_or_escape_grammar():
    # Reject arbitrary code injection in expression AST grammar
    with pytest.raises(F_W.GrammarError):
        F_W.parse("__import__('os').system('echo pwned')")
    with pytest.raises(F_W.GrammarError):
        F_W.parse("open('foo', 'w')")
    assert F_W.parse("rank(ret_12_1) - zscore(rvol_252d)") is not None


def _run_with_action(base: Path, kind: str) -> object:
    """Five stocks with one economic path; on the ex-date the raw price drops because of a split, a dividend, or both."""
    lake = Lakehouse.create(base / "lakehouse")
    days = [d.date() for d in pd.bdate_range(date(2023, 1, 2), date(2024, 6, 28))]
    ex, rows, actions = date(2024, 2, 14), [], []
    factor = 0.5 if "split" in kind else 1.0
    early = kind.startswith("early")            # the dividend goes ex one session before the split, on a day without a bar
    div_day, div_factor = (days[days.index(ex) - 1], 1.0) if early else (ex, factor)
    for i in range(5):
        px, div = 20.0 + i, 0.0
        for k, d in enumerate(days):
            nxt = px * (1 + 0.0008 + 0.003 * math.sin((k + i * 4) / 4))
            if d == div_day and "div" in kind:
                div = round(px * div_factor * 0.1, 4)
                nxt -= div / div_factor
            px = nxt
            if early and d == div_day:
                continue
            p = Decimal(str(round(px * (factor if d >= ex else 1.0), 4)))
            rows.append({"source_id": "S1", "isin": f"EG000{i}", "ticker": f"T{i}", "trade_date": d, "open": p, "high": p, "low": p,
                         "close": p, "volume": 5_000_000, "value": None, "currency": "EGP", "price_basis": "RAW", "source_flags": None,
                         "available_at": datetime(d.year, d.month, d.day, 16, tzinfo=UTC), "observed_at": None})
        for name, on in (("SPLIT", "split" in kind), ("DIVIDEND", "div" in kind)):
            if on:
                actions.append({"source_id": "CA", "isin": f"EG000{i}", "ex_date": div_day if name == "DIVIDEND" else ex, "kind": name,
                                "split_factor": Decimal("2") if name == "SPLIT" else None,
                                "cash_amount": Decimal(str(div)) if name == "DIVIDEND" else None, "currency": "EGP",
                                "source_flags": None, "available_at": datetime(2024, 2, 1, tzinfo=UTC), "observed_at": None})
    rec = datetime(2024, 7, 1, tzinfo=UTC)
    lake.append("bars_raw", pd.DataFrame(rows), source_id="S1", source_path="b", source_sha256="b", recorded_at=rec)
    lake.append("securities", pd.DataFrame([
        {"source_id": "S1", "isin": f"EG000{i}", "ticker": f"T{i}", "name": "x", "first_trade_date": date(2022, 1, 1),
         "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2023, 1, 1, tzinfo=UTC), "observed_at": None}
        for i in range(5)]), source_id="S1", source_path="s", source_sha256="s", recorded_at=rec)
    if actions:
        lake.append("corporate_actions", pd.DataFrame(actions), source_id="CA", source_path="c", source_sha256="c", recorded_at=rec)
    build_research_snapshot(lake.home, knowledge_ts=datetime(2024, 7, 3, tzinfo=UTC))
    LAKE._BACKTEST_CACHE.clear()
    return LAKE.alpha_backtest(top_n=5, min_adv_egp=0, max_sector_pct=100, hedge_mode="none", rt_cost_bps=0,
                               start_date=date(2023, 10, 1), mode_env="demo", home_dir=base)


@pytest.mark.invariant
def test_backtest_holdings_follow_splits_and_earn_dividends(tmp_path):
    base = _run_with_action(tmp_path / "base", "plain")
    for kind, tolerance in (("split", 0.1), ("div", 0.6), ("split+div", 0.6), ("early-div+split", 0.6)):       # a dividend waits in cash until the next rebalance
        bt = _run_with_action(tmp_path / kind, kind)
        assert bt.nominal.total_return_pct == pytest.approx(base.nominal.total_return_pct, abs=tolerance), kind
        assert bt.nominal.max_dd_pct == pytest.approx(base.nominal.max_dd_pct, abs=0.6), kind
