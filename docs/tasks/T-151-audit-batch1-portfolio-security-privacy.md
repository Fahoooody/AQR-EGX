# T-151: Audit Batch 1 — Portfolio Accuracy, Security & Privacy (A03, A04, A05, A08)

- **Status:** DONE (Integrated locally at `191d680`; NOT pushed)
- **Branch:** `task/T-151` (`b3d6db0`, pre-fix `169b789`)
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-151` & detached `T-151-check` (`191d680`)
- **Parent:** `7f8cf8b`
- **Audit Findings Addressed:** `A03`, `A04`, `A05`, `A08`

## Verification Evidence
- Branch PASS (`b3d6db0`): `outputs/tasks/T-151/runs/20261205T140215265Z_f02810_169b7895/stamp.json` (60/60 backend pytest + `tsc --noEmit` + 53/53 Vitest / 749/749 tests).
- Independent Pro review (`b635c7c8-df0a-4da9-bf18-654a1549bd35`): **APPROVED** (`b3d6db0`, all 13 Round-1 items resolved).
- Detached check PASS (`191d680`): `outputs/tasks/T-151/runs/20261205T140720580Z_0a7de4_191d6805/stamp.json` (60/60 pytest).

## Scope
- **A03 (Portfolio Tracker Accounting):** Build `src/egxlab/ledger/tracker.py` using `Decimal` arithmetic; reject overselling, insufficient cash, invalid quantities/prices/fees, and duplicate `tx_id` submissions; support weighted-average cost basis, configurable fee profiles (`egxlab.execution.fees` / `egx-statutory`), cash flows (`DEPOSIT`, `WITHDRAWAL`), `DIVIDEND`, and `SPLIT`; remove `[-100:]` journal truncation.
- **A04 (Real/Demo Isolation):** Enforce strict Real vs Demo mode boundaries across `app.py`, `lakehouse_view.py`, `aer_view.py`, `hydrogen.py`, and frontend UI queries/states so Demo mode never reads or mutates the owner's real lakehouse, AER DB, enrichment outputs, or holdings.
- **A05 (AI Privacy & Outside-Git Mutable Records):** Move runtime mutable portfolio tracker records out of Git-tracked `aer/config/holdings.json` to `<home>/portfolio_tracker.json` (and `<home>/demo_portfolio_tracker.json` in demo) with non-destructive migration preserving existing data; move default `daily_action_brief.md` out of repo root; harden `hydrogen.py` (`get_daily_brief` `local_only=True`, cloud tool redaction, expanded private prompt patterns, `ui_context` scrubbing, outbound payload privacy guard).
- **A08 (Historical Performance Reconstruction):** Build `src/egxlab/ledger/performance.py` reconstructing chronological daily positions, cash flows, dividends, corporate actions, and chain-linked TWRR using `Decimal` arithmetic, explicitly separating `ACTUAL_TRACKED` vs `HYPOTHETICAL_STATIC_HOLDINGS`.

## Verification Plan
- `scripts\verify.ps1 -Task T-151` across `tests/invariants/test_portfolio_tracker_invariants.py`, `tests/invariants/test_portfolio_performance_reconstruction.py`, `tests/unit/test_real_demo_isolation.py`, `tests/unit/test_hydrogen_privacy.py`, and existing regression tests (`test_api_lakehouse.py`, `test_hydrogen_agent.py`, `test_aer_api_integration.py`, `test_ledger_*.py`, frontend `typecheck` & `test`).
- Independent `research` (`Model: "pro"`) review + detached `T-151-check` before local integration.
