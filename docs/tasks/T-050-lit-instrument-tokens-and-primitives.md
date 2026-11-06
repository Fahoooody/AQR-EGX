# T-050 — Lit Instrument: scoped token layer and primitives behind a switch

Status: REVIEW (implementation and checks complete; separate review of d0fe62c recorded, no open blocker or major; on hold until T-049 integrates, by owner decision; not DONE and not integrated)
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

- [x] With no stored choice and no URL parameter the look is off and `data-look` is absent — proved by: `verify.ps1 -CommandLine "npm --prefix web run test"`, stamp `20261106T220716711Z_35d3c7_d0fe62ca`.
- [x] Every rule in `lit.css` is inert when the switch is off, and every re-pointing rule yields to an explicit light theme — proved by: the same run (static scope test).
- [x] A Figure with no basis or no period fails typecheck — proved by: `@ts-expect-error` lines under `npm --prefix web run typecheck`.
- [x] Absent values never render as zero, in Figure, ScrubChart and PillBars; a recorded zero prints as zero — proved by: the test run.
- [x] Token text pairs meet AA by computed ratio — proved by: the test run.
- [x] Charts are readable without hovering, and operable by keyboard — proved by: the test run.
- [x] Full frontend suite, typecheck and build PASS — proved by: verify.ps1 stamps.
- [x] Demo page renders at 1440, 1024 and 390 px with no document overflow and no console errors — proved by: observation with saved artifacts.
- [ ] Separate read-only review of the final code commit — proved by: Review section.

## Owner decisions

- 2026-11-07 "Wait for T-049" — owner (chat), on merging T-050: merge only after T-049 integrates.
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
| 2026-11-06 22:07 | PASS, 571 tests | `d0fe62c`, clean | `npm --prefix web run test` | `20261106T220716711Z_35d3c7_d0fe62ca` |
| 2026-11-06 22:06 | PASS | `d0fe62c`, clean | `npm --prefix web run build` | `20261106T220644738Z_01a30b_d0fe62ca` |
| 2026-11-06 22:06 | PASS | `d0fe62c`, clean | `npm --prefix web run typecheck` | `20261106T220612030Z_50c11d_d0fe62ca` |
| 2026-11-06 22:01 | PASS, 568 tests | `44ed229`, clean | `npm --prefix web run test` | `20261106T220142971Z_1868f6_44ed2292` |
| 2026-11-06 22:01 | PASS | `44ed229`, clean | `npm --prefix web run build` | `20261106T220120798Z_e6d975_44ed2292` |
| 2026-11-06 22:00 | PASS | `44ed229`, clean | `npm --prefix web run typecheck` | `20261106T220049315Z_73c83b_44ed2292` |
| 2026-11-06 21:48 | PASS, 33 files / 544 tests | `c532a22`, clean | `npm --prefix web run test` | `20261106T214807946Z_d4949d_c532a225` |
| 2026-11-06 21:47 | PASS | `c532a22`, clean | `npm --prefix web run build` | `20261106T214749382Z_c7128c_c532a225` |
| 2026-11-06 21:47 | PASS | `c532a22`, clean | `npm --prefix web run typecheck` | `20261106T214731993Z_5f1306_c532a225` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-07 00:00 Cairo | Demo page in headless Edge at 1440, 1024 and 390 on the 44ed229 source: no document overflow. With `data-theme` removed, `--bg` falls back to the existing value. d0fe62c moves a recorded zero bar by 1 px and was not re-rendered. | Claude Code / claude-opus-5-5 | `outputs\tasks\T-050\observations\demo-1440.png`, `demo-1024.png`, `demo-390.png` |
| 2026-11-06 23:45 Cairo | Demo page at 390, before the review fixes: four bars share one plot top (1887), no console errors. | Claude Code / claude-opus-5-5 | `outputs\tasks\T-050\observations\bars-390.png` |
| 2026-11-06 23:45 Cairo | Built app on an isolated demo home, port 8801, server stopped afterwards, at c532a22 source. Off: `data-look` null and pink accent unchanged by eye. On: terminal re-coloured, layout and values unchanged by eye, at 1440 and 390. Not re-rendered after the theme gate changed; the terminal always sets an explicit theme, so the gate change should not affect it. | Claude Code / claude-opus-5-5 | `outputs\tasks\T-050\observations\app-off-1440.png`, `app-lit-1440.png`, `app-lit-390.png` |
| 2026-11-06 | Not checked: other destinations and Simple View with the look on; contrast on real gradient pixels for these components (token pairs only, against flat bases); screen reader, real touch, other browsers. | Claude Code / claude-opus-5-5 | none |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `d0fe62c` (diff from 44ed229) | Claude Code subagent / Sonnet 5.5, read-only | No functional finding. One cosmetic: with all values at or below zero, a recorded zero mark sits 1 px above the plot box | Accepted, left open |
| `44ed229` (diff from c532a22) | Claude Code subagent / Sonnet 5.5, read-only | No blocker or major; all repairs held. Minors: absent gauge value drew an empty ring; recorded zero bar sat 2 px above the line; scope test ignored non-variable rules; a value under half a tick lights nothing; ticks count not validated; first paint has no theme for one frame | First three fixed in d0fe62c. Others accepted: the centre text carries small values, and the base theme already behaves this way on first paint |
| `c532a22` | Claude Code subagent / Sonnet 5.5, read-only | 2 major: requirement mark vanished for 0.95, 0.99, 0.75, 0.55, 0.51; System theme with OS light mixed JS-light with CSS-dark. 11 minor | Both majors fixed in 44ed229, with failing tests first. Minors fixed there: tick share bias, impossible inputs, centre text inside role img, printed scale, near-zero bar sign, sparse holes, undefined Figure value, Alt+Left, scope test holes. Accepted: empty strings pass the Figure types; `role="alert"` kept on Notice to match the existing `Note`; primitives are dark only, so Phase 2 must give them a dark container |

Limits: reviewers read code and ran only arithmetic, and did not run tests or render. All three are one model from the same vendor as the writer's client, not a different client.

Design consequence of the fix: with the System theme the look re-points nothing, even when the operating system is dark. Only an explicit dark theme takes the look.

## Log (newest first)

- 2026-11-07 00:15 Claude Code / claude-opus-5-5: Sonnet review of c532a22 found 2 major and 11 minor; repaired in 44ed229 and d0fe62c with failing tests first, each re-stamped and re-checked. Artifact paths in Observations repaired.
- 2026-11-06 23:50 Claude Code / claude-opus-5-5: rendering found leaked global table and details styles, wrapped row dates, and a wrapped label that broke the shared bar baseline at 390; the terminal accent put lime on price lines. All fixed before c532a22. Ribbon and timeline left to Phases 2 and 3 as scoped.
- 2026-11-06 21:27 Claude Code / claude-opus-5-5: task created from clean base; no uncommitted changes to inherit. Commit ab01f45 is empty because of a shell quoting error; the next commit holds the record.

## Next action

When T-049 has integrated, the owner gives the go-ahead and names the integrator; then merge task/T-050 into the integration branch and run the post-integration check in a detached worktree. Do not merge before that. Phase 2 also waits for T-049.
