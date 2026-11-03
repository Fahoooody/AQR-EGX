# T-041 — Repair of order-book defects DEFECT-1..4 (`lob-sim/1` → `lob-sim/2`)

Status: IN_PROGRESS
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-041   Branch: task/T-041   Base: 5025861 (full sha recorded below)
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

Base (full): 5025861e75bd61fc2e11e45421cb4bd9916e96bf

## Goal
Repair the four defects reproduced as strict xfails by T-034 in `src/egxlab/quant/orderbook.py`, leaving the matching-core
rules and the generator's declared distributions unchanged except as stated, and turn the four strict xfails into passes.

## Repairs (specification, frozen before coding)
1. DEFECT-1 (LOW): the driver picks a cancel target from the book AFTER expiries for that event time, so no intended
   cancel is refused as "EXPIRED, not resting".
2. DEFECT-2 (MEDIUM, causality): `_reference_path` decides using only data available by each session. Rule: the reference
   security is the one with the earliest first usable close (ties: panel column order); data after session t cannot change
   events at or before t. Stated in the docstring.
3. DEFECT-3 (LOW): a refused cancel of a non-resting order changes no book state (no clock advance, no expiries), like every
   other refusal.
4. DEFECT-4 (LOW, presentation): a `units` artifact states lots vs shares for every summary quantity; keys are NOT renamed
   (`test_quant_orderbook.py` pins them). Docstring wording "behind the touch / so the order crosses" corrected: offsets are
   measured from the last traded price.
5. Authorised test replacement (director, T-034 Review row 2, finding B): `test_the_run_refuses_and_records_the_events_it_cannot_honour`
   relied on DEFECT-1's spurious refusals; its refusal source is replaced by genuinely invalid events.
6. `VERSION` `lob-sim/1` → `lob-sim/2` (RNG use and artifacts change); pins updated.

## Scope
Editable: `src/egxlab/quant/orderbook.py`; the four `@pytest.mark.xfail(strict=True, ...)` decorator lines in
`tests/unit/test_quant_orderbook_independent.py` (removal only; no assertion edited); `tests/unit/test_quant_orderbook.py`
(new regressions, version pin, the one authorised replacement); this file.
Read only: everything else.
Out of scope: matching-core rules, generator distributions, other engines, push.

## Acceptance
- [ ] Reproduction at base: independent file shows 4 xfailed.
- [ ] After repair and decorator removal the four former xfails pass; independent file full PASS.
- [ ] `test_quant_orderbook.py`, `test_api_quant.py`, `test_quant_study.py`, `test_default_suite_isolation.py` PASS on the committed clean tree.
  Each via `scripts\verify.ps1 -Task T-041 -CommandLine "python -m pytest tests/unit/<file>.py -p no:randomly -rfEsxX"`.

## Owner decisions (verbatim from `task/T-028:docs/tasks/T-028-engine-completion-scope.md`)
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
- 2026-11-03 Claude Code / Sonnet 5.5: task file created (pre-registration).

## Next action
Reproduce the 4 xfails at base, then implement repairs 1-6.
