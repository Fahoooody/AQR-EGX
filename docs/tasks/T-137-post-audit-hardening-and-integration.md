# T-137 — Post-Audit P0/P1/P2 Hardening, Per-Stock Data Integration, Hydrogen Resilience & Owner-Authorized Git Hygiene

Status: IN_PROGRESS
Branch: task/T-137
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-137
Writer: Antigravity / Gemini

## Goal
1. **Backend P0/P1:** Fix StockAnalysis `NO_DIVIDENDS` starvation (`node[2].type == "error"`), compute & write `ADMISSION_READINESS.json` during nightly `daily_enrichment.py` + serve `/api/v1/research/admission-readiness`, share `collector-lock.sqlite` in `collect_eodhd_targeted_splits`, add `load_eodhd_split_dates` + split-aware masking in `staged_panel`, and add thread-safe `(mtime_ns, size)` caching in `enrichment_view.py`.
2. **Hydrogen Resilience (`hydrogen.py`):** Support `EGXLAB_HYDROGEN_MODEL` / `EGXLAB_HYDROGEN_FALLBACK_MODEL`, bounded retry/backoff on transient `503`/`429`, graceful Local Command fallback on upstream outage, updated system instructions covering all T-136/T-137 tools, plus `get_admission_readiness` and `build_market_snapshot` tools.
3. **Frontend P1/P2:** Add `vendor-*` `manualChunks` in `vite.config.ts`, `250ms` search debounce + `Splits (EODHD)` tab + `MACRO` pill + Research Admission Readiness card in `EnrichmentOverview.tsx`, per-stock T-136 Fundamentals/Dividends/Splits/Corporate Actions blocks in `MarketData.tsx`, and Hydrogen quick chips / `sessionStorage` history / `Retry` / safe inline formatting in `HydrogenAgent.tsx`.
4. **Owner-Authorized Ops:** Prune strictly merged & clean worktrees (leaving all 18 unmerged/dirty worktrees untouched) and fast-forward push `claude/egx-quant-lab-build-xrej1s` to `origin`.
