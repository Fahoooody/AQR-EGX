"""T-147 B12: CPCV, PBO and DSR. Research venv only (skfolio)."""
from math import comb

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("skfolio")
from egxlab.research import cpcv as C  # noqa: E402


def test_split_count_paths_and_no_overlap():
    n, g, k, purge, emb = 240, 6, 2, 4, 3
    cp = C.cpcv_paths(n, g, k, purge, emb)
    assert len(cp["splits"]) == comb(6, 2) == 15
    assert len(cp["paths"]) == comb(6, 2) * 2 // 6 == 5           # phi = C(N,k) k / N
    for tr, tests in cp["splits"]:
        assert len(tests) == k
        trs = set(tr.tolist())
        for te in tests:
            assert not trs & set(te.tolist())
            b, e = te.min(), te.max()
            gap = set(range(max(b - purge, 0), b)) | set(range(e + 1, e + 1 + emb))
            # a purge/embargo row next to a test block is never trained on, unless it lies in another test block
            others = set().union(*[set(t.tolist()) for t in tests])
            assert not (gap & trs - others) or (gap & trs & others) == set()
            assert not set(range(max(b - purge, 0), b)) & trs
            assert not set(range(e + 1, min(e + 1 + emb, n))) & trs
    for path in cp["paths"]:                                      # each path covers every row exactly once, in order
        idx = np.concatenate([t for _, t in path])
        assert np.array_equal(idx, np.arange(n))


def test_evaluate_cpcv_planted_edge():
    rng = np.random.default_rng(11)
    n = 600
    X = pd.DataFrame({"good": rng.normal(0.002, 0.01, n), "bad": rng.normal(-0.002, 0.01, n)})
    pick = lambda tr: (tr.mean() > 0).astype(float) / (tr.mean() > 0).sum()      # hold assets with positive train mean
    out = C.evaluate_cpcv(X, pick, purge=5, embargo=5)
    assert out["n_splits"] == 15 and len(out["sharpes"]) == 5
    assert out["mean"] > 0.1 and (out["sharpes"] > 0).all()
    flat = C.evaluate_cpcv(X, lambda tr: pd.Series(0.5, index=tr.columns))
    assert out["mean"] > flat["mean"]


def test_pbo_noise_is_about_half():
    # One realisation of PBO has a large sampling sd (~0.2: the C(S,S/2) splits reuse the same S blocks), so the
    # claim "PBO = 0.5 for pure noise" is tested on the mean over 40 fixed seeds (se ~0.035, band is ~2 se).
    v = [C.pbo(np.random.default_rng(s).normal(0, 1, (320, 20)), n_partitions=8) for s in range(40)]
    assert all(r.n_combinations == comb(8, 4) for r in v)
    assert abs(np.mean([r.pbo for r in v]) - 0.5) < 0.07
    assert C.pbo(np.random.default_rng(3).normal(0, 1, (800, 20)), n_partitions=16).n_combinations == comb(16, 8)


def test_pbo_low_for_planted_edge():
    rng = np.random.default_rng(4)
    M = rng.normal(0, 1, (800, 20))
    M[:, 7] += 0.25                                               # per-period Sharpe 0.25 in every block
    assert C.pbo(M, n_partitions=16).pbo < 0.1


def test_deflated_sharpe_monotone_in_trials():
    d = [C.deflated_sharpe(0.15, 1000, n, 0.0004).dsr for n in (2, 10, 100, 1000)]
    assert all(a > b for a, b in zip(d, d[1:]))
