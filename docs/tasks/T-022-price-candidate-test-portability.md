# T-022 — Price-candidate default tests portable; frozen v4 artifact checks explicitly selected

Status: DONE and INTEGRATED LOCALLY (2026-10-31): final code `4c305e8` (independent recheck READY FOR REVIEW) fast-forwarded with its record `a4b9934` into `claude/egx-quant-lab-build-xrej1s` (`dd84728` -> `a4b9934`) on the owner's instruction; post-integration default selection + guard PASS, 103 passed, 4 deselected. Not pushed.
Integrator: Claude Code / Opus 5.5, 2026-10-31 (this record only; no code change)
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
- [x] An explicitly selected frozen check skips only an absent artifact; a present folder without its manifest fails clearly.
- [x] The double-marker deselection and the guard's documented limits are covered and verified.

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
- 2026-10-31 (owner, chat): "Authorise local integration of task/T-022, including final code commit 4c305e8 and its
  bookkeeping record a4b9934. Do not push." Also: reuse the existing frozen-artifact evidence; no repeat live/frozen run
  or full repository suite unless a new change or failure justifies it; leave worktree cleanup for later.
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
| 2026-10-31 07:53 | **PASS, 103 passed, 4 deselected** (81 default + 22 guard; the 4 `frozen_candidate` checks deselected); post-integration | integrated main `a4b9934` (code = `4c305e8`), detached `AQR-EGX-wt\T-022-check`, 0 changed paths | `-ExpectBranch DETACHED -CommandLine "python -m pytest tests/unit/test_price_candidate_adapter.py tests/unit/test_candidate_integration.py tests/unit/test_default_suite_isolation.py -rfEsxX"` | `20261031T075357444Z_812f52_a4b9934e` |
| 2026-10-30 19:49 | **PASS, 5 passed, 59 deselected** | `4c305e8`, 0 changed paths | `-k "eligibility_table or own_return_mask or manifest_digest_and_file_bytes or live_v4_require" -v` (negative controls + frozen contract) | `20261030T194905198Z_f03aa0_4c305e81` |
| 2026-10-30 19:48 | **PASS, MARKER-OVERLAP conftest@e5773f2=fails committed=passes** | `4c305e8`, 0 changed paths | `python …\outputs\tasks\T-022\check_marker_overlap_coverage.py` (differential coverage of the double-marker fix) | `20261030T194857388Z_688abd_4c305e81` |
| 2026-10-30 19:48 | **FAIL, exit 1, MARKER-OVERLAP old=passes new=passes** | `4c305e8`, 0 changed paths | first version of the same script with the wrong baseline commit (`c3e736f`, which already contains the fix); probe error, superseded by `688abd` | `20261030T194840554Z_3cab86_4c305e81` |
| 2026-10-30 19:48 | **PASS, audit pytest_phase_accesses=0 control_accesses=1** | `4c305e8`, 0 changed paths | audit wrapper on the two files, `-q` | `20261030T194816697Z_a66fa5_4c305e81` |
| 2026-10-30 19:48 | **PASS, 4 passed, 81 deselected** | `4c305e8`, 0 changed paths | `-m frozen_candidate --frozen-candidate -rfEsxX` on the two files | `20261030T194811634Z_6c9cda_4c305e81` |
| 2026-10-30 19:47 | **PASS, 22 passed** (guard) | `4c305e8`, 0 changed paths | `python -m pytest tests/unit/test_default_suite_isolation.py -v` | `20261030T194753309Z_8b0c74_4c305e81` |
| 2026-10-30 19:47 | **PASS, 81 passed, 4 deselected** (default) | `4c305e8`, 0 changed paths | `python -m pytest tests/unit/test_price_candidate_adapter.py tests/unit/test_candidate_integration.py -rfEsxX` | `20261030T194736450Z_babbdd_4c305e81` |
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
| 2026-10-30 19:52 UTC | Frozen-check contract: `Candidate.__init__` refuses a present root without `HASH_MANIFEST.json` (`MANIFEST_MISSING`), so absence and incompleteness were made distinct. `live_v4_require` now skips only when the folder is absent and fails with "present but incomplete" when the folder exists without the manifest; the fixture and the integration test both call it. The default test `test_live_v4_require_…` proves both branches on `tmp_path` (monkeypatched module constant), and no other skip route remains in either frozen path. | writer | `src\egxlab\staging\price_candidate.py:90`; `tests\unit\test_price_candidate_adapter.py:494,503`; stamp `f03aa0` |
| 2026-10-30 19:52 UTC | Double-marker coverage: a stub-item test calls the real `pytest_collection_modifyitems`; the differential probe loads the pre-fix conftest (`e5773f2`) and shows the test fails there and passes at `4c305e8`. Without the de-duplication, a both-marker item is reported twice, which the test rejects. | writer | `tests\unit\test_default_suite_isolation.py:176`; `outputs\tasks\T-022\check_marker_overlap_coverage.py`; stamp `688abd` |
| 2026-10-30 19:52 UTC | Guard Limits were checked against `violations()` itself: `"Chat" + "GPT"` missed, env-var-only path missed, `src`-chosen home missed, `live_` helper from a default test missed, aliased `LIVE_*` import missed; `Path.home() / "ChatGPT"` and a path split across ordinary literals are caught. The previous text wrongly listed `Path("C:/Users/...") / "Documents" / ...` and `Path.home()` as uncaught; it now states what the scan actually does. | writer | probes in session; `tests\unit\test_default_suite_isolation.py:18` |
| 2026-10-30 19:52 UTC | Focused independent recheck of `fdba4d4..4c305e8`: READY FOR REVIEW at `4c305e8`; re-ran default (81/4), guard (22), frozen (4/81), and the differential probe with its own stamps `8c8689`, `96aeaf`, `610b37`, `fcb185`; verified the loader's `MANIFEST_MISSING` contract, the absence of any other skip path, and each Limits sentence. One Low wording finding: the frozen-section comment still says uses are only "in a frozen_candidate test or a live_-named fixture", while `live_v4_require` is a live_-named helper; accepted (comment drift, no behaviour change, the real path is never reached in a default run). | AQR Auditor (independent, read-only) | task message report; recheck stamps in `runs\` |
| 2026-10-30 19:48 UTC | The first differential probe used `c3e736f` as the "before" commit, but that commit is *after* the fix, so both sides passed and the script exited 1 (`3cab86`). That is a probe error, not a code failure; rerun against `e5773f2` (`688abd`) shows old=fails, new=passes. | writer | `runs\20261030T194840554Z_3cab86_4c305e81\run.log`, `runs\20261030T194857388Z_688abd_4c305e81\run.log` |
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
| `fdba4d4..4c305e8` (final code `4c305e8`) | AQR Auditor — independent read-only recheck | READY FOR REVIEW at `4c305e8`. One Low: the frozen-section comment says uses are only "in a frozen_candidate test or a live_-named fixture", while `live_v4_require` is a live_-named helper called from a default test (it returns before the real path; that test monkeypatches to `tmp_path`). Verified: the loader's `MANIFEST_MISSING` contract, no other skip route, all three helper branches, the differential double-marker test, and every Limits sentence. | Accepted as comment drift; no behaviour change, `4c305e8` remains the final code-changing commit. |
| `0c0d456` (doc-only delta `e5773f2`) | AQR Auditor — independent read-only agent; client/model identity not disclosed to the writer | READY FOR REVIEW, no blocking findings. Low: (1) the guard cannot see a `LIVE_*` constant imported under another name; (2) a test carrying both markers would be reported twice; (3) folder present but manifest absent now skips instead of erroring; (4) a stamp alone does not prove the frozen folder untouched (the wrapper's protected list omits it). | (1) stated in the guard's Limits; (2) fixed in `fdba4d4`; (3) accepted as deliberate (explicitly selected check); (4) accepted (`scripts\verify.ps1` is T-001 scope), independent digest and mtime recorded. Fixes re-verified at `fdba4d4` by `f00b33`,`3bb6c6`,`5a3d4b`,`a9cf20`,`d7ee3a`,`ea1133`. |

## Log (newest first)
- 2026-10-31 07:55 UTC integrator: integration. Preconditions: main checkout clean at `dd84728`, which is the merge base
  and an ancestor of `task/T-022` (fast-forward still possible; no commits on main since the base); `4c305e8` is the last
  code-changing commit and every one of its seven stamps above is PASS on HEAD `4c305e8` with 0 changed paths (the
  superseded probe FAIL `3cab86` aside); the only later commit `a4b9934` changes this file alone (`git diff 4c305e8 a4b9934`
  outside it is empty). `git merge --ff-only task/T-022`: `dd84728` -> `a4b9934` (6 files), no conflicts. Post-integration
  default selection + guard PASS (stamp `812f52`, same counts as the `babbdd` + `8b0c74` pair at `4c305e8`). Frozen-artifact
  evidence reused, not rerun (`6c9cda` 4 passed, audit `a66fa5` 0 accesses, `f03aa0`); no full suite (owner). Not pushed.
  Worktrees `T-022`, `T-022-base-check`, `T-022-check` left in place.
- 2026-10-30 19:53 UTC writer: `4c305e8` fails an incomplete frozen candidate (absent still skips), adds the differential double-marker coverage and corrects the guard's Limits; seven stamps on it, one (the first probe with a wrong baseline) disclosed as a probe error; focused independent recheck READY FOR REVIEW at `4c305e8`; task stays REVIEW with an integration recommendation.
- 2026-10-30 19:42 UTC writer: independent review recorded (READY FOR REVIEW, four Low); `fdba4d4` fixes two of them, documents one, accepts one; six checks at `fdba4d4` PASS with 0 changed paths; task back in REVIEW awaiting the owner.
- 2026-10-30 19:35 UTC writer: final stamps on `0c0d456` (default 80/4, guard 21, frozen 4, audit 0 accesses + 1 control, callers 36, negative controls 4); task set to REVIEW; separate read-only review requested.
- 2026-10-30 19:27 UTC writer: `0c0d456` moves four tests to `@pytest.mark.frozen_candidate`, removes the collection-time `skipif` probes, and keeps the artifact checks intact; default selection no longer touches the folder.
- 2026-10-30 05:50 UTC writer: `7488e04` adds three synthetic default tests and extends the manifest counterexample with a post-digest byte change.
- 2026-10-30 07:40 Cairo (05:40 UTC) writer: task opened; ID T-022 checked unused (no task file, branch, worktree or evidence folder); worktree from `dd84728`, the integration checkout's clean head; T-021 is an ancestor.

## Next action
Owner: decide when to remove the worktrees `AQR-EGX-wt\T-022`, `T-022-base-check` and `T-022-check` (`git worktree remove`;
branch `task/T-022` stays). Push only on approval (D5).
