# T-016 — Covariance engine labelling and small-fix repair (from T-009)

Status: DONE (2026-10-31): repair verified at the final code commit `3803944` and independently reviewed **ACCEPT**
(bookkeeping `0be0e79`, `3e00526`). The repair changes wording, one flag's basis, one note condition, one test tolerance
and the version string; it does not change the cleaning arithmetic. **Locally integrated** (owner-authorised
2026-10-31) into `claude/egx-quant-lab-build-xrej1s` at `3e00526`, a fast-forward from `c286a18`; the post-integration
acceptance selection passed on the integrated commit (`20261031T083423459Z_5f0cb2_3e00526e`, 137 passed). The branch
tip after this bookkeeping record is `1f36a75`, which differs from the tested `3e00526` only in this task file. Not
pushed.
Writer: Qoder Desktop / requested model unspecified (session default)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-016   Branch: task/T-016   Base: `c286a18` (the integration commit
current at start, which already contains T-011's `mp-cleaning/4` and T-021/T-022; T-009's independent tests are not on
the integration branch and are imported here from `task/T-009` at blob `b174a48`)
Resources: test-home
Frontend checks: not needed (no API payload shape changes; one summary value changes, see Version)
Tests: `tests/unit/test_quant_covariance_independent.py` imported from T-009 at `eab9479` (blob verification below)

## Goal
Repair the T-009 findings in `src/egxlab/quant/covariance.py` without changing the cleaning mathematics. Evidence:
`outputs\tasks\T-009\conformance\CONFORMANCE_RECORDS.md`, `verification\VERIFIER_LOG.md`, `REVIEW_1.md`; tests at
T-009 `eab9479`.

## Recovered queue (2026-10-31, corrected against the task records, not main's lagging copies)
Mapping verified from each task file's own title and Goal line: the verification task owns the family and the repair
task is its file-only successor.
- Frontier: T-008 verification DONE/reviewed (`0d1544d` ACCEPT); repair **T-011** DONE and locally integrated
  (`c8e907f` ACCEPT).
- Covariance: T-009 verification DONE/reviewed (`eab9479` ACCEPT); repair **T-016** (this task) DONE/reviewed and now
  locally integrated at `3e00526`.
- Factors: T-010 verification DONE/reviewed (`feb5c13` ACCEPT); repair **T-017** PROPOSED (file only, on `task/T-010`
  until its own branch exists).
- Pairs: T-012 verification DONE/reviewed (`46c01ec` ACCEPT); repair **T-015** PROPOSED (file only).
- Kalman: T-013 verification DONE/reviewed (`7bbd3b8` ACCEPT); repair **T-018** PROPOSED (file only).
- Regression: T-014 verification DONE/reviewed (`1cea52c` ACCEPT); repair **T-019** PROPOSED (file only).
- T-020/T-021/T-022 DONE; T-021/T-022 integrated. Follow-on families in the source register remain
  FOLLOW_ON_NOT_DISPATCHED and are not part of this queue.
- **Correction (2026-10-31):** an earlier shorthand paired T-010 with T-012 under one family and put T-015 under pairs.
  The records are unambiguous: T-010 is the FACTORS verification (repair T-017), T-012 is the PAIRS verification
  (repair T-015), T-013 is KALMAN (T-018) and T-014 is REGRESSION (T-019).
- Integration state (2026-10-31): only T-011, T-016, T-021 and T-022 are on the integration branch. The verification
  branches T-009, T-010, T-012, T-013, T-014 and T-020 are reviewed but NOT integrated, so their independent test files
  are not on main. T-016 brings covariance's independent file onto main; the other families' remain on their branches.
  That is an integration gap for the owner, not a verification gap.
- Stale item corrected: T-016's draft said `mp-cleaning/4` only if a summary value changes. T-011 already used
  `mp-cleaning/4` on the integration branch, so this repair bumps to `mp-cleaning/5` (see Version).

## Owner decisions
- 2026-10-28 (T-009 lead, recorded in the proposal): these are wording, flag and tolerance fixes; no computation of
  the cleaned covariance is wrong; owner approval needed.
- 2026-10-31 (owner, chat): "Resume the first unfinished, unowned item in that order." Recorded as the go-ahead for
  this prepared item: T-016 is the first unfinished, unowned task in the confirmed queue (frontier ->
  covariance -> ...), its scope is the frozen list below, and it changes no objective, estimator, formula or
  threshold. No integration and no push.

## Items
| ID | Severity | Repair | Acceptance |
| --- | --- | --- | --- |
| F-4 | Low-Medium | Reword the docstring: P012 identifies a noise band (and says in-band eigenvalues "might contain some information") and only proposes a trace-preserving constant; the clipping-plus-rescale algorithm follows later sources not in the library | the F-4 pin is replaced by a test of the new wording, change logged |
| S3 | Low | State that the edges use P012's nominal sigma^2 = 1 and that the paper's market-mode/fitted sigma^2 refinement is not implemented | test reads the docstring/limitations |
| S4 | Low | State that every eigenvalue <= lambda_plus is replaced, including those below lambda_minus (one-sided), unlike P012's two-sided band | same |
| G8 | Low | Relabel the four measured figures as historical (pre-guard) and not reproducible as stated, or drop the decimals | same |
| F-1 | Low | Compute `train_rows_rank_deficient` on the centred training matrix | the F-1 strict xfail passes as written |
| F-2 | Low | `covariance_raw_note` claims an amendment only when PyPortfolioOpt actually changed the matrix | the F-2 strict xfail passes |
| F-3 | Low | duplicate-baseline drop: `allclose(..., rtol=0, atol=1e-12)` | the F-3 strict xfail passes |

## Version
`mp-cleaning/5`: F-1 and F-2 change summary values (`train_rows_rank_deficient`, `covariance_raw_note`). `mp-cleaning/4`
belongs to T-011's out-of-sample cost change and stays in the history. Old stored records are not rewritten.

## Test pins that must move with the behaviour (documented, not loosened)
- `test_F1_pin_flag_uses_uncentered_rank_so_an_affine_duplicate_reads_full_rank`, `test_F2_pin_note_claims_an_amendment_that_did_not_happen`,
  `test_F3_pin_current_tolerance_is_relative_1e5_not_absolute_1e12` pin the DEFECT. They are replaced by pins of the
  repaired behaviour; the three strict xfail assertions are not edited, only their markers are removed.
- `test_P012_edges_with_explicit_sigma_squared_pin_S3_nominal_edge_only` currently forbids the words "fitted sigma"
  in the docstring; it is updated to REQUIRE the new disclosure (the forbidden-word form would forbid the repair).
- `test_the_engine_is_registered_and_reports_its_contract` (tests/unit/test_quant_covariance.py) pins the version
  string; it moves to `mp-cleaning/5`.

## Acceptance
- [x] RED stamp first for F-1/F-2/F-3 (markers removed, failing on the base): `20261031T080613989Z_360fe6_6770acf3`,
      3 failed on the unrepaired engine at `6770acf`.
- [x] Repairs pass without editing the three control assertions (only their xfail markers were removed; the three
      defect pins were replaced, as recorded above).
- [x] All T-009 tests and its Acceptance selection pass: 69 passed / 137 passed at `3803944`
      (`20261031T081323999Z_32c1bd_3803944a`).
- [x] A separate reviewer: AQR Auditor subagent, read only, **ACCEPT** at `3803944` (three Low findings, dispositions
      below; it ran one focused check, 69 passed at `0be0e79`).

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-016\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-31 08:34 | **PASS, 137 passed, 1 warning; post-integration** | HEAD `3e00526` (integrated), detached, 0 changed paths | Acceptance selection (7 files), `-rxX`, from `T-016-check` | `runs\20261031T083423459Z_5f0cb2_3e00526e` |
| 2026-10-31 08:23 | PASS, 69 passed (run by the independent reviewer) | HEAD `0be0e79` (code-identical to `3803944`), 0 changed paths | independent + existing covariance files | `runs\20261031T082347114Z_d62f15_0be0e79e` |
| 2026-10-31 08:13 | **PASS, 137 passed, 1 warning; clean, final** | HEAD `3803944`, 0 changed paths | Acceptance selection (7 files), `-rxX` | `runs\20261031T081323999Z_32c1bd_3803944a` |
| 2026-10-31 08:12 | PASS, 69 passed | `4dc23a6` + dirty (2 paths) | independent + existing covariance files | `runs\20261031T081241820Z_770d5c_4dc23a69` |
| 2026-10-31 08:10 | PASS, 137 passed, 1 warning; clean | HEAD `4dc23a6`, 0 changed paths | Acceptance selection (7 files), `-rxX` | `runs\20261031T081058686Z_75f6fa_4dc23a69` |
| 2026-10-31 08:10 | PASS, 69 passed | `6770acf` + dirty (3 paths) | independent + existing covariance files | `runs\20261031T081023282Z_6d5f51_6770acf3` |
| 2026-10-31 08:08 | FAIL, 3 failed — expected: the three OLD defect pins on the repaired engine (they pin the defect) | `6770acf` + dirty | F-1/F-2/F-3 old pins | `runs\20261031T080812920Z_c54a20_6770acf3` |
| 2026-10-31 08:08 | FAIL, 1 failed — expected: the OLD F-1 pin (diagnostic, `--tb=long`) | `6770acf` + dirty (2 paths) | F-1 old pin alone | `runs\20261031T080835761Z_5be80e_6770acf3` |
| 2026-10-31 08:08 | FAIL, 1 failed — expected: the OLD F-1 pin after the repair (diagnostic detail) | `6770acf` + dirty | F-1 old pin alone, `--tb=long` | `runs\20261031T080853480Z_9e81ab_6770acf3` |
| 2026-10-31 08:06 | **FAIL (RED, intended), 3 failed** | `6770acf` + dirty test file (markers removed), unrepaired engine | F-1/F-2/F-3 controls, `-rxX` | `runs\20261031T080613989Z_360fe6_6770acf3` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `3803944` | AQR Auditor subagent, read only (model chosen by the agent definition; not known to this session) | **ACCEPT**. L-A: one of the eight run stamps was unrecorded (the `--tb=long` F-1 diagnostic). L-B: F-2's amendment boundary `(-1e-14, -1e-16)` is called "unchanged" although PPO would rebuild; effect <= 1e-14, immaterial. L-C: the S3 test dropped the old "1 - lambda_max" absence guard in favour of positive disclosure assertions. Confirmed: cleaning arithmetic byte-unchanged; F-1/F-2/F-3 logic sound (PPO input is exactly `train.cov()*252`); only xfail markers removed from the three controls; new wording tests fail on the old text; RED and final stamps match their claims; `mp-cleaning/5` required. | L-A: row added (08:08, `5be80e`). L-B: accepted and documented; the note is observability-true to the comparison tolerance, and no code changed after review. L-C: accepted as the disclosed replacement; the positive assertion `not implemented` carries the same guard. |

## Log (newest first)
- 2026-10-31 integration (owner-authorised, local only): `claude/egx-quant-lab-build-xrej1s` was clean at `c286a18`;
  `task/T-016` fast-forwarded to `3e00526` (reviewed code `3803944` + the two bookkeeping commits), touching only the
  task file, `covariance.py`, `test_quant_covariance.py` and the imported independent test file. Acceptance selection
  re-run on the integrated commit in the detached check worktree
  `C:\Users\mofah\Desktop\AQR-EGX-wt\T-016-check`: 137 passed, 1 warning, 0 changed paths, stamp
  `20261031T083423459Z_5f0cb2_3e00526e`. No push, no full suite. The `T-016` worktree is retained pending the owner's
  agreement to remove it. The integration tip after the bookkeeping record is `1f36a75`; only this task file differs
  from the tested code identity `3e00526`.
- 2026-10-31 reviewer (separate AQR Auditor subagent, read only): ACCEPT at `3803944`. Three Low findings: L-A one
  unrecorded diagnostic stamp (recorded here); L-B the F-2 amendment-detection boundary `(-1e-14, -1e-16)` is
  labelled unchanged (effect <= 1e-14, accepted, no code change after review); L-C the S3 test's old
  "1 - lambda_max" absence guard was replaced by positive disclosure assertions (accepted, disclosed). It ran one
  focused check: 69 passed at `0be0e79` (`20261031T082347114Z_d62f15_0be0e79e`).
- 2026-10-31 writer: repair and verification done at `3803944`. F-1 computes the rank on the CENTRED training matrix
  (`matrix_rank(train - train.mean(axis=0)) < min(train.shape)`). F-2 compares PPO's `sample_cov` with
  `train.cov() * 252` (`rtol=1e-12, atol=1e-15`) and claims an amendment only when the matrix changed; a
  rank-deficient but unchanged matrix now says so. F-3 uses `allclose(rtol=0, atol=1e-12)`. F-4/S3/S4/G8 reword the
  module and function docstrings (P012 wording, nominal `sigma^2 = 1` vs the unimplemented fitted refinement,
  one-sided band, historical figures). Version `mp-cleaning/5` because T-011 already owns `mp-cleaning/4`; the
  version pin in `test_quant_covariance.py` moved with it. The old defect pins were replaced by pins of the repaired
  behaviour; the three control assertions were untouched (markers only). Two interim FAIL runs (08:08) are the OLD
  pins failing on the repaired engine, as designed, not regressions.
- 2026-10-31 writer: RED stamp `20261031T080613989Z_360fe6_6770acf3`: the three controls failed on the unrepaired
  engine after removing only their xfail markers.
- 2026-10-31 writer: recovered the queue from task files; found T-011 already owns `mp-cleaning/4` and T-009's
  independent tests are only on `task/T-009`; opened this worktree from `c286a18` and imported the test file
  (blob `b174a48` = `task/T-009:tests/unit/test_quant_covariance_independent.py`).

## Next action
T-016 is integrated at `3e00526`; nothing further is pending on it. Owner: approve T-017 (prepared as a task file only
in `C:\Users\mofah\Desktop\AQR-EGX-wt\T-017`, branch `task/T-017`) under D-d option (a), then implementation may start.
Removal of the `T-016` and `T-016-check` worktrees waits for the owner's agreement. Remaining queue: T-015 (pairs, needs
D-c), T-019 (regression, needs D-e); T-018 (Kalman) needs approval only. No push.
