# T-084 — Owner Guide / Runbook, Licence Inventory & Usable Research Release Record

Status: DONE (integrated locally at `74048416`, not pushed)
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 23:45 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-084   Branch: task/T-084   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (100% offline documentation, licence inventory & CLI AST parity verification)
Frontend checks: not needed (documentation, release inventory, and Python AST check only)

## Goal
Publish the concise owner operations guide and recovery runbook (`docs/OWNER_GUIDE_AND_RUNBOOK.md`), update `docs/REUSE_AND_LICENCES.md` with Finance Bento integration status and campaign candidate packages, and record the usable-research software scope, native toolchain readiness audit, and owner approval gates (`docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md`) with automated AST-checked tests (`tests/unit/test_release_runbook_and_licence_inventory.py`).

## Scope
Editable:
- `docs/OWNER_GUIDE_AND_RUNBOOK.md`
- `docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md`
- `docs/REUSE_AND_LICENCES.md`
- `tests/unit/test_release_runbook_and_licence_inventory.py`
- `docs/tasks/T-084-owner-runbook-and-release-record.md`
Read only: everything else (no changes to CLI implementation, shared Python env, scheduler, or protected data paths).
Out of scope: cross-platform native installer compilation (blocked on host prerequisites), real-investment sign-off, or local branch integration.

## Acceptance
- [x] `docs/OWNER_GUIDE_AND_RUNBOOK.md` documents verified launch scripts, loopback binding, DEMO vs REAL isolation, backup/restore, stopping processes, blocked-input handling, and verified `src/egxlab/cli.py` commands (validated via AST parsing) — proved by `58f478`.
- [x] `docs/REUSE_AND_LICENCES.md` updates Finance Bento status (`T-052`–`T-054`) and records campaign packages (`@playwright/test 1.63.0`, `@axe-core/playwright 4.13.0`, `gs-quant 2.2.5`, `openfigi`, `skfolio`, `dtale`, `csp`, `arelle`, `LEAN`) matching `pyproject.toml` and `web/package.json` — proved by `58f478`.
- [x] `docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md` strictly distinguishes verified software deliverables from unvalidated financial/investment claims, records host packaging blockers, and lists all 8 owner approval gates — proved by `58f478`.
- [x] Zero overlap with `T-071` (`00f39a2`) or `T-037` (`04aded8`), and independent read-only Pro review (`outputs/tasks/T-084/REVIEW_4481084.md`) approved.

## Owner decisions
- 2026-11-13 Completion Checklist Section 11 ("Publish a concise owner guide and recovery/runbook", "Record acceptance and unresolved limitations for the usable research release") and Section 9 ("Finalize dependency/license inventory").
- Host packaging blockers recorded without installing unauthorized toolchains or mutating `egx-py312`.

## Bookkeeping-only paths
This file (`docs/tasks/T-084-owner-runbook-and-release-record.md`) and `outputs/tasks/T-084/REVIEW_4481084.md`. Any future change to docs under test or `tests/unit/test_release_runbook_and_licence_inventory.py` invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-13T22:02:04Z | PASS (3 passed in 0.81s) | `4481084bde6265e195d735b17a4d0c7c9b87f87e` (clean, 0 changed paths) | `python -m pytest tests/unit/test_release_runbook_and_licence_inventory.py -v` | `outputs/tasks/T-084/runs/20261113T220204563Z_58f478_4481084b/stamp.json` |
| 2026-11-13T22:00:48Z | PASS (3 passed in 1.16s) | `ac91a2b8` + pre-commit dirty `6347e3` | `python -m pytest tests/unit/test_release_runbook_and_licence_inventory.py -v` | `outputs/tasks/T-084/runs/20261113T220048219Z_6347e3_ac91a2b8/stamp.json` |
| 2026-11-13T21:56:19Z | FAIL (3 failed in 1.18s — reproduction before docs) | `ac91a2b8` + dirty `d298b9` | `python -m pytest tests/unit/test_release_runbook_and_licence_inventory.py -v` | `outputs/tasks/T-084/runs/20261113T215619017Z_d298b9_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `4481084bde6265e195d735b17a4d0c7c9b87f87e` | Read-only `research` subagent (`Model: pro`, conv `2bbff903`) | 0 blocking; 2 non-blocking/informational notes | **APPROVED** (`outputs/tasks/T-084/REVIEW_4481084.md`) |

## Integration & Acceptance (Batch 5 — Closed)

- Owner-authorized local integration landed `task/T-084` on `claude/egx-quant-lab-build-xrej1s` at `7404841638288792de640729254b4d1eb21deb12` alongside `T-071` (`df1612b2`), `T-079` (`b2efb755`), and `T-083` (`9718c209`).
- Detached acceptance suite on merged `74048416` (`T-083-check`, recorded under `outputs/tasks/T-083/runs/`):
  - `20261114T011428369Z_0c77b3_74048416`: PASS (backend + `--live-data` including `test_owner_runbook_and_release_record.py`, 120 passed, 1 warning)
  - `20261114T012332901Z_f1d69e_74048416`, `20261114T012346209Z_93db78_74048416`, `20261114T012422034Z_f5f4b9_74048416`, `20261114T012438474Z_fdc505_74048416`: PASS (frontend typecheck, 696 Vitest, Vite build, 30 Playwright e2e)
  - `20261114T013301661Z_4d53b4_74048416`: PASS (`pytest -m invariant`: 567 passed, 3 skipped)
  - `20261114T014856558Z_1feb1b_74048416`: PASS (`COMBINED_T071_T079_T083_PASS`)

## Next action
Done locally (not pushed; worktree preserved). Push and worktree cleanup remain separate owner actions.
