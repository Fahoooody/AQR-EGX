# T-089 — Release scope & dependency/licence inventory reconciliation

Status: REVIEW (awaiting owner local merge approval; code a1c474e, not merged, not pushed)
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
- [x] `docs/REUSE_AND_LICENCES.md` inventories 100% of packages in `pyproject.toml` (`dependencies`, `optional-dependencies`, `dependency-groups`) and `web/package.json` (`dependencies`, `devDependencies`) with licences and reproducible offline/local install instructions.
- [x] `docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md` accurately separates software checks (Batches 1–6 `T-071`–`T-086` landed locally on `claude/egx-quant-lab-build-xrej1s`, plus reviewed candidates) from owner walkthrough/gate/historical-data validation (`NOT VALIDATED`).
- [x] `tests/unit/test_release_runbook_and_licence_inventory.py` parses `pyproject.toml` and `web/package.json` programmatically to enforce zero undocumented dependencies, passes cleanly through `scripts\verify.ps1`, and receives independent read-only `research` (`Model: pro`) review.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-089\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T13:06:15Z | PASS (3 passed) | `a1c474e7` (0 changed paths) | `python -m pytest tests/unit/test_release_runbook_and_licence_inventory.py -q` | `20261114T130615101Z_441551_a1c474e7` |
| 2026-11-14T12:48:59Z | PASS (3 passed) | `74f78124` (0 changed paths) | `python -m pytest tests/unit/test_release_runbook_and_licence_inventory.py -q` | `20261114T124859727Z_5b3145_74f78124` |
| 2026-11-14T12:46:20Z | FAIL (RED baseline) | `88665287` + 2 changed paths | `python -m pytest tests/unit/test_release_runbook_and_licence_inventory.py -q` | `20261114T124620497Z_be11e0_88665287` |

## Review
- Round 1 review of `74f78124` (conversation `00757039`): `CHANGES_REQUIRED` (swapped `T-085`/`T-086` descriptions & endpoint/review citations in `docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md`, plus missing task doc checks table). Fixed in `a1c474e7`.
- Round 2 re-review of `a1c474e7` (conversation `00757039`, `research`, `Model: pro`): **APPROVED** (`2026-11-14T13:10:21Z`, re-ran `pytest -v` -> 3 passed in 0.94s, 0 changed paths). Recorded in `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-089\REVIEW_a1c474e.md`.
