# T-053 — Whole interface in the Finance Bento design: widget home, shared shell, every destination

Status: IN PROGRESS
Writer: Claude Code / claude-opus-5-5
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-053   Branch: task/T-053   Base: 5357dc9 (integration head after T-052's closing record; contains the T-052 merge 2039bf0)
Resources: test-home (checks). Browser observation: DEMO homes built by `egxlab --mode demo demo` under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-053\homes` (outside the repository), served on port 8801
Frontend checks: needed: npm ci in this worktree's web\, checked before merging

## Goal

Opening AQR shows a home made of clickable widgets, with no permanent sidebar. Overview, Stock details, Portfolio, Research, Market data, Data & system, Advanced workspace and Terminal each have a widget, with a compact preview where stored data supports one. A widget opens its destination as a full page in the approved Overview's Finance Bento style. A compact top bar returns home and holds the global controls. Every destination is redesigned around its job in that style while keeping its tools, figures, permissions and data contracts.

Visual reference: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-052\observations\populated-desktop-1440.png` (the integrated T-052 Overview).

## Scope

Editable: `web/src/App.tsx`; `web/src/lib.ts` (URL state: home and terminal views, legacy links); `web/src/shell/**` (new: shell, top bar, widget home, shared bento card, app-wide styles); `web/src/pages/**`; `web/src/simple/**`; `web/src/terminal/Terminal.tsx`, `web/src/terminal/terminal.css`, `web/src/terminal/readiness.css`; `web/src/styles.css`; tests under `web/src/**` whose selectors or entry URL change with the new shell (same invariants); `docs/tasks/T-053-*.md` (this file).
Read only: `web/src/api.ts`, `web/src/schemas.ts`, terminal panels' logic, backend `src/egxlab/**`, the T-051 demo entry.
Out of scope: backend, API, schema, engine or data changes; new dependencies; removing the standalone demo (`web/finance-bento-demo.html`); integration; push.

## Acceptance

- [ ] Opening the app with no address shows the widget home: eight widgets, no sidebar; each widget is one link that opens its destination; previews show stored figures or say why none is available — proved by: tests and observation.
- [ ] Compact top bar on every page: home, report choice, mode, search, theme (Auto, Light, Dark) — proved by: tests and observation.
- [ ] Direct links (new, legacy `?ui=simple&view=…`, legacy terminal `?ws=…`) and browser back and forward work — proved by: tests and observation.
- [ ] Home usable with no reports and with a sparse home — proved by: tests and observation.
- [ ] Every destination is laid out in the Overview's card system around its job; tools inside are kept; the old sidebar and page styling are gone — proved by: observation and the independent review.
- [ ] Existing workflows, figures and invariants kept: the existing frontend suite passes with only selector or entry-URL changes — proved by: verify.ps1 stamps.
- [ ] Keyboard navigation, themes and contrast on the actual gradient cards checked — proved by: observation with measurements.
- [ ] Typecheck, build and full frontend suite PASS — proved by: verify.ps1 stamps.
- [ ] Separate read-only reviewer compares rendered pages with the approved Overview and checks key workflows; material findings resolved — proved by: Review section.

## Owner decisions

- 2026-11-07 "Redesign the entire AQR interface around the Finance Bento Overview you just built. … When I open AQR, I want a home made of clickable widgets, with no permanent sidebar. … A compact top bar should let me return home and use the app's global controls. Keep direct links and browser back and forward working. … A new launcher that opens the old screens unchanged is incomplete. … Leave the work on its task branch for local integration approval." — owner (chat). This changes the default first screen from the Terminal to the widget home.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## ID allocation census (before the branch was created)

| Source | Observed |
| --- | --- |
| Task records (`docs/tasks`) | Highest T-052; no T-047; no T-053 |
| Refs, local and `git ls-remote --heads origin` | Highest task/T-052; no task/T-047; no T-053 |
| `AQR-EGX-wt` folders | Highest T-052 and T-052-check; no T-053 |
| Stamp folders `outputs\tasks` | Highest T-052; no T-053 |
| `git log --all --grep` T-053 | No commits |
| Unmerged task branches (T-009, T-010, T-013, T-014, T-020, T-025, T-037, T-048) touching `web/` | None |

**Choice: T-053.** T-047 stays open.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-07 Claude Code / claude-opus-5-5: task created from clean base `5357dc9`, which contains the T-052 merge `2039bf0`; no uncommitted changes to inherit.

## Next action

Writer: build the shared shell and widget home, then migrate destinations in batches.
