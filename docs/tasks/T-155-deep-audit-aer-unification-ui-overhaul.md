# T-155: Deep Multi-Domain Audit Remediation, True AER Unification & UI Overhaul

- **Status:** IN_PROGRESS
- **Branch:** `task/T-155`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-155`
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

## Verification Plan
- Python invariants & targeted unit suites via `scripts\verify.ps1`
- Standalone `aer/tests` on single app Python interpreter
- Live read-only sanity check against `lakehouse_v2` (`alpha_scanner`, `generate_daily_brief`, `alpha_backtest`)
- Frontend `typecheck`, Vitest, Vite production build
- Independent Pro `research` audit -> `APPROVED`
- Local `--no-ff` merge, detached verification, live browser desktop/mobile (Light + Dark) verification, and Obsidian sync
