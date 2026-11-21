# DR-014 — Disposition of Younit by EFG Hermes ONE

- **Date:** 2026-11-19 (synthesizing the 2026-11-06 AQR investigation packet and 2026-11-19 public verification)
- **Status:** **DEFER** (Keep parked; do not open an account, generate credentials, or build a production/staging adapter)
- **Task:** `T-103`
- **Primary local evidence packet:** `outputs/younit_investigation_20261106_1419/` (`START_HERE.md`, `AQR_FIT_AND_NEXT_STEP.md`, `DATA_AND_TERMS.md`, `QUESTIONS_FOR_EFG.md`, `COMPETITION_RULES.md`, `SDK_REVIEW.md`, `CAPABILITY_MATRIX.csv`)

## 1. Decision

**DEFER Younit by EFG Hermes ONE.**

AQR Lab will **not** open an EFG Hermes ONE brokerage account, submit identity/eKYC credentials, store Younit API tokens, or build a historical/live ingestion adapter at this stage. Younit remains recorded as an **unadmitted external candidate (`UNKNOWN / NOT_ADMITTED`)** under AQR's vendor-neutral data acceptance contract.

This decision leaves AQR's historical market-data purchase requirement completely separate: Younit is a retail brokerage API layer, not a licensed historical market-data vendor.

## 2. Verified Capabilities vs. Blocking Gaps

### What public evidence establishes (2026-11-01 to 2026-11-19)
- Launched 1 November 2026 by EFG Hermes as an algorithmic trading API/SDK/MCP layer integrated through EFG Hermes ONE (`younit.io`, `efg-hermes-younit/younit-python`).
- Public Python SDK (`younit-sdk` / `younit`, Python >= 3.11 per secondary package listings accessed 2026-11-19) and STDIO MCP server (`younit-mcp`) with REST/Lightstreamer endpoints (`tradingapis.efghermesone.com`, `iengine138.hermesonline.com`, documented in `DATA_AND_TERMS.md` §1.1 from 2026-11-06 SDK snapshot).
- MCP defaults to client-side read-only unless `EFG_MCP_READONLY=false` is set explicitly; exposes historical candle querying (`GetChartingHistoricalDataFeed`) and offline example backtesting (`backtest.py`), alongside **unverified secondary press reports** (EgyptInnovate, 2026-11-01) mentioning a 0.1% post-promo trading commission (broker's official fee schedule remains unverified).

### Blocking gaps preventing admission or integration
1. **No server-side read-only entitlement / key tier:** Under documented onboarding (`START_HERE.md`, `DATA_AND_TERMS.md` §1.4), one active EFG Hermes ONE API key grants both market-data reads and legal order placement (`buy`, `sell`, `amend`, `cancel`). `EFG_MCP_READONLY=false` is only a client-side MCP guard, not a broker-enforced server permission scope. AQR Lab (`AGENTS.md`) holds no broker credentials and places no orders.
2. **No data license, local retention, or research reuse terms:** Apache-2.0 covers the SDK code only; no terms of service, market-data license, redistribution clause, or local caching/reproducibility storage permission has been published or verified in writing.
3. **Unverified data semantics & quality:** Missing historical depth/coverage report, no point-in-time delisted universe or identifier history, no split/dividend `price_basis` or adjustment factors, unconfirmed naive timestamp/timezone handling, unparseable OHLCV coercion to `0.0`, no bulk/as-of vintage export, and unresolved SDK quality reports (prior-close `open`, mean-bar weekly/monthly/yearly aggregation).
4. **Sandbox status unverified:** `EFG_SIMULATION` was disabled in SDK `0.1.1` pending verification, with no documented sandbox fill/borrow/corporate-action/reset specification distinct from live funds.
5. **Competition independence:** AQR's target competition rule sheet remains separate and unprovided; Younit's announced challenges do not supply AQR's competition rules.

## 3. Gate Conditions to Reopen

Re-evaluation requires written artefacts (verbal claims stay `UNKNOWN`) satisfying at least these gates:

1. **Server-side read-only credential:** Written scope specification proving a token tier incapable of placing, amending, or canceling orders (or explicit owner governance change).
2. **Written data license & permitted uses:** Dated legal terms permitting local archival storage, reproducibility retention, research backtesting, and derived-figure reporting.
3. **Data dictionary & frozen sample:** Machine-readable schema, adjustment/timestamp/timezone specification, and a frozen sample bundle (including renamed/delisted securities and SHA-256 manifest) passing AQR's existing vendor-neutral acceptance checker.
4. **Published fee & rate-limit schedule:** Official API/data/brokerage fee schedule and HTTP quota/pagination contract.
5. **Documented isolated sandbox (if used for simulation)** with explicit fill, fee, corporate-action, and reset rules.
