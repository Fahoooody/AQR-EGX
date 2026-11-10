# T-069 — Measure contrast where axe cannot decide (gradient surfaces)

Status: IN PROGRESS
Writer: Claude Code / Opus 5.5, since 2026-11-10 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-069   Branch: task/T-069   Base: 19b66e0
Resources: test-home (the e2e check seeds its own DEMO home in the run folder; never port 8799)
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build, vitest and e2e through verify.ps1.

## Goal
The checklist item "Resolve mobile contrast findings" stays open for the manual check of gradient surfaces, where axe
4.13.0 returns `color-contrast` as incomplete (it cannot pick one background colour). At base 19b66e0 that is 778 nodes
across the 18 scans (e.g. phone Advanced workspace 32, desktop Terminal 104, Overview 90 at both widths), so a by-eye
check of each is not practical or repeatable. Instead the e2e check measures them from rendered pixels:
1. For every axe-incomplete `color-contrast` node, read its text colour (computed `color`, alpha composited) and font
   size and weight; the requirement is 3:1 for large text (at least 24 px, or 18.66 px at weight 700 or more), else 4.5:1.
2. Hide all text on the page (transparent colour and fill, no text shadow), scroll the node into view and screenshot the
   area of its own text (the client rects of its direct text nodes); decode the pixels in the page (canvas).
3. The node's measured ratio is the minimum over those background pixels. Nodes the method cannot measure (no visible
   text box, gradient-filled text) are counted separately and listed, never passed silently.
4. Measured failures count as rule `color-contrast-measured` in the existing exact ledger comparison, so a failure must
   be repaired or listed in `web/e2e/known-a11y.json`, and the per-node results are written to each scan's JSON.
Then the lowest measured nodes are inspected in the browser by eye. Failures found are repaired here if small, or
listed in the ledger with a follow-up.

## Scope
Editable:
- docs/tasks/T-069-measured-contrast-gradients.md (this file)
- web/e2e/a11y.e2e.ts (measurement step), web/e2e/contrast.ts (new: measurement and threshold helpers),
  web/e2e/contrast.e2e.ts (new: unit checks of the helpers, run by the same Playwright config)
- web/e2e/known-a11y.json (measured findings, if any are listed rather than repaired)
- CSS repairs (named after the first measured run, 2026-11-10, before editing):
  - web/src/pages/overview/bento.css: on gradient cards `.ob-muted`, `.ob-kpi-foot` and `.ob-legend` become opaque
    white (were 82-90% white; measured 4.27-4.49:1; opaque white is at least 4.84:1 on every measured worst pixel);
    `.ob-chip-soft` gets a dark tint rgba(0,0,0,.32) instead of rgba(255,255,255,.14) (white text measured 3.96-4.43:1;
    about 9:1 after).
  - web/src/shell/aq.css: `.aq-open` background rgba(0,0,0,.55) (was .45; 4.44:1 measured on the lime card, 3.96:1 on
    its lightest stop; .55 gives at least 5.53:1); the Advanced workspace dock sets dockview's hidden-panel tab colours
    to `--ob-2` (the library default #626262 on the #111114 surface is 3.09:1: the 2026-11-08 baseline's `#dv-tab-3`).
Read only: everything else.
Out of scope: the light theme (the e2e check scans the dark scheme only); non-text contrast (WCAG 1.4.11).

## Acceptance
- [ ] Every axe-incomplete `color-contrast` node in every scan is measured or counted as unmeasurable with its reason.
- [ ] The helpers (luminance, ratio, alpha compositing, large-text threshold) have unit checks.
- [ ] e2e passes: no measured failure except those listed in the ledger; results written to each scan's JSON.
- [ ] The lowest measured nodes are inspected by eye at phone width and recorded under Observations.
- [ ] Typecheck, build and vitest pass.

## Owner decisions
- 2026-11-10 "Manual contrast check" (owner, Claude Code session, answering "Which slice comes next?"). The writer chose
  pixel measurement plus a by-eye check of the lowest nodes over a by-eye check of all 778; recorded for the owner.
- ID verification 2026-11-10: no T-069 on any branch, worktree, task file or outputs folder (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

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
- 2026-11-10 Claude Code / Opus 5.5: task created at base 19b66e0; worktree task/T-069.

## Next action
Claude Code / Opus 5.5: write the measurement helpers and step, then run e2e.
