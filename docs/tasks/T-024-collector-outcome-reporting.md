# T-024 — Collector outcome reporting: distinguish healthy, degraded and critical runs

Status: **DONE (2026-10-31) — deployed; first scheduled run under the new launcher NOT YET OBSERVED.** Every acceptance
item below was already met at READY FOR INTEGRATION; the owner then authorised integration, rebuild and installation of
the reviewed candidate (Owner decisions). **Step 1 (application):** merged `--no-ff` as `731566b` onto `d7f7336` (T-019
and T-023 kept), no conflict; post-integration checks PASS on `731566b` in detached `AQR-EGX-wt\T-024-check`;
`web\dist` rebuilt from it with the existing `node_modules`. **Step 2 (launcher):** installed 2026-10-31 17:38:25 UTC,
`9e84f02e…1dd49` → `c7c3d262…57c966`, backup
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\backups\20261031T173825Z_pre_outcome_reporting\`.
**Pending observation, not an acceptance item:** the scheduled run of 2026-11-01 19:30 Cairo is the first end-to-end
run of the new launcher (expected task result 2 while CIB_INDEX stays blocked, `INSTALL.md` §5). Not pushed.
Writer: WorkBuddy / deepseek-v4.1-flash, since 2026-10-31 16:20 Cairo, through READY FOR INTEGRATION (last state
committed at `00b6766`, clean tree); **integration, deployment and this record by Claude Code / claude-opus-5-5,
owner-named deployer, 2026-10-31 19:31 Cairo** — no application or launcher code written by it; **post-deployment review
record and documentation close-out by Qoder Desktop, owner-instructed in chat, 2026-10-31 20:38 Cairo — the host does
not expose its model to that agent, so independence is claimed at client level only (a different client than WorkBuddy
or Claude Code, model identity unknown, not asserted) — bookkeeping and delivery documents only, no code written by it.
One active writer.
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

- 2026-10-31, chat, **deployment decision**: "Complete T-024's coordinated local deployment. This authorises
  integration, rebuilding the app and installing the reviewed launcher candidate. Do not push or change the scheduled
  task. … Do not launch a live collection merely to validate installation. Mark scheduled end-to-end behaviour as
  awaiting the next normal run. … No unrelated fixes, dependency upgrades, production database edits, worktree cleanup
  or push."

## Bookkeeping-only paths

This file.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-31 17:38 | **INSTALLED** — deployment record, not a stamp | installed launcher `9e84f02e681035bfbdfcb92a799abf4f306e7470c2b810c6746fef27cee1dd49` (= INSTALL.md's expected original) → backup hash identical → `c7c3d2624f2acbcc5fc6af373a135f73a2d26b0a035340a42251cdbbf857c966` (= tested candidate); collector idle (task Ready, 0 collector processes) | `Copy-Item` per `INSTALL.md` §3; afterwards a **parse-only** syntax check (`[Parser]::ParseFile`, 0 errors; the four parameters the task passes all declared), no `:Zone.Identifier` stream (RemoteSigned will not block it), and the task's action, arguments, working directory and trigger identical to the pre-change capture. `-DryRun` **not** run (the owner asked for a syntax check without executing the launcher) | backup folder `…\egx_collection_v1\backups\20261031T173825Z_pre_outcome_reporting\` (`Run-Collection.ps1`, `SHA256SUMS.txt`, `POST_CHANGE_SHA256SUMS.txt`) |
| 2026-10-31 17:35 | **BUILT** — frontend, not a stamp | main checkout at `731566b`, `web/package.json` + lockfile unchanged since base, existing `node_modules` (no `npm ci`) | `npm --prefix web run build` → `assets/index-BqqAElb4.js` (sha256 `716572b784952f42…`), contains the T-024-only card sentence and T-023's *Saved questions*; served over HTTP with the same hash after restart (demo instance, port 8801) | — |
| 2026-10-31 17:34 | PASS (363 tests, 29 files) — **post-integration, frontend** | HEAD `731566b` (integrated), detached, 0 changed paths; `npm ci` in `T-024-check\web` | `npm --prefix web run test` | `outputs\tasks\T-024\runs\20261031T173437548Z_b4a03e_731566bd\stamp.json` |
| 2026-10-31 17:34 | PASS (typecheck) — **post-integration** | HEAD `731566b`, detached, 0 changed paths | `npm --prefix web run typecheck` | `outputs\tasks\T-024\runs\20261031T173423901Z_5314b5_731566bd\stamp.json` |
| 2026-10-31 17:33 | PASS (175 passed, 1 warning) — **post-integration, T-023 + T-019 suites on the merged tree** | HEAD `731566b`, detached, 0 changed paths; **warning: external protected locations changed during the run** — the scheduled 19:30 Cairo collection was running and writes both | the four saved-question suites + the three regression suites, `-p no:randomly` | `outputs\tasks\T-024\runs\20261031T173334909Z_e329bd_731566bd\stamp.json` |
| 2026-10-31 17:33 | PASS (161 passed, 13 deselected, 1 warning) — **post-integration, the recorded 158-test selection** (now 161 with round-9 tests) | HEAD `731566b`, detached, 0 changed paths | `python -m pytest tests/unit/test_api_app.py tests/unit/test_collection_adapter.py tests/unit/test_market_build.py tests/unit/test_market_outcome.py tests/unit/test_collector_runs_outcome.py tests/unit/test_collector_outcome_contract.py` | `outputs\tasks\T-024\runs\20261031T173308011Z_b7d9ed_731566bd\stamp.json` |
| 2026-10-31 17:32 | PASS — import resolution, post-integration | HEAD `731566b`, detached, 0 changed paths | `python -c "import egxlab.api.status,egxlab.api.app,egxlab.research.question,egxlab.quant.regression;…"` → both printed paths inside `T-024-check\src` | `outputs\tasks\T-024\runs\20261031T173259960Z_8d347d_731566bd\stamp.json` |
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
| app `821fe6c` | independent agent context | ACCEPT_WITH_NOTES, 3 comment/bookkeeping notes | repaired in `a4fb9da`, comment-only and **unreviewed** (since reviewed — next row) |
| deployed state — merge `731566b`, installed launcher `c7c3d262…`, `web\dist` `716572b7…`, delivery docs, and the `a4fb9da` diff | **Qoder Desktop / model not exposed by the host — different client (verified as a different product, not merely a different account or agent name); no model-diversity claim** | ACCEPT_WITH_NOTES: identities re-verified current; outcome table, RUNNING_OR_INTERRUPTED precedence, historical compatibility and card labels checked against the merged code and the installed file; notes — stale README/INSTALL status lines, backup folder without README, an overly broad CRLF/hash sentence, `task/T-024` now equals the integration head | notes 1-3 closed by the 20:38 documentation entry and the corrected delivery documents; note 4 recorded as benign; `a4fb9da` independently read and confirmed comment-only. Report: `outputs\tasks\T-024\QODER-POSTDEPLOY-REVIEW.md`; `REVIEW.md` kept unchanged |

Same model family, so this does not meet `AGENTS.md`'s "different client or model" bar. Each round ran in a separate
agent context with no access to the writer's reasoning; participation was real, and what it cannot claim is a different
client or model. The work is therefore **reviewed and ready for integration, not "accepted"** — acceptance is the
owner's, and `a4fb9da` is comment-only and unreviewed.
**At deployment (2026-10-31):** the owner authorised installing "the reviewed launcher candidate" with this disclosure in
the record; the review bar above is unchanged by that. `a4fb9da` was read in full against `821fe6c` by the deployer and
is two docstring edits — no executable line changed — so no further focused review was required by the owner's rule.
**Post-deployment (2026-10-31 20:38 Cairo):** the AGENTS.md different-client requirement is met by the Qoder Desktop
review of the deployed state recorded in the table above — a different client (disclosed as such; its model is not
exposed by the host, so model diversity is not claimed, and diversity is not inferred from an account or agent name).
It independently read the `a4fb9da` diff and confirmed it comment-only, closing the last unreviewed artefact on the
branch. This closes the review-process gap; **operational closure is separate and still pending** — the first scheduled
run under the new launcher has not been observed, and owner acceptance remains the owner's.

## Log (newest first)

- 2026-10-31 20:38–20:45 Cairo documentation close-out and review record (owner-instructed in chat, local only, no
  push; **Qoder Desktop** — host does not expose its model, so this claims client-level independence only, not model
  diversity; no code written by it). **Review:** recorded the Qoder post-deployment review — **ACCEPT_WITH_NOTES** over
  the deployed state, report saved at `outputs\tasks\T-024\QODER-POSTDEPLOY-REVIEW.md`; the original nine-round evidence
  in `REVIEW.md` is preserved unchanged. It re-verified the deployed identities against current state (merge `731566b`,
  bookkeeping `9a88796`, installed launcher `c7c3d262…` byte-identical to the tested candidate with only a `:$DATA`
  stream, backup original `9e84f02e…`, blob identity of the merged code to the reviewed branch, `web\dist`
  `716572b7…` referenced by `dist/index.html`, post-integration PASS stamps on `731566b`), checked the outcome table,
  RUNNING_OR_INTERRUPTED precedence, historical-record compatibility and card labels against the merged code and the
  installed launcher, and read the previously-unreviewed `a4fb9da` diff in full — two docstrings, no executable line.
  **Documents corrected:** `outputs\tasks\T-024\README.md` and `INSTALL.md` status now say deployed, the procedure kept
  as historical instructions, the pre-install `9e84f02e…` expected-value in §1 marked as the pre-install state distinct
  from the currently installed `c7c3d262…`; the overly broad "four hashes are of the CRLF checkout" sentence is
  corrected in the deployment entry above. The protected backup folder was **not touched** (its refused README stays
  refused); its location and the rollback instructions are linked from the delivery index instead.
  **No** code change, rebuild, test re-run, install, dry run, schedule change, worktree removal or push — this commit is
  bookkeeping-only (task file), so no new stamp is required by AGENTS.md.
  **Operational position at close-out (20:38 Cairo):** the first scheduled run under the new launcher had **not
  happened** — task Ready, LastRun 2026-10-31 19:30:01 (pre-install, old launcher, LastTaskResult 1, next fire
  2026-11-01 19:30), newest record `20261031T173003241Z` without an `outcome` field, no `data\launcher_errors\`. The
  app-side reader was not exercised against the real collector because no `outcome`-bearing record exists yet; the
  installed file has never executed in production. Software acceptance is separate from this pending operational
  verification; the exact observation action is in Next action.

- 2026-10-31 19:31–19:40 Cairo deployment (owner-authorised in chat, local only, no push; Claude Code /
  claude-opus-5-5). **Preconditions:** main checkout clean on `claude/egx-quant-lab-build-xrej1s` at `d7f7336`;
  `task/T-024` clean at `00b6766`; `a4fb9da` vs the round-9-reviewed `821fe6c` read in full — one docstring in
  `status.py` and one test docstring, **no behaviour change**, so no further review was needed; `3d9414c` and `00b6766`
  touch only this file. INSTALL.md's four file hashes are of the CRLF checkout and match the worktree files exactly
  (two blobs differ only by line endings). **[Corrected at the 2026-10-31 post-deployment review — measured
  distinction: only the `status.py` and `System.tsx` hashes are the CRLF working bytes, identical in both checkouts;
  the two test-file hashes are the task worktree's *LF* bytes — the main checkout's CRLF copies hash
  `88365636…`/`E3CC8076…`, differing by line endings only. All four blobs are identical to the reviewed branch, so the
  identity claim itself holds; the blanket "of the CRLF checkout" wording did not.
  `outputs\tasks\T-024\QODER-POSTDEPLOY-REVIEW.md` note 3.]** **Step 1:** T-024's six paths disjoint from everything integrated since
  `7e3ac45` (`git merge-tree` clean) → `git merge --no-ff` = `731566b`, no conflict, so no resolution to review; T-024's
  paths byte-identical to the branch. Post-integration checks (rows above) all PASS. `web\dist` rebuilt with the existing
  dependencies. **Running app identified before restarting:** the only `egxlab … app` process was this session's own
  demo instance on 8801 (disposable home `demo-home-t023`, PIDs 23420/68784); no real-mode app was running, none was
  started, and nothing else was stopped. That instance was restarted through `scripts\egx_app.cmd` and serves the new
  bundle. The scheduled collection's own `market build` step (main checkout) imports no T-024 module, so the merge during
  that run could not affect it. **Step 2:** the scheduled run was in progress at 19:32 (task Running since 19:30:01,
  launcher PID 33288); waited read-only, without touching the schedule, until it ended at ~19:37 (task Ready, last
  result 1 — the old launcher's expected result; next fire 2026-11-01 19:30). Two install attempts aborted in their
  own pre-checks before any write (a `h` alias collision, then PowerShell's case-insensitive `$cand`/`$CAND`); the
  installed hash and the absence of a backup folder were confirmed after each. Third attempt: hashes as in *Checks*,
  installed 17:38:25 UTC. **Not done:** the backup-folder `README.md` that `INSTALL.md` §3 asks for was refused by this
  repository's `protect_paths` hook (collector output is read only), and was not forced; its content is this entry and
  the rollback below. No dry run, no live collection, no scheduled-task change, no push; `T-024` and `T-024-check`
  worktrees retained.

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

**Observe the first scheduled run under the new launcher — exact read-only action, for after 2026-11-01 19:30 Cairo
(17:30 UTC) has completed** (task `Ready`, no `Run-Collection` process):
1. `Get-ScheduledTask -TaskName EGX-Research-Collector-v1 | Get-ScheduledTaskInfo` — confirm `LastRunTime` is
   2026-11-01 19:30 and record `LastTaskResult` as found.
2. Read `…egx_collection_v1\data\runs\<newest stamp>\run.json`: `outcome.state`, `outcome.exit_code`, `finished_at_utc`,
   `steps[].exit_code`; if no new run directory exists, check `data\launcher_errors\`.
3. Cross-check the pipeline's own printed record and the snapshot's `egx_documents` component against the step records.
4. Open the System page against the real home and read the card's pill and sentence for the new run.
**Classify the evidence actually produced against the outcome table (`CONTRACT.md` §3, `INSTALL.md` §5) — do not treat
any exit code as the expected one.** The documented expectation while CIB_INDEX stays blocked is result **2** /
`DEGRADED_OPTIONAL_SOURCE` with the documents step still failing, but a different observed state is a finding to record
and diagnose, not to force into the table. Until this observation is recorded in this file, end-to-end behaviour is
unobserved and the task stays "deployed, operationally unverified". Owner, separately: any push (D5); whether to remove
the `T-024` and `T-024-check` worktrees; the four follow-ups in `INSTALL.md` §8.

**Rollback**, each half independent (`INSTALL.md` §6):
- launcher — `Copy-Item C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\backups\20261031T173825Z_pre_outcome_reporting\Run-Collection.ps1 C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\Run-Collection.ps1 -Force`,
  then expect `9e84f02e681035bfbdfcb92a799abf4f306e7470c2b810c6746fef27cee1dd49`; do it while the task is not Running;
- application — revert the merge `731566b` on the integration branch (`git revert -m 1 731566b`, a new commit), rebuild
  `web\dist`, restart the app.

The deployment order as prepared, kept as written: **step 1** — integrate `task/T-024` (head `a4fb9da`) into the branch the
main checkout has checked out, `npm ci` + `npm run build` in `web\`, restart the application; **step 2** — check the
installed launcher hash is still `9e84f02e…`, then replace it per §3 and confirm `c7c3d262…`. Between the steps nothing
visible changes and the task still reports 1; after step 2 the next run should report 2 with the documents step still
failing. Roll either half back independently per §6.
