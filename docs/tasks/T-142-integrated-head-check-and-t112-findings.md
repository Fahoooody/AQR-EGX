# T-142 — Check the integrated branch and close T-112's open findings

Status: DONE (on task/T-142; not integrated, not pushed)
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
| 2026-12-02 04:26 | PASS | `54a162a8` + write-action test fix (committed `031408b`) | `python -m pytest tests/unit/test_quant_composition_independent.py` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-142/runs/20261202T042648045Z_dc04dd_54a162a8/stamp.json>) |
| 2026-12-02 00:50–02:00 | FAIL (1 test) | `54a162a8`, full backend suite, no `-x` | `python -m pytest tests -q --timeout=600` — only `test_write_action_names_match_the_session_list` failed (T-134 agent routes not under /actions/), fixed in `031408b` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-142/runs/20261201T235029513Z_1f7b4a_54a162a8/stamp.json>) |
| 2026-12-01 23:33 | PASS | `a5513e2f` | frontend typecheck + 739 Vitest + build | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-142/runs/20261201T233218506Z_de04c2_a5513e2f/stamp.json>) |
| 2026-12-01 23:33 | PASS | `a5513e2f` | `python -m pytest tests/unit/test_collection_catch_up_t112.py tests/unit/test_api_app.py` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-142/runs/20261201T233334268Z_95fbba_a5513e2f/stamp.json>) |
| 2026-12-01 23:30 | PASS | `54e1db86` detached | frontend typecheck + 739 Vitest (52 files) + build | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-142/runs/20261201T233036839Z_31adb8_54e1db86/stamp.json>) |
| 2026-12-01 23:29 | FAIL | `54e1db86` detached, full backend suite with `-x` | stopped at `test_every_api_route_is_documented_as_read_or_write`: 8 routes added by T-134/T-136/T-137/AER undocumented; fixed in `54a162a` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-142/runs/20261201T232918872Z_415de0_54e1db86/stamp.json>) |

## Worktree inventory (2026-12-02, read only; nothing removed)

Owner request: list old task worktrees for cleanup; removal waits for the owner. Compared with
`claude/egx-quant-lab-build-xrej1s` at `54e1db8`. All worktrees have 0 modified tracked files; `T-037-rv7` has 3 untracked.

Fully contained in the integration branch (removal candidates, branch kept):
`AQR-EGX-barsasof` (`claude/bars-asof-instants`), `T-139`, `T-139-check`, `T-142-check` (after this task closes).

Only task-record commits ahead (code already integrated): `T-105`, `T-106` (1 commit each), `T-126` (1), `T-025`.

**Code that is NOT on the integration branch** (files still differ from HEAD; needs an owner integration decision):

| Branch | Last commit | Tip | Code files still different |
| --- | --- | --- | --- |
| task/T-141 | 2026-11-30 | record the staged bulletin imports and review | `ops/egx_bulletins.py`, its tests (+521) |
| task/T-140 | 2026-11-30 | record independent review and acceptance | market pulse/breadth: `api/app.py`, `contracts.py`, `market_view.py`, `market/pulse.py`, tests (12 files) |
| task/T-122 | 2026-11-28 | record persistent schedule and verified recovery settings | `scripts/Run-History-Then-Market.ps1`, `scripts/egx_full_history.py`, tests |
| task/T-120 | 2026-11-27 | record verified Windows installation | `desktop/AqrLab.cs`, `cli.py`, `ops/demo.py`, `App.tsx`, `aq.css`, tests; overlaps T-117's AqrLab.cs and cli.py changes |
| task/T-116 | 2026-11-27 | record competition replay verification and data gaps | `research/competition.py`, invariant test |
| task/T-115 | 2026-11-27 | record verified private real-filing walkthrough | `api/service.py`, `contracts.py`, `extract/numeric_gate.py`, tests; branch is stale (HEAD moved on) |
| task/T-094, T-037 (+ `T-037-rv7`), T-009..T-020 | Oct–Nov | older work | large (T-094 38 files, T-037 30 files); not assessed |
| `T-113-check`, `T-114-check` | detached | old check worktrees | 1 and 5 commits not on HEAD (check-only merges) |

These are facts from `git rev-list`, `git cherry` and `git diff HEAD <branch> -- <files>`; whether each should be
integrated, superseded or dropped is the owner's call. T-140 and T-141 are the newest and were reviewed per their tips.


## Additional findings (2026-12-02)

- Pre-existing failure on the integration branch since T-134 (`cea8e3b`): two route-coverage tests in
  `tests/unit/test_quant_composition_independent.py` failed because 8 routes were never documented and the agent
  routes sit outside `/api/v1/actions/`. Fixed here: `docs/API.md` rows (`54a162a`), write count 21/17, agent routes
  checked at `/api/v1/agent/*` (`031408b`).
- GitHub CI did not catch it: `.github/workflows/ci.yml` runs 17 chosen test files on push; the full suite only runs
  on manual dispatch.

## Next action

Owner: integrate task/T-142 (tip after this commit) into `claude/egx-quant-lab-build-xrej1s` and run the
full suite once on the integrated commit in a detached check worktree.
