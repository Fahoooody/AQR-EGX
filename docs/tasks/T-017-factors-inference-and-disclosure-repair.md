# T-017 — Factors engine tie handling and inference disclosure repair (from T-010)

Status: DONE (2026-10-31): repair verified at the final code commit `4bacd53` (base `1f36a75`; bookkeeping `2bf2c4e`,
`8e3533c`); separate read-only review **ACCEPT**. **Locally integrated** (owner-authorised 2026-10-31) into
`claude/egx-quant-lab-build-xrej1s` by the merge commit `defa9c0` (parents `fcef4ed`, `8e3533c`; no conflicts, no
path overlap); its `src/` and `tests/` are byte-identical to `4bacd53`. Post-integration acceptance (75 tests: 74
passed, 1 xfailed — F-2 only) and caller (50 passed) selections PASS on `defa9c0`. The branch tip after this
bookkeeping record differs from the tested `defa9c0` only in this task file. Not pushed. **F-2 stays OPEN** (strict
xfail, assertion and 0.128 bound unchanged; disclosure is not conformance). **F-1b stays deferred.**
Writer: Qoder Desktop / requested model unspecified (session default) through review; integration and this record by
Claude Code / claude-opus-5-5 (owner-named integrator, 2026-10-31)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-017   Branch: task/T-017   Base: `1f36a75` (the integration commit when
this scope was written; re-check at start)
Resources: test-home
Frontend checks: not needed (no API payload shape change; text and tied-cross-section values change)
Tests: the T-010 independent test file is NOT on the integration branch; imported byte-identically from
`task/T-010:tests/unit/test_quant_factors_independent.py` at blob `8d6a0ce` (1024 lines), then edited in `4bacd53`
(F-1a pin and disclosure tests).

## Goal
Repair the T-010 findings in `src/egxlab/quant/factors.py` (`factor-evaluation/2`) without changing the HAC estimator:
make the quantile and tercile selectors order-invariant under ties (F-1), and disclose what the engine actually computes
and where its inference is not calibrated (J1, J2, J8, A12, F-2). Evidence:
`outputs\tasks\T-010\conformance\CONFORMANCE_RECORDS.md`, `verification\VERIFIER_LOG.md`, `REVIEW_1.md`; tests at
T-010 `feb5c13`.

## Owner decision
- **2026-10-31 (owner, chat): approve the prepared scope with boundaries.** Implement F-1a and the listed disclosures;
  defer F-1b (long-short selection); preserve the HAC estimator, bandwidth, reference distribution, calibration bounds
  and the F-2 assertion — its strict expected failure remains evidence of the unresolved calibration limitation.
  Import the reviewed T-010 tests with provenance; do not merge unrelated task branches; RED first; focused acceptance
  and caller checks; separate read-only review; stop at REVIEW; no integration or push.
- **2026-10-31 (owner, chat): D-d option (a) — disclose only for the HAC calibration limitation.** Keep the existing
  estimator, kernel, bandwidth and the statistical acceptance bound. The calibration defect stays **OPEN**: disclosure
  does not make its strict expected-failure test a conformance pass, and F-2's strict xfail must remain an xfail with
  its assertion unchanged.
- 2026-10-28 (T-010 lead, recorded): F-1 is a Low software defect (order dependence under ties); F-2 is a Medium
  statistical-calibration finding, reported separately from software conformance.
- Recovered queue for the rest of the programme: T-016's task file, corrected 2026-10-31.

## Scope freeze
Changes: `evaluate`'s bucket assignment (F-1a), the module / `SPEC` / `hac_mean` text, `VERSION`, and the factors tests
listed under "Test pins". **F-1b (`long_short` tercile membership) is deferred by the owner.** Not changed: factor
definitions, forward returns, Spearman IC, `hac_mean` arithmetic, `overlap_lag`, the train/holdout split, Holm, the
exposures OLS, `long_short`, family accounting, the J9 bound, or any summary key.

## What D-d option (a) freezes (do not change)
- Estimator: sample mean of the IC series; `t = mean / se_hac`.
- Kernel: Bartlett / Newey–West, weights `w_l = 1 - l/(L+1)`, `l = 1..L`.
- Variance: `var = (1/n)[g_0 + 2 Σ_{l=1..L} w_l g_l]`, `g_l = (1/n) Σ_{t=l+1..n} d_t d_{t-l}`,
  `d_t = ic_t - mean`, `se_hac = sqrt(max(var, 0)/n)`.
- Bandwidth: `L = max(0, ceil(h/rebalance) - 1)` (`overlap_lag`); defaults h=20, rebalance=5 give L=3.
- Reference: two-sided Student-t with `n - 1` degrees of freedom.
- Statistical acceptance bound (unchanged): on 240 pure-noise replicates, HAC 5 % rejection
  `<= 2(0.05) + 2√(0.05·0.95/240) = 0.128`; the separate precondition is iid rejection
  `>= 0.05 + 3√(0.05·0.95/240) ≈ 0.092`.
- Measured, not repaired: HAC rejection 0.1458 (iid 0.3125) at h=20, rebalance=5, n=64 IC points, L=3; the defect and
  the number stay. Rectangular L=3 measured 0.096; Bartlett L=6 measured 0.121.

## Exact conventions for the tie repair (stated before coding)
All symbols are on one cross-section after the existing `ok` mask (finite factor value and finite forward return), with
`m = |ok|`, factor values `x_i`, forward returns `y_i`, and the existing minimum-size guards unchanged
(`evaluate`: `m >= max(3, q)`; `long_short`: `m >= 3`).

1. **Midrank.** `r_i = (L_i + U_i)/2`, where `L_i = #{j : x_j < x_i} + 1` and `U_i = #{j : x_j <= x_i}` (pandas
   `rank(method="average")`). Ties share the mean of their positions; `r` is a function of the multiset `{x_j}` only.
2. **Spread buckets (F-1a, `evaluate`).** `b_i = ceil(r_i · q / m)`, so `b_i ∈ {1..q}` (the identity
   `r_i ∈ [1, m]` makes a clamp unnecessary). `B_c = {i : b_i = c}`;
   `spread = mean(y | B_q) - mean(y | B_1)`, and the spread is `NaN` if `B_1` or `B_q` is empty — never the mean of an
   arbitrary subset. `spread_mean` in the summary passes through `_num`, so an all-tied panel reports `None`, not NaN.
   - No ties: `r_i` is the ordinary rank `1..m`, so `b_i = ceil(i·q/m)` — identical to today.
   - Full tie, m=6, q=3: `r_i = 3.5`, `b_i = 2` for every i, `B_1` and `B_3` empty → `spread = NaN` in every column
     order (today: +0.04 vs -0.04).
   - Partial tie, m=4, q=2, `x = {1,2,2,3}`: `r = {1, 2.5, 2.5, 4}`, `b = {1, 2, 2, 2}`; exchanging the two tied names'
     returns leaves the spread at 0.2 (today: 0.0 vs 0.2).
3. **Long-short terciles (F-1b, `long_short`; recommended, not named in the finding).** Keep `k = max(1, m // 3)` but
   select by rank: top `T = {i : r_i > m - k}`, bottom `B = {i : r_i < 1 + k}`;
   `return = mean(y | T) - mean(y | B)`, the session omitted (NaN) if `T` or `B` is empty. No ties: exactly the current
   top-k / bottom-k. Boundary ties may leave fewer than `k` names, never more. This removes the dependence on
   `sort_values` stability; exposures change only on cross-sections that tie. The owner may decline F-1b without
   affecting F-1a's acceptance.
4. Neither selector may order by security name, column position, sort stability or RNG. The invariance test permutes the
   asset columns (the only degree of freedom the panel exposes).
5. `evaluate`'s Spearman IC already uses average ranks (scipy) and is unchanged.

## Disclosures (exact text to add; wording may be edited, meaning may not)
- **J1 momentum:** the factor is the sum of the last `lookback - skip` daily log returns, i.e. the price ratio from
  `t - lookback` to `t - skip` (the Jegadeesh–Titman 12-1 form); a gap or a withheld return inside that span makes the
  value missing and it is never bridged. Replaces "log return over ``lookback`` sessions ending ``skip`` sessions ago".
- **J2 low volatility:** the window is the last `vol_window` sessions; withheld or missing returns inside it are
  skipped, so the standard deviation (ddof=1) is over the usable returns in that fixed window — as few as
  `min_periods = max(5, vol_window // 2)` — not over the last `vol_window` usable returns. `liquidity` uses the median
  over the same fixed window.
- **J8 strongest labels:** `strongest_ic_*` (mean, iid t, HAC t) are FULL-SAMPLE (training + holdout);
  `strongest_train_*` are the training window only and are what selects the factor/horizon; `strongest_holdout_*` is
  reported once and is already-used evidence.
- **A12 exposures:** rows are the sessions where every factor's long-short return and the equal-weight market return
  are available; the market uses `skipna=False`, so one security's missing return removes that session for every
  security and all securities report the same row count.
- **F-2 HAC calibration (D-d option (a)):** with the Bartlett kernel and `L = ceil(h/rebalance) - 1`, the HAC t is still
  **liberal** for persistent factors: on pure noise (240 replicates, h=20, rebalance=5, n=64 IC points, L=3) it rejects
  a true zero-mean IC 0.1458 of the time at the 5 % level against the declared bound 0.128 (iid t: 0.3125). The excess
  comes from Bartlett down-weighting of the true lag-1..3 autocovariances (weights 0.75 / 0.50 / 0.25) plus small-sample
  bias (rectangular L=3: 0.096, still above nominal; Bartlett L=6: 0.121). Holm-adjusted p-values inherit the excess.
  Read HAC p-values as anti-conservative (the true false-positive rate is above nominal), not as calibrated evidence;
  this is an open statistical-calibration defect, not conformance.

## Items
| ID | Severity | Repair | Acceptance |
| --- | --- | --- | --- |
| F-1a | Low | midrank buckets in `evaluate` (conventions 1–2, 4–5) | `test_J6_spread_is_invariant_to_column_order_when_factor_values_tie` passes with its xfail marker removed and its assertion unchanged; the defect pin is replaced |
| F-1b | **Deferred** | midrank tercile membership in `long_short` (convention 3) | **not in this task** (owner deferred 2026-10-31); `long_short` stays unchanged |
| F-2 | Medium (statistical calibration, **OPEN**) | disclosure only (D-d (a)) | the disclosure text is present and read by a test; the strict xfail `test_J9_declared_criterion_...` REMAINS xfail with its assertion and the 0.128 bound unchanged — it must not be converted to a pass |
| J1, J2, J8, A12 | Low (disclosure) | text as above | a test reads the text and the old misleading wording is absent |

## Version
`factor-evaluation/3`: the tie rule changes `spread` and (if F-1b) `long_short`/exposures on tied cross-sections, and
the text gains the calibration disclosure. No test pins the version string on the integration base.

## Test pins that must move (documented, not loosened)
- `test_J6_spread_is_invariant_to_column_order_when_factor_values_tie` (strict xfail): remove the marker only; the
  assertion and the `_same_or_both_nan` helper stay.
- `test_J6_pin_tie_breaking_by_column_order_measured`: currently pins the defect (+0.04 vs -0.04; 0.0 vs 0.2). Replace
  with a pin of the repaired rule (all-tied: NaN in both orders; partial tie: 0.2 in both orders) — the behaviour
  changed, so this pin moves with it.
- `test_J1_momentum_docstring_wording_pin_...` and
  `test_J2_nans_inside_the_window_shorten_the_sample_docstring_says_usable_returns`: reword their docstrings to the
  repaired text; their assertions (engine vs the old literal reading) stay.
- `test_J9_declared_criterion_hac_rejection_within_twice_nominal_plus_two_mc_se`: keep the strict xfail, the assertion
  and `J9_HAC_MAX`; extend only the reason to cite the disclosure and the open defect.
- `test_J9_pin_measured_rejection_rates_noise_panels_persistent_factor`: unchanged (the measurement still holds).

## Acceptance (corrected: disclosure is not conformance)
The earlier draft said "the F-2 strict xfail passes only if the remedy meets the declared bound" and "all T-010 tests
pass". Under option (a) there is no remedy, so those lines are replaced by the following.
- [x] RED first for F-1a: the J6 xfail marker removed, the test fails on the unrepaired engine (stamp recorded;
      `20261031T095148066Z_da4ff0_8872de2f`; the all-tied case separately at `20261031T095712753Z_7495db_8872de2f`).
- [x] After the repair, the F-1a test passes with its assertion unchanged; `long_short` is untouched (F-1b deferred;
      the diff touches only `evaluate`, text, `VERSION` and the `spread_mean` row guard).
- [x] The factors acceptance selection (`tests/unit/test_quant_factors_independent.py`,
      `test_quant_factors_valuation.py`, `test_quant_momentum.py`, `test_api_quant.py`, `-rxX`) has **zero non-xfail
      failures** (clean `4bacd53`: 74 passed, 0 failed, 0 errored), and the expected xfail set is exactly
      `test_J9_declared_criterion_...` (F-2). `xfailed` is **not** `passed`: the calibration defect remains open.
- [x] The xfail count is reported explicitly (exactly 1, no XPASS) and the F-2 marker, assertion and bound are intact.
- [x] The disclosure text is present and read by a test (J1, J2, J8, A12, F-2); the old misleading wording is absent.
- [x] A separate read-only review of the final code commit (`4bacd53`): AQR Auditor subagent, **ACCEPT**, no
      substantive or Low findings; it ran one focused check (3 passed at `2bf2c4e`). Version `factor-evaluation/3`
      recorded; no full-suite run; no push.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-017\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-31 10:41 | **PASS, 50 passed; post-integration** | HEAD `defa9c0` (integrated merge), detached, 0 changed paths | caller selection (4 files), `-rxX`, from `T-017-check` | `runs\20261031T104132605Z_bc585c_defa9c01` |
| 2026-10-31 10:38 | **PASS, 75 tests: 74 passed, 1 xfailed (F-2 `test_J9_declared_criterion_...` only), 0 failed, 0 errored, no XPASS; post-integration** | HEAD `defa9c0` (integrated merge), detached, 0 changed paths | Acceptance selection (4 files), `-rxX`, from `T-017-check` | `runs\20261031T103802636Z_a35865_defa9c01` |
| 2026-10-31 10:30 | PASS, 3 passed (run by the independent reviewer) | HEAD `2bf2c4e` (code-identical to `4bacd53`), 0 changed paths | `-k J6`, `-rxX` | `runs\20261031T103029659Z_308192_2bf2c4ed` |
| 2026-10-31 10:14 | PASS, 50 passed | HEAD `4bacd53`, 0 changed paths | caller selection (4 files), `-rxX` | `runs\20261031T101413764Z_aa99ab_4bacd531` |
| 2026-10-31 10:10 | **PASS, 75 tests: 74 passed, 1 xfailed, 0 failed, 0 errored; clean, final** | HEAD `4bacd53`, 0 changed paths | Acceptance selection (4 files), `-rxX` | `runs\20261031T101059433Z_0893d2_4bacd531` |
| 2026-10-31 10:07 | PASS, 50 passed | `8872de2` + dirty (2 paths) | caller selection (4 files), `-rxX` | `runs\20261031T100724317Z_ea75ae_8872de2f` |
| 2026-10-31 10:02 | PASS, 75 tests: 74 passed, 1 xfailed | `8872de2` + dirty (2 paths) | Acceptance selection, `-rxX` | `runs\20261031T100249286Z_d5fd77_8872de2f` |
| 2026-10-31 09:59 | FAIL, 2 failed — **my own test-authoring errors** (a disclosure phrase split by a line wrap; `ic_summary` has 3 factor rows, not 34 sessions), not engine behaviour | `8872de2` + dirty | Acceptance selection, `-rxX` | `runs\20261031T095916927Z_9785b4_8872de2f` |
| 2026-10-31 09:57 | FAIL (RED), 1 failed — expected: all-tied spread is 0.0, must be NaN | `8872de2` + dirty | `-k all_tied` | `runs\20261031T095712753Z_7495db_8872de2f` |
| 2026-10-31 09:56 | FAIL (RED), 8 failed of 10 — expected: disclosures absent, J6 order-dependent, J1/J2 old wording | `8872de2` + dirty | `-k "T017 or J6 or J1 or J2"` | `runs\20261031T095650135Z_48f60a_8872de2f` |
| 2026-10-31 09:51 | FAIL (RED), 1 failed of 3 — expected: J6 spread 0.04 vs −0.04, marker removed only | `8872de2` + dirty test file | `-k J6` | `runs\20261031T095148066Z_da4ff0_8872de2f` |
| 2026-10-31 09:55 | no tests ran — a malformed command line (the `-k` expression was split by the wrapper); superseded by the 09:56 run | `8872de2` + dirty | `-k 'T017 or ...'` | `runs\20261031T095549521Z_015697_8872de2f` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `4bacd53` | AQR Auditor subagent, read only (model chosen by the agent definition; not known to this session) | **ACCEPT.** Substantive: none. Low: none. Info: (1) the acceptance/caller `run.log` files lack the final "N passed" line (capture truncation) — junit.xml plus `exit_code: 0` carry the claim; (2) the empty-bucket NaN rule also reaches partially tied non-degenerate cross-sections (e.g. m=4, q=3, x={1,1,2,3}) — this is the frozen convention and is disclosed in the module docstring; (3) HEAD had advanced to `2bf2c4e` during the review (task-doc only, no code/test delta). Confirmed: two-file diff; `long_short`, `hac_mean` arithmetic, `overlap_lag`, split, Holm, OLS unchanged; import provenance blob `8d6a0ce` byte-identical; midrank algebra `b ∈ 1..q` with the unchanged guard; J9 constants, strict xfail, assertion and pin byte-identical; disclosures live in the engine docstrings; the three RED stamps carry the identities and failures they claim. It executed the one focused check (`-k J6`: 3 passed at `2bf2c4e`, stamp `20261031T103029659Z_308192_2bf2c4ed`) and left the tree clean | Accepted as written. Info (1): the count is recorded here from junit.xml (75 tests, 74 passed, 1 xfailed; 50 passed) because the wrapper's log tail is truncated. Info (2): accepted as disclosed convention. Info (3): no action; `2bf2c4e` differs from `4bacd53` only in this task file |

## Log (newest first)
- 2026-10-31 integration (owner-authorised, local only; integrator Claude Code / claude-opus-5-5): the main checkout
  was clean at `fcef4ed` (T-016 bookkeeping, one path: the T-016 task file); `task/T-017` (tip `8e3533c`, worktree
  clean) had diverged from it at `1f36a75`, so a fast-forward was impossible. Verified first: `2bf2c4e` and `8e3533c`
  change only this task file (`git diff --name-only 4bacd53 8e3533c` = this file), so `4bacd53` is the last
  code-changing commit, the reviewed commit and the PASS-stamped identity; the two sides share no changed path. Merged
  with `--no-ff` (precedent `e5e6d68`): merge commit `defa9c0`, no conflicts, no substantive change; `src/` and
  `tests/` at `defa9c0` equal `4bacd53`. Post-integration checks in the detached worktree
  `C:\Users\mofah\Desktop\AQR-EGX-wt\T-017-check` (`-ExpectBranch DETACHED`, test-home): acceptance 75 tests, 74
  passed, 1 xfailed, 0 failed, 0 errored (`20261031T103802636Z_a35865_defa9c01`); caller 50 passed
  (`20261031T104132605Z_bc585c_defa9c01`); counts from junit.xml; both stamps 0 changed paths, no protected-path
  warnings, no evidence violations. **Reported separately from the passes:** the one xfail is the expected F-2
  calibration failure `test_J9_declared_criterion_hac_rejection_within_twice_nominal_plus_two_mc_se`; its strict
  marker, assertion and 0.128 bound are unchanged, and it remains an open defect, not a pass. `task/T-017` was then
  fast-forwarded to `defa9c0` and this record committed on it; the integration branch fast-forwards to that record. No
  push, no full suite (no new concern: the merge brought no code delta beyond the reviewed `4bacd53`). The `T-017` and
  `T-017-check` worktrees are retained pending the owner's agreement to remove them.
- 2026-10-31 reviewer (separate AQR Auditor subagent, read only): **ACCEPT** of `4bacd53`, no substantive or Low
  findings; three Info notes (truncated log totals — junit carries the counts; the empty-bucket NaN rule reaches
  partially tied cross-sections by design and is disclosed; HEAD `2bf2c4e` is bookkeeping only). It executed the one
  focused check: `-k J6`, 3 passed at `2bf2c4e` (`20261031T103029659Z_308192_2bf2c4ed`), tree left clean.
- 2026-10-31 writer: repair committed at `4bacd53` (two files). `evaluate` now uses `rank(method="average")` with
  `bucket = ceil(r * q / m)` and computes the spread as bucket `q` minus bucket 1, NaN when either bucket is empty;
  `_num` guards the `spread_mean` row value. Note: `ic_summary` is a float column, so pandas still stores NaN there —
  the clause is a code-path convention, and the test asserts that no finite spread exists for an all-tied panel rather
  than None-ness at the artifact boundary. Text: module docstring (J1, J2, spread/tie rule, F-2, J8, A12),
  `SPEC.limitations` (liberal HAC + J8 sentence), `hac_mean` docstring (calibration, open). `VERSION` →
  `factor-evaluation/3`. Unchanged: `long_short` (F-1b deferred), `hac_mean` arithmetic, `overlap_lag`, the
  train/holdout split, Holm, the exposures OLS, family accounting and summary keys.
- 2026-10-31 writer: clean acceptance on `4bacd53`: 75 tests, 74 passed, 1 xfailed
  (`test_J9_declared_criterion_hac_rejection_within_twice_nominal_plus_two_mc_se`), 0 failed, 0 errored; no XPASS.
  F-2 remains OPEN: its strict xfail, assertion and the 0.128 bound are unchanged, and the J9 pin still measures
  0.3125 iid / 0.1458 HAC. Caller selection (research inference, study, registry order, ML workbench): 50 passed.
- 2026-10-31 writer: RED captured on the unrepaired engine before any production edit — J6 with only its marker
  removed (0.04 vs −0.04), then the disclosure tests and the all-tied case (spread 0.0, must be NaN). Two
  test-authoring errors in my own new tests (a wrapped docstring phrase; an `ic_summary` row-count assumption) were
  corrected before implementing; they are recorded in the Checks table as my errors, not engine failures.
- 2026-10-31 start: owner approved the prepared scope with boundaries (F-1a and disclosures; F-1b deferred; HAC and F-2
  frozen). Imported `task/T-010:tests/unit/test_quant_factors_independent.py` byte-identically (blob `8d6a0ce`, 1024
  lines).
- 2026-10-31 preparation (no code changed): owner chose D-d option (a); the scope above freezes the HAC estimator,
  kernel, bandwidth and bound; the tie conventions and disclosure text are stated before coding; the draft acceptance
  wording that implied every calibration failure must become a pass is corrected. Opened this worktree from `1f36a75`
  with the task file only.

## Next action
Owner: agree (or not) to remove the `T-017` and `T-017-check` worktrees with `git worktree remove` (the branch stays);
decide separately on any push (D5). Remaining limitations, unchanged by this task: F-2 (HAC calibration, Medium) stays
OPEN under D-d (a) and its strict xfail stays evidence, not a pass; F-1b (`long_short` tercile ties) stays deferred.
