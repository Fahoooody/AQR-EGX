"""Per-bar multi-source reconciliation with explicit provenance and conflict classification.

Adopts the per-bar provenance, gap, and rounding/split disagreement checks highlighted in
the EGX open-source reuse audit (egx-desk pattern), while explicitly refusing to infer
exchange closures from missing observations (``infers_exchange_closure=False``).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Literal, Sequence


class ReconciliationStatus(str, Enum):
    MATCH = "MATCH"
    ROUNDING_DIFF = "ROUNDING_DIFF"
    SPLIT_OR_BASIS_DIFF = "SPLIT_OR_BASIS_DIFF"
    PRICE_CONFLICT = "PRICE_CONFLICT"
    PRIMARY_MISSING_SECONDARY_PRESENT = "PRIMARY_MISSING_SECONDARY_PRESENT"
    SECONDARY_MISSING = "SECONDARY_MISSING"
    BOTH_MISSING_UNCONFIRMED = "BOTH_MISSING_UNCONFIRMED"


COMMON_SPLIT_RATIOS: tuple[Decimal, ...] = (
    Decimal("0.1"),
    Decimal("0.2"),
    Decimal("0.25"),
    Decimal("1") / Decimal("3"),
    Decimal("0.5"),
    Decimal("2") / Decimal("3"),
    Decimal("1.5"),
    Decimal("2"),
    Decimal("3"),
    Decimal("4"),
    Decimal("5"),
    Decimal("10"),
)


@dataclass(frozen=True)
class BarObservation:
    isin: str
    session_date: date
    close: Decimal
    volume: Decimal | None
    source: str
    retrieved_at_utc: datetime
    raw_sha256: str
    adjustment_basis: str = "UNSPECIFIED"
    open: Decimal | None = None
    high: Decimal | None = None
    low: Decimal | None = None

    def __post_init__(self) -> None:
        if self.retrieved_at_utc.tzinfo is None or self.retrieved_at_utc.utcoffset() is None:
            raise ValueError("retrieved_at_utc must be timezone-aware")
        if not self.close.is_finite() or self.close <= 0:
            raise ValueError("close price must be finite and positive")
        if self.volume is not None and (not self.volume.is_finite() or self.volume < 0):
            raise ValueError("volume must be finite and non-negative")
        for fname, fval in (("open", self.open), ("high", self.high), ("low", self.low)):
            if fval is not None and (not fval.is_finite() or fval <= 0):
                raise ValueError(f"{fname} price must be finite and positive")


@dataclass(frozen=True)
class BarReconciliationResult:
    isin: str
    session_date: date
    status: ReconciliationStatus
    primary_close: Decimal | None
    secondary_close: Decimal | None
    abs_diff: Decimal | None
    rel_diff: Decimal | None
    ratio: Decimal | None
    primary_source: str | None
    secondary_source: str | None
    note: str
    infers_exchange_closure: Literal[False] = False


@dataclass(frozen=True)
class SeriesReconciliationSummary:
    isin: str
    total_dates: int
    counts: dict[ReconciliationStatus, int]
    conflicts: tuple[BarReconciliationResult, ...]
    results: tuple[BarReconciliationResult, ...]
    infers_exchange_closure: Literal[False] = False


def _is_likely_split_ratio(ratio: Decimal, tolerance: Decimal = Decimal("0.02")) -> bool:
    for target in COMMON_SPLIT_RATIOS:
        if abs(ratio - target) / target <= tolerance:
            return True
    return False


def reconcile_bar(
    primary: BarObservation | None,
    secondary: BarObservation | None,
    *,
    isin: str | None = None,
    session_date: date | None = None,
    rounding_tolerance: Decimal = Decimal("0.01"),
) -> BarReconciliationResult:
    """Reconcile a primary and secondary daily bar using exact ``Decimal`` arithmetic."""
    resolved_isin = isin or (primary.isin if primary else secondary.isin if secondary else "")
    resolved_date = session_date or (primary.session_date if primary else secondary.session_date if secondary else None)
    if not resolved_isin or resolved_date is None:
        raise ValueError("isin and session_date are required when both bars are None")
    if primary is not None and secondary is not None:
        if primary.isin != secondary.isin or primary.session_date != secondary.session_date:
            raise ValueError("primary and secondary bars must share isin and session_date")

    if primary is None and secondary is None:
        return BarReconciliationResult(
            isin=resolved_isin,
            session_date=resolved_date,
            status=ReconciliationStatus.BOTH_MISSING_UNCONFIRMED,
            primary_close=None,
            secondary_close=None,
            abs_diff=None,
            rel_diff=None,
            ratio=None,
            primary_source=None,
            secondary_source=None,
            note="Both sources lack a bar; session status remains unconfirmed (never inferred closed).",
        )
    if primary is None:
        return BarReconciliationResult(
            isin=resolved_isin,
            session_date=resolved_date,
            status=ReconciliationStatus.PRIMARY_MISSING_SECONDARY_PRESENT,
            primary_close=None,
            secondary_close=secondary.close,
            abs_diff=None,
            rel_diff=None,
            ratio=None,
            primary_source=None,
            secondary_source=secondary.source,
            note="Secondary bar available for research cross-check; primary source missing.",
        )
    if secondary is None:
        return BarReconciliationResult(
            isin=resolved_isin,
            session_date=resolved_date,
            status=ReconciliationStatus.SECONDARY_MISSING,
            primary_close=primary.close,
            secondary_close=None,
            abs_diff=None,
            rel_diff=None,
            ratio=None,
            primary_source=primary.source,
            secondary_source=None,
            note="Primary bar present; secondary source missing.",
        )

    if not rounding_tolerance.is_finite() or rounding_tolerance < 0:
        raise ValueError("rounding_tolerance must be finite and non-negative")

    abs_diff = abs(secondary.close - primary.close)
    rel_diff = abs_diff / primary.close
    ratio = secondary.close / primary.close

    if abs_diff == 0:
        status = ReconciliationStatus.MATCH
        note = "Exact close agreement."
    elif abs_diff <= rounding_tolerance and rel_diff <= Decimal("0.05"):
        status = ReconciliationStatus.ROUNDING_DIFF
        note = f"Close within rounding tolerance ({rounding_tolerance})."
    elif _is_likely_split_ratio(ratio):
        status = ReconciliationStatus.SPLIT_OR_BASIS_DIFF
        note = f"Close ratio {ratio:.4f} matches a common split or adjustment-basis factor."
    else:
        status = ReconciliationStatus.PRICE_CONFLICT
        note = f"Unresolved close disagreement (abs={abs_diff}, ratio={ratio:.4f})."

    return BarReconciliationResult(
        isin=resolved_isin,
        session_date=resolved_date,
        status=status,
        primary_close=primary.close,
        secondary_close=secondary.close,
        abs_diff=abs_diff,
        rel_diff=rel_diff,
        ratio=ratio,
        primary_source=primary.source,
        secondary_source=secondary.source,
        note=note,
    )


def _index_by_date(bars: Sequence[BarObservation], *, isin: str, label: str) -> dict[date, BarObservation]:
    indexed: dict[date, BarObservation] = {}
    for bar in bars:
        if bar.isin != isin:
            continue
        if bar.session_date in indexed:
            raise ValueError(f"duplicate session_date {bar.session_date} in {label} bars for {isin}")
        indexed[bar.session_date] = bar
    return indexed


def reconcile_series(
    primary_bars: Sequence[BarObservation],
    secondary_bars: Sequence[BarObservation],
    *,
    isin: str,
    rounding_tolerance: Decimal = Decimal("0.01"),
) -> SeriesReconciliationSummary:
    """Reconcile two dated sequences of bars by session_date without synthetic filling."""
    by_primary = _index_by_date(primary_bars, isin=isin, label="primary")
    by_secondary = _index_by_date(secondary_bars, isin=isin, label="secondary")
    all_dates = sorted(by_primary.keys() | by_secondary.keys())

    counts = {status: 0 for status in ReconciliationStatus}
    results: list[BarReconciliationResult] = []
    conflicts: list[BarReconciliationResult] = []
    for day in all_dates:
        res = reconcile_bar(
            by_primary.get(day),
            by_secondary.get(day),
            isin=isin,
            session_date=day,
            rounding_tolerance=rounding_tolerance,
        )
        counts[res.status] += 1
        results.append(res)
        if res.status in {ReconciliationStatus.SPLIT_OR_BASIS_DIFF, ReconciliationStatus.PRICE_CONFLICT}:
            conflicts.append(res)

    return SeriesReconciliationSummary(
        isin=isin,
        total_dates=len(all_dates),
        counts=counts,
        conflicts=tuple(conflicts),
        results=tuple(results),
    )


__all__ = [
    "BarObservation",
    "BarReconciliationResult",
    "COMMON_SPLIT_RATIOS",
    "ReconciliationStatus",
    "SeriesReconciliationSummary",
    "reconcile_bar",
    "reconcile_series",
]
