"""T-005: the EPO repair (T-004 F-1, F-2, F-6, F-7 and the D-2 relabel) - boundaries, status semantics, labels, versions.

Rule under test (``docs/tasks/T-005-epo-repair.md`` D-a): with ``tilt = Sigma_s^-1 mu_s`` and ``s = sum(tilt)``,

    1. ``s <= 0``                       -> (None, DEGENERATE), refusal_rule "non_positive_normalisation"
    2. a non-finite tilt, ``s`` or w     -> (None, UNDEFINED)
    3. ``sum|w| > GROSS_EXPOSURE_LIMIT`` -> (None, DEGENERATE), refusal_rule "gross_exposure_limit"

where w is the unconstrained weight vector (simple: tilt / s; anchored: w_anchor + tilt * budget / s) and the limit is
the AQR policy value 10.0, exact and inclusive (no tolerance band). The check runs before the long-only/cap projections.

Every expected value is hand algebra or plain numpy; none is read from the engine's output. The matrices used for the
exactness cases are the identity, so ``np.linalg.solve`` returns ``mu`` bit for bit and the sums below are exact in
binary floating point (each is derived in its test).
"""
from __future__ import annotations

import numpy as np
import pytest
from starlette.testclient import TestClient

from egxlab.api.app import create_app
from egxlab.config import load_settings
from egxlab.quant import epo as EP
from egxlab.quant import workbench as W
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import synthetic_panel
from egxlab.quant.workbench import MethodRefused, run_experiment, validate_params
from tests.unit.test_quant_epo_independent import EYE04, S2_MU, _negative_budget_panel

EYE2 = np.eye(2)
OOS_EPO_KEYS = ("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown", "oos_rebalance_costs")


def _p(**kw):
    return validate_params(EP.SPEC, kw)


def _simple(mu, cov=EYE2, **kw):
    return EP.epo_weights(np.asarray(mu, dtype=float), cov, phi=0.0, omega=0.0, **kw)


# ------------------------------------------------------------------------------------------------ s <= 0 (F-1, F-2)
def test_s_exactly_zero_is_degenerate_non_positive_normalisation():
    """Sigma = 0.04 I, mu = [0.1, -0.1]: tilt = [x, -x] with x = 0.1/0.04 (2.5 by hand), so s is exactly 0.0 (a float and
    its negation cancel exactly)."""
    for long_only in (False, True):
        w, d = _simple([0.1, -0.1], EYE04, long_only=long_only)
        assert d["tilt_sum"] == 0.0
        assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "non_positive_normalisation"
        assert "risk aversion" in d["reason"]


def test_s_negative_is_degenerate_for_both_forms_and_both_long_only_settings():
    """S2 inputs: tilt = [1.25, -2.5], s = -1.25 < 0 (T-004 F-1 reproduction)."""
    for long_only in (False, True):
        w, d = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, long_only=long_only)
        assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "non_positive_normalisation"
        assert d["tilt_sum"] == pytest.approx(-1.25, abs=1e-12)
        # F-2: anchored, EW anchor with cash .5: budget .5, gamma = s / budget = -2.5 < 0 -> refused too
        wa, da = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.5, long_only=long_only)
        assert wa is None and da["status"] == "DEGENERATE" and da["refusal_rule"] == "non_positive_normalisation"
        assert "gamma" in da["reason"]
        # the negative scale stays visible under its own name; gamma is not reported for a refused normalisation
        assert da["gamma"] is None and da["normalisation_scale"] == pytest.approx(-2.5, abs=1e-12)
        assert d["normalisation_scale"] == pytest.approx(-1.25, abs=1e-12)


def test_all_negative_means_are_refused():
    w, d = _simple([-0.10, -0.20], EYE04)               # tilt [-2.5, -5], s = -7.5
    assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "non_positive_normalisation"


def test_anchored_with_a_fully_invested_anchor_returns_the_anchor_whatever_the_sign_of_s():
    """budget = 0: nothing is normalised by s, so no sign question arises; S2 inputs (s < 0) still return the anchor."""
    w, d = EP.epo_weights(S2_MU, EYE04, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.0)
    assert d["status"] == "OPTIMAL" and d["gamma"] is None and d["refusal_rule"] is None
    assert np.abs(w - np.array([0.5, 0.5])).max() <= 1e-12


# ------------------------------------------------------------------------------------------------ gross exposure (F-6)
def test_tiny_positive_s_is_refused_by_the_gross_exposure_limit():
    """mu = [0.10, -0.10 + 1e-6], Sigma = 0.04 I: s = 2.5e-5 > 0, w = [1e5, 1 - 1e5], sum|w| ~ 2e5 > 10 (F-6)."""
    w, d = _simple([0.10, -0.10 + 1e-6], EYE04)
    assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "gross_exposure_limit"
    assert d["tilt_sum"] > 0
    assert d["gross_exposure"] == pytest.approx(2e5, rel=1e-3)
    assert d["gross_exposure_limit"] == 10.0
    assert "10" in d["reason"] and "AQR" in d["reason"]
    # the 1e9 reviewer case: s = 1.25e-9
    w2, d2 = _simple([0.05, -0.05 * (1 - 1e-9)], EYE04)
    assert w2 is None and d2["refusal_rule"] == "gross_exposure_limit" and d2["gross_exposure"] > 1e9


def test_the_limit_is_an_aqr_policy_constant_of_ten():
    assert EP.GROSS_EXPOSURE_LIMIT == 10.0
    assert any("AQR policy" in x and "10" in x for x in EP.SPEC.limitations)
    assert "AQR policy" in EP.__doc__ and "GROSS_EXPOSURE_LIMIT" in EP.__doc__


def test_gross_exposure_exactly_ten_is_accepted():
    """Sigma = I, mu = [5.5, -4.5]: both exact in binary. tilt = mu, s = 1.0, w = tilt, sum|w| = 5.5 + 4.5 = 10.0 exactly."""
    mu = np.array([5.5, -4.5])
    assert float(mu.sum()) == 1.0 and float(np.abs(mu).sum()) == 10.0       # the construction is exact (own arithmetic)
    w, d = _simple(mu)
    assert d["status"] == "OPTIMAL" and d["refusal_rule"] is None
    assert d["gross_exposure"] == 10.0 and w is not None
    assert np.abs(w - mu).max() == 0.0


def test_the_next_float_above_ten_is_refused():
    """mu = [5.5, -(4.5 + 2**-50)] (4.5 + 2**-50 is representable: ulp(4.5) = 2**-50). s = 1 - 2**-50 exactly and
    L = 10 + 2**-50, so by hand sum|w| = L / s = (10 + 2**-50)/(1 - 2**-50) ~ 10 + 11 * 2**-50 ~ 10 + 9.8e-15, which is
    about 5 ulps above 10 (ulp(10) = 2**-49 ~ 1.8e-15): the computed value is > 10."""
    mu = np.array([5.5, -(4.5 + 2.0 ** -50)])
    assert float(mu.sum()) == 1.0 - 2.0 ** -50
    hand = (10.0 + 2.0 ** -50) / (1.0 - 2.0 ** -50)
    assert hand > 10.0 + 5e-15
    w, d = _simple(mu)
    assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "gross_exposure_limit"
    assert d["gross_exposure"] > 10.0 and d["gross_exposure"] == pytest.approx(hand, abs=1e-13)


def test_just_below_ten_is_accepted():
    """mu = [5.5, -(4.5 - 2**-50)]: s = 1 + 2**-50, L = 10 - 2**-50, L/s ~ 10 - 11 * 2**-50 < 10 by hand; and mu = [5, -4]
    gives s = 1, L = 9."""
    mu = np.array([5.5, -(4.5 - 2.0 ** -50)])
    assert (10.0 - 2.0 ** -50) / (1.0 + 2.0 ** -50) < 10.0 - 5e-15
    w, d = _simple(mu)
    assert d["status"] == "OPTIMAL" and d["gross_exposure"] < 10.0 and w is not None
    w9, d9 = _simple([5.0, -4.0])
    assert d9["status"] == "OPTIMAL" and d9["gross_exposure"] == 9.0
    assert np.abs(w9 - np.array([5.0, -4.0])).max() == 0.0


def test_the_check_runs_before_the_long_only_projection():
    """The same exactly-ten and above-ten inputs with long_only=True: the projection would have produced [1, 0], but the
    unconstrained exposure is judged first (owner's rule), so above ten is refused and exactly ten passes to the clip."""
    w, d = _simple([5.5, -4.5], long_only=True)
    assert d["status"] == "OPTIMAL" and np.abs(w - np.array([1.0, 0.0])).max() <= 1e-15
    w2, d2 = _simple([5.5, -(4.5 + 2.0 ** -50)], long_only=True)
    assert w2 is None and d2["refusal_rule"] == "gross_exposure_limit"


def test_anchored_form_is_subject_to_the_gross_limit():
    """S2-like inputs with a tiny positive s: tilt [2.5, -2.5 + 2.5e-5], s = 2.5e-5, budget .5 (EW, cash .5): the tilt term
    is tilt * .5 / 2.5e-5 = ~[5e4, -5e4], so the weights are huge."""
    w, d = EP.epo_weights(np.array([0.10, -0.10 + 1e-6]), EYE04, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.5)
    assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "gross_exposure_limit"
    assert d["gross_exposure"] > 1e4 and d["gamma"] == pytest.approx(2.5e-5 / 0.5, rel=1e-3)


# ------------------------------------------------------------------------------------------------ non-finite
def test_non_finite_tilt_is_undefined():
    """Sigma = 1e-10 I, mu = [1e308, 1e308]: both inputs finite, tilt = 1e318 overflows to inf -> UNDEFINED (the solve
    does not raise), checked before any sign or exposure rule."""
    with np.errstate(all="ignore"):
        w, d = _simple([1e308, 1e308], 1e-10 * EYE2)
    assert w is None and d["status"] == "UNDEFINED" and d["refusal_rule"] is None


def test_finite_tilt_with_zero_sum_and_overflowing_l1_is_non_positive_normalisation():
    """Sigma = I, mu = [1.5e308, -1.5e308]: the tilt is finite, s = 1.5e308 - 1.5e308 = 0 exactly (so the scale is not
    positive: DEGENERATE) although the L1 norm overflows. s, not L1, decides the classification."""
    with np.errstate(all="ignore"):
        w, d = _simple([1.5e308, -1.5e308])
    assert d["tilt_sum"] == 0.0
    assert w is None and d["status"] == "DEGENERATE" and d["refusal_rule"] == "non_positive_normalisation"


def test_finite_tilt_with_overflowing_sum_is_undefined():
    """Sigma = I, mu = [1.5e308, 1.5e308]: the tilt is finite but its sum overflows to inf. Dividing by inf would give
    weights of zero that sum to 0, so this is UNDEFINED, not a normalisation."""
    with np.errstate(all="ignore"):
        w, d = _simple([1.5e308, 1.5e308])
    assert w is None and d["status"] == "UNDEFINED"


# ------------------------------------------------------------------------------------------------ fields
def test_diagnosis_always_carries_the_policy_fields():
    w, d = _simple([0.2, 0.1], EYE04)               # tilt [5, 2.5], s 7.5, w = [2/3, 1/3]
    assert d["status"] == "OPTIMAL" and d["refusal_rule"] is None
    assert d["gross_exposure"] == pytest.approx(1.0, abs=1e-12) and d["gross_exposure_limit"] == 10.0
    for mu in ([0.1, -0.1], [0.05, -0.10]):
        _, dr = _simple(mu, EYE04)
        assert dr["gross_exposure_limit"] == 10.0 and dr["refusal_rule"] == "non_positive_normalisation"
        assert dr["gross_exposure"] is None            # refused before any weights were formed


# ------------------------------------------------------------------------------------------------ F-7
def test_inverse_volatility_anchor_is_not_evaluated_for_the_simple_form():
    """Zero-variance asset, simple form: the anchor is unused, so inverse volatility gives the same classification as
    equal weight, (None, UNDEFINED) from the singular shrunk covariance. The anchored form still refuses the anchor."""
    cov = np.diag([0.04, 0.0, 0.09])
    mu = np.array([0.1, 0.1, 0.1])
    for anchor in ("equal_weight", "inverse_volatility"):
        w, d = EP.epo_weights(mu, cov, phi=0.0, omega=0.5, anchor=anchor, anchored=False)
        assert w is None and d["status"] == "UNDEFINED"
    with pytest.raises(MethodRefused):
        EP.epo_weights(mu, cov, phi=0.0, omega=0.5, anchor="inverse_volatility", anchored=True, anchor_cash=0.2)


# ------------------------------------------------------------------------------------------------ AQR construction
def test_aqr_construction_hand_case():
    """Sigma = 0.04 I, mu = [0.06, 0.02]: tilt = [1.5, 0.5], s = 2. EW anchor, cash .2: anchor [.4, .4], budget .2,
    gamma = s / budget = 10 > 0, w = anchor + tilt * budget / s = [.4 + 1.5 * .1, .4 + .5 * .1] = [.55, .45], sum 1."""
    w, d = EP.epo_weights(np.array([0.06, 0.02]), EYE04, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.2)
    assert d["status"] == "OPTIMAL" and d["refusal_rule"] is None
    assert d["gamma"] == pytest.approx(10.0, rel=1e-12) and d["gamma"] > 0
    assert np.abs(w - np.array([0.55, 0.45])).max() <= 1e-12
    assert w.sum() == pytest.approx(1.0, abs=1e-12)
    assert d["gross_exposure"] == pytest.approx(1.0, abs=1e-12)


def test_aqr_construction_with_a_short_leg_inside_the_limit_is_kept():
    """Sigma = I, mu = [3, -1]: tilt [3, -1], s = 2; EW anchor cash .5 -> anchor [.25, .25], budget .5;
    w = [.25 + 3*.25, .25 - 1*.25] = [1.0, 0.0]. Positive gamma = 4."""
    w, d = EP.epo_weights(np.array([3.0, -1.0]), EYE2, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.5)
    assert d["status"] == "OPTIMAL" and d["gamma"] == pytest.approx(4.0, rel=1e-12)
    assert np.abs(w - np.array([1.0, 0.0])).max() <= 1e-12


# ------------------------------------------------------------------------------------------------ run() integration
def test_run_on_the_negative_budget_panel_reports_the_refusal_and_keeps_the_comparison_set():
    panel = _negative_budget_panel()
    res = EP.run(panel, _p(), 0, CostAssumptions())
    s = res.summary
    assert s["status"] == "DEGENERATE" and s["refusal_rule"] == "non_positive_normalisation"
    assert s["gross_exposure_limit"] == 10.0 and "gross_exposure" in s and s["gross_exposure"] is None
    assert s["normalisation_scale"] < 0 and s["normalisation_scale"] == s["tilt_sum"] and s["gamma"] is None
    wt = res.artifacts["weights"]
    assert "epo" not in wt.columns and {"equal_weight", "inverse_volatility"} <= set(wt.columns)
    for k in OOS_EPO_KEYS:
        assert k not in s, k
    assert "oos_equal_weight_total_return" in s and "oos_inverse_volatility_total_return" in s
    assert not any(c == "epo" for c in res.artifacts["oos_comparison"]["portfolio"])


def test_run_experiment_records_the_refusal_as_succeeded(tmp_path, monkeypatch):
    panel = _negative_budget_panel()
    monkeypatch.setattr(W, "build_panel", lambda *a, **k: panel)
    q = QuantHome(tmp_path / "q")
    rec, new = run_experiment(q, "epo", panel_spec={"kind": "synthetic", "seed": 1, "n_assets": 2, "n_sessions": 500},
                              params={})
    assert new and rec.status == "SUCCEEDED", rec.error
    assert rec.summary["status"] == "DEGENERATE" and rec.summary["refusal_rule"] == "non_positive_normalisation"
    assert rec.engine_version.startswith("epo/5+")


def test_an_accepted_run_reports_the_exposure_and_a_null_refusal_rule():
    """Seed 8 (4 assets, 500 sessions, default parameters) has a positive budget (seed 5 does not, see test_quant_epo)."""
    res = EP.run(synthetic_panel(seed=8, n_assets=4, n_sessions=500), _p(), 0, CostAssumptions())
    s = res.summary
    assert s["status"] == "OPTIMAL"
    assert s["refusal_rule"] is None and isinstance(s["gross_exposure"], float) and 0.0 < s["gross_exposure"] <= 10.0
    assert s["gross_exposure_limit"] == 10.0 and s["normalisation_scale"] == s["tilt_sum"] > 0


def test_the_shrinkage_path_rows_show_refused_rows_as_degenerate_not_numbers():
    res = EP.run(_negative_budget_panel(), _p(n_grid=5), 0, CostAssumptions())
    sp = res.artifacts["signal_shrinkage_path"]
    assert (sp["status"] == "DEGENERATE").all()                              # s < 0 for every phi < 1; phi = 1 has no signal
    assert sp[[c for c in sp.columns if c in res.artifacts["weights"].index]].isna().all().all()


# ------------------------------------------------------------------------------------------------ labels and version
def test_version_is_epo_4():
    assert EP.VERSION == "epo/5" and EP.SPEC.version == "epo/5"
    assert "epo/5" in EP.__doc__ and "epo/4" in EP.__doc__ and "epo/3" in EP.__doc__          # the history keeps the earlier version


def test_the_experiment_id_changes_with_the_engine_version():
    from egxlab.quant.experiments import experiment_id

    args = dict(panel_digest="d", params={"a": 1}, seed=0, costs=None)
    old = experiment_id("epo", "epo/2+abc", args["panel_digest"], args["params"], args["seed"], args["costs"])
    new = experiment_id("epo", "epo/3+abc", args["panel_digest"], args["params"], args["seed"], args["costs"])
    assert old != new


def _texts():
    spec = EP.SPEC
    anchored_help = [p.help for p in spec.params if p.name in ("anchored", "anchor", "anchor_cash")]
    return [spec.title, spec.summary, spec.purpose, *anchored_help, *spec.limitations, EP.__doc__]


def test_the_anchored_form_is_labelled_as_an_aqr_construction_everywhere():
    spec = EP.SPEC
    assert "AQR" in spec.title and "AQR" in spec.summary
    anchored = next(p for p in spec.params if p.name == "anchored")
    assert "AQR" in anchored.help
    assert any("AQR" in x and "anchor" in x for x in spec.limitations)
    assert "AQR" in EP.__doc__
    for text in _texts():
        low = text.lower()
        assert "paper's anchored" not in low and "paper's prior-plus-tilt" not in low, text[:80]
    # the one allowed mention of the published anchored form is a negation
    assert "not the pedersen-babu-levine anchored" in EP.SPEC.summary.lower()


def test_summary_carries_the_construction_label_and_the_conformance_statement():
    panel = synthetic_panel(seed=5, n_assets=4, n_sessions=500)
    a = EP.run(panel, _p(anchored=True, anchor_cash=0.3, long_only=False, omega=0.2), 0, CostAssumptions()).summary
    assert a["anchored_construction"] == "aqr_anchor_plus_budget_tilt"
    assert "not claimed" in a["published_method_conformance"] and "AQR" in a["published_method_conformance"]
    assert "CRAN" in a["published_method_conformance"] and "paper text itself was not read" in a["published_method_conformance"]
    b = EP.run(panel, _p(), 0, CostAssumptions()).summary
    assert "anchored_construction" not in b
    assert "simple" in b["published_method_conformance"] and "not claimed" in b["published_method_conformance"]


def test_the_api_engine_list_shows_the_relabelled_engine(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    c = TestClient(create_app(st, port=8797, token="tok-q"), base_url="http://127.0.0.1:8797")
    d = c.get("/api/v1/quant/engines").json()["data"]
    e = next(x for x in d["engines"] if x["name"] == "epo")
    assert e["version"] == "epo/5" and "AQR" in e["title"] and "AQR" in e["summary"]
    assert "AQR" in next(p for p in e["params"] if p["name"] == "anchored")["help"]
    assert any("AQR policy" in x for x in e["limitations"])
    assert any("no EPO weights" in x and "DEGENERATE" in x for x in e["limitations"])
    assert "prior-plus-tilt" not in EP.__doc__
