"""A07 Alpha Scanner Trade Sizing, Liquidity, Staleness & Fee Invariants (T-152)."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from egxlab.api import lakehouse_view as LAKE
from egxlab.lakehouse import Lakehouse
from egxlab.lakehouse.research_snapshot import build_research_snapshot

UTC = timezone.utc


def _make_sizing_lake(base: Path) -> tuple[Lakehouse, Path]:
    lake = Lakehouse.create(base / "lakehouse")
    days = [d.date() for d in pd.bdate_range(date(2024, 1, 2), date(2024, 12, 31))]
    stocks = [
        ("EG0001", "AAA", 50.0, 200_000, "Energy"),      # Liquid, fresh
        ("EG0002", "BBB", 45.0, 200_000, "Energy"),      # Same sector to test post-rounding sector cap
        ("EG0003", "CCC", 40.0, 200_000, "Materials"),
        ("EG0004", "DDD", 35.0, 200_000, "Telecom"),
        ("EG0005", "EEE", 10.0, 10_000, "Consumer"),     # Low ADV for LIQUIDITY_CAPPED test (~114k EGP)
        ("EG0006", "SSS", 30.0, 200_000, "Consumer"),    # Stops 5 sessions early -> ffill keeps in top75, STALE_PRICE at max_age=2!
    ]
    rows = []
    for idx, (isin, tkr, p0, vol_b, _sec) in enumerate(stocks):
        px = p0
        for d_i, d in enumerate(days):
            if isin == "EG0006" and d_i >= len(days) - 5:
                continue  # SSS suspended 5 sessions early -> price_age_sessions == 5 > 2 -> STALE_PRICE BUY block!
            px = round(px * (1.0 + 0.0005 + 0.001 * ((d_i + idx) % 3 - 1)), 4)
            rows.append({
                "source_id": "S1", "isin": isin, "ticker": tkr, "trade_date": d,
                "open": Decimal(str(px)), "high": Decimal(str(px)), "low": Decimal(str(px)),
                "close": Decimal(str(px)), "volume": vol_b, "value": None, "currency": "EGP",
                "price_basis": "RAW", "source_flags": None,
                "available_at": datetime(d.year, d.month, d.day, 16, tzinfo=UTC), "observed_at": None,
            })
    lake.append("bars_raw", pd.DataFrame(rows), source_id="S1", source_path="b", source_sha256="b",
                recorded_at=datetime(2025, 1, 1, tzinfo=UTC))
    lake.append("securities", pd.DataFrame([
        {"source_id": "S1", "isin": isin, "ticker": tkr, "name": tkr, "first_trade_date": date(2023, 1, 1),
         "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2024, 1, 1, tzinfo=UTC), "observed_at": None}
        for isin, tkr, *_ in stocks
    ]), source_id="S1", source_path="s", source_sha256="s", recorded_at=datetime(2025, 1, 1, tzinfo=UTC))

    enrich = base / "enrich"
    enrich.mkdir(parents=True, exist_ok=True)
    (enrich / "tradingview_egypt_fundamentals.json").write_text(json.dumps({
        "fetched_at_utc": "2024-12-31T18:00:00+00:00",
        "rows": [{"symbol": tkr, "sector": sec, "market_cap_basic": 1e9, "price_earnings_ttm": 10.0, "return_on_equity": 15.0}
                 for _, tkr, _, _, sec in stocks],
    }), encoding="utf-8")

    build_research_snapshot(lake.home, knowledge_ts=datetime(2025, 1, 2, tzinfo=UTC))
    return lake, enrich


@pytest.mark.invariant
def test_target_fee_inclusive_budget_cash_buffer_and_post_rounding_sector_cap(tmp_path):
    LAKE._ALPHA_CACHE.clear()
    lake, enrich = _make_sizing_lake(tmp_path / "t1")
    res = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=35.0,
        fee_profile_id="scenario-pct-1.1", max_adv_participation_pct=100.0,
        cash_buffer_pct=10.0,
        enrichment_home=enrich, mode_env="demo", home_dir=lake.home.parent,
    )
    assert res.fee_profile_id == "scenario-pct-1.1"
    # Fee-inclusive spendable budget = 90,000 EGP
    assert res.allocated_egp + res.est_total_fees_egp <= res.equity_budget_egp * 0.90 + 0.05
    assert res.residual_cash_egp >= 0.0
    # Every sector weight respects post-rounding max_sector_pct=35%
    for sec, pct in res.sector_weights.items():
        if sec != "Unclassified":
            assert pct <= 35.05, f"Sector {sec} exceeded cap: {pct}%"


@pytest.mark.invariant
def test_rebalance_cash_feasibility_stale_gate_and_liquidity_cap(tmp_path):
    LAKE._ALPHA_CACHE.clear()
    lake, enrich = _make_sizing_lake(tmp_path / "t2")

    # Rebalance with only 4,000 EGP settled cash and zero sells -> total BUYs + fees <= 4,000!
    rebal = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, mode="rebalance", min_trade_egp=100.0,
        ledger_positions={}, ledger_cash_egp=4_000.0,
        fee_profile_id="owner-flat-egp2",
        max_adv_participation_pct=5.0,
        max_price_age_sessions=5,
        enrichment_home=enrich, mode_env="demo", home_dir=lake.home.parent,
    )
    assert rebal.rebalance_buy_egp + rebal.rebalance_fees_egp <= 4_000.0 + 0.02
    assert rebal.ledger_cash_egp + rebal.rebalance_net_cash_egp >= -0.02
    assert rebal.cash_constrained is True

    # Verify STALE_PRICE BUY blocking + LIQUIDITY_CAPPED on EEE
    sc_liq = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=10, min_adv_egp=0, capital_egp=200_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, mode="target",
        max_adv_participation_pct=5.0, max_price_age_sessions=2,
        enrichment_home=enrich, mode_env="demo", home_dir=lake.home.parent,
    )
    eee = next(r for r in sc_liq.rows if r.ticker == "EEE")
    assert "LIQUIDITY_CAPPED" in eee.flags and eee.liquidity_capped is True
    assert eee.actual_egp <= (eee.med_adv_egp_m + 0.005) * 1e6 * 0.05 + eee.close
    sss = next(r for r in sc_liq.rows if r.ticker == "SSS")
    assert sss.stale_blocked is True and "STALE_PRICE" in sss.flags and sss.target_shares == 0
    assert sc_liq.stale_blocked_count >= 1

    # Unknown fee profile rejected cleanly
    with pytest.raises(ValueError, match="Unknown fee_profile_id"):
        LAKE.alpha_scanner(
            sort="mf_hrp", top_n=5, min_adv_egp=0, exclude_thin_adv=False,
            fee_profile_id="nonexistent_broker", enrichment_home=enrich,
            mode_env="demo", home_dir=lake.home.parent,
        )


@pytest.mark.invariant
def test_three_sector_30pct_cap_preserves_allocation_and_rebalance_caps_illiquid_sells(tmp_path):
    LAKE._ALPHA_CACHE.clear()
    lake = Lakehouse.create((tmp_path / "hi") / "lakehouse")
    days = [d.date() for d in pd.bdate_range(date(2024, 1, 2), date(2024, 12, 31))]
    # 4 stocks across 3 sectors (~220 EGP/share) with default 30% max_sector_pct
    stocks = [
        ("EG0101", "HI1", 220.0, 200_000, "Banks"),
        ("EG0102", "HI2", 210.0, 200_000, "Industrials"),
        ("EG0103", "HI3", 230.0, 200_000, "Telecom"),
        ("EG0104", "HI4", 205.0, 10_000, "Telecom"),
    ]
    rows = []
    for idx, (isin, tkr, p0, vol_b, _sec) in enumerate(stocks):
        px = p0
        for d_i, d in enumerate(days):
            px = round(px * (1.0 + 0.0004 + 0.001 * ((d_i + idx) % 3 - 1)), 4)
            rows.append({
                "source_id": "S1", "isin": isin, "ticker": tkr, "trade_date": d,
                "open": Decimal(str(px)), "high": Decimal(str(px)), "low": Decimal(str(px)),
                "close": Decimal(str(px)), "volume": vol_b, "value": None, "currency": "EGP",
                "price_basis": "RAW", "source_flags": None,
                "available_at": datetime(d.year, d.month, d.day, 16, tzinfo=UTC), "observed_at": None,
            })
    lake.append("bars_raw", pd.DataFrame(rows), source_id="S1", source_path="b", source_sha256="b",
                recorded_at=datetime(2025, 1, 1, tzinfo=UTC))
    lake.append("securities", pd.DataFrame([
        {"source_id": "S1", "isin": isin, "ticker": tkr, "name": tkr, "first_trade_date": date(2023, 1, 1),
         "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2024, 1, 1, tzinfo=UTC), "observed_at": None}
        for isin, tkr, *_ in stocks
    ]), source_id="S1", source_path="s", source_sha256="s", recorded_at=datetime(2025, 1, 1, tzinfo=UTC))
    enrich = tmp_path / "hi_enrich"
    enrich.mkdir(parents=True, exist_ok=True)
    (enrich / "tradingview_egypt_fundamentals.json").write_text(json.dumps({
        "fetched_at_utc": "2024-12-31T18:00:00+00:00",
        "rows": [{"symbol": tkr, "sector": sec, "market_cap_basic": 1e9} for _, tkr, _, _, sec in stocks],
    }), encoding="utf-8")
    build_research_snapshot(lake.home, knowledge_ts=datetime(2025, 1, 2, tzinfo=UTC))

    # 3 sectors at max_sector_pct=30 must lift effective sector floor (~33.3%) and NOT wipe out to 0 EGP!
    sc = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=5, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=30.0, max_adv_participation_pct=100.0,
        enrichment_home=enrich, mode_env="demo", home_dir=lake.home.parent,
    )
    assert sc.allocated_egp > 85_000.0

    # Rebalance holding oversized HI4 (100,000 shares) at 1% ADV cap must cap SELL shares & NOT count unexecutable proceeds
    rebal = LAKE.alpha_scanner(
        sort="mf_hrp", top_n=5, min_adv_egp=0, capital_egp=100_000.0,
        exclude_thin_adv=False, max_sector_pct=100.0, mode="rebalance", min_trade_egp=100.0,
        ledger_positions={"HI4": 100_000}, ledger_cash_egp=1_000.0,
        max_adv_participation_pct=1.0,
        enrichment_home=enrich, mode_env="demo", home_dir=lake.home.parent,
    )
    hi4 = next(r for r in rebal.rows if r.ticker == "HI4")
    assert hi4.liquidity_capped is True and abs(hi4.delta_shares) < 100_000
    assert rebal.rebalance_buy_egp + rebal.rebalance_fees_egp <= 1_000.0 + rebal.rebalance_sell_egp + 0.02
    assert hi4.trade_notional_egp <= (hi4.med_adv_egp_m + 0.005) * 1e6 * 0.01 + hi4.close
