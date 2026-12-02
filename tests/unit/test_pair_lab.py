"""Any-pair lab (T-146 B11): cointegration detection, Johansen rank, Kalman tracking, PIT lakehouse inputs."""
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import pair_lab as PL
from egxlab.quant.workbench import MethodRefused
from tests.unit.investor_lake import START, fundamentals, make_home, with_fundamentals

UTC = timezone.utc
N = 500


def _idx(n=N):
    return [START + timedelta(days=i) for i in range(n)]


def _series(la, lb):
    ix = _idx(len(la))
    return pd.Series(np.exp(la), index=ix), pd.Series(np.exp(lb), index=ix)


def _coint_pair(seed=1):
    rng = np.random.default_rng(seed)
    lb = 3 + np.cumsum(rng.normal(0, 0.01, N))
    e = np.zeros(N)
    for t in range(1, N):
        e[t] = 0.8 * e[t - 1] + rng.normal(0, 0.01)          # stationary AR(1) spread, half-life ~3 sessions
    return 0.5 + 1.2 * lb + e, lb


def test_engle_granger_and_johansen_detect_a_cointegrated_pair():
    r = PL.analyse_pair(*_series(*_coint_pair()))
    assert r["engle_granger"]["cointegrated_5pct"] and r["engle_granger"]["p_value"] < 0.01
    assert r["johansen"]["rank_trace"] == 1 and r["johansen"]["rank_max_eig"] == 1
    assert r["ols_hedge_ratio"] == pytest.approx(1.2, abs=0.1)
    assert 1 < r["half_life_sessions"] < 8                      # AR(1) phi 0.8 -> ln(.5)/ln(.8) = 3.1
    assert r["z_spread"]["band"] == 2.0 and r["z_spread"]["window"] == 120
    assert r["z_spread"]["lower_band_spread"] < r["z_spread"]["upper_band_spread"]
    assert r["valuation_ratio"].startswith("UNKNOWN") and r["status"].startswith("SCREENING")


def test_two_random_walks_are_not_cointegrated():
    for seed in (2, 3, 4):
        rng = np.random.default_rng(seed)
        la, lb = (3 + np.cumsum(rng.normal(0, 0.01, N)) for _ in range(2))
        r = PL.analyse_pair(*_series(la, lb))
        assert not r["engle_granger"]["cointegrated_5pct"], seed
        assert r["johansen"]["rank_trace"] == 0, seed


def test_kalman_beta_tracks_a_planted_drift():
    rng = np.random.default_rng(5)
    lb = 3 + np.cumsum(rng.normal(0, 0.01, N))
    beta = np.linspace(1.0, 1.5, N)
    la = 0.2 + beta * (lb - lb.mean()) + rng.normal(0, 0.002, N)
    k = PL.analyse_pair(*_series(la, lb))["kalman"]
    assert k["beta_filtered_last"] == pytest.approx(1.5, abs=0.12)
    assert abs(k["beta_filtered"][int(N * 0.7)] - beta[int(N * 0.7)]) < 0.15       # tracks mid-sample too


def test_refusals():
    a, b = _series(*_coint_pair())
    with pytest.raises(MethodRefused, match="at least 60"):
        PL.analyse_pair(a.iloc[:30], b.iloc[:30])
    with pytest.raises(MethodRefused, match="window"):
        PL.analyse_pair(a, b, window=5)


def test_lakehouse_pair_is_point_in_time_reports_tiers_and_fundamentals(tmp_path, monkeypatch):
    la, lb = _coint_pair()
    home = make_home(tmp_path / "lake", {"AAA": [(float(np.exp(v)), 10) for v in la],
                                         "BBB": [(float(np.exp(v)), 10) for v in lb]}).home
    ts = datetime(2025, 1, 1, tzinfo=UTC) + timedelta(days=299, hours=23)        # bars 0..299 are public
    r = PL.pair_lab(home, "AAA", "BBB", ts)
    assert r["sessions"] == 300 and r["last_date"] == str(date(2025, 1, 1) + timedelta(days=299))
    assert r["tiers_used"] == ["C"] and r["valuation_ratio"].startswith("UNKNOWN")
    d, av = date(2024, 12, 31), datetime(2025, 1, 1, tzinfo=UTC)
    with_fundamentals(monkeypatch, fundamentals([
        ("AAA", "shares_outstanding", 100.0, d, av), ("AAA", "net_income", 50.0, d, av), ("AAA", "book_value", 400.0, d, av),
        ("BBB", "shares_outstanding", 10.0, d, av), ("BBB", "net_income", 20.0, d, av)]))
    r2 = PL.pair_lab(home, "AAA", "BBB", ts)
    assert r2["scorecard"]["book_value"] == {"a": 400.0, "b": None}                # fields present only; no zeros
    assert r2["valuation_ratio"]["pb"] is None and r2["valuation_ratio"]["pe"] > 0
    with pytest.raises(MethodRefused, match="no allowed-tier closes for ZZZ"):
        PL.pair_lab(home, "AAA", "ZZZ", ts)
    with pytest.raises(MethodRefused):
        PL.pair_lab(home, "AAA", "AAA", ts)
