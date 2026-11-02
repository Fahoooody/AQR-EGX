# T-015 — Pairs engine disclosure repair (from T-012)

Status: DONE (disclosure-only; reviewed ACCEPT by Claude Code / Opus 5.5 at `f7677f5`; D-c still open with the owner)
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
- [x] Failing-first: `python -m pytest tests/unit/test_quant_pairs_disclosure.py -p no:randomly -rfEsxX` fails before the edit (stamp kept).
- [x] Same command passes after the edit, on a committed clean tree.
- [x] `python -m pytest tests/unit/test_quant_pairs_independent.py -p no:randomly -rfEsxX` passes unchanged.
- [x] `python -m pytest tests/unit/test_quant_pairs.py -p no:randomly -rfEsxX` passes unchanged.
- [x] `python -m pytest tests/unit/test_api_quant.py -p no:randomly -rfEsxX` passes.
- [x] `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` passes.
- [x] `git diff 44d3514 -- src` contains only docstring/string changes (diff stat recorded in the Log).
- [ ] A separate reviewer (Opus) reviews the tested commit.

## Owner decisions
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing repository gates. Pushing is not authorised." — the 2026-11-03 assignment.
- 2026-11-03 D-c remains open; this task implements disclosure only, compatible with either D-c option (director, T-028).

## Bookkeeping-only paths
This file. Every `src\` or `tests\` change needs its own stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-02 23:45 | PASS | `f7677f5`, clean tree; 22 passed | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-015\runs\20261102T234501777Z_f49df5_f7677f5c\stamp.json` |
| 2026-11-02 23:44 | PASS | `f7677f5`, clean tree; 6 passed, 1 warning | `python -m pytest tests/unit/test_api_quant.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-015\runs\20261102T234447123Z_d03bd9_f7677f5c\stamp.json` |
| 2026-11-02 23:44 | PASS | `f7677f5`, clean tree; 15 passed | `python -m pytest tests/unit/test_quant_pairs.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-015\runs\20261102T234427039Z_d13be4_f7677f5c\stamp.json` |
| 2026-11-02 23:43 | PASS | `f7677f5`, clean tree; 24 passed | `python -m pytest tests/unit/test_quant_pairs_independent.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-015\runs\20261102T234359007Z_46490a_f7677f5c\stamp.json` |
| 2026-11-02 23:43 | PASS | `f7677f5`, clean tree; 7 passed | `python -m pytest tests/unit/test_quant_pairs_disclosure.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-015\runs\20261102T234348888Z_8934ae_f7677f5c\stamp.json` |
| 2026-11-02 23:41 | FAIL (failing-first, expected) | `4c56db0` + untracked new test file; 7 failed | `python -m pytest tests/unit/test_quant_pairs_disclosure.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-015\runs\20261102T234110385Z_3361e2_4c56db05\stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `f7677f5` (bookkeeping head `a874f08`) | Claude Code / Opus 5.5 (T-028 director; different model from the Sonnet writer; read only) | **ACCEPT.** `git diff 44d3514 f7677f5 -- src` is `pairs.py` only: docstring and `SPEC.limitations` text plus the `VERSION` line. Each disclosed behaviour checked against the code: `beta <= 0` rejection at `pairs.py:261`; a pending order whose fill fails is retried at the next session close without re-checking z and expires after `max_wait` (`pairs.py:350-358`); the calendar half-life uses `gaps.mean()` (`pairs.py:176,195-196`); the screen calls `statsmodels` `coint(la, lb)` one way (`pairs.py:217`). Numbers match the T-012 evidence as the writer recorded (26/106, 20.79, 0.1028). `/2 → /3` is justified because `workbench.py` saves `list(spec.limitations)`; no live test or caller pins `/2`. No findings. | Ready to integrate. D-c stays open with the owner. |

## Log (newest first)
- 2026-11-03 01:50 Cairo, Claude Code / Sonnet 5.5: REVIEW. Tested `f7677f5`. `git diff 44d3514 --stat -- src`: pairs.py only, 25 insertions, 1 deletion; the deletion is the VERSION line, every other line is docstring or `SPEC.limitations` text.
- Version decision: `workbench.py` writes `list(spec.limitations)` into each saved experiment record (and the experiment id hashes engine version + source), so the saved artifact changes. Per the repository convention (T-027: avellaneda-stoikov/1 to /2) `VERSION` moved `pairs-backtester/2` to `/3`. No test pinned `/2` (only the T-012 test docstring names it; left unchanged as history). Old records are neither rewritten nor reinterpreted.
- Evidence check: 24.5 % = 26/106 (VERIFIER_LOG Q3, phi 0.95, n 250; the denominator is pairs passing in EITHER direction, stated that way); 20.8 = 20.79; +2.8 % = theta_per_day 0.1028 vs 0.1; 2.9x / 86.6 as recorded. Discrepancy: the T-015 table says P004 is "not in the library"; the conformance record shows it was acquired and read 2026-10-31 (critical values a DECLARED_VARIANT, direction rule UNRESOLVED, no verdict on the statistic). Disclosure therefore says conformance is "not established", with statsmodels coint and MacKinnon p-values, and that P004 gives no direction rule, without claiming the paper is unavailable.
- 2026-11-03 01:40 Cairo, Claude Code / Sonnet 5.5: started from 44d3514; task file filled.

## Next action
Owner: decide D-c (a: keep the disclosed one-direction screen; b: a symmetric screen as a new method version with its own review). The T-028 director integrates `task/T-015` and runs the post-integration check.
