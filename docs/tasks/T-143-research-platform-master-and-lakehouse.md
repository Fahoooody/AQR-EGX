# T-143 — Research platform upgrade: master plan and Phase 1 (unified bitemporal lakehouse)

Status: DONE (Phase 1 on task/T-143; not integrated, not pushed). Master plan for T-143..T-150.
Writer: Claude Code / claude-opus-5-5, since 2026-12-02 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-143
Branch: task/T-143
Base: task/T-142 tip
Resources: test-home for checks; read-only inputs listed under Phase 1; new lakehouse home
`C:/Users/mofah/Documents/ChatGPT/AQR/outputs/lakehouse_v1` (created by this task, never an old home).

## Owner request (2026-12-02, chat, summarised; full text kept in the session)

Upgrade AQR-EGX into a private research platform for an academic paper on EGX, in seven phases (T-143..T-149).
Authorised: replace brittle custom code with open-source libraries. Keep: point-in-time causality, no look-ahead or
leakage, SHA-256 provenance, `RESEARCH_ONLY` origin tags, no financial math in LLMs. Replace whole-ticker blocking with
tiered quality flags and 3-source consensus so a 200+ stock cross-section is usable, with every flag disclosed.
Pause for approval only before deleting old worktrees, force-pushing, or paid or quota-limited API calls.

## How the owner request meets the standing rules (lead's reading; owner may overrule)

- **Admission gates and ABSTAIN stay** (CLAUDE.md). The tiered cross-section is a separate research-grade view in the
  new lakehouse, labelled `RESEARCH_ONLY`. It never admits data into the recommendation path, the ledger or approval.
  Research code chooses a minimum quality tier explicitly and every result reports the tiers it used.
- **Protected stores stay read only.** The lakehouse copies from them (collector only through
  `egxlab.staging.collector_bridge.snapshot`); it never writes back.
- **Live requests.** Free, unmetered public APIs the owner named (DBnomics/IMF, World Bank) are authorised by this task
  in small bounded calls with the raw response hashed and stored. Quota-limited sources (EODHD, EGX BFF shared budget)
  need a separate owner OK. TradingView through `tvDatafeed` is an unofficial client of a site whose terms restrict
  automated collection: not run without an explicit owner decision.
- **Packages.** Phase 1 uses only what is installed (duckdb 1.5.6, pyarrow 25, pandas, numpy, statsmodels, arch 8).
  Later phases need new packages; AGENTS.md forbids `pip install` into the shared interpreter, so each such phase first
  proposes where they go (a separate task venv passed to verify.ps1 `-Python`) for owner OK.

## Owner request v2 (2026-12-02, chat; supersedes the 7-phase version)

Rebuild AQR-EGX into a private, local-first EGX research platform and daily terminal whose analytical tools exceed
esthmr.com's, rigorous enough for a publishable paper. Same invariants (PIT causality, no look-ahead, SHA-256
provenance, `RESEARCH_ONLY`, no financial math in LLMs); tiered flags + 3-source consensus for 200–298 tickers with
delisted flags; tasks T-143..T-150, verify.ps1 in clean worktrees; pause only before deleting old worktrees,
force-pushing, or paid/quota-limited API calls. Owner: "Build everything ... complete phase 1 through 8 without me
needing to do anything."

## Phase map (v2)

| Task | Phase | Depends on | Outcome |
| --- | --- | --- | --- |
| T-143 | 1 Lakehouse, multi-source market data, insider/ownership, macro + numéraires | — | Bitemporal DuckDB+Parquet store; bar-level consensus tiers over EGX official / Yahoo / EODHD (+ TradingView); insider bulletins and ownership tables; IMF CPI/T-bill/FX, daily FX, CBE corridor where available, gold local vs spot, CIB GDR implied FX; 4 return views |
| T-144 | 2 Filings, Arabic NLP, Shariah | T-143 | Arabic/English statement extraction to PIT fundamentals (banks included); local Arabic sentiment; AAOIFI/EGX33 screen with purification % |
| T-145 | 3 Factors, econometrics, crash warning | T-143, T-144 | JKP-aligned factor library incl. Dimson/Amihud/ZRD/FX beta; Fama-MacBeth (NW+Shanken), GRS, two-way FE, MCS/SPA; EGX30 crash/regime model with lead-time/recall/false-alarm diagnostics |
| T-146 | 4 Investor tools | T-143, T-144 | Statutory + broker fee simulator (owner-supplied schedules labelled as such); DCF/DDM/residual-income/justified P/B + sector scatter + sensitivity; any-pair cointegration/Kalman lab; company record, nine checks, insider feed, anomaly flags, dividend/cash-flow calculator |
| T-147 | 5 Portfolio + backtest | T-143, T-145 | skfolio/Riskfolio replacing PyPortfolioOpt + approximate HRP; CPCV + PBO; vectorbt stability surfaces; event-driven simulator with EGX limits, T+2, participation |
| T-148 | 6 Model lab, factor R&D, lineage | T-145, T-147 | Sealed walk-forward benchmark (TSFMs, GBMs, baselines) with DSR/PBO/MCS; sandboxed hypothesis loop logging every trial; Hamilton/DVC/MLflow lineage |
| T-149 | 7 UI + local MCP server | T-143..T-148 | Perspective grids, screener, AR/EN toggle, glossary, CSV/Parquet export; `src/egxlab/mcp_server.py` |
| T-150 | 8 Paper compiler | T-145..T-148 | `egxlab paper build`: Quarto manuscript, booktabs tables, vector figures, PDF + HTML bound to snapshot hash and commit |

## Standing-rule reconciliation added in v2

- Fee schedules (statutory and broker) come from the owner's request or a cited source, are labelled
  OWNER_SUPPLIED / SOURCED with date, and never replace the ledger fee model `owner-flat-egp2` (CLAUDE.md).
- Nothing copies esthmr.com code, text or branding; features are built from public definitions and the lab's data.

(The 7-phase map above this line in history is superseded by v2.)

## Phase 1 design (T-143)

1. **Store.** `src/egxlab/lakehouse/`: DuckDB catalogue `lake.duckdb` + append-only Parquet batches under the lakehouse
   home. Every batch has a manifest (source path, source SHA-256, row count, batch SHA-256, ingest time). Nothing is
   updated in place; corrections are new batches.
2. **Bitemporal bars.** `bars_raw(source_id, isin, ticker, trade_date, open, high, low, close, volume, value, currency,
   available_at, recorded_at, batch_id, row_sha256)`. `available_at` = when that source's bar became knowable
   (its fetch/capture time, never earlier than session close + publish lag); `recorded_at` = ingest time.
   `bars_asof(ts)` uses only rows with `available_at <= ts`.
3. **Consensus, per bar not per ticker.** For each (isin, trade_date) as of a knowledge time: tier A = 3 sources agree
   within tolerance, B = 2 agree, C = single source, D = sources disagree (no consensus; value withheld, flag kept),
   X = fails OHLC sanity. Consensus close = median of agreeing sources. Tolerance is a named, versioned parameter.
   Single-bar vendor glitches become D/X bars, not a blocked security.
4. **Causal returns.** Total return computed per period from raw prices plus split factor and cash dividend effective on
   the ex-date: `R_t = (P_t * s_t + D_t) / P_{t-1} - 1`. No back-adjusted price is used for signals.
5. **Universe and survivorship.** Securities table with first/last bar, last known status; delisted names stay in.
6. **Macro and numéraires.** Series with `available_at` (publication lag for CPI; auction date for T-bills).
   Views: nominal EGP, excess over T-bill (`R_t - r_f,t` with `r_f,t` known before t), real (CPI known before t),
   USD (CBE USD/EGP known at t). Missing macro → the view reports NULL with a flag, never 0.
7. **Proof.** Unit tests for each rule (look-ahead refusal, tiering, causal returns, numéraires), a determinism test
   (same inputs → same batch hashes), and a real build over the on-disk stores with counts recorded here.

## Phase 1 as built (2026-12-02)

Workers (Sonnet, egx-implementer): B1 core (9adf3fe), B2 bar sources (b715f4e), B3 macro/actions (task/T-143b,
merged 413b3b8), B4 extras (task/T-143c, merged 023cf9b), B7 snapshot (f04587b). Lead changes: lakehouse/2-3 columns
(price_basis, source_flags, observed_at), close-based consensus (a7c0693), consensus/2 official-wins rule (c076191),
Yahoo per-split drop test (1616bf5), rf staleness (07052e6), GDR post-2022 fallback (732c8d1), actions collector-root
fix. Data home: `outputs/lakehouse_v2` (v1 superseded: stale FX/FOUDALENS batches and the old Yahoo basis).

Sources: EGX official (collector, close+volume, 212 ISINs, 2023-10..2026-11), Yahoo chart (collector, 191 ISINs,
2000..2026, mixed split basis, quarantined by the collector — kept with labels), EODHD (59 tickers, 1 year), IMF SDMX
(CPI to 2026-10, T-bill yield to 2025-08, USD/EGP monthly, discount rate), Yahoo EGP=X daily FX, CBKD.L, GC=F;
StockAnalysis/EODHD/Yahoo corporate actions; T-141 bulletin parser (2 PDFs: 27 insider trades, 116 flow rows);
TradingView fundamentals snapshot (market cap + shares, 207 ISINs).

Findings: EGX official vs EODHD agree on 99% of shared bars within 1%; Yahoo carries stale/wrong instruments (e.g.
ORAS flat at 71.05 vs ~740) and inconsistent split bases — hence consensus/2. Not available: TradingView (tvDatafeed
is GitHub-only and scrapes against TradingView's terms — not installed), EGX30/70/100 history (Yahoo has none), CBE
daily T-bills/corridor (WAF), local gold shop prices, more EODHD history (quota — needs owner OK), DBnomics (timeouts).

Snapshot `derived/research_snapshot_20261202T050904Z` (sha256 dac004b3268dc0a126c9e6c3baa857babffbe4eb609923a5b9702ddba9538045):
consensus/2 tiers A 8,506 / B 94,045 / C 794,659 return bars; 221 ISINs; 210 ISINs with ≥250 A/B/C returns, 157 with
≥250 A/B; non-null shares: excess 95.0%, real 75.6% (CPI from 2010), USD 98.1%. Corporate actions 2,484 (AGREE 91,
CONFLICT 18 flagged not applied). GDR-implied FX ratio 1 (median implied/official 1.035, post-2022 check, labelled).

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-12-02 05:09 | PASS | `6c8a6bbc` + B7 (committed f04587b) | `egxlab lakehouse snapshot --home lakehouse_v2` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-143/runs/20261202T050858974Z_936b58_6c8a6bbc/stamp.json>) |
| 2026-12-02 05:08 | PASS | `6c8a6bbc` + B7 | lakehouse snapshot/core/bars/macro/extras tests (46) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-143/runs/20261202T050828934Z_352343_6c8a6bbc/stamp.json>) |
| 2026-12-02 04:29 | PASS | `6c8a6bbc` | extras_build into lakehouse_v2 (GDR 74 rows) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-143/runs/20261202T042904593Z_a25236_6c8a6bbc/stamp.json>) |
| 2026-12-02 01:28 | PASS | `023cf9b5` | macro_build into lakehouse_v2 (actions 2,484) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-143/runs/20261202T012809237Z_e5143d_023cf9b5/stamp.json>) |
| 2026-12-02 01:13 | PASS | `023cf9b5` | build-bars into lakehouse_v2 (consensus/2) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-143/runs/20261202T011341969Z_e31991_023cf9b5/stamp.json>) |

## Next action

Independent egx-reviewer review of T-143 + T-144 (financial/PIT boundaries), then phases T-145..T-150; owner
integration of the stack at the end.
