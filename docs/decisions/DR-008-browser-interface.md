# DR-008: Browser-first local interface, local API boundary, document library and staging view

Status: accepted for the software milestone of 7 October 2026. The Streamlit dashboard (`egxlab dashboard`) stays as the
fallback until the owner has used the new interface for a while (see `docs/APP.md`, "Fallback").

## Decision

1. **Frontend: a thin React application of our own** (Vite 8, React 19, TypeScript 5.9, TanStack Query, zod,
   lightweight-charts, dockview-react), served by the program itself on `127.0.0.1`. Not OpenBB Workspace, not
   OpenTerminalUI, no Electron or Tauri, no hosted service.
2. **Backend: a small Starlette application (`egx-api/1`)** over the existing stores and controlled actions. No FastAPI,
   no Redis, no separate service.
3. **Document library: SQLite records plus a per-question in-memory FTS5 index** (`egxlab.library`). No vector database,
   no embedding model, no network.
4. **Staging view: read-only, real mode only, from a separate review home** (`egxlab.staging.expansion` +
   `api/staging_view.py`).

## Evidence for the frontend choice

Bounded proof of concept, done on this PC on 7 October 2026 in `C:\Users\mofah\egx-reuse\` (outside the repository; logs
in `egx-reuse\logs\`).

| Candidate | Snapshot | What was found | Verdict |
|---|---|---|---|
| OpenBB Workspace (`terminalpro`) | `be00e95`, 30 Sep 2026, "Initial snapshot", Apache-2.0 | Installs and builds (install 175 s, 1.6 GB `node_modules`; build 44 s). Its `package.json` depends on `ag-grid-enterprise` 34.1.1, `ag-charts-enterprise` 12.1.1 and `highcharts` ^11.4.8. `src/main.tsx` sets OpenBB's own AG Grid licence key. The TradingView `charting_library` is referenced (`src/lib/charting_library`) but not in the public snapshot. The data backend pattern (`backends-for-openbb` `a629370`) expects Redis for its widgets. | Rejected: shipping it would need commercial AG Grid/AG Charts Enterprise and Highcharts licences in our own name and the proprietary TradingView library; the snapshot cannot be rebuilt as published. |
| OpenTerminalUI | `fa2020f`, 6 Oct 2026, MIT | A general terminal UI; nothing in it handles report snapshots, abstention, provenance or controlled writes, and adapting it would mean carrying its layout and data assumptions. | Not adopted; no code copied. |
| Thin React app | this repository, `web/` | 11 production npm packages: 10 MIT, 1 Apache-2.0 (`lightweight-charts`, its attribution logo kept as its licence asks). Build tools add MPL-2.0 `lightningcss` (not shipped). | **Chosen.** |

No paid chart or grid package, no TradingView library and no OpenBB licence key is used. No code was copied from any
candidate. Full inventory: `docs/REUSE_AND_LICENCES.md`.

## The API boundary (`egx-api/1`, `docs/API.md`)

* **Local only.** `egxlab app` binds `127.0.0.1`. `TrustedHostMiddleware` refuses any Host other than `127.0.0.1` or
  `localhost` (this also defeats DNS rebinding). No CORS headers. Every response carries a strict Content-Security-Policy
  (`script-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`), `nosniff`, `no-referrer`, and `no-store` on the API.
* **No paths from requests.** Home, mode, collector folder and staging review folder are fixed when the program starts.
  Path parameters are identifiers checked against stored records (report ids, security ids, series ids, campaign ids) or a
  strict pattern (layout names).
* **Reads.** Each request opens a read-only SQLite handle (`mode=ro`, `query_only`) and closes it. Browsing never takes the
  writer lock, never writes, never connects to the network and never calls a model. Tested by hashing the database before
  and after every view and by failing any non-loopback socket connection.
* **Writes.** Only the existing controlled actions (record a fill, cash movement or correction; owner approval) and saving
  an interface layout. A write must be JSON, come from this application's own Origin and carry the per-launch session token
  (a new token on every start). Each form keeps a submission id, so a retry never records twice. Approval eligibility is
  re-checked on the server at the moment of the action. Nothing places an order.
* **Contexts are never mixed.** Every payload says whether it is a stored report snapshot, stored history up to the report's
  session, live ledger records, research or system records, staging data, the library, preferences or the session.
* **Demo and real never mix.** Demo and real homes are different database files, and every report, ledger and library list
  is also filtered by data origin. Staging is refused in demo mode.

Mutation check (each guard removed in turn from a temporary copy, control run first; scratch scripts `mutate_gui.py`,
`mutate_gui2.py`), against `tests/unit/test_api_app.py`, `tests/unit/test_library.py` and
`tests/unit/test_expansion_bridge.py`:
* before the independent review: 23 guards; the first run caught 20, and tests were added for the three it missed (report
  origin filter, layout-name pattern, library minimum support), giving 23 of 23;
* after the review: 43 guards (the 23, updated where code changed, plus 20 added by the review fixes). 42 are caught. Two
  first-run misses were closed by new or stronger tests (prices stopping at the report session even when later sessions
  were already known; a strategy list with ideas of both origins). The remaining one is the API's own negative-fee check:
  removing it changes nothing, because the ledger contract itself refuses negative fees (a redundant second layer).

## Document library (`egxlab.library`, method `library/1`)

The existing retrieval was inspected first: news is stored as `EvidenceClaim` records with spans (`news.py`), and the
research memory (`research/memory.py`, DR-007) is an evidence-linked, hash-chained record of experiments. Neither keeps
original files, versions, permissions or a search over the owner's own reading material, so the library is a new module
that reuses the same store, normalisation (`identity.master.normalize_alias`) and extractors (`extract/html.py`,
`extract/pdf.py`).

* **Kept.** Originals byte for byte under `<home>/library/<mode>/originals/<sha256><ext>`, read-only. Append-only records:
  `LibraryOriginal`, `LibraryVersion` (a changed file under the same key is a new version that names the one it supersedes
  and a reason), `LibraryPassage` (exact offsets, page numbers for PDFs, text hash), `LibraryPermission` (uses `search`,
  `assistant_context`; a change appends; an empty list withdraws every use). Re-adding identical bytes changes nothing.
  `egxlab library verify` re-hashes every original and passage.
* **Restrictions before retrieval.** For each question the eligible documents are chosen first: same data origin; not
  `holdout`; not `restricted`; current permission allows the use; the latest version both published and recorded at or
  before the cutoff (no backdating); a research campaign's `research_end` caps the cutoff. Only those passages go into a
  throwaway in-memory FTS5 index, so restricted text cannot change what is found or how it ranks (tested: scores are
  identical with and without restricted documents present). Question words are quoted before they reach FTS5, so FTS
  operators typed by the owner are treated as words.
* **Answers.** Passages are cited exactly as stored with document, version, revision reason, page, offsets, publication and
  recording times, source and original hash. The library abstains when too little of the question is found (all words for
  one or two words, at least half for longer questions). Passages from different documents are shown side by side with a
  note that they are not reconciled. Nothing is composed: `answer` is always empty in this version.
* **Assistant.** This PC has no AI configuration, so the provider is the default `none` and the assistant reports itself
  unavailable. Even with a provider configured, generated answers are not part of this version, and opening pages or
  searching never calls a model.
* **Arabic.** NFKC, diacritics and tatweel removed, alef/yaa/taa-marbuta forms unified, Arabic-Indic digits mapped, the
  definite article and its common prefixed forms stripped; English plurals lightly stripped. Windows line endings handled.
* **Tests** (`tests/unit/test_library.py`, 11 tests): Arabic and English material, a revision with point-in-time retrieval,
  conflicting documents, date cutoffs and late-recorded documents, restricted and holdout material, permission changes,
  campaign scope, abstention and assistant state, restart with a read-only handle, refused inputs.

## Staging view

The offline bridge from the expansion package (`egxlab staging import-expansion` into a separate review home, then
`egxlab staging review-expansion`) is described in `docs/IMPLEMENTATION_LOG.md`. The interface shows it only in real mode,
only as dated closing prices with source, currency, coverage, lineage and an UNKNOWN-basis warning, never as candles, and
states the program's own per-use decision (on 7 Oct 2026: 184 histories staged, 7 refused; 0 admitted for recommendations,
0 suitable for close-only research, 0 enabled for strategy tests). The package's own permission file is not treated as
admission.

## Independent review

A read-only reviewer (Sonnet, `security-reviewer`), given acceptance criteria A1-A8 (local only; protected writes;
read-only reads; demo/real separation; honesty of reports and staged data; library restrictions; interface; launcher),
reproduced 16 findings. The HIGH one: the library checked a document's mark on its latest version but could return an
earlier version that had been restricted or holdout. Fixed: a mark on the version used or on the current version excludes
the document, and re-marking identical bytes is itself a new version with a reason. The others (origin filtering of the
ledger and research views, demo entries labelled DEMO, submission ids bound to one set of values, approval re-checked inside
the writer, source addresses shown as text, launcher robustness, entry plausibility, integrity flag, bounded caches and
header handling, staged close validation, report charts as known at issue time, collector real-mode only, small interface
gaps) are listed with their outcomes in `docs/IMPLEMENTATION_LOG.md`. The part left open then (a SELL beyond the recorded
holding) was closed on 7 Oct 2026 in `e4ca2c7`: every owner entry is validated against the rebuilt candidate ledger before
it is committed (`egxlab.ops.entry`).

## Owner correction (7 October 2026): an OpenBB Workspace-style terminal is the default desktop interface

The owner corrected the product requirement: the desktop interface must look and behave like OpenBB Workspace (a dense,
dark, dockable terminal), not like a set of simple pages. The licensing finding above still stands (the OpenBB application
itself is not shipped), so the terminal is our own code that reproduces the reference's visual character:

* **What was reused.** Only colour values from `terminalpro/src/styles/tokens.css` (`be00e95`, Apache-2.0), with
  attribution in `web/src/terminal/terminal.css` and `docs/REUSE_AND_LICENCES.md`. The surface assignment (dark-900 canvas,
  dark-800 panels, gaps between rounded panels; light: pale-grey canvas, white panels) was measured on OpenBB's own
  reference images (`onboarding_dark.png`, `templates/equity*.png`). No OpenBB component, licence key, AG Grid/AG Charts
  Enterprise, Highcharts or TradingView library is used; branding is EGX Quant Lab.
* **What it is.** `web/src/terminal/`: a compact rail, a global toolbar (search with `/` or Ctrl+K, report selector,
  DEMO/REAL chip, assistant and theme toggles, Simple view), workspace tabs (Daily/Market, Company, Portfolio, Research,
  Data), a dockview (MIT) dock per workspace (resize, drag, dock, tab, maximize/restore, close, reopen from Add panel),
  starter layouts with an undoable reset, a right-side assistant dock (assistant shown as unavailable; library search with
  citations only) and a status bar. Dark is the default; light is a full theme.
* **Linked context.** One link group: a selection carries a stable id, ticker, names, currency and report/date, and is
  either a report snapshot (blue chips) or a research-only staged history (violet chips). The two are exclusive in the
  address bar (`stock` vs `series`) and every linked panel says which one it shows.
* **Saved layouts** are per workspace (`term-<workspace>`) through the existing layout API, so they are scoped to the home
  and the mode. Opening a workspace saves nothing; a change is saved after a short pause; a saved layout naming a panel that
  no longer exists falls back to the starter layout; an empty workspace offers its starter panels.
* **Narrow screens** (< 900 px) show one panel at a time with a panel picker and the workspaces in a bottom bar; no
  horizontal page scroll. The simple pages remain (`?ui=simple`), as does the Streamlit fallback.
* **Honesty rules unchanged.** Prices are dated close-only lines (no candles), forecasts are ranges per horizon (never a
  path), abstentions stay abstentions, the owner's EGP 2 per order fee appears only as the stored cost-model label, and
  nothing on the screen calls a market source, the collector or a model.

Evidence: `docs/evidence/terminal_20261007/` (demo-data screenshots, dark/light/phone) and side-by-side comparisons with
the reference images kept outside Git in `data/evidence_local/terminal_compare/` (they contain OpenBB's own images).

## Consequences

* Two interfaces exist until the fallback is retired; both read the same stores and use the same controlled actions.
* The interface needs Node.js only to build `web/dist` (once, or after an update); running it needs only Python.
* On this PC Windows Smart App Control blocks the project's `.venv` (CPython 3.11.16 `_sqlite3.pyd`); the launcher detects
  this and uses a separate CPython 3.12.14 environment built from the same `uv.lock` (`docs/APP.md`). No Windows setting was
  changed.
