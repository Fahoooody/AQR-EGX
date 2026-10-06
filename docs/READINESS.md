# Readiness record (updated 2026-10-06 evening, milestone 5: research collector integration, basis and date-label evidence, usage matrix, the collector's first scheduled run and 6 October session evidence; milestone 4 Windows work retained)

**Three separate readiness questions.**
- **Software readiness (part A):** the latest full suite (after adding the session-evidence script, 2026-10-06 evening) is 525
  passed and 1 skipped (the symlink privilege test).
- **Data readiness:** the "Data, sources and evidence" rows. 3 securities are suitable for limited close-only research and 0 for
  recommendations.
- **Investment validation (part B):** NOT established for anything.

**Owner cost override (2026-10-05, `docs/handoff/review_m4/USER_COST_MODEL_OVERRIDE.md`).** Modeled fees default to the
owner profile `owner-flat-egp2`: EGP 2 once per executed order ID; every other fee is an explicit modeling exclusion, not
evidence of a zero charge. Results are reported **after modeled fees**, not after all actual costs. Status `OWNER_MODEL`,
never VERIFIED.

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
| Locked reproducible environment | TESTED (Linux and Windows) | `uv.lock`, `uv sync --frozen`; `egxlab selfcheck` (`docs/evidence/selfcheck_linux_container_2026-10-05.json`, `docs/evidence/selfcheck_windows_owner_pc_2026-10-06.json`) |
| Runs on the owner's Windows PC | TESTED (self-check, real Task Scheduler, controlled pilot) | 2026-10-06, Windows 11 (Python reports "Windows 10"), Python 3.11.16: `egxlab selfcheck` **PASS 8/8** at `6e49d29` (478 passed, 1 skipped; 137 invariants; kill-and-recover with the same run id). The first attempt at `a9ebacb` failed only its test step on four Windows portability defects, fixed in `6e49d29`: CRLF checkout of byte-exact fixtures (`.gitattributes`), clock-tick ties in discovery lead order, two tests assuming a strictly advancing clock, and a symlink test that now skips without the symlink privilege. `ram_gb` reads "unknown" on Windows. Real Task Scheduler and the full pilot were then run at `2a417e0` (next rows) |
| Measure CPU/RAM/disk/GPU without private info | TESTED (Linux) / PENDING (Windows) | `egxlab env`: container 4 CPU, 15.7 GB, no GPU |
| Simple documented startup | IMPLEMENTED | README quick start; `scripts/setup.ps1`, `scripts/dashboard.cmd` not run on Windows |
| OS scheduling of the daily job | `scheduled` command TESTED; scheduler-test logic TESTED with stub cmdlets; real Task Scheduler **PENDING** | `selfcheck.scheduled_command` runs the real `egxlab scheduled` twice in an isolated demo home. `EgxScheduler.ps1`: unique task name, no overwrite, `finally` cleanup. Each start must be proven by a **new invocation** (fresh guid in the wrapper's invocation log plus an advanced `LastRunTime`) before its completion counts; Before registering, an **ownership record** is persisted (task name, an owner tag also written into the task Description, and a process marker = the run's unique isolated home path). Cleanup (shared by the verifier's `finally` and the pilot parent) touches only a task carrying that tag: stop the task, stop every process whose command line carries the marker (uv/egxlab/python can outlive `Stop-ScheduledTask`), confirm no such process is alive and the task is not Running/Queued, then unregister and confirm the task is gone. Unconfirmed termination or removal is **FAIL** with recovery commands (task name, surviving PIDs, exact commands); the task is still unregistered so it cannot fire later. Guarantee boundary: "stopped" means no live process with the marker on its command line and the task not Running/Queued, as observed through CIM/Task Scheduler. 21 stub tests (`test_windows_scheduler_script.py`): delayed start, second start never happening, stale `LastRunTime`, reused guid, unconfirmed stop, surviving child processes stopped before unregister, unkillable process → FAIL with recovery, same-named foreign task never touched. Real Task Scheduler: see the controlled pilot row |
| Interrupted-run recovery | TESTED | `selfcheck.kill_and_recover` pauses the run after it starts (test-only hook), confirms `STARTED`, SIGKILLs the live process, and requires: stale lock present, rerun COMPLETE under the **same run id**, exactly one run row and one report, no lock left. `evaluate_kill_evidence` rejects each failure case (`test_selfcheck_verdicts.py`, 17 tests) |
| Self-check verdicts | TESTED | Suite and invariant exit codes must be 0 with >0 passed and 0 failed. A skipped required check gives **PARTIAL** (exit 2), never PASS. Latest Linux run at `a66c26a`: 8/8 PASS, 435 tests, 126 invariants (`docs/evidence/selfcheck_linux_container_2026-10-05_review.json`). Latest run overall at `6e49d29` on the owner's Windows PC: 8/8 PASS, 478 passed + 1 skipped, 137 invariants (`docs/evidence/selfcheck_windows_owner_pc_2026-10-06.json`) |
| Coherent backup, restore to empty folder, report reproduced | TESTED | `test_restore_to_clean_directory_reproduces_saved_report`; `selfcheck.backup_restore` |
| Independent encrypted backup destination | **BLOCKED** | restic and its repository are not configured (owner input). The code path for restic is IMPLEMENTED but untested |
| Controlled Windows pilot (real run) | **PASS** at `2a417e0`, 2026-10-06 | `windows_pilot.ps1 -PilotDir <owner egx_data_pilot>` under Windows PowerShell 5.1, clean tree. Steps: environment PASS; verify PASS (self-check 8/8: 486 passed + 1 skipped, 139 invariants); **scheduler PASS** with a real temporary task `EGXQuantLabSelfTest-42d1cf447d66`: 2 explicitly started, individually identified invocations (start wait about 5 s each, invocation exit 0, LastTaskResult 0, stored report verified, rerun idempotent); **scheduler_cleanup PASS**: the verifier removed the task with execution confirmed stopped (no marked process alive, final state Ready, unregistered), and the parent's independent re-check found no task and no process; pilot_inputs PASS (46 files hashed, nothing copied); pilot_report PASS (5/5 ABSTAIN, 0/222 admitted); rule_evidence SKIPPED (not requested: no live collection in this run). The 212 pre-existing scheduled tasks were identical before and after; no actual data home or portfolio database was created. Redacted evidence: `docs/evidence/windows_pilot_owner_pc_2026-10-06.json` (full bundle zip on the owner's PC, sha256 recorded) |
| Windows pilot runner (`scripts/windows_pilot.ps1`) | TESTED with stubs and once for real (row above) | One evidence bundle plus zip: environment (commit, clean/dirty tree, OS, PowerShell, uv), `windows_verify.ps1 -TestScheduler`, a **`scheduler_cleanup` step that always runs** (recovers this run's task and processes from the ownership record even when the verifier was killed, and re-checks by observation even when the verifier reported success), pilot report in a NEW temporary home, input hash manifest (no vendor file copied), optional `rules verify-public --live` (FAIL on 401/403/429). Outer verifier deadline `6 x TimeoutSec + 300` s, which covers the scheduler's own deadlines (2 runs x start + completion waits, report checks, stop confirmation) plus the self-check budget. Verdict PASS/PARTIAL/FAIL = exit 0/2/1. 19 stub tests under pwsh 7 and Windows PowerShell 5.1 (`test_windows_pilot_script.py`), incl. an outer timeout after task registration (recovered: stop → stop leftover process → unregister), an unkillable leftover process (FAIL with recovery) and a same-named foreign task (never touched) |
| Hash-chain checkpoints | TESTED | `check_against_checkpoints`; tamper-evident only relative to off-machine copies |
| Sample/evidence scripts never delete real data | TESTED | New temporary home by default; an existing `--home` is reset only with the throwaway marker of the same purpose; repository, configured data home (and anything inside it), user home, filesystem roots and symlinks refused (`test_throwaway_home.py`, incl. running the real script against a portfolio folder, which stays byte-identical) |

### Data, sources and evidence
| Requirement | Status | Evidence / gap |
|---|---|---|
| CSV import route with mandatory provenance | TESTED | Fixture tests plus the **real sample** (`docs/evidence/real_sample_run.md`): missing provenance refused; unknown security, ambiguous date, thousands separator, non-EGP and inconsistent dividend dates quarantined |
| Owner data pilot staged as RESEARCH_ONLY | TESTED | Package mirrored **46/46** files, every raw page hash-matched to its name and to the owner's request manifest (`docs/evidence/pilot_mirror_manifest.json`). `staging/pilot.py`: EGX beta history (close/volume only, OHLC left missing), 222-row quote snapshot **re-parsed against the raw pages** (`RAW_PARSE_MISMATCH` blocks; 0 found), Yahoo chart (adjclose separate, null/latest rows and stale `regularMarketPrice` quarantined), 3 Kaggle zips read in memory and never executed. 11/11 raw payloads verified. Tests on real excerpts (`test_staging_pilot.py`). Evidence: `docs/evidence/pilot_real_report/` |
| Date conflicts, basis incompatibility, session-label ambiguity | TESTED (recorded, unresolved) | BLOCKING issues: COMI 2026-10-04 126.99 (history) vs 126.05 (quote); COMI 2021-01-03 Kaggle 27.4563 vs Yahoo 29.4783 vs adj 26.1669; all 222 quote rows labelled 4 Oct but written 5 Oct 15:35 |
| Freshness against the last expected completed EGX session | TESTED, counts **PROVISIONAL** | `EgxCalendar.last_expected_completed_session` (Sun–Thu, holidays, 14:30 close + 60 min). Future session labels are rejected (`FUTURE_SESSION`), never "0 behind". The holiday list is UNVERIFIED, and **6 Oct vs 8 Oct 2026** conflict (aggregators list 6 Oct; the government moved the public holiday to 8 Oct; no EGX notice seen), so both are `uncertain` and every count is labelled PROVISIONAL in the report and coverage manifest. **6 Oct evidence (PROVISIONAL, file unchanged):** the collector's 20:30 evening snapshot moved to a session written on 6 Oct for 220 of the 221 instruments present in both snapshots, with fresh values and a previous close chaining to the 06:53 probe. That is consistent with 6 Oct being a trading session. The verdict is MIXED under a strict rule: 1 ETF chain break and 1 instrument missing (`docs/evidence/session_evidence_2026-10-06.json`, integration doc section 15). The EGX history refresh and 8 Oct are still untested |
| Admission of staged data into the real lane | TESTED (policy) / **BLOCKED** (all 222 ISINs) | Admission now also requires a VERIFIED calendar, `raw_verified`, and dated REAL identity versions with source evidence covering every staged session (the snapshot identity starts 4 Oct, so it cannot cover the histories). 0 of 222 admitted; each check has its own regression test (`test_staging_core.py`) |
| Admission evidence tooling (`0b5cb48`, CLI `c9b4b2f`) | TESTED | Owner permitted-use registry `config/source_permissions.csv` (all UNDECIDED, so permission blocks admission); the calendar status is derived from every row, never the header (2026 is CONFLICT: 6 vs 8 Oct); `staging calendar-confirm` accepts LIVE evidence only. CLI `egxlab staging {permissions,calendar-status,calendar-confirm}` (`test_admission_evidence.py`; also covered by the Windows self-check at `6e49d29`) |
| Research collector schedule (`EGX-Research-Collector-v1`, owner's separate package) | Registered by the collector; **first scheduled run observed 2026-10-06 20:30 Cairo** | Run `20261006T173002036Z` (29 s): evening snapshot HTTP 200 with 221 rows; Yahoo 10 backfills (8 quarantined, 2 HTTP 404); EGX history 0 (the EGX day cap of 25 was already used: 20 earlier plus 5 for the snapshot); public-document step exit 1 (CIB cooldown from an earlier denial; no 401/403/429 in this run). Task afterwards: Ready, LastTaskResult 1 (from the document step), next run 2026-10-07 20:30, 0 missed. Schedule: 20:30 Cairo daily, 2026-10-06 to 2026-11-04. Action: Windows PowerShell running `Run-Collection.ps1 -BatchSize 10 -SnapshotPhase Evening`. Ownership marker in its Description; deterministic; no AI calls; 25 calls per provider per Cairo day; 24 h cooldown on 401/403/429. Not modified by the app, and distinct from the app's temporary `EGXQuantLabSelfTest-*` task (removed on 2026-10-06; none present). It runs only while the PC is on and the owner is signed in |
| Research collector integration (`egx_collection_v1`) | TESTED | `staging/collection.py` (`collection-adapter/3`), `egxlab staging import-collection`: read-only adapter staging the collector's captures through the existing staging API. Raw re-hashed AND independently re-parsed (`egxlab-reparse/2`), reconciled in BOTH directions: every usable raw record staged exactly once, every rejection a reason the raw record itself shows, every field equal with strict null semantics (missing is not 0), no field the source lacks (EGX history stays close/volume only), no conflicting raw duplicates. 23/23 real history captures MATCH. Capture-level and row-level quality are read together: quarantine at either level, contradictory states and unrecognised states each block. Series identity = raw source + hash of every derivation input (versions, full determination, calendar fingerprint, provenance, quality, collector events, rows.csv, tested events); an existing id must carry identical content; earlier derivatives and selection history are append-only (migration 003); the folder read from is an occurrence record (migration 004). Idempotent and resumable. 33 test cases (`test_collection_adapter.py`), incl. the reproduced counterexamples of the second and third external reviews. Details: `docs/research/collection_integration_2026-10-06.md` sections 13-14 |
| Adjustment basis | **EMPIRICAL_EVENT_EVIDENCE** (EGX history: event-specific only) / INCONSISTENT (Yahoo) | `config/basis_determinations.json` v2026-10-06.3. At 5/5 provider-reported split/bonus events (COMI, INFI x3, ARAB) the EGX close fits only the as-traded hypothesis under a residual-bounded heuristic (error rates not validated; gaps, overlaps and implausible moves are INCONCLUSIVE). This supports per-event claims only: dividend treatment and the convention between events are not established, so every staged series keeps price_basis UNKNOWN; basis_status records EVENT_CONSISTENT / ROUTE_INFERRED / CONTRADICTED. No official statement |
| Snapshot date labels (4 vs 5 Oct) | Evidence recorded, **PROVISIONAL**; quotes still **BLOCKED** | For 9 securities the quote labelled 4 Oct appears to describe the next session: its prevClose equals the history close at the label, it traded, and it was written on the next calendar session. PROVISIONAL while the calendar is unverified. Recorded per instrument, not shifted; quote-only conflicts no longer block the history series. **Corroborated (still PROVISIONAL), evening of 6 Oct:** for 8/8 Yahoo histories captured at 20:30, Yahoo's 5 Oct close and volume equal the probe's quote labelled 4 Oct, and Yahoo's 4 Oct close equals its prevClose. The evening snapshot repeats the one-session lag: all 221 rows are labelled 5 Oct and written 6 Oct |
| Research profile (close-only, descriptive) | TESTED (software); **not investment evidence** | `scripts/research/close_only_profile.py`: every return dated (anchor, end, sessions spanned); segments only over consecutive one-session returns; gaps unresolved and flagged; calendar PROVISIONAL; no daily annualisation across gaps; full-period figures withheld when masked; missing volume kept distinct from 0; close × volume labelled a proxy. On the real data it shows 33-34 route-wide gaps per series and history bars on three listed 2026 holidays, with the following Thursday missing (calendar evidence only, file unchanged) |
| Session evidence from two snapshots (calendar evidence, descriptive) | TESTED (software); **evidence, not proof** | `scripts/research/snapshot_session_evidence.py`, read-only on the collector. Values come from re-hashed raw pages; the collector's rows.csv is cross-checked in both directions. A later snapshot taken before close + 60 min, or an incomplete one, gives no verdict. Per-instrument classes; verdict SESSION_OBSERVED / NO_NEW_SESSION_OBSERVED (never "holiday") / MIXED / NOT_APPLICABLE, always PROVISIONAL. The public summary carries counts and ISINs only. 6 tests (`tests/unit/test_snapshot_session_evidence.py`), incl. a chain break, a missing instrument, an edited CSV and a tampered raw page. First use: 6 Oct, MIXED (220/221 advanced) |
| Coverage and admission matrix | TESTED | `staging/matrix.py`, `egxlab staging matrix`: capture, parse, close-only research, OHLC research, execution backtest and recommendation per security and series. Research is fail-closed on any applicable BLOCKING issue (incl. COLLECTOR_QUARANTINE, QUALITY_INCONSISTENT, QUALITY_STATE_UNRECOGNISED, BASIS_CONTRADICTED, RAW_PARSE_MISMATCH), needs a parse reconciled with the raw payload in both directions, the current derivative and event consistency on the series' own data. 2026-10-06 after the third external review (research home v7): 222 captured; **3 close-only research (COMI, INFI, ARAB; unchanged by review 3; was 8 after review 1 and 13 at first integration)**; 0 OHLC; 0 execution; 0 recommendation; 222/222 ABSTAIN (`docs/evidence/collection_e2e_2026-10-06.json`, schema `/3`). **After the collector's first scheduled run (research home v8, v1-v7 kept):** 45 captures, 474 series (rerun: 0 inserted), all 31 history series reconcile two-way. The figures are unchanged: 3 close-only research (the same three), 0 OHLC, 0 execution, 0 recommendation, 222/222 ABSTAIN. The profile is identical to v7; only blocking reasons moved (`docs/evidence/collection_e2e_2026-10-06_evening.json`) |
| Certified real price history for EGX | **BLOCKED** (recommendation) / limited research only | No source is admitted for recommendations. EGX history is close-only, 3 years long, and calendar-, identity- and permission-blocked. Yahoo and Kaggle bases are inconsistent or unknown |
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
| Execution realism (next eligible fill, suspension, partial fill, participation, lots, ticks, costs) | TESTED (FIXTURE rules) | `test_execution_replay.py`; daily OHLCV cannot prove intraday fills. Fills, prices, skipped sessions and settlement dates are identical under the RuleBook schedule and the owner profile; only fees differ (`test_execution_mechanics_unchanged_by_fee_profile`) |
| Owner fee profile (EGP 2 per executed order; default everywhere) | TESTED | `config/fee_profiles.json`, `execution/fees.py`, `Settings.cost_profile`. Used by replay (`ReplayParams.cost_model`), daily sizing, the paper lane and the research runner (cost stress scales the profile). Tests (`tests/invariants/test_fee_profiles.py`, 11): 3 partial fills of one order = EGP 2; buy then sell = EGP 4; unfilled cancelled order = 0; replacement order (new ID) = another EGP 2; after-fee result differs between EGP 1,000 and EGP 100,000 round trips (0.40% vs 0.004%); status OWNER_MODEL and VERIFIED refused; label and "after modeled fees" in the report; ACTUAL-ledger fees unchanged; real mode still gates tick, lot and settlement. The daily report prices each security's round trip at its proposed or held size (`modeled_round_trip`); with no size there is no net estimate, never a generic round trip. A USD-quoted security is not priced by the EGP profile (`FEES_NOT_MODELED` on that card only) |
| Public market rules and Thndr published fees | Researched, **UNVERIFIED** | `docs/research/market_rules_and_fees.md`; `config/market_rules_public.csv` with `effective_from_basis` (stated/placeholder). Fee components from search snippets: Thndr brokerage EGP 2 + 0.1% per order, EGX 0.01% (max EGP 5,000), MCDR 0.01%, IPF 0.005%, stamp duty 0.05%/side. **FRA and risk-insurance rates not obtainable here** (primary pages egress-blocked) and not invented. Thndr Trader wording (minimum commission vs fixed+percentage) recorded as two conflicting rows that raise `AmbiguousRule` until the owner's account schedule resolves it |
| Rule evidence and verification | TESTED on fixtures / **PENDING** live run | `rules verify-public --live` archives the raw page (sha256 sidecar) and relevant passages as **CANDIDATE** evidence only. `rules confirm` promotes one rule only with verbatim quotes for value, units, scope and effective date found in the re-hashed archive; placeholder dates need an explicit date present in the quote; FIXTURE (or unknown-transport) evidence yields FIXTURE-origin output that real mode never uses (`test_rules_evidence.py`, 30 tests) |
| Fee levels and reconciliation (optional broker-schedule profile) | TESTED | Components at `order` level (cumulative executed notional; fixed part once; min/max on the order) or `execution` level (per fill); placement and refund as separate lines; replay no longer repeats per-order fees on partial fills (`tests/invariants/test_fee_schedule.py`). `risk_insurance` is an alias of `IPF` (`rules.COMPONENT_ALIASES`): one obligation; rows under both spellings → `AmbiguousRule`. Thndr EGP 5,000 single-execution case on the public rule rows: known components 10.75 vs stated 11.75 → **BLOCKED**, residual EGP 1.00, **FRA missing**. Mandatory-component gate (`tests/unit/test_fee_schedule_gates.py`, 10): FRA removed → strict calculation raises (RuleBook and the `egx-broker-schedule` profile); missing broker or plan blocks; an exemption must be an explicit zero rule; FIXTURE reconciliation 11.75 (one execution) and 12.75 (two executions, FRA minimum EGP 1 each). The daily report's fee check uses the settings-derived per-security contexts, so with a complete VERIFIED schedule and broker/plan configured fees are known, and with the broker unset they block (`test_broker_schedule_profile_uses_owner_settings_in_the_report_check`; before this fix the check used the bare lab scope and reported `COST_RULES_UNKNOWN` despite complete settings). Brokerage-formula contradiction, stamp-duty effective date and page-vs-legal dates stay open |
| Real rules in real mode | **BLOCKED until verified** | The RuleBook itself refuses REAL/MANUAL rules that are not VERIFIED with sha256 primary evidence, and selects by scope (market, segment, instrument, currency, broker, plan, component); unknown or ambiguous applicability blocks. Broker and plan come only from the owner's settings (`broker`, `broker_plan`; unset = blocked). Under the default owner fee profile fees need no rule, so the sample report no longer shows `COST_RULES_UNKNOWN`; tick, lot and settlement rules still block |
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
| Cost and capacity realism | **NOT VALIDATED** | Modeled fees are the owner's EGP 2 per order; real brokerage, exchange, regulatory and tax charges are excluded by choice, so results are after modeled fees, not after all costs. Settlement, lot and tick rules are unknown; demo rules are assumptions |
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
- `uv run egxlab rules verify-public --live`: archives primary pages and passages as CANDIDATE evidence under `data/verification/rule_evidence/`; then, after reading each page, `uv run egxlab rules confirm --rule-id <id> --evidence <sha256> --value-quote … --units-quote … --scope-quote … --effective-date-quote … [--effective-from YYYY-MM-DD]` and `uv run egxlab --mode real import data/verification/confirmed/<id>-verified.csv --kind market_rules`
- `uv run egxlab discover run --source <id> --live`: validates the live collectors from the owner's network

**Needs further evidence before any recommendation can be acted on:**
1. A price source admitted under the policy: stated RAW basis, verified session semantics, permitted use recorded, fresh
   against the expected session. Today 0 of 222 qualify.
2. VERIFIED market rules: collect evidence locally, confirm each rule with verbatim quotes (value, units, scope, effective date), add primary URLs for the tick and stamp-duty rows. Fee components (FRA, levels) matter only if a full broker-schedule profile is enabled later.
3. A verified EGX holiday calendar (UNVERIFIED, 2026 only; resolve 6 Oct vs 8 Oct from an exchange notice). The evening
   snapshot of 6 Oct is consistent with 6 Oct being a session (PROVISIONAL evidence, not a notice); 8 Oct is untested.
4. Windows evidence: run `scripts\windows_pilot.ps1 -PilotDir <egx_data_pilot>` (it includes `windows_verify.ps1 -TestScheduler`) and return the bundle.
5. Months of forward paper observations (Part B).

## Owner inputs: only account-specific items
Holdings, cash and an AI key are **not** prerequisites; the pilot runs with an empty actual portfolio and AI off. Public
rules, fees, calendars and corporate actions are researched here, not asked for. What genuinely needs the owner:
1. Thndr plan and any account-specific fee terms (standard vs Thndr Trader, promotions, custody charges). A contract note
   or app fee breakdown from one real order (with several executions, if possible) would confirm the formula, the FRA and
   risk-insurance components and which charges are per order vs per execution; then set `broker`/`broker_plan` in
   `config/egxlab.toml`. No passwords or session tokens, ever.
2. A permitted-use decision for each data source: EGX beta API, Yahoo, Kaggle (CC0/Apache-2.0 are permissive, but
   attribution and fitness are the owner's call). This becomes `permitted_sources`.
3. Optional, for reconciliation only: Thndr statements kept locally, plus holdings and cash when the owner wants the
   actual-lane report to reflect them.
4. Optional: an independent backup destination (restic repository or external drive).
5. Optional: an AI provider and key.
