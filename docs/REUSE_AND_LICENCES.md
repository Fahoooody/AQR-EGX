# Reuse and licence inventory (browser interface milestone, 7 October 2026)

What was examined, what was used, and under which licence. Decision record: `docs/decisions/DR-008-browser-interface.md`.

## Projects examined and not used

No code from these projects is in this repository. They were cloned outside it, to `C:\Users\mofah\egx-reuse\`, for a
bounded proof of concept.

| Project | Commit | Licence | Commercial or missing dependencies found | Outcome |
|---|---|---|---|---|
| OpenBB Workspace (`terminalpro`) | `be00e95` (30 Sep 2026, "Initial snapshot") | Apache-2.0 (repository) | `ag-grid-enterprise` 34.1.1 and `ag-charts-enterprise` 12.1.1 (commercial licences; OpenBB's own licence key is set in `src/main.tsx`), `highcharts` ^11.4.8 (commercial for this use), TradingView `charting_library` (proprietary; referenced, not included) | built locally for evidence only (logs in `egx-reuse\logs`); not used |
| backends-for-openbb | `a629370` (16 Jul 2026) | MIT | widget backends expect Redis | read only; not used |
| OpenTerminalUI | `fa2020f` (6 Oct 2026) | MIT | none found; no fit for report snapshots, abstention or controlled writes | read only; not used |

## Reused design values (terminal, 7 October 2026)

| Source | Commit | Licence | What was reused | Where |
|---|---|---|---|---|
| OpenBB Workspace `terminalpro/src/styles/tokens.css` | `be00e95` | Apache-2.0 | colour values only (dark neutrals `#0c0c0e`…`#46464f`, light neutrals, accent `#33bbff`/`#0077b3`, good/warn/bad); the panel-on-canvas assignment was measured on the snapshot's own reference images | `web/src/terminal/terminal.css` (attribution in its header) |

No OpenBB component, layout code, image, licence key or commercial dependency is used; the terminal's layout and components
are our own, built on dockview-react (MIT, below). The side-by-side comparisons that include OpenBB's images are kept out of
Git (`data/evidence_local/terminal_compare/`).

## Third-party component on a task branch (T-051, 7 November 2026)

| Source | Version | Licence | What is held | Status |
|---|---|---|---|---|
| "Finance Bento" by Vasnev.art, source pasted by the owner from `21st.dev/@romanvasnev/components/finance-bento` | not stated | **MIT, owner-confirmed 7 November 2026** ("Confirm it's MIT", T-051 Owner decisions). The 21st.dev listing shows `License: mit`; no licence file was seen by an agent. A paid template of the same name exists at `craftwork.design/product/finance-bento/` under other terms; the owner's confirmation covers the 21st.dev source used here | `web/src/components/ui/finance-bento.tsx`, `web/src/shell/Bento.tsx`, and Overview/Terminal app shell integration | Integrated into `claude/egx-quant-lab-build-xrej1s` via `T-052`, `T-053`, and `T-054` (attribution badge preserved). |

## Candidate reuse, recorded only (not used)

| Source | Commits | Licence | Possible use | Status |
|---|---|---|---|---|
| Kalshi AI bots reviewed in `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\kalshi_source_review_20261007\REVIEW.md` (Ryan Frigo, Kar Shin Cheo, Anglil) | `7b9667b`, `0f1f3d1`, `5e7e1c1` | MIT | forecast-to-outcome tracking and calibration reports; a register-every-trial research loop pattern; researcher/critic prompt structure | candidate only. The review itself found defects that must not be copied (an edge verdict without a significance test, repeated buys replacing a position, a holdout created but never evaluated, a static "sandbox" that is not isolated). Next step, per the review: one narrow component in an isolated prototype, compared against the existing implementation, integrated only if it wins. No code copied. |

## Shipped with the interface (`web/package.json`, exact versions, `web/package-lock.json`)

| Package | Version | Licence | Use |
|---|---|---|---|
| react, react-dom (+ scheduler) | 19.3.0 (0.28.0) | MIT | user interface |
| @tanstack/react-query (+ query-core) | 5.104.1 | MIT | fetching and caching API responses |
| zod | 4.6.5 | MIT | runtime validation of every API response |
| lightweight-charts (+ fancy-canvas 2.1.0) | 5.2.1 | Apache-2.0 | dated line charts; its TradingView attribution logo is kept as the licence's notice asks |
| dockview-react (+ dockview, dockview-core) | 8.4.1 | MIT | the terminal's dock (and the older advanced workspace) |

Total production packages: 11 (10 MIT, 1 Apache-2.0).

## Build and test tools only (not shipped)

`vite` 8.3.3, `@vitejs/plugin-react` 6.1.2, `typescript` 5.9.3, `vitest` 5.0.3, `@types/react*` 19.3.0 and their
dependencies: 51 installed packages in total including the 11 above, of which 43 MIT, 4 Apache-2.0, 2 MPL-2.0
(`lightningcss`, used by Vite for CSS; file-level copyleft applies only to modified files of lightningcss itself),
1 BSD-3-Clause, 1 ISC.

Component tests (added 7 October 2026, test only, exact versions): `@testing-library/react` 16.3.3, `@testing-library/dom`
10.4.2, `@testing-library/user-event` 14.6.7 (all MIT) and `jsdom` 30.1.2 (MIT), with their dependencies; none is shipped.

## Python additions

| Package | Locked version | Licence | Use |
|---|---|---|---|
| starlette | 1.7.0 | BSD-3-Clause | local API (`egxlab app`) |
| uvicorn | 0.54.0 | BSD-3-Clause | local HTTP server bound to 127.0.0.1 |

Both were already in `uv.lock` as dependencies of other packages; they are now declared directly in `pyproject.toml`.
The document library uses SQLite FTS5 from Python's standard library; nothing else was added.

## Not used, by rule

No paid data, paid chart or grid package, broker integration, hosted service, Electron or Tauri. No model provider is
called by the interface.

## Research workbench pilot, 10 October 2026

Decision record: `docs/decisions/DR-010-ml-workbench-pilot.md`. Reuse review, row by row:
`docs/research/reuse_matrix_2026-10-10.md`.

### Python packages added (optional extra `ml = ["scikit-learn>=1.9,<2"]`)

Installed into the project environment hash-checked, with `--no-deps`. All four were already pinned in `uv.lock` (through
other extras); numpy 2.5.3 and scipy 1.18.1 are unchanged. Licences below were read from the installed package metadata
(`C:\Users\mofah\AppData\Local\egx-py312\Lib\site-packages\*.dist-info\`), not from memory.

| Package | Version | Licence found | Where it was found | Use |
|---|---|---|---|---|
| scikit-learn | 1.9.1 | BSD-3-Clause | `METADATA` `License-Expression: BSD-3-Clause`; file `licenses/COPYING` | `RandomForestClassifier` in the workbench (`src/egxlab/research/ml/models.py`) |
| joblib | 1.6.0 | BSD-3-Clause | `METADATA` `License-Expression: BSD-3-Clause`; file `licenses/LICENSE.txt` | required by scikit-learn |
| threadpoolctl | 3.7.0 | BSD-3-Clause | `METADATA` `License-Expression: BSD-3-Clause`; file `licenses/LICENSE` | required by scikit-learn |
| cloudpickle | 3.1.2 | BSD-3-Clause | `METADATA` `License: BSD-3-Clause` and the classifier `BSD License`; file `licenses/LICENSE` | required by joblib 1.6.0 (`uv.lock` lists it as joblib's dependency; `uv pip check` reported it missing until installed, and scikit-learn did not import without it); not imported by our code directly |

One more finding: the scikit-learn Windows wheel's `COPYING` states that the binary also bundles the Microsoft Visual C++
runtime files in `sklearn\.libs` (`msvcp140.dll`, `vcomp140.dll` are present). Those are under Microsoft's redistribution
terms, not BSD-3-Clause. This repository does not redistribute them; they sit in the local environment only. Recheck before
packaging the environment for anyone else. `narwhals` is a scikit-learn requirement and was not part of this milestone's
install or licence check.

### Candidate sources reviewed, no code copied

| Source | Revision | Licence | Status |
|---|---|---|---|
| London Strategic Edge terminal (`lse-terminal`) | `62c48a5ce6de37a1c115d6270dfd0eee75166d8b` | MIT (`LICENSE` in the snapshot) | Reviewed. The catalogue idea and the corrected Random Forest labelling are reimplemented here; no LSE code is in this repository (`models.py` says so). Data-service terms are separate from the code licence. |
| London Strategic Edge data client (`lse-data`), `brue` | `564c63dd99e3b447777cb396314ec6c4342f82ff`, `a846522fe8af0e11ee7739ef8b6b8a4c0f7922cb` | not recorded in this milestone | Read for transport and the README only. Not used. |
| TradingAgents (TauricResearch) | `1394a3f72aa4393e1a98f51b382434c4b4c2d972` | Apache-2.0 (`LICENSE` in the snapshot is the Apache License 2.0) | Candidate only. Nothing installed, run or copied. Its pins conflict with our pandas (`pandas>=3.0.6` against our `pandas>=2.2,<3`). |
| Backtrader (mementum) | `b853d7c90b6721476eb5a5ea3135224e33db1f14` | GPLv3-or-later (`LICENSE` in the snapshot is GNU GPL version 3; "or later" is from the source headers, per the handoff) | Candidate only. Nothing installed, run or copied. Copyleft: decide the consequence before any code enters this repository. Any comparison runs in an isolated environment (`docs/research/backtrader_comparison_plan.md`, not run). |

LSE, TradingAgents and Backtrader snapshots are outside this repository, under
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\`. Third-party notices must travel with any code copied later.

## Completion Campaign Tooling & Evaluated Open-Source Candidates (Nov 2026)

| Package / Service | Version / Scope | Licence | Role & Environment Boundary |
| --- | --- | --- | --- |
| `@playwright/test` (`web/package.json` `devDependencies`) | `1.63.0` | Apache-2.0 | Repeatable browser e2e & accessibility runner (`npm run e2e`, `T-064`–`T-070`; not shipped in Python bundle). |
| `@axe-core/playwright` (`web/package.json` `devDependencies`) | `4.13.0` | MPL-2.0 | Automated WCAG 2.x A/AA scans and pixel-measured gradient contrast verification (`T-064`, `T-069`; dev/test only). |
| `gs-quant` (`pyproject.toml` `[project.optional-dependencies].gsquant`) | `2.2.5` (trialled offline on pandas `2.3.3`) | Apache-2.0 | Optional timeseries analytics provider (`T-055` integrated offline scope); shared install `uv sync --extra gsquant` remains gated on owner approval. |
| `OpenFIGI` API v3 (`T-076`) | Public HTTPS v3 mapping sample + offline cache | Public API terms (no key used for sample) | Optional current-identity corroboration wrapper (`src/egxlab/ops/openfigi.py`); AQR dated records remain authoritative. |
| `skfolio` (`T-078`) | `1.12.7` (feasibility benchmark; `outputs/aqr_open_source_trials_20261108/skfolio.json`) | BSD-3-Clause | Research splitter comparator reference (`compare_splitter_regimes`); AQR label-end splitter remains authoritative. |
| `Arelle` | `2.47.4` (offline synthetic XBRL trial; `arelle.json`) | Apache-2.0 | Feasibility verified on local XBRL fixture + negative unit check; kept **deferred** unless a confirmed real EGX XBRL filing source exists. |
| `QuantConnect LEAN` | `2.5.18229` + NodaTime `3.3.7` TZDB `2026f` calendar prototype | Apache-2.0 | Prototype Cairo calendar adapter only; upstream lacks EGX entries and NuGet warnings (`DotNetZip`, `System.Drawing.Common`) keep engine replacement held. |
| `D-Tale` (`T-080`) | Optional local analyst wrapper (`src/egxlab/ops/dtale_inspect.py`) | LGPL-2.1 | Loopback-only wrapper operating on SHA-verified copies of collector exports; gracefully degrades when absent from shared environment. |
| `Point72 CSP` (`T-081`) | Optional streaming graph runtime (`csp`, `T-081` bounded offline replay) | Apache-2.0 | Probed cleanly in `src/egxlab/research/pit_replay.py` with deterministic `native_monotonic_pit_engine` fallback; shared install gated. |

---

## 9. Complete Manifest Dependency, Licence & Reproducible Environment Inventory (`T-089`)

This section audits every runtime, optional, development, and web dependency declared in [`pyproject.toml`](../pyproject.toml) (`requires-python = ">=3.11,<3.13"`) and [`web/package.json`](../web/package.json) (`egx-quant-lab-web@0.1.0`, `"UNLICENSED"` private UI) against on-disk package metadata in `C:\Users\mofah\AppData\Local\egx-py312\Lib\site-packages` and `web/node_modules`.

### Reproducible Install Procedure (Clean Environment)

- **Python core + lockfile:** Run `uv sync --locked --no-install-project` (or `pip install -e .` inside Python `3.11`/`3.12`) using committed `uv.lock`; optional extras (`--extra ml`, `--extra research`, `--extra quant`, `--extra qlib`, `--extra ai`, `--extra gsquant`) remain opt-in and off by default. Note that `pymupdf` (`AGPL-3.0 or Artifex Commercial License`) triggers AGPL obligations if distributed or exposed as a network service rather than personal local research.
- **Web frontend:** Run `npm --prefix web ci --prefer-offline` using committed `web/package-lock.json` (`npm run build` outputs static assets served locally by `egxlab`).

### Python Declared Dependencies (`pyproject.toml`)

| Scope | Spec (`pyproject.toml`) | Installed in `egx-py312` | Licence Observed (`*.dist-info/METADATA`) | Redistribution / Policy Note |
| --- | --- | --- | --- | --- |
| Core runtime | `pydantic>=2.8,<3` | `2.13.5` | MIT | Request/schema validation |
| Core runtime | `pandas>=2.2,<3` | `2.3.3` | BSD-3-Clause | Tabular time-series & research frames |
| Core runtime | `numpy>=1.26,<3` | `2.5.3` | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Numerical arrays & linear algebra |
| Core runtime | `pyarrow>=16` | `25.0.1` | Apache-2.0 | Parquet bar/feature storage |
| Core runtime | `duckdb>=1.0` | `1.5.6` | MIT (`License :: OSI Approved :: MIT License`) | Local analytical SQL queries |
| Core runtime | `streamlit>=1.38` | `1.65.0` | Apache-2.0 | Legacy UI helper components |
| Core runtime | `plotly>=5.22` | `7.1.0` | MIT | Chart JSON specs |
| Core runtime | `scipy>=1.13` | `1.18.1` | BSD-3-Clause (`Enthought/SciPy`, `OSI :: BSD License` classifier) | Statistical tests & optimization |
| Core runtime | `tomli-w>=1.0` | `1.2.0` | MIT (`License :: OSI Approved :: MIT License`) | TOML config serialization |
| Core runtime | `rapidfuzz>=3.9` | `3.14.6` | MIT | Entity/security fuzzy matching |
| Core runtime | `feedparser>=6.0` | `6.0.14` | BSD-2-Clause | RSS/Atom intake parsing |
| Core runtime | `trafilatura>=1.12` | `2.3.0` | Apache-2.0 | Web article text extraction |
| Core runtime | `pymupdf>=1.24` | `1.28.2` | **AGPL-3.0 or Artifex Commercial** (`Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License`) | Local personal use only unless licensed; copyleft notice applies if distributed/served |
| Core runtime | `httpx>=0.27` | `0.28.1` | BSD-3-Clause | Local/explicitly-gated HTTP client |
| Core runtime | `starlette>=1.0,<2` | `1.7.0` | BSD-3-Clause | Loopback API server |
| Core runtime | `uvicorn>=0.30` | `0.54.0` | BSD-3-Clause | Loopback ASGI host |
| Extra `research` | `lightgbm>=4.3` | `4.7.0` | MIT | Gradient-boosted tabular models |
| Extra `research` | `cvxpy>=1.5` | `1.9.3` | Apache-2.0 | Convex portfolio optimization |
| Extra `research` | `arch>=7.0` | `8.0.0` | NCSA | Volatility / GARCH models |
| Extra `research` | `statsmodels>=0.14` | `0.15.0` | BSD-3-Clause | Econometric tests & regression |
| Extra `ml` | `scikit-learn>=1.9,<2` | `1.9.1` | BSD-3-Clause (`+ MSVC runtime DLLs in wheel`) | See Section 8 wheel notice |
| Extra `quant` | `statsmodels==0.15.0` | `0.15.0` | BSD-3-Clause | Pinned parity for quant extra |
| Extra `quant` | `arch==8.0.0` | `8.0.0` | NCSA | Pinned parity for quant extra |
| Extra `quant` | `PyPortfolioOpt==1.6.0` | `1.6.0` | MIT | Mean-variance / hierarchical comparator |
| Extra `quant` | `cvxpy==1.9.3` | `1.9.3` | Apache-2.0 | Pinned solver frontend |
| Extra `quant` | `QuantLib==1.44` | `1.44` | BSD-3-Clause | Fixed-income day-count & accrual checks |
| Extra `quant` | `lightgbm==4.7.0` | `4.7.0` | MIT | Pinned tree learner |
| Extra `qlib` | `pyqlib==0.9.7` | Not installed in `egx-py312` | Upstream MIT (`optional extra`) | Isolated comparison only; not enabled in shared venv |
| Extra `ai` | `anthropic>=0.60` | Not installed in `egx-py312` | Upstream MIT (`optional extra`) | Optional narrative adapter; gated on owner approval |
| Extra `gsquant` | `gs-quant==2.2.5` | Not installed in `egx-py312` | Apache-2.0 | Optional timeseries analytics; shared install gated on owner approval |
| Dev group | `pytest>=8.2` | `9.1.1` | MIT | Test runner (dev only) |
| Dev group | `hypothesis>=6.100` | `6.168.4` | MPL-2.0 | Property-based invariants (dev only) |
| Dev group | `pytest-timeout>=2.3` | `2.4.0` | MIT | Test timeout guard (dev only) |

### Web Frontend Declared Dependencies (`web/package.json`)

| Scope | Package | Pinned Version | Licence (`package.json`) | Role |
| --- | --- | --- | --- | --- |
| Runtime | `@tanstack/react-query` | `5.104.1` | MIT | Client API cache & polling |
| Runtime | `dockview-react` | `8.4.1` | MIT | Multi-pane terminal docking layout |
| Runtime | `lightweight-charts` | `5.2.1` | Apache-2.0 | Canvas OHLCV price & indicator charts |
| Runtime | `react` | `19.3.0` | MIT | UI component runtime |
| Runtime | `react-dom` | `19.3.0` | MIT | Browser DOM renderer |
| Runtime | `zod` | `4.6.5` | MIT | Strict frontend API response validation |
| Dev/Test | `@axe-core/playwright` | `4.13.0` | MPL-2.0 | WCAG 2.2 AA browser accessibility audits |
| Dev/Test | `@playwright/test` | `1.63.0` | Apache-2.0 | Headless browser e2e test suite |
| Dev/Test | `@testing-library/dom` | `10.4.2` | MIT | DOM testing queries |
| Dev/Test | `@testing-library/react` | `16.3.3` | MIT | React unit test harness |
| Dev/Test | `@testing-library/user-event` | `14.6.7` | MIT | Simulated user input |
| Dev/Test | `@types/react` | `19.3.0` | MIT | TypeScript definitions |
| Dev/Test | `@types/react-dom` | `19.3.0` | MIT | TypeScript definitions |
| Dev/Test | `@vitejs/plugin-react` | `6.1.2` | MIT | Vite React Fast Refresh / JSX plugin |
| Dev/Test | `jsdom` | `30.1.2` | MIT | Headless DOM environment for Vitest |
| Dev/Test | `playwright-core` | `1.63.0` | Apache-2.0 | Browser automation core |
| Dev/Test | `typescript` | `5.9.3` | Apache-2.0 | Static typechecking (`tsc --noEmit`) |
| Dev/Test | `vite` | `8.3.3` | MIT | Production bundle builder |
| Dev/Test | `vitest` | `5.0.3` | MIT | Frontend unit test runner |

## 10. Research platform additions (T-143..T-150, 2 December 2026)

Declared in `pyproject.toml` as the `research2` extra (a declaration only: installed in the separate research venv
`C:\Users\mofah\AppData\Local\egx-research-py312`, not in the shared interpreter). Licences read from each installed
distribution's metadata or licence file.

| Scope | Package | Pinned Version | Licence | Role |
| --- | --- | --- | --- | --- |
| research2 | `linearmodels` | `7.1` | NCSA | Fama-MacBeth with Newey-West (T-145) |
| research2 | `pyfixest` | `0.70.0` | MIT | Two-way fixed effects (T-145) |
| Runtime (promoted from `research2`, T-154) | `skfolio` | `1.15.9` | BSD-3-Clause | Portfolio optimisation & HRP risk-parity allocator (T-147 / T-152) |
| research2 | `riskfolio-lib` | `7.4.1` | BSD-3-Clause | Portfolio optimisation, turnover constraints (T-147) |
| research2 | `vectorbt` | `1.0.0` | Apache-2.0 with Commons Clause (no right to sell) | Vectorised backtest cross-check (T-147); private research use only |
| research2 | `maketables` | `0.2.0` | MIT | Paper regression tables (T-150) |
| research2 | `great-tables` | `1.2.0` | MIT | Paper HTML tables (T-150) |
| research2 | `plotly` | `6.9.0` | MIT | Required by vectorbt |
| Runtime (promoted from `research2`, T-154) | `polars` | `2.2.0` | MIT | Columnar frames for lakehouse & API views (T-143 / T-152) |
| research2 | `docling` | `2.155.0` | MIT | Filing PDF extraction (T-144) |
| research2 | `transformers` | `5.25.0` | Apache-2.0 | CAMeLBERT / FinBERT sentiment (T-144) |
| research2 | `torch` | `2.15.0` (CPU) | BSD-3-Clause (plus Apache-2.0 components) | Model runtime for transformers, Chronos, TimesFM |
| research2 | `camel-tools` | `1.6.0` | MIT | Arabic tokenisation and normalisation (T-144) |
| Runtime (web) | `@finos/perspective` | `3.8.0` | Apache-2.0 | WebAssembly grid engine for lakehouse panels (T-149) |
| Runtime (web) | `@finos/perspective-viewer` | `3.8.0` | Apache-2.0 | Grid viewer element (T-149) |
| Runtime (web) | `@finos/perspective-viewer-d3fc` | `3.8.0` | Apache-2.0 | Chart plugin for the viewer (T-149) |
| Runtime (web) | `@finos/perspective-viewer-datagrid` | `3.8.0` | Apache-2.0 | Datagrid plugin for the viewer (T-149) |

Used in the research venv but not declared in `pyproject.toml` (model lab and lineage, T-148): lightgbm, catboost,
chronos-forecasting, timesfm, mlflow, sf-hamilton, dvc, mcp. Model weights are pinned by hub revision and file sha256 in
`outputs/models/*/MODEL_MANIFEST.json`.
