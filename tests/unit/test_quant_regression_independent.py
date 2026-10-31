"""T-014 independent verification of ``egxlab.quant.regression`` (``regression-study/1``).

Synthetic data only. Every expected value comes from a hand calculation, a closed form, or a solver written in this
file (normal equations, closed-form ridge, coordinate descent for lasso / elastic net, a projected-gradient solver for
the lasso's constraint form, own Spearman / R2 / MAE / hit rate, own purge arithmetic). scikit-learn and statsmodels
output is never the expected value of the estimator it computes, and no expected value is taken from engine output.

Frozen spec ``outputs/tasks/T-014/PREREGISTRATION_AND_SPEC.md`` (E1-E9, U1-U7) -> tests
  E1/E2, U1   test_U1_*   hand features and target from closes (gaps, masks, peers); perturbing closes after t
  E3, U2      test_U2_*   purge / embargo arithmetic by brute force, refusal of purge < h, test-window perturbation
                          (single fit and rolling origin), every fit counted as a trial, block training sets
  E4, U3      test_U3_*   OLS = own normal equations and classical SEs (1e-10), collinear twins, not HC0
  E5-E7, U4   test_U4_*   ridge closed form, lasso / elastic net coordinate descent (1e-8), KKT certificates,
                          orthogonal-design closed forms, paper mappings, naive vs corrected elastic net
  U5          test_U5_*   training-only scaler (perturb test rows), scale invariance of alpha
  E8, U6      test_U6_*   oos_r2, Spearman IC (ties), MAE, hit rate, iid SE, baselines
  E9          test_E9_*   bootstrap interval reproduced from the resampling indices; scheme of the resampler
  U7          test_U7_*   STATISTICAL CALIBRATION (simulation, criteria declared in the comments before the first run)

Paper layer (conformance amendment; equations read on 200-dpi renders, see VERIFIER_LOG.md)
  P007 Hoerl & Kennard 1970, Technometrics 12(1):55-67, eq. (2.1)  beta* = [X'X + kI]^-1 X'Y, X'X in correlation form
        -> test_U4_ridge_*  (engine alpha = k * n on a standardised design with column sums of squares n)
  P008 Tibshirani 1996, JRSS-B 58(1):267-288, eq. (1)  min sum(y - a - sum b x)^2 s.t. sum|b| <= t, x standardised
        (sum x/N = 0, sum x^2/N = 1; the engine's ddof 0 scaling)  -> test_U4_lasso_constraint_form_*
  P009 Zou & Hastie 2005, JRSS-B 67(2):301-320, naive criterion eq. (3), corrected estimate eq. (11)/(12)
        (1 + lambda_2) * beta_naive, Theorem 2 eq. (14)  -> test_U4_elastic_net_*
Declared classification of the elastic net: the engine solves the NAIVE elastic net in scikit-learn's parametrisation
(alpha, l1_ratio) and nowhere says "naive": by the frozen spec's wording (E7) this is an UNDECLARED VARIANT, a Low labelling
finding (revision 1 ruling). Because the label does not cite Zou-Hastie the corrected estimator is not claimed, so it is kept as a
passing PIN (no strict xfail). Same for the l1_ratio "0 = ridge" help text. Confirmed engine defects: none were found.
Revision 1 adds test_U6_selection_pin_* (headline best_* figures are chosen on the test window) and renames the U7b control.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from egxlab.quant import regression as R
from egxlab.quant.panel import ResearchPanel, sun_thu_sessions
from egxlab.quant.workbench import MethodRefused, validate_params
from egxlab.research.stats import block_bootstrap_indices

Z975 = float(sps.norm.ppf(0.975))


def _params(**kw):
    base = {"n_boot": 200, "block_len": 20, "min_train_rows": 60}
    return validate_params(R.SPEC, {**base, **kw})


# ------------------------------------------------------------------------------------------------- own panels
def _panel(seed: int, T: int = 420, n_assets: int = 4, sd: float = 0.012, nan_rows: dict[int, list[int]] | None = None,
           withheld: list[tuple[int, int]] = (), signal: float = 0.0) -> ResearchPanel:
    """Closes from iid normal one-session returns; column 0 is the target 'TGT', then peers 'P1', 'P2', ...
    ``signal`` adds a lag-2 autoregression to the target. ``nan_rows`` blanks closes: {row: [columns]}."""
    rng = np.random.default_rng(seed)
    rets = rng.normal(0.0004, sd, (T - 1, n_assets))
    if signal:
        for t in range(2, T - 1):
            rets[t, 0] = signal * rets[t - 2, 0] + rng.normal(0.0, sd)
    close = 100.0 * np.exp(np.vstack([np.zeros(n_assets), np.cumsum(np.log1p(rets), axis=0)]))
    names = ["TGT"] + [f"P{i}" for i in range(1, n_assets)]
    idx = pd.Index(sun_thu_sessions(date(2024, 1, 7), T), name="session")
    df = pd.DataFrame(close, index=idx, columns=names)
    for row, cols in (nan_rows or {}).items():
        df.iloc[row, cols] = np.nan
    wh = pd.DataFrame(False, index=idx, columns=names)
    for row, col in withheld:
        wh.iloc[row, col] = True
    return ResearchPanel("SYNTHETIC", df, wh)


def _hand(panel: ResearchPanel, h: int, lags: list[int], vw: int, mw: int):
    """Own features, target and trailing return from the raw closes and the mask (numpy loops, no engine code).
    Returns (names, F (T x p, NaN where undefined), y (T,), prev (T,))."""
    c = panel.close.to_numpy(dtype=float)
    wh = panel.withheld.to_numpy(dtype=bool)
    T, A = c.shape
    ret = np.full((T, A), np.nan)
    lr = np.full((T, A), np.nan)
    ret[1:] = c[1:] / c[:-1] - 1.0
    lr[1:] = np.log(c[1:] / c[:-1])
    ret[wh] = np.nan
    lr[wh] = np.nan
    names = [f"ret_lag{k}_lb{k + 1}" for k in lags] + [f"vol{vw}_lb{vw + 1}", f"mom{mw}_lb{mw + 1}"]
    peers = list(range(1, A))
    has_peer = len(peers) >= 2
    if has_peer:
        names.append("peer_mean_lb2")
    F = np.full((T, len(names)), np.nan)
    y = np.full(T, np.nan)
    prev = np.full(T, np.nan)
    for t in range(T):
        col = 0
        for k in lags:
            F[t, col] = ret[t - k, 0] if t - k >= 0 else np.nan
            col += 1
        w = lr[t - vw + 1:t + 1, 0] if t - vw + 1 >= 0 else None
        F[t, col] = np.std(w, ddof=1) if w is not None and np.all(np.isfinite(w)) else np.nan
        col += 1
        w = lr[t - mw + 1:t + 1, 0] if t - mw + 1 >= 0 else None
        F[t, col] = np.sum(w) if w is not None and np.all(np.isfinite(w)) else np.nan
        col += 1
        if has_peer:
            pr = ret[t, peers]
            F[t, col] = np.mean(pr[np.isfinite(pr)]) if np.isfinite(pr).sum() >= 2 else np.nan
        if t + h < T and np.all(np.isfinite(ret[t + 1:t + h + 1, 0])):
            y[t] = c[t + h, 0] / c[t, 0] - 1.0
        if t - h >= 0 and np.all(np.isfinite(ret[t - h + 1:t + 1, 0])):
            prev[t] = c[t, 0] / c[t - h, 0] - 1.0
    return names, F, y, prev


def _hand_rows(panel: ResearchPanel, h: int, lags: list[int], vw: int, mw: int):
    names, F, y, prev = _hand(panel, h, lags, vw, mw)
    ok = np.isfinite(F).all(axis=1) & np.isfinite(y) & np.isfinite(prev)
    pos = np.flatnonzero(ok)
    return names, F[pos], y[pos], prev[pos], pos


def _own_train(pos: np.ndarray, f_row: int, h: int, purge: int, embargo: int) -> np.ndarray:
    """Admissible training rows by principle: a row at session position s may train for a test block starting at row
    f_row (session position f = pos[f_row]) only when its target window [s, s+h] ends strictly before f and the
    session gap f - s is also more than purge + embargo - 1, i.e. f - s >= max(h, purge + embargo) + 1."""
    f = pos[f_row]
    need = max(h, purge + embargo) + 1
    return np.array([i for i in range(f_row) if f - pos[i] >= need], dtype=int)


# ------------------------------------------------------------------------------------------------- own estimators
def _std(Xtr, ytr):
    mu = Xtr.mean(axis=0)
    sd = Xtr.std(axis=0)                                  # ddof 0: P008 'sum x^2 / N = 1'
    sd = np.where(sd > 0, sd, 1.0)
    my = ytr.mean()
    sy = ytr.std()
    return mu, sd, my, sy, (Xtr - mu) / sd, (ytr - my) / sy


def _ols(X, y):
    Xc = np.column_stack([np.ones(len(X)), X])
    A = Xc.T @ Xc
    b = np.linalg.solve(A, Xc.T @ y)
    e = y - Xc @ b
    s2 = float(e @ e) / (len(y) - Xc.shape[1])
    cov = s2 * np.linalg.inv(A)
    se = np.sqrt(np.diag(cov))
    return b, se, e, Xc


def _soft(z, g):
    return np.sign(z) * np.maximum(np.abs(z) - g, 0.0)


def _cd(Z, yz, alpha, r, sweeps=200000):
    """Own coordinate descent for (1/2n)|y - Zb|^2 + alpha*r*|b|_1 + 0.5*alpha*(1-r)*|b|^2 (r = 1: lasso)."""
    n, p = Z.shape
    zz = (Z ** 2).sum(axis=0) / n
    b = np.zeros(p)
    res = yz.copy()
    for _ in range(sweeps):
        biggest = 0.0
        for j in range(p):
            rho = Z[:, j] @ res / n + zz[j] * b[j]
            new = _soft(rho, alpha * r) / (zz[j] + alpha * (1.0 - r))
            d = new - b[j]
            if d != 0.0:
                res -= Z[:, j] * d
                b[j] = new
                biggest = max(biggest, abs(d))
        if biggest < 1e-16:
            break
    return b


def _design(seed: int = 7, n: int = 400, p: int = 5):
    """A correlated design with columns of very different location and scale, and a sparse-ish linear target."""
    rng = np.random.default_rng(seed)
    L = np.array([[1, 0, 0, 0, 0], [.6, .8, 0, 0, 0], [.2, .3, .93, 0, 0], [.5, 0, .3, .81, 0], [.1, .4, .2, .3, .84]])
    Z0 = rng.normal(size=(n, p)) @ L.T
    X = Z0 * np.array([0.01, 1.0, 250.0, 3e-4, 7.0]) + np.array([0.002, -4.0, 900.0, 0.0, 12.0])
    beta = np.array([0.5, 0.0, 0.3, -0.4, 0.0])
    y = (Z0 @ beta) * 0.02 + 0.001 + rng.normal(0.0, 0.02, n)
    return X, y


def _orth(n: int, p: int, seed: int):
    """X with exactly zero column means, X'X = n I (so ddof-0 sd = 1): an exactly orthogonal standardised design."""
    rng = np.random.default_rng(seed)
    A = rng.normal(size=(n, p))
    A = np.column_stack([np.ones(n), A])
    Q, _ = np.linalg.qr(A)
    return math.sqrt(n) * Q[:, 1:]


def _avg_rank(a):
    order = np.argsort(a, kind="mergesort")
    r = np.empty(len(a))
    srt = a[order]
    i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and srt[j + 1] == srt[i]:
            j += 1
        r[order[i:j + 1]] = 0.5 * (i + j) + 1.0
        i = j + 1
    return r


def _own_spearman(a, b):
    m = np.isfinite(a) & np.isfinite(b)
    if m.sum() < 3:
        return float("nan")
    ra, rb = _avg_rank(a[m]), _avg_rank(b[m])
    ra, rb = ra - ra.mean(), rb - rb.mean()
    den = math.sqrt(float(ra @ ra) * float(rb @ rb))
    return float(ra @ rb) / den if den > 0 else float("nan")


def _own_metrics(y, p):
    m = np.isfinite(y) & np.isfinite(p)
    yy, pp = y[m], p[m]
    sst = float(((yy - yy.mean()) ** 2).sum())
    r2 = 1.0 - float(((yy - pp) ** 2).sum()) / sst if sst > 0 else float("nan")
    mae = float(np.abs(yy - pp).mean())
    h = (pp != 0) & (yy != 0)
    hit = float((np.sign(pp[h]) == np.sign(yy[h])).mean()) if h.any() else float("nan")
    return r2, mae, hit, int(h.sum())


# ==================================================================================================== U1: E1 / E2
LAGS, VW, MW = [1, 5, 20], 20, 20


def test_U1_features_target_and_trailing_return_equal_hand_values_with_gaps_and_masks():
    """E1/E2 against own numpy loops on a panel with a target gap, a peer gap and withheld returns. NaN patterns must be
    identical (a gap or mask is never bridged) and finite values equal to 1e-12."""
    h = 5
    panel = _panel(3, T=300, n_assets=4, nan_rows={90: [0], 150: [2], 151: [3], 200: [0, 1]},
                   withheld=[(60, 0), (120, 1), (230, 0)])
    names, F, y, prev = _hand(panel, h, LAGS, VW, MW)
    feats, defs = R.feature_matrix(panel, "TGT", LAGS, VW, MW)
    assert list(feats.columns) == names and list(defs["feature"]) == names
    np.testing.assert_array_equal(np.isnan(feats.to_numpy()), np.isnan(F))
    m = np.isfinite(F)
    np.testing.assert_allclose(feats.to_numpy()[m], F[m], rtol=1e-12, atol=1e-14)
    fy = R.forward_return(panel, "TGT", h).to_numpy()
    np.testing.assert_array_equal(np.isnan(fy), np.isnan(y))
    np.testing.assert_allclose(fy[np.isfinite(y)], y[np.isfinite(y)], rtol=1e-12, atol=1e-14)
    tr = R.trailing_return(panel, "TGT", h).to_numpy()
    np.testing.assert_array_equal(np.isnan(tr), np.isnan(prev))
    np.testing.assert_allclose(tr[np.isfinite(prev)], prev[np.isfinite(prev)], rtol=1e-12, atol=1e-14)
    # the cases that make this non-vacuous: every kind of NaN occurs, and the usable rows skip sessions
    assert np.isnan(y[85:91]).all() and np.isnan(F[91:93, 0]).all() and np.isfinite(y[91])      # target gap at 90 blanks windows around it
    assert np.isfinite(y).sum() > 150 and np.isnan(F[151, -1]) and np.isfinite(F[150, -1])  # <2 usable peers -> NaN
    rows, _ = R.study_rows(panel, "TGT", h, LAGS, VW, MW)
    names2, Fr, yr, pr, pos = _hand_rows(panel, h, LAGS, VW, MW)
    assert [panel.close.index.get_loc(i) for i in rows.index] == list(pos)
    np.testing.assert_allclose(rows["target"].to_numpy(), yr, rtol=1e-12, atol=1e-14)
    np.testing.assert_allclose(rows["previous"].to_numpy(), pr, rtol=1e-12, atol=1e-14)


def test_U1_perturbing_closes_after_t_leaves_every_feature_at_or_before_t_unchanged():
    panel = _panel(5, T=320, n_assets=4)
    s, h = 200, 5
    rng = np.random.default_rng(1)
    c2 = panel.close.copy()
    c2.iloc[s + 1:] = c2.iloc[s + 1:].to_numpy() * np.exp(rng.normal(0.0, 0.1, c2.iloc[s + 1:].shape))
    p2 = ResearchPanel("SYNTHETIC", c2, panel.withheld)
    f1, _ = R.feature_matrix(panel, "TGT", LAGS, VW, MW)
    f2, _ = R.feature_matrix(p2, "TGT", LAGS, VW, MW)
    np.testing.assert_array_equal(f1.iloc[:s + 1].to_numpy(), f2.iloc[:s + 1].to_numpy())   # bit-identical
    assert not np.array_equal(f1.iloc[s + 1:s + 5].to_numpy(), f2.iloc[s + 1:s + 5].to_numpy())   # not vacuous
    tr1, tr2 = R.trailing_return(panel, "TGT", h), R.trailing_return(p2, "TGT", h)
    np.testing.assert_array_equal(tr1.iloc[:s + 1].to_numpy(), tr2.iloc[:s + 1].to_numpy())
    # the forward target at t depends on closes up to t + h only: rows t <= s - h are unchanged, rows in (s-h, s] move
    y1, y2 = R.forward_return(panel, "TGT", h).to_numpy(), R.forward_return(p2, "TGT", h).to_numpy()
    np.testing.assert_array_equal(y1[:s - h + 1], y2[:s - h + 1])
    assert not np.array_equal(y1[s - h + 1:s + 1], y2[s - h + 1:s + 1])
    # a longer lag, volatility and momentum window all end at t: spot-check the last row that is allowed to match
    assert f1.iloc[s]["mom20_lb21"] == f2.iloc[s]["mom20_lb21"] and f1.iloc[s]["vol20_lb21"] == f2.iloc[s]["vol20_lb21"]


def test_U1_the_peer_feature_never_contains_the_target_and_uses_only_peers_up_to_t():
    panel = _panel(6, T=300, n_assets=4)
    c2 = panel.close.copy()
    rng = np.random.default_rng(2)
    c2["TGT"] = c2["TGT"].to_numpy() * np.exp(np.cumsum(rng.normal(0.0, 0.05, len(c2))))   # a different target entirely
    p2 = ResearchPanel("SYNTHETIC", c2, panel.withheld)
    f1, _ = R.feature_matrix(panel, "TGT", LAGS, VW, MW)
    f2, _ = R.feature_matrix(p2, "TGT", LAGS, VW, MW)
    np.testing.assert_array_equal(f1["peer_mean_lb2"].to_numpy(), f2["peer_mean_lb2"].to_numpy())
    assert not np.array_equal(f1["ret_lag1_lb2"].to_numpy(), f2["ret_lag1_lb2"].to_numpy())
    # and with a single peer the feature is absent; with two peers it is the plain mean of those two
    one = _panel(6, T=120, n_assets=2)
    assert "peer_mean_lb2" not in R.feature_matrix(one, "TGT", LAGS, VW, MW)[0].columns
    two = _panel(6, T=120, n_assets=3)
    f, _ = R.feature_matrix(two, "TGT", LAGS, VW, MW)
    c = two.close.to_numpy()
    np.testing.assert_allclose(f["peer_mean_lb2"].to_numpy()[1:], 0.5 * (c[1:, 1] / c[:-1, 1] + c[1:, 2] / c[:-1, 2]) - 1.0,
                               rtol=1e-12, atol=1e-14)


# ==================================================================================================== U2: E3 purge
@pytest.mark.parametrize("embargo", [0, 3])
@pytest.mark.parametrize("purge", [5, 9])
def test_U2_train_rows_for_equals_brute_force_purge_arithmetic_on_a_gapped_calendar(purge, embargo):
    h = 5
    panel = _panel(8, T=360, n_assets=3, nan_rows={80: [0], 140: [0], 141: [0], 250: [0]})
    _, _, _, _, pos = _hand_rows(panel, h, LAGS, VW, MW)
    assert (np.diff(pos) > 1).any()                                       # sessions are skipped
    k = int(len(pos) * 0.6)
    mine = _own_train(pos, k, h, purge, embargo)
    tr, d_overlap, d_embargo = R.train_rows_for(pos, k, h, purge, embargo)
    np.testing.assert_array_equal(tr, mine)
    gap = pos[k] - pos[:k]
    assert d_overlap == int((gap <= h).sum())                              # target window reaches the test feature session
    assert d_embargo == int(((gap > h) & (gap <= purge + embargo)).sum())  # removed by the stated purge / embargo only
    # information-level restatement: no training target window [s, s+h] touches the first test session
    assert (pos[tr] + h < pos[k]).all() and (pos[k] - pos[tr] >= purge + embargo + 1).all()


@pytest.mark.parametrize("purge", [0, 1, 4])
def test_U2_a_purge_shorter_than_the_horizon_is_refused_and_the_horizon_is_accepted(purge):
    panel = _panel(9, T=400, n_assets=3)
    with pytest.raises(MethodRefused, match="shorter than the horizon"):
        R.run(panel, _params(horizon=5, purge=purge, models=["ols"]), 0, None)
    ok = R.run(panel, _params(horizon=5, purge=5, models=["ols"]), 0, None)          # purge == h passes
    assert ok.summary["purged_sessions"] == 5
    assert R.run(panel, _params(horizon=5, purge=-1, models=["ols"]), 0, None).summary["purged_sessions"] == 5


def test_U2_end_to_end_blocks_train_on_exactly_the_own_purged_rows_and_every_fit_is_a_trial():
    """Rolling origin with embargo through run(): block j's scaler (artifact) equals the mean / sd of OWN hand features
    on OWN purged training rows; baseline_mean's forecast equals the own training mean of y; OLS coefficients equal own
    normal equations; trials = models x blocks."""
    h, emb, refit = 5, 2, 40
    panel = _panel(10, T=520, n_assets=4, nan_rows={100: [0], 300: [0]}, signal=0.5)
    p = _params(horizon=h, embargo=emb, refit_every=refit, models=["baseline_mean", "ols"], train_fraction=0.6)
    res = R.run(panel, p, 0, None)
    names, Fr, yr, pr, pos = _hand_rows(panel, h, LAGS, VW, MW)
    n = len(pos)
    assert res.summary["n_usable_rows"] == n
    k = int(n * 0.6)
    blocks = [(a, min(a + refit, n)) for a in range(k, n, refit)]
    assert res.summary["n_blocks"] == len(blocks) and len(blocks) >= 4
    assert res.summary["n_fits"] == 2 * len(blocks) == res.summary["n_trials"] == len(res.artifacts["trials"])
    assert (res.artifacts["trials"]["status"] == "FIT").all()
    sc, co, pred = res.artifacts["scaler"], res.artifacts["coefficients"], res.artifacts["predictions"]
    for bi, (b0, b1) in enumerate(blocks):
        tr = _own_train(pos, b0, h, h, emb)
        assert len(tr) > 60
        s = sc[sc["block"] == bi].set_index("feature")
        np.testing.assert_allclose(s.loc[names, "mean"].to_numpy(), Fr[tr].mean(axis=0), rtol=1e-11, atol=1e-14)
        np.testing.assert_allclose(s.loc[names, "scale"].to_numpy(), Fr[tr].std(axis=0), rtol=1e-11, atol=1e-14)
        pm = pred["baseline_mean"].to_numpy()[b0 - k:b1 - k]
        np.testing.assert_allclose(pm, yr[tr].mean(), rtol=1e-12)
        b, se, _, _ = _ols(Fr[tr], yr[tr])
        c = co[(co["block"] == bi) & (co["model"] == "ols")].set_index("feature")
        np.testing.assert_allclose(c.loc[["const", *names], "coefficient"].to_numpy(), b, rtol=1e-9, atol=1e-12)
        np.testing.assert_allclose(c.loc[["const", *names], "std_error"].to_numpy(), se, rtol=1e-9, atol=1e-12)
    # the first-fit summary rows
    assert res.summary["train_rows_dropped_by_purge"] == int((pos[k] - pos[:k] <= h).sum())
    assert res.summary["train_rows_dropped_by_embargo"] == int(((pos[k] - pos[:k] > h) & (pos[k] - pos[:k] <= h + emb)).sum())
    ds = {d.isoformat(): i for i, d in enumerate(panel.sessions)}
    assert ds[res.summary["test_first_session"]] - ds[res.summary["train_last_session"]] >= h + emb + 1


def test_U2_perturbing_the_test_window_leaves_every_earlier_fit_bit_identical():
    """Replace every close from block 2's first test session onward. Blocks 0-2 (all four linear models, coefficients,
    scaler, forecasts of blocks 0-1) must be bit-identical because their training rows end h sessions earlier; block 3
    must differ (otherwise the control is vacuous)."""
    h, refit = 5, 40
    panel = _panel(11, T=560, n_assets=4, signal=0.4)
    p = _params(horizon=h, refit_every=refit, models=["baseline_mean", "ols", "ridge", "lasso", "elastic_net"],
                train_fraction=0.5)
    base = R.run(panel, p, 0, None)
    _, _, _, _, pos = _hand_rows(panel, h, LAGS, VW, MW)
    k = int(len(pos) * 0.5)
    b2 = k + 2 * refit
    cut = pos[b2]
    c2 = panel.close.copy()
    rng = np.random.default_rng(4)
    c2.iloc[cut:] = c2.iloc[cut:].to_numpy() * np.exp(rng.normal(0.0, 0.08, c2.iloc[cut:].shape))
    moved = R.run(ResearchPanel("SYNTHETIC", c2, panel.withheld), p, 0, None)
    assert moved.summary["n_usable_rows"] == base.summary["n_usable_rows"]
    for art in ("coefficients", "scaler"):
        a, b = base.artifacts[art], moved.artifacts[art]
        for blk in (0, 1, 2):
            pd.testing.assert_frame_equal(a[a["block"] == blk].reset_index(drop=True), b[b["block"] == blk].reset_index(drop=True),
                                          check_exact=True)
        assert not a[a["block"] == 3].reset_index(drop=True).equals(b[b["block"] == 3].reset_index(drop=True))
    pa, pb = base.artifacts["predictions"], moved.artifacts["predictions"]
    for m in ("baseline_mean", "ols", "ridge", "lasso", "elastic_net"):
        np.testing.assert_array_equal(pa[m].to_numpy()[:2 * refit], pb[m].to_numpy()[:2 * refit])
    assert not np.array_equal(pa["ols"].to_numpy()[2 * refit:], pb["ols"].to_numpy()[2 * refit:])


# ==================================================================================================== U3: E4 OLS
def test_U3_ols_equals_own_normal_equations_and_classical_standard_errors_to_1e10():
    X, y = _design()
    tr = slice(0, 300)
    f = R.fit_model("ols", X[tr], y[tr], X[300:])
    b, se, e, Xc = _ols(X[tr], y[tr])
    np.testing.assert_allclose(np.r_[f["intercept"], f["coef"]], b, rtol=1e-10, atol=1e-13)
    np.testing.assert_allclose(np.r_[f["intercept_std_error"], f["std_error"]], se, rtol=1e-10, atol=1e-13)
    np.testing.assert_allclose(np.r_[f["intercept_t"], f["t_stat"]], b / se, rtol=1e-9)
    np.testing.assert_allclose(f["pred"], np.column_stack([np.ones(100), X[300:]]) @ b, rtol=1e-10, atol=1e-13)
    sy = y[tr].std()
    np.testing.assert_allclose(f["coef_standardised"], b[1:] * X[tr].std(axis=0) / sy, rtol=1e-10)
    assert f["rank_deficient"] is False or f["rank_deficient"] == False   # noqa: E712 - numpy bool tolerated
    # the stated convention is the classical one and NOT a heteroskedasticity-robust one (own HC0 differs materially)
    A = np.linalg.inv(Xc.T @ Xc)
    hc0 = np.sqrt(np.diag(A @ (Xc.T * e ** 2) @ Xc @ A))
    assert "classical" in R.SE_CONVENTION and "NOT HC0" in R.SE_CONVENTION
    assert np.abs(hc0 / se - 1.0).max() > 0.02 and np.abs(np.r_[f["intercept_std_error"], f["std_error"]] / se - 1).max() < 1e-9


def test_U3_collinear_twins_are_refit_on_the_independent_subdesign_and_report_nan_for_the_dropped_column():
    X, y = _design()
    Xd = np.column_stack([X, X[:, 1]])                                    # exact duplicate of column 1
    f = R.fit_model("ols", Xd[:300], y[:300], Xd[300:])
    assert f["rank_deficient"] and f["refit_on_identified_subdesign"] and f["design_rank"] == 6
    ident = f["identified_columns"][1:]                                    # drop the constant's entry
    assert ident.sum() == 5 and ident[1] != ident[5]                       # exactly one of the twins is retained
    drop = int(np.flatnonzero(~ident)[0])
    assert drop in (1, 5)
    assert np.isnan(f["coef"][drop]) and np.isnan(f["std_error"][drop]) and np.isnan(f["t_stat"][drop])
    keep = np.flatnonzero(ident)
    b, se, _, _ = _ols(Xd[:300][:, keep], y[:300])
    np.testing.assert_allclose(f["coef"][keep], b[1:], rtol=1e-9, atol=1e-13)
    np.testing.assert_allclose(f["std_error"][keep], se[1:], rtol=1e-9, atol=1e-13)
    assert f["intercept"] == pytest.approx(b[0], rel=1e-9, abs=1e-13)
    np.testing.assert_allclose(f["pred"], np.column_stack([np.ones(100), Xd[300:][:, keep]]) @ b, rtol=1e-9, atol=1e-13)
    # and the honest sub-design answer equals the answer on the original five columns (the twin changed nothing)
    b5, se5, _, _ = _ols(X[:300], y[:300])
    orig = [j if j < 5 else 1 for j in keep]                               # the retained twin stands for original column 1
    np.testing.assert_allclose(f["coef"][keep], b5[1:][orig], rtol=1e-8, atol=1e-12)
    np.testing.assert_allclose(f["std_error"][keep], se5[1:][orig], rtol=1e-8, atol=1e-12)


# ==================================================================================================== U4: E5-E7
@pytest.mark.parametrize("alpha", [0.05, 5.0, 200.0])
def test_U4_ridge_equals_own_closed_form_and_the_paper_form_with_k_equal_alpha_over_n(alpha):
    X, y = _design()
    Xtr, ytr, Xte = X[:300], y[:300], X[300:]
    mu, sd, my, sy, Z, yz = _std(Xtr, ytr)
    n = len(ytr)
    bz = np.linalg.solve(Z.T @ Z + alpha * np.eye(5), Z.T @ yz)           # P007 (2.1) in sums-of-squares-n units
    f = R.fit_model("ridge", Xtr, ytr, Xte, alpha=alpha)
    np.testing.assert_allclose(f["coef_standardised"], bz, rtol=1e-10, atol=1e-12)
    raw = bz * sy / sd
    np.testing.assert_allclose(f["coef"], raw, rtol=1e-10, atol=1e-13)
    icp = my - float(raw @ mu)
    assert f["intercept"] == pytest.approx(icp, rel=1e-9, abs=1e-12)
    np.testing.assert_allclose(f["pred"], icp + Xte @ raw, rtol=1e-9, atol=1e-12)
    # P007 eq. (2.1) literally: unit-norm design X = Z / sqrt(n) (X'X = correlation matrix), k = alpha / n
    Xn = Z / math.sqrt(n)
    beta_star = np.linalg.solve(Xn.T @ Xn + (alpha / n) * np.eye(5), Xn.T @ yz)
    np.testing.assert_allclose(beta_star, f["coef_standardised"] * math.sqrt(n), rtol=1e-10, atol=1e-11)   # beta = sqrt(n) b
    # P007 (2.3): beta* = [I + k (X'X)^-1]^-1 beta_ols, the shrinkage relation to the OLS slopes
    bols = np.linalg.solve(Xn.T @ Xn, Xn.T @ yz)
    np.testing.assert_allclose(np.linalg.solve(np.eye(5) + (alpha / n) * np.linalg.inv(Xn.T @ Xn), bols),
                               f["coef_standardised"] * math.sqrt(n), rtol=1e-9, atol=1e-11)


def test_U4_ridge_at_an_exactly_orthogonal_design_shrinks_by_n_over_n_plus_alpha_as_the_docstring_says():
    n, alpha = 300, 30.0
    X = _orth(n, 4, 1) * np.array([1.0, 2.0, 0.5, 4.0]) + 3.0
    y = X @ np.array([0.5, -0.2, 0.7, 0.1]) + np.random.default_rng(2).normal(0, 1, n)
    ols = R.fit_model("ols", X, y, X[:5])
    rr = R.fit_model("ridge", X, y, X[:5], alpha=alpha)
    np.testing.assert_allclose(rr["coef_standardised"], ols["coef_standardised"] * n / (n + alpha), rtol=1e-10)
    z0 = R.fit_model("ridge", X, y, X[:5], alpha=0.0)                      # alpha = 0 is OLS
    np.testing.assert_allclose(z0["coef"], ols["coef"], rtol=1e-8)


@pytest.mark.parametrize("alpha", [0.005, 0.05, 0.2])
def test_U4_lasso_equals_own_coordinate_descent_and_satisfies_the_kkt_conditions(alpha):
    X, y = _design()
    Xtr, ytr, Xte = X[:300], y[:300], X[300:]
    mu, sd, my, sy, Z, yz = _std(Xtr, ytr)
    n = len(ytr)
    bz = _cd(Z, yz, alpha, 1.0)
    f = R.fit_model("lasso", Xtr, ytr, Xte, alpha=alpha)
    assert f["converged"] is True
    np.testing.assert_allclose(f["coef_standardised"], bz, rtol=0, atol=1e-8)
    assert np.array_equal(f["coef_standardised"] == 0.0, bz == 0.0) or alpha == 0.005   # same sparsity pattern
    if alpha >= 0.2:
        assert (bz == 0).any()                                            # non-vacuous: the penalty really zeroes something
    g = Z.T @ (yz - Z @ f["coef_standardised"]) / n                       # optimality certificate on the ENGINE's answer
    nz = f["coef_standardised"] != 0
    assert (np.abs(g) <= alpha + 1e-7).all()
    np.testing.assert_allclose(g[nz], alpha * np.sign(f["coef_standardised"][nz]), atol=1e-7)
    raw = bz * sy / sd
    np.testing.assert_allclose(f["coef"], raw, atol=1e-8 * sy / sd.min())
    assert f["intercept"] == pytest.approx(my - float(raw @ mu), abs=1e-8)


def test_U4_lasso_at_an_orthogonal_design_is_soft_thresholding_and_alpha_above_max_correlation_zeroes_everything():
    n = 400
    Z = _orth(n, 5, 3)
    yz0 = Z @ np.array([0.5, 0.1, 0.0, -0.3, 0.02]) + np.random.default_rng(5).normal(0, 1, n)
    yz = (yz0 - yz0.mean()) / yz0.std()
    rho = Z.T @ yz / n
    X, ytr = Z * 0.02 + 1.0, yz * 0.05 + 0.3                              # same standardised data on another scale
    for alpha in (0.01, 0.05, 0.1):
        f = R.fit_model("lasso", X, ytr, X[:3], alpha=alpha)
        np.testing.assert_allclose(f["coef_standardised"], _soft(rho, alpha), atol=1e-8)      # P008 orthonormal case
    big = float(np.abs(rho).max()) * 1.0000001
    assert (R.fit_model("lasso", X, ytr, X[:3], alpha=big)["coef_standardised"] == 0.0).all()


def test_U4_lasso_constraint_form_of_p008_eq1_at_t_equal_to_the_engines_l1_norm_gives_the_same_slopes():
    """P008 eq. (1) is the CONSTRAINED problem; the engine solves the Lagrangian form (duality). Solve the constrained
    problem with t = |b_engine|_1 by an own projected-gradient method (Duchi l1-ball projection) and compare."""
    X, y = _design()
    Xtr, ytr = X[:300], y[:300]
    mu, sd, my, sy, Z, yz = _std(Xtr, ytr)
    f = R.fit_model("lasso", Xtr, ytr, X[300:], alpha=0.05)
    t = float(np.abs(f["coef_standardised"]).sum())
    assert 0.0 < t < float(np.abs(_cd(Z, yz, 1e-9, 1.0)).sum())           # the constraint binds (t < OLS l1-norm)

    def proj(v, r):
        if np.abs(v).sum() <= r:
            return v
        u = np.sort(np.abs(v))[::-1]
        cs = np.cumsum(u)
        rho = np.flatnonzero(u * np.arange(1, len(u) + 1) > cs - r)[-1]
        th = (cs[rho] - r) / (rho + 1.0)
        return np.sign(v) * np.maximum(np.abs(v) - th, 0.0)

    L = np.linalg.eigvalsh(Z.T @ Z).max() * 2.0
    b = np.zeros(5)
    for _ in range(200000):
        nb = proj(b + 2.0 * Z.T @ (yz - Z @ b) / L, t)
        if np.abs(nb - b).max() < 1e-14:
            b = nb
            break
        b = nb
    np.testing.assert_allclose(f["coef_standardised"], b, atol=2e-6)
    # P008: the intercept estimate is ybar with centred x -> the raw intercept is ybar - mean(x)'b
    assert f["intercept"] == pytest.approx(my - float((f["coef_standardised"] * sy / sd) @ mu), abs=1e-8)


@pytest.mark.parametrize("alpha,r", [(0.05, 0.5), (0.1, 0.2), (0.3, 0.9)])
def test_U4_elastic_net_equals_own_coordinate_descent_kkt_and_the_naive_paper_criterion(alpha, r):
    X, y = _design()
    Xtr, ytr, Xte = X[:300], y[:300], X[300:]
    mu, sd, my, sy, Z, yz = _std(Xtr, ytr)
    n = len(ytr)
    bz = _cd(Z, yz, alpha, r)
    f = R.fit_model("elastic_net", Xtr, ytr, Xte, alpha=alpha, l1_ratio=r)
    np.testing.assert_allclose(f["coef_standardised"], bz, rtol=0, atol=1e-8)
    g = Z.T @ (yz - Z @ f["coef_standardised"]) / n - alpha * (1 - r) * f["coef_standardised"]
    nz = f["coef_standardised"] != 0
    assert (np.abs(g) <= alpha * r + 1e-7).all()
    np.testing.assert_allclose(g[nz], alpha * r * np.sign(f["coef_standardised"][nz]), atol=1e-7)
    # P009 eq. (3), naive criterion |y - Xb|^2 + l2 |b|^2 + l1 |b|_1 on a UNIT-NORM design X = Z / sqrt(n):
    # l2 = alpha (1 - r), l1 = 2 sqrt(n) alpha r, beta = sqrt(n) b.  Own coordinate descent on that criterion.
    Xn = Z / math.sqrt(n)
    l2, l1 = alpha * (1 - r), 2.0 * math.sqrt(n) * alpha * r
    G, cvec = Xn.T @ Xn, Xn.T @ yz
    beta = np.zeros(5)
    for _ in range(20000):
        old = beta.copy()
        for j in range(5):
            beta[j] = _soft(2.0 * (cvec[j] - G[j] @ beta + G[j, j] * beta[j]), l1) / (2.0 * (G[j, j] + l2))
        if np.abs(beta - old).max() < 1e-15:
            break
    np.testing.assert_allclose(f["coef_standardised"] * math.sqrt(n), beta, atol=1e-7)


def test_U4_elastic_net_is_the_naive_form_and_the_papers_corrected_estimate_differs_by_exactly_one_plus_lambda2():
    """PIN of a variant that was UNDECLARED at revision 1 (Low labelling finding, spec E7). Engine alpha = 0.05, l1_ratio = 0.5 -> P009 lambda_2 = alpha (1 - r) = 0.025 on the
    unit-norm scale, so eq. (12) corrected = 1.025 x naive.  At an exactly orthogonal design the corrected estimate is
    plain soft-thresholding at alpha*r (P009 p. 308: the 1 + lambda_2 scale removes the double shrinkage) and the engine's
    naive estimate is that divided by 1 + alpha (1 - r).

    T-019 (D3) DECLARED the variant: the text half of this pin is inverted (absence -> presence) in the body; all the
    numeric assertions above and below it are unchanged."""
    n = 400
    Z = _orth(n, 5, 3)
    yz0 = Z @ np.array([0.5, 0.1, 0.0, -0.3, 0.02]) + np.random.default_rng(5).normal(0, 1, n)
    yz = (yz0 - yz0.mean()) / yz0.std()
    rho = Z.T @ yz / n
    X, ytr = Z * 0.02 + 1.0, yz * 0.05 + 0.3
    for alpha, r in ((0.05, 0.5), (0.4, 0.5), (0.4, 0.25)):
        lam2 = alpha * (1 - r)
        f = R.fit_model("elastic_net", X, ytr, X[:3], alpha=alpha, l1_ratio=r)
        corrected = _soft(rho, alpha * r)                                  # = (1 + lam2) x naive at orthogonality
        np.testing.assert_allclose(f["coef_standardised"], corrected / (1.0 + lam2), atol=1e-8)       # naive
        nz = corrected != 0
        assert nz.any()
        np.testing.assert_allclose(f["coef_standardised"][nz] * (1.0 + lam2), corrected[nz], rtol=1e-8)
        assert not np.allclose(f["coef_standardised"][nz], corrected[nz], rtol=1e-3)    # the engine is NOT the corrected one
    # T-019 (D3) inverted this disclosure pin: the engine text must now NAME the naive / corrected distinction and the
    # paper. The numeric half above is unchanged; only the text assertion changed, from absence to presence.
    text = (R.__doc__ + R.SPEC.summary + " ".join(R.SPEC.limitations) + str(R.SPEC.purpose)).lower()
    assert "naive elastic net" in text and "zou" in text and "hastie" in text
    assert "(1 + lambda_2)" in text and "corrected" in text
    note = R.fit_model("elastic_net", X, ytr, X[:3], alpha=0.05, l1_ratio=0.5)["note"].lower()
    assert "naive" in note and "(1 + lambda_2)" in note
    # measured size on the model's own output (default alpha / l1_ratio, the design above): see VERIFIER_LOG.md
    Xd, yd = _design()
    f = R.fit_model("elastic_net", Xd[:300], yd[:300], Xd[300:], alpha=0.05, l1_ratio=0.5)
    mu, sd, my, sy, Zd, yzd = _std(Xd[:300], yd[:300])
    corr_pred = my + sy * ((Xd[300:] - mu) / sd) @ (f["coef_standardised"] * 1.025)
    ic_gap = abs(_own_spearman(yd[300:], f["pred"]) - _own_spearman(yd[300:], corr_pred))
    assert ic_gap == 0.0                                                  # a positive rescale of z'b never changes ranks
    mae_rel = abs(np.abs(yd[300:] - f["pred"]).mean() / np.abs(yd[300:] - corr_pred).mean() - 1.0)
    assert 0.0 < mae_rel < 0.05                                           # small and bounded at the default strengths


def test_U4_the_alpha_parameters_of_ridge_and_elastic_net_are_not_the_same_scale_so_l1_ratio_zero_is_ridge_only_at_n_alpha():
    """Ridge(alpha) minimises |y-Zb|^2 + alpha|b|^2 while ElasticNet minimises (1/2n)|y-Zb|^2 + 0.5 alpha (1-r)|b|^2,
    i.e. at r = 0 ridge with alpha_ridge = n * alpha. At revision 1 ParamSpec said only 'l1_ratio: 1 = lasso, 0 = ridge';
    T-019 (D5) changed the help to state this scaling (the wording is pinned in the disclosure suite), so this docstring
    now quotes the corrected help. The numeric assertions are unchanged."""
    X, y = _design()
    Xtr, ytr, Xte = X[:300], y[:300], X[300:]
    mu, sd, my, sy, Z, yz = _std(Xtr, ytr)
    n, a = len(ytr), 0.3
    en0 = R.fit_model("elastic_net", Xtr, ytr, Xte, alpha=a, l1_ratio=0.0)
    np.testing.assert_allclose(en0["coef_standardised"], np.linalg.solve(Z.T @ Z + n * a * np.eye(5), Z.T @ yz), atol=1e-8)
    rid = R.fit_model("ridge", Xtr, ytr, Xte, alpha=a)
    assert np.abs(en0["coef_standardised"] - rid["coef_standardised"]).max() > 0.05      # same alpha, different shrinkage
    rid_n = R.fit_model("ridge", Xtr, ytr, Xte, alpha=n * a)
    np.testing.assert_allclose(en0["coef_standardised"], rid_n["coef_standardised"], atol=1e-8)


def test_U4_a_constant_training_column_gets_zero_penalised_coefficient_and_scaler_scale_one():
    X, y = _design()
    Xc = np.column_stack([X, np.full(len(X), 5.0)])
    for mid, kw in (("ridge", {"alpha": 5.0}), ("lasso", {"alpha": 0.01}), ("elastic_net", {"alpha": 0.05, "l1_ratio": 0.4})):
        f = R.fit_model(mid, Xc[:300], y[:300], Xc[300:], **kw)
        g = R.fit_model(mid, X[:300], y[:300], X[300:], **kw)
        assert f["constant_in_train"].tolist() == [False] * 5 + [True] and f["scaler_scale"][5] == 1.0
        assert f["coef"][5] == 0.0
        np.testing.assert_allclose(f["coef"][:5], g["coef"], atol=1e-9)
        np.testing.assert_allclose(f["pred"], g["pred"], atol=1e-9)


# ==================================================================================================== U5
def test_U5_the_scaler_is_computed_from_training_rows_only_for_every_linear_model():
    X, y = _design()
    Xtr, ytr, Xte = X[:300], y[:300], X[300:]
    Xte2 = Xte * 40.0 + 1e3
    for mid, kw in (("ols", {}), ("ridge", {"alpha": 5.0}), ("lasso", {"alpha": 0.01}), ("elastic_net", {})):
        a = R.fit_model(mid, Xtr, ytr, Xte, **kw)
        b = R.fit_model(mid, Xtr, ytr, Xte2, **kw)
        np.testing.assert_array_equal(a["scaler_mean"], Xtr.mean(axis=0))                # own mean, exact
        np.testing.assert_allclose(a["scaler_scale"], Xtr.std(axis=0, ddof=0), rtol=1e-14)
        for key in ("scaler_mean", "scaler_scale", "coef", "intercept", "coef_standardised"):
            np.testing.assert_array_equal(a[key], b[key])                                # test rows move nothing fitted
        assert not np.array_equal(a["pred"], b["pred"])
    assert not np.allclose(X.mean(axis=0), Xtr.mean(axis=0), rtol=1e-6)                 # a full-sample scaler would differ


def test_U5_alpha_is_independent_of_the_return_scale_of_target_and_features():
    """Docstring claim: standardising features AND target with training statistics makes alpha scale-free."""
    X, y = _design()
    s = np.array([1.0, 1e-3, 40.0, 1e3, 0.5])
    for mid, kw, tol in (("ridge", {"alpha": 5.0}, 1e-9), ("lasso", {"alpha": 0.01}, 1e-8),
                         ("elastic_net", {"alpha": 0.05, "l1_ratio": 0.5}, 1e-8)):
        a = R.fit_model(mid, X[:300], y[:300], X[300:], **kw)
        b = R.fit_model(mid, X[:300] * s, y[:300] * 1000.0, X[300:] * s, **kw)
        np.testing.assert_allclose(a["coef_standardised"], b["coef_standardised"], atol=tol)
        np.testing.assert_allclose(a["pred"] * 1000.0, b["pred"], rtol=1e-7, atol=1e-7)


# ==================================================================================================== U6: E8
def test_U6_metrics_equal_own_formulas_for_every_model_including_ties_and_zero_forecasts():
    h = 5
    panel = _panel(12, T=520, n_assets=4, signal=0.45)
    models = ["baseline_zero", "baseline_mean", "baseline_previous", "ols", "ridge", "lasso", "elastic_net"]
    p = _params(horizon=h, models=models, alpha=0.05, train_fraction=0.6, n_boot=200)
    res = R.run(panel, p, 0, None)
    pred, met = res.artifacts["predictions"], res.artifacts["metrics"].set_index("model")
    y = pred["actual"].to_numpy()
    nrow = len(y)
    names, Fr, yr, prr, pos = _hand_rows(panel, h, LAGS, VW, MW)
    k = int(len(pos) * 0.6)
    np.testing.assert_allclose(y, yr[k:], rtol=1e-12, atol=1e-14)
    np.testing.assert_allclose(pred["baseline_previous"].to_numpy(), prr[k:], rtol=1e-12, atol=1e-14)     # E8 baseline definition
    np.testing.assert_array_equal(pred["baseline_zero"].to_numpy(), np.zeros(nrow))
    zero_mae = float(np.abs(y).mean())
    for m in models:
        pm = pred[m].to_numpy()
        r2, mae, hit, hn = _own_metrics(y, pm)
        ic = _own_spearman(y, pm)
        row = met.loc[m]
        assert row["n_rows"] == nrow
        if math.isnan(ic):
            assert math.isnan(row["ic"])
        else:
            assert row["ic"] == pytest.approx(ic, abs=1e-12)
        assert row["oos_r2"] == pytest.approx(r2, abs=1e-12) and row["mae"] == pytest.approx(mae, rel=1e-12)
        if hn:
            assert row["hit_rate"] == pytest.approx(hit, abs=1e-12)
        else:
            assert math.isnan(row["hit_rate"])
        assert row["n_hit_scored"] == hn
        assert row["mae_diff_vs_zero"] == pytest.approx(mae - zero_mae, abs=1e-14)
        assert row["beats_baseline_zero"] == (mae - zero_mae < 0)
        if not math.isnan(ic):
            se = math.sqrt(max(0.0, 1 - ic ** 2) / (nrow - 1))
            assert row["ic_iid_se"] == pytest.approx(se, rel=1e-12)
            assert row["ic_iid_low"] == pytest.approx(ic - Z975 * se, abs=1e-6) and row["ic_iid_high"] == pytest.approx(ic + Z975 * se, abs=1e-6)
    assert np.isnan(met.loc["baseline_zero", "ic"]) and np.isnan(met.loc["baseline_mean", "ic"])   # constants: undefined
    assert np.isnan(met.loc["baseline_zero", "hit_rate"]) and met.loc["baseline_zero", "n_hit_scored"] == 0
    # baseline_mean R2 closed form: -(n (ybar_test - m)^2) / SST (negative whenever the train mean differs)
    m_tr = float(pred["baseline_mean"].iloc[0])
    assert met.loc["baseline_mean", "oos_r2"] == pytest.approx(-nrow * (y.mean() - m_tr) ** 2 / float(((y - y.mean()) ** 2).sum()), abs=1e-12)
    # the error differential rows are own MAE differences
    ed = res.artifacts["error_differential"]
    for _, r_ in ed.iterrows():
        d = _own_metrics(y, pred[r_["model"]].to_numpy())[1] - _own_metrics(y, pred[r_["baseline"]].to_numpy())[1]
        assert r_["mean_abs_error_diff"] == pytest.approx(d, abs=1e-14)
    assert len(ed) == 4 * 3


def test_U6_spearman_with_ties_matches_average_rank_pearson():
    rng = np.random.default_rng(3)
    a = rng.integers(0, 6, 80).astype(float)
    b = a * 0.5 + rng.integers(0, 6, 80)
    assert R._spearman(a, b) == pytest.approx(_own_spearman(a, b), abs=1e-12)
    assert math.isnan(R._spearman(np.ones(10), rng.normal(size=10)))
    # hit rate excludes zero forecasts and zero outcomes; R2 around the test mean (negative is allowed)
    assert R._hit_rate(np.array([1.0, -1.0, 0.0, 2.0]), np.array([1.0, 1.0, 1.0, 0.0])) == (0.5, 2)
    assert R._r2(np.array([1.0, 2.0, 3.0]), np.array([3.0, 2.0, 1.0])) == pytest.approx(1.0 - 8.0 / 2.0)


def test_U6_selection_pin_headline_best_figures_are_chosen_on_the_test_window_they_are_scored_on():
    """PIN (revision 1, Medium reporting finding, no xfail): best_model is the candidate with the highest TEST-window IC,
    baseline_model the baseline with the highest one, and oos_ic / oos_r2 / best_ic_ci_* are that winner's figures on the
    same window, with no selection adjustment. beats_baseline_ic_ci = (lower bound of the winner-minus-baseline IC interval > 0).

    T-019 (D1) inverted the disclosure half: the selection must now be DISCLOSED in the module docstring and in a summary
    key. The numeric assertions above are unchanged."""
    panel = _panel(14, T=520, n_assets=4, signal=0.3)
    models = ["baseline_zero", "baseline_previous", "ols", "ridge", "lasso", "elastic_net"]
    res = R.run(panel, _params(horizon=5, models=models, alpha=0.05), 0, None)
    met = res.artifacts["metrics"].set_index("model")
    cand = met.loc[["ols", "ridge", "lasso", "elastic_net"], "ic"]
    best = cand.idxmax()
    assert res.summary["best_model"] == best
    assert res.summary["oos_ic"] == met.loc[best, "ic"] == res.summary["best_ic"]
    assert res.summary["oos_r2"] == met.loc[best, "oos_r2"]
    assert res.summary["best_ic_ci_low"] == met.loc[best, "ic_ci_low"]
    assert res.summary["baseline_model"] == "baseline_previous"      # the only baseline with a defined IC
    assert res.summary["beats_baseline_ic_ci"] == (res.summary["ic_diff_ci_low"] > 0)
    # T-019 (D1): presence, not absence - the selection is now disclosed (the exact wording is pinned in the
    # disclosure suite); the figures above are untouched.
    assert "selection" in R.__doc__.lower() and "not adjusted" in R.__doc__.lower()
    assert "headline_selection" in res.summary
    assert "not adjusted" in str(res.summary["headline_selection"]).lower()


# ==================================================================================================== E9
def test_E9_the_ic_and_error_differential_intervals_are_percentiles_of_own_statistics_on_the_resampled_rows():
    h = 5
    panel = _panel(13, T=520, n_assets=4, signal=0.45)
    p = _params(horizon=h, models=["baseline_zero", "baseline_previous", "ols"], n_boot=200, block_len=15)
    res = R.run(panel, p, 7, None)
    pred, met = res.artifacts["predictions"], res.artifacts["metrics"].set_index("model")
    y = pred["actual"].to_numpy()
    idx = block_bootstrap_indices(len(y), 15, 200, "stationary", 7)
    for m in ("baseline_previous", "ols"):
        pm = pred[m].to_numpy()
        ics = np.array([_own_spearman(y[i], pm[i]) for i in idx])
        assert met.loc[m, "ic_ci_low"] == pytest.approx(np.quantile(ics, 0.025), abs=1e-12)
        assert met.loc[m, "ic_ci_high"] == pytest.approx(np.quantile(ics, 0.975), abs=1e-12)
    ed = res.artifacts["error_differential"].set_index(["model", "baseline"])
    mae = lambda yy, pp: float(np.abs(yy - pp).mean())     # noqa: E731
    d = np.array([mae(y[i], pred["ols"].to_numpy()[i]) - mae(y[i], pred["baseline_zero"].to_numpy()[i]) for i in idx])
    assert ed.loc[("ols", "baseline_zero"), "ci_low"] == pytest.approx(np.quantile(d, 0.025), abs=1e-14)
    assert ed.loc[("ols", "baseline_zero"), "ci_high"] == pytest.approx(np.quantile(d, 0.975), abs=1e-14)
    assert res.summary["bootstrap_seed"] == 7 and "stationary" in res.summary["bootstrap"]


def test_E9_the_resampler_is_the_stationary_bootstrap_of_politis_romano_with_mean_block_length_block_len():
    """Scheme actually used: geometric block lengths with mean block_len, wrap-around (stationary bootstrap, P&R 1994),
    NOT a Kuensch moving-block bootstrap. Checks: every row is a valid index, a new block starts with probability
    1/L (so a 'break' index[t] != index[t-1] + 1 mod n has probability (1/L)(1 - 1/n)), within 5 binomial s.e."""
    n, L, B = 300, 20, 2000
    idx = block_bootstrap_indices(n, L, B, "stationary", 5)
    assert idx.shape == (B, n) and idx.min() >= 0 and idx.max() < n
    brk = (idx[:, 1:] != (idx[:, :-1] + 1) % n)
    pb = (1.0 / L) * (1.0 - 1.0 / n)
    se = math.sqrt(pb * (1 - pb) / brk.size)
    assert abs(brk.mean() - pb) < 5 * se
    assert abs(np.bincount(idx[:, 0], minlength=n).std() / np.sqrt(B / n) - 1.0) < 0.2          # block starts uniform-ish


# ==================================================================================================== U7: calibration
# SCOPE: only baseline_previous at h = 20 (n_boot 200, not the default h = 5 / 1000) and the classical OLS slope were calibrated; no
# fitted model's IC interval, no error-differential interval. Whether these criteria pre-date the first run cannot be shown from history.
# STATISTICAL CALIBRATION (reported separately). Criteria declared BEFORE the first run of this file:
#   (a) null IC, h = 20 overlapping targets from iid returns (T = 540, train 0.6, block_len 20, n_boot 200), model
#       baseline_previous (trailing 20-session return, true IC with the forward return = 0), 200 replications, seeds
#       1000..1199, coverage of 0 by the nominal-95 interval:
#         PASS iff coverage(iid interval) < 0.60  AND  coverage(block interval) - coverage(iid interval) >= 0.20.
#   (b) classical OLS slope interval, true slope 0, feature = 20-session cumulative log return, 300 replications
#       (seeds 5000..5299, 400 training rows, iid N(0, 0.01^2) returns):
#         overlapping 20-session target: PASS iff coverage < 0.70;   control, 1-session target: PASS iff 0.91 <= coverage <= 0.99.
# MC standard error of a coverage near 0.95 with 300 replications is 0.0126; no criterion is changed after running.
def test_U7a_iid_ic_interval_under_covers_and_block_interval_covers_better_with_overlapping_targets():
    p = _params(horizon=20, models=["baseline_previous"], n_boot=200, block_len=20, train_fraction=0.6)
    hit_iid = hit_blk = fin = 0
    reps = 200
    for i in range(reps):
        rng = np.random.default_rng(1000 + i)
        r = rng.normal(0.0, 0.01, 539)
        c = 100.0 * np.exp(np.r_[0.0, np.cumsum(np.log1p(r))])
        idx = pd.Index(sun_thu_sessions(date(2024, 1, 7), 540), name="session")
        panel = ResearchPanel("SYNTHETIC", pd.DataFrame({"TGT": c}, index=idx), pd.DataFrame(False, index=idx, columns=["TGT"]))
        row = R.run(panel, p, 0, None).artifacts["metrics"].set_index("model").loc["baseline_previous"]
        fin += 1
        hit_iid += bool(row["ic_iid_low"] <= 0.0 <= row["ic_iid_high"])
        hit_blk += bool(row["ic_ci_low"] <= 0.0 <= row["ic_ci_high"])
    cov_iid, cov_blk = hit_iid / reps, hit_blk / reps
    print(f"\nU7a coverage of true IC 0: iid {cov_iid:.3f}, block {cov_blk:.3f} ({reps} reps)")
    assert cov_iid < 0.60, cov_iid
    assert cov_blk - cov_iid >= 0.20, (cov_iid, cov_blk)


def _slope_coverage(h: int, reps: int, seed0: int):
    hit = 0
    for i in range(reps):
        rng = np.random.default_rng(seed0 + i)
        T = 400 + 20 + h + 1
        lr = rng.normal(0.0, 0.01, T)
        mom = pd.Series(lr).rolling(20).sum().to_numpy()
        fwd = pd.Series(lr).rolling(h).sum().shift(-h).to_numpy()
        ok = np.isfinite(mom) & np.isfinite(fwd)
        X, yv = mom[ok][:400, None], fwd[ok][:400]
        f = R.fit_model("ols", X, yv, X[:3])
        b, s = float(f["coef"][0]), float(f["std_error"][0])
        hit += bool(abs(b) <= Z975 * s)
    return hit / reps


def test_U7b_classical_ols_slope_interval_under_covers_with_overlapping_targets_and_a_h1_control_is_near_nominal():
    cov_over = _slope_coverage(20, 300, 5000)
    cov_ctrl = _slope_coverage(1, 300, 6000)
    print(f"\nU7b coverage of true slope 0: overlapping h=20 {cov_over:.3f}; control h=1 {cov_ctrl:.3f}")
    assert cov_over < 0.70, cov_over
    assert 0.91 <= cov_ctrl <= 0.99, cov_ctrl
