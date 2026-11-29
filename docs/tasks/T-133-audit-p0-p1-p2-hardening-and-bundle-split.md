# T-133 — Backend P0/P1 Hardening & Frontend Bundle Split / Resilience

Status: DONE
Branch: task/T-133
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-133
Writer: Antigravity / Gemini
Verified Code SHA: 10dd8e7877d927abefbf4b77db3124bf2ad5ce98
Independent Pro Review: APPROVE_WITH_MINOR (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-133\REVIEW_10dd8e78.md`)

## Goal
Implement all code-level P0 + P1 + P2 audit improvements on `task/T-133`:
1. **Backend P0/P1 Hardening:**
   - `research_admission_check.py`: exclude non-equity instruments (`FUND`/`BOND`) into `EXCLUDED_NON_EQUITY` instead of marking them `ELIGIBLE_RESEARCH_ONLY`.
   - `market_view.py`: guard `MarketService._load()` / `_require()` / `status()` with `threading.Lock()` and pass per-load `problems` locally instead of mutating `self._problems`.
   - `store.py`, `enrichment_view.py`, `disclosure_tagger.py`: encode read-only SQLite URIs via `as_uri()`, set `PRAGMA busy_timeout=5000`, create `ix_docs_kind_origin ON docs(kind, origin)`, and cache `tag_recovery_ledger()` in `enrichment_view.py` keyed by `(resolved_path, mtime_ns, size)`.
   - `pit_replay.py`: validate `math.isfinite` on `close_price`, `volume`, and `metric_value`, and report honest `engine_mode="native_monotonic_pit_engine"`.
   - `app.py` & `quant_view.py`: map `Conflict` -> HTTP 409 and `ValueError` -> HTTP 400 in `write()`, and resolve `code_revision` from `BUILD_COMMIT` instead of hardcoding `"unknown"`.
   - `staging_view.py` & `collector_bridge.py`: replace hardcoded personal user paths with `EGXLAB_CANDIDATE_PACKAGE` / `EGXLAB_EXPANSION_ROOT` env vars defaulting to repo-relative `ROOT / "data" / ...`.
2. **Frontend P0/P1/P2 Hardening:**
   - Fix code-splitting: add lightweight `terminal/meta.ts`, split shared sections into `pages/system/sections.tsx`, lazy-load `Terminal`, `PortfolioPage`, `StockPage`, `ResearchPage`, `SystemPage`, `MarketDataPage`, `MlPanel`, and `QuantPanel` (while keeping `OverviewPage` static since `Home.tsx` shares `floorPct`).
   - Add React `ErrorBoundary` in `ui.tsx` wrapping `<Suspense>` in `App.tsx`, skip React Query retries on 4xx `ApiError`s in `main.tsx`, add `<ArabicName>`, `onRetry`, and safer `rowKey` in `EnrichmentOverview.tsx`, and add compact top-bar `"Jump to view"` navigation in `App.tsx`.

## Verification (`10dd8e78`)
- `typecheck`: PASS (`20261129T122325069Z_3c838a_10dd8e78`)
- `vitest`: PASS, `49 files / 730 passed` (`20261129T122348945Z_0496c0_10dd8e78`)
- `vite build`: PASS, `index-D1SofQd7.js` = `294.99 kB` (`88.77 kB` gzip), 0 chunk/import warnings (`20261129T122442225Z_24446d_10dd8e78`)
- `pytest` (13 unit suites): PASS, `1132 passed, 14 deselected` (`20261129T122507235Z_6b7471_10dd8e78`)

## Follow-Up Minor Notes (non-blocking)
- Harden `_cached_disclosure_tags` in `enrichment_view.py` with re-stat validation / shallow copies.
- Forward `code_revision` in `QuantService.save_preset()` and `run_study()`.
- Add `resetKey={url.view}` to `ErrorBoundary` and match `.aq-crumb` select styling to `.aq-report select`.
