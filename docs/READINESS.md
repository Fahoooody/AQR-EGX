# Readiness record (updated 2026-10-05, milestone 3; code tested at `fe3eb85`)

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
| Runs on the owner's Windows PC | **PENDING** | No Windows access from this session. `scripts/windows_verify.ps1` + `docs/WINDOWS.md` produce the evidence file (exit 0 PASS / 2 PARTIAL / 1 FAIL) |
| Measure CPU/RAM/disk/GPU without private info | TESTED (Linux) / PENDING (Windows) | `egxlab env`: container 4 CPU, 15.7 GB, no GPU |
| Simple documented startup | IMPLEMENTED | README quick start; `scripts/setup.ps1`, `scripts/dashboard.cmd` not run on Windows |
| OS scheduling of the daily job | `scheduled` command TESTED; scheduler-test logic TESTED with stub cmdlets; real Task Scheduler **PENDING** | `selfcheck.scheduled_command` runs the real `egxlab scheduled` twice in an isolated demo home (first creates one report, backup, checkpoint; rerun reused with the same report id). `EgxScheduler.ps1` (unique task name, no overwrite, bounded polling, `finally` cleanup, failure propagation) passes 6 PowerShell 7.4.6 scenarios with stubbed ScheduledTasks cmdlets (`test_windows_scheduler_script.py`). Not yet run against real Task Scheduler |
| Interrupted-run recovery | TESTED | `selfcheck.kill_and_recover` pauses the run after it starts (test-only hook), confirms `STARTED`, SIGKILLs the live process, and requires: stale lock present, rerun COMPLETE under the **same run id**, exactly one run row and one report, no lock left. `evaluate_kill_evidence` rejects each failure case (`test_selfcheck_verdicts.py`, 17 tests) |
| Self-check verdicts | TESTED | Suite and invariant exit codes must be 0 with >0 passed and 0 failed. A skipped required check gives **PARTIAL** (exit 2), never PASS. Latest Linux run at `fe3eb85`: 8/8 PASS, 363 tests, 110 invariants (`docs/evidence/selfcheck_linux_container_2026-10-05_m3.json`) |
| Coherent backup, restore to empty folder, report reproduced | TESTED | `test_restore_to_clean_directory_reproduces_saved_report`; `selfcheck.backup_restore` |
| Independent encrypted backup destination | **BLOCKED** | restic and its repository are not configured (owner input). The code path for restic is IMPLEMENTED but untested |
| Hash-chain checkpoints | TESTED | `check_against_checkpoints`; tamper-evident only relative to off-machine copies |

### Data, sources and evidence
| Requirement | Status | Evidence / gap |
|---|---|---|
| CSV import route with mandatory provenance | TESTED | Fixture tests plus the **real sample** (`docs/evidence/real_sample_run.md`): missing provenance refused; unknown security, ambiguous date, thousands separator, non-EGP and inconsistent dividend dates quarantined |
| Owner data pilot staged as RESEARCH_ONLY | TESTED | `staging/pilot.py`: EGX beta history (close/volume only, OHLC left missing), 222-row quote snapshot, Yahoo chart (adjclose separate, null/latest rows and stale `regularMarketPrice` quarantined), 3 Kaggle zips read in memory and never executed. 305,949 bars, 480 issues, idempotent re-import. 16 tests on real excerpts (`test_staging_pilot.py`). Evidence: `docs/evidence/pilot_real_report/` |
| Date conflicts, basis incompatibility, session-label ambiguity | TESTED (recorded, unresolved) | BLOCKING issues: COMI 2026-10-04 126.99 (history) vs 126.05 (quote); COMI 2021-01-03 Kaggle 27.4563 vs Yahoo 29.4783 vs adj 26.1669; all 222 quote rows labelled 4 Oct but written 5 Oct 15:35 |
| Freshness against the last expected completed EGX session | TESTED | `EgxCalendar.last_expected_completed_session` (Sun–Thu, holidays, 14:30 close + 60 min). Per-series and per-ISIN `sessions_behind` in the coverage manifest. **The holiday list is UNVERIFIED** (aggregator, 2026 only) |
| Admission of staged data into the real lane | TESTED (policy) / **BLOCKED** (all 222 ISINs) | 0 of 222 admitted: basis UNKNOWN, session label unverified, stale, no permitted-use review, 9 US$ instruments. Report cards show `NOT_ADMITTED` and ABSTAIN |
| Certified real price history for EGX | **BLOCKED** | Needs a source with stated RAW basis, verified session semantics and recorded permitted use (see the pilot README, "What would let a security be admitted") |
| Historical security master | **BLOCKED** | The bilingual 222-row snapshot is registered only from its labelled date (no back-dating). Delisted names and past identities are missing |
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
| Public market rules and Thndr published fees | Researched, **UNVERIFIED** | `docs/research/market_rules_and_fees.md`; 5 rows in `config/market_rules_public.csv` (T+2, tick 0.001/0.01, ±20% limit, Thndr EGP 2 + 0.1%, stamp duty 0.05%/side from 2026-07-29). Search snippets only: every primary page fetch was egress-blocked here |
| Primary-page rule verifier | TESTED on fixtures / **PENDING** live run | `egxlab rules verify-public --live` fetches each primary URL, requires every value phrase, emits `<rule>-verified` rows with URL + sha256. Tick and stamp-duty rows have no primary URL yet |
| Fixed + percentage commission | TESTED | `rate×notional + fixed`, floored at `min` (`test_fixed_plus_rate_commission_is_additive`) |
| Real rules in real mode | **BLOCKED until verified** | Real mode uses only VERIFIED rules with `primary_source`; the sample report shows `COST_RULES_UNKNOWN` and cost-dependent outputs blocked |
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
| Six-way recommendations with reasons, abstentions, exit conditions | TESTED | Pipeline invariants; real samples give ABSTAIN for stale, missing and non-admitted data (`test_real_daily_report_over_pilot_abstains_with_research_only_reasons`) |
| Report numbers reproduce stored records | TESTED | `verify_report` in every pipeline test and in `selfcheck` |
| Dashboard | TESTED (Linux) / PENDING (Windows) | AppTest on 5 pages, Playwright screenshots, HTTP health in `selfcheck` |

### AI roles and isolation
| Requirement | Status | Evidence / gap |
|---|---|---|
| Ten logical roles mapped to code | IMPLEMENTED | Table in `CAPABILITIES.md` §2 |
| AI-off numeric report | TESTED | Default `provider = "none"` |
| Bounded AI calls (calls, tokens, cost, timeout, retries) and outage handling | TESTED with mock | `test_provider_outage_and_budget_exhaustion_give_partial_coverage` |
| Live AI provider | **DISABLED** (optional) | Not a prerequisite: reports, the data pilot and paper operation run with AI off. Enabling needs a model choice and key; no live call made |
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
| Forward paper record | **NOT STARTED** | The paper lane is separate from the (empty) actual portfolio and runs only for an owner-approved strategy on admitted data. Months of matured predictions are required |
| Cost and capacity realism | **NOT VALIDATED** | Real fee, tax, settlement and lot rules are unknown; demo rules are assumptions |
| AI/news incremental value | **NOT VALIDATED** | Blocked, as above |

**Use for real decisions: no.** The software can now run honestly on owner data. It abstains, blocks or flags wherever
evidence is missing. Decision value can only come from certified data and forward observation.

## What runs locally now vs what needs more evidence

**Runs locally now (no owner data, keys or holdings needed):**
- `uv sync --frozen --extra research`
- `uv run egxlab selfcheck` (or `scripts\windows_verify.ps1 -TestScheduler` on Windows)
- `uv run egxlab demo`
- `uv run egxlab --mode real daily`: an empty actual portfolio gives an honest coverage-failure report
- `uv run egxlab --mode real staging import-pilot --pilot-dir <egx_data_pilot> --register-securities`, then `daily`: the
  RESEARCH_ONLY pilot report, which abstains
- `uv run egxlab rules verify-public --live` (writes `data/verification/market_rules_verified.csv` + provenance), then `uv run egxlab --mode real import data/verification/market_rules_verified.csv --kind market_rules`: verifies the public rules from a network that can reach egx.com.eg and thndr.app
- `uv run egxlab discover run --source <id> --live`: validates the live collectors from the owner's network

**Needs further evidence before any recommendation can be acted on:**
1. A price source admitted under the policy: stated RAW basis, verified session semantics, permitted use recorded, fresh
   against the expected session. Today 0 of 222 qualify.
2. VERIFIED market rules, from running `rules verify-public --live` locally or adding primary URLs for the tick and stamp-duty rows.
3. A verified EGX holiday calendar (the current list is UNVERIFIED and covers 2026 only).
4. Windows evidence JSON from `windows_verify.ps1 -TestScheduler`.
5. Months of forward paper observations (Part B).

## Owner inputs: only account-specific items
Holdings, cash and an AI key are **not** prerequisites; the pilot runs with an empty actual portfolio and AI off. Public
rules, fees, calendars and corporate actions are researched here, not asked for. What genuinely needs the owner:
1. Thndr plan and any account-specific fee terms (standard vs Thndr Trader, promotions, custody charges). A contract note
   or app fee breakdown from one real order would confirm the fee formula. No passwords or session tokens, ever.
2. A permitted-use decision for each data source: EGX beta API, Yahoo, Kaggle (CC0/Apache-2.0 are permissive, but
   attribution and fitness are the owner's call). This becomes `permitted_sources`.
3. Optional, for reconciliation only: Thndr statements kept locally, plus holdings and cash when the owner wants the
   actual-lane report to reflect them.
4. Optional: an independent backup destination (restic repository or external drive).
5. Optional: an AI provider and key.
