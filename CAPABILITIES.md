# Capabilities: development tools versus the application's runtime roles

Two different things are recorded here, and they must not be confused:

1. **Development capabilities**: skills, plugins, connectors, tools and Claude Code worker subagents used to *build* the lab.
   None of them is a runtime dependency of the application.
2. **The ten logical application roles**: code paths inside `src/egxlab/` that run on the owner's PC.

Sessions: 2026-10-05, Claude Code cloud container (Linux, 4 vCPU, 15.7 GB RAM, no GPU). The lead ran on `claude-opus-5-5`.

## 1. Development capabilities: evaluated vs actually used

### Skills (Claude Code)
| Skill | Evaluated | Used | Where / evidence |
|---|---|---|---|
| `claude-api` | yes | **yes** (lead read it) | Shapes `agents/providers.py::AnthropicProvider`: official SDK, structured output, refusal/max-token handling, price table for budgets |
| `dataviz` | yes | **yes** (dashboard worker invoked it before chart code) | `src/egxlab/ui/charts.py` (single-hue history plus fan, no dual axis) |
| `run` | yes | no | Dashboard launch verified instead by `egxlab selfcheck` (HTTP health) and Playwright screenshots |
| `code-review`, `security-review`, `simplify` | listed | **no** | Not run on this codebase. Review was done by the lead plus invariant tests. Do not read their presence as review evidence |
| `session-start-hook` | listed | no | Not needed. The owner works locally |
| `SearchSkills` (claude.ai org skills) | queried "quant, finance, backtest, scraping, arabic, python" | none found | Empty result |

### Plugins (claude.ai directory), queried with `SearchPlugins` on 2026-10-05; **none installed or enabled**
| Plugin | Relevance | Decision |
|---|---|---|
| EODHD Financial Data APIs (community) | High: EODHD is a catalogue "Evaluate" source for EGX prices | **Not installed.** It needs the owner's EODHD account or API key (free tier: 20 calls/day, 1 year of history, per the catalogue), and possibly a paid plan for depth. Owner decision. If installed, data still enters through the CSV/provenance route |
| Data (Anthropic) | Generic SQL/BI | Not needed. DuckDB/pandas are already used |
| Engineering (Anthropic) | Generic review/standups | Not needed for this build |
| StockPortfolio.pro | US SEC filings only | Not relevant to EGX |
| Others returned (Kobiton, Databricks, SE Ranking, VPNDetection, n360, Operations) | — | Not relevant |
`ListPlugins` reported **no plugins enabled** on the account.

### Connectors (MCP), listed with `ListConnectors`
| Connector | Status | Used | For what |
|---|---|---|---|
| Google Drive | connected | **yes, read-only** | Read the owner's `claude_code_handoff_v6` and mirrored the `egx_data_pilot` package (39 of 46 files, byte-checked; `docs/evidence/pilot_mirror_manifest.json`). An 8.2 MB zip download crashed the connector, so files were fetched one by one. Nothing written |
| GitHub (MCP and git remote) | connected | **yes** | Push to `Fahoooody/AQR-EGX`; clone the public upstreams named in the handoff (Vibe-Trading, Qlib) |
| Bigdata.com | connected | **yes, evaluated as a data channel** | Real identity data (ISIN, XCAI listing) and dividend history for COMI. Stale quote (2024-07-23); no data for ETEL. See `docs/evidence/real_sample_run.md`. Not a certified price source. The app does not depend on it |
| Quiver Quant | connected | no | US-focused (congress/13F/insider data); not relevant to EGX |
| Harmonic | connected | no | Private-company/deal data; not relevant |
| Gmail | connected | no | No need to send or read mail. Nothing sent |
| Google Calendar, Microsoft 365 | not connected | no | — |

### Native tools and environment
| Tool | Used for | Status |
|---|---|---|
| Bash, Read/Edit/Write, Grep/Glob | code, tests, inspection | available |
| `uv` 0.8 + `uv.lock` | locked environment (`uv sync --frozen`) | available |
| pytest + Hypothesis | financial/statistical invariants | in lock |
| Chromium/Playwright (pre-installed) | dashboard screenshots (dashboard worker, separate /tmp venv) | used |
| Network | only GitHub and PyPI reachable. EGX, FRA, MCDR, EODHD, World Bank, FRED, GDELT, OpenAlex, arXiv, Semantic Scholar, Hugging Face and news feeds were denied (CONNECT 403, measured 2026-10-05) | This limits evidence **from this container only**; it does not show those sources are unavailable on the owner's PC |
| PowerShell 7.4.6 (`/opt/pwsh`, installed for tests) | scheduler-test logic exercised with stub ScheduledTasks cmdlets (`tests/unit/test_windows_scheduler_script.py`, 6 scenarios) | Real Windows and Task Scheduler still **pending** (`scripts/windows_verify.ps1`) |
| WebSearch / WebFetch | public market-rule and Thndr fee research (`docs/research/market_rules_and_fees.md`) | WebSearch worked (snippets only); every primary-page fetch was egress-blocked, so all rules stay UNVERIFIED |

### Development subagents (Claude Code workers; temporary build helpers, not application roles)
Each worker was spawned with an explicit `model` and an exclusive edit scope. The model was verified from transcript metadata.
Spawn depth was capped at 1. Opus was used only for accounting/execution, statistical validation and the research runner; all
other bounded work went to Sonnet. Per-worker token breakdowns are in `docs/IMPLEMENTATION_LOG.md`.

| Worker | Model verified | Deliverable |
|---|---|---|
| W-A | claude-opus-5-5 | ledger writer/book, rule book, execution replay (DR-003) |
| W-B | claude-opus-5-5 | validation/stats/scoring, baselines (DR-004); resumed for the research runner (DR-006) |
| W-C | claude-sonnet-5-5 | identity master, CSV import, coverage, demo data, extraction |
| W-E | claude-sonnet-5-5 | Vibe reuse experiment + restricted feature layer (DR-002); resumed for the Vibe evidence package |
| W-Q | claude-sonnet-5-5 | Qlib vs narrow replay (DR-005); resumed for the Qlib evidence package |
| W-UI | claude-sonnet-5-5 | Streamlit dashboard |
| W-S | claude-sonnet-5-5 | source-discovery pipeline |
| W-R (M3) | claude-sonnet-5-5 | public EGX rules + Thndr fee research (all UNVERIFIED; primary pages blocked) |
| W-M (M3) | claude-sonnet-5-5 | Drive mirror of the data pilot: **failed** (stopped by a safety-classifier false positive after 19 small files; a truncated base64 was discarded). The lead finished the mirror |
| W-P (M3) | claude-sonnet-5-5 | data-pilot parsers and staging import (`staging/pilot.py`, 16 tests); lead review found and fixed one renderer defect it exposed |
| F1/F2 reviewer (2026-10-07) | claude-opus-5-5 (`code-reviewer`, read-only) | independent review of the model-request accounting repair: 8 findings, all repaired (about 209k tokens, 60 tool uses, 26 min) |
| W-UI2 (2026-10-07) | claude-sonnet-5-5 | browser interface Research and Data & system pages (`web/src/pages/Research.tsx`, `System.tsx`; about 304k tokens; the first run stopped on a network error and was resumed) |
| GUI reviewer (2026-10-07) | claude-sonnet-5-5 (`security-reviewer`, read-only) | independent review of the local API, library, staging view, interface and launcher against acceptance criteria A1-A8: 16 findings (1 HIGH), all addressed (about 298k tokens, 85 tool uses, 19 min) |

**Browser-interface milestone (2026-10-07): capabilities actually used.** Skills: `dataviz` (chart marks and colour
validation for the React charts), built-in browser (real journeys on the demo and real-with-staging homes), test-driven
development and verification checklists. Tools: the Claude desktop built-in browser for interactive journeys; headless
Edge through the DevTools protocol (scratch script) for full-page screenshots at 1280 px and 390 px, light and dark;
PowerShell for the launcher and shortcut tests. No plugin was installed, no connector was used, no model API was called by
the application, and no network access beyond 127.0.0.1 was needed except the npm registry for the pinned packages.

## 2. The ten logical application roles → implemented functions

| Role | Kind | Implemented in | Status |
|---|---|---|---|
| Director | deterministic scheduler | `pipeline.run_daily` (idempotent run ids, stage guards, budgets, partial results), `pipeline.paper_step`, `cli.cmd_scheduled`, `ops/selfcheck.py` | implemented, tested |
| Source Scout | deterministic collection; AI optional | `ingest/sources.py` (registry), `discovery/` (adapters, queue, dedupe, provenance), `news.ingest_document` | TESTED on fixtures (82 tests); live-validated only for `git.refs` (named-repo tags: Vibe-Trading, Qlib); GitHub REST and all other adapters **pending local validation** (egress-blocked here) |
| News Evidence Analyst | AI optional, guarded | `agents/roles.analyse_news` (citations, cutoff, issuer link), `news.news_spans` | implemented, tested with the mock provider; **not evaluated on a labelled Arabic set** |
| Fundamental Analyst | AI optional, guarded | `agents/roles.analyse_fundamentals` (verified facts with period/unit/currency only; numeric fidelity) | implemented, tested with mock; **blocked for real use**: no certified filings ingested |
| Strategy Researcher | AI optional, guarded | `agents/roles.propose_hypotheses` (citation plus declarative-spec validation) → `research/registry.register_hypothesis` | implemented, tested with mock |
| Coding Engineer | **disabled** | `research/sandbox.run_candidate_code` raises `CandidateExecutionDisabled` | disabled by design until an enforceable sandbox exists |
| Quant Evaluator | deterministic | `research/runner.run_hypothesis`, `research/workflow.evaluate_and_package`, `research/{validation,stats,scoring}.py` | implemented, tested |
| Risk Reviewer | deterministic veto first | `portfolio/risk.assess_security`, `portfolio/decide.decide` (vetoes), `portfolio/decide.capped_equal_weight` | implemented, tested |
| Independent Judge | AI optional, separate context | `agents/roles.judge_packet` (frozen packet only; cannot pass failed gates) → `registry.add_judge_note`; CLI `research judge` | implemented, tested with mock |
| Report Writer | templates; AI optional | `report/render.py`, `pipeline._template_summary`, `agents/roles.write_narrative` (numeric-fidelity check) | implemented, tested |

Runtime AI is **off by default** (`[ai] provider = "none"`). The `mock` provider is labelled and used only in tests and the demo.
`anthropic` needs the owner's explicit model choice and API key; no live call was made during development.
