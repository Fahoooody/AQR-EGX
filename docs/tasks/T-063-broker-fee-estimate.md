# T-063 — Engine Settings: EGX broker fee estimate by broker, plan and trade date (verified vs unresolved)

Status: IN_PROGRESS
Writer: Claude Code / Opus 5.5 (director; research and review delegated to Sonnet subagents, read only), since 2026-11-10 03:53 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-063   Branch: task/T-063   Base: 2c2fa77ce71cdf1c459a38a5bfb16848f10c9ec4
Resources: test-home
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build and the full vitest suite through
verify.ps1, plus a browser look at desktop and phone widths against an isolated demo home on a port other than 8799.

## Goal
Let the owner pick an EGX broker, plan and trade date and see an itemized fee estimate for a buy or sell order (with
partial fills), where each component shows its amount, rule version, effective dates, source and verification status,
and VERIFIED tariffs, UNVERIFIED candidates, CONFLICTING interpretations and MISSING terms stay visibly separate
(a missing term is never priced at zero). A saved research run pins the exact version of every fee component it used.

## Ownership check (2026-11-10)
- T-057..T-060 DONE and integrated (2c2fa77). T-061 (edit form) IN_PROGRESS by another writer; it owns
  web/src/schemas.ts, web/src/api.ts, web/src/pages/EngineSettings.tsx, web/src/engineSettings.test.tsx,
  src/egxlab/execution/fees.py and tests/unit/test_home_fee_profiles.py. T-063 does not edit any of them.
- T-062 is held by the calendar chat (worktree and outputs/tasks/T-062/research captures exist). T-063 is the next
  free ID.

## Scope
Editable:
- docs/tasks/T-063-broker-fee-estimate.md (this file)
- src/egxlab/execution/fee_estimate.py (new: itemized, status-separated estimate over RuleBook rules)
- src/egxlab/execution/definition.py (rules_in_force: also pin each cost component's version for rule-schedule profiles)
- src/egxlab/api/contracts.py, src/egxlab/api/service.py, src/egxlab/api/app.py (one read-only GET route)
- docs/API.md (one table row)
- config/market_rules_public.csv (append research rows / notes only; existing rows' rule_id, value and dates unchanged
  unless the evidence packet records why)
- tests/unit/test_fee_estimate.py (new), tests/unit/test_fee_component_pinning.py (new)
- web/src/pages/FeeEstimate.tsx (new, self-contained schema + fetch through the exported `get`), web/src/feeEstimate.test.tsx (new)
- web/src/pages/System.tsx (render the section and its page-nav link only)
Read only: everything else, including execution/fees.py, execution/rules.py, web/src/api.ts, web/src/schemas.ts,
web/src/pages/EngineSettings.tsx, docs/evidence/, the main checkout, its data\ and the collector output.
Out of scope: importing or confirming rules into any real home (owner action: `egxlab rules confirm` + import);
editing T-061's form; a broker tariff that is not substantiated; quant panel simulators; subscription fee
amortisation (recorded as an unsupported component if evidenced).

## Acceptance
- [ ] Evidence packet: source matrix per charge (who charges, plan, instrument, basis, effective dates, evidence
      strength), Thndr standard vs Trader resolution or preserved conflict — artifact
      outputs/tasks/T-063/research/EVIDENCE_PACKET.md
- [ ] Independent worked examples written from the tariff text before engine output was checked — artifact
      outputs/tasks/T-063/research/WORKED_EXAMPLES.md; encoded as expectations in tests/unit/test_fee_estimate.py
- [ ] Estimate separates VERIFIED / UNVERIFIED / CONFLICT / MISSING; missing never zero; buy/sell, partial fills,
      order vs execution level, min, cap, rounding, effective-date boundary — proved by verify.ps1 pytest
- [ ] A saved run pins every cost component version; a later revision cannot change an earlier run's pinned identity
      or estimate — proved by verify.ps1 pytest
- [ ] API route + UI section; typecheck, vitest, build; browser look desktop and phone
- [ ] Separate read-only review of the evidence and of the exact tested commit

## Owner decisions
- 2026-11-10 "Deliver the first broker profile that can be verified. Keep a clear backlog for the others." — owner
  brief for this side task (chat).
- 2026-11-10 "Agreement with Esthmr alone does not verify a tariff." — owner brief (chat).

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
- 2026-11-10 03:53 Claude Code / Opus 5.5: task created at base 2c2fa77; worktree task/T-063. Found rules_in_force
  pins cost types with component=None only, so component-scoped broker schedules pin UNKNOWN (to be proved by test).

## Next action
Collect the research results, write the evidence packet and worked examples, then implement fee_estimate.py with tests.
