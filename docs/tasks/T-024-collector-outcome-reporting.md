# T-024 — Collector outcome reporting: distinguish healthy, degraded and critical runs

Status: REVIEW — candidate prepared and tested, **not installed**, **not accepted**
Writer: WorkBuddy / deepseek-v4.1-flash, since 2026-10-31 16:20 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-024   Branch: task/T-024   Base: 7e3ac45b96928505601987f61f273028aea52dd0
Resources: test-home (no app code runs; the candidate is a PowerShell launcher tested against stub children)
Frontend checks: not needed (no web change)

## Goal

Make the collector's own result distinguish a healthy collection, a degraded one and a critical failure, without
hiding any failed step and without changing what any existing consumer reads.

## Scope

Editable: `docs/tasks/T-024-collector-outcome-reporting.md` (this file), `tests/unit/test_collector_outcome_contract.py`.
Candidate artefact (outside the repository, never installed by this task):
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-024\candidate\Run-Collection.ps1`.

Read only: the installed collector `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1` (its
`Run-Collection.ps1`, `collect.py`, `collect_documents.py`, `build_report.py` and `data\runs\`), the scheduled task
`\EGX-Research-Collector-v1`, `scripts\Run-Market-Pipeline.ps1`, `src\egxlab\market\build.py`,
`src\egxlab\api\status.py`.

Out of scope: count reconciliation (222/223/224), historical backfill, source-access repair (CIB_INDEX, Incapsula,
Yahoo `INSTRUMENT_TYPE_MISMATCH`), the trigger's DST drift, `data\collector.lock`, any change to the scheduled task,
any change to the application repository's code, and installation.

## Acceptance

- [x] An outcome table maps every run to exactly one of healthy / optional-source degraded / degraded market output /
      critical / exception, with a distinct observable result — `outputs\tasks\T-024\candidate\CONTRACT.md` §3.
- [x] The old failures are reproduced against the **installed** launcher, not asserted — matrix scenarios `OLD-*`
      (exit 1 from the documents step alone; exit 0 for a PARTIAL pipeline).
- [x] The repaired script produces the table's results, keeps every failed step with its real exit code, and writes
      every step log — matrix scenarios `NEW-*`, 33/33 PASS.
- [x] Existing consumers still read the record — `tests/unit/test_collector_outcome_contract.py`, 8 passed, PASS stamp.
- [x] Installation and rollback are exact, with the SHA-256 of the files the patch was prepared against —
      `outputs\tasks\T-024\INSTALL.md`.
- [x] A separate reviewer inspected the final candidate — four rounds, `outputs\tasks\T-024\REVIEW.md`. Same model
      family, so **reviewed but not accepted**; the verdict is recorded as `ACCEPT_WITH_NOTES`, never `ACCEPTED`.

## Owner decisions

- 2026-10-31, chat: "Prepare and test a bounded repair to AQR's collector outcome reporting. … This authorises
  preparation and testing only. Do not replace the installed collector, change scheduled tasks, launch collection,
  stop unrelated processes, install dependencies, push or modify another worker's files."
- 2026-10-31, chat: "Do not simply ignore the documents error or turn partial results into success." — so a degraded
  run must not exit 0, and a `PARTIAL` build must not be recorded as a clean step.
- 2026-10-31, chat: "If separate review is unavailable, label the candidate unreviewed rather than claiming acceptance."
- 2026-10-31, chat: "Have a separate reviewer inspect the final candidate and tests."

## Bookkeeping-only paths

This file.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-31 15:25 | PASS (8 passed) | `HEAD 7e3ac45b` + dirty digest, worktree `task/T-024`, resources `test-home`/demo | `python -m pytest tests/unit/test_collector_outcome_contract.py` | `outputs\tasks\T-024\runs\20261031T152559210Z_054229_7e3ac45b\stamp.json` |
| 2026-10-31 15:25 | PASS (33/33) — harness, not a stamp | candidate `c7c3d262…`, installed `9e84f02e…` unchanged after | `powershell -File tests\Invoke-OutcomeMatrix.ps1` | `outputs\tasks\T-024\evidence\matrix.json`, `MATRIX.md` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-31 14:35 Cairo | Task result 1 caused only by `public-document-sample`; `market-pipeline` recorded `exit 0` while its own record says `PARTIAL (exit 2)` | prior operational check | `outputs\aqr_collection_operational_check_20261031\REPORT.md` §4 |
| 2026-10-31 16:40 Cairo | `egxlab.market.build` reads `runs\<latest>\run.json` steps for `public-document-sample`; `egxlab.api.status.collector_runs` derives PARTIAL from any nonzero step — the record cannot be cleaned up | T-024 | `CONTRACT.md` §2 |
| 2026-10-31 17:05 Cairo | The installed `run.json` carries a UTF-8 BOM and `build.py` reads plain UTF-8, so `latest_attempt.exit_code` is always `None`. Pre-existing, documented, deliberately not changed | T-024 | `TEST-EVIDENCE.md` §6 |
| 2026-10-31 17:10 Cairo | The application's run list still reports a degraded-market run as `COMPLETE`; measured with the real reader | T-024 | `evidence\probes.txt` |
| 2026-10-31 17:12 Cairo | A run that dies before the documents step leaves `egx_documents = UNAVAILABLE` under **both** launchers — pre-existing, not introduced here | T-024 | `TEST-EVIDENCE.md` §5 |

## Review

| Reviewed artefact | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `1c17b798…` | independent agent context, same model family | 1 blocking, 3 high, 3 medium, 2 nit | all repaired or answered — `REVIEW.md` round 1 |
| `908a1d40…` | independent agent context, same model family | 2 high, 4 medium | one repaired, one shown pre-existing, one repaired, one argued — round 2 |
| `e48d5656…` | independent agent context, same model family | 1 high, 3 medium, 3 low | all repaired — round 3 |
| `c7c3d262…` (final) | independent agent context, same model family | `ACCEPT_WITH_NOTES`; 1 blocking, 1 high, 2 medium, 2 low, 3 nit, all documentation | all repaired — round 4 |

Not a different client or model, so this does not meet `AGENTS.md`'s review bar. The candidate is reviewed but **not
accepted**.

## Log (newest first)

- 2026-10-31 17:30 T-024 writer: four review rounds closed, documentation aligned to the final hash, matrix 33/33 and
  the reader tests 8/8 green. Not installed, not pushed.
- 2026-10-31 17:15 T-024 writer: final verification review; every note repaired (hashes, counts, BOM rationale, ERROR and
  CRITICAL rows, stamp↔filename test, follow-up warning).
- 2026-10-31 16:50 T-024 writer: third review; parse cut fixed to match lines that are exactly `{`/`}`, nested-outcome
  scenario added, probes made reproducible.
- 2026-10-31 16:30 T-024 writer: second review; three-attempt parse, `launcher_errors` folder, `$egxRunPersisted`.
- 2026-10-31 16:20 T-024 writer: task opened; ID checked unused on every ref; worktree created from `7e3ac45`.

## Next action

Owner reads `outputs\tasks\T-024\INSTALL.md`, checks the installed hash is still `9e84f02e…`, and decides whether to
install the candidate; if yes, follow §2 and §3 there and confirm the installed hash becomes `c7c3d262…` before the next
fire (19:30 Cairo).
