# T-050 — Lit Instrument: scoped token layer and primitives behind a switch

Status: DONE (integrated locally at c4c36ef on the owner's integrator assignment; post-integration acceptance PASS there; not pushed; the look stays off by default; Phase 2 not started)
Writer: none (closed 2026-11-07; was Claude Code / claude-opus-5-5, also the owner-named integrator)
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
- [x] Separate read-only review of the final code commit — proved by: Review section. Reconciled 2026-11-07 against the reviewers' own logs: `d0fe62c` was reviewed as a diff from `44ed229`, and with the two earlier rows the reviews cover the whole range `2ecfcf1..d0fe62c` with no gap. Sonnet 5.5 is a different model from the writer (Opus 5.5), which meets the AGENTS.md rule "a different client or model"; it is not a different client.

## Owner decisions

- 2026-11-07 "I name you as integrator for T-050 and authorize its local integration now that T-049 is integrated. I also authorize bringing in the T-046 review record afterward as a separate local bookkeeping change. Both operations are local only. Keep all branches and worktrees. Phase 2 is outside this assignment." — owner (chat).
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
| 2026-11-07 08:19 | PASS, 35 files / 592 tests | merge `c4c36ef`, detached T-050-check, clean | `npm --prefix web run test` | `20261107T081937581Z_42624e_c4c36eff` |
| 2026-11-07 08:19 | PASS | merge `c4c36ef`, detached T-050-check, clean | `npm --prefix web run build` | `20261107T081915241Z_5d5827_c4c36eff` |
| 2026-11-07 08:18 | PASS | merge `c4c36ef`, detached T-050-check, clean | `npm --prefix web run typecheck` | `20261107T081853005Z_fb41e9_c4c36eff` |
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
| 2026-11-07 10:25 Cairo | Integrated smoke of `c4c36ef` in headless Edge at 1440 x 900, served from T-050-check on port 8801 with an isolated empty demo home; server stopped afterwards. All 17 scripted checks PASS on run 2. Default: `data-look` absent. `look=lit` sets and stores it; `look=current` removes it and values return to the never-on values. Explicit dark with Lit on: terminal and Simple View re-coloured (`--bg` #0a0914, `--t-accent` #f6f4ff, `--t-focus` #d4f55a). Explicit light, terminal light, System with OS light and System with OS dark: with Lit on, `data-look` is set, but shared variables, terminal tokens and body background equal the look-off values. No overflow, JS exception or console error. Run 1 had 5 FAIL from the script, not the app: it compared the look's own `--l-sim-base`, which is meant to exist while on; it read `--t-*` on `:root`, where they are empty; and it counted the 404 below as a console error. Run 2 fixed those and added terminal-token checks; run 1 is kept. The only network error is `/api/v1/reports` 404, "no database in this home yet", the same with the look on and off. | Claude Code / claude-opus-5-5 | `outputs\tasks\T-050\observations\integrated-c4c36ef` (`smoke-results.json`, `smoke-results-run1.json`, `smoke.mjs`, six PNG renders) |
| 2026-11-07 10:25 Cairo | Limits of that smoke: an empty home, so no report, chart, portfolio or T-049 ML data was rendered with the look on. Only the terminal's default layout and Simple View's Overview were loaded, at one width in one browser. Equality covers the variables named in `smoke.mjs`, not every pixel. No application screen uses the Phase 1 primitives yet, and the demo page was not repeated on the merge. Screen reader, real touch and real-pixel contrast remain unchecked. | Claude Code / claude-opus-5-5 | same folder |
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

Limits, checked 2026-11-07 against the three reviewers' logs. Client: Claude Code subagents of the writer's own session, type general-purpose, dispatched with the writer's own prompts. Model: `claude-sonnet-5-5` on every turn of all three; the writer is `claude-opus-5-5`. So a different model, the same client and vendor. Read-only was an instruction, not an enforced sandbox: the subagent type could have written. The logs show only shell calls plus the closing report, all reads (git, sed, cat, grep), with no Write or Edit call. None ran tests, typecheck or a build, and none rendered anything. The c532a22 and 44ed229 reviewers also ran `node -e` arithmetic; the d0fe62c reviewer ran none. The d0fe62c reviewer read the diff and the code around it, and only the first stamp's header, and did not examine callers outside the diff. The c532a22 prompt pointed to the saved renders, but its log shows no image opened.

Design consequence of the fix: with the System theme the look re-points nothing, even when the operating system is dark. Only an explicit dark theme takes the look.

## Log (newest first)

- 2026-11-07 Claude Code / claude-opus-5-5 (owner-named integrator): merged at `c4c36ef` (parents `6c6ea11`, `c3b0f31`), no conflict and no code resolution. Against `d0fe62c` the T-050 code paths have no diff; against `6c6ea11` the merge adds only T-050 paths and four lines in `web/src/main.tsx`, and T-049's paths have no diff. Acceptance in detached T-050-check: typecheck, build and test PASS; integrated smoke PASS on run 2. Closed DONE on the owner's instruction to close once acceptance passes. Not pushed. Branches and worktrees kept.
- 2026-11-07 Claude Code / claude-opus-5-5 (owner-named integrator): reconciled the review box against the reviewers' logs and corrected the Limits text, which overstated what every reviewer ran. Gates before merging: integration checkout clean at `6c6ea11` (contains T-049), `d0fe62c` is the last code commit, reviewed and stamped; `0339c1a`, `fe4e28a`, `507c531`, `65d1091` change only this file; in-memory merge has no conflict, and T-049 and T-050 share no changed path.
- 2026-11-07 00:15 Claude Code / claude-opus-5-5: Sonnet review of c532a22 found 2 major and 11 minor; repaired in 44ed229 and d0fe62c with failing tests first, each re-stamped and re-checked. Artifact paths in Observations repaired.
- 2026-11-06 23:50 Claude Code / claude-opus-5-5: rendering found leaked global table and details styles, wrapped row dates, and a wrapped label that broke the shared bar baseline at 390; the terminal accent put lime on price lines. All fixed before c532a22. Ribbon and timeline left to Phases 2 and 3 as scoped.
- 2026-11-06 21:27 Claude Code / claude-opus-5-5: task created from clean base; no uncommitted changes to inherit. Commit ab01f45 is empty because of a shell quoting error; the next commit holds the record.

## Next action

None for this task. Owner: any push; whether worktrees T-050 and T-050-check are removed; and when Phase 2 starts, which is outside this assignment.
