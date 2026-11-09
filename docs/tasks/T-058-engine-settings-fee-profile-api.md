# T-058 — Engine Settings slice 2: read-only fee-profile API

Status: IN_PROGRESS
Writer: Claude Code / Opus 5.5, since 2026-11-09 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-058   Branch: task/T-058   Base: 06c73ab
Resources: test-home
Frontend checks: not needed (no web/ change; the settings screen that consumes this endpoint is slice 3)

## Goal
Expose every fee profile the lab can price with, read only, so the settings screen and a run's inspector can show the
exact terms a run would use: `GET /api/v1/engine-settings/fee-profiles` returns each profile's full description
(the same dict `cost_identity` hashes), its identity `<id>@<sha16>`, whether it is the home's configured default, and
which run paths can apply it.

## Scope
Editable:
- docs/tasks/T-058-engine-settings-fee-profile-api.md (this file)
- src/egxlab/api/contracts.py (new FeeProfileRow, FeeProfiles models)
- src/egxlab/api/service.py (new ReadService.fee_profiles)
- src/egxlab/api/app.py (one GET route)
- docs/API.md (one table row)
- tests/unit/test_api_engine_settings.py (new)
Read only: everything else, including execution/fees.py, execution/definition.py, quant/costs.py and web/.
Out of scope: any write or edit endpoint; a per-home profile store (needs a home context threaded through
`get_profile` callers; it is a separate architecture slice); web/ schema and screen (slice 3); changing which
profile a run uses.

## Acceptance
- [ ] The endpoint lists every profile in config/fee_profiles.json with `describe()` unchanged and
  `identity == execution.definition.cost_identity(profile_id)`.
- [ ] The home's configured `cost_profile` is marked; an unknown configured id is reported, not hidden or defaulted.
- [ ] `usable_in` is truthful: replay for every kind (rule_schedule only with the rules it requires); the quant panel
  simulator only for flat_per_order (CostRefused otherwise).
- [ ] `editable` is false with a plain note saying how profiles change today and that saved results keep the identity
  they ran with.
- [ ] Read only: the database file is byte-identical after the call; the route is not a write action.
- [ ] Proved by: verify.ps1 -Task T-058 -CommandLine "python -m pytest tests/unit/test_api_engine_settings.py
  tests/unit/test_api_app.py tests/unit/test_fee_scenario_profiles.py"

## Owner decisions
- 2026-11-09 "Engine Settings slice 2" — owner, Claude Code session, choosing the next slice.
- 2026-11-09 campaign brief: "Start with reusable fee, cost and trading-rule profiles visible when a user configures or
  inspects a run. Record the effective date, source, units, assumptions and profile version." — owner campaign brief
- Writer's scoping decision (recorded for review): the per-home editable store is split out because `get_profile` is
  called without a home by definition.cost_identity, quant/costs.py, research/loop.py and others.
- ID verification 2026-11-09: no T-058 task file on any local branch, no branch, worktree, outputs folder or vault
  mention (writer's check).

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
- 2026-11-09 Claude Code / Opus 5.5: task created at base 06c73ab; worktree task/T-058.

## Next action
Implement the contract, service method and route with tests, then run the acceptance command.
