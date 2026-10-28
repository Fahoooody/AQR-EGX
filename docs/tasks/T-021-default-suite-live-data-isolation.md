# T-021 — Default test suite isolated from live market data and collector files (from T-020 / T-007 D-pending)

Status: IN_PROGRESS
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
- [ ] Inventory of every external-path test with its disposition — artifact `outputs\tasks\T-021\INVENTORY.md`.
- [ ] Default focused selection PASS with test-home on a clean commit:
  `verify.ps1 -Task T-021 -CommandLine "python -m pytest tests/unit/test_market_build.py tests/unit/test_market_api.py tests/unit/test_instrument_kind.py tests/unit/test_market_watch.py tests/unit/test_collection_adapter.py tests/unit/test_collector_bridge.py -rfEsxX -p no:randomly"`
- [ ] The same selection collects 0 `live_data` tests by default and no default test reads an external path (shown by a
  check that fails when one does).
- [ ] Live selection run once with `--live-data` (read only), result recorded whatever it is.
- [ ] Mutation RED stamps for the rewritten tests — artifact `outputs\tasks\T-021\MUTATION_LOG.md`.
- [ ] Separate review; blocking/high findings resolved.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-021\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-10-28 19:00 Cairo lead: task opened on the owner's instruction; ID T-021 checked unused (task files, branches,
  worktrees and evidence folders go up to T-020); worktree from `b889ce4`.

## Next action
Implementer: produce `INVENTORY.md`, then implement per the design rules.
