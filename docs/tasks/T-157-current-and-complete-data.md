# T-157: Numbers that are current, complete, and loud when they are not

- **Status:** READY_FOR_INTEGRATION (needs the owner's approval)
- **Branch:** `task/T-157`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-157`
- **Parent:** `90fd7f1`
- **Current writer:** Claude Code (Opus 5.6)

## Goal
The nightly refresh last succeeded on 2026-12-04 and nothing said so. On 2026-12-22 the app still showed the 2026-12-03 regime (RISK-ON) with sized orders, while the same code on current data says DEFENSIVE. Make such a gap impossible to miss, and make the data repair itself.

## Scope
Code, tests, the nightly script and web packages. Real data, homes, the collector and the scheduled task are only read; every rehearsal ran on private copies. No live market request.

## Findings and changes
| # | Finding (evidence, 2026-12-22) | Change |
| --- | --- | --- |
| 1 | A failed nightly run exits before any notice | Every failure writes a `FAILED` log line, a desktop toast and the phone/email message when configured; the exit code stays non-zero |
| 2 | Price age was counted from the snapshot's own last day, so an old snapshot looked fresh | Age counts from the newest completed session. From 2 sessions behind: an `OLD DATA` alert in scanner, brief and Home; past `max_price_age_sessions` the existing BUY block applies. Historical and demo reads are unchanged |
| 3 | Missed sessions were never recovered (26 companies had a return on 2026-12-21) | Saved daily captures fill sessions that have no TradingView bars, one per session, with their own fetch time |
| 4 | Corporate actions frozen since 2026-12-02; bonus and rights drops counted as losses (GTWL -59%, CANA -32%) | Actions are refreshed nightly. A share change the filings feed lists without a ratio makes that return unknown, not a loss; no ratio is inferred. A held stock is not reported as EXIT or stop loss because of it |
| 5 | Each run stored the whole price history again (936,002 of 940,013 Yahoo rows were exact copies) | Only new or changed rows are stored |
| 6 | Home showed RISK-ON for an unknown regime | Shows REGIME UNKNOWN |
| 7 | `npm audit`: 1 critical, 4 high | vite 8.4.5, zod 4.6.7 and transitive updates: 0 |
| 9 | The nightly news, quote and filing sync never ran: `sync.py` had no start code, so `python -m` did nothing and exited 0 (T-156 wrongly described this step as working) | It starts now. With the configured key it makes Gemini calls for new headlines and at most 15 filings per run, so the owner approves this with the merge. Also fixed because it now runs: a one-hour limit so a hanging source cannot block prices, the 15-filing cap (local files were uncapped), an empty dividend answer no longer deletes future dates, a word shared by several companies no longer picks one, an unreadable `.env` is ignored |
| 8 | Generated nightly files made the checkout dirty | Git-ignored |

The ex-date rule (first session after the listed record date) matched all 16 bonus issues that another vendor had also dated.

## Rehearsal on copies of the real data
`daily_eod_refresh.ps1 -SkipAer -SkipTv -NoNotify -NoPush`, before and after the change: exit 0 both times. After: 9 missed sessions recovered, 326 new action rows, 2026-12-21 covers 217 companies, regime DEFENSIVE (-7.88%). As-of prices are identical row for row to a full append (1,137,463 rows) with 1,180,518 fewer stored rows.

Repeated on the final code `a542a77`, two runs in a row on fresh copies: both exit 0, regime DEFENSIVE (-7.88%), same as-of prices. The first run filled 10 sessions and added 12 MB of batches (104 MB before the change); the second added no price or action rows. A first attempt failed at import because the rehearsal's `-ProjectRoot` was a temp folder, so Python loaded the main checkout; nothing was written.

## Known limits
- The live feed sync and the TradingView download were not run. If that download fails, missed sessions wait for the next good run; the failure is announced.
- Price jumps with no listed share change stay in the raw returns (KORA 2026-06-07 +1385%, POUL 2026-09-27 -75%, FCMD 2026-06-08 -45%, LUTS 2026-08-23 -43%); EXPA, GRCA and LUTS have splits that look dated days late. The scanner already leaves moves over 28% without a split out of momentum and volatility; so momentum skips that day. On 2026-12-22 no stock gets a target because the DEFENSIVE regime sets the stock budget to zero; in RISK-ON, FCMD (rank 26) would be eligible with its June drop skipped. Their 52-week high can still read too low.
- A filing whose AI summary fails keeps its parsed dividends but is not summarised again.
- 15 or more local filings that fail every night would keep later local files waiting. If TradingView sends old dividend dates but no upcoming ones, stored upcoming dates are removed until it sends them again.
- Every run still writes a new research snapshot of about 55 MB.
- A ratio dated on another day than the share change leaves one unknown return, and the stock is not ranked for about 20 of its own sessions.
- Macro, T-bill, FX, company fundamentals, index, insider and sentiment tables have no nightly step and still date from 2026-12-02 to 2026-12-04. `OLD DATA` covers prices only and does not flag them.
- 2026-12-13 has only an intraday capture, so it keeps its partial coverage.
- A backtest still marks a held stock at its market price across an unknown share change.
- Duplicate rows stored before this change stay (the store is append-only).

## Owner decisions
S20 and S21 (T-156), the Shariah-only rule, and the scheduled task's settings (it does not start on battery and does not catch up a missed start).

## Checks
**Last code commit `afd6ea8`**, clean tree: full Python suite PASS (282 files in 8 parts, `20261222T212630468Z` to `20261222T212632417Z`) and AER tests PASS (`20261222T212629445Z_bc08e7`). The web code did not change after `a542a77`.

Earlier, all PASS on `a542a77`, clean tree; stamps in `outputs\tasks\T-157\runs\`, folder names ending `_a542a77d`:
- Full Python suite: 282 files in 8 parallel parts (`20261222T200748451Z` to `20261222T200751504Z`).
- AER tests `20261222T200746600Z_ed92ca`; web tests `20261222T200815866Z_1261e7`; typecheck `20261222T201022367Z_d5238e`; build `20261222T201112223Z_a7598a`.
- `npm audit`: 0 vulnerabilities.
- On `0c4b620` two older tests failed: one used synthetic 2025 prices that now count as old, one expected a batch id for an empty re-read. Both were updated.
- Not run: GitHub CI, the real nightly job with this code.

## Review
Claude Sonnet 5.6, read-only. `0c4b620`: CHANGES_REQUESTED, 10 findings, fixed in `c4cdb93`. `c4cdb93`: CHANGES_REQUESTED, 3 findings; two fixed in `a542a77`, the third (TradingView failure delays the catch-up) left on purpose. `a542a77`: ACCEPT. A second Claude Sonnet 5.6 reviewer on the sync start: `498b64c` CHANGES_REQUESTED (6 findings), `afd6ea8` ACCEPT with two low leftovers, listed as limits.

## Next action
Owner: approve the merge into the main checkout, then the push.
