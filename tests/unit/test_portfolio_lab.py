"""T-147 B12: portfolio lab (skfolio / Riskfolio-Lib). Research venv only: skipped where they are not installed."""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("skfolio")
pytest.importorskip("riskfolio")
from egxlab.quant import portfolio_lab as PL  # noqa: E402


def _returns(seed=7, n=500, k=8):
    """Planted truth: one common factor, distinct volatilities and means (rows are complete, simple returns)."""
    rng = np.random.default_rng(seed)
    f = rng.normal(0, 0.01, n)
    vol = np.linspace(0.006, 0.02, k)
    mu = np.linspace(0.0002, 0.0012, k)
    X = mu + 0.5 * f[:, None] * np.linspace(0.5, 1.5, k) + rng.normal(0, 1, (n, k)) * vol
    return pd.DataFrame(X, index=pd.bdate_range("2022-01-03", periods=n), columns=[f"A{i}" for i in range(k)])


R = _returns()


@pytest.mark.parametrize("method", PL.METHODS)
def test_weights_long_only_sum_one(method):
    kw = {"rf_annual": 0.1} if method == "max_sharpe" else {}
    if method == "turnover":
        kw = {"turnover_limit": 0.2, "prev_weights": pd.Series(1 / 8, index=R.columns)}
    out = PL.optimize(R, method, **kw)
    w = out["weights"]
    assert list(w.index) == list(R.columns)
    assert w.min() >= 0 and abs(w.sum() - 1) < 1e-9
    assert out["library_versions"]["skfolio"] and out["training_window"][2] == len(R)


@pytest.mark.parametrize("cov", PL.COVS)
def test_covariances_run(cov):
    w = PL.optimize(R, "min_variance", cov=cov)["weights"]
    assert abs(w.sum() - 1) < 1e-9


def test_hrp_skfolio_matches_riskfolio():
    a = PL.optimize(R, "hrp")["weights"]
    b = PL.riskfolio_hrp(R)
    assert np.abs(a - b).max() < 1e-6


def test_max_sharpe_uses_rf():
    lo = PL.optimize(R, "max_sharpe", rf_annual=0.0)["weights"]
    hi = PL.optimize(R, "max_sharpe", rf_annual=0.35)["weights"]
    assert np.abs(lo - hi).max() > 1e-3
    series = pd.Series(0.35, index=R.index)
    assert np.allclose(PL.optimize(R, "max_sharpe", rf_annual=series)["weights"], hi, atol=1e-9)
    assert PL.rf_per_period(0.0252, R.index) == pytest.approx(1.0252 ** (1 / 252) - 1)


def test_turnover_limit_respected_and_binding():
    prev = pd.Series(1 / 8, index=R.columns)
    free = PL.optimize(R, "min_variance")["weights"]
    assert (free - prev).abs().sum() > 0.3          # the unconstrained answer is far from equal weight
    w = PL.optimize(R, "turnover", turnover_limit=0.15, prev_weights=prev)["weights"]
    assert (w - prev).abs().sum() <= 0.15 + 1e-6


def test_min_variance_beats_equal_weight_in_sample():
    w = PL.optimize(R, "min_variance")["weights"].to_numpy()
    S = np.cov(R.to_numpy().T)
    assert w @ S @ w < np.full(8, 1 / 8) @ S @ np.full(8, 1 / 8)


def test_denoised_cov_is_psd_and_symmetric():
    from skfolio.moments import DenoiseCovariance
    C = DenoiseCovariance().fit(R.to_numpy()).covariance_
    assert np.allclose(C, C.T) and np.linalg.eigvalsh(C).min() > -1e-12


def test_refusals():
    with pytest.raises(ValueError):
        PL.optimize(R, "nope")
    bad = R.copy()
    bad.iloc[3, 2] = np.nan
    with pytest.raises(ValueError):
        PL.optimize(bad, "hrp")
    with pytest.raises(ValueError):
        PL.optimize(R, "turnover")
    with pytest.raises(ValueError):
        PL.optimize(R, "min_cdar", cov="oas")
