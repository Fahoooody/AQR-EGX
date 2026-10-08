# Repairs after Codex's independent audit of `ad23e9f` (8 October 2026)

Audit (read only, unchanged): `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_terminal_review_ad23e9f_20261008`
(`AUDIT.md`, `audit_verification.json`, reproduction scripts). Its scripts were run from scratch copies in `%TEMP%\egxrepro`
against the repaired working tree; they assert the OLD defects, so after the repairs each stops at its final assertion.
The files here are the JSON those copies wrote (synthetic data only). The scripts hard-code `"checkpoint": "ad23e9f"` in
their output; these runs used the repaired tree, not `ad23e9f`.

| Finding | Before (audit, at `ad23e9f`) | After (repaired tree) | Regression tests |
|---|---|---|---|
| F1 legacy retry | `retry_reported_new: true`, 2 events, 20 shares | `after_F1_legacy_retry_reproduction.json`: original id returned, `retry_reported_new: false`, 1 event, 10 shares | `tests/unit/test_owner_entries.py` (6 legacy cases: fill, cash and correction retries; changed values refused; an identical trade under a new id is new; no write attempted on recovery) |
| F2 correction recovery | "Send again (safe)" disappeared after a refresh with no target | the frozen submission (id + exact body) keeps its controls; forms stay mounted across tab and report switches | `web/src/entryForms.test.tsx` |
| F3 entry dates | real preview defaulted a new trade to 6 Oct (report date) on 8 Oct | real mode defaults to today in Africa/Cairo (DST-aware); demo keeps its session and says so; checked in the real interface: 2026-10-08 | `web/src/dates.test.ts`, `web/src/entryForms.test.tsx` |
| F4 selection | a missing staged id showed another issuer as a report snapshot | loading / not-available / error states; checked in the real interface with `series=ser_audit_missing` | `web/src/terminal/selection.test.tsx` |
| F5 identity conflict | 2 chart points, `ALLOWED_LABELLED`, summary 1 allowed / 0 blocked | `after_F5_identity_conflict_reproduction.json`: 0 points, `BLOCKED`, summary 0 / 1 | `tests/unit/test_staging_names_and_uses.py` |
| F6 launch configuration | wrapper had no folder options; reuse ignored requested folders | `-StagingHome`/`-BridgeHome`/`-CollectorRoot`; reuse only on a matching `config_id`; the audit's reuse script now stops with "already serves this home … with different data folders" | `tests/unit/test_api_app.py` (launcher), `tests/unit/test_app_launcher_script.py` (both PowerShells) |
| F7 forecast meaning | "about 9 in 10 past outcomes" for any model, no record in the terminal | model-estimated central 90%/50% intervals with nominal coverage; measured record only from scored forecasts, pooled and primary-horizon only; restored in the terminal (`demo_company_forecast_record_1440.png`, demo data) | `tests/unit/test_forecast_semantics.py`, `web/src/charts.test.tsx`, `web/src/terminal/company.test.tsx`, `tests/unit/test_ui_app.py` |

## Independent review of the repairs

A read-only `code-reviewer` agent reviewed the repaired tree from its own scratch copy (about 263k tokens, 103 tool uses, as
reported by the harness). Verdict: all seven findings closed, no CRITICAL or HIGH defect. Its residuals were then fixed,
each with a regression that failed first:

| Residual | Fix | Regression |
|---|---|---|
| MEDIUM: the simple Stock page fell back to the first security for an id not in the report; malformed `stock`, `series` and `report` values were dropped silently | the named security is shown as unavailable with the finder open and nothing else is loaded; malformed values are recorded and reported; an unavailable report says the latest is shown | `web/src/pages/stock.test.tsx`, `web/src/app.test.tsx`, `web/src/lib.test.ts`, `web/src/terminal/selection.test.tsx` |
| MEDIUM: a frozen unknown-outcome submission was lost when a loading or failed read unmounted its form | submissions live in a page-level store keyed by entry type, so they survive unmounting within one page load; the terminal keeps the correction form (with a warning) when the ledger read fails | `web/src/entryForms.test.tsx` |
| LOW: the Streamlit fan chart still said "about 90% of outcomes" | "Central 90%/50% interval (model-estimated)" | `tests/unit/test_forecast_semantics.py` |
| LOW: the API judged "in the future" by the PC's date | today's date in Africa/Cairo | `tests/unit/test_api_app.py::test_entry_dates_are_checked_against_today_in_cairo` |
| LOW: a refused start closed a double-clicked window unseen; demo mode ignored folder options silently | the launcher says it stopped and waits for Enter only when a person is at the console; demo mode prints a note | `tests/unit/test_app_launcher_script.py`, `tests/unit/test_api_app.py` |
| LOW: identity conflicts were not named in the eligibility panel, and a conflict note printed an empty line | an "Identity conflicts" row and worded conflict notes | `web/src/terminal/staged.test.tsx` |
| LOW: `docs/API.md` limited `display_blocked` to currency and index | documented, with `config_id`, `interval_basis` and `calibration` | (documentation) |
| LOW: a stale untracked `web/.vitest/` report | left out of the commit (not deleted) | (housekeeping) |

Not fixed: `install_app_shortcut.ps1` still cannot carry data folders (use `egx_app.cmd -StagingHome … -BridgeHome …`).

Real-mode checks (staged histories, the real report) were made through the real launcher on a temporary port and are not
kept as screenshots, because they show real prices. Totals and commands: `docs/IMPLEMENTATION_LOG.md`, entry of 8 October.
