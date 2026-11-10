# T-068 — Terminal selected-row contrast

Status: IN PROGRESS
Writer: Claude Code / Opus 5.5, since 2026-11-10 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-068   Branch: task/T-068   Base: 44ad38f
Resources: test-home (the e2e check seeds its own DEMO home in the run folder; never port 8799)
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build, vitest and e2e through verify.ps1.

## Goal
The last T-064 ledger entry: axe `color-contrast` on the Terminal at phone width, 1 node
(`.clickable:nth-child(1) > .dim`). Suspected cause, from the stylesheet: a `.dim` cell (`--t-text-3`) in a selected
terminal table row, whose background is the lime selection tint (`--t-accent-soft`). Computed: dark 3.91:1 on the
panel (3.48:1 on an even row's base), light 4.14:1; WCAG AA needs 4.5:1. Fix: in a selected row, dim cells use
`--t-text-2` (dark 5.66:1, light 4.88:1), keeping them quieter than the row's main text. Remove the ledger entry, so the
ledger has no entries.
Also found while checking hover: dim cells on a hovered row in the light theme are 4.21:1 (dark 4.85:1); the same rule
covers hovered rows (`--t-text-2`: light 4.97:1, dark 7.03:1).

## Scope
Editable:
- docs/tasks/T-068-terminal-selected-row-contrast.md (this file)
- web/src/terminal/terminal.css (one rule for dim cells in a selected or hovered row)
- web/e2e/known-a11y.json (remove the last entry)
Read only: everything else.
Out of scope: the axe "incomplete" contrast nodes (gradient surfaces; manual check stays open); the main app's tables.

## Acceptance
- [x] Reproduced first: with the entry removed and the code unchanged, the e2e check fails on `color-contrast` for
  exactly Terminal at phone width (1 node).
- [x] After the change the e2e check passes with an empty ledger and no new finding.
- [x] Dim cells in a selected or hovered row reach at least 4.5:1 in dark and light themes (computed from the
  tokens); other rows are unchanged.
- [x] Typecheck, build and vitest pass.

## Owner decisions
- 2026-11-10 "Contrast repair" (owner, Claude Code session, answering "Which slice comes next?").
- ID verification 2026-11-10: no T-068 on any branch, worktree, task file or outputs folder (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 13:44-13:47 | PASS: typecheck; test (41 files, 674 passed); build; e2e (25 passed; empty ledger; versus T-067 stamp f03020 the only scan difference is the Terminal phone violation gone, its 8 incomplete contrast nodes unchanged) | 0f52eee, clean | npm --prefix web run typecheck / test / build / e2e | 116df5, 8dd851, e1bcc0, 0e47c9 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-068\runs\20261110T134608255Z_0e47c9_0f52eeec`) |
| 2026-11-10 13:42 | FAIL as intended (reproduction): ledger emptied, code unchanged; only Terminal phone failed, "new finding: color-contrast on 1 node(s)" (`.clickable:nth-child(1) > .dim`) | e7115a7 + the ledger edit (uncommitted) | npm --prefix web run e2e | 9d2a5b |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: task created at base 44ad38f; worktree task/T-068.

## Next action
Claude Code / Opus 5.5: remove the ledger entry and reproduce the e2e failure.
