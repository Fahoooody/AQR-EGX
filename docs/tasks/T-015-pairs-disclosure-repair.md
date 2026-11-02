# T-015 — Pairs engine disclosure repair (from T-012)

Status: IN_PROGRESS
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 01:40 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-015   Branch: task/T-015   Base: 44d35148065c666829a81ed11543dab99f90ef28
Resources: test-home
Frontend checks: not needed (no API payload field is added; the limitations strings are existing list items)

## Goal
Make `src/egxlab/quant/pairs.py`'s SPEC limitations and docstring state what T-012 measured, without changing any
computation (unless the owner chooses D-c (b)). Evidence: `outputs\tasks\T-012\conformance\CONFORMANCE_RECORDS.md`,
`verification\VERIFIER_LOG.md`, `REVIEW_1.md`; tests at T-012 `46c01ec`.

## Items
| Item | Change |
| --- | --- |
| Ticker order | State that the Engle-Granger test runs in one direction (A on B, A = the earlier ticker) and that the selection can change with column order (24.5 % of passing simulated pairs pass one way only). |
| β ≤ 0 | State the rule that a non-positive hedge ratio is rejected even for a cointegrated pair. |
| Stale pending entry | State that a failed fill retried later fills whatever z is by then. |
| Half-life band vs P044 | State that the band is in half-lives (ln2/θ), not P044's τ = 1/κ, and that P044's 30-session threshold corresponds to a half-life of 20.8. |
| Calendar conversion | State the mean-gap approximation (≈ +2.8 % on the measured case). |
| Paper claims | State that Engle-Granger (P004) conformance is not established (paper not in the library); statsmodels `coint` is used. |

## Scope
Editable: `src/egxlab/quant/pairs.py` (module docstring and `SPEC.limitations` text; plus the `VERSION` string if the
saved-artifact check requires it, and nothing else); new `tests/unit/test_quant_pairs_disclosure.py`; this task file.
Read only: everything else, notably `workbench.py`, `experiments.py`, and the T-012 evidence under `outputs\tasks\T-012\`.
Out of scope: any computation, number, threshold, default or code path; owner decision D-c (b); the T-012 tests.

## Acceptance
All commands from this worktree: `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-015 -CommandLine "<below>"`
- [ ] Failing-first: `python -m pytest tests/unit/test_quant_pairs_disclosure.py -p no:randomly -rfEsxX` fails before the edit (stamp kept).
- [ ] Same command passes after the edit, on a committed clean tree.
- [ ] `python -m pytest tests/unit/test_quant_pairs_independent.py -p no:randomly -rfEsxX` passes unchanged.
- [ ] `python -m pytest tests/unit/test_quant_pairs.py -p no:randomly -rfEsxX` passes unchanged.
- [ ] `python -m pytest tests/unit/test_api_quant.py -p no:randomly -rfEsxX` passes.
- [ ] `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` passes.
- [ ] `git diff 44d3514 -- src` contains only docstring/string changes (diff stat recorded in the Log).
- [ ] A separate reviewer (Opus) reviews the tested commit.

## Owner decisions
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing repository gates. Pushing is not authorised." — the 2026-11-03 assignment.
- 2026-11-03 D-c remains open; this task implements disclosure only, compatible with either D-c option (director, T-028).

## Bookkeeping-only paths
This file. Every `src\` or `tests\` change needs its own stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-03 01:40 Cairo, Claude Code / Sonnet 5.5: started from 44d3514; task file filled.

## Next action
Write the failing disclosure test, stamp it, then edit the pairs.py text.
