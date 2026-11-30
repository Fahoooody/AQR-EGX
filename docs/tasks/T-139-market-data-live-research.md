# T-139 — Put live quotes, dividends and news inside Market Data

Status: IN_PROGRESS
Writer: Codex Desktop / GPT-6, since 2026-11-30 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-139
Branch: task/T-139
Base: 1c7d702c174176ca30055ffb02960bdcd0d74fda
Resources: test-home
Frontend checks: needed, npm ci in this worktree followed by stamped typecheck, Vitest and build.

## Goal

Give the user one Market Data destination with access to the existing market snapshot and the new quotes, dividends and news feed.

## Scope

Editable: this task record, web/src/App.tsx, web/src/lib.ts, web/src/shell/Home.tsx, web/src/pages/MarketData.tsx, web/src/pages/Aer.tsx, web/src/pages/Aer.test.tsx, web/src/pages/reviewFixes.test.tsx, web/src/marketData.test.tsx, web/src/t137Hardening.test.tsx and src/egxlab/agents/hydrogen.py if needed for navigation. Collector, analytical and numerical behavior, installed build, live data, and deployment are outside this task.

## Acceptance

- [ ] The home and navigation menu expose a single Market Data destination without a separate AER entry.
- [ ] Market Data opens the current market snapshot, with its existing details and notices. Its second section opens the quotes, dividends and news feed with existing controls and demo behavior.
- [ ] Old AER links resolve to the live section inside Market Data and browser back/forward continue to work.

## Owner decisions

- 2026-11-30, chat: “Well, I need to fix. I believe AER was supposed to be implemented inside Of market data. Just called market data”

## Bookkeeping-only paths

This file.

## Checks

Pending.

## Review

Pending.

## Next action

Implement and verify unified Market Data navigation in this worktree.

