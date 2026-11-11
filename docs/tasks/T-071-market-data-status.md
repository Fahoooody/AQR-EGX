# T-071 — Market data status: make fresh / partial / missing explicit

Status: IN_PROGRESS
Writer: WorkBuddy AI / Tencent Hunyuan Hy (director + implementer), since 2026-11-11 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-071   Branch: task/T-071   Base: ac91a2b (integration head)
Resources: test-home (unit/API tests use their own temporary homes; never port 8799, never the owner's running app).
Frontend checks: needed. `npm ci` in this worktree's `web\` (D6); typecheck, vitest and build through verify.ps1.
Integration/push: NOT part of this task. Left at the repository's approval gates.

## Why this base

T-070 is recorded DONE and integrated locally (`docs/tasks/T-070-run-pinning-view.md` Status: DONE;
`CHECKPOINT.md` line 172; closing merge `ac91a2b`). Its branch and worktree are left untouched. Its proposed follow-up
(add pins to daily reports) is a separate financial-boundary task and does not overlap. No task file in `docs/tasks/`
is IN_PROGRESS, and no `task/T-071` branch or worktree existed. Base is the current integration branch
`claude/egx-quant-lab-build-xrej1s` @ `ac91a2b`.

## Goal

The Completion Checklist's first priority for this assignment: make daily EGX market collection reliable and make the
app clear about whether the latest market data is fresh, partial or missing. This task fixes the **read/display** half
only. It does not change the scheduled task, source permissions, cooldowns, budgets, quotas, collection settings or
any live collection behaviour, and it starts no collection.

## Evidence traced (read-only, 2026-11-11 Cairo)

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

**Newer runs:** none. Newest run is `20261110T173004455Z`; newest snapshot is `20261110T173244Z`. Current time at
the check was 2026-11-11T11:33Z (13:33 Cairo), before the ~17:30Z scheduled run.

**Calendar dates remain uncertain.** `config/egx_calendar.csv` is UNVERIFIED (T-062 / checklist); run and snapshot
dates above are recorded calendar days and UTC instants, not asserted EGX trading sessions. No date in this task is
claimed to be a trading day or a holiday.

**Missed/stale capture is a different case:** on a day with no published snapshot (for example no run on 26 Oct or
8 Nov in these folders, and no snapshot on those dates), `latest_snapshot()` serves the previous usable snapshot and
`MarketService.status()` returns `available=True` with the old `built_at_utc`. Nothing in the response says how old
the served data is or that no newer capture exists. The UI chip reads "Served".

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

## Scope (exact)

- `src/egxlab/api/contracts.py`: add a read-only `MarketDataStatus` model and a `data_status` field on `MarketStatus`.
- `src/egxlab/api/market_view.py`: compute `data_status` in `status()` from recorded clocks and the stored `outcome`
  only. Reuse `FRESH_DAYS` from `egxlab.market.build` as the elapsed-days window. States:
  `MISSING` (no servable snapshot), `STALE` (served but older than the window — no newer capture published),
  `PARTIAL` (served, build verdict not OK — preserve its reasons verbatim), `RECENT` (served, build OK, within window),
  `UNKNOWN` (a clock cannot be read). Precedence MISSING > STALE > PARTIAL > RECENT; **all** applicable reasons are
  retained so a stale partial stays traceable. `outcome` is unchanged. No calendar claim: `calendar_verified=False`
  and an explicit note that the EGX calendar is UNVERIFIED.
- `web/src/schemas.ts`: add `outcome` and `data_status` so neither is stripped.
- `web/src/pages/MarketData.tsx`: show a plain-language status line with the state, the as-of/age basis, every reason,
  and the calendar-UNVERIFIED note; keep the existing "Not served" empty state and all component cards.
- Tests: `tests/unit/test_market_data_status.py` (new) and `web/src/marketData.test.tsx` (new cases). All tests use
  copies of saved artifacts or fixtures in `tmp_path`; none reads the live market home or the owner's collector.
- No change to: the scheduler, `Run-Collection.ps1` / `Run-Market-Pipeline.ps1`, source permissions, cooldowns,
  budgets, collector state, market_home, published snapshots, admission gates, or any write path.

## Acceptance

1. A reproduced failing test exists before the fix (FAIL stamp), then passes with the fix.
2. `/api/v1/market/status` for a copy of the 10 November saved snapshot reports PARTIAL with both recorded reasons
   unchanged, and `outcome` remains byte-faithful to the stored document.
3. The same saved snapshot with its recorded clocks shifted back past `FRESH_DAYS` reports STALE with an explicit
   "no newer capture published" reason and still retains the PARTIAL reasons.
4. A home with no servable snapshot reports MISSING.
5. The client contract keeps `outcome` and `data_status`; the page renders Partial / Stale / Missing and the reasons.
6. No state in this task asserts a trading session; the calendar-UNVERIFIED note is visible.
7. Checks through `scripts/verify.ps1` in the mandated form, with stamps linked below; full pytest, and typecheck,
   vitest and build for the frontend changes.

## Checks

(to be filled with stamps)

## Review

(to be filled)

## Limitations

(to be filled)

## Log (newest first)

- 2026-11-11 WorkBuddy AI: task created at base ac91a2b; worktree task/T-071; evidence traced.

## Next action

Reproduce the defect with a failing regression test, then implement the exact scope above.
