# EGX Quant Lab: continuation handover (historical) (2026-10-05)

> **HISTORICAL RECORD (state of 2026-10-05).** Kept for its decisions, sources and component map. Statements here that features
> are unfinished, untested or interrupted are OUT OF DATE: see `docs/handoff/CLAUDE_CONTINUATION_HANDOFF.md` for the current state.

> **Update 2026-10-06 (owner's Windows PC).** Continuation items 1-4 are done: flat EGP 2 profile wired everywhere (`aac752c`),
> broker-schedule gates tested (`aac752c`), `scripts/windows_pilot.ps1` finished and stub-tested under pwsh 7 and 5.1
> (`a9ebacb`), Windows portability fixes (`6e49d29`). **Latest fully verified: `6e49d29`**, self-check PASS 8/8 on Windows
> (`docs/evidence/selfcheck_windows_owner_pc_2026-10-06.json`). `docs/handoff/WIP_2026-10-06.md` is superseded. Next: item 5
> (owner runs `windows_pilot.ps1`, which registers a Task Scheduler task), then items 6-7. The sections below describe the
> 2026-10-05 state; details of this round are in `docs/IMPLEMENTATION_LOG.md` and `docs/READINESS.md`.

This handover is a map. Details live in the existing documents it links. Read those instead of repeating their research.

## 1. Purpose, scope and authoritative requirements

**What it is.** EGX Quant Lab is a local, single-owner research and decision-support lab for Egyptian Exchange (EGX) equities.
- **Does:** quantitative research, daily stock recommendations (six-way actions, with reasons and abstentions), source-backed Arabic/English news analysis, forecasts with predictive intervals, risk controls, and manually recorded holdings in an append-only ledger.
- **Does not:** place broker orders or hold trading credentials. All execution is manual.

**Architecture.**
- **Point in time:** two clocks, `available_at` and `recorded_at`.
- **Storage:** an append-only SQLite store with a single-writer lock and a hash-chained ledger. It keeps three separate lanes (ACTUAL, PAPER, PROPOSAL).
- **Rules:** a versioned RuleBook in which unknown rules block.
- **Daily runs:** idempotent, keyed by `run_id`, and recoverable after a crash.
- **Modes:** DEMO (labelled fixtures) and REAL (imported or certified data only, never a synthetic fallback).
- **AI:** optional and off by default; a numbers-only report always works.

**Authoritative sources, newest first. A later source overrides an earlier one.**

| # | Source | Status |
|---|---|---|
| 1 | `docs/handoff/review_m4/USER_COST_MODEL_OVERRIDE.md` (owner, 2026-10-05) | **CURRENT. Overrides all earlier fee requirements** |
| 2 | `docs/handoff/review_m4/README.md` (Codex review of `a66c26a`/`d299f32`) | Findings 1–2 still apply to any *complete broker schedule* profile. Finding 3 (reconcile the published example) is optional; it is not a blocker for the flat profile |
| 3 | Owner messages for milestone 3, as summarised in `docs/READINESS.md` and `docs/IMPLEMENTATION_LOG.md` | Current, except fee completeness |
| 4 | Owner handoff v6: `START_HERE.md` plus the architecture/selection report, on Drive folder `claude_code_handoff_v6` (owner PC path `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_code_handoff_v6`) | Base plan; scope above still holds |

**Superseded.**
- Finishing full Thndr/regulatory fee reconciliation before modelling.
- "EGP 2 + 0.1%" or a full broker schedule as the default cost model.
- The missing-FRA blocker, for the flat profile only.

**CURRENT COST INSTRUCTION (do not drift).**
- **Fee:** a configurable owner profile charging exactly **EGP 2 per executed order**, buy or sell.
- **Once per order ID:** the fee is charged once even when the order fills in parts. A buy followed by a sell costs EGP 4.
- **No fill, no fee:** a cancelled order with no executions costs 0. A replacement order (new ID) is a new order.
- **Excluded by the owner's choice:** percentage brokerage, EGX/MCDR/FRA/IPF fees, stamp duty, custody, subscription fees and plan discounts. These exclusions are not evidence that the fees are zero.
- **Kept:** spread, slippage, liquidity, partial fills, settlement and corporate actions all stay in the simulation.
- **Where it applies:** research, replay, sizing and daily reports. Use the actual order count and value; never a generic round-trip percentage.
- **Status:** not a VERIFIED tariff, so do not fabricate evidence for it. Its provenance is the owner's instruction.
- **Requires nothing from the owner:** no broker plan or contract note is needed.
- **Labels:** show `Modeled fees: EGP 2 per executed order; other fees excluded.` and call results "after modeled fees".
- **Actual ledger:** fees entered by the owner are never rewritten.

**Constraints that still hold.**
- Recommendation-only, with manual execution.
- Never ask for Thndr passwords or tokens.
- Vendor data stays git-ignored.
- Never execute Kaggle code.
- Stop on HTTP 401/403/429.
- No paid services and no raised spending limits.
- No pull request unless the owner asks.
- Data stays RESEARCH_ONLY and recommendations stay ABSTAIN until admission passes.
- Keep software readiness separate from investment validation.
- Commit trailers: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and a `Claude-Session:` line. Keep model IDs out of artifacts.

## 2. Exact working state

**Repository and branch.**
- Repo: `https://github.com/Fahoooody/AQR-EGX`
- Branch: `claude/egx-quant-lab-build-xrej1s`
- Container checkout: `/home/user/AQR-EGX`. Windows: wherever the owner clones it, per `docs/WINDOWS.md`.

**Commits.**
- HEAD before this handover: `32e0f3c`. The handover commit follows it.
- Latest fully verified: **`a66c26a`**. Self-check PASS 8/8, 435 tests, 126 invariants (`docs/evidence/selfcheck_linux_container_2026-10-05_review.json`, recorded in `d299f32`).
- Later commits had targeted tests only:
  - `0b5cb48`: admission evidence; 38 staging and admission tests passed.
  - `c9b4b2f`: CLI; 37 rules-evidence and admission tests passed.
  - `32e0f3c`: **draft, untested** `scripts/windows_pilot.ps1`, marked do-not-run.

**Uncommitted changes and jobs.**
- No uncommitted changes, background jobs or live agents.
- The two workers of the interrupted round were stopped. The Opus fee-profile worker left **no saved changes**, so its work is lost and must be redone.
- One edit was rejected by the user and **not applied**: adding an `egx-trading-calendar-2026` check (`https://www.egx.com.eg/en/Trading_Calendar.aspx`) to `config/market_rules_checks.json`. Re-apply it if the calendar evidence is wanted.

**Interrupted task.** The milestone-4 fixes:
- (a) the flat EGP 2 cost profile as the default, used everywhere;
- (b) the mandatory-component gate and per-security trade context for any broker-schedule profile;
- (c) reconciliation from captured pages;
- (d) the Windows pilot runner;
- (e) data-admission tooling. **(e) is done; (a)–(d) are not.**

**Container-only paths, lost with the container (git-ignored, recoverable from Drive).**
- `data/pilot_raw/egx_data_pilot/`: mirror of the owner's `egx_data_pilot` (46 files). Hashes are in `docs/evidence/pilot_mirror_manifest.json`. Owner PC: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_data_pilot`. Drive has a copy.
- `data/review_m4/`: the review package. Small files are now committed under `docs/handoff/review_m4/`. The two Thndr page captures are third-party pages, kept out of git, on Drive folder `claude_milestone4_review/source_captures`:
  - `thndr_order_fees.html`, sha256 `d77d01cae8e8ea4eb9c51ad41863534f00b47c66fe851e7d62fcc8893bea0c20`
  - `thndr_trader_subscription.html`, sha256 `93a806ff1136a4fdf123eb60179e633ec175deb631117a6856152143ffe7c183`

**Re-mirroring from Drive.**
- `download_file_content` returns base64. Results over about 70k characters are saved under `~/.claude/projects/.../tool-results/`; decode them.
- Smaller results come back inline; extract them from the session transcript JSONL rather than retyping base64.
- Check each file's size against Drive and its sha256 against the manifests.
- Very large zips (8 MB) crashed the connector before; 5.6 MB worked.

## 3. Components (file → role)

| Area | Files | Notes |
|---|---|---|
| Contracts, config, store | `src/egxlab/contracts.py`, `config.py` (Settings incl. `broker`, `broker_plan`), `db/store.py`, `db/schema_001.sql`, `db/schema_002_staging.sql` | Append-only; idempotent puts |
| Identity | `identity/master.py` | Dated security versions, aliases, resolve or quarantine |
| Ingest and extraction | `ingest/csv_import.py` (provenance sidecar required), `ingest/coverage.py`, `extract/*`, `news.py`, `marketdata.py` | `docs/schemas/csv_import.md`, `templates/` |
| Ledger | `ledger/writer.py` (hash chain), `ledger/book.py` (settlement, dividends, splits) | Hand-checked to the piastre |
| Rules and execution | `execution/rules.py` (RuleBook: VERIFIED + sha256 evidence for REAL rules, structured scope `market/segment/instrument/currency/broker/plan/component`, unknown or ambiguous scope blocks; `order_costs` with order- vs execution-level components, placement/refund lines, `reconcile`), `execution/replay.py` (next-session fills, partial fills, participation, ticks, lots, limits) | The **flat profile is not implemented yet**. Today costs come only from rules |
| Forecast and research | `features/*` (Vibe operators, causal sentinel), `forecast/baselines.py`, `research/{validation,stats,scoring,runner,registry,sandbox}.py` | Purge/embargo, PSR/DSR/PBO/SPA, trial log, owner approval gates. The sandbox is disabled |
| Decisions | `portfolio/decide.py`, `portfolio/risk.py`, `pipeline.py` (daily run, `rulebook_for`, `trade_context(store, sid, date, settings)`, `_staging_status`, paper lane), `report/render.py` | The pipeline's indicative round-trip cost still uses a generic size (review finding 2) |
| AI roles | `agents/providers.py`, `agents/roles.py` | Mock-tested; no live provider |
| Ops | `ops/selfcheck.py` (PASS/PARTIAL/FAIL, kill-and-recover, scheduled command), `ops/demo.py`, `ops/rules_evidence.py` (`verify-public` archives CANDIDATE evidence; `confirm` promotes with verbatim quotes), `ops/throwaway_home.py` (guarded resets), `cli.py` | |
| Discovery | `discovery/*` | Adapters, queue, dedupe; `git.refs` validated live |
| Staging and admission | `staging/core.py` (staged series/bars/issues, `EgxCalendar`, `admission_report`), `staging/pilot.py` (EGX beta, Yahoo, Kaggle parsers; raw re-parse; coverage), `staging/admission_evidence.py` (permissions registry, row-derived calendar status, `calendar-confirm`) | CLI: `egxlab staging {import-pilot,coverage,permissions,calendar-status,calendar-confirm}` |
| Windows | `scripts/windows_verify.ps1`, `scripts/lib/EgxScheduler.ps1`, `scripts/lib/egx_scheduled_invocation.ps1`, `scripts/schedule_daily.ps1`, `scripts/setup.ps1`, draft `scripts/windows_pilot.ps1` | Stub tests in `tests/ps/*` (PowerShell 7.4.6 at `/opt/pwsh/pwsh` in the container) |
| UI | `src/egxlab/ui/` (Streamlit, 127.0.0.1) | `docs/DASHBOARD.md` |
| Config | `config/market_rules_public.csv` (+provenance; all UNVERIFIED; `effective_from_basis`), `market_rules_checks.json`, `fee_reconciliation_cases.json`, `egx_calendar.csv` (6/8 Oct `uncertain`), `source_permissions.csv` (all UNDECIDED), `risk_profiles.toml`, `egxlab.example.toml` | |

**Decisions, with reasons.** Do not re-investigate these.
- **DR-002:** selective Vibe-Trading reuse; a fork was rejected.
- **DR-003:** own ledger and replay.
- **DR-004:** validation statistics.
- **DR-005:** Qlib rejected; it failed 7 of 15 accounting scenarios.
- **DR-006:** research runner.
- All are in `docs/decisions/`. Other choices:
  - The calendar status is derived from every row, never from its header.
  - Kaggle files are read in memory only.
  - Close-only history keeps OHLC missing.
  - The `LAB_SCOPE` default is EGX equities, the declared product scope.
  - Broker and plan come only from owner settings.

**Capability status.**
- See `docs/READINESS.md`: part A covers software readiness requirement by requirement; part B covers investment validation, which is **NOT VALIDATED** for anything.
- `docs/READINESS.md` reflects `a66c26a` and does not yet mention `0b5cb48`/`c9b4b2f` or the flat-fee override.

## 4. Sources and evidence

Details are in `PROVENANCE.md` (Data sources section), `docs/evidence/pilot_real_report/README.md`, `docs/research/market_rules_and_fees.md` and `docs/evidence/real_sample_run.md`.

| Need | Source | Access, date, evidence | Status and gaps |
|---|---|---|---|
| EGX prices and snapshot | EGX public beta API (`beta.egx.com.eg/api/bff/egx/market-watch`, `price-volume-points`) | Owner capture 2026-10-05 ~13:27Z; raw pages hash-verified (11/11) | RESEARCH_ONLY. Basis UNKNOWN; close and volume only. All 222 rows labelled 4 Oct but written 5 Oct 15:35. COMI 126.99 (history) vs 126.05 (quote). Terms not reviewed |
| Backfill | Yahoo chart API (COMI.CA, CCAP.CA, HRHO.CA) | Owner capture ~13:40Z | PROVIDER_ADJUSTED. `regularMarketPrice` is stale (2024-07) and quarantined |
| Backfill | Kaggle `mahmoudalrefaey/egx-egyptian-stocks-2021-2026` (CC0), `noureldinomran/egyptian-stock-exchange-egx30` (CC0), `theahmedrmdan/latest-egx-ipos-ohlcv-data` (Apache-2.0) | Zip sha256s in `PROVENANCE.md` | Basis UNKNOWN. BASIS_INCOMPATIBLE on COMI and HRHO. 155 ISINs end 2026-02-04 |
| Identity | 222-row bilingual current snapshot | Registered from 4 Oct only, citing the raw page | Not a historical master. Delisted names missing |
| Earlier real sample | Bigdata.com connector (COMI identity, dividends; stale 2024 quote) | `docs/evidence/real_sample_run.md` | Not a price source |
| Market rules and fees | Thndr order-fees and Trader pages (owner-captured; hashes above); EGX/FRA/MCDR pages via search snippets | `docs/handoff/review_m4/published_fee_facts.csv` | The flat profile makes the full schedule optional. Open: brokerage-formula contradiction between the two articles, stamp-duty effective date and T0 rate, page dates not legal effective dates, IPF = risk_insurance alias |
| Calendar | Aggregators + government decision (holiday moved to 8 Oct) | `config/egx_calendar.csv` | CONFLICT until the exchange notice is captured and confirmed |
| News and disclosures | EGX homepage sample (fixture); disclosure collector DISABLED | `fixtures/sources` | Live collectors validated on fixtures only |
| Research ideas | HKUDS/Vibe-Trading `251b094`, microsoft/qlib v0.9.7 `da920b7` | `experiments/*`, `docs/evidence/*_comparison.md` | Reproducible |

**Network.** The container reaches only GitHub and PyPI. EGX, Thndr, FRA and government sites are egress-blocked there (CONNECT 403). The owner's PC can reach them.

## 5. Skills, plugins, connectors and tools

- **Used:**
  - Google Drive connector, read-only, for the owner packages.
  - GitHub (git remote and MCP).
  - Bigdata.com, evaluated as a data channel.
  - WebSearch (snippets only; WebFetch was blocked for the EGX and Thndr domains).
  - uv, pytest and Hypothesis, Playwright/Chromium for dashboard screenshots, pwsh 7.4.6 for stub tests.
- **Evaluated, not used:** Quiver Quant and Harmonic (not relevant), Gmail (nothing sent), the plugin directory (nothing installed). Details are in `CAPABILITIES.md` §1.
- **Not available:** Windows and Task Scheduler (container), live AI provider keys (by design), EODHD (not purchased).
- **Before resuming:** list the available skills, connectors and plugins once, load only what the next task needs, and reuse the existing setup. Never store secrets.

## 6. Development agents

These are temporary build helpers, not application roles. Their live sessions and memory do **not** transfer. Full table with token counts: `docs/IMPLEMENTATION_LOG.md`.

| Role | Model used | Owned files, outcome |
|---|---|---|
| W-A ledger + replay | Opus | `ledger/`, `execution/`. Done |
| W-B validation + runner | Opus | `research/`, `forecast/`. Done |
| W-C ingest, identity, demo | Sonnet | Done |
| W-E Vibe, W-Q Qlib, W-UI dashboard, W-S discovery | Sonnet | Done |
| W-R rules research | Sonnet | Done; all rules UNVERIFIED |
| W-M Drive mirror | Sonnet | Failed (safety false positive); lead finished the mirror |
| W-P pilot parsers | Sonnet | Done |
| W-F rule engine (scope, evidence, fee levels) | Opus | Done in `236d136` |
| W-V rule evidence / confirm | Sonnet | Done in `62b01e7` |
| W-T scheduler invocation proof | Sonnet | Done in `62b01e7` |
| W-D downloader | Haiku | Only called the download tool |
| M4 cost profiles | Opus | **Stopped; produced nothing** |
| M4 Windows pilot | Sonnet | **Stopped; draft `scripts/windows_pilot.ps1` only** |

**Allocation for next time.**
- **Opus:** the accounting and fee logic (task 1–2 below).
- **Sonnet:** the pwsh pilot script.
- **Haiku:** pure download/IO chores.
- **Lead (Opus):** focused review.

Keep tasks bounded, give each worker exclusive files, cap spawn depth at 1, and set the model explicitly on every call.

## 7. Validation, open findings, continuation order

**Checks done.**
- At `a66c26a`: full self-check PASS 8/8 (tests, invariants, demo daily, real-mode empty report, dashboard health, OS-level kill-and-recover with the same run ID, backup→restore, `scheduled` command idempotency); 114 targeted regressions; sample pilot report with 5/5 ABSTAIN and 0/222 admitted (`docs/evidence/pilot_real_report/`).
- At `0b5cb48`/`c9b4b2f`: targeted tests only.

**Pending checks.**
- Real Windows (`windows_verify.ps1 -TestScheduler`).
- Live rule and calendar evidence collection on the owner's PC.
- Real-data admission.
- Execution realism against real fills.
- Forward paper record and investment validation (part B).

**Audit findings.**
- **Earlier findings:** the seven items of the previous review were resolved at `a66c26a`.
- **M4 review (`docs/handoff/review_m4/README.md`):**
  - **Finding 1** (missing mandatory component silently omitted): **unresolved**. It matters only for a full broker-schedule profile.
  - **Finding 2** (daily-report round trip drops broker and plan, generic size): **partially resolved**. `trade_context` now takes settings, but the generic round-trip estimate in `pipeline.py` (~line 345) remains. The override also forbids generic round trips.
  - **Finding 3** (published-example reconciliation): **optional**. Expected values are 11.75 for one EGP 5,000 execution and 12.75 for two (FRA at execution level with minimum EGP 1; risk_insurance = IPF, charged once).

**Continuation order, with acceptance criteria.**
1. **Flat EGP 2 cost profile, default everywhere** (the interrupted task).
   - Build: a `CostModel`/fee-profile layer (e.g. `execution/fees.py` + `config/fee_profiles.json`, `Settings.cost_profile = "owner-flat-egp2"`), used by `pipeline.py` sizing and net opportunity, `replay.py`, `research/runner.py` and the paper lane.
   - Tests must show:
     - 3 partial fills of one order cost EGP 2;
     - a buy then a sell costs EGP 4;
     - an unfilled cancelled order costs 0;
     - a replacement order with a new ID costs another EGP 2;
     - after-fee results differ between EGP 1,000 and EGP 100,000 trades;
     - the label is shown, results say "after modeled fees", and the profile status is OWNER_MODEL, never VERIFIED;
     - actual-ledger fees are unchanged;
     - spread, slippage, liquidity, settlement and corporate actions are unchanged;
     - the real report no longer flags fee costs as unknown, while tick, lot and settlement stay gated.
2. **Broker-schedule profile gates** (optional profile).
   - Removing FRA makes strict calculation raise; IPF plus risk_insurance is rejected; per-security `trade_context(..., settings)` is used, with no generic round trip.
   - A positive-path real-mode integration with complete synthetic VERIFIED evidence and a configured broker/plan shows costs known; leaving the broker unset blocks.
   - FIXTURE reconciliation gives 11.75 and 12.75.
   - The contradictions and effective-date questions stay open.
3. **Finish `scripts/windows_pilot.ps1`.**
   - Steps: record commit and tree; `windows_verify -TestScheduler`; pilot report in a new temp home; input hash manifest without vendor copies; optional `rules verify-public --live`; bundle plus zip.
   - Verdicts PASS/PARTIAL/FAIL with exit 0/2/1; pwsh stub tests; remove the DRAFT header.
4. **Verify once.**
   - Run targeted regressions, then a single full `egxlab selfcheck` on a clean commit.
   - Save `docs/evidence/selfcheck_*`.
   - Update `docs/READINESS.md` (including `0b5cb48`, `c9b4b2f` and the override) and `docs/IMPLEMENTATION_LOG.md`.
5. **Owner-run steps on Windows.**
   - Run `windows_pilot.ps1`, return the bundle and record the results.
   - Collect rule and calendar evidence; `staging calendar-confirm`; owner decisions in `config/source_permissions.csv`.
6. **Data admission.**
   - Resolve the session label by re-capturing before and after a close.
   - Find a source with RAW basis, build a historical security master and identity evidence, and get a fresh capture.
   - Keep ABSTAIN until then.
7. **Investment validation:** forward paper record and real-data research only after admission passes.

**Verify-state commands (container).**
```
cd /home/user/AQR-EGX && git fetch origin claude/egx-quant-lab-build-xrej1s && git status && git log --oneline -3
uv sync --frozen --extra research
uv run pytest -o addopts="" -q tests/unit/test_staging_core.py tests/unit/test_admission_evidence.py   # quick sanity
```
