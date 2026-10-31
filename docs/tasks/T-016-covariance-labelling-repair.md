# T-016 — Covariance engine labelling and small-fix repair (from T-009)

Status: IN_PROGRESS (opened 2026-10-31 from the recovered verification queue). The repair changes wording, one flag's
basis, one note condition, one test tolerance and the version string; it does not change the cleaning arithmetic.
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

## Recovered queue (2026-10-31, from task files, not from main's lagging copies)
- Frontier: T-008 DONE/reviewed (`0d1544d` ACCEPT); repair T-011 DONE and locally integrated (`c8e907f` ACCEPT).
- Covariance: T-009 DONE/reviewed (`eab9479` ACCEPT). **This repair, T-016, is the first unfinished, unowned item.**
- Factors: T-010 DONE/reviewed; T-017 PROPOSED, needs owner approval and decision D-d.
- Pairs: T-012 DONE/reviewed; T-015 PROPOSED, needs owner approval and D-c.
- Kalman: T-013 DONE/reviewed; T-018 PROPOSED, needs owner approval.
- Regression: T-014 DONE/reviewed; T-019 PROPOSED, needs owner approval and D-e.
- T-020/T-021/T-022 DONE; T-021/T-022 integrated. Follow-on families in the source register remain
  FOLLOW_ON_NOT_DISPATCHED and are not part of this queue.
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
- [ ] RED stamp first for F-1/F-2/F-3 (markers removed, failing on the base); repairs pass without editing the
      assertions; all T-009 tests and its Acceptance selection pass; a separate reviewer.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-016\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-10-31 writer: recovered the queue from task files; found T-011 already owns `mp-cleaning/4` and T-009's
  independent tests are only on `task/T-009`; opened this worktree from `c286a18` and imported the test file
  (blob `b174a48` = `task/T-009:tests/unit/test_quant_covariance_independent.py`).

## Next action
Import the test file (done), remove the three repair xfail markers and record the RED stamp on the unrepaired engine.
