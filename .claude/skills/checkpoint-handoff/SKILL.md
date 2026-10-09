---
name: checkpoint-handoff
description: Use when closing or pausing an EGX lab milestone - recording exact test counts, updating READINESS, the implementation log and the handoff, scanning staged files and committing. Not for routine edits.
disable-model-invocation: true
---

# Checkpoint and handoff (EGX Quant Lab)

1. **State:** `git status --short`, HEAD versus upstream, untracked files (leave `web/.vitest/` alone). Never reset,
   clean, stash or force-push.
2. **Counts:** quote exact results from the run you made (JUnit-recounted for the full suite: collected, passed,
   failed, errors, skipped with reasons, interpreter version). A background run counts only once its result is read.
   Say what was not run (e.g. frontend checks when `web/` did not change).
3. **Docs** (edit the touched rows/sections only):
   - `docs/READINESS.md`: status vocabulary TESTED / IMPLEMENTED / DISABLED / BLOCKED / PENDING; software readiness
     kept apart from investment validation (NOT VALIDATED).
   - `docs/IMPLEMENTATION_LOG.md`: append one dated entry: start checkpoint, what changed, failing-before evidence,
     reviewer findings and dispositions, worker/reviewer models and harness-reported usage, a verification block.
   - `docs/handoff/CLAUDE_CONTINUATION_HANDOFF.md`: current state, latest verification, open items, next milestone.
   - Evidence under `docs/evidence/<milestone>/`: counts, identifiers and hashes only, never prices or real records.
4. **Scan staged files:** no database, raw, CSV or archive files; no credentials or tokens; no price-like keys in
   evidence JSON; no unrelated changes; `git diff --cached --check`.
5. **Commit and push:** separate commits for tool setup and functional work; end the message with
   `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; push normally to the existing branch.
6. **If interrupted:** write a short checkpoint (completed steps, pending steps, last test status) to the handoff
   before stopping; do not claim completion of anything unverified.
