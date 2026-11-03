# T-038 — Repair of the Monte Carlo defects found in T-031 (`montecarlo-risk/1` → `/2`)

Status: IN_PROGRESS
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-038   Branch: task/T-038   Base: 0d2ee1a4645c1c9d7fc89e0d2f28cff447f4b7d8
Resources: test-home
Frontend checks: not needed (no frontend change; the summary already carries nulls and the panels render null as n/a)

## Goal
Repair DEFECT-1 (VaR/ES float boundary) and disclose DEFECT-2 (non-uniform row inclusion near gaps) and DEFECT-3
(`parametric_t` mean of exp(t) not an expectation) of T-031, plus disclose the stress conventions, so the four strict
xfails of `tests/unit/test_quant_montecarlo_independent.py` pass without editing any assertion.

## Director's repair decisions (T-038 brief)
1. DEFECT-1: make VaR/ES robust to the floating-point boundary; ties at the quantile belong to the tail; state the convention.
2. DEFECT-2: DISCLOSE in `SPEC.limitations` (no change of sampling scheme: a scheme change is a method change needing its own
   decision), using wording the xfail accepts, stating the consequence.
3. DEFECT-3: preferred report `None` for the mean under `parametric_t` with a note, keeping median and quantiles, after
   checking every caller; otherwise disclose via `SPEC.limitations`.
4. One `SPEC.limitations` sentence for the stress conventions.
5. `VERSION` `montecarlo-risk/1` → `montecarlo-risk/2`; update pins.

## Scope
Editable: `src/egxlab/quant/montecarlo.py`; in `tests/unit/test_quant_montecarlo_independent.py` ONLY the four strict-xfail
decorators (and the `montecarlo-risk/1` literal of the version pin at the registry test, director-ordered by decision 5; no
other assertion); `tests/unit/test_quant_montecarlo.py` (new regression tests, version pin); this file.
Read only: everything else.
Out of scope: any other src file, sampling-scheme change, other engines, push, real data, dependencies.

## Acceptance
All checks from this worktree root, form
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-038 -CommandLine "python -m pytest tests/unit/<file>.py -p no:randomly -rfEsxX"`
- [ ] Before any src change the independent file shows 4 xfailed (reproduction stamp).
- [ ] After the repair, with the four markers removed, `test_quant_montecarlo_independent.py` passes entirely.
- [ ] `test_quant_montecarlo.py` (with new regression tests), `test_api_quant.py`, `test_quant_study.py`,
      `test_quant_study_t006.py`, `test_default_suite_isolation.py` pass on a committed clean tree.

## Owner decisions
Verbatim from `git show task/T-028:docs/tasks/T-028-engine-completion-scope.md`, section Owner decisions:
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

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
- 2026-11-03 Claude Code / Sonnet 5.5: task file written (pre-registration of the repair decisions).

## Next action
Reproduce the 4 xfails by stamp, then repair `src/egxlab/quant/montecarlo.py`.
