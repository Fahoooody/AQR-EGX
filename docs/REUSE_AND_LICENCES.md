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

## Shipped with the interface (`web/package.json`, exact versions, `web/package-lock.json`)

| Package | Version | Licence | Use |
|---|---|---|---|
| react, react-dom (+ scheduler) | 19.3.0 (0.28.0) | MIT | user interface |
| @tanstack/react-query (+ query-core) | 5.104.1 | MIT | fetching and caching API responses |
| zod | 4.6.5 | MIT | runtime validation of every API response |
| lightweight-charts (+ fancy-canvas 2.1.0) | 5.2.1 | Apache-2.0 | dated line charts; its TradingView attribution logo is kept as the licence's notice asks |
| dockview-react (+ dockview, dockview-core) | 8.4.1 | MIT | movable panels in the advanced workspace |

Total production packages: 11 (10 MIT, 1 Apache-2.0).

## Build and test tools only (not shipped)

`vite` 8.3.3, `@vitejs/plugin-react` 6.1.2, `typescript` 5.9.3, `vitest` 5.0.3, `@types/react*` 19.3.0 and their
dependencies: 51 installed packages in total including the 11 above, of which 43 MIT, 4 Apache-2.0, 2 MPL-2.0
(`lightningcss`, used by Vite for CSS; file-level copyleft applies only to modified files of lightningcss itself),
1 BSD-3-Clause, 1 ISC.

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
