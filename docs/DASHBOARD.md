# Local dashboard (Streamlit, 127.0.0.1)

A single-user interface for reading the daily report and recording what you did at your broker. It never places orders.

## Starting it

From the repository folder in PowerShell:

```powershell
uv sync --frozen --extra research
uv run egxlab dashboard                       # your configured home and mode (real by default)
```

To try it safely on demo data first (fictional companies, kept in a separate folder):

```powershell
uv run egxlab --mode demo --home $env:TEMP\egxui\demo demo --replay 40
uv run egxlab --mode demo --home $env:TEMP\egxui\demo dashboard
```

Then open http://127.0.0.1:8501 in a browser.
- `egxlab dashboard` runs from the repository folder, so `.streamlit/config.toml` applies. It sets one blue accent, in both
  light and dark mode, and binds the server to 127.0.0.1 so the recording forms are never reachable from the network.
- The light or dark choice follows your system. You can change it in the app menu (⋮ → Settings).
- Direct links work, for example `?page=stock&stock=<security id>` or `?page=portfolio`.

## Pages

| Page | What it shows |
|---|---|
| **Overview** | The selected daily report at a glance: data status (followed, current price, old or missing price, no recommendation), opportunities (buy, sell and reduce suggestions with the stored middle forecast after modeled fees), your portfolio summary, news about followed companies with sources, and holdings that need a manual check |
| **Stock details** | Search and filter all securities (by name, recommendation, price status, holdings), then one security: names in English and Arabic, the dated closing price (current, stale or missing), the recommendation or why there is none (plain-language reasons), forecast ranges per horizon with a chart, risk, when to look again, news and sources. Technical details are behind an expander |
| **Portfolio** | Totals, holdings, suggested changes (never executed), history (total value per report and recorded transactions), forms to record trades and cash you already made, a practice portfolio (simulation) and the risk profiles (read-only) |
| **Research** | The strategy behind the current suggestions. **Research findings** from exploratory campaigns (`egxlab explore`, DR-007), one card per campaign:<ul><li>demo or real label, final-test status, budgets used of each limit, latest stop reason and run history;</li><li>each experiment: what was tested and why, which earlier experiments or sources informed it, what software measured (numbers, interval, failed checks, data limits), what is **still a hypothesis** (reviewer concerns, untested explanations, next tests), and the exact supporting records behind an expander;</li><li>failed, blocked, duplicate and stopped attempts listed alongside the rest.</li></ul>Then the strategies being tested with their run counts, results with every check explained (passed or failed, value against requirement), a comparison of test runs, and the owner approval form. The findings section is read-only: it cannot run the loop, approve or change budgets |
| **Data & system** | Freshness, why recommendations are blocked (each reason with the number of securities it affects), price freshness per security, data sources (usable or blocked, with the reason), held-back records, and system health (last run, records integrity, latest backup, AI). Technical tables are behind expanders |

The sidebar holds the page list and the **Report date** picker; the newest report is selected by default and every page follows
the choice. A **Risk profile of the report** picker appears only when stored reports were produced with more than one profile.

## How the numbers stay honest

- **As stored.** Report figures come from the stored `DailyReport.body` exactly as written. The only values read elsewhere
  are the closing prices for the chart (`bars_asof`, up to the report session) and the total value per report for the history
  chart, which is the stored `book.equity`.
- **Never filled in.** An abstained security shows "No recommendation" with its reasons and "No forecast is available". A
  horizon with quartiles only says that a central 90% interval is not shown for it. Nothing is filled in.
- **Forecast ranges** are the stored quantiles:
  - central 90% interval (model-estimated) = q05–q95;
  - central 50% interval (model-estimated) = q25–q75; both coverages are nominal (what the model intends), not a measured
    record of these forecasts (wording corrected 2026-10-08, audit F7);
  - middle estimate = q50.

  The text says they come from past price moves and are not limits or guarantees. The shaded chart edges are straight lines
  from the last close, not a predicted path.
- **Track record** describes how well the model's past ranges matched what happened (calibration). It is pooled across all
  followed securities for the main horizon only, and it is not certainty about direction. A security without a main-horizon
  forecast shows "Not rated for this security".
- **Reason codes** (for example `BASIS:UNKNOWN` or `PERMISSION:not recorded for …`) are translated into plain sentences by
  `egxlab.ui.plain`, which never changes or invents numbers. The original codes stay in the technical sections.
- **Demo mode** carries an amber banner on every page. Real mode carries a blue banner saying suggestions only. A report built
  by retrospective replay names its clock.

## Recording is not ordering

The forms on **Portfolio** write your own record of trades and cash you already made at your broker. They call the same
actions as before (`ui/actions.py`):
- **Lock:** a writer opens only for the action. If the daily job holds the lock, nothing is saved and the page says so.
- **Idempotent:** each form keeps a submission id, so a double click or a retry after a failed or interrupted submit never
  records twice. After a successful record the form empties and gets a new id.
- **Corrections:** mistakes are fixed by recording a correction. Nothing is overwritten.

New entries appear in the history at once and in the totals after the next daily report.

## Errors and empty states

- **Page errors:** a failing page shows a plain message ("could not be shown … Other pages still work. If you were recording
  something, check the Portfolio history before trying again") with technical details behind an expander. The error is also
  logged (`egxlab.ui`).
- **Older reports:** choosing an earlier report date shows a warning that its suggestions may be out of date.
- **Missing data:** a missing database, no report yet, no holdings, no news, no research results and no price history each
  show an explanation of what to run or record.

## Tests and screenshots

- **Tests:** `uv run pytest -o addopts="" -q tests/unit/test_ui_*.py`.
  - `test_ui_plain.py` covers the plain-language texts.
  - `test_ui_helpers.py` covers the pure helpers and charts.
  - `test_ui_app.py` runs the pages headlessly: navigation, deep links, search, abstention shown as unavailable, forecast
    ranges, the error boundary, recording once, and approval refused on failed checks.
- **Screenshots** (`docs/screenshots/ui_*.png`, isolated demo home and a copy of the real research home; desktop 1440 px,
  phone 390 px, one in dark mode):
  - `ui_overview_desktop`, `ui_stock_details_desktop`, `ui_stock_no_recommendation_desktop`, `ui_portfolio_desktop`,
    `ui_research_desktop`, `ui_data_system_desktop`;
  - `ui_overview_phone`, `ui_stock_details_phone`, `ui_record_trade_error_phone`;
  - `ui_real_mode_overview_all_blocked`, `ui_real_mode_why_blocked`;
  - `ui_stock_details_dark`;
  - `ui_research_findings_desktop`, `ui_research_findings_blocked_desktop`, `ui_research_findings_phone`,
    `ui_research_findings_dark` (an isolated copy of the demo home after `egxlab explore demo` plus one more run).

## Waiting on backend or validated data

These items wait on the backend or on validated data, not on the interface:
- **Real recommendations, forecasts and prices.** None exist yet. All 222 securities abstain until data admission passes
  (calendar, price basis, identity, source permission). The interface shows this state rather than hiding it.
- **News meaning.** News interpretation needs the AI role, which is off: headlines are shown as published, without a good or
  bad judgement.
- **Risk profiles.** These are chosen only when the daily report runs (`egxlab daily --profile …`). The dashboard shows them
  read-only and has no control that changes recommendations.
- **Research.** Real results require real admitted data; the demo results are labelled as demonstrations.
- **Practice portfolio.** It runs only for an approved strategy.

## Interface follow-ups (known, not yet done)

Found by the independent review (2026-10-07) and left for a later, separate change:
- **Startup:**
  - The report list and sidebar are read before the per-page error boundary, so a damaged report store stops the whole page.
  - `egxlab dashboard` does not forward `--config`, and forwards `--home` only when given.
  - A relative `EGXLAB_CONFIG` resolves against the repository folder.
- **Long paths:** `Store.open_readonly` fails on Windows home paths longer than 260 characters.
- **Speed:** the report list and freshness table are not cached, so a large home rebuilds them on every click.
- **Charts:**
  - The shaded edges are drawn as straight wedges from the last close.
  - The x axis counts bars rather than dates.
  - A median-only horizon keeps the full chart title.
- **Wording and labels:**
  - Securities with only an Arabic name show a blank English name in some tables.
  - Per-horizon abstain reasons are shown as stored codes.
  - The correction picker lists entries by internal label.
  - Clicking the selected horizon again clears the choice.
- **Counts:**
  - The "no recommendation" share is counted against the whole universe.
  - The latest backup is chosen by file name.
- **Dependency floor:** the code uses Streamlit features from 1.52 or later. The `pyproject.toml` floor was not raised,
  because relocking offline changed unrelated numpy markers. The locked 1.65.0 is what was tested.

## Triage against the browser interface (7 October 2026)

The browser interface (`egxlab app`, `docs/APP.md`) replaces this dashboard once accepted; this dashboard stays as the
fallback. Each follow-up above, as it stands in the new interface:

| Follow-up | Browser interface |
|---|---|
| Report list read before the per-page error boundary | Fixed there: every view loads separately and a failing one shows "This part could not be shown … Other pages still work". |
| `egxlab dashboard` does not forward `--config`/`--home` | Not applicable: `egxlab app` takes the global `--config`, `--mode` and `--home` directly. Still open for this dashboard. |
| Relative `EGXLAB_CONFIG` resolves against the repository | Still open in both (shared settings loader). |
| Long Windows home paths (> 260 characters) | Still open in both (`Store.open_readonly`). |
| Report list and freshness not cached | Fixed there: both are cached per database state (report count and newest record). |
| Shaded wedges from the last close; x axis counts bars; median-only title | Fixed there: forecasts are shown as stated ranges per horizon (no drawn path or wedge); the price chart has a date axis; a missing range is shown as missing. |
| Arabic-only names blank in English tables | Fixed there: the display name falls back to the Arabic name, then the ticker. |
| Per-horizon abstain reasons shown as stored codes | Fixed there: reasons are translated into plain sentences by the API, with the stored code kept beside them. |
| Correction picker lists internal labels | Fixed there: entries are listed by date and description, and the entry to cancel must be chosen explicitly (no default). |
| Clicking the selected horizon clears the choice | Not applicable: horizons are rows of a table, not toggles. |
| "No recommendation" share counted against the whole universe | Fixed there: shares are counted against the securities in the chosen report. |
| Latest backup chosen by file name | Fixed there: backups are ordered by the creation time recorded in each manifest. |
| Streamlit dependency floor | Unchanged (Streamlit only). |

Also found and fixed during the browser journeys of 7 October 2026: the trade form showed the first security while its
state held none, so the server (correctly) refused the entry; the form now has no default security. Two layouts scrolled
sideways at 390 px (the record forms and the scheduled-task details); both now fit.
