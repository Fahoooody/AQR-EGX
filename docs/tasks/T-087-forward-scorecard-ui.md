# T-087 — Forward scorecard read-only UI on Research page

Status: DONE (merged locally onto `claude/egx-quant-lab-build-xrej1s` in Batch 7 at `04bb0416`, not pushed)
Writer: Antigravity / Gemini 4 Hydrogen Medium, 2026-11-14 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-087`   Branch: `task/T-087`   Base: `8866528` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home (Vitest + tsc + Vite build + Playwright e2e with headless Edge + axe WCAG 2.2 AA)
Frontend checks: `npm --prefix web run typecheck`, `npm --prefix web run test`, `npm --prefix web run build`, `npm --prefix web run e2e`

## Goal
Expose the `T-085` read-only `GET /api/v1/research/scorecards` endpoint on the Research page (`#rs-scorecards`) so judges and the owner can inspect frozen forward scorecards with strict as-of replay filtering, honest evidence classification, modeled fee-profile attribution, and explicit withholding/abstention semantics — never conflating `FIXTURE`/`DEMO` checks, `FORWARD_WITHHELD` results, or abstentions with validated forward returns or zero returns.

## Scope
Editable:
- `docs/tasks/T-087-forward-scorecard-ui.md` (this file)
- `web/src/schemas.ts`
- `web/src/api.ts`
- `web/src/pages/Scorecards.tsx` (new)
- `web/src/pages/Research.tsx`
- `web/src/scorecards.test.tsx` (new)

Read-only / Untouched:
- Integration branch `claude/egx-quant-lab-build-xrej1s` (candidate will stay at `Status: REVIEW` awaiting separate owner merge approval)
- `src/`, `newsdoc/*`, `N-01` (`T-037`), `data/`, collector outputs

## Acceptance
- [x] `web/src/schemas.ts` defines Zod schemas matching `ScorecardCostOut`, `ScorecardEntryOut`, `ScorecardItemOut`, and `ScorecardsOut` from `src/egxlab/api/contracts.py`.
- [x] `web/src/api.ts` exposes `fetchScorecards` / `api.scorecards(params?: { scorecard_id?: string; as_of?: string })` hitting `/api/v1/research/scorecards`.
- [x] `web/src/pages/Scorecards.tsx` (`ScorecardsSection`) is mounted at `#rs-scorecards` in `web/src/pages/Research.tsx` with a `SimplePageNav` anchor link, labeled `as_of` and `scorecard_id` filters, honest evidence banners (`SOFTWARE_VERIFICATION_ONLY`, `FORWARD_PENDING`, `FORWARD_WITHHELD`, `FORWARD_PROSPECTIVE`), `calendar_verification` and `excluded_other_origin` disclosure, fee-profile/cost basis attribution, superseded revision visibility, and strict non-zero representation of abstained and unavailable entries (`Not available`).
- [x] Clean-SHA `typecheck`, `vitest`, `build`, and Playwright `e2e` (including desktop & phone axe WCAG 2.2 AA and measured pixel contrast checks against `known-a11y.json`) pass via `scripts\verify.ps1`, followed by independent read-only `research` (`Model: pro`) review.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-087\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-15T08:00:07Z | PASS (30/30 e2e, Batch 7 detached) | `04bb0416` (`T-089-check`) | `npm --prefix web run e2e` | `20261115T080007002Z_822f6f_04bb0416` |
| 2026-11-15T07:59:49Z | PASS (vite build, Batch 7 detached) | `04bb0416` (`T-089-check`) | `npm --prefix web run build` | `20261115T075949936Z_6fc206_04bb0416` |
| 2026-11-15T07:59:01Z | PASS (44 files / 699 tests, Batch 7 detached) | `04bb0416` (`T-089-check`) | `npm --prefix web run test` | `20261115T075901811Z_93483a_04bb0416` |
| 2026-11-15T07:58:28Z | PASS (tsc --noEmit, Batch 7 detached) | `04bb0416` (`T-089-check`) | `npm --prefix web run typecheck` | `20261115T075828604Z_2d83da_04bb0416` |
| 2026-11-15T07:57:02Z | PASS (248 passed py combined, Batch 7 detached) | `04bb0416` (`T-089-check`) | `python -m pytest tests/unit/test_api_scorecards.py ... -q` | `20261115T075702478Z_6b31d1_04bb0416` |
| 2026-11-14T12:45:26Z | PASS (30/30 e2e) | `b50ef096` (0 changed paths) | `npm --prefix web run e2e` | `20261114T124526164Z_93739f_b50ef096` |
| 2026-11-14T12:44:00Z | PASS (vite build) | `b50ef096` (0 changed paths) | `npm --prefix web run build` | `20261114T124400501Z_592a70_b50ef096` |
| 2026-11-14T12:41:43Z | PASS (44 files / 699 tests) | `b50ef096` (0 changed paths) | `npm --prefix web run test` | `20261114T124143065Z_c8769f_b50ef096` |
| 2026-11-14T12:39:55Z | PASS (tsc --noEmit) | `b50ef096` (0 changed paths) | `npm --prefix web run typecheck` | `20261114T123955043Z_536884_b50ef096` |
| 2026-11-14T12:31:36Z | FAIL (RED baseline) | `88665287` + test file | `npm --prefix web run test -- src/scorecards.test.tsx` | `20261114T123136838Z_2e4e50_88665287` |

## Review & Integration
Independent read-only `research` (`Model: pro`, conversation `7a3b1f14-d235-4cd7-b757-771fc29cc1ed`) review of `b50ef0965e2dfb4e094dc4e466bd7e32963487e3`: **APPROVED** (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-087\REVIEW_b50ef09.md`). Merged locally into `claude/egx-quant-lab-build-xrej1s` at `04bb0416` with Batch 7 detached acceptance checks passing on `T-089-check` (not pushed).
