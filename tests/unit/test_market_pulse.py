from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from egxlab.market.pulse import summarize_pulse
from egxlab.staging.bar_reconciliation import BarObservation


def test_pulse_compares_common_dates_and_excludes_the_measured_day_from_volume():
    start = date(2026, 10, 1)
    days = [start + timedelta(days=i) for i in range(21)]

    def bar(isin, day, close=10, volume=10, basis="UNSPECIFIED"):
        return BarObservation(isin, day, Decimal(close), Decimal(volume) if volume is not None else None,
                              "EGX_OFFICIAL", datetime(2026, 11, 1, tzinfo=timezone.utc), "a" * 64, basis)

    histories = {
        "up": {day: bar("up", day, 11 if day == days[-1] else 10, 25 if day == days[-1] else 10)
               for day in days},
        "down": {days[-2]: bar("down", days[-2]), days[-1]: bar("down", days[-1], 9)},
        "flat": {day: bar("flat", day) for day in days},
        "missing_prior": {days[-3]: bar("missing_prior", days[-3]), days[-1]: bar("missing_prior", days[-1], 12)},
        "different_basis": {days[-2]: bar("different_basis", days[-2]),
                            days[-1]: bar("different_basis", days[-1], 20, basis="other")},
        "old": {day: bar("old", day) for day in days[:-1]},
        "zero_baseline": {day: bar("zero_baseline", day, volume=30 if day == days[-1] else 0) for day in days},
    }
    data = summarize_pulse(histories, equities=8, snapshot_file="snapshot.json")
    assert (data["observed_date"], data["previous_observed_date"]) == (days[-1], days[-2])
    assert (data["advancing"], data["declining"], data["unchanged"], data["breadth_coverage"]) == (1, 1, 2, 4)
    assert data["volume_coverage"] == 2
    assert data["unusual_count"] == 1
    assert data["unusual"] == [{"isin": "up", "volume": "25", "median_volume": "10", "multiple": "2.5"}]
    assert data["equities"] == 8


def test_empty_pulse_has_no_inferred_date_or_coverage():
    data = summarize_pulse({}, equities=5, snapshot_file="snapshot.json")
    assert data["observed_date"] is None
    assert data["previous_observed_date"] is None
    assert data["breadth_coverage"] == data["volume_coverage"] == 0
    assert data["unusual"] == []
