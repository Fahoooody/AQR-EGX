# T-051 — Finance Bento component as a synthetic demo entry

Status: IN_PROGRESS
Writer: Claude Code / claude-opus-5-5, since 2026-11-07 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-051   Branch: task/T-051   Base: 40b7243a081e48933af162cbe8229d25283aa74f
Resources: test-home
Frontend checks: needed: npm ci in this worktree's web\, checked before merging

## Goal

Bring the owner's pasted `finance-bento.tsx` and `demo.tsx` into `web/` at the shadcn path, as a clearly synthetic demo entry outside the application build. No application screen, API, engine or data change.

## Scope

Editable: `web/src/components/ui/finance-bento.tsx` (new); `web/src/components/ui/finance-bento.test.tsx` (new); `web/src/demo/finance-bento/**` (new); `web/finance-bento-demo.html` (new, synthetic demo entry, not part of the application build); `web/vite.config.ts` and `web/tsconfig.json` (the `@/` alias the demo imports through); `docs/REUSE_AND_LICENCES.md` (record the source and the open licence question); `docs/tasks/T-051-*.md` (this file).
Read only: `AGENTS.md`, `docs/WORKER_RULES.md`, `docs/tasks/README.md`, `web/src/lit/**`, `src/egxlab/api/app.py` (CSP), the packet `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_finance_bento_direction_20261106_1417`.
Out of scope: any application screen or route; connecting real, ledger or report data; Tailwind, shadcn CLI or any new dependency; Lit Instrument Phase 2; backend, numerical or data changes; integration; push.

## Acceptance

- [ ] The component sits at `web/src/components/ui/finance-bento.tsx` and the demo imports it as `@/components/ui/finance-bento` — proved by: `verify.ps1 -CommandLine "npm --prefix web run typecheck"`.
- [ ] The application build still emits only the application entry; no bento code enters `web/dist` — proved by: `verify.ps1 -CommandLine "npm --prefix web run build"` and an observation of `web/dist`.
- [ ] The component mounts, escapes its title, honours `credit`, and clears itself on unmount — proved by: `verify.ps1 -CommandLine "npm --prefix web run test"`.
- [ ] Full frontend suite PASS — proved by: the same run.
- [ ] Demo renders at 1440, 1024 and 390 px with no document overflow and no console errors, and the page says it is synthetic — proved by: observation with saved artifacts.
- [ ] Licence confirmed by the owner before any integration — proved by: an Owner decisions entry. OPEN.

## Owner decisions

- 2026-11-07 "This chat is for the AQR Lab React UI. My next message is the full master prompt for the component I want you to integrate. Use it as written, and use any images I attach as the visual reference. The repo is at `C:\Users\mofah\Desktop\AQR-EGX`. Once you receive the prompt, follow the repo's task and worktree rules." — owner (chat). The next message carried the component and demo source. No images were attached.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## ID allocation census (before the branch was created)

| Source | Observed |
| --- | --- |
| Task records (`docs/tasks`) | Highest T-050; no T-047; no T-051 |
| Refs, local and `git ls-remote --heads origin` | Highest task/T-050; no T-047; no T-051 |
| `AQR-EGX-wt` folders | Highest T-050 and T-050-check; no T-047; no T-051 |
| Stamp folders `outputs\tasks` | Highest T-050; no T-047; no T-051 |
| `git log --all --grep` and path history for T-047 and T-051 | No commits |

**Choice: T-051.** T-047 stays open, as T-050's record left it.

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

- 2026-11-07 Claude Code / claude-opus-5-5: task created from clean base `40b7243`; no uncommitted changes to inherit.

## Next action

Add the component at `web/src/components/ui/finance-bento.tsx` and run the typecheck through verify.ps1.
