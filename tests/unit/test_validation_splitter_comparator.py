"""Tests for mixed-horizon label-end disjointness, CPCV, and splitter comparison (`research.validation`)."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from egxlab.research import validation as V


def _egx_sessions(n_days: int = 56) -> list[date]:
    start = date(2025, 1, 5)
    out = []
    for d in range(n_days):
        cur = start + timedelta(days=d)
        # Sun-Thu (weekday 6 is Sunday; 0..3 Mon-Thu) minus an irregular holiday (2025-01-16)
        if (cur.weekday() < 4 or cur.weekday() == 6) and cur != date(2025, 1, 16):
            out.append(cur)
    return out


def test_fixed_vs_mixed_horizon_comparator_detects_and_removes_overlaps():
    sessions = _egx_sessions(49)
    mixed_ends = [i + (6 if i % 2 == 1 else 2) for i in range(len(sessions))]

    comp = V.compare_splitter_regimes(
        sessions,
        train_size=8,
        test_size=3,
        min_horizon=2,
        mixed_label_end_idx=mixed_ends,
        cpcv_n_folds=5,
        cpcv_n_test_folds=2,
    )
    assert comp["cpcv_splits"] == 10
    rows = comp["walk_forward_rows"]
    assert len(rows) > 0
    assert all(r["fixed_horizon_overlaps"] == 0 for r in rows)
    assert sum(r["mixed_horizon_overlaps"] for r in rows) > 0
    for r in rows:
        assert r["safe_train"] + r["mixed_horizon_overlaps"] == r["naive_train"]
        assert r["safe_disjoint"] is True
        assert r["fold_membership_sha256"]

    # Deterministic repeat run produces identical fold membership digests and counts
    comp2 = V.compare_splitter_regimes(
        sessions,
        train_size=8,
        test_size=3,
        min_horizon=2,
        mixed_label_end_idx=mixed_ends,
        cpcv_n_folds=5,
        cpcv_n_test_folds=2,
    )
    assert comp2["fold_membership_digest"] == comp["fold_membership_digest"]
    assert comp2["walk_forward_rows"] == rows


def test_label_end_audit_and_combinatorial_purged_cv_disjointness():
    sessions = _egx_sessions(49)
    n = len(sessions)
    # Mixed label ends: odd observations look 6 sessions ahead, even look 2 sessions ahead
    mixed_ends = [i + (6 if i % 2 == 1 else 2) for i in range(n)]

    # Rolling/expanding walk-forward with explicit label ends leaves no overlap
    wf = V.purged_walk_forward_label_ends(sessions, mixed_ends, n_folds=4, embargo=1, min_train=6)
    assert len(wf) == 4
    for f in wf:
        cutoff_idx = max(f.train_idx) if f.train_idx else None
        assert f.training_cutoff is not None
        cut_pos = sessions.index(f.training_cutoff)
        audit = V.check_label_end_disjointness(f.train_idx, f.test_idx, mixed_ends, training_cutoff_idx=cut_pos)
        assert audit.disjoint and audit.overlaps == ()
        for t in f.train_idx:
            assert mixed_ends[t] <= cut_pos

    # Combinatorial purged CV: C(5, 2) = 10 splits, strictly disjoint information windows on every split
    cpcv = V.combinatorial_purged_cv(sessions, mixed_ends, n_folds=5, n_test_folds=2, embargo=1)
    assert len(cpcv) == 10
    seen_test_tuples = set()
    for split in cpcv:
        assert split.test_idx
        seen_test_tuples.add(split.test_idx)
        audit = V.check_label_end_disjointness(split.train_idx, split.test_idx, mixed_ends)
        assert audit.disjoint and audit.overlaps == ()
        assert set(split.train_idx).isdisjoint(split.test_idx)
    assert len(seen_test_tuples) == 10


def test_post_split_test_mutation_cannot_affect_safe_train_features():
    sessions = _egx_sessions(49)
    n = len(sessions)
    mixed_ends = [i + (6 if i % 2 == 1 else 2) for i in range(n)]
    wf = V.purged_walk_forward_label_ends(sessions, mixed_ends, n_folds=3, embargo=0, min_train=8)
    rng = np.random.default_rng(617)
    prices = 100.0 + np.cumsum(rng.normal(0.0, 1.0, size=n))

    for f in wf:
        test_start = min(f.test_idx)
        mutated = prices.copy()
        mutated[test_start:] += 1000.0
        # Realised forward returns over each training interval [t, label_end_idx[t]] are unchanged
        orig_rets = np.array([prices[mixed_ends[t]] / prices[t] - 1.0 for t in f.train_idx])
        mut_rets = np.array([mutated[mixed_ends[t]] / mutated[t] - 1.0 for t in f.train_idx])
        np.testing.assert_allclose(orig_rets, mut_rets, atol=1e-12)


def test_rejects_invalid_label_end_array():
    sessions = _egx_sessions(25)
    with pytest.raises(ValueError, match="length"):
        V.check_label_end_disjointness([0, 1], [5, 6], [2, 3])
    with pytest.raises(ValueError, match="before"):
        V.check_label_end_disjointness([0], [5], [i - 1 if i == 0 else i for i in range(len(sessions))])
