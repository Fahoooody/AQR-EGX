# T-012 — Independent verification of the pairs engine (with paper conformance)

Status: DONE (2026-10-28): verification complete and independently reviewed (final check of `46c01ec`: ACCEPT).
No engine defect found. Verdicts: `outputs\tasks\T-012\conformance\CONFORMANCE_RECORDS.md` (Engle-Granger paper
conformance UNRESOLVED: P004 not in the library). Low disclosures proposed as
`docs/tasks/T-015-pairs-disclosure-repair.md` (PROPOSED, file only). Not pushed, not integrated.
Writer: Claude Code / Opus 5.5 lead (this file and the evidence folder). Verification tests: a Sonnet verifier
subagent (sole writer of the test file while it works). Reviewer: a separate Sonnet subagent (`egx-code-reviewer`).
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-012   Branch: task/T-012   Base: `758c878`
Resources: test-home
Frontend checks: not needed (verification tests only)

## Goal
Verify `src/egxlab/quant/pairs.py` (`pairs-backtester/2`): hedge ratio, Engle-Granger screen (behaviour; P004 unread),
AR(1)/OU half-life (P044), selection, causal signal and next-close execution, and the hypothetical-short ledger —
with a frozen per-submethod specification and bounded conformance verdicts.

## Scope
Editable: `tests/unit/test_quant_pairs_independent.py` (new); this file.
Read only: `src/**`, existing tests, earlier task files and evidence.
Out of scope: repairs (a repair task as a file only); kalman/regression (T-013); EGX data; pushes; integration.

## Owner decisions
- 2026-10-28 (owner, chat): "Confirmed: run the proposed engine queue, starting T-008 frontier verification from
  758c878 under the same workflow." Queue: frontier, covariance, factors, pairs, kalman/regression.
- 2026-10-28 (owner, chat): the paper-conformance amendment (`…\paper_based_engine_verification_20261028\WORKER_HANDOFF.md`):
  "Do not change mathematics merely to pass tests; distinguish published methods from custom variants." No pause
  instruction is in force.

## Acceptance
- [x] Pre-registration and frozen specification before tests: `outputs\tasks\T-012\PREREGISTRATION_AND_SPEC.md`
      (B1–B8, Q1–Q9; P004 link-only → UNRESOLVED as a paper claim; the P043 distance method is not claimed).
- [x] Independent tests through verify.ps1; confirmed defects pinned by strict xfails plus pins of current output
      (none confirmed; disclosures pinned).
- [x] Selection passes on the unchanged engine:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-012 -CommandLine "python -m pytest tests/unit/test_quant_pairs_independent.py tests/unit/test_quant_pairs.py tests/unit/test_api_quant.py -rxX"`
- [x] A separate read-only review of the specification → test → result chain; blocking/high findings resolved.
- [x] Conformance records with bounded verdicts under `outputs\tasks\T-012\`.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-012\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-28 11:37 | **PASS, 45 passed; final, clean** | HEAD `46c01ec`, 0 changed paths | Acceptance selection | `runs\20261028T113730403Z_5110c5_46c01ec4` |
| 2026-10-28 11:33–11:34 | rev 1: PASS file 24 passed (`87382f`), Acceptance 45 (`1dd233`) | bd53d26 + dirty test file | file / Acceptance | VERIFIER_LOG.md |
| 2026-10-28 08:17 | **PASS, 44 passed, 1 warning; clean** | HEAD `6a9d156`, 0 changed paths | Acceptance selection, `-rxX` | `runs\20261028T081724043Z_684272_6a9d1561` |
| 2026-10-28 08:14–08:15 | PASS file 23 passed (`ae04b5`), Acceptance 44 (`db1acf`); earlier FAIL `0c28af`, `086a36` (verifier's own seed/shape/index errors) and PASS probe runs | f999db2 + untracked test file | file / Acceptance | VERIFIER_LOG.md |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 6a9d156 | Claude Code / separate Sonnet subagent (`egx-code-reviewer`), read only; `outputs\tasks\T-012\verification\REVIEW_1.md`, probes `review_probes\` (interrupted once by the usage limit, resumed) | **ACCEPT WITH CHANGES**, no engine defect. 16 mutants: 14 killed; survivors: borrow forced to 1 day (no weekend-spanning short in the ledger) and `coint(lb, la)` (direction not pinned) — both Medium test gaps; vacuous `or open_pairs > 0` (Low); Q3 ">10 %" and Q4 power thresholds post hoc (Low); escalation: ticker-order asymmetry undisclosed. P044 mapping, P004 UNRESOLVED, the Q7 hand ledger and the entry-cost base all held | Lead rulings: ticker-order asymmetry and β ≤ 0 rule → Low disclosure findings for a repair proposal; post-hoc criteria recorded as such; test gaps sent to the verifier (revision 1) |
| 46c01ec | same reviewer, final check | **ACCEPT.** Both surviving mutants (1-day borrow, `coint(lb, la)`) now killed; vacuous `or` gone; post-hoc criteria recorded honestly; nothing loosened | Closed |

## Log (newest first)
- 2026-10-28 11:45 UTC lead: final check ACCEPT; T-012 DONE; conformance records written; T-015 proposed (file only).
- 2026-10-28 08:18 UTC lead: verifier (general-purpose subagent, model sonnet) tests committed as `6a9d156`; clean
  PASS. Its conclusions (to be reviewed): no engine defect; Q1/Q2/Q5–Q9 confirmed (hand ledger to 1e-9; next-close
  fills; rolling z excludes the signal session; no leakage; return base = first test close, so entry/exit costs are
  inside the return — no analogue of T-008 F-H1). P044 rendered (hash = pin): θ = −ln φ per observation = κΔt; κ =
  θ·252 to 1e-9; conventions differ (half-life ln2/θ vs τ = 1/κ; X is a log-price residual, not the paper's cumulated
  return residual; sample mean/sd vs a/(1−b), σ_eq). Disclosures: Q3 Engle-Granger direction asymmetry (24.5 % of
  passing simulated pairs pass one way only; selection flips with column order); β ≤ 0 rejected by rule; a stale
  pending entry fills at retry; calendar conversion +2.8 %. Q4 calibration (separate claim): null rejection 0.0525
  (400 RW pairs); power 0.33 (φ 0.95), 0.825 (φ 0.9). P004 UNRESOLVED (unread). Review requested.
- 2026-10-28 lead: worktree created from `758c878`; pre-registration and frozen spec written; P003/P043/P044 re-hashed.

## Next action
Owner: approve or decline T-015 (disclosures) and decide D-c (ticker-order symmetry).
