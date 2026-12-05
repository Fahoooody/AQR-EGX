"""Invariants for chronological portfolio performance reconstruction & TWRR (Audit A08)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from egxlab.api import contracts as A
from egxlab.ledger.performance import reconstruct_tracker_performance

pytestmark = pytest.mark.invariant


def test_actual_tracked_twrr_is_invariant_to_midstream_cash_deposits_and_tracks_dividends() -> None:
    d1, d2, d3 = date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)
    # Day 1: Deposit 10,000, Buy 100 AAA @ 100.00 -> cash 0, pos 100 AAA
    # Day 2: AAA goes 100 -> 110 (+10%), deposit +50,000 before close (cash=50,000, pos=11,000, NAV=61,000)
    # Day 3: Dividend +500 EGP + AAA goes 110 -> 121 (+10%) (pos=12,100, cash=50,500, NAV=62,600)
    trades = [
        A.TrackerFill(tx_id="t1", ts="2026-01-01T10:00:00+02:00", ticker="AAA", side="BUY", shares=100, price=100.0, fees=0.0, cash_delta=-10000.0),
        A.TrackerFill(tx_id="t2", ts="2026-01-02T10:00:00+02:00", ticker="CASH", side="DEPOSIT", shares=1, price=50000.0, fees=0.0, cash_delta=50000.0),
        A.TrackerFill(tx_id="t3", ts="2026-01-03T10:00:00+02:00", ticker="AAA", side="DIVIDEND", shares=1, price=500.0, fees=0.0, cash_delta=500.0),
    ]
    sp = A.ScannerPortfolioOut(
        positions={"AAA": 100},
        cash_egp=50500.0,
        avg_costs={"AAA": 100.0},
        dividends_received_egp=500.0,
        trades=trades,
    )
    closes = {
        d1: {"AAA": Decimal("100")},
        d2: {"AAA": Decimal("110")},
        d3: {"AAA": Decimal("121")},
    }
    bm = {d1: Decimal("0"), d2: Decimal("0.02"), d3: Decimal("0.02")}

    curve, meta = reconstruct_tracker_performance(
        sp=sp,
        as_of_date="2026-01-03",
        dates=[date(2025, 12, 30), date(2025, 12, 31), d1, d2, d3],  # must NOT backcast 2025-12-30..31!
        closes_by_date=closes,
        bm_returns_by_date=bm,
        latest_closes={"AAA": Decimal("121")},
    )
    assert meta["performance_basis"] == "ACTUAL_TRACKED"
    assert meta["inception_date"] == "2026-01-01"
    # Never backcasted prior to first_tx_date:
    assert [p.date for p in curve] == ["2026-01-01", "2026-01-02", "2026-01-03"]
    assert [p.nav_egp for p in curve] == [10000.0, 61000.0, 62600.0]
    assert meta["dividends_received_egp"] == 500.0
    assert meta["net_contributions_egp"] == 60000.0
    # TWRR check: Day2 sub-return = (61000 / (10000 + 50000)) - 1 = +1.6667%, Day3 = (62600 / 61000) - 1 = +2.6230%
    expected_twrr = round((((61000 / 60000) * (62600 / 61000)) - 1.0) * 100.0, 2)
    assert meta["twrr_pct"] == pytest.approx(expected_twrr, abs=0.05)


def test_hypothetical_static_holdings_distinct_from_actual_tracked() -> None:
    d1, d2 = date(2026, 1, 1), date(2026, 1, 2)
    # Static positions manually entered with empty trades journal -> must clearly label HYPOTHETICAL_STATIC_HOLDINGS
    sp = A.ScannerPortfolioOut(
        positions={"AAA": 100},
        cash_egp=1000.0,
        avg_costs={"AAA": 10.0},
        trades=[],
    )
    curve, meta = reconstruct_tracker_performance(
        sp=sp,
        as_of_date="2026-01-02",
        dates=[d1, d2],
        closes_by_date={d1: {"AAA": Decimal("10")}, d2: {"AAA": Decimal("12")}},
        bm_returns_by_date={d1: Decimal("0"), d2: Decimal("0.05")},
        latest_closes={"AAA": Decimal("12")},
    )
    assert meta["performance_basis"] == "HYPOTHETICAL_STATIC_HOLDINGS"
    assert "HYPOTHETICAL_STATIC_HOLDINGS" in str(meta["methodology_note"])
    assert len(curve) == 2


def test_full_liquidation_withdrawal_and_split_rescaling() -> None:
    d1, d2, d3 = date(2026, 2, 1), date(2026, 2, 2), date(2026, 2, 3)
    # Day 1: Buy 100 @ 100 (NAV=10,000)
    # Day 2: 2:1 split -> 200 shares (missing bar on Day 2 & Day 3 -> relies on rescaled last_seen_px = 50 -> NAV=10,000, not 20,000!)
    # Day 3: Stock rises 10% (if priced at 55 -> sell 200 @ 55 = 11,000 and withdraw 11,000 -> NAV=0, TWRR MUST be +10.0%, not skipped!)
    trades = [
        A.TrackerFill(tx_id="w1", ts="2026-02-01T10:00:00+02:00", ticker="AAA", side="BUY", shares=100, price=100.0, fees=0.0, cash_delta=-10000.0),
        A.TrackerFill(tx_id="w2", ts="2026-02-02T09:00:00+02:00", ticker="AAA", side="SPLIT", shares=200, price=2.0, fees=0.0),
        A.TrackerFill(tx_id="w3", ts="2026-02-03T13:00:00+02:00", ticker="AAA", side="SELL", shares=200, price=55.0, fees=0.0, cash_delta=11000.0),
        A.TrackerFill(tx_id="w4", ts="2026-02-03T14:00:00+02:00", ticker="CASH", side="WITHDRAWAL", shares=1, price=11000.0, fees=0.0, cash_delta=-11000.0),
    ]
    sp = A.ScannerPortfolioOut(positions={}, cash_egp=0.0, avg_costs={}, realized_pnl_egp=1000.0, trades=trades)
    curve, meta = reconstruct_tracker_performance(
        sp=sp,
        as_of_date="2026-02-03",
        dates=[d1, d2, d3],
        closes_by_date={d1: {"AAA": Decimal("100")}},  # d2 missing -> exercises last_seen_px / split scaling!
        bm_returns_by_date={d1: Decimal("0.05"), d2: Decimal("0"), d3: Decimal("0")},
        latest_closes={"AAA": Decimal("55")},
    )
    # Day 0 benchmark equals Day 0 NAV
    assert curve[0].bm_indexed_egp == curve[0].nav_egp == 10000.0
    # Split Day 2 NAV stays 10,000.0 (no 2x phantom spike!)
    assert curve[1].nav_egp == 10000.0
    # Liquidation Day 3 TWRR accurately captures +10.0% return!
    assert meta["twrr_pct"] == 10.0
