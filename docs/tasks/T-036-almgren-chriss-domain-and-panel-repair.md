# T-036 — Almgren-Chriss repair: domain refusal, panel label, tau != 1 test (`almgren-chriss/1` → `/2`)

Status: DONE (reviewed: Opus `egx-reviewer` ACCEPT_WITH_CHANGES at `af8664d`, fixes `9d5bfc4` accepted by the Opus director)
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

- [x] strict xfail reproduced first (XFAIL), then replaced by a passing refusal test plus boundary tests (equality; just inside) — proved by: verify.ps1 `python -m pytest tests/unit/test_quant_execution_independent.py -p no:randomly -rfEsxX`
- [x] tau = 0.5 and 2 hand cases; the eta*tau-for-eta/tau mutant fails there — proved by: `tests/unit/test_quant_execution.py` stamp and a monkeypatch mutation test
- [x] `panel_kinds == ("none",)`; every caller/test updated — proved by: the stamps below
- [x] `almgren-chriss/2` pins — proved by the same stamps
- [x] Stamps on a committed clean tree: test_quant_execution_independent.py, test_quant_execution.py, test_api_quant.py, test_quant_study.py, test_default_suite_isolation.py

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
| 2026-11-03 | PASS (19 passed) | clean tree, code commit 9d5bfc4 | `python -m pytest tests/unit/test_quant_study.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T041755821Z_5041b5_9d5bfc46\stamp.json` |
| 2026-11-03 | PASS (6 passed) | clean tree, code commit 9d5bfc4 | `python -m pytest tests/unit/test_api_quant.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T041742056Z_c2cd38_9d5bfc46\stamp.json` |
| 2026-11-03 | PASS (37 passed) | clean tree, code commit 9d5bfc4 | `python -m pytest tests/unit/test_quant_execution.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T041730814Z_d55f16_9d5bfc46\stamp.json` |
| 2026-11-03 | PASS (21 passed) | clean tree, code commit 9d5bfc4 | `python -m pytest tests/unit/test_quant_execution_independent.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T041720079Z_80a556_9d5bfc46\stamp.json` |
| 2026-11-03 | PASS (22 passed) | clean tree, code commit af8664d | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T000917205Z_980e08_af8664d6\stamp.json` |
| 2026-11-03 | PASS (19 passed) | clean tree, code commit af8664d | `python -m pytest tests/unit/test_quant_study.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T000825942Z_50e4dd_af8664d6\stamp.json` |
| 2026-11-03 | PASS (6 passed) | clean tree, code commit af8664d | `python -m pytest tests/unit/test_api_quant.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T000808482Z_8afcc8_af8664d6\stamp.json` |
| 2026-11-03 | PASS (37 passed) | clean tree, code commit af8664d | `python -m pytest tests/unit/test_quant_execution.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T000757694Z_f50d54_af8664d6\stamp.json` |
| 2026-11-03 | PASS (21 passed, 0 xfailed) | clean tree, code commit af8664d | `python -m pytest tests/unit/test_quant_execution_independent.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T000746768Z_67a401_af8664d6\stamp.json` |
| 2026-11-03 | FAIL-FIRST: PASS (19 passed, 1 xfailed = DEFECT-1 strict, i.e. defect reproduced before the repair) | clean tree, 11e6fa0 (pre-repair) | `python -m pytest tests/unit/test_quant_execution_independent.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-036\runs\20261103T000614145Z_43189c_11e6fa0f\stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `af8664d` (head `5eb0fb7`) | Claude Code / Opus 5.5 (`egx-reviewer`) - `outputs\tasks\T-036\review\REVIEW_1.md` | ACCEPT_WITH_CHANGES. (1) LOW mutant computed eta*tau^2. (2) LOW refusal wording at equality. (3) INFO unreachable try/except. (4) INFO docstring/limitations lack the run() refusal. (5) INFO weak hint check. | (1) fixed: `temp * tau`, mutant values asserted (0.26/1.04). (2) fixed: "does not rise ... flat at eta_tilde = 0, falls for < 0; selling everything in slice 1 is a minimum, not unique at lam = 0". (4) fixed: sentence in SPEC.limitations and module docstring. (3), (5) left as is (optional). Fixes in `9d5bfc4`. |
| `9d5bfc4` (changed lines `af8664d..9d5bfc4` only) | Claude Code / Opus 5.5 (T-028 director; implementer was Sonnet 5.5) | **ACCEPT.** Mutant now η·τ·Σn²: with x = (10, 6, 0), Σn² = 52, η = 0.01 → 0.26 at τ = 0.5 and 1.04 at τ = 2 (the true η/τ values swapped), 0.52 at τ = 1, as asserted. Refusal text accurate at η̃ = 0 (flat) and η̃ < 0 (falling). Domain sentence present in `SPEC.limitations` and the module docstring. No computational line changed in the fix commit. | DONE; integrated by the director. |

## Log (newest first)
- 2026-11-03 Sonnet 5.5: review fixes committed (9d5bfc4); four clean-tree stamps PASS; status REVIEW.
- 2026-11-03 Sonnet 5.5: repairs committed (af8664d); five clean-tree stamps PASS; status REVIEW. Two existing tests that ran the engine inside the refused domain were rewritten to assert the refusal; the workbench test now passes panel `none`; tau != 1 cases and the eta*tau mutant test added (mutant fails them, passes at tau = 1). No web/ file references the engine.
- 2026-11-03 Sonnet 5.5: task file written (pre-registration) before any change.

## Next action
None in this task (integrated by the T-028 director; post-integration check recorded in T-028).
