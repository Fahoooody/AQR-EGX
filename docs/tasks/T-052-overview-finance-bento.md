# T-052 — Overview rebuilt in the Finance Bento design, on real AQR data

Status: DONE (integrated locally at 2039bf0 on the owner's instruction; post-integration acceptance PASS there; not pushed)
Writer: none (closed 2026-11-07; was Claude Code / claude-opus-5-5, also the owner-named integrator)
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

- [x] Overview in Simple View renders the bento composition by default (no switch) in dark and light themes; styles are scoped to the Overview root — proved by: the frontend test run and screenshots. System (Auto) shares the light rules under `prefers-color-scheme`; it was not rendered separately.
- [x] Every figure is a stored value or a stated derivation from one, with basis, period, currency and freshness where they matter; absent values show "Not available" with a reason, never zero — proved by: tests and the independent review.
- [x] Existing actions and links remain: history range, View my portfolio, Review coverage, asset paging, View all, Open details, Explore research, library search, attention links, report checks, news, exports — proved by: tests and the review's action-by-action comparison with `b69fa62`.
- [x] The existing Overview invariants still hold: history ends at the chosen report; no-recommendation status outside collapsed details; coverage never rounded up to 100%; no unit on an unreadable total; every asset reachable — proved by: `simple.test.tsx` under verify.ps1.
- [x] Typecheck, build and full frontend suite PASS — proved by: verify.ps1 stamps.
- [x] Populated DEMO screenshots at desktop and mobile, a sparse state, and a side-by-side with the T-051 reference, with no clipped labels or broken controls — proved by: observation with saved artifacts.
- [x] Separate reviewer checks the screenshots and the displayed figures against the API data; material findings resolved — proved by: Review section.

## Owner decisions

- 2026-11-07 "Yes, integrate it" — owner (chat), answering "Integrate T-052 into the main branch locally?". Names Claude Code / claude-opus-5-5 as integrator for a local merge into `claude/egx-quant-lab-build-xrej1s`. Push is not included.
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
| 2026-11-07 13:48 | PASS, 37 files / 608 tests | merge `2039bf0`, detached T-052-check, clean | `npm --prefix web run test` | `20261107T134847257Z_c9d78a_2039bf01` |
| 2026-11-07 13:48 | PASS | merge `2039bf0`, detached T-052-check, clean | `npm --prefix web run build` | `20261107T134828879Z_047e9b_2039bf01` |
| 2026-11-07 13:48 | PASS | merge `2039bf0`, detached T-052-check, clean | `npm --prefix web run typecheck` | `20261107T134808641Z_1f3665_2039bf01` |
| 2026-11-07 10:31 | PASS, 37 files / 608 tests | `c8ab55e`, clean | `npm --prefix web run test` | `20261107T103115578Z_10f5b8_c8ab55e1` |
| 2026-11-07 10:30 | PASS | `c8ab55e`, clean | `npm --prefix web run build` | `20261107T103056655Z_ed24fe_c8ab55e1` |
| 2026-11-07 10:30 | PASS | `c8ab55e`, clean | `npm --prefix web run typecheck` | `20261107T103034105Z_7f6654_c8ab55e1` |
| 2026-11-07 10:25 | PASS, 37 files / 606 tests | `6ca3dd9`, clean | `npm --prefix web run test` | `20261107T102503325Z_c1dbcf_6ca3dd91` |
| 2026-11-07 10:24 | PASS | `6ca3dd9`, clean | `npm --prefix web run build` | `20261107T102434330Z_e2c0da_6ca3dd91` |
| 2026-11-07 10:24 | PASS | `6ca3dd9`, clean | `npm --prefix web run typecheck` | `20261107T102359990Z_43a03e_6ca3dd91` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-07 12:35 Cairo | Real route `?ui=simple&view=overview`, the worktree's build served by `egxlab app` on port 8801 (never 8799) with the T-052 code (`DIST` asserted inside the worktree), against DEMO homes built by `egxlab --mode demo demo` (`demo-populated`: 60 reports; `demo-sparse`: 1 report; last session 18 Aug 2025). On the `c8ab55e` source: no element overflows any card at 390, 1024 or 1440 (measured), document width equals viewport, no failed request. Populated: every displayed figure matches the saved API JSON (independent recomputation in Review). Sparse: one stored point, "A change needs two recorded values." Light theme: canvas and glass cards switch, gradient cards keep white text. Side-by-side with the T-051 reference: same composition (hero beside a summary card, four key figures, three supporting cards). Headless Edge lays narrow windows out wider than 390, so mobile was captured in the in-app browser at a true 390 px; the headless 390 file is kept and named as not evidence. The pane's servers were stopped afterwards; an orphaned T-051 Vite server (PID 51260) found on 8801 was stopped first. | Claude Code / claude-opus-5-5 | `outputs\tasks\T-052\observations` (`populated-desktop-1440.png`, `populated-mobile-390.jpg`, `populated-desktop-1440-light-theme.jpg`, `sparse-desktop-1440.jpg`, `side-by-side-reference-vs-overview.png`, `api-populated\*.json`, `api-sparse\*.json`, `headless-edge-390-lays-out-wider-NOT-EVIDENCE.png`) |
| 2026-11-07 12:35 Cairo | Not checked: real-mode data; a home with no reports (App shows no Overview there); the System theme rendered under an OS light setting; screen reader, real touch, other browsers, numeric contrast on gradient pixels; Arabic right-to-left layout of the page as a whole. Geist is not loaded (CSP `font-src 'self'`); system fonts are used. | Claude Code / claude-opus-5-5 | none |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `c8ab55e` (diff from 6ca3dd9) | Claude Code subagent / Sonnet, read-only by instruction | ACCEPT_WITH_MINOR. Every fix confirmed in code and new screenshots; figures unchanged. Notes: light and sparse captures predated the fixes; mobile opportunity names ellipsis-clip next to the badge (ticker and English name visible); the edge-anchored last marker pill is not centred on its line; the stream is nearly flat for a 6% range | Light and sparse recaptured on the fixed build. The rest accepted as cosmetic or honest |
| `6ca3dd9` | Claude Code subagent / Sonnet, read-only by instruction | ACCEPT_WITH_MINOR, no wrong figure. Every visible figure recomputed from the API JSON and matched. Minors: floor rule printed 0.44% as "1%"; Followed assets count had no basis; last point and cursor outside the viewBox and pills squeezed by the stretched SVG; EGP badge looked like a toggle; a change was still shown when the report stores no total; wrong reason when settled cash is missing; line clamp could cut text; asset-row arrows clipped; comma glyph read as a period; dropped ids `ov-assets`, `ov-opps` | All fixed in `c8ab55e`, the logic ones with tests. Kept on purpose: 3 opportunities shown before "Show all" |

## Log (newest first)

- 2026-11-07 Claude Code / claude-opus-5-5 (owner-named integrator): merged at `2039bf0` (parents `b69fa62`, `e0d8d7c`), no conflict; the integration checkout was clean at `b69fa62`, T-052's own base, and `c8ab55e` is the last change outside this file, stamped PASS. Acceptance in detached T-052-check: typecheck, build and test (37 files, 608 tests) PASS. The T-051 standalone demo entry is present in the merged tree. Closed DONE. Not pushed; branches and worktrees kept.

- 2026-11-07 Claude Code / claude-opus-5-5: bento Overview at `6ca3dd9`, review fixes at `c8ab55e`; typecheck, build and 608 tests PASS there; re-review ACCEPT_WITH_MINOR. One test selector changed in `simple.test.tsx` (`.simple-total` to `.ob-total`), same invariant. The T-051 demo entry is untouched. Not integrated, not pushed.

- 2026-11-07 Claude Code / claude-opus-5-5: task created from clean base `b69fa62`; no uncommitted changes to inherit. "Overview" is the Simple View page; the Terminal is the default UI and stays unchanged.

## Next action

None for this task. Owner: any push, and whether worktrees T-052 and T-052-check are removed. Unchecked items stay as listed under Observations (real-mode data, System theme under OS light, screen reader, touch, other browsers, gradient contrast, full RTL).
