# egx-reviewer: commit 6efed4a (parent ac3f16f)

Reviewer: egx-reviewer (Opus), read-only. Code ran on a copy (`git archive 6efed4a` into `review_6efed4a/tree`,
`PYTHONPATH=tree/src`, `egxlab.__file__` printed in every probe). No repo, git, data, home or collector writes.
Probes: `probes/probe_{demo,deps,frontier,options,fi,fi2,ml,cli,misc}.py` (outputs in `out_demo/`, `out_cli2/`).
Focused tests of the change pass on the copy: 134 passed (review_ac3f16f, definition_min_factor, frontier,
factors_valuation, ml_lightgbm, options, fixed_income). Full suite not run (lead ran it).

## Findings

### N1 MEDIUM, CONFIRMED: the DEMO momentum replay is now always refused
`src/egxlab/quant/panel.py:300-316` (demo panel now masks the demo split and rename) + `src/egxlab/quant/momentum.py:224`
(replay refuses any withheld return).
- Probe (`build_demo(seed=7, sessions=260)`): demo panel withholds DEMO-FXE 2024-06-19 (split) and DEMO-FXC 2024-07-08
  (rename). `run_experiment("momentum", {"kind": "demo"}, {"signal": "cross_sectional"})` -> REFUSED "the panel withholds
  returns ... use mode=signal_study". The default mode (replay) therefore no longer runs on any standard demo home,
  although the DEMO replay runs on the store, whose ledger applies the actions itself. DR-011's matrix still says
  "demo replay checked in the browser". Fails closed.
- Fix: for DEMO replays exempt masks that come from DEMO corporate actions the ledger applies (refuse only unexplained
  jumps), or apply the refusal only to panel-return engines. Optionally mask only share-changing actions (RENAME is
  not; widening is harmless).

### N2 MEDIUM, CONFIRMED: American implied volatility with the default binomial engine fails whenever rate != dividend yield
`src/egxlab/quant/options.py:275-276`. The bracket check evaluates CRR at MIN_VOL=1e-4. There the CRR up-probability
is outside [0, 1] whenever |r - q|·dt > sigma·sqrt(dt), and QuantLib raises `RuntimeError: negative probability`.
- Probe: r=0.05, q=0.02, put K=95, `implied_vol(..., exercise="american")` (binomial_crr): RuntimeError. With FD:
  0.25 (correct). With r=q=0.03 on CRR: 0.25. The engine defaults (rate 0.05, q 0, binomial_crr) hit this, so
  `run()` records FAILED instead of an implied vol or a refusal.
- Fix: start the bracket at a CRR-valid vol (> |r-q|·sqrt(T/steps)), or treat the RuntimeError at the low end as
  "price above f(low)", or invert on the FD engine.

### N3 MEDIUM, CONFIRMED (API) / PLAUSIBLE (GUI): LightGBM's float parameters cannot be submitted
`src/egxlab/api/contracts.py:379` (`params: dict[str, StrictInt | StrictStr]`) and `web/src/terminal/panels/ml.tsx:291-292`
(every non-choice parameter must be a whole number).
- Probe: `MLRunIn(model_id="lightgbm", params={"learning_rate": 0.1})` raises a validation error. Only the string
  "0.1" is accepted. The GUI rejects the default `learning_rate` 0.05 and `subsample` 0.8 ("enter a whole number"),
  so the matrix's "GUI YES (existing ML panel)" for LightGBM does not hold. This is from reading the code; I did not
  check it in a browser.
- Fix: accept StrictFloat in MLRunIn params (the catalogue's Pydantic bounds still apply) and allow decimal entry for
  float parameters in ml.tsx.

### N4 LOW, CONFIRMED: theta is not "per calendar day" under 30/360
`options.py:224-226` (European: annual theta x `yearFraction(v, v+1)`), `:235-242` (American: +/-1 calendar day).
- Probe (ATM call, 180 days): European theta/day is -0.02625 on 2026-10-15 but **0.0** on 2026-10-30. The 30/360
  fraction from the 30th to the 31st is 0. American theta is -0.0131 on 10-30 and 03-31 (halved) and -0.0525 on 02-28
  (doubled).
- Fix: scale by a fixed 1/365 (or 1/360) day convention and state it, or refuse 30_360 for options.

### N5 LOW, CONFIRMED: FX forward edge inputs give nonsense or a crash instead of a refusal
`src/egxlab/quant/fixed_income.py:286-303`.
- Simple convention, base_rate -0.5, 730 days: DF_base = inf, forward = inf. Quote_rate -0.5, 1000 days: forward
  -16.67. Both are accepted.
- 30_360 with a 1-day tenor from the 30th: year fraction 0, so `ZeroDivisionError`. The run is recorded as FAILED,
  not refused.
- Fix: refuse when 1 + r·t <= 0 (simple) or t <= 0.

### N6 LOW, CONFIRMED: the momentum family (F7) can still be escaped by a trivial generator change
`momentum.py:116-123`. `family_for` drops `n_sessions` but keeps `start`. `synthetic_panel(seed=1, ...)` with start
2024-01-07 or 2024-01-08 gives identical values but different families (`d3aac4f992de` vs `16d8a59a140a`), so DSR
trial counts and holdout reads reset. The seed is also part of the key, which is defensible. The impact is limited to
synthetic data.
- Fix: drop `start` (and, if wanted, `seed`) from the family key.

### N7 LOW, PLAUSIBLE: the concurrent-save repair is partial
`src/egxlab/quant/experiments.py:111-129`. A second identical save that finds the first save's completed folder moves
it aside as `.orphan{pid}` (threads share the pid) and writes its own files. It then returns the first record, whose
sha256 values refer to the first save's bytes. If the two saves' bytes differ (e.g. `seed=None` engines), every read
of that record fails as a Conflict. Two threads moving to the same `.orphan{pid}` name nest folders.
- Fix: a per-experiment-id process lock around run+save, so the folder move is reached only after a crash.

### N8 INFO: experiment-id dependency lists are nearly complete
Probe of the import closure: momentum's hashed files miss `config.py`, `contracts.py`, `db/store.py` and
`features/baseline.py`. `fixed_income` imports `evaluation_date` from `quant/options.py`, but `ENGINE_DEPS` has no
`fixed_income` entry. Fix: add them.

### N9 INFO: float floor changes hashes of any stored integer floor
`execution/definition.py:101-102`. A definition or binding stored with `min_factor: 0` (int) now hashes differently if
recomputed. Equality checks still pass (0 == 0.0), and momentum always stored 0.0. This only matters if such a record
exists.

### N10 INFO
- `frontier.hrp_weights` uses the sample covariance whatever `covariance` is chosen. The summary does not say so.
- daily-lane/1 still does not list a MIN_FACTOR difference (always unsupported anyway, as noted in F1).
- T-bill accepts negative discount yields (price > 100), which is within the stated bounds.

## Claims

| # | Claim | Verdict | Basis |
|---|---|---|---|
| 1 | `param_projection` is the only projection for definition bodies and both binding bodies | CONFIRMED | grep: no other `PARAM_KEYS` projection; `strategy_binding.py:163,212` use it; its local `PARAM_KEYS` (line 65) is unused for identities |
| 1 | bodies/identities without a floor unchanged | CONFIRMED | probe: projection equals the old dict; tests pass (int floors: N9) |
| 1 | benchmark warm-up = strategy's | CONFIRMED | `bench_expr` + test_f3 passes on the copy |
| 1 | signal/factor windows never bridge gaps or masks | CONFIRMED | probe: gap and mask windows are NaN for cross_sectional, trend_ma and factor momentum/reversal |
| 1 | pairs refuse masked test windows | CONFIRMED | test_f5 passes; code `pairs.py:307-312` |
| 1 | experiment id changes with runner/definition/replay code and the demo store | CONFIRMED / PARTLY | deps hashed; the store digest is in provenance, which is in `digest()`; small omissions (N8) |
| 1 | failed attempts retried | CONFIRMED | `.failedN` ids; test_f8 passes; concurrency partial (N7) |
| 1 | real-mode register outside home (API and CLI) | CONFIRMED | CLI probe in real mode: home holds only its sentinel, register in `<home>_quant_workbench`; API uses the same helper (read + test_f12) |
| 1 | MC initial cost; gap-free autocorrelation | CONFIRMED | test_f13; `_acf1_runs` over `valid_blocks` (read) |
| 1 | F7 one family per source | PARTLY | `start` still splits families (N6) |
| 2 | demo panel applies the matrix mask policy | CONFIRMED | probe: split and rename withheld via `masked_sessions`; side effect: DEMO replay refused (N1) |
| 3 | frontier training-only | CONFIRMED | probe: tripling test-period closes leaves weights unchanged (max dw 0.0) |
| 3 | bounds, cash, turnover, long-only hold | CONFIRMED | probe: sums 1, within bounds, turnover <= limit, cash sleeve applied |
| 3 | infeasible/undefined/unsupported reported, never relaxed | CONFIRMED | probe: target return, target volatility, bounds INFEASIBLE; rf 1.0 UNDEFINED; max_sharpe + turnover and HRP + bounds UNSUPPORTED |
| 3 | local HRP correct | CONFIRMED | identical to an independent reference implementation; 2 assets = inverse variance |
| 3 | OOS baselines pay costs; masked rows excluded and counted | CONFIRMED (read + summary counts) | same `wealth_paths` for every portfolio |
| 4 | options prices and Greeks with units | CONFIRMED / PARTLY | European = closed-form BSM to 1e-8 in all six outputs; American CRR plausible (put premium > 0, call ~ European); 30/360 theta wrong (N4) |
| 4 | IV inversion and refusal | PARTLY | European roundtrip exact and refusal outside bounds; American CRR inversion crashes (N2) |
| 4 | evaluation date restored | CONFIRMED | probe: 2020-01-01 survives exceptions and nested runs |
| 4 | bond clean/dirty/accrued, yield, duration, convexity, DV01 | CONFIRMED | closed form to 1e-14; yield roundtrip; cash-flow PVs sum to dirty price; face 1000 rescaled |
| 4 | T-bill yields | CONFIRMED | discount, money-market and bond-equivalent (Treasury quadratic) match formulas |
| 4 | FX forward quote direction | CONFIRMED | forward = S·exp((rq-rb)T); edge inputs (N5) |
| 4 | curve tools | CONFIRMED | DF, zero rate, forward and par yield checked on 2 nodes |
| 4 | sentinels cannot be confused with real inputs | CONFIRMED | -1 yield/discount and 0 price are not meaningful inputs; -0.99 yield is treated as a given input; "neither given" is labelled in quote_basis |
| 5 | causal factors, IC/spread, exposures | CONFIRMED (read + gap probe) | previous-session factor for the long-short; forward windows from usable returns only |
| 5 | DCF/DDM/multiples arithmetic; Gordon condition | CONFIRMED (read + tests) | r <= g refused; mid-year terminal discounting consistent |
| 6 | LightGBM training-only, deterministic, bounded; ECE correct | CONFIRMED | probe: identical repeats; test rows do not change the fit; out-of-bound and fixed keys refused; ECE equals an independent computation |
| 6 | DR-010 pilot otherwise unchanged | CONFIRMED (read) | only `metrics` (ECE) changed in the ML workbench; parameter entry gap (N3) |
| 7 | CLI runs never write the home in real mode | CONFIRMED | probe (valuation, frontier, momentum replay in real mode) |
| 7 | verify detects tampered artifacts | CONFIRMED | an appended byte and a deleted file are both reported, exit 2 |

Tool calls: about 42.
