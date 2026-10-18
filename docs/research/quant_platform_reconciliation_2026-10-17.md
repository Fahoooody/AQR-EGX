# Master prompt versus implementation: reconciliation (2026-10-17)

Source: the owner's assignment "AQR — loader integration and comprehensive quantitative-platform implementation"
(session "AQR loader integration + quant platform build"), its roadmap
(`quant_stack_research_20261016/IMPLEMENTATION_ROADMAP.md`, read only) and DR-011's capability matrix. State: branch
`claude/egx-quant-lab-build-xrej1s` at `e58ee79`. Evidence inventory (Haiku `egx-scout`, read only; gap claims re-checked
by the Opus lead with Grep): notes folder `reconciliation_inventory` summary.

## How to read the status
Two separate questions, never merged:
- **Software status:** IMPLEMENTED (backend + API + GUI + saved reproducible experiments + exports, verified on synthetic
  or DEMO data), PARTIAL (a named requirement is missing or untested), NOT STARTED, or BLOCKED (cannot proceed without an
  external input or owner decision).
- **Real-data status:** for every system below it is **not a validated real-data workflow**. No engine has produced a
  result on admitted EGX data; `production_data_eligible` and `investment_validated` are NO everywhere. A mathematical
  engine, a passing synthetic test or a GUI panel is not evidence of an investment edge.

Common real-data blocker: restricted-historical runs need staged series the application's matrix rates
SUITABLE_LIMITED for close-only research. In the newest home (`data/research_home_v11_candidate_20261016`) an ISIN-wide
BLOCKING `DATE_CONFLICT` (7 Oct quote close vs history close, opened by the collection adapter) blocks COMI and INFI;
price basis is UNKNOWN, the calendar UNVERIFIED and source permission UNDECIDED.

Test counts are `def test` functions (parametrised cases count once).

## Required systems

| System | Software status | Evidence (code, commit) | Tests | Real-data status / gaps |
|---|---|---|---|---|
| Historical-price loader integration (Milestone A) | IMPLEMENTED for the COMI/INFI candidate path | `staging/price_candidate.py`, `staging/candidate_integration.py`, `Store.tx` savepoints, `matrix.isin_event_dates`, API `/api/v1/staging/candidates*`, "Candidate histories" panel; `336719b`, review repairs `83e9f70`; record `docs/evidence/loader_integration_2026-10-16/README.md` | `test_price_candidate_adapter.py` 16, `test_price_candidate_integration.py` 19, `test_candidate_integration.py` 16 (incl. killed-subprocess batch test) | Real run: COMI 707 / INFI 709 imported, raw VERIFIED, re-parse MATCH, 13/13 reconciliation pairs IDENTICAL. **BLOCKED for research use**: the DATE_CONFLICT above; `research_close_only` NOT_SUITABLE; NULL-vs-zero volume exercised on synthetic data only; survivorship bias |
| Momentum backtester | IMPLEMENTED; PARTIAL test coverage | `quant/momentum.py` driving `research/runner.py` (replay, trial register, walk-forward, holdout, DSR in `research/stats.py`); `ac3f16f`, repairs `6efed4a`, `1e4c9e7` | `test_quant_momentum.py` 8, review files; DSR in `test_stats_resampling_and_selection.py` | Gaps: `min_adv_egp`/`liq_window` liquidity screen has no direct assertion; walk-forward fold selection and the momentum-level trial count/DSR are not asserted. Real data: signal study only on SUITABLE_LIMITED panels; replay DISABLED by the execution gate; none available now (blocker above) |
| Mean-reversion pairs backtester | IMPLEMENTED; PARTIAL test coverage | `quant/pairs.py` (statsmodels cointegration, training-only selection, hedge/half-life, two-leg cash, borrow/rebate); `ac3f16f` | `test_quant_pairs.py` 6, review files | Gaps: entry/exit/stop/max-hold thresholds, fixed vs rolling z normalisation and the stability table have no dedicated assertions. Shorts are HYPOTHETICAL research only (DR-011 scope section). Real data: not run; blocked |
| Monte Carlo simulation and risk | IMPLEMENTED; PARTIAL test coverage | `quant/montecarlo.py` (synchronized block bootstrap within gap-free runs, parametric normal/t labelled ASSUMPTIONS, bands, drawdowns, breach frequencies, VaR/ES, historical worst-window and parametric stresses, dependence checks); `ac3f16f` | `test_quant_montecarlo.py` 7, review files | Gap: dependence checks have no dedicated test. Real data: blocked |
| Efficient frontier optimizer | IMPLEMENTED for min variance, target return, HRP and constraints; PARTIAL for max Sharpe; risk budgeting / downside NOT STARTED (roadmap: "where useful") | `quant/frontier.py` (PyPortfolioOpt + CVXPY, Ledoit-Wolf, cash/bounds/turnover, INFEASIBLE/UNDEFINED/UNSUPPORTED, net OOS baselines, local HRP); `6efed4a` | `test_quant_frontier.py` 8 | Gap: max Sharpe is tested only on its refusal paths, never on a successful OPTIMAL solve. Real data: blocked |
| Options pricing and Greeks | IMPLEMENTED (theoretical, hypothetical inputs) | `quant/options.py` (QuantLib European/American, IV inversion, grids, portfolio Greeks, units/conventions); `6efed4a`, repairs `1e4c9e7` | `test_quant_options.py` 27 (parity, analytic limits, finite differences, inversion, convergence) | Not applicable to real data: no listed EGX options or admitted quotes; calibration BLOCKED. Derivatives may be researched, never proposed or executed (DR-011 scope section) |
| Transaction costs | IMPLEMENTED | `quant/costs.py`: modeled fees from the fee profile (owner-flat-egp2, OWNER_MODEL) separate from labelled ASSUMPTIONS (spread, slippage, impact, cash rate, borrow for hypothetical shorts) | `test_quant_core.py::test_costs_separate_modeled_fees_from_assumptions` and engine tests | Fee status stays OWNER_MODEL, not a verified all-in fee; spread/slippage/impact are assumptions, not market terms |
| Chronological out-of-sample evaluation | IMPLEMENTED per engine | momentum via the runner's walk-forward and protected holdout; pairs and frontier training-only fits with a dated test window; factors forward windows from usable returns; ML purged folds and holdout looks (DR-010) | future-input perturbation tests: `test_quant_momentum.py`, `test_quant_pairs.py`, `test_quant_frontier.py`, `test_quant_factors_valuation.py`; `test_ml_workbench.py` | Verified on synthetic/DEMO data only |
| Data-eligibility boundary | IMPLEMENTED | `quant/panel.py::staged_panel` admits only matrix SUITABLE_LIMITED series with their masks and calendar gaps, else `PanelRefused` with the matrix reasons; real-mode register beside, never inside, the home | `test_quant_core.py::test_staged_panel_reads_only_matrix_suitable_series_with_its_masks_and_calendar_gaps`, review files | Working as a gate: it currently refuses the COMI/INFI candidates (blocker above) |

## Other systems of the assignment

| System | Software status | Evidence | Gaps |
|---|---|---|---|
| Factor / fundamentals / macro / ML | PARTIAL | `quant/factors.py`, `quant/valuation.py` (`6efed4a`); LightGBM in `research/ml/models.py`; purged folds, holdout looks and ECE in `research/ml/workbench.py` | Bounded training-only tuning with recorded trials: NOT STARTED at `e58ee79` (DR-010 section 9: "no tuning loop") and the next milestone below. alphalens adapter: NOT STARTED (the roadmap allows an existing equivalent; `factors` covers IC/spread/exposures). Source-grounded document views: not reconciled here (a Library feature exists, not inspected). Fundamentals/macro inputs: no admitted dated sources |
| Fixed income / multi-asset | IMPLEMENTED (hypothetical inputs) | `quant/fixed_income.py` (`6efed4a`, repairs `1e4c9e7`) | `test_quant_fixed_income.py` 30; no admitted quotes |
| Advanced derivatives | IMPLEMENTED (theoretical) | `quant/derivatives_lab.py` (`55b7a5f`, review repairs `51b6512`, seeds `e58ee79`) | XVA, RL, HFT out of scope; calibration BLOCKED |
| Roadmap phase 10: cross-system operational hardening | PARTIAL | experiment register with sha256 artifacts, append-only failed/refused records and retry (`quant/experiments.py`), `egxlab quant verify` | No cross-module reconciliation or monitoring; `quant verify` has no test |

## Next milestone
The earliest required item not started is the ML workbench's bounded training-only tuning with recorded trials
(master prompt system 6), which needs no blocked input. The test gaps above (momentum liquidity and fold selection,
pairs thresholds, Monte Carlo dependence checks, a successful max-Sharpe solve, `quant verify`) are hardening work for
roadmap phase 10. Restricted-historical runs of every engine wait on the DATE_CONFLICT and the admission gates.

## Update: verification milestone (2026-10-17, after `0d05878`)
SYNTHETIC EVIDENCE ONLY: these tests check the engines' mechanics against independent expectations. They validate no
investment performance, edge or data. `tests/unit/test_quant_verification.py` has 43 cases, written by `egx-implementer`
(sonnet) and reviewed by `egx-reviewer` (opus: 0 HIGH, 0 MEDIUM, 7 LOW, 2 INFO; record
`docs/evidence/quant_platform_2026-10-16/review_verification/REVIEW.md`). No engine defect was found and no engine code
changed. The gaps listed above close as follows:

| Gap | Now | Independent expectation |
|---|---|---|
| Max Sharpe only tested on refusals | CHECKED | closed-form tangency portfolio (interior); brute-force simplex grid with a binding cap; bounds, sum and cash sleeve end to end |
| Momentum liquidity screen | CHECKED | median traded value known by construction; `>=` boundary; median distinct from mean and min; window includes the decision session |
| Momentum walk-forward fold selection | CHECKED | ordered, non-overlapping folds; perturbing data after a fold's test start leaves earlier selections unchanged (not vacuous); a dominant variant is selected in every fold |
| Pairs thresholds | CHECKED | exact-boundary entry, exit (one-sided crossing), stop and max hold in both directions; next-session fills; hedge-ratio quantities; fees (EGP 2 per order), spread/slippage and borrow by hand |
| Monte Carlo dependence | CHECKED | cross-correlation within 0.01; block bootstrap lag-1 autocorrelation = phi(1 - 1/L) (L = 10 and 1); parametric generators i.i.d.; no block across a gap or withheld return |
| `egxlab quant verify` | CHECKED | exit 0 when clean; exit 2 naming the experiment and artifact for a flipped, appended or deleted file or an edited stored hash, in every damaged experiment |

Mutation evidence (each credited only after a passing baseline): the worker's 10 mutants and the reviewer's 10 were
killed, except two survivors (median -> min, verify stopping at the first damage). After the test fixes, the lead
re-ran both on a scratch copy and both are now killed.

Limitations recorded, engine wording or behaviour unchanged (an edit changes the engine's hash and its experiment ids,
so these wait for an engine change with a version bump):
- frontier summary return, volatility and max weight describe the risky sleeve, not the portfolio with cash;
- the pairs docstring/help say "exit when |z| <= exit_z" and "after max_hold sessions", while the code exits on a
  one-sided crossing and fills one session after the max-hold signal;
- `quant verify` detects damaged artifacts, not a consistent rewrite of artifact and record (record `payload_hash` is
  not checked).

Remaining partial items from the table above: frontier risk budgeting / downside methods, the alphalens decision and
source-grounded document views (system 6), and every real-data status (blocked; see
`docs/research/comi_infi_blockers_plan_2026-10-17.md`).

## Update 2026-10-18: research home v12 and corporate-action intake
- **Real-data blocker.** The DATE_CONFLICT named above as the common real-data blocker is resolved for research in a
  new home, after the owner-approved calendar correction (`40e9fb8`).
  - Research home v12 (`docs/evidence/research_home_v12_2026-10-18/README.md`) has 0 DATE_CONFLICT issues and 21
    ISINs SUITABLE_LIMITED for close-only research, including COMI, INFI and ARAB.
  - Admission is unchanged (NOT_ADMITTED), and no engine has yet run on these series.
- **Restricted-historical testing** is now possible but not done. The corporate-action intake (`docs/research/corporate_action_evidence_intake_2026-10-18.md`)
  recommends pinning series and capture lineage in staged panels first (backlog item 1).
