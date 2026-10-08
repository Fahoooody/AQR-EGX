# Validation controls (2026-10-08): evidence

Three controls, one specification and the evidence that each guard is needed and works. Synthetic FIXTURE/DEMO inputs
only; no real record, approval, portfolio, collector or scheduler was touched. This is software evidence, not investment
validation.

| Control | Version | Code | Tests |
|---|---|---|---|
| Prospective (forward) evidence eligibility | `forward-evidence/1` | `src/egxlab/research/prospective.py` | `tests/invariants/test_forward_evidence_contract.py` (22) |
| Strategy-selection provenance | `selection-provenance/1` | `src/egxlab/research/provenance.py` | `tests/invariants/test_selection_provenance.py` (17) |
| Approval evidence bound to the proposed strategy | `evidence-binding/1`, `strategy-spec/2`, `daily-lane/1` | `src/egxlab/research/strategy_binding.py` | `tests/invariants/test_strategy_evidence_binding.py` (19) |
| Continuous portfolio replay | specification only | `docs/decisions/DR-009-continuous-portfolio-replay.md` | NOT IMPLEMENTED |

## Before and after (`repro_before_after.py`)

The same script, which uses only APIs present at `9fc87f3`, was run on a `git archive` of `9fc87f3` in an isolated
scratch folder (`repro_before_9fc87f3.json`) and on the final working tree (`repro_after_working_tree.json`).

| Scenario | 9fc87f3 | Final tree |
|---|---|---|
| S1 stitched selection (per-fold picks 0,1,1) packaged as the last static variant (top_k 5) | APPROVED | refused |
| S2 stored trial FAILED (DSR 0.5); packet built with caller-supplied passing metrics | APPROVED | refused |
| S3 daily conversion (`strategy_spec_from`, kept as the legacy reference) | drops `liq_window`, `cash_buffer`, `min_trade_frac`, `price_basis` | unchanged legacy function; new packets use the lossless `strategy-spec/2` |
| S4 REAL campaign, no record of how the idea was chosen | UNTOUCHED | CANNOT_ESTABLISH (`SELECTION_PROVENANCE_MISSING`) |
| S5 confirmation text | "use sessions first recorded after … (genuinely fresh forward observations)" | `forward-evidence/1` prospective text |
| S6 close-basis strategy approved and run by the daily lane | approved; proposal made; paper lane ran at the open | refused |

## Reversal checks (`reversal_checks.py`, `reversal_results.json`)

Each new guard was undone, one at a time, in an isolated copy of the tree, and its named regression was run (it must
fail), then the guard was restored (the test must pass): 24 of 24 caught. 11 cover the original controls; 13 cover the repairs
made after the independent review.

## Independent review

A read-only reviewer was given the claims, not the implementer's reasoning, and tried to falsify them with deterministic
reproducers (requested model: Opus; harness-reported usage about 316k tokens, 81 tool uses, 24 minutes).
- **Found:** 3 HIGH, 12 MEDIUM, 6 LOW.
- **HIGH:**
  - a caller-chosen relaxed GateSpec approved failing stored metrics;
  - an AI-sourced idea with no recorded involvement was called independent;
  - wall-clock comparison of same-zone times mis-ordered the 2026-10-29 Cairo DST fold.
- **Repairs:** all HIGH and the material MEDIUM findings were repaired with failing-before regressions (listed in
  `docs/IMPLEMENTATION_LOG.md`). DR-009 was corrected (Example B, comparable basis, book ownership, replay reasons).
- **Remaining limits:**
  - no record links a forecast to a frozen process;
  - the daily lane does not set `target_session`;
  - no sourced per-session open/close times (the outcome is taken to begin with the target date);
  - the binding re-derives from stored records but is not a signature;
  - `search_accounting.trial_sharpes` can still satisfy D1 with caller-supplied Sharpes.

## Full suite on the final tree

CPython 3.12.14, JUnit-recounted: 1028 collected, 1025 passed, 1 failed, 2 skipped.
- **Skips:** the optional `arch` package (SPA wrapper) and the Windows symlink privilege.
- **Failure:** `test_real_collector_state_imports_idempotently_and_reconciles`, the pre-existing real-collector import
  conflict documented in the implementation log. It reproduces on the `9fc87f3` source and is caused by today's
  collector data (a market-watch page byte-identical across two snapshots), not by these controls.
