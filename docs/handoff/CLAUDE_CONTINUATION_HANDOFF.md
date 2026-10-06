# EGX Quant Lab: continuation handover (current state)

This describes the state **now**. The 2026-10-05 handover (decisions, sources, component map, Drive mirroring notes) is kept
unchanged as a separate record in `docs/handoff/history/CLAUDE_CONTINUATION_HANDOFF_2026-10-05.md`, with the interrupted-work
note `docs/handoff/history/WIP_2026-10-06.md`. Where they disagree with this file, this file wins.

## 1. Purpose and constraints

- **Scope.** A local, single-owner research and decision-support lab for EGX equities. It is recommendation-only: execution is
  manual, and the lab holds no broker credentials. Data is RESEARCH_ONLY and recommendations ABSTAIN until data admission
  passes. Software readiness (READINESS part A) is kept separate from investment validation (part B: **NOT VALIDATED**).
- **Cost model (owner instruction of 2026-10-05, `docs/handoff/review_m4/USER_COST_MODEL_OVERRIDE.md`).**
  - The default is `owner-flat-egp2`: EGP 2 once per executed order ID, buy or sell. Other fees are excluded by the owner's
    choice, which is not evidence that they are zero.
  - Status is OWNER_MODEL, never VERIFIED. Results are labelled "after modeled fees".
  - It is used in research, replay, sizing, the paper lane and reports. Keep it the default.
- **Standing rules.**
  - Never ask for broker passwords or tokens. Vendor data stays git-ignored. Never execute Kaggle code.
  - Stop on HTTP 401/403/429. No paid services. No pull request unless the owner asks.
  - Commit trailers: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` plus a `Claude-Session:` line.

## 2. Where things are

- **Repo and branch.** `https://github.com/Fahoooody/AQR-EGX`, branch `claude/egx-quant-lab-build-xrej1s`.
- **Checkout.** The owner's Windows checkout is `C:\Users\mofah\Desktop\AQR-EGX`. Its git identity is set repo-locally to
  `Claude <noreply@anthropic.com>`. `.gitattributes` keeps `fixtures/` byte-exact.
- **Owner's local pilot package.** `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_data_pilot`, 46 files matching
  `docs/evidence/pilot_mirror_manifest.json`. Drive copies exist but are not needed on this PC.
- **Status by capability.** `docs/READINESS.md`. Per-session worker models, review findings and commands are in
  `docs/IMPLEMENTATION_LOG.md`.

## 3. What is done (all tested)

| Area | State | Where |
|---|---|---|
| Owner fee profile | Default everywhere. Per-security round trip at the proposed or held size; no size, no net. A USD-quoted line gets `FEES_NOT_MODELED` | `execution/fees.py`, `config/fee_profiles.json`, `tests/invariants/test_fee_profiles.py` |
| Optional broker-schedule profile | Mandatory-component gate. IPF = risk_insurance alias. Broker and plan come from settings. The report check uses the settings-derived per-security contexts, so a complete VERIFIED schedule with broker and plan set shows fees as known | `execution/rules.py`, `tests/unit/test_fee_schedule_gates.py`, `test_broker_schedule_profile_uses_owner_settings_in_the_report_check` |
| Admission tooling | Permissions registry (all UNDECIDED); calendar status derived from every row; LIVE-only `calendar-confirm` | `staging/admission_evidence.py` |
| Windows self-check | PASS 8/8 at `6e49d29` on the owner's PC | `docs/evidence/selfcheck_windows_owner_pc_2026-10-06.json` |
| Windows pilot runner | See below | `scripts/windows_pilot.ps1`, `tests/unit/test_windows_pilot_script.py` |
| Scheduler ownership and recovery | See below | `scripts/lib/EgxScheduler.ps1`, `tests/unit/test_windows_scheduler_script.py` |
| Research collector integration | Read-only adapter (`collection-adapter/3`) from the owner's collector (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1\data`) into staging. Independent raw re-parse (`egxlab-reparse/2`) reconciled in both directions: every usable raw record staged exactly once, every rejection shown by the raw record itself, every field equal with strict null semantics, no field the source lacks. Capture-level and row-level quality read together (quarantine, contradictions and unrecognised states block). Series id = raw source (source, symbol, raw sha256, price field) + hash of every derivation input (versions, full determination, calendar fingerprint, provenance, quality, collector events, rows.csv, tested events); an existing id must carry identical content (`StagedSeriesConflict`); current derivative selected explicitly (migration 003); folder location is an occurrence record (migration 004); idempotent | `staging/collection.py`, `staging/core.py`, `egxlab staging import-collection`, `tests/unit/test_collection_adapter.py` (33 cases) |
| Basis determination | Event-specific evidence only (5/5 events fit as-traded under a residual-bounded heuristic); every series price_basis UNKNOWN; basis_status EVENT_CONSISTENT (COMI, INFI, ARAB) / ROUTE_INFERRED / CONTRADICTED; Yahoo INCONSISTENT | `config/basis_determinations.json` (v2026-10-06.3) |
| Usage matrix | Capture, parse, close-only research, OHLC, execution and recommendation per security and series | `staging/matrix.py`, `egxlab staging matrix` |
| Research profile | Descriptive only. Dated returns (anchor, end, sessions spanned); segments only over consecutive one-session returns; gaps flagged as unresolved; calendar PROVISIONAL; full-period figures withheld when masked; close × volume labelled a proxy | `scripts/research/close_only_profile.py` |
| Session evidence | Two market-watch snapshots of one Cairo day, read from re-hashed raw pages (rows.csv cross-checked both ways). Per-instrument classes; verdict always PROVISIONAL; an unchanged snapshot is "no new session observed", never a holiday. The public summary has counts and ISINs only | `scripts/research/snapshot_session_evidence.py`, `tests/unit/test_snapshot_session_evidence.py` (6) |

**Data state (2026-10-06, evening).** Full analysis: `docs/research/collection_integration_2026-10-06.md` (section 15 for the
collector's first scheduled run).
- Captured: 222 securities.
- Close-only research: 3 (COMI, INFI, ARAB). This was 13 at first integration, 8 after review 1, and 3 after review 2; it is
  unchanged after review 3 and after the collector's first scheduled run.
- OHLC research: 0.
- Execution backtest: 0.
- Recommendation: 0 (222/222 ABSTAIN).

Local research homes are git-ignored. Rebuild one with:
1. `staging import-pilot --register-securities`;
2. `staging import-collection`;
3. `staging matrix`.

The latest home is `data/research_home_v8`. It was built after the collector's first scheduled run (20:30 Cairo, 6 Oct; run
`20261006T173002036Z`): 45 captures, 474 series, all 31 history series reconcile two-way, and a rerun inserted 0. Earlier
homes (v1–v7) are kept.

Re-run the snapshot comparison with:

```
uv run python scripts/research/snapshot_session_evidence.py --collector-root <collector>/data --before <probe capture> --after <evening capture> --day YYYY-MM-DD --out-json data/research_out/<full>.json --out-summary-json docs/evidence/<summary>.json
```

The capture names are in each run's `egx-market-observation.stdout.txt`.

**Windows pilot runner.** One evidence bundle plus a zip; PASS/PARTIAL/FAIL map to exit 0/2/1. The outer verifier deadline is
`6 × TimeoutSec + 300` s. A `scheduler_cleanup` step always runs after `verify`. Stub-tested under pwsh 7 and Windows
PowerShell 5.1, including an outer timeout after task registration.

**Scheduler ownership and recovery.** Before registering, the verifier writes an ownership record to the bundle:
- the task name;
- an owner tag, which is also written into the task Description;
- a process marker, the run's unique isolated home path.

Cleanup is shared by the verifier's `finally` and the pilot parent. It only touches a task carrying the tag. It runs in this
order: stop the task → stop the processes whose command line contains the marker → confirm that no such process is alive and
the task is not Running/Queued → unregister → confirm the task is gone. Anything unconfirmed is FAIL, with recovery commands.

## 4. Latest verification

- **Self-check.** Full self-check PASS 8/8 at `6e49d29` (Windows).
- **Focused regressions after the ownership and recovery change:**
  - pwsh tests: 40 passed (`test_windows_pilot_script.py`, `test_windows_scheduler_script.py`; includes Windows PowerShell 5.1);
  - Python fee, pipeline, replay and runner tests: 60 passed.
- **Controlled Windows pilot.** The result, bundle and cleanup outcome are recorded in `docs/READINESS.md` and
  `docs/IMPLEMENTATION_LOG.md` (entry "2026-10-06: controlled Windows pilot").
- **Milestone 5 (collector integration).** Three independent reviews; every reproduced failure is fixed and covered by
  regressions (sections 12-14 of the integration doc):
  - Opus, read-only: 2 HIGH and 4 MEDIUM findings fixed, 1 LOW accepted;
  - Codex, reproducers in `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_20261006` (5 failures at `1458296`);
  - Codex, reproducers in `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_af99da3` (4 findings and a handoff
    contradiction at `af99da3`).

  The collector-adapter module has 33 test cases. Full-suite counts are in `docs/READINESS.md`. The Windows pilot was not
  repeated.
- **Collector's first scheduled run (2026-10-06 20:30 Cairo).** It was observed read-only, compared with the 06:53 probe, and
  re-imported into research home v8. The full suite is 525 passed and 1 skipped. The figures are unchanged: close-only research 3, OHLC 0,
  execution 0, recommendation 0, and 222/222 ABSTAIN. Evidence: `docs/evidence/session_evidence_2026-10-06.json` and
  `docs/evidence/collection_e2e_2026-10-06_evening.json`.

## 5. Open items, in order

1. **Data admission.** All 222 ISINs are blocked for recommendations.
   - **Remaining blockers:**
     - Calendar CONFLICT, 6 vs 8 Oct. Official EGX pages are unreachable from this PC (TCP reset; WAF page). The owner can
       open the EGX calendar or notice in a browser and record the passage, then run `staging calendar-confirm`.
     - Permitted use is UNDECIDED for every source. The owner decides, using `docs/research/source_use_evidence_2026-10-06.md`.
     - No dated historical identity versions; the universe is the current listing only.
     - EGX history is close-only (no OHLC).
     - Basis is untested for series without a discriminating event.
   - **Evidence gathered this milestone (nothing here is resolved):**
     - **Event-specific consistency, not a price basis.** At 5/5 provider-reported split/bonus events (COMI, INFI ×3, ARAB) the EGX
       history close falls by the event ratio. That is consistent with as-traded prices at those events only, under a heuristic
       whose error rates are not validated. Every series' price_basis stays UNKNOWN; dividend treatment and the convention between
       events are not established.
     - **Provisional label inference.** For 9 instruments, a quote labelled 4 Oct matches the session after the label (its
       prevClose equals the history close at the label, and it was written on the next calendar session). The finding is
       PROVISIONAL while the calendar is unverified; the label is kept as the source gave it.
       - Yahoo corroborates it for 8/8 instruments captured that evening: Yahoo's 5 Oct close and volume equal the quote
         labelled 4 Oct.
       - The evening snapshot shows the same one-session lag (labelled 5 Oct, written 6 Oct).
     - **Calendar pattern.** EGX history bars exist on three mid-week dates the aggregator lists as 2026 holidays, and each
       following Thursday is missing. That is consistent with holidays moved to Thursday. It is circumstantial; the calendar
       file is unchanged.
2. **6 and 8 October session status.**
   - **Done: the 6 Oct snapshot comparison.** The result is MIXED and PROVISIONAL (integration doc section 15):
     - 220 of the 221 instruments present in both snapshots advanced to a session written on 6 Oct, with a previous close
       chaining to the probe and fresh values. That is consistent with 6 Oct being a session.
     - The exceptions: EGX30ETF's prevClose does not chain, and EGSA (US$) is missing from the evening listing. The route may
       list only traded instruments.
     - The calendar file is unchanged.
   - **Next.**
     - The EGX history's first publication of 5 and 6 Oct. Only new backfills will show it, because the 12 captured histories
       are not re-fetched while backfills are pending.
     - The 8 Oct evening snapshot, against the 8 Oct morning probe if the owner runs one, or else against the 7 Oct evening
       snapshot.
     - EGSA and EGX30ETF go to the identity review.
   - Treat all of this as evidence, not proof.
3. **Market rules.** Tick, lot and settlement rules are UNVERIFIED and block sizing in real mode. The official pages could not
   be reached from this PC (`docs/research/official_evidence_2026-10-06.md` has leads). Once a page is reachable, run
   `rules verify-public --live`, then `rules confirm` with verbatim quotes.
4. **Corporate actions.** Only unverified provider events exist. An official disclosure feed, or the owner's broker statements,
   would allow more series to be tested.
5. **Investment validation (part B).** A forward paper record and real-data research, only after admission passes.

## 6. Development agents

These are temporary build helpers. Keep each one bounded, give it exclusive files, cap spawn depth at 1, and set its model
explicitly:
- Opus for accounting and fee logic;
- Sonnet for PowerShell;
- Haiku for pure download chores.

The lead (Opus) reviews their work. Their live sessions do not transfer between chats.

## 7. Verify-state commands (owner's Windows checkout)

```
cd C:\Users\mofah\Desktop\AQR-EGX
git fetch origin claude/egx-quant-lab-build-xrej1s; git status; git log --oneline -5
uv sync --frozen --extra research
uv run pytest -o addopts="" -q tests/invariants/test_fee_profiles.py tests/unit/test_admission_evidence.py   # quick sanity
```
