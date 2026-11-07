# T-053 — Whole interface in the Finance Bento design: widget home, shared shell, every destination

Status: DONE (integrated locally at 564973c on the owner's instruction; post-integration acceptance PASS there; not pushed)
Writer: none (closed 2026-11-07; was Claude Code / claude-opus-5-5, also the owner-named integrator)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-053   Branch: task/T-053   Base: 5357dc9 (integration head after T-052's closing record; contains the T-052 merge 2039bf0)
Resources: test-home (checks). Browser observation: DEMO homes built by `egxlab --mode demo demo` under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-053\homes` (outside the repository), served on port 8801
Frontend checks: needed: npm ci in this worktree's web\, checked before merging

## Goal

Opening AQR shows a home made of clickable widgets, with no permanent sidebar. Overview, Stock details, Portfolio, Research, Market data, Data & system, Advanced workspace and Terminal each have a widget, with a compact preview where stored data supports one. A widget opens its destination as a full page in the approved Overview's Finance Bento style. A compact top bar returns home and holds the global controls. Every destination is redesigned around its job in that style while keeping its tools, figures, permissions and data contracts.

Visual reference: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-052\observations\populated-desktop-1440.png` (the integrated T-052 Overview).

## Scope

Editable: `web/src/App.tsx`; `web/src/lib.ts` (URL state: home and terminal views, legacy links); `web/src/shell/**` (new: shell, top bar, widget home, shared bento card, app-wide styles); `web/src/pages/**`; `web/src/simple/**`; `web/src/terminal/Terminal.tsx`, `web/src/terminal/terminal.css`, `web/src/terminal/readiness.css`; `web/src/terminal/panels/research.tsx` (its one link back to the Research page, which named the removed `ui` flag, and that link's wording only); `web/src/styles.css`; tests under `web/src/**` whose selectors or entry URL change with the new shell (same invariants), plus new tests for the home and old addresses; `docs/tasks/T-053-*.md` (this file).
Read only: `web/src/api.ts`, `web/src/schemas.ts`, terminal panels' logic, backend `src/egxlab/**`, the T-051 demo entry.
Out of scope: backend, API, schema, engine or data changes; new dependencies; removing the standalone demo (`web/finance-bento-demo.html`); integration; push.

## Acceptance

- [x] Opening the app with no address shows the widget home: eight widgets, no sidebar; each widget is one link that opens its destination; previews show stored figures or say why none is available — proved by: tests and observation.
- [x] Compact top bar on every page: home, report choice, mode, search, theme (Auto, Light, Dark) — proved by: tests and observation.
- [x] Direct links (new, legacy `?ui=simple&view=…`, legacy terminal `?ws=…`) and browser back and forward work — proved by: tests and observation.
- [x] Home usable with no reports and with a sparse home — proved by: tests and observation.
- [x] Every destination is laid out in the Overview's card system around its job; tools inside are kept; the old sidebar and page styling are gone — proved by: observation and the independent review.
- [x] Existing workflows, figures and invariants kept: the existing frontend suite passes with only selector or entry-URL changes, plus one markup change: the terminal's workspace rail was removed, so two usability steps click the existing workspace tabs instead of rail links (same invariant) — proved by: verify.ps1 stamps.
- [x] Keyboard navigation, themes and contrast on the actual gradient cards checked — proved by: observation with measurements.
- [x] Typecheck, build and full frontend suite PASS — proved by: verify.ps1 stamps.
- [x] Separate read-only reviewer compares rendered pages with the approved Overview and checks key workflows; material findings resolved — proved by: Review section.

## Owner decisions

- 2026-11-07 "Yes, integrate it" — owner (chat), answering "Integrate T-053 into the main branch locally?". Names Claude Code / claude-opus-5-5 as integrator for a local merge into `claude/egx-quant-lab-build-xrej1s`. Push is not included.
- 2026-11-07 "Redesign the entire AQR interface around the Finance Bento Overview you just built. … When I open AQR, I want a home made of clickable widgets, with no permanent sidebar. … A compact top bar should let me return home and use the app's global controls. Keep direct links and browser back and forward working. … A new launcher that opens the old screens unchanged is incomplete. … Leave the work on its task branch for local integration approval." — owner (chat). This changes the default first screen from the Terminal to the widget home.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## ID allocation census (before the branch was created)

| Source | Observed |
| --- | --- |
| Task records (`docs/tasks`) | Highest T-052; no T-047; no T-053 |
| Refs, local and `git ls-remote --heads origin` | Highest task/T-052; no task/T-047; no T-053 |
| `AQR-EGX-wt` folders | Highest T-052 and T-052-check; no T-053 |
| Stamp folders `outputs\tasks` | Highest T-052; no T-053 |
| `git log --all --grep` T-053 | No commits |
| Unmerged task branches (T-009, T-010, T-013, T-014, T-020, T-025, T-037, T-048) touching `web/` | None |

**Choice: T-053.** T-047 stays open.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-07 16:40 | PASS, 37 files / 613 tests | merge `564973c`, detached T-053-check, clean | `npm --prefix web run test` | `20261107T164037994Z_97db4f_564973c8` |
| 2026-11-07 16:40 | PASS | merge `564973c`, detached T-053-check, clean | `npm --prefix web run build` | `20261107T164023398Z_e683b1_564973c8` |
| 2026-11-07 16:40 | PASS | merge `564973c`, detached T-053-check, clean | `npm --prefix web run typecheck` | `20261107T164007755Z_2c4b97_564973c8` |
| 2026-11-07 15:27 | PASS, 37 files / 613 tests | `40c5f26`, clean | `npm --prefix web run test` | `20261107T152704011Z_4c0fae_40c5f26f` |
| 2026-11-07 15:26 | PASS | `40c5f26`, clean | `npm --prefix web run build` | `20261107T152648966Z_3f0b9b_40c5f26f` |
| 2026-11-07 15:26 | PASS | `40c5f26`, clean | `npm --prefix web run typecheck` | `20261107T152633692Z_9ce316_40c5f26f` |
| 2026-11-07 15:04 | PASS, 37 files / 613 tests | `f1f4056`, clean | `npm --prefix web run test` | `20261107T150436571Z_51a3eb_f1f40560` |
| 2026-11-07 15:04 | PASS | `f1f4056`, clean | `npm --prefix web run build` | `20261107T150419071Z_b50425_f1f40560` |
| 2026-11-07 15:04 | PASS | `f1f4056`, clean | `npm --prefix web run typecheck` | `20261107T150401402Z_23150e_f1f40560` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-07 17:35 Cairo | On `40c5f26` (after review finding 1): gradient cards now keep dark translucent nested surfaces in both themes. Contrast re-measured with every text element on gradient cards counted (own-fill chips, notes and nested panels included; content of collapsed `<details>` skipped as not rendered): 319 elements, 0 below AA in dark and in light; lowest 4.67:1 median ("type default equity", Market copper card; 4.45:1 on the lighter-background estimate). Visual check of the boxes the reviewer flagged (light Stock note and chips, light Market chips) and of the Research Quant workbench opened inline in the light theme: readable. Entry forms (purchase or sale, cash, correction) load in the real browser (the headless capture had caught "Preparing the form…"). Desktop, phone, sparse and empty captures retaken on this build; empty-home subtitle reads "Daily reports could not be read". | Claude Code / claude-opus-5-5 | `outputs\tasks\T-053\observations` (same names, retaken; `contrast\light-stock-crop-hero.png`, `contrast\light-market-crop-security.png`, `light-research-quant-workbench-inline-pane.jpg`, `populated-portfolio-record-forms-pane-1440.jpg`, `side-by-side-reference-vs-home-stock-portfolio.png`) |
| 2026-11-07 17:10 Cairo | The worktree's build served by `egxlab app` on port 8801 (never 8799; `DIST` asserted inside the worktree). Homes built for this task under `outputs\tasks\T-053\homes`: `demo-populated` (60 reports), `demo-sparse` (1 report), `empty` (no reports, no database), and `market-synthetic` (a market snapshot built from the synthetic collector fixture of `tests/unit/test_market_api.py`, made-up prices; never the owner's collector). A first build attempt wrote both DEMO replays into one mis-named folder `homes$1` (shell escaping); it was left untouched and not used. **Journey** (real browser pane, 1440): each of the eight widgets opened its page (address, h1 and top-bar location checked), no sidebar on any page, browser Back returned to the home each time; top-bar Home link, Back and Forward; old addresses `?ui=simple&view=stock&stock=DEMO-FXD` (Stock details) and `?ws=research&panel=quant` (Terminal, Research tab, Quant workbench). **Keyboard**: tab order skip link, brand, Home, search, report, theme, then the eight widgets in visual order; 8 Tabs from the skip link reach the Overview widget with a visible 3 px lime ring; Enter opens it and moves focus to `#main`. **Layout**: no document overflow and no element past its card on all nine views at 375, 1024 and 1440 (measured; the terminal's tab strip scrolls by design); found and fixed on the way: a non-wrapping pill on Data & system at 375 (+5 px) and the terminal status bar clipping "Suggestions only" at 1024. **Phones**: true 390 px captures through device emulation (layout and scroll width 390 on all nine). **Themes**: Dark and Light rendered; Auto shares the light rules under `prefers-color-scheme`. **Contrast** on the actual gradient cards (rendered pixels behind each text box, WCAG): first run 28 of 249 text elements below AA, including cards carried over from the T-052 Overview (e.g. "Available cash" caption 2.75:1, "Recommendations" title 3.4:1); fixed by deepening the gradient stops (same hues), near-black text on a bright lime card, and 90% white for muted text on gradients; after: 0 of 249 below AA in dark and in light (minimum 4.67:1 on the median background; one label 4.45:1 on the lighter-background estimate). **Missing data**: sparse home says "A change needs two recorded values"; empty home keeps all eight links, each widget says why it has no preview, and the subtitle says the reports could not be read. | Claude Code / claude-opus-5-5 | `outputs\tasks\T-053\observations` (`populated-desktop-1440-*.png`, `populated-mobile-390-*.png`, `sparse-*.png`, `empty-*.png`, `contrast\contrast-{dark,light}.csv` with their `dark-*.png`/`light-*.png`; superseded working captures in `superseded-pane-captures`) |
| 2026-11-07 17:10 Cairo | Not checked: real-mode data; a screen reader; real touch devices; browsers other than Edge/Chromium; the Auto theme under an OS light setting (shares the light rules, not rendered separately); full Arabic right-to-left layout; glass-card and canvas text contrast (only gradient cards were measured, as asked); the Advanced workspace at phone width beyond layout (it says it is designed for a large screen). | Claude Code / claude-opus-5-5 | none |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `40c5f26` (diff from f1f4056) | Claude Code subagent / Sonnet, read-only by instruction | ACCEPT_WITH_MINOR, no material finding left. Finding 1 confirmed fixed in the light captures; contrast CSVs recomputed (319 rows each, one row 4.45 on the lighter-background estimate); no leak of the dark tokens outside gradient cards (light Research checked). Minors: the 4.45 label; check the inline workbench in the light theme; Stock and Portfolio lower sections are denser glass cards than the Overview (acceptable) | Inline workbench checked in the light theme (readable). The 4.45 label and the denser lower sections accepted as minor |
| `f1f4056` | Claude Code subagent / Sonnet, read-only by instruction | REJECT on one MATERIAL finding: in the light theme, notes, chips and nested panels inside gradient cards took light fills under white text (Stock "Suggested change" note, Market chips, ~1.1:1), and the contrast summary had excluded those boxes. Otherwise strong: visual system carried to every page, sidebar gone, pages lead with their job, eight widgets with honest previews, every checked figure matched the API, routes and workflows kept. Minors: empty-home subtitle; measurement method on nested boxes; terminal's old light/dark preference no longer read; a legacy terminal address with an explicit non-overview view now opens that page; usability test rail links became tabs (a Terminal markup change); phone terminal tab strip had no scroll cue; Portfolio capture showed the forms still loading | Material finding fixed in `40c5f26` (gradient cards re-point every theme token to dark translucent fills) and the measurement widened to every text element. Subtitle fixed in `f1f4056` (capture predated it). Tab strip fades on phones. Forms checked in the real browser. Recorded as notes, not changed: the old `egx-term-theme` preference is no longer read (one theme for the whole app; a terminal user who chose light sees the app's theme instead); `?view=<page>&ws=…` without `ui=simple` opens the named page (only `view` absent or `overview` maps to the terminal, so a page address can never be mistaken for a terminal one); the two usability steps now click the terminal's workspace tabs, which existed before, because the rail that duplicated them was removed |

## Log (newest first)

- 2026-11-07 Claude Code / claude-opus-5-5 (owner-named integrator): merged at `564973c` (parents `5357dc9`, `f34f9b5`), no conflict; the integration checkout was clean at `5357dc9`, T-053's own base, and `40c5f26` is the last change outside this file, stamped PASS. Acceptance in detached T-053-check: typecheck, build and test (37 files, 613 tests) PASS. The T-051 standalone demo entry is present in the merged tree. Closed DONE. Not pushed; branches and worktrees kept.

- 2026-11-07 Claude Code / claude-opus-5-5: shell and widget home `483422b`; Stock details and Portfolio `116759d`; Research, Market data, Data & system, Advanced workspace `07ca16c`; contrast to WCAG AA, phone top bar, status bar `9037399`; empty-home subtitle and no-report test `f1f4056`; review fixes `40c5f26`. Typecheck, build and 613 tests PASS on `40c5f26`; re-review ACCEPT_WITH_MINOR. Overview's own page component is unchanged; its gradient colours were deepened for contrast (shared CSS). The standalone demo `web/finance-bento-demo.html` is untouched. Not integrated, not pushed.
- 2026-11-07 Claude Code / claude-opus-5-5: task created from clean base `5357dc9`, which contains the T-052 merge `2039bf0`; no uncommitted changes to inherit.

## Next action

None for this task. Owner: any push, and whether worktrees T-053 and T-053-check are removed. Unchecked items stay as listed under Observations (real-mode data, screen reader, touch, other browsers, Auto theme under OS light, full RTL, glass-card contrast, Advanced workspace on phones).
