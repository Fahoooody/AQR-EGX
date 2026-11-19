# T-101 — Primary-source EGX short-selling evidence & opt-in competition shorting (behind Rule 7 gate)

Status: **IN_PROGRESS**
Writer: Antigravity / Orchestrator (Neon), 2026-11-19 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-101`   Branch: `task/T-101`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)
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

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-19 19:57 Cairo Antigravity / Orchestrator (Neon): Claimed unused `T-101`, created worktree `AQR-EGX-wt\T-101` at `6ea1b60`, began `npm --prefix web ci`.
