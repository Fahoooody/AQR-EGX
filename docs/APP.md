# The browser interface (`egxlab app`)

EGX Quant Lab now has a browser interface that runs on this PC only. It opens as a **terminal** in the style of OpenBB
Workspace (a dense, dark desktop of movable panels, below). The five simple pages (Overview, Stock details, Portfolio,
Research, Data & system) stay available from "Simple view". It shows the same stored reports, records and checks as the older
Streamlit dashboard, never places orders and never fetches market data. Design and evidence:
`docs/decisions/DR-008-browser-interface.md`; API: `docs/API.md`.

## The terminal (default)

* **Layout.** A narrow rail on the left (workspaces, library/assistant, Simple view), a toolbar on top (search, report,
  DEMO/REAL, Assistant, light/dark, Simple view), workspace tabs, the panels, and a status bar at the bottom.
* **Workspaces.** *Daily / Market*: watchlist, price chart, company, daily brief, holdings that need attention, news.
  *Company*: the linked company, its chart and news. *Portfolio*: holdings and cash as of the report, proposed changes (never
  executed), your records as they are now, the entry forms, and the recorded value history. *Research*: strategies, gates
  and approval state, campaigns, the library. *Data*: daily status and blockers, freshness, sources and held-back records,
  collector runs, health, and in real mode the staged histories, their per-use eligibility and the collector bridge.
* **Panels.** Drag a panel's tab to move it, dock it beside another or stack it as a tab; drag the gaps to resize; the
  corner buttons maximize/restore or close it. "Add panel" reopens a closed panel or brings in one from another workspace.
  "Reset layout" puts the starter layout back and offers "Undo". Each workspace's layout is saved for this home and mode a
  moment after you change it (opening a workspace saves nothing).
* **Linked selection.** Picking a row in the watchlist, holdings or search changes the security shown in every panel
  marked with the blue link chip "1". A research-only staged history is shown with violet chips instead, and never as a
  report price.
* **Search.** Press `/` or Ctrl+K. Results are grouped: securities in the report you are viewing, and (real mode) the
  research-only staged histories with their names and dates.
* **Assistant.** The right-side dock says whether an assistant is configured (on this PC it is not) and searches the
  document library; answers are quoted passages with their source, or none. No model is called from the screen.
* **Narrow screens and phones** show one panel at a time: choose it from the list under the tabs; the workspaces move to a
  bottom bar. Dark is the default; the sun/moon button switches to the light theme (remembered on this browser).

## Starting it

* **Double-click** the "EGX Quant Lab" shortcut. Create it once with
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_app_shortcut.ps1` (it writes only a shortcut on your
  Desktop; add `-Mode real` for a second shortcut that opens your real home). It takes the launcher's own options, so a
  shortcut can carry a tested launch: `-HomeDir`, `-Port`, `-StagingHome`, `-BridgeHome`, `-CollectorRoot` (full folder
  paths), plus `-Name "EGX Review"` to keep several shortcuts. An existing file with that name is replaced only if this
  installer made it for this folder; otherwise it is left alone and you are asked to choose another `-Name`.
* **Or** run `scripts\egx_app.cmd` (options: `-Mode demo|real`, `-HomeDir <folder>`, `-Port 8765`, `-StagingHome <review
  home>`, `-BridgeHome <collector bridge home>`, `-CollectorRoot <collector data folder>`, `-NoBrowser`, `-Rebuild`,
  `-CheckOnly`). Options use PowerShell's single-dash spelling; anything else (for example `--staging-home`) is refused
  with an error instead of being ignored.
* **Or**, in a terminal with a working Python: `egxlab app` (`--mode`, `--home`, `--port`, `--no-browser`,
  `--collector-root <collector data folder>`, `--staging-home <review home>`, `--bridge-home <collector bridge home>`).

Real mode with the research-only staged histories and the collector bridge, as tested on this PC on 8 October 2026
(Windows PowerShell 5.1 through `egx_app.cmd`; replace the home with your own; the two data folders are git-ignored):

```text
scripts\egx_app.cmd -Mode real -HomeDir <your real home> -StagingHome C:\Users\mofah\Desktop\AQR-EGX\data\review_expansion_v1 -BridgeHome C:\Users\mofah\Desktop\AQR-EGX\data\collector_bridge_v1
```

Your browser opens at `http://127.0.0.1:8765/`. If the interface is already running on that port, the launcher reuses it
only when it serves the same home **and** the same staging, bridge and collector folders (environment defaults
`EGXLAB_STAGING_HOME`, `EGXLAB_BRIDGE_HOME`, `EGXLAB_COLLECTOR_ROOT` included). Otherwise it says which folders were asked
for, leaves the running one alone, and asks you to stop it or choose another port (`-Port`).
A refused start keeps the console window open until you press Enter, so the reason can be read. In demo mode `-StagingHome` and `-BridgeHome` are ignored with a note: a demo interface never shows real research data.

**Stopping.** Closing the browser tab does not stop the program. Close the small console window (or press Ctrl+C in it) to
stop the interface.

**Scheduled jobs are separate.** Daily reports, backups and the research collector run as Windows scheduled tasks. They do
not need the interface to be open, and closing the interface does not stop them. They run only when the PC is switched on
and awake at the scheduled time; a sleeping or switched-off PC misses that run, and the Data & system page then shows the
run as missing or partial. (On 7 October 2026 only the collector's task, `EGX-Research-Collector-v1`, was registered on this
PC; its 6 October run ended with result 1 and is shown as "did not finish cleanly".)

**First start.** The interface files (`web/dist`) are built once. If they are missing, the launcher builds them with Node.js
(`npm ci`, then `npm run build`; the first build downloads the pinned packages listed in `web/package-lock.json`). Running
the interface afterwards needs only Python.

## If Windows blocks Python

On 7 October 2026 Windows Smart App Control blocked a file of the project's `.venv` (`_sqlite3.pyd` of uv's CPython 3.11.16),
so `.venv` could not open the database; later the same day the import worked again, with no setting changed by this
program (the cause is unknown, so treat the block as able to return). The launcher tests each candidate Python on every
start, says plainly when Windows blocked one or it could not start, and tries the next; it never changes a Windows setting.
Safe options, in order of preference:

1. **Use the separate Python 3.12 environment (done on this PC).** It was built on 7 October 2026 from the same pinned
   `uv.lock`, offline from the local uv cache, at `C:\Users\mofah\AppData\Local\egx-py312`:

   ```powershell
   $env:UV_PROJECT_ENVIRONMENT = "C:\Users\mofah\AppData\Local\egx-py312"
   uv sync --frozen --offline --python 3.12.14
   ```

   `config\launcher.local.env` (not in Git) points the launcher at it:
   `EGXLAB_PYTHON=C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe`. Delete that file to go back to `.venv`.
   Commands can be run the same way, for example
   `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe -m egxlab.cli --mode real daily`.
2. **Recreate `.venv` on Python 3.12** (`uv sync --python 3.12.14`) when you choose to; `requires-python` allows 3.11 and 3.12.
3. **Windows Security settings** are yours to decide; this program does not change them.

The scheduled daily job created by `scripts\schedule_daily.ps1` starts `uv run egxlab ... scheduled`, which uses `.venv`. While
`.venv` is blocked, that job would fail too. It is not registered on this PC today; if you register it, point it at the
3.12 environment (or recreate `.venv`) first.

## What each page shows

Simple view uses a dark dashboard with a grouped sidebar, pink/purple accents, rounded cards, asset search, and a
right-hand report and document-library panel. Overview shows the stored portfolio value history, cash, current-price
coverage, followed assets and opportunities. The history stops at the selected session and uses the selected report's
own total for that session. Earlier points are not as known when the selected report was issued: the history endpoint
keeps the newest report for each session, so a report for an earlier session that was re-issued after the selected
report supplies that session's point (the Portfolio page's value history behaves the same way). Missing values remain
unavailable. Light and automatic themes remain available; the layout
stacks on smaller screens and uses bottom navigation on phones. The terminal keeps its existing layout and theme.
The portfolio chart has a working history slider and previous/next controls; coverage is a read-only progress bar.
Asset cards can be paged through, and View all opens the complete stock finder. Search supports Ctrl/Command+K,
arrow keys, Enter and Escape. Flagged holdings appear before opportunities; portfolio rows open security details.
Long pages have section shortcuts, and changing pages returns to the top and moves focus to the main content.
Library suggestions come from saved documents marked normal and permitted for search; server admission still decides
which passages can be cited. Pending searches cannot be submitted again, and results identify their original query.

* **Overview**: the chosen daily report, how many securities have a current price and a recommendation, and why the rest
  have none. Real mode currently shows "No recommendations" for all securities because data admission has not passed.
* **Stock details**: one security as stored in that report: price status, forecast ranges with their exact meaning (a
  missing range is shown as missing, never drawn), risk, reasons, news as published, and closing prices up to the report
  date only. No candles are drawn because no open, high or low prices are admitted.
* **Portfolio**: holdings, cash and the proposal as stored; the live history of what you recorded; forms to record a
  purchase or sale you already made, a cash movement, or a correction. You choose the security (or the entry to cancel)
  explicitly; a retry never records twice; nothing is ever ordered. The proposal's estimated costs use your owner
  assumption of EGP 2 per executed order; for a recorded trade, enter the fee your broker actually charged.
* **Research**: the strategy in use, research findings, strategies being tested, results with their checks, your
  approvals, and the **document library** (below).
* **Data & system**: why recommendations are blocked (the ten most common reasons first, "Show all" for the rest),
  price freshness, sources, quarantine, the research collector's runs and scheduled task (partial runs are shown as
  partial, never as success because a file exists), program health, AI settings, and in real mode the **research-only
  staging data** (below).
* **Advanced workspace**: the same panels arranged freely; selecting a security anywhere opens it in the Security panel.
  The layout is saved per mode.

Light, dark or automatic theme; Arabic names and text are shown right to left; on a phone the navigation moves to the
bottom of the screen and no page scrolls sideways. The address bar holds only the page, report, security and horizon,
never a credential or a library question.

## Document library

Keep the documents you read (central bank notes, company bulletins, broker views, your own notes) with their origin and
your permission to use them:

```text
egxlab --mode real library add <file.pdf|.html|.md|.txt> --key cbe-rate-2026-09 --source "Central Bank of Egypt"
       --granted-by "<you>" --basis "public statement, personal research use" [--published 2026-09-25] [--language ar]
       [--sensitivity normal|restricted|holdout] [--use search] [--use assistant_context]
egxlab --mode real library add <corrected file> --key cbe-rate-2026-09 ... --reason "publisher corrected the figure"
egxlab --mode real library permit cbe-rate-2026-09 --granted-by "<you>" --basis "licence ended"     (no --use: withdraws)
egxlab --mode real library list | verify | ask "question" [--as-of 2026-09-30] [--campaign <id>]
```

The original file is kept byte for byte and never changed; a changed file under the same key becomes a new version with
your reason. On the Research page, "Find passages" shows the passages that contain enough of your question's words, quoted
exactly, with where each came from. "As known on" shows only what was published and added by that date; a research campaign
limits it to that campaign's research period. Restricted and final-period (holdout) documents are never searched. When
nothing permitted supports the question, the library says so instead of guessing. No AI model is configured, so nothing is
generated; the page says the assistant is unavailable.

## Research-only staging data (real mode)

Start with `--staging-home C:\Users\mofah\Desktop\AQR-EGX\data\review_expansion_v1` (or set `EGXLAB_STAGING_HOME`) to see the
closing-price histories staged from the expansion package in that separate review home. They are dated closes only, with
source, currency, coverage, lineage and the warning that their adjustment basis is unknown. This program decided, by its own
checks, that none of them is admitted for recommendations, forecasts, portfolio values or strategy tests. The view is not
offered in demo mode.

Names come from the package's own security master, verified against its recorded hashes and copied once into the review
home (read only on the package; running it again changes nothing):

```text
egxlab --mode real staging import-expansion-master --package <egx_data_expansion folder> --review-home data\review_expansion_v1
```

Without it the names show as "not available". Same-name securities with different ISINs (VLMR and VLMRA) stay two
securities. A history whose currency contradicts the master, or that the provider reports as an index level, is not drawn.

**Collector bridge (offline).** `egxlab --mode real staging collector-bridge import --collector-root <egx_collection_v1>
--dest data\collector_bridge_v1` copies the research collector's recorded observations into a separate integration home
(reading the collector only; no network; a repeat adds nothing); `... collector-bridge status --dest ...` prints its status.
Start the interface with `--bridge-home data\collector_bridge_v1` (or `EGXLAB_BRIDGE_HOME`) to see it in the Data workspace.
It never starts a collection.

## Fallback: the Streamlit dashboard

`scripts\dashboard.cmd` (or `egxlab dashboard`, see `docs/DASHBOARD.md`) still starts the older dashboard on this PC only.
It reads the same stores and uses the same recording actions, so you can switch between them; do not record the same trade
in both (each form has its own submission id, so the same entry entered twice is two entries). The fallback will be retired
only after the browser interface has been used for real work and the follow-ups in `docs/DASHBOARD.md` are closed. To go
back completely, stop using the shortcut; nothing else depends on the browser interface.

## Known limits

* Generated (AI) answers in the library are not part of this version.
* The interface shows the risk profile a report was issued with; changing profiles happens when the daily report runs
  (`egxlab daily --profile ...`), never by editing an issued report.
* `Store.open_readonly` fails on Windows home paths longer than 260 characters.
* Uploading documents from the browser is not offered; documents are added with `egxlab library add`.

## The AQR Lab Windows app (T-112)

AQR Lab can also run as its own Windows app: one click on **AQR Lab** (Desktop or Start menu) opens the same home in its
own window (WebView2, the Edge engine that ships with Windows). Nothing else changes: it is the same interface and the
same local server on 127.0.0.1, started through `scripts\egx_app.ps1`.

* **Install or update.** Run `AQR-Lab-<version>.exe` (per user; no administrator rights). Build one from a clean checkout
  with `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_desktop_installer.ps1`; it is written to
  `Documents\ChatGPT\AQR\outputs\aqr_lab_installers` with a manifest of every file and its SHA-256. The WebView2 SDK
  package it needs (`Microsoft.Web.WebView2` 1.0.4370.26, hash in the script) must already be in
  `%LOCALAPPDATA%\AQR Lab\build-cache\webview2\1.0.4370.26`.
* **Where things are.** Code: `%LOCALAPPDATA%\Programs\AQR Lab\versions\<version>` (one folder per version; earlier
  versions stay for rollback, `current.txt` names the newest). Each version's `data` and `config` are links (junctions)
  to this project folder, so market data, research homes, portfolio records, settings and backups stay exactly where they
  are and an update replaces only code. Launch settings: `%LOCALAPPDATA%\AQR Lab\launch.env` (mode, port, home and data
  folders), written on the first install only and never changed by an update; edit it and reopen the app. The window's
  own profile (theme choice) and its logs are in the same folder.
* **Python.** The app uses the Python chosen by the launcher (`config\launcher.local.env`, then the project's `.venv`). The
  launcher always puts the installed version's `src` first and refuses to start if Python would import `egxlab` from any
  other folder (for example the main checkout through an editable install).
* **Opening and closing.** A second click brings the open window forward. If the launcher finds the same interface already
  running (same home and folders), the window reuses it and leaves it running when closed; otherwise closing the window
  stops the interface it started. If anything stops the start, the launcher's message is shown in a dialog and saved in
  `%LOCALAPPDATA%\AQR Lab\logs`.
* **Collection does not depend on the window.** The collector is its own scheduled Windows task and runs (only while the
  PC is on and awake) whether or not AQR Lab is open. The installer does not touch it. Home shows the last successful
  collection, missed sessions and the catch-up state, from the collector's own records (see `docs/API.md`,
  `/api/v1/collection/catch-up`).
* **Removing an old version.** Delete its folder in File Explorer, which removes the `data` and `config` links without
  touching what they point to. Never remove a version folder with a recursive command-line delete.
* **Checked how.** `scripts\desktop_update_test.ps1 -PackageA <old.exe> -PackageB <new.exe>` installs both into a scratch
  folder against copies of the homes (port 8801), opens each through its shortcut, writes a layout, a theme choice and a
  backup with A, and proves after the update that data, config, launch settings and the window profile are unchanged,
  that B serves its own build and code, and that the scheduled task is unchanged.
