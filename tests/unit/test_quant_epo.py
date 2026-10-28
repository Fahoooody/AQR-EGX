"""Enhanced Portfolio Optimization (``quant.epo``): the paper's equations checked against direct linear algebra and
against hand arithmetic on a two-asset case, the two limits (no shrinkage, diagonal covariance), the exact anchor
limit, the labelled long-only / concentration extension, units and feasibility, a singular covariance, composition
through the ``covariance_cleaned`` port, and the monotonicity of the path from the full covariance to the diagonal one."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from egxlab.quant import epo as EP
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantHome
from egxlab.quant.panel import synthetic_panel
from egxlab.quant.workbench import _upstream_digest, ENGINES, load_engines, run_experiment, validate_params

MU = np.array([0.10, 0.20, 0.15])
COV = np.array([[0.040, 0.006, 0.004],
                [0.006, 0.090, 0.006],
                [0.004, 0.006, 0.0225]])


def _p(**kw):
    return validate_params(EP.SPEC, kw)


# ---------------------------------------------------------------------------- 1. no shrinkage: the paper's base
def test_zero_shrinkage_reproduces_the_unshrunk_mean_variance_weights():
    w, d = EP.epo_weights(MU, COV, phi=0.0, omega=0.0)
    raw = np.linalg.solve(COV, MU)                       # computed directly, not through the engine
    raw = raw / raw.sum()
    assert d["status"] == "OPTIMAL" and d["constrained_extension"] is False
    assert np.abs(w - raw).max() <= 1e-9
    assert w.sum() == pytest.approx(1.0, abs=1e-12)


# ------------------------------------------------------------------------- 2. full covariance shrinkage: mu / diag
def test_full_covariance_shrinkage_gives_the_inverse_variance_scaled_signal():
    w, d = EP.epo_weights(MU, COV, phi=0.0, omega=1.0)
    target = MU / np.diag(COV)
    target = target / target.sum()
    assert d["status"] == "OPTIMAL"
    assert np.abs(w - target).max() <= 1e-12
    # and the shrunk covariance really is the diagonal one: off-diagonals are gone
    _, cov_s = EP.shrink(MU, COV, 0.0, 1.0)
    assert np.abs(cov_s - np.diag(np.diag(COV))).max() == 0.0


# ------------------------------------------------------------------ 3. full signal shrinkage: the anchor limit
def test_full_signal_shrinkage_breaks_the_simple_form_and_returns_the_anchor_exactly():
    w, d = EP.epo_weights(MU, COV, phi=1.0, omega=0.5)
    assert w is None and d["status"] == "DEGENERATE"
    assert "phi = 1" in d["reason"] and "anchored" in d["reason"]      # actionable, not a bare failure
    anchor = EP.anchor_portfolio(np.sqrt(np.diag(COV)), "equal_weight")
    wa, da = EP.epo_weights(MU, COV, phi=1.0, omega=0.5, anchored=True)
    assert da["status"] == "OPTIMAL"
    assert np.abs(wa - anchor).max() <= 1e-12                          # exact to 1e-12, as required
    assert da["gamma"] is None                                         # gamma is infinite: no tilt is admissible
    # the same anchor limit holds for every phi < 1 when the anchor is fully invested: the budget leaves no room
    for phi in (0.0, 0.25, 0.5, 0.9):
        w2, d2 = EP.epo_weights(MU, COV, phi=phi, omega=0.3, anchored=True)
        assert np.abs(w2 - anchor).max() <= 1e-12 and d2["gamma"] is None
    # an under-invested anchor does leave room, and the tilt is then real
    w3, d3 = EP.epo_weights(MU, COV, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.2)
    assert d3["gamma"] is not None and np.abs(w3 - anchor).max() > 1e-3
    assert w3.sum() == pytest.approx(1.0, abs=1e-12)
    # phi = 1 with an under-invested anchor: no signal means no tilt, so the anchor cannot reach sum 1. Reported as
    # the degeneracy it is, with that cause, not as an infeasible constraint set
    w4, d4 = EP.epo_weights(MU, COV, phi=1.0, omega=0.3, anchored=True, anchor_cash=0.2)
    assert w4 is None and d4["status"] == "DEGENERATE"
    assert "phi = 1" in d4["reason"] and "anchor_cash=0.2" in d4["reason"] and "cannot sum to 1" in d4["reason"]
    # and holding the anchor is the offered way out, so it must actually work
    w5, d5 = EP.epo_weights(MU, COV, phi=1.0, omega=0.3, anchored=True, anchor_cash=0.0)
    assert d5["status"] == "OPTIMAL" and np.abs(w5 - anchor).max() <= 1e-12


# ------------------------------------------------------------------------- 4. the hand-derived two-asset case
def test_hand_derived_two_asset_weights():
    """Sigma = [[0.04, 0.01], [0.01, 0.09]], mu = [0.30, 0.10].

    det = 0.04*0.09 - 0.01*0.01 = 0.0035, so Sigma^-1 = [[0.09, -0.01], [-0.01, 0.04]] / 0.0035 and

        Sigma^-1 mu = [ (0.09*0.30 - 0.01*0.10)/0.0035 , (-0.01*0.30 + 0.04*0.10)/0.0035 ]
                    = [ 0.026/0.0035 , 0.001/0.0035 ]

    whose sum is 0.027/0.0035, so w = [0.026/0.027, 0.001/0.027] = [26/27, 1/27].

    With omega = 0.5 the off-diagonals halve: Sigma_s = [[0.04, 0.005], [0.005, 0.09]],
    det = 0.0036 - 0.000025 = 0.003575 and Sigma_s^-1 mu = [0.0265, 0.0025]/0.003575, so
    w = [0.0265/0.029, 0.0025/0.029] = [53/58, 5/58]."""
    mu2 = np.array([0.30, 0.10])
    cov2 = np.array([[0.04, 0.01], [0.01, 0.09]])
    w, _ = EP.epo_weights(mu2, cov2, phi=0.0, omega=0.0)
    assert np.abs(w - np.array([26.0 / 27.0, 1.0 / 27.0])).max() <= 1e-12
    w5, _ = EP.epo_weights(mu2, cov2, phi=0.0, omega=0.5)
    assert np.abs(w5 - np.array([53.0 / 58.0, 5.0 / 58.0])).max() <= 1e-12
    # the anchored form on the same numbers: anchor 0.4/0.4 leaves a budget of 0.2, so the tilt is
    # 0.2 * [26/27, 1/27] and w = [0.4 + 5.2/27, 0.4 + 0.2/27]
    wa, da = EP.epo_weights(mu2, cov2, phi=0.0, omega=0.0, anchored=True, anchor_cash=0.2)
    assert np.abs(wa - np.array([0.4 + 5.2 / 27.0, 0.4 + 0.2 / 27.0])).max() <= 1e-12
    assert da["gamma"] == pytest.approx((0.027 / 0.0035) / 0.2, rel=1e-12)


# ------------------------------------------------------------------------------- phi cancels: a stated property
def test_the_weights_are_invariant_to_phi_because_the_budget_normalisation_cancels_it():
    """mu_s = (1 - phi) mu is a positive multiple of mu and both normalisations divide by the same factor, so for
    every phi < 1 the weights are unchanged. Asserted rather than hidden: the signal_l1 column of the shrinkage path
    is what actually shrinks."""
    base, _ = EP.epo_weights(MU, COV, phi=0.0, omega=0.4)
    for phi in (0.1, 0.5, 0.9, 0.999):
        w, _ = EP.epo_weights(MU, COV, phi=phi, omega=0.4)
        assert np.abs(w - base).max() <= 1e-12
        wa, _ = EP.epo_weights(MU, COV, phi=phi, omega=0.4, anchored=True, anchor_cash=0.3)
        wb, _ = EP.epo_weights(MU, COV, phi=0.0, omega=0.4, anchored=True, anchor_cash=0.3)
        assert np.abs(wa - wb).max() <= 1e-12
    _, d1 = EP.epo_weights(MU, COV, phi=0.1, omega=0.4)
    _, d9 = EP.epo_weights(MU, COV, phi=0.9, omega=0.4)
    assert d9["tilt_l1"] == pytest.approx(d1["tilt_l1"] * (1 - 0.9) / (1 - 0.1), rel=1e-12)   # the signal shrinks


# ------------------------------------------------------------------------ 5. units, feasibility and the extension
def test_units_and_the_labelled_long_only_extension():
    # a signal that pushes one weight negative: mu negative for one asset
    mu = np.array([0.25, -0.30, 0.15])
    w, d = EP.epo_weights(mu, COV, phi=0.0, omega=0.0, long_only=True)
    assert d["status"] == "OPTIMAL" and d["constrained_extension"] is True
    assert "clipped to zero" in d["reason"] and "not the paper's optimum" in d["reason"]
    assert w.min() >= 0.0 and w.sum() == pytest.approx(1.0, abs=1e-10)
    free, dfree = EP.epo_weights(mu, COV, phi=0.0, omega=0.0, long_only=False)
    assert free.min() < 0.0 and dfree["constrained_extension"] is False
    # the cap is respected exactly, and it is labelled as an extension
    wc, dc = EP.epo_weights(MU, COV, phi=0.0, omega=0.0, long_only=True, max_weight=0.4)
    assert wc.max() <= 0.4 + 1e-12 and wc.sum() == pytest.approx(1.0, abs=1e-12)
    assert dc["constrained_extension"] is True and "capped" in dc["reason"]


def test_an_infeasible_constraint_set_is_reported_and_never_relaxed():
    w, d = EP.epo_weights(MU, COV, phi=0.0, omega=0.0, max_weight=0.2)      # 0.2 x 3 = 0.6 < 1
    assert w is None and d["status"] == "INFEASIBLE"
    assert "cannot sum to 1" in d["reason"]
    # a cap on a portfolio that shorts is not a well-defined projection: refused, not approximated
    mu = np.array([0.25, -0.30, 0.15])
    w2, d2 = EP.epo_weights(mu, COV, phi=0.0, omega=0.0, long_only=False, max_weight=0.5)
    assert w2 is None and d2["status"] == "INFEASIBLE" and "short positions" in d2["reason"]
    # and the same refusal survives the engine: it is recorded, with no weights and no oos_* claim
    # T-005: seed 3's training window has 1'Sigma_s^-1 mu_s < 0 and is now refused earlier (DEGENERATE) by the sign rule;
    # seed 5 has a positive budget, so the infeasible cap is what is refused here
    panel = synthetic_panel(seed=5, n_assets=3, n_sessions=400)
    res = EP.run(panel, _p(max_weight=0.2, long_only=True), 0, CostAssumptions())
    assert res.summary["tilt_sum"] > 0
    assert res.summary["status"] == "INFEASIBLE" and "oos_total_return" not in res.summary
    assert "epo" not in res.artifacts["weights"].columns


def test_the_cap_projection_converges_on_every_feasible_set():
    """The projection onto {sum w = 1, 0 <= w <= max_weight} must succeed whenever ``max_weight * n >= 1``. The earlier
    redistribution spread the excess pro rata over the names it had just capped, which oscillates between two names:
    measured, it refused 28/200, 106/200 and 114/200 FEASIBLE random cases at (n=6, cap=0.4), (n=6, cap=0.3) and
    (n=10, cap=0.2), and returned a vector summing to n*cap instead of 1 (5/200 at n=4, cap=0.5) when every name with
    room had zero weight."""
    # the oscillating vector: 0.5707 is capped to 0.4, the excess pushes 0.3941 over its own cap, and so on. Correct
    # water-filling leaves two names at the cap and gives the remainder to the last name with room.
    w = np.array([0.0, 0.570713, 0.394134, 0.035153, 0.0, 0.0])
    got = EP._cap_and_redistribute(w, 0.4)
    assert np.abs(got - np.array([0.0, 0.4, 0.4, 0.2, 0.0, 0.0])).max() <= 1e-9
    assert got.sum() == pytest.approx(1.0, abs=1e-12)
    # every name with room has zero weight: the excess is split equally, not dropped
    got2 = EP._cap_and_redistribute(np.array([1.0, 0.0, 0.0, 0.0]), 0.5)
    assert np.abs(got2 - np.array([0.5, 1 / 6, 1 / 6, 1 / 6])).max() <= 1e-12
    # and the property itself, on 200 random feasible cases at three caps
    # T-005: a draw whose normalisation is refused (non-positive sum, or gross exposure above the AQR limit) never reaches
    # the projection; it is asserted to be refused for that reason and replaced, so each cap still sees 200 projections
    rng = np.random.default_rng(11)
    for n, cap in ((6, 0.4), (6, 0.3), (10, 0.2)):
        kept = refused = 0
        while kept < 200:
            A = rng.normal(size=(n, n))
            cov = A @ A.T / n + 1e-4 * np.eye(n)
            mu = rng.normal(0.15, 0.20, n)
            wts, d = EP.epo_weights(mu, cov, phi=0.0, omega=0.3, long_only=True, max_weight=cap)
            if wts is None and d["refusal_rule"] is not None:
                assert d["status"] == "DEGENERATE", d["reason"]
                refused += 1
                assert refused <= 200, f"n={n} cap={cap}: more than 200 refused draws"      # no endless loop
                continue
            kept += 1
            assert wts is not None, d["reason"]
            assert wts.sum() == pytest.approx(1.0, abs=1e-10)
            assert wts.min() >= 0.0 and wts.max() <= cap + 1e-12
        # refusals must stay a minority, so a regression that refuses everything cannot pass
        assert refused < kept, f"n={n} cap={cap}: {refused} refused draws against {kept} projected"


# ---------------------------------------------------------------------------------------------- 6. singular
def test_a_singular_covariance_is_refused_or_made_invertible_by_the_shrinkage():
    singular = np.array([[0.04, 0.04, 0.00],
                         [0.04, 0.04, 0.00],
                         [0.00, 0.00, 0.01]])          # rank 2: assets 0 and 1 are the same asset
    assert np.linalg.matrix_rank(singular) == 2
    w, d = EP.epo_weights(MU, singular, phi=0.0, omega=0.0)
    assert w is None and d["status"] == "UNDEFINED"
    assert "singular" in d["reason"] and "omega" in d["reason"]            # actionable
    # T-005: at omega = 0.01 the shrunk covariance is invertible but the weights are leveraged (gross exposure 14.1 by
    # hand-checkable numpy below), so the AQR limit of 10 refuses them; they used to be reported OPTIMAL
    tilt = np.linalg.solve(0.99 * singular + 0.01 * np.diag(np.diag(singular)), MU)
    assert np.abs(tilt / tilt.sum()).sum() > 10.0
    w1, d1 = EP.epo_weights(MU, singular, phi=0.0, omega=0.01, long_only=True)
    assert w1 is None and d1["status"] == "DEGENERATE" and d1["refusal_rule"] == "gross_exposure_limit"
    for omega in (0.2, 1.0):
        w2, d2 = EP.epo_weights(MU, singular, phi=0.0, omega=omega, long_only=True)
        assert d2["status"] == "OPTIMAL" and w2 is not None
        assert np.isfinite(w2).all()                                       # never a NaN weight
        assert w2.sum() == pytest.approx(1.0, abs=1e-10)


def test_a_numerically_singular_covariance_is_refused_not_amplified_into_a_number():
    """Rank deficiency that ``np.linalg.solve`` happily "inverts": with assets C = A + B the sample covariance has
    condition ~1e16, and before the conditioning guard the engine returned an OPTIMAL weight of 22.3 that is pure
    rounding noise. The guard is the only thing standing between a rank-deficient panel and a plausible number."""
    rng = np.random.default_rng(11)
    base = rng.normal(0.0, 0.01, (300, 4))
    base[:, 2] = base[:, 0] + base[:, 1]
    cov = np.cov(base, rowvar=False, ddof=1) * 252.0
    mu_noise = base.mean(axis=0) * 252.0
    # T-005: the pure-noise sample means have 1'Sigma_s^-1 mu_s < 0 for every omega here, which the sign rule refuses;
    # a daily drift of 0.001 on every asset (same covariance, so the same rank deficiency) gives a positive budget
    mu = (base.mean(axis=0) + 0.001) * 252.0
    w0, d0 = EP.epo_weights(mu_noise, cov, phi=0.0, omega=0.01)
    assert w0 is None and d0["status"] == "DEGENERATE" and d0["refusal_rule"] == "non_positive_normalisation"
    assert np.linalg.cond(cov) > 1e15                    # solve does not raise on this
    w, d = EP.epo_weights(mu, cov, phi=0.0, omega=0.0)
    assert w is None and d["status"] == "UNDEFINED"
    assert "condition number" in d["reason"] and "omega" in d["reason"] and "solve does not raise" in d["reason"]
    assert d["cov_condition_number"] > 1e12
    # the repair the reason offers must actually work, on the same numbers
    w2, d2 = EP.epo_weights(mu, cov, phi=0.0, omega=0.01)
    assert d2["status"] == "OPTIMAL" and w2 is not None
    assert np.abs(w2).max() < 10.0 and w2.sum() == pytest.approx(1.0, abs=1e-10)
    # and the well-conditioned fixtures are nowhere near the guard
    assert EP._condition_number(COV) < 1e3


def test_a_zero_net_tilt_is_reported_with_its_ratio_not_as_an_absolute_zero():
    """Nearly collinear assets with a long-short signal: Sigma_s^-1 mu_s is huge and its sum nearly cancels. The
    status is DEGENERATE either way, but the reason must say *why* with the numbers that make the point - the old
    text called 0.0966 "zero to numerical precision", which is simply false.

    T-005: the relative DEGENERATE_TOL test was replaced by the sign and gross-exposure rules. The net exposure here is
    rounding noise around zero (about 3e-8 against a tilt of 5e8), so which rule fires depends on the sign of that
    noise; either is DEGENERATE with no weights, and the reason carries the numbers."""
    cov = np.array([[0.04, 0.04 * (1 - 1e-8)],
                    [0.04 * (1 - 1e-8), 0.04]])
    assert EP._condition_number(cov) < 1e12                     # inside the conditioning guard, so DEGENERATE is reached
    w, d = EP.epo_weights(np.array([0.1, -0.1]), cov, phi=0.0, omega=0.0)
    assert w is None and d["status"] == "DEGENERATE"
    assert d["refusal_rule"] in ("non_positive_normalisation", "gross_exposure_limit")
    assert "sum(Sigma_s^-1 mu_s) =" in d["reason"] and "zero to numerical precision" not in d["reason"]
    if d["refusal_rule"] == "gross_exposure_limit":
        assert d["gross_exposure"] > 1e6 and d["gross_exposure_limit"] == 10.0


# ---------------------------------------------------------------------- 7. composition through the upstream port
def test_the_upstream_covariance_port_changes_the_source_and_the_experiment_id(tmp_path):
    q = QuantHome(tmp_path / "q")
    ps = {"kind": "synthetic", "seed": 4, "n_assets": 5, "n_sessions": 500}
    params = {"phi": 0.0, "omega": 0.0, "long_only": False}
    own, new_own = run_experiment(q, "epo", panel_spec=ps, params=params)
    assert new_own and own.status == "SUCCEEDED", own.error
    assert own.summary["covariance_source"] == "own" and own.summary["upstream_window_verified"] is None
    panel = synthetic_panel(seed=4, n_assets=5, n_sessions=500)
    cols = panel.securities
    upstream = pd.DataFrame(np.diag(np.full(5, 0.04)), index=cols, columns=cols)
    n_train_rows = int(len(panel.returns().iloc[1:]) * 0.6)
    last_train = pd.Timestamp(panel.returns().iloc[1:].index[n_train_rows - 1]).date().isoformat()
    prov = {"covariance_cleaned": {"experiment_id": "producer", "engine": "covariance", "engine_version": "v",
                                   "panel_digest": panel.digest(), "estimation_first_session": last_train,
                                   "estimation_last_session": last_train, "n_rows": 1,
                                   "artifact_digest": _upstream_digest(upstream)}}
    fed, new_fed = run_experiment(q, "epo", panel_spec=ps, params=params,
                                  upstream={"covariance_cleaned": upstream}, upstream_provenance=prov)
    assert new_fed and fed.status == "SUCCEEDED", fed.error
    assert fed.summary["covariance_source"] == "upstream" and fed.summary["upstream_window_verified"] is True
    assert fed.experiment_id != own.experiment_id
    # the port really reached the solver: a diagonal 0.04*I covariance with omega = 0 gives w ∝ mu
    n_train = int(len(panel.returns().iloc[1:]) * 0.6)
    train = panel.returns().iloc[1:].iloc[:n_train].dropna()
    mu = train.mean().to_numpy() * 252.0
    expected = mu / mu.sum()
    got = q.table(fed.experiment_id, "weights")["epo"].drop("CASH").to_numpy()
    assert np.abs(got - expected).max() <= 1e-9
    # a covariance for a different universe is REFUSED (the method declined its inputs), not FAILED (nothing crashed)
    wrong = pd.DataFrame(np.eye(4) * 0.04, index=["X1", "X2", "X3", "X4"], columns=["X1", "X2", "X3", "X4"])
    bad, _ = run_experiment(q, "epo", panel_spec=ps, params=params, upstream={"covariance_cleaned": wrong})
    assert bad.status == "REFUSED" and "no column for" in bad.error


def test_the_upstream_port_is_optional_and_the_engine_runs_without_it():
    panel = synthetic_panel(seed=2, n_assets=4, n_sessions=400)
    a = EP.run(panel, _p(), 0, CostAssumptions(), {"upstream": {}})
    b = EP.run(panel, _p(), 0, CostAssumptions(), None)
    assert a.summary["covariance_source"] == b.summary["covariance_source"] == "own"
    assert a.summary == b.summary


# ------------------------------------------------------------------------------------------- 8. monotonicity
def test_increasing_omega_moves_the_weights_monotonically_towards_the_diagonal_solution():
    """Metric: the L1 distance ||w(omega) - w(omega = 1)||_1. Checked on this stated four-asset case (the path is
    strictly decreasing here). It is a property of well-conditioned cases, not a theorem: see the module limitation."""
    cov = np.array([[0.040, 0.012, 0.008, 0.004],
                    [0.012, 0.090, 0.015, 0.006],
                    [0.008, 0.015, 0.022, 0.003],
                    [0.004, 0.006, 0.003, 0.010]])
    mu = np.array([0.18, 0.12, 0.22, 0.09])
    target, _ = EP.epo_weights(mu, cov, phi=0.0, omega=1.0)
    assert np.abs(target - (mu / np.diag(cov)) / (mu / np.diag(cov)).sum()).max() <= 1e-12
    distances = []
    for omega in np.linspace(0.0, 1.0, 11):
        w, d = EP.epo_weights(mu, cov, phi=0.0, omega=float(omega))
        assert d["status"] == "OPTIMAL"
        distances.append(float(np.abs(w - target).sum()))
    assert distances[-1] == pytest.approx(0.0, abs=1e-15)
    assert all(b < a for a, b in zip(distances, distances[1:])), f"not monotone: {distances}"


# ------------------------------------------------------------------------------------------------ the engine
def test_the_engine_is_registered_and_reports_its_contract():
    load_engines()
    spec, fn = ENGINES["epo"]
    assert spec.version == "epo/5" and spec.family == "portfolio" and fn is EP.run
    assert spec.produces == ("epo_weights",) and spec.optional_requires == ("covariance_cleaned",)
    assert spec.requires == () and spec.needs_context is True
    assert spec.comparable == ("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown")
    assert any("constrained_extension" in x for x in spec.limitations)
    assert any("in-sample" in x for x in spec.limitations)


def test_the_in_sample_figures_separate_the_cash_sleeve():
    """The EPO engine's in-sample diagnostics describe the risky sleeve; with a cash sleeve they must also report the
    total-portfolio figures, by the same arithmetic the frontier engine uses (cash earns the assumed rate, zero risk)."""
    res = EP.run(synthetic_panel(seed=8, n_assets=6, n_sessions=600), _p(cash_weight=0.3), 0,
                 CostAssumptions(cash_rate_annual=0.08))
    s = res.summary
    assert s["risky_sum_weights"] == pytest.approx(1.0, abs=1e-10)
    assert s["cash_return_assumed_ann"] == pytest.approx(0.08)
    assert s["total_in_sample_return_ann"] == pytest.approx(0.7 * s["in_sample_return_ann"] + 0.3 * 0.08, rel=1e-12)
    assert s["total_in_sample_vol_ann"] == pytest.approx(0.7 * s["in_sample_vol_ann"], rel=1e-12)
    w = res.artifacts["weights"]
    assert w.loc["CASH", "epo"] == pytest.approx(0.3) and w["epo"].sum() == pytest.approx(1.0, abs=1e-10)


def test_the_engine_reports_the_required_summary_keys_and_artifacts(tmp_path):
    q = QuantHome(tmp_path / "q")
    rec, new = run_experiment(q, "epo", panel_spec={"kind": "synthetic", "seed": 8, "n_assets": 6,
                                                    "n_sessions": 600},
                              params={"phi": 0.4, "omega": 0.6, "long_only": True})
    assert new and rec.status == "SUCCEEDED", rec.error
    for key in ("covariance_source", "phi", "omega", "anchor", "constrained_extension", "risky_sum_weights",
                "risky_max_weight", "risky_effective_n", "cash_return_assumed_ann", "total_in_sample_return_ann",
                "total_in_sample_vol_ann", "oos_total_return", "oos_vol_ann", "oos_sharpe_ann",
                "oos_max_drawdown"):
        assert key in rec.summary, key
    assert rec.summary["covariance_source"] == "own"
    assert rec.summary["risky_sum_weights"] == pytest.approx(1.0, abs=1e-10)
    assert rec.summary["phi_cancels_under_budget_normalisation"] is True
    w = q.table(rec.experiment_id, "weights")
    assert "CASH" in w.index and w["epo"].sum() == pytest.approx(1.0, abs=1e-10)
    assert {"epo", "equal_weight", "inverse_volatility"} <= set(w.columns)
    # with the default anchor the anchor IS the equal-weight baseline, so it is not listed a second time
    assert "anchor" not in w.columns
    assert rec.summary["anchor_equals_baseline"] == "equal_weight"
    sig = q.table(rec.experiment_id, "signal_shrinkage_path")
    assert sig.index.name == "phi" and len(sig) == 11 and "signal_l1" in sig.columns
    assert sig["signal_l1"].iloc[0] > sig["signal_l1"].iloc[-1]          # the signal does shrink with phi
    covp = q.table(rec.experiment_id, "covariance_shrinkage_path")
    assert covp.index.name == "omega" and len(covp) == 11
    assert covp.loc[0.0, "status"] == "OPTIMAL"
    table = q.table(rec.experiment_id, "oos_comparison")
    assert {"epo", "equal_weight", "inverse_volatility", "min_variance"} <= set(table["portfolio"])
    assert (table["rebalance_costs"] > 0).all()
    wealth = q.table(rec.experiment_id, "oos_wealth")
    assert "epo" in wealth.columns and len(wealth) > 100


def test_an_under_invested_anchor_is_listed_as_its_own_portfolio():
    panel = synthetic_panel(seed=8, n_assets=5, n_sessions=500)
    res = EP.run(panel, _p(anchored=True, anchor_cash=0.25, anchor="inverse_volatility"), 0, CostAssumptions())
    w = res.artifacts["weights"]
    assert "anchor" in w.columns                       # genuinely different from both baselines
    assert res.summary["anchor_equals_baseline"] is None
    assert w["anchor"].drop("CASH").sum() == pytest.approx(0.75)
    assert "oos_anchor_total_return" in res.summary


def test_every_declared_port_exists_as_an_artifact_of_that_name(tmp_path):
    """A port name IS an artifact name (study.py): a declared port with no artifact of that name can never be fed to
    a downstream member, and the failure would be silent."""
    load_engines()
    q = QuantHome(tmp_path / "q")
    rec, _ = run_experiment(q, "epo", panel_spec={"kind": "synthetic", "seed": 3, "n_assets": 4, "n_sessions": 400},
                            params={})
    assert rec.status == "SUCCEEDED", rec.error
    for port in ENGINES["epo"][0].produces:
        assert port in rec.artifacts, f"epo declares port {port} but saves no artifact of that name"
    assert q.table(rec.experiment_id, "epo_weights").equals(q.table(rec.experiment_id, "weights"))


def test_the_engine_uses_training_rows_only():
    from egxlab.quant.panel import ResearchPanel

    panel = synthetic_panel(seed=8, n_assets=4, n_sessions=500)     # T-005: seed 5 has a negative budget (refused)
    n_train = int(499 * 0.6) + 1
    later = panel.close.copy()
    tail = later.iloc[n_train + 1:]
    later.iloc[n_train + 1:] = tail.to_numpy() * np.linspace(1.0, 3.0, len(tail))[:, None]
    other = ResearchPanel("SYNTHETIC", later, panel.withheld, panel.volume)
    a = EP.run(panel, _p(), 0, CostAssumptions())
    b = EP.run(other, _p(), 0, CostAssumptions())
    pd.testing.assert_series_equal(a.artifacts["weights"]["epo"], b.artifacts["weights"]["epo"])
    assert a.summary["in_sample_sharpe"] == b.summary["in_sample_sharpe"]
    assert a.summary["oos_total_return"] != b.summary["oos_total_return"]     # only the test window moved


def test_a_domain_refusal_and_a_wiring_error_are_different_claims(tmp_path):
    """REFUSED is the method declining the inputs it was given; FAILED is a broken call. Epo raised plain ValueError for
    both, so a study that fed it a covariance from another universe looked like a crash in the register. The classes are
    checked here, and the incompatible-upstream case is checked as a saved record through the workbench."""
    from egxlab.quant.workbench import MethodRefused

    with pytest.raises(MethodRefused, match="strictly positive volatility"):
        EP.anchor_portfolio(np.array([0.05, 0.0, 0.02]), "inverse_volatility")
    with pytest.raises(MethodRefused, match="non-finite value"):
        EP.epo_weights(np.array([0.1, np.nan, 0.2]), COV, phi=0.0, omega=0.0)
    cols = pd.Index(["A", "B", "C"])
    other = pd.DataFrame(np.eye(2) * 0.04, index=["X", "Y"], columns=["X", "Y"])
    with pytest.raises(MethodRefused, match="no column for"):
        EP._upstream_covariance({"covariance_cleaned": other}, cols)

    # the wiring cases stay plain ValueError, so a mis-wired study is never filed as a domain refusal
    try:
        EP._upstream_covariance({"covariance_cleaned": [[1.0]]}, cols)
        raise AssertionError("a non-table port should not pass")
    except ValueError as e:
        assert type(e) is ValueError and "not a table" in str(e)
    unsymmetric = pd.DataFrame([[0.04, 0.01], [0.02, 0.09]], index=["A", "B"], columns=["A", "B"])
    try:
        EP._upstream_covariance({"covariance_cleaned": unsymmetric}, pd.Index(["A", "B"]))
        raise AssertionError("a non-symmetric port should not pass")
    except ValueError as e:
        assert type(e) is ValueError and "not symmetric" in str(e)
    try:
        EP.anchor_portfolio(np.array([0.05, 0.05]), "momentum_weighted")
        raise AssertionError("an unknown anchor should not pass")
    except ValueError as e:
        assert type(e) is ValueError and "unknown anchor" in str(e)

    q = QuantHome(tmp_path / "q")
    ps = {"kind": "synthetic", "seed": 4, "n_assets": 5, "n_sessions": 500}
    params = {"phi": 0.0, "omega": 0.0, "long_only": False}
    for up, status in ((pd.DataFrame(np.eye(4) * 0.04, index=["X1", "X2", "X3", "X4"],
                                     columns=["X1", "X2", "X3", "X4"]), "REFUSED"),
                       ("not a table", "FAILED")):
        rec, _ = run_experiment(q, "epo", panel_spec=ps, params=params, upstream={"covariance_cleaned": up})
        assert rec.status == status, (status, rec.status, rec.error)

    # too few complete training rows is a statement about the panel, not a broken call: the guard lives in
    # frontier.estimate and now speaks MethodRefused, so it reaches the register as REFUSED with its reason
    rec, _ = run_experiment(q, "epo", panel_spec={"kind": "synthetic", "seed": 4, "n_assets": 3, "n_sessions": 51},
                            params={**params, "train_fraction": 0.58})
    assert rec.status == "REFUSED", (rec.status, rec.error)
    assert "too few to estimate a covariance" in rec.error
