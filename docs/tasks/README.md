# Task files

One file per task: `docs/tasks/<ID>-<short-name>.md`, where `<ID>` is `T-` plus three or more digits. Workers find
it as the single file matching `docs/tasks/<ID>-*.md`. A task file is the only live status record for its task:
- Git holds the implementation history.
- Stamps (from `scripts\verify.ps1`) hold check evidence.
- Vault notes link to task files and don't copy their status.

Rules:

- **Writer:** one active writer per task, named under Writer. It is the only one who edits code in the task worktree.
  Reviewers append under Review only.
- **Owner decisions** are copied verbatim, with date and source.
- **Checks** lists stamps only, newest first: verdict, tested identity, command and stamp path. A prose claim is not
  a check.
- **Observations** records anything checked without a stamp: a manual look, a client's own report. Each entry names
  a saved artifact. Observations never stand in for Checks.
- **Next action** is always one concrete step a new worker can start from cold.
- **DONE:** a worker cannot mark its own consequential task DONE. DONE needs a recorded review of the tested commit.

Status values: PROPOSED · READY · IN_PROGRESS · REVIEW · NEEDS_FIX · DONE · BLOCKED

## Template

```markdown
# <ID> — <title>

Status: PROPOSED
Writer: <client> / <requested model>, since <YYYY-MM-DD HH:MM Cairo>   (none when unassigned)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\<ID>   Branch: task/<ID>   Base: <full sha>
Resources: test-home | declared: config <path>, home <path>, mode <demo|real> (never inside the main checkout or its data)
Frontend checks: not needed (<reason>) | needed: npm ci in this worktree's web\, checked before merging

## Goal
<one or two sentences>

## Scope
Editable: <explicit paths>
Read only: <paths>
Out of scope: <items>

## Acceptance
- [ ] <criterion> — proved by: <verify.ps1 -CommandLine "..."> (or: observation, artifact <path>)

## Owner decisions
- <YYYY-MM-DD> "<verbatim>" — <source>

## Bookkeeping-only paths
This file<, plus explicitly listed paths>. Every other change needs a new stamp.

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
- <YYYY-MM-DD HH:MM> <writer>: <one line>

## Next action
<one exact step>
```
