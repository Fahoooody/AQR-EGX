"""compute_snapshots on a small hand-built FIXTURE store (hand-calculated expectations)."""
import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pandas as pd
import pytest

import egxlab.marketdata as md
from egxlab import contracts as C
from egxlab.features import baseline_feature_set, compute_snapshots
from egxlab.marketdata import Bar, put_bars
from tests.conftest import fixture_obs

T0 = datetime(2026, 9, 1, tzinfo=timezone.utc)        # first knowledge time of the base data
CUTOFF = datetime(2026, 9, 2, tzinfo=timezone.utc)
T_LATE = datetime(2026, 9, 3, tzinfo=timezone.utc)    # after CUTOFF
SESSIONS = [d.date() for d in pd.bdate_range("2026-01-01", periods=125)]
AS_OF = SESSIONS[-1]


def seed_bars(store, monkeypatch, rows, recorded_at, obs_id):
    """rows: iterable of (security_id, session, close, volume, value_traded); OHLC all = close."""
    monkeypatch.setattr(md, "utcnow", lambda: recorded_at)
    bars = [Bar(s, d, D(str(c)), D(str(c)), D(str(c)), D(str(c)), None if v is None else D(str(v)),
                None if vt is None else D(str(vt))) for s, d, c, v, vt in rows]
    return put_bars(store, bars, fixture_obs(obs_id), available_at=recorded_at)


def base_rows():
    rows = []
    for k, d in enumerate(SESSIONS):
        c = round(100 * 1.01 ** k, 6)
        vol = 0 if 110 <= k <= 114 else 1000          # 5 zero-volume sessions inside the last 20
        rows.append(("AAA", d, c, vol, c * vol))
        if k >= 95:                                    # BBB lists late: 30 sessions
            rows.append(("BBB", d, 50 + k, 2000, (50 + k) * 2000))
        if k <= 121:                                   # CCC stops trading 3 sessions before as-of
            rows.append(("CCC", d, 20.0, 500, 10000))
    return rows


@pytest.fixture
def seeded(store, monkeypatch):
    seed_bars(store, monkeypatch, base_rows(), T0, "obs_base")
    return store


def by_sec(snaps):
    return {s.security_id: s for s in snaps}


def test_full_history_security_hand_calculated(seeded):
    snaps = by_sec(compute_snapshots(seeded, AS_OF, CUTOFF, baseline_feature_set(), C.Origin.FIXTURE))
    a = snaps["AAA"]
    px = {k: round(100 * 1.01 ** k, 6) for k in range(125)}
    t = 124
    v = a.values
    assert v["mom_20"] == pytest.approx(math.log(px[t] / px[t - 20]), abs=1e-9)
    assert v["mom_60"] == pytest.approx(math.log(px[t] / px[t - 60]), abs=1e-9)
    assert v["mom_120"] == pytest.approx(math.log(px[t] / px[t - 120]), abs=1e-9)
    assert v["mom_120_skip5"] == pytest.approx(math.log(px[t - 5] / px[t - 120]), abs=1e-9)
    assert v["rev_5"] == pytest.approx(-math.log(px[t] / px[t - 5]), abs=1e-9)
    assert v["mom_20"] == pytest.approx(20 * math.log(1.01), abs=1e-6)
    assert v["vol_20"] == pytest.approx(0.0, abs=1e-6) and v["vol_60"] == pytest.approx(0.0, abs=1e-6)
    assert v["maxdd_60"] == 0.0                                 # monotone rising
    assert v["missing_bar_ratio_60"] == 0.0
    assert v["zero_volume_ratio_20"] == pytest.approx(5 / 20)   # sessions 110..114 within last 20 (105..124)
    adv = sum(px[k] * (0 if 110 <= k <= 114 else 1000) for k in range(105, 125)) / 20
    assert v["adv_20"] == pytest.approx(adv, rel=1e-9)
    assert a.coverage_flags == []
    assert a.origin == C.Origin.FIXTURE and a.knowledge_cutoff == CUTOFF and a.as_of_session == AS_OF
    assert a.feature_set == "baseline_v1" and len(a.input_hash) == 64


def test_late_listing_and_stale_security_are_flagged_not_filled(seeded):
    snaps = by_sec(compute_snapshots(seeded, AS_OF, CUTOFF, baseline_feature_set(), C.Origin.FIXTURE))
    b, c = snaps["BBB"], snaps["CCC"]
    assert "insufficient_history" in b.coverage_flags and "stale_last_bar" not in b.coverage_flags
    assert b.values["mom_20"] == pytest.approx(math.log((50 + 124) / (50 + 104)), abs=1e-12)
    assert b.values["mom_60"] is None and "nan:mom_60" in b.coverage_flags
    assert b.values["missing_bar_ratio_60"] == pytest.approx(30 / 60)   # sessions 65..94 had no BBB bar
    assert c.values["mom_20"] is None and "stale_last_bar" in c.coverage_flags    # no bar at as-of: not filled
    assert c.values["missing_bar_ratio_60"] == pytest.approx(3 / 60)
    assert c.values["adv_20"] is None
    assert c.values["rev_5"] is None


def test_deterministic_and_input_hash_tracks_inputs(seeded, monkeypatch):
    fs = baseline_feature_set()
    s1 = compute_snapshots(seeded, AS_OF, CUTOFF, fs, C.Origin.FIXTURE)
    s2 = compute_snapshots(seeded, AS_OF, CUTOFF, fs, C.Origin.FIXTURE)
    assert [x.model_dump() for x in s1] == [x.model_dump() for x in s2]
    # A revision recorded BEFORE the cutoff is an input: hash and value change; only that security.
    seed_bars(seeded, monkeypatch, [("AAA", SESSIONS[100], 777.0, 1000, 777000.0)], T0 + timedelta(hours=1), "obs_rev")
    s3 = by_sec(compute_snapshots(seeded, AS_OF, CUTOFF, fs, C.Origin.FIXTURE))
    old = by_sec(s1)
    assert s3["AAA"].input_hash != old["AAA"].input_hash and s3["AAA"].snapshot_id != old["AAA"].snapshot_id
    assert s3["AAA"].values["maxdd_60"] != old["AAA"].values["maxdd_60"]
    assert s3["BBB"].input_hash == old["BBB"].input_hash and s3["BBB"].values == old["BBB"].values


def test_origin_is_separated_and_naive_cutoff_rejected(seeded):
    assert compute_snapshots(seeded, AS_OF, CUTOFF, baseline_feature_set(), C.Origin.REAL) == []
    with pytest.raises(ValueError, match="timezone-aware"):
        compute_snapshots(seeded, AS_OF, datetime(2026, 9, 2), baseline_feature_set(), C.Origin.FIXTURE)


def test_empty_store_returns_nothing(store):
    assert compute_snapshots(store, AS_OF, CUTOFF, baseline_feature_set(), C.Origin.FIXTURE) == []


def test_as_of_without_any_bar_gives_all_missing_not_last_known_values(seeded):
    later = AS_OF + timedelta(days=3)       # no security has a bar for this session
    snaps = compute_snapshots(seeded, later, CUTOFF, baseline_feature_set(), C.Origin.FIXTURE)
    assert snaps and all(s.values["mom_20"] is None and "stale_last_bar" in s.coverage_flags for s in snaps)
