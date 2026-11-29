# Task T-138 — Split Wiring, Hydrogen Local Privacy, Scheduler Ordering & Acceptance

Status: IN_PROGRESS

## Scope
1. Wire cached EODHD split masking (`eodhd_splits.json`) into normal staged Quant Workbench panels (`build_panel`, `run_experiment`, `run_study`, `QuantService`, `create_app`) and preserve `external_split_evidence` across `replay_panel_spec(record)`.
2. Keep private portfolio, ledger, and book tools (`get_portfolio_and_ledger`, `get_reports_and_overview`) strictly local by default (`local_only=True`) in `HydrogenService`, refusing cloud invocation and routing private queries locally with zero Gemini API requests unless explicitly opted in via `EGXLAB_HYDROGEN_ALLOW_PRIVATE_CLOUD=1`.
3. Reorder `scripts/Run-Disclosures-History-Eodhd-Then-Market.ps1` (and sync the deployed backfill copy) so the market snapshot pipeline runs before supplemental `daily_enrichment` / admission readiness computation; forward optional `-MacroHome`, `-DisclosureHome`, and `-EnrichmentHome` through `scripts/egx_app.ps1` and `desktop/AqrLab.cs`.
4. Verify cleanly in isolated `T-138` worktree and detached `T-138-check` worktree (zero protected-location warnings), watch GitHub Actions CI green on the final `main` commit, publish Release `v0.1.1-t138`, test Windows installer upgrade from `5cef0cb3`, install the verified build cleanly, and record `LOCAL_INTEGRATION.json`, `WINDOWS_ACCEPTANCE.json`, and `HANDOFF.md`.
