# T-092 — Source-Verified Financial Figures Persistence, API & Research UI

Status: DONE (merged locally onto `claude/egx-quant-lab-build-xrej1s`, not pushed)
Writer: Antigravity / Gemini 4 Argon + Gemini 4 Hydrogen, 2026-11-15 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-092`   Branch: `task/T-092`   Base: `03e7c45` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home SQLite fixtures (`Store`), `DEMO` home replay & Playwright/Edge headless browser (zero network, zero live data mutation)
Frontend checks: Vitest component tests (`web/src/numericFacts.test.tsx`), `tsc --noEmit`, `vite build`, and Playwright e2e (`web/e2e/numeric-facts.e2e.ts`, `a11y.e2e.ts`, `contrast.e2e.ts`)

## Goal
Complete the path from captured disclosure candidates to **source-verified financial figures** backed by `extract/numeric_gate.py`:
1. Persist `NumericProposalRecord`, `ConfirmedNumericFactRecord`, and append-only `NumericDecisionEventRecord` in `Store` (`docs` table) with strict `DEMO`/`FIXTURE` vs `REAL`/`MANUAL` origin separation, quarantine recording on gate failures, point-in-time `as_of` export/filtering, and versioned restatement support.
2. Expose `GET /api/v1/research/numeric-facts` (`as_of`, `security_id`) and `POST /api/v1/actions/numeric-fact-verify` (`"numeric-fact-verify"` in `WRITE_ACTIONS`) with full session-token, Origin-header, and home-mode enforcement.
3. Add a readable, WCAG-compliant `#rs-numeric-facts` panel on `/research` (`web/src/pages/NumericFacts.tsx` + `Research.tsx`) showing confirmed point-in-time figures, revision history, audit events, and an interactive second-check verification form for `CANDIDATE` extractions.
4. Keep `src/egxlab/newsdoc/*` completely untouched and separate `DEMO` fixtures (`seed_demo_numeric_facts`) cleanly from `REAL` homes.

## Scope
Editable:
- `docs/tasks/T-092-source-verified-numeric-facts-pipeline-and-ui.md` (this file)
- `src/egxlab/extract/numeric_gate.py`
- `src/egxlab/ops/demo.py`
- `src/egxlab/api/contracts.py`
- `src/egxlab/api/service.py`
- `src/egxlab/ui/actions.py`
- `src/egxlab/api/app.py`
- `web/src/schemas.ts`
- `web/src/api.ts`
- `web/src/pages/NumericFacts.tsx`
- `web/src/pages/Research.tsx`
- `web/src/numericFacts.test.tsx`
- `web/e2e/numeric-facts.e2e.ts`
- `tests/unit/test_numeric_facts_api_and_workflow.py`

Read-only / Untouched:
- `src/egxlab/newsdoc/*` (per campaign protection / N-01 separation)
- `T-037`, live `data/`, `outputs/egx_collection_v1`

## Acceptance
- [x] `numeric_gate` provides `save_proposal`, `list_proposals`, `verify_and_store_fact`, `list_confirmed_facts`, `list_fact_events`, `load_revision_ledger`, and `seed_demo_numeric_facts` using `Store.put`/`Store.query` with append-only audit trail, restatement versioning, quarantine on failure, and strict origin separation.
- [x] `ops/demo.py:build` seeds labelled `Origin.DEMO` numeric fact proposals (confirmed v1/v2 restatement + pending OCR candidate) without mutating `build_demo` digests or leaking into `REAL` homes.
- [x] `GET /api/v1/research/numeric-facts` returns origin-filtered confirmed facts, proposals, and decision events with optional `as_of` and `security_id` filters and counts of `excluded_other_origin`.
- [x] `POST /api/v1/actions/numeric-fact-verify` validates a candidate extraction against its stored `SourceQuoteBenchmark` via an independent `SecondCheckRecord`, refusing cross-origin attempts, invalid scale/sign/scope/period checks (with quarantine), and preserving idempotent retries.
- [x] `/research` renders `#rs-numeric-facts` cleanly on desktop and mobile with Vitest coverage and Playwright e2e + axe/contrast checks passing with zero new ledger violations.

## Checks (stamps only, newest first)
All stamps under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-092\runs\<stamp>\stamp.json`.
Independent read-only review (`16fc187f`, `research`, `pro`) at `71f02d4`: `APPROVE` (`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-092\REVIEW_71f02d4.md`).

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-15T09:52:47Z | PASS | `71f02d4e` | `npm --prefix web run e2e` (`31 passed in 2.4m`: desktop & phone a11y/overflow/contrast + `numeric-facts.e2e.ts`) | `20261115T095247565Z_4c51eb_71f02d4e` |
| 2026-11-15T09:51:42Z | PASS | `71f02d4e` | `npm --prefix web run test` (`45 files / 700 passed`) | `20261115T095142775Z_75b411_71f02d4e` |
| 2026-11-15T09:51:17Z | PASS | `71f02d4e` | `npm --prefix web run typecheck` (`tsc --noEmit`) | `20261115T095117012Z_ddf15e_71f02d4e` |
| 2026-11-15T09:50:44Z | PASS | `71f02d4e` | `python -m pytest tests/unit/test_numeric_gate.py tests/unit/test_numeric_facts_api_and_workflow.py tests/unit/test_api_app.py tests/unit/test_ui_app.py tests/unit/test_api_saved_question.py tests/unit/test_api_engine_settings.py tests/unit/test_backup_restore_isolated.py --tb=short` (`106 passed, 1 deselected`) | `20261115T095044326Z_989523_71f02d4e` |
| 2026-11-15T09:18:20Z | FAIL | `03e7c45d` | RED baseline before T-092 edits | `20261115T091820999Z_e74e17_03e7c45d` |
