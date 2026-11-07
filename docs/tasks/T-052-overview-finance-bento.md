# T-052 — Overview rebuilt in the Finance Bento design, on real AQR data

Status: IN_PROGRESS
Writer: Claude Code / claude-opus-5-5, since 2026-11-07 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-052   Branch: task/T-052   Base: b69fa62d6435a9af0fd05851adad9d9d602f0a56
Resources: test-home (checks). Screenshots: DEMO homes built by `egxlab --mode demo demo` under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-052\homes` (outside the repository), served on port 8801
Frontend checks: needed: npm ci in this worktree's web\, checked before merging

## Goal

The Simple View Overview page (`?ui=simple`, `view=overview`) takes the Finance Bento composition and styling of the T-051 demo: a wide hero chart beside a focused summary card, a row of key figures, and supporting cards below. Every figure comes from the current Overview, portfolio history, securities and price reads. Nothing is invented, and anything the app cannot supply says so.

## Scope

Editable: `web/src/pages/Overview.tsx`; `web/src/pages/overview/**` (new: bento charts, styles, tests); `web/src/simple/simple.test.tsx` (selectors of the Overview checks, same invariants); `docs/tasks/T-052-*.md` (this file).
Read only: `web/src/api.ts`, `web/src/schemas.ts`, `web/src/lib.ts`, `web/src/ui.tsx`, `web/src/App.tsx`, `web/src/simple/**` other than the test above, `web/src/components/ui/finance-bento.tsx` and the T-051 demo (reference), backend `src/egxlab/**`.
Out of scope: the Terminal (the default UI) and every other screen; backend, API, schema, engine or data changes; new dependencies; changing the default UI; removing the standalone demo; integration; push.

## Acceptance

- [ ] Overview in Simple View renders the bento composition by default (no switch) in dark, light and system themes; styles are scoped to the Overview root — proved by: the frontend test run and screenshots.
- [ ] Every figure is a stored value or a stated derivation from one, with basis, period, currency and freshness where they matter; absent values show "Not available" with a reason, never zero — proved by: tests and the independent review.
- [ ] Existing actions and links remain: history range, View my portfolio, Review coverage, asset paging, View all, Open details, Explore research, library search, attention links, report checks, news, exports — proved by: tests.
- [ ] The existing Overview invariants still hold: history ends at the chosen report; no-recommendation status outside collapsed details; coverage never rounded up to 100%; no unit on an unreadable total; every asset reachable — proved by: `simple.test.tsx` under verify.ps1.
- [ ] Typecheck, build and full frontend suite PASS — proved by: verify.ps1 stamps.
- [ ] Populated DEMO screenshots at desktop and mobile, a sparse state, and a side-by-side with the T-051 reference, with no clipped labels or broken controls — proved by: observation with saved artifacts.
- [ ] Separate reviewer checks the screenshots and the displayed figures against the API data; material findings resolved — proved by: Review section.

## Owner decisions

- 2026-11-07 "For Overview, Finance Bento supersedes the earlier Lit Instrument visual direction. Keep other screens scoped out." — owner (chat).
- 2026-11-07 "Map the design to AQR's actual data. … Use an honest unavailable or empty state for anything the app can't supply. The reference's crypto, household goals, sample returns, and currency conversion are demo content." — owner (chat).
- 2026-11-07 "Leave the work on its task branch for local integration approval. Keep the standalone demo available." — owner (chat).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## ID allocation census (before the branch was created)

| Source | Observed |
| --- | --- |
| Task records (`docs/tasks`) | Highest T-051; no T-047; no T-052 |
| Refs, local and `git ls-remote --heads origin` | Highest task/T-051; no T-047; no T-052 |
| `AQR-EGX-wt` folders | Highest T-051 and T-051-check; no T-052 |
| Stamp folders `outputs\tasks` | Highest T-051; no T-052 |
| `git log --all --grep` T-052 | No commits |
| Unmerged task-branch commits touching `Overview.tsx`, `App.tsx` or `styles.css` | None |

**Choice: T-052.** T-047 stays open.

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

- 2026-11-07 Claude Code / claude-opus-5-5: task created from clean base `b69fa62`; no uncommitted changes to inherit. "Overview" is the Simple View page; the Terminal is the default UI and stays unchanged.

## Next action

Build the bento Overview in `web/src/pages/Overview.tsx` and `web/src/pages/overview/`.
