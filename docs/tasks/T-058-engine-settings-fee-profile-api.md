# T-058 — Engine Settings slice 2: read-only fee-profile API

Status: DONE (integrated locally 2026-11-09 at 55f2251 on the owner's "Yes, integrate T-058"; detached acceptance PASS; not pushed)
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
- [x] The endpoint lists every profile in config/fee_profiles.json with `describe()` unchanged and
  `identity == execution.definition.cost_identity(profile_id)`.
- [x] The home's configured `cost_profile` is marked; an unknown configured id is reported, not hidden or defaulted.
- [x] `usable_in` is truthful: replay for every kind (rule_schedule only with the rules it requires); the quant panel
  simulator only for flat_per_order (CostRefused otherwise).
- [x] `editable` is false with a plain note saying how profiles change today and that saved results keep the identity
  they ran with.
- [x] Read only: the database file is byte-identical after the call; the route is not a write action.
- [x] Proved by: verify.ps1 -Task T-058 -CommandLine "python -m pytest tests/unit/test_api_engine_settings.py
  tests/unit/test_api_app.py tests/unit/test_fee_scenario_profiles.py"

## Owner decisions
- 2026-11-09 "Engine Settings slice 2" — owner, Claude Code session, choosing the next slice.
- 2026-11-09 "Yes, integrate T-058" — owner, Claude Code session, answering "Shall I integrate T-058 locally as the
  named integrator?" (names Claude Code / Opus 5.5 integrator; local integration only, no push)
- 2026-11-09 campaign brief: "Start with reusable fee, cost and trading-rule profiles visible when a user configures or
  inspects a run. Record the effective date, source, units, assumptions and profile version." — owner campaign brief
- Writer's scoping decision (recorded for review): the per-home editable store is split out because `get_profile` is
  called without a home by definition.cost_identity, quant/costs.py, research/loop.py and others.
- ID verification 2026-11-09: no T-058 task file on any local branch, no branch, worktree, outputs folder or vault
  mention (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
Shared interpreter, test-home resources; stamps under C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-058\runs\.
"Broad" = every tests/unit/test_api_*.py file, test_market_api.py, test_fee_scenario_profiles.py and all of tests/invariants.
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-09 14:58 | PASS POST-INTEGRATION (errors="0" failures="0" skipped="3" tests="774" ) | DETACHED merge 55f22519, 0 changed paths | verify.ps1 -Task T-058 -ExpectBranch DETACHED -CommandLine "python -m pytest <broad> -q" (worktree T-058-check) | runs/20261109T145757485Z_e5989b_55f22519 |
| 2026-11-09 14:44 | PASS FINAL (774 tests: 771 passed, 3 skipped) | CLEAN HEAD 17b61dc7 | verify.ps1 -Task T-058 -CommandLine "python -m pytest <broad> -q" | runs/20261109T144450475Z_ca611c_17b61dc7 |
| 2026-11-09 14:44 | PASS (9 passed) | HEAD e4a8859 + review fixes (committed as 17b61dc) | verify.ps1 -Task T-058 -CommandLine "python -m pytest tests/unit/test_api_engine_settings.py -q" | runs/20261109T144413769Z_25589c_e4a88592 |
| 2026-11-09 14:43 | FAIL (1 of 9: my new test matched "research runs" case-sensitively; the note says "Research runs". Test corrected, code unchanged) | same | same | runs/20261109T144352044Z_ad8941_e4a88592 |
| 2026-11-09 14:34 | PASS (771 tests: 768 passed, 3 skipped) | CLEAN HEAD e4a88592 | verify.ps1 -Task T-058 -CommandLine "python -m pytest <broad> -q" | runs/20261109T143455169Z_ae4f49_e4a88592 |
| 2026-11-09 14:33 | PASS (62 passed, 0 skipped: the importorskip guards did not skip) | HEAD 06c73ab + implementation (committed as e4a8859) | verify.ps1 -Task T-058 -CommandLine "python -m pytest <acceptance files> -q" | runs/20261109T143354868Z_76132a_06c73ab4 |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| e4a8859 | Claude Code egx-code-reviewer / Sonnet 5.5, read-only (writer: Opus 5.5) | ACCEPT_WITH_MINOR. MAJOR-1: configured_note said "this home's runs use {configured}", but only the daily pipeline reads Settings.cost_profile (pipeline.py:231/233/275/896); research runs use cfg cost_profile with default owner-flat-egp2 (research/runner.py:70/202). MINOR-2: the rule_schedule note said VERIFIED, but demo allows FIXTURE/DEMO rules (pipeline.py:95). MINOR-3: no broken-config test. NIT-4: an empty setting was reported as unknown, although cost_model_for defaults it | All fixed in 17b61dc with tests (notes name only the paths that read the setting; mode-aware rule note; 500 test; empty means default). Report: outputs\tasks\T-058\REVIEW_e4a8859.md |
| 17b61dc (final code) | same | ACCEPT. NIT: "replays" could read "standalone replays" (the daily report's own replays use the configured profile) | Not changed: the note already says the daily report uses the configured profile, and editing now would move the code past the reviewed commit. Report: outputs\tasks\T-058\REVIEW_17b61dc.md |

## Log (newest first)
- 2026-11-09 Claude Code / Opus 5.5 (integrator): owner said "Yes, integrate T-058". Merged --no-ff as 55f2251 (code
  identical to 17b61dc); detached T-058-check acceptance PASS.
- 2026-11-09 Claude Code / Opus 5.5: final code 17b61dc; FINAL clean stamp ca611c PASS (771 passed, 3 skipped); review
  ACCEPT_WITH_MINOR, fixed, then ACCEPT. Status REVIEW.
- 2026-11-09 Claude Code / Opus 5.5: task created at base 06c73ab; worktree task/T-058.

## Next action
Owner decisions only: whether to push the integration branch (D5) and whether worktrees T-058 and T-058-check are
removed. Product next: Engine Settings slice 3 (web/ schema and a read-only settings card that consumes this endpoint).
