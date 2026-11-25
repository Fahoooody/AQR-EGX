# T-107 — Remaining Release-Blocking UI Acceptance Repairs (`T-098` Follow-up)

Status: IN_PROGRESS
Writer: Antigravity / Gemini 4 Neon (High), assigned 2026-11-25 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-107`   Branch: `task/T-107`   Base: `b2350a6eab5498c216bf14cb231bd2a109741d1c`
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
- [ ] **Reproduce first on `b2350a6e`:** Capture FAIL-first `verify.ps1` stamp(s) reproducing the remaining defects on today's integrated baseline.
- [ ] **P1 blockers closed (`F-02`, `F-03`/`F-07`, `F-05`, `F-06`) & `F-01`/`F-04` retested:**
  - `F-02`: Portfolio `"30 reports"` active pill (`aria-pressed="true"`) computes high-contrast white on dark in Light and Auto+OS-Light.
  - `F-03`/`F-07`: Embedded `.aq-workbench` carries `.term` / `--t-*` token scope and Light + Auto+OS-Light achieve WCAG AA (`>= 4.5:1`) across Bento, Terminal, and expanded Quant/ML workbenches without regressing dark `778/778`.
  - `F-05`: Landscape phone (`844x390`, `932x430`) compacts sticky `.aq-bar` and relaxes Terminal/Workspace `min-height` so active panel content is usable inside `390px` viewport height.
  - `F-06`: Top-bar `SimpleSearch` uses shared `matches()` from `web/src/lib.ts` (Arabic tashkeel stripping + `security_id` matching) and renders `<ArabicName>` alongside `name_en` in both `SimpleSearch` and `StockFinder`.
  - `F-01`/`F-04`: Retested on `b2350a6e` (`/api/v1/reports` 500 `[role="alert"]` + Retry + unblocked Portfolio; sticky anchor `scroll-margin-top` across `st-*`, `pf-*`, `rs-*`, `md-*`, `sys-*` at `1440x900` & `1280x800`, plus `#main` focus-visible).
- [ ] **Safe P2/P3 fit & regression preservation:** Address clean P2/P3 `T-098` items (`F-08`..`F-14` / `T-049 F-1`) where low-risk and document any deferred items; preserve Finance Bento and `T-105`/`T-106` Stock Detail price & earnings behavior.
- [ ] **Clean-SHA checks & independent review:** `typecheck`, `vitest`, `vite build`, and targeted/full Playwright `e2e` (desktop, portrait phone, landscape phone, keyboard, Dark/Light/Auto+OS-Light) PASS on the final code commit (`0` changed paths), plus independent read-only review `APPROVE`.

## Owner decisions
- 2026-11-25 Swarm dispatch: Reserved `T-107` cleanly on `b2350a6e`; assigned to `ui-fixer` (`Gemini 4 Neon (High)`). Keep VoiceOver out of this batch and record physical iPhone Safari acceptance separately.

## Bookkeeping-only paths
This file (`docs/tasks/T-107-remaining-ui-acceptance-repairs.md`) and external files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-107\`.

## Checks (stamps only, newest first)
*(Pending execution)*

## Review
*(Pending independent read-only review)*

## Next action
`ui-fixer` to run `npm ci` in `web/`, reproduce `T-098` findings on `b2350a6e` via `scripts\verify.ps1 -Task T-107`, implement repairs, verify clean-SHA stamps, and hand off for independent review.
