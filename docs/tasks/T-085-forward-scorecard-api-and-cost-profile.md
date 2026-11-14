# T-085 — Forward scorecard read-only API & Engine Settings cost profile bridge

Status: DONE (integrated locally on claude/egx-quant-lab-build-xrej1s, not pushed)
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
- [x] `cost_from_fee_profile` prices shipped (`owner-flat-egp2`, `scenario-flat-egp3`, `scenario-pct-1.1`) and home (`home-*`) fee profiles deterministically onto `CostAssumption` with `round_trip_bps`, exact `profile_id`, `profile_version` (binding `cost_identity`), and explicit status/identity/reference-notional `basis`; refuses non-positive notionals, unknown profiles, missing home stores, or `rule_schedule` profiles lacking rules without inventing zeros.
- [x] `list_scorecards` returns frozen selections deterministically and optionally filters by `scorecard_id`.
- [x] `GET /api/v1/research/scorecards` is read-only (DB SHA-256 unchanged, writer lock openable, no network calls), validates `as_of` (requiring timezone offset on datetimes, supporting `YYYY-MM-DD` Cairo EOD), filters strictly by home `origins`, counts `excluded_other_origin`, excludes selections stored after `as_of`, preserves pending/matured/abstained/unavailable & baseline metrics accurately, and reports `calendar_verification` and evidence notes honestly.
- [x] All checks pass through `scripts\verify.ps1` on clean committed code (`31f22421`, 81 pytest cases), followed by independent read-only `research` (`Model: pro`) review (`APPROVED_WITH_NOTES`, zero blocking findings).

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-085\runs\<stamp>\stamp.json`.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T02:07Z | PASS | `31f2242183a5bbc9ced5fca342c6740789850fe2` (clean, 0 changed paths) | `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe -m pytest tests/unit/test_api_scorecards.py tests/unit/test_research_scorecard.py tests/unit/test_api_app.py tests/unit/test_default_suite_isolation.py -q` (81 passed) | `20261114T020727436Z_6e741c_31f22421` |
| 2026-11-14T01:56Z | FAIL | `a6c33ebe28a9e5572ddf86cfaf71a4e6b41cd488` (+2 changed paths, pre-implementation RED) | `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe -m pytest tests/unit/test_api_scorecards.py -q` (`AttributeError: cost_from_fee_profile`) | `20261114T015640961Z_f98012_a6c33ebe` |

## Review
Independent read-only review completed by `research` subagent (`Model: pro`, conversation `2965f0b4-4b4d-43c0-8c54-6d8c58094b7e`) on commit `31f2242183a5bbc9ced5fca342c6740789850fe2`: **APPROVED_WITH_NOTES** (zero blocking findings; full report in `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-085\REVIEW_31f2242.md`).

## Next action
Done locally on `claude/egx-quant-lab-build-xrej1s` (not pushed; worktree retained per owner cleanup boundary). UI exposure of `/api/v1/research/scorecards` proceeds in `T-087`.

## Local Integration & Combined Acceptance (Batch 6)
- **Merged locally**: `task/T-085` merged into `claude/egx-quant-lab-build-xrej1s` at `a5fcd00` alongside `task/T-086` at `d3ea99f` (zero file conflicts).
- **Combined Check 1 (`309` passed, exit `0`, detached `d3ea99ff`)**: `python -m pytest tests/unit/test_api_scorecards.py tests/unit/test_research_scorecard.py tests/unit/test_integrated_outage_quota_stale_flows.py tests/unit/test_market_data_status.py tests/invariants/test_pipeline_daily.py tests/unit/test_api_app.py tests/unit/test_default_suite_isolation.py tests/unit/test_ca_ratio_forms.py tests/unit/test_ca_notice.py tests/unit/test_ca_transcript.py -q` — stamp `20261114T121654802Z_d4fc5d_d3ea99ff`.
- **Combined Check 2 (`COMBINED_T085_T086_ACCEPTANCE_PASS`, exit `0`, detached `d3ea99ff`)**: verified `cost_from_fee_profile` (`owner-flat-egp2` = `4` bps, `scenario-pct-1.1` = `220` bps, per-home `home-custom` = `50` bps with store and failing closed without store, zero/unknown refusal), point-in-time `GET /api/v1/research/scorecards` (`as_of` before maturity `PENDING` vs after maturity `MATURED` `0.078` net return, `excluded_other_origin == 1`, `UNVERIFIED` calendar, no future selection/bar leak, `400` on malformed `as_of`) running alongside `/api/v1/market/status` (`PARTIAL`), `/api/v1/system`, and `/api/v1/system/freshness` with unchanged DB SHA-256 — stamp `20261114T122527458Z_cca972_d3ea99ff`.
