# T-012 — Independent verification of the pairs engine (with paper conformance)

Status: ACTIVE (verification; queue item 4 of the owner-confirmed engine queue, 2026-10-28).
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
- [ ] Independent tests through verify.ps1; confirmed defects pinned by strict xfails plus pins of current output.
- [ ] Selection passes on the unchanged engine:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-012 -CommandLine "python -m pytest tests/unit/test_quant_pairs_independent.py tests/unit/test_quant_pairs.py tests/unit/test_api_quant.py -rxX"`
- [ ] A separate read-only review of the specification → test → result chain; blocking/high findings resolved.
- [ ] Conformance records with bounded verdicts under `outputs\tasks\T-012\`.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-012\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-10-28 lead: worktree created from `758c878`; pre-registration and frozen spec written; P003/P043/P044 re-hashed.

## Next action
Launch the Sonnet verifier with `outputs\tasks\T-012\PREREGISTRATION_AND_SPEC.md`.
