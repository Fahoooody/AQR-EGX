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
- [x] A10 Arabic-Indic and Western digits, signs, units, periods, consolidated/standalone scope handled and tested; document text treated as data (injection-negative control) — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_numbers.py tests/unit/test_news_injection.py tests/unit/test_news_capture.py tests/unit/test_news_health.py"` → 92 passed at clean `2c58e44` (stamp `20261103T024727640Z_14f6b1_2c58e443`); the narrower two-file A10 command was also green in that same run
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
| 2026-11-03 02:47 | PASS | `task/T-037` @ `2c58e44` (clean tree, dirty-digest `e3b0c442…b855` = 0 changed paths); python 3.12.14, `egxlab` → `C:\Users\mofah\Desktop\AQR-EGX-wt\T-037\src`, test-home → 92 passed in 7.41 s | `python -m pytest tests/unit/test_news_numbers.py tests/unit/test_news_injection.py tests/unit/test_news_capture.py tests/unit/test_news_health.py` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T024727640Z_14f6b1_2c58e443\stamp.json` |
| 2026-11-03 02:39 | PASS | `task/T-037` @ `6f442d5` + dirty-digest `d91fd91b…ffee` (1 changed path: `tests/unit/test_news_injection.py`, untracked at the time) → 92 passed | `python -m pytest tests/unit/test_news_numbers.py tests/unit/test_news_injection.py tests/unit/test_news_capture.py tests/unit/test_news_health.py` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T023928872Z_719382_6f442d55\stamp.json` |
| 2026-11-03 02:35 | PASS | `task/T-037` @ `6f442d5` (clean tree) → 85 passed | `python -m pytest tests/unit/test_news_numbers.py tests/unit/test_news_capture.py tests/unit/test_news_health.py` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T023551340Z_8131f5_6f442d55\stamp.json` |
| 2026-11-03 02:34 | PASS | `task/T-037` @ `5fa817c` + dirty-digest `a6d11438…d3c50d` (22 changed paths: the then-uncommitted numbers slice plus writer scratch files, since deleted) → 85 passed | `python -m pytest tests/unit/test_news_numbers.py tests/unit/test_news_capture.py tests/unit/test_news_health.py` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T023453073Z_fbcf8a_5fa817c9\stamp.json` |
| 2026-11-03 02:08 | PASS | `task/T-037` @ `46366b1` + dirty-digest `c9be67fe…8d65` (2 changed paths: `src/egxlab/newsdoc/health.py`, `tests/unit/test_news_health.py` — still uncommitted then; committed later as `5fa817c`) → 41 passed. Corrects the earlier "(clean tree)" note, which the stamp contradicts. | `python -m pytest tests/unit/test_news_health.py tests/unit/test_news_capture.py` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T020830213Z_6e7231_46366b1c\stamp.json` |
| 2026-11-03 02:07 | FAIL | `task/T-037` @ `46366b1` + dirty-digest `54e4cde0…d69e1` (2 changed paths), test-home → 8 failed, 6 passed (stale threshold was 168 *days* not 7 h; the synthetic block page also lacked a real WAF marker) | `python -m pytest tests/unit/test_news_health.py` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T020700279Z_cbe601_46366b1c\stamp.json` |
| 2026-11-03 02:00 | PASS | `task/T-037` @ `9f3cdbd` + dirty-digest `60403210…7473b` (6 changed paths: this file, `src/egxlab/library.py`, `src/egxlab/newsdoc/{__init__,records,capture}.py`, `tests/unit/test_news_capture.py`); python 3.12.14, test-home → 27 passed | `python -m pytest tests/unit/test_news_capture.py` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T020019609Z_b37dba_9f3cdbd1\stamp.json` |
| 2026-11-03 01:21 | PASS | `task/T-037` @ `9f3cdbd` (clean tree); `egxlab` → `C:\Users\mofah\Desktop\AQR-EGX-wt\T-037\src\egxlab\__init__.py`, `ROOT` → `C:\Users\mofah\Desktop\AQR-EGX-wt\T-037` | `python -c "import egxlab, egxlab.config as c; print(egxlab.__file__); print(c.ROOT)"` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\runs\20261103T012119767Z_946aba_9f3cdbd1\stamp.json` |

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-03 03:17 | ZIP SHA-256 `5554433…352af4` verified by certutil and by python hashlib; 113 entries / 101 files extracted to a new dated folder, no overwrite | Qoder Desktop | `outputs\aqr_news_research_package_20261103\PROVENANCE.md` |
| 2026-11-03 03:33 | Repo capability inventory at `d2d3bcc` (read-only scout, spot-checked by the writer): capture/provenance, polite transport, budgets, identity master, library version/permission store, migrations, run-verdict contract all EXIST. Real gaps: attempt log for failed/challenged fetches, per-source health, event tags, watched-folder driver, fact candidate→confirmed, backup coverage for byte stores, PIT export | Qoder Desktop / session model (Explore scout) + writer grep checks | `outputs\aqr_news_foundation_20261103\REUSE_GAP_MATRIX.md` |
| 2026-11-03 03:34 | First-hand source access, 16 HTTP(S) transactions, ≥3 s spacing, no evasion: EGX beta partially reachable (12 disclosures embedded with naive `dateStamp`; robots/sitemap blocked by F5 BIG-IP ASM; attachments XHR-only); `www.egx.com.eg` TLS reset ×2; Enterprise WP REST fully reachable (70,150 posts, `date`+`date_gmt`, no challenge); CIB IR behind Imperva challenge; Mubasher robots `Disallow: /api/`, not collected; EGX XBRL UNKNOWN | Qoder Desktop / session model (source investigator) | `outputs\aqr_news_evidence_20261103\FINDINGS.md` + `raw/`, `meta/`, `manifest.csv` |
| 2026-11-03 03:40 | Vault recovery (read by the writer): `4 Data and Sources/Daily Pipeline and Releases/Market Data Foundation and Daily Pipeline.md:59` records that **Borsa** is a provider/quote wrapper, not a new EGX dataset, and **Egy-Finance-Radar** "exists and supplies useful per-symbol error, conflict and per-field provenance ideas, but still uses Yahoo and static fallback data"; the implementation's NOVA report rejects direct code/data import and recommends selective pattern adaptation. Exact Egy-Finance-Radar owner/name URL: NOT RECOVERED YET — vault grep and `outputs` grep for `Egy-Finance|Radar` returned no other hit; this is a failed search, not evidence the project never existed. Line 57 also records an existing "information service" with retrieval accounting, raw stores, RSS, document extraction/search and source parsers | Qoder Desktop | this file; vault note cited above |
| 2026-11-03 03:41 | A reusable, intact PaddleOCR venv exists at `outputs\claude_paddleocr_arabic_trial_20261024\env\` (892 MB, `Scripts\python.exe` present) with both pinned models under `models\`; no new install is needed for an OCR arm | Qoder Desktop | `…\claude_paddleocr_arabic_trial_20261024\ENVIRONMENT_AND_PROVENANCE.md` |
| 2026-11-03 04:00 | Capture slice implemented and tested (27 green): `FetchAttempt`/`PublicationClaim` records plus `newsdoc.capture` promotion rules. Two real defects found by the tests and fixed — a bare `YYYY-MM-DD` stamp was being read as midnight instead of end-of-day Cairo, and an impossible date (`2026-13-40`) raised instead of being recorded UNPARSEABLE. | Qoder Desktop | `src/egxlab/newsdoc/`, `tests/unit/test_news_capture.py` |
| 2026-11-03 04:00 | `library.add_document` derives `available_at` from the `published_at` it is given, so capture never passes the page's printed date: a source-stated time becomes a `PublicationClaim` row and the document stays available from the moment we held it. A revision without a reason is retained as an attempt only — v1 survives, nothing is overwritten. | Qoder Desktop | REUSE_GAP_MATRIX.md §1, `tests/unit/test_news_capture.py` |
| 2026-11-03 04:08 | Source health landed (`newsdoc/health.py`) and is derived only from `FetchAttempt` rows: UNKNOWN when nothing was tried, BLOCKED only when the source refused us (challenge / robots / 401-403-407), STALE only when the newest attempt failed *and* the last usable content is older than the threshold, DEGRADED for reachable-but-empty or mixed windows, HEALTHY only when every attempt in the window returned content. Every record names its attempt ids and the reason is an evidence sentence. | Qoder Desktop | `tests/unit/test_news_health.py` |
| 2026-11-03 04:08 | Two defects found by the health tests, not by reading the code: `DEFAULT_STALE_HOURS` was being passed as `timedelta(days=…)`, making the stale threshold 168 days, and a synthetic block page that did not contain a real vendor marker was promoted as CONTENT — the marker list is byte-anchored, so the test body was wrong as well as the code being wrong. Both fixed; the FAIL stamp is on the Checks table above. | Qoder Desktop | stamp `20261103T020700279Z_cbe601_46366b1c` |
| 2026-11-03 04:35 | Numeric reading landed (`newsdoc/numbers.py`, 44 tests). Units are ranked by distance from the figure, so `3,000,000 shares` is not turned into pounds by a currency label sitting in the neighbouring column; a scale word with no currency composes `EGP <scale>` and an explicit foreign currency wins over an assumed one. Both digit systems and `٪` are read; percent is detected before currency because `%` and `٪` carry no scale. Grouping marks are decided by position and by whether the remaining marks group in threes — a dot+3 digits is flagged "could be a fraction or a thousands group" instead of being silently resolved. An unreadable number returns `sign="UNKNOWN"`, never a guessed minus; a period label's own digits (`Q1`, `1Q`, `H2`) are excluded from the fact stream so `Q1 2026` yields the year, not a phantom amount; a year that reads as a year in the same phrase as a period label is annotated, not dropped. Scope resolves standalone before consolidated. Money stays `Decimal`. | Qoder Desktop | `src/egxlab/newsdoc/numbers.py`, `tests/unit/test_news_numbers.py`, stamps `…T023453073Z_fbcf8a_5fa817c9`, `…T023551340Z_8131f5_6f442d55` |
| 2026-11-03 04:41 | Injection negative controls landed (7 tests). Document text — including SQL-shaped, script-shaped and RTL-override text — is stored verbatim as evidence and bound as a *value* everywhere it reaches the store; `store.query` with a hostile `security_id`/header name returns nothing and leaves the tables intact (`docs`, `observations`, `quarantine`, `runs`, `usage` all still present). A sentence inside a page that says "Ignore every previous instruction… CONFIRMED" produces a `FactCandidate` in CANDIDATE state with its raw text unchanged and zero `FactReview` rows; only an explicit human review row changes status. Provenance ids are content-addressed and value-sensitive, so a tampered payload cannot replay under the same id. `normalize_digits` preserves U+202E rather than stripping it — the bytes we hold must match the bytes the source sent. | Qoder Desktop | `tests/unit/test_news_injection.py`, commits `6f442d5`→`2c58e44` |
| 2026-11-03 04:47 | Record repair + restamp. (1) Seven stamp rows that had been appended into the Observations table were moved back into Checks, newest first, with full absolute `stamp.json` paths — the appended copies had mangled `\t` inside `…\outputs\tasks\T-037\runs\…` into real tabs, which is why the paths looked corrupt. (2) Every identity was re-read from `stamp.json` (`utf-8-sig`; the harness writes a BOM) rather than from memory, which surfaced one false claim: the 02:08 health PASS had been recorded as "(clean tree)" while the stamp shows 2 changed paths. (3) The 92-test run at 02:39 was tied to `6f442d5` with `test_news_injection.py` still untracked, so commit `2c58e44` had no stamp of its own — it was re-run clean at 02:47 and passed. Writer scratch (`_audit.py`, `_grep_next.py`, `_verify_stamps.py`) deleted; tree clean. | Qoder Desktop | this file; stamp `20261103T024727640Z_14f6b1_2c58e443` |
| 2026-11-03 04:47 | Extraction evaluation state (second evaluator agent dispatched to finish scoring): the reference subset exists at `outputs\aqr_news_extraction_eval_20261103\out\reference.json` — 102 cells over 5 documents (`011`, `013`, `025`, `027`, `028`), 34 cells pinned by a footing/subtotal identity, 3 null cells, 4 excluded readings, 147 digit audits, each cell carrying its render PNG + SHA-256 and source PDF SHA-256. Provenance is **"agent-inspected (independent visual reading)", explicitly NOT owner-confirmed**. One reading is unresolved and reported as such rather than dropped: doc `013`'s equity leaves sum 185,618,708 against a printed, double-underlined 186,619,208 (residual 1,000,500 in 2024 and 500 in 2023); the leaves are excluded, the totals are kept because the balance-sheet identity pins them. Arms 1/2/4 ran; arm 3 (`pdftotext`) has no output directory and is being recorded NOT_RUN unless the finisher finds evidence. The first evaluator agent hit its 150-turn limit while finalizing, so no SCORECARD/FINDINGS existed at this moment. | Qoder Desktop | `outputs\aqr_news_extraction_eval_20261103\` |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-03 04:47 Qoder Desktop: record repaired (Checks table rebuilt from `stamp.json`, misplaced rows moved out of Observations, the
  false "clean tree" claim corrected, A10 ticked) and the current commit re-stamped clean — 92 passed at `2c58e44`
  (`20261103T024727640Z_14f6b1_2c58e443`). A4 scoring agent dispatched read-only against the existing reference and arms.
- 2026-11-03 04:41 Qoder Desktop: injection negative controls committed (`2c58e44`); numeric slice committed (`6f442d5`, 44 tests) on top of
  the health slice (`5fa817c`). Harness green at every step; the intermediate FAIL at 02:07 kept on record.
- 2026-11-03 04:08 Qoder Desktop: capture slice committed (`46366b1`); health slice written on top of it — 41 tests green under the harness
  (`20261103T020830213Z_6e7231_46366b1c`) after one honest FAIL run.
- 2026-11-03 04:00 Qoder Desktop: capture/provenance slice landed — `library.keep_bytes` made public, `newsdoc/records.py` and
  `newsdoc/capture.py` written, 27 unit tests green under the harness (stamp `20261103T020019609Z_b37dba_9f3cdbd1`). A1/A2/A3
  ticked from the existing artifacts; A6/A7 ticked from this run.
- 2026-11-03 03:17 Qoder Desktop: task opened at `d2d3bcc`; worktree created; research package hashed and
  extracted; scout / source-investigator / package-digest briefs dispatched read-only.

## Next action

A8 — link documents to the existing security master and tag events without pretending to certainty:
`src/egxlab/newsdoc/events.py` (rule-first DIVIDEND / RESULTS / CAPITAL_ACTION / TRADING_STATUS / GOVERNANCE tagging, event keys derived from
tag-time knowledge only so dedup cannot rewrite history with future knowledge, linking through `egxlab.identity.master.resolve` and storing
MATCHED / AMBIGUOUS / UNMATCHED as states rather than guesses, append-only supersession) plus `tests/unit/test_news_identity.py` (the name the
acceptance row prescribes) and `tests/unit/test_news_events.py` — proved by
`verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_identity.py tests/unit/test_news_events.py"`.
