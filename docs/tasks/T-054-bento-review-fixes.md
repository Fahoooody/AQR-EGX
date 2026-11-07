# T-054 — Design-review fixes for the Finance Bento app: dated change, honest hero chart, Stock chart first, strategy evidence link, phone navigation

Status: DONE (integrated locally at c005e14 on the owner's instruction; post-integration acceptance PASS there; not pushed)
Writer: none (closed 2026-11-07; was Claude Code / claude-opus-5-5, also the owner-named integrator)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-054   Branch: task/T-054   Base: 52ce9d6 (integration head; contains the T-053 merge 564973c; later commits touch only the T-048 task record)
Resources: test-home (checks). Browser observation: copies of the T-053 DEMO homes in the session scratchpad, served on port 8801
Frontend checks: needed: npm ci in this worktree's web\, checked before merging

## Goal

Fix the five problems the independent design review of build `74dfbb5` reproduced, keeping the Finance Bento cards, the widget home and the absence of a permanent sidebar:

1. The portfolio-value change reads the same, with its dates and percentage, on Home, Overview and Portfolio.
2. The hero stream chart's colours no longer collide with the Allocation legend, and the chart says its height is not drawn from zero.
3. Stock details leads with the price chart when a security is selected.
4. The Recommendation names the strategy attached to the selected report and links to its matching Research evidence when there is any; otherwise it says honestly that none is recorded. Demo approvals are labelled so they do not read as owner approvals or passed gates.
5. On phones, a slim bar with Home and the page name stays visible, the notices take less room, and Stock and Research come earlier among the widgets.

## Scope

Editable: `web/src/shell/**`; `web/src/App.tsx`; `web/src/pages/**` (including `overview/charts.tsx`, `overview/bento.css`); `web/src/simple/**`; tests under `web/src/**` for these behaviours; `docs/tasks/T-054-*.md` (this file). Added during review (finding 3 of the first review): `web/src/terminal/panels/research.tsx`, only its demo-approval label and strategy note.
Read only: `web/src/api.ts`, `web/src/schemas.ts`, terminal panels, backend `src/egxlab/**`, the T-051 demo entry.
Out of scope: backend, API, schema, engine or data changes; new dependencies; the Terminal's dense panels; integration; push.

## Acceptance

- [x] Home, Overview and Portfolio show the change with the same wording, dates and percentage for the same window — proved by: tests and observation.
- [x] Hero stream bands use colours the Allocation legend does not use, and a caption says the height is not from zero — proved by: observation and a test of the caption.
- [x] With a security selected, Stock details opens with the finder collapsed and the chart first; with none, the finder is open — proved by: tests and observation.
- [x] The Recommendation names the report's strategy and links to Research's matching evidence when present, or says none is recorded; demo approvals are labelled as demo records with no passed gates recorded — proved by: tests and observation.
- [x] At phone width a slim bar with Home and the page name stays visible while scrolling; notices take one line each; Stock and Research come before Market data, Data & system and Advanced workspace — proved by: observation with measurements.
- [x] Typecheck, build and full frontend suite PASS — proved by: verify.ps1 stamps.
- [x] Separate read-only reviewer confirms the five fixes without regressions — proved by: Review section.

## Owner decisions

- 2026-11-07 "Yes, integrate it" — owner (chat), answering "Integrate T-054 into the main branch locally?". Names Claude Code / claude-opus-5-5 as integrator for a local merge into `claude/egx-quant-lab-build-xrej1s`. Push is not included.
- 2026-11-07 Owner chose all five review findings for implementation, with this wording for finding 4: "Name the strategy attached to the selected report and link to its matching Research evidence when available. Show an honest missing-evidence state otherwise. Label demo approvals so they don’t read as owner approvals or passed gates." Finding 5: "Yes, include it". — owner (chat). Review source: the design review of build `74dfbb5` in this session (captures in the session scratchpad `design-review`).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## ID allocation census (before the branch was created)

| Source | Observed |
| --- | --- |
| Task records (`docs/tasks`) | Highest T-053; no T-054 |
| Refs, local and `git ls-remote --heads origin` | Highest local task/T-053; no remote task/T-05x; no T-054 |
| `AQR-EGX-wt` folders | No T-054 |
| Stamp folders `outputs\tasks` | No T-054 |
| `git log --all --grep` T-054 | No commits |
| Unmerged task branches (T-009, T-010, T-013, T-014, T-020, T-025, T-037, T-048) touching `web/` | None |

**Choice: T-054.**

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-07 20:39 | PASS, 38 files / 628 tests | merge `c005e14`, detached T-054-check, clean | `npm --prefix web run test` | `20261107T203913248Z_764a73_c005e149` |
| 2026-11-07 20:38 | PASS | merge `c005e14`, detached T-054-check, clean | `npm --prefix web run build` | `20261107T203853178Z_e3e9a9_c005e149` |
| 2026-11-07 20:38 | PASS | merge `c005e14`, detached T-054-check, clean | `npm --prefix web run typecheck` | `20261107T203834007Z_30687b_c005e149` |
| 2026-11-07 20:34 | PASS, 38 files / 628 tests | `ecef00b`, clean | `npm --prefix web run test` | `20261107T203437959Z_c6aa52_ecef00b4` |
| 2026-11-07 20:34 | PASS | `ecef00b`, clean | `npm --prefix web run build` | `20261107T203416998Z_26e23a_ecef00b4` |
| 2026-11-07 20:33 | PASS | `ecef00b`, clean | `npm --prefix web run typecheck` | `20261107T203357444Z_1d2ee2_ecef00b4` |
| 2026-11-07 20:26 | PASS, 38 files / 627 tests | `a2f3f4d`, clean | `npm --prefix web run test` | `20261107T202654030Z_31f01f_a2f3f4de` |
| 2026-11-07 20:26 | PASS | `a2f3f4d`, clean | `npm --prefix web run build` | `20261107T202635830Z_cb1db7_a2f3f4de` |
| 2026-11-07 20:26 | PASS | `a2f3f4d`, clean | `npm --prefix web run typecheck` | `20261107T202617194Z_8910f2_a2f3f4de` |
| 2026-11-07 20:22 | PASS, 38 files / 627 tests | `0dbabcc`, clean | `npm --prefix web run test` | `20261107T202258867Z_16b7f8_0dbabcc4` |
| 2026-11-07 20:22 | PASS | `0dbabcc`, clean | `npm --prefix web run build` | `20261107T202240661Z_d2302a_0dbabcc4` |
| 2026-11-07 20:22 | PASS | `0dbabcc`, clean | `npm --prefix web run typecheck` | `20261107T202221198Z_f591e7_0dbabcc4` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-07 22:40 Cairo | The worktree's build served by `egxlab app` on port 8801 (`DIST` asserted inside the worktree) from scratchpad copies of the T-053 DEMO homes (60 reports, synthetic market snapshot), so no task folder was written. Headless Edge via CDP, dark theme, measured on `a2f3f4d` and rechecked on `ecef00b`. (1) Home, Overview and Portfolio all read "↑ 26,520.00 EGP (+2.42%) … Change in recorded value, 8 Jul 2025 to 18 Aug 2025, 30 recorded values" (before: Portfolio said +48,900, 27 May to 18 Aug; Home had no dates); the Overview dot figure shows 1,124,321.83. (2) Hero bands white only, caption shown. (3) Stock details at 1440×900: finder closed ("Showing FXA · Find another security"), price card title at y = 402 (before about 860). (4) Recommendation card: "Strategy behind this suggestion: DEMO-unvalidated momentum v1 · No recorded test result · Demo approval only…", link "See the approval record"; clicking it opens Research at Approvals below the sticky bar with focus on `rs-approvals`, on the first and on a second visit (before the review fix the second visit stayed at the top). Research hero: Owner approvals 0, the demo approval noted separately; Approvals table Kind "Demo record". Light theme: evidence block keeps white text on its dark fill. (5) Phone 390×844: slim row (logo, Home, page name) stays at the top halfway down Portfolio (6,430 px page); notices one line each; first widget at y = 386 (before 413); widget order Overview, Portfolio, Stock details, Research, Market data, Data & system, Advanced workspace, Terminal; no horizontal overflow. | Claude Code / claude-opus-5-5 | session scratchpad `design-review\after\*.png` and `measurements.json`; before captures in `design-review\*.png` |
| 2026-11-07 22:40 Cairo | Not checked: real-mode data; a screen reader (the banner landmark under `display: contents` and the visually hidden long notices); real touch devices; browsers other than Edge; the Auto theme under an OS light setting; full RTL; a strategy with recorded result packets in a running app (covered by tests only, since the demo home has none). | Claude Code / claude-opus-5-5 | none |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `ecef00b` (diff from a2f3f4d) | Claude Code subagent / Sonnet, read-only by instruction | ACCEPT, nothing material. Minor: the Terminal demo-record line "Demo daily reports use this strategy" is slightly redundant and could mis-state a demo approval on a non-current strategy | Accepted as minor; not changed (cosmetic, and demo approvals are created only for the current demo strategy) |
| `a2f3f4d` | Claude Code subagent / Sonnet, read-only by instruction | ACCEPT_WITH_MINOR with one MATERIAL finding: the evidence link scrolled and focused only on the first visit (Research mounted with cached records before the anchor was set). Minors: "gates were not passed" claims more than recorded (no gate result exists); Terminal research panel still showed a demo approval as "Approved"; leftover "None approved" lines; phone older-report notice might wrap. Verified: report.strategy, approvals' Strategy and current_strategy are identical strings on the live API; change computation and selected-report semantics correct; no phone overflow; desktop bar unchanged | Fixed in `ecef00b`: anchor announced by `hashchange` and Research lands on every announcement (regression test added); wording "no passed gates are recorded for it" / "no gate evidence"; Terminal shows "Demo record"; older-report short notice shortened. "None approved" lines kept: they describe the no-strategy case |

## Log (newest first)

- 2026-11-07 Claude Code / claude-opus-5-5 (owner-named integrator): merged at `c005e14` (parents `52ce9d6`, `6be647b`), no conflict; the integration checkout was clean at `52ce9d6`, T-054's own base, and `ecef00b` is the last change outside this file, stamped PASS. Acceptance in detached T-054-check: typecheck, build and test (38 files, 628 tests) PASS. The T-051 standalone demo entry is present in the merged tree. Closed DONE. Not pushed; branches and worktrees kept.

- 2026-11-07 Claude Code / claude-opus-5-5: fixes at `0dbabcc`, scroll margin `a2f3f4d`, review fixes `ecef00b`. Typecheck, build and 628 tests PASS on `ecef00b`; re-review ACCEPT. Shared change helper `pages/overview/valueHistory.ts`; strategy evidence `pages/strategyEvidence.tsx`; Portfolio's value series now ends at the selected report (before, it included later reports). No backend, API or data change. Not integrated, not pushed.

- 2026-11-07 Claude Code / claude-opus-5-5: task created from clean base `52ce9d6`; no uncommitted changes to inherit.

## Next action

None for this task. Owner: any push, and whether worktrees T-054 and T-054-check are removed. Unchecked items stay as listed under Observations (real-mode data, screen reader, touch, other browsers, Auto theme under OS light, full RTL, a strategy with recorded results in the running app).
