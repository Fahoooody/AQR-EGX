# T-114 — Annual calendar and official market notices

Status: IN PROGRESS
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-114
Branch: task/T-114
Base: fbe47ad plus approved T-110 and T-111 merges
Resources: test-home, authorized public primary-source lookup, and copied or synthetic data in an isolated market home.

## Goal and scope

On 27 November 2026 Cairo, the owner asked to finish the yearly calendar and official notice feed. Combine the reviewed T-110 and T-111 changes, finish the market-notice intake and read paths, and verify the rollover. Support source-linked closure, reopening, halt, suspension, resumption, hours and rule-change metadata with scope, clocks, corrections and source status. Reuse the owner-capture calendar-confirm path for operational calendar decisions.

Owned paths: this record, src/egxlab/market/official_notices.py, src/egxlab/api/contracts.py, src/egxlab/api/market_view.py, tests/unit/test_official_notices_t114.py, web/src/pages/MarketData.tsx, web/src/pages/Stock.tsx if required, web/src/pages/OfficialNotices.tsx, web/src/schemas.ts, docs/API.md and applicable focused tests. Read-only source lookup and externally saved task evidence are in scope. Production calendar confirmation, licensed document retention, scheduler and cloud edits, and unrelated branches remain outside the write scope.

## Acceptance

- New-year availability and provisional status remain explicit.
- Retained official metadata can be published through a safe local entry point; closure and reopening, an individual suspension and resumption, an exceptional-hours/rule change and a correction are demonstrated.
- Invalid, blocked, stale, missing and corrected inputs preserve evidence and do not certify a session.
- Market and stock views render applicable notices and source status, including when prices are missing.
- Run focused checks and independent read-only review of the final code.

## Checks

Pending.

## Next action

Implement and test the retained metadata and source status path.
