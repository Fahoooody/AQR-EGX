# egx-reviewer: commit 55b7a5f (parent 6efed4a), reviewed at HEAD 26dc9c7

Reviewer: egx-reviewer (Opus), read-only. The code ran on copies: `git archive HEAD` into `review_55b7a5f/tree` for
probes, and into `review_55b7a5f/tree_mut` (src, tests, third_party, config, fixtures) for mutation. Every probe used
`PYTHONPATH=<copy>/src` and printed `egxlab.__file__` (the copy). There were no repo, git, data, home, collector or
network writes. Probes: `probes/probe_num.py` (`out_num.txt`), `probes/probe_curve_asian.py` (`out_curve_asian.txt`),
`probes/probe_choice.py` (`out_choice.txt`) and `probes/mutate.py` (`out_mutation*.txt`, `mutation_results*.json`).
Baseline: `tests/unit/test_quant_derivatives_lab.py` gives 53 passed on both copies. The full suite was not run (the
lead runs it).

`derivatives_lab.py` is byte-identical at 55b7a5f and HEAD. Of the shared code that 1e4c9e7 changed, the lab uses
`options.Market`, `year_fraction`, `price`, `evaluation_date` and `VOL_POINT`, and none of them changed. The `greeks`
theta and `implied_vol` changes are not called by the lab. The `fixed_income._fx_point` change is not imported. The
`experiments.save` lock is engine-agnostic. 1e4c9e7 also added `ENGINE_DEPS["derivatives_lab"]` (see D8).

## Findings

### D1 MEDIUM, CONFIRMED: the stated zero curve is not flat beyond its last node, although the code says it is
`src/egxlab/quant/derivatives_lab.py:324-326` (docstring: "flat beyond the last, the conventions of
`fixed_income.curve_table`") and `:338-339` (`ql.ZeroCurve(..., ql.Linear(), ...)` + `enableExtrapolation()`).
- QuantLib's `ZeroCurve` extrapolates with a flat *instantaneous forward* equal to the last node's forward, not with a
  flat zero rate. `fixed_income.curve_table` never extrapolates (its grid stops at the last node), so the "same
  conventions" claim says nothing about this region.
- Probe (`out_curve_asian.txt`): nodes [1y 5%, 2y 6%] give a zero rate of 7.20% at 5y and 7.87% at 30y, not 6%. On the
  default stated curve (last node 10y at 6.1%) the zero rate is 6.23% at 30y. A 30y payer swap on the default curve has
  a fair rate of 6.367%. With an explicit flat node beyond 10y it is 6.272%, a 9.6 bp difference (NPV 48,806 vs
  36,360 on 1e6). An inverted stated curve inside the bounds (nodes 1y 0.5, 2y -0.5) gives NPV -5.2e9 on notional
  1e6 for the 5y default swap.
- `swap_tenor_years` allows up to 50 and the default curve ends at 10y, so every stated-curve swap longer than its
  last node is valued on a convention the result does not state. The limitations (`:122-123`, "linear-on-zero-rates
  curve") and the `curve` summary/units (`:389-390`, `:530`) do not mention the extrapolation. The test
  (`test_the_stated_curve_uses_the_fixed_income_curve_conventions`) checks only up to 5y with a 10y last node.
- Smallest fix: make extrapolation actually flat in the zero rate by appending a node at, for example,
  max(tenor_years, last) + 1y (or 100y) with the last rate before building the `ZeroCurve`. Alternatively, refuse a
  swap whose final payment lies beyond the last node. Add a regression at 30y on the default curve.

### D2 LOW, CONFIRMED: the "4/T" bound is applied to total-variance SVI parameters and reports false arbitrage for T > 2
`derivatives_lab.py:217-219`, `:232`, `:235-236`; units `:503`; test `tests/unit/test_quant_derivatives_lab.py:108-110`.
- Gatheral's `b(1+|rho|) <= 4/T` is the condition for SVI parameterised in *implied variance*: total-variance slope at
  most 4, as in Rogers-Tehranchi. Here SVI is in total variance `w(k)`, so the bound is `b(1+|rho|) <= 4`, and Lee's
  `<= 2` (also checked) is already stricter. Dividing by T is dimensionally wrong.
- Probe (`out_num.txt`): `Svi(a=0.01, b=0.5, rho=0.5, m=0, sigma=0.2)` has g(k) >= 0.0258 on [-20, 20] and a maximum
  total-variance slope of 0.75 (< 2). It is reported `arbitrage_free_checks_pass: False` for T = 8 and T = 20 because
  "lee_4_over_T_ok" fails. The key name and units also attribute the 4/T bound to Lee. The test at line 110 asserts
  this false failure. The docstring says "as specified for this lab", so the lead's specification is the source of the
  error.
- Direction: the error is conservative (a false alarm, never a missed arbitrage). It is still a wrong statement about
  the smile.
- Smallest fix: drop the 4/T check from `arbitrage_free_checks_pass`, or replace it with `b(1+|rho|) <= 4`
  (Rogers-Tehranchi, total variance). Rename the key away from "lee_" and update the test at line 110.

### D3 LOW, CONFIRMED: a zero year fraction is not refused; the barrier run saves a NaN price as SUCCEEDED
`derivatives_lab.py:170-176` (`_check_market` checks only `expiry > valuation`).
- Under 30_360, valuation 2026-10-30 with `maturity_days=1` (expiry 10-31) gives a year fraction of 0. Probe through
  `run_experiment`:
  - barrier: **SUCCEEDED** with `price: NaN` (knock-in 0, vanilla 0, year_fraction 0.0), stored as a result.
  - digital: FAILED with `ZeroDivisionError` (d2 at `:314`).
  - asian: FAILED with QuantLib `RuntimeError: all fixings are in the past`.
- This is the same class as N4/N5 of the 6efed4a review, which 1e4c9e7 repaired in `fixed_income._fx_point` but not
  here.
- Smallest fix: in `_check_market`, refuse when `O.year_fraction(m) <= 0` ("the expiry has zero length under
  <day_count>"). For the Asian option, also refuse when a fixing has year fraction <= 0.

### D4 LOW, CONFIRMED: numeric `choice` parameters are not type-normalised (shared `ParamSpec.check`)
`src/egxlab/quant/workbench.py:55-57`; failure site `derivatives_lab.py:357` (`ql.Period(12 // float_frequency, ...)`).
- The API (`QuantRunIn.params: dict[str, Any]`) and the CLI (`--params` JSON) can pass `2.0` or `true`. `2.0 in (1, 2,
  4, 12)` and `True in (1, ...)` are both True, so the value is kept as given.
- Probe (`out_choice.txt`): `float_frequency: 2.0` makes QuantLib raise `TypeError` (new_Period), recorded FAILED.
  `fixed_frequency: true` runs as annual and records `fixed_frequency: True`. `fixed_frequency: 4.0` and `4` give the
  same result under different experiment ids.
- The GUI is not affected: it sends back the original JSON choice. `fixed_income.frequency` shares the same path.
- Smallest fix: in the `choice` branch, refuse bool and return the matching listed choice object (e.g. `next(c for c in
  self.choices if type(c) is type(v) or (isinstance(c, int) and isinstance(v, float) and v == c))`), so 2.0 becomes 2.

### D5 INFO: the CDS conventions are only partly stated, and the "over triangle" ratio mixes day counts
`derivatives_lab.py:418`, `:424`, `:431`, `:536-538`.
- The par spread is on an Act/360 premium leg, while the hazard (and so `credit_triangle_spread`) is per Act/365 year.
  `cds_par_spread_over_triangle` is about 0.9925, and about 1.4 points of the gap are the 360/365 convention: the
  ratio times 365/360 is 1.006.
- QuantLib's defaults `settlesAccrual=True` and `paysAtDefaultTime=True` (accrued premium paid on default) are used
  but not stated.
- The risky bond uses recovery of face at maturity (stated), while the CDS pays at default (MidPoint). These are two
  recovery conventions in one result. Each is labelled, but their spreads are not comparable.
- Fix: state "premium accrual paid on default; triangle per Act/365 hazard, par spread per Act/360" in the units.

### D6 INFO: some conventions appear only in parameter help text, not in the result
- Exercise style: "European" is in the module docstring only. It is absent from the barrier and Asian summaries and
  units; the digital says "at expiry".
- The continuous compounding of `rate` and `dividend_yield` is not repeated in the barrier, Asian or digital
  summaries.
- The swap `fair_rate` is simple-compounded on the fixed-leg day count, but "simple" is not said.
- FX EE/PFE are undiscounted values at each date (time-t, quote currency), which is not said.
- Everything stated is used correctly (see C2). Fix: add one `conventions` entry per instrument.

### D7 INFO: seed handling
- Deterministic instruments (svi, barrier, digital, swap, credit) include the seed in the experiment id, so seeds 1
  and 2 store two records with identical results (probe).
- Asian seeds alias modulo 2,147,483,646: seed 0 and seed 2147483646 give identical results under different ids
  (probe).
- A negative seed works for the Asian option but FAILS the FX exposure with numpy's "expected non-negative integer"
  (probe). `QuantRunIn.seed` is `StrictInt`, so negative seeds can reach it.
- Fix: refuse negative seeds at the boundary, and either ignore the seed or say it is unused for deterministic
  instruments.

### D8 INFO: dependency hashing
- At 55b7a5f the engine had no `ENGINE_DEPS` entry, so a change to `quant/options.py` (whose `Market`, `price` and
  `year_fraction` the lab uses) would not have changed its experiment ids.
- 1e4c9e7 added `("quant/options.py", "quant/fixed_income.py")`. Probe: `implementation("derivatives_lab")["files"]`
  includes both. `fixed_income.py` is not imported by the lab; including it is harmless and only conservative.
- Fixed at HEAD.

### D9 INFO: WORKER_RULES rule 7 is not reconciled in DR-011
`docs/WORKER_RULES.md:21` says "No shorting, leverage or derivatives." The lab produces no proposal, order or ledger
entry, so this is a scope question, not a violation. DR-011 (options, hypothetical pair shorts, now this lab) never
says that rule 7 governs proposals and execution only. Fix: one sentence in DR-011.

## Spot checks that passed (CONFIRMED by probe)
- **Barrier:** in + out = vanilla to 1e-12 for call/put x up/down x act365/act360/30_360. The knock-in rebate is paid
  at expiry (far barrier: exactly R·DF). The knock-out rebate is paid at the hit (barrier at spot: 4.99997 for R=5),
  as labelled. A breached barrier is refused.
- **Digital:** price = cash·e^{-rT}·N(±d2) to 1e-14 under all three day counts, so the reported year fraction is the
  one used. Vega (per 0.01) and gamma match finite differences to 1e-6. Call + put = discounted cash.
- **Asian:** QuantLib geometric = 3.9144 vs an independent numpy MC 3.9284 ± 0.0091 (1.5 se). Arithmetic control
  variate = 4.0058 vs numpy 4.0185 ± 0.0093. The put is consistent. Over 40 seeds, z(plain vs CV) has mean -0.32, sd
  1.17 and max |z| 2.97.
- **Swap:** the floating leg PV equals N(1 − D_n) exactly for every day-count pair and at month-end valuations (08-31,
  01-31). NPV at the fair rate is <= 5e-10. DV01 is +452 per bp for a payer and the receiver's is negative.
- **Credit:** survival = e^{-ht} and the risky ZCB match the formula. The par spread is within 0.8% of the triangle
  (h=0.03..1.0). Recovery of 1.0 or NaN is refused, and so is hazard 0.
- **FX:** the analytic EE matches MC with max |z| 1.99 (long) and 1.84 (short, 100k paths). PFE at maturity: MC
  2.697e7 vs analytic 2.706e7 (long) and 3.39e6 vs 3.34e6 (short). The value formula, quote direction and ATM-forward
  strike are correct. A negative strike is refused.
- **SVI:** the g(k) formula matches the call-price second derivative (test). `min_total_variance` = a + bσ√(1−ρ²)
  matches a grid minimum to 1e-10. Lee's `b(1+|rho|) <= 2` is the correct total-variance wing bound.

## Claims

| # | Claim | Verdict | Basis |
|---|---|---|---|
| C1 | Nothing implies listed EGX options, real calibration, market-implied parameters or executable prices | CONFIRMED | Read: SPEC summary and limitations (`:115-126`), ORIGIN_NOTE in every summary, workbench label "HYPOTHETICAL INPUTS ... not market quotes, listed instruments or executable prices", GUI note for `none`, `fit_note`, DR-011 row "not applicable (no admitted quotes; theoretical, no calibration)", handoff open item (4). The defaults (USD/EGP 50, EGP rate 25%) look market-like but are labelled hypothetical. Mutant M29 (wording) killed. |
| C2 | Conventions explicit in every result, and correct | PARTLY | Correct and stated: vol annualised, rate continuous (param help), chosen day count used = reported (probe), continuous barrier monitoring, discrete arithmetic/geometric averaging with the fixing schedule, cash-or-nothing, FX quote direction, PFE quantile and Act/365 grid, CDS Act/360, swap leg day counts and frequencies (probe). Stated but not used: flat extrapolation of the stated curve (D1). Mislabelled: the 4/T bound as "Lee" (D2). Used but not stated: CDS accrual on default and mixed triangle day count (D5), European exercise, simple swap rate, undiscounted EE (D6). |
| C3 | Numerical spot checks and fail-closed validation | PARTLY | All listed identities hold (section above). Fails closed for a wrong-side barrier, recovery outside [0,1), hazard <= 0, negative strike/vol, missing seed and oversize MC. Not closed: zero year fraction under 30/360 (D3: NaN SUCCEEDED / FAILED), extrapolated curve values (D1), float/bool choices (D4). |
| C4 | The 53 tests test what they claim | PARTLY | Baseline 53 passed on both copies. 32 mutants: 15 killed, 17 survived (table). Survivors that match a test's stated subject: Lee bound (M02), variance-positive formula (M03), digital vega and gamma (M12, M13: "greeks are finite differences" checks only delta), PFE quantile (M25), EPE time-average (M27: the test uses T = 1.0, so `/T` is invisible), the short analytic EE (M28), CDS Act/360, frequency and tenor (M19-M21), swap leg day counts (M15, M16), stated-curve DV01 (M17), non-Act/365 option day counts (M06, M07). |
| C5 | Workbench integration | CONFIRMED (with D4, D7) | Registered in `ENGINE_MODULES`. Panel kinds `("none",)`: a synthetic panel is refused before anything is recorded (probe). Costs given to it are ignored and not hashed (same as the other no-cost engines). Seeds reproducible (tests + probe). Artifacts sha256-hashed with the `implementation` record, and the version is suffixed by the source hash, with options and fixed_income in the deps at HEAD (D8). GUI/CLI forms come from the ParamSpecs, and the help text states vol/rate/dividend conventions, quote direction, barrier side, fixings and PFE quantile. CDS Act/360 and the simple swap rate are not in the help. All 52 fields show for every instrument. |

## Mutation table (one mutant at a time on `tree_mut`, baseline 53 passed before each run, original restored and verified)

| ID | Mutation | Result | Killing test (first) |
|---|---|---|---|
| M01 | SVI g: `+ w2/2` -> `- w2/2` | KILLED | butterfly density, check passes/fails |
| M02 | Lee slope bound 2 -> 4 | SURVIVED | (no case with 2 < b(1+\|rho\|) <= 4) |
| M03 | min total variance sqrt(1-rho^2) -> sqrt(1+rho^2) | SURVIVED | |
| M04 | up-barrier side check removed | KILLED | rebate/breached barrier refused |
| M05 | rebate dropped in pricing | KILLED | rebate adds value |
| M06 | barrier/asian/digital process always Act/365 | SURVIVED | (no non-Act/365 option test) |
| M07 | act360 mapped to Actual365Fixed | SURVIVED | |
| M08 | Asian CV flags swapped | KILLED | plain within 3 se of CV |
| M09 | Asian last fixing before maturity | KILLED | geometric closed form |
| M10 | Asian seed ignored | KILLED | Asian seeded |
| M11 | digital closed form discounts at r-q | KILLED | cash-or-nothing closed form |
| M12 | digital vega not scaled per 0.01 | SURVIVED | |
| M13 | digital gamma sign flipped | SURVIVED | |
| M14 | swap DV01 sign | KILLED | DV01 sign and size |
| M15 | fixed leg uses the floating day count | SURVIVED | (all swap tests act365/act365) |
| M16 | floating leg uses the fixed day count | SURVIVED | |
| M17 | stated-curve shift ignored (DV01 0 on stated curves) | SURVIVED | (DV01 tested on flat curves only) |
| M18 | risky ZCB recovery dropped | KILLED | risky ZCB by hand |
| M19 | CDS premium Act/360 -> Act/365 | SURVIVED | (triangle tolerance 2%) |
| M20 | CDS frequency ignored | SURVIVED | |
| M21 | CDS tenor one year short | SURVIVED | |
| M22 | CDS side Buyer -> Seller | KILLED | CDS NPV sign |
| M23 | `credit_metrics` accepts recovery = 1 | SURVIVED | (only `validate_params` max 0.99 tested) |
| M24 | FX drift sign | KILLED | EE within MC error of closed form |
| M25 | PFE quantile ignored (0.9) | SURVIVED | |
| M26 | FX base leg discounted at quote rate | KILLED | exposure at time zero |
| M27 | EPE not divided by T | SURVIVED | (test uses T = 1.0) |
| M28 | short analytic EE uses the long formula | SURVIVED | (short only checked at t = 0) |
| M29 | limitation "NO calibration" wording changed | KILLED | engine declares its policy |
| M30 | monitoring label "discrete daily" | KILLED | barrier run diagnostics |
| M31 | 4/T dropped from the composite | SURVIVED | (expected, see D2) |
| M32 | FX quote direction label inverted | KILLED | exposure run summary |

Where the claimed behaviour is correct despite a surviving mutant, my probes confirm the real code: day counts (M06,
M07, M15, M16), vega and gamma (M12, M13), short EE (M28) and PFE at maturity (M25). The gap is test strength, not
behaviour, except for M31 and M02, which relate to D2.

Tool calls: about 40.

## Lead disposition (2026-10-17, the session that ran the review; not part of the independent report)

Every finding was checked against the code. D1-D6 were reproduced first: `tests/unit/test_quant_review_55b7a5f.py`
failed 7 tests before the fixes (D1 curve; D2 4/T; D3 barrier no-raise, digital ZeroDivisionError, asian
RuntimeError; D4 2.0 kept as float; D6 no `exercise` key) and passed after them.

| ID | Disposition | Change |
|---|---|---|
| D1 MEDIUM | FIXED | `make_curve` adds a node with the last zero rate 100 years beyond the last node, so the zero rate is flat beyond it (QuantLib otherwise extrapolates the last instantaneous forward). Docstring, `curve` summary and limitations say so. Regression: zero rate 6% at 2/5/30/150y on nodes [1y 5%, 2y 6%]; a 30y swap on the default curve equals the same curve with an explicit flat 60y node. |
| D2 LOW | FIXED | The `4/T` check is removed (`lee_4_over_T`, `lee_4_over_T_ok` keys and units entry); in total variance it reads `<= 4`, which Lee's `<= 2` already implies, so the checks no longer depend on the expiry. The original test that asserted the false failure at T = 8 was corrected. |
| D3 LOW | FIXED | `_check_market` refuses a zero year fraction ("the expiry has zero length under the <day_count> day count") for barrier, digital and Asian; the workbench record is no longer SUCCEEDED with a NaN price. An Asian first fixing at zero year fraction is priced correctly (probe), so no extra refusal there. |
| D4 LOW | FIXED (shared `ParamSpec.check`) | A choice returns the listed object (2.0 -> 2) and a bool never matches a number; `4` and `4.0` give one experiment id. Applies to every engine's numeric choices (e.g. `fixed_income.frequency`); no engine has bool choices. |
| D5 INFO | STATED | Credit summary `cds_conventions`: Act/360 premium with accrued premium on default, MidPoint timing, hazard/triangle per Act/365 year (the 365/360 factor in the ratio), recovery at default vs the bond's recovery at maturity. |
| D6 INFO | STATED | Barrier/Asian/digital summaries carry `exercise: european` and `rate_convention` (continuous rate and dividend yield); swap `fair_rate_convention` (simple, fixed-leg day count and frequency); FX `exposure_convention` (undiscounted time-t values in the quote currency); limitations say the options are European. |
| D7 INFO | REPORTED, not changed | Seed in the id of deterministic instruments, Asian seed aliasing modulo 2,147,483,646, negative seed FAILS the FX run (fails closed). |
| D8 INFO | ALREADY FIXED | `ENGINE_DEPS["derivatives_lab"]` added in 1e4c9e7. |
| D9 INFO | REPORTED, not changed | WORKER_RULES rule 7 vs DR-011 scope sentence: an owner/document decision, outside this task. |

C4 (test strength): new tests pin the conventions behind the 16 applicable surviving mutants. Re-run of those mutants
against both test files on a scratch copy (baseline passed first): all 16 KILLED (M02, M03, M06, M07, M12, M13, M15,
M16, M17, M19, M20, M21, M23, M25, M27, M28); M31 no longer applies (D2 removed that check). The CDS test computes the
MidPoint premium and protection legs by hand (agrees to 1e-15). Evidence: notes folder `review_55b7a5f/lead/`
(`mutate2.py`, `mut_out.txt`, `probe1.py`).

Focused tests after the fixes: 202 passed (derivatives lab, this review's file, core workbench, fixed income, options,
and the ac3f16f and 6efed4a review files). Full-suite counts on the final state: handoff section 0.
