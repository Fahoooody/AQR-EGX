# T-157: Numbers that are current, complete, and loud when they are not

- **Status:** IN_PROGRESS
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
| 4 | Corporate actions frozen since 2026-12-02; bonus and rights drops counted as losses (GTWL -59%, CANA -32%) | Actions are refreshed nightly. A share change without a ratio makes that return unknown, never a loss; no ratio is inferred. A held stock is not reported as EXIT or stop loss because of it |
| 5 | Each run stored the whole price history again (936,002 of 940,013 Yahoo rows were exact copies) | Only new or changed rows are stored |
| 6 | Home showed RISK-ON for an unknown regime | Shows REGIME UNKNOWN |
| 7 | `npm audit`: 1 critical, 4 high | vite 8.4.5, zod 4.6.7 and transitive updates: 0 |
| 8 | Generated nightly files made the checkout dirty | Git-ignored |

The ex-date rule (first session after the listed record date) matched all 16 bonus issues that another vendor had also dated.

## Rehearsal on copies of the real data
`daily_eod_refresh.ps1 -SkipAer -SkipTv -NoNotify -NoPush`, before and after the change: exit 0 both times. After: 9 missed sessions recovered, 326 new action rows, 2026-12-21 covers 217 companies, regime DEFENSIVE (-7.88%). As-of prices are identical row for row to a full append (1,137,463 rows) with 1,180,518 fewer stored rows.

## Known limits
- The live feed sync and the TradingView download were not run.
- Macro series, filings and insider tables have no nightly source step and still date from 2026-12-02 to 2026-12-04.
- 2026-12-13 has only an intraday capture, so it keeps its partial coverage.
- A backtest still marks a held stock at its market price across an unknown share change.
- Duplicate rows stored before this change stay (the store is append-only).

## Owner decisions
S20 and S21 (T-156), the Shariah-only rule, and the scheduled task's settings (it does not start on battery and does not catch up a missed start).

## Checks
Pending.

## Review
Pending.
