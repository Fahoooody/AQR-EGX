# T-109 — Original CIB Q1 2026 Filing Verification & `londonstrategicedge.com/data` Audit

Status: DONE (locally integrated, not pushed)
Writer: Antigravity / Gemini 4 Neon (High), 2026-11-25 Cairo (public-source research track)
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-109`   Branch: `task/T-109`   Base: `b2350a6eab5498c216bf14cb231bd2a109741d1c`
Resources: Public-source inspection (`2026-11-25`) + read-only reading of `T-095`, `T-096`, `T-097`, `T-105`, `Numbers versus Narrative.md`, and `AQR Response Archive` (`numbers-versus-narrative-codex-review.md` and Neon dossier). Zero PDF bytes retained on disk; zero WAF/CAPTCHA bypass; zero canonical admission, signup, purchase, or manuscript submission.
Frontend checks: not needed (no `src/` or `web/` edits).

## Goal
Resolve the outstanding real-filing and paper-data questions:
1. Pin one original CIB Q1 2026 consolidated filing (official source, release date, page, line, currency, units, and one value with an independent source cross-check) and verify whether AQR can retain the PDF, display an excerpt, or export derived data (recording rights as `UNRESOLVED` wherever terms are silent) while preserving `T-105`'s existing synthetic status.
2. Answer the outstanding question about `https://londonstrategicedge.com/data`: what EGX-relevant data it actually offers, what coverage and timestamps it can substantiate, what is synthetic, and exactly which part of the *Numbers versus Narrative* paper's timeline it could shorten.

## Scope
Editable:
- `docs/tasks/T-109-cib-q1-2026-filing-and-lse-data-audit.md` (this file)
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-109\**` (`CIB_Q1_2026_FILING_AND_RIGHTS.md`, `LONDON_STRATEGIC_EDGE_DATA_AUDIT.md`, `SUMMARY_HANDOFF.md`)

Read only / Untouched:
- `src/**`, `web/**`, `tests/**`, `fixtures/**`, `C:\Users\mofah\Desktop\AQR-EGX`, `data/`, `outputs/egx_collection_v1`, `T-105` branch/evidence files, shared vault files (`Active Work and Next Steps.md`, `Completion Checklist.md`, `CHECKPOINT.md`), `docs/WORKER_RULES.md`.

Out of scope:
- Retaining third-party PDF bytes on disk, canonical data admission, purchasing datasets or creating paid accounts, submitting a manuscript, bypassing WAF/CAPTCHA, or editing `T-105` or app code (code/workflow proposals routed to coordinator in `SUMMARY_HANDOFF.md`).

## Acceptance
- [x] **Original CIB Q1 2026 filing pinned & cross-checked:** Pinned LSE RNS **`9499D`** (`https://www.rns-pdf.londonstockexchange.com/rns/9499D_1-2026-5-12.pdf`, PDF p.4, `Net profit for the period` = `17,822,042` EGP thousands -> `17,822,042,000` EGP, in-memory `sha256: 0da4aaf0cc5967413a040454529cc6cef752887d2a3ea77ae4eeadc4cbe2b8de`, 0 bytes saved to disk). Quadruple-reconciled via exact `Decimal` top-down P&L + Note 8.1/8.2/12/13/p.5/p.8 ties, companion official LSE RNS **`9517D`** (*1Q26 News Release*, `17,822` EGP million, standalone `17,738`), and live bilingual EGX BFF disclosure **`code=288009`** (`2026-05-12T13:17:53` naive; `17,822,042 Value In Thousand` / `القيمة بالالف`, minority-interest note) & standalone **`code=288007`** (`17,738,347`). Recorded in `outputs/tasks/T-109/CIB_Q1_2026_FILING_AND_RIGHTS.md`.
- [x] **Rights verified per route & use:** Evaluated separately across LSE RNS (`londonstockexchange.com/disclaimer` §1/§6/§8, `lseg.com/en/policies/website-terms-of-use` §9/§10), EGX (`www.egx.com.eg/en/Disclaimer.aspx` WAF-gated + search-indexed clause), CIB IR (`cibeg.com/en/user-agreements` WAF-gated + search-indexed Copyright Notices), and FRA/CBE across (a) retain PDF bytes, (b) display excerpt (verbatim vs link+metadata), and (c) export derived data, marking silent/ambiguous clauses explicitly `UNRESOLVED`. Confirmed **`T-105`'s synthetic status (`Origin.FIXTURE` / `DEMO`, `document_sha256: null`) remains unchanged**.
- [x] **`londonstrategicedge.com/data` audited:** Verified live across `/data/`, `/faq/`, `/terms/`, `/licence.md` (v2026-11-10), `/llms.txt`, `/llms-full.txt`, `sitemap-charts.xml` (`15,108` URLs), `Pricing-BdHL1liw.js`, and `londonstrategicedge/lse-data` (`README.md`, `docs/api.md`, `LICENSE`). Proved **0 domestic EGX stocks** (`.CA` = Canada TSX), **0 EGX indices**, **0 `USD/EGP` FX pairs**, only 1 Egypt-linked equity (**`CBKD.UK`** LSE GDR), self-produced non-official prices with undisclosed sources and silent retroactive history rebuilds (`licence.md`), illustrative sample tables on `/pricing`, SSRN replication-data prohibition, and **0 weeks shortened on the critical path** of *Numbers versus Narrative* (`GAP-01`..`GAP-03`, bilingual media archive, `GAP-06`). Recorded in `outputs/tasks/T-109/LONDON_STRATEGIC_EDGE_DATA_AUDIT.md`.
- [x] **Independent read-only review:** Independent read-only review on `a2592c95155bd9b2efae18d434b58b716146f912` returned **APPROVE** (`outputs/tasks/T-109/REVIEW_T109.md`; 0 blocking findings, 2 informational notes).

## Observations (`2026-11-25`)
| When (Cairo) | Observation | Evidence |
|---|---|---|
| `2026-11-25 19:28` | `9499D_1-2026-5-12.pdf` (`2,051,125` B, 29 pp., `sha256: 0da4aaf0cc5967413a040454529cc6cef752887d2a3ea77ae4eeadc4cbe2b8de`) and companion `9517D_1-2026-5-12.pdf` (`313,318` B, 6 pp., `sha256: bb54a1c70a401fa54a3b335df069caf11325b18d443040ed4416d2c39b280289`) verified strictly in memory (0 bytes saved). Exact `Decimal` parity across p.4/5/8/19/20 and `9517D` p.4; documented `9499D` p.4 `"Last 9 Months"` header typo and missing text-layer `"EGP Thousands"` header. | `outputs/tasks/T-109/CIB_Q1_2026_FILING_AND_RIGHTS.md` |
| `2026-11-25 19:31` | Live `POST https://beta.egx.com.eg/api/bff/egx/news-search` (exact `T-095` schema, `2026-05-11..13`) returned CIB official bilingual records `code=288009` (`17,822,042 Value In Thousand`, Consolidated, `2026-05-12T13:17:53` naive) and `code=288007` (`17,738,347 Value In Thousand`, Standalone, `13:14:59`). Direct GET to `www.egx.com.eg/downloads/Bulletins/338177_3.pdf` and `Disclaimer.aspx` returned HTTP `200` `text/html` F5 Shape/TSPD JS challenges (`50,558` B / `45,938` B, not bypassed); `cibeg.com/en/user-agreements` returned HTTP `200` `212` B Imperva WAF interstitial (not bypassed). | `outputs/tasks/T-109/CIB_Q1_2026_FILING_AND_RIGHTS.md` |
| `2026-11-25 19:33` | `londonstockexchange.com/disclaimer` (§1/§6/§8) and `lseg.com/en/policies/website-terms-of-use` (§9/§10) retrieved verbatim: prohibit networked storage, verbatim republication, scripted/automated access (even for personal use), and framing/linking/deep-linking without prior written consent (`digitalmarketingsupport@lseg.com`). | `outputs/tasks/T-109/CIB_Q1_2026_FILING_AND_RIGHTS.md` |
| `2026-11-25 19:36` | `londonstrategicedge.com` audit verified 0 domestic EGX equities/indices/FX in `sitemap-charts.xml` (`15,108` URLs; `CBKD.UK` GDR only), disclosed self-produced non-official pricing from undisclosed sources with silent history rebuilds (`licence.md` v2026-11-10), illustrative pricing samples (`Pricing-BdHL1liw.js`), and explicit prohibition on publishing replication datasets with academic papers. | `outputs/tasks/T-109/LONDON_STRATEGIC_EDGE_DATA_AUDIT.md` |

## Owner decisions
- 2026-11-25 Swarm dispatch: Reserved `T-109` cleanly on `b2350a6e`; assigned to `filing-data-research` (`Gemini 4 Neon (High)`). Preserve `T-105`'s synthetic status; no admission, purchase, or submission.

## Deliverables
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-109\CIB_Q1_2026_FILING_AND_RIGHTS.md`
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-109\LONDON_STRATEGIC_EDGE_DATA_AUDIT.md`
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-109\SUMMARY_HANDOFF.md`

## Bookkeeping-only paths
This file (`docs/tasks/T-109-cib-q1-2026-filing-and-lse-data-audit.md`) and external files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-109\`.

## Review
| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
| `a2592c95155bd9b2efae18d434b58b716146f912` | `@reviewer` (independent read-only swarm reviewer, `outputs/tasks/T-109/REVIEW_T109.md`) | 0 blocking findings; 2 informational notes (1: reviewer probe of `www.egx.com.eg` hit TCP reset `WinError 10054` vs F5 TSPD HTML challenge, reinforcing proposal #2 to handle both; 2: expected pending-review markers prior to closeout). Independently verified 0 PDF bytes on disk, `T-105` untouched, `9499D`/`9517D` SHA-256 + Decimal ties, live EGX BFF `288009`/`288007`, LSE/LSEG terms, and `londonstrategicedge.com` sitemap/licence/timeline claims. | **APPROVE** |

## Log (newest first)
- 2026-11-25 20:07 Cairo Antigravity / Gemini 4 Neon (High): Independent read-only review on `a2592c95155bd9b2efae18d434b58b716146f912` returned **APPROVE** (`outputs/tasks/T-109/REVIEW_T109.md`, 0 blocking findings, 2 informational notes); recorded review disposition and closed Acceptance checklist (bookkeeping-only commit).
- 2026-11-25 19:39 Cairo Antigravity / Gemini 4 Neon (High): Completed public-source research and wrote `CIB_Q1_2026_FILING_AND_RIGHTS.md`, `LONDON_STRATEGIC_EDGE_DATA_AUDIT.md`, and `SUMMARY_HANDOFF.md` under `outputs\tasks\T-109\`; confirmed 0 PDF bytes saved to disk and `T-105` synthetic status untouched; updated `docs/tasks/T-109-cib-q1-2026-filing-and-lse-data-audit.md` to `DONE (review-ready, not integrated, not pushed)`.

## Local integration authorization
- 2026-11-25 Cairo: Owner directed Codex, "Go on, integrate." Codex / GPT-6 owns this local integration. Detached verification precedes main-branch promotion. The pre-existing Claude tooling files will be preserved as in the 21 November integration.

## Local integration verification

25 November 2026. Combined merge `f316b8049af8d95ae798803fc9d0e5e510d36bd1` accepted in the clean detached `T-107-check` worktree. The UI tree matches the reviewed T-107 code byte for byte.

This task contributes its reviewed evidence record. Shared merged-build verification is recorded in `docs/tasks/T-107-remaining-ui-acceptance-repairs.md`.

## Next action
Obtain documented permission for real filing retention and admission before a real-data walkthrough. Keep T-105 synthetic and leave the audited vendor out of the domestic EGX history shortlist.
