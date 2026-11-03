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

Editable (this task's own files only, until the architecture is settled):
- `docs/tasks/T-037-news-document-evidence-foundation.md`
- `src/egxlab/news/**` (new package) and the tests that cover it: `tests/unit/test_news_*.py`
- `docs/evidence/news_20261103/**` (append-only evidence index written into the repo; raw bytes stay outside)
- migrations only if a new table set is required, under the existing migration mechanism

Read only: everything else, including `src/egxlab/staging/**`, the collector, the security master, the
quantitative engine (`src/egxlab/quant/**`), `web/**` shared routes, `data/**`, and the owner's collector
output `...\outputs\egx_collection_v1` (through `egxlab.staging.collector_bridge.snapshot` only).

Out of scope: sentiment/stance/narrative models, embeddings, AI-written reports, browser automation, new
microservices, message brokers, hosted dependencies, purchases, schedule or alert installation, pushes,
integration, and any change to engine mathematics.

Overlap guard: T-028..T-036 are the parallel quantitative-engine verification/repair campaign (Hawkes, EPO,
frontier, pairs, covariance, factors, Kalman, regression, market-making, tail-risk, Monte-Carlo, ML workbench,
order book, Almgren-Chriss) plus T-024 collector outcome reporting. This task touches none of those paths.

## Acceptance

- [ ] A1 Reuse/gap matrix for capture, scheduling, DB, security master, OCR, news endpoints, UI, backup/restore — proved by: observation, artifact `outputs\aqr_news_research_package_20261103\REUSE_GAP_MATRIX.md`
- [ ] A2 Research package preserved: original ZIP untouched, SHA-256 recorded, extracted to a new dated folder with no overwrite — proved by: `PROVENANCE.md` in that folder (hash re-run twice)
- [ ] A3 Source-access evidence from this machine's normal network: exact URLs, request/response times, statuses, headers, original response bytes, robots/terms, challenges and failed routes, each with its own recorded gap if blocked — proved by: observation, artifact `outputs\aqr_news_evidence_20261103\`
- [ ] A4 Real-document extraction scorecard on a permitted, explicitly sized sample with denominators and exclusions, using the existing native-text/table path and the existing OCR (Arabic-Indic digits) — proved by: observation plus `verify.ps1` run of the scorer adapted to the existing pipeline
- [ ] A5 Timestamp vocabulary reconciled with `available_at` / `recorded_at` from `docs/WORKER_RULES.md` rule 2, and a time-respecting export where later extraction/review cannot leak into earlier snapshots — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_pit_export.py"`
- [ ] A6 Append-only fetch attempts with repeat observations and A→B→A document versions; idempotent ingestion that does not erase observation history — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_capture.py"`
- [ ] A7 Blocked/challenged/empty responses retained as attempts but never promoted to valid content — proved by: `verify.ps1 -Task T-037 -CommandLine "python -m pytest tests/unit/test_news_capture.py"`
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

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-03 03:17 | ZIP SHA-256 `5554433…352af4` verified by certutil and by python hashlib; 113 entries / 101 files extracted to a new dated folder, no overwrite | Qoder Desktop | `outputs\aqr_news_research_package_20261103\PROVENANCE.md` |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)

- 2026-11-03 03:17 Qoder Desktop: task opened at `d2d3bcc`; worktree created; research package hashed and
  extracted; scout / source-investigator / package-digest briefs dispatched read-only.

## Next action

Fill `REUSE_GAP_MATRIX.md` from the repo scout plus the package digest, then decide the storage boundary
(reuse vs new SQLite) and open the first capture/provenance implementation slice with its failing tests.
