# T-102 — Light-theme WCAG contrast, Arabic/RTL layout, keyboard navigation & empty/error states

Status: **IN_PROGRESS**
Writer: Antigravity / Orchestrator (Neon), 2026-11-19 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-102`   Branch: `task/T-102`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)
Resources: isolated `test-home` fixtures & local Playwright preview server (never `8799`, `8803`, or `8816-8819`).
Frontend checks: needed (`npm --prefix web ci` in `AQR-EGX-wt\T-102\web`, plus `typecheck`, `vitest`, `build`, `e2e` via `scripts\verify.ps1`).

## Why

`T-064`–`T-069` closed automated WCAG 2.2 AA and 778/778 rendered pixel contrast strictly under dark theme, leaving light theme, Arabic/RTL mixed-text rendering, keyboard focus visibility, and empty/blocked/error states open on `Completion Checklist.md`.

## Acceptance

1. Check read-only `outputs/tasks/T-098/ui_acceptance/` for any completed `PRIORITIZED_REPAIRS.md` / `REPORT.md` items; incorporate scoped CSS/UI fixes cleanly without touching `T-098` worktree/outputs.
2. Add `web/e2e/light-theme.e2e.ts` scanning all 9 views at desktop (`1440x900`) and phone (`390x844`) under light theme (`axe-core` WCAG 2.2 AA + rendered contrast `measureNodes`) and `web/e2e/arabic-and-states.e2e.ts` checking Arabic/RTL mixed-text rendering & overflow, keyboard focus rings, and empty/blocked/error UI states.
3. Run FAIL-first `e2e` -> repair all confirmed light-theme contrast/RTL/overflow/focus defects in CSS/components without regressing dark theme (`778/778` must stay green) -> clean-SHA PASS `scripts\verify.ps1 -Task T-102` (`typecheck`, `vitest`, `build`, `e2e`).
4. Independent read-only review (`claude-sonnet-5-5-medium`, `APPROVE`) recorded under `## Review`.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-19 20:25 Cairo Antigravity / Orchestrator (Neon): Claimed unused `T-102`, created worktree `AQR-EGX-wt\T-102` at `6ea1b60`, began `npm --prefix web ci`.
