# T-066 — Make scrollable data regions keyboard-operable

Status: DONE
Writer: Claude Code / Opus 5.5, since 2026-11-10 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-066   Branch: task/T-066   Base: f8dd415
Resources: test-home (the e2e check seeds its own DEMO home in the run folder; never port 8799)
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build, vitest and e2e through verify.ps1.

## Goal
At 390 px, nine scrolling containers on five views cannot be reached by keyboard (axe `scrollable-region-focusable`;
T-064 ledger: Portfolio 1, Research 2, Stock 1, Data & system 2, Advanced workspace 3). A keyboard user cannot scroll
them to see the hidden columns or rows. Following the pattern already in `web/src/lit/primitives.tsx` (DataTable), a
container that actually scrolls takes keyboard focus and is a named region; one that does not scroll adds no tab
stop. Apply it once, in a shared component, to every table container and the Advanced workspace panel bodies, and
remove the nine ledger entries.

## Scope
Editable:
- docs/tasks/T-066-keyboard-scrollable-regions.md (this file)
- web/src/scrollRegion.tsx (new: `useScrolls`, `ScrollRegion`) and web/src/scrollRegion.test.tsx (new)
- web/src/ui.tsx (Table), web/src/pages/Stock.tsx, web/src/pages/Portfolio.tsx, web/src/charts.tsx,
  web/src/pages/MarketData.tsx, web/src/pages/Overview.tsx, web/src/simple/SimpleChart.tsx (their `table-wrap`
  containers), web/src/pages/Staging.tsx and the max-height list containers in Stock.tsx and MarketData.tsx (added
  2026-11-10 on review finding 1), web/src/pages/Workspace.tsx (panel bodies), web/src/lit/primitives.tsx (DataTable reuses the hook)
- web/src/styles.css (a visible focus ring on a focused scroll region, if none applies)
- web/e2e/known-a11y.json (remove the nine phone `scrollable-region-focusable` entries)
Read only: everything else.
Out of scope: nested interactive controls and contrast (separate findings); the terminal's own panels.

## Acceptance
- [x] Reproduced first: with the nine entries removed and the code unchanged, the e2e check fails on
  `scrollable-region-focusable` for exactly the five phone views.
- [x] A container that scrolls (either axis) has tabIndex 0, role region and a name (its label, or its section's
  heading); one that does not scroll has none of these. Unit tests cover both and the re-check on resize.
- [x] After the change the e2e check passes with no `scrollable-region-focusable` violation and no new finding.
- [x] Keyboard observation at 390 px: Tab reaches a scrolling table, the focus ring is visible, arrow keys scroll it,
  Tab leaves it.
- [x] Typecheck, build and vitest pass.

## Owner decisions
- 2026-11-10 "Yes, integrate T-066" (owner, Claude Code session): names Claude Code / Opus 5.5 integrator of 22b48dc
  (records 05a62df and this one) into claude/egx-quant-lab-build-xrej1s. Local integration only, no push.
- 2026-11-10 "Scrollable regions" (owner, Claude Code session, answering "Which slice comes next?").
- ID verification 2026-11-10: no T-066 on any branch, worktree or outputs folder (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 06:56-06:59 | PASS DETACHED ACCEPTANCE: typecheck; test (40 files, 671 passed); build; e2e (25 passed) | cf741cd (integration merge, code identical to 22b48dc), detached worktree AQR-EGX-wt\T-066-check, -ExpectBranch DETACHED | npm --prefix web run typecheck / test / build / e2e | ac8557, e71227, 0543f0, 4802e1 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-066\runs\20261110T065752077Z_4802e1_cf741cd0`) |
| 2026-11-10 06:51-06:54 | PASS FINAL: typecheck; test (40 files, 671 passed); build; e2e (25 passed; remaining violations equal the six remaining ledger entries) | 22b48dc, clean | npm --prefix web run typecheck / test / build / e2e | f5a73a, d0d91b, 523be6, 0b7c0d (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-066\runs\20261110T065233118Z_0b7c0d_22b48dc6`) |
| 2026-11-10 06:44-06:47 | PASS: typecheck; test (40 files, 670 passed: 663 + 7 ScrollRegion); build; e2e (25 passed, no scrollable-region-focusable, no new finding) | 3a63cd6, clean | npm --prefix web run typecheck / test / build / e2e | f0e61f, 5ed470, eb1b0e, fab160 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-066\runs\20261110T064524897Z_fab160_3a63cd62`) |
| 2026-11-10 06:43 | PASS: typecheck; test (670 passed) | f8dd415 + the uncommitted change | npm --prefix web run typecheck / test | ff1c8a, fd15a6 |
| 2026-11-10 06:38 | FAIL as intended (reproduction): ledger entries removed, code unchanged; exactly the 5 phone views failed, only "new finding: scrollable-region-focusable" (portfolio 1, research 2, stock 1, system 2, workspace 3) | f8dd415 + the ledger edit (uncommitted) | npm --prefix web run e2e | 164f66 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-10 06:48-06:55 UTC | This worktree's build on port 8801 (worktree src on PYTHONPATH, scratch DEMO home), desktop browser pane. Data & system at 390 px: four scrolling tables are focusable regions named by their section headings (Price freshness by security, Data sources, System health, AI assistance). Tab from the control before reached the first table; a solid outline (about 2.7 px) was visible; ArrowRight scrolled it to its end (scrollLeft 0 to 160, smooth scrolling) and ArrowLeft back to 0 with focus kept; Tab moved on to the next table. Advanced workspace at 390 px: Report status, Find a security, Research and Security panel bodies are named regions; the forecast and price-values tables are named; one table inside a panel (no caption, no section) is focusable but unnamed, as designed. At 1024 px no table scrolls on Data & system and none has a tab stop. Server stopped | Claude Code / Opus 5.5 | none |
| 2026-11-10 | Not checked: a screen reader, real touch, light theme, other browsers; tables in the terminal's own panels (out of scope) | Claude Code / Opus 5.5 | none |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 22b48dc | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT, no remaining findings (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-066\REVIEW_3a63cd6.md`, "Confirmation on 22b48dc"); phone and desktop violations in 0b7c0d equal the six remaining ledger entries | Reviewed commit equals the last code-changing commit. |
| 3a63cd6 | same reviewer | ACCEPT_WITH_MINOR: (1) MEDIUM three max-height list containers missed (Stock.tsx:62, Staging.tsx:147, MarketData.tsx:976); (2) DataTable empty-then-loaded never observed; (3) only the first child observed; (4) heading looked up only on label change | All four fixed in 22b48dc (Staging.tsx added to scope); new test for (2) and (3). |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: integrated locally, merge cf741cd (code identical to 22b48dc); detached acceptance PASS; DONE. Not pushed.
- 2026-11-10 Claude Code / Opus 5.5: 3a63cd6 ScrollRegion with reproduction first; 22b48dc review fixes. Final stamps PASS on 22b48dc; keyboard observed at 390 px; status REVIEW.
- 2026-11-10 Claude Code / Opus 5.5: task created at base f8dd415; worktree task/T-066.

## Next action
Owner: agree to remove the worktrees AQR-EGX-wt\T-066 and AQR-EGX-wt\T-066-check (branch task/T-066 stays); push awaits the owner's approval.
