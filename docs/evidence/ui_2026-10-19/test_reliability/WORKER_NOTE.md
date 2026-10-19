# Vitest worker cap (test.maxWorkers = "50%")

Change: `web/vite.config.ts`, `test.maxWorkers: "50%"` plus a one-line comment. Nothing else (no timeouts, no skips, no test edits).
Vitest 5.0.3 types: `maxWorkers?: number | string` ("Maximum number or percentage of workers"). Patch: VITEST_WORKERS.patch (against 436247e).

Honoured: createVitest resolved config on a 16-core machine gives `maxWorkers = 8` with the setting, `undefined` (default, ~15 forks) without,
and `3` when `--maxWorkers=3` is passed (CLI overrides). The "Isolate 25 workers spawned" line is one per file and does NOT change with the cap.

| Run (log) | Tests | Duration |
|---|---|---|
| base d0f240e, default (base.full.log) | 294 passed | 27.74s |
| final, default (final.full.log) | 308 passed | 27.20s |
| final, --maxWorkers=4 (final.w4.log) | 308 passed | 30.17s |
| final, --maxWorkers=8 (final.w8.log) | 308 passed | 20.09s |
| final, config "50%" full (final.workers50.full.log) | 25 files, 308 passed | 26.14s |

Targeted `vitest run src/usability.test.tsx` (final.targeted.log): 11 passed, 11.01s. Heavy tests: 1204ms, 1593ms, 1068ms, 2006ms (others <=617ms).

Full suite with config "50%": heavy usability tests 2103ms (Terminal no-report), 3457ms (Data layout), 2133ms (Research layout), 4239ms (deep-links), 1010ms (Simple-view).
Caveat: this single run reached 4.2s, under the 5000ms limit but above the 1.7-3.2s seen with --maxWorkers=8; the full-suite time (26.1s) was also
slower than the 20.1s w8 run. Single runs are noisy (other load on the machine); the cap reduces but may not remove the margin risk.

tsc --noEmit: exit 0, no output (final.tsc.log). npm run build: exit 0, built in 523ms (final.build.log; existing chunk-size and dynamic-import warnings).

## Correction to the evidence note
The earlier timeout failures (5197/5215 ms, then 5713 ms) are recorded in the repo at
docs/evidence/ui_2026-10-19/readiness_live_fixes/committed_tree_checks.log.

## Round 2 (review finding F1)
- `web/src/usability.test.tsx`: new `FULL_APP_TIMEOUT_MS = 15_000` (with explanatory comment) passed as the third argument to `it` for exactly 5 full-App tests:
  Daily/Market dock; restores customized Data layout; restores customized Research layout; navigates across desktop workspaces; renders Simple-view Portfolio without a report.
  No assertions, other tests or skips changed. `maxWorkers: "50%"` kept in `web/vite.config.ts`. findBy/waitFor keep their own 1 s waits.
- Patch: TEST_RELIABILITY.patch (both files, LF, against 436247e); VITEST_WORKERS.patch left in place. `git apply --check` passes on a fresh `git -c core.autocrlf=false archive 436247e web` copy.
- Targeted `vitest run src/usability.test.tsx --reporter=verbose` (final.round2.targeted.log): 11 passed (11), 7.55s. Durations: 666, 3, 120, 1184, 576, 1147, 1, 237, 79, 523, 476 ms.
- `tsc --noEmit`: exit 0. Full suite deliberately not run (the lead runs it once on the committed tree).
