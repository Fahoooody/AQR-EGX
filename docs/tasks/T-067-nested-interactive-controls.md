# T-067 — Resolve nested interactive controls

Status: DONE
Writer: Claude Code / Opus 5.5, since 2026-11-10 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-067   Branch: task/T-067   Base: e9f257d
Resources: test-home (the e2e check seeds its own DEMO home in the run folder; never port 8799)
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build, vitest and e2e through verify.ps1.

## Goal
axe `nested-interactive` (T-064 ledger: Stock details 1 node at both widths; Advanced workspace 5 at both widths;
Terminal 5 on desktop) has two causes, seen in the live page on 2026-11-10:
1. The price chart's host (`web/src/charts.tsx`, `.chart-box`) is `role="img"`, and the charting library
   (lightweight-charts) puts its "Charting by TradingView" attribution link inside it. A link inside an image is not
   reachable as a link by assistive technology. The attribution is a licence requirement and stays visible and usable.
   Fix: the image role and its description move to an empty sibling element; the host becomes a plain container.
2. Each dockview tab (`role="tab"`) contains the library's own close control (`role="button"`). Fix: tabs render
   `DockviewDefaultTab` with `hideClose`; closing stays available outside the tab list: the terminal already has a
   Close button in each group header; the Advanced workspace gets the same.
Remove the five ledger entries (17 nodes).

## Scope
Editable:
- docs/tasks/T-067-nested-interactive-controls.md (this file)
- web/src/charts.tsx (PriceChart markup) and its test
- web/src/pages/Workspace.tsx (default tab without close; group header Close button)
- web/src/terminal/Terminal.tsx (default tab without close)
- web/src/styles.css or web/src/shell/aq.css (the workspace header button, only if needed)
- a test file for the tab and header changes
- web/e2e/known-a11y.json (remove the five `nested-interactive` entries)
- web/src/dockTab.tsx (new: PanelTab, shared by both docks), web/src/dockTab.test.tsx (new), web/src/marketData.test.tsx (chart
  host assertions)
Read only: everything else, including the chart library's attribution option (left on).
Out of scope: the remaining contrast finding; the terminal's other controls.

## Acceptance
- [x] Reproduced first: with the five entries removed and the code unchanged, the e2e check fails on
  `nested-interactive` for exactly Stock (both widths), Advanced workspace (both) and Terminal (desktop).
- [x] After the change the e2e check passes with no `nested-interactive` violation and no new finding; the ledger
  keeps only the Terminal phone contrast entry.
- [x] The chart is still announced as an image with the same description, and the attribution link is still present.
- [x] Tabs contain no focusable control; each panel group can still be closed by keyboard from its header (terminal and
  Advanced workspace), and the terminal's empty-workspace message and Reset layout still bring panels back.
- [x] Typecheck, build and vitest pass.

## Owner decisions
- 2026-11-10 "Nested controls" (owner, Claude Code session, answering "Which slice comes next?").
- ID verification 2026-11-10: no T-067 on any branch, worktree or outputs folder (writer's check).
- 2026-11-10 "Yes, integrate T-067" (owner, Claude Code session): Claude Code / Opus 5.5 is the integrator; merge
  task/T-067 (reviewed and stamped code commit c252a19) into claude/egx-quant-lab-build-xrej1s locally. No push.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 09:41-09:43 | PASS (detached acceptance on the integrated merge): typecheck; test (41 files, 674 passed); build; e2e (25 passed) | f09cf2e, detached check worktree T-067-check, -ExpectBranch DETACHED | npm --prefix web run typecheck / test / build / e2e | 138941, 048444, 228448, f03020 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-067\runs\20261110T094223923Z_f03020_f09cf2ec`) |
| 2026-11-10 07:09-07:12 | PASS: typecheck; test (41 files, 674 passed); build; e2e (25 passed; no nested-interactive; only the Terminal phone contrast entry remains) | c252a19, clean | npm --prefix web run typecheck / test / build / e2e | 5b90da, 5d36f0, a4d088, bf8ab7 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-067\runs\20261110T071041316Z_bf8ab7_c252a190`) |
| 2026-11-10 07:07-07:08 | FAIL then PASS: vitest, the new PanelTab test's mock lacked `onDidChangePinned`; mock fixed (no product change) | e9f257d + the uncommitted change | npm --prefix web run test | 09fddb (FAIL), d01e31 (PASS) |
| 2026-11-10 07:02 | FAIL as intended (reproduction): ledger entries removed, code unchanged; exactly Stock (both widths), Advanced workspace (both) and Terminal (desktop) failed, only "new finding: nested-interactive" (1, 5, 1, 5, 5 nodes) | e9f257d + the ledger edit (uncommitted) | npm --prefix web run e2e | 4fd8b3 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-10 07:13-07:18 UTC | This worktree's build on port 8801 (worktree src on PYTHONPATH, scratch DEMO home), browser pane, desktop width. Advanced workspace: the five tabs contain no focusable element; each group header has a named Close button ("Close Report status" and so on); a real Tab from the group's tab reached its Close button with a visible 2 px lime ring; Enter on "Close Report status" closed that panel; Reset layout brought all five back. The chart's host has no role, its description is on a sibling `role=img` element (same text), and the "Charting by TradingView" link is still inside the host. Terminal: six tabs contain no focusable element; every group keeps Maximize and Close buttons. Server stopped. Not checked: a screen reader, phone width for the terminal, the terminal's empty-workspace message after closing every panel, light theme | Claude Code / Opus 5.5 | none |
| 2026-11-10 07:00 UTC | Integrated build (T-066-check, cf741cd) on port 8801, scratch DEMO home: `.chart-box` has role img and aria-label and contains `<a id="tv-attr-logo" title="Charting by TradingView">`; `#dv-tab-0` (role tab, tabindex 0) contains `div.dv-default-tab-action` (role button, tabindex -1, "Close Find a security"). The terminal's group header already has Maximize and Close buttons (Terminal.tsx HeadActions) | Claude Code / Opus 5.5 | none |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| c252a19 | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT_WITH_MINOR, no blocking defect (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-067\REVIEW_c252a19.md`). LOW: hideClose also removes middle-click close on a tab. LOW: the header Close closes the group's active panel only (activate a tab first). INFO: the PanelTab test would fail without hideClose; it covers unpinned tabs. Confirmed: the labelled empty span trips no rule (only contrast incompletes, as before); createChart is used only in charts.tsx; no selector relied on the tab close control; TITLES precedes CloseActive; the remaining violation equals the one remaining ledger entry | Both LOW recorded, no change: middle-click close is lost by design (closing is in the group header, reachable by keyboard); closing the active panel matches the terminal's existing header Close. Reviewed commit equals the last code-changing commit. |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: owner authorised integration (061a2c8); merged as f09cf2e (code identical to c252a19 outside docs/tasks); detached acceptance PASS; status DONE. Not pushed.
- 2026-11-10 Claude Code / Opus 5.5: c252a19 chart description beside the host and tabs without a close control, with reproduction first; stamps PASS; observed in the browser; review ACCEPT_WITH_MINOR (recorded); status REVIEW.
- 2026-11-10 Claude Code / Opus 5.5: task created at base e9f257d; worktree task/T-067.

## Next action
Owner: decide whether to remove the T-067 and T-067-check worktrees (branch task/T-067 stays). No push without approval.
