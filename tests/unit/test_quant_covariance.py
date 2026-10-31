"""Marchenko-Pastur covariance cleaning (``quant.covariance``): the aspect-ratio convention and its two edges against
hand arithmetic, a planted factor recovered from noise, pure noise left as identity, the structural invariants of a
correlation matrix (symmetry, unit diagonal, PSD, trace, preserved variances), the singular ``N >= T`` case, the
training-only guarantee, and the downstream allocation the cleaning actually produces."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import covariance as CV
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import ENGINES, MethodRefused, load_engines, run_experiment, validate_params


def _p(**kw):
    return validate_params(CV.SPEC, kw)


def _panel(rets: np.ndarray, cols: list[str] | None = None) -> ResearchPanel:
    """A SYNTHETIC panel whose close-to-close returns are exactly ``rets`` (cumulated from 100)."""
    cols = cols or [f"A{i:02d}" for i in range(rets.shape[1])]
    idx = pd.Index(pd.date_range("2024-01-01", periods=len(rets), freq="D"), name="session")
    close = pd.DataFrame(100.0 * np.cumprod(1.0 + rets, axis=0), index=idx, columns=cols)
    return ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=idx, columns=cols))


def _planted(T: int = 1000, N: int = 20, seed: int = 0, scale: float = 0.01) -> tuple[np.ndarray, np.ndarray]:
    """One strong common factor plus IID noise, in the standard one-factor correlation form:

        r_i = scale * (b_i * f + sqrt(1 - b_i^2) * e_i),   f, e_i ~ N(0, 1) iid

    so every asset has unit variance and ``corr(r_i, r_j) = b_i b_j``. The population top eigenvector of the
    correlation matrix is then exactly proportional to the loadings ``b``, which makes the recovery check sharp."""
    rng = np.random.default_rng(seed)
    b = np.linspace(0.4, 0.9, N)
    return scale * (b * rng.normal(size=(T, 1)) + np.sqrt(1 - b ** 2) * rng.normal(size=(T, N))), b


# ------------------------------------------------------------------------- 1. the aspect-ratio convention
def test_aspect_ratio_convention_is_q_equals_T_over_N():
    """Hand arithmetic: q = T/N, lambda_pm = (1 -+ sqrt(1/q))^2 = 1 -+ 2 sqrt(1/q) + 1/q."""
    # T=40, N=10 -> q=4, 1/q=0.25, sqrt=0.5: edges 2.25 and 0.25 exactly
    assert CV.mp_edges(40, 10) == pytest.approx((2.25, 0.25), abs=1e-15)
    # T=100, N=10 -> q=10, sqrt(0.1)=0.31622776601683794: 1 + 2*sqrt(0.1) + 0.1 and 1 - 2*sqrt(0.1) + 0.1
    assert CV.mp_edges(100, 10) == pytest.approx((1.7324555320336759, 0.4675444679663241), abs=1e-15)
    # T=1000, N=10 -> q=100, 1/q=0.01: (1 + 0.1)^2 = 1.21. The INVERTED convention, q = N/T with sqrt(T/N),
    # would give (1 + 10)^2 = 121 here, so this number separates the two conventions.
    hi, lo = CV.mp_edges(1000, 10)
    assert hi == pytest.approx(1.21, abs=1e-15) and lo == pytest.approx(0.81, abs=1e-15)
    assert hi < 4.0                                     # q > 1 always keeps lambda_plus below 4


def test_edges_are_ordered_and_move_the_right_way_with_q():
    for T, N in ((10, 10), (20, 10), (100, 10), (1000, 10), (500, 60)):
        hi, lo = CV.mp_edges(T, N)
        assert hi >= lo >= 0.0
    # more observations per asset narrows the band onto 1 from both sides
    his = [CV.mp_edges(T, 10)[0] for T in (10, 20, 50, 100, 1000, 10000)]
    los = [CV.mp_edges(T, 10)[1] for T in (10, 20, 50, 100, 1000, 10000)]
    assert all(a > b for a, b in zip(his, his[1:]))
    assert all(a < b for a, b in zip(los, los[1:]))
    # q = 1000 still leaves the band (1.0642, 0.9376): it narrows onto 1 but does not reach it
    assert his[-1] == pytest.approx(1.0642455532033679, abs=1e-12)
    assert los[-1] == pytest.approx(0.9377544467966321, abs=1e-12)
    assert abs(his[-1] - 1.0) < abs(his[0] - 1.0) and abs(los[-1] - 1.0) < abs(los[0] - 1.0)


def test_q_equal_one_puts_the_lower_edge_exactly_at_zero():
    hi, lo = CV.mp_edges(10, 10)
    assert lo == 0.0 and hi == 4.0
    for n in (3, 7, 25):
        assert CV.mp_edges(n, n) == (4.0, 0.0)
    with pytest.raises(ValueError, match="at least one observation"):
        CV.mp_edges(0, 5)


# ---------------------------------------------------------------- 2. a planted factor is recovered from noise
def test_one_planted_factor_gives_exactly_one_eigenvalue_above_the_edge():
    Y, b = _planted()
    corr = np.corrcoef(Y, rowvar=False)
    cleaned, rep = CV.clean_correlation(corr, len(Y))
    assert rep["n_signal"] == 1, f"expected exactly one signal eigenvalue, got {rep['n_signal']}"
    assert rep["n_noise"] == len(b) - 1
    assert rep["eigenvalues"][0] > rep["lambda_plus"] > rep["eigenvalues"][1]
    lam, vec = CV._decompose(corr)
    assert abs(float(np.corrcoef(vec[:, 0], b)[0, 1])) > 0.95        # the top eigenvector is the factor loadings
    # and the cleaning keeps it: the cleaned matrix still has that eigenvalue, the noise band is flattened
    lam_c, _ = CV._decompose(cleaned)
    assert lam_c[0] == pytest.approx(lam[0], rel=0.05)
    assert np.ptp(lam_c[1:]) < np.ptp(lam[1:])                      # the noise eigenvalues are now nearly equal


# ---------------------------------------------------------------------------------------- 3. pure noise
def test_pure_noise_leaves_the_identity_and_no_signal_eigenvalues():
    """Tolerance: at most ONE eigenvalue above lambda_plus. The MP edge is an asymptotic limit and the largest sample
    eigenvalue converges to it from above at the Tracy-Widom rate, so a single marginal exceedance is ordinary
    finite-sample behaviour; two or more would mean the panel is not noise. Measured over seeds 0-11 at T=2000, N=10
    the count is 0 for eleven seeds and 1 for one."""
    for seed in (0, 1, 2, 3):
        rng = np.random.default_rng(seed)
        X = rng.normal(size=(2000, 10))
        corr = np.corrcoef(X, rowvar=False)
        cleaned, rep = CV.clean_correlation(corr, len(X))
        assert rep["n_signal"] <= 1, f"seed {seed}: {rep['n_signal']} eigenvalues above the edge in pure noise"
        assert np.abs(cleaned - np.eye(10)).max() < 0.02, "pure noise should clean back to (near) the identity"
        assert np.allclose(cleaned, np.eye(10), atol=0.05)


# ------------------------------------------------------------------------- 4. structural invariants
def test_structural_invariants_of_the_cleaned_matrix():
    Y, _ = _planted()
    cov = np.cov(Y, rowvar=False)
    cleaned_cov, rep = CV.mp_clean_cov(cov, len(Y))
    sd = np.sqrt(np.diag(cov))
    cleaned_corr = cleaned_cov / np.outer(sd, sd)
    assert np.abs(cleaned_corr - cleaned_corr.T).max() <= 1e-12                     # symmetric
    assert np.abs(np.diag(cleaned_corr) - 1.0).max() <= 1e-12                       # unit diagonal
    assert np.linalg.eigvalsh(0.5 * (cleaned_corr + cleaned_corr.T)).min() >= -1e-10  # PSD
    assert abs(np.trace(cleaned_corr) - np.trace(corr_of(cov))) <= 1e-10            # trace preserved
    assert rep["trace_preserved"] is True and rep["diagonal_preserved"] is True
    assert rep["max_asymmetry"] <= 1e-12
    # the variances are preserved exactly (relative 1e-12), so only the dependence was rewritten
    assert np.allclose(np.diag(cleaned_cov), np.diag(cov), rtol=1e-12, atol=0)
    assert np.abs(np.diag(cleaned_cov) - np.diag(cov)).max() <= 1e-15 * np.diag(cov).max()
    # and the off-diagonal correlations did move: this is a cleaning, not a copy
    assert np.abs(cleaned_corr - corr_of(cov))[~np.eye(len(cov), dtype=bool)].max() > 1e-3


def corr_of(cov: np.ndarray) -> np.ndarray:
    sd = np.sqrt(np.diag(cov))
    return cov / np.outer(sd, sd)


def test_spectrum_table_reports_every_eigenvalue_and_the_edges_it_used():
    Y, b = _planted()
    corr = np.corrcoef(Y, rowvar=False)
    spec = CV.spectrum_table(corr, len(Y))
    assert list(spec.columns) == ["eigenvalue", "lambda_minus", "lambda_plus", "is_noise", "cleaned_value",
                                  "after_rescale"]
    assert len(spec) == len(b) and spec.index.name == "rank"
    assert spec["eigenvalue"].is_monotonic_decreasing
    assert (spec["lambda_plus"] == CV.mp_edges(len(Y), len(b))[0]).all()
    assert int(spec["is_noise"].sum()) == len(b) - 1
    # the noise eigenvalues all take the same cleaned value, which is their average
    noise = spec[spec["is_noise"]]
    assert noise["cleaned_value"].nunique() == 1
    assert noise["cleaned_value"].iloc[0] == pytest.approx(noise["eigenvalue"].mean(), abs=1e-15)
    assert spec.loc[1, "cleaned_value"] == pytest.approx(spec.loc[1, "eigenvalue"], abs=1e-15)


# ------------------------------------------------------------------- 5. singular: N >= T
def test_the_singular_n_ge_t_case_returns_a_psd_result_and_never_a_nan():
    rng = np.random.default_rng(4)
    T, N = 5, 10                                          # fewer observations than assets
    X = rng.normal(size=(T, N))
    cov = np.cov(X, rowvar=False)
    assert np.linalg.matrix_rank(cov) < N                 # the premise: the sample matrix is singular
    cleaned, rep = CV.mp_clean_cov(cov, n_obs=T)
    assert np.isfinite(cleaned).all()                     # never a NaN
    assert np.abs(cleaned - cleaned.T).max() <= 1e-12
    lam = np.linalg.eigvalsh(0.5 * (cleaned + cleaned.T))
    assert lam.min() >= -1e-10                            # PSD
    assert rep["lambda_minus"] > 0                        # q < 1 puts the lower edge above zero
    assert rep["n_noise"] >= 1 and rep["trace_preserved"] is True
    assert np.allclose(np.diag(cleaned), np.diag(cov), rtol=1e-12, atol=0)
    sd = np.sqrt(np.diag(cov))
    assert np.abs(np.diag(cleaned / np.outer(sd, sd)) - 1.0).max() <= 1e-12


def test_a_zero_variance_asset_and_a_non_finite_input_are_refused_with_a_reason():
    Y, _ = _planted(T=300, N=5)
    cov = np.cov(Y, rowvar=False)
    bad = cov.copy()
    bad[2, :] = 0.0
    bad[:, 2] = 0.0                                       # an asset with no usable return
    # the class is the claim: a data condition is a MethodRefused (REFUSED), a broken contract a plain ValueError
    with pytest.raises(MethodRefused, match="zero or negative sample variance"):
        CV.mp_clean_cov(bad, 300)
    nan_cov = cov.copy()
    nan_cov[0, 1] = np.nan
    with pytest.raises(MethodRefused, match="non-finite entry"):
        CV.mp_clean_cov(nan_cov, 300)
    with pytest.raises(ValueError, match="must be square") as ei:
        CV.clean_correlation(np.zeros((3, 4)), 100)
    assert type(ei.value) is ValueError, "a non-square matrix is a contract break, not a domain refusal"


# ---------------------------------------------------------------------------- 6. training-only estimation
def test_changing_the_test_window_does_not_change_the_fitted_eigenvalues_at_all():
    panel = synthetic_panel(seed=5, n_assets=6, n_sessions=500)
    n_train = int(499 * 0.6) + 1                                     # rows the engine fits on
    later = panel.close.copy()
    tail = later.iloc[n_train + 1:]
    later.iloc[n_train + 1:] = tail.to_numpy() * np.linspace(1.0, 3.0, len(tail))[:, None]
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, panel.volume)
    a = CV.run(panel, _p(), 0, CostAssumptions())
    b = CV.run(other, _p(), 0, CostAssumptions())
    np.testing.assert_array_equal(a.artifacts["spectrum"]["eigenvalue"].to_numpy(),
                                  b.artifacts["spectrum"]["eigenvalue"].to_numpy())   # bit-identical
    np.testing.assert_array_equal(a.artifacts["covariance_cleaned"].to_numpy(),
                                  b.artifacts["covariance_cleaned"].to_numpy())
    assert a.summary["lambda_plus"] == b.summary["lambda_plus"]
    # ... and changing the TRAINING window does change them
    trained = panel.close.copy()
    trained.iloc[10:n_train] = trained.iloc[10:n_train].to_numpy() * np.linspace(1.0, 2.0, n_train - 10)[:, None]
    c = CV.run(ResearchPanel("SYNTHETIC", trained, panel.withheld, panel.volume), _p(), 0, CostAssumptions())
    assert not np.array_equal(a.artifacts["spectrum"]["eigenvalue"].to_numpy(),
                              c.artifacts["spectrum"]["eigenvalue"].to_numpy())


def test_masked_and_gapped_rows_are_dropped_and_counted():
    panel = synthetic_panel(seed=7, n_assets=4, n_sessions=400, mask_prob=0.02, missing_prob=0.01)
    res = CV.run(panel, _p(), 0, CostAssumptions())
    assert res.summary["n_train_rows_dropped"] > 0
    assert res.summary["n_test_rows_excluded_gap_or_mask"] > 0


# ------------------------------------------------------------------------------- 7. the downstream allocation
def test_the_cleaned_allocation_is_a_valid_portfolio_and_differs_from_the_raw_sample_one():
    Y, _ = _planted(T=1200, N=8, seed=3)
    # heterogeneous noise so the inverse-variance and cleaned solutions genuinely differ
    Y = Y * np.linspace(0.6, 1.8, Y.shape[1])
    panel = _panel(Y)
    res = CV.run(panel, _p(objective="min_variance", max_weight=0.4), 0, CostAssumptions())
    assert res.summary["status"] == "OPTIMAL"
    alloc = res.artifacts["allocation"]
    assert {"mp_cleaned", "sample", "ledoit_wolf"} <= set(alloc.columns)
    for mode in ("mp_cleaned", "sample", "ledoit_wolf"):
        w = alloc[mode].drop("CASH")
        assert w.sum() == pytest.approx(1.0, abs=1e-10)          # weights sum to 1
        assert (w >= -1e-12).all()                              # long only
        assert w.max() <= 0.4 + 1e-6                            # within the stated bound
    assert alloc.loc["CASH", "mp_cleaned"] == 0.0
    gap = (alloc["mp_cleaned"].drop("CASH") - alloc["sample"].drop("CASH")).abs().max()
    assert gap > 1e-4, f"the cleaned allocation should differ from the raw sample one, max gap {gap:.3e}"
    # and the engine's own invariants are in the summary
    assert res.summary["trace_preserved"] is True and res.summary["is_psd"] is True
    assert res.summary["n_noise_eigenvalues"] + res.summary["n_signal_eigenvalues"] == res.summary["n_assets"]
    assert res.summary["min_eigenvalue"] >= -1e-10
    assert res.summary["aspect_ratio_q"] == pytest.approx(res.summary["n_train_rows"] / res.summary["n_assets"])
    assert len(res.summary["top_eigenvalues"]) == CV.SPEC.params[2].default


def test_cash_sleeve_bounds_and_oos_keys():
    panel = synthetic_panel(seed=9, n_assets=5, n_sessions=500)
    res = CV.run(panel, _p(cash_weight=0.15, max_weight=0.5), 0, CostAssumptions(spread_bps=20))
    alloc = res.artifacts["allocation"]
    assert alloc.loc["CASH", "mp_cleaned"] == pytest.approx(0.15)
    assert alloc["mp_cleaned"].sum() == pytest.approx(1.0)
    assert alloc["mp_cleaned"].drop("CASH").max() <= 0.5 * 0.85 + 1e-6
    for key in ("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown"):
        assert key in res.summary
    assert set(res.artifacts["oos_comparison"]["portfolio"]) >= {"mp_cleaned", "sample", "ledoit_wolf",
                                                                 "equal_weight", "inverse_volatility"}
    assert (res.artifacts["oos_comparison"]["rebalance_costs"] > 0).all()
    # the sample baseline is not listed twice: it IS the sample mode's portfolio under the same bounds
    assert res.summary["duplicate_baselines_dropped"] == ["sample_min_variance"]


def test_an_infeasible_bound_is_reported_and_not_relaxed():
    panel = synthetic_panel(seed=3, n_assets=6, n_sessions=400)
    res = CV.run(panel, _p(max_weight=0.1), 0, CostAssumptions())      # 0.1 x 6 < 1
    assert res.summary["status"] == "INFEASIBLE"
    assert "cannot sum" in res.summary["reason"]
    assert "oos_total_return" not in res.summary                       # nothing was held, so nothing is claimed
    diag = res.artifacts["allocation_diagnostics"]
    assert (diag["status"] == "INFEASIBLE").all()
    assert res.artifacts["allocation"].empty


def test_the_allocation_diagnostics_separate_the_cash_sleeve():
    """Each mode's row must satisfy the same sleeve identity the frontier engine uses, so the two engines cannot
    report different meanings for the same cash weight."""
    res = CV.run(synthetic_panel(seed=6, n_assets=5, n_sessions=500), _p(cash_weight=0.2), 0,
                 CostAssumptions(cash_rate_annual=0.05))
    rows = res.artifacts["allocation_diagnostics"]
    assert set(rows.index) == {"sample", "mp_cleaned", "ledoit_wolf"}
    for _, row in rows.iterrows():
        assert row["cash_weight"] == pytest.approx(0.2)
        assert row["risky_sum_weights"] == pytest.approx(1.0, abs=1e-9)
        assert row["total_expected_return_ann"] == pytest.approx(
            0.8 * row["risky_expected_return_ann"] + 0.2 * 0.05, rel=1e-12)
        assert row["total_volatility_ann"] == pytest.approx(0.8 * row["risky_volatility_ann"], rel=1e-12)
    alloc = res.artifacts["allocation"]
    assert alloc.loc["CASH"].to_numpy() == pytest.approx([0.2, 0.2, 0.2])
    assert alloc.drop("CASH").sum().to_numpy() == pytest.approx([0.8, 0.8, 0.8], abs=1e-9)
    s = res.summary
    assert s["risky_expected_return_ann"] is not None and s["cash_return_assumed_ann"] == pytest.approx(0.05)
    for gone in ("expected_return_ann", "volatility_ann", "max_weight_used", "effective_n"):
        assert gone not in s, gone


def test_the_engine_is_registered_and_reports_its_contract():
    load_engines()
    spec, fn = ENGINES["covariance"]
    assert spec.version == "mp-cleaning/5" and spec.family == "portfolio" and fn is CV.run
    assert spec.produces == ("covariance_cleaned",)
    assert spec.comparable == ("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown")
    assert spec.uses_costs is True and spec.min_assets == 2
    assert any("q = T/N" in x or "Marchenko" in x for x in (spec.purpose, spec.summary))
    assert any("asymptotic" in x for x in spec.limitations)


def test_every_declared_port_exists_as_an_artifact_of_that_name(tmp_path):
    """A port name IS an artifact name (study.py): a declared port with no artifact of that name can never be fed."""
    load_engines()
    q = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(q, "covariance", panel_spec={"kind": "synthetic", "seed": 3, "n_assets": 4,
                                                         "n_sessions": 400}, params={})
    assert rec.status == "SUCCEEDED", rec.error
    for port in ENGINES["covariance"][0].produces:
        assert port in rec.artifacts, f"covariance declares port {port} but saves no artifact of that name"
    assert q.table(rec.experiment_id, "covariance_cleaned").shape == (4, 4)


def test_the_workbench_path_records_a_succeeded_experiment(tmp_path):
    q = QuantHome(tmp_path / "q")
    rec, new = run_experiment(q, "covariance", panel_spec={"kind": "synthetic", "seed": 6, "n_assets": 6,
                                                           "n_sessions": 600}, params={"mode": "mp_cleaned"})
    assert new and rec.status == "SUCCEEDED", rec.error
    for key in ("aspect_ratio_q", "n_assets", "n_train_rows", "n_noise_eigenvalues", "n_signal_eigenvalues",
                "lambda_plus", "lambda_minus", "trace_preserved", "max_asymmetry", "min_eigenvalue", "is_psd",
                "input_min_eigenvalue", "cleaned_min_eigenvalue", "psd_tolerance", "covariance_raw_note",
                "train_rows_rank_deficient", "mode", "oos_total_return", "oos_vol_ann", "oos_sharpe_ann",
                "oos_max_drawdown"):
        assert key in rec.summary, key
    assert rec.summary["train_rows_rank_deficient"] is False
    assert "full column rank" in rec.summary["covariance_raw_note"]
    spec = q.table(rec.experiment_id, "spectrum")
    assert list(spec.columns) == ["eigenvalue", "lambda_minus", "lambda_plus", "is_noise", "cleaned_value",
                                  "after_rescale"]
    assert spec["after_rescale"].sum() == pytest.approx(rec.summary["n_assets"], abs=1e-9)
    assert len(spec) == rec.summary["n_assets"]
    cov = q.table(rec.experiment_id, "covariance_cleaned")
    assert cov.shape == (6, 6) and np.allclose(cov.to_numpy(), cov.to_numpy().T)
    assert q.table(rec.experiment_id, "allocation").shape[0] == 7          # six assets plus CASH


def test_a_domain_refusal_and_a_contract_error_are_different_claims(tmp_path):
    """REFUSED means the method declined the data or parameters it was given; FAILED means something broke. Both engines
    used to raise plain ValueError everywhere, so an empty panel was filed as a crash and the register hid the
    difference. This checks the split at the exception class and, for the parameter case, in the saved record."""
    with pytest.raises(MethodRefused, match="zero or negative sample variance"):
        CV.mp_clean_cov(np.zeros((4, 4)), 100)
    with pytest.raises(MethodRefused, match="non-finite entry"):
        CV.mp_clean_cov(np.full((4, 4), np.nan), 100)
    with pytest.raises(MethodRefused, match="at least one observation"):
        CV.mp_edges(0, 4)
    err = None
    try:                                                    # a non-square input is a bug in the caller, not a refusal
        CV.clean_correlation(np.zeros((3, 4)), 100)
    except ValueError as e:
        err = e
    assert type(err) is ValueError and "must be square" in str(err)
    try:
        CV.covariance_for(pd.DataFrame({"A": [1.0, 2.0], "B": [3.0, 4.0]}), "lasso")
        raise AssertionError("unknown mode should not pass")
    except ValueError as e:
        assert type(e) is ValueError and "unknown covariance mode" in str(e)

    q = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(q, "covariance", panel_spec={"kind": "synthetic", "seed": 3, "n_assets": 4,
                                                         "n_sessions": 400},
                            params={"min_weight": 0.6, "max_weight": 0.1})
    assert rec.status == "REFUSED" and "min_weight" in rec.error
    assert rec.error.startswith("min_weight must not exceed max_weight")


# ----------------------------------------------------------- the positive-semidefinite precondition (P2 review F11)
def _non_psd_correlation(p_: int = 10, seed: int = 0) -> np.ndarray:
    """A symmetric unit-diagonal matrix with a genuine negative eigenvalue - the shape of a hand-repaired or stale
    correlation matrix. Built the way the review built it: a two-factor correlation pushed non-PSD, diagonal restored."""
    rng = np.random.default_rng(seed)
    loadings = rng.uniform(0.4, 0.9, size=(p_, 2))
    c = loadings @ loadings.T + np.eye(p_) * 0.1
    sd = np.sqrt(np.diag(c))
    c = c / np.outer(sd, sd)
    v = rng.normal(0, 1.2, size=p_)
    u = rng.normal(size=p_)
    u /= np.linalg.norm(u)
    c = c - np.abs(v).mean() * np.outer(u, u)
    np.fill_diagonal(c, 1.0)
    assert np.linalg.eigvalsh(0.5 * (c + c.T)).min() < -1e-6
    return 0.5 * (c + c.T)


def test_a_non_psd_input_is_refused_instead_of_returning_a_non_correlation():
    """The defect this closes: clip-then-renormalise does NOT repair a non-PSD matrix.

    A historical measurement on this host before the guard recorded 197 of 300 such inputs coming back still non-PSD
    or with an entry outside [-1, 1] (worst eigenvalue -0.0855, worst entry 1.0830); that figure is not reproducible
    as stated from any procedure in the repository and does not describe the guarded code."""
    c = _non_psd_correlation()
    with pytest.raises(MethodRefused, match="not a positive semi-definite correlation matrix"):
        CV.clean_correlation(c, 60)
    with pytest.raises(MethodRefused, match="positive semi-definite"):
        CV.mp_clean_cov(c * 0.04, 60)


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_the_guard_refuses_instead_of_emitting_an_invalid_matrix(seed):
    c = _non_psd_correlation(12, seed)
    for n_obs in (20, 60, 240):
        try:
            out, _ = CV.clean_correlation(c, n_obs)
        except MethodRefused as e:
            assert "smallest eigenvalue" in str(e)
        else:
            eig = np.linalg.eigvalsh(0.5 * (out + out.T))
            assert eig.min() >= -1e-9 and np.abs(out).max() <= 1 + 1e-9, \
                f"an invalid correlation matrix was returned for n_obs={n_obs}"


def test_a_rank_deficient_SAMPLE_correlation_still_passes_the_guard():
    """q < 1 puts exact zeros under lambda_minus. Those are float-level negatives at worst, so the cleaner must not
    refuse the very case it exists for."""
    rng = np.random.default_rng(7)
    Y = rng.normal(size=(10, 20))                       # T=10 rows, N=20 assets: 10 exact zero eigenvalues
    corr = np.corrcoef(Y, rowvar=False)
    assert np.linalg.matrix_rank(corr) <= 10
    cleaned, rep = CV.clean_correlation(corr, 10)
    assert rep["input_min_eigenvalue"] >= -CV.PSD_TOL            # exact zeros, float noise either side
    assert rep["n_noise"] == 20                                  # at q=0.5 even the top eigenvalue is inside the band
    assert np.allclose(cleaned, np.eye(20), atol=1e-12)          # all-noise -> the identity
    eig = np.linalg.eigvalsh(cleaned)
    assert eig.min() >= -1e-9 and np.abs(cleaned).max() <= 1 + 1e-9


def test_the_reported_spectrum_is_the_spectrum_of_the_matrix_handed_back():
    """cleaned_value is what the rebuild uses; after_rescale is what the returned matrix actually has. The rescale to
    unit diagonal moves the signal eigenvalues too, and the payload used to claim otherwise by silence."""
    Y, _ = _planted(T=300, N=8)
    corr = np.corrcoef(Y, rowvar=False)
    cleaned, rep = CV.clean_correlation(corr, len(Y))
    own = np.sort(np.linalg.eigvalsh(cleaned))[::-1]
    assert rep["post_rescale_eigenvalues"] == pytest.approx(own, abs=1e-10)
    spec = CV.spectrum_table(corr, len(Y))
    assert spec["after_rescale"].to_numpy() == pytest.approx(own, abs=1e-10)
    assert spec["cleaned_value"].to_numpy()[0] != pytest.approx(own[0], abs=1e-12)


def test_too_few_complete_training_rows_is_a_refusal_not_a_crash(tmp_path):
    """The frontier estimator's own guard raises a plain ValueError, which the register files as FAILED - a crash, not
    a decision about this panel. At the covariance boundary it must arrive as REFUSED with its reason."""
    q = QuantHome(tmp_path / "q")
    # 51 sessions -> 50 return rows; train_fraction 0.58 -> 29 training rows, below max(30, 2N), 21 test rows
    rec, _ = run_experiment(q, "covariance", panel_spec={"kind": "synthetic", "seed": 4, "n_assets": 3,
                                                        "n_sessions": 51},
                           params={"train_fraction": 0.58})
    assert rec.status == "REFUSED", (rec.status, rec.error)
    assert "too few to estimate a covariance" in rec.error
    assert "complete training rows" in rec.error
