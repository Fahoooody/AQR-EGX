# T-036 — Almgren-Chriss repair: domain refusal, panel label, tau != 1 test (`almgren-chriss/1` → `/2`)

Status: IN_PROGRESS
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-036   Branch: task/T-036   Base: d2d3bcc862ce12c6580b8316dff0c1e96983c5ac
Resources: test-home
Frontend checks: not needed (no file under web/ references this engine or its panel kinds; grep of web/src found none)

## Goal

Repair the findings of the T-033 review (`outputs\tasks\T-033\review\REVIEW_1.md`) in `src/egxlab/quant/execution.py`
without changing any formula, the reported continuous-sinh schedule or any tolerance: (1) DEFECT-1, refuse when
eta~ = eta (1 - gamma tau / (2 eta)) <= 0, i.e. eta/tau <= gamma/2 (equality included); (2) `panel_kinds=("none",)`
because the engine reads no panel; (3) a tau != 1 temporary-cost hand case in the existing tests; (4) docstring check
count 12 → 18; (5) VERSION `almgren-chriss/1` → `almgren-chriss/2`.

## Scope

Editable: `src/egxlab/quant/execution.py`; `tests/unit/test_quant_execution.py`; `tests/unit/test_quant_execution_independent.py`
(only: DEFECT-1 strict xfail → refusal test, the two tests that ran the engine inside the refused domain, the docstring
check count, the "no minimum" wording, the version pin); this file.
Read only: everything else (`workbench.py`, `web/`).
Out of scope: formulas, the reported schedule, tolerances, other engines.

## Specification of the repair

Outside eta~ > 0 the discrete objective J is not convex in the interior. Correction recorded by the T-033 review: over
sell-only schedules (what `_enforce` imposes) a minimum still exists (sell everything in slice 1), so the defect is not
"no minimum" but that the REPORTED interior sinh schedule and its frontier are not a valid cost/risk trade-off (expected
cost falls as risk aversion rises, "improvement vs TWAP" is meaningless). `run()` therefore raises `MethodRefused` naming
eta/tau, gamma/2, the bound eta/tau > gamma/2, and the parameters to change (more slices, shorter horizon_days, lower gamma
or higher eta). The saved artifact and behaviour change, so the version is bumped (T-027/T-015 precedent).

## Acceptance

- [ ] strict xfail reproduced first (XFAIL), then replaced by a passing refusal test plus boundary tests (equality; just inside) — proved by: verify.ps1 `python -m pytest tests/unit/test_quant_execution_independent.py -p no:randomly -rfEsxX`
- [ ] tau = 0.5 and 2 hand cases; the eta*tau-for-eta/tau mutant fails there — proved by: `tests/unit/test_quant_execution.py` stamp and a monkeypatch mutation test
- [ ] `panel_kinds == ("none",)`; every caller/test updated — proved by: the stamps below
- [ ] `almgren-chriss/2` pins — proved by the same stamps
- [ ] Stamps on a committed clean tree: test_quant_execution_independent.py, test_quant_execution.py, test_api_quant.py, test_quant_study.py, test_default_suite_isolation.py

## Owner decisions

Quoted verbatim from `docs/tasks/T-028-engine-completion-scope.md` (branch `task/T-028`), "Owner decisions":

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
- 2026-11-03 Sonnet 5.5: task file written (pre-registration) before any change.

## Next action
Reproduce DEFECT-1 (run the strict xfail), then implement the repairs.
