# T-113 — EGX missed-day recovery on retained evidence

Status: INTEGRATED; LIVE RECOVERY PENDING
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-113
Branch: task/T-113
Base: fbe47add50be4067f0930f1e81b9df4272f1df22
Resources: test-home for tests. Retained T-095 disclosure request/response copies for offline replay. Saved collector manifest accessed via collector_bridge.snapshot; run and market artifacts inspected read-only and copied for state checks.

## Goal and scope

Owner asked to do workstream 1: daily market collection and missed-day news/disclosure recovery. Trace saved market runs and implement a bounded, offline EGX disclosure recovery candidate using the existing feed parser. Track complete windows and retry gaps, preserve revisions and distinguish source date labels from actual capture times. Keep scope separate from Claude's T-112 Windows shell and Home/API status work.

Owned paths: this task record, src/egxlab/staging/disclosure_recovery.py, tests/unit/test_disclosure_recovery_t113.py. External evidence goes under outputs/tasks/T-113. No production schedule, protected collector, live requests, admissions, hosted jobs, UI edits or push are in scope. The production runner is a separate activation step after a permitted source pilot and review.

## Acceptance

- FAIL-first tests cover a missed day and weekend-spanning outage, pagination/refusal, replay, late updates and correction/reversion clocks.
- Complete windows preserve first capture evidence and advance only when all pages agree and contain the advertised number of unique dated items.
- A later failed recheck leaves the affected date eligible for retry while retaining previously accepted evidence.
- Report real saved run/published/display states separately from synthetic replay, and preserve unknowns.

## Checks

- Baseline FAIL `20261127T090634046Z_073974_fbe47add`: the new recovery entry point did not exist.
- Final clean-SHA PASS `20261127T091232860Z_db22ff_96d59535`: 101 passed, 14 deselected across recovery, disclosure, daily reliability, market build and collector bridge tests.
- Final clean-SHA PASS `20261127T091325682Z_03fbb6_96d59535`: replayed four saved run-to-market traces and an empty market home. Held the retained broad disclosure request open as INCOMPLETE for a single-day replay.
- Evidence: [RECOVERY_EVIDENCE.md](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-113/RECOVERY_EVIDENCE.md>).

## Review

A separate gpt-6.2-sol reviewer returned CHANGES_REQUIRED on `7357778`. Changes in `96d59535bc8a1a129a46e744429a68a6d30cf540` require post-day capture and ordered pages from one bounded batch, reject boolean metadata and oversized IDs, and record missing page files as incomplete attempts. The reviewer returned APPROVE on that commit for offline scope. There is no upstream snapshot token to establish atomic pagination. Capture batches are bounded to 15 minutes. Read-only review used no live requests.

## Next action

Name a local integrator for the reviewed offline candidate. Separately, obtain permission for a bounded single-day pilot to verify pagination and date filters, then connect recovery to the scheduled job under the shared source budget. The 26 November missing observation remains a gap.

## Integration status (2026-12-02)

Bookkeeping only (Claude Code / Opus 5.5). `task/T-113` tip `70f00ae` is an ancestor of `claude/egx-quant-lab-build-xrej1s` HEAD `5b20fcc` (commit e6bd1e1 (T-118 integration)); `git rev-list --count HEAD..task/T-113` = 0. Verified by git ancestry only: no detached post-integration check was run for this note.

This supersedes the integration step in Next action. Remaining: owner permission for a bounded single-day live pilot (pagination and date filters), then connecting recovery to the scheduled job under the shared source budget.
