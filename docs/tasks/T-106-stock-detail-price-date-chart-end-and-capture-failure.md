# T-106 — Stock Detail Price Date, Chart End, and Capture Failure Provenance

Status: DONE (review-ready, not integrated, not pushed)
Writer: Antigravity / Gemini 4 Neon (Medium), 2026-11-21 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-106   Branch: task/T-106   Base: 7fcbd521a8e9ca3c27f8ac51e195830e3a1ed11d (claude/egx-quant-lab-build-xrej1s incl. T-105)   Code HEAD: de0095687e560f55019821b61f3783fe23cdb888
Resources: test-home (offline isolated fixtures + read-only verification against retained snapshots; zero live collection)
Frontend checks: npm ci in this worktree's web\, typecheck, vitest (47 files / 714 passed), vite build, and Playwright e2e (6 passed: desktop 1440x900 + iPhone 390x844 + keyboard + light/dark WCAG AA contrast; Playwright browser emulation only, no physical iPhone tested)

## Goal
Repair Stock Detail (collector-backed `MarketData.tsx` and report-backed `Stock.tsx`, preserving Finance Bento design and T-105 earnings evidence) and `MarketService` so the founder can immediately tell:
1. What date the displayed price belongs to (keeping source session label, collection time, and chart/snapshot build time distinct),
2. Where the chart ends and whether a newer quote sits outside the plotted history or disagrees with history dates, and
3. Whether the collection feed supplying that view failed (scoped strictly to the affected feed, leaving independently current quotes accurate), while preserving missing/quarantined history behavior and never claiming "no trades" or "suspended" without affirmative dated exchange evidence.

## Scope
Editable:
- `docs/tasks/T-106-stock-detail-price-date-chart-end-and-capture-failure.md` (this file)
- `src/egxlab/api/contracts.py`
- `src/egxlab/api/market_view.py`
- `tests/unit/test_stock_detail_price_provenance.py`
- `web/src/schemas.ts`
- `web/src/pages/MarketData.tsx`
- `web/src/pages/Stock.tsx`
- `web/src/marketData.test.tsx`
- `web/src/pages/stock.test.tsx`
- `web/e2e/stock-price-provenance.e2e.ts`

Read only / Untouched:
- `C:\Users\mofah\Desktop\AQR-EGX` (main checkout), `data/`, `outputs/egx_collection_v1`, `outputs/aqr_market_data_foundation_20261025/market_home`
- Live collection, scheduler, cloud deployment, and general UI cleanup

## Acceptance
- [x] **Case 1 (Failed capture with older price visible):** Retained 19 Nov snapshot (`market_snapshot_20261119T173545Z.json`, COMI EGP 128.82, label 15 Nov, `egx_whole_market` `FAILED` `SNAPSHOT_ABORTED`, series built 19 Nov) surfaces the failure reason and carried-forward price date directly in `QuoteBlock` and `HistoryBlock`, scoped strictly to the supplying feed (`egx_whole_market`); an unrelated source failure (`mubasher` / `yahoo_price_history` / `egx_documents`) leaves an independently current EGX quote accurate — proved by `442f84`, `536f05`, `dafb60`.
- [x] **Case 2 (Quote newer than chart history):** Retained 21 Nov snapshot (`market_snapshot_20261121T173206Z.json`, CFGH quote 17 Nov vs history ending 4 Oct) states the last plotted date (`4 Oct 2026`), explains that the newer quote is outside plotted history (`history_lag_behind_quote_days: 44`), preserves the USD currency warning, presents unverified session labels as source labels (`Price date (source label)`), and keeps build time, collection time, and price date distinct — proved by `442f84`, `536f05`, `dafb60`.
- [x] **Case 3 (Sources report different dates):** Retained 21 Nov snapshot (COMI market-watch 127.50 labeled 18 Nov vs history 128.00 on 18 Nov and 127.50 on 19 Nov) surfaces the date disagreement identifying both sources (`EGX_PUBLIC_BETA market-watch` and `EGX_PUBLIC_BETA price history`), preserves both readings in `price_status.date_conflict`, `states.conflicts`, `QuoteBlock`, and `HistoryBlock`, and never re-dates the quote — proved by `442f84`, `536f05`, `dafb60`.
- [x] **Case 4 (Missing and quarantined histories & restraint):** Preserves explicit missing-history behavior for `EGBKRSK01CV` and quarantined Yahoo history for `SWDY.CA`; never displays "no trades" or "suspended" without affirmative dated exchange evidence; never classifies unverified calendar gaps as missing trading sessions — proved by `442f84`, `536f05`, `dafb60`.
- [x] **Report-backed Stock Detail & backward compatibility:** Report-backed `Stock.tsx` preserves T-105 `#st-earnings`, dates the price and chart end, and keeps stale/missing price reasons unresolved without affirmative dated exchange evidence; older snapshots with incomplete metadata (`20261025`, 226 securities) validate cleanly — proved by `442f84`, `536f05`, `dafb60`.
- [x] **Verification & review:** FAIL-first repro (`f89c2c`), 5 clean-SHA PASS stamps on `de009568` (`442f84`, `227c94`, `536f05`, `6104e4`, `dafb60`), and independent read-only Pro review **APPROVE** (`outputs/tasks/T-106/REVIEW_de00956.md`).

## Bookkeeping-only paths
This file (`docs/tasks/T-106-stock-detail-price-date-chart-end-and-capture-failure.md`) and external evidence/review files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-106\`.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-21T18:20:16Z | PASS (`6 passed`, desktop 1440x900 + iPhone 390x844, light/dark WCAG AA contrast, keyboard, 0 overflow; browser emulation only) | `HEAD de009568` (clean, `0` changed paths) | `npm --prefix web run e2e -- e2e/stock-price-provenance.e2e.ts e2e/stock-earnings-evidence.e2e.ts e2e/light-theme.e2e.ts` | `outputs/tasks/T-106/runs/20261121T182016916Z_dafb60_de009568/stamp.json` |
| 2026-11-21T18:19:43Z | PASS (`vite build` 632ms) | `HEAD de009568` (clean, `0` changed paths) | `npm --prefix web run build` | `outputs/tasks/T-106/runs/20261121T181943893Z_6104e4_de009568/stamp.json` |
| 2026-11-21T18:18:48Z | PASS (`47 files / 714 passed`) | `HEAD de009568` (clean, `0` changed paths) | `npm --prefix web run test` | `outputs/tasks/T-106/runs/20261121T181848648Z_536f05_de009568/stamp.json` |
| 2026-11-21T18:18:13Z | PASS (`tsc --noEmit`) | `HEAD de009568` (clean, `0` changed paths) | `npm --prefix web run typecheck` | `outputs/tasks/T-106/runs/20261121T181813962Z_227c94_de009568/stamp.json` |
| 2026-11-21T18:17:37Z | PASS (`150 passed, 15 deselected`) | `HEAD de009568` (clean, `0` changed paths) | `python -m pytest tests/unit/test_stock_detail_price_provenance.py tests/unit/test_market_api.py tests/unit/test_market_data_status.py tests/unit/test_market_build.py tests/unit/test_market_outcome.py tests/unit/test_market_publication.py tests/unit/test_api_app.py tests/unit/test_default_suite_isolation.py --tb=short` | `outputs/tasks/T-106/runs/20261121T181737322Z_442f84_de009568/stamp.json` |
| 2026-11-21T18:03:49Z | FAIL (`6 failed` — FAIL-first TDD baseline before fix) | `HEAD 7fcbd521` + dirty | `python -m pytest tests/unit/test_stock_detail_price_provenance.py -v` | `outputs/tasks/T-106/runs/20261121T180349279Z_f89c2c_7fcbd521/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `de0095687e560f55019821b61f3783fe23cdb888` | Antigravity `research` subagent (`Model: pro`, conv `8a6b87d4-6803-4a76-8360-c6783fcb11df`, read-only) | 0 blocking findings; 5 non-blocking notes (`outputs/tasks/T-106/REVIEW_de00956.md`) | **APPROVE** |

## Log (newest first)
- 2026-11-21 20:29 Cairo Antigravity / Gemini 4 Neon (Medium): Independent read-only Pro review of `de009568` returned **APPROVE** (`REVIEW_de00956.md`, 0 blocking findings). Recorded all 5 clean-SHA PASS stamps (`442f84`, `227c94`, `536f05`, `6104e4`, `dafb60`) and marked `T-106` `DONE (review-ready, not integrated, not pushed)`.
- 2026-11-21 20:17 Cairo Antigravity / Gemini 4 Neon (Medium): Committed clean candidate `de009568` and ran all 5 clean-SHA `verify.ps1` checks (backend pytest, typecheck, full vitest, build, and Playwright e2e across desktop + 390x844 iPhone + light/dark contrast + keyboard).
- 2026-11-21 20:03 Cairo Antigravity / Gemini 4 Neon (Medium): Captured FAIL-first baseline (`f89c2c`, 6 failed), implemented scoped `MarketPriceStatus` enrichment in `contracts.py` / `market_view.py`, updated `schemas.ts`, `MarketData.tsx`, and `Stock.tsx`, and added backend, Vitest, and Playwright regressions.
- 2026-11-21 20:02 Cairo Antigravity / Gemini 4 Neon (Medium): Claimed `T-106` in worktree `C:\Users\mofah\Desktop\AQR-EGX-wt\T-106` (`task/T-106`) based on `7fcbd52` (integrated `T-105`), inspected retained snapshots (`20261119`, `20261121`, `20261025`), and installed frontend dependencies (`npm ci`).

## Next action
Ready for local integration approval onto `claude/egx-quant-lab-build-xrej1s` (from reviewed code commit `de0095687e560f55019821b61f3783fe23cdb888` + bookkeeping commit). Do not push or mutate `C:\Users\mofah\Desktop\AQR-EGX` without owner authorization.
