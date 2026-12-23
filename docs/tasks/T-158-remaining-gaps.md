# T-158: AI news, official closes, closed days and background data

- **Status:** READY_FOR_OWNER
- **Branch:** `task/T-158`
- **Worktree:** `C:\Users\mofah\Desktop\AQR-EGX-wt\T-158`
- **Parent:** `cce58cf`
- **Current writer:** Claude Code (Opus 5.6)

## Goal
Close the gaps left after T-157 so the nightly data are right without anyone watching.

## Scope
Code, tests and the nightly script. Real data, homes and the collector are only read; rehearsals ran on private copies. The owner approved the Gemini test calls on 2026-12-23. No market request was made.

## Findings and changes
| # | Finding (evidence, 2026-12-23) | Change |
| --- | --- | --- |
| 1 | The 15:16 capture is not the official close: the 19:33 capture differs for 61 of 250 stocks, up to 5.2% (18 above 1%), with volumes almost unchanged. Nothing corrected the stored bars | The saved evening capture is stored before each new download; as-of reads take the later observation. The latest day stays preliminary until the next run |
| 2 | On an exchange holiday missing from the calendar, the previous day's prices would be stored as a new session. First case: 2027-01-07 | A capture that repeats the previous session's close and volume for at least half of the traded stocks is `MARKET_CLOSED` and stores nothing. Saved captures: closed days 248 of 248 and 249 of 249, trading days at most 21 of 249; the early and evening captures of one day agree for 187 of 250. 2027-01-07 (Coptic Christmas, fixed date) is added to the calendar as UNVERIFIED |
| 3 | All 59 news items had no AI analysis. Gemini answered 503; the fallback was tried only after 400/404 and named a model the v1 API does not have; items with an older placeholder were never retried | Fallback `gemini-3.5-flash-lite` also after 429/5xx, then used for 30 minutes; every stored item without analysis is retried, 60 per run. On a copy of the feed database: 59 of 59 analysed in 33 s |
| 4 | Filing downloads that fail are dropped silently (0 filings processed so far) | The sync reports filings tried and downloaded, and news without analysis, in `eod_refresh.log` |
| 5 | Market caps, USD/EGP and gold frozen since 2026-12-02 | Refreshed nightly: market caps from the file on disk, USD/EGP and gold with one Yahoo request each. Only finished days that are not stored yet are added |
| 6 | Nothing said how old the other tables are | One muted line on Home and in the brief, by content date. Not a risk alert, so it does not trigger the nightly warning |

## Known limits
- Other 2027 holidays are not in the calendar: the dates found are forecasts, and the government often moves holidays. If an unlisted holiday follows a day with no capture at all, that day's prices are stored under the holiday. Two or more unlisted closed days in a row show the OLD DATA line, which now mentions this.
- Insider trades come from bulletin PDFs the owner saves; company filings also need PDFs. News tone needs `torch`, which the nightly Python lacks. T-bill and inflation series come from manual IMF files. All are only flagged.
- `index_levels` and `market_flows` have no reader and are left alone.
- A wrong first value for USD/EGP or gold is not corrected later, so that the past is not rewritten.

## Checks
At `528f07e`, through `scripts/verify.ps1`: 283 Python test files in 8 parts, AER tests, web tests, typecheck and build all PASS. Four parts were first `INVALID_STATE_CHANGED` because a rehearsal in the same worktree wrote its log; they passed when rerun alone.

Three nightly runs on fresh private copies, downloads and sync off, all exit 0: the first replaced all 52 closes that had changed after 15:16 in the research snapshot; the second added nothing; the third, a simulated closed Thursday, stored no session. The saved Yahoo files parse and add nothing that is already stored.

The evening capture comes from the scheduled 19:30 collector: files written at about 19:33 every day from 2026-12-17 to 2026-12-23, through this repo's writer (`staging/corporate_actions.py`), so the `_late` archive applies after the merge.

An earlier rehearsal stopped with `WinError 32` in `store.py`: a typo in the rehearsal helper had started two runs at once on the same copy. Not a project fault, so no change.

Not run: live TradingView, Yahoo, Mubasher and EGX requests.

## Review
Independent read-only review by Claude Sonnet: 8 findings at `2c0f3be`, 2 more at `ecdb378`, all fixed or listed under Known limits; ACCEPT at `528f07e`. Known remainder: a point-in-time replay for 16:00 of the same day may show the evening close, because it reads the newest research snapshot (older behaviour).

## Next action
Owner: approve the merge. It adds two Yahoo requests per night and more Gemini use.
