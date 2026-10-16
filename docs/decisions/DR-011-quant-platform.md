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

## Capability matrix (2026-10-16)
| Engine | Backend | GUI | Synthetic verified | Restricted historical | Production data | Investment validated |
|---|---|---|---|---|---|---|
| Momentum (`momentum`) | YES | YES | YES (8 tests; demo replay checked in the browser) | signal study only (replay DISABLED by the execution gate) | NO | NO |
| Pairs (`pairs`) | YES | YES | YES (6 tests) | not run; shorts HYPOTHETICAL | NO | NO |
| Monte Carlo / risk (`montecarlo`) | YES | YES | YES (7 tests) | available only on SUITABLE_LIMITED panels | NO | NO |
| Efficient frontier | not started | | | | | |
| Options and Greeks | not started | | | | | |
| Factor / fundamental / ML | not started (DR-010 ML pilot exists) | | | | | |
| Fixed income / FX | not started | | | | | |

"Restricted historical" depends on staged data the matrix admits for close-only research; in the newest home
(`research_home_v11_candidate_20261016`) a BLOCKING DATE_CONFLICT blocks COMI and INFI.

## Dependencies
Exact releases (`quant` extra): statsmodels 0.15.0, arch 8.0.0, PyPortfolioOpt 1.6.0, cvxpy 1.9.3, QuantLib 1.44,
lightgbm 4.7.0, verified first in an isolated venv under the lab's existing pins (Python 3.12.14, numpy 2.5.3,
pandas 2.3.3); licences BSD-3, NCSA, MIT, Apache-2.0. Installing them changed no existing package.

## Consequences
Every number an engine shows carries its origin label, its limitations and its capability statuses. No engine places an
order, values a portfolio for the report, approves a strategy or clears an admission gate.
