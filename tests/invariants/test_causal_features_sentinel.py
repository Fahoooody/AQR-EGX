"""Causal / look-ahead sentinels for features (modelled on Vibe-Trading's test_lookahead.py).

Panel level: for every whitelisted operator, poisoning all rows after a probe row (NaN or 1e10,
alternating by column) must not change the value at the probe row.
Store level: future sessions and revisions recorded after the knowledge cutoff must not change
any feature value, flag or input hash at the as-of session.
"""
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab.features import (FIELDS, OPS, FeatureSet, SpecError, baseline_feature_set, compute_snapshots, evaluate,
                             field, op, validate_expr)
from tests.unit.test_features_snapshots import AS_OF, CUTOFF, SESSIONS, T0, T_LATE, base_rows, seed_bars

pytestmark = pytest.mark.invariant

N_ROWS, N_SYMS, PROBE = 300, 10, 260
PERTURB_FROM = PROBE + 1      # Vibe uses a 10-row gap, which misses leaks shorter than 10 rows; we poison from the next row


def _panels(seed=0):
    rng = np.random.default_rng(seed)
    idx = [date(2024, 1, 1) + timedelta(days=i) for i in range(N_ROWS)]
    cols = [f"S{i}" for i in range(N_SYMS)]
    close = pd.DataFrame(100 + np.cumsum(rng.normal(0, 1, (N_ROWS, N_SYMS)), axis=0), index=idx, columns=cols).abs() + 1
    vol = pd.DataFrame(rng.integers(0, 50_000, (N_ROWS, N_SYMS)).astype(float), index=idx, columns=cols)
    return {"open": close.shift(1).bfill(), "high": close + 1, "low": (close - 1).abs() + .01, "close": close,
            "volume": vol, "value_traded": vol * close}


def _poison(panels):
    out = {}
    for k, df in panels.items():
        c = df.copy()
        for j in range(c.shape[1]):
            c.iloc[PERTURB_FROM:, j] = np.nan if j % 2 == 0 else 1e10
        out[k] = c
    return out


def _expr_for(name: str) -> dict:
    d = OPS[name]
    cl, vo = field("close"), field("volume")
    if d.kind == "ts":
        return op(name, *([cl, vo] if d.arity == 2 else [cl]), window=20)
    return op(name, *([cl, vo] if d.arity == 2 else [cl]))


@pytest.mark.parametrize("name", sorted(OPS))
def test_operator_value_at_probe_ignores_future_rows(name):
    e = _expr_for(name)
    base, bad = _panels(), _poison(_panels())
    a = evaluate(e, base).iloc[PROBE].to_numpy(float)
    b = evaluate(e, bad).iloc[PROBE].to_numpy(float)
    assert np.array_equal(np.isnan(a), np.isnan(b))
    np.testing.assert_allclose(a[~np.isnan(a)], b[~np.isnan(b)], rtol=1e-9, atol=1e-9)
    assert np.isfinite(a).any(), "sentinel must exercise real values, not an all-NaN row"


def test_baseline_features_ignore_future_rows_on_panel():
    for fname, e in baseline_feature_set().features.items():
        a = evaluate(e, _panels()).iloc[PROBE].to_numpy(float)
        b = evaluate(e, _poison(_panels())).iloc[PROBE].to_numpy(float)
        np.testing.assert_allclose(a, b, rtol=1e-9, atol=1e-9, equal_nan=True, err_msg=fname)


@pytest.mark.parametrize("name", ["cs_rank", "cs_zscore"])
def test_cross_sectional_ops_use_only_same_session_cross_section(name):
    e = op(name, field("close"))
    base = _panels()
    ref = evaluate(e, base).iloc[PROBE]
    other = {k: v.copy() for k, v in base.items()}
    for v in other.values():                                   # rewrite every row except the probe row
        keep = v.iloc[PROBE].copy()
        v.iloc[:, :] = np.random.default_rng(1).normal(50, 9, v.shape)
        v.iloc[PROBE] = keep
    np.testing.assert_allclose(evaluate(e, other).iloc[PROBE].to_numpy(float), ref.to_numpy(float), rtol=1e-12)
    # and it really is a cross-section: changing one security at the probe row moves the others' ranks
    moved = {k: v.copy() for k, v in base.items()}
    moved["close"].iloc[PROBE, 0] += 1e6
    assert not np.allclose(evaluate(e, moved).iloc[PROBE, 1:].to_numpy(float), ref.iloc[1:].to_numpy(float))


def test_spec_validator_rejects_unknown_ops_and_fields():
    for bad in ({"op": "ts_lead", "args": [field("close")], "window": 5},          # negative shift / forward ref
                {"op": "ref", "args": [field("close")], "window": -5},
                {"op": "eval", "args": [{"const": 1}]},
                {"field": "next_close"}):
        with pytest.raises(SpecError):
            validate_expr(bad)
    with pytest.raises(SpecError):
        validate_expr(op("ts_lag", field("close"), window=-1))
    with pytest.raises(SpecError):
        validate_expr(op("ts_delta", field("close"), window=0))    # lag 0 / lookahead-ban analogue
    assert set(FIELDS) == {"open", "high", "low", "close", "volume", "value_traded"}


# ------------------------------------------------------------------ store level
def _snap_view(snaps):
    return {s.security_id: (s.values, s.input_hash, s.coverage_flags, s.snapshot_id) for s in snaps}


def _store_with_future(store, monkeypatch):
    rows = base_rows()
    seed_bars(store, monkeypatch, rows, T0, "obs_base")
    # sessions AFTER the as-of session, already recorded before the cutoff
    fut = [(s, AS_OF + timedelta(days=i), 10.0 + i, 1, 10.0 + i) for i in range(1, 4) for s in ("AAA", "BBB", "CCC")]
    seed_bars(store, monkeypatch, fut, T0, "obs_future")
    return store


def test_future_rows_and_future_revisions_do_not_change_features(store, monkeypatch):
    fs = baseline_feature_set()
    _store_with_future(store, monkeypatch)
    before = _snap_view(compute_snapshots(store, AS_OF, CUTOFF, fs, C.Origin.FIXTURE))
    # (1) mutate future sessions (revisions recorded before the cutoff) and add further future sessions
    mutate = [(s, AS_OF + timedelta(days=i), 1e9, 7, 7e9) for i in range(1, 4) for s in ("AAA", "BBB", "CCC")]
    mutate += [("AAA", AS_OF + timedelta(days=i), 5.0, 1, 5.0) for i in range(10, 14)]
    seed_bars(store, monkeypatch, mutate, T0 + timedelta(hours=2), "obs_future_rev")
    assert _snap_view(compute_snapshots(store, AS_OF, CUTOFF, fs, C.Origin.FIXTURE)) == before
    # (2) revisions and late-discovered rows recorded AFTER the cutoff, for past sessions
    late = [("AAA", SESSIONS[k], 1e6 + k, 1, 1e6) for k in (124, 120, 100, 70, 10)]
    late += [("CCC", AS_OF, 99.0, 1, 99.0)]                       # CCC's missing as-of bar discovered late
    late += [("BBB", SESSIONS[50], 12.0, 1, 12.0)]                # BBB history discovered late
    seed_bars(store, monkeypatch, late, T_LATE, "obs_late")
    assert _snap_view(compute_snapshots(store, AS_OF, CUTOFF, fs, C.Origin.FIXTURE)) == before


def test_positive_control_pre_cutoff_revision_is_visible_and_late_one_is_visible_with_later_cutoff(store, monkeypatch):
    fs = baseline_feature_set()
    _store_with_future(store, monkeypatch)
    before = _snap_view(compute_snapshots(store, AS_OF, CUTOFF, fs, C.Origin.FIXTURE))
    seed_bars(store, monkeypatch, [("AAA", AS_OF, 1e6, 1000, 1e9)], T_LATE, "obs_late")
    assert _snap_view(compute_snapshots(store, AS_OF, CUTOFF, fs, C.Origin.FIXTURE)) == before
    after = _snap_view(compute_snapshots(store, AS_OF, T_LATE + timedelta(hours=1), fs, C.Origin.FIXTURE))
    assert after["AAA"][0]["mom_20"] != before["AAA"][0]["mom_20"]      # the sentinel can detect a real change
    assert after["AAA"][1] != before["AAA"][1] and after["BBB"][:3] == before["BBB"][:3]   # snapshot_id differs by cutoff


def test_cross_sectional_feature_set_uses_only_same_session_rows(store, monkeypatch):
    cs = FeatureSet("cs_test", "1", {"close_rank": op("cs_rank", field("close")),
                                     "close_z": op("cs_zscore", field("close"))})
    _store_with_future(store, monkeypatch)
    before = compute_snapshots(store, AS_OF, CUTOFF, cs, C.Origin.FIXTURE)
    assert cs.uses_cross_section and cs.max_lookback == 0
    rank = {s.security_id: s.values["close_rank"] for s in before}
    # AAA is the largest close at as-of (100*1.01**124), BBB (174) > CCC missing at as-of
    assert rank["AAA"] == 1.0 and rank["BBB"] == 0.5 and rank["CCC"] is None
    # rewriting PAST sessions (recorded before cutoff) and future sessions changes nothing
    past = [(s, SESSIONS[k], 3.0 + k, 1, 1.0) for s in ("AAA", "BBB", "CCC") for k in (0, 50, 100, 123)]
    seed_bars(store, monkeypatch, past, T0 + timedelta(hours=3), "obs_past")
    after = compute_snapshots(store, AS_OF, CUTOFF, cs, C.Origin.FIXTURE)
    assert _snap_view(after) == _snap_view(before)
    # but another security's close in the SAME session does change the cross-section and every hash
    seed_bars(store, monkeypatch, [("AAA", AS_OF, 1.0, 1000, 1000.0)], T0 + timedelta(hours=4), "obs_same")
    moved = compute_snapshots(store, AS_OF, CUTOFF, cs, C.Origin.FIXTURE)
    assert {s.security_id: s.values["close_rank"] for s in moved}["BBB"] == 1.0
    assert all(m.input_hash != b.input_hash for m, b in zip(moved, before))
