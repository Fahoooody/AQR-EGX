# T-057 — Engine Settings slice 1: versioned scenario fee profiles (fixed, percentage, minimum, maximum)

Status: DONE (integrated locally 2026-11-09 at cfa97f3 on the owner's "Yes, integrate T-057"; detached acceptance PASS; not pushed)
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
- [x] `scenario` profiles load with version, effective_from, currency, fixed, buy/sell rates, min and max; malformed
  ones raise CostProfileError (status other than SCENARIO, missing version/date/currency, negative values, rate >= 1,
  max < min).
- [x] Hand-calculated fees: fixed + rate x executed notional, floored at the minimum, capped at the maximum; charged
  once per executed order however many partial fills; no execution costs 0; buy and sell rates applied by side.
- [x] Attributions across partial fills sum exactly to the order charge (Decimal, no rounding).
- [x] A trade before effective_from, or in another currency, raises UnknownRule in strict mode, and is listed as
  unknown and costed at zero in non-strict mode.
- [x] `describe()` and `cost_identity` of the existing three profiles are unchanged, and every edit of a scenario
  profile (any value, version or date) changes its identity.
- [x] The quant panel simulator still refuses a scenario profile (CostRefused), rather than approximating it.
- [x] Proved by: verify.ps1 -Task T-057 -CommandLine "python -m pytest tests/unit/test_fee_scenario_profiles.py
  tests/invariants/test_fee_profiles.py tests/unit/test_fee_schedule_gates.py tests/unit/test_replay_resume.py"

## Owner decisions
- 2026-11-09 "Yes, start T-057" — owner, Claude Code session, answering "Start T-057 Engine Settings cost profiles
  next?"
- 2026-11-09 "Yes, integrate T-057" — owner, Claude Code session, answering "Shall I integrate T-057 locally as the
  named integrator?" (names Claude Code / Opus 5.5 integrator; local integration only, no push)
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
All stamps: shared interpreter, test-home resources, under
C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-057\runs\<stamp>\stamp.json; counts from each run's junit.xml.
"Broad" = the acceptance files plus tests/unit/test_api_quant.py, test_definition_min_factor.py, test_quant_core.py,
test_quant_montecarlo_independent.py and all of tests/invariants (every test file that reads a fee or cost profile).

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-09 14:16 | PASS POST-INTEGRATION (errors="0" failures="0" skipped="3" tests="753" ) | DETACHED merge cfa97f34, 0 changed paths | verify.ps1 -Task T-057 -ExpectBranch DETACHED -CommandLine "python -m pytest <broad> -q" (worktree T-057-check) | runs/20261109T141612141Z_7139d6_cfa97f34 |
| 2026-11-09 14:07 | PASS FINAL (753 tests: 750 passed, 3 skipped) | CLEAN HEAD a1ddf415 | verify.ps1 -Task T-057 -CommandLine "python -m pytest <broad> -q" | runs/20261109T140710160Z_3b8c8e_a1ddf415 |
| 2026-11-09 14:06 | PASS (30 passed) | HEAD 2efff06 + incremental-attribution fix (committed as a1ddf41) | verify.ps1 -Task T-057 -CommandLine "python -m pytest tests/unit/test_fee_scenario_profiles.py -q" | runs/20261109T140638719Z_afb1dc_2efff066 |
| 2026-11-09 14:06 | FAIL as intended (4 of 30): review MAJOR-1 reproduced. Replay-shaped booking overcharged the fixed, min and max cases; the old first-fill share assertion was replaced | HEAD 2efff06 + new regression tests only | same as 14:06 | runs/20261109T140610966Z_4b69f3_2efff066 |
| 2026-11-09 13:57 | PASS (749 tests: 746 passed, 3 skipped) | CLEAN HEAD 2efff066 | verify.ps1 -Task T-057 -CommandLine "python -m pytest <broad> -q" | runs/20261109T135750394Z_f7d489_2efff066 |
| 2026-11-09 13:56 | PASS (63 passed) | HEAD 492178b + implementation (committed as 2efff06) | verify.ps1 -Task T-057 -CommandLine "python -m pytest <the four acceptance files> -q" | runs/20261109T135656468Z_d081ec_492178bc |
| 2026-11-09 13:56 / 13:55 | FAIL (3 of 63 / 3 of 26): the shipped scenario profiles were not yet in config (the first config edit was blocked by a local hook) | HEAD 492178b + fees.py, tests | same | runs/20261109T135624463Z_6353d0_492178bc, runs/20261109T135544706Z_55b536_492178bc |
| 2026-11-09 13:53 | FAIL as intended (1 of 1): measured the base identities of the three existing profiles, then pinned them in the test. fees.py and config were unchanged at this point; only the new test and task files were present | HEAD 492178b + new test/task files only | verify.ps1 -Task T-057 -CommandLine "python -m pytest tests/unit/test_fee_scenario_profiles.py -q -k existing_profiles" | runs/20261109T135340326Z_fa0383_492178bc |
| 2026-11-09 13:53 | FAIL (0 tests: the test file did not exist yet; proves nothing) | HEAD 492178b | same | runs/20261109T135302080Z_d42dce_492178bc |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-09 | execution/replay.py:282-288 books `order_costs(prior + [fill]).executions[-1]` at each fill, so a fee model's attribution must be prefix-stable. FlatOrderFee meets this by putting everything on fill 1. The scenario model now attributes incrementally | Sonnet reviewer, confirmed by the writer reading the source | src/egxlab/execution/replay.py |
| 2026-11-09 | The reviewer reported running the fee tests in "the repo venv" outside verify.ps1. That is not a stamp and is not counted as a check | writer | outputs\tasks\T-057\REVIEW_2efff06.md |

## Review
Reviewer: Claude Code subagent `egx-code-reviewer`, Sonnet 5.5, read-only by instruction. The client is the same as
the writer's and the model is different (writer: Opus 5.5).

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 2efff06 | Claude Code / Sonnet 5.5 | REWORK. MAJOR-1: pro-rata attribution re-priced earlier fills, so replay's fill-by-fill booking overstated fees (fixed 3 over fills of 10x10 then 30x10 booked 5.25 against an order total of 3). MINOR-2: a pro-rata remainder could reach about -1e-27. NIT-3: no test for the max cap across fills or a zero-price fill. Checked with no defect: identity of the existing profiles, arithmetic, unknown handling, callers branching on `kind`, labelling, fidelity to the founder's examples. ESCALATE: "after modeled fees" with the listed exclusions, and placed_on before effective_from | MAJOR-1 fixed in a1ddf41 with a replay-shaped regression, red on 2efff06 (4b69f3). MINOR-2 is moot (no division). NIT-3 tests added. Escalations ruled by the writer: both acceptable. The exclusion wording follows owner-flat-egp2, and fees are charged on executions. Report: outputs\tasks\T-057\REVIEW_2efff06.md |
| a1ddf41 (final code) | same | ACCEPT. No new findings | Report: outputs\tasks\T-057\REVIEW_a1ddf41.md |

## Log (newest first)
- 2026-11-09 Claude Code / Opus 5.5 (integrator): owner said "Yes, integrate T-057". Merged --no-ff as cfa97f3 (code
  identical to a1ddf41); detached T-057-check acceptance PASS.
- 2026-11-09 Claude Code / Opus 5.5: final code a1ddf41, FINAL clean stamp 3b8c8e PASS (750 passed, 3 skipped).
  Review REWORK, fixed, then ACCEPT. Status REVIEW.
- 2026-11-09 Claude Code / Opus 5.5: task created at base 492178b; worktree task/T-057.

## Not yet done (next slices)
A UI and API to view, create and edit profiles. A writable, versioned per-home profile store, so edits need no
config-file change. Showing the selected profile when a run is configured and inspected. Panel-simulator support for
percentage profiles in quant/costs.py (deliberately left refused; a change there moves every quant experiment ID).
Spread, slippage, fill and settlement assumption profiles. Short-enabled profiles, which need the owner to amend rule 7.

## Next action
Owner decisions only: whether to push the integration branch (D5) and whether worktrees T-057 and T-057-check are
removed. The product follow-ups are the next Engine Settings slices listed under "Not yet done".
