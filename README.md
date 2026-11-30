# EGX Quant Lab (AQR)

[![CI](https://github.com/Fahoooody/AQR-EGX/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Fahoooody/AQR-EGX/actions/workflows/ci.yml)

**Private quantitative research workspace, multi-source Egyptian Exchange (EGX) data/enrichment pipeline, and local daily decision-support application for Egyptian equities.**

> [!IMPORTANT]
> **Manual Execution & Honesty Boundaries:** EGX Quant Lab never executes trades, places broker orders, or stores trading credentials. All research enrichment pipelines, factor replays, ML workbenches, and AI outputs remain strictly **`RESEARCH_ONLY`**, with **`calendar_verified=False`** and **`canonical_admitted=False`** unless backed by separately verified primary-source evidence.

---

## Core Invariants

| Invariant | Enforcement in Code |
|---|---|
| **Two-clock Point-in-Time (PIT)** | Evidence records store both `available_at` and `recorded_at` timestamps; historical replays enforce `as_of` cutoffs without forward leakage or date fabrication. |
| **Non-inference & Quarantine** | Missing, stale, conflicting, or unverified market records stay labelled and quarantined — never interpolated or silently backfilled as verified closes. |
| **External Enrichment Isolation** | Macro/FX ledgers, FoudaLens SSR calendar, TradingView fundamentals, StockAnalysis dividends, EODHD splits/reconciliation, and disclosure tagging stay `RESEARCH_ONLY` (`production_eligible=False`, `canonical_admitted=False`). |
| **Unverified Trading Calendar** | `calendar_verified=False` and `calendar_status="UNVERIFIED"` are surfaced honestly across API envelopes, admission readiness, and React views. |
| **Demo vs. Real Origin Isolation** | Demo stores and real stores cannot mix; live data collection and offline snapshot rebuilds are refused in `demo` mode. |
| **Manual Execution Only** | Portfolio fills, cash movements, and second-check numerical fact approvals require explicit owner action via origin/session CSRF-protected routes (`127.0.0.1` loopback only). See [SECURITY.md](SECURITY.md). |

---

## Architecture

```mermaid
flowchart LR
  subgraph Collectors["Collection & Research Enrichment"]
    EGX["EGX Official Watch / History & Disclosure Recovery SQLite"]
    Macro["Egypt Macro & FX (World Bank + Open ER)"]
    Corp["FoudaLens SSR Calendar + StockAnalysis Dividends + TradingView Scanner"]
    EODHD["EODHD Cross-Source Bars & Targeted /api/splits/ (collector-lock.sqlite)"]
  end

  subgraph Core["Python Core (`src/egxlab`)"]
    Store["SQLite Event Store & Market Snapshots (`RESEARCH_ONLY`)"]
    Gate["Admission Readiness Gate (`ADMISSION_READINESS.json`)"]
    Quant["Quant & ML Workbenches (DR-010 / DR-011 / PIT Replay)"]
    API["Starlette Local API (`127.0.0.1`) + CSRF"]
    Hydrogen["Gemini 4 Hydrogen ('Jarvis', 19 Tools + Local Fallback)"]
  end

  subgraph Web["React 19 + TypeScript + Vite 8 (`web/`)"]
    Overview["Finance Bento Overview & Portfolio"]
    Market["Market Data + Per-Stock Fundamentals, Dividends, Splits & Actions"]
    Research["Research Hub (Macro, Disclosures, Reconciliation, Readiness, Numeric Facts, Scorecards)"]
    Terminal["Dockview Terminal + Hydrogen Drawer (`Alt+H`)"]
  end

  EGX --> Store
  EGX --> Gate
  Macro --> API
  Corp --> API
  EODHD --> Gate
  EODHD --> Quant
  Store --> Quant
  Store --> API
  Gate --> API
  Quant --> API
  Hydrogen <--> API
  API <--> Overview
  API <--> Market
  API <--> Research
  API <--> Terminal
```

---

## Key Capabilities (Integrated through `T-137`)

### 1. EGX Market Data & Multi-Source Research Enrichment
- **Official EGX Snapshots & Disclosure Ledger (`T-135`, `T-137`):** `egxlab.market.build` publishes offline market snapshots (`221` securities) combining official EGX captures with read-only `disclosure_recovery.sqlite` sightings, retiring broken legacy feeds (`yahoo_price_history`, `mubasher`) from false failure verdicts while retaining full diagnostic visibility.
- **Admission Readiness Quality Gate (`T-131`, `T-133`, `T-137`):** `daily_enrichment` evaluates bar counts, quarantine flags, non-equity exclusions, and cross-source conflicts into `ADMISSION_READINESS.json`, served read-only at `GET /api/v1/research/admission-readiness`.
- **Multi-Source Corporate Actions & Fundamentals (`T-136`, `T-137`):**
  - Official EGX structured actions extracted from recovered disclosures (`BOND_COUPON`, `LISTING_DECISION`, `EGM`, `AGM`, `STOCK_DIVIDEND_BONUS`, `TRADING_HALT_OR_RESUME`).
  - FoudaLens SSR upcoming EGX events & macro calendar (respecting `robots.txt`).
  - TradingView Egypt Scanner cross-sectional equity fundamentals (market cap, P/E, P/B, ROE %, dividend yield, annual DPS, next earnings dates, sector/industry).
  - StockAnalysis multi-year cash dividend backfill with persistent `NO_DIVIDENDS` caching on error/skip nodes.
  - Quota-gated EODHD `/api/splits/` resolver sharing a non-blocking `BEGIN IMMEDIATE` `collector-lock.sqlite` lock with the main collector, feeding split-aware masking in `staged_panel(..., extra_split_dates=...)`.
- **Egypt Macro/FX & Bilingual Disclosure Tagging (`T-130`–`T-132`):** World Bank & Open ER macro/FX ledger + deterministic English/Arabic disclosure rule tagger served via `/api/v1/research/{macro,disclosures,reconciliation}` with thread-safe `(mtime_ns, size)` JSON caching and deep-copied responses.

### 2. Embedded Gemini 4 Hydrogen ("Jarvis") Controller (`T-134`, `T-136`, `T-137`)
- **In-App Orchestration (`Alt+H`):** Accessible drawer across the entire web UI backed by `/api/v1/agent/{status,chat,reset}` and **`19` typed tools** covering UI navigation/theme/refresh, system/market/security inspection, macro/disclosure/reconciliation/corporate-actions/fundamentals inspection, admission readiness, document library, ML status, saved questions, quant experiment runs, offline `build_market_snapshot`, and bounded collection triggers.
- **Resilience & Safety Guardrails:** Supports `EGXLAB_HYDROGEN_MODEL` (`gemini-4-hydrogen` default) and `EGXLAB_HYDROGEN_FALLBACK_MODEL`, bounded `429`/`5xx` exponential retry (`0.8s`, `1.6s`), automatic turn-0 model fallback, and transparent **Local Command Mode** degradation on upstream outages or unkeyed runs. Quota-consuming live targets (`disclosures_catchup`, `eodhd_capture`, `eodhd_splits`) refuse execution in `demo` mode, default to `dry_run=true`, and require the UI confirmation checkbox (`confirm_live_quota`).

### 3. Quantitative, ML & Governance Workbenches (`DR-010`, `DR-011`)
- **Quantitative Engines (`src/egxlab/quant/`):** Empirical Portfolio Optimization (`epo`), Cross-Sectional Factors & EWC (`factors`), Kalman filtering (`kalman`), Hawkes intensity (`hawkes`), Frontier/HRP (`frontier`), Monte Carlo (`montecarlo`), Cointegration Pairs (`pairs`), Options (`options`), Fixed Income (`fixed_income`), Regression (`regression`), Orderbook (`orderbook`), Tails (`tails`), Market Making (`marketmaking`), and offline GS Quant timeseries (`gsquant`).
- **Scenario Fee Profiles & Rule-7 Shorting (`T-091`, `T-100`, `T-101`):** Editable `SCENARIO` / `home-*` fee profiles binding result hashes and opt-in competition shorting gated fail-closed behind `UNVERIFIED_EGX_SHORT_RULES`.
- **Verification & Governance:** Source-verified financial figure workflow (`T-092`), forward scorecards (`T-087`), research paper-readiness exporter (`T-104`), and `staged_panel` split/pinning provenance (`T-137`).

### 4. Browser Interface (`web/` — React 19, TypeScript, Vite 8)
- Lazy-loaded chunked bundle (`vendor-react`, `vendor-query`, `vendor-zod` — `0` Vite warnings).
- **Overview (Finance Bento):** Report KPIs, alerts, manual fill & cash journals.
- **Market Data:** Snapshot freshness/components, quarantined/missing diagnostics, and per-security cards enriched with `RESEARCH_ONLY` TradingView fundamentals, StockAnalysis dividend counts, EODHD split events, and EGX/FoudaLens corporate actions.
- **Research Hub:** Egypt Macro/FX, Rule-Tagged Disclosures, EODHD vs. Official Reconciliation, Corporate Actions (`Upcoming`, `Official EGX`, `Multi-year dividends`, `Splits (EODHD)` tabs + `MACRO` pill), TradingView Fundamentals search (`250ms` debounce), **Research Admission Readiness** gate card, Numeric Fact Verification, and Scorecards.
- **Dockview Terminal & Light/Dark Themes:** Workspace views, ML/Quant panels, and persisted Hydrogen drawer (`sessionStorage` history, quick commands, `Retry` on failure, inline markdown).

### 5. AER Local-First Terminal (`aer/`)
- **DuckDB + Telda-Style Streamlit Terminal:** Standalone lightweight terminal under `aer/` powered by `tradingview-screener` bulk EGX quotes & dividend dates, Mubasher EGX + official EGX BFF disclosures (`pipeline/radar.py`), deterministic `Decimal(10,4)` / `Africa/Cairo` parsing with `/ 100` piastres guard (`pipeline/refinery.py`), qualitative-only `gemini-4-hydrogen` classification via `google-genai` Interactions API (`pipeline/hydrogen_brain.py`), SHA-256 single-writer synchronization (`pipeline/sync.py`), and a strict `read_only=True` (`@st.cache_data(ttl=30)`) dashboard with Obsidian/Logseq deep-links (`app/terminal.py`).
- **Strict Boundaries:** Zero financial math or numeric/date parsing inside LLM schemas; only `pipeline/sync.py` opens a read-write connection to `aer/data/aer.duckdb`.

```powershell
Set-Location aer
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt pytest
.venv\Scripts\python.exe -m pipeline.sync
.venv\Scripts\python.exe -m streamlit run app/terminal.py
.venv\Scripts\python.exe -m pytest tests/test_aer_invariants.py -v
```

---

## Quick Start (Windows PowerShell & Local Shell)

### 1. Setup Locked Environment

```powershell
# Recommended (uses exact locked dependencies in uv.lock):
scripts\setup.ps1
# Or manually:
uv sync --frozen --extra research --extra ml --extra quant
Copy-Item config\egxlab.example.toml config\egxlab.toml
```

For frontend development:

```powershell
npm --prefix web ci
npm --prefix web run build
```

### 2. Labelled `DEMO` Mode (Safe Offline Walkthrough)

```powershell
uv run egxlab --mode demo demo --replay 60
scripts\egx_app.cmd -Mode demo          # Serves UI + API at http://127.0.0.1:8765
```

### 3. `REAL` Mode with Live Enrichment & Gemini Hydrogen

```powershell
# Optional: enable live Gemini multi-step reasoning for Hydrogen
$env:GEMINI_API_KEY = "<your-gemini-api-key>"
# Optional overrides: EGXLAB_HYDROGEN_MODEL, EGXLAB_HYDROGEN_FALLBACK_MODEL

# Offline / zero-EGX-quota enrichment refresh (macro optional via --skip-macro)
python -m egxlab.staging.daily_enrichment `
  --market-home path\to\market_home `
  --eodhd-home "$env:LOCALAPPDATA\AQR Lab\research\EODHD" `
  --disclosure-home path\to\egx_disclosure_recovery `
  --macro-home path\to\egypt_macro_v1 `
  --out path\to\enrichment_v1 `
  --stockanalysis-limit 15

# Launch integrated local app (API + built web/dist UI)
python -m egxlab.cli --mode real --home path\to\research_home app --port 8770 `
  --staging-home path\to\staging_home `
  --bridge-home path\to\collector_bridge_v1 `
  --collector-root path\to\egx_collection_v1\data `
  --market-home path\to\market_home `
  --macro-home path\to\egypt_macro_v1 `
  --disclosure-home path\to\egx_disclosure_recovery `
  --enrichment-home path\to\enrichment_v1
```

CSV schemas and provenance contracts live in [docs/schemas/csv_import.md](docs/schemas/csv_import.md) and `templates/`.

---

## Repository Structure

| Path | Purpose |
|---|---|
| `src/egxlab/agents/` | Embedded Gemini 4 Hydrogen controller (`hydrogen.py`) & analytical agent roles |
| `src/egxlab/api/` | Starlette HTTP API (`app.py`), CSRF/session auth, market/research/quant/staging/enrichment/question views |
| `src/egxlab/staging/` | Multi-source EGX collector bridges, disclosures, macro/FX, corporate actions, EODHD reconciliation, `daily_enrichment`, `research_admission_check` |
| `src/egxlab/quant/` | Declarative quant engines, split-aware `panel.py`, cost profiles, opt-in competition shorting |
| `src/egxlab/research/` | PIT campaign/loop/memory, ML workbench, paper readiness, purged walk-forward & DSR |
| `src/egxlab/market/` | Offline snapshot builder (`market.build`) & snapshot staleness classification |
| `src/egxlab/extract/` | Document extraction, bilingual disclosure tagger, source-verified numeric gate |
| `web/` | React 19 + TypeScript + Vite 8 + TanStack Query + Dockview UI (`src/` & `e2e/`) |
| `scripts/` | Windows verification stamp harness (`verify.ps1`), launchers (`egx_app.ps1`), scheduled collector pipelines |
| `aer/` | Standalone local-first AER Streamlit + DuckDB EGX terminal (`pipeline/`, `app/terminal.py`, `tests/`) |
| `tests/` | Shared financial invariants (`tests/invariants/`), unit suites (`tests/unit/`), PowerShell harnesses (`tests/ps/`) |
| `.github/workflows/ci.yml` | GitHub Actions CI (`Frontend` on `ubuntu-latest`, `Python` on `windows-latest` locked to `uv.lock`, `AER Terminal` on `ubuntu-latest`) |
| `docs/` | Runbooks, architecture decision records (`DR-002`–`DR-014`), release acceptance, task ledgers (`T-001`–`T-137`) |

---

## Verification & CI

Continuous Integration runs automatically on every push and pull request to `main` and `claude/egx-quant-lab-build-xrej1s`:

- **Frontend CI (`ubuntu-latest`):** `npm --prefix web run typecheck`, `npm --prefix web test` (`51` Vitest files / `736` tests verified), and `npm --prefix web run build` (`0` Vite chunk warnings).
- **Python CI (`windows-latest` with `uv.lock`):** Core invariants (`tests/invariants`) plus API, market, staging, enrichment, corporate actions, Hydrogen agent, PIT replay, quant core, staged panel pinning, default-suite isolation, and `T-137` hardening suites (`-n auto`, `91` targeted T-137 unit tests verified locally on commit `10bd4791`). Full 216-file Python runs are also triggerable on demand via `workflow_dispatch` (`full_suite: true`).
- **Deterministic Local Stamp Harness:**

```powershell
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\scripts\verify.ps1 `
  -Task T-137 -CommandLine "python -m pytest tests/unit/test_t137_audit_hardening.py"
```

---

## Documentation Index

- **Security & Operations:** [SECURITY.md](SECURITY.md) · [docs/OWNER_GUIDE_AND_RUNBOOK.md](docs/OWNER_GUIDE_AND_RUNBOOK.md) · [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md) · [docs/WINDOWS.md](docs/WINDOWS.md)
- **Readiness & Governance:** [docs/READINESS.md](docs/READINESS.md) · [docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md](docs/RELEASE_ACCEPTANCE_USABLE_RESEARCH.md) · [docs/REUSE_AND_LICENCES.md](docs/REUSE_AND_LICENCES.md) · [PROVENANCE.md](PROVENANCE.md) · [CAPABILITIES.md](CAPABILITIES.md)
- **Interfaces & Logs:** [docs/APP.md](docs/APP.md) · [docs/API.md](docs/API.md) · [docs/DASHBOARD.md](docs/DASHBOARD.md) · [docs/DISCOVERY.md](docs/DISCOVERY.md) · [docs/IMPLEMENTATION_LOG.md](docs/IMPLEMENTATION_LOG.md)
- **Architecture Decisions & Tasks:** [docs/decisions/](docs/decisions/) · [docs/tasks/](docs/tasks/)
