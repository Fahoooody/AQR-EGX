# T-087 — Forward scorecard read-only UI on Research page

Status: IN_PROGRESS
Writer: Antigravity / Gemini 4 Hydrogen Medium, 2026-11-14 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-087`   Branch: `task/T-087`   Base: `8866528` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home (Vitest + tsc + Vite build; plus Playwright e2e `test-home,localhost:8780` on clean commit)
Frontend checks: `npm --prefix web run typecheck`, `npm --prefix web test`, `npm --prefix web run build`, `npm --prefix web run e2e`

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
- [ ] `web/src/schemas.ts` defines Zod schemas matching `ScorecardCostOut`, `ScorecardEntryOut`, `ScorecardItemOut`, and `ScorecardsOut` from `src/egxlab/api/contracts.py`.
- [ ] `web/src/api.ts` exposes `fetchScorecards` / `api.scorecards(params?: { scorecard_id?: string; as_of?: string })` hitting `/api/v1/research/scorecards`.
- [ ] `web/src/pages/Scorecards.tsx` (`ScorecardsSection`) is mounted at `#rs-scorecards` in `web/src/pages/Research.tsx` with a `SimplePageNav` anchor link, labeled `as_of` and `scorecard_id` filters, honest evidence banners (`SOFTWARE_VERIFICATION_ONLY`, `FORWARD_PENDING`, `FORWARD_WITHHELD`, `FORWARD_PROSPECTIVE`), `calendar_verification` and `excluded_other_origin` disclosure, fee-profile/cost basis attribution, superseded revision visibility, and strict non-zero representation of abstained and unavailable entries (`Not available`).
- [ ] Clean-SHA `typecheck`, `vitest`, `build`, and Playwright `e2e` (including desktop & phone axe WCAG 2.2 AA and measured pixel contrast checks against `known-a11y.json`) pass via `scripts\verify.ps1`, followed by independent read-only `research` (`Model: pro`) review.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-087\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review
Pending implementation and verification.
