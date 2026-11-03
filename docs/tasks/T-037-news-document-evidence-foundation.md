# T-037 — News and document evidence foundation (phase 1: evidence, then first usable pipe)

Status: IN_PROGRESS
Writer: Qoder Desktop / requested model unspecified (session default), since 2026-11-03 03:17 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-037   Branch: task/T-037   Base: d2d3bcc36bb589289779807907d3f26fd7556fee
Resources: test-home (default). No declared real home or config: this task writes no production data.
Frontend checks: needed only if a shared UI route/component is touched — coordinate with the owner first; otherwise `npm --prefix web run test` in this worktree.

## Goal

Build the first usable news/document evidence foundation for Egyptian equities — capture with provenance,
honest source health, security linking with uncertainty, rule-based event tags, a fact-review boundary, and
cited point-in-time reports/exports — after resolving the highest-value unknowns (EGX source access, real
Arabic/English document extraction, timestamp semantics) with evidence from this machine.

## Scope

Editable (this task's own files only; architecture settled 2026-11-03 in `outputs\aqr_news_foundation_20261103\ARCHITECTURE.md`):
- `docs/tasks/T-037-news-document-evidence-foundation.md`
- `src/egxlab/newsdoc/**` — new logical boundary (capture, intake, health, events, facts, export, report)
- `tests/unit/test_news_*.py`
- `fixtures/news_20261103/**` — byte-exact real captured pages copied from the outside evidence folder, used as parser fixtures
- `docs/evidence/news_20261103/**` (append-only evidence index written into the repo; raw bytes stay outside)
- `src/egxlab/library.py` — one thin public helper for the existing content-addressed original writer, and `ops/backup.py` `COPY_DIRS` only if the log shows the new byte store is uncovered
- `src/egxlab/ingest/sources.py` + `config/source_permissions.csv` — register newly probed sources as UNCERTIFIED/BLOCKED_BY_NETWORK with evidence; never set CERTIFIED (owner decision only)
`src/egxlab/news.py` stays a module: converting it to a package would rewrite five callers
(`cli.py:91`, `discovery/runner.py:30`, `ops/demo.py:24`, `pipeline.py:49`, `tests/invariants/test_pipeline_daily.py:97`) for no behavioural gain.

Read only: everything else, including `src/egxlab/staging/**`, `src/egxlab/discovery/**` (used through its public API, not edited), the collector, the security master `src/egxlab/identity/**`, the
quantitative engine (`src/egxlab/quant/**`), `web/**` shared routes plus the contested `api/contracts.py`, `api/app.py`, `web/src/schemas.ts`, `web/src/api.ts`, `web/src/pages/System.tsx` (T-023/T-024/T-032 — any endpoint/UI change needs owner coordination first), `data/**`, and the owner's collector
output `...\outputs\egx_collection_v1` (through `egxlab.staging.collector_bridge.snapshot` only).

Out of scope: sentiment/stance/narrative models, embeddings, AI-written reports, browser automation, new
microservices, message brokers, hosted dependencies, purchases, schedule or alert installation, pushes,
integration, and any change to engine mathematics. No second SQLite file, no second scheduler, no second identifier scheme.

Overlap guard: T-028..T-036 are the parallel quantitative-engine verification/repair campaign (Hawkes, EPO,
frontier, pairs, covariance, factors, Kalman, regression, market-making, tail-risk, Monte-Carlo, ML workbench,
order book, Almgren-Chriss) plus T-024 collector outcome reporting. This task touches none of those paths.

## Acceptance

- [x] A1 Reuse/gap matrix for capture, scheduling, DB, security master, OCR, news endpoints, UI, backup/restore — proved by: observation, artifact `outputs\aqr_news_foundation_20261103\REUSE_GAP_MATRIX.md`
- [x] A2 Research package preserved: original ZIP untouched, SHA-256 recorded, extracted to a new dated folder with no overwrite — proved by: `PROVENANCE.md` in that folder (hash re-run twice)
- [x] A3 Source-access evidence from this machine's normal network: exact URLs, request/response times, statuses, headers, original response bytes, robots/terms, challenges and failed routes, each with its own recorded gap if blocked — proved by: observation, artifact `outputs\aqr_news_evidence_20261103\`
- [ ] A4 Real-document extraction scorecard on a permitted, explicitly sized sample with denominators and exclusions, using the existing native-text/table path and the existing OCR (Arabic-Indic digits) — proved by: observation plus `verify.ps1` run of the scorer adapted to the existing pipeline
- [ ] A5 Timestamp vocabulary reconciled with `available_at` / `recorded_at` from `docs/WORKER_RULES.md` rule 2, and a time-respecting export where later extraction/review cannot leak into earlier snapshots — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_pit_export.py"`
- [x] A6 Append-only fetch attempts with repeat observations and A→B→A document versions; idempotent ingestion that does not erase observation history — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_capture.py"`
- [x] A7 Blocked/challenged/empty responses retained as attempts but never promoted to valid content — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_capture.py"`
- [ ] A8 Security linking uses the existing security master identities and records unknown/ambiguous as states, not as guesses — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_identity.py"`
- [ ] A9 Extracted candidates are stored separately from confirmed facts; unconfirmed facts are excluded from the quantitative export — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_facts.py"`
- [ ] A10 Arabic-Indic and Western digits, signs, units, periods, consolidated/standalone scope handled and tested; document text treated as data (injection-negative control) — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_numbers.py tests/unit/test_news_injection.py"`
- [ ] A11 As-of reproducibility after later arrivals and corrections; interrupted ingestion restarts without duplication — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_pit_export.py tests/unit/test_news_capture.py"`
- [ ] A12 Backup/restore via the existing facilities covers the new store — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_backup.py"`
- [ ] A13 Every check run through `scripts\verify.ps1` with the tested identity recorded; nothing reported that was not run.

## Owner decisions

- 2026-11-03 "Build the first usable news/document evidence foundation for Egyptian equities… Historical
  purchased market data is deferred. This assignment does not require buying it." — delivery-director
  assignment (this session), verbatim excerpts in `## Goal`/`## Scope`
- 2026-11-03 "Use existing approved collector paths where suitable. Honour cooldowns. Keep tests bounded and
  rate-limited. Do not bypass access controls, CAPTCHAs or paywalls; do not use stealth tools, rotating
  proxies or copied browser credentials." — delivery-director assignment. This is the written authorisation
  for bounded, rate-limited HTTP GETs of public source pages and documents from this machine's normal network,
  restricted to listings, robots/terms and a small sample of documents. It is not authorisation for live
  market-data requests, logins, credential use or any access-control bypass.
- 2026-11-03 "Do not implement sentiment, embeddings, autonomous AI reports or narrative tracking in this
  assignment. Record their entry criteria and interfaces." — delivery-director assignment.
- 2026-11-03 "Finish at READY_FOR_INTEGRATION if accepted. Do not integrate, push, deploy, replace the
  installed collector, change recurring schedules or launch unattended collection under this assignment." —
  delivery-director assignment.
- 2026-11-03 "Borsa means the 7ashraf/borsa GitHub project, not Al Borsa News." — delivery-director assignment.

## Bookkeeping-only paths

This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-03 01:21 | PASS | `task/T-037` @ `9f3cdbd`, `egxlab` → `…\AQR-EGX-wt\T-037\src\egxlab\__init__.py`, `ROOT` → `…\AQR-EGX-wt\T-037` | `python -c "import egxlab, egxlab.config as c; print(egxlab.__file__); print(c.ROOT)"` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T012119767Z_946aba_9f3cdbd1\stamp.json` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-03 02:07 | FAIL | `task/T-037` @ `46366b1`; test-home | `python -m pytest tests/unit/test_news_health.py` → 8 failed, 6 passed (stale threshold was 168 *days* not 7; test bodies lacked a real WAF marker) | `…\outputs	asks\T-037uns61103T020700279Z_cbe601_46366b1c` |
| 2026-11-03 02:08 | PASS | `task/T-037` @ `46366b1` (clean tree); python 3.12.14, `egxlab` → `…\AQR-EGX-wt\T-037\src`, test-home | `python -m pytest tests/unit/test_news_health.py tests/unit/test_news_capture.py` → 41 passed | `…\outputs	asks\T-037uns61103T020830213Z_6e7231_46366b1c` |
| 2026-11-03 02:00 | PASS | `task/T-037` @ `9f3cdbd` + dirty-digest `60403210…7473b` (6 changed paths: this file, `src/egxlab/library.py`, `src/egxlab/newsdoc/{__init__,records,capture}.py`, `tests/unit/test_news_capture.py`); python 3.12.14, `egxlab` → `…\AQR-EGX-wt\T-037\src`, test-home | `python -m pytest tests/unit/test_news_capture.py` → 27 passed | `…\outputs	asks\T-037
uns61103T020019609Z_b37dba_9f3cdbd1` |
| 2026-11-03 03:17 | ZIP SHA-256 `5554433…352af4` verified by certutil and by python hashlib; 113 entries / 101 files extracted to a new dated folder, no overwrite | Qoder Desktop | `outputs\aqr_news_research_package_20261103\PROVENANCE.md` |
| 2026-11-03 03:33 | Repo capability inventory at `d2d3bcc` (read-only scout, spot-checked by the writer): capture/provenance, polite transport, budgets, identity master, library version/permission store, migrations, run-verdict contract all EXIST. Real gaps: attempt log for failed/challenged fetches, per-source health, event tags, watched-folder driver, fact candidate→confirmed, backup coverage for byte stores, PIT export | Qoder Desktop / session model (Explore scout) + writer grep checks | `outputs\aqr_news_foundation_20261103\REUSE_GAP_MATRIX.md` |
| 2026-11-03 03:34 | First-hand source access, 16 HTTP(S) transactions, ≥3 s spacing, no evasion: EGX beta partially reachable (12 disclosures embedded with naive `dateStamp`; robots/sitemap blocked by F5 BIG-IP ASM; attachments XHR-only); `www.egx.com.eg` TLS reset ×2; Enterprise WP REST fully reachable (70,150 posts, `date`+`date_gmt`, no challenge); CIB IR behind Imperva challenge; Mubasher robots `Disallow: /api/`, not collected; EGX XBRL UNKNOWN | Qoder Desktop / session model (source investigator) | `outputs\aqr_news_evidence_20261103\FINDINGS.md` + `raw/`, `meta/`, `manifest.csv` |
| 2026-11-03 03:40 | Vault recovery (read by the writer): `4 Data and Sources/Daily Pipeline and Releases/Market Data Foundation and Daily Pipeline.md:59` records that **Borsa** is a provider/quote wrapper, not a new EGX dataset, and **Egy-Finance-Radar** "exists and supplies useful per-symbol error, conflict and per-field provenance ideas, but still uses Yahoo and static fallback data"; the implementation's NOVA report rejects direct code/data import and recommends selective pattern adaptation. Exact Egy-Finance-Radar owner/name URL: NOT RECOVERED YET — vault grep and `outputs` grep for `Egy-Finance|Radar` returned no other hit; this is a failed search, not evidence the project never existed. Line 57 also records an existing "information service" with retrieval accounting, raw stores, RSS, document extraction/search and source parsers | Qoder Desktop | this file; vault note cited above |
| 2026-11-03 03:41 | A reusable, intact PaddleOCR venv exists at `outputs\claude_paddleocr_arabic_trial_20261024\env\` (892 MB, `Scripts\python.exe` present) with both pinned models under `models\`; no new install is needed for an OCR arm | Qoder Desktop | `…\claude_paddleocr_arabic_trial_20261024\ENVIRONMENT_AND_PROVENANCE.md` |
| 2026-11-03 04:00 | Capture slice implemented and tested (27 green): `FetchAttempt`/`PublicationClaim` records plus `newsdoc.capture` promotion rules. Two real defects found by the tests and fixed — a bare `YYYY-MM-DD` stamp was being read as midnight instead of end-of-day Cairo, and an impossible date (`2026-13-40`) raised instead of being recorded UNPARSEABLE. | Qoder Desktop | `src/egxlab/newsdoc/`, `tests/unit/test_news_capture.py` |
| 2026-11-03 04:00 | `library.add_document` derives `available_at` from the `published_at` it is given, so capture never passes the page's printed date: a source-stated time becomes a `PublicationClaim` row and the document stays available from the moment we held it. A revision without a reason is retained as an attempt only — v1 survives, nothing is overwritten. | Qoder Desktop | REUSE_GAP_MATRIX.md §1, `tests/unit/test_news_capture.py` |
| 2026-11-03 04:08 | Source health landed (`newsdoc/health.py`) and is derived only from `FetchAttempt` rows: UNKNOWN when nothing was tried, BLOCKED only when the source refused us (challenge / robots / 401-403-407), STALE only when the newest attempt failed *and* the last usable content is older than the threshold, DEGRADED for reachable-but-empty or mixed windows, HEALTHY only when every attempt in the window returned content. Every record names its attempt ids and the reason is an evidence sentence. | Qoder Desktop | `tests/unit/test_news_health.py` |
| 2026-11-03 04:08 | Two defects found by the health tests, not by reading the code: `DEFAULT_STALE_HOURS` was being passed as `timedelta(days=…)`, making the stale threshold 168 days, and a synthetic block page that did not contain a real vendor marker was promoted as CONTENT — the marker list is byte-anchored, so the test body was wrong as well as the code being wrong. Both fixed; the FAIL stamp above is kept on record. | Qoder Desktop | stamp `20261103T020700279Z_cbe601_46366b1c` |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-03 04:08 Qoder Desktop: capture slice committed (`46366b1`); health slice written on top of it — 41 tests green under the harness
  (`20261103T020830213Z_6e7231_46366b1c`) after one honest FAIL run.
- 2026-11-03 04:00 Qoder Desktop: capture/provenance slice landed — `library.keep_bytes` made public, `newsdoc/records.py` and
  `newsdoc/capture.py` written, 27 unit tests green under the harness (stamp `20261103T020019609Z_b37dba_9f3cdbd1`). A1/A2/A3
  ticked from the existing artifacts; A6/A7 ticked from this run.
- 2026-11-03 03:17 Qoder Desktop: task opened at `d2d3bcc`; worktree created; research package hashed and
  extracted; scout / source-investigator / package-digest briefs dispatched read-only.

## Next action

Add `src/egxlab/newsdoc/events.py` — rule-first event tagging (dividend / results / capital action / trading status / governance) that links
through the existing security master and stores MATCHED / AMBIGUOUS / UNMATCHED as states rather than guesses — proved by
`tests/unit/test_news_events.py` run through `verify.ps1 -Task T-037`.
