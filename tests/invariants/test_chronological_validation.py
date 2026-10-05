"""Chronological-validation invariants: purge, embargo, label maturity, train-only
transforms, holdout auditing, maturity-gated scoring, point-in-time baselines."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from egxlab.contracts import EvidenceStatus, ForecastDistribution, ForecastTarget, Origin
from egxlab.forecast import baselines as B
from egxlab.research import scoring as SC
from egxlab.research import validation as V

pytestmark = pytest.mark.invariant

# 20 trading sessions with irregular gaps (holidays/weekends) - no weekday arithmetic.
S = [date(2026, 1, 4) + timedelta(days=d) for d in
     (0, 1, 2, 3, 4, 7, 8, 9, 10, 14, 15, 16, 17, 18, 21, 22, 23, 24, 25, 28)]
T0 = datetime(2026, 3, 1, tzinfo=timezone.utc)


def test_walk_forward_explicit_indices_purge_and_maturity():
    # h=2, min_train=6 -> first test starts at 8; sessions 8..19 cut into 3 blocks of 4.
    folds = V.purged_walk_forward(S, label_horizon=2, n_folds=3, embargo=0, min_train=6)
    f0, f1, f2 = folds
    assert f0.test_idx == (8, 9, 10, 11)
    assert f0.train_idx == (0, 1, 2, 3, 4, 5)          # t+2 <= 7 (cutoff = session before test)
    assert f0.purged_idx == (6, 7)                     # labels [6,8],[7,9] touch the test block
    assert f0.training_cutoff == S[7]
    assert f1.test_idx == (12, 13, 14, 15) and f1.train_idx == tuple(range(0, 10))
    assert f1.purged_idx == (10, 11)
    # last block: labels of 18, 19 would end at 20, 21 - beyond the data -> immature, not scored
    assert f2.test_idx == (16, 17) and f2.immature_test_idx == (18, 19)
    assert f2.train_idx == tuple(range(0, 14))
    for f in folds:
        a = min(f.test_idx)
        for t in f.train_idx:
            assert t + 2 <= a - 1                       # maturity at the training cutoff
            assert S[t] < S[a]
        assert set(f.train_sessions).isdisjoint(f.test_sessions)


def test_kfold_purge_and_embargo_after_test_block():
    # 20 sessions, 4 folds of 5; fold 1 tests 5..9. h=2, embargo=3.
    f = V.purged_kfold(S, label_horizon=2, n_folds=4, embargo=3)[1]
    assert f.test_idx == (5, 6, 7, 8, 9)
    assert f.purged_idx == (3, 4, 10, 11, 18, 19)       # overlap before/after; 18,19 immature at data end
    assert f.embargoed_idx == (12, 13, 14)              # (e+h, e+h+embargo] = 12..14
    assert f.train_idx == (0, 1, 2, 15, 16, 17)
    for t in f.train_idx:                               # no overlap of [t,t+2] with any [s,s+2], s in test
        assert all(t + 2 < s or t > s + 2 for s in f.test_idx)


def test_fit_within_train_ignores_eval_rows():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(30, 3))
    tr, te = np.arange(0, 20), np.arange(20, 30)
    for tf in (V.Standardizer(), V.Winsorizer(0.1, 0.9)):
        _, _, fit_a = V.fit_within_train(tf, X, tr, te)
        X2 = X.copy()
        X2[te] = 1e6                                    # mutate evaluation rows
        _, xte2, fit_b = V.fit_within_train(tf, X2, tr, te)
        assert fit_a.params() == fit_b.params()
    # hand check of standardisation params on train rows
    np.testing.assert_allclose(fit_a.params()["lo"], np.quantile(X[:20], 0.1, axis=0))
    _, _, st = V.fit_within_train(V.Standardizer(), X, tr, te)
    np.testing.assert_allclose(st.mean_, X[:20].mean(axis=0))
    np.testing.assert_allclose(st.std_, X[:20].std(axis=0, ddof=1))
    with pytest.raises(ValueError):
        V.fit_within_train(V.Standardizer(), X, tr, np.array([19, 20]))


def test_holdout_guard_records_every_access():
    ticks = iter([T0, T0 + timedelta(hours=1)])
    research, guard = V.final_holdout(S, 5, clock=lambda: next(ticks))
    assert research == S[:15] and guard.n_sessions == 5
    assert guard.access_count == 0 and not guard.independence_consumed
    assert "2026" not in repr(guard)
    assert guard.access("researcher", "final check") == tuple(S[15:])
    guard.access("owner", "review")
    assert guard.access_count == 2 and guard.independence_consumed
    assert [(a.n, a.who, a.at) for a in guard.log] == [(1, "researcher", T0), (2, "owner", T0 + timedelta(hours=1))]
    # research labels cannot reach into the holdout: last research test labels are immature
    f = V.purged_walk_forward(research, 2, 1, 0, 6)[0]
    assert max(f.test_idx) + 2 <= len(research) - 1


def _fc(fid, anchor, h, q, status=EvidenceStatus.BASELINE):
    return ForecastDistribution(
        forecast_id=fid, security_id="SEC1", issued_at=T0, info_cutoff=T0, anchor_session=anchor, anchor_price=None,
        target=ForecastTarget.PRICE, horizon_sessions=h, model_id="m", model_config_hash="x",
        quantiles={} if status == EvidenceStatus.UNSUPPORTED else q, evidence_status=status, origin=Origin.FIXTURE,
        abstain_reason="r" if status == EvidenceStatus.UNSUPPORTED else None)


def test_scoring_uses_only_mature_forecasts():
    panel = pd.DataFrame({"SEC1": np.arange(100.0, 120.0)}, index=S)
    as_of = S[10]
    q = {"q05": 90.0, "q50": 100.0, "q95": 110.0}
    fs = [_fc("mature", S[5], 3, q),            # target S[8] <= as_of
          _fc("edge", S[7], 3, q),              # target S[10] == as_of -> mature
          _fc("immature", S[8], 3, q),          # target S[11] > as_of
          _fc("abst", S[2], 1, q, EvidenceStatus.UNSUPPORTED)]
    res = SC.evaluate_mature(fs, panel, as_of)
    assert res.counts["n_scored"] == 2 and res.counts["n_immature"] == 1 and res.counts["n_abstained"] == 1
    assert list(res.rows["forecast_id"]) == ["mature", "edge"]
    assert list(res.rows["realized"]) == [108.0, 110.0]
    # future rows (after as_of) cannot change the result
    p2 = panel.copy()
    p2.loc[S[11]:, "SEC1"] = -1.0
    assert SC.evaluate_mature(fs, p2, as_of).rows.equals(res.rows)


def test_baseline_unchanged_by_rows_after_anchor():
    rng = np.random.default_rng(7)
    idx = [date(2025, 1, 1) + timedelta(days=i) for i in range(200)]
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 200))), index=idx)
    anchor = idx[150]
    kw = dict(security_id="SEC1", anchor_session=anchor, horizon_sessions=5, issued_at=T0, info_cutoff=T0,
              origin=Origin.FIXTURE)
    mutated = close.copy()
    mutated.iloc[151:] = mutated.iloc[151:] * 3.0
    for fn in (B.no_change, B.empirical, B.drift_vol):
        a, b = fn(close, **kw), fn(mutated, **kw)
        assert a == b and a.evidence_status == EvidenceStatus.BASELINE
