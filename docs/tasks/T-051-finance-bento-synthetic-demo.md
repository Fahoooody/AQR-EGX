# T-051 — Finance Bento component as a synthetic demo entry

Status: DONE (integrated locally at ef669d3 on the owner's instruction; post-integration acceptance PASS there; not pushed; demo entry only, outside the application build)
Writer: none (closed 2026-11-07; was Claude Code / claude-opus-5-5, also the owner-named integrator)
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

- [x] The component sits at `web/src/components/ui/finance-bento.tsx` and the demo imports it as `@/components/ui/finance-bento` — proved by: `verify.ps1 -CommandLine "npm --prefix web run typecheck"`.
- [x] The application build still emits only the application entry; no bento code enters `web/dist` — proved by: `verify.ps1 -CommandLine "npm --prefix web run build"` and an observation of `web/dist`.
- [x] The component mounts, escapes its title, honours `credit`, and clears itself on unmount — proved by: `verify.ps1 -CommandLine "npm --prefix web run test"`.
- [x] Full frontend suite PASS — proved by: the same run.
- [x] Demo renders at 1440, 1024 and 390 px with no document overflow and no console errors, and the page says it is synthetic — proved by: observation with saved artifacts.
- [x] Licence confirmed by the owner before any integration — proved by: the 2026-11-07 "Confirm it's MIT" entry under Owner decisions.

## Deviations from the pasted source

| File | Change | Why |
| --- | --- | --- |
| `finance-bento.tsx` | `// @ts-nocheck` moved above `"use client"` | As pasted, TypeScript ignored it: 165 strict-mode errors, because the pragma must precede the first statement |
| `finance-bento.tsx` | `FinanceBento` parameter typed `FinanceBentoProps` | Without it callers get an inferred type that requires `avatar` and `style` |
| `demo.tsx` | Tailwind classes replaced by inline styles | Tailwind is not in this repository and is out of scope. The `sm:` padding step is dropped |
| `demo.tsx` | Subtitle says "Synthetic demo data, not AQR records" | `docs/WORKER_RULES.md` rule 4 |
| `demo.tsx` | `AVATAR` and `avatarAlt` left out | A third party's photo of a real person; the prop is optional, and a hand-retyped base64 blob could not be verified |

Kept as pasted: the remaining component code, the credit badge, and the demo's Google Fonts link (the dev server has no CSP, and the application's CSP would block it).

## Limits for any use beyond this demo

- Licence: MIT on the owner's confirmation; no agent saw a licence file. See `docs/REUSE_AND_LICENCES.md`.
- Hard-coded figures that ignore `data`: `+$3,240` (stays in dollars in EUR mode, observed), `↑ 2.4%`, `↑ 1.8%`, `2 active`, `Target 60/40`, the tooltip year `2026`, free cash as 42% of fiat, runway at 2,100 a month, and a fixed 0.92 EUR rate. These break rule 10 (numbers belong to software) on any real screen.
- `data` strings such as payment and goal names reach `innerHTML` unescaped; only title, subtitle and avatar are escaped. Safe for the constants here, unsafe for stored text.
- The accepted Lit Instrument direction rejects a currency switch and colour by asset class, and the lab has no crypto. This component does not fit a real screen without a redesign.
- Geist does not load under the application's CSP (`font-src 'self'`); text falls back to system fonts.

## Owner decisions

- 2026-11-07 "Yes, integrate it" — owner (chat), answering "Integrate the Finance Bento demo into the main branch?". Names Claude Code / claude-opus-5-5 as integrator for a local merge into `claude/egx-quant-lab-build-xrej1s`. Push is not included.

- 2026-11-07 "Confirm it's MIT" — owner (chat), answering "Is the Finance Bento source licensed for this repo?". This confirms the licence only; it does not authorise integration or push.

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
| 2026-11-07 09:37 | PASS, 596 tests | merge `ef669d3`, detached T-051-check, clean | `npm --prefix web run test` | `20261107T093724883Z_746b4a_ef669d3f` |
| 2026-11-07 09:37 | PASS | merge `ef669d3`, detached T-051-check, clean | `npm --prefix web run build` | `20261107T093709622Z_2345d4_ef669d3f` |
| 2026-11-07 09:36 | PASS | merge `ef669d3`, detached T-051-check, clean | `npm --prefix web run typecheck` | `20261107T093655927Z_94dd0a_ef669d3f` |
| 2026-11-07 09:34 | PASS | `cd9350a` (docs-only change since `b31532c`), clean | `npm --prefix web run test` | `20261107T093408766Z_4d4438_cd9350ab` |
| 2026-11-07 08:57 | PASS, 596 tests | `b31532c`, clean | `npm --prefix web run test` | `20261107T085740804Z_22c7bd_b31532c0` |
| 2026-11-07 08:57 | PASS | `b31532c`, clean | `npm --prefix web run build` | `20261107T085727619Z_176f0b_b31532c0` |
| 2026-11-07 08:57 | PASS | `b31532c`, clean | `npm --prefix web run typecheck` | `20261107T085713547Z_003562_b31532c0` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-07 10:58 Cairo | `web/dist` after the stamped build: `index.html` is the only HTML file, and no bundle contains `fpb-c` or `vasnev`. | Claude Code / claude-opus-5-5 | none (command output in the session) |
| 2026-11-07 10:50 Cairo | Vite dev server, port 8801, on the source committed as `b31532c`; server stopped afterwards. 1440 in the browser pane, settled: all nine cards, Stocks fills and Goals ticks drawn. No overflow at 1440 (scrollWidth 1425 inside 1440), 1024 (1009 of 1009) and 390 (390 of 390); no clipped card at 1024 or 390; no console error. All, EUR, 1M and 3M each updated the figures, and exposed `+$3,240` unchanged in EUR. At 390, `SOL 12%` runs slightly past its bar, inside the card. | Claude Code / claude-opus-5-5 | `outputs\tasks\T-051\observations` (`demo-1440.png`, `demo-1024.png`, `demo-390-top.jpg`, `demo-390-middle.jpg`, `demo-390-lower.jpg`) |
| 2026-11-07 10:50 Cairo | Limits of those renders. The pane stopped advancing CSS transitions at emulated sizes: cards read opacity 0 after 22 s while timers ran, so this was not measured as app behaviour. The 390 shots therefore inject a test-only style that disables transitions. `demo-1024.png` and `demo-1440.png` are headless Edge captures frozen mid-animation by virtual time, so they prove layout only. Paint cost, screen reader, keyboard sweep, contrast and other browsers were not checked. The page was not served under the application's CSP. | Claude Code / claude-opus-5-5 | same folder |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-07 Claude Code / claude-opus-5-5 (owner-named integrator): merged at `ef669d3` (parents `40b7243`, `fd2c91c`), no conflict; the integration checkout was clean at `40b7243`, T-051's own base, and `cd9350a` is the last change outside this file, stamped PASS. Acceptance in detached T-051-check: typecheck, build and test PASS; `web/dist` again holds only `index.html` and no bento code. No separate review: the change is a demo entry with no numerical, financial, data or application-screen effect, so the AGENTS.md review rule for consequential changes does not apply. Closed DONE. Not pushed; branches and worktrees kept.

- 2026-11-07 Claude Code / claude-opus-5-5: recorded the owner's MIT confirmation in this file and `docs/REUSE_AND_LICENCES.md` at `cd9350a`; test re-stamped PASS there. Not integrated, not pushed.

- 2026-11-07 Claude Code / claude-opus-5-5: component, demo, alias and reuse record committed at `b31532c`; typecheck, build and test PASS there. No separate review was run: demo-only, no numerical or financial change. Not integrated, not pushed.
- 2026-11-07 Claude Code / claude-opus-5-5: task created from clean base `40b7243`; no uncommitted changes to inherit.

## Next action

None for this task. Owner: any push, and whether worktrees T-051 and T-051-check are removed. Any use on a real screen needs its own task (see Limits).
