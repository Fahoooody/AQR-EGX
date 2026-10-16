# Implementation log

Development sessions are recorded here: delegation, model routing, call limits and verification.

## 2026-10-05 — session 1 (lead: Claude Code on `claude-opus-5-5`)

**Inputs.** The owner's handoff v6 was read from Google Drive (`START_HERE.md` and the selection/architecture
report). The Windows path in the request is unreachable from the cloud container. AQR-EGX was an empty repository.

**Environment.** Linux container, 4 vCPU, 15 GB RAM, no GPU, Python 3.11, uv 0.8. PyPI and GitHub are reachable.
EGX, World Bank, FRED, GDELT, Yahoo and Stooq are blocked by network policy, so no live source could be certified.

**Implementation sequence.** (1) Lead writes the shared contracts, store, config and as-of data API. (2) Four bounded
workers run in parallel on exclusive paths. (3) The lead integrates the vertical slice, daily pipeline and CLI.
(4) A second wave covers the Qlib comparison, the dashboard, the research runner and restore/forward operation.
(5) Lead review, full test run, readiness report.

### Worker roster (explicit `model` set on every Agent call; spawn depth capped at 1)

| Worker | Model requested → verified | Scope (exclusive) | Limit |
|---|---|---|---|
| W-A ledger + execution replay | `opus` → `claude-opus-5-5` | `src/egxlab/ledger/`, `src/egxlab/execution/`, ledger/execution invariants, DR-003 | ~70 tool calls |
| W-B validation stats + baselines | `opus` → `claude-opus-5-5` | `research/{validation,stats,scoring}.py`, `forecast/`, DR-004 | ~70 tool calls |
| W-C ingest, identity, extraction, demo | `sonnet` → `claude-sonnet-5-5` | `identity/`, `ingest/`, `extract/`, `fixtures/`, `templates/`, `docs/schemas/` | ~80 tool calls |
| W-E Vibe reuse experiment + features | `sonnet` → `claude-sonnet-5-5` | `third_party/vibe_trading/`, `features/`, `experiments/vibe/`, DR-002 | ~80 tool calls |
| W-Q Qlib vs narrow replay | `sonnet` → `claude-sonnet-5-5` | `experiments/qlib/`, DR-005 | ~60 tool calls |
| W-B (resumed) research runner | `opus` → `claude-opus-5-5` | `research/runner.py`, DR-006 | ~70 tool calls |
| W-UI Streamlit dashboard | `sonnet` → `claude-sonnet-5-5` | `src/egxlab/ui/`, `docs/DASHBOARD.md`, screenshots | ~70 tool calls |

Verification method: the `"model"` field in each worker's transcript metadata (grep of the transcript, not the worker's
self-report). Opus workers were used only for accounting/execution and statistical validation, as the policy asks.
Usage counters per worker are not exposed in this environment beyond the transcript, so they are recorded as **unknown**.

### Worker usage reported by the harness (task notifications)

| Worker | Tokens | Tool calls | Wall time |
|---|---|---|---|
| W-A ledger + replay (Opus) | 139,733 | 16 | 11.0 min |
| W-B validation + baselines (Opus) | 108,818 | 25 | 7.4 min |
| W-B resumed: research runner (Opus) | 200,040 (cumulative, same context) | 28 | 9.8 min |
| W-C ingest/identity/demo (Sonnet) | 166,949 | 23 | 10.4 min |
| W-E Vibe reuse + features (Sonnet) | 144,130 | 34 | 9.0 min |
| W-Q Qlib experiment (Sonnet) | 137,911 | 29 | 12.0 min |
| W-UI dashboard (Sonnet) | 168,901 | 42 | 6.9 min |

Dollar cost was not exposed, so it is **unknown**. The lead's own usage was not exposed either. No retries were needed, and no worker
exceeded its call limit. All workers stayed within their edit scopes. One lead commit picked up in-progress worker files as a
WIP checkpoint; those were superseded by the reviewed versions.

### Integration decisions by the lead
- Rule value keys were unified (`MAX_PARTICIPATION {"cap"}`). The demo gained labelled EXCHANGE_FEE/TAX assumptions, because strict costing refuses missing rules.
- `ForecastDistribution` gained `effective_sample_size` and `target_session`, quantile-key and abstain validators. `Hypothesis` gained `origin`.
- Confidence is computed from matured forecasts with an effective count of n/h, and falls back to 50% coverage when the model only supports quartiles.
- Real mode filters identity, bars, rules and approvals by origin. A leak (demo securities in the real universe) was caught by `test_real_mode_never_uses_demo_data` and fixed.
- Real mode accepts only VERIFIED rules with a `primary_source`.
- Forced reruns get a distinct run id (re-issue, never mutation). Interrupted runs resume with the same run id and issue time.
- A retrospective "available-clock" replay is DEMO-only and labelled, so maturity, confidence and paper fills can be demonstrated.

### Verification commands and results (final)
```
uv run pytest                    -> 231 passed
uv run pytest -m invariant       -> 96 passed
uv run egxlab --mode demo demo --replay 60   -> COMPLETE report; verify_report == []
uv run egxlab --mode real daily  (empty DB)  -> report with NO_REAL_PRICE_DATA, COST_RULES_UNKNOWN; no synthetic fallback
uv run egxlab --mode demo research run ...   -> 3 trials, packet, gates failed, approval refused
uv run egxlab --mode demo scheduled          -> idempotent reuse, coherent backup, checkpoint verified
```

## 2026-10-05 — milestone 2 (continuation: evidence, real data, discovery, Windows hand-off)

### Model routing
Opus stayed with the lead: rewriting the readiness record, the real-data defect fixes (wall-clock staleness, unknown volume,
corporate-action date order), the self-check and kill test, the Fundamental Analyst and judge wiring, and review of all
worker output. The three new bounded tasks went to Sonnet workers. Two of them were resumed workers, which kept their context:

| Worker | Model requested → verified | Task |
|---|---|---|
| W-S (new) | `sonnet` → `claude-sonnet-5-5` | `src/egxlab/discovery/` (adapters, queue, dedupe, provenance, 80 tests, live probe) |
| W-E (resumed) | `sonnet` → `claude-sonnet-5-5` | Vibe Path A adaptation attempt + reproducible evidence |
| W-Q (resumed) | `sonnet` → `claude-sonnet-5-5` | Qlib reproducible evidence (pinned tag, lock, 17 fixtures, adaptations) |

W-E kept re-sending the same final report after finishing, so the lead stopped it with `TaskStop`. One of its hand-backs said
the safety classifier had been unavailable during review. The lead checked that every change since the previous commit stayed
inside the assigned paths.

### Token usage (from transcripts via `scripts/usage_report.py`; no dollar figures)
Workers' transcripts store only **stream-start** usage records, so their output tokens are **not recorded**. The small
numbers below are placeholders from stream start, not real output. Input and cache figures are complete. The lead
transcript stores final usage. Values are cumulative per transcript as of the end of milestone 2 (resumed workers include both tasks).

| Transcript | Model | Assistant msgs | Input | Cache write | Cache read | Output |
|---|---|---|---|---|---|---|
| W-A ledger + replay | claude-opus-5-5 | 16 | 32 | 138,452 | 1,586,165 | not recorded |
| W-B validation, baselines, runner | claude-opus-5-5 | 42 | 86 | 198,930 | 5,443,210 | not recorded |
| W-C ingest/identity/demo | claude-sonnet-5-5 | 22 | 44 | 165,570 | 2,378,878 | not recorded |
| W-E Vibe (2 tasks) | claude-sonnet-5-5 | 110 | 230 | 438,543 | 22,838,836 | not recorded |
| W-Q Qlib (2 tasks) | claude-sonnet-5-5 | 39 | 78 | 341,550 | 4,986,504 | not recorded |
| W-UI dashboard | claude-sonnet-5-5 | 30 | 60 | 132,338 | 3,533,843 | not recorded |
| W-S discovery | claude-sonnet-5-5 | 30 | 60 | 193,151 | 4,080,698 | not recorded |
| **Lead** | claude-opus-5-5 | 193 | 410 | 967,846 | 72,594,827 | **259,941** |

Harness task notifications also reported per-worker `subagent_tokens` (for example W-S 194,386; W-Q 241,031; W-E up to
292,699). That is a different aggregate, so the two are not mixed. No token savings are claimed: there is no counterfactual run.

### Verification (final)
```
uv run egxlab selfcheck --work /tmp/selfcheck2   -> 7/7 PASS (commit e0b4a66): suite 316 passed, invariants 109 passed,
                                                    demo daily, real-mode empty report, dashboard HTTP 200,
                                                    SIGKILL mid-run → recovered (same run id, 1 report), backup→restore→reproduced
uv run python scripts/real_sample/run_real_sample.py data/real_sample/bigdata_transcription.json   -> see docs/evidence/real_sample_run.md
uv run egxlab discover run --source git --query microsoft/qlib --live   -> 200, 4 leads; rerun idempotent
experiments/vibe/reproduce.sh, experiments/qlib/reproduce.sh            -> reproducible evidence packages (run by workers)
```

## 2026-10-05: milestone 3 (verification fixes, Windows hardening, data pilot, public rules)

### Model routing
| Worker | Model requested → verified (transcript `"model"`) | Task | Outcome |
|---|---|---|---|
| W-R | `sonnet` → `claude-sonnet-5-5` | Public EGX rules and Thndr fee research | Done. Every primary page fetch was blocked, so all rows are UNVERIFIED |
| W-M | `sonnet` → `claude-sonnet-5-5` | Mirror the data pilot from Drive | **Failed**: stopped by a safety-classifier false positive after 19 small files, and one base64 transcription was truncated. The lead downloaded the remaining files directly |
| W-P | `sonnet` → `claude-sonnet-5-5` | `staging/pilot.py` parsers, issues, coverage, CLI, 16 tests | Done. Lead review then found a renderer defect, fixed with a regression test |

The lead (Opus) did the work that changes verification semantics itself: the self-check verdict and kill-evidence
evaluator, the PowerShell scheduler library and its stub harness, the staging core (schema, calendar, admission policy),
pipeline integration, and the final review. No Opus worker was needed.

### Token usage (from transcripts via `scripts/usage_report.py`; output tokens are not recorded for workers; no dollar figures)
| Transcript | Model | Assistant msgs | Cache write | Cache read |
|---|---|---|---|---|
| W-R rules research | claude-sonnet-5-5 | 21 | 119,903 | 1,543,749 |
| W-M Drive mirror (failed) | claude-sonnet-5-5 | 22 | 289,985 | 2,984,266 |
| W-P pilot parsers | claude-sonnet-5-5 | 18 | 147,637 | 1,874,963 |

Harness notifications (a separate aggregate) reported W-P at 150,219 subagent tokens, 23 tool uses and 7.6 min, and W-R
at about 121,200 tokens with 52 tool uses. No paid service was activated and no spending limit changed.

### Lead review findings
- `render.py` reused `r` as the loop variable for research-only reasons, shadowing the report dict. Any real report with
  a research-only card crashed. The sample report exposed it; it is fixed, and the regression test fails on the old code.
- The coverage manifest's "best" freshness used the quote snapshot, whose session label is unverified. Per-series and
  dated-history `sessions_behind` were added, so CCAP and HRHO show the EGX history 2 sessions behind.
- The worker kept the first of 80 duplicate-session rows in one Kaggle dataset. The rows are counted as rejected; this is
  an accepted limitation for research-only staging.

### Verification (final, milestone 3)
```
git checkout fe3eb85 && uv sync --frozen --extra research
uv run egxlab selfcheck --work <empty dir>      -> verdict PASS, 8/8 required, none skipped
                                                   suite 363 passed; invariants 110 passed; kill/recover same run id, 1 report;
                                                   scheduled: first reused=false, rerun reused=true (same report)
                                                   (docs/evidence/selfcheck_linux_container_2026-10-05_m3.json)
uv run pytest -o addopts="" -q tests/unit/test_windows_scheduler_script.py   -> 8 passed (pwsh 7.4.6, stubbed ScheduledTasks)
uv run python scripts/real_sample/run_pilot_report.py data/pilot_raw/egx_data_pilot --out docs/evidence/pilot_real_report
                                                -> 5/5 ABSTAIN, 0/222 admitted, rerun reused (docs/evidence/pilot_real_report/)
```

## 2026-10-05: independent-review fixes (seven findings)

### Model routing
| Worker | Model requested → verified | Task | Assistant msgs | Cache write | Cache read |
|---|---|---|---|---|---|
| W-F rule engine | `opus` → `claude-opus-5-5` | RuleBook verification and scope, fee levels, refunds, reconciliation (accounting-critical) | 56 | 215,165 | 8,127,988 |
| W-V rule evidence | `sonnet` → `claude-sonnet-5-5` | Evidence collection (CANDIDATE only) and `rules confirm` | 13 | 105,484 | 925,414 |
| W-T scheduler | `sonnet` → `claude-sonnet-5-5` | New-invocation proof, delayed start, timeout stop | 10 | 102,699 | 680,807 |
| W-D downloader | `haiku` → `claude-haiku-4-5-20251001` | Only called the Drive download tool 5 times (no processing), so the large raw payloads did not enter the lead's context | 4 | 70,382 | 141,901 |

Harness notifications reported W-F at 219,293 subagent tokens (58 tool uses, 18.8 min), W-V at 107,691 (17, 5.3 min),
W-T at 104,676 (11, 4.9 min) and W-D at 70,679 (7, 0.4 min). The lead fixed findings 1, 5 and 7 itself and reviewed the
workers. No paid service was activated.

### Lead review findings on worker output
- The evidence verifier treated any transport without a declared origin as LIVE. It was inverted so only a REAL-origin
  transport is LIVE; covered by a regression test.
- The engine defaulted to equities when no context is passed. This was kept as the declared lab scope. Broker and plan
  were added as owner settings that default to unset (blocking), so they are never assumed.
- The stale "RuleBook ignores scope" note in the limit row was corrected.

### Verification (review fixes)
```
git checkout a66c26a && uv sync --frozen --extra research
targeted regression files (10)                   -> 114 passed
uv run egxlab selfcheck --work <empty dir>       -> PASS 8/8, none skipped; suite 435 passed; invariants 126 passed
                                                    (docs/evidence/selfcheck_linux_container_2026-10-05_review.json)
uv run python scripts/real_sample/run_pilot_report.py data/pilot_raw/egx_data_pilot --out docs/evidence/pilot_real_report
                                                 -> 5/5 ABSTAIN, 0/222 admitted, 11/11 raw payloads verified, 0 parse mismatches
```

## 2026-10-06: milestone 4 completion on the owner's Windows PC (lead: Claude Code desktop, Opus)

**Environment.** First session on the owner's own PC (Windows 11, 16 logical CPUs, RTX 3050 4 GB, Python 3.11.16, uv
0.12.13, pwsh 7 and Windows PowerShell 5.1). Fresh clone of `claude/egx-quant-lab-build-xrej1s` at `2ad2ee1` (the WIP
commit after `f97011c`); quick sanity tests passed (19). The owner's `egx_data_pilot` folder was read locally (46/46
files match `docs/evidence/pilot_mirror_manifest.json`), so no Drive download and no Haiku downloader were needed.

**Owner cost override.** `docs/handoff/review_m4/USER_COST_MODEL_OVERRIDE.md` supersedes the earlier fee requirements.

### Model routing (explicit `model` on every Agent call; spawn depth 1; exclusive files)
| Worker | Model | Task (exclusive files) | Subagent tokens | Tool uses | Duration |
|---|---|---|---|---|---|
| Lead | Opus | Item 1 wiring: `replay.py`, `pipeline.py`, `research/runner.py`, `portfolio/decide.py`, `report/render.py`, `test_fee_profiles.py`; review; Windows fixes; docs | n/a | n/a | n/a |
| M4-G broker-schedule gates | `opus` | `execution/rules.py` (review of WIP alias work + docstring), `tests/unit/test_fee_schedule_gates.py` | 146,464 | 20 | 4.4 min |
| M4-P Windows pilot | `sonnet` | `scripts/windows_pilot.ps1`, `tests/ps/*pilot*`, `tests/unit/test_windows_pilot_script.py` | 115,695 | 27 | 6.4 min |

### Lead review findings
- Gate worker: the WIP alias logic was correct; it flagged an existing expectation (`test_fee_schedule.py`: missing
  `risk_insurance`) and the IPF note in `config/market_rules_public.csv` as outdated by the alias. The lead fixed both.
- Pilot worker: the draft script had a syntax error that failed every scenario; `Get-FileHash` was unavailable under 5.1
  with pwsh 7's module path. Both fixed; tests added for 5.1 and for pwsh-7-only syntax.
- Lead, on the real pilot data: EGBE is USD-quoted, and the EGP owner profile cannot price it. That turned into a
  report-wide `COST_RULES_UNKNOWN`; it is now a per-security `FEES_NOT_MODELED` flag (regression test added).
- First Windows self-check (`a9ebacb`): FAIL on the test step only, from four portability defects (CRLF fixtures,
  clock-tick ties in discovery lead order, two tests assuming a strictly advancing clock, a symlink test needing
  privilege). Fixed in `6e49d29`; none touched fee logic.

### Commits
`aac752c` fee profile wired everywhere + gates tested; `a9ebacb` pilot runner finished + per-security fee flag;
`6e49d29` Windows portability; the docs/evidence commit follows.

### Verification
```
git clone -b claude/egx-quant-lab-build-xrej1s ...; uv sync --frozen --extra research
targeted regression files (16) at a9ebacb        -> 142 passed
uv run egxlab selfcheck --work <empty dir> at a9ebacb -> FAIL (tests: 8 failed / 471 passed; other 7 checks PASS)
full suite at 6e49d29                            -> 478 passed, 1 skipped (symlink privilege)
uv run egxlab selfcheck --work <empty dir> at 6e49d29 -> PASS 8/8, none skipped; suite 478 passed + 1 skipped;
                                                    invariants 137 passed (docs/evidence/selfcheck_windows_owner_pc_2026-10-06.json)
uv run python scripts/real_sample/run_pilot_report.py <owner egx_data_pilot> --out docs/evidence/pilot_real_report
                                                 -> 5/5 ABSTAIN, 0/222 admitted, no report-wide fee flag; EGBE FEES_NOT_MODELED
```
Not run: `windows_verify.ps1 -TestScheduler` and `windows_pilot.ps1` end-to-end (they register a Task Scheduler task;
left for the owner's run), live rule or calendar evidence collection. No paid service was used.

## 2026-10-06: Codex review items + controlled Windows pilot (lead: Claude Code desktop, Opus; no workers)

Review items, all done by the lead (small, coupled changes; no delegation needed):
1. Pilot timeout cleanup. The outer verifier deadline was 3 x TimeoutSec, shorter than the scheduler's own worst case, and a
   kill skipped the verifier's `finally`. Now: an ownership record is persisted before registration (task name, owner tag in
   the task Description, process marker); one cleanup is shared by the verifier and the pilot parent (stop task -> stop marked
   processes -> confirm stopped -> unregister -> confirm removed; FAIL with recovery otherwise); the outer deadline is
   6 x TimeoutSec + 300 s. Regressions: outer timeout after registration, unkillable leftover process, same-named foreign
   task, surviving children. A Windows PowerShell 5.1 harness hang was a test artifact (5.1 serializes Get-Content's provider
   metadata at -Depth 8); fixed in the harness. The field was renamed owner_token -> owner_tag (the bundle's no-credentials
   check).
2. Broker-schedule report check used the bare lab scope (dropped broker/plan); now uses settings-derived per-security
   contexts. The regression fails on the old code and passes on the new.
3. Handover rewritten for the current state; historical material moved to `docs/handoff/history/`.

Commits: `2a417e0` (items 1-3), then this evidence commit.

### Verification
```
focused regressions at 2a417e0: pwsh pilot + scheduler tests (pwsh 7 and 5.1) 40 passed; fee/pipeline/replay/runner 60 passed
powershell -ExecutionPolicy Bypass -File scripts/windows_pilot.ps1 -PilotDir <owner egx_data_pilot>      (once, clean tree)
  -> pilot verdict PASS, exit 0; verify PASS (self-check 8/8: 486 passed + 1 skipped, 139 invariants);
     scheduler PASS (real temporary task, 2 new invocations, exit 0, report verified, rerun idempotent);
     scheduler_cleanup PASS (removed, execution confirmed stopped; parent re-check: no task, no process);
     pilot_report 5/5 ABSTAIN, 0/222 admitted; rule_evidence SKIPPED (not requested)
  scheduled tasks: 212 before, the same 212 after, no EGXQuantLab task left; no actual data home created
  (docs/evidence/windows_pilot_owner_pc_2026-10-06.json; bundle zip sha256 recorded there)
```
The first launch attempt never started (a shell path-escaping error in the launch command: "-File argument does not exist");
nothing was registered, so the run above is the single pilot run. No additional full self-check was run outside the pilot.

## 2026-10-06: milestone 5, research collector integration (lead: Claude Code desktop, Opus)

**Inputs.**
- The owner's collector package `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1`: handoff, README, RESULTS,
  verification files and 40 offline checks.
- The pilot was not repeated.

### Model routing (explicit model on every Agent call; spawn depth 1; exclusive files)

| Worker | Model | Task | Subagent tokens | Tool uses | Duration |
|---|---|---|---|---|---|
| Lead | Opus | Adapter, matrix, basis and date-label analysis, research profile, review fixes, docs | n/a | n/a | n/a |
| M5-E official evidence | `sonnet` | `config/market_rules_checks.json`, `docs/research/official_evidence_2026-10-06.md`, `docs/research/source_use_evidence_2026-10-06.md` | 174,145 | 61 | 6.7 min |
| M5-R independent review | `opus` (read-only) | Review of `eba5cb6` for financial-integrity and look-ahead defects | 144,844 | 23 | 5.3 min |

### Findings and decisions
- **Archives.** The collector's three archives are byte-identical to the pilot's Kaggle zips, so they were not re-staged.
- **EGX history basis.** EGX closes are as-traded: 5/5 provider-reported bonus/split events show the ex-date drop under a
  discriminating test.
- **Yahoo basis.** Yahoo close is split-adjusted only in short windows before events. Yahoo labels every `.CA` name
  MUTUALFUND, and reports CFGH in USD.
- **Kaggle.** `mahmoudalrefaey` states Yahoo as its source, so it is not independent of Yahoo.
- **Snapshot labels.** `lastTradeDate` lags: the 06:53 Cairo snapshot of 6 Oct holds the 5 Oct session for 9 instruments. These
  are recorded, not shifted.
- **Official pages unreachable.** `www.egx.com.eg` resets TCP connections from this PC, and `beta.egx.com.eg` returned a WAF
  page to a robots.txt probe. No rule or calendar date was confirmed.
- **Review fixes.** The review found that my first event test was not discriminating, and that RAW was applied too broadly.
  Both were fixed before docs and evidence were written. Close-only research fell from 13 to 8 securities as a result.

### Verification
```
uv run pytest -o addopts="" -q                       -> 497 passed, 1 skipped (symlink privilege)
uv run egxlab --mode real --home data/research_home_v5 staging import-pilot --pilot-dir <owner egx_data_pilot> --register-securities
uv run egxlab --mode real --home data/research_home_v5 staging import-collection --collector-root <collector>/data   -> 34 captures, 245 series; re-run: 0 inserted, 0 issues
uv run egxlab --mode real --home data/research_home_v5 staging matrix ...        -> 222 captured; 8 close-only research; 0 OHLC; 0 execution; 0 recommendation
uv run egxlab --mode real --home data/research_home_v5 daily                     -> 222/222 ABSTAIN with itemised reasons (docs/evidence/collection_e2e_2026-10-06.json)
```

### Collector run
The collector's first scheduled run (20:30 Cairo, 6 Oct) is recorded below once observed.

### 2026-10-06: second external review (Codex) of `1458296`
The review folder `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_20261006` reproduced five failures. All five
are now fixed, with regressions (section 13 of `docs/research/collection_integration_2026-10-06.md`). The fixes were made by the
lead, with no workers.

| # | Failure | Fix |
|---|---|---|
| 1 | Research quarantine bypassed | Research gating is now fail-closed on any applicable BLOCKING issue |
| 2 | A revised determination could not refresh its series | Derivation inputs are in the series identity; migration 003 adds the append-only `staged_series_selection` table |
| 3 | A derived CSV was not verified against its raw payload | Independent raw re-parse and reconciliation; BLOCKING `RAW_PARSE_MISMATCH` |
| 4 | Implausible event fits were accepted | Two-hypothesis residual bounds, with gap and overlap handling, labelled heuristic; the determination is narrowed to event-specific evidence (v2026-10-06.3) and no series is staged RAW |
| 5 | A censored drawdown concealed a price drop | Masked moves are kept and listed; full-period metrics are withheld; segment statistics are labelled |

**Effect on eligibility.** Close-only research went from 8 to 3 securities (COMI, INFI, ARAB). Execution and recommendation stay
at 0.

**Real data.**
- 23/23 history captures reconcile with the app's re-parse.
- 5/5 events are DROP_SEEN, with as-traded residual z 0.17–1.9 against continuous z 6.6–99.

**Reviewer's audit.** The reviewer's own audit script was rerun against the fixed code, on a copy writing to scratch:
- items 1 and 3–5 now come out as intended;
- item 2's script reads the first matching series rather than the current derivative, which the regression covers.

### 2026-10-06: third external review (Codex) of `af99da3`
The review folder `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\collector_review_af99da3` (README, findings.json, review.py)
confirmed four earlier fixes and found four more problems plus a handoff contradiction. All are fixed by the lead (no workers),
with regressions (section 14 of `docs/research/collection_integration_2026-10-06.md`).

| # | Finding | Fix |
|---|---|---|
| 1 | Reconciliation was one-directional and close-only: deleted rows, invented OHLC and erased volumes passed | `egxlab-reparse/2` + `expected_from_raw` + two-way `reconcile` with strict null semantics and per-format supported fields |
| 2 | Capture-level quarantine ignored when rows said PARSED | `quality_state`; BLOCKING `COLLECTOR_QUARANTINE` (capture or row level, both sources), `QUALITY_INCONSISTENT`, `QUALITY_STATE_UNRECOGNISED` |
| 3 | Quality and calendar revisions kept the same series id | Derivation hashes every effective input (incl. `EgxCalendar.fingerprint`, full determination, provenance, quality, collector events); `StagedSeriesConflict` on an existing id with different content; occurrences in append-only `staged_series_occurrence` (migration 004); adapter `collection-adapter/3` |
| 4 | Profile segments spanned gaps, annualised them as daily, and dropped the anchor close | Dated returns (anchor, end, sessions), segments only over one-session returns, flagged unresolved gaps, provisional calendar, time-scaled censored volatility, missing volume ≠ 0, close × volume labelled a proxy |
| 5 | Handoff said "basis as-traded" and "label lag explained" | Replaced by event-specific consistency (price basis UNKNOWN) and PROVISIONAL label inference; stale counts and identity text fixed |

**Effect on eligibility.** None. Close-only research stays 3 (COMI, INFI, ARAB); OHLC, execution and recommendation stay 0;
222/222 ABSTAIN. All 23 real history captures reconcile two-way (0 omitted, 0 unexpected, no unsupported fields; 124 Yahoo
records rejected for no close, as the raw records show).

**Corrected profile (research home v7).** The longest daily segments are now 61-108 returns (COMI 2024-10-07..2024-12-31, ARAB
2025-10-12..2026-03-16, INFI 2025-10-12..2026-02-17), not 250-575 "sessions". Each series has 33-34 route-wide unresolved gaps.
History bars exist on 17 Jun, 30 Jun and 26 Aug 2026 (aggregator holidays) while the following Thursday is missing each time:
consistent with holidays moved to Thursday. This is calendar evidence only; the calendar file is unchanged.

**Reviewer's script.** `review.py` was rerun on a copy writing to scratch. Every counterexample now comes out as intended: the
edited, deleted, invented-OHLC and erased-volume cases give MISMATCH and NOT_SUITABLE; capture-only quarantine is blocked; the
quality and calendar revisions get new ids; the gapped profile is split.

### Verification
```
uv run pytest -o addopts="" -q tests/unit/test_collection_adapter.py tests/unit/test_staging_pilot.py tests/unit/test_staging_core.py tests/unit/test_admission_evidence.py   -> 71 passed
uv run pytest -q                                     -> 519 passed, 1 skipped (symlink privilege)
uv run egxlab --mode real --home data/research_home_v7 staging import-pilot --pilot-dir <owner egx_data_pilot> --register-securities   -> 222 registered
uv run egxlab --mode real --home data/research_home_v7 staging import-collection --collector-root <collector>/data --pilot-dir <pilot>  -> 34 captures, 245 series, 255 issues
uv run egxlab --mode real --home data/research_home_v7 staging matrix ...          -> 222 captured; 3 close-only research; 0 OHLC; 0 execution; 0 recommendation
uv run python scripts/research/close_only_profile.py --home data/research_home_v7 ...   -> 3 series profiled
uv run egxlab --mode real --home data/research_home_v7 daily                       -> 222/222 ABSTAIN (docs/evidence/collection_e2e_2026-10-06.json, schema /3)
```

### Collector run
At 16:09 UTC the collector task `EGX-Research-Collector-v1` was Ready and had not yet run (LastTaskResult 267011, next run 20:30
Cairo, 0 missed); only the manual run folder `20261006T040431901Z` exists. Schedule, request budgets and cooldowns were not
touched.

## 2026-10-06 evening: the collector's first scheduled run and 6 October session evidence (lead: Claude Code desktop, Opus; no workers)

**Inputs.**
- The collector's state directory, read only.
- The pilot package, for the re-import.
- Nothing in the collector (task, schedule, budgets, data) was changed, and the app made no network request.

### Collector run
At 19:43 Cairo the task was Ready, with its next run at 20:30 and 0 missed. It fired at 20:30 (run `20261006T173002036Z`, 29 s).

| Step | Exit | Result |
|---|---|---|
| egx-market-observation (evening) | 0 | HTTP 200, capture `20261006T173002382026Z_35`, 5 pages, 221 rows; EGX 25/25 calls for the Cairo day |
| yahoo-history | 0 | 10 backfills: 8 captured and quarantined (`instrument_type_mismatch`), 2 HTTP 404 (KORA, GGRN); Yahoo 25/25 |
| egx-history | 0 | 0 attempted (EGX day cap reached) |
| public-document-sample | 1 | CIB source cooldown until 2026-10-07 03:48 UTC, from an earlier denial; no new 401/403/429 |
| status, collection-report | 0 | |

Afterwards the task read Ready, LastRunTime 2026-10-06 20:30, LastTaskResult 1 (from the document step), next run 2026-10-07
20:30, 0 missed.

### Session evidence (PROVISIONAL)
New `scripts/research/snapshot_session_evidence.py`, written test-first:
- 6 tests failed before the script existed and passed after.
- Three mutations (no chain check, no raw hash check, no publication guard) were each caught by one test.

What it does:
- It reads both snapshots from re-hashed raw pages and cross-checks rows.csv in both directions.
- It classifies each ISIN and gives a verdict that is always PROVISIONAL.
- The full result stays in `data/research_out/`; only counts and ISINs are committed.

**Dry run on real data.** The probe compared with itself verified 5/5 pages and 0 CSV differences, and gave NOT_APPLICABLE as
designed.

**6 October result.**
- **Verdict:** MIXED. 220 instruments are ADVANCED_TO_DAY (written 2026-10-06 15:34, prevClose = the probe's close, traded).
  1 is ADVANCED_CHAIN_BREAK (EGX30ETF) and 1 is MISSING_AFTER (EGSA, US$).
- **Freshness:** 0/220 repeat the probe's volume.
- **Raw pages and CSV:** 5/5 pages MATCH in each snapshot, with 0 CSV differences in each.
- **Labels:** every evening row is labelled 5 Oct and written 6 Oct.
- **Reading:** consistent with 6 Oct being a trading session on this route. It is not an exchange notice, and the calendar file
  is unchanged.

**Yahoo cross-check (inline, adapter `reparse_raw`).** For 8/8 evening Yahoo histories, Yahoo's 5 Oct close and volume equal the
probe's quote labelled 4 Oct, and Yahoo's 4 Oct close equals its prevClose. This corroborates the earlier label inference, which
stays PROVISIONAL. Yahoo's 6 Oct record has no values yet, so it is not counted.

### Re-import (new home `data/research_home_v8`; v1-v7 kept)
- **Figures:** eligibility is unchanged.
- **Blocking reasons moved for 29 cards:**
  - 28 now use the evening quote (`SESSION_LABEL_UNVERIFIED@2026-10-05`, 1 session behind, down from 2). EGX30ETF is one of
    them.
  - LUTS now uses a newly captured Yahoo history, which is quarantined. It still abstains.
- **Evidence generator:** the counts-only evidence was regenerated with the same recipe as the v7 file. That recipe is now a
  scratch generator, verified to reproduce `docs/evidence/collection_e2e_2026-10-06.json` exactly from home v7 before it was
  used on v8.

### Verification
```
uv run pytest -o addopts="" -q tests/unit/test_snapshot_session_evidence.py      -> 6 failed (no script), then 6 passed
uv run pytest -q                                                                  -> 525 passed, 1 skipped (symlink privilege)
uv run python scripts/research/snapshot_session_evidence.py --collector-root <collector>/data --before 20261006T035350357771Z_10 --after 20261006T173002382026Z_35 --day 2026-10-06 ...   -> MIXED (PROVISIONAL); 220 / 1 / 1; csv 0/0
uv run egxlab --mode real --home data/research_home_v8 staging import-pilot --pilot-dir <pilot> --register-securities      -> 222 registered, 11/11 raw OK
uv run egxlab --mode real --home data/research_home_v8 staging import-collection --collector-root <collector>/data --pilot-dir <pilot>   -> 45 captures, 474 series, 500 issues; rerun 0 inserted, 0 issues
uv run egxlab --mode real --home data/research_home_v8 staging matrix ...         -> 222 captured; 3 close-only research; 0 OHLC; 0 execution; 0 recommendation
uv run python scripts/research/close_only_profile.py --home data/research_home_v8 ...   -> 3 series profiled (identical to v7)
uv run egxlab --mode real --home data/research_home_v8 daily                      -> 222/222 ABSTAIN (docs/evidence/collection_e2e_2026-10-06_evening.json)
```

## 2026-10-06 evening: review fixes for 41f5784 and 00b2dd3 (lead: Claude Code desktop, Opus; no workers)

**Inputs.**
- `collector_review_41f5784` (`README.md`, `calendar_edge.py`).
- `collector_review_00b2dd3` (`README.md`, `snapshot_edges.py`).
- The calendar-profile correction requested by the first review was never submitted before the session switch. It was
  implemented here from the review; the tree was clean at `00b2dd3`.

**Changes (small, coupled; no delegation):**
1. **Profile (`close_only_profile.py`).**
   - Both endpoints are checked before a return is DAILY. OFF_CALENDAR applies to any off-calendar endpoint, even when one
     counted session is spanned. CALENDAR_UNCERTAIN applies to any uncertain endpoint or spanned day.
   - Masks are a separate flag, and calendar classes partition all returns. `calendar_flags` and `calendar_uncertain_returns`
     are new columns.
   - Calendar-flagged returns stay out of segments and every annualisation; the observations are kept.
   - `calendar_status(cal, first, last)` is derived from the verification, the coverage of the period and its uncertain dates.
2. **Session evidence (`snapshot_session_evidence.py`, schema `/2`).**
   - **Prerequisites:** a chronology claim needs valid writeTimes, a price chain needs a finite positive close and previous
     close, and an activity claim needs a trade count. Without them the class is INSUFFICIENT_EVIDENCE.
   - **New classes:** METADATA_ONLY for a timestamp or label refresh. ADVANCED_ACTIVITY_UNCHANGED for a rolled reference with
     every activity number repeated. `changed_fields` is recorded per instrument.
   - **Verdict:** it answers session activity only. Anomalies are listed in `not_counted_as_fresh_activity`.
   - **Absence:** ABSENT_BEFORE / ABSENT_AFTER of an observed source set (`source_set.completeness` UNVERIFIED), never a
     delisting.
3. **Documentation.** The collection refresh gap and a bounded refresh phase are documented as a proposal for the owner (integration
   doc section 16). The collector's task, data, limits and cooldowns are unchanged, and no session waited for a run.

**Tests (written first, then made to pass).**
- 3 profile regressions and 2 new snapshot regressions; the existing snapshot tests were updated to the new vocabulary.
- Mutation checks each turned at least one test red:
  - profile: no endpoint check; no uncertain flag; masked returns allowed in segments. The last one was not caught at first, so
    an assertion was added.
  - snapshot: no positive-price guard; no timestamp guard; no metadata-only rule; no activity-change rule; anomalies refuting
    activity.

**Reproducers.** Both were rerun on scratch copies:
- `calendar_edge.py`: OFF_CALENDAR, OFF_CALENDAR, DAILY, with nothing annualised and VERIFIED status for the hypothetical
  calendar.
- `snapshot_edges.py`: INSUFFICIENT_EVIDENCE, INSUFFICIENT_EVIDENCE, METADATA_ONLY.

**Regenerated against v8 (no new home; no new evidence; earlier outputs kept).**
- **Profile:** `data/research_out/close_only_profile_v8_calendar.*`.
  - 6 off-calendar returns per series, up from 3. 30 Jun → 1 Jul was DAILY.
  - Segments unchanged. Censored volatility +0.1–0.2 points.
  - INFI daily +2: 3 masked DAILY returns now keep their class, less 1.
- **6 Oct snapshot evidence:** `docs/evidence/session_evidence_2026-10-06_v2.json`. FRESH_ACTIVITY_OBSERVED, 220 of 221
  compared, each with at least 3 changed activity fields. 1 chain break and 1 absent are listed apart. The `/1` file is kept.
- **Eligibility, abstention and fees are unchanged:** 3 close-only research, 0 OHLC, 0 execution, 0 recommendation,
  222/222 ABSTAIN, EGP 2 modeled fee.

### Verification
```
uv run pytest -o addopts="" -q tests/unit/test_collection_adapter.py -k profile        -> 3 failed (feature missing), then 6 passed
uv run pytest -o addopts="" -q tests/unit/test_snapshot_session_evidence.py            -> 5 failed (old behaviour), then 8 passed
uv run pytest -o addopts="" -q <adapter, snapshot, staging core, admission, staging pilot>   -> 82 passed
uv run pytest -o addopts="" -q                                                         -> 530 passed, 1 skipped (symlink privilege)
uv run python scripts/research/close_only_profile.py --home data/research_home_v8 --out-csv data/research_out/close_only_profile_v8_calendar.csv ...   -> 3 series profiled
uv run python scripts/research/snapshot_session_evidence.py ... --out-summary-json docs/evidence/session_evidence_2026-10-06_v2.json   -> FRESH_ACTIVITY_OBSERVED (PROVISIONAL); 220 of 221
```
Software verification only: none of this is investment validation (part B stays NOT VALIDATED).

## 2026-10-06 evening: review fixes for 99f5183 (lead: Claude Code desktop, Opus; no workers)

**Input.** `collector_review_99f5183` (`README.md`, `review_edges.py`, `findings.json`), read only.
- **Confirmed by the reviewer:** 44 focused tests passed, and a read-only real replay gave 220 of 221.
- **Remaining findings, both reproduced:**
  - fresh activity from missing, negative, malformed or fractional values;
  - a writer time after the page observation was accepted.

**Changes (`snapshot_session_evidence.py`, schema `/3`; bounded patch, no delegation):**
1. **Numerical domains.**
   - Domains: prices finite and positive; volume and trades integral and at least 0; value at least 0.
   - Each instrument keeps the raw `changed_fields` and adds `activity_changes` (changes between two valid values) and
     `invalid_values`.
   - Fresh activity needs a valid later trade count and at least one qualifying change; otherwise INSUFFICIENT_EVIDENCE.
   - Repeated valid values never block a claim, and a valid change still counts when another field turns invalid.
2. **Chronology.**
   - The full writer timestamp is kept and compared with the observation time of the record's own raw page (the capture's first
     request as a stricter fallback).
   - The timezone is recorded as an ASSUMED Cairo local time in a `chronology` block, with no clock tolerance. The minute
     resolution of writeTime makes a same-minute observation unverifiable.
   - CHRONOLOGY_CONTRADICTED or unverifiable chronology withholds the claim with a reason.

**Tests.** 2 regressions were written first and failed exactly as the reviewer reproduced (ADVANCED_TO_DAY):
- domains: the four numeric cases, the genuine-change control and a mixed valid/invalid case;
- chronology: a future writer time on the later page and on the earlier page, and a same-minute observation.

Mutation checks each turned a test red: no domain check, no integral counts, no contradiction check, no same-minute rule.
`review_edges.py` rerun on a scratch copy:
- the four numeric cases give INSUFFICIENT_EVIDENCE;
- the future writer gives CHRONOLOGY_CONTRADICTED;
- the control stays ADVANCED_TO_DAY / FRESH_ACTIVITY_OBSERVED;
- `counts_match_saved` reads False only because of the new class key; the shared counts are equal.

**Real replay (no new evidence, no new home; `/1` and `/2` kept).** `docs/evidence/session_evidence_2026-10-06_v3.json`:
- **Counts do not change:** 220 of 221, with identical ISINs in every class.
- **Values:** 0 invalid values; each of the 220 has at least 3 qualifying activity changes.
- **Chronology:** CHRONOLOGY_CONTRADICTED 0. All writer times precede their pages: 5 Oct 15:35 against 6 Oct 06:53, and 6 Oct
  15:34 against 20:30.

**Unchanged:** calendar confirmation, admission restrictions, the EGP 2 owner fee model, 222/222 ABSTAIN, and the collector with
its scheduled task. No session waited for a run. The bounded history refresh is recorded as the next, separate collection task
(handoff item 6).

### Verification
```
uv run pytest -o addopts="" -q tests/unit/test_snapshot_session_evidence.py       -> 2 failed (reproduced), then 10 passed
uv run pytest -o addopts="" -q <snapshot, adapter, staging core, admission, staging pilot>   -> 84 passed
uv run pytest -o addopts="" -q                                                     -> 532 passed, 1 skipped (symlink privilege)
uv run python scripts/research/snapshot_session_evidence.py ... --out-summary-json docs/evidence/session_evidence_2026-10-06_v3.json   -> FRESH_ACTIVITY_OBSERVED (PROVISIONAL); 220 of 221 (unchanged)
```
Software verification only; investment validation (part B) remains NOT VALIDATED.

## 2026-10-06 late evening: bounded history refresh in the collector (lead: Claude Code desktop, Opus; no workers)

**Context.**
- Codex verified the `/3` diagnostic: 46 focused tests passed, all five counterexamples were resolved, and the v3 replay matched.
- The owner asked for the handoff item 6 refresh in the collector package `egx_collection_v1`.
- WorkBuddy/DeepSeek was working at the same time on a separate data-expansion task. A read-only process listing showed
  `collect.py reparse` running in WorkBuddy's own `egx` Python environment; this collector has no `reparse` command. Its folder
  and processes were not touched, no collector instance was started, and no live request was made.

**Reviewed before applying.** The documented `--force` command re-runs each name's backfill task:
- a repeated run on the same Cairo day re-downloads up to the 2-attempt limit;
- it overwrites the backfill task's record;
- it records no skips.

A dedicated `--refresh` mode was built instead.

**Changes (collector package; recoverable copy and hashes in `backups/20261006T184656Z_pre_history_refresh/`).**
- **`collect.py`** (`ae796eec…`, was `49f7e798…`):
  - `HISTORY_WINDOW_DAYS` (the refresh uses the full 1095-day window);
  - a `refresh` provenance block;
  - `Collector.full_capture` and `Collector.refresh`: one task per name and Cairo day, no request if already captured today,
    reuse of a same-day full capture, pre-checks for cooldown and the shared cap with recorded skips, a retry limit, and a stop
    after 401/403/429;
  - the `--refresh` CLI flag with validation.
- **`Run-Collection.ps1`** (`63f25e74…`, was `0e82bec6…`): `-RefreshSymbols` (default COMI.CA, INFI.CA, ARAB.CA; at most 5;
  validated; `@()` disables it) and the step `egx-history-refresh` after the observation, before the backfills.
- **Tests and documentation:** `test_collection.py`, `test_launcher.py`, `README.md`, `CLAUDE_HANDOFF.md`.
- **Unchanged:** `data/` (timestamps and `manifest.sqlite` identical) and the scheduled task (read back: Ready, daily 20:30 from
  6 Oct to 4 Nov, same arguments and principal).

**Tests (written first, then made to pass).**
- **Collector:** 40/40 at baseline. The 6 refresh tests failed (no `refresh`), and the dry-run order and child-count tests failed
  (no step). Afterwards 47/47 (`verification/offline_tests_20261006_history_refresh.txt`).
- **Mutations:** same-day idempotence, same-day reuse, the full window, the cap pre-check, the cooldown pre-check and the stop
  after a denial each turned a test red.
- **Launcher parameter:** checked under PowerShell 7 and 5.1 (an empty list drops the step, one name, an invalid name rejected).
- **App:** the regression test for a refresh capture passed on existing behaviour. A mutation that ignores non-backfill kinds
  fails it.

**Read-only state.** The collector manifest shows EGX 25/25 and Yahoo 25/25 calls used for Cairo day 6 Oct. A dry run against the
real data root shows the 7-step plan with the refresh, and no run folder was created.

**Awaits the scheduled run** (7 Oct 20:30; do not wait or poll):
- the first real refresh (3 EGX calls; the collector's total would be 18/25) *[corrected in the next entry: up to three
  requests, none guaranteed]*;
- then reading its run, checking 5 and 6 Oct in the refreshed histories, and re-importing into a new research home.

**Source overlap.** WorkBuddy/DeepSeek's EGX requests are outside this collector's accounting, so live validation was not safe
and was not attempted. Holding the refresh is a one-line launcher default (`-RefreshSymbols @()`). *[Corrected in the next
entry: DeepSeek's `reparse` is offline, and an empty refresh list does not pause EGX collection.]*

### Verification
```
collector (bundled runtime): python -m unittest test_collection test_launcher        -> 40 OK before; 47 OK after
uv run pytest -o addopts="" -q tests/unit/test_collection_adapter.py -k refresh_capture   -> 1 passed (mutation: fails)
uv run pytest -o addopts="" -q <adapter, snapshot, staging core, admission, staging pilot>   -> 85 passed
uv run pytest -o addopts="" -q                                                     -> 533 passed, 1 skipped (symlink privilege)
Run-Collection.ps1 -BatchSize 10 -SnapshotPhase Evening -DryRun (real data root)   -> 7 steps incl. egx-history-refresh; no run folder
```
Calendar confirmation, admission restrictions, the EGP 2 owner fee model and 222/222 ABSTAIN are unchanged. Software
verification only; investment validation (part B) remains NOT VALIDATED.

## 2026-10-06 late evening: documentation corrections from the review of da60e98 (lead: Claude Code desktop, Opus; no workers)

**Input.** `collector_review_da60e98/README.md`, read only.
- **Reviewer confirmed:** 47/47 collector checks and the focused app tests pass, and all six backup and six post-change hashes
  match.
- **Verdict:** the refresh is ready for its first scheduled operational check.
- **Three documentation findings, all corrected:**
  1. **DeepSeek's `reparse` is offline.** It reads saved raw artifacts, and its EGX source is disabled in its
     `config/sources.json`, as the reviewer inspected. My inference from the process name, that it sends EGX traffic, was wrong
     and is withdrawn. It is no reason to hold the refresh. Future live Yahoo collection by that package still needs
     shared-provider accounting, which is a finding of its own audit. The package is not integrated.
  2. **The scheduled refresh is conditional.** A run makes up to three named refresh requests, subject to same-day reuse,
     available quota, cooldowns, failures and the scheduler executing. Three successful captures are not guaranteed, and 18 EGX
     calls is a maximum under stated assumptions.
  3. **An empty `-RefreshSymbols` disables only the refresh.** The snapshot and EGX backfill steps still call EGX, so it is not a
     shared-provider budget.

**Where the corrections were made:**
- **Integration doc section 18:** corrected in place, with labelled corrections and the next checkpoint.
- **READINESS collector row:** corrected. My previous patches had also broken that table: the collector and session-evidence
  rows held bullet lines. Both rows are now single table lines (27 rows, 3 cells each).
- **Continuation handoff:** the status line, item 2 and item 6.
- **This log:** the earlier entry's two statements are marked as corrected.
- **Collector `README.md` and `CLAUDE_HANDOFF.md`:**
  - Recoverable copies of the reviewed versions are in `backups/20261006T192215Z_pre_doc_correction/` (their hashes match the
    reviewed `POST_CHANGE_SHA256SUMS.txt`).
  - New hashes: README `7f4c5b64…`, handoff `46af9bcd…`.
  - The collector code and tests still match the reviewed hashes.

**Next checkpoint.** Do this only after a scheduled run has a completed `run.json`; do not wait or poll.
1. Inspect the refresh outcomes, request counts, cooldowns and provenance.
2. Check whether the successful refreshed histories contain 5 and 6 Oct for COMI, INFI and ARAB, without forcing them or changing
   dates.
3. Import accepted captures into a new research home (v9) under the existing gates and compare with v8.

**Unchanged:** the scheduled task, the refresh implementation, collector data, research-only restrictions, calendar confirmation,
the EGP 2 owner fee model and 222/222 ABSTAIN. No live request was made.

### Verification
```
collector (bundled runtime, -B): python -m unittest test_collection test_launcher         -> 47 OK (code unchanged; hashes match)
uv run pytest -o addopts="" -q -p no:cacheprovider tests/unit/test_collection_adapter.py tests/unit/test_snapshot_session_evidence.py   -> 47 passed
```
Documentation-only change to the app: the full suite was not rerun (last: 533 passed, 1 skipped at da60e98). Software
verification only; investment validation (part B) remains NOT VALIDATED.

## 2026-10-07: dashboard redesign for a non-specialist owner (lead: Claude Code desktop, Opus; 2 bounded workers)

**Scope.** Improve the existing Streamlit/Plotly dashboard (no framework migration):
- reuse the report contracts and `ui/actions.py`;
- make no change to the collector, its schedules, `egx_data_expansion` or real holdings;
- trigger no downloads.

**Design inputs.** The `dataviz` skill set the palette (series blue, reserved status colours, labels and icons with every
status) and the chart rules. The built-in browser skill guided verification. Figma and the other design connectors need
authorisation and were not needed.

### Workers (explicit model; spawn depth 1; exclusive files)

| Worker | Model | Task | Result |
|---|---|---|---|
| Plain-language translator | `sonnet` | `src/egxlab/ui/plain.py`, `tests/unit/test_ui_plain.py`: actions, risk, track record, blocker splitting, reason and flag sentences, gate and metric explanations, all read against the real code | 71 tests passed; unmapped rare codes fall back to cleaned original text |
| Independent review | `sonnet` (read-only) | Review of the new UI against the integrity rules (no fabrication, forecast wording, forms and idempotency, robustness, controls, accessibility) | see the review section below |

### What changed (lead)

- **`ui/app.py`:**
  - five pages: Overview, Stock details, Portfolio, Research, Data & system;
  - a sidebar report-date picker for all pages, plus a profile picker only when stored reports differ in profile;
  - deep links (`?page=…&stock=…`);
  - a per-page error boundary.
- **New modules:** `ui/views/*.py` (pages), `ui/components.py` (banner, pills with icon + text, tiles, empty states,
  navigation) and `ui/theme.py` (palette and CSS).
- **`ui/helpers.py`:** new pure helpers that read stored values only.
- **`ui/charts.py`:** the forecast range in plain wording with selective direct labels, and a stored-equity history chart.
- **Theme:** `.streamlit/config.toml` sets a per-mode blue accent, so the viewer keeps their light/dark preference.
  `egxlab dashboard` runs from the repository root so it applies.
- **Integrity kept:**
  - Report values are shown as stored.
  - Abstentions and unsupported quantiles are shown as unavailable.
  - Recording forms call the same actions with the same per-form submission ids, under a "Recording is not ordering" notice.
  - Risk profiles are read-only.
  - Demo and real banners appear on every page.

### Verification

All after the review fixes below:

```
uv run pytest -o addopts="" -q tests/unit/test_ui_*.py      -> 106 passed (plain 71 + helpers + app 14)
uv run pytest -o addopts="" -q                               -> 617 passed, 1 skipped (5 min 18 s)
headless Edge (DevTools protocol), isolated demo home and a copy of research home v8:
  every page at 1440 px and 390 px (light), Stock details in dark; search 'Gamma' 8 -> 1, cleared -> 8;
  filter 'No recommendation' -> 1; trade form with quantity 'abc' -> "Not recorded: 'abc' is not a number" (nothing written)
screenshots: docs/screenshots/ui_*.png (12 files, ~1.2 MB, recaptured from the final code); the five old dashboard_*.png
  (previous UI) removed
```

### Independent review (sonnet, read-only) and outcome

Fixed in this milestone:
- **Forms and approval:**
  - Each recording form now empties after a successful record and takes a new submission id; its caption was corrected.
  - The approval form is hidden once a packet has an active approval ("Approved by … on …").
- **Forecasts:**
  - An abstained security with stored forecasts now carries a warning ("stored but unverified").
  - The range caption matches what is shown (90%, 50% or median only).
  - The track record is scoped: "Across all followed securities, for the 20-session horizon only". A security without a
    main-horizon forecast is "Not rated", and missing coverage reads "an unknown share".
- **Fees and texts:**
  - Fee captions use the stored `cost_model.label` instead of a hard-coded sentence.
  - Overview opportunities show the first plain reason for non-BUY actions.
  - `proposed_qty_change` "0" is no longer shown as a change.
  - The FEES_NOT_MODELED sentence no longer claims a single cause.
- **Safety and robustness:**
  - News facts, Arabic names and links are HTML-escaped, with `dir=auto` and plaintext bidi.
  - A warning appears when an older report is selected, and "(latest)" is judged within the selected profile.
  - The error boundary logs the exception and no longer claims "nothing was changed".
  - The server is bound to 127.0.0.1 in `.streamlit/config.toml`.
- **History and portfolio:**
  - The equity history has one point per session (newest issue).
  - Cancelled ledger entries read "Cancelled by a correction".
  - Suggested changes list only target ≠ current.
- **Wording and contrast:**
  - The risk-profile wording is corrected, source labels read Usable / Not yet verified / Blocked, and the blocked-list
    title is clearer.
  - Secondary text uses inherited colour at reduced opacity for contrast in both themes.

Not fixed (recorded in `docs/DASHBOARD.md` → "Interface follow-ups"):
- **Startup:**
  - The report list and sidebar run outside the error boundary.
  - `egxlab dashboard` does not forward `--config`, and a relative `EGXLAB_CONFIG` resolves against the repository folder.
- **Charts:** wedge shading, a bar-index x axis and the median-only title.
- **Speed:** no caching of the report list or freshness table.
- **Labels:**
  - Arabic-only names are blank in some tables.
  - Per-horizon abstain reasons are shown as raw codes.
  - Correction picker labels are internal.
  - The horizon control can be deselected.
- **Counts:** abstentions are counted against the universe; the latest backup is chosen by name.
- **Streamlit floor:** raising it to `>=1.52` needed an offline relock that also rewrote numpy markers, so `pyproject.toml`
  and `uv.lock` were reverted unchanged (1.65.0 locked and tested).

Found and fixed during browser checks:
- a global font rule hid Material icons;
- portfolio tile values were truncated;
- "None" showed in tables;
- a custom accent forced the light theme;
- the chart toolbar overlapped the title on phones.

A latent issue was noted, not changed: `Store.open_readonly` fails on home paths longer than 260 characters (Windows `\?\` prefix).
Software verification only; investment validation (part B) remains NOT VALIDATED.

## 2026-10-07: evidence-linked research memory and a bounded exploratory loop (lead: Claude Code desktop, Opus; 2 bounded workers)

**Scope.** The owner asked for an explicit exploratory research mode. The lab should:
- remember experiments;
- retrieve permitted evidence;
- propose, test and critique;
- keep the complete record;
- keep final evaluation separate.

"Self-improvement" is treated as a hypothesis, not a claim. Design and claims are in
`docs/decisions/DR-007-research-memory-and-loop.md`. The collectors, the scheduled task and the DeepSeek package were
not touched.

**Capabilities inspected.**
- **Skills:** `superpowers:test-driven-development` and `verification-before-completion` were applied (failing runner
  tests first; mutation checks); `dataviz` was not needed (no new chart).
- **Plugins and connectors:** design and engineering plugins need authorisation and were not needed. No vector database
  or new dependency.

### Workers (explicit model; spawn depth 1; exclusive files)

| Worker | Model | Task | Result |
|---|---|---|---|
| Research findings view | `sonnet` | `ui/views/research.py` (new "Research findings" section), `tests/unit/test_ui_research_findings.py` | 41 UI tests passed at hand-back; the lead later switched the metrics grid to a markdown table, which wraps on phones |
| Independent review | `opus` (read-only, `ecc:python-reviewer`) | Leakage boundary, idempotency, statistics and claim accuracy, reproduced with scripts in temporary folders | 12 findings (3 HIGH, 5 MEDIUM, 4 LOW), all fixed, see below |

### What changed (lead)

- **Runner (`research/runner.py`):**
  - `research_end` pins the research calendar by date;
  - `search_accounting` adds related trials to the deflated Sharpe count and supplies trial Sharpes from the whole
    eligible search. With fewer than two, the deflation is withheld;
  - variant Sharpes from windows after the research end are excluded;
  - **bug fixed:** a selection trial that failed after reading the holdout was recorded with `used_holdout=False`.
- **New modules:**
  - `research/campaign.py`: frozen policy, budgets, the loop's records, final-test status;
  - `research/evidence.py`: allowlisted packets, eligibility from actual periods, exposure, canonical identity;
  - `research/memory.py`: versioned, hash-chained, fully re-derivable entries;
  - `research/regimes.py` (`mkt-trend-60/1`), `research/loop.py`, `research/findings.py`;
  - `agents/research_fixtures.py`: a deterministic offline provider.
- **Agents (`agents/roles.py`):**
  - exploratory `propose_from_packet`;
  - `critique_experiment`, with exact number matching and no approval field;
  - the source-only `propose_hypotheses` is unchanged.
- **Elsewhere:**
  - `contracts.HypothesisStatus.RESEARCH_CANDIDATE`;
  - `ops/backup.checkpoint` records the memory chain head;
  - CLI `egxlab explore {create,run,status,memory,select,correct,verify,demo}`;
  - the Research page shows "Research findings".

### Verification

```
uv run pytest -o addopts="" -q tests/invariants/test_research_memory_loop.py tests/invariants/test_research_review_regressions.py \
  tests/invariants/test_research_runner_boundary.py tests/unit/test_cli_explore.py tests/unit/test_ui_research_findings.py
                                     -> 21 + 10 + 4 + 2 + 27 passed
uv run pytest -o addopts="" -q       -> 681 passed, 1 skipped (9 min 3 s; the skip is the symlink-privilege test)
mutation checks (scratch scripts): 14 boundary guards and 15 review fixes, each undone in turn -> every one caught
                                   (3 guards were first missed; tests were added until they were caught)
egxlab --mode demo explore demo / run --iterations 2 / status / verify   (isolated copy of the demo home)
  -> 1. 20-session momentum, 2. volatility-scaled (builds on 1), 3. 60-session (builds on 2): all FAILED the interval and
     deflated Sharpe checks
  -> 4. a trend filter suggested by the regime observation: BLOCKED_UNSUPPORTED (no conditional operator; not substituted)
  -> 5. NO_PROPOSAL, stop NO_DEFENSIBLE_EXPERIMENT
  -> final test FORWARD_ONLY: an earlier `research run` in that home had covered the later sessions; memory verify: no problems
browser (headless Edge, 1440 px light and dark, 390 px): Research findings readable; phone metrics table fixed to wrap
screenshots: docs/screenshots/ui_research_findings_{desktop,blocked_desktop,phone,dark}.png
```

Findings of the independent review, each fixed and each with a regression in
`tests/invariants/test_research_review_regressions.py`:

| # | Severity | Defect | Fix |
|---|---|---|---|
| 1 | HIGH | Re-proposing a configuration that had ended in a technical error raised `IdempotencyConflict` on every resume, wedging the campaign | One hypothesis per iteration. A same-code repeat is `DUPLICATE`; another code revision is a `retry`. An unexpected error ends its iteration (`LOOP_ERROR`) |
| 2 | HIGH | One-variant experiments got no deflation (zero spread of trial Sharpes) | Spread taken from the eligible search; withheld (check fails) below two Sharpes |
| 3 | HIGH | The critic's loose absolute number tolerance let invented small returns pass | `exact_numbers`: equality at the written precision |
| 4 | MEDIUM | Duplicates bypassed via `horizon_sessions`, `0` vs `0.0`, numeric strings | Typed canonical identity without the descriptive horizon; typed parameters required |
| 5 | MEDIUM | Trial budget exceeded (repeated grid entries; retries) | Deduplicated grid; budget re-checked before every run |
| 6 | MEDIUM | A forged version could change outcome, trials or knowledge bound unnoticed | `check_entry` re-derives every measured field; retrieval skips failures |
| 7 | MEDIUM | The DSR spread depended on sessions after the research end | Variant Sharpes limited to windows on or before it |
| 8 | MEDIUM | A model's prior knowledge of the withheld period was ignored | REAL campaigns that consulted a real model report `CANNOT_ESTABLISH` |
| 9 | LOW | A malformed legacy formula stopped packet building | Excluded as `unrepresentable` |
| 10 | LOW | `holdout_*` metrics without the flag counted as clean | Treated as a holdout read |
| 11 | LOW | A conflict could lose its counterpart at the packet limit | Counterpart pulled in, else marked "not shown" |
| 12 | LOW | A budget stop could leave an iteration without memory | `NOT_RUN` entry written |

**Usage.** Model usage in this milestone: no live provider calls (fixture provider only; usage recorded as unknown).
Development workers, as reported by the harness:
- the Sonnet UI worker used about 178k tokens, 69 tool uses and about 10 minutes;
- the Opus reviewer used about 223k tokens, 32 tool uses and about 14 minutes.

The lead's own usage is not itemised. Software verification only; investment validation (part B) remains NOT VALIDATED, and
"self-improvement" is untested.

## 2026-10-07: model-request accounting repair after the Codex review of 78180c3 (lead: Claude Code desktop, Opus; 1 reviewer)

**Input.** Codex's bounded review of `78180c3` (`outputs/research_loop_review_78180c3`): the 64 focused tests passed, and two
offline reproducers showed two HIGH defects. **F1:** the provider was called before any record of the request existed, so a
crash after a response produced two simulated calls and zero counted calls. **F2:** truncation, refusal and malformed JSON
lost the response's usage (malformed JSON even escaped as a raw `JSONDecodeError`), and a post-response cost failure was
saved as provider `none`. Both reproduced exactly on this PC before any change.

**Change.** One attempt journal (`src/egxlab/agents/attempts.py`) is the accounting authority for every physical model
request, in the research loop, the daily report and `research judge`:
- a `ModelAttempt` reservation is committed before sending (nothing is sent if it cannot be);
- the reported usage and the outcome class are stored in one `ModelAttemptOutcome` by a classification step that cannot
  raise, before the content is used; unknown usage stays null;
- a stored outcome is replayed; an unresolved or unknown-outcome request is never resent without an owner decision
  (`explore resolve-call --decision retry|abandon`); a retry is one new, budgeted request;
- SDK retries are off (`max_retries=0`); ceilings are checked before sending against the worst case, and an attempt with
  unknown usage keeps its worst case held;
- old `ModelCallRecord`s stay readable and immutable; a legacy record relabelled `none` but carrying a cost still counts;
- model knowledge of a withheld period is judged from every attempted request.

**Independent review of the repair** (read-only Opus `code-reviewer`, given acceptance criteria and evidence; about 209k
tokens, 60 tool uses, 26 minutes as reported by the harness). It reran the original reproducers (now 1 call, 1 counted)
and found 3 MEDIUM and 5 LOW defects, all reproduced by scripts; all were repaired with regressions:

| # | Severity | Defect | Fix |
|---|---|---|---|
| 1 | MEDIUM | A used retry decision read as open again when the clock stepped back (ordering by clock) | Per-scope sequence numbers and retry links; a referenced attempt is never the latest |
| 2 | MEDIUM | An unknown-usage attempt reserved nothing in the ceilings | The worst case stays held until real usage is known |
| 3 | MEDIUM | Report `ai_usage` and the usage table came from in-memory counters; the loop's usage row was a separate commit | Report usage from the journal; usage row in the call record's transaction |
| 4 | LOW | A replayed answer took the provider configured at restart, and was dropped with no provider | Label from the attempt; replay works with no provider |
| 5 | LOW | A call's cost looked known with an unresolved attempt | Unknown if any attempt lacks an outcome |
| 6 | LOW | Resuming an open iteration skipped the runtime budget | Runtime still gates; only counts the iteration already used are exempt |
| 7 | LOW | Replay ignored the request digest | A different request is neither replayed nor sent (`AI_REPLAY_MISMATCH`) |
| 8 | LOW | A sent request answered with an error status was flagged like "AI off" | `AI_HTTP_ERROR` |

**Verification.**
```
uv run pytest tests/invariants/test_model_attempt_accounting.py tests/unit/test_agents_guards.py   -> 34 passed
pipeline, research loop and regressions, runner boundary, explore CLI, research findings UI, plain wording -> 143 passed
mutation check (scratch script; each guard undone in a temporary copy of src, control run first): 23 of 23 caught
  (14 F1/F2 guards + 9 review fixes; one regression was first too weak, missed its mutation, and was strengthened)
original Codex reproducer on the repaired code: 1 simulated call, 1 counted; truncation/refusal/malformed keep 1000/50
```
No live provider request was made: every test uses synthetic providers; costs are from the recorded list-price table.

**Two further fixes in the same checkpoint.**
- *Status order on a coarse Windows clock.* A holdout test failed intermittently on this PC. Root cause: two hypothesis
  status changes written in the same clock tick tied on `at`, so the "latest status" could be the earlier one. Status events
  are now stamped strictly after the previous one (`research/registry.py::_status`, +1 µs when the clock has not moved) and
  read back in insertion order with a stable sort (`status_events`); campaign events are read the same way. Regressions:
  `tests/unit/test_registry_status_order.py` (2 tests); the holdout test then passed 5 of 5 repeated runs.
- *Old fixture and mock records.* Records written before the journal by the offline `fixture` or `mock` providers were
  counted as requests with unknown usage. They still count as requests, now under "fixture or mock" (`OFFLINE_PROVIDERS`
  in `research/campaign.py`); regression `test_old_fixture_and_mock_records_are_counted_as_requests_but_not_as_unknown_usage`
  (seen failing first: 0 of 2 classified).

**Python on this PC.** Windows Smart App Control now blocks `_sqlite3.pyd` of the project's `.venv` (uv CPython 3.11.16), so
these checks ran on uv CPython 3.12.14 with the same `uv.lock` (`C:\Users\mofah\AppData\Local\egx-py312`, built offline from
the uv cache; see `docs/APP.md`). No Windows setting was changed. Full suite on that interpreter, before the interface work
was added: 716 passed, 2 skipped.

## 2026-10-07: browser-first local interface, local API, document library and the staging view (lead: Claude Code desktop, Opus; 1 worker, 1 reviewer)

**Decision** (`docs/decisions/DR-008-browser-interface.md`): a thin React application served by `egxlab app` on 127.0.0.1
over a small Starlette API (`egx-api/1`, `docs/API.md`), after a bounded proof of concept of OpenBB Workspace (`be00e95`:
builds, but needs commercial AG Grid/AG Charts Enterprise and Highcharts licences, OpenBB's own licence key and the
proprietary TradingView library) and a look at OpenTerminalUI (`fa2020f`). Inventory: `docs/REUSE_AND_LICENCES.md`. The
Streamlit dashboard stays as the fallback (`docs/APP.md`).

**What was built.**
- `src/egxlab/api/`: typed contracts (report snapshot, stored history, live records, research, system, staging, library,
  preferences, session contexts), a read-only service (one read-only handle per request; no lock, no network, no model), the
  existing controlled actions behind Origin + per-launch session token + JSON checks, saved layouts per mode.
- `web/`: five pages (Overview, Stock details, Portfolio, Research, Data & system) and an advanced workspace (dockview,
  saved layout, linked selection); zod validation of every response; light/dark/auto; Arabic right to left; phone layout;
  URL state without credentials or questions; dated line charts only (no candles; no OHLC is admitted).
- `src/egxlab/library.py` + `egxlab library add|permit|verify|list|ask`: the governed document library (DR-008) and
  fictional demo documents in `fixtures/library/`.
- `src/egxlab/staging/expansion.py` + `egxlab staging import-expansion|review-expansion`: the offline, read-only bridge
  from the expansion package into the separate review home `data/review_expansion_v1` (not in Git). Run on 7 Oct 2026: 184
  close-only histories staged, 7 refused (USD-quoted, use not granted); the review home's own decision admits 0 for
  recommendations, 0 suitable for close-only research, 0 enabled for strategy tests. The package was not modified; its
  collector patch was not applied; no schedule changed.
- `scripts/egx_app.cmd`/`egx_app.ps1` (launcher), `scripts/install_app_shortcut.ps1` (Desktop shortcut).
- Fixes found on the way: a trade form that showed a security its state did not hold (now no default; the correction
  picker too), two 390 px overflows, a long blocker list (now the ten most common first), "1 have none" wording.

**Workers** (explicit model; spawn depth 1; exclusive files):
| Worker | Model | Scope | Usage reported by the harness |
|---|---|---|---|
| UI worker | sonnet | `web/src/pages/Research.tsx`, `System.tsx` | about 304k tokens, 47 tool uses (second run about 5.4 min; the first stopped on a network error) |
| Independent reviewer | sonnet (`security-reviewer`, read-only) | API boundary, library, staging, interface, launcher against acceptance criteria A1-A8 | about 298k tokens, 85 tool uses, about 19 min |

**Independent review and outcome.** 16 findings, each with a reproduction; all addressed, with regressions:
| # | Sev. | Finding | Outcome |
|---|---|---|---|
| 1 | HIGH | Library checked marks on the latest version but returned an earlier restricted/holdout version | Marks checked on the version used and the current version; re-marking identical bytes is a new version with a reason |
| 2 | MED | Ledger and research views not origin-filtered; entries recorded in a demo home were labelled MANUAL | Filtered by origin; entries labelled DEMO in a demo home (API and Streamlit) |
| 3 | MED | A submission id reused with edited values recorded a second entry | `OwnerSubmission` record in the same transaction; reuse with other values refused |
| 4 | MED-LOW | Approval checked outside the writer | Re-checked inside the writer transaction; a second active approval of a packet is refused |
| 5 | MED | Source and news addresses rendered as links | Shown as text (`SourceAddress`); only the chart library's licence attribution remains a link |
| 6 | MED | Launcher crashed when a configured `python.exe` could not start | Caught, reported, next candidate tried |
| 7 | LOW-MED | Implausible fills accepted (fractional, 1e30, 2099, settlement before trade) | Refused; a SELL beyond the recorded holding is **not** yet refused (follow-up) |
| 8 | LOW-MED | A tampered original still showed as "kept" | `original_intact` from a hash check |
| 9 | LOW | Read-only browsing of a WAL database creates `-wal`/`-shm` files | Documented in `docs/API.md` (content unchanged; tested by hashing) |
| 10 | LOW | Unbounded freshness cache keyed on any `window` | Windows 20/60/120/250/all only; cache capped at 16 |
| 11 | LOW | Non-ASCII token gave 500; body read before the size check; `$` allowed a trailing newline in layout names | Byte comparison; `content-length` checked first; `fullmatch` |
| 12 | LOW | Non-positive, non-finite, huge or duplicate-date closes would be staged | Whole history refused (`INVALID_CLOSES`); the real review home has none |
| 13 | LOW | An old report's chart could include later price corrections | Bars as known at the report's issue time, by its own clock |
| 14 | LOW | Real collector status could appear in a demo payload | Collector shown only in real mode |
| 15 | LOW | System page unusable when `/system` 404s; failed layout load silent | Staging still shown; layout load failure reported |
| 16 | LOW | "Already running" compared mode only | Compares mode and home folder |

**Smart App Control.** Earlier on 7 October Windows blocked `.venv`'s `_sqlite3.pyd` (last seen during the launcher test);
at 15:02 UTC the same import succeeded in both shells. Nothing was changed by this session; the cause is unknown. The
launcher tests each Python on every start and prefers the separate CPython 3.12.14 environment named in
`config\launcher.local.env` (not in Git).

**Verification** (owner PC, uv CPython 3.12.14 with the locked dependencies; no network beyond 127.0.0.1 and the npm
registry; no model call):
```
full Python suite                                        -> 755 passed, 2 skipped (7 min 33 s)
tests/unit/test_api_app.py, test_library.py, test_expansion_bridge.py -> 44 passed
web: tsc + vite build                                    -> ok;  vitest -> 7 passed
mutation check (scratch mutate_gui.py, mutate_gui2.py; control run first)
  before the review: 23 of 23 guards caught (after adding tests for 3 first-run misses)
  after the review:  42 of 43 caught; the one not caught is the API's negative-fee check, which is redundant
                     (the LedgerEvent contract itself refuses negative fees)
launcher: blocked/unstartable Python reported and skipped; app on 127.0.0.1:8773 only; foreign Host -> 400
browser journeys (built-in browser + headless Edge, 1280 px and 390 px, light/dark): demo and real-with-staging homes;
  library search in English and Arabic; staged COMI history and lineage; trade recorded, then a correction; empty
  security refused by the form; workspace layout saved and restored; linked selection; no page wider than 390 px
```
Screenshots: `docs/screenshots/web/` (demo home, and the real home's overview, which shows status only). The two captures of
real staged prices are kept outside Git (`data/review_expansion_v1/screenshots/`), because the provider's data is not ours to
publish.

## 2026-10-07: owner-entry and launcher repairs after the review of a7d3bab (`e4ca2c7`; lead: Claude Code desktop, Opus)

The reviewer's four findings (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_gui_review_a7d3bab_20261007`, unchanged)
and its form follow-up were reproduced from a scratch copy and fixed: a changed retry under the same submission id is refused
(F1); an identical retry returns the earlier success, resolved before any eligibility check (F2); the proposed effective
ledger must rebuild (oversell, backdated sale and stranding corrections refused with nothing written; correction plus
replacement atomic) (F3); the launcher reuses only the same home by an opaque `home_id` (F4); completed forms lock until an
explicit new entry. Evidence `docs/evidence/review_a7d3bab_repairs/`. Focused suites 64 passed; Vitest 11 passed; build ok.

## 2026-10-07: OpenBB-style terminal, staged-history names and per-use decisions, offline collector bridge (`ad23e9f`; lead: Opus; 2 sonnet workers, 1 reviewer)

Checkpoint commit, not a closed milestone (it was audited next, below). The terminal became the default desktop interface
(DR-008 owner correction); staged histories gained hash-verified names and the application's own per-use decisions; the
offline collector bridge was built by a sonnet worker and run once for real (`docs/evidence/collector_bridge_v1/`). A
read-only reviewer found 3 MEDIUM issues (staged recommendation/backtest shown as "allowed, limited"; the bridge's read-only
open created `-wal`/`-shm` in an idle collector; a damaged names document not repaired) and several LOW ones, all fixed with
regressions before the commit. Workers: sonnet terminal Research/Portfolio panels (about 233k tokens, 42 tool uses); sonnet
collector bridge (about 366k tokens, 17 tool uses, one resume after HTTP 429); reviewer `code-reviewer` (about 201k tokens,
56 tool uses). Totals then: focused Python 75 passed; Vitest 15 passed; build ok. Codex's later independent count at this
commit: 810 passed, 2 skipped.

## 2026-10-08: repairs after Codex's full audit of ad23e9f (lead: Claude Code desktop, Opus; 1 sonnet worker, 1 reviewer)

Audit: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_terminal_review_ad23e9f_20261008` (read only; its scripts run
from scratch copies). Every finding was reproduced as a failing regression first, then fixed. Before/after:
`docs/evidence/repairs_ad23e9f/`.

| # | Finding | Fix | Owner |
|---|---|---|---|
| F1 (P1) | A formatting-only retry of a legacy entry (no submission record) appended a second purchase (10 became 20 shares) | `_legacy_binding`: re-derive each unbound owner entry's id from its own stored values and the retried submission id (the store keeps `str(Decimal)` exactly, the spelling the id hashed); compare normalised values; unreadable or multiple matches refuse; identical values under another id never bind. No real record migrated or changed | lead |
| F2 | A lost correction response lost its retry controls when the ledger refresh removed the target | the submission (id + exact body) is frozen while the outcome is unknown and resent unchanged; the form stays with its controls; follow-up: forms stay mounted across tab switches (simple page) and report reloads (terminal) | worker; follow-up lead |
| F3 | New entries defaulted to the selected report's date | real mode: today in Africa/Cairo (`web/src/dates.ts`, DST-aware); demo keeps its session and says so; typed dates and pending payloads preserved | worker |
| F4 | An unavailable explicit staged selection fell back to another issuer | `useSelectionState`: loading / missing / error states until resolved or deliberately replaced; default only without an explicit selection | worker |
| F5 | An unresolved identity conflict still drew a chart and counted as allowed | one `_display_block` decision (index level, identity conflict, currency) for summary and detail; points withheld, provenance shown; same-name pairs stay drawable | lead |
| F6 | The wrapper had no folder options; reuse ignored requested folders | `-StagingHome`/`-BridgeHome`/`-CollectorRoot` + `CmdletBinding`; `config_identity` in the session; folders (with environment defaults) resolved before reuse | lead |
| F7 | "About 9 in 10 past outcomes" without scored forecasts; no record in the terminal | model-estimated central 90%/50% intervals with nominal coverage (empirical = historical-return quantiles in sample; lognormal = nominal under the model); measured record only from scored forecasts, pooled and primary-horizon only (`ForecastRecord`), restored in the terminal; Streamlit and docs wording corrected | lead |

**Workers** (explicit model; exclusive files): sonnet frontend worker for F2/F3/F4 (`entryForms.tsx`, `dates.ts`, both
portfolio views' date wiring, `terminal/context.tsx`, the selection handling in `Terminal.tsx` and `market.tsx`; about 258k
tokens, 91 tool uses, 22 min; it reported every RED failure before its fix). Independent reviewer (`code-reviewer`,
read-only): see "Independent review" below. Skills used: test-driven-development (every fix red first).

**Independent review** (`code-reviewer`, read-only, from its own scratch copy of the tree; about 263k tokens and 103 tool
uses as reported by the harness). Verdict: all seven findings closed; no CRITICAL or HIGH. It rebuilt a legacy ledger with
the real `3e9a04d` code and probed 21 retry cases (formatting-only retries of every kind bind with no write; changed values,
cross-account nonces and ambiguous legacy pairs refuse; identical values under a new id append), and checked `cairoToday`
at both 2026 Egypt DST edges. Residuals, each fixed with a regression that failed first:

| Residual | Fix |
|---|---|
| MEDIUM: simple Stock page fell back to the first security; malformed `stock`/`series`/`report` values dropped silently | unavailable state with the finder open, nothing else loaded; `UrlState.invalid` recorded and reported; an unavailable report says the latest is shown (`stock.test.tsx`, `app.test.tsx`, `lib.test.ts`, `selection.test.tsx`) |
| MEDIUM: a frozen unknown-outcome submission was lost when a loading/failed read unmounted its form | page-level submission store (`useSyncExternalStore`, keyed by entry type) survives unmounting within a page load; forms stay mounted; the terminal keeps the correction form with a warning when the ledger read fails (`entryForms.test.tsx`) |
| LOW: Streamlit fan-chart legend "about 90% of outcomes" | "Central 90%/50% interval (model-estimated)" (`test_forecast_semantics.py`) |
| LOW: API judged "in the future" by the PC's date | today in Africa/Cairo (`test_api_app.py::test_entry_dates_are_checked_against_today_in_cairo`) |
| LOW: refused start closed a double-clicked window; demo mode ignored folder options silently | stopped message with exit code, wait only with a person at the console; demo note (`test_app_launcher_script.py`, `test_api_app.py`) |
| LOW: identity conflicts not named in the eligibility panel; empty conflict note | "Identity conflicts" row, worded notes (`web/src/terminal/staged.test.tsx`) |
| LOW: `docs/API.md` incomplete; stale untracked `web/.vitest/` | documented; the folder is left out of the commit |

Not fixed: `install_app_shortcut.ps1` cannot carry data folders.

**Verification** (this session's own runs on the final tree, 8 Oct 2026; counts recounted from JUnit, not copied):
- Full Python suite, uv CPython 3.12.14 (`C:\Users\mofah\AppData\Local\egx-py312`), locked dependencies:
  `python -m pytest -p no:cacheprovider -q -rs --junitxml=...` → 838 collected, **836 passed, 0 failed, 0 errors, 2
  skipped**, 525 s. Skips: `test_spa_wrapper_detects_clearly_better_model` (no `arch` in this environment) and
  `test_symlinked_home_is_refused` (WinError 1314: the symlink privilege is not granted on this PC; unverified, no setting
  changed).
- The SPA-wrapper test in the project `.venv` (CPython 3.11.16, arch 8.0.0, `research` extra): 1 passed, 8 deselected.
- Interface: `npm run typecheck` exit 0; Vitest 10 files, **76 passed**; `npm run build` exit 0 (the existing chunk-size and
  dynamic-import warnings remain).
- Audit reproductions (from scratch copies): F1 1 event, 10 shares, not reported new; F5 0 points, BLOCKED, summary 0/1;
  F6 the reuse script stops with the "different data folders" refusal.
- Browser checks (built-in browser, temporary ports, no real entries submitted): real mode through `egx_app.cmd` with
  `-StagingHome`/`-BridgeHome` (184 staged, 7 refused at import, bridge OK; same command reused, other bridge folder
  refused); F4 `series=ser_audit_missing` shows "not available"; F3 trade and cash dates default to 2026-10-08; F7 demo
  wording, "What these ranges mean" and "No measured record yet". After the final edits the two session previews were
  restarted on the repaired code (demo: `interval_basis` per horizon, no "9 in 10"; real: `config_id`, 0 identity
  conflicts among 184 staged histories, so that path is covered by synthetic fixtures only).
- Codex's count at `ad23e9f` before the repairs, for comparison only: 810 passed, 2 skipped; interface 15 passed.

These are software checks. They do not validate any forecast, strategy or investment decision; part B stays NOT VALIDATED.

## 2026-10-08: durable recovery of interrupted owner entries and shortcut options (review of be88ed6; lead: Claude Code desktop, Opus; 1 sonnet worker, 1 sonnet reviewer)

Review: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_repairs_review_be88ed6_20261008` (read only). Codex confirmed the
seven earlier repairs and reported R1 (P1) and R2 (P3). Evidence: `docs/evidence/repairs_be88ed6/`.

| # | Finding | Fix | Owner |
|---|---|---|---|
| R1 (P1) | A committed entry whose response was lost was forgotten by a page reload; re-entering it used a new submission id and recorded it twice (20 shares instead of 10) | `web/src/pendingJournal.ts`: before the first send the entry (kind, id, exact payload, form values; never the token) is written to the browser's site storage under the production `home_id` and read back, or nothing is sent; after a reload it returns unresolved and "Send again (safe)" resends the original; removed only when the entry code answered (ok true/false), on a first-send rejection before the entry code (400/403/413/415/422), or on an explicit confirmed discard; never replaced by starting another entry; another window's unresolved entry is shown instead of being overwritten; unreadable or foreign data is never replayed and pauses new entries until the owner clears it; unavailable storage sends nothing; both portfolio views now say exactly this | lead |
| R2 (P3) | The shortcut installer could not carry the launcher's home, folder and port options | `-HomeDir`, `-Port`, `-StagingHome`, `-BridgeHome`, `-CollectorRoot`, `-Name`; values quoted, unsafe values/relative folders/unknown options refused before writing; an existing file replaced only if identified as this installer's shortcut for this folder | sonnet worker; checked by the lead |

**Real reload, isolated synthetic home** (built-in browser, demo home built for the check on 127.0.0.1:8777): committed
first send with its answer withheld from the page, `location.reload()`, the entry restored unresolved and locked, resent with
the identical id and payload, "Already recorded … Nothing was duplicated"; recount with the ledger code: 1 event, 10 shares,
1 submission record; a deliberate identical purchase via "Record another entry" then became a second entry under a new id.

**Independent financial-boundary review** (sonnet `code-reviewer`, read only, about 89k tokens and 18 tool uses as reported
by the harness): APPROVE, no CRITICAL or HIGH; it ran the two entry test files (38 passed). LOW findings, each handled with a
regression that failed first unless noted:
- a stale tab could fetch a new token from another home started on the same port: writes now carry the expected home and are
  refused before sending when the service serves another (`api.home.test.ts`; the form passes the home, mutation-checked);
- the note did not mention private windows or cleared site data: it does now;
- a service without a home id left the forms on "Preparing…": they now say the service is out of date and offer nothing;
- a restored entry's visible values came from the stored form state: they now come from the frozen payload itself, so what
  is shown is what is resent;
- a misleading comment on clearing unreadable data was corrected (behaviour unchanged);
- untested paths it named (a reload while in flight, refused-then-edited-then-resent, a cash entry after a reload) are now
  pinned; these passed when written.
Not changed: the journal's read-modify-write is not atomic across two tabs (a race of microseconds between two windows of the
same home); private windows and clearing site data lose the copy (now stated).

Mutation checks: removing the restore after a reload fails 5 reload tests; sending although the copy was not kept fails 2;
dropping the home id from writes fails its pin.

**Verification** (this session's own runs on the final tree; counts from JUnit/Vitest output, not copied):
- Full Python suite, uv CPython 3.12.14, locked dependencies: 958 collected, **956 passed, 0 failed, 0 errors, 2
  skipped**, 525 s. Skips: the SPA-wrapper test (no `arch` here) and `test_symlinked_home_is_refused` (no symlink
  privilege on this PC; unverified, no setting changed). New since `be88ed6`: `test_app_shortcut_installer.py` (59 cases x 2
  shells) and 2 owner-entry contract cases.
- The SPA-wrapper test in the project `.venv` (CPython 3.11.16, arch 8.0.0): 1 passed.
- Interface: `npm run typecheck` exit 0; Vitest 12 files, 99 passed; `npm run build` exit 0 (existing chunk-size warnings).
- Codex's focused rerun at `be88ed6`, for comparison only: 64 Python cases, 76 frontend cases, SPA 1 passed.

Software checks only; investment validation remains NOT VALIDATED.

## 2026-10-08: atomic recovery-journal updates across windows (C1, review of 411a8ff; lead: Claude Code desktop, Opus; 2 short sonnet reviews)

Review: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_recovery_review_411a8ff_20261008` (read only). Codex confirmed
reload recovery and the shortcut options, and reproduced C1: interleaved journal updates from two windows of one home both
returned success while a recovery copy disappeared (save vs save; remove vs save), so a re-entered purchase was recorded twice
(20 shares instead of 10). The 411a8ff handoff had called this a race "of microseconds" without any measurement; that wording
was wrong and is withdrawn. Evidence: `docs/evidence/repairs_411a8ff/`.

**Fix.** The journal moved from one localStorage key to IndexedDB (`egx-pending-journal`, store `journal`, one record per
production home id). `addPending`, `removePending` and `clearUnreadable` are each ONE read-write transaction (read, check,
write; durability strict) and report success only after the commit. Nothing is awaited and no request is sent inside a
transaction; a transaction unfinished after 10 s is aborted (nothing written); an unavailable store changes nothing and
nothing new is sent. A 411a8ff localStorage copy is moved in one transaction (no duplicates; unreadable data never replayed).
Forms: id and payload frozen at the first click, form locked while the copy is saved ("Keeping a recovery copy…"), repeated
and programmatic submits ignored, request only after the commit; a "discarding" phase blocks resends while a confirmed discard
is removed; fields keyed by the submission id, so what is shown is what would be resent after adoption or remounting.

**Path to this design.** A first version serialised the localStorage updates with Web Locks (all its interleaving tests passed,
and a two-tab browser run kept both entries). The short independent review (sonnet `code-reviewer`, read only, about 81k tokens
and 16 tool uses as reported by the harness; APPROVE, no CRITICAL or HIGH) pointed out that no specification makes one
window's localStorage write visible to the next lock holder in another process (Chromium caches localStorage per process).
Correctness would have rested on an unverified platform assumption, so the journal was moved to IndexedDB, whose transactions
are specified to serialise and to see prior commits. The same review's LOW findings (a resend during an awaited discard; a
remounted form showing other values than an adopted entry) are fixed with regressions that fail without the fix.

**Regressions.** `pendingJournal.race.test.ts` forces each interleaving inside the first window's transaction just before its
write (no sleeps): save/save of different kinds keeps both; save/save of one kind keeps the first and tells the second;
remove/save and clear/save keep the new entry; each update is one transaction with no separate read; an unavailable store
changes nothing; a 411a8ff copy is moved once, also by two windows at once, and an unreadable one is never replayed. Written
first against the 411a8ff journal, the four races failed with the lost-entry assertions (7 of 7 cases). Form level: no send while
another window's transaction runs (clicks, edits and programmatic submits ignored, one send afterwards); another window's entry
saved meanwhile is kept and both return after a reload (purchase recorded once); a failed transaction sends nothing; no resend
during a discard; a remounted form shows the adopted entry. Mutation checks: non-atomic journal 6 failures, send before commit
6, no discarding phase 1, fields not keyed 6; restored 59/59.

**Two windows in a real browser** (built-in Chromium, fresh synthetic demo home, 127.0.0.1:8778, real IndexedDB): window A held
a read-write transaction for 6 s; B's purchase and A's deposit both waited ("Keeping a recovery copy…", nothing sent at 99 ms,
extra submits ignored); A's request left at 6021 ms after its transaction (done 6005 ms); the record held both copies; answers
withheld, reloads, resends: purchase recorded once under its original id, deposit "already recorded", A's resends both "already
recorded", record deleted; ledger recount 1 purchase (10 shares), 1 deposit, 2 submission records. (Scope corrected after the review of 63183a8: the deposit was a lost-response recovery; the purchase's first send had been refused by the server's single-writer lock and was recorded on the resend. A committed-purchase lost-response case is in `docs/evidence/repairs_63183a8/`.)

**Second short review of the final version** (sonnet `code-reviewer`, read only, about 102k tokens and 15 tool uses as
reported by the harness): APPROVE, no CRITICAL or HIGH; it ran the three test files (59/59) and a non-atomic probe, which
lost an entry where the real journal kept both. MEDIUM, fixed with a regression that failed first: a failed move of a
411a8ff copy was reported as an empty, usable journal (fail-open); the journal is now unavailable (new entries paused) until
the copy has been moved. LOW: the old key is now removed only if it is unchanged since it was read (regression that failed
first); a connection the browser closes is opened again on the next use, and opening and reading the database have the
same 10 s limit as updates (by reading; jsdom has no IndexedDB); no unit test exercises the IndexedDB adapter itself (stated
below).

**Verification** (this session's own runs on the final tree; counts from JUnit/Vitest output):
- Full Python suite, uv CPython 3.12.14, locked dependencies: 958 collected, **956 passed, 0 failed, 0 errors, 2
  skipped**, 563 s. Skips: the SPA-wrapper test (no `arch` here) and `test_symlinked_home_is_refused` (no symlink privilege
  on this PC; unverified, no setting changed). No Python code changed in this repair.
- The SPA-wrapper test in the project `.venv` (CPython 3.11.16, arch 8.0.0): 1 passed.
- Interface: `npm run typecheck` exit 0; Vitest 13 files, 116 passed; `npm run build` exit 0 (existing chunk-size warnings).

Not established: an Explorer/Edge/Firefox run (only Chromium was exercised); the IndexedDB adapter itself is exercised by the
browser run, while the unit tests use an in-memory store with the same transactional contract. Software checks only;
investment validation remains NOT VALIDATED.

## 2026-10-08: repairs after the review of 63183a8 (C1-M1, C1-M2, D1; lead: Claude Code desktop, Opus; 1 sonnet worker, 1 sonnet reviewer)

Review: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_c1_review_63183a8_20261008` (read only). Codex confirmed the C1
race repair (native IndexedDB cases pass) and reported two migration paths that still failed open, the statistical defect D1,
and a scope correction for the two-window browser evidence. Each finding was reproduced as a failing regression first (the
audit's scenarios). Evidence: `docs/evidence/repairs_63183a8/`.

| # | Finding | Fix | Owner |
|---|---|---|---|
| C1-M1 (P2) | A failed read of the 411a8ff localStorage copy was swallowed, so the journal looked empty and usable and a fresh submission id was accepted | only a positive "no old copy" (null) lets the journal be used; a failed read makes the journal unavailable (new entries paused), the old copy stays and is moved with its original id on a later load | lead |
| C1-M2 (P2) | After "clear unreadable data" the page was set to ok/0 without reading anything, stranding a readable old copy | the journal is read again after the clear (forms stay, new entries paused meanwhile); the status is taken exactly as read; a restored entry replaces an unsent one and the keyed form rebuilds from its payload | lead |
| D1 (P1) | The fewer-than-two-trial-Sharpes guard applied only with `search_accounting`; direct runs reported an undeflated PSR as DSR with an unmeasurable variance written as 0.0 | the guard applies always; `var_trial_sharpes` None plus `var_trial_sharpes_unavailable` 1.0 when not estimable (an estimated 0 keeps its value, flag 0); DSR withheld and its gate fails; trial counting, research-end filtering, holdout, other gates and the 0.90 threshold unchanged | sonnet worker (test-first); checked by the lead |
| evidence (P3) | The two-window browser run was described as lost-response recovery although its purchase was first refused | wording corrected (deposit: lost response; purchase: refused, then recorded); a committed-purchase lost-response case demonstrated in Chromium on the final code | lead |

**Regressions.** `web/src/entryForms.migration.test.tsx` (6 cases; the first four from the audit's `auditMigration.test.tsx`): an unreadable old
copy sends nothing (0 calls; the audit saw 1) and after access returns and a reload the old purchase is resent under its
original id, recorded once; positive control: an absent old copy keeps the journal usable; after clearing corrupt IndexedDB
data no new purchase is offered (0 calls; the audit saw 1) and the old purchase is finished under its original id; a move
that fails after the clear keeps entries paused; while the re-read waits nothing is sent (even by a programmatic submit) and typed values are kept; a re-read that finds unreadable data keeps entries paused until that is cleared too. `web/src/entryForms.reread.test.tsx` (1 case, failed first): a re-read that began before an entry was discarded in this page does not bring it back (entries answered or discarded in this page are never restored). Reverting M1 fails 1 of the first 4 cases, reverting M2 fails 2 (restored 4/4). While
re-reading, the forms stay mounted so values already typed are not lost (an existing case showed that unmounting them would).
`tests/invariants/test_dsr_insufficient_trials.py` (12 cases, all failing first, the plain path with the audit's exact value
0.8149586628066757): absent, empty and populated accounting with one variant, failed variants and failed earlier attempts,
positive controls with two trial Sharpes and an estimated zero variance, a spy proving no deflation with an invented variance,
and the campaign path; each checks the stored gate and a re-evaluation. The lead's own reversal of the guard failed 5 of 22
cases (restored 22/22). Consumers of the metrics (UI, findings, evidence allowlist, memory, loop, registry, workflow, CLI)
already treat None as not available; none changed.

**Native browser case** (built-in Chromium, fresh synthetic demo home, 127.0.0.1:8778): a purchase committed (withheld answer
"Recorded BUY fill: own:fill:7c068fc3…"), only its successful answer withheld; after an actual reload it was resent under its
original id `f8000779…` and answered "Already recorded (same submission) … Nothing was duplicated"; ledger recount 1 purchase
event, 10 shares, 1 submission record (`purchase_lost_response_browser.json`).

**Independent final review** (sonnet `code-reviewer`, read only). About 114k tokens and 34 tool uses as reported by the harness. APPROVE, no CRITICAL, HIGH or MEDIUM; it ran the four entry test files (65/65), the typecheck and the three DSR/review/trials files (27/27). LOW findings, all handled before the final checks: a stale comment removed; a re-read that began before an entry was answered or discarded could bring it back (no duplicate, since a resend is idempotent), now filtered with a regression that failed first; two untested properties of the re-read (no send while it waits; unreadable data found by it keeps entries paused) now pinned; the evidence README's missing log entry and verification file added by this entry; the browser evidence's wording about the code it ran on made exact. Noted, not changed: trials stored before this fix with fewer than two trial Sharpes keep their undeflated DSR value (records are not rewritten; the gate result stored with them is unchanged).

**Verification** (this session's own runs on the final tree; counts from JUnit/Vitest output):
- Full Python suite, uv CPython 3.12.14, locked dependencies: 970 collected, **968 passed, 0 failed, 0 errors, 2
  skipped**, 982 s. Skips: the SPA-wrapper test (no `arch` here) and `test_symlinked_home_is_refused` (no symlink privilege
  on this PC; unverified, no setting changed).
- The SPA-wrapper test in the project `.venv` (CPython 3.11.16, arch 8.0.0): 1 passed.
- Interface: `npm run typecheck` exit 0; Vitest 15 files, 123 passed; `npm run build` exit 0 (existing chunk-size warnings).

Software checks only; investment validation remains NOT VALIDATED.

## 2026-10-08: C1-M3, no new entry during the clear of unreadable recovery data (review of 794cbec; lead: Claude Code desktop, Opus; no workers)

Review: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_repair_review_794cbec_20261008` (read only). Codex verified C1-M1,
C1-M2 and D1 and reported one residual: the first-submit guard checked the journal's status but not its unreadable count,
and the clear handler switches to "re-reading" only after its own transaction commits, so a programmatic submit inside that
transaction queued a fresh submission id ahead of the old copy's migration (the audit's synthetic transport recorded a second
submission for the same purchase). Evidence: `docs/evidence/repairs_794cbec/`.

**Fix** (`web/src/entryForms.tsx`, one line, the audit's candidate): `if (journal.status === "rereading" || journal.unreadable
> 0) return;` in the first-submit path, after the branch that resends an already unresolved entry under its own id.

**Regressions.** `web/src/entryForms.migration.test.tsx`, new last case (the audit's scenario: valid old copy + corrupt current
record + the same purchase typed + `fireEvent.submit` at the clear transaction's write boundary, no sleeps): no fresh send,
only the old id in the journal, the old purchase restored and resent under its original id and payload, recorded once; it
failed before the fix. `web/src/entryForms.reread.test.tsx`, new case: with unreadable data present an unresolved entry can
still be resent under its own id. Reversal checks: dropping the unreadable check fails the C1-M3 case; moving the guard above
the resend branch fails the same-id case; restored 9/9.

**Housekeeping.** A background command left by the final reviewer of the previous milestone ("Read the original two-window
evidence for accuracy": `sed` plus an empty `python -` heredoc) had stalled; only that process chain (two bash wrappers and
two `python -` processes) was stopped. No other Python process (collector, MCP servers) was touched.

**Verification:** `npm run typecheck` exit 0; Vitest 15 files, 125 passed; `npm run build` exit 0. The Python suite was not
rerun (the diff changes no Python file; the latest count, at `794cbec`, is 970 collected, 968 passed, 0 failed, 2 skipped).
Software checks only; investment validation remains NOT VALIDATED.

## 2026-10-08: first scheduled history refresh inspected offline; research home v9 (lead: Claude Code desktop, Opus, new account; 1 Opus reviewer)

Account handover from `29fc983` (package `claude_account_handover_29fc983_20261008`; no live worker sessions carried over).
Start state verified: branch `claude/egx-quant-lab-build-xrej1s`, HEAD `29fc983`, tracked tree clean (only the pre-existing
untracked `web/.vitest/`). The scheduled task was Ready (last run 7 Oct 20:30, result 1; next 8 Oct 20:30) and no collector
process was running. Codex sandbox processes were active in the handover/outputs folder only and were not touched.

**Scope.** NEXT_MILESTONE.md: inspect an already completed collector run offline. Run `20261007T173002490Z` had `run.json`. No
live request, no waiting or polling, and no change to the collector, its task, data, budgets, cooldowns or the expansion package.
No code changed.

**Findings** (integration doc section 19; `docs/evidence/history_refresh_2026-10-07.json`):
- **Refresh:** 3 attempted, 3 succeeded, 0 reused, 0 skipped, 0 failed.
- **Calls, Cairo day 7 Oct:** EGX 18 of 25 (5 snapshot pages + 3 refreshes + 10 backfills, all HTTP 200; the KORA backfill's
  body was a server error and it was quarantined); Yahoo 10 (7 HTTP 200, 3 HTTP 404); 0 HTTP 401/403/429; no cooldown. The task's
  result 1 comes from the document step (CIB_INDEX bot-check page).
- **Captures:** raw re-hashes MATCH; `date=1095`; `refresh` block present; PARSED_RESEARCH_ONLY with 0 quarantined rows.
- **Against the previous backfills:** 0 changed values on all 706-707 common dates, nothing dropped. New dates: COMI and ARAB
  5 Oct; INFI 4 and 5 Oct. No 6 or 7 Oct bar.
- **Labels:** the 5 Oct bars equal the probe's quotes labelled 4 Oct, so the label lag is corroborated by the history route
  (PROVISIONAL).
- **7 Oct session evidence (`/3`):** FRESH_ACTIVITY_OBSERVED, 217 of 220 (`docs/evidence/session_evidence_2026-10-07.json`).
- **Research home v9** (`docs/evidence/collection_e2e_2026-10-07_evening_v9.json`):
  - 69 capture folders, 716 series; a rerun inserted 0; all 50 histories MATCH; all 935 v8 series reproduced with identical
    records and bars (direct comparison, 401,966 bars).
  - Close-only research 3 → 6 (IFAP, LUTS and MPCO from new 7 Oct backfills pass the unchanged event test: 2/2, 1/1, 2/2).
  - OHLC 0, execution 0, recommendation 0; 222/222 ABSTAIN; "after modeled fees" label unchanged.

**Method notes.**
- The collector manifest was read only through `collector_bridge.snapshot`. Collector files were hashed before and after the
  import: identical (270 entries).
- v8 was not opened for writing. Its matrix at the v9 `now` was computed on an isolated copy, and v8's sha256 was rechecked.
- The counts-only evidence generator (the v7/v8 recipe was never committed) was rebuilt in the session scratchpad. It
  reproduces v8's committed evidence byte for byte (HEAD blob) before it was used on v9.

**Independent review** (one read-only reviewer, requested as Opus via the Agent tool's model parameter, with write access only
to a scratch folder; no implementation workers). The harness reported about 306k tokens, 52 tool uses and 16 minutes for it.
That is the reviewer's own usage; no saving or cost is claimed.
- **Verdicts:** 5 of 6 claims CONFIRMED and 1 PARTLY. No wrong eligibility or accounting claim.
- **Recomputation:** the reviewer recomputed the matrix and profile on copies (identical) and re-derived all five new event tests
  from raw (identical z).
- **Corrected after the review:**
  - MEDIUM: the "series id hashes every input" argument holds for only 34 of 935 ids (`core.py` adds the derivation hash only
    when one is set; quote, Kaggle and pilot-Yahoo ids do not have it). It is replaced by a direct comparison: 935/935 records
    and all 401,966 bars identical (verified by the lead).
  - MEDIUM: stale 5-event summaries in integration doc section 2 and the handoff table; both now carry the v9 update.
  - LOW: KORA's HTTP 200 server-error body (quarantined) is now stated, and capture folders (69) are distinguished from the
    collector's own capture count (55).
  - LOW: duplicate current vintages in the matrix rows are documented, not changed. Counts are per ISIN, and the profile and
    admission use the newest vintage.
- **Observations added to section 19:** LUTS's truncated EGX start; late publication of history bars (INFI 4 Oct), so
  point-in-time availability of history bars is not established.

### Verification
```
egxlab --mode real --home data/research_home_v9 staging import-pilot --pilot-dir <pilot> --register-securities   -> identical summary to v8 (222 registered)
egxlab --mode real --home data/research_home_v9 staging import-collection --collector-root <collector>/data --pilot-dir <pilot>   -> 69 captures, 716 series, 744 issues; rerun 0 inserted, 0 issues
egxlab --mode real --home data/research_home_v9 staging matrix --now 2026-10-08T14:58:27Z ...   -> 6 close-only research; 0 OHLC; 0 execution; 0 recommendation (v8 copy at the same now: 3/0/0/0)
python scripts/research/close_only_profile.py --home data/research_home_v9 --now 2026-10-08T14:58:27Z ...   -> 6 series profiled
egxlab --mode real --home data/research_home_v9 daily                      -> as of 2026-10-08, 222/222 ABSTAIN
python scripts/research/snapshot_session_evidence.py --before 20261006T173002382026Z_35 --after 20261007T173003022995Z_46 --day 2026-10-07 ...   -> FRESH_ACTIVITY_OBSERVED (PROVISIONAL); 217 of 220; csv 0/0
python -m pytest -o addopts="" -q <fee profiles, admission evidence, collection adapter, session evidence, collector bridge>   -> 95 passed
```
The full Python suite was not rerun: no code changed. This is data evidence and software replay only. Investment
validation remains NOT VALIDATED.


## 2026-10-08 (later): validation controls and the continuous-replay specification (lead: Claude Code desktop, Opus; 1 Opus reviewer)

Owner prompt "EGX validation controls and continuous-replay specification". Start: `9fc87f3` (= remote), tracked tree clean,
no EGX process running; the scheduled collector ran at 20:30 Cairo (its own writes; not touched). Inputs read: READINESS,
the handoff, DR-003/004/006/007, `strategy_validation_research_20261008/RECOMMENDATION.md`, and the code of `campaign.py`,
`runner.py`, `workflow.py`, `registry.py`, `execution/replay.py` and `pipeline.run_daily`.

**Controls implemented (each failing-before, passing-after; no model provider called in any test):**
1. **`forward-evidence/1`** (`research/prospective.py`).
   - Typed `Chronology` and `assess`, comparing UTC instants. Required order: final strategy freeze, then a stored
     prediction, then its outcome, then a score after observation and maturity.
   - Inputs count from their first recorded (held) time, using the anchor version actually used.
   - Refits after the freeze count only when scheduled. Missing or naive times and an unverified calendar withhold.
   - `fill_session_allowed` keeps fills after the anchor and the issue date.
   - `chronology_for_forecast` reads stored forecasts and bars. The outcome is taken to begin when the target date
     begins: no session times are sourced.
   - Wording corrected in `campaign.py` (`confirmation_text`), the checklist critic, Streamlit, both browser FINAL maps
     and DR-007.
   - The daily report's forward record (confidence) now excludes forecasts issued after their target (a pre-existing gap
     found by the review).
   - No prospective workflow exists: **NOT IMPLEMENTED**.
2. **`selection-provenance/1`** (`research/provenance.py`).
   - Append-only owner testimony: idea source; AI involvement per aspect; models with documented boundaries; generic
     software help kept apart; known exposures; evidence.
   - `campaign.final_test_status` reports `data_access`, `model_knowledge` and `selection` separately. A REAL final
     period is UNTOUCHED only with a clean current record. Missing, forked, self-declared, offline-provider or
     inconsistent records give CANNOT_ESTABLISH; documented in-window boundaries or exposures give PREVIOUSLY_EXPOSED.
   - Corrections cannot remove declared exposures, models or involvement. Only the subject's own origin counts.
3. **`evidence-binding/1`** (`research/strategy_binding.py`).
   - `workflow.package_selection` and `record_selection_status`. `registry.approve` verifies after its existing checks.
     `build_packet` returns the stored packet when identical content is packaged again (it used to raise
     `IdempotencyConflict` because of `created_at`).
   - Units: FIXED_CANDIDATE (one distinct variant); STITCHED_SELECTION_DIAGNOSTIC (research only, refused);
     ADAPTIVE_POLICY (no producer; DR-009).
   - Approval re-derives everything from the stored selection trial:
     - identity and the lossless `strategy-spec/2`;
     - metrics, holdout count and input hashes;
     - gates under the governance default (a laxer packet spec is refused);
     - the runner's search accounting and the D1 rule;
     - PROMOTION_CANDIDATE status, family and family trials.
   - Legacy unbound packets are refused and keep their hashes.
   - `pipeline.run_daily` refuses an approval the daily lane cannot run exactly as evaluated (`daily-lane/1`: today
     every runner-evaluated strategy). The report names it under `strategy_refused`, with reasons, not as `strategy`.
     The API stops offering packets that approval would refuse.
   - Only the labelled DEMO demonstration runs unbound, in demo mode.

**Specification:** `docs/decisions/DR-009-continuous-portfolio-replay.md` (not implemented). It covers:
- fixed against adaptive units, warm-up and maturity, decision times and ties;
- one owned book, cut at ex-dates;
- order lifetime reconciled with `replay`, switch orders, cash and fees;
- a base and a stress book on one frozen schedule;
- a comparable basis, causality tests, interfaces, unsupported cases and hand-calculated examples.

**Failing-before evidence.** `docs/evidence/validation_controls_2026-10-08/repro_before_after.py` was run on a
`git archive` of `9fc87f3` and on the working tree. Before:
- a stitched packet (picks 0,1,1) was APPROVED;
- a FAILED trial with caller-supplied passing metrics was APPROVED;
- the conversion dropped 4 parameters;
- a REAL campaign without provenance was UNTOUCHED, with the "genuinely fresh" text;
- a close-basis strategy was approved and run by the daily lane.

After: all of them are refused or CANNOT_ESTABLISH. Reversal checks: 24 of 24 caught.

**Independent review** (read-only, requested as Opus via the Agent tool; the harness reported about 316k tokens, 81 tool
uses and 24 minutes; no savings or cost claimed). Its reproducers are in this session's scratchpad (`review_controls/`,
not committed).
- **Found:** 3 HIGH, 12 MEDIUM, 6 LOW.
- **HIGH, all fixed with regressions:**
  - H1: a relaxed packet GateSpec approved failing stored metrics;
  - H2: an EXTERNAL_AI/INTERNAL_LOOP/MIXED idea with no recorded involvement was ESTABLISHED;
  - H3: same-zone wall-clock comparison mis-ordered the 2026-10-29 Cairo DST fold.
- **MEDIUM fixed:**
  - M1: the input version used;
  - M3: daily forward record;
  - M4: corrections;
  - M5: offline providers;
  - M6: search accounting and D1 at approval;
  - M7: status;
  - M8: family;
  - M9: owner-facing status;
  - M10-M12: DR-009 Example B, comparable basis, book ownership.
- **MEDIUM M2:** made conservative (outcome begins at the target date) and documented.
- **LOW:**
  - L3, L4, L5 and L6 were fixed;
  - L1 (no forecast-to-process link) and L2 (no producer sets `target_session`, so real forecasts are withheld) are
    documented limits.
- **Confirmed unchanged:** the fee model, ABSTAIN, the D1 runner guard, append-only records and hashes, and the C1
  frontend logic (`web/src` changes are string literals only).

**Pre-existing issue found, not fixed here (out of scope).**
- `test_real_collector_state_imports_idempotently_and_reconciles` fails on today's collector state. It fails identically
  on the `9fc87f3` source.
- One market-watch page of the 8 Oct evening snapshot (capture `_70`) is byte-identical to a 7 Oct page (`_46`, sha
  `9d52ca06…`). Quote-series ids omit capture provenance, so the import raises `StagedSeriesConflict`.
- This blocks staging the current collector state into a new research home.

**Verification:**
```
pytest tests/invariants/test_forward_evidence_contract.py tests/invariants/test_selection_provenance.py tests/invariants/test_strategy_evidence_binding.py   -> 58 passed
pytest <the eight affected suites: binding, forward, provenance, promotion lane, API, UI helpers, UI app, review regressions>   -> 132 passed
full backend suite (CPython 3.12.14, JUnit-recounted): 1028 collected: 1025 passed, 1 failed, 2 skipped. The failure is the pre-existing real-collector import conflict (`test_real_collector_state_imports_idempotently_and_reconciles`), which reproduces on the 9fc87f3 source; the skips are the missing `arch` package and the Windows symlink privilege
web: npm run typecheck -> exit 0; npx vitest run -> 15 files, 125 passed; npm run build -> exit 0
```
Software checks only. No real record, approval, portfolio, collector, scheduler, fee assumption or admission gate was
changed. Investment validation remains NOT VALIDATED.


## 2026-10-09: repairs of the independent audit of df22f11, the 8 Oct run and research home v10 (lead: Claude Code desktop, Opus; 1 Sonnet worker; 1 Opus reviewer)

Owner prompt "Continue EGX Quant Lab — repair the audited validation and import boundaries". Start: `df22f11` (= remote),
tracked tree clean, only the untracked `web/.vitest/` (not touched). The collector's 8 Oct run had completed; its lock file
named a process that was no longer running. Input: `independent_audit_df22f11_20261009/AUDIT.md` with its reproductions
(read only; never edited or run in place). Each finding was first reproduced on the current code.

**Repairs (each failing-before, passing-after; no model provider called in any test):**
- **F1, quote identity** (`staging/collection.py`, `staging/core.py`).
  - `quote-derivation/1`: a market-watch quote series binds its capture, page fetch time, raw sha256, provenance/row/
    calendar/quality hashes and the earlier capture whose page it repeats. A byte-identical page in a later capture is a
    second observation with a `REPEATED_RAW_PAGE` note, not a `StagedSeriesConflict`.
  - Selection is keyed per capture (`raw_key` adds `capture=`), so a re-import adds no selection row and no capture
    supersedes another (the worker's own flagged regression; fixed by the lead).
  - History ids are unchanged (72/72 real ids identical); legacy quote series are never rewritten.
  - `test_real_collector_state_imports_idempotently_and_reconciles` passes again. Its expectation changed in one place: the
    8 Oct NCCW.CA Yahoo payload keys a 4:3 split at 2020-10-07 while the event's own date field says 2020-10-08. That series
    has 0 row differences but differing event lists, and it is BLOCKED (RAW_PARSE_MISMATCH). The test now allows only such
    event-list-only mismatches, and only when blocked; every other history must still MATCH.
- **F2, forward evidence** (`research/prospective.py`): issuance at or before the freeze is NOT_PROSPECTIVE whenever it is
  stored; storage before issuance withholds; non-datetime required times and non-boolean flags withhold; equality
  boundaries are tested. After the review, `outcome_session_verified=None` withholds (`CALENDAR_UNKNOWN`).
- **F3/F4, provenance** (`research/provenance.py`): per provider and model the latest statement decides, roles accumulate,
  and a documented boundary covering the window in any version stays exposure (`MODEL_FACTS_CONFLICT`). `record()` rejects
  inverted exposure intervals; legacy inverted ones, a mismatched draft, an unsupported version and an inverted window
  assess UNKNOWN.
- **F5, promotion boundary** (`confirmation/1`, `strategy_binding.confirmation_decision`, `workflow`).
  - A REAL selection is PROMOTION_CANDIDATE only when its confirmation is ESTABLISHED; otherwise RESEARCH_CANDIDATE.
  - Approval re-derives the decision. `workflow.repromote` re-runs the approval checks after the owner records provenance.
- **F6, cost stress** (`runner`, `registry`, `strategy_binding`): `net_mean_2x_cost` only at exactly 2.0;
  `net_mean_cost_stress` and `cost_stress_multiplier` always recorded; the gate fails another multiplier; approval needs
  stored configuration = measured multiplier = 2.0 with a finite metric. `owner-flat-egp2` unchanged.
- **F7, supporting trials**: the runner records the selection's `variant_trial_ids`; binding and approval compare each one.
- **F8, DR-009 section 4a** (specification only): at-risk set, event order, replacement and refusals; Examples D and E.

**Worker (delegated, small).** F1's adapter change and its 14 tests were written by one implementation worker (requested as
Sonnet via the Agent tool; harness-reported about 230k tokens, about 40 tool uses and about 17 minutes). The lead reviewed
its diff, found and fixed the selection flip-flop it had flagged as an expected failure, and adjusted the real-collector
test as above. No saving or cost is claimed.

**Evidence of the repairs** (`docs/evidence/audit_repairs_df22f11/`).
- The audit's own `test_audit_regressions.py`, `reproduce.py` and `check_actual_stress.py` were copied unchanged (sha256)
  into a scratch folder and run on a `git archive` of `df22f11` and on the final tree. Results: 8 failed and 8 passed; each
  reproduction moved from PROSPECTIVE / ESTABLISHED / APPROVED / `StagedSeriesConflict` to a refusal or withholding.
- The actual runner at 0.5x no longer reports a "2x" metric. The audit folder stayed byte-identical (1,958 files).
- Reversal checks: run 1 caught 26 of 28. The gate's own multiplier check and the binding's supporting-trial check were
  each backed by a second guard, and no test exercised them alone, so two assertions were added (28 of 28). The final run,
  after the review fixes, caught 35 of 35.

**Collector run of 8 Oct, inspected offline** (`docs/evidence/collector_run_2026-10-08.json`; integration doc section 20).
- Refresh 3 of 3 succeeded. EGX made 18 calls, Yahoo 10 (one HTTP 404). No HTTP 401/403/429 and no source cooldown.
- The document step exited 1: it stopped on its own CIB_INDEX cooldown about 0.9 s before expiry and sent no CIB_INDEX
  request (the cooldown dates from the 7 Oct bot-check rejection). No retry.
- Histories end on 7 Oct (no 8 Oct bar at 20:30).
- The 8 Oct snapshot shows no fresh activity against 7 Oct (NO_NEW_SESSION_OBSERVED, PROVISIONAL). No label is forced.
- Collector files hash-identical before and after (367 entries); no side file created.

**Research home v10** (`data/research_home_v10`, git-ignored; v9 unchanged by sha256, compared on a copy at the same `now`).
- **Import:** 93 capture folders, 961 series. A re-import inserted 0 series and 0 issues, and selection rows stayed at 964.
- **Close-only research:** 6 -> 8 (GGCC from `_92`, ZMID from `_87`, through the unchanged gates). OHLC, execution and
  recommendation stay 0, and 222/222 ABSTAIN.
- **Shared and re-derived series:** the 511 shared series are identical in record and bars. v9's 666 collector quote
  series are re-derived under new ids with identical content.
- **Candidates and issues:** 6 recommendation candidates moved to newer captures, each explained by an 8 Oct capture. The
  +251 issues are explained by kind (`docs/evidence/research_home_v10_vs_v9.json`).

**Independent review** (read-only; requested as Opus via the Agent tool; harness-reported 257,705 tokens, 48 tool uses
and about 16 minutes; reproducers in this session's scratchpad `review_audit/`, not committed).
- **Confirmed:** F1-F4 and F6-F7, the DR-009 arithmetic, the audit's 8/8 before/after, and the data claims. F5 was
  confirmed only in part.
- **H1 HIGH, fixed:** `repromote` ignored the current status and later trials. A REJECTED or RETIRED hypothesis, or a
  packet outdated by a later family trial, could be re-promoted and approved. It now needs a RESEARCH_CANDIDATE whose
  packet's selection is still the family's latest trial.
- **M1 MEDIUM, fixed:** a campaign-proposed hypothesis consulted only the campaign's model knowledge. The decision now
  also takes the campaign's own statement over the window and its data access, and checks that the hypothesis statement
  names a loop/AI source. A campaign that is not stored, or of another origin, is UNKNOWN. A campaign can only lower the
  decision.
- **M2 MEDIUM, fixed (specification):** the replacement's lifetime now follows the original's own clock. The LOW DR-009
  ambiguities are resolved in the text.
- **INFO, fixed:** the calendar default.
- **L3, fixed:** the message wording.
- **L1, L2, L4, documented:** the legacy-home re-import currentness, the capture-presence dependence of quote ids, and the
  string multiplier.

**Verification:**
```
pytest tests/invariants/test_forward_evidence_contract.py tests/invariants/test_selection_provenance.py tests/invariants/test_strategy_evidence_binding.py   -> 94 passed (35 + 25 + 34)
audit test_audit_regressions.py (copies): df22f11 archive -> 8 failed; final tree -> 8 passed
reversal_checks.py -> 35 of 35 caught
full backend suite (CPython 3.12.14, JUnit-recounted): 1079 collected: 1077 passed, 0 failed, 2 skipped (no `arch`; no symlink privilege); it includes test_collection_adapter.py (52, with the real-collector test)
egxlab --mode real --home data/research_home_v10 staging import-pilot ... --register-securities   -> identical summary to v9 (222 registered)
egxlab --mode real --home data/research_home_v10 staging import-collection ...   -> 93 captures, 961 series, 995 issues; rerun 0 inserted, 0 issues
egxlab --mode real --home data/research_home_v10 staging matrix --now 2026-10-08T22:14:38Z ...   -> 8 close-only research; 0 OHLC; 0 execution; 0 recommendation (v9 copy at the same now: 6/0/0/0)
python scripts/research/close_only_profile.py --home data/research_home_v10 --now 2026-10-08T22:14:38Z ...   -> 8 series profiled
egxlab --mode real --home data/research_home_v10 daily   -> as of 2026-10-09, 222/222 ABSTAIN
python scripts/research/snapshot_session_evidence.py --before 20261007T173003022995Z_46 --after 20261008T173005199281Z_70 --day 2026-10-08 ...   -> NO_NEW_SESSION_OBSERVED (PROVISIONAL); 0 of 223
```
No frontend file changed, so the interface checks were not rerun. No real record, approval, portfolio, holding, ledger,
collector, scheduler, quota, cooldown, fee assumption or admission gate was changed; nothing was requested live. Passing
tests are software evidence, not proof of an investment edge. Investment validation remains NOT VALIDATED.


## 2026-10-09 (later): follow-up repairs of the independent audit of d31b812 (lead: Claude Code desktop, Opus; 1 Opus reviewer; no workers)

Owner prompt "small follow-up to the d31b812 audit". Start: `d31b812` (= remote), tracked tree clean, only the untracked
`web/.vitest/` (not touched). Input: `independent_audit_d31b812_20261009/AUDIT.md`, its `reproduce_additional.py` and
`test_additional_regressions.py` (read only; run from unchanged copies in a scratch folder; the audit folder stayed
byte-identical, 4,497 files). Reproduced first on the current tree: 6 failed, 1 passed (the clean REAL control).

**Repairs (each failing-before, passing-after; no model provider called; synthetic stores only):**
- **R1, search freshness** (`strategy_binding.freshness_problems`, `search-freshness/1`): one shared check in
  `verify_for_approval`, so approval, re-promotion (its own duplicate check removed), the API packet listing, result
  recording and daily use all refuse a selection that is no longer its family's latest trial (`SEARCH_STALE`). Old
  packets and approvals stay as records. Declared scope: no frozen-deployment scope; later family research switches an
  approval in force off for daily use until the strategy is re-evaluated and approved again.
- **R2, lifecycle** (`workflow`):
  - `record_selection_status` needs a QUEUED/FROZEN/EVALUATING hypothesis, its own packet and binding, a fresh
    selection, and a selection stored after the status event that opened the evaluation (store insertion order).
  - `evaluate_and_package` re-evaluates a decided hypothesis only with `requeue_reason`, recorded as its own QUEUED
    event by `requeue_by`. Decided means a REJECTED/RETIRED/APPROVED status, or an approval of one of its packets
    (`decided_state`).
  - CLI: `research run --requeue-reason`.
- **R3, supporting context**: supporting trials must share the selection's rule ids (as a set), universe version and
  `context-manifest/1`. The runner now records the manifest in every trial config of a run: sha256 of the allowed rule
  records and of the security-master versions up to the research end, which `data_hash` (bars only) never covered.
  Selections recorded before it compare declared identities only.
- **R4, candidate indices** (`strategy_binding.fold_picks`): every fold must carry a JSON integer index; a bool, float,
  string or missing index gives `SELECTION_INDEX_INVALID` in derivation and supporting checks, never a truncated
  choice and never an exception.
- **R5, correction previews** (`provenance.assess(draft=...)`): a preview joins the stored chain and must correct its
  single current statement (else `DRAFT_NOT_A_CORRECTION_OF_HEAD`). Containment, before and after: no production caller
  passes a draft, and approval assesses stored records only.
- **DR-009 (specification only)**:
  - A confirmed cash dividend is neither a share adjustment nor an order event. Orders keep their ID, quantity and
    lifetime across the technical split, with one EGP 2 fee per executed order ID.
  - Example F is hand-calculated: base equity 9,998.00 with EGP 2 in fees; stress 9,996.00 with EGP 4.
  - Sections 5 and 9 are reconciled; the replay needs a carried-order input, and until then such an interval is
    refused.
- **Streamlit research page**: one caption saying when an approval in force is stale.

**Reversal checks** (`docs/evidence/audit_repairs_d31b812/reversal_checks.py`):
- Run 1 caught 16 of 17. The rule-order case was untested because the helper trials record no rule ids.
- Run 2 caught 17 of 17.
- After the review fixes, run 3 caught 19 of 20. The new recording-order check masked the status rule, so a
  newer-result case was added.
- The final run caught 20 of 20.

**Independent review** (read-only; requested as Opus via the Agent tool; harness-reported 210,532 tokens, 36 tool uses
and about 12 minutes; its probes are in this session's scratchpad `r2/review/`, not committed). It covered the routes,
not only the named helpers.
- **Confirmed:** R1 on every route, R3, R5, the audit's 7 checks, and Example F.
- **F1 MEDIUM, fixed:** a requeued run that failed before any trial (an unknown cost profile) left the hypothesis
  EVALUATING with its old packet still fresh, so `record_selection_status` promoted it and approval succeeded. The
  recording-order check now refuses it.
- **F2 LOW, fixed:** nothing in `src` writes APPROVED/RETIRED hypothesis statuses, so the requeue rule never fired on a
  real route. Approvals now count as decided.
- **F3 LOW, fixed:** loose assertions.
- **F4 LOW, fixed:** folds without an index were skipped.
- **F6 LOW, fixed:** the stale approval caption.
- **F9, fixed:** the requeue actor.
- **F10 LOW, fixed:** the DR-009 reconciliation.
- **F5, F7, F8, F9 rest, documented:** the evidence README and the handoff.

No worker was delegated in this milestone. No saving or cost is claimed from token figures.

**Verification:**
```
audit test_additional_regressions.py (copies): d31b812 archive -> 6 failed, 1 passed; final tree -> 7 passed
pytest tests/invariants/test_strategy_evidence_binding.py tests/invariants/test_selection_provenance.py tests/invariants/test_forward_evidence_contract.py   -> 104 passed (43 + 26 + 35)
pytest <13 research, approval, API, UI and CLI files> (before the review fixes)   -> 218 passed
reversal_checks.py -> 20 of 20 caught
full backend suite (CPython 3.12.14, JUnit-recounted): 1089 collected: 1087 passed, 0 failed, 0 errors, 2 skipped (no `arch`; no symlink privilege)
```
No frontend file changed, so the interface checks were not rerun. No collector, scheduler, raw record, portfolio,
holding, data home, fee assumption, admission gate or ABSTAIN rule was changed; nothing was requested live. Investment
validation remains NOT VALIDATED.

## 2026-10-09 (latest): development tooling, then DR-009 continuous portfolio replay (lead: Claude Code desktop, Opus; 1 Sonnet worker; 1 Opus reviewer)

Owner prompt: "Continue EGX Quant Lab: efficient development setup, then continuous portfolio replay".
- **Start:** `aa2a150` on `claude/egx-quant-lab-build-xrej1s` (= remote). The tracked tree was clean; the untracked
  `web/.vitest/` cache was kept.
- **Inputs read:** the handoff, READINESS, DR-009 and the owner's `CHECKPOINT_CHECK.md` for `aa2a150`.
- **Attribution kept:** Codex ran 7/7 passed; Claude's previous suite was 1,087 passed and 2 skipped on Python 3.12.14.

**Tooling (separate commit `db009da`).**
- Added: a concise `CLAUDE.md`; two project skills (`financial-boundary-verification`; `checkpoint-handoff`,
  explicit-only); three agent definitions (`egx-scout` Haiku, `egx-implementer` Sonnet, `egx-reviewer` Opus). Material
  is adapted from Ponytail@9cc65d0 and agency-agents@f99f6aa, both MIT and pinned in `docs/DEVTOOLS.md`.
- Not added: hooks, global settings or automatic audits.
- **Codebase Memory MCP** (DeusData, v0.11.0):
  - Evaluated from the official release metadata only. Windows asset 39,858,881 bytes, sha256 `6eb6beaf...6d1685`.
  - It is not installed: the download waits for the owner's confirmation. Development did not depend on it.
- Graphify and Graft were not installed.
- The agent definitions load at the next session start. This session used the general-purpose agent with an explicit
  model on each call.

**DR-009 implemented (functional commit).** DR-009 section 13 has the full account. In short:
- **`execution/replay.py`** (worker, Sonnet): resumable orders, carried into the next call with their clocks and fee
  attribution, plus opt-in fee-inclusive sizing. The lead checked the diff and reran the tests (113 passed). Defaults
  are unchanged.
- **`execution/definition.py`** (`execution-definition/1`, lead): the decision, eligibility, liquidity, targets,
  sizing, thresholds, rebalance timing and order lifetime shared by the runner, the continuous replay and the daily
  lane. It includes the interval replay with corporate-action boundaries (cancel and replace for share changes; a
  confirmed dividend keeps order IDs; other cases withheld), the rules in force and the scoped deployment check.
- **`research/continuous.py`** (`continuous-replay/1`):
  - a point-in-time `SelectionSchedule` (training scores per fold from bars known at the cutoff; a frozen candidate
    set; a candidate that errors is not selectable at that fold);
  - one owned book across switches, with interval fills and marks on the bars known at each interval's end;
  - base and 2x stress on the frozen schedule;
  - per-session equity, returns, drawdown, turnover, participation, fees, cash weight, switches and switch fees.
- **Runner:** the opt-in `continuous: true` stage writes `continuous_candidate` trials and the `continuous_policy`
  trial.
  - The comparable Sharpe spread comes only from stored, succeeded candidate trials on the same basis.
  - D1 is kept, and raw attempt counts stay separate.
  - The legacy `walk_forward_selection` trial is unchanged; its runs are identical to the committed runner in 13 of
    13 cases.
- **Binding:**
  - `continuous_policy` evidence is FIXED_CANDIDATE (one candidate) or ADAPTIVE_POLICY (never approvable);
  - its specifications carry `execution_definition` and `evaluated_rules`;
  - legacy evidence is never upgraded.
- **Daily lane (`daily-lane/2`):** a paper account and proposal that run the evaluated definition with the research
  code. They re-derive themselves every run and stop with `PAPER_HISTORY_CHANGED` instead of diverging. No risk
  overlay is applied, and the report flags it.
- **Boundary questions:**
  - Approval verification before its write transaction is serialised by the exclusive writer lock; no change needed.
  - Deployment compatibility compares only the scoped inputs, never a hash of the whole database.
  - `search-freshness/1` is kept: later family research switches daily use off without selling anything or
    authorizing another strategy.

**Independent review** (read-only; general-purpose agent with `model: opus`; harness-reported 361,703 tokens, 68 tool
uses, about 25 minutes; its probes are in this session's scratchpad `review/`, not committed).
- **Confirmed:** Examples A to F (D, E and F recomputed by hand), the replay defaults (identical on 400 random cases),
  the evidence binding, and that nothing places orders or changes the fee labelling.
- **Found:** 1 HIGH, 4 MEDIUM, 8 LOW and 3 INFO. All are repaired with regression tests and reversal checks, except L5
  and I1, which are documented. The repairs:
  - H1: daily-lane/2 stopped for good under T+n settlement in forward use;
  - M1: a late corporate action split or double-booked the paper account;
  - M2: fractional shares were kept;
  - M3: diagnostics were not stored;
  - M4: a split without a bar was marked pre-split;
  - L1: undated actions were ignored;
  - L2: a chained replacement's wait was subtracted twice;
  - L3: a boundary split lost its limit-lock context;
  - L4: fills read later revisions;
  - L6: the cost profile was compared by name only;
  - L7: approval did not recompute the spread;
  - L8: rejected actions acted as boundaries;
  - I2: an unbound demonstration specification could select daily-lane/2;
  - I3: catch-up decisions were not checked.

**Workers and models** (from transcript metadata, not self-reports):
- Lead: `claude-opus-5-5`.
- Replay worker (general-purpose agent, `model: sonnet`): `claude-sonnet-5-5`; harness-reported 162,928 tokens, 39 tool
  uses, about 10 minutes.
- Reviewer: `claude-opus-5-5`, as above.

**Usage**, from transcript telemetry with `scripts/usage_report.py` (no extra model calls), counted from the milestone's
baseline:

| Transcript | Assistant messages | Cache writes | Cache reads | Output |
|---|---|---|---|---|
| Lead | 228 | 985,395 | 117,975,753 | 494,709 |
| Worker | 24 | 159,662 | 3,032,642 | 8,121 (stream-start records only, not final) |
| Reviewer | 65 | 358,937 | 15,876,159 | 17,875 (stream-start records only, not final) |

`/usage` and `/context` were not read (they need the owner's interactive client). No saving or cost is claimed.

**Verification:**
```
pytest tests/unit/test_replay_resume.py tests/invariants/test_execution_replay.py <fee, pipeline and runner tests>   -> 113 passed (worker's change, rerun by the lead)
pytest <29 files importing a changed module> (before the review)   -> 473 passed
pytest <the 5 DR-009 test files> (final)   -> 52 passed
legacy_equivalence.py (final tree) -> 13 of 13 identical
reversal_checks.py (final) -> 29 of 29 caught (the unmutated copy passes)
full backend suite (CPython 3.12.14, JUnit-recounted): 1141 collected: 1139 passed, 0 failed, 0 errors, 2 skipped (no `arch`; no symlink privilege)
```
No frontend file changed, so the interface checks were not rerun. No collector, scheduler, raw record, portfolio, holding,
data home, admission gate or ABSTAIN rule was changed, and the fee assumption is unchanged. Nothing was requested live,
no real approval exists, and real-data eligibility is unchanged. Investment validation remains NOT VALIDATED.

## 2026-10-10: repairs of the independent audit of 2423501 (lead: Claude Code desktop, `claude-opus-5-5`; 1 Opus reviewer; no workers)

Owner prompt: "EGX Quant Lab: repair DR-009, then the London Strategic Edge / Backtrader / Tauric reuse workbench",
section 1a (this entry). The workbench (sections 2-10) has its own entry and commit.
- **Start:** `2423501` on `claude/egx-quant-lab-build-xrej1s` (= upstream). The tracked tree was clean; the untracked
  `web/.vitest/` cache was kept. No other lab writer was found.
- **Audit folder:** `independent_audit_claude_2423501_20261009`, read and kept read-only. Its cases were reproduced as
  regressions in `tests/invariants/test_dr009_audit_repairs.py`; before any fix, 13 failed at their intended assertions
  and the clean control passed.
- **The session was interrupted once by the usage limit.** A factual checkpoint note was kept until the repairs were
  complete. It is replaced by this entry.

**Repairs (DR-009 section 14):**
- **F1** (`pipeline.definition_paper_step`): what every re-derived interval withholds is accumulated and checked before
  any new fill or decision is written. A newly derived interval that withholds stops before its own events.
- **F2** (`comparison-context/1`):
  - `strategy_binding.comparison_context`, `comparison_context_problems` and `comparable_candidates`, one selector
    for the runner and approval;
  - the runner records the context in candidate and policy trials, with evidence hashes for bar availability, the
    calendar, actions and the cost identity;
  - a failure of the continuous stage is now recorded as that stage's ERROR trial, not a second selection error.
- **F3** (`pipeline.definition_proposal`, `ProposedPosition.target_value/funding/unfunded_value`):
  - one settled-cash budget shared by the buys, fees included;
  - FUNDING conditions, carried through the API (`ProposalRow`, `Portfolio.conditions`), `ui.helpers`, Streamlit,
    the web Portfolio page and the terminal panel.
- **Wording:** the stale present-tense ADAPTIVE_POLICY sentence in `strategy_binding.py` and READINESS now carries its
  date.

**Independent review** (requested as Opus, read-only; harness-reported 185,710 tokens, 33 tool uses, about 22 minutes,
own probes in scratch):
- F1 and F2 were confirmed and F3 partly confirmed.
- **Repaired:**
  - F3-1 MEDIUM: the reserve was subtracted from settled cash although the targets already leave it. The budget is
    now settled cash, the evaluated replay's limit;
  - F2-1 LOW: only actions dated on or before the research end enter the context;
  - F2-2 LOW: `config_hash` is re-checked;
  - F2-3 INFO: the context is returned in its JSON form.
- **Documented:** F1-1, F1-2, F2-4 and two minor display points (DR-009 section 14).

**Model use:**
- The lead (`claude-opus-5-5`) implemented everything.
- One reviewer was requested as Opus. Its model id was not reported back, so it is not claimed.
- No Sonnet worker or Haiku scout was used in this phase.
- Token use is reported with the workbench entry of the same session.

**Verification:**
```
pytest tests/invariants/test_dr009_audit_repairs.py tests/invariants/test_continuous_daily_lane.py tests/invariants/test_continuous_review_regressions.py -> 36 passed
pytest tests/invariants tests/unit/test_api_app.py tests/unit/test_ui_{app,helpers,plain,research_findings}.py (JUnit) -> 529 collected, 529 passed, 0 skipped (320 s)
reversal_checks.py (final) -> 13 of 13 caught; the unmutated copy passes (16 passed)
web: vitest run -> 16 files, 127 tests passed; npm run build (tsc --noEmit + vite build) -> exit 0
```
The full backend suite was not run for this commit. It runs once, at the end of the session, on the tree that includes
the workbench, and its result is in the next entry. No
collector, scheduler, raw record, holding, ledger record, admission gate, source determination or ABSTAIN rule was
changed, and the owner-flat-egp2 fee assumption is unchanged. Nothing was requested live and nothing was approved.
Investment validation remains NOT VALIDATED.

## 2026-10-10: research workbench pilot, DR-010 (lead: Claude Code desktop, `claude-opus-5-5`; Sonnet workers and reviewer)

Owner prompt sections 2-10 (same prompt as the previous entry), plus the owner's model-routing instruction of
2026-10-10. That instruction arrived after a usage-limit interruption and is merged into `CLAUDE.md` ("Model routing")
with a new `.claude/agents/egx-code-reviewer.md` (Sonnet).

**Built (DEMO only; details in DR-010):**
- `research/ml/dataset.py` (`ml-dataset/1`): causal session-window features; labels with end and availability times;
  the tail is never a class; counted exclusions; a declared holdout; an immutable CSV with SHA-256.
- `models.py` (`ml-models/1`): `base_rate` and `random_forest`; bounded strict parameters; seed; `n_jobs=1`; fixed
  threshold; OOB diagnostic only.
- `workbench.py` (`ml-run/1`):
  - explicit purged folds: training needs both label and features known at the cutoff;
  - research scores never use holdout outcomes, and holdout looks are counted;
  - the baseline is scored on the same rows;
  - attempts are COMPLETED or FAILED, and INTERRUPTED is derived;
  - artifacts are write-once and re-hashed.
- API: 2 reads and 2 strict write actions behind the existing protections; real mode refused before the writer lock.
- Web: the "ML workbench" panel in the Research workspace.
- Dependency: the optional extra `ml = ["scikit-learn>=1.9,<2"]`. `uv lock --offline` changed only metadata. The four
  lock-pinned wheels (scikit-learn 1.9.1, joblib 1.6.0, threadpoolctl 3.7.0, cloudpickle 3.1.2) were installed
  hash-checked with `--no-deps`. numpy 2.5.3 and scipy 1.18.1 are unchanged; `uv pip check` is clean.
- Docs: DR-010, the reuse matrix, the macro import contract (documented, not implemented), the Backtrader comparison
  plan (not run) and the licence section.

**Reuse.** No LSE, TradingAgents or Backtrader code was copied or installed.
- The catalogue idea and the corrected Random Forest labelling are our own code.
- The LSE snapshot was hash-verified (23/23) and the TradingAgents and Backtrader snapshots too (20/20) before citing.

**Independent review** (Sonnet, read-only; findings on leakage and statistics decided by the lead):
- MEDIUM: the last session was dropped by a text timestamp comparison in `bars_asof`.
- MEDIUM, leakage: training checked the label time only.
- LOW:
  - research scores used holdout outcomes;
  - loose JSON types;
  - a holdout fraction not bound to the dataset id;
  - predictions not re-hashed.
- All were repaired with regressions. The documented items are in DR-010 section 9a.
- The shared `bars_asof` text comparison is offered to the owner as a separate task.

**Model use** (effective models read from the subagent transcripts with `scripts/usage_report.py`; subagent output
totals are stream-start records only, not final):

| Worker | Requested | Effective | Messages | Cache writes | Cache reads |
|---|---|---|---|---|---|
| Panel, first attempt (stopped by the usage limit) | sonnet | claude-sonnet-5-5 | 17 | 171,212 | 1,816,147 |
| Panel | sonnet | claude-sonnet-5-5 | 24 | 153,563 | 2,795,511 |
| Docs | sonnet | claude-sonnet-5-5 | 32 | 154,018 | 4,450,529 |
| Independent review | sonnet | claude-sonnet-5-5 | 29 | 150,076 | 3,791,228 |
| Repair review (previous entry) | opus | claude-opus-5-5 | 31 | 342,241 | 3,829,635 |

- The lead's own usage was not measured.
- This session ran at "high" effort. The owner's medium-effort setting for Opus cannot be applied by the session
  itself and must be changed in the app.
- No saving is claimed.

**Lessons recorded:**
- The first workbench reversal run reported 17/17 "caught", but the copy lacked `fixtures/`, so every test errored. The
  script now refuses to count catches when the unmutated copy fails.
- A Sonnet docs worker misstated why cloudpickle is installed; the lead corrected it.

**Verification (final tree):**
```
pytest tests/unit/test_ml_workbench.py tests/unit/test_api_ml.py -> 33 passed
reversal_checks.py (ml_workbench_pilot) -> 22 of 22 caught; the unmutated copy passes (33)
full backend suite (CPython 3.12.14, JUnit-recounted): 1190 collected, 1188 passed, 0 failed, 2 skipped (no arch; no symlink privilege)
web: vitest run -> 17 files, 134 tests passed; npm run build (tsc --noEmit + vite build) -> pass
browser demo check (scratch DEMO home, 127.0.0.1): panel loaded, dataset built, Random Forest run COMPLETED (4 folds), artifact check OK, no console errors
```
No collector, scheduler, raw record, holding, ledger, admission, source determination or ABSTAIN rule was changed, and
the owner-flat-egp2 fee assumption is unchanged. No live request was made, and no LSE or Antigravity data was used.
Investment validation remains NOT VALIDATED.
## 2026-10-10 (latest): `bars_asof` instant comparison (lead: Claude Code on `claude-opus-5-5`)

**Context.** DR-010 section 9a, finding 1: `bars_asof` compared offset-bearing ISO strings as text. An independent
synthetic reproducer confirmed it on both clocks. Correction to the task example: `15:00+02:00` is 13:00Z, so
exclusion at 12:00Z was correct. The failures are exclusion at 13:00Z and later, wrong inclusion of `10:00-03:00` at
12:00Z, and `Z` against `+00:00`.

**Isolation.** A peer session was finishing the uncommitted ML workbench in the owner's checkout. This repair was
therefore made in a separate worktree (`AQR-EGX-barsasof`, branch `claude/bars-asof-instants` from `8206568`). The
workbench's uncommitted work was not touched, staged or reset.

**Repair.**
- Each distinct stored time in the filtered window is parsed exactly. The eligible strings are passed back to SQL
  (`json_each`), and `MAX(version)` is taken among them.
- The parse accepts `Z` or `±HH:MM`, ASCII digits and any fractional precision, compared as a Decimal fraction. No
  SQLite date conversion is used.
- Naive or invalid stored times, and naive or DST-ambiguous cutoffs, raise `ValueError`.
- `put_bars` refuses a naive `available_at`.

**Lead review (Opus, same session; not an independent review).**
- Points checked: precision, version selection, clock semantics, filters and output shape, and the `cutoff=None`
  path.
- One gap was found and repaired: `\d` matched non-ASCII digits, and the fractional part went to `Decimal`
  unchecked. It now uses `re.ASCII`, with a regression that failed before.
- Cutoff construction by caller:
  - UTC: `decision_cutoff`, which serves the runner, continuous replay, regimes, the execution definition and the
    pipeline replay; and `compute_snapshots`, which converts to UTC.
  - Caller-supplied: `run_daily` uses `issued_at` (17:00 Cairo in the DEMO replay), and the API chart uses the
    report's `issued_at`.
  - `None`: the evidence, loop, coverage, CLI, UI helpers, ML workbench, demo-ledger seeding and every `sessions()`
    call.
- Stored times:
  - `recorded_at` is always `utcnow()`, UTC.
  - DEMO `available_at` is Africa/Cairo (`+03:00` in summer, `+02:00` in winter).
  - CSV `available_at` keeps the source's offset.

**Behaviour change (synthetic DEMO; `docs/evidence/bars_asof_instants_2026-10-10/`).**
- Unchanged: every decision-cutoff read on both clocks (120), and the same-offset issue-time reads (60).
- Changed:
  - Snapshot-style UTC cutoffs now see the as-of session's 7 bars (before: 0).
  - 70 of 80 DEMO feature snapshots now compute their features.
  - 70 DEMO report cards lose 9 false coverage flags each.
  - DEMO report IDs and numeric hashes are unchanged.

**Model use.** The lead implemented and reviewed it. No Sonnet worker or Haiku scout was used: the change is one
function at a point-in-time boundary.

**Verification:**
```
pytest tests/invariants/test_bars_asof_instants.py -> on 8206568 src: 44 failed, 30 passed (controls); repaired: 74 passed
pytest tests/invariants + unit marketdata/snapshots/ingest_demo/ingest_csv/api_app/ui_helpers -> 523 passed, 0 failed (1 pre-existing Starlette deprecation warning)
pytest tests/unit/test_staging_pilot.py test_ui_app.py test_ui_plain.py test_ui_research_findings.py -> 131 passed
compare_bars_asof.py (old src vs repaired src, identical synthetic DEMO copies) -> as described above
merged with 4dc2211 (workbench): invariants + test_ml_workbench + test_api_ml + the caller, UI and staging units -> 687 passed
```
No collector, scheduler, raw record, holding, ledger record, fee assumption, admission gate or ABSTAIN rule was
changed. Nothing was requested live. Investment validation remains NOT VALIDATED.

## 2026-10-10 (latest): residual `bars_asof` repairs after the independent audit of 4c66e54 (lead: `claude-opus-5-5`; 1 Sonnet implementer)

Owner prompt: a small follow-up to the merged `bars_asof` repair, under the owner's model routing.
- **Start:** `4c66e54` (= origin), with a clean tree. No other writer was active. The idle repair worktree
  `AQR-EGX-barsasof` was left in place.
- **Audit folder:** `independent_audit_bars_asof_4c66e54_20261010`, read-only. Its probe file was copied to scratch
  and reproduced: 11 failed, 2 passed, as reported.
- **Lead (Opus):** diagnosed the findings and decided the F3 policy. The decision cutoff is the final occurrence of
  local 23:59:59 Cairo, which keeps the documented end-of-day meaning. A nonexistent day end fails closed. The
  execution definition moves to `/2`, because the effective cutoff changes on repeated-hour days. Old `/1` records
  are preserved and refused for deployment.
- **Implementer:** one Sonnet worker. Requested `sonnet`; the effective model is reported by the transcript as
  `claude-sonnet-5-5`. It wrote:
  - code: `marketdata._instant` offset validation, `_cutoff_instant` converting to UTC before the split with an exact
    fraction, `definition._end_of_local_day` and `decision_cutoff`, `DEFINITION_VERSION = "execution-definition/2"`,
    and version strings derived from the constant;
  - tests: `tests/invariants/test_bars_asof_residuals.py` (75 cases; 30 fail on the previous code);
  - docs: the evidence README, a DR-009 subsection, and a dated correction of the claim that converting to UTC
    resolved the repeated hour (in the earlier evidence note and the handoff).
- **Lead review:** read the exact diff of `marketdata.py` and `definition.py` and checked that the other source
  changes are strings and comments only. No broad independent review was run, as the owner asked.
- **Token use** was not measured; no saving is claimed.

**Verification (final tree, run once):**
```
audit probes (scratch copy of checks/test_residual_instants.py) -> 13 passed
pytest tests/invariants tests/unit/test_ml_workbench.py tests/unit/test_api_ml.py (JUnit) -> 552 collected, 552 passed, 0 failed, 0 skipped
  (includes test_bars_asof_instants 74, test_bars_asof_residuals 75, workbench/API 33)
```
The full backend suite was not run: only `marketdata.py` and `definition.py` changed behaviour, and the invariant
suite covers their callers.

**Limits:**
- Other time helpers (`extract.common.end_of_day_cairo`, library, discovery, calendar) are deliberately unchanged.
- `/1` continuous evaluations need re-runs before approval or daily use.
- Synthetic fixtures only: nothing here says anything about real records.
- No holdings, ledgers, collectors, schedules, budgets, fees, admission or ABSTAIN rules were changed.
- Investment validation remains NOT VALIDATED.

## 2026-10-11: audit repairs D1, D5, D6 (lead: `claude-opus-5-5`; 1 Sonnet implementer)

Owner prompt: a bounded offline repair of D1, D5 and D6 from the WorkBuddy audit of `615c09a`, as reviewed by Codex.
- **Start:** `615c09a` (= origin). The authorized Simple-view pilot (9 modified files plus `web/src/simple/`) was
  preserved untouched and is not part of this commit.
- **Audit folders:** read-only.

**Lead (Opus):** diagnosed D1 and chose the failure policy.
- A held security without a price makes the valuation unavailable; nothing is substituted. The report is PARTIAL and
  every owner proposal is withheld. The paper accounts keep their own books.
- An unexpected Exception records the run FAILED and is re-raised. An interrupt leaves it STARTED.
- **Review outcome:** two changes.
  - A failed retry never relabels a run whose report is already stored: guard plus regression; the regression fails
    without the guard in a scratch copy.
  - Stored exit text renders as stored: the render-time rewrite of old wording was removed.
- **Accepted, from the worker's flagged choices:**
  - a stale held price stays in the valuation, flagged per security;
  - PAPER-lane and out-of-scope-origin rows are refused in owner CSV import.

**Implementer:** one Sonnet worker. Requested `sonnet`; the transcript reports `claude-sonnet-5-5`.
- Code: the `pipeline.run_daily` failure recording and valuation handling, `ops.entry.append_imported_event`, the
  `csv_import` sink, `cli.cmd_import` and `cli.cmd_scheduled`, `report.render.banner_lines`, and wording in
  `portfolio/decide.py` and `api/status.py`.
- Docs: `docs/schemas/csv_import.md`.
- Tests:
  - `tests/invariants/test_d1_missing_held_price.py`: 15 (10 of the worker's 14 failed before);
  - `tests/unit/test_cli_import.py`: 7 (all failed or errored before);
  - `tests/unit/test_report_render_banner.py`: 8 (5 failed before).
- Token use was not measured; no saving is claimed.

**Verification (final tree, run once):** the full backend suite, JUnit-recounted, collected 1369: 1367 passed,
0 failed and 2 skipped (no `arch`; no symlink privilege).

**Correction (2026-10-11, independent audit of `44f9134`, finding R3):** the "failed before" counts above and the READINESS
line "each failed before its fix" overstated the evidence; the original wording is kept as history.
- The 30 new tests pass and include defect regressions and controls.
- Against `615c09a` the audit observed: 4 D1 controls already passed; 13 tests failed; 5 CLI import tests errored in fixture
  setup; the 8-case banner module could not be collected because `banner_lines` did not exist (one collection error, not 8
  assertion failures). The before-fix JUnit has 23 items, not a 30-test executed comparison.
- The 1369 / 1367 full-suite figures are from the original `44f9134` run; the audit did not repeat them.

**Out of scope and unresolved:**
- **D3:** the research variant replay reads later revisions. It is the next financial milestone, together with D13.
- **D13:** a purchase correction leaves the old dividend income.
- **D4:** auto-deleting unreadable locks is rejected.
- **D2:** the pilot's build provenance.
- **The scheduler:** not registered.
- **Known limits:**
  - a failed scheduled run takes no backup or checkpoint that day;
  - a same-session re-issue after a PARTIAL report hits the pre-existing report/risk id conflict;
  - the Streamlit/UI real-mode banners still say "certified".
- No real home, holding, ledger, collector, scheduler, provider allowance, fee, admission or ABSTAIN rule was changed.
  Software tests are not investment validation (NOT VALIDATED).

## 2026-10-11 (later): run-failure recording follow-up, R1-R3 of the independent audit of 44f9134 (lead: `claude-opus-5-5`; 1 Sonnet implementer)

**Start:** `44f9134` (= origin). The Simple-view pilot was preserved and is not included. The audit folder was read-only.

**Lead (Opus):** set the policy and reviewed the exact diff.
- A run is finalized only at COMPLETE or PARTIAL. A failed retry keeps that status and detail.
- An unfinished registered run is recorded FAILED even with a stored report; the detail carries `report_id` and a note.
  The report itself is never changed.
- Best-effort logging is separated from the database update. The original exception is re-raised with `egx_run_state`.
- The scheduled-command wording now states the real outcome.

**Implementer (Sonnet):** requested `sonnet`; the transcript reports `claude-sonnet-5-5`.
- Code: `pipeline.run_daily` and `_record_failed_run`, and `cli.cmd_scheduled`.
- Tests: `tests/invariants/test_d1_failure_state_residuals.py`, 12 items. On the previous code (the old `pipeline.py` and
  `cli.py` swapped in temporarily): 8 failed and 4 controls passed.
- R3 corrections: READINESS wording, plus a dated correction note in the 2026-10-11 entry above. Prior evidence and
  the commit message of `44f9134` are unchanged.
- The worker wrote the code before the tests and recorded the before-results by swapping the old sources back in.
- Token use was not measured.

**Verification (final diff, run once):** pytest on `tests/invariants`, `tests/unit/test_cli_import.py`,
`tests/unit/test_report_render_banner.py` and `tests/unit/test_api_app.py` (JUnit): 587 collected, 587 passed,
0 failed, 0 skipped. That includes the 12 new items and the 30 D1/D5/D6 tests. The full backend suite and the
frontend checks were not rerun, because no frontend code changed.

**Limits:**
- If the database itself cannot be updated, the run can still show STARTED; this is reported as `not_recorded`.
- No backup or checkpoint is taken after a failed scheduled run.
- D3 and D13 remain the next financial milestone.
- No real home, holding, ledger, collector, scheduler, budget, fee or gate was changed. NOT VALIDATED.

## 2026-10-11 (later): D13, correction versus recorded corporate-action entitlement (lead: `claude-opus-5-5`; 1 Sonnet implementer)

**Start:** `41a7df6` (= origin). The Simple-view pilot was preserved and is not included. The review probe folder was
read-only, and no other writer was active.

**Diagnosis (Opus):**
- `derive_corporate_action_events` writes each entitlement once (`ca:<lane>:<account>:<action>`), with the holding at
  the ex-date open and a fixed amount, and never re-derives it.
- `rebuild` only warns when holdings later differ.
- `ops.entry.ledger_problem`, the one gate for owner entries and CSV ledger rows, refused only on `BookError`.

**Policy:** atomic refusal of an entry that makes a recorded dividend entitlement stale.
- The check covers a new or changed mismatch only.
- A pre-existing mismatch is reported by `entitlement_inconsistencies`, not blocked and not restated.
- Restatement is deferred.

**Implementer (Sonnet):** requested `sonnet`; the transcript reports `claude-sonnet-5-5`.
- Changes: `ops/entry.py`, and `tests/invariants/test_d13_entitlement_correction.py` (12 items).
- The tests were written first and run on the old code: 8 failed and 4 passed.
- The worker made one bare `python3` call against the rules. It hung, was stopped, and edited nothing; no stray process
  remained.

**Lead review:** recorded split/bonus adjustments were removed from the gate. `_adjust`, and the `_shares_at_open`
rebuild through it, apply the factor to the holding at that time, so a correction before a split already gives the right
share count, and refusing it would block a correct entry. The two split/bonus tests became accepted controls (100 and 55
shares). Final classification of the 12 items:
- **6 demonstrated before-fix failures:** the regression, the chronological variant, paid income, the backdated fill,
  the CSV route and the diagnostic.
- **6 controls:** the price-only correction, no corporate action, an unchanged ex-date holding, cash warnings, split and
  bonus.

**Verification (final diff, run once):** pytest on `tests/invariants`, `tests/unit/test_owner_entries.py`,
`tests/unit/test_cli_import.py`, `tests/unit/test_api_app.py` and `tests/unit/test_ui_app.py` (JUnit): 624 collected,
624 passed, 0 failed, 0 skipped. No frontend code changed.

**Limits:**
- An owner cannot yet restate such a purchase through the app.
- Already-inconsistent histories are only reported.
- Synthetic stores only.
- NOT VALIDATED.

## 2026-10-11 (latest): D3, point-in-time clocks for the legacy research variant replay (lead: `claude-opus-5-5`; the same Sonnet implementer, reused)

**Start:** `675030b` (D13, = origin). The Simple-view pilot was preserved. The review probes were read-only, and the
worker ran copies in scratch.

**Diagnosis (Opus):** `simulate_variant` ranked on point-in-time decision inputs but read latest-version data elsewhere:
- sizing used `ctx.closes`;
- fills used `ctx.bars`;
- marks used `ctx.marks`, from a `_Context` without a cutoff.

**Policy:** mirror the continuous replay's interval rule (DR-009 section 10.2).
- The decision at s reads what was known at `_cutoff(s)`, for both ranking and sizing.
- Each interval's fills, volume and marks read the bars known at the next decision's cutoff.
- A missing close fails explicitly.
- The knowledge clock is unchanged.
- The version is `variant-replay/2`, recorded with the availability hash in each variant and selection trial.
- Only current-version variant trials supply Sharpes to the spread, through one selector in `registry`. The counts are
  unchanged.
- Stale supporting trials are refused (`VARIANT_REPLAY_STALE`). Old records are untouched.

**Implementer:** the same Sonnet worker, reused with a fresh task. Requested `sonnet`; the transcript reports
`claude-sonnet-5-5`.
- Files: `research/{registry,runner,continuous,strategy_binding,loop}.py`, `tests/evidence_helpers.py` (fixtures carry
  the version), the new `tests/invariants/test_d3_variant_replay_clocks.py` (18 items) and one changed expectation in
  `tests/invariants/test_continuous_runner.py`.
- The tests were written first. On HEAD, run from a `git archive` copy in scratch: 16 failed and 2 controls passed.

**Numbers (synthetic):**
- Sizing close: 109.41 before, 72.94 after.
- Variant Sharpe on the plain store: 0.0637949787.
- With a late revision of the decision and the next 3 sessions: 0.0544202030 before, with 65 returns changed;
  identical to plain after.
- With the decision session revised 30 h after its cutoff: 0.0350994331 before, with 65 returns changed; identical
  after.
- The independent probe's figures (71.22 versus 47.48; Sharpe 0.0501246 to 0.0299300, 100 returns) are recorded as its
  own evidence and were not rerun here.

**Lead review:**
- Accepted the changed continuous-runner test. The old expectation (a fold-1 revision recorded after fold 2's cutoff
  changes fold 3) relied on latest-version marks. Under the policy each interval's book is fixed by what was known at
  its end. The test still asserts earlier folds unchanged and a later fold changed, with the revision moved to fold 2's
  cutoff session.
- Confirmed that `strategy_binding`'s spread re-derivation concerns continuous candidates only.
- The legacy marks staying unadjusted for splits and the trial `data_hash` staying latest-version are recorded as limits.

**Verification (final diff, run once):** pytest on `tests/invariants`, `tests/unit/test_research_runner.py`,
`tests/unit/test_cli_explore.py`, `tests/unit/test_api_app.py`, `tests/unit/test_ui_helpers.py` and
`tests/unit/test_ui_plain.py` (JUnit): 700 collected, 700 passed, 0 failed, 0 skipped. No frontend code changed.

**Limits:**
- Earlier research results must be rerun before they count.
- A historical import recorded after the period is not tradable on the recorded clock (deliberate).
- No approval was changed.
- Synthetic evidence only.
- NOT VALIDATED.

## 2026-10-16: writer-lock ownership and crash recovery, D4 (lead: `claude-opus-5-5`, effort high; 1 Sonnet implementer)

**Start:** `87086c6` (= origin). The Simple-view pilot, the tooling changes (`CLAUDE.md`, `.claude/`) and `docs/APP.md`
were preserved and are not part of this change. `egxlab` imports resolved to this checkout's `src/`. The review folder
`review_deepseek_comprehensive_20261011` was read only; its probe was copied to scratch and adapted.

**Reproduced (old protocol: O_EXCL PID file; a dead PID was unlinked and recreated; `close()` unlinked
unconditionally):**
- Review probe on this checkout: two processes both opened one synthetic store; ownership intervals intersected by
  0.674 s. `close()` removed a replacement owner's lock file.
- The new regression file on the unchanged code: 31 tests, 19 failed, 9 passed, 3 skipped (POSIX-only). Concurrent
  recovery overlapped (0.2785 s with a legacy dead PID, 0.2645 s after a killed holder); empty or malformed lock text
  blocked every writer forever; a failed migrate or connect leaked the lock; `_pid_alive` called access-denied or
  unknown `OpenProcess` failures dead.

**Protocol selected (Opus):** ownership is an OS exclusive lock held on an open descriptor of the persistent
`<db>.writer.lock`; egxlab never removes the file and never decides ownership from its text.
- **Acquire:** open (create if missing, never truncate), then a non-blocking lock: Windows `msvcrt.locking` on one byte
  at offset 2^20 (past the text, so other processes can still read it); elsewhere `fcntl.flock(LOCK_EX | LOCK_NB)`.
  Busy: `WriterLocked`, with the holder's text as a diagnostic. Once locked, the text is replaced by
  `egxlab-writer/2 pid=<pid>`.
- **Release:** `close()` releases only the descriptor this store acquired (explicit unlock on Windows, then close).
  It is idempotent; read-only and `take_lock=False` stores release nothing; nothing is unlinked.
- **Initialization failure:** any exception after the lock is taken (connect, pragmas, migrate) closes the connection
  and releases this call's own lock, then re-raises. A contender that never acquired raises `WriterLocked` and
  touches nothing.
- **Crash recovery:** the OS drops the lock with the process; the next opener simply acquires. No PID check, no
  unlink, no recovery race. Several contenders after a crash are serialized by the kernel.
- **Liveness (legacy only):** `_pid_alive` is True unless the process is provably gone (Windows: `OpenProcess` fails
  with ERROR_INVALID_PARAMETER, or the exit code is not STILL_ACTIVE; POSIX: `ProcessLookupError`). Access denied or
  any other doubt counts as alive.
- **Compatibility:** a bare-PID text (written by the old version) whose process is alive or uncertain is refused with
  `WriterLocked` and left in place; a provably dead one, empty, malformed or v2 text is adopted. After the first new
  open, older egxlab versions refuse this store (they read non-numeric text) until the owner removes the file by hand.
- The lock descriptor is non-inheritable, so child processes started by a writer do not hold it.
- `selfcheck.check_kill_and_recover` now measures ownership (`writer_lock_held_at_kill`,
  `writer_lock_held_after_recovery`) instead of file existence.

**Implementer:** one `egx-implementer`; requested `sonnet` (the client did not report the effective model); 72,029
subagent tokens, 33 tool uses, about 20.5 min. Files: `src/egxlab/db/store.py`, `src/egxlab/ops/selfcheck.py`,
`tests/unit/test_selfcheck_verdicts.py` (keys and texts), new `tests/invariants/test_writer_lock_ownership.py`
(31 tests). The tests were written first. Deviations it reported and the lead accepted: a per-worker skew after the
dead-PID barrier (perturbation only; synchronization stays the barriers), without which the old code did not overlap
deterministically; ASCII-digit check for legacy text.

**Tests (real subprocesses, barrier and stdin/stdout handshakes; synthetic homes):** contention and read-only access
while held; 4 contenders racing over 4 stale states (legacy dead PID, killed holder, empty, malformed) with adversarial
scheduling at the real dead-PID check, a clock-free O_EXCL critical-section marker and pairwise interval intersection;
stale or non-owning close; owned-process termination with bounded re-acquisition; migrate and connect failures, and a
failed initialization while another process holds; liveness errors via a fake kernel32; legacy live/uncertain refusal;
adoption of unowned text; same-process reopen, second open refused, non-inheritable descriptor.

**Verification:**
- Implementer: the new file 3 runs, 28 passed, 3 skipped each (21-23 s); max interval intersection negative (3-11 ms
  gaps); re-acquisition after a kill 0.016-0.062 s. Callers (store, selfcheck verdicts, ledger writer, collector
  bridge and adapter, D13, D1 x2, API, CLI, UI, rules evidence, shortcut installer): 370 passed.
- Lead: the focused set (new file, `test_store_marketdata.py`, `test_selfcheck_verdicts.py`): 53 tests, 0 failed,
  3 skipped. The review probe on the new code: one owner, one `WriterLocked`, intersection 0.0 (its dead-PID barrier is
  reached only by the holder, so it times out; adaptation explained in the evidence README). The real CLI
  kill-and-recover check on a synthetic demo home: the killed `daily` held the lock at the kill; recovery COMPLETE under
  the same run id, 1 run, 1 report, lock free afterwards.
- Final check on the finished diff (run once): pytest on `tests/invariants` plus the caller unit files
  `test_store_marketdata`, `test_selfcheck_verdicts`, `test_collector_bridge`, `test_collection_adapter`, `test_api_app`,
  `test_api_ml`, `test_cli_explore`, `test_cli_import`, `test_rules_evidence`, `test_ui_helpers`,
  `test_app_shortcut_installer` (JUnit `final_check_junit.xml`): 928 tests, 0 failures, 0 errors, 3 skipped (the POSIX
  liveness cases), 723 s. The full backend suite and the frontend were not run (only the store lock, selfcheck and docs
  changed).
- Evidence: `docs/evidence/writer_lock_ownership_2026-10-16/`.

**Limits:**
- Platform coverage: Windows 11 only. The POSIX `flock` and `os.kill` branches were not executed here (3 tests skip);
  a forked POSIX child shares the parent's lock (it extends ownership, it does not split it).
- Locks need a local filesystem; a home on a network or cloud-synced folder is not supported.
- The holder text is diagnostic and can briefly show the previous holder during an acquisition; it is never trusted.
- A legacy lock file whose PID was reused by an unrelated live process is refused until the owner removes it after
  confirming no old-version writer runs (deliberately fail closed; unreadable or uncertain is not proof of death).
- Mixed old and new egxlab versions writing the same store at once is unsupported; the guard above covers the
  transition only.
- Closed D3/D13 were not reopened. No real home, holding, ledger, collector, scheduler, provider budget, fee,
  admission gate or ABSTAIN rule changed. Software tests are not investment validation (NOT VALIDATED).

## 2026-10-16: dark terminal theme (lead: `claude-opus-5-5`; no worker delegated)

**Start:** `36f9917`. The Simple-view pilot (`docs/APP.md`, `web/src/App.tsx`, `web/src/pages/*`, `web/src/ui.tsx`,
untracked `web/src/simple/`) and the tooling changes (`CLAUDE.md`, `.claude/`) stay uncommitted and are not part of
this change.

**Change (styling only; owner's chart reference: background #000000, rising #da8aa0, falling #9c9c9c):**
- `web/src/styles.css`: the dark tokens become a black canvas, charcoal surfaces, off-white text and a muted pink accent
  (#da8aa0, dark text on it). Danger is a separate saturated red (#ff5d4f), so pink never means both "selected" and
  "danger"; keyboard focus is a white ring, distinct from both. New tokens `--up`/`--down` (price direction; light:
  green/red, dark: pink/grey) and `--chart-bg`/`--chart-grid`. The light theme's values are unchanged.
- `web/src/terminal/terminal.css`: the terminal's dark primitives follow the same palette (rail, tabs, dock tabs,
  selected rows and primary buttons in pink; `--t-on-accent` for text on filled accents; `--t-focus`; `table.dt .up/.down`
  use the direction tokens; dense tables use tabular numbers). DEMO (amber), REAL (blue), staged (violet), warning
  (orange) and error (red) treatments are unchanged.
- `web/src/charts.tsx`: the dated close line draws on `--chart-bg` with `--chart-grid` gridlines and a neutral crosshair
  whose labels sit on `--surface-2`.

**Not changed:** no candles are drawn anywhere. The frontend has no OHLC display path: every price chart is a
close-only line, labelled "Close only · no candles", and no data eligibility changed. The direction tokens are ready
for an eligible OHLC display, should one ever be admitted. There are no backend, financial-logic, data or admission
changes.

**Verification:** `npm run typecheck` passed; `npm run build` passed; `npx vitest run`: 18 files, 147 tests passed.
Rendered on an isolated scratch DEMO home (`egxlab --mode demo demo --replay 30`; no real home opened): terminal and
Simple views at 1440×900 and at a 375×812 mobile viewport (no horizontal scroll); chart crosshair labels, search
results, the Add-panel menu, the light theme and the demo-mode empty states were all checked.

**Limits:** the Simple view's palette lives in the untracked pilot file `web/src/simple/simple.css` (plus one gauge
gradient in the pilot hunk of `pages/Overview.tsx`). It was restyled in the working tree and is committed only with
the pilot. The light theme keeps its blue accent.

## 2026-10-16 — price-candidate loader: repairs and integration (lead: Claude Code on `claude-opus-5-5`)

**Start:** `51a0a37`. The Simple-view pilot and the tooling changes stay uncommitted and are not part of this change.
Inputs: the isolated trial's two files (copied unchanged, then repaired), the independent director review
`review_loader_trial_v4_20261016/REVIEW.md` and its probe (copied into scratch, never run in place).

**Change:** re-entrant `Store.tx()` (nested blocks are savepoints; a foreign transaction is never joined) and one
transaction per candidate batch; one mask policy (`matrix.isin_event_dates` shared by the matrix and
`research_returns`, plus `gap_sessions`); `staging/candidate_integration.py` (application raw check through
`collector_bridge.snapshot` + `verify_blob` and the app's own parser, cross-source reconciliation, provenance
clarification, status); `egxlab staging price-candidate ...`; candidates API routes, a token-guarded action and the
"Candidate histories" panel. Details and the real run: `docs/evidence/loader_integration_2026-10-16/README.md`.

**Workers:** one implementation worker for the API and panel, requested `sonnet` (general-purpose agent carrying the
egx-implementer rules, because this session's project agents were not loaded); 259,694 tokens, 87 tool calls, 12.4 min
(harness notification). Its results were re-run by the lead: 161 Python tests and 10 web tests passed, typecheck clean.

**Verification:** 14 of 18 new integration tests failed before the fix; the reviewer's probe now reports `[0,0,0]` and a
withheld SPLIT-date return. Full suite after the transaction change: 1532 passed, 5 skipped, 1 warning (18m31s).
Real run on a new home: COMI/INFI VERIFIED (re-parse 707/707, 709/709), 13/13 cross-source pairs IDENTICAL, collector
and v4 unchanged. An ISIN-wide BLOCKING DATE_CONFLICT in the new home still blocks COMI/INFI research there.
No gate was relaxed; no investment claim. NOT VALIDATED.

### Follow-up: independent review of `336719b` (Opus, egx-reviewer rules; 192,389 tokens, 25 tool calls)
Review: `docs/evidence/loader_integration_2026-10-16/review_336719b/REVIEW.md`. Findings and repairs (each reproduced
first by a failing regression test):
- HIGH-1: a CROSS_SOURCE_CONFLICT scoped to exact series ids did not block the superseded trial series or a verified
  copy staged after the reconciliation, so returns were still served. Now `research_returns` refuses a superseded
  derivative, the conflict is scoped to the candidate's whole lineage (`candidate_integration.lineage`), and a
  verification carries every series-scoped BLOCKING issue onto the new copy. Tests for both orders.
- LOW-2: an engine-level rollback inside a nested `tx()` replaced the original error; rollbacks now run only while a
  transaction is open.
- LOW-3: `verify-raw` copied evidence without a destination guard; it now calls
  `collector_bridge._guard_destination` (a review home inside the collector is refused).
Checks: candidate/adapter/integration/API tests 117 passed; store, attempt, lock and ledger invariants 164 passed,
3 POSIX skips. INFO items (orphan blob on a failed batch, per-handle transaction depth, one-sided sessions not
reported by reconciliation) are recorded in the review and left as is.

## 2026-10-16 — quant platform: contracts, momentum, pairs, Monte Carlo, workbench UI (lead: `claude-opus-5-5`)
Design: `docs/decisions/DR-011-quant-platform.md` (one panel/cost/result contract; engine registry; capability matrix).
- `quant/{panel,costs,experiments,workbench}.py`; engines `momentum` (drives the existing research runner: replay,
  trial register, walk-forward, holdout guard, DSR, equal-weight benchmark through the same replay; signal study for
  staged data), `pairs` (training-only Engle-Granger screening and OLS hedge, z-score rules, two-leg accounting with
  next-session fills and failed-fill retries, HYPOTHETICAL borrow required), `montecarlo` (gap-respecting block
  bootstrap or labelled parametric normal/t, rebalancing with costs, bands, drawdowns, breaches, VaR/ES, stresses,
  dependence checks, resource bound).
- Shared change: optional `min_factor` floor in `execution.definition` (bodies without it unchanged); `runner._Run`
  also carries the replay's events and equity for display.
- Bugs found by the tests and fixed: zero-trade momentum runs crashed building the drag series; generated replay data
  needs the `available` clock (labelled retrospective). Test design corrections: 30 holdout sessions give 29 returns;
  Engle-Granger needs a longer synthetic window for power.
- UI/API worker: requested `sonnet` (general-purpose agent with the egx-implementer rules); 215,893 tokens, 33 tool
  calls. Lead re-ran: Python 104 passed (API + quant), web terminal 52 passed, typecheck and build clean. Browser:
  scratch demo home, Quant workbench panel, momentum replay on DEMO data recorded SUCCEEDED (62 trades, fees EGP 124),
  CSV export verified.
- Dependencies installed (additions only): statsmodels 0.15.0, arch 8.0.0, PyPortfolioOpt 1.6.0, cvxpy 1.9.3,
  QuantLib 1.44, lightgbm 4.7.0; the formerly skipped arch test now passes (9/9). NOT VALIDATED; no investment claim.

### 2026-10-16 — frontier, options, fixed income, factors, valuation, LightGBM; review of `ac3f16f` repaired
- New engines: `frontier` (PyPortfolioOpt/CVXPY; local HRP because PyPortfolioOpt 1.6.0's HRPOpt fails on SciPy 1.18),
  `options` and `fixed_income` (QuantLib 1.44; worker: requested `sonnet`, general-purpose with egx-implementer
  rules, 237,085 tokens, 54 tool calls; 35 + 63 tests, re-run by the lead), `factors`, `valuation`; LightGBM added to
  the DR-010 ML catalogue with an expected-calibration-error metric; `egxlab quant engines|run|list|show|export|
  compare|verify` (verify re-hashes every saved artifact).
- Independent review of `ac3f16f` (Opus, 232,329 tokens, 44 tool calls): 0 HIGH, 6 MEDIUM, 4 LOW, all repaired after
  failing regressions; details in DR-011 and `docs/evidence/quant_platform_2026-10-16/review_ac3f16f/REVIEW.md`.
  Also found by the lead: the DEMO panel left the demo's split unmasked (now the matrix's one mask policy).
- Checks: quant + ML + API tests 206 passed; binding/continuous/daily-lane/runner/workflow tests 196 passed.
  Not validated; no investment claim.

### 2026-10-16/17 — advanced derivatives lab; final broad check
- `quant/derivatives_lab.py` (worker: requested `sonnet`, general-purpose with egx-implementer rules; 319,177 tokens
  cumulative): SVI smile with butterfly/Lee checks (no fitting), barrier, Asian (geometric closed form, arithmetic MC
  with control variate), digital, interest-rate swap, flat-hazard CDS and risky bond, FX-forward exposure profile
  (EE/PFE). Hypothetical inputs; no calibration; XVA/RL/HFT out of scope. 53 tests; re-run by the lead (71 with core
  and API).
- Full suite on `6efed4a`: 1728 passed, 4 skipped (3 POSIX-only, 1 symlink privilege; the arch skip now runs),
  1 warning, 19m30s.
- Independent review of `6efed4a` (Opus, 223,908 tokens): 0 HIGH, 3 MEDIUM, 4 LOW, 3 INFO; repaired (N1-N8, N10) after
  9 failing regressions; quant/ML/API tests 321 passed, web terminal 52 passed, typecheck and build clean.
