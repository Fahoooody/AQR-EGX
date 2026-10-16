"""LightGBM adapter of the research workbench catalogue (``ml-models/1``) and the calibration metric: bounded
parameters only, single-threaded deterministic fits on training rows, both classes required, and an expected
calibration error (ECE) that is 0 for a perfectly calibrated predictor and large for an overconfident one."""
from __future__ import annotations

import numpy as np
import pytest

from egxlab.research.ml import models as M
from egxlab.research.ml import workbench as W


def _data(n=600, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 5))
    y = (X[:, 0] + 0.5 * rng.normal(size=n) > 0).astype(int)
    return X, y


def test_lightgbm_is_catalogued_with_bounded_parameters():
    assert "lightgbm" in M.CATALOGUE and M.CATALOGUE["lightgbm"]["fixed"]["n_jobs"] == 1
    assert M.validate_params("lightgbm", {})["num_leaves"] == 8
    for bad in ({"num_leaves": 1000}, {"learning_rate": 2.0}, {"objective": "regression"}, {"n_jobs": 8}):
        with pytest.raises(ValueError):
            M.validate_params("lightgbm", bad)


def test_lightgbm_fits_training_rows_only_and_is_deterministic():
    X, y = _data()
    p1, d1 = M.fit_predict("lightgbm", {}, X[:400], y[:400], X[400:])
    p2, _ = M.fit_predict("lightgbm", {}, X[:400], y[:400], X[400:])
    assert np.array_equal(p1, p2) and ((p1 >= 0) & (p1 <= 1)).all()
    assert np.mean((p1 >= 0.5) == y[400:]) > 0.7                         # it learned the planted signal
    probe = X[400:450]
    changed = X[450:].copy()
    changed[:, 0] *= -1                                                 # other test rows never shape the fitted model
    pa, _ = M.fit_predict("lightgbm", {}, X[:400], y[:400], np.vstack([probe, X[450:]]))
    pb, _ = M.fit_predict("lightgbm", {}, X[:400], y[:400], np.vstack([probe, changed]))
    assert np.array_equal(pa[:50], pb[:50])
    assert d1["n_trees"] >= 1 and "lightgbm" in M.library_versions()
    with pytest.raises(ValueError):
        M.fit_predict("lightgbm", {}, X[:50], np.zeros(50, dtype=int), X[50:60])


def test_expected_calibration_error():
    rng = np.random.default_rng(3)
    p = rng.uniform(0, 1, 200_000)
    y = (rng.uniform(0, 1, p.size) < p).astype(float)
    assert W.metrics(y, p, 0.5)["ece"] == pytest.approx(0.0, abs=0.01)
    over = np.where(p > 0.5, 0.99, 0.01)
    assert W.metrics(y, over, 0.5)["ece"] > 0.2
    assert W.metrics(np.array([]), np.array([]), 0.5)["ece"] is None
