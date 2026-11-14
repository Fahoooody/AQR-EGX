# T-085 — Forward scorecard read-only API & Engine Settings cost profile bridge

Status: IN PROGRESS (worktree `C:\Users\mofah\Desktop\AQR-EGX-wt\T-085`, branch `task/T-085`)
Writer: Antigravity / Gemini 4 Hydrogen Medium, 2026-11-14 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-085`   Branch: `task/T-085`   Base: `a6c33eb` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home
Frontend checks: not needed (backend module, API contract, service, route, and unit tests only; no `web/` changes)

## Goal
Complete the backend bridge and read-only local API slice noted as still open on the T-056 Forward Scorecard checklist item:
1. Add `cost_from_fee_profile` and `list_scorecards` in `src/egxlab/research/scorecard.py` so frozen selections bind directly to Engine Settings (`execution.fees` / `execution.definition`) `FeeProfile` terms and `cost_identity` hashes (including per-home `home-*` scenario profiles) rather than requiring free-text scenarios alone.
2. Add typed API contracts (`ScorecardCostOut`, `ScorecardEntryOut`, `ScorecardItemOut`, `ScorecardsOut`) in `src/egxlab/api/contracts.py`, read-only `ReadService.scorecards` in `src/egxlab/api/service.py`, and `GET /api/v1/research/scorecards` in `src/egxlab/api/app.py`.
3. Enforce strict point-in-time `as_of` replay (later bars, later bar revisions, and selections stored after `as_of` never leak), strict origin separation (`DEMO`/`FIXTURE` vs `REAL`/`MANUAL` counted in `excluded_other_origin`), read-only store opening (no writer lock, zero DB byte mutations), explicit calendar verification reporting (`UNVERIFIED`), and clear separation of pending/matured/abstained/unavailable entries and software-verification vs forward-evidence boundaries.

## Scope
Editable:
- `docs/tasks/T-085-forward-scorecard-api-and-cost-profile.md` (this file)
- `src/egxlab/research/scorecard.py`
- `src/egxlab/api/contracts.py`
- `src/egxlab/api/service.py`
- `src/egxlab/api/app.py`
- `tests/unit/test_api_scorecards.py` (new)

Read-only / Untouched:
- Integration branch `claude/egx-quant-lab-build-xrej1s` (candidate will stay at `Status: REVIEW` awaiting separate merge approval)
- `newsdoc/*` / `N-01` (`T-037`), `web/`, `data/`, collector outputs, `config/fee_profiles.json`
- Short-selling rules (WORKER_RULES rule 7 untouched: `LONG` / `FLAT` / `ABSTAIN` only)

## Acceptance
- [ ] `cost_from_fee_profile` prices shipped (`owner-flat-egp2`, `scenario-flat-egp3`, `scenario-pct-1.1`) and home (`home-*`) fee profiles deterministically onto `CostAssumption` with `round_trip_bps`, exact `profile_id`, `profile_version` (binding `cost_identity`), and explicit status/identity/reference-notional `basis`; refuses non-positive notionals, unknown profiles, missing home stores, or `rule_schedule` profiles lacking rules without inventing zeros.
- [ ] `list_scorecards` returns frozen selections deterministically and optionally filters by `scorecard_id`.
- [ ] `GET /api/v1/research/scorecards` is read-only (DB SHA-256 unchanged, writer lock openable, no network calls), validates `as_of` (requiring timezone offset on datetimes, supporting `YYYY-MM-DD` Cairo EOD), filters strictly by home `origins`, counts `excluded_other_origin`, excludes selections stored after `as_of`, preserves pending/matured/abstained/unavailable & baseline metrics accurately, and reports `calendar_verification` and evidence notes honestly.
- [ ] All checks pass through `scripts\verify.ps1` on clean committed code (`test_api_scorecards.py`, `test_research_scorecard.py`, `test_api_app.py`, `test_default_suite_isolation.py`), followed by independent read-only `research` (`Model: pro`) review.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-085\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| — | — | Pending RED reproduction | — | — |

## Review
Pending implementation and clean-SHA PASS verification.

## Next action
Reproduce RED failure, implement `T-085`, verify on clean commit, obtain independent read-only `Model: pro` review, and leave at `Status: REVIEW` awaiting separate merge approval.
