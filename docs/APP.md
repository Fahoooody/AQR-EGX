# The browser interface (`egxlab app`)

EGX Quant Lab now has a browser interface that runs on this PC only. It shows the same stored reports, records and checks as
the older Streamlit dashboard, with five simple pages (Overview, Stock details, Portfolio, Research, Data & system) and an
advanced workspace of movable panels. It never places orders and never fetches market data. Design and evidence:
`docs/decisions/DR-008-browser-interface.md`; API: `docs/API.md`.

## Starting it

* **Double-click** the "EGX Quant Lab" shortcut. Create it once with
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install_app_shortcut.ps1` (it writes only a shortcut on your
  Desktop; add `-Mode real` for a second shortcut that opens your real home).
* **Or** run `scripts\egx_app.cmd` (options: `-Mode demo|real`, `-HomeDir <folder>`, `-Port 8765`, `-NoBrowser`,
  `-Rebuild`, `-CheckOnly`).
* **Or**, in a terminal with a working Python: `egxlab app` (`--mode`, `--home`, `--port`, `--no-browser`,
  `--collector-root <collector data folder>`, `--staging-home <review home>`).

Your browser opens at `http://127.0.0.1:8765/`. If the interface is already running, the launcher opens the existing one
instead of starting a second copy.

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
