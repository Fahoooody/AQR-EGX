# Development tooling for Claude Code (2026-10-09)

Tools that help Claude Code work on this repository. They are not part of the lab: no trading agent, no change to the
investment architecture, no model call made by the application. Client: Claude Code 2.1.293 (desktop app, Windows
AMD64), with the plugins `ecc`, `superpowers` and `claude-code-setup` already installed by the owner (not changed).

## Configured in the repository

| Item | Where | Source and pin | Active when |
|---|---|---|---|
| Project instructions (concise constraints, commands, delegation policy) | `CLAUDE.md` | written for this project; simplicity rule condensed from DietrichGebert/ponytail@9cc65d03aa2da1db7121b912d03596409ee340b8 (MIT) | loaded at the start of each new Claude Code session in this folder |
| Skill `financial-boundary-verification` | `.claude/skills/financial-boundary-verification/SKILL.md` | written for this project (points to `docs/WORKER_RULES.md`, READINESS, DRs) | discovered at session start; loaded when relevant |
| Skill `checkpoint-handoff` | `.claude/skills/checkpoint-handoff/SKILL.md` | written for this project | explicit invocation only (`disable-model-invocation: true`) |
| Agent `egx-scout` | `.claude/agents/egx-scout.md` | adapted from "Codebase Onboarding Engineer", msitarzewski/agency-agents@f99f6aa910a442b0197b768ce0ea7751e35e2060 (MIT) | `model: haiku`; read-only |
| Agent `egx-implementer` | `.claude/agents/egx-implementer.md` | written for this project, simplicity rules from Ponytail (above) | `model: sonnet` |
| Agent `egx-reviewer` | `.claude/agents/egx-reviewer.md` | adapted from "Code Reviewer", msitarzewski/agency-agents@f99f6aa (MIT) | `model: opus` |

Notes:
- Project agents and skills are discovered when a session starts; a session that was already running when they were
  added may not list them until it is restarted. Defining an agent never changes the running lead's model; the lead's
  model is chosen in the client (model picker).
- Nothing is a hook, a global setting or an always-on audit. Whole-project audits run only when explicitly asked.
- Rollback: `git revert <the tooling commit>` or delete `CLAUDE.md`, `.claude/` and this file.

## Codebase Memory MCP (evaluated; installation pending the owner's confirmation)

- Source: https://github.com/DeusData/codebase-memory-mcp, release v0.11.0 (published 2026-09-15), read through the
  GitHub API without downloading anything.
- Windows asset: `codebase-memory-mcp-windows-amd64.zip`, 39,858,881 bytes, GitHub digest
  `sha256:6eb6beaf261b19e419766e78baf93cbc3cf1c6338cff8fb7c0234859f96d1685`; the release also publishes
  `checksums.txt`, Sigstore bundles and VirusTotal results.
- Plan once confirmed: download into `C:\Users\mofah\AppData\Local\egx-devtools\codebase-memory-mcp\v0.11.0\` (outside
  the repository and the application environment), verify the sha256 against both the GitHub digest and
  `checksums.txt`, add a project-scoped `.mcp.json` entry (no installer that edits other clients or global hooks),
  keep the index outside the repository, exclude `data/`, `web/node_modules/`, build output, archives and audit copies,
  and check a few known Python and TSX symbols. A new project MCP server starts only after a client restart and the
  owner's one-time approval of the project server.
- Graphify and Graft were not installed (they overlap; only one alternative would be tried, and only if this one hits
  a specific blocker).

## Usage measurement

Usage is read from existing telemetry only (the session transcript's per-message `usage` fields: model, input,
output, cache-write and cache-read tokens), with no extra model calls. Context size and subscription limits are shown
by the client (`/usage`, `/context`) and are recorded only when the owner reports them. No savings are claimed.
