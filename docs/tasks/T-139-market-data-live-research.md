# T-139 — Put live quotes, dividends and news inside Market Data

Status: DONE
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

- [x] The home and navigation menu expose a single Market Data destination without a separate AER entry.
- [x] Market Data opens the current market snapshot, with its existing details and notices. Its second section opens the quotes, dividends and news feed with existing controls and demo behavior.
- [x] Old AER links resolve to the live section inside Market Data. Selection uses the existing browser-history handling.
- Physical browser walkthrough remains pending.

## Owner decisions

- 2026-11-30, chat: “Well, I need to fix. I believe AER was supposed to be implemented inside Of market data. Just called market data”

- 2026-11-30, chat: “intgrate and make sure its on git” — local integration and GitHub push authorized.

## Bookkeeping-only paths

This file.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-30 19:40 | PASS | `25ebc6df`, detached, 0 changed paths | `cmd /c npm --prefix web run typecheck && npm --prefix web test && npm --prefix web run build` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-139/runs/20261130T194020198Z_ac0f85_25ebc6df/stamp.json>) |
| 2026-11-30 19:33 | PASS | `bf7d6979`, 0 changed paths | `cmd /c npm --prefix web run typecheck && npm --prefix web test && npm --prefix web run build` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-139/runs/20261130T193356956Z_5725c8_bf7d6979/stamp.json>) |

The run passed typecheck, 739 tests in 52 files and production build. The verifier recorded an unattributed external change under the main checkout's data path and zero changes in the task worktree.

## Integration

The owner authorized this integration and push. The integrated code fast-forwarded from `1c7d702` in a clean detached check worktree. Typecheck, 739 frontend tests and the production build passed there. The verifier flagged an unattributed change under the active checkout's data folder. The integrated worktree had zero state differences. The active checkout has local settings edits, so the clean check worktree is the source of the GitHub push.

## Next action

Use the integrated branch as the source for the next Windows packaging task.

