# T-057 — Engine Settings slice 1: versioned scenario fee profiles (fixed, percentage, minimum, maximum)

Status: IN_PROGRESS
Writer: Claude Code / Opus 5.5, since 2026-11-09 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-057   Branch: task/T-057   Base: 492178bcc8f12e9a090a5c1d527c69cad67c8624
Resources: test-home
Frontend checks: not needed (engine-side contract only; the settings UI is a later slice)

## Goal
Let a run use an editable, versioned SCENARIO fee profile: a fixed amount per executed order plus a percentage of
executed trade value (separately by side), a minimum and an optional maximum per order. Each profile records its
version, effective date, currency, units and basis, is never a verified tariff, flows through the existing
`execution.fees.cost_model` dispatch, and is bound to results by the existing `cost_identity` hash.

## Scope
Editable:
- docs/tasks/T-057-scenario-fee-profiles.md (this file)
- src/egxlab/execution/fees.py (new `scenario` kind and `ScenarioOrderFee`; existing kinds unchanged)
- config/fee_profiles.json (append editable SCENARIO example profiles; existing entries byte-unchanged)
- tests/unit/test_fee_scenario_profiles.py (new)
Read only: everything else, including execution/rules.py, execution/definition.py, execution/replay.py,
quant/costs.py, docs/evidence/, the main checkout, its data\ and the collector output.
Out of scope: the settings UI and API; a writable per-home profile store; quant panel simulators (they keep refusing
non-flat profiles via `CostRefused`, unchanged); spread, slippage, borrow and margin terms; short-enabled profiles
(WORKER_RULES rule 7 unamended); any real or verified fee schedule.

## Acceptance
- [ ] `scenario` profiles load with version, effective_from, currency, fixed, buy/sell rates, min and max; malformed
  ones raise CostProfileError (status other than SCENARIO, missing version/date/currency, negative values, rate >= 1,
  max < min).
- [ ] Hand-calculated fees: fixed + rate x executed notional, floored at the minimum, capped at the maximum; charged
  once per executed order however many partial fills; no execution costs 0; buy and sell rates applied by side.
- [ ] Attributions across partial fills sum exactly to the order charge (Decimal, no rounding).
- [ ] A trade before effective_from, or in another currency, raises UnknownRule in strict mode, and is listed as
  unknown and costed at zero in non-strict mode.
- [ ] `describe()` and `cost_identity` of the existing three profiles are unchanged, and every edit of a scenario
  profile (any value, version or date) changes its identity.
- [ ] The quant panel simulator still refuses a scenario profile (CostRefused), rather than approximating it.
- [ ] Proved by: verify.ps1 -Task T-057 -CommandLine "python -m pytest tests/unit/test_fee_scenario_profiles.py
  tests/invariants/test_fee_profiles.py tests/unit/test_fee_schedule_gates.py tests/unit/test_replay_resume.py"

## Owner decisions
- 2026-11-09 "Yes, start T-057" — owner, Claude Code session, answering "Start T-057 Engine Settings cost profiles
  next?"
- 2026-11-09 campaign brief: "Build editable Engine Settings in small, usable slices. Start with reusable fee, cost
  and trading-rule profiles visible when a user configures or inspects a run. Record the effective date, source,
  units, assumptions and profile version. Bind the exact profile and engine version to saved results. Support fixed
  and percentage fees, minimum charges, and visible fill and settlement assumptions." — owner campaign brief
- 2026-11-07 founder direction (vault, Owner Decisions and Memory Policy): "support different fee models and rule
  sets, including flat EGP fees, percentage fees based on trade value, and combinations or minimums when applicable.
  For example, EGP 2, 3 or 4 per order and 1.1 percent of trade value are editable examples, not verified fee
  schedules." Shorting not applied here: repo rule 7 unamended.
- ID verification 2026-11-09: no docs/tasks/T-057-* on any local branch, no branch, worktree or outputs\tasks folder
  for T-057; the only vault mention is the T-056 note naming it as planned (writer's check).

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
- 2026-11-09 Claude Code / Opus 5.5: task created at base 492178b; worktree task/T-057.

## Next action
Implement the scenario kind in src/egxlab/execution/fees.py with its tests, then run the acceptance command.
