# T-032 — Independent leakage and evaluation-integrity verification of the ML workbench (DR-010)

Status: REVIEW (verification complete; two defects reproduced as strict xfails, no `src/` change; not pushed, not integrated)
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
- 2026-10-28 (owner, chat; copied from `docs/tasks/T-012-...md`): "Confirmed: run the proposed engine queue ... under the same workflow."
- 2026-10-28 (owner, paper-conformance amendment, `outputs\paper_based_engine_verification_20261028\WORKER_HANDOFF.md`, as quoted in T-012): "Do not change mathematics merely to pass tests; distinguish published methods from custom variants."
- Open, not decided here: T-025 finding B-3 (embargo default 0 is an OWNER decision, `outputs\tasks\T-025\FINDINGS_REGISTER.md`).
  This task tests what the workbench does and discloses it; it changes no default (the workbench has no embargo parameter).
- T-028's own owner-decision list is not in this worktree or in `outputs\tasks\T-028\` (only `VERIFIER_BRIEF.md` is
  there); the brief's hard rules are followed instead.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-02 23:46 | FAIL as expected: 1 failed, 21 passed; the only offender is `unit/test_quant_factors_independent.py` line 62 (E-10, T-029); this task's file is not listed | HEAD `cf2e55e`, clean | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `runs\20261102T234604544Z_2b5ef9_cf2e55e1` |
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

## Log (newest first)
- 2026-11-03 verifier: worktree read, specification frozen; optional dependencies present (scikit-learn 1.9.1, lightgbm 4.7.0); no install performed.

## Findings (for the director; repairs are separate tasks)
- DEFECT-1 (Low/Medium, strict xfail x2): a `+inf` close (also `Decimal('Infinity')` through `put_bars`, which `validate_bar` accepts)
  is not an `INVALID_VALUE` (`dataset.py` `bad` mask tests NaN and `<= 0` only), so the row whose label ends on it is LABELLED up from
  an invalid price.
- DEFECT-2 (Low, presentation, strict xfail): the only calibration disclosure reads "Forest probabilities ..."; LightGBM p(up) is also
  uncalibrated and the same list labels it.
- Disclosure, no change: embargo is 0 and not a parameter (T-025 B-3 stays an owner decision); a training label may end exactly on the
  first test session (N rows per fold that a closed-interval purge would drop).
- Observation (Low): holdout looks are per dataset id; a plain run on dataset A does not warn that dataset B's examined holdout lies in
  A's research folds (only tuning does). ECE is stored but undocumented. `ml-tune` message omits the selection-bias statement
  (it is in the result notes).
- Signal strength of the planted panel was raised once after the first run showed the AR(1) 0.6 signal too weak for the declared skill
  threshold (see VERIFIER_LOG.md); thresholds are loose bounds well below the observed values.

## Log (continued)
- 2026-11-03 verifier: tests `cf2e55e`; three stamps recorded; conformance record written.

## Next action
Independent review of the commit that carries this file (tests at `cf2e55e`); then the director decides repair tasks for DEFECT-1 and DEFECT-2.
