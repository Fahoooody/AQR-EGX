# T-065 — Name the mobile report selector

Status: DONE
Writer: Claude Code / Opus 5.5, since 2026-11-10 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-065   Branch: task/T-065   Base: 089843a
Resources: test-home (the e2e check seeds its own DEMO home in the run folder; never port 8799)
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build, vitest and e2e through verify.ps1.

## Goal
The daily-report selector in the top bar has no accessible name at phone widths (axe `select-name`, critical, on all
nine views at 390 px; known-findings ledger entries from T-064). Cause: `web/src/shell/aq.css` hides the label text
"Daily report" with `display: none` at max-width 860px, which also removes it from the accessibility tree. Keep the
label visually hidden on narrow screens but readable to assistive technology, and remove the nine ledger entries.

## Scope
Editable:
- docs/tasks/T-065-name-mobile-report-selector.md (this file)
- web/src/shell/aq.css (the narrow-screen rule for `.aq-report span`)
- web/e2e/known-a11y.json (remove the nine phone `select-name` entries)
Read only: everything else.
Out of scope: the other three accessibility findings; the selector's visible design.

## Acceptance
- [x] Reproduced first: with the nine entries removed and the CSS unchanged, the e2e check fails on `select-name` for
  every phone view.
- [x] After the CSS change the e2e check passes with no `select-name` violation on any view at either width, no
  document overflow at 390 px, and the desktop label still visible.
- [x] Typecheck, build and vitest pass.

## Owner decisions
- 2026-11-10 "Yes, integrate T-065" (owner, Claude Code session): names Claude Code / Opus 5.5 integrator of f5ec6b3
  (records 9bbad00 and this one) into claude/egx-quant-lab-build-xrej1s. Local integration only, no push.
- 2026-11-10 "Name the selector" (owner, Claude Code session, answering "Which slice comes next?").
- ID verification 2026-11-10: no T-065 on any branch, worktree or outputs folder (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 06:32-06:35 | PASS DETACHED ACCEPTANCE: typecheck; test (39 files, 663 passed); build; e2e (25 passed) | 7380522 (integration merge, code identical to f5ec6b3), detached worktree AQR-EGX-wt\T-065-check, -ExpectBranch DETACHED | npm --prefix web run typecheck / test / build / e2e | 7b466c, da4d10, 97d504, 5c9f96 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-065\runs\20261110T063327170Z_5c9f96_7380522d`) |
| 2026-11-10 06:27-06:30 | PASS: typecheck; test (39 files, 663 passed); build; e2e (25 passed, no select-name on any view) | f5ec6b3, clean | npm --prefix web run typecheck / test / build / e2e | cc13d6, 9b5c76, 358da3, 29892c (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-065\runs\20261110T062827195Z_29892c_f5ec6b3a`) |
| 2026-11-10 06:25 | FAIL as intended (reproduction): ledger entries removed, CSS unchanged; the 9 phone scans failed with only "new finding: select-name on 1 node(s)" | 089843a + the ledger edit (uncommitted) | npm --prefix web run e2e | a6bb56 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-10 | Screenshots of run 29892c: at 390 px the bar is unchanged (the selector fills its row, no visible label); at 1440 px "Daily report" still shows beside the selector. Not checked: a screen reader, real touch, light theme | Claude Code / Opus 5.5 | `...\29892c_f5ec6b3a\e2e\screenshots\phone-home.png`, `desktop-home.png` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| f5ec6b3 | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT_WITH_MINOR, no defect (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-065\REVIEW_f5ec6b3.md`). Confirmed: the hidden span is out of flex flow (no gap slot), overflow 0 in all 18 scans, desktop rule unchanged, the only user of `.aq-report span` is App.tsx, exactly the nine entries removed (20 to 11), remaining violations equal the ledger. Minor: the CSS repeats the `.sr-only` declarations rather than reusing the class | Minor kept as is: reuse would need a className change in App.tsx, and aq.css already inlines the same pattern (L292). Reviewed commit equals the last code-changing commit. |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: integrated locally, merge 7380522 (code identical to f5ec6b3); detached acceptance PASS; DONE. Not pushed.
- 2026-11-10 Claude Code / Opus 5.5: f5ec6b3 fix with reproduction first; stamps PASS; review ACCEPT_WITH_MINOR; status REVIEW.
- 2026-11-10 Claude Code / Opus 5.5: task created at base 089843a; worktree task/T-065.

## Next action
Owner: agree to remove the worktrees AQR-EGX-wt\T-065 and AQR-EGX-wt\T-065-check (branch task/T-065 stays); push awaits the owner's approval.
