# T-083 — Frontend Staged Collector History Lineage & Candidate Linked Selection

Status: REVIEW
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 23:45 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-083   Branch: task/T-083   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (100% offline Vitest / React Testing Library fixtures + `tsc` + Vite production build)
Frontend checks: `typecheck`, full `vitest` (`43 files, 690 tests`), and `vite build` all PASS at clean commit `c03c2bf1` (Playwright `e2e` against integrated backend left for post-integration acceptance)

## Goal
Update the Staging, Terminal Staged List, Terminal Staged Company, and Candidate Histories panels so collector-sourced staged histories (`T-079` API) render explicit collector provenance rather than fallback `"Expanded from ..."` copy, clarify that staged listings include both expansion and collector histories, and allow current candidates (`h.current`) to jump cleanly into linked `STAGING_DESCRIPTIVE` chart and company views without contaminating report snapshots or production decisions.

## Scope
Editable:
- `web/src/pages/Staging.tsx`
- `web/src/terminal/panels/market.tsx`
- `web/src/terminal/panels/data.tsx`
- `web/src/terminal/panels/candidates.tsx`
- `web/src/terminal/staged.test.tsx`
- `web/src/terminal/panels/candidates.test.tsx`
- `docs/tasks/T-083-frontend-staged-collector-lineage.md`
Read only: everything else (zero overlap with `T-071` `web/src/pages/MarketData.tsx` / `web/src/schemas.ts` or `T-037`).
Out of scope: modifying Pydantic/TypeScript schemas for market-data status or integrating into main.

## Acceptance
- [x] `Staging.tsx` (`SeriesDetail`) and `market.tsx` (`StagedCompany`) display collector source and row-count derivation copy when `der.selected_derivation_id` / non-expansion sources apply instead of misleading `"Expanded from ..."` text, while preserving expansion derivation details — proved by `f85d5d`.
- [x] `data.tsx` (`StagedListPanel`) states explicitly that staged histories cover `(expansion and collector histories)` — proved by `f85d5d`.
- [x] `candidates.tsx` (`Detail`) offers `"Open in linked chart & company"` (`select("STAGING_DESCRIPTIVE", h.series_id)`) only when `h.current` is truthy, preserving `RESEARCH_ONLY` badges, masked-return withholding, Arabic RTL labels, and keyboard/ARIA roles — proved by `f85d5d`.
- [x] TypeScript (`typecheck`), full `vitest` (`43 files, 690 tests`), and production Vite `build` pass on clean commit `c03c2bf1` with zero overlap against `T-071`/`T-037`, and independent read-only Pro review (`outputs/tasks/T-083/REVIEW_c03c2bf.md`) approved.

## Owner decisions
- 2026-11-13 Completion Checklist Section 2 ("Browse current collector histories through API and UI" and "Connect current/candidate histories to search, company and chart views"), split frontend work into `T-083` over `T-079`'s backend API while leaving `T-071` files untouched.
- ID verification 2026-11-13: `T-083` verified free before claiming.

## Bookkeeping-only paths
This file (`docs/tasks/T-083-frontend-staged-collector-lineage.md`) and `outputs/tasks/T-083/REVIEW_c03c2bf.md`. Any future change to `web/` invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-13T22:04:59Z | PASS (`built in 874ms`) | `c03c2bf187aca4a302ff71a09587dba31349d8ed` (clean, 0 changed paths) | `npm --prefix web run build` | `outputs/tasks/T-083/runs/20261113T220459305Z_c3f047_c03c2bf1/stamp.json` |
| 2026-11-13T22:04:04Z | PASS (`43 files, 690 tests`) | `c03c2bf187aca4a302ff71a09587dba31349d8ed` (clean, 0 changed paths) | `npm --prefix web run test` | `outputs/tasks/T-083/runs/20261113T220404377Z_f85d5d_c03c2bf1/stamp.json` |
| 2026-11-13T22:03:34Z | PASS (exit 0) | `c03c2bf187aca4a302ff71a09587dba31349d8ed` (clean, 0 changed paths) | `npm --prefix web run typecheck` | `outputs/tasks/T-083/runs/20261113T220334456Z_77e7d4_c03c2bf1/stamp.json` |
| 2026-11-13T22:02:16Z | PASS (`2 files, 12 tests`) | `ac91a2b8` + pre-commit dirty `f9cd08` | `npm --prefix web run test -- src/terminal/staged.test.tsx src/terminal/panels/candidates.test.tsx` | `outputs/tasks/T-083/runs/20261113T220216158Z_f9cd08_ac91a2b8/stamp.json` |
| 2026-11-13T22:01:11Z | PASS (exit 0) | `ac91a2b8` + pre-commit dirty `ba3098` | `npm --prefix web run typecheck` | `outputs/tasks/T-083/runs/20261113T220111992Z_ba3098_ac91a2b8/stamp.json` |
| 2026-11-13T21:57:39Z | FAIL (`2 failed \| 10 passed` — repro before fix) | `ac91a2b8` + dirty `8d0e54` | `npm --prefix web run test -- src/terminal/staged.test.tsx src/terminal/panels/candidates.test.tsx` | `outputs/tasks/T-083/runs/20261113T215739331Z_8d0e54_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `c03c2bf187aca4a302ff71a09587dba31349d8ed` | Read-only `research` subagent (`Model: pro`, conv `5ab9e9bd`) | 0 blocking; 3 non-blocking/informational notes | **APPROVED** (`outputs/tasks/T-083/REVIEW_c03c2bf.md`) |

## Next action
Await owner approval to integrate `task/T-083` (`c03c2bf1` code/tests, bookkeeping on top, paired with backend `T-079`) into `claude/egx-quant-lab-build-xrej1s`, followed by integrated Playwright/live browser check.
