# EGX Quant Lab: project instructions for Claude Code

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
- Python: `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe` (and `egxlab.exe`); tests from the repo root:
  `python -m pytest -q -p no:cacheprovider` (focused: add a path or `-k`). Frontend (`web/`): only if it changes.
- Line endings: `core.autocrlf=true`; compare committed evidence with `git cat-file -p HEAD:<path>`.
- Simplicity (adapted from Ponytail, MIT, DietrichGebert/ponytail@9cc65d0): reuse existing code before adding any;
  make the smallest complete change and finish every caller, test and fixture it touches; no speculative options.
  Never simplify away financial validation, transaction boundaries, causality, exact retries, provenance or a
  meaningful test.
- Bug fixes: reproduce first (a failing test), fix the shared code once, keep the regression.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; push normally, never force; no PR unless asked.

## Delegation (only when it pays; small tasks are done directly)
- Agents in `.claude/agents/`: `egx-scout` (Haiku, read-only discovery), `egx-implementer` (Sonnet, one bounded change
  with exact files), `egx-reviewer` (Opus, independent read-only review). One reviewer per consequential milestone; no
  persistent teams, recursive delegation or automatic improvement loops. Record each worker's model and usage.
- Skills in `.claude/skills/`: `financial-boundary-verification` (approval, ledger, replay, evidence changes) and
  `checkpoint-handoff` (closing a milestone). Whole-project audits run only when explicitly requested.

## Model routing (owner instruction, 2026-10-10; it adds to the rules above and removes none of them)
- **Opus:** the director, at medium effort ordinarily, higher only for one named hard problem. It does task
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
