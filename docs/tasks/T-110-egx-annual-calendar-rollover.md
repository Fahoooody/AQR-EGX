# T-110 — Annual EGX calendar rollover and coverage visibility

Status: INTEGRATED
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
- [x] Year-end logic preserves existing 2026 exceptions and date semantics, and contiguous yearly coverage loads across 31 December.
- [x] The annual planning row contains no invented exchange closures or verified source. Gaps, overlap and malformed coverage cannot yield a verified calendar.
- [x] Data & system displays the loaded span, coverage renewal status and the verification qualifier without silently treating planning days as confirmed.
- [x] Fail-first regression, clean verified candidate and independent review.
- [x] Save a current audit with each outstanding source/operational/release check and an actionable path.

## Owner decision
- 2026-11-25 Cairo. Owner requested a project-wide audit and small fixes, a renewable annual EGX calendar, ongoing data collection, and coverage of material exchange notices.

## Verification and review

- Initial rollover reproductions: FAIL `20261125T184120509Z_fcd507_737f24d4`. Independent review of `ecee46fb` required changes to admission, corporate-action provenance, cross-year evidence, invalid-row handling, and the System UI. The additional five backend regression cases reproduced in FAIL `20261125T185450946Z_574899_ecee46fb`.
- Clean `7c48cc18`: 307 Python tests passed, one deselected, stamp `20261125T185528950Z_45d858_7c48cc18`. All 717 frontend unit tests passed, stamp `20261125T185618474Z_95ccc9_7c48cc18`. The browser command built the frontend and passed eight focused checks, stamp `20261125T185709702Z_85ff9e_7c48cc18`. The prior candidate passed the full 50-test browser suite in `20261125T184750856Z_4a82bb_ecee46fb`. Final stamps have zero changed paths, state differences, and external warnings.
- Independent read-only re-review on 27 November 2026 approved `7c48cc18`. All five prior findings closed. It confirmed that outside-coverage status takes precedence even for a verified earlier span. The new browser case exercises the shipped view. The re-review did not itself run commands. Reviewer model selected as GPT-6.2 Astra. Actual runtime identity was unobservable.
- Audit and remaining checks are retained in [EGX operating and release audit](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/aqr_response_archive/2026-11-25/egx-operating-and-release-audit.md>). The 2027 interval is planning coverage. An authorized primary notice is required before treating a specific exception as verified. Future annual rows still need renewal.

## Next action
Queue `task/T-110` for authorized local integration and detached verification. Keep official calendar notice capture and the daily recovery pilot on the checklist.

## Integration status (2026-12-02)

Bookkeeping only (Claude Code / Opus 5.5). `task/T-110` tip `c4a4cd5` is an ancestor of `claude/egx-quant-lab-build-xrej1s` HEAD `5b20fcc` (merge 3d26745 (via T-118)); `git rev-list --count HEAD..task/T-110` = 0. Verified by git ancestry only: no detached post-integration check was run for this note.

This supersedes the integration step in Next action. Remaining: official calendar notice capture and the daily recovery pilot (both need owner-approved live requests).
