# T-105 — End-to-End CIB Q1 2026 Earnings Verification Workflow, Stock Detail Provenance & Point-in-Time Replay

Status: IN_PROGRESS
Writer: Antigravity / Gemini 4 Neon (Medium), since 2026-11-21 18:35 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-105   Branch: task/T-105   Base: 6ea1b607c000154710bfa05f3af4151b6a1fd670
Resources: test-home (offline isolated SQLite fixtures & clearly labeled synthetic CIB Q1 2026 filing fixture; zero live collection, zero retained third-party PDF bytes)
Frontend checks: needed: npm ci in this worktree's web\, typecheck, vitest, build, and Playwright e2e (desktop + iPhone viewport + keyboard navigation)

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
- [ ] **Verify the figure (gate & clocks):** `numeric_gate` records issuer, security, metric, reporting period, consolidated basis, printed value, currency, scale, normalized value, page, row, source version, source URL, optional document SHA-256 (null when bytes are not retainable), and publication (`release_ts`), observation (`observed_ts`), and verification (`verified_at`) clocks; enforces independent second check and rejects missing/conflicting evidence, wrong row (`Bank's shareholders`), standalone scope (`17,738,347`), wrong scale, and non-monotonic clocks — proved by `verify.ps1` pytest stamp.
- [ ] **Show evidence in Stock Detail (Finance Bento):** Stock Detail (`web/src/pages/Stock.tsx`) renders an interactive earnings evidence card where activating a figure opens its provenance (filing link, page, period, basis, unit, verification status), covering verified, pending, and unavailable states at desktop and iPhone (`390x844`) viewports with keyboard navigation — proved by `verify.ps1` Vitest + Playwright e2e stamps.
- [ ] **Point-in-time correction replay & paper evidence:** Isolated synthetic CIB Q1 2026 fixture proves (a) pre-verification cutoff excludes a later-verified fact, (b) post-v1 / pre-v2 cutoff returns v1 (`17,822,042,000` EGP), (c) pending v2 leaves v1 available, (d) post-v2-observation / pre-v2-verification cutoff still returns v1 (later verification cannot retroactively alter an earlier run), and (e) post-v2-verification cutoff returns approved v2; both replay inputs and outputs saved to `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-105\evidence\` — proved by `verify.ps1` pytest stamp + saved evidence files.
- [ ] **Independent read-only review:** Clean code commit has PASS stamps (`pytest`, `typecheck`, `vitest`, `build`, `e2e`) and independent read-only review (`APPROVE`) recorded below.

## Owner decisions
- 2026-11-21 Task prompt: "Use CIB's consolidated quarterly net profit for the period ended 31 March 2026... Check which access, retention and display uses are permitted for the route you select. Use a source link and precise page reference for the screen. If the permissions needed for a real filing fixture remain unresolved, complete the same workflow with a clearly labeled synthetic filing and report the real-file admission gap. Keep that result visible and continue the independent implementation and tests."

## Bookkeeping-only paths
This file (`docs/tasks/T-105-cib-earnings-verification-e2e.md`) and external evidence/review files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-105\`. Every code/test change requires a new `verify.ps1` stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-21 18:35 Cairo | `cibeg.com` URLs (`user-agreements`, consolidated PDF, 1Q26 release) returned 212-byte HTML WAF/bot interstitial; CIB User Agreements prohibit copying/displaying/storing without prior written consent. LSE RNS PDF (`https://www.rns-pdf.londonstockexchange.com/rns/9499D_1-2026-5-12.pdf`, 2,051,125 bytes, `sha256: 0da4aaf0cc5967413a040454529cc6cef752887d2a3ea77ae4eeadc4cbe2b8de`) inspected in-memory (no bytes retained): confirms p.4 consolidated `Net profit for the period` = `17,822,042`, `Bank's shareholders` = `17,822,085`, `Non-Controlling Interest` = `(43)`, p.20 Note 13 separate/standalone `Net profit for the period` = `17,738,347`, scale `1,000` (EGP thousands -> `17,822,042,000` EGP, EPS `15,698,437 / 3,377,936 = 4.65` EGP). LSE RNS terms restrict systematic storage/redistribution without LSEG license -> real-file retention gap recorded; proceeding with clearly labeled synthetic fixture. | Antigravity / Gemini 4 Neon (Medium) | `outputs/tasks/T-105/evidence/source_evidence_and_admission_gap.md` (to be written) |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-21 18:38 Cairo Antigravity / Gemini 4 Neon (Medium): Claimed `T-105` in isolated worktree `C:\Users\mofah\Desktop\AQR-EGX-wt\T-105` from `6ea1b607`, checked `T-082`/`T-092`/`T-095`/`T-096`/`T-104`, verified CIB Q1 2026 consolidated net profit (`17,822,042` EGP thousands) and source terms/admission gap in-memory without retaining PDF bytes.

## Next action
Write FAIL-first backend tests for `verified_at` PIT enforcement, `row_label` binding, `source_url`/`document_sha256` provenance, and CIB Q1 2026 synthetic replay; then implement minimal `numeric_gate.py`, API contract/service, and Stock Detail Finance Bento UI changes.
