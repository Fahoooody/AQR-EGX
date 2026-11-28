# T-125 — Use the full free EODHD daily allowance

Status: ENABLED_AND_LIVE_VERIFIED
Branch: task/T-125
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-125
Writer: Codex Desktop / GPT-6
Base: T-124

Owner requested using all 20 free EODHD API calls each day and the 17 remaining today. Use the provider's non-metered usage endpoint and its midnight UTC reset. Require available base quota before every metered request and stop before the extra-call balance. Count the market catalogue against the limit and reuse it across days. Match provider and active EGX cards by ISIN, currency and instrument. Prioritize missing/stale official histories, and rotate previously collected series. Request up to one year of daily records per call and retain source evidence under the private Windows profile. Use the normal scheduled collector with no change to EGX rate limits, account or data admission. Apply only after independent review of the exact code and verify the live daily count.


## Verification and activation

- Initial fixture check failed on the project's single-year calendar rule. Annual fixture rows corrected. Final clean code e3151fc passed all 16 focused tests, stamp 20261128T105731593Z_36703c_e3151fce.
- Independent GPT-6.2 Astra reviewer accepted final e3151fc after the durable quota reservation repair. The initial lazy midnight UTC reset follows the provider's published behaviour. An unresolved reservation blocks further dispatch.
- The live budget went from 3 to 20 with extra balance unchanged. One catalogue call and 16 history requests returned 3,628 daily records. Repeat reported FREE_QUOTA_USED with zero metered calls. The existing Windows task was switched to the T-125 copy and verified.
- Evidence and rollback configuration are in C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-125/IMPLEMENTATION.md.

## Next action

Check the next regular run on a fresh UTC day for budget reset, cached catalogue reuse and the next group of securities.
