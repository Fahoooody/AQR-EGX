# T-061 — Engine Settings slice 5: edit form for home SCENARIO fee profiles

Status: DONE
Writer: Claude Code / Opus 5.5, since 2026-11-10 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-061   Branch: task/T-061   Base: 2c2fa77
Resources: test-home
Frontend checks: needed. npm ci in this worktree's web\ (D6); typecheck, build and the full vitest suite through
verify.ps1, plus a browser look at desktop and phone widths against an isolated demo home on a port other than 8799.

## Goal
Let the owner create and edit this home's SCENARIO fee profiles from the Engine settings section on Data & system,
over T-060's `POST /api/v1/actions/fee-profile-save`, without source edits. Terms are entered in the units the owner
thinks in (EGP per order, percent of trade value) and sent as the exact decimal strings the service stores; the page
says what the save does (a new version and identity for future runs, earlier results unchanged) and shows the
service's answer verbatim.

## Scope
Editable:
- docs/tasks/T-061-engine-settings-edit-form.md (this file)
- web/src/schemas.ts (FeeProfiles row: source, versions)
- web/src/api.ts (api.saveFeeProfile, FeeProfileBody)
- web/src/pages/EngineSettings.tsx (edit form; "Edit" on home profiles; source and version count shown)
- web/src/engineSettings.test.tsx (form tests)
- src/egxlab/execution/fees.py and tests/unit/test_home_fee_profiles.py (added 2026-11-10 by the writer's ruling on
  the review's ESCALATE: a scenario maximum of zero is a zero-cost model and is refused, server and form alike; the
  full Python suite is stamped for this)
Read only: everything else, including the rest of the Python API (T-060 contract), the bento shell and other destinations.
Out of scope: editing or selecting shipped profiles, choosing the configured default, excluded components, rule
schedules, deleting a profile (versions are append-only), any backend change.

## Acceptance
- [x] A form creates a `home-` profile: id suffix, label, currency, fixed amount, buy and sell percent, minimum,
  maximum, effective date. Percent input is converted to the stored fraction by string arithmetic (no float), and the
  page shows the exact values it will send.
- [x] "Edit" on a home profile pre-fills the form from its saved description; shipped profiles have no edit control.
- [x] The rules the service enforces are asked locally first (id form, label, at least one fee term above zero,
  rates below 100 %, maximum not below minimum); the service still decides, and its message and effect are shown as
  given. A refused save writes nothing and does not reload.
- [x] The save is not sent if the service now serves another home than the page was opened for.
- [x] A successful save re-reads the profile list; the card shows "Saved in this home", the version count and the
  new identity.
- [x] Proved by: verify.ps1 -Task T-061 -CommandLine "npm --prefix web run typecheck", "npm --prefix web run build",
  "npm --prefix web run test", plus observations at desktop and 390 px against a scratchpad demo home.

## Owner decisions
- 2026-11-10 "Yes, integrate T-061" (owner, Claude Code session): names Claude Code / Opus 5.5 integrator of 06b711d
  (records 14a5d7d and this one) into claude/egx-quant-lab-build-xrej1s. Local integration only, no push.
- 2026-11-10 "Yes, start slice 5" — owner, Claude Code session, answering "Start Engine Settings slice 5, the editing
  form UI?"
- 2026-11-07 founder direction (vault): "Changing costs, rules or exposed strategy parameters is a UI operation and does
  not require source edits."
- Open (from T-060): whether an explicit zero-cost home profile may be saved. Refused today; the form says so.
- ID verification 2026-11-10: no T-061 task file on any local branch, no branch, worktree, outputs folder or vault
  mention (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-10 02:29-03:59 | PASS DETACHED ACCEPTANCE: typecheck; test (39 files, 663 passed); build; pytest (4729 tests, 19 skipped, 0 failed, 0 errors) | 4706b3d (integration merge, code identical to 06b711d), detached worktree AQR-EGX-wt\T-061-check, -ExpectBranch DETACHED | same four | 2eafbc, bd6133, e304c8, 1e9416 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-061\runs\20261110T023105346Z_1e9416_4706b3db`) |
| 2026-11-10 01:05-02:01 | PASS FINAL: typecheck; test (39 files, 663 passed); build; pytest (4729 tests, 19 skipped, 0 failed) | 06b711d, clean | npm --prefix web run typecheck / test / build; python -m pytest -q -p no:cacheprovider | 0d0231, 9315a6, 7f27ab, 695d53 (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-061\runs\20261110T010519529Z_695d53_06b711d6`) |
| 2026-11-10 00:04-01:01 | PASS: typecheck; test (663 passed); build; pytest | de4a344, clean | same four | e8f3e6, aecd6b, 18115d, ecb978 |
| 2026-11-10 00:00-00:01 | FAIL then PASS: the zero-maximum regression test failed before the fees.py fix, passed after | ef33542 + fix (uncommitted) | python -m pytest tests/unit/test_home_fee_profiles.py ... | e2c5f2 (FAIL), 427bde (PASS) |
| 2026-11-09 23:56-23:57 | PASS: typecheck; test (39 files, 657 passed); build | ef33542, clean | npm --prefix web run typecheck / test / build | b6652b, c8c94a, d99214 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-09 23:52-00:00 UTC | The worktree's build served by `egxlab app --port 8801` (worktree src on PYTHONPATH, `--mode demo --home` a fresh 10-session DEMO home in the session scratchpad), Claude desktop browser pane. Created home-broker-a through the form (preview showed buy_rate=0.0015): version 1, identity home-broker-a@615b3af3d68154ee. Unchanged resave: "Already saved ... Nothing was added". Minimum 5 to 6: version 2, identity home-broker-a@765049da064c41c5, card "2 versions". At 390 px: no horizontal overflow (scrollWidth 390). Defects found and fixed: a stale answer after Edit, and a warning on the untouched form. Server stopped. Seen, not in scope: on an unchanged resave the server's effect line still says the profile was saved (T-060 wording, app.py FEE_PROFILE_EFFECT) | Claude Code / Opus 5.5 | none |
| 2026-11-10 | Not checked: a real-mode home, light theme, a screen reader, real touch, other browsers. The browser look was on ef33542; the later commits changed only form state, roles and validation, covered by tests | Claude Code / Opus 5.5 | none |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 06b711d | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT, no findings (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-061\REVIEW_ef33542.md`, "Confirmation on 06b711d") | Reviewed commit equals the last code-changing commit. |
| de4a344 | same reviewer | ACCEPT_WITH_MINOR: (a) a home holding a max-0 version saved under T-060 would now fail to load its home profiles; (c) inputs editable during a save; (d) a refusal announced twice | (a) recorded, no load-time exception: the save action was integrated locally the same day and never pushed, and failing closed is the safe direction. (c), (d) fixed in 06b711d. |
| ef33542 | same reviewer | ACCEPT_WITH_MINOR: ESCALATE a zero maximum bypasses the zero-cost refusal (UI and server); session query lacks staleTime Infinity; stale answer; alert on every keystroke; label prefix round trip; exponent forms; 32-character limit; test gaps | Writer's ruling: a zero maximum is refused (fees.py _check_scenario and bodyOf; regression test failed first). All others fixed in de4a344, except the label-prefix limit, which is documented in draftOf. |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: integrated locally, merge 4706b3d (code identical to 06b711d); detached acceptance PASS; DONE. Not pushed.
- 2026-11-10 Claude Code / Opus 5.5: ef33542 form; de4a344 review fixes, including the zero-maximum refusal; 06b711d re-review minors. Final stamps PASS on 06b711d; status REVIEW.
- 2026-11-10 Claude Code / Opus 5.5: task created at base 2c2fa77; worktree task/T-061.

## Next action
Owner: agree to remove the worktrees AQR-EGX-wt\T-061 and AQR-EGX-wt\T-061-check (branch task/T-061 stays); push awaits the owner's approval.
