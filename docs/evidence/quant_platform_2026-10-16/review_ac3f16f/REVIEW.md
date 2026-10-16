# egx-reviewer: commit ac3f16f "Quant platform (DR-011)" (parent 83e9f70)

Reviewer: egx-reviewer (Opus), read-only. All code was run on a copy (`git archive ac3f16f` into `review_ac3f16f/tree`,
`PYTHONPATH=tree/src`, with `egxlab.__file__` checked in every probe). The repository, git state, data, homes and the
collector were not touched. Probes: `probe_identity.py`, `probe_momentum.py`, `probe_masks.py`, `probe_impl.py` (outputs
under `out_m1/`, `out_i/`). The change's own focused tests pass on the copy: 46 passed (definition_min_factor,
quant_momentum, quant_pairs, quant_montecarlo, quant_core, api_quant).

## Findings

### F1 MEDIUM, CONFIRMED: the walk-forward evidence binding drops `min_factor` from the strategy identity and the spec
`src/egxlab/research/strategy_binding.py:212` (also `:163`) projects params on its own `PARAM_KEYS` (no `min_factor`).
- Scenario: `egxlab research evaluate --config '{"params": {"min_factor": 0.0}}'` (CLI `cli.py:216`, the config is
  free JSON, `runner._expand_grid` merges any key). Before this commit the key did nothing; now `simulate_variant` applies
  the floor (`runner.py:341`), but `derive()` gives the same `strategy_identity` as the same strategy without the floor
  (probe: both `sid_801f48d3f01047c4b7609402`, unit FIXED_CANDIDATE, no problems). `strategy_spec()` and the approval
  record name parameters without the floor, so an approval can name a strategy other than the one evaluated.
  Daily use is still refused (daily-lane/1 always lists LIQUIDITY_FILTER/SIZING differences), so no wrong proposal is
  produced; the defect is in identity and provenance.
- Smallest fix: one helper in `strategy_binding` that projects params exactly like `DEF.definition` (PARAM_KEYS plus
  `min_factor` only when not None), used at `:163` and `:212`. Absent: every existing identity unchanged. Also list
  `MIN_FACTOR` as a daily-lane/1 difference (or refuse `min_factor` outside continuous evidence).

### F2 LOW, CONFIRMED: daily-lane/2 never runs a `min_factor` definition (fails closed with a misleading reason)
`strategy_binding.py:163` (spec `params` without the floor) vs `:426` (`body.params != spec.params`).
- Scenario: continuous FIXED_CANDIDATE with `min_factor=0.0`: the identity covers it (through `definition`) but
  `daily_lane_support` returns `supported: False, DEFINITION_MISMATCH`. The same body without the floor is supported.
  So the claim that the daily lane applies the floor identically is not true in practice: such a strategy can never be
  used. It fails closed, so the severity is LOW.
- Fix: the same helper as F1 (spec params then equal the definition's params).

### F3 MEDIUM, CONFIRMED: the momentum benchmark and the excess return use a different window from the strategy
`src/egxlab/quant/momentum.py:268-272, 280`. `BENCH_EXPR` has lookback 1, so the benchmark replay starts trading
about `lookback` sessions before the strategy's first decision. `bench = perf(beq)` uses that longer span. The curve
is reindexed onto the strategy's sessions, so it starts already invested.
- Probe (5 assets, 260 sessions, lookback 40): at the strategy's first session the benchmark curve is already 1,014,408,
  not 1,000,000. `benchmark_total_return` is 0.2263 (own span) against 0.2089 over the strategy's window.
  `excess_total_return_vs_benchmark` is reported as -0.0314; over the same window it is -0.0140.
- Fix: give the benchmark the same warm-up (e.g. `ts_mean(close, window=lookback)` or the same expression's lookback)
  so both books start flat at the same first decision. At minimum, compute `bench` on `beq.reindex(eq.index)` and
  rebase it.

### F4 MEDIUM, CONFIRMED: signal-study signals bridge interior gaps and withheld (masked) returns
`momentum.py:319-324`. `np.log(c.shift(skip) / c.shift(lookback))` looks only at the two endpoints, and `trend_ma`'s
rolling mean ignores masks. The docstring says "NaN where the window has a gap", which is not what the code does.
- Probe: a gap at session 10 and a masked 2:1 level break at 15 inside the lookback window. The cross-sectional signal at
  19 is -0.605, where the true move excluding the break is +0.088. The `trend_ma` signal at 17 is -0.316 across the
  masked break. Forward windows are correct (NaN when they touch the mask).
- Impact: staged real data, the only real-data use of momentum, carries exactly these masks (provider ex-dates,
  unexplained jumps). Rank IC, hit rate and top-minus-rest are computed on contaminated signals.
- Fix: build the signals from `panel.log_returns()` (a rolling sum over the [t-lookback+1, t-skip] returns with full
  `min_periods`). For `trend_ma`, return NaN when any masked or missing return falls in the window.

### F5 MEDIUM, CONFIRMED: pairs P&L is booked across a masked level break in the test window
`src/egxlab/quant/pairs.py:185-259`. The training window excludes masks (`_clean_window`), and signals skip only the
masked session itself. Marks and P&L still run straight through the masked return, and later signals use the broken
levels.
- Probe: a selected pair with an open position and a masked 2:1 drop on one leg. Equity on that session is 1,261,981
  against 1,010,927 without the break (+25% fake gain). Final equity is 1,271,143 against 1,042,999. Pairs accepts
  staged panels.
- Fix: refuse (like the momentum replay) when a selected pair has any withheld return in the test window. Otherwise,
  close or withhold the pair at the mask and report the result as incomplete.

### F6 MEDIUM, CONFIRMED: the experiment id does not cover the code and data the momentum replay actually runs
`src/egxlab/quant/workbench.py:135-151, 218`. `implementation()` hashes only `quant/{panel,costs,experiments,
workbench,<engine>}.py`. Momentum's real engine is `research/runner.py`, `execution/definition.py`, the replay, the
ledger and the feature operators. `code_revision` ("unknown" from the API) is not part of the id.
- Probe: in a copy, the floor test in `definition.rank` was changed. `implementation()` stayed the same (`833af3c8...`)
  and the experiment id stayed the same (`qx_de42a919...`), but the result changed (58 trades / +2.13% became 55 /
  +1.43%). Against the existing home the API path returns the stale record as "Already recorded (same inputs)".
- PLAUSIBLE, same root cause: a DEMO replay reads the demo store itself (OHLC opens, rules, actions, the universe, the
  available-clock versions), while the panel digest covers only the latest-recorded closes and volumes. A rebuilt demo
  home with the same closes but different rules or actions returns the stale record.
- Fix: let an engine declare its dependency modules (momentum: runner, definition, replay, fees, features). Hash them
  into the implementation, and hash the replay store's context manifest (rules, actions, availability) into the id for
  DEMO replays.

### F7 LOW, CONFIRMED: momentum family and holdout counting can be escaped by a trivial panel change
`momentum.py:228`. The family is `signal + panel.digest()[:12]`.
- Probe: the same generator and seed with 259 instead of 260 sessions gives a fresh family: `holdout_accesses` is 1 again
  and `n_trials_family` is 2 again. A different signal on the same panel is a separate family too. DSR trial counts
  and holdout reads count only within one exact panel and one signal. The impact is limited (synthetic/demo only, no
  approval path).
- Fix: key the family on the data source rather than the exact digest (synthetic generator parameters without
  `n_sessions`/subset, or "demo home"), and put the three momentum signals in one family. Alternatively, report the
  trials across all quant-momentum families on the same source.

### F8 LOW, CONFIRMED: a transient FAILED run is sticky forever
`workbench.py:221-223`, `experiments.py:93-95`. A run that fails once (probe: one injected `OSError("database is
locked")`) is stored as FAILED. Every retry with the same inputs returns that record without calling the engine
("Not recomputed"). Concurrent quant runs make this realistic (both open `trials.sqlite` for writing).
- Fix: return the stored record only when it is SUCCEEDED or REFUSED. Record a retry of a FAILED run as a new
  attempt (e.g. an attempt number in a separate attempt record) without changing the id of a success.

### F9 LOW, PLAUSIBLE: concurrent identical runs race on the artifact folder
`experiments.py:109-117`. There is no lock around run and save (the `write()` endpoint runs in a threadpool). The tmp
folder name uses only the pid, so two threads share it: thread 2's `rmtree(tmp)` can delete thread 1's half-written
folder, or move thread 1's `final` folder aside as `.orphan`. Thread 2's `put` then raises IdempotencyConflict
(`created_at_utc` differs) and the user sees a 500 error.
- Fix: a process lock around `run_experiment` for one id, and a tmp name that includes a uuid or thread id.

### F10 LOW, PLAUSIBLE: cost assumption edge cases
- `costs.py:75`: `borrow_bps_annual - short_rebate_bps_annual` can be negative, so a short earns money, against "a short
  is never assumed free". Fix: reject a rebate larger than the borrow rate, or floor the net cost at 0.
- `pairs.py:195-198`: idle cash, including short proceeds, earns `cash_rate_annual` while the short also earns the
  rebate, so the proceeds are credited twice. Fix: exclude short proceeds from the cash-rate base when a rebate is set.
- `momentum.py:259`: the momentum replay silently ignores `impact_bps_at_full_volume` and `cash_rate_annual`. They
  are still recorded in the costs and in the id. Fix: refuse non-zero values, or state in the limitations that they
  are ignored.

### F11 INFO, CONFIRMED: `min_factor` 0 and 0.0 give different definition ids
They are the same floor but get distinct identities. Momentum always passes 0.0. Fix if wanted: store
`float(min_factor)`.

### F12 INFO: in real mode the quant register is created inside the configured real home
`api/quant_view.py:47` creates `<home>/quant_workbench/` with `quant.sqlite`, `trials.sqlite` and `replay_homes/`. The
ledger DB is never written, and DR-011 states this location. Still, CLAUDE.md protects research homes ("never edit an
old one"), and this adds files to the owner's real home. The owner should confirm this is acceptable; otherwise use a
sibling folder.

### F13 INFO: Monte Carlo details
`montecarlo.py`:
- The initial allocation pays no fee or spread under either policy.
- `hist_port_acf1` and `hist_port_sq_acf1` are computed on `complete_rows`, which concatenates rows across gaps and masks.
  This diagnostic adjacency is false.
Neither affects the scenarios themselves.

## Claims

| # | Claim | Verdict | Basis |
|---|---|---|---|
| 1 | `min_factor` absent: every body, `definition_id` and ranking unchanged | CONFIRMED | probe: absent and None bodies equal the old construction; same id |
| 1 | present: part of the identity | PARTLY | definition body and continuous binding yes; walk-forward binding no (F1) |
| 1 | applied identically by the runner, the continuous replay and daily-lane/2 | PARTLY | runner and continuous use `DEF.rank` with the body params (read); daily-lane/2 refuses floor definitions (F2) |
| 1 | cannot be injected to make a stored approval's binding match a different strategy | PARTLY | the stored trial hash pins the binding, but floor and no-floor walk-forward strategies share one identity (F1) |
| 1 | `_check_params` validates it | CONFIRMED | code; tests pass |
| 1 | `_Run.events`/`equity` display only, no metric or trial changed | CONFIRMED (read) | references to existing locals, never serialised |
| 2 | runner unchanged; next-session fills; no look-ahead | CONFIRMED | read; the change's look-ahead test passes on the copy |
| 2 | available clock legitimate for generated bars and labelled | CONFIRMED (read) | `available_at` is the session close (15:30 Cairo); summary label |
| 2 | DEMO read-only; trials in `<qhome>/trials.sqlite` | CONFIRMED (read) | |
| 2 | family counting across experiments (DSR, holdout) | PARTLY | only within one exact panel and signal (F7) |
| 2 | staged and masked panels refused for replay | CONFIRMED | code; tests |
| 2 | benchmark uses the same replay and costs | PARTLY | same replay and costs, but a different window (F3) |
| 2 | spread and slippage applied only as a separate labelled series | CONFIRMED (read) | impact and cash rate silently ignored (F10) |
| 2 | signal study: causal signals; forward windows never bridge | PARTLY | forward windows CONFIRMED; signals bridge gaps and masks (F4) |
| 3 | returns never bridge a gap or mask | CONFIRMED | probe |
| 3 | `staged_panel` admits only SUITABLE_LIMITED and applies the masks | CONFIRMED (read), not run | masks are always bar sessions (`matrix.masked_sessions`), so none is dropped |
| 3 | digest covers everything engines read | PARTLY | not for DEMO replays, which read the store (F6) |
| 4 | id covers engine source, panel, params, seed, costs | PARTLY | only quant files; runner and definition changes are not covered (F6) |
| 4 | repeats are no-ops | CONFIRMED | but failures are sticky too (F8) |
| 4 | artifacts write-once, sha256-verified on read and export | CONFIRMED (read) | race in F9 |
| 4 | refused and failed runs recorded | CONFIRMED | validation refusals are not recorded, and the message says so |
| 5 | training-only selection and hedge; both legs together; cash reconciliation; borrow required; HYPOTHETICAL | CONFIRMED (read) | |
| 5 | (implied: masks never bridged) | NOT CONFIRMED | P&L across a masked break (F5) |
| 6 | Monte Carlo blocks, VaR/ES, rebalancing arithmetic, t covariance, seeding | CONFIRMED (read; tests) | minor INFO (F13) |
| 7 | quant-run token and origin guarded; separate register only; demo only in demo mode, staged only in real mode with a staging home; exports verify sha256; no orders, recommendations or approvals | CONFIRMED (read; API tests pass) | not checked in a browser; location note (F12) |

Tool calls: about 44.
