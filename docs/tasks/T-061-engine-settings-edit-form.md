# T-061 — Engine Settings slice 5: edit form for home SCENARIO fee profiles

Status: IN_PROGRESS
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
- [ ] A form creates a `home-` profile: id suffix, label, currency, fixed amount, buy and sell percent, minimum,
  maximum, effective date. Percent input is converted to the stored fraction by string arithmetic (no float), and the
  page shows the exact values it will send.
- [ ] "Edit" on a home profile pre-fills the form from its saved description; shipped profiles have no edit control.
- [ ] The rules the service enforces are asked locally first (id form, label, at least one fee term above zero,
  rates below 100 %, maximum not below minimum); the service still decides, and its message and effect are shown as
  given. A refused save writes nothing and does not reload.
- [ ] The save is not sent if the service now serves another home than the page was opened for.
- [ ] A successful save re-reads the profile list; the card shows "Saved in this home", the version count and the
  new identity.
- [ ] Proved by: verify.ps1 -Task T-061 -CommandLine "npm --prefix web run typecheck", "npm --prefix web run build",
  "npm --prefix web run test", plus observations at desktop and 390 px against a scratchpad demo home.

## Owner decisions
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

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: task created at base 2c2fa77; worktree task/T-061.

## Next action
Implement the form in web/src/pages/EngineSettings.tsx with tests.
