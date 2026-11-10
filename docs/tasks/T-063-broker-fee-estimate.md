# T-063 — Engine Settings: EGX broker fee estimate by broker, plan and trade date (verified vs unresolved)

Status: DONE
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
- [x] Evidence packet: source matrix per charge (who charges, plan, instrument, basis, effective dates, evidence
      strength), Thndr standard vs Trader resolution or preserved conflict — artifact
      outputs/tasks/T-063/research/EVIDENCE_PACKET.md
- [x] Independent worked examples written from the tariff text before engine output was checked — artifact
      outputs/tasks/T-063/research/WORKED_EXAMPLES.md; encoded as expectations in tests/unit/test_fee_estimate.py
- [x] Estimate separates VERIFIED / UNVERIFIED / CONFLICT / MISSING; missing never zero; buy/sell, partial fills,
      order vs execution level, min, cap, rounding, effective-date boundary — proved by verify.ps1 pytest
- [x] A saved run pins every cost component version; a later revision cannot change an earlier run's pinned identity
      or estimate — proved by verify.ps1 pytest
- [x] API route + UI section; typecheck, vitest, build; browser look desktop and phone
- [x] Separate read-only review of the evidence and of the exact tested commit

## Owner decisions
- 2026-11-10 "Deliver the first broker profile that can be verified. Keep a clear backlog for the others." — owner
  brief for this side task (chat).
- 2026-11-10 "Agreement with Esthmr alone does not verify a tariff." — owner brief (chat).
- 2026-11-10 "Yes, integrate both" (owner, Claude Code session, answering "Shall I integrate T-063 and T-062 first,
  then build the run-pinning view?"): Claude Code / Opus 5.5 is the integrator; merge task/T-063 (reviewed code
  commit 5ab5d4f) into claude/egx-quant-lab-build-xrej1s locally. No push.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
Stamps live in `outputs\tasks\T-063\runs\<stamp id>\stamp.json`.
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 17:05-18:38 | PASS (detached acceptance on the integrated head): full pytest 4784 (0 failed, 19 skipped) | 252571d (T-062 merge 2401c5d + T-063 merge 252571d), detached check worktree T-063-check, -ExpectBranch DETACHED | python -m pytest -q -p no:cacheprovider | d0768f (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-063\runs\20261110T170502489Z_d0768f_252571d0`) |
| 2026-11-10 17:05-17:09 | PASS (detached acceptance on the integrated head): typecheck; vitest (42 files, 680 passed); build; e2e (30 passed; 778 measured, 0 fail, 0 unmeasurable; ledger empty) | 252571d, detached check worktree T-063-check, -ExpectBranch DETACHED | npm --prefix web run typecheck / test / build / e2e | cfa34c, 6a904c, 74c1f9, d56f64 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-063\runs\20261110T170712282Z_d56f64_252571d0`) |
| 2026-11-10 02:26 | PASS | 5ab5d4f, clean | python -m pytest -q -p no:cacheprovider (full suite) | 20261110T022628624Z_fab63c_5ab5d4f4 |
| 2026-11-10 02:26 | PASS | 5ab5d4f, clean | npm --prefix web run build | 20261110T022607140Z_88002b_5ab5d4f4 |
| 2026-11-10 02:25 | PASS | 5ab5d4f, clean | npm --prefix web run test (full vitest) | 20261110T022521288Z_d438fe_5ab5d4f4 |
| 2026-11-10 02:25 | PASS | 5ab5d4f, clean | npm --prefix web run typecheck | 20261110T022500417Z_f55c3c_5ab5d4f4 |
| 2026-11-10 02:24 | PASS | 76da79e + review fixes (dirty) | npm --prefix web run test -- src/feeEstimate.test.tsx | 20261110T022422911Z_c7f6ba_76da79e5 |
| 2026-11-10 02:23 | PASS | 76da79e + review fixes (dirty) | pytest fee estimate, pinning, API, engine settings, invariants/test_fee_schedule.py | 20261110T022342315Z_44aea7_76da79e5 |
| 2026-11-10 02:15 | PASS | 76da79e, clean | npm --prefix web run test (full vitest) | 20261110T021515518Z_ba6ff7_76da79e5 |
| 2026-11-10 02:12 | (no stamp) | 76da79e | full pytest, stopped: it overlapped a catalogue edit that was reverted | 20261110T021232513Z_0bac61_76da79e5 |
| 2026-11-10 02:10 | PASS | 76da79e, clean | npm --prefix web run build | 20261110T021033260Z_cf568a_76da79e5 |
| 2026-11-10 02:10 | PASS | b22560d (dirty) | vitest feeEstimate + engineSettings | 20261110T021006271Z_9b9727_b22560d6 |
| 2026-11-10 02:09 | PASS | b22560d (dirty) | npm --prefix web run typecheck (earlier FAIL a8be6b fixed: zod record arity) | 20261110T020949121Z_3de40f_b22560d6 |
| 2026-11-10 02:06 | PASS | 59b930c (dirty) | pytest API fee estimate + fee estimate + pinning + engine settings (earlier FAIL 2568f6) | 20261110T020636380Z_f73ff3_59b930ce |
| 2026-11-10 02:02 | PASS | ef550c3 (dirty) | pytest fee estimate + pinning + home fee profiles (red-first FAILs 184413, 4e7ed7, 749fb4, ff7dc0) | 20261110T020245939Z_d509af_ef550c33 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-10 | Built UI against an isolated demo home on port 8801: Data & system, Fee estimate section. Catalogue lane, Thndr standard 500@10.00 BUY 2026-11-10: brokerage 7.00 UNVERIFIED (what-if only), usable total EGP 0.00, Incomplete. Thndr Trader shows CONFLICT 5.00 / 7.00, none chosen. Three fills reproduce E3 (3.00 + 1.51 + 2.49). At 390 px there is no page overflow (section right edge 368 px). | Claude Code / Opus 5.5 | outputs/tasks/T-063/research/EVIDENCE_PACKET.md (reconciliation table) |
| 2026-11-10 | Esthmr Tools page shows only a login gate; no comparison possible. | Sonnet research worker (read only) | outputs/tasks/T-063/research/captures/esthmr_tools_2026-11-10.* |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 5ab5d4f | Claude Code / Sonnet subagent, read only (confirmation) | ACCEPT_WITH_MINOR: NIT alias-conflict reason wording; NIT `obligations=[]` edge case (unreachable through the API); MINOR "EGP 0.00" beside an Incomplete pill | Accepted as is; the pill and the per-component rows carry the meaning. outputs/tasks/T-063/REVIEW_5ab5d4f.md |
| 76da79e | Claude Code / Sonnet subagent, read only (evidence + code) | CHANGES_REQUIRED: F1–F12 | F1–F4, F6–F10 fixed and F12 tests added in 5ab5d4f. F5 (a bad-scope sibling hides the cause) left as backlog. F11 (catalogue still shows Thndr standard without a conflict row) left to the owner: the change breaks invariants/test_fee_schedule.py. outputs/tasks/T-063/REVIEW_76da79e.md |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: owner authorised integration (37bda22); merged as 252571d after T-062 (2401c5d);
  every file's patch equals the reviewed 2c2fa77..5ab5d4f patch outside docs/tasks; detached acceptance PASS
  (typecheck, vitest 680, build, e2e 30, full pytest 4784); status DONE. Not pushed.
- 2026-11-10 04:30 Claude Code / Opus 5.5: full checks PASS on 5ab5d4f (typecheck, vitest, build, full pytest); both
  reviews recorded. Status REVIEW. Behaviour change for the integrator: `rules_in_force` now pins
  `TYPE:component` keys for egx-broker-schedule runs, so evaluations stored before this change report
  EXECUTION_RULES_CHANGED and need re-evaluation; runs on other profiles keep their keys (tested). Nothing pushed.
- 2026-11-10 04:20 Claude Code / Opus 5.5: review fixes committed as 5ab5d4f. A trial append of a competing Thndr
  standard row to config/market_rules_public.csv was reverted (it breaks the shared fee-schedule invariant) and is
  recorded as an owner proposal in the evidence packet.
- 2026-11-10 04:10 Claude Code / Opus 5.5: estimate module, API route, UI section and tests committed
  (59b930c, df805e3, b22560d, 76da79e). Worked examples E1–E11 all matched the engine on the first run.
- 2026-11-10 03:53 Claude Code / Opus 5.5: task created at base 2c2fa77; worktree task/T-063. Found rules_in_force
  pins cost types with component=None only, so component-scoped broker schedules pin UNKNOWN (to be proved by test).

## Next action
Owner:
- decide whether to remove the T-063 and T-063-check worktrees (branch task/T-063 stays). No push without approval.
- (open since review, restored here) whether to accept the competing Thndr standard catalogue row (EVIDENCE_PACKET.md,
  "Proposed catalogue change"). To make Thndr standard VERIFIED: one redacted standard-plan contract note, then
  `egxlab rules verify-public`, `egxlab rules confirm --rule-id pub-comm-thndr-egp2-plus-01pct`, then import into the
  real home (exact steps in EVIDENCE_PACKET.md).
Integrator note (in force on the integration branch): evaluations stored under the egx-broker-schedule profile before
this change report EXECUTION_RULES_CHANGED and need re-evaluation; other profiles keep their keys.
