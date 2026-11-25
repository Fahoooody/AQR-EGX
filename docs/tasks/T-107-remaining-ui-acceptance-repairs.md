# T-107 — Remaining Release-Blocking UI Acceptance Repairs (`T-098` Follow-up)

Status: DONE (locally integrated, not pushed)
Writer: Antigravity / Gemini 4 Neon (High), assigned 2026-11-25 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-107`   Branch: `task/T-107`   Base: `b2350a6eab5498c216bf14cb231bd2a109741d1c`   Code HEAD: `e077b0ffe375ec60c92bec5b16ebdb213df178b0`
Resources: `test-home` (`npm --prefix web ci` inside `AQR-EGX-wt\T-107\web`, isolated Playwright preview server, never port `8799`, zero live collection)
Frontend checks: `typecheck`, `vitest`, `vite build`, and targeted/full Playwright `e2e` via `scripts\verify.ps1 -Task T-107`

## Goal
Reproduce and finish the remaining release-blocking `T-098` UI repairs on today's integrated build (`b2350a6e`, including `T-102`, `T-105`, and `T-106`), prioritizing Portfolio active-pill contrast (`F-02`), Light and Auto-on-Light treatment for ML/Research workbenches (`F-03`/`F-07`), landscape-phone Terminal and Workspace usability (`F-05`), Arabic name, diacritic, and `security_id` search (`F-06`), and retesting `F-01`/`F-04`, plus low-risk remaining `T-098` P2/P3 items that fit cleanly while preserving Finance Bento, dark `778/778` contrast, and Stock Detail price/earnings behavior (`T-105`/`T-106`).

## Scope
Editable:
- `docs/tasks/T-107-remaining-ui-acceptance-repairs.md` (this file; bookkeeping-only after clean-SHA code commit)
- `web/src/**` (UI components, CSS, unit tests)
- `web/e2e/**` (Playwright + axe/contrast specs)
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-107\**` (summary, screenshots, verification stamps)

Read only / Untouched:
- `C:\Users\mofah\Desktop\AQR-EGX` (main checkout), `data/`, `outputs/egx_collection_v1`, `src/`, `fixtures/`
- Peer worktrees (`T-108`, `T-109`, `T-037`, `T-094`..`T-106`), shared vault files (`Active Work and Next Steps.md`, `Completion Checklist.md`, `CHECKPOINT.md`), `docs/WORKER_RULES.md`

Out of scope:
- VoiceOver / screen-reader runs (excluded from this batch), physical iPhone Safari acceptance (owner device gate recorded separately), backend/collector changes, live requests, or pushing branches.

## Acceptance
- [x] **Reproduce first on `b2350a6e`:** Captured FAIL-first `verify.ps1` stamp (`20261125T173037950Z_499201_4ed46407`, `5 failed / 2 passed`) reproducing remaining `F-01`, `F-03`/`F-07`, `F-05`, `F-06`, and `F-08`–`F-14` defects on today's integrated baseline.
- [x] **P1 blockers closed (`F-02`, `F-03`/`F-07`, `F-05`, `F-06`) & `F-01`/`F-04` retested:**
  - `F-02`: Portfolio `"30 reports"` active pill (`aria-pressed="true"`) and `.seg` active pills compute `rgb(255, 255, 255)` on `rgb(13, 15, 20)` in Light, Auto+OS-Light, and live Dark -> Light toggle.
  - `F-03`/`F-07`: Embedded `.aq-workbench` carries `.term` / `--t-*` token scope and Light + Auto+OS-Light achieve WCAG 2.2 AA (`>= 4.5:1` axe + rendered pixel contrast) across all 9 views and expanded Quant/ML workbenches (including ML Light `<th>` headers) while preserving dark rendered contrast (`824/824`, `0` fail, `0` unmeasurable).
  - `F-05`: Landscape phone (`844x390`, `932x430`) switches `.aq-bar` to compact single-row non-sticky chrome and relaxes Terminal/Workspace `min-height` so active panel content is visibly usable inside the initial `390px` viewport height.
  - `F-06`: Top-bar `SimpleSearch` uses shared `matches()` from `web/src/lib.ts` (Arabic tashkeel stripping + `security_id` matching) and renders `<ArabicName>` alongside `name_en` in both `SimpleSearch` and `StockFinder`.
  - `F-01`/`F-04`: Retested and repaired on `b2350a6e` (`/api/v1/reports` 500 `[role="alert"]` + `Retry` button + unblocked Portfolio; sticky anchor `scroll-margin-top: 120px` clearing `.aq-bar` across `st-*`, `pf-*`, `rs-*`, `sys-*` at `1440x900` & `1280x800`, plus `#main` `:focus-visible` ring).
- [x] **Safe P2/P3 fit & regression preservation:** Addressed `F-08`–`F-14` and `T-049 F-1` (`MlPanel` dataset-null run copy); preserved Finance Bento, dark `824/824` rendered contrast, and `T-105`/`T-106` Stock Detail price & earnings behavior. Physical iPhone Safari acceptance recorded separately as an open owner-device gate; VoiceOver excluded from this batch.
- [x] **Clean-SHA checks & independent review:** `typecheck`, `vitest` (`47 files / 717 passed`), `vite build`, and full Playwright `e2e` (`50/50` passed) PASS on clean code commit `e077b0ffe375ec60c92bec5b16ebdb213df178b0` (`0` changed paths, `extWarn: []`), and independent read-only review returned **APPROVE** (`outputs/tasks/T-107/REVIEW_e077b0f.md`, `0` blocking findings).

## Owner decisions
- 2026-11-25 Swarm dispatch: Reserved `T-107` cleanly on `b2350a6e`; assigned to `ui-fixer` (`Gemini 4 Neon (High)`). Keep VoiceOver out of this batch and record physical iPhone Safari acceptance separately.

## Bookkeeping-only paths
This file (`docs/tasks/T-107-remaining-ui-acceptance-repairs.md`) and external files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-107\`.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-25T17:54:46Z | PASS (`50/50 passed`, `4.4m`; dark `824/824` rendered contrast `0` fail; Light + Auto-Light 9 views + Quant/ML + T-105 + T-106 + T-107) | `HEAD e077b0ff` (`0` changed paths, `extWarn: []`) | `npm --prefix web run e2e` | `outputs/tasks/T-107/runs/20261125T175446091Z_e860ff_e077b0ff/stamp.json` |
| 2026-11-25T17:54:29Z | PASS (`vite build`) | `HEAD e077b0ff` (`0` changed paths, `extWarn: []`) | `npm --prefix web run build` | `outputs/tasks/T-107/runs/20261125T175429365Z_67b3e5_e077b0ff/stamp.json` |
| 2026-11-25T17:53:36Z | PASS (`47 files / 717 passed`) | `HEAD e077b0ff` (`0` changed paths, `extWarn: []`) | `npm --prefix web run test` | `outputs/tasks/T-107/runs/20261125T175336132Z_226809_e077b0ff/stamp.json` |
| 2026-11-25T17:53:07Z | PASS (`tsc --noEmit`) | `HEAD e077b0ff` (`0` changed paths, `extWarn: []`) | `npm --prefix web run typecheck` | `outputs/tasks/T-107/runs/20261125T175307708Z_2a1dde_e077b0ff/stamp.json` |
| 2026-11-25T17:30:37Z | FAIL (`5 failed / 2 passed`, FAIL-first repro on `b2350a6e` baseline) | `HEAD 4ed46407` + `web/e2e/t107-repairs.e2e.ts` | `npm --prefix web run e2e -- e2e/t107-repairs.e2e.ts` | `outputs/tasks/T-107/runs/20261125T173037950Z_499201_4ed46407/stamp.json` |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
| `e077b0ffe375ec60c92bec5b16ebdb213df178b0` | Independent read-only swarm reviewer (`outputs/tasks/T-107/REVIEW_e077b0f.md`) | Verified clean code commit `e077b0ff` + bookkeeping `51d4d573`, zero edits outside `web/src/**`, `web/e2e/**`, and task file, FAIL-first repro stamp `499201` (`5 failed / 2 passed`), 4 clean-SHA PASS stamps (`2a1dde`, `226809`, `67b3e5`, `e860ff`, `0` changed paths, `extWarn: []`), P1 `F-01`–`F-07` & P2/P3 `F-08`–`F-14` + `T-049 F-1`, dark `824/824` rendered contrast (`0` fail, `0` unmeasurable), `T-105`/`T-106` preservation, and VoiceOver exclusion + physical iPhone Safari gate documentation. `0` blocking findings (1 non-blocking note on Goal line citing baseline `778/778` vs current `824/824`). | **APPROVE** |

## Summary & Screenshots
- Summary: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-107\UI_REPAIR_SUMMARY.md`
- Screenshots: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-107\screenshots\` (`t107-light-portfolio-1440.png`, `t107-light-ml-workbench-1440.png`, `t107-landscape-844x390-terminal.png`)

## Local integration authorization
- 2026-11-25 Cairo: Owner directed Codex, "Go on, integrate." Codex / GPT-6 owns this local integration. Detached verification precedes main-branch promotion. The pre-existing Claude tooling files will be preserved as in the 21 November integration.

## Local integration verification

25 November 2026. Combined merge `f316b8049af8d95ae798803fc9d0e5e510d36bd1` accepted in the clean detached `T-107-check` worktree. The UI tree matches the reviewed T-107 code byte for byte.

Checks on the merged commit: typecheck PASS, Vitest PASS (47 files, 717 tests), build PASS, Playwright PASS (50 tests).
- `npm --prefix web run typecheck` PASS. Stamp `outputs/tasks/T-107/runs/20261125T181351361Z_d16376_f316b804/stamp.json`.
- `npm --prefix web run test` PASS. Stamp `outputs/tasks/T-107/runs/20261125T181412499Z_2001bd_f316b804/stamp.json`.
- `npm --prefix web run build` PASS. Stamp `outputs/tasks/T-107/runs/20261125T181453427Z_372da1_f316b804/stamp.json`.
- `npm --prefix web run e2e` PASS. Stamp `outputs/tasks/T-107/runs/20261125T181515233Z_d35f5c_f316b804/stamp.json`.

## Next action
Complete the physical iPhone Safari Home Screen walkthrough for the private release.
