# T-142 — Check the integrated branch and close T-112's open findings

Status: IN PROGRESS
Writer: Claude Code / claude-opus-5-5, since 2026-12-02 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-142
Check worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-142-check (detached at `54e1db8`)
Branch: task/T-142
Base: 54e1db8
Resources: test-home
Frontend checks: needed, npm ci in each worktree, then stamped typecheck, Vitest and build.

## Goal

1. Run the full backend suite and the frontend checks once on the integrated commit `54e1db8`
   (`claude/egx-quant-lab-build-xrej1s`, which now holds T-110, T-111, T-113, T-114, T-117, T-127, T-130 and T-131).
   No combined check had been run after those tasks were recorded as integrated.
2. Close T-112's open review findings R3 (HISTORY_CAUGHT_UP overstates collection completeness) and R9 (an orphaned
   old server can be reused after an update), recorded as accepted limitations in
   `docs/tasks/T-112-windows-desktop-app-and-installer.md`.

Owner request (2026-12-02, chat): "Continue with 1 through 2, just carry on until you finish."

## Findings

- R3: resolved in behaviour by T-117 (`547c9cf`). `src/egxlab/api/catch_up.py` no longer produces
  `HISTORY_CAUGHT_UP`; missed sessions report `history_state` PARTIAL or PENDING and the overall state stays PENDING.
  Tests: `tests/unit/test_collection_catch_up_t112.py` (`test_history_requests_with_matching_counts_do_not_attest_price_coverage`
  and others). Left behind: dead literals `HISTORY_CAUGHT_UP` and `CAPTURED` in `contracts.py` and `web/src/schemas.ts`,
  a Home branch that rendered "End-of-day history caught up", and a web test that still exercised it.
- R9: resolved by T-117. `config_identity` (`src/egxlab/api/service.py`) includes `BUILD_COMMIT`, so `egxlab app`
  refuses to reuse a server of another build; `desktop/AqrLab.cs` accepts only a server reporting its own launch
  instance or the launcher's reuse receipt. Test: `tests/unit/test_api_app.py::test_desktop_reuse_requires_market_path_and_build_and_returns_instance`.
  Remaining limits (not changed): a missing or empty `BUILD_COMMIT` in an installed build falls back to a path or empty
  identity (the installer always writes it); the C# window and a home mismatch have no automated test.
- Independent read-only confirmation: `egx-code-reviewer` (Sonnet), verdict PASS for R3 and R9 at `54e1db8`.

## Scope (this task's change)

Remove the dead completeness states so nothing can display "caught up":
- `src/egxlab/api/contracts.py`, `web/src/schemas.ts`: drop `HISTORY_CAUGHT_UP` and `CAPTURED`.
- `web/src/shell/Home.tsx`: catch-up line is "Up to date" or "Pending" only.
- `web/src/collectionCatchUp.test.tsx`: the caught-up case becomes a regression that full-universe history requests
  still read as Pending.
- `docs/API.md`: state list.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Next action

Run the stamped checks listed above and record them.
