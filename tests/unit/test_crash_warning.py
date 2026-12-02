"""Crash-warning model: labels, point-in-time features, filtered (never smoothed) regime probability, embargo, arithmetic."""
import inspect

import numpy as np
import pandas as pd
import pytest

from egxlab.research import crash_warning as CW

P = CW.CrashParams(min_train=250, min_stocks=5)
N = 700


def _panel(n=N, seed=1, calm_then_wild=False):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2015-01-01", periods=n)
    k = np.arange(n)
    sd = np.where(((k >= 200) & (k < 300)) | (k >= 450), 0.03, 0.008) if calm_then_wild else 0.01
    mkt = rng.normal(0, 1, n) * sd
    W = pd.DataFrame(mkt[:, None] + rng.normal(0, 0.01, (n, 12)), index=idx, columns=[f"S{i}" for i in range(12)])
    ill = pd.Series(np.abs(rng.normal(1, 0.1, n)), index=idx)
    return CW.Panel(W.mean(axis=1), W, ill, pd.Series(rng.normal(0, 0.002, n), index=idx))


def test_label_planted_crash():
    r = pd.Series(0.001, index=pd.bdate_range("2020-01-01", periods=200))
    r.iloc[100:110] = -0.03                      # about -26% over 10 sessions after a peak at position 99
    lab = CW.label_crashes(r, 0.15, 60)
    assert lab["y"].iloc[50:100].eq(1).all() and lab["y"].iloc[:30].eq(0).all()   # window [t, t+60] reaches the fall
    assert lab["y"].iloc[112:140].eq(0).all()                                     # the fall is behind them
    assert lab["y"].iloc[-60:].isna().all()                                       # window not fully observed
    assert lab["peak"].iloc[50:100].eq(99).all()
    assert len(CW.episodes(lab["y"], lab["peak"])) == 1
    assert CW.label_crashes(r, 0.30, 60)["y"].dropna().eq(0).all()                # no 30% fall


def test_features_point_in_time_and_filtered_only():
    pa = _panel(N + 100)
    short = CW.Panel(pa.r[:N], pa.W[:N], pa.illiq[:N], pa.fx_log[:N])
    f_long, f_short = CW.build_features(pa, P), CW.build_features(short, P)
    assert f_short["p_high_vol"].notna().sum() > 100 and f_short["garch_vol"].notna().sum() > 100
    pd.testing.assert_frame_equal(f_long.iloc[:N], f_short, check_exact=False, rtol=1e-9, atol=1e-12)
    src = inspect.getsource(CW)
    assert "smoothed_marginal" not in src and ".smooth(" not in src


def test_planted_regime_switch_filtered_t_value_does_not_move():
    pa = _panel(N + 100, calm_then_wild=True)
    short = CW.Panel(pa.r[:N], pa.W[:N], pa.illiq[:N], pa.fx_log[:N])
    a, b = CW.build_features(short, P)["p_high_vol"], CW.build_features(pa, P)["p_high_vol"].iloc[:N]
    np.testing.assert_allclose(a.dropna(), b.loc[a.dropna().index], rtol=1e-9)
    assert a.iloc[-30:].mean() > 0.8 and a.iloc[340:440].mean() < 0.2   # it finds the wild regime, from the past only


def test_walk_forward_embargo():
    idx = pd.bdate_range("2015-01-01", periods=600)
    feat = pd.DataFrame(np.random.default_rng(0).normal(size=(600, len(CW.FEATURES))), index=idx, columns=CW.FEATURES)
    lab = pd.DataFrame({"y": (np.arange(600) % 40 < 5).astype(float), "peak": np.arange(600.0)}, index=idx)
    lab.iloc[-60:] = np.nan
    wf = CW.walk_forward(feat, lab, P)
    assert wf["score"].notna().sum() > 100
    with pytest.raises(ValueError):
        CW.CrashParams(embargo=30)
    # the first test month's training rows all end >= embargo sessions before it
    s = next(s for s, _ in CW._months(idx, P.min_train))
    assert wf["score"].iloc[:s].isna().all()


def test_diagnostics_arithmetic():
    idx = pd.bdate_range("2020-01-01", periods=20)
    y = pd.Series([0, 0, 1, 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0.0], index=idx)
    peak = pd.Series(np.where(y == 1, [0, 0, 5, 5, 5, 0, 0, 0, 0, 0, 0, 14, 14] + [0] * 7, 0.0), index=idx)
    alarm = pd.Series(0.0, index=idx)
    alarm.iloc[[1, 3, 8]] = 1                    # day 3 catches episode 1 (lead 5-3=2); day 1 and 8 are false alarms; episode 2 missed
    score = pd.Series(np.where(alarm == 1, 0.8, 0.1), index=idx)
    r = CW.evaluate(y, peak, alarm, score)
    assert (r["episodes"], r["episodes_caught"], r["recall"]) == (2, 1, 0.5)
    assert (r["alarm_days"], r["false_alarm_days"], r["median_lead_sessions"]) == (3, 2, 2.0)
    assert r["false_alarm_rate"] == round(2 / 15, 4) and r["precision"] == round(1 / 3, 4)
    assert r["base_rate"] == 0.25 and r["brier_baseline_unconditional"] == round(0.25 * 0.75, 4)
    assert 0.5 < r["auc"] <= 1 and len(r["recall_wilson95"]) == 2


def test_embargo_excludes_unobserved_labels():
    idx = pd.bdate_range("2015-01-01", periods=400)
    feat = pd.DataFrame(np.random.default_rng(0).normal(size=(400, len(CW.FEATURES))), index=idx, columns=CW.FEATURES)
    s, e = next(iter(CW._months(idx, P.min_train)))
    y = np.zeros(400)
    y[s - 60:s] = 1                                     # positives only in the embargoed rows: training must not see them
    lab = pd.DataFrame({"y": y, "peak": np.arange(400.0)}, index=idx)
    assert CW.walk_forward(feat, lab, P)["score"].iloc[s:e].isna().all()
    y[s - 61] = 1
    lab = pd.DataFrame({"y": y, "peak": np.arange(400.0)}, index=idx)                                        # one fully observed positive appears: the month is now fitted
    assert CW.walk_forward(feat, lab, P)["score"].iloc[s:e].notna().all()
