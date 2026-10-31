# T-018 — Kalman engine labelling and degenerate-input repair (from T-013)

Status: DONE (2026-10-31). Final code commit `ee9f8d0` (`33e51b3` -> `0e695b6` -> `ee9f8d0` after review fixes);
no filter, likelihood or smoother equation changed. Two independent read-only review rounds: ACCEPT WITH CHANGES
(resolved) then ACCEPT. **Locally integrated** (owner-authorised 2026-10-31) into `claude/egx-quant-lab-build-xrej1s`
as a fast-forward `e1926f1 -> 61b159c`; `src/` and `tests/` at `61b159c` equal `ee9f8d0`. Post-integration
acceptance (51 passed) and caller (20 passed) selections PASS on `61b159c` through `verify.ps1` in a detached check
worktree, imports resolving there. The branch tip after this bookkeeping record differs from the tested `61b159c`
only in this task file. Not pushed. The Item 4 flag stays a diagnostic with a stated (uncalibrated) threshold, and the
engine stays statistically unvalidated and `production_data_eligible = NO` (see Remaining limitations).
Writer: Qoder Desktop / requested model unspecified (session default), since 2026-10-31, through review; integration
and this record by Claude Code / claude-opus-5-5 (owner-named integrator, 2026-10-31). One active writer.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-018   Branch: task/T-018   Base: `e1926f1` (the integration commit
current at start, 2026-10-31; `git status --porcelain` in the main checkout empty)
Resources: test-home
Frontend checks: not needed — the `loglik` key is not renamed and the added keys are additive; no `web/` file
mentions `kalman` (`grep -rn kalman web/src` empty), and no test pins `kalman-hedge/1`.
Tests: `tests/unit/test_quant_kalman_independent.py` imported byte-identically from `task/T-013` at `7bbd3b8`
(blob `6a8b039`, 40528 bytes); the engine at `7bbd3b8` is byte-identical to the base (`git diff --stat 7bbd3b8 e1926f1
-- src/egxlab/quant/kalman.py` empty).

Bookkeeping-only paths: this file (its header line was extended to say it covers the T-018 section; no test content
changed by that edit).

## Goal
Repair the T-013 findings in `src/egxlab/quant/kalman.py` (`kalman-hedge/1`) without changing the filter recursion,
the prediction-error likelihood or the RTS smoother: replace unsupported numerical claims with accurately qualified
wording (Item 1), label the training-window scope of the reported likelihood (Item 2), disclose that the
training-derived prior is used before the filter re-reads that training window (Item 3), and handle deterministic or
numerically degenerate pairs explicitly (Item 4). Evidence: T-013
`conformance\CONFORMANCE_RECORDS.md` (K8, R8, "Other findings"), `verification\VERIFIER_LOG.md` (R1 disclosure pin,
R7, R8), `verification\REVIEW_1.md` (findings 1–4); tests at T-013 `7bbd3b8`. Prepared proposal:
`docs\tasks\T-018-kalman-labelling-and-degenerate-input-repair.md` on `task/T-013` (file only, never on the
integration branch).

## Owner decision
- 2026-10-31 (owner, chat): implement the prepared T-018 scope with the boundaries in this instruction — qualified
  wording over new empirical claims; an additive likelihood label over an unnecessary key rename; explicit
  degenerate-pair handling with meaningful tests; do not adopt the proposal's example absolute variance floor
  without establishing units, scaling and numerical justification; record the chosen policy before implementation;
  preserve the filter, likelihood and smoother equations; no tuning for favourable results; import the reviewed
  T-013 tests with provenance; RED first; focused acceptance and caller checks through `verify.ps1`; a separate
  read-only review of the final code-changing commit; no UI redesign, production-data writes, collector changes,
  package installations, integration or push; avoid shared-file edits that conflict with active tasks; stop at
  REVIEW.
- 2026-10-28 (T-013 lead, recorded in the proposal): the four engine items are labelling/disclosure and one
  Low-Medium degenerate-input behaviour; no computation of the filter, likelihood or smoother is wrong.

## What this task freezes (do not change)
- The state-space model: `log A_t = alpha_t + beta_t x_t + eps_t`; `T = I`, `R = I`,
  `Q = diag(sigma_alpha^2, beta_rw_var)`, `H = sigma_obs^2`, `Z_t = [1, x_t]`; the training-only centre, the
  training-only OLS prior and `prior_sd = (1, 1)`.
- The filter recursion, the prediction-error/`MLEModel` likelihood, the RTS smoother, the `(log_sigma_obs, log_q)`
  parametrisation and its bounds, `Q_STARTS`, `BOUND_FACTOR`, the best-of-three-starts rule, the complex-step-safe
  `_clip_real`/`_dtype_of`/`update` path, `check_regressor`, `usable_window`, `resolve_pair` and the rolling-OLS
  reference.
- `beta_rw_var` remains a stated parameter, not an estimate. No parameter tuning, no fixture tuning, no threshold
  chosen to make a test pass.

## Item 4 policy — frozen before implementation (units, scaling, numerical justification)
The proposal's example "refuse or flag when sigma_obs2 is below a floor (e.g. 1e-10)" is a floor on an ABSOLUTE
variance. It is not adopted. Measurements (2026-10-31, scratch probes against this worktree's `src`, not evidence):
- **Units.** `sigma_obs^2` is in (log-price)^2 per session. It is exactly invariant under a change of price unit: A
  rescaled by k (log A shifted by log k) leaves `sigma_obs^2`, `beta`, its sd and the loglik bit-identical
  (measured at k = 3, 1e3, 1e-3).
- **Scaling.** It is NOT invariant to the data's own noise scale or to the stated `beta_rw_var`. With the shipped
  planted generator, real observation noise from 2e-4 down to zero produces an interior MLE pinned at
  `sigma_obs^2 ~ 6.2e-11 .. 9.8e-11` (sigma_obs ~ 7.9e-6 .. 9.9e-6, `sigma_obs2_at_bound = False`) with a meaningful
  `beta_filtered_sd ~ 1.5e-2`. An absolute 1e-10 floor would therefore call this legitimate low-noise pair
  degenerate, and a floor would still miss a degeneracy expressed at a different scale. An absolute variance floor
  is the wrong instrument.
- **Numerical anchor that already exists.** `LOG_SIGMA_OBS_BOUNDS` lower bound is `sigma_obs = 1e-8`, the smallest
  observation sd at which the statsmodels recursion was observed to stay positive definite in float64 (T-013: at
  `sigma_obs = 1e-8` the measured minimum eigenvalue is about -2.6e-17 on entries about 1.0). `sigma_obs2_at_bound`
  (within `BOUND_FACTOR = 10` in log sigma_obs) is therefore a fitted-parameter degeneracy signal, already computed
  and recorded in the `fit` artifact, but absent from the `summary`.
- **Data-level anchor.** On an exactly affine pair (`log A = 0.7 log B + 0.1`) the training OLS residual RMS after
  the `exp -> log` panel round trip is 6.8e-17 against a `float64` unit roundoff of 2.2e-16 (relative to
  `max(1, |log A|, |x|)` it is <= 1e-16); with a real 1e-6 noise it is 8.8e-7. A residual at the floating-point
  floor is the numerical statement that the pair is deterministic. Exactly deterministic A-flat and duplicate pairs
  can sit just ABOVE the `sigma_obs2_at_bound` threshold (measured: A flat gives sigma_obs = 1.04e-7,
  `sigma_obs2_at_bound = False`), so the bound flag alone misses them.
- **Chosen policy.** A pair is reported as `observation_noise_degenerate = True` when EITHER (a) the fitted
  observation variance is at its numerical lower bound (`fit["sigma_obs2_at_bound"]`), OR (b) the training-window
  OLS residual RMS is at the floating-point floor:
  `resid_rms <= 1e3 * eps * max(1, max|log A_train|, max|x_train|)` (eps = 2.220446049250313e-16).
  The threshold is 1e3 unit roundoffs — three orders above the measured accumulation floor and far below any real
  noise, and it is a RELATIVE, dimensionless test. **Behaviour: flag, do not refuse.** The hedge-ratio path remains
  meaningful (the ratio is exactly identified; measured beta_end = 0.700000 and 1.000000 on the exact pairs), but
  `beta_filtered_sd`, the standardised innovations and `loglik` are bound-limited rather than data-limited and are
  not interpretable as uncertainty or as a model-comparison score. Refusal stays reserved for the computation being
  invalid: a non-positive-definite filtered covariance (existing `MethodRefused`) or no finite likelihood from any
  start (existing `MethodRefused`).
- **Exposure.** `summary` and `fit` gain `observation_noise_degenerate` (bool) and `degenerate_note` (str);
  `summary` also gains the already-computed `sigma_obs2_at_bound` (bool). `stability` always appends the note, prefixed
  `flag raised - ` when degenerate. `SPEC.limitations` gains one sentence. No equation, no path column and no existing
  value changes.
  - Revision (2026-10-31, review disposition): frozen text said `str | None` and "appends the note when degenerate".
    The implementation always emits the note, stating which of the two states holds, because a reader should be told
    the observation-noise state rather than infer it from an absent key; the degenerate-case text and the
    `stability` prefix are unchanged. Recorded here after the first review raised the mismatch.

## Conventions for Items 1–3 (stated before coding)
1. **Unsupported figures.** Remove every decimal figure that T-013 could not reproduce from its recorded
   procedures, from the module docstring, `FILTER_COVERAGE_SCOPE`, `CENTRING_SCOPE`, `SPEC.limitations`,
   `summary["stability"]`, the guard's refusal text and the `_dtype_of` docstring. Keep the qualitative claim only
   where T-013 reproduced it (T-013 R5 for the gradient channel; T-013 R7 for the direction and the coverage
   collapse), and say plainly that the earlier figures came from an unrecorded generator and are not reproducible
   as stated. No new empirical numbers are invented; no new measurement script is added in this task.
2. **Training-window likelihood.** Keep the `loglik` key and its value unchanged in both `summary` and `fit`; add
   `loglik_scope` next to it in both: the likelihood is the KALMAN-FILTER likelihood of `log A` on the TRAINING
   window at the reported variances and prior, not a full-window or a held-out likelihood. `units` in the module
   docstring keeps "nats".
3. **Prior reuse.** One sentence in the module docstring ("No look-ahead") and `SPEC.limitations`: the OLS prior is
   built from the same training window the filter then re-reads, so a training-window filtered state is in-sample
   twice over; the centre and both variances are training-only and there is no test-window leakage. No computation
   change; the existing T-013 R4 causality test (bit-identical training statistics when the test window moves)
   remains the evidence.
4. **Version.** `kalman-hedge/1` -> `kalman-hedge/2`: additive summary/fit keys and user-visible text change; the
   filter, likelihood, smoother and fitted values do not. Historical stored records are not rewritten.

## Items
| ID | Severity | Repair | Acceptance |
| --- | --- | --- | --- |
| 1 | Medium (labelling) | qualified wording, unreproduced decimals removed (convention 1) | a test pins the absence of 403.465086 / 94.59 / 78.74 / 1.81 / 0.265 / 0.0271 / 3.7e-15 / 4.9e-7 in the user-visible texts and the presence of the not-reproducible qualification |
| 2 | Low | additive `loglik_scope` label; key not renamed (convention 2) | a test reads the label in `summary` and `fit` and re-checks the value is still the training-window likelihood |
| 3 | Low | prior-reuse disclosure (convention 3) | a test reads the docstring/limitation wording; the existing R4 causality pin still passes |
| 4 | Low-Medium | explicit deterministic/degenerate handling per the frozen policy | tests: exact-affine, exact-duplicate and A-flat pairs are flagged and still return the exact ratio; a legitimate low-noise pair (sigma_obs^2 ~ 6e-11) is NOT flagged; a non-PD covariance still refuses |

## Test pins that must move (documented, not loosened)
- `tests/unit/test_quant_kalman.py::test_the_headline_fields_carry_their_own_measured_scope` pins the DEFECT (the
  decimals are shipped). It is replaced by a pin of the repaired text: the decimals are absent, the scope text is
  present, and the long-form keys are still appended after `stability`.
- `tests/unit/test_quant_kalman_independent.py::test_R7_filter_coverage_scope_numbers_measured_not_reproducible_as_stated`
  ends with `"94.59" in K.FILTER_COVERAGE_SCOPE and "94.6%" in ...summary["stability"]`, which pins the DEFECT. Only
  that final assertion moves (to the absence of the decimals and the presence of the qualification); every
  qualitative measurement assertion above it is unchanged.
- `tests/unit/test_quant_kalman_independent.py::test_R8_summary_keys_do_not_mix_filtered_and_smoothed_and_loglik_is_training_only`
  gains one assertion (`summary["loglik_scope"]` present, equal to `fit["loglik_scope"]`, and naming the training
  window). This is an ADDED pin (it fails with `KeyError` on the base), not a relaxation; itemized here after the
  first review noted the omission.
- No other assertion is relaxed or removed. The `sigma_obs2`/`eig` disclosure pin in
  `test_R1_near_deterministic_pair_matches_own_recursion_and_guard_disclosure` stays as written (the engine still
  does not refuse), and it will additionally exercise the new flag.

## Acceptance
- [x] Imported T-013 tests (blob `6a8b039`) pass on the base before any test edit (`tests/unit/test_quant_kalman_independent.py`
      alone, 27 passed): stamp `20261031T105639563Z_f57f32_e1926f19`.
- [x] RED first for Item 4 and the Item 1/2/3 text labels: `20261031T110009517Z_9e0d17_e1926f19` (FAIL, 10 failed /
      41 passed; every failure in the intended item).
- [x] Smallest repair; filter/likelihood/smoother equations and all existing values unchanged; only the documented
      defect pins move (`git diff` changes are docstrings, scope constants, the guard text and additive summary/fit
      keys plus one private helper).
- [x] Focused acceptance selection passes through `verify.ps1` from this worktree (independent + existing kalman
      file, 51 passed), and a relevant caller selection passes (workbench/API + registry: `test_api_quant.py`,
      `test_quant_core.py`, 20 passed). Stamps in the Checks table below, including clean-tree re-runs at the
      bookkeeping HEAD.
- [x] A separate read-only review of the final code-changing commit; substantive findings resolved with focused
      rechecks. Round 1 on `33e51b3`: ACCEPT WITH CHANGES (one Medium, four Minors) -> fixed in `0e695b6` and `ee9f8d0`.
      Round 2 on `0e695b6`/`ee9f8d0`: ACCEPT.
- [x] Versioned `kalman-hedge/2`; historical outputs untouched (no stored record rewritten; no `web/` consumer and no
      test pins the version string).
- [x] Checkpoint at REVIEW with the tested identity, stamps, independent verdict, remaining limitations and
      integration recommendation (below).

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-018\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-31 12:23 | **PASS, 20 passed, 1 warning (Starlette testclient/httpx deprecation, also in the pre-integration run); caller, post-integration** | HEAD `61b159c` (integrated), detached, 0 changed paths; `egxlab` from `T-018-check\src` | `test_api_quant.py test_quant_core.py`, from `T-018-check` | `runs\20261031T122330630Z_211e60_61b159c7` |
| 2026-10-31 12:22 | **PASS, 51 passed; acceptance, post-integration** | HEAD `61b159c` (integrated), detached, 0 changed paths; `egxlab` from `T-018-check\src` | independent + `test_quant_kalman.py`, from `T-018-check` | `runs\20261031T122256057Z_2cb1ed_61b159c7` |
| 2026-10-31 11:52 | **PASS, 20 passed; caller, final code tree** | HEAD `ee9f8d0` + 0 changed paths | `test_api_quant.py test_quant_core.py` | `runs\20261031T115254884Z_e9fc26_ee9f8d0e` |
| 2026-10-31 11:52 | **PASS, 51 passed; acceptance, final reviewed tree** | HEAD `ee9f8d0` + 0 changed paths | independent + `test_quant_kalman.py` | `runs\20261031T115205434Z_c9e860_ee9f8d0e` |
| 2026-10-31 11:51 | PASS, 51 passed; acceptance after the wording fix (pre-commit) | HEAD `0e695b6` + dirty `183226` | acceptance | `runs\20261031T115109160Z_183226_0e695b6b` |
| 2026-10-31 11:41 | **PASS, 20 passed; caller** | HEAD `0e695b6` + 0 changed paths | `test_api_quant.py test_quant_core.py` | `runs\20261031T114137111Z_6280e4_0e695b6b` |
| 2026-10-31 11:40 | **PASS, 51 passed; acceptance** | HEAD `0e695b6` + 0 changed paths | acceptance | `runs\20261031T114038733Z_c11221_0e695b6b` |
| 2026-10-31 11:40 | PASS, 20 passed; caller after the review fixes (pre-commit) | HEAD `66d0cda` + dirty `f57776` | caller | `runs\20261031T114008264Z_f57776_66d0cda1` |
| 2026-10-31 11:38 | PASS, 51 passed; acceptance after the review fixes (pre-commit) | HEAD `66d0cda` + dirty `f10a9c` | acceptance | `runs\20261031T113858334Z_f10a9c_66d0cda1` |
| 2026-10-31 11:10 | **PASS, 20 passed; caller, clean tree** | HEAD `66d0cda` + 0 changed paths | `test_api_quant.py test_quant_core.py` | `runs\20261031T111036931Z_bc6c9b_66d0cda1` |
| 2026-10-31 11:10 | **PASS, 51 passed; acceptance, clean tree** | HEAD `66d0cda` + 0 changed paths | acceptance | `runs\20261031T111008200Z_78a969_66d0cda1` |
| 2026-10-31 11:08 | PASS, 20 passed; caller on the code tree | HEAD `e1926f1` + dirty `62cdbe0` (4 changed paths) | caller | `runs\20261031T110800678Z_5fedec_e1926f19` |
| 2026-10-31 11:07 | PASS, 51 passed; acceptance on the code tree | HEAD `e1926f1` + dirty `62cdbe0` | acceptance | `runs\20261031T110725953Z_5b84ad_e1926f19` |
| 2026-10-31 11:00 | FAIL, 10 failed / 41 passed (the intended RED) | HEAD `e1926f1` + dirty `bc966b7` (3 changed paths) | acceptance, `--tb=line` | `runs\20261031T110009517Z_9e0d17_e1926f19` |
| 2026-10-31 10:56 | PASS, 27 passed; provenance on the untouched base | HEAD `e1926f1` + dirty `89fb162` (task file + imported test file only; engine unmodified) | independent file alone | `runs\20261031T105639563Z_f57f32_e1926f19` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `0e695b6` / `ee9f8d0` | AQR Auditor subagent (independent context; separate read-only agent; requested model unspecified, session default) | **ACCEPT.** `ee9f8d0` is text-only inside `FILTER_COVERAGE_SCOPE` and removes the innovation text's unrecorded constant-scenario value; all 33 unreproduced figures absent; 51 passed re-run with the worktree on `PYTHONPATH`; both clean stamps are 0-path PASS at `ee9f8d0`. Residual caveat (proposal-level, not a defect): under one branch of the R7 disjunction the constant-scenario innovation sd is not independently pinned by a recorded value | Accepted; the text now attributes the unit variance to the model rather than to a measurement |
| `33e51b3` | AQR Auditor subagent (independent context; separate read-only agent; requested model unspecified, session default) | **ACCEPT WITH CHANGES** (no engine defect in the filter, likelihood or smoother). Medium: FILTER_COVERAGE_SCOPE claimed a fixed-hyper-parameter experiment T-013 never recorded. Minors: helper docstring overstated strict scale invariance; the R8 added pin was not itemized; policy said `str \| None` while the code always emits a note; the T-018 test mirror used a full-window scale | Medium and the docstring/mirror minors fixed in `0e695b6` (and `ee9f8d0`); policy revision and R8 pin recorded here; no assertion relaxed |

## Log (newest first)
- 2026-10-31 12:25 integration (owner-authorised, local only; integrator Claude Code / claude-opus-5-5): the main
  checkout was clean at `e1926f1`, which is `task/T-018`'s base; the T-018 worktree was clean at `61b159c`. Verified
  first: the clean PASS stamps at `ee9f8d0` (acceptance 51, caller 20; 0 changed paths; imports from the T-018
  worktree) and that `61b159c`, the only successor, changes only this task file. Integrated as a fast-forward
  `e1926f1 -> 61b159c`, with no merge, conflict or resolution. Post-integration checks through `verify.ps1
  -ExpectBranch DETACHED` (test-home) in `C:\Users\mofah\Desktop\AQR-EGX-wt\T-018-check`: acceptance 51 passed
  (`20261031T122256057Z_2cb1ed_61b159c7`), caller 20 passed (`20261031T122330630Z_211e60_61b159c7`); counts from
  junit.xml; both stamps 0 changed paths, `egxlab_file` and `pythonpath_used` inside `T-018-check\src`, no
  protected-path warnings, no evidence violations. No direct PYTHONPATH run, no full suite (no new concern: the
  integrated code equals the reviewed `ee9f8d0`), no production-data run, no push. The `T-018` and `T-018-check`
  worktrees are retained pending the owner's agreement to remove them.
- 2026-10-31 11:55 lead: review round 2 ACCEPT on `ee9f8d0`; task file updated with both reviews, dispositions, all
  stamps and the integration recommendation. STOP AT REVIEW.
- 2026-10-31 11:50 lead: review round 1 (on `33e51b3`) returned ACCEPT WITH CHANGES. Medium: an unsupported
  fixed-hyper-parameter claim removed in `0e695b6`. Minors: helper docstring reworded scale-relative, test mirror
  sliced to the training window, R8 pin itemized, always-emitted `degenerate_note` recorded as a policy revision.
  Follow-up `ee9f8d0` removed the last unrecorded constant-scenario innovation reading; clean stamps re-taken.
- 2026-10-31 11:10 lead: implementation committed as `33e51b3` (`src/egxlab/quant/kalman.py`,
  `tests/unit/test_quant_kalman.py`, imported `tests/unit/test_quant_kalman_independent.py`). Acceptance 51 passed,
  caller 20 passed. Policy applied exactly as frozen: `observation_noise_degenerate` =
  `sigma_obs2_at_bound OR training-residual-at-float64-floor`, a flag (not a refusal); `loglik_scope` additive; prior
  reuse disclosed in the docstring and limitations; unreproduced decimals removed with the reason stated.
- 2026-10-31 11:00 lead: RED captured before production edits (10 failed / 41 passed).
- 2026-10-31 10:56 lead: imported the T-013 independent tests byte-identically; 27 passed on the untouched base.
- 2026-10-31 start: confirmed no T-018 task file, branch, worktree or record exists (the only `T-018` strings at HEAD
  are the queue lines in T-011/T-016); created `task/T-018` from the integration commit `e1926f1`; recorded
  ownership here. Probed the degeneracy numerics (units, price-rescaling invariance, legitimate low-noise plateau,
  float64 residual floor) and froze the Item 4 policy above before any code edit.
- 2026-10-28 preparation (T-013 lead): proposal recorded as a file only.

## Checkpoint (REVIEW)
- **Tested identity.** Final code commit `ee9f8d0` on `task/T-018`; clean-tree PASS stamps
  `20261031T115205434Z_c9e860_ee9f8d0e` (acceptance, 51 passed) and `20261031T115254884Z_e9fc26_ee9f8d0e` (caller,
  20 passed), both `0 changed paths`. The engine file is byte-identical to `33e51b3`'s except the three review-fix
  text changes; imports resolve from `C:\Users\mofah\Desktop\AQR-EGX-wt\T-018\src` (stamp `runtime.egxlab_file` and
  `pythonpath_used`).
- **Behaviour change.** Version `kalman-hedge/2`: additive `summary`/`fit` keys (`loglik_scope`,
  `observation_noise_degenerate`, `degenerate_note`, and `sigma_obs2_at_bound` in the summary), qualified text, and
  the degenerate-pair flag. No fitted value, no path column, no likelihood and no smoother output changes.
- **Remaining limitations.** (1) The Item 4 flag is a diagnostic, not a refusal: the ratio is exact but the sd and
  innovations are bound-limited on a degenerate pair, and the text says so. (2) The 1e3*eps threshold is a stated
  numerical convention, not a calibrated test; it cannot distinguish a training window that is exactly affine from a
  pair that is exactly affine throughout, and flags both. (3) The coverage direction is reproduced, not the original
  decimals; the constant-scenario innovation sd is not independently re-measured (the text no longer claims it).
  (4) No production-data run: the engine remains `production_data_eligible = NO`.
- **Integration recommendation.** After owner approval, merge `task/T-018` (code commits `33e51b3`, `0e695b6`,
  `ee9f8d0`, plus the bookkeeping commits) into the main checkout's integration branch, then re-run the acceptance
  selection in a detached check worktree (`git worktree add ... -detach <sha>`, `verify.ps1 -ExpectBranch DETACHED`).
  No push; worktree removal only with the owner's agreement.

## Next action
Owner: agree (or not) to remove the `T-018` and `T-018-check` worktrees with `git worktree remove` (the branch stays);
decide separately on any push (D5). The remaining limitations in the REVIEW checkpoint stand unchanged: the Item 4
flag is a diagnostic with a stated, uncalibrated 1e3*eps threshold (not a refusal); the coverage figures are
qualitative only; the engine is not statistically validated and stays `production_data_eligible = NO`.
