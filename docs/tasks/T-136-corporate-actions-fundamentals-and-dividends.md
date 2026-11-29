# T-136 — Multi-Source EGX Corporate Actions, Fundamentals & Multi-Year Dividend Enrichment

Status: DONE
Branch: task/T-136
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-136
Writer: Antigravity / Gemini
Verified Code SHA: 7962354da568c8ecc2cc2b711cd21d58a2218374
Python Stamp: 20261129T172126510Z_026084_7962354d (65 passed, 1 warning)
Frontend Stamp: 20261129T172205800Z_0bbd4f_7962354d (tsc + 50 files / 732 Vitest + vite build 517ms, 0 warnings)
Independent Review: APPROVE_WITH_MINOR (C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-136/REVIEW_7962354d.md)

## Goal
1. **Official EGX Corporate Actions (`RESEARCH_ONLY`, `0` extra quota):** Extract structured corporate-action records (cash dividends, coupon numbers, stock dividends/bonus shares, splits, rights/capital increases, AGMs/EGMs, halts/listings) directly from the bilingual disclosures already stored in `disclosure_recovery.sqlite`.
2. **FoudaLens Corporate Actions SSR Calendar (`RESEARCH_ONLY`, `1` GET/day):** Scrape `https://foudalens.com/en/corporate-actions` SSR HTML cleanly (respecting `robots.txt` `Disallow: /api/`), extracting upcoming and past dated EGX dividends, subscription rights, bonus issues, splits, and meetings.
3. **TradingView Egypt Fundamentals Scanner (`RESEARCH_ONLY`, `1` POST/day):** Capture cross-sectional fundamentals, share counts, annual DPS, next earnings dates, sector/industry across ~298 EGX symbols in a single JSON call from `https://scanner.tradingview.com/egypt/scan`.
4. **StockAnalysis Multi-Year Dividend Backfill (`RESEARCH_ONLY`, polite batch):** Fetch SvelteKit `__data.json` (`/quote/egx/{TICKER}/dividend/__data.json`) incrementally across liquid EGX equities to retain multi-year cash dividend ex-date/record-date/pay-date tables.
5. **EODHD Targeted Splits (`RESEARCH_ONLY`, quota-gated):** Query `/api/splits/{TICKER}.EGX` strictly for securities flagged with `SPLIT_OR_BASIS_DIFF` in EGX-vs-EODHD reconciliation, only when explicitly requested via `--fetch-eodhd-splits` or quota-approved Hydrogen action.
6. Wire into `daily_enrichment.py`, `/api/v1/research/{corporate-actions,fundamentals}`, Hydrogen agent tools (`get_corporate_actions_and_fundamentals`, `run_data_collection`), and Research UI (`#rs-enrichment`).
