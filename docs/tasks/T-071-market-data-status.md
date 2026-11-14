# T-071 — Market data status: make fresh / partial / missing explicit

Status: DONE (integrated locally at `df1612b2` / final batch `74048416`, not pushed)
Writer: WorkBuddy AI / Tencent Hunyuan Hy (director + implementer), 11–12 November 2026 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-071   Branch: task/T-071   Base: ac91a2b (integration head)
Commits: 80f6471 (fix) -> e42ad80 (independent-review fixes) -> 5ed2ec6 (test-only caveats) -> 5d47c9c (isolation-guard
fix, test-only). Last code-changing commit: e42ad80; 5ed2ec6 and 5d47c9c change tests only.
Resources: test-home (unit/API tests use their own temporary homes; never port 8799, never the owner's running app).
Frontend checks: needed. `npm ci` in this worktree's `web\` (D6); typecheck, vitest, build and e2e through verify.ps1.
Integration/push: NOT part of this task. Left at the repository's approval gates.

## Why this base

T-070 is recorded DONE and integrated locally (`docs/tasks/T-070-run-pinning-view.md` Status: DONE;
`CHECKPOINT.md`; closing merge `ac91a2b`). Its branch and worktree are left untouched. Its proposed follow-up
(add pins to daily reports) is a separate financial-boundary task and does not overlap. No task file in `docs/tasks/`
was IN_PROGRESS, and no `task/T-071` branch or worktree existed. Base is the current integration branch
`claude/egx-quant-lab-build-xrej1s` @ `ac91a2b`. Historical backtest dataset purchase and vendor investigation were
kept outside this assignment.

## Goal

The first priority of this assignment: make daily EGX market collection reliable and make the app clear about
whether the latest market data is fresh, partial or missing. This task fixes the **read/display** half only. It does
not change the scheduled task, source permissions, cooldowns, budgets, quotas, collection settings or any live
collection behaviour, and it starts no collection.

## Evidence traced (read-only)

Paths read (no writes): `outputs/egx_collection_v1/data/runs`, `outputs/aqr_market_data_foundation_20261025/market_home`,
`AQR-EGX/data/pipeline/runs`. Direct reading of the collector's run records was explicitly instructed by the owner
for this investigation; the app itself still reads that collector only through `collector_bridge.snapshot`.

Recent scheduled runs (UTC stamps; Cairo = UTC+2 after the October DST change, UTC+3 before it — the exact
Cairo offset for 26–29 October is not re-verified here):

| Run (UTC) | launcher outcome | market pipeline | snapshot published |
|---|---|---|---|
| 20261103T173003250Z | DEGRADED_MARKET_OUTPUT / exit 3, optional `public-document-sample` failed | PARTIAL / 2 / published | `market_snapshot_20261103T173401Z.json`, 225 securities, PARTIAL |
| 20261105T173003919Z | same | PARTIAL / 2 / published | `..._20261105T173300Z.json`, 222, PARTIAL |
| 20261107T173005351Z | same | PARTIAL / 2 / published | `..._20261107T173236Z.json`, 222, PARTIAL |
| 20261109T173003582Z | same | PARTIAL / 2 / published | `..._20261109T173206Z.json`, 224, PARTIAL |
| 20261110T173004455Z | same | PARTIAL / 2 / published | `market_snapshot_20261110T173244Z.json`, 224, PARTIAL |

**10 November verified from the records.** `run.json` shows primary EGX steps (`egx-market-observation`,
`egx-history-refresh`, `egx-history`) exit 0 with HTTP 200; `yahoo-history` exits 0 but all 10 attempted instruments
were 404 (7) or quarantined on `instrument_type_mismatch` (3); `public-document-sample` exits 1 with
`CIB_INDEX: SourceRejected: Returned an access-rejection or bot-check page`. The published snapshot has 224 securities,
`outcome.state=PARTIAL`, `publishable=true`, `exit_code=2`, `component_states`: egx_whole_market OK,
egx_price_history OK, yahoo_price_history BLOCKED, egx_documents BLOCKED, mubasher OK, and two concrete reasons
(INSTRUMENT_TYPE_MISMATCH, SOURCE_BOT_CHECK). `counts`: 224 with a quote, 210 with history, 3 with financials.

This is an **optional/non-required source failure with a legitimate, published PARTIAL result**, NOT a missed market
capture. `REQUIRED_COMPONENTS` are egx_whole_market, egx_price_history, mubasher; all three are OK. The partial result
and its reasons must be preserved, not made green or suppressed.

**Newer runs.** Checked 11 Nov 13:33 Cairo and again 12 Nov 21:30 Cairo: none. Newest run is
`20261110T173004455Z`; newest snapshot is `20261110T173244Z`. No `run.json` and no snapshot exist for 11 or 12
November, so two scheduled collection days produced no saved capture. That is a real **missed/stale capture window**
and an open reliability finding. `schtasks /Query` is blocked by the WorkBuddy sandbox's program blacklist, so the
scheduler state could not be independently queried; it was not retried and no workaround was attempted. Restoring or
investigating the scheduled task is an owner decision and is outside this change.

**Calendar dates remain uncertain.** `config/egx_calendar.csv` is UNVERIFIED (T-062 / checklist); run and snapshot
dates above are recorded calendar days and UTC instants, not asserted EGX trading sessions. No date in this task is
claimed to be a trading day or a holiday.

**Missed/stale capture is a different case:** on a day with no published snapshot, `latest_snapshot()` serves the
previous usable snapshot and `MarketService.status()` returns `available=True` with the old `built_at_utc`. Nothing
in the response says how old the served data is or that no newer capture exists. The UI chip reads "Served".

## Defect (reproduced first with a failing test)

The market status has no snapshot-level data state:
1. The backend `A.MarketStatus` carries `outcome` (state, publishable, exit code, reasons, component_states), but the
   client contract `web/src/schemas.ts::MarketStatus` has no `outcome` key. Zod strips unknown keys, so the build's
   own PARTIAL verdict and its reasons are silently dropped before the page sees them. The page's headline says only
   "Served" and "N of M collection components report OK".
2. No field reports the age of the served snapshot or that no newer capture was published. A missed/stale capture is
   displayed identically to a fresh one, apart from a small "built <date>" line.

Consequence: the owner cannot tell at a glance whether the latest market data is fresh, partial or missing, and a
legitimate partial result's reasons are not shown at the snapshot level.

Reproduction: `tests/unit/test_market_data_status.py` failed with `KeyError: 'data_status'` before the fix.
FAIL stamp `outputs/tasks/T-071/runs/20261111T113642481Z_cdf814_ac91a2b8`.

## Scope (exact, as delivered)

- `src/egxlab/api/contracts.py`: new read-only `MarketDataStatus` model and a `data_status` field on `MarketStatus`.
- `src/egxlab/api/market_view.py`: `snapshot_data_status()` and `_as_utc()`, wired into both branches of
  `MarketService.status()`. Computed from recorded clocks and the stored `outcome` only; reuses `FRESH_DAYS` (3) from
  `egxlab.market.build`. States MISSING (no servable snapshot), STALE (served but older than the window — no newer
  capture published), PARTIAL (served, build verdict not OK — reasons verbatim), RECENT (served, build OK, within
  window), UNKNOWN (a clock or the verdict is unreadable, including a recorded clock ahead of the service clock).
  Precedence MISSING > STALE > PARTIAL > RECENT; **all** applicable reasons are retained so a stale partial stays
  traceable. An unservable newer build is also named as a reason. `outcome` is unchanged. No calendar claim:
  `calendar_verified=False` and an explicit UNVERIFIED note.
- `web/src/schemas.ts`: `outcome` and `data_status` added so neither is stripped; `TMarketDataStatus` exported.
- `web/src/pages/MarketData.tsx`: `DataStatusBlock` shows the state, as-of clock, elapsed age, every reason and the
  calendar note; short chip words with the full explanation in `title` (no phone overflow); a "Build verdict" line.
- Tests: `tests/unit/test_market_data_status.py` (new; 14 cases incl. frozen-clock boundary, future clock, UNKNOWN,
  built-clock fallback, `_as_utc` edges, unservable newer build, real saved-artifact parity marked `live_data`) and
  6 new cases in `web/src/marketData.test.tsx`. All use copies of saved artifacts or fixtures in `tmp_path`; none
  reads the live market home for a default check (the one `live_data` test is deselected by default and was run
  explicitly). The external path lives in a module-level `LIVE_*` constant per T-021's isolation guard.
- No change to: the scheduler, `Run-Collection.ps1` / `Run-Market-Pipeline.ps1`, source permissions, cooldowns,
  budgets, collector state, market_home, published snapshots, admission gates, or any write path.

## Acceptance — delivered scope only

1. Reproduced failing test exists (FAIL stamp `cdf814`), then passes. **PASS**.
2. `/api/v1/market/status` for a copy of the 10 November saved snapshot reports PARTIAL with both recorded reasons
   unchanged, and `outcome` byte-faithful to the stored document. **PASS** (`7f8f84`, `01ad0e`).
3. The same saved snapshot with its clocks shifted past `FRESH_DAYS` reports STALE, with an explicit "no newer
   capture published" reason, and still retains the PARTIAL reasons. **PASS** (`7f8f84`, `01ad0e`).
4. A home with no servable snapshot reports MISSING. **PASS**.
5. The client contract keeps `outcome` and `data_status`; the page renders Partial / Stale / Missing / Recently
   published and the reasons. **PASS** (`6aaf79`, `22b681`).
6. No state asserts a trading session; the calendar-UNVERIFIED note is visible. **PASS** (review + `7f8f84`, `6aaf79`).
7. Checks through `scripts/verify.ps1` in the mandated form, with stamps linked below. **PASS for the focused,
   market-suite, all frontend checks and the clean `tests/unit -m "not slow"` broad partition re-run (4194 tests,
   0 failed, 16 skipped). The monolithic unfiltered full pytest did NOT complete — see Limitations.**

## Checks (all through `scripts\verify.ps1`, from this worktree root)

| Check | Verdict | Stamp (`outputs/tasks/T-071/runs/`) |
|---|---|---|
| Reproduction before the fix | FAIL (expected), 5 tests, `KeyError: 'data_status'` | `20261111T113642481Z_cdf814_ac91a2b8` |
| Focused regression after the fix | PASS, 5 tests | `20261111T113829515Z_04c5f0_ac91a2b8` |
| Market API + outcome + publication + regression | PASS, 56 tests | `20261111T114102285Z_ce4224_ac91a2b8` |
| Frontend typecheck | PASS | `20261111T114210417Z_5f8db0_ac91a2b8` |
| Focused `marketData.test.tsx` (22 tests) | PASS | `20261111T114350119Z_d376de_ac91a2b8` |
| Full vitest (693) | PASS | `20261111T114420255Z_f7038a_ac91a2b8` |
| Frontend build | PASS | `20261111T114511171Z_396a7d_ac91a2b8` |
| Playwright + axe + measured-contrast e2e (30) | PASS | `20261111T115926966Z_47075f_ac91a2b8` |
| Review-fix regression (42 tests) | PASS | `20261111T121835912Z_b76875_80f6471f` |
| **On 5ed2ec6:** focused regression incl. real saved-artifact parity (`--live-data`), 14 tests | PASS | `20261111T122958145Z_7f8f84_5ed2ec6a` |
| Market API / outcome / publication, 51 tests | PASS | `20261111T123017628Z_b483c0_5ed2ec6a` |
| Frontend typecheck | PASS | `20261111T123040073Z_7d90f3_5ed2ec6a` |
| Full vitest, 694 tests | PASS | `20261111T123110137Z_6aaf79_5ed2ec6a` |
| Frontend build | PASS | `20261111T123217338Z_0bb41d_5ed2ec6a` |
| Playwright + axe + measured-contrast e2e, 30 tests | PASS | `20261111T123250956Z_22b681_5ed2ec6a` |
| `tests/unit -m "not slow"` broad partition (4194 tests, 68 min) | **FAIL (1 test)**: `test_default_suite_isolation.py::test_no_default_test_module_names_an_external_path_outside_a_live_context` — my new module named an external path outside a `LIVE_*` constant | `20261112T193331580Z_b66d4f_5ed2ec6a` |
| T-021 isolation guard + full regression after the `LIVE_SAVED_SNAPSHOT` fix, 32 tests | PASS | `20261112T204402647Z_01ad0e_5ed2ec6a` |
| `tests/unit -m "not slow"` broad partition re-run on final commit `02930f3`: 4194 tests, 0 failed, 0 errors, 16 skipped, 3957 s | **PASS** | `20261112T204705334Z_98e762_02930f30` |

The earlier broad partition's other 4193 tests passed (16 skipped); its only failure was the isolation guard, a static
scan of the test modules, now re-verified PASS and then re-run clean on the final commit. The fix changed one test file
only (a constant rename); no production code changed. The clean re-run's stamp has no state differences, no evidence
violations and no external protected changes. Its log carries a pre-existing `PytestUnhandledThreadExceptionWarning`
(`PermissionError` on a `quant.sqlite.writer.lock` in `test_quant_review_6efed4a.py` after cleanup); it is a resource
warning in a background thread, unrelated to this change, and did not fail the suite.

Interrupted runs left folders with no `stamp.json` and prove nothing; they are not claimed:
`20261111T114547039Z_79e05e`, `20261111T115628373Z_ae37e7`, `20261111T120259188Z_ecfa9a`,
`20261111T122134571Z_f79682`, `20261111T122939132Z_973734`, `20261111T134409279Z_0c0b4d`.

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
|---|---|---|---|
| `80f6471` | Independent read-only review agent / reasoning model (`outputs/tasks/T-071/REVIEW_80f6471.md`) | **ACCEPT_WITH_MINOR**, no MAJOR. F1 MINOR: a future/skewed recorded clock was clamped to `age_days=0` and read as RECENT — the one freshness overclaim. F2: `now` parameter unused. F3: no UNKNOWN / future / fallback / `_as_utc` tests; external parity test hardcoded path. F4: long chip words could overflow at 390 px. F5: "since publication" wrong when the built clock is used. F6–F9 INFO: chip caveat placement, unreachable fallback, `__all__`, differing `calendar_note` defaults. | All fixed in `e42ad80` (F1: future clock -> UNKNOWN with `age_days=None`; F2/F3: frozen-clock helper tests; F4: short chip words + `title`; F5: "since the recorded as-of time"; F9: aligned zod default and `__all__`). F6–F8 accepted/recorded. |
| `e42ad80` | Same reviewer, confirmation pass (appended to the same report) | **CONFIRMED / ACCEPT**. Verified against the real diff: no new defect, no pydantic↔zod parity break, no write path / schedule / permission / stored-data change. Non-blocking caveats: no RECENT UI test, `skipif` external path. | Closed by test-only `5ed2ec6`: RECENT UI test added, external parity test marked `live_data`. Reviewer ran no checks and claimed none; all PASS claims here come from the stamps above. |
| `5d47c9c` | Lead (WorkBuddy AI), read of the one-file diff | T-021 isolation guard finding from the broad partition. | Fixed by renaming the external path constant to `LIVE_SAVED_SNAPSHOT` and keeping every use inside the `live_data` test. Guard + regression PASS (`01ad0e`). No production code changed. |

## Limitations

- **The monolithic unfiltered full pytest did NOT complete in this environment; no unfiltered full-suite PASS is
  claimed.** An unfiltered `python -m pytest -q` run was stopped after 74 min of CPU-bound progress through four
  pre-existing `@pytest.mark.slow` Hawkes Monte-Carlo tests in `tests/unit/test_quant_hawkes_independent.py` (500
  streams, 240x19 bootstrap draws, per-test timeouts up to 1500 s). A `-m "not slow"` run reached the same point and
  then hung when the WorkBuddy session ended. What IS claimed: a clean `tests/unit -m "not slow"` broad partition PASS
  on the final commit (4194 tests, 0 failed, 16 skipped, stamp `98e762`). Its slowest cases are pre-existing
  statistical Monte-Carlos (263 s / 247 s / 242 s / 239 s / 174 s / 149 s ...). The 4 `slow`-marked Hawkes tests and
  the `tests/invariants` partition were not run as a broad check.
- The 3-day window is the repo's existing `FRESH_DAYS`, not a new owner-approved policy. It is elapsed days since
  recorded publication, not a trading-calendar claim; the EGX calendar stays UNVERIFIED. A 2-day gap (such as the
  missed 11/12 Nov runs) therefore reads PARTIAL from the stored verdict, not STALE, until the window elapses. A
  shorter "expected daily capture" signal would need a verified calendar and the owner's schedule decision.
- Light-theme contrast was not separately scanned (the e2e check runs dark).
- Not observed by eye in a browser; the e2e check scans Market data at 1440 and 390 px in installed Edge.
- No integration, no push, no detached acceptance check: those are the repository's approval gates.

## Log (newest first)

- 12 Nov 2026 WorkBuddy AI: clean broad partition re-run on `02930f3` PASS, 4194 tests / 0 failed / 16 skipped
  (`20261112T204705334Z_98e762_02930f30`); task record finalized.
- 12 Nov 2026 WorkBuddy AI: broad `tests/unit` partition found the T-021 isolation violation; fixed in `5d47c9c`,
  guard + regression PASS (`01ad0e`); task record and campaign checkpoint / Completion Checklist updated.
- 12 Nov 2026 WorkBuddy AI: rechecked for newer runs (none on 11/12 Nov — missed capture window); scheduler state
  blocked by sandbox; final handoff prepared.
- 11 Nov 2026 WorkBuddy AI: final code `e42ad80` after independent review; test-only `5ed2ec6`; all focused,
  market-suite and frontend stamps PASS on `5ed2ec6`.
- 11 Nov 2026 WorkBuddy AI: independent review ACCEPT_WITH_MINOR on `80f6471`, fixes and confirmation ACCEPT.
- 11 Nov 2026 WorkBuddy AI: defect reproduced (FAIL), fix `80f6471`, regression PASS; task created at base ac91a2b.

## Integration & Acceptance (Batch 5 — Closed)

- Owner-authorized local integration landed `task/T-071` on `claude/egx-quant-lab-build-xrej1s` at `df1612b2e982971df19ef200949b87ac8e50d669`, followed by Batch 5 peers `T-079` (`b2efb755`), `T-083` (`9718c209`), and `T-084` (`7404841638288792de640729254b4d1eb21deb12`).
- Detached acceptance suite on merged `74048416` (`T-083-check`, recorded under `outputs/tasks/T-083/runs/`):
  - `20261114T011428369Z_0c77b3_74048416`: PASS (`pytest --live-data` + Batch 5 backend tests, 120 passed, 1 warning)
  - `20261114T012332901Z_f1d69e_74048416`: PASS (frontend `tsc` typecheck)
  - `20261114T012346209Z_93db78_74048416`: PASS (Vitest full suite, 43 files / 696 passed)
  - `20261114T012422034Z_f5f4b9_74048416`: PASS (Vite production build)
  - `20261114T012438474Z_fdc505_74048416`: PASS (Playwright e2e, 30 passed)
  - `20261114T013301661Z_4d53b4_74048416`: PASS (`pytest -m invariant`, 567 passed, 3 skipped, 4313 deselected, 1 warning)
  - `20261114T014856558Z_1feb1b_74048416`: PASS (combined `T-071`+`T-079`+`T-083` live browser & API walkthrough `COMBINED_T071_T079_T083_PASS`: Market Data Partial/UNVERIFIED/bot-check/mismatch flags & Staging collector vs expansion lineage)

## Next action
Done locally (not pushed; worktree preserved). Push, worktree cleanup, and scheduled collector recovery remain separate owner actions.
