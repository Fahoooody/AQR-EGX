# T-155: Deep Multi-Domain Audit Remediation, True AER Unification & UI Overhaul

- **Status:** COMPLETED
- **Branch:** `task/T-155` (integrated via local `--no-ff` merge onto `claude/egx-quant-lab-build-xrej1s` at `b3814f8`)
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-155` (cleaned up after merge and detached `T-155-check`)
- **Parent:** `1c81881` (locally integrated `T-154`)
- **Owner:** Antigravity (`gemini-3.1-pro`)

## Scope
1. **Research, Lakehouse, Quant & Portfolio Backend Fixes:**
   - Fix live `alpha_scanner` 0-row collapse caused by `securities.last_trade_date` PIT pruning (`lakehouse_view.py`, `alpha_replay.py`, `bars_tv.py`).
   - Compute `high_52w`, `sma_126`, and 52W drawdown alerts causally on split-adjusted closes rather than raw unadjusted closes.
   - Fail closed on explicit PIT DuckDB filter exceptions; normalize `Bearish`/`Bullish` sentiment matching; exclude `PERIOD_IDENTITY_FAILED` in `pit.py`; window `insider_trades`/`text_sentiment`.
   - Enforce `math.isfinite()` on float query params, replace unbounded caches with locked LRU caches, fix scanner `rebalance`/`target` sizing, speed up `shariah.py` (`screen_lake`) & `valuation.py` (`sector_scatter`) + close DuckDB handles cleanly.
   - Unify `Store` audited ledger reducer (`book.rebuild()`), replace hand-rolled reducers in `lakehouse_view.py` & `aer_view.py`, fix `tracker.py` locking & fee dates, fix `performance.py` dividend/split edge cases, and wire `ExecutionProfile` scenario terms cleanly in `scenarios.py` & `workbench.py`.
2. **Market Data, Collection, API, Systems, Hydrogen & True AER Unification:**
   - Move AER live-feed ingestion into first-class `src/egxlab/market/live_feed/` (`tv_scanner.py`, `radar.py`, `refinery.py`, `llm.py`, `sync.py`) with zero external dependencies beyond `pyproject.toml`, keeping backward-compatible shims in `aer/pipeline/`.
   - Eliminate TradingView JSON schema clobbering between `bars_tv.py` and `corporate_actions.py`, run 2-phase lock-free DuckDB upserts, remove `aer/.venv` subprocess seam, preserve existing `aer.duckdb` via non-destructive startup/sync migration into `home_dir`, and expose `/api/v1/aer/*` alongside `/api/v1/research/aer`.
   - Fix `UnifiedRefreshCoordinator` `last_ok_date` stall + PID lock + Cairo quota day; enforce strict Demo mode isolation across `cli.py`, `app.py`, `hydrogen.py`, `lakehouse_view.py`, `desktop/AqrLab.cs`; register `/api/v1/health`; fix DuckDB lock handling, read-only `daily-brief` GET, `catch_up.py`, `market_view.py`, `enrichment_view.py`, `eodhd_capture.py`, and Hydrogen AI tools/fallback/privacy.
3. **Frontend CSS/Liquid Glass, Terminal Layouts, Portfolio UX & Seamless AER Absorption:**
   - Fix CSS cascade leaks (wrap unlayered `@media` rules inside `@layer`), segmented button pill overflow, `<select>` vertical centering, Light Theme contrast & `.ob-glass` inner card bug, inline terminal workbench styling, and RTL double-flip.
   - Balance Home grid, fix Overview/Research/System visual & copy contradictions, redesign Terminal Research/Market layouts so multi-panel panes aren't crushed, convert Alpha Scanner sub-views to single active sub-tab switching.
   - Delete `aer.css`, absorb live quotes/dividends/news natively into Market Data & Stock Detail with zero "AER" seam, promote Tracked Book & Journal as a first-class tab in Portfolio, unify cache invalidation, and clean up URL navigation & dead code.

## Verification Plan & Results
- **Python invariants & targeted unit suites (`scripts\verify.ps1`):** `PASS` on `task/T-155` (`e35e3e8`, stamp `outputs/tasks/T-155/runs/20261208T052956306Z_7bb8dd_8ac3b543/stamp.json`); post-merge detached `T-155-check` (`b3814f8`) pytest run across `tests/invariants`, `tests/unit/test_t155_deep_audit_fixes.py`, `tests/unit/test_quant_composition_independent.py`, `tests/unit/test_aer_api_integration.py`, `tests/unit/test_api_lakehouse.py`, `test_hydrogen_agent.py`, `test_real_demo_isolation.py`, `test_unified_refresh.py`, `test_tv_session_confidence.py`, and `test_statement_extraction_and_shariah.py` exited `0` (3 expected optional `research2`/MCP `skip`s).
- **Standalone `aer/tests` on single app Python interpreter:** `9/9` passed in `aer/tests/test_aer_invariants.py` (`exit 0`, post-merge `T-155-check`).
- **Frontend `typecheck`, Vitest, Vite production build:** `tsc --noEmit`, `55/55` Vitest files (`767 passed`), and `vite build` (`896ms`) exited `0` in `C:\Users\mofah\Desktop\AQR-EGX\web` after final Light-mode Bento contrast/chart ink polish (`web/src/pages/overview/bento.css`, `web/src/pages/overview/charts.tsx`).
- **Independent Pro `research` audit:** `VERDICT: APPROVED` (`6fc07722`, 0 CRITICAL/HIGH/MEDIUM issues remaining; 2026 EGX calendar verified untouched).
- **Live Browser Acceptance (`http://127.0.0.1:8801`, isolated `--mode demo` server):** Verified via headless Playwright Chromium across Desktop (`1440x900`, `1280x800`) and Mobile (`390x844`) in both Dark and Light themes (`0` unexpected console errors, `0` uncaught page errors, `0` unexpected HTTP 5xx, `0` horizontal overflows, `0` `"AER"`/`"DuckDB"`/`"obsidian://"` UI text leakage across Market Data's 4 tabs and Terminal; visual screenshot inspection confirmed crisp Light-mode stream, sparkline, gauge, and legend contrast). *(Note: built-in Hub webview browser was unavailable in this unattended session because the conversation was not opened in a Hub window, so Playwright Chromium was used.)*
- **Git & Obsidian Status:** Integrated locally on `claude/egx-quant-lab-build-xrej1s` (`NOT pushed` to `origin`); 5 pre-existing dirty files preserved untouched; Obsidian vault notes synced.
