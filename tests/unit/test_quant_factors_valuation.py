"""Factor evaluation (``quant.factors``) and valuation scenarios (``quant.valuation``): factors are causal, a planted
momentum effect is detected, masked windows are excluded, exposures load on the market; DCF, DDM and multiples
match hand arithmetic and the Gordon condition is enforced."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import factors as F
from egxlab.quant import valuation as V
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions, synthetic_panel
from egxlab.quant.workbench import MethodRefused, run_experiment, validate_params


def _fp(**kw):
    return validate_params(F.SPEC, kw)


def _vp(**kw):
    return validate_params(V.SPEC, kw)


def test_factors_are_causal():
    panel = synthetic_panel(seed=2, n_assets=5, n_sessions=300)
    d = panel.sessions[200]
    later = panel.close.copy()
    later.loc[[x for x in later.index if x > d]] *= 3.0
    vol = panel.volume.copy()
    vol.loc[[x for x in vol.index if x > d]] *= 7.0
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, vol)
    a, b = F.factor_panels(panel, _fp(lookback=40, skip=2)), F.factor_panels(other, _fp(lookback=40, skip=2))
    for k in a:
        pd.testing.assert_frame_equal(a[k].loc[:d], b[k].loc[:d])


def test_a_planted_cross_sectional_effect_is_detected():
    """Assets whose recent return is high keep a positive drift for the rest of the block: momentum IC is positive."""
    rng = np.random.default_rng(0)
    n, T = 12, 900
    drift = np.zeros(n)
    r = np.zeros((T, n))
    for t in range(T):
        if t % 60 == 0:                                                  # drift persists 60 sessions
            drift = rng.normal(0, 0.002, n)
        r[t] = drift + rng.normal(0, 0.01, n)
    s = sun_thu_sessions(pd.Timestamp("2023-01-01").date(), T)
    c = pd.DataFrame(50 * np.exp(np.cumsum(r, axis=0)), index=pd.Index(s, name="session"), columns=[f"S{i}" for i in range(n)])
    panel = ResearchPanel("SYNTHETIC", c, pd.DataFrame(False, index=c.index, columns=c.columns))
    res = F.run(panel, _fp(lookback=10, skip=0, horizons=[5], rebalance=7), None, None)
    ic = res.artifacts["ic_summary"].set_index("factor")
    assert ic.loc["momentum", "ic_mean"] > 0.1 and ic.loc["momentum", "ic_t"] > 2


def test_masks_and_gaps_are_excluded_and_exposures_load_on_the_market():
    panel = synthetic_panel(seed=4, n_assets=6, n_sessions=400, mask_prob=0.02, missing_prob=0.01)
    res = F.run(panel, _fp(lookback=40, skip=2), None, None)
    assert res.summary["withheld_returns_in_panel"] > 0
    assert (res.artifacts["ic_summary"]["points"] > 0).all()
    market = res.artifacts["exposures"].set_index("security")["beta_market_equal_weight"].dropna()
    assert len(market) >= 4 and market.between(0.3, 1.7).all()                # correlated assets load on the market


def test_dcf_and_ddm_match_hand_arithmetic():
    res = V.run(None, _vp(base_cash_flow=100, growth=0.1, years=2, terminal_growth=0.02, discount_rate=0.12,
                         net_debt=50, shares=10), None, None)
    f1, f2 = 110.0, 121.0
    tv = f2 * 1.02 / (0.12 - 0.02)
    ev = f1 / 1.12 + f2 / 1.12 ** 2 + tv / 1.12 ** 2
    assert res.summary["enterprise_value"] == pytest.approx(ev)
    assert res.summary["value_per_share"] == pytest.approx((ev - 50) / 10)
    mid = V.run(None, _vp(base_cash_flow=100, growth=0.1, years=2, terminal_growth=0.02, discount_rate=0.12, mid_year=True,
                         net_debt=0, shares=1), None, None)
    assert mid.summary["enterprise_value"] == pytest.approx(f1 / 1.12 ** 0.5 + f2 / 1.12 ** 1.5 + tv / 1.12 ** 1.5)
    ddm = V.run(None, _vp(method="ddm", base_cash_flow=2.0, growth=0.0, years=1, terminal_growth=0.0, discount_rate=0.1),
                None, None)
    assert ddm.summary["value_per_share"] == pytest.approx(20.0)                          # a perpetuity of 2 at 10%
    grid = res.artifacts["sensitivity_per_share"]
    assert grid.shape == (7, 7) and grid.iloc[3, 3] == pytest.approx(res.summary["value_per_share"])
    with pytest.raises(MethodRefused, match="must exceed terminal growth"):
        V.run(None, _vp(discount_rate=0.03, terminal_growth=0.03), None, None)


def test_a_gordon_condition_break_is_recorded_as_a_refusal_not_a_failure(tmp_path):
    """The parameter domain rejects r <= gt, so the register must say REFUSED (the method declined its inputs), not
    FAILED (something broke). Found in the P4 walkthrough: the same input was filed as FAILED before this change."""
    rec, new = run_experiment(QuantHome(tmp_path / "q"), "valuation", panel_spec={"kind": "none"},
                              params={"discount_rate": 0.03, "terminal_growth": 0.03})
    assert new and rec.status == "REFUSED"
    assert rec.error == "discount rate 0.03 must exceed terminal growth 0.03 (Gordon terminal value)"


def test_multiples_and_workbench_labelling(tmp_path):
    rel = V.run(None, _vp(method="relative", multiple_type="ev_ebitda", metric=50, peer_multiples=[6, 8, 10, 12],
                          net_debt=100, shares=20, current_price=15), None, None)
    assert rel.summary["median_multiple"] == pytest.approx(9.0)
    assert rel.summary["value_per_share"] == pytest.approx((50 * 9 - 100) / 20)
    assert rel.summary["value_vs_hypothetical_price"] == pytest.approx(((50 * 9 - 100) / 20) / 15 - 1)
    rec, new = run_experiment(QuantHome(tmp_path / "q"), "valuation", panel_spec={"kind": "none"}, params={})
    assert rec.status == "SUCCEEDED" and rec.origin == "HYPOTHETICAL_INPUTS" and new
    assert "HYPOTHETICAL" in rec.summary["status"]
