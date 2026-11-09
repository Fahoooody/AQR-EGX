# T-059 — Engine Settings slice 3: read-only fee-profile card on Data & system

Status: IN_PROGRESS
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
- [ ] The section lists every profile from the endpoint with its label, status, plain-language terms (fixed amount per
  order, buy and sell percentages, minimum and maximum, effective date and version where present), identity and
  configured-default marker. A missing term is shown as not set, never as zero.
- [ ] Status wording never calls a profile verified; SCENARIO and OWNER_MODEL are labelled as assumptions.
- [ ] `usable_in` is shown per run path with its note; an unknown configured profile shows the server's note as a warning.
- [ ] The edit note is shown, and there is no control that edits or selects a profile.
- [ ] Loading and error states use the shared components; the rest of the page still renders if this read fails.
- [ ] Proved by: verify.ps1 -Task T-059 -CommandLine "npm --prefix web run typecheck", "npm --prefix web run build",
  "npm --prefix web run test", plus observations of the integrated view at desktop and 390 px widths.

## Owner decisions
- 2026-11-09 "Yes, start slice 3" — owner, Claude Code session, answering "Start Engine Settings slice 3, the settings
  card in the UI?"
- 2026-11-09 campaign brief: "Start with reusable fee, cost and trading-rule profiles visible when a user configures or
  inspects a run." and "Preserve the Finance Bento widget-home direction and the meaning of financial figures."
- ID verification 2026-11-09: no T-059 task file on any local branch, no branch, worktree, outputs folder or vault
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
- 2026-11-09 Claude Code / Opus 5.5: task created at base b7303e5; worktree task/T-059.

## Next action
Implement the schema, API call, section and tests; run typecheck, build and tests through verify.ps1.
