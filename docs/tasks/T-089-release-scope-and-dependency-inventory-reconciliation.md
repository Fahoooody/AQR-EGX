# T-089 — Release scope & dependency/licence inventory reconciliation

Status: IN_PROGRESS
Writer: Antigravity / Gemini 4 Hydrogen Medium, 2026-11-14 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-089`   Branch: `task/T-089`   Base: `8866528` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home (repository doc/spec consistency checks only; zero shared installs, zero network)
Frontend checks: not needed (documentation & Python spec test only; no `web/` source changes)

## Goal
Close the remaining Section 9 & Section 11 release-documentation checklist items:
1. Update `docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md` to reflect local Batches 1–6 (`T-071` through `T-086`) landing on `claude/egx-quant-lab-build-xrej1s`, open review candidates (`T-087`, `T-088`, `T-089`), readiness of the integrated build for the owner's real-site walkthrough, and unchanged `NOT VALIDATED` research/execution boundaries.
2. Update `docs/REUSE_AND_LICENCES.md` with a complete Section 9 Reproducible Runtime & Web Package Inventory auditing every runtime and optional package declared in `pyproject.toml` and every production/dev package declared in `web/package.json` with exact version constraints, licences, usage role, and reproducible installation commands.
3. Extend `tests/unit/test_release_runbook_and_licence_inventory.py` so automated CI verifies every dependency in `pyproject.toml` and `web/package.json` is inventoried in `docs/REUSE_AND_LICENCES.md` and `docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md` reflects Batches 1–6 accurately.

## Scope
Editable:
- `docs/tasks/T-089-release-scope-and-dependency-inventory-reconciliation.md` (this file)
- `docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md`
- `docs/REUSE_AND_LICENCES.md`
- `tests/unit/test_release_runbook_and_licence_inventory.py`

Read-only / Untouched:
- Integration branch `claude/egx-quant-lab-build-xrej1s` (candidate will stay at `Status: REVIEW` awaiting separate owner merge approval)
- `pyproject.toml`, `web/package.json`, `web/package-lock.json`, `src/`, `newsdoc/*`, `N-01` (`T-037`)

## Acceptance
- [ ] `docs/REUSE_AND_LICENCES.md` inventories 100% of packages in `pyproject.toml` (`dependencies`, `optional-dependencies`, `dependency-groups`) and `web/package.json` (`dependencies`, `devDependencies`) with licences and reproducible offline/local install instructions.
- [ ] `docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md` accurately separates software checks (Batches 1–6 `T-071`–`T-086` landed locally on `claude/egx-quant-lab-build-xrej1s`, plus reviewed candidates) from owner walkthrough/gate/historical-data validation (`NOT VALIDATED`).
- [ ] `tests/unit/test_release_runbook_and_licence_inventory.py` parses `pyproject.toml` and `web/package.json` programmatically to enforce zero undocumented dependencies, passes cleanly through `scripts\verify.ps1`, and receives independent read-only `research` (`Model: pro`) review.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-089\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review
Pending implementation and verification.
