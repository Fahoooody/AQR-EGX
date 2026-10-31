# T-024 — Collector outcome reporting: distinguish healthy, degraded and critical runs

Status: **READY FOR INTEGRATION** — launcher candidate and application change reviewed, tested and rendered in a real
browser; **not integrated, not installed, not pushed**. Two artefacts, one coordinated deployment (`INSTALL.md` §0).
Writer: WorkBuddy / deepseek-v4.1-flash, since 2026-10-31 16:20 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-024   Branch: task/T-024   Base: 7e3ac45b96928505601987f61f273028aea52dd0
Resources: test-home (the launcher is tested against stub children; the reader tests use synthetic records)
Frontend checks: needed — `npm ci` run once in this worktree's `web\`, then `npm --prefix web run test` and
`npm --prefix web run typecheck` through `verify.ps1`

## Goal

Make the collector's own result distinguish a healthy collection, a degraded one and a critical failure — at the task
result, in the run record, and on the screen that shows it — without hiding any failed step and without changing what
any existing consumer reads.

## Scope

Editable:
- `docs/tasks/T-024-collector-outcome-reporting.md` (this file)
- `src/egxlab/api/status.py` — the run reader
- `web/src/pages/System.tsx` — the collector run card
- `tests/unit/test_collector_outcome_contract.py`, `tests/unit/test_collector_runs_outcome.py`
- `web/src/systemCollector.test.tsx`

Candidate artefact (outside the repository, never installed by this task):
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-024\candidate\Run-Collection.ps1`.

Read only: the installed collector `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1` (its
`Run-Collection.ps1`, `collect.py`, `collect_documents.py`, `build_report.py` and `data\runs\`), the scheduled task
`\EGX-Research-Collector-v1`, `scripts\Run-Market-Pipeline.ps1`, `src\egxlab\market\build.py`,
`src\egxlab\api\contracts.py`, `web/src/schemas.ts`.

Out of scope: count reconciliation (222/223/224), historical backfill, source-access repair (CIB_INDEX, Incapsula,
Yahoo `INSTRUMENT_TYPE_MISMATCH`), the trigger's DST drift, `data\collector.lock`, the BOM and any other document-state
repair (recorded separately in `BOM-NOTE.md`), any change to the scheduled task, and installation.

## Acceptance

Launcher:

- [x] An outcome table maps every run to exactly one of healthy / optional-source degraded / degraded market output /
      critical / exception, with a distinct observable result — `candidate\CONTRACT.md` §3.
- [x] The old failures are reproduced against the **installed** launcher, not asserted — matrix scenarios `OLD-*`.
- [x] The repaired launcher produces the table's results, keeps every failed step with its real exit code, and writes
      every step log — matrix 33/33 PASS.

Application:

- [x] The run reader recognises the new contract — `tests/unit/test_collector_runs_outcome.py`, written first and red
      on the unchanged code (4 of the first 13 failed).
- [x] Historical records without `outcome` read exactly as before — three tests pin the old strings.
- [x] `RUNNING_OR_INTERRUPTED` precedence: a missing completion record does not become a completed `ERROR` — tested, and
      the launcher's own error text is carried in the sentence instead.
- [x] Degraded market output and optional-source degradation are visibly distinguished from healthy completion — the
      card shows PARTIAL with a warning icon and a sentence naming which half is degraded; eight card tests.
- [x] Step exit codes and logs stay available — asserted per step, and the card keeps its "All steps" table.
- [x] Malformed and unknown outcomes never raise and never invent a verdict — six shapes tested.
- [x] Wording, not just parsing — every reader test asserts `status_text` verbatim, and the card tests assert the pill's
      word and the absence of a contradiction.

Both:

- [x] Every affected check re-run through `verify.ps1` — 158 python tests, 342 frontend tests, typecheck, matrix 33/33.
      After the last review fixes only the affected reader suite was re-run (30 passed); the full suites were not re-run
      again, because the delta was comments plus three tests.
- [x] A separate reviewer inspected the combined contract and the changed code — nine rounds, `REVIEW.md`. Round 7
      reviewed `37313ac`; round 8 reviewed `d2bbf6a` as a delta and confirmed it changed no earlier conclusion; round 9
      reviewed `821fe6c` and closed its four notes. `a4fb9da` is comment-only and **unreviewed**.
- [x] The card was rendered in a real browser against synthetic records — healthy, PARTIAL with every step at zero,
      failed, interrupted; pill, explanation, error reason and step list agree in all four. `BROWSER-CHECK.md`,
      `evidence\browser\`.
- [x] `INSTALL.md` carries the final identities, one coordinated deployment order with the temporary state between the
      steps, and a separate rollback for each half.

## Owner decisions

- 2026-10-31, chat: "Prepare and test a bounded repair to AQR's collector outcome reporting. … This authorises
  preparation and testing only. Do not replace the installed collector, change scheduled tasks, launch collection,
  stop unrelated processes, install dependencies, push or modify another worker's files."
- 2026-10-31, chat: "Do not simply ignore the documents error or turn partial results into success."
- 2026-10-31, chat: "If separate review is unavailable, label the candidate unreviewed rather than claiming acceptance."
- 2026-10-31, chat, scope extension: "Teach the app's collection-run reader to recognise the new run.json outcome
  contract. Preserve compatibility with historical records that lack outcome. Preserve RUNNING_OR_INTERRUPTED
  precedence… Ensure degraded market output and optional-source degradation are visibly distinguished from healthy
  completion. Keep actual step exit codes and logs available. Write failing tests first… Verify both the reader result
  and the user-visible wording—not just parsing. Investigate the BOM issue separately… Obtain independent review of the
  final combined reporting contract and changed code. Same-model-family review is allowed; disclose it accurately."
- 2026-10-31, chat, on the card: "Show this run as **PARTIAL**, not COMPLETE or FAILED. Authorised scope extension:
  update the backend status mapping and frontend collection-run card together. Pill: **PARTIAL**. Explanation:
  'Collection finished, but the market output is incomplete.' Preserve the reported reason and step details… Use a
  warning icon and text alongside colour. Keep RUNNING_OR_INTERRUPTED precedence and historical-record compatibility.
  Add focused backend and frontend tests proving this exact case renders PARTIAL. Do not invent a success label to
  avoid touching the frontend. Coordinate file ownership with T-023 before editing shared files. No unrelated redesign
  or installation."

## Bookkeeping-only paths

This file.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-31 17:27 | PASS (131 passed, 12 deselected) — **post-integration, current head** | merge of `task/T-024` into `d7f7336` (T-019 **and** T-023 integrated), merge commit `057b886`, throwaway worktree since removed | `python -m pytest tests/unit/test_collector_runs_outcome.py tests/unit/test_collector_outcome_contract.py tests/unit/test_api_app.py tests/unit/test_market_build.py tests/unit/test_api_saved_question.py` | `outputs\tasks\T-024\runs\20261031T172715744Z_7a17fe_057b886b\stamp.json` |
| 2026-10-31 17:27 | PASS (29 tests) — **post-integration, current head** | merge commit `057b886` | `npm --prefix web run test -- src/systemCollector.test.tsx src/savedQuestion.test.tsx` | `outputs\tasks\T-024\runs\20261031T172740333Z_c46946_057b886b\stamp.json` |
| 2026-10-31 17:25 | PASS (30 passed) | `task/T-024` `a4fb9da` | `python -m pytest tests/unit/test_collector_runs_outcome.py` | `outputs\tasks\T-024\runs\20261031T172527132Z_85d186_a4fb9dad\stamp.json` |
| 2026-10-31 16:22 | PASS (8 passed) — **post-integration** | merge of `task/T-024` into the integration head `6e31b2f`, merge commit `a49b38e` (throwaway worktree, since removed) | `npm --prefix web run test -- src/systemCollector.test.tsx` | `outputs\tasks\T-024\runs\20261031T162221332Z_c25e37_a49b38ed\stamp.json` |
| 2026-10-31 16:21 | PASS (92 passed, 12 deselected) — **post-integration** | merge commit `a49b38e` | `python -m pytest tests/unit/test_collector_runs_outcome.py tests/unit/test_collector_outcome_contract.py tests/unit/test_api_app.py tests/unit/test_market_build.py` | `outputs\tasks\T-024\runs\20261031T162155428Z_379bff_a49b38ed\stamp.json` |
| 2026-10-31 16:15 | PASS (342 tests) | `task/T-024` `37313ac`, worktree, frontend | `npm --prefix web run test` | `outputs\tasks\T-024\runs\20261031T161545392Z_b05ec5_37313ac6\stamp.json` |
| 2026-10-31 16:14 | PASS (158 passed, 13 deselected) | `task/T-024` `37313ac`, worktree | `python -m pytest tests/unit/test_api_app.py tests/unit/test_collection_adapter.py tests/unit/test_market_build.py tests/unit/test_market_outcome.py tests/unit/test_collector_runs_outcome.py tests/unit/test_collector_outcome_contract.py` | `outputs\tasks\T-024\runs\20261031T161450226Z_f918b7_37313ac6\stamp.json` |
| 2026-10-31 16:14 | PASS (27 passed) | `task/T-024` `37313ac` | `python -m pytest tests/unit/test_collector_runs_outcome.py` | `outputs\tasks\T-024\runs\20261031T161430924Z_489325_37313ac6\stamp.json` |
| 2026-10-31 16:08 | PASS (typecheck) | `task/T-024` `f625d6c` | `npm --prefix web run typecheck` | `outputs\tasks\T-024\runs\20261031T160831323Z_16bb42_f625d6c5\stamp.json` |
| 2026-10-31 16:06 | PASS (8 passed) | `task/T-024` `f625d6c` | `npm --prefix web run test -- src/systemCollector.test.tsx` | `outputs\tasks\T-024\runs\20261031T160642925Z_fb3340_f625d6c5\stamp.json` |
| 2026-10-31 15:48 | PASS (33/33) — harness, not a stamp | candidate `c7c3d262…`, installed `9e84f02e…` unchanged after | `powershell -File tests\Invoke-OutcomeMatrix.ps1` | `outputs\tasks\T-024\evidence\matrix.json` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-31 14:35 Cairo | Task result 1 caused only by `public-document-sample`; `market-pipeline` recorded `exit 0` while its own record says `PARTIAL (exit 2)` | prior operational check | `outputs\aqr_collection_operational_check_20261031\REPORT.md` §4 |
| 2026-10-31 16:40 Cairo | `egxlab.market.build` reads `runs\<latest>\run.json` steps; `collector_runs` derived PARTIAL from any nonzero step — the record cannot be cleaned up | T-024 | `CONTRACT.md` §2 |
| 2026-10-31 17:05 Cairo | The installed `run.json` carries a UTF-8 BOM and `build.py` reads plain UTF-8, so the documents exit code is always `None` | T-024 | `BOM-NOTE.md` |
| 2026-10-31 17:10 Cairo | The application's run list reported a degraded-market run as `COMPLETE` — the gap the extension closes | T-024 | `evidence\probes.txt` |
| 2026-10-31 17:12 Cairo | A run that dies before the documents step leaves `egx_documents = UNAVAILABLE` under both launchers — pre-existing | T-024 | `TEST-EVIDENCE.md` §5 |
| 2026-10-31 17:45 Cairo | T-023 is IN_PROGRESS in its own worktree and has changed `contracts.py`, `schemas.ts`, `api.ts`, `app.py` and its own tests. The four paths this task changes are disjoint from all of them, so the branch can be integrated without touching another worker's files | T-024 | `git diff --name-only 7e3ac45 task/T-023` |
| 2026-10-31 18:20 Cairo | The integration branch moved from `7e3ac45` to `6e31b2f` while this task ran (T-019 integrated, `quant/regression.py` and its tests only). The merge of `task/T-024` onto it is clean — 6 files, no conflict — and the post-integration checks pass on the merge commit `a49b38e` | T-024 | the two post-integration stamps above |
| 2026-10-31 19:30 Cairo | T-023 was integrated and its worktrees removed while this task ran, so the integration head is now `d7f7336`. `task/T-024` still merges onto it cleanly (6 files, no conflict) and the affected checks pass on the merge commit `057b886`, including T-023's own saved-question suites. No path is shared between the two tasks | T-024 | the two post-integration stamps above |
| 2026-10-31 19:20 Cairo | The card was rendered by headless Chrome against four synthetic records: healthy → green "All steps exited normally"; PARTIAL with every step at 0 → amber "Partial" and the market sentence, **no** failed-step list; a failed step → amber "Partial", the step list and its exit code + stderr line; interrupted → neutral "Not recorded as finished" with the launcher's error and no liveness claim | T-024 | `BROWSER-CHECK.md`, `evidence\browser\system-page.png`/`.pdf`/`.txt`, `api-system.json` |

## Review

| Reviewed artefact | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| launcher `1c17b798…` | independent agent context, same model family | 1 blocking, 3 high, 3 medium, 2 nit | repaired — `REVIEW.md` round 1 |
| launcher `908a1d40…` | independent agent context | 2 high, 4 medium | one repaired, one shown pre-existing — round 2 |
| launcher `e48d5656…` | independent agent context | 1 high, 3 medium, 3 low | repaired — round 3 |
| launcher `c7c3d262…` (final) | independent agent context | ACCEPT_WITH_NOTES, all documentation | repaired — round 4 |
| app `ee31b0e` | independent agent context | NEEDS_FIX, 2 high, 4 medium, 4 low | repaired — round 5 |
| app `f625d6c` | independent agent context | NEEDS_FIX, 2 high, 2 medium, 4 low | repaired — round 6 |
| app `37313ac` | independent agent context | ACCEPT_WITH_NOTES, 1 medium, 5 low, 2 nit | repaired in `d2bbf6a` |
| app `d2bbf6a` **vs `37313ac`** | independent agent context | ACCEPT_WITH_NOTES, 3 low, 2 nit; **no earlier conclusion changed** | repaired in `821fe6c` |
| app `821fe6c` | independent agent context | ACCEPT_WITH_NOTES, 3 comment/bookkeeping notes | repaired in `a4fb9da`, comment-only and **unreviewed** |

Same model family, so this does not meet `AGENTS.md`'s "different client or model" bar. Each round ran in a separate
agent context with no access to the writer's reasoning; participation was real, and what it cannot claim is a different
client or model. The work is therefore **reviewed and ready for integration, not "accepted"** — acceptance is the
owner's, and `a4fb9da` is comment-only and unreviewed.

## Log (newest first)

- 2026-10-31 19:40 T-024 writer: browser evidence recorded for all four card states; `INSTALL.md` rewritten as one
  coordinated deployment (application first, launcher second) with the temporary state between the steps; task moved to
  READY FOR INTEGRATION. Nothing integrated, installed, pushed or scheduled.
- 2026-10-31 19:05 T-024 writer: round 9 notes applied (blank state is not a verdict, non-boolean `published`, a
  CRITICAL all-failed test) and round 8's four notes closed with discriminating tests.
- 2026-10-31 18:55 T-024 writer: round 8 reviewed `d2bbf6a` as a delta — no earlier conclusion changed.
- 2026-10-31 18:20 T-024 writer: scope extension closed — reader, card and 35 new tests green; documentation aligned.
- 2026-10-31 18:10 T-024 writer: round 7 notes applied (one error sentence, strict `published`, accurate docstrings),
  suites re-run.
- 2026-10-31 17:55 T-024 writer: round 6 fixes — a crash keeps its reason, the card stops claiming liveness.
- 2026-10-31 17:40 T-024 writer: round 5 fixes — derived sentences, unverified wording, fixture exit codes, FAILED card
  tests.
- 2026-10-31 17:20 T-024 writer: reader and card implemented against failing tests; `npm ci` run once in the worktree.
- 2026-10-31 17:10 T-024 writer: T-023 overlap checked before editing; no shared path.
- 2026-10-31 17:00 T-024 writer: owner authorised the scope extension and chose PARTIAL with the market sentence.
- 2026-10-31 16:20 T-024 writer: launcher candidate finished at REVIEW; task file opened; ID checked unused on every ref.

## Next action

Owner deploys, in this order, from `INSTALL.md`: **step 1** — integrate `task/T-024` (head `a4fb9da`) into the branch the
main checkout has checked out, `npm ci` + `npm run build` in `web\`, restart the application; **step 2** — check the
installed launcher hash is still `9e84f02e…`, then replace it per §3 and confirm `c7c3d262…`. Between the steps nothing
visible changes and the task still reports 1; after step 2 the next run should report 2 with the documents step still
failing. Roll either half back independently per §6.
