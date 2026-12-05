# T-154: Audit Batch 4 — Full Integrated Release Verification & Reconciliation (A11)

- **Status:** DONE
- **Branch:** `task/T-154`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-154`
- **Parent:** `561a015` (locally integrated T-153)
- **Commits:** `282d980`, `5e0e4c4`
- **Audit Findings Addressed:** `A11` (Integrated verification across `A01`–`A12`)

## Scope
- Expand `.github/workflows/ci.yml` to cover `tests/invariants`, **32** unit suites (including scanner, lakehouse, portfolio tracker/performance, Real/Demo isolation, `test_hydrogen_privacy.py`, Batch 1–3 suites, and `test_lakehouse_core.py`), and full `aer/tests`.
- Promote `polars==2.2.0` and `skfolio==1.15.9` to `[project].dependencies` in `pyproject.toml`, regenerate `uv.lock` (`uv lock --check` clean), update `docs/REUSE_AND_LICENCES.md`, and guard unbundled `research2`/MCP tests cleanly with `pytest.importorskip`.
- Execute backend invariant + CI unit suites, standalone AER tests, clean `uv sync --frozen --extra ml --extra quant` closure check, frontend `typecheck` / Vitest / Vite build, Windows AST & isolated migration/isolation/rollback drill, and isolated port `8801` live browser acceptance (desktop `1280x800` + mobile `390x844`).
- Independent `research` (`Model: "pro"`) release audit, local `--no-ff` integration, detached `T-154-check`, and full Git/task/Obsidian reconciliation.

## A01–A12 Audit Resolution Matrix
| Finding | Batch / Task | Local Merge SHA | Summary of Resolution |
| --- | --- | --- | --- |
| `A01` PIT Leakage Elimination | Batch 2 (`T-152`) | `eeaae62` | Strict `available_at <= knowledge_ts` across DuckDB tables + `aer.duckdb`, dynamic per-month `top75` regime benchmark, TV `fetched_at_utc` & PIT Shariah precedence, future-data mutation proof. |
| `A02` Execution-Replay Backtester | Batch 2 (`T-152`) | `eeaae62` | Causal `egxlab.research.alpha_replay` (`t+1` fills, T+2 settlement, ADV caps, Day-1 carry recovery, configurable fee profiles + slippage, peak-to-trough MDD/geometric CAGR/excess Sharpe, non-silent missing CPI/FX/Gold/T-Bill flags). |
| `A03` Portfolio Ledger Arithmetic & Validation | Batch 1 (`T-151`) | `191d680` | Canonical `Decimal` `egxlab.ledger.tracker` rejecting oversells, insufficient settled cash, invalid/bool quantities, and duplicate transactions; un-truncated journal. |
| `A04` Strict Real/Demo Mode Isolation | Batch 1 (`T-151`) | `191d680` | Enforced strict isolation between Real and Demo homes across `app.py`, `aer_view.py`, `lakehouse_view.py`, and `cli.py` (separating portfolios, snapshots, research DBs, and refresh actions). |
| `A05` Privacy & Outside-Git Storage | Batch 1 (`T-151`) | `191d680` | Non-destructive migration of `aer/config/holdings.json` to `<home>/portfolio_tracker.json`, forced `local_only=True` in `get_daily_brief`, redaction/scrubbing of private holdings/paths/`ui_context` before external LLM calls. |
| `A06` TradingView Session & Confidence | Batch 3 (`T-153`) | `561a015` | Calendar-hours `last_egx_session` & `classify_tv_observation` (`LOW_INTRADAY` refusal vs `STALE_SUSPENDED` vs `MEDIUM_VENDOR_EOD`) across `bars_tv.py`, `aer/pipeline/refinery.py` (with standalone calendar fallback), and `sync.py`. |
| `A07` Scanner Trade Sizing & Fee Profiles | Batch 2 (`T-152`) | `eeaae62` | Decimal fee-inclusive target & rebalance sizing, `STALE_PRICE` gate, `LIQUIDITY_CAPPED` on BUY/SELL/EXIT, sector-cap trimming, settled cash feasibility, and configurable broker profiles. |
| `A08` Chronological Performance Reconstruction | Batch 1 (`T-151`) | `191d680` | Dated transaction/dividend/split/cash-flow `egxlab.ledger.performance` with TWRR and explicit `ACTUAL_TRACKED` vs `HYPOTHETICAL_STATIC_HOLDINGS` labeling. |
| `A09` Unified Refresh Orchestration & LKG | Batch 3 (`T-153`) | `561a015` | `egxlab.staging.unified_refresh` (lockfile duplicate guard, atomic checkpoint JSON, missed-day catch-up, prioritized backfill, source quotas, domain isolation, `derived/` LKG recovery) wired into `run_eod_refresh` & `daily_eod_refresh.ps1`. |
| `A10` Bilingual Extraction & Official Shariah/Quality | Batch 3 (`T-153`) | `561a015` | English/Arabic `_UNIT_B`, 3-way unit clash detection, `verify_reporting_period`, comparative-header-safe page span extraction, and official-filing-first `assess_fundamental_quality_and_shariah`. |
| `A11` Integrated Release Verification | Batch 4 (`T-154`) | Pending local merge | Expanded `.github/workflows/ci.yml`, `uv.lock` CI closure proof, full frontend/AER/PowerShell/migration/rollback checks, isolated live browser acceptance, Pro release audit & Obsidian reconciliation. |
| `A12` Calendar Hours & Competition Shorting | Batch 3 (`T-153`) | `561a015` | `config/egx_session_hours.csv` (Ramadan 13:30 / regular 14:30) wired into all calendar close consumers, rolling horizon/exceptional closure checks, and `assess_short_eligibility` / `reconcile_shorting_profile` keeping Real market fail-closed. |

## Checks
- **Clean CI Dependency Closure:** `uv lock --check` (exit 0) + `uv sync --frozen --extra ml --extra quant` into isolated temp venv (`100 packages` incl. `polars==2.2.0` & `skfolio==1.15.9`): `CLEAN_CI_IMPORTS_OK` + `tests/invariants`, `test_hydrogen_privacy.py`, `test_api_lakehouse.py`, `test_real_demo_isolation.py`, `test_mcp_server.py`, `test_asset_pricing.py`, `test_paper_build.py` exited `0`.
- **Standalone AER:** `aer/.venv` `pytest -q tests` -> `10 passed`.
- **Frontend (`after mobile terminal.css fix`):** `npm --prefix web run typecheck` (exit `0`), `npm --prefix web test` (`53 files / 749 passed`), `npm --prefix web run build` (`540ms`, 0 errors).
- **Windows & Isolation Drills:** 16/16 `scripts/*.ps1` AST OK; `scripts/egx_app.ps1 -Mode demo -CheckOnly` exit `0`; isolated migration/Real-Demo isolation/rollback drill `DRILL_PASS`.
- **Live Browser Acceptance (`http://127.0.0.1:8801`, isolated temp DEMO home, host-verified):** Desktop `1280x800` & Mobile `390x844` passed with `0` console/page errors and zero mobile tablist overlap (`overlaps: []`, `374.67px <= 390px`).
- **Clean-SHA Verify Stamp (`task/T-154` @ `5e0e4c4`):** `20261205T190843419Z_6d46f8_5e0e4c47` (`verdict: PASS`, `exit_code: 0`, `state_differences: []` across `tests/invariants` + all 32 CI unit suites + `test_release_runbook_and_licence_inventory.py` + optional-guarded suites).

## Review
- **Round 1 (`282d980`, `939a7840`):** `CHANGES REQUESTED` — caught unbundled `polars`/`skfolio` in `uv.lock`, missing `test_hydrogen_privacy.py` in CI, and optional-extra guards / doc reconciliation. All resolved in `5e0e4c4`.
- **Round 2 (`5e0e4c4`, `268fb171` — Independent Pro Release Auditor):** **`APPROVED`** (0 Blocker/High/Medium findings; `uv lock --check` exit 0; clean-CI simulation `119 passed, 28 skipped, 1 deselected`, 0 failed; desktop + mobile verified; Batch 1–3 code untouched in `T-154`).
