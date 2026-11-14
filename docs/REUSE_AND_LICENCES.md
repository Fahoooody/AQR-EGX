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
