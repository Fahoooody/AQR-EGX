# T-114 — Annual calendar and official market notices

Status: INTEGRATED. Primary calendar exceptions and automatic capture remain pending.
Writer: Codex Desktop / GPT-6
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-114
Branch: task/T-114
Base: fbe47ad plus approved T-110 and T-111 merges
Resources: test-home, authorized public primary-source lookup, and copied or synthetic data in an isolated market home.

## Goal and scope

On 27 November 2026 Cairo, the owner asked to finish the yearly calendar and official notice feed. Combine the reviewed T-110 and T-111 changes, finish the market-notice intake and read paths, and verify the rollover. Support source-linked closure, reopening, halt, suspension, resumption, hours and rule-change metadata with scope, clocks, corrections and source status. Reuse the owner-capture calendar-confirm path for operational calendar decisions.

Owned paths: this record, src/egxlab/market/official_notices.py, src/egxlab/api/contracts.py, src/egxlab/api/market_view.py, tests/unit/test_official_notices_t114.py, web/src/pages/MarketData.tsx, web/src/pages/OfficialNotices.tsx, web/src/schemas.ts, docs/API.md and applicable focused tests. Read-only source lookup and externally saved task evidence are in scope. Production calendar confirmation, licensed document retention, scheduler and cloud edits, and unrelated branches remain outside the write scope.

## Acceptance

- New-year availability and provisional status remain explicit.
- Retained official metadata can be published through a safe local entry point; closure and reopening, an individual suspension and resumption, an exceptional-hours/rule change and a correction are demonstrated.
- Invalid, blocked, stale, missing and corrected inputs preserve evidence and do not certify a session.
- Market and stock views render applicable notices and source status, including when prices are missing.
- Run focused checks and independent read-only review of the final code.

## Checks

- Baseline FAIL at `20261127T094311659Z_e4273a_e41b312d` because the official notice module was absent.
- Combined detached code at `4cf1671`: `20261127T095907300Z_c80e7f_4cf16719` PASS (122 backend tests, 14 deselected), `20261127T095907278Z_03fd17_4cf16719` PASS (47 frontend files, 720 tests), and `20261127T095930678Z_6e4e15_4cf16719` PASS (production build and one Edge calendar browser test).
- Real FRA metadata and EGX source check replay: clean detached PASS `20261127T095932962Z_7184d4_4cf16719`. Both publishers remain PARTIAL. AQR displayed the official FRA notice in a scratch market home with an unavailable price snapshot. The active calendar remained unverified.
- Source lookup, operations and checks are recorded in [Calendar and notice evidence](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-114/CALENDAR_AND_NOTICE_EVIDENCE.md>).

## Review

Independent read-only review by GPT-6.2 Sol found retention, conflicts, timestamp overflow, replacement and unavailable-stock issues. Fixes received PASS on `fed6063`. The final frontend-only changes `c6b4ef6` and `a7fddaf` separately received PASS. Related test-only assertions were checked. Reviewer did not execute tests. Existing T-110/T-111 reviews remain attached to their source task records.

## Next action

Promote the prepared detached merge after the main checkout is clean. Continue the official 2027 notice lookup and conduct a permitted recurring source capture pilot on the existing request budget. An EGX notice must pass the existing confirmation workflow before applying it to verified calendar dates.

## Integration status (2026-12-02)

Bookkeeping only (Claude Code / Opus 5.5). `task/T-114` tip `1394a6c` is an ancestor of `claude/egx-quant-lab-build-xrej1s` HEAD `5b20fcc` (commit ac4336a (T-118 integration)); `git rev-list --count HEAD..task/T-114` = 0. Verified by git ancestry only: no detached post-integration check was run for this note.

This supersedes the integration step in Next action. Remaining: the official 2027 notice lookup and a permitted recurring source capture pilot (owner-approved live requests).
