# T-060 — Engine Settings slice 4: editable per-home scenario fee profiles (store, resolution, save action)

Status: DONE
Writer: Claude Code / Opus 5.5, since 2026-11-09 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-060   Branch: task/T-060   Base: e8bec3b
Resources: test-home
Frontend checks: not needed (backend and API only; the editing form on the settings card is slice 5)

## Goal
Let the owner create and edit SCENARIO fee profiles for a home without touching config files, with every edit kept,
every result bound to the exact version it ran with, and every run path that cannot see the home's profiles failing
closed rather than substituting another fee model.

## Design (writer's decision, recorded for review)
- Storage: append-only `UserFeeProfile` records in the home's own SQLite store (record id `<profile_id>@v<n>`, origin
  MANUAL). A save validates through `FeeProfile.from_dict` with kind and status forced to scenario/SCENARIO; ids must
  start with `home-` so a home profile can never shadow a shipped one; an identical save adds nothing; any change adds
  version n+1 and keeps every earlier version.
- Resolution: `load_profiles`, `get_profile`, `cost_model`, `cost_model_for`, `definition.cost_identity`,
  `rules_in_force` and `deployment_problems` take an optional `store`. With it, the latest version of each home profile
  is added to the shipped ones; without it, a `home-` id is unknown and raises (fail closed). Shipped profiles resolve
  exactly as before (their identities are pinned by T-057's test).
- Threading: the daily pipeline (fee model and both deployment checks), the research runner (fee model, recorded
  description, cost identity, rules in force) and the research loop's label lookups pass their store. The quant panel
  simulators keep refusing non-flat profiles.
- Binding: a home profile's description includes its version and save time, so every edit changes its identity; an
  approval evaluated under an earlier version is refused by the existing EXECUTION_RULES_CHANGED deployment check.
- Saving: write action `POST /api/v1/actions/fee-profile-save` (origin and session token checked like every write),
  through the existing writer-lock helper; the read-only listing shows each profile's source (shipped or home).

## Scope
Editable:
- docs/tasks/T-060-home-fee-profile-store.md (this file)
- src/egxlab/execution/fees.py, src/egxlab/execution/definition.py
- src/egxlab/pipeline.py, src/egxlab/research/runner.py, src/egxlab/research/loop.py (pass the store only)
- src/egxlab/ui/actions.py (save helper), src/egxlab/api/contracts.py, src/egxlab/api/service.py, src/egxlab/api/app.py
- docs/API.md
- tests/unit/test_home_fee_profiles.py (new), tests/unit/test_api_engine_settings.py (extend)
Read only: everything else, including research/strategy_binding.py (its deployment dict passes through unchanged),
quant/costs.py, config/fee_profiles.json and web/.
Out of scope: the editing form (slice 5); deleting or deactivating a profile; flat or rule-schedule home profiles;
shorting terms (rule 7); changing which profile a home is configured with.

## Acceptance
- [ ] Save: a valid scenario saves as v1; an identical save adds nothing; a change adds v2 and v1 stays readable;
  non-`home-` ids, shipped ids, malformed terms and non-scenario kinds are refused with a reason.
- [ ] Resolution: with the store a home profile resolves to its latest version and prices correctly; without the store
  it raises CostProfileError (never a substitute); shipped identities are unchanged.
- [ ] Binding: an edit changes `cost_identity` and `rules_in_force`'s COST_PROFILE, and `deployment_problems` reports
  EXECUTION_RULES_CHANGED for a definition evaluated under the earlier version.
- [ ] Threading: the pipeline's fee model and deployment checks, and the runner's fee model, description, identity and
  rules in force, receive the store (tests drive cost_model_for and the runner's helpers with a home profile).
- [ ] API: the save action is a write action (origin and token checked), returns the saved version, and the listing
  shows the home profile with source "home" and its identity.
- [ ] Proved by: verify.ps1 -Task T-060 -CommandLine "python -m pytest tests/unit/test_home_fee_profiles.py
  tests/unit/test_api_engine_settings.py tests/unit/test_fee_scenario_profiles.py tests/invariants" plus the broader
  research and API files.

## Owner decisions
- 2026-11-10 "Yes, integrate T-060" — owner, Claude Code session: names Claude Code / Opus 5.5 integrator of 7456870
  (record de63e4a and this record) into claude/egx-quant-lab-build-xrej1s.
- 2026-11-09 "Engine Settings slice 4" — owner, Claude Code session, choosing the next slice.
- 2026-11-07 founder direction (vault): "Changing costs, rules or exposed strategy parameters is a UI operation and does
  not require source edits." and "Editing a profile affects future runs while historical runs retain their original
  assumptions."
- ID verification 2026-11-09: no T-060 task file on any local branch, no branch, worktree, outputs folder or vault
  mention (writer's check).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-09 22:16 | PASS (4727 tests, 19 skipped, 0 failed), integration acceptance | 7853ae2 (merge), detached `AQR-EGX-wt\T-060-check`, -ExpectBranch DETACHED | `python -m pytest -q -p no:cacheprovider` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\runs\20261109T221607121Z_825bb3_7853ae28\stamp.json` |
| 2026-11-09 17:59 | PASS (4727 tests, 19 skipped, 0 failed) | 7456870, clean | `python -m pytest -q -p no:cacheprovider` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\runs\20261109T175924232Z_604cc3_74568704\stamp.json` |
| 2026-11-09 17:58 | PASS (focused) | 16e1300 + re-review minors (uncommitted, then 7456870) | `python -m pytest -q -p no:cacheprovider tests/unit/test_home_fee_profiles.py tests/unit/test_api_engine_settings.py` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\runs\20261109T175850579Z_872656_16e13000\stamp.json` |
| 2026-11-09 16:56 | PASS (4725 tests, 19 skipped, 0 failed) | 16e1300, clean | `python -m pytest -q -p no:cacheprovider` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\runs\20261109T165642927Z_dc376f_16e13000\stamp.json` |
| 2026-11-09 16:55 | PASS (52 tests, 0 skipped) | 3287692 + review fixes (uncommitted, then 16e1300) | focused: test_home_fee_profiles.py, test_api_engine_settings.py | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\runs\20261109T165549252Z_6b04b5_3287692b\stamp.json` |
| 2026-11-09 15:42 | FAIL: test_every_api_route_is_documented_as_read_or_write (write-route count pin 13/12; the new save action makes 14/13, updated in 16e1300) | 3287692, clean | `python -m pytest -q -p no:cacheprovider` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\runs\20261109T154248174Z_ca017a_3287692b\stamp.json` |
| 2026-11-09 15:41 | PASS (focused) | e8bec3b + slice changes (uncommitted, then 3287692) | focused home-profile and engine-settings tests | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\runs\20261109T154133266Z_b9b327_e8bec3b3\stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 7456870 | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT (confirmation of the re-review minors; reasoned from the diff). `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\REVIEW_16e1300.md`, section "Confirmation on 7456870" | Reviewed commit equals the last code-changing commit. |
| 16e1300 | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT_WITH_MINOR: all six earlier findings resolved; MINOR pin `__getattr__` recursion on copy; MINOR the research loop resolves through the writer store (safe: the writer lock blocks saves); AST guard is name-based; NIT "-0" stored apart from "0". Report `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\REVIEW_16e1300.md` | Fixed in 7456870 (guard; zero stored as "0"; the guard's limits documented, the end-to-end run is the behavioural proof). The loop is left on the writer store, with the reason recorded. |
| 3287692 | Claude Code subagent (egx-code-reviewer) / Sonnet 5.5, read-only | ACCEPT_WITH_MINOR: MAJOR/ESCALATE zero-fee profile saves as a legal model; MINOR exponent notation ("10" becomes "1E+1"); MINOR currency case; MINOR listing 500 on a table-less database; MINOR profile resolved per site in a run; NIT id 53 vs 52 characters; test gaps on store threading. Report `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-060\REVIEW_3287692.md` | All fixed in 16e1300. Zero-fee: refused (at least one fee term above zero); allowing an explicit zero-cost profile is an open OWNER decision. Per-site resolution: `pin_home_profiles` in `run_hypothesis`. Store threading: AST guard and end-to-end DEMO run with a mid-run save. |

## Log (newest first)
- 2026-11-10 Claude Code / Opus 5.5: integrated locally, merge 7853ae2 (code identical to 7456870); detached acceptance PASS; DONE. Not pushed.
- 2026-11-10 Claude Code / Opus 5.5: 7456870 confirmed ACCEPT; integration authorised by the owner.
- 2026-11-09 Claude Code / Opus 5.5: 3287692 slice, 16e1300 review fixes, 7456870 re-review minors; full suite PASS on
  7456870; status REVIEW. Integration waits for the owner to name the integrator.
- 2026-11-09 Claude Code / Opus 5.5: task created at base e8bec3b; worktree task/T-060.

## Next action
None for T-060. Owner: removal of worktrees T-060 and T-060-check; whether an explicit zero-cost home profile may be saved.
Next slice: Engine Settings slice 5 (editing form UI over fee-profile-save).
