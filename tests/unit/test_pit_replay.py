"""Offline unit tests for T-081: Point72 CSP-style offline point-in-time replay.

Verifies bounded event-stream replay across multiple cutoffs with:
1. Normal on-time market updates and disclosure events.
2. Late-arriving events (event_timestamp <= cutoff_1 < known_from <= cutoff_2).
3. Later corrections/restatements (supersedes_event_id with revision_number=2 arriving after cutoff_2).
4. Strict cutoff invariance: adding later corrections or future events never changes earlier cutoff outputs
   or SHA-256 snapshot digests.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from egxlab.research.pit_replay import (
    ReplayDisclosureEvent,
    ReplayMarketEvent,
    run_pit_replay,
    verify_cutoff_invariance,
)

CAIRO_OFFSET = timezone(timedelta(hours=2))


def _sample_stream() -> list[ReplayMarketEvent | ReplayDisclosureEvent]:
    return [
        # Bar 1: COMI 2026-10-01 on time before cutoff_1
        ReplayMarketEvent(
            event_id="mkt_comi_20261001_v1",
            symbol="COMI",
            session="2026-10-01",
            event_timestamp=datetime(2026, 10, 1, 14, 30, tzinfo=CAIRO_OFFSET),
            known_from=datetime(2026, 10, 1, 15, 0, tzinfo=CAIRO_OFFSET),
            close_price=82.5,
            volume=1500000,
        ),
        # Disclosure v1 before cutoff_1
        ReplayDisclosureEvent(
            event_id="disc_comi_q3_v1",
            symbol="COMI",
            fiscal_period="2026Q3",
            metric_name="net_income",
            metric_value=12500.0,
            currency="EGP",
            reporting_basis="CONSOLIDATED",
            event_timestamp=datetime(2026, 10, 1, 16, 0, tzinfo=CAIRO_OFFSET),
            known_from=datetime(2026, 10, 1, 17, 0, tzinfo=CAIRO_OFFSET),
            revision_number=1,
        ),
        # Late arrival: HRHO Q3 released 16:30 on 2026-10-01, observed late on 2026-10-02 09:30 (after cutoff_1)
        ReplayDisclosureEvent(
            event_id="disc_hrho_q3_late_v1",
            symbol="HRHO",
            fiscal_period="2026Q3",
            metric_name="net_income",
            metric_value=910.0,
            currency="EGP",
            reporting_basis="CONSOLIDATED",
            event_timestamp=datetime(2026, 10, 1, 16, 30, tzinfo=CAIRO_OFFSET),
            known_from=datetime(2026, 10, 2, 9, 30, tzinfo=CAIRO_OFFSET),
            revision_number=1,
        ),
        # Later correction: COMI Q3 net_income restated on 2026-10-03 11:00 (after cutoff_2, before cutoff_3)
        ReplayDisclosureEvent(
            event_id="disc_comi_q3_v2",
            symbol="COMI",
            fiscal_period="2026Q3",
            metric_name="net_income",
            metric_value=12100.0,
            currency="EGP",
            reporting_basis="CONSOLIDATED",
            event_timestamp=datetime(2026, 10, 1, 16, 0, tzinfo=CAIRO_OFFSET),
            known_from=datetime(2026, 10, 3, 11, 0, tzinfo=CAIRO_OFFSET),
            revision_number=2,
            supersedes_event_id="disc_comi_q3_v1",
        ),
        # Bar 2 arriving before cutoff_3
        ReplayMarketEvent(
            event_id="mkt_comi_20261004_v1",
            symbol="COMI",
            session="2026-10-04",
            event_timestamp=datetime(2026, 10, 4, 14, 30, tzinfo=CAIRO_OFFSET),
            known_from=datetime(2026, 10, 4, 15, 0, tzinfo=CAIRO_OFFSET),
            close_price=83.1,
            volume=1100000,
        ),
    ]


def test_pit_replay_handles_late_arrival_and_correction_across_cutoffs() -> None:
    stream = _sample_stream()
    cutoff_1 = datetime(2026, 10, 1, 20, 0, tzinfo=CAIRO_OFFSET)
    cutoff_2 = datetime(2026, 10, 2, 12, 0, tzinfo=CAIRO_OFFSET)
    cutoff_3 = datetime(2026, 10, 4, 18, 0, tzinfo=CAIRO_OFFSET)

    report = run_pit_replay(stream, [cutoff_1, cutoff_2, cutoff_3])
    snap1, snap2, snap3 = report.snapshots

    # Cutoff 1: only initial COMI price and v1 disclosure; HRHO late event is hidden despite earlier event_timestamp
    assert snap1.market_prices[("COMI", "2026-10-01")]["close_price"] == pytest.approx(82.5)
    assert snap1.disclosures[("COMI", "2026Q3", "net_income")]["metric_value"] == pytest.approx(12500.0)
    assert ("HRHO", "2026Q3", "net_income") not in snap1.disclosures
    assert "disc_hrho_q3_late_v1" in snap1.excluded_future_event_ids
    assert "disc_comi_q3_v2" in snap1.excluded_future_event_ids

    # Cutoff 2: late HRHO disclosure is now visible with lag recorded; COMI still reflects original 12500.0 (not v2)
    assert snap2.disclosures[("HRHO", "2026Q3", "net_income")]["metric_value"] == pytest.approx(910.0)
    assert snap2.disclosures[("HRHO", "2026Q3", "net_income")]["late_arrival_lag_seconds"] > 0
    assert snap2.disclosures[("COMI", "2026Q3", "net_income")]["metric_value"] == pytest.approx(12500.0)

    # Cutoff 3: COMI restated to 12100.0 (revision 2) and Bar 2 visible; v1 marked superseded
    assert snap3.disclosures[("COMI", "2026Q3", "net_income")]["metric_value"] == pytest.approx(12100.0)
    assert snap3.disclosures[("COMI", "2026Q3", "net_income")]["revision_number"] == 2
    assert "disc_comi_q3_v1" in snap3.superseded_event_ids
    assert snap3.market_prices[("COMI", "2026-10-04")]["close_price"] == pytest.approx(83.1)


def test_later_corrections_never_alter_earlier_cutoff_snapshots() -> None:
    stream = _sample_stream()
    cutoff_1 = datetime(2026, 10, 1, 20, 0, tzinfo=CAIRO_OFFSET)
    cutoff_2 = datetime(2026, 10, 2, 12, 0, tzinfo=CAIRO_OFFSET)

    assert verify_cutoff_invariance(stream, cutoff_1) is True
    assert verify_cutoff_invariance(stream, cutoff_2) is True

    # Naive timezone must fail closed
    with pytest.raises(ValueError, match="timezone-aware"):
        run_pit_replay(stream, [datetime(2026, 10, 1, 20, 0)])
