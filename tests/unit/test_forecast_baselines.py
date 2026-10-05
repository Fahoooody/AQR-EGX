"""Baseline forecasters: abstention, support rule, monotone quantiles, hand-checked values."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from egxlab.contracts import EvidenceStatus, ForecastTarget, Origin, content_hash
from egxlab.forecast import baselines as B

T0 = datetime(2026, 3, 1, tzinfo=timezone.utc)
DAYS = [date(2025, 1, 1) + timedelta(days=i) for i in range(300)]


def series(n=300, seed=0):
    rng = np.random.default_rng(seed)
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, n))), index=DAYS[:n])


def kw(anchor, h=5):
    return dict(security_id="SEC1", anchor_session=anchor, horizon_sessions=h, issued_at=T0, info_cutoff=T0,
                origin=Origin.FIXTURE)


@pytest.mark.parametrize("n_eff,keys", [(3, []), (4, ["q25", "q50", "q75"]), (19, ["q25", "q50", "q75"]),
                                        (20, ["q05", "q25", "q50", "q75", "q95"])])
def test_support_rule(n_eff, keys):
    assert [B.qkey(t) for t in B.supported_levels(n_eff)] == keys


def test_no_change():
    s = series()
    f = B.no_change(s, **kw(DAYS[200]))
    assert f.quantiles == {"q50": pytest.approx(s.iloc[200])} and f.mean is None
    assert f.model_id == "baseline.no_change.v1" and f.evidence_status == EvidenceStatus.BASELINE
    assert f.target == ForecastTarget.PRICE and f.anchor_price == Decimal(repr(float(s.iloc[200])))
    assert f.model_config_hash == content_hash({"model": "no_change", "horizon_sessions": 5, "target": "PRICE"})


def test_empirical_matches_independent_computation():
    s, h, a = series(), 5, 200
    f = B.empirical(s, **kw(DAYS[a], h))
    hist = s.iloc[:a + 1]
    r = np.log(hist / hist.shift(h)).dropna().to_numpy()          # independent: pandas shift
    assert len(r) == a + 1 - h and f.sample_size == len(r)
    for key, tau in [("q05", .05), ("q25", .25), ("q50", .5), ("q75", .75), ("q95", .95)]:
        assert f.quantiles[key] == pytest.approx(s.iloc[a] * math.exp(np.quantile(r, tau)), rel=1e-12)
    assert f"effective independent ~n/h={len(r) // h}" in f.interval_label
    assert "central 90% predictive interval" in f.interval_label
    vals = [f.quantiles[k] for k in ("q05", "q25", "q50", "q75", "q95")]
    assert vals == sorted(vals)


def test_empirical_drops_tails_when_unsupported_and_abstains():
    s = series()
    # 130 closes, h=10: 120 windows, n_eff=12 -> quartiles only, no q05/q95
    f = B.empirical(s, **kw(DAYS[129], 10))
    assert set(f.quantiles) == {"q25", "q50", "q75"} and "q05/q95 unsupported" in f.interval_label
    # h=40: 90 windows, n_eff=2 -> abstain
    g = B.empirical(s, **kw(DAYS[129], 40))
    assert g.evidence_status == EvidenceStatus.UNSUPPORTED and not g.quantiles and "n_eff=2" in g.abstain_reason
    # min_history
    m = B.empirical(s, **kw(DAYS[100]))
    assert m.evidence_status == EvidenceStatus.UNSUPPORTED and "min_history 120" in m.abstain_reason


def test_stale_anchor_abstains_for_every_baseline():
    s = series()
    s.iloc[200] = np.nan                                           # no bar at the anchor session
    for fn in (B.no_change, B.empirical, B.drift_vol):
        f = fn(s, **kw(DAYS[200]))
        assert f.evidence_status == EvidenceStatus.UNSUPPORTED and "stale anchor" in f.abstain_reason
        assert f.quantiles == {} and f.anchor_price is None
    # anchor beyond the data (series ends earlier) is stale as well
    assert B.no_change(series(150), **kw(DAYS[160])).evidence_status == EvidenceStatus.UNSUPPORTED
    # calendar reindexing makes a missing session explicit
    cal = DAYS[:201]
    short = series().drop(DAYS[200])
    assert B.no_change(short, sessions=cal, **kw(DAYS[200])).abstain_reason.startswith("stale anchor")


def test_drift_vol_matches_lognormal_formula():
    s, h, a, lb = series(), 10, 260, 250
    f = B.drift_vol(s, lookback=lb, **kw(DAYS[a], h))
    r = np.diff(np.log(s.iloc[a - lb:a + 1].to_numpy()))
    mu, sd, p0 = r.mean(), r.std(ddof=1), s.iloc[a]
    assert len(r) == lb and f.sample_size == lb
    for key, tau in [("q05", .05), ("q50", .5), ("q95", .95)]:
        exp = p0 * math.exp(h * mu + NormalDist().inv_cdf(tau) * sd * math.sqrt(h))
        assert f.quantiles[key] == pytest.approx(exp, rel=1e-12)
    assert f.mean == pytest.approx(p0 * math.exp(h * mu + h * sd ** 2 / 2))
    assert f.model_id == "baseline.drift_vol.v1"


def test_drift_vol_skips_gaps():
    s = series()
    s.iloc[[100, 150]] = np.nan                                    # each removes 2 one-session returns
    f = B.drift_vol(s, lookback=250, **kw(DAYS[260]))
    assert f.sample_size == 250 - 4
