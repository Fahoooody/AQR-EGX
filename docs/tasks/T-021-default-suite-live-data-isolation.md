# T-021 — Default test suite isolated from live market data and collector files (from T-020 / T-007 D-pending)

Status: DONE and INTEGRATED LOCALLY (2026-10-28): reviewed (final check of `c230ed3`: ACCEPT); fast-forwarded into `claude/egx-quant-lab-build-xrej1s` (`b889ce4` -> `52117f0`) on the owner's instruction. Not pushed. Full suite rerun on main `9c1a4fa`: **PASS, 2894 passed, 0 failed, 4 skipped, 5 xfailed, 25 live deselected**.
Writer: Claude Code / Opus 5.5 lead (this file only), since 2026-10-28 19:00 Cairo. Code and tests: a Sonnet implementer
subagent (`egx-implementer`), sole code writer in this worktree while it works. Reviewer: a separate Sonnet subagent
(`egx-code-reviewer`), read only, author of nothing it reviews.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-021   Branch: task/T-021   Base: `b889ce4a0986e94eb10e40bfa3ddfe017286099b`
Resources: test-home for every default-suite check. Live checks (opt-in only, see below) read the owner's stores read only.
Frontend checks: not needed (no `web/` or API payload change)

## Goal
Make the default regression suite deterministic and independent of mutable production market data and collector files,
without weakening any behavioural assertion; keep useful live-data checks as explicitly selected integration checks; settle
the collector-copy contract.

## Owner decisions
- 2026-10-28 (owner, chat): "Accept T-020's verification record within its stated limitations. Authorise a separate,
  narrowly scoped test-isolation repair task; select an unused ID after checking current tasks.
  Resolve D-pending as follows:
  1. Default automated regression tests must be deterministic and independent of mutable production market data and collector files.
  2. Replace those dependencies with minimal, provenance-documented fixtures or temporary stores. Preserve the original behavioural assertions; do not weaken tests or simply skip them.
  3. Preserve genuinely useful live-data checks as explicitly selected integration checks with declared resources. They must not run implicitly in the default regression suite.
  4. For the collector-copy failure, first establish the intended contract. If byte identity is required, fix the copying or fixture-generation behaviour and retain byte-exact checks. If equivalent text is intended, justify narrowly scoped newline normalisation. Do not normalise unrelated evidence or fixtures.
  5. Demonstrate that the repaired tests still detect incorrect behaviour, then run focused checks through verify.ps1 and obtain a separate review.
  Use Opus to coordinate, Sonnet to implement and a different Sonnet to review; Haiku may locate evidence. Follow the existing task/worktree and resource protections. Do not modify production stores, collector configuration, engine formulas or numerical acceptance criteria.
  Do not integrate or push under this instruction. Finish with the reviewed repair, actual verification evidence and a recommendation on whether a full-suite rerun is warranted. Keep the OAS conformance issue separately open."
- 2026-10-28 (owner, chat): "Integrate locally" (answer to: integrate task/T-021 locally?).
- Standing: no push (D5); no integration without a separate decision.

## Starting evidence (lead, 2026-10-28)
- T-020 stamp `outputs\tasks\T-020\runs\20261028T135309786Z_ada66f_b889ce4a`, comparison `outputs\tasks\T-020\FAILURE_COMPARISON.md`.
- Test files that read hard-coded paths outside the repository (grep of `tests/`): `tests/unit/test_market_build.py`
  (`REAL` = `outputs\egx_collection_v1\data`), `test_market_api.py` (`REAL_HOME`, `REAL_CAPTURE` under
  `outputs\aqr_market_data_foundation_20261025`), `test_instrument_kind.py` (`COLLECTOR_COPY` under the same folder),
  `test_market_watch.py` (`REAL`), `test_collection_adapter.py` (`REAL`, line 759), `test_collector_bridge.py`
  (`REAL_MANIFEST`). Mentions in docstrings or string literals only (`test_ca_notice.py`, `test_price_candidate_adapter.py`,
  `test_snapshot_session_evidence.py`) read nothing.
- Collector-copy contract (observed): the module docstring states "The collector package carries a byte-identical copy".
  The committed blob `HEAD:tests/fixtures/instrument_kind_cases.json` is LF and its SHA-256
  `acdca821322397dd1ba600588acbb4c63404de6efb1b3ced952366ed459d12c2` equals the collector copy's. The checkout is CRLF
  because `core.autocrlf=true` and `.gitattributes` (`fixtures/** -text`) is anchored at the root and does not cover
  `tests/fixtures/`; `git check-attr -a` reports no attribute on the file. Contract = byte identity; defect = checkout
  conversion, not the copy.

## Scope
Editable: the six test files above; new synthetic fixture files under `tests/fixtures/` (each documented: synthetic, which
real behaviour it models, no vendor data); `tests/conftest.py` (opt-in live selection only); `pyproject.toml` `markers`
entry only; `.gitattributes` (one line for `tests/fixtures/instrument_kind_cases.json` only, plus any new T-021 fixture);
this task's evidence under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-021\`.
Read only: `src/**` (engine and builder code), every other test and fixture, all evidence, the owner's stores
(`outputs\egx_collection_v1`, `outputs\aqr_market_data_foundation_20261025`, `Desktop\AQR-EGX\data`), collector
configuration and schedules.
Out of scope: engine formulas, numerical acceptance criteria and tolerances, the OAS F-M5 issue (stays open), EPO A1/A2.

## Design rules (lead)
1. Every test that reads an external path is either (a) rewritten against a synthetic fixture or `tmp_path` store with the
   same behavioural assertion, or (b) kept unchanged in substance as a live check marked `@pytest.mark.live_data`. Where
   a live check carries value, keep both (a) and (b).
2. Live checks are deselected by default and run only with an explicit option (`--live-data`, added in
   `tests/conftest.py`); each live module declares the external paths it reads in one constant and its docstring. A live
   check must not pin values that the owner's data legitimately changes; it asserts the same rule against the data it reads.
   It only reads; it never writes the owner's stores.
3. No skip replaces a default test. A default test never depends on whether an external path exists.
4. Collector copy: add `tests/fixtures/instrument_kind_cases.json -text` to `.gitattributes`, re-materialise the file from
   its blob, keep a default byte-exact check of the fixture against the pinned SHA-256 (provenance in the test), and keep the
   collector-copy byte comparison as a live check.
5. Mutation demonstration: for every rewritten default test, a recorded mutant (of the code under test, or of the fixture
   where the rule is about the data) that makes it fail; RED stamps through verify.ps1 kept; mutants reverted; the final
   stamps record 0 changed paths beyond the committed state.

## Acceptance
- [x] Inventory of every external-path test with its disposition — artifact `outputs\tasks\T-021\INVENTORY.md`.
- [x] Default focused selection PASS with test-home on a clean commit:
  `verify.ps1 -Task T-021 -CommandLine "python -m pytest tests/unit/test_market_build.py tests/unit/test_market_api.py tests/unit/test_instrument_kind.py tests/unit/test_market_watch.py tests/unit/test_collection_adapter.py tests/unit/test_collector_bridge.py -rfEsxX -p no:randomly"`
- [x] The same selection collects 0 `live_data` tests by default and no default test reads an external path (shown by a
  check that fails when one does).
- [x] Live selection run once with `--live-data` (read only), result recorded whatever it is.
- [x] Mutation RED stamps for the rewritten tests — artifact `outputs\tasks\T-021\MUTATION_LOG.md`.
- [x] Separate review; blocking/high findings resolved.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-021\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-28 18:06 → 19:01 | **PASS (exit 0), full suite: 2894 passed, 0 failed, 4 skipped, 5 xfailed, 0 xpassed, 25 live_data deselected** (3297 s) | integrated main `9c1a4fa`, detached `AQR-EGX-wt\T-021-full-check`, 0 changed paths | `-ExpectBranch DETACHED -CommandLine "python -m pytest tests -rfEsxX -p no:randomly"` (same as T-020) | `runs\20261028T180627428Z_ef9785_9c1a4fa8` |
| 2026-10-28 18:03 | **PASS, 228 passed, 25 live_data deselected; post-integration** | integrated `52117f0`, detached `AQR-EGX-wt\T-021-check`, 0 changed paths | Acceptance default selection + guard, `-ExpectBranch DETACHED` | `runs\20261028T180320117Z_5ddb8e_52117f0d` |
| 2026-10-28 16:56 | PASS, 22 passed, 3 skipped ("live premise absent": newest whole-market attempt succeeded; no BOND kind in build or home), 210 deselected; read only | `c230ed3`, 0 changed paths | six files `-m live_data --live-data` | `runs61028T165611275Z_786f81_c230ed3d` |
| 2026-10-28 16:55 | PASS, 18 passed (guard) | `c230ed3`, 0 changed paths | `tests/unit/test_default_suite_isolation.py` | `runs61028T165547560Z_c4b384_c230ed3d` |
| 2026-10-28 16:54 | **PASS, 210 passed, 25 live_data deselected** (default) | `c230ed3`, 0 changed paths | Acceptance default selection | `runs61028T165453952Z_550649_c230ed3d` |
| 2026-10-28 16:27 | PASS, 210 passed, 24 deselected (reviewer reproduction) | `0329239`, 0 changed paths | Acceptance default selection | `runs61028T162729946Z_23a213_03292398` |
| 2026-10-28 16:08-16:19, 16:3x-16:54 | RED as intended: 32 mutants, 32 killed | mutants on `0329239` / `b24885f` / `c230ed3`, never committed | per `MUTATION_LOG.md` | `outputs\tasks\T-021\MUTATION_LOG.md` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-28 19:05 | Full-suite comparison with T-020 (`b889ce4`) by junit node id (lead script over both `junit.xml`): of T-020's 5 failures, 3 same-named market_build tests now pass on synthetic data and 2 (`test_instrument_kind::test_the_collector_copy_of_the_table_is_byte_identical`, `test_market_api::test_the_whole_real_snapshot_...`) were replaced by renamed default tests (pass) plus live checks (deselected). 12 T-020 ids absent (renamed or moved to live), 31 new ids passed (18 guard, 13 renamed defaults). Skips identical (3 POSIX, 1 symlink); xfails identical (EPO A1/A2, F-M5 x3), 0 xpass; no test that passed in T-020 fails now. Runtime 3297 s vs 4400 s. | lead | stamp above |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `0329239` | Claude Code / separate Sonnet subagent (`egx-code-reviewer`, new instance, author of nothing here); `outputs\tasks\T-021\REVIEW_1.md` | **ACCEPT WITH CHANGES**, no Blocking/High. Medium: live floors lowered (one tautological); Medium (escalated): live checks weaker than originals; Low: guard is a static literal scan; Low: new guard file outside Editable list; Low: `test_price_candidate_adapter.py` `@v4` tests skip without a frozen external folder; Low: fixtures use real public identifiers | Lead rulings R1 restore original floors, R2 original assertion when the data premise holds else a named skip, R3 guard hardening; new guard file approved; price-candidate and wording to follow-up |
| `c230ed3` | same reviewer, final check (reused stamps, no reruns) | **ACCEPT.** R1-R3 hold; src unchanged; dropped Mubasher-page test restored identical; added live test justified; FAIL stamp `c959c6` is a planted mutant | Closed |

## Log (newest first)
- 2026-10-28 19:05 UTC lead: full suite on integrated main PASS (0 failed); the five T-007/T-020 failures are gone from the default run. Expected failures remain nonconformance evidence (OAS F-M5 open; EPO A1/A2).
- 2026-10-28 18:05 UTC lead: integration. Preconditions: main clean at `b889ce4` (ancestor of `task/T-021`, fast-forward); reviewed `c230ed3` is the last code-changing commit (only this file after it) with clean PASS stamps. `git merge --ff-only task/T-021`: `b889ce4` -> `52117f0` (11 files). Post-integration selection PASS (stamp above). Not pushed. `task/T-020`'s record is not on main (separate branch, bookkeeping only). Worktrees `T-021`, `T-021-check` left in place.
- 2026-10-28 lead: final check ACCEPT of `c230ed3`; T-021 DONE. Open, separate: `test_price_candidate_adapter.py` `@v4` external-folder dependency (follow-up proposal, no ID yet); OAS F-M5 stays open. Full-suite rerun not run (owner: no full-suite run under this instruction).
- 2026-10-28 19:00 Cairo lead: task opened on the owner's instruction; ID T-021 checked unused (task files, branches,
  worktrees and evidence folders go up to T-020); worktree from `b889ce4`.

## Next action
Owner: decide whether to push `claude/egx-quant-lab-build-xrej1s` (`9c1a4fa` plus this record); separately, open the follow-up for `test_price_candidate_adapter.py`'s frozen-folder dependency. OAS F-M5 stays open.
