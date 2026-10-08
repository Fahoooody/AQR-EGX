# DR-006 Research evaluation runner (Quant Evaluator)

Status: proposed (worker) · Code: `research/runner.py` · Tests: `test_research_runner.py`, `test_research_trials_complete.py`

## What it does
- `run_hypothesis(store_ro, writer, hypothesis, config=, seed=, code_revision=)` refuses non-FROZEN hypotheses and
  non-restricted formulas (`features.spec`). Both cases are recorded as ERROR trials. It reads only through `store_ro`
  (can be `Store.open_readonly`) and writes TrialRecords only through `writer` via `research.registry`.
- Each grid variant is one trial: a long-only top-k equal-weight strategy. At every `rebalance`-th session the factor is
  computed from `bars_asof(cutoff = 23:59:59 Cairo of that session, knowledge=config)`. Eligible securities are in
  `identity.master.universe` (LISTED that day), have a bar with volume at the session, and have a median traded value
  of at least `min_adv_egp`. Orders are filled by `execution.replay` at the next eligible session (costs, lot,
  participation cap, available/settled cash), and corporate-action events are derived through `ledger.book`. The
  Decimal book is marked to closes each session (last known close when there is no bar, and this is flagged).
  The result is a float daily net return series.
- Selection is a purged walk-forward (`validation.purged_walk_forward`, label horizon 1 session). For each fold it
  picks the variant with the best training Sharpe. OOS returns are the concatenated test segments of the selected
  variants. One more trial records the selection: SUCCEEDED if all gates pass, else FAILED with the failed gate
  names. Any exception becomes ERROR with its text.
- Metrics: `oos_sessions`, net mean/vol/Sharpe (per session, plus annualised ×√252), `max_drawdown`, annualised
  turnover, block-bootstrap CI of the mean (`stats.bootstrap_ci`, seeded), `dsr` (n_trials = every family trial
  including errors and this one; variance computed from the variant Sharpes in the family), and `net_mean_2x_cost`
  (selected variants re-run with a copied RuleBook whose commission/fee/tax rates and minimums are scaled). The
  capacity note gives average and maximum participation.
- Final holdout (`holdout_sessions`) is read through a `HoldoutGuard` only if `evaluate_holdout` is set. Accesses are
  counted across the family (`used_holdout` trials), so a second look sets `holdout_accesses=2` and fails the gate.
- `knowledge="available"` is allowed only as labelled retrospective research. It is written to TrialRecord.config and
  split_spec (`labelled_retrospective: true`).

## What it cannot tell you
- DEMO data is synthetic and FIXTURE rules (commission, fees, tax, T+2, 10% participation) are assumptions, not
  verified EGX terms. Numbers from them are not evidence, and the trials carry `origin=DEMO`.
- Retrospective `available_at` runs are not decisions the system actually issued (those need `recorded`).
- Fills are modelled from daily OHLCV and cannot prove intraday execution. Unfilled remainders expire at segment end.
  Switching variants between folds has no modelled transition cost. Delisted or suspended holdings stay marked at
  their last close until they can be sold.
- Factors use raw quoted prices: splits and dividends distort price-based factors (the ledger is adjusted, the signal
  is not).
- The DSR assumes independent trials and i.i.d. returns. The SR it deflates is OOS, while the trial variance comes
  from full-period variant Sharpes. Gates are necessary checks, not proof of future returns.

## Addendum 2026-10-08: what the selection trial is evidence for (`evidence-binding/1`)
- **Multi-variant grids.** A grid with more than one distinct variant produces a `STITCHED_SELECTION_DIAGNOSTIC`. It
  concatenates the per-fold test segments of independently simulated variants. It is research evidence about a selection
  procedure. It is neither evidence for the last fold's `deployable_params` (chosen using the earlier test segments) nor
  a continuous-policy result. Its packet is kept, but `registry.approve` refuses it.
- **Single-variant grids.** Only a single distinct variant is a `FIXED_CANDIDATE` that a static approval can rest on.
- **Binding.** Approval now re-derives identity, specification, metrics, gates and hashes from the stored selection trial
  (`research/strategy_binding.py`).
- **Continuous replay.** The continuous-book replay that would evaluate an adaptive policy is specified in DR-009. It is
  not implemented.
