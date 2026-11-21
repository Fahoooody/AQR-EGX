# T-105 — End-to-End CIB Q1 2026 Earnings Verification Workflow, Stock Detail Provenance & Point-in-Time Replay

Status: DONE (review-ready, not integrated, not pushed)
Writer: Antigravity / Gemini 4 Neon (Medium), 2026-11-21 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-105   Branch: task/T-105   Base: 6ea1b607c000154710bfa05f3af4151b6a1fd670   Code HEAD: 471d55797f9c4364d27b86b2ddd1cab0075c1bd1
Resources: test-home (offline isolated SQLite fixtures & clearly labeled synthetic CIB Q1 2026 filing fixture; zero live collection, zero retained third-party PDF bytes)
Frontend checks: npm ci in this worktree's web\, typecheck, vitest (45 files / 703 passed), vite build, and Playwright e2e (33 passed: desktop + iPhone 390x844 + keyboard navigation + axe/contrast)

## Goal
Implement one end-to-end earnings verification workflow for AQR Lab reusing the `T-082`/`T-092` numeric verification gate (`src/egxlab/extract/numeric_gate.py`), the existing `/api/v1/research/numeric-facts` & `/api/v1/actions/numeric-fact-verify` paths, Stock Detail (`web/src/pages/Stock.tsx`, Finance Bento design), and point-in-time research export, anchored to CIB's Q1 2026 consolidated net profit (`17,822,042` EGP thousands -> `17,822,042,000` EGP) via a clearly labeled synthetic fixture while recording the real-file admission/retention gap.

## Scope
Editable:
- `docs/tasks/T-105-cib-earnings-verification-e2e.md` (this file)
- `src/egxlab/extract/numeric_gate.py`
- `src/egxlab/api/contracts.py`
- `src/egxlab/api/service.py`
- `tests/unit/test_numeric_gate.py`
- `tests/unit/test_cib_earnings_e2e_replay.py`
- `web/src/schemas.ts`
- `web/src/pages/Stock.tsx`
- `web/src/pages/stock.test.tsx`
- `web/e2e/stock-earnings-evidence.e2e.ts`

Read only / Untouched:
- `C:\Users\mofah\Desktop\AQR-EGX` (main checkout), `data/`, `outputs/egx_collection_v1`
- `src/egxlab/newsdoc/*` (`T-037` separation)
- `src/egxlab/staging/egx_disclosures.py` (`T-095`/`T-096` unmerged branch)
- `src/egxlab/research/paper_readiness.py` (`T-104` unmerged branch)
- Peer task worktrees `T-094`..`T-104`

Out of scope:
- Live collection, deployment, external publication, cloud changes, pushing, or committing copyrighted third-party PDF bytes.

## Acceptance
- [x] **Verify the figure (gate & clocks):** `numeric_gate` records issuer, security, metric, reporting period, consolidated basis, printed value, currency, scale, normalized value, page, row, source version, source URL, optional document SHA-256 (`None` when bytes are not retainable), and publication (`release_ts`), observation (`observed_ts`), and verification (`verified_at`) clocks; enforces independent second check and rejects missing/conflicting evidence, wrong row (`Bank's shareholders` / `ROW_LABEL_MISMATCH`), standalone scope (`17,738,347`), wrong scale, and non-monotonic clocks — proved by `20261121T170330447Z_f9b19d_481d5594` (`67 passed`).
- [x] **Show evidence in Stock Detail (Finance Bento):** Stock Detail (`web/src/pages/Stock.tsx`) renders an interactive `#st-earnings` card where activating a figure opens its provenance (filing link, page, period, basis, unit, verification status), covering verified, pending, and unavailable states at desktop (`1440x900`) and iPhone (`390x844`) viewports with keyboard navigation (`Enter`/`Escape`) and zero axe/contrast regressions — proved by `20261121T170440979Z_25fd51_481d5594` (`703 passed`) and `20261121T170108313Z_b68450_481d5594` (`33 passed`).
- [x] **Point-in-time correction replay & paper evidence:** Isolated synthetic CIB Q1 2026 fixture proves (a) pre-v1-verification cutoff returns `[]`, (b) post-v1 / pre-v2 cutoff returns v1 (`17,822,042,000` EGP), (c) pending v2 leaves v1 available, (d) post-v2-observation / pre-v2-verification cutoff still returns v1 (later verification cannot retroactively alter an earlier run), and (e) post-v2-verification cutoff returns approved v2 (`17,910,000,000` EGP); inputs and outputs saved to `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-105\evidence\` (`replay_inputs.json`, `replay_outputs.json`, `source_evidence_and_admission_gap.md`) — proved by `20261121T170330447Z_f9b19d_481d5594`.
- [x] **Independent read-only review:** Clean code commit `481d5594` has all 5 clean-SHA PASS stamps (`pytest`, `typecheck`, `vitest`, `build`, `e2e`) and independent read-only Pro review (`APPROVE`, `outputs/tasks/T-105/REVIEW_481d559.md`).

## Owner decisions
- 2026-11-21 Task prompt: "Use CIB's consolidated quarterly net profit for the period ended 31 March 2026... Check which access, retention and display uses are permitted for the route you select. Use a source link and precise page reference for the screen. If the permissions needed for a real filing fixture remain unresolved, complete the same workflow with a clearly labeled synthetic filing and report the real-file admission gap. Keep that result visible and continue the independent implementation and tests."

## Bookkeeping-only paths
This file (`docs/tasks/T-105-cib-earnings-verification-e2e.md`) and external evidence/review files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-105\`. Every code/test change requires a new `verify.ps1` stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-21T17:45:01Z | PASS (`vite build` 766ms) | `HEAD 471d5579` (clean, `0` changed paths) | `npm --prefix web run build` | `outputs/tasks/T-105/runs/20261121T174501928Z_475f3b_471d5579/stamp.json` |
| 2026-11-21T17:44:49Z | PASS (`1 file / 8 passed`, pending-loss sign regression) | `HEAD 471d5579` (clean, `0` changed paths) | `npm --prefix web run test -- src/pages/stock.test.tsx` | `outputs/tasks/T-105/runs/20261121T174449910Z_1814ce_471d5579/stamp.json` |
| 2026-11-21T17:44:29Z | PASS (`tsc --noEmit`) | `HEAD 471d5579` (clean, `0` changed paths) | `npm --prefix web run typecheck` | `outputs/tasks/T-105/runs/20261121T174429026Z_1f99ea_471d5579/stamp.json` |
| 2026-11-21T17:44:11Z | PASS (`42 passed`, incl. API pending-loss contract check) | `HEAD 471d5579` (clean, `0` changed paths) | `python -m pytest tests/unit/test_cib_earnings_e2e_replay.py tests/unit/test_numeric_gate.py tests/unit/test_numeric_facts_api_and_workflow.py tests/unit/test_default_suite_isolation.py --tb=short` | `outputs/tasks/T-105/runs/20261121T174411990Z_83f373_471d5579/stamp.json` |
| 2026-11-21T17:41:56Z | FAIL (`1 failed / 7 passed`, FAIL-first repro of pending-loss double negation: `43,000 EGP` vs `-43,000 EGP`) | `HEAD 6bec04d7` + dirty | `npm --prefix web run test -- src/pages/stock.test.tsx` | `outputs/tasks/T-105/runs/20261121T174156498Z_67f4c3_6bec04d7/stamp.json` |
| 2026-11-21T17:05:55Z | PASS (`vite build` 760ms) | `HEAD 481d5594` (clean, `0` changed paths) | `npm --prefix web run build` | `outputs/tasks/T-105/runs/20261121T170536387Z_1f97c7_481d5594/stamp.json` |
| 2026-11-21T17:05:25Z | PASS (`45 files / 703 passed`) | `HEAD 481d5594` (clean, `0` changed paths) | `npm --prefix web run test` | `outputs/tasks/T-105/runs/20261121T170440979Z_25fd51_481d5594/stamp.json` |
| 2026-11-21T17:04:26Z | PASS (`tsc --noEmit`) | `HEAD 481d5594` (clean, `0` changed paths) | `npm --prefix web run typecheck` | `outputs/tasks/T-105/runs/20261121T170410452Z_7d468a_481d5594/stamp.json` |
| 2026-11-21T17:03:52Z | PASS (`67 passed`) | `HEAD 481d5594` (clean, `0` changed paths) | `python -m pytest tests/unit/test_cib_earnings_e2e_replay.py tests/unit/test_numeric_gate.py tests/unit/test_numeric_facts_api_and_workflow.py tests/unit/test_api_app.py tests/unit/test_default_suite_isolation.py --tb=short` | `outputs/tasks/T-105/runs/20261121T170330447Z_f9b19d_481d5594/stamp.json` |
| 2026-11-21T17:03:17Z | PASS (`33 passed`, 0 axe/contrast findings) | `HEAD 481d5594` (clean, `0` changed paths) | `npm --prefix web run e2e` | `outputs/tasks/T-105/runs/20261121T170108313Z_b68450_481d5594/stamp.json` |
| 2026-11-21T16:59:47Z | FAIL (`2 failed` — axe `color-contrast` on `.tiny` inside `.btn`, fixed in `481d5594`) | `HEAD 1726c6d3` (clean) | `npm --prefix web run e2e` | `outputs/tasks/T-105/runs/20261121T165750010Z_437d56_1726c6d3/stamp.json` |
| 2026-11-21T16:40:27Z | FAIL (`9 failed` — FAIL-first TDD baseline) | `HEAD 6ea1b607` + dirty | `python -m pytest tests/unit/test_cib_earnings_e2e_replay.py -v` | `outputs/tasks/T-105/runs/20261121T164019101Z_096741_6ea1b607/stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-21 18:35 Cairo | `cibeg.com` URLs (`user-agreements`, consolidated PDF, 1Q26 release) returned 212-byte HTML WAF/bot interstitial; CIB User Agreements prohibit copying/displaying/storing without prior written consent. LSE RNS PDF (`https://www.rns-pdf.londonstockexchange.com/rns/9499D_1-2026-5-12.pdf`, 2,051,125 bytes, `sha256: 0da4aaf0cc5967413a040454529cc6cef752887d2a3ea77ae4eeadc4cbe2b8de`) inspected in-memory (no bytes retained): confirms p.4 consolidated `Net profit for the period` = `17,822,042`, `Bank's shareholders` = `17,822,085`, `Non-Controlling Interest` = `(43)`, p.20 Note 13 separate/standalone `Net profit for the period` = `17,738,347`, scale `1,000` (EGP thousands -> `17,822,042,000` EGP, EPS `15,698,437 / 3,377,936 = 4.65` EGP). LSE RNS terms restrict systematic storage/redistribution without LSEG license -> real-file retention gap recorded; walkthrough completed with clearly labeled synthetic fixture. | Antigravity / Gemini 4 Neon (Medium) | `outputs/tasks/T-105/evidence/source_evidence_and_admission_gap.md` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `471d55797f9c4364d27b86b2ddd1cab0075c1bd1` | Antigravity `research` subagent (`Model: pro`, conv `12233778-ed58-4273-932c-4a309c860ce7`, read-only) | Follow-up review of `481d5594..471d5579` pending-loss sign fix (`Stock.tsx:237-239`), API + UI regression tests, FAIL-first repro `67f4c3`, and 4 clean-SHA PASS stamps (`outputs/tasks/T-105/REVIEW_471d557.md`): 0 blocking findings. | **APPROVE** |
| `481d5594877b3d889a98077913a17893828e6252` | Antigravity `research` subagent (`Model: pro`, conv `f5badac3-3573-4fb4-add5-362caafadcb2`, read-only) | 0 blocking; 5 non-blocking notes (`outputs/tasks/T-105/REVIEW_481d559.md`) | **APPROVE** |

## Log (newest first)
- 2026-11-21 19:49 Cairo Antigravity / Gemini 4 Neon (Medium): Reproduced pending-loss double-negation (`67f4c3` FAIL), fixed `Stock.tsx:237` using `numeric_gate._signed_proposal_value` convention (`447da5ea` / `471d5579`), passed clean-SHA stamps (`83f373`, `1f99ea`, `1814ce`, `475f3b`), and received independent Pro follow-up **APPROVE** (`REVIEW_471d557.md`). Ready for local integration onto `5685ab9c`.
- 2026-11-21 19:13 Cairo Antigravity / Gemini 4 Neon (Medium): Independent read-only Pro review on `481d5594` returned **APPROVE** (`REVIEW_481d559.md`); recorded all 5 clean-SHA PASS stamps and marked `T-105` `DONE (review-ready, not integrated, not pushed)`.
- 2026-11-21 19:05 Cairo Antigravity / Gemini 4 Neon (Medium): Completed all 5 clean-SHA `verify.ps1` checks on `481d5594` (`e2e` 33 passed / 0 axe/contrast findings, `pytest` 67 passed, `typecheck` PASS, `vitest` 703 passed, `build` PASS).
- 2026-11-21 19:00 Cairo Antigravity / Gemini 4 Neon (Medium): Fixed axe `color-contrast` on Stock Detail earnings trigger (`481d5594`).
- 2026-11-21 18:54 Cairo Antigravity / Gemini 4 Neon (Medium): Saved paper PIT replay evidence packet (`replay_inputs.json`, `replay_outputs.json`, `source_evidence_and_admission_gap.md`) and committed initial implementation (`1726c6d3`).
- 2026-11-21 18:38 Cairo Antigravity / Gemini 4 Neon (Medium): Claimed `T-105` in isolated worktree `C:\Users\mofah\Desktop\AQR-EGX-wt\T-105` from `6ea1b607`, checked `T-082`/`T-092`/`T-095`/`T-096`/`T-104`, verified CIB Q1 2026 consolidated net profit (`17,822,042` EGP thousands) and source terms/admission gap in-memory without retaining PDF bytes.

## Next action
Queue `task/T-105` (reviewed code commit `481d5594` + DONE bookkeeping commit) for owner-gated integration into `claude/egx-quant-lab-build-xrej1s`. Do not push or mutate `C:\Users\mofah\Desktop\AQR-EGX` without owner authorization.
