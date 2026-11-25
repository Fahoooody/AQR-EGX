# T-108 — EGX Price Status Evidence Matrix vs `T-106`

Status: DONE (locally integrated, not pushed)
Writer: Antigravity / Gemini 4 Argon (High), assigned 2026-11-25 Cairo (read-only evidence track)
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-108`   Branch: `task/T-108`   Base: `b2350a6eab5498c216bf14cb231bd2a109741d1c`
Resources: Read-only inspection of saved calendar notices, saved market snapshots, saved disclosures/bulletins, `T-106` code, and `outputs\egx_collection_v1` accessed strictly read-only via `egxlab.staging.collector_bridge.snapshot` (temporary copies outside repo under `outputs\tasks\T-108\scratch\`). Zero live collector requests.
Frontend checks: not needed (no `src/` or `web/` edits).

## Goal
Close the evidence gap behind EGX price status by inspecting saved calendar notices, market snapshots, and collector provenance through approved read-only paths; finding dated official notices or bulletins (where available) supporting examples of suspension/trading halt, no trades, and exchange closure; documenting what each source proves about instrument, session, and availability time; and building a case matrix comparing those evidentiary states against `T-106`'s behavior when a quote is stale or collection fails.

## Scope
Editable:
- `docs/tasks/T-108-egx-price-status-evidence-matrix.md` (this file)
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\**` (case matrix, evidence notes, scratch read-only SQLite snapshots)

Read only / Untouched:
- `src/**`, `web/**`, `tests/**`, `fixtures/**`, `C:\Users\mofah\Desktop\AQR-EGX`, `data/`, `outputs/egx_collection_v1` (accessed ONLY via `collector_bridge.snapshot`), shared vault files (`Active Work and Next Steps.md`, `Completion Checklist.md`, `CHECKPOINT.md`), `docs/WORKER_RULES.md`.

Out of scope:
- Live requests to the collector, running collector scripts, canonical data admission, app code edits (record any code proposal for coordinator scheduling), or pushing branches.

## Acceptance
- [x] **Approved read-only inspection:** Inspected saved calendar notices (`docs/evidence/`, `T-062`), saved market snapshots (`outputs\aqr_market_data_foundation_20261025\market_home`, `outputs\egx_collection_v1\data\market_home` / `runs` via read-only copy or `collector_bridge.snapshot`), and `T-106` (`src/egxlab/api/market_view.py`, `contracts.py`).
- [x] **Official notice examples:** Identified dated official notices or bulletins (locally saved or bounded public-source references; clearly recording any unavailable/unretained cases) for examples of (1) suspension/trading halt, (2) no trades, and (3) exchange closure/holiday.
- [x] **Evidentiary proof & clocks:** For each source, documented what it proves about instrument, session, and time of availability (`available_at` vs `recorded_at`, timezone certification) vs what stays unknown.
- [x] **Case matrix vs `T-106`:** Produced `outputs\tasks\T-108\EGX_PRICE_STATUS_EVIDENCE_MATRIX.md` with exact sources, expected AQR labels, comparison with `T-106` stale/lag/conflict/missing/quarantined/capture-failure cases, and explicit proof that a missing price or failed capture never proves a suspension or no-trade session.
- [x] **Independent read-only review:** Spot-check of consequential source claims returns `APPROVE` (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\REVIEW_T108.md`, Round 2 on `44757b54291a5f54242d44c303e6873e5caf07e7`, 0 blocking findings).

## Deliverables & Findings Summary (2026-11-25)
- **External Deliverables:**
  - `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\EGX_PRICE_STATUS_EVIDENCE_MATRIX.md`
  - `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\case_matrix.json`
  - `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\scratch\evidence_inspection_summary.json` (reproducible read-only inspection dump)
- **Read-Only Collector Provenance (`collector_bridge.snapshot`):**
  - Manifest `instance_id: collector_fa803ff23dd0a971`, SHA-256 `41c0616637ebd1cc2f6f9a2256c58acb1ec154d514609338e54d9b1286c4ae3a` (`provider_calls: 998`, `attempts: 878`, `captures: 682`, `archive_imports: 3`, `securities: 222`, `tasks: 7004`).
  - Whole-market snapshots (`egx|snapshot`): `26 succeeded`, `10 failed` (`SNAPSHOT_ABORTED` on `2026-10-25` due to lowercase `'KORA_r1.CA'`, `2026-11-15` interrupted after page 7, `2026-11-18` and `2026-11-19` DNS `getaddrinfo failed`).
  - Missing per-ISIN EGX histories (`egx|backfill`: `8 failed`, `6 captured_quarantined`) verified via `collector_bridge.verify_blob`: 6 ISINs (`EGBKRSK01CV` / `EGB69881L018` `attempt=869` sha256 `5bb0b7f86149140b954cd0f3fb4b8497016089275f0356b680947c311035d8f5`, `SWDY.CA` / `EGS3G0Z1C014` `attempt=873` sha256 `943a25f8be9e5abfe8e22a63a487b360a1925bff4fc4220f438a2c9ee590fd41`, `OLFI.CA`, `ATQA.CA`, `AMII.CA`, `GDWA.CA`) received HTTP 200 with a **246-byte F5 BIG-IP WAF `"Request Rejected"` HTML page**, while 6 ISINs (`BONY.CA`, `KORA.CA`, `NAPR.CA`, `VALU.CA`, `GOUR.CA`, `UBEE.CA`) received HTTP 500 with a **47-byte JSON error body** (`{"success":false,"message":"Server Error: 500"}`, sha256 `f12305f16dc293d34273266d6d61adc3a7d875ea5550f183fa8589cbd2132977`).
- **Three Target Evidentiary States:**
  1. **Suspension / Trading Halt:**
     - *Issuer-specific suspension & resumption (`DGTZ.CA`, `EGS74F71C015`, Digitise for Investment and Technology):* Publicly cited EGX decision on `2026-11-04` (Listing Rule Art. 53; overdue financial statements & Nov 3 BoD minutes). Cross-checked in locally saved snapshots: present in `market_snapshot_20261103T173401Z.json` (`label=2026-11-02`, `1.70 EGP`, `vol=567,242`, `trades=98`), completely **absent** from `/api/bff/egx/market-watch` across `20261104..20261107`, and **reappears** in `market_snapshot_20261109T173206Z.json` (`label=2026-11-08`, `1.86 EGP`, `vol=305,662`, `trades=60`) through `20261121T173206Z.json`.
     - *Issuer-specific ongoing suspension (`RTVC.CA`, `EGS70271C019`, Remco for Touristic Villages Construction):* Publicly cited EGX decision on `2026-11-12` (pending inquiry response + EGP 40,000 penalty). Cross-checked in locally saved snapshots: present through `market_snapshot_20261110T173244Z.json` (`label=2026-11-09`, `3.00 EGP`, `vol=1,713,778`, `trades=239`), then **absent** from `20261113..20261121` (listed in `egx_whole_market.notes` among 8 securities absent from the newest universe).
     - *Session-specific intraday circuit breaker (`2026-10-25`):* Publicly cited 30-minute market-wide trading halt on Sunday `2026-10-25` when EGX100 fell 10%; trading resumed to close with normal daily EOD bars, while the `2026-10-25` collector snapshot aborted independently on `'KORA_r1.CA'` lowercase identifier validation.
     - *Primary bulletin PDFs:* Recorded as `UNAVAILABLE` locally because `www.egx.com.eg` resets TCP connections (`RemoteDisconnected`, `T-096`).
  2. **No Trades (Active Listed Instrument with Zero Trades in an Open Session, vs Missing Quote):**
     - Across all **50** retained snapshots (`2026-10-25` to `2026-11-21`), `zero_volume_or_trades_count` is **`0`**. `/api/bff/egx/market-watch` never emits a row with `volume: 0` or `trades: 0`.
     - Instead, untraded open sessions either carry forward the prior traded session's `lastTradeDate`/`closePrice`/`volume`/`trades` under the new `writeTime` (`CFGH.CA` `2026-11-17` `0.107 USD` `vol=280` `trades=1` on `2026-11-21` snapshot where 221/222 peers are `2026-11-18`; `EOSB.CA` `2026-10-21` on `2026-10-25` snapshot where 223/224 peers are `2026-10-22`; `EGBKRSK01CV` `2026-10-29` and `SPHT.CA` `2026-10-04` on `2026-11-02` snapshot where 221/223 peers are `2026-11-01`; `ICLE.CA` `2026-09-08` on `2026-10-27`; `SAIB.CA` `2026-09-15` on `2026-11-01`) or temporarily omit the security from that session's market-watch capture (`EGBKRSK01CV` on `2026-10-27` and `2026-11-01`; `CFGH.CA` on `2026-10-28..31`).
     - Conversely, `COMI.CA` on `2026-11-21` proves that a lagging `lastTradeDate` (`2026-11-18` with `closePrice: 127.50`, `vol: 2,263,137` in market-watch vs `price-volume-points` `attempt=856` proving `COMI.CA` traded at `128.00` on `2026-11-18` and `127.50` on `2026-11-19`) can also be a provider date-label lag rather than a zero-trade session.
  3. **Exchange Closure / Holiday:**
     - Locally saved secondary captures reproducing verbatim EGX holiday announcements in `outputs/tasks/T-062/research/INDEX.csv` (20 verified files with SHA-256 digests, e.g. `zawya_oct8.html` `cb131f42b698153e06778e857012237dd4e048aa6dba8d97f69a2bc2a57f6254` for Thu `2026-10-08` Armed Forces Day closure vs Tue `2026-10-06` active session; `mv_jan25.html` `0040389bbd52e555398768bf85468230ee579c9f6b72b92d2e1d8c1bd71e714e` for Thu `2026-01-29` vs Sun `2026-01-25`) corroborated by `0/89` bars on closure dates in `bars2026_v14.csv` (`92e6ee14e625...`). Primary `egx.com.eg` capture remains `UNAVAILABLE` locally, keeping `config/egx_calendar.csv` `UNVERIFIED` (`calendar_verified: False`).
- **Comparison with `T-106` & Optional Coordinator Proposals:**
  - `T-106` (`MarketPriceStatus` in `src/egxlab/api/contracts.py:1492-1503` and `_enrich_card_price_status` in `src/egxlab/api/market_view.py:402-516`, rendered in `web/src/pages/MarketData.tsx:365-648` and `web/src/pages/Stock.tsx:324-383`) strictly upholds the rule that a missing price or failed capture never proves a suspension or no-trade session across all 12 matrix cases (`C-01`..`C-12`). `_enrich_card_price_status()` only ever emits `"CAPTURE_FAILED"`, `"STALE_HISTORY"`, `"UNRESOLVED"`, or `None` for `price_status.absence_reason` (e.g., on `market_snapshot_20261121T173206Z.json`, `None: 21` and `STALE_HISTORY: 201` with `1` `date_conflict` on `COMI.CA`; on `market_snapshot_20261116T173242Z.json`, `None: 18` and `STALE_HISTORY: 204`; on `market_snapshot_20261025T184123Z.json`, `None: 98` and `STALE_HISTORY: 128`; on `market_snapshot_20261102T173201Z.json` sha256 `37011de0a7ec555823b15e02052d05b2894863437ade8dd5c6dc55cac60d7f9e`, `None: 19` and `STALE_HISTORY: 207`), while surfacing missing/quarantined histories via `card.history.available == False` and `card.history.quality == "QUARANTINED"`.
  - Three strictly optional future enhancements (`P-1` snapshot modal session comparison on carried-forward outlier quotes, `P-2` surfacing per-ISIN F5 WAF / HTTP 500 history failure details from `attempts`, and `P-3` structured visibility for securities dropped from the latest market-watch universe) are recorded in Section 6 of `EGX_PRICE_STATUS_EVIDENCE_MATRIX.md` for coordinator scheduling.

## Owner decisions
- 2026-11-25 Swarm dispatch: Reserved `T-108` cleanly on `b2350a6e`; assigned to `price-evidence` (`Gemini 4 Argon (High)`). Strictly read-only on app code, canonical data, and live collector.

## Bookkeeping-only paths
This file (`docs/tasks/T-108-egx-price-status-evidence-matrix.md`) and external files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\`.

## Review
- **Round 1 (`a2185df2117b36bd7c00f749284b4a8bc14278c5`):** `CHANGES_REQUIRED` by `@reviewer` (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\REVIEW_T108.md`) — 3 blocking findings (`F-1` `MarketPriceStatus` schema/`absence_reason` values and counts, `F-2` verbatim UI strings from `MarketData.tsx`/`Stock.tsx`, `F-3` `20261102` snapshot SHA-256 and `T-062` `INDEX.csv` capture filenames/URLs/publication dates) + 1 non-blocking note (`stock.test.tsx` casing).
- **Round 2 (`44757b54291a5f54242d44c303e6873e5caf07e7`):** `APPROVE` by `@reviewer` (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\REVIEW_T108.md`) — 0 blocking findings; all 3 Round 1 findings + 1 note resolved and verified against live `_enrich_card_price_status()`, `collector_bridge.verify_blob`, `MarketData.tsx`/`Stock.tsx`, and `T-062/research/INDEX.csv`.

## Local integration authorization
- 2026-11-25 Cairo: Owner directed Codex, "Go on, integrate." Codex / GPT-6 owns this local integration. Detached verification precedes main-branch promotion. The pre-existing Claude tooling files will be preserved as in the 21 November integration.

## Local integration verification

25 November 2026. Combined merge `f316b8049af8d95ae798803fc9d0e5e510d36bd1` accepted in the clean detached `T-107-check` worktree. The UI tree matches the reviewed T-107 code byte for byte.

This task contributes its reviewed evidence record. Shared merged-build verification is recorded in `docs/tasks/T-107-remaining-ui-acceptance-repairs.md`.

## Next action
Carry the evidence matrix into the January calendar rollover and live freshness checks. Keep absence statuses unresolved without authoritative evidence.
