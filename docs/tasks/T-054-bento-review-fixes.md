# T-054 — Design-review fixes for the Finance Bento app: dated change, honest hero chart, Stock chart first, strategy evidence link, phone navigation

Status: IN PROGRESS
Writer: Claude Code / claude-opus-5-5
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-054   Branch: task/T-054   Base: 52ce9d6 (integration head; contains the T-053 merge 564973c; later commits touch only the T-048 task record)
Resources: test-home (checks). Browser observation: copies of the T-053 DEMO homes in the session scratchpad, served on port 8801
Frontend checks: needed: npm ci in this worktree's web\, checked before merging

## Goal

Fix the five problems the independent design review of build `74dfbb5` reproduced, keeping the Finance Bento cards, the widget home and the absence of a permanent sidebar:

1. The portfolio-value change reads the same, with its dates and percentage, on Home, Overview and Portfolio.
2. The hero stream chart's colours no longer collide with the Allocation legend, and the chart says its height is not drawn from zero.
3. Stock details leads with the price chart when a security is selected.
4. The Recommendation names the strategy attached to the selected report and links to its matching Research evidence when there is any; otherwise it says honestly that none is recorded. Demo approvals are labelled so they do not read as owner approvals or passed gates.
5. On phones, a slim bar with Home and the page name stays visible, the notices take less room, and Stock and Research come earlier among the widgets.

## Scope

Editable: `web/src/shell/**`; `web/src/App.tsx`; `web/src/pages/**` (including `overview/charts.tsx`, `overview/bento.css`); `web/src/simple/**`; tests under `web/src/**` for these behaviours; `docs/tasks/T-054-*.md` (this file).
Read only: `web/src/api.ts`, `web/src/schemas.ts`, terminal panels, backend `src/egxlab/**`, the T-051 demo entry.
Out of scope: backend, API, schema, engine or data changes; new dependencies; the Terminal's dense panels; integration; push.

## Acceptance

- [ ] Home, Overview and Portfolio show the change with the same wording, dates and percentage for the same window — proved by: tests and observation.
- [ ] Hero stream bands use colours the Allocation legend does not use, and a caption says the height is not from zero — proved by: observation and a test of the caption.
- [ ] With a security selected, Stock details opens with the finder collapsed and the chart first; with none, the finder is open — proved by: tests and observation.
- [ ] The Recommendation names the report's strategy and links to Research's matching evidence when present, or says none is recorded; demo approvals are labelled as demo with gates not passed — proved by: tests and observation.
- [ ] At phone width a slim bar with Home and the page name stays visible while scrolling; notices take one line each; Stock and Research come before Market data, Data & system and Advanced workspace on phones — proved by: observation with measurements.
- [ ] Typecheck, build and full frontend suite PASS — proved by: verify.ps1 stamps.
- [ ] Separate read-only reviewer confirms the five fixes without regressions — proved by: Review section.

## Owner decisions

- 2026-11-07 Owner chose all five review findings for implementation, with this wording for finding 4: "Name the strategy attached to the selected report and link to its matching Research evidence when available. Show an honest missing-evidence state otherwise. Label demo approvals so they don’t read as owner approvals or passed gates." Finding 5: "Yes, include it". — owner (chat). Review source: the design review of build `74dfbb5` in this session (captures in the session scratchpad `design-review`).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## ID allocation census (before the branch was created)

| Source | Observed |
| --- | --- |
| Task records (`docs/tasks`) | Highest T-053; no T-054 |
| Refs, local and `git ls-remote --heads origin` | Highest local task/T-053; no remote task/T-05x; no T-054 |
| `AQR-EGX-wt` folders | No T-054 |
| Stamp folders `outputs\tasks` | No T-054 |
| `git log --all --grep` T-054 | No commits |
| Unmerged task branches (T-009, T-010, T-013, T-014, T-020, T-025, T-037, T-048) touching `web/` | None |

**Choice: T-054.**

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

- 2026-11-07 Claude Code / claude-opus-5-5: task created from clean base `52ce9d6`; no uncommitted changes to inherit.

## Next action

Writer: implement the five fixes.
