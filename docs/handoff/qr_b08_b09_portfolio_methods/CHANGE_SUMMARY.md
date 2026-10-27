# CHANGE SUMMARY - QR-B08 covariance cleaning and QR-B09 EPO

Author: FORGE - Software Architecture & Backend Engineering Lead
Package: second work package from ATLAS (portfolio-methods engines)
Repository: `C:\Users\mofah\Desktop\AQR-EGX`, revision `e338722` plus the uncommitted working-tree changes already
present when I started (see Risks - the tree was NOT clean).

| Field | Content |
|-------|---------|
| Objective | Implement two portfolio-methods engines, Marchenko-Pastur covariance cleaning (`covariance`) and Enhanced Portfolio Optimization (`epo`), as real engines on the existing workbench path, reusing `frontier`'s estimation, optimiser and out-of-sample machinery rather than duplicating it. |

## Files changed

| Path | Purpose |
|------|---------|
| `src/egxlab/quant/covariance.py` (new, 22.5 kB) | `covariance` engine, version `mp-cleaning/1`. `mp_edges` (q = T/N convention), `clean_correlation`, `spectrum_table`, `mp_clean_cov`, `covariance_for`, `run`. Produces `covariance_cleaned`. |
| `src/egxlab/quant/epo.py` (new, 29.5 kB) | `epo` engine, version `epo/1`. `shrink`, `anchor_portfolio`, `epo_weights`, `covariance_from`, `run`. Consumes the optional `covariance_cleaned` port. Produces `epo_weights`. |
| `tests/unit/test_quant_covariance.py` (new) | 17 tests: the seven mandatory controls plus registration, workbench path and the gap/mask counts. |
| `tests/unit/test_quant_epo.py` (new) | 14 tests: the eight mandatory controls plus the phi-cancellation property, the under-invested anchor, training-only estimation and the workbench path. |

No other file was edited. `frontier.py` and `workbench.py` were read only; both already carry uncommitted changes
from other workers that I did not make and did not touch.

## Interface changes

* Two `EngineSpec`s registered through the existing `register` decorator; both names were already listed in
  `workbench.ENGINE_MODULES`, so no registry edit was needed.
* New produced port `covariance_cleaned` (artifact: covariance matrix, DataFrame indexed by security).
* New optional consumed port `covariance_cleaned` on `epo`; `epo.needs_context = True`.
* Both declare `comparable = ("oos_total_return", "oos_vol_ann", "oos_sharpe_ann", "oos_max_drawdown")`, matching
  `frontier`, so a study compares them.
* Consumers updated: none needed. No existing signature, schema or call site changed.

## Commands run

Interpreter `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe` (CPython 3.12.14, numpy 2.5.3,
pandas 2.3.3, scipy 1.18.1, PyPortfolioOpt 1.6.0, cvxpy 1.9.3). Working directory `C:\Users\mofah\Desktop\AQR-EGX`.
No dependency was installed.

```
python -m pytest -q -p no:cacheprovider tests/unit/test_quant_covariance.py tests/unit/test_quant_epo.py
python -m pytest -q -p no:cacheprovider tests/unit/test_quant_study.py tests/unit/test_quant_core.py \
       tests/unit/test_api_quant.py tests/unit/test_quant_verification.py
python -m pytest -q -p no:cacheprovider tests/unit
```

## Observed result

* The two new test files: **31 passed, 0 failed** (`..............................`).
* The quant study/core/api/verification subset: **80 passed, 0 failed**.
* Both engines through the real `workbench.run_experiment` path on a synthetic panel (seed 11, 8 assets, 700
  sessions): `covariance` -> status SUCCEEDED, `aspect_ratio_q = 52.375`, `n_train_rows = 419`,
  `n_noise_eigenvalues = 7`, `n_signal_eigenvalues = 1`, `lambda_plus = 1.2954`, `lambda_minus = 0.7427`,
  `trace_preserved = True`, `max_asymmetry = 0.0`, `min_eigenvalue = 0.0599`, `is_psd = True`,
  `oos_total_return = 0.1140`, `oos_sharpe_ann = 0.5938`. `epo` -> status SUCCEEDED, `covariance_source = own`,
  `sum_weights = 1.0`, `constrained_extension = False`, `gamma = 23.0258`, `effective_n = 6.348`,
  `oos_total_return = 0.1764`, `oos_sharpe_ann = 0.8392`.
* Composition at the workbench level: the `covariance` experiment produced `covariance_cleaned`, `epo` fed that
  table reported `covariance_source = upstream`, `upstream_window_unknown = true`, a **different experiment id**
  (`qx_3e0bacc5...` vs `qx_d2dbe1f5...`) and different weights; the same upstream reproduces the same id
  (`new = False`), a different upstream produces a different id.

## Tests

Added 31 tests, all passing, none relaxed and no existing assertion changed. The mandatory controls are each a named
test: aspect-ratio convention against hand arithmetic (including the value that separates `q = T/N` from the inverted
convention), planted factor recovered (`n_signal == 1`, |corr| > 0.95), pure noise left as the identity, the
structural invariants (symmetry 1e-12, unit diagonal 1e-12, PSD -1e-10, trace 1e-10, variances preserved to 1e-12),
the singular `N >= T` case, training-only estimation (bit-identical eigenvalues when only the test window moves),
the downstream allocation, the zero/full shrinkage limits against `np.linalg.solve` and against `mu / diag(Sigma)`,
the exact anchor limit, a hand-derived two-asset case (26/27 and 1/27; 53/58 and 5/58), units and feasibility,
a singular covariance, upstream composition, and omega monotonicity.

## Data touched

None. Every run used a seeded synthetic panel in a fresh `tempfile.mkdtemp()` `QuantHome`. No staging, demo or
production store was opened, and no shared database was written.

## Unverified

* The full `tests/unit` suite was still running when this summary was written; its result is reported separately.
* The study-level composition specified in the package (`preset` with `feeds=[{"from":"covariance","to":"epo",
  "port":"covariance_cleaned"}]`) **cannot run**: see the blocking finding below.
* `demo` and `staged` panels were not exercised - only `synthetic`. Both engines declare those panel kinds, and
  neither has been tested on real restricted history.
* No independent verification. My own runs are not verification of my own implementation.

## Risks

* **Blocking, outside my owned files:** `study.resolve_feeds` (`src/egxlab/quant/study.py:161-163`) validates a
  declared feed against `EngineSpec.requires` only, and the implicit-edge loop at `study.py:166` walks `requires`
  only. A port declared in `optional_requires` can therefore never be wired by a study, so the requested
  `[covariance, epo]` preset is refused with
  `ValueError: feed covariance_cleaned: epo does not require it (requires [])`, and with `feeds=[]` no edge is
  inferred at all. The workbench accepts the port (`run_experiment` checks `requires` **and** `optional_requires`),
  so composition works end to end there and is proven there. The fix is one condition in a file ATLAS owns.
* `workbench.ENGINE_DEPS` has no entry for `covariance` or `epo`, so neither engine's source hash includes
  `frontier.py`, `montecarlo.py` or `costs.py` even though their results depend on them. A change to `frontier.py`
  will therefore NOT change these engines' experiment ids, so a stored result can survive a change to the optimiser
  it was produced with. Also in a file ATLAS owns.
* The working tree was not clean at `e338722`: `frontier.py`, `workbench.py`, `experiments.py` and the API modules
  already carried other workers' uncommitted edits. Every number above is conditional on that state.
* Under the budget normalisation specified for EPO, `phi` cancels out of both forms, so the signal-shrinkage path
  is flat and `phi` has no effect except at `phi = 1`. This is a property of the formulation, documented, tested
  and flagged; if ATLAS wants a `phi` that bites, the engine needs the paper's fixed-`gamma` (target-volatility)
  scaling instead of `sum(w) = 1`.
* Monotonicity of the approach path in `omega` is not a theorem: it failed in 1 of 200 random 4-asset cases
  without the long-only projection and 19 of 200 with it. It is asserted only on a stated case, and the engine
  records the caveat in its limitations.
* An upstream covariance arrives without its estimation window; if the producing member used a later training split
  than the consumer, the covariance carries information from the consumer's test window. Recorded as
  `upstream_window_unknown: true`, not solved.

FORGE - Software Architecture & Backend Engineering Lead
