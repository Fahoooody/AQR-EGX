# Readiness record (updated 2026-10-05, commit after `e0b4a66`)

**Correction.** An earlier summary said the lab was "built through all five stages". That overstated it. Every stage
has working, tested software. But several capabilities are disabled, blocked on owner inputs, or verified only in a Linux
container: Windows, live sources, real price history, a validated strategy and forward evidence. The tables below are the
authoritative status.

## Status vocabulary

| Status | Meaning |
|---|---|
| **TESTED** | Implemented and exercised by automated tests or a recorded evidence run (named in the row). *Tested in the Linux container* unless stated |
| **IMPLEMENTED** | Code exists and runs, but no dedicated test or evidence run covers the stated behaviour |
| **DISABLED** | Deliberately switched off. Enabling it needs a stated precondition |
| **BLOCKED** | Cannot be completed without a named missing input |
| **PENDING** | Built, but verification has not been run in the required environment (the owner's Windows PC) |

Software readiness (part A) and investment validation (part B) are separate. Part A says the program behaves as specified.
Part B says whether its outputs carry decision value. **Part B is not established for anything.**

## Part A: software readiness, requirement by requirement

### Environment and operations
| Requirement | Status | Evidence / gap |
|---|---|---|
| Locked reproducible environment | TESTED | `uv.lock`, `uv sync --frozen`; `egxlab selfcheck` (`docs/evidence/selfcheck_linux_container_2026-10-05.json`) |
| Runs on the owner's Windows PC | **PENDING** | No Windows access from this session. `scripts/windows_verify.ps1` + `docs/WINDOWS.md` produce the evidence file |
| Measure CPU/RAM/disk/GPU without private info | TESTED (Linux) / PENDING (Windows) | `egxlab env`: container 4 CPU, 15.7 GB, no GPU |
| Simple documented startup | IMPLEMENTED | README quick start; `scripts/setup.ps1`, `scripts/dashboard.cmd` not run on Windows |
| OS scheduling of the daily job | IMPLEMENTED (Linux `scheduled` command TESTED) / **PENDING** (Task Scheduler) | `egxlab scheduled` reran idempotently; `schedule_daily.ps1` and `windows_verify.ps1 -TestScheduler` not run |
| Interrupted-run recovery | TESTED | In-process test plus an **OS-level SIGKILL** mid-run in `selfcheck`: stale lock recovered, same run id, one report |
| Coherent backup, restore to empty folder, report reproduced | TESTED | `test_restore_to_clean_directory_reproduces_saved_report`; `selfcheck.backup_restore` |
| Independent encrypted backup destination | **BLOCKED** | restic and its repository are not configured (owner input). The code path for restic is IMPLEMENTED but untested |
| Hash-chain checkpoints | TESTED | `check_against_checkpoints`; tamper-evident only relative to off-machine copies |

### Data, sources and evidence
| Requirement | Status | Evidence / gap |
|---|---|---|
| CSV import route with mandatory provenance | TESTED | Fixture tests plus the **real sample** (`docs/evidence/real_sample_run.md`): missing provenance refused; unknown security, ambiguous date, thousands separator, non-EGP and inconsistent dividend dates quarantined |
| Real price history for EGX | **BLOCKED** | Only a single stale quote (2024-07-23) for COMI is available through Bigdata.com; ETEL has no data; coverage ≤ 0.17%. A permitted daily history is the owner's missing input |
| Live collectors (EGX, FRA, MCDR, World Bank, FRED, GDELT, OpenAlex, arXiv, Semantic Scholar, RSS) | IMPLEMENTED on fixtures / **PENDING local validation** | `discovery/` adapters parse fixture responses (TESTED). Live access is denied by **this container's** egress policy (CONNECT 403), which says nothing about the owner's network |
| Live collection where accessible | TESTED (live) | `git.refs` adapter against HKUDS/Vibe-Trading and microsoft/qlib: HTTP 200, 8 leads, REAL observations, idempotent rerun (`docs/evidence/discovery_live_validation.md`) |
| Source-discovery pipeline (interfaces, queue, dedupe, provenance) | TESTED | 82 discovery tests: canonicalisation, external-id dedupe, idempotent rediscovery, resume after interrupt, bounded retries, robots.txt, size cap, prompt-injection-as-data |
| EGX disclosure page collector | **DISABLED** | Parser written against a fixture; page layout and terms not verified (`egx.disclosures` refuses `--live`) |
| Arabic/English extraction and issuer linking | TESTED on fixtures | HTML/RSS/PDF, Arabic normalisation. **Not measured** on a labelled real Arabic set (blocked: no labelled set) |
| Point-in-time records; revisions never alter earlier decisions | TESTED | `test_later_revision_does_not_change_earlier_report`, feature sentinel tests |
| Wall-clock staleness in the real lane | TESTED | Defect found by the real sample (an 804-day-old quote looked fresh) and fixed: `test_old_quote_is_stale_against_decision_date_in_real_mode` |
| Dated identity (renames, delistings, aliases) | TESTED | `test_identity_pit.py` |
| Fixture/demo separation; no synthetic fallback in real mode | TESTED | `test_real_mode_never_uses_demo_data`, `test_real_mode_csv_route_and_verified_rule_gate` |
| Macro observations | **BLOCKED** | World Bank, FRED and IMF unreachable here. No adapter or ingest for macro series is built; the CSV route can carry them only as generic claims |

### Accounting, execution, portfolio
| Requirement | Status | Evidence / gap |
|---|---|---|
| Manual fills, cash, fees, corrections (append-only, idempotent) | TESTED | `test_manual_entries_are_append_only_and_retry_safe`, ledger invariants (hand-calculated) |
| Actual vs paper vs proposal separation | TESTED | Ledger lanes; the paper lane fills only at later sessions |
| Dividends, splits, settlement, available cash | TESTED (FIXTURE rules) | `test_ledger_book.py`, to the piastre |
| Execution realism (next eligible fill, suspension, partial fill, participation, lots, ticks, costs) | TESTED (FIXTURE rules) | `test_execution_replay.py`; daily OHLCV cannot prove intraday fills |
| Real broker/market rules (fees, taxes, settlement, tick, lot, limits) | **BLOCKED** | Owner must import VERIFIED rules with `primary_source`. Until then real-mode net opportunity and cost-dependent proposals are blocked (tested) |
| Versioned risk profiles | TESTED | Profiles change limits only |
| Capped equal-weight proposals | TESTED | Hand-checked concentration trim |
| CVXPY / skfolio allocators | **not built** | Installed; not justified by data yet |

### Forecasting, research, decisions
| Requirement | Status | Evidence / gap |
|---|---|---|
| Forecast record semantics (issue time, cutoff, anchor, target, horizon, quantile support, abstain) | TESTED | `test_forecast_baselines.py` |
| Transparent baselines (no-change, empirical, drift/vol) | TESTED | As above |
| LightGBM and foundation-model challengers | **not built** | Requires real data and common folds; no weights downloaded |
| Chronological panel splits, purge/embargo, maturity, holdout guard | TESTED | `test_chronological_validation.py` |
| Bootstrap, PSR/DSR, PBO, SPA | TESTED | Hand-value tests |
| Hypothesis queue, complete trial log, promotion packet, owner approval | TESTED | `test_research_trials_complete.py`, `test_promotion_lane.py`; demo run refused at the gates |
| Six-way recommendations with reasons, abstentions, exit conditions | TESTED | Pipeline invariants; real sample gives ABSTAIN for stale and missing data |
| Report numbers reproduce stored records | TESTED | `verify_report` in every pipeline test and in `selfcheck` |
| Dashboard | TESTED (Linux) / PENDING (Windows) | AppTest on 5 pages, Playwright screenshots, HTTP health in `selfcheck` |

### AI roles and isolation
| Requirement | Status | Evidence / gap |
|---|---|---|
| Ten logical roles mapped to code | IMPLEMENTED | Table in `CAPABILITIES.md` §2 |
| AI-off numeric report | TESTED | Default `provider = "none"` |
| Bounded AI calls (calls, tokens, cost, timeout, retries) and outage handling | TESTED with mock | `test_provider_outage_and_budget_exhaustion_give_partial_coverage` |
| Live AI provider | **BLOCKED** (owner opt-in) | Needs a model choice and API key; no live call made. Mock outputs are labelled |
| Citation, cutoff and numeric-fidelity guards (news, fundamentals, strategy, judge, writer) | TESTED with mock | `tests/unit/test_agents_guards.py` |
| Fundamental Analyst on real filings | **BLOCKED** | No certified filings ingested |
| AI incremental-value ablation vs the numbers-only pipeline | **BLOCKED** | Needs real news history and a labelled extraction set |
| Candidate (generated) code execution | **DISABLED** | `research/sandbox.py`; no enforceable sandbox. Isolation tests confirm it is refused |

### Reuse experiments
| Requirement | Status | Evidence |
|---|---|---|
| Vibe-Trading fork vs selective reuse | TESTED (reproducible) | `experiments/vibe/reproduce.sh` at `251b094`; `docs/evidence/vibe_comparison.md`; DR-002 |
| Qlib execution vs narrow replay | TESTED (reproducible) | `experiments/qlib/reproduce.sh`, tag v0.9.7 = `da920b7`, wheel sha256 pinned; 17 fixtures; `docs/evidence/qlib_comparison.md`; DR-005 |

## Part B: investment validation (not established)

| Question | Status | Why |
|---|---|---|
| Does any strategy have positive net value on EGX? | **NOT VALIDATED** | No real price history. The only research run used DEMO data and failed its gates (DSR 0.19; CI lower bound < 0; negative at 2× costs) |
| Are forecasts calibrated on EGX? | **NOT VALIDATED** | No matured real forecasts. Demo coverage figures say nothing about EGX |
| Forward paper record | **NOT STARTED** | Needs certified daily data and a running daily job. Months of matured predictions are required |
| Cost and capacity realism | **NOT VALIDATED** | Real fee, tax, settlement and lot rules are unknown; demo rules are assumptions |
| AI/news incremental value | **NOT VALIDATED** | Blocked, as above |

**Use for real decisions: no.** The software can now run honestly on owner data. It abstains, blocks or flags wherever
evidence is missing. Decision value can only come from certified data and forward observation.

## Missing inputs (owner), in order of impact
1. A permitted EGX daily OHLCV history (licence, timestamps, delisted names), exported to `templates/prices.csv` with provenance.
   EODHD is a directory plugin and catalogue candidate; it would need the owner's account and terms check.
2. Broker and market rules with primary sources (commission and minimum, EGX/MCDR/FRA fees, taxes, settlement lag, tick, lot,
   limits) as VERIFIED `market_rules.csv` rows.
3. A security master with Arabic names and corporate-action history (the Bigdata.com identity rows are a start).
4. Current holdings and cash.
5. Run `scripts\windows_verify.ps1 -TestScheduler` on the PC and return the JSON.
6. An independent backup destination (restic repository and password file, or an external drive).
7. Optional: an AI provider, model and key, plus a labelled Arabic/English extraction set.
8. On the PC: `egxlab discover run --source <id> --live` for each pending adapter, to validate live access.
