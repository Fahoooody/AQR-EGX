# T-022 — Price-candidate default tests portable; frozen v4 artifact checks explicitly selected

Status: REVIEW (tested commit `fdba4d4`; independent read-only review of `0c0d456` recorded below; awaiting owner decision)
Writer: Qoder Desktop / session default model (requested model unspecified), since 2026-10-30 07:40 Cairo (05:40 UTC)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-022   Branch: task/T-022   Base: `dd847287dc44ae72d067a4f3dca245725890c733`
Resources: test-home for every check; the frozen artifact is only read (copied to tmp), never written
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
- [x] Default selection over the two affected files passes and demonstrably touches no file under the frozen folder
      (audit-hook run through verify.ps1; the folder itself was not hidden, renamed or deleted).
- [x] The four frozen-artifact checks still run and pass when explicitly selected (`--frozen-candidate`, folder present).
- [x] Every original default assertion is either reproduced on synthetic data or retained in the integration check;
      removed/renamed/reclassified node IDs are each accounted for.
- [x] Negative controls: tampered manifest/file/validation bytes and denied eligibility are refused with nothing staged.
- [x] Isolation guard passes with no `KNOWN_UNMIGRATED` entry for these files; its option/marker rule is documented.
- [x] Separate read-only review of the tested commit, or READY FOR REVIEW status stated.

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
- Both default skip conditions were evaluated at collection/import (`skipif(not (V4 / "HASH_MANIFEST.json").is_file())`,
  `skipif(not V4.exists())`), so even a default run stat'ed the external folder.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-022\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-30 19:38 | **PASS, 4 passed, 59 deselected** | `fdba4d4`, 0 changed paths | `-k "eligibility_table or own_return_mask or manifest_digest_and_file_bytes" -v` (negative controls) | `20261030T193813970Z_ea1133_fdba4d4a` |
| 2026-10-30 19:37 | **PASS, 36 passed** (1 Starlette deprecation warning) | `fdba4d4`, 0 changed paths | `python -m pytest tests/unit/test_api_candidates.py tests/unit/test_price_candidate_integration.py -rfEsxX -p no:randomly` (every caller of the changed helper) | `20261030T193757406Z_d7ee3a_fdba4d4a` |
| 2026-10-30 19:37 | **PASS, audit pytest_phase_accesses=0 control_accesses=1** | `fdba4d4`, 0 changed paths | `python …\outputs\tasks\T-022\audit_no_frozen_access.py tests/unit/test_price_candidate_adapter.py tests/unit/test_candidate_integration.py -q` | `20261030T193745510Z_a9cf20_fdba4d4a` |
| 2026-10-30 19:37 | **PASS, 4 passed, 80 deselected** | `fdba4d4`, 0 changed paths | `-m frozen_candidate --frozen-candidate -rfEsxX` on the two files | `20261030T193734233Z_5a3d4b_fdba4d4a` |
| 2026-10-30 19:37 | **PASS, 21 passed** (guard) | `fdba4d4`, 0 changed paths | `python -m pytest tests/unit/test_default_suite_isolation.py -q` | `20261030T193728771Z_3bb6c6_fdba4d4a` |
| 2026-10-30 19:37 | **PASS, 80 passed, 4 deselected** (default) | `fdba4d4`, 0 changed paths | `python -m pytest tests/unit/test_price_candidate_adapter.py tests/unit/test_candidate_integration.py -rfEsxX` | `20261030T193711930Z_f00b33_fdba4d4a` |
| 2026-10-30 19:29 | **PASS, 36 passed** (1 Starlette deprecation warning) | `0c0d456`, 0 changed paths | `python -m pytest tests/unit/test_api_candidates.py tests/unit/test_price_candidate_integration.py -rfEsxX -p no:randomly` (every caller of the changed helper) | `20261030T192957097Z_adeb16_0c0d456d` |
| 2026-10-30 19:29 | **PASS, 4 passed, 59 deselected** | `0c0d456`, 0 changed paths | `-k "eligibility_table or own_return_mask or manifest_digest_and_file_bytes" -v` (negative controls) | `20261030T192932160Z_0f3c2e_0c0d456d` |
| 2026-10-30 19:28 | **PASS, audit pytest_phase_accesses=0 control_accesses=1** | `0c0d456`, 0 changed paths | `python …\outputs\tasks\T-022\audit_no_frozen_access.py tests/unit/test_price_candidate_adapter.py tests/unit/test_candidate_integration.py -q` | `20261030T192851897Z_a8b2a4_0c0d456d` |
| 2026-10-30 19:28 | **PASS, 4 passed, 80 deselected** (frozen artifact still verified) | `0c0d456`, 0 changed paths | `-m frozen_candidate --frozen-candidate -rfEsxX` on the two files | `20261030T192839814Z_dc7432_0c0d456d` |
| 2026-10-30 19:28 | **PASS, 21 passed** (guard) | `0c0d456`, 0 changed paths | `python -m pytest tests/unit/test_default_suite_isolation.py -q` | `20261030T192824208Z_f4d692_0c0d456d` |
| 2026-10-30 19:27 | **PASS, 80 passed, 4 deselected** (default) | `0c0d456`, 0 changed paths | `python -m pytest tests/unit/test_price_candidate_adapter.py tests/unit/test_candidate_integration.py -rfEsxX` | `20261030T192754998Z_23d1bb_0c0d456d` |
| 2026-10-30 05:53 | PASS, 81 collected (before) | detached `8c162f6` in `AQR-EGX-wt\T-022-base-check`, 0 changed paths | same two files, `--collect-only` (node-ID baseline) | `20261030T055356792Z_bdea14_8c162f68` |
| 2026-10-30 05:37 | PASS, 81 passed (before) | `8c162f6`, 0 changed paths | same two files, default selection | `20261030T053741626Z_afce0f_8c162f68` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-30 19:40 UTC | Independent review of `0c0d456` (doc-only delta `e5773f2` verified by `git diff --stat`): READY FOR REVIEW, four Low findings, no blocking finding. Reviewer re-ran the four checks at the reviewed head (own stamps `547a07` default 80/4, `1d68d7` guard 21, `c064e5` frozen 4, `513319` audit 0+1) and confirmed every original assertion is byte-identical by diff, `src` unchanged, and the frozen manifest still `dc143aa5…bcf3` with max mtime 2026-10-16T13:26:17Z. | AQR Auditor (independent, read-only) | task message report; reviewer stamps in `runs\` |
| 2026-10-30 19:41 UTC | Disposition: Low 1 (`LIVE_*` imported under another name is invisible to the guard) documented in the guard's Limits paragraph rather than fixed (cross-module alias resolution is out of proportion); Low 2 (an item carrying both markers counted twice) fixed by keying deselection on item identity; Low 3 (manifest absent now skips rather than errors) accepted as deliberate for an explicitly selected check; Low 4 (the wrapper's protected-external list omits the frozen folder) accepted — `scripts\verify.ps1` is T-001's scope — with the independent digest/mtime check recorded above. Fixes in `fdba4d4`, re-verified by the six `fdba4d4` stamps. | writer | `git show fdba4d4`; stamps `f00b33`,`3bb6c6`,`5a3d4b`,`a9cf20`,`d7ee3a`,`ea1133` |
| 2026-10-30 19:35 UTC | Identity accounting by node id over the baseline and final `run.log`s: 81 before = 77 default IDs preserved + 4 reclassified to `frozen_candidate`; 80 after default = 77 + 3 new; 4 frozen unchanged names. Removed/renamed/orphaned IDs: none. Counts alone were not used. | writer | `runs\20261030T055356792Z_bdea14_8c162f68\run.log`, `runs\20261030T192754998Z_23d1bb_0c0d456d\run.log`, `runs\20261030T192839814Z_dc7432_0c0d456d\run.log` |
| 2026-10-30 19:35 UTC | Reduction from the original artifact: the v4-specific facts stay in the integration checks (pinned manifest bytes `dc143aa5…bcf3`, COMI/INFI 707/709 rows, capture `2026-10-13T17:30`, COMI/INFI mask dates, the 8-key set and LUTS denial, `input_source_file_count == 927`, read-only tree). Default coverage reproduces the general rules with a synthetic candidate: per-history distinct mask sets, `eligibility_table` over every history, a denied close-only use refusing the batch, and a validation record or manifest changed after the digest. No expected hash is regenerated from actual output; synthetic digests are computed from the fixture the test built. | writer | test sources `0c0d456` |
| 2026-10-30 19:35 UTC | Fixture provenance: no new fixture files and no vendor bytes. The existing inline synthetic builder (`make_candidate`) now takes an optional `ids` map for a third key; its `provider_owner` value changed from `egx_collection_v1` to `synthetic_provider` (guard-clean, no collector folder name in synthetic data). The frozen checks copy the artifact to `tmp_path`; only `test_real_v4_…` hashes it, asserting no change. | writer | `git diff 8c162f6 0c0d456 -- tests/unit/test_price_candidate_adapter.py` |
| 2026-10-30 19:35 UTC | Audit method: the wrapper installs `sys.addaudithook` before `pytest.main`, records `open/os.stat/os.listdir/os.scandir/os.rename/os.replace` on the folder subtree, then opens the manifest as a control. Default run: 0 accesses; control: 1. The folder was not hidden, renamed or deleted. | writer | `outputs\tasks\T-022\audit_no_frozen_access.py`, stamp `a8b2a4` |
| 2026-10-30 19:29 UTC | A first `-k` invocation without quoting produced `ERROR: file or directory not found: or`, collected 0 tests and a FAIL stamp (`20261030T192920594Z_f8e784_0c0d456d`). That is a malformed command line, not a test or code failure; it is superseded by `0f3c2e`. | writer | that stamp's `run.log` |
| 2026-10-30 19:35 UTC | `src` unchanged: `git diff --stat dd84728 0c0d456 -- src` is empty; `pyproject.toml` changed only in `markers`. | writer | git |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `0c0d456` (doc-only delta `e5773f2`) | AQR Auditor — independent read-only agent; client/model identity not disclosed to the writer | READY FOR REVIEW, no blocking findings. Low: (1) the guard cannot see a `LIVE_*` constant imported under another name; (2) a test carrying both markers would be reported twice; (3) folder present but manifest absent now skips instead of erroring; (4) a stamp alone does not prove the frozen folder untouched (the wrapper's protected list omits it). | (1) stated in the guard's Limits; (2) fixed in `fdba4d4`; (3) accepted as deliberate (explicitly selected check); (4) accepted (`scripts\verify.ps1` is T-001 scope), independent digest and mtime recorded. Fixes re-verified at `fdba4d4` by `f00b33`,`3bb6c6`,`5a3d4b`,`a9cf20`,`d7ee3a`,`ea1133`. |

## Log (newest first)
- 2026-10-30 19:42 UTC writer: independent review recorded (READY FOR REVIEW, four Low); `fdba4d4` fixes two of them, documents one, accepts one; six checks at `fdba4d4` PASS with 0 changed paths; task back in REVIEW awaiting the owner.
- 2026-10-30 19:35 UTC writer: final stamps on `0c0d456` (default 80/4, guard 21, frozen 4, audit 0 accesses + 1 control, callers 36, negative controls 4); task set to REVIEW; separate read-only review requested.
- 2026-10-30 19:27 UTC writer: `0c0d456` moves four tests to `@pytest.mark.frozen_candidate`, removes the collection-time `skipif` probes, and keeps the artifact checks intact; default selection no longer touches the folder.
- 2026-10-30 05:50 UTC writer: `7488e04` adds three synthetic default tests and extends the manifest counterexample with a post-digest byte change.
- 2026-10-30 07:40 Cairo (05:40 UTC) writer: task opened; ID T-022 checked unused (no task file, branch, worktree or evidence folder); worktree from `dd84728`, the integration checkout's clean head; T-021 is an ancestor.

## Next action
The owner decides whether to integrate `fdba4d4` into `AQR-EGX` (branch `task/T-022`; no push without D5, no integration
without a separate decision). Nothing else is open on the repair.
