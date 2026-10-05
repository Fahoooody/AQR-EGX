"""Hand-checked scoring metrics."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from egxlab.contracts import EvidenceStatus, ForecastDistribution, ForecastTarget, Origin
from egxlab.research import scoring as SC


def test_pinball_hand_values():
    assert SC.pinball_loss(10, 8, 0.9) == pytest.approx(1.8)
    assert SC.pinball_loss(10, 8, 0.1) == pytest.approx(0.2)
    assert SC.pinball_loss(6, 8, 0.9) == pytest.approx(0.2)
    assert SC.pinball_loss(6, 8, 0.1) == pytest.approx(1.8)
    np.testing.assert_allclose(SC.pinball_loss([10, 6], [8, 8], 0.5), [1.0, 1.0])


def test_interval_coverage_hand_values():
    out = SC.interval_coverage([1, 5, 10, np.nan], [0, 0, 0, 0], [2, 4, 10, 1])
    assert out == {"n": 3, "coverage": pytest.approx(2 / 3), "mean_width": pytest.approx(16 / 3)}


def test_crps_approximation_hand_values():
    assert SC.crps_weights([0.05, 0.25, 0.5, 0.75, 0.95]) == pytest.approx([0.15, 0.225, 0.25, 0.225, 0.15])
    q = {"q05": -2.0, "q25": -1.0, "q50": 0.0, "q75": 1.0, "q95": 2.0}
    # pinball: .1, .25, 0, .25, .1 -> 2 * (.15*.1 + .225*.25*2 + .15*.1) = .285
    assert SC.crps_from_quantiles(0.0, q) == pytest.approx(0.285)
    assert SC.crps_from_quantiles(3.0, {"q50": 1.0}) == pytest.approx(2.0)     # point mass: |y - x|


def test_evaluate_mature_log_return_target_and_counts():
    S = [date(2026, 2, 1) + timedelta(days=i) for i in range(6)]
    t0 = datetime(2026, 3, 1, tzinfo=timezone.utc)
    panel = pd.DataFrame({"A": [100.0, 101, 102, 103, 104, np.nan]}, index=S)
    mk = lambda fid, anchor, tgt, sec="A": ForecastDistribution(
        forecast_id=fid, security_id=sec, issued_at=t0, info_cutoff=t0, anchor_session=anchor, anchor_price=100,
        target=tgt, horizon_sessions=2, model_id="m", model_config_hash="h",
        quantiles={"q05": -0.1, "q50": 0.0, "q95": 0.1}, evidence_status=EvidenceStatus.CANDIDATE,
        origin=Origin.FIXTURE)
    fs = [mk("lr", S[0], ForecastTarget.LOG_RETURN), mk("tr", S[0], ForecastTarget.TOTAL_RETURN),
          mk("miss", S[3], ForecastTarget.LOG_RETURN), mk("nosec", S[0], ForecastTarget.LOG_RETURN, "B"),
          mk("unk", date(2026, 1, 1), ForecastTarget.LOG_RETURN)]
    res = SC.evaluate_mature(fs, panel, as_of=S[5])
    assert res.counts == dict(n_input=5, n_scored=1, n_immature=0, n_abstained=0, n_missing_realized=2,
                              n_unscoreable_target=1, n_anchor_unknown=1)
    row = res.rows.iloc[0]
    assert row["realized"] == pytest.approx(math.log(1.02)) and row["covered_90"] == 1.0
    assert row["pinball_q50"] == pytest.approx(0.5 * math.log(1.02))
    assert res.coverage_90 == {"n": 1, "coverage": 1.0, "mean_width": pytest.approx(0.2)}
    # callable source needs an explicit calendar
    with pytest.raises(ValueError):
        SC.evaluate_mature(fs, lambda s, d: 1.0, as_of=S[5])
