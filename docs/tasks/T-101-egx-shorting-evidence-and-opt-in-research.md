# T-101 — Primary-source EGX short-selling evidence & opt-in competition shorting (behind Rule 7 gate)

Status: **DONE (review-ready, not integrated, not pushed)**
Writer: Antigravity / Orchestrator (Neon), 2026-11-19 Cairo (bookkeeping closed 2026-11-21 Cairo)
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-101`   Branch: `task/T-101`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)   Code HEAD: `8c3162c7`
Resources: bounded public regulatory search (`fra.gov.eg`, `egx.com.eg`, MCDR rules as of 2026-11-19), isolated `test-home` fixtures & local Playwright preview server (never `8799`, `8803`, or `8816-8819`).
Frontend checks: needed (`npm --prefix web ci` in `AQR-EGX-wt\T-101\web`, plus `typecheck`, `vitest`, `build`, `e2e` via `scripts\verify.ps1`).

## Why

The owner's `2026-11-07` direction permits competition short selling alongside editable Engine Settings while `docs/WORKER_RULES.md` Rule 7 remains unamended ("No shorting, leverage or derivatives"). Keeping `docs/WORKER_RULES.md` untouched and all default paths strictly long-only, this task documents primary regulatory evidence (`FRA Decision 155/2026`, `FRA Chairman Decision 3350/2026`, MCDR central lending parameters) separately from unverified live launch/borrow schedules, and adds an opt-in, hypothetical, dated/versioned shorting simulation & UI module gated fail-closed (`UNVERIFIED_EGX_SHORT_RULES`) against real-market execution.

## Scope & Boundaries

- Editable: `docs/research/egx_short_selling_evidence_2026-11-19.md`, `src/egxlab/execution/shorting.py`, `src/egxlab/api/contracts.py`, `src/egxlab/api/service.py`, `src/egxlab/api/app.py`, `src/egxlab/ui/actions.py`, `docs/API.md` (incl. pre-existing `6ea1b60` route-doc catch-up for `/research/scorecards`, `/research/numeric-facts`, `/actions/numeric-fact-verify`), `tests/unit/test_shorting_simulation.py`, `tests/unit/test_quant_composition_independent.py`, `web/src/schemas.ts`, `web/src/api.ts`, `web/src/pages/ShortingSettings.tsx`, `web/src/pages/System.tsx`, `web/src/shortingSettings.test.tsx`, `web/e2e/shorting-settings.e2e.ts`.
- Prohibited: editing `docs/WORKER_RULES.md`, enabling shorting in any default profile, making live real-market claims, modifying `outputs/egx_collection_v1` or peer worktrees.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-20T01:07:20Z | PASS (`32 passed`) | `HEAD 8c3162c7` (`0` changed paths, `extWarn: []`) | `npm --prefix web run e2e` | `outputs/tasks/T-101/runs/20261120T010718268Z_939aab_8c3162c7/stamp.json` |
| 2026-11-20T01:06:58Z | PASS | `HEAD 8c3162c7` (`0` changed paths, `extWarn: []`) | `npm --prefix web run build` | `outputs/tasks/T-101/runs/20261120T010656062Z_40bc41_8c3162c7/stamp.json` |
| 2026-11-20T01:06:07Z | PASS (`46 files / 702 passed`) | `HEAD 8c3162c7` (`0` changed paths, `extWarn: []`) | `npm --prefix web run test` | `outputs/tasks/T-101/runs/20261120T010605800Z_cc9516_8c3162c7/stamp.json` |
| 2026-11-20T01:05:45Z | PASS | `HEAD 8c3162c7` (`0` changed paths, `extWarn: []`) | `npm --prefix web run typecheck` | `outputs/tasks/T-101/runs/20261120T010543350Z_d1bc88_8c3162c7/stamp.json` |
| 2026-11-19T23:18:24Z | PASS (`4861 passed, 13 skipped, 32 deselected, 6 xfailed`) | `HEAD 8c3162c7` (`0` changed paths, `extWarn: []`) | `python -m pytest` | `outputs/tasks/T-101/runs/20261119T231822839Z_4857e2_8c3162c7/stamp.json` |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
| `8c3162c7` | `rev-t101` (read-only) | `outputs/tasks/T-101/REVIEW_8c3162c.md`: B1–B6, N2–N3, N5–N6 verified fixed; N4 bookkeeping closed here. Rule 7 untouched, default long-only, real-market fail-closed (`UNVERIFIED_EGX_SHORT_RULES`). | **APPROVE** |
| `f3e355db` | `rev-t101` (read-only) | `outputs/tasks/T-101/REVIEW_f3e355d.md`: B1–B6 blocking findings + N2–N6 notes. | CHANGES_REQUIRED (resolved in `8c3162c7`) |

## Next action

Queue `task/T-101` (code `8c3162c7` + DONE bookkeeping commit) in the local integration packet for owner review. Any live-market or competition shorting approval still depends on recorded regulatory/broker evidence and explicit owner decisions (Rule 7 remains untouched; `real_market_execution_allowed` stays `False`).

## Log (newest first)

- 2026-11-21 Cairo Antigravity / Gemini 4 Neon (Medium): Closed N4 bookkeeping — recorded all 5 clean-SHA PASS stamps on `8c3162c7` (`4857e2`, `d1bc88`, `cc9516`, `40bc41`, `939aab`) and Round 2 `APPROVE` (`REVIEW_8c3162c.md`); marked `T-101` `DONE (review-ready, not integrated, not pushed)`.
- 2026-11-19 19:57 Cairo Antigravity / Orchestrator (Neon): Claimed unused `T-101`, created worktree `AQR-EGX-wt\T-101` at `6ea1b60`, began `npm --prefix web ci`.
