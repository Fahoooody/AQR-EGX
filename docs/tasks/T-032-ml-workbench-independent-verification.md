# T-032 — Independent leakage and evaluation-integrity verification of the ML workbench (DR-010)

Status: DONE (verification; two Opus reviews, final changed-lines check ACCEPT by the director at `022c27e`; DEFECT-1..3 reproduced as strict xfails, no `src/` change; repairs → T-039)
Writer: Claude Code / Sonnet 5.5 (verifier, sole writer of this worktree), since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-032   Branch: task/T-032   Base: 9ce59643 (`9ce5964`, T-012 merge into the integration branch)
Resources: test-home
Frontend checks: not needed (verification tests only; the API write routes are read only for this task)

## Goal
Verify, with independent constructions (planted signals and synthetic panels built in the test file), that
`src/egxlab/research/ml/{dataset,models,tuning,workbench}.py` keeps the chronological, purge, label-maturity,
train-only-fit, feature/target alignment, tuning/holdout separation, baseline, seed, refusal, identity and labelling
rules of `docs/WORKER_RULES.md` rule 9 and DR-010. This is a leakage/evaluation-integrity verification, not a paper
conformance exercise. Nothing here is investment validation and no EGX data is used.

## Scope
Editable: `tests/unit/test_ml_workbench_independent.py` (new); this file.
Read only: `src/**` (including `src/egxlab/api/app.py` and `contracts.py`: presentation gaps are reported, not fixed),
existing tests `test_ml_workbench.py`, `test_ml_tuning.py`, `test_ml_lightgbm.py`, DR-010, the paper library.
Out of scope: any change under `src/`; repairs (a defect becomes a strict xfail plus a report; the director opens a
repair task); real data; installs; push; integration.

## Frozen specification (written before any comparison with engine output)
Time convention (DR-010 sections 3-5, read before testing): rows are (security, exchange session t); features use
sessions t-20..t; label `up_after_h` = 1 if close(t+h) > close(t), t+h counted in exchange sessions; a training row
needs `label_available_at` and `feature_available_at` both at or before the fold cutoff, which is the earliest
`feature_available_at` among rows of the first test session; training rows are those with session before the test
window; research test rows whose label ends on or after `holdout_start` are not scored; the holdout is scored only on
request and every attempt of such a run is a look; tuning runs `examine_holdout=False` only.

Independent oracles used (none taken from engine output): own numpy feature loops; own re-derivation of each fold's
training set from the stored dataset rows and its own cutoff; label-flip and future-perturbation invariance;
byte-for-byte run equality; planted-mutation monkeypatches that must make the checker fail.

Items and verdict vocabulary: CONFORMS_WITHIN_TESTED_SCOPE / DEFECT / UNRESOLVED / NOT APPLICABLE.
1 chronological splits, purge, embargo, label maturity. 2 train-only preprocessing. 3 feature/target alignment.
4 tuning vs final evaluation, holdout access. 5 baseline. 6 seeds. 7 missing/invalid input and refusals.
8 artifact identity and reopening. 9 unsupported claims in labels.

Paper layer (only what a paper defines is pinned; none of P007, P008, P009 defines a catalogue model, which is
`base_rate`, `random_forest` or `lightgbm`): P053 Gu, Kelly and Xiu, "Empirical Asset Pricing via Machine Learning"
(NBER w25398, 2019 revision; SHA-256 `cf4ebd0a103c7714235c8e464e060c96f9f7332c4e82b2219f2560767d928c66`, equals
`PDF_HASHES.sha256`) section 2.1 (PDF p. 10-11) and Appendix D (PDF p. 65), Appendix B.2 Algorithm 3 (PDF p. 62).
Pinned for what it defines: three disjoint time periods in temporal order (training, validation, testing); tuning
chosen on the validation sample from a model estimated on the training sample alone; the testing sample "used for
neither estimation nor tuning"; no cross-validation, to keep temporal order; the fixed/rolling/recursive refitting
schemes. NOT pinned: R2oos, the monthly refit schedule, GKX's validation window sizes, forest settings. DR-010's
expanding-window folds, base-rate benchmark and AUC/Brier/ECE metrics are AQR conventions.

## Acceptance
- [x] Pre-registration committed before the tests (this file).
- [x] `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-032 -CommandLine "python -m pytest tests/unit/test_ml_workbench_independent.py -p no:randomly -rfEsxX"` passes on a clean committed tree.
- [x] Existing engine tests pass unchanged:
      `... -CommandLine "python -m pytest tests/unit/test_ml_workbench.py tests/unit/test_ml_tuning.py tests/unit/test_ml_lightgbm.py -p no:randomly -rfEsxX"`.
- [x] `... -CommandLine "python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX"`: the only
      acceptable offender is `tests/unit/test_quant_factors_independent.py` (line 62, finding E-10, repaired
      separately in T-029). The new test file must not appear. This failure is known at base `9ce5964`.
- [x] Four artifact tags pinned by assertion: `ml-dataset/1`, `ml-models/1`, `ml-run/1`, `ml-tuning/1`.
- [x] Planted-mutation checks show each leakage test fails on a deliberately leaky implementation.
- [x] Conformance record and VERIFIER_LOG under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-032\conformance\`.

## Owner decisions
Verbatim from `git show task/T-028:docs/tasks/T-028-engine-completion-scope.md` (Owner decisions):
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).
- Open, not decided here (T-028): B-3 embargo default (T-025 `FINDINGS_REGISTER.md`). This task discloses what the workbench
  does and changes no default (the workbench has no embargo parameter).
- Also recorded earlier: 2026-10-28 "Do not change mathematics merely to pass tests; distinguish published methods from custom variants." (WORKER_HANDOFF, as quoted in T-012).

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-03 00:09 | FAIL as expected at base `9ce5964`: 1 failed, 21 passed; only offender `unit/test_quant_factors_independent.py` (E-10); this file not listed | HEAD `3ced9ed`, clean | isolation test, `-p no:randomly -rfEsxX` | `runs\20261103T000907753Z_71699c_3ced9ed3` |
| 2026-11-03 00:07 | PASS, 51 passed (existing ML tests) | HEAD `3ced9ed`, clean | the three existing ML files | `runs\20261103T000731957Z_2eeeda_3ced9ed3` |
| 2026-11-03 00:06 | PASS, 37 passed, 5 xfailed (strict); defect pins removed | HEAD `3ced9ed`, clean | new file | `runs\20261103T000641695Z_9fe245_3ced9ed3` |
| (superseded, f83cc46) 2026-11-03 00:05 | FAIL as expected at base `9ce5964`: 1 failed, 21 passed; only offender `unit/test_quant_factors_independent.py` line 62 (E-10, T-029); this file not listed | HEAD `f83cc46`, clean | isolation test, `-p no:randomly -rfEsxX` | `runs\20261103T000454818Z_10a7b9_f83cc463` |
| 2026-11-03 00:02 | PASS, 51 passed (existing ML tests) | HEAD `f83cc46`, clean | the three existing ML files | `runs\20261103T000234270Z_691826_f83cc463` |
| 2026-11-03 00:01 | PASS, 40 passed, 5 xfailed (strict) | HEAD `f83cc46`, clean | new file | `runs\20261103T000113733Z_e80b12_f83cc463` |
| (superseded) 2026-11-02 23:46 | FAIL as expected: 1 failed, 21 passed; the only offender is `unit/test_quant_factors_independent.py` line 62 (E-10, T-029); this task's file is not listed | HEAD `cf2e55e`, clean | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `runs\20261102T234604544Z_2b5ef9_cf2e55e1` |
| 2026-11-02 23:44 | PASS, 51 passed (existing ML tests, unchanged) | HEAD `cf2e55e`, clean | `python -m pytest tests/unit/test_ml_workbench.py tests/unit/test_ml_tuning.py tests/unit/test_ml_lightgbm.py -p no:randomly -rfEsxX` | `runs\20261102T234431573Z_be5f39_cf2e55e1` |
| 2026-11-02 23:43 | PASS, 38 passed, 3 xfailed (strict), 6 warnings | HEAD `cf2e55e`, clean | `python -m pytest tests/unit/test_ml_workbench_independent.py -p no:randomly -rfEsxX` | `runs\20261102T234350110Z_bfebee_cf2e55e1` |

(Stamp folders are under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-032\`.)

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-03 | Conformance record, verifier log, probes (P053 extraction, infinity via the store) | verifier | `outputs\tasks\T-032\conformance\CONFORMANCE_RECORDS.md`, `VERIFIER_LOG.md`, `probes\` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| cf2e55e (head 739fb6d) | Claude Code / Opus 5.5, `outputs\tasks\T-032\review\REVIEW_1.md` | ACCEPT_WITH_CHANGES: F1 overlapping-holdout looks (now DEFECT-3, MEDIUM); F2 DEFECT-1 also covers volume, reachability narrower; F3 feature-clock maturity not exercised; F4 4c gap built in; F5 item 5 post-hoc positive control | Amendment `f83cc46`: DEFECT-3 xfail, volume xfail, test_1e mutant, relabels (records amended), owner decisions quoted. Re-review of changed scope only |
| 3ced9ed (head 6a8c528) | Claude Code / Opus 5.5 (`egx-reviewer`, re-review of changed scope), `outputs\tasks\T-032\review\REVIEW_2.md`, simulated-repair trees `review\tree_*` | ACCEPT_WITH_CHANGES: F1–F5 confirmed fixed; every strict xfail passes under a simulated correct repair. R2-1 LOW: the store-route DEFECT-1 xfail would stay failing if only `validate_bar` were fixed. R2-2 LOW: `test_9_ece` still pinned the absence of an ECE disclosure. R2-3/R2-4 INFO: required repair shape for test_4e; stale wording | All four applied in `022c27e` (tests) and the task file |
| 022c27e (changed lines `3ced9ed..022c27e` only) | Claude Code / Opus 5.5 (T-028 director; verifier Sonnet 5.5) | **ACCEPT.** The store-route xfail now accepts either correct route (quarantined revision keeping the label from the original finite close, or no LABELLED row); the ECE pin assertion is removed; no other test line changed. Stamp `runs\20261103T042056732Z_004abb_022c27e1` (37 passed, 5 xfailed) | DONE as a verification; integrated by the director; repairs → T-039 |

## Log (newest first)
- 2026-11-03 verifier: worktree read, specification frozen; optional dependencies present (scikit-learn 1.9.1, lightgbm 4.7.0); no install performed.

## Findings (for the director; repairs are separate tasks)
- DEFECT-1 (Low, strict xfail x3: close via `build_rows`, close via the store, volume): a `+inf` close or volume (also `Decimal('Infinity')`
  through direct `put_bars`, which `validate_bar` accepts) is not an `INVALID_VALUE` (`dataset.py` `bad` mask tests NaN and `<= 0`
  only), so a row is LABELLED from an invalid price or gets `volume_ratio_20 = 0.0`. Reachable only via direct `put_bars` / `build_rows`.
  The store-route xfail passes after either repair: dataset.py excludes the row, or `validate_bar` quarantines the bar (quarantined == 1
  and the label equals the one from the original finite close). The two `build_rows` xfails need the dataset.py repair.
- DEFECT-3 (MEDIUM, rule 9, strict xfail `test_4e`): holdout looks are per dataset id. For `test_4e` to pass, a repair must (a) count
  overlapping datasets' examined holdouts inside `holdout_looks` (A's count is at least 1 once B's overlapping holdout is examined), and
  (b) put the word "overlap" or "warning" in the result of a holdout run (`MLRunResult`). A separate function or a warning only in
  `run_detail` leaves the test red.
- DEFECT-2 (Low, presentation, strict xfail): the only calibration disclosure reads "Forest probabilities ..."; LightGBM p(up) is also
  uncalibrated and the same list labels it.
- Disclosure, no change: embargo is 0 and not a parameter (T-025 B-3 stays an owner decision); a training label may end exactly on the
  first test session (N rows per fold that a closed-interval purge would drop).
- Observation (Low): ECE is stored but undocumented (no test pins this). `ml-tune` message omits the selection-bias statement
  (it is in the result notes).
- Signal strength of the planted panel was raised once after the first run showed the AR(1) 0.6 signal too weak for the declared skill
  threshold (see VERIFIER_LOG.md); thresholds are loose bounds well below the observed values.

## Log (continued)
- 2026-11-03 verifier: tests `cf2e55e`; three stamps recorded; conformance record written.

## Amendment 1 (post-review, tests `f83cc46`)
- DEFECT-3 (MEDIUM, rule 9): holdout looks are per dataset id; A's holdout inside B's examined holdout: A reports 0 looks, no warning (strict xfail `test_4e`; `test_4d` asserts only that a tuning warns, no pin of the defect).
- DEFECT-1 widened to +inf volume (strict xfail). Reachable only via direct `put_bars` / `build_rows` (CSV import rejects non-finite values; DEMO data is finite).
- Observation for a separate market-data task, not tested: `validate_bar` accepts `Decimal('Infinity')` and raises on `Decimal('NaN')` instead of quarantining.
- F3: `test_1e` adds a stray delayed bar so a cutoff falls between feature and label times; the mutant dropping `ft <= cutoff` is caught.
- Relabels (F4/F5): 4c = disclosure present, selection-optimism magnitude NOT TESTED (gap built in by the regime flip); item 5 = baseline construction plus one post-hoc positive control, no power claim. Numeric thresholds were not in pre-registration `b81f5e8`.

## Amendment 2 (tests `3ced9ed`)
- Director rule: no passing test asserts output that a strict xfail declares defective. Removed the pins for DEFECT-1 (+inf close, +inf volume), DEFECT-2 and DEFECT-3 (`test_4d` kept only its correct tuning-warning part). Only the strict xfails remain. Log: 2026-11-03 amendment 2 stamped on `3ced9ed`.

## Amendment 3 (tests `022c27e`, review 2 fixes)
- R2-1: the store-route DEFECT-1 xfail also accepts the market-data repair. R2-2: the ECE-undocumented assertion is dropped. R2-3/R2-4: wording above corrected.
- Stamp: new file 37 passed, 5 xfailed, `runs\20261103T042056732Z_004abb_022c27e1` (clean tree `022c27e`). Other files unchanged since `3ced9ed`.

## Next action
None in this task. DEFECT-1/2/3 are repaired in T-039; the shared `validate_bar` non-finite issue is recorded in T-028 as a market-data dependency (not engine scope).
