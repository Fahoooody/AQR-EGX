# T-069 — Measure contrast where axe cannot decide (gradient surfaces)

Status: DONE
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
3. The node's measured ratio is the minimum over those background pixels; anything painted over the text (a decorative
   rim, a chart line) is part of that sample, and decorations drawn in the text colour are hidden with it, so the sample
   approximates the real background (review F2). Nodes the method cannot measure (no
   visible text box, gradient-filled text, unparsed colour, frame or shadow-root target) are rule
   `color-contrast-unmeasured` in the same exact ledger comparison, so they are never passed silently.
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
- [x] Every axe-incomplete `color-contrast` node in every scan is measured or counted as unmeasurable with its reason.
- [x] The helpers (luminance, ratio, alpha compositing, large-text threshold) have unit checks.
- [x] e2e passes: no measured failure except those listed in the ledger; results written to each scan's JSON.
- [x] The lowest measured nodes are inspected by eye at phone width and recorded under Observations.
- [x] Typecheck, build and vitest pass.

## Owner decisions
- 2026-11-10 "Manual contrast check" (owner, Claude Code session, answering "Which slice comes next?"). The writer chose
  pixel measurement plus a by-eye check of the lowest nodes over a by-eye check of all 778; recorded for the owner.
- ID verification 2026-11-10: no T-069 on any branch, worktree, task file or outputs folder (writer's check).
- 2026-11-10 "Yes, integrate T-069" (owner, Claude Code session): Claude Code / Opus 5.5 is the integrator; merge
  task/T-069 (reviewed code 445be67, confirmed comment-only 357470f) into claude/egx-quant-lab-build-xrej1s locally. No push.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 16:48-16:51 | PASS (detached acceptance on the integrated merge): typecheck; test (41 files, 674 passed); build; e2e (30 passed; 778 measured, 0 fail, 0 unmeasurable; ledger empty) | df815d7, detached check worktree T-069-check, -ExpectBranch DETACHED | npm --prefix web run typecheck / test / build / e2e | 6c091c, eabb8b, 8d8885, 63b49e (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-069\runs\20261110T164947951Z_63b49e_df815d74`) |
| 2026-11-10 16:36-16:38 | PASS: e2e (30 passed; 778 measured, 0 fail, 0 unmeasurable); tsc --strict on the two new e2e files | 357470f (comment-only change after review), clean | npm --prefix web run e2e; npm --prefix web exec -- tsc ... | d95586 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-069\runs\20261110T163614879Z_d95586_357470f0`), 58e5fd |
| 2026-11-10 16:27-16:31 | PASS: typecheck; test (41 files, 674 passed); build; e2e (30 passed: 18 scans + 7 ledger + 5 helper checks; 778 of 778 axe-undecided nodes measured, 0 fail, 0 unmeasurable, lowest 4.53:1 against 4.5); tsc --strict on web/e2e/contrast.ts and contrast.e2e.ts (the repo typecheck covers src only) | 445be67, clean | npm --prefix web run typecheck / test / build / e2e; npm --prefix web exec -- tsc --noEmit --strict ... web/e2e/contrast.ts web/e2e/contrast.e2e.ts | 138d4e, e6ba26, fc3c32, 7c7d41 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-069\runs\20261110T162818995Z_7c7d41_445be679`), 6f6eba |
| 2026-11-10 16:30-16:31 | FAIL, not a code result: two tsc attempts with wrong paths or a missing @types/node | 445be67 | tsc variants | 78f6b7, 407733, 0ea247 |
| 2026-11-10 16:23 | FAIL as intended (reproduction): harness committed, CSS at base; 18 measured failures in 10 scans, 0 unmeasurable: `.ob-legend` 4.27-4.49, `.ob-kpi-foot` 4.43, gradient-card `.ob-muted` 4.41/4.49, `.ob-chip-soft` 3.96-4.43, lime `.aq-open` 4.44, phone workspace `#dv-tab-3` 3.09 | 109efe5, clean | npm --prefix web run e2e | 1c055c |
| 2026-11-10 16:11-16:20 | Development runs (uncommitted, measurement being corrected): fd08f9 FAIL (24 fails incl. 3 false 1:1 from an ellipsis-clipped box, 24 "covered" chart labels); dc800e PASS but invalid (hit-testing every element made a decorative rim "cover" 700+ nodes and unmeasurable did not fail: fixed by dropping the cover test and gating unmeasurable); 3d3de1 PASS with the repairs | 19b66e0 + uncommitted | npm --prefix web run e2e | fd08f9, dc800e, 3d3de1 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-10 16:35-16:40 UTC | This worktree's build (445be67) on port 8801, scratch DEMO home, browser pane at 390x844, dark. Overview: the "4 positions" chip is white on a dark tint, legend and the chart's value/date pills clearly readable; the three "Fixture ..." names are ellipsis-truncated next to a white sparkline (the first run's 1:1 was the unclipped box). Advanced workspace: the hidden "Holdings" tab (`#dv-tab-3`) is 62% white (about 7.6:1), the visible tabs of inactive groups dockview's #8f8f8f. Home: the lime card's "Open" label on 55% black is clearly readable. Server stopped. Not checked: light theme, desktop width by eye, a screen reader | Claude Code / Opus 5.5 | none |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 445be67, follow-up 357470f | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT_WITH_MINOR, no blocking defect (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-069\REVIEW_445be67.md`). F1 LOW: text larger than the viewport is measured only where visible, unflagged. F2 LOW: the "can only lower" claim was wrong (an overlay is sampled instead of what is under it; `color: transparent` also hides currentColor decorations). F3 INFO: ancestor opacity applied to the text alpha is a first-order approximation. F4 INFO: unit checks cover the helpers, not the in-page logic; no permanent negative control. F5 INFO: lowest node 4.53:1. F6 INFO: opaque white removes the muted hierarchy on gradient cards. Confirmed: parsing, ratio, compositing, the large-text rule, no node passes unmeasured, ordering, ledger gating, CSS scope in both themes (dock `--ob-2` 7.62:1 dark, 6.71:1 light), evidence 7c7d41 and 1c055c. Follow-up 357470f CONFIRMED comment-only | F2 fixed in 357470f (comment and Goal wording; reviewer confirmed). F1 recorded: no current node near it (minimum 44 sampled pixels); a follow-up only if long text appears. F3, F5, F6 recorded, no change. F4 recorded: the reproduction run 1c055c is the negative control. Last code-changing commit 357470f is the confirmed one. |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: owner authorised integration (dd2604e); merged as df815d7 (code identical to 357470f outside docs/tasks); detached acceptance PASS; status DONE. Not pushed.
- 2026-11-10 Claude Code / Opus 5.5: review ACCEPT_WITH_MINOR; F2 fixed in 357470f (comment only, confirmed, stamps PASS); status REVIEW.
- 2026-11-10 Claude Code / Opus 5.5: 109efe5 pixel measurement in the e2e check (reproduced 18 real failures); 445be67 CSS repairs; all stamps PASS; observed at phone width.
- 2026-11-10 Claude Code / Opus 5.5: task created at base 19b66e0; worktree task/T-069.

## Next action
Owner: decide whether to remove the T-069 and T-069-check worktrees (branch task/T-069 stays). No push without approval.
