"""T-032 independent leakage / evaluation-integrity verification of the ML workbench (DR-010):
``egxlab.research.ml.{dataset,models,workbench,tuning}`` (artifact tags ``ml-dataset/1``, ``ml-models/1``, ``ml-run/1``,
``ml-tuning/1``).

Synthetic panels built in this file only (AR(1) return generators with a planted, sign-flipped or absent signal), loaded
into an isolated DEMO home through ``marketdata.put_bars``. Every expected value comes from index geometry written in
this file (the panel's own availability map, fold blocks cut from the DR-010 section 5 text, a plain-loop feature
implementation), from invariances (label flips, future-bar perturbation) or from byte equality between runs. No
expected value is taken from engine output. Nothing here is EGX data, calibration or investment validation.

Source pins (paper layer; only what a paper defines is pinned)
  P053 Gu, Kelly, Xiu, "Empirical Asset Pricing via Machine Learning", NBER w25398 (2019 revision),
       SHA-256 cf4ebd0a103c7714235c8e464e060c96f9f7332c4e82b2219f2560767d928c66 (equals PDF_HASHES.sha256).
       Section 2.1 (PDF p. 10-11): three disjoint time periods that keep the temporal ordering (training, validation,
       testing); tuning parameters are chosen on the validation sample from a model estimated on the training sample
       alone; the testing sample is "used for neither estimation nor tuning". Footnote 32 / Appendix D (PDF p. 26, 65):
       no cross-validation, to keep temporal order; fixed / rolling / recursive refitting schemes.
       Mapping used here: DR-010 research folds play the role of validation (tuning and all research scores), the
       declared holdout plays the role of the testing sample. P053 does NOT define: the expanding block folds, the
       base-rate benchmark, Brier / AUC / ECE, the label-availability purge, the single-fit-per-fold rule (AQR
       conventions of DR-010). P053 Algorithm 3 (PDF p. 62) describes a random forest on bootstrap samples with a
       sqrt(P) feature subsample; scikit-learn's forest is used as an approved library model, not claimed equal to it.
  P007 ridge, P008 lasso, P009 elastic net: NOT used and NOT claimed (the catalogue has base_rate, random_forest,
       lightgbm only; no regularised linear model exists in the workbench).

Claim -> test map (spec items of docs/tasks/T-032-ml-workbench-independent-verification.md)
  1  chronological splits, purge, embargo, maturity
       test_1a_*  every fold's training set and test set equal an own geometric derivation (uniform and ragged lags)
       test_1b_*  planted mutations: future rows in training, immature labels, holdout-spilling test rows are caught
       test_1c_*  purge counts; label may end exactly at the first test session; no embargo exists (B-3 disclosure)
       test_1d_*  holdout fold: trains on known labels before the holdout, scores every holdout row once
  2  preprocessing fitted on training only
       test_2a_*  no scaler / imputer / winsoriser / selector in the pipeline (NOT APPLICABLE), invariance of every
                  fold's predictions to test-window labels and to other test rows; sensitivity; planted mutants
  3  feature/target alignment
       test_3a_*  own plain-loop features and times; future-bar perturbation invariance; shifted-feature leak
                  detector and what the evaluation does with a leaky dataset
       test_3b_*  invalid price (infinity) must not produce a label (DEFECT-1, strict xfail)
  4  tuning vs final evaluation, holdout access
       test_4a_*  research scores are blind to holdout bars; tuning never looks; explicit holdout look is recorded
       test_4b_*  planted mutants: ignoring the label cut-off, tuning that examines the holdout
       test_4c_*  regime flip: the research-vs-holdout gap is BUILT IN by the flip (not evidence of selection optimism;
                  magnitude of selection optimism NOT TESTED); only the presence of the SELECTION BIAS note is supported
       test_4d_*  overlapping datasets (DEFECT-3, MEDIUM): per-dataset look counts hide a spent holdout (strict xfail)
  5  baseline construction (same rows, training-only rate) plus ONE positive control at a strong signal chosen after
     seeing results (AR 0.85; thresholds not in pre-registration b81f5e8): not a power or sensitivity claim
  F3 test_1e_*  feature-availability half of the maturity rule (stray delayed bar; mutant dropping `ft <= cutoff`)
  F2 test_3b_*  invalid price / volume (DEFECT-1: +inf close and +inf volume; reachable via direct put_bars / build_rows
                only: the CSV import rejects non-finite values and DEMO data is finite)
  6  seeds: identical bytes for identical seeds, recorded different seeds, planted ignore-seed mutant
  7  refusals and invalid input
  8  identity: four tags, config in the record, reopening reproduces the stored predictions
  9  labels: no unsupported performance wording; calibration disclosure (DEFECT-2, strict xfail)

Defects follow the T-004 convention: a strict ``xfail`` asserting the CORRECT behaviour.
"""
from __future__ import annotations

import inspect
import math
import re
import socket
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab import marketdata as md
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.research.ml import dataset as D
from egxlab.research.ml import models as M
from egxlab.research.ml import tuning as TU
from egxlab.research.ml import workbench as W

UTC = timezone.utc
H = 5
LOOK = 20
RF = {"n_estimators": 30, "max_depth": 3, "min_samples_leaf": 20, "seed": 11}
BASE = date(2024, 1, 1)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    real = socket.socket.connect

    def guard(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"unexpected network connection to {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", guard)


# ================================================================================================ own panel
@dataclass
class Panel:
    n_sec: int
    n_sess: int
    cal: list
    close: np.ndarray            # [n_sess, n_sec] rounded to 6 places (what is stored)
    avail: dict                  # (sec index, session index) -> aware UTC datetime when that bar became known


def make_panel(n_sec=10, n_sess=260, seed=1, ar=0.85, flip_at=None, vol=0.01, lag=None, stray=None, alt_after=None,
               alt_seed=99) -> Panel:
    """AR(1) log returns r_t = a_t r_{t-1} + vol * eps_t, a_t = ar (or -ar from ``flip_at``). Bars known at 13:00 UTC
    of their session plus a per-security lag (days); ``stray`` {(sec, i): extra days} delays single bars; from
    ``alt_after`` the shocks come from another seed (so every earlier bar is unchanged)."""
    rng = np.random.default_rng(seed)
    eps = rng.normal(size=(n_sess, n_sec))
    if alt_after is not None:
        eps[alt_after:] = np.random.default_rng(alt_seed).normal(size=(n_sess, n_sec))[alt_after:]
    r = np.zeros((n_sess, n_sec))
    for t in range(1, n_sess):
        a = ar if (flip_at is None or t < flip_at) else -ar
        r[t] = a * r[t - 1] + vol * eps[t]
    close = np.round(10.0 * np.exp(np.cumsum(r, axis=0)), 6)
    cal = [BASE + timedelta(days=i) for i in range(n_sess)]
    lag = lag or [0] * n_sec
    stray = stray or {}
    avail = {(s, i): datetime(cal[i].year, cal[i].month, cal[i].day, 13, tzinfo=UTC)
             + timedelta(days=lag[s] + stray.get((s, i), 0)) for s in range(n_sec) for i in range(n_sess)}
    return Panel(n_sec, n_sess, cal, close, avail)


def sec_id(s: int) -> str:
    return f"S{s:02d}"


def load_panel(tmp: Path, p: Panel):
    """A DEMO home holding the panel's bars; one put_bars call per (session, availability time)."""
    st = load_settings(None, home=tmp, mode="demo")
    with Store.open(st.db_path) as s:
        for i in range(p.n_sess):
            groups: dict = {}
            for sc in range(p.n_sec):
                groups.setdefault(p.avail[(sc, i)], []).append(sc)
            for k, (when, secs) in enumerate(sorted(groups.items())):
                obs = C.SourceObservation(observation_id=f"obs_t032_{i}_{k}", origin=C.Origin.DEMO, source_id="demo:t032",
                                          source_identity="T-032 planted panel", fetched_at=when, content_hash="x",
                                          parser_version="t032")
                bars = [md.Bar(sec_id(sc), p.cal[i], None, None, None, Decimal(str(p.close[i, sc])), Decimal(1000 + 7 * sc))
                        for sc in secs]
                md.put_bars(s, bars, obs, available_at=when)
    return st


def build(tmp: Path, panel: Panel, *, frac=0.2, h=H):
    st = load_panel(tmp, panel)
    with Store.open(st.db_path) as s:
        ds, _ = W.build_dataset(s, tmp, "demo", horizon=h, holdout_fraction=frac)
        rows = W.load_rows(tmp, "demo", ds)
    return st, ds, rows


@pytest.fixture(scope="module")
def sig(tmp_path_factory):
    p = make_panel()
    return (p, *build(tmp_path_factory.mktemp("sig"), p))


@pytest.fixture(scope="module")
def ragged(tmp_path_factory):
    """Per-security lags and stray late bars: label and feature times differ across securities and sessions."""
    p = make_panel(n_sec=8, n_sess=240, seed=4, lag=[0, 1, 3, 0, 2, 4, 1, 0],
                   stray={(2, 90): 6, (5, 130): 9, (1, 150): 4, (6, 60): 12})
    return (p, *build(tmp_path_factory.mktemp("rag"), p))


def spec_for(ds, rows, model="random_forest", params=RF, n_folds=4, min_train=50, holdout=False):
    return W.run_spec(ds, rows, model_id=model, params=params if model != "base_rate" else None, n_folds=n_folds,
                      min_train_rows=min_train, examine_holdout=holdout)


# ============================================================================================ own geometry
def feat_known(p: Panel, sc: int, i: int) -> datetime:
    return max(p.avail[(sc, k)] for k in range(i - LOOK, i + 1))


def lab_known(p: Panel, sc: int, i: int, h: int = H) -> datetime:
    return max(p.avail[(sc, k)] for k in range(i, i + h + 1))


def own_plan(p: Panel, frac: float, n_folds: int, h: int = H):
    """DR-010 section 3.1/5 re-derived from the text: labelled rows are idx LOOK..n-1-h; the holdout starts at the
    labelled session at position int(n_lab*(1-frac)); research sessions before it are cut into n_folds+1 blocks."""
    lab = list(range(LOOK, p.n_sess - h))
    hold = lab[int(len(lab) * (1 - frac))]
    res = [i for i in lab if i < hold]
    k = n_folds + 1
    folds = [(res[len(res) * f // k], res[len(res) * (f + 1) // k - 1]) for f in range(1, k)]
    return lab, hold, folds


def own_sets(p: Panel, lo: int, hi: int, hold: int | None, n_last: int, h: int = H):
    """Expected (cutoff, training set, scored test set) of a window with test sessions lo..hi (indices)."""
    cutoff = min(feat_known(p, sc, lo) for sc in range(p.n_sec))
    train = {(sc, i) for sc in range(p.n_sec) for i in range(LOOK, lo)
             if i + h <= n_last and lab_known(p, sc, i, h) <= cutoff and feat_known(p, sc, i) <= cutoff}
    test = {(sc, i) for sc in range(p.n_sec) for i in range(lo, hi + 1)
            if i + h <= n_last and (hold is None or i + h < hold)}
    return cutoff, train, test


class Spy:
    """Records every fit_predict call (model and baseline) so the training / scoring rows can be audited."""

    def __init__(self, monkeypatch):
        self.calls = []
        real = M.fit_predict

        def spy(model_id, params, X_train, y_train, X_test):
            self.calls.append((model_id, np.array(X_train), np.array(y_train), np.array(X_test)))
            return real(model_id, params, X_train, y_train, X_test)
        monkeypatch.setattr(M, "fit_predict", spy)


def audit(p: Panel, ds, rows, folds, calls, h: int = H):
    """Violations of the spec found by re-deriving each evaluated window from the panel geometry and comparing it
    with the rows the models were actually fitted on and scored (matched by their exact feature vectors)."""
    lab = rows[rows["label_status"] == D.LABELLED]
    key = {tuple(r): (sec, s) for r, sec, s in zip(lab[W.FEATURE_COLS].to_numpy(float).tolist(), lab["security_id"], lab["session"])}
    idx = {d: i for i, d in enumerate(p.cal)}
    n_last = p.n_sess - 1
    hold = idx[ds.holdout_start]
    bad = []
    evaluated = [f for f in folds if not f["skipped"]]
    if len(calls) != 2 * len(evaluated):
        return [f"{len(calls)} fit calls for {len(evaluated)} evaluated windows"]
    for n, f in enumerate(evaluated):
        (mid, Xtr, ytr, Xte), (bid, Xtr_b, ytr_b, Xte_b) = calls[2 * n], calls[2 * n + 1]
        lo, hi = idx[date.fromisoformat(f["test_start"])], idx[date.fromisoformat(f["test_end"])]
        cutoff, train, test = own_sets(p, lo, hi, hold if f["set"] == "fold" else None, n_last, h)
        got_tr = {(int(key[tuple(r)][0][1:]), idx[key[tuple(r)][1]]) for r in Xtr.tolist()}
        got_te = {(int(key[tuple(r)][0][1:]), idx[key[tuple(r)][1]]) for r in Xte.tolist()}
        tag = f"{f['set']} {f['fold']}"
        if datetime.fromisoformat(f["train_cutoff"]) != cutoff:
            bad.append(f"{tag}: cutoff {f['train_cutoff']} != own {cutoff.isoformat()}")
        if got_tr != train:
            bad.append(f"{tag}: training set differs from own derivation (extra {len(got_tr - train)}, "
                       f"missing {len(train - got_tr)})")
        if got_te != test:
            bad.append(f"{tag}: scored rows differ from own derivation (extra {len(got_te - test)}, "
                       f"missing {len(test - got_te)})")
        if any(i >= lo for _, i in got_tr):
            bad.append(f"{tag}: a training row is not before the test window")
        if any(i + h > lo for _, i in got_tr):
            bad.append(f"{tag}: a training label ends after the first test session")
        if not (np.array_equal(Xtr, Xtr_b) and np.array_equal(ytr, ytr_b) and np.array_equal(Xte, Xte_b)):
            bad.append(f"{tag}: baseline and model were not given identical rows")
    return bad


# ============================================================================================== item 1
@pytest.mark.parametrize("which", ["sig", "ragged"])
def test_1a_every_fold_trains_and_scores_exactly_the_rows_the_geometry_allows(which, request, monkeypatch):
    p, st, ds, rows = request.getfixturevalue(which)
    spec = spec_for(ds, rows)
    spy = Spy(monkeypatch)
    folds, summary, pred = W._evaluate(rows, spec)
    lab, hold, own_folds = own_plan(p, 0.2, 4)
    assert ds.holdout_start == p.cal[hold]
    # fold boundaries: the engine's plan equals the plan cut from the DR-010 section 5 text
    assert [(date.fromisoformat(f["test_start"]), date.fromisoformat(f["test_end"])) for f in spec.folds] == \
        [(p.cal[a], p.cal[b]) for a, b in own_folds]
    assert [f for f in folds if f["skipped"]] == [] and len(spy.calls) == 8
    assert audit(p, ds, rows, folds, spy.calls) == []
    # sessions are chronological across the panel: no session is split between training and scoring
    for (_, Xtr, _, Xte) in spy.calls[::2]:
        lab_ = rows[rows["label_status"] == D.LABELLED]
        m = {tuple(r): s for r, s in zip(lab_[W.FEATURE_COLS].to_numpy(float).tolist(), lab_["session"])}
        tr_s, te_s = {m[tuple(r)] for r in Xtr.tolist()}, {m[tuple(r)] for r in Xte.tolist()}
        assert max(tr_s) < min(te_s) and not (tr_s & te_s)
    pred_sessions = pd.to_datetime(pred["session"]).dt.date
    assert (pd.to_datetime(pred["label_end"]).dt.date < ds.holdout_start).all() and (pred_sessions < ds.holdout_start).all()


def test_1a_ragged_availability_really_purges_more_than_the_uniform_rule(ragged):
    """The ragged panel is a real test of maturity: delayed bars make some rows unknown at a cutoff that the uniform
    'label_end <= first test session' rule would have kept."""
    p, st, ds, rows = ragged
    _, hold, own_folds = own_plan(p, 0.2, 4)
    extra = 0
    for lo, hi in own_folds:
        cutoff, train, _ = own_sets(p, lo, hi, hold, p.n_sess - 1)
        uniform = {(sc, i) for sc in range(p.n_sec) for i in range(LOOK, lo) if i + H <= lo}
        assert train <= uniform                       # never more than the date rule keeps
        extra += len(uniform - train)
    assert extra > 0                                   # non-vacuous: availability, not only dates, drives the purge


def _audit_with_window(monkeypatch, fix, window):
    p, st, ds, rows = fix
    spec = spec_for(ds, rows)
    spy = Spy(monkeypatch)
    monkeypatch.setattr(W, "_window", window)
    folds, _, _ = W._evaluate(rows, spec)
    return audit(p, ds, rows, folds, spy.calls)


def _mini_info(train, test, cutoff):
    return {"train_rows": len(train), "purged_rows": 0, "test_label_in_holdout_rows": 0, "test_rows": len(test),
            "test_unscored_rows": 0, "train_cutoff": cutoff.isoformat()}


def test_1b_planted_mutation_future_rows_in_training_is_caught(sig, monkeypatch):
    def leaky(lab, rows, cutoff, start, end, labels_before=None):
        train = lab[lab["session"] <= end]                      # the whole test block leaks into training
        test = lab[(lab["session"] >= start) & (lab["session"] <= end)]
        if labels_before is not None:
            test = test[[e < labels_before for e in test["label_end"]]]
        return train, test, _mini_info(train, test, cutoff)
    bad = _audit_with_window(monkeypatch, sig, leaky)
    assert any("training set differs" in b for b in bad) and any("not before the test window" in b for b in bad)


def test_1b_planted_mutation_immature_labels_in_training_are_caught(ragged, monkeypatch):
    def immature(lab, rows, cutoff, start, end, labels_before=None):
        train = lab[lab["session"] < start]                     # no 'known at the cutoff' filter
        test = lab[(lab["session"] >= start) & (lab["session"] <= end)]
        if labels_before is not None:
            test = test[[e < labels_before for e in test["label_end"]]]
        return train, test, _mini_info(train, test, cutoff)
    bad = _audit_with_window(monkeypatch, ragged, immature)
    assert any("training label ends after the first test session" in b for b in bad)


def test_1b_planted_mutation_test_rows_that_spend_holdout_outcomes_are_caught(sig, monkeypatch):
    real = W._window

    def spill(lab, rows, cutoff, start, end, labels_before=None):
        return real(lab, rows, cutoff, start, end, None)       # label cut-off ignored
    bad = _audit_with_window(monkeypatch, sig, spill)
    assert any("scored rows differ" in b for b in bad)


def test_1b_the_unmutated_engine_passes_the_same_audit(sig, monkeypatch):
    assert _audit_with_window(monkeypatch, sig, W._window) == []


def test_1e_feature_availability_maturity_is_exercised_and_a_mutant_dropping_it_is_caught(tmp_path, monkeypatch):
    """Review F3. A bar 17 sessions before a fold start is delayed 20 days, so rows after it have features known AFTER
    the cutoff while their labels are known BEFORE it. Only the `feature_available_at <= cutoff` half of the training
    rule removes them; a mutant keeping only the label-clock test must be caught by the audit."""
    base = make_panel(n_sec=6, n_sess=240, seed=12)
    _, hold, own_folds = own_plan(base, 0.2, 4)
    lo = own_folds[1][0]
    p = make_panel(n_sec=6, n_sess=240, seed=12, stray={(3, lo - 17): 20})
    assert np.array_equal(p.close, base.close)
    st, ds, rows = build(tmp_path, p)
    cutoff, train, _ = own_sets(p, lo, own_folds[1][1], hold, p.n_sess - 1)
    only_feature = [(sc, i) for sc in range(p.n_sec) for i in range(LOOK, lo - H + 1)
                    if lab_known(p, sc, i) <= cutoff < feat_known(p, sc, i)]
    assert len(only_feature) >= 10 and not set(only_feature) & train          # affected rows exist and are purged
    assert _audit_with_window(monkeypatch, (p, st, ds, rows), W._window) == []
    real = W._window

    def label_clock_only(lab, rows_, cut, start, end, labels_before=None):
        tr, te, info = real(lab, rows_, cut, start, end, labels_before)
        before = lab[lab["session"] < start]
        return before[[lt <= cut for lt in before["label_available_at"]]], te, info     # `ft <= cutoff` dropped
    bad = _audit_with_window(monkeypatch, (p, st, ds, rows), label_clock_only)
    assert any("training set differs" in b for b in bad)


def test_1c_purge_counts_and_the_boundary_label_that_ends_on_the_first_test_session(sig):
    """Purge is availability-based. Rows whose label ends AFTER the first test session are purged (h-1 sessions);
    the row whose label ends exactly ON it is kept. A closed-interval purge (label_end >= test_start) would also drop
    that session. Embargo is 0 and not a parameter. Owner decision B-3 (T-025) stays open: disclosed, not changed."""
    p, st, ds, rows = sig
    spec = spec_for(ds, rows)
    folds, _, _ = W._evaluate(rows, spec)
    _, hold, own_folds = own_plan(p, 0.2, 4)
    for f, (lo, hi) in zip(folds, own_folds):
        before = {(sc, i) for sc in range(p.n_sec) for i in range(LOOK, lo)}
        _, train, _ = own_sets(p, lo, hi, hold, p.n_sess - 1)
        assert f["train_rows"] == len(train) and f["purged_rows"] == len(before) - len(train)
        assert f["purged_rows"] == p.n_sec * (H - 1)                       # sessions lo-4 .. lo-1 for each security
        assert f["train_last_label_end"] == p.cal[lo].isoformat()           # label ends exactly at the test start
        on_boundary = [(sc, i) for sc, i in train if i + H == lo]
        assert len(on_boundary) == p.n_sec
        closed_interval_purge = {t for t in train if t[1] + H < lo}
        assert len(train) - len(closed_interval_purge) == p.n_sec           # the one-session difference, disclosed
    assert "embargo" not in inspect.signature(W.run).parameters and "embargo" not in inspect.signature(W.run_spec).parameters
    assert any("No embargo is added" in s for s in W.LIMITATIONS)
    assert any("one may end exactly at the first test session" in s for s in W.LIMITATIONS)


def test_1d_the_holdout_trains_on_known_labels_before_it_and_scores_every_holdout_row(sig, monkeypatch):
    p, st, ds, rows = sig
    spec = spec_for(ds, rows, holdout=True)
    spy = Spy(monkeypatch)
    folds, summary, pred = W._evaluate(rows, spec)
    lab, hold, _ = own_plan(p, 0.2, 4)
    assert audit(p, ds, rows, folds, spy.calls) == []
    h = [f for f in folds if f["set"] == "holdout"][0]
    cutoff, train, test = own_sets(p, hold, lab[-1], None, p.n_sess - 1)
    assert len(test) == len(lab) * 0 + p.n_sec * (lab[-1] - hold + 1) and h["test_rows"] == len(test)
    assert h["train_rows"] == len(train)
    assert (pred[pred["set"] == "holdout"]["label_end"].map(lambda d: d >= ds.holdout_start)).all()


# ============================================================================================== item 2
def test_2a_the_models_module_has_no_fitted_preprocessing(sig):
    """NOT APPLICABLE: scaling, imputation, winsorisation and feature selection do not exist in the pipeline, so there
    is nothing to fit on the wrong rows. The invariance tests below prove the consequence."""
    src = Path(M.__file__).read_text(encoding="utf-8").lower() + Path(W.__file__).read_text(encoding="utf-8").lower()
    for word in ("scaler", "standardscaler", "simpleimputer", "winsor", "selectkbest", "rfe(", "pca(", "quantile(",
                 "np.clip(x", "fillna", "interpolate"):
        assert word not in src, word


def _flip_labels(rows, mask):
    out = rows.copy()
    out[D.LABEL_ID] = pd.array([1 - int(v) if (m and v is not pd.NA) else v for v, m in zip(out[D.LABEL_ID], mask)], dtype="Int64")
    return out


def _fold_p(pred, k):
    q = pred[(pred["set"] == "fold") & (pred["fold"] == k)]
    return q.sort_values(["session", "security_id"])[["p_model", "p_baseline"]].to_numpy()


def test_2a_a_folds_predictions_ignore_every_label_at_or_after_its_test_window_and_depend_on_earlier_ones(sig):
    p, st, ds, rows = sig
    spec = spec_for(ds, rows)
    _, _, pred0 = W._evaluate(rows, spec)
    lab_mask = rows["label_status"] == D.LABELLED
    for k, f in enumerate(spec.folds, start=1):
        start = date.fromisoformat(str(f["test_start"]))
        later = lab_mask & (rows["session"] >= start)
        _, _, pred1 = W._evaluate(_flip_labels(rows, later), spec)
        assert np.array_equal(_fold_p(pred0, k), _fold_p(pred1, k)), f"fold {k} used a label from its test window"
        earlier = lab_mask & (rows["session"] < start - timedelta(days=2 * H))
        _, _, pred2 = W._evaluate(_flip_labels(rows, earlier), spec)
        assert not np.array_equal(_fold_p(pred0, k), _fold_p(pred2, k)), f"fold {k} ignores its training labels"


def test_2a_planted_mutation_a_test_row_inside_training_changes_predictions_and_is_caught(sig, monkeypatch):
    p, st, ds, rows = sig
    spec = spec_for(ds, rows)
    _, _, pred0 = W._evaluate(rows, spec)
    real = W._window

    def leaky(lab, rows_, cutoff, start, end, labels_before=None):
        train, test, info = real(lab, rows_, cutoff, start, end, labels_before)
        return pd.concat([train, test]), test, info                  # test rows (with their outcomes) join training
    monkeypatch.setattr(W, "_window", leaky)
    start = date.fromisoformat(str(spec.folds[0]["test_start"]))
    lab_mask = rows["label_status"] == D.LABELLED
    _, _, pred1 = W._evaluate(_flip_labels(rows, lab_mask & (rows["session"] >= start)), spec)
    assert not np.array_equal(_fold_p(pred0, 1), _fold_p(pred1, 1))        # the invariance above would fail


def test_2a_other_test_rows_never_shape_a_probe_rows_prediction(sig):
    p, st, ds, rows = sig
    spec = spec_for(ds, rows)
    _, _, base = W._evaluate(rows, spec)
    f = spec.folds[1]
    lo, hi = date.fromisoformat(str(f["test_start"])), date.fromisoformat(str(f["test_end"]))
    hit = (rows["session"] >= lo) & (rows["session"] <= hi)
    wild = rows.copy()
    idx = wild.index[hit][::2]
    wild.loc[idx, W.FEATURE_COLS] = wild.loc[idx, W.FEATURE_COLS].to_numpy() * 1e6      # outliers in half of the test rows
    _, _, alt = W._evaluate(wild, spec)
    keep = rows.loc[hit].index.difference(idx)
    key = lambda df: set(zip(df["security_id"], df["session"]))
    kk = key(rows.loc[keep])
    b = base[(base["fold"] == 2) & (base["set"] == "fold")]
    a = alt[(alt["fold"] == 2) & (alt["set"] == "fold")]
    b = b[[(s, d) in kk for s, d in zip(b["security_id"], b["session"])]].sort_values(["session", "security_id"])
    a = a[[(s, d) in kk for s, d in zip(a["security_id"], a["session"])]].sort_values(["session", "security_id"])
    assert len(b) > 100 and np.array_equal(b["p_model"].to_numpy(), a["p_model"].to_numpy())


def test_2a_planted_mutation_winsorising_on_all_rows_is_caught_by_the_same_probe(sig, monkeypatch):
    """A pipeline that clips features at the 5/95% quantiles of train+test rows (a classic leak) makes a test row's
    prediction depend on other test rows; the probe above would fail on it."""
    p, st, ds, rows = sig
    real = M.fit_predict

    def winsor_all(model_id, params, X_train, y_train, X_test):
        both = np.vstack([X_train, X_test])
        lo, hi = np.quantile(both, 0.05, axis=0), np.quantile(both, 0.95, axis=0)
        return real(model_id, params, np.clip(X_train, lo, hi), y_train, np.clip(X_test, lo, hi))
    monkeypatch.setattr(M, "fit_predict", winsor_all)
    spec = spec_for(ds, rows)
    f = spec.folds[1]
    lo, hi = date.fromisoformat(str(f["test_start"])), date.fromisoformat(str(f["test_end"]))
    hit = (rows["session"] >= lo) & (rows["session"] <= hi)
    wild = rows.copy()
    idx = wild.index[hit][::2]
    wild.loc[idx, W.FEATURE_COLS] = wild.loc[idx, W.FEATURE_COLS].to_numpy() * 1e6
    _, _, base = W._evaluate(rows, spec)
    _, _, alt = W._evaluate(wild, spec)
    keep = {(s, d) for s, d in zip(rows.loc[hit].index.difference(idx).map(lambda i: rows.at[i, "security_id"]),
                                   rows.loc[hit].index.difference(idx).map(lambda i: rows.at[i, "session"]))}
    sel = lambda df: df[(df["fold"] == 2) & (df["set"] == "fold") & np.array([(s, d) in keep for s, d in zip(df["security_id"], df["session"])])
                        ].sort_values(["session", "security_id"])["p_model"].to_numpy()
    assert not np.array_equal(sel(base), sel(alt))


# ============================================================================================== item 3
def own_features(close, vol, pos):
    """Plain-loop DR-010 section 3.1 features at calendar position ``pos`` for one security."""
    w = [close[k] for k in range(pos - 20, pos + 1)]
    lr = [math.log(w[k + 1] / w[k]) for k in range(20)]
    mu = sum(lr) / 20
    sd = math.sqrt(sum((x - mu) ** 2 for x in lr) / 19)
    vr = vol[pos] / (sum(vol[k] for k in range(pos - 20, pos)) / 20)
    return [w[20] / w[19] - 1, w[20] / w[15] - 1, w[20] / w[0] - 1, sd, vr]


def raw_bars(n=70, secs=("A", "B", "C"), seed=2, late_start=None, vol_noise=True):
    rng = np.random.default_rng(seed)
    cal = [BASE + timedelta(days=i) for i in range(n)]
    rows, cl, vo = [], {}, {}
    for sc in secs:
        px = 10.0
        for i, d in enumerate(cal):
            px *= float(np.exp(rng.normal(0, 0.02)))
            v = float(rng.uniform(500, 1500)) if vol_noise else 1000.0
            if late_start and sc in late_start and i < late_start[sc]:
                continue
            cl[(sc, i)], vo[(sc, i)] = px, v
            rows.append({"security_id": sc, "session": d, "close": px, "volume": v,
                         "available_at": datetime(d.year, d.month, d.day, 13, tzinfo=UTC).isoformat(),
                         "recorded_at": datetime(2026, 1, 1, tzinfo=UTC).isoformat()})
    return pd.DataFrame(rows), cal, cl, vo


def test_3a_features_labels_and_times_equal_a_plain_loop_implementation_on_a_ragged_calendar():
    df, cal, cl, vo = raw_bars(late_start={"C": 30})
    rows, excl = D.build_rows(df, [], horizon=3, knowledge="available")
    pos = {d: i for i, d in enumerate(cal)}
    assert excl["INSUFFICIENT_HISTORY"] > 0
    checked = 0
    for r in rows.itertuples():
        i, sc = pos[r.session], r.security_id
        series_c = {k: cl[(sc, k)] for k in range(len(cal)) if (sc, k) in cl}
        ok = all((sc, k) in cl for k in range(i - 20, i + 1))
        assert ok and i >= 20 and (sc != "C" or i >= 50)             # 20 own-calendar sessions of history, never bridged
        want = own_features([cl[(sc, k)] if (sc, k) in cl else float("nan") for k in range(len(cal))],
                            [vo.get((sc, k), float("nan")) for k in range(len(cal))], i)
        got = [getattr(r, c) for c in D.FEATURES]
        assert np.allclose(got, want, rtol=1e-12, atol=1e-14)
        assert r.feature_available_at == datetime(cal[i].year, cal[i].month, cal[i].day, 13, tzinfo=UTC)
        if r.label_status == D.LABELLED:
            assert r.label_end == cal[i + 3] and getattr(r, D.LABEL_ID) == int(cl[(sc, i + 3)] > cl[(sc, i)])
        else:
            assert r.label_status == D.TAIL and i + 3 > len(cal) - 1
        checked += 1
    assert checked > 100


def test_3a_a_bar_after_t_never_changes_features_at_or_before_t_and_labels_see_exactly_their_window():
    df, cal, _, _ = raw_bars(n=80, secs=("A", "B"))
    base, _ = D.build_rows(df, [], horizon=3, knowledge="available")
    key = ["security_id", "session"]
    b0 = base.set_index(key)
    changed_labels = 0
    for k in (30, 45, 60):
        d2 = df.copy()
        m = d2["session"] == cal[k + 1]                                  # ONE future bar per security
        d2.loc[m, "close"] = d2.loc[m, "close"] * 3.0
        d2.loc[m, "volume"] = d2.loc[m, "volume"] * 7.0
        alt, _ = D.build_rows(d2, [], horizon=3, knowledge="available")
        b1 = alt.set_index(key)
        early = b0.index.get_level_values("session") <= cal[k]
        pd.testing.assert_frame_equal(b0.loc[early, list(D.FEATURES) + ["feature_available_at"]],
                                      b1.loc[early, list(D.FEATURES) + ["feature_available_at"]])
        ended = early & (b0["label_end"].notna() & (b0["label_end"] <= cal[k])).to_numpy()
        assert (b0.loc[ended, D.LABEL_ID] == b1.loc[ended, D.LABEL_ID]).all()
        reach = early & (b0["label_end"].notna() & (b0["label_end"] >= cal[k + 1])).to_numpy()
        changed_labels += int((b0.loc[reach, D.LABEL_ID] != b1.loc[reach, D.LABEL_ID]).sum())
    assert changed_labels > 0                  # the perturbation is able to move a label that ends on or after it


def _single_feature_auc(rows, col):
    lab = rows[rows["label_status"] == D.LABELLED]
    y = lab[D.LABEL_ID].to_numpy(int)
    return W.metrics(y, lab[col].to_numpy(float), 0.5)["auc"]


def test_3a_shifted_feature_leak_detector_flags_a_leaky_dataset_and_clears_the_genuine_one(tmp_path):
    """Impossible-by-construction + detectable: features come from build_rows (past bars only). A feature shifted to
    use the next session, which no code path builds, is flagged by a single-feature AUC detector; genuine ones are not.
    Random-walk panel, 3 securities x 400 sessions: SE(AUC) ~ 0.01, so the declared flag level 0.6 is ~10 SE."""
    df, cal, _, _ = raw_bars(n=420, secs=("A", "B", "C"), seed=8)
    rows, _ = D.build_rows(df, [], horizon=1, knowledge="available")
    for c in D.FEATURES:
        assert abs(_single_feature_auc(rows, c) - 0.5) < 0.06, c
    leaky = rows.copy()
    leaky["ret_1"] = leaky.groupby("security_id")["ret_1"].shift(-1)         # next session's return as a 'feature'
    leaky = leaky.dropna(subset=["ret_1"])
    assert _single_feature_auc(leaky, "ret_1") > 0.9


def test_3a_the_evaluation_layer_trusts_its_rows_so_a_leaky_dataset_would_score_near_perfect(sig):
    """Documents where protection lives: the fold evaluator cannot see a feature leak in supplied rows (it reports the
    leaked score faithfully); the protection is that rows only come from build_rows or a hash-checked artifact."""
    p, st, ds, rows = sig
    leaky = rows.copy()
    leaky["ret_5"] = leaky.groupby("security_id")["ret_5"].shift(-H).fillna(0.0)      # the forward 5-session return
    clean = W._evaluate(rows, spec_for(ds, rows))[1]["research"]["model"]["auc"]
    dirty = W._evaluate(leaky, spec_for(ds, rows))[1]["research"]["model"]["auc"]
    assert dirty > clean + 0.1 and dirty > 0.9


@pytest.mark.xfail(strict=True, reason="T-032 DEFECT-1: a +infinity close is not an INVALID_VALUE; it can end a label "
                                       "window and yields label 1 from an invalid price (dataset.py `bad` mask)")
def test_3b_a_non_finite_close_never_produces_a_label():
    df, cal, _, _ = raw_bars(n=60, secs=("A", "B"), seed=3)
    k = 40
    df.loc[(df["security_id"] == "A") & (df["session"] == cal[k]), "close"] = float("inf")
    rows, excl = D.build_rows(df, [], horizon=3, knowledge="available")
    ends_on_bad = rows[(rows["security_id"] == "A") & (rows["label_end"] == cal[k])]
    assert len(ends_on_bad) == 0 or (ends_on_bad["label_status"] != D.LABELLED).all()
    assert excl.get("INVALID_VALUE", 0) >= 1


@pytest.mark.xfail(strict=True, reason="T-032 DEFECT-1 (store route): a Decimal('Infinity') close passes validate_bar and "
                                       "put_bars, and the dataset labels the row that ends on it")
def test_3b_an_infinite_close_in_the_store_never_produces_a_label(tmp_path):
    p = make_panel(n_sec=4, n_sess=80, seed=3)
    st = load_panel(tmp_path, p)
    when = datetime(2026, 1, 2, tzinfo=UTC)
    with Store.open(st.db_path) as s:
        obs = C.SourceObservation(observation_id="obs_t032_inf", origin=C.Origin.DEMO, source_id="demo:t032",
                                  source_identity="x", fetched_at=when, content_hash="x", parser_version="t032")
        md.put_bars(s, [md.Bar("S00", p.cal[50], None, None, None, Decimal("Infinity"), Decimal(1000))], obs,
                    available_at=when)
        ds, _ = W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.2)
        rows = W.load_rows(tmp_path, "demo", ds)
    hit = rows[(rows["security_id"] == "S00") & (rows["label_end"] == p.cal[50])]
    assert len(hit) == 0 or (hit["label_status"] != D.LABELLED).all()


@pytest.mark.xfail(strict=True, reason="T-032 DEFECT-1 (volume variant): a +infinity volume gives volume_ratio_20 = 0.0 for "
                                       "the next 20 rows, which stay LABELLED with a fabricated feature (dataset.py `bad` mask)")
def test_3b_a_non_finite_volume_never_yields_a_labelled_row_with_a_fabricated_feature():
    df, cal, _, _ = raw_bars(n=60, secs=("A", "B"), seed=3)
    k = 30
    df.loc[(df["security_id"] == "A") & (df["session"] == cal[k]), "volume"] = float("inf")
    rows, excl = D.build_rows(df, [], horizon=3, knowledge="available")
    after = rows[(rows["security_id"] == "A") & (rows["session"] > cal[k]) & (rows["session"] <= cal[k + 20])]
    assert excl.get("INVALID_VALUE", 0) >= 1
    assert not ((after["volume_ratio_20"] == 0.0) & (after["label_status"] == D.LABELLED)).any()


def test_3b_pin_current_behaviour_of_the_volume_variant():
    df, cal, _, _ = raw_bars(n=60, secs=("A", "B"), seed=3)
    k = 30
    df.loc[(df["security_id"] == "A") & (df["session"] == cal[k]), "volume"] = float("inf")
    rows, _ = D.build_rows(df, [], horizon=3, knowledge="available")
    after = rows[(rows["security_id"] == "A") & (rows["session"] > cal[k]) & (rows["session"] <= cal[k + 20])]
    assert len(after) == 20 and (after["volume_ratio_20"] == 0.0).all() and (after["label_status"] == D.LABELLED).all()


def test_3b_pin_current_behaviour_of_the_infinity_defect():
    df, cal, _, _ = raw_bars(n=60, secs=("A", "B"), seed=3)
    k = 40
    df.loc[(df["security_id"] == "A") & (df["session"] == cal[k]), "close"] = float("inf")
    rows, _ = D.build_rows(df, [], horizon=3, knowledge="available")
    bad = rows[(rows["security_id"] == "A") & (rows["label_end"] == cal[k])]
    assert len(bad) == 1 and bad.iloc[0]["label_status"] == D.LABELLED and int(bad.iloc[0][D.LABEL_ID]) == 1


# ============================================================================================== item 4 / 5
def tune_grid():
    return {"n_estimators": [30], "max_depth": [1, 3, 6], "min_samples_leaf": [20, 100]}


@pytest.fixture(scope="module")
def flip_pair(tmp_path_factory):
    """Panel A (momentum in research, reversal in the holdout) and panel B: identical bars up to the holdout start,
    different shocks from there on."""
    n, frac = 300, 0.3
    lab = list(range(LOOK, n - H))
    hold = lab[int(len(lab) * (1 - frac))]
    a = make_panel(n_sess=n, seed=21, flip_at=hold)
    b = make_panel(n_sess=n, seed=21, flip_at=hold, alt_after=hold, alt_seed=777)
    assert np.array_equal(a.close[:hold], b.close[:hold]) and not np.array_equal(a.close[hold:], b.close[hold:])
    out = {}
    for name, pn in (("a", a), ("b", b)):
        out[name] = (pn, *build(tmp_path_factory.mktemp("flip" + name), pn, frac=frac))
    assert out["a"][2].holdout_start == out["b"][2].holdout_start == a.cal[hold]
    assert out["a"][2].dataset_id != out["b"][2].dataset_id
    return out


def do_tune(fix, **kw):
    p, st, ds, rows = fix
    home = Path(st.home)
    with Store.open(st.db_path) as s:
        return TU.tune(s, home, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid=tune_grid(), n_folds=4,
                       min_train_rows=100, **kw)


def trial_values(res):
    return [(t["candidate_index"], t["objective_value"], t["folds_evaluated"]) for t in res.trials]


def test_4a_tuning_scores_are_blind_to_every_holdout_bar_and_never_look(flip_pair):
    sa, ra, na = do_tune(flip_pair["a"])
    sb, rb, nb = do_tune(flip_pair["b"])
    assert na and nb and ra.status == rb.status == "COMPLETED" and len(ra.trials) == 6
    assert trial_values(ra) == trial_values(rb)                         # exact: holdout bars differ, research scores do not
    assert ra.selected["candidate_index"] == rb.selected["candidate_index"] and ra.selected["params"] == rb.selected["params"]
    assert (ra.holdout_looks_before, ra.holdout_looks_after) == (0, 0)
    p, st, ds, rows = flip_pair["a"]
    with Store.open(st.db_path) as s:
        for t in ra.trials:
            r = s.get(W.MLRun, t["run_id"])
            assert r.holdout is None
            res = s.get(W.MLRunResult, t["result_id"])
            assert {f["set"] for f in res.folds} == {"fold"} and "holdout" not in res.summary
        assert W.holdout_looks(s, ds.dataset_id) == 0
    assert any(n.startswith("SELECTION BIAS") for n in ra.notes)


def test_4a_the_selected_score_is_the_pooled_research_value_recomputed_from_the_stored_predictions(flip_pair):
    p, st, ds, rows = flip_pair["a"]
    _, res, _ = do_tune(flip_pair["a"])
    with Store.open(st.db_path) as s:
        t = res.trials[res.selected["candidate_index"]]
        rr = s.get(W.MLRunResult, t["result_id"])
        pred = pd.read_csv(W.ml_root(Path(st.home), "demo") / rr.artifact)
    y, q = pred["y"].to_numpy(float), pred["p_model"].to_numpy(float)
    assert t["objective_value"] == pytest.approx(float(np.mean((q - y) ** 2)), abs=1e-12)    # own Brier
    assert set(pred["set"]) == {"fold"}
    best = min(x["objective_value"] for x in res.trials if x["objective_value"] is not None)
    assert t["objective_value"] == best


def test_4a_an_explicit_holdout_run_is_a_recorded_look_and_a_repeat_is_not_a_new_one(flip_pair):
    p, st, ds, rows = flip_pair["b"]
    _, res, _ = do_tune(flip_pair["b"])
    params = res.selected["params"]
    with Store.open(st.db_path) as s:
        assert W.holdout_looks(s, ds.dataset_id) == 0
        spec, r1, ran = W.run(s, Path(st.home), "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=params,
                              n_folds=4, min_train_rows=100, examine_holdout=True)
        assert ran and r1.status == "COMPLETED" and W.holdout_looks(s, ds.dataset_id) == 1
        _, r2, ran2 = W.run(s, Path(st.home), "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=params,
                            n_folds=4, min_train_rows=100, examine_holdout=True)
        assert not ran2 and r2.result_id == r1.result_id and W.holdout_looks(s, ds.dataset_id) == 1
        _, again, ran3 = TU.tune(s, Path(st.home), "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                                 grid=tune_grid(), n_folds=4, min_train_rows=100)
        assert not ran3                                                    # completed tuning is returned unchanged
        view = W.overview(s, "demo")
    d = next(x for x in view["datasets"] if x["dataset_id"] == ds.dataset_id)
    assert d["holdout_looks"] == 1
    # the gap is built in by the momentum -> reversal flip at the holdout start; it is NOT evidence of selection optimism
    skill_res = res.selected["comparison"]["brier_skill"]
    skill_hold = r1.summary["holdout"]["comparison"]["brier_skill"]
    assert skill_res > 0 and skill_hold < skill_res - 0.01
    assert "SELECTION BIAS" in res.notes[0] and "optimistically biased" in res.notes[0]


def test_4b_planted_mutation_a_tuner_that_scores_the_holdout_is_stopped(tmp_path):
    p = make_panel(n_sec=6, n_sess=200, seed=5)
    st, ds, rows = build(tmp_path, p)
    real = W.run

    def peeking(*a, **kw):
        kw["examine_holdout"] = True
        return real(*a, **kw)
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(W, "run", peeking)
        with Store.open(st.db_path) as s:
            with pytest.raises(AssertionError, match="never examine the holdout"):
                TU.tune(s, tmp_path, "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                        grid={"n_estimators": [20], "max_depth": [2, 3]}, n_folds=3, min_train_rows=50)
            assert s.query(TU.MLTuningResult) == []                       # nothing stored for the refused tuning
    finally:
        mp.undo()


def test_4b_planted_mutation_ignoring_the_label_cut_off_makes_research_scores_depend_on_holdout_bars(flip_pair, monkeypatch):
    """The blindness in test_4a can only be trusted if it can fail: with the cut-off removed, the pooled research Brier of
    the two panels (identical before the holdout, different after) disagrees; with it, they are equal."""
    def pooled(name):
        p, st, ds, rows = flip_pair[name]
        return W._evaluate(rows, spec_for(ds, rows))[1]["research"]["model"]["brier"]
    assert pooled("a") == pooled("b")
    real = W._window
    monkeypatch.setattr(W, "_window", lambda lab, rows, cutoff, start, end, labels_before=None:
                        real(lab, rows, cutoff, start, end, None))
    assert pooled("a") != pooled("b")


def test_4d_a_holdout_look_on_one_dataset_is_not_recorded_against_an_overlapping_dataset_of_the_same_bars(tmp_path):
    """Pin of current behaviour (see the DEFECT-3 xfail below; DR-010 11.1 repairs overlap for tuning only): looks are counted per dataset id. Examining
    the holdout of dataset B (fraction 0.3) spends outcomes that dataset A's (fraction 0.2) research folds then score;
    a plain run on A carries no warning, a tuning on A does."""
    p = make_panel(n_sec=6, n_sess=230, seed=9)
    st = load_panel(tmp_path, p)
    with Store.open(st.db_path) as s:
        a, _ = W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.2)
        b, _ = W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.3)
        assert b.holdout_start < a.holdout_start and a.dataset_id != b.dataset_id
        W.run(s, tmp_path, "demo", dataset_id=b.dataset_id, model_id="base_rate", min_train_rows=100, examine_holdout=True)
        assert W.holdout_looks(s, b.dataset_id) == 1 and W.holdout_looks(s, a.dataset_id) == 0
        spec, res, _ = W.run(s, tmp_path, "demo", dataset_id=a.dataset_id, model_id="base_rate", min_train_rows=100)
        scored = {pd.Timestamp(x).date() for x in pd.read_csv(W.ml_root(tmp_path, "demo") / res.artifact)["session"]}
        assert any(d >= b.holdout_start for d in scored)                 # A's research scored B's examined holdout window
        assert not any("overlap" in k.lower() or "examined" in k.lower() for k in res.summary)
        _, tres, _ = TU.tune(s, tmp_path, "demo", dataset_id=a.dataset_id, model_id="random_forest",
                             grid={"n_estimators": [20], "max_depth": [2, 3]}, n_folds=3, min_train_rows=100)
    assert tres.overlapping_examined_holdouts and any(n.startswith("WARNING") for n in tres.notes)


@pytest.mark.xfail(strict=True, reason="T-032 DEFECT-3 (MEDIUM, rule 9): holdout looks are per dataset id; dataset A's holdout "
                                       "lies inside dataset B's examined holdout yet A reports 0 looks and a holdout run on A "
                                       "carries no warning")
def test_4e_a_holdout_spent_through_an_overlapping_dataset_is_counted_and_warned(tmp_path):
    p = make_panel(n_sec=6, n_sess=230, seed=9)
    st = load_panel(tmp_path, p)
    with Store.open(st.db_path) as s:
        a, _ = W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.2)
        b, _ = W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.3)
        W.run(s, tmp_path, "demo", dataset_id=b.dataset_id, model_id="base_rate", min_train_rows=100, examine_holdout=True)
        looks_a = W.holdout_looks(s, a.dataset_id)              # expected: overlap-aware, >= 1 (A's holdout is inside B's)
        _, res, _ = W.run(s, tmp_path, "demo", dataset_id=a.dataset_id, model_id="base_rate", min_train_rows=100,
                          examine_holdout=True)
    text = " ".join(str(v) for v in res.model_dump().values()).lower()
    assert looks_a >= 1 and ("overlap" in text or "warning" in text)


def test_5_the_baseline_is_the_training_rate_on_the_same_rows_and_planted_signal_beats_it_but_noise_does_not(sig, tmp_path, monkeypatch):
    p, st, ds, rows = sig
    spec = spec_for(ds, rows)
    spy = Spy(monkeypatch)
    folds, summary, pred = W._evaluate(rows, spec)
    lab = rows[rows["label_status"] == D.LABELLED]
    idx = {d: i for i, d in enumerate(p.cal)}
    ymap = {(s, idx[d]): int(y) for s, d, y in zip(lab["security_id"], lab["session"], lab[D.LABEL_ID])}
    _, hold, own_folds = own_plan(p, 0.2, 4)
    for f, (lo, hi) in zip(folds, own_folds):
        _, train, test = own_sets(p, lo, hi, hold, p.n_sess - 1)
        rate = sum(ymap[(sec_id(sc), i)] for sc, i in train) / len(train)
        part = pred[(pred["fold"] == f["fold"]) & (pred["set"] == "fold")]
        assert np.allclose(part["p_baseline"], rate, rtol=0, atol=1e-15) and len(part) == len(test)
        assert f["model"]["n"] == f["baseline"]["n"] == len(test)
        assert f["baseline"]["auc"] == 0.5                               # a constant ranks all ties: no discrimination
    assert audit(p, ds, rows, folds, spy.calls) == []
    r = summary["research"]
    assert r["comparison"]["brier_skill"] > 0.1 and r["model"]["auc"] > 0.7          # single positive control, strength chosen post hoc; not a power claim
    pn = make_panel(n_sess=260, seed=2, ar=0.0)
    st2, ds2, rows2 = build(tmp_path, pn)
    r2 = W._evaluate(rows2, spec_for(ds2, rows2))[1]["research"]
    assert r2["comparison"]["brier_skill"] < 0.01 and r2["model"]["auc"] < 0.56         # no signal, no skill (SE(AUC) ~ 0.012)


# ============================================================================================== item 6
def run_rf(st, ds, seed, model="random_forest", extra=None):
    params = {"n_estimators": 30, "seed": seed, **(extra or {})}
    if model == "lightgbm":
        params = {"n_estimators": 30, "seed": seed}
    with Store.open(st.db_path) as s:
        spec, res, _ = W.run(s, Path(st.home), "demo", dataset_id=ds.dataset_id, model_id=model, params=params, min_train_rows=100)
    return spec, res, (W.ml_root(Path(st.home), "demo") / res.artifact).read_bytes()


@pytest.mark.parametrize("model", ["random_forest", "lightgbm"])
def test_6_same_seed_gives_identical_artifacts_across_homes_and_a_different_seed_is_recorded_and_differs(model, tmp_path):
    p = make_panel(n_sec=8, n_sess=220, seed=6)
    st1, ds1, _ = build(tmp_path / "h1", p) if (tmp_path / "h1").mkdir() is None else None
    st2, ds2, _ = build(tmp_path / "h2", p) if (tmp_path / "h2").mkdir() is None else None
    assert ds1.dataset_id == ds2.dataset_id and ds1.rows_sha256 == ds2.rows_sha256
    s1, r1, b1 = run_rf(st1, ds1, 11, model)
    s2, r2, b2 = run_rf(st2, ds2, 11, model)
    assert s1.run_id == s2.run_id and b1 == b2 and r1.artifact_sha256 == r2.artifact_sha256
    assert r1.summary == r2.summary
    s3, r3, b3 = run_rf(st1, ds1, 12, model)
    assert s3.run_id != s1.run_id and s3.params["seed"] == 12 and s1.params["seed"] == 11
    assert b3 != b1 and r3.summary != r1.summary


def test_6_planted_mutation_a_forest_that_ignores_its_seed_is_caught(tmp_path, monkeypatch):
    p = make_panel(n_sec=8, n_sess=220, seed=6)
    st, ds, _ = build(tmp_path, p)
    real = M.fit_predict
    monkeypatch.setattr(M, "fit_predict", lambda mid, params, a, b, c: real(mid, {**params, **({"seed": 0} if "seed" in params else {})}, a, b, c))
    _, _, b1 = run_rf(st, ds, 11)
    _, _, b2 = run_rf(st, ds, 12)
    assert b1 == b2                                    # the seed test above (b3 != b1) would fail on this mutant


# ============================================================================================== item 7
def test_7_refusals_on_requests(tmp_path):
    p = make_panel(n_sec=6, n_sess=200, seed=5)
    st, ds, rows = build(tmp_path, p)
    with Store.open(st.db_path) as s:
        for h in (0, 21, -1):
            with pytest.raises(W.WorkbenchRefused, match="horizon"):
                W.build_dataset(s, tmp_path, "demo", horizon=h, holdout_fraction=0.2)
        for fr in (0.0, 0.04, 0.51, 1.0):
            with pytest.raises(ValueError, match="holdout_fraction"):
                W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=fr)
        with pytest.raises(W.WorkbenchRefused, match="no DEMO bars on or before"):
            W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.2, data_end=date(2000, 1, 1))
        with pytest.raises(ValueError, match="too few"):
            W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.2, data_end=p.cal[28])
        for bad in ({"n_folds": 1}, {"n_folds": 9}, {"min_train_rows": 49}, {"min_train_rows": 5001}):
            with pytest.raises(W.WorkbenchRefused):
                W.run(s, tmp_path, "demo", dataset_id=ds.dataset_id, model_id="base_rate", **bad)
        short, _ = W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.2, data_end=p.cal[45])
        with pytest.raises(W.WorkbenchRefused, match="too few"):          # 16 research sessions < 5 x (4 + 1)
            W.run(s, tmp_path, "demo", dataset_id=short.dataset_id, model_id="base_rate", n_folds=4)
        with pytest.raises(W.WorkbenchRefused, match="no DEMO workbench dataset"):
            W.run(s, tmp_path, "demo", dataset_id="mld_" + "0" * 20, model_id="base_rate")
        for mid, prm in (("xgboost", {}), ("random_forest", {"n_estimators": 9}), ("random_forest", {"seed": -1}),
                         ("random_forest", {"max_features": "all"}), ("base_rate", {"x": 1}), ("lightgbm", {"learning_rate": 5})):
            with pytest.raises(ValueError):
                W.run(s, tmp_path, "demo", dataset_id=ds.dataset_id, model_id=mid, params=prm)
        for mode in ("real", "", "DEMO"):
            with pytest.raises(W.WorkbenchRefused, match="DEMO data"):
                W.run(s, tmp_path, mode, dataset_id=ds.dataset_id, model_id="base_rate")
        for grid, model, obj in (({"seed": [1, 2]}, "random_forest", "brier"), ({"max_depth": [1, 2]}, "base_rate", "brier"),
                                 ({"max_depth": list(range(1, 8))}, "random_forest", "brier"), ({}, "random_forest", "brier"),
                                 ({"max_depth": [1], "min_samples_leaf": [5, 6, 7, 8], "n_estimators": [10, 11, 12, 13]},
                                  "random_forest", "brier"), ({"max_depth": [1]}, "random_forest", "accuracy"),
                                 ({"nonsense": [1]}, "random_forest", "brier"), ({"max_depth": [99]}, "random_forest", "brier"),
                                 ({"max_depth": [True]}, "random_forest", "brier")):
            with pytest.raises(W.WorkbenchRefused):
                TU.tune(s, tmp_path, "demo", dataset_id=ds.dataset_id, model_id=model, grid=grid, objective=obj)
        before = len(s.query(W.MLRun))
        with pytest.raises(W.WorkbenchRefused):
            TU.tune(s, tmp_path, "demo", dataset_id=ds.dataset_id, model_id="random_forest", grid={"max_depth": [1]}, n_folds=1)
        assert len(s.query(W.MLRun)) == before and s.query(TU.MLTuning) == []


def test_7_an_empty_home_is_refused(tmp_path):
    st = load_settings(None, home=tmp_path, mode="demo")
    with Store.open(st.db_path) as s:
        with pytest.raises(W.WorkbenchRefused, match="no DEMO bars"):
            W.build_dataset(s, tmp_path, "demo", horizon=H, holdout_fraction=0.2)


def test_7_invalid_inputs_get_explicit_exclusions_not_silent_values():
    df, cal, _, _ = raw_bars(n=70, secs=("A", "B"), seed=7)
    df = df.copy()
    df.loc[(df["security_id"] == "A") & (df["session"] == cal[30]), "close"] = float("nan")
    df.loc[(df["security_id"] == "A") & (df["session"] == cal[35]), "close"] = -1.0
    df.loc[(df["security_id"] == "B") & (df["session"] == cal[40]), "volume"] = float("nan")
    df.loc[(df["security_id"] == "B") & (df["session"] == cal[45]), "volume"] = -5.0
    df.loc[(df["security_id"] == "B") & (df["session"] == cal[50]), "volume"] = 0.0
    df.loc[(df["security_id"] == "B") & (df["session"] == cal[55]), "available_at"] = None
    rows, excl = D.build_rows(df, [], horizon=3, knowledge="available")
    assert excl["INVALID_VALUE"] == 5 and excl["NO_TRADE_IN_WINDOW"] > 0 and excl["MISSING_SESSION_IN_WINDOW"] > 0
    assert not ((rows["security_id"] == "A") & rows["session"].isin([cal[30], cal[35]])).any()
    assert rows[D.LABEL_ID].dropna().isin([0, 1]).all()
    for h in (0, -2):
        with pytest.raises(ValueError):
            D.build_rows(df, [], horizon=h, knowledge="available")
    with pytest.raises(ValueError):
        D.build_rows(df, [], horizon=3, knowledge="tomorrow")
    with pytest.raises(ValueError):
        D.holdout_start(rows.iloc[:5], 0.2)


# ============================================================================================== item 8
def test_8_the_four_artifact_tags_are_pinned():
    assert (D.DATASET_VERSION, M.MODELS_VERSION, W.RUN_VERSION, TU.TUNING_VERSION) == \
        ("ml-dataset/1", "ml-models/1", "ml-run/1", "ml-tuning/1")


def test_8_tags_and_configuration_are_in_the_saved_records_and_change_the_identity(tmp_path, monkeypatch):
    p = make_panel(n_sec=8, n_sess=220, seed=6)
    st, ds, rows = build(tmp_path, p)
    assert ds.version == "ml-dataset/1" and ds.definitions["version"] == "ml-dataset/1"
    with Store.open(st.db_path) as s:
        spec, res, _ = W.run(s, tmp_path, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=RF, min_train_rows=100)
        _, _, tres = None, None, TU.tune(s, tmp_path, "demo", dataset_id=ds.dataset_id, model_id="random_forest",
                                         grid={"n_estimators": [20], "max_depth": [2, 3]}, n_folds=3, min_train_rows=100)
        stored = s.get(W.MLRun, spec.run_id)
        tun = s.get(TU.MLTuning, tres[0].tuning_id)
    assert stored.version == "ml-run/1" and stored.models_version == "ml-models/1" and tun.version == "ml-tuning/1"
    assert stored.params == M.validate_params("random_forest", RF) and stored.params["seed"] == 11
    assert stored.threshold == M.THRESHOLD == 0.5 and stored.min_train_rows == 100 and len(stored.folds) == 4
    assert all({"train_cutoff", "test_start", "test_end"} <= set(f) for f in stored.folds)
    assert stored.holdout is None and stored.holdout_start == ds.holdout_start.isoformat()
    for k in ("code_sha256", "python", "numpy", "pandas", "scikit-learn", "lightgbm"):
        assert stored.implementation[k]
    assert stored.implementation["code_sha256"] == W.code_sha256() and tun.implementation["tuning_sha256"] == TU.tuning_sha256()
    assert tun.candidates and tun.objective == "brier" and tun.direction == "lower"
    # mutations: each tag participates in its record's identity
    with Store.open(st.db_path) as s:
        base_run = W.run_spec(ds, rows, model_id="random_forest", params=RF, n_folds=4, min_train_rows=100, examine_holdout=False)
    assert base_run.run_id == spec.run_id
    monkeypatch.setattr(M, "MODELS_VERSION", "ml-models/2")
    assert W.run_spec(ds, rows, model_id="random_forest", params=RF, n_folds=4, min_train_rows=100,
                      examine_holdout=False).run_id != spec.run_id
    monkeypatch.undo()
    monkeypatch.setattr(W, "RUN_VERSION", "ml-run/2")
    assert W.run_spec(ds, rows, model_id="random_forest", params=RF, n_folds=4, min_train_rows=100,
                      examine_holdout=False).run_id != spec.run_id
    monkeypatch.undo()
    monkeypatch.setattr(D, "DATASET_VERSION", "ml-dataset/2")
    assert D.dataset_id(ds.rows_sha256, D.definitions(H), ds.holdout_start, ds.source) != ds.dataset_id
    monkeypatch.undo()
    monkeypatch.setitem(D.FEATURES, "ret_1", "close(t) / close(t-1) - 1 (changed)")
    assert D.dataset_id(ds.rows_sha256, D.definitions(H), ds.holdout_start, ds.source) != ds.dataset_id


def test_8_reopening_a_saved_run_reproduces_it_byte_for_byte(tmp_path):
    p = make_panel(n_sec=8, n_sess=220, seed=6)
    st, ds, rows = build(tmp_path, p)
    with Store.open(st.db_path) as s:
        spec, res, ran = W.run(s, tmp_path, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=RF, min_train_rows=100)
    assert ran
    with Store.open(st.db_path) as s2:                                    # a fresh connection: nothing cached
        spec2, res2, ran2 = W.run(s2, tmp_path, "demo", dataset_id=ds.dataset_id, model_id="random_forest", params=RF, min_train_rows=100)
        detail = W.run_detail(s2, spec.run_id, home=tmp_path, mode="demo")
        assert W.read_artifact(W.ml_root(tmp_path, "demo"), ds.artifact, ds.rows_sha256) == D.to_csv_bytes(rows)
    assert not ran2 and res2.result_id == res.result_id and detail["artifact_check"] == "OK"
    stored = (W.ml_root(tmp_path, "demo") / res.artifact).read_bytes()
    assert D.sha256(stored) == res.artifact_sha256
    folds, summary, pred = W._evaluate(rows, spec2)                       # recompute from the record alone
    assert W._pred_csv(pred) == stored and summary == res.summary
    path = W.ml_root(tmp_path, "demo") / res.artifact
    path.write_bytes(stored.replace(b"0.", b"1.", 1))
    with Store.open(st.db_path) as s3:
        assert "ARTIFACT_MODIFIED" in W.run_detail(s3, spec.run_id, home=tmp_path, mode="demo")["artifact_check"]


# ============================================================================================== item 9
def _all_label_text(tmp_path_factory=None):
    texts = list(W.LIMITATIONS) + [M.OOB_NOTE, TU.BIAS_NOTE, TU.HOLDOUT_WARNING, TU.OVERLAP_WARNING, W.PILOT_ONLY]
    for c in M.catalogue_view():
        texts += [c["title"], c["describe"], c["kind"]]
    d = D.definitions(H)
    texts += [d["label"]["definition"], d["exclusions"], d["calendar"]] + [f["definition"] for f in d["features"]]
    return texts


def test_9_no_unsupported_performance_or_edge_wording_and_the_required_disclosures_exist():
    blob = " ".join(_all_label_text()).lower()
    for word in ("alpha", "edge", "guarantee", "profitable", "outperform", "sharpe ratio of", "expected return of",
                 "confidence interval", "win rate", "accuracy of", "predicts returns"):
        assert word not in re.sub(r"(cannot be turned into a sharpe ratio)", "", blob), word
    joined = " ".join(W.LIMITATIONS)
    for must in ("NOT VALIDATED", "not an expected price", "no costs", "Research only", "overstates",
                 "no longer untouched", "not calibrated", "diagnostic only", "No embargo"):
        assert must in joined, must
    for s in W.LIMITATIONS:                                          # every sentence that names probability qualifies it
        if "probabilit" in s.lower():
            assert re.search(r"\b(not|raw)\b", s), s
    assert "SELECTION BIAS" in TU.BIAS_NOTE and "no multiple-testing correction" in TU.BIAS_NOTE


@pytest.mark.xfail(strict=True, reason="T-032 DEFECT-2 (Low, presentation): the only calibration disclosure names 'Forest "
                                       "probabilities'; the approved LightGBM model also emits uncalibrated p(up) that the "
                                       "run view labels with the same limitations list")
def test_9_the_uncalibrated_probability_disclosure_covers_every_probability_producing_model():
    ids = [m for m, s in M.CATALOGUE.items() if s["kind"] == "CANDIDATE"]
    assert set(ids) == {"random_forest", "lightgbm"}
    line = [s for s in W.LIMITATIONS if "calibrat" in s.lower()][0].lower()
    assert "lightgbm" in line or "all models" in line or "model probabilities" in line or "boosted" in line


def test_9_pin_current_calibration_wording():
    line = [s for s in W.LIMITATIONS if "calibrat" in s.lower()][0]
    assert line.startswith("Forest probabilities are raw vote shares, not calibrated confidence")


def test_9_ece_is_computed_but_has_no_disclosure_and_metrics_carry_their_threshold_in_the_record(sig):
    """Observation (Low, no xfail): `ece` (10 equal-width bins) is stored in every metrics dict but neither DR-010's
    metric table nor LIMITATIONS mentions it; accuracy is only meaningful with the fixed 0.5 threshold, which the
    run record carries."""
    p, st, ds, rows = sig
    spec = spec_for(ds, rows)
    summary = W._evaluate(rows, spec)[1]
    assert "ece" in summary["research"]["model"] and spec.threshold == 0.5
    assert not any("ece" in s.lower() or "calibration error" in s.lower() for s in W.LIMITATIONS)
