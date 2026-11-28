from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json

import pymupdf
import pytest

from egxlab import contracts as C
from egxlab.extract.common import ExtractError
from egxlab.extract.pdf_benchmark import benchmark_pdf_bytes, normalize_arabic_numerals, probe_available_engines
from egxlab.staging.holiday_candidates import get_egypt_holiday_candidates
from egxlab.staging.invoicer_bridge import (
    ConfirmationLine,
    InvoicerParseError,
    parse_invoicer_csv,
    parse_invoicer_json,
    reconcile_confirmation,
)


def _sample_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    return doc.tobytes()


def test_pdf_benchmark_and_arabic_numeral_normalization():
    assert normalize_arabic_numerals("صافي الربح ١٧٬٨٢٢٬٠٤٢٫٥٠") == "صافي الربح 17,822,042.50"
    avail = probe_available_engines()
    assert avail["pymupdf"]["status"] == "INSTALLED"
    raw = _sample_pdf_bytes("COMI Net Profit 17,822,042 EGP")
    res = benchmark_pdf_bytes(
        raw,
        expected_terms=("COMI", "17,822,042"),
        fetched_at=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc),
        origin=C.Origin.DEMO,
    )
    assert res["admits_financial_figures"] is False
    assert res["engines"]["pymupdf"]["status"] == "OK"
    assert res["engines"]["pymupdf"]["term_hit_rate"] == 1.0


def test_holiday_candidates_never_verify_exchange_calendar():
    res = get_egypt_holiday_candidates(2026)
    assert res.calendar_verified is False
    assert res.engine_status in {"OK", "NOT_INSTALLED"}
    for item in res.candidates:
        assert item.status == "CANDIDATE_CIVIL_HOLIDAY"
        assert item.calendar_verified is False


def test_invoicer_bridge_hand_calculated_buy_sell_and_mismatch_fail_closed():
    json_payload = json.dumps(
        [
            {
                "broker": "Thndr",
                "trade_date": "2026-11-26",
                "ticker": "COMI",
                "side": "BUY",
                "quantity": "100",
                "price": "50.00",
                "commission": "7.00",
                "exchange_fee": "0.50",
                "stamp_duty": "2.50",
                "clearing_fee": "0.63",
                "other_fees": "0.00",
                "net_cash": "5010.63",
                "reference_id": "THN-001",
            },
            {
                "broker": "Thndr",
                "trade_date": "2026-11-26",
                "ticker": "COMI",
                "side": "SELL",
                "quantity": "100",
                "price": "52.00",
                "commission": "7.20",
                "exchange_fee": "0.52",
                "stamp_duty": "2.60",
                "clearing_fee": "0.65",
                "other_fees": "0.00",
                "net_cash": "5189.03",
                "reference_id": "THN-002",
            },
        ]
    )
    lines = parse_invoicer_json(json_payload)
    r_buy = reconcile_confirmation(lines[0])
    assert r_buy.gross_amount == Decimal("5000.00")
    assert r_buy.total_charges == Decimal("10.63")
    assert r_buy.expected_net_cash == Decimal("5010.63")
    assert r_buy.status == "RECONCILED"

    r_sell = reconcile_confirmation(lines[1])
    assert r_sell.gross_amount == Decimal("5200.00")
    assert r_sell.total_charges == Decimal("10.97")
    assert r_sell.expected_net_cash == Decimal("5189.03")
    assert r_sell.status == "RECONCILED"

    # CSV mismatch must fail closed with RECONCILIATION_MISMATCH
    csv_payload = (
        "broker,trade_date,ticker,side,quantity,price,commission,net_cash\n"
        "Telda,2026-11-26,ETEL,BUY,10,40.00,2.00,400.00\n"
    )
    bad_line = parse_invoicer_csv(csv_payload)[0]
    bad_rec = reconcile_confirmation(bad_line)
    assert bad_rec.status == "RECONCILIATION_MISMATCH"
    assert bad_rec.net_discrepancy == Decimal("2.00")

    with pytest.raises(InvoicerParseError):
        parse_invoicer_json('[{"side":"HOLD","trade_date":"2026-11-26","ticker":"COMI","quantity":"1","price":"1","net_cash":"1"}]')
    with pytest.raises(InvoicerParseError):
        parse_invoicer_json('["not-an-object"]')
    with pytest.raises(InvoicerParseError):
        parse_invoicer_json('[{"side":"BUY","trade_date":"2026-11-26","ticker":"COMI","quantity":"10","price":"10","commission":"-2","net_cash":"98"}]')
    with pytest.raises(InvoicerParseError):
        reconcile_confirmation(
            ConfirmationLine(
                broker="Thndr",
                trade_date=lines[0].trade_date,
                ticker="COMI",
                side="BUY",
                quantity=Decimal("NaN"),
                price=Decimal("50"),
                commission=Decimal("0"),
                exchange_fee=Decimal("0"),
                stamp_duty=Decimal("0"),
                clearing_fee=Decimal("0"),
                other_fees=Decimal("0"),
                reported_net_cash=Decimal("500"),
            )
        )
    with pytest.raises(ValueError):
        get_egypt_holiday_candidates(0)
    with pytest.raises(ExtractError):
        benchmark_pdf_bytes(b"not-a-pdf", fetched_at=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc), origin=C.Origin.DEMO)
