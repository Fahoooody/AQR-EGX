# T-067 — Resolve nested interactive controls

Status: ACTIVE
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
- [ ] Reproduced first: with the five entries removed and the code unchanged, the e2e check fails on
  `nested-interactive` for exactly Stock (both widths), Advanced workspace (both) and Terminal (desktop).
- [ ] After the change the e2e check passes with no `nested-interactive` violation and no new finding; the ledger
  keeps only the Terminal phone contrast entry.
- [ ] The chart is still announced as an image with the same description, and the attribution link is still present.
- [ ] Tabs contain no focusable control; each panel group can still be closed by keyboard from its header (terminal and
  Advanced workspace), and the terminal's empty-workspace message and Reset layout still bring panels back.
- [ ] Typecheck, build and vitest pass.

## Owner decisions
- 2026-11-10 "Nested controls" (owner, Claude Code session, answering "Which slice comes next?").
- ID verification 2026-11-10: no T-067 on any branch, worktree or outputs folder (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-10 07:00 UTC | Integrated build (T-066-check, cf741cd) on port 8801, scratch DEMO home: `.chart-box` has role img and aria-label and contains `<a id="tv-attr-logo" title="Charting by TradingView">`; `#dv-tab-0` (role tab, tabindex 0) contains `div.dv-default-tab-action` (role button, tabindex -1, "Close Find a security"). The terminal's group header already has Maximize and Close buttons (Terminal.tsx HeadActions) | Claude Code / Opus 5.5 | none |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: task created at base e9f257d; worktree task/T-067.

## Next action
Writer: remove the ledger entries, reproduce the failure, then fix the chart and the tabs.
