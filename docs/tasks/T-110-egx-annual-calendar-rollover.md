# T-110 — Annual EGX calendar rollover and coverage visibility

Status: IN_PROGRESS
Writer: Codex / GPT-6, assigned by owner 25 November 2026 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-110
Branch: task/T-110
Base: fbe47add50be4067f0930f1e81b9df4272f1df22
Resources: test-home, saved evidence and public primary-source lookup only

## Goal
Support adding the next EGX calendar year without discarding the previous year's evidence. Keep an explicitly unverified planning horizon when official coverage is missing. Show the coverage and renewal status on Data & system. Catalogue the remaining project-wide day-to-day data and notice gaps.

## Scope
- src/egxlab/staging/admission_evidence.py, src/egxlab/staging/core.py, src/egxlab/staging/notice_events.py, config/egx_calendar.csv
- src/egxlab/api/contracts.py, src/egxlab/api/status.py, web/src/schemas.ts, web/src/pages/System.tsx, web/e2e/t110-calendar.e2e.ts, docs/API.md
- tests/unit/test_calendar_rollover_t110.py, tests/unit/test_calendar_evidence_2026_t062.py
- This task record and the new release audit in the AQR response archive. Update the coordination records at the milestone.
- Use the existing calendar confirmation and capture rules. Real data, source permissions, T-037, live Windows task, collector, and cloud remain outside this checkout's write scope.

## Acceptance
- [ ] Year-end logic preserves existing 2026 exceptions and date semantics, and contiguous yearly coverage loads across 31 December.
- [ ] The annual planning row contains no invented exchange closures or verified source. Gaps, overlap and malformed coverage cannot yield a verified calendar.
- [ ] Data & system displays the loaded span, coverage renewal status and the verification qualifier without silently treating planning days as confirmed.
- [ ] Fail-first regression, clean verified candidate and independent review.
- [ ] Save a current audit with each outstanding source/operational/release check and an actionable path.

## Owner decision
- 2026-11-25 Cairo. Owner requested a project-wide audit and small fixes, a renewable annual EGX calendar, ongoing data collection, and coverage of material exchange notices.

## Next action
Reproduce the rollover and system status gaps with isolated tests, then implement and verify.
