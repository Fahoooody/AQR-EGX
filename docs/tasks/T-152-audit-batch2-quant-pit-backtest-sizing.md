# T-152: Audit Batch 2 — Quantitative Integrity & Competition Readiness (A01, A02, A07)

- **Status:** DONE
- **Branch:** `task/T-152`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-152`
- **Parent:** `191d680` (locally integrated T-151)
- **Commits:** `07a4676`, `7d8f99f`, `f945779`
- **Audit Findings Addressed:** `A01`, `A02`, `A07`

## Scope
- **A01 (Point-in-Time Leakage Elimination):** Eliminate future leakage in `alpha_scanner` and `alpha_backtest` (`available_at <= knowledge_ts` on securities, macro_series, fundamentals, insider_trades, text_sentiment, aer.duckdb; dynamic per-month `top75` regime benchmark; PIT Shariah screening in historical backtests; future-data mutation proof in `tests/invariants/test_pit_future_mutation.py`).
- **A02 (Execution-Replay Backtester & Honest Missing-Data Semantics):** Implement `src/egxlab/research/alpha_replay.py` with next-session `t+1` execution, T+2 settlement, ADV participation caps, suspension handling, configurable fee profiles + slippage, zero silent CPI/FX/bar substitution, accurate peak-to-trough MDD/geometric CAGR/excess Sharpe, and AI strategy discovery immutability verification (`tests/invariants/test_alpha_backtest_invariants.py`).
- **A07 (Scanner Trade Sizing & Fee Profiles):** Enforce Decimal fee-inclusive cash feasibility, stale-price gating (`STALE_PRICE`), ADV liquidity caps (`LIQUIDITY_CAPPED`), post-rounding sector cap trimming, and configurable broker/statutory fee profiles (`tests/invariants/test_scanner_sizing_invariants.py`).

## Verification Plan
- `scripts\verify.ps1 -Task T-152` across new Batch 2 invariant suites + existing PIT, execution, quant, competition, and lakehouse tests + frontend `typecheck`/`test`.
- Independent `research` (`Model: "pro"`) review + detached `T-152-check` before local integration.

## Verification & Review Evidence
- **Verify Stamp (`task/T-152` @ `f945779`):** `20261205T162843540Z_d88dee_f945779a` (`verdict: PASS`, 214 passed across all 11 suites: `test_pit_future_mutation.py`, `test_alpha_backtest_invariants.py`, `test_scanner_sizing_invariants.py`, `test_api_lakehouse.py`, `test_factor_rd.py`, `test_pit_replay.py`, `test_shariah.py`, `test_execution_replay.py`, `test_fee_profiles.py`, `test_discovery_invariants.py`, `test_bars_asof_instants.py`).
- **Frontend (`7d8f99f`, unchanged in `f945779`):** `npm run typecheck` (`tsc --noEmit`, exit 0) & `npx vitest run` (53 files / 749 tests passed).
- **Independent Pro Auditor (`aba5b231-04b6-4c2e-af32-72ee2306e1ad`):** Round 3 verdict **APPROVED** (0 Blocker/High/Medium findings; 223 passed across 13 suites in auditor re-check).
