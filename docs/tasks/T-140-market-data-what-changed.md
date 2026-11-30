# T-140 — Market Data session breadth and unusual volume

Status: IN_PROGRESS
Writer: Codex Desktop / GPT-6, since 2026-11-30 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-140
Branch: task/T-140
Base: 5b20fcc60c2ac43a56ae3c91e219ce6208936a83
Resources: test-home
Frontend checks: npm ci and stamped Vitest, typecheck and build in this worktree.

## Goal

Start the Esthmr feature programme with a What changed section inside Market Data. Show the latest observed EGX history date, how many equities can be compared with the previous observed date, and unusual volume against the prior 20 observed dates.

## Scope

Editable: this task record, src/egxlab/api/app.py, src/egxlab/api/contracts.py, src/egxlab/api/market_view.py, src/egxlab/market/pulse.py, tests/unit/test_market_api.py, tests/unit/test_market_pulse.py, web/src/api.ts, web/src/lib.ts, web/src/marketData.test.tsx, web/src/pages/MarketData.tsx, web/src/pages/MarketPulse.tsx, web/src/schemas.ts. Use retained snapshot histories and no live requests. Canonical admission, collectors, portfolios, trade execution, integration and push are separate.

## Acceptance

- [ ] What changed is reachable and shareable from Market Data.
- [ ] Dated reported-close breadth uses the same exact pair of dates for each included equity, with denominators and missing coverage. Non-equities, quarantined and unreadable series are excluded. Unknown corporate-action adjustments are disclosed.
- [ ] Relative volume uses each equity's prior 20 exact observed market dates, excludes the measured date and displays only complete, positive-median histories.
- [ ] An uncovered feed has an explicit empty state. Missing history cannot establish a holiday, suspension or no-trade session.
- [ ] Verify calculation, route and frontend. Independent review for the derived financial data.

## Owner decision

- 2026-11-30, chat: “Well, I want to take everything that they've done basically and implement it in mine”

## Bookkeeping-only paths

This file.

## Checks

Pending.

## Review

Pending.

## Next action

Implement the first retained-data slice and record the independent review.

