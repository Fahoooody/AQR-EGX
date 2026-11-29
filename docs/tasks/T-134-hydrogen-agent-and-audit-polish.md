# T-134 — T-133 Minor Polish + Embedded Gemini 4 Hydrogen ("Jarvis") Agent

Status: IN_PROGRESS
Branch: task/T-134
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-134
Writer: Antigravity / Gemini

## Scope
1. **T-133 Non-Blocking Minor Polish:**
   - `enrichment_view.py`: harden `_cached_disclosure_tags` with post-read `stat()` validation under `_DISCLOSURE_TAG_LOCK` and return shallow copies of nested summary structures.
   - `quant_view.py`: extract `_code_revision()` and forward `code_revision` in `run()`, `save_preset()`, and `run_study()`.
   - `cli.py`: replace hardcoded personal `--package` default on `staging price-candidate` with `EGXLAB_CANDIDATE_PACKAGE` / repo-relative fallback.
   - `web/src/ui.tsx`, `web/src/App.tsx`, `web/src/shell/aq.css`: add `resetKey` auto-recovery on `ErrorBoundary`, style `.aq-crumb select.aq-view-jump` cleanly, and clear view-specific query params when jumping views.
2. **Gemini 4 Hydrogen ("Jarvis") Embedded Agent:**
   - Backend (`src/egxlab/agents/hydrogen.py`, `src/egxlab/api/contracts.py`, `src/egxlab/api/app.py`): full-app tool registry (UI navigation/theme/refresh, market/security lookup, system status, reports/portfolio/ledger, library, ML, quant workbench runs, question persistence, and bounded data/enrichment/collection orchestration) powered by `gemini-4-hydrogen` via Gemini Interactions API v1 + safe local command fallback when unkeyed.
   - Frontend (`web/src/shell/HydrogenAgent.tsx`, `web/src/shell/hydrogen.css`, `web/src/schemas.ts`, `web/src/api.ts`, `web/src/App.tsx`): lazy-loaded Jarvis drawer toggled from the top bar (`Ctrl+K` / `Alt+H`) executing live UI actions, showing tool traces, and gating live external quota collection via explicit opt-in checkbox.
