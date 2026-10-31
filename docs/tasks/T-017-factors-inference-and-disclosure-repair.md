# T-017 — Factors engine tie handling and inference disclosure repair (from T-010)

Status: IN_PROGRESS (2026-10-31): owner approved the prepared scope with boundaries — F-1a and the listed disclosures
only, F-1b deferred, the HAC estimator/bandwidth/reference/bounds and the F-2 assertion preserved. Work started from
`1f36a75`; the reviewed T-010 independent tests are imported at blob `8d6a0ce`.
Writer: Qoder Desktop / requested model unspecified (session default)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-017   Branch: task/T-017   Base: `1f36a75` (the integration commit when
this scope was written; re-check at start)
Resources: test-home
Frontend checks: not needed (no API payload shape change; text and tied-cross-section values change)
Tests: the T-010 independent test file is NOT on the integration branch; import it byte-identically from
`task/T-010:tests/unit/test_quant_factors_independent.py` (record the blob at implementation start, as T-016 did).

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
- [ ] RED first for F-1a: the J6 xfail marker removed, the test fails on the unrepaired engine (stamp recorded).
- [ ] After the repair, the F-1a test passes with its assertion unchanged; `long_short` is untouched (F-1b deferred).
- [ ] The factors acceptance selection (`tests/unit/test_quant_factors_independent.py`,
      `test_quant_factors_valuation.py`, `test_quant_momentum.py`, `test_api_quant.py`, `-rxX`) has **zero non-xfail
      failures**, and the expected xfail set is exactly `test_J9_declared_criterion_...` (F-2). `xfailed` is **not**
      `passed`: the calibration defect remains open and is not a conformance pass.
- [ ] The xfail count is reported explicitly. An `xpassed` F-2, a removed F-2 marker, or a changed F-2 assertion is a
      failure of this task.
- [ ] The disclosure text is present and read by a test (J1, J2, J8, A12, F-2); the old misleading wording is absent.
- [ ] A separate read-only review of the final code commit; version recorded; no full-suite run; no push.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-017\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| — | none yet | — | — | not started |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| — | — | — | not started |

## Log (newest first)
- 2026-10-31 start: owner approved the prepared scope with boundaries (F-1a and disclosures; F-1b deferred; HAC and F-2
  frozen). Imported `task/T-010:tests/unit/test_quant_factors_independent.py` byte-identically (blob `8d6a0ce`, 1024
  lines). No engine code changed yet.
- 2026-10-31 preparation (no code changed): owner chose D-d option (a); the scope above freezes the HAC estimator,
  kernel, bandwidth and bound; the tie conventions and disclosure text are stated before coding; the draft acceptance
  wording that implied every calibration failure must become a pass is corrected. Opened this worktree from `1f36a75`
  with the task file only.

## Next action
Writer: remove only the J6 xfail marker (assertion unchanged) and capture the RED stamp on the unrepaired engine through
`verify.ps1`; then implement F-1a and the disclosures. No push.
