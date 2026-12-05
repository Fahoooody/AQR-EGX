# T-152: Audit Batch 2 — Quantitative Integrity & Competition Readiness (A01, A02, A07)

- **Status:** IN_PROGRESS
- **Branch:** `task/T-152`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-152`
- **Parent:** `191d680` (locally integrated T-151)
- **Audit Findings Addressed:** `A01`, `A02`, `A07`

## Scope
- **A01 (Point-in-Time Leakage Elimination):** Eliminate future leakage in `alpha_scanner` and `alpha_backtest` (`available_at <= knowledge_ts` on securities, macro_series, fundamentals, insider_trades, text_sentiment, aer.duckdb; dynamic per-month `top75` regime benchmark; PIT Shariah screening in historical backtests; future-data mutation proof in `tests/invariants/test_pit_future_mutation.py`).
- **A02 (Execution-Replay Backtester & Honest Missing-Data Semantics):** Implement `src/egxlab/research/alpha_replay.py` with next-session `t+1` execution, T+2 settlement, ADV participation caps, suspension handling, configurable fee profiles + slippage, zero silent CPI/FX/bar substitution, accurate peak-to-trough MDD/geometric CAGR/excess Sharpe, and AI strategy discovery immutability verification (`tests/invariants/test_alpha_backtest_invariants.py`).
- **A07 (Scanner Trade Sizing & Fee Profiles):** Enforce Decimal fee-inclusive cash feasibility, stale-price gating (`STALE_PRICE`), ADV liquidity caps (`LIQUIDITY_CAPPED`), post-rounding sector cap trimming, and configurable broker/statutory fee profiles (`tests/invariants/test_scanner_sizing_invariants.py`).

## Verification Plan
- `scripts\verify.ps1 -Task T-152` across new Batch 2 invariant suites + existing PIT, execution, quant, competition, and lakehouse tests + frontend `typecheck`/`test`.
- Independent `research` (`Model: "pro"`) review + detached `T-152-check` before local integration.
