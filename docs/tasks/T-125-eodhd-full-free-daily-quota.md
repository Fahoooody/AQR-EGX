# T-125 — Use the full free EODHD daily allowance

Status: IN_PROGRESS
Branch: task/T-125
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-125
Writer: Codex Desktop / GPT-6
Base: T-124

Owner requested using all 20 free EODHD API calls each day and the 17 remaining today. Use the provider's non-metered usage endpoint and its midnight UTC reset. Require available base quota before every metered request and stop before the extra-call balance. Count the market catalogue against the limit and reuse it across days. Match provider and active EGX cards by ISIN, currency and instrument. Prioritize missing/stale official histories, and rotate previously collected series. Request up to one year of daily records per call and retain source evidence under the private Windows profile. Use the normal scheduled collector with no change to EGX rate limits, account or data admission. Apply only after independent review of the exact code and verify the live daily count.
