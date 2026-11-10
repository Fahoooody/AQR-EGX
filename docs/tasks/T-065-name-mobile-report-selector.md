# T-065 — Name the mobile report selector

Status: ACTIVE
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
- [ ] Reproduced first: with the nine entries removed and the CSS unchanged, the e2e check fails on `select-name` for
  every phone view.
- [ ] After the CSS change the e2e check passes with no `select-name` violation on any view at either width, no
  document overflow at 390 px, and the desktop label still visible.
- [ ] Typecheck, build and vitest pass.

## Owner decisions
- 2026-11-10 "Name the selector" (owner, Claude Code session, answering "Which slice comes next?").
- ID verification 2026-11-10: no T-065 on any branch, worktree or outputs folder (writer's check).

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
- 2026-11-10 Claude Code / Opus 5.5: task created at base 089843a; worktree task/T-065.

## Next action
Writer: remove the ledger entries, reproduce the failure, then change the CSS.
