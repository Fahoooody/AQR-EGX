# T-154: Audit Batch 4 — Full Integrated Release Verification & Reconciliation (A11)

- **Status:** IN_PROGRESS
- **Branch:** `task/T-154`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-154`
- **Parent:** `561a015` (locally integrated T-153)
- **Audit Findings Addressed:** `A11` (Integrated verification across `A01`–`A12`)

## Scope
- Expand `.github/workflows/ci.yml` to cover scanner, lakehouse, portfolio tracker/performance, Real/Demo isolation, Batch 1–3 unit & invariant suites, and full `aer/tests`.
- Execute full backend test suite, financial invariants, standalone AER tests, frontend typecheck, Vitest suite, and Vite production build (`web/dist`).
- Run isolated Windows launcher (`scripts/egx_app.ps1`) AST check, Real/Demo switching check, legacy `holdings.json` -> `<home>/portfolio_tracker.json` migration, and backup/rollback preservation drill (without touching live production files or running daemon `task-5383` on port `8770`).
- Execute isolated live browser acceptance check on temporary port `8801` (desktop & `390x844` mobile layouts, Liquid Glass UI, DEMO isolation indicator, Alpha Scanner, Backtest, Portfolio Tracker/Performance, 0 console/page errors).
- Independent `research` (`Model: "pro"`) release audit, local `--no-ff` integration, detached `T-154-check`, and full Git/task/Obsidian reconciliation.
