"""Invariants for Decimal portfolio tracker accounting & full journal persistence (Audit A03)."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from egxlab.api.app import create_app
from egxlab.api import contracts as A
from egxlab.config import load_settings
from egxlab.ledger.tracker import (
    DuplicateTransactionError,
    InsufficientCashError,
    OversellError,
    TrackerValidationError,
    load_portfolio,
    save_portfolio,
)

pytestmark = pytest.mark.invariant


def _fill(**kw) -> A.ScannerPortfolioIn:
    return A.ScannerPortfolioIn(positions={}, cash_egp=0.0, log_fill=A.TrackerFill(**kw))


def test_decimal_precision_and_no_journal_truncation_over_150_fills(tmp_path: Path) -> None:
    p = tmp_path / "tracker.json"
    save_portfolio(A.ScannerPortfolioIn(positions={}, cash_egp=500000.0), p, mode="real")

    for i in range(160):
        res = save_portfolio(
            _fill(
                tx_id=f"tx_{i}",
                ts=f"2026-01-{(i % 28) + 1:02d}T10:00:00+02:00",
                ticker="COMI",
                side="BUY",
                shares=1,
                price=10.05,
                fees=2.0,
            ),
            p,
            mode="real",
        )
    loaded = load_portfolio(p, mode="real")
    assert loaded.positions == {"COMI": 160}
    # 160 fills MUST all remain intact (no [-100:] truncation!)
    assert len(res.trades) == 160 and len(loaded.trades) == 160
    # 160 * (10.05 + 2.00) = 1928.00 spent from 500000.00 -> 498072.00
    assert Decimal(str(loaded.cash_egp)) == Decimal("498072.0")
    assert Decimal(str(loaded.avg_costs["COMI"])) == Decimal("12.05")
    assert Decimal(str(loaded.total_fees_egp)) == Decimal("320.0")


def test_rejects_oversell_insufficient_cash_invalid_qty_and_duplicates(tmp_path: Path) -> None:
    p = tmp_path / "tracker.json"
    save_portfolio(A.ScannerPortfolioIn(positions={}, cash_egp=1000.0), p, mode="real")

    # 1. Insufficient cash BUY must fail cleanly (never clamp cash to 0)
    with pytest.raises(InsufficientCashError):
        save_portfolio(_fill(ticker="COMI", side="BUY", shares=100, price=20.0, fees=10.0), p, mode="real")
    assert load_portfolio(p, mode="real").cash_egp == 1000.0

    # 2. Valid BUY within cash
    save_portfolio(
        _fill(tx_id="b1", ts="2026-02-01T10:00:00Z", ticker="COMI", side="BUY", shares=20, price=25.0, fees=10.0),
        p,
        mode="real",
    )
    assert load_portfolio(p, mode="real").cash_egp == 490.0

    # 3. Duplicate tx_id must fail without double-booking
    with pytest.raises(DuplicateTransactionError):
        save_portfolio(
            _fill(tx_id="b1", ts="2026-02-01T10:00:00Z", ticker="COMI", side="BUY", shares=20, price=25.0, fees=10.0),
            p,
            mode="real",
        )
    # Also duplicate identical timestamped entry without explicit tx_id
    with pytest.raises(DuplicateTransactionError):
        save_portfolio(
            _fill(ts="2026-02-01T10:00:00Z", ticker="COMI", side="BUY", shares=20, price=25.0, fees=10.0),
            p,
            mode="real",
        )
    assert load_portfolio(p, mode="real").positions["COMI"] == 20

    # 4. Oversell must raise OversellError (never credit cash for phantom shares!)
    with pytest.raises(OversellError):
        save_portfolio(_fill(tx_id="s_over", ticker="COMI", side="SELL", shares=25, price=30.0, fees=5.0), p, mode="real")
    state = load_portfolio(p, mode="real")
    assert state.positions["COMI"] == 20 and state.cash_egp == 490.0

    # 5. Invalid quantities, prices, fees
    for bad in (
        {"ticker": "COMI", "side": "BUY", "shares": 0, "price": 10.0, "fees": 0.0},
        {"ticker": "COMI", "side": "BUY", "shares": -5, "price": 10.0, "fees": 0.0},
        {"ticker": "COMI", "side": "BUY", "shares": 1, "price": 0.0, "fees": 0.0},
        {"ticker": "COMI", "side": "BUY", "shares": 1, "price": -10.0, "fees": 0.0},
        {"ticker": "COMI", "side": "BUY", "shares": 1, "price": 10.0, "fees": -1.0},
        {"ticker": "   ", "side": "BUY", "shares": 1, "price": 10.0, "fees": 0.0},
    ):
        with pytest.raises(TrackerValidationError):
            save_portfolio(_fill(**bad), p, mode="real")


def test_configured_fee_profile_and_api_400_validation(tmp_path: Path) -> None:
    p = tmp_path / "tracker.json"
    save_portfolio(A.ScannerPortfolioIn(positions={}, cash_egp=10_000.0, fee_profile_id="owner-flat-egp2"), p, mode="real")
    # fees=None auto-computes from fee_profile_id ("owner-flat-egp2" -> 2.00 EGP)
    out = save_portfolio(
        _fill(tx_id="auto1", ticker="TMGH", side="BUY", shares=10, price=100.0, fees=None),
        p,
        mode="real",
    )
    assert out.trades[-1].fees == 2.0
    assert out.trades[-1].fee_profile_id == "owner-flat-egp2"
    assert out.cash_egp == pytest.approx(8998.0, abs=1e-6)

    # Per-fill fee_profile_id override with fees=None + content-fingerprint idempotency on auto-computed fee
    save_portfolio(A.ScannerPortfolioIn(positions={}, cash_egp=10_000.0), p, mode="real")
    out2 = save_portfolio(
        _fill(ts="2026-03-01T10:00:00Z", ticker="TMGH", side="BUY", shares=10, price=100.0, fees=None, fee_profile_id="owner-flat-egp2"),
        p,
        mode="real",
    )
    assert out2.trades[-1].fees == 2.0 and out2.trades[-1].fee_profile_id == "owner-flat-egp2"
    with pytest.raises(DuplicateTransactionError):
        save_portfolio(
            _fill(ts="2026-03-01T10:00:00Z", ticker="TMGH", side="BUY", shares=10, price=100.0, fees=None, fee_profile_id="owner-flat-egp2"),
            p,
            mode="real",
        )

    # API surface returns 400 bad_request cleanly on oversell & insufficient cash
    home = tmp_path / "api_home"
    home.mkdir()
    app = create_app(load_settings(None, home=home, mode="demo"), port=8821, token="tok", aer_holdings_path=p)
    client = TestClient(app, base_url="http://127.0.0.1:8821")
    r_bad = client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": "http://127.0.0.1:8821", "x-egx-session": "tok"},
        json={"positions": {}, "cash_egp": 0.0, "log_fill": {"ticker": "TMGH", "side": "SELL", "shares": 500, "price": 100.0, "fees": 0.0}},
    )
    assert r_bad.status_code == 400 and r_bad.json()["error"]["code"] == "bad_request"
    # Boolean strictness: shares=true rejected cleanly as 422
    r_bool = client.post(
        "/api/v1/actions/scanner-portfolio",
        headers={"origin": "http://127.0.0.1:8821", "x-egx-session": "tok"},
        json={"positions": {}, "cash_egp": 0.0, "log_fill": {"ticker": "TMGH", "side": "BUY", "shares": True, "price": 10.0}},
    )
    assert r_bool.status_code == 422
