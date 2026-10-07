# EGX Quant Lab

A local quantitative research workspace and daily decision-support application for Egyptian equities.
**The owner places trades manually.** The application recommends and records, and it never places orders or
holds trading credentials. Nothing here is a validated investment system yet; see [docs/READINESS.md](docs/READINESS.md) (software readiness vs investment validation, per requirement). Windows verification is pending: [docs/WINDOWS.md](docs/WINDOWS.md).

## Quick start (Windows PowerShell or any shell)

```powershell
# 1. one-time setup: locked environment (uv fetches Python 3.11 if needed), config, environment probe, tests
scripts\setup.ps1                       # or: uv sync --frozen --extra research; copy config\egxlab.example.toml config\egxlab.toml

# 2. labelled DEMO (fictional securities, assumed rules) end to end
uv run egxlab --mode demo demo --replay 60
scripts\egx_app.cmd -Mode demo          # browser interface on http://127.0.0.1:8765 (docs/APP.md); builds web/dist once
uv run egxlab --mode demo dashboard     # older Streamlit dashboard, kept as the fallback (http://127.0.0.1:8501)

# 3. REAL mode: import your own data with provenance, then run the daily report
uv run egxlab --mode real import path\to\securities.csv
uv run egxlab --mode real import path\to\prices.csv
uv run egxlab --mode real import path\to\market_rules.csv   # VERIFIED rules with primary_source only
uv run egxlab --mode real daily
uv run egxlab --mode real fill BUY <security_id> --date 2026-10-04 --qty 100 --price 12.34 --fees 5.20
uv run egxlab --mode real backup
scripts\schedule_daily.ps1 -Time 17:30  # optional: Task Scheduler job (daily → backup → checkpoint)

# 4. Research-only data pilot (no holdings, cash or AI key needed): stage, measure coverage, report (all cards abstain)
uv run egxlab --mode real staging import-pilot --pilot-dir path\to\egx_data_pilot --register-securities
uv run egxlab --mode real staging coverage --out-json coverage.json --out-csv coverage.csv
uv run egxlab --mode real daily
```

CSV formats and provenance rules: [docs/schemas/csv_import.md](docs/schemas/csv_import.md) and the templates in `templates/`.
Run the application from this checkout through `uv run`. It is not packaged as a wheel, because vendored code under
`third_party/` is loaded by path.

## What it does

| Lane | Flow | Where |
|---|---|---|
| Shared evidence | sources → extraction/validation → versioned records (two clocks: `available_at` and `recorded_at`) | `ingest/`, `extract/`, `identity/`, `marketdata.py`, `news.py` |
| Daily operation | dated evidence → frozen approved strategy and baseline forecasts → risk/portfolio checks → report → owner decision → manual fill ledger; separate paper lane | `pipeline.py`, `portfolio/`, `ledger/`, `execution/`, `report/`, `ui/` |
| Research | hypothesis → restricted declarative factor → replay with costs → purged walk-forward selection → bootstrap/DSR/cost stress → promotion packet → owner approval | `research/`, `features/` |
| Exploratory research (DR-007) | frozen campaign → allowlisted evidence packet → proposal → software validation and freeze → the same runner and gates → critique → hash-chained memory → stop or continue within persisted budgets. It never approves, reads a final period or trades | `research/campaign.py`, `evidence.py`, `memory.py`, `loop.py` |

There are ten logical roles: Director (`pipeline.py`), Source Scout, News Evidence Analyst, Fundamental Analyst, Strategy
Researcher, Coding Engineer (disabled), Quant Evaluator (`research/runner.py`), Risk Reviewer (`portfolio/risk.py`),
Independent Judge and Report Writer (`agents/roles.py`). AI is optional (`[ai] provider = "none" | "mock" | "anthropic"`)
and bounded by per-run ceilings on calls, tokens and cost. When AI is off, the report stays numeric and says that
interpretation is missing.

## Commands

`egxlab env | demo | daily | import | ingest-news | fill | cash | correct | verify | backup | restore | research {list,add,run,judge,approve,retire} | explore {create,run,status,memory,select,correct,verify,demo} | scheduled | outcomes | discover {run,queue} | staging {import-pilot,import-expansion,review-expansion,coverage,...} | library {add,permit,verify,list,ask} | app | rules {verify-public,confirm} | selfcheck | verify-scheduled | dashboard`. Use `--help` on any of them.

## Verification

```bash
uv run pytest                 # 435 passed (2026-10-05, Linux container, commit a66c26a)
uv run pytest -m invariant    # 126 passed: the START_HERE required shared checks
uv run egxlab selfcheck --work <empty dir>   # 8 required checks incl. kill/recover and the scheduled command; PASS/PARTIAL/FAIL + JSON evidence
```

## Documents

- [docs/READINESS.md](docs/READINESS.md): implemented, tested and blocked items, and the requirements-to-acceptance map
- [docs/decisions/](docs/decisions/): DR-002 Vibe reuse, DR-003 ledger/replay, DR-004 validation, DR-005 Qlib vs narrow replay, DR-006 research runner, DR-007 research memory and the bounded exploratory loop, DR-008 browser interface, local API, document library and staging view
- [docs/APP.md](docs/APP.md): starting and using the browser interface, the document library, the staging view and the fallback; [docs/API.md](docs/API.md): the local API contract; [docs/REUSE_AND_LICENCES.md](docs/REUSE_AND_LICENCES.md): what was reused and under which licence
- [docs/IMPLEMENTATION_LOG.md](docs/IMPLEMENTATION_LOG.md): development log, worker models and usage
- [PROVENANCE.md](PROVENANCE.md): admitted third-party code and models
- [CAPABILITIES.md](CAPABILITIES.md): development tools selected
- [docs/DASHBOARD.md](docs/DASHBOARD.md), [docs/BACKUP_RESTORE.md](docs/BACKUP_RESTORE.md), [docs/DISCOVERY.md](docs/DISCOVERY.md), [docs/WINDOWS.md](docs/WINDOWS.md)
- [docs/evidence/](docs/evidence/): real-data sample, discovery live validation, Vibe and Qlib comparison evidence, self-check JSON
- `reference/`: the owner's handoff package (read-only)
