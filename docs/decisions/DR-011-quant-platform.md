# DR-011: Quant platform engines on one data, cost and result contract (2026-10-16)

## Context
The owner's roadmap (`quant_stack_research_20261016/IMPLEMENTATION_ROADMAP.md`) requires working research systems:
momentum, pairs, Monte Carlo/risk, efficient frontier, options/Greeks, factor/ML and fixed income, each with backend,
GUI, saved reproducible results, comparisons and exports. The lab already had an authoritative Decimal ledger, an
execution replay, a research runner with a trial register, walk-forward selection and a protected holdout.

## Decision
- **One data contract** (`quant/panel.py`, `research-panel/1`): sessions x securities closes, a `withheld` mask
  (returns that must not be used), NULL-preserving volume, an origin (SYNTHETIC, DEMO, STAGED_RESEARCH) with its label,
  knowledge times and provenance. `returns()` never bridges a gap or a mask; `valid_blocks()` gives the gap-free runs.
  Staged real data enters only through `staged_panel`, and only where the application's own matrix rates the ISIN's
  series SUITABLE_LIMITED for close-only research; otherwise it is refused with the matrix's reasons.
- **One cost contract** (`quant/costs.py`): modeled fees from the fee profile (default owner-flat-egp2), everything
  else a labelled ASSUMPTION (spread, slippage, impact, cash rate); borrow costs exist only for HYPOTHETICAL shorts and
  a short is never assumed free.
- **One result contract** (`quant/experiments.py`): an experiment's id hashes the engine, its source implementation,
  the panel digest, the parameters, the seed and the costs. Repeats return the stored record; results, refusals and
  failures are all recorded, append-only, in a separate `quant.sqlite` beside the configured home
  (`<home>/quant_workbench/`), never in a ledger or report home. Artifacts are written once and sha256-verified when
  read or exported.
- **Engine registry** (`quant/workbench.py`): each engine declares its parameters, accepted panel kinds, limitations and
  capability statuses; the API and the "Quant workbench" panel are generated from these specs.
- **Reuse, not replacement:** the momentum backtester drives the existing research runner (execution definition,
  replay, trial register, walk-forward, holdout guard, DSR). Its only shared change is an optional `min_factor` floor in
  the execution definition for time-series momentum and trend; definitions without it are byte-identical. Pairs, Monte
  Carlo and the other engines are research simulators on the panel and never touch the ledger.

## Capability matrix (2026-10-16, after the review of ac3f16f)
| Engine | Backend | GUI | Synthetic verified | Restricted historical | Production data | Investment validated |
|---|---|---|---|---|---|---|
| Momentum (`momentum`) | YES | YES | YES (8 + regressions; demo replay checked in the browser) | signal study only (replay DISABLED by the execution gate) | NO | NO |
| Pairs (`pairs`) | YES | YES | YES (6 + regression) | not run; shorts HYPOTHETICAL | NO | NO |
| Monte Carlo / risk (`montecarlo`) | YES | YES | YES (7 + regression) | available only on SUITABLE_LIMITED panels | NO | NO |
| Efficient frontier (`frontier`) | YES | YES | YES (8) | available only on SUITABLE_LIMITED panels | NO | NO |
| Options and Greeks (`options`) | YES | YES | YES (35) | not applicable (no admitted quotes) | NO | NO |
| Fixed income / FX (`fixed_income`) | YES | YES | YES (63) | not applicable (no admitted quotes) | NO | NO |
| Factor evaluation (`factors`) | YES | YES | YES (3) | available only on SUITABLE_LIMITED panels | NO | NO |
| Valuation scenarios (`valuation`) | YES | YES | YES (2) | not applicable (no admitted fundamentals) | NO | NO |
| Advanced derivatives lab (`derivatives_lab`: SVI smile checks, barrier, Asian, digital, swap, CDS/hazard, FX exposure) | YES | YES | YES (53) | not applicable (no admitted quotes; theoretical, no calibration) | NO | NO |
| ML: LightGBM in the DR-010 workbench | YES | YES (existing ML panel) | YES (3) | DEMO only (real mode refused, DR-010) | NO | NO |

"Restricted historical" depends on staged data the matrix admits for close-only research; in the newest home
(`research_home_v11_candidate_20261016`) a BLOCKING DATE_CONFLICT blocks COMI and INFI.

## Review of ac3f16f and repairs
Independent Opus review (`docs/evidence/quant_platform_2026-10-16/review_ac3f16f/REVIEW.md`); each finding reproduced
by a failing regression test first (`tests/unit/test_quant_review_ac3f16f.py`, `test_definition_min_factor.py`):
- F1/F2/F11: one `execution.definition.param_projection` now builds every parameter identity (definition bodies and
  both strategy-binding bodies), with the floor as a float; bodies without it are unchanged.
- F3: the benchmark uses an expression with the strategy's lookback, so both start on the same session.
- F4: momentum signal-study and factor signals are sums of usable log returns: a window with a gap or a withheld
  level break is unknown, never bridged.
- F5: pairs refuse a selected pair with a withheld return in the test window.
- F6: the experiment id hashes the engine's dependencies (runner, definition, replay, rules, ledger, features,
  marketdata, identity, matrix, fees) and DEMO panels carry a digest of the demo store's actions, rules, versions
  and bar metadata. The demo panel now applies the matrix's one mask policy (its split was unmasked).
- F7: one momentum trial family per data source, across signals and panel lengths.
- F8/F9: a failed attempt is stored under its own id and retried; identical concurrent saves return the stored record.
- F10: a short rebate may not exceed the borrow fee; pairs pay cash interest only on their own cash; momentum states
  that impact and cash rate are not applied by the replay.
- F12: in real mode the register lives BESIDE the configured home (`<home>_quant_workbench`), never inside it
  (owner to confirm the location). F13: Monte Carlo pays for the initial allocation; its historical autocorrelation
  uses lag pairs inside gap-free runs only.

## Review of 6efed4a and repairs
Independent Opus review (`docs/evidence/quant_platform_2026-10-16/review_6efed4a/REVIEW.md`): 0 HIGH, 3 MEDIUM, 4 LOW,
3 INFO, all failing closed; each repaired after a failing regression (`tests/unit/test_quant_review_6efed4a.py`):
N1 the DEMO momentum replay was always refused (the new demo masks include actions the replay's ledger books itself):
it now refuses only masks no recorded action explains; N2 American implied vol now brackets from the lowest volatility
the binomial tree can price; N3 decimal model parameters (LightGBM) through the API contract and the ML panel; N4
theta is per 1/365 year of model time under the chosen day count; N5 the FX forward refuses zero-length tenors and
non-positive simple discount factors; N6 the momentum family ignores the synthetic start date; N7 saves hold the
register's writer lock from the existence check to the record; N8 the identity covers contracts, config, store,
baseline features and imported engines; N10 HRP uses the chosen covariance estimator.

## Compatibility notes
PyPortfolioOpt 1.6.0's `HRPOpt` calls a private SciPy constant removed in SciPy 1.18, so HRP is implemented locally
with public SciPy (`frontier.hrp_weights`, checked against inverse variance). PyPortfolioOpt's maximum-Sharpe change of
variables cannot carry a turnover limit; that combination is reported UNSUPPORTED.

## Dependencies
Exact releases (`quant` extra): statsmodels 0.15.0, arch 8.0.0, PyPortfolioOpt 1.6.0, cvxpy 1.9.3, QuantLib 1.44,
lightgbm 4.7.0, verified first in an isolated venv under the lab's existing pins (Python 3.12.14, numpy 2.5.3,
pandas 2.3.3); licences BSD-3, NCSA, MIT, Apache-2.0. Installing them changed no existing package.

## Consequences
Every number an engine shows carries its origin label, its limitations and its capability statuses. No engine places an
order, values a portfolio for the report, approves a strategy or clears an admission gate.

## Scope of the derivatives restriction (owner, 2026-10-17; settles review finding D9 of 55b7a5f)
Owner's wording: "The derivatives restriction applies to trade proposals and execution; theoretical pricing, Greeks,
simulations and research are permitted, without implying instrument availability or trading approval."
So `docs/WORKER_RULES.md` rule 7 ("No shorting, leverage or derivatives") governs what the lab may propose or execute
(proposals, approvals, the paper lane, the ledger). The `options`, `fixed_income` and `derivatives_lab` engines and
the hypothetical pair shorts are research tools on stated inputs: they carry the HYPOTHETICAL label, never produce a
proposal, order or ledger entry, and do not claim that any listed EGX derivative, option chain, borrow facility or
executable price exists.

## Review of 55b7a5f and repairs (2026-10-17)
Independent Opus review (`docs/evidence/quant_platform_2026-10-16/review_55b7a5f/REVIEW.md`): 0 HIGH, 1 MEDIUM, 3 LOW,
5 INFO, repaired in `51b6512` (D1 flat zero rate beyond the last curve node, D2 expiry-independent SVI checks, D3 zero
year fraction refused, D4 numeric choices normalised, D5/D6 conventions stated). D7: every workbench seed (the
experiment's and a synthetic panel's) must be a whole number in [0, 2^63 - 1]; a negative, boolean, fractional or
oversized seed is refused with a validation error before anything is recorded (`workbench.check_seed`). D9: the scope
section above. The derivatives lab row of the matrix now has 53 + 24 tests (`test_quant_review_55b7a5f.py`).
