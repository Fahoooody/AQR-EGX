# T-140 — Market Data session breadth and unusual volume

Status: REVIEW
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

- [x] What changed is reachable and shareable from Market Data.
- [x] Dated reported-close breadth uses the same exact pair of dates for each included equity, with denominators and missing coverage. Non-equities, quarantined and unreadable series are excluded. Unknown corporate-action adjustments are disclosed.
- [x] Relative volume uses each equity's prior 20 exact observed market dates, excludes the measured date and displays only complete, positive-median histories.
- [x] An uncovered feed has an explicit empty state. Missing history cannot establish a holiday, suspension or no-trade session.
- [x] Verify calculation, route and frontend. Independent review for the derived financial data.

## Owner decision

- 2026-11-30, chat: “Well, I want to take everything that they've done basically and implement it in mine”

## Bookkeeping-only paths

This file.

## Checks

| When (UTC) | Verdict | Tested code | Command | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-30 20:04 | PASS | `325f6514`, clean | `cmd /c npm --prefix web run typecheck && npm --prefix web test && npm --prefix web run build` | [Verified build and 740 tests](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-140/runs/20261130T200454330Z_d53ee0_325f6514/stamp.json>) |
| 2026-11-30 20:04 | PASS | `325f6514`, clean | `python -m pytest tests/unit/test_market_pulse.py tests/unit/test_market_api.py` | [31 passes and 2 deselections](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-140/runs/20261130T200452369Z_4b8c66_325f6514/stamp.json>) |

Frontend verification flagged an unattributed external change under the main checkout's data folder, with zero changes to the task worktree. The final Python run had no external protected-path warnings. The initial composite wrapper used the system Python and failed before tests because it lacked pytest. The final Python command used the repository's configured interpreter.

## Review

| Reviewed code | Reviewer | Finding | Disposition |
| --- | --- | --- | --- |
| `6b653ad` | Codex subagent / GPT-6.1 Sol, independent read-only | Unknown price adjustment basis can obscure corporate-action influence on reported close and volume comparisons. | Addressed by explicit display qualifications in `325f651`. |
| `325f651` | Codex subagent / GPT-6.1 Sol, independent read-only | Approved the descriptive retained-history scope. | Final verification passed. |

The supplied REA brief informed the project inventory. The bulletin parser, download workflow and intraday data remain separate follow-ups. The first real bulletin PDF was not found in the checked directories.

## Next action

Review the local task branch for integration. The bulletin work needs an owner-supplied sample and its primary-source context.

