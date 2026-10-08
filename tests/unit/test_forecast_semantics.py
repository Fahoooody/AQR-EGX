"""What the forecast ranges mean (audit F7). A stored 90%/50% range is a model-estimated interval: for the empirical model
it is the security's own past h-session price moves (historical-return quantiles, in sample); for the lognormal model it
is nominal coverage under that model's assumptions. Neither is a measured forecasting record. Measured coverage comes only
from matured, scored forecasts, and says its horizon, sample sizes and that it is pooled across securities."""
from __future__ import annotations

import pytest

from egxlab.api.service import ReadService


def card(model_id: str, label: str, h: int = 20, q05=80, q95=120) -> dict:
    return {"forecasts": {str(h): {"horizon_sessions": h, "anchor_price": 100, "model_id": model_id, "abstain_reason": None,
                                   "quantiles": {"q05": q05, "q25": 90, "q50": 100, "q75": 110, "q95": q95},
                                   "interval_label": label, "evidence_status": "BASELINE"}}}


PAST_CLAIMS = ("past outcomes", "past 20-session outcomes", "held about")


@pytest.mark.parametrize("model_id,label,basis,words", [
    ("baseline.empirical.v1", "central 90% predictive interval (empirical 20-session log returns, overlapping n=480)",
     "historical_return_quantiles", ("own past 20-session price moves", "not how often these forecasts were right")),
    ("baseline.lognormal.v1", "central 90% predictive interval (lognormal, trailing 250 1-session returns)",
     "lognormal_model", ("lognormal model", "nominal")),
    ("model.unknown.v9", "", "model_estimate", ("model-estimated", "nominal")),
])
def test_a_stored_range_is_described_as_a_model_estimate_never_as_a_measured_record(model_id, label, basis, words):
    f = ReadService._horizon(card(model_id, label), 20)
    assert f.kind == "90" and f.interval_basis == basis
    assert all(w in f.semantics for w in words), f.semantics
    assert not any(c in f.semantics for c in PAST_CLAIMS), f.semantics
    assert "central 90% interval" in f.semantics and "central 50% interval" in f.semantics


def test_a_fifty_percent_only_forecast_says_so_and_claims_no_record():
    f = ReadService._horizon(card("baseline.empirical.v1", "central 50% predictive interval", q05=None, q95=None), 20)
    assert f.kind == "50" and "central 50% interval" in f.semantics and "90%" in f.semantics
    assert not any(c in f.semantics for c in PAST_CLAIMS)


def test_no_matured_scored_forecasts_means_no_measured_coverage():
    assert ReadService._calibration({"n_scored": 0}, 20) is None
    assert ReadService._calibration({}, 20) is None


def test_measured_coverage_states_nominal_observed_horizon_samples_and_pooled_scope():
    cb = {"interval": "coverage_90", "nominal": 0.9, "empirical_coverage": 0.6, "n_scored": 120, "n_effective": 6}
    cal = ReadService._calibration(cb, 20)
    assert (cal.nominal, cal.empirical_coverage, cal.n_scored, cal.horizon) == (0.9, 0.6, 120, 20)
    assert cal.scope == "pooled_all_followed_securities" and cal.interval == "90" and cal.model
    assert "pooled across all followed securities" in cal.sample and "20-session horizon only" in cal.sample
    assert "not this security" in cal.sample and "other horizons" in cal.sample


def test_the_streamlit_fan_chart_names_its_ranges_as_model_estimates():
    # the older Streamlit view's chart legend said "about 90% of outcomes", a claim about how often prices end inside the
    # range; its ranges are model estimates with nominal coverage, like the terminal's (review of the F7 repair)
    import pandas as pd

    from egxlab.ui.charts import price_fan_figure
    hist = pd.DataFrame({"session": ["2025-08-17", "2025-08-18"], "close": [99.0, 100.0]})
    fig = price_fan_figure(hist, {"q05": 80, "q25": 90, "q50": 100, "q75": 110, "q95": 120}, 20, "AAA")
    names = [t.name for t in fig.data]
    assert "Central 90% interval (model-estimated)" in names and "Central 50% interval (model-estimated)" in names
    text = " ".join(str(x) for t in fig.data for x in (t.name, t.customdata) if x is not None).lower()
    assert "of outcomes" not in text and "wide range" not in text and "middle range" not in text
