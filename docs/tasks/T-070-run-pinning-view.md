# T-070 — Engine Settings: read-only view of what each run pinned

Status: IN_PROGRESS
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
- [ ] The route returns every listed field with the right state; a missing field is `not_pinned`, never null-as-value.
- [ ] A daily report's derived fee identity equals `cost_identity` of its profile (exact test).
- [ ] A trial with `code_revision` "unknown" shows `unknown`; a trial with `rules_in_force` shows it; one without shows `not_pinned`.
- [ ] Read-only: the route has no side effects (no row written; test).
- [ ] UI tests: states in words, no zero or blank for a missing pin, the section mounts on Data & system.
- [ ] Typecheck, vitest, build, e2e (axe + measured contrast) and the relevant pytest files pass; full pytest once at the end.

## Owner decisions
- 2026-11-10 "Engine Settings slice", then "Yes, integrate both" (answering "Shall I integrate T-063 and T-062 first,
  then build the run-pinning view?").
- 2026-11-11 "Read-only view first" (owner, Claude Code session, answering "Which scope should T-070, the run-pinning
  view, have?"; the alternative was also adding pins to daily reports).
- 2026-11-11 "stop after this task" (owner): no further task is started after T-070.
- ID verification 2026-11-11: no T-070 on any branch, worktree, task file or outputs folder (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-11 Claude Code / Opus 5.5: task created at base dac5566; worktree task/T-070.

## Next action
egx-implementer / Sonnet: implement the route, contract, UI section and tests above; stamps through verify.ps1 -Task T-070.
