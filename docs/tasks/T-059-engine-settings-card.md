# T-059 — Engine Settings slice 3: read-only fee-profile card on Data & system

Status: DONE (integrated locally 2026-11-09 at 2bc85f8 on the owner's "Yes, integrate T-059"; detached acceptance PASS; not pushed)
Writer: Claude Code / Opus 5.5, since 2026-11-09 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-059   Branch: task/T-059   Base: b7303e5
Resources: test-home
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build and the full vitest suite through
verify.ps1, plus a browser look at desktop and phone widths against an isolated demo home on a port other than 8799.

## Goal
Show the modeled-fee profiles a run can use, read only, on the Data & system destination: each profile's terms in
plain words with units, its status (never presented as a verified tariff), the identity results are bound to, whether
it is this home's configured default, and where it can be applied. The data comes from T-058's
`GET /api/v1/engine-settings/fee-profiles`.

## Scope
Editable:
- docs/tasks/T-059-engine-settings-card.md (this file)
- web/src/schemas.ts (FeeProfiles schema)
- web/src/api.ts (api.feeProfiles)
- web/src/pages/EngineSettings.tsx (new: FeeProfilesSection)
- web/src/pages/System.tsx (render the section and add its page-nav link)
- web/src/engineSettings.test.tsx (new)
Read only: everything else, including the Python API, the bento shell and other destinations.
Out of scope: choosing or editing a profile in the UI, any write endpoint, the per-home editable store, other
destinations, restyling.

## Acceptance
- [x] The section lists every profile from the endpoint with its label, status, plain-language terms (fixed amount per
  order, buy and sell percentages, minimum and maximum, effective date and version where present), identity and
  configured-default marker. A missing term is shown as not set, never as zero.
- [x] Status wording never calls a profile verified; SCENARIO and OWNER_MODEL are labelled as assumptions.
- [x] `usable_in` is shown per run path with its note; an unknown configured profile shows the server's note as a warning.
- [x] The edit note is shown, and there is no control that edits or selects a profile.
- [x] Loading and error states use the shared components; the rest of the page still renders if this read fails.
- [x] Proved by: verify.ps1 -Task T-059 -CommandLine "npm --prefix web run typecheck", "npm --prefix web run build",
  "npm --prefix web run test", plus observations of the integrated view at desktop and 390 px widths.

## Owner decisions
- 2026-11-09 "Yes, integrate T-059" — owner, Claude Code session, answering "Shall I integrate T-059 locally as the
  named integrator?" (names Claude Code / Opus 5.5 integrator; local integration only, no push)
- 2026-11-09 "Yes, start slice 3" — owner, Claude Code session, answering "Start Engine Settings slice 3, the settings
  card in the UI?"
- 2026-11-09 campaign brief: "Start with reusable fee, cost and trading-rule profiles visible when a user configures or
  inspects a run." and "Preserve the Finance Bento widget-home direction and the meaning of financial figures."
- ID verification 2026-11-09: no T-059 task file on any local branch, no branch, worktree, outputs folder or vault
  mention (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
Shared interpreter, test-home resources, `npm ci` in this worktree's web\ (D6). Stamps under
C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-059\runs\. The full vitest suite was 628 tests at base and is
636 now (8 new in web/src/engineSettings.test.tsx).

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-09 15:29-15:30 | PASS POST-INTEGRATION: typecheck, test (39 files, 636 passed), build | DETACHED merge 2bc85f8f, 0 changed paths, npm ci in T-059-check\web | verify.ps1 -Task T-059 -ExpectBranch DETACHED -CommandLine "npm --prefix web run typecheck" / "... test" / "... build" (worktree T-059-check) | runs/20261109T152926454Z_7c0e0d_2bc85f8f, runs/20261109T152945523Z_e27d61_2bc85f8f, runs/20261109T153017547Z_58e1a8_2bc85f8f |
| 2026-11-09 15:24 | PASS FINAL (built) | CLEAN HEAD bd54710c | verify.ps1 -Task T-059 -CommandLine "npm --prefix web run build" | runs/20261109T152439632Z_6659b6_bd54710c |
| 2026-11-09 15:24 | PASS FINAL (39 files, 636 tests passed) | CLEAN HEAD bd54710c | verify.ps1 -Task T-059 -CommandLine "npm --prefix web run test" | runs/20261109T152409634Z_ad1f85_bd54710c |
| 2026-11-09 15:23 | PASS FINAL (tsc --noEmit) | CLEAN HEAD bd54710c | verify.ps1 -Task T-059 -CommandLine "npm --prefix web run typecheck" | runs/20261109T152353970Z_9166d3_bd54710c |
| 2026-11-09 15:23 | PASS (typecheck) | HEAD d9bcac1 + the restored guard (committed as bd54710) | same as 15:23 | runs/20261109T152319867Z_09a5c7_d9bcac19 |
| 2026-11-09 15:22 | FAIL typecheck and build: TS18048 'u' is possibly undefined (EngineSettings.tsx:106-107; noUncheckedIndexedAccess) after the review edits removed a guard. Tests PASS (636) | CLEAN HEAD d9bcac19 | typecheck / test / build | runs/20261109T152206404Z_41cf27_d9bcac19, runs/20261109T152223600Z_34339c_d9bcac19, runs/20261109T152253914Z_e392c1_d9bcac19 |
| 2026-11-09 15:21 | PASS (8 passed) | HEAD f2f5bbf + review fixes (committed as d9bcac1) | verify.ps1 -Task T-059 -CommandLine "npm --prefix web run test -- src/engineSettings.test.tsx" | runs/20261109T152127099Z_edcffb_f2f5bbfd |
| 2026-11-09 15:19-15:20 | PASS typecheck, PASS test (635), PASS build | CLEAN HEAD f2f5bbfd | typecheck / test / build | runs/20261109T151905487Z_ffd722_f2f5bbfd, runs/20261109T151922972Z_806788_f2f5bbfd, runs/20261109T151956733Z_f21dc3_f2f5bbfd |
| 2026-11-09 15:17 | PASS build | HEAD 43d3e1b + term-grid fix (committed as f2f5bbf) | verify.ps1 -Task T-059 -CommandLine "npm --prefix web run build" | runs/20261109T151700236Z_0d50c8_43d3e1be |
| 2026-11-09 15:13-15:14 | PASS typecheck, PASS test (635), PASS build | HEAD b7303e5 + implementation (committed as 43d3e1b) | typecheck / test / build | runs/20261109T151334570Z_56ba1c_b7303e55, runs/20261109T151354399Z_cee4b2_b7303e55, runs/20261109T151427716Z_e22cf9_b7303e55 |
| 2026-11-09 15:13 / 15:12 | PASS (7) / FAIL (the test file did not exist yet; proves nothing) | HEAD b7303e5 + work in progress | verify.ps1 -Task T-059 -CommandLine "npm --prefix web run test -- src/engineSettings.test.tsx" | runs/20261109T151310171Z_1c8233_b7303e55, runs/20261109T151235658Z_feda96_b7303e55 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-09 15:15-15:26 UTC | The worktree's build (`DIST` printed inside the worktree), served by `egxlab app --port 8801` from a fresh 10-session DEMO home in the session scratchpad (nothing written to the worktree: `git status` stayed empty), viewed in the Claude desktop browser pane, dark theme. Desktop (1024 px): the section sits after Health with 6 profile cards; no horizontal overflow. The first look showed a defect: the terms' wrapper divs broke the house `.kv` grid, so pairs floated into two columns. Fixed in f2f5bbf; the re-look shows labels and values aligned. Scenario card read from the DOM: Fixed amount and Minimum "Not set (adds nothing)", Maximum "Not set (no cap)", Buy and Sell "1.1% of executed trade value", effective 2026-11-07, version 1, identity scenario-pct-1.1@b1a257b8e90ffdc1. The default pill ("Default for this home's daily report") appears only on owner-flat-egp2. No button, input, select or textarea in the section. Phone (390x844 emulation): the term grid is one column (304 px), card right edge 368 px, no page or code overflow, and the "Fee profiles" page-nav link is present | Claude Code / Opus 5.5 | DOM measurements recorded here; the pane returned blank or stale screenshots while in the background, so no screenshot is offered as evidence |
| 2026-11-09 | Not checked: real-mode home, light theme, a screen reader, real touch, browsers other than the desktop pane, RTL. No test renders SystemPage, so the wiring rests on the observation above. Seen in passing and not part of this task: the existing Sources table is clipped on the right at 390 px (the tracked "scrollable data regions" accessibility finding) | Claude Code / Opus 5.5 | none |

## Review
Reviewer: Claude Code subagent `egx-code-reviewer`, Sonnet 5.5, read-only by instruction. The client is the same as
the writer's and the model is different (writer: Opus 5.5). Reports are under outputs\tasks\T-059\.

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| f2f5bbf | Claude Code / Sonnet 5.5 | ACCEPT_WITH_MINOR (no blocker or major). 1: a rate in exponent form showed without a unit. 2: "Not set" did not say what the engine does (unset adds 0; an unset maximum means no cap). 3: unknown usable_in keys were dropped. 4: the non-strict zod object strips extra keys. 5: a profile id with whitespace broke aria-labelledby. 6: "This home's default" could be over-read. 7: test gaps (more fractionToPercent cases, case-insensitive "verified", unknown status or path, no SystemPage render) | 1, 2, 3, 5, 6 and the test gaps fixed in d9bcac1 (then bd54710). 4 kept: removed fields and type changes still fail loudly. SystemPage render test not added; covered by the browser observation. Report: REVIEW_f2f5bbf.md |
| d9bcac1 | same | ACCEPT. NITs only (the Not-set wording also holds for flat profiles; the test uses a null date the server never sends) | The writer's own gate then caught the typecheck failure above, so a one-line fix followed. Report: REVIEW_d9bcac1.md |
| bd54710 (final code) | same | ACCEPT. The restored guard cannot hide a run path | Report: REVIEW_bd54710.md |

## Log (newest first)
- 2026-11-09 Claude Code / Opus 5.5 (integrator): owner said "Yes, integrate T-059". Merged --no-ff as 2bc85f8 (code
  identical to bd54710); detached T-059-check acceptance PASS (typecheck, 636 tests, build).
- 2026-11-09 Claude Code / Opus 5.5: final code bd54710; FINAL clean stamps typecheck, 636 tests and build PASS;
  browser observation at desktop and 390 px; review ACCEPT_WITH_MINOR, fixed, then ACCEPT twice. Status REVIEW.
- 2026-11-09 Claude Code / Opus 5.5: task created at base b7303e5; worktree task/T-059.

## Next action
Owner decisions only: whether to push the integration branch (D5) and whether worktrees T-059 and T-059-check are
removed. Product next: the per-home editable profile store (Engine Settings slice 4).
