"""T-009 independent verification of ``egxlab.quant.covariance`` (``mp-cleaning/3``).

Synthetic data only, no network. Every expected value comes from ``_ref_clean`` below (constant-residual-eigenvalue
clipping written from numpy alone: Laloux, Cizeau, Bouchaud & Potters 1999; Lopez de Prado, Machine Learning for Asset
Managers 2020 section 2, rescaled to unit diagonal), from closed forms, from numpy/scikit-learn/cvxpy called directly, or
from simulation. No expected value is taken from engine output; pins of current engine output are labelled as pins.

Group -> claim / hypothesis (ids from ``outputs/tasks/T-009/PREREGISTRATION.md``)
  K1, S2        edges against the closed form and against simulated i.i.d. Gaussian nulls (tolerances in the log, taken
                from a calibration run on seeds 1000-1199 BEFORE the test seeds 0-199 were compared)
  G1 (K2, K3)   engine against the hand implementation on random PSD correlations, 1e-12
  G2            boundary: an eigenvalue exactly at lambda_plus is noise (inclusive, no epsilon)
  G3 (S3)       sigma^2 = 1 convention: quantified, a CONVENTION (no xfail)
  G4            1/T against 1/(T-1): the correlation is scale free; T passed is the row count
  G5            rank-deficient q < 1
  K4            refusals and the PSD tolerance boundary
  K5, G6        gap/mask rows dropped, estimation window keys, training-only (allocations too)
  K6, G7        same rows, same mu, same optimiser; the duplicate-baseline drop
  G8 (K7)       the docstring's measured numbers
  G9            trace_preserved is an identity; diagonal_preserved is meaningful
  F-1..F-3      confirmed deviations: strict xfail asserting the correct behaviour plus a passing pin with the measured
                magnitude (T-004 convention)

Paper layer (revision 1; spec ``outputs/tasks/T-009/conformance/METHOD_SPEC.md``, source P012 = Laloux, Cizeau, Bouchaud
& Potters, PRL 83(7) 1467-1470, 1999, checked against page renders; expected values come from the paper formulas)
  S1 centring/1/T/unit vol   -> test_G4 (correlation identical for 1/T and 1/(T-1))
  S2 Q = T/N                 -> test_K1 (closed form), test_G4 (T is the complete-row count), test_S2 simulations
  S3 edges with sigma^2      -> test_P012_edges_with_explicit_sigma_squared (sigma^2 = 1 equals mp_edges; 0.74 does not)
                               and test_G3 (class counts); the engine uses the paper's NOMINAL edge (sigma^2 = 1 for
                               unit-variance data) and does not implement the market-mode / fitted-sigma^2 refinement;
                               an undeclared simplification in the engine docstring (Low, disclosure)
  S4 threshold               -> test_G2 (inclusive boundary); test_S4_band_is_one_sided_variant (P012's band is two-sided
                               [lambda_min, lambda_max]; the engine also replaces eigenvalues below lambda_minus: Low)
  S5 constant replacement    -> test_P012_trace_preserving_constant_replacement
  S6 unit-diagonal rescale   -> test_G1/test_G9 (not in P012; sources outside the library)
  S7 q < 1 zeros             -> test_G5 (P012 states Q >= 1; the zero atom is from the unread P011)
  S8 Ledoit-Wolf comparator  -> test_G7 (sklearn); frontier internals inherit T-008
Status of the three claims: the Marchenko-Pastur theorem (P011) is unread -> UNRESOLVED as a source (the band formula is
pinned only through P012, which states it); the Laloux noise identification conforms to P012's nominal edge with
sigma^2 = 1 (not its fitted refinement, undeclared in the engine); the clipping follows P012's concluding proposal (a
constant eigenvalue for the noise band, trace preserved); the rescale to unit diagonal comes from sources outside the
library (Laloux et al. 2000, Lopez de Prado 2020).
F-4 (Low-Medium, labelling): see test_F4_pin_docstring_overstates_what_P012_says (a wording repair, no xfail).
Revision 2: S2 simulation tolerances are 3 x the single-draw sd while the observed bias is about -1.8 sd, so the
simulation catches only gross edge errors; the K1 closed-form tests carry the precision. G8's printed measurements are
historical (they predate the PSD guard): not reproducible as stated.
"""
from __future__ import annotations

import math

import cvxpy as cp
import numpy as np
import pandas as pd
import pytest
from sklearn.covariance import LedoitWolf

from egxlab.quant import covariance as CV
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.panel import ResearchPanel, synthetic_panel
from egxlab.quant.workbench import MethodRefused, validate_params

PPY = 252


def _iso(x):
    return pd.Timestamp(x).date().isoformat()


def _p(**kw):
    return validate_params(CV.SPEC, kw)


# ------------------------------------------------------------------------------------------------ hand reference
def _ref_clean(c: np.ndarray, t: int, sigma2: float = 1.0):
    """Constant-residual-eigenvalue clipping, written from the definition. Returns (cleaned, eigenvalues desc,
    is_noise desc). sigma2 = 1 is the engine's convention; other values are used only by the G3 quantification."""
    n = c.shape[0]
    lam, vec = np.linalg.eigh(0.5 * (c + c.T))
    lam, vec = lam[::-1], vec[:, ::-1]
    lam_plus = sigma2 * (1.0 + math.sqrt(n / t)) ** 2
    noise = lam <= lam_plus
    lam2 = lam.copy()
    if noise.any():
        lam2[noise] = lam[noise].mean()
    rebuilt = (vec * lam2) @ vec.T
    d = np.sqrt(np.diag(rebuilt))
    out = rebuilt / np.outer(d, d)
    return 0.5 * (out + out.T), lam, noise


def _planted(t: int = 1000, n: int = 20, seed: int = 0):
    rng = np.random.default_rng(seed)
    b = np.linspace(0.4, 0.9, n)
    return b * rng.normal(size=(t, 1)) + np.sqrt(1 - b ** 2) * rng.normal(size=(t, n)), b


def _panel(rets: np.ndarray, withheld: pd.DataFrame | None = None) -> ResearchPanel:
    cols = [f"A{i:02d}" for i in range(rets.shape[1])]
    idx = pd.Index(pd.date_range("2024-01-01", periods=len(rets), freq="D"), name="session")
    close = pd.DataFrame(100.0 * np.cumprod(1.0 + rets, axis=0), index=idx, columns=cols)
    return ResearchPanel("SYNTHETIC", close, pd.DataFrame(False, index=idx, columns=cols) if withheld is None
                         else withheld)


def _own_train(panel: ResearchPanel, fraction: float = 0.6) -> pd.DataFrame:
    """Complete training rows by the engine's documented rule, derived here from the panel without the engine."""
    c = panel.close.astype(float)
    r = (c / c.shift(1) - 1.0).mask(panel.withheld.astype(bool)).iloc[1:]
    return r.iloc[: int(len(r) * fraction)].dropna(how="any")


def _own_cov(train: pd.DataFrame) -> np.ndarray:
    return np.cov(train.to_numpy(), rowvar=False, ddof=1) * PPY


def _engine_data(t=800, n=8, seed=3):
    y, _ = _planted(t, n, seed)
    return y * np.linspace(0.006, 0.018, n)


# ======================================================================= K1 / S2: edges, closed form and simulation
@pytest.mark.parametrize("t,n", [(1000, 10), (600, 20), (200, 50), (50, 50), (40, 50), (30, 7)])
def test_K1_edges_equal_the_closed_form_for_a_correlation_matrix(t, n):
    hi, lo = CV.mp_edges(t, n)
    assert hi == pytest.approx((1 + math.sqrt(n / t)) ** 2, rel=1e-14)
    assert lo == pytest.approx((1 - math.sqrt(n / t)) ** 2, rel=1e-14, abs=1e-15)
    # algebraic identity independent of the root: lambda+ + lambda- = 2 (1 + N/T), lambda+ * lambda- = (1 - N/T)^2
    assert hi + lo == pytest.approx(2 * (1 + n / t), rel=1e-14)
    assert hi * lo == pytest.approx((1 - n / t) ** 2, rel=1e-13, abs=1e-15)


# Tolerances fixed BEFORE the test seeds were compared: calibration run on seeds 1000-1199 gave sd of the largest
# sample-correlation eigenvalue 0.0275 / 0.0333 / 0.0724, a mean bias of about -1.8 sd below lambda+ (the Tracy-Widom
# mean is negative), and P(any eigenvalue > lambda+) = 0.045 / 0.045 / 0.065. Tolerances: |mean top - lambda+| <= 3 sd
# (0.083 / 0.100 / 0.217); exceedance rate <= 0.12 (calibration + 4 binomial sd at 200 reps).
@pytest.mark.parametrize("t,n,tol", [(1000, 10, 0.083), (600, 20, 0.100), (200, 50, 0.217)])
def test_S2_simulated_iid_nulls_place_the_top_eigenvalue_at_the_engine_edge(t, n, tol):
    lp, lm = CV.mp_edges(t, n)
    tops, exceed = [], 0
    for seed in range(200):
        x = np.random.default_rng(seed).normal(size=(t, n))
        corr = np.corrcoef(x, rowvar=False)
        lam = np.linalg.eigvalsh(corr)
        tops.append(lam[-1])
        _, rep = CV.clean_correlation(corr, t)
        # exact agreement of the engine's classification with my own count against my own edge
        assert rep["n_signal"] == int((lam > (1 + math.sqrt(n / t)) ** 2).sum())
        exceed += rep["n_signal"] > 0
        assert lam[0] > lm - 0.05                   # the bottom edge is also near (never wildly inside the band)
    assert abs(np.mean(tops) - lp) <= tol, (np.mean(tops), lp)
    assert exceed / 200 <= 0.12, exceed / 200


def test_S2_inverted_root_would_be_caught_by_the_simulation():
    """The classic error, sqrt(T/N), gives an edge of 121 at T=1000, N=10; the simulated top eigenvalue is 1.16."""
    x = np.random.default_rng(0).normal(size=(1000, 10))
    top = np.linalg.eigvalsh(np.corrcoef(x, rowvar=False))[-1]
    assert abs(top - CV.mp_edges(1000, 10)[0]) < 0.1
    assert abs(top - (1 + math.sqrt(1000 / 10)) ** 2) > 100


# =============================================================================== G1: engine against the hand clipper
def test_G1_engine_equals_the_hand_implementation_on_random_psd_correlations():
    rng = np.random.default_rng(12345)
    worst, worst_cov_rel = 0.0, 0.0
    for _ in range(300):
        n = int(rng.integers(3, 31))
        q = float(np.exp(rng.uniform(np.log(0.5), np.log(50))))          # q = T/N from 0.5 to 50
        t = max(1, int(round(q * n)))
        m = int(rng.integers(n + 2, 3 * n + 40))
        k = int(rng.integers(0, 4))
        x = rng.normal(size=(m, n))
        if k:
            x = x + rng.normal(size=(m, k)) @ rng.uniform(0.3, 1.2, size=(k, n))
        corr = np.corrcoef(x, rowvar=False)
        cleaned, rep = CV.clean_correlation(corr, t)
        ref, lam, noise = _ref_clean(corr, t)
        worst = max(worst, float(np.abs(cleaned - ref).max()))
        assert np.array_equal(rep["is_noise"], noise)
        assert rep["eigenvalues"] == pytest.approx(lam, abs=1e-12)
        # K2: noise eigenvalues replaced by their average, signal kept, trace unchanged before the rescale
        assert rep["cleaned_eigenvalues"].sum() == pytest.approx(lam.sum(), abs=1e-12)
        assert rep["cleaned_eigenvalues"][~noise] == pytest.approx(lam[~noise], abs=0)
        if noise.any():
            assert np.ptp(rep["cleaned_eigenvalues"][noise]) == 0.0
        # K3 through the covariance wrapper: diag(sd) C diag(sd), variances preserved
        sd = rng.uniform(0.005, 0.05, size=n)
        cov = corr * np.outer(sd, sd)
        out, crep = CV.mp_clean_cov(cov, t)
        assert np.abs(out - ref * np.outer(sd, sd)).max() <= 1e-12 * np.outer(sd, sd).max()
        worst_cov_rel = max(worst_cov_rel, float(np.abs(np.diag(out) / np.diag(cov) - 1.0).max()))
        assert crep["diagonal_preserved"] is True
    assert worst <= 1e-12, worst
    assert worst_cov_rel <= 1e-12, worst_cov_rel


def test_G1_the_noise_band_is_not_basis_dependent():
    """Conjugating a spectrum by two different orthogonal bases gives the same cleaned spectrum: the rebuild is a
    function of the eigenvalue classes, not of an eigenvector sign or rotation inside a degenerate noise block."""
    rng = np.random.default_rng(5)
    n, t = 12, 240
    lam = np.array([3.4, 2.1, 1.05, 1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.3, 0.2])
    lam = lam * n / lam.sum()
    for _ in range(3):
        q, _r = np.linalg.qr(rng.normal(size=(n, n)))
        c = q @ np.diag(lam) @ q.T
        d = np.sqrt(np.diag(c))
        c = c / np.outer(d, d)
        out, _ = CV.clean_correlation(c, t)
        ref, *_ = _ref_clean(c, t)
        assert np.abs(out - ref).max() <= 1e-12


# ================================================================================================== G2: the boundary
def _hadamard_corr(lam):
    h = 0.5 * np.array([[1, 1, 1, 1], [1, -1, 1, -1], [1, 1, -1, -1], [1, -1, -1, 1]], dtype=float)
    return h, (h * lam) @ h.T


def test_G2_an_eigenvalue_exactly_at_lambda_plus_is_noise(monkeypatch):
    """N=4, T=16: lambda_plus = (1 + 0.5)^2 = 2.25 exactly representable. The spectrum {2.25, 1, 0.5, 0.25} with the
    +-1/2 Hadamard basis has an EXACT unit diagonal. numpy's eigh may return 2.25 +- 1 ulp, so the exact-tie rule is
    tested by feeding the engine the exact spectrum (patching only the decomposition), then the natural eigh is
    reported and the +-1e-9 neighbours are checked."""
    lam = np.array([2.25, 1.0, 0.5, 0.25])
    h, c = _hadamard_corr(lam)
    assert np.array_equal(np.diag(c), np.ones(4))
    assert CV.mp_edges(16, 4)[0] == 2.25
    monkeypatch.setattr(CV, "_decompose", lambda corr: (lam.copy(), h.copy()))
    out, rep = CV.clean_correlation(c, 16)
    assert rep["n_noise"] == 4 and rep["n_signal"] == 0           # inclusive: 2.25 <= 2.25 is noise
    assert np.abs(out - np.eye(4)).max() < 1e-12                  # every eigenvalue noise -> the identity
    # one ulp above is signal
    lam_up = lam.copy()
    lam_up[0] = np.nextafter(2.25, 3.0)
    monkeypatch.setattr(CV, "_decompose", lambda corr: (lam_up.copy(), h.copy()))
    _, rep_up = CV.clean_correlation(c, 16)
    assert rep_up["n_signal"] == 1 and rep_up["n_noise"] == 3
    monkeypatch.undo()
    # natural eigh: the classification must agree with the engine's own printed eigenvalues and the closed-form edge
    _, rep_nat = CV.clean_correlation(c, 16)
    assert np.array_equal(rep_nat["is_noise"], rep_nat["eigenvalues"] <= 2.25)


@pytest.mark.parametrize("delta,expect_signal", [(-1e-9, 0), (1e-9, 1)])
def test_G2_either_side_of_the_edge_is_classified_by_the_stated_rule(delta, expect_signal):
    lam = np.array([2.25 + delta, 1.0, 0.5 - delta / 2, 0.25 - delta / 2])
    h, c = _hadamard_corr(lam)
    _, rep = CV.clean_correlation(c, 16)
    assert rep["n_signal"] == expect_signal


# ============================================================================================ G3: sigma^2 convention
def test_G3_sigma_squared_equals_one_is_a_convention_and_is_quantified():
    """CONVENTION (not an xfail). The engine fixes the noise variance at 1 (S3). Laloux et al. fit sigma^2 = 1 -
    lambda_max/N to remove the market mode, which shrinks the edge to sigma^2 lambda_plus. On the planted one-factor
    panel (exactly ONE true factor) the engine's count is the truthful one; the fitted-sigma^2 count is larger. Pin of
    my own counts (no engine output used as an expectation): see VERIFIER_LOG G3 for the 20-panel statistics
    (T=600,N=20: sigma^2=1 -> 1.00 signal eigenvalues on every panel; fitted sigma^2 -> 5.45 on average)."""
    differing, n_fit = 0, []
    for seed in range(20):
        y, _ = _planted(600, 20, seed)
        corr = np.corrcoef(y, rowvar=False)
        lam = np.linalg.eigvalsh(corr)[::-1]
        lp = (1 + math.sqrt(20 / 600)) ** 2
        s2 = 1 - lam[0] / 20
        n1, n2 = int((lam > lp).sum()), int((lam > s2 * lp).sum())
        _, rep = CV.clean_correlation(corr, 600)
        assert rep["n_signal"] == n1                                # the engine is exactly the sigma^2 = 1 rule
        assert n1 == 1                                              # and recovers the one planted factor
        n_fit.append(n2)
        differing += n1 != n2
    assert differing == 20                                          # fitted sigma^2 changes the class count each time
    assert min(n_fit) >= 3                                          # by at least two extra "signal" eigenvalues
    assert np.mean(n_fit) > 4.0


# ============================================================================================ G4: 1/T against 1/(T-1)
def test_G4_correlation_is_identical_for_both_normalisations_and_T_is_the_row_count():
    panel = _panel(_engine_data(), None)
    train = _own_train(panel)
    t, n = train.shape
    x = train.to_numpy()
    c1 = np.cov(x, rowvar=False, ddof=1)
    c0 = np.cov(x, rowvar=False, ddof=0)
    d1, d0 = np.sqrt(np.diag(c1)), np.sqrt(np.diag(c0))
    assert np.abs(c1 / np.outer(d1, d1) - c0 / np.outer(d0, d0)).max() <= 1e-14
    res = CV.run(panel, _p(), 0, CostAssumptions())
    assert res.summary["n_train_rows"] == t
    assert res.summary["lambda_plus"] == pytest.approx((1 + math.sqrt(n / t)) ** 2, rel=1e-14)
    assert res.summary["lambda_minus"] == pytest.approx((1 - math.sqrt(n / t)) ** 2, rel=1e-13)
    assert abs(res.summary["lambda_plus"] - (1 + math.sqrt(n / (t - 1))) ** 2) > 1e-4   # not T - 1
    assert res.summary["aspect_ratio_q"] == pytest.approx(t / n, rel=1e-14)
    # the engine's covariance_raw is the ddof=1, x252 sample covariance
    assert np.abs(res.artifacts["covariance_raw"].to_numpy() - _own_cov(train)).max() <= 1e-12
    # end to end: the published covariance_cleaned is diag(sd) ref(corr) diag(sd) with my own sd, corr
    cov = _own_cov(train)
    sd = np.sqrt(np.diag(cov))
    ref, *_ = _ref_clean(cov / np.outer(sd, sd), t)
    assert np.abs(res.artifacts["covariance_cleaned"].to_numpy() - ref * np.outer(sd, sd)).max() <= 1e-12
    assert np.abs(CV.covariance_for(train, "mp_cleaned").to_numpy() - ref * np.outer(sd, sd)).max() <= 1e-12


# ====================================================================================================== G5: q < 1
def test_G5_rank_deficient_q_below_one_lifts_the_zeros_to_the_band_average():
    rng = np.random.default_rng(11)
    t, n = 20, 30
    corr = np.corrcoef(rng.normal(size=(t, n)), rowvar=False)
    lam_in = np.linalg.eigvalsh(corr)
    assert (np.abs(lam_in) < 1e-12).sum() == n - (t - 1)             # rank t-1 after centering: 11 exact zeros
    out, rep = CV.clean_correlation(corr, t)
    ref, lam, noise = _ref_clean(corr, t)
    assert np.abs(out - ref).max() <= 1e-12
    assert np.isfinite(out).all()
    assert np.abs(np.diag(out) - 1.0).max() <= 1e-12
    eig = np.linalg.eigvalsh(out)
    assert eig.min() > 1e-3                                           # zeros lifted: strictly positive definite now
    assert eig.min() == pytest.approx(rep["cleaned_eigenvalues"][noise].mean(), rel=0.2)
    assert np.abs(out - out.T).max() <= 1e-15
    assert rep["lambda_minus"] == pytest.approx((1 - math.sqrt(n / t)) ** 2) and rep["lambda_minus"] > 0
    # the zeros lie below lambda_minus, i.e. inside the replaced band
    assert (lam[noise] >= -1e-12).all() and (lam[-(n - t + 1):] < rep["lambda_minus"]).all()


# ======================================================================================= K4: refusals and boundaries
def test_K4_psd_tolerance_boundary_is_relative_to_the_spectrum_scale():
    """tolerance = 1e-8 * max(1, max|lambda|). Spectrum scale 2.0 -> tolerance 2e-8: a smallest eigenvalue of -1e-8 is
    accepted, -4e-8 refused (clear margins either side)."""
    for e, refused in ((1e-8, False), (4e-8, True)):
        lam = np.array([2.0, 1.5, 0.5 + e, -e])
        _, c = _hadamard_corr(lam)
        if refused:
            with pytest.raises(MethodRefused, match="not a positive semi-definite"):
                CV.clean_correlation(c, 400)
        else:
            out, rep = CV.clean_correlation(c, 400)
            assert rep["input_min_eigenvalue"] == pytest.approx(-e, abs=1e-10)
            assert np.abs(np.diag(out) - 1).max() <= 1e-12


def test_K4_remaining_refusal_classes():
    ok = np.eye(3)
    with pytest.raises(MethodRefused, match="non-finite"):
        CV.clean_correlation(np.array([[1, np.inf, 0], [np.inf, 1, 0], [0, 0, 1.0]]), 100)
    with pytest.raises(MethodRefused, match="zero or negative sample variance"):
        CV.mp_clean_cov(np.diag([1.0, -0.5, 2.0]), 100)
    with pytest.raises(MethodRefused, match="zero or negative sample variance"):
        CV.mp_clean_cov(np.diag([1.0, 0.0, 2.0]), 100)
    with pytest.raises(MethodRefused, match="non-finite"):
        CV.mp_clean_cov(np.array([[1.0, np.nan], [np.nan, 1.0]]), 100)
    with pytest.raises(ValueError, match="must be square") as e1:
        CV.mp_clean_cov(np.ones((2, 3)), 100)
    assert type(e1.value) is ValueError
    with pytest.raises(ValueError) as e2:
        CV.covariance_for(pd.DataFrame(np.random.default_rng(0).normal(size=(40, 2))), "nope")
    assert type(e2.value) is ValueError
    with pytest.raises(MethodRefused, match="at least one observation"):
        CV.clean_correlation(ok, 0)
    # a 1x1 matrix is a valid degenerate input and stays 1
    assert CV.clean_correlation(np.array([[1.0]]), 50)[0].tolist() == [[1.0]]


# =========================================================================== K5 / G6: windows and training-only
def _gapped_panel():
    rets = _engine_data(t=600, n=5, seed=2)
    panel = _panel(rets)
    close = panel.close.copy()
    withheld = panel.withheld.copy()
    close.iloc[40, 2] = np.nan                       # a gap -> return NaN at rows 40 and 41
    withheld.iloc[1, 0] = True                       # the first usable training session
    n_ret = len(close) - 1
    n_train = int(n_ret * 0.6)
    withheld.iloc[n_train, 3] = True                 # the last training return (close position n_train)
    withheld.iloc[n_train + 5, 1] = True             # a test row (must be excluded from wealth, not from estimation)
    return ResearchPanel("SYNTHETIC", close, withheld), n_train


def test_K5_gap_and_mask_rows_are_dropped_never_filled_and_the_window_keys_are_the_complete_ends():
    panel, n_train = _gapped_panel()
    res = CV.run(panel, _p(), 0, CostAssumptions())
    train = _own_train(panel)
    all_train = panel.close.astype(float)
    assert len(train) == n_train - 5 or len(train) < n_train
    s = res.summary
    assert s["n_train_rows"] == len(train)
    assert s["n_train_rows_dropped"] == n_train - len(train) > 0
    assert s["estimation_first_session"] == _iso(train.index[0])
    assert s["estimation_last_session"] == _iso(train.index[-1])
    # the first/last nominal training sessions were masked, so the keys are NOT the nominal ends
    nominal_first = _iso(all_train.index[1])
    nominal_last = _iso(all_train.index[n_train])
    assert s["estimation_first_session"] != nominal_first and s["estimation_last_session"] != nominal_last
    # never filled: the covariance equals the covariance of exactly the complete rows
    assert np.abs(res.artifacts["covariance_raw"].to_numpy() - _own_cov(train)).max() <= 1e-12
    assert s["n_test_rows_excluded_gap_or_mask"] >= 1


def test_G6_training_only_perturbing_test_rows_changes_nothing_that_is_estimated():
    base = synthetic_panel(seed=21, n_assets=6, n_sessions=500, mask_prob=0.01, missing_prob=0.01)
    n_ret = len(base.close) - 1
    n_train = int(n_ret * 0.6)
    pert = base.close.copy()
    rng = np.random.default_rng(99)
    tail = pert.iloc[n_train + 1:]
    pert.iloc[n_train + 1:] = tail.to_numpy() * rng.uniform(0.5, 2.0, size=tail.shape)   # wild, incl. level shifts
    other = ResearchPanel("SYNTHETIC", pert, base.withheld, base.volume)
    a = CV.run(base, _p(), 0, CostAssumptions())
    b = CV.run(other, _p(), 0, CostAssumptions())
    for art in ("covariance_cleaned", "covariance_raw", "correlation_cleaned", "spectrum"):
        pd.testing.assert_frame_equal(a.artifacts[art], b.artifacts[art], check_exact=True)
    pd.testing.assert_frame_equal(a.artifacts["allocation"], b.artifacts["allocation"], check_exact=True)
    for k in ("estimation_first_session", "estimation_last_session", "n_train_rows", "lambda_plus", "top_eigenvalues",
              "n_noise_eigenvalues", "min_eigenvalue"):
        assert a.summary[k] == b.summary[k], k
    # whereas the test-window outputs do move: the perturbation is real
    assert a.summary["oos_total_return"] != b.summary["oos_total_return"]
    # the published window lies inside the nominal training window
    r_index = base.close.index[1:]
    assert pd.Timestamp(a.summary["estimation_last_session"]) <= pd.Timestamp(r_index[n_train - 1])
    train = _own_train(base)
    assert a.summary["estimation_first_session"] == _iso(train.index[0])
    assert a.summary["estimation_last_session"] == _iso(train.index[-1])


# ====================================================================================== K6 / G7: fairness of the three
def _min_var(cov: np.ndarray, cap: float):
    n = cov.shape[0]
    w = cp.Variable(n)
    s = 0.5 * (cov + cov.T)
    prob = cp.Problem(cp.Minimize(cp.quad_form(w, cp.psd_wrap(s))), [cp.sum(w) == 1, w >= 0, w <= cap])
    prob.solve()
    return w.value, float(w.value @ s @ w.value)


def test_G7_three_modes_use_the_same_rows_mu_bounds_and_the_optimiser():
    panel = _panel(_engine_data(t=900, n=7, seed=4))
    train = _own_train(panel)
    t = len(train)
    cap = 0.35
    res = CV.run(panel, _p(objective="min_variance", max_weight=cap), 0, CostAssumptions())
    x = train.to_numpy()
    samp = _own_cov(train)
    sd = np.sqrt(np.diag(samp))
    mp, *_ = _ref_clean(samp / np.outer(sd, sd), t)
    mp = mp * np.outer(sd, sd)
    lw = LedoitWolf().fit(x).covariance_ * PPY
    mu = x.mean(axis=0) * PPY
    alloc = res.artifacts["allocation"]
    diag = res.artifacts["allocation_diagnostics"]
    for mode, cov in (("sample", samp), ("mp_cleaned", mp), ("ledoit_wolf", lw)):
        w_ref, v_ref = _min_var(cov, cap)
        w = alloc[mode].drop("CASH").to_numpy()
        # same objective value under that mode's own covariance, within the interior-point tolerance
        assert float(w @ cov @ w) == pytest.approx(v_ref, rel=1e-4), mode
        assert np.abs(w - w_ref).max() < 1e-3, (mode, np.abs(w - w_ref).max())
        assert w.max() <= cap + 1e-6 and w.min() >= -1e-9 and w.sum() == pytest.approx(1.0, abs=1e-9)
        # one mu for all modes: the reported expected return is w . (mean x 252) of the complete training rows
        assert diag.loc[mode, "risky_expected_return_ann"] == pytest.approx(float(w @ mu), rel=1e-9)
        # the diagnosed condition number is of that mode's covariance
        ev = np.linalg.eigvalsh(cov)
        assert diag.loc[mode, "condition_number"] == pytest.approx(ev.max() / ev.min(), rel=1e-4), mode
    # the three allocations are three different portfolios (a mode label that selects nothing would be a bug)
    assert np.abs(alloc["mp_cleaned"] - alloc["sample"]).max() > 1e-4
    # pooled-mu case: max_sharpe (mu enters) with mp: the reported return equals w . mu for every mode
    res2 = CV.run(panel, _p(objective="max_sharpe", max_weight=0.6, risk_free_rate=0.02), 0, CostAssumptions())
    for mode in CV.MODES:
        w = res2.artifacts["allocation"][mode].drop("CASH").to_numpy()
        assert res2.artifacts["allocation_diagnostics"].loc[mode, "risky_expected_return_ann"] == pytest.approx(
            float(w @ mu), rel=1e-9)


def test_K6_mode_only_chooses_which_estimator_supplies_the_oos_figures():
    panel = _panel(_engine_data(t=700, n=6, seed=8))
    runs = {m: CV.run(panel, _p(mode=m), 0, CostAssumptions()) for m in CV.MODES}
    ref = runs["mp_cleaned"]
    for m, r in runs.items():
        pd.testing.assert_frame_equal(r.artifacts["allocation"], ref.artifacts["allocation"], check_exact=True)
        pd.testing.assert_frame_equal(r.artifacts["covariance_cleaned"], ref.artifacts["covariance_cleaned"],
                                      check_exact=True)
        pd.testing.assert_frame_equal(r.artifacts["oos_comparison"], ref.artifacts["oos_comparison"], check_exact=True)
        assert r.summary["mode"] == m
        assert r.summary["oos_total_return"] == r.summary[f"oos_{m}_total_return"]
        tbl = r.artifacts["oos_comparison"].set_index("portfolio")
        assert r.summary["oos_total_return"] == tbl.loc[m, "total_return"]


def _baseline_wrapper(monkeypatch, perturb):
    orig = CV.FR.baselines

    def wrapped(train):
        b = orig(train)
        w = b["sample_min_variance"].copy()
        w.iloc[0] += perturb
        w.iloc[1] -= perturb
        b["sample_min_variance"] = w
        return b

    monkeypatch.setattr(CV.FR, "baselines", wrapped)


def test_G7_duplicate_baseline_is_dropped_when_it_is_the_same_portfolio_and_kept_otherwise(monkeypatch):
    panel = _panel(_engine_data(t=700, n=6, seed=8))
    res0 = CV.run(panel, _p(), 0, CostAssumptions())
    assert res0.summary["duplicate_baselines_dropped"] == ["sample_min_variance"]      # identical portfolios
    assert "sample_min_variance" not in set(res0.artifacts["oos_comparison"]["portfolio"])
    assert "oos_sample_min_variance_total_return" not in res0.summary
    # a different portfolio: max_sharpe sample mode is not the min-variance baseline
    res1 = CV.run(panel, _p(objective="max_sharpe", max_weight=0.6), 0, CostAssumptions())
    assert res1.summary["duplicate_baselines_dropped"] == []
    assert "sample_min_variance" in set(res1.artifacts["oos_comparison"]["portfolio"])
    # bounds make the sample mode a different portfolio from the (0, 1)-bounded baseline: kept
    res2 = CV.run(panel, _p(max_weight=0.3), 0, CostAssumptions())
    assert res2.summary["duplicate_baselines_dropped"] == []
    # a perturbation far below 1e-12 is the same portfolio; one of 1e-3 is clearly a different portfolio
    _baseline_wrapper(monkeypatch, 1e-14)
    assert CV.run(panel, _p(), 0, CostAssumptions()).summary["duplicate_baselines_dropped"] == ["sample_min_variance"]
    monkeypatch.undo()
    _baseline_wrapper(monkeypatch, 1e-3)
    assert CV.run(panel, _p(), 0, CostAssumptions()).summary["duplicate_baselines_dropped"] == []


def _dropped_with_perturbation(monkeypatch, d):
    panel = _panel(_engine_data(t=700, n=6, seed=8))
    _baseline_wrapper(monkeypatch, d)
    out = CV.run(panel, _p(), 0, CostAssumptions()).summary["duplicate_baselines_dropped"]
    monkeypatch.undo()
    return out


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-009 F-3: the duplicate-baseline drop uses np.allclose(atol=1e-12) with the DEFAULT "
                          "rtol=1e-5, so a portfolio differing by 1e-7 per weight is dropped as 'the same'")
def test_F3_a_baseline_one_part_in_ten_million_different_is_not_dropped(monkeypatch):
    assert _dropped_with_perturbation(monkeypatch, 1e-7) == []


def test_F3_pin_current_tolerance_is_relative_1e5_not_absolute_1e12(monkeypatch):
    """Pin of current behaviour. The effective tolerance per weight is 1e-12 + 1e-5 |w_baseline|: a 1e-7 change on
    weights of order 0.1-0.2 (tolerance about 1e-6) is dropped, while 1e-3 is kept. Economic size: nil (1e-7 of
    portfolio weight), so Low: a contract/labelling gap."""
    assert _dropped_with_perturbation(monkeypatch, 1e-7) == ["sample_min_variance"]
    assert _dropped_with_perturbation(monkeypatch, 5e-6) == []
    assert _dropped_with_perturbation(monkeypatch, 1e-3) == []


# ============================================================ rank-deficiency flag and note (F-1, F-2) -- labelling
def _rank_panels():
    rng = np.random.default_rng(1)
    r = 0.01 * rng.normal(size=(500, 5))
    return {"duplicate": _panel(np.column_stack([r, r[:, 0]])),
            "affine": _panel(np.column_stack([r, 2 * r[:, 0] + 0.001]))}


def test_F1_pin_flag_uses_uncentered_rank_so_an_affine_duplicate_reads_full_rank():
    """Pin. asset6 = 2 * asset0 + 0.001 gives a singular sample covariance (smallest eigenvalue ~ 3e-17, N-1 positive
    ones) but the UNCENTERED return matrix is full column rank, so ``train_rows_rank_deficient`` is False and the note
    says 'full column rank'. A plain duplicate reads True. Magnitude: smallest covariance eigenvalue 3e-17 against a
    next-smallest 2.1e-2, i.e. an exactly singular covariance reported as full rank."""
    panels = _rank_panels()
    flags, mins = {}, {}
    for name, panel in panels.items():
        res = CV.run(panel, _p(), 0, CostAssumptions())
        flags[name] = res.summary["train_rows_rank_deficient"]
        mins[name] = np.linalg.eigvalsh(res.artifacts["covariance_raw"].to_numpy())[:2]
        train = _own_train(panel)
        assert np.linalg.matrix_rank(train.to_numpy() - train.to_numpy().mean(axis=0)) == 5      # my own: centered
    assert flags == {"duplicate": True, "affine": False}
    assert abs(mins["affine"][0]) < 1e-15 and mins["affine"][1] > 1e-2


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-009 F-1: train_rows_rank_deficient is computed on the uncentered return matrix, but the "
                          "covariance (what PyPortfolioOpt's PSD check and the cleaner see) is centered; an affine "
                          "duplicate (b = 2a + 0.001) is flagged full rank")
def test_F1_flag_matches_the_rank_of_the_centered_training_matrix():
    for name, panel in _rank_panels().items():
        res = CV.run(panel, _p(), 0, CostAssumptions())
        x = _own_train(panel).to_numpy()
        centered_deficient = np.linalg.matrix_rank(x - x.mean(axis=0)) < x.shape[1]
        assert res.summary["train_rows_rank_deficient"] == centered_deficient, name


def test_F2_pin_note_claims_an_amendment_that_did_not_happen():
    """Pin. For the exact duplicate the note says covariance_raw is PPO's matrix 'AFTER that amendment, not an
    untouched covariance of the data', yet covariance_raw equals numpy's plain sample covariance x 252 bit for bit
    (max abs difference 0.0): no amendment occurred."""
    panel = _rank_panels()["duplicate"]
    res = CV.run(panel, _p(), 0, CostAssumptions())
    assert "AFTER that amendment" in res.summary["covariance_raw_note"]
    own = _own_cov(_own_train(panel))
    assert np.abs(res.artifacts["covariance_raw"].to_numpy() - own).max() <= 1e-15


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="T-009 F-2: covariance_raw_note says PPO amended the matrix when covariance_raw is "
                          "identical to the plain sample covariance")
def test_F2_note_does_not_claim_an_amendment_when_covariance_raw_is_untouched():
    panel = _rank_panels()["duplicate"]
    res = CV.run(panel, _p(), 0, CostAssumptions())
    own = _own_cov(_own_train(panel))
    untouched = np.abs(res.artifacts["covariance_raw"].to_numpy() - own).max() <= 1e-15
    assert untouched
    assert "AFTER that amendment" not in res.summary["covariance_raw_note"]


# ======================================================================================== G8: stated measurements
def test_G8_iid_null_win_rate_is_one_at_every_ratio_I_tried():
    """K7 first number. The docstring gives no ratios or seeds. Reproduced in kind: Frobenius error against the
    identity truth, cleaned < raw, 200 i.i.d. Gaussian nulls (seeds 0-199) at seven (T, N): win-rate 1.00 in each,
    mean error ratio cleaned/raw 0.014-0.031."""
    for t, n in ((1000, 10), (600, 20), (200, 50), (120, 50), (60, 50), (40, 50), (25, 50)):
        wins = 0
        for seed in range(200):
            c = np.corrcoef(np.random.default_rng(seed).normal(size=(t, n)), rowvar=False)
            out, _ = CV.clean_correlation(c, t)
            ref, *_ = _ref_clean(c, t)
            assert np.abs(out - ref).max() <= 1e-12
            wins += np.linalg.norm(ref - np.eye(n)) < np.linalg.norm(c - np.eye(n))
        assert wins == 200, (t, n, wins)


def test_G8_planted_one_factor_cleaning_moves_away_from_truth_but_the_exact_numbers_are_not_reproducible():
    """K7 second number: 'N=20, T=600 Frobenius error 0.6485 -> 1.3301'. No seed or loading vector is documented.
    With the in-repo generator (b = linspace(0.4, 0.9, 20), truth = outer(b, b) with unit diagonal) over seeds 0-39:
    raw error 0.532-0.944 (mean 0.637), cleaned error 1.235-1.484 (mean 1.362); the nearest single draw (seed 22) is
    0.6445 -> 1.3225, NOT 0.6485 -> 1.3301. Reproduced: direction and magnitude, in distribution. Not reproducible:
    the four printed decimals (no documented procedure)."""
    raw, cl = [], []
    b = np.linspace(0.4, 0.9, 20)
    truth = np.outer(b, b)
    np.fill_diagonal(truth, 1.0)
    for seed in range(40):
        y, _ = _planted(600, 20, seed)
        c = np.corrcoef(y, rowvar=False)
        out, _ = CV.clean_correlation(c, 600)
        ref, *_ = _ref_clean(c, 600)
        assert np.abs(out - ref).max() <= 1e-12
        raw.append(np.linalg.norm(c - truth))
        cl.append(np.linalg.norm(ref - truth))
    raw, cl = np.array(raw), np.array(cl)
    assert (cl > raw).all()                                       # cleaning is worse on every one of the 40 draws
    assert raw.min() <= 0.6485 <= raw.max() and cl.min() <= 1.3301 <= cl.max()
    assert raw.mean() == pytest.approx(0.6372, abs=2e-3) and cl.mean() == pytest.approx(1.3617, abs=2e-3)
    assert (raw[22], cl[22]) != pytest.approx((0.6485, 1.3301), abs=1e-4)      # exact figures do not appear


def test_G8_top_eigenvalue_drop_after_the_rescale_reproduces_in_range_only():
    """K7 fourth number: 'top eigenvalue 9.420 -> 9.032 (-4.1 per cent) on a planted one-factor'. No N, T or seed is
    documented. Over the in-repo generator (N=20, T=1000, seeds 0-9) the top eigenvalue is 8.97-9.63 and the rescale
    lowers it by 3.7-4.6 per cent: the stated -4.1 per cent is typical; the two printed decimals are not reproducible
    as stated (no seed in 60 x 5 x 8 (seed, N, T) combinations matches 9.420 and 9.032 to 3 decimals)."""
    drops = []
    for seed in range(10):
        y, _ = _planted(1000, 20, seed)
        c = np.corrcoef(y, rowvar=False)
        _, rep = CV.clean_correlation(c, 1000)
        top_before, top_after = rep["eigenvalues"][0], rep["post_rescale_eigenvalues"][0]
        ref, *_ = _ref_clean(c, 1000)
        assert top_after == pytest.approx(np.linalg.eigvalsh(ref)[-1], abs=1e-10)
        drops.append(1 - top_after / top_before)
    assert 0.036 < min(drops) and max(drops) < 0.047 and min(drops) < 0.041 < max(drops)
    assert all(d > 0 for d in drops)


def test_G8_the_197_of_300_non_psd_figure_is_not_reproducible_and_the_mechanism_is_stated():
    """K7 third number: '197 of 300 hand-built non-PSD matrices stay non-PSD without the guard'. The in-repo builder
    ``_non_psd_correlation`` (test_quant_covariance.py, 'built the way the review built it') is reproduced below and the
    unguarded algorithm is applied to its first 300 seeds at N = 10 and 12, T in {20, 60, 240}: 0 of 300 come back
    invalid in every case. Mechanism: every negative eigenvalue is <= lambda_plus, so it joins the band and the output
    is PSD whenever the band average is positive, i.e. whenever the positive 'signal' eigenvalues sum to less than N.
    Invalid output needs a much more indefinite input: random symmetric unit-diagonal matrices with entries in
    U(-1.5, 1.5), N=10, T=60 give 149 of 300 (reproduced below). The refusal is therefore a sound design choice, but
    the printed 197/300 and the (-0.0855, 1.0830) worst case are NOT reproducible from any procedure in the repo."""
    def unguarded(c, t):
        n = c.shape[0]
        lam, vec = np.linalg.eigh(c)
        nz = lam <= (1 + math.sqrt(n / t)) ** 2
        l2 = lam.copy()
        l2[nz] = lam[nz].mean()
        rb = (vec * l2) @ vec.T
        d = np.diag(rb)
        if np.any(d <= 0):
            return True
        o = rb / np.sqrt(np.outer(d, d))
        return bool(np.linalg.eigvalsh(0.5 * (o + o.T)).min() < -1e-8 or np.abs(o).max() > 1 + 1e-8)

    def builder(p_, seed):
        r = np.random.default_rng(seed)
        load = r.uniform(0.4, 0.9, size=(p_, 2))
        c = load @ load.T + np.eye(p_) * 0.1
        sd = np.sqrt(np.diag(c))
        c = c / np.outer(sd, sd)
        v = r.normal(0, 1.2, size=p_)
        u = r.normal(size=p_)
        u /= np.linalg.norm(u)
        c = c - np.abs(v).mean() * np.outer(u, u)
        np.fill_diagonal(c, 1.0)
        return 0.5 * (c + c.T)

    for p_ in (10, 12):
        for t in (20, 60, 240):
            cs = [builder(p_, s) for s in range(300)]
            cs = [c for c in cs if np.linalg.eigvalsh(c).min() < -1e-6]
            assert len(cs) == 300
            assert sum(unguarded(c, t) for c in cs) == 0
            for c in cs[:10]:
                with pytest.raises(MethodRefused):
                    CV.clean_correlation(c, t)
    r = np.random.default_rng(1)
    bad = tot = 0
    for _ in range(300):
        a = r.uniform(-1.5, 1.5, size=(10, 10))
        a = 0.5 * (a + a.T)
        np.fill_diagonal(a, 1.0)
        if np.linalg.eigvalsh(a).min() >= -1e-8:
            continue
        tot += 1
        bad += unguarded(a, 60)
        with pytest.raises(MethodRefused):
            CV.clean_correlation(a, 60)
    assert tot == 300 and bad == 149


# =========================================================================================== G9: the two flags
def test_G9_trace_preserved_is_an_identity_and_diagonal_preserved_is_the_meaningful_flag(monkeypatch):
    y, _ = _planted(400, 9, 7)
    cov = np.cov(y, rowvar=False) * 1e-4
    out, rep = CV.mp_clean_cov(cov, 400)
    n = cov.shape[0]
    # both traces are N (unit diagonal before and after) -> the flag cannot fail on a valid run
    assert rep["trace_before"] == pytest.approx(n, abs=1e-12) and rep["trace_after"] == pytest.approx(n, abs=1e-12)
    assert rep["trace_preserved"] is True and "identity" in rep["trace_preserved_note"]
    assert rep["diagonal_preserved"] is True
    assert np.allclose(np.diag(out), np.diag(cov), rtol=1e-12, atol=0)
    # K2: the pre-rescale trace of the replaced spectrum equals the original trace
    assert rep["cleaned_eigenvalues"].sum() == pytest.approx(rep["eigenvalues"].sum(), abs=1e-12)
    # sensitivity: corrupt the cleaned correlation after the fact; trace flag (read from the report) stays True,
    # the diagonal flag (read from the returned matrix) turns False
    orig = CV.clean_correlation

    def corrupt(c, t):
        o, r = orig(c, t)
        return o * 1.01, r

    monkeypatch.setattr(CV, "clean_correlation", corrupt)
    _, rep2 = CV.mp_clean_cov(cov, 400)
    assert rep2["trace_preserved"] is True            # still True: the flag does not look at the returned matrix
    assert rep2["diagonal_preserved"] is False        # but this one does


# ============================================================================================= misc end-to-end
def test_engine_invariants_on_a_gapped_panel_agree_with_my_own_counts():
    panel, _ = _gapped_panel()
    res = CV.run(panel, _p(), 0, CostAssumptions())
    train = _own_train(panel)
    t, n = train.shape
    s = res.summary
    cov = _own_cov(train)
    sd = np.sqrt(np.diag(cov))
    ref, lam, noise = _ref_clean(cov / np.outer(sd, sd), t)
    assert s["n_noise_eigenvalues"] == int(noise.sum()) and s["n_signal_eigenvalues"] == n - int(noise.sum())
    assert s["top_eigenvalues"] == pytest.approx(list(lam[:5]), abs=1e-12)
    assert np.abs(res.artifacts["correlation_cleaned"].to_numpy() - ref).max() <= 1e-12
    assert s["is_psd"] is True and s["min_eigenvalue"] >= -1e-10


# ================================================================================================ paper layer (P012)
def _p012_edges(t: int, n: int, sigma2: float):
    """P012 eq. (3), written as printed: lambda_max/min = sigma^2 (1 + 1/Q +- 2 sqrt(1/Q)), Q = T/N (PDF p. 2,
    printed 1468; the paper states it for Q >= 1)."""
    q = t / n
    return sigma2 * (1 + 1 / q + 2 * math.sqrt(1 / q)), sigma2 * (1 + 1 / q - 2 * math.sqrt(1 / q))


def test_P012_edges_with_explicit_sigma_squared_pin_S3_nominal_edge_only():
    """sigma^2 = 1 (P012's nominal value for unit-variance data) reproduces the engine's edges for Q >= 1; the paper's
    market-mode / fitted values sigma^2 = 0.85 and 0.74 do not: the engine does not implement that refinement. Pin of
    a simplification (no xfail, Low disclosure): the module docstring claims no fitted sigma^2 (asserted below); it
    does not name sigma^2 = 1 either, and it may do so without breaking this test."""
    for t, n in ((1309, 406), (1000, 10), (600, 20), (200, 50), (50, 50), (400, 7)):
        hi, lo = _p012_edges(t, n, 1.0)
        e_hi, e_lo = CV.mp_edges(t, n)
        assert e_hi == pytest.approx(hi, rel=1e-13) and e_lo == pytest.approx(lo, rel=1e-13, abs=1e-14)
        for s2 in (0.85, 0.74):
            p_hi, p_lo = _p012_edges(t, n, s2)
            assert p_hi == pytest.approx(s2 * e_hi, rel=1e-13)      # the paper edge scales with sigma^2 ...
            assert abs(e_hi - p_hi) > 0.1 * e_hi * (1 - s2)         # ... the engine's does not
    # the paper's own example: N=406, T=1309, Q = 3.22, sigma^2 = 0.74 -> upper edge 0.74 * 2.0 vs engine 2.7
    assert 1309 / 406 == pytest.approx(3.22, abs=0.005)
    assert _p012_edges(1309, 406, 0.74)[0] == pytest.approx(0.74 * CV.mp_edges(1309, 406)[0], rel=1e-13)
    # the docstring does not claim to fit sigma^2
    doc = (CV.__doc__ or "").lower()
    assert "adjustable" not in doc and "1 - lambda_max" not in doc and "fitted sigma" not in doc
    # consequence on a planted one-factor panel (own counts from the paper formula): the market-mode fit sigma^2 = 1 - lambda_max/N reads many more
    # eigenvalues as signal than the engine (1, the planted count)
    y, _ = _planted(600, 20, 0)
    corr = np.corrcoef(y, rowvar=False)
    lam = np.linalg.eigvalsh(corr)[::-1]
    assert int((lam > _p012_edges(600, 20, 1.0)[0]).sum()) == 1 == CV.clean_correlation(corr, 600)[1]["n_signal"]
    assert int((lam > _p012_edges(600, 20, 1 - lam[0] / 20)[0]).sum()) > 1      # market-mode fit (0.74 itself gives 1 here)
    # P012's market-mode fit sigma^2 = 1 - lambda_max/N: for this panel about 0.53 (the paper's S&P value is 0.85)
    assert 0.4 < 1 - lam[0] / 20 < 0.7


def test_P012_trace_preserving_constant_replacement_equals_the_engine_exactly():
    """S5. P012's concluding proposal: one constant eigenvalue for the noise band chosen so the eigenvalue sum equals
    the trace of the original correlation matrix. Expected values from that rule (c = (trace - sum of signal) /
    n_noise), not from engine output."""
    rng = np.random.default_rng(31)
    for n, t, k in ((12, 300, 2), (20, 500, 3), (9, 90, 1)):
        x = rng.normal(size=(t, n)) + rng.normal(size=(t, k)) @ rng.uniform(0.4, 1.2, size=(k, n))
        corr = np.corrcoef(x, rowvar=False)
        lam = np.linalg.eigvalsh(corr)[::-1]
        lp = _p012_edges(t, n, 1.0)[0]
        sig = lam > lp
        assert 0 < sig.sum() < n
        c = (np.trace(corr) - lam[sig].sum()) / (~sig).sum()
        expect = np.where(sig, lam, c)
        _, rep = CV.clean_correlation(corr, t)
        assert rep["cleaned_eigenvalues"] == pytest.approx(expect, abs=1e-13)
        assert rep["cleaned_eigenvalues"].sum() == pytest.approx(np.trace(corr), abs=1e-12)
        assert rep["trace_before"] == pytest.approx(n, abs=1e-12)


def test_S4_band_is_one_sided_variant_of_P012s_two_sided_band():
    """P012's band is two-sided, lambda in [lambda_min, lambda_max] (eq. 3). The engine replaces EVERY eigenvalue
    <= lambda_plus, including one below lambda_minus. N=4, T=16: lambda_- = 0.25, lambda_+ = 2.25; spectrum
    {2.6, 0.9, 0.35, 0.15} (exact unit diagonal via the Hadamard basis); 0.15 < lambda_-. Pin (Low, disclosure): the
    engine's cleaned spectrum is the one-sided average (0.9 + 0.35 + 0.15)/3, not the two-sided (0.9 + 0.35)/2 with
    0.15 left alone."""
    lam = np.array([2.6, 0.9, 0.35, 0.15])
    _, c = _hadamard_corr(lam)
    _, rep = CV.clean_correlation(c, 16)
    assert CV.mp_edges(16, 4) == pytest.approx((2.25, 0.25))
    one_sided = np.array([2.6] + [(0.9 + 0.35 + 0.15) / 3] * 3)
    two_sided = np.array([2.6, 0.625, 0.625, 0.15])
    assert rep["cleaned_eigenvalues"] == pytest.approx(one_sided, abs=1e-13)
    assert np.abs(rep["cleaned_eigenvalues"] - two_sided).max() > 0.1
    assert rep["n_noise"] == 3


def test_F4_pin_docstring_overstates_what_P012_says():
    """Statement-level check (METHOD_SPEC). Pin, no xfail: the wording repair goes to the repair proposal.
    Module docstring: Laloux et al. 1999 'observed that the eigenvalues ... inside that band carry no information and
    proposed removing them', and step 3 is 'the constant residual eigenvalue / clipping method of Laloux et al.'.
    P012 (PDF p. 2, 3; printed 1468-1469), read on the page renders: the eigenvalues beyond the edge 'might contain
    some information', the inside is treated as consistent with noise (94 per cent at a FITTED sigma^2 = 0.74), the
    concluding paragraph merely says 'a better procedure would be' a constant eigenvalue for the noise band with the
    trace preserved - a proposal, not removal, and no unit-diagonal rescale (that is Laloux et al. 2000 / Lopez de
    Prado 2020, outside the library)."""
    doc = " ".join((CV.__doc__ or "").split())
    assert "carry no information and proposed removing them" in doc
    assert 'clipping method of Laloux et al.' in doc
