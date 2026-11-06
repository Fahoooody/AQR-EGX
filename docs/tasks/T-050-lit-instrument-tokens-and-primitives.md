# T-050 — Lit Instrument: scoped token layer and primitives behind a switch

Status: REVIEW (implementation, focused and full checks complete; separate review not yet done, so not DONE and not integrated)
Writer: Claude Code / claude-opus-5-5, since 2026-11-06 21:27 Cairo   (sole active writer; no handover pending)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-050   Branch: task/T-050   Base: 2ecfcf10f8366e6c503df0762f87285ac9081a07
Resources: test-home
Frontend checks: needed: npm ci in this worktree's web\, checked before merging

## Goal

Phase 1 of the accepted Lit Instrument direction: a token layer scoped to `[data-look="lit"]` and typed presentation primitives, off by default, with no data, API or engine change. With the switch off the application must render exactly as it does today.

## Scope

Editable: `web/src/lit/**` (new); `web/lit-demo.html` (new, synthetic demo entry, not part of the application build); `web/src/main.tsx` (read the switch, import the stylesheet); `docs/tasks/T-050-*.md` (this file).
Read only: `web/src/ui.tsx`, `web/src/lib.ts`, `web/src/styles.css`, `web/src/terminal/terminal.css`, `web/src/simple/simple.css`, `AGENTS.md`, `docs/WORKER_RULES.md`, `docs/tasks/README.md`, the packet `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_finance_bento_direction_20261106_1417`.
Out of scope: migrating any screen (Phases 2 to 5); the ribbon and timeline charts, which belong to the screens that define their data (Phases 2 and 3); `web/src/schemas.ts`, `web/src/terminal/panels/ml.tsx`, `web/src/terminal/terminal.css`, `web/src/pages/Research.tsx` and every other T-049 path; news work (T-037, Qoder); T-048; backend, numerical or data changes; new dependencies; a light version of the look; integration; push.

## Acceptance

- [x] With no stored choice and no URL parameter the look is off and `data-look` is absent — proved by: `verify.ps1 -CommandLine "npm --prefix web run test"`.
- [x] Every rule in `lit.css` is inert when the switch is off, and every re-pointing rule yields to an explicit light theme — proved by: the same run (static scope test).
- [x] A Figure with no basis or no period fails typecheck — proved by: `@ts-expect-error` lines under `npm --prefix web run typecheck`.
- [x] Absent values never render as zero, in Figure, ScrubChart and PillBars; a recorded zero prints as zero — proved by: the test run.
- [x] Token text pairs meet AA by computed ratio — proved by: the test run.
- [x] Charts are readable without hovering, and operable by keyboard — proved by: the test run.
- [x] Full frontend suite, typecheck and build PASS — proved by: verify.ps1 stamps.
- [x] Demo page renders at 1440, 1024 and 390 px with no document overflow and no console errors — proved by: observation with saved artifacts.
- [ ] Separate read-only review of the final code commit — proved by: Review section.

## Owner decisions

- 2026-11-06 "Start Phase 1" — owner (chat, Claude Code session).
- 2026-11-06 "Accept direction" — owner (chat), on the Lit Instrument direction.
- 2026-11-06 "Accept all three" — owner (chat), on: withhold annualised figures below 120 sessions; keep "before costs" as a labelled arithmetic add-back in the inspection block; new pages dark only, the terminal keeps its light theme for now.
- Prior, still binding: 2026-11-06 "No application-source edits, integration, push, purchases or changes to active workers' assignments." — owner assignment (chat). Phase 1 lifts application-source edits for this task's scope only; the rest stands.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## ID allocation census (before the branch was created)

| Source | Observed |
| --- | --- |
| Task records in every ref | Highest T-049; T-047 absent; no T-05x |
| Refs, local and `git ls-remote --heads origin` | Highest task/T-049; no T-047; no T-05x |
| Registered worktrees and `AQR-EGX-wt` folders | Highest T-049; no T-047; no T-05x |
| Stamp folders `outputs\tasks` | Highest T-049; no T-047; no T-05x |
| `git log --all --grep` for T-047 and T-05x | No commits |
| Worktree records mentioning T-050 | Only T-049's census line, which says it has no ref |

**Choice: T-050.** T-047 stays open: T-049's record says T-048's writer left it deliberately for in-flight engine and news work. This record does not claim that any skipped number is reserved.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-06 21:48 | PASS, 33 files / 544 tests | `c532a22`, clean | `npm --prefix web run test` | `20261106T214807946Z_d4949d_c532a225` |
| 2026-11-06 21:47 | PASS | `c532a22`, clean | `npm --prefix web run build` | `20261106T214749382Z_c7128c_c532a225` |
| 2026-11-06 21:47 | PASS | `c532a22`, clean | `npm --prefix web run typecheck` | `20261106T214731993Z_5f1306_c532a225` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-06 23:45 Cairo | Demo page in headless Edge at 1440, 1024 and 390: no document overflow, no console errors. Four bars share one plot top at 390 (1887). | Claude Code / claude-opus-5-5 | `outputs	asksT-050observationsdemo-*.png`, `bars-390.png` |
| 2026-11-06 23:45 Cairo | Built app on an isolated demo home, port 8801, server stopped afterwards. Off: `data-look` null and pink accent unchanged by eye. On: terminal re-coloured, layout and values unchanged by eye, at 1440 and 390. | Claude Code / claude-opus-5-5 | `outputs	asksT-050observationspp-off-1440.png`, `app-lit-1440.png`, `app-lit-390.png` |
| 2026-11-06 | Not checked: other destinations and Simple View with the look on; contrast on real gradient pixels for these components (token pairs only, against flat bases); screen reader, real touch, other browsers. | Claude Code / claude-opus-5-5 | none |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-06 23:50 Claude Code / claude-opus-5-5: rendering found leaked global table and details styles, wrapped row dates, and a wrapped label that broke the shared bar baseline at 390; the terminal accent put lime on price lines. All fixed before c532a22. Ribbon and timeline left to Phases 2 and 3 as scoped.
- 2026-11-06 21:27 Claude Code / claude-opus-5-5: task created from clean base; no uncommitted changes to inherit. Commit ab01f45 is empty because of a shell quoting error; the next commit holds the record.

## Next action

Owner names a separate read-only reviewer for commit c532a22, or decides that this presentation-only change needs none. Phase 2 starts only after T-049 integrates.
