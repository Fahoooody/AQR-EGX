# T-070 — Engine Settings: read-only view of what each run pinned

Status: DONE
Writer: Claude Code / Opus 5.5 (director); implementation by egx-implementer / Sonnet, since 2026-11-11 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-070   Branch: task/T-070   Base: dac5566
Resources: test-home (unit and API tests use their own temporary homes; the e2e check seeds its own DEMO home; never port 8799)
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, vitest, build and e2e through verify.ps1.

## Goal
Engine Settings slice 6. The checklist asks to "pin the engine version and settings to each run" and show it. A read-only
section on Data & system lists recent daily reports and research trials with exactly what each one recorded about its
engine and settings, so the owner can see which fee profile, rules and code a result came from, and where a run pinned
nothing. Nothing is recomputed from today's settings: every value shown comes from the stored record, and a field the
record does not hold reads "not pinned", never blank, zero or today's value.

What the records hold today (scout of dac5566; to be confirmed against source by the implementer):
- Daily report (`pipeline.py` body, ~619-648): `run_id`, `as_of_session`, `issued_at`, `mode`, `profile` (risk profile id,
  version), `cost_model` = the fee profile's full `describe()` terms, `inputs.rule_ids` (ids only, no versions),
  `inputs.approval_id`, `strategy`, `numeric_hash`. It holds no rules-in-force versions and no code revision.
- Research trial (`C.TrialRecord`, `registry.record_trial`): `config_hash`, `code_revision`, `data_hash`,
  `universe_version`, `rule_versions` (ids), `seed`, `split_spec`, config `cost_profile`/`broker`/`broker_plan`; DR-009
  trials also carry a continuous policy with `rules_in_force` (incl. `COST_PROFILE=<id>@sha16`).

## Design
- `GET /api/v1/engine-settings/run-pins` (read-only, same service pattern as `/engine-settings/fee-profiles`), returning
  the most recent 30 daily reports and 30 research trials. Each pinned item is a field object
  `{value: string | null, state: "pinned" | "derived" | "not_pinned" | "unknown", note: string | null}`:
  - `pinned`: the value is stored in the record as shown.
  - `derived`: computed only from stored values, with the rule in `note`. One use: a daily report's fee identity
    `<profile_id>@<content_hash(cost_model)[:16]>`, the same function as `definition.cost_identity`, so it can be compared
    with the identities on the fee-profile list. It must equal `cost_identity(profile)` for a report made under that
    profile (tested exactly).
  - `not_pinned`: the record has no such field (e.g. a daily report's rule versions and code revision).
  - `unknown`: the record holds an explicit unknown value (e.g. `code_revision` "unknown").
- UI: a "Run settings" section on Data & system (`web/src/pages/System.tsx`, beside "Fee profiles" and "Fee estimate"),
  two tables, words for states ("Not pinned", "Unknown", "Derived from the recorded fee terms"), full hashes available
  (title or copyable cell), readable at 390 px without page overflow. A short line says quant and ML runs show their
  engine and code identity on their own detail pages.
- No write path, no change to how runs are produced or verified, no change to stored records.

## Scope
Editable:
- docs/tasks/T-070-run-pinning-view.md (this file)
- src/egxlab/api/contracts.py, src/egxlab/api/service.py, src/egxlab/api/app.py (the read route only), docs/API.md
- new tests: tests/unit/test_api_run_pins.py
- web/src/api.ts, new web/src/pages/RunPins.tsx, new web/src/runPins.test.tsx, web/src/pages/System.tsx (mount the section)
- web/e2e/known-a11y.json only if a finding must be listed (prefer a fix)
Read only: everything else; in particular pipeline.py, research/*, execution/*, stored data.
Out of scope: adding pins to daily reports (separate task, financial boundary), quant/ML runs, editing settings.

## Acceptance
- [x] The route returns every listed field with the right state; a missing field is `not_pinned`, never null-as-value.
- [x] A daily report's derived fee identity equals `cost_identity` of its profile (exact test, every shipped profile).
- [x] A trial with `code_revision` "unknown" shows `unknown`; a trial with `rules_in_force` shows it; one without shows `not_pinned`.
- [x] Read-only: the route has no side effects (row counts unchanged; no database created on an empty home; test).
- [x] UI tests: states in words, no zero or blank for a missing pin, the section mounts on Data & system (source-text test; the e2e scan reaches it).
- [x] Typecheck, vitest, build, e2e (axe + measured contrast) and the relevant pytest files pass; full pytest once at the end.

Differences from the Design found in the source: trials are ordered by `started_at` (TrialRecord has no creation
time); `rules_in_force` lives in the continuous-policy trial's `config`; "unavailable" (runner.py defaults for
`data_hash`/`universe_version` when setup failed) also reads as `unknown`; a rules-in-force set holding UNKNOWN entries
stays `pinned` with the note "<n> rule(s) recorded as UNKNOWN when the run started" (lead's decision, review item 4).

## Owner decisions
- 2026-11-10 "Engine Settings slice", then "Yes, integrate both" (answering "Shall I integrate T-063 and T-062 first,
  then build the run-pinning view?").
- 2026-11-11 "Read-only view first" (owner, Claude Code session, answering "Which scope should T-070, the run-pinning
  view, have?"; the alternative was also adding pins to daily reports).
- 2026-11-11 "stop after this task" (owner): no further task is started after T-070.
- 2026-11-11 "Yes, integrate T-070" (owner, Claude Code session, answering "Integrate T-070 into the integration
  branch?"): Claude Code / Opus 5.5 is the integrator; merge task/T-070 (reviewed code 7ac5952) into
  claude/egx-quant-lab-build-xrej1s locally. No push.
- ID verification 2026-11-11: no T-070 on any branch, worktree, task file or outputs folder (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-11 11:11-11:14 | PASS (detached acceptance on the integrated merge): API tests; typecheck; vitest (43 files, 688 passed); build; e2e (30 passed; ledger empty). Full pytest not repeated: the merge's tree equals 7ac5952 outside docs/tasks (`git diff --quiet`), where c322b8 passed | 621879e, detached check worktree T-070-check, -ExpectBranch DETACHED | same five commands as the 7ac5952 row | 0283f3, 314fb9, cb8323, e671ff, abf0e1 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-070\runs\20261111T111300900Z_abf0e1_621879e8`) |
| 2026-11-11 09:55-11:04 | PASS: full pytest 4792 (0 failed, 19 skipped) | 7ac5952, clean | python -m pytest -q -p no:cacheprovider | c322b8 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-070\runs\20261111T095527438Z_c322b8_7ac59520`) |
| 2026-11-11 09:51-09:55 | PASS: API tests (run pins, engine settings, fee estimate, app); typecheck; vitest (43 files, 688 passed); build; e2e (30 passed; ledger empty) | 7ac5952, clean | python -m pytest tests/unit/test_api_run_pins.py tests/unit/test_api_engine_settings.py tests/unit/test_api_fee_estimate.py tests/unit/test_api_app.py -q -p no:cacheprovider; npm --prefix web run typecheck / test / build / e2e | 3e2d15, 2e7976, 251980, f0fbd7, f58620 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-070\runs\20261111T095320646Z_f58620_7ac59520`) |
| 2026-11-11 09:46-09:48 | PASS (review fixes, before commit) | c70db82 + uncommitted fixes | same five commands | d5c3d4, ec609e, 3f7e86, c36ccc, d67982 |
| 2026-11-11 09:41-09:43 | PASS: same API tests; typecheck; vitest (43 files, 687 passed); build; e2e (30 passed) | c70db82, clean | same five commands | fa0d38, 1ded2a, 2bb15e, 2b21c2, 952428 |
| 2026-11-11 09:23-09:39 | PASS after development FAILs (e2e page overflow 806 px at 390 px from an sr-only copy, fixed with position: relative; typecheck and vitest fix iterations) | 7864258 + uncommitted | same commands | PASS 1dc093, f8fa15, c53513, ed86c7, 95462b, 775dee; FAIL 58fc9a, 7081a6, 282551, 934d2c |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| c70db82, fixes 7ac5952 | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only; fix confirmation by the lead, Claude Code / Opus 5.5 | ACCEPT_WITH_MINOR (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-070\REVIEW_c70db82.md`). Confirmed: values only from stored records, derived identity equals cost_identity for all 6 shipped profiles (probed), read-only (mode=ro, missing DB stays missing, only "no such table" swallowed), zod matches pydantic, scope. LOW 1 unknown hid the stored word; LOW 2 every long string shortened; LOW 3 trial id shortened without sr-only copy; LOW 4 (escalated) UNKNOWN entries inside rules_in_force read as pinned; LOW 5 missing tests; INFO 6 sorts all rows in Python; INFO 7 mount test is source text | 1-3 and 5 fixed in 7ac5952; 4 decided by the lead (stays pinned, note counts UNKNOWN entries); 6, 7 accepted. A Sonnet confirmation pass of 7ac5952 was discarded (it said only tests changed, false, and wrote nothing); the lead read the fix diff and CONFIRMED it (appended to the review file). The last code-changing commit 7ac5952 has PASS stamps. |

## Log (newest first)
- 2026-11-11 Claude Code / Opus 5.5: owner authorised integration (baa5f59); merged as 621879e (code identical to 7ac5952
  outside docs/tasks); detached acceptance PASS; status DONE. Not pushed.
- 2026-11-11 Claude Code / Opus 5.5: review ACCEPT_WITH_MINOR; fixes 7ac5952 confirmed by the lead; all stamps on 7ac5952
  PASS incl. full pytest 4792; status REVIEW. Not observed in a browser by eye (the e2e scan covers Data & system at
  desktop and 390 px). Workers: egx-scout / Haiku (discovery), egx-implementer / Sonnet (c70db82, 7ac5952),
  egx-code-reviewer / Sonnet (review). Not integrated, not pushed. Owner said "stop after this task": nothing further started.
- 2026-11-11 Claude Code / Opus 5.5: task created at base dac5566; worktree task/T-070.

## Next action
Owner: decide whether to remove the T-070 and T-070-check worktrees (branch task/T-070 stays). No push without approval. Follow-up proposed, not started: add pins to daily reports (fee identity,
rules in force, code revision, with a read check) as its own financial-boundary task.
