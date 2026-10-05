# Vendored from HKUDS/Vibe-Trading

- Upstream: https://github.com/HKUDS/Vibe-Trading (MIT, see `LICENSE`; bundled-notice index in `NOTICE`)
- Pinned revision: `251b094320c1f97d1486626d3618113526914d4c` (commit date 2026-10-04; the revision inspected by
  the design report; fetched with `git fetch --depth 50 origin <sha>` and checked out as a worktree).
  Current upstream HEAD at fetch time was `41376e3d0045656228fe6660f4e4c3e7067ee942`; not used.
- Vendored 2026-10-05 by the features worker. No other upstream file is vendored.

| Local file | Upstream path | Modifications |
|---|---|---|
| `base.py` | `agent/src/factors/base.py` | One change: the line `from src.factors._backend import HAS_BOTTLENECK, bn, sliding_window_view` is replaced by a direct `numpy.lib.stride_tricks.sliding_window_view` import plus `HAS_BOTTLENECK = False; bn = None` (upstream `_backend.py` reads Vibe's settings object and the optional `bottleneck` package; neither is a dependency here, pandas fallbacks give identical results). Everything else byte-identical. sha256 upstream `5b4bd3ae...7f27291`, local `19f6570e...89607d0`. |
| `factor_analysis_core.py` | `agent/src/factors/factor_analysis_core.py` | None (byte-identical, sha256 `7d39b422...a2a940`). Pure pandas IC / layered-NAV maths; not yet called by egxlab. |
| `upstream_test_lookahead.py.txt` | `agent/tests/factors/test_lookahead.py` | None. Stored as `.txt` reference only (needs Vibe's `Registry`; never collected or run here). The egxlab equivalent is `tests/invariants/test_causal_features_sentinel.py`. |
| `LICENSE`, `NOTICE` | repo root `LICENSE`, `NOTICE` | None. |
| `QLIB158_NOTICE`, `QLIB158_LICENSE.md` | `agent/src/factors/zoo/qlib158/NOTICE`, `LICENSE.md` | None. Kept because upstream `NOTICE` points at them. No Alpha158/Qlib-derived module is vendored, so no Apache-2.0 obligation is triggered yet; add any ported qlib158 factor only together with these notices (and the Apache-2.0 text referenced there). |

Not vendored on purpose: `registry.py` (AST registry + importlib of zoo modules), the factor zoo (alpha101, gtja191, qlib158,
academic, fundamental: not wanted before the baseline is validated; formulas assume CN/US panels incl. vwap/amount), `_backend.py`,
runners, CLI handlers, everything under `backtest/` (generated-code execution).

Loading: `src/egxlab/features/ops.py` loads `base.py` by file path (`importlib`), because `third_party/` is not an installed package.
Used operators: `ts_mean, ts_std, ts_max, ts_min, ts_rank, ts_corr, delta, rank, zscore`. The others (`ts_sum, ts_lag, ts_return,
ts_log_return, ts_max_drawdown, ts_nan_ratio, ts_zero_ratio, log, div ...`) are local re-implementations in `ops.py` because
upstream has no equivalent (`safe_div` is not used: it perturbs values by 1e-12*sign(b)).
