# T-143 — Research platform upgrade: master plan and Phase 1 (unified bitemporal lakehouse)

Status: IN PROGRESS (Phase 1)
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

## Phase map

| Task | Phase | Depends on | Outcome (acceptance in each task file) |
| --- | --- | --- | --- |
| T-143 | 1 Lakehouse + multi-source data + macro/numéraires | — | One DuckDB+Parquet bitemporal store; bar-level consensus with quality tiers; causal total returns; 4 return views |
| T-144 | 2 Factors + econometrics | T-143 | Dimson beta, Amihud, ZRD, FX beta, size/value/profit/invest/mom/STR/low-vol; Fama-MacBeth (NW + Shanken), GRS, FE regressions, MCS/SPA |
| T-145 | 3 Portfolio + backtest engines | T-143, T-144 | skfolio/Riskfolio replacing PyPortfolioOpt+approx HRP; CPCV + PBO; parameter-surface sweeps; EGX execution rules (limits, T+2, tick, participation) |
| T-146 | 4 Filings + Arabic NLP | T-143 | Arabic/English statement parsing into PIT fundamentals (`available_at = filing time`); local Arabic sentiment |
| T-147 | 5 Factor R&D + ML/TSFM benchmark | T-144, T-145 | Sandboxed hypothesis runner logging every trial into DSR/PBO/MCS denominators; classical vs GBM vs TSFM ablation; lineage |
| T-148 | 6 Terminal UI | T-143..T-145 | Perspective grid over lakehouse queries; unified AER + workbench |
| T-149 | 7 Paper compiler | T-144..T-147 | `egxlab paper build`: tables, figures, PDF + HTML bound to lakehouse snapshot hash and git commit |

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

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Next action

Finish the data inventory, then implement Phase 1 step 1–2 (store + bitemporal bars ingest) with tests.
