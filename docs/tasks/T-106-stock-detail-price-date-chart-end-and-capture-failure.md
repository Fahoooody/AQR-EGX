# T-106 — Stock Detail Price Date, Chart End, and Capture Failure Provenance

Status: IN_PROGRESS
Writer: Antigravity / Gemini 4 Neon (Medium), 2026-11-21 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-106   Branch: task/T-106   Base: 7fcbd521a8e9ca3c27f8ac51e195830e3a1ed11d (claude/egx-quant-lab-build-xrej1s incl. T-105)
Resources: test-home (offline isolated fixtures and read-only inspection of retained market snapshots; zero live collection)
Frontend checks: npm ci in this worktree's web\, typecheck, vitest, vite build, and Playwright e2e (desktop + iPhone 390x844 + keyboard + light/dark contrast)

## Goal
Repair Stock Detail (collector-backed `MarketData.tsx` and report-backed `Stock.tsx`, preserving Finance Bento design and T-105 earnings evidence) and `MarketService` / snapshot builder so the founder can immediately tell:
1. What date the displayed price belongs to (keeping source session label, collection time, and chart/snapshot build time distinct),
2. Where the chart ends and whether a newer quote sits outside the plotted history or disagrees with history dates, and
3. Whether the collection feed supplying that view failed (scoped strictly to the affected feed, leaving independently current quotes accurate), while preserving missing/quarantined history behavior and never claiming "no trades" or "suspended" without affirmative dated exchange evidence.

## Scope
Editable:
- `docs/tasks/T-106-stock-detail-price-date-chart-end-and-capture-failure.md` (this file)
- `src/egxlab/api/contracts.py`
- `src/egxlab/api/market_view.py`
- `src/egxlab/market/build.py`
- `web/src/schemas.ts`
- `web/src/pages/MarketData.tsx`
- `web/src/pages/Stock.tsx`
- `web/src/charts.tsx` (only if needed)
- `tests/unit/test_market_api.py`
- `tests/unit/test_market_build.py`
- `tests/unit/test_stock_detail_price_provenance.py` (new focused regression suite)
- `web/src/marketData.test.tsx`
- `web/src/pages/stock.test.tsx`
- `web/e2e/stock-price-provenance.e2e.ts` (new Playwright e2e regression for desktop + 390x844 iPhone + keyboard + light/dark contrast)

Read only / Untouched:
- `C:\Users\mofah\Desktop\AQR-EGX` (main checkout), `data/`, `outputs/egx_collection_v1`, `outputs/aqr_market_data_foundation_20261025/market_home`
- Live collection, scheduler, cloud deployment, and general UI cleanup

## Acceptance
- [ ] **Case 1 (Failed capture with older price visible):** Retained 19 Nov snapshot (`market_snapshot_20261119T173545Z.json`, COMI EGP 128.82, label 15 Nov, `egx_whole_market` `FAILED` `SNAPSHOT_ABORTED`, series built 19 Nov) surfaces the failure reason and carried-forward price date directly on the security card and chart, scoped to the affected feed; an unrelated source failure leaves an independently current quote accurate.
- [ ] **Case 2 (Quote newer than chart history):** Retained 21 Nov snapshot (`market_snapshot_20261121T173206Z.json`, CFGH quote 17 Nov vs history ending 4 Oct) states the last plotted date, explains that the newer quote is outside the plotted history, preserves the USD currency warning, presents unverified session labels as source labels, and keeps build time, collection time, and price date distinct.
- [ ] **Case 3 (Sources report different dates):** Retained 21 Nov snapshot (COMI market-watch 127.50 labeled 18 Nov vs history 128.00 on 18 Nov and 127.50 on 19 Nov) surfaces the date disagreement with each source identified, preserves both readings, and never re-dates the quote.
- [ ] **Case 4 (Missing and quarantined histories & restraint):** Preserves explicit missing-history behavior for `EGBKRSK01CV` and quarantined Yahoo history for `SWDY.CA`; never displays "no trades" or "suspended" without affirmative dated evidence; never labels unverified calendar gaps as missing sessions.
- [ ] **Report-backed Stock Detail & backward compatibility:** Report-backed `Stock.tsx` dates the price and chart end without claiming no-trade/suspension; older snapshots with incomplete metadata (e.g., `20261025`) remain compatible.
- [ ] **Verification & review:** Repro before fix, clean-SHA `verify.ps1` PASS stamps (pytest, typecheck, vitest, build, Playwright e2e across desktop + 390x844 iPhone + keyboard + light/dark contrast), and independent read-only review.

## Bookkeeping-only paths
This file (`docs/tasks/T-106-stock-detail-price-date-chart-end-and-capture-failure.md`) and external evidence/review files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-106\`.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-21 20:02 Cairo Antigravity / Gemini 4 Neon (Medium): Claimed `T-106` in worktree `C:\Users\mofah\Desktop\AQR-EGX-wt\T-106` (`task/T-106`) based on `7fcbd52` (integrated `T-105`), inspected retained snapshots (`20261119`, `20261121`, `20261025`), and installed frontend dependencies (`npm ci`).

## Next action
Reproduce all 4 failure cases against retained evidence / fixtures before implementing the fix.
