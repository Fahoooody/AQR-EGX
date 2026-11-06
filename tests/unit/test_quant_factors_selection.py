"""T-046 acceptance of the selection rule of ``quant.factors.run`` (``factor-evaluation/6``, S-1): the strongest row is the
row with the smallest training EWC p, among rows that have one. Criteria S1-S6 were fixed in docs/tasks/T-046 before any
result of this rule existed; the bounds below are those and are not tuned.

S2, S3 and S5 run on a fast emulation of the training and holdout inference (``fast_ic`` for ``evaluate``); the equality
test checks it against ``F.run`` for every row on three seeds. The former rule (largest ``|train_ic_mean|``) is computed on
the same panels as the control. Printed lines carry the measured share, the bound and the control (run with ``-s``)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from egxlab.quant import factors as F
from egxlab.quant.momentum import forward_returns
from egxlab.quant.panel import ResearchPanel
from egxlab.quant.workbench import validate_params


def _p(**kw):
    return validate_params(F.SPEC, kw)


NULL_P = dict(lookback=60, skip=5, reversal_window=5, vol_window=20, rebalance=5)


# ------------------------------------------------------------------------------------------------ generators
def _panel_of(c, vol=None) -> ResearchPanel:
    idx = pd.Index(pd.bdate_range("2024-01-07", periods=len(c)).date, name="session")
    cols = [f"S{j}" for j in range(c.shape[1])]
    v = None if vol is None else pd.DataFrame(vol, index=idx, columns=cols)
    return ResearchPanel("SYNTHETIC", pd.DataFrame(c, index=idx, columns=cols), pd.DataFrame(False, index=idx, columns=cols), v)


def _prices(r):
    return 100.0 * np.exp(np.cumsum(r, axis=0))


def _noise_panel(seed, T, N=20, sigma=0.02):
    rng = np.random.default_rng(seed)
    r = rng.normal(0, sigma, (T, N))
    return _panel_of(_prices(r), rng.lognormal(10, 1, (T, N)))


def _drift_panel(seed, T, sd, N=20, sigma=0.02, regime=60):
    """The T-045 review's generator (``t045_review_probe.drift_returns``): drift redrawn every 60 sessions."""
    rng = np.random.default_rng(seed)
    r, d = np.zeros((T, N)), np.zeros(N)
    for t in range(T):
        if t % regime == 0:
            d = rng.normal(0, sd, N)
        r[t] = d + rng.normal(0, sigma, N)
    return _panel_of(_prices(r), rng.lognormal(10, 1, (T, N)))


# ------------------------------------------------------------------------------------------------ fast emulation
def fast_ic(f, fwd, reb, q=3):
    """IC series of ``F.evaluate`` (Spearman at every ``reb``-th row); checked against ``F.run`` below."""
    A, B = f.to_numpy(float)[::reb], fwd.to_numpy(float)[::reb]
    out = []
    for a, b in zip(A, B):
        ok = ~np.isnan(a) & ~np.isnan(b)
        c = int(ok.sum())
        if c < max(3, q):
            continue
        ra, rb = sps.rankdata(a[ok]), sps.rankdata(b[ok])
        ra, rb = ra - ra.mean(), rb - rb.mean()
        den = math.sqrt(float(ra @ ra) * float(rb @ rb))
        out.append(float(ra @ rb) / den if den > 0 else np.nan)
    return pd.Series(out, dtype=float)


def table_rows(panel, p):
    """Rows in ``run``'s order (horizon, then factor) with the training and holdout figures the selection and S5 use."""
    fp = F.factor_panels(panel, p)
    nt = int(len(panel.sessions) * p["train_fraction"])
    rows = []
    for h in sorted({int(x) for x in p["horizons"]}):
        fwd = forward_returns(panel, h)
        ft = fwd.iloc[:nt].copy()
        ft.iloc[max(0, nt - h):] = np.nan
        K = F.overlap_lag(h, p["rebalance"]) + 1
        for name, f in fp.items():
            tr = F.ewc_mean(fast_ic(f.iloc[:nt], ft, p["rebalance"], p["quantiles"]), windows=K)
            ho = F.ewc_mean(fast_ic(f.iloc[nt:], fwd.iloc[nt:], p["rebalance"], p["quantiles"]), windows=K)
            rows.append(dict(f=name, h=h, mean=tr["mean"], p=tr["p_hac"], t=tr["t_hac"], nu=tr["df"],
                             hp=ho["p_hac"], ht=ho["t_hac"], hnu=ho["df"]))
    return rows


def pick_smallest_p(rows):
    """The new rule, computed here: first row in table order with the smallest training p; None if no row has one."""
    idx = [i for i, r in enumerate(rows) if r["p"] is not None]
    return min(idx, key=lambda i: (rows[i]["p"], i)) if idx else None


def pick_largest_mean(rows):
    """The former rule (control): the largest ``|train_ic_mean|``, tested or not."""
    idx = [i for i, r in enumerate(rows) if r["mean"] is not None]
    return max(idx, key=lambda i: (abs(rows[i]["mean"]), -i)) if idx else None


def test_the_fast_emulation_equals_run_for_every_row_on_three_seeds():
    for seed, T, hs in ((3_900_000, 600, [5, 20, 120]), (3_900_001, 600, [5, 20, 120]), (3_900_002, 750, [5, 20])):
        panel, p = _noise_panel(seed, T), _p(**NULL_P, horizons=hs)
        ic = F.run(panel, p, None, None).artifacts["ic_summary"]
        rows = table_rows(panel, p)
        assert len(rows) == len(ic) == 4 * len(hs)
        for r, (_, o) in zip(rows, ic.iterrows()):
            assert (r["f"], r["h"]) == (o["factor"], o["horizon"])
            assert r["nu"] == o["train_hac_df"] and r["hnu"] == o["holdout_hac_df"]
            for mine, theirs in ((r["p"], o["train_ic_p_hac"]), (r["t"], o["train_ic_t_hac"]), (r["mean"], o["train_ic_mean"]),
                                 (r["ht"], o["holdout_ic_t_hac"])):
                assert (mine is None) == pd.isna(theirs)
                if mine is not None:
                    assert mine == pytest.approx(theirs, rel=1e-9, abs=1e-12)
            if r["ht"] is not None:                                   # p is the same function of (t, nu) in ewc_mean
                assert r["hp"] == pytest.approx(2 * sps.t.sf(abs(r["ht"]), df=r["hnu"]), rel=1e-9)


# ------------------------------------------------------------------------------------------------ S1 conformance
def _literal_table_run(monkeypatch, table, horizons=(5, 20)):
    """Run ``run`` with ``ewc_mean`` replaced by a literal table: row i gets the (mean, p, holdout note) of ``table[i]`` as its
    training and holdout figures, in ``run``'s call order (full sample, training, holdout) per row. The holdout t differs
    by row (1 + i), so a ranking that read it would show. The engine's own selection then sees only these numbers."""
    calls = iter(range(10 ** 6))

    def fake(ic, windows=1):
        k = next(calls)
        i, which = divmod(k, 3)
        mean, p, hold_note = table[i]
        if which == 1:
            return dict(n=40, mean=mean, t_hac=None if p is None else 2.0, p_hac=p, df=0 if p is None else 4,
                        note="training: no test" if p is None else None)
        if which == 2:
            return dict(n=20, mean=0.01, t_hac=None if hold_note else 1.0 + i, p_hac=None, df=0 if hold_note else 3, note=hold_note)
        return dict(n=60, mean=0.02, t_hac=1.5, p_hac=0.2, df=5, note=None)

    monkeypatch.setattr(F, "ewc_mean", fake)
    panel = _panel_of(_prices(np.random.default_rng(1).normal(0, 0.02, (200, 6))))                  # no volume: 3 factors
    p = _p(lookback=20, skip=2, reversal_window=5, vol_window=20, rebalance=5, horizons=list(horizons))
    return F.run(panel, p, None, None)


# rows in run's order: h5 momentum, reversal, low_volatility; h20 momentum, reversal, low_volatility.  (mean, train p, holdout note)
_HAND = [(0.05, 0.044, None),      # 0 tested; 0.044 before 0.041: a p rounded to 2 dp would tie rows 0, 2, 3 and take this one (RR6)
         (0.90, None, None),       # 1 largest |mean| of all, no training test: must not be chosen
         (0.02, 0.041, None),      # 2 smallest p (tied with 3, first in table order wins)
         (0.03, 0.041, None),      # 3 tie
         (0.06, 0.50, None),       # 4
         (-0.95, None, None)]      # 5 untested, mean most negative


def test_S1_literal_table_picks_the_smallest_training_p_first_on_ties_and_never_an_untested_row(monkeypatch):
    res = _literal_table_run(monkeypatch, _HAND)
    ic = res.artifacts["ic_summary"]
    assert list(ic["train_ic_p_hac"].notna()) == [True, False, True, True, True, False]
    assert list(ic["selected_on_training"]) == [False, False, True, False, False, False]
    s = res.summary
    assert s["strongest_factor"] == "low_volatility h5"
    assert s["strongest_train_ic_p_hac"] == 0.041 and s["strongest_train_ic_mean"] == 0.02
    assert s["strongest_train_ic_p_holm"] == pytest.approx(0.164)               # 4 tested, 4 x 0.041
    assert s["family_size"] == 4
    assert "smallest training p" in s["strongest_factor_selected_on"] and "training window only" in s["strongest_factor_selected_on"]


def test_S1_the_selected_rows_holm_p_is_the_familys_minimum(monkeypatch):
    res = _literal_table_run(monkeypatch, _HAND)
    ic = res.artifacts["ic_summary"]
    sel = ic[ic["selected_on_training"]].iloc[0]
    assert sel["train_ic_p_holm"] == ic["train_ic_p_holm"].min() == res.summary["strongest_train_ic_p_holm"]


def test_S1_the_tie_takes_the_first_row_in_table_order(monkeypatch):
    res = _literal_table_run(monkeypatch, [(0.0, 0.2, None), (0.0, 0.01, None), (0.0, 0.01, None), (0.0, 0.5, None),
                                              (0.0, 0.01, None), (0.0, 0.3, None)])
    assert list(res.artifacts["ic_summary"]["selected_on_training"]) == [False, True, False, False, False, False]
    assert res.summary["strongest_factor"] == "reversal h5"


@pytest.mark.timeout(1200)       # 40 engine runs with 12 rows at T = 400: 187 s alone, above the repo's 300 s under load (RR1)
def test_S1_identity_selected_holm_below_005_iff_any_holm_below_005_on_noise_panels():
    """S4's identity: the selected row's Holm p is the family minimum, so 'selected Holm < 0.05' is 'any Holm < 0.05'."""
    seen = 0
    for seed in range(3_950_000, 3_950_040):
        panel = _noise_panel(seed, 400)
        res = F.run(panel, _p(**NULL_P, horizons=[5, 20, 60]), None, None)
        ic = res.artifacts["ic_summary"]
        tested = ic["train_ic_p_hac"].notna()
        if not tested.any():
            continue
        seen += 1
        sel = ic[ic["selected_on_training"]].iloc[0]
        assert sel["train_ic_p_holm"] == ic["train_ic_p_holm"].min()
        assert (res.summary["strongest_train_ic_p_holm"] < 0.05) == bool((ic.loc[tested, "train_ic_p_holm"] < 0.05).any())
    assert seen >= 30


# ------------------------------------------------------------------------------------------------ S6 engine
def test_S6_no_tested_row_selects_nothing_and_says_so(monkeypatch):
    res = _literal_table_run(monkeypatch, [(0.5, None, None)] * 6)
    ic, s = res.artifacts["ic_summary"], res.summary
    assert not ic["selected_on_training"].any() and ic["train_ic_mean"].notna().all()           # means exist, none may select
    for k, v in s.items():
        if k.startswith("strongest_") and k not in ("strongest_factor_selected_on", "strongest_inference_note"):
            assert v is None, k
    assert "no row has a training test" in s["strongest_inference_note"]
    assert s["family_size"] == 0
    _assert_nothing_selected_strings(s)


def test_S6_no_tested_row_on_the_real_engine_runs_without_error():
    panel = _noise_panel(3_960_000, 260, N=12)
    res = F.run(panel, _p(lookback=10, skip=0, reversal_window=5, vol_window=20, rebalance=5, horizons=[120]), None, None)
    ic = res.artifacts["ic_summary"]
    assert ic["train_ic_p_hac"].isna().all() and ic["train_ic_mean"].notna().any()
    assert not ic["selected_on_training"].any() and res.summary["strongest_factor"] is None
    assert "no row has a training test" in res.summary["strongest_inference_note"]
    _assert_nothing_selected_strings(res.summary)


def _assert_nothing_selected_strings(s):
    """RR7: with no selection, the two strings that describe 'the selected row' say that nothing was selected."""
    assert "nothing was selected" in s["holdout_note"] and "reported once" not in s["holdout_note"]
    assert "nothing selected" in s["strongest_factor_selected_on"] and "smallest training p" not in s["strongest_factor_selected_on"]


def test_S6_a_holdout_only_note_reaches_strongest_inference_note(monkeypatch):
    table = [(0.05, 0.30, None)] * 2 + [(0.02, 0.01, "20 IC points for 4 overlapping windows")] + [(0.05, 0.30, None)] * 3
    res = _literal_table_run(monkeypatch, table)
    assert res.summary["strongest_factor"] == "low_volatility h5"
    assert res.summary["strongest_inference_note"] == "holdout: 20 IC points for 4 overlapping windows"
    res = _literal_table_run(monkeypatch, [(0.05, 0.30, None)] * 2 + [(0.02, 0.01, None)] + [(0.05, 0.30, None)] * 3)
    assert res.summary["strongest_inference_note"] is None                                      # both tests present


def test_S6_version_is_6():
    assert F.VERSION == F.SPEC.version == "factor-evaluation/6"


def test_S6_the_selection_text_states_the_rule_and_that_the_t045_figures_described_the_former_rule():
    text = F.__doc__ + " " + " ".join(F.SPEC.limitations)
    assert "smallest training p" in text and "not largest effect" in text
    assert "former rule" in text


# ------------------------------------------------------------------------------------------------ S2, S3, S5 (emulated)
def _wil(k, n):
    z = 1.96
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{100 * p:.1f}% [{100 * (c - h):.1f},{100 * (c + h):.1f}] ({k}/{n})"


@pytest.mark.timeout(1800)       # 500 replications of 12 rows at T = 600: about 3 minutes
def test_S2_null_h120_is_not_favoured_and_every_horizon_is_selected_often():
    p, reps = _p(**NULL_P, horizons=[5, 20, 120]), 500
    new, old, none_tested = {5: 0, 20: 0, 120: 0}, {5: 0, 20: 0, 120: 0}, 0
    old_untested = 0
    for rep in range(reps):
        rows = table_rows(_noise_panel(3_000_000 + rep, 600), p)
        j = pick_smallest_p(rows)
        if j is None:
            none_tested += 1
        else:
            assert rows[j]["p"] is not None                                    # no selected row lacks a training test
            new[rows[j]["h"]] += 1
        o = pick_largest_mean(rows)
        old[rows[o]["h"]] += 1
        old_untested += rows[o]["p"] is None
    n = reps - none_tested
    share = {h: new[h] / n for h in new}
    old_share = {h: old[h] / reps for h in old}
    print(f"\nS2 null h [5,20,120] T=600 reps={reps} seeds 3000000+ no-tested-row reps={none_tested}: "
          f"selected shares {{{', '.join(f'h{h}: {share[h]:.3f}' for h in share)}}}; h120 {_wil(new[120], n)} bound <= 0.45; "
          f"former rule h120 {old_share[120]:.3f} ({_wil(old[120], reps)}), former rule untested selected {old_untested}/{reps}; "
          f"required gap >= 0.15, measured {old_share[120] - share[120]:.3f}; min horizon share {min(share.values()):.3f} bound >= 0.15")
    assert share[120] <= 0.45
    assert old_share[120] - share[120] >= 0.15
    assert min(share.values()) >= 0.15


@pytest.mark.timeout(1800)       # 2 x 500 replications of 12 rows at T = 400
@pytest.mark.parametrize("sd,seed0", [(0.002, 3_100_000), (0.003, 3_200_000)])
def test_S3_planted_effect_is_selected_at_shorter_horizons_more_often_than_under_the_former_rule(sd, seed0):
    p, reps = _p(lookback=10, skip=0, reversal_window=5, vol_window=20, rebalance=5, horizons=[5, 20, 120]), 500
    new = old = none_tested = 0
    for rep in range(reps):
        rows = table_rows(_drift_panel(seed0 + rep, 400, sd), p)
        j = pick_smallest_p(rows)
        if j is None:
            none_tested += 1
        else:
            assert rows[j]["p"] is not None
            new += rows[j]["h"] != 120
        old += rows[pick_largest_mean(rows)]["h"] != 120
    gap = new / reps - old / reps
    print(f"\nS3 planted drift sd {sd} h [5,20,120] T=400 reps={reps} seeds {seed0}+ no-tested-row reps={none_tested}: "
          f"selected h != 120 new rule {_wil(new, reps)}, former rule {_wil(old, reps)}; gap {gap:.3f} bound >= 0.10")
    assert gap >= 0.10


@pytest.mark.timeout(1800)       # 500 replications of 8 rows at T = 750
def test_S5_selected_rows_holdout_test_rejects_a_true_null_at_most_0792():
    p, reps = _p(**NULL_P, horizons=[5, 20]), 500
    rej = valid = no_hold = none_tested = 0
    rej_old = valid_old = 0
    for rep in range(reps):
        rows = table_rows(_noise_panel(3_300_000 + rep, 750), p)
        j = pick_smallest_p(rows)
        if j is None:
            none_tested += 1
        elif rows[j]["hp"] is None:
            no_hold += 1
        else:
            valid += 1
            rej += rows[j]["hp"] < 0.05
        o = pick_largest_mean(rows)
        if rows[o]["hp"] is not None:
            valid_old += 1
            rej_old += rows[o]["hp"] < 0.05
    rate = rej / valid
    print(f"\nS5 null h [5,20] T=750 reps={reps} seeds 3300000+ no-holdout-test reps={no_hold} no-tested-row reps={none_tested}: "
          f"selected row's 5% holdout rejection {_wil(rej, valid)} bound <= 0.0792; "
          f"former rule control {_wil(rej_old, valid_old)}")
    assert rate <= 0.0792
