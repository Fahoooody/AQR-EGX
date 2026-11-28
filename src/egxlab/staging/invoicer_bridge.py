"""Decimal parser and fee-reconciliation bridge for local ``invoicer`` broker exports.

Validates JSON or CSV confirmation exports (for example from Apache-2.0 ``invoicer`` on
redacted Thndr/Telda trade confirmations) using exact ``Decimal`` arithmetic. Fails closed
with ``RECONCILIATION_MISMATCH`` if line gross, itemized charges, and net cash disagree.
Never holds broker credentials or triggers network requests.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import io
import json
from typing import Any, Sequence


class InvoicerParseError(ValueError):
    """Raised when a confirmation payload is malformed or missing required numeric fields."""


@dataclass(frozen=True)
class ConfirmationLine:
    broker: str
    trade_date: date
    ticker: str
    side: str
    quantity: Decimal
    price: Decimal
    commission: Decimal
    exchange_fee: Decimal
    stamp_duty: Decimal
    clearing_fee: Decimal
    other_fees: Decimal
    reported_net_cash: Decimal
    currency: str = "EGP"
    reference_id: str = ""


@dataclass(frozen=True)
class ReconciledConfirmation:
    line: ConfirmationLine
    gross_amount: Decimal
    total_charges: Decimal
    expected_net_cash: Decimal
    net_discrepancy: Decimal
    status: str


def _dec(raw: Any, *, field: str, default_zero: bool = False) -> Decimal:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if default_zero:
            return Decimal("0")
        raise InvoicerParseError(f"missing required numeric field: {field}")
    if isinstance(raw, bool):
        raise InvoicerParseError(f"invalid boolean for numeric field: {field}")
    try:
        val = Decimal(str(raw).replace(",", "").strip())
    except InvalidOperation as exc:
        raise InvoicerParseError(f"invalid decimal for {field}: {raw!r}") from exc
    if not val.is_finite():
        raise InvoicerParseError(f"non-finite decimal for {field}")
    return val


def _require_finite(val: Decimal, *, field: str) -> Decimal:
    if not val.is_finite():
        raise InvoicerParseError(f"non-finite decimal for {field}")
    return val


def _row_to_line(row: dict[str, Any]) -> ConfirmationLine:
    side = str(row.get("side") or "").strip().upper()
    if side not in {"BUY", "SELL"}:
        raise InvoicerParseError(f"side must be BUY or SELL, got {side!r}")
    trade_date_raw = str(row.get("trade_date") or row.get("date") or "").strip()
    if not trade_date_raw:
        raise InvoicerParseError("missing trade_date")
    try:
        parsed_date = date.fromisoformat(trade_date_raw)
    except ValueError as exc:
        raise InvoicerParseError(f"invalid trade_date: {trade_date_raw!r}") from exc
    ticker = str(row.get("ticker") or row.get("symbol") or "").strip().upper()
    if not ticker:
        raise InvoicerParseError("missing ticker")
    broker = str(row.get("broker") or "UNKNOWN").strip()
    net_raw = row.get("net_cash")
    if net_raw is None or (isinstance(net_raw, str) and not net_raw.strip()):
        net_raw = row.get("reported_net_cash")
    quantity = _dec(row.get("quantity"), field="quantity")
    price = _dec(row.get("price"), field="price")
    commission = _dec(row.get("commission"), field="commission", default_zero=True)
    exchange_fee = _dec(row.get("exchange_fee"), field="exchange_fee", default_zero=True)
    stamp_duty = _dec(row.get("stamp_duty"), field="stamp_duty", default_zero=True)
    clearing_fee = _dec(row.get("clearing_fee"), field="clearing_fee", default_zero=True)
    other_fees = _dec(row.get("other_fees"), field="other_fees", default_zero=True)
    reported_net_cash = _dec(net_raw, field="net_cash")
    if quantity <= 0 or price <= 0:
        raise InvoicerParseError("quantity and price must be positive")
    for fee_name, fee_val in (
        ("commission", commission),
        ("exchange_fee", exchange_fee),
        ("stamp_duty", stamp_duty),
        ("clearing_fee", clearing_fee),
        ("other_fees", other_fees),
    ):
        if fee_val < 0:
            raise InvoicerParseError(f"{fee_name} cannot be negative")
    if (side == "BUY" and reported_net_cash <= 0) or (side == "SELL" and reported_net_cash < 0):
        raise InvoicerParseError(f"invalid net_cash for {side}: {reported_net_cash}")
    return ConfirmationLine(
        broker=broker,
        trade_date=parsed_date,
        ticker=ticker,
        side=side,
        quantity=quantity,
        price=price,
        commission=commission,
        exchange_fee=exchange_fee,
        stamp_duty=stamp_duty,
        clearing_fee=clearing_fee,
        other_fees=other_fees,
        reported_net_cash=reported_net_cash,
        currency=str(row.get("currency") or "EGP").strip().upper(),
        reference_id=str(row.get("reference_id") or "").strip(),
    )


def parse_invoicer_json(raw: bytes | str) -> list[ConfirmationLine]:
    text = raw.decode("utf-8-sig") if isinstance(raw, (bytes, bytearray)) else str(raw)
    try:
        payload = json.loads(text, parse_float=Decimal)
    except json.JSONDecodeError as exc:
        raise InvoicerParseError(f"invalid JSON: {exc}") from exc
    rows = payload.get("trades") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise InvoicerParseError("JSON confirmation export must be a list or {trades: [...]}")
    out: list[ConfirmationLine] = []
    for item in rows:
        if not isinstance(item, dict):
            raise InvoicerParseError("every JSON trade entry must be an object")
        out.append(_row_to_line(item))
    return out


def parse_invoicer_csv(raw: bytes | str) -> list[ConfirmationLine]:
    text = raw.decode("utf-8-sig") if isinstance(raw, (bytes, bytearray)) else str(raw)
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise InvoicerParseError("empty CSV confirmation export")
    return [_row_to_line(dict(row)) for row in reader]


def reconcile_confirmation(
    line: ConfirmationLine,
    *,
    tolerance: Decimal = Decimal("0.01"),
) -> ReconciledConfirmation:
    """Reconcile gross trade value, itemized charges, and reported net cash."""
    if line.side not in {"BUY", "SELL"}:
        raise InvoicerParseError(f"side must be BUY or SELL, got {line.side!r}")
    _require_finite(tolerance, field="tolerance")
    if tolerance < 0:
        raise InvoicerParseError("tolerance cannot be negative")
    for fname, fval in (
        ("quantity", line.quantity),
        ("price", line.price),
        ("commission", line.commission),
        ("exchange_fee", line.exchange_fee),
        ("stamp_duty", line.stamp_duty),
        ("clearing_fee", line.clearing_fee),
        ("other_fees", line.other_fees),
        ("reported_net_cash", line.reported_net_cash),
    ):
        _require_finite(fval, field=fname)
    if line.quantity <= 0 or line.price <= 0:
        raise InvoicerParseError("quantity and price must be positive")
    for fname, fval in (
        ("commission", line.commission),
        ("exchange_fee", line.exchange_fee),
        ("stamp_duty", line.stamp_duty),
        ("clearing_fee", line.clearing_fee),
        ("other_fees", line.other_fees),
    ):
        if fval < 0:
            raise InvoicerParseError(f"{fname} cannot be negative")
    if (line.side == "BUY" and line.reported_net_cash <= 0) or (line.side == "SELL" and line.reported_net_cash < 0):
        raise InvoicerParseError(f"invalid net_cash for {line.side}: {line.reported_net_cash}")
    gross = line.quantity * line.price
    charges = line.commission + line.exchange_fee + line.stamp_duty + line.clearing_fee + line.other_fees
    expected_net = gross + charges if line.side == "BUY" else gross - charges
    discrepancy = abs(expected_net - line.reported_net_cash)
    status = "RECONCILED" if discrepancy <= tolerance else "RECONCILIATION_MISMATCH"
    return ReconciledConfirmation(
        line=line,
        gross_amount=gross,
        total_charges=charges,
        expected_net_cash=expected_net,
        net_discrepancy=discrepancy,
        status=status,
    )


def reconcile_batch(lines: Sequence[ConfirmationLine], *, tolerance: Decimal = Decimal("0.01")) -> list[ReconciledConfirmation]:
    return [reconcile_confirmation(line, tolerance=tolerance) for line in lines]


__all__ = [
    "ConfirmationLine",
    "InvoicerParseError",
    "ReconciledConfirmation",
    "parse_invoicer_csv",
    "parse_invoicer_json",
    "reconcile_batch",
    "reconcile_confirmation",
]
