# EGX Quant Lab: project instructions for Claude Code

@AGENTS.md

The shared, tool-neutral rules are in `AGENTS.md` (imported above); they win for workflow, commands, commits and
integration. This file adds only Claude Code specifics.

Local research and decision support for EGX equities. Recommendations only: the owner invests manually; the lab never
places orders or holds broker credentials. Investment validation is NOT VALIDATED; passing synthetic tests is not an
investment edge.

## Start here (read only what the task needs)
- State now: `docs/handoff/CLAUDE_CONTINUATION_HANDOFF.md`; status per capability: `docs/READINESS.md`.
- Rules every change must keep: `docs/WORKER_RULES.md` (point-in-time, identity, fixtures, execution, unknown rules block).
- Decisions: `docs/decisions/DR-*.md` (DR-009: continuous portfolio replay). Work log: `docs/IMPLEMENTATION_LOG.md`.

## Constraints that never relax
- Fees: `owner-flat-egp2` (EGP 2 per executed order ID, OWNER_MODEL, results "after modeled fees"); not a verified
  all-in fee.
- Protected: real data, holdings, ledgers, research homes (create a new one, never edit an old one), the owner's
  collector (`...\outputs\egx_collection_v1`, read only via `egxlab.staging.collector_bridge.snapshot`), its scheduled
  task and provider budgets. No live market requests unless the owner asks. Admission gates and ABSTAIN stay.
- Evidence is append-only: corrections and new determinations append or version; never rewrite history or old evidence.
- Independent audit and review folders are read only: copy anything you need to run into a scratch folder.

## Working
- Checks: only through `scripts\verify.ps1`, in the exact form shown in `AGENTS.md` ("Running checks: one command").
  Never run bare `python -m pytest` or `egxlab.exe` in a task worktree: the shared interpreter
  `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe` is verify.ps1's `-Python` default and imports the main
  checkout without its override. Frontend (`web/`): only if it changes, after `npm ci` in the task worktree.
- Line endings: `core.autocrlf=true`; compare committed evidence with `git cat-file -p HEAD:<path>`.
- Simplicity (adapted from Ponytail, MIT, DietrichGebert/ponytail@9cc65d0): reuse existing code before adding any;
  make the smallest complete change and finish every caller, test and fixture it touches; no speculative options.
  Never simplify away financial validation, transaction boundaries, causality, exact retries, provenance or a
  meaningful test.
- Bug fixes: reproduce first (a failing test), fix the shared code once, keep the regression.
- Commits Claude makes add `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` after the `Worker:` trailer.
  Identity, message form and push rule: `AGENTS.md` (no push without the owner's approval). No PR unless asked.

## Delegation (only when it pays; small tasks are done directly)
- Agents in `.claude/agents/`: `egx-scout` (Haiku, read-only discovery), `egx-implementer` (Sonnet, one bounded change
  with exact files), `egx-reviewer` (Opus, independent read-only review). One reviewer per consequential milestone; no
  persistent teams, recursive delegation or automatic improvement loops. Record each worker's model and usage.
- Skills in `.claude/skills/`: `financial-boundary-verification` (approval, ledger, replay, evidence changes) and
  `checkpoint-handoff` (closing a milestone). Whole-project audits run only when explicitly requested.

## Model routing (owner instruction, 2026-10-10; it adds to the rules above and removes none of them)
- **Opus:** the director, at **medium effort only** (owner, 2026-10-17): never raised to high or above automatically
  (see "Dev tooling"). It does task
  decomposition, architecture decisions, difficult debugging, statistical validity and financial safeguards, and it
  examines consequential changes and unresolved findings, without repeating completed investigations.
- **Sonnet:** most implementation, ordinary debugging, tests and documentation (`egx-implementer`). A separate Sonnet
  reviewer (`egx-code-reviewer`) reviews substantial changes when needed. `egx-reviewer` (Opus) is kept for
  financial, statistical and leakage boundaries.
- **Haiku:** bounded file discovery, metadata extraction, log summaries and mechanical documentation (`egx-scout`).
  Never the only check of financial or statistical logic.
- **Setting the model:** every Agent call sets `model` explicitly (or names one of these agents); no routine worker,
  explorer included, inherits Opus. Record the requested model, and the effective one where the client reports it;
  never claim a delegation that did not happen.
- **Workers:** normally one implementation worker. A second is added only for an independent task or a justified
  review. No nested delegation. Each worker gets a precise task, file paths, acceptance criteria and a short context
  summary. It saves detailed evidence to files and returns a concise result.
- **Checks:** focused checks after each change, and the required broad checks once at milestone completion. Repeat a
  check only for a change, a failure or an open concern. Respect the existing auto-continue limit: never enable paid
  extra usage or raise continuation settings.
- **Usage limit:** if one interrupts work, leave a short checkpoint (branch, commit, uncommitted changes, active
  processes, completed checks, open findings, exact next action). Never start a polling or waiting process for the
  reset; resume from the checkpoint at the next permitted continuation.

## Dev tooling (owner instruction, 2026-10-16; record and rollback in the vault note `Dev tooling`)
- **Effort (effortless plugin, Haiku judge).** Owner preference (2026-10-17, superseding the 2026-10-16 rules): the
  Opus lead runs at **medium only**, never raised to high or above automatically. Effortless options pin
  `effortFloor=medium` and `effortCeiling=medium` (Auto's picks are clamped to that range, `register.tsx` L4131), so
  Auto may stay on; if the ceiling is ever found above medium, keep Auto off and the lead at `/effort medium`. A level
  the owner names in a prompt is the owner's choice and is not automatic. Sonnet: bounded implementation and suitable
  technical work. Haiku: simple inventory, searches and documentation. Automatic model switching stays **off**
  (`modelAuto=off`); never enable it, Jev or helper effort. Review requirements are unchanged: the lead's own review
  of consequential changes and the independent `egx-reviewer` review per milestone.
- **Compaction and handoff.** Compaction uses the session model (`compactWith=session`) so the instructions below
  apply. effortless Full handoff runs `session-checkpoint`; `docs/handoff/CLAUDE_CONTINUATION_HANDOFF.md` stays the
  only handoff (no root `HANDOFF.md`).
- **Concise replies.** Routine updates and worker summaries follow the rules of `.claude/skills/caveman` in plain,
  readable English (articles allowed), with its exceptions. Code, errors, numbers, units, negations, citations and
  uncertainty stay exact. Financial explanations, audit evidence, docs, commits and handoffs keep full detail.
- **Code graph (Graphify, local, optional).** `graphify query|explain|path` from the repo root reads `graphify-out/`
  (not committed). It is a navigation aid, never evidence. Required: (1) any complete caller or impact analysis uses
  normal source search (Grep), because the graph misses module-alias calls (`B._open_nowrite`: 0 of 3 test callers)
  and can merge same-named symbols (class `Snapshot` and function `snapshot` in `collector_bridge.py` became one node);
  (2) before a consequential edit, read the actual source; (3) use normal search instead whenever the index is stale
  (HEAD or working-tree hashes differ from its manifest). Rebuild only with `graphify extract . --code-only`; never
  `install`, `hook`, `label`, `add` or `cluster-only`.
- **Development memory.** Obsidian is the primary project-memory navigator (owner decision, 2026-10-18).
  Read `C:\Users\mofah\Documents\ChatGPT\AQR\knowledge\AQR-Lab\1 Start Here\AI Agent Guide.md`,
  then `2 Current Work\Current Status.md`, `2 Current Work\Active Work and Next Steps.md` and only task-relevant notes.
  Inspect original code and dated evidence before consequential changes; distinguish verified, reported and proposed.
  Save meaningful outcomes, owner decisions, checks, limitations and next steps back to the relevant vault note;
  update its current summary and link the exact handoff/evidence. Do not reread the whole vault or archive.
  Hindsight automatic recall/retention is retired; historical memories are preserved in the vault, not current authority.
  Do not bulk-import raw records, credentials, datasets or code copies. Repository evidence wins over summaries.

## Compact instructions
Keep: the active task and the owner's instructions verbatim; constraints in force (protected paths, financial
boundaries, approvals, the effort rule); branch, HEAD and every uncommitted or untracked path; unresolved findings with
ID, status and evidence path; exact commands, test counts and errors; worker models. Mark each claim verified,
reported or proposed.

## Rules saved by Reflect

- Continue working until I tell you to stop, even after the tasks are finished (saved Dec 2, 2026)
- Track all work in docs/tasks/T-*.md and verify every phase through scripts\verify.ps1 in clean task worktrees, pausing for approval before deleting old worktrees, force-pushing, or running paid/quota-limited API calls (saved Dec 2, 2026)
