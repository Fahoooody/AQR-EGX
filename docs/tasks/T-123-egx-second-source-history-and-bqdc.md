# T-123 — EGX second-source history and Banque du Caire mapping

Status: REVIEWED_TOOL_AVAILABLE_LOCALLY_AND_MAPPING_APPLIED
Branch: task/T-123
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-123
Writer: Codex Desktop / GPT-6
Base: 29c3f88

## Goal and scope

The owner said “add all these” after the egx-desk data-quality patterns, EODHD no-card comparison and reviewed Banque du Caire mapping were proposed. Add the historical comparison in isolated research code, with per-date source evidence and no price substitution. Compare permissioned retained EODHD daily JSON with a hashed local official close reference. Guard dates, cadence, identity, basis and OHLCV. Apply the additive T-122 Banque du Caire mapping through the native collector once independently reviewed. No new account, paid request, schedule change, push or data admission is needed.

## Acceptance

- New offline comparison checks actual frequency against dated open-session evidence, retains missing and differing values separately and preserves source identity and hashes. Reuse existing numeric routines where applicable.
- Fixture run covers longer-spaced bars, mismatched closes, malformed/duplicate rows and candidate-only bars. No automated winner or backtest admission.
- Independently review the exact code and BQDC mapping. Verify the approved map adds just the sourced identity to real collector state under the existing state lock and queues a history task for the next scheduled run. Live EODHD evidence requires the owner's no-card key or a permitted sample.


## Checks and activation

- Independent GPT-6.2 Astra review found mixed/unknown interval, date-window and basis reporting defects on 79fde99. Fixed and independently approved final comparison code be94ddb for offline research use.
- Clean verification on code be94ddb passed 43 with 12 deselected. Stamp 20261128T100736999Z_a06fa6_be94ddb6. The deployed local workspace copy matched the reviewed SHA and passed a help smoke check.
- The reviewer separately approved the single-row BQDC map using the retained EGX quote evidence. Applied through the native collector lock after backup. Active identities 222 to 223, zero new provider requests, prior identity values, task rows, captures and source state preserved. Launcher dry run queues the regular backfill.
- Handoff and receipts in C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-123/HANDOFF.md. Main still holds pre-existing Claude settings edits. Source is on task/T-123 with a deployed local tool copy.

## Next action

Inspect the next regular run for BQDC's capture result. Run the local comparison after a permitted EODHD response is available.
