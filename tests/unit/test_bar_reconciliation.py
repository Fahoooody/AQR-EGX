from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from egxlab.staging.bar_reconciliation import (
    BarObservation,
    ReconciliationStatus,
    reconcile_bar,
    reconcile_series,
)


def _bar(isin: str, day: date, close: str, source: str) -> BarObservation:
    return BarObservation(
        isin=isin,
        session_date=day,
        close=Decimal(close),
        volume=Decimal("1000"),
        source=source,
        retrieved_at_utc=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc),
        raw_sha256="a" * 64,
    )


def test_reconcile_bar_covers_match_rounding_wkol_split_and_missing_without_closure_inference():
    d = date(2026, 11, 26)
    exact = reconcile_bar(_bar("EGS1", d, "10.00", "EGX"), _bar("EGS1", d, "10.00", "EODHD"))
    assert exact.status == ReconciliationStatus.MATCH
    assert exact.abs_diff == Decimal("0.00")
    assert exact.infers_exchange_closure is False

    # KRDI/LUTS 2-decimal rounding case
    rounded = reconcile_bar(_bar("EGS02291C010", d, "2.504", "EGX"), _bar("EGS02291C010", d, "2.50", "EODHD"))
    assert rounded.status == ReconciliationStatus.ROUNDING_DIFF
    assert rounded.abs_diff == Decimal("0.004")

    # WKOL 2:3 split-basis case
    split = reconcile_bar(_bar("EGS01071C017", d, "30.00", "EGX"), _bar("EGS01071C017", d, "20.00", "EODHD"))
    assert split.status == ReconciliationStatus.SPLIT_OR_BASIS_DIFF
    assert split.ratio == Decimal("20.00") / Decimal("30.00")

    conflict = reconcile_bar(_bar("EGS2", d, "10.00", "EGX"), _bar("EGS2", d, "11.37", "EODHD"))
    assert conflict.status == ReconciliationStatus.PRICE_CONFLICT

    both_missing = reconcile_bar(None, None, isin="EGS2", session_date=d)
    assert both_missing.status == ReconciliationStatus.BOTH_MISSING_UNCONFIRMED
    assert both_missing.infers_exchange_closure is False


def test_reconcile_series_counts_statuses_and_preserves_conflicts():
    d1, d2, d3 = date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 26)
    p = [_bar("EGS1", d1, "10.00", "EGX"), _bar("EGS1", d2, "15.00", "EGX")]
    s = [_bar("EGS1", d1, "10.00", "EODHD"), _bar("EGS1", d2, "10.00", "EODHD"), _bar("EGS1", d3, "10.50", "EODHD")]
    summary = reconcile_series(p, s, isin="EGS1")
    assert summary.total_dates == 3
    assert summary.counts[ReconciliationStatus.MATCH] == 1
    assert summary.counts[ReconciliationStatus.SPLIT_OR_BASIS_DIFF] == 1
    assert summary.counts[ReconciliationStatus.PRIMARY_MISSING_SECONDARY_PRESENT] == 1
    assert len(summary.conflicts) == 1
    assert summary.infers_exchange_closure is False
