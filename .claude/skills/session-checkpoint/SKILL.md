---
name: session-checkpoint
description: Use when pausing a session mid-milestone (effortless Full handoff, a usage limit, a context reset) - appends a short dated checkpoint to the authoritative handoff. Never commits, pushes or edits other docs; closing a milestone uses checkpoint-handoff instead.
---

# Session checkpoint (EGX Quant Lab)

The authoritative handoff is `docs/handoff/CLAUDE_CONTINUATION_HANDOFF.md`. Never write a separate `HANDOFF.md`.

1. Read `git status --short`, `git branch --show-current` and `git rev-parse --short HEAD`. Change nothing in git.
2. Append one section at the end of the handoff, headed `## Session checkpoint YYYY-MM-DD HH:MM (not a milestone close)`:
   - Branch, HEAD, uncommitted and untracked paths (all of them, including pilot work such as `web/src/simple/`).
   - Task and its constraints still in force: protected paths, financial boundaries, owner approvals, the effort
     rule (Effortless Auto ON, existing lead review and worker routing) if the work touches statistics, point-in-time, ledger, execution, risk, admission
     or security.
   - Checks run with exact results and commands; checks not run.
   - Unresolved findings, each with its ID, status (open / resolved in `<commit>`) and evidence path.
   - Evidence and log paths produced this session.
   - Next action: one runnable step. Mark anything that needs the owner.
3. Label claims: **verified** (you ran or read it this session), **reported** (from a worker, log or earlier doc),
   **proposed** (not done). Never present a planned or untested step as done.
4. Exact numbers, paths, errors and IDs; no prices, real records or secrets. Do not rewrite earlier sections.
