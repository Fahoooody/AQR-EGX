# AQR-EGX: shared instructions for every coding agent

Local research and manual decision support for EGX equities. The lab never places orders or holds broker
credentials. Passing tests is software evidence only: it is not investment validation.

These rules apply to every client (Qoder, Claude Code, Codex, Antigravity, WorkBuddy and others). Client-specific
settings stay in that client's own files (`CLAUDE.md`, `.claude/` and so on) and never override this file.

## Start of every session

1. Find your task file: the one file matching `docs/tasks/<ID>-*.md`. No task file, no edits. Read Goal, Scope,
   Resources, Acceptance, Owner decisions and Next action.
2. Confirm you are in the task's own worktree, named in the task file:
   `git rev-parse --show-toplevel` and `git branch --show-current` (expected `task/<ID>`). The main checkout
   `C:\Users\mofah\Desktop\AQR-EGX` is the integration checkout. Task edits never happen there.
3. Check that you are the only active writer. The task file names the current writer. If someone else is named
   and has not handed over, stop and ask the owner.
4. Run `git status` and inspect every uncommitted change (`git diff`, untracked files) before editing. Decide
   whether to keep, finish or revert a partial change, and record that decision in the task file.
5. Read `docs/WORKER_RULES.md`, then only the decisions, code and evidence the task needs.

## Ownership and staging

- One active writer per worktree, whatever the client. Reviewers are read-only.
- Never reset, clean, stash, force-push or prune. Stage only explicit paths that belong to your task, never `git add
  -A` or a directory. A larger explicit staging set is allowed only when the task file lists every path and cites the
  owner decision that authorizes it (T-001's baselines: D2 and D3).
- At a handover, the outgoing writer commits or records its last state. The incoming writer inspects it again.
- Do not infer ownership from file names, timestamps or worker labels.

## Running checks: one command

Every check runs through `scripts\verify.ps1`, from the task worktree root, in exactly this form:

```
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task <ID> -CommandLine "python -m pytest tests/unit/<file>.py"
```

`pwsh` may replace `powershell`. Inside a PowerShell session you can also run
`& .\scripts\verify.ps1 -Task <ID> -CommandLine '...'`. `-CommandLine` is one string. Use `"double quotes"` inside it
only around a token containing spaces. The first token `python` means the shared interpreter
`C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe`.

Why it is mandatory:

- **The code under test.** The shared interpreter has an editable install pinned to the main checkout. A bare
  `python -m pytest` or `egxlab.exe` in a worktree tests the main checkout's code. `verify.ps1` sets
  `PYTHONPATH=<worktree>\src` and refuses to run unless `egxlab` and `egxlab.config.ROOT` resolve inside the worktree.
- **Data and config.** Moving `ROOT` to the worktree also moves the default config file and `data\` there, and a new
  worktree has neither. That means silent demo mode against an empty home. So `verify.ps1` always sets `EGXLAB_HOME`
  and `EGXLAB_CONFIG` explicitly:
  - `-Resources test-home` (the default): a fresh, empty home under the run folder, no config file, demo mode.
  - `-Resources declared -ConfigPath <file> -HomePath <dir> -ExpectMode real|demo`: only when the task file declares
    them. Both must exist. A path inside the main checkout, its `data\` folder or the collector output is refused;
    use a copy. If the resolved mode, home or config differs from what was declared, the verdict is INVALID_RESOURCES.
    This is how an unintended demo fallback is caught.
- **Stamps.** Each run writes a stamp outside the repository, under
  `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\<ID>\runs\`. Self-tests write to `...\<ID>\selftest\`.
  Link each stamp in the task file's Checks section.
- Do not run `uv run`, `uv sync` or `pip install`. Never use port 8799 or the owner's running app; use a test home
  and another port, for example 8801.
- Frontend: when a task needs frontend checks, run `npm ci` inside the task worktree's `web\` folder (D6), then run
  them through verify.ps1, for example `-CommandLine "npm --prefix web run test"`. Never link or copy another
  checkout's `node_modules`. Frontend changes are checked in the task worktree before merging.
- `scripts\windows_verify.ps1` installs packages and runs operational checks. Use it only when a task says so.

## What a stamp proves, and the file boundary

A stamp is valid only for the state it records. INVALID_* and REFUSED_* verdicts (including REFUSED_ENVIRONMENT, given when an
`EGXLAB_*` variable other than `EGXLAB_HOME` and `EGXLAB_CONFIG` is set in the calling shell) prove nothing about the code. `-AllowMain` is for the owner only.
Never report a check you did not run.

| Class | Paths in the worktree | Treatment |
| --- | --- | --- |
| Monitored inputs | all tracked and untracked changes; every ignored file not listed below (for example `config\egxlab.toml` or `config\launcher.local.env` if present) | SHA-256 before and after; any difference invalidates the run |
| Permitted generated | `__pycache__\`, `*.pyc`, `.pytest_cache\`, `web\node_modules\`, `web\dist\`, `web\.vitest\`, `*.egg-info\` | counted, not compared |
| Protected in the worktree | `data\`, `var\`, `backups\`, `secrets\`, `.env` | any change invalidates the run |
| Protected outside | `C:\Users\mofah\Desktop\AQR-EGX\data`, the collector output `...\outputs\egx_collection_v1` | refused as declared resources; summarised before and after; a change is reported as a warning, because the owner's app and scheduled collector also write there |

## Protections: what actually exists

- **No edit-blocking hook is configured in this repository for any client** (owner decision: it stays inactive during setup). `.claude/hooks/protect_paths.py` exists as a saved file
  only: `.claude/settings.json` does not register it, and it only recognises paths in the main checkout.
- The protections in force are these instructions, `verify.ps1`'s detection after a run, and review before
  integration. Detection does not prevent or undo a write.
- Protected boundaries, which apply everywhere:
  - read only: real data and ledgers, research homes (create a new one, never edit an old one), the owner's
    collector `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1` (read it only through
    `egxlab.staging.collector_bridge.snapshot`), its scheduled task, source budgets and cooldowns;
  - no live market requests, admissions, quarantine overrides or fabricated OHLC unless the task authorizes them;
  - independent audit and review folders are read only;
  - agents never run `egxlab staging ca-notice verify-transcript` or `revoke-verification` (DR-013A);
  - no spending, paid fallback, publication or account change.
- Evidence in `docs/evidence/` is append-only. `verify.ps1` reports violations.

## Changes

- Reuse existing code first. Make the smallest complete change and finish every caller, test and fixture it touches.
  Never simplify away financial validation, causality, provenance or a meaningful test.
- Bug fixes: reproduce with a failing test first, then fix and keep the regression.
- Money and quantities: `Decimal`. Datetimes: timezone-aware (Africa/Cairo sessions).
- Do not reformat or normalise line endings. `fixtures/**` is byte-exact.

## Commits

- Commit in small green steps on the task branch: `wip(<ID>): <what>`. The final commit is `<ID>: <what>`.
- Identity (D4): commit as `Fahd <mofahd2004@gmail.com>`, passed per commit:
  `git -c user.name="Fahd" -c user.email="mofahd2004@gmail.com" commit ...`.
  Every commit ends with the trailer `Worker: <client> / <requested model>`. Add `Co-Authored-By: Claude ...` only
  when Claude did the work.
- Bookkeeping commits change only the task file, or paths the task file lists as bookkeeping. Every other path,
  including scripts, dependencies, fixtures and evidence that tests read, needs a new stamp.
- No push without the owner's approval for that push (D5). Never force-push.

## Review and integration

- Consequential numerical, financial or data changes get a separate read-only review of a named commit by a
  different client or model. Record the reviewed commit, the findings and their disposition in the task file.
- Integration target: the branch checked out in the main checkout (today `claude/egx-quant-lab-build-xrej1s`).
  The owner integrates, or names the worker who does, in the task file.
- Before integration:
  - the main checkout is clean (`git status` empty);
  - the reviewed commit equals the last code-changing commit, which has a PASS stamp;
  - all changes are committed.
- After integration, run the task's acceptance checks once more on the integrated commit, in a detached check
  worktree: `git worktree add C:\Users\mofah\Desktop\AQR-EGX-wt\<ID>-check --detach <sha>`, then verify.ps1 with
  `-ExpectBranch DETACHED`.
- Then remove the task worktree, with `git worktree remove`, only after the owner agrees. Its branch stays.
- No merge strategy is mandated beyond this. T-001's procedure records its own.

## End of a session or interruption

Update the task file: Status, Checks and one exact Next action. Commit, or name every uncommitted path.
Update Obsidian only at milestones, with links to the task file and stamps, and never copy raw logs into the vault.

Project memory: `C:\Users\mofah\Documents\ChatGPT\AQR\knowledge\AQR-Lab\1 Start Here\AI Agent Guide.md`. Read only
the notes the task needs. Repository source and task files define what to execute; the vault holds dated owner
intent and summaries.
