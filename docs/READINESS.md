# Readiness record — 5 October 2026

## Verdict by level

| Level | Status | Why |
|---|---|---|
| **Demo-ready** | **Yes** | `egxlab demo` runs the whole lane on labelled fictional data: import, features, baseline forecasts, ledger with split/dividend/delisting, risk, decisions, paper lane, report, dashboard, research → packet → refusal. |
| **Operational on certified data** | **Not yet. Blocked on owner inputs** | The software path works (tested with test-constructed REAL rows). No certified EGX price history, verified fee/tax/settlement/tick/lot rules or real holdings have been imported. Live sources could not be certified from this environment (network policy). |
| **Validated for live investment use** | **No** | No strategy has passed the gates on real data, and there is no forward record. The baseline forecasts are controls, not alpha. Forward validation needs months of recorded predictions before outcomes. |

## What was actually tested (2026-10-05, Linux container, Python 3.11.15)

`uv run pytest` gives **231 passed**. `uv run pytest -m invariant` gives **96 passed**. The kinds of evidence are kept separate:
- **Hand-calculated financial fixtures**: ledger, settlement, costs, splits, dividends, partial and blocked fills (`tests/invariants/test_ledger_*`, `test_execution_*`).
- **Statistical fixtures**: PSR/DSR against hand values, PBO on matrices with known answers, purge/embargo indices (`test_chronological_validation.py`, `test_stats_*`).
- **System invariants**: report reproduction, revision isolation, real/demo separation, outage/budget handling, interrupted-run recovery, restore (`test_pipeline_daily.py`, `test_real_mode_csv_route.py`, `test_promotion_lane.py`, `test_candidate_isolation.py`).
- **Smoke/UI**: Streamlit AppTest on all pages plus screenshots (`docs/screenshots/`).
- **Out-of-sample decision value: none.** The demo research run (momentum, top-k) failed its gates: DSR 0.19, CI lower bound below 0, negative mean at 2× costs. It was correctly refused promotion. Demo data is synthetic, so this says nothing about EGX.

Not tested: the Windows PC itself. The scripts were written for PowerShell and Task Scheduler but not run on Windows, and `egxlab env` there is still pending. Not tested either: live AI calls (the mock provider only), restic, and any network collector.

## Requirements → acceptance map

| Requirement (START_HERE) | Status | Evidence / gap |
|---|---|---|
| Runs locally, locked env, simple startup | Implemented, tested on Linux | `uv.lock`, `.python-version`, `scripts/setup.ps1`. **Windows run pending.** |
| Measure CPU/RAM/disk/GPU without private info | Implemented | `egxlab env` (container: 4 CPU, 15.7 GB, no GPU). Run it on the PC. |
| Collect prices, disclosures, actions, news, macro; Arabic/English | Partial | CSV route certified for all record kinds; HTML/PDF/RSS extraction plus Arabic alias linking tested on fixtures. Live EGX/FRA/MCDR/World Bank/FRED/GDELT adapters are registered but DISABLED (uncertified; blocked by network policy here). No macro series is ingested. |
| CSV import with explicit provenance | Implemented, tested | `docs/schemas/csv_import.md`; missing provenance refuses the file; ambiguous rows are quarantined. |
| Daily report and dashboard with price/timestamp, holdings, 6-way action, 5/20/60 forecasts, uncertainty, gross/net, risk, confidence, news, coverage failures, abstentions | Implemented, tested | `pipeline.py`, `report/render.py`, `ui/`. Net opportunity appears only when verified cost rules exist. |
| Manual trades, cash, fees, corrections; actual vs paper vs proposal | Implemented, tested | `ops/entry.py` (idempotent submission ids), append-only hash-chained ledger, separate PAPER lane, proposals never touch holdings. |
| Exit/reevaluation conditions | Implemented | q05 breach, leaving the strategy, staleness, exit days, events. |
| Versioned risk profiles | Implemented | `config/risk_profiles.toml`. Profiles change limits only. |
| Continuous bounded research search, precise hypotheses, all attempts preserved | Implemented (core) | Registry, runner, workflow; Strategy Researcher role (citation plus declarative-spec validation). The broad Source Scout crawl is **not** built (needs network sources). |
| Frozen daily lane; only owner-approved tested versions promoted | Implemented, tested | `registry.approve` refuses failed or missing gates; FIXTURE/DEMO approvals are invisible in real mode. |
| Future news as scenarios, no invented headlines | Implemented (guards) | News analyst schema, citation/cutoff checks, numeric-fidelity check. Unmeasured: no labelled Arabic set. |
| Ten logical roles, bounded AI, caching/dedupe, ceilings, mock providers, AI-off numeric report | Implemented | `agents/`. Usage recorded in `usage` table. Exact-hash and normalised-title dedupe is applied on batch ingest; an observation already stored is idempotent. |
| Typed contracts (13 records) | Implemented | `contracts.py` (+ RiskProfile, DailyReport, registry records). |
| Point-in-time data; revisions never alter earlier decisions | Implemented, tested | Two clocks; revisions are new versions; `test_later_revision_does_not_change_earlier_report`. |
| Renamed/delisted securities, historical universe | Implemented, tested | `identity/master.py`, `test_identity_pit.py`. |
| Execution realism (next eligible fill, suspension, partial, participation, lots/ticks, costs, settled cash) | Implemented, tested | `execution/replay.py` (DR-003). Daily OHLCV cannot prove intraday fills. |
| Unknown rules block | Implemented, tested | Real mode uses VERIFIED rules with `primary_source` only. |
| Forecast semantics (issue, cutoff, anchor, target, horizon, model id, quantile support, abstain) | Implemented, tested | `forecast/baselines.py`. q05/q95 only when n_eff ≥ 20. |
| Chronological panel splits, purge/embargo, maturity, holdout guard, dependence-aware bootstrap, DSR/PBO | Implemented, tested | `research/validation.py`, `stats.py`, DR-004. |
| Report numbers reproduce records; AI cannot alter numbers | Implemented, tested | `verify_report`, numeric-fidelity check. |
| Append-only audit, idempotent IDs, coherent backups, restore | Implemented, tested | `ops/backup.py`, `docs/BACKUP_RESTORE.md`. restic is optional and not tested here. |
| Candidate code: no secrets, writes or network; unsafe modes disabled | Implemented as *disabled* | `research/sandbox.py` (ENABLED=False); read-only research handles; declarative factors only. **There is no sandbox, so generated code cannot run.** |
| Reuse experiments: Vibe, Qlib | Done with measurements | DR-002 (selective Vibe reuse), DR-005 (narrow replay over Qlib). |
| Capped equal weight → CVXPY | Capped EW implemented | CVXPY and skfolio installed but **not yet justified/used**. |
| LightGBM / foundation-model challengers | Not started (deliberately) | Requires real data and common chronological evaluation first. No weights downloaded. |
| Optional MLflow | Not adopted | The app-owned trial log covers the need so far. |
| OS scheduling, idempotent recoverable runs | Implemented | `egxlab scheduled`, `scripts/schedule_daily.ps1`; interrupted-run recovery tested. |

## Exact missing inputs (owner)

1. **Price history**: a permitted EGX daily OHLCV source (licence, timestamps, delisted names) exported to `templates/prices.csv` with provenance. EODHD-free or an EGX/broker export are candidates; the catalogue marks them unverified.
2. **Broker and market rules with primary sources**: commission (rate and minimum), EGX/MCDR/FRA fees, stamp/capital-gains taxes, settlement lag, tick bands, lot size, price limits, each with effective dates.
3. **Security master**: tickers, ISINs, Arabic/English names, listing/delisting history, corporate actions.
4. **Current holdings and cash**: opening positions and cash, entered as fills/deposits or a ledger CSV, matched to a broker statement.
5. **Independent backup destination**: an external drive or a restic repository and password file.
6. **Optional AI**: provider, model choice and an API key environment variable, plus a labelled Arabic/English extraction set before relying on AI interpretation.

## Known limitations

- Factors use raw prices. Corporate actions adjust the ledger and replay, but not factor inputs.
- Paper-lane remainders that don't fill before the next rebalance expire.
- A held position in a delisted security is valued at its last close until the owner records the outcome.
- The forecast chart fan connects to horizon quantiles and is not a modelled path.
- Confidence uses effective counts (n/h) of matured forecasts. It says nothing about strategy profitability.
