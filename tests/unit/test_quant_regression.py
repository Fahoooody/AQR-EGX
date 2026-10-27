"""Regression study (``quant.regression``): independent controls, not a demonstration that the engine agrees with itself.

Every control below is designed so that it CAN fail:

1. a planted linear signal is recovered (coefficient and out-of-sample IC), and the same panel with the coefficient set
   to zero gives an IC inside the null distribution's own bound;
2. a pure random walk gives an IC whose block-bootstrap interval contains zero;
3. the leakage control: replacing the test window leaves the training design, the scaler and the coefficients
   bit-identical, while a scaler fitted on the full sample visibly differs (so the control is not vacuous);
4. the purge, by direct inspection of the index arithmetic on an irregular calendar;
5. overlapping targets: the naive IID interval on the IC is narrower than the block-bootstrap interval;
6. the baselines are exactly what they claim, and a model that cannot beat ``baseline_zero`` is reported as not beating
   it;
7. OLS coefficients against a hand-computed least-squares fit, on a six-row dataset and end-to-end through the engine;
8. determinism, and the domain refusals.

No assertion here is a check on profitability: the engine reports a rank association and forecast error, and nothing in
this file treats an information coefficient as a return.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import regression as R
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions, synthetic_panel
from egxlab.quant.workbench import MethodRefused, run_experiment, validate_params


def _params(**kw):
    base = {"n_boot": 400, "block_len": 20, "min_train_rows": 60}
    return validate_params(R.SPEC, {**base, **kw})


def _panel_from_returns(r, extra: dict[str, np.ndarray] | None = None, gaps: tuple[int, ...] = ()) -> ResearchPanel:
    """A panel whose target series has exactly the one-session returns ``r`` (closes are the cumulative product).
    ``gaps`` blanks those panel rows, so the usable rows skip panel sessions and the calendar is irregular."""
    r = np.asarray(r, dtype=float)
    n = len(r)
    cols = {"TGT": r, **{k: np.asarray(v, dtype=float) for k, v in (extra or {}).items()}}
    sessions = sun_thu_sessions(date(2024, 1, 7), n + 1)
    data = {name: 100.0 * np.exp(np.concatenate([[0.0], np.cumsum(np.log1p(series))]))
            for name, series in cols.items()}
    close = pd.DataFrame(data, index=pd.Index(sessions, name="session"))
    for i in gaps:
        close.iloc[i] = np.nan                               # a missing observation, never filled
    withheld = pd.DataFrame(False, index=close.index, columns=close.columns)
    return ResearchPanel("SYNTHETIC", close, withheld)


def _planted(beta: float, seed: int = 11, n: int = 900, eps_sd: float = 0.01) -> np.ndarray:
    """``r_t = beta * r_{t-2} + eps_t``. Then the row at session t has feature ``ret_lag1 = r_{t-1}`` and target
    ``y_t = r_{t+1} = beta * r_{t-1} + eps_{t+1}``: an exactly linear relation with a known slope."""
    rng = np.random.default_rng(seed)
    eps = rng.normal(0.0, eps_sd, n)
    r = np.zeros(n)
    for t in range(2, n):
        r[t] = beta * r[t - 2] + eps[t]
    return r


def _drift_panel(seed: int = 21, n: int = 700, phi: float = 0.97, drift_sd: float = 1e-3,
                 noise_sd: float = 0.004) -> np.ndarray:
    """Returns whose drift is a very persistent AR(1): a slow signal, so 20-session targets overlap heavily."""
    rng = np.random.default_rng(seed)
    mu = np.zeros(n)
    for t in range(1, n):
        mu[t] = phi * mu[t - 1] + rng.normal(0.0, drift_sd)
    return mu + rng.normal(0.0, noise_sd, n)


def _design(panel: ResearchPanel, p, target: str = "TGT"):
    """The engine's own rows, design, split and first-block training indices, recomputed for an independent check."""
    h = p["horizon"]
    lags = sorted({int(x) for x in p["lags"]})
    rows, _ = R.study_rows(panel, target, h, lags, p["vol_window"], p["mom_window"])
    cols = [c for c in rows.columns if c not in ("target", "previous")]
    X = rows[cols].to_numpy(dtype=float)
    y = rows["target"].to_numpy(dtype=float)
    prev = rows["previous"].to_numpy(dtype=float)
    pos = panel.close.index.get_indexer(rows.index)
    purge = h if p["purge"] < 0 else p["purge"]
    k = int(len(rows) * p["train_fraction"])
    tr, _, _ = R.train_rows_for(pos, k, h, purge, p["embargo"])
    return rows, cols, X, y, prev, pos, k, tr


# ---------------------------------------------------------------------------------- 1. planted signal and its absence
def test_planted_linear_signal_is_recovered_and_its_absence_shows_in_the_ic():
    p = _params(horizon=1, lags=[1.0], train_fraction=0.6)

    panel = _panel_from_returns(_planted(0.8))
    res = R.run(panel, p, 0, None)
    m = res.artifacts["metrics"].set_index("model")
    coef = res.artifacts["coefficients"]
    row = coef[(coef["model"] == "ols") & (coef["feature"] == "ret_lag1_lb2")].iloc[0]
    # the planted slope is exactly 0.8: assert recovery to a stated tolerance, 4 reported standard errors (a ~4-sigma
    # bound, not a taste), plus a coarse 0.15 absolute bound
    assert row["coefficient"] == pytest.approx(0.8, abs=4.0 * row["std_error"])
    assert abs(row["coefficient"] - 0.8) < 0.15
    assert m.loc["ols", "ic"] > 0.5
    assert m.loc["ols", "ic_ci_low"] > 0.3                       # the interval agrees the relation is positive
    assert res.summary["best_model"] == "ols"
    assert "ret_lag1_lb2" in res.artifacts["features"].columns    # the lookback is in the column name
    assert "peer_mean_lb2" not in res.artifacts["features"].columns  # one asset has no peers

    # the same construction with the coefficient set to 0: the tolerance comes from the null distribution of Spearman's
    # rho under independence (sd ~ 1/sqrt(n-1)), at 4 sigma, not from taste
    null = R.run(_panel_from_returns(_planted(0.0)), p, 0, None)
    mn = null.artifacts["metrics"].set_index("model")
    n_test = null.summary["n_test_rows"]
    assert abs(mn.loc["ols", "ic"]) < 4.0 / np.sqrt(n_test - 1)
    assert mn.loc["ols", "ic_ci_low"] <= 0.0 <= mn.loc["ols", "ic_ci_high"]


# ------------------------------------------------------------------------------------------------- 2. the null control
def test_a_pure_random_walk_gives_an_ic_indistinguishable_from_zero():
    p = _params(horizon=1, n_boot=500)
    panel = synthetic_panel(seed=3, n_assets=4, n_sessions=600, momentum=0.0, vol_ann=0.25)
    res = R.run(panel, p, 0, None)
    m = res.artifacts["metrics"].set_index("model")
    bound = 2.0 / np.sqrt(res.summary["n_test_rows"] - 1)
    checked = 0
    for model in m.index:
        if not np.isfinite(m.loc[model, "ic"]):          # the constant baselines have no rank correlation at all
            continue
        assert m.loc[model, "ic_ci_low"] <= 0.0 <= m.loc[model, "ic_ci_high"], (model, m.loc[model, "ic"])
        assert abs(m.loc[model, "ic"]) < bound, (model, m.loc[model, "ic"], bound)
        checked += 1
    assert checked >= 2                                   # ols and the naive-persistence baseline were both scored
    assert res.summary["beats_baseline_ic_ci"] is not True  # nothing is declared a winner on a random walk


# ----------------------------------------------------------------------------------------------- 3. the leakage control
def test_the_test_window_cannot_move_the_fit_or_the_scaler():
    """Replace every close from the first test session onward. The training design, the target, the scaler, the
    coefficients and the training predictions must stay bit-identical; the test predictions must change (otherwise the
    control would be vacuous), and a scaler fitted on the full sample must differ (demonstrating the leak avoided)."""
    p = _params(horizon=3, models=["ols", "ridge"], n_boot=300)
    panel = _panel_from_returns(_drift_panel(n=600))
    rows, cols, X, y, prev, pos, k, tr = _design(panel, p)
    first_test_session = rows.index[k]

    close = panel.close.copy()
    rng = np.random.default_rng(5)
    tail = close.loc[first_test_session:]
    close.loc[first_test_session:] = tail.to_numpy() * (1.0 + rng.normal(0.0, 0.05, tail.shape))
    shuffled = ResearchPanel("SYNTHETIC", close, panel.withheld, panel.volume)
    rows_b, cols_b, X_b, y_b, prev_b, pos_b, k_b, tr_b = _design(shuffled, p)

    assert list(rows.index) == list(rows_b.index) and cols == cols_b and k == k_b
    assert np.array_equal(tr, tr_b)
    assert np.array_equal(X[tr], X_b[tr_b])                     # bit-identical, not merely close
    assert np.array_equal(y[tr], y_b[tr_b])
    assert np.array_equal(prev[tr], prev_b[tr_b])
    assert np.all(pos[tr] + p["horizon"] < pos[k])               # and the training windows really do stop first

    a = R.fit_model("ols", X[tr], y[tr], X[k:], alpha=p["alpha"], l1_ratio=p["l1_ratio"])
    b = R.fit_model("ols", X_b[tr_b], y_b[tr_b], X_b[k:], alpha=p["alpha"], l1_ratio=p["l1_ratio"])
    assert np.array_equal(a["scaler_mean"], b["scaler_mean"])
    assert np.array_equal(a["scaler_scale"], b["scaler_scale"])
    assert np.array_equal(a["coef"], b["coef"])
    assert a["intercept"] == b["intercept"]
    assert np.array_equal(a["std_error"], b["std_error"])
    pred_train_a = X[tr] @ a["coef"] + a["intercept"]
    pred_train_b = X_b[tr_b] @ b["coef"] + b["intercept"]
    assert np.array_equal(pred_train_a, pred_train_b)            # every training prediction
    assert not np.array_equal(a["pred"], b["pred"])              # the test window is what moved

    ridge_a = R.fit_model("ridge", X[tr], y[tr], X[k:], alpha=p["alpha"])
    ridge_b = R.fit_model("ridge", X_b[tr_b], y_b[tr_b], X_b[k:], alpha=p["alpha"])
    assert np.array_equal(ridge_a["coef"], ridge_b["coef"])

    full_mu, full_sd = X.mean(axis=0), X.std(axis=0, ddof=0)
    assert not np.allclose(full_mu, a["scaler_mean"])            # the leak that is NOT committed
    assert not np.allclose(full_sd, a["scaler_scale"])

    # and the engine's own artifact carries the same training-only scaler
    res = R.run(panel, p, 0, None)
    scaler = res.artifacts["scaler"]
    assert np.array_equal(scaler["mean"].to_numpy(), a["scaler_mean"])
    assert np.array_equal(scaler["scale"].to_numpy(), a["scaler_scale"])


# --------------------------------------------------------------------------------------------- 4. the purge arithmetic
def test_purge_removes_every_training_target_that_reaches_a_test_feature_session():
    p = _params(horizon=5, purge=-1, embargo=0, train_fraction=0.6, n_boot=200)
    panel = _panel_from_returns(_drift_panel(n=500), gaps=(100, 250, 400))
    rows, cols, X, y, prev, pos, k, tr = _design(panel, p)
    h = 5
    assert len(pos) > 350 and not np.all(np.diff(pos) == 1)             # the usable rows skip panel sessions
    # no training row's target window [t, t+5] reaches the first test row's feature session, nor any later one
    assert np.all(pos[tr] + h < pos[k])
    assert np.all(pos[tr] + h < pos[k:].min())
    # every row that WOULD have reached it is gone, and the survivors are exactly the complement
    reached = np.flatnonzero(pos[:k] + h >= pos[k])
    assert len(np.intersect1d(tr, reached)) == 0
    assert len(tr) == k - len(reached)
    assert np.array_equal(tr, np.setdiff1d(np.arange(k), reached))
    # the stated purge is reported, with the row counts each rule removed
    assert R.run(panel, p, 0, None).summary["purged_sessions"] == h

    # an embargo removes further sessions before the boundary and nothing else
    pe = _params(horizon=5, purge=-1, embargo=4, train_fraction=0.6, n_boot=200)
    tr_e, dropped_overlap, dropped_embargo = R.train_rows_for(pos, k, h, h, 4)
    assert np.all(pos[tr_e] + h < pos[k] - 4)
    assert dropped_overlap == len(reached)
    assert dropped_embargo == int(np.sum((pos[:k] + h < pos[k]) & (pos[:k] + h >= pos[k] - 4)))
    assert dropped_embargo > 0 and len(tr_e) < len(tr)
    assert R.run(panel, pe, 0, None).summary["embargo_sessions"] == 4


# ------------------------------------------------------------------------------------- 5. overlapping targets, IID vs block
def test_overlapping_targets_make_the_iid_interval_too_narrow():
    """A 20-session target on a persistent-drift series: consecutive rows share almost all of their windows, so the
    per-row information is a small fraction of the row count. The IID standard error sqrt((1-rho^2)/(n-1)) then
    under-covers, and the block-bootstrap interval must be wider. (If this ever stops holding for the OLS row, the
    assertion below fails rather than being relaxed.)"""
    p = _params(horizon=20, lags=[1.0, 5.0], vol_window=20, mom_window=60, block_len=40, train_fraction=0.5,
                n_boot=500)
    res = R.run(_panel_from_returns(_drift_panel()), p, 0, None)
    m = res.artifacts["metrics"].set_index("model")
    assert res.summary["overlap_note"].startswith("with horizon > 1")
    for model in ("ols", "baseline_previous"):
        w_block = m.loc[model, "ic_ci_high"] - m.loc[model, "ic_ci_low"]
        w_iid = m.loc[model, "ic_iid_high"] - m.loc[model, "ic_iid_low"]
        assert np.isfinite(w_block) and np.isfinite(w_iid)
        assert w_block > w_iid, (model, w_block, w_iid)
    assert m.loc["ols", "ic"] > 0.2                              # the slow signal is really there


# -------------------------------------------------------------------------------------------------- 6. the baselines
def test_baselines_are_exactly_what_they_claim_and_a_worse_model_is_reported_worse():
    p = _params(horizon=2, n_boot=300,
                models=["baseline_zero", "baseline_mean", "baseline_previous", "ols"])
    panel = _panel_from_returns(_planted(0.0))                    # no relation at all: OLS has nothing to add
    res = R.run(panel, p, 0, None)
    rows, cols, X, y, prev, pos, k, tr = _design(panel, p)
    pred = res.artifacts["predictions"]
    assert np.array_equal(pred["baseline_zero"].to_numpy(), np.zeros(len(pred)))     # exactly 0, not nearly
    train_mean = float(np.mean(y[tr]))
    assert np.all(np.abs(pred["baseline_mean"].to_numpy() - train_mean) <= 1e-15)
    assert np.array_equal(pred["baseline_previous"].to_numpy(), prev[k:])            # the last observed return
    assert np.array_equal(pred["actual"].to_numpy(), y[k:])

    m = res.artifacts["metrics"].set_index("model")
    assert m.loc["baseline_zero", "mae"] == pytest.approx(float(np.mean(np.abs(y[k:]))), rel=1e-12)
    assert np.isnan(m.loc["baseline_zero", "ic"])                 # a constant forecast has no rank correlation
    assert m.loc["baseline_zero", "beats_baseline_zero"] is False or \
        m.loc["baseline_zero", "beats_baseline_zero"] == False
    # OLS on pure noise is worse than predicting zero, and the engine must say so rather than implying a win
    assert m.loc["ols", "mae"] > m.loc["baseline_zero", "mae"]
    assert m.loc["ols", "beats_baseline_zero"] == False
    assert m.loc["ols", "mae_diff_vs_zero"] > 0
    diff = res.artifacts["error_differential"].set_index(["model", "baseline"])
    assert diff.loc[("ols", "baseline_zero"), "mean_abs_error_diff"] > 0          # positive = the model is worse


# ------------------------------------------------------------------------------------------------------ 7. hand OLS
def test_ols_coefficients_match_a_hand_computed_least_squares_fit():
    X = np.array([[0.5, -1.0], [1.5, 0.5], [-0.5, 2.0], [2.0, -0.5], [-1.5, 1.0], [0.25, 0.75]])
    y = np.array([0.02, 0.05, -0.01, 0.07, -0.04, 0.01])
    res = R.fit_model("ols", X, y, X[:2])
    beta = np.linalg.lstsq(np.column_stack([np.ones(len(X)), X]), y, rcond=None)[0]
    assert res["intercept"] == pytest.approx(beta[0], abs=1e-10)
    assert res["coef"] == pytest.approx(beta[1:], abs=1e-10)
    assert res["pred"][:2] == pytest.approx(np.column_stack([np.ones(2), X[:2]]) @ beta, abs=1e-10)
    # and the reported standard errors are a real quantity, not a placeholder
    assert np.all(np.isfinite(res["std_error"])) and np.all(res["std_error"] > 0)

    # end-to-end: the engine's own artifact against a hand fit on the engine's own training rows
    p = _params(horizon=1, lags=[1.0], models=["ols"], n_boot=200, min_train_rows=20, train_fraction=0.5)
    panel = _panel_from_returns(_planted(0.5, n=200))
    out = R.run(panel, p, 0, None)
    rows, cols, Xe, ye, prev, pos, k, tr = _design(panel, p)
    beta = np.linalg.lstsq(np.column_stack([np.ones(len(tr)), Xe[tr]]), ye[tr], rcond=None)[0]
    coef = out.artifacts["coefficients"]
    coef = coef[coef["model"] == "ols"]
    assert list(coef["feature"]) == ["const", *cols]
    assert coef["coefficient"].to_numpy() == pytest.approx(beta, abs=1e-10)


# ---------------------------------------------------------------------------------- 8. determinism and the refusals
def test_the_same_inputs_give_the_same_predictions_and_domain_refusals_are_refused():
    p = _params(horizon=4, models=["baseline_previous", "ols", "ridge"], n_boot=300)
    panel = _panel_from_returns(_drift_panel(n=600))
    a = R.run(panel, p, 7, None)
    b = R.run(panel, p, 7, None)
    pd.testing.assert_frame_equal(a.artifacts["predictions"], b.artifacts["predictions"])
    pd.testing.assert_frame_equal(a.artifacts["metrics"], b.artifacts["metrics"])
    pd.testing.assert_frame_equal(a.artifacts["coefficients"], b.artifacts["coefficients"])
    c = R.run(panel, p, 12345, None)                              # the seed drives the bootstrap only
    pd.testing.assert_frame_equal(a.artifacts["predictions"], c.artifacts["predictions"])

    with pytest.raises(MethodRefused, match="unknown model"):
        R.run(panel, _params(models=["garch"]), 0, None)
    with pytest.raises(MethodRefused, match="not in the panel"):
        R.run(panel, _params(target="NOPE"), 0, None)
    with pytest.raises(MethodRefused, match="min_train_rows"):
        R.run(panel, _params(min_train_rows=2000), 0, None)
    with pytest.raises(MethodRefused, match="not shorter than the panel"):
        R.run(_panel_from_returns(_drift_panel(n=60)), _params(horizon=100), 0, None)
    with pytest.raises(MethodRefused, match="purge 2 is shorter than the horizon 5"):
        R.run(panel, _params(horizon=5, purge=2), 0, None)
    with pytest.raises(MethodRefused, match="whole session counts"):
        R.run(panel, _params(lags=[1.5]), 0, None)
    with pytest.raises(MethodRefused, match="neither 0"):
        R.run(panel, _params(refit_every=3), 0, None)

    flat = _panel_from_returns(np.zeros(400))                     # every close equal: the target is identically 0
    with pytest.raises(MethodRefused, match="constant"):
        R.run(flat, _params(horizon=1), 0, None)


# ---------------------------------------------------------------------------------------- the real workbench path
def test_the_workbench_records_a_run_and_a_refusal(tmp_path):
    q = QuantHome(tmp_path / "q")
    spec = {"kind": "synthetic", "seed": 8, "n_assets": 6, "n_sessions": 900, "momentum": 0.35, "jump_prob": 0.01}
    rec, new = run_experiment(q, "regression", panel_spec=spec,
                              params={"horizon": 5, "n_boot": 250, "refit_every": 120}, seed=7)
    assert rec.status == "SUCCEEDED" and new and rec.error is None
    for key in ("target", "horizon", "n_train_rows", "n_test_rows", "purged_sessions", "embargo_sessions", "n_trials",
                "best_model", "best_oos_r2", "best_ic", "best_ic_ci_low", "best_ic_ci_high", "baseline_ic",
                "beats_baseline_ic", "n_fits", "oos_ic", "oos_r2"):
        assert key in rec.summary, key
    assert rec.summary["purged_sessions"] == 5 and rec.summary["n_fits"] == rec.summary["n_trials"]
    assert rec.summary["n_fits"] > len(rec.params["models"])      # a rolling origin makes more than one fit per model
    assert {"features", "predictions", "metrics", "trials", "coefficients", "error_differential"} <= set(rec.artifacts)
    trials = q.table(rec.experiment_id, "trials")
    assert len(trials) == rec.summary["n_trials"]
    assert set(trials["model"]) == set(rec.params["models"])
    # the declared comparable keys are really carried, so two regression specifications can be compared
    assert set(R.SPEC.comparable) <= set(rec.summary)

    refused, _ = run_experiment(q, "regression", panel_spec=spec, params={"models": ["garch"]})
    assert refused.status == "REFUSED" and "unknown model" in refused.error


# ------------------------------------------------------------- inference validity (P2 review F-1, F-2, F-3)
def _ols_fixture(n: int = 600, seed: int = 3, rho: float = 0.0, beta: tuple[float, ...] = (0.3, -0.2)):
    """A design of iid features and a target with an AR(1) error of coefficient ``rho``: rho=0 gives classical
    conditions, rho>0 gives exactly the dependence the classical standard errors assume away."""
    rng = np.random.default_rng(seed)
    p = len(beta)
    X = rng.normal(0.0, 0.01, size=(n, p))
    e = np.zeros(n)
    for t in range(1, n):
        e[t] = rho * e[t - 1] + rng.normal(0.0, 0.01)
    y = X @ np.asarray(beta) + e
    return X, y


def test_the_standard_errors_are_the_classical_ones_and_the_record_says_so():
    X, y = _ols_fixture()
    res = R.fit_model("ols", X, y, X[:50])
    Xc = np.column_stack([np.ones(len(X)), X])
    beta = np.linalg.lstsq(Xc, y, rcond=None)[0]
    resid = y - Xc @ beta
    n_obs, k = Xc.shape
    sigma2 = float(resid @ resid) / (n_obs - k)
    hand_se = np.sqrt(np.diag(sigma2 * np.linalg.inv(Xc.T @ Xc)))
    assert res["intercept_std_error"] == pytest.approx(hand_se[0], rel=1e-10)
    assert res["std_error"] == pytest.approx(hand_se[1:], rel=1e-10)
    assert res["t_stat"] == pytest.approx(beta[1:] / hand_se[1:], rel=1e-10)
    assert res["se_convention"] == R.SE_CONVENTION
    for phrase in ("classical homoskedastic", "sigma^2 = SSR/(n - k)", "NOT HC0", "Newey-West"):
        assert phrase in res["se_convention"]
        assert phrase in res["note"]


def test_a_duplicated_column_is_marked_unidentified_and_gets_no_t_statistic():
    """The defect: pinv splits one slope across two identical columns and reports a finite SE for both."""
    X, y = _ols_fixture()
    dup = np.column_stack([X, X[:, 0]])                     # the third column IS the first
    res = R.fit_model("ols", dup, y, np.column_stack([X[:50], X[:50, 0]]))
    clean = R.fit_model("ols", X, y, X[:50])
    assert res["rank_deficient"] is True
    assert res["design_rank"] == 3                          # const + two independent columns
    assert list(res["identified_columns"]) == [True, True, True, False]
    assert math.isnan(res["std_error"][2]) and math.isnan(res["t_stat"][2])
    assert math.isnan(res["coef"][2])                       # not a value the design can name
    assert np.isfinite(res["std_error"][:2]).all()          # the identified slopes keep their inference
    assert res["coef"][:2] == pytest.approx(clean["coef"], rel=1e-12)   # and they are the real slopes, not halves
    assert res["std_error"][:2] == pytest.approx(clean["std_error"], rel=1e-12)
    assert "not separately identified" in res["identification_note"]
    assert res["solver_agreed_rank_deficient"] is True      # statsmodels' own warning fires on the same design
    # the prediction is unchanged by the choice of basis: the duplicated column adds nothing the design lacks
    assert res["pred"] == pytest.approx(clean["pred"], rel=1e-9)


def test_a_near_duplicate_is_caught_and_the_surviving_twin_gets_a_sane_standard_error():
    """A 1e-12 noise twin is not a second feature - and masking the dropped column is not enough by itself.

    On the degenerate design ``pinv`` SPLITS the slope between the twins, so whichever copy it keeps carries half the
    coefficient and an enormous error bar (measured here: SE 3.9e8 against 0.0395 for the same data's independent
    sub-design). The sub-design re-fit is what makes the surviving number mean something."""
    X, y = _ols_fixture()
    rng = np.random.default_rng(4)
    near = np.column_stack([X, X[:, 1] + 1e-12 * rng.normal(size=X.shape[0])])
    res = R.fit_model("ols", near, y, near[:50])
    clean = R.fit_model("ols", X, y, X[:50])
    assert res["rank_deficient"] is True and res["refit_on_identified_subdesign"] is True
    assert res["design_rank"] == 3 and res["n_design_columns"] == 4
    ident = np.asarray(res["identified_columns"], dtype=bool)
    assert bool(ident[0]) is True                            # the constant is never the one thrown away
    assert int(np.count_nonzero(~ident)) == 1                # exactly the twin, whichever copy the pivots kept
    # the collapse is quantified, not just flagged: design_condition describes the RETAINED sub-design (101 here), so
    # it cannot show the dependence; dropped_pivot_ratio does, and it sits far below the tolerance it was judged by.
    assert res["dropped_pivot_ratio"] < R.RANK_TOL          # 3.0e-11 measured: below the line, by construction
    assert "1 of 4 design columns" in res["identification_note"]
    se = np.asarray(res["std_error"], dtype=float)
    dropped = np.flatnonzero(~ident[1:])
    assert all(math.isnan(se[i]) for i in dropped)
    kept = np.flatnonzero(ident[1:])
    assert len(kept) == 2 and np.isfinite(se[kept]).all()
    assert np.nanmax(se) < 1.0                               # no 3.9e8 survivor
    twin = kept[1]                                           # whichever copy the pivots kept, it is the last one
    assert se[twin] == pytest.approx(clean["std_error"][1], rel=0.25)   # the genuine slope keeps its genuine bar
    assert res["coef"][twin] == pytest.approx(clean["coef"][1], rel=0.25)   # whole, not split between the twins
    assert "re-run on the maximal independent sub-design" in res["note"]


def test_a_full_rank_but_near_singular_design_is_flagged_rather_than_silently_trusted():
    """A 1e-9 twin is above the rank tolerance - the design IS full rank - and its error bars are then rounding."""
    X, y = _ols_fixture()
    rng = np.random.default_rng(7)
    near = np.column_stack([X, X[:, 1] + 1e-9 * rng.normal(size=X.shape[0])])
    res = R.fit_model("ols", near, y, near[:50])
    assert res["rank_deficient"] is False and res["refit_on_identified_subdesign"] is False
    assert res["near_singular"] is True and res["design_condition"] > R.CONDITION_WARN
    assert "conditioned at" in res["identification_note"]
    assert np.isfinite(res["std_error"]).all()               # the numbers stay, with the warning beside them


def test_the_rank_verdict_is_a_property_of_the_geometry_not_of_a_columns_unit():
    """Pivot ratios are relative to the largest pivot, so a column expressed in basis points must not look singular."""
    X, y = _ols_fixture()
    n = len(X)
    twin_in_units = np.column_stack([X[:, 0] * 1e6, X[:, 1], X[:, 0] * 1e6])
    twin_plain = np.column_stack([X, X[:, 0]])
    a = R.design_identification(np.column_stack([np.ones(n), twin_in_units]))
    b = R.design_identification(np.column_stack([np.ones(n), twin_plain]))
    assert a["design_rank"] == b["design_rank"] == 3
    assert a["near_singular"] is False and a["design_condition"] < R.CONDITION_WARN
    assert b["near_singular"] is False


def test_dependent_errors_are_screened_on_the_training_residuals():
    """Classical SEs assume independent errors; when they are not, the interval they promise does not cover."""
    X, y = _ols_fixture(rho=0.6)
    res = R.fit_model("ols", X, y, X[:50])
    d = res["resid_diag"]
    assert d["ljung_box_p"] < 1e-6
    assert d["durbin_watson"] < 1.0
    assert d["resid_acf"]["lag1"] > 0.3
    assert "serially dependent" in d["resid_screen"]
    # and a fit on iid errors does not raise the same claim
    iid = R.fit_model("ols", *_ols_fixture(rho=0.0, seed=8)[:2], X[:50])["resid_diag"]
    assert iid["ljung_box_p"] > 0.05 and "serially dependent" not in iid["resid_screen"]


def test_the_screen_reaches_the_record_as_a_limitation():
    """A diagnostic nobody reads is not a diagnostic: the engine must carry the warning on the result."""
    rng = np.random.default_rng(4)
    r = np.zeros(900)
    for t in range(1, 900):
        r[t] = 0.6 * r[t - 1] + rng.normal(0.0, 0.01)      # an AR(1) return series: persistence the design cannot see
    panel = _panel_from_returns(r)
    res = R.run(panel, _params(models=["ols", "baseline_zero"], horizon=1), 7, None)
    d = res.summary["ols_first_fit_inference"]
    assert d["model"] == "ols" and d["ljung_box_p"] is not None
    assert d["rank_deficient"] is False
    assert any("serially dependent" in x for x in res.limitations), res.limitations
    assert any("classical standard errors assume independent errors" in x for x in res.limitations)


def test_the_engine_reports_the_inference_diagnostics_of_its_first_fit():
    panel = _panel_from_returns(_planted(0.4, seed=11))
    res = R.run(panel, _params(models=["ols", "baseline_zero"], horizon=1), 7, None)
    s = res.summary
    inf = s["ols_first_fit_inference"]
    assert inf["rank_deficient"] is False
    assert inf["refit_on_identified_subdesign"] is False
    assert inf["near_singular"] is False and inf["dropped_pivot_ratio"] is None
    assert inf["design_rank"] == inf["n_design_columns"]
    assert inf["design_condition"] < R.CONDITION_WARN
    assert "classical homoskedastic" in s["se_convention"]
    assert set(res.artifacts["coefficients"]["separately_identified"].unique()) == {True}
    assert "sigma^2 = SSR/(n - k)" in res.artifacts["coefficients"]["se_convention"].iloc[0]


def test_seed_absent_and_seed_zero_are_different_claims(tmp_path):
    r = _planted(0.4, seed=11)
    panel = _panel_from_returns(r)
    p = _params(models=["ols", "baseline_zero"], horizon=1)
    none_seed = R.run(panel, p, None, None).summary
    zero_seed = R.run(panel, p, 0, None).summary
    assert none_seed["bootstrap_seed"] == zero_seed["bootstrap_seed"] == 0
    assert "no seed was supplied" in none_seed["bootstrap_seed_source"]
    assert "no seed was supplied" not in zero_seed["bootstrap_seed_source"]
    assert zero_seed["bootstrap_seed_source"] == "the caller's seed"


def test_a_panel_with_no_securities_is_refused_not_crashed():
    empty = ResearchPanel("SYNTHETIC",
                          pd.DataFrame(index=pd.Index(sun_thu_sessions(date(2024, 1, 7), 60), name="session")),
                          pd.DataFrame(index=pd.Index(sun_thu_sessions(date(2024, 1, 7), 60), name="session")))
    assert empty.securities == []
    with pytest.raises(MethodRefused, match="no securities"):
        R.run(empty, _params(models=["ols"]), 1, None)
