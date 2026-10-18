# Independent review: Simple-view pilot (frontend only), 2026-10-18

Base: HEAD 7e94cc4, branch claude/egx-quant-lab-build-xrej1s. Scope: docs/APP.md, 8 modified web files, 6 untracked web/src/simple files.
Copy: `git archive HEAD web docs/APP.md` + PILOT_SIMPLE_VIEW.patch. It applied cleanly and matches the working tree byte for byte, apart from CRLF line endings.

## Build and tests on the copy (CONFIRMED)
- `npx tsc --noEmit`: exit 0
- `npx vitest run`: 20 files, 168 passed (the same as the lead's baseline)
- `npm run build`: exit 0. It warns about chunk size and an ineffective dynamic import of System.tsx; both existed before.
- The probe file `copy/web/src/simple/probe.test.tsx` (scratch only) ran 2 probes, and both behave as described below.

## Findings
1. LOW, CONFIRMED: web/src/pages/Overview.tsx:67. `Math.round` rounds the coverage up. If 199 of 200 securities have a current price, the gauge reads "100% of securities have a current price". The share text and the meter stay correct. Fix: use `Math.floor` (or show "<100%" whenever fresh < in_report).
2. LOW, CONFIRMED: web/src/pages/Overview.tsx:59. Earlier history points come from `/portfolio/history`, which keeps the newest report for each session no matter when that report was issued. If an earlier session's report is re-issued after the selected report, the chart includes its value: the probe showed 777,777 from a "reissued-2026-10-12" report on the chart of the 2026-10-08 report. The chart stops at the selected session and the selected report supplies its own total, so the narrow claim holds. But earlier points are not "as known when the selected report was issued", unlike the price endpoint, which uses bars_asof(issued_at). Portfolio's existing chart has the same behaviour and is worse, since it shows the full history. Fix: document this in APP.md, or later add issued_at to EquityPoint and filter `issued_at <= report.issued_at`.
3. LOW, PLAUSIBLE: web/src/App.tsx:148. The sidebar mode chip reads "Demo account" or, in every other case, "Local research". REAL mode is never named there, and while the session loads it shows "Local research". The REAL MODE banner still appears in the content area. Fix: `mode === "real" ? "Real mode" : ...`.
4. INFO, PLAUSIBLE: web/src/App.tsx:40-42. The default theme for a browser with nothing stored changes from automatic to dark. Users who have "system" stored keep it, and Light and Auto still work. APP.md does not say that the default changed. Fix: add one sentence to APP.md.
5. INFO, PLAUSIBLE: web/src/simple/SimpleAssistant.tsx:10. Library search sends no as_of, so on an older report the cut-off is the server default, not the report session. The cut-off is shown with the results. It is a GET and has no side effects.
6. INFO, PLAUSIBLE: web/src/pages/Overview.tsx:80. If equity is "" or cannot be parsed, it renders "Not available EGP" (the check is `!== null`, not toNumber). Fix: `selectedEquity !== null`.

## Claims
| # | Claim | Verdict |
|---|---|---|
| 1 | Presentation only, no new writes; entryForms/pendingJournal/api/terminal/lib/schemas untouched | CONFIRMED (empty diff for those files; the new calls are GET overview, securities, prices, equity, library and library/ask) |
| 2 | History stops at the selected session and uses the selected report's own total; no zero-fill; coverage read-only; APP.md matches | PARTLY (narrow claim confirmed by test and probe; findings 1-2) |
| 3 | Correct security ids; results labelled with the query; pending searches blocked; suggestions only from documents marked normal and permitted for search; server decides citations | CONFIRMED (code plus tests; the query label is read from code only) |
| 4 | Terminal layout and saved layouts unaffected; Light/Auto work | CONFIRMED by reading code and running existing terminal tests (the simple branch renders only after `if (terminal) return`; CSS is scoped to simple-*; SimplePageNav is hidden outside .simple-ui and the terminal does not import it) |
| 5 | Builds and passes on its own | CONFIRMED |

## Verdict
Ready to commit: yes. Nothing blocks. Findings 1 and 3 are one-line fixes; finding 2 should at least be documented.
