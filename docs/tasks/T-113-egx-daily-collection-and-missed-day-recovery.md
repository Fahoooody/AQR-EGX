# T-113 — EGX missed-day recovery on retained evidence

Status: IN PROGRESS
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

Pending.

## Review

Independent read-only review of the committed candidate required before integration.

## Next action

Run the offline recovery regression at the baseline, then implement the recovery candidate.
