# T-100 — Editable Engine Settings: execution spread, slippage, market impact & trading-rule scenario profiles

Status: **DONE** (review-ready, not integrated, not pushed)
Writer: Antigravity / Orchestrator (Neon), 2026-11-19 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-100`   Branch: `task/T-100`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)   Code HEAD: `0c24984`
Resources: isolated `test-home` fixtures & local Playwright preview server (never `8799`, `8803`, or `8816-8819`).
Frontend checks: needed (`npm --prefix web ci` in `AQR-EGX-wt\T-100\web`, plus `typecheck`, `vitest`, `build`, `e2e` via `scripts\verify.ps1`).

## Why

Existing Engine Settings slices (`T-057`..`T-061`, `T-063`, `T-070`, `T-074`, `T-091`) delivered editable fixed/% `SCENARIO`/`home-*` fee profiles and broker fee estimates, while spread, slippage, linear/sqrt market-impact, cash-reserve, minimum order value, and settlement trading-rule scenario profiles + effective dates + UI binding remain open on `Completion Checklist.md`.

## Acceptance

1. Implement `src/egxlab/execution/scenarios.py` (`ExecutionProfile`, `UserExecutionProfile`, shipped + `home-exec-*` append-only versioned profiles with `Decimal` arithmetic: half-spread bps, slippage bps, linear/sqrt impact, cash-reserve %, min trade EGP, `settlement_days`, `effective_from`, explicit `SCENARIO`/`FIXTURE` basis, `to_cost_assumptions()` bridge, leaving existing `FeeProfile.describe()` untouched).
2. Add API routes `GET /api/v1/engine-settings/execution-profiles` and `POST /api/v1/actions/execution-profile-save` (`WRITE_ACTIONS`), plus read-only profile binding in Quant API/Panel so chosen scenarios carry explicit cost identity & effective assumptions into research runs.
3. Build `web/src/pages/ExecutionSettings.tsx` wired into `System.tsx` and Quant UI, matching Finance Bento cards, explicit units/defaults, validation, effective date, basis disclosure, and editable save/select flow (responsive desktop 1440x900 & phone 390x844, WCAG 2.2 AA).
4. FAIL-first -> clean-SHA PASS `scripts\verify.ps1 -Task T-100` covering backend tests (incl. `@pytest.mark.invariant` hand-calculated `Decimal` assertions & `test_default_suite_isolation.py`) + `npm --prefix web run typecheck`, `test`, `build`, and `e2e`.
5. Independent read-only review (`claude-opus-5-5-medium`, `APPROVE`) recorded under `## Review`.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-19 23:07 | PASS | `0c249845` (0 changed paths) | `npm --prefix web run e2e` (`32 passed`) | `outputs/tasks/T-100/runs/20261119T230752505Z_ac89f4_0c249845/stamp.json` |
| 2026-11-19 23:07 | PASS | `0c249845` (0 changed paths) | `npm --prefix web run build` | `outputs/tasks/T-100/runs/20261119T230731602Z_09a531_0c249845/stamp.json` |
| 2026-11-19 23:06 | PASS | `0c249845` (0 changed paths) | `npm --prefix web run test` (`46 files / 703 passed`) | `outputs/tasks/T-100/runs/20261119T230622658Z_1fb9a4_0c249845/stamp.json` |
| 2026-11-19 23:05 | PASS | `0c249845` (0 changed paths) | `npm --prefix web run typecheck` | `outputs/tasks/T-100/runs/20261119T230516620Z_967de7_0c249845/stamp.json` |
| 2026-11-19 22:59 | PASS | `0c249845` (0 changed paths) | targeted pytest (`1007 passed`, 4 files) | `outputs/tasks/T-100/runs/20261119T225924401Z_9deb38_0c249845/stamp.json` |
| 2026-11-19 18:15 | PASS | `43ce9ad5` (0 changed paths, superseded) | `e2e` (`32 passed`), `build`, `test` (`702`), `typecheck`, targeted pytest (`1007`) | `outputs/tasks/T-100/runs/20261119T181536176Z_eb73d8_43ce9ad5/stamp.json` |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
| `0c249845` | `rev-t100` (`claude-opus-5-5-medium`, read-only) | F1, F2, F3 verified resolved; 0 new blocking defects (`REVIEW_0c24984.md`) | **APPROVE** |
| `43ce9ad5` | `rev-t100` (`claude-opus-5-5-medium`, read-only) | F1 copy overstatement, F2 spurious `overrides` / static caption, F3 atomic tx (`REVIEW_43ce9ad.md`) | **CHANGES_REQUIRED** (resolved at `0c249845`) |

## Log (newest first)

- 2026-11-20 01:15 Cairo Antigravity / Orchestrator (Neon): Opus follow-up review `REVIEW_0c24984.md` returned `APPROVE` with all 5 clean-SHA stamps passing on `0c249845`; killed `rev-t100`, marked `T-100` `DONE (review-ready, not integrated, not pushed)`.
- 2026-11-20 00:58 Cairo Antigravity / Orchestrator (Neon): Fixed F1/F2/F3 in `0c249845` and ran all 5 clean-SHA verification stamps.
- 2026-11-19 19:31 Cairo Antigravity / Orchestrator (Neon): Claimed unused `T-100`, created worktree `AQR-EGX-wt\T-100` at `6ea1b60`, began `npm --prefix web ci`.
