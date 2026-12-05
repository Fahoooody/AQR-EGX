# T-153: Audit Batch 3 — Market Data & Operational Reliability (A12, A06, A09, A10)

- **Status:** DONE
- **Branch:** `task/T-153`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-153`
- **Parent:** `eeaae62` (locally integrated T-152)
- **Commits:** `f953751`, `6094288`, `42c2d78`
- **Audit Findings Addressed:** `A12`, `A06`, `A09`, `A10`

## Scope
- **A12 (Rolling Calendar Coverage, Trading-Hour Notices & Competition Shorting Reconciliation):**
  - Preserve existing 2026–2027 coverage/holiday evidence contracts while adding rolling coverage health/horizon checks (`calendar_rollover_health`), exceptional session-hours/closure schedule support (regular `10:00–14:30`, Ramadan `10:00–13:30`, dated notices in `config/egx_calendar.csv` / `EgxCalendar`), and remaining-days warning threshold (`< 60` days).
  - Reconcile short-selling support in `src/egxlab/execution/shorting.py` with documented competition requirements and market-rule evidence (`assess_short_eligibility`, configurable borrowing-cost/margin/locate assumptions, real-market fail-closed preservation).
- **A06 (TradingView Session Identification & Observation Confidence):**
  - Fix `last_egx_session` in `src/egxlab/lakehouse/sources/bars_tv.py` to consult `EgxCalendar` (including Ramadan/exceptional close times & holidays instead of hardcoded `14:30`).
  - Add `classify_tv_observation(...)` so stale (`volume == 0` or unchanged/suspended) or intraday quotes before session close + publish lag are never mislabeled as verified EOD (`MEDIUM_VENDOR_EOD` vs `LOW_INTRADAY` vs `STALE_SUSPENDED`), preserving source identity, observed timestamps, and confidence levels across `bars_tv.py` and `aer/pipeline/sync.py`/`refinery.py`.
- **A09 (Unified Refresh Orchestration, Checkpoints, Backfill, Quotas & LKG Recovery):**
  - Implement `src/egxlab/staging/unified_refresh.py` with persistent run checkpoints, exclusive file lockfile preventing duplicate runs, missed-day recovery, historical backfill queue, source-specific daily quotas, per-domain failure isolation across prices, news, disclosures, official notices, corporate actions, and supported fundamentals, and last-known-good (LKG) snapshot recovery.
  - Wire safely into `lakehouse_view.run_eod_refresh` and expose unified refresh telemetry cleanly.
- **A10 (Bilingual Statement Extraction Precision, Unit/Period Verification & Quality/Shariah Sourcing):**
  - Upgrade `src/egxlab/extract/statements.py` with billion-scale unit recognition (`_UNIT_B`, English + Arabic), mixed-unit clash rejection, and reporting-period duration consistency verification (`verify_reporting_period`).
  - Add official-filing-first Shariah/quality scoring helper distinguishing `OFFICIAL_FILING` facts from `VENDOR_TV_PROXY` estimates and `INCOMPLETE_RESEARCH_PROXY`.

## Verification Plan
- New test suites (`tests/unit/test_egx_calendar_and_shorting.py`, `tests/unit/test_tv_session_confidence.py`, `tests/unit/test_unified_refresh.py`, `tests/unit/test_statement_extraction_and_shariah.py`) + existing Batch 3 & calendar/extraction/shorting/lakehouse suites via `scripts\verify.ps1 -Task T-153` + frontend `typecheck`/`test`.
- Independent `research` (`Model: "pro"`) review + detached `T-153-check` before local integration.

## Verification & Review Evidence
- **Verify Stamp (`task/T-153` @ `42c2d78`):** `20261205T171535036Z_d0c438_42c2d783` (`verdict: PASS`, 253 passed across 17 suites).
- **Standalone AER (`aer/.venv`):** `10 passed`.
- **Frontend (no `web/` edits in `T-153`):** `npm run typecheck` (`tsc --noEmit`, exit 0) & `npx vitest run` (`53 files / 749 tests passed`).
- **Independent Pro Auditor (`85374848-9f3f-4ba7-b8a4-97cfee9d9d37`):** Round 3 verdict **APPROVED** (0 Blocker/High/Medium findings; 253 + 10 AER tests passed).
