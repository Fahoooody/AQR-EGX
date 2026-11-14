# T-072 — Isolated backup and restore verification

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 20:35 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-072   Branch: task/T-072   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (unit tests use tmp_path; live_data test copies read-only homes into tmp_path without touching the source folders)
Frontend checks: not needed (backend ops/backup/selfcheck and tests only)

## Goal
Complete isolated backup and restore verification (Completion Checklist Section 9, Priority 0): verify representative artifacts, ledger records, source evidence, governed library originals, schema migration compatibility, and recovery from interrupted runs and interrupted backups; fix backup coverage and read-only verification gaps found on disk.

## Scope
Editable:
- `docs/tasks/T-072-backup-restore-verification.md`
- `src/egxlab/ops/backup.py`
- `src/egxlab/ops/selfcheck.py`
- `tests/unit/test_backup_restore_isolated.py`
Read only: everything else; in particular `C:\Users\mofah\Desktop\AQR-EGX\data\research_home_*` (copied read-only to `tmp_path` in the `@pytest.mark.live_data` test per T-021).
Out of scope: changing live scheduled backups, restic remote setup, or integration into the main branch.

## Acceptance
- [x] Restoring a demo/research home preserves `reports`, `registry`, `library` originals (`library.verify` + `library.ask`), `candidate_evidence` blobs, `staging` summaries, and `decisions`, alongside SQLite rows and ledger hash-chain checkpoints — proved by `scripts\verify.ps1 -Task T-072` (`d5a7d2`).
- [x] `backup.verify` handles missing/corrupt `manifest.json`, missing DB file, and path-traversal entries cleanly without raising `FileNotFoundError`/`JSONDecodeError` or creating a 0-byte SQLite file via read-write `sqlite3.connect` — proved by `scripts\verify.ps1 -Task T-072` (`d5a7d2`).
- [x] SQLite schema 001 restores and migrates forward cleanly to 004 without data loss, and an interrupted `STARTED` daily run (plus stale `.writer.lock`) recovers to `COMPLETE` with 1 run and 1 report after restore — proved by `scripts\verify.ps1 -Task T-072` (`d5a7d2`).
- [x] Isolated copy backup/restore verification passes on `research_home_v10`, `research_home_v11_candidate_20261016`, and `review_expansion_v1` under `@pytest.mark.live_data` — proved by `scripts\verify.ps1 -Task T-072` with `--live-data` (`1f30e1`).
- [x] `selfcheck.check_backup_restore` verifies `library.verify` on the restored demo home; default tests pass without touching live data (`test_default_suite_isolation.py` and `-m invariant` pass) — proved by `scripts\verify.ps1 -Task T-072` (`d5a7d2`, `7a6e7f`).
- [x] Independent read-only review obtained and recorded under `outputs/tasks/T-072/REVIEW_e60ffc7.md`.

## Owner decisions
- 2026-11-13 "Start with isolated backup and restore verification if it is still ready. Restore a copy and check representative artifacts, ledger records, source evidence, schema compatibility and recovery from interruption." — `/goal` campaign prompt.
- ID verification 2026-11-13: highest existing task ID checked across branches, worktrees, `docs/tasks/`, and `outputs/tasks/` was `T-071`; `T-072` verified free.

## Bookkeeping-only paths
This file (`docs/tasks/T-072-backup-restore-verification.md`) and `outputs/tasks/T-072/REVIEW_*.md` once added. Every code or test change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:03:35Z | PASS (6 passed — detached acceptance) | `ea9ef8be` (`T-072-check`, `-ExpectBranch DETACHED`, merged `task/T-072`) | `python -m pytest tests/unit/test_backup_restore_isolated.py --live-data -v` | `outputs/tasks/T-072/runs/20261114T010154671Z_d38b78_ea9ef8be/stamp.json` |
| 2026-11-14T01:01:48Z | PASS (52 passed, 1 deselected — detached acceptance) | `ea9ef8be` (`T-072-check`, `-ExpectBranch DETACHED`, merged `task/T-072`) | `python -m pytest tests/unit/test_backup_restore_isolated.py tests/unit/test_default_suite_isolation.py tests/unit/test_selfcheck_verdicts.py tests/invariants/test_pipeline_daily.py -v` | `outputs/tasks/T-072/runs/20261114T010109950Z_f18ac9_ea9ef8be/stamp.json` |
| 2026-11-13T19:01:00Z | PASS (6 passed) | `e60ffc76` (clean) | `python -m pytest tests/unit/test_backup_restore_isolated.py --live-data -v` | `outputs/tasks/T-072/runs/20261113T185922013Z_1f30e1_e60ffc76/stamp.json` |
| 2026-11-13T18:59:09Z | PASS (52 passed, 1 deselected) | `e60ffc76` (clean) | `python -m pytest tests/unit/test_backup_restore_isolated.py tests/unit/test_default_suite_isolation.py tests/unit/test_selfcheck_verdicts.py tests/invariants/test_pipeline_daily.py -v` | `outputs/tasks/T-072/runs/20261113T185840082Z_d5a7d2_e60ffc76/stamp.json` |
| 2026-11-13T18:57:55Z | PASS (564 passed, 3 skipped) | `ac91a2b8` + dirty `7a83b564` (4 paths; same src/tests as `e60ffc76`) | `python -m pytest -m invariant -q -p no:cacheprovider` | `outputs/tasks/T-072/runs/20261113T184548919Z_7a6e7f_ac91a2b8/stamp.json` |
| 2026-11-13T18:45:37Z | PASS (6 passed) | `ac91a2b8` + dirty `7a83b564` (4 paths) | `python -m pytest tests/unit/test_backup_restore_isolated.py --live-data -v` | `outputs/tasks/T-072/runs/20261113T184350370Z_384314_ac91a2b8/stamp.json` |
| 2026-11-13T18:43:39Z | PASS (52 passed, 1 deselected) | `ac91a2b8` + dirty `7a83b564` (4 paths) | `python -m pytest tests/unit/test_backup_restore_isolated.py tests/unit/test_default_suite_isolation.py tests/unit/test_selfcheck_verdicts.py tests/invariants/test_pipeline_daily.py -v` | `outputs/tasks/T-072/runs/20261113T184307099Z_00d4d4_ac91a2b8/stamp.json` |
| 2026-11-13T18:38:56Z | FAIL (3 failed, 2 passed, 1 deselected — reproduction) | `ac91a2b8` + dirty `a58e07c9` (2 paths) | `python -m pytest tests/unit/test_backup_restore_isolated.py -v` | `outputs/tasks/T-072/runs/20261113T183832755Z_349095_ac91a2b8/stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-13 | Initial `backup.COPY_DIRS` omitted `library`, `candidate_evidence`, `staging`, `decisions`, causing `library.verify` to fail on restored copies; `backup.verify` also crashed on corrupt/missing manifest and created 0-byte SQLite files via read-write `sqlite3.connect`; `selfcheck.check_backup_restore` did not check `library.verify`. Fixed in `backup.py` and `selfcheck.py`; isolated live copies `research_home_v10`, `research_home_v11_candidate_20261016`, `review_expansion_v1` all passed backup/verify/restore. | Antigravity / Gemini 4 Hydrogen Medium | `outputs/tasks/T-072/runs/20261113T184350370Z_384314_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `e60ffc7627d7fc0902a58e83979f824d33788abf` | Read-only `research` subagent (`Model: pro`, conv `e0862a1b`) | 0 blocking; 2 low-severity non-blocking defense-in-depth notes (`_safe_rel` null-byte handling, mid-restore cleanup) | **APPROVED** (`outputs/tasks/T-072/REVIEW_e60ffc7.md`) |

## Log (newest first)
- 2026-11-14 03:04 Cairo Antigravity / Gemini 4 Hydrogen Medium: locally integrated `task/T-072` (`ea9ef8be`), detached acceptance PASS (`f18ac9`, `d38b78`); status DONE. Not pushed.
- 2026-11-13 21:12 Antigravity / Gemini 4 Hydrogen Medium: clean-SHA checks (`d5a7d2`, `1f30e1`) and independent read-only review (`APPROVED`, `REVIEW_e60ffc7.md`) recorded; status set to `REVIEW` for owner integration.
- 2026-11-13 20:58 Antigravity / Gemini 4 Hydrogen Medium: fixed `backup.py` and `selfcheck.py`; focused (52 passed), `--live-data` (6 passed), and `-m invariant` (564 passed, 3 skipped) all passed on dirty digest; committing code+tests for clean-SHA verification and read-only review.
- 2026-11-13 20:39 Antigravity / Gemini 4 Hydrogen Medium: wrote reproduction tests in `tests/unit/test_backup_restore_isolated.py` and recorded FAIL stamp `349095` (3 failed, 2 passed).
- 2026-11-13 20:36 Antigravity / Gemini 4 Hydrogen Medium: created worktree task/T-072 at ac91a2b and initialized task record T-072.

## Next action
Owner: decide later whether to push or remove the `T-072` / `T-072-check` worktrees (kept intact under worktree policy).
