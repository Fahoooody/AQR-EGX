# T-022 — Price-candidate default tests portable; frozen v4 artifact checks explicitly selected

Status: IN_PROGRESS
Writer: Qoder Desktop / session default model (requested model unspecified), since 2026-10-30 05:40 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-022   Branch: task/T-022   Base: `dd847287dc44ae72d067a4f3dca245725890c733`
Resources: test-home for every default and integration-selection check (read only where the frozen artifact is read)
Frontend checks: not needed (no `web/` change)

## Goal
Make the default suite independent of the frozen v4 price-candidate folder
(`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_price_integration_candidate_v4_20261016`), preserving the behavioural
coverage with repository-owned synthetic fixtures and keeping the historical-artifact verification as an explicitly
selected, read-only integration check (T-021 follow-up, Low finding 5 and residual).

## Scope
Editable: `tests/unit/test_price_candidate_adapter.py`; `tests/unit/test_candidate_integration.py` (the one test that
reads the same folder through the imported `V4` alias); `tests/unit/test_default_suite_isolation.py`; `tests/conftest.py`
(selection option only); `pyproject.toml` (`markers` entry only); this file; this task's evidence under
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-022\`.
Read only: `src/**` (including `staging.price_candidate`, `api.staging_view`, `cli`), every other test and fixture, the
frozen candidate and its review sibling, all existing evidence, the owner's stores and collector configuration.
Out of scope: any `src/**` change (including the runtime default candidate path), engine mathematics, UI, production-data
writes, collector changes, package installation, integration and push; the frozen candidate and old evidence stay read only.

## Acceptance
- [ ] Default selection over the two affected files passes and demonstrably touches no file under the frozen folder
      (audit-hook run through verify.ps1; the folder itself is not hidden, renamed or deleted).
- [ ] The four frozen-artifact checks still run and pass when explicitly selected (`--frozen-candidate`, folder present).
- [ ] Every original default assertion is either reproduced on synthetic data or retained in the integration check;
      removed/renamed/reclassified node IDs are each accounted for.
- [ ] Negative controls: tampered manifest/file/validation bytes and denied eligibility are refused with nothing staged.
- [ ] Isolation guard passes with no `KNOWN_UNMIGRATED` entry for these files; its option/marker rule is documented.
- [ ] Separate read-only review of the tested commit, or READY FOR REVIEW status stated.

## Owner decisions
- 2026-10-30 (owner, chat): "Complete AQR's remaining price-candidate test-portability repair. … Make the default tests in
  tests/unit/test_price_candidate_adapter.py independent of this external folder … T-021 deliberately left this as a
  separate follow-up. Its review reports three tests that skip when the frozen folder is absent. Preserve their meaningful
  coverage while making them reproducible from the repository." — task message, 2026-10-30.
- 2026-10-30 (owner, chat, boundaries): "No UI changes, engine-mathematics changes, production-data writes, collector
  changes, package installations, integration or push. The external historical candidate and previous audit evidence
  remain read-only." — task message, 2026-10-30.
- 2026-10-30 (owner, chat, demonstration): "Do not rename, delete or temporarily hide the owner's original folder to
  demonstrate this. Use isolated fixtures and an appropriate controlled test arrangement." — task message, 2026-10-30.
- Standing (T-021): no push (D5); no integration without a separate decision.

## Starting evidence (writer, 2026-10-30)
- T-021 `REVIEW_1.md` finding 5 and final-check residual: `test_price_candidate_adapter.py:23,423,431` three `@v4` tests
  skip when the frozen folder is absent; correctly listed in `KNOWN_UNMIGRATED`; follow-up recommended.
- `INVENTORY.md` "Outside the six files": one module, three tests, reported not changed.
- This writer's inventory found a fourth default dependency T-021 did not see: `test_candidate_integration.py` imports
  `V4` from the adapter module and `test_real_v4_clarification_is_computed_read_only` skips on `not V4.exists()` at import
  time, then hashes the whole folder. The guard missed it because it scans path literals and `LIVE_*` names, not an
  imported `V4` alias.
- Both default skip conditions are evaluated at collection/import (`skipif(not (V4 / "HASH_MANIFEST.json").is_file())`,
  `skipif(not V4.exists())`), so even a default run stats the external folder.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-022\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-10-30 05:40 Cairo writer: task opened; ID T-022 checked unused (no task file, branch, worktree or evidence folder);
  worktree from `dd84728`, the integration checkout's clean head; T-021 is an ancestor.

## Next action
Run the baseline collect-only and default selection for the two affected files through verify.ps1 at `dd84728` and save the
stamps for the before/after identity comparison.
