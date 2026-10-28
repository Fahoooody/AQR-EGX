# T-007 — Integration of T-004..T-006 and full repository regression

Status: COMPLETE: T-004..T-006 integrated locally (`7b372d0`); full suite run and classified, 0 failures introduced. No code
changed in this task. Not pushed. Open: D-pending (real-data tests) and the T-008 queue confirmation (owner).
Writer: Claude Code / Opus 5.5 lead (this file only), since 2026-10-28 03:30 Cairo. No code changes are planned. A
regression caused by T-004..T-006 would get its own implementer and reviewer, recorded here.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-007   Branch: task/T-007   Base: `7b372d0efcd815df6cbac6646db269c7bdc18337`
Check worktrees (detached):
- `AQR-EGX-wt\BASE-a699c53-check` at `a699c53`: the pre-work baseline.
- `AQR-EGX-wt\T-007-check` at `7b372d0`: the integrated state.
Resources: test-home
Frontend checks: not run.
- No task in T-004..T-006 changed `web/`.
- The UI takes engine titles, summaries and summary fields from the API and renders them generically (T-005
  `INVENTORY.md` §3–4).
- AGENTS.md requires frontend checks only when a task changes the frontend.
- Running them would need `npm ci` in a worktree (D6). That is not justified by these changes, so they stay
  outstanding for a release-level check.

## Goal
Integrate the accepted T-004, T-005 and T-006 locally, sequentially, under the owner's authorisation. Then run the full
repository test suite on the integrated commit and classify every failure as one of:
- introduced by this work;
- confirmed pre-existing;
- environment/dependency;
- unresolved.

## Owner decisions
- 2026-10-28 (owner, overnight instruction): "I authorise local integration of these scoped tasks after their acceptance
  checks and independent reviews pass, provided existing project rules permit it and preservation checks are
  satisfied. Coordinate integration sequentially. Preserve unrelated work. Run the appropriate checks after integration
  and record the exact tested identity. Then run the full repository test suite using the documented interpreter and
  worktree isolation." "Fix regressions caused by these tasks … Put unrelated or substantial findings into separate task
  records; do not silently expand the work." "do not push."

## Integration record (sequential fast-forwards of `claude/egx-quant-lab-build-xrej1s`; main clean before each)
| # | From -> to | Contains | Preconditions | Post-integration check |
| --- | --- | --- | --- | --- |
| 1 | `a699c53` -> `33ec10d` | T-004 (independent tests, records) + T-005 (EPO repair) | main clean; reviewed `a29a35b` is the last code-changing commit, with a clean PASS; independent re-review ACCEPT; no listener on 8799/8765 | detached `T-005-check` at `33ec10d`: **PASS, 149 passed, 2 xfailed**, `outputs\tasks\T-005\runs\20261028T002659757Z_a57316_33ec10d7` |
| 2 | `33ec10d` -> `7b372d0` | T-006 (study provenance and window rule) | main clean; reviewed `d3fd6ff` is the last code-changing commit, with a clean PASS; independent re-review ACCEPT; no listener | detached `T-006-check` at `7b372d0`: **PASS, 160 passed, 2 xfailed**, `outputs\tasks\T-006\runs\20261028T013239475Z_98ab91_7b372d0e` |

Unrelated work is preserved:
- `claude/bars-asof-instants`, its worktree and `task/T-001..T-003` are untouched.
- The locked, empty `AQR-EGX-wt\T-002` directory is untouched.
- Nothing was pushed.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-007\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-28 01:34 → 02:10 | FAIL, **5 failed, 2788 passed, 4 skipped, 2 xfailed**, 1 warning (36 min 4 s) | **integrated** `7b372d0`, detached `T-007-check`, 0 changed paths | `-ExpectBranch DETACHED -CommandLine "python -m pytest tests -rfE -p no:randomly"` | `runs\20261028T013403814Z_8489c1_7b372d0e` |
| 2026-10-27 23:53 → 2026-10-28 00:34 | FAIL, **5 failed, 2713 passed, 4 skipped**, 1 warning (40 min 41 s) | **baseline** `a699c53`, detached `BASE-a699c53-check`, 0 changed paths | `-ExpectBranch DETACHED -CommandLine "python -m pytest tests -rfE -p no:randomly"` | `runs\20261027T235331754Z_43c202_a699c534` |

## Result on the integrated commit
- Introduced by this work: **0**.
- The integrated run fails exactly the same 5 tests as the baseline. Its `E` assertion lines are byte-identical to
  the baseline's (`diff` of the two run.log files, excluding temp paths: no difference).
- Passed: 2713 → 2788 (+75: the T-004/T-005/T-006 test files).
- xfailed: 0 → 2. These are A1/A2, the preserved published-method conformance evidence.
- Skipped: 4 → 4.

## Failure classification (both runs; all five pre-date T-004..T-006: confirmed pre-existing, environment/data)
None of them touches quant code. They read the owner's live market home or the collector's copy. They need a
separate task to decide how real-data tests should pin moving data (D-pending, below).
| Test | Failure | Class | Evidence |
| --- | --- | --- | --- |
| `test_instrument_kind.py::test_the_collector_copy_of_the_table_is_byte_identical` | The collector's copy (LF) differs from the repo fixture (CRLF checkout) at byte 1 | environment (line endings of an external copy; `core.autocrlf=true`) | baseline run.log L40-52 |
| `test_market_api.py::test_the_whole_real_snapshot_satisfies_its_contracts_through_the_endpoints` | The real built home has no BOND row today: `{'EQUITY','FUND','RIGHTS'}` | environment/data (the owner's live market home changed since the test was written) | run.log L53-73 |
| `test_market_build.py::test_a_failed_component_does_not_hide_a_component_that_succeeded` | `egx_whole_market` is OK, not FAILED | environment/data (live collector state) | run.log L74-90 |
| `test_market_build.py::test_close_times_volume_is_an_estimate_and_never_occupies_the_reported_field` | COMI traded value 449203804.82 ≠ pinned 227167339.33 | environment/data (live snapshot) | run.log L91-107 |
| `test_market_build.py::test_every_card_says_how_its_instrument_type_was_decided` | KeyError 'BOND' (no bond in today's snapshot) | environment/data | run.log L108-126 |

## Open item (not repaired here: unrelated to T-004..T-006, so not silently expanded)
- **D-pending: real-data tests pin facts about live data.** Four tests in `test_market_api.py`/`test_market_build.py`
  assert specific facts about the owner's live built home: a BOND exists, `egx_whole_market` is FAILED, COMI's
  traded value is a pinned figure. They fail whenever the collector refreshes. One test compares the collector's LF
  copy with a CRLF checkout.
- Repairing them changes what real-data tests mean. That is an owner/test-policy decision.
- Recommendation:
  - pin these tests to a frozen copy of one built snapshot (a fixture), instead of the live home;
  - compare the collector copy after normalising line endings.
- Not opened as a task tonight. It is recorded here and in START_HERE.

## Log (newest first)
- 2026-10-28 02:12 UTC lead: integrated full suite FAIL with the same 5 pre-existing failures (identical assertions);
  0 introduced. T-008 (frontier verification) prepared as PROPOSED, not started: no agreed lab-audit queue is recorded.
- 2026-10-28 01:33 UTC lead: full suite started on `7b372d0` in `T-007-check`.

## Next action
Owner:
- confirm the engine-acceptance queue in `docs/tasks/T-008-frontier-independent-verification.md`;
- decide D-pending (how real-data tests pin live data).
